#!/usr/bin/env python3
"""Probeta de simula (dos-piezas-sin-junta): las dos placas atornilladas de `conjunto_dos_piezas.py` (sin juntas)
con sus medidas de `medir` sin laminado (se para antes de mirarlas).

Uso: python test_parts/simula_dos_piezas.py --output DIR"""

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

MEDIDAS = {D.BASE: "medidas/base.measure.json", D.TAPA: "medidas/tapa.measure.json"}
# lo que cambia el caso de la petición de la rodilla
PETICION = {"solids": [D.BASE, D.TAPA], "datasheets": [], "measure_receipts": list(MEDIDAS.values())}

FICHA = {
    "name": "simula_dos_piezas",
    "what_it_tests": "An assembly without joints: there is nothing to simulate.",
    "upper_bounds": {"joints": 0},
    "case": "dos-piezas-sin-junta",
}


def _ficheros() -> tuple:
    steps = {D.BASE: S.texto_step(D.placa(4)), D.TAPA: S.texto_step(D.placa(3))}
    medidas = {MEDIDAS[r]: PS.recibo_de_medir(r, b) for r, b in steps.items()}
    return {R.CONJUNTO: R.texto_json(D.conjunto()), **steps, **medidas}, {}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, _ficheros)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_dos_piezas", generar, FICHA))
