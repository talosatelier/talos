"""El juez de `entrenable.json`: lo lee del disco y lo compara con el `robot.usdc` que tiene al lado, también del disco y ya juzgado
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
CLAVES = {"formato", "usd", "masa_kg", "base", "juntas", "pies", "origen"}
DE_BASE, DE_ORIGEN = {"cuerpo", "libre", "altura_inicial_m"}, {"herramienta", "version", "supuestos"}
DE_JUNTA = {"nombre", "prim", "motor", "limite_rad", "postura_rad", "grupo"}
VUELTA = np.linspace(0, 2 * np.pi, 1440, endpoint=False)
BORDE = np.array([(np.cos(a), np.sin(a), z) for z in (-1, 1) for a in VUELTA])


def juzgar(carpeta: Path, o, dicho, giro: dict | None):
    """Para con un Fallo si `entrenable.json` no dice lo que tiene que decir. `o`: proyecto.Origen; `dicho`: entrenable.Dicho; `giro`: el
    dado al conjunto."""
    x = json.loads((Path(carpeta) / "entrenable.json").read_text(encoding="utf-8"))
    if x.get("formato") != "robot_entrenable/1" or x.get("usd") != "robot.usdc":
        raise _mal("entrenable.json no es un robot_entrenable/1 de robot.usdc")
    _justo("entrenable.json", set(x) - {"alimentacion"}, CLAVES)
    for que, tiene, toca in (("«base»", x["base"], DE_BASE), ("«origen»", x["origen"], DE_ORIGEN), ("«pies»", x["pies"], {"izq", "der"}),
                             *((f"la junta {j.get('nombre')}", j, DE_JUNTA) for j in x["juntas"])):
        _justo(que, set(tiene), toca)
    etapa = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(Path(carpeta) / x["usd"])))
    robot = etapa.GetDefaultPrim()
    cuerpos = {p.GetPath(): p for p in robot.GetChildren() if p.HasAPI(UsdPhysics.RigidBodyAPI)}

    def es(ruta: str, nombre: str, que: str):
        p = robot.GetPrimAtPath(ruta) if ruta and not ruta.startswith("/") else None
        if not p or p.GetDisplayName() != nombre:
            raise _mal(f"en entrenable.json, {que} es {ruta} y tiene que ser {nombre}")
        return p
    base = es(x["base"]["cuerpo"], dicho.base, "la base")
    if x["base"]["libre"] is not True or not base.HasAPI(UsdPhysics.ArticulationRootAPI):
        raise _mal(f"{dicho.base} no es la base suelta del robot")
    pesa = sum(_valor(p, "physics:mass") for p in cuerpos.values())
    if not abs(x["masa_kg"] - pesa) <= KG * pesa:
        raise _mal(f"entrenable.json dice {x['masa_kg']:.6g} kg y el USD pesa {pesa:.6g} kg")
    pies = {k: es(x["pies"][k], dicho.pies[k], f"el pie {k}") for k in ("izq", "der")}
    delante = matriz_del_giro(giro) @ np.asarray(dicho.delante, dtype=float)
    if not (delante[0] > 0 and abs(delante[1]) <= RAD * np.linalg.norm(delante)):
        raise _mal("el robot no mira hacia +X")
    _juntas(x["juntas"], o.L, dicho, es)
    volts = {b["tension_v"] for b in o.L.bloqueos.values()}
    if (x.get("alimentacion") or {}).get("nominal_V") != (volts.pop() if len(volts) == 1 else None):
        raise _mal("la alimentación de entrenable.json no es la de «Se sostiene»")
    _de_pie(robot, cuerpos, base, pies, x)


def _justo(que: str, tiene: set, toca: set):
    if tiene != toca:
        raise _mal(f"en {que} falta o sobra {', '.join(sorted(tiene ^ toca))}")


def _juntas(juntas: list, L, dicho, es):
    if [j["nombre"] for j in juntas] != [j["id"] for j in dicho.juntas]:
        raise _mal("las juntas de entrenable.json no son las que se dijeron, o no van en su orden")
    del_conjunto = {j["id"]: j for j in L.c["juntas"]}
    for j, suya in zip(juntas, dicho.juntas, strict=True):
        n = j["nombre"]
        prim = es(j["prim"], n, f"la junta {n}")
        limites = np.radians(del_conjunto[n]["limites_grados"])
        en_usd = np.radians([_valor(prim, "physics:lowerLimit"), _valor(prim, "physics:upperLimit")])
        if not (np.abs(np.array(j["limite_rad"]) - limites).max() <= RAD and _cerca(en_usd, limites, RAD)):
            raise _mal(f"los límites de {n} en entrenable.json no son los suyos")
        if abs(j["postura_rad"] - np.radians(suya["postura_grados"])) > RAD:
            raise _mal(f"la postura de {n} no es la que se dijo")
        if j["grupo"] != suya["grupo"] or j["motor"] != L.fichas[del_conjunto[n]["actuador"]]["nombre"]:
            raise _mal(f"el grupo o el motor de {n} no son los suyos")


def _de_pie(robot, cuerpos: dict, base, pies: dict, x: dict):
    """Con la postura escrita y la base a la altura escrita, lo más bajo de cada pie está en el suelo y nada lo atraviesa."""
    postura = {robot.GetPath().AppendPath(j["prim"]): j["postura_rad"] for j in x["juntas"]}
    mundo = UsdGeom.XformCache()
    donde = {base.GetPath(): _quieto(mundo, base)}
    donde[base.GetPath()][3, 2] = x["base"]["altura_inicial_m"]
    faltan = [robot.GetStage().GetPrimAtPath(p) for p in postura]
    while faltan:
        j = next(j for j in faltan if j.GetRelationship("physics:body0").GetTargets()[0] in donde)
        faltan.remove(j)
        [padre], [hijo] = (j.GetRelationship(f"physics:body{k}").GetTargets() for k in (0, 1))
        giro = np.eye(4)
        giro[:3, :3] = Rotation.from_euler("z", postura[j.GetPath()]).as_matrix().T
        donde[hijo] = np.linalg.inv(_marco(j, 1)) @ giro @ _marco(j, 0) @ donde[padre]
    bajos, centros = {}, {}
    for ruta, p in cuerpos.items():
        quieto = np.linalg.inv(_quieto(mundo, p))
        zs = [np.inf]
        for f in (p.GetChild("choque").GetChildren() if p.GetChild("choque") else []):
            m = np.array(mundo.GetLocalToWorldTransform(f)) @ quieto @ donde[ruta]
            zs.append(float((_puntos(f) @ m[:3, :3] + m[3, :3])[:, 2].min()))
        bajos[ruta], centros[ruta] = min(zs), donde[ruta][3]
    if abs(min(bajos.values())) > M:
        raise _mal(f"de pie, lo más bajo queda a {min(bajos.values()) * 1000:.3g} mm del suelo")
    for k, p in pies.items():
        if not abs(bajos[p.GetPath()]) <= NIVEL_M + M:
            raise _mal(f"de pie, el pie {k} queda a {bajos[p.GetPath()] * 1000:.3g} mm del suelo")
    if not centros[pies["izq"].GetPath()][1] > centros[pies["der"].GetPath()][1]:
        raise _mal("el pie izquierdo está a la derecha")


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
