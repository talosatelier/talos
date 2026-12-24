"""El juez de `trainable.json`: lo lee del disco y lo compara con el `robot.usdc` que tiene al lado, también del disco y ya juzgado
(juez_usd.py), con el conjunto y con lo que dijo la persona. No usa nada de entrenable.py: dónde queda cada cosa de pie lo saca de los
marcos de las juntas del USD.

No ve si lo que dijo la persona es verdad (si ese es el tronco, si anda hacia ahí), ni si en esa postura se tiene de pie."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from pxr import Sdf, Usd, UsdGeom, UsdPhysics
from scipy.spatial.transform import Rotation

from .juez import ESQUINAS, _mal, matriz_del_giro
from .juez_usd import _cerca, _ejes, _valor

M, RAD, KG = 1e-6, 1e-6, 1e-6
NIVEL_M = 0.0005
# How far what is seen of a foot may stick out below what collides, which is 64 of its vertices at most: over the diagonal of its two short
# sides. In any posture, the most is 2.9 % in 25 parts and 3.7 % in a sweep of rounded shapes, up to 40 times as long as they are wide; a
# Ø20 leg missing a 2 mm stud, 7 % (23-12-2026)
ASOMA = 0.05
CLAVES = {"format", "usd", "mass_kg", "base", "joints", "feet", "origin"}
DE_BASE, DE_ORIGEN = {"body", "free", "initial_height_m"}, {"tool", "version", "assumptions"}
DE_JUNTA = {"name", "prim", "actuator", "limit_rad", "pose_rad", "group"}
VUELTA = np.linspace(0, 2 * np.pi, 1440, endpoint=False)
BORDE = np.array([(np.cos(a), np.sin(a), z) for z in (-1, 1) for a in VUELTA])


def juzgar(carpeta: Path, o, dicho, giro: dict | None):
    """Para con un Fallo si `trainable.json` no dice lo que tiene que decir. `o`: proyecto.Origen; `dicho`: entrenable.Dicho; `giro`: el
    dado al conjunto."""
    x = json.loads((Path(carpeta) / "trainable.json").read_text(encoding="utf-8"))
    if x.get("format") != "trainable_robot/1" or x.get("usd") != "robot.usdc":
        raise _mal("trainable.json is not a trainable_robot/1 of robot.usdc")
    _justo("trainable.json", set(x) - {"supply"}, CLAVES)
    for que, tiene, toca in (("`base`", x["base"], DE_BASE), ("`origin`", x["origin"], DE_ORIGEN), ("`feet`", x["feet"], {"left", "right"}),
                             *((f"joint {j.get('name')}", j, DE_JUNTA) for j in x["joints"])):
        _justo(que, set(tiene), toca)
    etapa = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(Path(carpeta) / x["usd"])))
    robot = etapa.GetDefaultPrim()
    cuerpos = {p.GetPath(): p for p in robot.GetChildren() if p.HasAPI(UsdPhysics.RigidBodyAPI)}

    def es(ruta: str, nombre: str, que: str):
        p = robot.GetPrimAtPath(ruta) if ruta and not ruta.startswith("/") else None
        if not p or p.GetDisplayName() != nombre:
            raise _mal(f"in trainable.json, {que} is {ruta} and has to be {nombre}")
        return p
    base = es(x["base"]["body"], dicho.base, "the base")
    if x["base"]["free"] is not True or not base.HasAPI(UsdPhysics.ArticulationRootAPI):
        raise _mal(f"{dicho.base} is not the free base of the robot")
    pesa = sum(_valor(p, "physics:mass") for p in cuerpos.values())
    if not abs(x["mass_kg"] - pesa) <= KG * pesa:
        raise _mal(f"trainable.json says {x['mass_kg']:.6g} kg and the USD weighs {pesa:.6g} kg")
    pies = {k: es(x["feet"][k], dicho.pies[k], f"foot {k}") for k in ("left", "right")}
    delante = matriz_del_giro(giro) @ np.asarray(dicho.delante, dtype=float)
    if not (delante[0] > 0 and abs(delante[1]) <= RAD * np.linalg.norm(delante)):
        raise _mal("the robot does not face +X")
    _juntas(x["joints"], o.L, dicho, es)
    volts = {b["voltage_v"] for b in o.L.bloqueos.values()}
    if (x.get("supply") or {}).get("nominal_V") != (volts.pop() if len(volts) == 1 else None):
        raise _mal("the supply voltage in trainable.json is not that of “Stands”")
    _de_pie(robot, cuerpos, base, pies, x)


def _justo(que: str, tiene: set, toca: set):
    if tiene != toca:
        raise _mal(f"in {que}, missing or extra: {', '.join(sorted(tiene ^ toca))}")


def _juntas(juntas: list, L, dicho, es):
    if [j["name"] for j in juntas] != [j["id"] for j in dicho.juntas]:
        raise _mal("the joints of trainable.json are not the declared ones, or they are not in their order")
    del_conjunto = {j["id"]: j for j in L.c["joints"]}
    for j, suya in zip(juntas, dicho.juntas, strict=True):
        n = j["name"]
        prim = es(j["prim"], n, f"joint {n}")
        limites = np.radians(del_conjunto[n]["limits_deg"])
        en_usd = np.radians([_valor(prim, "physics:lowerLimit"), _valor(prim, "physics:upperLimit")])
        if not (np.abs(np.array(j["limit_rad"]) - limites).max() <= RAD and _cerca(en_usd, limites, RAD)):
            raise _mal(f"the limits of {n} in trainable.json are not its own")
        if abs(j["pose_rad"] - np.radians(suya["pose_deg"])) > RAD:
            raise _mal(f"the pose of {n} is not the declared one")
        if j["group"] != suya["group"] or j["actuator"] != L.fichas[del_conjunto[n]["actuator"]]["name"]:
            raise _mal(f"the group or the actuator of {n} are not its own")


def _de_pie(robot, cuerpos: dict, base, pies: dict, x: dict):
    """Con la postura escrita y la base a la altura escrita, lo más bajo de cada pie está en el suelo, en lo que choca y en lo que se ve,
    nada lo atraviesa y cada pie está a su lado."""
    postura = {robot.GetPath().AppendPath(j["prim"]): j["pose_rad"] for j in x["joints"]}
    mundo = UsdGeom.XformCache()
    donde = {base.GetPath(): _quieto(mundo, base)}
    donde[base.GetPath()][3, 2] = x["base"]["initial_height_m"]
    faltan = [robot.GetStage().GetPrimAtPath(p) for p in postura]
    while faltan:
        j = next(j for j in faltan if j.GetRelationship("physics:body0").GetTargets()[0] in donde)
        faltan.remove(j)
        [padre], [hijo] = (j.GetRelationship(f"physics:body{k}").GetTargets() for k in (0, 1))
        giro = np.eye(4)
        giro[:3, :3] = Rotation.from_euler("z", postura[j.GetPath()]).as_matrix().T
        donde[hijo] = np.linalg.inv(_marco(j, 1)) @ giro @ _marco(j, 0) @ donde[padre]

    def puestas(p, carpeta: str, solo=None) -> dict:
        """nombre → puntos, de pie, de cada forma de esa carpeta del cuerpo `p` (de las que haya en `solo`)."""
        out, quieto = {}, np.linalg.inv(_quieto(mundo, p)) @ donde[p.GetPath()]
        for f in (p.GetChild(carpeta).GetChildren() if p.GetChild(carpeta) else []):
            if solo is None or f.GetDisplayName() in solo:
                m = np.array(mundo.GetLocalToWorldTransform(f)) @ quieto
                out[f.GetDisplayName()] = _puntos(f) @ m[:3, :3] + m[3, :3]
        return out
    chocan = {ruta: puestas(p, "collision") for ruta, p in cuerpos.items()}
    bajos = {ruta: min((float(v[:, 2].min()) for v in formas.values()), default=np.inf) for ruta, formas in chocan.items()}
    if abs(min(bajos.values())) > M:
        raise _mal(f"standing, the lowest point is {min(bajos.values()) * 1000:.3g} mm from the ground")
    lados = {}
    for k, p in pies.items():
        if not abs(bajos[p.GetPath()]) <= NIVEL_M + M:
            raise _mal(f"standing, foot {k} is {bajos[p.GetPath()] * 1000:.3g} mm from the ground")
        # de lo que se ve, lo que también choca: la cabeza de un tornillo puede asomar por la suela
        for v in puestas(p, "visual", chocan[p.GetPath()]).values():
            if v[:, 2].min() < -max(NIVEL_M, ASOMA * _grosor(v)) - M:
                raise _mal(f"standing, what is seen of foot {k} is {-v[:, 2].min() * 1000:.3g} mm below the ground")
        y = np.concatenate(list(chocan[p.GetPath()].values()))[:, 1]
        lados[k] = (y.min() + y.max()) / 2                         # no el origen del cuerpo: es un punto cualquiera de su eje
    if not lados["left"] > lados["right"]:
        raise _mal("the left foot is on the right")


def _grosor(puntos) -> float:
    """La diagonal de los dos lados cortos de unos puntos, medidos por sus ejes principales."""
    v = puntos - puntos.mean(axis=0)
    return float(np.linalg.norm(np.sort(np.ptp(v @ np.linalg.svd(v, full_matrices=False)[2].T, axis=0))[:2]))


def _quieto(mundo, prim) -> np.ndarray:
    return np.array(mundo.GetLocalToWorldTransform(prim))


def _marco(junta, lado: int) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = _ejes(_valor(junta, f"physics:localRot{lado}"))
    m[3, :3] = np.array(_valor(junta, f"physics:localPos{lado}"), dtype=float)
    return m


def _puntos(f) -> np.ndarray:
    if f.IsA(UsdGeom.Mesh):
        return np.array(_valor(f, "points"), dtype=float)
    if f.IsA(UsdGeom.Cube):
        return ESQUINAS * _valor(f, "size") / 2
    return BORDE * [_valor(f, "radius"), _valor(f, "radius"), _valor(f, "height") / 2]
