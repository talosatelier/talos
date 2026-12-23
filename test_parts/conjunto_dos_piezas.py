#!/usr/bin/env python3
"""Probeta de encaja (dos-piezas-sanas): dos piezas impresas sencillas atornilladas, sin componente comprado.

- `base`: placa de 40 × 20 × 4 (x = −20 a 20, y = −10 a 10, z = 0 a 4); `tapa`: placa de 40 × 20 × 3 encima (z = 4 a
  7). Las dos con agujeros de paso de Ø2,4 en (±14, 0).
- Dos M2x10 con tuerca desde arriba (cabeza en z = 7, punta en z = −3: atraviesan 7 mm y sobran 3 para la tuerca).
- Holgura `base_tapa` de 0 mm (van apoyadas cara con cara). Montaje: la tapa baja 10 mm sobre la base y cada tornillo,
  15 mm. Sistema propio de cada placa = el de impresión (apoyada en z = 0).

Uso: python test_parts/conjunto_dos_piezas.py --salida DIR"""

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

BASE = "piezas/base.step"
TAPA = "piezas/tapa.step"
AGUJEROS = ((14, 0), (-14, 0))
PETICION = {"solidos": [BASE, TAPA], "fichas": []}       # lo que cambia el caso de la petición de la rodilla


def placa(grosor: float):
    s = R._caja(-20, -10, 0, 20, 10, grosor)
    for x, y in AGUJEROS:
        s = s.cut(R._cilindro_z(x, y, -1, grosor + 1, 2.4))
    return s.val()


def conjunto() -> dict:
    tornillos = [{"id": f"t{i}", "tipo": "tornillo", "une": ["tapa", "base"],
                  "tornillo": {"designacion": "M2x10", "cabeza": "alomada", "rosca_en": "tuerca"},
                  "posicion_mm": [float(x), float(y), 7.0], "eje": [0, 0, -1]} for i, (x, y) in enumerate(AGUJEROS, 1)]
    return {
        "formato": "talos-conjunto/1", "nombre": "dos_piezas", "base": "base",
        "piezas": [{"id": "base", "solido": BASE, "colocacion": {"posicion_mm": [0, 0, 0]}},
                   {"id": "tapa", "solido": TAPA, "colocacion": {"posicion_mm": [0, 0, 4]}}],
        "uniones": tornillos,
        "holguras": [{"nombre": "base_tapa", "entre": ["tapa", "base"], "minimo_mm": 0, "origen": "propuesta",
                      "detalle_origen": "resting face to face: no gap is asked for between them"}],
        "montaje": [{"paso": "poner_tapa", "mueve": ["tapa"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                    {"paso": "atornillar", "mueve": ["t1", "t2"], "direccion": [0, 0, -1], "recorrido_mm": 15}],
    }


FICHA = {
    "nombre": "conjunto_dos_piezas",
    "que_prueba": "Two printed parts joined with screws and nuts, with their assembly steps and their clearance: a "
                  "clean fit.",
    "cotas": {"base_mm": [40, 20, 4], "tapa_mm": [40, 20, 3], "agujero_d_mm": 2.4, "tornillos": "2 × M2x10",
              "holgura_base_tapa_mm": 0.0},
    "caso": "dos-piezas-sanas",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(placa(4)),
                                       TAPA: S.texto_step(placa(3))})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_dos_piezas", generar, FICHA))
