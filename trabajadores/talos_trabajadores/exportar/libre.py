"""El robot sin sujetar, para simular uno que anda o se cae: el mismo de `robot.describir` colgado del cuerpo que se diga, con el
origen de cada cuerpo en un punto suyo y lo que choca en pocos vértices.

- De qué cuelga. `simula` pide por base el cuerpo que está quieto, y en un robot de pie es un pie; quien entrena mira la velocidad
  y la inclinación del primero del árbol, que tiene que ser el tronco. A las juntas que quedan del revés (su padre es ahora el
  hijo) se les da la vuelta al eje: así cada ángulo dice lo mismo que en el conjunto, y sus límites no cambian.
- El origen. Con la base fija, todos los cuerpos comparten el del conjunto. Isaac Lab premia «la altura del pie» o «la velocidad
  del tronco» en el origen de su cuerpo: sería la de un punto de fuera. Aquí, cada uno en su junta, y la base en su centro de masas.
- Lo que choca. Newton y MuJoCo Warp se quedan con 64 vértices de cada envolvente, y al recortarla ellos pierden más que
  eligiéndolos antes (README)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.spatial import ConvexHull

from . import mallas
from .robot import Robot

VERTICES = 64
SOBRA_M = 1e-7                     # si lo que falta es menos, no hacen falta más vértices
# The faces, edges and corners of a cube: in all of them what collides reaches as far as its part, so a pad under a foot is not lost
DIRECTIONS = np.array([(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if a or b or c])


def suelta(r: Robot, base: str | None = None) -> Robot:
    """`r` sin sujetar y colgado de `base` (sin ella, la suya). `r` se queda como estaba."""
    base = base or next(n for n, cu in r.cuerpos.items() if cu.padre is None)
    cuelga = {n: (cu.padre, cu.junta) for n, cu in r.cuerpos.items()}
    n, encima, junta = base, None, None
    while n is not None:                                           # de `base` a la que era la base, dando la vuelta a cada junta
        (siguiente, suya), cuelga[n] = cuelga[n], (encima, junta)
        junta = None if suya is None else replace(suya, eje=-suya.eje)
        n, encima = siguiente, n
    cuerpos: dict = {}
    while len(cuerpos) < len(r.cuerpos):                           # cada padre antes que sus hijos
        for n, (padre, junta) in cuelga.items():
            if n not in cuerpos and (padre is None or padre in cuerpos):
                cu = r.cuerpos[n]
                cuerpos[n] = replace(cu, padre=padre, junta=junta, origen=cu.inercia[1] if junta is None else junta.punto)
    return replace(r, cuerpos=cuerpos, suelto=True)


def modelo(xml: Path):
    """El modelo de MuJoCo de `xml` (el MJCF de la base fija) con la base suelta."""
    espec = mj.MjSpec.from_file(str(xml))
    espec.worldbody.first_body().add_freejoint()
    return espec.compile()


def aligerar(r: Robot, carpeta: Path):
    """Pone en cada malla que choca de `r` la suya reducida. `carpeta`: donde está el STL de cada pieza."""
    for cu in r.cuerpos.values():
        cu.formas = [f if f.malla is None or not f.choca else
                     replace(f, ligera=ligera(mallas.leer(carpeta / f"{f.malla}.stl")["vertices"].reshape(-1, 3))) for f in cu.formas]


def ligera(puntos: np.ndarray) -> np.ndarray:
    """La envolvente de `puntos` (m) con VERTICES como mucho, que son de ellos: (n, 3, 3), con las caras hacia fuera. Empieza por los
    que más lejos llegan en DIRECTIONS y añade cada vez el que más sobresale: queda siempre por dentro."""
    v = np.unique(puntos, axis=0)
    v = v[np.sort(ConvexHull(v.astype(float)).vertices)]
    p = v.astype(float)
    elegidos = _primeros(p)
    while True:
        h = ConvexHull(p[elegidos])
        fuera = (p @ h.equations[:, :3].T + h.equations[:, 3]).max(axis=1)
        k = int(np.argmax(fuera))
        if len(elegidos) == VERTICES or fuera[k] < SOBRA_M:
            break
        elegidos.append(k)
    caras = np.array(elegidos)[h.simplices]
    a, b, c = p[caras].transpose(1, 0, 2)
    reves = np.einsum("ij,ij->i", np.cross(b - a, c - a), h.equations[:, :3]) < 0
    caras[reves] = caras[reves][:, ::-1]
    return v[caras]


def _primeros(p: np.ndarray) -> list:
    """Cuatro o más que no están en un plano: el que más lejos llega en cada una de DIRECTIONS y, si no bastan, el que más se aparta
    de ellos."""
    out = sorted({int(k) for k in (p @ DIRECTIONS.T).argmax(axis=0)})
    while True:
        _, s, ejes = np.linalg.svd(p[out] - p[out].mean(axis=0))
        llenos = int((s > 1e-6 * np.ptp(p, axis=0).max()).sum())
        if llenos == 3:
            return out
        lejos = np.linalg.norm((p - p[out].mean(axis=0)) @ ejes[llenos:].T, axis=1)
        out.append(int(np.argmax(lejos)))
