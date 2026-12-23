"""Los códigos de «se_imprime»: la lista cerrada de contracts/ordenes/se_imprime.json copiada aquí sin los retirados
(el paquete no lee el repo; una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando
aplican varios y el mensaje con los valores medidos."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "se_imprime"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "listo": ("pasa", "Se imprime: {capas} capas, {gramos} g, {tiempo}. Ningún hallazgo.", None),
    "listo_con_a_mirar": ("a_mirar", "Se imprime, con {n} hallazgos a mirar.", None),
    "ajustes_sin_causa": ("a_mirar", "Laminado hecho, pero {n} ajustes del G-code difieren del proyecto sin causa "
                                     "conocida.", None),
    "fallas_en_gcode": ("falla", "No se imprime como está: {n_zonas} zonas con falla. La peor: {peor}.", None),
    "regla_relajada_sin_aceptar": ("falla", "Las reglas {reglas} están relajadas respecto a las de serie y nadie lo ha "
                                            "aceptado.", None),
    "pieza_no_cabe": ("falla", "La pieza no cabe en la cama del proyecto.", None),
    "pieza_no_apoya": ("falla", "La pieza no apoya en la cama: {motivo}.", None),
    "sin_capas": ("falla", "El laminador no saca ninguna capa de la pieza: {motivo}.", None),
    "ajuste_no_llego": ("falla", "Laminado hecho, pero {n} ajustes del proyecto no llegaron al G-code.", None),
    "falta_tapa": ("falla", "Falta la capa maciza en {n} caras de la pieza (la peor: {peor}): se lamina abierta, no "
                            "como el sólido del CAD.", None),
    "relleno_vacio": ("a_mirar", "Se imprime, pero va vacía por dentro en {n} de {de} capas: no reparte la masa ni "
                                 "aguanta como el sólido del CAD.", None),
    "parte_sobre_soporte": ("a_mirar", "Se imprime, pero {partes} va entera sobre soporte: no apoya en la cama ni en "
                                       "otra parte; mira que el soporte la aguante y que se pueda quitar.", None),
    "parcial_con_fallas": ("falla", "Solo se miró una parte y ya hay {n_zonas} zonas con falla.", None),
    "parcial_sin_fallas": ("no_evaluable", "Solo se miró una parte, sin fallas en ella.",
                           "Repetir sin `capas` para mirar la pieza entera."),
    "comprobacion_sin_mirar": ("no_evaluable", "No se pudo mirar: {que}.",
                               "Laminar con un proyecto cuyo G-code traiga los datos que faltan en la cabecera."),
    "tipo_de_linea_desconocido": ("no_evaluable", "El G-code trae un tipo de línea que la orden no conoce: {tipo}.",
                                  "Usar una versión del laminador admitida, o una versión de la orden que conozca ese "
                                  "tipo."),
    "laminado_fallido": ("no_evaluable", "El laminador no terminó: {motivo}.",
                         "Abrir el registro del laminado en la carpeta de detalle."),
    "aviso_del_laminador": ("no_evaluable", "El laminador avisa de algo que esta orden no mira: {avisos}.",
                            "Corregir lo que dice el aviso (por ejemplo, apoyar la pieza o activar soportes en el "
                            "proyecto) y repetir; la orden no mira voladizos ni partes en el aire."),
    "proyecto_invalido": ("rechazado", "El proyecto no se puede leer: {motivo}.",
                          "Un 3MF de proyecto guardado por el laminador, completo."),
    "proyecto_no_admitido": ("rechazado", "El proyecto no es de un tipo admitido: {motivo}.",
                             "Un proyecto de los tipos que lista `explicar`."),
    "formato_no_admitido": ("rechazado", "La pieza {ruta} no es un STL ni un STEP.",
                            "Exportar la pieza a STEP (un sólido) o a STL."),
    "solido_no_valido": ("rechazado", "La pieza {ruta} no es un sólido STEP válido: {motivo}.",
                         "Un STEP con un solo sólido cerrado por fichero; `medir` dice qué le pasa a este."),
    "reglas_invalidas": ("rechazado", "Las reglas no valen: {motivo}.",
                         "Un fichero de reglas con nombres conocidos y valores coherentes (`explicar` los lista)."),
    "ajuste_desconocido": ("rechazado", "El ajuste {clave} no existe en el laminador.",
                           "Una clave de ajuste que exista en el proyecto."),
    "cambio_invalido": ("rechazado", "El cambio {clave} = {valor} no es válido.",
                        "Un valor del tipo y rango que admite ese ajuste."),
    "capas_invalidas": ("rechazado", "Las capas pedidas no valen: {motivo}.",
                        "`capas` como [desde, hasta] con desde ≤ hasta, o sin `capas` para mirar la pieza entera."),
    "aceptados_invalido": ("rechazado", "El fichero de aceptados no se puede leer: {motivo}.",
                           "Un fichero de aceptados escrito por la orden de aceptar."),
}

# Cuando aplican varios gana el primero de esta lista. Primero el veredicto peor: rechazado (la petición no vale y no
# se mira nada), falla (un «no se imprime» medido decide aunque falte mirar algo, como en parcial_con_fallas),
# no_evaluable, a_mirar y pasa. Dentro de un veredicto, el más específico: lo que hay en la pieza antes que lo que pasó
# con las reglas o el laminador. Los rechazos salen de uno en uno, en el orden en que se comprueban (operacion.py), así
# que entre ellos nunca concurren dos; tampoco pieza_no_cabe, pieza_no_apoya y sin_capas, que paran antes de mirar. En
# no_evaluable, aviso_del_laminador va antes que lo que la orden no pudo leer (tipo_de_linea_desconocido,
# comprobacion_sin_mirar) y que parcial_sin_fallas: es el único que habla de la pieza (un voladizo, una parte en el
# aire) y se arregla en ella o en el proyecto. falta_tapa (C7) va detrás de ajuste_no_llego: un ajuste que no llegó
# (el modo jarrón, por ejemplo) es la causa de la tapa que falta, y es lo que hay que arreglar primero. En a_mirar,
# relleno_vacio va delante de listo_con_a_mirar: habla de toda la pieza y de lo que aguanta, no de un rasgo. Lo que
# no gana se sigue viendo en `datos`.
PRECEDENCIA = (
    "formato_no_admitido", "solido_no_valido", "reglas_invalidas", "aceptados_invalido", "proyecto_invalido",
    "proyecto_no_admitido", "ajuste_desconocido", "cambio_invalido", "capas_invalidas",
    "pieza_no_cabe", "pieza_no_apoya", "sin_capas", "fallas_en_gcode", "parcial_con_fallas",
    "regla_relajada_sin_aceptar", "ajuste_no_llego", "falta_tapa",
    "laminado_fallido", "aviso_del_laminador", "tipo_de_linea_desconocido", "comprobacion_sin_mirar",
    "parcial_sin_fallas",
    "relleno_vacio", "parte_sobre_soporte", "listo_con_a_mirar", "ajustes_sin_causa",
    "listo",
)


def ganador(aplican: dict) -> str:
    """El código que gana de {código: valores} (PRECEDENCIA)."""
    return next(c for c in PRECEDENCIA if c in aplican)


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
