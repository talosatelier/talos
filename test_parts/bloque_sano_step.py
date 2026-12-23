#!/usr/bin/env python3
"""Probeta en STEP: el bloque de `bloque_sano` (20 × 20 × 4 mm, esquina en el origen) como un solo sólido, hecho con
CadQuery. Sirve para ver que `se_imprime` de un STEP da lo mismo que el de su STL.

El STEP de OCCT lleva la hora de exportarlo en FILE_NAME y un contador por proceso en el nombre del producto: se fijan
los dos (`_solido.texto_step`), para que salgan los mismos bytes en cada pasada (en un proceso nuevo o en el mismo).

Uso: python test_parts/bloque_sano_step.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla, _solido, bloque_sano
else:
    import _auxiliares
    import _malla
    import _solido
    import bloque_sano

NOMBRE = "bloque_sano.step"

FICHA = {
    "name": "bloque_sano_step",
    "what_it_tests": "The block of bloque_sano in STEP: it is sliced like its STL and gives the same.",
    "upper_bounds": {"lado_mm": bloque_sano.LADO, "height_mm": bloque_sano.ALTO, "solids": 1},
    "case": "bloque-sano-en-step",
}


def generar(carpeta: Path) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    bloque = _solido.caja(0, 0, 0, bloque_sano.LADO, bloque_sano.LADO, bloque_sano.ALTO)
    return [_auxiliares.escribir(carpeta, NOMBRE, _solido.texto_step(bloque))]


if __name__ == "__main__":
    sys.exit(_malla.principal("bloque_sano_step", generar, FICHA))
