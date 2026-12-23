"""Por dónde va cada carga hasta la sujeción de la pieza, y qué cargas lleva cada corte (encargo C13, D-183).

Una pieza con un brazo a un lado no es una recta entre dos puntos: es un árbol. De cada punto de carga sale un camino por
dentro del material hasta la sujeción, y cada trozo se corta de través. Lo que lleva un corte no se decide por de qué lado
de su plano cae cada carga, sino por cuáles se quedan sueltas si la pieza se parte por ese corte: es el equilibrio del
trozo suelto, y vale para cualquier forma.

Para saberlo basta una rejilla de puntos dentro del sólido, unidos a sus vecinos si entre los dos hay material. Solo dice
quién está unido con quién y por dónde va el camino: las medidas (áreas, inercias) salen siempre de cortar la malla.

Unidades: mm."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import geometria as GA

PASO_MIN_MM, PASO_MAX_MM = 0.4, 1.5
NODOS = 15_000                     # los que se buscan; el paso sale de aquí y del volumen
NODOS_MAX = 400_000
FINURAS = 3
PASO_CAMINO_MM = 0.5               # los puntos del camino, cada esto
CAPA_MM = 10.0                     # el camino va por el centro del material, sin dar rodeos por buscar más de esto


class Rejilla:
    """Los puntos de una rejilla que caen dentro de la pieza y los enlaces entre vecinos con material en medio. La rejilla
    va con la pieza: centrada en `origen`, con `u` y los ejes de inercia de la malla perpendiculares a él (girar o
    reflejar la pieza con sus cargas no la cambia)."""

    def __init__(self, malla, origen, u, paso: float | None = None):
        import shapely
        from scipy.ndimage import distance_transform_edt
        from scipy.spatial import cKDTree
        self.malla = malla
        o, u = np.asarray(origen, dtype=float), np.asarray(u, dtype=float)
        a, b = _ejes(malla, u)
        v = (np.asarray(malla.vertices, dtype=float) - o) @ np.stack([u, a, b], axis=1)
        lo, hi = v.min(axis=0), v.max(axis=0)
        fino = int(np.argmin(hi - lo))                              # las capas, a lo largo de lo más fino: menos cortes
        orden = [fino, *[k for k in range(3) if k != fino]]
        n, e1, e2 = (np.stack([u, a, b])[k] for k in orden)
        lo, hi = lo[orden], hi[orden]
        if float(np.cross(e1, e2) @ n) < 0:                         # solo el signo: la rejilla es simétrica
            e1, lo[1], hi[1] = -e1, -hi[1], -lo[1]
        h = paso or min(max((abs(float(malla.volume)) / NODOS) ** (1 / 3), PASO_MIN_MM), PASO_MAX_MM)
        h = min(h, max((hi[0] - lo[0]) / 3, PASO_MIN_MM / 2))       # tres capas como poco
        self.paso = h
        capas = max(1, int(round((hi[0] - lo[0]) / h)))
        hz = (hi[0] - lo[0]) / capas
        z = lo[0] + hz * (np.arange(2 * capas - 1) + 1) / 2         # las capas y, entre ellas, los medios
        xs = _centradas(lo[1], hi[1], h / 2)
        ys = _centradas(lo[2], hi[2], h / 2)
        X, Y = np.meshgrid(xs, ys, indexing="ij")
        dentro = np.zeros((len(z), len(xs), len(ys)), dtype=bool)
        for k, polis in enumerate(GA.cortes(malla, o, n, e1, e2, z)):
            for g in polis:
                shapely.prepare(g)
                dentro[k] |= shapely.contains_xy(g, X.ravel(), Y.ravel()).reshape(X.shape)
        nodo = np.zeros_like(dentro)
        nodo[::2, 1::2, 1::2] = dentro[::2, 1::2, 1::2]
        idx = -np.ones(dentro.shape, dtype=np.int64)
        idx[nodo] = np.arange(int(nodo.sum()))
        self.idx = idx[::2, 1::2, 1::2]
        kz, kx, ky = np.nonzero(nodo)
        self.p = o + np.outer(z[kz], n) + np.outer(xs[kx], e1) + np.outer(ys[ky], e2)
        # un enlace necesita material también a la mitad
        medio = [dentro[1::2, 1::2, 1::2], dentro[::2, 2::2, 1::2], dentro[::2, 1::2, 2::2]]
        q = self.idx
        pares = []
        self._liga = []
        for eje, m in enumerate(medio):
            corta = [slice(None)] * 3
            corta[eje] = slice(None, -1)
            va, vb = q[tuple(corta)], np.take(q, range(1, q.shape[eje]), axis=eje)
            m = m[tuple(slice(0, s) for s in va.shape)] if eje else m
            vale = (va >= 0) & (vb >= 0) & m
            self._liga.append(vale)
            pares.append(np.c_[va[vale], vb[vale]])
        self.enlaces = np.concatenate(pares) if pares else np.zeros((0, 2), dtype=np.int64)
        relleno = np.pad(q >= 0, 1)
        # lo que falta hasta el borde en cada uno de los tres planos: en una placa, el camino va por el medio de su ancho
        self.caro = np.zeros(int((q >= 0).sum()))
        for eje in range(3):
            pasos = [hz, h, h]
            pasos[eje] = 1e6
            hondo = distance_transform_edt(relleno, sampling=pasos)[1:-1, 1:-1, 1:-1][q >= 0]
            self.caro += 1 / np.clip(hondo, 0.1, CAPA_MM)
        self.arbol = cKDTree(self.p) if len(self.p) else None

    def __len__(self) -> int:
        return len(self.p)

    def cerca(self, punto) -> np.ndarray:
        """Los nodos donde entra una carga puesta en `punto`: los que están casi tan cerca de él como el más cercano (en
        el centro de un agujero, los de todo su borde)."""
        d, _ = self.arbol.query(np.asarray(punto, dtype=float))
        return np.array(self.arbol.query_ball_point(np.asarray(punto, dtype=float), d + 0.8 * self.paso), dtype=np.int64)

    def _grafo(self):
        """El grafo del camino: vecinos y diagonales de una capa, más caro cuanto más cerca del borde."""
        if not hasattr(self, "_g"):
            from scipy.sparse import coo_matrix
            q, pares = self.idx, [self.enlaces]
            for x, y in ((1, 2), (0, 1), (0, 2)):
                lx, ly = self._liga[x], self._liga[y]
                for sg in (1, -1):
                    pares.append(_diagonales(q, lx, ly, x, y, sg))
            e = np.concatenate(pares)
            largo = np.linalg.norm(self.p[e[:, 0]] - self.p[e[:, 1]], axis=1)
            peso = largo * (self.caro[e[:, 0]] + self.caro[e[:, 1]]) / 2
            n = len(self.p)
            self._g = coo_matrix((peso, (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
        return self._g

    def desde(self, raiz: int):
        """El árbol de caminos que salen de `raiz`: (coste, de qué nodo se viene)."""
        from scipy.sparse.csgraph import dijkstra
        return dijkstra(self._grafo(), directed=False, indices=raiz, return_predecessors=True)

    def grupos(self, plano=None, poligonos=()) -> np.ndarray:
        """El trozo de pieza al que pertenece cada nodo si se parte por los `poligonos` (shapely) del `plano` (punto, n,
        e1, e2)."""
        import shapely
        if plano is None or not len(poligonos):
            return _trozos(len(self.p), *self.enlaces.T)
        lados, a, b, xy, vistos = self._por_el_plano(plano)
        corta = np.zeros(len(a), dtype=bool)
        for g in poligonos:
            if id(g) not in vistos:
                vistos[id(g)] = shapely.contains_xy(g.buffer(0.05), xy[:, 0], xy[:, 1]), g
            corta |= vistos[id(g)][0]
        if corta.all():
            return lados
        # lo que sigue unido por los enlaces que esas caras no cortan
        return _trozos(int(lados.max()) + 1, lados[a[~corta]], lados[b[~corta]])[lados]

    def _por_el_plano(self, plano) -> tuple:
        """(el trozo de cada nodo sin ninguno de los enlaces que cruzan el plano; de esos enlaces, sus dos nodos y por dónde lo
        cruzan, en (e1, e2); los que corta cada cara ya mirada). Se guarda el del último plano: se prueba a partir la pieza
        por él con una cara, con dos…"""
        c, nn, e1, e2 = (np.asarray(x, dtype=float) for x in plano)
        clave = c.tobytes(), nn.tobytes(), e1.tobytes(), e2.tobytes()
        if getattr(self, "_plano", (None,))[0] != clave:
            a, b = self.enlaces.T
            s = (self.p - c) @ nn + 1e-7
            sa, sb = s[a], s[b]
            cruzan = sa * sb < 0
            cruza, sigue = np.nonzero(cruzan)[0], ~cruzan
            pa, pb = self.p[a[cruza]], self.p[b[cruza]]
            x = pa + (sa[cruza] / (sa[cruza] - sb[cruza]))[:, None] * (pb - pa) - c
            self._plano = clave, (_trozos(len(self.p), a[sigue], b[sigue]), a[cruza], b[cruza], np.c_[x @ e1, x @ e2], {})
        return self._plano[1]


def _trozos(n: int, a, b) -> np.ndarray:
    """El trozo de cada uno de los n nodos unidos por los enlaces a–b, numerados por su primer nodo."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    return connected_components(coo_matrix((np.ones(len(a), dtype=np.int8), (a, b)), shape=(n, n)), directed=False)[1]


def _ejes(malla, u) -> tuple:
    """Los dos ejes de inercia de la pieza perpendiculares a u."""
    e1, e2 = GA.base(u)
    v = np.asarray(malla.triangles_center, dtype=float) - np.asarray(malla.center_mass, dtype=float)
    w = np.asarray(malla.area_faces, dtype=float)
    q = np.c_[v @ e1, v @ e2]
    _, vec = np.linalg.eigh((q * w[:, None]).T @ q)
    return vec[0, 0] * e1 + vec[1, 0] * e2, vec[0, 1] * e1 + vec[1, 1] * e2


def _centradas(lo: float, hi: float, paso: float) -> np.ndarray:
    """Múltiplos de `paso` que cubren [lo, hi], simétricos respecto al 0; las posiciones impares son nodos: ± paso,
    ± 3·paso…"""
    n = int(math.ceil(max(-lo, hi) / paso)) + 1
    n += n % 2
    return paso * np.arange(-n, n + 1)


def _diagonales(q, lx, ly, x: int, y: int, sg: int) -> np.ndarray:
    """Los pares en diagonal (ejes x e y) que se pueden andar en dos pasos con material."""
    def toma(m, dx, dy):
        sl = [slice(None)] * 3
        sl[x] = slice(1, None) if dx else slice(None, -1)
        sl[y] = slice(1, None) if dy else slice(None, -1)
        return m[tuple(sl)]

    def liga(m, eje, otro, d):
        sl = [slice(None)] * 3
        sl[otro] = slice(1, None) if d else slice(None, -1)
        return m[tuple(sl)]
    a, b = (toma(q, 0, 0), toma(q, 1, 1)) if sg > 0 else (toma(q, 0, 1), toma(q, 1, 0))
    lado = 0 if sg > 0 else 1
    por1 = liga(lx, x, y, lado) & liga(ly, y, x, 1)
    por2 = liga(ly, y, x, 0) & liga(lx, x, y, 1 - lado)
    vale = (a >= 0) & (b >= 0) & (por1 | por2)
    return np.c_[a[vale], b[vale]]


# ------------------------------------------------------------------------------------------------------------------
# El árbol de caminos
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class Camino:
    """De un punto de carga a donde su camino se junta con otro ya visto (o a la sujeción)."""
    carga: int                         # su índice en los puntos de carga
    nombre: str
    puntos: np.ndarray                 # de la carga hacia la sujeción, cada PASO_CAMINO_MM
    tangentes: np.ndarray              # hacia la carga


@dataclass
class Arbol:
    """Los caminos de todas las cargas de una pieza hasta su sujeción."""
    red: Rejilla
    raiz: int                          # el nodo de la sujeción
    nombres: list                      # de los puntos de carga
    centros: list
    entradas: list                     # por punto de carga, [(punto por el que entra, sus nodos)]
    caminos: list = field(default_factory=list)
    sueltas: list = field(default_factory=list)         # los puntos de carga sin camino por el material
    viene: object = None               # por nodo, el siguiente hacia la sujeción
    menores: dict = field(default_factory=dict)         # lo que ya ha buscado ramales.menor

    def entero(self, c: Camino) -> Camino:
        """Un camino hasta la sujeción, sin pararse donde se junta con otro."""
        j = int(self.red.arbol.query(c.puntos[0])[1])
        camino = [j]
        while camino[-1] != self.raiz and self.viene[camino[-1]] >= 0:
            camino.append(int(self.viene[camino[-1]]))
        return Camino(c.carga, c.nombre, *suave(self.red.p[camino])) if len(camino) > 1 else c

    @property
    def uniones(self) -> list:
        """Los puntos de los tornillos de cada unión."""
        return [np.array([p for p, _ in e]) for e in self.entradas if len(e) > 1]

    def por(self, punto, carga: int) -> Camino | None:
        """El camino de una carga a la sujeción obligado a pasar por `punto` (el otro lado de un hueco)."""
        j = int(self.red.arbol.query(np.asarray(punto, dtype=float))[1])
        ida = self.red.desde(j)
        k = int(min(self.entradas[carga][0][1], key=lambda x: ida[0][x]))
        if not np.isfinite(ida[0][k]) or not np.isfinite(ida[0][self.raiz]):
            return None
        a, b = [k], [self.raiz]
        for camino in (a, b):
            while camino[-1] != j:
                camino.append(int(ida[1][camino[-1]]))
        p = self.red.p[a + b[-2::-1]]
        return Camino(carga, self.nombres[carga], *suave(p)) if len(p) > 1 else None


def arbol(red: Rejilla, puntos: list, raiz: int, principal: int) -> Arbol:
    """`puntos`: [(nombre, centro, [puntos por donde entra])]; `raiz` y `principal`, los índices de los dos extremos del
    tramo. El primer camino es el del principal; los demás acaban donde tocan a uno anterior."""
    r = int(red.arbol.query(puntos[raiz][1])[1])
    a = Arbol(red, r, [n for n, _, _ in puntos], [np.asarray(c, dtype=float) for _, c, _ in puntos],
              [[(np.asarray(p, dtype=float), red.cerca(p)) for p in ps] for _, _, ps in puntos])
    coste, viene = red.desde(r)
    a.viene = viene
    visto = np.zeros(len(red), dtype=bool)
    visto[r] = True
    for i in [principal] + [i for i in range(len(puntos)) if i not in (raiz, principal)]:
        suyos = red.cerca(puntos[i][1]) if len(a.entradas[i]) != 1 else a.entradas[i][0][1]
        j = int(suyos[np.argmin(coste[suyos])])
        if not np.isfinite(coste[j]):
            a.sueltas.append(i)
            continue
        camino = [j]
        while not visto[camino[-1]]:
            camino.append(int(viene[camino[-1]]))
        visto[camino] = True
        if len(camino) > 1:
            a.caminos.append(Camino(i, puntos[i][0], *suave(red.p[camino])))
    return a


def de_pieza(malla, origen, u, puntos: list, raiz: int, principal: int) -> Arbol:
    """El árbol de una pieza, con la rejilla más fina que haga falta para que todas las cargas lleguen a la sujeción: una
    pared más delgada que el paso no tiene puntos, y entonces faltaría un camino que sí hay."""
    from trimesh.triangles import closest_point
    tri = np.asarray(malla.triangles, dtype=float)
    lejos = [[float(np.linalg.norm(closest_point(tri, np.repeat([p], len(tri), axis=0)) - p, axis=1).min()) for p in ps]
             for _, _, ps in puntos]
    paso, a = None, None
    for _ in range(FINURAS):
        red = Rejilla(malla, origen, u, paso)
        if len(red):
            a = arbol(red, puntos, raiz, principal)
            mal = [i for i, (e, ds) in enumerate(zip(a.entradas, lejos))
                   if any(float(np.linalg.norm(red.p[n] - p, axis=1).min()) > d + 1.8 * red.paso
                          for (p, n), d in zip(e, ds))]
            a.sueltas = sorted(set(a.sueltas) | set(mal))
            if not a.sueltas:
                break
        paso = red.paso / 2
        if len(red) * 8 > NODOS_MAX:
            break
    return a


def suave(p: np.ndarray, paso: float = PASO_CAMINO_MM, ancho: float = 1.5) -> tuple:
    """(puntos cada `paso`, tangentes unitarias hacia el principio) del camino `p` de la rejilla, sin sus dientes: en cada
    punto, la recta que mejor va con los que tiene a `ancho` mm."""
    largo = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    s = np.linspace(0.0, largo[-1], max(2, int(round(largo[-1] / paso)) + 1))
    q = np.stack([np.interp(s, largo, p[:, k]) for k in range(3)], axis=1)
    d = s[None, :] - s[:, None]
    w = np.exp(-0.5 * (d / ancho) ** 2)
    m0, m1, m2 = w.sum(axis=1), (w * d).sum(axis=1), (w * d * d).sum(axis=1)
    det = np.maximum(m0 * m2 - m1 ** 2, 1e-12)[:, None]
    t = -(w * (m0[:, None] * d - m1[:, None]) / det) @ q
    return (w * (m2[:, None] - m1[:, None] * d) / det) @ q, t / np.maximum(np.linalg.norm(t, axis=1), 1e-9)[:, None]


# ------------------------------------------------------------------------------------------------------------------
# Los cortes de través a lo largo de un camino
# ------------------------------------------------------------------------------------------------------------------
AFINA_MM = 1.0                     # los dos cortes con que se afina hacia dónde va el material
PASO_RECTO_MM = 1.0
RECTO = math.cos(math.radians(2.0))
CRECE = 1.35                       # lo que puede crecer lo que ocupa la sección sin dejar de ser el mismo trozo
AL_LADO_MM = 1.0                   # el punto del camino, a esto o menos de la cara que se corta


def cara(malla, c, n) -> tuple:
    """(polígonos del corte por `c` perpendicular a n, (c, n, e1, e2))."""
    e1, e2 = GA.base(n)
    return GA.cortes(malla, c, n, e1, e2, [0.0])[0], (np.asarray(c, dtype=float), np.asarray(n, dtype=float), e1, e2)


def la_suya(polis: list, plano, q):
    """La cara del corte donde está el punto q; None si no hay ninguna cerca."""
    from shapely.geometry import Point
    x = np.asarray(q, dtype=float) - plano[0]
    p = Point(float(x @ plano[2]), float(x @ plano[3]))
    g = min(polis, key=lambda g: g.distance(p), default=None)
    return g if g is not None and g.distance(p) <= AL_LADO_MM else None


def centro3(g, plano) -> np.ndarray:
    c = g.centroid
    return plano[0] + c.x * plano[2] + c.y * plano[3]


def afinar(malla, q, n) -> tuple | None:
    """(centro, dirección) del trozo recto de material en que está q, empezando por la dirección n: cortar a ± AFINA_MM y
    unir los centros hasta que no se mueva. None si ahí no hay un trozo recto (las dos caras no son iguales)."""
    q = np.asarray(q, dtype=float)
    for _ in range(6):
        lados = []
        for sg in (-1, 1):
            polis, plano = cara(malla, q + sg * AFINA_MM * n, n)
            g = la_suya(polis, plano, q + sg * AFINA_MM * n)
            if g is None:
                return None
            lados.append((g, centro3(g, plano)))
        (g0, c0), (g1, c1) = lados
        if abs(g0.area - g1.area) > 0.1 * max(g0.area, g1.area):
            return None
        d = c1 - c0
        if float(np.linalg.norm(d)) < 1e-6 or float(d @ n) <= 0:
            return None
        antes, n = n, d / np.linalg.norm(d)
        if float(antes @ n) > RECTO:
            return (c0 + c1) / 2, n
    return None


@dataclass
class Recto:
    """Un trozo recto de material: de `s0` a `s1` (mm desde `origen`, a lo largo de n, que mira hacia la carga)."""
    origen: np.ndarray
    n: np.ndarray
    s0: float
    s1: float
    caja: tuple                        # lo que ocupa la sección en (e1, e2)


def recto(malla, q, t, hasta: float) -> Recto | None:
    """El trozo recto en que está el punto q de un camino que va hacia t: hasta donde la sección ocupa lo mismo (ni un
    codo, ni un ensanche), como mucho a `hasta` mm."""
    x = afinar(malla, q, t)
    if x is None:
        return None
    c, n = x
    e1, e2 = GA.base(n)

    def ocupa(alturas):
        return GA.cortes(malla, c, n, e1, e2, alturas)
    g0 = la_suya(ocupa([0.0])[0], (c, n, e1, e2), c)
    if g0 is None:
        return None
    caja = g0.bounds
    fines = []
    for sg in (-1.0, 1.0):
        previa, bien = caja, 0.0
        pasos = [sg * k * PASO_RECTO_MM for k in range(1, int(hasta / PASO_RECTO_MM) + 2)]
        mal = None
        for s, polis in zip(pasos, ocupa(pasos)):
            nueva = _mismo_trozo(polis, previa)
            if nueva is None:
                mal = s
                break
            previa, bien = nueva, s
        if mal is not None:
            for _ in range(7):                                     # dónde acaba, a centésimas
                m = (bien + mal) / 2
                nueva = _mismo_trozo(ocupa([m])[0], previa)
                if nueva is None:
                    mal = m
                else:
                    bien = m
        fines.append(bien)
    return Recto(c, n, fines[0], fines[1], caja)


def _mismo_trozo(polis: list, caja: tuple) -> tuple | None:
    """Lo que ocupan las caras que siguen a la de `caja`; None si no hay, si se sale de ella o si cambia de sitio."""
    from shapely.geometry import box
    suyas = [g for g in polis if g.intersects(box(*caja))]
    if not suyas:
        return None
    b = np.array([g.bounds for g in suyas])
    nueva = (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())
    for lo, hi in ((0, 2), (1, 3)):
        antes, ahora = caja[hi] - caja[lo], nueva[hi] - nueva[lo]
        if ahora > CRECE * antes + 0.05 or ahora < antes / CRECE - 0.05 or \
                abs(nueva[lo] + nueva[hi] - caja[lo] - caja[hi]) / 2 > 0.2 * antes + 0.1:
            return None
    return nueva
