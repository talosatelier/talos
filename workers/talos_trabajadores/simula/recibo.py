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
    "whether the assembly tips over or falls: the base is fixed to the world, not resting on the ground; “the "
    "motors hold the pose” does not say that the assembly stays standing",
    "it is not integrated over time: no start, no braking, no impacts against the ground; only holding still and "
    "pushing while jammed",
    "the worst pose of a joint that others influence (those of its chain, upstream and downstream) is searched for (a "
    "grid of step_deg and coordinate ascent with the exact maximum in each one), not proved: what is found exists, "
    "but there may be another, worse pose; if the safe bound (g·Σ m·longest distance to the axis) does not reach the "
    "margin asked for, it goes to `to_review` (`worst_pose_not_proven`) and the verdict is not `passes`. With a "
    "single joint, the maximum is exact",
    "friction, backlash and elasticity of the gearbox and of the parts",
    "the split of the load between two interfaces of the same cut (output plate and idler) and between the "
    "screws of one interface: the loads file gives the sum over the cut",
    "the heat of the motor while holding: the stall torque is instantaneous, not a torque it can keep up",
    "nothing is assembled or weighed for real: the mass of a part is that from slicing, that of a component is the "
    "one in its datasheet, and that of a screw without mass_g is assumed (steel over its assumed shape)",
    "the center of mass and the inertia of a printed part are those of the solid with uniform density: perimeters and "
    "infill do not spread the mass that way",
    "a component goes whole with its body (with the parent of its joint): what turns with its output (output plate, "
    "gears, idler) is not separated; if it is coaxial with the joint it does not change its torque, but it does "
    "change, slightly, the weight that goes through the cut of the child",
    "inertia (that of the datasheets, assumed): it does not count for holding still",
    "the center of each screw comes from its position, its axis and its designation with the head fits assumes: it "
    "does not count as an unverified value (it moves it, at most, half a head height along its axis)",
    "cables, connectors and the board that powers the servo",
]


def herramientas() -> list:
    out = _herramientas()
    try:
        out.append({"name": "mujoco", "version": md.version("mujoco")})
    except md.PackageNotFoundError:
        pass
    return out


def umbrales(pet, tension: dict | None) -> dict:
    """`tension` = {valor, origen, detalle} de la tensión con que se eligió el par de bloqueo, o None si no se llegó."""
    out = {
        "min_margin": ({"value": pet.margen_minimo, "unit": "×", "origin": "request",
                           "origin_detail": "min_margin from the request"} if pet.margen_minimo is not None else
                          {"value": MARGEN_MINIMO, "unit": "×", "origin": "proposal",
                           "origin_detail": "proposal, without a source: stall torque / maximum torque asked for to "
                                             "say “the motors hold the pose”. The ROBOTIS page of the XL330 gives no rule about what "
                                             "fraction of the stall torque to use (checked on 30-11-2026)"}),
        "step_deg": ({"value": pet.paso_grados, "unit": "°", "origin": "request",
                         "origin_detail": "step_deg from the request: the step of the grid for the worst pose "
                                           "when several joints influence it (the two limits and zero are looked at "
                                           "as well) and that of torque_by_angle; with a single joint the maximum is "
                                           "exact and does not use it"}
                        if pet.paso_grados is not None else
                        {"value": PASO_GRADOS, "unit": "°", "origin": "tool_decision",
                         "origin_detail": "default step of the grid for the worst pose when several joints influence "
                                           "it (the two limits and zero are looked at as well) and of torque_by_angle; "
                                           "with a single joint the maximum is exact and does not use it"}),
        "gravity_m_s2": {"value": MO.G0, "unit": "m/s²", "origin": "source",
                          "origin_detail": "standard gravity (3rd CGPM, 1901), in the direction of assembly.gravity "
                                            "(-Z by default)"},
        "screw_density_g_cm3": {"value": M.ACERO_G_MM3 * 1000, "unit": "g/cm³", "origin": "proposal",
                                    "origin_detail": "ASSUMED: carbon steel, for the screws without screw.mass_g "
                                                      "(over the shank of nominal Ø and the head fits assumes)"},
        "mass_tolerance": {"value": TOLERANCIA_MASA, "unit": "relative", "origin": "tool_decision",
                            "origin_detail": "the mass of the model that MuJoCo gives against the sum of the masses: "
                                              "above this, mass_mismatch"},
        "zero_torque_nm": {"value": MO.PAR_CERO, "unit": "N·m", "origin": "tool_decision",
                        "origin_detail": "a joint that needs less torque than this needs no torque: its margin has "
                                          "no limit (null)"},
    }
    if tension is not None:
        out["voltage_v"] = {"value": tension["value"], "unit": "V", "origin": tension["origin"],
                            "origin_detail": tension["detail"]}
    return out


def alcance(medido: dict | None) -> dict:
    if medido is None:
        return {"measured_on": "nothing: the request was stopped before the model was built (the assembly, what it "
                                "names, its datasheets or its measurements)",
                "does_not_cover": ["the whole assembly: the model was never built", *NO_CUBRE]}
    return {"measured_on": f"the MuJoCo model (rigid bodies: {medido['bodies']}; masses, from the receipts of measure, "
                            f"the datasheets, the screws and the loads: {medido['masses']}), with still poses through "
                            f"mj_inverse: {medido['poses']} (exact maximum per joint; grid with a step of "
                            f"{_num(medido['step'])}° and ascent where several joints influence it)",
            "does_not_cover": list(NO_CUBRE)}
