#!/usr/bin/env python3
"""Probeta de encaja (rodilla-tornillo-desalineado): el agujero de frente_1 en el muslo, en (8; 6,5), 1 mm de la fijación del servo
(8; 7,5) donde el conjunto pone el tornillo.

Uso: python test_parts/conjunto_rodilla_agujero_corrido.py --salida DIR"""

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
    "nombre": "conjunto_rodilla_agujero_corrido",
    "que_prueba": "El agujero del muslo está a 1 mm de la fijación del servo: el tornillo frente_1 pisa la pared.",
    "cotas": {**R.cotas(RODILLA), "agujero_frente_1_mm": [8, 6.5], "fijacion_frente_1_mm": [8, 7.5], "desvio_mm": 1.0},
    "caso": "rodilla-tornillo-desalineado",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_agujero_corrido", generar, FICHA))
