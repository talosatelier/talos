#!/usr/bin/env python3
"""Probeta: pared de 20 × 1,0 × 4 mm (caras en y = 15 e y = 16).

Misma forma que la pared de 1,0 de las pruebas anteriores del G-code y misma colocación relativa respecto de
`cubo_20` y `hueco_0_20`.

Uso: python test_parts/pared_1_0.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

GROSOR = 1.0
LARGO = 20.0
ALTO = 4.0

FICHA = {
    "name": "pared_1_0",
    "what_it_tests": "A wall 1.0 mm thick: only a few perimeters fit in it.",
    "upper_bounds": {"grosor_pared_mm": GROSOR, "largo_pared_mm": LARGO, "height_mm": ALTO},
    "case": None,
}


def generar(carpeta: Path) -> list[Path]:
    planta = box(-10.0, 15.0, -10.0 + LARGO, 15.0 + GROSOR)
    return _malla.escribir_partes(carpeta, {"pared_1_0": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("pared_1_0", generar, FICHA))
