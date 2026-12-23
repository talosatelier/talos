"""El veredicto de la puerta: mirar (análisis + niveles + aceptados), evaluar un recibo con unos aceptados (vigentes,
caducados por la huella, empeorados, nuevos en una familia aceptada, no evaluables en un análisis parcial; reglas
relajadas) y aceptar con motivo un grupo, una familia o una regla relajada."""

from __future__ import annotations

from pathlib import Path

from ..gcode_fino import analizar
from ..gcode_fino import proceso as PR
from ..gcode_fino import rule_texts as RT
from .aceptados import anadir_aceptado, leer_aceptados
from .comun import NO_EVALUABLE_PARCIAL, ORDEN, REGLAS, VERSION, VERSION_ORIGEN, Error, _en, _fmt, _num, hoy, mostrar
from .grupos import ESTADOS_HUECO, enriquecer
from .niveles import SIN_ANCHO_MIN, _cab, _completas
from .recibo import leer_recibo

# Un grupo aceptado deja de estar cubierto si en un recibo posterior es peor que la medida guardada más allá de esto
# (propuesta de Claude 28-11-2026, sin confirmar por Ale): medida en mm (soldado, distancia CAD–plástico, sobra,
# ancho de línea) +0,02 mm; área del trozo +10 %; perímetros, capas y estado del hueco: cualquier empeoramiento.
TOL_EMPEORA = {"mm": 0.02, "fraccion_area": 0.10, "perimetros": 0, "capas": 0}


def mirar(ruta_3mf, stls=(), *, aceptados: Path | None = None, base: Path | None = None, proceso: Path | None = None,
          umbrales_op: dict | None = None, capas: tuple | None = None, procesos: int = 1, solo_stl: bool = False,
          relleno_cuenta: bool = False, reloj=None) -> dict:
    """Mira el G-code del 3MF laminado contra los STL (gcode_fino.analizar), pone niveles, grupos, familias y zonas y
    aplica los aceptados del fichero `aceptados` (que no exista = ninguno; roto = Error, antes de analizar nada).
    → el recibo completo, con el veredicto en res["puerta"] (sin guardar: eso es recibo.guardar). Rutas del recibo
    relativas a `base` (o solo el nombre del fichero)."""
    acept = leer_aceptados(aceptados, mostrar(aceptados, base))
    res = analizar(ruta_3mf, list(stls or []), umbrales_op, capas=capas, procesos=max(1, procesos), solo_stl=solo_stl,
                   relleno_cuenta=relleno_cuenta, proceso=proceso, base=base)
    enriquecer(res)
    return evaluar(res, acept, aceptados, base=base, reloj=reloj)


def evaluar(res: dict, aceptados: list, ruta_aceptados=None, *, base: Path | None = None, reloj=None) -> dict:
    """Aplica los aceptados al recibo enriquecido y pone el veredicto de la puerta en res["puerta"]. `ruta_aceptados`:
    el fichero del que salen (se guarda relativo a `base`, o solo su nombre)."""
    P = res.setdefault("puerta", {"version": VERSION, "procede_de": VERSION_ORIGEN})
    hu = res.get("huella") or {}
    por_id = {e["id"]: e for e in aceptados}
    usados = set()
    tabla = []
    n_falla = {"grupos": 0, "familias": set(), "hallazgos": 0}
    acept_vistos, cad_vistos, no_eval = {}, {}, {}
    nuevos, empeorados = [], []
    # con análisis parcial (--solo-stl, --capas, no evaluable) la huella no es la de la pieza entera: las aceptaciones
    # no se evalúan (ni vigentes ni caducadas) y no cuentan
    es_parcial = not res.get("completo")
    valores = _valores_reglas(res)
    for regla in REGLAS:
        c = res["comprobaciones"].get(regla) or {}
        for g in c.get("grupos", []):
            g.pop("aceptacion", None)
            e, ref = por_id.get(g["id"]), None
            if es_parcial and (e or por_id.get(g.get("familia"))):
                e = e or por_id[g["familia"]]
                usados.add(e["id"])
                g["aceptacion"] = {"id": e["id"], "estado": NO_EVALUABLE_PARCIAL, "motivo": e["motivo"],
                                   "fecha": e["fecha"]}
                x = no_eval.setdefault(e["id"], {"id": e["id"], "motivo": e["motivo"], "fecha": e["fecha"],
                                                 "grupos": 0, "hallazgos": 0, "regla": regla})
                x["grupos"] += 1
                x["hallazgos"] += g["n_hallazgos"]
                e = None
            elif e is not None:
                ref = e.get("peor")
            elif g.get("familia") in por_id:
                ef = por_id[g["familia"]]
                usados.add(ef["id"])
                if g["id"] in (ef.get("grupos_aceptados") or []):
                    e, ref = ef, (ef.get("peores") or {}).get(g["id"])
                else:
                    g["aceptacion"] = {"id": ef["id"], "estado": "nuevo_en_familia", "motivo": ef["motivo"],
                                       "fecha": ef["fecha"]}
                    nuevos.append(g["id"])
            if e is not None:
                usados.add(e["id"])
                por, det = _caducidad(e, hu, valores)
                emp = [] if por else _empeora(regla, ref, g.get("peor_medida") or {})
                estado = "caducado" if por else "empeorado" if emp else "aceptado"
                g["aceptacion"] = {"id": e["id"], "estado": estado, "motivo": e["motivo"], "fecha": e["fecha"],
                                   **({"por": por, "detalle": det} if por else {}), **({"empeora": emp} if emp else {})}
                if emp:
                    empeorados.append({"grupo": g["id"], "aceptado": e["id"], "empeora": emp})
                dst = cad_vistos if por else acept_vistos
                x = dst.setdefault(e["id"], {"id": e["id"], "motivo": e["motivo"], "fecha": e["fecha"], "grupos": 0,
                                             "hallazgos": 0, "regla": regla,
                                             **({"por": por, "detalle": det} if por else {})})
                x["grupos"] += 1
                x["hallazgos"] += g["n_hallazgos"]
            if g["nivel"] == "falla" and (g.get("aceptacion") or {}).get("estado") != "aceptado":
                n_falla["grupos"] += 1
                n_falla["familias"].add(g["familia"])
                n_falla["hallazgos"] += g["n_hallazgos"]
        for nivel in ("falla", "a_mirar"):
            gs = [g for g in c.get("grupos", []) if g["nivel"] == nivel]
            ga = [g for g in gs if (g.get("aceptacion") or {}).get("estado") == "aceptado"]
            gc = [g for g in gs if (g.get("aceptacion") or {}).get("estado") == "caducado"]
            n_h, n_a = sum(g["n_hallazgos"] for g in gs), sum(g["n_hallazgos"] for g in ga)
            tabla.append({"comprobacion": regla, "nivel": nivel, "veredicto_crudo": c.get("veredicto"),
                          "hallazgos": n_h, "aceptados": n_a, "cuentan": n_h - n_a, "grupos": len(gs),
                          "familias": len({g["familia"] for g in gs}), "caducados": sum(g["n_hallazgos"] for g in gc),
                          "grupos_aceptados": len(ga), "grupos_caducados": len(gc)})
    # zonas: hallazgos de falla sin aceptar en cada una
    gest = {g["id"]: g for c in res["comprobaciones"].values() for g in c.get("grupos", [])}
    for z in res.get("zonas") or []:
        gf = [gest[i] for i in z["grupos"] if gest[i]["nivel"] == "falla"
              and (gest[i].get("aceptacion") or {}).get("estado") != "aceptado"]
        z["falla_sin_aceptar"] = sum(g["n_hallazgos"] for g in gf)
        z["grupos_falla_sin_aceptar"] = len(gf)
    n_zonas = sum(1 for z in res.get("zonas") or [] if z["falla_sin_aceptar"])
    # reglas cambiadas por valor frente a las del 3MF sin tocar; una relajada cuenta como falla hasta aceptarla
    cambios = []
    if (res.get("proceso") or {}).get("reglas"):
        cambios = PR.cambiadas(_completas(res, _cab(res)), _cab(res), res["proceso"].get("sobrescritas"))
    for cb in cambios:
        if cb["sentido"] != "relajada":
            continue
        e = por_id.get(f"regla:{cb['regla']}")
        cb["estado"] = "sin aceptar"
        if e is not None:
            usados.add(e["id"])
            por = _caducidad(e, hu, valores)[0]
            cb["estado"] = (NO_EVALUABLE_PARCIAL if es_parcial else
                            f"aceptada caducada ({' y '.join(por)})" if por else
                            "aceptada caducada (otro valor)" if e.get("usado") != cb["usado"] else "aceptada")
            cb["motivo"] = e["motivo"]
            if es_parcial:
                no_eval.setdefault(e["id"], {"id": e["id"], "motivo": e["motivo"], "fecha": e["fecha"], "grupos": 0,
                                             "hallazgos": 0, "regla": cb["regla"]})
    relajadas = [cb["regla"] for cb in cambios if cb["sentido"] == "relajada" and cb.get("estado") != "aceptada"]
    sin_mirar = {r: c.get("capas_con_error") or {} for r, c in res["comprobaciones"].items()
                 if c.get("capas_con_error") or c.get("veredicto") == "no_evaluado"}
    completo = bool(res.get("completo"))
    # el nivel de un hueco abierto depende de su ancho mínimo; un hallazgo que no lo trae → no se sabe
    sin_min = sum(1 for h in (res["comprobaciones"].get("huecos") or {}).get("hallazgos", [])
                  if (h.get("detalle") or {}).get("estado") == "abierto"
                  and "ancho_hueco_min_mm" not in (h.get("detalle") or {}))
    if res.get("codigo") == 2:
        codigo, que = 2, "NOT EVALUABLE"
    elif sin_min:
        codigo, que = 2, "NOT EVALUABLE"
    elif sin_mirar:
        codigo, que = 2, "NOT EVALUABLE"
    elif n_falla["grupos"] or relajadas:
        codigo, que = 1, "FAILS"
    elif not completo:
        codigo, que = 2, "NOT EVALUABLE (PARTIAL: no failures in what was checked, but not everything was checked)"
    else:
        codigo, que = 0, "PASSES"
    n_mirar = sum(f["cuentan"] for f in tabla if f["nivel"] == "a_mirar")
    if codigo == 0 and n_mirar:
        que = f"PASSES WITH {n_mirar} TO REVIEW"
    if codigo == 2 and res.get("codigo") == 2:
        detalle = res.get("mensaje", "")
    else:
        detalle = (f"failures not accepted: {len(n_falla['familias'])} families / {n_falla['grupos']} groups / "
                   f"{n_falla['hallazgos']} findings; zones with failures: {n_zonas}; findings to review: {n_mirar}; "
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
    m = (res.get("capas") or {}).get("miradas")
    if isinstance(m, list) and m:
        parcial += f" — PARTIAL: layers {m[0]}–{m[-1]} of {res['capas']['total']}"
    psm = res.get("partes_sin_mirar") or []
    if psm:
        parcial += (" — PARTIAL: pieces not checked: " + ", ".join(f"{x!s:.60}" for x in psm[:5]) +
                    (f" and {len(psm) - 5} more" if len(psm) > 5 else ""))
    P.update({"codigo": codigo, "veredicto": "pasa" if codigo == 0 else "falla" if codigo == 1 else "no_evaluable",
              "linea": f"GATE gcode_fino {VERSION}: {que} [rc {codigo}] — {detalle}{parcial}",
              "tabla": tabla, "falla_sin_aceptar": {**n_falla, "familias": len(n_falla["familias"])},
              "n_zonas_falla": n_zonas,
              "reglas_cambiadas": cambios, "relajadas_sin_aceptar": relajadas,
              "nuevos_en_familia_aceptada": nuevos, "empeorados": empeorados,
              "aceptados_fichero": mostrar(ruta_aceptados, base) if ruta_aceptados else None,
              "aceptados": list(acept_vistos.values()), "caducados": list(cad_vistos.values()),
              "no_evaluados": list(no_eval.values()),
              "aceptados_sin_hallazgo": sorted(set(por_id) - usados), "evaluado": hoy(reloj)})
    return res


def _empeora(regla: str, antes: dict | None, ahora: dict) -> list:
    """Motivos por los que `ahora` es peor que `antes` más allá de TOL_EMPEORA (lista vacía = no empeora)."""
    if not antes:
        return ["accepted without a stored measurement"]
    out = []
    if ahora.get("capas", 0) > antes.get("capas", 0) + TOL_EMPEORA["capas"]:
        out.append(f"more layers ({antes.get('capas')} → {ahora['capas']})")
    a, b = antes.get("medido"), ahora.get("medido")
    if a is not None and b is not None:
        tol = TOL_EMPEORA["perimetros"] if regla == "paredes" else TOL_EMPEORA["mm"]
        if (b < a - tol) if regla in ("paredes", "anchos") else (b > a + tol):
            out.append(f"measurement {_fmt(a)} → {_fmt(b)}")
    if ESTADOS_HUECO.get(ahora.get("estado"), 0) > ESTADOS_HUECO.get(antes.get("estado"), 0):
        out.append(f"{_en(antes.get('estado'))} → {_en(ahora.get('estado'))}")
    if (ahora.get("area_mm2") or 0) > (antes.get("area_mm2") or 0) * (1 + TOL_EMPEORA["fraccion_area"]) + 1e-9:
        out.append(f"area {_fmt(antes.get('area_mm2'))} → {_fmt(ahora.get('area_mm2'))} mm²")
    return out


def _caduca_por(e: dict, hu: dict) -> list:
    """Partes de la huella que han cambiado desde la aceptación (una aceptación sin la huella de ajustes caduca)."""
    return [n for n, k in (("geometría", "geometria"), ("proceso", "proceso"), ("ajustes de laminado", "ajustes"))
            if not e["huella"].get(k) or e["huella"].get(k) != hu.get(k)]


def _valores_reglas(res: dict) -> dict:
    """Valor efectivo de cada regla del recibo (las de factor sobrescritas por opción, en mm); se guarda al aceptar
    para poder decir luego qué regla cambió."""
    return {r["regla"]: (r["valor"] if r.get("sobrescrita_mm") is None else f"{_num(r['sobrescrita_mm'])} mm")
            for r in (res.get("proceso") or {}).get("reglas") or []}


def _caducidad(e: dict, hu: dict, ahora: dict) -> tuple:
    """(partes de la huella que cambiaron, una frase por parte con qué cambió). Proceso: qué reglas y de qué valor a
    cuál, si la aceptación guardó los valores; si no, mensaje genérico. No estrecha nada: caduca igual."""
    por = _caduca_por(e, hu)
    det = []
    if "geometría" in por:
        det.append("geometry: the mesh or the orientation of some piece")
    if "proceso" in por:
        antes = e.get("reglas")
        if not isinstance(antes, dict):
            det.append("process: no detail (accepted before 2.3.0, without the values of the rules)")
        else:
            uni = {r["regla"]: r["unidad"] for r in PR.generar({})}
            cs = []
            for n in sorted(set(antes) | set(ahora)):
                u = uni.get(n, "")
                u = f" {u}" if u not in ("", "nivel", "sí/no") and isinstance(ahora.get(n), (int, float)) else ""
                if n not in ahora:
                    cs.append(f"{n} removed (was {_fmt(antes[n])})")
                elif n not in antes:
                    cs.append(f"{n} new = {_fmt(ahora[n])}{u}")
                elif antes[n] != ahora[n]:
                    cs.append(f"{n} {_fmt(antes[n])} → {_fmt(ahora[n])}{u}")
            det.append("process: " + ("; ".join(cs[:5]) + (f" and {len(cs) - 5} more" if len(cs) > 5 else "") if cs else
                                      "no rule changed its value (its description, unit or reference changed)"))
    if "ajustes de laminado" in por:
        det.append("slicing settings: G-code header, per-object settings or layer profile")
    return por, det


def aceptar(recibo: Path, ident: str, motivo: str, ruta_aceptados: Path | None = None, *, base: Path | None = None,
            reloj=None) -> str:
    """Acepta con motivo un grupo (G-…), una familia (F-…: sus grupos de ahora y la peor medida de cada uno) o una
    regla relajada (regla:NOMBRE) del recibo guardado `recibo`, con su huella. Escribe en `ruta_aceptados` (por
    defecto, el fichero que usó mirar, relativo a `base`). → una línea con lo hecho. Error si no se puede."""
    if not motivo or not motivo.strip():
        raise Error("the reason is required and cannot be empty")
    res = leer_recibo(recibo, base)
    nombre_r = res["_ruta_recibo"]
    hu = res.get("huella")
    if not hu or not hu.get("geometria") or not hu.get("ajustes"):
        raise Error(f"the receipt {nombre_r} does not have the complete fingerprint (not evaluable?): nothing can be "
                    f"accepted against it; check again with {ORDEN} mirar")
    if ruta_aceptados is None:
        guardada = (res.get("puerta") or {}).get("aceptados_fichero")
        if not guardada:
            raise Error("the file of accepted findings is unknown: pass it with --aceptados")
        ruta_aceptados = Path(base or ".") / guardada
    ruta_aceptados = Path(ruta_aceptados)
    nombre_a = mostrar(ruta_aceptados, base)
    obj, extra = None, {}
    if ident.startswith("regla:"):
        evaluar(res, [], reloj=reloj)
        cb = next((x for x in res["puerta"].get("reglas_cambiadas", []) if f"regla:{x['regla']}" == ident), None)
        if cb is None or cb["sentido"] != "relajada":
            raise Error(f"“{ident}” is not a relaxed rule in the receipt {nombre_r} (relaxed: "
                        f"{', '.join(res['puerta'].get('relajadas_sin_aceptar') or []) or 'none'})")
        obj = ("regla", cb["regla"], "relajada", 0, 0, f"{cb['regla']} {_fmt(cb['defecto'])} → {_fmt(cb['usado'])} "
                                                       f"{RT.unit_text(cb['unidad'])} ({_en(cb['fuente'])})")
        extra = {"defecto": cb["defecto"], "usado": cb["usado"], "unidad": cb["unidad"]}
    for c in res["comprobaciones"].values():
        for g in c.get("grupos", []):
            if g["id"] == ident:
                obj = ("grupo", g["regla"], g["nivel"], 1, g["n_hallazgos"], g.get("texto"))
                extra = {"capas": f"{g['capa_ini']}–{g['capa_fin']}", "xy": g["xy"], "pieza": g["pieza"],
                         "peor": g.get("peor_medida")}
        for f in c.get("familias", []):
            if f["id"] == ident:
                obj = ("familia", f["regla"], f["nivel"], f["n_grupos"], f["n_hallazgos"], f["firma"])
                gs = {g["id"]: g for g in c.get("grupos", [])}
                extra = {"grupos_aceptados": list(f["grupos"]),
                         "peores": {i: gs[i].get("peor_medida") for i in f["grupos"]}}
    if obj is None:
        raise Error(f"“{ident}” is not in the receipt {nombre_r} (neither as a group, nor as a family, nor as a "
                    "relaxed rule)")
    e = {"id": ident, "tipo": obj[0], "regla": obj[1], "nivel": obj[2], "grupos": obj[3], "hallazgos": obj[4],
         "descripcion": obj[5], **extra, "motivo": motivo.strip(), "fecha": hoy(reloj),
         "huella": {k: hu[k] for k in ("geometria", "proceso", "ajustes")}, "reglas": _valores_reglas(res),
         "recibo": nombre_r}
    previo = anadir_aceptado(ruta_aceptados, e, nombre_a)
    que = (f"relaxed rule {obj[5]}" if obj[0] == "regla" else
           f"{_en(obj[0])} of {obj[1]}, level {obj[2]}, groups: {obj[3]}, findings: {obj[4]}")
    return (f"{'accepted again (replaces the one of ' + previo[0]['fecha'] + ')' if previo else 'accepted'} {ident} "
            f"({que}) with the reason “{e['motivo'][:200]}” → {nombre_a}. See the gate: {ORDEN} resumen {nombre_r}")
