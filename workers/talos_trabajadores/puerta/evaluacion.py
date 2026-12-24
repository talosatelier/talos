"""El veredicto de la puerta: mirar (análisis + niveles + aceptados), evaluar un recibo con unos aceptados (vigentes,
caducados por la huella, empeorados, nuevos en una familia aceptada, no evaluables en un análisis parcial; reglas
relajadas) y aceptar con motivo un grupo, una familia o una regla relajada."""

from __future__ import annotations

from pathlib import Path

from ..gcode_fino import analizar
from ..gcode_fino import proceso as PR
from .aceptados import anadir_aceptado, leer_aceptados
from .comun import NO_EVALUABLE_PARCIAL, ORDEN, REGLAS, VERSION, VERSION_ORIGEN, Error, _fmt, _num, hoy, mostrar
from .grupos import ESTADOS_HUECO, enriquecer
from .niveles import SIN_ANCHO_MIN, _cab, _completas
from .recibo import leer_recibo

# Un grupo aceptado deja de estar cubierto si en un recibo posterior es peor que la medida guardada más allá de esto
# (propuesta de Claude 28-11-2026, sin confirmar por Ale): medida en mm (soldado, distancia CAD–plástico, sobra,
# ancho de línea) +0,02 mm; área del trozo +10 %; perímetros, capas y estado del hueco: cualquier empeoramiento.
TOL_EMPEORA = {"mm": 0.02, "area_fraction": 0.10, "perimeters": 0, "layers": 0}


def mirar(ruta_3mf, stls=(), *, aceptados: Path | None = None, base: Path | None = None, proceso: Path | None = None,
          umbrales_op: dict | None = None, capas: tuple | None = None, procesos: int = 1, solo_stl: bool = False,
          relleno_cuenta: bool = False, reloj=None) -> dict:
    """Mira el G-code del 3MF laminado contra los STL (gcode_fino.analizar), pone niveles, grupos, familias y zonas y
    aplica los aceptados del fichero `aceptados` (que no exista = ninguno; roto = Error, antes de analizar nada).
    → el recibo completo, con el veredicto en res["gate"] (sin guardar: eso es recibo.guardar). Rutas del recibo
    relativas a `base` (o solo el nombre del fichero)."""
    acept = leer_aceptados(aceptados, mostrar(aceptados, base))
    res = analizar(ruta_3mf, list(stls or []), umbrales_op, capas=capas, procesos=max(1, procesos), solo_stl=solo_stl,
                   relleno_cuenta=relleno_cuenta, proceso=proceso, base=base)
    enriquecer(res)
    return evaluar(res, acept, aceptados, base=base, reloj=reloj)


def evaluar(res: dict, aceptados: list, ruta_aceptados=None, *, base: Path | None = None, reloj=None) -> dict:
    """Aplica los aceptados al recibo enriquecido y pone el veredicto de la puerta en res["gate"]. `ruta_aceptados`:
    el fichero del que salen (se guarda relativo a `base`, o solo su nombre)."""
    P = res.setdefault("gate", {"version": VERSION, "comes_from": VERSION_ORIGEN})
    hu = res.get("fingerprint") or {}
    por_id = {e["id"]: e for e in aceptados}
    usados = set()
    tabla = []
    n_falla = {"groups": 0, "families": set(), "findings": 0}
    acept_vistos, cad_vistos, no_eval = {}, {}, {}
    nuevos, empeorados = [], []
    # con análisis parcial (--only-stl, --layers, no evaluable) la huella no es la de la pieza entera: las aceptaciones
    # no se evalúan (ni vigentes ni caducadas) y no cuentan
    es_parcial = not res.get("complete")
    valores = _valores_reglas(res)
    for regla in REGLAS:
        c = res["checks"].get(regla) or {}
        for g in c.get("groups", []):
            g.pop("acceptance", None)
            e, ref = por_id.get(g["id"]), None
            if es_parcial and (e or por_id.get(g.get("family"))):
                e = e or por_id[g["family"]]
                usados.add(e["id"])
                g["acceptance"] = {"id": e["id"], "status": NO_EVALUABLE_PARCIAL, "reason": e["reason"],
                                   "date": e["date"]}
                x = no_eval.setdefault(e["id"], {"id": e["id"], "reason": e["reason"], "date": e["date"],
                                                 "groups": 0, "findings": 0, "rule": regla})
                x["groups"] += 1
                x["findings"] += g["n_findings"]
                e = None
            elif e is not None:
                ref = e.get("worst")
            elif g.get("family") in por_id:
                ef = por_id[g["family"]]
                usados.add(ef["id"])
                if g["id"] in (ef.get("accepted_groups") or []):
                    e, ref = ef, (ef.get("worst") or {}).get(g["id"])
                else:
                    g["acceptance"] = {"id": ef["id"], "status": "new_in_family", "reason": ef["reason"],
                                       "date": ef["date"]}
                    nuevos.append(g["id"])
            if e is not None:
                usados.add(e["id"])
                por, det = _caducidad(e, hu, valores)
                emp = [] if por else _empeora(regla, ref, g.get("worst_measurement") or {})
                estado = "out_of_date" if por else "worsened" if emp else "accepted"
                g["acceptance"] = {"id": e["id"], "status": estado, "reason": e["reason"], "date": e["date"],
                                   **({"by": por, "detail": det} if por else {}), **({"gets_worse": emp} if emp else {})}
                if emp:
                    empeorados.append({"group": g["id"], "accepted": e["id"], "gets_worse": emp})
                dst = cad_vistos if por else acept_vistos
                x = dst.setdefault(e["id"], {"id": e["id"], "reason": e["reason"], "date": e["date"], "groups": 0,
                                             "findings": 0, "rule": regla,
                                             **({"by": por, "detail": det} if por else {})})
                x["groups"] += 1
                x["findings"] += g["n_findings"]
            if g["level"] == "fails" and (g.get("acceptance") or {}).get("status") != "accepted":
                n_falla["groups"] += 1
                n_falla["families"].add(g["family"])
                n_falla["findings"] += g["n_findings"]
        for nivel in ("fails", "to_review"):
            gs = [g for g in c.get("groups", []) if g["level"] == nivel]
            ga = [g for g in gs if (g.get("acceptance") or {}).get("status") == "accepted"]
            gc = [g for g in gs if (g.get("acceptance") or {}).get("status") == "out_of_date"]
            n_h, n_a = sum(g["n_findings"] for g in gs), sum(g["n_findings"] for g in ga)
            tabla.append({"check": regla, "level": nivel, "raw_verdict": c.get("verdict"),
                          "findings": n_h, "accepted": n_a, "counting": n_h - n_a, "groups": len(gs),
                          "families": len({g["family"] for g in gs}), "out_of_date": sum(g["n_findings"] for g in gc),
                          "accepted_groups": len(ga), "expired_groups": len(gc)})
    # zonas: hallazgos de falla sin aceptar en cada una
    gest = {g["id"]: g for c in res["checks"].values() for g in c.get("groups", [])}
    for z in res.get("zones") or []:
        gf = [gest[i] for i in z["groups"] if gest[i]["level"] == "fails"
              and (gest[i].get("acceptance") or {}).get("status") != "accepted"]
        z["fails_not_accepted"] = sum(g["n_findings"] for g in gf)
        z["failing_groups_not_accepted"] = len(gf)
    n_zonas = sum(1 for z in res.get("zones") or [] if z["fails_not_accepted"])
    # reglas cambiadas por valor frente a las del 3MF sin tocar; una relajada cuenta como falla hasta aceptarla
    cambios = []
    if (res.get("process") or {}).get("rules"):
        cambios = PR.cambiadas(_completas(res, _cab(res)), _cab(res), res["process"].get("overwritten"))
    for cb in cambios:
        if cb["direction"] != "relaxed":
            continue
        e = por_id.get(f"rule:{cb['rule']}")
        cb["status"] = "not accepted"
        if e is not None:
            usados.add(e["id"])
            por = _caducidad(e, hu, valores)[0]
            cb["status"] = (NO_EVALUABLE_PARCIAL if es_parcial else
                            f"accepted but expired ({' and '.join(por)})" if por else
                            "accepted but expired (another value)" if e.get("used") != cb["used"] else "accepted")
            cb["reason"] = e["reason"]
            if es_parcial:
                no_eval.setdefault(e["id"], {"id": e["id"], "reason": e["reason"], "date": e["date"], "groups": 0,
                                             "findings": 0, "rule": cb["rule"]})
    relajadas = [cb["rule"] for cb in cambios if cb["direction"] == "relaxed" and cb.get("status") != "accepted"]
    sin_mirar = {r: c.get("layers_with_error") or {} for r, c in res["checks"].items()
                 if c.get("layers_with_error") or c.get("verdict") == "not_evaluated"}
    completo = bool(res.get("complete"))
    # el nivel de un hueco abierto depende de su ancho mínimo; un hallazgo que no lo trae → no se sabe
    sin_min = sum(1 for h in (res["checks"].get("gaps") or {}).get("findings", [])
                  if (h.get("detail") or {}).get("status") == "open"
                  and "min_gap_width_mm" not in (h.get("detail") or {}))
    if res.get("code") == 2:
        codigo, que = 2, "NOT EVALUABLE"
    elif sin_min:
        codigo, que = 2, "NOT EVALUABLE"
    elif sin_mirar:
        codigo, que = 2, "NOT EVALUABLE"
    elif n_falla["groups"] or relajadas:
        codigo, que = 1, "FAILS"
    elif not completo:
        codigo, que = 2, "NOT EVALUABLE (PARTIAL: no failures in what was checked, but not everything was checked)"
    else:
        codigo, que = 0, "PASSES"
    n_mirar = sum(f["counting"] for f in tabla if f["level"] == "to_review")
    if codigo == 0 and n_mirar:
        que = f"PASSES WITH {n_mirar} TO REVIEW"
    if codigo == 2 and res.get("code") == 2:
        detalle = res.get("message", "")
    else:
        detalle = (f"failures not accepted: {len(n_falla['families'])} families / {n_falla['groups']} groups / "
                   f"{n_falla['findings']} findings; zones with failures: {n_zonas}; findings to review: {n_mirar}; "
                   f"accepted: {len(acept_vistos)}; accepted but expired: {len(cad_vistos)}")
        if nuevos:
            detalle += f"; new in an accepted family (not covered): {len(nuevos)}"
        if empeorados:
            detalle += f"; accepted groups that have got worse (not covered): {len(empeorados)}"
        if no_eval:
            detalle += f"; accepted but not evaluable (partial analysis), they do not count: {len(no_eval)}"
        if relajadas:
            detalle = f"relaxed rule not accepted: {', '.join(relajadas)}; " + detalle
        if sin_mirar:
            detalle = ("could not be checked: " + "; ".join(
                f"{r} ({len(e)} layers: {', '.join(map(str, list(e)[:5]))})" if e else f"{r} (not checked)"
                for r, e in sin_mirar.items()) + "; also " + detalle)
        if sin_min:
            detalle = (f"{SIN_ANCHO_MIN} ({sin_min} findings of open gaps without it); also " + detalle)
    parcial = ""
    m = (res.get("layers") or {}).get("inspected")
    if isinstance(m, list) and m:
        parcial += f" — PARTIAL: layers {m[0]}–{m[-1]} of {res['layers']['total']}"
    psm = res.get("parts_not_inspected") or []
    if psm:
        parcial += (" — PARTIAL: pieces not checked: " + ", ".join(f"{x!s:.60}" for x in psm[:5]) +
                    (f" and {len(psm) - 5} more" if len(psm) > 5 else ""))
    P.update({"code": codigo, "verdict": "passes" if codigo == 0 else "fails" if codigo == 1 else "not_evaluable",
              "line": f"GATE gcode_fino {VERSION}: {que} [rc {codigo}] — {detalle}{parcial}",
              "table": tabla, "fails_not_accepted": {**n_falla, "families": len(n_falla["families"])},
              "n_failing_zones": n_zonas,
              "changed_rules": cambios, "relaxed_not_accepted": relajadas,
              "new_in_accepted_family": nuevos, "worsened": empeorados,
              "accepted_file": mostrar(ruta_aceptados, base) if ruta_aceptados else None,
              "accepted": list(acept_vistos.values()), "out_of_date": list(cad_vistos.values()),
              "not_evaluated": list(no_eval.values()),
              "accepted_without_finding": sorted(set(por_id) - usados), "evaluated": hoy(reloj)})
    return res


def _empeora(regla: str, antes: dict | None, ahora: dict) -> list:
    """Motivos por los que `ahora` es peor que `antes` más allá de TOL_EMPEORA (lista vacía = no empeora)."""
    if not antes:
        return ["accepted without a stored measurement"]
    out = []
    if ahora.get("layers", 0) > antes.get("layers", 0) + TOL_EMPEORA["layers"]:
        out.append(f"more layers ({antes.get('layers')} → {ahora['layers']})")
    a, b = antes.get("measured"), ahora.get("measured")
    if a is not None and b is not None:
        tol = TOL_EMPEORA["perimeters"] if regla == "walls" else TOL_EMPEORA["mm"]
        if (b < a - tol) if regla in ("walls", "widths") else (b > a + tol):
            out.append(f"measurement {_fmt(a)} → {_fmt(b)}")
    if ESTADOS_HUECO.get(ahora.get("status"), 0) > ESTADOS_HUECO.get(antes.get("status"), 0):
        out.append(f"{str(antes.get('status')).replace('_', ' ')} → {str(ahora.get('status')).replace('_', ' ')}")
    if (ahora.get("area_mm2") or 0) > (antes.get("area_mm2") or 0) * (1 + TOL_EMPEORA["area_fraction"]) + 1e-9:
        out.append(f"area {_fmt(antes.get('area_mm2'))} → {_fmt(ahora.get('area_mm2'))} mm²")
    return out


def _caduca_por(e: dict, hu: dict) -> list:
    """Partes de la huella que han cambiado desde la aceptación (una aceptación sin la huella de ajustes caduca)."""
    return [n for n, k in (("geometry", "geometry"), ("process", "process"), ("slicing settings", "settings"))
            if not e["fingerprint"].get(k) or e["fingerprint"].get(k) != hu.get(k)]


def _valores_reglas(res: dict) -> dict:
    """Valor efectivo de cada regla del recibo (las de factor sobrescritas por opción, en mm); se guarda al aceptar
    para poder decir luego qué regla cambió."""
    return {r["rule"]: (r["value"] if r.get("overwritten_mm") is None else f"{_num(r['overwritten_mm'])} mm")
            for r in (res.get("process") or {}).get("rules") or []}


def _caducidad(e: dict, hu: dict, ahora: dict) -> tuple:
    """(partes de la huella que cambiaron, una frase por parte con qué cambió). Proceso: qué reglas y de qué valor a
    cuál, si la aceptación guardó los valores; si no, mensaje genérico. No estrecha nada: caduca igual."""
    por = _caduca_por(e, hu)
    det = []
    if "geometry" in por:
        det.append("geometry: the mesh or the orientation of some piece")
    if "process" in por:
        antes = e.get("rules")
        if not isinstance(antes, dict):
            det.append("process: no detail (accepted before 2.3.0, without the values of the rules)")
        else:
            uni = {r["rule"]: r["unit"] for r in PR.generar({})}
            cs = []
            for n in sorted(set(antes) | set(ahora)):
                u = uni.get(n, "")
                u = f" {u}" if u not in ("", "level", "yes/no") and isinstance(ahora.get(n), (int, float)) else ""
                if n not in ahora:
                    cs.append(f"{n} removed (was {_fmt(antes[n])})")
                elif n not in antes:
                    cs.append(f"{n} new = {_fmt(ahora[n])}{u}")
                elif antes[n] != ahora[n]:
                    cs.append(f"{n} {_fmt(antes[n])} → {_fmt(ahora[n])}{u}")
            det.append("process: " + ("; ".join(cs[:5]) + (f" and {len(cs) - 5} more" if len(cs) > 5 else "") if cs else
                                      "no rule changed its value (its description, unit or reference changed)"))
    if "slicing settings" in por:
        det.append("slicing settings: G-code header, per-object settings or layer profile")
    return por, det


def aceptar(recibo: Path, ident: str, motivo: str, ruta_aceptados: Path | None = None, *, base: Path | None = None,
            reloj=None) -> str:
    """Acepta con motivo un grupo (G-…), una familia (F-…: sus grupos de ahora y la peor medida de cada uno) o una
    regla relajada (regla:NAME) del recibo guardado `recibo`, con su huella. Escribe en `ruta_aceptados` (por
    defecto, el fichero que usó mirar, relativo a `base`). → una línea con lo hecho. Error si no se puede."""
    if not motivo or not motivo.strip():
        raise Error("the reason is required and cannot be empty")
    res = leer_recibo(recibo, base)
    nombre_r = res["_ruta_recibo"]
    hu = res.get("fingerprint")
    if not hu or not hu.get("geometry") or not hu.get("settings"):
        raise Error(f"the receipt {nombre_r} does not have the complete fingerprint (not evaluable?): nothing can be "
                    f"accepted against it; check again with {ORDEN} inspect")
    if ruta_aceptados is None:
        guardada = (res.get("gate") or {}).get("accepted_file")
        if not guardada:
            raise Error("the file of accepted findings is unknown: pass it with --accepted")
        ruta_aceptados = Path(base or ".") / guardada
    ruta_aceptados = Path(ruta_aceptados)
    nombre_a = mostrar(ruta_aceptados, base)
    obj, extra = None, {}
    if ident.startswith("rule:"):
        evaluar(res, [], reloj=reloj)
        cb = next((x for x in res["gate"].get("changed_rules", []) if f"rule:{x['rule']}" == ident), None)
        if cb is None or cb["direction"] != "relaxed":
            raise Error(f"“{ident}” is not a relaxed rule in the receipt {nombre_r} (relaxed: "
                        f"{', '.join(res['gate'].get('relaxed_not_accepted') or []) or 'none'})")
        obj = ("rule", cb["rule"], "relaxed", 0, 0, f"{cb['rule']} {_fmt(cb['default'])} → {_fmt(cb['used'])} "
                                                       f"{cb['unit']} ({cb['source']})")
        extra = {"default": cb["default"], "used": cb["used"], "unit": cb["unit"]}
    for c in res["checks"].values():
        for g in c.get("groups", []):
            if g["id"] == ident:
                obj = ("group", g["rule"], g["level"], 1, g["n_findings"], g.get("text"))
                extra = {"layers": f"{g['first_layer']}–{g['last_layer']}", "xy": g["xy"], "part": g["part"],
                         "worst": g.get("worst_measurement")}
        for f in c.get("families", []):
            if f["id"] == ident:
                obj = ("family", f["rule"], f["level"], f["n_groups"], f["n_findings"], f["signature"])
                gs = {g["id"]: g for g in c.get("groups", [])}
                extra = {"accepted_groups": list(f["groups"]),
                         "worst": {i: gs[i].get("worst_measurement") for i in f["groups"]}}
    if obj is None:
        raise Error(f"“{ident}” is not in the receipt {nombre_r} (neither as a group, nor as a family, nor as a "
                    "relaxed rule)")
    e = {"id": ident, "type": obj[0], "rule": obj[1], "level": obj[2], "groups": obj[3], "findings": obj[4],
         "description": obj[5], **extra, "reason": motivo.strip(), "date": hoy(reloj),
         "fingerprint": {k: hu[k] for k in ("geometry", "process", "settings")}, "rules": _valores_reglas(res),
         "receipt": nombre_r}
    previo = anadir_aceptado(ruta_aceptados, e, nombre_a)
    que = (f"relaxed rule {obj[5]}" if obj[0] == "rule" else
           f"{obj[0]} of {obj[1]}, level {obj[2]}, groups: {obj[3]}, findings: {obj[4]}")
    return (f"{'accepted again (replaces the one of ' + previo[0]['date'] + ')' if previo else 'accepted'} {ident} "
            f"({que}) with the reason “{e['reason'][:200]}” → {nombre_a}. See the gate: {ORDEN} summary {nombre_r}")
