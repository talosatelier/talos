#!/usr/bin/env python3
"""Probeta de aguanta (brazo-de-lado): una barra con un brazo de 4 × 3 mm que sale de un lado con 1 kg.

Uso: python test_parts/aguanta_brazo_de_lado.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _aguanta_formas as F
    from . import _malla
else:
    import _aguanta as PA
    import _aguanta_formas as F
    import _malla

FICHA = {
    "nombre": "aguanta_brazo_de_lado",
    "que_prueba": "Un brazo lateral con carga, fuera de la recta entre el plato y la punta: no aguanta en su arranque.",
    "cotas": {"barra_ancho_mm": 20.0, "barra_grueso_mm": 3.0, "brazo_alto_mm": 4.0, "brazo_sale_mm": 14.0, "carga_g": 1000},
    "caso": "brazo-de-lado",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.brazo_de_lado)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_brazo_de_lado", generar, FICHA))
