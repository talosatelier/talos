#!/usr/bin/env python3
"""Probeta de simula (pata-dos-servos, encargo D2): la pata con dos servos en el muslo de
test_parts/_pata_dos_servos.py, con el servo de la cadera montado al revés (`actuador_cuerpo_en: hijo`). Deja lo que
nombra la petición de su caso.

Uso: python test_parts/simula_pata_dos_servos.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _pata_dos_servos as P2
else:
    import _malla
    import _pata_dos_servos as P2

FICHA = {
    "nombre": "simula_pata_dos_servos",
    "que_prueba": "La misma pata: la cadera pide g·Σ m·x de todo lo que cuelga (0,0886 N·m, la carga sola 0,08238) "
                  "y la rodilla lo de la tibia; con el servo de prueba todo medido, sostiene.",
    "cotas": {"entre_ejes_mm": P2.RODILLA_X, "carga_g": P2.CARGA_G, "carga_a_la_cadera_mm": P2.CARGA_X,
              "par_bloqueo_nm": P2.PAR_BLOQUEO_NM},
    "caso": "pata-dos-servos",
}


def generar(carpeta: Path) -> list[Path]:
    return P2.generar(carpeta, "simula")


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_pata_dos_servos", generar, FICHA))
