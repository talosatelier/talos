#!/usr/bin/env python3
"""Probeta de encaja (rodilla-tornillo-corto): M2x5 en el muslo: atraviesa los 2,5 mm de la placa y entra 2,5 en el servo, sin pasar de
los 3,5 mm de tramo libre de la fijación frente_n.

Uso: python test_parts/conjunto_rodilla_tornillo_corto.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, tornillo_muslo="M2x5")

FICHA = {
    "name": "conjunto_rodilla_tornillo_corto",
    "what_it_tests": "A thigh screw that stays in the free stretch of the fixing: it does not reach where it grips.",
    "upper_bounds": {**R.cotas(RODILLA), "tornillo_muslo": RODILLA.tornillo_muslo, "goes_in_mm": 2.5, "free_length_mm": 3.5},
    "case": "rodilla-tornillo-corto",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_tornillo_corto", generar, FICHA))
