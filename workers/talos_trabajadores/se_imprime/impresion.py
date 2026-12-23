"""`datos.impresion` (C7, A): los ajustes que mandan en la masa y en la resistencia de la pieza impresa, tal como se
aplicaron a la pieza: el bloque CONFIG_BLOCK del G-code («; clave = valor», los globales) con lo que el objeto y la
placa del 3MF laminado anulan (C7-R: un objeto con wall_loops 6 deja la cabecera en 2). Cada campo dice en `claves` de
qué clave sale y en `fuentes` de dónde; lo que no está va a null y a `faltan`.

Formas medidas con Bambu Studio 02.08.02.61 (29-11-2026): con varios filamentos, los números van separados por «,» y los
textos por «;» (entre comillas los nombres de perfil); los anchos de línea pueden ir en mm o en % de la boquilla."""

from __future__ import annotations

from ..gcode_fino.lectura import _mm

ORIENTACION = "la del fichero de la pieza: +Z hacia arriba"        # fixed value of the contract (const)
# curr_bed_type → clave de la temperatura de esa cama (Bambu Studio 02.08)
CAMAS = {"Cool Plate": "cool_plate_temp", "Engineering Plate": "eng_plate_temp", "High Temp Plate": "hot_plate_temp",
         "Textured PEI Plate": "textured_plate_temp", "Supertack Plate": "supertack_plate_temp",
         "Textured Cool Plate": "textured_cool_plate_temp"}
ANCHOS = {"general": "line_width", "primera_capa": "initial_layer_line_width",
          "pared_exterior": "outer_wall_line_width", "pared_interior": "inner_wall_line_width",
          "relleno": "sparse_infill_line_width", "relleno_macizo": "internal_solid_infill_line_width",
          "superficie_superior": "top_surface_line_width", "soporte": "support_line_width"}


def _texto(v: str | None):
    """Un texto de la cabecera; con varios filamentos («a;b»), lista. Sin comillas alrededor."""
    if v is None or v.strip() in ("", "nil"):
        return None
    partes = [p.strip().strip('"') for p in v.split(";")]
    return partes[0] if len(partes) == 1 else partes


def _numero(v: str | None, entero: bool = False):
    """Un número de la cabecera («0.2», «15%»: 15); con varios («220,220»), lista. None si falta o no se lee."""
    if v is None or v.strip() in ("", "nil"):
        return None
    out = []
    for p in v.split(","):
        p = p.strip().rstrip("%")
        try:
            x = float(p)
        except ValueError:
            return None
        out.append(int(x) if entero and x == int(x) else x)
    return out[0] if len(out) == 1 else out


def _si(v: str | None):
    return None if v is None or v.strip() == "" else v.strip() in ("1", "true")


def impresion(cab: dict, pieza: dict | None = None) -> dict:
    """`datos.impresion` de los ajustes `cab` ({clave: texto}): la cabecera del G-code con lo que el objeto y la placa
    del 3MF laminado ponen por encima (gcode_fino.lectura.ajustes_de_la_pieza), y `pieza` = su {"fuentes",
    "dudosas"}. Cada campo dice en `fuentes` de dónde sale («cabecera», «objeto» o «placa»); el de una clave sin
    resolver va a null, a `faltan` y a `sin_resolver` con el motivo."""
    pieza = pieza or {"fuentes": {}, "dudosas": {}}
    boq = _mm(cab, "nozzle_diameter", None)
    claves: dict = {}

    def de(campo: str, clave: str, valor):
        claves[campo] = clave
        return valor

    cama = _texto(cab.get("curr_bed_type"))
    cama_clave = CAMAS.get(cama) if isinstance(cama, str) else None
    anchos = {}
    for nombre, clave in ANCHOS.items():
        anchos[nombre] = de(f"ancho_linea_mm.{nombre}", clave, _mm(cab, clave, boq))
    out = {
        "material": {
            "tipo": de("material.tipo", "filament_type", _texto(cab.get("filament_type"))),
            "perfil": de("material.perfil", "filament_settings_id", _texto(cab.get("filament_settings_id"))),
            "densidad_g_cm3": de("material.densidad_g_cm3", "filament_density",
                                 _numero(cab.get("filament_density"))),
            "diametro_mm": de("material.diametro_mm", "filament_diameter", _numero(cab.get("filament_diameter"))),
        },
        "boquilla_mm": de("boquilla_mm", "nozzle_diameter", _numero(cab.get("nozzle_diameter"))),
        "altura_capa_mm": de("altura_capa_mm", "layer_height", _numero(cab.get("layer_height"))),
        "altura_primera_capa_mm": de("altura_primera_capa_mm", "initial_layer_print_height",
                                     _numero(cab.get("initial_layer_print_height"))),
        "ancho_linea_mm": anchos,
        "perimetros": de("perimetros", "wall_loops", _numero(cab.get("wall_loops"), entero=True)),
        "relleno_pct": de("relleno_pct", "sparse_infill_density", _numero(cab.get("sparse_infill_density"))),
        "relleno_patron": de("relleno_patron", "sparse_infill_pattern", _texto(cab.get("sparse_infill_pattern"))),
        "capas_macizas_arriba": de("capas_macizas_arriba", "top_shell_layers", _macizas(cab, "top")),
        "capas_macizas_abajo": de("capas_macizas_abajo", "bottom_shell_layers", _macizas(cab, "bottom")),
        "grosor_macizo_min_arriba_mm": de("grosor_macizo_min_arriba_mm", "top_shell_thickness",
                                          _numero(cab.get("top_shell_thickness"))),
        "grosor_macizo_min_abajo_mm": de("grosor_macizo_min_abajo_mm", "bottom_shell_thickness",
                                         _numero(cab.get("bottom_shell_thickness"))),
        "modo_jarron": de("modo_jarron", "spiral_mode", _si(cab.get("spiral_mode"))),
        "soportes": {
            "activados": de("soportes.activados", "enable_support", _si(cab.get("enable_support"))),
            "tipo": de("soportes.tipo", "support_type", _texto(cab.get("support_type"))),
            "solo_desde_la_cama": de("soportes.solo_desde_la_cama", "support_on_build_plate_only",
                                     _si(cab.get("support_on_build_plate_only"))),
        },
        "borde": {"tipo": de("borde.tipo", "brim_type", _texto(cab.get("brim_type"))),
                  "ancho_mm": de("borde.ancho_mm", "brim_width", _numero(cab.get("brim_width")))},
        "balsa": {"capas": de("balsa.capas", "raft_layers", _numero(cab.get("raft_layers"), entero=True))},
        "temperatura_boquilla_c": de("temperatura_boquilla_c", "nozzle_temperature",
                                     _numero(cab.get("nozzle_temperature"))),
        "temperatura_boquilla_primera_capa_c": de("temperatura_boquilla_primera_capa_c",
                                                  "nozzle_temperature_initial_layer",
                                                  _numero(cab.get("nozzle_temperature_initial_layer"))),
        "cama": de("cama", "curr_bed_type", cama),
        "temperatura_cama_c": de("temperatura_cama_c", cama_clave or "curr_bed_type → <cama>_temp",
                                 _numero(cab.get(cama_clave)) if cama_clave else None),
        "orientacion": ORIENTACION,
    }
    fuentes = {c: pieza["fuentes"].get(k, "cabecera") for c, k in claves.items()}
    sin_resolver = {c: pieza["dudosas"][k] for c, k in claves.items() if k in pieza["dudosas"]}
    for c, otras in DERIVADOS_DE.items():         # un campo calculado sin resolver si lo está una de sus claves
        k = next((k for k in otras if k in pieza["dudosas"]), None)
        if k and c not in sin_resolver:
            sin_resolver[c] = pieza["dudosas"][k]
            out[c] = None
    faltan = sorted(c for c in claves if _valor(out, c) is None)
    return {**out, "origen": ORIGEN, "claves": claves, "derivados": DERIVADOS, "fuentes": fuentes,
            "sin_resolver": sin_resolver, "faltan": faltan}


# Capas macizas como las pone Bambu Studio 02.08.02.61 (medido el 30-11-2026 contando en el G-code las capas macizas
# seguidas desde el techo y el suelo de un bloque, puentes incluidos: 0,08 / 1,0 → 13 arriba; 0,12 / 0,7 → 6; suelo de
# 1,0 con primera capa 0,2 y 0,08 → 11; con 0 capas no pone ninguna aunque el grosor sea 1 o 2)
DERIVADOS = {
    "capas_macizas_arriba": "0 if top_shell_layers is 0; otherwise, max(top_shell_layers, ⌈top_shell_thickness / "
                            "layer_height⌉): the ones the slicer puts in, not just the setting",
    "capas_macizas_abajo": "0 if bottom_shell_layers is 0; otherwise, max(bottom_shell_layers, 1 + "
                           "⌈(bottom_shell_thickness − initial_layer_print_height) / layer_height⌉): the ones the "
                           "slicer puts in, not just the setting",
}
DERIVADOS_DE = {"capas_macizas_arriba": ("top_shell_thickness", "layer_height"),
                "capas_macizas_abajo": ("bottom_shell_thickness", "layer_height", "initial_layer_print_height")}


def _macizas(cab: dict, lado: str):
    """Las capas macizas que pone el laminador arriba («top») o abajo («bottom»): DERIVADOS. None si falta algo."""
    import math

    n = _numero(cab.get(f"{lado}_shell_layers"), entero=True)
    t = _numero(cab.get(f"{lado}_shell_thickness"))
    h = _numero(cab.get("layer_height"))
    h0 = _numero(cab.get("initial_layer_print_height"))
    if not all(isinstance(x, (int, float)) for x in (n, t, h) + ((h0,) if lado == "bottom" else ())) or h <= 0:
        return None
    if n == 0 or t <= 0:
        return n
    por_grosor = math.ceil(t / h - 1e-6) if lado == "top" else 1 + max(0, math.ceil((t - h0) / h - 1e-6))
    return max(n, por_grosor)


ORIGEN = ("what was applied to the part: the header of the sliced G-code (CONFIG_BLOCK, the global settings) with "
          "whatever the object and the plate of the sliced 3MF put on top (Metadata/model_settings.config); for "
          "each field, `fuentes` says which one it comes from")


def _valor(d: dict, campo: str):
    for k in campo.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d
