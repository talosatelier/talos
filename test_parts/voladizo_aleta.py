#!/usr/bin/env python3
"""Probeta: el voladizo de 10 mm de `voladizo_10` (columna de 5 × 5 y techo de 15 × 1 a z 5–6, 10 mm en y) con una pared
de 0,09 mm de grueso debajo del techo, de la cama al techo, a x 10–10,09: lo fino de verdad junto al soporte.

Ningún cordón cabe en 0,09 mm: con soporte (normal o árbol, con balsa o sin ella) la pared sigue sin plástico de la
pieza y la orden tiene que seguir fallando; el soporte que la rodea no la tapa (C7, B14).

Uso: python test_parts/voladizo_aleta.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

import shapely
from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

COLUMNA = 5.0
VOLADIZO = 10.0
ALTO_COLUMNA = 5.0
GROSOR_TECHO = 1.0
LARGO = 10.0
X_ALETA = 10.0
GROSOR_ALETA = 0.09

FICHA = {
    "name": "voladizo_aleta",
    "what_it_tests": "A 10 mm overhang with a 0.09 mm wall under the roof: with support, the thin wall still gets "
                  "none of the part's plastic.",
    "upper_bounds": {"voladizo_mm": VOLADIZO, "grosor_aleta_mm": GROSOR_ALETA, "height_mm": ALTO_COLUMNA + GROSOR_TECHO,
              "length_mm": LARGO},
    "case": "voladizo-con-aleta-y-soporte",
}


def generar(carpeta: Path) -> list[Path]:
    x1, z1, z2 = COLUMNA + VOLADIZO, ALTO_COLUMNA, ALTO_COLUMNA + GROSOR_TECHO
    perfil = shapely.union_all([box(0, 0, COLUMNA, z2), box(0, z1, x1, z2),
                                box(X_ALETA, 0, X_ALETA + GROSOR_ALETA, z1 + 0.01)])
    return _malla.escribir_partes(carpeta, {"voladizo_aleta": _malla.perfil_xz(perfil, LARGO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("voladizo_aleta", generar, FICHA))
