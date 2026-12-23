"""Los códigos de «encaja»: la lista cerrada de contracts/ordenes/encaja.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando aplican varios y el mensaje con
los valores medidos. Los rechazos y `ficha_incompleta` paran antes de medir; las fallas no paran: se mide todo y gana la
primera de PRECEDENCIA que aplique (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "encaja"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "encaja": ("pasa", "Encaja: sin choques montado ni al girar, {n_pasos} pasos de montaje libres, {n_holguras} "
                       "holguras cumplen.", None),
    "encaja_con_a_mirar": ("a_mirar", "Encaja, con {n} cosas a mirar. La primera: {primera}.", None),
    "choque_montado": ("falla", "Choca en posición montada: {a} con {b}, {volumen} mm³ en común.", None),
    "choque_al_girar": ("falla", "Choca al girar {junta}: {a} con {b} a {angulo}°. Libre de {desde}° a {hasta}°.",
                        None),
    "no_se_puede_montar": ("falla", "No se puede montar en el orden declarado: en el paso {paso}, {motivo}.", None),
    "holgura_insuficiente": ("falla", "La holgura {nombre} mide {medida} mm ({donde}) y su mínimo es {minimo} mm.",
                             None),
    "zona_invadida": ("falla", "{cuerpo} ocupa la zona {zona} de {componente} ({para}): {volumen} mm³ {donde}.",
                      "Apartar la pieza de esa zona o abrirle una ventana; la zona no se quita de la ficha: es lo que "
                      "el componente necesita libre."),
    "union_desalineada": ("falla", "El tornillo {union} no coincide con su agujero: {motivo}.", None),
    "tornillo_no_sujeta": ("falla", "El tornillo {union} no sujeta {pieza}: {motivo}.", None),
    "tornillo_no_cabe": ("falla", "El tornillo {union} ({designacion}) no cabe: {motivo}.", None),
    "montaje_sin_declarar": ("no_evaluable", "Sin choques montado ni al girar, pero el conjunto no declara cómo se "
                                             "monta.",
                             "Añadir `montaje` al conjunto: un paso por cada cuerpo y cada grupo de tornillos, con su "
                             "dirección y su recorrido."),
    "ficha_incompleta": ("no_evaluable", "A la ficha de {componente} le falta un dato que esta orden necesita: {dato}.",
                         "Completar ese dato en la ficha con su fuente, o medirlo en el componente y anotarlo como "
                         "«medido»."),
    "malla_no_evaluable": ("no_evaluable", "El motor de malla no pudo medir {cuerpos} al mirar {paso}: {motivo}.",
                           "Pasar por `medir` las piezas en STL que nombra: si alguna no es un sólido, arreglarla; si "
                           "todas lo son, es un fallo de TALOS con esa geometría: guardar este recibo y avisar. Lo "
                           "medido antes de ese paso está en `datos`."),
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

# Cuál gana cuando aplican varios: los rechazos en el orden en que se leen, la ficha incompleta (para antes de medir),
# las fallas de la más grave a la menos, y después lo que no es falla. Un choque al girar va antes que una holgura
# corta: si hay holgura declarada entre los dos cuerpos que chocan, la holgura mide 0 y, al revés, el choque no
# saldría nunca. Una zona invadida va detrás de los choques (un choque es más grave: no se puede ni montar) y delante
# de la holgura corta: lo que ocupa la zona de un conector o de un cable impide usar el componente. Si el motor de
# malla no puede medir (malla_no_evaluable), la orden se para en ese paso: va con lo que para antes de dar veredicto.
PRECEDENCIA = ("conjunto_invalido", "referencia_sin_entrada", "ficha_invalida", "solido_ilegible", "ficha_incompleta",
               "malla_no_evaluable", "choque_montado", "union_desalineada", "tornillo_no_sujeta",
               "tornillo_no_cabe", "choque_al_girar", "zona_invadida", "holgura_insuficiente",
               "no_se_puede_montar", "montaje_sin_declarar", "encaja_con_a_mirar", "encaja")

__all__ = ["CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
