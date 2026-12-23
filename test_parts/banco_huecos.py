#!/usr/bin/env python3
"""Probeta: banco de huecos finos, cada pieza en su STL (partes de un mismo objeto, sin tocarse):
- `ranuras`: bloque 16 × 8 × 3 con seis muescas en la cara y = 0 (ancho × fondo: 0,30 × 0,15, 0,30 × 0,25,
  0,30 × 0,45, 0,20 × 0,15, 0,35 × 0,30, 0,30 × 0,60), en x = 1,5 + 2,5·k;
- `ranuras_someras`: bloque 10 × 8 × 3 con tres muescas de fondo ≤ ancho (0,30 × 0,25, 0,35 × 0,30, 0,20 × 0,15), en
  x = 22 + 3·k;
- `anillos_partidos`: dos anillos de Ø7 y pared 0,5 partidos por una rendija de 0,20 (centro x = 38) y de 0,15
  (x = 47), con la rendija en y = 0,5…1;
- `agujeros`: placa 14 × 6 × 2 con agujeros pasantes de Ø0,2, Ø0,3 y Ø0,35 (64 lados), un cuadrado de 0,3 y un
  ranurado de 0,2 × 2, todos en y = 15 (x = 2; 4,5; 7; 9,5; 12);
- `holgura`: dos bloques de 10 × 5 × 1,2 a 0,02 el uno del otro a lo largo de 5 mm;
- `eje_casquillo`: eje de Ø3 dentro de un casquillo de Ø3,4 por dentro y Ø6 por fuera (256 lados), centro (48, 15).

Las mismas formas que la revisión adversarial del análisis del G-code, juntas en un banco.

Uso: python test_parts/banco_huecos.py --salida DIR"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import shapely
from shapely.geometry import MultiPolygon, Polygon, box

if __package__:
    from . import _malla
else:
    import _malla

RANURAS = ((0.30, 0.15), (0.30, 0.25), (0.30, 0.45), (0.20, 0.15), (0.35, 0.30), (0.30, 0.60))
SOMERAS = ((0.30, 0.25), (0.35, 0.30), (0.20, 0.15))
RENDIJAS = (0.20, 0.15)
AGUJEROS = (0.2, 0.3, 0.35)
HOLGURA = 0.02
EJE, CASQUILLO, CASQUILLO_FUERA = 3.0, 3.4, 6.0
ALTO = 3.0

FICHA = {
    "nombre": "banco_huecos",
    "que_prueba": "Muescas, rendijas en pared fina, agujeros pasantes, una holgura de 0,02 y un eje en su casquillo.",
    "cotas": {"ranuras_mm": [list(r) for r in RANURAS], "ranuras_someras_mm": [list(r) for r in SOMERAS],
              "rendijas_mm": list(RENDIJAS), "agujeros_mm": list(AGUJEROS), "agujero_cuadrado_mm": 0.3,
              "ranurado_mm": [0.2, 2.0], "holgura_mm": HOLGURA, "holgura_eje_mm": (CASQUILLO - EJE) / 2,
              "alto_mm": ALTO},
    "caso": None,
}


def circulo(cx: float, cy: float, r: float, lados: int = 64):
    return Polygon([(cx + r * math.cos(2 * math.pi * k / lados), cy + r * math.sin(2 * math.pi * k / lados))
                    for k in range(lados)])


def partes() -> dict:
    p = box(0.0, 0.0, 16.0, 8.0)
    for k, (w, d) in enumerate(RANURAS):
        cx = 1.5 + 2.5 * k
        p = p.difference(box(cx - w / 2, -1.0, cx + w / 2, d))
    s = box(20.0, 0.0, 30.0, 8.0)
    for k, (w, d) in enumerate(SOMERAS):
        cx = 22.0 + 3.0 * k
        s = s.difference(box(cx - w / 2, -1.0, cx + w / 2, d))
    anillos = []
    for k, g in enumerate(RENDIJAS):
        cx = 38.0 + 9.0 * k
        an = circulo(cx, 4.0, 3.5, 256).difference(circulo(cx, 4.0, 3.0, 256))
        anillos.append(an.difference(box(cx - g / 2, -1.0, cx + g / 2, 4.0)))
    placa = box(0.0, 12.0, 14.0, 18.0)
    for cx, d in zip((2.0, 4.5, 7.0), AGUJEROS):
        placa = placa.difference(circulo(cx, 15.0, d / 2))
    placa = placa.difference(box(9.35, 14.85, 9.65, 15.15)).difference(box(11.9, 14.0, 12.1, 16.0))
    holgura = MultiPolygon([box(20.0, 12.0, 30.0, 17.0), box(30.0 + HOLGURA, 12.0, 40.0 + HOLGURA, 17.0)])
    eje = MultiPolygon([circulo(48.0, 15.0, EJE / 2, 256),
                        circulo(48.0, 15.0, CASQUILLO_FUERA / 2, 256).difference(circulo(48.0, 15.0, CASQUILLO / 2,
                                                                                         256))])
    return {
        "ranuras": _malla.extruir(p, ALTO),
        "ranuras_someras": _malla.extruir(s, ALTO),
        "anillos_partidos": _malla.extruir(shapely.union_all(anillos), ALTO),
        "agujeros": _malla.extruir(placa, 2.0),
        "holgura": _malla.extruir(holgura, 1.2),
        "eje_casquillo": _malla.extruir(eje, ALTO),
    }


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, partes())


if __name__ == "__main__":
    sys.exit(_malla.principal("banco_huecos", generar, FICHA))
