#!/usr/bin/env python3
"""Probeta: dos bloques de 10 × 10 × 3 mm, cada uno en su STL (`parte_a.stl`, `parte_b.stl`), separados por un hueco
recto de 0,38 mm a lo largo de 10 mm.

Son dos partes de un mismo objeto: se laminan juntas, cada una en su sitio relativo. Caras del hueco en x = 0 y
x = 0,38, como en `hueco_0_38`.

Uso: python test_parts/dos_partes.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

HUECO = 0.38
LARGO = 10.0
ALTO = 3.0

FICHA = {
    "name": "dos_partes",
    "what_it_tests": "Two STLs that are parts of the same object, separated by a 0.38 mm gap.",
    "upper_bounds": {"min_gap_mm": HUECO, "largo_hueco_mm": LARGO, "height_mm": ALTO, "bloque_mm": [10.0, LARGO, ALTO]},
    "case": "dos-partes-de-un-objeto",
}


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, {
        "parte_a": _malla.extruir(box(-10.0, 0.0, 0.0, LARGO), ALTO),
        "parte_b": _malla.extruir(box(HUECO, 0.0, HUECO + 10.0, LARGO), ALTO),
    })


if __name__ == "__main__":
    sys.exit(_malla.principal("dos_partes", generar, FICHA))
