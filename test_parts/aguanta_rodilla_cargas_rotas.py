#!/usr/bin/env python3
"""Probeta de aguanta (cargas-rotas): la rodilla sana con el fichero de cargas cortado a la mitad (no se lee como JSON).

Uso: python test_parts/aguanta_rodilla_cargas_rotas.py --output DIR"""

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
    "name": "aguanta_rodilla_cargas_rotas",
    "what_it_tests": "A loads file cut halfway.",
    "upper_bounds": dict(R.cotas(PA.SANA), cargas_cortadas=True),
    "case": "cargas-rotas",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA}, ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}},
                                                   cambiar={PA.CARGAS: lambda b, _: b[:len(b) // 2]}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_cargas_rotas", generar, FICHA))
