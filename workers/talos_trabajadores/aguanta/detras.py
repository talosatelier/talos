"""Un hueco justo detrás de donde un brazo se une al resto de la pieza (encargo C13, D-200).

La carga del brazo entra en el tronco por una pared que tiene el hueco detrás: esa pared flexa y la tensión en el borde del
hueco pasa de la de la raíz del brazo. Ninguna sección plana lo ve: las del brazo acaban antes del hueco, y en las del tronco
el brazo cuenta como material. Elementos finitos: un brazo de 8 mm delante de un agujero de 10 a 1,2 mm de la cara, 0,74
donde la raíz daba 1,15.

Las tablas salen de un cálculo plano propio (tensión plana, un tronco ancho, el hueco en la peor de siete posiciones): el pico en
el borde del hueco entre la tensión de la raíz. Es lo peor de muchos casos, así que vale como cota: dice si hay duda, no
cuánto aguanta."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import geometria as GA
from . import hueco as HU

# Filas, medio alto del hueco (a lo largo de la pared); columnas, lo que hay de la raíz al hueco; las dos, en altos del brazo.
_A = np.array([0.25, 0.5, 1.0, 1.75, 3.0])
_T = np.array([0.1, 0.2, 0.35, 0.6, 1.0, 1.5])
_REDONDO = {
    "strip": [[3.92, 2.69, 2.32, 2.00, 1.58, 1.22], [5.58, 3.29, 2.58, 2.07, 1.59, 1.22], [10.73, 5.75, 3.13, 2.26, 1.66, 1.25],
             [21.98, 9.04, 4.63, 2.39, 1.66, 1.25], [32.29, 15.86, 6.96, 3.33, 1.95, 1.31]],
    "bends": [[1.94, 1.18, 0.86, 0.56, 0.32, 0.18], [2.37, 1.46, 0.94, 0.61, 0.33, 0.18], [4.17, 2.24, 1.28, 0.70, 0.36, 0.19],
              [7.01, 3.04, 1.68, 0.76, 0.36, 0.19], [9.60, 4.40, 2.10, 0.95, 0.41, 0.20]]}
_ALARGADO = {                      # una ranura tres veces más larga que ancha, a lo largo de la pared
    "strip": [[7.12, 4.91, 3.73, 3.21, 2.48, 1.87], [14.08, 7.29, 4.67, 3.52, 2.58, 1.93], [53.95, 14.84, 7.14, 4.29, 2.83, 2.07],
             [126.0, 31.62, 11.73, 5.48, 3.02, 2.07], [244.1, 71.06, 23.39, 8.33, 3.75, 2.18]],
    "bends": [[3.61, 2.28, 1.55, 0.89, 0.47, 0.26], [5.63, 2.65, 1.66, 0.91, 0.47, 0.26], [17.84, 4.92, 2.23, 1.00, 0.48, 0.26],
              [35.83, 9.67, 3.20, 1.14, 0.48, 0.26], [39.47, 12.80, 4.21, 1.40, 0.54, 0.26]]}
CORTA = 1.5                        # lo que pone el cortante de la raíz: como una flexión de 1,5·V/A (de 0 a 1,3 en brazos cortos)
SEGURO = 1.25                      # lo que el tronco flexa a la vez, y lo que se deja una malla
LEJOS = 1.5                        # más allá de estos altos del brazo, la carga ya se ha repartido
SE_ABRE = 1.35                     # lo que tiene que crecer el ancho para que sea un arranque. Con menos, la sección que cruza el
#                                    hueco ya lo da al tirar (se queda corta 1,35 como mucho), y al flexar manda la raíz
MAX_PLANOS = 60
MISMO_SENTIDO = 0.9
CRUZA = 0.26                       # una sección a 15° del eje del hueco como mucho


def cuanto(a: float, t: float, redondo: bool) -> tuple:
    """(al tirar, al flexar): el pico en el borde del hueco entre la tensión de la raíz. `a` y `t`, en altos del brazo."""
    tabla = _REDONDO if redondo else _ALARGADO
    x, y = math.log(min(max(a, _A[0]), 2 * _A[-1])), math.log(min(max(t, _T[0] / 4), _T[-1]))
    return tuple(math.exp(_lineal(np.log(_A), np.log(_T), np.log(np.array(tabla[k])), x, y)) for k in ("strip", "bends"))


def _lineal(xs, ys, z, x: float, y: float) -> float:
    """Entre las cuatro de alrededor; fuera de la tabla, sigue con la pendiente del borde."""
    i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
    j = int(np.clip(np.searchsorted(ys, y) - 1, 0, len(ys) - 2))
    u, v = (x - xs[i]) / (xs[i + 1] - xs[i]), (y - ys[j]) / (ys[j + 1] - ys[j])
    return float((1 - u) * ((1 - v) * z[i, j] + v * z[i, j + 1]) + u * ((1 - v) * z[i + 1, j] + v * z[i + 1, j + 1]))


@dataclass
class _Anillo:
    """Un hueco, en el plano perpendicular a su eje."""
    p: np.ndarray
    eje: np.ndarray
    b1: np.ndarray
    b2: np.ndarray
    fuera: object                  # la cara, sin huecos
    c: np.ndarray                  # sus puntos (2D)
    redondo: bool

    def es_de(self, punto, eje) -> bool:
        """¿Es el agujero de ese tornillo?"""
        v = np.asarray(punto, dtype=float) - self.p
        centro = (self.c.min(axis=0) + self.c.max(axis=0)) / 2
        return abs(float(np.asarray(eje) @ self.eje)) > 0.99 and \
            float(np.hypot(v @ self.b1 - centro[0], v @ self.b2 - centro[1])) < 0.5


@dataclass
class Detras:
    """Un corte con un hueco detrás."""
    corte: object
    alto: np.ndarray               # a lo largo de la pared (2D, en la base del corte)
    medio: float                   # medio alto de la sección
    hondo: np.ndarray              # a lo largo del eje del hueco
    medio_hondo: float
    tira: float
    flexa: float
    eje: np.ndarray


def huecos(cortes: list, malla, aristas, tornillos: list, marcos: list) -> list:
    """[Detras]: por cada corte que va de través, el peor de los huecos que tiene justo detrás, hacia la sujeción. No cuentan los
    de los tornillos (`tornillos`: [(punto, eje, …)]), que es por donde sale la carga, ni los que ya se miran como un marco en
    ese mismo sentido (`marcos`, marco.huecos)."""
    out = []
    los = [h for h in _anillos(malla, aristas) if not any(h.es_de(t[0], t[1]) for t in tornillos)]
    vistos = [(m, h) for m in marcos for h in los if _es_el_del_marco(m, h)] if los else []
    for c in cortes if los else []:
        if not c.fiable or c.rama.maciza.area < 1e-9:
            continue
        ya = [h for m, h in vistos if abs(float(m.cortes[0].n @ c.n)) > MISMO_SENTIDO]
        x = max((y for h in los if not any(h is v for v in ya) for y in [_detras(c, h)] if y is not None),
                key=lambda y: y.flexa, default=None)
        if x is not None:
            out.append(x)
    return out


def _anillos(malla, aristas) -> list:
    from shapely.geometry import Polygon
    planos: dict = {}
    for p0, p1, eje in zip(aristas.p0, aristas.p1, aristas.eje):
        e = eje if eje[np.argmax(np.abs(eje))] > 0 else -eje
        p = (p0 + p1) / 2
        planos.setdefault((*np.round(e, 2), round(float(p @ e) * 2)), (p, e))
        if len(planos) >= MAX_PLANOS:
            break
    out = []
    for p, e in planos.values():
        b1, b2 = GA.base(e)
        for g in GA.cortes(malla, p, e, b1, b2, [0.0])[0]:
            for h in g.interiors:
                out.append(_Anillo(p, e, b1, b2, Polygon(g.exterior.coords), np.asarray(h.coords, dtype=float),
                                   HU.es_redondo(h)))
    return out


def _es_el_del_marco(m, h: _Anillo) -> bool:
    """¿Cruza el corte de en medio del marco ese hueco, entre sus dos lados?"""
    k = len(m.cortes) // 2
    c = m.cortes[k]
    w = m.w[0] * c.e1 + m.w[1] * c.e2
    p = h.p + np.outer(h.c[:, 0], h.b1) + np.outer(h.c[:, 1], h.b2) - c.punto
    s, x = p @ c.n, p @ w
    (x0, _, _, canto0), (x1, _, _, canto1) = ([float(v[k]) for v in lado] for lado in m.lados)
    return s.min() < 0 < s.max() and x0 - canto0 < (x.min() + x.max()) / 2 < x1 + canto1


def _detras(c, h: _Anillo) -> Detras | None:
    from shapely.geometry import LineString, Point, Polygon
    n2 = np.array([c.n @ h.b1, c.n @ h.b2])
    if abs(float(c.n @ h.eje)) > CRUZA:
        return None
    n2 = n2 / np.linalg.norm(n2)
    lat2 = np.array([-n2[1], n2[0]])
    lat = lat2[0] * h.b1 + lat2[1] * h.b2
    alto, hondo = np.array([lat @ c.e1, lat @ c.e2]), np.array([h.eje @ c.e1, h.eje @ c.e2])
    caras = getattr(c.rama.maciza, "geoms", [c.rama.maciza])
    v = np.concatenate([np.asarray(g.exterior.coords, dtype=float) for g in caras])
    v3 = np.array([c.punto @ h.b1 - h.p @ h.b1, c.punto @ h.b2 - h.p @ h.b2])
    z = float((c.punto - h.p) @ h.eje) + v @ hondo
    y = float(v3 @ lat2) + v @ alto
    x0 = float(v3 @ n2)
    if z.min() > 0.5 or z.max() < -0.5:
        return None
    lo, hi = float(y.min()), float(y.max())
    w = hi - lo
    rx, ry = h.c @ n2 - x0, h.c @ lat2
    for sg in _hacia_la_sujecion(c):
        x = sg * rx
        if x.min() <= 1e-3 or x.min() > LEJOS * w:
            continue
        hueco = Polygon(np.c_[x, ry])
        t = LineString([(0.0, lo), (0.0, hi)]).distance(hueco)
        if t > LEJOS * w:
            continue
        # la cara de fuera, vista igual; la raíz tiene que dar al hueco por dentro del material, y el tronco, ser más ancho
        f = np.asarray(h.fuera.exterior.coords)
        fuera = Polygon(np.c_[sg * (f @ n2 - x0), f @ lat2]).buffer(1e-3)
        cerca = hueco.exterior.interpolate(hueco.exterior.project(Point(0.0, (lo + hi) / 2)))
        if not fuera.contains(LineString([(0.0, (lo + hi) / 2), cerca])):
            continue
        medio = (float(x.min()) + float(x.max())) / 2
        cy = (float(ry.min()) + float(ry.max())) / 2
        recta = LineString([(medio, cy - 1e4), (medio, cy + 1e4)]).intersection(fuera)
        ancho = max((g.length for g in getattr(recta, "geoms", [recta]) if g.distance(Point(medio, cy)) < 1e-3), default=0.0)
        if ancho < SE_ABRE * w:
            continue
        tira, flexa = cuanto(float(np.ptp(ry)) / 2 / w, t / w, h.redondo)
        return Detras(c, alto, w / 2, hondo, float(np.ptp(z)) / 2, tira, flexa, h.eje)
    return None


def _hacia_la_sujecion(c) -> tuple:
    s = c.estacion.suelto
    if s is None:
        return 1.0, -1.0                                   # entre dos uniones: a los dos lados
    return (-1.0,) if float((s.centro - c.punto) @ c.n) > 0 else (1.0,)


def dudas(filas: list, los: list, capas, adm_capas: float):
    """`doubt_mpa` de cada sección con un hueco detrás: lo que le falta a su tensión para llegar a la cota en el borde del
    hueco. Si el hueco no va de una capa a otra, su borde tira a través de ellas: cuenta con lo que aguantan así."""
    suya = {id(f["cut"]): f for f in filas}
    for d in los:
        f = suya.get(id(d.corte))
        if f is None or f["sigma_mpa"] is None:
            continue
        sigma = max(d.tira * (abs(k[0]) + abs(float(k[1] @ d.hondo)) * d.medio_hondo) +
                    d.flexa * (abs(float(k[1] @ d.alto)) * d.medio + CORTA * abs(float(k[3] @ d.alto)))
                    for k in f["fields"]) * SEGURO
        if abs(float(d.eje @ capas)) < 0.99:
            sigma *= f["allowable"] / adm_capas
        falta = sigma - f["sigma_mpa"]
        if falta > f.get("doubt_mpa", 0.0):
            f["doubt_mpa"], f["doubt_about"] = falta, "behind"
