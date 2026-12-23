"""Los códigos de «medir»: la lista cerrada de contratos/ordenes/medir.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase) y el mensaje con los valores medidos. Las comprobaciones van en
orden y la primera que para, para (operacion.py): nunca aplican dos a la vez."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "medir"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "medido": ("pasa", "Measured: {volumen} mm³, {masa} g from the slicing, center of mass at {centro} mm.", None),
    "medido_sin_masa": ("a_mirar", "Measured: {volumen} mm³. No mass: the slicing of the mesh is missing.", None),
    "masa_incoherente": ("no_evaluable", "The slicing gives {gramos} g and the fully solid part would weigh {macizo}"
                                         " g at most.",
                         "Run `se_imprime` again with the mesh of this measurement and the right material; if the "
                         "slicing has supports or raft, check that the receipt separates them."),
    "solido_ilegible": ("rechazado", "The solid cannot be read: {motivo}.",
                        "A STEP or an STL exported in full, with its extension (`.step` or `.stp`, `.stl`)."),
    "formato_no_admitido": ("rechazado", "{ruta} is neither a STEP nor an STL.",
                            "Export the part to STEP (`.step` or `.stp`) or to STL (`.stl`)."),
    "solido_no_cerrado": ("rechazado", "The {fichero} does not have a closed solid: {motivo}.",
                          "Sew the surfaces in the CAD until there is a solid with volume."),
    "varios_solidos": ("rechazado", "The {fichero} has {n} solids and a part is just one.",
                       "Join them in the CAD if they are the same part, or one file (STEP or STL) per part."),
    "malla_de_otro_solido": ("rechazado", "The mesh is not of this solid: {motivo}.",
                             "The mesh that `medir` made for this same STEP, or run it again without `malla`."),
    "impresion_sin_malla": ("rechazado", "The print receipt sliced a mesh and `malla` was not given.",
                            "Pass the mesh that was sliced too, or slice this same STEP with `se_imprime` and give "
                            "only its receipt."),
    "impresion_de_otra_malla": ("rechazado", "The print receipt sliced another mesh (fingerprint {huella}).",
                                "The `se_imprime` receipt of this same mesh."),
    "impresion_invalida": ("rechazado", "The print receipt is not valid: {motivo}.",
                           "A `se_imprime` receipt whose slicing finished (it has the grams)."),
}

__all__ = ["CODIGOS", "ORDEN", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
