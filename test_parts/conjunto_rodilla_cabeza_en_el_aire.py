#!/usr/bin/env python3
"""Probeta de encaja (rodilla-cabeza-en-el-aire): la rodilla de serie con el tornillo plato_1 cambiado por un M2x8 y su
cabeza 2 mm por encima del brazo delantero de la tibia (position_mm en z = 11,5, la cara del brazo en 9,5). Contado
desde donde está declarado, entra 3 mm en el plato, los que caben; apretado, entraría 5. No sujeta: la cabeza no apoya
(revisión C3-R, hallazgo 2).

Uso: python test_parts/conjunto_rodilla_cabeza_en_el_aire.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.SERIE
EN_EL_AIRE = 2.0                  # mm entre la cara de abajo de la cabeza y la cara del brazo delantero


def conjunto() -> dict:
    c = R.conjunto(RODILLA)
    u = next(u for u in c["connections"] if u["id"] == "plato_1")
    u["screw"]["designation"] = "M2x8"
    u["position_mm"][2] = RODILLA.brazo_delantero_z1 + EN_EL_AIRE
    return c


FICHA = {
    "name": "conjunto_rodilla_cabeza_en_el_aire",
    "what_it_tests": "An M2x8 at plato_1 with its head 2 mm above the tibia: it does not hold the part (the head rests "
                  "on nothing).",
    "upper_bounds": {**R.cotas(RODILLA), "tornillo_plato_1": "M2x8", "cabeza_en_el_aire_mm": EN_EL_AIRE},
    "case": "rodilla-cabeza-en-el-aire",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA, conjunto()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_cabeza_en_el_aire", generar, FICHA))
