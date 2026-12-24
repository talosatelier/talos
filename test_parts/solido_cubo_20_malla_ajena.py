#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step` y, en `meshes/pieza.stl`, la malla que saca `medir` del cubo de
21 mm (otro sólido).

Uso: python test_parts/solido_cubo_20_malla_ajena.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

LADO_MALLA = 21.0

FICHA = {
    "name": "solido_cubo_20_malla_ajena",
    "what_it_tests": "The mesh of a 21 mm cube next to the STEP of the 20 mm one: it does not belong to this solid.",
    "upper_bounds": {"lado_mm": 20.0, "lado_malla_mm": LADO_MALLA},
    "case": "malla-de-otro-solido",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.SOLIDO: S.texto_step(S.cubo()),
                             S.MALLA: S.malla_de_medir(S.texto_step(S.cubo(LADO_MALLA)))})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_malla_ajena", generar, FICHA))
