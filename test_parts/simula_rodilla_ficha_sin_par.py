#!/usr/bin/env python3
"""Probeta de simula (rodilla-ficha-sin-par): la rodilla de serie con la ficha del servo como `passive`, sin bloque `actuator` (cumple
`talos-datasheet/1`), y medidas sin laminado (se para antes).

Uso: python test_parts/simula_rodilla_ficha_sin_par.py --output DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _simula as PS
    from . import _solido as S
else:
    import _malla
    import _rodilla as R
    import _simula as PS
    import _solido as S


def _ficha() -> bytes:
    f = json.loads(R.texto_ficha())
    f["type"] = "passive"
    del f["actuator"]
    return R.texto_json(f)

FICHA = {
    "name": "simula_rodilla_ficha_sin_par",
    "what_it_tests": "The joint's actuator is a datasheet without torque.",
    "upper_bounds": {"tipo_de_la_ficha": "passive"},
    "case": "rodilla-ficha-sin-par",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(ficha=_ficha(), modo="no_mass"))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_ficha_sin_par", generar, FICHA))
