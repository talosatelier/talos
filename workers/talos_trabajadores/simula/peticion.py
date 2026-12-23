"""Leer y validar lo que recibe el trabajador de «simula» (`talos-job/1`): entradas por papel (`conjunto`, una;
`solid`, una o más; `datasheet`, cero o más; `measure_receipt`, una o más) con su huella, y los parámetros.

Lo que no tiene la forma de la orden (papel o parámetro desconocido, un número fuera de su rango, umbrales en la
petición) no tiene código en el contrato: PeticionMal, sin recibo. Lo demás lo mira la operación y para con su
código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"assembly": (1, 1), "solid": (1, None), "datasheet": (0, None), "measure_receipt": (1, None)}
# parámetro → (mínimo, ¿excluido?, ¿entero?[, máximo]); None = sin mínimo
PARAMETROS = {"voltage_v": (0, True, False), "step_deg": (0, True, False, 30), "min_margin": (0, True, False),
              "temperature_c": (None, False, False), "holding_hours": (0, False, False),
              "cycles": (0, False, True)}
USO = ("temperature_c", "holding_hours", "cycles")


@dataclass
class Peticion:
    conjunto: Entrada
    solidos: list
    fichas: list
    medidas: list
    tension_v: float | None
    paso_grados: float | None
    margen_minimo: float | None
    uso: dict                          # temperature_c, holding_hours, ciclos: el valor pedido o None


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
        raise PeticionMal("the request has thresholds (" + ", ".join(sorted(umbrales)) + "); this command does not "
                          "accept them: the margin goes in the parameter min_margin")
    return Peticion(conjunto=por_papel["assembly"][0], solidos=por_papel["solid"], fichas=por_papel["datasheet"],
                    medidas=por_papel["measure_receipt"], tension_v=valores["voltage_v"], paso_grados=valores["step_deg"],
                    margen_minimo=valores["min_margin"], uso={k: valores[k] for k in USO})
