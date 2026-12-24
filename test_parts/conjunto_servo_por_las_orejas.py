#!/usr/bin/env python3
"""Probeta de encaja (salida-del-servo-contra-sus-tornillos): un servo comprado, inventado, atornillado por sus dos orejas
a una base impresa, con una barra en su salida que gira a la altura de las cabezas. A 0° no se tocan; hacia los 90°, la
barra da en ellas. Hasta `encaja` 0.5.0 un tornillo no se miraba contra ninguna parte del componente que aprieta.

- `base`: placa de 50 × 50 × 8 (z = 0 a 8) con agujeros guía de Ø1,6 en (±12, 0). `servo` encima, con su eje en Z por el
  origen: las orejas, 32 × 12 × 2 (z = 8 a 10), con sus agujeros de paso de Ø2,4 declarados; la salida, un cubo de 4 × 4
  y una barra de 4 mm de ancho que llega a y = 16 (z = 10,5 a 12,5). `brazo`: una placa impresa que sigue la barra.
- Dos M2x6 en plástico (cabeza de Ø4, z = 10 a 11,6). La esquina de la barra, a √(16² + 2²) = 16,1 mm del eje, pasa de
  los 10 mm donde empiezan las cabezas; su costado (a 2 mm del eje) las toca cuando 12 · cos θ = 2 + 2: θ = 70,5°.
- Lo que gira no va atornillado (`cuerpo_sin_union`): solo cuenta el barrido.

Uso: python test_parts/conjunto_servo_por_las_orejas.py --salida DIR"""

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

BASE, BRAZO, FICHA_SERVO = "piezas/base.step", "piezas/brazo.step", "fichas/servo_de_orejas.json"
PETICION = {"solidos": [BASE, BRAZO], "fichas": [FICHA_SERVO]}
ALTO_BASE, ALTO_OREJA, OREJA_X, ALTO_BRAZO = 8.0, 2.0, 12.0, 2.0
Z_BARRA = 2.5                     # sobre la cara de abajo de las orejas; las cabezas van de 2 a 3,6
NOTA = "SYNTHETIC, for testing (test_parts/conjunto_servo_por_las_orejas.py): not a real servo and not a measurement"


def base():
    s = R._caja(-25, -25, 0, 25, 25, ALTO_BASE)
    for x in (-OREJA_X, OREJA_X):
        s = s.cut(R._cilindro_z(x, 0, -1, ALTO_BASE + 1, 1.6))
    return s.val()


def brazo():
    return R._caja(-2, 16, 0, 2, 24, ALTO_BRAZO).val()


def ficha_servo() -> dict:
    def dato(valor):
        return {"valor": valor, "estado": "medido", "nota": NOTA}

    def caja(parte, minimo, maximo):
        return {"tipo": "caja", "parte": parte, "min": minimo, "max": maximo, "estado": "medido", "nota": NOTA}
    return {"formato": "talos-ficha/1", "nombre": "servo de orejas (prueba)", "fabricante": "prueba", "tipo": "actuador",
            "nota": NOTA,
            "fuentes": [{"id": "hoja", "titulo": "Synthetic value of the test part", "url": "https://example.com/hoja",
                         "leida": "2026-12-22"}],
            "masa_g": dato(10.0), "caja_mm": {"x": dato(32), "y": dato(22), "z": dato(4.5)},
            "formas": [caja("cuerpo", [-16, -6, 0], [16, 6, ALTO_OREJA]),
                       caja("salida", [-2, -2, 2.1], [2, 2, Z_BARRA + 2]),
                       caja("salida", [-2, -2, Z_BARRA], [2, 16, Z_BARRA + 2])],
            "fijaciones": [{"id": f"oreja_{i}", "en": "cuerpo", "posicion_mm": dato([x, 0, ALTO_OREJA]), "eje": [0, 0, -1],
                            "rosca": {"tipo": "paso", "designacion": dato("clearance hole for M2"),
                                      "profundidad_util_mm": dato(ALTO_OREJA), "diametro_agujero_mm": dato(2.4)}}
                           for i, x in enumerate((-OREJA_X, OREJA_X), 1)],
            "actuador": {"eje": {"punto_mm": dato([0, 0, 0]), "direccion": [0, 0, 1]},
                         "tension_v": {"min": dato(4.0), "max": dato(6.0), "recomendada": dato(5.0)},
                         "par_bloqueo": [{"tension_v": 5.0, "par_nm": dato(0.5)}]}}


def conjunto() -> dict:
    def baja(paso, *mueve):
        return {"paso": paso, "mueve": list(mueve), "direccion": [0, 0, -1], "recorrido_mm": 20}
    return {
        "formato": "talos-conjunto/1", "nombre": "servo_por_las_orejas", "base": "base",
        "piezas": [{"id": "base", "solido": BASE, "colocacion": {"posicion_mm": [0, 0, 0]}},
                   {"id": "brazo", "solido": BRAZO, "colocacion": {"posicion_mm": [0, 0, ALTO_BASE + Z_BARRA]}}],
        "componentes": [{"id": "servo", "ficha": FICHA_SERVO, "colocacion": {"posicion_mm": [0, 0, ALTO_BASE]}}],
        "uniones": [{"id": f"t{i}", "tipo": "tornillo", "une": ["servo", "base"],
                     "tornillo": {"designacion": "M2x6", "cabeza": "alomada", "rosca_en": "plastico"},
                     "posicion_mm": [x, 0, ALTO_BASE + ALTO_OREJA], "eje": [0, 0, -1]}
                    for i, x in enumerate((-OREJA_X, OREJA_X), 1)],
        "juntas": [{"id": "giro", "tipo": "giro", "padre": "base", "hijo": "brazo", "actuador": "servo",
                    "eje": {"punto_mm": [0, 0, ALTO_BASE], "direccion": [0, 0, 1]}, "limites_grados": [-90, 90],
                    "origen": "TALOS test part: test limits."}],
        "montaje": [baja("poner_servo", "servo"), baja("atornillar", "t1", "t2"), baja("poner_brazo", "brazo")],
    }


FICHA = {
    "nombre": "conjunto_servo_por_las_orejas",
    "que_prueba": "A bar on the servo's own output hits the heads of the screws in its ears: a collision when turning.",
    "cotas": {"orejas_mm": [32, 12, 2], "barra_mm": [4, 18, 2],
              "tornillos": "2 × M2x6 at (±12, 0)", "toca_a_grados": 70.5},
    "caso": "salida-del-servo-contra-sus-tornillos",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(base()),
                                       BRAZO: S.texto_step(brazo()), FICHA_SERVO: R.texto_json(ficha_servo())})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_servo_por_las_orejas", generar, FICHA))
