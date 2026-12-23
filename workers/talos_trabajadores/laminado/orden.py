"""Orden de terminal: lamina un proyecto 3MF de Bambu Studio con SUS ajustes y dice si llegaron al G-code.

Uso:  python -m talos_trabajadores.laminado --proyecto X.3mf [--pieza a.stl …] [--set clave=valor …]
          --salida DIR [--json] [--appimage RUTA] [--tiempo-max S] [--sin-perfil-capas]
  --pieza   STL que sustituyen al objeto del proyecto (como partes de un objeto, en su sitio relativo; el conjunto, donde
            estaba el objeto del proyecto; si ahí se sale de la cama, rc 2).
  --sin-perfil-capas  quita el perfil de altura de capa variable del objeto del proyecto (para una pieza que no es él).
  --set     cambia una clave de Metadata/project_settings.config; una clave que no está en el proyecto es error. En una
            clave de lista, «a,b,…» con tantos valores como la lista o uno solo para todas sus posiciones.
  --appimage  Bambu Studio (si no, la variable BAMBU_APPIMAGE; sin ninguna, rc 2). No hace falta ~/.config: Bambu
            Studio corre con HOME, XDG_*, TMPDIR y --datadir dentro de DIR, que se borran al acabar.
Salida: DIR/<proyecto>__laminado.3mf, DIR/resultado.json (con --json, también por stdout), DIR/logs/ (salida entera de
Bambu Studio) y DIR/laminar.log (detalle de esta orden). resultado.json: herramienta, tiempo_s, gramos_total/pieza/
soporte/borde, capas, version_laminador, avisos, origen_ajustes ("proyecto"), proyecto, perfil, cambios, piezas y
`ajustes` = project_settings.config (con los cambios) frente a la cabecera `; clave = valor` del G-code
(comparar_ajustes: `diferencias`, las `explicadas`, cada una con su motivo, y `sin_causa`). Rutas relativas a DIR
cuando caen dentro; si no, solo el nombre del fichero.
Código: 0 = laminado y ajustes conservados; 1 = laminado, pero algún ajuste del proyecto no llegó al G-code (se
nombran); 2 = no evaluable (entrada mala, proyecto de más de un objeto, no hay laminador, el laminador falló o se pasó
de tiempo, interrumpido por SIGINT o SIGTERM: Bambu Studio se para y sus carpetas se borran antes de salir). Mensaje
llano en stderr (también con rc 0 si alguna clave difiere sin causa conocida: ajustes.SIN_CAUSA).
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import tempfile
import time
import traceback
from pathlib import Path

from .errores import CambioInvalido, ErrorLaminado
from .laminar import HERRAMIENTA, TIEMPO_MAX, laminar_proyecto, ruta_para_resultado


def escribir_atomico(ruta: Path, texto: str):
    """`texto` en `ruta` sin dejarla nunca a medias (disco lleno, corte): temporal en la misma carpeta y os.replace.
    Si falla, el fichero anterior queda como estaba y el temporal se borra."""
    ruta = Path(ruta)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _clave_valor(t: str) -> tuple:
    k, igual, v = t.partition("=")
    if not igual or not k.strip():
        raise argparse.ArgumentTypeError(f"“{t}”: clave=valor is needed")
    return k.strip(), v


def argumentos(argv=None):
    p = argparse.ArgumentParser(prog="python -m talos_trabajadores.laminado",
                                description="Slices a Bambu Studio 3MF project with its settings.")
    p.add_argument("--proyecto", required=True, type=Path)
    p.add_argument("--pieza", action="append", type=Path, default=[])
    p.add_argument("--set", action="append", type=_clave_valor, default=[], dest="cambios")
    p.add_argument("--salida", required=True, type=Path)
    p.add_argument("--json", action="store_true")
    p.add_argument("--appimage", type=Path)
    p.add_argument("--tiempo-max", type=int, default=TIEMPO_MAX)
    p.add_argument("--sin-perfil-capas", action="store_true")
    return p.parse_args(argv)


def _horas(s) -> str:
    s = int(round(s or 0))
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def _interrumpir(signum, frame):
    """SIGINT / SIGTERM → KeyboardInterrupt: bambu.ejecutar mata el grupo de Bambu Studio y laminar_proyecto borra sus
    carpetas antes de salir. Una segunda señal se ignora para que esa limpieza no se corte."""
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, signal.SIG_IGN)
    raise KeyboardInterrupt(f"signal {signal.Signals(signum).name}")


def _mensaje(r: dict) -> str:
    dif = r["ajustes"]["diferencias"]
    if dif:
        return (f"Sliced, but project settings that do not reach the G-code: {len(dif)}: "
                + "; ".join(f"{k} (project {v['proyecto']!r} → G-code {v['cabecera']!r})" for k, v in dif.items())
                + ".")
    pone = sorted(r["ajustes"]["las_pone_el_laminador"])
    return (f"Sliced with the settings of the project ({r['perfil']['proceso']}), except for the keys that the "
            f"slicer sets ({len(pone)}: {', '.join(pone) or 'none'}): {_horas(r.get('tiempo_s'))} "
            f"({r.get('tiempo_s')} s), {r.get('gramos_total')} g ({r.get('gramos_pieza')} of part, "
            f"{r.get('gramos_soporte')} of support), layers: {r.get('capas')}, slicer warnings: {len(r['avisos'])}.")


def main(argv=None) -> int:
    a = argumentos(argv)
    salida = a.salida.resolve()
    try:
        salida.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Cannot be evaluated: the output folder {a.salida} cannot be created ({e.strerror or e}).",
              file=sys.stderr)
        return 2
    log = salida / "laminar.log"

    def rel(p):
        return ruta_para_resultado(p, salida)

    res = {"codigo": 2, "ok": False, "herramienta": dict(HERRAMIENTA), "origen_ajustes": "proyecto",
           "proyecto": rel(a.proyecto), "cambios_pedidos": dict(a.cambios), "piezas": [rel(p) for p in a.pieza]}
    detalle = ""
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, _interrumpir)
    try:
        repetidas = sorted({k for k, _ in a.cambios if [c for c, _ in a.cambios].count(k) > 1})
        if repetidas:
            raise CambioInvalido("a key is given twice in --set: " + ", ".join(repetidas))
        destino = salida / f"{a.proyecto.stem}__laminado.3mf"
        r = laminar_proyecto(a.proyecto, destino, salida, dict(a.cambios), a.pieza,
                             appimage=a.appimage, tiempo_max=a.tiempo_max, sin_perfil_capas=a.sin_perfil_capas)
        if r["entrada"] != r["proyecto"]:
            (salida / r["entrada"]).unlink(missing_ok=True)       # copia de trabajo del proyecto
            r["entrada"] += " (deleted)"
        r["avisos"] = r.get("avisos", []) + [" ".join(f"{k}={v}" for k, v in w.items()) for w in r.get("avisos_3mf", [])]
        res.update(r)
        dif = r["ajustes"]["diferencias"]
        res["codigo"] = 1 if dif else 0
        res["ok"] = not dif
        res["mensaje"] = _mensaje(r)
        sin_causa = r["ajustes"]["sin_causa"]
        if sin_causa:
            res["mensaje"] += (" Different with no verified cause (it does not change the code): "
                               + "; ".join(f"{k} (project {v['proyecto']!r} → G-code {v['cabecera']!r})"
                                           for k, v in sin_causa.items()) + ".")
    except ErrorLaminado as e:
        res["mensaje"] = f"Cannot be evaluated: {e}."
        res["error"] = type(e).__name__
        if getattr(e, "log", None):
            res["log"] = rel(e.log)
            res["mensaje"] += f" Bambu Studio output in {res['log']}."
        detalle = traceback.format_exc()
    except KeyboardInterrupt as e:               # SIGINT / SIGTERM: Bambu Studio ya está parado y sus carpetas borradas
        res.update(codigo=2, ok=False, error="Interrumpido",
                   mensaje=f"Cannot be evaluated: interrupted ({e}); Bambu Studio stopped and its folders deleted.")
        detalle = traceback.format_exc()
    except Exception as e:                       # fallo nuestro: no evaluable, con el detalle en el log
        res["mensaje"] = (f"Cannot be evaluated: unexpected error ({type(e).__name__}: {e}). Detail in {rel(log)}.")
        res["error"] = type(e).__name__
        detalle = traceback.format_exc()
    for s in (signal.SIGINT, signal.SIGTERM):    # que una señal tardía no deje el resultado sin escribir
        signal.signal(s, signal.SIG_IGN)
    res["log_orden"] = rel(log)
    with log.open("a", encoding="utf-8") as f:
        f.write(f"== {time.strftime('%Y-%m-%d %H:%M:%S')} rc {res['codigo']}: {' '.join(sys.argv)}\n"
                f"{res['mensaje']}\n{detalle}\n")
    texto = json.dumps(res, indent=1, ensure_ascii=False, default=str)
    escribir_atomico(salida / "resultado.json", texto)
    if a.json:
        print(texto)
    elif res["codigo"] == 0:
        print(res["mensaje"])
    if res["codigo"] or res.get("ajustes", {}).get("sin_causa"):
        print(res["mensaje"], file=sys.stderr)
    return res["codigo"]
