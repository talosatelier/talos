#!/usr/bin/env python3
"""Probeta de aguanta (brazo-de-lado): una barra con un brazo de 4 × 3 mm que sale de un lado con 1 kg.

Uso: python test_parts/aguanta_brazo_de_lado.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _aguanta_formas as F
    from . import _malla
else:
    import _aguanta as PA
    import _aguanta_formas as F
    import _malla

FICHA = {
    "name": "aguanta_brazo_de_lado",
    "what_it_tests": "A loaded side arm, off the line between the plate and the tip: it does not hold at its root.",
    "upper_bounds": {"barra_ancho_mm": 20.0, "barra_grueso_mm": 3.0, "brazo_alto_mm": 4.0, "brazo_sale_mm": 14.0, "carga_g": 1000},
    "case": "brazo-de-lado",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.brazo_de_lado)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_brazo_de_lado", generar, FICHA))
