"""Las partes del recibo de «encaja» que no son el veredicto: umbrales con su origen del enumerado del esquema y
alcance. Las herramientas son las de `medir` (el paquete, Python y las bibliotecas de OCCT): las mismas que intervienen
aquí; con una pieza en STL, además scipy y manifold3d (BIBLIOTECAS_MALLA), y el alcance y los umbrales dicen lo que
añade el motor de malla. Un conjunto de solo STEP da lo mismo que antes."""

from __future__ import annotations

from ..medir.recibo import BIBLIOTECAS, herramientas
from ..puerta.comun import _fmt as _num

# Volumen común por encima del cual dos cuerpos chocan. Caras que se tocan dan 0 exacto en OCCT, y un tornillo en su
# agujero del mismo diámetro también (medido el 29-11-2026 con OCP 7.8.1); 0,01 mm³ es un cubo de 0,22 mm de lado,
# por debajo de lo que imprime una FDM.
TOLERANCIA_CHOQUE = 0.01           # mm³
# Por encima de esto y hasta TOLERANCIA_CHOQUE, dos cuerpos no chocan pero se tocan con algo más que caras: un roce
# (una punta que se clava, un apriete de micras) que queda a mirar. Por debajo, el ruido de OCCT con caras en contacto.
TOLERANCIA_ROCE = 1e-6             # mm³
DESVIO_MAX = 0.1                   # mm: el punto y la punta del tornillo, a la recta de su fijación
PASO_GRADOS = 5.0                  # el mayor paso de serie del barrido
PASO_MIN = 0.5                     # el menor paso de serie del barrido
# Lo más que recorre entre dos ángulos mirados el punto de lo que gira más alejado del eje: el paso de serie es el mayor
# (en décimas de grado, entre PASO_MIN y PASO_GRADOS) que lo cumple; un paso pedido o el mínimo que lo pasan → a mirar.
ARCO_MAX = 1.0                     # mm
TRAMO_MONTAJE = 0.5                # mm entre dos posiciones del recorrido de un paso
CERCA = 0.2                        # mm: dos cuerpos de grupos distintos más cerca, sin holgura declarada → a mirar
CABEZA_D = 2.0                     # × d: diámetro de la cabeza del tornillo (supuesto)
CABEZA_H = 0.8                     # × d: alto de la cabeza alomada, o sin decir (supuesto)
CABEZA_H_CILINDRICA = 1.0          # × d: alto de la cabeza cilíndrica (supuesto; una DIN 912 M2 mide 2 mm)
# Las cabezas que se leen de `tornillo.cabeza`: (Ø, alto) × d; la avellanada no se modela (None): queda a mirar
CABEZAS = {"socket_head": (CABEZA_D, CABEZA_H_CILINDRICA), "button_head": (CABEZA_D, CABEZA_H), "countersunk": None}
# La cabeza tiene que apoyar en la primera pieza que atraviesa: su cara de abajo (`position_mm`) a no más de esto de
# ella. Una décima de lo que separa dos capas de 0,1 mm a medias: lo que cabe en el redondeo de un STEP, no un hueco.
ASIENTO_MAX = 0.05                 # mm
# Alto de la tuerca supuesta cuando el tornillo rosca en una tuerca: 0,8 × d (del orden de una ISO 4032; sin comprobar)
TUERCA_ALTO = 0.8                  # × d
# Hasta dónde se busca el agujero de una pieza alrededor del eje de un tornillo: 3 × d (un M2, 6 mm)
BUSCA_AGUJERO = 3.0                # × d
# Hueco a lo largo del eje de un tornillo entre lo que une (encargo D1) por encima del cual queda a mirar
# (`connection_with_gap`): por debajo se toma por contacto, es la tolerancia de modelado; un hueco mayor lo cierra el
# tornillo doblando la pieza
HUECO_UNION_MAX = 0.05             # mm

# Con una pieza en STL (encaja/malla.py)
BIBLIOTECAS_MALLA = {**BIBLIOTECAS, "scipy": "scipy", "manifold3d": "manifold3d"}

# What the last line of NO_CUBRE says everything is measured on, and what it says instead when a part comes as an STL
ON_STEP = "on the STEP files and the datasheets"
ON_STL = "on the STEP files, the STL meshes and the datasheets"

NO_CUBRE = [
    "the real shape of the bought components: their envelope is the boxes and cylinders of their datasheet",
    "the heads of the screws: they are an assumed cylinder (Ø 2·d, height 0.8·d for `button_head` or not stated, 1·d for "
    "`socket_head`), and the shank a smooth cylinder of nominal Ø, without a thread",
    "the shank of a screw against the component it clamps or goes through: the datasheet does not draw its holes, so "
    "it is not checked whether it collides with it, nor whether it has come out of it at the end of its step; the "
    "head is checked (as assembled, when turning and during assembly) and, if the datasheet declares the clearance "
    "hole, its diameter",
    "the shank of a screw against the printed part it threads into (the last one in `joins`, without a nut): it has to "
    "go into its material, so it is not checked whether it collides with it, nor whether it has come out of it at the "
    "end of its step; the head is checked (as assembled and during assembly)",
    "countersunk heads (`countersunk`): they are not modeled (neither their conical seat nor whether they slip through "
    "the hole); their screw is left to review",
    "the joints one at a time: each joint is swept with the others at zero",
    "obstacles thinner than the assembly stretch (0.5 mm): between two positions looked at in a step, a thinner sheet "
    "may go unseen",
    "assembly is only tried with the joints at 0°: what goes in with a joint turned is not looked at",
    "other ways of assembling: only the straight path declared in each step is tried, and what moves in the same step "
    "is not checked against itself",
    "fits without clearance between parts of the same rigid group (a tongue in its slot): as assembled they cannot be "
    "told apart from two screwed faces in contact; they are only seen when taking them out during assembly (clearance "
    "of each step)",
    "“free at the end of the travel” is checked with the box of what moves against the shape of what is still in "
    "place: inside an open recess, touching nothing, already counts as outside",
    "the shape of the holes: it is looked at with rays around the axis in 16 directions; odd shapes (curved slots, "
    "holes with notches) may be measured wrong, and an open slot can only be told from an edge if there is material "
    "on both sides of the axis",
    "the nut: neither its place nor the room for the wrench",
    "cables and connectors, except for the `zones` the datasheet of a component declares: outside them it is not "
    "checked whether a cable fits or where it runs, and the zones are only checked as assembled and when turning each "
    "joint, not in the assembly steps",
    "the stress put in by closing a gap when tightening: a screw that closes the gap between what it joins "
    "(`data.connections[].gap_mm`) bends the part, and that is not calculated (it is left to review, "
    "`connection_with_gap`)",
    "whether it holds the load: how much thread is needed, and the pilot hole of a screw that threads into plastic or "
    "into an insert (that belongs to `holds`)",
    f"nothing is printed or assembled for real: everything is measured {ON_STEP}",
]


def umbrales(paso_pedido: float | None, holguras: list, teselado: tuple | None = None) -> dict:
    """Cada tolerancia con su origen; el paso del barrido, el pedido o el de serie; el mínimo de cada holgura
    declarada, con el origen que le da el conjunto; y con una pieza en STL, `teselado` = (tolerancia, ángulo) con que
    se tesela lo de OCCT que hace pareja con una malla."""
    out = {
        "collision_tolerance_mm3": {
            "value": TOLERANCIA_CHOQUE, "unit": "mm³", "origin": "tool_decision",
            "origin_detail": "common volume above which two bodies collide; faces that touch and a screw in its hole "
                              "of the same diameter give 0 in OCCT. 0.01 mm³ is a cube with a 0.22 mm side"},
        "contact_tolerance_mm3": {
            "value": TOLERANCIA_ROCE, "unit": "mm³", "origin": "tool_decision",
            "origin_detail": "common volume above which, without reaching the collision tolerance, two bodies are in "
                              "light contact (a tip that digs in, a press of microns): it is left to review, as "
                              "assembled, when turning or during assembly"},
        "max_connection_deviation_mm": {
            "value": DESVIO_MAX, "unit": "mm", "origin": "tool_decision",
            "origin_detail": "largest distance from the point under the head and from the tip of the screw to the "
                              "line of its fixing (the one in the datasheet, placed in the assembly): half the radial "
                              "clearance of an M2 in a Ø2.4 hole"},
        "step_deg": ({"value": paso_pedido, "unit": "°", "origin": "request",
                         "origin_detail": "step_deg from the request; the two limits and zero are looked at as "
                                           "well"}
                        if paso_pedido is not None else
                        {"value": PASO_GRADOS, "unit": "°", "origin": "tool_decision",
                         "origin_detail": "the largest default step: each joint uses the largest one, in tenths of a "
                                           f"degree between {PASO_MIN:g}° and {PASO_GRADOS:g}°, that keeps the arc of "
                                           "the tip below max_arc_mm (its own in data.sweep[].step_deg); the "
                                           "two limits and zero are looked at as well"}),
        "max_arc_mm": {
            "value": ARCO_MAX, "unit": "mm", "origin": "tool_decision",
            "origin_detail": "the most that the point of what turns farthest from the axis travels between two "
                              "angles looked at (upper bound: the farthest corner of the box of what turns); above "
                              "it, to review"},
        "assembly_step_stretch_mm": {
            "value": TRAMO_MONTAJE, "unit": "mm", "origin": "tool_decision",
            "origin_detail": "distance between two positions when taking out what each step moves; the end of the "
                              "travel is looked at as well"},
        "near_without_clearance_mm": {
            "value": CERCA, "unit": "mm", "origin": "proposal",
            "origin_detail": "two bodies that move with respect to each other (from different rigid groups) closer "
                              "than this without a declared clearance are left to review"},
        "screw_head_diameter": {
            "value": CABEZA_D, "unit": "× d", "origin": "proposal",
            "origin_detail": "ASSUMED: diameter of the head = 2 × the nominal one (about that of a `button_head` head; "
                              "not checked against the standard of each head)"},
        "max_seating_mm": {
            "value": ASIENTO_MAX, "unit": "mm", "origin": "tool_decision",
            "origin_detail": "the lower face of a screw head (its position_mm) farther than this from the first part "
                              "it goes through: the head does not rest on it and the screw does not hold"},
        "max_connection_gap_mm": {
            "value": HUECO_UNION_MAX, "unit": "mm", "origin": "tool_decision",
            "origin_detail": "gap a screw closes when tightened: what it joins, cut by the cylinder with the radius "
                              "of the head around its axis and ordered by the geometry from the head (not by the "
                              "order of `joins`); between every two in a row, the minimum distance, and the gap is the "
                              "sum. Below this it is taken as contact, it is the modeling tolerance; a larger gap is "
                              "closed by the screw bending the part and is left to review. If something in `joins` has "
                              "no material in that cylinder, the gap is not measured and is left to review "
                              "(`gap_not_measured`)"},
        "hole_search": {
            "value": BUSCA_AGUJERO, "unit": "× d", "origin": "tool_decision",
            "origin_detail": "the hole of a part that the axis of a screw goes through is searched for up to this "
                              "distance from the axis; farther away, the screw does not go through the part"},
        "nut_height": {
            "value": TUERCA_ALTO, "unit": "× d", "origin": "proposal",
            "origin_detail": "ASSUMED: height of the nut of a screw that threads into a nut = 0.8 × the nominal one "
                              "(about that of an ISO 4032; not checked). The screw fits if its length reaches the "
                              "thickness it goes through plus this"},
        "screw_head_height": {
            "value": CABEZA_H, "unit": "× d", "origin": "proposal",
            "origin_detail": "ASSUMED: height of a `button_head` head or one that is not stated = 0.8 × the nominal one "
                              "(not checked against the standard of each head)"},
        "socket_head_height": {
            "value": CABEZA_H_CILINDRICA, "unit": "× d", "origin": "proposal",
            "origin_detail": "ASSUMED: height of a `socket_head` head = 1 × the nominal one (about that of a DIN 912; "
                              "not checked)"},
    }
    if teselado is not None:
        out["tessellation_tolerance_mm"] = {
            "value": teselado[0], "unit": "mm", "origin": "tool_decision",
            "origin_detail": "measure's default: largest deviation of the mesh used to measure what comes from OCCT "
                              "(other STEP parts, datasheet envelopes, screws, zones) and is paired with an STL part; "
                              "what is measured in that pair may be off the exact value by up to this"}
        out["tessellation_angle_rad"] = {
            "value": teselado[1], "unit": "rad", "origin": "tool_decision",
            "origin_detail": "measure's default: largest angle between two consecutive triangles of that mesh"}
    for h in holguras:
        out[f"clearance_{h['name']}_mm"] = {"value": h["min_mm"], "unit": "mm", "origin": h["origin"],
                                            "origin_detail": h.get("origin_detail", "the clearance of the assembly")}
    return out


NO_CUBRE_MALLA = [
    "that an STL part does not cut through itself by less than 0.001 mm: it is checked that it is closed, oriented, "
    "made of a single body, with its cavities entirely inside and with no crossings between its triangles, but a "
    "crossing whose curve measures less than 0.001 mm is tolerated (the rounding of the STL to float32), and a "
    "triangle is not compared with those that share an edge with it (they would only touch if folded over it, which "
    "changes neither the volume nor the center), nor with those that share a vertex whose triangles, seen from its "
    "normal, go once around without overlapping (they only share the vertex), nor with those in its same plane that "
    "face the same way",
    "the part that each STL mesh represents: the polyhedron is measured as it is (its facets are the part); the chord "
    "error of whoever exported it is not known, and the measurements are those of the mesh, not those of the part it "
    "came from",
    "what comes from OCCT and is paired with an STL part (other STEP parts, the datasheet envelopes, the screws and "
    "the zones) is measured on its mesh, tessellated with the tolerance in thresholds.tessellation_tolerance_mm (flat "
    "faces come out exact): a distance in that pair carries ± that tolerance, and a common volume, some bounds; what "
    "cannot be decided with that is left to review (clearance_undecided, volume_undecided, seating_undecided), "
    "and a light contact (less than 0.01 mm³ in common) that the tessellation hides is not noted down. That OCCT's "
    "tessellation is not off by more than that tolerance has been measured on cylinders, cones, spheres, tori and one "
    "test B-spline face, not in each command; the pairs with only STEP are measured with OCCT, exact",
    "the holes of an STL part: the center and the diameter come from fitting a circle to each contour of the cut "
    "through the plane of the screw; a contour that is not a circle (a slot, a hole with fewer than 12 sides) does "
    "not count as a hole: if the screw steps on it, the receipt says that the opening is not round "
    "(opening_not_round), without how far off it is; and the material around the axis is looked at with a 256-sided "
    "cylinder that encloses the one of its radius",
]


def alcance(medido: dict | None, en_malla: int = 0, parado: tuple | None = None, muestreados=()) -> dict:
    """medido = {piezas, componentes, tornillos} si se llegó a medir; None si la petición se paró antes. `en_malla`:
    cuántas de las piezas llegaron en STL (con alguna, el alcance dice lo del motor de malla). `parado` = (paso,
    cuerpos) si el motor de malla no pudo medir y la orden se paró en ese paso (mesh_not_evaluable). `muestreados`: lo
    teselado cuyo desvío se midió por muestreo (data.mesh_engine.sampled_deviation)."""
    corte = [] if parado is None else [
        f"{parado[0]} and everything that comes after: the mesh engine could not measure {parado[1]} and the command "
        "stopped there; what is in `data` is what was measured before"]
    if muestreados:
        cuerpos = " and ".join(dict.fromkeys(x["body"] for x in muestreados))
        peor = str(max(x["measured_deviation_mm"] for x in muestreados))
        corte.append(f"that the tessellated mesh of {cuerpos} is not off its shape by more than the tolerance: OCCT "
                     "does not give it (its measure, Deflection, does not go down when refining), so it has been "
                     "measured by sampling, which is not a bound (points of the mesh projected onto its curved faces, "
                     f"up to {peor} mm, and up to half the tolerance is accepted: "
                     "data.mesh_engine.sampled_deviation); a point that was not looked at may be farther off")
    if medido is None:
        return {"measured_on": "nothing: the request was stopped before measuring (the assembly, what it names or "
                                "its datasheets)",
                "does_not_cover": [*corte, "the whole assembly: it was never measured",
                             "what happens between two angles of the sweep", *NO_CUBRE]}
    arco = medido.get("max_arc_mm")
    entre = ("what happens between two angles of the sweep: single angles are looked at, and between two angles "
             f"looked at the tip of what turns travels {_num(arco)} mm at most (the default limit is {_num(ARCO_MAX)} "
             "mm, data.sweep[].max_arc_mm): an obstacle thinner than that may go unseen"
             if arco is not None else
             "what happens between two angles of the sweep (there are no joints to sweep in this assembly; the "
             f"default limit of the arc between two angles looked at is {_num(ARCO_MAX)} mm)")
    if en_malla:
        en_step = medido["parts"] - en_malla
        return {"measured_on": f"parts as STL meshes (the polyhedron as it is, with manifold3d): {en_malla}; exact solids "
                                f"of parts (STEP read with OCCT): {en_step}; envelopes of components built from their "
                                f"datasheet: {medido['components']}; screws drawn from their designation: "
                                f"{medido['screws']}; as assembled, in the sweep of each joint and along each "
                                "assembly step; each pair with a mesh in it, on meshes (data.mesh_engine)",
                "does_not_cover": [*corte, entre, *NO_CUBRE_MALLA,
                             *(x.replace(ON_STEP, ON_STL) for x in NO_CUBRE)]}
    return {"measured_on": f"exact solids of parts (STEP read with OCCT): {medido['parts']}; envelopes of components "
                            f"built from their datasheet: {medido['components']}; screws drawn from their "
                            f"designation: {medido['screws']}; as assembled, in the sweep of each joint and along "
                            "each assembly step",
            "does_not_cover": [entre, *NO_CUBRE]}


__all__ = ["BIBLIOTECAS_MALLA", "herramientas", "umbrales", "alcance"]
