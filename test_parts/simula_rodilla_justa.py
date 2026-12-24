#!/usr/bin/env python3
"""Probeta de simula (rodilla-justa): la rodilla de serie con un pie de 1100 g a 42 mm (g·1,1·0,042 = 0,45 N·m más la tibia:
entre 0,42 y 0,52 N·m, los pares de bloqueo del XL330 a 3,7 y a 5 V) y las medidas con el laminado de verdad.
La usan los casos rodilla-justa (5 V) y rodilla-a-menos-tension (3,7 V).

Uso: python test_parts/simula_rodilla_justa.py --output DIR [--appimage PATH]"""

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


def _conjunto() -> dict:
    c = R.conjunto()
    c["payloads"][0]["mass_g"] = 1100
    return c

FICHA = {
    "name": "simula_rodilla_justa",
    "what_it_tests": "Enough torque at 5 V with less margin than asked for; not enough at 3.7 V.",
    "upper_bounds": dict(R.cotas(), pie_g=1100, pie_mm=42),
    "case": "rodilla-justa",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(c=_conjunto(), modo="slicing", appimage=appimage))


def no_generados(appimage: Path | None = None) -> dict:
    return PS.no_generados(appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_justa", generar, FICHA, argumentos=(S.APPIMAGE,), no_generados=no_generados))
