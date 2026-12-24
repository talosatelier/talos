#!/usr/bin/env python3
"""Probeta de aguanta (materiales-sin-fuente): la rodilla sana y una tabla de materiales (`materials/rotos.json`) cuyo PLA no dice de
dónde sale su resistencia entre capas.

Uso: python test_parts/aguanta_rodilla_materiales_rotos.py --output DIR"""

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
    "name": "aguanta_rodilla_materiales_rotos",
    "what_it_tests": "A materials table with a value that has no source.",
    "upper_bounds": dict(R.cotas(PA.SANA), dato_sin_fuente="PLA.tensile_strength_z_mpa"),
    "case": "materiales-sin-fuente",
}
ROTOS = "materials/rotos.json"


def _rotos() -> bytes:
    import json
    from talos_trabajadores.aguanta import materiales as MA
    _, tabla = MA.leer(None)
    del tabla["materials"]["PLA"]["tensile_strength_z_mpa"]["source"]
    return (json.dumps(tabla, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def generar(carpeta: Path) -> list[Path]:
    def hacer():
        f, no = PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA}, ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})
        return {**f, ROTOS: _rotos()}, no
    return PA.generar(carpeta, hacer)

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_materiales_rotos", generar, FICHA))
