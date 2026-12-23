#!/usr/bin/env python3
"""Probeta de encaja (pata-dos-servos, encargo D2): la pata con dos servos en el muslo de
test_parts/_pata_dos_servos.py, con el servo de la cadera montado al revés (`actuador_cuerpo_en: hijo`). Deja lo que
nombra la petición de su caso.

Uso: python test_parts/conjunto_pata_dos_servos.py --salida DIR"""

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
    "nombre": "conjunto_pata_dos_servos",
    "que_prueba": "Una pata con dos servos en el muslo: el de la cadera con el cuerpo en el hijo "
                  "(actuador_cuerpo_en: hijo) y el de la rodilla en el padre; sin choques al girar las dos juntas y "
                  "el cuerpo del servo de la cadera gira con el muslo.",
    "cotas": {"entre_ejes_mm": P2.RODILLA_X, "carga_g": P2.CARGA_G, "carga_a_la_cadera_mm": P2.CARGA_X,
              "par_bloqueo_nm": P2.PAR_BLOQUEO_NM},
    "caso": "pata-dos-servos",
}


def generar(carpeta: Path) -> list[Path]:
    return P2.generar(carpeta, "encaja")


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_pata_dos_servos", generar, FICHA))
