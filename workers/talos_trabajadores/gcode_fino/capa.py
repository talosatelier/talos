"""Estado de la capa que se está mirando y lo que comparten las comprobaciones: cordones de la capa con su árbol,
cordones cerca de una zona, plástico engordado, corte de una pieza a una altura y el recibo de un hallazgo.

`_E` se rellena en `analisis.analizar` antes de repartir capas entre procesos (con `fork`, cada hijo hereda una
copia)."""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Polygon

from .geometria import _solo_area, seccion

_E: dict = {}


def _capa_tramos(n: int):
    """(T (k×5: x0 y0 x1 y1 ancho), tipo (k, textos), lineas shapely, árbol STRtree) de la capa n."""
    c = _E["cache_capa"]
    if c.get("n") != n:
        T, tipo, obj = _E["tramos"].get(n, (np.empty((0, 5)), np.empty(0, object), None))
        lin = shapely.linestrings(np.stack([T[:, 0:2], T[:, 2:4]], axis=1)) if len(T) else np.empty(0, object)
        arbol = shapely.STRtree(lin) if len(T) else None
        c.clear()
        c.update(n=n, T=T, tipo=tipo, lin=lin, arbol=arbol, obj=obj)
    return c["T"], c["tipo"], c["lin"], c["arbol"]


def _de_la_pieza(idx: np.ndarray, pieza: dict | None) -> np.ndarray:
    """Solo los tramos del objeto de la pieza, si el G-code etiqueta los objetos; si no, todos."""
    obj = _E["cache_capa"].get("obj")
    if pieza is None or obj is None or not pieza.get("etiqueta") or not len(idx):
        return idx
    return idx[obj[idx] == pieza["etiqueta"]]


def _cerca(geom, margen: float, excluir: set, pieza: dict | None = None):
    T, tipo, lin, arbol = _capa_tramos(_E["n_actual"])
    if arbol is None or geom.is_empty:
        return np.empty(0, int)
    idx = arbol.query(geom.buffer(margen) if margen > 0 else geom, predicate="intersects")
    if not len(idx):
        return idx
    return _de_la_pieza(np.sort(idx[~np.isin(tipo[idx], list(excluir))]), pieza)


def _union(idx: np.ndarray, extra: float = 0.0):
    T, tipo, lin, arbol = _capa_tramos(_E["n_actual"])
    if not len(idx):
        return Polygon()
    return shapely.union_all(shapely.buffer(lin[idx], T[idx, 4] / 2 + extra, quad_segs=6))


def _a_cad(pieza: dict, x: float, y: float, z: float) -> list:
    Ti = pieza["T_inv"]
    p = Ti @ np.array([x, y, z, 1.0])
    return [round(float(p[0]), 3), round(float(p[1]), 3)]


def _z_cad(pieza: dict, x: float, y: float, z: float) -> float:
    return round(float((pieza["T_inv"] @ np.array([x, y, z, 1.0]))[2]), 4)


def _recibo(regla, umbral, medido, unidad, capa, pieza, x, y, tipo, detalle) -> dict:
    return {"regla": regla, "umbral": umbral, "medido": medido, "unidad": unidad, "capa": capa["n"],
            "z": round(capa["z"], 4), "z_corte": round(capa["zmid"], 4),
            "z_cad": _z_cad(pieza, x, y, capa["zmid"]) if pieza else None,
            "xy": _a_cad(pieza, x, y, capa["zmid"]) if pieza else None,
            "xy_cama": [round(float(x), 3), round(float(y), 3)], "pieza": pieza["nombre"] if pieza else None,
            "parte_3mf": pieza.get("parte_3mf") if pieza else None, "tipo_de_linea": tipo, "detalle": detalle}


def _seccion_z(p: dict, z: float):
    """Corte de la pieza a la altura z, simplificado a simplifica_contorno, con caché por proceso (las capas vecinas
    comparten cortes)."""
    c = _E.setdefault("secciones", {})
    k = (p["nombre"], round(z, 6))
    if k not in c:
        if len(c) > 64:
            c.clear()
        S = seccion(p["malla"], z) if p["zmin"] < z < p["zmax"] else Polygon()
        # simplificado a resolution/2 (el laminador simplifica a resolution): 65.536 lados → 134, Δárea 0,08 mm²
        c[k] = _solo_area(shapely.simplify(S, _E["umbrales"]["simplifica_contorno"]["valor"])) if not S.is_empty else S
    return c[k]
