#!/usr/bin/env python3
"""Auxiliar: fichero de aceptados cortado a medias (`a_medias.json`): la primera mitad de los bytes de un fichero de
aceptados bien formado con una entrada (hecho aquí, con huella y fecha fijas: mismos bytes cada vez), como queda si
se corta la escritura. No es JSON: la orden lo rechaza antes de laminar.

Uso: python test_parts/aceptados_a_medias.py --output DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

FORMATO = "fine_gcode.accepted 1"      # puerta.aceptados.FORMATO_ACEPTADOS
FRACCION = 0.5
ENTERO = {"format": FORMATO, "accepted": [{
    "id": "G-hu-0000000000",
    "reason": "test part aceptados_a_medias: example entry, the file is cut before it is closed",
    "date": "2026-11-28T12:00:00.000+01:00",
    "fingerprint": {"geometry": "0" * 64, "process": "0" * 64},
}]}

FICHA = {
    "name": "aceptados_a_medias",
    "what_it_tests": "A file of accepted findings cut in half: it cannot be read.",
    "upper_bounds": {"fraccion_que_queda": FRACCION, "aceptados_en_el_entero": len(ENTERO["accepted"])},
    "case": "aceptados-a-medias",
}


def generar(carpeta: Path) -> list[Path]:
    datos = (json.dumps(ENTERO, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    return [_auxiliares.escribir(carpeta, "a_medias.json", datos[:int(len(datos) * FRACCION)])]


if __name__ == "__main__":
    sys.exit(_malla.principal("aceptados_a_medias", generar, FICHA))
