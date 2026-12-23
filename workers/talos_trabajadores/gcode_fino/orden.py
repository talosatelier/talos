"""Orden de terminal del análisis crudo (código 1 = hay algún hallazgo, sin niveles).

Uso:  python -m talos_trabajadores.gcode_fino --3mf LAMINADO.3mf [--stl PIEZA.stl …] [--solo-stl] [--json]
          [--salida DIR] [--base DIR] [--umbral-lineas 3] [--hueco-min 0.4] [--ancho-min MM]
          [--tolerancia-detalle 0.1] [--detalle-min 0.1] [--largo-pared-min 1.0] [--zona-pared MM] [--relleno-cuenta]
          [--capas A-B] [--limite 10] [--procesos N]
      … --extraer-stl DIR   escribe las mallas del 3MF (partes normales, en el marco de la cama) como STL y sale.
Salida: el recibo en texto (o en JSON con --json) por stdout; con --salida, también DIR/gcode_fino.json y
DIR/gcode_fino.txt. Rutas del recibo relativas a --base (por defecto, --salida; sin ninguna, la carpeta actual) si caen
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
    p.add_argument("--salida", type=Path)
    p.add_argument("--base", type=Path, help="folder that the paths in the receipt are relative to (by default, "
                                             "--salida; with neither, the current folder)")
    p.add_argument("--umbral-lineas", type=int)
    p.add_argument("--hueco-min", type=float)
    p.add_argument("--ancho-min", type=float)
    p.add_argument("--tolerancia-detalle", type=float)
    p.add_argument("--detalle-min", type=float)
    p.add_argument("--largo-pared-min", type=float)
    p.add_argument("--zona-pared", type=float)
    p.add_argument("--capas", type=_rango)
    p.add_argument("--limite", type=int, default=10)
    p.add_argument("--procesos", type=int, default=1)
    p.add_argument("--extraer-stl", type=Path)
    p.add_argument("--relleno-cuenta", action="store_true",
                   help="a gap infill of width ≥ min_bead_width counts as a bead in paredes")
    p.add_argument("--solo-stl", action="store_true",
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
    op = {"umbral_lineas": a.umbral_lineas, "hueco_min": a.hueco_min, "ancho_min": a.ancho_min,
          "tolerancia_detalle": a.tolerancia_detalle, "detalle_min": a.detalle_min,
          "largo_pared_min": a.largo_pared_min, "zona_pared": a.zona_pared}
    res = analizar(a.tmf, a.stl, op, capas=a.capas, procesos=max(1, a.procesos), solo_stl=a.solo_stl,
                   relleno_cuenta=a.relleno_cuenta, base=base)
    txt = texto(res, a.limite)
    js = json.dumps(res, indent=1, ensure_ascii=False, default=str)
    if a.salida:
        a.salida.mkdir(parents=True, exist_ok=True)
        (a.salida / "gcode_fino.json").write_text(js, encoding="utf-8")
        (a.salida / "gcode_fino.txt").write_text(txt, encoding="utf-8")
    print(js if a.json else txt)
    if res["codigo"] == 2:
        print(res["mensaje"], file=sys.stderr)
    return res["codigo"]
