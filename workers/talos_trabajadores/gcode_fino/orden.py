"""Orden de terminal del análisis crudo (código 1 = hay algún hallazgo, sin niveles).

Uso:  python -m talos_trabajadores.gcode_fino --3mf LAMINADO.3mf [--stl PIEZA.stl …] [--only-stl] [--json]
          [--output DIR] [--base DIR] [--min-lines 3] [--min-gap 0.4] [--min-width MM]
          [--detail-tolerance 0.1] [--min-detail 0.1] [--min-wall-length 1.0] [--wall-zone MM] [--infill-counts]
          [--layers A-B] [--limit 10] [--processes N]
      … --extract-stl DIR   escribe las mallas del 3MF (partes normales, en el marco de la cama) como STL y sale.
Salida: el recibo en texto (o en JSON con --json) por stdout; con --output, también DIR/fine_gcode.json y
DIR/gcode_fino.txt. Rutas del recibo relativas a --base (por defecto, --output; sin ninguna, la carpeta actual) si caen
dentro; si no, solo el nombre del fichero.
Código: 0 = miradas todas las comprobaciones en las capas pedidas, sin hallazgos; 1 = hay hallazgos; 2 = no evaluable
(entrada mala o alguna comprobación sin mirar; el motivo, también en stderr).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .analisis import analizar, ruta_para_recibo
from .lectura import NoEvaluable, leer_laminado
from .mallas import extraer_stl
from .texto import texto


def _rango(t: str) -> tuple:
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", t.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"“{t}”: A-B expected (layers from 1)")
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if b < a or a < 1:
        raise argparse.ArgumentTypeError(f"“{t}”: empty range")
    return a, b


def argumentos(argv=None):
    p = argparse.ArgumentParser(prog="python -m talos_trabajadores.gcode_fino",
                                description="RAW analysis of the G-code (rc 1 = there is some finding, without "
                                            "levels): it checks the G-code of a sliced 3MF layer by layer against "
                                            "the CAD. The levels, the accepted findings and the bounded output "
                                            "belong to the gate (puerta), which sits on top of this analysis.")
    p.add_argument("--3mf", dest="tmf", required=True, type=Path)
    p.add_argument("--stl", action="append", type=Path, default=[])
    p.add_argument("--json", action="store_true")
    p.add_argument("--output", dest="salida", metavar="OUTPUT", type=Path)
    p.add_argument("--base", type=Path, help="folder that the paths in the receipt are relative to (by default, "
                                             "--output; with neither, the current folder)")
    p.add_argument("--min-lines", dest="umbral_lineas", metavar="MIN_LINES", type=int)
    p.add_argument("--min-gap", dest="hueco_min", metavar="MIN_GAP", type=float)
    p.add_argument("--min-width", dest="ancho_min", metavar="MIN_WIDTH", type=float)
    p.add_argument("--detail-tolerance", dest="tolerancia_detalle", metavar="DETAIL_TOLERANCE", type=float)
    p.add_argument("--min-detail", dest="detalle_min", metavar="MIN_DETAIL", type=float)
    p.add_argument("--min-wall-length", dest="largo_pared_min", metavar="MIN_WALL_LENGTH", type=float)
    p.add_argument("--wall-zone", dest="zona_pared", metavar="WALL_ZONE", type=float)
    p.add_argument("--layers", dest="capas", metavar="LAYERS", type=_rango)
    p.add_argument("--limit", dest="limite", metavar="LIMIT", type=int, default=10)
    p.add_argument("--processes", dest="procesos", metavar="PROCESSES", type=int, default=1)
    p.add_argument("--extract-stl", dest="extraer_stl", metavar="EXTRACT_STL", type=Path)
    p.add_argument("--infill-counts", dest="relleno_cuenta", action="store_true",
                   help="a gap infill of width ≥ min_bead_width counts as a bead in walls")
    p.add_argument("--only-stl", dest="solo_stl", action="store_true",
                   help="check only the pieces that match the given --stl files (PARTIAL result if others are left)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    try:
        a = argumentos(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    base = a.base or a.salida or Path.cwd()
    if a.extraer_stl:
        try:
            fs = extraer_stl(leer_laminado(a.tmf, ruta_para_recibo(a.tmf, base)), a.extraer_stl)
        except NoEvaluable as e:
            print(f"Not evaluable: {e}.", file=sys.stderr)
            return 2
        print("\n".join(fs))
        return 0
    op = {"min_lines": a.umbral_lineas, "min_gap": a.hueco_min, "min_width": a.ancho_min,
          "detail_tolerance": a.tolerancia_detalle, "min_detail": a.detalle_min,
          "min_wall_length": a.largo_pared_min, "wall_zone": a.zona_pared}
    res = analizar(a.tmf, a.stl, op, capas=a.capas, procesos=max(1, a.procesos), solo_stl=a.solo_stl,
                   relleno_cuenta=a.relleno_cuenta, base=base)
    txt = texto(res, a.limite)
    js = json.dumps(res, indent=1, ensure_ascii=False, default=str)
    if a.salida:
        a.salida.mkdir(parents=True, exist_ok=True)
        (a.salida / "fine_gcode.json").write_text(js, encoding="utf-8")
        (a.salida / "fine_gcode.txt").write_text(txt, encoding="utf-8")
    print(js if a.json else txt)
    if res["code"] == 2:
        print(res["message"], file=sys.stderr)
    return res["code"]
