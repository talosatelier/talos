"""Los códigos de «aguanta»: la lista cerrada de contracts/commands/holds.json copiada aquí (el paquete no lee el
repo; una prueba comprueba que es la misma, frase a frase), el orden en que se miran y el mensaje con los valores.

Los de leer el conjunto, las fichas, los sólidos y las medidas son los de `simula` (el mismo camino, los mismos
códigos y la misma frase); después, las cargas, los materiales y las impresiones; al final, el veredicto con el menor
coeficiente."""

from __future__ import annotations

from ..comun.codigos import Parada, frase
from ..simula.codigos import CODIGOS as _SIMULA

ORDEN = "holds"

_DE_SIMULA = ("invalid_assembly", "no_joints", "reference_without_input", "invalid_datasheet", "datasheet_without_actuator",
              "unreadable_solid", "invalid_measure_receipt", "measure_receipt_of_another_solid", "part_without_mass", "incomplete_datasheet")

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "holds": ("passes", "It holds: lowest safety factor {safety_factor} in {where} (minimum {minimum}), with "
                "properties verified with test parts; {parts}.", None),
    "holds_unverified": ("to_review", "By calculation it holds: lowest safety factor {safety_factor} in "
                               "{where} (minimum {minimum}); {parts}; things to review: {n}; the first: "
                               "{first}.", None),
    "connection_does_not_hold": ("fails", "Connection {connection} does not hold because of {mode} in {case}: safety factor "
                         "{safety_factor}, minimum {minimum}. It would hold with {what}. ({parts}.)", None),
    "section_does_not_hold": ("fails", "Part {part} does not hold in {where}: safety factor {safety_factor}, minimum "
                           "{minimum}. It would hold with {what}. ({parts}.)", None),
    "zone_not_calculated": ("to_review", "It is not known whether it holds: {zone}. The lowest safety factor of what "
                          "can be calculated is {safety_factor} in {where} (minimum {minimum}), and it is not the "
                          "safety factor of the part. ({parts}.)", None),
    "unknown_material": ("not_evaluable", "There are no properties for the material {material} of part "
                             "{part}.",
                             "Give a table in `materials` with that material and its source, or print with one "
                             "of the default ones (PLA or PETG)."),
    "result_too_large": ("not_evaluable", "The calculation is done, but its receipt does not fit: it would "
                                "take {takes} KiB and the limit is {limit}. It is complete in {path}, and the "
                                "result is: {result}.",
                                "Read that file, which has every row; or check the robot in pieces, with one "
                                "assembly for each."),
    "loads_of_another_assembly": ("rejected", "The loads file is from another assembly (fingerprint {fingerprint}).",
                                "Run `simulate` again with this assembly and pass its loads."),
    "invalid_loads": ("rejected", "The loads file is not valid: {reason}.",
                         "The `talos-loads/1` file that `simulate` writes, untouched."),
    "invalid_simulate_receipt": ("rejected", "The simulation receipt {path} is not valid: {reason}.",
                            "The receipt of `simulate` exactly as the core publishes it, from a simulation that "
                            "wrote its loads file."),
    "loads_of_another_simulation": ("rejected", "The loads file {path} is not the one written by the simulation "
                              "{simulate_receipt}: its fingerprint is {fingerprint} and the simulation published "
                              "{published}.",
                              "The loads file and the receipt of the same simulation, untouched; if you do not "
                              "have both, run `simulate` again and pass what it writes."),
    "part_without_print_receipt": ("rejected", "Part {part} has no print receipt.",
                            "Run `prints` on its STEP and give its receipt in `print_receipts`."),
    "invalid_print_receipt": ("rejected", "The print receipt {path} is not valid: {reason}.",
                           "The receipt of `prints` exactly as the core publishes it (with `inputs`), of a "
                           "part of the assembly in STEP, one per part."),
    "invalid_materials": ("rejected", "The table of materials is not valid: {reason}.",
                             "A `talos-materials/1` table with each property, its value > 0 and its source."),
    **{k: _SIMULA[k] for k in _DE_SIMULA},
}

# El orden en que se miran. Lo de simula, por su orden (el conjunto solo, sus referencias, las fichas, los sólidos y
# las medidas); después el recibo de simula, el fichero de cargas (forma, conjunto, cotejo y que sea el suyo), la tabla de materiales y las impresiones; al
# final, ya calculado, si el recibo no cabe, y el veredicto.
PRECEDENCIA = ("invalid_assembly", "no_joints", "reference_without_input", "invalid_datasheet", "datasheet_without_actuator",
               "unreadable_solid", "invalid_measure_receipt", "measure_receipt_of_another_solid", "part_without_mass", "incomplete_datasheet",
               "invalid_simulate_receipt", "invalid_loads", "loads_of_another_assembly", "loads_of_another_simulation",
               "invalid_materials", "invalid_print_receipt", "part_without_print_receipt", "unknown_material",
               "result_too_large", "connection_does_not_hold", "section_does_not_hold", "zone_not_calculated", "holds_unverified",
               "holds")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    return frase(CODIGOS[codigo][1], valores)
