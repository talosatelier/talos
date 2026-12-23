"""Los códigos de «simula»: la lista cerrada de contratos/ordenes/simula.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que se miran y el mensaje con los valores medidos.
Los rechazos, `ficha_incompleta`, `modelo_no_carga` y `masa_no_cuadra` paran; después gana el primero de PRECEDENCIA
que aplique a la junta más justa (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "simula"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "sostiene": ("pasa", "MuJoCo loads the model ({masa} g) and each actuator holds its worst pose. The tightest: "
                 "{junta}, with a margin of {margen}×.", None),
    "sostiene_justo": ("a_mirar", "The motors hold the pose, but {junta} is left with a margin of {margen}× and "
                       "{minimo}× is asked for.", None),
    "sostiene_sin_contrastar": ("a_mirar", "The motors hold the pose with a margin of {margen}× ({junta}); things not "
                                "verified: {n}; the first: {primero}.", None),
    "no_sostiene": ("falla", "The motor of {junta} cannot hold the pose: the pose takes {par} N·m at {angulo}° and "
                    "the motor gives {bloqueo} N·m at {tension} V. It would hold it with {que}.", None),
    "masa_no_cuadra": ("no_evaluable", "The mass of the model ({modelo} g) is not the sum of the receipts ({recibos} "
                       "g).",
                       "It is a fault of the command, not of the assembly: keep the detail folder and report it."),
    "modelo_no_carga": ("no_evaluable", "MuJoCo does not load the model: {motivo}.",
                        "Open the MJCF in the detail folder; the message of MuJoCo says which line."),
    "pieza_sin_masa": ("rechazado", "Part {pieza} has no measurement with the mass from the slicing.",
                       "Run `medir`, `se_imprime` and `medir` again with `malla` and `impresion`, and give that "
                       "receipt in `medidas`."),
    "medida_de_otro_solido": ("rechazado", "The measurement {ruta} is not of any solid of the assembly.",
                              "The receipt of `medir` of the same STEP the assembly names."),
    "medida_invalida": ("rechazado", "The measurement {ruta} is not valid: {motivo}.",
                        "The receipt of `medir` exactly as the core publishes it (with `entradas`), of a part of the "
                        "assembly and with its mass from the slicing."),
    "sin_juntas": ("rechazado", "The assembly has no joints: there is nothing to simulate.",
                   "An assembly with at least one joint and its actuator."),
    "ficha_sin_actuador": ("rechazado", "The datasheet of {componente} gives neither torque nor output axis, and it "
                           "is the actuator of {junta}.",
                           "An actuator datasheet with stall torque by voltage and output axis."),
    "ficha_incompleta": ("no_evaluable", "The datasheet of {componente} is missing a value this command needs: "
                         "{dato}.",
                         "Fill in that value in the datasheet with its source, or measure it on the component and "
                         "note it down as “medido”."),
    "conjunto_invalido": ("rechazado", "The assembly is not valid: {motivo}.",
                          "An assembly that follows `talos-conjunto/1`, with unique identifiers and references to "
                          "bodies that exist."),
    "referencia_sin_entrada": ("rechazado", "The assembly names {ruta} and that file has not come in as an input.",
                               "Pass that file in `solidos`, `fichas` or the argument it belongs to, with the same "
                               "path the assembly uses."),
    "solido_ilegible": ("rechazado", "The solid {ruta} cannot be read: {motivo}.",
                        "A STEP with a single closed solid per part; `medir` says whether it is one."),
    "ficha_invalida": ("rechazado", "The datasheet {ruta} is not valid: {motivo}.",
                       "A datasheet that follows `talos-ficha/1`."),
}

# El orden en que se miran (los que paran) y, después, el veredicto con la junta más justa. conjunto_invalido sale en
# dos sitios: lo que se mira del conjunto solo (forma, base, gravedad, actuador en cada junta) va antes que todo; lo que
# se mira con las fichas (eje del actuador, grupos, árbol, «world») va después de ficha_invalida y ficha_sin_actuador
# (docstring de operacion.py).
PRECEDENCIA = ("conjunto_invalido", "sin_juntas", "referencia_sin_entrada", "ficha_invalida", "ficha_sin_actuador",
               "solido_ilegible", "medida_invalida", "medida_de_otro_solido", "pieza_sin_masa", "ficha_incompleta",
               "modelo_no_carga", "masa_no_cuadra", "no_sostiene", "sostiene_justo", "sostiene_sin_contrastar",
               "sostiene")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    return frase(CODIGOS[codigo][1], valores)
