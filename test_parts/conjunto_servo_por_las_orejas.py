#!/usr/bin/env python3
"""Probeta de encaja (salida-del-servo-contra-sus-tornillos): un servo comprado, inventado, atornillado por sus dos orejas
a una base impresa, con una barra en su salida que gira a la altura de las cabezas. A 0° no se tocan; hacia los 90°, la
barra da en ellas. Hasta `encaja` 0.5.0 un tornillo no se miraba contra ninguna parte del componente que aprieta.

- `base`: placa de 50 × 50 × 8 (z = 0 a 8) con agujeros guía de Ø1,6 en (±12, 0). `servo` encima, con su eje en Z por el
  origen: las orejas, 32 × 12 × 2 (z = 8 a 10), con sus agujeros de paso de Ø2,4 declarados; la salida, un cubo de 4 × 4
  y una barra de 4 mm de ancho que llega a y = 16 (z = 10,5 a 12,5). `brazo`: una placa impresa que sigue la barra.
- Dos M2x6 en plástico (cabeza de Ø4, z = 10 a 11,6). La esquina de la barra, a √(16² + 2²) = 16,1 mm del eje, pasa de
  los 10 mm donde empiezan las cabezas; su costado (a 2 mm del eje) las toca cuando 12 · cos θ = 2 + 2: θ = 70,5°.
- Lo que gira no va atornillado (`body_without_connection`): solo cuenta el barrido.

Uso: python test_parts/conjunto_servo_por_las_orejas.py --output DIR"""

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

BASE, BRAZO, FICHA_SERVO = "parts/base.step", "parts/brazo.step", "datasheets/servo_de_orejas.json"
PETICION = {"solids": [BASE, BRAZO], "datasheets": [FICHA_SERVO]}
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
        return {"value": valor, "status": "measured", "note": NOTA}

    def caja(parte, minimo, maximo):
        return {"type": "box", "component_part": parte, "min": minimo, "max": maximo, "status": "measured", "note": NOTA}
    return {"format": "talos-datasheet/1", "name": "servo de orejas (prueba)", "manufacturer": "prueba", "type": "actuator",
            "note": NOTA,
            "sources": [{"id": "hoja", "title": "Synthetic value of the test part", "url": "https://example.com/hoja",
                         "read_on": "2026-12-22"}],
            "mass_g": dato(10.0), "box_mm": {"x": dato(32), "y": dato(22), "z": dato(4.5)},
            "shapes": [caja("body", [-16, -6, 0], [16, 6, ALTO_OREJA]),
                       caja("output", [-2, -2, 2.1], [2, 2, Z_BARRA + 2]),
                       caja("output", [-2, -2, Z_BARRA], [2, 16, Z_BARRA + 2])],
            "mounting_holes": [{"id": f"oreja_{i}", "on": "body", "position_mm": dato([x, 0, ALTO_OREJA]), "axis": [0, 0, -1],
                            "thread": {"type": "through", "designation": dato("clearance hole for M2"),
                                      "usable_depth_mm": dato(ALTO_OREJA), "hole_diameter_mm": dato(2.4)}}
                           for i, x in enumerate((-OREJA_X, OREJA_X), 1)],
            "actuator": {"axis": {"point_mm": dato([0, 0, 0]), "direction": [0, 0, 1]},
                         "voltage_v": {"min": dato(4.0), "max": dato(6.0), "recommended": dato(5.0)},
                         "stall_torque": [{"voltage_v": 5.0, "torque_nm": dato(0.5)}]}}


def conjunto() -> dict:
    def baja(paso, *mueve):
        return {"step": paso, "moves": list(mueve), "direction": [0, 0, -1], "travel_mm": 20}
    return {
        "format": "talos-assembly/1", "name": "servo_por_las_orejas", "base": "base",
        "parts": [{"id": "base", "solid": BASE, "placement": {"position_mm": [0, 0, 0]}},
                   {"id": "brazo", "solid": BRAZO, "placement": {"position_mm": [0, 0, ALTO_BASE + Z_BARRA]}}],
        "components": [{"id": "servo", "datasheet": FICHA_SERVO, "placement": {"position_mm": [0, 0, ALTO_BASE]}}],
        "connections": [{"id": f"t{i}", "type": "screw", "joins": ["servo", "base"],
                     "screw": {"designation": "M2x6", "head": "button_head", "threads_into": "plastic"},
                     "position_mm": [x, 0, ALTO_BASE + ALTO_OREJA], "axis": [0, 0, -1]}
                    for i, x in enumerate((-OREJA_X, OREJA_X), 1)],
        "joints": [{"id": "giro", "type": "revolute", "parent": "base", "child": "brazo", "actuator": "servo",
                    "axis": {"point_mm": [0, 0, ALTO_BASE], "direction": [0, 0, 1]}, "limits_deg": [-90, 90],
                    "origin": "TALOS test part: test limits."}],
        "assembly_steps": [baja("poner_servo", "servo"), baja("atornillar", "t1", "t2"), baja("poner_brazo", "brazo")],
    }


FICHA = {
    "name": "conjunto_servo_por_las_orejas",
    "what_it_tests": "A bar on the servo's own output hits the heads of the screws in its ears: a collision when turning.",
    "upper_bounds": {"orejas_mm": [32, 12, 2], "barra_mm": [4, 18, 2],
              "screws": "2 × M2x6 at (±12, 0)", "toca_a_grados": 70.5},
    "case": "salida-del-servo-contra-sus-tornillos",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: {R.CONJUNTO: R.texto_json(conjunto()), BASE: S.texto_step(base()),
                                       BRAZO: S.texto_step(brazo()), FICHA_SERVO: R.texto_json(ficha_servo())})


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_servo_por_las_orejas", generar, FICHA))
