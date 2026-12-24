"""Los códigos de «se_imprime»: la lista cerrada de contracts/commands/prints.json copiada aquí sin los retirados
(el paquete no lee el repo; una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando
aplican varios y el mensaje con los valores medidos."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "prints"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "ready": ("passes", "It prints: {layers} layers, {grams} g, {time}. No findings.", None),
    "ready_with_items_to_review": ("to_review", "It prints, with {n} findings to review.", None),
    "unexplained_settings": ("to_review", "Sliced, but {n} settings of the G-code differ from the project with no known "
                                     "cause.", None),
    "failures_in_gcode": ("fails", "It does not print as it is: {n_zones} zones with failures. The worst: {worst}.", None),
    "relaxed_rule_not_accepted": ("fails", "The rules {rules} are relaxed compared with the default ones and "
                                            "nobody has accepted it.", None),
    "part_larger_than_bed": ("fails", "The part does not fit on the project's bed.", None),
    "part_not_on_bed": ("fails", "The part does not rest on the bed: {reason}.", None),
    "no_layers": ("fails", "The slicer produces no layers for the part: {reason}.", None),
    "setting_not_applied": ("fails", "Sliced, but {n} settings of the project did not reach the G-code.", None),
    "missing_skin": ("fails", "The solid layer is missing on {n} faces of the part (the worst: {worst}): it is sliced "
                            "open, not like the solid of the CAD.", None),
    "empty_infill": ("to_review", "It prints, but it is empty inside in {n} of {total} layers: it does not spread the "
                                 "mass or hold like the solid of the CAD.", None),
    "body_only_on_support": ("to_review", "It prints, but {parts} sits entirely on support: it rests neither on the "
                                       "bed nor on another piece; check that the support holds it and that it can be"
                                       " removed.", None),
    "partial_with_failures": ("fails", "Only a portion was checked and there are already {n_zones} zones with failures.", None),
    "partial_without_failures": ("not_evaluable", "Only a portion was checked, with no failures in it.",
                           "Run it again without `layers` to check the whole part."),
    "check_not_done": ("not_evaluable", "Could not be checked: {what}.",
                               "Slice with a project whose G-code has the data missing from the header."),
    "unknown_line_type": ("not_evaluable", "The G-code has a line type that the command does not know: "
                                                  "{type}.",
                                  "Use a supported version of the slicer, or a version of the command that knows "
                                  "that type."),
    "slicing_failed": ("not_evaluable", "The slicer did not finish: {reason}.",
                         "Open the slicing log in the detail folder."),
    "slicer_warning": ("not_evaluable", "The slicer warns about something this command does not check: {warnings}.",
                            "Fix what the warning says (for example, rest the part on the bed or turn on supports in"
                            " the project) and run it again; the command does not check overhangs or regions in mid-"
                            "air."),
    "invalid_project": ("rejected", "The project cannot be read: {reason}.",
                          "A complete project 3MF saved by the slicer."),
    "unsupported_project": ("rejected", "The project is not of a supported type: {reason}.",
                             "A project of one of the types that `explain` lists."),
    "unsupported_format": ("rejected", "The part {path} is neither an STL nor a STEP.",
                            "Export the part to STEP (one solid) or to STL."),
    "invalid_solid": ("rejected", "The part {path} is not a valid STEP solid: {reason}.",
                         "A STEP with a single closed solid per file; `measure` says what is wrong with this one."),
    "invalid_rules": ("rejected", "The rules are not valid: {reason}.",
                         "A rules file with known names and consistent values (`explain` lists them)."),
    "unknown_setting": ("rejected", "The setting {key} does not exist in the slicer.",
                           "A setting key that exists in the project."),
    "invalid_override": ("rejected", "The change {key} = {value} is not valid.",
                        "A value of the type and range that setting accepts."),
    "invalid_layers": ("rejected", "The requested layers are not valid: {reason}.",
                        "`layers` as [from, to] with from ≤ to, or without `layers` to check the whole part."),
    "invalid_accepted": ("rejected", "The file of accepted findings cannot be read: {reason}.",
                           "A file of accepted findings written by `accept`."),
}

# Cuando aplican varios gana el primero de esta lista. Primero el veredicto peor: rechazado (la petición no vale y no
# se mira nada), falla (un «no se imprime» medido decide aunque falte mirar algo, como en partial_with_failures),
# not_evaluable, to_review y pasa. Dentro de un veredicto, el más específico: lo que hay en la pieza antes que lo que pasó
# con las reglas o el laminador. Los rechazos salen de uno en uno, en el orden en que se comprueban (operacion.py), así
# que entre ellos nunca concurren dos; tampoco part_larger_than_bed, part_not_on_bed y no_layers, que paran antes de mirar. En
# not_evaluable, slicer_warning va antes que lo que la orden no pudo leer (unknown_line_type,
# check_not_done) y que partial_without_failures: es el único que habla de la pieza (un voladizo, una parte en el
# aire) y se arregla en ella o en el proyecto. missing_skin (C7) va detrás de setting_not_applied: un ajuste que no llegó
# (el modo jarrón, por ejemplo) es la causa de la tapa que falta, y es lo que hay que arreglar primero. En to_review,
# empty_infill va delante de ready_with_items_to_review: habla de toda la pieza y de lo que aguanta, no de un rasgo. Lo que
# no gana se sigue viendo en `datos`.
PRECEDENCIA = (
    "unsupported_format", "invalid_solid", "invalid_rules", "invalid_accepted", "invalid_project",
    "unsupported_project", "unknown_setting", "invalid_override", "invalid_layers",
    "part_larger_than_bed", "part_not_on_bed", "no_layers", "failures_in_gcode", "partial_with_failures",
    "relaxed_rule_not_accepted", "setting_not_applied", "missing_skin",
    "slicing_failed", "slicer_warning", "unknown_line_type", "check_not_done",
    "partial_without_failures",
    "empty_infill", "body_only_on_support", "ready_with_items_to_review", "unexplained_settings",
    "ready",
)


def ganador(aplican: dict) -> str:
    """El código que gana de {código: valores} (PRECEDENCIA)."""
    return next(c for c in PRECEDENCIA if c in aplican)


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
