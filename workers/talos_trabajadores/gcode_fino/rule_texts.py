"""The texts of the rules, in English, for whoever reads them.

`proceso.py` keeps `parametro`, `unidad` and `origen` in Spanish because they are data: the first two enter the
fingerprint of the process, and the origin of every saved proceso.json is compared with the default one to tell whether
a value was edited by hand. Nothing stored changes: these functions only translate what is shown. A text that is not
one of ours (an origin somebody wrote in their proceso.json) is shown as it is."""

from __future__ import annotations

PARAMETERS = {
    "ancho de línea": "line width", "ancho de la pared exterior": "outer wall width",
    "ancho mínimo de cordón completo": "minimum width of a full bead", "diámetro de boquilla": "nozzle diameter",
    "alto de capa": "layer height", "resolución del contorno": "contour resolution",
    "compensación de pata de elefante": "elephant foot compensation",
    "compensación xy del contorno": "xy compensation of the contour",
    "compensación xy de agujeros": "xy compensation of holes", "radio de cierre al cortar": "slice closing radius",
}

UNITS = {
    "cordones": "beads", "× pared_min_lineas × ancho de línea": "× pared_min_lineas × line width",
    "× diámetro de boquilla": "× nozzle diameter", "sí/no": "yes/no", "perímetros": "perimeters",
    "anchos de línea": "line widths", "anchos de línea × altos de capa": "line widths × layer heights",
    "anchos de cordón mínimo": "minimum bead widths", "altos de capa": "layer heights",
    "× (1 − π/4) × (ancho de línea / 2)²": "× (1 − π/4) × (line width / 2)²", "capas": "layers",
    "fracción": "fraction", "nivel": "level",
}

# The state of a fine gap (`detalle.estado`)
STATES = {"abierto": "open", "soldado": "fused", "soldado_parcial": "partly fused"}

# Phrases the origins are made of (each one is replaced whole)
ORIGINS = {
    " (no está en la cabecera)": " (not in the header)",
    "regla de Ale 24-11-2026: todo detalle < 3 anchos de línea y todo hueco < 0,4 mm":
        "house rule 24-11-2026: every detail < 3 line widths and every gap < 0.4 mm",
    " (paredes: perímetros completos que cruzan cada transversal)":
        " (paredes: full perimeters that cross each cross line)",
    "regla de Ale 24-11-2026 (huecos < 0,3 mm no se imprimen como en el CAD); nivel propuesto por Claude 28-11-2026, "
    "sin confirmar por Ale":
        "house rule 24-11-2026 (gaps < 0.3 mm do not print like in the CAD); level proposed by Claude "
        "28-11-2026, not confirmed by the owner",
    "propuesta de Claude 27-11-2026, sin confirmar por Ale": "Claude's proposal 27-11-2026, not confirmed by the owner",
    "propuesta de Claude 28-11-2026, sin confirmar por Ale": "Claude's proposal 28-11-2026, not confirmed by the owner",
    "decisión de gcode_fino (ronda 1)": "gcode_fino decision (round 1)",
    ": 2 × 3 × 0,42 = 2,52 mm": ": 2 × 3 × 0.42 = 2.52 mm",
    ": media boquilla": ": half a nozzle",
    "pendiente de Ale (R2.7); por defecto lo conservador: no cuenta":
        "pending from the owner (R2.7); by default the conservative one: it does not count",
    " (encargo: falla = pared con menos de 2 perímetros)":
        " (brief: falla = wall with fewer than 2 perimeters)",
    "medido el 26–28-11-2026 en una pieza real grande": "measured on 26–28-11-2026 on a large real part",
    " (casi todos sus trozos sin extruir, muescas y puntas, quedan por debajo)":
        " (almost all of its patches not extruded, notches and tips, are below it)",
    " (los trozos estrechos quedan por debajo); la capa corrida 0,15 de la prueba G deja tiras de 0,088 × 1,01 mm²":
        " (the narrow patches are below it); the layer shifted 0.15 of test G leaves strips of 0.088 × 1.01 mm²",
    ": los rasgos de punta están solos en su capa": ": the tip features are alone in their layer",
    "pendiente de recalibrar con probetas": "still to be recalibrated with test parts",
    ": pérdida de una esquina recta con el radio del cordón, k = 1,5; por encima y en 2 o más capas es un rasgo del CAD "
    "que no se imprime (regla de Ale 24-11: biseles, puntas y huecos < 0,3 mm no se imprimen como en el CAD) → "
    "nivel_detalle":
        ": loss of a right-angle corner with the radius of the bead, k = 1.5; above it and in 2 or more layers it is a "
        "feature of the CAD that does not print (house rule 24-11: bevels, tips and gaps < 0.3 mm do not print "
        "like in the CAD) → nivel_detalle",
    ": un rasgo que sale en capas alternas sigue siendo el mismo rasgo":
        ": a feature that shows up in alternate layers is still the same feature",
    "(ronda 5b; el encargo proponía 0,95)": "(round 5b; the brief proposed 0.95)",
    "(ronda 5b)": "(round 5b)",
    ", con la banda de contorno": ", with the contour band",
    ": la misma zona en planta que ya usa la agrupación (gcode_fino.agrupar, 2 mm)":
        ": the same zone in plan that the grouping already uses (gcode_fino.agrupar, 2 mm)",
    ": dos rasgos a menos de un cordón no se imprimen por separado":
        ": two features less than one bead apart do not print separately",
}
_BY_LENGTH = sorted(ORIGINS, key=len, reverse=True)


def parameter_text(parametro: str) -> str:
    return PARAMETERS.get(parametro, parametro)


def unit_text(unidad):
    return UNITS.get(unidad, unidad) if isinstance(unidad, str) else unidad


def origin_text(origen) -> str:
    """The origin of a rule, or of a threshold that quotes it, in English."""
    out = str(origen)
    for phrase in _BY_LENGTH:
        out = out.replace(phrase, ORIGINS[phrase])
    return out
