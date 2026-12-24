#!/usr/bin/env python3
"""Probeta de simula (todo-medido-sostiene): la rodilla de serie con la ficha SINTÉTICA del XL330 con todo «medido» (`_simula.ficha_toda_medida`;
no es una medida de verdad), la masa de cada tornillo declarada (0,3 g) y las medidas con el laminado de verdad.

Uso: python test_parts/simula_rodilla_todo_medido.py --salida DIR [--appimage RUTA]"""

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
    "nombre": "simula_rodilla_todo_medido",
    "que_prueba": "With every datasheet value measured and the screw masses declared, there is enough torque and it "
                  "passes.",
    "cotas": dict(R.cotas(), pie_g=100, pie_mm=42, tornillo_g=0.3),
    "caso": "todo-medido-sostiene",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    return PS.generar(carpeta, lambda: PS.ficheros(c=PS.con_masa_de_tornillos(R.conjunto()), ficha=PS.ficha_toda_medida(), modo="laminado",
                       appimage=appimage))


def no_generados(appimage: Path | None = None) -> dict:
    return PS.no_generados(appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_rodilla_todo_medido", generar, FICHA, argumentos=(S.APPIMAGE,), no_generados=no_generados))
