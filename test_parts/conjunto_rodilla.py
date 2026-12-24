#!/usr/bin/env python3
"""Probeta de encaja (rodilla-sana): la rodilla de serie de `_rodilla.py` (muslo, tibia, el XL330 y doce tornillos M2), con el
conjunto, los dos STEP en su sistema de impresión y la ficha del servo.

Uso: python test_parts/conjunto_rodilla.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.SERIE

FICHA = {
    "nombre": "conjunto_rodilla",
    "que_prueba": "The knee done right: it fits, to review only because the servo's datasheet is not measured.",
    "cotas": R.cotas(RODILLA),
    "caso": "rodilla-sana",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla", generar, FICHA))
