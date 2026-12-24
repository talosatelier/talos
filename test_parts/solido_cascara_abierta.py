#!/usr/bin/env python3
"""Probeta de medir: cinco de las seis caras del cubo de 20 mm cosidas en una cáscara, sin la sexta (en `pieza.step`):
no hay ningún sólido.

Uso: python test_parts/solido_cascara_abierta.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

CARAS = 5

FICHA = {
    "nombre": "solido_cascara_abierta",
    "que_prueba": "A shell that is not closed: no solid and no volume.",
    "cotas": {"lado_mm": 20.0, "caras": CARAS, "solidos": 0},
    "caso": "superficie-abierta",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    cascara = S._cq().Shell.makeShell(S.cubo().Faces()[:CARAS])
    return S.dejar(carpeta, {S.SOLIDO: S.texto_step(cascara)})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cascara_abierta", generar, FICHA))
