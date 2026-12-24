#!/usr/bin/env python3
"""Probeta de medir: la caja de 30 × 20 × 10 con un agujero de Ø6 (polígono de 64 lados) en STL
binario, en `pieza.stl`: la pieza llega como malla.

Uso: python test_parts/solido_malla_caja.py --output DIR"""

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
    "name": "solido_malla_caja",
    "what_it_tests": "A part in STL: the polyhedron is measured without going through OCCT.",
    "upper_bounds": {"box_mm": [30.0, 20.0, 10.0], "hole_d_mm": 6.0,
              "lados_agujero": 64, "volume_mm3": round(S.volumen_caja_agujero(), 6)},
    "case": "malla-stl-sin-laminar",
}

def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.PIEZA_STL: S.stl_caja_agujero()})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_malla_caja", generar, FICHA))
