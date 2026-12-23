#!/usr/bin/env python3
"""Probeta: hueco de 0,38 mm entre dos bloques de 10 × 10 × 3 mm con un tramo de 0,20 mm en los últimos 3 mm.

El bloque derecho tiene un escalón: su cara va en x = 0,38 de y = 0 a y = 7 y en x = 0,20 de y = 7 a y = 10. El ancho
medio del hueco (0,326 mm) pasa del mínimo de hueco y el mínimo (0,20) no: es lo que debe decidir.

Uso: python test_parts/hueco_0_38_tramo_0_20.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, box

if __package__:
    from . import _malla
else:
    import _malla

ANCHO = 0.38
ESTRECHO = 0.20
LARGO = 10.0
TRAMO = 3.0
ALTO = 3.0

FICHA = {
    "name": "hueco_0_38_tramo_0_20",
    "what_it_tests": "A 0.38 mm gap with a 0.20 mm stretch 3 mm long: the minimum width counts, not the average.",
    "upper_bounds": {"min_gap_mm": ESTRECHO, "ancho_resto_mm": ANCHO, "largo_tramo_mm": TRAMO, "largo_hueco_mm": LARGO,
              "height_mm": ALTO, "bloque_mm": [10.0, LARGO, ALTO]},
    "case": "hueco-0-38-con-tramo-0-20",
}


def generar(carpeta: Path) -> list[Path]:
    y = LARGO - TRAMO
    derecho = Polygon([(ANCHO, 0.0), (10.0, 0.0), (10.0, LARGO), (ESTRECHO, LARGO), (ESTRECHO, y), (ANCHO, y)])
    planta = MultiPolygon([box(-10.0, 0.0, 0.0, LARGO), derecho])
    return _malla.escribir_partes(carpeta, {"hueco_0_38_tramo_0_20": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("hueco_0_38_tramo_0_20", generar, FICHA))
