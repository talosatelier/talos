"""Leer y validar lo que recibe el trabajador de «encaja» (`talos-trabajo/1`): entradas por papel (`conjunto`, una;
`solido`, una o más; `ficha`, cero o más) con su huella, y el parámetro `paso_grados`.

Lo que no tiene la forma de la orden (papel o parámetro desconocido, un paso que no es un número > 0, umbrales en la
petición) no tiene código en el contrato: PeticionMal, sin recibo. Lo demás (el conjunto, lo que nombra, las fichas y
los sólidos) lo mira la operación y para con su código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"conjunto": (1, 1), "solido": (1, None), "ficha": (0, None)}      # (mínimo, máximo)
PARAMETROS = ("paso_grados",)


@dataclass
class Peticion:
    conjunto: Entrada
    solidos: list
    fichas: list
    paso_grados: float | None          # el pedido, o None (el de serie de la orden)


def leer(trabajo: dict, carpeta_base) -> Peticion:
    por_papel, umbrales, parametros = entradas_por_papel(trabajo, carpeta_base, ORDEN, PAPELES)
    desconocidos = sorted(set(parametros) - set(PARAMETROS))
    if desconocidos:
        raise PeticionMal(f"unknown parameters: {', '.join(desconocidos)} (the command accepts "
                          f"{', '.join(PARAMETROS)})")
    paso = parametros.get("paso_grados")
    if paso is not None and (isinstance(paso, bool) or not isinstance(paso, (int, float)) or not math.isfinite(paso)
                             or paso <= 0):
        raise PeticionMal(f"“paso_grados” has to be a number greater than 0 (got {paso!r:.40})")
    if umbrales:
        raise PeticionMal("the request has umbrales (" + ", ".join(sorted(umbrales)) + "); this command does not "
                          "accept them: the step of the sweep goes in the parameter paso_grados")
    return Peticion(conjunto=por_papel["conjunto"][0], solidos=por_papel["solido"], fichas=por_papel["ficha"],
                    paso_grados=None if paso is None else float(paso))
