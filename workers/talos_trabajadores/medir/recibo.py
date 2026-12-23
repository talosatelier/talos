"""Las partes del recibo de «medir» que no son el veredicto: herramientas con su versión, umbrales con su origen del
enumerado del esquema y alcance."""

from __future__ import annotations

import importlib.metadata as md
import platform

from .. import __version__

TOLERANCIA_MALLA = 0.01        # mm, la de serie
ANGULAR_MALLA = 0.1            # rad
MUESTRA_VERTICES = 2000
# Los gramos de la pieza del laminado pueden pasar de volumen × densidad hasta esta fracción (masa_incoherente). ~3× lo
# medido el 29-11-2026 con Bambu Studio 02.08.02.61: cubo de 20 al 100 % de relleno en el proyecto neutro X1C, 9,90 g
# frente a 8 cm³ × 1,26 g/cm³ = 10,08 g (−1,8 %).
TOLERANCIA_MACIZO = 0.05
# paquete instalado → nombre en el recibo
BIBLIOTECAS = {"cadquery": "cadquery", "cadquery-ocp": "OCP", "trimesh": "trimesh", "numpy": "numpy"}
# con la pieza en STL (comun/malla): ni OCCT ni trimesh
BIBLIOTECAS_MALLA = {"numpy": "numpy", "scipy": "scipy"}
NO_CUBRE_MALLA = [
    "que la malla no se corte a sí misma por menos de 0,001 mm: se mira que sea cerrada, orientada, de un cuerpo, con "
    "los huecos enteros dentro y sin cruces entre sus triángulos, pero un cruce cuya curva mide menos de 0,001 mm se "
    "tolera (el redondeo del STL a float32) y no se compara un triángulo con los que comparten una arista con él (solo "
    "se tocarían plegados sobre él, lo que no cambia el volumen ni el centro), ni con los que comparten un vértice "
    "cuyos triángulos, vistos desde su normal, dan una vuelta sin pisarse (solo comparten el vértice), ni con los de "
    "su mismo plano que miran al mismo lado",
    "la pieza que la malla aproxima: se mide el poliedro tal cual (sus facetas son la pieza); el error de cuerda de "
    "quien la exportó no se conoce",
]
NO_CUBRE = [
    "centro de masas e inercia con densidad uniforme: una pieza con perímetros y relleno no reparte así su masa",
    "que el recibo de impresión sea auténtico: se mira su forma y que laminó esta malla (huella), no quién lo escribió",
    "la pieza impresa: todo se mide sobre el STEP, la malla y el recibo del laminado, nada se ha impreso ni pesado",
    "un laminado que pesa de menos (relleno bajo, partes que faltan): masa_incoherente solo mira que los gramos de la "
    "pieza no pasen de los de la pieza maciza",
]


def herramientas(bibliotecas: dict | None = None) -> list:
    """El paquete, Python y las bibliotecas que intervienen (las de serie, BIBLIOTECAS; las que no están instaladas no
    se listan)."""
    out = [{"nombre": "talos_trabajadores", "version": __version__},
           {"nombre": "python", "version": platform.python_version()}]
    for paquete, nombre in (BIBLIOTECAS if bibliotecas is None else bibliotecas).items():
        try:
            out.append({"nombre": nombre, "version": md.version(paquete)})
        except md.PackageNotFoundError:
            pass
    return out


def umbrales(tolerancia: float | None, generada: bool | None, area_mm2: float | None, con_masa: bool = False) -> dict:
    """La tolerancia de la malla (la pedida o la de serie) y, según lo que se hizo con la malla, el ángulo con que se
    generó o lo que se admite al compararla con el sólido; con un recibo de impresión, la tolerancia de la masa
    maciza."""
    out = {"tolerancia_malla_mm": {"valor": tolerancia, "unidad": "mm", "origen": "peticion",
                                   "detalle_origen": "tolerancia_malla_mm de la petición"} if tolerancia is not None
           else {"valor": TOLERANCIA_MALLA, "unidad": "mm", "origen": "decision_herramienta",
                 "detalle_origen": "la de serie de medir: por debajo de la resolución a la que Bambu Studio simplifica "
                                   "los contornos al laminar (resolution 0,012 mm en el proyecto neutro X1C); más fina "
                                   "solo da más triángulos"}}
    if generada:
        out["tolerancia_angular_malla_rad"] = {
            "valor": ANGULAR_MALLA, "unidad": "rad", "origen": "decision_herramienta",
            "detalle_origen": "ángulo máximo entre segmentos de la teselación (BRepMesh), el de serie de CadQuery"}
    elif generada is False:
        tol = TOLERANCIA_MALLA if tolerancia is None else tolerancia
        out["tolerancia_volumen_malla_mm3"] = {
            "valor": round(area_mm2 * tol, 6), "unidad": "mm³", "origen": "derivado",
            "detalle_origen": "área del sólido × tolerancia_malla_mm: lo que cambia el volumen si toda la superficie "
                              "se corre la tolerancia"}
        out["muestra_vertices_malla"] = {
            "valor": MUESTRA_VERTICES, "unidad": "vértices", "origen": "decision_herramienta",
            "detalle_origen": "vértices de la malla dada (todos si hay menos, repartidos por su número) cuya distancia "
                              "a la superficie del sólido se mide"}
    if con_masa:
        out["tolerancia_masa_maciza"] = {
            "valor": TOLERANCIA_MACIZO, "unidad": "fracción", "origen": "medido",
            "detalle_origen": "lo que los gramos de la pieza del laminado pueden pasar de volumen del sólido × densidad "
                              "del filamento: ~3× el desvío medido con Bambu Studio 02.08.02.61 (cubo de 20 al 100 % "
                              "de relleno, proyecto neutro X1C: 9,90 g frente a 10,08 g, −1,8 %)"}
    return out


def umbrales_malla(con_masa: bool) -> dict:
    """Con la pieza en STL no hay tolerancia de malla (la malla es la pieza): solo, con un recibo de impresión, la
    tolerancia de la masa maciza."""
    return {k: v for k, v in umbrales(None, None, None, con_masa).items() if k == "tolerancia_masa_maciza"}


def alcance(solido: str, malla: dict | None, impresion: str | None, codigo: str, leido: bool,
            es_stl: bool = False) -> dict:
    if not leido:
        return {"medido_sobre": f"nada: la petición se paró antes de leer el sólido {solido}",
                "no_cubre": ["el sólido: no se llegó a leer", *NO_CUBRE]}
    if es_stl:
        sobre = (f"la malla STL {solido} como poliedro cerrado (volumen, caja, centro de masas e inercia exactos del "
                 "poliedro, sin muestrear ni pasar por OCCT); la malla con huella es la propia pieza")
        if impresion and codigo == "medido":
            sobre += f"; la masa, de los gramos de la pieza del recibo de impresión {impresion}, que laminó esa malla"
        return {"medido_sobre": sobre,
                "no_cubre": [*NO_CUBRE_MALLA, *(x.replace("sobre el STEP, la malla", "sobre la malla")
                                                for x in NO_CUBRE)]}
    sobre = f"el sólido exacto de {solido}, leído con OCCT (volumen, caja, centro de masas e inercia)"
    no_cubre = list(NO_CUBRE)
    if malla and not malla["generada"]:
        sobre += f", y la malla {malla['ruta']} comparada con él"
        no_cubre.append("la malla entre sus vértices: se miran su caja, su volumen y la distancia de una muestra de sus "
                        "vértices a la superficie del sólido, no los puntos de dentro de cada triángulo")
    elif malla:
        sobre += f", y su malla {malla['ruta']} sacada con OCCT"
    if impresion and codigo == "medido":
        sobre += (f"; la masa, de los gramos de la pieza del recibo de impresión {impresion}, que laminó "
                  + ("este mismo STEP" if malla and malla["generada"] else "esa malla"))
    if malla and malla.get("cerrada") is False:
        no_cubre.append("la malla no es cerrada (aristas con un solo triángulo): el laminador puede leerla distinto")
    return {"medido_sobre": sobre, "no_cubre": no_cubre}
