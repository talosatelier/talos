#!/usr/bin/env python3
"""Probeta paramétrica: placa de 2 mm con una rejilla de n × m celdas; en cada celda, una ranura pasante de
0,20 × 1,5 mm y un bolsillo pasante de 1,5 × 1,5 mm con una aleta de 0,09 mm que sale 0,3 mm de su pared.

Sirve para dar cientos o miles de hallazgos repetidos (resumen acotado, zonas, tiempos). Celda de 4 × 3 mm, margen de
1 mm; entre rasgos queda pared de 0,8 mm o más. Por defecto 30 × 20 celdas (placa de 121 × 61 mm).

Uso: python test_parts/placa_muchos_rasgos.py --output DIR [--n 30] [--m 20]"""

from __future__ import annotations

import sys
from pathlib import Path

import shapely
from shapely.geometry import box

if __package__:
    from . import _malla
else:
    import _malla

N = 30
M = 20
PASO_X = 4.0
PASO_Y = 3.0
MARGEN = 1.0
RANURA = 0.20
LARGO_RANURA = 1.5
BOLSILLO = 1.5
GROSOR_ALETA = 0.09
SALIENTE_ALETA = 0.3
ALTO = 2.0


def ficha(n: int = N, m: int = M) -> dict:
    return {
        "name": "placa_muchos_rasgos",
        "what_it_tests": f"A plate with {n} × {m} slots of 0.20 mm and {n} × {m} fins of 0.09 mm, repeated.",
        "upper_bounds": {"n": n, "m": m, "ranuras": n * m, "aletas": n * m, "ancho_ranura_mm": RANURA,
                  "largo_ranura_mm": LARGO_RANURA, "grosor_aleta_mm": GROSOR_ALETA,
                  "saliente_aleta_mm": SALIENTE_ALETA, "height_mm": ALTO,
                  "placa_mm": [MARGEN + PASO_X * n, MARGEN + PASO_Y * m, ALTO]},
        "case": None,
    }


FICHA = ficha()


def planta(n: int, m: int):
    if not (isinstance(n, int) and isinstance(m, int)) or n < 1 or m < 1:
        raise _malla.ErrorProbeta(f"n and m have to be whole numbers, 1 or more (got n = {n}, m = {m})")
    huecos, aletas = [], []
    for i in range(n):
        for j in range(m):
            x, y = MARGEN + PASO_X * i, MARGEN + PASO_Y * j
            huecos.append(box(x + 0.5, y + 0.5, x + 0.5 + RANURA, y + 0.5 + LARGO_RANURA))
            huecos.append(box(x + 1.5, y + 0.5, x + 1.5 + BOLSILLO, y + 0.5 + BOLSILLO))
            xc = x + 1.5 + BOLSILLO / 2
            aletas.append(box(xc - GROSOR_ALETA / 2, y + 0.49, xc + GROSOR_ALETA / 2, y + 0.5 + SALIENTE_ALETA))
    placa = box(0.0, 0.0, MARGEN + PASO_X * n, MARGEN + PASO_Y * m)
    return shapely.union_all([placa.difference(shapely.union_all(huecos))] + aletas)


def generar(carpeta: Path, n: int = N, m: int = M) -> list[Path]:
    malla = _malla.extruir(planta(n, m), ALTO)
    return _malla.escribir_partes(carpeta, {"placa_muchos_rasgos": malla})


if __name__ == "__main__":
    sys.exit(_malla.principal("placa_muchos_rasgos", generar, ficha, argumentos=(
        ("--n", int, N, "cells in x"), ("--m", int, M, "cells in y"))))
