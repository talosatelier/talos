#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step`, su malla (la que saca `medir`) en `mallas/pieza.stl` y, en
`recibos/pieza.se_imprime.json`, el recibo sintético de `se_imprime` de esa malla (`_solido.recibo_sintetico`) con la
pieza pesando el doble que el cubo macizo: 2 × 8 cm³ × 1,26 g/cm³ (la densidad del recibo sintético).

Uso: python test_parts/solido_cubo_20_recibo_gordo.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

DENSIDAD = 1.26                          # g/cm³, la del recibo sintético (medir/_comun.G_MM)
GRAMOS = 2 * 8 * DENSIDAD

FICHA = {
    "nombre": "solido_cubo_20_recibo_gordo",
    "que_prueba": "A print receipt whose part weighs twice as much as the solid cube: it gives no mass.",
    "cotas": {"lado_mm": 20.0, "gramos_pieza": GRAMOS, "gramos_macizo": 8 * DENSIDAD},
    "caso": "laminado-pesa-mas-que-macizo",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    step = S.texto_step(S.cubo())
    malla = S.malla_de_medir(step)
    return S.dejar(carpeta, {S.SOLIDO: step, S.MALLA: malla,
                             S.IMPRESION: S.recibo_sintetico(S.MALLA, malla, GRAMOS)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_recibo_gordo", generar, FICHA))
