#!/usr/bin/env python3
"""Auxiliar: fichero de aceptados cortado a medias (`a_medias.json`): la primera mitad de los bytes de un fichero de
aceptados bien formado con una entrada (hecho aquí, con huella y fecha fijas: mismos bytes cada vez), como queda si
se corta la escritura. No es JSON: la orden lo rechaza antes de laminar.

Uso: python test_parts/aceptados_a_medias.py --salida DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

FORMATO = "gcode_fino.aceptados 1"      # puerta.aceptados.FORMATO_ACEPTADOS
FRACCION = 0.5
ENTERO = {"formato": FORMATO, "aceptados": [{
    "id": "G-hu-0000000000",
    "motivo": "probeta aceptados_a_medias: entrada de ejemplo, el fichero se corta antes de cerrarla",
    "fecha": "2026-11-28T12:00:00.000+01:00",
    "huella": {"geometria": "0" * 64, "proceso": "0" * 64},
}]}

FICHA = {
    "nombre": "aceptados_a_medias",
    "que_prueba": "Un fichero de aceptados cortado a la mitad: no se puede leer.",
    "cotas": {"fraccion_que_queda": FRACCION, "aceptados_en_el_entero": len(ENTERO["aceptados"])},
    "caso": "aceptados-a-medias",
}


def generar(carpeta: Path) -> list[Path]:
    datos = (json.dumps(ENTERO, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    return [_auxiliares.escribir(carpeta, "a_medias.json", datos[:int(len(datos) * FRACCION)])]


if __name__ == "__main__":
    sys.exit(_malla.principal("aceptados_a_medias", generar, FICHA))
