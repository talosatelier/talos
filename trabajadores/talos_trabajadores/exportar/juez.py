"""El juez de cada exportación: lee `robot.xml` del disco con MuJoCo y lo compara con lo que tiene que ser, sin mirar cómo se
escribió. De `modelo.xml` (el de `simula`, compilado): cuerpos, juntas, actuadores, masas, centros e inercias, y la gravedad
vista desde la base. De OCCT, con cada sólido ya colocado en el conjunto: dónde está cada forma y cuánto ocupa.

Sin las cargas, lo que falta en cada cuerpo tiene que ser justo la masa puntual de las suyas. Lo que no cuadra → Fallo."""

from __future__ import annotations

import mujoco as mj
import numpy as np
import trimesh

from ..comun.codigos import Parada
from ..comun.demostracion import Fallo
from ..comun.ficha import _solido_de_forma, colocar
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..simula import modelo as MO
from . import choques
from .mjcf import CHOQUE

# Los dos modelos los compila MuJoCo de los mismos textos: solo cambia lo que redondea al sacar los ejes de la inercia y, sin
# las cargas, al restarlas. Lo mayor que se ha visto está muy por debajo (trabajadores/README.md).
RELATIVA = 1e-9                    # masas e inercias, sobre las del cuerpo
CENTRO_M = 1e-9
# Una caja o un cilindro se escriben exactos: OCCT da su caja con 1e-7 mm de más y los puntos se redondean a 1e-6
FORMA_MM = 1e-4
MUESTRA = 200                      # vértices de cada malla que se miden contra la superficie de su sólido


def _mal(que: str) -> Fallo:
    return Fallo("no_cuadra", f"Lo exportado no es lo de «Se sostiene»: {que}. No se deja nada; es un fallo de TALOS, no "
                              "del conjunto.")


def _matriz(quat) -> np.ndarray:
    m = np.zeros(9)
    mj.mju_quat2Mat(m, np.asarray(quat, dtype=float))
    return m.reshape(3, 3)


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


def como_simula(robot, modelo, quitadas: list):
    """`robot` (lo exportado) contra `modelo` (modelo.xml). `quitadas`: [(cuerpo, kg, punto m)] de las cargas que se han dejado
    fuera."""
    a, b = _cuerpos(robot), _cuerpos(modelo)
    if [(n, x[0]) for n, x in a.items()] != [(n, x[0]) for n, x in b.items()]:
        raise _mal("los cuerpos no son los mismos o no cuelgan igual")
    for n, (_, kg, c, i) in b.items():
        kg0 = kg
        kg, c, i = _sin_puntos(kg, c, i, [(m, p) for cuerpo, m, p in quitadas if cuerpo == n])
        _, kg1, c1, i1 = a[n]
        if abs(kg1 - kg) > RELATIVA * kg0:
            raise _mal(f"{n} pesa {kg1 * 1000:.6g} g y tiene que pesar {kg * 1000:.6g} g")
        if np.abs(c1 - c).max() > CENTRO_M:
            raise _mal(f"el centro de masas de {n} se aparta {np.abs(c1 - c).max() * 1000:.3g} mm")
        if np.abs(i1 - i).max() > RELATIVA * max(np.trace(b[n][3]), kg0 * 1e-6):
            raise _mal(f"la inercia de {n} no es la suya")
    for que, nombres, campos in (
            ("las juntas", lambda m: [(m.joint(j).name, m.body(m.jnt_bodyid[j]).name) for j in range(m.njnt)],
             ("jnt_type", "jnt_pos", "jnt_axis", "jnt_range", "jnt_limited", "dof_damping", "dof_armature",
              "dof_frictionloss")),
            ("los actuadores", lambda m: [(m.actuator(i).name, m.joint(m.actuator_trnid[i, 0]).name) for i in range(m.nu)],
             ("actuator_trntype", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange", "actuator_ctrlrange",
              "actuator_gear"))):
        if nombres(robot) != nombres(modelo):
            raise _mal(f"{que} no son los mismos")
        for campo in campos:
            if not np.array_equal(getattr(robot, campo), getattr(modelo, campo)):
                raise _mal(f"{que} cambian ({campo})")
    if not (np.array_equal(robot.body_pos, modelo.body_pos) and np.array_equal(robot.body_quat[2:], modelo.body_quat[2:])):
        raise _mal("los sistemas de los cuerpos no son los mismos")
    g, base = MO.G0, _matriz(robot.body_quat[1])
    if np.abs(robot.opt.gravity - [0, 0, -g]).max() > 1e-12 * g:
        raise _mal("la gravedad no va hacia -Z")
    if np.abs(base.T @ robot.opt.gravity - modelo.opt.gravity).max() > 1e-9 * g:
        raise _mal("la gravedad, vista desde la base, no es la del conjunto")


def solidos(G, L, mallas: dict) -> dict:
    """nombre de forma → (cuerpo, sólido de OCCT en el conjunto, tolerancia de su malla o None): lo que tiene que haber."""
    out = {p["id"]: (L.cuerpo(p["id"]), mallas[p["id"]].solido, mallas[p["id"]].tolerancia_mm) for p in L.c["piezas"]}
    for comp in L.c.get("componentes", []):
        for i, f in enumerate(L.fichas[comp["id"]]["formas"]):
            out[f"{comp['id']}.{f['parte']}.{i}"] = (L.cuerpo(f"{comp['id']}.{f['parte']}"),
                                                     colocar(_solido_de_forma(f), comp["colocacion"]), None)
    for u in L.c.get("uniones", []):
        d, largo = K.designacion(u["tornillo"]["designacion"])
        cabeza, vastago, _ = G.tornillo(d, largo, u["posicion_mm"], u["eje"], *E._cabeza(u, d)[1:])
        for parte, solido in (("cabeza", cabeza), ("vastago", vastago)):
            if solido is not None:
                out[f"{u['id']}.{parte}"] = (L.cuerpo(u["id"]), solido, None)
    return out


def en_su_sitio(S, robot, esperado: dict, cargas: dict, chocan: set):
    """Cada forma de `robot`, en su cuerpo y donde y como dice OCCT. `cargas`: nombre → (cuerpo, punto m) de las que se ven;
    `chocan`: los nombres de las formas que además chocan."""
    datos = mj.MjData(robot)
    mj.mj_kinematics(robot, datos)
    base = _matriz(robot.body_quat[1])
    nombres = [robot.geom(g).name for g in range(robot.ngeom)]
    if sorted(nombres) != sorted([*esperado, *cargas, *(n + CHOQUE for n in chocan)]):
        raise _mal("no están todas las formas, o sobra alguna")
    medidas = {n: S.medidas(solido) for n, (_, solido, _) in esperado.items()}
    for g, nombre in enumerate(nombres):
        choca = nombre.endswith(CHOQUE)
        n = nombre.removesuffix(CHOQUE)
        cuerpo = (cargas if n in cargas else esperado)[n][0]
        if robot.body(robot.geom_bodyid[g]).name != cuerpo:
            raise _mal(f"{nombre} no va en {cuerpo}")
        if (robot.geom_contype[g], robot.geom_conaffinity[g]) != ((1, 1) if choca else (0, 0)):
            raise _mal(f"{nombre} {'no choca' if choca else 'choca'}")
        centro, R = base.T @ datos.geom_xpos[g], base.T @ datos.geom_xmat[g].reshape(3, 3)      # en el conjunto
        if n in cargas:
            if np.abs(centro - cargas[n][1]).max() > CENTRO_M:
                raise _mal(f"la carga {n} no está en su sitio")
        elif esperado[n][2] is not None:
            _malla(S, robot, g, centro, R, nombre, esperado[n], medidas[n])
        else:
            _primitiva(robot, g, centro, R, nombre, medidas[n])


def _malla(S, robot, g: int, centro, R, nombre: str, esperado: tuple, med: dict):
    if robot.geom_type[g] != mj.mjtGeom.mjGEOM_MESH:
        raise _mal(f"{nombre} no es una malla")
    k = robot.geom_dataid[g]
    v = robot.mesh_vert[robot.mesh_vertadr[k]:][:robot.mesh_vertnum[k]].astype(float)
    caras = robot.mesh_face[robot.mesh_faceadr[k]:][:robot.mesh_facenum[k]]
    malla = trimesh.Trimesh((v @ R.T + centro) * 1000, caras, process=False)
    try:
        S.comparar_malla(esperado[1], med, malla, esperado[2], MUESTRA)
    except Parada as p:
        raise _mal(f"la malla de {nombre} no es la de su pieza: {p.valores['motivo']}") from None


def _primitiva(robot, g: int, centro, R, nombre: str, med: dict):
    x = robot.geom_size[g] * 1000
    if robot.geom_type[g] == mj.mjtGeom.mjGEOM_BOX:
        volumen, medio = 8 * x.prod(), np.abs(R) @ x
    elif robot.geom_type[g] == mj.mjtGeom.mjGEOM_CYLINDER:
        z = R[:, 2]
        volumen = 2 * np.pi * x[0] ** 2 * x[1]
        medio = x[1] * np.abs(z) + x[0] * np.sqrt(np.clip(1 - z * z, 0, None))
    else:
        raise _mal(f"{nombre} no es ni caja ni cilindro")
    caja = np.array([centro * 1000 - medio, centro * 1000 + medio])
    desvio = np.abs(caja - [med["caja_mm"]["min"], med["caja_mm"]["max"]]).max()
    if desvio > FORMA_MM or abs(volumen - med["volumen_mm3"]) > FORMA_MM * med["area_mm2"]:
        raise _mal(f"{nombre} no está donde o como dice su ficha o su unión (su caja se aparta {desvio:.3g} mm)")


def sin_empujones(robot):
    tocan = choques.montado(robot)
    if tocan:
        raise _mal(f"montado, {' con '.join(next(iter(tocan)))} se empujan")
