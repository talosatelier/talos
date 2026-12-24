#!/usr/bin/env python3
"""Auxiliar: fichero de reglas con min_gap relajado (`hueco_min_relajado.json`): 0,35 mm en vez de los 0,4 de serie
(sigue por encima de min_printable_gap, 0,3). Las demás reglas, las de serie.

Uso: python test_parts/reglas_hueco_min_relajado.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

HUECO_MIN = 0.35

FICHA = {
    "name": "reglas_hueco_min_relajado",
    "what_it_tests": "A rule relaxed from the default one (min_gap 0.35 mm instead of 0.4) that nobody has accepted.",
    "upper_bounds": {"min_gap_mm": HUECO_MIN, "hueco_min_de_serie_mm": 0.4},
    "case": "regla-relajada-sin-aceptar",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "hueco_min_relajado.json", _auxiliares.reglas({"min_gap": HUECO_MIN}))]


if __name__ == "__main__":
    sys.exit(_malla.principal("reglas_hueco_min_relajado", generar, FICHA))
