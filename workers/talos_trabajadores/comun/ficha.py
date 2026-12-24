"""La ficha de un componente comprado (`talos-datasheet/1`, contracts/datasheet.schema.json) y su sólido: leerla, construir con
OCCT un sólido por parte (`body`, `output`, `idler`: la unión de sus formas, en el sistema del componente) y colocar
un sólido con una `colocacion` del conjunto. Lo usarán encaja, simula y aguanta.

El paquete no lee el repo, así que el esquema no llega aquí: `leer_ficha` comprueba a mano que no haya campos que el contrato no
conoce y la forma de lo que usa este módulo (formato y formas), y para con `invalid_datasheet` (el código de las tres órdenes) y un
motivo llano. El resto de la ficha lo valida el esquema en las pruebas de contracts/. OCCT se importa solo al construir o colocar: leer una ficha no
paga su arranque."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from .codigos import Parada

FORMATO = "talos-datasheet/1"
PARTES = ("body", "output", "idler")
# The fields of each object of a datasheet, by where it is; any other object in it is a value with where it comes from. The same as the
# schema (workers/pruebas/ficha/test_ficha.py compares them).
VALUE = {"value", "status", "source", "note"}
FIELDS = {
    "": {"format", "name", "manufacturer", "type", "note", "sources", "mass_g", "center_of_mass_mm", "box_mm", "shapes", "temperature_c",
         "housing_material", "mounting_holes", "zones", "actuator"},
    "sources[]": {"id", "title", "url", "read_on", "sha256", "note"},
    "box_mm": {"x", "y", "z"},
    "temperature_c": {"min", "max"},
    "shapes[]": {"type", "component_part", "min", "max", "center", "axis", "radius", "length", "status", "source", "note"},
    "mounting_holes[]": {"id", "on", "position_mm", "axis", "thread", "tightening_torque_nm"},
    "mounting_holes[].thread": {"type", "designation", "usable_depth_mm", "hole_diameter_mm", "free_length_mm"},
    "zones[]": {"id", "type", "component_part", "shape", "purpose", "status", "source", "note"},
    "zones[].shape": {"type", "min", "max", "center", "axis", "radius", "length"},
    "actuator": {"axis", "range_deg", "voltage_v", "stall_torque", "no_load_speed", "gear_ratio", "radial_load_n", "axial_load_n", "dynamics"},
    "actuator.axis": {"point_mm", "direction"},
    "actuator.voltage_v": {"min", "max", "recommended"},
    "actuator.stall_torque[]": {"voltage_v", "torque_nm", "current_a"},
    "actuator.no_load_speed[]": {"voltage_v", "rpm"},
    "actuator.dynamics": {"rotor_inertia_kgm2", "dry_friction_nm", "viscous_friction_nms_rad", "kt_nm_a", "resistance_ohm",
                          "error_at_max_torque_deg"},
}


def _mal(ruta: str, motivo: str) -> Parada:
    return Parada("invalid_datasheet", path=ruta, reason=motivo)


def _unknown(datasheet: dict) -> str | None:
    """Why there is a field too many, or None. Read past, a name from before (`zonas`, `tramo_libre_mm`) would leave a check without what it
    has to look at, and it would pass. Without recursion: it is read before knowing what shape it has."""
    left = [(datasheet, "", "")]
    while left:
        x, at, where = left.pop()
        if isinstance(x, dict):
            if more := sorted(set(x) - FIELDS.get(at, VALUE)):
                return (f"{where or 'it'} has {', '.join(f'{m:.40}' for m in more[:6])}, which the schema does not allow; your own notes go in "
                        "the `note` of the datasheet")
            left += reversed([(v, f"{at}.{k}" if at else k, f"{where}.{k}" if where else k) for k, v in x.items()])
        elif isinstance(x, list):
            left += reversed([(v, f"{at}[]", f"{where}[{i}]" if len(where) < 200 else where) for i, v in enumerate(x)])
    return None


def _numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= sys.float_info.max   # math.isfinite fails with a huge int


def _vec3(forma: dict, clave: str, donde: str) -> str | None:
    v = forma.get(clave)
    if not (isinstance(v, list) and len(v) == 3 and all(_numero(x) for x in v)):
        return f"{donde}.{clave} is not three numbers"
    return None


def _motivo_de_forma(forma, donde: str) -> str | None:
    """Por qué la forma no vale para construirla, o None."""
    if not isinstance(forma, dict):
        return f"{donde} is not an object"
    if forma.get("component_part") not in PARTES:
        return f"{donde}.component_part “{forma.get('component_part')!s:.40}” is not one of {', '.join(PARTES)}"
    tipo = forma.get("type")
    if tipo == "box":
        motivo = _vec3(forma, "min", donde) or _vec3(forma, "max", donde)
        if motivo:
            return motivo
        if not all(a < b for a, b in zip(forma["min"], forma["max"])):
            return f"{donde}: the box does not have min < max on all three axes"
        return None
    if tipo == "cylinder":
        motivo = _vec3(forma, "center", donde) or _vec3(forma, "axis", donde)
        if motivo:
            return motivo
        if not any(forma["axis"]):
            return f"{donde}.axis is the zero vector"
        for clave in ("radius", "length"):
            if not (_numero(forma.get(clave)) and forma[clave] > 0):
                return f"{donde}.{clave} is not a number greater than 0"
        return None
    return f"{donde}.type “{tipo!s:.40}” is neither box nor cylinder"


def leer_ficha(camino, ruta: str | None = None) -> dict:
    """La ficha de `camino`, o Parada("invalid_datasheet", ruta, motivo) si no se lee o no tiene la forma que usa este
    módulo. `ruta`: cómo se nombra en el mensaje (la de la petición); sin ella, solo el nombre del fichero, para no
    llevar al recibo una ruta del equipo."""
    camino = Path(camino)
    ruta = ruta or camino.name
    try:
        datos = camino.read_bytes()
    except FileNotFoundError:
        raise _mal(ruta, "the file does not exist") from None
    except OSError as e:
        raise _mal(ruta, f"it cannot be read ({type(e).__name__})") from None
    try:
        ficha = json.loads(datos.decode("utf-8"))
    except UnicodeDecodeError:
        raise _mal(ruta, "it is not UTF-8 text") from None
    except json.JSONDecodeError as e:
        raise _mal(ruta, f"it is not JSON (line {e.lineno}, column {e.colno}: {e.msg})") from None
    except RecursionError:
        raise _mal(ruta, "it has too many levels, one inside another") from None
    if not isinstance(ficha, dict) or ficha.get("format") != FORMATO:
        formato = ficha.get("format") if isinstance(ficha, dict) else None
        raise _mal(ruta, f"it is not a {FORMATO} (format “{formato!s:.40}”)")
    if motivo := _unknown(ficha):
        raise _mal(ruta, motivo)
    formas = ficha.get("shapes")
    if not isinstance(formas, list) or not formas:
        raise _mal(ruta, "it has no shapes (a list with at least one is needed)")
    for i, forma in enumerate(formas):
        motivo = _motivo_de_forma(forma, f"shapes[{i}]")
        if motivo:
            raise _mal(ruta, motivo)
    return ficha


def _solido_de_forma(forma: dict):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    if forma["type"] == "box":
        return BRepPrimAPI_MakeBox(gp_Pnt(*map(float, forma["min"])), gp_Pnt(*map(float, forma["max"]))).Shape()
    ejes = gp_Ax2(gp_Pnt(*map(float, forma["center"])), gp_Dir(*map(float, forma["axis"])))
    return BRepPrimAPI_MakeCylinder(ejes, float(forma["radius"]), float(forma["length"])).Shape()


def _unir(formas: list):
    """La unión de los sólidos; si queda un solo sólido, ese sólido (no un compuesto que lo lleva)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    union = formas[0]
    for otra in formas[1:]:
        fusion = BRepAlgoAPI_Fuse(union, otra)
        if not fusion.IsDone():
            raise RuntimeError("OCCT did not join the shapes of one part of the datasheet")
        union = fusion.Shape()
    solidos, e = [], TopExp_Explorer(union, TopAbs_SOLID)
    while e.More():
        solidos.append(e.Current())
        e.Next()
    return TopoDS.Solid_s(solidos[0]) if len(solidos) == 1 else union


def solidos_de_ficha(ficha: dict) -> dict:
    """{parte: sólido de OCCT} de las partes que nombran las formas de la ficha (la que devuelve `leer_ficha`), en el
    sistema del componente. Cada parte es la unión de sus formas."""
    partes = {}
    for parte in PARTES:
        formas = [_solido_de_forma(f) for f in ficha["shapes"] if f["component_part"] == parte]
        if formas:
            partes[parte] = _unir(formas)
    return partes


def transformacion(colocacion: dict):
    """La gp_Trsf de `colocacion` (assembly.schema.json): primero el giro (`axis`, `degrees`, mano derecha) alrededor del
    origen del cuerpo, después el traslado `position_mm`. ValueError si el eje del giro es nulo. La misma para un
    sólido (`colocar`) y para una pieza en malla (encaja/malla.py)."""
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    traslado = gp_Trsf()
    traslado.SetTranslation(gp_Vec(*map(float, colocacion["position_mm"])))
    giro = colocacion.get("rotation")
    if giro:
        if not any(giro["axis"]):
            raise ValueError("the rotation axis of the placement is the zero vector")
        rotacion = gp_Trsf()
        rotacion.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*map(float, giro["axis"]))), math.radians(giro["degrees"]))
        traslado = traslado.Multiplied(rotacion)          # traslado ∘ giro: el giro se aplica primero
    return traslado


def colocar(forma, colocacion: dict):
    """Una copia de `forma` colocada como dice `colocacion` (`transformacion`). ValueError si el eje del giro es
    nulo."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    return BRepBuilderAPI_Transform(forma, transformacion(colocacion), True).Shape()
