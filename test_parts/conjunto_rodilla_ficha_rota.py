#!/usr/bin/env python3
"""Probeta de encaja (ficha-rota): la rodilla de serie con la ficha del servo de `tipo` «motor», que `talos-ficha/1` no
admite (actuador o pasivo).

Uso: python test_parts/conjunto_rodilla_ficha_rota.py --salida DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R


def _ficha() -> bytes:
    f = json.loads(R.texto_ficha())
    f["tipo"] = "motor"
    return R.texto_json(f)


FICHA = {
    "nombre": "conjunto_rodilla_ficha_rota",
    "que_prueba": "A datasheet that does not meet its contract: type «motor».",
    "cotas": {"tipo_de_la_ficha": "motor"},
    "caso": "ficha-rota",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(ficha=_ficha()))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_ficha_rota", generar, FICHA))
