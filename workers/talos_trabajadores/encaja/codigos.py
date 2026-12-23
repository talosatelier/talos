"""Los códigos de «encaja»: la lista cerrada de contracts/ordenes/encaja.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase), el orden en que gana uno cuando aplican varios y el mensaje con
los valores medidos. Los rechazos y `ficha_incompleta` paran antes de medir; las fallas no paran: se mide todo y gana la
primera de PRECEDENCIA que aplique (operacion.py)."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "encaja"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "encaja": ("pasa", "It fits: no collisions as assembled or when turning; free assembly steps: {n_pasos}; "
               "clearances met: {n_holguras}.", None),
    "encaja_con_a_mirar": ("a_mirar", "It fits, with things to review: {n}. The first: {primera}.", None),
    "choque_montado": ("falla", "Collision as assembled: {a} with {b}, {volumen} mm³ in common.", None),
    "choque_al_girar": ("falla", "Collision when turning {junta}: {a} with {b} at {angulo}°. Free from {desde}° to "
                        "{hasta}°.", None),
    "no_se_puede_montar": ("falla", "It cannot be assembled in the declared order: at step {paso}, {motivo}.", None),
    "holgura_insuficiente": ("falla", "Clearance {nombre} measures {medida} mm ({donde}) and its minimum is {minimo} "
                             "mm.", None),
    "zona_invadida": ("falla", "{cuerpo} takes up zone {zona} of {componente} ({para}): {volumen} mm³ {donde}.",
                      "Move the part away from that zone, or open a window in the part. Do not remove the zone from "
                      "the datasheet: it is what the component needs free."),
    "union_desalineada": ("falla", "Screw {union} does not line up with its hole: {motivo}.", None),
    "tornillo_no_sujeta": ("falla", "Screw {union} does not hold {pieza}: {motivo}.", None),
    "tornillo_no_cabe": ("falla", "Screw {union} ({designacion}) does not fit: {motivo}.", None),
    "montaje_sin_declarar": ("no_evaluable", "No collisions as assembled or when turning, but the assembly does not "
                             "declare how it is put together.",
                             "Add `montaje` to the assembly: one step for each body and each group of screws, with "
                             "its direction and its travel."),
    "ficha_incompleta": ("no_evaluable", "The datasheet of {componente} is missing a value this command needs: "
                         "{dato}.",
                         "Fill in that value in the datasheet with its source, or measure it on the component and "
                         "note it down as “medido”."),
    "malla_no_evaluable": ("no_evaluable", "The mesh engine could not measure {cuerpos} while checking {paso}: "
                           "{motivo}.",
                           "Run `medir` on the STL parts it names: if any of them is not a solid, fix it; if they "
                           "all are, it is a fault of TALOS with that geometry: keep this receipt and report it. "
                           "What was measured before that step is in `datos`."),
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
