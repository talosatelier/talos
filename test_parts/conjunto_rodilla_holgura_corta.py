#!/usr/bin/env python3
"""Probeta de encaja (rodilla-holgura-corta): la placa del muslo de 2,8 mm (z = 3,5 a 6,3) en vez de 2,5: quedan 0,2 mm hasta el
brazo delantero de la tibia (z = 6,5), y la holgura muslo_tibia pide 0,5. Los tornillos del muslo suben con la placa.

Uso: python test_parts/conjunto_rodilla_holgura_corta.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, muslo_grosor=2.8)

FICHA = {
    "name": "conjunto_rodilla_holgura_corta",
    "what_it_tests": "The clearance declared between thigh and tibia measures 0.2 mm, less than its minimum of 0.5.",
    "upper_bounds": {**R.cotas(RODILLA)},
    "case": "rodilla-holgura-corta",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_holgura_corta", generar, FICHA))
