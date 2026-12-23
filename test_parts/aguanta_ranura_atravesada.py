#!/usr/bin/env python3
"""Probeta de aguanta (ranura-atravesada): una placa con una ranura de 13 × 5 mm atravesada.

Uso: python test_parts/aguanta_ranura_atravesada.py --salida DIR"""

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
    "nombre": "aguanta_ranura_atravesada",
    "que_prueba": "Una ranura de ajuste atravesada a la carga: en sus puntas la tensión sube más que en un agujero redondo.",
    "cotas": {"placa_ancho_mm": 26.0, "placa_grueso_mm": 3.0, "ranura_d_mm": 5.0, "ranura_entre_centros_mm": 8.0, "tira_kg": 8.9},
    "caso": "ranura-atravesada",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.ranura_atravesada)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_ranura_atravesada", generar, FICHA))
