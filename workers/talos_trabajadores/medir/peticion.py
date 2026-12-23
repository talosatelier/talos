"""Leer y validar lo que recibe el trabajador de «medir» (`talos-trabajo/1`): entradas por papel (`solido`, una;
`malla` e `impresion`, cero o una) con su huella, y el parámetro `tolerancia_malla_mm`.

Lo que no tiene la forma de la orden (papel o parámetro desconocido, una tolerancia que no es un número > 0, umbrales
en la petición: la tolerancia va en `tolerancia_malla_mm`; una tolerancia con una pieza en STL, que ya es su malla) no
tiene código en el contrato: PeticionMal, sin recibo.
Lo demás (STEP que no lo es, `impresion` sin `malla`…) lo mira la operación y para con su código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"solido": (1, 1), "malla": (0, 1), "impresion": (0, 1)}      # (mínimo, máximo)
PARAMETROS = ("tolerancia_malla_mm",)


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
        raise PeticionMal(f"parámetros desconocidos: {', '.join(desconocidos)} (la orden admite "
                          f"{', '.join(PARAMETROS)})")
    tol = parametros.get("tolerancia_malla_mm")
    if tol is not None and (isinstance(tol, bool) or not isinstance(tol, (int, float)) or not math.isfinite(tol)
                            or tol <= 0):
        raise PeticionMal(f"«tolerancia_malla_mm» tiene que ser un número > 0 (llegó {tol!r:.40})")
    if umbrales:
        raise PeticionMal("la petición trae umbrales (" + ", ".join(sorted(umbrales)) + "); esta orden no los "
                          "admite: la tolerancia de la malla va en el parámetro tolerancia_malla_mm")
    if tol is not None and por_papel["solido"][0].ruta.lower().endswith(".stl"):
        raise PeticionMal("con una pieza en STL la malla es la propia pieza: «tolerancia_malla_mm» no se usa "
                          "(quitarla de la petición)")
    return Peticion(solido=por_papel["solido"][0], malla=(por_papel["malla"] or [None])[0],
                    impresion=(por_papel["impresion"] or [None])[0],
                    tolerancia=None if tol is None else float(tol))
