"""The judge of what is published next to the robot: it reads `exportado.json` back from the disk, and the `origen` of `entrenable.json`,
and compares them with the datasheets, the USD, the files of the project and what the other judges measured. It uses nothing from who
writes them (exportado.py, entrenable.py).

It looks at the numbers a simulation takes from there: the time step, those of each motor, where the free base is, and how short what
collides falls; at which declaration and which version they come from; and at whether the header of the USD asks for RK4 when it is needed.

It does not see the rest of `exportado.json` (masses, volumes, loads, pairs, `al_girar`, warnings, tools) or whether each sentence is
true: it is not a judge of the text."""

from __future__ import annotations

import json
import re
from pathlib import Path

import mujoco as mj
import numpy as np

from .. import __version__
from ..comun.demostracion import Fallo
from ..comun.peticion import sha256
from . import juez

RELATIVE = 1e-9                    # the numbers of a motor
PLACE_M = 1e-7                     # where the base is: the USD keeps it in 64 bits
SHORT_MM = 5.001e-5                # `envolvente_corta_mm` is published with four decimals
OF_A_MOTOR = {"inercia_rotor_kgm2": "dof_armature", "rozamiento_seco_nm": "dof_frictionloss", "amortiguacion_nms_rad": "dof_damping",
              "ganancia_nm_rad": "kp"}
OF_A_SOURCE = ("titulo", "url", "sha256", "nota")


def _wrong(what: str) -> Fallo:
    return Fallo("no_cuadra", f"What is published does not match the robot: {what}. Nothing is left; it is a fault in TALOS, not in the assembly.")


def judge(folder: Path, o, model, short: dict | None = None, declared=None, project=None):
    """Stops with a Fallo if something published is not so. `o`: proyecto.Origen; `model`: the MuJoCo one, already judged (juez.juzgar);
    `short`: part → mm its hull falls short, as juez_usd measured it, or None if the base is fixed; `declared`: entrenable.Dicho, and
    `project`: the copy of the project it was read from."""
    x = json.loads((Path(folder) / "exportado.json").read_text(encoding="utf-8"))
    if x["paso"]["s"] != model.opt.timestep:
        raise _wrong(f"`paso.s` is {x['paso']['s']:g} s and the step that was tested is {model.opt.timestep:g} s")
    _motors(x, o.L)
    robot = next(n for n in ("robot.usdc", "robot.xml") if (Path(folder) / n).exists())
    if x["fichero"] != robot:
        raise _wrong(f"`fichero` is {x['fichero']} and the robot is in {robot}")
    if robot == "robot.usdc":
        _usd(folder, x, o.L, short)
    _short(x, short)
    if declared is not None:
        _origin(folder, x, o, model, declared, project)


def _motors(x: dict, L):
    expected, joints = juez.motores(L), {j["id"]: j["actuador"] for j in L.c["juntas"]}
    listed = x["motores"]["lista"] if "motores" in x else []
    if sorted(m["junta"] for m in listed) != sorted(expected) or ("motores" in x) != bool(expected):
        raise _wrong("`motores` does not list the motors whose datasheet says how they move")
    for m in listed:
        joint, sheet = m["junta"], L.fichas[joints[m["junta"]]]
        block = sheet["actuador"]["dinamica"]
        for field, its in OF_A_MOTOR.items():
            if not abs(m[field] - expected[joint][its]) <= RELATIVE * abs(expected[joint][its]):
                raise _wrong(f"`{field}` of {joint} is {m[field]:.6g} and its datasheet gives {expected[joint][its]:.6g}")
        cited = {v["fuente"] for v in block.values() if "fuente" in v}
        sources = [{k: s[k] for k in OF_A_SOURCE if k in s} for s in sheet.get("fuentes", []) if s.get("id") in cited]
        its = {"componente": joints[joint], "ficha": sheet.get("nombre"), "error_a_par_maximo_grados": block["error_a_par_maximo_grados"]["valor"],
               "estados": sorted({v["estado"] for v in block.values() if "estado" in v}), "fuentes": sources}
        for field, value in its.items():
            if m[field] != value:
                raise _wrong(f"`{field}` of {joint} is not that of its datasheet")


def _usd(folder: Path, x: dict, L, short: dict | None):
    from pxr import Sdf, Usd, UsdGeom, UsdPhysics
    layer = Sdf.Layer.OpenAsAnonymous(str(Path(folder) / x["fichero"]))
    undamped = {j["id"] for j in L.c["juntas"]} - set(juez.motores(L))
    if L.c["juntas"] and ("rk4" in layer.comment.lower()) != bool(undamped):
        raise _wrong("the header of the USD " + ("does not ask for RK4, and some motor has no damping" if undamped else
                                                 "asks for RK4, and every motor carries its damping"))
    if ("base" in x) != (short is not None):
        raise _wrong("`base` is only for a robot whose base is free")
    if short is None:
        return
    stage = Usd.Stage.Open(layer)
    robot, base = stage.GetDefaultPrim(), x["base"]
    prim = robot.GetPrimAtPath(base["prim"]) if not base["prim"].startswith("/") else None
    if base["libre"] is not True or not prim or prim.GetDisplayName() != base["cuerpo"] or not prim.HasAPI(UsdPhysics.ArticulationRootAPI):
        raise _wrong("`base` is not the free base of the USD")
    is_at = np.array(UsdGeom.XformCache().GetLocalToWorldTransform(prim).ExtractTranslation())
    if not (np.shape(base["origen_m"]) == (3,) and np.abs(is_at - base["origen_m"]).max() <= PLACE_M):
        raise _wrong(f"`base.origen_m` is {base['origen_m']} and in the USD it is {is_at.tolist()}")


def _short(x: dict, short: dict | None):
    said = {p["id"]: p["envolvente_corta_mm"] for p in x["piezas"] if "envolvente_corta_mm" in p}
    if set(said) != set(short or {}):
        raise _wrong("`envolvente_corta_mm` does not go in the parts it has to")
    for part, mm in said.items():
        if not abs(mm - short[part]) <= SHORT_MM:
            raise _wrong(f"`envolvente_corta_mm` of {part} is {mm:g} and it was measured as {short[part]:.4f}")


def _origin(folder: Path, x: dict, o, model, declared, project):
    origin = json.loads((Path(folder) / "entrenable.json").read_text(encoding="utf-8"))["origen"]
    fingerprint = sha256(project.raiz / declared.ruta)[0]
    if x["entrenable"] != {"ruta": declared.ruta, "sha256": fingerprint}:
        raise _wrong("`entrenable` is not the declaration that was used")
    if (origin["herramienta"], origin["version"]) != ("talos_trabajadores.exportar", __version__):
        raise _wrong("`origen` in entrenable.json is not this tool, in its version")
    # who says what: by the datum each one has to carry, not by its words
    needed = [("the declaration", (declared.ruta, fingerprint)),
              *((f"the load {c['id']}", (c["id"], f"{c['masa_g']:g} g")) for c in o.L.c.get("cargas", [])),
              *((f"that {a} and {b} push each other when it stands", (a, b, f"{mm:.2f} mm")) for (a, b), mm in _touching(model, declared).items())]
    for what, data in needed:
        if not any(all(re.search(rf"(?<!\w){re.escape(d)}(?!\w)", line) for d in data) for line in origin["supuestos"]):
            raise _wrong(f"`origen.supuestos` in entrenable.json does not say {what}")


def _touching(model, declared) -> dict:
    """(body, body) → the most mm they sink into each other in the declared pose, of those that MuJoCo pushes apart."""
    data, out = mj.MjData(model), {}
    for j in declared.juntas:
        data.joint(j["id"]).qpos[0] = np.radians(j["postura_grados"])
    mj.mj_forward(model, data)
    for c in data.contact[:data.ncon]:
        pair = tuple(sorted(model.body(model.geom_bodyid[g]).name for g in (c.geom1, c.geom2)))
        out[pair] = max(out.get(pair, -np.inf), -c.dist * 1000)
    return out
