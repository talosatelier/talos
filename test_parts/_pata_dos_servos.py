"""La pata con dos servos en el muslo (encargo D2, D-059 ampliado): cadera (la base) —junta `cadera_cabeceo`, servo
`servo_cadera` con el cuerpo en el HIJO (`actuator_body_on: child`)→ muslo (lleva los cuerpos de los dos servos, ejes
paralelos a 42 mm) —junta `rodilla`, servo `servo_rodilla` con el cuerpo en el padre→ tibia con una carga de 100 g a
42 mm de la rodilla. Es lo que pasa en el muslo de MicroDuck (D-069): el servo del cabeceo de la cadera saca su salida
hacia la cadera, que es el padre.

Geometría sencilla (cajas con agujeros, hecha con CadQuery), no bonita ni pensada para aguantar: lo que importa es que
se sepa a mano lo que tiene que dar. Sistema del conjunto: gravedad −Z, los dos ejes a lo largo de +Y, el de la cadera
por el origen y el de la rodilla por (42, 0, 0); con las juntas a cero la pata está estirada y horizontal hacia +X y
todo centro de masas cae en z = 0, así que el par de la cadera a cero vale g·Σ mᵢ·xᵢ de lo que cuelga y el de la
rodilla g·Σ mᵢ·(xᵢ − 42). Solo la carga: 0,1 kg × 9,80665 × 0,084 m = 0,08238 N·m en la cadera.

- Servo de prueba (`datasheets/servo_pata.json`, SINTÉTICO, todo «medido» con la nota que lo dice): en su sistema, eje
  de salida Z por el origen; cuerpo, caja x −5…15, y −5…5, z −10…0 (asimétrica en x para que se vea girar); salida,
  disco de Ø8 de z = 0 a 4; dos fijaciones en la salida (z = 4, x = ±3, rosca métrica M2 de 4 mm útiles) y dos en el
  cuerpo (z = −10, x = ±3). 10 g con el centro en (5, 0, −5). Par de bloqueo 0,5 N·m a 5 V. Se coloca girado −90°
  alrededor de X: su +Z va a +Y del conjunto (salida en y = 0…4, cuerpo en y = −10…0).
- Cadera: placa x −6…6, y 4…6,5, z −6…6, sobre el disco del servo de la cadera, con dos agujeros de Ø2,4.
- Muslo: placa x −6…48, y −12,5…−10, z −5…5, bajo los cuerpos de los dos servos, con cuatro agujeros.
- Tibia: placa x 36…88, y 4…6,5, z −5…5, sobre el disco del servo de la rodilla, con dos agujeros; la carga «pie»
  de 100 g en (84; 5,25; 0).
- Ocho M2x6 (0,3 g declarados), cada uno por una placa de 2,5 mm y 3,5 mm dentro del servo.

Las impresiones son SINTÉTICAS (`_aguanta.impresion_sintetica`: gramos = 0,6 mg/mm³ × volumen, ajustes del proyecto
neutro) y las medidas, `medir` de verdad con ellas; las cargas, `simula` de verdad en el proceso. Nada necesita Bambu
Studio."""

from __future__ import annotations

import copy

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
    from . import _simula as PS
    from . import _solido as S
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R
    import _simula as PS
    import _solido as S

FICHA_SERVO = "datasheets/servo_pata.json"
CONJUNTO = R.CONJUNTO
PIEZAS = ("cadera", "muslo", "tibia")
STEPS = {k: f"parts/pata2_{k}.step" for k in PIEZAS}
MEDIDAS = {k: f"medidas/pata2_{k}.measure.json" for k in PIEZAS}
IMPRESIONES = {k: f"receipts/pata2_{k}.prints.json" for k in PIEZAS}
CARGAS = PA.CARGAS
SIMULACION = PA.SIMULACION
PETICION_ENCAJA = {"assembly": CONJUNTO, "solids": list(STEPS.values()), "datasheets": [FICHA_SERVO]}
PETICION_SIMULA = {**PETICION_ENCAJA, "measure_receipts": list(MEDIDAS.values())}
PETICION_AGUANTA = {**PETICION_SIMULA, "print_receipts": list(IMPRESIONES.values()), "loads": CARGAS,
                    "simulate_receipt": SIMULACION}

RODILLA_X = 42.0                   # mm entre los dos ejes (muslo de MicroDuck)
CARGA_X = 84.0                     # la carga, a 42 mm de la rodilla
CARGA_G = 100.0
PAR_BLOQUEO_NM = 0.5
TORNILLO_G = 0.3
AGUJERO_D = 2.4
CAJAS = {"cadera": (-6, 4, -6, 6, 6.5, 6), "muslo": (-6, -12.5, -5, 48, -10, 5),
         "tibia": (36, 4, -5, 88, 6.5, 5)}
AGUJEROS = {"cadera": (-3, 3), "muslo": (-3, 3, RODILLA_X - 3, RODILLA_X + 3), "tibia": (RODILLA_X - 3, RODILLA_X + 3)}
GIRO_SERVO = {"axis": [1, 0, 0], "degrees": -90}     # +Z del servo → +Y del conjunto
NOTA = "SYNTHETIC, for testing (test_parts/_pata_dos_servos.py): not a real servo and not a measurement"


def _dato(valor):
    return {"value": valor, "status": "measured", "note": NOTA}


def _fijacion(ident: str, parte: str, pos, eje) -> dict:
    return {"id": ident, "on": parte, "position_mm": _dato(list(pos)), "axis": list(eje),
            "thread": {"type": "metric", "designation": _dato("M2"), "usable_depth_mm": _dato(4.0),
                      "free_length_mm": _dato(0.0)}}


def ficha_servo() -> dict:
    return {"format": "talos-datasheet/1", "name": "servo de la pata (prueba)", "manufacturer": "prueba",
            "type": "actuator", "note": NOTA,
            "sources": [{"id": "hoja", "title": "Synthetic value of the test part", "url": "https://example.com/hoja",
                         "read_on": "2026-12-01"}],
            "mass_g": _dato(10.0), "center_of_mass_mm": _dato([5, 0, -5]),
            "box_mm": {"x": _dato(20), "y": _dato(10), "z": _dato(14)},
            "shapes": [{"type": "box", "component_part": "body", "min": [-5, -5, -10], "max": [15, 5, 0],
                        "status": "measured", "note": NOTA},
                       {"type": "cylinder", "component_part": "output", "center": [0, 0, 0], "axis": [0, 0, 1], "radius": 4,
                        "length": 4, "status": "measured", "note": NOTA}],
            "mounting_holes": [_fijacion("plato_1", "output", (3, 0, 4), (0, 0, -1)),
                           _fijacion("plato_2", "output", (-3, 0, 4), (0, 0, -1)),
                           _fijacion("base_1", "body", (3, 0, -10), (0, 0, 1)),
                           _fijacion("base_2", "body", (-3, 0, -10), (0, 0, 1))],
            "actuator": {"axis": {"point_mm": _dato([0, 0, 0]), "direction": [0, 0, 1]},
                         "voltage_v": {"min": _dato(4.0), "max": _dato(6.0), "recommended": _dato(5.0)},
                         "stall_torque": [{"voltage_v": 5.0, "torque_nm": _dato(PAR_BLOQUEO_NM)}]}}


# ------------------------------------------------------------------------------------------------------------------
# Sólidos (en el sistema del conjunto; cada STEP va en el suyo: z0 de su caja a 0)
# ------------------------------------------------------------------------------------------------------------------
def colocacion(pieza: str) -> dict:
    return {"position_mm": [0, 0, CAJAS[pieza][2]]}


def solido(pieza: str):
    cq = S._cq()
    x0, y0, z0, x1, y1, z1 = CAJAS[pieza]
    s = S.caja(x0, y0, z0, x1, y1, z1)
    for x in AGUJEROS[pieza]:
        s = s.cut(cq.Solid.makeCylinder(AGUJERO_D / 2, y1 - y0 + 2, cq.Vector(x, y0 - 1, 0), cq.Vector(0, 1, 0)))
    return s


# ------------------------------------------------------------------------------------------------------------------
# El conjunto
# ------------------------------------------------------------------------------------------------------------------
def _union(ident, une, fijacion, x, y, sentido) -> dict:
    return {"id": ident, "type": "screw", "joins": une, "mounting_hole": fijacion,
            "screw": {"designation": "M2x6", "head": "button_head", "threads_into": "metal", "mass_g": TORNILLO_G},
            "position_mm": [float(x), float(y), 0.0], "axis": [0, sentido, 0]}


def conjunto(cadera_cuerpo_en: str = "child") -> dict:
    """`cadera_cuerpo_en`: el `actuator_body_on` de la cadera (con «padre» el conjunto no vale: su cuerpo está
    atornillado al muslo, que es el hijo)."""
    r = RODILLA_X
    uniones = [_union("cadera_a_1", ["cadera", "servo_cadera"], "plato_1", 3, 6.5, -1),
               _union("cadera_a_2", ["cadera", "servo_cadera"], "plato_2", -3, 6.5, -1),
               _union("muslo_a_1", ["muslo", "servo_cadera"], "base_1", 3, -12.5, 1),
               _union("muslo_a_2", ["muslo", "servo_cadera"], "base_2", -3, -12.5, 1),
               _union("muslo_b_1", ["muslo", "servo_rodilla"], "base_1", r + 3, -12.5, 1),
               _union("muslo_b_2", ["muslo", "servo_rodilla"], "base_2", r - 3, -12.5, 1),
               _union("tibia_b_1", ["tibia", "servo_rodilla"], "plato_1", r + 3, 6.5, -1),
               _union("tibia_b_2", ["tibia", "servo_rodilla"], "plato_2", r - 3, 6.5, -1)]
    cadera = {"id": "cadera_cabeceo", "type": "revolute", "parent": "cadera", "child": "muslo",
              "axis": {"point_mm": [0, 0, 0], "direction": [0, 1, 0]}, "limits_deg": [-90, 90],
              "actuator": "servo_cadera", "actuator_body_on": cadera_cuerpo_en,
              "origin": "TALOS test part (brief D2): the output of the hip servo goes to the hip, as in the "
                        "MicroDuck thigh; test limits."}
    rodilla = {"id": "rodilla", "type": "revolute", "parent": "muslo", "child": "tibia",
               "axis": {"point_mm": [r, 0, 0], "direction": [0, 1, 0]}, "limits_deg": [-90, 90],
               "actuator": "servo_rodilla", "origin": "TALOS test part (brief D2): test limits."}

    def paso(ident, mueve, sentido, recorrido):
        return {"step": ident, "moves": mueve, "direction": [0, sentido, 0], "travel_mm": recorrido}
    return {
        "format": "talos-assembly/1",
        "name": "pata_dos_servos",
        "note": "Generated by test_parts/_pata_dos_servos.py: gravity -Z, axes along +Y, leg stretched towards +X.",
        "base": "cadera",
        "gravity": [0, 0, -1],
        "parts": [{"id": k, "solid": STEPS[k], "placement": colocacion(k)} for k in PIEZAS],
        "components": [{"id": "servo_cadera", "datasheet": FICHA_SERVO,
                         "placement": {"position_mm": [0, 0, 0], "rotation": copy.deepcopy(GIRO_SERVO)}},
                        {"id": "servo_rodilla", "datasheet": FICHA_SERVO,
                         "placement": {"position_mm": [r, 0, 0], "rotation": copy.deepcopy(GIRO_SERVO)}}],
        "connections": uniones,
        "joints": [cadera, rodilla],
        "assembly_steps": [paso("servo_a_la_cadera", ["servo_cadera"], 1, 20),
                    paso("tornillos_de_la_cadera", ["cadera_a_1", "cadera_a_2"], -1, 15),
                    paso("muslo_al_servo", ["muslo"], 1, 20),
                    paso("tornillos_del_muslo_a", ["muslo_a_1", "muslo_a_2"], 1, 15),
                    paso("servo_de_la_rodilla", ["servo_rodilla"], -1, 20),
                    paso("tornillos_del_muslo_b", ["muslo_b_1", "muslo_b_2"], 1, 15),
                    paso("tibia_al_servo", ["tibia"], -1, 20),
                    paso("tornillos_de_la_tibia", ["tibia_b_1", "tibia_b_2"], -1, 15)],
        "payloads": [{"id": "pie", "mass_g": CARGA_G, "on": "tibia", "position_mm": [CARGA_X, 5.25, 0]}],
    }


# ------------------------------------------------------------------------------------------------------------------
# Ficheros
# ------------------------------------------------------------------------------------------------------------------
def ficheros(orden: str, c: dict | None = None) -> dict:
    """{ruta: bytes} de lo que nombra la petición de `orden` (encaja, simula o aguanta)."""
    c = c if c is not None else conjunto()
    out = {CONJUNTO: R.texto_json(c), FICHA_SERVO: R.texto_json(ficha_servo())}
    for k in PIEZAS:
        out[STEPS[k]] = S.texto_step(R.a_su_sistema(solido(k), colocacion(k)))
    if orden == "fits":
        return out
    imp = {k: PA.impresion_sintetica(STEPS[k], out[STEPS[k]]) for k in PIEZAS}
    for k in PIEZAS:
        out[MEDIDAS[k]] = PS.recibo_de_medir(STEPS[k], out[STEPS[k]], imp[k])
        out[IMPRESIONES[k]] = imp[k]
    if orden == "holds":
        out.update(PA.simulacion(out, PETICION_SIMULA))
    return out


def generar(carpeta, orden: str) -> list:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, ficheros(orden))


__all__ = ["FICHA_SERVO", "STEPS", "MEDIDAS", "IMPRESIONES", "PETICION_ENCAJA", "PETICION_SIMULA",
           "PETICION_AGUANTA", "ficha_servo", "conjunto", "solido", "colocacion", "ficheros", "generar"]
