"""Las partes del recibo de «se_imprime» que no son el veredicto: umbrales con su origen del enumerado del esquema,
herramientas con su versión, alcance, y lo que va en `datos` del laminado (sin lo voluminoso)."""

from __future__ import annotations

import importlib.metadata as md
import platform

from .. import __version__
from ..gcode_fino import proceso as PR

# Umbrales del análisis (gcode_fino.umbrales) que no salen de una regla de proceso → origen. Si la cabecera no traía la
# clave, el análisis pone un valor supuesto y lo dice en su texto: entonces es tool_decision.
ORIGEN_DEL_ANALISIS = {
    "line_width": "gcode_header", "min_bead_width": "gcode_header", "outline_band": "gcode_header",
    "elephant_foot": "gcode_header", "elephant_foot_layers": "gcode_header", "nozzle": "gcode_header",
    "slicer_closing_radius": "gcode_header", "extruder_offset": "gcode_header",
    "xy_compensation": "derived", "effective_detail_tolerance": "derived", "excess_tolerance": "derived",
    "noise_gap_width": "derived", "simplify_outline": "derived", "noise_gap_length": "derived",
}
SUPUESTO = ("(assumed", "not in the header", "the header has no")
# Umbrales en mm que salen de una regla con factor (× ancho de línea, × boquilla): derivados de la regla
CON_FACTOR = ("wall_zone", "min_width")
BIBLIOTECAS = ("numpy", "shapely", "scipy", "trimesh", "networkx", "rtree")
NO_CUBRE = [
    "the printed part: everything is measured on the G-code and the mesh, nothing has been printed",
    "covers: it is checked that every top and bottom face wider than the walls has a layer with plastic in ≥ 80% "
    "of its interior; not how many solid layers it has or their thickness. Sloped or curved faces whose step per "
    "layer is narrower than the walls are not checked layer by layer: it is only checked that, if the setting "
    "applied to the part leaves 0 solid layers at the top or the bottom, the G-code has some surface line (if it "
    "has none, missing_skin; if it has, not checked). With 1 or more solid layers, whether they cover a sloped face "
    "properly is not checked",
    "infill: it is checked that the interior of each layer is not empty (< 2% plastic), counting the sparse infill "
    "of the layers less than one nozzle diameter away (combined infill); not its density or its pattern (the "
    "requested ones are in data.print_settings); a lightning infill leaves empty layers and comes out as to review",
    "raft and support: they are not compared with the CAD (neither their shape nor whether they hold); their grams "
    "go in support_g, raft included",
    "gaps that are sloped in Z or curved: untested",
    "overhangs, bridges and regions in mid-air: it is not checked whether there is anything under each bead to hold "
    "it up; a whole piece that rests neither on the bed nor on another piece comes out as to review "
    "(body_only_on_support), but not whether the support holds it",
    "more than one object in the project: not supported (the parts go inside its single object)",
    "extruders with different offsets: not supported",
    "slicing again does not give the same numbers: the slicer is not deterministic (time and grams)",
]


def origen_de_regla(r: dict, cambiadas: set) -> str:
    """Origen del enumerado para una regla de proceso: la que difiere de la de serie viene del fichero `reglas` de la
    petición; las del 3MF, de la cabecera; las de Ale, de Ale; las propuestas, propuesta."""
    if r["rule"] in cambiadas:
        return "request"
    if r["rule"] in PR.DEL_3MF:
        return "gcode_header"
    if r.get("status") == "proposal":
        return "proposal"
    if r.get("status") == "measured":
        return "measured"
    if "house rule" in str(r.get("origin")):
        return "house_rule"
    return "source" if r.get("status") == "source" else "proposal"


def umbrales(res: dict, cama: dict | None) -> dict:
    """Las reglas con que se evaluó: los umbrales del análisis (con la regla de proceso de la que salen, si sale de
    una) y las reglas de proceso que no son ya uno de ellos (las de niveles de la puerta y las del 3MF que el análisis no
    lista), cada una con valor, unidad, origen del enumerado y el texto de su origen en origin_detail; más la cama del
    proyecto si se comprobó que las piezas caben. KeyError con un umbral del análisis que no está en la tabla."""
    out = {}
    reglas = {r["rule"]: r for r in (res.get("process") or {}).get("rules") or []}
    cab = {k: v for k, v in (res.get("settings_read") or {}).items() if isinstance(v, str)}
    cambiadas = {c["rule"] for c in (PR.cambiadas(list(reglas.values()), cab) if reglas else [])}
    for nombre, u in sorted((res.get("thresholds") or {}).items()):
        texto = str(u.get("origin") or "")
        regla = u.get("process_rule")
        if regla:
            origen = "derived" if nombre in CON_FACTOR and regla not in cambiadas else \
                origen_de_regla(reglas[regla], cambiadas)
        elif "requested" in u or any(s in texto for s in SUPUESTO):
            origen = "tool_decision"            # el tope de la herramienta o un valor supuesto
        else:
            origen = ORIGEN_DEL_ANALISIS[nombre]
        out[nombre] = {"value": u["value"], **({"unit": u["unit"]} if u.get("unit") is not None else {}),
                       "origin": origen, "origin_detail": texto, **({"rule": regla} if regla else {})}
    ya = set(out) | {u["rule"] for u in out.values() if "rule" in u}
    for nombre, r in sorted(reglas.items()):
        if nombre in ya:
            continue
        out[nombre] = {"value": r["value"], "unit": r["unit"], "origin": origen_de_regla(r, cambiadas),
                       "origin_detail": f"{r['origin']} (status {r.get('status')})", "rule": nombre}
    if cama:
        x0, x1, y0, y1 = cama["bed_xy"]
        out["bed_xy"] = {"value": [x0, x1, y0, y1], "unit": "mm", "origin": "project",
                          "origin_detail": "printable_area of the project: [x min, x max, y min, y max]; the "
                                            "parts, where the project's object is (they are not moved)"}
        out["print_height"] = {"value": cama["height"], "unit": "mm", "origin": "project",
                                 "origin_detail": "printable_height of the project"}
    return out


def umbrales_tapas() -> dict:
    """Los umbrales de tapas y relleno (gcode_fino.tapas): decisión de la herramienta, medidos con Bambu Studio."""
    from ..gcode_fino import tapas as TA

    medido = " (measured with Bambu Studio 02.08.02.61 on the 20 × 20 × 4 block: "
    return {
        "min_skin_coverage": {"value": TA.TAPA_CUBIERTA_MIN, "unit": "fraction", "origin": "tool_decision",
                              "origin_detail": "a top or bottom face without this fraction of its interior under "
                                                "plastic of the part has no cover" + medido + "cover ≈ 1, no cover 0)"},
        "min_infill_coverage": {"value": TA.RELLENO_CUBIERTA_MIN, "unit": "fraction",
                                 "origin": "tool_decision",
                                 "origin_detail": "a layer with less than this fraction of its interior under "
                                                   "plastic of the part is empty" + medido + "15% infill ≥ 0.12, 0% gives 0)"},
    }


def herramientas(version_laminador: str | None) -> list:
    """El paquete, Python, las bibliotecas que intervienen (las que no están instaladas no se listan) y el laminador."""
    out = [{"name": "talos_trabajadores", "version": __version__},
           {"name": "python", "version": platform.python_version()}]
    for m in BIBLIOTECAS:
        try:
            out.append({"name": m, "version": md.version(m)})
        except md.PackageNotFoundError:
            pass
    if version_laminador:
        out.append({"name": "BambuStudio", "version": version_laminador})
    return out


TOPE_LISTA = 50                 # elementos de diferencias, unexplained y avisos que van al recibo (el resto, a fichero)


def _primeros(x, tope: int = TOPE_LISTA):
    """Las primeras `tope` entradas de un dict o una lista."""
    return dict(list(x.items())[:tope]) if isinstance(x, dict) else list(x)[:tope]


def laminado_para_datos(d: dict) -> dict:
    """El resultado del laminado sin lo voluminoso: de `settings`, `differences` y `unexplained` (las primeras
    TOPE_LISTA, con cuántas son en n_differences y n_unexplained) y, de las explicadas y las que solo trae la cabecera,
    cuántas (por motivo); de los `warnings` de Bambu Studio, los primeros TOPE_LISTA y cuántos son (n_warnings). Así un
    proyecto con miles de claves no deja el recibo sin sitio: lo entero, en slicing/resultado.json."""
    a = d["settings"]
    por_motivo: dict = {}
    for m in a["explained"].values():
        por_motivo[m] = por_motivo.get(m, 0) + 1
    out = {**{k: v for k, v in d.items() if k != "settings"},
           "settings": {"project_keys": a["project_keys"], "header_keys": a["header_keys"],
                       "equal": a["equal"], "differences": _primeros(a["differences"]),
                       "n_differences": len(a["differences"]), "unexplained": _primeros(a["unexplained"]),
                       "n_unexplained": len(a["unexplained"]), "explained_by_reason": dict(sorted(por_motivo.items())),
                       "n_only_in_header": len(a["only_in_header"])}}
    if isinstance(d.get("warnings"), list):
        out["warnings"], out["n_warnings"] = _primeros(d["warnings"]), len(d["warnings"])
    if any(len(x) > TOPE_LISTA for x in (a["differences"], a["unexplained"], d.get("warnings") or [])):
        out["trimmed"] = (f"differences, unexplained and warnings: the first {TOPE_LISTA} of each; the full lists are "
                            f"in {d.get('result', 'laminado/resultado.json')}")
    return out
