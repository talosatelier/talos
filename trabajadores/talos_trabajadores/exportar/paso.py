"""El paso de tiempo con que se puede simular lo exportado.

Un servo que da todo su par a 5° de error es un muelle muy rígido para eslabones de unos gramos, y no hay nada que lo frene.
MuJoCo se descontrola si la frecuencia propia (rad/s) por el paso pasa de 2: medido el 22-12-2026 en una pata de tres
servos, con 3,0 las juntas daban media vuelta, y con 1,5 aguantaban en su sitio.

Eso vale mientras el servo no llega a su par máximo. Soltada a 20° de la consigna, esa pata ganó un 27 % de energía en 2 s
con su paso: ahí lo que hace falta es amortiguación, y del servo no hay ninguna medida."""

from __future__ import annotations

import mujoco as mj
import numpy as np

PASOS_S = (0.002, 0.001, *(m / 10 ** e for e in (4, 5, 6) for m in (5, 2, 1)))      # el primero, el de serie de MuJoCo
FRECUENCIA_POR_PASO = 1.0          # la mitad de donde se descontrola
POSTURAS = 200


def frecuencia(modelo) -> float:
    """La mayor frecuencia propia (rad/s) de los servos con lo que mueven, en posturas repartidas por los límites."""
    rigidez = np.zeros((modelo.nv, modelo.nv))
    for i, (junta, _) in enumerate(modelo.actuator_trnid):
        dof = modelo.jnt_dofadr[junta]
        rigidez[dof, dof] = modelo.actuator_gainprm[i, 0]
    if not rigidez.any():
        return 0.0
    lo, hi = modelo.jnt_range.T
    datos, x, mayor = mj.MjData(modelo), np.zeros_like(rigidez), 0.0
    for q in [np.zeros(modelo.nq), *np.random.default_rng(0).uniform(lo, hi, (POSTURAS, modelo.nq))]:
        datos.qpos[:] = q
        mj.mj_fwdPosition(modelo, datos)
        mj.mj_solveM(modelo, datos, x, rigidez)
        mayor = max(mayor, float(np.linalg.eigvals(x).real.max()))
    return float(np.sqrt(mayor))


def paso_s(modelo) -> float:
    """El mayor de PASOS_S con el que no se descontrola."""
    w = frecuencia(modelo)
    return next((p for p in PASOS_S if p * w <= FRECUENCIA_POR_PASO), PASOS_S[-1])
