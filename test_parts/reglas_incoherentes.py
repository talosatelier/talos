#!/usr/bin/env python3
"""Auxiliar: fichero de reglas incoherente (`incoherentes.json`): min_printable_gap de 0,5 mm, mayor que min_gap
(0,4 mm, la de serie). Las demás reglas, las de serie.

Uso: python test_parts/reglas_incoherentes.py --output DIR"""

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
    "name": "reglas_incoherentes",
    "what_it_tests": "A printable gap minimum greater than the gap minimum: the rules are not consistent.",
    "upper_bounds": {"min_gap_mm": 0.4, "min_printable_gap_mm": IMPRIMIBLE},
    "case": "reglas-incoherentes",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "incoherentes.json",
                                 _auxiliares.reglas({"min_printable_gap": IMPRIMIBLE}))]


if __name__ == "__main__":
    sys.exit(_malla.principal("reglas_incoherentes", generar, FICHA))
