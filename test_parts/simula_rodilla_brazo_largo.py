#!/usr/bin/env python3
"""Probeta de simula (rodilla-brazo-largo): la rodilla de serie con el pie de 500 g a 120 mm del eje (g·0,5·0,12 = 0,59 N·m,
más que los 0,52 N·m del XL330 a 5 V) y las medidas con el laminado de verdad.

Uso: python test_parts/simula_rodilla_brazo_largo.py --salida DIR [--appimage RUTA]"""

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
    c["cargas"][0].update(masa_g=500, posicion_mm=[0, 120, c["cargas"][0]["posicion_mm"][2]])
    return c

FICHA = {
    "nombre": "simula_rodilla_brazo_largo",
    "que_prueba": "With the load too far away the servo does not have enough torque, and the receipt says how much "
                  "is missing.",
    "cotas": dict(R.cotas(), pie_g=500, pie_mm=120),
    "caso": "rodilla-brazo-largo",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(c=_conjunto(), modo="laminado", appimage=appimage))


def no_generados(appimage: Path | None = None) -> dict:
    return PS.no_generados(appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_brazo_largo", generar, FICHA, argumentos=(S.APPIMAGE,), no_generados=no_generados))
