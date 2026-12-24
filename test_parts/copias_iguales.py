#!/usr/bin/env python3
"""Probeta: dos copias iguales de un bloque de 10 × 10 × 3 mm, cada una en su STL (`copia_1` en y = 0…10, `copia_2`
en y = 15…25), partes de un mismo objeto. Un STL de cualquiera de las dos casa con las dos.

Uso: python test_parts/copias_iguales.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

LADO, ALTO, SEPARACION = 10.0, 3.0, 5.0

FICHA = {
    "name": "copias_iguales",
    "what_it_tests": "Two identical copies of a block as parts of one object: the receipt says which one each finding "
                  "is in.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO, "separacion_mm": SEPARACION},
    "case": None,
}


def generar(carpeta: Path) -> list[Path]:
    y2 = LADO + SEPARACION
    return _malla.escribir_partes(carpeta, {
        "copia_1": _malla.extruir(box(0.0, 0.0, LADO, LADO), ALTO),
        "copia_2": _malla.extruir(box(0.0, y2, LADO, y2 + LADO), ALTO),
    })


if __name__ == "__main__":
    sys.exit(_malla.principal("copias_iguales", generar, FICHA))
