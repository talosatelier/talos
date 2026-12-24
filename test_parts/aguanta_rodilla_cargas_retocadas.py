#!/usr/bin/env python3
"""La rodilla de serie, que no aguanta, con el fichero de cargas de `simula` retocado a mano: cada fuerza, cada momento
y el par de bloqueo, a la quinta parte (la sonda h2 de C8, D-065). Cumple su esquema, es de su conjunto y cada corte
sigue en su sitio: lo único que lo delata es la huella que publicó el recibo de `simula`, que va sin tocar.

Uso: python test_parts/aguanta_rodilla_cargas_retocadas.py --output DIR"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R

FACTOR = 0.2

FICHA = {
    "name": "aguanta_rodilla_cargas_retocadas",
    "what_it_tests": "Loads lowered by hand are not the ones the simulation published.",
    "upper_bounds": dict(R.cotas(), factor_de_las_cargas=FACTOR),
    "case": "cargas-retocadas",
}


def retocar(b: bytes, _=None) -> bytes:
    """Las cargas con fuerzas, momentos y par de bloqueo × FACTOR."""
    c = json.loads(b)
    for j in c["joints"]:
        j["stall_torque_nm"] *= FACTOR
    for caso in c["cases"]:
        for k in caso["cuts"]:
            for campo in ("force_n", "moment_nm"):
                k[campo] = [x * FACTOR for x in k[campo]]
            if k.get("axis_moment_nm") is not None:
                k["axis_moment_nm"] *= FACTOR
    return (json.dumps(c, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(cambiar={PA.CARGAS: retocar}))


if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_cargas_retocadas", generar, FICHA))
