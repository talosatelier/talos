#!/usr/bin/env python3
"""Probeta de encaja (rodilla-zona-invadida, encargo D1): la rodilla de serie (test_parts/_rodilla.py) con una ficha
del XL330 de prueba en la que las dos zonas de cable van como «fuente» (en la de verdad, su profundidad es un
supuesto). El disco del brazo trasero de la tibia (Ø18, z = −25,5 a −22,5) se mete 1 mm en ellas (z = −23,5 a
−19,5): falla `zona_invadida`. La ficha de verdad no cambia.

Uso: python test_parts/conjunto_rodilla_zona_invadida.py --salida DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

FICHA = {
    "nombre": "conjunto_rodilla_zona_invadida",
    "que_prueba": "A datasheet zone with status `fuente`, occupied by the assembled tibia.",
    "cotas": {**R.cotas(R.SERIE), "zonas_como": "fuente"},
    "caso": "rodilla-zona-invadida",
}


def ficha_con_zonas_de_fuente() -> bytes:
    f = json.loads(R.texto_ficha())
    for z in f["zonas"]:
        z["estado"] = "fuente"
        z["nota"] = "TEST: the whole zone as `fuente` to trigger zona_invadida; in the real datasheet it is an assumption."
    return R.texto_json(f)


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(R.SERIE, ficha=ficha_con_zonas_de_fuente()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_zona_invadida", generar, FICHA))
