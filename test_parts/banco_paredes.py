#!/usr/bin/env python3
"""Probeta: banco de paredes finas, cada pieza en su STL (partes de un mismo objeto, sin tocarse):
- `pasadores`: base 14 × 8 × 1 con, encima hasta z = 4, pasadores de Ø0,8, Ø1,0 y Ø1,2 en (2, 2), (5, 2) y (8, 2),
  un nervio de 0,8 × 0,9 en (11, 2), una pestaña de 1,2 × 0,9 en (3, 5,45) y un nervio de control de 0,8 × 3 en (8, 6);
- `paredes_1_2`: paredes de 1,1, 1,2 y 1,25 × 15 × 3 (y = 0, 4 y 8);
- `aletas`: bloque 10 × 8 × 3 con aletas horizontales de 2 × 8 mm y 0,08 de grueso (z 1,00…1,08) y 0,06
  (z 2,00…2,06) en su cara x = 52, entre dos planos medios de capa de 0,2; y una aleta de control de 0,10
  (z 1,45…1,55, con el plano medio 1,5 dentro) en su cara x = 42.

Las mismas formas que la revisión adversarial del análisis del G-code, juntas en un banco; la aleta de control va a la
altura que le toca con capas de 0,2.

Uso: python test_parts/banco_paredes.py --salida DIR"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import shapely
from shapely.geometry import Polygon, box

if __package__:
    from . import _malla
else:
    import _malla

PASADORES = ((2.0, 2.0, 0.8), (5.0, 2.0, 1.0), (8.0, 2.0, 1.2))        # x, y, diámetro
PAREDES = ((1.1, 0.0), (1.2, 4.0), (1.25, 8.0))                         # grosor, y0
ALETAS = ((1.00, 1.08), (2.00, 2.06))                                   # z de cada aleta fina
CONTROL = (1.45, 1.55)

FICHA = {
    "nombre": "banco_paredes",
    "que_prueba": "Pasadores, nervios y pestaña de un lazo, paredes de 1,1–1,25 y aletas más finas que la capa.",
    "cotas": {"pasadores_mm": [p[2] for p in PASADORES], "nervio_mm": [0.8, 0.9], "pestana_mm": [1.2, 0.9],
              "nervio_control_mm": [0.8, 3.0], "paredes_mm": [p[0] for p in PAREDES],
              "aletas_z_mm": [list(a) for a in ALETAS], "aleta_control_z_mm": list(CONTROL), "alto_mm": 3.0},
    "caso": None,
}


def circulo(cx: float, cy: float, r: float, lados: int = 64):
    return Polygon([(cx + r * math.cos(2 * math.pi * k / lados), cy + r * math.sin(2 * math.pi * k / lados))
                    for k in range(lados)])


def partes() -> dict:
    encima = [circulo(x, y, d / 2) for x, y, d in PASADORES] + [
        box(10.6, 1.55, 11.4, 2.45), box(2.4, 5.0, 3.6, 5.9), box(7.6, 4.5, 8.4, 7.5)]
    paredes = shapely.union_all([box(20.0, y0, 35.0, y0 + g) for g, y0 in PAREDES])
    perfil = shapely.union_all([box(42.0, 0.0, 52.0, 3.0)] + [box(52.0, z0, 54.0, z1) for z0, z1 in ALETAS] +
                               [box(40.0, CONTROL[0], 42.0, CONTROL[1])])
    return {
        "pasadores": _malla.escalonar(box(0.0, 0.0, 14.0, 8.0), shapely.union_all(encima), 0.0, 1.0, 4.0),
        "paredes_1_2": _malla.extruir(paredes, 3.0),
        "aletas": _malla.perfil_xz(perfil, 8.0, 0.0),
    }


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, partes())


if __name__ == "__main__":
    sys.exit(_malla.principal("banco_paredes", generar, FICHA))
