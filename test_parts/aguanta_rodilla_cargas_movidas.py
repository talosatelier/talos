#!/usr/bin/env python3
"""Probeta de aguanta (cargas-que-no-cuadran): la rodilla sana con el `punto_mm` del corte tibia–servo_rodilla de `sostener_rodilla`
movido 0,01 mm en x: el fichero valida contra su esquema, pero no cuadra con el conjunto en su postura.

Uso: python test_parts/aguanta_rodilla_cargas_movidas.py --salida DIR"""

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
    "nombre": "aguanta_rodilla_cargas_movidas",
    "que_prueba": "A cut point moved by 0.01 mm: the command's own kinematics sees it.",
    "cotas": dict(R.cotas(PA.SANA), punto_movido_mm=0.01),
    "caso": "cargas-que-no-cuadran",
}


def _mover(b: bytes, _) -> bytes:
    import json
    c = json.loads(b)
    caso = next(x for x in c["casos"] if x["id"] == "sostener_rodilla")
    corte = next(k for k in caso["cortes"] if k["entre"] == ["tibia", "servo_rodilla"])
    corte["punto_mm"][0] += 0.01
    return (json.dumps(c, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA}, ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}, cambiar={PA.CARGAS: _mover}))

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_cargas_movidas", generar, FICHA))
