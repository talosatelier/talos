"""La forma de un hueco con material alrededor, vista de perfil (encargo C13, D-196): un agujero redondo, una ranura, una
ventana. Se mide su anillo entero en el corte, no la arista por la que se llegó a él: así da igual dónde caiga la costura de
la malla o cómo esté girada la pieza.

Coordenadas del perfil: t, a lo largo del material; w, a lo ancho y hacia fuera del material en el punto mirado (el origen).

Unidades: mm."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EN_EL_BORDE_MM = 0.06              # el punto está en el anillo si cae a esto o menos de él
REDONDO = 0.04                     # sus puntos se apartan de un círculo menos de esto de su radio
K_MIN, K_MAX = 0.5, 10.0           # validez de la fórmula del hueco elíptico (Pilkey)
ESQUINA_A, ESQUINA_B = 0.70, 0.4555    # k de un lado recto con esquinas redondas: 0,7·(a/r)^0,4555 (D-196)


@dataclass
class Forma:
    """Un hueco. `a`, su medio ancho; `al_centro`, del punto a su centro, a lo ancho; `k`, el de su elipse equivalente;
    `lados`, lo largo entre lo ancho; `cerca` y `lejos`, el material entre él y los bordes, del lado del punto y del otro;
    `vecinos`, de cada uno de los otros, (lo que hay hasta él, cuánto de lado está: 0 en fila con la carga, 1 a su lado; lo
    que la sección por el centro de este descuenta ya por los que corta, o 1 si a él no lo corta)."""
    a: float
    al_centro: float
    k: float
    lados: float
    cerca: float
    lejos: float
    vecinos: list
    detras: float                  # el material que hay detrás de él, a lo largo: el menor de los dos lados
    redondo: bool
    vale: bool                     # dentro del intervalo de las fórmulas

    @property
    def ancho(self) -> float:
        return 2 * self.a + self.cerca + self.lejos


def en(perfil: list):
    """(polígono, anillo) del hueco interior que pasa por el origen del perfil; None si no hay."""
    from shapely.geometry import Point
    o = Point(0.0, 0.0)
    return min(((g, h) for g in perfil for h in g.interiors if h.distance(o) <= EN_EL_BORDE_MM),
               key=lambda x: x[1].distance(o), default=None)


def forma(perfil: list, g, anillo, radio: float, tramos) -> Forma | None:
    """La del hueco `anillo` de la cara `g`. `radio`: el de su punta (en una esquina viva, el de la entalla que la
    representa). `tramos(polígonos, a, b)`: los trozos de la recta a→b con material. None si no se le ve el ancho."""
    c = np.asarray(anillo.coords, dtype=float)[:-1]
    lo, hi = float(c[:, 1].min()), float(c[:, 1].max())
    a = (hi - lo) / 2
    if a < 1e-6:
        return None
    largo = float(np.ptp(c[:, 0]))
    redondo = _redondo(c)
    k = 1.0 if redondo else _k(c, a, lo, radio)
    lados = 1.0 if redondo else max(largo, 1e-6) / (2 * a)
    cerca, lejos = _al_borde(g, c, lo, hi, tramos)
    t0 = (float(c[:, 0].min()) + float(c[:, 0].max())) / 2
    solo = cerca + lejos
    queda = sum(y - x for x, y in tramos(perfil, (t0, lo - cerca), (t0, hi + lejos)))
    vecinos = []
    for h in (h for q in perfil for h in q.interiors if h is not anillo and h.distance(anillo) > 1e-9):
        v = np.array(h.envelope.centroid.coords[0]) - np.array(anillo.envelope.centroid.coords[0])
        cortado = h.bounds[0] < t0 < h.bounds[2]
        vecinos.append((h.distance(anillo), float(v[1] ** 2 / max(float(v @ v), 1e-12)),
                        min(1.0, queda / solo) if cortado and solo > 0 else 1.0))
    return Forma(a, (lo + hi) / 2, min(max(k, K_MIN), K_MAX), lados, cerca, lejos, vecinos,
                 _detras(g, c, (lo + hi) / 2, tramos), redondo, k <= K_MAX * 1.001)


def dentro(anillo, punto) -> bool:
    from shapely.geometry import Polygon
    return Polygon(anillo).contains(punto)


def es_redondo(anillo) -> bool:
    return _redondo(np.asarray(anillo.coords, dtype=float)[:-1])


def _redondo(c: np.ndarray) -> bool:
    if len(c) < 6:
        return False
    d = np.roll(c, -1, axis=0) - c
    largo = np.linalg.norm(d, axis=1)
    medio = c + d / 2
    centro = (medio * largo[:, None]).sum(axis=0) / largo.sum()
    r = np.linalg.norm(np.r_[c, medio] - centro, axis=1)
    return float(np.ptp(r)) <= 2 * REDONDO * float(r.mean())


def _k(c: np.ndarray, a: float, lo: float, radio: float) -> float:
    """El de la elipse equivalente: √(a/r) si la punta es redonda. Con un lado recto a lo largo del material, la tensión se
    reparte en él y sube menos: 0,7·(a/r)^0,4555 cuando mide dos radios o más (ajustado con un cálculo plano: de −2 a
    +22 % en 13 ventanas)."""
    punta = math.sqrt(a / radio)
    cerca = np.abs(c[:, 1] - lo) <= max(0.02, 0.01 * a)
    sig = np.roll(cerca, -1)
    recto = float(np.abs(np.roll(c[:, 0], -1) - c[:, 0])[cerca & sig].sum())
    x = min(max((recto - 0.3 * radio) / (2 * radio), 0.0), 1.0)
    return (1 - x) * punta + x * min(punta, ESQUINA_A * (a / radio) ** ESQUINA_B)


def _detras(g, c: np.ndarray, w: float, tramos) -> float:
    from shapely.geometry import Polygon
    llena = [Polygon(g.exterior.coords)]
    out = []
    for t, sg in ((float(c[:, 0].min()), -1.0), (float(c[:, 0].max()), 1.0)):
        x = [y for x, y in tramos(llena, (t, w), (t + sg * 1e4, w)) if x <= 1e-6]
        out.append(x[0] if x else 0.0)
    return min(out)


def _al_borde(g, c: np.ndarray, lo: float, hi: float, tramos) -> tuple:
    """Lo que hay de material a los dos lados del hueco, en sus dos puntas, hasta el borde de fuera de la cara: los demás
    huecos los descuenta la sección neta."""
    from shapely.geometry import Polygon
    llena = [Polygon(g.exterior.coords)]
    out = []
    for w, sg in ((lo, -1.0), (hi, 1.0)):
        t = float(c[np.abs(c[:, 1] - w) <= 1e-6, 0].mean())
        x = [y for x, y in tramos(llena, (t, w), (t, w + sg * 1e4)) if x <= 1e-6]
        out.append(x[0] if x else 0.0)
    return out[0], out[1]
