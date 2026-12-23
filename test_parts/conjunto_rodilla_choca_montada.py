#!/usr/bin/env python3
"""Probeta de encaja (rodilla-choca-montada): el puente de la tibia en y = 8 a 12 en vez de 30 a 34: atraviesa el cuerpo del servo
(y ≤ 9,5) en x = −6 a 6 y z = −19,5 a 3,5, 12 × 1,5 × 23 = 414 mm³.

Uso: python test_parts/conjunto_rodilla_choca_montada.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, puente_y=(8.0, 12.0))

FICHA = {
    "name": "conjunto_rodilla_choca_montada",
    "what_it_tests": "The tibia cuts into the body of the servo in the assembled position.",
    "upper_bounds": {**R.cotas(RODILLA), "puente_y_mm": list(RODILLA.puente_y), "volumen_en_el_servo_mm3": 414.0},
    "case": "rodilla-choca-montada",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_choca_montada", generar, FICHA))
