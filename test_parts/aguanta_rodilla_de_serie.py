#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-de-serie): la rodilla de serie de `_rodilla.py` (la de encaja y simula) con impresiones sintéticas:
la tibia se imprime de pie y con relleno del 15 %, y el rebaje bajo su brazo delantero deja 1,4 mm.

Uso: python test_parts/aguanta_rodilla_de_serie.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R
    import _solido as S

FICHA = {
    "name": "aguanta_rodilla_de_serie",
    "what_it_tests": "The default knee does not hold: the front arm of the tibia, standing and with 1.4 mm in the "
                  "recess, at the stall torque.",
    "upper_bounds": dict(R.cotas(), rebaje_grosor_mm=1.4, tibia="standing, 15 % infill"),
    "case": "rodilla-de-serie",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros())

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_de_serie", generar, FICHA))
