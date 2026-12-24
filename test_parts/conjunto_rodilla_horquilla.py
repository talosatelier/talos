#!/usr/bin/env python3
"""Probeta de encaja (rodilla-con-hueco, encargo D1 caso A): la rodilla en horquilla (test_parts/_rodilla_horquilla.py)
con 0,25 mm de aire entre cada placa del muslo y cada brazo de la tibia y su cara: los doce tornillos cierran 0,25 mm
(`connection_with_gap`), y el brazo de la rueda loca (z = −26,25 a −22,75) se mete 0,75 mm en las zonas de cable del
XL330 (z = −23,5 a −19,5): «a mirar» (`assumed_zone_invaded`, la profundidad de la zona es un supuesto).

Uso: python test_parts/conjunto_rodilla_horquilla.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _rodilla_horquilla as H
else:
    import _malla
    import _rodilla as R
    import _rodilla_horquilla as H

FICHA = {
    "name": "conjunto_rodilla_horquilla",
    "what_it_tests": "Twelve screws that close a 0.25 mm gap, and the idler arm in the servo's cable "
                  "zones.",
    "upper_bounds": H.cotas(H.SERIE),
    "case": "rodilla-con-hueco",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: H.ficheros(H.SERIE))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_horquilla", generar, FICHA))
