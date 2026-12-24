"""Orden de terminal de la puerta: python -m talos_trabajadores.puerta {mirar,resumen,consultar,aceptar,aceptados,explicar}.

Código de salida de mirar y resumen: 0 = se miró todo, no queda ningún «falla» sin aceptar ni ninguna regla relajada
sin aceptar; 1 = queda alguno; 2 = no se pudo evaluar. Mirado solo en parte (--solo-stl o --capas): 1 si en lo mirado
ya hay alguna falla, 2 si no hay ninguna; nunca 0. Las demás órdenes: 0 hecho, 2 error (una línea con el motivo).
Rutas del recibo, del resumen y de los aceptados: relativas a --base (por defecto, la carpeta actual) si caen dentro;
si no, solo el nombre del fichero. Las rutas guardadas en un recibo se leen relativas a --base."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .aceptados import leer_aceptados
from .comun import CADUCA_SI, NO_EVALUABLE_PARCIAL, ORDEN, REGLAS, TOPE, VERSION, Error, _en, mostrar
from .consulta import QUE, consultar, salida_consulta
from .evaluacion import aceptar, evaluar, mirar
from .explicar import TEMAS, explicar
from .recibo import guardar, leer_recibo
from .resumen import _recorta, resumen_json, resumen_texto

AYUDA_RC = ("Exit codes: rc 0 = everything was checked and no `falla` or relaxed rule is left without being "
            "accepted; with a_mirar findings the 1st line says “PASSES WITH n TO REVIEW”: a_mirar does not block, "
            "but “ready to print” also requires that somebody has read them. rc 1 = there is one left (see “Worst” "
            "and accept it with a reason or fix it). rc 2 = it could not be evaluated (analysis not evaluable, "
            "layer or check not checked, damaged proceso.json or file of accepted findings, disk error); checked "
            "only in part (--solo-stl or --capas): rc 1 if there is already some failure in what was checked (the "
            "1st line says PARTIAL), rc 2 if there is none; never rc 0 (and the accepted findings are not "
            f"evaluated). More: {ORDEN} explicar codigos.")
AYUDA_RC_ORDEN = "Exit codes: rc 0 = done; rc 2 = error (one line with the reason)."
AYUDA_BASE = ("folder that the paths of the receipt, the summary and the accepted findings are relative to, and "
              "from which the ones stored in a receipt are read (by default, the current folder)")


def _sub(sp, nombre: str, texto: str, rc: str, ejemplo: str):
    return sp.add_parser(nombre, help=texto.split(".")[0], description=texto,
                         epilog=f"{rc}\n\nExample:\n  {ORDEN} {ejemplo}",
                         formatter_class=argparse.RawDescriptionHelpFormatter)


def _rango(t: str) -> tuple:
    a, _, b = t.partition("-")
    a, b = int(a), int(b or a)
    if b < a:
        raise argparse.ArgumentTypeError(f"“{t}”: empty range")
    return a, b


def _entero(minimo: int):
    def t(s: str) -> int:
        try:
            v = int(s)
        except ValueError:
            raise argparse.ArgumentTypeError(f"“{s}”: an integer is expected") from None
        if v < minimo:
            raise argparse.ArgumentTypeError(f"“{s}”: it has to be ≥ {minimo}")
        return v
    return t


def argumentos(argv=None):
    p = argparse.ArgumentParser(
        prog=ORDEN, formatter_class=argparse.RawDescriptionHelpFormatter,
        description="gcode_fino as the “ready to print” gate: it checks the G-code of a sliced 3MF against the CAD, "
                    "sets levels (falla | a_mirar), groups, leaves the complete receipt in a file and prints a "
                    "summary of less than 8000 characters. An id is G-xx-… (group: a feature in its place and its "
                    "layers), F-xx-… (family of equal groups) or regla:NOMBRE (relaxed rule). Accept with `aceptar "
                    "ID --recibo R --motivo …`; an accepted finding expires if the fingerprint changes (geometry, "
                    "process or settings).",
        epilog=f"{AYUDA_RC}\nBy default mirar writes to <folder of the 3MF>/gcode_fino_<name>/ and reads the "
               "accepted findings from <folder of the 3MF>/<name>.aceptados.json. Paths of the receipt and the "
               f"summary relative to --base (by default, the current folder).\n\nExample:\n  {ORDEN} mirar --3mf "
               f"pieza__laminado.3mf --stl pieza.stl --salida trabajo/pieza\n  {ORDEN} ORDEN --help for each "
               f"command\n  {ORDEN} explicar [comprobaciones|reglas|codigos|campos]: what each check looks at, the "
               "rules with their value, default, origin and which way is stricter, the exit codes and what each "
               "field is")
    sp = p.add_subparsers(dest="orden", required=True)
    m = _sub(sp, "mirar", "Analyzes the sliced 3MF, applies the accepted findings, saves the receipt and shows the "
                          "summary. By default it writes to <folder of the 3MF>/gcode_fino_<name of the 3MF>/ "
                          "(gcode_fino.json and proceso.json) and reads the accepted findings from <folder of the "
                          "3MF>/<name of the 3MF>.aceptados.json.", AYUDA_RC,
             "mirar --3mf pieza__laminado.3mf --stl pieza.stl --salida trabajo/pieza --json")
    m.add_argument("--3mf", dest="tmf", required=True, type=Path, help="sliced 3MF (with Metadata/plate_1.gcode)")
    m.add_argument("--stl", action="append", type=Path, default=[], help="CAD of one piece (repeatable)")
    m.add_argument("--solo-stl", action="store_true", help="check only the pieces of the --stl files: PARTIAL "
                                                           "result (rc 1 if there are already failures in what was "
                                                           "checked, rc 2 if not; never rc 0)")
    m.add_argument("--proceso", type=Path, help="proceso.json with the rules; if one is less strict than that of "
                                                "the 3MF, the gate gives rc 1 until `aceptar regla:NOMBRE`")
    m.add_argument("--aceptados", type=Path, help="file of accepted findings (by default <name of the "
                                                  "3MF>.aceptados.json)")
    m.add_argument("--salida", type=Path, help="folder of the receipt (by default <folder of the "
                                               "3MF>/gcode_fino_<name>/)")
    m.add_argument("--base", type=Path, help=AYUDA_BASE)
    m.add_argument("--json", action="store_true", help="summary in JSON (always valid JSON, < 8000 characters)")
    m.add_argument("--peores", type=_entero(0), default=10, help="families shown in the summary")
    m.add_argument("--capas", type=_rango, help="only these layers A-B: PARTIAL result (rc 1 if there are already "
                                                "failures in what was checked, rc 2 if not; never rc 0)")
    m.add_argument("--procesos", type=_entero(1), default=1, help="parallel processes")
    for o, t, n in (("--umbral-lineas", int, "pared_min_lineas"), ("--hueco-min", float, "hueco_min"),
                    ("--ancho-min", float, "ancho_linea_min"), ("--tolerancia-detalle", float, "tolerancia_detalle"),
                    ("--detalle-min", float, "detalle_min"), ("--largo-pared-min", float, "largo_pared_min"),
                    ("--zona-pared", float, "zona_pared")):
        m.add_argument(o, type=t, help=f"changes the rule {n}; if this relaxes it, rc 1 until `aceptar regla:{n}`")
    m.add_argument("--relleno-cuenta", action="store_true",
                   help="gap infill counts as a bead: it relaxes pared_min_lineas (rc 1 until it is accepted)")
    r = _sub(sp, "resumen", "Shows the summary of a saved receipt again, with the current accepted findings, "
                            "without recalculating.", AYUDA_RC, "resumen trabajo/pieza/gcode_fino.json")
    r.add_argument("recibo", type=Path)
    r.add_argument("--aceptados", type=Path, help="by default, the one mirar used")
    r.add_argument("--base", type=Path, help=AYUDA_BASE)
    r.add_argument("--json", action="store_true")
    r.add_argument("--peores", type=_entero(0), default=10)
    c = _sub(sp, "consultar", "Filters and pages a saved receipt (findings, groups, families or zones), < 8000 "
                              "characters per page. A --grupo or --familia that does not exist is an error.", AYUDA_RC_ORDEN,
             "consultar trabajo/pieza/gcode_fino.json --nivel falla --que familias")
    c.add_argument("recibo", type=Path)
    c.add_argument("--que", choices=QUE, default="hallazgos")
    c.add_argument("--tipo", choices=REGLAS)
    c.add_argument("--capa", type=int)
    c.add_argument("--capas", type=_rango)
    c.add_argument("--nivel", choices=("falla", "a_mirar"))
    c.add_argument("--grupo")
    c.add_argument("--familia")
    c.add_argument("--zona", help="only what belongs to this zone (Z-…); with --que zonas, the zone with its groups "
                                  "and families")
    c.add_argument("--limite", type=_entero(1), default=20, help="rows per page (≥ 1)")
    c.add_argument("--desde", type=_entero(0), default=0, help="first row (≥ 0)")
    c.add_argument("--completo", action="store_true", help="findings with all their detail (fewer fit per page)")
    c.add_argument("--base", type=Path, help=AYUDA_BASE)
    c.add_argument("--json", action="store_true")
    a = _sub(sp, "aceptar", "Accepts with a reason a group (G-…), a family (F-…: only its current groups; a new one "
                            "with the same signature is not accepted) or a relaxed rule (regla:NOMBRE). It stores "
                            "the fingerprint and the worst measurement: it expires if the geometry, the process or "
                            "the slicing settings change, and it does not cover a group that gets worse. It writes "
                            "to --aceptados (by default, the one mirar used).", AYUDA_RC_ORDEN,
             "aceptar G-hu-0123456789 --recibo trabajo/pieza/gcode_fino.json --motivo \"decorative groove\"")
    a.add_argument("id", help="G-xx-…, F-xx-… or regla:NOMBRE")
    a.add_argument("--recibo", type=Path, required=True)
    a.add_argument("--motivo", required=True, help="required, not empty")
    a.add_argument("--aceptados", type=Path)
    a.add_argument("--base", type=Path, help=AYUDA_BASE)
    la = _sub(sp, "aceptados", "Lists the accepted findings and, with --recibo, whether they are still valid.", AYUDA_RC_ORDEN,
              "aceptados --recibo trabajo/pieza/gcode_fino.json")
    la.add_argument("--aceptados", type=Path)
    la.add_argument("--recibo", type=Path)
    la.add_argument("--base", type=Path, help=AYUDA_BASE)
    ex = _sub(sp, "explicar", "Explains the gate without checking anything: comprobaciones (what each one looks at "
                              "and with what method), reglas (generated from gcode_fino.proceso: name, value, unit, "
                              "default, origin and which way is stricter; with --recibo, the value of that "
                              "receipt), codigos (rc) or campos (what each field of the views is). Each topic, < "
                              "8000 characters.", AYUDA_RC_ORDEN, "explicar reglas")
    ex.add_argument("tema", nargs="?", choices=TEMAS)
    ex.add_argument("--recibo", type=Path, help="shows the value of each rule in this receipt")
    ex.add_argument("--base", type=Path, help=AYUDA_BASE)
    return p.parse_args(argv)


def _no_evaluable(texto: str, como_json: bool) -> str:
    linea = f"GATE gcode_fino {VERSION}: NOT EVALUABLE [rc 2] — {_recorta(texto, 3000)}"
    return json.dumps({"veredicto": linea, "codigo": 2}, ensure_ascii=False) if como_json else linea + "\n"


def _disco(e: OSError, base: Path | None) -> str:
    """Error de disco en una línea llana (sin traza ni rutas del equipo)."""
    que = {13: "no permission", 28: "disk full", 2: "it does not exist", 30: "read-only file system",
           122: "disk quota full", 27: "file too large"}.get(e.errno, e.strerror or type(e).__name__)
    return f"cannot write or read {mostrar(e.filename, base) or ''} ({que})".replace("  ", " ")


def _probar_escritura(d: Path):
    """Antes del análisis (puede tardar minutos): ¿se puede crear la carpeta de salida y escribir en ella?"""
    d.mkdir(parents=True, exist_ok=True)
    t = d / f".prueba_escritura.{os.getpid()}.tmp"
    with open(t, "w") as f:
        f.write("x")
        f.flush()
        os.fsync(f.fileno())
    t.unlink()


def _mirar(a, base: Path) -> int:
    tmf = Path(a.tmf)
    salida = Path(a.salida or tmf.resolve().parent / f"gcode_fino_{tmf.stem}")
    ruta_acept = Path(a.aceptados or tmf.resolve().parent / f"{tmf.stem}.aceptados.json").resolve()
    try:
        _probar_escritura(salida)
    except OSError as e:
        print(_no_evaluable(f"cannot write to the output folder {mostrar(salida, base)}: {_disco(e, base)}; nothing "
                            "was analyzed", a.json))
        return 2
    op = {"umbral_lineas": a.umbral_lineas, "hueco_min": a.hueco_min, "ancho_min": a.ancho_min,
          "tolerancia_detalle": a.tolerancia_detalle, "detalle_min": a.detalle_min,
          "largo_pared_min": a.largo_pared_min, "zona_pared": a.zona_pared}
    try:
        res = mirar(tmf, a.stl, aceptados=ruta_acept, base=base, proceso=a.proceso, umbrales_op=op, capas=a.capas,
                    procesos=a.procesos, solo_stl=a.solo_stl, relleno_cuenta=a.relleno_cuenta)
    except Error as e:
        print(_no_evaluable(str(e), a.json))
        return 2
    try:
        guardar(res, salida, base=base)
    except OSError as e:
        print(_no_evaluable(f"the analysis finished but the receipt could not be saved in {mostrar(salida, base)}: "
                            f"{_disco(e, base)}", a.json))
        return 2
    print(resumen_json(res, a.peores) if a.json else resumen_texto(res, a.peores))
    return res["puerta"]["codigo"]


def _guardada(res: dict | None, base: Path) -> Path | None:
    """El fichero de aceptados que usó mirar, leído relativo a la base."""
    g = ((res or {}).get("puerta") or {}).get("aceptados_fichero")
    return base / g if g else None


def main(argv=None) -> int:
    try:
        a = argumentos(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    base = a.base or Path.cwd()
    try:
        if a.orden == "mirar":
            return _mirar(a, base)
        if a.orden == "resumen":
            res = leer_recibo(a.recibo, base)
            ruta = a.aceptados or _guardada(res, base)
            try:
                acept = leer_aceptados(ruta, mostrar(ruta, base)) if res.get("huella") else []
            except Error as e:
                print(_no_evaluable(str(e), a.json))
                return 2
            evaluar(res, acept, ruta, base=base)
            print(resumen_json(res, a.peores) if a.json else resumen_texto(res, a.peores))
            return res["puerta"]["codigo"]
        if a.orden == "consultar":
            res = leer_recibo(a.recibo, base)
            q = consultar(res, a.que, tipo=a.tipo, capa=a.capa, capas=a.capas, nivel=a.nivel, grupo=a.grupo,
                          familia=a.familia, zona=a.zona, limite=a.limite, desde=a.desde)
            print(salida_consulta(q, a.que, completo=a.completo, como_json=a.json))
            return 0
        if a.orden == "aceptar":
            print(aceptar(a.recibo, a.id, a.motivo, a.aceptados, base=base))
            return 0
        if a.orden == "explicar":
            print(explicar(a.tema, leer_recibo(a.recibo, base) if a.recibo else None))
            return 0
        if a.orden == "aceptados":
            res = leer_recibo(a.recibo, base) if a.recibo else None
            ruta = a.aceptados or _guardada(res, base)
            if not ruta:
                raise Error("pass --aceptados FICHERO or --recibo RECIBO")
            nombre = mostrar(ruta, base)
            lst = leer_aceptados(ruta, nombre)
            estado = {}
            if res is not None:
                evaluar(res, lst, ruta, base=base)
                P = res["puerta"]
                estado.update({x["id"]: "still valid" for x in P["aceptados"]})
                estado.update({x["id"]: "expired because of a change in " + " and ".join(map(_en, x["por"])) + " — " +
                               "; ".join(x.get("detalle") or []) for x in P["caducados"]})
                estado.update({x["id"]: _en(NO_EVALUABLE_PARCIAL) + ": it does not count" for x in P.get("no_evaluados") or []})
                estado.update({i: "no finding in the receipt" for i in P["aceptados_sin_hallazgo"]})
            L = [f"{len(lst)} accepted in {nombre}; each one {CADUCA_SI} (stored fingerprint: geometry / process / "
                 "settings)"]
            for e in lst:
                h = e.get("huella") or {}
                L.append(f"  {e['id']} ({_en(e.get('tipo'))}, {e.get('regla')}, findings: {e.get('hallazgos')}) "
                         f"{estado.get(e['id'], '')} — “{e['motivo'][:150]}” ({e['fecha']}) — fingerprint "
                         + " / ".join((h.get(k) or "—")[:12] for k in ("geometria", "proceso", "ajustes")))
            s = "\n".join(L)
            if len(s) >= TOPE:
                s = s[:TOPE - 120] + f"\n… cut short to 8000 characters; the whole file: {nombre}"
            print(s)
            return 0
    except Error as e:
        print(f"error: {e}")
        return 2
    except OSError as e:
        print(f"error: {_disco(e, base)}")
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
