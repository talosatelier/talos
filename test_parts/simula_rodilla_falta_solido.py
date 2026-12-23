#!/usr/bin/env python3
"""Probeta de simula (solido-sin-pasar): la rodilla de serie sin el STEP de la tibia (el conjunto lo nombra y el caso no lo pasa en `solidos`).

Uso: python test_parts/simula_rodilla_falta_solido.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _simula as PS
    from . import _solido as S
else:
    import _malla
    import _rodilla as R
    import _simula as PS
    import _solido as S

FICHA = {
    "name": "simula_rodilla_falta_solido",
    "what_it_tests": "The assembly names a STEP (parts/tibia.step) that does not arrive in `solids`.",
    "upper_bounds": {"missing": R.TIBIA},
    "case": "solido-sin-pasar",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(modo="no_mass", sin=(R.TIBIA,)))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_falta_solido", generar, FICHA))
