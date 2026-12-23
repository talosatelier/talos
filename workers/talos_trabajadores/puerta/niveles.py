"""Niveles de la puerta: qué hallazgo (o grupo de hallazgos de un mismo rasgo) es «falla» y cuál «a_mirar», con la
regla que lo decide; la cobertura de los cordones alrededor de cada hallazgo; y las vistas con un campo por magnitud
y el texto de la medida. Las reglas y sus valores salen de gcode_fino.proceso (process.json)."""

from __future__ import annotations

import statistics

from ..gcode_fino import proceso as PR
from .comun import ORDEN, _fmt, _redondea

CRITERIO_LINEA = f"Levels: Claude's proposal, not confirmed by the owner (detail: {ORDEN} explain rules)"
CAMPOS_VISTA = ("failure_threshold", "warning_threshold", "width_mm", "min_gap_mm", "min_printable_gap_mm", "fused_mm",
                "length_mm", "min_coverage", "median_coverage", "max_missing_thickness_mm", "coverage_reason",
                "min_feature_coverage", "min_width_mm", "zone")
CAMPOS_PEORES = CAMPOS_VISTA[:7] + ("min_coverage", "zone")       # el motivo sin cobertura, una vez por resumen
CON_COBERTURA = ("walls", "detail")
SIN_COBERTURA = f"receipt earlier than 2.4.0, without coverage: check again with {ORDEN} inspect"
SIN_ANCHO_MIN = "receipt earlier than 2.5.0: the minimum width of the gaps is missing; check again"
REGLAS_PUERTA = ("min_sliver_coverage", "coverage_window", "zone_distance", "zone_island_distance")
ASTILLA_ACTIVA = False            # regla covered_sliver DESACTIVADA (puerta 2.5.0, ronda 6): medida la cobertura del
#                                   propio rasgo, en una pieza real grande el labio de una ranura cubierto daba 0 como
#                                   las aletas que no se imprimen: no hay umbral que los separe
CRITERIO_ORIGEN = "Claude's proposal 27-11-2026, not confirmed by the owner"
CRITERIO_TEXTO = (
    "fails: gap of the CAD fused (or partly fused) or with a stretch narrower than min_printable_gap (minimum "
    "width along the centerline; open or fused); detail or detail_z not extruded with area > "
    "bead_resolution_corner, except for a feature in a single layer narrower than bead_resolution_detail and "
    "with area < bead_resolution_detail_area; excess plastic; wall or feature with fewer than "
    "wall_min_perimeters_level perimeters, except for a feature thinner than bead_resolution_feature_thickness and in "
    "no more than bead_resolution_feature_layers layers, or a sliver (feature with CAD thickness < "
    "detail_tolerance in all its findings, coverage ≥ min_sliver_coverage and what is missing thinner than "
    "detail_tolerance: covered_sliver, disabled in 2.5.0). The layers are counted on the feature (same area in "
    "plan), with up to max_feature_layer_jump layers without a finding in between. to_review: the rest (wall of 2 "
    "perimeters with or without gap infill, which still does not count as a line; open gap no narrower than "
    "min_printable_gap; thin line; sharp corner that the radius of the bead does not fill; patch in one layer "
    "below the resolution). Lowering to to_review does not delete anything: everything stays in the receipt.")
UMBRALES_PAREDES = {"failure_threshold": "wall_min_perimeters_level", "warning_threshold": "wall_min_lines"}


def _cab(res: dict) -> dict:
    return {k: v for k, v in (res.get("settings_read") or {}).items() if isinstance(v, str)}


def _completas(res: dict, cab: dict) -> list:
    """Reglas del recibo; las que le falten, con su valor generado del 3MF."""
    reglas = (res.get("process") or {}).get("rules") or []
    hay = {r["rule"] for r in reglas}
    return list(reglas) + [r for r in PR.generar(cab) if r["rule"] not in hay]


def _umbrales(res: dict, reglas: list, cab: dict) -> dict:
    """Umbrales de niveles en mm (PR.umbrales_mm) + min_gap_stretch: el noise_gap_length del recibo (None si no lo
    trae)."""
    U = PR.umbrales_mm(reglas, cab)
    U["min_gap_stretch"] = ((res.get("thresholds") or {}).get("noise_gap_length") or {}).get("value")
    return U


def _de_la_puerta(n: str) -> bool:
    return n.endswith("_level") or n.startswith(("bead_resolution_", "max_feature_")) or n in REGLAS_PUERTA


# ==================================================================================================================
# Niveles
# ==================================================================================================================
def _bajo_resolucion(h: dict, U: dict) -> bool:
    """Trozo sin extruir más pequeño que un cordón: más estrecho que bead_resolution_detail Y de menos área que
    bead_resolution_detail_area (ancho de línea × alto de capa)."""
    d = h.get("detail") or {}
    lim, area = U["bead_resolution_detail"], U["bead_resolution_detail_area"]
    return (lim is not None and area is not None and d.get("piece_width_mm") is not None
            and d["piece_width_mm"] < lim and d.get("area_mm2", float("inf")) < area)


def _esquina(h: dict, U: dict) -> bool:
    """Trozo sin extruir no mayor que lo que el radio del cordón deja sin llenar en una esquina viva
    (bead_resolution_corner × (1 − π/4) × (ancho/2)²): inherente al proceso, to_review en cualquier nº de capas."""
    lim, a = U.get("bead_resolution_corner"), (h.get("detail") or {}).get("area_mm2")
    return lim is not None and a is not None and a <= lim


def _n_capas(g: dict) -> int:
    """Capas en las que sale el rasgo (distintas; con huecos de capas entre medias, no last_layer − first_layer + 1)."""
    return len({h["layer"] for h in g["hs"]})


def _tramo_capas(n: int) -> str:
    return "1" if n <= 1 else "2–5" if n <= 5 else "more than 5"


def _particion(regla: str, h: dict, U: dict, R: dict) -> tuple:
    d = h.get("detail") or {}
    if regla == "walls":
        return d.get("shape"), d.get("complete_perimeters", 0) >= R["wall_min_perimeters_level"]
    if regla in ("detail", "detail_z"):
        return (_esquina(h, U),)
    if regla == "gaps" and _no_imprimible(h, U):
        return ("unprintable",)      # los demás huecos quedan con la clave () de antes: mismos ids que en 2.2.0
    return ()


def _no_imprimible(h: dict, U: dict) -> bool:
    """Hueco no imprimible (estricto, sin redondear): su ancho mínimo a lo largo de la línea media
    (min_gap_width_mm) < min_printable_gap en un tramo (length_below_printable_mm) de al menos min_gap_stretch
    (= noise_gap_length del análisis: el largo con el que ya separa ruido de hueco), o la mediana (gap_width_mm) ya
    < min_printable_gap. Hallazgo sin ancho mínimo: solo la mediana (y evaluar() da rc 2)."""
    d = h.get("detail") or {}
    lim, a, amin = U.get("min_printable_gap"), d.get("gap_width_mm"), d.get("min_gap_width_mm")
    largo, tramo = d.get("length_below_printable_mm"), U.get("min_gap_stretch")
    if lim is not None and a is not None and a < lim:
        return True
    return (lim is not None and amin is not None and amin < lim and largo is not None and tramo is not None
            and largo >= tramo)


def _peor(regla: str, hs: list) -> dict:
    if regla in ("gaps", "detail", "detail_z", "excess"):
        return max(hs, key=lambda h: (h["measured"] if h["measured"] is not None else float("inf")))
    return min(hs, key=lambda h: h["measured"])


def _nivel_grupo(regla: str, g: dict, U: dict, R: dict) -> tuple:
    hs = g["hs"]
    d0 = hs[0]["detail"] or {}
    if regla == "walls":
        if d0.get("complete_perimeters", 0) >= R["wall_min_perimeters_level"]:
            return "to_review", "wall_min_perimeters_level"
        capas = _n_capas(g)
        gros = max(h["detail"]["cad_thickness_mm"] for h in hs)
        if (d0.get("shape") == "feature" and U["bead_resolution_feature_thickness"] is not None
                and gros < U["bead_resolution_feature_thickness"] and capas <= R["bead_resolution_feature_layers"]):
            return "to_review", "bead_resolution_feature"
        if d0.get("shape") == "feature" and _astilla_cubierta(hs, R):
            return "to_review", "covered_sliver"
        return "fails", "wall_min_perimeters_level"
    if regla == "gaps":
        por_estado = "open_gap_level" if d0.get("status") == "open" else "fused_gap_level"
        if all(_no_imprimible(h, U) for h in hs):
            # no imprimible: su nivel; si se ha relajado a to_review, un soldado sigue siendo fused_gap_level
            if R["unprintable_gap_level"] == "fails" or R[por_estado] != "fails":
                return R["unprintable_gap_level"], "unprintable_gap_level"
        return R[por_estado], por_estado
    if regla in ("detail", "detail_z"):
        if all(_esquina(h, U) for h in hs):
            return "to_review", "bead_resolution_corner"
        if _n_capas(g) == 1 and all(_bajo_resolucion(h, U) for h in hs):
            return "to_review", "bead_resolution_detail"
        return R[f"{regla}_level"], f"{regla}_level"
    return R[f"{regla}_level"], f"{regla}_level"


# ==================================================================================================================
# Cobertura
# ==================================================================================================================
def _cob(h: dict) -> tuple:
    """(cubierta, missing_mm2, missing_thickness_mm, motivo si no hay dato) de un hallazgo de paredes o detalle."""
    c = h.get("coverage")
    if not isinstance(c, dict):
        return None, None, None, SIN_COBERTURA
    if c.get("covered") is None:
        return None, None, None, f"could not be measured: {c.get('reason') or 'no reason given'}"
    return c["covered"], c.get("missing_mm2"), c.get("missing_thickness_mm"), None


def _vista_cob(h: dict) -> dict:
    cu, fa, fg, mo = _cob(h)
    return {"coverage": cu, "missing_mm2": fa, "missing_thickness_mm": fg, **({"coverage_reason": mo} if mo else {})}


def _cob_agregada(hs: list) -> dict:
    """Mínimo y mediana de la cobertura de unos hallazgos y el mayor grosor sin cubrir; los que no tienen dato no se
    rellenan: se cuentan en coverage_reason."""
    v = [_cob(h) for h in hs]
    cu = [x[0] for x in v if x[0] is not None]
    fg = [x[2] for x in v if x[2] is not None]
    cr = [x for x in (_cob_rasgo(h) for h in hs) if x is not None]
    out = {"min_coverage": min(cu) if cu else None,
           **({"min_feature_coverage": min(cr) if cr else None}
              if any((h.get("detail") or {}).get("shape") == "feature" for h in hs) else {}),
           "median_coverage": round(float(statistics.median(cu)), 4) if cu else None,
           "max_missing_thickness_mm": max(fg) if fg else None}
    if len(cu) < len(v):
        mot = sorted({x[3] for x in v if x[0] is None})
        out["coverage_reason"] = (mot[0] if not cu and len(mot) == 1 else
                                   (f"{len(v) - len(cu)} of {len(v)} findings without coverage: " + "; ".join(mot))[:200])
    return out


def _cob_rasgo(h: dict):
    """Cobertura del propio rasgo (feature_coverage.covered) o None si no hay dato."""
    c = h.get("feature_coverage")
    return c.get("covered") if isinstance(c, dict) else None


def _astilla_cubierta(hs: list, R: dict) -> bool:
    """Astilla bajo tolerancia y cubierta: en TODOS los hallazgos grosor del CAD < detail_tolerance, cobertura DEL
    RASGO (feature_coverage) ≥ min_sliver_coverage y lo que falta junto al punto más fino que detail_tolerance
    (missing_thickness_mm de la ventana). Un hallazgo sin cobertura del rasgo → no (nunca se relaja sin dato). La forma
    «rasgo» la exige quien llama (_nivel_grupo). Con ASTILLA_ACTIVA = False no baja nada."""
    tol, lim = R.get("detail_tolerance"), R.get("min_sliver_coverage")
    if tol is None or lim is None or not ASTILLA_ACTIVA:
        return False
    for h in hs:
        cr, fg = _cob_rasgo(h), _cob(h)[2]
        if (cr is None or cr < lim or fg is None or not fg < tol
                or not ((h.get("detail") or {}).get("cad_thickness_mm", float("inf")) < tol)):
            return False
    return True


# ==================================================================================================================
# Vistas y texto de la medida
# ==================================================================================================================
def _vista(regla: str, h: dict, U: dict, R: dict, cob: bool = True) -> dict:
    """Campos con nombre (una magnitud cada uno) de un hallazgo de paredes o huecos para las vistas de la puerta; el
    par threshold/measured del recibo crudo se queda en el recibo. Los umbrales de paredes van como número y su regla, una
    vez por salida, en «umbrales_paredes» (UMBRALES_PAREDES): así caben 25 filas en 8000 caracteres."""
    d = h.get("detail") or {}
    if regla == "walls":
        return {"failure_threshold": R["wall_min_perimeters_level"], "warning_threshold": h["threshold"],
                **(_vista_cob(h) if cob else {}),
                **({"feature_coverage": _cob_rasgo(h)} if cob and d.get("shape") == "feature" else {})}
    if regla == "detail":
        return _vista_cob(h) if cob else {}
    if regla == "gaps":
        return {"width_mm": d.get("gap_width_mm"), "min_width_mm": _redondea(d.get("min_gap_width_mm"), 0.001),
                "min_gap_mm": h["threshold"],
                "min_printable_gap_mm": U.get("min_printable_gap"), "fused_mm": h["measured"],
                "length_mm": d.get("centerline_length_mm")}
    return {}


def _texto_medida(regla: str, h: dict, U: dict, R: dict, g: dict, rn: str | None = None) -> str:
    d = h["detail"] or {}
    if regla == "walls":
        v = _vista(regla, h, U, R)
        n, nmin, lin = d.get("complete_perimeters", h["measured"]), v["failure_threshold"], v["warning_threshold"]
        per = f"{n} perimeter{'' if n == 1 else 's'}"
        if n >= nmin:
            q = (f"{per}: meets the minimum (fails with < {nmin}) but not the rule of {lin} lines (wall_min_lines "
                 f"{lin})")
        elif rn == "bead_resolution_feature":
            q = (f"{per}: below the minimum (fails with < {nmin}), but the feature is thinner than "
                 f"{_fmt(U['bead_resolution_feature_thickness'])} mm (bead_resolution_feature_thickness) in {_n_capas(g)} "
                 f"layer{'' if _n_capas(g) == 1 else 's'}: to_review")
        elif rn == "covered_sliver":
            q = (f"{per}: below the minimum (fails with < {nmin}), but it is a sliver thinner than "
                 f"detail_tolerance {_fmt(R['detail_tolerance'])} mm, covered ≥ "
                 f"{_fmt(R['min_sliver_coverage'])}, and what is missing is thinner than that tolerance in all its "
                 "layers (covered_sliver): to_review")
        else:
            q = f"{per}: below the minimum (fails with < {nmin})"
        return (f"{q}, CAD thickness {_fmt(d.get('cad_thickness_mm'))} mm, axis {_fmt(d.get('length_mm'))} mm, "
                f"{d.get('shape')}{_texto_cob(h)}")
    if regla == "gaps":
        v = _vista(regla, h, U, R)
        lim = (f" < min_printable_gap {_fmt(v['min_printable_gap_mm'])} mm (it does not print open)"
               if _no_imprimible(h, U) else f" (min_gap {_fmt(v['min_gap_mm'])})")
        mn = (f", minimum {_fmt(v['min_width_mm'])} mm over {_fmt(d.get('length_below_printable_mm'))} mm"
              if v.get("min_width_mm") is not None else "")
        return (f"{str(d.get('status')).replace('_', ' ')}: CAD width {_fmt(v['width_mm'])} mm{mn}{lim}; fused {_fmt(v['fused_mm'])} "
                f"of {_fmt(v['length_mm'])} mm")
    if regla in ("detail", "detail_z"):
        return (f"patch of {_fmt(d.get('piece_width_mm'))} mm and {_fmt(d.get('area_mm2'))} mm² (too small for a bead: < "
                f"{_fmt(U['bead_resolution_detail'])} mm and < {_fmt(U['bead_resolution_detail_area'])} mm²), "
                f"{_fmt(h['measured'])} mm from the plastic (tol. "
                f"{_fmt(h['threshold'])}){_texto_cob(h) if regla == 'detail' else ''}")
    if regla == "excess":
        return (f"plastic {_fmt(h['measured'])} mm outside the CAD (tol. {_fmt(h['threshold'])}), patch of "
                f"{_fmt(d.get('piece_width_mm'))} mm")
    return f"{h['line_type']} of {_fmt(h['measured'])} mm (min. {_fmt(h['threshold'])}), segments: {d.get('n_segments')}"


def _texto_cob(h: dict) -> str:
    cu, _, fg, _ = _cob(h)
    rasgo = (f"; feature covered {_fmt(_cob_rasgo(h))} (feature_coverage, the one that decides in covered_sliver)"
             if h.get("rule") == "walls" and (h.get("detail") or {}).get("shape") == "feature" else "")
    return "" if cu is None else f"{rasgo}; window covers {_fmt(cu)}, missing {_fmt(fg)} mm"
