"""Lo que `aguanta` mide sobre la forma de una pieza: su malla (la de OCCT, con cadquery) y los cortes planos de esa
malla (trimesh) como polígonos de shapely en una base (e1, e2) del plano.

- Secciones de una pieza: planos perpendiculares a u a las alturas pedidas desde un origen.
- Distancia al borde de un tornillo: planos perpendiculares a su eje; e = distancia del eje al contorno más cercano
  del polígono que lo contiene, sin contar su propio agujero (el anillo interior que rodea al eje). Si el eje no cae
  en ningún polígono ni en ningún agujero, a esa altura está fuera (ranura abierta o sin pieza): None."""

from __future__ import annotations

import numpy as np
from shapely.geometry import Point, Polygon

TOLERANCIA_MALLA = 0.005           # mm: flecha de la malla de OCCT (una cota medida sobre ella puede quedarse
#                                    corta o larga en esto: las comparaciones con un umbral llevan HOLGURA)
HOLGURA = 2 * TOLERANCIA_MALLA
ANGULAR = 0.1                      # rad


def malla(forma):
    """La malla (trimesh) de una forma de OCCT, en el mismo sistema que la forma."""
    import cadquery as cq
    import trimesh

    v, t = cq.Shape.cast(forma).tessellate(TOLERANCIA_MALLA, ANGULAR)
    return trimesh.Trimesh(np.array([(p.x, p.y, p.z) for p in v], dtype=float), np.array(t, dtype=np.int64),
                           process=True)


def base(u) -> tuple:
    """(e1, e2) ortonormales y perpendiculares a u, siempre los mismos para la misma u."""
    u = np.asarray(u, dtype=float)
    u = u / np.linalg.norm(u)
    ref = np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = np.cross(u, ref)
    e1 = e1 / np.linalg.norm(e1)
    return e1, np.cross(u, e1)


def cortes(m, origen, u, e1, e2, alturas) -> list:
    """Por cada altura h, la lista de polígonos (shapely, coordenadas (e1, e2) desde origen + h·u) del corte de la malla
    con el plano perpendicular a u por origen + h·u; lista vacía si no corta. Si el plano pasa justo por una cara, la sección
    es la del lado de −u."""
    origen, u, e1, e2 = (np.asarray(x, dtype=float) for x in (origen, u, e1, e2))
    alturas = [float(h) for h in alturas]
    if not alturas:
        return []
    k = _aristas_de_la_malla(m)
    z = (k.v - origen) @ u
    mano = float(np.cross(e1, e2) @ u)
    out = []
    for h in alturas:
        anillos = k.anillos(z - h)
        if anillos is None:                        # una malla que no cierra bien: la de trimesh, que es más lenta
            out.append(_con_trimesh(m, origen, u, e1, e2, h))
            continue
        centro = origen + h * u
        out.append(_poligonos([np.c_[(a - centro) @ e1, (a - centro) @ e2] for a in anillos], mano))
    return out


class _Aristas:
    """Las aristas de una malla y cuáles tiene cada triángulo, para cortarla por un plano siguiendo los triángulos."""

    def __init__(self, m):
        self.v, f = np.asarray(m.vertices, dtype=float), np.asarray(m.faces)
        self.f0, self.f1, self.f2 = f.T.copy()
        self.de = f[:, [0, 1, 2]]                      # cada lado del triángulo, en su sentido: de[:, k] → a[:, k]
        self.a = f[:, [1, 2, 0]]
        pares = np.sort(np.stack([self.de, self.a], axis=2).reshape(-1, 2), axis=1)
        self.aristas, lados = np.unique(pares, axis=0, return_inverse=True)
        self.lados = lados.reshape(-1, 3)

    def anillos(self, z) -> list | None:
        """Las líneas cerradas (puntos 3D) de la malla donde z = 0, con el material a un lado siempre el mismo; None si alguna
        no cierra."""
        arriba = z >= 0
        uno = arriba[self.f0]
        hay = np.nonzero((uno != arriba[self.f1]) | (uno != arriba[self.f2]))[0]       # los triángulos que cruza el plano
        if not len(hay):
            return []
        de, a = arriba[self.de[hay]], arriba[self.a[hay]]
        entra, sale = self.lados[hay, (~de & a).argmax(axis=1)], self.lados[hay, (de & ~a).argmax(axis=1)]
        ids = np.unique(entra)
        if len(ids) != len(entra) or not np.array_equal(ids, np.unique(sale)):
            return None
        sigue = np.empty(len(ids), dtype=int)
        sigue[np.searchsorted(ids, entra)] = np.searchsorted(ids, sale)
        i, j = self.aristas[ids].T
        t = (z[i] / (z[i] - z[j]))[:, None]
        p = self.v[i] + t * (self.v[j] - self.v[i])
        out, falta, sigue = [], np.ones(len(ids), dtype=bool), sigue.tolist()
        for a in range(len(ids)):
            if not falta[a]:
                continue
            anillo, b = [], a
            while falta[b]:
                falta[b] = False
                anillo.append(b)
                b = sigue[b]
            out.append(p[anillo])
        return out


def _aristas_de_la_malla(m) -> _Aristas:
    if "talos_aristas" not in m.metadata:
        m.metadata["talos_aristas"] = _Aristas(m)
    return m.metadata["talos_aristas"]


def _poligonos(anillos: list, mano: float) -> list:
    """Los polígonos de unas líneas cerradas: por el sentido en que giran, contornos o agujeros."""
    fuera, dentro = [], []
    for q in anillos:
        q = q[np.linalg.norm(q - np.concatenate([q[-1:], q[:-1]]), axis=1) > 1e-9]
        if len(q) < 3:
            continue
        r = q - q[0]
        s = np.concatenate([r[1:], r[:1]])
        area = float(np.sum(r[:, 0] * s[:, 1] - s[:, 0] * r[:, 1])) / -2 * mano
        if abs(area) > 1e-9:
            (fuera if area > 0 else dentro).append((abs(area), q))
    fuera.sort(key=lambda x: x[0])
    hechos = [(Polygon(q), []) for _, q in fuera]
    for _, q in dentro:
        suyo = hechos[0] if len(hechos) == 1 else next((x for x in hechos if x[0].contains(Point(*q[0]))), None)
        if suyo is not None:
            suyo[1].append(q)
    out = []
    for g, huecos in hechos:
        if huecos:
            g = Polygon(g.exterior, huecos)
        if not g.is_valid:
            g = g.buffer(0)
        if not g.is_empty and g.area > 1e-9:
            out.extend(list(g.geoms) if hasattr(g, "geoms") else [g])
    return out


def _con_trimesh(m, origen, u, e1, e2, h: float) -> list:
    [sec] = m.section_multiplane(plane_origin=origen, plane_normal=u, heights=[h])
    if sec is None:
        return []
    a3 = sec.metadata["to_3D"]
    centro = origen + h * u

    def plano(coords):
        xy = np.asarray(coords, dtype=float)
        q = (np.c_[xy, np.zeros(len(xy)), np.ones(len(xy))] @ a3.T)[:, :3] - centro
        return np.c_[q @ e1, q @ e2]
    polis = []
    for p in sec.polygons_full:
        g = Polygon(plano(p.exterior.coords), [plano(x.coords) for x in p.interiors])
        if not g.is_valid:
            g = g.buffer(0)
        if not g.is_empty and g.area > 1e-9:
            polis.extend(list(g.geoms) if hasattr(g, "geoms") else [g])
    return polis


def distancia_al_borde(poligonos: list) -> float | None:
    """La distancia del origen del plano (el eje del tornillo) al contorno más cercano, sin su propio agujero; None si
    el eje no está en ningún polígono ni en ninguno de sus agujeros."""
    q = Point(0.0, 0.0)
    for g in poligonos:
        if g.contains(q):                          # en el material: no hay agujero modelado
            return float(g.boundary.distance(q))
        for i, anillo in enumerate(g.interiors):
            if Polygon(anillo).contains(q):
                otros = [g.exterior] + [x for k, x in enumerate(g.interiors) if k != i]
                return float(min(x.distance(q) for x in otros))
    return None
