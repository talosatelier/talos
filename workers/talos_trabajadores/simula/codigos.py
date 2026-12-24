"""Los códigos de «simula»: la lista cerrada de contracts/commands/simulate.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que se miran y el mensaje con los valores medidos.
Los rechazos, `incomplete_datasheet`, `model_does_not_load` y `mass_mismatch` paran; después gana el primero de PRECEDENCIA
que aplique a la junta más justa (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "simulate"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "enough_torque": ("passes", "MuJoCo loads the model ({mass} g) and each actuator holds its worst pose. The tightest: "
                 "{joint}, with a margin of {margin}×.", None),
    "low_torque_margin": ("to_review", "The motors hold the pose, but {joint} is left with a margin of {margin}× and "
                       "{minimum}× is asked for.", None),
    "enough_torque_unverified": ("to_review", "The motors hold the pose with a margin of {margin}× ({joint}); things not "
                                "verified: {n}; the first: {first}.", None),
    "not_enough_torque": ("fails", "The motor of {joint} cannot hold the pose: the pose takes {torque} N·m at {angle}° and "
                    "the motor gives {stall} N·m at {voltage} V. It would hold it with {what}.", None),
    "mass_mismatch": ("not_evaluable", "The mass of the model ({model} g) is not the sum of the receipts ({receipts} "
                       "g).",
                       "It is a fault of the command, not of the assembly: keep the detail folder and report it."),
    "model_does_not_load": ("not_evaluable", "MuJoCo does not load the model: {reason}.",
                        "Open the MJCF in the detail folder; the message of MuJoCo says which line."),
    "part_without_mass": ("rejected", "Part {part} has no measurement with the mass from the slicing.",
                       "Run `measure`, `prints` and `measure` again with `mesh` and `print_receipt`, and give that "
                       "receipt in `measure_receipts`."),
    "measure_receipt_of_another_solid": ("rejected", "The measurement {path} is not of any solid of the assembly.",
                              "The receipt of `measure` of the same STEP the assembly names."),
    "invalid_measure_receipt": ("rejected", "The measurement {path} is not valid: {reason}.",
                        "The receipt of `measure` exactly as the core publishes it (with `inputs`), of a part of the "
                        "assembly and with its mass from the slicing."),
    "no_joints": ("rejected", "The assembly has no joints: there is nothing to simulate.",
                   "An assembly with at least one joint and its actuator."),
    "datasheet_without_actuator": ("rejected", "The datasheet of {component} gives neither torque nor output axis, and it "
                           "is the actuator of {joint}.",
                           "An actuator datasheet with stall torque by voltage and output axis."),
    "incomplete_datasheet": ("not_evaluable", "The datasheet of {component} is missing a value this command needs: "
                         "{datum}.",
                         "Fill in that value in the datasheet with its source, or measure it on the component and "
                         "note it down as “measured”."),
    "invalid_assembly": ("rejected", "The assembly is not valid: {reason}.",
                          "An assembly that follows `talos-assembly/1`, with unique identifiers and references to "
                          "bodies that exist."),
    "reference_without_input": ("rejected", "The assembly names {path} and that file has not come in as an input.",
                               "Pass that file in `solids`, `datasheets` or the argument it belongs to, with the same "
                               "path the assembly uses."),
    "unreadable_solid": ("rejected", "The solid {path} cannot be read: {reason}.",
                        "A STEP with a single closed solid per part; `measure` says whether it is one."),
    "invalid_datasheet": ("rejected", "The datasheet {path} is not valid: {reason}.",
                       "A datasheet that follows `talos-datasheet/1`."),
}

# El orden en que se miran (los que paran) y, después, el veredicto con la junta más justa. invalid_assembly sale en
# dos sitios: lo que se mira del conjunto solo (forma, base, gravedad, actuador en cada junta) va antes que todo; lo que
# se mira con las fichas (eje del actuador, grupos, árbol, «world») va después de invalid_datasheet y datasheet_without_actuator
# (docstring de operacion.py).
PRECEDENCIA = ("invalid_assembly", "no_joints", "reference_without_input", "invalid_datasheet", "datasheet_without_actuator",
               "unreadable_solid", "invalid_measure_receipt", "measure_receipt_of_another_solid", "part_without_mass", "incomplete_datasheet",
               "model_does_not_load", "mass_mismatch", "not_enough_torque", "low_torque_margin", "enough_torque_unverified",
               "enough_torque")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    return frase(CODIGOS[codigo][1], valores)
