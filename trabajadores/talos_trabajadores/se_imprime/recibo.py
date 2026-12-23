"""Las partes del recibo de «se_imprime» que no son el veredicto: umbrales con su origen del enumerado del esquema,
herramientas con su versión, alcance, y lo que va en `datos` del laminado (sin lo voluminoso)."""

from __future__ import annotations

import importlib.metadata as md
import platform

from .. import __version__
from ..gcode_fino import proceso as PR
from ..gcode_fino import rule_texts as RT

# Umbrales del análisis (gcode_fino.umbrales) que no salen de una regla de proceso → origen. Si la cabecera no traía la
# clave, el análisis pone un valor supuesto y lo dice en su texto: entonces es decision_herramienta.
ORIGEN_DEL_ANALISIS = {
    "ancho_linea": "cabecera_gcode", "ancho_cordon_min": "cabecera_gcode", "banda_contorno": "cabecera_gcode",
    "pata_elefante": "cabecera_gcode", "capas_pata_elefante": "cabecera_gcode", "boquilla": "cabecera_gcode",
    "cierre_laminador": "cabecera_gcode", "desplazamiento_extrusor": "cabecera_gcode",
    "compensacion_xy": "derivado", "tolerancia_efectiva_detalle": "derivado", "tolerancia_sobra": "derivado",
    "ancho_hueco_ruido": "derivado", "simplifica_contorno": "derivado", "largo_hueco_ruido": "derivado",
}
SUPUESTO = ("(assumed", "not in the header", "the header has no")
# Umbrales en mm que salen de una regla con factor (× ancho de línea, × boquilla): derivados de la regla
CON_FACTOR = ("zona_pared", "ancho_min")
BIBLIOTECAS = ("numpy", "shapely", "scipy", "trimesh", "networkx", "rtree")
NO_CUBRE = [
    "the printed part: everything is measured on the G-code and the mesh, nothing has been printed",
    "covers: it is checked that every top and bottom face wider than the walls has a layer with plastic in ≥ 80% "
    "of its interior; not how many solid layers it has or their thickness. Sloped or curved faces whose step per "
    "layer is narrower than the walls are not checked layer by layer: it is only checked that, if the setting "
    "applied to the part leaves 0 solid layers at the top or the bottom, the G-code has some surface line (if it "
    "has none, falta_tapa; if it has, not checked). With 1 or more solid layers, whether they cover a sloped face "
    "properly is not checked",
    "infill: it is checked that the interior of each layer is not empty (< 2% plastic), counting the sparse infill "
    "of the layers less than one nozzle diameter away (combined infill); not its density or its pattern (the "
    "requested ones are in datos.impresion); a lightning infill leaves empty layers and comes out as to review",
    "raft and support: they are not compared with the CAD (neither their shape nor whether they hold); their grams "
    "go in gramos_soporte, raft included",
    "gaps that are sloped in Z or curved: untested",
    "overhangs, bridges and regions in mid-air: it is not checked whether there is anything under each bead to hold "
    "it up; a whole piece that rests neither on the bed nor on another piece comes out as to review "
    "(parte_sobre_soporte), but not whether the support holds it",
    "more than one object in the project: not supported (the parts go inside its single object)",
    "extruders with different offsets: not supported",
    "slicing again does not give the same numbers: the slicer is not deterministic (time and grams)",
]


def origen_de_regla(r: dict, cambiadas: set) -> str:
    """Origen del enumerado para una regla de proceso: la que difiere de la de serie viene del fichero `reglas` de la
    petición; las del 3MF, de la cabecera; las de Ale, de Ale; las propuestas, propuesta."""
    if r["regla"] in cambiadas:
        return "peticion"
    if r["regla"] in PR.DEL_3MF:
        return "cabecera_gcode"
    if r.get("estado") == "propuesta":
        return "propuesta"
    if r.get("estado") == "medido":
        return "medido"
    if "regla de Ale" in str(r.get("origen")):
        return "regla_de_ale"
    return "fuente" if r.get("estado") == "fuente" else "propuesta"


def umbrales(res: dict, cama: dict | None) -> dict:
    """Las reglas con que se evaluó: los umbrales del análisis (con la regla de proceso de la que salen, si sale de
    una) y las reglas de proceso que no son ya uno de ellos (las de niveles de la puerta y las del 3MF que el análisis no
    lista), cada una con valor, unidad, origen del enumerado y el texto de su origen en detalle_origen; más la cama del
    proyecto si se comprobó que las piezas caben. KeyError con un umbral del análisis que no está en la tabla."""
    out = {}
    reglas = {r["regla"]: r for r in (res.get("proceso") or {}).get("reglas") or []}
    cab = {k: v for k, v in (res.get("ajustes_leidos") or {}).items() if isinstance(v, str)}
    cambiadas = {c["regla"] for c in (PR.cambiadas(list(reglas.values()), cab) if reglas else [])}
    for nombre, u in sorted((res.get("umbrales") or {}).items()):
        texto = str(u.get("origen") or "")
        regla = u.get("regla_proceso")
        if regla:
            origen = "derivado" if nombre in CON_FACTOR and regla not in cambiadas else \
                origen_de_regla(reglas[regla], cambiadas)
        elif "pedido" in u or any(s in texto for s in SUPUESTO):
            origen = "decision_herramienta"            # el tope de la herramienta o un valor supuesto
        else:
            origen = ORIGEN_DEL_ANALISIS[nombre]
        out[nombre] = {"valor": u["valor"], **({"unidad": u["unidad"]} if u.get("unidad") is not None else {}),
                       "origen": origen, "detalle_origen": RT.origin_text(texto), **({"regla": regla} if regla else {})}
    ya = set(out) | {u["regla"] for u in out.values() if "regla" in u}
    for nombre, r in sorted(reglas.items()):
        if nombre in ya:
            continue
        out[nombre] = {"valor": r["valor"], "unidad": r["unidad"], "origen": origen_de_regla(r, cambiadas),
                       "detalle_origen": f"{RT.origin_text(r['origen'])} (estado {r.get('estado')})", "regla": nombre}
    if cama:
        x0, x1, y0, y1 = cama["cama_xy"]
        out["cama_xy"] = {"valor": [x0, x1, y0, y1], "unidad": "mm", "origen": "proyecto",
                          "detalle_origen": "printable_area of the project: [x min, x max, y min, y max]; the "
                                            "parts, where the project's object is (they are not moved)"}
        out["alto_impresion"] = {"valor": cama["alto"], "unidad": "mm", "origen": "proyecto",
                                 "detalle_origen": "printable_height of the project"}
    return out


def umbrales_tapas() -> dict:
    """Los umbrales de tapas y relleno (gcode_fino.tapas): decisión de la herramienta, medidos con Bambu Studio."""
    from ..gcode_fino import tapas as TA

    medido = " (measured with Bambu Studio 02.08.02.61 on the 20 × 20 × 4 block: "
    return {
        "tapa_cubierta_min": {"valor": TA.TAPA_CUBIERTA_MIN, "unidad": "fracción", "origen": "decision_herramienta",
                              "detalle_origen": "a top or bottom face without this fraction of its interior under "
                                                "plastic of the part has no cover" + medido + "cover ≈ 1, no cover 0)"},
        "relleno_cubierta_min": {"valor": TA.RELLENO_CUBIERTA_MIN, "unidad": "fracción",
                                 "origen": "decision_herramienta",
                                 "detalle_origen": "a layer with less than this fraction of its interior under "
                                                   "plastic of the part is empty" + medido + "15% infill ≥ 0.12, 0% gives 0)"},
    }


def herramientas(version_laminador: str | None) -> list:
    """El paquete, Python, las bibliotecas que intervienen (las que no están instaladas no se listan) y el laminador."""
    out = [{"nombre": "talos_trabajadores", "version": __version__},
           {"nombre": "python", "version": platform.python_version()}]
    for m in BIBLIOTECAS:
        try:
            out.append({"nombre": m, "version": md.version(m)})
        except md.PackageNotFoundError:
            pass
    if version_laminador:
        out.append({"nombre": "BambuStudio", "version": version_laminador})
    return out


TOPE_LISTA = 50                 # elementos de diferencias, sin_causa y avisos que van al recibo (el resto, a fichero)


def _primeros(x, tope: int = TOPE_LISTA):
    """Las primeras `tope` entradas de un dict o una lista."""
    return dict(list(x.items())[:tope]) if isinstance(x, dict) else list(x)[:tope]


def laminado_para_datos(d: dict) -> dict:
    """El resultado del laminado sin lo voluminoso: de `ajustes`, `diferencias` y `sin_causa` (las primeras
    TOPE_LISTA, con cuántas son en n_diferencias y n_sin_causa) y, de las explicadas y las que solo trae la cabecera,
    cuántas (por motivo); de los `avisos` de Bambu Studio, los primeros TOPE_LISTA y cuántos son (n_avisos). Así un
    proyecto con miles de claves no deja el recibo sin sitio: lo entero, en laminado/resultado.json."""
    a = d["ajustes"]
    por_motivo: dict = {}
    for m in a["explicadas"].values():
        por_motivo[m] = por_motivo.get(m, 0) + 1
    out = {**{k: v for k, v in d.items() if k != "ajustes"},
           "ajustes": {"claves_proyecto": a["claves_proyecto"], "claves_cabecera": a["claves_cabecera"],
                       "iguales": a["iguales"], "diferencias": _primeros(a["diferencias"]),
                       "n_diferencias": len(a["diferencias"]), "sin_causa": _primeros(a["sin_causa"]),
                       "n_sin_causa": len(a["sin_causa"]), "explicadas_por_motivo": dict(sorted(por_motivo.items())),
                       "n_solo_en_cabecera": len(a["solo_en_cabecera"])}}
    if isinstance(d.get("avisos"), list):
        out["avisos"], out["n_avisos"] = _primeros(d["avisos"]), len(d["avisos"])
    if any(len(x) > TOPE_LISTA for x in (a["diferencias"], a["sin_causa"], d.get("avisos") or [])):
        out["recortado"] = (f"diferencias, sin_causa and avisos: the first {TOPE_LISTA} of each; the full lists are "
                            f"in {d.get('resultado', 'laminado/resultado.json')}")
    return out
