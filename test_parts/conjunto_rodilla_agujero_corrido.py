#!/usr/bin/env python3
"""Probeta de encaja (rodilla-tornillo-desalineado): el agujero de frente_1 en el muslo, en (8; 6,5), 1 mm de la fijación del servo
(8; 7,5) donde el conjunto pone el tornillo.

Uso: python test_parts/conjunto_rodilla_agujero_corrido.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, agujeros_muslo=((8, 6.5),) + R.SERIE.agujeros_muslo[1:])

FICHA = {
    "name": "conjunto_rodilla_agujero_corrido",
    "what_it_tests": "The thigh hole is 1 mm away from the servo's fixing: screw frente_1 runs into the wall.",
    "upper_bounds": {**R.cotas(RODILLA), "agujero_frente_1_mm": [8, 6.5], "fijacion_frente_1_mm": [8, 7.5], "deviation_mm": 1.0},
    "case": "rodilla-tornillo-desalineado",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_agujero_corrido", generar, FICHA))
