#!/usr/bin/env python3
"""Probeta de simula (solido-sin-pasar): la rodilla de serie sin el STEP de la tibia (el conjunto lo nombra y el caso no lo pasa en `solidos`).

Uso: python test_parts/simula_rodilla_falta_solido.py --salida DIR"""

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
    "nombre": "simula_rodilla_falta_solido",
    "que_prueba": "The assembly names a STEP (piezas/tibia.step) that does not arrive in `solidos`.",
    "cotas": {"falta": R.TIBIA},
    "caso": "solido-sin-pasar",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(modo="sin_masa", sin=(R.TIBIA,)))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_falta_solido", generar, FICHA))
