#!/usr/bin/env python3
"""Probeta: banco de rasgos sueltos, cada uno en su STL (partes de un mismo objeto, sin tocarse): paredes de 0,6, 1,0
y 2,0 mm; huecos rectos de 0,1, 0,2 y 0,6 mm entre dos bloques; pasadores de Ø0,3 y Ø1,2 sobre una base; un cono con
la punta abajo; un puente de 20 mm; un voladizo de 10 mm; una cuña que acaba en punta; y una muesca de 0,01 × 0,1 mm
(más fina y más corta que el ruido de teselación).

Las mismas formas que el banco sintético con el que se probó el análisis del G-code (pared, hueco, pasador, cono,
puente, voladizo), más la cuña y la muesca. Las caras de cada hueco van en x = 0 y x = ancho, junto al origen.

Uso: python test_parts/banco_rasgos.py --salida DIR"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, box

if __package__:
    from . import _malla
else:
    import _malla

PAREDES = {"pared_0_6": (0.6, 0.0), "pared_1_0": (1.0, 4.0), "pared_2_0": (2.0, 8.0)}     # grosor, y0
HUECOS = {"hueco_0_1": (0.1, 14.0), "hueco_0_2": (0.2, 22.0), "hueco_0_6": (0.6, 30.0)}     # ancho, y0
PASADORES = {"pasador_0_3": (0.3, 0.0), "pasador_1_2": (1.2, 14.0)}                         # diámetro, y0
ALTO_PARED, ALTO_HUECO, ALTO_PASADOR, BASE_PASADOR = 5.0, 3.0, 4.0, 1.0
ALTO_CONO, ANGULO_CONO = 5.0, 30.0
LADOS = 64
MUESCA = (0.01, 0.1)        # ancho, hondo

FICHA = {
    "nombre": "banco_rasgos",
    "que_prueba": "Paredes, huecos, pasadores, cono, puente, voladizo, cuña y una muesca de ruido, cada uno en su STL.",
    "cotas": {"grosor_paredes_mm": [0.6, 1.0, 2.0], "ancho_huecos_mm": [0.1, 0.2, 0.6],
              "diametro_pasadores_mm": [0.3, 1.2], "semiangulo_cono_grados": ANGULO_CONO, "luz_puente_mm": 20.0,
              "voladizo_mm": 10.0, "muesca_mm": list(MUESCA), "alto_mm": ALTO_PARED},
    "caso": None,
}


def _circulo(cx: float, cy: float, r: float):
    t = [2 * math.pi * k / LADOS for k in range(LADOS)]
    return Polygon([(cx + r * math.cos(a), cy + r * math.sin(a)) for a in t])


def partes() -> dict:
    out = {}
    for nombre, (g, y0) in PAREDES.items():
        out[nombre] = _malla.extruir(box(-30.0, y0, -10.0, y0 + g), ALTO_PARED)
    for nombre, (w, y0) in HUECOS.items():
        out[nombre] = _malla.extruir(MultiPolygon([box(-10.0, y0, 0.0, y0 + 5.0), box(w, y0, w + 10.0, y0 + 5.0)]),
                                     ALTO_HUECO)
    for nombre, (d, y0) in PASADORES.items():
        out[nombre] = _malla.escalonar(box(15.0, y0, 25.0, y0 + 10.0), _circulo(20.0, y0 + 5.0, d / 2), 0.0,
                                       BASE_PASADOR, ALTO_PASADOR)
    out["cono_30"] = _malla.cono_invertido(20.0, 32.0, ALTO_CONO * math.tan(math.radians(ANGULO_CONO)), ALTO_CONO,
                                           LADOS)
    out["puente_20"] = _malla.perfil_xz(Polygon([(30, 0), (33, 0), (33, 5), (53, 5), (53, 0), (56, 0), (56, 6),
                                                 (30, 6)]), 5.0, 0.0)
    out["voladizo_10"] = _malla.perfil_xz(Polygon([(30, 0), (35, 0), (35, 5), (45, 5), (45, 6), (30, 6)]), 5.0, 10.0)
    out["cuna"] = _malla.extruir(Polygon([(30.0, 20.0), (40.0, 21.0), (30.0, 22.0)]), ALTO_HUECO)
    w, h = MUESCA
    out["muesca_ruido"] = _malla.extruir(Polygon([(30.0, 26.0), (35.0, 26.0), (35.0, 26.0 + h), (35.0 + w, 26.0 + h),
                                                  (35.0 + w, 26.0), (40.0, 26.0), (40.0, 31.0), (30.0, 31.0)]),
                                         ALTO_HUECO)
    return out


def generar(carpeta: Path) -> list[Path]:
    return _malla.escribir_partes(carpeta, partes())


if __name__ == "__main__":
    sys.exit(_malla.principal("banco_rasgos", generar, FICHA))
