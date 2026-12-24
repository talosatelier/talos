#!/usr/bin/env python3
"""Probeta de simula (rodilla-sin-base): la rodilla de serie sin `base` en el conjunto (medidas sin laminado: se para antes).

Uso: python test_parts/simula_rodilla_sin_base.py --output DIR"""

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


def _conjunto() -> dict:
    c = R.conjunto()
    del c["base"]
    return c

FICHA = {
    "name": "simula_rodilla_sin_base",
    "what_it_tests": "Without a body fixed to the world.",
    "upper_bounds": {"base": None},
    "case": "rodilla-sin-base",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(c=_conjunto(), modo="no_mass"))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_sin_base", generar, FICHA))
