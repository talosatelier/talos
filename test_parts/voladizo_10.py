#!/usr/bin/env python3
"""Probeta: voladizo de 10 mm. Perfil en XZ (columna de 5 × 5 y techo de 15 × 1 a z 5–6) extruido 10 mm en y: con
soporte activado, Bambu Studio pone soporte bajo el voladizo (y, con planchado de soporte, «; FEATURE: Support
ironing»).

Uso: python test_parts/voladizo_10.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import Polygon

if __package__:
    from . import _malla
else:
    import _malla

COLUMNA = 5.0
VOLADIZO = 10.0
ALTO_COLUMNA = 5.0
GROSOR_TECHO = 1.0
LARGO = 10.0

FICHA = {
    "name": "voladizo_10",
    "what_it_tests": "A roof that sticks out 10 mm from its column with nothing below: with support enabled, it gets "
                  "support.",
    "upper_bounds": {"voladizo_mm": VOLADIZO, "alto_bajo_voladizo_mm": ALTO_COLUMNA, "height_mm": ALTO_COLUMNA + GROSOR_TECHO,
              "length_mm": LARGO},
    "case": "planchado-de-soporte",
}


def generar(carpeta: Path) -> list[Path]:
    x1, z1, z2 = COLUMNA + VOLADIZO, ALTO_COLUMNA, ALTO_COLUMNA + GROSOR_TECHO
    perfil = Polygon([(0, 0), (COLUMNA, 0), (COLUMNA, z1), (x1, z1), (x1, z2), (0, z2)])
    return _malla.escribir_partes(carpeta, {"voladizo_10": _malla.perfil_xz(perfil, LARGO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("voladizo_10", generar, FICHA))
