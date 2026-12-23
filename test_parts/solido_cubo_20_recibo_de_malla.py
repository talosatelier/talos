#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step`, su malla (la que saca `medir`) en `mallas/pieza.stl` y, en
`recibos/pieza.se_imprime.json`, el recibo sintético de `se_imprime` de esa malla (`_solido.recibo_sintetico`): laminó
la malla, no el STEP.

Uso: python test_parts/solido_cubo_20_recibo_de_malla.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

GRAMOS = 9.5

FICHA = {
    "nombre": "solido_cubo_20_recibo_de_malla",
    "que_prueba": "El recibo de impresión de la malla del cubo, no de su STEP.",
    "cotas": {"lado_mm": 20.0, "gramos_pieza": GRAMOS},
    "caso": "impresion-sin-malla",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    step = S.texto_step(S.cubo())
    malla = S.malla_de_medir(step)
    return S.dejar(carpeta, {S.SOLIDO: step, S.MALLA: malla,
                             S.IMPRESION: S.recibo_sintetico(S.MALLA, malla, GRAMOS)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_recibo_de_malla", generar, FICHA))
