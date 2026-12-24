"""El sólido con CadQuery / OCCT: leer el STEP, contar lo que trae, medirlo (volumen, caja, centro de masas e inercia
con densidad uniforme), sacar su malla STL y comprobar que una malla es de él. Lo importan medir (siempre) y se_imprime
(solo si le llega una pieza en STEP): laminar un STL no paga el arranque de cadquery. Los paros llevan los códigos de
medir; se_imprime los traduce al suyo.

Al importarse, cadquery importa ezdxf, que escribe su caché de fuentes en XDG_CACHE_HOME o ~/.cache: se le da una
carpeta temporal solo mientras se importa (≈ 0,1 s más) y se borra, para que el trabajador no escriba en el HOME de
quien lo lanza."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.gp import gp_Pnt
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound

from .codigos import Parada


def _importar_cadquery():
    antes = os.environ.get("XDG_CACHE_HOME")
    with tempfile.TemporaryDirectory(prefix="talos_medir_cache_") as cache:
        os.environ["XDG_CACHE_HOME"] = cache
        try:
            import cadquery
        finally:
            if antes is None:
                os.environ.pop("XDG_CACHE_HOME", None)
            else:
                os.environ["XDG_CACHE_HOME"] = antes
    return cadquery


cq = _importar_cadquery()

FIN_STEP = b"END-ISO-10303-21;"
DECIMALES = 6                  # mm, mm³, mm²: muy por debajo de lo que se imprime y por encima del ruido de OCCT


def _todas(forma, tipo) -> list:
    e, out = TopExp_Explorer(forma, tipo), []
    while e.More():
        out.append(e.Current())
        e.Next()
    return out


def leer_step(camino: Path):
    """La forma del STEP, o Parada("unreadable_solid") con el motivo: cortado (no acaba en END-ISO-10303-21;, que
    cierra todo fichero de intercambio ISO 10303-21), OCCT no lo lee o no saca ninguna forma de él."""
    with open(camino, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 1024))
        cola = f.read().rstrip()
    if not cola.endswith(FIN_STEP):
        raise Parada("unreadable_solid", reason="the file ends before “END-ISO-10303-21;” (it is cut short)")
    try:
        lector = STEPControl_Reader()
        estado = lector.ReadFile(str(camino))
        if estado != IFSelect_RetDone:
            raise Parada("unreadable_solid", reason=f"OCCT does not read it ({estado.name})")
        if lector.TransferRoots() == 0:
            raise Parada("unreadable_solid", reason="OCCT gets no shape out of it")
        forma = lector.OneShape()
    except Parada:
        raise
    except Exception as e:  # noqa: BLE001 — un error de OCCT al leer es un STEP ilegible, no un trabajo caído
        raise Parada("unreadable_solid", reason=f"OCCT fails to read it ({type(e).__name__}: {str(e)[:200]})") from e
    if forma is None or forma.IsNull():
        raise Parada("unreadable_solid", reason="OCCT gets no shape out of it")
    return forma


def contar(forma) -> dict:
    """{solidos, caras, cerrado}: cerrado = trae algún sólido y todas las cáscaras de sus sólidos están cerradas."""
    solidos = _todas(forma, TopAbs_SOLID)
    cerrado = bool(solidos) and all(BRep_Tool.IsClosed_s(c) for s in solidos for c in _todas(s, TopAbs_SHELL))
    return {"solids": len(solidos), "faces": len(_todas(forma, TopAbs_FACE)), "closed": cerrado}


def un_solido(forma):
    """El único sólido de la forma, cerrado, válido y con volumen > 0; si no, Parada con several_solids o
    solid_not_closed."""
    solidos = _todas(forma, TopAbs_SOLID)
    if len(solidos) > 1:
        raise Parada("several_solids", n=len(solidos))
    if not solidos:
        raise Parada("solid_not_closed", reason=f"it has no solid, only {len(_todas(forma, TopAbs_FACE))} faces in "
                                                 f"{len(_todas(forma, TopAbs_SHELL))} shells")
    solido = TopoDS.Solid_s(solidos[0])
    if not all(BRep_Tool.IsClosed_s(c) for c in _todas(solido, TopAbs_SHELL)):
        raise Parada("solid_not_closed", reason="the shell of the solid has free edges")
    if not BRepCheck_Analyzer(solido).IsValid():
        raise Parada("solid_not_closed", reason="OCCT says it is not valid (BRepCheck)")
    volumen = _propiedades(solido).Mass()
    if not volumen > 0:
        raise Parada("solid_not_closed", reason=f"its volume is {volumen:.6g} mm³")
    return solido


def _propiedades(solido) -> GProp_GProps:
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(solido, g)
    return g


def _r(x: float) -> float:
    return round(float(x), DECIMALES) + 0.0                     # + 0.0: sin −0.0


def medidas(solido) -> dict:
    """Volumen (mm³), caja exacta (mm), centro de masas (mm), giro² = tensor de inercia respecto al centro de masas /
    volumen (mm², con los productos de inercia con su signo: −∫(x − cx)(y − cy) dV / V) y área (mm²)."""
    g = _propiedades(solido)
    v, c, m = g.Mass(), g.CentreOfMass(), g.MatrixOfInertia()
    caja = Bnd_Box()
    BRepBndLib.AddOptimal_s(solido, caja, False, False)
    x0, y0, z0, x1, y1, z1 = caja.Get()
    s = GProp_GProps()
    BRepGProp.SurfaceProperties_s(solido, s)
    return {"volume_mm3": _r(v), "box_mm": {"min": [_r(x0), _r(y0), _r(z0)], "max": [_r(x1), _r(y1), _r(z1)]},
            "center_mm": [_r(c.X()), _r(c.Y()), _r(c.Z())],
            "inertia_per_mass_mm2": [[_r(m.Value(i, j) / v) for j in (1, 2, 3)] for i in (1, 2, 3)], "area_mm2": _r(s.Mass())}


def exportar_stl(solido, destino: Path, tolerancia: float, angular: float):
    """STL binario de OCCT (BRepMesh con desvío absoluto `tolerancia` y ángulo `angular`, sin hilos: mismos bytes en
    cada pasada) en `destino`, escrito en un temporal de la misma carpeta y renombrado."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.parent / f".{destino.name}.tmp"
    try:
        if not cq.Shape.cast(solido).exportStl(str(tmp), tolerance=tolerancia, angularTolerance=angular, ascii=False,
                                               relative=False, parallel=False):
            raise OSError(f"OCCT did not write the mesh {destino.name}")
        os.replace(tmp, destino)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def leer_stl(camino: Path, ruta: str):
    """La malla de un STL (trimesh, sin tocarla), o Parada("mesh_of_another_solid") si no lo es o no se lee."""
    if Path(ruta).suffix.lower() != ".stl":
        raise Parada("mesh_of_another_solid", reason=f"{ruta} is not an STL")
    try:
        m = trimesh.load(str(camino), file_type="stl", force="mesh", process=False)
    except Exception as e:  # noqa: BLE001 — un STL que no se lee no es la malla de nada
        raise Parada("mesh_of_another_solid", reason=f"{ruta} cannot be read as an STL ({type(e).__name__})") from e
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        raise Parada("mesh_of_another_solid", reason=f"{ruta} cannot be read as an STL (no triangles)")
    return m


def resumen_malla(m) -> dict:
    """{triangulos, cerrada}: cerrada = cada arista de dos triángulos, con los vértices iguales unidos."""
    unida = m.copy()
    unida.merge_vertices()
    return {"triangles": int(len(m.faces)), "closed": bool(unida.is_watertight)}


def _caras(solido) -> TopoDS_Compound:
    comp, b = TopoDS_Compound(), BRep_Builder()
    b.MakeCompound(comp)
    for f in _todas(solido, TopAbs_FACE):
        b.Add(comp, f)
    return comp


def comparar_malla(solido, med: dict, m, tolerancia: float, muestra: int) -> dict:
    """Que la malla `m` sea de este sólido: caja a ±tolerancia, volumen a ±área × tolerancia (lo que cambia el volumen
    una superficie corrida `tolerancia`) y una muestra de `muestra` vértices (todos si hay menos; repartidos por su
    número, siempre los mismos) a ≤ tolerancia de la superficie. Sobre la tolerancia, el redondeo a float32 de las
    coordenadas del STL. → lo medido, o Parada("mesh_of_another_solid") con lo que no cuadra."""
    unida = m.copy()
    unida.merge_vertices()
    caja = np.array([med["box_mm"]["min"], med["box_mm"]["max"]])
    ruido = 1e-6 + 2.4e-7 * float(np.abs(caja).max())
    desvio_caja = float(np.abs(np.asarray(unida.bounds) - caja).max())
    volumen = float(unida.volume)
    desvio_volumen = abs(volumen - med["volume_mm3"])
    tope_volumen = med["area_mm2"] * tolerancia
    vertices = np.asarray(unida.vertices)
    if len(vertices) > muestra:
        vertices = vertices[np.linspace(0, len(vertices) - 1, muestra).astype(int)]
    dist = BRepExtrema_DistShapeShape()
    dist.LoadS1(_caras(solido))
    desvio_vertices = 0.0
    for p in vertices:
        dist.LoadS2(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex())
        dist.Perform()
        if not dist.IsDone():
            raise RuntimeError("OCCT did not measure the distance from a mesh vertex to the solid")
        desvio_vertices = max(desvio_vertices, dist.Value())
    fallos = []
    if desvio_caja > tolerancia + ruido:
        fallos.append(f"its bounding box is {desvio_caja:.4g} mm off the solid's (tolerance {tolerancia:g} mm)")
    if desvio_volumen > tope_volumen:
        fallos.append(f"its volume is {volumen:.6g} mm³ and the solid's is {med['volume_mm3']:.6g} mm³ "
                      f"(±{tope_volumen:.4g} mm³ is allowed)")
    if desvio_vertices > tolerancia + ruido:
        fallos.append(f"some vertices are {desvio_vertices:.4g} mm from the surface of the solid (tolerance "
                      f"{tolerancia:g} mm)")
    if fallos:
        raise Parada("mesh_of_another_solid", reason="; ".join(fallos))
    return {"volume_mm3": _r(volumen), "volume_deviation_mm3": _r(desvio_volumen), "box_deviation_mm": _r(desvio_caja),
            "max_vertex_deviation_mm": _r(desvio_vertices), "vertices_inspected": int(len(vertices))}
