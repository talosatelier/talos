"""`exportado.json` (`talos-exportado/1`): qué es lo exportado, de dónde sale, qué se supone y qué no cubre. Sin fecha ni rutas
del equipo: los mismos datos dan los mismos bytes. Lleva la huella de cada fichero de la carpeta (`ficheros`) y la suya
(`huella`, la de su texto sin ella), para saber si alguien ha tocado algo antes de sustituirla."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
from pathlib import Path

from ..comun.peticion import sha256
from ..simula import modelo as MO
from ..simula.recibo import herramientas
from . import choques, juez, paso, proyecto, robot
from .mallas import ANGULO_RAD, TOLERANCIA_MM

FORMATO = "talos-exportado/1"
NOMBRE = "exportado.json"
QUE_ES = ("A demonstration: the assembly with its shapes, to open it in a simulator. It is not a TALOS check: "
          "it carries no verdict, and what is seen in the simulator does not say that the part is good.")
DEL_GIRO = ("The turn given to everything in the assembly, about its origin, so that its gravity points to -Z (right-hand rule, like the "
            "one of a `colocacion`). To go back to the assembly's coordinate system, the same turn with the sign of the degrees changed.")
SIN_GIRO = "The assembly's own, not turned: its gravity already points to -Z."
PASO = ("The time step of `robot.xml`, which is integrated with RK4. With both, the simulation does not spin out of control or "
        "gain energy by itself, not even when the servo gives all its torque: in five robots let go from up to 40° away from "
        "the target, it was never more than 4 % above what they had (measured on 22-12-2026; with MuJoCo's default integrator, "
        "that of one of them grew sixfold). It is not damping: the oscillation does not die out by itself. RK4 costs about four "
        "times more per step. In another program the step has to be set by hand, and the integrator may be a different one.")
AL_GIRAR = ("Pairs that overlap when one joint turns through its limits, with the others at zero: one entry per run of consecutive "
            "angles. With `excluido: false`, in MuJoCo they push each other; with `excluido: true`, they do not, and they go "
            "through each other. Two bodies connected by a joint are not looked at: MuJoCo does not collide them, except with the "
            "base. It may be a real collision or the convex hull, which fills a gap: TALOS's “Fits” check measures it with the real parts.")
SUPUESTOS = [
    f"the gain of each actuator: it gives its stall torque at {MO.KP_GRADOS:g}° of error. That of the real servo depends on its settings "
    "and may be much softer: the factory one of the Dynamixel XL330, about ten times, according to its published model (BAM, by Rhoban)",
    "what TALOS's “Stands” check assumes about each mass, its center and its inertia (in `datos.masas` of its receipt)",
    "the base, fixed to the world",
    "the screws are shown with the head that TALOS's “Fits” check assumes; a countersunk one is not drawn",
    f"each load is shown as a small ball of {robot.CARGA_R_MM:g} mm, `carga.<id>`: it is a weight at a point, without a shape",
]
NO_CUBRE = [
    "damping: there is none, because no motor of this robot has in its datasheet how it moves (`actuador.dinamica`); the "
    "datasheet of the Dynamixel XL330 that comes with TALOS does, from a published measurement (BAM, by Rhoban). Without "
    "damping the motor oscillates around the target (in a knee lying flat, 0.84° peak to peak, the same in MuJoCo as in Newton, "
    "measured on 22-12-2026). Whoever simulates has to add their own, with `damping` in each `<joint>`, in a copy of this folder",
    "the inertia of the rotor and the gears of each servo (`armature`), which is set to zero: the datasheet of the motor does not give it (for the "
    "XL330 there is the same published measurement), and in a servo with a high reduction it may weigh more than the link it moves (not measured)",
    "friction, play and flexing of joints, gearboxes and parts",
    "the real collision of the parts: MuJoCo uses the convex hull of each one, "
    "which fills gaps and holes (`piezas[].envolvente_entre_solido` says how much)",
    "the pairs in `excluidos` never push each other, not even if they "
    "really collide when turning (`al_girar` says which ones and how much)",
    "what touches with several joints turned at once, or between two angles of the sweep (`al_girar.paso_grados`)",
    "screws and loads: they are seen and do not collide",
    "a base that is not fixed (a robot that walks or falls) and the ground: they are not included",
    "cables, and the free `zonas` of the datasheets",
    "other programs: this file has only been loaded with the version of MuJoCo in `herramientas`. Measured on 22-12-2026: Newton "
    "1.0.0 crashes on the CPU when it looks for collisions (`model.collide()`) if two meshes can collide, and Isaac Sim 5.1 "
    "leaves the base loose, held by a separate joint. That, and what has to be adjusted there, in trabajadores/README.md, “Export”",
]


def componer(o, conjunto: str, sin_cargas: bool, r, mallas: dict, medidas: dict, excluidos: list, al_girar: list,
             avisos: list) -> dict:
    """`o`: proyecto.Origen; `r`: robot.Robot; `medidas`: pieza → (mm³ del sólido, mm³ de su envolvente)."""
    cargas = [m for m in o.masas if m.tipo == "carga"]
    gruesas = [f"{m.pieza}: the mesh is at {m.tolerancia_mm:g} mm and not at {TOLERANCIA_MM:g}, so that MuJoCo can read it"
               for m in mallas.values() if m.tolerancia_mm != TOLERANCIA_MM]
    corto = [f"the time step is {r.paso_s:g} s, {1 / r.paso_s:.0f} steps for each second: "
             "simulating it is slow. What some servo moves is very light for its torque"] if r.paso_s < paso.CORTO_S else []
    falla = [f"TALOS's check that the motors hold the robot (“Stands”) fails: {o.recibo['mensaje']}"] if o.recibo["veredicto"] == "falla" else []
    donde = {f.malla: cu.nombre for cu in r.cuerpos.values() for f in cu.formas if f.malla is not None}
    return {
        "formato": FORMATO, "que_es": QUE_ES, "fichero": "robot.xml",
        "conjunto": {"id": conjunto, "ruta": o.ruta, "sha256": o.sha256, "nombre": o.L.c["nombre"]},
        "simula": {"ruta": o.ruta_recibo, "sha256": o.huella_recibo, **{k: o.recibo[k] for k in proyecto.TEXTOS},
                   "mjcf_sha256": o.recibo["datos"]["mjcf"]["sha256"]},
        "sistema": {"giro": r.giro, "que_es": DEL_GIRO if r.giro else SIN_GIRO},
        "paso": {"s": r.paso_s, "que_es": PASO},
        "masa_total_g": round(sum(cu.inercia[0] for cu in r.cuerpos.values()) * 1000, 6),
        "cargas": {"dentro": not sin_cargas, "masa_g": round(sum(m.masa_g for m in cargas), 6),
                   "texto": _de_las_cargas(cargas, sin_cargas),
                   "lista": [{"id": m.id, "cuerpo": m.cuerpo, "masa_g": m.masa_g} for m in cargas]},
        "piezas": [{"id": p, "cuerpo": donde[p], "malla": f"mallas/{p}.stl", "triangulos": m.triangulos,
                    "tolerancia_mm": m.tolerancia_mm, "angulo_rad": m.angulo_rad, "volumen_mm3": round(medidas[p][0], 3),
                    "envolvente_entre_solido": round(medidas[p][1] / medidas[p][0], 3)} for p, m in mallas.items()],
        "excluidos": excluidos,
        "al_girar": {"paso_grados": choques.PASO_GRADOS, "que_es": AL_GIRAR, "se_tocan": al_girar},
        "avisos": [*falla, *gruesas, *corto, *(f"MuJoCo warns: {a}" for a in avisos)],
        "comprobado": [
            "read from disk with MuJoCo and compared with the model of TALOS's “Stands” check, turned: bodies, masses, "
            f"centers, inertias, joints, actuators, gravity, options and the torque each joint asks for in {juez.POSTURAS} poses",
            "each part, against its STEP read and placed again, which is the one that was weighed: that the mesh is closed; the box, the volume "
            f"and {juez.MUESTRA} of its vertices, within its tolerance; and that it is the one OCCT gives with that tolerance and that angle",
            "each box and each cylinder, against those of its datasheet or its "
            "connection: the corners or the edges, on its surface, and the volume",
            "the pairs that do not push each other are those in `excluidos`, and with the joints at zero nothing pushes anything"],
        "malla_de_serie": {"tolerancia_mm": TOLERANCIA_MM, "angulo_rad": ANGULO_RAD},
        "herramientas": herramientas(), "supuestos": SUPUESTOS, "no_cubre": NO_CUBRE}


def _de_las_cargas(cargas: list, sin_cargas: bool) -> str:
    if not cargas:
        return "The assembly has no loads."
    gramos = ", ".join(f"{m.id} ({m.masa_g:g} g)" for m in cargas)
    if sin_cargas:
        return f"Left out: {gramos}. It weighs that much less than in TALOS's “Stands” check."
    return f"Included, as in TALOS's “Stands” check: {gramos}. They are not part of what is manufactured: to leave them out, --sin-cargas."


# ---- lo que cambia en el USD ---------------------------------------------------------------------------------------
PASO_USD = ("The time step to simulate it with. The USD carries neither the step nor the integrator: they have to be set by hand, and the "
            "step was chosen for RK4. With both, in MuJoCo, the MJCF of the same robot does not spin out of control or gain energy by "
            "itself (in five robots let go from up to 40° away from the target, it was never more than 4 % above what they had). In Newton "
            "1.0.0, `SolverMuJoCo(model, integrator=\"rk4\")`: with the default one (`implicitfast`) and this same step, a leg with three "
            "servos let go without contacts gains energy by itself, in 8 s up to 21 times what it had; and that same model, integrated by "
            "MuJoCo, ends up blowing up. With RK4 it was never more than 3 % above. PhysX (the one in Isaac Sim, and the one in Isaac Lab "
            "unless it is given Newton) is a different one: there the energy has not been measured. Measured on 22-12-2026.")
# las líneas de NO_CUBRE que en el USD se dicen de otra manera, por cómo empiezan
NO_CUBRE_USD = {
    "damping:":
        "damping: there is none, because no motor of this robot has in its datasheet how it moves (`actuador.dinamica`); the datasheet of the "
        "Dynamixel XL330 that comes with TALOS does, from a published measurement (BAM, by Rhoban). Without damping the motor oscillates around the "
        "target; with PhysX (Isaac Sim 5.1 and Isaac Lab 0.47.2) that oscillation dies out little by little, and in MuJoCo and in Newton it does "
        "not (measured on 22-12-2026). Whoever simulates has to add their own in the joint, with whatever their simulator has, and not in the "
        "`damping` of the motor: there it counts inside the maximum torque, and with the motor flat out it brakes nothing (measured in MuJoCo on "
        "23-12-2026)",
    "the real collision of the parts:":
        "the real collision of the parts: each one collides by its convex hull, which fills gaps "
        "and holes (`piezas[].envolvente_entre_solido` says how much). The simulators simplify it: "
        "Newton 1.0.0 left 64 vertices of one with 172, and it was 1.5 mm short; Isaac Sim 5.1 left 28",
    "the pairs in `excluidos`":
        "the pairs in `excluidos` never push each other, not even if they really collide when turning (`al_girar` says which ones and "
        "how much). They are written twice: from body to body, and from each shape of one that collides to each one of the other's, "
        "which is all that Newton 1.0.0 reads. Seen there on 22-12-2026 with a robot with 15 servos: with the joints at zero nothing "
        "touches. In Isaac Sim and Isaac Lab, the filters from shape to shape and the pairs not connected by a joint have not been tried",
    "other programs:":
        "the simulators: this file has only been read with the version of usd-core in `herramientas`. "
        "One like it was tried in Newton 1.0.0, Isaac Sim 5.1 and Isaac Lab 0.47.2: what to know "
        "about each one, in trabajadores/README.md, “Export”. For MuJoCo, use the MJCF, not this one",
}


def en_usd(x: dict, rutas: dict, usd_core: str) -> dict:
    """Lo de `componer`, dicho para `robot.usdc`. `rutas`: pieza → su malla dentro del USD; `usd_core`: la versión."""
    def sus_formas(pares: list) -> list:
        """Con el nombre que tienen en el USD: allí las que chocan van en `choque/`, y no lo llevan detrás."""
        return [{**p, "formas": [f.removesuffix(robot.CHOQUE) for f in p["formas"]]} for p in pares]
    return {**x, "fichero": "robot.usdc", "paso": {**x["paso"], "que_es": PASO_USD},
            "piezas": [{**p, "malla": rutas[p["id"]]} for p in x["piezas"]],
            "excluidos": sus_formas(x["excluidos"]),
            "al_girar": {**x["al_girar"], "se_tocan": sus_formas(x["al_girar"]["se_tocan"])},
            "comprobado": [
                "the same robot, written as MJCF, with MuJoCo against the model of TALOS's “Stands” check, turned: bodies, "
                f"masses, centers, inertias, joints, actuators, gravity and the torque each joint asks for in {juez.POSTURAS} "
                "poses; and each mesh, that it is the one OCCT gives with its tolerance and its angle",
                "the USD, read from disk with usd-core, against that robot: units, bodies, inertias, joints (from both sides), "
                "motors, shapes, pairs that do not collide (from body to body and from shape to shape) and gravity; that it "
                "carries nothing else, and that everything written is read: nothing switched off, undefined or in another file",
                "each mesh of the USD against its STEP read and placed again, which is the one that was "
                f"weighed: that it is closed; the box, the volume and {juez.MUESTRA} of its vertices, within "
                "its tolerance; and all of them, against those OCCT gives with that tolerance and that angle",
                "each box and each cylinder of the USD against the solid of its datasheet or of "
                "its screw, already placed: its corners or its edges on the surface, and the volume",
                "with the joints at zero nothing pushes anything, in MuJoCo"],
            "herramientas": [*x["herramientas"], {"nombre": "usd-core", "version": usd_core}],
            "no_cubre": [next((t for como, t in NO_CUBRE_USD.items() if n.startswith(como)), n) for n in x["no_cubre"]]}


# ---- y con la base suelta -------------------------------------------------------------------------------------------
# lo que cambia de cada lista, por cómo empieza la línea
SUELTA = {
    "the base, fixed to the world":
        "the base, free: nothing holds the robot. It falls if nothing moves it, "
        "and if the simulator does not add a ground, it falls without stopping",
    "a base that is not fixed":
        "the ground: it is not included, and neither is the friction of the feet with "
        "it. Whoever simulates adds them. If nothing is said, each simulator uses its own",
    "the real collision of the parts:":
        "the real collision of the parts: each one collides by its convex hull, which fills gaps and holes "
        "(`piezas[].envolvente_entre_solido` says how much), and of that hull, only by 64 vertices at most, which "
        "are the ones Newton keeps: on the outside it falls short by what `piezas[].envolvente_corta_mm` says",
    "the simulators:":
        "the simulators: this file has only been read with the version of usd-core in `herramientas`. One like it, with the "
        "base free, was tried on 23-12-2026 in Newton 1.6.1 and 1.9.0 and in Isaac Lab 3.0.0 (with Newton), on the CPU; in "
        "Isaac Sim, it was not. What to know, in trabajadores/README.md, “Export”. For MuJoCo, use the MJCF, not this one",
}
SUELTA_USD = [
    "with the base free: that no joint holds it; that the tree hangs from it and each joint, also one that goes the other way round, "
    "turns in the same direction and with the same limits as in the assembly; that the origin of each body is at its joint, and that of "
    "the base, at its center of mass; and that what collides of each mesh is vertices of its own, 64 at most, and how far it falls short",
    "the time step, also with the base free, in MuJoCo"]
PASO_SUELTO = (" With the base free, that step already takes into account that the base moves too. And when it falls, the contacts matter: "
               "RK4, with those of `SolverMuJoCo` itself, which are the default ones. With Newton's (`use_mujoco_contacts=False`) and RK4, "
               "a robot with 15 servos without damping, dropped from 20 mm, bounced more than 80 mm and ended up with more than twice the "
               "energy; with them and `implicitfast`, it did not, but there the motors need damping. Measured on 23-12-2026 in Newton 1.6.1.")
# measured in MuJoCo, with the USD read back: the four-servo biped and the three-body chain of the tests
SUELTO_SIN_AMORTIGUAR = (" That it does not gain energy holds with the base fixed. Free, a robot with some motor without damping can gain "
                         "it by itself, also with RK4 and its step: one with four servos, dropped from 20 mm with the joints 10° away from "
                         "the target, went from 134 to 691 mJ in 3 s; with two of the four damped, from 106 to 147. With the joints 2° away "
                         "or less, the first one did not gain any. The missing damping has to be added. Measured on 23-12-2026 in MuJoCo.")
SUELTO_AMORTIGUADO = (" With the base free it does not gain energy either: two robots with those numbers, with four servos and with two, gained "
                      "nothing while floating, without gravity or contacts, from up to 40° away from the target, not even at 10 ms. When "
                      "they fall to the ground from 20 mm, the impact does add some: with RK4, at most 0.3 % of what it takes to "
                      "lift them 100 mm; with `implicitfast`, 1 % at 2 ms and 5 % at 10 ms. Measured on 23-12-2026 in MuJoCo.")
DE_ENTRENAR = ("`entrenable.json`, read from disk, against the USD, the assembly and what was declared: mass, base, feet, joints (order, "
               "limits, motor and pose), that it faces +X and that, standing, both feet are on the ground and nothing goes through it")


def sin_sujetar(x: dict, base: str, prim: str, r, cortas: dict) -> dict:
    """Lo de `en_usd` (ya con_motores), con la base suelta. `r`: el robot ya suelto; `cortas`: pieza → mm que le faltan a lo que choca de ella."""
    def otra(lineas: list) -> list:
        return [next((t for como, t in SUELTA.items() if n.startswith(como)), n) for n in lineas]
    undamped = [cu.junta.dinamica is None for cu in r.cuerpos.values() if cu.junta is not None]
    energy = "" if not undamped else SUELTO_SIN_AMORTIGUAR if any(undamped) else SUELTO_AMORTIGUADO
    return {**x, "base": {"cuerpo": base, "prim": prim, "libre": True, "origen_m": [float(v) for v in r.cuerpos[base].origen]},
            "paso": {**x["paso"], "que_es": x["paso"]["que_es"] + energy + PASO_SUELTO},
            "piezas": [{**p, "envolvente_corta_mm": round(cortas[p["id"]], 4)} for p in x["piezas"]],
            "comprobado": [*x["comprobado"], *SUELTA_USD], "supuestos": otra(x["supuestos"]), "no_cubre": otra(x["no_cubre"])}


def para_entrenar(x: dict, dicho) -> dict:
    """Lo de `sin_sujetar`, con `entrenable.json` al lado. `dicho`: entrenable.Dicho."""
    sistema = {**x["sistema"], "que_es": f"{x['sistema']['que_es']} It faces +X, according to `delante` in {dicho.ruta}."}
    return {**x, "sistema": sistema, "entrenable": {"ruta": dicho.ruta, "sha256": dicho.sha256},
            "comprobado": [*x["comprobado"], DE_ENTRENAR]}


def read_back(x: dict) -> dict:
    """`x`, saying what judge_exported.py is going to compare of it. A robot with the base fixed and no motor measured says what it said
    before there was one."""
    looked_at = [t for key, t in (("motores", "`motores`"), ("base", "`base` and `piezas[].envolvente_corta_mm`"),
                                  ("entrenable", "`entrenable` and the `origen` of `entrenable.json`")) if key in x]
    if not looked_at:
        return x
    return {**x, "comprobado": [*x["comprobado"], f"this file, read back from the disk: `paso.s`, {', '.join(looked_at)}, against the datasheets, "
                                                  "the robot and what was measured of it. Nobody reads back the rest: the other numbers and "
                                                  "the sentences"]}


# ---- los motores que traen en su ficha cómo se mueven (`actuador.dinamica`) ------------------------------------------
QUE_MOTORES = ("The numbers used for each motor that has in its datasheet how it moves, seen at its output shaft. They go in the joint "
               "and are already in the file: a simulator with its own model of the motor must not add them to its own. The damping is "
               "the viscous friction plus the electric brake (kt²/R). `fuentes`: who measured them and under what conditions.")
# Medido el 23-12-2026 con los números del XL330 en todas las juntas
PASO_MEDIDO = ("The time step {donde}. With the inertia and the damping of the motors (`motores`), the simulation does "
               "not gain energy by itself: in five robots with the numbers of the XL330, let go without contacts from "
               "up to 40° away from the target, it gained none with any step up to 10 ms (measured in MuJoCo on 23-12-2026). {rk4}")
RK4_MEDIDO = {"mjcf": "`robot.xml` is integrated with RK4, which costs about four times more per step and is not "
                      "needed with those numbers: with `implicitfast` the angle strayed 0.4° at most, at 2 ms.",
              "usd": "With those numbers RK4 is not needed: Newton's default integrator (`SolverMuJoCo`) works. With PhysX "
                     "(the one in Isaac Sim, and the one in Isaac Lab unless it is given Newton) it has not been measured."}


def _y(nombres: list) -> str:
    return " and ".join(filter(None, (", ".join(nombres[:-1]), *nombres[-1:])))


def _motores(o, r) -> list:
    """Uno por junta con datos, con lo que se ha puesto y de dónde sale."""
    de = {j["id"]: j["actuador"] for j in o.L.c["juntas"]}
    out = []
    for cu in r.cuerpos.values():
        if cu.junta is None or cu.junta.dinamica is None:
            continue
        j, d, ficha = cu.junta, cu.junta.dinamica, o.L.fichas[de[cu.junta.nombre]]
        bloque = ficha["actuador"]["dinamica"]
        citadas = {x["fuente"] for x in bloque.values() if "fuente" in x}
        out.append({"junta": j.nombre, "componente": de[j.nombre], "ficha": ficha.get("nombre"),
                    "inercia_rotor_kgm2": d.inercia, "rozamiento_seco_nm": d.seco, "amortiguacion_nms_rad": d.amortigua,
                    "ganancia_nm_rad": j.par / math.radians(d.grados), "error_a_par_maximo_grados": d.grados,
                    "estados": sorted({x["estado"] for x in bloque.values() if "estado" in x}),
                    "fuentes": [{k: f[k] for k in ("titulo", "url", "sha256", "nota") if k in f}
                                for f in ficha.get("fuentes", []) if f.get("id") in citadas]})
    return out


def con_motores(x: dict, o, r, formato: str) -> dict:
    """`x` (lo de `componer`, o lo de `en_usd`), dicho para lo que se sabe de los motores de ese robot. Sin ninguno medido, el mismo."""
    motores = _motores(o, r)
    if not motores:
        return x
    sin = [cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None and cu.junta.dinamica is None]
    con = _y([m["junta"] for m in motores])
    cambios = {
        "the gain of each actuator": [
            f"the gain of {con}: the one the servo has from the factory, according to its datasheet (`motores`). If you change it in yours, "
            "change it here too", *([f"the gain of {_y(sin)}: it gives its stall torque at {MO.KP_GRADOS:g}° of error, because its datasheet does "
                                    "not say how it moves. The real one depends on its settings and may be much softer"] if sin else [])],
        "damping:": [
            f"damping of {_y(sin)}: there is none, because the datasheet of its motor does not give it, and it oscillates "
            "around the target. Whoever simulates has to add their own in the joint, and not in the motor: there it counts "
            "inside the maximum torque, and with the motor flat out it brakes nothing (measured in MuJoCo on 23-12-2026)"] if sin else [],
        "the inertia of the rotor": [
            f"the inertia of the rotor and the gears of {_y(sin)}, which "
            "is set to zero: the datasheet of its motor does not give it"] if sin else [],
        "friction, play": [
            "the friction that grows with the load, and the play and flexing of joints, gearboxes and parts"
            + (f"; and in {_y(sin)}, no friction at all" if sin else ""),
            f"whether the numbers of {con} are those of your servo: TALOS has not checked it. Who measured them and under what conditions, "
            "in `motores`; two servos of the same model are not the same, and with the servo switched off there is no electric brake"]}

    def cambiar(lineas: list) -> list:
        return [n for t in lineas for n in next((c for como, c in cambios.items() if t.startswith(como)), [t])]
    donde = {"mjcf": "of `robot.xml`", "usd": "to simulate it with, which the USD does not carry: it has to be set by hand"}[formato]
    paso_ = x["paso"] if sin else {**x["paso"], "que_es": PASO_MEDIDO.format(donde=donde, rk4=RK4_MEDIDO[formato])}
    y = {**x, "paso": paso_, "supuestos": cambiar(x["supuestos"]), "no_cubre": cambiar(x["no_cubre"]),
         "comprobado": [*x["comprobado"], "the inertia, the friction, the damping and the gain "
                                          "of each motor in `motores`, against its datasheet"]}
    return {k: v for clave, valor in y.items() for k, v in
            (((clave, valor), ("motores", {"que_es": QUE_MOTORES, "lista": motores})) if clave == "paso" else ((clave, valor),))}


# ------------------------------------------------------------------------------------------------------------------
# El fichero, y saber si la carpeta sigue como se dejó
# ------------------------------------------------------------------------------------------------------------------
def guardar(carpeta: Path, x: dict):
    """Escribe `exportado.json`, lo último de la carpeta: `x` y las huellas."""
    x = {**x, "ficheros": _ficheros(carpeta)}
    (carpeta / NOMBRE).write_bytes(_texto({**x, "huella": hashlib.sha256(_texto(x)).hexdigest()}))


def como_se_dejo(carpeta: Path) -> bool:
    """Si en la carpeta está lo que dejó `guardar`, byte a byte, y nada más."""
    try:
        datos = (carpeta / NOMBRE).read_bytes()
        x = json.loads(datos)
        huella = x.pop("huella")
        return (not carpeta.is_symlink() and huella == hashlib.sha256(_texto(x)).hexdigest()
                and datos == _texto({**x, "huella": huella}) and x["ficheros"] == _ficheros(carpeta))
    except (OSError, ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return False


def _texto(x: dict) -> bytes:
    return (json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n").encode("utf-8")


def _ficheros(carpeta: Path) -> list:
    """Ruta, bytes y sha256 de lo que hay en la carpeta, menos `exportado.json`. Lo que aquí no se escribe (un enlace, una
    carpeta vacía), solo con su ruta."""
    def no_se_lee(e):
        raise e
    out = []
    for donde, carpetas, nombres in os.walk(carpeta, onerror=no_se_lee):
        rutas = [Path(donde, n) for n in (*nombres, *carpetas)]
        for f in rutas or [Path(donde)]:
            modo, ruta = f.lstat().st_mode, f.relative_to(carpeta).as_posix()
            if stat.S_ISREG(modo) and ruta != NOMBRE:
                huella, n = sha256(f)
                out.append({"ruta": ruta, "bytes": n, "sha256": huella})
            elif not rutas or not (stat.S_ISREG(modo) or stat.S_ISDIR(modo)):
                out.append({"ruta": ruta})
    return sorted(out, key=lambda f: f["ruta"])
