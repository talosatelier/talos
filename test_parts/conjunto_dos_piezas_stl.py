#!/usr/bin/env python3
"""Probeta de encaja (dos-piezas-en-stl, encargo F2b): las dos placas atornilladas de `conjunto_dos_piezas`, las dos
en STL (la malla que saca `medir` de cada STEP: 0,01 mm de cuerda, 0,1 rad). Mismo conjunto, mismo veredicto que en
STEP: «pasa», ahora por el motor de malla.

Uso: python test_parts/conjunto_dos_piezas_stl.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
    from . import conjunto_dos_piezas as D
else:
    import _malla
    import _rodilla as R
    import _solido as S
    import conjunto_dos_piezas as D

BASE = "piezas/base.stl"
TAPA = "piezas/tapa.stl"
PETICION = {"solidos": [BASE, TAPA], "fichas": []}       # lo que cambia el caso de la petición de la rodilla

FICHA = {
    "nombre": "conjunto_dos_piezas_stl",
    "que_prueba": "Las dos placas atornilladas, en STL: encaja limpio por el motor de malla, como en STEP.",
    "cotas": {**D.FICHA["cotas"], "malla": "la de medir: 0,01 mm de cuerda y 0,1 rad"},
    "caso": "dos-piezas-en-stl",
}


def ficheros() -> dict:
    out = {R.CONJUNTO: R.texto_json(D.conjunto()), D.BASE: S.texto_step(D.placa(4)), D.TAPA: S.texto_step(D.placa(3))}
    return R.en_stl(R.en_stl(out, D.BASE), D.TAPA)


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, ficheros)


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_dos_piezas_stl", generar, FICHA))
