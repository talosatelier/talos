#!/usr/bin/env python3
"""Probeta de medir: dos sólidos separados en un mismo STEP (`pieza.step`): el cubo de 20 mm y una caja
[30, 40] × [0, 10] × [0, 10].

Uso: python test_parts/solido_dos_cuerpos.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

OTRA = (30, 0, 0, 40, 10, 10)

FICHA = {
    "name": "solido_dos_cuerpos",
    "what_it_tests": "Two solids in one STEP: they are not one part.",
    "upper_bounds": {"lado_mm": 20.0, "otra_caja_mm": list(OTRA), "solids": 2},
    "case": "dos-solidos",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    dos = S._cq().Compound.makeCompound([S.cubo(), S.caja(*OTRA)])
    return S.dejar(carpeta, {S.SOLIDO: S.texto_step(dos)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_dos_cuerpos", generar, FICHA))
