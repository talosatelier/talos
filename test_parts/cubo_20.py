#!/usr/bin/env python3
"""Probeta: bloque macizo de 20 × 20 × 4 mm con la esquina en (−40, 0, 0).

Misma forma que el cubo de 20 de las pruebas anteriores del G-code y misma colocación relativa respecto de
`pared_1_0` y `hueco_0_20`.

Uso: python test_parts/cubo_20.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

LADO = 20.0
ALTO = 4.0

FICHA = {
    "name": "cubo_20",
    "what_it_tests": "A solid reference block to slice next to other test parts.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO},
    "case": None,
}


def generar(carpeta: Path) -> list[Path]:
    planta = box(-40.0, 0.0, -40.0 + LADO, LADO)
    return _malla.escribir_partes(carpeta, {"cubo_20": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("cubo_20", generar, FICHA))
