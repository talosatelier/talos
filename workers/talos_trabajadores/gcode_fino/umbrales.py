"""Umbrales de las comprobaciones: de la cabecera del G-code y de las reglas de proceso (`proceso.opciones_de`),
cada uno con su valor, unidad y origen."""

from __future__ import annotations

from .lectura import NoEvaluable, _mm, desplazamiento_extrusor


# Topes de la herramienta: la cabecera (o sea, el proyecto o un `cambio`) puede hacer las comprobaciones más exigentes
# que con los perfiles de serie, nunca menos. Serie medida el 29-11-2026 con Bambu Studio 02.08.02.61, X1C 0.4,
# «0.20mm Standard @BBL X1C»: resolution 0.012 (ruido 0.024 mm), elefant_foot_compensation 0.15, compensaciones xy 0,
# min_bead_width 85 %. Con el tope, un hueco de 0,20 con resolution 0.5 sigue saliendo (antes se tiraba como ruido), un
# cubo con elefant_foot_compensation 3 o xy_contour_compensation −2 ya no pasa (antes pasaba con la primera capa o la
# pieza entera más pequeñas).
TOPE_RESOLUCION = 0.025        # mm: ancho_hueco_ruido ≤ 0,05, largo_hueco_ruido ≤ 0,25, simplifica_contorno ≤ 0,0125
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
        dice = " / ".join(dict.fromkeys(x.strip().replace(".", ",") for x in boq.split(",")))
        raise NoEvaluable(f"el G-code dice boquilla {dice} y la impresora del proyecto es de {var.replace('.', ',')} "
                          "(printer_variant): no se imprime así en ella")


def _umbral(valor, unidad, origen):
    return {"valor": valor, "unidad": unidad, "origen": origen}


def _topado(u: dict, pedido, nota: str) -> dict:
    """El umbral `u` con el valor que salía de la cabecera (`pedido`) si se le ha puesto el tope de la herramienta."""
    if pedido is not None and pedido != u["valor"]:
        u["pedido"] = pedido
        u["origen"] += f" — tope de la herramienta: la cabecera daba {pedido:g} y se usa {u['valor']:g} ({nota})"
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
        origen_cp = "cabecera elefant_foot_compensation_layers" if cab.get("elefant_foot_compensation_layers") \
            else "no está en la cabecera: Bambu Studio la aplica a la primera capa (supuesto)"
    except ValueError:
        capas_pata, origen_cp = 1, "valor ilegible en la cabecera: 1 (supuesto)"
    xyc = _mm(cab, "xy_contour_compensation", boq) or 0.0
    xyh = _mm(cab, "xy_hole_compensation", boq) or 0.0
    u = {}
    no_ev = {}
    nl = op.get("umbral_lineas") or 3
    u["umbral_lineas"] = _umbral(nl, "cordones", "--umbral-lineas" if op.get("umbral_lineas") else
                                 "regla del dueño: «todo detalle < 3 anchos de línea»")
    u["ancho_linea"] = _umbral(ancho, "mm", "cabecera line_width" + (" (% de nozzle_diameter)"
                                                                      if "%" in cab.get("line_width", "") else ""))
    if op.get("zona_pared"):
        u["zona_pared"] = _umbral(op["zona_pared"], "mm", "--zona-pared")
    elif ancho:
        u["zona_pared"] = _umbral(round(2 * nl * ancho, 4), "mm",
                                  "2 × umbral_lineas × ancho_linea (decisión de gcode_fino: zonas de la sección más "
                                  "finas que esto se miran como pared)")
    else:
        no_ev["paredes"] = "la cabecera no trae line_width"
    if cordon:
        u["ancho_cordon_min"] = _topado(_umbral(cordon, "mm", "cabecera min_bead_width (cordón completo; más fino es "
                                                              "relleno de hueco y no cuenta como línea)"),
                                        cordon_cab, f"mínimo {CORDON_MIN_SERIE:g} × nozzle_diameter")
    else:
        no_ev["paredes"] = "la cabecera no trae min_bead_width"
    rc_ = bool(op.get("relleno_cuenta"))
    u["relleno_cuenta"] = _umbral(rc_, "sí/no", "--relleno-cuenta: un relleno de hueco (Gap infill) de ancho ≥ "
                                  "min_bead_width cuenta como cordón" if rc_ else
                                  "decisión PENDIENTE DEL DUEÑO (por defecto lo conservador): un relleno de hueco "
                                  "(Gap infill) no cuenta como cordón, mida lo que mida; --relleno-cuenta para lo "
                                  "contrario")
    u["largo_pared_min"] = _umbral(op.get("largo_pared_min") or 1.0, "mm",
                                   "--largo-pared-min" if op.get("largo_pared_min") else
                                   "decisión de gcode_fino: tramo de pared mínimo para avisar")
    u["hueco_min"] = _umbral(op.get("hueco_min") or 0.4, "mm", "--hueco-min" if op.get("hueco_min") else
                             "regla del dueño: «todo hueco < 0,4 mm»")
    u["tolerancia_detalle"] = _umbral(op.get("tolerancia_detalle") or 0.1, "mm",
                                      "--tolerancia-detalle" if op.get("tolerancia_detalle") else
                                      "decisión de gcode_fino: CAD a más de esto del plástico = sin extruir")
    u["detalle_min"] = _umbral(op.get("detalle_min") or 0.1, "mm", "--detalle-min" if op.get("detalle_min") else
                               "decisión de gcode_fino: trozo sin extruir más ancho que esto (apertura)")
    banda = exterior or ancho
    if banda:
        u["banda_contorno"] = _umbral(banda, "mm", "cabecera outer_wall_line_width" if exterior else
                                      "cabecera line_width")
    else:
        no_ev["detalle"] = "la cabecera no trae outer_wall_line_width ni line_width"
    u["pata_elefante"] = _topado(_umbral(pata, "mm", "cabecera elefant_foot_compensation"), pata_cab,
                                 f"máximo {TOPE_PATA_ELEFANTE:g} mm")
    u["capas_pata_elefante"] = _umbral(capas_pata, "capas", origen_cp)

    def tope_xy(v):
        return min(max(0.0, v), TOPE_COMPENSACION_XY)
    u["compensacion_xy"] = _topado(
        _umbral(round(tope_xy(-xyc) + tope_xy(xyh), 4), "mm",
                "cabecera xy_contour_compensation (si < 0) + xy_hole_compensation (si > 0)"),
        round(max(0.0, -xyc) + max(0.0, xyh), 4), f"máximo {TOPE_COMPENSACION_XY:g} mm cada una")
    td, dm = u["tolerancia_detalle"]["valor"], u["detalle_min"]["valor"]
    u["tolerancia_efectiva_detalle"] = _umbral(
        round(max(td, dm), 4), "mm", "max(tolerancia_detalle, detalle_min): un trozo del CAD sale en detalle/detalle_z "
        "si está a más de tolerancia_detalle del plástico Y es más ancho que detalle_min (medido: capa corrida 0,15 "
        "sale; antes hacía falta 0,2); en detalle, el contorno del CAD se encoge antes (inglete) pata_elefante en sus "
        "capas y compensacion_xy; en detalle_z se suman a la tolerancia")
    u["tolerancia_sobra"] = _umbral(
        round(td + tope_xy(xyc) + tope_xy(-xyh), 4), "mm",
        "tolerancia_detalle + cabecera xy_contour_compensation (si > 0) + |xy_hole_compensation| (si < 0): plástico "
        "de pieza a más de esto del CAD y más ancho que detalle_min = sobra (decisión de gcode_fino, ronda 2: la "
        "compensación pedida en el proyecto no es hallazgo)")
    _topado(u["tolerancia_sobra"], round(td + max(0.0, xyc) + max(0.0, -xyh), 4),
            f"máximo {TOPE_COMPENSACION_XY:g} mm cada compensación")
    if op.get("ancho_min"):
        u["ancho_min"] = _umbral(op["ancho_min"], "mm", "--ancho-min")
    elif boq:
        u["ancho_min"] = _umbral(round(boq / 2, 4), "mm", "nozzle_diameter / 2 de la cabecera (decisión de "
                                                          "gcode_fino: más fino que media boquilla)")
    else:
        no_ev["anchos"] = "la cabecera no trae nozzle_diameter y no se dio --ancho-min"
    u["boquilla"] = _umbral(boq, "mm", "cabecera nozzle_diameter (primer valor)")
    res_cab = _mm(cab, "resolution", boq)
    res_ = min(res_cab, TOPE_RESOLUCION) if res_cab else res_cab
    u["ancho_hueco_ruido"] = _umbral(round(2 * res_, 4) if res_ else 0.01, "mm",
                                     "2 × cabecera resolution (el laminador simplifica los contornos a esa distancia): "
                                     "un hueco que en ningún punto llega a este ancho y además es corto "
                                     "(largo_hueco_ruido), o una transversal de pared más fina, es ruido de la "
                                     "teselación y se cuenta aparte, no es hallazgo" if res_ else
                                     "0,01 mm (la cabecera no trae resolution)")
    u["simplifica_contorno"] = _umbral(round(res_ / 2, 4) if res_ else 0.005, "mm",
                                       "resolution / 2 de la cabecera (el laminador simplifica a resolution): el "
                                       "contorno se simplifica a esto antes del eje medio de paredes" if res_ else
                                       "0,005 mm (la cabecera no trae resolution)")
    u["largo_hueco_ruido"] = _umbral(round(10 * res_, 4) if res_ else 0.1, "mm",
                                     "10 × cabecera resolution (decisión de gcode_fino, ronda 2): un hueco más fino "
                                     "que ancho_hueco_ruido solo es ruido si su línea media es más corta que esto; "
                                     "uno largo (holgura de 0,02 a lo largo de una cara) es hallazgo" if res_ else
                                     "0,1 mm (la cabecera no trae resolution)")
    if res_cab and res_cab > res_:
        nota = f"resolution {res_cab:g} > tope {TOPE_RESOLUCION:g} mm"
        for k, f in (("ancho_hueco_ruido", 2), ("simplifica_contorno", 0.5), ("largo_hueco_ruido", 10)):
            _topado(u[k], round(f * res_cab, 4), nota)
    u["cierre_laminador"] = _umbral(_mm(cab, "slice_closing_radius", boq), "mm",
                                    "cabecera slice_closing_radius (el laminador cierra al cortar los huecos < 2×; "
                                    "solo informa)")
    de = desplazamiento_extrusor(cab)
    u["desplazamiento_extrusor"] = _umbral(
        [de[0], de[1]] if de else [0.0, 0.0], "mm",
        "cabecera extruder_offset (Bambu Studio escribe el G-code en cama − extruder_offset: se suma a cada cordón "
        "para llevarlo al marco del 3MF y del CAD; xy_cama de los hallazgos ya va en la cama)" if de else
        "no está en la cabecera: 0 (supuesto; si el laminador desplazó el G-code, todo sale corrido)")
    return u, no_ev


CLAVES_LEIDAS = ("printer_model", "print_settings_id", "filament_settings_id", "nozzle_diameter", "layer_height",
                 "initial_layer_print_height", "line_width", "outer_wall_line_width", "inner_wall_line_width",
                 "initial_layer_line_width", "min_bead_width", "min_feature_size", "wall_generator", "wall_loops",
                 "elefant_foot_compensation", "elefant_foot_compensation_layers", "xy_contour_compensation",
                 "xy_hole_compensation", "sparse_infill_density", "detect_thin_wall", "filter_out_gap_fill",
                 "slice_closing_radius", "enable_arc_fitting", "use_relative_e_distances", "ironing_type",
                 "enable_support", "resolution", "extruder_offset")
