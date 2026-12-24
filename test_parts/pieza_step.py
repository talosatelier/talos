#!/usr/bin/env python3
"""Auxiliar: pieza en STEP (`pieza.step`): la cabecera de un fichero ISO 10303-21 con la sección de datos vacía. No es
un sólido: sirve para que la orden lo lea, no saque de él ningún sólido y diga que no es un sólido STEP válido.

Uso: python test_parts/pieza_step.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

TEXTO = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('probeta pieza_step de TALOS: sin geometria'),'2;1');
FILE_NAME('pieza.step','2026-11-28T00:00:00',(''),(''),'','','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));
ENDSEC;
DATA;
ENDSEC;
END-ISO-10303-21;
"""

FICHA = {
    "name": "pieza_step",
    "what_it_tests": "A part in STEP without any solid: it is not a valid STEP solid.",
    "upper_bounds": {"entidades": 0},
    "case": "pieza-en-step",
}


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "pieza.step", TEXTO.encode("ascii"))]


if __name__ == "__main__":
    sys.exit(_malla.principal("pieza_step", generar, FICHA))
