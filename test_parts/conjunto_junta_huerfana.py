#!/usr/bin/env python3
"""Probeta de encaja (junta-a-cuerpo-que-no-existe): la rodilla de serie con la junta rodilla apuntando a un hijo «pie» que no está en el
conjunto.

Uso: python test_parts/conjunto_junta_huerfana.py --output DIR"""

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
    c["joints"][0]["child"] = "pie"
    return c


FICHA = {
    "name": "conjunto_junta_huerfana",
    "what_it_tests": "A joint whose child is not in the assembly: the assembly is not valid.",
    "upper_bounds": {"hijo_de_la_junta": "pie"},
    "case": "junta-a-cuerpo-que-no-existe",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(c=_conjunto()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_junta_huerfana", generar, FICHA))
