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
CABEZAS = {"cilindrica": (CABEZA_D, CABEZA_H_CILINDRICA), "alomada": (CABEZA_D, CABEZA_H), "avellanada": None}
# La cabeza tiene que apoyar en la primera pieza que atraviesa: su cara de abajo (`posicion_mm`) a no más de esto de
# ella. Una décima de lo que separa dos capas de 0,1 mm a medias: lo que cabe en el redondeo de un STEP, no un hueco.
ASIENTO_MAX = 0.05                 # mm
# Alto de la tuerca supuesta cuando el tornillo rosca en una tuerca: 0,8 × d (del orden de una ISO 4032; sin comprobar)
TUERCA_ALTO = 0.8                  # × d
# Hasta dónde se busca el agujero de una pieza alrededor del eje de un tornillo: 3 × d (un M2, 6 mm)
BUSCA_AGUJERO = 3.0                # × d
# Hueco a lo largo del eje de un tornillo entre lo que une (encargo D1) por encima del cual queda a mirar
# (`union_con_hueco`): por debajo se toma por contacto, es la tolerancia de modelado; un hueco mayor lo cierra el
# tornillo doblando la pieza
HUECO_UNION_MAX = 0.05             # mm

# Con una pieza en STL (encaja/malla.py)
BIBLIOTECAS_MALLA = {**BIBLIOTECAS, "scipy": "scipy", "manifold3d": "manifold3d"}

# What the last line of NO_CUBRE says everything is measured on, and what it says instead when a part comes as an STL
ON_STEP = "on the STEP files and the datasheets"
ON_STL = "on the STEP files, the STL meshes and the datasheets"

NO_CUBRE = [
    "the real shape of the bought components: their envelope is the boxes and cylinders of their datasheet",
    "the heads of the screws: they are an assumed cylinder (Ø 2·d, height 0.8·d for `alomada` or not stated, 1·d for "
    "`cilindrica`), and the shank a smooth cylinder of nominal Ø, without a thread",
    "the shank of a screw against the component it clamps or goes through: the datasheet does not draw its holes, so "
    "it is not checked whether it collides with it, nor whether it has come out of it at the end of its step; the "
    "head is checked (as assembled, when turning and during assembly) and, if the datasheet declares the clearance "
    "hole, its diameter",
    "the shank of a screw against the printed part it threads into (the last one in `une`, without a nut): it has to "
    "go into its material, so it is not checked whether it collides with it, nor whether it has come out of it at the "
    "end of its step; the head is checked (as assembled and during assembly)",
    "countersunk heads (`avellanada`): they are not modeled (neither their conical seat nor whether they slip through "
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
    "cables and connectors, except for the `zonas` the datasheet of a component declares: outside them it is not "
    "checked whether a cable fits or where it runs, and the zones are only checked as assembled and when turning each "
    "joint, not in the assembly steps",
    "the stress put in by closing a gap when tightening: a screw that closes the gap between what it joins "
    "(`datos.uniones[].hueco_mm`) bends the part, and that is not calculated (it is left to review, "
    "`union_con_hueco`)",
    "whether it holds the load: how much thread is needed, and the pilot hole of a screw that threads into plastic or "
    "into an insert (that belongs to `aguanta`)",
    f"nothing is printed or assembled for real: everything is measured {ON_STEP}",
]


def umbrales(paso_pedido: float | None, holguras: list, teselado: tuple | None = None) -> dict:
    """Cada tolerancia con su origen; el paso del barrido, el pedido o el de serie; el mínimo de cada holgura
    declarada, con el origen que le da el conjunto; y con una pieza en STL, `teselado` = (tolerancia, ángulo) con que
    se tesela lo de OCCT que hace pareja con una malla."""
    out = {
        "tolerancia_choque_mm3": {
            "valor": TOLERANCIA_CHOQUE, "unidad": "mm³", "origen": "decision_herramienta",
            "detalle_origen": "common volume above which two bodies collide; faces that touch and a screw in its hole "
                              "of the same diameter give 0 in OCCT. 0.01 mm³ is a cube with a 0.22 mm side"},
        "tolerancia_roce_mm3": {
            "valor": TOLERANCIA_ROCE, "unidad": "mm³", "origen": "decision_herramienta",
            "detalle_origen": "common volume above which, without reaching the collision tolerance, two bodies are in "
                              "light contact (a tip that digs in, a press of microns): it is left to review, as "
                              "assembled, when turning or during assembly"},
        "desvio_max_union_mm": {
            "valor": DESVIO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "largest distance from the point under the head and from the tip of the screw to the "
                              "line of its fixing (the one in the datasheet, placed in the assembly): half the radial "
                              "clearance of an M2 in a Ø2.4 hole"},
        "paso_grados": ({"valor": paso_pedido, "unidad": "°", "origen": "peticion",
                         "detalle_origen": "paso_grados from the request; the two limits and zero are looked at as "
                                           "well"}
                        if paso_pedido is not None else
                        {"valor": PASO_GRADOS, "unidad": "°", "origen": "decision_herramienta",
                         "detalle_origen": "the largest default step: each joint uses the largest one, in tenths of a "
                                           f"degree between {PASO_MIN:g}° and {PASO_GRADOS:g}°, that keeps the arc of "
                                           "the tip below arco_max_mm (its own in datos.barrido[].paso_grados); the "
                                           "two limits and zero are looked at as well"}),
        "arco_max_mm": {
            "valor": ARCO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "the most that the point of what turns farthest from the axis travels between two "
                              "angles looked at (upper bound: the farthest corner of the box of what turns); above "
                              "it, to review"},
        "tramo_montaje_mm": {
            "valor": TRAMO_MONTAJE, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "distance between two positions when taking out what each step moves; the end of the "
                              "travel is looked at as well"},
        "cerca_sin_holgura_mm": {
            "valor": CERCA, "unidad": "mm", "origen": "propuesta",
            "detalle_origen": "two bodies that move with respect to each other (from different rigid groups) closer "
                              "than this without a declared clearance are left to review"},
        "cabeza_tornillo_diametro": {
            "valor": CABEZA_D, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "ASSUMED: diameter of the head = 2 × the nominal one (about that of an `alomada` head; "
                              "not checked against the standard of each head)"},
        "asiento_max_mm": {
            "valor": ASIENTO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "the lower face of a screw head (its posicion_mm) farther than this from the first part "
                              "it goes through: the head does not rest on it and the screw does not hold"},
        "hueco_union_max_mm": {
            "valor": HUECO_UNION_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "gap a screw closes when tightened: what it joins, cut by the cylinder with the radius "
                              "of the head around its axis and ordered by the geometry from the head (not by the "
                              "order of `une`); between every two in a row, the minimum distance, and the gap is the "
                              "sum. Below this it is taken as contact, it is the modeling tolerance; a larger gap is "
                              "closed by the screw bending the part and is left to review. If something in `une` has "
                              "no material in that cylinder, the gap is not measured and is left to review "
                              "(`hueco_sin_medir`)"},
        "busca_agujero": {
            "valor": BUSCA_AGUJERO, "unidad": "× d", "origen": "decision_herramienta",
            "detalle_origen": "the hole of a part that the axis of a screw goes through is searched for up to this "
                              "distance from the axis; farther away, the screw does not go through the part"},
        "tuerca_alto": {
            "valor": TUERCA_ALTO, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "ASSUMED: height of the nut of a screw that threads into a nut = 0.8 × the nominal one "
                              "(about that of an ISO 4032; not checked). The screw fits if its length reaches the "
                              "thickness it goes through plus this"},
        "cabeza_tornillo_alto": {
            "valor": CABEZA_H, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "ASSUMED: height of an `alomada` head or one that is not stated = 0.8 × the nominal one "
                              "(not checked against the standard of each head)"},
        "cabeza_cilindrica_alto": {
            "valor": CABEZA_H_CILINDRICA, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "ASSUMED: height of a `cilindrica` head = 1 × the nominal one (about that of a DIN 912; "
                              "not checked)"},
    }
    if teselado is not None:
        out["tolerancia_teselado_mm"] = {
            "valor": teselado[0], "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "medir's default: largest deviation of the mesh used to measure what comes from OCCT "
                              "(other STEP parts, datasheet envelopes, screws, zones) and is paired with an STL part; "
                              "what is measured in that pair may be off the exact value by up to this"}
        out["angular_teselado_rad"] = {
            "valor": teselado[1], "unidad": "rad", "origen": "decision_herramienta",
            "detalle_origen": "medir's default: largest angle between two consecutive triangles of that mesh"}
    for h in holguras:
        out[f"holgura_{h['nombre']}_mm"] = {"valor": h["minimo_mm"], "unidad": "mm", "origen": h["origen"],
                                            "detalle_origen": h.get("detalle_origen", "the clearance of the assembly")}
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
    "the zones) is measured on its mesh, tessellated with the tolerance in umbrales.tolerancia_teselado_mm (flat "
    "faces come out exact): a distance in that pair carries ± that tolerance, and a common volume, some bounds; what "
    "cannot be decided with that is left to review (holgura_sin_decidir, volumen_sin_decidir, asiento_sin_decidir), "
    "and a light contact (less than 0.01 mm³ in common) that the tessellation hides is not noted down. That OCCT's "
    "tessellation is not off by more than that tolerance has been measured on cylinders, cones, spheres, tori and one "
    "test B-spline face, not in each command; the pairs with only STEP are measured with OCCT, exact",
    "the holes of an STL part: the center and the diameter come from fitting a circle to each contour of the cut "
    "through the plane of the screw; a contour that is not a circle (a slot, a hole with fewer than 12 sides) does "
    "not count as a hole: if the screw steps on it, the receipt says that the opening is not round "
    "(abertura_no_redonda), without how far off it is; and the material around the axis is looked at with a 256-sided "
    "cylinder that encloses the one of its radius",
]


def alcance(medido: dict | None, en_malla: int = 0, parado: tuple | None = None, muestreados=()) -> dict:
    """medido = {piezas, componentes, tornillos} si se llegó a medir; None si la petición se paró antes. `en_malla`:
    cuántas de las piezas llegaron en STL (con alguna, el alcance dice lo del motor de malla). `parado` = (paso,
    cuerpos) si el motor de malla no pudo medir y la orden se paró en ese paso (malla_no_evaluable). `muestreados`: lo
    teselado cuyo desvío se midió por muestreo (datos.motor_de_malla.desvio_por_muestreo)."""
    corte = [] if parado is None else [
        f"{parado[0]} and everything that comes after: the mesh engine could not measure {parado[1]} and the command "
        "stopped there; what is in `datos` is what was measured before"]
    if muestreados:
        cuerpos = " and ".join(dict.fromkeys(x["cuerpo"] for x in muestreados))
        peor = str(max(x["desvio_medido_mm"] for x in muestreados))
        corte.append(f"that the tessellated mesh of {cuerpos} is not off its shape by more than the tolerance: OCCT "
                     "does not give it (its measure, Deflection, does not go down when refining), so it has been "
                     "measured by sampling, which is not a bound (points of the mesh projected onto its curved faces, "
                     f"up to {peor} mm, and up to half the tolerance is accepted: "
                     "datos.motor_de_malla.desvio_por_muestreo); a point that was not looked at may be farther off")
    if medido is None:
        return {"medido_sobre": "nothing: the request was stopped before measuring (the assembly, what it names or "
                                "its datasheets)",
                "no_cubre": [*corte, "the whole assembly: it was never measured",
                             "what happens between two angles of the sweep", *NO_CUBRE]}
    arco = medido.get("arco_max_mm")
    entre = ("what happens between two angles of the sweep: single angles are looked at, and between two angles "
             f"looked at the tip of what turns travels {_num(arco)} mm at most (the default limit is {_num(ARCO_MAX)} "
             "mm, datos.barrido[].arco_max_mm): an obstacle thinner than that may go unseen"
             if arco is not None else
             "what happens between two angles of the sweep (there are no joints to sweep in this assembly; the "
             f"default limit of the arc between two angles looked at is {_num(ARCO_MAX)} mm)")
    if en_malla:
        en_step = medido["piezas"] - en_malla
        return {"medido_sobre": f"parts as STL meshes (the polyhedron as it is, with manifold3d): {en_malla}; exact solids "
                                f"of parts (STEP read with OCCT): {en_step}; envelopes of components built from their "
                                f"datasheet: {medido['componentes']}; screws drawn from their designation: "
                                f"{medido['tornillos']}; as assembled, in the sweep of each joint and along each "
                                "assembly step; each pair with a mesh in it, on meshes (datos.motor_de_malla)",
                "no_cubre": [*corte, entre, *NO_CUBRE_MALLA,
                             *(x.replace(ON_STEP, ON_STL) for x in NO_CUBRE)]}
    return {"medido_sobre": f"exact solids of parts (STEP read with OCCT): {medido['piezas']}; envelopes of components "
                            f"built from their datasheet: {medido['componentes']}; screws drawn from their "
                            f"designation: {medido['tornillos']}; as assembled, in the sweep of each joint and along "
                            "each assembly step",
            "no_cubre": [entre, *NO_CUBRE]}


__all__ = ["BIBLIOTECAS_MALLA", "herramientas", "umbrales", "alcance"]
