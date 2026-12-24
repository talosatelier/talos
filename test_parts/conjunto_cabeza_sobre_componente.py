#!/usr/bin/env python3
"""Probeta de encaja (cabeza-sobre-un-componente): una placa electrónica comprada, inventada, atornillada a una base impresa
con las cabezas apoyadas en ella. Hasta `encaja` 0.5.0 la orden se caía.

- `base`: placa de 50 × 30 × 8 (z = 0 a 8) con agujeros guía de Ø1,6 en (±18, 0). `controladora`: 44 × 24 × 1,6 encima
  (z = 8 a 9,6); su ficha, sintética y toda «medido», da una caja maciza y no declara los
  agujeros (podría: una fijación con rosca de tipo `paso`, como en conjunto_agujero_declarado.py).
- Dos M2x6 en plástico desde arriba (cabeza en z = 9,6, punta en z = 3,6). Montaje: la controladora baja y luego los dos.
- Queda «a mirar», y solo por eso: la cabeza apoya, pero si la controladora tiene ahí su agujero no lo dice nadie.

Uso: python test_parts/conjunto_cabeza_sobre_componente.py --salida DIR"""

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
FICHA_PLACA = "fichas/controladora.json"
AGUJEROS = ((18, 0), (-18, 0))
ALTO_BASE, ALTO_PLACA = 8.0, 1.6
PETICION = {"solidos": [BASE], "fichas": [FICHA_PLACA]}       # lo que cambia el caso de la petición de la rodilla
NOTA = "SYNTHETIC, for testing (test_parts/conjunto_cabeza_sobre_componente.py): not a real board and not a measurement"


def base():
    s = R._caja(-25, -15, 0, 25, 15, ALTO_BASE)
    for x, y in AGUJEROS:
        s = s.cut(R._cilindro_z(x, y, -1, ALTO_BASE + 1, 1.6))
    return s.val()


def ficha_placa() -> dict:
    def dato(valor):
        return {"valor": valor, "estado": "medido", "nota": NOTA}
    return {"formato": "talos-ficha/1", "nombre": "controladora (prueba)", "fabricante": "prueba", "tipo": "pasivo",
            "nota": NOTA,
            "fuentes": [{"id": "hoja", "titulo": "Synthetic value of the test part", "url": "https://example.com/hoja",
                         "leida": "2026-12-22"}],
            "masa_g": dato(5.0), "caja_mm": {"x": dato(44), "y": dato(24), "z": dato(ALTO_PLACA)},
            "formas": [{"tipo": "caja", "parte": "cuerpo", "min": [-22, -12, 0], "max": [22, 12, ALTO_PLACA],
                        "estado": "medido", "nota": NOTA}],
            "fijaciones": []}


def conjunto() -> dict:
    tornillos = [{"id": f"t{i}", "tipo": "tornillo", "une": ["controladora", "base"],
                  "tornillo": {"designacion": "M2x6", "cabeza": "alomada", "rosca_en": "plastico"},
                  "posicion_mm": [float(x), float(y), ALTO_BASE + ALTO_PLACA], "eje": [0, 0, -1]}
                 for i, (x, y) in enumerate(AGUJEROS, 1)]
    return {
        "formato": "talos-conjunto/1", "nombre": "controladora_atornillada", "base": "base",
        "piezas": [{"id": "base", "solido": BASE, "colocacion": {"posicion_mm": [0, 0, 0]}}],
        "componentes": [{"id": "controladora", "ficha": FICHA_PLACA, "colocacion": {"posicion_mm": [0, 0, ALTO_BASE]}}],
        "uniones": tornillos,
        "montaje": [{"paso": "poner_controladora", "mueve": ["controladora"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                    {"paso": "atornillar", "mueve": ["t1", "t2"], "direccion": [0, 0, -1], "recorrido_mm": 15}],
    }


FICHA = {
    "nombre": "conjunto_cabeza_sobre_componente",
    "que_prueba": "Two screws with the head on a bought board: its datasheet does not declare the holes, so it is "
                  "left to review.",
    "cotas": {"base_mm": [50, 30, 8], "controladora_mm": [44, 24, 1.6], "guia_d_mm": 1.6, "tornillos": "2 × M2x6"},
    "caso": "cabeza-sobre-un-componente",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(base()),
                                       FICHA_PLACA: R.texto_json(ficha_placa())})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_cabeza_sobre_componente", generar, FICHA))
