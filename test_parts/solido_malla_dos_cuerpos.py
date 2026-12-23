#!/usr/bin/env python3
"""Probeta de medir: dos cajas con agujero separadas 10 mm en un solo `pieza.stl`.

Uso: python test_parts/solido_malla_dos_cuerpos.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

FICHA = {
    "name": "solido_malla_dos_cuerpos",
    "what_it_tests": "Two bodies in one STL are not one part.",
    "upper_bounds": {"solids": 2, "separacion_mm": 10.0},
    "case": "malla-stl-dos-cuerpos",
}

def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    vertices, caras = S.malla_caja_agujero()
    otra = (vertices + [S.CAJA_AGUJERO[0] + 10.0, 0.0, 0.0], caras)
    return S.dejar(carpeta, {S.PIEZA_STL: _malla.stl_binario(_malla.unir((vertices, caras), otra))})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_malla_dos_cuerpos", generar, FICHA))
