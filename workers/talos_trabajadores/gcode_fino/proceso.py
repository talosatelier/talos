"""process.json de gcode_fino: las reglas con nombre (solo FDM, solo las que usa este programa) de donde salen los
umbrales del análisis y los de niveles de la puerta.

Cada regla: {proceso: "fdm", regla, parametro, valor, unidad, referencia, origen, estado (medido | fuente | propuesta
| unverified)}. Tres clases:
- del 3MF (estado «fuente»): se leen de la cabecera del G-code; mandan siempre (lo laminado es lo laminado): si un
  process.json editado dice otra cosa, aviso y se usa el valor del 3MF;
- del análisis (umbrales de las comprobaciones): se pueden editar; las opciones de la orden (--min-gap …) los
  sobrescriben y eso queda en «sobrescritas»;
- de niveles (puerta): qué es «falla» y qué «a_mirar»; los de resolución van en unidades del proceso (anchos de
  línea, altos de capa)."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .lectura import _mm
from .umbrales import CORDON_MIN_SERIE

FORMATO = "fine_gcode.process 1"
EN_ESPANOL = {"formato", "reglas"}      # old names
NIVELES = ("fails", "to_review")
PROPUESTA = "Claude's proposal 27-11-2026, not confirmed by the owner"
PROPUESTA_R4 = "Claude's proposal 28-11-2026, not confirmed by the owner"
PROPUESTA_R5B = PROPUESTA_R4
ALE ="house rule 24-11-2026: every detail < 3 line widths and every gap < 0.4 mm"
IMPRIMIBLE = ("house rule 24-11-2026 (gaps < 0.3 mm do not print like in the CAD); level proposed by Claude "
              "28-11-2026, not confirmed by the owner")


class ProcesoRoto(Exception):
    pass


# del 3MF: regla → (clave de la cabecera, parámetro)
DEL_3MF = {
    "line_width": ("line_width", "line width"),
    "outer_wall_width": ("outer_wall_line_width", "outer wall width"),
    "min_bead_width": ("min_bead_width", "minimum width of a full bead"),
    "nozzle": ("nozzle_diameter", "nozzle diameter"),
    "layer_height": ("layer_height", "layer height"),
    "resolution": ("resolution", "contour resolution"),
    "elephant_foot": ("elefant_foot_compensation", "elephant foot compensation"),
    "outline_compensation": ("xy_contour_compensation", "xy compensation of the contour"),
    "hole_compensation": ("xy_hole_compensation", "xy compensation of holes"),
    "slicer_closing_radius": ("slice_closing_radius", "slice closing radius"),
}
# del análisis: regla → (clave de umbrales/op de gcode_fino, opción de la orden)
DEL_ANALISIS = {
    "wall_min_lines": ("min_lines", "--min-lines"),
    "min_gap": ("min_gap", "--min-gap"),
    "min_detail": ("min_detail", "--min-detail"),
    "detail_tolerance": ("detail_tolerance", "--detail-tolerance"),
    "min_wall_length": ("min_wall_length", "--min-wall-length"),
    "wall_zone": ("wall_zone", "--wall-zone"),
    "min_line_width": ("min_width", "--min-width"),
    "infill_counts": ("infill_counts", "--infill-counts"),
}
CATEGORICAS = ("fused_gap_level", "open_gap_level", "unprintable_gap_level", "detail_level",
               "detail_z_level", "excess_level", "widths_level")
# hacia dónde es más exigente cada regla que se puede cambiar: «mayor» = un valor mayor es más exigente; «menor» =
# un valor menor lo es; «nivel» = falla es más exigente que to_review; «si» = True es MENOS exigente (relleno_cuenta)
EXIGENCIA = {"wall_min_lines": "largest", "min_gap": "largest", "min_detail": "smallest", "detail_tolerance": "smallest",
             "min_wall_length": "smallest", "wall_zone": "largest", "min_line_width": "largest", "infill_counts": "si",
             "wall_min_perimeters_level": "largest", "bead_resolution_detail": "smallest",
             "bead_resolution_detail_area": "smallest", "bead_resolution_corner": "smallest",
             "bead_resolution_feature_thickness": "smallest", "bead_resolution_feature_layers": "smallest",
             "max_feature_layer_jump": "largest", "min_printable_gap": "largest", "min_sliver_coverage": "largest",
             "coverage_window": "smallest", **{c: "level" for c in CATEGORICAS}}
FRACCIONES = ("min_sliver_coverage",)


def _r(regla, parametro, valor, unidad, referencia, origen, estado) -> dict:
    return {"process": "fdm", "rule": regla, "parameter": parametro, "value": valor, "unit": unidad,
            "reference": referencia, "origin": origen, "status": estado}


def generar(cab: dict) -> list:
    """Reglas por defecto a partir de la cabecera del G-code del 3MF (los mismos valores que gcode_fino 2.0.0)."""
    boq = _mm(cab, "nozzle_diameter", None)
    out = []
    for regla, (clave, param) in DEL_3MF.items():
        if clave == "layer_height":
            try:
                v = float(cab.get(clave))
            except (TypeError, ValueError):
                v = None
        else:
            v = _mm(cab, clave, boq)
        txt = cab.get(clave)
        out.append(_r(regla, param, v, "mm", None,
                      f"3MF: {clave}" + (f" = «{txt}»" if txt not in (None, "") else " (not in the header)"),
                      "source"))
    out += [
        _r("wall_min_lines", "beads per wall", 3, "beads", None,
           f"{ALE} (walls: full perimeters that cross each cross line)", "source"),
        _r("min_gap", "fine gap of the CAD", 0.4, "mm", None, ALE, "source"),
        _r("min_detail", "minimum width of the patch not extruded (opening)", 0.1, "mm", None,
           "gcode_fino decision (round 1)", "proposal"),
        _r("detail_tolerance", "CAD–plastic distance from which it is missing", 0.1, "mm", None,
           "gcode_fino decision (round 1)", "proposal"),
        _r("min_wall_length", "minimum stretch of wall to warn about", 1.0, "mm", None,
           "gcode_fino decision (round 1)", "proposal"),
        _r("wall_zone", "thickness below which the cross section is checked as a wall", 2, "× wall_min_lines × line "
           "width", "line_width", "gcode_fino decision (round 1): 2 × 3 × 0.42 = 2.52 mm", "proposal"),
        _r("min_line_width", "minimum line width", 0.5, "× nozzle diameter", "nozzle_diameter",
           "gcode_fino decision (round 1): half a nozzle", "proposal"),
        _r("infill_counts", "a gap infill counts as a bead", False, "yes/no", None,
           "pending from the owner (R2.7); by default the conservative one: it does not count", "proposal"),
        # niveles de la puerta
        _r("wall_min_perimeters_level", "full perimeters below which the wall is `fails`", 2,
           "perimeters", None, PROPUESTA + " (brief: fails = wall with fewer than 2 perimeters)", "proposal"),
        _r("bead_resolution_detail", "patch not extruded (detail, detail_z) narrower than this: to_review", 0.5,
           "line widths", "outer_wall_line_width",
           PROPUESTA + "; measured on 26–28-11-2026 on a large real part (almost all of its patches not extruded, "
           "notches and tips, are below it); still to be recalibrated with test parts", "proposal"),
        _r("bead_resolution_detail_area", "and with an area smaller than this (if not, it is a long strip: a "
           "shifted layer)", 1,
           "line widths × layer heights", "outer_wall_line_width × layer_height",
           PROPUESTA + "; measured on 26–28-11-2026 on a large real part (the narrow patches are below it); the "
           "layer shifted 0.15 of test G leaves strips of 0.088 × 1.01 mm²; still to be recalibrated with test parts", "proposal"),
        _r("bead_resolution_feature_thickness", "feature with fewer perimeters than asked for and thinner than this: "
           "two full beads do not fit", 2, "minimum bead widths", "min_bead_width",
           PROPUESTA + "; measured on 26–28-11-2026 on a large real part; still to be recalibrated with test parts", "proposal"),
        _r("bead_resolution_feature_layers", "and that does not show up in more layers in a row than this: to_review", 1,
           "layer heights", "layer_height",
           PROPUESTA + "; measured on 26–28-11-2026 on a large real part: the tip features are alone in their layer; "
              "still to be recalibrated with test parts",
           "proposal"),
        _r("bead_resolution_corner", "patch not extruded (detail, detail_z) with an area ≤ this: what the "
           "radius of the bead leaves unfilled in a sharp corner (to_review in any number of layers)", 1.5,
           "× (1 − π/4) × (line width / 2)²", "outer_wall_line_width",
           PROPUESTA_R4 + " (R3-6): loss of a right-angle corner with the radius of the bead, k = 1.5; above it and "
           "in 2 or more layers it is a feature of the CAD that does not print (house rule 24-11: bevels, tips and "
           "gaps < 0.3 mm do not print like in the CAD) → detail_level", "proposal"),
        _r("max_feature_layer_jump", "layers without a finding that there can be between two of one same feature "
           "(same zone in plan) to count it as one", 2, "layers", None,
           PROPUESTA_R4 + " (R3-14): a feature that shows up in alternate layers is still the same feature", "proposal"),
        _r("coverage_window", "half side of the square window (side 2 × this) around each finding of walls and "
           "detail in which it is measured what fraction of the CAD the beads cover", 1.0, "mm", None,
           PROPUESTA_R5B + " (round 5b): measured on 26–28-11-2026 on a large real part; still to be recalibrated "
              "with test parts", "proposal"),
        _r("min_sliver_coverage", "group of walls “feature” with CAD thickness < detail_tolerance in all its "
           "findings, minimum coverage of the feature itself (feature_coverage, 2.5.0) ≥ this and what is missing "
           "(missing_thickness_mm) < detail_tolerance: sliver that the bead already covers → to_review "
           "(covered_sliver). DISABLED in 2.5.0 (puerta.ASTILLA_ACTIVA = False): on a large real part the coverage "
           "of the feature came out as 0 both in the covered slivers and in the fins not printed; it lowers nothing", 0.98,
           "fraction", None,
           PROPUESTA_R5B + " (round 5b; the brief proposed 0.95): measured on 26–28-11-2026 on a large real part, "
           "with the contour band; still to be recalibrated with test parts", "proposal"),
        _r("zone_distance", "distance in plan between findings of two groups (of any check) with layers ≤ 1 + "
           "max_feature_layer_jump apart to join them in one zone", 2.0, "mm", None,
           PROPUESTA_R5B + " (round 5b): the same zone in plan that the grouping already uses (gcode_fino.agrupar, 2 "
              "mm)",
           "proposal"),
        _r("zone_island_distance", "inside a zone, findings (of all the layers, seen in plan) less than this apart "
           "form an island; the islands say whether the feature is repeated (number, rows, pitch)", 1, "line widths",
           "line_width", PROPUESTA_R5B + " (round 5b): two features less than one bead apart do not print separately",
           "proposal"),
        _r("fused_gap_level", "fine gap of the CAD fused or partly fused", "fails", "level", None,
           PROPUESTA, "proposal"),
        _r("open_gap_level", "fine gap of the CAD open", "to_review", "level", None, PROPUESTA, "proposal"),
        _r("min_printable_gap", "CAD width below which a fine gap does not print open, even if the G-code leaves "
           "it open (2.5.0: minimum width along the centerline < this over a stretch ≥ noise_gap_length, or the "
           "median gap_width_mm < this; strict, not rounded; it cannot be larger than min_gap)", 0.3, "mm", None, IMPRIMIBLE, "proposal"),
        _r("unprintable_gap_level", "fine gap of the CAD narrower than min_printable_gap, fused or open",
           "fails", "level", None, IMPRIMIBLE, "proposal"),
        _r("detail_level", "detail of the CAD not extruded (above the resolution)", "fails", "level", None,
           PROPUESTA, "proposal"),
        _r("detail_z_level", "detail in Z not extruded (above the resolution)", "fails", "level", None,
           PROPUESTA, "proposal"),
        _r("excess_level", "plastic outside the CAD", "fails", "level", None, PROPUESTA, "proposal"),
        _r("widths_level", "line thinner than min_line_width", "to_review", "level", None, PROPUESTA, "proposal"),
    ]
    return out


def _tipo_ok(regla: str, v) -> bool:
    if regla in CATEGORICAS:
        return v in NIVELES
    if regla == "infill_counts":
        return isinstance(v, bool)
    if regla in DEL_3MF:
        return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))
    if regla == "max_feature_layer_jump":
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0
    if regla in FRACCIONES:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def cargar(ruta: Path, mostrar: str | None = None) -> list:
    """Reglas de un process.json, validadas. `mostrar`: cómo se nombra el fichero en los mensajes (sin rutas del
    equipo); si falta, la ruta tal cual."""
    ruta = Path(ruta)
    nombre_r = str(ruta) if mostrar is None else mostrar
    try:
        d = json.loads(ruta.read_text())
    except (OSError, ValueError) as e:
        # de un OSError solo su texto: el suyo entero lleva la ruta del equipo
        que = e.strerror if isinstance(e, OSError) and e.strerror else e
        raise ProcesoRoto(f"process.json {nombre_r} cannot be read ({type(e).__name__}: {que})") from e
    if isinstance(d, dict) and EN_ESPANOL & set(d):
        raise ProcesoRoto(f"process.json {nombre_r} is from before the names were in English, and it is not read halfway: a "
                          "value edited by hand would pass for the default one. Check again to get a new process.json and make "
                          "your changes there")
    if isinstance(d, dict) and d.get("format", FORMATO) != FORMATO:
        raise ProcesoRoto(f"process.json {nombre_r}: format “{d['format']!s:.40}”; “{FORMATO}” expected")
    if not isinstance(d, dict) or not isinstance(d.get("rules"), list):
        raise ProcesoRoto(f"process.json {nombre_r}: {{\"rules\": [...]}} expected")
    gen = {r["rule"]: r for r in generar({})}
    conocidas = set(DEL_3MF) | set(DEL_ANALISIS) | set(gen)
    vistas = set()
    for r in d["rules"]:
        if not isinstance(r, dict) or "rule" not in r or "value" not in r:
            raise ProcesoRoto(f"process.json {nombre_r}: every rule needs `rule` and `value` ({r!r:.80})")
        nombre = f"{r['rule']!s:.60}"
        if r["rule"] not in conocidas:
            raise ProcesoRoto(f"process.json {nombre_r}: unknown rule “{nombre}”")
        if r["rule"] in vistas:
            raise ProcesoRoto(f"process.json {nombre_r}: rule “{nombre}” is repeated")
        vistas.add(r["rule"])
        if r.get("process", "fdm") != "fdm":
            raise ProcesoRoto(f"process.json {nombre_r}: “{nombre}” is of process “{r.get('process')!s:.30}”; only fdm")
        if not _tipo_ok(r["rule"], r["value"]):
            raise ProcesoRoto(f"process.json {nombre_r}: invalid value in “{nombre}”: {r['value']!r:.80}")
        if "unit" in r and r["unit"] != gen[r["rule"]]["unit"]:
            raise ProcesoRoto(f"process.json {nombre_r}: “{nombre}” with unit “{r['unit']!s:.40}”; "
                              f"“{gen[r['rule']]['unit']}” expected (units are not converted)")
    return d["rules"]


def cambiadas(reglas: list, cab: dict, sobrescritas: list | None = None) -> list:
    """Reglas efectivas que difieren POR VALOR de las que saldrían del 3MF sin tocar (el texto de «origen» no cuenta).
    → [{regla, defecto, usado, unidad, fuente («opción» | «proceso.json»), sentido («relajada» | «más exigente»)}]; los
    de factor (wall_zone, min_line_width) se comparan en mm."""
    base = generar(cab)
    gen = {r["rule"]: r for r in base}
    efe = {r["rule"]: r for r in reglas}
    mm_gen = opciones_de(base, cab)
    opc = {s["rule"] for s in sobrescritas or []}
    out = []
    for nombre, sentido in EXIGENCIA.items():
        if nombre not in efe or nombre not in gen:
            continue
        g, e = gen[nombre], efe[nombre]
        unidad = g["unit"]
        if e.get("overwritten_mm") is not None:
            d, u, unidad = mm_gen[DEL_ANALISIS[nombre][0]], e["overwritten_mm"], "mm"
        else:
            d, u = g["value"], e["value"]
        if d == u:
            continue
        if sentido == "level":
            relaja = d == "fails" and u == "to_review"
        elif sentido == "si":
            relaja = bool(u) and not d
        elif d is None or u is None:
            relaja = True
        else:
            relaja = u < d if sentido == "largest" else u > d
        out.append({"rule": nombre, "default": d, "used": u, "unit": unidad,
                    "source": "option" if nombre in opc or e.get("overwritten_mm") is not None else "process.json",
                    "direction": "relaxed" if relaja else "stricter"})
    return out


def guardar(ruta: Path, reglas: list, extra: dict | None = None):
    """Escritura atómica (temporal + rename)."""
    import os
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".tmp")
    with open(tmp, "w") as f:
        f.write(json.dumps({"format": FORMATO, **(extra or {}), "rules": reglas}, indent=1, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ruta)


def valor(reglas: list, nombre: str):
    for r in reglas:
        if r["rule"] == nombre:
            return r["value"]
    raise KeyError(nombre)


def efectivas(cab: dict, ruta: Path | None, op: dict | None, relleno_cuenta: bool = False,
              mostrar: str | None = None) -> tuple:
    """(reglas efectivas, info). Base = generar(cab); si hay process.json, sus valores (los del 3MF mandan); luego
    las opciones de la orden. info = {fuente, sobrescritas, avisos}. `mostrar`: cómo se nombra el process.json en
    «fuente» y en los mensajes (sin rutas del equipo); si falta, la ruta tal cual."""
    base = generar(cab)
    info = {"source": "generated from the 3MF (G-code header) with the default values", "overwritten": [],
            "warnings": []}
    if ruta is not None:
        nombre_r = str(ruta) if mostrar is None else mostrar
        user = {r["rule"]: r for r in cargar(ruta, nombre_r)}
        info["source"] = f"process.json {nombre_r}"
        for r in base:
            u = user.get(r["rule"])
            if u is None:
                if r["rule"] in DEL_3MF:
                    continue
                raise ProcesoRoto(f"process.json {nombre_r}: the rule “{r['rule']}” is missing (see the default "
                                  "rules: process.generate)")
            if r["rule"] in DEL_3MF:
                if u["value"] != r["value"]:
                    info["warnings"].append(f"process.json says {r['rule']} = {u['value']!r} and the 3MF "
                                          f"{r['value']!r}: the 3MF wins")
                continue
            if u["value"] != r["value"]:
                gen = (r["value"], r["origin"])
                r["value"] = u["value"]
                r["origin"] = u.get("origin") if u.get("origin") not in (None, "", gen[1]) else \
                    f"edited in {Path(ruta).name}: was {gen[0]!r} ({gen[1]})"
                r["status"] = u.get("status") if u.get("status") in ("measured", "source", "proposal",
                                                                      "unverified") and u.get("origin") not in (
                    None, "", gen[1]) else "unverified"
    op = dict(op or {})
    if relleno_cuenta:
        op["infill_counts"] = True
    for r in base:
        if r["rule"] not in DEL_ANALISIS:
            continue
        clave, opcion = DEL_ANALISIS[r["rule"]]
        v = op.get(clave)
        if v is None or (clave == "infill_counts" and not v):
            continue
        actual = opciones_de(base, cab, {}).get(clave) if r["unit"].startswith("×") else r["value"]
        if v != actual:
            info["overwritten"].append({"rule": r["rule"], "option": opcion, "process_value": actual,
                                         "command_value": v})
            r["origin"] = f"{opcion} {v} (overrides “{r['rule']}” = {actual!r} of process; {r['origin']})"
            r["overwritten_mm" if r["unit"].startswith("×") else "value"] = v
    imp, hmin = valor(base, "min_printable_gap"), valor(base, "min_gap")
    if imp > hmin:
        raise ProcesoRoto(f"min_printable_gap ({imp:g}) cannot exceed min_gap ({hmin:g}): gaps of {hmin:g} or "
                          "more are not looked for")
    return base, info


def opciones_de(reglas: list, cab: dict, op_extra: dict | None = None) -> dict:
    """Valores para gcode_fino.umbrales() a partir de las reglas (mm; los de factor ya multiplicados)."""
    R = {r["rule"]: r for r in reglas}
    boq = _mm(cab, "nozzle_diameter", None)
    ancho = _mm(cab, "line_width", boq)
    op = {k: R[n]["value"] for n, (k, _) in DEL_ANALISIS.items() if not R[n]["unit"].startswith("×")}
    nl = op["min_lines"]
    z, a = R["wall_zone"], R["min_line_width"]
    op["wall_zone"] = z.get("overwritten_mm") or (round(z["value"] * nl * ancho, 4) if ancho else None)
    op["min_width"] = a.get("overwritten_mm") or (round(a["value"] * boq, 4) if boq else None)
    op.update(op_extra or {})
    return op


def anotar_umbrales(u: dict, reglas: list):
    """El origen de cada umbral del análisis dice de qué regla de proceso sale (o qué opción la sobrescribió)."""
    R = {r["rule"]: r for r in reglas}
    for n, (k, _) in DEL_ANALISIS.items():
        if k in u:
            u[k]["origin"] = f"process “{n}” ({R[n]['status']}): {R[n]['origin']}"
            u[k]["process_rule"] = n


def umbrales_mm(reglas: list, cab: dict) -> dict:
    """Umbrales de niveles en mm (para el resumen y el recibo)."""
    R = {r["rule"]: r["value"] for r in reglas}
    boq = _mm(cab, "nozzle_diameter", None)
    w = _mm(cab, "outer_wall_line_width", boq) or _mm(cab, "line_width", boq)
    cmin = _mm(cab, "min_bead_width", boq)
    if cmin and boq:        # tope de la herramienta: un min_bead_width mayor que el de serie no baja más rasgos a to_review
        cmin = min(cmin, round(CORDON_MIN_SERIE * boq, 6))
    lw = _mm(cab, "line_width", boq)
    try:
        h = float(cab.get("layer_height"))
    except (TypeError, ValueError):
        h = None
    return {"bead_resolution_detail": round(R["bead_resolution_detail"] * w, 4) if w else None,
            "bead_resolution_detail_area": round(R["bead_resolution_detail_area"] * w * h, 4) if w and h
            else None,
            "bead_resolution_feature_thickness": round(R["bead_resolution_feature_thickness"] * cmin, 4) if cmin else None,
            "bead_resolution_corner": round(R["bead_resolution_corner"] * (1 - math.pi / 4) * (w / 2) ** 2, 5)
            if w else None,
            "bead_resolution_feature_layers": R["bead_resolution_feature_layers"],
            "max_feature_layer_jump": R["max_feature_layer_jump"],
            "min_printable_gap": R["min_printable_gap"],
            "bead_resolution_feature_layers_mm": round(R["bead_resolution_feature_layers"] * h, 4) if h else None,
            "wall_min_perimeters_level": R["wall_min_perimeters_level"],
            "min_sliver_coverage": R["min_sliver_coverage"], "coverage_window": R["coverage_window"],
            "zone_distance": R["zone_distance"],
            "zone_island_distance": round(R["zone_island_distance"] * lw, 4) if lw else None}
