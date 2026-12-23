#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-material-desconocido): la rodilla sana con la tibia impresa en un filamento que no está en la tabla de serie
(`material.tipo` = «ABS» en su recibo sintético).

Uso: python test_parts/aguanta_rodilla_material_raro.py --output DIR"""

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
    "name": "aguanta_rodilla_material_raro",
    "what_it_tests": "The print receipt of the tibia names a material that is not in the table.",
    "upper_bounds": dict(R.cotas(PA.SANA), material="ABS"),
    "case": "rodilla-material-desconocido",
}


def generar(carpeta: Path) -> list[Path]:
    abs_ = {**PA.AJUSTES, **PA.MACIZA, "material": {**PA.AJUSTES["material"], "type": "ABS",
                                                     "profile": "Bambu ABS @BBL X1C", "density_g_cm3": 1.05}}
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA},
                                                   ajustes={R.TIBIA: abs_}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_material_raro", generar, FICHA))
