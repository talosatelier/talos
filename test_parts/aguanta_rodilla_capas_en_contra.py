#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-capas-en-contra): la tibia de la rodilla sana impresa de pie (la colocación de serie: su +Z a lo largo de la
barra), maciza: tumbada aguanta (`rodilla-sana`) y de pie no, porque la barra trabaja a tracción entre capas.

Uso: python test_parts/aguanta_rodilla_capas_en_contra.py --output DIR"""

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
    "name": "aguanta_rodilla_capas_en_contra",
    "what_it_tests": "The same tibia does not hold standing and does hold lying down: the proposal says to lay it down, "
                  "with its safety factor.",
    "upper_bounds": dict(R.cotas(PA.SANA), tibia="standing and solid"),
    "case": "rodilla-capas-en-contra",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(),
                                                   ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_capas_en_contra", generar, FICHA))
