#!/usr/bin/env python3
"""Probeta de encaja (cabeza-contra-la-pieza-donde-rosca): una bandeja impresa con un reborde y, dentro, una tapa atornillada
a ella. El reborde queda a 1,8 mm del eje de uno de los tornillos: 0,2 mm dentro de su cabeza (Ø4, supuesta). Hasta `encaja`
0.5.1 un tornillo no se miraba contra la pieza donde rosca, y salía «encaja».

- `base`: placa de 40 × 20 × 5 (x = −20 a 20, y = −10 a 10, z = 0 a 5) con agujeros guía de Ø1,6 en (±14, 0) y un reborde
  de x = 15,8 a 20 y 5 mm de alto (z = 5 a 10). `tapa`: 35,5 × 20 × 2 encima (x = −20 a 15,5, z = 5 a 7), con agujeros de
  paso de Ø2,4: a 0,3 mm del reborde.
- Dos M2x6 en plástico desde arriba (cabeza de Ø4, z = 7 a 8,6). `t1`, en x = 14, da en el reborde: el segmento del disco
  a más de 1,8 mm de su centro, 4 · acos(0,9) − 1,8 · √(4 − 1,8²) = 0,2349 mm², por 1,6 de alto: 0,3758 mm³. `t2`, en
  x = −14, no tiene nada cerca.

Uso: python test_parts/conjunto_cabeza_contra_el_reborde.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
else:
    import _malla
    import _rodilla as R
    import _solido as S

BASE = "parts/base.step"
TAPA = "parts/tapa.step"
AGUJEROS = ((14, 0), (-14, 0))
ALTO_BASE, ALTO_TAPA, REBORDE_X, ALTO_REBORDE, AIRE_TAPA = 5.0, 2.0, 15.8, 5.0, 0.3
PETICION = {"solids": [BASE, TAPA], "datasheets": []}       # lo que cambia el caso de la petición de la rodilla


def base():
    s = R._caja(-20, -10, 0, 20, 10, ALTO_BASE).union(R._caja(REBORDE_X, -10, 0, 20, 10, ALTO_BASE + ALTO_REBORDE))
    for x, y in AGUJEROS:
        s = s.cut(R._cilindro_z(x, y, -1, ALTO_BASE, 1.6))
    return s.val()


def tapa():
    s = R._caja(-20, -10, 0, REBORDE_X - AIRE_TAPA, 10, ALTO_TAPA)
    for x, y in AGUJEROS:
        s = s.cut(R._cilindro_z(x, y, -1, ALTO_TAPA + 1, 2.4))
    return s.val()


def conjunto() -> dict:
    return {
        "format": "talos-assembly/1", "name": "cabeza_contra_el_reborde", "base": "base",
        "parts": [{"id": "base", "solid": BASE, "placement": {"position_mm": [0, 0, 0]}},
                   {"id": "tapa", "solid": TAPA, "placement": {"position_mm": [0, 0, ALTO_BASE]}}],
        "connections": [{"id": f"t{i}", "type": "screw", "joins": ["tapa", "base"],
                     "screw": {"designation": "M2x6", "head": "button_head", "threads_into": "plastic"},
                     "position_mm": [float(x), float(y), ALTO_BASE + ALTO_TAPA], "axis": [0, 0, -1]}
                    for i, (x, y) in enumerate(AGUJEROS, 1)],
        "assembly_steps": [{"step": "poner_tapa", "moves": ["tapa"], "direction": [0, 0, -1], "travel_mm": 10},
                    {"step": "atornillar", "moves": ["t1", "t2"], "direction": [0, 0, -1], "travel_mm": 15}],
    }


FICHA = {
    "name": "conjunto_cabeza_contra_el_reborde",
    "what_it_tests": "The rim of the part a screw threads into, 0.2 mm inside its head: it collides as assembled.",
    "upper_bounds": {"base_mm": [40, 20, 5], "tapa_mm": [35.5, 20, 2], "reborde_al_eje_mm": 1.8, "cabeza_d_mm": 4.0,
              "screws": "2 × M2x6 in plastic", "comun_mm3": 0.3758},
    "case": "cabeza-contra-la-pieza-donde-rosca",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(base()),
                                       TAPA: S.texto_step(tapa())})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_cabeza_contra_el_reborde", generar, FICHA))
