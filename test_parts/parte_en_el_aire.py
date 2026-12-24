#!/usr/bin/env python3
"""Probeta: dos partes de un mismo objeto, cada una en su STL: un bloque de 10 × 10 × 5 en la cama (`bloque.stl`) y una
placa de 10 × 10 × 1 a z 3–4, a 5 mm del bloque (`placa.stl`), que no toca la cama ni el bloque.

Con soporte activado, Bambu Studio la sostiene sobre soporte sin avisar; sin soporte, avisa de una parte en el aire.

Uso: python test_parts/parte_en_el_aire.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

SEPARACION = 5.0
Z_PLACA = 3.0
GROSOR_PLACA = 1.0
ALTO_BLOQUE = 5.0

FICHA = {
    "name": "parte_en_el_aire",
    "what_it_tests": "A whole part in the air (a plate at z 3–4 next to a block resting on the bed): with support, it "
                  "sits on support.",
    "upper_bounds": {"z_placa_mm": Z_PLACA, "grosor_placa_mm": GROSOR_PLACA, "separacion_mm": SEPARACION,
              "alto_bloque_mm": ALTO_BLOQUE},
    "case": "parte-entera-sobre-soporte",
}


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, {
        "bloque": _malla.extruir(box(0.0, 0.0, 10.0, 10.0), ALTO_BLOQUE),
        "plate": _malla.extruir(box(10.0 + SEPARACION, 0.0, 20.0 + SEPARACION, 10.0), GROSOR_PLACA, Z_PLACA),
    })


if __name__ == "__main__":
    sys.exit(_malla.principal("parte_en_el_aire", generar, FICHA))
