#!/usr/bin/env python3
"""Auxiliar: pieza en OBJ (`pieza.obj`): un tetraedro en texto Wavefront OBJ, bien formado. Ni STL ni STEP: sirve para
que la orden diga que se exporte a STEP o a STL (decide por la extensión, no por la forma).

Uso: python test_parts/pieza_obj.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

TEXTO = """# probeta pieza_obj de TALOS: tetraedro
v 0 0 0
v 10 0 0
v 0 10 0
v 0 0 10
f 1 3 2
f 1 2 4
f 1 4 3
f 2 3 4
"""

FICHA = {
    "nombre": "pieza_obj",
    "que_prueba": "A part in a format the command does not accept (OBJ).",
    "cotas": {"vertices": 4, "caras": 4},
    "caso": "pieza-en-obj",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "pieza.obj", TEXTO.encode("ascii"))]


if __name__ == "__main__":
    sys.exit(_malla.principal("pieza_obj", generar, FICHA))
