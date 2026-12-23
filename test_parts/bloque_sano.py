#!/usr/bin/env python3
"""Probeta: bloque macizo de 20 × 20 × 4 mm, sin pared, hueco ni detalle fino.

Uso: python test_parts/bloque_sano.py --output DIR"""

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
    "name": "bloque_sano",
    "what_it_tests": "A solid block with nothing thin: what is looked at in it does not depend on the geometry.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO},
    "case": "parcial-sin-fallas",
}


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, {"bloque_sano": _malla.extruir(box(0.0, 0.0, LADO, LADO), ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("bloque_sano", generar, FICHA))
