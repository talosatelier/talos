"""El recibo pequeño: resumen del veredicto en texto o JSON, siempre de menos de TOPE (8000) caracteres y, en JSON,
siempre JSON válido (se quitan elementos y se acortan cadenas, nunca se corta lo ya escrito). Lleva la tabla por
comprobación y nivel, las zonas con falla, las peores familias, los aceptados y cómo seguir; todo lo demás queda en el
recibo completo. Sus rutas son las del recibo (relativas a la carpeta base): no dependen de dónde esté la carpeta."""

from __future__ import annotations

import json
from pathlib import PurePosixPath

from .comun import ORDEN, TOPE, _fmt
from .evaluacion import evaluar
from .niveles import CAMPOS_PEORES, CRITERIO_LINEA, UMBRALES_PAREDES


def _familias_ordenadas(res: dict) -> list:
    out = []
    grupos = {g["id"]: g for c in res["checks"].values() for g in c.get("groups", [])}
    for c in res["checks"].values():
        for f in c.get("families", []):
            rep = grupos[f["representative"]]
            est = {(grupos[i].get("acceptance") or {}).get("status") for i in f["groups"]}
            acept = est == {"accepted"}
            grav = 2 if acept else (0 if f["level"] == "fails" else 1)
            out.append((grav, -f["n_findings"], f["id"], f, rep, "out_of_date" in est))
    out.sort(key=lambda x: x[:3])
    return out


def _peores(res: dict, n: int) -> list:
    """Primero la peor familia con falla de cada comprobación que tenga alguna; luego el resto por gravedad."""
    orden = [x for x in _familias_ordenadas(res) if x[0] != 2]
    primero, vistas = [], set()
    for x in orden:
        if x[0] == 0 and x[3]["rule"] not in vistas:
            vistas.add(x[3]["rule"])
            primero.append(x)
    elegidas = (primero + [x for x in orden if x[2] not in {y[2] for y in primero}])[:n]
    grupos = {g["id"]: g for c in res["checks"].values() for g in c.get("groups", [])}
    out = []
    for grav, _, _, f, rep, cad in elegidas:
        nuevos = sum(1 for i in f["groups"] if (grupos[i].get("acceptance") or {}).get("status") == "new_in_family")
        out.append({"family": f["id"], "n_groups": f["n_groups"], "n_findings": f["n_findings"],
                    "group": rep["id"], "check": f["rule"], "level": f["level"],
                    "level_rule": f["level_rule"], "layers": f"{rep['first_layer']}–{rep['last_layer']}",
                    "part": rep["part"], "xy": rep["xy"], "measurement": rep["text"],
                    **{k: rep[k] for k in CAMPOS_PEORES if k in rep}, **({"out_of_date": True} if cad else {}), **({"new_in_accepted_family": nuevos} if nuevos else {})})
    return out


def _seguir(recibo: str, aceptados: str | None) -> list:
    return [f"{ORDEN} query {recibo} --level fails --what families",
            f"{ORDEN} query {recibo} --family ID [--type T] [--layers A-B] --limit 20 --from 0",
            f"{ORDEN} accept ID --receipt {recibo} --reason \"…\"" + (f" --accepted {aceptados}" if aceptados
                                                                     else "")]


def _sentido(c: dict) -> str:
    """Which way the rule changes and, if it is relaxed, whether that is accepted (the receipt keeps the stored values)."""
    return c["direction"] if c["direction"] != "relaxed" else "relaxed, " + c.get("status", "not accepted")


def _linea_cambios(cambios: list) -> str:
    return "CHANGED RULES: " + " · ".join(
        f"{c['rule']} {_fmt(c['default'])} → "
        f"{_fmt(c['used'])}{' ' + c['unit'] if c['unit'] not in ('level', 'yes/no') else ''} "
        f"({c['source']}; {_sentido(c)})"
        for c in cambios)


def _zonas_falla(res: dict) -> list:
    """Zonas con algún hallazgo de falla sin aceptar, de más a menos grave (hallazgos de falla sin aceptar, menos
    cobertura, id)."""
    zs = [z for z in res.get("zones") or [] if z.get("fails_not_accepted")]
    return sorted(zs, key=lambda z: (-z["fails_not_accepted"], 2 if z["min_coverage"] is None else z["min_coverage"],
                                     z["id"]))


def _zona_corta(z: dict) -> dict:
    cad = z["cad_box"] if z["cad_box"] and z["cad_box"]["z"] else None
    return {"id": z["id"], "layers": z["layers"], "frame": "CAD" if cad else "bed", "box": cad or z["bed_box"],
            "size_mm": z["size_mm"],
            "checks": z["checks"], "n_groups": len(z["groups"]), "n_families": len(z["families"]),
            "findings": z["findings"], "fails_not_accepted": z.get("fails_not_accepted"),
            "min_coverage": z["min_coverage"], "repetition": z["repetition"]["text"]}


def _datos_resumen(res: dict, peores: int, n_acept: int, n_zonas: int = 8) -> dict:
    P = res["gate"]
    rec = res.get("_ruta_recibo") or P.get("receipt")
    hu = res.get("fingerprint") or {}
    ent = res.get("inputs", {})
    n_fam = sum(1 for x in _familias_ordenadas(res) if x[0] != 2) if "table" in P else 0
    pe = _peores(res, peores) if "table" in P else []
    d = {"verdict": P["line"], "code": P["code"],
         **({"changed_rules": _linea_cambios(P["changed_rules"])} if P.get("changed_rules") else {}),
         "complete": res.get("complete"),
         "input": {"3mf": ent.get("3mf", {}).get("path"), "parts": len(ent.get("parts", [])),
                     "layers": (res.get("layers") or {}).get("total", "—"), "seconds": res.get("total_seconds", "—")},
         "table": [{k: v for k, v in f.items() if k not in ("accepted_groups", "expired_groups")}
                   for f in P.get("table", []) if f["findings"] or f["level"] == "fails"],
         "worst": pe, "worst_left_out": n_fam - len(pe),
         "n_failing_zones": P.get("n_failing_zones", 0), "zones": [_zona_corta(z) for z in _zonas_falla(res)[:n_zonas]],
         **({"coverage_reason": next(g["coverage_reason"] for g in _grupos_de(res, pe) if g.get("coverage_reason"))}
            if any(g.get("coverage_reason") for g in _grupos_de(res, pe)) else {}),
         **({"wall_thresholds": UMBRALES_PAREDES} if any(x["check"] == "walls" for x in pe) else {}),
         "n_new_in_accepted_family": len(P.get("new_in_accepted_family") or []),
         "n_worsened": len(P.get("worsened") or []), "worsened": (P.get("worsened") or [])[:n_acept],
         "accepted": P.get("accepted", [])[:n_acept], "out_of_date": P.get("out_of_date", [])[:n_acept],
         "n_accepted": len(P.get("accepted", [])), "n_out_of_date": len(P.get("out_of_date", [])),
         "not_evaluated": (P.get("not_evaluated") or [])[:n_acept], "n_not_evaluated": len(P.get("not_evaluated") or []),
         "accepted_without_finding": len(P.get("accepted_without_finding", [])),
         "receipt": rec, "process": str(PurePosixPath(rec).with_name("process.json")) if rec else None,
         "accepted_file": P.get("accepted_file"),
         "level_criteria": {k: (P.get("level_criteria") or {}).get(k) for k in ("origin", "thresholds_mm",
                                                                                    "edited")},
         "fingerprint": {k: (hu.get(k) or "")[:12] or None for k in ("geometry", "process", "settings")},
         "warnings": [a[:160] for a in res.get("warnings", [])[:5]], "n_warnings": len(res.get("warnings", [])),
         "next_commands": _seguir(rec, P.get("accepted_file")) if rec else []}
    if P.get("relaxed_not_accepted") and rec:
        d["next_commands"].append(f"{ORDEN} accept rule:NAME --receipt {rec} --reason \"…\"")
    return d


def _grupos_de(res: dict, pe: list) -> list:
    gs = {g["id"]: g for c in res["checks"].values() for g in c.get("groups", [])}
    return [gs[p["group"]] for p in pe if p["group"] in gs]


def _texto(d: dict, res: dict) -> str:
    L = [d["verdict"]]
    if d.get("changed_rules"):
        L.append(d["changed_rules"])
    e = d["input"]
    L.append(f"3MF: {e['3mf']} · pieces: {e['parts']} · layers: {e['layers']} · {e['seconds']} s · fingerprint: "
             f"geometry {d['fingerprint']['geometry'] or '— (no fingerprint)'} process {d['fingerprint']['process'] or '—'} "
             f"settings {d['fingerprint']['settings'] or '— (no fingerprint (not evaluable))'}")
    c = d["level_criteria"]
    L.append(CRITERIO_LINEA + (" (changed: see CHANGED RULES)" if c.get("edited") else ""))
    for a in d["warnings"]:
        L.append(f"  warning: {a}")
    if d["n_warnings"] > len(d["warnings"]):
        L.append(f"  … {d['n_warnings'] - len(d['warnings'])} more warnings in the receipt")
    if d["table"]:
        L.append("\ncheck         level      findings   accepted    count  groups  families    expired   (in "
                 "findings; count = findings − accepted ones still valid)")
        for f in d["table"]:
            L.append(f"{f['check']:<13} {f['level']:<9} {f['findings']:>9} {f['accepted']:>10} "
                     f"{f['counting']:>8} {f['groups']:>7} {f['families']:>9} {f['out_of_date']:>10}")
    if d["zones"]:
        fuera = d["n_failing_zones"] - len(d["zones"])
        L.append(f"\nZones with failures ({d['n_failing_zones']}; a place on the part: groups ≤ zone_distance apart "
                 "in plan and in contiguous layers; from more to fewer failure findings not accepted)" +
                 (f"; {fuera} more: {ORDEN} query RECEIPT --what zones --level fails" if fuera else "") + ":")
        for i, z in enumerate(d["zones"], 1):
            t, c = z["size_mm"], z["box"]
            L.append(f"{i:>2}. {z['id']} layers {z['layers']} · {z['frame']} x "
                     f"{_fmt(c['x'][0])}–{_fmt(c['x'][1])} y {_fmt(c['y'][0])}–{_fmt(c['y'][1])} z "
                     f"{_fmt(c['z'][0])}–{_fmt(c['z'][1])} · {_fmt(t['length'])} × {_fmt(t['width'])} × "
                     f"{_fmt(t['height'])} mm · {', '.join(z['checks'])} · groups: {z['n_groups']} / families: "
                     f"{z['n_families']} · fails {z['fails_not_accepted']} not accepted, to_review "
                     f"{z['findings']['to_review']} · covers ≥ {_fmt(z['min_coverage'])} · {z['repetition']}")
    if d.get("coverage_reason"):
        L.append(f"Coverage: {d['coverage_reason']}")
    if d["worst"]:
        una = d["input"]["parts"] == 1
        L.append(f"\nWorst families: {len(d['worst'])} (the worst failure of each check, then by severity and "
                 "number of findings)" + (f"; {d['worst_left_out']} more in the receipt" if d["worst_left_out"] else "") +
                 (f"; piece: {d['worst'][0]['part']}" if una else "") + ":")
        for i, p in enumerate(d["worst"], 1):
            xy = f"{p['xy'][0]:.2f},{p['xy'][1]:.2f}" if p["xy"] else "—"
            nv = p.get("new_in_accepted_family")
            L.append(f"{i:>2}. {p['family']} × {p['n_groups']} (findings: {p['n_findings']}) {p['check']} "
                     f"{p['level'].upper() if p['level'] == 'fails' else p['level']}{' (ACCEPTED BUT EXPIRED)' if p.get('out_of_date') else ''}{f' ({nv} NEW in an accepted family)' if nv else ''} "
                     f"[{p['level_rule']}] — rep. {p['group']} layers {p['layers']} xy "
                     f"{xy}{'' if una else ' ' + str(p['part'])}: {p['measurement']}")
    if d["n_worsened"]:
        L.append(f"\nAccepted groups that have got worse (they count again): {d['n_worsened']}")
        for x in d["worsened"]:
            L.append(f"  {x['group']} (accepted in {x['accepted']}): {', '.join(x['gets_worse'])}")
    if d["n_accepted"]:
        L.append(f"\nAccepted and still valid ({d['n_accepted']}; they do not make the gate fail):")
        for a in d["accepted"]:
            L.append(f"  {a['id']} ({a['rule']}, groups: {a['groups']}, findings: {a['findings']}) — "
                     f"“{a['reason'][:150]}” ({a['date'][:10]})")
        if d["n_accepted"] > len(d["accepted"]):
            L.append(f"  … {d['n_accepted'] - len(d['accepted'])} more: {ORDEN} accepted --receipt RECEIPT")
    if d["n_out_of_date"]:
        L.append(f"\nAccepted but expired (they count again): {d['n_out_of_date']}")
        for a in d["out_of_date"]:
            L.append(f"  {a['id']} expired because of a change in {' and '.join(a['by'])} — "
                     f"{'; '.join(a.get('detail') or [])} — it was “{a['reason'][:120]}”")
    if d["n_not_evaluated"]:
        L.append(f"\nAccepted but not evaluable (partial analysis): {d['n_not_evaluated']}; they do not count (they "
                 "are evaluated when the whole part is checked):")
        for a in d["not_evaluated"]:
            L.append(f"  {a['id']} ({a['rule']}) — “{a['reason'][:120]}” ({a['date'][:10]})")
    if d["accepted_without_finding"]:
        L.append(f"\nAccepted in the file with no finding in this receipt: {d['accepted_without_finding']}")
    if d["receipt"]:
        L.append(f"\nComplete receipt: {d['receipt']}\nprocess.json: {d['process']}\naccepted findings: "
                 f"{d['accepted_file'] or '—'}")
        L.append("Next: " + " | ".join(d["next_commands"]))
    return "\n".join(L) + "\n"


def _recorta(x, n: int, guardar=("receipt",)):
    """Cadenas de más de n caracteres cortadas con «… (+k car.)»; las claves de `guardar` no se tocan."""
    if isinstance(x, str):
        return x if len(x) <= n else x[:n] + f"… (+{len(x) - n} char.)"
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
            d = {**d, "table": [f for f in d["table"] if f["findings"]]}
            # la parte, si es una, y los campos vacíos de los peores, una vez (como en el texto)
            una = d["input"]["parts"] == 1 and d["worst"]
            if una:
                d["input"] = {**d["input"], "component_part": d["worst"][0]["part"]}
            d["worst"] = [{k: v for k, v in p.items() if v is not None and not (una and k == "part")}
                           for p in d["worst"]]
            return json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        return _texto(d, res)
    for lim in (None, 300, 120, 60):
        for p, a, z in ((peores, 10, 8), (peores, 5, 8), (peores, 5, 5), (peores, 5, 3), (peores, 3, 3),
                        (peores, 2, 2), (peores, 1, 1), (min(peores, 6), 3, 2), (min(peores, 3), 2, 1), (1, 1, 1),
                        (0, 0, 0)):
            d = _datos_resumen(res, p, a, z)
            if lim is not None:
                d = _recorta(d, lim)
                d["verdict"] += " (long strings cut short to fit in 8000 characters)"
            s = ser(d)
            if len(s) < TOPE - 200:
                return s
    P = res["gate"]
    rec = res.get("_ruta_recibo") or P.get("receipt")
    m = {"verdict": _recorta(P["line"], 600) + " (minimal summary: no more fits in 8000 characters)",
         "code": P["code"], "receipt": _recorta(rec, 2000) if rec else None,
         "note": f"everything else is in the receipt: {ORDEN} query RECEIPT"}
    return json.dumps(m, ensure_ascii=False) if como_json else (
        f"{m['verdict']}\n\nComplete receipt: {m['receipt']}\n{m['note']}\n")


def resumen_texto(res: dict, peores: int = 10) -> str:
    """El resumen en texto (< 8000 caracteres). Si el recibo aún no tiene veredicto, se evalúa sin aceptados."""
    if "gate" not in res or "line" not in res["gate"]:
        evaluar(res, [])
    return _acotado(res, peores, False)


def resumen_json(res: dict, peores: int = 10) -> str:
    """El recibo pequeño: el resumen en JSON (< 8000 caracteres, siempre JSON válido). Si el recibo aún no tiene
    veredicto, se evalúa sin aceptados."""
    if "gate" not in res or "line" not in res["gate"]:
        evaluar(res, [])
    return _acotado(res, peores, True)
