"""Salida de texto del recibo: hallazgos contiguos agrupados por capas."""

from __future__ import annotations

import math

from .metodo import REGLAS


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
        L.append(f"  aviso: {a}")
    for p in res["entradas"].get("partes", []):
        L.append(f"  parte {p['nombre']}: CAD = {p['cad']}")
    if res.get("partes_sin_mirar"):
        L.append("  PARCIAL: partes sin mirar: " + ", ".join(res["partes_sin_mirar"]))
    u = res.get("umbrales", {})
    for r in REGLAS:
        c = res["comprobaciones"][r]
        desc = ""
        if "descartados_por_ruido" in c and u:
            desc = f" — {c['descartados_por_ruido']} descartados por ruido de teselación"
            if r == "huecos":
                desc += (f" (ancho < {_fmt(u['ancho_hueco_ruido']['valor'])} y línea media < "
                         f"{_fmt(u['largo_hueco_ruido']['valor'])} mm" +
                         (f"; el mayor: {_fmt(c.get('descartados_ancho_max_mm'))} × "
                          f"{_fmt(c.get('descartados_largo_max_mm'))} mm)" if c["descartados_por_ruido"] else ")"))
            else:
                desc += f" (transversales < {_fmt(u['ancho_hueco_ruido']['valor'])} mm)"
        L.append(f"\n[{r}] {c['veredicto']} — {c['n_hallazgos']} hallazgos en {c['capas_miradas']} capas "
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
            capas_txt = f"capa {g['capa_ini']}" if g["capa_ini"] == g["capa_fin"] else \
                f"capas {g['capa_ini']}–{g['capa_fin']}"
            sitio = f"x {min(xs):.1f}…{max(xs):.1f} y {min(ys):.1f}…{max(ys):.1f}" if xs else ""
            d = h0["detalle"]
            if r == "paredes":
                q = f"{h0['medido']} cordones (umbral {h0['umbral']}), grosor CAD {_fmt(d['grosor_cad_mm'])} mm"
            elif r == "huecos":
                q = (f"hueco fino del CAD, {d['estado']}: ancho {_fmt(d['ancho_hueco_mm'])} mm, soldado hasta "
                     f"{_fmt(h0['medido'])} de {_fmt(d['largo_linea_media_mm'])} mm")
            elif r == "detalle":
                q = (f"CAD sin extruir: hasta {_fmt(h0['medido'])} mm del plástico, trozo de "
                     f"{_fmt(d['ancho_trozo_mm'])} mm, {_fmt(d['area_mm2'])} mm²")
            else:
                q = f"{h0['tipo_de_linea']}: ancho {_fmt(h0['medido'])} mm (umbral {_fmt(h0['umbral'])})"
            L.append(f"  - {g['pieza']}: {capas_txt}, {sitio} — {q} [{len(hs)} recibos]")
        if len(gs) > limite:
            L.append(f"  … {len(gs) - limite} grupos más en el JSON")
    if u:
        L.append("\nUmbrales: " + "; ".join(f"{k} {_fmt(v['valor'])} {v['unidad']}" for k, v in u.items()))
    return "\n".join(L) + "\n"
