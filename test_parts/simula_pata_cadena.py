#!/usr/bin/env python3
"""Probeta de simula (pata-en-cadena): una pata de dos juntas en serie con la rodilla doblada a cero, donde la peor
postura de la cadera es con la rodilla estirada (s2 de la revisión C4-R). Cadera en el origen y rodilla en (0, 0, −40),
ejes X, gravedad −Z, límites ±90°; muslo (barra de 4 × 4 × 40 mm) con una carga de 20 g en z −20, el servo de la
rodilla (10 g) en la rodilla, tibia (barra de 4 × 60 × 4 mm) con una carga de 20 g en (0, 30, −40) y el pie (50 g) en
(0, 60, −40). Con la pata estirada la cadera pide g·Σ m·d ≈ 0,1 kg · g · 0,072 m = 0,0706 N·m (más lo poco que pesan
las barras), y el servo de prueba da 0,12 N·m: 1,7× < 2 → low_torque_margin. Con la rodilla a cero (lo que miraba
simula 0.1.0 antes de su revisión) pedía 0,0499 y daba «pasa».

Las medidas llevan el laminado SINTÉTICO de `_solido.recibo_sintetico` (1 g/cm³ de cada barra): el caso prueba la
búsqueda de la peor postura, no un laminado, y así no necesita Bambu Studio. La ficha del servo es SINTÉTICA (dato de
prueba con todo «medido», dicho en cada nota).

Uso: python test_parts/simula_pata_cadena.py --output DIR"""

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

FICHA_SERVO = "datasheets/servo_prueba.json"
CAJAS = {"pelvis": (-10, 0, -5, 10, 10, 5), "muslo": (-2, -2, -40, 2, 2, 0), "tibia": (-2, 0, -42, 2, 60, -38)}
GRAMOS = {k: (c[3] - c[0]) * (c[4] - c[1]) * (c[5] - c[2]) / 1000 for k, c in CAJAS.items()}     # 1 g/cm³
STEPS = {k: f"parts/pata_{k}.step" for k in CAJAS}
MEDIDAS = {k: f"medidas/pata_{k}.measure.json" for k in CAJAS}
IMPRESIONES = {k: f"receipts/pata_{k}.prints.json" for k in CAJAS}
# lo que cambia el caso de la petición de la rodilla
PETICION = {"solids": list(STEPS.values()), "datasheets": [FICHA_SERVO], "measure_receipts": list(MEDIDAS.values())}
PAR_BLOQUEO_NM = 0.12
NOTA = "SYNTHETIC, for testing (test_parts/simula_pata_cadena.py): not a real servo and not a measurement"

FICHA = {
    "name": "simula_pata_cadena",
    "what_it_tests": "A chain of two joints: the worst posture of the hip is with the knee stretched, not at zero.",
    "upper_bounds": {"cadera_rodilla_mm": 40, "cargas_g": [20, 10, 20, 50], "stall_torque_nm": PAR_BLOQUEO_NM},
    "case": "pata-en-cadena",
}


def _dato(valor):
    return {"value": valor, "status": "measured", "note": NOTA}


def ficha_servo() -> dict:
    """Un servo de prueba de 10 g: cubo de 10 mm centrado en su eje (Z por el origen), par de bloqueo 0,12 N·m a 5 V."""
    return {"format": "talos-datasheet/1", "name": "servo de prueba", "manufacturer": "prueba", "type": "actuator",
            "sources": [{"id": "hoja", "title": "Synthetic value of the test part", "url": "https://example.com/hoja",
                         "read_on": "2026-11-30"}],
            "mass_g": _dato(10.0), "center_of_mass_mm": _dato([0, 0, 0]),
            "box_mm": {"x": _dato(10), "y": _dato(10), "z": _dato(10)},
            "shapes": [{"type": "box", "component_part": "body", "min": [-5, -5, -5], "max": [5, 5, 5], "status": "measured",
                        "note": NOTA}],
            "mounting_holes": [],
            "actuator": {"axis": {"point_mm": _dato([0, 0, 0]), "direction": [0, 0, 1]},
                         "voltage_v": {"min": _dato(4.0), "max": _dato(6.0), "recommended": _dato(5.0)},
                         "stall_torque": [{"voltage_v": 5.0, "torque_nm": _dato(PAR_BLOQUEO_NM)}]}}


def _servo(ident, pos):
    return {"id": ident, "datasheet": FICHA_SERVO,
            "placement": {"position_mm": list(pos), "rotation": {"axis": [0, 1, 0], "degrees": 90}}}


def _junta(ident, padre, hijo, actuador, punto):
    return {"id": ident, "type": "revolute", "parent": padre, "child": hijo, "actuator": actuador,
            "axis": {"point_mm": list(punto), "direction": [1, 0, 0]}, "limits_deg": [-90, 90]}


def conjunto() -> dict:
    return {"format": "talos-assembly/1", "name": "pata en cadena", "base": "pelvis", "gravity": [0, 0, -1],
            "parts": [{"id": k, "solid": STEPS[k], "placement": {"position_mm": [0, 0, c[2]]}}
                       for k, c in CAJAS.items()],
            "components": [_servo("s_cadera", (0, 0, 0)), _servo("s_rodilla", (0, 0, -40))],
            "joints": [_junta("cadera", "pelvis", "muslo", "s_cadera", (0, 0, 0)),
                       _junta("rodilla", "muslo", "tibia", "s_rodilla", (0, 0, -40))],
            "payloads": [{"id": "m_muslo", "mass_g": 20, "on": "muslo", "position_mm": [0, 0, -20]},
                       {"id": "m_tibia", "mass_g": 20, "on": "tibia", "position_mm": [0, 30, -40]},
                       {"id": "pie", "mass_g": 50, "on": "tibia", "position_mm": [0, 60, -40]}]}


def _ficheros() -> tuple:
    c = conjunto()
    out = {R.CONJUNTO: R.texto_json(c), FICHA_SERVO: R.texto_json(ficha_servo())}
    for p in c["parts"]:
        k = p["id"]
        step = S.texto_step(R.a_su_sistema(S.caja(*CAJAS[k]), p["placement"]))
        out[STEPS[k]] = step
        out[IMPRESIONES[k]] = S.recibo_sintetico(STEPS[k], step, GRAMOS[k])
        out[MEDIDAS[k]] = PS.recibo_de_medir(STEPS[k], step, out[IMPRESIONES[k]])
    return out, {}


def generar(carpeta: Path) -> list[Path]:
    return PS.generar(carpeta, _ficheros)


if __name__ == "__main__":
    sys.exit(_malla.principal("simula_pata_cadena", generar, FICHA))
