"""Consulta de un recibo guardado sin recalcular: filtra hallazgos, grupos, familias o zonas (por comprobación, capa,
nivel, grupo, familia o zona) y pagina; cada página, menos de TOPE (8000) caracteres y, en JSON, JSON válido."""

from __future__ import annotations

import json

from .comun import ORDEN, REGLAS, TOPE, Error
from .niveles import CAMPOS_VISTA, UMBRALES_PAREDES, _cab, _completas, _umbrales, _vista, _vista_cob

QUE = ("findings", "groups", "families", "zones")


def consultar(res: dict, que: str = "findings", *, tipo: str | None = None, capa: int | None = None,
              capas: tuple | None = None, nivel: str | None = None, grupo: str | None = None,
              familia: str | None = None, zona: str | None = None, limite: int = 20, desde: int = 0) -> dict:
    """Filas de `que` que pasan los filtros, desde `desde` y como mucho `limite`. → {total, desde, filas, R, U}. Un
    grupo, una familia o una zona que no existen en el recibo = Error."""
    for q, i in (("family", familia), ("group", grupo)):
        if i and not any(x["id"] == i for c in res["checks"].values()
                         for x in c.get("families" if q == "family" else "groups", [])):
            raise Error(f"the {'family' if q == 'family' else 'group'} “{i!s:.60}” is not in the receipt (ids with "
                        f"`{ORDEN} query RECEIPT --what {q}s`)")
    if zona and not any(z["id"] == zona for z in res.get("zones") or []):
        raise Error(f"the zone “{zona!s:.60}” is not in the receipt (ids with `{ORDEN} query RECEIPT --what zones`)")
    filas = []
    capa = (capa, capa) if capa is not None else capas
    if que == "zones":
        for z in res.get("zones") or []:
            if zona and z["id"] != zona or tipo and tipo not in z["checks"]:
                continue
            if nivel and not (z.get("fails_not_accepted", z["findings"].get("fails")) if nivel == "fails"
                              else z["findings"].get(nivel)):
                continue
            ca, cb = (int(x) for x in z["layers"].split("–"))
            if capa and (cb < capa[0] or ca > capa[1]):
                continue
            if grupo and grupo not in z["groups"] or familia and familia not in z["families"]:
                continue
            filas.append(z)
    for regla in (REGLAS if que != "zones" else ()):
        if tipo and regla != tipo:
            continue
        c = res["checks"].get(regla) or {}
        if que == "families":
            fuente = c.get("families", [])
        elif que == "groups":
            fuente = c.get("groups", [])
        else:
            fuente = c.get("findings", [])
        capas_g = {g["id"]: (g["first_layer"], g["last_layer"]) for g in c.get("groups", [])}
        for x in fuente:
            if nivel and x["level"] != nivel:
                continue
            if zona and (zona not in x.get("zones", []) if que == "families" else x.get("zone") != zona):
                continue
            if que == "families":
                if familia and x["id"] != familia:
                    continue
                if grupo and grupo not in x["groups"]:
                    continue
                if capa and not any(capas_g[i][1] >= capa[0] and capas_g[i][0] <= capa[1] for i in x["groups"]):
                    continue
                filas.append({"family": x["id"], "check": regla, "level": x["level"],
                              "level_rule": x["level_rule"], "signature": x["signature"], "n_groups": x["n_groups"],
                              "n_findings": x["n_findings"], "representative": x["representative"],
                              "layers": x.get("representative_layers"), "xy": x.get("representative_xy"),
                              **{k: x[k] for k in ("min_coverage", "median_coverage", "coverage_reason") if k in x},
                              **({"n_zones": len(x["zones"]), "zones": x["zones"][:10]} if "zones" in x else {})})
                continue
            if familia and x.get("family") != familia:
                continue
            if que == "groups":
                if grupo and x["id"] != grupo:
                    continue
                if capa and (x["last_layer"] < capa[0] or x["first_layer"] > capa[1]):
                    continue
                filas.append({"group": x["id"], "family": x["family"], "check": regla, "level": x["level"],
                              "layers": f"{x['first_layer']}–{x['last_layer']}", "n_findings": x["n_findings"],
                              "part": x["part"], "xy": x["xy"], "measurement": x["text"],
                              **{k: x[k] for k in CAMPOS_VISTA if k in x},
                              **({"acceptance": x["acceptance"]["status"]} if x.get("acceptance") else {})})
                continue
            if grupo and x.get("group") != grupo:
                continue
            if capa and not (capa[0] <= x["layer"] <= capa[1]):
                continue
            filas.append(x)
    total = len(filas)
    pag = filas[desde: desde + limite]
    reglas = _completas(res, _cab(res))
    return {"total": total, "from": desde, "rows": pag, "R": {r["rule"]: r["value"] for r in reglas},
            "U": _umbrales(res, reglas, _cab(res))}


def _fila_corta(x: dict, R: dict | None = None, U: dict | None = None) -> dict:
    """Un hallazgo en una fila: lo que hace falta para decidir; el resto, con completo (el hallazgo tal cual está en
    el recibo). Paredes y huecos: campos con nombre (_vista) en vez del par threshold/measured del recibo crudo."""
    d = x.get("detail") or {}
    clave = {"walls": ("shape", "cad_thickness_mm", "length_mm"), "gaps": ("status",),
             "detail": ("piece_width_mm", "area_mm2"), "detail_z": ("piece_width_mm", "area_mm2", "cut"),
             "excess": ("piece_width_mm", "area_mm2"), "widths": ("n_segments",)}.get(x["rule"], ())
    if x["rule"] in ("walls", "gaps") and R is not None:
        med = ({"perimeters": d.get("complete_perimeters", x["measured"])} if x["rule"] == "walls" else {})
        med.update(_vista(x["rule"], x, U, R))
    else:
        med = {"measured": x["measured"], "threshold": x["threshold"], **(_vista_cob(x) if x["rule"] == "detail" else {})}
    return {"rule": x["rule"], "level": x["level"], "layer": x["layer"], "xy": x["xy"], **med, "group": x["group"],
            "family": x["family"], "zone": x.get("zone"), "part": x["part"], **{k: d.get(k) for k in clave}}


def salida_consulta(q: dict, que: str = "findings", *, completo: bool = False, como_json: bool = False) -> str:
    """Página de una consulta en texto o JSON, < TOPE caracteres; dice cuántas hay y desde dónde seguir."""
    filas = q["rows"] if (completo or que != "findings") else [_fila_corta(x, q.get("R"), q.get("U"))
                                                                 for x in q["rows"]]
    cab = {"total": q["total"], "from": q["from"]}
    if not completo and que in ("findings", "groups") and any(
            f.get("rule", f.get("check")) == "walls" for f in filas):
        cab["wall_thresholds"] = UMBRALES_PAREDES       # la regla de los umbrales de paredes, una vez por página
    if not completo and que in ("findings", "groups", "families"):
        filas, comun = _una_vez_por_pagina(filas)
        cab.update(comun)

    def cabe(prueba: list) -> bool:
        s = (json.dumps({**cab, "rows": prueba, "next": q["from"] + len(prueba), "note": "x" * 160},
                        ensure_ascii=False, separators=(",", ":")) if como_json else
             "\n".join(_linea(q["from"] + j, y) for j, y in enumerate(prueba)) + "x" * 400)
        return len(s) < TOPE - 100

    out_f = []
    for f in filas:
        if not cabe(out_f + [f]):
            if out_f or que != "zones":
                break
            f = _zona_recortada(f)            # sola no cabe: recortada, para que la página avance
        out_f = out_f + [f]
    sig = q["from"] + len(out_f)
    mas = sig < q["total"]
    nota = (f"shown {len(out_f)} of {q['total']} (from {q['from']}); next page: --from {sig}"
            + (" (limit of 8000 characters)" if len(out_f) < len(filas) else "")) if mas else \
        f"shown {len(out_f)} of {q['total']} (from {q['from']}); there are no more"
    if como_json:
        return json.dumps({**cab, "rows": out_f, "next": sig if mas else None, "note": nota},
                          ensure_ascii=False, separators=(",", ":"))
    extra = ([f"thresholds of walls: {json.dumps(cab['wall_thresholds'], ensure_ascii=False)}"]
             if "wall_thresholds" in cab else [])
    extra += [f"{k} (all rows): {cab[k]}" for k in ("part", "coverage_reason") if k in cab]
    return "\n".join([nota] + extra + [_linea(q["from"] + j, y) for j, y in enumerate(out_f)]) + "\n"


def _zona_recortada(z: dict) -> dict:
    """Una zona que sola no cabe en la página: sus contadores en vez de las listas de grupos, familias y partes, y cómo
    pedir sus grupos y familias (que se paginan)."""
    corta = {k: z[k] for k in ("id", "layers", "n_layers", "bed_box", "cad_box", "size_mm", "checks",
                               "findings", "fails_not_accepted", "failing_groups_not_accepted", "min_coverage") if k in z}
    corta.update(n_partes=len(z.get("parts") or []), n_groups=len(z["groups"]), n_families=len(z["families"]),
                 repetition=(z.get("repetition") or {}).get("text"),
                 recortada=f"the whole zone does not fit in 8000 characters: its groups with `{ORDEN} query "
                           f"RECIBO --zone {z['id']} --what groups` and its families with `… --zone {z['id']} --what "
                           "families`")
    return corta


def _una_vez_por_pagina(filas: list) -> tuple:
    """Lo que se repite en todas las filas va una vez en la cabecera de la página (así caben 25 filas de paredes en
    8000 caracteres con la cobertura): la parte si es la misma en todas, y el motivo de la cobertura que falta (en la
    fila queda «cobertura»: null, sin los demás campos de cobertura vacíos)."""
    comun, out, mot = {}, [], []
    piezas = {f.get("part") for f in filas}
    if len(filas) > 1 and len(piezas) == 1 and None not in piezas:
        comun["part"] = piezas.pop()
    for f in filas:
        f = {k: v for k, v in f.items() if not ("part" in comun and k == "part")}
        if "coverage_reason" in f:
            m = f.pop("coverage_reason")
            mot += [m] if m not in mot else []
            for k in ("missing_mm2", "missing_thickness_mm", "median_coverage", "max_missing_thickness_mm"):
                if k in f and f[k] is None:
                    f.pop(k)
        out.append(f)
    if mot:
        comun["coverage_reason"] = " | ".join(mot)[:300]
    return out, comun


def _linea(i: int, f: dict) -> str:
    return f"{i}. " + json.dumps(f, ensure_ascii=False, separators=(",", ":"))
