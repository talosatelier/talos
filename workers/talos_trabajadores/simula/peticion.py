"""Leer y validar lo que recibe el trabajador de «simula» (`talos-trabajo/1`): entradas por papel (`conjunto`, una;
`solido`, una o más; `ficha`, cero o más; `medida`, una o más) con su huella, y los parámetros.

Lo que no tiene la forma de la orden (papel o parámetro desconocido, un número fuera de su rango, umbrales en la
petición) no tiene código en el contrato: PeticionMal, sin recibo. Lo demás lo mira la operación y para con su
código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"conjunto": (1, 1), "solido": (1, None), "ficha": (0, None), "medida": (1, None)}
# parámetro → (mínimo, ¿excluido?, ¿entero?[, máximo]); None = sin mínimo
PARAMETROS = {"tension_v": (0, True, False), "paso_grados": (0, True, False, 30), "margen_minimo": (0, True, False),
              "temperatura_c": (None, False, False), "horas_sosteniendo": (0, False, False),
              "ciclos": (0, False, True)}
USO = ("temperatura_c", "horas_sosteniendo", "ciclos")


@dataclass
class Peticion:
    conjunto: Entrada
    solidos: list
    fichas: list
    medidas: list
    tension_v: float | None
    paso_grados: float | None
    margen_minimo: float | None
    uso: dict                          # temperatura_c, horas_sosteniendo, ciclos: el valor pedido o None


def _numero(nombre: str, v, minimo, excluido: bool, entero: bool, maximo=None):
    malo = isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
    if not malo and entero and not (isinstance(v, int) or float(v).is_integer()):
        malo = True
    if not malo and minimo is not None and (v <= minimo if excluido else v < minimo):
        malo = True
    if not malo and maximo is not None and v > maximo:
        malo = True
    if malo:
        rango = "" if minimo is None else f" {'>' if excluido else '≥'} {minimo}"
        rango += "" if maximo is None else f" and ≤ {maximo}"
        raise PeticionMal(f"“{nombre}” has to be {'an integer' if entero else 'a number'}{rango} (got {v!r:.40})")
    return int(v) if entero else float(v)


def leer(trabajo: dict, carpeta_base) -> Peticion:
    por_papel, umbrales, parametros = entradas_por_papel(trabajo, carpeta_base, ORDEN, PAPELES)
    desconocidos = sorted(set(parametros) - set(PARAMETROS))
    if desconocidos:
        raise PeticionMal(f"unknown parameters: {', '.join(desconocidos)} (the command accepts "
                          f"{', '.join(PARAMETROS)})")
    valores = {k: (None if parametros.get(k) is None else _numero(k, parametros[k], *PARAMETROS[k]))
               for k in PARAMETROS}
    if umbrales:
        raise PeticionMal("the request has umbrales (" + ", ".join(sorted(umbrales)) + "); this command does not "
                          "accept them: the margin goes in the parameter margen_minimo")
    return Peticion(conjunto=por_papel["conjunto"][0], solidos=por_papel["solido"], fichas=por_papel["ficha"],
                    medidas=por_papel["medida"], tension_v=valores["tension_v"], paso_grados=valores["paso_grados"],
                    margen_minimo=valores["margen_minimo"], uso={k: valores[k] for k in USO})
