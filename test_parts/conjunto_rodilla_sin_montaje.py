#!/usr/bin/env python3
"""Probeta de encaja (rodilla-sin-montaje): la rodilla de serie con el conjunto sin `assembly_steps`.

Uso: python test_parts/conjunto_rodilla_sin_montaje.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R


def _conjunto() -> dict:
    c = R.conjunto()
    del c["assembly_steps"]
    return c


FICHA = {
    "name": "conjunto_rodilla_sin_montaje",
    "what_it_tests": "Without assembly steps there is no «passes»: not colliding once assembled does not mean it can be "
                  "assembled.",
    "upper_bounds": {**R.cotas(R.SERIE), "pasos_de_montaje": 0},
    "case": "rodilla-sin-montaje",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(c=_conjunto()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_sin_montaje", generar, FICHA))
