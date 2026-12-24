#!/usr/bin/env python3
"""Probeta de aguanta (lengueta-entre-tornillos): una lengüeta de 18 × 2 mm con un cubo de 30 mm y 1 kg en la punta.

Uso: python test_parts/aguanta_lengueta.py --output DIR"""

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
    "name": "aguanta_lengueta",
    "what_it_tests": "The tongue bends across its thin side and does not hold between its screw holes, where the part "
                  "changes direction.",
    "upper_bounds": {"lengueta_mm": [18.0, 16.0, 2.0], "cubo_mm": 30.0, "mass_g": 1000.0},
    "case": "lengueta-entre-tornillos",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.lengueta)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_lengueta", generar, FICHA))
