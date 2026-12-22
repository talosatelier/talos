"""El recibo pequeño: resumen del veredicto en texto o JSON, siempre de menos de TOPE (8000) caracteres y, en JSON,
siempre JSON válido (se quitan elementos y se acortan cadenas, nunca se corta lo ya escrito). Lleva la tabla por
comprobación y nivel, las zonas con falla, las peores familias, los aceptados y cómo seguir; todo lo demás queda en el
recibo completo. Sus rutas son las del recibo (relativas a la carpeta base): no dependen de dónde esté la carpeta."""

from __future__ import annotations

import json
from pathlib import PurePosixPath

from .comun import NO_EVALUABLE_PARCIAL, ORDEN, TOPE, _fmt, _num
from .evaluacion import evaluar
from .niveles import CAMPOS_PEORES, CRITERIO_LINEA, UMBRALES_PAREDES


def _familias_ordenadas(res: dict) -> list:
    out = []
    grupos = {g["id"]: g for c in res["comprobaciones"].values() for g in c.get("grupos", [])}
    for c in res["comprobaciones"].values():
        for f in c.get("familias", []):
            rep = grupos[f["representante"]]
            est = {(grupos[i].get("aceptacion") or {}).get("estado") for i in f["grupos"]}
            acept = est == {"aceptado"}
            grav = 2 if acept else (0 if f["nivel"] == "falla" else 1)
            out.append((grav, -f["n_hallazgos"], f["id"], f, rep, "caducado" in est))
    out.sort(key=lambda x: x[:3])
    return out


def _peores(res: dict, n: int) -> list:
    """Primero la peor familia con falla de cada comprobación que tenga alguna; luego el resto por gravedad."""
    orden = [x for x in _familias_ordenadas(res) if x[0] != 2]
    primero, vistas = [], set()
    for x in orden:
        if x[0] == 0 and x[3]["regla"] not in vistas:
            vistas.add(x[3]["regla"])
            primero.append(x)
    elegidas = (primero + [x for x in orden if x[2] not in {y[2] for y in primero}])[:n]
    grupos = {g["id"]: g for c in res["comprobaciones"].values() for g in c.get("grupos", [])}
    out = []
    for grav, _, _, f, rep, cad in elegidas:
        nuevos = sum(1 for i in f["grupos"] if (grupos[i].get("aceptacion") or {}).get("estado") == "nuevo_en_familia")
        out.append({"familia": f["id"], "n_grupos": f["n_grupos"], "n_hallazgos": f["n_hallazgos"],
                    "grupo": rep["id"], "comprobacion": f["regla"], "nivel": f["nivel"],
                    "regla_nivel": f["regla_nivel"], "capas": f"{rep['capa_ini']}–{rep['capa_fin']}",
                    "pieza": rep["pieza"], "xy": rep["xy"], "medida": rep["texto"],
                    **{k: rep[k] for k in CAMPOS_PEORES if k in rep}, **({"caducado": True} if cad else {}), **({"nuevos_en_familia_aceptada": nuevos} if nuevos else {})})
    return out


def _seguir(recibo: str, aceptados: str | None) -> list:
    return [f"{ORDEN} consultar {recibo} --nivel falla --que familias",
            f"{ORDEN} consultar {recibo} --familia ID [--tipo T] [--capas A-B] --limite 20 --desde 0",
            f"{ORDEN} aceptar ID --recibo {recibo} --motivo \"…\"" + (f" --aceptados {aceptados}" if aceptados
                                                                     else "")]


def _linea_cambios(cambios: list) -> str:
    return "REGLAS CAMBIADAS: " + " · ".join(
        f"{c['regla']} {_num(c['defecto'])} → {_num(c['usado'])}"
        f"{' ' + c['unidad'] if c['unidad'] not in ('nivel', 'sí/no') else ''} ({c['fuente']}; "
        f"{c['sentido'] if c['sentido'] != 'relajada' else 'relajada ' + c.get('estado', 'sin aceptar')})"
        for c in cambios)


def _zonas_falla(res: dict) -> list:
    """Zonas con algún hallazgo de falla sin aceptar, de más a menos grave (hallazgos de falla sin aceptar, menos
    cobertura, id)."""
    zs = [z for z in res.get("zonas") or [] if z.get("falla_sin_aceptar")]
    return sorted(zs, key=lambda z: (-z["falla_sin_aceptar"], 2 if z["cobertura_min"] is None else z["cobertura_min"],
                                     z["id"]))


def _zona_corta(z: dict) -> dict:
    cad = z["caja_cad"] if z["caja_cad"] and z["caja_cad"]["z"] else None
    return {"id": z["id"], "capas": z["capas"], "marco": "CAD" if cad else "cama", "caja": cad or z["caja_cama"],
            "tamano_mm": z["tamano_mm"],
            "comprobaciones": z["comprobaciones"], "n_grupos": len(z["grupos"]), "n_familias": len(z["familias"]),
            "hallazgos": z["hallazgos"], "falla_sin_aceptar": z.get("falla_sin_aceptar"),
            "cobertura_min": z["cobertura_min"], "repeticion": z["repeticion"]["texto"]}


def _datos_resumen(res: dict, peores: int, n_acept: int, n_zonas: int = 8) -> dict:
    P = res["puerta"]
    rec = res.get("_ruta_recibo") or P.get("recibo")
    hu = res.get("huella") or {}
    ent = res.get("entradas", {})
    n_fam = sum(1 for x in _familias_ordenadas(res) if x[0] != 2) if "tabla" in P else 0
    pe = _peores(res, peores) if "tabla" in P else []
    d = {"veredicto": P["linea"], "codigo": P["codigo"],
         **({"reglas_cambiadas": _linea_cambios(P["reglas_cambiadas"])} if P.get("reglas_cambiadas") else {}),
         "completo": res.get("completo"),
         "entrada": {"3mf": ent.get("3mf", {}).get("ruta"), "partes": len(ent.get("partes", [])),
                     "capas": (res.get("capas") or {}).get("total", "—"), "segundos": res.get("segundos_total", "—")},
         "tabla": [{k: v for k, v in f.items() if k not in ("grupos_aceptados", "grupos_caducados")}
                   for f in P.get("tabla", []) if f["hallazgos"] or f["nivel"] == "falla"],
         "peores": pe, "peores_fuera": n_fam - len(pe),
         "n_zonas_falla": P.get("n_zonas_falla", 0), "zonas": [_zona_corta(z) for z in _zonas_falla(res)[:n_zonas]],
         **({"cobertura_motivo": next(g["cobertura_motivo"] for g in _grupos_de(res, pe) if g.get("cobertura_motivo"))}
            if any(g.get("cobertura_motivo") for g in _grupos_de(res, pe)) else {}),
         **({"umbrales_paredes": UMBRALES_PAREDES} if any(x["comprobacion"] == "paredes" for x in pe) else {}),
         "n_nuevos_en_familia_aceptada": len(P.get("nuevos_en_familia_aceptada") or []),
         "n_empeorados": len(P.get("empeorados") or []), "empeorados": (P.get("empeorados") or [])[:n_acept],
         "aceptados": P.get("aceptados", [])[:n_acept], "caducados": P.get("caducados", [])[:n_acept],
         "n_aceptados": len(P.get("aceptados", [])), "n_caducados": len(P.get("caducados", [])),
         "no_evaluados": (P.get("no_evaluados") or [])[:n_acept], "n_no_evaluados": len(P.get("no_evaluados") or []),
         "aceptados_sin_hallazgo": len(P.get("aceptados_sin_hallazgo", [])),
         "recibo": rec, "proceso": str(PurePosixPath(rec).with_name("proceso.json")) if rec else None,
         "aceptados_fichero": P.get("aceptados_fichero"),
         "criterio_niveles": {k: (P.get("criterio_niveles") or {}).get(k) for k in ("origen", "umbrales_mm",
                                                                                    "editadas")},
         "huella": {k: (hu.get(k) or "")[:12] or None for k in ("geometria", "proceso", "ajustes")},
         "avisos": [a[:160] for a in res.get("avisos", [])[:5]], "n_avisos": len(res.get("avisos", [])),
         "seguir": _seguir(rec, P.get("aceptados_fichero")) if rec else []}
    if P.get("relajadas_sin_aceptar") and rec:
        d["seguir"].append(f"{ORDEN} aceptar regla:NOMBRE --recibo {rec} --motivo \"…\"")
    return d


def _grupos_de(res: dict, pe: list) -> list:
    gs = {g["id"]: g for c in res["comprobaciones"].values() for g in c.get("grupos", [])}
    return [gs[p["grupo"]] for p in pe if p["grupo"] in gs]


def _texto(d: dict, res: dict) -> str:
    L = [d["veredicto"]]
    if d.get("reglas_cambiadas"):
        L.append(d["reglas_cambiadas"])
    e = d["entrada"]
    L.append(f"3MF: {e['3mf']} · partes: {e['partes']} · capas: {e['capas']} · {e['segundos']} s · huella geometría "
             f"{d['huella']['geometria'] or '— (sin huella)'} proceso {d['huella']['proceso'] or '—'} ajustes "
             f"{d['huella']['ajustes'] or '— (sin huella (no evaluable))'}")
    c = d["criterio_niveles"]
    L.append(CRITERIO_LINEA + (" (cambiadas: ver REGLAS CAMBIADAS)" if c.get("editadas") else ""))
    for a in d["avisos"]:
        L.append(f"  aviso: {a}")
    if d["n_avisos"] > len(d["avisos"]):
        L.append(f"  … {d['n_avisos'] - len(d['avisos'])} avisos más en el recibo")
    if d["tabla"]:
        L.append("\ncomprobación  nivel     hallazgos  aceptados  cuentan  grupos  familias  caducados   (hallazgos; "
                 "cuentan = hallazgos − aceptados vigentes)")
        for f in d["tabla"]:
            L.append(f"{f['comprobacion']:<13} {f['nivel']:<9} {f['hallazgos']:>9} {f['aceptados']:>10} "
                     f"{f['cuentan']:>8} {f['grupos']:>7} {f['familias']:>9} {f['caducados']:>10}")
    if d["zonas"]:
        fuera = d["n_zonas_falla"] - len(d["zonas"])
        L.append(f"\nZonas con falla ({d['n_zonas_falla']}; un sitio de la pieza: grupos a ≤ zona_distancia en planta y "
                 "capas contiguas; de más a menos hallazgos de falla sin aceptar)" +
                 (f"; {fuera} más: {ORDEN} consultar RECIBO --que zonas --nivel falla" if fuera else "") + ":")
        for i, z in enumerate(d["zonas"], 1):
            t, c = z["tamano_mm"], z["caja"]
            L.append(f"{i:>2}. {z['id']} capas {z['capas']} · {z['marco']} x {_fmt(c['x'][0])}–"
                     f"{_fmt(c['x'][1])} y {_fmt(c['y'][0])}–{_fmt(c['y'][1])} z {_fmt(c['z'][0])}–{_fmt(c['z'][1])} · "
                     f"{_fmt(t['largo'])} × {_fmt(t['ancho'])} × {_fmt(t['alto'])} mm · {', '.join(z['comprobaciones'])}"
                     f" · {z['n_grupos']} grupos / {z['n_familias']} familias · falla {z['falla_sin_aceptar']} sin "
                     f"aceptar, a_mirar {z['hallazgos']['a_mirar']} · cubre ≥ {_fmt(z['cobertura_min'])} · "
                     f"{z['repeticion']}")
    if d.get("cobertura_motivo"):
        L.append(f"Cobertura: {d['cobertura_motivo']}")
    if d["peores"]:
        una = d["entrada"]["partes"] == 1
        L.append(f"\nPeores {len(d['peores'])} familias (la peor con falla de cada comprobación, luego por gravedad y "
                 f"nº de hallazgos)" + (f"; {d['peores_fuera']} más en el recibo" if d["peores_fuera"] else "") +
                 (f"; parte: {d['peores'][0]['pieza']}" if una else "") + ":")
        for i, p in enumerate(d["peores"], 1):
            xy = f"{p['xy'][0]:.2f},{p['xy'][1]:.2f}" if p["xy"] else "—"
            nv = p.get("nuevos_en_familia_aceptada")
            L.append(f"{i:>2}. {p['familia']} × {p['n_grupos']} ({p['n_hallazgos']} hall.) {p['comprobacion']} "
                     f"{p['nivel'].upper() if p['nivel'] == 'falla' else p['nivel']}"
                     f"{' (ACEPTADO CADUCADO)' if p.get('caducado') else ''}"
                     f"{f' ({nv} NUEVOS en familia aceptada)' if nv else ''} [{p['regla_nivel']}] — rep. {p['grupo']} "
                     f"capas {p['capas']} xy {xy}{'' if una else ' ' + str(p['pieza'])}: {p['medida']}")
    if d["n_empeorados"]:
        L.append(f"\n{d['n_empeorados']} grupos aceptados que han empeorado (vuelven a contar):")
        for x in d["empeorados"]:
            L.append(f"  {x['grupo']} (aceptado en {x['aceptado']}): {', '.join(x['empeora'])}")
    if d["n_aceptados"]:
        L.append(f"\nAceptados vigentes ({d['n_aceptados']}; no hacen fallar la puerta):")
        for a in d["aceptados"]:
            L.append(f"  {a['id']} ({a['regla']}, {a['grupos']} grupos, {a['hallazgos']} hall.) — «{a['motivo'][:150]}» "
                     f"({a['fecha'][:10]})")
        if d["n_aceptados"] > len(d["aceptados"]):
            L.append(f"  … {d['n_aceptados'] - len(d['aceptados'])} más: {ORDEN} aceptados --recibo RECIBO")
    if d["n_caducados"]:
        L.append(f"\n{d['n_caducados']} aceptados caducados (vuelven a contar):")
        for a in d["caducados"]:
            L.append(f"  {a['id']} caducado por cambio de {' y '.join(a['por'])} — {'; '.join(a.get('detalle') or [])}"
                     f" — era «{a['motivo'][:120]}»")
    if d["n_no_evaluados"]:
        L.append(f"\n{d['n_no_evaluados']} aceptados {NO_EVALUABLE_PARCIAL}: no cuentan (se evalúan al mirar la pieza "
                 "entera):")
        for a in d["no_evaluados"]:
            L.append(f"  {a['id']} ({a['regla']}) — «{a['motivo'][:120]}» ({a['fecha'][:10]})")
    if d["aceptados_sin_hallazgo"]:
        L.append(f"\n{d['aceptados_sin_hallazgo']} aceptados del fichero sin hallazgo en este recibo")
    if d["recibo"]:
        L.append(f"\nRecibo completo: {d['recibo']}\nproceso.json: {d['proceso']}\naceptados: "
                 f"{d['aceptados_fichero'] or '—'}")
        L.append("Seguir: " + " | ".join(d["seguir"]))
    return "\n".join(L) + "\n"


def _recorta(x, n: int, guardar=("recibo",)):
    """Cadenas de más de n caracteres cortadas con «… (+k car.)»; las claves de `guardar` no se tocan."""
    if isinstance(x, str):
        return x if len(x) <= n else x[:n] + f"… (+{len(x) - n} car.)"
    if isinstance(x, list):
        return [_recorta(y, n, guardar) for y in x]
    if isinstance(x, dict):
        return {k: (v if k in guardar else _recorta(v, n, guardar)) for k, v in x.items()}
    return x


def _acotado(res: dict, peores: int, como_json: bool) -> str:
    """Siempre < TOPE y, en JSON, siempre JSON válido: se quitan elementos (peores, aceptados) y se acortan cadenas
    largas, nunca se corta la salida ya serializada."""
    def ser(d):
        if como_json:       # en JSON, sin las filas de la tabla con 0 hallazgos (siguen en el recibo y en el texto)
            d = {**d, "tabla": [f for f in d["tabla"] if f["hallazgos"]]}
            # la parte, si es una, y los campos vacíos de los peores, una vez (como en el texto)
            una = d["entrada"]["partes"] == 1 and d["peores"]
            if una:
                d["entrada"] = {**d["entrada"], "parte": d["peores"][0]["pieza"]}
            d["peores"] = [{k: v for k, v in p.items() if v is not None and not (una and k == "pieza")}
                           for p in d["peores"]]
            return json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        return _texto(d, res)
    for lim in (None, 300, 120, 60):
        for p, a, z in ((peores, 10, 8), (peores, 5, 8), (peores, 5, 5), (peores, 5, 3), (peores, 3, 3),
                        (peores, 2, 2), (peores, 1, 1), (min(peores, 6), 3, 2), (min(peores, 3), 2, 1), (1, 1, 1),
                        (0, 0, 0)):
            d = _datos_resumen(res, p, a, z)
            if lim is not None:
                d = _recorta(d, lim)
                d["veredicto"] += " (cadenas largas recortadas para caber en 8000 caracteres)"
            s = ser(d)
            if len(s) < TOPE - 200:
                return s
    P = res["puerta"]
    rec = res.get("_ruta_recibo") or P.get("recibo")
    m = {"veredicto": _recorta(P["linea"], 600) + " (resumen mínimo: no cabe más en 8000 caracteres)",
         "codigo": P["codigo"], "recibo": _recorta(rec, 2000) if rec else None,
         "nota": f"todo lo demás está en el recibo: {ORDEN} consultar RECIBO"}
    return json.dumps(m, ensure_ascii=False) if como_json else (
        f"{m['veredicto']}\n\nRecibo completo: {m['recibo']}\n{m['nota']}\n")


def resumen_texto(res: dict, peores: int = 10) -> str:
    """El resumen en texto (< 8000 caracteres). Si el recibo aún no tiene veredicto, se evalúa sin aceptados."""
    if "puerta" not in res or "linea" not in res["puerta"]:
        evaluar(res, [])
    return _acotado(res, peores, False)


def resumen_json(res: dict, peores: int = 10) -> str:
    """El recibo pequeño: el resumen en JSON (< 8000 caracteres, siempre JSON válido). Si el recibo aún no tiene
    veredicto, se evalúa sin aceptados."""
    if "puerta" not in res or "linea" not in res["puerta"]:
        evaluar(res, [])
    return _acotado(res, peores, True)
