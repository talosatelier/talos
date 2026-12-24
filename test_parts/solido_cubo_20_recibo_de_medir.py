#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step`, su malla (la que saca `medir`) en `meshes/pieza.stl` y, en
`receipts/pieza.prints.json`, el recibo de `medir` de verdad de ese STEP (`_solido.recibo_de_medir`), no uno de
`se_imprime`.

Uso: python test_parts/solido_cubo_20_recibo_de_medir.py --output DIR"""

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
    "name": "solido_cubo_20_recibo_de_medir",
    "what_it_tests": "A receipt from another command (measure) where the prints one should be.",
    "upper_bounds": {"lado_mm": 20.0},
    "case": "recibo-de-otra-orden",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    step = S.texto_step(S.cubo())
    return S.dejar(carpeta, {S.SOLIDO: step, S.MALLA: S.malla_de_medir(step), S.IMPRESION: S.recibo_de_medir(step)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_recibo_de_medir", generar, FICHA))
