#!/usr/bin/env python3
"""Probeta de aguanta (hueco-de-lados-torcidos): un hueco entre dos lados de 4 mm que se abren a 45° y se vuelven a juntar.

Uso: python test_parts/aguanta_hueco_torcido.py --salida DIR"""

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
    "nombre": "aguanta_hueco_torcido",
    "que_prueba": "The two sides bend each on its own, and beam sections cannot tell by how much: no safety factor is "
                  "given.",
    "cotas": {"lado_mm": 4.0, "grueso_mm": 5.0, "abre_mm": 16.0, "masa_g": 1000.0},
    "caso": "hueco-de-lados-torcidos",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, F.marco)


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_hueco_torcido", generar, FICHA))
