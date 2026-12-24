"""Leer y validar el conjunto (`talos-assembly/1`, contracts/assembly.schema.json) sin OCCT.

El paquete no lleva jsonschema ni lee el repo: la forma se comprueba a mano, campo a campo y con los mismos nombres que
el esquema (como hace `comun.ficha.leer_ficha`), y después lo que el esquema no puede mirar: identificadores únicos
entre piezas, componentes, uniones, juntas, holguras y pasos; que toda referencia apunte a algo que existe; que el
actuador sea un componente; padre ≠ hijo; vectores no nulos; la designación del tornillo («M2x8»). Todo lo que no vale
para con `invalid_assembly` y un motivo llano. Lo que necesita la ficha (la fijación existe en la del componente
donde rosca, el actuador lo es según su ficha, cada junta separa algo) va en `con_fichas`."""

from __future__ import annotations

import json
import math
import posixpath
import re
from pathlib import Path

from ..comun.codigos import Parada

FORMATO = "talos-assembly/1"
ID = re.compile(r"^[a-z][a-z0-9_]*$")
RUTA = re.compile(r"^(?!/)(?!~)(?![A-Za-z][A-Za-z0-9+.-]*:)(?!.*\\)(?!(?:.*/)?\.\.(?:/|$)).+$")
DESIGNACION = re.compile(r"^M(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)$")
ROSCA_EN = ("plastic", "metal", "insert", "nut")
CABEZAS = ("socket_head", "button_head", "countersunk")
LADOS = ("parent", "child")          # joint.actuator_body_on: con qué lado va el cuerpo del actuador (de serie, padre)
ORIGENES = ("project", "gcode_header", "house_rule", "source", "measured", "proposal", "request", "derived",
            "tool_decision")
CLAVES = {
    "root": ({"format", "name", "parts"},
             {"format", "name", "note", "base", "gravity", "parts", "components", "connections", "joints", "clearances",
              "assembly_steps", "payloads"}),
    "part": ({"id", "solid", "placement"}, {"id", "solid", "placement"}),
    "component": ({"id", "datasheet", "placement"}, {"id", "datasheet", "placement"}),
    "placement": ({"position_mm"}, {"position_mm", "rotation"}),
    "rotation": ({"axis", "degrees"}, {"axis", "degrees"}),
    "connection": ({"id", "type", "joins", "screw", "position_mm", "axis"},
              {"id", "type", "joins", "mounting_hole", "screw", "position_mm", "axis"}),
    "screw": ({"designation", "threads_into"}, {"designation", "head", "threads_into", "mass_g"}),
    "joint": ({"id", "type", "parent", "child", "axis", "limits_deg"},
              {"id", "type", "parent", "child", "axis", "limits_deg", "actuator", "actuator_body_on", "origin"}),
    "axis": ({"point_mm", "direction"}, {"point_mm", "direction"}),
    "clearance": ({"name", "between", "min_mm", "origin"},
                {"name", "between", "min_mm", "origin", "origin_detail"}),
    "step": ({"step", "moves", "direction", "travel_mm"}, {"step", "moves", "direction", "travel_mm"}),
    "load": ({"id", "mass_g", "on", "position_mm"}, {"id", "mass_g", "on", "position_mm"}),
}


def lados(j: dict) -> tuple:
    """(cuerpo con el que va el cuerpo del actuador de la junta, cuerpo con el que van su salida y su apoyo)."""
    if j.get("actuator_body_on", "parent") == "child":
        return j["child"], j["parent"]
    return j["parent"], j["child"]


def mal(motivo: str) -> Parada:
    return Parada("invalid_assembly", reason=motivo)


def numero(x) -> bool:
    try:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    except OverflowError:                                          # an integer of more than 308 digits: JSON allows them
        return False


def es_vec3(v) -> bool:
    return isinstance(v, list) and len(v) == 3 and all(numero(x) for x in v)


def normal(ruta: str) -> str:
    return posixpath.normpath(ruta)


def designacion(texto: str) -> tuple | None:
    """(diámetro, largo bajo cabeza) en mm de «M2x8», o None si no es métrica por largo con los dos > 0."""
    m = DESIGNACION.match(texto.strip()) if isinstance(texto, str) else None
    if not m:
        return None
    d, largo = (float(g.replace(",", ".")) for g in m.groups())
    return (d, largo) if d > 0 and largo > 0 else None


def leer(camino: Path) -> dict:
    """El conjunto del fichero, o Parada invalid_assembly si no se lee como JSON."""
    try:
        return json.loads(Path(camino).read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        raise mal("it is not UTF-8 text") from None
    except json.JSONDecodeError as e:
        raise mal(f"it is not JSON (line {e.lineno}, column {e.colno}: {e.msg})") from None


# ------------------------------------------------------------------------------------------------------------------
# Forma
# ------------------------------------------------------------------------------------------------------------------
def _objeto(o, clase: str, donde: str):
    if not isinstance(o, dict):
        raise mal(f"{donde} is not an object")
    obligatorias, admitidas = CLAVES[clase]
    faltan = sorted(obligatorias - set(o))
    if faltan:
        raise mal(f"{donde} is missing {', '.join(faltan)}")
    sobran = sorted(set(o) - admitidas)
    if sobran:
        raise mal(f"{donde} has {', '.join(sobran)}, which the schema does not allow")


def _id(v, donde: str):
    if not (isinstance(v, str) and ID.match(v)):
        raise mal(f"{donde} “{v!s:.40}” is not an identifier (lowercase, digits and _, starting with a letter)")


def _vec(v, donde: str, no_nulo: bool = False):
    if not es_vec3(v):
        raise mal(f"{donde} is not three numbers")
    if no_nulo and not any(v):
        raise mal(f"{donde} is the zero vector")


def _lista(o: dict, clave: str, donde: str) -> list:
    v = o.get(clave, [])
    if not isinstance(v, list):
        raise mal(f"{donde}{clave} is not a list")
    return v


def _colocacion(col, donde: str):
    _objeto(col, "placement", donde)
    _vec(col["position_mm"], f"{donde}.position_mm")
    if "rotation" in col:
        _objeto(col["rotation"], "rotation", f"{donde}.rotation")
        _vec(col["rotation"]["axis"], f"{donde}.rotation.axis", no_nulo=True)
        if not numero(col["rotation"]["degrees"]):
            raise mal(f"{donde}.rotation.degrees is not a number")


def _ruta(v, donde: str):
    if not (isinstance(v, str) and RUTA.match(v)):
        raise mal(f"{donde} “{v!s:.80}” is not a path relative to the base folder")


def _forma(c) -> None:
    if not isinstance(c, dict) or c.get("format") != FORMATO:
        formato = c.get("format") if isinstance(c, dict) else None
        raise mal(f"it is not a {FORMATO} (format “{formato!s:.40}”)")
    _objeto(c, "root", "the assembly")
    if not (isinstance(c["name"], str) and c["name"]):
        raise mal("name is not a text")
    for clave in ("base",):
        if clave in c:
            _id(c[clave], clave)
    if "gravity" in c:
        _vec(c["gravity"], "gravity")
    for i, p in enumerate(_lista(c, "parts", "")):
        d = f"parts[{i}]"
        _objeto(p, "part", d)
        _id(p["id"], f"{d}.id")
        _ruta(p["solid"], f"{d}.solid")
        _colocacion(p["placement"], f"{d}.placement")
    for i, p in enumerate(_lista(c, "components", "")):
        d = f"components[{i}]"
        _objeto(p, "component", d)
        _id(p["id"], f"{d}.id")
        _ruta(p["datasheet"], f"{d}.datasheet")
        _colocacion(p["placement"], f"{d}.placement")
    for i, u in enumerate(_lista(c, "connections", "")):
        d = f"connection {u.get('id', i) if isinstance(u, dict) else i}"
        _objeto(u, "connection", d)
        _id(u["id"], f"{d}: id")
        if u["type"] != "screw":
            raise mal(f"{d}: type “{u['type']!s:.40}” is not `screw`")
        une = u["joins"]
        if not (isinstance(une, list) and len(une) >= 2):
            raise mal(f"{d}: joins is not a list of two or more bodies")
        for x in une:
            _id(x, f"{d}: joins")
        if "mounting_hole" in u:
            _id(u["mounting_hole"], f"{d}: mounting_hole")
        _objeto(u["screw"], "screw", f"{d}: screw")
        t = u["screw"]
        if not (isinstance(t["designation"], str) and t["designation"]):
            raise mal(f"{d}: the designation of the screw is not a text")
        if "head" in t and t["head"] not in CABEZAS:
            raise mal(f"{d}: the head of the screw “{t['head']!s:.40}” is not one of {', '.join(CABEZAS)}")
        if t["threads_into"] not in ROSCA_EN:
            raise mal(f"{d}: threads_into “{t['threads_into']!s:.40}” is not one of {', '.join(ROSCA_EN)}")
        if "mass_g" in t and not (numero(t["mass_g"]) and t["mass_g"] > 0):
            raise mal(f"{d}: the mass of the screw is not a number greater than 0")
        _vec(u["position_mm"], f"{d}: position_mm")
        _vec(u["axis"], f"{d}: axis", no_nulo=True)
    for i, j in enumerate(_lista(c, "joints", "")):
        d = f"joint {j.get('id', i) if isinstance(j, dict) else i}"
        _objeto(j, "joint", d)
        _id(j["id"], f"{d}: id")
        if j["type"] != "revolute":
            raise mal(f"{d}: type “{j['type']!s:.40}” is not `revolute`")
        for k in ("parent", "child") + (("actuator",) if "actuator" in j else ()):
            _id(j[k], f"{d}: {k}")
        _objeto(j["axis"], "axis", f"{d}: axis")
        _vec(j["axis"]["point_mm"], f"{d}: axis.point_mm")
        _vec(j["axis"]["direction"], f"{d}: axis.direction", no_nulo=True)
        lim = j["limits_deg"]
        if not (isinstance(lim, list) and len(lim) == 2 and all(numero(x) for x in lim)):
            raise mal(f"{d}: limits_deg is not two numbers")
        if not (-360 <= lim[0] and lim[1] <= 360):
            raise mal(f"{d}: limits_deg [{lim[0]:g}, {lim[1]:g}] go over one turn (between -360° and 360°)")
        if not lim[0] <= 0 <= lim[1]:
            raise mal(f"{d}: limits_deg [{lim[0]:g}, {lim[1]:g}] do not contain zero (the assembly is described "
                      "with the joints at zero)")
        if "origin" in j and not isinstance(j["origin"], str):
            raise mal(f"{d}: origin is not a text")
        if "actuator_body_on" in j and j["actuator_body_on"] not in LADOS:
            raise mal(f"{d}: actuator_body_on “{j['actuator_body_on']!s:.40}” is neither {' nor '.join(LADOS)}")
        if "actuator_body_on" in j and "actuator" not in j:
            raise mal(f"{d}: it has actuator_body_on and no actuator: the field says which side the body of the "
                      "joint's actuator goes with; without an actuator it means nothing (remove it or name the "
                      "actuator)")
    for i, h in enumerate(_lista(c, "clearances", "")):
        d = f"clearance {h.get('name', i) if isinstance(h, dict) else i}"
        _objeto(h, "clearance", d)
        _id(h["name"], f"{d}: name")
        if not (isinstance(h["between"], list) and len(h["between"]) == 2):
            raise mal(f"{d}: between is not two bodies")
        for x in h["between"]:
            _id(x, f"{d}: between")
        if not (numero(h["min_mm"]) and h["min_mm"] >= 0):
            raise mal(f"{d}: min_mm is not a number ≥ 0")
        if h["origin"] not in ORIGENES:
            raise mal(f"{d}: origin “{h['origin']!s:.40}” is not in the list of the schema")
    for i, p in enumerate(_lista(c, "assembly_steps", "")):
        d = f"step {p.get('step', i) if isinstance(p, dict) else i}"
        _objeto(p, "step", d)
        _id(p["step"], f"{d}: step")
        if not (isinstance(p["moves"], list) and p["moves"]):
            raise mal(f"{d}: moves is not a list with something in it")
        for x in p["moves"]:
            _id(x, f"{d}: moves")
        _vec(p["direction"], f"{d}: direction", no_nulo=True)
        if not (numero(p["travel_mm"]) and p["travel_mm"] > 0):
            raise mal(f"{d}: travel_mm is not a number greater than 0")
    for i, k in enumerate(_lista(c, "payloads", "")):
        d = f"load {k.get('id', i) if isinstance(k, dict) else i}"
        _objeto(k, "load", d)
        _id(k["id"], f"{d}: id")
        _id(k["on"], f"{d}: on")
        if not (numero(k["mass_g"]) and k["mass_g"] > 0):
            raise mal(f"{d}: mass_g is not a number greater than 0")
        _vec(k["position_mm"], f"{d}: position_mm")


# ------------------------------------------------------------------------------------------------------------------
# Coherencia
# ------------------------------------------------------------------------------------------------------------------
def validar(c) -> None:
    """La forma y la coherencia interna del conjunto; si algo no vale, Parada invalid_assembly."""
    _forma(c)
    vistos: dict = {}
    for clase, lista, clave in (("part", "parts", "id"), ("component", "components", "id"),
                                ("connection", "connections", "id"), ("joint", "joints", "id"),
                                ("clearance", "clearances", "name"), ("step", "assembly_steps", "step")):
        for o in c.get(lista, []):
            ident = o[clave]
            if ident in vistos:
                raise mal(f"the identifier {ident} is repeated ({vistos[ident]} and {clase})")
            vistos[ident] = clase
    piezas = {p["id"] for p in c["parts"]}
    componentes = {p["id"] for p in c.get("components", [])}
    cuerpos = piezas | componentes
    uniones = {u["id"]: u for u in c.get("connections", [])}

    def cuerpo(x, donde):
        if x not in cuerpos:
            raise mal(f"{donde} names {x}, which is not a part or a component of the assembly")
    if "base" in c:
        cuerpo(c["base"], "the base")
    for u in uniones.values():
        for x in u["joins"]:
            cuerpo(x, f"connection {u['id']}")
        if len(set(u["joins"])) != len(u["joins"]):
            raise mal(f"connection {u['id']} names the same body twice")
        if designacion(u["screw"]["designation"]) is None:
            raise mal(f"the designation “{u['screw']['designation']:.40}” of connection {u['id']} is not metric "
                      "size by length under the head (e.g. M2x8)")
        if "mounting_hole" in u and u["joins"][-1] not in componentes:
            raise mal(f"connection {u['id']} threads into fixing {u['mounting_hole']}, but the last body it goes through, "
                      f"{u['joins'][-1]}, is not a component")
    actuadores: dict = {}
    for j in c.get("joints", []):
        cuerpo(j["parent"], f"joint {j['id']}")
        cuerpo(j["child"], f"joint {j['id']}")
        if j["parent"] == j["child"]:
            raise mal(f"joint {j['id']} joins {j['parent']} to itself")
        if "actuator" in j:
            a = j["actuator"]
            if a not in componentes:
                raise mal(f"the actuator {a} of joint {j['id']} is not a component of the assembly")
            if a in (j["parent"], j["child"]):
                raise mal(f"the actuator {a} of joint {j['id']} is also its parent or its child: its body goes with "
                          "one side of the joint (`actuator_body_on`) and its output with the other")
            if a in actuadores:
                raise mal(f"component {a} moves two joints ({actuadores[a]} and {j['id']})")
            actuadores[a] = j["id"]
    for h in c.get("clearances", []):
        for x in h["between"]:
            cuerpo(x, f"clearance {h['name']}")
        if h["between"][0] == h["between"][1]:
            raise mal(f"clearance {h['name']} is between {h['between'][0]} and itself")
    en_paso: dict = {}
    for p in c.get("assembly_steps", []):
        for x in p["moves"]:
            if x not in cuerpos and x not in uniones:
                raise mal(f"step {p['step']} moves {x}, which is not a part, a component or a connection of the "
                          "assembly")
            if x == c.get("base"):
                raise mal(f"step {p['step']} moves the base, {x}, which stays fixed")
            if x in en_paso:
                raise mal(f"{x} is in two assembly steps ({en_paso[x]} and {p['step']})")
            en_paso[x] = p["step"]
    for k in c.get("payloads", []):
        cuerpo(k["on"], f"load {k['id']}")


def referencias(c: dict, solidos: dict, fichas: dict) -> None:
    """Toda ruta que nombra el conjunto ha llegado como entrada con su papel: los STEP de las piezas en `solidos` y las
    fichas en `fichas` ({ruta normalizada: entrada}); si no, Parada reference_without_input."""
    for p in c["parts"]:
        if normal(p["solid"]) not in solidos:
            raise Parada("reference_without_input", path=p["solid"])
    for p in c.get("components", []):
        if normal(p["datasheet"]) not in fichas:
            raise Parada("reference_without_input", path=p["datasheet"])
