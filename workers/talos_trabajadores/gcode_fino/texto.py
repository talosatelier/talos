"""Salida de texto del recibo: hallazgos contiguos agrupados por capas."""

from __future__ import annotations

import math

from .metodo import REGLAS
from .rule_texts import STATES


def agrupar(hs: list, dist: float = 2.0, max_dif_capas: int = 1) -> list:
    grupos: list = []
    abiertos: dict = {}
    for h in sorted(hs, key=lambda h: (str(h["pieza"]), h["capa"])):
        clave = (h["pieza"], (h.get("detalle") or {}).get("estado"), h["tipo_de_linea"] if h["regla"] == "anchos"
                 else None)
        mejor = None
        for g in abiertos.get(clave, []):
            if h["capa"] - g["capa_fin"] <= max_dif_capas and math.dist(g["xy_ult"], h["xy_cama"]) <= dist:
                mejor = g
                break
        if mejor is None:
            mejor = {"pieza": h["pieza"], "capa_ini": h["capa"], "capa_fin": h["capa"], "hs": [], "xy_ult": h["xy_cama"]}
            abiertos.setdefault(clave, []).append(mejor)
            grupos.append(mejor)
        mejor["hs"].append(h)
        mejor["capa_fin"] = h["capa"]
        mejor["xy_ult"] = h["xy_cama"]
    return grupos


def _fmt(v) -> str:
    return "—" if v is None else (f"{v:.3f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def texto(res: dict, limite: int = 10) -> str:
    L = [f"gcode_fino {res['version']} — {res['entradas']['3mf']['ruta']}", res["mensaje"]]
    if res["codigo"] == 2 and "umbrales" not in res:
        return "\n".join(L) + "\n"
    for a in res.get("avisos", []):
        L.append(f"  warning: {a}")
    for p in res["entradas"].get("partes", []):
        L.append(f"  piece {p['nombre']}: CAD = {p['cad']}")
    if res.get("partes_sin_mirar"):
        L.append("  PARTIAL: pieces not checked: " + ", ".join(res["partes_sin_mirar"]))
    u = res.get("umbrales", {})
    for r in REGLAS:
        c = res["comprobaciones"][r]
        desc = ""
        if "descartados_por_ruido" in c and u:
            desc = f" — {c['descartados_por_ruido']} discarded as tessellation noise"
            if r == "huecos":
                desc += (f" (width < {_fmt(u['ancho_hueco_ruido']['valor'])} and centerline < "
                         f"{_fmt(u['largo_hueco_ruido']['valor'])} mm" +
                         (f"; the largest: {_fmt(c.get('descartados_ancho_max_mm'))} × "
                          f"{_fmt(c.get('descartados_largo_max_mm'))} mm)" if c["descartados_por_ruido"] else ")"))
            else:
                desc += f" (cross lines < {_fmt(u['ancho_hueco_ruido']['valor'])} mm)"
        L.append(f"\n[{r}] {c['veredicto']} — {c['n_hallazgos']} findings in {c['capas_miradas']} layers "
                 f"({c['segundos']} s)" + (f" — {c['motivo']}" if c.get("motivo") else "") + desc)
        gs = agrupar(c["hallazgos"])
        for g in gs[:limite]:
            hs = g["hs"]
            if r in ("huecos", "detalle"):
                h0 = max(hs, key=lambda h: (h["medido"] if h["medido"] is not None else math.inf))
            else:
                h0 = min(hs, key=lambda h: h["medido"])
            xs = [h["xy"][0] for h in hs if h["xy"]]
            ys = [h["xy"][1] for h in hs if h["xy"]]
            capas_txt = f"layer {g['capa_ini']}" if g["capa_ini"] == g["capa_fin"] else \
                f"layers {g['capa_ini']}–{g['capa_fin']}"
            sitio = f"x {min(xs):.1f}…{max(xs):.1f} y {min(ys):.1f}…{max(ys):.1f}" if xs else ""
            d = h0["detalle"]
            if r == "paredes":
                q = f"{h0['medido']} beads (threshold {h0['umbral']}), CAD thickness {_fmt(d['grosor_cad_mm'])} mm"
            elif r == "huecos":
                q = (f"fine gap in the CAD, {STATES.get(d['estado'], d['estado'])}: width {_fmt(d['ancho_hueco_mm'])} mm, fused up to "
                     f"{_fmt(h0['medido'])} of {_fmt(d['largo_linea_media_mm'])} mm")
            elif r == "detalle":
                q = (f"CAD not extruded: up to {_fmt(h0['medido'])} mm from the plastic, patch of "
                     f"{_fmt(d['ancho_trozo_mm'])} mm, {_fmt(d['area_mm2'])} mm²")
            else:
                q = f"{h0['tipo_de_linea']}: width {_fmt(h0['medido'])} mm (threshold {_fmt(h0['umbral'])})"
            L.append(f"  - {g['pieza']}: {capas_txt}, {sitio} — {q} [{len(hs)} records]")
        if len(gs) > limite:
            L.append(f"  … {len(gs) - limite} more groups in the JSON")
    if u:
        L.append("\nThresholds: " + "; ".join(f"{k} {_fmt(v['valor'])} {v['unidad']}" for k, v in u.items()))
    return "\n".join(L) + "\n"
