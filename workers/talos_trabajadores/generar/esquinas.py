"""Las esquinas vivas hacia dentro de una pieza: aristas donde dos caras se juntan por el lado del hueco sin redondeo. En
elasticidad lineal la tensión ahí no tiene límite (sube con cada malla), así que su número no es de fiar y se da aparte."""

from __future__ import annotations

import math

import numpy as np

ANGULO_MIN = 30.0                  # grados entre las normales: menos no es una esquina
PASO_MM = 0.5
FUERA_MM = 0.02
MUESTRAS = 5                       # en cuántos puntos de cada arista se mide la pared; entre ellos, interpolada


def vivas(forma) -> tuple:
    """(puntos, paredes): puntos (n × 3, uno cada PASO_MM) a lo largo de las aristas vivas hacia dentro del sólido, y en
    cada uno lo más fino del material que se junta allí (n, mm)."""
    import cadquery as cq
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    mapa = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, mapa)
    dentro = BRepClass3d_SolidClassifier(forma)
    rayo = _Rayo(forma)
    puntos, paredes = [], []
    for i in range(1, mapa.Extent() + 1):
        caras = [cq.Face(x) for x in mapa.FindFromIndex(i)]
        if len(caras) != 2 or caras[0].isSame(caras[1]):
            continue
        arista = cq.Edge(mapa.FindKey(i))
        try:
            largo, medio = arista.Length(), arista.positionAt(0.5)
            n = [np.array(c.normalAt(medio).toTuple()) for c in caras]
        except Exception:  # noqa: BLE001 — una arista degenerada (el polo de una esfera) no tiene normales
            continue
        if math.degrees(math.acos(float(np.clip(n[0] @ n[1], -1, 1)))) < ANGULO_MIN:
            continue
        d = n[0] - n[1]
        p = np.array(medio.toTuple()) + FUERA_MM * d / np.linalg.norm(d)
        # Hacia fuera de una cara y hacia dentro de la otra: solo es material si la esquina entra en la pieza
        dentro.Perform(gp_Pnt(*map(float, p)), 1e-6)
        if dentro.State() != TopAbs_IN:
            continue
        sitios = np.linspace(0, 1, max(2, int(math.ceil(largo / PASO_MM)) + 1))
        puntos += [v.toTuple() for v in arista.positions(sitios.tolist())]
        donde = (np.arange(MUESTRAS) + 0.5) / MUESTRAS               # sin los cabos: allí se acaban las caras
        medidas = [_pared(rayo, v, caras, arista.tangentAt(x)) for v, x in zip(arista.positions(donde.tolist()), donde)]
        paredes += np.interp(sitios, donde, medidas).tolist()
    return np.array(puntos, dtype=float).reshape(-1, 3), np.array(paredes, dtype=float)


class _Rayo:
    """Cuánto material hay desde un punto hacia dentro."""

    def __init__(self, forma):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        self.corte = IntCurvesFace_ShapeIntersector()
        self.corte.Load(forma, 1e-6)

    def largo(self, desde, hacia) -> float:
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        self.corte.Perform(gp_Lin(gp_Pnt(*map(float, desde)), gp_Dir(*map(float, hacia))), 1e-3, 1e6)
        if not self.corte.IsDone() or self.corte.NbPnt() == 0:
            return math.inf
        return min(self.corte.WParameter(k) for k in range(1, self.corte.NbPnt() + 1))


def _pared(rayo: _Rayo, v, caras, tangente) -> float:
    """Lo más fino del material de la pieza en el punto `v` de su arista, sin cruzarla: desde cada cara hacia dentro, un
    pelo apartado de la otra (en la raya de las dos no se sabe de cuál es el material), y a lo largo de la arista (en el
    costado de una lengüeta, la arista es corta y lo fino es eso)."""
    p, a = np.array(v.toTuple()), np.array(tangente.toTuple())
    n = [np.array(c.normalAt(v).toTuple()) for c in caras]
    out = []
    for mia, otra in ((n[0], n[1]), (n[1], n[0])):
        lado = otra - (otra @ mia) * mia
        largo = float(np.linalg.norm(lado))
        if largo > 1e-6:
            x = p + FUERA_MM * lado / largo
            out += [rayo.largo(x, -mia), rayo.largo(x - FUERA_MM * mia, a) + rayo.largo(x - FUERA_MM * mia, -a)]
    return min(out, default=math.inf)
