"""Los códigos de «encaja»: la lista cerrada de contracts/commands/fits.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando aplican varios y el mensaje con
los valores medidos. Los rechazos y `incomplete_datasheet` paran antes de medir; las fallas no paran: se mide todo y gana la
primera de PRECEDENCIA que aplique (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "fits"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "fits": ("passes", "It fits: no collisions as assembled or when turning; free assembly steps: {n_steps}; "
               "clearances met: {n_clearances}.", None),
    "fits_with_items_to_review": ("to_review", "It fits, with things to review: {n}. The first: {first}.", None),
    "collision_when_assembled": ("fails", "Collision as assembled: {a} with {b}, {volume} mm³ in common.", None),
    "collision_when_turning": ("fails", "Collision when turning {joint}: {a} with {b} at {angle}°. Free from {from}° to "
                        "{until}°.", None),
    "cannot_be_assembled": ("fails", "It cannot be assembled in the declared order: at step {step}, {reason}.", None),
    "not_enough_clearance": ("fails", "Clearance {name} measures {measurement} mm ({where}) and its minimum is {minimum} "
                             "mm.", None),
    "zone_invaded": ("fails", "{body} takes up zone {zone} of {component} ({purpose}): {volume} mm³ {where}.",
                      "Move the part away from that zone, or open a window in the part. Do not remove the zone from "
                      "the datasheet: it is what the component needs free."),
    "misaligned_connection": ("fails", "Screw {connection} does not line up with its hole: {reason}.", None),
    "screw_does_not_clamp": ("fails", "Screw {connection} does not hold {part}: {reason}.", None),
    "screw_does_not_go_in": ("fails", "Screw {connection} ({designation}) does not fit: {reason}.", None),
    "assembly_steps_not_declared": ("not_evaluable", "No collisions as assembled or when turning, but the assembly does not "
                             "declare how it is put together.",
                             "Add `assembly_steps` to the assembly: one step for each body and each group of screws, with "
                             "its direction and its travel."),
    "incomplete_datasheet": ("not_evaluable", "The datasheet of {component} is missing a value this command needs: "
                         "{datum}.",
                         "Fill in that value in the datasheet with its source, or measure it on the component and "
                         "note it down as “measured”."),
    "mesh_not_evaluable": ("not_evaluable", "The mesh engine could not measure {bodies} while checking {step}: "
                           "{reason}.",
                           "Run `measure` on the STL parts it names: if any of them is not a solid, fix it; if they "
                           "all are, it is a fault of TALOS with that geometry: keep this receipt and report it. "
                           "What was measured before that step is in `data`."),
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

# Cuál gana cuando aplican varios: los rechazos en el orden en que se leen, la ficha incompleta (para antes de medir),
# las fallas de la más grave a la menos, y después lo que no es falla. Un choque al girar va antes que una holgura
# corta: si hay holgura declarada entre los dos cuerpos que chocan, la holgura mide 0 y, al revés, el choque no
# saldría nunca. Una zona invadida va detrás de los choques (un choque es más grave: no se puede ni montar) y delante
# de la holgura corta: lo que ocupa la zona de un conector o de un cable impide usar el componente. Si el motor de
# malla no puede medir (mesh_not_evaluable), la orden se para en ese paso: va con lo que para antes de dar veredicto.
PRECEDENCIA = ("invalid_assembly", "reference_without_input", "invalid_datasheet", "unreadable_solid", "incomplete_datasheet",
               "mesh_not_evaluable", "collision_when_assembled", "misaligned_connection", "screw_does_not_clamp",
               "screw_does_not_go_in", "collision_when_turning", "zone_invaded", "not_enough_clearance",
               "cannot_be_assembled", "assembly_steps_not_declared", "fits_with_items_to_review", "fits")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
