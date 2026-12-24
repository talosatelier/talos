#!/usr/bin/env python3
"""Probeta: placa de 400 × 400 × 2 mm, mayor que cualquier cama razonable (la de 256 × 256 incluida). 12 triángulos.

Uso: python test_parts/bloque_mayor_que_la_cama.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

LADO = 400.0
ALTO = 2.0

FICHA = {
    "name": "bloque_mayor_que_la_cama",
    "what_it_tests": "A part 400 mm wide, which does not fit on the print bed.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO},
    "case": "pieza-no-cabe",
}


def generar(carpeta: Path) -> list[Path]:
    planta = box(0.0, 0.0, LADO, LADO)
    return _malla.escribir_partes(carpeta, {"bloque_mayor_que_la_cama": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("bloque_mayor_que_la_cama", generar, FICHA))
