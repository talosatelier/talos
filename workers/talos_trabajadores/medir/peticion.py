"""Leer y validar lo que recibe el trabajador de «medir» (`talos-job/1`): entradas por papel (`solido`, una;
`malla` e `impresion`, cero o una) con su huella, y el parámetro `mesh_tolerance_mm`.

Lo que no tiene la forma de la orden (papel o parámetro desconocido, una tolerancia que no es un número > 0, umbrales
en la petición: la tolerancia va en `mesh_tolerance_mm`; una tolerancia con una pieza en STL, que ya es su malla) no
tiene código en el contrato: PeticionMal, sin recibo.
Lo demás (STEP que no lo es, `impresion` sin `malla`…) lo mira la operación y para con su código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"solid": (1, 1), "mesh": (0, 1), "print_receipt": (0, 1)}      # (mínimo, máximo)
PARAMETROS = ("mesh_tolerance_mm",)


@dataclass
class Peticion:
    solido: Entrada
    malla: Entrada | None
    impresion: Entrada | None
    tolerancia: float | None          # la pedida, o None (la de serie de la orden)


def leer(trabajo: dict, carpeta_base) -> Peticion:
    por_papel, umbrales, parametros = entradas_por_papel(trabajo, carpeta_base, ORDEN, PAPELES)
    desconocidos = sorted(set(parametros) - set(PARAMETROS))
    if desconocidos:
        raise PeticionMal(f"unknown parameters: {', '.join(desconocidos)} (the command takes {', '.join(PARAMETROS)})")
    tol = parametros.get("mesh_tolerance_mm")
    if tol is not None and (isinstance(tol, bool) or not isinstance(tol, (int, float)) or not math.isfinite(tol)
                            or tol <= 0):
        raise PeticionMal(f"`mesh_tolerance_mm` has to be a number > 0 (got {tol!r:.40})")
    if umbrales:
        raise PeticionMal("the request has thresholds (" + ", ".join(sorted(umbrales)) + "); this command does not "
                          "take them: the mesh tolerance goes in the parameter mesh_tolerance_mm")
    if tol is not None and por_papel["solid"][0].ruta.lower().endswith(".stl"):
        raise PeticionMal("with a part given as an STL the mesh is the part itself: `mesh_tolerance_mm` is not "
                          "used (remove it from the request)")
    return Peticion(solido=por_papel["solid"][0], malla=(por_papel["mesh"] or [None])[0],
                    impresion=(por_papel["print_receipt"] or [None])[0],
                    tolerancia=None if tol is None else float(tol))
