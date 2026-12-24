#!/usr/bin/env python3
"""Probeta de aguanta (placa-con-agujero): una placa de 20 × 3 mm con un agujero de Ø8 de la que tiran 9 kg.

Uso: python test_parts/aguanta_placa_con_agujero.py --output DIR"""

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
    "name": "aguanta_placa_con_agujero",
    "what_it_tests": "The plate does not hold at the edge of the hole: the net section gives 2.45 MPa and the hole "
                  "raises it 2.24 times.",
    "upper_bounds": {"placa_mm": [20.0, 80.0, 3.0], "hole_d_mm": 8.0, "mass_g": 9000.0},
    "case": "placa-con-agujero",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.placa_con_agujero)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_placa_con_agujero", generar, FICHA))
