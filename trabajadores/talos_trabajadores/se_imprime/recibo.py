"""Las partes del recibo de «se_imprime» que no son el veredicto: umbrales con su origen del enumerado del esquema,
herramientas con su versión, alcance, y lo que va en `datos` del laminado (sin lo voluminoso)."""

from __future__ import annotations

import importlib.metadata as md
import platform

from .. import __version__
from ..gcode_fino import proceso as PR

# Umbrales del análisis (gcode_fino.umbrales) que no salen de una regla de proceso → origen. Si la cabecera no traía la
# clave, el análisis pone un valor supuesto y lo dice en su texto: entonces es decision_herramienta.
ORIGEN_DEL_ANALISIS = {
    "ancho_linea": "cabecera_gcode", "ancho_cordon_min": "cabecera_gcode", "banda_contorno": "cabecera_gcode",
    "pata_elefante": "cabecera_gcode", "capas_pata_elefante": "cabecera_gcode", "boquilla": "cabecera_gcode",
    "cierre_laminador": "cabecera_gcode", "desplazamiento_extrusor": "cabecera_gcode",
    "compensacion_xy": "derivado", "tolerancia_efectiva_detalle": "derivado", "tolerancia_sobra": "derivado",
    "ancho_hueco_ruido": "derivado", "simplifica_contorno": "derivado", "largo_hueco_ruido": "derivado",
}
SUPUESTO = ("supuesto", "no está en la cabecera", "la cabecera no trae")
# Umbrales en mm que salen de una regla con factor (× ancho de línea, × boquilla): derivados de la regla
CON_FACTOR = ("zona_pared", "ancho_min")
BIBLIOTECAS = ("numpy", "shapely", "scipy", "trimesh", "networkx", "rtree")
NO_CUBRE = [
    "la pieza impresa: todo se mide sobre el G-code y la malla, nada se ha impreso",
    "tapas: se mira que cada cara de arriba y de abajo más ancha que las paredes lleve una capa con plástico en "
    "≥ 80 % de su interior; no cuántas capas macizas lleva ni su grosor. Las caras inclinadas o curvas cuyo escalón "
    "por capa es más estrecho que las paredes no se miran capa a capa: solo se mira que, si el ajuste aplicado a la "
    "pieza deja 0 capas macizas arriba o abajo, el G-code traiga alguna línea de superficie (si no trae ninguna, "
    "falta_tapa; si trae, sin mirar). Con 1 o más capas macizas, que cubran bien una cara inclinada no se mira",
    "relleno: se mira que el interior de cada capa no vaya vacío (< 2 % de plástico), contando el relleno ralo de las "
    "capas a menos de un diámetro de boquilla (relleno combinado); no su densidad ni su patrón (los pedidos van en "
    "datos.impresion); un relleno de rayo (lightning) deja capas vacías y sale a mirar",
    "balsa y soporte: no se comparan con el CAD (ni su forma ni si sostienen); sus gramos van en gramos_soporte, la "
    "balsa incluida",
    "huecos inclinados en Z o curvos: sin probar",
    "voladizos, puentes y partes en el aire: no se mira si debajo de cada cordón hay algo que lo sostenga; una parte "
    "entera que no apoya en la cama ni en otra parte sale a mirar (parte_sobre_soporte), pero no si el soporte la "
    "aguanta",
    "más de un objeto en el proyecto: no admitido (las piezas se meten en su único objeto)",
    "extrusores con desplazamientos distintos: no admitido",
    "laminar otra vez no da los mismos números: el laminador no es determinista (tiempo y gramos)",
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
                       "origen": origen, "detalle_origen": texto, **({"regla": regla} if regla else {})}
    ya = set(out) | {u["regla"] for u in out.values() if "regla" in u}
    for nombre, r in sorted(reglas.items()):
        if nombre in ya:
            continue
        out[nombre] = {"valor": r["valor"], "unidad": r["unidad"], "origen": origen_de_regla(r, cambiadas),
                       "detalle_origen": f"{r['origen']} (estado {r.get('estado')})", "regla": nombre}
    if cama:
        x0, x1, y0, y1 = cama["cama_xy"]
        out["cama_xy"] = {"valor": [x0, x1, y0, y1], "unidad": "mm", "origen": "proyecto",
                          "detalle_origen": "printable_area del proyecto: [x mín, x máx, y mín, y máx]; las piezas, "
                                            "donde está el objeto del proyecto (no se recolocan)"}
        out["alto_impresion"] = {"valor": cama["alto"], "unidad": "mm", "origen": "proyecto",
                                 "detalle_origen": "printable_height del proyecto"}
    return out


def umbrales_tapas() -> dict:
    """Los umbrales de tapas y relleno (gcode_fino.tapas): decisión de la herramienta, medidos con Bambu Studio."""
    from ..gcode_fino import tapas as TA

    medido = " (medido con Bambu Studio 02.08.02.61 en el bloque 20 × 20 × 4: "
    return {
        "tapa_cubierta_min": {"valor": TA.TAPA_CUBIERTA_MIN, "unidad": "fracción", "origen": "decision_herramienta",
                              "detalle_origen": "una cara de arriba o de abajo sin esta fracción de su interior bajo "
                                                "plástico de pieza no tiene tapa" + medido + "tapa ≈ 1, sin tapa 0)"},
        "relleno_cubierta_min": {"valor": TA.RELLENO_CUBIERTA_MIN, "unidad": "fracción",
                                 "origen": "decision_herramienta",
                                 "detalle_origen": "una capa con menos de esta fracción de su interior bajo plástico de "
                                                   "pieza va vacía" + medido + "relleno 15 % ≥ 0,12, 0 % da 0)"},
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
        out["recortado"] = (f"diferencias, sin_causa y avisos: las primeras {TOPE_LISTA} de cada una; enteras en "
                            f"{d.get('resultado', 'laminado/resultado.json')}")
    return out
