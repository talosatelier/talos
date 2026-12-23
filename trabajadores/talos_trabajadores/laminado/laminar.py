"""laminar_proyecto: lamina un proyecto 3MF de Bambu Studio con SUS ajustes, con cambios `clave=valor` y con piezas STL
metidas en su objeto, y compara lo pedido con la cabecera del G-code."""

from __future__ import annotations

import errno
import os
import re
import signal
import time
import zipfile
from pathlib import Path

import talos_trabajadores

from . import bambu
from .ajustes import cabecera_gcode, comparar_ajustes
from .errores import LaminadoFallido, LaminadorCaido, LaminadorNoDisponible, PiezaNoExiste
from .proyecto import PERFIL_CAPAS, ajustes_objeto_proyecto, ajustes_proyecto, aplicar_cambios, caja_en_cama, \
    copia_proyecto, desplazamiento_plantilla, leer_malla, proyecto_con_piezas
from .resultado import leer_3mf

HERRAMIENTA = {"nombre": "talos_trabajadores.laminado", "version": talos_trabajadores.__version__}
TIEMPO_MAX = 1800
SIN_SITIO = re.compile(r"No space left on device|File too large|\bENOSPC\b|\bEFBIG\b")


def ruta_para_resultado(ruta: Path | str, base: Path) -> str:
    """Relativa a `base` si cae dentro; si no, solo el nombre del fichero: el resultado no lleva rutas del equipo."""
    ruta = Path(ruta)
    try:
        return Path(os.path.abspath(ruta)).relative_to(Path(os.path.abspath(base))).as_posix()
    except ValueError:
        return ruta.name


def _piezas(piezas) -> list:
    """[(nombre, ruta)] de una lista de rutas (nombre = el del fichero sin extensión) o de parejas (nombre, ruta)."""
    out = []
    for p in piezas or []:
        if isinstance(p, (tuple, list)):
            nombre, ruta = p
        else:
            nombre, ruta = Path(p).stem, p
        out.append((str(nombre), Path(ruta)))
    return out


def laminar_proyecto(proyecto, destino, trabajo, cambios: dict | None = None, piezas=None, *,
                     appimage=None, tiempo_max: float = TIEMPO_MAX, sin_perfil_capas: bool = False, fijas=()) -> dict:
    """Lamina un proyecto 3MF con SUS ajustes (impresora, proceso, filamento, placa, perfil de capa variable del objeto
    y su sitio en la cama), sin orientar ni recolocar (`--orient 0 --arrange 0 --slice 0`, como en pantalla).

    cambios: {clave: valor} de project_settings.config (aplicar_cambios: una clave que no está es error; una de
    `fijas`, también).
    piezas: rutas de STL (o parejas (nombre, ruta)) que sustituyen al objeto del proyecto como partes de un objeto, en
    su sitio relativo; el conjunto, donde estaba el objeto del proyecto (proyecto_con_piezas).
    appimage: Bambu Studio; si no, la variable BAMBU_APPIMAGE (bambu.ruta_programa).
    Bambu Studio corre sin DISPLAY ni WAYLAND_DISPLAY y con HOME, XDG_*, TMPDIR y --datadir en carpetas nuevas de esta
    llamada dentro de `trabajo` (no lee ni escribe ~/.config), que se borran al acabar; lo demás de `trabajo` no se
    toca. Si pasa de `tiempo_max` segundos, o llega una excepción mientras espera, se mata su grupo de procesos.
    Errores (errores.py), todos antes de lanzar Bambu Studio salvo LaminadoFallido: ProyectoInvalido
    (ProyectoNoAdmitido, PiezaNoExiste, FormatoNoAdmitido), CambioInvalido (AjusteDesconocido), PiezaNoCabe,
    LaminadorNoDisponible (también con una carpeta de trabajo que el AppImage no aguanta, o si Bambu Studio sale con 126
    o 127), LaminadoFallido (con el log; LaminadorCaido si murió por una señal o sin sitio en disco).
    Rutas del resultado: relativas a `trabajo` si caen dentro; si no, solo el nombre del fichero."""
    proyecto, destino, trabajo = Path(proyecto), Path(destino), Path(trabajo)
    piezas = _piezas(piezas)
    cfg = ajustes_proyecto(proyecto)
    sobre = ajustes_objeto_proyecto(proyecto, cfg)
    esperado, detalle = aplicar_cambios(cfg, cambios, fijas)
    for k, c in detalle.items():
        for donde in ("placa", "objeto"):
            if k in sobre[donde]:
                c[donde] = {"proyecto": sobre[donde][k], "nuevo": c["nuevo"]}
                c["proyecto_efectivo"] = sobre[donde][k]          # el objeto va después: manda sobre la placa
    falta = [s.name for _, s in piezas if not s.is_file()]
    if falta:
        raise PiezaNoExiste("the part does not exist: " + ", ".join(falta))
    for _, s in piezas:
        leer_malla(s)
    colocada = {}
    if piezas:
        d = desplazamiento_plantilla(proyecto, [s for _, s in piezas])
        colocada = {"desplazamiento": [round(float(x), 6) for x in d],
                    "caja_en_cama": caja_en_cama(esperado, piezas, d)}
    app = bambu.ruta_programa(appimage)
    malo = bambu.ruta_que_no_arranca(trabajo.resolve()) if bambu.es_appimage(app) else None
    if malo:
        raise LaminadorNoDisponible(f"the work folder has {malo} and the Bambu Studio AppImage does not start from "
                                    "there (its AppRun cannot handle it in its mount path): use a work folder "
                                    "without them")

    trabajo.mkdir(parents=True, exist_ok=True)
    entrada = proyecto
    if piezas:
        entrada = proyecto_con_piezas(proyecto, piezas, trabajo / f"{destino.stem}__entrada.3mf",
                                      colocada["desplazamiento"], cambios, sin_perfil_capas)
    else:
        with zipfile.ZipFile(proyecto) as z:
            sobra = [n for n in z.namelist() if n.endswith((".gcode", ".md5")) or
                     (sin_perfil_capas and n == PERFIL_CAPAS)]
        if cambios or sobra:
            entrada = copia_proyecto(proyecto, trabajo / f"{destino.stem}__entrada.3mf",
                                     esperado if cambios else None, sin_perfil_capas, cambios)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.unlink(missing_ok=True)
    log = trabajo / "logs" / f"{destino.stem}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    aislado = bambu.Aislamiento(trabajo, destino.stem)
    orden = [str(app), "--datadir", str(aislado.datadir), "--debug", "2", "--orient", "0", "--arrange", "0",
             "--slice", "0", "--export-3mf", str(destino.resolve()), str(entrada.resolve())]
    t0 = time.time()
    try:
        codigo, texto = bambu.ejecutar(orden, aislado.entorno(), trabajo, tiempo_max)
    except OSError as e:
        log.write_text(" ".join(orden) + f"\n\n{e!r}\n", encoding="utf-8")
        raise LaminadoFallido(f"cannot launch Bambu Studio ({app.name}): {e.strerror or e}", log) from e
    finally:
        aislado.borrar()
    seg = time.time() - t0
    log.write_text(" ".join(orden) + "\n\n" + texto, encoding="utf-8")
    if codigo == "timeout":
        raise LaminadoFallido(f"time limit reached: Bambu Studio did not finish {proyecto.name} in {tiempo_max:g} s", log)
    if codigo in (126, 127):          # el programa no arranca: la instalación, no la petición
        raise LaminadorNoDisponible(f"Bambu Studio ({app.name}) did not start: code {codigo} ("
                                    + ("it cannot be run" if codigo == 126 else "it does not find its program or its "
                                                                                    "libraries") + f"); its output, in {ruta_para_resultado(log, trabajo)}")
    # «sin sitio» solo en lo que escribe Bambu Studio, sin las rutas conocidas (una carpeta llamada ENOSPC no es eso)
    escrito = texto
    for r in sorted({str(p) for x in (trabajo, proyecto, entrada, destino, app) for p in (x, x.resolve())}, key=len,
                    reverse=True):
        escrito = escrito.replace(r, "")
    if codigo != 0 and (codigo < 0 or SIN_SITIO.search(escrito)):
        try:
            que = f"was killed by signal {signal.Signals(-codigo).name}" if codigo < 0 else "ran out of disk space"
        except ValueError:
            que = "was killed by a signal"
        raise LaminadorCaido(f"slicing of {proyecto.name}: Bambu Studio {que} (code {codigo})", log)
    if codigo != 0:
        raise LaminadoFallido(f"slicing of {proyecto.name}: Bambu Studio exited with code {codigo}"
                              + _ajuste_rechazado(escrito), log)
    if not destino.exists():
        raise LaminadoFallido(f"slicing of {proyecto.name}: Bambu Studio exited with code 0 without leaving the 3MF", log)
    try:
        d = leer_3mf(destino)
        cab = cabecera_gcode(destino)
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        if isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EFBIG):
            raise LaminadorCaido(f"slicing of {proyecto.name}: no disk space when reading the output 3MF "
                                 f"({e.strerror})",
                                 log) from e
        raise LaminadoFallido(f"slicing of {proyecto.name}: the output 3MF cannot be read ({e})", log) from e
    if not d.get("ok"):
        raise LaminadoFallido(f"slicing of {proyecto.name}: the output 3MF has no G-code", log)
    d.pop("slice_info", None)

    def rel(p):
        return ruta_para_resultado(p, trabajo)

    dentro = str(trabajo.resolve()) + os.sep
    d["avisos"] = [x.replace(dentro, "") for x in bambu.avisos_de_salida(texto) if not bambu.RUIDO.search(x)]
    d["3mf"] = rel(destino)
    d.update({"herramienta": dict(HERRAMIENTA), "origen_ajustes": "proyecto", "proyecto": rel(proyecto),
              "perfil": {"proceso": esperado.get("print_settings_id"), "impresora": esperado.get("printer_settings_id"),
                         "filamento": esperado.get("filament_settings_id")},
              "cambios": detalle, "ajustes_objeto": sobre, "piezas": [rel(s) for _, s in piezas],
              "entrada": rel(entrada), "appimage": app.name, "log": rel(log), "segundos_laminado": round(seg, 1),
              **colocada})
    d["ajustes"] = comparar_ajustes(esperado, cab, set(cambios or {}))
    return d


def _ajuste_rechazado(texto: str) -> str:
    """«: el laminador rechaza un ajuste: …» con lo que Bambu Studio 02.08.02.61 escribe tras «Param values in
    3mf/config error:» (hasta 3 líneas; medido el 30-11-2026 con relleno al 100 % y patrón grid: «sparse_infill_pattern:
    grid doesn't work at 100%% density», código 238), o "" si no lo dice."""
    i = texto.find("Param values in 3mf/config error:")
    if i < 0:
        return ""
    lineas = []
    for ln in texto[i:].splitlines()[1:]:
        ln = ln.strip()
        if not ln or ln.startswith("run found error"):
            break
        lineas.append(ln.replace("%%", "%")[:200])
        if len(lineas) == 3:
            break
    return (": the slicer rejects a setting: " + "; ".join(lineas)) if lineas else ""
