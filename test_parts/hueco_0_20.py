#!/usr/bin/env python3
"""Probeta: dos bloques de 10 × 5 × 3 mm separados por un hueco recto de 0,20 mm a lo largo de 5 mm.

Misma forma que el hueco de 0,2 de las pruebas anteriores del G-code; las caras del hueco van en x = 0 y x = 0,20 para
que el STL (float32) guarde el ancho con error < 1e-7 mm. Con `cubo_20` y `pared_1_0` conserva la colocación relativa
de aquellas pruebas: se pueden laminar juntas como partes de un objeto sin solaparse.

Uso: python test_parts/hueco_0_20.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely.geometry import MultiPolygon, box

if __package__:
    from . import _malla
else:
    import _malla

HUECO = 0.20
LARGO = 5.0
ALTO = 3.0

FICHA = {
    "nombre": "hueco_0_20",
    "que_prueba": "Un hueco uniforme de 0,20 mm entre dos cuerpos, más estrecho que el mínimo de hueco.",
    "cotas": {"hueco_min_mm": HUECO, "largo_hueco_mm": LARGO, "alto_mm": ALTO, "bloque_mm": [10.0, LARGO, ALTO]},
    "caso": "hueco-0-20",
}


def generar(carpeta: Path) -> list[Path]:
    planta = MultiPolygon([box(-10.0, 0.0, 0.0, LARGO), box(HUECO, 0.0, HUECO + 10.0, LARGO)])
    return _malla.escribir_partes(carpeta, {"hueco_0_20": _malla.extruir(planta, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("hueco_0_20", generar, FICHA))
