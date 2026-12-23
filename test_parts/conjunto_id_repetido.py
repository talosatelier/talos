#!/usr/bin/env python3
"""Probeta de encaja (conjunto-id-repetido): la rodilla de serie con la tibia llamada también «muslo».

Uso: python test_parts/conjunto_id_repetido.py --salida DIR"""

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
    c["piezas"][1]["id"] = "muslo"
    return c


FICHA = {
    "nombre": "conjunto_id_repetido",
    "que_prueba": "Two bodies with the same identifier: the assembly is not valid.",
    "cotas": {"identificador_repetido": "muslo"},
    "caso": "conjunto-id-repetido",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(c=_conjunto()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_id_repetido", generar, FICHA))
