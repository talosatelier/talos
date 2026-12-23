#!/usr/bin/env python3
"""Probeta de aguanta (materiales-de-quien-pide): la tibia de pie y maciza, que con la tabla de serie no aguanta, y una tabla de
materiales propia (`materiales/propios.json`) que le da al PLA diez veces la resistencia de la ficha. La tabla vale —cada dato dice de
dónde sale— y con ella la misma pieza aguanta: el recibo, entero y en corto, tiene que decir que la vara es otra.

Uso: python test_parts/aguanta_rodilla_materiales_propios.py --salida DIR"""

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

VECES = 10
FICHA = {
    "nombre": "aguanta_rodilla_materiales_propios",
    "que_prueba": "La pieza que no aguanta con la tabla de serie aguanta con una tabla de quien pide.",
    "cotas": dict(R.cotas(PA.SANA), tibia="de pie y maciza", pla_por=VECES),
    "caso": "materiales-de-quien-pide",
}
PROPIOS = "materiales/propios.json"


def _propios() -> bytes:
    import json
    from talos_trabajadores.aguanta import materiales as MA
    _, tabla = MA.leer(None)
    tabla["nota"] = "De mentira, para la probeta: el PLA de la tabla de serie con diez veces su resistencia."
    pla = tabla["materiales"]["PLA"]
    for dato in ("traccion_xy_mpa", "traccion_z_mpa"):
        pla[dato]["valor"] *= VECES
        pla[dato]["fuente"] = {"titulo": "Inventado para esta probeta", "leida": "2026-12-19",
                               "url": "test_parts/aguanta_rodilla_materiales_propios.py"}
    return (json.dumps(tabla, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def generar(carpeta: Path) -> list[Path]:
    def hacer():
        f, no = PA.ficheros(PA.SANA, c=PA.conjunto_sano(), ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})
        return {**f, PROPIOS: _propios()}, no
    return PA.generar(carpeta, hacer)

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_materiales_propios", generar, FICHA))
