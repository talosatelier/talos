"""Las partes del recibo de «aguanta» que no son el veredicto: herramientas, umbrales con su origen y alcance."""

from __future__ import annotations

import importlib.metadata as md

from ..medir.recibo import herramientas as _herramientas
from ..puerta.comun import _fmt as _num
from . import concentracion as CO
from . import materiales as MA

NO_CUBRE = [
    "the material properties are those of the manufacturer's datasheet (their test parts, not from this process or this "
    "printer): until test parts printed like this are broken, nothing goes beyond “to review” (D-048)",
    "the tightening of the screws: preload, tightening torque and loosening by creep of the plastic",
    "the head of the screw going through the plate, what happens under it (the contact) and the inserts: the section next to "
    "a screw is looked at from the edge of its head",
    "a part with several branches is calculated as one compound section that stays plane (the branches joined by "
    "material somewhere along the stretch); a branch that does not join load points (a stub, a fin) is not counted",
    "which way each load goes: its path is followed inside the material to where the part is held, and it is cut straight across; "
    "the area of the part that the path of no declared load goes through is not looked at, and if a piece of the path cannot be "
    "cut straight across, the zone is left uncalculated (zonas_sin_calcular)",
    "the two sides of an opening that is not round bend each on its own: this is bounded as a frame with two sides, without "
    "the torsion that goes through them, and only if they are seen apart when the part is cut",
    "a section oblique to the material: up to 15° between the stretch and the line of centers of each branch, it is calculated with "
    "the section straight across the stretch (accepted error ≈ 7%); beyond that, with the one perpendicular to the material",
    "the real sharing between the interfaces of a cut (output plate and idler) and between the screws: each interface is "
    "calculated as if it carried the whole cut on its own (except the moment along the axis of the joint, which goes entirely through "
    "the output in every case, also the stall torque of another joint on its way to the base: the idler turns freely; "
    "if the axes are not parallel, only the component along the axis of the joint), and the screws as a rigid body",
    "in `bloqueo_<junta>`, the reaction of the stop (the assembly does not declare it): the added torque goes whole through the cuts "
    "of the path and constant through every section of its parts, when in fact it goes down to zero at the stop. It is assumed that "
    "what jams is the load farthest from the joint; if with another of the declared ones it does not reach the minimum, it is a zone "
    "not calculated; something that jams where the assembly declares no load is not looked at",
    "what changes the section in less than 0.2 mm without a sharp corner: the stations go between every two heights of the "
    "mesh vertices along the stretch, at least 0.2 mm apart, and at both sides of each sharp corner",
    "stress concentration is applied to tension and bending, with flat-part formulas and taking the profile "
    "from the mesh; at a hole, the shear and the torsion, the edge it has nearby and the holes next to it also count. "
    "At a step, a slot or a sharp corner of a plate, what goes from layer to layer at mid-depth next to the corner "
    "(the bending in the thin direction, the shear and the torsion) is looked at separately with a law taken from our own finite "
    "element calculation of L-shaped plates, shoulders and slots 1.75 to 10 times wider than thick (D-202). A sharp corner is looked "
    "at from each of its two strips, with the sections straight across it; if it has none, the corner is a zone not "
    "calculated (D-292). If the strip goes on at the other side of the wide part, only what the wide part carries by twisting turns "
    "at the corner (D-294). In the plane of the plate, the "
    "shear and the torsion next to a shape change are taken without concentration. A raised area in the thickness (a hub, a "
    "protrusion), or a strip thinner than it is deep, does not have that row. Except between holes, two shape changes close to each "
    "other are not added up",
    "the shear of a wide strip loaded face-on is taken as 1.5·V/A over all of it: at its edges, at mid-depth, it is 2.3 to "
    "4.6 times that when it is 4 to 10 times wider than thick (Saint-Venant); near the load, where bending does not govern yet, "
    "it may fall short",
    "a declared load is taken as a point, which enters through the material it has nearest (at the center of a hole, "
    "through its whole edge): what presses there is not looked at",
    "a sharp corner: on paper its stress has no limit; what is given is the stress at half a wall from it (1 mm at least), "
    "and a small rounding is looked at on the rounding itself, where it comes out higher: rounding a corner may lower the safety "
    "factor, and removing the rounding from a part does not fix it",
    "what the printed plastic holds next to a notch (layers, direction of the lines): the local stress is compared "
    "with the allowable of the datasheet, without test parts with holes or steps broken with this process",
    "the shear in a thin wall is taken as 3·V/A (approximate), and the torsion of a shell that is open or has holes, with "
    "the thinnest skin as its thickness",
    "buckling, deflection, fatigue, impacts and drops; creep beyond the load factor",
    "the temperature: the servo works up to 70 °C and PLA softens at about 57 °C",
    "the inside of the bought components (the servo, its gears, its housing) and the thread in them",
    "the part that comes out printed: what is calculated is the CAD part with the uniform shell of the print settings (walls, "
    "top and bottom), without the infill or the bonds between lines",
]


def herramientas() -> list:
    out = _herramientas()
    for nombre in ("shapely",):
        try:
            out.append({"nombre": nombre, "version": md.version(nombre)})
        except md.PackageNotFoundError:
            pass
    return out


def umbrales(pet, ctx) -> dict:
    from . import operacion as O
    coef = ({"valor": pet.coeficiente_min, "unidad": "×", "origen": "peticion",
             "detalle_origen": "coeficiente_min of the request: allowable, already reduced / demand"}
            if pet.coeficiente_min is not None else
            {"valor": O.COEFICIENTE_MIN, "unidad": "×", "origen": "propuesta",
             "detalle_origen": "proposal: 1 on the allowable already reduced by the load factor"})
    paso = ({"valor": pet.paso_seccion_mm, "unidad": "mm", "origen": "peticion",
             "detalle_origen": "paso_seccion_mm of the request: distance between stations"}
            if pet.paso_seccion_mm is not None else
            {"valor": O.PASO_SECCION_MM, "unidad": "mm", "origen": "decision_herramienta",
             "detalle_origen": "default distance between stations"})
    return {
        "coeficiente_min": coef,
        "paso_seccion_mm": paso,
        "factor_carga_breve": {"valor": MA.FACTOR_CARGA["breve"], "unidad": "×", "origen": "propuesta",
                               "detalle_origen": "Ticona, Designing With Plastic, table 7.01: low end of "
                                                 "“intermittent, non-critical failure” (25–50%)"},
        "factor_carga_mantenida": {"valor": MA.FACTOR_CARGA["mantenida"], "unidad": "×", "origen": "propuesta",
                                   "detalle_origen": "Ticona, Designing With Plastic, table 7.01: low end of "
                                                     "“continuous, non-critical failure” (10–25%)"},
        "z_sobre_xy_max": {"valor": MA.Z_SOBRE_XY_MAX, "unidad": "×", "origen": "propuesta",
                           "detalle_origen": "Z* = min(Z, 0.5·XY): the datasheets give Z/XY between 0.33 and 0.90 "
                                             "depending on filament and machine; without our own test part, 0.5 at most"},
        "rm_tornillo_mpa": {"valor": MA.RM_ACERO_MPA, "unidad": "MPa", "origen": "propuesta",
                            "detalle_origen": "ASSUMED: class 4.8 (the assembly does not declare the class of the screw)"},
        "re_tornillo_mpa": {"valor": MA.RE_ACERO_MPA, "unidad": "MPa", "origen": "fuente",
                            "detalle_origen": "yield strength of the assumed class 4.8 = 0.8 × Rm (ISO 898-1: the “8” "
                                              "of the designation): the screw is checked against it, tension Re·As and "
                                              "shear 0.6·Re·As"},
        "cizalla_sobre_rm": {"valor": MA.CIZALLA_SOBRE_RM, "unidad": "×", "origen": "propuesta",
                             "detalle_origen": "NASA RP-1228, Fastener Design Manual (1990), p. 21: ultimate shear of "
                                               "carbon steel = 0.6 × ultimate tension; here, 0.6 × Re (proposal)"},
        "admisible_oblicuo": {"valor": "Tsai-Hill", "unidad": "", "origen": "propuesta",
                              "detalle_origen": "1/adm² = c⁴/X² + s⁴/Z² + s²c²·(1/S² − 1/X²) with X = XY, Z = Z*, "
                                                "S = Z*/√3, s = nz, c² = 1 − nz²; × load factor"},
        "criterio_seccion": {"valor": "σ–τ", "unidad": "", "origen": "propuesta",
                             "detalle_origen": "safety factor = 1/√((σ/adm_σ)² + (τ/adm_τ)²), adm_σ the oblique one along "
                                               "the stretch and adm_τ = Z*·factor/√3 always (the shear against the bond "
                                               "between layers, on the safe side)"},
        "cortante_cascara": {"valor": 3.0, "unidad": "× V/A", "origen": "propuesta",
                             "detalle_origen": "in a shell τ = 3·V/A (thin wall, approximate); solid, 1.5·V/A"},
        "borde_regla": {"valor": 1.5, "unidad": "× d", "origen": "fuente",
                        "detalle_origen": "NASA RP-1228 p. 21: edge distance never less than 1.5·D from the center "
                                          "of the hole; below that, it does not hold, by rule"},
        "borde_a_mirar": {"valor": 3.0, "unidad": "× d", "origen": "propuesta",
                          "detalle_origen": "in a printed part, a hole near the edge breaks sooner: below 3·d, to "
                                            "review"},
        "equilibrio": {"valor": O.EQUILIBRIO, "unidad": "relativa", "origen": "decision_herramienta",
                       "detalle_origen": "|ΣF| and |ΣM| of the loads of a part against the largest force or moment: "
                                         "above it, the part is not checked in that case"},
        "cotejo_mm": {"valor": O.COTEJO_MM, "unidad": "mm", "origen": "decision_herramienta",
                      "detalle_origen": "the center of the connections of each cut, with our own kinematics, against "
                                        "punto_mm of the loads file"},
        "area_min_seccion_mm2": {"valor": O.AREA_MIN_MM2, "unidad": "mm²", "origen": "decision_herramienta",
                                 "detalle_origen": "a station with less solid section than one extrusion line "
                                                   "(0.4 × 0.2 mm) is not a section that fails: the stretch leaves the "
                                                   "material; it is not calculated and is left to review "
                                                   "(`tramo_fuera_del_material`)"},
        "concentracion": {"valor": "plate formulas", "unidad": "", "origen": "fuente",
                          "detalle_origen": "hole, and step with radius: Pilkey, Formulas for Stress, Strain, and Structural "
                                            "Matrices (2005), 0 ≤ d/W ≤ 1 and 0.1 ≤ h/r ≤ 20; field of the hole: Kirsch (1898); "
                                            "notch: Noda, Takase and Monda (1996), error ≤ 7%. Checked against a plane "
                                            "calculation: from −6% to +26%; hole with shear, from −12% to +41%; sharp slot, "
                                            "up to +55% (D-170)"},
        "concentracion_hueco": {"valor": "equivalent ellipse", "unidad": "", "origen": "fuente",
                                "detalle_origen": "long opening, off-center opening and eye with a pin: Pilkey (2005), 0.5 ≤ a/b ≤ 10; "
                                                  "outside that, zone not calculated. Against a plane calculation: long, from −3% to "
                                                  "+6%; window with round corners, from −2% to +22%; next to the edge, from 0 to "
                                                  "+35%; with another hole next to it, from −1% to +28% (D-196)"},
        "distancia_esquina_viva_mm": {"valor": CO.VIVA_MIN_MM, "unidad": "mm", "origen": "propuesta",
                                      "detalle_origen": "the stress next to a sharp corner is given at half a wall from it, "
                                                        "this at least (D-151, D-171): that of a notch with a radius 8 times "
                                                        "that distance (Creager and Paris, 1967)"},
        "separa_estaciones_mm": {"valor": O.SEPARA_MM, "unidad": "mm", "origen": "decision_herramienta",
                                 "detalle_origen": "between two stations of a curve, this at least: half a printed line "
                                                   "(0.4 mm). With 0.05 the safety factors change by 0.3% at most"},
        "agrupa_mm": {"valor": O.AGRUPA_MM, "unidad": "mm", "origen": "decision_herramienta",
                      "detalle_origen": "two faces of a station closer than this, joined by material closer than "
                                        "this to the plane, are a single branch (a hole separates them)"},
    }


def alcance(medido: dict | None) -> dict:
    if medido is None:
        return {"medido_sobre": "nothing: the request stopped before calculating (the assembly, what it names, its "
                                "measurements, the loads, the materials or the prints)",
                "no_cubre": ["the whole assembly: nothing was calculated", *NO_CUBRE]}
    return {"medido_sobre": f"cases of the loads file: {medido['casos']}; cuts with forces: {medido['cortes']}; "
                            f"screws: {medido['tornillos']}; printed parts: {medido['piezas']}, with "
                            f"{medido['estaciones']} stations per case in all (connection and beam formulas on "
                            "the CAD solid, with the concentration of its holes, steps and corners, and the shell "
                            "of the print settings)",
            "no_cubre": list(NO_CUBRE) + list(medido.get("no_cubre", []))}


__all__ = ["herramientas", "umbrales", "alcance", "NO_CUBRE", "_num"]
