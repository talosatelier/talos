#!/usr/bin/env python3
"""Probeta de encaja (pata-dos-servos, encargo D2): la pata con dos servos en el muslo de
test_parts/_pata_dos_servos.py, con el servo de la cadera montado al revés (`actuator_body_on: child`). Deja lo que
nombra la petición de su caso.

Uso: python test_parts/conjunto_pata_dos_servos.py --output DIR"""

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
    "name": "conjunto_pata_dos_servos",
    "what_it_tests": "A leg with two servos in the thigh: the hip one with its body on the child "
                  "(actuator_body_on: child) and the knee one on the parent; no collisions when both joints turn, and "
                  "the body of the hip servo turns with the thigh.",
    "upper_bounds": {"entre_ejes_mm": P2.RODILLA_X, "carga_g": P2.CARGA_G, "carga_a_la_cadera_mm": P2.CARGA_X,
              "stall_torque_nm": P2.PAR_BLOQUEO_NM},
    "case": "pata-dos-servos",
}


def generar(carpeta: Path) -> list[Path]:
    return P2.generar(carpeta, "fits")


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_pata_dos_servos", generar, FICHA))
