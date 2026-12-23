#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-material-desconocido): la rodilla sana con la tibia impresa en un filamento que no está en la tabla de serie
(`material.tipo` = «ABS» en su recibo sintético).

Uso: python test_parts/aguanta_rodilla_material_raro.py --salida DIR"""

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
    "nombre": "aguanta_rodilla_material_raro",
    "que_prueba": "El recibo de impresión de la tibia dice un material que no está en la tabla.",
    "cotas": dict(R.cotas(PA.SANA), material="ABS"),
    "caso": "rodilla-material-desconocido",
}


def generar(carpeta: Path) -> list[Path]:
    abs_ = {**PA.AJUSTES, **PA.MACIZA, "material": {**PA.AJUSTES["material"], "tipo": "ABS",
                                                     "perfil": "Bambu ABS @BBL X1C", "densidad_g_cm3": 1.05}}
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA},
                                                   ajustes={R.TIBIA: abs_}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_material_raro", generar, FICHA))
