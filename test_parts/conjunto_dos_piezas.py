#!/usr/bin/env python3
"""Probeta de encaja (dos-piezas-sanas): dos piezas impresas sencillas atornilladas, sin componente comprado.

- `base`: placa de 40 × 20 × 4 (x = −20 a 20, y = −10 a 10, z = 0 a 4); `tapa`: placa de 40 × 20 × 3 encima (z = 4 a
  7). Las dos con agujeros de paso de Ø2,4 en (±14, 0).
- Dos M2x10 con tuerca desde arriba (cabeza en z = 7, punta en z = −3: atraviesan 7 mm y sobran 3 para la tuerca).
- Holgura `base_tapa` de 0 mm (van apoyadas cara con cara). Montaje: la tapa baja 10 mm sobre la base y cada tornillo,
  15 mm. Sistema propio de cada placa = el de impresión (apoyada en z = 0).

Uso: python test_parts/conjunto_dos_piezas.py --output DIR"""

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
PETICION = {"solids": [BASE, TAPA], "datasheets": []}       # lo que cambia el caso de la petición de la rodilla


def placa(grosor: float):
    s = R._caja(-20, -10, 0, 20, 10, grosor)
    for x, y in AGUJEROS:
        s = s.cut(R._cilindro_z(x, y, -1, grosor + 1, 2.4))
    return s.val()


def conjunto() -> dict:
    tornillos = [{"id": f"t{i}", "type": "screw", "joins": ["tapa", "base"],
                  "screw": {"designation": "M2x10", "head": "button_head", "threads_into": "nut"},
                  "position_mm": [float(x), float(y), 7.0], "axis": [0, 0, -1]} for i, (x, y) in enumerate(AGUJEROS, 1)]
    return {
        "format": "talos-assembly/1", "name": "dos_piezas", "base": "base",
        "parts": [{"id": "base", "solid": BASE, "placement": {"position_mm": [0, 0, 0]}},
                   {"id": "tapa", "solid": TAPA, "placement": {"position_mm": [0, 0, 4]}}],
        "connections": tornillos,
        "clearances": [{"name": "base_tapa", "between": ["tapa", "base"], "min_mm": 0, "origin": "proposal",
                      "origin_detail": "resting face to face: no gap is asked for between them"}],
        "assembly_steps": [{"step": "poner_tapa", "moves": ["tapa"], "direction": [0, 0, -1], "travel_mm": 10},
                    {"step": "atornillar", "moves": ["t1", "t2"], "direction": [0, 0, -1], "travel_mm": 15}],
    }


FICHA = {
    "name": "conjunto_dos_piezas",
    "what_it_tests": "Two printed parts joined with screws and nuts, with their assembly steps and their clearance: a "
                  "clean fit.",
    "upper_bounds": {"base_mm": [40, 20, 4], "tapa_mm": [40, 20, 3], "hole_d_mm": 2.4, "screws": "2 × M2x10",
              "holgura_base_tapa_mm": 0.0},
    "case": "dos-piezas-sanas",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(placa(4)),
                                       TAPA: S.texto_step(placa(3))})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_dos_piezas", generar, FICHA))
