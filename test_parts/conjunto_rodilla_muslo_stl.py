#!/usr/bin/env python3
"""Probeta de encaja (rodilla-muslo-en-stl, encargo F2b): la rodilla de serie con el muslo en STL (la malla que saca
`medir` de su STEP) y la tibia en STEP: los pares con el muslo van por el motor de malla y los cuatro tornillos del
muslo se miden sobre la malla. Mismo veredicto que en STEP: «a mirar» por la ficha del servo sin contrastar.

Uso: python test_parts/conjunto_rodilla_muslo_stl.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

MUSLO = "piezas/muslo.stl"
PETICION = {"solidos": [MUSLO, R.TIBIA]}                  # lo que cambia el caso de la petición de la rodilla

FICHA = {
    "nombre": "conjunto_rodilla_muslo_stl",
    "que_prueba": "La rodilla con el muslo en STL y la tibia en STEP: mismo veredicto que toda en STEP.",
    "cotas": {**R.cotas(), "malla": "la de medir: 0,01 mm de cuerda y 0,1 rad"},
    "caso": "rodilla-muslo-en-stl",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.en_stl(R.ficheros(), R.MUSLO))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_muslo_stl", generar, FICHA))
