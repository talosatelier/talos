#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-pared-fina): la rodilla sana con el rebaje anular de la de serie bajo el brazo delantero de la tibia: deja
1,4 mm de pared (12 × 1,4 con el par de bloqueo: 6·520/(1,4·12²) = 15,5 MPa contra 9,75).

Uso: python test_parts/aguanta_rodilla_pared_fina.py --output DIR"""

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
    "name": "aguanta_rodilla_pared_fina",
    "what_it_tests": "The tibia with a 1.4 mm wall in the recess does not hold the stall torque even lying down and "
                  "solid.",
    "upper_bounds": dict(R.cotas(PA.SANA), rebaje_grosor_mm=1.4),
    "case": "rodilla-pared-fina",
}
FINA = R.replace(PA.SANA, rebaje_r=(8.5, 13.5))


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(FINA, c=PA.conjunto_sano(FINA), colocaciones={"tibia": PA.TUMBADA},
                                                   ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_pared_fina", generar, FICHA))
