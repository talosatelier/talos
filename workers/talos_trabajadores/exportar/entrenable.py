"""`trainable.json` (`trainable_robot/1`): lo que hay que saber de un robot exportado para enseñarle a andar y no está en su USD.
Qué cuerpo es el tronco, hacia dónde mira, cuáles son los pies, qué juntas mueve la red, en qué orden, y cómo está de pie.

Nada de eso lo sabe TALOS, y no lo adivina: lo dice la persona en un fichero del proyecto (`talos-for-training/1`), con los nombres y
el sistema de su conjunto. Lo que falte o no exista se dice todo junto. De lo demás (masas, límites, motores, altura) responde TALOS.

    {"format": "talos-for-training/1", "base": "torso", "forward": [1, 0, 0], "feet": {"left": "pie_i", "right": "pie_d"},
     "joints": [{"id": "cadera_i", "group": "pata_izq", "pose_deg": 0}, …]}

En lo que se deja: m, kg y rad; las rutas, desde el robot; las juntas, en el orden en que las da la persona. +X es delante, y la
izquierda, +Y."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import mujoco as mj
import numpy as np

from .. import __version__
from ..comun.demostracion import PeticionMala
from ..encaja.conjunto import normal, numero
from ..generar.proyecto import TOPE_JSON
from . import choques
from .robot import Forma, Robot

FORMATO, DICHO = "trainable_robot/1", "talos-for-training/1"
NOMBRE = "trainable.json"
GRUPOS = ("left_leg", "right_leg", "neck", "other")
PIES = ("left", "right")
NIVEL_M = 0.0005                   # lo que se puede apartar del suelo un pie, de pie: más es otra postura
ARRIBA, IZQUIERDA = np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])
CAMPOS = {"format", "base", "forward", "feet", "joints"}
DE_JUNTA = {"id", "group", "pose_deg"}


@dataclass
class Dicho:
    """Lo que dice la persona. Los cuerpos, tras `cuadra`, por su nombre en el robot."""
    ruta: str
    sha256: str
    base: str
    delante: list                  # en el sistema del conjunto
    pies: dict                     # izq y der → cuerpo
    juntas: list                   # [{"id", "group", "pose_deg"}]

    @property
    def postura(self) -> dict:
        return {j["id"]: math.radians(j["pose_deg"]) for j in self.juntas}

    def cuadra(self, L):
        """Para si lo dicho no es de ese conjunto (simula.operacion.Lectura), con todo lo que falla."""
        piezas = {p["id"] for p in L.c["parts"]}
        mal = [f"“{x}”, given as {de}, is not a part of the assembly" for de, x in
               (("base", self.base), *((f"foot {k}", self.pies[k]) for k in PIES)) if x not in piezas]
        if not mal:
            self.base, self.pies = L.cuerpo(self.base), {k: L.cuerpo(x) for k, x in self.pies.items()}
            if len({self.base, *self.pies.values()}) < 3:
                mal.append("the base and the two feet have to be three different bodies, and one of them is connected to another")
        hay = {j["id"]: j for j in L.c["joints"]}
        dichas = [j["id"] for j in self.juntas]
        mal += [f"there is no joint “{x}”" for x in dict.fromkeys(dichas) if x not in hay]
        mal += [f"joint “{x}” appears twice" for x in dict.fromkeys(dichas) if dichas.count(x) > 1]
        sin = [x for x in hay if x not in dichas]
        if sin:
            mal.append(f"joint{'s' * (len(sin) > 1)} missing from `joints`: {', '.join(sin)}")
        for j in self.juntas:
            if j["id"] in hay:
                a, b = hay[j["id"]]["limits_deg"]
                if not a <= j["pose_deg"] <= b:
                    mal.append(f"the pose of “{j['id']}”, {j['pose_deg']:g}°, is outside its limits ({a:g}° to {b:g}°)")
        g = np.asarray(L.c.get("gravity", [0, 0, -1]), dtype=float)
        if np.linalg.norm(np.cross(self.delante, g)) < 1e-6 * np.linalg.norm(self.delante) * np.linalg.norm(g):
            mal.append("`forward` points up or down, and it has to point where the robot walks")
        _para(self.ruta, mal)


def _bad_declaration(text: str) -> PeticionMala:
    """JSON and file names may hold half a character (`\\ud800`), which cannot be printed: it is said by its code."""
    return PeticionMala("bad_declaration", text.encode("utf-8", "backslashreplace").decode("utf-8"))


def _para(ruta: str, mal: list):
    if mal:
        raise _bad_declaration(f"With {ruta} the robot cannot be prepared for training: {'; '.join(mal)}.")


def _read(folder, path: str) -> bytes | None:
    f = folder.camino(path)
    try:
        return f.read_bytes() if f is not None and f.is_file() and f.stat().st_size <= TOPE_JSON else None
    except OSError:
        return None


def _parse(path: str, data: bytes) -> tuple:
    """(what the JSON says, [each repeated key, already in words]). Integers are read as the other numbers: one of 400 digits is infinite
    and does not blow up."""
    repeated = []

    def no_repeats(pairs: list) -> dict:
        x = dict(pairs)
        where = f" in joint “{x['id']}”" if isinstance(x.get("id"), str) else ""
        repeated.extend(f"`{k}` appears twice{where}" for k, n in Counter(k for k, _ in pairs).items() if n > 1)
        return x
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=no_repeats, parse_int=float), repeated
    except UnicodeDecodeError:
        wrong = "it is not UTF-8 text"
    except json.JSONDecodeError as e:
        wrong = f"it is not JSON (line {e.lineno}, column {e.colno}: {e.msg})"
    except RecursionError:
        wrong = "it has too many levels, one inside another"
    raise _bad_declaration(f"With {path} the robot cannot be prepared for training: {wrong}.")


def leer(carpeta, ruta: str, copy) -> Dicho:
    """El fichero del proyecto (generar.proyecto.Carpeta), si dice todo lo que tiene que decir. It is read once and left in `copy`, with
    the other inputs: if it changes afterwards, project.unchanged sees it."""
    if ruta.encode("utf-8", "replace").decode("utf-8") != ruta:
        raise _bad_declaration(f"The name “{ruta}” cannot be written in UTF-8: rename the file.")
    data = _read(carpeta, ruta)
    if data is None:
        raise _bad_declaration(f"{ruta} is missing or cannot be read: it has to be a JSON file of the project with what TALOS does not "
                               f"know about the robot ({', '.join(sorted(CAMPOS))}). What it looks like: workers/README.md, “Export”.")
    x, mal = _parse(ruta, data)
    if not isinstance(x, dict):
        _para(ruta, ["it is not an object, { … }"])
    if x.get("format") != DICHO:
        _para(ruta, [f"its `format` is not {DICHO}"])
    mal += [f"it does not say `{k}`" for k in ("base", "forward", "feet", "joints") if k not in x]
    mal += [f"`{k}` should not be there" for k in x if k not in CAMPOS]
    if "base" in x and not isinstance(x["base"], str):
        mal.append("`base` is not the name of a part")
    v = x.get("forward", [1, 0, 0])
    if not (isinstance(v, list) and len(v) == 3 and all(numero(a) for a in v) and any(v)):
        mal.append("`forward` is not a direction, [x, y, z]")
    pies = x.get("feet", dict.fromkeys(PIES, ""))
    if not (isinstance(pies, dict) and set(pies) == set(PIES) and all(isinstance(p, str) for p in pies.values())):
        mal.append("`feet` does not say which one is `left` and which one is `right`, and nothing else")
    juntas = x.get("joints", [])
    if not isinstance(juntas, list):
        mal.append("`joints` is not a list")
        juntas = []
    for i, j in enumerate(juntas):
        if not (isinstance(j, dict) and isinstance(j.get("id"), str)):
            mal.append(f"joint {i + 1} of the list has no `id`")
            continue
        mal += [f"joint “{j['id']}” does not say `{k}`" for k in ("group", "pose_deg") if k not in j]
        mal += [f"joint “{j['id']}” has `{k}`, which should not be there" for k in j if k not in DE_JUNTA]
        if "group" in j and j["group"] not in GRUPOS:
            mal.append(f"the group of “{j['id']}” is not {', '.join(GRUPOS[:-1])} or {GRUPOS[-1]}")
        if "pose_deg" in j and not numero(j["pose_deg"]):
            mal.append(f"the pose of “{j['id']}” is not a number")
    _para(ruta, mal)
    copied = copy.raiz / normal(ruta)
    copied.parent.mkdir(parents=True, exist_ok=True)
    copied.write_bytes(data)
    largest = max(abs(a) for a in v)                               # it is a direction: the squares of 1e200 do not fit
    return Dicho(normal(ruta), hashlib.sha256(data).hexdigest(), x["base"], [a / largest for a in v], pies, juntas)


# ---- de pie --------------------------------------------------------------------------------------------------------
def _puestos(r: Robot, postura: dict) -> dict:
    """{cuerpo: (giro, traslación)} con las juntas de `r` en esa `postura` (rad) y la base donde está."""
    puestos = {}
    for n, cu in r.cuerpos.items():
        R, t = np.eye(3), np.zeros(3)
        if cu.junta is not None:
            Rp, tp = puestos[cu.padre]
            m, q = np.zeros(9), np.zeros(4)
            mj.mju_axisAngle2Quat(q, cu.junta.eje, postura[cu.junta.nombre])
            mj.mju_quat2Mat(m, q)
            giro = m.reshape(3, 3)
            R, t = Rp @ giro, Rp @ (cu.junta.punto - giro @ cu.junta.punto) + tp
        puestos[n] = R, t
    return puestos


def de_pie(r: Robot, postura: dict) -> dict:
    """{cuerpo: la z (m) de lo más bajo que choca de él} en esa postura."""
    return {n: _desde(r.cuerpos[n], R, t, ARRIBA) for n, (R, t) in _puestos(r, postura).items()}


def _a_su_lado(r: Robot, dicho: Dicho):
    """+X es delante: si lo que choca del pie izquierdo no queda a +Y de lo del derecho, algo se ha dicho al revés. El origen del cuerpo no
    lo dice: es el punto de su eje, que puede ser cualquiera de esa recta."""
    puestos = _puestos(r, dicho.postura)

    def lado(n: str) -> float:                                     # a media anchura
        return (_desde(r.cuerpos[n], *puestos[n], IZQUIERDA) - _desde(r.cuerpos[n], *puestos[n], -IZQUIERDA)) / 2
    izq, der = (lado(dicho.pies[k]) for k in PIES)
    if not izq - der > NIVEL_M:
        _para(dicho.ruta, ["the left foot is not to the left of the right one: either "
                           "they are swapped in `feet`, or `forward` points backwards"])


def _desde(cu, R, t, eje) -> float:
    """Dónde empieza, a lo largo de `eje`, lo que choca de ese cuerpo puesto con `R` y `t`: con ARRIBA, la z de lo más bajo."""
    return min((_empieza(f, eje @ R, float(eje @ t)) for f in cu.formas if f.choca), default=math.inf)


def _empieza(f: Forma, eje, t: float) -> float:
    """`eje`, visto desde el cuerpo; `t`, lo que se ha corrido el cuerpo a lo largo de él."""
    if f.malla is not None:
        return float((f.ligera.reshape(-1, 3).astype(float) @ eje).min() + t)
    m = np.zeros(9)
    mj.mju_quat2Mat(m, np.asarray(f.giro, dtype=float))
    suyo = eje @ m.reshape(3, 3)                                   # visto desde la forma
    if f.tipo == "box":
        medio = float(np.abs(suyo) @ f.medidas)
    else:
        medio = float(np.hypot(suyo[0], suyo[1]) * f.medidas[0] + abs(suyo[2]) * f.medidas[1])
    return float(eje @ f.centro + t) - medio


def _altura(r: Robot, dicho: Dicho) -> float:
    """La del origen de la base sobre el suelo, de pie. Si en la postura que se ha dicho no lo está, para."""
    bajos = de_pie(r, dicho.postura)
    izq, der = (bajos[dicho.pies[k]] for k in PIES)
    if abs(izq - der) > NIVEL_M:
        alto = "left" if izq > der else "right"
        raise _bad_declaration(f"In the pose of {dicho.ruta}, with {dicho.base} upright, the {alto} foot is "
                               f"{abs(izq - der) * 1000:.1f} mm higher than the other: it is not standing. Change `pose_deg`.")
    suelo = min(izq, der)
    n = min(bajos, key=bajos.get)
    if bajos[n] < suelo:
        raise _bad_declaration(f"In the pose of {dicho.ruta}, {n} is {(suelo - bajos[n]) * 1000:.1f} mm below the "
                               "feet: it is not standing. Change `pose_deg` or check which ones are the feet.")
    return float(r.cuerpos[dicho.base].origen[2] - suelo)


def _se_empujan(modelo, postura: dict) -> list:
    """Los pares que se empujarían de pie (`modelo`, el de MuJoCo con la base fija)."""
    datos = mj.MjData(modelo)
    for n, q in postura.items():
        datos.qpos[modelo.joint(n).qposadr[0]] = q
    return [f"{a} and {b} touch in the standing pose and push each other ({x[0]:.2f} mm)" for (a, b), x in
            sorted(choques._tocan(modelo, datos).items())]


def componer(o, r: Robot, dicho: Dicho, rutas: dict, modelo, cargas: str) -> dict:
    """`o`: proyecto.Origen; `r`: el robot suelto; `rutas`: cuerpo o junta → su prim, desde el robot; `modelo`: el de MuJoCo; `cargas`: la
    frase de las cargas de export.json."""
    _a_su_lado(r, dicho)
    de = {cu.junta.nombre: cu.junta for cu in r.cuerpos.values() if cu.junta is not None}
    motor = {j["id"]: o.L.fichas[j["actuator"]]["name"] for j in o.L.c["joints"]}
    voltios = sorted({b["voltage_v"] for b in o.L.bloqueos.values()})
    x = {"format": FORMATO, "usd": "robot.usdc", "mass_kg": float(sum(cu.inercia[0] for cu in r.cuerpos.values())),
         "base": {"body": rutas["bodies"][dicho.base], "free": True, "initial_height_m": _altura(r, dicho)},
         "joints": [{"name": j["id"], "prim": rutas["joints"][j["id"]], "actuator": motor[j["id"]],
                     "limit_rad": [float(a) for a in de[j["id"]].limites], "pose_rad": math.radians(j["pose_deg"]),
                     "group": j["group"]} for j in dicho.juntas],
         "feet": {k: rutas["bodies"][dicho.pies[k]] for k in PIES}}
    if len(voltios) == 1:                                          # con dos motores a tensiones distintas no hay una del robot
        x["supply"] = {"nominal_V": voltios[0], "origin": "the voltage at which TALOS's “Stands” check took the stall torque"}
    x["origin"] = {"tool": "talos_trabajadores.exportar", "version": __version__, "assumptions": [
        "the base, which way it faces, the feet, the pose and the order and "
        f"group of the joints: {dicho.ruta} says so (sha256 {dicho.sha256})",
        cargas, "masses, motors and what it does not cover: what export.json says, in this same folder",
        *_se_empujan(modelo, dicho.postura)]}
    return x


def guardar(carpeta: Path, x: dict):
    (carpeta / NOMBRE).write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n", encoding="utf-8")
