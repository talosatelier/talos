#!/usr/bin/env python3
"""Probeta de encaja (solido-sin-pasar): la rodilla de serie sin piezas/tibia.step; el caso pasa solo el muslo en `solidos`.

Uso: python test_parts/conjunto_rodilla_falta_solido.py --salida DIR"""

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
    "nombre": "conjunto_rodilla_falta_solido",
    "que_prueba": "The assembly names a STEP (piezas/tibia.step) that does not arrive in `solidos`.",
    "cotas": {"falta": R.TIBIA},
    "caso": "solido-sin-pasar",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(sin=(R.TIBIA,)))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_falta_solido", generar, FICHA))
