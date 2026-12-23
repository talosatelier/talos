"""Los cortes de través de lo que no va a lo largo del tramo (encargo C13, D-183): un brazo lateral con carga, un codo, una
clavija. Cada punto de carga tiene su camino hasta la sujeción (camino.py); donde las secciones del tramo no lo cortan de
través, se corta perpendicular al material, y lo que lleva cada corte es lo que queda suelto si la pieza se parte por él.

Donde una cara sola no parte la pieza (dos caminos para la misma carga), no se sabe cuánto va por cada uno: cada cara se
calcula con la carga entera, y vale solo como cota (D-172, D-173)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import camino as CM
from . import concentracion as CO
from . import geometria as GA
from . import hueco as HU

DE_TRAVES = math.cos(math.radians(15.0))      # una sección a 15° del material como mucho va de través
CASI = math.cos(math.radians(12.0))           # menos que esto, el camino va a lo largo del tramo sin mirar más
CERCA_MM = 1.5                                # un punto del camino está mirado si una sección pasa a esto de él
CADA_MM = 1.0                                 # un punto del camino cada esto
MAS_AREA = 1.04                    # una sección del tramo vale si no pasa de esto por la de través (1/cos 15°)
CAMINO = math.cos(math.radians(25.0))         # el camino de una rejilla va a tumbos: con esto, la sección va de través a él
SEPARA_MM = 0.2
JUNTO_MM = 0.02
MAX_POR_TROZO = 400
INCLINA = (0.0, 15.0, 30.0, 45.0)             # sin trozo recto, la de menos área de estas inclinaciones
LADOS_JUNTOS = 1.5                            # un hueco así de largo como mucho, en anchos: sus dos lados trabajan juntos


@dataclass
class Suelto:
    """Lo que queda suelto al partir la pieza por un corte: con eso se equilibra la sección."""
    red: object
    fuera: np.ndarray                  # por nodo de la rejilla, ¿en el trozo suelto?
    fraccion: float                    # del peso de la pieza
    centro: np.ndarray                 # el de masas del trozo (mm)
    plano: tuple
    _vistos: dict = field(default_factory=dict)
    _justos: dict = field(default_factory=dict)

    def lado(self, punto) -> bool:
        """¿La carga que entra en `punto` va con el trozo suelto?"""
        if punto is self.centro:                           # su propio peso
            return True
        p = np.asarray(punto, dtype=float)
        justo = p.tobytes()
        if justo not in self._justos:
            self._justos[justo] = self._lado(p)
        return self._justos[justo]

    def _lado(self, p: np.ndarray) -> bool:
        clave = tuple(np.round(p, 4))
        if clave not in self._vistos:
            n = self.red.cerca(p)
            x = float(np.mean(self.fuera[n]))
            if abs(x - 0.5) <= 0.35:                       # justo en el corte: según de qué lado del plano cae
                c, nn = self.plano[0], self.plano[1]
                suelto_delante = float((self.centro - c) @ nn) > 0
                self._vistos[clave] = (float((p - c) @ nn) > 0) == suelto_delante
            else:
                self._vistos[clave] = x > 0.5
        return self._vistos[clave]


@dataclass
class CorteSuelto:
    """Un corte de través fuera del tramo, listo para calcular."""
    caras: list                        # los polígonos que lo forman
    plano: tuple                       # (punto, n, e1, e2)
    suelto: Suelto
    trozo: int                         # los del mismo trozo recto llevan el mismo
    a_lo_largo: float                  # dónde está, a lo largo de ese trozo recto (mm)
    cota: bool = False
    hueco: tuple | None = None         # con los dos lados de un hueco: de dónde a dónde va, desde el plano del corte


class Secciones:
    """Las secciones ya hechas, para saber si un punto de un camino está mirado."""

    def __init__(self, filas: list):
        """`filas`: [(punto, n, e1, e2, forma (shapely), fiable)]. `fiable`: va de través a su material y no es una cota."""
        self.filas = list(filas)
        self._a = None
        self._cascos: list = []        # por fila, (lo que ocupa su forma, sin entrantes; su área)
        self._junto: dict = {}         # por punto, (cuántas filas se han mirado ya, las que pasan por él)

    def mete(self, x: CorteSuelto):
        from shapely.ops import unary_union
        self.filas.append((*x.plano, unary_union(x.caras), not x.cota))

    def con(self, q) -> list:
        """Las que pasan por q y lo contienen: [(n, área, fiable)]."""
        return [(self.filas[k][1], self._cascos[k][1], self.filas[k][5]) for k in self._cerca(q)]

    def _cerca(self, q) -> list:
        """Los índices de las que pasan por q y lo contienen. Por un punto se pregunta muchas veces: solo se miran las que se
        han metido desde la última."""
        import shapely
        q = np.asarray(q, dtype=float)
        clave = q.tobytes()
        vistas, out = self._junto.get(clave, (0, []))
        if vistas == len(self.filas):
            return out
        if self._a is None or len(self._a[0]) != len(self.filas):
            self._a = np.array([f[0] for f in self.filas]).reshape(-1, 3), np.array([f[1] for f in self.filas]).reshape(-1, 3)
            self._cascos += [(f[4].convex_hull, float(f[4].area)) for f in self.filas[len(self._cascos):]]
        d = np.abs(np.einsum("ij,ij->i", q - self._a[0][vistas:], self._a[1][vistas:]))
        cerca = np.nonzero(d <= CERCA_MM)[0] + vistas
        if len(cerca):
            v = [(q - self.filas[k][0], *self.filas[k][2:4]) for k in cerca]
            xy = shapely.points([(float(x @ e1), float(x @ e2)) for x, e1, e2 in v])
            lejos = shapely.distance([self._cascos[k][0] for k in cerca], xy)
            out = out + [int(k) for k, x in zip(cerca, lejos) if x <= CM.AL_LADO_MM]
        self._junto[clave] = len(self.filas), out
        return out

    def ya_entra(self, q, entra) -> bool:
        """¿Está la carga que entra por `entra` justo delante de una de las secciones de q, dentro de lo que ocupa, a menos
        del lado de la sección? Entonces lo que queda de camino es ir a buscar su punto: lo lleva esa sección."""
        from shapely.geometry import Point
        v = np.asarray(entra, dtype=float) - np.asarray(q, dtype=float)
        largo = float(np.linalg.norm(v))
        for k in self._cerca(q):
            punto, n, e1, e2, _, fiable = self.filas[k]
            casco, area = self._cascos[k]
            if fiable and largo <= math.sqrt(area):
                w = np.asarray(entra) - punto
                if casco.distance(Point(float(w @ e1), float(w @ e2))) <= CM.AL_LADO_MM:
                    return True
        return False

    def de_traves(self, q, tau) -> bool:
        return any(fiable and abs(float(n @ tau)) >= CAMINO for n, _, fiable in self.con(q))

    def mira(self, malla, arb, q, tau, entra) -> bool:
        """¿Está mirado el punto q de un camino que allí va hacia tau, a la carga que entra por `entra`? Si pasa por él una
        sección de través al camino; si no, una que tenga la carga justo delante, o que no tenga mucha más área que la menor
        que parte la pieza por q. Entre los tornillos de una unión basta con que pase una: allí la carga va de cada tornillo a
        los demás."""
        cerca = self.con(q)
        if any(fiable and abs(float(n @ tau)) >= CAMINO for n, _, fiable in cerca):
            return True
        if not cerca:
            return False
        if entre_tornillos(q, arb.uniones) or self.ya_entra(q, entra):
            return True
        x = menor(malla, arb, q, tau)
        if x is None:
            return any(fiable for _, _, fiable in cerca)
        area = sum(g.area for g in x[0])
        return any((fiable or x[3]) and a <= MAS_AREA * area for _, a, fiable in cerca)


def menor(malla, arb, q, tau) -> tuple | None:
    """(caras, plano, Suelto, cota, hueco) de la sección de menos área que pasa por q, a 45° del camino como mucho, y parte la
    pieza; las que solo valen como cota, si no hay otra. None si ninguna la parte."""
    clave = np.round(np.r_[q, tau], 9).tobytes()
    if clave not in arb.menores:
        arb.menores[clave] = _menor(malla, arb, q, tau)
    return arb.menores[clave]


def _menor(malla, arb, q, tau) -> tuple | None:
    mejor = None
    base = CM.cara(malla, q, tau)
    e1, e2 = base[1][2], base[1][3]
    for g in INCLINA:
        for eje, sg in ((e1, 1), (e1, -1), (e2, 1), (e2, -1)) if g else ((e1, 1),):
            a = sg * math.radians(g)
            polis, plano = CM.cara(malla, q, math.cos(a) * tau + math.sin(a) * np.cross(eje, tau)) if g else base
            suya = CM.la_suya(polis, plano, q)
            if suya is None or (mejor is not None and not mejor[0][0] and suya.area >= mejor[0][1]):
                continue
            grupo, suelto, cota, hueco = _caras_que_parten(malla, arb, plano, polis, suya)
            if suelto is None:
                continue
            clave = (cota, sum(x.area for x in grupo))
            if mejor is None or clave < mejor[0]:
                mejor = (clave, (grupo, plano, suelto, cota, hueco))
    return None if mejor is None else mejor[1]


def partir(arb, plano, caras: list) -> Suelto | None:
    """Lo que queda suelto, con alguna carga, al partir la pieza por esas caras. None si no se parte: si la sujeción sigue
    unida a todas las cargas, o si una carga que se suelta por aquí sigue agarrada a la pieza por otra rama que ese plano no
    corta (los dos brazos de una horquilla)."""
    g = arb.red.grupos(plano, caras)
    s = Suelto(arb.red, g != g[arb.raiz], 0.0, None, plano)
    if not s.fuera.any():
        return None
    s.fraccion, s.centro = float(s.fuera.mean()), arb.red.p[s.fuera].mean(axis=0)
    c, n = plano[0], plano[1]
    alguna = False
    for e in arb.entradas:
        nodos = np.unique(np.concatenate([x for _, x in e]))
        f = s.fuera[nodos]
        if not f.any():
            continue
        if not f.all():
            z = (arb.red.p[nodos] - c) @ n
            lado = 1.0 if float(z[f].mean()) > float(z[~f].mean()) else -1.0
            if float(np.mean(lado * z[~f] > 2 * arb.red.paso)) > 0.2 or float(np.mean(lado * z[f] < -2 * arb.red.paso)) > 0.2:
                return None
        alguna = alguna or any(s.lado(p) for p, _ in e)
    return s if alguna else None


def sueltas(arb, plano, caras: list) -> frozenset:
    """Qué tornillos y qué cargas quedan al otro lado de la sujeción al cortar esas caras."""
    if not caras:
        return frozenset()
    g = arb.red.grupos(plano, caras)
    fuera = g != g[arb.raiz]
    return frozenset((k, j) for k, e in enumerate(arb.entradas) for j, (_, n) in enumerate(e)
                     if float(np.mean(fuera[n])) > 0.5)


def _caras_que_parten(malla, arb, plano, polis: list, suya, seguido: bool = False) -> tuple:
    """(caras, Suelto, cota, hueco): la cara del camino si ella sola parte la pieza; si no, las que hagan falta. Si son los
    dos lados de un hueco corto, trabajan juntas; y de uno largo, si el hueco se corta entero (`seguido`): lo que les falta
    lo ve marco.py. Si no, cada cara vale solo como cota."""
    s = partir(arb, plano, [suya])
    if s is not None:
        return [suya], s, False, None
    grupo = [suya]
    for g in sorted((g for g in polis if g is not suya), key=lambda g: g.distance(suya)):
        grupo.append(g)
        s = partir(arb, plano, grupo)
        if s is not None:
            for x in list(grupo[1:-1]):                    # las que sobran
                menos = [y for y in grupo if y is not x]
                otro = partir(arb, plano, menos)
                if otro is not None:
                    grupo, s = menos, otro
            hueco = _hueco_entre(malla, plano, grupo)
            return grupo, s, hueco is None or not (seguido or hueco[2]), hueco and hueco[:2]
    return [suya], None, False, None


def _hueco_entre(malla, plano, caras: list) -> tuple | None:
    """(desde, hasta, corto) del hueco que separa esas caras (mm desde el plano, a lo largo de su normal), si son los dos
    lados de uno, o de varios en fila; None si no. Corto: redondo o poco más largo que ancho."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    from shapely.ops import unary_union
    c, n, e1, e2 = plano
    medio = unary_union(caras).centroid
    out, corto = [], True
    orden = [caras[0]]
    for g in sorted(caras[1:], key=lambda g: g.distance(caras[0])):
        otra = min(orden, key=lambda x: x.distance(g))
        orden.append(g)
        a, b = nearest_points(otra, g)
        w2 = np.array([b.x - a.x, b.y - a.y])
        if float(np.linalg.norm(w2)) < 1e-9:
            return None
        w2 = w2 / np.linalg.norm(w2)
        w = w2[0] * e1 + w2[1] * e2
        v = np.array([medio.x, medio.y])                   # a media hondura, no en una cara de la pieza
        v = v + ((np.array([a.x + b.x, a.y + b.y]) / 2 - v) @ w2) * w2
        p = c + v[0] * e1 + v[1] * e2
        polis = GA.cortes(malla, p, np.cross(n, w), n, w, [0.0])[0]
        h = next((h for x in polis for h in x.interiors if HU.dentro(h, Point(0.0, 0.0))), None)
        if h is None:
            return None
        x = np.asarray(h.coords)
        corto = corto and (HU.es_redondo(h) or float(np.ptp(x[:, 0])) <= LADOS_JUNTOS * float(np.ptp(x[:, 1])))
        out.append((float(x[:, 0].min()), float(x[:, 0].max())))
    return min(a for a, _ in out), max(b for _, b in out), corto


def entre_tornillos(q, uniones: list) -> bool:
    """¿Está q entre los tornillos de una unión? Allí la carga no va a lo largo del camino: de cada tornillo, a los demás."""
    for t in uniones:
        c = t.mean(axis=0)
        if float(np.linalg.norm(np.asarray(q) - c)) <= float(np.linalg.norm(t - c, axis=1).max()):
            return True
    return False


class Tramo:
    """Lo que ya cortan las secciones del tramo, para saber qué falta."""

    def __init__(self, t, ests: list, derechas: list):
        """`derechas`: por estación, las ramas cuyos centros van a lo largo de u."""
        self.t = t
        self.e = [(e.s, [(e.ramas[i], i in d) for i in e.quedan]) for e, d in zip(ests, derechas) if e.quedan]
        self.s = np.array([s for s, _ in self.e])

    def _en(self, q):
        """Las ramas de las estaciones que pasan junto a q y lo contienen, de la más cercana a la más lejana."""
        if not len(self.s):
            return
        from shapely.geometry import Point
        d = np.asarray(q, dtype=float) - self.t.origen
        p, s = Point(float(d @ self.t.e1), float(d @ self.t.e2)), float(d @ self.t.u)
        for k in np.argsort(np.abs(self.s - s), kind="stable")[:6]:
            if abs(self.s[k] - s) > CERCA_MM:
                return
            for r, derecha in self.e[k][1]:
                if r.casco().distance(p) <= CM.AL_LADO_MM:
                    yield r, derecha

    def area(self, q) -> float | None:
        """El área de la sección que pasa por q; None si no hay."""
        return next((float(r.maciza.area) for r, _ in self._en(q)), None)

    def derecha(self, q) -> bool:
        """¿Pasa por q una sección de una rama que va a lo largo del tramo? Junto a un agujero el camino lo rodea y va de
        lado, pero la sección es la de los dos lados, y va de través si van sus centros."""
        return any(d for _, d in self._en(q))


def trozos_rectos(malla, aristas: CO.Aristas, arb, c, tramo: Tramo, otras: Secciones, paso: float, primero: int) -> tuple:
    """([CorteSuelto], [puntos del camino que se quedan con esos cortes]) de los trozos rectos de un camino que no van a lo
    largo del tramo, cortados de través. Los mete también en `otras`."""
    u = tramo.t.u
    q, tau = c.puntos, c.tangentes
    largo = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    hechos, suyos_q = [], []
    i, n, trozo = 0, len(q), primero
    while i < n:
        area = tramo.area(q[i])
        if area is not None and tramo.derecha(q[i]) and (abs(float(tau[i] @ u)) >= CASI or
                                                         entre_tornillos(q[i], arb.uniones)):
            i += 1
            continue
        if otras.de_traves(q[i], tau[i]):                  # ya lo cortó el camino de otra carga
            suyos_q.append(q[i])
            i += 1
            continue
        r = CM.recto(malla, q[i], tau[i], largo[-1] - largo[i] + 5.0)
        if r is None:
            i += 1
            continue
        s = (q - r.origen) @ r.n
        j = i
        while j < n and r.s0 - 1e-6 <= s[j] <= r.s1 + 1.0:
            j += 1
        j = max(j, i + 1)
        if abs(float(r.n @ u)) >= DE_TRAVES and area is not None:
            i = j
            continue
        otra, cota = _la_que_parte(malla, arb, r)
        if area is not None and ((tramo.derecha(q[i]) and (otra is None or cota)) or
                                 (otra is not None and area <= MAS_AREA * otra)):
            i = j
            continue
        suyos = _del_trozo(malla, aristas, arb, r, r.s0, min(r.s1, float(s[i:j].max())), paso, trozo)
        if not suyos:
            i += 1
            continue
        hechos += suyos
        for x in suyos:
            otras.mete(x)
        trozo += 1
        suyos_q += list(q[i:j])
        i = j
    return hechos, suyos_q


def codos(malla, arb, c, tramo: Tramo, secciones: Secciones, primero: int) -> list:
    """[CorteSuelto] de lo que sigue sin mirar de un camino (un codo, un nudo): la menor sección que parte la pieza por cada
    punto. Los mete también en `secciones`."""
    q, tau = c.puntos, c.tangentes
    hechos, n, trozo = [], len(q), primero
    cada = max(1, int(round(CADA_MM / CM.PASO_CAMINO_MM)))
    for i in sorted({*range(0, n, cada), n - 1}):
        if secciones.mira(malla, arb, q[i], tau[i], q[0]):
            continue
        x = menor(malla, arb, q[i], tau[i])
        if x is None or (x[3] and tramo.derecha(q[i])):
            continue
        y = CorteSuelto(x[0], x[1], x[2], trozo, 0.0, x[3], x[4])
        hechos.append(y)
        secciones.mete(y)
        trozo += 1
    return hechos


def _del_trozo(malla, aristas, arb, r, s0: float, s1: float, paso: float, trozo: int) -> list:
    """Los cortes de un trozo recto: cada `paso`, donde cambia la sección y a los dos lados de cada esquina viva."""
    e1, e2 = GA.base(r.n)
    v = np.asarray(malla.vertices, dtype=float) - r.origen
    caja = np.asarray(r.caja) + np.array([-0.5, -0.5, 0.5, 0.5])

    def dentro(x):
        a, b = x @ e1, x @ e2
        return (a >= caja[0]) & (a <= caja[2]) & (b >= caja[1]) & (b <= caja[3])
    cotas = np.unique((v @ r.n)[dentro(v)])
    cotas = cotas[(cotas > s0) & (cotas < s1)]
    cotas = np.unique(np.r_[s0, cotas, s1])
    alturas = [k * paso for k in range(math.ceil(s0 / paso), math.floor(s1 / paso) + 1)] + [s0 + 1e-3, s1 - 1e-3]
    if len(cotas) > 1:
        medios = (cotas[:-1] + cotas[1:]) / 2
        ultimo = -math.inf
        for x in medios:
            if x - ultimo >= SEPARA_MM:
                alturas.append(float(x))
                ultimo = x
    viva = ~np.isfinite(aristas.radio)
    for p in (aristas.p0[viva] - r.origen, aristas.p1[viva] - r.origen):
        x = (p @ r.n)[dentro(p)]
        alturas += [float(y + sg * JUNTO_MM) for y in np.unique(np.round(x, 6)) for sg in (-1, 1)]
    alturas = np.unique(np.round([x for x in alturas if s0 - 1e-9 <= x <= s1 + 1e-9], 6))
    if len(alturas) > MAX_POR_TROZO:
        alturas = alturas[np.unique(np.linspace(0, len(alturas) - 1, MAX_POR_TROZO).round().astype(int))]
    out = []
    for s, polis in zip(alturas, GA.cortes(malla, r.origen, r.n, e1, e2, alturas)):
        centro = r.origen + s * r.n
        plano0 = (r.origen + s * r.n, r.n, e1, e2)
        suya = CM.la_suya(polis, plano0, centro) or min(
            (g for g in polis if g.distance(_caja(r.caja)) <= 1e-6), key=lambda g: -g.area, default=None)
        if suya is None:
            continue
        grupo, suelto, cota, hueco = _caras_que_parten(malla, arb, plano0, polis, suya, seguido=True)
        if suelto is None:
            continue
        out.append(CorteSuelto(grupo, plano0, suelto, trozo, float(s), cota, hueco))
    return out


def _caja(b):
    from shapely.geometry import box
    return box(*b)


def _la_que_parte(malla, arb, r) -> tuple:
    """(área, cota) de la sección del trozo recto por la que se parte la pieza; si solo vale como cota, la de su cara. (None,
    False) si no se parte."""
    polis, plano = CM.cara(malla, r.origen, r.n)
    g = CM.la_suya(polis, plano, r.origen)
    if g is None:
        return None, False
    grupo, suelto, cota, _ = _caras_que_parten(malla, arb, plano, polis, g)
    return (None, False) if suelto is None else (g.area, True) if cota else (sum(x.area for x in grupo), False)
