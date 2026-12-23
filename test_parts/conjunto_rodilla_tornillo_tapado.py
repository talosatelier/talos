#!/usr/bin/env python3
"""Probeta de encaja (rodilla-tornillo-tapado): la barra del brazo delantero de 21 mm de ancho (x = −10,5 a 10,5): pasa por encima de
las cabezas de frente_1 y frente_2 con 0,5 mm de aire (rebaje hasta z = 8,1, cabezas hasta 7,6), así que montada no
choca, pero esos tornillos, que van después de la tibia, no tienen por dónde entrar.

Uso: python test_parts/conjunto_rodilla_tornillo_tapado.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, barra_ancho_delantera=21.0)

FICHA = {
    "nombre": "conjunto_rodilla_tornillo_tapado",
    "que_prueba": "Un tornillo no tiene camino de entrada: la tibia tapa su cabeza.",
    "cotas": {**R.cotas(RODILLA), "barra_ancho_delantera_mm": RODILLA.barra_ancho_delantera},
    "caso": "rodilla-tornillo-tapado",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_tornillo_tapado", generar, FICHA))
