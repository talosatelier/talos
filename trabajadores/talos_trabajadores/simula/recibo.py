"""Las partes del recibo de «simula» que no son el veredicto: herramientas (las de `medir` más MuJoCo), umbrales con
su origen y alcance."""

from __future__ import annotations

import importlib.metadata as md

from ..medir.recibo import herramientas as _herramientas
from ..puerta.comun import _fmt as _num
from . import masas as M
from . import modelo as MO

PASO_GRADOS = 5.0                  # el paso de serie del barrido
MARGEN_MINIMO = 2.0                # el margen de serie: par de bloqueo / par máximo
TOLERANCIA_MASA = 1e-6             # relativa: la masa del modelo frente a la suma de las masas

NO_CUBRE = [
    "whether the assembly tips over or falls: the base is fixed to the world, not resting on the ground; “it holds” "
    "says that the motors hold the pose, not that the assembly stays standing",
    "it is not integrated over time: no start, no braking, no impacts against the ground; only holding still and "
    "pushing while jammed",
    "the worst pose of a joint that others influence (those of its chain, upstream and downstream) is searched for (a "
    "grid of paso_grados and coordinate ascent with the exact maximum in each one), not proved: what is found exists, "
    "but there may be another, worse pose; if the safe bound (g·Σ m·longest distance to the axis) does not reach the "
    "margin asked for, it goes to `a_mirar` (`peor_postura_sin_demostrar`) and the verdict is not `pasa`. With a "
    "single joint, the maximum is exact",
    "friction, backlash and elasticity of the gearbox and of the parts",
    "the split of the load between two interfaces of the same cut (output plate and idler wheel) and between the "
    "screws of one interface: the loads file gives the sum over the cut",
    "the heat of the motor while holding: the stall torque is instantaneous, not a torque it can keep up",
    "nothing is assembled or weighed for real: the mass of a part is that from slicing, that of a component is the "
    "one in its datasheet, and that of a screw without masa_g is assumed (steel over its assumed shape)",
    "the center of mass and the inertia of a printed part are those of the solid with uniform density: perimeters and "
    "infill do not spread the mass that way",
    "a component goes whole with its body (with the parent of its joint): what turns with its output (output plate, "
    "gears, idler wheel) is not separated; if it is coaxial with the joint it does not change its torque, but it does "
    "change, slightly, the weight that goes through the cut of the child",
    "inertia (that of the datasheets, assumed): it does not count for holding still",
    "the center of each screw comes from its position, its axis and its designation with the head encaja assumes: it "
    "does not count as an unverified value (it moves it, at most, half a head height along its axis)",
    "cables, connectors and the board that powers the servo",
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
                           "detalle_origen": "margen_minimo from the request"} if pet.margen_minimo is not None else
                          {"valor": MARGEN_MINIMO, "unidad": "×", "origen": "propuesta",
                           "detalle_origen": "proposal, without a source: stall torque / maximum torque asked for to "
                                             "say “it holds”. The ROBOTIS page of the XL330 gives no rule about what "
                                             "fraction of the stall torque to use (checked on 30-11-2026)"}),
        "paso_grados": ({"valor": pet.paso_grados, "unidad": "°", "origen": "peticion",
                         "detalle_origen": "paso_grados from the request: the step of the grid for the worst pose "
                                           "when several joints influence it (the two limits and zero are looked at "
                                           "as well) and that of par_por_angulo; with a single joint the maximum is "
                                           "exact and does not use it"}
                        if pet.paso_grados is not None else
                        {"valor": PASO_GRADOS, "unidad": "°", "origen": "decision_herramienta",
                         "detalle_origen": "default step of the grid for the worst pose when several joints influence "
                                           "it (the two limits and zero are looked at as well) and of par_por_angulo; "
                                           "with a single joint the maximum is exact and does not use it"}),
        "gravedad_m_s2": {"valor": MO.G0, "unidad": "m/s²", "origen": "fuente",
                          "detalle_origen": "standard gravity (3rd CGPM, 1901), in the direction of conjunto.gravedad "
                                            "(-Z by default)"},
        "densidad_tornillo_g_cm3": {"valor": M.ACERO_G_MM3 * 1000, "unidad": "g/cm³", "origen": "propuesta",
                                    "detalle_origen": "ASSUMED: carbon steel, for the screws without tornillo.masa_g "
                                                      "(over the shank of nominal Ø and the head encaja assumes)"},
        "tolerancia_masa": {"valor": TOLERANCIA_MASA, "unidad": "relativa", "origen": "decision_herramienta",
                            "detalle_origen": "the mass of the model that MuJoCo gives against the sum of the masses: "
                                              "above this, masa_no_cuadra"},
        "par_cero_nm": {"valor": MO.PAR_CERO, "unidad": "N·m", "origen": "decision_herramienta",
                        "detalle_origen": "a joint that needs less torque than this needs no torque: its margin has "
                                          "no limit (null)"},
    }
    if tension is not None:
        out["tension_v"] = {"valor": tension["valor"], "unidad": "V", "origen": tension["origen"],
                            "detalle_origen": tension["detalle"]}
    return out


def alcance(medido: dict | None) -> dict:
    if medido is None:
        return {"medido_sobre": "nothing: the request was stopped before the model was built (the assembly, what it "
                                "names, its datasheets or its measurements)",
                "no_cubre": ["the whole assembly: the model was never built", *NO_CUBRE]}
    return {"medido_sobre": f"the MuJoCo model (rigid bodies: {medido['cuerpos']}; masses, from the receipts of medir, "
                            f"the datasheets, the screws and the loads: {medido['masas']}), with still poses through "
                            f"mj_inverse: {medido['posturas']} (exact maximum per joint; grid with a step of "
                            f"{_num(medido['paso'])}° and ascent where several joints influence it)",
            "no_cubre": list(NO_CUBRE)}
