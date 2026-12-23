"""La pata con dos servos en el muslo (encargo D2, D-059 ampliado): cadera (la base) —junta `cadera_cabeceo`, servo
`servo_cadera` con el cuerpo en el HIJO (`actuador_cuerpo_en: hijo`)→ muslo (lleva los cuerpos de los dos servos, ejes
paralelos a 42 mm) —junta `rodilla`, servo `servo_rodilla` con el cuerpo en el padre→ tibia con una carga de 100 g a
42 mm de la rodilla. Es lo que pasa en el muslo de MicroDuck (D-069): el servo del cabeceo de la cadera saca su salida
hacia la cadera, que es el padre.

Geometría sencilla (cajas con agujeros, hecha con CadQuery), no bonita ni pensada para aguantar: lo que importa es que
se sepa a mano lo que tiene que dar. Sistema del conjunto: gravedad −Z, los dos ejes a lo largo de +Y, el de la cadera
por el origen y el de la rodilla por (42, 0, 0); con las juntas a cero la pata está estirada y horizontal hacia +X y
todo centro de masas cae en z = 0, así que el par de la cadera a cero vale g·Σ mᵢ·xᵢ de lo que cuelga y el de la
rodilla g·Σ mᵢ·(xᵢ − 42). Solo la carga: 0,1 kg × 9,80665 × 0,084 m = 0,08238 N·m en la cadera.

- Servo de prueba (`fichas/servo_pata.json`, SINTÉTICO, todo «medido» con la nota que lo dice): en su sistema, eje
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

FICHA_SERVO = "fichas/servo_pata.json"
CONJUNTO = R.CONJUNTO
PIEZAS = ("cadera", "muslo", "tibia")
STEPS = {k: f"piezas/pata2_{k}.step" for k in PIEZAS}
MEDIDAS = {k: f"medidas/pata2_{k}.medir.json" for k in PIEZAS}
IMPRESIONES = {k: f"recibos/pata2_{k}.se_imprime.json" for k in PIEZAS}
CARGAS = PA.CARGAS
SIMULACION = PA.SIMULACION
PETICION_ENCAJA = {"conjunto": CONJUNTO, "solidos": list(STEPS.values()), "fichas": [FICHA_SERVO]}
PETICION_SIMULA = {**PETICION_ENCAJA, "medidas": list(MEDIDAS.values())}
PETICION_AGUANTA = {**PETICION_SIMULA, "impresiones": list(IMPRESIONES.values()), "cargas": CARGAS,
                    "simulacion": SIMULACION}

RODILLA_X = 42.0                   # mm entre los dos ejes (muslo de MicroDuck)
CARGA_X = 84.0                     # la carga, a 42 mm de la rodilla
CARGA_G = 100.0
PAR_BLOQUEO_NM = 0.5
TORNILLO_G = 0.3
AGUJERO_D = 2.4
CAJAS = {"cadera": (-6, 4, -6, 6, 6.5, 6), "muslo": (-6, -12.5, -5, 48, -10, 5),
         "tibia": (36, 4, -5, 88, 6.5, 5)}
AGUJEROS = {"cadera": (-3, 3), "muslo": (-3, 3, RODILLA_X - 3, RODILLA_X + 3), "tibia": (RODILLA_X - 3, RODILLA_X + 3)}
GIRO_SERVO = {"eje": [1, 0, 0], "grados": -90}     # +Z del servo → +Y del conjunto
NOTA = "SINTÉTICO de prueba (test_parts/_pata_dos_servos.py): no es un servo de verdad ni una medida"


def _dato(valor):
    return {"valor": valor, "estado": "medido", "nota": NOTA}


def _fijacion(ident: str, parte: str, pos, eje) -> dict:
    return {"id": ident, "en": parte, "posicion_mm": _dato(list(pos)), "eje": list(eje),
            "rosca": {"tipo": "metrica", "designacion": _dato("M2"), "profundidad_util_mm": _dato(4.0),
                      "tramo_libre_mm": _dato(0.0)}}


def ficha_servo() -> dict:
    return {"formato": "talos-ficha/1", "nombre": "servo de la pata (prueba)", "fabricante": "prueba",
            "tipo": "actuador", "nota": NOTA,
            "fuentes": [{"id": "hoja", "titulo": "Dato sintético de la probeta", "url": "https://example.com/hoja",
                         "leida": "2026-12-01"}],
            "masa_g": _dato(10.0), "centro_de_masas_mm": _dato([5, 0, -5]),
            "caja_mm": {"x": _dato(20), "y": _dato(10), "z": _dato(14)},
            "formas": [{"tipo": "caja", "parte": "cuerpo", "min": [-5, -5, -10], "max": [15, 5, 0],
                        "estado": "medido", "nota": NOTA},
                       {"tipo": "cilindro", "parte": "salida", "centro": [0, 0, 0], "eje": [0, 0, 1], "radio": 4,
                        "largo": 4, "estado": "medido", "nota": NOTA}],
            "fijaciones": [_fijacion("plato_1", "salida", (3, 0, 4), (0, 0, -1)),
                           _fijacion("plato_2", "salida", (-3, 0, 4), (0, 0, -1)),
                           _fijacion("base_1", "cuerpo", (3, 0, -10), (0, 0, 1)),
                           _fijacion("base_2", "cuerpo", (-3, 0, -10), (0, 0, 1))],
            "actuador": {"eje": {"punto_mm": _dato([0, 0, 0]), "direccion": [0, 0, 1]},
                         "tension_v": {"min": _dato(4.0), "max": _dato(6.0), "recomendada": _dato(5.0)},
                         "par_bloqueo": [{"tension_v": 5.0, "par_nm": _dato(PAR_BLOQUEO_NM)}]}}


# ------------------------------------------------------------------------------------------------------------------
# Sólidos (en el sistema del conjunto; cada STEP va en el suyo: z0 de su caja a 0)
# ------------------------------------------------------------------------------------------------------------------
def colocacion(pieza: str) -> dict:
    return {"posicion_mm": [0, 0, CAJAS[pieza][2]]}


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
    return {"id": ident, "tipo": "tornillo", "une": une, "fijacion": fijacion,
            "tornillo": {"designacion": "M2x6", "cabeza": "alomada", "rosca_en": "metal", "masa_g": TORNILLO_G},
            "posicion_mm": [float(x), float(y), 0.0], "eje": [0, sentido, 0]}


def conjunto(cadera_cuerpo_en: str = "hijo") -> dict:
    """`cadera_cuerpo_en`: el `actuador_cuerpo_en` de la cadera (con «padre» el conjunto no vale: su cuerpo está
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
    cadera = {"id": "cadera_cabeceo", "tipo": "giro", "padre": "cadera", "hijo": "muslo",
              "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 1, 0]}, "limites_grados": [-90, 90],
              "actuador": "servo_cadera", "actuador_cuerpo_en": cadera_cuerpo_en,
              "origen": "Probeta de TALOS (encargo D2): la salida del servo de la cadera va a la cadera, como en el "
                        "muslo de MicroDuck; límites de prueba."}
    rodilla = {"id": "rodilla", "tipo": "giro", "padre": "muslo", "hijo": "tibia",
               "eje": {"punto_mm": [r, 0, 0], "direccion": [0, 1, 0]}, "limites_grados": [-90, 90],
               "actuador": "servo_rodilla", "origen": "Probeta de TALOS (encargo D2): límites de prueba."}

    def paso(ident, mueve, sentido, recorrido):
        return {"paso": ident, "mueve": mueve, "direccion": [0, sentido, 0], "recorrido_mm": recorrido}
    return {
        "formato": "talos-conjunto/1",
        "nombre": "pata_dos_servos",
        "nota": "Generada por test_parts/_pata_dos_servos.py: gravedad -Z, ejes a lo largo de +Y, pata estirada hacia +X.",
        "base": "cadera",
        "gravedad": [0, 0, -1],
        "piezas": [{"id": k, "solido": STEPS[k], "colocacion": colocacion(k)} for k in PIEZAS],
        "componentes": [{"id": "servo_cadera", "ficha": FICHA_SERVO,
                         "colocacion": {"posicion_mm": [0, 0, 0], "giro": copy.deepcopy(GIRO_SERVO)}},
                        {"id": "servo_rodilla", "ficha": FICHA_SERVO,
                         "colocacion": {"posicion_mm": [r, 0, 0], "giro": copy.deepcopy(GIRO_SERVO)}}],
        "uniones": uniones,
        "juntas": [cadera, rodilla],
        "montaje": [paso("servo_a_la_cadera", ["servo_cadera"], 1, 20),
                    paso("tornillos_de_la_cadera", ["cadera_a_1", "cadera_a_2"], -1, 15),
                    paso("muslo_al_servo", ["muslo"], 1, 20),
                    paso("tornillos_del_muslo_a", ["muslo_a_1", "muslo_a_2"], 1, 15),
                    paso("servo_de_la_rodilla", ["servo_rodilla"], -1, 20),
                    paso("tornillos_del_muslo_b", ["muslo_b_1", "muslo_b_2"], 1, 15),
                    paso("tibia_al_servo", ["tibia"], -1, 20),
                    paso("tornillos_de_la_tibia", ["tibia_b_1", "tibia_b_2"], -1, 15)],
        "cargas": [{"id": "pie", "masa_g": CARGA_G, "en": "tibia", "posicion_mm": [CARGA_X, 5.25, 0]}],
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
    if orden == "encaja":
        return out
    imp = {k: PA.impresion_sintetica(STEPS[k], out[STEPS[k]]) for k in PIEZAS}
    for k in PIEZAS:
        out[MEDIDAS[k]] = PS.recibo_de_medir(STEPS[k], out[STEPS[k]], imp[k])
        out[IMPRESIONES[k]] = imp[k]
    if orden == "aguanta":
        out.update(PA.simulacion(out, PETICION_SIMULA))
    return out


def generar(carpeta, orden: str) -> list:
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, ficheros(orden))


__all__ = ["FICHA_SERVO", "STEPS", "MEDIDAS", "IMPRESIONES", "PETICION_ENCAJA", "PETICION_SIMULA",
           "PETICION_AGUANTA", "ficha_servo", "conjunto", "solido", "colocacion", "ficheros", "generar"]
