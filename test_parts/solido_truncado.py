#!/usr/bin/env python3
"""Probeta de medir: la primera mitad de los bytes del STEP de `solido_cubo_20` en `pieza.step` (empieza como un STEP
y acaba a medias, sin END-ISO-10303-21).

Uso: python test_parts/solido_truncado.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

FRACCION = 0.5

FICHA = {
    "name": "solido_truncado",
    "what_it_tests": "A STEP cut halfway: it does not read as a solid.",
    "upper_bounds": {"lado_mm": 20.0, "fraccion_de_bytes": FRACCION},
    "case": "step-truncado",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    entero = S.texto_step(S.cubo())
    return S.dejar(carpeta, {S.SOLIDO: entero[:int(len(entero) * FRACCION)]})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_truncado", generar, FICHA))
