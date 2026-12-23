#!/usr/bin/env python3
"""Auxiliar: fichero de reglas con hueco_min relajado (`hueco_min_relajado.json`): 0,35 mm en vez de los 0,4 de serie
(sigue por encima de hueco_min_imprimible, 0,3). Las demás reglas, las de serie.

Uso: python test_parts/reglas_hueco_min_relajado.py --salida DIR"""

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
    "nombre": "reglas_hueco_min_relajado",
    "que_prueba": "Una regla relajada respecto a la de serie (hueco_min 0,35 mm en vez de 0,4) que nadie ha aceptado.",
    "cotas": {"hueco_min_mm": HUECO_MIN, "hueco_min_de_serie_mm": 0.4},
    "caso": "regla-relajada-sin-aceptar",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "hueco_min_relajado.json", _auxiliares.reglas({"hueco_min": HUECO_MIN}))]


if __name__ == "__main__":
    sys.exit(_malla.principal("reglas_hueco_min_relajado", generar, FICHA))
