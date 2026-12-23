#!/usr/bin/env python3
"""Probeta de simula (rodilla-sana): la rodilla de serie de `_rodilla.py` con la ficha del XL330 de verdad y las medidas de muslo y tibia
con la masa de su laminado de verdad (Bambu Studio y el proyecto neutro). Sin Bambu Studio deja el conjunto, los STEP
y la ficha, y las medidas van en `not_generated`.

Uso: python test_parts/simula_rodilla.py --output DIR [--appimage PATH]"""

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
    "name": "simula_rodilla",
    "what_it_tests": "The knee with the 100 g foot at 42 mm: enough torque with margin, to review because the datasheet "
                  "is not measured.",
    "upper_bounds": dict(R.cotas(), pie_g=100, pie_mm=42),
    "case": "rodilla-sana",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(modo="slicing", appimage=appimage))


def no_generados(appimage: Path | None = None) -> dict:
    return PS.no_generados(appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla", generar, FICHA, argumentos=(S.APPIMAGE,), no_generados=no_generados))
