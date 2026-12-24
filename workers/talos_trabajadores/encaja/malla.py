"""El motor de malla de «encaja» (encargo F2b, D-075): las piezas que llegan en STL se miden como mallas, sin pasar
por OCCT. `Mixto` tiene las mismas funciones que `geometria` (operacion.py las llama igual): con dos cuerpos de OCCT
llama a `geometria` tal cual; si hay una malla, mide sobre mallas con manifold3d, y el cuerpo de OCCT que hace pareja
con una malla se tesela una vez (BRepMesh, con la tolerancia y el ángulo de serie de `medir`) sobre una copia, así que
sus cajas y sus medidas con OCCT no cambian. Un conjunto de solo STEP no pasa por aquí (operacion._leer).

- Volumen común: el de la intersección de los dos poliedros (Manifold `^`), exacto para las mallas que llegan; caras
  que se tocan dan 0, como en OCCT.
- Distancia: la mínima entre triángulos (Manifold.min_gap, que da 0 si se pisan o una está dentro de la otra, como
  OCCT con un sólido), con la búsqueda acotada por la distancia entre los vértices más cercanos (árbol k-d de scipy):
  esa es una cota superior de la distancia, así que min_gap la da exacta. Con `techo`, lo que no baja de él se da como
  una cota inferior que no baja de él (lo que necesita quien solo compara con un umbral).
- Cajas: la de los vértices (exacta), en un Bnd_Box de OCCT para que el resto de la orden las trate igual.
- Incertidumbre del teselado (revisión F2b-R, H5): la malla de un cuerpo de OCCT con caras curvas se aparta de él como
  mucho la tolerancia del teselado (las caras planas salen exactas), así que una distancia entre ese cuerpo y una
  malla lleva ± esa tolerancia (`incertidumbre`) y un volumen común, unas cotas (`comun_acotado`); operacion.py decide
  con ellas y deja a mirar lo que no se puede decidir.
- Lo que mide un tornillo (geometria.tramos_en_eje, solidos_en_eje, rayos, agujero): el material alrededor de su eje
  con un cilindro de LADOS lados que envuelve al de su radio; los rayos, sobre el corte de la malla por el plano
  normal al eje (Manifold.slice); el agujero, una circunferencia ajustada a cada contorno del corte (solo los que lo
  son: AJUSTE_MAX).
- Si el motor de malla no puede con algo (manifold3d no acepta una malla, OCCT no tesela una cara, o cualquier otra
  excepción dentro de una medida con una malla), sale `MallaRota` con los cuerpos que medía, y la orden acaba en un
  recibo `mesh_not_evaluable` (operacion.encaja), nunca en una caída."""

from __future__ import annotations

import functools
import math
import time
from importlib import metadata

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.Bnd import Bnd_Box
from OCP.Extrema import Extrema_GenLocateExtPS
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomAdaptor import GeomAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt

from ..comun import malla as M
from ..comun.ficha import transformacion
from . import geometria as G

LADOS = 256                        # lados del cilindro con que se mira el material alrededor del eje de un tornillo
# Un contorno del corte vale como agujero redondo si sus vértices y los puntos medios de sus lados quedan de la
# circunferencia ajustada a menos de esto por su radio (un polígono regular de 12 lados o más con los vértices en ella)
AJUSTE_MAX = 0.035
LADOS_MIN_AGUJERO = 8
# Dos nodos del teselado de un cuerpo de OCCT a menos de esto son el mismo: Precision::Confusion() de OCCT, la distancia
# por debajo de la cual OCCT da dos puntos por iguales, 10⁵ veces menor que la tolerancia del teselado (0,01 mm). Los
# nodos de una arista compartida salen de cada cara con ~1e-17 mm de diferencia si el cuerpo va girado (revisión F2b,
# H3), y unidos por igualdad exacta dejaban la malla abierta.
UNION_NODOS = 1e-7                 # mm
# Veces que se tesela más fino (la mitad cada vez) un cuerpo de OCCT con alguna cara que BRepMesh deja más apartada
# de su malla que la tolerancia: una esfera y un cono a 0,01 quedan dentro con una o dos (revisión F2b-R, H5)
REFINADOS = 4
# Lo que tiene que bajar la medida de OCCT (Poly_Triangulation.Deflection) al teselar con la mitad de paso para seguir
# refinando: en una cara B-spline con polos se queda clavada (0,0158 de un paso de 0,005 a uno de 0,000625 en un
# semielipsoide de 60 × 20 × 10, que medido se aparta 0,0039 a 0,0025) y no es el desvío de la malla (revisión F2b-R2,
# R2). Si no baja esto, la malla se mide por muestreo (_desvio_muestreado) y vale solo si lo medido queda en la
# tolerancia / MARGEN_MUESTREO (un muestreo no es una cota); lo que se declara sigue siendo la tolerancia
BAJADA_MIN = 0.25
MARGEN_MUESTREO = 2.0
MUESTRA = (1000, 500, 500)         # triángulos por cara: del borde (costuras y polos), los más grandes y al azar
BARICENTRICAS = ((0.5, 0.0), (0.0, 0.5), (0.5, 0.5), (1 / 3, 1 / 3), (0.25, 0.25), (0.5, 0.25), (0.25, 0.5))
TIEMPO_MUESTREO = 20.0             # s
BANDAS_GUARDADAS = 8               # bandas hechas que guarda cada malla teselada (Base.banda)


class MallaRota(RuntimeError):
    """El motor de malla no puede medir: manifold3d no acepta una malla (no es una variedad cerrada), OCCT no tesela
    una cara u otra excepción dentro de una medida con una malla. `str()` es el motivo en palabras; `cuerpos`, los que
    se medían (los pone Mixto)."""

    def __init__(self, motivo: str, cuerpos=()):
        super().__init__(motivo)
        self.motivo = motivo
        self.cuerpos = list(cuerpos)


def _mf():
    import manifold3d
    return manifold3d


def matriz(t) -> np.ndarray:
    """La 4 × 4 de una gp_Trsf."""
    a = np.eye(4)
    for i in range(3):
        for j in range(4):
            a[i, j] = t.Value(i + 1, j + 1)
    return a


def _manifold(vertices: np.ndarray, caras: np.ndarray):
    mf = _mf()
    m = mf.Manifold(mf.Mesh64(vert_properties=np.ascontiguousarray(vertices, dtype=np.float64),
                              tri_verts=np.ascontiguousarray(caras, dtype=np.uint64)))
    if m.status() != mf.Error.NoError:
        raise MallaRota(f"manifold3d does not accept it as a closed solid ({m.status().name})")
    return m


class Base:
    """Una malla cerrada en su propio sistema, compartida por todas sus copias movidas: vértices, caras, el Manifold y
    el árbol k-d de los vértices (los dos al pedirlos). `nombre`: el cuerpo que es, para el recibo si algo falla."""

    def __init__(self, vertices=None, caras=None, *, manifold=None, nombre: str | None = None):
        if manifold is not None:
            mesh = manifold.to_mesh64()
            vertices, caras = mesh.vert_properties[:, :3], mesh.tri_verts
        self.vertices = np.ascontiguousarray(vertices, dtype=np.float64)
        self.caras = np.ascontiguousarray(caras, dtype=np.int64)
        self.nombre = nombre
        self.curvas = None             # con lo teselado de OCCT: si cada triángulo es de una cara curva (no plana)
        self.desvio = 0.0              # lo que la malla se aparta del cuerpo (la tolerancia del teselado; 0 si exacta)
        self._bandas = {}              # (r, sus triángulos) → la unión de esos triángulos curvos ensanchados r
        self._cajas_curvas = None      # (mínimo, máximo, índice) de cada triángulo curvo, ver banda()
        self._manifold = manifold
        self._arbol = None
        self._props = None

    @property
    def manifold(self):
        if self._manifold is None:
            self._manifold = _manifold(self.vertices, self.caras)
        return self._manifold

    @property
    def arbol(self):
        if self._arbol is None:
            from scipy.spatial import cKDTree
            self._arbol = cKDTree(self.vertices)
        return self._arbol

    @property
    def props(self) -> dict:
        if self._props is None:
            self._props = M.propiedades(self.vertices, self.caras)
        return self._props

    @property
    def triangulos(self) -> int:
        return len(self.caras)

    def banda(self, r: float, caja) -> object | None:
        """La banda de la malla (sus triángulos curvos ensanchados r, _banda) hecha solo con los que tocan `caja`
        ((x0, y0, z0, x1, y1, z1), en el sistema de la base) con su caja ensanchada r: dentro de `caja` es la banda
        entera (un triángulo ensanchado que pone algo ahí toca la caja); None si ninguno la toca. Guardadas las últimas
        BANDAS_GUARDADAS por sus triángulos (revisión F2b-R2, R2: la banda entera de un teselado de 140 957 triángulos
        hacía de cada volumen común con ella una operación de 5 s)."""
        if self._cajas_curvas is None:
            i = np.flatnonzero(self.curvas) if self.curvas is not None else np.zeros(0, dtype=np.int64)
            tri = self.vertices[self.caras[i]]
            self._cajas_curvas = (tri.min(axis=1), tri.max(axis=1), i)
        lo, hi, i = self._cajas_curvas
        c = np.asarray(caja, dtype=float)
        cuales = i[np.all(lo - r <= c[3:], axis=1) & np.all(hi + r >= c[:3], axis=1)]
        if not len(cuales):
            return None
        clave = (r, len(cuales), hash(cuales.tobytes()))
        if clave not in self._bandas:
            while len(self._bandas) >= BANDAS_GUARDADAS:
                self._bandas.pop(next(iter(self._bandas)))
            self._bandas[clave] = _banda(self, r, cuales)
        return self._bandas[clave]


class Malla:
    """Un cuerpo como malla: su Base y la transformación rígida (4 × 4) que la lleva al conjunto. Moverla no copia la
    malla (como `geometria.mover` con un sólido)."""

    __slots__ = ("base", "t", "_v")

    def __init__(self, base: Base, t: np.ndarray | None = None):
        self.base = base
        self.t = np.eye(4) if t is None else t
        self._v = None

    def movida(self, t: np.ndarray) -> "Malla":
        return Malla(self.base, t @ self.t)

    def identidad(self) -> bool:
        return bool(np.array_equal(self.t, np.eye(4)))

    def vertices(self) -> np.ndarray:
        if self._v is None:
            self._v = self.base.vertices if self.identidad() else self.base.vertices @ self.t[:3, :3].T + self.t[:3, 3]
        return self._v

    def manifold(self):
        return self.base.manifold if self.identidad() else self.base.manifold.transform(self.t[:3, :4])


def _caja_de_puntos(v: np.ndarray) -> Bnd_Box:
    b = Bnd_Box()
    x0, y0, z0 = v.min(axis=0)
    x1, y1, z1 = v.max(axis=0)
    b.Update(float(x0), float(y0), float(z0), float(x1), float(y1), float(z1))
    return b


def _relativa(a: Malla, b: Malla) -> np.ndarray:
    """La transformación que lleva el sistema de la base de `a` al de la base de `b` (los dos colocados)."""
    return np.linalg.inv(b.t) @ a.t


def _par(a: Malla, b: Malla) -> tuple:
    """(la de más triángulos en su sistema, la otra llevada a ese sistema como Manifold, la otra, transformación)."""
    grande, chica = (a, b) if a.base.triangulos >= b.base.triangulos else (b, a)
    rel = _relativa(chica, grande)
    mc = chica.base.manifold if np.array_equal(rel, np.eye(4)) else chica.base.manifold.transform(rel[:3, :4])
    return grande, mc, chica, rel


def volumen_comun(a: Malla, b: Malla) -> float:
    grande, mc, _, _ = _par(a, b)
    return max(0.0, float((grande.base.manifold ^ mc).volume()))


_CUBO = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], dtype=float)


def _banda(base: Base, r: float, cuales: np.ndarray):
    """La unión de los triángulos `cuales` (de caras curvas) de `base` ensanchados r (cada uno, la envolvente convexa
    de un cubo de medio lado r en cada vértice: contiene todo punto a menos de r del triángulo)."""
    tri = base.vertices[base.caras[cuales]]
    mf = _mf()
    puntos = (tri[:, :, None, :] + r * _CUBO[None, None]).reshape(len(tri), -1, 3)
    return mf.Manifold.batch_boolean([mf.Manifold.hull_points(p) for p in puntos], mf.OpType.Add)


def distancia_mallas(a: Malla, b: Malla, techo: float | None = None) -> float:
    """La distancia mínima entre dos mallas (0 si se pisan o una está dentro de la otra). Con `techo`: exacta si baja
    de él; si no, un valor que no baja de él ni pasa de la distancia."""
    grande, mc, chica, rel = _par(a, b)
    v = chica.base.vertices @ rel[:3, :3].T + rel[:3, 3]
    u = float(grande.base.arbol.query(v, k=1, workers=-1)[0].min())     # vértice a vértice: cota superior
    busca = u if techo is None else min(u, max(float(techo), 0.0))
    busca = busca * (1 + 1e-6) + 1e-9
    return float(grande.base.manifold.min_gap(mc, busca))


def _marco_4(punto, eje) -> np.ndarray:
    return matriz(G.marco(punto, eje))


def _tubo(radio: float, z0: float, z1: float, hueco: float = 0.0):
    """Cilindro de eje Z entre z0 y z1 que envuelve al de `radio` (LADOS lados, circunscrito), sin el de `hueco`
    (inscrito: lo que quita queda dentro del de ese radio)."""
    mf = _mf()
    exterior = radio / math.cos(math.pi / LADOS)
    t = mf.Manifold.cylinder(height=z1 - z0, radius_low=exterior, circular_segments=LADOS).translate((0, 0, z0))
    if hueco > 0:
        t = t - mf.Manifold.cylinder(height=z1 - z0 + 2, radius_low=hueco,
                                     circular_segments=LADOS).translate((0, 0, z0 - 1))
    return t


def _con_volumen(trozos) -> list:
    return [x for x in trozos if x.volume() > 1e-9]


def _distancia_segmento_triangulos(a, b, tri: np.ndarray) -> float:
    """Distancia mínima del segmento [a, b] a los triángulos (n × 3 × 3): 0 si alguno lo corta."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    p0, p1, p2 = tri[:, 0], tri[:, 1], tri[:, 2]
    d = b - a
    e1, e2 = p1 - p0, p2 - p0
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-15
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = a - p0
    uu = np.einsum("ij,ij->i", s, h) * inv
    q = np.cross(s, e1)
    vv = (q @ d) * inv
    tt = np.einsum("ij,ij->i", e2, q) * inv
    if np.any(ok & (uu >= 0) & (vv >= 0) & (uu + vv <= 1) & (tt >= 0) & (tt <= 1)):
        return 0.0
    mejor = min(float(_punto_triangulos(a, tri).min()), float(_punto_triangulos(b, tri).min()))
    for i, j in ((0, 1), (1, 2), (2, 0)):
        mejor = min(mejor, float(_segmento_segmentos(a, b, tri[:, i], tri[:, j]).min()))
    return mejor


def _punto_triangulos(p, tri: np.ndarray) -> np.ndarray:
    """Distancia del punto p a cada triángulo (Ericson, «Real-Time Collision Detection», 5.1.5), vectorizada."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp = p - b
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    den = va + vb + vc
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(den != 0, vb / den, 0.0)
        w = np.where(den != 0, vc / den, 0.0)
        q = a + ab * v[:, None] + ac * w[:, None]                            # dentro de la cara
        t_ab = np.clip(np.where(d1 - d3 != 0, d1 / (d1 - d3), 0.0), 0, 1)
        t_ac = np.clip(np.where(d2 - d6 != 0, d2 / (d2 - d6), 0.0), 0, 1)
        t_bc = np.clip(np.where((d4 - d3) + (d5 - d6) != 0, (d4 - d3) / ((d4 - d3) + (d5 - d6)), 0.0), 0, 1)
    cas = [(d1 <= 0) & (d2 <= 0), (d3 >= 0) & (d4 <= d3), (d6 >= 0) & (d5 <= d6),
           (vc <= 0) & (d1 >= 0) & (d3 <= 0), (vb <= 0) & (d2 >= 0) & (d6 <= 0),
           (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)]
    puntos = [a, b, c, a + ab * t_ab[:, None], a + ac * t_ac[:, None], b + (c - b) * t_bc[:, None]]
    for caso, pto in zip(reversed(cas), reversed(puntos)):
        q = np.where(caso[:, None], pto, q)
    return np.linalg.norm(p - q, axis=1)


def _segmento_segmentos(p1, q1, p2: np.ndarray, q2: np.ndarray) -> np.ndarray:
    """Distancia del segmento [p1, q1] a cada segmento [p2, q2] (Ericson 5.1.9), vectorizada."""
    d1 = q1 - p1
    d2 = q2 - p2
    r = p1 - p2
    a = float(d1 @ d1)
    e = np.einsum("ij,ij->i", d2, d2)
    f = np.einsum("ij,ij->i", d2, r)
    c = r @ d1
    b = d2 @ d1
    den = a * e - b * b
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(den > 1e-18, np.clip((b * f - c * e) / den, 0, 1), 0.0)
        t = np.where(e > 1e-18, (b * s + f) / e, 0.0)
        s = np.where(t < 0, np.clip(-c / a, 0, 1) if a > 0 else 0.0, s)
        s = np.where(t > 1, np.clip((b - c) / a, 0, 1) if a > 0 else 0.0, s)
        t = np.clip(t, 0, 1)
    c1 = p1 + d1 * s[:, None]
    c2 = p2 + d2 * t[:, None]
    return np.linalg.norm(c1 - c2, axis=1)


def _desvio_muestreado(caras: list, tope: float) -> tuple:
    """(lo más que se aparta de su cara un punto de la muestra, puntos mirados, si se acabó TIEMPO_MUESTREO) de las
    mallas de `caras` [(cara, loc, triangulación, curva)]: de cada una, sus MUESTRA triángulos del borde (costuras y
    polos; los más grandes primero), los más grandes y unos al azar (semilla fija), y de cada triángulo los puntos de
    BARICENTRICAS (los medios de los lados, el centro y cuatro más), proyectados sobre la superficie de la cara: desde
    la UV de esos puntos en la triangulación (Extrema_GenLocateExtPS) y, si así pasa de `tope` o no converge, también
    sobre la superficie entera (GeomAPI_ProjectPointOnSurf), la menor de las dos (cada una es la distancia a un punto
    de la superficie: ninguna da de menos). Para al primer punto de más de `tope`. Muestreo, no cota: lo no mirado
    puede apartarse más (por eso MARGEN_MUESTREO)."""
    inicio, peor, puntos = time.monotonic(), 0.0, 0
    for cara, loc, tri, _ in caras:
        sup = BRep_Tool.Surface_s(cara)
        cerca = GeomAdaptor_Surface(sup)
        t = loc.Transformation()
        nodos = np.array([tri.Node(i).Transformed(t).Coord() for i in range(1, tri.NbNodes() + 1)])
        uv = (np.array([tri.UVNode(i).Coord() for i in range(1, tri.NbNodes() + 1)]) if tri.HasUVNodes() else None)
        f = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
        area = np.linalg.norm(np.cross(nodos[f[:, 1]] - nodos[f[:, 0]], nodos[f[:, 2]] - nodos[f[:, 0]]), axis=1)
        lados = np.sort(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 3, 2), axis=2).reshape(-1, 2)
        _, cual, veces = np.unique(lados[:, 0] * len(nodos) + lados[:, 1], return_inverse=True, return_counts=True)
        borde = np.flatnonzero((veces[cual] == 1).reshape(-1, 3).any(axis=1))
        grandes = np.argsort(-area, kind="stable")
        azar = np.random.default_rng(20261203).permutation(len(f))[:MUESTRA[2]]
        elegidos = np.r_[borde[np.argsort(-area[borde], kind="stable")][:MUESTRA[0]], grandes[:MUESTRA[1]], azar]
        for k in dict.fromkeys(elegidos.tolist()):
            for l1, l2 in BARICENTRICAS:
                a, b, c = f[k]
                p = nodos[a] + l1 * (nodos[b] - nodos[a]) + l2 * (nodos[c] - nodos[a])
                d = math.inf
                if uv is not None:
                    q = uv[a] + l1 * (uv[b] - uv[a]) + l2 * (uv[c] - uv[a])
                    e = Extrema_GenLocateExtPS(cerca, 1e-9, 1e-9)
                    e.Perform(gp_Pnt(*p), float(q[0]), float(q[1]))
                    if e.IsDone():
                        d = math.sqrt(e.SquareDistance())
                if d > tope:
                    g = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), sup)
                    if g.NbPoints():
                        d = min(d, g.LowerDistance())
                peor, puntos = max(peor, d), puntos + 1
                if peor > tope:
                    return peor, puntos, False
            if time.monotonic() - inicio > TIEMPO_MUESTREO:
                return peor, puntos, True
    return peor, puntos, False


def _contornos(cs) -> list:
    return [np.asarray(p, dtype=float) for p in cs.to_polygons() if len(p) >= 3]


def _circunferencia(p: np.ndarray):
    """(centro, radio) de la circunferencia ajustada (Kåsa) al contorno, o None si no lo es (AJUSTE_MAX)."""
    if len(p) < LADOS_MIN_AGUJERO:
        return None
    x, y = p[:, 0], p[:, 1]
    sol, *_ = np.linalg.lstsq(np.c_[x, y, np.ones(len(p))], x * x + y * y, rcond=None)
    c = sol[:2] / 2
    r2 = sol[2] + c @ c
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    medios = (p + np.roll(p, -1, axis=0)) / 2
    desvio = max(np.abs(np.linalg.norm(p - c, axis=1) - r).max(), np.abs(np.linalg.norm(medios - c, axis=1) - r).max())
    return (c, r) if desvio <= AJUSTE_MAX * r + 1e-9 else None


def _area(p: np.ndarray) -> float:
    """El área con signo de un contorno cerrado: positiva el de fuera de un corte, negativa el de una abertura."""
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _dentro(q: np.ndarray, p: np.ndarray) -> bool:
    """Si el punto q queda dentro del contorno cerrado p (n × 2), por el número de cruces de una semirrecta."""
    a, b = p, np.roll(p, -1, axis=0)
    cruza = (a[:, 1] > q[1]) != (b[:, 1] > q[1])
    with np.errstate(divide="ignore", invalid="ignore"):
        x = a[:, 0] + (q[1] - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return bool(np.count_nonzero(cruza & (x > q[0])) % 2)


def _a_contorno(q: np.ndarray, p: np.ndarray) -> float:
    """La distancia del punto q al contorno cerrado p (n × 2)."""
    a, ab = p, np.roll(p, -1, axis=0) - p
    t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300), 0.0, 1.0)
    return float(np.linalg.norm(a + t[:, None] * ab - q, axis=1).min())


def unir_nodos(v: np.ndarray) -> tuple:
    """(vértices, el vértice de cada nodo) uniendo los nodos a menos de UNION_NODOS (y en cadena: los de un grupo
    conexo de pares cercanos van al mismo vértice, el primero del grupo)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    n = len(v)
    pares = cKDTree(v).query_pairs(UNION_NODOS, output_type="ndarray")
    g = coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(n, n))
    k, grupo = connected_components(g, directed=False)
    primero = np.full(k, n)
    np.minimum.at(primero, grupo, np.arange(n))
    return v[primero], grupo


def _del_motor(f, *, meshes: bool = False):
    """Lo que falla dentro de una medida con una malla (o al teselar) sale como MallaRota con los cuerpos que se
    medían; lo que falla con dos cuerpos de OCCT sale tal cual (es de geometria, no del motor de malla).
    `meshes`: the function is the one that makes the mesh, so what fails in it is always of the mesh engine."""
    @functools.wraps(f)
    def medida(self, *args, **kw):
        try:
            return f(self, *args, **kw)
        except MallaRota as e:
            if not e.cuerpos:
                e.cuerpos = self._cuerpos(args)
            raise
        except Exception as e:
            if not meshes and not any(isinstance(x, Malla) for x in args):
                raise
            raise MallaRota(f"{type(e).__name__}: {e}", self._cuerpos(args)) from e
    return medida


class Mixto:
    """Las funciones de `geometria` con piezas en malla. Lleva cuenta de lo teselado para el recibo."""

    def __init__(self, tolerancia: float, angular: float):
        self.tolerancia, self.angular = tolerancia, angular
        self._teselas: dict = {}           # hash del sólido sin su Location → (sólido, Base)
        self.nombres: dict = {}            # hash del sólido sin su Location → nombre del cuerpo (para el recibo)
        self._trozos: dict = {}            # lo mismo de los trozos de OCCT (recortes de un cuerpo con nombre)
        self.teselados: dict = {}          # nombre → triángulos de lo teselado con nombre
        self.otros = 0                     # sólidos sin nombre teselados (trozos, cajas)
        self._desvios: dict = {}           # hash del sólido sin su Location → su desvío (_desvio)
        self.muestreados: list = []        # los teselados cuyo desvío se midió por muestreo (_teselar), para el recibo

    def __getattr__(self, nombre):
        return getattr(G, nombre)

    # -------------------------------------------------------------------------------- nombres, para el recibo
    def nombrar(self, forma, nombre: str):
        if isinstance(forma, Malla):
            forma.base.nombre = forma.base.nombre or nombre
        else:
            self.nombres.setdefault(hash(forma.Located(TopLoc_Location())), nombre)

    def _nombre(self, x) -> str | None:
        """El cuerpo que es x (una malla o un sólido de OCCT), «un trozo sin nombre» si no se sabe, None si no es un
        cuerpo (una caja, un punto)."""
        if isinstance(x, Malla):
            return x.base.nombre or "an unnamed piece"
        if hasattr(x, "Located"):
            clave = hash(x.Located(TopLoc_Location()))
            return self.nombres.get(clave) or self._trozos.get(clave) or "an unnamed piece"
        return None

    def _cuerpos(self, args) -> list:
        return list(dict.fromkeys(n for n in map(self._nombre, args) if n is not None))

    def _trozo_de(self, forma, trozo):
        """El trozo (una malla o un sólido de OCCT sacado de `forma`) con el nombre de su cuerpo (los de OCCT, aparte
        de `nombres`: en data.mesh_engine cuentan entre los otros teselados)."""
        nombre = f"{self._nombre(forma)} (piece)"
        if isinstance(trozo, Malla):
            trozo.base.nombre = nombre
        else:
            self._trozos.setdefault(hash(trozo.Located(TopLoc_Location())), nombre)
        return trozo

    # -------------------------------------------------------------------------------- mallas de lo que es de OCCT
    @functools.partial(_del_motor, meshes=True)
    def malla(self, x) -> Malla:
        if isinstance(x, Malla):
            return x
        base = x.Located(TopLoc_Location())
        clave = hash(base)
        if clave not in self._teselas:
            muestreo = []
            v, f, curvas = self._teselar(base, muestreo)
            b = Base(v, f, nombre=self.nombres.get(clave) or self._trozos.get(clave))
            self.muestreados += [{"body": b.nombre or "an unnamed piece", **x} for x in muestreo]
            b.curvas, b.desvio = curvas, self._desvio(base)
            b.manifold                     # aquí, para que un fallo de manifold3d nombre este cuerpo
            self._teselas[clave] = (base, b)
            if clave in self.nombres:
                self.teselados[self.nombres[clave]] = b.triangulos
            else:
                self.otros += 1
        return Malla(self._teselas[clave][1], matriz(x.Location().Transformation()))

    def _desvio(self, forma) -> float:
        """Lo que la malla de `forma` se aparta de ella: la tolerancia del teselado si tiene alguna cara curva (_teselar
        la deja dentro, según lo que mide OCCT); 0 si todas son planas (sus aristas son rectas y la malla es la forma,
        exacta)."""
        clave = hash(forma.Located(TopLoc_Location()))
        if clave not in self._desvios:
            e = TopExp_Explorer(forma, TopAbs_FACE)
            curva = False
            while e.More() and not curva:
                curva = BRepAdaptor_Surface(TopoDS.Face_s(e.Current())).GetType() != GeomAbs_Plane
                e.Next()
            self._desvios[clave] = self.tolerancia if curva else 0.0
        return self._desvios[clave]

    def incertidumbre_max(self) -> float:
        return self.tolerancia             # un par tiene como mucho un cuerpo de OCCT teselado (dos van con OCCT)

    @_del_motor
    def incertidumbre(self, a, b) -> float:
        """Lo que una medida entre a y b puede apartarse de la de los cuerpos de verdad (mm): 0 con dos cuerpos de OCCT
        (los mide OCCT) o con dos mallas (se miden tal cual: la malla es la pieza); con un cuerpo de OCCT y una malla,
        lo que la malla teselada del de OCCT se aparta de él (_desvio): la distancia entre dos conjuntos no cambia más
        que lo que se mueve uno de ellos. Con lo convexo la malla de OCCT va inscrita y la distancia sale de más; con lo
        cóncavo (un agujero), de menos."""
        if isinstance(a, Malla) == isinstance(b, Malla):
            return 0.0
        return self._desvio(b if isinstance(a, Malla) else a)

    def _teselar(self, forma, muestreo: list | None = None) -> tuple:
        """(vértices, caras, curvas) de la malla de OCCT de una copia de `forma` (BRepMesh, desvío absoluto
        `tolerancia` y ángulo `angular`, sin hilos, como `comun.solido.exportar_stl`), con los nodos a menos de
        UNION_NODOS unidos (los de una arista compartida por dos caras) y los triángulos que eso deja sin área, fuera;
        `curvas`: si cada triángulo sale de una cara que no es plana. BRepMesh no siempre cumple la tolerancia: tras
        teselar mide lo que cada cara se aparta de su malla (Poly_Triangulation.Deflection) y en una esfera a 0,01 da
        0,016, en un cono 0,023 (revisión F2b-R, H5). Si alguna cara curva pasa de `tolerancia`, se tesela otra copia
        con la mitad, hasta REFINADOS veces; si no baja, MallaRota. Así la malla queda dentro de la tolerancia que
        dice el recibo, según lo que mide OCCT. Si esa medida no baja BAJADA_MIN entre dos teselados seguidos, no es
        el desvío (revisión F2b-R2, R2): no se refina más; se mide por muestreo el de las caras que OCCT da por fuera
        (_desvio_muestreado) y la malla vale si queda en tolerancia / MARGEN_MUESTREO; si no, MallaRota con lo medido.
        Lo medido así se apunta en `muestreo` (una lista; para el recibo)."""
        paso, previa = self.tolerancia, None
        for _ in range(REFINADOS + 1):
            copia = BRepBuilderAPI_Copy(forma, True, False).Shape()
            BRepMesh_IncrementalMesh(copia, paso, False, self.angular, False)
            hechas, desvio = [], 0.0
            e = TopExp_Explorer(copia, TopAbs_FACE)
            while e.More():
                cara = TopoDS.Face_s(e.Current())
                loc = TopLoc_Location()
                tri = BRep_Tool.Triangulation_s(cara, loc)
                if tri is None:
                    raise MallaRota("OCCT did not tessellate one of its faces")
                curva = BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane
                if curva:
                    desvio = max(desvio, tri.Deflection())
                hechas.append((cara, loc, tri, curva))
                e.Next()
            if desvio <= self.tolerancia:
                break
            if previa is not None and desvio > (1 - BAJADA_MIN) * previa:
                tope = self.tolerancia / MARGEN_MUESTREO
                medido, puntos, tarde = _desvio_muestreado(
                    [h for h in hechas if h[3] and h[2].Deflection() > self.tolerancia], tope)
                como = f"with a step of {paso:g} mm its measure (Deflection) stays at {desvio:.4f} mm when refining"
                if tarde:
                    raise MallaRota(f"OCCT does not tessellate it to within {self.tolerancia} mm of its shape "
                                    f"according to its own measure ({como}), and measuring the mesh by sampling does "
                                    f"not finish in {TIEMPO_MUESTREO:g} s ({puntos} points)")
                if medido > tope:
                    raise MallaRota(f"OCCT does not tessellate it to within {self.tolerancia} mm of its shape: {como} "
                                    f"and, measured by sampling ({puntos} points of the mesh projected onto its curved "
                                    f"faces), the mesh is {medido:.4f} mm off at one point, more than half the "
                                    "tolerance")
                if muestreo is not None:
                    muestreo.append({"step_mm": paso, "occt_deviation_mm": round(desvio, 6),
                                     "measured_deviation_mm": round(medido, 6), "points": puntos})
                break
            previa = desvio
            paso /= 2
        else:
            raise MallaRota(f"OCCT does not tessellate it to within {self.tolerancia} mm of its shape: after "
                            f"{REFINADOS} refinements, a curved face is {desvio:.4f} mm off")
        vs, fs, cs, n = [], [], [], 0
        for cara, loc, tri, curva in hechas:
            t = loc.Transformation()
            nodos = np.array([(q.X(), q.Y(), q.Z()) for q in (tri.Node(i).Transformed(t)
                                                              for i in range(1, tri.NbNodes() + 1))])
            caras = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
            if cara.Orientation() == TopAbs_REVERSED:
                caras = caras[:, ::-1]
            vs.append(nodos)
            fs.append(caras + n)
            cs.append(np.full(len(caras), curva))
            n += len(nodos)
        unicos, inv = unir_nodos(np.vstack(vs))
        f = inv[np.vstack(fs)]
        area = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])
        return unicos, f[area], np.concatenate(cs)[area]

    # -------------------------------------------------------------------------------- colocar, mover, cajas
    @_del_motor
    def colocar(self, forma: Malla, colocacion: dict) -> Malla:
        return forma.movida(matriz(transformacion(colocacion)))

    @_del_motor
    def mover(self, forma, t):
        return forma.movida(matriz(t)) if isinstance(forma, Malla) else G.mover(forma, t)

    @_del_motor
    def caja(self, forma):
        return _caja_de_puntos(forma.vertices()) if isinstance(forma, Malla) else G.caja(forma)

    @_del_motor
    def caja_ajustada(self, forma):
        return _caja_de_puntos(forma.vertices()) if isinstance(forma, Malla) else G.caja_ajustada(forma)

    @_del_motor
    def caja_exacta(self, forma) -> tuple:
        if not isinstance(forma, Malla):
            return G.caja_exacta(forma)
        v = forma.vertices()
        return tuple(G.r(x) for x in (*v.min(axis=0), *v.max(axis=0)))

    @_del_motor
    def volumen(self, forma) -> float:
        return abs(forma.base.props["volume"]) if isinstance(forma, Malla) else G.volumen(forma)

    @_del_motor
    def centro(self, forma) -> np.ndarray:
        if not isinstance(forma, Malla):
            return G.centro(forma)
        return forma.t[:3, :3] @ forma.base.props["center"] + forma.t[:3, 3]

    # -------------------------------------------------------------------------------- pares
    @_del_motor
    def comun(self, a, b, caja_a=None, caja_b=None) -> float:
        if not (isinstance(a, Malla) or isinstance(b, Malla)):
            return G.comun(a, b, caja_a, caja_b)
        if (caja_a or self.caja(a)).IsOut(caja_b or self.caja(b)):
            return 0.0
        return volumen_comun(self.malla(a), self.malla(b))

    @_del_motor
    def comun_acotado(self, a, b, caja_a=None, caja_b=None) -> tuple:
        """(volumen común medido, cota inferior y cota superior del de los cuerpos de verdad). Con dos cuerpos de OCCT
        o dos mallas, el medido las tres veces (exacto). Con un cuerpo de OCCT con caras curvas frente a una malla, su
        malla teselada se aparta de él como mucho su desvío y solo junto a los triángulos de esas caras: el cuerpo de
        verdad contiene a su malla menos la banda de esos triángulos ensanchados el desvío y cabe en su malla más la
        banda, así que el volumen común de verdad queda entre el de esas dos con la otra: lo común menos la banda, y lo
        común más lo que de la banda cae en la otra fuera de la malla, cada una con la banda hecha solo junto a lo que
        hace falta (Base.banda: junto a lo común y junto a la otra; da lo mismo que la banda entera). Si las mallas
        quedan a más del desvío, 0 las tres (el cuerpo de verdad no llega a la otra)."""
        if not (isinstance(a, Malla) or isinstance(b, Malla)):
            v = G.comun(a, b, caja_a, caja_b)
            return v, v, v
        if (caja_a or self.caja(a)).IsOut(caja_b or self.caja(b)):
            return 0.0, 0.0, 0.0
        x, y = self.malla(a), self.malla(b)
        v = volumen_comun(x, y)
        r = self.incertidumbre(a, b)
        if r == 0:
            return v, v, v
        t, otra = (y, x) if isinstance(a, Malla) else (x, y)
        if v == 0 and distancia_mallas(t, otra, 2 * r) > r:
            return 0.0, 0.0, 0.0
        if t.base.curvas is None or not t.base.curvas.any():
            return v, v, v
        rel = _relativa(otra, t)
        o = otra.base.manifold if np.array_equal(rel, np.eye(4)) else otra.base.manifold.transform(rel[:3, :4])
        comun = t.base.manifold ^ o
        lo = hi = float(comun.volume())
        if lo > 0:
            banda = t.base.banda(r, comun.bounding_box())
            if banda is not None:
                lo = float((comun - banda).volume())
        banda = t.base.banda(r, o.bounding_box())
        if banda is not None:
            hi += float(((o ^ banda) - t.base.manifold).volume())
        return v, max(0.0, min(lo, v)), max(hi, v)

    @_del_motor
    def forma_comun(self, a, b):
        if not (isinstance(a, Malla) or isinstance(b, Malla)):
            return G.forma_comun(a, b)
        x, y = self.malla(a), self.malla(b)
        return self._trozo_de(a, Malla(Base(manifold=x.manifold() ^ y.manifold())))

    @_del_motor
    def distancia(self, a, b, caja_a=None, caja_b=None, mas_alla: float | None = None, techo: float | None = None):
        """La de geometria; con una malla, además, `mas_alla` hace de techo (quien lo pasa solo compara con él)."""
        if not (isinstance(a, Malla) or isinstance(b, Malla)):
            return G.distancia(a, b, caja_a, caja_b, mas_alla)
        if mas_alla is not None:
            lejos = (caja_a or self.caja(a)).Distance(caja_b or self.caja(b))
            if lejos > mas_alla:
                return lejos
            techo = mas_alla if techo is None else min(techo, mas_alla)
        return distancia_mallas(self.malla(a), self.malla(b), techo)

    # -------------------------------------------------------------------------------- alrededor de un eje
    @_del_motor
    def distancia_a_segmento(self, forma, a, b) -> float:
        if not isinstance(forma, Malla):
            return G.distancia_a_segmento(forma, a, b)
        v = forma.vertices()
        d = _distancia_segmento_triangulos(a, b, v[forma.base.caras])
        if d > 0 and abs(M.numero_de_vueltas(v, forma.base.caras, a)) > 0.5:
            return 0.0                     # el segmento entero dentro del sólido: 0, como OCCT con un sólido
        return d

    @_del_motor
    def banda_al_eje(self, forma, punto, direccion) -> tuple:
        if not isinstance(forma, Malla):
            return G.banda_al_eje(forma, punto, direccion)
        u = G.unitario(direccion)
        p = np.asarray(punto, dtype=float)
        w = forma.vertices() - p
        zs = w @ u
        z0, z1 = float(zs.min()), float(zs.max())
        r1 = float(np.linalg.norm(w - np.outer(zs, u), axis=1).max())      # la distancia a una recta es convexa
        r0 = self.distancia_a_segmento(forma, p + (z0 - 1) * u, p + (z1 + 1) * u)
        h = G.HOLGURA_BANDA
        return z0 - h, z1 + h, max(0.0, r0 - h), r1 + h

    @_del_motor
    def sin_nada_en_el_tubo(self, forma, punto, direccion, banda: tuple, margen: float) -> bool:
        if not isinstance(forma, Malla):
            return G.sin_nada_en_el_tubo(forma, punto, direccion, banda, margen)
        z0, z1, r0, r1 = banda
        tubo = _tubo(r1 + margen, z0 - margen, z1 + margen, r0 - margen).transform(
            np.linalg.inv(_marco_4(punto, direccion))[:3, :4])
        x0, y0, zz0, x1, y1, zz1 = tubo.bounding_box()
        caja = Bnd_Box()
        caja.Update(x0, y0, zz0, x1, y1, zz1)
        if self.caja(forma).IsOut(caja):
            return True
        return (forma.manifold() ^ tubo).is_empty()

    @_del_motor
    def en_losa(self, forma, punto, direccion, z0: float, z1: float):
        if not isinstance(forma, Malla):
            piezas = G.en_losa(forma, punto, direccion, z0, z1)
            return None if piezas is None else [self._trozo_de(forma, x) for x in piezas]
        u = G.unitario(direccion)
        o = float(u @ np.asarray(punto, dtype=float))
        losa = forma.manifold().trim_by_plane(tuple(u), o + z0).trim_by_plane(tuple(-u), -(o + z1))
        return [self._trozo_de(forma, Malla(Base(manifold=x))) for x in _con_volumen(losa.decompose())]

    @_del_motor
    def tramos_en_eje(self, forma_local, radio: float, z0: float, z1: float) -> list:
        if not isinstance(forma_local, Malla):
            return G.tramos_en_eje(forma_local, radio, z0, z1)
        c = forma_local.manifold() ^ _tubo(radio, z0, z1)
        zs = sorted((x.bounding_box()[2], x.bounding_box()[5]) for x in _con_volumen(c.decompose()))
        out = []
        for a, b in zs:
            if out and a <= out[-1][1] + 1e-6:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return [(G.r(a), G.r(b)) for a, b in out]

    @_del_motor
    def solidos_en_eje(self, forma_local, radio: float, z0: float, z1: float) -> list:
        if not isinstance(forma_local, Malla):
            return [(z, self._trozo_de(forma_local, s)) for z, s in G.solidos_en_eje(forma_local, radio, z0, z1)]
        c = forma_local.manifold() ^ _tubo(radio, z0, z1)
        return sorted(((x.bounding_box()[2], self._trozo_de(forma_local, Malla(Base(manifold=x))))
                       for x in _con_volumen(c.decompose())), key=lambda x: x[0])

    @_del_motor
    def rayos(self, forma_local, z: float, radio_max: float, n: int = 16) -> list:
        """Como geometria.rayos: sobre el corte de la malla por el plano z (sus contornos), la distancia a la que cada
        rayo desde el eje cruza el primer lado, o None si no lo cruza a menos de radio_max."""
        if not isinstance(forma_local, Malla):
            return G.rayos(forma_local, z, radio_max, n)
        lados = [(p, np.roll(p, -1, axis=0)) for p in _contornos(forma_local.manifold().slice(float(z)))]
        golpes = []
        for k in range(n):
            ang = 2 * math.pi * k / n
            d = np.array([math.cos(ang), math.sin(ang)])
            mejor = None
            for a, b in lados:
                e = b - a
                den = d[0] * e[:, 1] - d[1] * e[:, 0]          # d × e
                ok = np.abs(den) > 1e-15
                with np.errstate(divide="ignore", invalid="ignore"):
                    t = (a[:, 0] * e[:, 1] - a[:, 1] * e[:, 0]) / den         # a × e / d × e
                    s = (a[:, 0] * d[1] - a[:, 1] * d[0]) / den               # a × d / d × e
                bien = ok & (t >= -1e-9) & (t <= radio_max) & (s >= -1e-12) & (s <= 1 + 1e-12)
                if np.any(bien):
                    x = float(max(0.0, t[bien].min()))
                    mejor = x if mejor is None else min(mejor, x)
            golpes.append(mejor)
        return golpes

    @_del_motor
    def rodeado(self, forma_local, z: float, radio_max: float, n: int = 16) -> tuple:
        golpes = self.rayos(forma_local, z, radio_max, n)
        if any(g is None for g in golpes):
            return False, None
        return True, G.cuerda_minima(golpes)

    @_del_motor
    def agujero(self, pieza, vastago, punto, eje, d: float) -> dict:
        """Como geometria.agujero con la pieza en malla: el corte por el plano normal al eje que pasa por el centro
        de lo que tienen en común y, primero, la abertura (un contorno que no es el de fuera de la pieza) por la que
        pasa la recta del vástago, la que la contiene o, si ninguna, la más cercana a menos de d: si es una
        circunferencia (_circunferencia), su desvío; si no (una ranura), lo dice (`opening_not_round`): hay por
        donde pasa, pero su desvío no se mide (revisión F2b-R, H4). Solo si la recta no pasa por ninguna abertura, la
        circunferencia más cercana a menos de 3·d (revisión F2b-R2, R4: con un agujero redondo al lado de una ranura,
        se daba el desvío del vecino)."""
        if not isinstance(pieza, Malla):
            return G.agujero(pieza, vastago, punto, eje, d)
        u = G.unitario(eje)
        comun = self.malla(pieza).manifold() ^ self.malla(vastago).manifold()
        nada = {"deviation_mm": None, "diameter_mm": None}
        if comun.volume() <= 1e-12:
            return nada
        c = self.centro(Malla(Base(manifold=comun)))
        marco = _marco_4(c, u)
        local = pieza.movida(marco)
        recta = (marco @ np.r_[np.asarray(punto, dtype=float), 1.0])[:2]
        contornos = _contornos(local.manifold().slice(0.0))
        aberturas = [((not _dentro(recta, p), _a_contorno(recta, p)), p) for p in contornos if _area(p) < 0]
        aberturas = [x for x in aberturas if not x[0][0] or x[0][1] < d]
        if aberturas:
            ajuste = _circunferencia(min(aberturas, key=lambda x: x[0])[1])
            if ajuste is None:
                return {**nada, "opening_not_round": True}
            return {"deviation_mm": G.r(float(np.linalg.norm(ajuste[0] - recta))), "diameter_mm": G.r(2 * ajuste[1])}
        mejor = None
        for p in contornos:
            ajuste = _circunferencia(p)
            if ajuste is None:
                continue
            desvio = float(np.linalg.norm(ajuste[0] - recta))
            if desvio < 3 * d and (mejor is None or desvio < mejor[0]):
                mejor = (desvio, 2 * ajuste[1])
        if mejor is None:
            return nada
        return {"deviation_mm": G.r(mejor[0]), "diameter_mm": G.r(mejor[1])}

    # -------------------------------------------------------------------------------- para el recibo
    def resumen(self, piezas: list) -> dict:
        """data.mesh_engine: el motor, la regla, las piezas en malla [(id, ruta, Malla, formato)] y lo teselado."""
        return {
            "engine": f"manifold3d {metadata.version('manifold3d')}",
            "rule": "a pair with an STL part in it is measured on meshes with manifold3d (exact common volume "
                     "between polyhedra; minimum distance between triangles, Manifold.min_gap with the search bounded "
                     "by the nearest vertices); a pair with only STEP parts, datasheets and screws, with OCCT, as "
                     "always. What comes from OCCT and is paired with a mesh is tessellated once, with measure's "
                     "default tolerance and angle",
            "parts": [{"part": i, "path": ruta, "triangles": m.base.triangulos, "format": formato}
                       for i, ruta, m, formato in piezas],
            "tessellation_tolerance_mm": self.tolerancia, "tessellation_angle_rad": self.angular,
            "tessellations": [{"body": n, "triangles": t} for n, t in sorted(self.teselados.items())],
            "other_tessellations": self.otros,
            "sampled_deviation": self.muestreados,
            "shaft_cylinder_sides": LADOS,
        }
