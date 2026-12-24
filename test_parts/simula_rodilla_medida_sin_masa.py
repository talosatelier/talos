#!/usr/bin/env python3
"""Probeta de simula (rodilla-pieza-sin-masa): la rodilla de serie con las medidas de `medir` sin laminado (sin masa).

Uso: python test_parts/simula_rodilla_medida_sin_masa.py --salida DIR"""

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
    "nombre": "simula_rodilla_medida_sin_masa",
    "que_prueba": "A measurement without slicing gives no mass: it is rejected, not estimated.",
    "cotas": R.cotas(),
    "caso": "rodilla-pieza-sin-masa",
}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(modo="sin_masa"))


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_medida_sin_masa", generar, FICHA))
