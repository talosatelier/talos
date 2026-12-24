#!/usr/bin/env python3
"""Probeta de encaja (rodilla-no-se-monta): el ala del muslo con un labio de 2 mm bajo el cuerpo del servo (z = −21,5 a −19,5,
y = −27,5 a −22,5): montada no choca, pero el muslo no sale hacia +Z (ni entra hacia −Z) sin que el labio pegue en el
servo.

Uso: python test_parts/conjunto_rodilla_servo_encerrado.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, labio=2.0)

FICHA = {
    "name": "conjunto_rodilla_servo_encerrado",
    "what_it_tests": "No collision as assembled, but the servo does not go into the thigh the way the assembly steps "
                  "say: a lip traps it.",
    "upper_bounds": {**R.cotas(RODILLA), "labio_mm": RODILLA.labio},
    "case": "rodilla-no-se-monta",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_servo_encerrado", generar, FICHA))
