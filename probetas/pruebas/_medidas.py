"""Medidas sobre la malla generada, para las pruebas: se lee el STL escrito (float32), no la geometría de partida."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely
import trimesh
from shapely.geometry import LineString, Polygon

# Rejilla a la que se ajustan los extremos de los segmentos del corte antes de unirlos en anillos: dos triángulos que
# comparten arista pueden dar el mismo punto con un último bit distinto.
REJILLA_MM = 1e-9


def leer(ruta: Path) -> trimesh.Trimesh:
    return trimesh.load(str(ruta), file_type="stl", force="mesh")


def seccion(rutas: list[Path], z: float):
    """Material del corte horizontal a la altura `z` de todas las partes: regla par-impar sobre los anillos del corte
    de cada malla, y unión de las partes."""
    partes = []
    for ruta in rutas:
        malla = leer(ruta)
        segmentos = trimesh.intersections.mesh_plane(malla, plane_normal=[0, 0, 1], plane_origin=[0, 0, z])
        lineas = [LineString(np.round(s[:, :2] / REJILLA_MM) * REJILLA_MM) for s in segmentos]
        caras = list(shapely.polygonize(lineas).geoms)
        material = Polygon()
        for cara in caras:
            material = material.symmetric_difference(Polygon(cara.exterior))
        partes.append(material)
    return shapely.union_all(partes)


def perfil_hueco(material) -> list[tuple[float, float, float]]:
    """Tramos (y0, y1, ancho en x) del hueco que queda entre los cuerpos del corte, recorriendo y. El hueco es la
    envolvente convexa menos el material; el ancho es constante entre dos y consecutivas de sus vértices."""
    hueco = material.convex_hull.difference(material)
    ys = sorted({round(y, 9) for g in getattr(hueco, "geoms", [hueco]) for _x, y in g.exterior.coords})
    x0, _y0, x1, _y1 = hueco.bounds
    tramos = []
    for ya, yb in zip(ys, ys[1:]):
        ym = (ya + yb) / 2
        ancho = hueco.intersection(LineString([(x0 - 1, ym), (x1 + 1, ym)])).length
        if tramos and abs(tramos[-1][2] - ancho) < 1e-9 and abs(tramos[-1][1] - ya) < 1e-9:
            tramos[-1] = (tramos[-1][0], yb, ancho)
        else:
            tramos.append((ya, yb, ancho))
    return tramos


def partes_finas(material, radio: float) -> list[Polygon]:
    """Trozos de material más finos que 2·radio: lo que una apertura (erosión y dilatación en inglete) se lleva."""
    abierto = material.buffer(-radio, join_style="mitre").buffer(radio, join_style="mitre")
    resto = material.difference(abierto)
    return [g for g in getattr(resto, "geoms", [resto]) if g.area > 1e-9]


def huecos_interiores(material) -> list[Polygon]:
    return [Polygon(anillo) for g in getattr(material, "geoms", [material]) for anillo in g.interiors]


def lados(poligono) -> tuple[float, float]:
    """(lado corto, lado largo) de la caja del polígono."""
    x0, y0, x1, y1 = poligono.bounds
    return tuple(sorted((x1 - x0, y1 - y0)))
