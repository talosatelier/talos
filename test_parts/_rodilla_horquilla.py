"""La rodilla «en horquilla» (encargo D1, caso A): la geometría del diseño que hizo un agente ajeno con TALOS el
1-12-2026, rehecha aquí con sus parámetros (no se copia su código ni sus ficheros). Con aire entre cada brazo y su
cara para que el montaje no saliera justo, los doce tornillos cierran ese hueco doblando la pieza
(`connection_with_gap`); y el brazo de la rueda loca de la tibia pasa por detrás del servo, donde salen los cables de sus
dos conectores (`zonas` cable_1 y cable_2 de la ficha del XL330).

Sistema del conjunto = el del servo (su ficha): origen en el eje de salida, +Z hacia el plato. Servo: cuerpo
x ∈ [−10, 10], y ∈ [−24,5; 9,5], z ∈ [−19,5; 3,5]; plato hasta z = 6,5; rueda loca desde z = −22,5.

- Muslo (base, en U): placa delantera y placa trasera de `placa_muslo` a `aire_muslo` de las caras delantera y
  trasera del cuerpo, de x = ±`muslo_semiancho`, desde el puente hasta y = `muslo_y_max` (lejos del barrido de la
  tibia), y un puente detrás del extremo del servo (a `hueco_puente` de y = −24,5, `puente_muslo` de grueso). Cuatro
  tornillos: frente_3 y frente_4 por delante, trasera_3 y trasera_4 por detrás.
- Tibia (horquilla): brazo sobre el plato y brazo sobre la rueda loca, de `brazo_tibia`, a `aire_tibia` de sus caras;
  x = ±`tibia_semiancho`, y desde `tibia_y_min` hasta el puente; las esquinas de −Y cortadas por |x| − y =
  `chaflan`; puente en y = `puente_tibia_y` (+ `puente_tibia`) y una viga hasta el tobillo. Ocho tornillos: plato_1…4
  y apoyo_1…4.

El sistema propio de cada sólido es el de impresión (+Z arriba, apoyado en z = 0): el muslo con el puente en la cama
(giro de −90° alrededor de X para colocarlo), la tibia de canto (giro de −90° alrededor de Y)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace

if __package__:
    from . import _rodilla as R
    from . import _solido as S
else:
    import _rodilla as R
    import _solido as S

FICHA = R.FICHA
PETICION = R.PETICION
CUERPO_Y0, CUERPO_Z = -24.5, (-19.5, 3.5)
PLATO_Z, APOYO_Z = 6.5, -22.5
CIRCULO = ((6, 0), (0, 6), (-6, 0), (0, -6))                     # output_n and idler_n of the datasheet
ATRAS = ((-8, -22.5), (8, -22.5))                                 # frente_3/4 y trasera_3/4


@dataclass(frozen=True)
class Horquilla:
    aire_muslo: float = 0.25        # cada placa del muslo a su cara del cuerpo
    aire_tibia: float = 0.25        # cada brazo de la tibia a la cara del plato o de la rueda loca
    placa_muslo: float = 3.5
    muslo_semiancho: float = 14.0
    muslo_y_max: float = -16.0
    hueco_puente: float = 0.3
    puente_muslo: float = 4.0
    brazo_tibia: float = 3.5
    tibia_semiancho: float = 12.0
    tibia_y_min: float = -12.0
    chaflan: float = 14.6           # se quita |x| − y > chaflan
    puente_tibia_y: float = 15.5
    puente_tibia: float = 4.0
    viga_z: tuple = (-14.0, -2.0)
    tobillo_y: float = 42.0
    tobillo_d: float = 3.0
    agujero_d: float = 2.4
    tornillo_muslo: str = "M2x12"
    tornillo_tibia: str = "M2x6"

    # caras
    @property
    def muslo_delante(self) -> tuple:
        z0 = CUERPO_Z[1] + self.aire_muslo
        return z0, z0 + self.placa_muslo

    @property
    def muslo_detras(self) -> tuple:
        z1 = CUERPO_Z[0] - self.aire_muslo
        return z1 - self.placa_muslo, z1

    @property
    def tibia_plato(self) -> tuple:
        z0 = PLATO_Z + self.aire_tibia
        return z0, z0 + self.brazo_tibia

    @property
    def tibia_apoyo(self) -> tuple:
        z1 = APOYO_Z - self.aire_tibia
        return z1 - self.brazo_tibia, z1

    @property
    def muslo_y_min(self) -> float:
        return CUERPO_Y0 - self.hueco_puente - self.puente_muslo


SERIE = Horquilla()                                     # el diseño del agente: 0,25 mm de aire
A_TOPE = replace(SERIE, aire_muslo=0.0, aire_tibia=0.0)  # caso B: los brazos y las placas contra sus caras


def muslo(h: Horquilla = SERIE):
    x, y0 = h.muslo_semiancho, h.muslo_y_min
    d0, d1 = h.muslo_delante
    t0, t1 = h.muslo_detras
    s = R._caja(-x, y0, d0, x, h.muslo_y_max, d1).union(R._caja(-x, y0, t0, x, h.muslo_y_max, t1))
    s = s.union(R._caja(-x, y0, t0, x, CUERPO_Y0 - h.hueco_puente, d1))
    for px, py in ATRAS:
        s = s.cut(R._cilindro_z(px, py, d0 - 1, d1 + 1, h.agujero_d)).cut(R._cilindro_z(px, py, t0 - 1, t1 + 1,
                                                                                        h.agujero_d))
    return s.val()


def tibia(h: Horquilla = SERIE):
    cq = R._cq()
    x = h.tibia_semiancho
    a0, a1 = h.tibia_plato
    b0, b1 = h.tibia_apoyo
    y1 = h.puente_tibia_y + h.puente_tibia
    s = R._caja(-x, h.tibia_y_min, a0, x, y1, a1).union(R._caja(-x, h.tibia_y_min, b0, x, y1, b1))
    s = s.union(R._caja(-x, h.puente_tibia_y, b0, x, y1, a1))
    s = s.union(R._caja(-x, y1 - 0.01, h.viga_z[0], x, h.tobillo_y + 5, h.viga_z[1]))
    c = h.chaflan
    for signo in (1, -1):                                 # el prisma de lo que cumple signo·x − y > c
        tri = (cq.Workplane("XY").polyline([(signo * c, 0), (signo * (c + 30), 0), (signo * (c + 30), -30 - c),
                                            (0, -30 - c), (0, -c)]).close()
               .extrude(a1 - b0 + 2).translate((0, 0, b0 - 1)))
        s = s.cut(tri)
    for px, py in CIRCULO:
        s = s.cut(R._cilindro_z(px, py, a0 - 1, a1 + 1, h.agujero_d)).cut(R._cilindro_z(px, py, b0 - 1, b1 + 1,
                                                                                        h.agujero_d))
    return s.cut(R._cilindro_z(0, h.tobillo_y, h.viga_z[0] - 1, h.viga_z[1] + 1, h.tobillo_d)).val()


def colocaciones(h: Horquilla = SERIE) -> dict:
    """Muslo: en la cama el puente (su y mínima va a z = 0 al girar +90° alrededor de X). Tibia: de canto (su x
    máxima va a z = 0 al girar +90° alrededor de Y). La colocación es la inversa: giro de −90° y el traslado."""
    return {"muslo": {"position_mm": [0.0, h.muslo_y_min, 0.0], "rotation": {"axis": [1, 0, 0], "degrees": -90}},
            "tibia": {"position_mm": [h.tibia_semiancho, 0.0, 0.0], "rotation": {"axis": [0, 1, 0], "degrees": -90}}}


def _union(ident, une, fijacion, designacion, posicion, eje) -> dict:
    return {"id": ident, "type": "screw", "joins": une, "mounting_hole": fijacion,
            "screw": {"designation": designacion, "head": "button_head", "threads_into": "plastic"},
            "position_mm": [float(v) for v in posicion], "axis": list(eje)}


def conjunto(h: Horquilla = SERIE) -> dict:
    d1, t0 = h.muslo_delante[1], h.muslo_detras[0]
    a1, b0 = h.tibia_plato[1], h.tibia_apoyo[0]
    uniones = [_union(f"muslo_{f}", ["muslo", "servo_rodilla"], fixing, h.tornillo_muslo, (x, y, z), eje)
               for f, fixing, (x, y), z, eje in (("frente_3", "front_3", ATRAS[0], d1, (0, 0, -1)),
                                                 ("frente_4", "front_4", ATRAS[1], d1, (0, 0, -1)),
                                                 ("trasera_3", "rear_3", ATRAS[0], t0, (0, 0, 1)),
                                                 ("trasera_4", "rear_4", ATRAS[1], t0, (0, 0, 1)))]
    uniones += [_union(f"plato_{i}", ["tibia", "servo_rodilla"], f"output_{i}", h.tornillo_tibia, (x, y, a1), (0, 0, -1))
                for i, (x, y) in enumerate(CIRCULO, start=1)]
    uniones += [_union(f"apoyo_{i}", ["tibia", "servo_rodilla"], f"idler_{i}", h.tornillo_tibia, (x, y, b0), (0, 0, 1))
                for i, (x, y) in enumerate(CIRCULO, start=1)]
    col = colocaciones(h)
    return {
        "format": "talos-assembly/1",
        "name": "rodilla_horquilla",
        "note": "The fork knee of brief D1 (test_parts/_rodilla_horquilla.py): a U-shaped thigh that wraps around the end "
                "of the servo, and a fork-shaped tibia over the output plate and the idler.",
        "base": "muslo",
        "gravity": [0, 1, 0],
        "parts": [{"id": "muslo", "solid": R.MUSLO, "placement": copy.deepcopy(col["muslo"])},
                   {"id": "tibia", "solid": R.TIBIA, "placement": copy.deepcopy(col["tibia"])}],
        "components": [{"id": "servo_rodilla", "datasheet": FICHA, "placement": {"position_mm": [0, 0, 0]}}],
        "connections": uniones,
        "joints": [{"id": "rodilla", "type": "revolute", "parent": "muslo", "child": "tibia",
                    "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-90, 90],
                    "actuator": "servo_rodilla", "origin": "The servo's output axis (datasheet); ±90° like the knee "
                                                          "of test_parts/_rodilla.py."}],
        "clearances": [{"name": "muslo_tibia", "between": ["muslo", "tibia"], "min_mm": 0.5, "origin": "house_rule",
                      "origin_detail": "FDM: 0.5 mm between parts that move next to each other, until calibrated with a "
                                        "test part"}],
        "assembly_steps": [
            {"step": "servo_al_muslo", "moves": ["servo_rodilla"], "direction": [0, -1, 0], "travel_mm": 30},
            {"step": "tornillos_delanteros_del_muslo", "moves": ["muslo_frente_3", "muslo_frente_4"],
             "direction": [0, 0, -1], "travel_mm": 15},
            {"step": "tornillos_traseros_del_muslo", "moves": ["muslo_trasera_3", "muslo_trasera_4"],
             "direction": [0, 0, 1], "travel_mm": 15},
            {"step": "tibia_al_servo", "moves": ["tibia"], "direction": [0, -1, 0], "travel_mm": 30},
            {"step": "tornillos_del_plato", "moves": [f"plato_{i}" for i in range(1, 5)], "direction": [0, 0, -1],
             "travel_mm": 15},
            {"step": "tornillos_de_la_rueda_loca", "moves": [f"apoyo_{i}" for i in range(1, 5)],
             "direction": [0, 0, 1], "travel_mm": 15}],
        "payloads": [{"id": "pie", "mass_g": 100, "on": "tibia", "position_mm": [0, h.tobillo_y, -8]}],
    }


def ficheros(h: Horquilla = SERIE, *, ficha: bytes | None = None) -> dict:
    """{ruta: bytes}: el conjunto, los dos STEP en su sistema propio y la ficha del XL330 (u otros bytes)."""
    col = colocaciones(h)
    return {R.CONJUNTO: R.texto_json(conjunto(h)),
            R.MUSLO: S.texto_step(R.a_su_sistema(muslo(h), col["muslo"])),
            R.TIBIA: S.texto_step(R.a_su_sistema(tibia(h), col["tibia"])),
            FICHA: ficha if ficha is not None else R.texto_ficha()}


def cotas(h: Horquilla = SERIE) -> dict:
    return {"aire_muslo_mm": h.aire_muslo, "aire_tibia_mm": h.aire_tibia, "brazo_tibia_mm": h.brazo_tibia,
            "brazo_rueda_loca_z_mm": list(h.tibia_apoyo), "limits_deg": [-90, 90]}


__all__ = ["Horquilla", "SERIE", "A_TOPE", "PETICION", "muslo", "tibia", "conjunto", "ficheros", "cotas"]
