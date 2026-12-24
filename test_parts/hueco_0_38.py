#!/usr/bin/env python3
"""Probeta: dos bloques de 10 × 10 × 3 mm separados por un hueco recto de 0,38 mm a lo largo de 10 mm.

Es el control de `hueco_0_38_tramo_0_20`: los mismos bloques sin el tramo estrecho. Caras del hueco en x = 0 y x = 0,38.

Uso: python test_parts/hueco_0_38.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import MultiPolygon, box

if __package__:
    from . import _malla
else:
    import _malla

HUECO = 0.38
LARGO = 10.0
ALTO = 3.0

FICHA = {
    "name": "hueco_0_38",
    "what_it_tests": "A uniform 0.38 mm gap between two bodies, above the gap minimum.",
    "upper_bounds": {"min_gap_mm": HUECO, "largo_hueco_mm": LARGO, "height_mm": ALTO, "bloque_mm": [10.0, LARGO, ALTO]},
    "case": "hueco-0-38-uniforme",
}


def generar(carpeta: Path) -> list[Path]:
    planta = MultiPolygon([box(-10.0, 0.0, 0.0, LARGO), box(HUECO, 0.0, 10.0, LARGO)])
    return _malla.escribir_partes(carpeta, {"hueco_0_38": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("hueco_0_38", generar, FICHA))
