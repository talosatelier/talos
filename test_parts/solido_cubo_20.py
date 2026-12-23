#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm (centrado en x e y, apoyado en z = 0) en `pieza.step`, un solo sólido.

Uso: python test_parts/solido_cubo_20.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

LADO = 20.0

FICHA = {
    "nombre": "solido_cubo_20",
    "que_prueba": "Un cubo de 20 mm en STEP: 8 000 mm³ con el centro de masas en su centro.",
    "cotas": {"lado_mm": LADO, "volumen_mm3": LADO ** 3, "centro_mm": [0.0, 0.0, LADO / 2], "solidos": 1},
    "caso": "cubo-sin-laminar",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.SOLIDO: S.texto_step(S.cubo(LADO))})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20", generar, FICHA))
