#!/usr/bin/env python3
"""Probeta de encaja (rodilla-muslo-en-stl, encargo F2b): la rodilla de serie con el muslo en STL (la malla que saca
`medir` de su STEP) y la tibia en STEP: los pares con el muslo van por el motor de malla y los cuatro tornillos del
muslo se miden sobre la malla. Mismo veredicto que en STEP: «a mirar» por la ficha del servo sin contrastar.

Uso: python test_parts/conjunto_rodilla_muslo_stl.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

MUSLO = "parts/muslo.stl"
PETICION = {"solids": [MUSLO, R.TIBIA]}                  # lo que cambia el caso de la petición de la rodilla

FICHA = {
    "name": "conjunto_rodilla_muslo_stl",
    "what_it_tests": "The knee with the thigh in STL and the tibia in STEP: same verdict as all in STEP.",
    "upper_bounds": {**R.cotas(), "mesh": "the one from measure: 0.01 mm chord and 0.1 rad"},
    "case": "rodilla-muslo-en-stl",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.en_stl(R.ficheros(), R.MUSLO))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_muslo_stl", generar, FICHA))
