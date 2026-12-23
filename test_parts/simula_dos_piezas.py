#!/usr/bin/env python3
"""Probeta de simula (dos-piezas-sin-junta): las dos placas atornilladas de `conjunto_dos_piezas.py` (sin juntas)
con sus medidas de `medir` sin laminado (se para antes de mirarlas).

Uso: python test_parts/simula_dos_piezas.py --salida DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _simula as PS
    from . import _solido as S
    from . import conjunto_dos_piezas as D
else:
    import _malla
    import _rodilla as R
    import _simula as PS
    import _solido as S
    import conjunto_dos_piezas as D

MEDIDAS = {D.BASE: "medidas/base.medir.json", D.TAPA: "medidas/tapa.medir.json"}
# lo que cambia el caso de la petición de la rodilla
PETICION = {"solidos": [D.BASE, D.TAPA], "fichas": [], "medidas": list(MEDIDAS.values())}

FICHA = {
    "nombre": "simula_dos_piezas",
    "que_prueba": "An assembly without joints: there is nothing to simulate.",
    "cotas": {"juntas": 0},
    "caso": "dos-piezas-sin-junta",
}


def _ficheros() -> tuple:
    steps = {D.BASE: S.texto_step(D.placa(4)), D.TAPA: S.texto_step(D.placa(3))}
    medidas = {MEDIDAS[r]: PS.recibo_de_medir(r, b) for r, b in steps.items()}
    return {R.CONJUNTO: R.texto_json(D.conjunto()), **steps, **medidas}, {}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, _ficheros)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_dos_piezas", generar, FICHA))
