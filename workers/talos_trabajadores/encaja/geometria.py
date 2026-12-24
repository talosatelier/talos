"""Los cuerpos de un conjunto y sus medidas con OCCT: tornillos dibujados desde su designación, puntos y vectores
llevados con una `colocacion` (con `comun.ficha.colocar`, la misma convención que los sólidos), volumen común y
distancia entre dos formas (con un primer filtro por sus cajas), giros y traslados que no copian la forma (solo cambian
su `TopLoc_Location`) y el agujero de una pieza por el que pasa un vástago.

Se importa solo al medir: importa OCP."""

from __future__ import annotations

import math

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Section
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.Extrema import Extrema_ExtFlag_MIN
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Cylinder
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from ..comun.ficha import colocar

DECIMALES = 6


def r(x: float) -> float:
    return round(float(x), DECIMALES) + 0.0                     # + 0.0: sin −0.0


def unitario(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


# ------------------------------------------------------------------------------------------------------------------
# Colocar puntos y vectores como los sólidos
# ------------------------------------------------------------------------------------------------------------------
def punto_colocado(colocacion: dict, p) -> np.ndarray:
    """El punto `p` del sistema de un cuerpo, en el conjunto: el mismo `colocar` que el sólido."""
    v = colocar(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex(), colocacion)
    e = TopExp_Explorer(v, TopAbs_VERTEX)
    q = BRep_Tool.Pnt_s(TopoDS.Vertex_s(e.Current()))
    return np.array([q.X(), q.Y(), q.Z()])


def vector_colocado(colocacion: dict, v) -> np.ndarray:
    """El vector `v` del sistema de un cuerpo, en el conjunto (solo el giro de la colocación)."""
    origen = punto_colocado(colocacion, (0, 0, 0))
    return punto_colocado(colocacion, v) - origen


def radio_de_caja(b: Bnd_Box, punto, direccion) -> float:
    """Cota superior de la distancia a la recta (punto, direccion) de lo que hay dentro de la caja `b`: la de su esquina
    más lejana (la distancia a una recta es convexa: su máximo en una caja está en una esquina)."""
    x0, y0, z0, x1, y1, z1 = b.Get()
    return max(distancia_a_recta(q, punto, direccion) for q in ((x, y, z) for x in (x0, x1) for y in (y0, y1)
                                                                    for z in (z0, z1)))


def _cara_de(forma, tipo):
    e = TopExp_Explorer(forma, TopAbs_FACE)
    while e.More():
        f = TopoDS.Face_s(e.Current())
        if BRepAdaptor_Surface(f).GetType() == tipo:
            return f
        e.Next()
    raise RuntimeError("OCCT did not give the requested face of a cylinder")


def banda_al_eje(forma, punto, direccion) -> tuple:
    """(z0, z1, r0, r1): lo que ocupa la forma a lo largo del eje (z, desde `punto`) y lejos de él (r), medido con OCCT
    y ensanchado HOLGURA_BANDA: r0, la distancia de la forma al eje; r1, R menos su distancia a la cara lateral de un
    cilindro coaxial de radio R que la envuelve; z0 y z1, con las tapas de ese cilindro. Girar alrededor del eje no
    cambia ninguno de los cuatro."""
    u = unitario(direccion)
    p = np.asarray(punto, dtype=float)
    x0, y0, z0, x1, y1, z1 = caja(forma).Get()
    esquinas = np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]) - p
    zs = esquinas @ u
    radio = float(np.linalg.norm(esquinas - np.outer(zs, u), axis=1).max()) + 1.0
    abajo, arriba = float(zs.min()) - 1.0, float(zs.max()) + 1.0
    envolvente = cilindro(p + abajo * u, u, radio, arriba - abajo)
    lateral = _cara_de(envolvente, GeomAbs_Cylinder)
    tapa_abajo = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*(p + abajo * u)), gp_Dir(*u))).Face()
    tapa_arriba = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*(p + arriba * u)), gp_Dir(*u))).Face()
    r0 = distancia_a_segmento(forma, p + abajo * u, p + arriba * u)
    r1 = radio - distancia(forma, lateral)
    zb = abajo + distancia(forma, tapa_abajo)
    za = arriba - distancia(forma, tapa_arriba)
    h = HOLGURA_BANDA
    return zb - h, za + h, max(0.0, r0 - h), r1 + h


HOLGURA_BANDA = 1e-5                       # mm: lo que se ensancha la banda medida (OCCT mide a 1e-7)


def sin_nada_en_el_tubo(forma, punto, direccion, banda: tuple, margen: float) -> bool:
    """¿La forma no tiene material en el tubo coaxial con el eje que envuelve la banda (z0, z1, r0, r1) ensanchada
    `margen` por cada lado? Si no lo tiene, ninguna posición de la forma girada alrededor del eje se acerca a menos de
    `margen` de lo que está en la banda (ni lo envuelve, ni está dentro): entre dos puntos, la distancia no es menor
    que la diferencia de sus z ni que la de sus distancias al eje, y girar no cambia ninguna de las dos."""
    u = unitario(direccion)
    p = np.asarray(punto, dtype=float)
    z0, z1, r0, r1 = banda
    tubo = cilindro(p + (z0 - margen) * u, u, r1 + margen, z1 - z0 + 2 * margen)
    if r0 - margen > 0:
        tubo = BRepAlgoAPI_Cut(tubo, cilindro(p + (z0 - margen - 1) * u, u, r0 - margen,
                                              z1 - z0 + 2 * margen + 2)).Shape()
    if caja(forma).IsOut(caja(tubo)):
        return True
    c = BRepAlgoAPI_Common(forma, tubo)
    if not c.IsDone():
        return False
    return not TopExp_Explorer(c.Shape(), TopAbs_FACE).More()


def z_de_caja(b: Bnd_Box, punto, direccion) -> tuple:
    """(z0, z1): lo que ocupa la caja `b` a lo largo del eje (desde `punto`): sus esquinas proyectadas."""
    u = unitario(direccion)
    x0, y0, z0, x1, y1, z1 = b.Get()
    zs = (np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]) - np.asarray(punto, float)) @ u
    return float(zs.min()), float(zs.max())


def en_losa(forma, punto, direccion, z0: float, z1: float):
    """Los sólidos de la forma entre los planos normales al eje a z0 y z1 (desde `punto`), o None si OCCT no los da bien
    (el volumen de lo de dentro más lo de fuera no es el de la forma)."""
    u = unitario(direccion)
    p = np.asarray(punto, dtype=float)
    x0, y0, zz0, x1, y1, zz1 = caja(forma).Get()
    esquinas = np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (zz0, zz1)]) - p
    radio = float(np.linalg.norm(esquinas - np.outer(esquinas @ u, u), axis=1).max()) + 1.0
    losa = cilindro(p + z0 * u, u, radio, z1 - z0)
    dentro, fuera = BRepAlgoAPI_Common(forma, losa), BRepAlgoAPI_Cut(forma, losa)
    if not (dentro.IsDone() and fuera.IsDone()):
        return None
    total = volumen(forma)
    if abs(volumen(dentro.Shape()) + volumen(fuera.Shape()) - total) > 1e-6 * max(total, 1.0):
        return None
    out = []
    e = TopExp_Explorer(dentro.Shape(), TopAbs_SOLID)
    while e.More():
        out.append(e.Current())
        e.Next()
    return out


def distancia_a_recta(p, punto, direccion) -> float:
    d = unitario(direccion)
    w = np.asarray(p, dtype=float) - np.asarray(punto, dtype=float)
    return float(np.linalg.norm(w - (w @ d) * d))


# ------------------------------------------------------------------------------------------------------------------
# Formas
# ------------------------------------------------------------------------------------------------------------------
def cilindro(base, eje, radio: float, largo: float):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, base)), gp_Dir(*map(float, eje))), float(radio),
                                    float(largo)).Shape()


def unir(a, b):
    f = BRepAlgoAPI_Fuse(a, b)
    if not f.IsDone():
        raise RuntimeError("OCCT did not join two shapes")
    return f.Shape()


def tornillo(d: float, largo: float, punto, eje, cabeza_d: float, cabeza_h: float) -> tuple:
    """(cabeza, vástago, los dos unidos) de un tornillo de métrica `d` y `largo` bajo cabeza: el vástago, un cilindro
    liso de Ø d desde `punto` (bajo la cabeza) a lo largo de `eje`; la cabeza, un cilindro de Ø cabeza_d y alto
    cabeza_h encima de `punto`."""
    u = unitario(eje)
    p = np.asarray(punto, dtype=float)
    vastago = cilindro(p, u, d / 2, largo)
    if cabeza_d is None:                   # una cabeza que no se modela: el vástago solo
        return None, vastago, vastago
    cabeza = cilindro(p - u * cabeza_h, u, cabeza_d / 2, cabeza_h)
    return cabeza, vastago, unir(cabeza, vastago)


def caja(forma) -> Bnd_Box:
    b = Bnd_Box()
    BRepBndLib.Add_s(forma, b, True)
    return b


def caja_ajustada(forma) -> Bnd_Box:
    """La caja ajustada a la forma (no la de sus polos de control, que `caja` puede agrandar)."""
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(forma, b, False, False)
    return b


def caja_exacta(forma) -> tuple:
    """(x0, y0, z0, x1, y1, z1) de la caja ajustada de la forma."""
    return tuple(r(x) for x in caja_ajustada(forma).Get())


def volumen(forma) -> float:
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, g)
    return g.Mass()


def centro(forma) -> np.ndarray:
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, g)
    c = g.CentreOfMass()
    return np.array([c.X(), c.Y(), c.Z()])


def comun(a, b, caja_a: Bnd_Box | None = None, caja_b: Bnd_Box | None = None) -> float:
    """Volumen común de dos formas (mm³); 0 sin calcular si sus cajas no se tocan. Caras que se tocan dan 0."""
    if (caja_a or caja(a)).IsOut(caja_b or caja(b)):
        return 0.0
    c = BRepAlgoAPI_Common(a, b)
    if not c.IsDone():
        raise RuntimeError("OCCT did not calculate the common volume of two bodies")
    return max(0.0, volumen(c.Shape()))


def comun_acotado(a, b, caja_a: Bnd_Box | None = None, caja_b: Bnd_Box | None = None) -> tuple:
    """(volumen común, cota inferior, cota superior del de verdad): con dos sólidos de OCCT, exacto, el mismo las tres
    veces (con una malla, encaja/malla.py)."""
    v = comun(a, b, caja_a, caja_b)
    return v, v, v


def incertidumbre(a, b) -> float:
    """Lo que una medida entre a y b puede apartarse de la de verdad (mm): con dos sólidos de OCCT, nada (con una
    malla, encaja/malla.py)."""
    return 0.0


def incertidumbre_max() -> float:
    """La mayor `incertidumbre` de un par en este motor: 0."""
    return 0.0


def forma_comun(a, b):
    c = BRepAlgoAPI_Common(a, b)
    if not c.IsDone():
        raise RuntimeError("OCCT did not calculate the common volume of two bodies")
    return c.Shape()


def distancia(a, b, caja_a: Bnd_Box | None = None, caja_b: Bnd_Box | None = None, mas_alla: float | None = None,
              techo: float | None = None):
    """Distancia mínima entre dos formas (mm; 0 si se tocan o se solapan). Con `mas_alla`, si sus cajas ya están a
    más de eso, la distancia entre las cajas (sin medir las formas: es una cota inferior). `techo` es para el motor de
    malla (malla.Mixto.distancia: lo que no baja de él puede darse como una cota inferior); OCCT mide entera."""
    if mas_alla is not None:
        lejos = (caja_a or caja(a)).Distance(caja_b or caja(b))
        if lejos > mas_alla:
            return lejos
    d = BRepExtrema_DistShapeShape()
    d.SetFlag(Extrema_ExtFlag_MIN)         # solo el mínimo: la mitad de tiempo
    d.SetMultiThread(True)                 # en la rodilla, unas 3 veces menos (medido el 30-11-2026, 20 hilos)
    d.LoadS1(a)
    d.LoadS2(b)
    d.Perform()
    if not d.IsDone():
        raise RuntimeError("OCCT did not measure the distance between two bodies")
    return d.Value()


def giro(punto, direccion, grados: float) -> gp_Trsf:
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*map(float, punto)), gp_Dir(*map(float, direccion))), math.radians(grados))
    return t


def traslado(v) -> gp_Trsf:
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*map(float, v)))
    return t


def mover(forma, t: gp_Trsf):
    """La forma movida por `t` sin copiar su geometría (otra TopLoc_Location); la de entrada no cambia."""
    return forma.Moved(TopLoc_Location(t))


def mover_caja(b: Bnd_Box, t: gp_Trsf) -> Bnd_Box:
    return b.Transformed(t)


# ------------------------------------------------------------------------------------------------------------------
# El agujero por el que pasa un vástago
# ------------------------------------------------------------------------------------------------------------------
def agujero(pieza, vastago, punto, eje, d: float) -> dict:
    """El agujero de la pieza más cercano a la recta del vástago que lo pisa: corta la pieza con el plano normal al eje
    que pasa por el centro de lo que tienen en común y busca las circunferencias de eje paralelo. → {deviation_mm:
    distancia del centro del agujero a la recta del vástago, diameter_mm} o, si no hay ninguna a menos de 3·d, los dos
    None."""
    u = unitario(eje)
    c = centro(forma_comun(pieza, vastago))
    seccion = BRepAlgoAPI_Section(pieza, gp_Pln(gp_Pnt(*c), gp_Dir(*u)))
    seccion.Build()
    mejor = None
    if seccion.IsDone():
        e = TopExp_Explorer(seccion.Shape(), TopAbs_EDGE)
        while e.More():
            curva = BRepAdaptor_Curve(TopoDS.Edge_s(e.Current()))
            if curva.GetType() == GeomAbs_Circle:
                circ = curva.Circle()
                a = circ.Axis().Direction()
                if abs(np.dot([a.X(), a.Y(), a.Z()], u)) > 0.999:
                    q = circ.Location()
                    desvio = distancia_a_recta([q.X(), q.Y(), q.Z()], punto, u)
                    if desvio < 3 * d and (mejor is None or desvio < mejor[0]):
                        mejor = (desvio, 2 * circ.Radius())
            e.Next()
    if mejor is None:
        return {"deviation_mm": None, "diameter_mm": None}
    return {"deviation_mm": r(mejor[0]), "diameter_mm": r(mejor[1])}


# ------------------------------------------------------------------------------------------------------------------
# A lo largo del eje de un tornillo (en su marco: el eje es +Z y el punto bajo la cabeza, el origen)
# ------------------------------------------------------------------------------------------------------------------
def marco(punto, eje) -> gp_Trsf:
    """La transformación que lleva el conjunto al marco del tornillo: `punto` al origen y `eje` a +Z."""
    t = gp_Trsf()
    t.SetTransformation(gp_Ax3(gp_Pnt(*map(float, punto)), gp_Dir(*map(float, unitario(eje)))))
    return t


def tramos_en_eje(forma_local, radio: float, z0: float, z1: float) -> list:
    """Los tramos [a, b] de Z (ordenados, unidos los que se tocan) en que la forma, ya en el marco del tornillo, tiene
    material a menos de `radio` del eje, entre z0 y z1."""
    tubo = cilindro((0, 0, z0), (0, 0, 1), radio, z1 - z0)
    c = BRepAlgoAPI_Common(forma_local, tubo)
    if not c.IsDone():
        raise RuntimeError("OCCT did not calculate the material around the axis of a screw")
    zs = []
    e = TopExp_Explorer(c.Shape(), TopAbs_SOLID)
    while e.More():
        s = e.Current()
        if volumen(s) > 1e-9:
            b = caja_ajustada(s).Get()
            zs.append((b[2], b[5]))
        e.Next()
    out = []
    for a, b in sorted(zs):
        if out and a <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(r(a), r(b)) for a, b in out]


def solidos_en_eje(forma_local, radio: float, z0: float, z1: float) -> list:
    """Los sólidos de la forma (ya en el marco del tornillo) recortados por el cilindro de `radio` alrededor del eje
    entre z0 y z1, cada uno con su z más baja: [(z, sólido)], ordenados por z. Vacía si no hay material ahí."""
    tubo = cilindro((0, 0, z0), (0, 0, 1), radio, z1 - z0)
    c = BRepAlgoAPI_Common(forma_local, tubo)
    if not c.IsDone():
        raise RuntimeError("OCCT did not calculate the material around the axis of a screw")
    out = []
    e = TopExp_Explorer(c.Shape(), TopAbs_SOLID)
    while e.More():
        s = e.Current()
        if volumen(s) > 1e-9:
            out.append((caja_ajustada(s).Get()[2], s))
        e.Next()
    return sorted(out, key=lambda x: x[0])


def bajo_el_disco(formas_locales: list, radio: float, sube: float, z1: float):
    """La z a la que empieza el primer material de las formas (ya en el marco del tornillo) que encuentra debajo un disco
    de `radio` puesto en z = 0, hasta z1; None si no hay. No cuenta lo que hay debajo de donde alguna forma sigue a `sube`
    por encima del disco: ese material no queda bajo el disco, lo atraviesa."""
    tubo = cilindro((0, 0, -sube), (0, 0, 1), radio, z1 + sube)
    plano = gp_Ax2(gp_Pnt(0, 0, -sube), gp_Dir(0, 0, 1))
    borde = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(plano, radio)).Edge()).Wire()
    disco = BRepBuilderAPI_MakeFace(gp_Pln(plano.Location(), plano.Direction()), borde).Face()
    for x in formas_locales:
        corte = forma_comun(x, disco)
        if TopExp_Explorer(corte, TopAbs_FACE).More():
            c = BRepAlgoAPI_Cut(tubo, BRepPrimAPI_MakePrism(corte, gp_Vec(0, 0, z1 + sube)).Shape())
            if not c.IsDone():
                raise RuntimeError("OCCT did not separate what is left under the head of a screw")
            tubo = c.Shape()
    zs = []
    for x in formas_locales:
        e = TopExp_Explorer(forma_comun(x, tubo), TopAbs_SOLID)
        while e.More():
            if volumen(e.Current()) > 1e-6:
                zs.append(caja_ajustada(e.Current()).Get()[2])
            e.Next()
    return r(min(zs)) if zs else None


def rayos(forma_local, z: float, radio_max: float, n: int = 16) -> list:
    """Desde el eje, a la altura z (en el marco del tornillo), n rayos horizontales: la distancia a la que cada uno
    encuentra material de la forma, o None si no lo encuentra a menos de radio_max."""
    x = IntCurvesFace_ShapeIntersector()
    x.Load(forma_local, 1e-7)
    golpes = []
    for k in range(n):
        a = 2 * math.pi * k / n
        x.Perform(gp_Lin(gp_Pnt(0, 0, float(z)), gp_Dir(math.cos(a), math.sin(a), 0)), 0.0, float(radio_max))
        ps = [x.WParameter(i) for i in range(1, x.NbPnt() + 1)]
        golpes.append(min(ps) if ps else None)
    return golpes


def rodeado(forma_local, z: float, radio_max: float, n: int = 16) -> tuple:
    """¿El eje, a la altura z, está rodeado de material de la forma (en el marco del tornillo) a menos de radio_max en
    las n direcciones? → (rodeado, cuerda mínima entre dos direcciones opuestas o None). La cuerda mínima es el ancho
    del agujero por el que pasa el eje (su diámetro si es redondo y centrado)."""
    golpes = rayos(forma_local, z, radio_max, n)
    if any(g is None for g in golpes):
        return False, None
    return True, cuerda_minima(golpes)


def cuerda_minima(golpes: list):
    """La menor suma de dos rayos opuestos que encuentran material los dos, o None si ningún par lo hace: con material a
    los dos lados del eje en alguna dirección, el ancho libre entre ellos."""
    n = len(golpes)
    pares = [golpes[k] + golpes[k + n // 2] for k in range(n // 2)
             if golpes[k] is not None and golpes[k + n // 2] is not None]
    return r(min(pares)) if pares else None


def distancia_a_segmento(forma, a, b) -> float:
    """Distancia mínima de la forma al segmento de a a b."""
    arista = BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, a)), gp_Pnt(*map(float, b))).Edge()
    return distancia(forma, arista)


def caja_solida(b: Bnd_Box):
    """La caja `b` como sólido."""
    x0, y0, z0, x1, y1, z1 = b.Get()
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()
