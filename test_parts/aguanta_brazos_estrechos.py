#!/usr/bin/env python3
"""Probeta de aguanta (brazos-estrechos): la rodilla sana con los brazos de la tibia de 10,6 mm en vez de 12.

Uso: python test_parts/aguanta_brazos_estrechos.py --output DIR"""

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
    "name": "aguanta_brazos_estrechos",
    "what_it_tests": "The arms do not hold at their root, next to the disc of the plate: the beam gives 9.26 MPa and "
                  "the corner raises it.",
    "upper_bounds": {"barra_ancho_mm": 10.6, "barra_grueso_mm": 3.0, "disco_d_mm": 18.0},
    "case": "brazos-estrechos",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.brazos_estrechos)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_brazos_estrechos", generar, FICHA))
