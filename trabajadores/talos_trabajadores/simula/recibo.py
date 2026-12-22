"""Las partes del recibo de «simula» que no son el veredicto: herramientas (las de `medir` más MuJoCo), umbrales con
su origen y alcance."""

from __future__ import annotations

import importlib.metadata as md

from ..medir.recibo import herramientas as _herramientas
from ..puerta.comun import _num
from . import masas as M
from . import modelo as MO

PASO_GRADOS = 5.0                  # el paso de serie del barrido
MARGEN_MINIMO = 2.0                # el margen de serie: par de bloqueo / par máximo
TOLERANCIA_MASA = 1e-6             # relativa: la masa del modelo frente a la suma de las masas

NO_CUBRE = [
    "si el conjunto se vuelca o se cae: la base está fija al mundo, no posada en el suelo; «sostiene» dice que los "
    "motores aguantan la postura, no que el conjunto se tenga de pie",
    "no se integra en el tiempo: ni arranque, ni frenada, ni golpes contra el suelo; solo sostener quieto y empujar "
    "trabado",
    "la peor postura de una junta en la que influyen otras (las de su cadena, aguas arriba y aguas abajo) se busca "
    "(rejilla de paso_grados y ascenso por coordenadas con el máximo exacto en cada una), no se demuestra: lo encontrado "
    "existe, pero puede haber otra postura peor; si la cota segura (g·Σ m·distancia más larga al eje) no alcanza el "
    "margen pedido, va a `a_mirar` (`peor_postura_sin_demostrar`) y no da «pasa». Con una junta sola, el máximo es "
    "exacto",
    "el rozamiento, la holgura y la elasticidad de la reductora y de las piezas",
    "el reparto de la carga entre dos interfaces del mismo corte (plato y rueda loca) y entre los tornillos de una "
    "interfaz: el fichero de cargas da la suma por el corte",
    "el calor del motor sosteniendo: el par de bloqueo es instantáneo, no un par que aguante sostenido",
    "nada está montado ni pesado de verdad: la masa de una pieza es la del laminado, la de un componente la de su "
    "ficha, y la de un tornillo sin masa_g es supuesta (acero sobre su forma supuesta)",
    "el centro de masas y la inercia de una pieza impresa son los del sólido con densidad uniforme: perímetros y "
    "relleno no reparten así la masa",
    "un componente va entero con su cuerpo (con el padre de su junta): lo que gira con su salida (plato, engranajes, "
    "rueda loca) no se separa; si es coaxial con la junta no cambia su par, pero sí, poco, el peso que pasa por el "
    "corte del hijo",
    "la inercia (de las fichas, supuesta): no cuenta para sostener quieto",
    "el centro de cada tornillo sale de su posición, su eje y su designación con la cabeza supuesta de encaja: no cuenta "
    "como dato sin contrastar (lo mueve, como mucho, medio alto de cabeza a lo largo de su eje)",
    "cables, conectores y la placa que alimenta el servo",
]


def herramientas() -> list:
    out = _herramientas()
    try:
        out.append({"nombre": "mujoco", "version": md.version("mujoco")})
    except md.PackageNotFoundError:
        pass
    return out


def umbrales(pet, tension: dict | None) -> dict:
    """`tension` = {valor, origen, detalle} de la tensión con que se eligió el par de bloqueo, o None si no se llegó."""
    out = {
        "margen_minimo": ({"valor": pet.margen_minimo, "unidad": "×", "origen": "peticion",
                           "detalle_origen": "margen_minimo de la petición"} if pet.margen_minimo is not None else
                          {"valor": MARGEN_MINIMO, "unidad": "×", "origen": "propuesta",
                           "detalle_origen": "propuesta, sin fuente: par de bloqueo / par máximo que se pide para dar "
                                             "«sostiene». La página del XL330 de ROBOTIS no da ninguna regla de qué "
                                             "fracción del par de bloqueo usar (comprobado el 30-11-2026)"}),
        "paso_grados": ({"valor": pet.paso_grados, "unidad": "°", "origen": "peticion",
                         "detalle_origen": "paso_grados de la petición: el de la rejilla de la peor postura cuando "
                                           "influyen varias juntas (se miran además los dos límites y el cero) y el "
                                           "de par_por_angulo; con una junta sola el máximo es exacto y no lo usa"}
                        if pet.paso_grados is not None else
                        {"valor": PASO_GRADOS, "unidad": "°", "origen": "decision_herramienta",
                         "detalle_origen": "paso de serie de la rejilla de la peor postura cuando influyen varias "
                                           "juntas (se miran además los dos límites y el cero) y de par_por_angulo; "
                                           "con una junta sola el máximo es exacto y no lo usa"}),
        "gravedad_m_s2": {"valor": MO.G0, "unidad": "m/s²", "origen": "fuente",
                          "detalle_origen": "gravedad estándar (3.ª CGPM, 1901), en la dirección de "
                                            "conjunto.gravedad (de serie, -Z)"},
        "densidad_tornillo_g_cm3": {"valor": M.ACERO_G_MM3 * 1000, "unidad": "g/cm³", "origen": "propuesta",
                                    "detalle_origen": "SUPUESTO: acero al carbono, para los tornillos sin "
                                                      "tornillo.masa_g (sobre el vástago de Ø nominal y la cabeza "
                                                      "supuesta de encaja)"},
        "tolerancia_masa": {"valor": TOLERANCIA_MASA, "unidad": "relativa", "origen": "decision_herramienta",
                            "detalle_origen": "la masa del modelo que da MuJoCo frente a la suma de las masas: por "
                                              "encima, masa_no_cuadra"},
        "par_cero_nm": {"valor": MO.PAR_CERO, "unidad": "N·m", "origen": "decision_herramienta",
                        "detalle_origen": "una junta que pide menos par que esto no pide par: su margen no tiene "
                                          "límite (null)"},
    }
    if tension is not None:
        out["tension_v"] = {"valor": tension["valor"], "unidad": "V", "origen": tension["origen"],
                            "detalle_origen": tension["detalle"]}
    return out


def alcance(medido: dict | None) -> dict:
    if medido is None:
        return {"medido_sobre": "nada: la petición se paró antes de montar el modelo (el conjunto, lo que nombra, sus "
                                "fichas o sus medidas)",
                "no_cubre": ["el conjunto entero: no se llegó a montar el modelo", *NO_CUBRE]}
    return {"medido_sobre": f"el modelo de MuJoCo de {medido['cuerpos']} cuerpos rígidos y {medido['masas']} masas "
                            f"(recibos de medir, fichas, tornillos y cargas), con {medido['posturas']} posturas "
                            f"quietas por mj_inverse (máximo exacto por junta; rejilla de paso {_num(medido['paso'])}° "
                            "y ascenso donde influyen varias juntas)",
            "no_cubre": list(NO_CUBRE)}
