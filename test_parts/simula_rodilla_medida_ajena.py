#!/usr/bin/env python3
"""Probeta de simula (rodilla-medida-ajena): la rodilla de serie con la medida de la tibia hecha sobre otra tibia (tobillo a 40 mm).

Uso: python test_parts/simula_rodilla_medida_ajena.py --output DIR"""

from __future__ import annotations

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

FICHA = {
    "name": "simula_rodilla_medida_ajena",
    "what_it_tests": "The `measure` receipt of another solid where the tibia's should be.",
    "upper_bounds": dict(R.cotas(), tobillo_de_la_medida_mm=40.0),
    "case": "rodilla-medida-ajena",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(modo="no_mass", medidas_de={R.TIBIA: R.ficheros(R.replace(R.SERIE, tobillo_y=40.0))[R.TIBIA]}))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_medida_ajena", generar, FICHA))
