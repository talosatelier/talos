"""Constantes del análisis: tipos de línea de Bambu Studio y valores internos del método (no son umbrales de una
regla; van al recibo en «metodo»)."""

from __future__ import annotations

VERSION_ORIGEN = "gcode_fino 2.5.0"

# Las seis comprobaciones, en el orden del recibo
REGLAS = ("paredes", "huecos", "detalle", "detalle_z", "sobra", "anchos")

# Tipos de línea de Bambu Studio 02.08 (`; FEATURE:`); cualquier otro nombre → no evaluable
TIPOS_CONOCIDOS = {
    "Outer wall", "Inner wall", "Overhang wall", "Sparse infill", "Internal solid infill", "Solid infill",
    "Top surface", "Bottom surface", "Ironing", "Bridge", "Internal Bridge", "Gap infill", "Skirt", "Brim",
    "Support", "Support interface", "Support transition", "Prime tower", "Wipe tower", "Custom",
    "Floating vertical shell", "Multiple", "Mixed", "Undefined",
}
SOPORTE = {"Support", "Support interface", "Support transition"}
NO_PIEZA = SOPORTE | {"Custom", "Prime tower", "Wipe tower", "Skirt", "Brim", "Ironing", "Undefined"}
NO_SOLDADURA = {"Custom", "Prime tower", "Wipe tower", "Ironing"}
NO_ANCHO = {"Custom"}

PASO_BORDE = 0.1            # mm: puntos del contorno para el eje medio de las paredes
ANGULO_OPUESTO = 135.0      # °: dos puntos del borde están «enfrentados» si se ven desde el eje con ≥ este ángulo
DEDUP_CRUCE = 0.03          # mm: dos cruces más cerca que esto en una transversal son el mismo cordón
ANGULO_ENFRENTADO = 150.0   # °: dos paredes del CAD «enfrentadas» a través de un hueco (a ≤ 30° de paralelas): hueco
ANGULO_CUNA = 125.0         # °: a ≤ 55°, hueco solo si la punta está abierta (las paredes no se juntan en un vértice:
                            # cuña de 48° y 0,05 en la punta); cerrada = relleno de esquina (los rincones de 45° de una
                            # pieza real grande daban cientos de «huecos» falsos)
AREA_MIN = 1e-4             # mm²: por debajo, ruido numérico
EPS_Z = 0.005               # mm: cortes de detalle_z a esto del suelo y del techo de la capa (≤ h/10)
TOL_MALLA = 0.01            # mm: STL frente a la malla del 3MF
TOL_VOLUMEN = 1e-3          # fracción: volumen y área del STL frente a la malla del 3MF (otra teselación del mismo CAD
                            # queda un orden de magnitud por debajo; una ranura interior de otra versión, por encima)
TROZO_CERCANO = 4000        # puntos por llamada a closest_point (memoria acotada con triángulos largos)
COBERTURA_CERCA = 0.3       # mm: lo que falta (cobertura) se mide en los trozos sin plástico a menos de esto del hallazgo:
                            # no cuenta una esquina ajena de la ventana

INICIO_OBJ = "; start printing object, unique label id:"
FIN_OBJ = "; stop printing object, unique label id:"
SEP_OBJ = "@obj:"
