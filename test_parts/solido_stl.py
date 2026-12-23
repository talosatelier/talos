#!/usr/bin/env python3
"""Probeta de medir: el STL binario del cubo de 20 mm (la malla que saca `medir` de su STEP) escrito en `pieza.step`:
la extensión es la de un STEP y los bytes, los de un STL.

Uso: python test_parts/solido_stl.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

FICHA = {
    "nombre": "solido_stl",
    "que_prueba": "An STL where the STEP should be: it is not a STEP.",
    "cotas": {"lado_mm": 20.0},
    "caso": "stl-como-solido",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.SOLIDO: S.malla_de_medir(S.texto_step(S.cubo()))})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_stl", generar, FICHA))
