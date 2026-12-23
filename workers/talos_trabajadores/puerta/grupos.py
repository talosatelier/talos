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
ESTADOS_HUECO = {"abierto": 0, "soldado_parcial": 1, "soldado": 2}


def _peor_medida(regla: str, g: dict, rep: dict) -> dict:
    """Lo que se guarda al aceptar un grupo para saber luego si ha empeorado."""
    d = rep.get("detalle") or {}
    out = {"medido": rep["medido"], "capas": _n_capas(g)}
    if regla == "huecos":
        out["estado"] = max(((h.get("detalle") or {}).get("estado") for h in g["hs"]),
                            key=lambda e: ESTADOS_HUECO.get(e, 0))
    if regla in ("detalle", "detalle_z", "sobra"):
        out["area_mm2"] = max(((h.get("detalle") or {}).get("area_mm2") or 0.0) for h in g["hs"])
    if regla == "paredes":
        out["perimetros"] = d.get("perimetros_completos")
    return out


def _firma(regla: str, g: dict, rep: dict) -> dict:
    d = rep["detalle"] or {}
    capas = _tramo_capas(_n_capas(g))
    if regla == "paredes":
        return {"forma": f"{d.get('forma')}, {rep['medido']} perímetros", "medida": _redondea(d.get("grosor_cad_mm"),
                                                                                              0.05),
                "unidad": "mm of CAD thickness", "dura_capas": capas}
    if regla == "huecos":
        return {"forma": f"{d.get('estado')}, {d.get('forma')}", "medida": _redondea(d.get("ancho_hueco_mm"), 0.05),
                "unidad": "mm of width", "dura_capas": capas}
    if regla == "anchos":
        return {"forma": str(rep["tipo_de_linea"]), "medida": _redondea(rep["medido"], 0.01),
                "unidad": "mm of line width", "dura_capas": capas}
    return {"forma": "trozo", "medida": _redondea(d.get("ancho_trozo_mm"), 0.05), "unidad": "mm of patch width",
            "dura_capas": capas}


def _celda(hs: list) -> list:
    """Posición de unos hallazgos para su id: centro medio en el marco de la parte (xy; xy_cama si alguno no lo trae)
    en una rejilla de paso PASO_ID desplazada DESFASE (las fronteras caen en x/PASO_ID = k + 0,382…, no en una cota
    decimal). El punto del eje medio se mueve hasta 0,09 mm al trasladar la pieza y su centro medio hasta 0,04: con
    0,01 mm de rejilla saltaba; con PASO_ID solo si el centro cae a < 0,04 mm de una frontera."""
    P = [h["xy"] for h in hs] if all(h.get("xy") is not None for h in hs) else [h["xy_cama"] for h in hs]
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
    """Añade a cada hallazgo nivel, regla_nivel, grupo, familia y zona; a cada comprobación «grupos» y «familias»; al
    recibo «zonas»; y res["puerta"] (sin aceptados aplicados: eso es evaluar())."""
    cab = _cab(res)
    reglas = _completas(res, cab)
    R = {r["regla"]: r["valor"] for r in reglas}
    U = _umbrales(res, reglas, cab)
    usados: set = set()
    for regla in REGLAS:
        c = res["comprobaciones"].get(regla)
        if c is None:
            continue
        hs = c["hallazgos"]
        partes: dict = {}
        for h in hs:
            partes.setdefault(_particion(regla, h, U, R), []).append(h)
        grupos = []
        for clave in sorted(partes, key=lambda k: json.dumps(k, default=str)):
            for g in agrupar(partes[clave], max_dif_capas=1 + R["rasgo_salto_capas_max"]):
                nivel, rn = _nivel_grupo(regla, g, U, R)
                rep = _peor(regla, g["hs"])
                gid = _id("G", regla, [regla, g["pieza"], list(clave), g["capa_ini"], g["capa_fin"], len(g["hs"]),
                                       _celda(g["hs"])], usados)
                firma = _firma(regla, g, rep)
                for h in g["hs"]:
                    h["nivel"], h["regla_nivel"], h["grupo"] = nivel, rn, gid
                grupos.append({"id": gid, "regla": regla, "nivel": nivel, "regla_nivel": rn, "pieza": g["pieza"],
                               "capa_ini": g["capa_ini"], "capa_fin": g["capa_fin"], "n_hallazgos": len(g["hs"]),
                               "firma": firma, "medido": rep["medido"], "umbral": rep["umbral"],
                               "unidad": rep["unidad"], "xy": rep["xy"], "xy_cama": rep["xy_cama"],
                               "capa_peor": rep["capa"], "n_capas": _n_capas(g),
                               "peor_medida": _peor_medida(regla, g, rep), **_vista(regla, rep, U, R, cob=False),
                               **(_cob_agregada(g["hs"]) if regla in CON_COBERTURA else {}),
                               "texto": _texto_medida(regla, rep, U, R, g, rn), "_hs": g["hs"]})
        fams: dict = {}
        for g in grupos:
            sig = [regla, g["nivel"], g["firma"]["forma"], g["firma"]["medida"], g["firma"]["dura_capas"]]
            fams.setdefault(json.dumps(sig, ensure_ascii=False, default=str), []).append(g)
        familias = []
        for sig, gs in fams.items():
            fid = _id("F", regla, json.loads(sig), usados)
            rep = max(gs, key=lambda g: (g["n_hallazgos"], g["id"]))
            for g in gs:
                g["familia"] = fid
            familias.append({"id": fid, "regla": regla, "nivel": gs[0]["nivel"], "regla_nivel": gs[0]["regla_nivel"],
                             "firma": gs[0]["firma"], "n_grupos": len(gs), "n_hallazgos": sum(g["n_hallazgos"]
                                                                                              for g in gs),
                             "representante": rep["id"], "representante_capas": f"{rep['capa_ini']}–{rep['capa_fin']}",
                             "representante_xy": rep["xy"], "grupos": [g["id"] for g in gs],
                             **({k: v for k, v in _cob_agregada([h for g in gs for h in g["_hs"]]).items()
                                 if k in ("cobertura_min", "cobertura_mediana", "cobertura_motivo")}
                                if regla in CON_COBERTURA else {})})
        familias.sort(key=lambda f: (f["nivel"] != "falla", -f["n_hallazgos"], f["id"]))
        gfam = {g["id"]: g["familia"] for g in grupos}
        for h in hs:
            h["familia"] = gfam[h["grupo"]]
        c["grupos"], c["familias"] = grupos, familias
    res["zonas"] = _zonas(res, U, cab)
    for c in res["comprobaciones"].values():
        for g in c.get("grupos", []):
            g.pop("_hs", None)
        gz = {g["id"]: g["zona"] for g in c.get("grupos", [])}
        for f in c.get("familias", []):
            f["zonas"] = sorted({gz[i] for i in f["grupos"]})
    res["puerta"] = {"version": VERSION, "procede_de": VERSION_ORIGEN, "criterio_niveles": {
        "origen": CRITERIO_ORIGEN, "texto": CRITERIO_TEXTO,
        "reglas": [r["regla"] for r in reglas if _de_la_puerta(r["regla"])],
        "editadas": [c["regla"] for c in PR.cambiadas(reglas, cab, (res.get("proceso") or {}).get("sobrescritas"))
                     if _de_la_puerta(c["regla"])],
        "umbrales_mm": U}, "umbrales_paredes": UMBRALES_PAREDES}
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
        return {"islas": 1, "filas": 1, "islas_por_fila": [1], "paso_mm": None, "texto": "1 island"}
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
    return {"islas": n, "filas": len(filas), "islas_por_fila": por_fila, "paso_mm": paso, "texto": txt}


def _zonas(res: dict, U: dict, cab: dict) -> list:
    """Zonas = componentes conexas de grupos de cualquier comprobación y nivel con algún par de hallazgos a ≤
    zona_distancia en planta (xy_cama) y a ≤ 1 + rasgo_salto_capas_max capas. Id por posición (partes, capas y caja
    en la cama), no por orden. Pone «zona» en cada grupo y cada hallazgo."""
    import numpy as np
    from shapely.geometry import MultiPoint
    grupos = [g for r in REGLAS for g in (res["comprobaciones"].get(r) or {}).get("grupos", [])]
    H = [(k, h) for k, g in enumerate(grupos) for h in g["_hs"]]
    if not H:
        return []
    D, K = U["zona_distancia"], 1 + U["rasgo_salto_capas_max"]
    P = np.array([h["xy_cama"] for _, h in H], float)
    u = _Uniones(len(grupos))
    for i, j in _pares_cerca(P, D, np.array([h["capa"] for _, h in H], float), K):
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
        xy = np.array([h["xy_cama"] for h in hs], float)
        zc = [h.get("z_corte", h["z"] - lh / 2) for h in hs]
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
        capas = sorted({h["capa"] for h in hs})
        partes = sorted({str(g["pieza"]) for g in gs})
        cu = [c for c in (_cob(h)[0] for h in hs if h["regla"] in CON_COBERTURA) if c is not None]
        zid = _id("Z", None, [partes, capas[0], capas[-1], _celda(hs)], usados)
        z = {"id": zid, "capas": f"{capas[0]}–{capas[-1]}", "n_capas": len(capas), "caja_cama": cama,
             "caja_cad": cad, "tamano_mm": {"largo": round(lados[0], 2), "ancho": round(lados[1], 2),
                                            "alto": round(cama["z"][1] - cama["z"][0], 3)},
             "partes": partes, "comprobaciones": [r for r in REGLAS if any(g["regla"] == r for g in gs)],
             "familias": sorted({g["familia"] for g in gs}), "grupos": sorted(g["id"] for g in gs),
             "hallazgos": {n: sum(g["n_hallazgos"] for g in gs if g["nivel"] == n) for n in ("falla", "a_mirar")},
             "cobertura_min": min(cu) if cu else None,
             "repeticion": _repeticion(xy, U.get("zona_isla_distancia") or 0.42)}
        for g in gs:
            g["zona"] = zid
            for h in g["_hs"]:
                h["zona"] = zid
        zonas.append(z)
    zonas.sort(key=lambda z: (int(z["capas"].split("–")[0]), z["caja_cama"]["x"][0], z["caja_cama"]["y"][0], z["id"]))
    return zonas
