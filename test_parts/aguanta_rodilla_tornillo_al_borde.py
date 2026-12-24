#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-tornillo-al-borde): la rodilla sana con el muslo de 19 mm de ancho: frente_3 y frente_4 (en x = ±8) quedan
a 1,5 mm del borde, menos de 1,5·d = 3 mm.

Uso: python test_parts/aguanta_rodilla_tornillo_al_borde.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R
    import _solido as S

FICHA = {
    "name": "aguanta_rodilla_tornillo_al_borde",
    "what_it_tests": "A screw less than 1.5·d from the edge of the part does not hold, by rule.",
    "upper_bounds": dict(R.cotas(PA.SANA), muslo_ancho_mm=19.0, borde_mm=1.5),
    "case": "rodilla-tornillo-al-borde",
}
ESTRECHO = R.replace(PA.SANA, muslo_x=(-9.5, 9.5))


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(ESTRECHO, c=PA.conjunto_sano(ESTRECHO),
                                                   colocaciones={"tibia": PA.TUMBADA},
                                                   ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_tornillo_al_borde", generar, FICHA))
