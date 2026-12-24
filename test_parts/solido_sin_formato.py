#!/usr/bin/env python3
"""Probeta de medir: un fichero de texto que no es ni un STEP ni un STL escrito en `pieza.step` (desde la revisión
F2b-R, M4: el STL con extensión de STEP de solido_stl ya dice que es un STL).

Uso: python test_parts/solido_sin_formato.py --output DIR"""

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
    "name": "solido_sin_formato",
    "what_it_tests": "A file that is neither STEP nor STL where the STEP should be: it is not accepted.",
    "upper_bounds": {"bytes": 43},
    "case": "ni-step-ni-stl",
}
TEXTO = b"esto no es una pieza: ni un STEP ni un STL\n"


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, {S.SOLIDO: TEXTO})


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_sin_formato", generar, FICHA))
