"""El paso de tiempo con que se puede simular lo exportado, que se integra con RK4 (`<option integrator>`).

Un servo que da todo su par a 5° de error es un muelle muy rígido para eslabones de unos gramos, y no hay nada que lo frene. La
simulación se descontrola si la frecuencia propia (rad/s) por el paso pasa de 2 con el integrador de serie de MuJoCo, y de 2,8
con RK4. Aquí no pasa de 1.

Con ese paso no basta cualquier integrador. Medido el 22-12-2026 en cinco robots (las tres probetas de las pruebas y dos patas
de verdad), soltados desde 2, 10, 20 y 40° de la consigna, 10 s, sin contactos. Con `Euler` e `implicitfast` alguno gana energía
cuando el servo llega a su par máximo (el peor pasó de 0,165 a 1,21 J), y con `implicit` revienta. Con RK4 la energía nunca pasó
en más de un 4 % de la que tenía al soltarlo, y a los 10 s, en un 1,1 % como mucho. RK4 cuesta unas cuatro veces más por paso.

No es amortiguación: el robot sigue oscilando, y lo que baja con RK4 es error suyo.

Eso es sin saber cómo se mueve el motor. Si su ficha lo trae (`actuador.dinamica`), la inercia de su rotor baja la frecuencia y su
amortiguación lo frena, y RK4 ya no hace falta: con los números del XL330 en todos los motores, cinco robots no ganaron nada con
ningún integrador, ni a 10 ms (23-12-2026). Se deja RK4 por si uno los lleva y otro no. Una amortiguación grande sobre un rotor
ligero también descontrola a RK4: el paso la cuenta."""

from __future__ import annotations

import mujoco as mj
import numpy as np

from ..comun.demostracion import Fallo

PASOS_S = (0.002, 0.001, *(m / 10 ** e for e in (4, 5, 6) for m in (5, 2, 1)))      # el primero, el de serie de MuJoCo
CORTO_S = 1e-4                     # por debajo se avisa: simular va muy despacio
FRECUENCIA_POR_PASO = 1.0
POSTURAS = 200


def frecuencia(modelo) -> float:
    """La mayor frecuencia propia (rad/s) de los servos con lo que mueven, o el mayor ritmo (1/s) con que se frenan si es más, en
    posturas repartidas por los límites."""
    frena = np.diag(modelo.dof_damping)
    rigidez = np.zeros((modelo.nv, modelo.nv))
    for i, (junta, _) in enumerate(modelo.actuator_trnid):
        dof = modelo.jnt_dofadr[junta]
        rigidez[dof, dof] = modelo.actuator_gainprm[i, 0]
    if not rigidez.any():
        return 0.0
    giran = modelo.jnt_type == mj.mjtJoint.mjJNT_HINGE             # con la base suelta hay otra, que no tiene límites
    (lo, hi), donde = modelo.jnt_range[giran].T, modelo.jnt_qposadr[giran]
    datos, x, mayor, ritmo = mj.MjData(modelo), np.zeros_like(rigidez), 0.0, 0.0
    for q in [np.zeros(len(donde)), *np.random.default_rng(0).uniform(lo, hi, (POSTURAS, len(donde)))]:
        datos.qpos[donde] = q
        mj.mj_fwdPosition(modelo, datos)
        mj.mj_solveM(modelo, datos, x, rigidez)
        mayor = max(mayor, float(np.linalg.eigvals(x).real.max()))
        if frena.any():
            mj.mj_solveM(modelo, datos, x, frena)
            ritmo = max(ritmo, float(np.linalg.eigvals(x).real.max()))
    return max(float(np.sqrt(mayor)), ritmo)


def paso_s(modelo) -> float:
    """El mayor de PASOS_S que vale."""
    w = frecuencia(modelo)
    for p in PASOS_S:
        if p * w <= FRECUENCIA_POR_PASO:
            return p
    raise Fallo("impossible_step", "What some servo moves is too light for its torque: it could not be simulated "
                                  f"even with a time step of {PASOS_S[-1]:g} s. Check what its parts weigh.")
