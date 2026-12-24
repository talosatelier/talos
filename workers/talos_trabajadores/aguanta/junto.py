"""Lo que pasa junto a los cambios de forma de una pieza (encargo C12): de cada sección calculada como viga, la tensión
en los agujeros, los escalones, las entallas y las esquinas vivas que tiene al lado (las fórmulas, en concentracion.py).

Debajo de la cabeza de un tornillo no se mira: lo que aprieta allí va en `aplastamiento`. Al borde de la cabeza, sí."""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from . import concentracion as CO
from . import geometria as GA
from . import secciones as SE

MAX_SITIOS = 2000                  # cambios de forma medidos por pieza como mucho
CERCA_MM = 1.6                     # una sección vale para un cambio de forma a esto o menos de ella
ESQUINA_VENTANA = 1.7              # lo más que sube en la esquina de una ventana lo que flexan sus dos lados
TOPE_K = 120.0                     # más que cualquier K de concentracion.py con 0,2 mm de material al borde (D-196)
ACABA_MM = 0.5                     # la tira no sale por el otro lado de lo ancho si no sigue por su mitad más de esto
TOPE_CAPAS = 10.0                  # lo mismo, para lo que va de capa a capa junto a una esquina (D-202)
PERFIL_GRADOS = 5.0                # el corte casi de través a la tira: la esquina, de perfil en su plano (D-292)
CAPAS_GRADOS = 15.0                # un corte vale para una tira si su normal va a menos de esto de ella (D-202, D-292)
DEMASIADOS = f"it has more than {MAX_SITIOS} shape changes that could govern and not all are measured"
FUERA = "there is an opening so long or with such a sharp tip that it is outside the range of its formula"
SIN_SECCION = "there is a shape change that could govern and has no section calculated straight across next to it"
SIN_TIRA = ("there is a sharp corner with no section straight across either of its two strips: what goes from layer to layer next "
            "to it is not calculated")
LEJOS_MM = 5.0                     # la sección con la que se juzga un cambio de forma que no tiene ninguna al lado
JUSTO_MM = 1e-4                    # una sección a menos de esto de una arista no está a ninguno de sus dos lados
TOCA_MM = 0.25                     # el punto está en la sección si cae a esto o menos de ella
MAX_ARISTAS = 4000


@dataclass
class Corte:
    """Una rama de una estación cortada por su plano: el punto por el que pasa, la dirección del material y la base."""
    estacion: object
    indice: int
    rama: object                       # operacion.RamaGeo
    punto: np.ndarray
    n: np.ndarray
    e1: np.ndarray
    e2: np.ndarray
    propio: bool                       # perpendicular al material, no a u
    u: np.ndarray
    centro: np.ndarray                 # 3D

    @property
    def fiable(self) -> bool:
        """¿Va de través? La de un trozo suelto, siempre que no sea una cota; la de una estación, si su rama va a lo largo
        del tramo."""
        e = self.estacion
        return not e.cota if self.propio else e.derechas is None or self.indice in e.derechas

    @property
    def altura(self) -> float:
        """Dónde está, a lo largo de su trozo recto o del tramo."""
        e = self.estacion
        return e.a_lo_largo if self.propio and e.a_lo_largo is not None else e.s

    @property
    def plano(self):
        return (self.punto, self.n, self.e1, self.e2) if self.propio else None

    @property
    def delante(self):
        """De qué lado cae una carga. En un corte propio, las de cerca según su plano (la estación las confundiría) y las
        de lejos según u, que es como avanza el material. Con `suelto`, las que se quedan sin sujeción al partir por aquí."""
        if self.estacion.suelto is not None:
            return self.estacion.suelto.lado
        if not self.propio:
            return None
        a, b, c, d = self.rama.maciza.bounds
        cerca = max(c - a, d - b)

        def lado(p):
            v = np.asarray(p, dtype=float) - self.centro
            x = float(v @ self.n)
            return x > 1e-9 if np.linalg.norm(v) <= cerca else float(v @ self.u) > 0
        return lado

    def en_plano(self, p) -> np.ndarray:
        v = np.asarray(p, dtype=float) - self.punto
        return np.stack([v @ self.e1, v @ self.e2], axis=-1)


def cortes_de(estaciones: list, t) -> list:
    """Todos los cortes que se calculan, estación a estación."""
    out = []
    for e in estaciones:
        if not e.quedan:
            continue
        if e.propios:
            pares = [(j, r, plano) for j, (r, plano) in enumerate(e.propios)]
        else:
            pares = [(i, e.ramas[i], None) for i in e.quedan]
        for i, r, plano in pares:
            punto, n, e1, e2 = plano or (t.origen + e.s * t.u, t.u, t.e1, t.e2)
            c = r.maciza.centroid
            out.append(Corte(e, i, r, punto, n, e1, e2, plano is not None, t.u, punto + c.x * e1 + c.y * e2))
    return out


def por_estacion(cortes: list) -> list:
    return [(e, list(g)) for e, g in ((k, list(v)) for k, v in groupby(cortes, key=lambda c: c.estacion))]


def ventana(f: dict, r):
    """En una rama de varias caras (a los lados de un agujero o una ventana), lo que el cortante flexa a cada lado a lo
    largo del hueco, como los dos cordones de un marco: |V|·|s − medio|·c/ΣI (MPa), sumado a σ. En un agujero redondo
    es poco; en una ventana larga, manda."""
    if f.get("sigma_mpa") is None or r.ventana is None or len(r.caras) < 2 or r.ventana[1] - r.ventana[0] < 1e-6:
        return
    props = r.props_caras()
    a, b = max(((p, q) for i, p in enumerate(props) for q in props[i + 1:]),
               key=lambda x: float(np.linalg.norm(x[0].centro - x[1].centro)))
    w = (b.centro - a.centro) / np.linalg.norm(b.centro - a.centro)
    medio = sum(r.ventana) / 2
    inercia = sum(float(w @ p.j @ w) for p in props)
    lejos = max(float(np.abs(p.vertices @ w).max()) for p in props)
    v = max(abs(float(c[5] @ w)) for c in f["fields"])
    c = f.get("cut")
    s = f["s_mm"] if c is None else c.altura
    extra = v * abs(s - medio) * lejos / inercia
    f["window_mpa"] = extra
    f["sigma_mpa"] += extra
    f["sigma_eq_mpa"] = math.sqrt(f["sigma_mpa"] ** 2 + 3 * f["tau_mpa"] ** 2)


def de_la_ventana(extra: float, hueco: tuple | None, radio: float, redondo: bool = True) -> float:
    """De lo que suma `ventana`, lo que llega al borde de un agujero redondo: nada si la ventana es él mismo (el cortante ya
    va en su fórmula, y en el medio del agujero, donde manda, es cero); entero si está en un lado de otra mayor. En el de
    uno alargado, siempre entero."""
    return 0.0 if hueco is None or (redondo and hueco[1] - hueco[0] <= 2.1 * radio) else extra


def por_la_esquina(x: CO.Sitio, hueco: tuple | None) -> float:
    """Cuánto sube lo de `ventana` en el borde de un agujero: si la ventana es él mismo, lo que sus esquinas en la raíz de
    los dos lados (contrastado con un cálculo plano: hasta 0,7 en ranuras y 1,68 con esquinas de a/r entre 2,4 y 9); si está
    en un lado de otra mayor, como cualquier otra tensión, 1 + 2k."""
    if hueco is not None and hueco[1] - hueco[0] <= 2.1 * x.radio * x.lados:
        return min(ESQUINA_VENTANA, 1 + 2 * math.sqrt(max(x.k - 1.0, 0.0)))
    return 1 + 2 * x.k


def dudas(filas: list, e, t, cargas: list, delta_nm: float):
    """`doubt_mpa` de cada brazo de una horquilla: lo que podría llevar de más y la sección compuesta no ve. Como voladizo
    desde donde entra la carga: el par de fuerzas con que pasa la torsión; y en el brazo de la rueda loca, el empujón en
    su eje que le toca al flexarse el de la salida, 1,5·T/(1 + k) de momento donde se juntan (marco de dos brazos, k =
    rigidez del de la salida entre la del otro)."""
    if len(filas) < 2 or e.propios or any(f["sigma_mpa"] is None for f in filas) or e.horquilla is None:
        return
    s_k, largo = e.horquilla
    dist = abs(e.s - s_k)
    props = [f["cut"].rama.calc().propiedades() for f in filas]
    centros = np.array([f["point_mm"] for f in filas])
    lejos = max(((i, j) for i in range(len(filas)) for j in range(i + 1, len(filas))),
                key=lambda x: float(np.linalg.norm(centros[x[0]] - centros[x[1]])))
    h = centros[lejos[1]] - centros[lejos[0]]
    h = h / np.linalg.norm(h)
    for i, (f, p) in enumerate(zip(filas, props)):
        m = [f["torque_force_n"] * dist / 1000 * h]
        for k in cargas:
            if k.par_eje is None or "near" not in k.extra or not k.extra.get("idler") or \
                    abs(float((k.punto - t.origen) @ t.u) - s_k) > 1e-6:
                continue
            ee = np.asarray(k.par_eje[0], dtype=float)
            sal = int(np.argmin(np.linalg.norm(centros - k.extra["near"], axis=1)))
            if i == sal:
                continue
            w = np.cross(ee, t.u)
            w2 = np.array([w @ t.e1, w @ t.e2])
            rig = [float(w2 @ q.j @ w2) for q in (props[sal], p)]
            par = abs(float(k.par_eje[1])) + delta_nm
            m.append(1.5 * par / (1 + rig[0] / rig[1]) * min(dist / largo, 1.0) * ee)
        f["doubt_about"] = "fork"
        f["doubt_mpa"] = sum(float(np.max(np.abs(p.vertices @ SE.gradiente(p, [x @ t.e1, x @ t.e2])))) for x in m)


class Junto:
    """Los cambios de forma de una pieza y, de cada uno, las secciones que tiene a los lados."""

    def __init__(self, malla, aristas: CO.Aristas, cortes: list, tornillos: list, cargas: list = ()):
        self.malla, self.a, self.cortes, self.cargas = malla, aristas, cortes, cargas
        self.sitios: dict = {}
        self.cabeza = self._cabezas(tornillos)
        self.lejos: list = []           # [(arista, corte)]: las que no tienen ninguna a CERCA_MM, con la más cercana
        self.pares = self._pares()
        self.tiras = self._tiras()
        self._suyas: dict = {}
        self._jotas: dict = {}
        # lo que solo depende de la forma, que se repite en cada caso (encargo 5): hecho una vez
        self._claves: dict = {}
        self._puntas_de: dict = {}
        self._bordes: dict = {}
        self._anchos: dict = {}
        self._placas: dict = {}
        self._largos = [float(np.linalg.norm(x)) for x in aristas.p1 - aristas.p0]

    def _cabezas(self, tornillos: list) -> np.ndarray:
        """Por arista: NaN, nada; el radio de la cabeza, si es la pared del agujero de un tornillo; −1, si queda debajo
        de una cabeza (no se mira)."""
        a = self.a
        out = np.full(len(a), np.nan)
        medio = (a.p0 + a.p1) / 2
        for p, eje, largo, r_c in tornillos:
            v = medio - p
            z = v @ eje
            radial = np.linalg.norm(v - np.outer(z, eje), axis=1)
            cerca = (radial < r_c) & (z > -largo) & (z < 2 * largo)
            suya = cerca & np.isfinite(a.radio) & (np.abs(a.eje @ eje) > 0.99) & \
                (np.abs(radial - np.nan_to_num(a.radio)) < 0.15 * radial)
            out[cerca & ~suya] = -1.0
            out[suya & ~(out == -1.0)] = r_c
        return out

    def _pares(self) -> list:
        """[(arista, corte)]: por arista, la sección más cercana a cada lado entre las que la contienen; y si esa corta la
        arista a medias (el tramo va un poco inclinado), también la más cercana que la deja entera a un lado: en la otra la
        tensión sale diluida (D-197)."""
        from shapely.geometry import Point
        a = self.a
        if not len(a) or not self.cortes:
            return []
        medio = (a.p0 + a.p1) / 2
        punto = np.array([c.punto for c in self.cortes])
        n = np.array([c.n for c in self.cortes])
        sirve = np.nonzero(~(self.cabeza == -1.0))[0]
        if len(sirve) > MAX_ARISTAS:               # una malla muy fina: una por cada medio milímetro y radio
            claves = np.round(np.c_[medio[sirve] * 2, np.nan_to_num(a.radio[sirve], nan=-1.0) * 4])
            _, primero = np.unique(claves, axis=0, return_index=True)
            sirve = sirve[np.sort(primero)]
        out = []
        for j in sirve:
            d = np.einsum("ij,ij->i", medio[j] - punto, n)
            d0, d1 = np.einsum("ij,ij->i", a.p0[j] - punto, n), np.einsum("ij,ij->i", a.p1[j] - punto, n)
            entera = (d0 > 0) == (d1 > 0)
            mandas: dict = {}                      # por dirección: los cortes de un mismo trozo recto llevan la misma
            cerca = np.nonzero(np.abs(d) <= LEJOS_MM)[0]
            lados = {}
            for q in cerca[np.argsort(np.abs(d[cerca]), kind="stable")]:
                lejos = abs(d[q]) > CERCA_MM
                if lejos and lados:
                    break
                lado = d[q] > 0
                if lados.get(lado, False):
                    continue
                justo = abs(d[q]) < JUSTO_MM               # en la cara misma de un hombro: puede ser la ancha o la estrecha
                if lado in lados and not entera[q]:
                    continue
                c = self.cortes[q]
                if id(c.n) not in mandas:
                    mandas[id(c.n)] = a.manda(j, c.n)
                if not mandas[id(c.n)]:
                    continue
                if c.rama.maciza.distance(Point(*c.en_plano(medio[j]))) > TOCA_MM:
                    continue
                if lejos:
                    if c.fiable:
                        self.lejos.append((int(j), int(q)))
                        break
                    continue
                if not justo:
                    lados[lado] = bool(entera[q])
                out.append((int(j), int(q)))
                if len(lados) == 2 and all(lados.values()):
                    break
        return out

    def sin_memoria(self) -> bool:
        """¿Lo que da `mirar` no depende de lo que se haya mirado antes? Si caben todos los sitios de la pieza sin llegar a
        MAX_SITIOS y los que se guardan juntos (a milésimas) llevan justo la misma dirección."""
        de = {(j, self._clave(c), np.asarray(getattr(c, "n", c)).tobytes()) for j, c in (
            *((j, self.cortes[q]) for j, q in self.pares + self.lejos),
            *((j, x) for j, tiras in self.tiras.items() for d, _, lista in tiras
              for x in (d, *(self.cortes[q] for _, q in lista))))}
        return len(de) < MAX_SITIOS and len({x[:2] for x in de}) == len(de)

    def _punto(self, j: int) -> np.ndarray:
        """Donde se mide una arista: ni en la mitad justa ni en un vértice (el plano que pasa por un vértice de la malla no
        corta limpio)."""
        return self.a.p0[j] + 0.4371 * (self.a.p1[j] - self.a.p0[j])

    def _sitio(self, j: int, c) -> CO.Sitio | None:
        """El cambio de forma de la arista j, de perfil con el material a lo largo de la normal del corte c (o de una
        dirección)."""
        clave = (j, self._clave(c))
        if clave not in self.sitios:
            a = self.a
            self.sitios[clave] = CO.medir(
                lambda o, m, e1, e2: GA.cortes(self.malla, o, m, e1, e2, [0.0])[0], self._punto(j), a.normal[j],
                np.asarray(getattr(c, "n", c), dtype=float), a.eje[j], float(a.radio[j]))
        return self.sitios[clave]

    def _clave(self, c) -> tuple:
        """La dirección de un corte (o una dirección), a milésimas."""
        if id(c) not in self._claves:
            self._claves[id(c)] = tuple(np.round(np.asarray(getattr(c, "n", c), dtype=float), 3))
        return self._claves[id(c)]

    def _puntas(self, j: int, c: Corte, centro) -> np.ndarray:
        """Las dos puntas de la arista j en el plano del corte c, desde `centro`."""
        clave = j, id(c), id(centro)
        if clave not in self._puntas_de:
            self._puntas_de[clave] = c.en_plano(np.array([self.a.p0[j], self.a.p1[j]])) - centro, centro
        return self._puntas_de[clave][0]

    def _tiras(self) -> dict:
        """{arista: [(d, n, [(s, corte)])]}: de cada esquina viva con alguna sección cerca, sus dos tiras (d, a lo largo de
        cada cara y de través a la arista, alejándose de ella; n, la normal de esa cara) y, de cada tira, los cortes que van de
        través a ella (CAPAS_GRADOS) y la contienen, del lado de la tira, por s (lo que se aleja de la esquina) hasta LEJOS_MM.
        La fila de capa a capa de la esquina viva se mide con ellos y no con el corte que le tocó al lado, que puede ir oblicuo
        a las dos tiras o no ser de ninguna (D-292)."""
        from shapely.geometry import Point
        a = self.a
        js = sorted({j for j, _ in self.pares + self.lejos if not math.isfinite(a.radio[j])})
        if not js or not self.cortes:
            return {}
        punto = np.array([c.punto for c in self.cortes])
        normal = np.array([c.n for c in self.cortes])
        cos_max = math.cos(math.radians(CAPAS_GRADOS))
        out = {}
        for j in js:
            e, nb = a.eje[j], a.normal[j]
            ang = float(a.gira[j])                 # lo que giran sus dos caras (`aristas` guarda el ángulo entero)
            b = np.cross(e, nb)
            caras = [math.cos(ang / 2) * nb + sg * math.sin(ang / 2) * b for sg in (1.0, -1.0)]
            medio = (a.p0[j] + a.p1[j]) / 2
            dist = np.einsum("ij,ij->i", punto - medio, normal)
            tiras = []
            for i, ni in enumerate(caras):
                # en una esquina hacia dentro, cada cara se aleja de la arista hacia donde mira la otra
                d = caras[1 - i] - float(caras[1 - i] @ ni) * ni
                if float(np.linalg.norm(d)) < 1e-9:
                    continue
                d = d / np.linalg.norm(d)
                cs = normal @ d
                vale = np.abs(cs) >= cos_max
                s = dist / np.where(vale, cs, 1.0)
                cerca = np.nonzero(vale & (s > -TOCA_MM) & (s <= LEJOS_MM))[0]
                lista = []
                for q in cerca[np.argsort(s[cerca], kind="stable")]:
                    c = self.cortes[q]
                    if not a.manda(j, c.n) or c.rama.maciza.distance(Point(*c.en_plano(medio))) > TOCA_MM:
                        continue
                    lista.append((float(s[q]), int(q)))
                tiras.append((d, ni, lista))
            out[j] = tiras
        return out

    def _ancho(self, c: Corte, j: int, n) -> float:
        """Lo que mide la sección del corte c de través a una tira de la esquina j, desde su cara (normal n) hacia dentro."""
        dentro = -np.array([n @ c.e1, n @ c.e2])
        if float(np.linalg.norm(dentro)) < 1e-9:
            return math.inf
        dentro = dentro / np.linalg.norm(dentro)
        p = c.en_plano((self.a.p0[j] + self.a.p1[j]) / 2) - TOCA_MM * dentro
        m = c.rama.maciza
        x = CO._tramos(list(getattr(m, "geoms", [m])), p, p + CO.LEJOS_MM * dentro)
        return next((b - a for a, b in x if a <= 2 * TOCA_MM), math.inf)

    def mirar(self, filas: list, minimo: float) -> tuple:
        """(filas nuevas, zonas): una fila por cambio de forma que da un coeficiente menor que el de todo lo ya calculado; las
        demás no hacen falta. Zonas, [(s, motivo, cota o None)]: lo que no se puede medir o cae fuera de su fórmula. Lo que
        solo es una cota o depende de qué se trabe se mira aparte: no tapa lo que es seguro."""
        suyas: dict = {}
        for f in filas:
            suyas.setdefault(id(f["cut"]), []).append(f)
        self._suyas = suyas

        def clave(f):
            return f["upper_bound"], f["si"]
        a, candidatos = self.a, []
        sin_seccion = set(self.lejos)
        fijo: dict = {}                    # por fila, lo que no depende de la arista

        def cotas(j, c, f):
            """(la de la K, la de capa a capa): el coeficiente por debajo del que no puede quedar lo que se mire allí."""
            if id(f) not in fijo:
                g = max(float(np.linalg.norm(k[1])) for k in f["fields"])
                fijo[id(f)] = (g * math.sqrt(c.rama.maciza.area), f.get("window_mpa", 0.0),
                               max(float(np.linalg.norm(k[5])) for k in f["fields"]))
            crece, ventana_, v = fijo[id(f)]
            s = max(abs(float(k[0]) + x) for k in f["fields"] for x in (self._puntas(j, c, k[4]) @ k[1]).tolist()) + ventana_
            tope = TOPE_K * (s + crece + f["tau_mpa"])
            largo = self._largos[j]
            tope_tau = TOPE_CAPAS * (s + crece + f["tau_mpa"] + v / (largo * largo))
            return (SE.coeficiente(tope, f["tau_mpa"], f["allowable"], f["allowable_tau"]) or math.inf,
                    f["allowable_tau"] / tope_tau if tope_tau > 1e-12 else math.inf)
        for j, q in self.pares + self.lejos:
            c = self.cortes[q]
            for f in suyas.get(id(c), []):
                if f["sigma_mpa"] is None:
                    continue
                k, capas = cotas(j, c, f)
                viva = not math.isfinite(a.radio[j])
                # la de capa a capa de una esquina viva va aparte, con los cortes de sus tiras (abajo)
                candidatos.append((k if viva else min(k, capas), j, q, 0, f, None))
                if viva and not any(lista for _, _, lista in self.tiras.get(j, [])):
                    candidatos.append((capas, j, q, 3, f, SIN_TIRA))
        for j, tiras in self.tiras.items():
            for i, (d, n, lista) in enumerate(tiras):
                grupos: dict = {}
                for s, q in lista:
                    for f in suyas.get(id(self.cortes[q]), []):
                        if f["sigma_mpa"] is not None:
                            grupos.setdefault(clave(f), []).append((s, q, f))
                for g in grupos.values():
                    cota = min(cotas(j, self.cortes[q], f)[1] for _, q, f in g)
                    candidatos.append((cota, j, g[0][1], 1 + i, g[0][2], (i, g)))
        candidatos.sort(key=lambda x: x[:4])
        menor: dict = {}
        for f in filas:
            if f["factor"] is not None:
                menor[clave(f)] = min(f["factor"], menor.get(clave(f), math.inf))
        nuevas, zonas, sin_tira = [], [], set()
        for cota, j, q, cual, f, tira in candidatos:
            if cota >= max(menor.get(clave(f), math.inf), minimo):      # ni con esa K manda ni baja del mínimo
                continue
            if cual == 3:
                if cota < minimo and (j, clave(f)) not in sin_tira and self._de_placa(j):
                    sin_tira.add((j, clave(f)))
                    zonas.append((f["s_mm"], SIN_TIRA, cota))
                continue
            if cual:
                self._por_la_tira(j, tira, cota, minimo, menor, clave, nuevas, zonas)
                continue
            if (j, q) in sin_seccion and cota >= minimo:
                continue
            c = self.cortes[q]
            if len(self.sitios) >= MAX_SITIOS and (j, tuple(np.round(c.n, 3))) not in self.sitios:
                if cota < minimo:
                    zonas.append((f["s_mm"], DEMASIADOS, None))
                continue
            x = self._sitio(j, c)
            if x is None or x.tipo == "plain":
                continue
            for g in (self._fila(f, c, x, j), None if x.distancia is not None else self._entre_capas(f, c, x, j)):
                if g is None or g["factor"] is None:
                    continue
                if not x.vale and g["factor"] < minimo:
                    zonas.append((f["s_mm"], FUERA, g["factor"]))
                    break
                if (j, q) in sin_seccion:
                    if g["factor"] < minimo:
                        zonas.append((f["s_mm"], SIN_SECCION, g["factor"]))
                        break
                    continue
                if g["factor"] < menor.get(clave(f), math.inf):
                    menor[clave(f)] = g["factor"]
                    nuevas.append(_entera(g))
        return nuevas, zonas

    def _por_la_tira(self, j: int, tira: tuple, cota: float, minimo: float, menor: dict, clave, nuevas: list, zonas: list):
        """La fila de capa a capa de la esquina viva j vista desde una de sus tiras (D-292): de perfil de través a la tira y con
        los cortes de través a ella a CERCA_MM o menos que miden lo que mide la tira (uno oblicuo que pasa por lo ancho la mide
        como otra cosa); manda el peor. Con el más cercano más lejos, una zona si no llega; sin ninguno que mida la tira (en
        ningún caso de cota ni de traba), una zona sin calcular con la cota de la ley."""
        i, lista = tira
        d, n, todos = self.tiras[j][i]
        f0 = lista[0][2]
        if len(self.sitios) >= MAX_SITIOS and (j, tuple(np.round(d, 3))) not in self.sitios:
            if cota < minimo:
                zonas.append((f0["s_mm"], DEMASIADOS, None))
            return
        x = self._sitio(j, d)
        if not _de_placa(x):
            return
        # lo que mide la tira: el menor ancho de sus cortes (con la tira inclinada, de través a ella por la esquina se sale
        # por lo ancho); un corte que mide más, oblicuo, pasa por lo ancho
        if (j, i) not in self._anchos:
            self._anchos[j, i] = {q: self._ancho(self.cortes[q], j, n) for _, q in todos}
        anchos = self._anchos[j, i]
        w = min([x.fino, *anchos.values()])
        cabe = w / math.cos(math.radians(CAPAS_GRADOS)) + 2 * TOCA_MM
        pasan = [(s, q, f) for s, q, f in lista if anchos[q] <= cabe]
        if not pasan:
            if cota < minimo and _de_placa(x, zona=True) and not any(anchos[q] <= cabe for _, q in todos):
                zonas.append((f0["s_mm"], SIN_TIRA, cota))
            return
        cerca = [(s, q, f) for s, q, f in pasan if s <= CERCA_MM] or pasan[:1]
        filas = [g for g in (self._entre_capas(f, self.cortes[q], self._de_perfil(j, q, d, x, anchos[q]), j)
                             for _, q, f in cerca) if g is not None and g["factor"] is not None]
        if not filas:
            return
        g = min(filas, key=lambda g: g["factor"])
        if cerca[0][0] > CERCA_MM:
            if g["factor"] < minimo:
                zonas.append((g["s_mm"], SIN_SECCION, g["factor"]))
            return
        if g["factor"] < menor.get(clave(g), math.inf):
            menor[clave(g)] = g["factor"]
            nuevas.append(_entera(g))

    def _de_perfil(self, j: int, q: int, d: np.ndarray, x: CO.Sitio, ancho: float) -> CO.Sitio:
        """La esquina j para la fila de capa a capa con el corte q de su tira d: de perfil en el plano del corte, como hasta
        0.6.0, si va casi de través a la tira (a menos de PERFIL_GRADOS) y allí es una esquina de placa; si no, en el de la
        tira (x): de perfil en un plano a 15° lo que sigue la tira sale torcido (en 2026_69, 4 mm donde sigue 22). De fino,
        no más que lo que mide el corte (con la tira inclinada, de perfil se sale por lo ancho)."""
        c = self.cortes[q]
        xc = self._sitio(j, c) if abs(float(c.n @ d)) >= math.cos(math.radians(PERFIL_GRADOS)) else None
        xc = xc if _de_placa(xc) else x
        return dataclasses.replace(xc, fino=min(xc.fino, ancho))

    def _cuelga(self, x: CO.Sitio, eje) -> bool:
        """¿Hay una carga declarada dentro de ese agujero?"""
        for p in self.cargas:
            v = np.asarray(p, dtype=float) - x.centro
            if float(np.linalg.norm(v - float(v @ eje) * eje)) < 0.9 * x.radio:
                return True
        return False

    def _fila(self, f: dict, c: Corte, x: CO.Sitio, j: int) -> dict | None:
        a = self.a
        desde = None if not self.cabeza[j] > 0 else float(self.cabeza[j])
        if (j, id(c)) not in self._bordes:
            medio = (a.p0[j] + a.p1[j]) / 2
            # las dos puntas y, de un agujero, su eje a la altura de la arista
            sitios = [a.p0[j], a.p1[j], *([medio + float((x.centro - medio) @ x.hacia) * x.hacia] if x.tipo == "hole" else [])]
            self._bordes[j, id(c)] = (sitios, [c.en_plano(p) for p in sitios], np.array([x.hacia @ c.e1, x.hacia @ c.e2]),
                                      np.array([a.eje[j] @ c.e1, a.eje[j] @ c.e2]))
        sitios, planos, hacia, hondo2 = self._bordes[j, id(c)]
        puntas, hondo = (0, 1), self._largos[j]

        def mirar(fila):
            """(σ, K, σ de la viga, punto) de la peor punta y el peor signo del par añadido. Con el par añadido, que va entero
            hasta el final del tramo, lo que tira de un ojo no se le suma: al sostener ya está."""
            mejor = None
            sube = x.sube * (x.con_pasador if x.tipo == "hole" and not f["stall"] and self._cuelga(x, a.eje[j]) else 1.0)
            for sigma_c, g, tau_todo, tau, centro, _ in fila["fields"]:
                vigas = [sigma_c + float(g @ (p - centro)) for p in planos]
                if x.tipo == "hole":
                    s0 = vigas[2]
                    # la torsión retuerce la placa alrededor del agujero: como un cortante, menos en una placa fina
                    torsion = max(0.0, tau_todo - float(np.linalg.norm(tau)))
                    torsion *= CO.agujero_placa(2 * x.radio / hondo if hondo > 0 else 7.0, 0.0) / 3.0
                    s = CO.borde_de_agujero(s0, float(g @ hacia), float(g @ hondo2), abs(float(tau @ hacia)) + torsion,
                                            x.radio, x.ancho, hondo, desde, k=x.k, lados=x.lados, sube=sube)
                    v = max(abs(vigas[p]) for p in puntas)
                    op = [(s, s / v if v > 1e-9 else None, v, max(puntas, key=lambda p: abs(vigas[p])))]
                else:
                    gh = float(g @ hacia)
                    op = [(*CO.en_el_sitio(x, vigas[p], vigas[p] - gh * x.fino / 2, gh), abs(vigas[p]), p) for p in puntas]
                for o in op:
                    if mejor is None or o[0] > mejor[0]:
                        mejor = o
            extra, por = fila.get("window_mpa", 0.0), mejor[1] or 1.0
            if x.tipo == "hole":
                extra = de_la_ventana(extra, c.rama.ventana, x.radio, x.redondo)
                por = por_la_esquina(x, c.rama.ventana)
            return mejor[0] + por * extra, mejor[1], mejor[2] + extra, mejor[3]
        s, k, viga_, p = mirar(f)
        if s <= 1e-9:
            return None
        tau = 0.0 if x.tipo == "hole" else f["tau_mpa"]
        viva = x.distancia is not None
        return {**f, "point_mm": sitios[p], "sigma_mpa": s, "tau_mpa": tau, "sigma_eq_mpa": math.sqrt(s * s + 3 * tau * tau),
                "solid_sigma": lambda: mirar(f["solid"])[0], "solid_tau": 0.0 if x.tipo == "hole" else f["solid_tau"],
                "factor": SE.coeficiente(s, tau, f["allowable"], f["allowable_tau"]), "torsion_branches_mpa": 0.0,
                "stress_concentration": {"type": ("sharp_corner" if viva else x.tipo),
                                  "k": _r(k) if s <= TOPE_K * viga_ else None, "sigma_beam_mpa": _r(viga_),
                                  "radius_mm": None if viva else _r(x.radio), "height_mm": _r(x.alto),
                                  "thin_mm": _r(x.fino), "width_mm": _r(x.ancho) if x.tipo == "hole" else None,
                                  "a_mm": _r(x.distancia) if viva else _r(desde - x.radio) if desde else 0.0,
                                  "round": x.redondo if x.tipo == "hole" else None, "screw": desde is not None}}

    def _entre_capas(self, f: dict, c: Corte, x: CO.Sitio, j: int) -> dict | None:
        """Lo que va de capa a capa junto a esa esquina (D-202): una fila aparte, solo con τ. En el canto de la placa, a media
        hondura, la flexión a lo fino no tiene tensión: no se suma a la σ de `_fila`, que es la de las caras."""
        if not _de_placa(x):
            return None
        a = self.a
        e2 = np.array([a.eje[j] @ c.e1, a.eje[j] @ c.e2])
        viva = x.distancia is not None
        gira = self._gira(f, c, x, j, e2)

        def mirar(fila):
            """(τ, la de la viga) con el peor signo del par añadido."""
            return max((CO.entre_capas(x.fino, x.alto_lado, x.fondo, x.hondo, float(g @ e2) * x.hondo / 2, float(v @ e2),
                                       max(0.0, tau_todo - float(np.linalg.norm(tau))), None if viva else x.radio,
                                       ranura=x.ranura, acaba=gira[min(i, len(gira) - 1)]), tau_todo)
                       for i, (_, g, tau_todo, tau, _, v) in enumerate(fila["fields"]))
        tau, viga = mirar(f)
        if tau <= viga:
            return None
        return {**f, "point_mm": (a.p0[j] + a.p1[j]) / 2, "sigma_mpa": 0.0, "tau_mpa": tau, "sigma_eq_mpa": math.sqrt(3) * tau,
                "solid_sigma": 0.0, "solid_tau": lambda: mirar(f["solid"])[0], "factor": SE.coeficiente(0.0, tau, f["allowable"], f["allowable_tau"]),
                "torsion_branches_mpa": 0.0,
                "stress_concentration": {"type": "sharp_corner" if viva else x.tipo, "between_layers": True,
                                  "k": _r(tau / viga) if tau <= TOPE_K * viga else None, "sigma_beam_mpa": _r(viga),
                                  "radius_mm": None if viva else _r(x.radio), "height_mm": _r(x.alto_lado), "thin_mm": _r(x.fino),
                                  "width_mm": None, "a_mm": _r(x.distancia) if viva else 0.0, "round": None,
                                  "screw": False}}

    def _de_placa(self, j: int) -> bool:
        """¿La esquina viva j, de perfil de través a alguna de sus dos tiras, es una esquina de placa (lleva fila de capa a
        capa)? Si no tiene ningún corte de través a sus tiras, lo que diga esto decide si es una zona sin calcular."""
        if len(self.sitios) >= MAX_SITIOS:
            return True
        if j not in self._placas:
            self._placas[j] = any(_de_placa(self._sitio(j, d), zona=True) for d, _, _ in self.tiras.get(j, []))
        return self._placas[j]

    def _gira(self, f: dict, c: Corte, x: CO.Sitio, j: int, e2) -> list:
        """Por campo de f, la parte del momento a lo fino de la tira que lleva lo ancho retorciéndose (D-294): 1 si la tira
        acaba en él (una L). Si sale por el otro lado, lo que lleva de verdad: la torsión de lo ancho (la otra tira de la
        esquina, en su sección de través más cercana) frente al momento de la tira; sin ella, lo que falta para el equilibrio
        entre la tira y lo que sigue, cada uno llevado con su cortante hasta la mitad de lo ancho. Lo que sigue recto (una T
        cargada igual a los dos lados, o la tira que pasa junto a un brazo) no retuerce nada; un trozo que sigue sin carga,
        todo (un saliente de 0,6 a 16 mm en una L: elementos finitos de 0,81 a 0,83, como sin él). Sin nada de eso, 1."""
        uno = [1.0] * len(f["solid"]["fields"])
        if x.al_ancho is None or x.sigue <= x.fondo + ACABA_MM:
            return uno
        t = np.asarray(x.al_ancho, dtype=float)
        momento = [abs(float((self._j(c) @ g) @ e2)) for _, g, *_ in f["solid"]["fields"]]     # N·mm
        lado = self._torsion_de_lo_ancho(f, j, t)
        if lado is not None:
            return [1.0 if m < 1e-9 else min(1.0, lado / m) for m in momento]
        return self._equilibrio(f, c, x, j, e2, t) or uno

    def _j(self, c: Corte) -> np.ndarray:
        """[[∫x², ∫xy], [∫xy, ∫y²]] de la sección maciza del corte (mm⁴, base del plano): M (N·mm) = (J·g)·ê."""
        if id(c) not in self._jotas:
            self._jotas[id(c)] = SE.propiedades(c.rama.maciza).j
        return self._jotas[id(c)]

    def _torsion_de_lo_ancho(self, f: dict, j: int, t: np.ndarray) -> float | None:
        """La mayor torsión (N·mm) de lo ancho en el caso de f: la de la otra tira de la esquina j (la que no va a lo largo
        de t), en su sección de través más cercana a la esquina; None si no tiene ninguna a CERCA_MM."""
        for d, _, lista in self.tiras.get(j, []):
            if abs(float(d @ t)) >= math.cos(math.radians(CAPAS_GRADOS)):
                continue
            for s, q in lista:
                if s > CERCA_MM:
                    break
                o = self.cortes[q]
                otra = next((g for g in self._suyas.get(id(o), []) if g["sigma_mpa"] is not None and
                             (g["upper_bound"], g["si"]) == (f["upper_bound"], f["si"])), None)
                if otra is None:
                    continue
                k_t = o.rama.k_torsion_maciza or SE.k_torsion_maciza(o.rama.maciza)
                return max(max(0.0, tau_todo - float(np.linalg.norm(tau))) * k_t
                           for _, _, tau_todo, tau, _, _ in otra["solid"]["fields"])
        return None

    def _equilibrio(self, f: dict, c: Corte, x: CO.Sitio, j: int, e2, t: np.ndarray) -> list | None:
        """Sin la torsión de lo ancho: lo que falta para el equilibrio entre el momento de la tira y el de la sección de
        través de lo que sigue más cercana al otro lado de lo ancho, cada uno llevado con su cortante (dM/ds = V·ê, s a lo
        largo de la normal del corte) hasta la mitad de lo ancho, por donde entra lo que cuelga de él. Con su signo: la
        flexión que sigue recta tracciona la misma cara. None si no hay sección allí."""
        from shapely.geometry import Point
        a = self.a
        mitad = self._punto(j) - x.hacia * x.fino / 2
        cos_max = math.cos(math.radians(CAPAS_GRADOS))

        def donde(o):
            """(s a lo largo de t desde la esquina, signo de su normal frente a t)."""
            cs = float(o.n @ t)
            return float((o.punto - mitad) @ o.n) / cs, 1.0 if cs > 0 else -1.0
        mejor = None
        for o in self.cortes:
            if abs(float(o.n @ t)) < cos_max:
                continue
            s, _ = donde(o)
            if not x.desde_ancho + x.fondo + TOCA_MM < s <= x.desde_ancho + x.sigue or (mejor is not None and s >= mejor[0]):
                continue
            if o.rama.maciza.distance(Point(*o.en_plano(mitad + s * t))) > TOCA_MM:
                continue
            otra = next((g for g in self._suyas.get(id(o), []) if g["sigma_mpa"] is not None and
                         (g["upper_bound"], g["si"]) == (f["upper_bound"], f["si"])), None)
            if otra is not None:
                mejor = (s, o, otra)
        if mejor is None:
            return None
        _, o, otra = mejor
        e2o = np.array([a.eje[j] @ o.e1, a.eje[j] @ o.e2])
        medio = x.desde_ancho + x.fondo / 2

        def en_medio(fila, corte, e):
            """(el momento a lo fino, N·mm, llevado hasta la mitad de lo ancho; el de la sección)."""
            s, signo = donde(corte)
            jc = self._j(corte)
            return [(float((jc @ g) @ e) + signo * float(v @ e) * (medio - s), float((jc @ g) @ e))
                    for _, g, _, _, _, v in fila["solid"]["fields"]]
        sigue = en_medio(otra, o, e2o)
        return [1.0 if abs(m) < 1e-9 else min(1.0, max(abs(mm - n) for n, _ in sigue) / abs(m))
                for mm, m in en_medio(f, c, e2)]


def _de_placa(x: CO.Sitio | None, zona: bool = False) -> bool:
    """¿Lleva fila de capa a capa (D-202)? Un escalón o una entalla medidos, y no un resalte en el grueso: la arista va a lo
    largo de lo grueso (un cubo, un saliente). `zona`: para dar la esquina por sin calcular, además lo que sube lo ancho no
    es menos que lo grueso (el borde de un cubo, de perfil subiendo por él, no es una esquina de placa)."""
    return x is not None and x.tipo in ("step_change", "notch") and min(x.hondo, x.fondo, x.fino, x.alto_lado) > 0 and \
        x.hondo <= x.fino and (not zona or x.hondo <= x.alto_lado)


def _entera(f: dict) -> dict:
    """La fila con lo que daría maciza: solo se calcula en las que se quedan."""
    return {**f, **{k: f[k]() for k in ("solid_sigma", "solid_tau") if callable(f[k])}}


def _r(x):
    return None if x is None else round(float(x), 6) + 0.0
