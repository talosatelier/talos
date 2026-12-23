#!/usr/bin/env python3
"""Probeta: bloque de 12 × 6 × 3 mm con una aleta de 0,09 mm de grueso que sale 0,3 mm de su cara y = 6.

Ningún cordón cabe en 0,09 mm: la aleta queda sin plástico en el G-code. La aleta va centrada en x = 0 (de −0,045 a
0,045) y se mete 0,01 mm en el bloque para que la planta sea un solo polígono.

Uso: python test_parts/aleta_0_09.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

import shapely
from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

GROSOR = 0.09
SALIENTE = 0.3
ALTO = 3.0

FICHA = {
    "nombre": "aleta_0_09",
    "que_prueba": "Una aleta de 0,09 mm de grueso, más fina que cualquier cordón.",
    "cotas": {"grosor_aleta_mm": GROSOR, "saliente_aleta_mm": SALIENTE, "alto_mm": ALTO, "bloque_mm": [12.0, 6.0, ALTO]},
    "caso": "aleta-0-09",
}


def generar(carpeta: Path) -> list[Path]:
    bloque = box(-1.5, 0.0, 10.5, 6.0)
    aleta = box(-GROSOR / 2, 6.0 - 0.01, GROSOR / 2, 6.0 + SALIENTE)
    planta = shapely.union_all([bloque, aleta])
    return _malla.escribir_partes(carpeta, {"aleta_0_09": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("aleta_0_09", generar, FICHA))
