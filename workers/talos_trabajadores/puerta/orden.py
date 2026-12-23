"""Orden de terminal de la puerta: python -m talos_trabajadores.puerta {mirar,resumen,consultar,aceptar,aceptados,explicar}.

Código de salida de mirar y resumen: 0 = se miró todo, no queda ningún «falla» sin aceptar ni ninguna regla relajada
sin aceptar; 1 = queda alguno; 2 = no se pudo evaluar. Mirado solo en parte (--only-stl o --layers): 1 si en lo mirado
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
from .comun import CADUCA_SI, NO_EVALUABLE_PARCIAL, ORDEN, REGLAS, TOPE, VERSION, Error, mostrar
from .consulta import QUE, consultar, salida_consulta
from .evaluacion import aceptar, evaluar, mirar
from .explicar import TEMAS, explicar
from .recibo import guardar, leer_recibo
from .resumen import _recorta, resumen_json, resumen_texto

AYUDA_RC = ("Exit codes: rc 0 = everything was checked and no `fails` or relaxed rule is left without being "
            "accepted; with to_review findings the 1st line says “PASSES WITH n TO REVIEW”: to_review does not block, "
            "but “ready to print” also requires that somebody has read them. rc 1 = there is one left (see “Worst” "
            "and accept it with a reason or fix it). rc 2 = it could not be evaluated (analysis not evaluable, "
            "layer or check not checked, damaged process.json or file of accepted findings, disk error); checked "
            "only in part (--only-stl or --layers): rc 1 if there is already some failure in what was checked (the "
            "1st line says PARTIAL), rc 2 if there is none; never rc 0 (and the accepted findings are not "
            f"evaluated). More: {ORDEN} explain codes.")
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
                    "sets levels (fails | to_review), groups, leaves the complete receipt in a file and prints a "
                    "summary of less than 8000 characters. An id is G-xx-… (group: a feature in its place and its "
                    "layers), F-xx-… (family of equal groups) or rule:NAME (relaxed rule). Accept with `accept "
                    "ID --receipt R --reason …`; an accepted finding expires if the fingerprint changes (geometry, "
                    "process or settings).",
        epilog=f"{AYUDA_RC}\nBy default inspect writes to <folder of the 3MF>/gcode_fino_<name>/ and reads the "
               "accepted findings from <folder of the 3MF>/<name>.accepted.json. Paths of the receipt and the "
               f"summary relative to --base (by default, the current folder).\n\nExample:\n  {ORDEN} inspect --3mf "
               f"part__sliced.3mf --stl part.stl --output job/part\n  {ORDEN} COMMAND --help for each "
               f"command\n  {ORDEN} explain [checks|rules|codes|fields]: what each check looks at, the "
               "rules with their value, default, origin and which way is stricter, the exit codes and what each "
               "field is")
    sp = p.add_subparsers(dest="command", required=True)
    m = _sub(sp, "inspect", "Analyzes the sliced 3MF, applies the accepted findings, saves the receipt and shows the "
                          "summary. By default it writes to <folder of the 3MF>/gcode_fino_<name of the 3MF>/ "
                          "(fine_gcode.json and process.json) and reads the accepted findings from <folder of the "
                          "3MF>/<name of the 3MF>.accepted.json.", AYUDA_RC,
             "inspect --3mf part__sliced.3mf --stl part.stl --output job/part --json")
    m.add_argument("--3mf", dest="tmf", required=True, type=Path, help="sliced 3MF (with Metadata/plate_1.gcode)")
    m.add_argument("--stl", action="append", type=Path, default=[], help="CAD of one piece (repeatable)")
    m.add_argument("--only-stl", dest="solo_stl", action="store_true", help="check only the pieces of the --stl files: PARTIAL "
                                                           "result (rc 1 if there are already failures in what was "
                                                           "checked, rc 2 if not; never rc 0)")
    m.add_argument("--process", dest="proceso", metavar="PROCESS", type=Path, help="process.json with the rules; if one is less strict than that of "
                                                "the 3MF, the gate gives rc 1 until `accept rule:NAME`")
    m.add_argument("--accepted", dest="aceptados", metavar="ACCEPTED", type=Path, help="file of accepted findings (by default <name of the "
                                                  "3MF>.accepted.json)")
    m.add_argument("--output", dest="salida", metavar="OUTPUT", type=Path, help="folder of the receipt (by default <folder of the "
                                               "3MF>/gcode_fino_<name>/)")
    m.add_argument("--base", type=Path, help=AYUDA_BASE)
    m.add_argument("--json", action="store_true", help="summary in JSON (always valid JSON, < 8000 characters)")
    m.add_argument("--worst", dest="peores", metavar="WORST", type=_entero(0), default=10, help="families shown in the summary")
    m.add_argument("--layers", dest="capas", metavar="LAYERS", type=_rango, help="only these layers A-B: PARTIAL result (rc 1 if there are already "
                                                "failures in what was checked, rc 2 if not; never rc 0)")
    m.add_argument("--processes", dest="procesos", metavar="PROCESSES", type=_entero(1), default=1, help="parallel processes")
    for o, t, n in (("--min-lines", int, "wall_min_lines"), ("--min-gap", float, "min_gap"),
                    ("--min-width", float, "min_line_width"), ("--detail-tolerance", float, "detail_tolerance"),
                    ("--min-detail", float, "min_detail"), ("--min-wall-length", float, "min_wall_length"),
                    ("--wall-zone", float, "wall_zone")):
        m.add_argument(o, type=t, help=f"changes the rule {n}; if this relaxes it, rc 1 until `accept rule:{n}`")
    m.add_argument("--infill-counts", dest="relleno_cuenta", action="store_true",
                   help="gap infill counts as a bead: it relaxes wall_min_lines (rc 1 until it is accepted)")
    r = _sub(sp, "summary", "Shows the summary of a saved receipt again, with the current accepted findings, "
                            "without recalculating.", AYUDA_RC, "summary job/part/fine_gcode.json")
    r.add_argument("recibo", metavar="receipt", type=Path)
    r.add_argument("--accepted", dest="aceptados", metavar="ACCEPTED", type=Path, help="by default, the one inspect used")
    r.add_argument("--base", type=Path, help=AYUDA_BASE)
    r.add_argument("--json", action="store_true")
    r.add_argument("--worst", dest="peores", metavar="WORST", type=_entero(0), default=10)
    c = _sub(sp, "query", "Filters and pages a saved receipt (findings, groups, families or zones), < 8000 "
                              "characters per page. A --group or --family that does not exist is an error.", AYUDA_RC_ORDEN,
             "query job/part/fine_gcode.json --level fails --what families")
    c.add_argument("recibo", metavar="receipt", type=Path)
    c.add_argument("--what", dest="que", choices=QUE, default="findings")
    c.add_argument("--type", dest="tipo", choices=REGLAS)
    c.add_argument("--layer", dest="capa", metavar="LAYER", type=int)
    c.add_argument("--layers", dest="capas", metavar="LAYERS", type=_rango)
    c.add_argument("--level", dest="nivel", choices=("fails", "to_review"))
    c.add_argument("--group", dest="grupo", metavar="GROUP")
    c.add_argument("--family", dest="familia", metavar="FAMILY")
    c.add_argument("--zone", dest="zona", metavar="ZONE", help="only what belongs to this zone (Z-…); with --what zones, the zone with its groups "
                                  "and families")
    c.add_argument("--limit", dest="limite", metavar="LIMIT", type=_entero(1), default=20, help="rows per page (≥ 1)")
    c.add_argument("--from", dest="desde", metavar="FROM", type=_entero(0), default=0, help="first row (≥ 0)")
    c.add_argument("--full", dest="completo", action="store_true", help="findings with all their detail (fewer fit per page)")
    c.add_argument("--base", type=Path, help=AYUDA_BASE)
    c.add_argument("--json", action="store_true")
    a = _sub(sp, "accept", "Accepts with a reason a group (G-…), a family (F-…: only its current groups; a new one "
                            "with the same signature is not accepted) or a relaxed rule (rule:NAME). It stores "
                            "the fingerprint and the worst measurement: it expires if the geometry, the process or "
                            "the slicing settings change, and it does not cover a group that gets worse. It writes "
                            "to --accepted (by default, the one inspect used).", AYUDA_RC_ORDEN,
             "accept G-hu-0123456789 --receipt job/part/fine_gcode.json --reason \"decorative groove\"")
    a.add_argument("id", help="G-xx-…, F-xx-… or rule:NAME")
    a.add_argument("--receipt", dest="recibo", metavar="RECEIPT", type=Path, required=True)
    a.add_argument("--reason", dest="motivo", metavar="REASON", required=True, help="required, not empty")
    a.add_argument("--accepted", dest="aceptados", metavar="ACCEPTED", type=Path)
    a.add_argument("--base", type=Path, help=AYUDA_BASE)
    la = _sub(sp, "accepted", "Lists the accepted findings and, with --receipt, whether they are still valid.", AYUDA_RC_ORDEN,
              "accepted --receipt job/part/fine_gcode.json")
    la.add_argument("--accepted", dest="aceptados", metavar="ACCEPTED", type=Path)
    la.add_argument("--receipt", dest="recibo", metavar="RECEIPT", type=Path)
    la.add_argument("--base", type=Path, help=AYUDA_BASE)
    ex = _sub(sp, "explain", "Explains the gate without checking anything: checks (what each one looks at "
                              "and with what method), rules (generated from gcode_fino.proceso: name, value, unit, "
                              "default, origin and which way is stricter; with --receipt, the value of that "
                              "receipt), codes (rc) or fields (what each field of the views is). Each topic, < "
                              "8000 characters.", AYUDA_RC_ORDEN, "explain rules")
    ex.add_argument("tema", nargs="?", choices=TEMAS)
    ex.add_argument("--receipt", dest="recibo", metavar="RECEIPT", type=Path, help="shows the value of each rule in this receipt")
    ex.add_argument("--base", type=Path, help=AYUDA_BASE)
    return p.parse_args(argv)


def _no_evaluable(texto: str, como_json: bool) -> str:
    linea = f"GATE gcode_fino {VERSION}: NOT EVALUABLE [rc 2] — {_recorta(texto, 3000)}"
    return json.dumps({"verdict": linea, "code": 2}, ensure_ascii=False) if como_json else linea + "\n"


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
    ruta_acept = Path(a.aceptados or tmf.resolve().parent / f"{tmf.stem}.accepted.json").resolve()
    try:
        _probar_escritura(salida)
    except OSError as e:
        print(_no_evaluable(f"cannot write to the output folder {mostrar(salida, base)}: {_disco(e, base)}; nothing "
                            "was analyzed", a.json))
        return 2
    op = {"min_lines": a.min_lines, "min_gap": a.min_gap, "min_width": a.min_width,
          "detail_tolerance": a.detail_tolerance, "min_detail": a.min_detail,
          "min_wall_length": a.min_wall_length, "wall_zone": a.wall_zone}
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
    return res["gate"]["code"]


def _guardada(res: dict | None, base: Path) -> Path | None:
    """El fichero de aceptados que usó mirar, leído relativo a la base."""
    g = ((res or {}).get("gate") or {}).get("accepted_file")
    return base / g if g else None


def main(argv=None) -> int:
    try:
        a = argumentos(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    base = a.base or Path.cwd()
    try:
        if a.command == "inspect":
            return _mirar(a, base)
        if a.command == "summary":
            res = leer_recibo(a.recibo, base)
            ruta = a.aceptados or _guardada(res, base)
            try:
                acept = leer_aceptados(ruta, mostrar(ruta, base)) if res.get("fingerprint") else []
            except Error as e:
                print(_no_evaluable(str(e), a.json))
                return 2
            evaluar(res, acept, ruta, base=base)
            print(resumen_json(res, a.peores) if a.json else resumen_texto(res, a.peores))
            return res["gate"]["code"]
        if a.command == "query":
            res = leer_recibo(a.recibo, base)
            q = consultar(res, a.que, tipo=a.tipo, capa=a.capa, capas=a.capas, nivel=a.nivel, grupo=a.grupo,
                          familia=a.familia, zona=a.zona, limite=a.limite, desde=a.desde)
            print(salida_consulta(q, a.que, completo=a.completo, como_json=a.json))
            return 0
        if a.command == "accept":
            print(aceptar(a.recibo, a.id, a.motivo, a.aceptados, base=base))
            return 0
        if a.command == "explain":
            print(explicar(a.tema, leer_recibo(a.recibo, base) if a.recibo else None))
            return 0
        if a.command == "accepted":
            res = leer_recibo(a.recibo, base) if a.recibo else None
            ruta = a.aceptados or _guardada(res, base)
            if not ruta:
                raise Error("pass --accepted FILE or --receipt RECEIPT")
            nombre = mostrar(ruta, base)
            lst = leer_aceptados(ruta, nombre)
            estado = {}
            if res is not None:
                evaluar(res, lst, ruta, base=base)
                P = res["gate"]
                estado.update({x["id"]: "still valid" for x in P["accepted"]})
                estado.update({x["id"]: "expired because of a change in " + " and ".join(x["by"]) + " — " +
                               "; ".join(x.get("detail") or []) for x in P["out_of_date"]})
                estado.update({x["id"]: NO_EVALUABLE_PARCIAL + ": it does not count" for x in P.get("not_evaluated") or []})
                estado.update({i: "no finding in the receipt" for i in P["accepted_without_finding"]})
            L = [f"{len(lst)} accepted in {nombre}; each one {CADUCA_SI} (stored fingerprint: geometry / process / "
                 "settings)"]
            for e in lst:
                h = e.get("fingerprint") or {}
                L.append(f"  {e['id']} ({e.get('type')}, {e.get('rule')}, findings: {e.get('findings')}) "
                         f"{estado.get(e['id'], '')} — “{e['reason'][:150]}” ({e['date']}) — fingerprint "
                         + " / ".join((h.get(k) or "—")[:12] for k in ("geometry", "process", "settings")))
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
