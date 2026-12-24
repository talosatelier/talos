#!/usr/bin/env python3
"""Probeta: lámina de 20 × 20 × 0,05 mm, más fina que la primera capa del proyecto neutro (0,2 mm). Bambu Studio
02.08.02.61 no la lamina (sale con 156: «found slicing or export error for partplate 1») sin que lo cause ningún
ajuste pedido.

Uso: python test_parts/lamina_0_05.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

LADO = 20.0
ALTO = 0.05

FICHA = {
    "name": "lamina_0_05",
    "what_it_tests": "A part thinner than the first layer: the slicer produces no layer from it.",
    "upper_bounds": {"lado_mm": LADO, "height_mm": ALTO},
    "case": "lamina-mas-fina-que-una-capa",
}


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, {"lamina_0_05": _malla.extruir(box(0.0, 0.0, LADO, LADO), ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("lamina_0_05", generar, FICHA))
