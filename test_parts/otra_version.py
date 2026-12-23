#!/usr/bin/env python3
"""Probeta paramétrica: versiones de una misma pieza con la misma caja, para ver que un STL de otra versión no casa con
la laminada. Disco de Ø16 × 3 mm de 2048 lados con:
- `rendija_0_1` / `rendija_0_5`: una rendija radial de 0,1 / 0,5 × 3 mm desde el borde (x = 8, y = 0…3);
- `sin_rendija`: nada;
- `ranura_0_1` / `ranura_0_5`: una ranura interior de 0,1 / 0,5 × 3 mm (x = 8, y = 4…7), que no toca el borde: los
  vértices de una versión caen sobre las paredes de la otra.
Por defecto, `rendija_0_1`.

Uso: python test_parts/otra_version.py --salida DIR [--version rendija_0_1]"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from shapely.geometry import Polygon, box

if __package__:
    from . import _malla
else:
    import _malla

VERSIONES = ("rendija_0_1", "rendija_0_5", "sin_rendija", "ranura_0_1", "ranura_0_5")
VERSION = "rendija_0_1"
RADIO, LADOS, ALTO = 8.0, 2048, 3.0


def ficha(version: str = VERSION) -> dict:
    if version not in VERSIONES:
        raise _malla.ErrorProbeta(f"versión desconocida «{version}»: una de {', '.join(VERSIONES)}")
    ancho = 0.0 if version == "sin_rendija" else float(version.rsplit("_", 2)[1] + "." + version.rsplit("_", 1)[1])
    return {
        "nombre": "otra_version",
        "que_prueba": "Versiones de un disco con la misma caja y otra forma: rendija, ranura interior o nada.",
        "cotas": {"version": version, "ancho_mm": ancho, "largo_mm": 0.0 if not ancho else 3.0,
                  "diametro_mm": 2 * RADIO, "lados": LADOS, "alto_mm": ALTO},
        "caso": None,
    }


FICHA = ficha()


def generar(carpeta: Path, version: str = VERSION) -> list[Path]:
    w = ficha(version)["cotas"]["ancho_mm"]
    disco = Polygon([(RADIO + RADIO * math.cos(2 * math.pi * k / LADOS), RADIO + RADIO * math.sin(2 * math.pi * k / LADOS))
                     for k in range(LADOS)])
    if version.startswith("rendija"):
        disco = disco.difference(box(RADIO - w / 2, -1.0, RADIO + w / 2, 3.0))
    elif version.startswith("ranura"):
        disco = disco.difference(box(RADIO - w / 2, 4.0, RADIO + w / 2, 7.0))
    return _malla.escribir_partes(carpeta, {f"disco_{version}": _malla.extruir(disco, ALTO)})


if __name__ == "__main__":
    sys.exit(_malla.principal("otra_version", generar, ficha, argumentos=(
        ("--version", str, VERSION, "una de " + ", ".join(VERSIONES)),)))
