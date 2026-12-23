#!/usr/bin/env python3
"""Probeta de aguanta (ranura-atravesada): una placa con una ranura de 13 × 5 mm atravesada.

Uso: python test_parts/aguanta_ranura_atravesada.py --output DIR"""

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
    "name": "aguanta_ranura_atravesada",
    "what_it_tests": "An adjustment slot across the load: at its ends the stress rises more than at a round hole.",
    "upper_bounds": {"placa_ancho_mm": 26.0, "placa_grueso_mm": 3.0, "ranura_d_mm": 5.0, "ranura_entre_centros_mm": 8.0, "tira_kg": 8.9},
    "case": "ranura-atravesada",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.ranura_atravesada)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_ranura_atravesada", generar, FICHA))
