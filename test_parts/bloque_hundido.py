#!/usr/bin/env python3
"""Probeta: bloque macizo de 20 × 20 × 4 mm con z de −2 a 2, medio hundido bajo la cama: lo que da una caja de CAD
centrada en el origen exportada tal cual. Bambu Studio 02.08.02.61 lamina solo la mitad de encima (10 capas en vez de
20) sin decir nada; la orden tiene que pararlo antes de laminar.

Uso: python test_parts/bloque_hundido.py --output DIR"""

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
Z_MIN = -2.0

FICHA = {
    "name": "bloque_hundido",
    "what_it_tests": "A part whose lowest point is below the print bed (z = −2): it does not rest on it and is not "
                  "sliced.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO, "z_min_mm": Z_MIN},
    "case": "bloque-hundido",
}


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, {"bloque_hundido": _malla.extruir(box(0.0, 0.0, LADO, LADO), ALTO, Z_MIN)})


if __name__ == "__main__":
    sys.exit(_malla.principal("bloque_hundido", generar, FICHA))
