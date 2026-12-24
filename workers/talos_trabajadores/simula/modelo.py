"""El MJCF del conjunto y lo que se le pregunta a MuJoCo.

Un cuerpo de MuJoCo por grupo rígido: el de la base, fijo al mundo; el de cada junta, hijo del grupo de su padre, con
una articulación de giro en el eje declarado. Con las juntas a cero el sistema de cada cuerpo es el del conjunto
(`pos` 0): así cada masa, cada unión y cada eje se escriben con sus coordenadas del conjunto. Unidades del MJCF: m, kg,
N·m y radianes. Un actuador de posición por junta con `forcerange` = ± el par de bloqueo (para simular después; esta
orden no integra en el tiempo). Los números se escriben con `repr`: el mismo conjunto da los mismos bytes."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from xml.sax.saxutils import quoteattr

import numpy as np

from ..comun.codigos import Parada
from . import masas as M

G0 = 9.80665                       # m/s², gravedad estándar
PAR_CERO = 1e-9                    # N·m: por debajo, la junta no pide par (margen sin límite)
KP_GRADOS = 5.0                    # el actuador de posición da su par de bloqueo a 5° de error (ganancia supuesta)


@dataclass
class Cuerpo:
    nombre: str                    # el de MuJoCo: la base o el hijo de su junta
    raiz: str                      # la raíz del grupo rígido (encaja._grupos)
    padre: str | None = None       # el cuerpo de MuJoCo del que cuelga
    junta: dict | None = None      # la junta que lo mueve (None en la base)
    hijos: list = field(default_factory=list)


def arbol(c: dict, raices: dict, nodo) -> dict:
    """{nombre: Cuerpo} en orden de la base hacia fuera. `nodo(x)`: el nodo de grupos de un cuerpo del conjunto. Un
    grupo que cuelga de dos juntas, o que no llega a la base por juntas → Parada invalid_assembly."""
    base = raices[nodo(c["base"])]
    por_raiz = {base: Cuerpo(c["base"], base)}
    pendientes = list(c["joints"])
    hijo_de: dict = {}
    for j in pendientes:
        r = raices[nodo(j["child"])]
        if r == base:
            raise Parada("invalid_assembly", reason=f"joint {j['id']} moves the base ({c['base']}), which stays fixed")
        if r in hijo_de:
            raise Parada("invalid_assembly", reason=f"{j['child']} hangs from two joints ({hijo_de[r]['id']} and "
                                                     f"{j['id']}): simulate only accepts open chains")
        hijo_de[r] = j
    while pendientes:
        avanza = False
        for j in list(pendientes):
            rp, rh = raices[nodo(j["parent"])], raices[nodo(j["child"])]
            if rp in por_raiz:
                padre = por_raiz[rp]
                por_raiz[rh] = Cuerpo(j["child"], rh, padre.nombre, j)
                padre.hijos.append(j["child"])
                pendientes.remove(j)
                avanza = True
        if not avanza:
            j = pendientes[0]
            raise Parada("invalid_assembly", reason=f"joint {j['id']} does not reach the base {c['base']}: its parent "
                                                     f"{j['parent']} is not connected to it by connections or by joints")
    cuerpos = {cu.nombre: cu for cu in por_raiz.values()}
    sueltos = sorted({r for r in raices.values()} - set(por_raiz))
    if sueltos:
        nombres = sorted(n for n, r in raices.items() if r == sueltos[0] and "." not in n) or [sueltos[0]]
        raise Parada("invalid_assembly", reason=f"{nombres[0]} is not connected to the base {c['base']} by "
                                                 "connections or by joints")
    return cuerpos


def _n(x: float) -> str:
    return repr(float(x) + 0.0)


def _v(v) -> str:
    return " ".join(_n(x) for x in v)


def inercia(lista: list) -> tuple:
    """(kg, centro m, tensor kg·m² respecto a él) de las masas de un cuerpo."""
    m, c, tensor = M.combinar(lista)
    return m / 1000, c / 1000, tensor * 1e-9                   # g·mm² → kg·m²


def etiqueta_inercial(kg: float, centro, i) -> str:
    full = (i[0, 0], i[1, 1], i[2, 2], i[0, 1], i[0, 2], i[1, 2])
    return f'<inertial pos="{_v(centro)}" mass="{_n(kg)}" fullinertia="{_v(full)}"/>'


def inercial(lista: list) -> str | None:
    """La etiqueta <inertial> de las masas de un cuerpo (kg, m, kg·m²), o None si no lleva ninguna."""
    return etiqueta_inercial(*inercia(lista)) if lista else None


def eje_y_limites(j: dict) -> tuple:
    """(punto m, dirección unitaria, (de, a) rad) de una junta del conjunto."""
    d = np.asarray(j["axis"]["direction"], dtype=float)
    return (np.asarray(j["axis"]["point_mm"], dtype=float) / 1000, d / np.linalg.norm(d),
            tuple(math.radians(a) for a in j["limits_deg"]))


def articulacion(nombre: str, punto, eje, limites: tuple) -> str:
    return (f'<joint name={quoteattr(nombre)} type="hinge" pos="{_v(punto)}" axis="{_v(eje)}" '
            f'range="{_n(limites[0])} {_n(limites[1])}"/>')


def actuador(nombre: str, par: float, limites: tuple, grados: float = KP_GRADOS) -> str:
    """El de posición de la junta `nombre`, con su par de bloqueo (N·m), que da a `grados` de error."""
    return (f'<position name={quoteattr(nombre)} joint={quoteattr(nombre)} kp="{_n(par / math.radians(grados))}" '
            f'forcerange="{_n(-par)} {_n(par)}" ctrlrange="{_n(limites[0])} {_n(limites[1])}"/>')


def mjcf(nombre: str, cuerpos: dict, masas: list, gravedad, bloqueos: dict) -> str:
    """El MJCF. `bloqueos`: junta → par de bloqueo (N·m) de su actuador."""
    g = np.asarray(gravedad, dtype=float)
    g = g / np.linalg.norm(g) * G0
    por_cuerpo: dict = {}
    for x in masas:
        por_cuerpo.setdefault(x.cuerpo, []).append(x)
    lineas = ['<mujoco model=' + quoteattr(f"talos-simulate {nombre}") + '>',
              "  <!-- Written by the simulate command of TALOS. Coordinate system of the assembly with the joints at "
              "zero; m, kg, N·m, rad. One body per rigid group. -->",
              '  <compiler angle="radian" autolimits="true"/>',
              f'  <option gravity="{_v(g)}"/>',
              "  <worldbody>"]

    def escribir(cu: Cuerpo, sangria: str):
        lineas.append(f'{sangria}<body name={quoteattr(cu.nombre)} pos="0 0 0">')
        if cu.junta is not None:
            lineas.append(f'{sangria}  {articulacion(cu.junta["id"], *eje_y_limites(cu.junta))}')
        etiqueta = inercial(por_cuerpo.get(cu.nombre, []))
        if etiqueta:
            lineas.append(f"{sangria}  {etiqueta}")
        for h in cu.hijos:
            escribir(cuerpos[h], sangria + "  ")
        lineas.append(f"{sangria}</body>")
    base = next(cu for cu in cuerpos.values() if cu.junta is None)
    escribir(base, "    ")
    lineas.append("  </worldbody>")
    lineas.append("  <!-- Position actuators: forcerange = ± stall torque; kp (assumed) gives that torque at "
                  f"{KP_GRADOS:g}° of error. -->")
    lineas.append("  <actuator>")
    for cu in cuerpos.values():
        if cu.junta is None:
            continue
        ident = cu.junta["id"]
        lineas.append(f"    {actuador(ident, bloqueos[ident], eje_y_limites(cu.junta)[2])}")
    lineas.append("  </actuator>")
    lineas.append("</mujoco>")
    return "\n".join(lineas) + "\n"


def _mujoco():
    import mujoco
    return mujoco


def cargar(xml: str, avisos: list | None = None):
    """El modelo de MuJoCo, o Parada model_does_not_load con su mensaje. Los avisos de MuJoCo van a `avisos` (sin
    manejador, MuJoCo los escribe en MUJOCO_LOG.TXT de la carpeta en que corre)."""
    mj = _mujoco()
    recogidos = [] if avisos is None else avisos
    antes = mj.get_mju_user_warning()
    mj.set_mju_user_warning(lambda texto: recogidos.append(" ".join(str(texto).split())[:400]))
    try:
        return mj.MjModel.from_xml_string(xml)
    except ValueError as e:
        motivo = " ".join(str(e).split())
        raise Parada("model_does_not_load", reason=motivo[:400]) from None
    finally:
        mj.set_mju_user_warning(antes)


def masa_g(model) -> float:
    """La masa de todos los cuerpos del modelo (sin el mundo), en g."""
    return float(np.sum(model.body_mass[1:])) * 1000


@dataclass
class Postura:
    """Lo que dice MuJoCo de una postura: el giro y el traslado de cada cuerpo (mm) y el eje de cada junta."""
    R: dict
    t: dict
    ejes: dict                     # junta → (punto mm, dirección unitaria)

    def punto(self, cuerpo: str, p) -> np.ndarray:
        return self.R[cuerpo] @ np.asarray(p, dtype=float) + self.t[cuerpo]


class Simulador:
    def __init__(self, model, avisos: list | None = None):
        mj = _mujoco()
        self.avisos = [] if avisos is None else avisos
        mj.set_mju_user_warning(lambda texto: self.avisos.append(" ".join(str(texto).split())[:400]))
        self.mj, self.model = mj, model
        self.model.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_CONSTRAINT)   # sin límites ni contactos
        self.data = mj.MjData(model)

    def _poner(self, postura: dict):
        self.data.qpos[:] = 0
        self.data.qvel[:] = 0
        self.data.qacc[:] = 0
        for junta, grados in postura.items():
            self.data.qpos[self.model.joint(junta).qposadr[0]] = math.radians(grados)

    def par(self, postura: dict) -> dict:
        """junta → par (N·m) que tiene que hacer su actuador para sostener la postura quieta (mj_inverse con
        velocidad y aceleración cero)."""
        self._poner(postura)
        self.mj.mj_inverse(self.model, self.data)
        return {self.model.joint(i).name: float(self.data.qfrc_inverse[self.model.jnt_dofadr[i]])
                for i in range(self.model.njnt)}

    def postura(self, postura: dict) -> Postura:
        self._poner(postura)
        self.mj.mj_kinematics(self.model, self.data)
        R, t = {}, {}
        for b in range(1, self.model.nbody):
            nombre = self.model.body(b).name
            R[nombre] = self.data.xmat[b].reshape(3, 3).copy()
            t[nombre] = self.data.xpos[b] * 1000
        ejes = {self.model.joint(i).name: (self.data.xanchor[i] * 1000, self.data.xaxis[i].copy())
                for i in range(self.model.njnt)}
        return Postura(R, t, ejes)


def angulos(limites, paso: float) -> list:
    """De limites[0] a limites[1] con el paso, los dos extremos y el cero (el barrido de encaja)."""
    from ..encaja.operacion import _angulos
    return _angulos(limites, paso)
