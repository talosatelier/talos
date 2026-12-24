#!/usr/bin/env python3
"""Probeta de medir: la caja con agujero en `pieza.stl` sin su primer triángulo: una malla abierta
(tres aristas con un solo triángulo).

Uso: python test_parts/solido_malla_abierta.py --output DIR"""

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
    "name": "solido_malla_abierta",
    "what_it_tests": "A mesh with one triangle missing is not a solid.",
    "upper_bounds": {"triangulos_quitados": 1, "aristas_abiertas": 3},
    "case": "malla-stl-abierta",
}

def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    vertices, caras = S.malla_caja_agujero()
    return S.dejar(carpeta, {S.PIEZA_STL: _malla.stl_binario((vertices, caras[1:]))})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_malla_abierta", generar, FICHA))
