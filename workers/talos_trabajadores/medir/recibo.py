"""Las partes del recibo de «medir» que no son el veredicto: herramientas con su versión, umbrales con su origen del
enumerado del esquema y alcance."""

from __future__ import annotations

import importlib.metadata as md
import platform

from .. import __version__

TOLERANCIA_MALLA = 0.01        # mm, la de serie
ANGULAR_MALLA = 0.1            # rad
MUESTRA_VERTICES = 2000
# Los gramos de la pieza del laminado pueden pasar de volumen × densidad hasta esta fracción (inconsistent_mass). ~3× lo
# medido el 29-11-2026 con Bambu Studio 02.08.02.61: cubo de 20 al 100 % de relleno en el proyecto neutro X1C, 9,90 g
# frente a 8 cm³ × 1,26 g/cm³ = 10,08 g (−1,8 %).
TOLERANCIA_MACIZO = 0.05
# paquete instalado → nombre en el recibo
BIBLIOTECAS = {"cadquery": "cadquery", "cadquery-ocp": "OCP", "trimesh": "trimesh", "numpy": "numpy"}
# con la pieza en STL (comun/mesh): ni OCCT ni trimesh
BIBLIOTECAS_MALLA = {"numpy": "numpy", "scipy": "scipy"}
NO_CUBRE_MALLA = [
    "that the mesh does not cut through itself by less than 0.001 mm: it is checked that it is closed, oriented, "
    "made of a single body, with its cavities entirely inside and with no crossings between its triangles, but a "
    "crossing whose curve measures less than 0.001 mm is tolerated (the rounding of the STL to float32), and a "
    "triangle is not compared with those that share an edge with it (they would only touch if folded over it, which "
    "changes neither the volume nor the center), nor with those that share a vertex whose triangles, seen from its "
    "normal, go once around without overlapping (they only share the vertex), nor with those in its same plane that "
    "face the same way",
    "the part that the mesh approximates: the polyhedron is measured as it is (its facets are the part); the chord "
    "error of whoever exported it is not known",
]
NO_CUBRE = [
    "center of mass and inertia with uniform density: a part with perimeters and infill does not spread its mass "
    "that way",
    "that the print receipt is authentic: its shape is checked, and that it sliced this mesh (fingerprint), not who "
    "wrote it",
    "the printed part: everything is measured on the STEP, the mesh and the slicing receipt, nothing has been "
    "printed or weighed",
    "a slicing result that weighs too little (low infill, missing regions): inconsistent_mass only checks that the "
    "grams of the part do not exceed those of the fully solid part",
]


def herramientas(bibliotecas: dict | None = None) -> list:
    """El paquete, Python y las bibliotecas que intervienen (las de serie, BIBLIOTECAS; las que no están instaladas no
    se listan)."""
    out = [{"name": "talos_trabajadores", "version": __version__},
           {"name": "python", "version": platform.python_version()}]
    for paquete, nombre in (BIBLIOTECAS if bibliotecas is None else bibliotecas).items():
        try:
            out.append({"name": nombre, "version": md.version(paquete)})
        except md.PackageNotFoundError:
            pass
    return out


def umbrales(tolerancia: float | None, generada: bool | None, area_mm2: float | None, con_masa: bool = False) -> dict:
    """La tolerancia de la malla (la pedida o la de serie) y, según lo que se hizo con la malla, el ángulo con que se
    generó o lo que se admite al compararla con el sólido; con un recibo de impresión, la tolerancia de la masa
    maciza."""
    out = {"mesh_tolerance_mm": {"value": tolerancia, "unit": "mm", "origin": "request",
                                   "origin_detail": "mesh_tolerance_mm from the request"} if tolerancia is not None
           else {"value": TOLERANCIA_MALLA, "unit": "mm", "origin": "tool_decision",
                 "origin_detail": "measure's default: below the resolution to which Bambu Studio simplifies the "
                                   "contours when slicing (resolution 0.012 mm in the neutral X1C project); a finer "
                                   "one only gives more triangles"}}
    if generada:
        out["mesh_angular_tolerance_rad"] = {
            "value": ANGULAR_MALLA, "unit": "rad", "origin": "tool_decision",
            "origin_detail": "largest angle between segments of the tessellation (BRepMesh), CadQuery's default"}
    elif generada is False:
        tol = TOLERANCIA_MALLA if tolerancia is None else tolerancia
        out["mesh_volume_tolerance_mm3"] = {
            "value": round(area_mm2 * tol, 6), "unit": "mm³", "origin": "derived",
            "origin_detail": "area of the solid × mesh_tolerance_mm: how much the volume changes if the whole "
                              "surface shifts by the tolerance"}
        out["mesh_vertex_sample"] = {
            "value": MUESTRA_VERTICES, "unit": "vertices", "origin": "tool_decision",
            "origin_detail": "vertices of the given mesh (all of them if there are fewer, spread by their number) "
                              "whose distance to the surface of the solid is measured"}
    if con_masa:
        out["solid_mass_tolerance"] = {
            "value": TOLERANCIA_MACIZO, "unit": "fraction", "origin": "measured",
            "origin_detail": "how much the grams of the part in the slicing result may exceed the volume of the "
                              "solid × the filament density: ~3× the deviation measured with Bambu Studio "
                              "02.08.02.61 (20 mm cube at 100% infill, neutral X1C project: 9.90 g against 10.08 "
                              "g, −1.8%)"}
    return out


def umbrales_malla(con_masa: bool) -> dict:
    """Con la pieza en STL no hay tolerancia de malla (la malla es la pieza): solo, con un recibo de impresión, la
    tolerancia de la masa maciza."""
    return {k: v for k, v in umbrales(None, None, None, con_masa).items() if k == "solid_mass_tolerance"}


def alcance(solido: str, malla: dict | None, impresion: str | None, codigo: str, leido: bool,
            es_stl: bool = False) -> dict:
    if not leido:
        return {"measured_on": f"nothing: the request was stopped before the solid {solido} was read",
                "does_not_cover": ["the solid: it was never read", *NO_CUBRE]}
    if es_stl:
        sobre = (f"the STL mesh {solido} as a closed polyhedron (exact volume, bounding box, center of mass and "
                 "inertia of the polyhedron, without sampling and without going through OCCT); the fingerprinted "
                 "mesh is the part itself")
        if impresion and codigo == "measured":
            sobre += f"; the mass, from the grams of the part in the print receipt {impresion}, which sliced that mesh"
        return {"measured_on": sobre,
                "does_not_cover": [*NO_CUBRE_MALLA, *(x.replace("on the STEP, the mesh", "on the mesh")
                                                for x in NO_CUBRE)]}
    sobre = f"the exact solid of {solido}, read with OCCT (volume, bounding box, center of mass and inertia)"
    no_cubre = list(NO_CUBRE)
    if malla and not malla["generated"]:
        sobre += f", and the mesh {malla['path']} compared with it"
        no_cubre.append("the mesh between its vertices: its bounding box, its volume and the distance from a sample "
                        "of its vertices to the surface of the solid are checked, not the points inside each "
                        "triangle")
    elif malla:
        sobre += f", and its mesh {malla['path']} made with OCCT"
    if impresion and codigo == "measured":
        sobre += (f"; the mass, from the grams of the part in the print receipt {impresion}, which sliced "
                  + ("this same STEP" if malla and malla["generated"] else "that mesh"))
    if malla and malla.get("closed") is False:
        no_cubre.append("the mesh is not closed (edges with only one triangle): the slicer may read it differently")
    return {"measured_on": sobre, "does_not_cover": no_cubre}
