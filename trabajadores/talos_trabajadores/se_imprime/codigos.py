"""Los códigos de «se_imprime»: la lista cerrada de contratos/ordenes/se_imprime.json copiada aquí sin los retirados
(el paquete no lee el repo; una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando
aplican varios y el mensaje con los valores medidos."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "se_imprime"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "listo": ("pasa", "It prints: {capas} layers, {gramos} g, {tiempo}. No findings.", None),
    "listo_con_a_mirar": ("a_mirar", "It prints, with {n} findings to review.", None),
    "ajustes_sin_causa": ("a_mirar", "Sliced, but {n} settings of the G-code differ from the project with no known "
                                     "cause.", None),
    "fallas_en_gcode": ("falla", "It does not print as it is: {n_zonas} zones with failures. The worst: {peor}.", None),
    "regla_relajada_sin_aceptar": ("falla", "The rules {reglas} are relaxed compared with the default ones and "
                                            "nobody has accepted it.", None),
    "pieza_no_cabe": ("falla", "The part does not fit on the project's bed.", None),
    "pieza_no_apoya": ("falla", "The part does not rest on the bed: {motivo}.", None),
    "sin_capas": ("falla", "The slicer produces no layers for the part: {motivo}.", None),
    "ajuste_no_llego": ("falla", "Sliced, but {n} settings of the project did not reach the G-code.", None),
    "falta_tapa": ("falla", "The solid layer is missing on {n} faces of the part (the worst: {peor}): it is sliced "
                            "open, not like the solid of the CAD.", None),
    "relleno_vacio": ("a_mirar", "It prints, but it is empty inside in {n} of {de} layers: it does not spread the "
                                 "mass or hold like the solid of the CAD.", None),
    "parte_sobre_soporte": ("a_mirar", "It prints, but {partes} sits entirely on support: it rests neither on the "
                                       "bed nor on another piece; check that the support holds it and that it can be"
                                       " removed.", None),
    "parcial_con_fallas": ("falla", "Only a portion was checked and there are already {n_zonas} zones with failures.", None),
    "parcial_sin_fallas": ("no_evaluable", "Only a portion was checked, with no failures in it.",
                           "Run it again without `capas` to check the whole part."),
    "comprobacion_sin_mirar": ("no_evaluable", "Could not be checked: {que}.",
                               "Slice with a project whose G-code has the data missing from the header."),
    "tipo_de_linea_desconocido": ("no_evaluable", "The G-code has a line type that the command does not know: "
                                                  "{tipo}.",
                                  "Use a supported version of the slicer, or a version of the command that knows "
                                  "that type."),
    "laminado_fallido": ("no_evaluable", "The slicer did not finish: {motivo}.",
                         "Open the slicing log in the detail folder."),
    "aviso_del_laminador": ("no_evaluable", "The slicer warns about something this command does not check: {avisos}.",
                            "Fix what the warning says (for example, rest the part on the bed or turn on supports in"
                            " the project) and run it again; the command does not check overhangs or regions in mid-"
                            "air."),
    "proyecto_invalido": ("rechazado", "The project cannot be read: {motivo}.",
                          "A complete project 3MF saved by the slicer."),
    "proyecto_no_admitido": ("rechazado", "The project is not of a supported type: {motivo}.",
                             "A project of one of the types that `explicar` lists."),
    "formato_no_admitido": ("rechazado", "The part {ruta} is neither an STL nor a STEP.",
                            "Export the part to STEP (one solid) or to STL."),
    "solido_no_valido": ("rechazado", "The part {ruta} is not a valid STEP solid: {motivo}.",
                         "A STEP with a single closed solid per file; `medir` says what is wrong with this one."),
    "reglas_invalidas": ("rechazado", "The rules are not valid: {motivo}.",
                         "A rules file with known names and consistent values (`explicar` lists them)."),
    "ajuste_desconocido": ("rechazado", "The setting {clave} does not exist in the slicer.",
                           "A setting key that exists in the project."),
    "cambio_invalido": ("rechazado", "The change {clave} = {valor} is not valid.",
                        "A value of the type and range that setting accepts."),
    "capas_invalidas": ("rechazado", "The requested layers are not valid: {motivo}.",
                        "`capas` as [from, to] with from ≤ to, or without `capas` to check the whole part."),
    "aceptados_invalido": ("rechazado", "The file of accepted findings cannot be read: {motivo}.",
                           "A file of accepted findings written by the accept command."),
}

# Cuando aplican varios gana el primero de esta lista. Primero el veredicto peor: rechazado (la petición no vale y no
# se mira nada), falla (un «no se imprime» medido decide aunque falte mirar algo, como en parcial_con_fallas),
# no_evaluable, a_mirar y pasa. Dentro de un veredicto, el más específico: lo que hay en la pieza antes que lo que pasó
# con las reglas o el laminador. Los rechazos salen de uno en uno, en el orden en que se comprueban (operacion.py), así
# que entre ellos nunca concurren dos; tampoco pieza_no_cabe, pieza_no_apoya y sin_capas, que paran antes de mirar. En
# no_evaluable, aviso_del_laminador va antes que lo que la orden no pudo leer (tipo_de_linea_desconocido,
# comprobacion_sin_mirar) y que parcial_sin_fallas: es el único que habla de la pieza (un voladizo, una parte en el
# aire) y se arregla en ella o en el proyecto. falta_tapa (C7) va detrás de ajuste_no_llego: un ajuste que no llegó
# (el modo jarrón, por ejemplo) es la causa de la tapa que falta, y es lo que hay que arreglar primero. En a_mirar,
# relleno_vacio va delante de listo_con_a_mirar: habla de toda la pieza y de lo que aguanta, no de un rasgo. Lo que
# no gana se sigue viendo en `datos`.
PRECEDENCIA = (
    "formato_no_admitido", "solido_no_valido", "reglas_invalidas", "aceptados_invalido", "proyecto_invalido",
    "proyecto_no_admitido", "ajuste_desconocido", "cambio_invalido", "capas_invalidas",
    "pieza_no_cabe", "pieza_no_apoya", "sin_capas", "fallas_en_gcode", "parcial_con_fallas",
    "regla_relajada_sin_aceptar", "ajuste_no_llego", "falta_tapa",
    "laminado_fallido", "aviso_del_laminador", "tipo_de_linea_desconocido", "comprobacion_sin_mirar",
    "parcial_sin_fallas",
    "relleno_vacio", "parte_sobre_soporte", "listo_con_a_mirar", "ajustes_sin_causa",
    "listo",
)


def ganador(aplican: dict) -> str:
    """El código que gana de {código: valores} (PRECEDENCIA)."""
    return next(c for c in PRECEDENCIA if c in aplican)


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
