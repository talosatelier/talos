#!/usr/bin/env python3
"""Probeta de encaja (solido-sin-pasar): la rodilla de serie sin parts/tibia.step; el caso pasa solo el muslo en `solidos`.

Uso: python test_parts/conjunto_rodilla_falta_solido.py --output DIR"""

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
    "name": "conjunto_rodilla_falta_solido",
    "what_it_tests": "The assembly names a STEP (parts/tibia.step) that does not arrive in `solids`.",
    "upper_bounds": {"missing": R.TIBIA},
    "case": "solido-sin-pasar",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(sin=(R.TIBIA,)))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_falta_solido", generar, FICHA))
