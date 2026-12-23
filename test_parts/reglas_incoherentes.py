#!/usr/bin/env python3
"""Auxiliar: fichero de reglas incoherente (`incoherentes.json`): hueco_min_imprimible de 0,5 mm, mayor que hueco_min
(0,4 mm, la de serie). Las demás reglas, las de serie.

Uso: python test_parts/reglas_incoherentes.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

IMPRIMIBLE = 0.5

FICHA = {
    "nombre": "reglas_incoherentes",
    "que_prueba": "Un mínimo imprimible de hueco mayor que el mínimo de hueco: las reglas no son coherentes.",
    "cotas": {"hueco_min_mm": 0.4, "hueco_min_imprimible_mm": IMPRIMIBLE},
    "caso": "reglas-incoherentes",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "incoherentes.json",
                                 _auxiliares.reglas({"hueco_min_imprimible": IMPRIMIBLE}))]


if __name__ == "__main__":
    sys.exit(_malla.principal("reglas_incoherentes", generar, FICHA))
