"""La rodilla de la rebanada 2 (casos de contracts/cases/fits.json): muslo y tibia paramétricos en CadQuery, su
conjunto (`talos-assembly/1`) con la ficha del XL330-M288-T (`datasheets/xl330-m288-t.json`) y los ficheros de cada
probeta. Cada cota es un campo con nombre de `Rodilla`; las variantes rotas cambian uno (`dataclasses.replace`) o
cambian un dato del conjunto.

Sistema del conjunto = el del servo (su ficha): origen en el eje de salida, +Z hacia el plato; el muslo sube hacia −Y y
la gravedad va hacia +Y. El servo: cuerpo x ∈ [−10, 10], y ∈ [−24,5; 9,5], z ∈ [−19,5; 3,5]; plato Ø16 de z = 3,5 a
6,5; rueda loca Ø16 de z = −22,5 a −19,5.

- Muslo (en L): placa de `muslo_grosor` sobre la cara delantera del servo (z = 3,5 a 6,0), con el paso del plato
  (Ø17) y cuatro agujeros de Ø2,4 en las fijaciones front_1…4; ala sobre el lado de arriba del servo, a 0,5 mm de él
  (y = −27,5 a −25,0, z = −19,5 a 6,0). Se monta de frente, a lo largo de −Z. Se imprime con la placa en la cama.
- Tibia (horquilla): dos brazos de 3 mm (delantero z = 6,5 a 9,5, sobre el plato; trasero z = −25,5 a −22,5, sobre
  la rueda loca), cada uno un disco centrado en el eje unido a una barra de 12 mm de ancho que baja hasta y = 46; cuatro
  agujeros de Ø2,4 en el círculo de Ø12 y un paso central de Ø6 en cada disco; un puente x ∈ [−6, 6], y ∈ [30, 34]
  que une los brazos; el eje del tobillo, Ø3 a lo largo de Z en y = 42. Se monta desde abajo, a lo largo de −Y. Se
  imprime con el puente hacia la cama y los brazos de pie.

CAMBIO sobre el diseño del encargo (C3b, 30-11-2026; lo revisa Ale): las cabezas de los tornillos del muslo de
arriba (frente_1 y frente_2, en (±8; 7,5), cabeza supuesta Ø4 de z = 6,0 a 7,6) quedan dentro del plano del brazo
delantero (z ≥ 6,5). Con el disco de Ø18 la tibia las pisa montada, la barra choca con ellas en cuanto gira y la
tibia no puede entrar deslizando a lo largo de −Y con ellas puestas. Cambio mínimo: disco delantero de Ø17
(`disco_delantero_d`), un rebaje anular bajo el brazo delantero de r = 8,5 a 13,5 hasta z = 8,1 (`rebaje_*`: las
cabezas, de r = 8,97 a 12,97 y hasta z = 7,6, giran por dentro con 0,47 y 0,5 mm de aire), y los tornillos del muslo
después de la tibia en el montaje (`montaje()`). Los números de lo que fallaba, en test_parts/README.md.

El sistema propio de cada sólido es el de impresión (+Z arriba, apoyado en z = 0); la `colocacion` del conjunto lo
lleva a su sitio: muslo, giro de 180° alrededor de Y y luego (0, 0, 6); tibia, giro de 90° alrededor de X y luego
(0, 46, 0). Las piezas se dibujan aquí en el sistema del conjunto y se llevan al suyo con la colocación inversa."""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

RAIZ = Path(__file__).resolve().parents[1]
FICHA = "datasheets/xl330-m288-t.json"
CONJUNTO = "assembly.json"
MUSLO = "parts/muslo.step"
TIBIA = "parts/tibia.step"
# La petición base de la tabla de encaja (casos_encaja.rs y workers/pruebas/encaja/test_contrato.py)
PETICION = {"assembly": CONJUNTO, "solids": [MUSLO, TIBIA], "datasheets": [FICHA]}

FRENTE = (("frente_1", (8, 7.5)), ("frente_2", (-8, 7.5)), ("frente_3", (-8, -22.5)), ("frente_4", (8, -22.5)))
CIRCULO = (("1", (6, 0)), ("2", (0, 6)), ("3", (-6, 0)), ("4", (0, -6)))     # output_n and idler_n of the datasheet
COLOCACION_MUSLO = {"position_mm": [0, 0, 6.0], "rotation": {"axis": [0, 1, 0], "degrees": 180}}
COLOCACION_TIBIA = {"position_mm": [0, 46, 0], "rotation": {"axis": [1, 0, 0], "degrees": 90}}


@dataclass(frozen=True)
class Rodilla:
    # Muslo
    muslo_x: tuple = (-10.0, 10.0)
    muslo_y: tuple = (-27.5, 9.5)
    muslo_z0: float = 3.5                     # la cara delantera del servo
    muslo_grosor: float = 2.5
    paso_plato_d: float = 17.0                # 0,5 mm de holgura radial al plato de Ø16
    agujero_d: float = 2.4                    # de paso de un M2
    agujeros_muslo: tuple = tuple(p for _, p in FRENTE)
    ala_y: tuple = (-27.5, -25.0)             # 0,5 mm del lado de arriba del servo (y = −24,5)
    ala_z0: float = -19.5
    labio: float = 0.0                        # variante: labio bajo el servo, de este grosor (0 = sin labio)
    tope: tuple | None = None                 # variante: caja (x0, y0, z0, x1, y1, z1) añadida al muslo
    # Tibia
    brazo_grosor: float = 3.0
    brazo_delantero_z0: float = 6.5           # la cara del plato
    brazo_trasero_z1: float = -22.5           # la cara de la rueda loca
    disco_d: float = 18.0                     # el del brazo trasero
    disco_delantero_d: float = 17.0           # CAMBIO: 18 en el encargo
    rebaje_r: tuple | None = (8.5, 13.5)      # CAMBIO: rebaje anular bajo el brazo delantero (None = sin él)
    rebaje_z1: float = 8.1
    barra_ancho: float = 12.0
    barra_ancho_delantera: float | None = None   # variante: otra anchura solo para la barra delantera
    barra_hasta_y: float = 46.0
    agujeros_disco: tuple = tuple(p for _, p in CIRCULO)
    paso_central_d: float = 6.0
    puente_y: tuple = (30.0, 34.0)
    tobillo_y: float = 42.0                   # 42 mm de rodilla a tobillo (MicroDuck)
    tobillo_d: float = 3.0
    # Tornillos
    tornillo_muslo: str = "M2x10"             # atraviesa 2,5, entra 7,5: 3,5 de tramo libre + 4 de agarre
    tornillo_plato: str = "M2x6"              # atraviesa 3, entra 3, caben 3
    tornillo_apoyo: str = "M2x6"
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def muslo_z1(self) -> float:
        return self.muslo_z0 + self.muslo_grosor

    @property
    def brazo_delantero_z1(self) -> float:
        return self.brazo_delantero_z0 + self.brazo_grosor

    @property
    def brazo_trasero_z0(self) -> float:
        return self.brazo_trasero_z1 - self.brazo_grosor


SERIE = Rodilla()
DISENO_DEL_ENCARGO = replace(SERIE, disco_delantero_d=18.0, rebaje_r=None)


# ------------------------------------------------------------------------------------------------------------------
# Sólidos en el sistema del conjunto
# ------------------------------------------------------------------------------------------------------------------
def _cq():
    return S._cq()


def _caja(x0, y0, z0, x1, y1, z1):
    cq = _cq()
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def _cilindro_z(x, y, z0, z1, d):
    cq = _cq()
    return cq.Workplane("XY").circle(d / 2).extrude(z1 - z0).translate((x, y, z0))


def muslo(r: Rodilla = SERIE):
    x0, x1 = r.muslo_x
    s = _caja(x0, r.muslo_y[0], r.muslo_z0, x1, r.muslo_y[1], r.muslo_z1)
    s = s.union(_caja(x0, r.ala_y[0], r.ala_z0, x1, r.ala_y[1], r.muslo_z1))
    if r.labio > 0:                          # bajo el cuerpo del servo, 2 mm hacia dentro desde el ala
        s = s.union(_caja(x0, r.ala_y[0], r.ala_z0 - r.labio, x1, -22.5, r.ala_z0))
    if r.tope is not None:
        s = s.union(_caja(*r.tope))
    s = s.cut(_cilindro_z(0, 0, -100, 100, r.paso_plato_d))
    for x, y in r.agujeros_muslo:
        s = s.cut(_cilindro_z(x, y, -100, 100, r.agujero_d))
    return s.val()


def _brazo(r: Rodilla, z0: float, z1: float, disco_d: float, ancho: float):
    a = _cilindro_z(0, 0, z0, z1, disco_d).union(_caja(-ancho / 2, 0, z0, ancho / 2, r.barra_hasta_y, z1))
    return a


def tibia(r: Rodilla = SERIE):
    delantera = r.barra_ancho_delantera or r.barra_ancho
    s = _brazo(r, r.brazo_delantero_z0, r.brazo_delantero_z1, r.disco_delantero_d, delantera)
    if r.rebaje_r is not None:
        ri, re = r.rebaje_r
        anillo = _cilindro_z(0, 0, r.brazo_delantero_z0, r.rebaje_z1, 2 * re).cut(
            _cilindro_z(0, 0, r.brazo_delantero_z0 - 1, r.rebaje_z1 + 1, 2 * ri))
        s = s.cut(anillo)
    s = s.union(_brazo(r, r.brazo_trasero_z0, r.brazo_trasero_z1, r.disco_d, r.barra_ancho))
    s = s.union(_caja(-r.barra_ancho / 2, r.puente_y[0], r.brazo_trasero_z0, r.barra_ancho / 2, r.puente_y[1],
                      r.brazo_delantero_z1))
    for x, y in r.agujeros_disco:
        s = s.cut(_cilindro_z(x, y, -100, 100, r.agujero_d))
    s = s.cut(_cilindro_z(0, 0, -100, 100, r.paso_central_d))
    s = s.cut(_cilindro_z(0, r.tobillo_y, -100, 100, r.tobillo_d))
    return s.val()


def a_su_sistema(forma, colocacion: dict):
    """La forma dibujada en el conjunto, en su sistema propio: la inversa de `colocacion` (deshacer el traslado y
    después el giro, alrededor del origen)."""
    cq = _cq()
    f = forma.translate(cq.Vector(*(-v for v in colocacion["position_mm"])))
    g = colocacion.get("rotation")
    if g:
        f = f.rotate(cq.Vector(0, 0, 0), cq.Vector(*g["axis"]), -g["degrees"])
    return f


# ------------------------------------------------------------------------------------------------------------------
# El conjunto
# ------------------------------------------------------------------------------------------------------------------
def _union(ident, une, fijacion, designacion, posicion, eje) -> dict:
    return {"id": ident, "type": "screw", "joins": une, "mounting_hole": fijacion,
            "screw": {"designation": designacion, "head": "button_head", "threads_into": "plastic"},
            "position_mm": [float(v) for v in posicion], "axis": list(eje)}


def montaje() -> list:
    """El orden de montaje: muslo al servo, la tibia, y después todos los tornillos (CAMBIO: en el encargo, los del
    muslo iban antes que la tibia)."""
    return [
        {"step": "muslo_al_servo", "moves": ["muslo"], "direction": [0, 0, -1], "travel_mm": 30},
        {"step": "tibia_al_servo", "moves": ["tibia"], "direction": [0, -1, 0], "travel_mm": 25},
        {"step": "tornillos_del_muslo", "moves": [i for i, _ in FRENTE], "direction": [0, 0, -1],
         "travel_mm": 15},
        {"step": "tornillos_del_plato", "moves": [f"plato_{n}" for n, _ in CIRCULO], "direction": [0, 0, -1],
         "travel_mm": 15},
        {"step": "tornillos_de_la_rueda_loca", "moves": [f"apoyo_{n}" for n, _ in CIRCULO], "direction": [0, 0, 1],
         "travel_mm": 15},
    ]


def montaje_del_encargo() -> list:
    """El orden del encargo: muslo, sus tornillos, tibia, los suyos."""
    m = montaje()
    return [m[0], m[2], m[1], m[3], m[4]]


def conjunto(r: Rodilla = SERIE) -> dict:
    uniones = [_union(i, ["muslo", "servo_rodilla"], i.replace("frente", "front"), r.tornillo_muslo, (x, y, r.muslo_z1), (0, 0, -1))
               for i, (x, y) in FRENTE]
    uniones += [_union(f"plato_{n}", ["tibia", "servo_rodilla"], f"output_{n}", r.tornillo_plato,
                       (x, y, r.brazo_delantero_z1), (0, 0, -1)) for n, (x, y) in CIRCULO]
    uniones += [_union(f"apoyo_{n}", ["tibia", "servo_rodilla"], f"idler_{n}", r.tornillo_apoyo,
                       (x, y, r.brazo_trasero_z0), (0, 0, 1)) for n, (x, y) in CIRCULO]
    return {
        "format": "talos-assembly/1",
        "name": "rodilla",
        "note": "The knee of slice 2, generated by test_parts/_rodilla.py: the servo's frame (origin on the output axis, "
                "+Z towards the output plate), the thigh goes up towards -Y and gravity points to +Y.",
        "base": "servo_rodilla",
        "gravity": [0, 1, 0],
        "parts": [{"id": "muslo", "solid": MUSLO, "placement": copy.deepcopy(COLOCACION_MUSLO)},
                   {"id": "tibia", "solid": TIBIA, "placement": copy.deepcopy(COLOCACION_TIBIA)}],
        "components": [{"id": "servo_rodilla", "datasheet": FICHA, "placement": {"position_mm": [0, 0, 0]}}],
        "connections": uniones,
        "joints": [{"id": "rodilla", "type": "revolute", "parent": "muslo", "child": "tibia",
                    "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-90, 90],
                    "actuator": "servo_rodilla",
                    "origin": "Limits of the MicroDuck knee (`left_knee`, robot_walk.xml, Apache-2.0). The axis is "
                              "the servo's output axis (datasheet)."}],
        "clearances": [{"name": "muslo_tibia", "between": ["muslo", "tibia"], "min_mm": 0.5,
                      "origin": "house_rule",
                      "origin_detail": "FDM: 0.5 mm between parts that move next to each other, until calibrated with a "
                                        "test part"}],
        "assembly_steps": montaje(),
        "payloads": [{"id": "pie", "mass_g": 100, "on": "tibia",
                    "position_mm": [0, r.tobillo_y, (r.brazo_trasero_z0 + r.brazo_delantero_z1) / 2]}],
    }


def desde_la_tibia(c: dict) -> dict:
    """La misma rodilla descrita de pie (encargo D2, prueba de invariancia): base la tibia, padre la tibia, hijo el
    muslo y `actuator_body_on: child` (el cuerpo del servo sigue atornillado al muslo). El eje es el mismo y los
    límites cambian de signo ([a, b] → [−b, −a]): el ángulo del muslo respecto a la tibia es el de la tibia respecto al
    muslo cambiado de signo. El montaje, con la tibia fija: lo que estaba puesto antes de que entrara la tibia (la base
    de antes y lo de los pasos anteriores) entra de una vez en sentido contrario (el mismo movimiento relativo) y
    después siguen los pasos de detrás de la tibia."""
    c = copy.deepcopy(c)
    antes = [c["base"]]
    c["base"] = "tibia"
    j = c["joints"][0]
    a, b = j["limits_deg"]
    j.update(parent="tibia", child="muslo", actuator_body_on="child", limits_deg=[-b + 0.0, -a + 0.0])
    i = next(n for n, p in enumerate(c["assembly_steps"]) if "tibia" in p["moves"])
    tibia = c["assembly_steps"][i]
    for p in c["assembly_steps"][:i]:
        antes += p["moves"]
    c["assembly_steps"] = [{"step": "lo_de_antes_a_la_tibia", "moves": antes,
                     "direction": [-v + 0.0 for v in tibia["direction"]], "travel_mm": tibia["travel_mm"]}] + \
        c["assembly_steps"][i + 1:]
    return c


# ------------------------------------------------------------------------------------------------------------------
# Ficheros
# ------------------------------------------------------------------------------------------------------------------
def texto_ficha() -> bytes:
    return (RAIZ / "datasheets" / Path(FICHA).name).read_bytes()


def texto_json(objeto: dict) -> bytes:
    return (json.dumps(objeto, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def ficheros(r: Rodilla = SERIE, c: dict | None = None, *, sin: tuple = (), ficha: bytes | None = None,
             cambiar: dict | None = None) -> dict:
    """{ruta: bytes} de una rodilla: el conjunto (`c`, de serie el de `r`), los dos STEP en su sistema propio y la
    ficha. `sin`: rutas que no se dejan; `ficha`: otros bytes de ficha; `cambiar`: {ruta: función(bytes) → bytes}."""
    c = c if c is not None else conjunto(r)
    out = {CONJUNTO: texto_json(c),
           MUSLO: S.texto_step(a_su_sistema(muslo(r), COLOCACION_MUSLO)),
           TIBIA: S.texto_step(a_su_sistema(tibia(r), COLOCACION_TIBIA)),
           FICHA: ficha if ficha is not None else texto_ficha()}
    for ruta, f in (cambiar or {}).items():
        out[ruta] = f(out[ruta])
    return {k: v for k, v in out.items() if k not in sin}


def en_stl(out: dict, step: str, *, cambiar=None) -> dict:
    """Los ficheros `out` con el sólido `step` cambiado por su malla en STL (la que saca `medir` de él: 0,01 mm de
    cuerda y 0,1 rad) en la misma ruta con `.stl`, y el conjunto apuntando a ella (encargo F2b). `cambiar`:
    función(bytes) → bytes sobre el STL."""
    stl = step[:-len(".step")] + ".stl"
    c = json.loads(out[CONJUNTO])
    for p in c["parts"]:
        if p["solid"] == step:
            p["solid"] = stl
    malla = S.malla_de_medir(out[step])
    out = {k: v for k, v in out.items() if k != step}
    out[CONJUNTO] = texto_json(c)
    out[stl] = cambiar(malla) if cambiar else malla
    return out


def cotas(r: Rodilla = SERIE) -> dict:
    """Las cotas de la ficha de una probeta de la rodilla."""
    return {"muslo_grosor_mm": r.muslo_grosor, "holgura_muslo_tibia_mm": r.brazo_delantero_z0 - r.muslo_z1,
            "disco_delantero_d_mm": r.disco_delantero_d, "rodilla_tobillo_mm": r.tobillo_y,
            "limits_deg": [-90, 90]}


def generar(carpeta: Path, hacer) -> list[Path]:
    """Mira la carpeta, calcula los ficheros (`hacer()` → {ruta: bytes}) y los deja sin nada a medias."""
    carpeta = _malla.carpeta_de_salida(carpeta)
    return S.dejar(carpeta, hacer())


__all__ = ["Rodilla", "SERIE", "DISENO_DEL_ENCARGO", "PETICION", "muslo", "tibia", "conjunto", "desde_la_tibia",
           "ficheros", "en_stl", "cotas", "generar", "math", "replace"]
