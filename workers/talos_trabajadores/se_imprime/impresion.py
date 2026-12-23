"""`datos.impresion` (C7, A): los ajustes que mandan en la masa y en la resistencia de la pieza impresa, tal como se
aplicaron a la pieza: el bloque CONFIG_BLOCK del G-code («; clave = valor», los globales) con lo que el objeto y la
placa del 3MF laminado anulan (C7-R: un objeto con wall_loops 6 deja la cabecera en 2). Cada campo dice en `claves` de
qué clave sale y en `fuentes` de dónde; lo que no está va a null y a `faltan`.

Formas medidas con Bambu Studio 02.08.02.61 (29-11-2026): con varios filamentos, los números van separados por «,» y los
textos por «;» (entre comillas los nombres de perfil); los anchos de línea pueden ir en mm o en % de la boquilla."""

from __future__ import annotations

from ..gcode_fino.lectura import _mm

ORIENTACION = "as in the part file: +Z up"        # fixed value of the contract (const)
# curr_bed_type → clave de la temperatura de esa cama (Bambu Studio 02.08)
CAMAS = {"Cool Plate": "cool_plate_temp", "Engineering Plate": "eng_plate_temp", "High Temp Plate": "hot_plate_temp",
         "Textured PEI Plate": "textured_plate_temp", "Supertack Plate": "supertack_plate_temp",
         "Textured Cool Plate": "textured_cool_plate_temp"}
ANCHOS = {"general": "line_width", "first_layer": "initial_layer_line_width",
          "outer_wall": "outer_wall_line_width", "inner_wall": "inner_wall_line_width",
          "infill": "sparse_infill_line_width", "solid_infill": "internal_solid_infill_line_width",
          "top_surface": "top_surface_line_width", "support": "support_line_width"}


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
    del 3MF laminado ponen por encima (gcode_fino.lectura.ajustes_de_la_pieza), y `pieza` = su {"sources",
    "doubtful"}. Cada campo dice en `fuentes` de dónde sale («cabecera», «objeto» o «placa»); el de una clave sin
    resolver va a null, a `faltan` y a `sin_resolver` con el motivo."""
    pieza = pieza or {"sources": {}, "doubtful": {}}
    boq = _mm(cab, "nozzle_diameter", None)
    claves: dict = {}

    def de(campo: str, clave: str, valor):
        claves[campo] = clave
        return valor

    cama = _texto(cab.get("curr_bed_type"))
    cama_clave = CAMAS.get(cama) if isinstance(cama, str) else None
    anchos = {}
    for nombre, clave in ANCHOS.items():
        anchos[nombre] = de(f"line_width_mm.{nombre}", clave, _mm(cab, clave, boq))
    out = {
        "material": {
            "type": de("material.type", "filament_type", _texto(cab.get("filament_type"))),
            "profile": de("material.profile", "filament_settings_id", _texto(cab.get("filament_settings_id"))),
            "density_g_cm3": de("material.density_g_cm3", "filament_density",
                                 _numero(cab.get("filament_density"))),
            "diameter_mm": de("material.diameter_mm", "filament_diameter", _numero(cab.get("filament_diameter"))),
        },
        "nozzle_mm": de("nozzle_mm", "nozzle_diameter", _numero(cab.get("nozzle_diameter"))),
        "layer_height_mm": de("layer_height_mm", "layer_height", _numero(cab.get("layer_height"))),
        "first_layer_height_mm": de("first_layer_height_mm", "initial_layer_print_height",
                                     _numero(cab.get("initial_layer_print_height"))),
        "line_width_mm": anchos,
        "perimeters": de("perimeters", "wall_loops", _numero(cab.get("wall_loops"), entero=True)),
        "infill_pct": de("infill_pct", "sparse_infill_density", _numero(cab.get("sparse_infill_density"))),
        "infill_pattern": de("infill_pattern", "sparse_infill_pattern", _texto(cab.get("sparse_infill_pattern"))),
        "top_solid_layers": de("top_solid_layers", "top_shell_layers", _macizas(cab, "top")),
        "bottom_solid_layers": de("bottom_solid_layers", "bottom_shell_layers", _macizas(cab, "bottom")),
        "min_top_solid_thickness_mm": de("min_top_solid_thickness_mm", "top_shell_thickness",
                                          _numero(cab.get("top_shell_thickness"))),
        "min_bottom_solid_thickness_mm": de("min_bottom_solid_thickness_mm", "bottom_shell_thickness",
                                         _numero(cab.get("bottom_shell_thickness"))),
        "vase_mode": de("vase_mode", "spiral_mode", _si(cab.get("spiral_mode"))),
        "supports": {
            "enabled": de("supports.enabled", "enable_support", _si(cab.get("enable_support"))),
            "type": de("supports.type", "support_type", _texto(cab.get("support_type"))),
            "from_bed_only": de("supports.from_bed_only", "support_on_build_plate_only",
                                     _si(cab.get("support_on_build_plate_only"))),
        },
        "brim": {"type": de("brim.type", "brim_type", _texto(cab.get("brim_type"))),
                  "width_mm": de("brim.width_mm", "brim_width", _numero(cab.get("brim_width")))},
        "raft": {"layers": de("raft.layers", "raft_layers", _numero(cab.get("raft_layers"), entero=True))},
        "nozzle_temperature_c": de("nozzle_temperature_c", "nozzle_temperature",
                                     _numero(cab.get("nozzle_temperature"))),
        "first_layer_nozzle_temperature_c": de("first_layer_nozzle_temperature_c",
                                                  "nozzle_temperature_initial_layer",
                                                  _numero(cab.get("nozzle_temperature_initial_layer"))),
        "bed": de("bed", "curr_bed_type", cama),
        "bed_temperature_c": de("bed_temperature_c", cama_clave or "curr_bed_type → <bed>_temp",
                                 _numero(cab.get(cama_clave)) if cama_clave else None),
        "orientation": ORIENTACION,
    }
    fuentes = {c: pieza["sources"].get(k, "header") for c, k in claves.items()}
    sin_resolver = {c: pieza["doubtful"][k] for c, k in claves.items() if k in pieza["doubtful"]}
    for c, otras in DERIVADOS_DE.items():         # un campo calculado sin resolver si lo está una de sus claves
        k = next((k for k in otras if k in pieza["doubtful"]), None)
        if k and c not in sin_resolver:
            sin_resolver[c] = pieza["doubtful"][k]
            out[c] = None
    faltan = sorted(c for c in claves if _valor(out, c) is None)
    return {**out, "origin": ORIGEN, "keys": claves, "derived": DERIVADOS, "sources": fuentes,
            "unresolved": sin_resolver, "missing": faltan}


# Capas macizas como las pone Bambu Studio 02.08.02.61 (medido el 30-11-2026 contando en el G-code las capas macizas
# seguidas desde el techo y el suelo de un bloque, puentes incluidos: 0,08 / 1,0 → 13 arriba; 0,12 / 0,7 → 6; suelo de
# 1,0 con primera capa 0,2 y 0,08 → 11; con 0 capas no pone ninguna aunque el grosor sea 1 o 2)
DERIVADOS = {
    "top_solid_layers": "0 if top_shell_layers is 0; otherwise, max(top_shell_layers, ⌈top_shell_thickness / "
                            "layer_height⌉): the ones the slicer puts in, not just the setting",
    "bottom_solid_layers": "0 if bottom_shell_layers is 0; otherwise, max(bottom_shell_layers, 1 + "
                           "⌈(bottom_shell_thickness − initial_layer_print_height) / layer_height⌉): the ones the "
                           "slicer puts in, not just the setting",
}
DERIVADOS_DE = {"top_solid_layers": ("top_shell_thickness", "layer_height"),
                "bottom_solid_layers": ("bottom_shell_thickness", "layer_height", "initial_layer_print_height")}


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
          "each field, `sources` says which one it comes from")


def _valor(d: dict, campo: str):
    for k in campo.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d
