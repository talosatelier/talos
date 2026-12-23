"""Qué se toca con qué en MuJoCo: montado (las juntas a cero) y al girar cada junta por sus límites.

MuJoCo no filtra el choque de un hijo con su padre si el padre está fijo al mundo, y nuestra base lo está (comprobado en la
3.17.0). Y choca las mallas por su envolvente convexa, que rellena los huecos: dos piezas que encajan se empujarían con
las juntas a cero. Los pares que se tocan montados se excluyen; los que se tocan al girar se avisan, excluidos o no."""

from __future__ import annotations

import copy
import math
import os
from contextlib import contextmanager
from pathlib import Path

import mujoco as mj
import numpy as np

from ..comun.demostracion import Fallo
from ..simula import modelo as MO

PASO_GRADOS = 1.0                  # del barrido de cada junta


@contextmanager
def avisos():
    """La lista con lo que avisa MuJoCo mientras dura (sin esto lo escribe en un fichero donde corre)."""
    dichos: list = []
    antes = mj.get_mju_user_warning()
    mj.set_mju_user_warning(lambda texto: dichos.append(" ".join(str(texto).split())[:400]))
    try:
        yield dichos
    finally:
        mj.set_mju_user_warning(antes)


def cargar(camino: Path):
    """El modelo del fichero, leído del disco. MuJoCo guarda las mallas por su ruta y el segundo en que cambiaron: se le
    vacía la memoria para que no dé una anterior."""
    mj.mj_clearCache(mj.mj_getCache())
    try:
        return mj.MjModel.from_xml_path(str(camino))
    except ValueError as e:
        motivo = " ".join(str(e).replace(f"{Path(camino).parent}{os.sep}", "").split())
        raise Fallo("modelo_no_carga", f"MuJoCo does not load what was exported: {motivo[:300]}.") from None


def _tocan(modelo, datos) -> dict:
    """{(cuerpo, cuerpo): (mm que se meten, forma, forma)} de los contactos en la postura de `datos`."""
    mj.mj_fwdPosition(modelo, datos)
    out: dict = {}
    for c in datos.contact:
        formas = [modelo.geom(g).name for g in (c.geom1, c.geom2)]
        cuerpos = [modelo.body(modelo.geom_bodyid[g]).name for g in (c.geom1, c.geom2)]
        orden = sorted((0, 1), key=lambda i: cuerpos[i])
        par = tuple(cuerpos[i] for i in orden)
        mete = -float(c.dist) * 1000
        if par not in out or mete > out[par][0]:
            out[par] = (mete, *(formas[i] for i in orden))
    return out


def montado(modelo, con_padres: bool = False) -> dict:
    """`_tocan` con las juntas a cero. `con_padres`: también cada cuerpo con su padre, que MuJoCo se calla."""
    antes = modelo.opt.disableflags
    if con_padres:
        modelo.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_FILTERPARENT)
    try:
        return _tocan(modelo, mj.MjData(modelo))
    finally:
        modelo.opt.disableflags = antes


def _sin_excluir(modelo) -> tuple:
    """(copia de `modelo` en que también chocan los pares excluidos que no une una junta, esos pares)"""
    otro, pares = copy.copy(modelo), set()
    for i, firma in enumerate(modelo.exclude_signature):
        a, b = int(firma) >> 16, int(firma) & 0xFFFF
        if modelo.body_parentid[a] != b and modelo.body_parentid[b] != a:
            pares.add(tuple(sorted((modelo.body(a).name, modelo.body(b).name))))
            otro.exclude_signature[i] = 0
    otro.exclude_signature[:] = np.sort(otro.exclude_signature)      # MuJoCo los busca contando con que van en orden
    return otro, pares


def al_girar(modelo, limites: dict) -> list:
    """Los pares que se tocan al girar cada junta ({junta: límites en grados}) con las demás a cero, también los excluidos si no
    los une una junta: por junta, par y tramo de ángulos seguidos, entre cuáles y dónde se meten más."""
    modelo, excluidos = _sin_excluir(modelo)
    datos = mj.MjData(modelo)
    out = []
    for junta, lim in limites.items():
        tramos: dict = {}
        for i, a in enumerate(MO.angulos(lim, PASO_GRADOS)):
            datos.qpos[:] = 0
            datos.qpos[modelo.joint(junta).qposadr[0]] = math.radians(a)
            for par, x in _tocan(modelo, datos).items():
                suyos = tramos.setdefault(par, [])
                if not suyos or suyos[-1][-1][0] != i - 1:
                    suyos.append([])
                suyos[-1].append((i, a, x))
        for par, suyos in sorted(tramos.items()):
            for xs in suyos:
                _, angulo, (mete, *formas) = max(xs, key=lambda x: x[2][0])
                out.append({"junta": junta, "cuerpos": list(par), "excluido": par in excluidos, "formas": formas,
                            "de_grados": xs[0][1], "a_grados": xs[-1][1], "penetracion_mm": round(mete, 3), "en_grados": angulo})
    return out


def envolvente_mm3(vertices) -> float:
    """El volumen de la envolvente convexa de unos puntos en metros: con lo que MuJoCo choca esa malla."""
    from scipy.spatial import ConvexHull
    return float(ConvexHull(np.asarray(vertices, dtype=float).reshape(-1, 3) * 1000).volume)
