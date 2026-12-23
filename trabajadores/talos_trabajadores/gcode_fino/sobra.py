"""Comprobación 5, sobra: plástico de pieza fuera del CAD."""

from __future__ import annotations

import numpy as np
import shapely

from .capa import _E, _capa_tramos, _recibo
from .geometria import _abrir, _densificar, _poligonos
from .metodo import AREA_MIN, NO_PIEZA


def comprobar_sobra(capa: dict, piezas_capa: list, S_cad, finos) -> list:
    """Plástico de pieza (sin soporte, borde, falda, planchado, Custom) que queda a más de tolerancia_sobra del CAD
    (todas las partes del 3MF) y fuera de los huecos finos (esos los mira huecos), tras abrir con detalle_min: capa
    corrida, agujero ≥ hueco_min que se cierra o encoge, contorno que sale fuera."""
    U = _E["umbrales"]
    tol = U["tolerancia_sobra"]["valor"]
    e = U["detalle_min"]["valor"] / 2
    T, tipo, lin, arbol = _capa_tramos(capa["n"])
    if arbol is None or S_cad.is_empty:
        return []
    k = np.flatnonzero(~np.isin(tipo, list(NO_PIEZA)))
    if not len(k):
        return []
    wmax = float(T[k, 4].max())
    Sx = S_cad.buffer(tol - wmax / 2, quad_segs=6)
    shapely.prepare(Sx)
    resto = k[~shapely.contains(Sx, lin[k])] if not Sx.is_empty else k
    if not len(resto):
        return []
    M = shapely.union_all(shapely.buffer(lin[resto], T[resto, 4] / 2, quad_segs=6))
    fuera = M.difference(S_cad)
    if not finos.is_empty:
        fuera = fuera.difference(finos)
    fuera = _abrir(fuera, e)                     # primero la apertura (más ancho que detalle_min) …
    if not fuera.is_empty:
        fuera = fuera.difference(S_cad.buffer(tol, quad_segs=6))     # … luego la tolerancia (como en detalle)
    out = []
    for comp in _poligonos(fuera):
        if comp.area < AREA_MIN:
            continue
        pts = _densificar(comp, 0.02)
        dmax = float(shapely.distance(S_cad, shapely.points(pts)).max()) if len(pts) else tol
        jn = resto[int(np.argmin(shapely.distance(lin[resto], comp.representative_point())))]
        pz = min(piezas_capa, key=lambda q: q[1].distance(comp))[0] if piezas_capa else None
        mic = shapely.maximum_inscribed_circle(comp, 0.005)
        rp = comp.representative_point()
        out.append(_recibo("sobra", tol, round(dmax, 3), "mm of plastic outside the CAD", capa, pz, rp.x, rp.y,
                           tipo[jn], {"area_mm2": round(comp.area, 4), "ancho_trozo_mm": round(2 * mic.length, 3),
                                      "tolerancia_aplicada_mm": round(tol, 3),
                                      "caja_cama": [round(v, 2) for v in comp.bounds]}))
    return out
