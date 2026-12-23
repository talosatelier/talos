#!/usr/bin/env python3
"""Probeta de encaja (stl-abierto, encargo F2b): la rodilla de serie con el muslo en STL al que le falta su último
triángulo (el contador de la cabecera dice uno menos: el fichero es coherente, la malla no cierra). Se rechaza con
unreadable_solid diciendo cuántas aristas quedan abiertas y dónde; no se repara.

Uso: python test_parts/conjunto_rodilla_stl_abierto.py --output DIR"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

MUSLO = "parts/muslo.stl"
PETICION = {"solids": [MUSLO, R.TIBIA]}                  # lo que cambia el caso de la petición de la rodilla

FICHA = {
    "name": "conjunto_rodilla_stl_abierto",
    "what_it_tests": "A part in STL with one triangle missing: rejected with unreadable_solid, without repairing it.",
    "upper_bounds": {"abierta": MUSLO, "triangulos_quitados": 1},
    "case": "stl-abierto",
}


def sin_ultimo(stl: bytes) -> bytes:
    """El STL binario sin su último triángulo, con el contador de la cabecera en uno menos."""
    n = struct.unpack("<I", stl[80:84])[0]
    return stl[:80] + struct.pack("<I", n - 1) + stl[84:84 + 50 * (n - 1)]


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.en_stl(R.ficheros(), R.MUSLO, cambiar=sin_ultimo))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_stl_abierto", generar, FICHA))
