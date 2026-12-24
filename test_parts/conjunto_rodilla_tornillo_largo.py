#!/usr/bin/env python3
"""Probeta de encaja (rodilla-tornillo-largo): M2x8 en el plato: atraviesa los 3 mm del brazo y entra 5 en el plato, donde el plano
de ROBOTIS da 3 mm de agujero.

Uso: python test_parts/conjunto_rodilla_tornillo_largo.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, tornillo_plato="M2x8")

FICHA = {
    "nombre": "conjunto_rodilla_tornillo_largo",
    "que_prueba": "An M2x8 in the output plate with the 3 mm arm goes in 5 mm where 3 fit.",
    "cotas": {**R.cotas(RODILLA), "tornillo_plato": RODILLA.tornillo_plato, "entra_mm": 5.0, "caben_mm": 3.0},
    "caso": "rodilla-tornillo-largo",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_tornillo_largo", generar, FICHA))
