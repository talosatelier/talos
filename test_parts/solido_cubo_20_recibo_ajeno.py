#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step`, su malla (la que saca `medir`) en `mallas/pieza.stl` y, en
`recibos/pieza.se_imprime.json`, el recibo sintético de `se_imprime` de la malla del cubo de 21 mm
(`_solido.recibo_sintetico`): laminó otra malla.

Uso: python test_parts/solido_cubo_20_recibo_ajeno.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

LADO_LAMINADO = 21.0
GRAMOS = 9.5

FICHA = {
    "nombre": "solido_cubo_20_recibo_ajeno",
    "que_prueba": "The print receipt of another mesh (that of the 21 mm cube) next to that of the 20 mm cube.",
    "cotas": {"lado_mm": 20.0, "lado_laminado_mm": LADO_LAMINADO, "gramos_pieza": GRAMOS},
    "caso": "impresion-de-otra-malla",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    step = S.texto_step(S.cubo())
    otra = S.malla_de_medir(S.texto_step(S.cubo(LADO_LAMINADO)))
    return S.dejar(carpeta, {S.SOLIDO: step, S.MALLA: S.malla_de_medir(step),
                             S.IMPRESION: S.recibo_sintetico(S.MALLA, otra, GRAMOS)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_recibo_ajeno", generar, FICHA))
