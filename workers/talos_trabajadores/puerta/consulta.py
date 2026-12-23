"""Consulta de un recibo guardado sin recalcular: filtra hallazgos, grupos, familias o zonas (por comprobación, capa,
nivel, grupo, familia o zona) y pagina; cada página, menos de TOPE (8000) caracteres y, en JSON, JSON válido."""

from __future__ import annotations

import json

from .comun import ORDEN, REGLAS, TOPE, Error
from .niveles import CAMPOS_VISTA, UMBRALES_PAREDES, _cab, _completas, _umbrales, _vista, _vista_cob

QUE = ("hallazgos", "grupos", "familias", "zonas")


def consultar(res: dict, que: str = "hallazgos", *, tipo: str | None = None, capa: int | None = None,
              capas: tuple | None = None, nivel: str | None = None, grupo: str | None = None,
              familia: str | None = None, zona: str | None = None, limite: int = 20, desde: int = 0) -> dict:
    """Filas de `que` que pasan los filtros, desde `desde` y como mucho `limite`. → {total, desde, filas, R, U}. Un
    grupo, una familia o una zona que no existen en el recibo = Error."""
    for q, i in (("familia", familia), ("grupo", grupo)):
        if i and not any(x["id"] == i for c in res["comprobaciones"].values()
                         for x in c.get("familias" if q == "familia" else "grupos", [])):
            raise Error(f"the {'family' if q == 'familia' else 'group'} “{i!s:.60}” is not in the receipt (ids with "
                        f"`{ORDEN} consultar RECIBO --que {q}s`)")
    if zona and not any(z["id"] == zona for z in res.get("zonas") or []):
        raise Error(f"the zone “{zona!s:.60}” is not in the receipt (ids with `{ORDEN} consultar RECIBO --que zonas`)")
    filas = []
    capa = (capa, capa) if capa is not None else capas
    if que == "zonas":
        for z in res.get("zonas") or []:
            if zona and z["id"] != zona or tipo and tipo not in z["comprobaciones"]:
                continue
            if nivel and not (z.get("falla_sin_aceptar", z["hallazgos"].get("falla")) if nivel == "falla"
                              else z["hallazgos"].get(nivel)):
                continue
            ca, cb = (int(x) for x in z["capas"].split("–"))
            if capa and (cb < capa[0] or ca > capa[1]):
                continue
            if grupo and grupo not in z["grupos"] or familia and familia not in z["familias"]:
                continue
            filas.append(z)
    for regla in (REGLAS if que != "zonas" else ()):
        if tipo and regla != tipo:
            continue
        c = res["comprobaciones"].get(regla) or {}
        if que == "familias":
            fuente = c.get("familias", [])
        elif que == "grupos":
            fuente = c.get("grupos", [])
        else:
            fuente = c.get("hallazgos", [])
        capas_g = {g["id"]: (g["capa_ini"], g["capa_fin"]) for g in c.get("grupos", [])}
        for x in fuente:
            if nivel and x["nivel"] != nivel:
                continue
            if zona and (zona not in x.get("zonas", []) if que == "familias" else x.get("zona") != zona):
                continue
            if que == "familias":
                if familia and x["id"] != familia:
                    continue
                if grupo and grupo not in x["grupos"]:
                    continue
                if capa and not any(capas_g[i][1] >= capa[0] and capas_g[i][0] <= capa[1] for i in x["grupos"]):
                    continue
                filas.append({"familia": x["id"], "comprobacion": regla, "nivel": x["nivel"],
                              "regla_nivel": x["regla_nivel"], "firma": x["firma"], "n_grupos": x["n_grupos"],
                              "n_hallazgos": x["n_hallazgos"], "representante": x["representante"],
                              "capas": x.get("representante_capas"), "xy": x.get("representante_xy"),
                              **{k: x[k] for k in ("cobertura_min", "cobertura_mediana", "cobertura_motivo") if k in x},
                              **({"n_zonas": len(x["zonas"]), "zonas": x["zonas"][:10]} if "zonas" in x else {})})
                continue
            if familia and x.get("familia") != familia:
                continue
            if que == "grupos":
                if grupo and x["id"] != grupo:
                    continue
                if capa and (x["capa_fin"] < capa[0] or x["capa_ini"] > capa[1]):
                    continue
                filas.append({"grupo": x["id"], "familia": x["familia"], "comprobacion": regla, "nivel": x["nivel"],
                              "capas": f"{x['capa_ini']}–{x['capa_fin']}", "n_hallazgos": x["n_hallazgos"],
                              "pieza": x["pieza"], "xy": x["xy"], "medida": x["texto"],
                              **{k: x[k] for k in CAMPOS_VISTA if k in x},
                              **({"aceptacion": x["aceptacion"]["estado"]} if x.get("aceptacion") else {})})
                continue
            if grupo and x.get("grupo") != grupo:
                continue
            if capa and not (capa[0] <= x["capa"] <= capa[1]):
                continue
            filas.append(x)
    total = len(filas)
    pag = filas[desde: desde + limite]
    reglas = _completas(res, _cab(res))
    return {"total": total, "desde": desde, "filas": pag, "R": {r["regla"]: r["valor"] for r in reglas},
            "U": _umbrales(res, reglas, _cab(res))}


def _fila_corta(x: dict, R: dict | None = None, U: dict | None = None) -> dict:
    """Un hallazgo en una fila: lo que hace falta para decidir; el resto, con completo (el hallazgo tal cual está en
    el recibo). Paredes y huecos: campos con nombre (_vista) en vez del par umbral/medido del recibo crudo."""
    d = x.get("detalle") or {}
    clave = {"paredes": ("forma", "grosor_cad_mm", "largo_mm"), "huecos": ("estado",),
             "detalle": ("ancho_trozo_mm", "area_mm2"), "detalle_z": ("ancho_trozo_mm", "area_mm2", "corte"),
             "sobra": ("ancho_trozo_mm", "area_mm2"), "anchos": ("n_tramos",)}.get(x["regla"], ())
    if x["regla"] in ("paredes", "huecos") and R is not None:
        med = ({"perimetros": d.get("perimetros_completos", x["medido"])} if x["regla"] == "paredes" else {})
        med.update(_vista(x["regla"], x, U, R))
    else:
        med = {"medido": x["medido"], "umbral": x["umbral"], **(_vista_cob(x) if x["regla"] == "detalle" else {})}
    return {"regla": x["regla"], "nivel": x["nivel"], "capa": x["capa"], "xy": x["xy"], **med, "grupo": x["grupo"],
            "familia": x["familia"], "zona": x.get("zona"), "pieza": x["pieza"], **{k: d.get(k) for k in clave}}


def salida_consulta(q: dict, que: str = "hallazgos", *, completo: bool = False, como_json: bool = False) -> str:
    """Página de una consulta en texto o JSON, < TOPE caracteres; dice cuántas hay y desde dónde seguir."""
    filas = q["filas"] if (completo or que != "hallazgos") else [_fila_corta(x, q.get("R"), q.get("U"))
                                                                 for x in q["filas"]]
    cab = {"total": q["total"], "desde": q["desde"]}
    if not completo and que in ("hallazgos", "grupos") and any(
            f.get("regla", f.get("comprobacion")) == "paredes" for f in filas):
        cab["umbrales_paredes"] = UMBRALES_PAREDES       # la regla de los umbrales de paredes, una vez por página
    if not completo and que in ("hallazgos", "grupos", "familias"):
        filas, comun = _una_vez_por_pagina(filas)
        cab.update(comun)

    def cabe(prueba: list) -> bool:
        s = (json.dumps({**cab, "filas": prueba, "siguiente": q["desde"] + len(prueba), "nota": "x" * 160},
                        ensure_ascii=False, separators=(",", ":")) if como_json else
             "\n".join(_linea(q["desde"] + j, y) for j, y in enumerate(prueba)) + "x" * 400)
        return len(s) < TOPE - 100

    out_f = []
    for f in filas:
        if not cabe(out_f + [f]):
            if out_f or que != "zonas":
                break
            f = _zona_recortada(f)            # sola no cabe: recortada, para que la página avance
        out_f = out_f + [f]
    sig = q["desde"] + len(out_f)
    mas = sig < q["total"]
    nota = (f"shown {len(out_f)} of {q['total']} (from {q['desde']}); next page: --desde {sig}"
            + (" (limit of 8000 characters)" if len(out_f) < len(filas) else "")) if mas else \
        f"shown {len(out_f)} of {q['total']} (from {q['desde']}); there are no more"
    if como_json:
        return json.dumps({**cab, "filas": out_f, "siguiente": sig if mas else None, "nota": nota},
                          ensure_ascii=False, separators=(",", ":"))
    extra = ([f"thresholds of paredes: {json.dumps(cab['umbrales_paredes'], ensure_ascii=False)}"]
             if "umbrales_paredes" in cab else [])
    extra += [f"{k} (all rows): {cab[k]}" for k in ("pieza", "cobertura_motivo") if k in cab]
    return "\n".join([nota] + extra + [_linea(q["desde"] + j, y) for j, y in enumerate(out_f)]) + "\n"


def _zona_recortada(z: dict) -> dict:
    """Una zona que sola no cabe en la página: sus contadores en vez de las listas de grupos, familias y partes, y cómo
    pedir sus grupos y familias (que se paginan)."""
    corta = {k: z[k] for k in ("id", "capas", "n_capas", "caja_cama", "caja_cad", "tamano_mm", "comprobaciones",
                               "hallazgos", "falla_sin_aceptar", "grupos_falla_sin_aceptar", "cobertura_min") if k in z}
    corta.update(n_partes=len(z.get("partes") or []), n_grupos=len(z["grupos"]), n_familias=len(z["familias"]),
                 repeticion=(z.get("repeticion") or {}).get("texto"),
                 recortada=f"the whole zone does not fit in 8000 characters: its groups with `{ORDEN} consultar "
                           f"RECIBO --zona {z['id']} --que grupos` and its families with `… --zona {z['id']} --que "
                           "familias`")
    return corta


def _una_vez_por_pagina(filas: list) -> tuple:
    """Lo que se repite en todas las filas va una vez en la cabecera de la página (así caben 25 filas de paredes en
    8000 caracteres con la cobertura): la parte si es la misma en todas, y el motivo de la cobertura que falta (en la
    fila queda «cobertura»: null, sin los demás campos de cobertura vacíos)."""
    comun, out, mot = {}, [], []
    piezas = {f.get("pieza") for f in filas}
    if len(filas) > 1 and len(piezas) == 1 and None not in piezas:
        comun["pieza"] = piezas.pop()
    for f in filas:
        f = {k: v for k, v in f.items() if not ("pieza" in comun and k == "pieza")}
        if "cobertura_motivo" in f:
            m = f.pop("cobertura_motivo")
            mot += [m] if m not in mot else []
            for k in ("falta_mm2", "falta_grosor_mm", "cobertura_mediana", "falta_grosor_max_mm"):
                if k in f and f[k] is None:
                    f.pop(k)
        out.append(f)
    if mot:
        comun["cobertura_motivo"] = " | ".join(mot)[:300]
    return out, comun


def _linea(i: int, f: dict) -> str:
    return f"{i}. " + json.dumps(f, ensure_ascii=False, separators=(",", ":"))
