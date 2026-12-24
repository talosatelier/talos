#!/usr/bin/env python3
"""Probeta de medir: una L de 10 mm de grueso en `pieza.step`, un solo sólido: A = [0, 30] × [0, 10] × [0, 10] y
B = [0, 10] × [10, 30] × [0, 10] (`_solido.CAJAS_ELE`). Volumen 5 000 mm³ y centro de masas en (11, 11, 5), fuera
del centro de su caja (15, 15, 5).

Uso: python test_parts/solido_ele.py --output DIR"""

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
    "name": "solido_ele",
    "what_it_tests": "An L in STEP: the centre of mass and the inertia are those of the formula, not those of its box.",
    "upper_bounds": {"cajas_mm": [list(c) for c in S.CAJAS_ELE], "volume_mm3": 5000.0, "center_mm": [11.0, 11.0, 5.0],
              "centro_caja_mm": [15.0, 15.0, 5.0], "solids": 1},
    "case": "pieza-en-ele-centro-fuera",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.SOLIDO: S.texto_step(S.ele())})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_ele", generar, FICHA))
