"""Lo común de las probetas: extruir un polígono de shapely a una malla estanca, escribir el STL binario determinista
con normales no nulas (Bambu Studio 02.08 rechaza un STL con normales a cero), comprobar que es estanca, y la orden
común `--output DIR` de cada probeta.

Una malla es la pareja (vértices float64 (n, 3), caras int (m, 3)) con las caras hacia fuera. Las tapas se cierran con
`shapely.constrained_delaunay_triangles`, que no añade vértices: las aristas de las tapas son las de las paredes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient


class ErrorProbeta(Exception):
    """Fallo con mensaje llano para quien llama (código 2 en la orden)."""


# ----------------------------------------------------------------------------------------------------------------
# Geometría
# ----------------------------------------------------------------------------------------------------------------
def _poligonos(geom) -> list[Polygon]:
    if isinstance(geom, Polygon):
        lista = [geom]
    elif isinstance(geom, MultiPolygon):
        lista = list(geom.geoms)
    else:
        raise ErrorProbeta(f"only polygons are extruded, not {geom.geom_type}")
    lista = [orient(shapely.simplify(p, 0), sign=1.0) for p in lista if not p.is_empty]
    if not lista:
        raise ErrorProbeta("there is nothing to extrude: the polygon is empty")
    return lista


def _extruir_uno(pol: Polygon, alto: float, z0: float):
    anillos = [list(pol.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in pol.interiors]
    planta = [p for anillo in anillos for p in anillo]
    indice = {p: i for i, p in enumerate(planta)}
    if len(indice) != len(planta):
        raise ErrorProbeta("the polygon repeats a vertex: it cannot be closed as a watertight mesh")
    n = len(planta)
    xy = np.array(planta, float)
    vertices = np.vstack([np.c_[xy, np.full(n, z0)], np.c_[xy, np.full(n, z0 + alto)]])
    caras = []
    inicio = 0
    for anillo in anillos:
        k = len(anillo)
        for j in range(k):
            a, b = inicio + j, inicio + (j + 1) % k
            caras += [(a, b, b + n), (a, b + n, a + n)]
        inicio += k
    for tri in shapely.constrained_delaunay_triangles(pol).geoms:
        t = orient(tri, sign=1.0)
        try:
            i, j, k = (indice[p] for p in list(t.exterior.coords)[:3])
        except KeyError as e:
            raise ErrorProbeta("the triangulation of the cap added a vertex: the mesh would not be watertight") from e
        caras += [(i + n, j + n, k + n), (i, k, j)]
    return vertices, np.array(caras, dtype=np.int64)


def extruir(geom, alto: float, z0: float = 0.0):
    """Malla estanca del prisma de `geom` (Polygon o MultiPolygon, con agujeros) entre z0 y z0 + alto."""
    if not alto > 0:
        raise ErrorProbeta(f"the height of an extrusion has to be positive, not {alto}")
    return unir(*(_extruir_uno(p, float(alto), float(z0)) for p in _poligonos(geom)))


def perfil_xz(geom, largo: float, y0: float = 0.0):
    """Malla estanca de un perfil dibujado en el plano XZ (x = x del polígono, z = y del polígono) extruido a lo largo de
    y entre y0 e y0 + largo: puentes, voladizos y aletas horizontales."""
    vertices, caras = extruir(geom, largo)
    # (x, y, z) → (x, y0 + z, y): cambiar dos ejes invierte la orientación, por eso se dan la vuelta las caras
    return np.c_[vertices[:, 0], y0 + vertices[:, 2], vertices[:, 1]], np.asarray(caras)[:, ::-1]


def escalonar(abajo, arriba, z0: float, z1: float, z2: float):
    """Malla estanca de un solo cuerpo: el prisma de `abajo` (un Polygon sin agujeros) entre z0 y z1 y, encima, los
    prismas de `arriba` (Polygon o MultiPolygon dentro de `abajo` sin tocar su borde) entre z1 y z2. El escalón en z1 es
    `abajo` menos `arriba`, cerrado sin vértices añadidos: un pasador, un nervio o una pestaña sobre su base."""
    if not (z0 < z1 < z2):
        raise ErrorProbeta(f"the heights of the step have to increase: {z0}, {z1}, {z2}")
    bases = _poligonos(abajo)
    if len(bases) != 1 or bases[0].interiors:
        raise ErrorProbeta("the base of a step is a single polygon without holes")
    base, altos = bases[0], _poligonos(arriba)
    for p in altos:
        if p.interiors or not base.contains(p) or p.intersects(base.exterior):
            raise ErrorProbeta("the top of a step goes inside the base, without holes and without touching its edge")
    vertices, caras, indice = [], [], {}

    def anillo(pol, z) -> list:
        ids = []
        for p in list(pol.exterior.coords)[:-1]:
            indice[(p, z)] = len(vertices)
            ids.append(len(vertices))
            vertices.append((p[0], p[1], z))
        return ids

    def pared(abajo_ids, arriba_ids):
        k = len(abajo_ids)
        for j in range(k):
            a, b = abajo_ids[j], abajo_ids[(j + 1) % k]
            caras.extend([(a, b, arriba_ids[(j + 1) % k]), (a, arriba_ids[(j + 1) % k], arriba_ids[j])])

    def tapa(pol, z, arriba_fuera: bool):
        for tri in shapely.constrained_delaunay_triangles(pol).geoms:
            try:
                i, j, k = (indice[(p, z)] for p in list(orient(tri, sign=1.0).exterior.coords)[:3])
            except KeyError as e:
                raise ErrorProbeta("the triangulation of the step added a vertex: the mesh would not be "
                                   "watertight") from e
            caras.append((i, j, k) if arriba_fuera else (i, k, j))

    pared(anillo(base, z0), anillo(base, z1))
    for p in altos:
        pared(anillo(p, z1), anillo(p, z2))
    tapa(base, z0, False)
    tapa(orient(Polygon(base.exterior, [p.exterior for p in altos]), sign=1.0), z1, True)
    for p in altos:
        tapa(p, z2, True)
    if len(indice) != len(vertices):
        raise ErrorProbeta("the step repeats a vertex: it cannot be closed as a watertight mesh")
    return np.array(vertices, float), np.array(caras, dtype=np.int64)


def cono_invertido(cx: float, cy: float, radio: float, alto: float, lados: int = 64, z0: float = 0.0):
    """Malla estanca de un cono con la punta abajo, en (cx, cy, z0), y la tapa de `radio` arriba, en z0 + alto."""
    t = np.arange(lados) * 2 * np.pi / lados
    anillo = np.c_[cx + radio * np.cos(t), cy + radio * np.sin(t), np.full(lados, z0 + alto)]
    vertices = np.vstack([[(cx, cy, z0)], anillo, [(cx, cy, z0 + alto)]])
    caras = []
    for j in range(lados):
        a, b = 1 + j, 1 + (j + 1) % lados
        caras += [(0, b, a), (lados + 1, a, b)]
    return vertices, np.array(caras, dtype=np.int64)


def unir(*mallas):
    """Una malla con varios cuerpos, en el orden dado (no hace booleanas: los cuerpos no deben tocarse)."""
    vertices, caras, base = [], [], 0
    for v, c in mallas:
        vertices.append(v)
        caras.append(np.asarray(c) + base)
        base += len(v)
    return np.vstack(vertices), np.vstack(caras)


# ----------------------------------------------------------------------------------------------------------------
# STL
# ----------------------------------------------------------------------------------------------------------------
_REGISTRO = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])


def stl_binario(malla) -> bytes:
    """STL binario: cabecera de 80 bytes a cero, normales calculadas sobre los vértices ya en float32."""
    vertices, caras = malla
    tri = np.asarray(vertices, dtype="<f4")[np.asarray(caras)]
    t64 = tri.astype(np.float64)
    normal = np.cross(t64[:, 1] - t64[:, 0], t64[:, 2] - t64[:, 0])
    largo = np.linalg.norm(normal, axis=1)
    if len(tri) == 0 or np.any(largo == 0):
        raise ErrorProbeta("the mesh has degenerate triangles (zero normal) or none at all")
    registros = np.zeros(len(tri), dtype=_REGISTRO)
    registros["n"] = normal / largo[:, None]
    registros["v"] = tri
    return b"\0" * 80 + np.uint32(len(tri)).astype("<u4").tobytes() + registros.tobytes()


def escribir_stl(malla, ruta: Path) -> Path:
    """Escribe en `ruta.parcial` y la renombra: nunca queda un STL a medias con el nombre bueno."""
    ruta = Path(ruta)
    datos = stl_binario(malla)
    parcial = ruta.with_name(ruta.name + ".parcial")
    try:
        parcial.write_bytes(datos)
        os.replace(parcial, ruta)
    except OSError as e:
        parcial.unlink(missing_ok=True)
        raise ErrorProbeta(f"cannot write {ruta}: {e.strerror or e}") from e
    return ruta


def es_estanca(ruta: Path) -> bool:
    """Cerrada (cada arista en dos caras), con caras orientadas igual y volumen positivo."""
    import trimesh

    m = trimesh.load(str(ruta), file_type="stl", force="mesh")
    return bool(m.is_watertight and m.is_winding_consistent and m.volume > 0)


def carpeta_de_salida(carpeta: Path) -> Path:
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        raise ErrorProbeta(f"the output folder does not exist: {carpeta}")
    if not os.access(carpeta, os.W_OK | os.X_OK):
        raise ErrorProbeta(f"cannot write in the output folder: {carpeta}")
    return carpeta


def escribir_partes(carpeta: Path, partes: dict) -> list[Path]:
    """{nombre de fichero sin extensión: malla} → rutas de los STL escritos en `carpeta`, en ese orden."""
    carpeta = carpeta_de_salida(carpeta)
    return [escribir_stl(malla, carpeta / f"{nombre}.stl") for nombre, malla in partes.items()]


# ----------------------------------------------------------------------------------------------------------------
# Orden común
# ----------------------------------------------------------------------------------------------------------------
INSIDE = {"--project": "proyecto", "--origin": "origen"}      # the argument of `generar` that each option is


def dentro(bandera: str) -> str:
    return INSIDE.get(bandera, bandera.lstrip("-").replace("-", "_"))


def principal(nombre: str, generar, ficha, argv=None, argumentos=(), no_generados=None) -> int:
    """`python test_parts/<name>.py --output DIR [opciones]`: JSON con las rutas, sus sha256 y la ficha; código 0, o 2
    con mensaje llano en stderr. `argumentos` = (bandera, tipo, por defecto, ayuda) que pasan a `generar` y, si
    `ficha` es una función, a `ficha`. `no_generados(**opciones)`, si se da: {ruta relativa a --output: motivo} de lo
    que la probeta no pudo hacer (p. ej. sin Bambu Studio), y va en el JSON como `not_generated`."""
    p = argparse.ArgumentParser(prog=f"{nombre}.py", description=f"Generates the test part {nombre} (STL).")
    p.add_argument("--output", dest="salida", metavar="OUTPUT", required=True, type=Path, help="folder that already exists")
    for bandera, tipo, defecto, ayuda in argumentos:
        p.add_argument(bandera, dest=dentro(bandera), metavar=bandera.lstrip('-').upper(), type=tipo, default=defecto, help=ayuda)
    a = p.parse_args(argv)
    opciones = {dentro(b): getattr(a, dentro(b)) for b, *_ in argumentos}
    try:
        rutas = generar(a.salida, **opciones)
        datos_ficha = ficha(**opciones) if callable(ficha) else ficha
        sin_hacer = None if no_generados is None else no_generados(**opciones)
    except ErrorProbeta as e:
        print(f"The test part {nombre} was not generated: {e}", file=sys.stderr)
        return 2
    ficheros = [str(r) for r in rutas]
    res = {"test_part": nombre, "files": ficheros,
           "sha256": {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in ficheros},
           "datasheet": datos_ficha, **({} if sin_hacer is None else {"not_generated": sin_hacer})}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0
