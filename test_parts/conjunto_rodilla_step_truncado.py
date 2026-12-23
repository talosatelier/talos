#!/usr/bin/env python3
"""Probeta de encaja (step-truncado): la rodilla de serie con piezas/tibia.step cortado por la mitad de sus bytes.

Uso: python test_parts/conjunto_rodilla_step_truncado.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

FICHA = {
    "nombre": "conjunto_rodilla_step_truncado",
    "que_prueba": "Un sólido del conjunto cortado a medias.",
    "cotas": {"cortado": R.TIBIA, "fraccion": 0.5},
    "caso": "step-truncado",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(cambiar={R.TIBIA: lambda b: b[:len(b) // 2]}))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_step_truncado", generar, FICHA))
