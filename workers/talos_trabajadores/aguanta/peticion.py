"""Leer y validar lo que recibe el trabajador de «aguanta» (`talos-trabajo/1`): entradas por papel (`conjunto`, una;
`solido`, una o más; `ficha`, cero o más; `medida`, una o más; `impresion`, una o más; `cargas`, una; `simulacion`,
una: el recibo de simula que las sacó; `materiales`, cero o una) con su huella, y los parámetros `coeficiente_min` (> 0) y `paso_seccion_mm` (> 0 y ≤ 5).

Lo que no tiene la forma de la orden (papel o parámetro desconocido, un número fuera de su rango, umbrales en la
petición) no tiene código en el contrato: PeticionMal, sin recibo. Lo demás lo mira la operación y para con su
código."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from .codigos import ORDEN

PAPELES = {"conjunto": (1, 1), "solido": (1, None), "ficha": (0, None), "medida": (1, None),
           "impresion": (1, None), "cargas": (1, 1), "simulacion": (1, 1), "materiales": (0, 1)}
PARAMETROS = {"coeficiente_min": (0.0, None), "paso_seccion_mm": (0.0, 5.0)}      # (> mínimo, ≤ máximo)


@dataclass
class Peticion:
    conjunto: Entrada
    solidos: list
    fichas: list
    medidas: list
    impresiones: list
    cargas: Entrada
    simulacion: Entrada
    materiales: Entrada | None
    coeficiente_min: float | None
    paso_seccion_mm: float | None
    tension_v: float | None = None     # la del fichero de cargas, para leer el conjunto por el camino de simula


def _numero(nombre: str, v, minimo: float, maximo):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= minimo or (
            maximo is not None and v > maximo):
        rango = f"> {minimo:g}" + ("" if maximo is None else f" and ≤ {maximo:g}")
        raise PeticionMal(f"“{nombre}” has to be a number {rango} (got {v!r:.40})")
    return float(v)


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
                          "accept them: the safety factor goes in the parameter coeficiente_min")
    return Peticion(conjunto=por_papel["conjunto"][0], solidos=por_papel["solido"], fichas=por_papel["ficha"],
                    medidas=por_papel["medida"], impresiones=por_papel["impresion"], cargas=por_papel["cargas"][0],
                    simulacion=por_papel["simulacion"][0], materiales=(por_papel["materiales"] or [None])[0],
                    coeficiente_min=valores["coeficiente_min"], paso_seccion_mm=valores["paso_seccion_mm"])
