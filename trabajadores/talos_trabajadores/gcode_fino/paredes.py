"""Comprobación 1, paredes: perímetros completos que cruzan cada transversal de las zonas finas de la sección."""

from __future__ import annotations

import math

import numpy as np
import shapely

from .capa import _E, _capa_tramos, _recibo
from .geometria import _dist_borde, _grupos, _poligonos, eje_medio
from .metodo import ANGULO_OPUESTO, DEDUP_CRUCE, NO_PIEZA, PASO_BORDE


def _cruces(a: np.ndarray, b: np.ndarray, n: int, pieza: dict | None = None) -> tuple:
    """Cordones de pieza (sin soporte, borde, falda, planchado, Custom) que cruzan cada transversal a–b de la capa n;
    dos cruces a < DEDUP_CRUCE en la misma transversal son el mismo cordón. (ii transversal, jj tramo)."""
    T, tipo, lin, arbol = _capa_tramos(n)
    if arbol is None or not len(a):
        return np.empty(0, int), np.empty(0, int)
    trans = shapely.linestrings(np.stack([a, b], axis=1))
    i, j = arbol.query(trans, predicate="intersects")
    ok = ~np.isin(tipo[j], list(NO_PIEZA))
    obj = _E["cache_capa"].get("obj")
    if pieza is not None and pieza.get("etiqueta") and obj is not None:
        ok &= obj[j] == pieza["etiqueta"]
    i, j = i[ok], j[ok]
    if not len(i):
        return i, j
    P, r = a[i], b[i] - a[i]
    Q, s = T[j, 0:2], T[j, 2:4] - T[j, 0:2]
    den = r[:, 0] * s[:, 1] - r[:, 1] * s[:, 0]
    qp = Q - P
    rr = (r * r).sum(1)
    u_par = ((Q + s / 2 - P) * r).sum(1) / np.where(rr > 0, rr, 1)
    u = np.where(np.abs(den) > 1e-12, (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / np.where(
        np.abs(den) > 1e-12, den, 1), u_par)
    pos = np.clip(u, 0, 1) * np.sqrt(rr)
    o = np.lexsort((pos, i))
    i, j, pos = i[o], j[o], pos[o]
    nuevo = np.r_[True, (i[1:] != i[:-1]) | (np.diff(pos) > DEDUP_CRUCE)]
    return i[nuevo], j[nuevo]


def _conteo(ii: np.ndarray, jj: np.ndarray, n_trans: int, n: int) -> dict:
    """Por transversal: perímetros completos (ancho ≥ min_bead_width y, salvo relleno_cuenta, que no sea Gap
    infill), rellenos de hueco, todos los cruces y suma de anchos."""
    U = _E["umbrales"]
    T, tipo, _, _ = _capa_tramos(n)
    w = T[jj, 4] if len(jj) else np.empty(0)
    rell = (tipo[jj] == "Gap infill") if len(jj) else np.empty(0, bool)
    completo = (w >= U["ancho_cordon_min"]["valor"]) & (U["relleno_cuenta"]["valor"] | ~rell)
    return {"full": np.bincount(ii[completo], minlength=n_trans), "rell": np.bincount(ii[rell], minlength=n_trans),
            "todos": np.bincount(ii, minlength=n_trans), "suma": np.bincount(ii, weights=w, minlength=n_trans)}


def _recibo_pared(capa, pieza, forma, k, kk, m, t, L, cnt, ii, jj) -> dict:
    U = _E["umbrales"]
    T, tipo, _, _ = _capa_tramos(capa["n"])
    en = np.isin(ii, k)
    aqui = ii == kk
    return _recibo(
        "paredes", U["umbral_lineas"]["valor"], int(np.median(cnt["full"][k])), "cordones", capa, pieza,
        m[kk, 0], m[kk, 1], sorted(set(tipo[jj[en]].tolist())),
        {"forma": forma, "grosor_cad_mm": round(float(np.median(t[k])), 3), "largo_mm": round(float(L), 2),
         "perimetros_completos": int(np.median(cnt["full"][k])), "rellenos": int(np.median(cnt["rell"][k])),
         "anchos_mm": sorted(round(float(x), 3) for x in T[jj[aqui], 4]),
         "tipos_en_la_transversal": [str(x) for x in tipo[jj[aqui]]],
         "cordones_min": int(cnt["full"][k].min()), "cordones_max": int(cnt["full"][k].max()),
         "cordones_todos_mediana": int(np.median(cnt["todos"][k])),
         "suma_anchos_mm_mediana": round(float(np.median(cnt["suma"][k])), 3),
         "ancho_cordon_min_mm": U["ancho_cordon_min"]["valor"], "relleno_cuenta": U["relleno_cuenta"]["valor"]})


def comprobar_paredes(capa: dict, pieza: dict, S) -> list:
    """Zonas de la sección más finas que zona_pared (eje medio), con sus transversales y los perímetros completos
    que las cruzan. Zona fina entera más corta que largo_pared_min (pasador, nervio, pestaña) = «rasgo»: hallazgo si
    la mediana de perímetros < umbral. Zona larga («pared»): hallazgo cada tramo malo de ≥ largo_pared_min. Trozo de
    la sección sin eje medio (pasador redondo) y más fino que zona_pared: transversal por su círculo inscrito."""
    U = _E["umbrales"]
    n = capa["n"]
    nl, zona, largo_min = U["umbral_lineas"]["valor"], U["zona_pared"]["valor"], U["largo_pared_min"]["valor"]
    Ss = shapely.simplify(S, U["simplifica_contorno"]["valor"])
    out = []
    m_fino = np.empty((0, 2))
    em = eje_medio(Ss, PASO_BORDE, ANGULO_OPUESTO)
    if em is not None:
        a, b, v0, v1 = em
        m = (v0 + v1) / 2
        t = 2 * _dist_borde(Ss, m)
        ruido = t < U["ancho_hueco_ruido"]["valor"]
        if ruido.any():
            _E["descartes"]["paredes"] += int(ruido.sum())
        sel = (t < zona) & ~ruido
        a, b, v0, v1, m, t = a[sel], b[sel], v0[sel], v1[sel], m[sel], t[sel]
        m_fino = m
        if len(a):
            largo = np.linalg.norm(v1 - v0, axis=1)
            ii, jj = _cruces(a, b, n, pieza)
            cnt = _conteo(ii, jj, len(a), n)
            gz = _grupos(m, 3 * PASO_BORDE)
            for g in np.unique(gz):
                k = np.flatnonzero(gz == g)
                Lz = float(largo[k].sum())
                if Lz < largo_min:
                    if np.median(cnt["full"][k]) < nl:
                        kk = k[np.argmin(np.linalg.norm(m[k] - m[k].mean(0), axis=1))]
                        out.append(_recibo_pared(capa, pieza, "rasgo", k, kk, m, t, Lz, cnt, ii, jj))
                    continue
                kb = k[cnt["full"][k] < nl]
                if not len(kb):
                    continue
                gb = _grupos(m[kb], 3 * PASO_BORDE)
                for h in np.unique(gb):
                    kh = kb[gb == h]
                    L = float(largo[kh].sum())
                    if L < largo_min:
                        continue
                    kk = kh[np.argmin(np.linalg.norm(m[kh] - m[kh].mean(0), axis=1))]
                    out.append(_recibo_pared(capa, pieza, "pared", kh, kk, m, t, L, cnt, ii, jj))
    # trozos de la sección sin zona fina en el eje medio (círculo: el Voronoi no deja crestas dentro)
    for P in _poligonos(Ss):
        if len(m_fino):
            shapely.prepare(P)
            if shapely.contains_xy(P, m_fino[:, 0], m_fino[:, 1]).any():
                continue
        mic = shapely.maximum_inscribed_circle(P, 0.005)
        c0, D = np.asarray(mic.coords[0]), 2 * float(mic.length)
        if not (U["ancho_hueco_ruido"]["valor"] <= D < zona):
            continue
        ang = np.radians(np.arange(0, 180, 15))
        cuerdas = []
        for th in ang:
            d = np.array([math.cos(th), math.sin(th)]) * 2 * zona
            seg = shapely.LineString([c0 - d, c0 + d]).intersection(P)
            trozos = [g for g in getattr(seg, "geoms", [seg]) if g.length > 0 and g.distance(shapely.Point(c0)) < 1e-6]
            if trozos:
                q = np.asarray(trozos[0].coords)
                cuerdas.append((trozos[0].length, q[0], q[-1]))
        if not cuerdas:
            continue
        _, pa, pb = min(cuerdas, key=lambda x: x[0])
        a1, b1 = pa[None], pb[None]
        ii, jj = _cruces(a1, b1, n, pieza)
        cnt = _conteo(ii, jj, 1, n)
        if cnt["full"][0] < nl:
            out.append(_recibo_pared(capa, pieza, "rasgo", np.array([0]), 0, c0[None], np.array([D]), 0.0, cnt,
                                     ii, jj))
    return out
