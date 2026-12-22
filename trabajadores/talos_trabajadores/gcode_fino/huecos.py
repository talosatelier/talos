"""Comprobación 2, huecos: huecos del CAD más estrechos que hueco_min y cuánto de su línea media tapan los cordones."""

from __future__ import annotations

import math

import numpy as np
import shapely

from .capa import _E, _capa_tramos, _cerca, _recibo, _union
from .geometria import _poligonos, eje_medio
from .metodo import ANGULO_CUNA, ANGULO_ENFRENTADO, AREA_MIN, NO_SOLDADURA


def _borde_con_tangentes(geom, paso: float) -> tuple:
    """Puntos medios de los lados del contorno (troceado a ≤ paso) y la tangente unitaria de cada lado. Fuera los lados
    de menos de 1 µm (los redondeos de la apertura de 1e-5 en huecos_cad: dirección cualquiera, pegados al CAD)."""
    pts, tans = [], []
    for p in _poligonos(shapely.segmentize(geom, paso)):
        for r in [p.exterior, *p.interiors]:
            c = np.asarray(r.coords)[:, :2]
            if len(c) < 3:
                continue
            s = c[1:] - c[:-1]
            L = np.linalg.norm(s, axis=1)
            ok = L > 1e-3
            pts.append(((c[1:] + c[:-1]) / 2)[ok])
            tans.append((s[ok] / L[ok, None]))
    if not pts:
        return np.empty((0, 2)), np.empty((0, 2))
    return np.vstack(pts), np.vstack(tans)


def paredes_enfrentadas(comp, S_loc, hueco_min: float, punta_min: float = 0.024) -> np.ndarray:
    """Distancias entre trozos de pared del CAD (borde de S_loc) enfrentados a través del hueco `comp`, a menos de
    hueco_min: pares p, q del borde con CAD con el segmento pq casi perpendicular a las dos paredes
    (|t·u| ≤ sin((180 − ANGULO_ENFRENTADO)/2) en p y en q) y su punto medio dentro del hueco; o, entre 30° y
    180 − ANGULO_CUNA, pares cuya distancia nunca baja de punta_min (punta abierta: cuña entre dos paredes que no se
    juntan). Por punto del borde, la distancia a su pareja más de frente. Vacío = relleno de esquina del cierre
    (rincón cerrado); una ranura, una rendija, un agujero o una cuña tienen pares, aunque sean someros."""
    from scipy.spatial import cKDTree
    ancho_est = 2 * comp.area / max(comp.length, 1e-9) * 2
    paso = float(np.clip(ancho_est / 3, 0.003, 0.03))
    P, Tn = _borde_con_tangentes(comp, paso)
    if len(P) < 2:
        return np.empty(0)
    en_cad = shapely.distance(S_loc, shapely.points(P)) < 2e-5       # la apertura de huecos_cad es de 1e-5
    P, Tn = P[en_cad], Tn[en_cad]
    if len(P) < 2:
        return np.empty(0)
    pares = cKDTree(P).query_pairs(hueco_min, output_type="ndarray")
    if not len(pares):
        return np.empty(0)
    i, j = pares[:, 0], pares[:, 1]
    u = P[j] - P[i]
    L = np.linalg.norm(u, axis=1)
    ok = L > 1e-3     # un punto del arco del cierre pegado a la pared «se enfrenta» con el de debajo a 1e-5
    i, j, L, u = i[ok], j[ok], L[ok], u[ok] / L[ok, None]
    c = math.sin(math.radians((180.0 - ANGULO_ENFRENTADO) / 2))
    c_cuna = math.sin(math.radians((180.0 - ANGULO_CUNA) / 2))
    nota = np.maximum(np.abs((Tn[i] * u).sum(1)), np.abs((Tn[j] * u).sum(1)))
    ok = nota <= c_cuna
    i, j, L, nota = i[ok], j[ok], L[ok], nota[ok]
    if not len(i):
        return np.empty(0)
    mid = (P[i] + P[j]) / 2
    shapely.prepare(comp)
    ok = shapely.contains_xy(comp, mid[:, 0], mid[:, 1])
    i, j, L, nota = i[ok], j[ok], L[ok], nota[ok]
    if not len(i):
        return np.empty(0)
    if not (nota <= c).any() and L.min() < punta_min:
        return np.empty(0)          # rincón cerrado de 30–55°: las paredes se juntan (relleno de esquina)
    # por punto, la pareja más de frente (la más perpendicular a las dos paredes): su distancia es el ancho ahí
    k = np.r_[i, j]
    o = np.lexsort((np.r_[nota, nota], k))
    k, Lk = k[o], np.r_[L, L][o]
    primero = np.r_[True, k[1:] != k[:-1]]
    return Lk[primero]


def huecos_cad_con_ancho(S, hueco_min: float, punta_min: float = 0.024) -> list:
    """[(hueco, ancho)]: huecos de la sección más estrechos que hueco_min (cierre con radio hueco_min/2 menos el
    corte) que tienen paredes del CAD enfrentadas a través de ellos (paredes_enfrentadas); ancho = mediana de las
    distancias entre paredes enfrentadas. Los rellenos de esquina del cierre no tienen pares y se quitan."""
    r = hueco_min / 2
    cerrado = S.buffer(r, quad_segs=16).buffer(-r, quad_segs=16)
    # apertura de 1e-5 mm: quita las láminas de ancho nulo que deja la resta a lo largo de los lados del corte
    # (medido: una cuña de 10 mm salía como un polígono no válido pegado a todo su lado inclinado)
    G_ = cerrado.difference(S).buffer(-1e-5, quad_segs=2).buffer(1e-5, quad_segs=2)
    out = []
    for comp in _poligonos(G_):
        if comp.area < AREA_MIN:
            continue
        x0, y0, x1, y1 = comp.bounds
        S_loc = S.intersection(shapely.box(x0 - hueco_min, y0 - hueco_min, x1 + hueco_min, y1 + hueco_min))
        d = paredes_enfrentadas(comp, S_loc, hueco_min, punta_min)
        if len(d):
            out.append((comp, float(np.median(d))))
    return out


def huecos_cad(S, hueco_min: float, punta_min: float = 0.024) -> list:
    return [c for c, _ in huecos_cad_con_ancho(S, hueco_min, punta_min)]


def comprobar_huecos(capa: dict, piezas_capa: list, S_all) -> list:
    U = _E["umbrales"]
    hmin = U["hueco_min"]["valor"]
    cierre = U["cierre_laminador"]["valor"]
    ruido = U["ancho_hueco_ruido"]["valor"]
    l_ruido = U["largo_hueco_ruido"]["valor"]
    out = []
    for comp, ancho in huecos_cad_con_ancho(S_all, hmin, ruido):
        x0, y0, x1, y1 = comp.bounds
        caja = shapely.box(x0 - 1, y0 - 1, x1 + 1, y1 + 1)
        S_loc = S_all.intersection(caja)
        ancho_est = 2 * comp.area / max(comp.length, 1e-9) * 2
        paso = float(np.clip(ancho_est / 5, 0.004, 0.02))
        mic = shapely.maximum_inscribed_circle(comp, float(np.clip(ancho_est / 40, 1e-4, 0.005)))
        c0, r_ins = np.asarray(mic.coords[0]), float(mic.length)
        em = eje_medio(comp, paso, 120.0)
        L_eje = 0.0
        if em is not None:
            a_, b_, v0, v1 = em
            # solo crestas entre dos paredes del CAD (no entre el CAD y la boca libre del cierre)
            cad = ((shapely.distance(S_loc, shapely.points(a_)) < 1e-4) &
                   (shapely.distance(S_loc, shapely.points(b_)) < 1e-4))
            v0, v1 = v0[cad], v1[cad]
            L = np.linalg.norm(v1 - v0, axis=1)
            L_eje = float(L.sum())
        compacto = L_eje < max(ancho, 2 * r_ins)
        if compacto:
            # agujero redondo o cuadrado, ranura somera: eje medio nulo o más corto que el ancho → el círculo inscrito
            pts, peso, hw = c0[None], np.array([2 * r_ins]), np.array([r_ins])
        else:
            nseg = np.maximum(1, np.ceil(L / 0.01).astype(int))
            tt = np.concatenate([(np.arange(k) + 0.5) / k for k in nseg])
            rep = np.repeat(np.arange(len(L)), nseg)
            pts = v0[rep] + (v1[rep] - v0[rep]) * tt[:, None]
            peso = (L / nseg)[rep]
            hw = shapely.distance(S_loc, shapely.points(pts)) if not S_loc.is_empty else np.zeros(len(pts))
        largo = float(peso.sum())
        # ancho a lo largo de la línea media (2 × distancia al CAD), sin redondear; compacto (sin línea media): el
        # ancho entre paredes enfrentadas (la mediana), no el círculo inscrito, que en una muesca somera es la
        # profundidad (medido: muescas de 0,3 con círculo de 0,10–0,19)
        lim_imp = _E.get("hueco_min_imprimible")
        amin = float(ancho) if compacto else float(2 * hw.min())
        if lim_imp is None:
            bajo = None
        else:
            bajo = (largo if ancho < lim_imp else 0.0) if compacto else float(peso[2 * hw < lim_imp].sum())
        if 2 * float(hw.max()) < ruido and largo < l_ruido:
            _E["descartes"]["huecos"] += 1
            _E["descartes_huecos"].append((round(float(2 * hw.max()), 4), round(largo, 4)))
            continue
        idx = _cerca(comp, 0.5, NO_SOLDADURA)
        M = _union(idx)
        if M.is_empty:
            sold = np.zeros(len(pts), bool)
            frac = 0.0
        elif compacto:
            # parte del círculo inscrito tapada por plástico: ≥ 0,95 soldado, ≥ 0,5 soldado_parcial
            disco = shapely.Point(c0).buffer(r_ins, quad_segs=16)
            frac = disco.intersection(M).area / disco.area
            frac = frac if frac >= 0.5 else 0.0
            sold = np.array([frac > 0])
        else:
            shapely.prepare(M)
            dentro = shapely.contains_xy(M, pts[:, 0], pts[:, 1])
            sold = dentro & (shapely.distance(M.boundary, shapely.points(pts)) >= hw - 1e-4)
        mm_sold = round(float(frac * largo if compacto else peso[sold].sum()), 3)
        if mm_sold == 0:
            estado = "abierto"
        elif largo > 0 and mm_sold >= 0.95 * largo:
            estado = "soldado"
        else:
            estado = "soldado_parcial"
        tipos = None
        if sold.any() and len(idx):
            T, tipo, lin, _ = _capa_tramos(capa["n"])
            ps = comp if compacto else shapely.points(pts[sold])
            tipos = sorted({tipo[j] for j in idx if shapely.intersects(lin[j].buffer(T[j, 4] / 2), ps).any()})
        cerca = [p for p, Sp in piezas_capa if Sp.distance(comp) < 0.01]
        pz = cerca[0] if cerca else (piezas_capa[0][0] if piezas_capa else None)
        if sold.any() and not compacto:
            ps_ = pts[sold]
            xy = ps_[int(np.argmin(np.linalg.norm(ps_ - ps_.mean(0), axis=1)))]   # sobre lo soldado
        else:
            xy = c0
        h = _recibo("huecos", hmin, mm_sold, "mm de línea media soldados", capa, pz, xy[0], xy[1], tipos,
                    {"estado": estado, "ancho_hueco_mm": round(ancho, 3), "ancho_hueco_min_mm": amin,
                     "largo_bajo_imprimible_mm": None if bajo is None else round(bajo, 3),
                     "ancho_max_mm": round(float(max(2 * hw.max(), 2 * r_ins)), 3),
                     "ancho_circulo_inscrito_mm": round(2 * r_ins, 3),
                     "menor_que_cierre_del_laminador": bool(cierre and ancho < 2 * cierre),
                     "largo_linea_media_mm": round(largo, 3), "area_mm2": round(comp.area, 4),
                     "forma": "compacto (círculo inscrito)" if compacto else "alargado (línea media)",
                     "piezas": [p["nombre"] for p in cerca]})
        out.append(h)
    return out
