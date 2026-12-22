"""El juez de cada exportación: lee `robot.xml` del disco con MuJoCo y lo compara con lo que tiene que ser, sin mirar cómo se
escribió. De `modelo.xml` (el de `simula`, compilado), con el giro que se publica: cuerpos, juntas, actuadores, masas, centros,
inercias, gravedad y el par que pide cada junta en varias posturas. De OCCT, con cada sólido ya colocado en el conjunto:
dónde está cada forma y cuánto ocupa.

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
from . import choques, paso
from .mjcf import CHOQUE

# Medido el 22-12-2026 en una rodilla y una pata, giradas 90° y con y sin cargas: lo más que se aparta algo es 9e-15 en una
# inercia y 5e-16 en lo demás.
RELATIVA = 1e-9                    # masas e inercias, sobre las del cuerpo; ejes, gravedad y pares
CENTRO_M = 1e-9                    # centros de masas y puntos de las juntas
POSTURAS = 7                       # en las que se compara el par de cada junta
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


def matriz_del_giro(giro: dict | None) -> np.ndarray:
    """Del sistema del conjunto al de lo exportado, hecha con MuJoCo y no como quien lo giró (`masas.rotacion`)."""
    q = np.array([1.0, 0, 0, 0])
    if giro is not None:
        mj.mju_axisAngle2Quat(q, np.asarray(giro["eje"], dtype=float), np.radians(giro["grados"]))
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


def como_simula(robot, modelo, giro, quitadas: list):
    """`robot` (lo exportado) contra `modelo` (modelo.xml) girado por la matriz `giro`. `quitadas`: [(cuerpo, kg, punto m)] de
    las cargas que se han dejado fuera."""
    a, b = _cuerpos(robot), _cuerpos(modelo)
    if [(n, x[0]) for n, x in a.items()] != [(n, x[0]) for n, x in b.items()]:
        raise _mal("los cuerpos no son los mismos o no cuelgan igual")
    for n, (_, kg, c, i) in b.items():
        kg0 = kg
        kg, c, i = _sin_puntos(kg, c, i, [(m, p) for cuerpo, m, p in quitadas if cuerpo == n])
        c, i = giro @ c, giro @ i @ giro.T
        _, kg1, c1, i1 = a[n]
        if abs(kg1 - kg) > RELATIVA * kg0:
            raise _mal(f"{n} pesa {kg1 * 1000:.6g} g y tiene que pesar {kg * 1000:.6g} g")
        if np.abs(c1 - c).max() > CENTRO_M:
            raise _mal(f"el centro de masas de {n} se aparta {np.abs(c1 - c).max() * 1000:.3g} mm")
        if np.abs(i1 - i).max() > RELATIVA * max(np.trace(b[n][3]), kg0 * 1e-6):
            raise _mal(f"la inercia de {n} no es la suya")
    for que, nombres, campos in (
            ("las juntas", lambda m: [(m.joint(j).name, m.body(m.jnt_bodyid[j]).name) for j in range(m.njnt)],
             ("jnt_type", "jnt_range", "jnt_limited", "dof_damping", "dof_armature", "dof_frictionloss")),
            ("los actuadores", lambda m: [(m.actuator(i).name, m.joint(m.actuator_trnid[i, 0]).name) for i in range(m.nu)],
             ("actuator_trntype", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange", "actuator_ctrlrange",
              "actuator_gear"))):
        if nombres(robot) != nombres(modelo):
            raise _mal(f"{que} no coinciden")
        for campo in campos:
            if not np.array_equal(getattr(robot, campo), getattr(modelo, campo)):
                raise _mal(f"{que} cambian ({campo})")
    for j in range(modelo.njnt):
        # MuJoCo entiende unos límites [0, 0] como ninguno, y en modelo.xml le pasa lo mismo
        if not robot.jnt_limited[j]:
            raise _mal(f"la junta {modelo.joint(j).name} no tiene límites")
        if np.abs(robot.jnt_pos[j] - giro @ modelo.jnt_pos[j]).max() > CENTRO_M:
            raise _mal(f"la junta {modelo.joint(j).name} no pasa por su punto")
        if np.abs(robot.jnt_axis[j] - giro @ modelo.jnt_axis[j]).max() > RELATIVA:
            raise _mal(f"la junta {modelo.joint(j).name} no gira en su eje")
    for i, (j, _) in enumerate(robot.actuator_trnid):
        if not (robot.jnt_actfrclimited[j] and np.array_equal(robot.jnt_actfrcrange[j], robot.actuator_forcerange[i])):
            raise _mal(f"la junta {robot.joint(j).name} no lleva el par máximo de su actuador")
        if not robot.actuator_ctrllimited[i]:
            raise _mal(f"la consigna de {robot.joint(j).name} no tiene límites")
    if robot.body_pos.any() or (robot.body_quat != [1, 0, 0, 0]).any():
        raise _mal("algún cuerpo no tiene el sistema de todos")
    if robot.opt.gravity[:2].any() or abs(robot.opt.gravity[2] + MO.G0) > RELATIVA * MO.G0:
        raise _mal("la gravedad no va hacia -Z")
    if np.abs(robot.opt.gravity - giro @ modelo.opt.gravity).max() > RELATIVA * MO.G0:
        raise _mal("el giro no lleva la gravedad del conjunto hacia -Z")
    for q in _posturas(modelo):
        pide, tiene = pares(robot, q), pares(modelo, q, quitadas)
        # sobre lo que piden con las cargas; con todas en equilibrio (ejes verticales), sobre 1 mN·m
        if np.abs(pide - tiene).max(initial=0) > RELATIVA * max(1e-3, np.abs(pares(modelo, q)).max(initial=0)):
            raise _mal("las juntas no piden el mismo par")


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


def solidos(G, L, mallas: dict) -> dict:
    """nombre de forma → (cuerpo, sólido de OCCT en el conjunto, tolerancia de su malla o None, si choca): lo que tiene que
    haber."""
    out = {p["id"]: (L.cuerpo(p["id"]), mallas[p["id"]].solido, mallas[p["id"]].tolerancia_mm, True) for p in L.c["piezas"]}
    for comp in L.c.get("componentes", []):
        for i, f in enumerate(L.fichas[comp["id"]]["formas"]):
            out[f"{comp['id']}.{f['parte']}.{i}"] = (L.cuerpo(f"{comp['id']}.{f['parte']}"),
                                                     colocar(_solido_de_forma(f), comp["colocacion"]), None, True)
    for u in L.c.get("uniones", []):
        d, largo = K.designacion(u["tornillo"]["designacion"])
        cabeza, vastago, _ = G.tornillo(d, largo, u["posicion_mm"], u["eje"], *E._cabeza(u, d)[1:])
        for parte, solido in (("cabeza", cabeza), ("vastago", vastago)):
            if solido is not None:
                out[f"{u['id']}.{parte}"] = (L.cuerpo(u["id"]), solido, None, False)
    return out


def en_su_sitio(S, robot, giro, esperado: dict, cargas: dict):
    """Cada forma de `robot`, deshecho el giro, en su cuerpo y donde y como dice OCCT (`esperado`, el de `solidos`); chocan las
    piezas y las de las fichas, y nada más. `cargas`: nombre → (cuerpo, punto m) de las que se ven."""
    datos = mj.MjData(robot)
    mj.mj_kinematics(robot, datos)
    nombres = [robot.geom(g).name for g in range(robot.ngeom)]
    if sorted(nombres) != sorted([*esperado, *cargas, *(n + CHOQUE for n, x in esperado.items() if x[3])]):
        raise _mal("no están todas las formas, o sobra alguna")
    medidas = {n: S.medidas(x[1]) for n, x in esperado.items()}
    for g, nombre in enumerate(nombres):
        choca = nombre.endswith(CHOQUE)
        n = nombre.removesuffix(CHOQUE)
        cuerpo = (cargas if n in cargas else esperado)[n][0]
        if robot.body(robot.geom_bodyid[g]).name != cuerpo:
            raise _mal(f"{nombre} no va en {cuerpo}")
        if (robot.geom_contype[g], robot.geom_conaffinity[g]) != ((1, 1) if choca else (0, 0)):
            raise _mal(f"{nombre} {'no choca' if choca else 'choca'}")
        centro, R = giro.T @ datos.geom_xpos[g], giro.T @ datos.geom_xmat[g].reshape(3, 3)      # en el conjunto
        if n in cargas:
            if np.abs(centro - cargas[n][1]).max() > CENTRO_M:
                raise _mal(f"la carga {n} no está en su sitio")
        elif esperado[n][2] is not None:
            _malla(S, robot, g, centro, R, nombre, esperado[n], medidas[n])
        else:
            _primitiva(robot, g, centro, R, nombre, medidas[n])


def _cierra(caras: np.ndarray) -> bool:
    """Si cada arista a → b de una cara es b → a de otra. OCCT las da así; con caras de menos, el volumen, que se mide a su
    tolerancia, puede no notarlo."""
    aristas = caras[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2).astype(np.int64)
    n = int(caras.max()) + 1
    return np.array_equal(np.sort(aristas @ [n, 1]), np.sort(aristas @ [1, n]))


def _malla(S, robot, g: int, centro, R, nombre: str, esperado: tuple, med: dict):
    if robot.geom_type[g] != mj.mjtGeom.mjGEOM_MESH:
        raise _mal(f"{nombre} no es una malla")
    k = robot.geom_dataid[g]
    v = robot.mesh_vert[robot.mesh_vertadr[k]:][:robot.mesh_vertnum[k]].astype(float)
    caras = robot.mesh_face[robot.mesh_faceadr[k]:][:robot.mesh_facenum[k]]
    if not _cierra(caras):
        raise _mal(f"la malla de {nombre} no cierra")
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


def juzgar(camino, o, mallas: dict, giro: dict | None, sin_cargas: bool):
    """El modelo de `camino`, si es lo que tiene que ser. `o`: proyecto.Origen; `mallas`: pieza → mallas.Malla; `giro`: el que se
    publica."""
    robot, giro = choques.cargar(camino), matriz_del_giro(giro)
    cargas = [m for m in o.masas if m.tipo == "carga"]
    como_simula(robot, MO.cargar(o.xml), giro,
                [(m.cuerpo, m.masa_g / 1000, m.centro_mm / 1000) for m in cargas] if sin_cargas else [])
    en_su_sitio(o.S, robot, giro, solidos(o.G, o.L, mallas),
                {} if sin_cargas else {m.id: (m.cuerpo, m.centro_mm / 1000) for m in cargas})
    tocan = choques.montado(robot)
    if tocan:
        raise _mal(f"montado, {' y '.join(next(iter(tocan)))} se empujan")
    if robot.opt.timestep * paso.frecuencia(robot) > paso.FRECUENCIA_POR_PASO:
        raise _mal(f"con un paso de {robot.opt.timestep:g} s se descontrola al simularlo")
    return robot
