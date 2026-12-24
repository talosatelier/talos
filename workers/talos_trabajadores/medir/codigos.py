"""Los códigos de «medir»: la lista cerrada de contracts/commands/measure.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase) y el mensaje con los valores medidos. Las comprobaciones van en
orden y la primera que para, para (operacion.py): nunca aplican dos a la vez."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "measure"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "measured": ("passes", "Measured: {volume} mm³, {mass} g from the slicing, center of mass at {center} mm.", None),
    "measured_without_mass": ("to_review", "Measured: {volume} mm³. No mass: the slicing of the mesh is missing.", None),
    "inconsistent_mass": ("not_evaluable", "The slicing gives {grams} g and the fully solid part would weigh {solid_grams}"
                                         " g at most.",
                         "Run `prints` again with the mesh of this measurement and the right material; if the "
                         "slicing has supports or raft, check that the receipt separates them."),
    "unreadable_solid": ("rejected", "The solid cannot be read: {reason}.",
                        "A STEP or an STL exported in full, with its extension (`.step` or `.stp`, `.stl`)."),
    "unsupported_format": ("rejected", "{path} is neither a STEP nor an STL.",
                            "Export the part to STEP (`.step` or `.stp`) or to STL (`.stl`)."),
    "solid_not_closed": ("rejected", "The {file} does not have a closed solid: {reason}.",
                          "Sew the surfaces in the CAD until there is a solid with volume."),
    "several_solids": ("rejected", "The {file} has {n} solids and a part is just one.",
                       "Join them in the CAD if they are the same part, or one file (STEP or STL) per part."),
    "mesh_of_another_solid": ("rejected", "The mesh is not of this solid: {reason}.",
                             "The mesh that `measure` made for this same STEP, or run it again without `mesh`."),
    "print_receipt_without_mesh": ("rejected", "The print receipt sliced a mesh and `mesh` was not given.",
                            "Pass the mesh that was sliced too, or slice this same STEP with `prints` and give "
                            "only its receipt."),
    "print_receipt_of_another_mesh": ("rejected", "The print receipt sliced another mesh (fingerprint {fingerprint}).",
                                "The `prints` receipt of this same mesh."),
    "invalid_print_receipt": ("rejected", "The print receipt is not valid: {reason}.",
                           "A `prints` receipt whose slicing finished (it has the grams)."),
}

__all__ = ["CODIGOS", "ORDEN", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
