#!/usr/bin/env python3
"""Probeta de encaja (agujero-de-paso-declarado): la de conjunto_cabeza_sobre_componente con los dos agujeros de la placa
comprada declarados en su ficha, medidos: dos fijaciones con rosca de tipo `through` y Ø2,4, por las que pasan los M2x6 sin
que se cuele su cabeza (Ø4, supuesta). Lo que quedaba «a mirar» se quita con motivo y el conjunto pasa.

Uso: python test_parts/conjunto_agujero_declarado.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
    from . import conjunto_cabeza_sobre_componente as P
else:
    import _malla
    import _rodilla as R
    import _solido as S
    import conjunto_cabeza_sobre_componente as P

PETICION = P.PETICION
PASO_D = 2.4


def ficha_placa() -> dict:
    f = P.ficha_placa()

    def dato(valor):
        return {"value": valor, "status": "measured", "note": P.NOTA}
    f["mounting_holes"] = [{"id": f"esquina_{i}", "on": "body", "position_mm": dato([x, y, P.ALTO_PLACA]), "axis": [0, 0, -1],
                        "thread": {"type": "through", "designation": dato("clearance hole for M2"),
                                  "usable_depth_mm": dato(P.ALTO_PLACA), "hole_diameter_mm": dato(PASO_D)}}
                       for i, (x, y) in enumerate(P.AGUJEROS, 1)]
    return f


FICHA = {
    "name": "conjunto_agujero_declarado",
    "what_it_tests": "Two screws with the head on a bought board whose datasheet declares its clearance holes: they "
                  "hold it down.",
    "upper_bounds": {**P.FICHA["upper_bounds"], "paso_d_mm": PASO_D},
    "case": "agujero-de-paso-declarado",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(P.conjunto()), P.BASE: S.texto_step(P.base()),
                                       P.FICHA_PLACA: R.texto_json(ficha_placa())})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_agujero_declarado", generar, FICHA))
