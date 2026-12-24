#!/usr/bin/env python3
"""Probeta: bloque de 20 × 20 × 4 mm con un pasador de 0,25 × 0,25 × 3 mm en el centro de su cara de arriba (z de 4 a 7),
en un solo cuerpo estanco. Bambu Studio 02.08.02.61 no lamina el pasador: su G-code acaba en la capa 20 (z 4), con las
mismas capas y gramos que el bloque solo, y lo que sobresale no tiene ninguna capa que lo corte.

Uso: python test_parts/pasador_arriba.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

LADO = 20.0
ALTO_BASE = 4.0
PASADOR = 0.25
ALTO_PASADOR = 3.0

FICHA = {
    "name": "pasador_arriba",
    "what_it_tests": "A thin feature above everything else, which the slicer leaves out of the G-code: it does not get "
                  "printed.",
    "upper_bounds": {"lado_mm": LADO, "alto_base_mm": ALTO_BASE, "pasador_mm": PASADOR, "alto_pasador_mm": ALTO_PASADOR,
              "height_mm": ALTO_BASE + ALTO_PASADOR},
    "case": "pasador-que-no-se-lamina",
}


def generar(carpeta: Path) -> list[Path]:
    c, m = LADO / 2, PASADOR / 2
    malla = _malla.escalonar(box(0.0, 0.0, LADO, LADO), box(c - m, c - m, c + m, c + m), 0.0, ALTO_BASE,
                             ALTO_BASE + ALTO_PASADOR)
    return _malla.escribir_partes(carpeta, {"pasador_arriba": malla})


if __name__ == "__main__":
    sys.exit(_malla.principal("pasador_arriba", generar, FICHA))
