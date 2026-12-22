"""Qué se toca con qué en MuJoCo: montado (las juntas a cero) y al girar cada junta por sus límites.

MuJoCo no filtra el choque de un hijo con su padre si el padre está fijo al mundo, y nuestra base lo está (comprobado en la
3.17.0). Y choca las mallas por su envolvente convexa, que rellena los huecos: dos piezas que encajan se empujarían con
las juntas a cero. Los pares que se tocan montados se excluyen; los que solo se tocan al girar se avisan."""

from __future__ import annotations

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
        raise Fallo("modelo_no_carga", f"MuJoCo no carga lo exportado: {motivo[:300]}.") from None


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


def al_girar(modelo, limites: dict) -> list:
    """Los pares sin excluir que se tocan al girar cada junta ({junta: límites en grados}) con las demás a cero: por junta y
    par, entre qué ángulos y dónde se meten más."""
    datos = mj.MjData(modelo)
    out = []
    for junta, lim in limites.items():
        vistos: dict = {}
        for a in MO.angulos(lim, PASO_GRADOS):
            datos.qpos[:] = 0
            datos.qpos[modelo.joint(junta).qposadr[0]] = math.radians(a)
            for par, x in _tocan(modelo, datos).items():
                vistos.setdefault(par, []).append((a, x))
        for par, xs in sorted(vistos.items()):
            angulo, (mete, *formas) = max(xs, key=lambda x: x[1][0])
            angulos = [a for a, _ in xs]
            out.append({"junta": junta, "cuerpos": list(par), "formas": formas, "de_grados": min(angulos),
                        "a_grados": max(angulos), "penetracion_mm": round(mete, 3), "en_grados": angulo})
    return out


def envolvente_mm3(vertices) -> float:
    """El volumen de la envolvente convexa de unos puntos en metros: con lo que MuJoCo choca esa malla."""
    from scipy.spatial import ConvexHull
    return float(ConvexHull(np.asarray(vertices, dtype=float).reshape(-1, 3) * 1000).volume)
