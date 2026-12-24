#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-puente-fino): la rodilla sana con el puente de 4 mm de la de serie entre los dos brazos.

Uso: python test_parts/aguanta_rodilla_puente_fino.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R

FICHA = {
    "name": "aguanta_rodilla_puente_fino",
    "what_it_tests": "The 12 × 4 mm bridge that joins the two arms takes the stall torque across the layers and does "
                  "not hold.",
    "upper_bounds": dict(R.cotas(PA.PUENTE_FINO), barra_ancho_mm=12.0, disco_d_mm=18.0, tibia="lying down and solid"),
    "case": "rodilla-puente-fino",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.PUENTE_FINO, c=PA.conjunto_sano(PA.PUENTE_FINO),
                                                   colocaciones={"tibia": PA.TUMBADA},
                                                   ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}))


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_puente_fino", generar, FICHA))
