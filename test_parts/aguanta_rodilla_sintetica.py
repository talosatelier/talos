#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-sana-sintetica): la rodilla sana de `aguanta_rodilla_sana.py` con las impresiones sintéticas (los ajustes
de Bambu Studio copiados, la tibia maciza): corre sin Bambu Studio.

Uso: python test_parts/aguanta_rodilla_sintetica.py --output DIR"""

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
    "name": "aguanta_rodilla_sintetica",
    "what_it_tests": "The sound knee with synthetic prints: to review, because the material is not verified.",
    "upper_bounds": dict(R.cotas(PA.SANA), barra_ancho_mm=12.0, disco_d_mm=18.0, tibia="lying down and solid"),
    "case": "rodilla-sana-sintetica",
}


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA}, ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_sintetica", generar, FICHA))
