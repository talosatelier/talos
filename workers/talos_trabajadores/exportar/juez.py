"""El juez de cada exportación: lee `robot.xml` del disco con MuJoCo y lo compara con lo que tiene que ser, sin mirar cómo se
escribió. De `model.xml` (el de `simula`, compilado), con el giro que se publica: cuerpos, juntas, actuadores, masas, centros,
inercias, gravedad, opciones y el par que pide cada junta en varias posturas. De la ficha de cada motor, si trae cómo se mueve, su
inercia, sus rozamientos y su ganancia, que `model.xml` no lleva. De OCCT, dónde está cada forma y cuánto ocupa: lee
y coloca él cada sólido, mira que sea el que pesó `medir` y vuelve a sacar su malla. Y por su cuenta, qué pares no se tienen que
empujar y a qué ritmo oscila el robot.

Sin las cargas, lo que falta en cada cuerpo tiene que ser justo la masa puntual de las suyas. Lo que no cuadra → Fallo.

No ve un fallo de lo que también usa: cómo `simula` y `encaja` leen el conjunto (qué mueve cada junta, la cabeza supuesta de cada
tornillo), `comun.ficha.colocar` en una forma de ficha, ni MuJoCo y OCCT. Tampoco mira cuánto se aparta cada malla de su sólido
más allá de lo que OCCT promete, el rozamiento y lo blando de cada contacto, los colores, los textos de `export.json`, ni
cómo lo entiende otro simulador."""

from __future__ import annotations

import copy
import re
from dataclasses import replace

import mujoco as mj
import numpy as np
import trimesh
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from scipy.linalg import eigh
from scipy.spatial import cKDTree

from ..comun.codigos import Parada
from ..comun.demostracion import Fallo
from ..comun.ficha import _solido_de_forma, colocar
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..simula import modelo as MO
from . import choques
from .robot import CHOQUE

# Medido el 22-12-2026 en una rodilla y una pata, giradas 90° y con y sin cargas: lo más que se aparta algo es 9e-15 en una
# inercia y 5e-16 en lo demás.
RELATIVA = 1e-9                    # masas e inercias, sobre las del cuerpo; ejes, gravedad y pares
CENTRO_M = 1e-9                    # centros de masas y puntos de las juntas
POSTURAS = 7                       # en las que se compara el par de cada junta
FORMA_MM = 1e-4                    # una caja o un cilindro se escriben exactos, y el volumen de OCCT se redondea a 1e-6
MUESTRA = 200                      # vértices de cada malla que se miden contra la superficie de su sólido
# El sólido, contra lo que dijo `medir` del mismo fichero sin colocar, que lo redondea a 1e-6
PESADO_MM = 1e-5                   # su centro, su radio de giro y su volumen sobre su área
OPCIONES = ("timestep", "gravity", "integrator")       # las de <option> que no son las de serie, y se miran aparte
# El paso se elige para que la frecuencia por él no pase de 1 (paso.py); aquí se busca en otras posturas, y puede salir algo
# mayor. Con RK4 se descontrola en 2,8
RITMO_POR_PASO = 1.25
ESQUINAS = np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], dtype=float)
# ocho puntos en el borde de cada tapa de un cilindro de radio 1 y medio largo 1
BORDES = np.array([(np.cos(a), np.sin(a), z) for z in (-1, 1) for a in np.arange(8) * np.pi / 4])


def _mal(que: str) -> Fallo:
    return Fallo("mismatch", f"What was exported does not match “Stands”: {que}. No export "
                              "was saved; it is a fault in TALOS, not in the assembly.")


def _matriz(quat) -> np.ndarray:
    m = np.zeros(9)
    mj.mju_quat2Mat(m, np.asarray(quat, dtype=float))
    return m.reshape(3, 3)


def matriz_del_giro(giro: dict | None) -> np.ndarray:
    """Del sistema del conjunto al de lo exportado, hecha con MuJoCo y no como quien lo giró (`masas.rotacion`)."""
    q = np.array([1.0, 0, 0, 0])
    if giro is not None:
        mj.mju_axisAngle2Quat(q, np.asarray(giro["axis"], dtype=float), np.radians(giro["degrees"]))
    return _matriz(q)


def _cuerpos(modelo) -> dict:
    """nombre → (padre, kg, centro m, tensor en los ejes del cuerpo)."""
    out = {}
    for b in range(1, modelo.nbody):
        R = _matriz(modelo.body_iquat[b])
        out[modelo.body(b).name] = (modelo.body(modelo.body_parentid[b]).name, float(modelo.body_mass[b]),
                                    modelo.body_ipos[b].copy(), R @ np.diag(modelo.body_inertia[b]) @ R.T)
    return out


def _sin_puntos(kg: float, c, i, puntos: list) -> tuple:
    """Un cuerpo sin unas masas puntuales [(kg, punto m)] que llevaba."""
    def steiner(m, d):
        return m * (d @ d * np.eye(3) - np.outer(d, d))
    if not puntos:
        return kg, c, i
    resto = kg - sum(m for m, _ in puntos)
    centro = (kg * c - sum(m * p for m, p in puntos)) / resto
    return resto, centro, (i + steiner(kg, c) - sum(steiner(m, p) for m, p in puntos) - steiner(resto, centro))


def motores(L) -> dict:
    """junta → {campo del modelo de MuJoCo: lo que tiene que valer} de cada motor que trae en su ficha cómo se mueve. Sacado aquí de
    la ficha, sin mirar cómo lo hace quien escribe (`robot.dinamica_de`)."""
    out = {}
    for j in L.c["joints"]:
        d = L.fichas[j["actuator"]]["actuator"].get("dynamics")
        if d is not None:
            inercia, seco, viscoso, kt, ohmios, grados = (float(d[campo]["value"]) for campo in (
                "rotor_inertia_kgm2", "dry_friction_nm", "viscous_friction_nms_rad", "kt_nm_a", "resistance_ohm",
                "error_at_max_torque_deg"))
            out[j["id"]] = {"dof_armature": inercia, "dof_frictionloss": seco, "dof_damping": viscoso + kt * kt / ohmios,
                            "kp": L.bloqueos[j["id"]]["torque"] * 180 / np.pi / grados}
    return out


def _con_motores(modelo, suyos: dict) -> dict:
    """campo → (lo que tiene que valer en todo el modelo, el margen de cada número): lo de `model.xml`, exacto, menos lo de los
    `motores`, que tiene que ser lo de su ficha."""
    campos = ("dof_armature", "dof_frictionloss", "dof_damping", "actuator_gainprm", "actuator_biasprm")
    out = {c: (getattr(modelo, c).copy(), np.zeros_like(getattr(modelo, c))) for c in campos}
    for junta, x in suyos.items():
        dof, i = modelo.joint(junta).dofadr[0], modelo.actuator(junta).id
        for campo, donde, vale in (*((c, dof, x[c]) for c in campos[:3]), ("actuator_gainprm", (i, 0), x["kp"]),
                                   ("actuator_biasprm", (i, 1), -x["kp"])):
            out[campo][0][donde], out[campo][1][donde] = vale, RELATIVA * abs(vale)
    return out


def como_simula(robot, modelo, giro, quitadas: list, suyos: dict):
    """`robot` (lo exportado) contra `modelo` (model.xml) girado por la matriz `giro`. `quitadas`: [(cuerpo, kg, punto m)] de
    las cargas que se han dejado fuera. `suyos`: lo de `motores`."""
    a, b = _cuerpos(robot), _cuerpos(modelo)
    if [(n, x[0]) for n, x in a.items()] != [(n, x[0]) for n, x in b.items()]:
        raise _mal("the bodies are not the same, or they do not hang the same way")
    for n, (_, kg, c, i) in b.items():
        kg0 = kg
        kg, c, i = _sin_puntos(kg, c, i, [(m, p) for cuerpo, m, p in quitadas if cuerpo == n])
        c, i = giro @ c, giro @ i @ giro.T
        _, kg1, c1, i1 = a[n]
        if abs(kg1 - kg) > RELATIVA * kg0:
            raise _mal(f"{n} weighs {kg1 * 1000:.6g} g and has to weigh {kg * 1000:.6g} g")
        if np.abs(c1 - c).max() > CENTRO_M:
            raise _mal(f"the center of mass of {n} is off by {np.abs(c1 - c).max() * 1000:.3g} mm")
        if np.abs(i1 - i).max() > RELATIVA * max(np.trace(b[n][3]), kg0 * 1e-6):
            raise _mal(f"the inertia of {n} is not its own")
    de_la_ficha = _con_motores(modelo, suyos)
    for que, nombres, campos in (
            ("the joints", lambda m: [(m.joint(j).name, m.body(m.jnt_bodyid[j]).name) for j in range(m.njnt)],
             ("jnt_type", "jnt_range", "jnt_limited", "dof_damping", "dof_armature", "dof_frictionloss")),
            ("the actuators", lambda m: [(m.actuator(i).name, m.joint(m.actuator_trnid[i, 0]).name) for i in range(m.nu)],
             ("actuator_trntype", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange", "actuator_ctrlrange",
              "actuator_gear"))):
        if nombres(robot) != nombres(modelo):
            raise _mal(f"{que} do not match")
        for campo in campos:
            es, margen = de_la_ficha.get(campo, (getattr(modelo, campo), None))
            hay = getattr(robot, campo)
            if not (np.array_equal(hay, es) if margen is None else (np.abs(hay - es) <= margen).all()):
                raise _mal(f"{que} differ ({campo})")
    for j in range(modelo.njnt):
        # MuJoCo entiende unos límites [0, 0] como ninguno, y en model.xml le pasa lo mismo
        if not robot.jnt_limited[j]:
            raise _mal(f"joint {modelo.joint(j).name} has no limits")
        if np.abs(robot.jnt_pos[j] - giro @ modelo.jnt_pos[j]).max() > CENTRO_M:
            raise _mal(f"joint {modelo.joint(j).name} does not go through its point")
        if np.abs(robot.jnt_axis[j] - giro @ modelo.jnt_axis[j]).max() > RELATIVA:
            raise _mal(f"joint {modelo.joint(j).name} does not turn about its axis")
    for i, (j, _) in enumerate(robot.actuator_trnid):
        if not (robot.jnt_actfrclimited[j] and np.array_equal(robot.jnt_actfrcrange[j], robot.actuator_forcerange[i])):
            raise _mal(f"joint {robot.joint(j).name} does not carry the maximum torque of its actuator")
        if not robot.actuator_ctrllimited[i]:
            raise _mal(f"the target of {robot.joint(j).name} has no limits")
    if robot.body_pos.any() or (robot.body_quat != [1, 0, 0, 0]).any():
        raise _mal("some body does not have everyone's coordinate system")
    if robot.opt.gravity[:2].any() or abs(robot.opt.gravity[2] + MO.G0) > RELATIVA * MO.G0:
        raise _mal("gravity does not point to -Z")
    if np.abs(robot.opt.gravity - giro @ modelo.opt.gravity).max() > RELATIVA * MO.G0:
        raise _mal("the turn does not take the gravity of the assembly to -Z")
    if robot.opt.integrator != mj.mjtIntegrator.mjINT_RK4:
        raise _mal("it is not integrated with RK4")
    for x in dir(robot.opt):
        if not x.startswith("_") and x not in OPCIONES and not np.array_equal(getattr(robot.opt, x), getattr(modelo.opt, x)):
            raise _mal(f"something in <option> is changed or switched off ({x})")
    for q in _posturas(modelo):
        pide, tiene = pares(robot, q), pares(modelo, q, quitadas)
        # sobre lo que piden con las cargas; con todas en equilibrio (ejes verticales), sobre 1 mN·m
        if np.abs(pide - tiene).max(initial=0) > RELATIVA * max(1e-3, np.abs(pares(modelo, q)).max(initial=0)):
            raise _mal("the joints do not ask for the same torque")


def _posturas(modelo) -> list:
    """POSTURAS repartidas por los límites, con cada junta por su lado."""
    lo, hi = modelo.jnt_range.T
    return [lo + (hi - lo) * np.array([(k * (j + 1) + j) % POSTURAS for j in range(modelo.njnt)]) / (POSTURAS - 1)
            for k in range(POSTURAS)]


def pares(modelo, q, quitadas: list = ()) -> np.ndarray:
    """N·m que pide cada junta para aguantar quieta en la postura `q` (rad), sin contactos ni topes, y sin esas cargas."""
    antes, datos = modelo.opt.disableflags, mj.MjData(modelo)
    modelo.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_CONSTRAINT)
    try:
        datos.qpos[:] = q
        mj.mj_inverse(modelo, datos)
        out = datos.qfrc_inverse.copy()
        for cuerpo, kg, p in quitadas:
            b = modelo.body(cuerpo).id
            mj.mj_applyFT(modelo, datos, kg * modelo.opt.gravity, np.zeros(3),
                          datos.xpos[b] + datos.xmat[b].reshape(3, 3) @ p, b, out)
        return out
    finally:
        modelo.opt.disableflags = antes


def piezas(o, mallas: dict) -> dict:
    """Las mallas (pieza → mallas.Malla), cada una con el sólido que se lee y se coloca aquí. Tiene que ser el que pesó `medir`, de
    donde `simula` saca la masa de esa pieza: mismo volumen, mismo centro en el conjunto y mismos momentos."""
    masas, out = {m.id: m for m in o.masas if m.tipo == "part"}, {}
    for p in o.L.c["parts"]:
        solido = colocar(E._leer_step(o.S, o.solidos[K.normal(p["solid"])], p["solid"]), p["placement"])
        hay, m, volumen = o.S.medidas(solido), masas[p["id"]], o.L.medidas[p["id"]][0]["volume_mm3"]
        if (abs(hay["volume_mm3"] - volumen) > PESADO_MM * hay["area_mm2"]
                or np.abs(hay["center_mm"] - m.centro_mm).max() > PESADO_MM
                or np.abs(hay["inertia_per_mass_mm2"] - m.inercia_g_mm2 / m.masa_g).max() > PESADO_MM * np.sqrt(np.trace(hay["inertia_per_mass_mm2"]))):
            raise _mal(f"{p['id']} is not the solid that was weighed, or it is not in its place")
        out[p["id"]] = replace(mallas[p["id"]], solido=solido)
    return out


def solidos(G, L, mallas: dict) -> dict:
    """nombre de forma → (cuerpo, sólido de OCCT en el conjunto, tolerancia de su malla o None, si choca): lo que tiene que
    haber."""
    out = {p["id"]: (L.cuerpo(p["id"]), mallas[p["id"]].solido, mallas[p["id"]].tolerancia_mm, True) for p in L.c["parts"]}
    for comp in L.c.get("components", []):
        for i, f in enumerate(L.fichas[comp["id"]]["shapes"]):
            out[f"{comp['id']}.{f['component_part']}.{i}"] = (L.cuerpo(f"{comp['id']}.{f['component_part']}"),
                                                     colocar(_solido_de_forma(f), comp["placement"]), None, True)
    for u in L.c.get("connections", []):
        d, largo = K.designacion(u["screw"]["designation"])
        cabeza, vastago, _ = G.tornillo(d, largo, u["position_mm"], u["axis"], *E._cabeza(u, d)[1:])
        for parte, solido in (("head", cabeza), ("shank", vastago)):
            if solido is not None:
                out[f"{u['id']}.{parte}"] = (L.cuerpo(u["id"]), solido, None, False)
    return out


def en_su_sitio(S, robot, giro, esperado: dict, cargas: list):
    """Cada forma de `robot`, deshecho el giro, en su cuerpo y donde y como dice OCCT (`esperado`, el de `solidos`); chocan las
    piezas y las de las fichas, y nada más. `cargas`: [(id, cuerpo, punto m)] de las que se ven; puede haber dos con el mismo id."""
    datos = mj.MjData(robot)
    mj.mj_kinematics(robot, datos)
    nombres = [robot.geom(g).name for g in range(robot.ngeom)]
    suyos, faltan = {*esperado, *(n + CHOQUE for n, x in esperado.items() if x[3])}, list(cargas)
    if not suyos <= set(nombres) or len(nombres) != len(suyos) + len(cargas):
        raise _mal("some shape is missing, or there is one too many")
    medidas = {n: S.medidas(x[1]) for n, x in esperado.items()}
    for g, nombre in enumerate(nombres):
        cuerpo = robot.body(robot.geom_bodyid[g]).name
        n = nombre if nombre in esperado else nombre.removesuffix(CHOQUE)
        choca = nombre in suyos and n != nombre
        if (robot.geom_contype[g], robot.geom_conaffinity[g]) != ((1, 1) if choca else (0, 0)):
            raise _mal(f"{nombre} {'does not collide' if choca else 'collides'}")
        centro, R = giro.T @ datos.geom_xpos[g], giro.T @ datos.geom_xmat[g].reshape(3, 3)      # en el conjunto
        if nombre not in suyos:
            es = [i for i, (k, en, p) in enumerate(faltan) if re.fullmatch(rf"payload\.{k}(\.\d+)?", nombre) and en == cuerpo
                  and np.abs(centro - p).max() <= CENTRO_M]
            if not es:
                raise _mal(f"{nombre} is not in its place")
            del faltan[es[0]]
            continue
        if cuerpo != esperado[n][0]:
            raise _mal(f"{nombre} does not go in {esperado[n][0]}")
        if esperado[n][2] is not None:
            _malla(S, robot, g, centro, R, nombre, esperado[n], medidas[n])
        else:
            _primitiva(S, robot, g, centro, R, nombre, esperado[n][1], medidas[n])


def _cierra(caras: np.ndarray) -> bool:
    """Si cada arista a → b de una cara es b → a de otra. OCCT las da así; con caras de menos, el volumen, que se mide a su
    tolerancia, puede no notarlo."""
    aristas = caras[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2).astype(np.int64)
    n = int(caras.max()) + 1
    return np.array_equal(np.sort(aristas @ [n, 1]), np.sort(aristas @ [1, n]))


def _malla(S, robot, g: int, centro, R, nombre: str, esperado: tuple, med: dict):
    if robot.geom_type[g] != mj.mjtGeom.mjGEOM_MESH:
        raise _mal(f"{nombre} is not a mesh")
    v, caras = _puntos(robot, g, centro, R)
    if not _cierra(caras):
        raise _mal(f"the mesh of {nombre} is not closed")
    malla = trimesh.Trimesh(v, caras, process=False)
    try:
        S.comparar_malla(esperado[1], med, malla, esperado[2], MUESTRA)
    except Parada as p:
        raise _mal(f"the mesh of {nombre} is not that of its part: {p.valores['reason']}") from None


def _puntos(robot, g: int, centro, R) -> tuple:
    """(vértices en mm, caras) de la malla de la forma `g`, puesta en `centro` con los ejes `R`."""
    k = robot.geom_dataid[g]
    v = robot.mesh_vert[robot.mesh_vertadr[k]:][:robot.mesh_vertnum[k]].astype(float)
    return (v @ R.T + centro) * 1000, robot.mesh_face[robot.mesh_faceadr[k]:][:robot.mesh_facenum[k]]


def _primitiva(S, robot, g: int, centro, R, nombre: str, solido, med: dict):
    """Una caja o un cilindro, contra el sólido de su ficha o de su unión: las esquinas, o los dos bordes, en su superficie, y el
    mismo volumen. Dentro de él y con su volumen, es él. La caja que lo envuelve no basta: es también la de su espejo."""
    x = robot.geom_size[g] * 1000
    if robot.geom_type[g] == mj.mjtGeom.mjGEOM_BOX:
        volumen, puntos = 8 * x.prod(), ESQUINAS * x
    elif robot.geom_type[g] == mj.mjtGeom.mjGEOM_CYLINDER:
        volumen, puntos = 2 * np.pi * x[0] ** 2 * x[1], BORDES * x[[0, 0, 1]]
    else:
        raise _mal(f"{nombre} is neither a box nor a cylinder")
    lejos = _a_la_superficie(S, solido, puntos @ R.T + centro * 1000)
    if lejos > FORMA_MM or abs(volumen - med["volume_mm3"]) > FORMA_MM * med["area_mm2"]:
        raise _mal(f"{nombre} is not where or how its datasheet or its connection says (it is off by "
                   f"{lejos:.3g} mm; it takes up {volumen:.6g} mm³ and it should be {med['volume_mm3']:.6g})")


def _a_la_superficie(S, solido, puntos) -> float:
    """Lo más que se aparta uno de los puntos (mm) de la superficie de `solido`, por dentro o por fuera."""
    dist, lejos = BRepExtrema_DistShapeShape(), 0.0
    dist.LoadS1(S._caras(solido))                                  # sin interior: dentro del sólido no es estar en él
    for p in puntos:
        dist.LoadS2(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex())
        if not dist.Perform():
            raise RuntimeError("OCCT did not measure the distance from a point to a solid")
        lejos = max(lejos, dist.Value())
    return lejos


def como_se_mallo(S, robot, piezas: dict, giro: dict | None):
    """Cada malla es la que da OCCT con la tolerancia y el ángulo que se publican (`es_la_de_occt`)."""
    datos = mj.MjData(robot)
    mj.mj_kinematics(robot, datos)
    for n, m in piezas.items():
        g = robot.geom(n).id
        es_la_de_occt(S, m, giro, *_puntos(robot, g, datos.geom_xpos[g], datos.geom_xmat[g].reshape(3, 3)))


def es_la_de_occt(S, m, giro: dict | None, hay: np.ndarray, caras: np.ndarray):
    """Vuelve a mallar el sólido de `m` (mallas.Malla, de `piezas`), y salen los mismos vértices que `hay` (mm, en lo exportado):
    todos, en los dos sentidos. Se gira antes, como al escribirla: OCCT reparte los puntos en los ejes que le dan."""
    solido = m.solido if giro is None else colocar(m.solido, {"position_mm": [0, 0, 0], "rotation": giro})
    toca = _nodos(S, solido, m.tolerancia_mm, m.angulo_rad)
    lejos = max(cKDTree(a).query(b)[0].max() for a, b in ((toca, hay), (hay, toca)))
    if len(caras) != m.triangulos or lejos > 1e-5 + 1e-6 * np.abs(toca).max():
        raise _mal(f"the mesh of {m.pieza} is not the one OCCT gives at {m.tolerancia_mm:g} "
                   f"mm and {m.angulo_rad:g} rad (it is off by {lejos:.3g} mm)")


def _nodos(S, solido, tolerancia: float, angulo: float) -> np.ndarray:
    """Los vértices (mm) de la malla de OCCT de un sólido que aún no tiene ninguna."""
    BRepMesh_IncrementalMesh(solido, tolerancia, False, angulo, False)
    out = []
    for cara in S._todas(solido, TopAbs_FACE):
        sitio = TopLoc_Location()
        t = BRep_Tool.Triangulation_s(TopoDS.Face_s(cara), sitio)
        for i in range(1, t.NbNodes() + 1):
            p = t.Node(i).Transformed(sitio.Transformation())
            out.append((p.X(), p.Y(), p.Z()))
    return np.array(out)


def _pares(modelo) -> set:
    """Los <exclude> del modelo, como {frozenset de dos cuerpos}. MuJoCo guarda cada uno en un entero: 16 bits por cuerpo."""
    return {frozenset(modelo.body(int(b)).name for b in (s >> 16, s & 0xFFFF)) for s in modelo.exclude_signature}


def no_se_empujan(robot, L, excluidos: list):
    """Los <exclude> son los que tienen que ser (los que une una junta y, sin excluir nada, los que se tocan montados) y los que se
    publican."""
    suelto = copy.copy(robot)
    suelto.exclude_signature[:] = 0
    son = {frozenset((cu.padre, cu.nombre)) for cu in L.cuerpos.values() if cu.junta is not None}
    son |= {frozenset(par) for par in choques.montado(suelto, con_padres=True)}
    if not _pares(robot) == son == {frozenset(par) for par in excluidos}:
        raise _mal("the pairs that do not push each other are not the ones they have to be")


def _ritmo(robot) -> float:
    """La mayor frecuencia propia (rad/s) de los servos con lo que mueven, o el mayor ritmo (1/s) con que se frenan si es más, en
    posturas repartidas por los límites."""
    rigidez, mayor, frena = np.zeros((robot.nv, robot.nv)), 0.0, 0.0
    for i, (j, _) in enumerate(robot.actuator_trnid):
        rigidez[robot.jnt_dofadr[j], robot.jnt_dofadr[j]] = -robot.actuator_biasprm[i, 1]
    giran = robot.jnt_type == mj.mjtJoint.mjJNT_HINGE               # la de una base suelta no tiene límites
    (lo, hi), donde = robot.jnt_range[giran].T, robot.jnt_qposadr[giran]
    datos, masas = mj.MjData(robot), np.zeros_like(rigidez)
    for q in [np.zeros(len(donde)), *(p[giran] for p in _posturas(robot)),
              *np.random.default_rng(1).uniform(lo, hi, (200, len(donde)))]:
        datos.qpos[donde] = q
        mj.mj_fwdPosition(robot, datos)
        mj.mj_fullM(robot, datos, masas)
        mayor = max(mayor, eigh(rigidez, masas, eigvals_only=True)[-1])
        frena = max(frena, eigh(np.diag(robot.dof_damping), masas, eigvals_only=True)[-1])
    return float(max(np.sqrt(mayor), frena))


def ritmo_suelto(camino, paso_s: float):
    """Para si `paso_s` es largo para el robot de `camino` con la base sin sujetar: se mueve también, y oscila más deprisa."""
    espec = mj.MjSpec.from_file(str(camino))
    espec.worldbody.first_body().add_freejoint()
    robot = espec.compile()
    if paso_s * _ritmo(robot) > RITMO_POR_PASO:
        raise _mal(f"with the base free, the time step, {paso_s:g} s, is long for how fast it oscillates")


def juzgar(camino, o, mallas: dict, giro: dict | None, sin_cargas: bool, excluidos: list):
    """El modelo de `camino`, si es lo que tiene que ser. `o`: proyecto.Origen; `mallas`: pieza → mallas.Malla; `giro` y
    `excluidos` ([(cuerpo, cuerpo)]): los que se publican."""
    robot, R = choques.cargar(camino), matriz_del_giro(giro)
    cargas = [m for m in o.masas if m.tipo == "payload"]
    como_simula(robot, MO.cargar(o.xml), R,
                [(m.cuerpo, m.masa_g / 1000, m.centro_mm / 1000) for m in cargas] if sin_cargas else [], motores(o.L))
    suyas = piezas(o, mallas)
    en_su_sitio(o.S, robot, R, solidos(o.G, o.L, suyas),
                [] if sin_cargas else [(m.id, m.cuerpo, m.centro_mm / 1000) for m in cargas])
    como_se_mallo(o.S, robot, suyas, giro)
    no_se_empujan(robot, o.L, excluidos)
    tocan = choques.montado(robot)
    if tocan:
        raise _mal(f"assembled, {' and '.join(next(iter(tocan)))} push each other")
    if robot.opt.timestep * _ritmo(robot) > RITMO_POR_PASO:
        raise _mal(f"the time step, {robot.opt.timestep:g} s, is long for how fast it oscillates")
    return robot
