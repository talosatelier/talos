"""Grupos, familias y zonas con identificador estable. Un grupo G-xx-… es un rasgo en su sitio y sus capas
(hallazgos de una comprobación agrupados por gcode_fino.texto.agrupar); una familia F-xx-…, grupos iguales (comprobación,
nivel, forma, medida, tramo de capas); una zona Z-…, un sitio de la pieza (grupos de cualquier comprobación cerca en
planta y en capas). Los ids salen de la posición, no del orden: la misma entrada da los mismos ids."""

from __future__ import annotations

import hashlib
import json
import math

from ..gcode_fino import proceso as PR
from ..gcode_fino.texto import agrupar
from .comun import ABREV, REGLAS, VERSION, VERSION_ORIGEN, _fmt, _redondea
from .niveles import CON_COBERTURA, CRITERIO_ORIGEN, CRITERIO_TEXTO, UMBRALES_PAREDES, _cab, _cob, _cob_agregada, \
    _completas, _de_la_puerta, _n_capas, _nivel_grupo, _particion, _peor, _texto_medida, _tramo_capas, _umbrales, \
    _vista

PASO_TOL = 0.10                   # fracción: islas «con paso regular» si cada separación está a ±10 % de la mediana
#                                   (propuesta de Claude 28-11-2026, sin confirmar por Ale; solo describe, no decide)
PASO_ID = 2.0                     # mm: rejilla de la posición en los ids de grupo y zona (= la distancia de agrupar;
#                                   propuesta de Claude 28-11-2026, sin confirmar por Ale)
DESFASE = (5 ** 0.5 - 1) / 2      # como la huella canónica de B-rep: fronteras en k + 0,381966…
ESTADOS_HUECO = {"open": 0, "partly_fused": 1, "fused": 2}


def _peor_medida(regla: str, g: dict, rep: dict) -> dict:
    """Lo que se guarda al aceptar un grupo para saber luego si ha empeorado."""
    d = rep.get("detail") or {}
    out = {"measured": rep["measured"], "layers": _n_capas(g)}
    if regla == "gaps":
        out["status"] = max(((h.get("detail") or {}).get("status") for h in g["hs"]),
                            key=lambda e: ESTADOS_HUECO.get(e, 0))
    if regla in ("detail", "detail_z", "excess"):
        out["area_mm2"] = max(((h.get("detail") or {}).get("area_mm2") or 0.0) for h in g["hs"])
    if regla == "walls":
        out["perimeters"] = d.get("complete_perimeters")
    return out


def _firma(regla: str, g: dict, rep: dict) -> dict:
    d = rep["detail"] or {}
    capas = _tramo_capas(_n_capas(g))
    if regla == "walls":
        return {"shape": f"{d.get('shape')}, {rep['measured']} perimeters", "measurement": _redondea(d.get("cad_thickness_mm"),
                                                                                              0.05),
                "unit": "mm of CAD thickness", "lasts_layers": capas}
    if regla == "gaps":
        return {"shape": f"{d.get('status')}, {d.get('shape')}", "measurement": _redondea(d.get("gap_width_mm"), 0.05),
                "unit": "mm of width", "lasts_layers": capas}
    if regla == "widths":
        return {"shape": str(rep["line_type"]), "measurement": _redondea(rep["measured"], 0.01),
                "unit": "mm of line width", "lasts_layers": capas}
    return {"shape": "patch", "measurement": _redondea(d.get("piece_width_mm"), 0.05), "unit": "mm of patch width",
            "lasts_layers": capas}


def _celda(hs: list) -> list:
    """Posición de unos hallazgos para su id: centro medio en el marco de la parte (xy; bed_xy_point si alguno no lo trae)
    en una rejilla de paso PASO_ID desplazada DESFASE (las fronteras caen en x/PASO_ID = k + 0,382…, no en una cota
    decimal). El punto del eje medio se mueve hasta 0,09 mm al trasladar la pieza y su centro medio hasta 0,04: con
    0,01 mm de rejilla saltaba; con PASO_ID solo si el centro cae a < 0,04 mm de una frontera."""
    P = [h["xy"] for h in hs] if all(h.get("xy") is not None for h in hs) else [h["bed_xy_point"] for h in hs]
    return [math.floor(sum(p[i] for p in P) / len(P) / PASO_ID + DESFASE) for i in (0, 1)]


def _id(prefijo: str, regla: str, partes, usados: set) -> str:
    base = json.dumps(partes, ensure_ascii=False, sort_keys=True, default=str)
    k = 0
    while True:
        h = hashlib.sha1(f"{base}|{k}".encode() if k else base.encode()).hexdigest()[:10]
        i = f"{prefijo}-{ABREV[regla]}-{h}" if regla else f"{prefijo}-{h}"
        if i not in usados:
            usados.add(i)
            return i
        k += 1


def enriquecer(res: dict) -> dict:
    """Añade a cada hallazgo nivel, level_rule, grupo, familia y zona; a cada comprobación «grupos» y «familias»; al
    recibo «zonas»; y res["gate"] (sin aceptados aplicados: eso es evaluar())."""
    cab = _cab(res)
    reglas = _completas(res, cab)
    R = {r["rule"]: r["value"] for r in reglas}
    U = _umbrales(res, reglas, cab)
    usados: set = set()
    for regla in REGLAS:
        c = res["checks"].get(regla)
        if c is None:
            continue
        hs = c["findings"]
        partes: dict = {}
        for h in hs:
            partes.setdefault(_particion(regla, h, U, R), []).append(h)
        grupos = []
        for clave in sorted(partes, key=lambda k: json.dumps(k, default=str)):
            for g in agrupar(partes[clave], max_dif_capas=1 + R["max_feature_layer_jump"]):
                nivel, rn = _nivel_grupo(regla, g, U, R)
                rep = _peor(regla, g["hs"])
                gid = _id("G", regla, [regla, g["part"], list(clave), g["first_layer"], g["last_layer"], len(g["hs"]),
                                       _celda(g["hs"])], usados)
                firma = _firma(regla, g, rep)
                for h in g["hs"]:
                    h["level"], h["level_rule"], h["group"] = nivel, rn, gid
                grupos.append({"id": gid, "rule": regla, "level": nivel, "level_rule": rn, "part": g["part"],
                               "first_layer": g["first_layer"], "last_layer": g["last_layer"], "n_findings": len(g["hs"]),
                               "signature": firma, "measured": rep["measured"], "threshold": rep["threshold"],
                               "unit": rep["unit"], "xy": rep["xy"], "bed_xy_point": rep["bed_xy_point"],
                               "worst_layer": rep["layer"], "n_layers": _n_capas(g),
                               "worst_measurement": _peor_medida(regla, g, rep), **_vista(regla, rep, U, R, cob=False),
                               **(_cob_agregada(g["hs"]) if regla in CON_COBERTURA else {}),
                               "text": _texto_medida(regla, rep, U, R, g, rn), "_hs": g["hs"]})
        fams: dict = {}
        for g in grupos:
            sig = [regla, g["level"], g["signature"]["shape"], g["signature"]["measurement"], g["signature"]["lasts_layers"]]
            fams.setdefault(json.dumps(sig, ensure_ascii=False, default=str), []).append(g)
        familias = []
        for sig, gs in fams.items():
            fid = _id("F", regla, json.loads(sig), usados)
            rep = max(gs, key=lambda g: (g["n_findings"], g["id"]))
            for g in gs:
                g["family"] = fid
            familias.append({"id": fid, "rule": regla, "level": gs[0]["level"], "level_rule": gs[0]["level_rule"],
                             "signature": gs[0]["signature"], "n_groups": len(gs), "n_findings": sum(g["n_findings"]
                                                                                              for g in gs),
                             "representative": rep["id"], "representative_layers": f"{rep['first_layer']}–{rep['last_layer']}",
                             "representative_xy": rep["xy"], "groups": [g["id"] for g in gs],
                             **({k: v for k, v in _cob_agregada([h for g in gs for h in g["_hs"]]).items()
                                 if k in ("min_coverage", "median_coverage", "coverage_reason")}
                                if regla in CON_COBERTURA else {})})
        familias.sort(key=lambda f: (f["level"] != "fails", -f["n_findings"], f["id"]))
        gfam = {g["id"]: g["family"] for g in grupos}
        for h in hs:
            h["family"] = gfam[h["group"]]
        c["groups"], c["families"] = grupos, familias
    res["zones"] = _zonas(res, U, cab)
    for c in res["checks"].values():
        for g in c.get("groups", []):
            g.pop("_hs", None)
        gz = {g["id"]: g["zone"] for g in c.get("groups", [])}
        for f in c.get("families", []):
            f["zones"] = sorted({gz[i] for i in f["groups"]})
    res["gate"] = {"version": VERSION, "comes_from": VERSION_ORIGEN, "level_criteria": {
        "origin": CRITERIO_ORIGEN, "text": CRITERIO_TEXTO,
        "rules": [r["rule"] for r in reglas if _de_la_puerta(r["rule"])],
        "edited": [c["rule"] for c in PR.cambiadas(reglas, cab, (res.get("process") or {}).get("overwritten"))
                     if _de_la_puerta(c["rule"])],
        "thresholds_mm": U}, "wall_thresholds": UMBRALES_PAREDES}
    return res


# ==================================================================================================================
# Zonas
# ==================================================================================================================
class _Uniones:
    def __init__(self, n: int):
        self.p = list(range(n))

    def raiz(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def une(self, i: int, j: int):
        a, b = self.raiz(i), self.raiz(j)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def _pares_cerca(P, D: float, capas=None, K: int = 0):
    """Pares (i, j) de puntos a ≤ D en planta (y, si se dan capas, a ≤ K capas)."""
    import numpy as np
    from scipy.spatial import cKDTree
    if len(P) < 2:
        return np.empty((0, 2), int)
    Q = P if capas is None else np.column_stack([P, capas * (D / K if K else 1e9)])
    pr = cKDTree(Q).query_pairs(D * (2 ** 0.5 if capas is not None else 1) + 1e-9, output_type="ndarray")
    if not len(pr):
        return pr
    ok = np.hypot(*(P[pr[:, 0]] - P[pr[:, 1]]).T) <= D + 1e-9
    if capas is not None:
        ok &= np.abs(capas[pr[:, 0]] - capas[pr[:, 1]]) <= K
    return pr[ok]


def _repeticion(xy, d_isla: float) -> dict:
    """Islas en planta (hallazgos de todas las capas a < d_isla unos de otros), filas (islas alineadas en la dirección
    principal, separadas en perpendicular más que d_isla) y paso si es regular (cada separación a ±PASO_TOL de la
    mediana, en todas las filas)."""
    import numpy as np
    P = np.unique(np.round(np.asarray(xy, float), 3), axis=0)
    u = _Uniones(len(P))
    for i, j in _pares_cerca(P, d_isla):
        u.une(int(i), int(j))
    ra = np.array([u.raiz(i) for i in range(len(P))])
    C = np.array([P[ra == r].mean(0) for r in np.unique(ra)])
    n = len(C)
    if n == 1:
        return {"islands": 1, "rows": 1, "islands_per_row": [1], "step_mm": None, "text": "1 island"}
    c = C - C.mean(0)
    eje = np.linalg.svd(c, full_matrices=False)[2][0]
    lo, pe = c @ eje, c @ np.array([-eje[1], eje[0]])
    orden = np.argsort(pe)
    filas, actual = [], [orden[0]]
    for a, b in zip(orden[:-1], orden[1:]):
        if pe[b] - pe[a] > d_isla:
            filas.append(actual)
            actual = []
        actual.append(b)
    filas.append(actual)
    filas.sort(key=lambda f: float(np.mean(pe[f])))
    por_fila = [len(f) for f in filas]
    difs = [d for f in filas for d in np.diff(np.sort(lo[f]))]
    paso = None
    if difs and all(k >= 2 for k in por_fila):
        m = float(np.median(difs))
        if m > 0 and all(abs(d - m) <= PASO_TOL * m for d in difs):
            paso = round(m, 2)
    if len(filas) == n and n > 2:
        txt = f"{n} separate islands"
    elif len(filas) == 1:
        txt = f"{n} islands in a row"
    elif len(set(por_fila)) == 1:
        txt = f"{len(filas)} rows of {por_fila[0]} islands"
    else:
        txt = f"{n} islands in {len(filas)} rows ({', '.join(map(str, por_fila))})"
    txt += f", pitch {_fmt(paso)} mm" if paso is not None else (", no regular pitch" if n > 2 and len(filas) < n
                                                               else "")
    return {"islands": n, "rows": len(filas), "islands_per_row": por_fila, "step_mm": paso, "text": txt}


def _zonas(res: dict, U: dict, cab: dict) -> list:
    """Zonas = componentes conexas de grupos de cualquier comprobación y nivel con algún par de hallazgos a ≤
    zone_distance en planta (bed_xy_point) y a ≤ 1 + max_feature_layer_jump capas. Id por posición (partes, capas y caja
    en la cama), no por orden. Pone «zona» en cada grupo y cada hallazgo."""
    import numpy as np
    from shapely.geometry import MultiPoint
    grupos = [g for r in REGLAS for g in (res["checks"].get(r) or {}).get("groups", [])]
    H = [(k, h) for k, g in enumerate(grupos) for h in g["_hs"]]
    if not H:
        return []
    D, K = U["zone_distance"], 1 + U["max_feature_layer_jump"]
    P = np.array([h["bed_xy_point"] for _, h in H], float)
    u = _Uniones(len(grupos))
    for i, j in _pares_cerca(P, D, np.array([h["layer"] for _, h in H], float), K):
        u.une(H[int(i)][0], H[int(j)][0])
    miembros: dict = {}
    for k in range(len(grupos)):
        miembros.setdefault(u.raiz(k), []).append(grupos[k])
    try:
        lh = float(cab.get("layer_height"))
    except (TypeError, ValueError):
        lh = 0.0
    usados, zonas = set(), []
    for gs in miembros.values():
        hs = [h for g in gs for h in g["_hs"]]
        xy = np.array([h["bed_xy_point"] for h in hs], float)
        zc = [h.get("z_section", h["z"] - lh / 2) for h in hs]
        cama = {"x": [round(float(xy[:, 0].min()), 3), round(float(xy[:, 0].max()), 3)],
                "y": [round(float(xy[:, 1].min()), 3), round(float(xy[:, 1].max()), 3)],
                "z": [round(min(zc) - lh / 2, 3), round(max(zc) + lh / 2, 3)]}
        cad = None
        if all(h.get("xy") is not None for h in hs):
            xc = np.array([h["xy"] for h in hs], float)
            zd = [h.get("z_cad") for h in hs]
            cad = {"x": [round(float(xc[:, 0].min()), 3), round(float(xc[:, 0].max()), 3)],
                   "y": [round(float(xc[:, 1].min()), 3), round(float(xc[:, 1].max()), 3)],
                   "z": ([round(min(zd) - lh / 2, 3), round(max(zd) + lh / 2, 3)] if None not in zd else None)}
        mp = MultiPoint(np.unique(xy, axis=0)).minimum_rotated_rectangle
        if mp.geom_type == "Polygon":
            q = np.asarray(mp.exterior.coords)
            lados = sorted([float(np.hypot(*(q[1] - q[0]))), float(np.hypot(*(q[2] - q[1])))], reverse=True)
        else:
            lados = [float(mp.length) if mp.geom_type == "LineString" else 0.0, 0.0]
        capas = sorted({h["layer"] for h in hs})
        partes = sorted({str(g["part"]) for g in gs})
        cu = [c for c in (_cob(h)[0] for h in hs if h["rule"] in CON_COBERTURA) if c is not None]
        zid = _id("Z", None, [partes, capas[0], capas[-1], _celda(hs)], usados)
        z = {"id": zid, "layers": f"{capas[0]}–{capas[-1]}", "n_layers": len(capas), "bed_box": cama,
             "cad_box": cad, "size_mm": {"length": round(lados[0], 2), "width": round(lados[1], 2),
                                            "height": round(cama["z"][1] - cama["z"][0], 3)},
             "parts": partes, "checks": [r for r in REGLAS if any(g["rule"] == r for g in gs)],
             "families": sorted({g["family"] for g in gs}), "groups": sorted(g["id"] for g in gs),
             "findings": {n: sum(g["n_findings"] for g in gs if g["level"] == n) for n in ("fails", "to_review")},
             "min_coverage": min(cu) if cu else None,
             "repetition": _repeticion(xy, U.get("zone_island_distance") or 0.42)}
        for g in gs:
            g["zone"] = zid
            for h in g["_hs"]:
                h["zone"] = zid
        zonas.append(z)
    zonas.sort(key=lambda z: (int(z["layers"].split("–")[0]), z["bed_box"]["x"][0], z["bed_box"]["y"][0], z["id"]))
    return zonas
