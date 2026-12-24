"""Comprobaciones 3 y 4, detalle y detail_z: CAD sin plástico de la pieza en el contorno de la capa y en la losa de la
capa (más fino que ella). Y la cobertura que se añade a los hallazgos de paredes y detalle (un dato, no decide)."""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Polygon

from .capa import _E, _capa_tramos, _cerca, _recibo, _seccion_z, _union
from .geometria import _abrir, _densificar, _poligonos, _solo_area
from .metodo import AREA_MIN, COBERTURA_CERCA, EPS_Z, NO_PIEZA


def _tol_detalle(capa: dict) -> float:
    """detail_tolerance + pata de elefante en sus capas + compensación xy que encoge (lo que el laminador quita a
    propósito)."""
    U = _E["thresholds"]
    extra = U["xy_compensation"]["value"]
    if capa["n"] <= U["elephant_foot_layers"]["value"]:
        extra += U["elephant_foot"]["value"]
    return U["detail_tolerance"]["value"] + extra


def _sin_plastico(region, tl: float, e: float, pieza: dict | None = None) -> tuple:
    """Trozos de `region` (CAD) sin plástico de pieza: se resta el plástico exacto, se abre con radio e (fuera lo
    más estrecho que min_detail) y LUEGO se resta el plástico engordado tl: queda lo que está a más de tl del
    plástico y es más ancho que min_detail. Así la tolerancia efectiva es la que dice el recibo. (trozos, M0 exacto,
    idx)."""
    idx = _cerca(region, tl + 0.5, NO_PIEZA, pieza)
    M0 = _union(idx)
    falta = region.difference(M0) if not M0.is_empty else region
    falta = _abrir(falta, e)
    if falta.is_empty:
        return [], M0, idx
    if not M0.is_empty:
        falta = falta.difference(M0.buffer(tl, quad_segs=6))
    return [c for c in _poligonos(falta) if c.area >= AREA_MIN], M0, idx


def _recibo_falta(regla, capa, pieza, comp, M0, idx, tl, extra_det) -> dict:
    U = _E["thresholds"]
    T, tipo, lin, _ = _capa_tramos(capa["n"])
    pts = _densificar(comp, 0.02)
    if len(idx) and not M0.is_empty:
        dmax = float(shapely.distance(M0, shapely.points(pts)).max()) if len(pts) else tl
        jn = idx[int(np.argmin(shapely.distance(lin[idx], comp.representative_point())))]
        cercano = tipo[jn]
    else:
        dmax, cercano = None, None
    mic = shapely.maximum_inscribed_circle(comp, 0.005)
    rp = comp.representative_point()
    return _recibo(
        regla, U["detail_tolerance"]["value"], None if dmax is None else round(dmax, 3),
        "mm from the CAD to the nearest plastic", capa, pieza, rp.x, rp.y, cercano,
        {"area_mm2": round(comp.area, 4), "piece_width_mm": round(2 * mic.length, 3),
         "nothing_extruded_nearby": dmax is None, "applied_tolerance_mm": round(tl, 3),
         "bed_box": [round(v, 2) for v in comp.bounds], **extra_det})


def comprobar_detalle(capa: dict, pieza: dict, S) -> list:
    """Banda de contorno del CAD sin plástico. Lo que el laminador quita a propósito (pata de elefante en sus capas,
    compensación xy que encoge) se aplica como él: el contorno del CAD encogido con esquinas en inglete; la
    tolerancia queda en detail_tolerance."""
    U = _E["thresholds"]
    e = U["min_detail"]["value"] / 2
    banda = U["outline_band"]["value"]
    tol = U["detail_tolerance"]["value"]
    encoge = _tol_detalle(capa) - tol
    if encoge > 0:
        S = S.buffer(-encoge, join_style="mitre", mitre_limit=3.0)
    interior = S.buffer(-banda, quad_segs=6)
    piel = S.difference(interior) if not interior.is_empty else S
    if piel.is_empty:
        return []
    trozos, M0, idx = _sin_plastico(piel, tol, e, pieza)
    return [_recibo_falta("detail", capa, pieza, c, M0, idx, tol, {"shrunk_cad_mm": round(encoge, 3)})
            for c in trozos]


def cobertura_ventana(S, T: np.ndarray, x: float, y: float, semilado: float, banda: float | None = None) -> dict:
    """Qué parte del CAD cubren los cordones en una ventana cuadrada de lado 2 × semilado centrada en (x, y): S corte
    del CAD, T cordones (k × 5: x0 y0 x1 y1 ancho) con su ancho. Con banda, el CAD que cuenta es el del contorno (a ≤
    banda del borde): el relleno poco denso del interior queda fuera (lo deja vacío el laminador a propósito).
    → {window_mm, band_mm, cad_mm2 (CAD que cuenta en la ventana), cubierta (fracción de ese CAD bajo plástico),
    falta_mm2 y falta_grosor_mm (área y diámetro del mayor círculo inscrito de lo que queda sin cubrir del CAD a menos
    de COBERTURA_CERCA del punto)}. Es un dato: no decide nada en el análisis."""
    caja = shapely.box(x - semilado, y - semilado, x + semilado, y + semilado)
    Sv = S.intersection(caja)
    if banda:
        # la erosión en la ventana solo depende del CAD a ≤ banda de ella: se recorta antes (la pieza entera es cara)
        e = banda + 0.01
        Sl = S.intersection(shapely.box(x - semilado - e, y - semilado - e, x + semilado + e, y + semilado + e))
        Cv = Sv.difference(Sl.buffer(-banda, quad_segs=6))
    else:
        Cv = Sv
    a = float(Cv.area)
    out = {"window_mm": semilado, "band_mm": banda, "cad_mm2": round(a, 4), "covered": None, "missing_mm2": None,
           "missing_thickness_mm": None}
    if a <= AREA_MIN:
        out["reason"] = "no CAD in the window"
        return out
    if len(T):
        lin = shapely.linestrings(np.stack([T[:, 0:2], T[:, 2:4]], axis=1))
        P = shapely.union_all(shapely.buffer(lin, T[:, 4] / 2, quad_segs=6))
    else:
        P = Polygon()
    cub = float(Cv.intersection(P).area) if not P.is_empty else 0.0
    falta = Sv.difference(P) if not P.is_empty else Sv
    pt = shapely.Point(x, y)
    trozos = [q for q in _poligonos(falta) if q.area > 1e-5 and q.distance(pt) < COBERTURA_CERCA]
    gros = max((2 * float(shapely.maximum_inscribed_circle(q, 0.001).length) for q in trozos), default=0.0)
    out.update(covered=round(cub / a, 4), missing_mm2=round(float(sum(q.area for q in trozos)), 4),
               missing_thickness_mm=round(gros, 3))
    return out


def cobertura_rasgo(S, T: np.ndarray, x: float, y: float, semilado: float, fino: float) -> dict:
    """Qué parte del propio rasgo fino cubren los cordones T (k × 5: x0 y0 x1 y1 ancho). Rasgo = el CAD (S) más fino
    que `fino` alrededor de (x, y): corte de la ventana cuadrada de semilado (con margen) menos su apertura de radio
    fino/2 (buffer −fino/2 y +fino/2, quad_segs 16), recortado a la ventana, solo los trozos de más de 1e-5 mm² a menos
    de COBERTURA_CERCA del punto. → {thin_of_mm, window_mm, feature_mm2, cubierta (área del rasgo bajo plástico / área
    del rasgo), motivo si no hay rasgo}. Es un dato: no decide nada en el análisis."""
    e = fino / 2
    m = 2 * e + 0.01
    caja = shapely.box(x - semilado, y - semilado, x + semilado, y + semilado)
    Sl = S.intersection(shapely.box(x - semilado - m, y - semilado - m, x + semilado + m, y + semilado + m))
    fino_g = Sl.difference(Sl.buffer(-e, quad_segs=16).buffer(e, quad_segs=16)).intersection(caja)
    pt = shapely.Point(x, y)
    trozos = [q for q in _poligonos(fino_g) if q.area > 1e-5 and q.distance(pt) < COBERTURA_CERCA]
    out = {"thin_of_mm": fino, "window_mm": semilado, "feature_mm2": round(float(sum(q.area for q in trozos)), 5),
           "covered": None}
    if not trozos:
        out["reason"] = f"no CAD thinner than {fino} mm next to the point"
        return out
    R = shapely.union_all(trozos)
    if len(T):
        lin = shapely.linestrings(np.stack([T[:, 0:2], T[:, 2:4]], axis=1))
        P = shapely.union_all(shapely.buffer(lin, T[:, 4] / 2, quad_segs=6))
        cub = float(R.intersection(P).area)
    else:
        cub = 0.0
    out["covered"] = round(cub / float(R.area), 4)
    return out


def _con_cobertura(hs: list, pieza: dict, S) -> list:
    """Añade «cobertura» (cobertura_ventana en la capa actual, cordones de pieza del objeto de la pieza) a cada
    hallazgo y, a los de paredes «rasgo», «cobertura_rasgo» (los mismos cordones sobre el propio rasgo más fino que
    detail_tolerance); si no se puede medir, cubierta null con el motivo. No cambia ningún hallazgo ni criterio."""
    w = _E.get("coverage_window")
    if w is None:
        return hs
    T = _capa_tramos(_E["n_current"])[0]
    banda = _E["thresholds"]["outline_band"]["value"]
    for h in hs:
        x, y = h["bed_xy_point"]
        try:
            idx = _cerca(shapely.box(x - w, y - w, x + w, y + w), 0.5, NO_PIEZA, pieza)
            h["coverage"] = cobertura_ventana(S, T[idx], x, y, w, banda)
            if h.get("rule") == "walls" and (h.get("detail") or {}).get("shape") == "feature":
                h["feature_coverage"] = cobertura_rasgo(S, T[idx], x, y, w, _E["thresholds"]["detail_tolerance"]["value"])
        except Exception as e:  # noqa: BLE001 — un dato que no se pudo medir se dice, no se inventa
            h["coverage"] = {"window_mm": w, "covered": None, "reason": f"{type(e).__name__}: {e}"[:200]}
            if h.get("rule") == "walls" and (h.get("detail") or {}).get("shape") == "feature":
                h["feature_coverage"] = {"window_mm": w, "covered": None, "reason": f"{type(e).__name__}: {e}"[:200]}
    return hs


def _prisma_en(p: dict, z0: float, z1: float) -> bool:
    """¿Es la pieza un prisma entre z0 y z1 (todas las caras que cruzan la losa verticales y ningún vértice dentro)?
    Entonces su corte es el mismo a cualquier altura de la losa y detail_z no tiene nada que buscar."""
    if "z_faces" not in p:
        m = p["mesh"]
        fz = m.vertices[m.faces][:, :, 2]
        p["z_faces"] = (fz.min(1), fz.max(1), np.abs(m.face_normals[:, 2]), np.sort(m.vertices[:, 2]))
    zmin, zmax, nz, vz = p["z_faces"]
    if np.searchsorted(vz, z1, "left") - np.searchsorted(vz, z0, "right") > 0:
        return False
    cruzan = (zmin < z1) & (zmax > z0)
    return not (nz[cruzan] > 1e-6).any()


def comprobar_detalle_z(capa: dict, pieza: dict, S) -> list:
    """CAD que existe en la losa de la capa (cortes a EPS_Z del suelo y del techo) y no en su plano medio, ni en el
    plano medio de la capa vecina de ese lado (eso es la escalera normal de una cara inclinada, que imprime la
    vecina), y sin plástico de la capa: un detalle más fino que la capa que no sale (aleta de 0,08 entre dos planos
    medios)."""
    U = _E["thresholds"]
    e = U["min_detail"]["value"] / 2
    tl = _tol_detalle(capa)
    n = capa["n"]
    eps = min(EPS_Z, capa["h"] / 10)
    out = []
    if _prisma_en(pieza, capa["z"] - capa["h"], capa["z"]):
        return out
    for corte, zc, vecina in (("bottom", capa["z"] - capa["h"] + eps, capa.get("neighbour_below", n - 1)),
                              ("top", capa["z"] - eps, capa.get("neighbour_above", n + 1))):
        Sc = _seccion_z(pieza, zc)
        if Sc.is_empty:
            continue
        D = Sc.difference(S.buffer(tl, quad_segs=6)) if not S.is_empty else Sc
        if D.is_empty:
            continue
        cv = _E["layers"].get(vecina)
        if cv is not None:
            Sv = _seccion_z(pieza, cv["zmid"])
            if not Sv.is_empty:
                D = D.difference(Sv.buffer(tl, quad_segs=6))
        D = _abrir(D, e)
        D = _solo_area(shapely.union_all([c for c in _poligonos(D) if c.area >= AREA_MIN])) if not D.is_empty else D
        if D.is_empty:
            continue
        trozos, M0, idx = _sin_plastico(D, tl, e, pieza)
        out += [_recibo_falta("detail_z", capa, pieza, c, M0, idx, tl,
                              {"cut": corte, "z_section": round(zc, 4),
                               "neighbour_mid_plane": None if cv is None else round(cv["zmid"], 4)})
                for c in trozos]
    return out
