"""Geometría en planta: cortes del CAD por capa, contornos densificados, eje medio por Voronoi, grupos de puntos
cercanos y distancias al borde."""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon


def _poligonos(g) -> list:
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    if hasattr(g, "geoms"):
        return [p for x in g.geoms for p in _poligonos(x)]
    return []


def _solo_area(g):
    ps = [p for p in _poligonos(g) if p.area > 0]
    if not ps:
        return Polygon()
    return ps[0] if len(ps) == 1 else MultiPolygon(ps)


EN_EL_PLANO = 1e-6     # mm: una cara horizontal a menos de esto del plano de corte está en él
BAJO_EL_PLANO = 1e-4   # mm: entonces se corta esto más abajo


def seccion(malla, zmid: float):
    """Corte del CAD (ya en la cama) a media altura de la capa: (Multi)Polygon en x, y de la cama. Con una cara
    horizontal justo en el plano (fuera de C7, revisión C7-R S14), el corte va BAJO_EL_PLANO más abajo: Bambu Studio
    02.08.02.61 imprime en esa capa lo que hay debajo de la cara, sea de arriba (escalón a 5,1 con capas de 0,2: lleva la
    base) o de abajo (mesa a 5,1: no lleva el tablero), medido el 30-11-2026; el corte justo en la cara daba «sobra» de
    14 mm o «detalle» falsos."""
    if len(malla.faces):
        zc = malla.vertices[malla.faces][:, :, 2]
        if np.any(np.all(np.abs(zc - zmid) < EN_EL_PLANO, axis=1)):
            zmid = zmid - BAJO_EL_PLANO
    sec = malla.section(plane_origin=[0.0, 0.0, zmid], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        return Polygon()
    p2, _ = sec.to_2D(to_2D=np.eye(4))
    ps = [shapely.make_valid(p) for p in p2.polygons_full]
    if not ps:
        return Polygon()
    return _solo_area(shapely.union_all(ps))


def _densificar(geom, paso: float) -> np.ndarray:
    g2 = shapely.segmentize(geom, paso)
    pts = []
    for p in _poligonos(g2):
        for r in [p.exterior, *p.interiors]:
            c = np.asarray(r.coords)[:-1, :2]
            if len(c):
                pts.append(c)
    return np.vstack(pts) if pts else np.empty((0, 2))


def eje_medio(geom, paso: float, ang_min: float):
    """Crestas de Voronoi de los puntos del contorno con los dos puntos generadores enfrentados (≥ ang_min vistos
    desde la cresta) y la cresta dentro de `geom`: (a, b, v0, v1) arrays; a, b en el borde, v0-v1 la cresta."""
    from scipy.spatial import Voronoi
    P = _densificar(geom, paso)
    if len(P) < 5:
        return None
    P = np.unique(np.round(P, 7), axis=0)
    if len(P) < 5:
        return None
    try:
        vor = Voronoi(P)
    except Exception:  # noqa: BLE001 — puntos degenerados (todos en línea)
        return None
    rp = vor.ridge_points
    rv = np.asarray(vor.ridge_vertices)
    fin = (rv >= 0).all(1)
    rp, rv = rp[fin], rv[fin]
    v0, v1 = vor.vertices[rv[:, 0]], vor.vertices[rv[:, 1]]
    m = (v0 + v1) / 2
    a, b = P[rp[:, 0]], P[rp[:, 1]]
    ua, ub = a - m, b - m
    cosang = (ua * ub).sum(1) / (np.linalg.norm(ua, axis=1) * np.linalg.norm(ub, axis=1) + 1e-15)
    sel = cosang <= math.cos(math.radians(ang_min))
    if not sel.any():
        return None
    a, b, v0, v1, m = a[sel], b[sel], v0[sel], v1[sel], m[sel]
    shapely.prepare(geom)
    dentro = (shapely.contains_xy(geom, v0[:, 0], v0[:, 1]) & shapely.contains_xy(geom, v1[:, 0], v1[:, 1]))
    if not dentro.any():
        return None
    return a[dentro], b[dentro], v0[dentro], v1[dentro]


def _grupos(puntos: np.ndarray, radio: float) -> np.ndarray:
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    if len(puntos) == 0:
        return np.empty(0, int)
    pares = cKDTree(puntos).query_pairs(radio, output_type="ndarray")
    n = len(puntos)
    if not len(pares):
        return np.arange(n)
    g = coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(n, n))
    return connected_components(g, directed=False)[1]


def _dist_borde(geom, pts: np.ndarray) -> np.ndarray:
    """Distancia de cada punto al contorno de geom: árbol de los lados del contorno (O(m log n), no O(m·n))."""
    segs = []
    for p in _poligonos(geom):
        for r in [p.exterior, *p.interiors]:
            c = np.asarray(r.coords)[:, :2]
            segs.append(np.stack([c[:-1], c[1:]], axis=1))
    if not segs or not len(pts):
        return np.full(len(pts), np.inf)
    lin = shapely.linestrings(np.vstack(segs))
    _, d = shapely.STRtree(lin).query_nearest(shapely.points(pts), return_distance=True, all_matches=False)
    return d


def _abrir(g, e: float):
    return g.buffer(-e, quad_segs=6).buffer(e, quad_segs=6) if e > 0 and not g.is_empty else g
