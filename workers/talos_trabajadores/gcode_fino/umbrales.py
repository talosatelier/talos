"""Umbrales de las comprobaciones: de la cabecera del G-code y de las reglas de proceso (`process.opciones_de`),
cada uno con su valor, unidad y origen."""

from __future__ import annotations

from .lectura import NoEvaluable, _mm, desplazamiento_extrusor


# Topes de la herramienta: la cabecera (o sea, el proyecto o un `cambio`) puede hacer las comprobaciones más exigentes
# que con los perfiles de serie, nunca menos. Serie medida el 29-11-2026 con Bambu Studio 02.08.02.61, X1C 0.4,
# «0.20mm Standard @BBL X1C»: resolution 0.012 (ruido 0.024 mm), elefant_foot_compensation 0.15, compensaciones xy 0,
# min_bead_width 85 %. Con el tope, un hueco de 0,20 con resolution 0.5 sigue saliendo (antes se tiraba como ruido), un
# cubo con elefant_foot_compensation 3 o xy_contour_compensation −2 ya no pasa (antes pasaba con la primera capa o la
# pieza entera más pequeñas).
TOPE_RESOLUCION = 0.025        # mm: noise_gap_width ≤ 0,05, noise_gap_length ≤ 0,25, simplify_outline ≤ 0,0125
TOPE_PATA_ELEFANTE = 0.2       # mm (serie 0,15)
TOPE_COMPENSACION_XY = 0.1     # mm, cada una de xy_contour_compensation y xy_hole_compensation (serie 0)
CORDON_MIN_SERIE = 0.85        # × nozzle_diameter (serie 85 %): un cordón más fino nunca cuenta como pared completa


def misma_boquilla(cab: dict):
    """NoEvaluable si la cabecera trae printer_variant (la boquilla de la impresora del proyecto: en los perfiles de
    serie de máquina de Bambu Studio 02.08.02.61, X1C y H2D, el texto «0.2» / «0.4» / «0.6» / «0.8», igual a su
    nozzle_diameter) y nozzle_diameter, y no dicen lo mismo: el G-code se laminó para otra boquilla que la de la
    impresora (no se imprime así en ella) y los umbrales que salen de la boquilla se moverían con él."""
    var, boq = (cab.get("printer_variant") or "").strip(), (cab.get("nozzle_diameter") or "").strip()
    if not var or boq in ("", "nil"):
        return
    try:
        v, bs = float(var), [float(x) for x in boq.split(",")]
    except ValueError:
        v, bs = None, []
    if v is None or not bs or any(abs(b - v) > 1e-9 for b in bs):
        dice = " / ".join(dict.fromkeys(x.strip() for x in boq.split(",")))
        raise NoEvaluable(f"the G-code says nozzle {dice} and the project's printer has {var} (printer_variant): it "
                          "cannot be printed like that on it")


def _umbral(valor, unidad, origen):
    return {"value": valor, "unit": unidad, "origin": origen}


def _topado(u: dict, pedido, nota: str) -> dict:
    """El umbral `u` con el valor que salía de la cabecera (`pedido`) si se le ha puesto el tope de la herramienta."""
    if pedido is not None and pedido != u["value"]:
        u["requested"] = pedido
        u["origin"] += f" — tool's limit: the header gave {pedido:g} and {u['value']:g} is used ({nota})"
    return u


def umbrales(cab: dict, op: dict) -> tuple:
    boq = _mm(cab, "nozzle_diameter", None)
    ancho = _mm(cab, "line_width", boq)
    exterior = _mm(cab, "outer_wall_line_width", boq)
    cordon_cab = _mm(cab, "min_bead_width", boq)
    cordon = max(cordon_cab, round(CORDON_MIN_SERIE * boq, 6)) if cordon_cab and boq else cordon_cab
    pata_cab = _mm(cab, "elefant_foot_compensation", boq) or 0.0
    pata = min(pata_cab, TOPE_PATA_ELEFANTE)
    capas_pata = cab.get("elefant_foot_compensation_layers")
    try:
        capas_pata = int(capas_pata) if capas_pata not in (None, "", "nil") else 1
        origen_cp = "header elefant_foot_compensation_layers" if cab.get("elefant_foot_compensation_layers") \
            else "not in the header: Bambu Studio applies it to the first layer (assumed)"
    except ValueError:
        capas_pata, origen_cp = 1, "unreadable value in the header: 1 (assumed)"
    xyc = _mm(cab, "xy_contour_compensation", boq) or 0.0
    xyh = _mm(cab, "xy_hole_compensation", boq) or 0.0
    u = {}
    no_ev = {}
    nl = op.get("min_lines") or 3
    u["min_lines"] = _umbral(nl, "beads", "--min-lines" if op.get("min_lines") else
                                 "house rule: “every detail < 3 line widths”")
    u["line_width"] = _umbral(ancho, "mm", "header line_width" + (" (% of nozzle_diameter)"
                                                                      if "%" in cab.get("line_width", "") else ""))
    if op.get("wall_zone"):
        u["wall_zone"] = _umbral(op["wall_zone"], "mm", "--wall-zone")
    elif ancho:
        u["wall_zone"] = _umbral(round(2 * nl * ancho, 4), "mm",
                                  "2 × min_lines × line_width (gcode_fino decision: areas of the cross section "
                                  "thinner than this are checked as a wall)")
    else:
        no_ev["walls"] = "the header has no line_width"
    if cordon:
        u["min_bead_width"] = _topado(_umbral(cordon, "mm", "header min_bead_width (full bead; anything thinner "
                                                              "is gap infill and does not count as a line)"),
                                        cordon_cab, f"minimum {CORDON_MIN_SERIE:g} × nozzle_diameter")
    else:
        no_ev["walls"] = "the header has no min_bead_width"
    rc_ = bool(op.get("infill_counts"))
    u["infill_counts"] = _umbral(rc_, "yes/no", "--infill-counts: a gap infill of width ≥ min_bead_width counts as "
                                                "a bead" if rc_ else
                                  "decision PENDING FROM THE OWNER (the conservative one by default): a gap infill "
                                  "does not count as a bead, whatever its size; --infill-counts for the opposite")
    u["min_wall_length"] = _umbral(op.get("min_wall_length") or 1.0, "mm",
                                   "--min-wall-length" if op.get("min_wall_length") else
                                   "gcode_fino decision: minimum stretch of wall to report")
    u["min_gap"] = _umbral(op.get("min_gap") or 0.4, "mm", "--min-gap" if op.get("min_gap") else
                             "house rule: “every gap < 0.4 mm”")
    u["detail_tolerance"] = _umbral(op.get("detail_tolerance") or 0.1, "mm",
                                      "--detail-tolerance" if op.get("detail_tolerance") else
                                      "gcode_fino decision: CAD further than this from the plastic = not extruded")
    u["min_detail"] = _umbral(op.get("min_detail") or 0.1, "mm", "--min-detail" if op.get("min_detail") else
                               "gcode_fino decision: patch not extruded that is wider than this (opening)")
    banda = exterior or ancho
    if banda:
        u["outline_band"] = _umbral(banda, "mm", "header outer_wall_line_width" if exterior else
                                      "header line_width")
    else:
        no_ev["detail"] = "the header has neither outer_wall_line_width nor line_width"
    u["elephant_foot"] = _topado(_umbral(pata, "mm", "header elefant_foot_compensation"), pata_cab,
                                 f"maximum {TOPE_PATA_ELEFANTE:g} mm")
    u["elephant_foot_layers"] = _umbral(capas_pata, "layers", origen_cp)

    def tope_xy(v):
        return min(max(0.0, v), TOPE_COMPENSACION_XY)
    u["xy_compensation"] = _topado(
        _umbral(round(tope_xy(-xyc) + tope_xy(xyh), 4), "mm",
                "header xy_contour_compensation (if < 0) + xy_hole_compensation (if > 0)"),
        round(max(0.0, -xyc) + max(0.0, xyh), 4), f"maximum {TOPE_COMPENSACION_XY:g} mm each")
    td, dm = u["detail_tolerance"]["value"], u["min_detail"]["value"]
    u["effective_detail_tolerance"] = _umbral(
        round(max(td, dm), 4), "mm", "max(detail_tolerance, min_detail): a patch of the CAD shows up in "
                                     "detail/detail_z if it is more than detail_tolerance from the plastic AND "
                                     "it is wider than min_detail (measured: a layer shifted 0.15 shows up; it "
                                     "used to take 0.2); in detail, the CAD contour is first shrunk (mitered) by "
                                     "elephant_foot in its layers and by xy_compensation; in detail_z they are "
                                     "added to the tolerance")
    u["excess_tolerance"] = _umbral(
        round(td + tope_xy(xyc) + tope_xy(-xyh), 4), "mm",
        "detail_tolerance + header xy_contour_compensation (if > 0) + |xy_hole_compensation| (if < 0): plastic of "
        "the part further than this from the CAD and wider than min_detail = excess (gcode_fino decision, round 2: "
        "the compensation requested in the project is not a finding)")
    _topado(u["excess_tolerance"], round(td + max(0.0, xyc) + max(0.0, -xyh), 4),
            f"maximum {TOPE_COMPENSACION_XY:g} mm each compensation")
    if op.get("min_width"):
        u["min_width"] = _umbral(op["min_width"], "mm", "--min-width")
    elif boq:
        u["min_width"] = _umbral(round(boq / 2, 4), "mm", "nozzle_diameter / 2 from the header (gcode_fino "
                                                          "decision: thinner than half a nozzle)")
    else:
        no_ev["widths"] = "the header has no nozzle_diameter and --min-width was not given"
    u["nozzle"] = _umbral(boq, "mm", "header nozzle_diameter (first value)")
    res_cab = _mm(cab, "resolution", boq)
    res_ = min(res_cab, TOPE_RESOLUCION) if res_cab else res_cab
    u["noise_gap_width"] = _umbral(round(2 * res_, 4) if res_ else 0.01, "mm",
                                     "2 × header resolution (the slicer simplifies contours to that distance): a "
                                     "gap that never reaches this width at any point and is also short "
                                     "(noise_gap_length), or a wall cross line thinner than this, is tessellation "
                                     "noise and is counted separately, it is not a finding" if res_ else
                                     "0.01 mm (the header has no resolution)")
    u["simplify_outline"] = _umbral(round(res_ / 2, 4) if res_ else 0.005, "mm",
                                       "resolution / 2 from the header (the slicer simplifies to resolution): the "
                                       "contour is simplified to this before the medial axis of walls" if res_ else
                                       "0.005 mm (the header has no resolution)")
    u["noise_gap_length"] = _umbral(round(10 * res_, 4) if res_ else 0.1, "mm",
                                     "10 × header resolution (gcode_fino decision, round 2): a gap thinner than "
                                     "noise_gap_width is only noise if its centerline is shorter than this; a "
                                     "long one (0.02 clearance along a face) is a finding" if res_ else
                                     "0.1 mm (the header has no resolution)")
    if res_cab and res_cab > res_:
        nota = f"resolution {res_cab:g} > limit {TOPE_RESOLUCION:g} mm"
        for k, f in (("noise_gap_width", 2), ("simplify_outline", 0.5), ("noise_gap_length", 10)):
            _topado(u[k], round(f * res_cab, 4), nota)
    u["slicer_closing_radius"] = _umbral(_mm(cab, "slice_closing_radius", boq), "mm",
                                    "header slice_closing_radius (when it cuts, the slicer closes gaps < 2× this; "
                                    "for information only)")
    de = desplazamiento_extrusor(cab)
    u["extruder_offset"] = _umbral(
        [de[0], de[1]] if de else [0.0, 0.0], "mm",
        "header extruder_offset (Bambu Studio writes the G-code in bed − extruder_offset: it is added to each bead "
        "to bring it to the frame of the 3MF and the CAD; bed_xy_point in the findings is already on the bed)" if de else
        "not in the header: 0 (assumed; if the slicer shifted the G-code, everything comes out offset)")
    return u, no_ev


CLAVES_LEIDAS = ("printer_model", "print_settings_id", "filament_settings_id", "nozzle_diameter", "layer_height",
                 "initial_layer_print_height", "line_width", "outer_wall_line_width", "inner_wall_line_width",
                 "initial_layer_line_width", "min_bead_width", "min_feature_size", "wall_generator", "wall_loops",
                 "elefant_foot_compensation", "elefant_foot_compensation_layers", "xy_contour_compensation",
                 "xy_hole_compensation", "sparse_infill_density", "detect_thin_wall", "filter_out_gap_fill",
                 "slice_closing_radius", "enable_arc_fitting", "use_relative_e_distances", "ironing_type",
                 "enable_support", "resolution", "extruder_offset")
