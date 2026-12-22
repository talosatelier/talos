"""Los códigos de «simula»: la lista cerrada de contratos/ordenes/simula.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que se miran y el mensaje con los valores medidos.
Los rechazos, `ficha_incompleta`, `modelo_no_carga` y `masa_no_cuadra` paran; después gana el primero de PRECEDENCIA
que aplique a la junta más justa (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "simula"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "sostiene": ("pasa", "MuJoCo carga el modelo ({masa} g) y cada actuador sostiene su peor postura. El más justo: "
                         "{junta}, {margen}× de margen.", None),
    "sostiene_justo": ("a_mirar", "Sostiene, pero {junta} queda con {margen}× de margen y se piden {minimo}×.", None),
    "sostiene_sin_contrastar": ("a_mirar", "Sostiene con {margen}× de margen ({junta}), con {n} cosas sin contrastar: "
                                           "{primero}.", None),
    "no_sostiene": ("falla", "{junta} no sostiene: pide {par} N·m a {angulo}° y el actuador da {bloqueo} N·m a "
                             "{tension} V. Sostendría con {que}.", None),
    "masa_no_cuadra": ("no_evaluable", "La masa del modelo ({modelo} g) no es la suma de los recibos ({recibos} g).",
                       "Es un fallo de la orden, no del conjunto: guardar la carpeta de detalle y avisar."),
    "modelo_no_carga": ("no_evaluable", "MuJoCo no carga el modelo: {motivo}.",
                        "Abrir el MJCF de la carpeta de detalle; el mensaje de MuJoCo dice la línea."),
    "pieza_sin_masa": ("rechazado", "La pieza {pieza} no tiene una medida con masa del laminado.",
                       "Pasar por `medir`, `se_imprime` y otra vez `medir` con `malla` e `impresion`, y dar ese recibo "
                       "en `medidas`."),
    "medida_de_otro_solido": ("rechazado", "La medida {ruta} no es de ningún sólido del conjunto.",
                              "El recibo de `medir` del mismo STEP que nombra el conjunto."),
    "medida_invalida": ("rechazado", "La medida {ruta} no vale: {motivo}.",
                        "El recibo de `medir` tal como lo publica el núcleo (con `entradas`), de una pieza del conjunto "
                        "y con su masa del laminado."),
    "sin_juntas": ("rechazado", "El conjunto no tiene ninguna junta: no hay nada que simular.",
                   "Un conjunto con al menos una junta y su actuador."),
    "ficha_sin_actuador": ("rechazado", "La ficha de {componente} no trae par ni eje de salida y es el actuador de "
                                        "{junta}.",
                           "Una ficha de actuador con par de bloqueo por tensión y eje de salida."),
    "ficha_incompleta": ("no_evaluable", "A la ficha de {componente} le falta un dato que esta orden necesita: {dato}.",
                         "Completar ese dato en la ficha con su fuente, o medirlo en el componente y anotarlo como "
                         "«medido»."),
    "conjunto_invalido": ("rechazado", "El conjunto no vale: {motivo}.",
                          "Un conjunto que cumpla `talos-conjunto/1`, con identificadores únicos y referencias a "
                          "cuerpos que existen."),
    "referencia_sin_entrada": ("rechazado", "El conjunto nombra {ruta} y ese fichero no ha llegado como entrada.",
                               "Pasar ese fichero en `solidos`, `fichas` o el argumento que le toque, con la misma "
                               "ruta que usa el conjunto."),
    "solido_ilegible": ("rechazado", "No se puede leer el sólido {ruta}: {motivo}.",
                        "Un STEP con un solo sólido cerrado por pieza; `medir` dice si lo es."),
    "ficha_invalida": ("rechazado", "La ficha {ruta} no vale: {motivo}.", "Una ficha que cumpla `talos-ficha/1`."),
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
