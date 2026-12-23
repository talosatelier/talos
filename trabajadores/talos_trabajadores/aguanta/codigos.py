"""Los códigos de «aguanta»: la lista cerrada de contratos/ordenes/aguanta.json copiada aquí (el paquete no lee el
repo; una prueba comprueba que es la misma, frase a frase), el orden en que se miran y el mensaje con los valores.

Los de leer el conjunto, las fichas, los sólidos y las medidas son los de `simula` (el mismo camino, los mismos
códigos y la misma frase); después, las cargas, los materiales y las impresiones; al final, el veredicto con el menor
coeficiente."""

from __future__ import annotations

from ..comun.codigos import Parada, frase
from ..simula.codigos import CODIGOS as _SIMULA

ORDEN = "aguanta"

_DE_SIMULA = ("conjunto_invalido", "sin_juntas", "referencia_sin_entrada", "ficha_invalida", "ficha_sin_actuador",
              "solido_ilegible", "medida_invalida", "medida_de_otro_solido", "pieza_sin_masa", "ficha_incompleta")

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "aguanta": ("pasa", "It holds: lowest safety factor {coeficiente} in {donde} (minimum {minimo}), with "
                "properties verified with test parts; {piezas}.", None),
    "aguanta_sin_contrastar": ("a_mirar", "By calculation it holds: lowest safety factor {coeficiente} in "
                               "{donde} (minimum {minimo}); {piezas}; things to review: {n}; the first: "
                               "{primero}.", None),
    "union_no_aguanta": ("falla", "Connection {union} does not hold because of {modo} in {caso}: safety factor "
                         "{coeficiente}, minimum {minimo}. It would hold with {que}. ({piezas}.)", None),
    "seccion_no_aguanta": ("falla", "Part {pieza} does not hold in {donde}: safety factor {coeficiente}, minimum "
                           "{minimo}. It would hold with {que}. ({piezas}.)", None),
    "zona_sin_calcular": ("a_mirar", "It is not known whether it holds: {zona}. The lowest safety factor of what "
                          "can be calculated is {coeficiente} in {donde} (minimum {minimo}), and it is not the "
                          "safety factor of the part. ({piezas}.)", None),
    "material_desconocido": ("no_evaluable", "There are no properties for the material {material} of part "
                             "{pieza}.",
                             "Give a table in `materiales` with that material and its source, or print with one "
                             "of the default ones (PLA or PETG)."),
    "recibo_demasiado_grande": ("no_evaluable", "The calculation is done, but its receipt does not fit: it would "
                                "take {ocupa} KiB and the limit is {tope}. It is complete in {ruta}, and the "
                                "result is: {resultado}.",
                                "Read that file, which has every row; or check the robot in pieces, with one "
                                "assembly for each."),
    "cargas_de_otro_conjunto": ("rechazado", "The loads file is from another assembly (fingerprint {huella}).",
                                "Run `simula` again with this assembly and pass its loads."),
    "cargas_invalidas": ("rechazado", "The loads file is not valid: {motivo}.",
                         "The `talos-cargas/1` file that `simula` writes, untouched."),
    "simulacion_invalida": ("rechazado", "The simulation receipt {ruta} is not valid: {motivo}.",
                            "The receipt of `simula` exactly as the core publishes it, from a simulation that "
                            "wrote its loads file."),
    "cargas_de_otra_simula": ("rechazado", "The loads file {ruta} is not the one written by the simulation "
                              "{simulacion}: its fingerprint is {huella} and the simulation published "
                              "{publicada}.",
                              "The loads file and the receipt of the same simulation, untouched; if you do not "
                              "have both, run `simula` again and pass what it writes."),
    "pieza_sin_impresion": ("rechazado", "Part {pieza} has no print receipt.",
                            "Run `se_imprime` on its STEP and give its receipt in `impresiones`."),
    "impresion_invalida": ("rechazado", "The print receipt {ruta} is not valid: {motivo}.",
                           "The receipt of `se_imprime` exactly as the core publishes it (with `entradas`), of a "
                           "part of the assembly in STEP, one per part."),
    "materiales_invalidos": ("rechazado", "The table of materials is not valid: {motivo}.",
                             "A `talos-materiales/1` table with each property, its value > 0 and its source."),
    **{k: _SIMULA[k] for k in _DE_SIMULA},
}

# El orden en que se miran. Lo de simula, por su orden (el conjunto solo, sus referencias, las fichas, los sólidos y
# las medidas); después el recibo de simula, el fichero de cargas (forma, conjunto, cotejo y que sea el suyo), la tabla de materiales y las impresiones; al
# final, ya calculado, si el recibo no cabe, y el veredicto.
PRECEDENCIA = ("conjunto_invalido", "sin_juntas", "referencia_sin_entrada", "ficha_invalida", "ficha_sin_actuador",
               "solido_ilegible", "medida_invalida", "medida_de_otro_solido", "pieza_sin_masa", "ficha_incompleta",
               "simulacion_invalida", "cargas_invalidas", "cargas_de_otro_conjunto", "cargas_de_otra_simula",
               "materiales_invalidos", "impresion_invalida", "pieza_sin_impresion", "material_desconocido",
               "recibo_demasiado_grande", "union_no_aguanta", "seccion_no_aguanta", "zona_sin_calcular", "aguanta_sin_contrastar",
               "aguanta")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    return frase(CODIGOS[codigo][1], valores)
