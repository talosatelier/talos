"""Lo que empuja en la pieza el eje de la rueda loca cuando algo la carga (encargo C13, D-184).

Una pieza de dos brazos se agarra por dos sitios: el plato, que la sujeta entera, y la rueda loca, que gira libre pero no se
mueve de su sitio. El reparto no sale del equilibrio: sale de que el eje de la rueda loca no se mueva. Aquí la pieza es una
viga doblada que va de la rueda loca al plato por dentro del material (su camino, camino.py), con la flexión y la torsión de
cada milímetro de sección; la fuerza que falta es la que deja quieto ese eje (mínima energía, Castigliano). Contra un cálculo
por elementos finitos de la tibia de la rodilla: 0,26 de la carga aquí y 0,22 allí.

Unidades: mm, N, N·m."""

from __future__ import annotations

import numpy as np

from . import ramales as RA
from . import secciones as SE

E_ENTRE_G = 2.7                    # 2·(1 + ν) con ν = 0,35


class Apoyo:
    """El empuje del eje de una rueda loca. `punto`: su centro; `eje`: el de la junta, alrededor del que gira libre."""

    def __init__(self, arb, camino, cortes: list, punto, eje):
        self.punto = np.asarray(punto, dtype=float)
        a = np.eye(3)[int(np.argmin(np.abs(eje)))]
        x = np.cross(eje, a)
        self.dirs = [x / np.linalg.norm(x)]
        self.dirs.append(np.cross(eje, self.dirs[0]))
        self.trozos = _trozos(arb, camino, cortes)
        self.hechos: dict = {}
        self.c = None
        if self.trozos:
            unos = [[(self.punto, d, np.zeros(3))] for d in self.dirs]
            self.c = np.array([[self._energia(u, v) for v in unos] for u in unos])
            self.unos = unos

    def _energia(self, a: list, b: list) -> float:
        total = 0.0
        for ds, centro, n, e1, e2, prop, jt, suelto in self.trozos:
            g = []
            for partes in (a, b):
                _, m = SE._suma([x for x in partes if suelto.lado(x[0])], centro)
                g.append((SE.gradiente(prop, [m @ e1, m @ e2]), 1000 * float(m @ n)))
            total += ds * (float(g[0][0] @ prop.j @ g[1][0]) + E_ENTRE_G * g[0][1] * g[1][1] / jt)
        return total

    def empuje(self, partes: list) -> np.ndarray | None:
        """La fuerza (N) que hace el eje de la rueda loca con las cargas `partes` ([(punto, F, M)])."""
        if self.c is None or np.linalg.cond(self.c) > 1e9:
            return None
        clave = np.round(np.concatenate([np.concatenate(x) for x in partes]), 9).tobytes()
        if clave not in self.hechos:
            r = -np.linalg.solve(self.c, np.array([self._energia(u, partes) for u in self.unos]))
            self.hechos[clave] = r[0] * self.dirs[0] + r[1] * self.dirs[1]
        return self.hechos[clave]


def _trozos(arb, camino, cortes: list) -> list:
    """[(largo, centro, n, e1, e2, propiedades, J de torsión, lo que se suelta)] cada milímetro del camino; [] si alguno no
    tiene una sección que parta la pieza ella sola."""
    q = camino.puntos
    paso = float(np.linalg.norm(q[-1] - q[0]) / (len(q) - 1)) if len(q) > 1 else 0.0
    cada = 2
    largo = np.linalg.norm(np.diff(q, axis=0), axis=1)
    hechos: dict = {}
    out, sin = [], 0
    for k in range(0, len(q), cada):
        ds = float(largo[k:k + cada].sum()) or paso
        if RA.entre_tornillos(q[k], arb.uniones):            # entre los tornillos no flexa: la sujeta la unión
            continue
        x = _seccion(arb, cortes, q[k], camino.tangentes[k], hechos)
        if x is None:
            sin += 1
            continue
        out.append((ds, *x))
    return out if out and sin <= 0.15 * (len(out) + sin) else []


def _seccion(arb, cortes: list, q, tau, hechos: dict):
    """(centro, n, e1, e2, propiedades, J, Suelto) de la sección más cercana que contiene q y parte la pieza."""
    from shapely.geometry import Point
    op = []
    for c in cortes:
        d = float((q - c.punto) @ c.n)
        if abs(d) <= RA.CERCA_MM and abs(float(c.n @ tau)) > 0.5:
            op.append((abs(d), c))
    for _, c in sorted(op, key=lambda x: x[0]):
        p = Point(*c.en_plano(q))
        if c.rama.maciza.convex_hull.distance(p) > RA.CM.AL_LADO_MM:
            continue
        if id(c) not in hechos:
            s = c.estacion.suelto if c.propio else RA.partir(arb, (c.punto, c.n, c.e1, c.e2), c.rama.caras)
            prop = SE.propiedades(c.rama.maciza)
            # la constante de torsión de una sección maciza, por su área y su inercia polar (Saint-Venant)
            jt = prop.area ** 4 / (40 * float(np.trace(prop.j)))
            hechos[id(c)] = None if s is None else (c.centro, c.n, c.e1, c.e2, prop, jt, s)
        if hechos[id(c)] is not None:
            return hechos[id(c)]
    return None
