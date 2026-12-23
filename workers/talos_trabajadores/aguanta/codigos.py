"""Los códigos de «aguanta»: la lista cerrada de contracts/ordenes/aguanta.json copiada aquí (el paquete no lee el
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
    "aguanta": ("pasa", "Aguanta: coeficiente mínimo {coeficiente} en {donde} (mínimo {minimo}), con propiedades "
                        "contrastadas con probeta; {piezas}.", None),
    "aguanta_sin_contrastar": ("a_mirar", "Por cálculo aguanta: coeficiente mínimo {coeficiente} en {donde} (mínimo "
                                          "{minimo}); {piezas}; con {n} cosas a mirar; la primera: {primero}.", None),
    "union_no_aguanta": ("falla", "La unión {union} no aguanta por {modo} en {caso}: coeficiente {coeficiente}, mínimo "
                                  "{minimo}. Aguantaría con {que}. ({piezas}.)", None),
    "seccion_no_aguanta": ("falla", "La pieza {pieza} no aguanta en {donde}: coeficiente {coeficiente}, mínimo "
                                    "{minimo}. Aguantaría con {que}. ({piezas}.)", None),
    "zona_sin_calcular": ("a_mirar", "No se sabe si aguanta: {zona}. El menor de lo que sí se calcula es {coeficiente} en "
                                     "{donde} (mínimo {minimo}), y no es el de la pieza. ({piezas}.)", None),
    "material_desconocido": ("no_evaluable", "No hay propiedades para el material {material} de la pieza {pieza}.",
                             "Dar una tabla en `materiales` con ese material y su fuente, o imprimir con uno de los de "
                             "serie (PLA o PETG)."),
    "recibo_demasiado_grande": ("no_evaluable", "El cálculo está hecho, pero su recibo no cabe: ocuparía {ocupa} KiB y el "
                                                "tope es {tope}. Está entero en {ruta}, y lo que ha salido es: {resultado}.",
                                "Leer ese fichero, que lleva todas las filas; o comprobar el robot por partes, con un "
                                "conjunto para cada una."),
    "cargas_de_otro_conjunto": ("rechazado", "El fichero de cargas es de otro conjunto (huella {huella}).",
                                "Repetir `simula` con este conjunto y pasar sus cargas."),
    "cargas_invalidas": ("rechazado", "El fichero de cargas no vale: {motivo}.",
                         "El fichero `talos-cargas/1` que saca `simula`, sin tocar."),
    "simulacion_invalida": ("rechazado", "El recibo de simulación {ruta} no vale: {motivo}.",
                            "El recibo de `simula` tal como lo publica el núcleo, de una simulación que sacó su "
                            "fichero de cargas."),
    "cargas_de_otra_simula": ("rechazado", "El fichero de cargas {ruta} no es el que sacó la simulación {simulacion}: "
                                           "su huella es {huella} y la simulación publicó {publicada}.",
                              "El fichero de cargas y el recibo de la misma simulación, sin tocar; si no se tienen los "
                              "dos, repetir `simula` y pasar lo que saque."),
    "pieza_sin_impresion": ("rechazado", "La pieza {pieza} no tiene recibo de impresión.",
                            "Pasar su STEP por `se_imprime` y dar su recibo en `impresiones`."),
    "impresion_invalida": ("rechazado", "El recibo de impresión {ruta} no vale: {motivo}.",
                           "El recibo de `se_imprime` tal como lo publica el núcleo (con `entradas`), de una pieza del "
                           "conjunto en STEP, uno por pieza."),
    "materiales_invalidos": ("rechazado", "La tabla de materiales no vale: {motivo}.",
                             "Una tabla `talos-materiales/1` con cada propiedad, su valor > 0 y su fuente."),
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
