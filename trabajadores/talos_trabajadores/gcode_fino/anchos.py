"""Comprobación 6, anchos: tramos con `; LINE_WIDTH:` por debajo de ancho_min, por capa y tipo de línea."""

from __future__ import annotations

import numpy as np
import shapely

from .capa import _E, _capa_tramos, _recibo
from .metodo import NO_ANCHO


def comprobar_anchos(capa: dict, piezas_capa: list, cajas: list) -> list:
    U = _E["umbrales"]
    amin = U["ancho_min"]["valor"]
    T, tipo, lin, _ = _capa_tramos(capa["n"])
    if not len(T):
        return []
    xm, ym = (T[:, 0] + T[:, 2]) / 2, (T[:, 1] + T[:, 3]) / 2
    sel = (T[:, 4] < amin) & ~np.isin(tipo, list(NO_ANCHO))
    if not sel.any():
        return []
    dentro = np.zeros(len(T), bool)
    for x0, y0, x1, y1 in cajas:
        dentro |= (xm >= x0 - 1) & (xm <= x1 + 1) & (ym >= y0 - 1) & (ym <= y1 + 1)
    sel &= dentro
    out = []
    largo = np.hypot(T[:, 2] - T[:, 0], T[:, 3] - T[:, 1])
    for ti in sorted(set(tipo[sel].tolist())):
        k = np.flatnonzero(sel & (tipo == ti))
        j = k[np.argmin(T[k, 4])]
        p = shapely.Point(xm[j], ym[j])
        pz = min(piezas_capa, key=lambda q: q[1].distance(p))[0] if piezas_capa else None
        out.append(_recibo("anchos", amin, round(float(T[j, 4]), 4), "mm de ancho de línea", capa, pz, xm[j], ym[j], ti,
                           {"n_tramos": int(len(k)), "largo_mm": round(float(largo[k].sum()), 3),
                            "caja_cama": [round(float(v), 2) for v in (xm[k].min(), ym[k].min(), xm[k].max(),
                                                                       ym[k].max())]}))
    return out
