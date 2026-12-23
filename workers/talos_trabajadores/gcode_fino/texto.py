"""Salida de texto del recibo: hallazgos contiguos agrupados por capas."""

from __future__ import annotations

import math

from .metodo import REGLAS


def agrupar(hs: list, dist: float = 2.0, max_dif_capas: int = 1) -> list:
    grupos: list = []
    abiertos: dict = {}
    for h in sorted(hs, key=lambda h: (str(h["part"]), h["layer"])):
        clave = (h["part"], (h.get("detail") or {}).get("status"), h["line_type"] if h["rule"] == "widths"
                 else None)
        mejor = None
        for g in abiertos.get(clave, []):
            if h["layer"] - g["last_layer"] <= max_dif_capas and math.dist(g["xy_ult"], h["bed_xy_point"]) <= dist:
                mejor = g
                break
        if mejor is None:
            mejor = {"part": h["part"], "first_layer": h["layer"], "last_layer": h["layer"], "hs": [], "xy_ult": h["bed_xy_point"]}
            abiertos.setdefault(clave, []).append(mejor)
            grupos.append(mejor)
        mejor["hs"].append(h)
        mejor["last_layer"] = h["layer"]
        mejor["xy_ult"] = h["bed_xy_point"]
    return grupos


def _fmt(v) -> str:
    return "—" if v is None else (f"{v:.3f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def texto(res: dict, limite: int = 10) -> str:
    L = [f"gcode_fino {res['version']} — {res['inputs']['3mf']['path']}", res["message"]]
    if res["code"] == 2 and "thresholds" not in res:
        return "\n".join(L) + "\n"
    for a in res.get("warnings", []):
        L.append(f"  warning: {a}")
    for p in res["inputs"].get("parts", []):
        L.append(f"  piece {p['name']}: CAD = {p['cad']}")
    if res.get("parts_not_inspected"):
        L.append("  PARTIAL: pieces not checked: " + ", ".join(res["parts_not_inspected"]))
    u = res.get("thresholds", {})
    for r in REGLAS:
        c = res["checks"][r]
        desc = ""
        if "discarded_as_noise" in c and u:
            desc = f" — {c['discarded_as_noise']} discarded as tessellation noise"
            if r == "gaps":
                desc += (f" (width < {_fmt(u['noise_gap_width']['value'])} and centerline < "
                         f"{_fmt(u['noise_gap_length']['value'])} mm" +
                         (f"; the largest: {_fmt(c.get('discarded_max_width_mm'))} × "
                          f"{_fmt(c.get('discarded_max_length_mm'))} mm)" if c["discarded_as_noise"] else ")"))
            else:
                desc += f" (cross lines < {_fmt(u['noise_gap_width']['value'])} mm)"
        L.append(f"\n[{r}] {c['verdict']} — {c['n_findings']} findings in {c['layers_inspected']} layers "
                 f"({c['seconds']} s)" + (f" — {c['reason']}" if c.get("reason") else "") + desc)
        gs = agrupar(c["findings"])
        for g in gs[:limite]:
            hs = g["hs"]
            if r in ("gaps", "detail"):
                h0 = max(hs, key=lambda h: (h["measured"] if h["measured"] is not None else math.inf))
            else:
                h0 = min(hs, key=lambda h: h["measured"])
            xs = [h["xy"][0] for h in hs if h["xy"]]
            ys = [h["xy"][1] for h in hs if h["xy"]]
            capas_txt = f"layer {g['first_layer']}" if g["first_layer"] == g["last_layer"] else \
                f"layers {g['first_layer']}–{g['last_layer']}"
            sitio = f"x {min(xs):.1f}…{max(xs):.1f} y {min(ys):.1f}…{max(ys):.1f}" if xs else ""
            d = h0["detail"]
            if r == "walls":
                q = f"{h0['measured']} beads (threshold {h0['threshold']}), CAD thickness {_fmt(d['cad_thickness_mm'])} mm"
            elif r == "gaps":
                q = (f"fine gap in the CAD, {d['status'].replace('_', ' ')}: width {_fmt(d['gap_width_mm'])} mm, fused up to "
                     f"{_fmt(h0['measured'])} of {_fmt(d['centerline_length_mm'])} mm")
            elif r == "detail":
                q = (f"CAD not extruded: up to {_fmt(h0['measured'])} mm from the plastic, patch of "
                     f"{_fmt(d['piece_width_mm'])} mm, {_fmt(d['area_mm2'])} mm²")
            else:
                q = f"{h0['line_type']}: width {_fmt(h0['measured'])} mm (threshold {_fmt(h0['threshold'])})"
            L.append(f"  - {g['part']}: {capas_txt}, {sitio} — {q} [{len(hs)} records]")
        if len(gs) > limite:
            L.append(f"  … {len(gs) - limite} more groups in the JSON")
    if u:
        L.append("\nThresholds: " + "; ".join(f"{k} {_fmt(v['value'])} {v['unit']}" for k, v in u.items()))
    return "\n".join(L) + "\n"
