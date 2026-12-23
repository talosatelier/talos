"""La peor postura de cada junta: el ángulo de todas las juntas que influyen en ella con el que su actuador tiene que
hacer más par para sostener el conjunto quieto, y una cota segura de ese par.

En estática, el par τ_J que pide la junta J depende de su ángulo, de las juntas aguas arriba (entre la base y J: giran
lo que cuelga de J y su eje respecto a la gravedad) y de las de aguas abajo (las de lo que cuelga de J: cambian dónde
quedan las masas); las de otras ramas no influyen. Como función del ángulo θ de UNA de ellas, con las demás quietas,
τ_J es exactamente a·cos θ + b·sen θ + c (el giro de un sólido es lineal en cos θ y sen θ y el par es lineal en las
posiciones de las masas y en la dirección de la gravedad vista desde el cuerpo). De ahí:

- máximo cerrado por coordenada: tres evaluaciones de `mj_inverse` (θ, θ+120°, θ+240°) dan a, b y c; el mayor |τ| en
  [lim0, lim1] está en un límite o en un ángulo estacionario (atan2(b, a) y su opuesto) que caiga dentro.
- con J sola (no influye ninguna otra) ese máximo es exacto: `metodo` = «cerrado».
- con varias, rejilla sobre las que influyen (los ángulos de `modelo.angulos`: límites, cero y el paso; si el producto
  pasa de POSTURAS_MAX se dobla el paso de todas) y, desde las MEJORES posturas de la rejilla, ascenso por coordenadas
  con el máximo cerrado: `metodo` = «rejilla_y_ascenso». Es una búsqueda: lo encontrado es una postura que existe (su
  par es seguro), pero puede haber otra peor.
- cota segura: g·Σ mᵢ·Lᵢ sobre las masas que cuelgan de J, con Lᵢ la distancia más larga a la que puede quedar la masa
  de la recta del eje de J en cualquier postura (cadena de distancias entre los puntos de los ejes, que no cambian con
  la postura). Vale para cualquier sentido de la gravedad."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import modelo as MO

POSTURAS_MAX = 20000               # posturas de la rejilla de una junta, como mucho
MEJORES = 8                        # posturas de la rejilla desde las que se asciende
CICLOS = 50                        # ciclos de ascenso por coordenadas, como mucho
MEJORA_MIN = 1e-12                 # N·m: un ciclo que mejora menos que esto acaba el ascenso
DOS_PI_TERCIOS = 2 * math.pi / 3


def trig(f) -> tuple:
    """(a, b, c) de f(θ) = a·cos θ + b·sen θ + c a partir de f en θ₀, θ₀+120° y θ₀+240°: `f` = [(θ, valor)] × 3."""
    c = sum(v for _, v in f) / 3
    a = 2 / 3 * sum(v * math.cos(t) for t, v in f)
    b = 2 / 3 * sum(v * math.sin(t) for t, v in f)
    return a, b, c


def maximo_cerrado(a: float, b: float, c: float, lo: float, hi: float) -> tuple:
    """(θ, valor) con el mayor |a·cos θ + b·sen θ + c| para θ en [lo, hi] (radianes): un límite o un ángulo
    estacionario dentro."""
    candidatos = [lo, hi]
    if a != 0 or b != 0:
        fi = math.atan2(b, a)
        k = math.ceil((lo - fi) / math.pi)
        while fi + k * math.pi <= hi:
            candidatos.append(fi + k * math.pi)
            k += 1
    mejor = None
    for t in candidatos:
        v = a * math.cos(t) + b * math.sin(t) + c
        if mejor is None or abs(v) > abs(mejor[1]):
            mejor = (t, v)
    return mejor


def _cuales(largos: list, n: int) -> list:
    """Las posturas de la rejilla que se miran, sin hacer la lista de las `n` = Π largos: por cada junta, qué ángulo de su
    lista lleva cada postura. Si caben, todas, en el orden de `itertools.product` (la última junta, la que más cambia); si
    no, POSTURAS_MAX con semilla fija: por su número en ese orden, que da el ángulo de cada junta (sus cifras, con cada
    junta en su base). Con más de las que cuenta un entero de 64 bits (3⁴⁰), el ángulo de cada junta al azar."""
    if n > np.iinfo(np.int64).max:
        return list(np.random.default_rng(0).integers(0, largos, (POSTURAS_MAX, len(largos))).T)
    resto = np.arange(n) if n <= POSTURAS_MAX else np.sort(
        np.random.default_rng(0).choice(n, POSTURAS_MAX, replace=False))
    cuales = []
    for largo in reversed(largos):
        resto, cual = np.divmod(resto, largo)
        cuales.append(cual)
    return cuales[::-1]


@dataclass
class Resultado:
    junta: str
    postura: dict                  # junta → grados (todas las del conjunto)
    par: float                     # N·m, con su signo, en esa postura (mj_inverse)
    cota: float                    # N·m, cota segura de |par| en cualquier postura
    metodo: str                    # cerrado | rejilla_y_ascenso
    juntas: list                   # las que influyen (en el orden del conjunto)
    posturas: int                  # evaluaciones de mj_inverse
    pasos: dict                    # junta → paso de la rejilla (grados); vacío con «cerrado»
    muestreo: bool = False         # la rejilla mínima (límites y cero) no cabía y se tomó una muestra fija


class Buscador:
    def __init__(self, sim: MO.Simulador, cuerpos: dict, juntas: list, masas: list, paso: float):
        """`cuerpos`: {nombre: modelo.Cuerpo} (el árbol de modelo.arbol); `juntas`: las del conjunto, en su orden."""
        self.sim, self.cuerpos, self.paso = sim, cuerpos, paso
        self.juntas = list(juntas)
        self.ids = [j["id"] for j in self.juntas]
        self.pos = {j: i for i, j in enumerate(self.ids)}
        m = sim.model
        self.qadr = np.array([m.joint(j).qposadr[0] for j in self.ids])
        self.dadr = np.array([m.joint(j).dofadr[0] for j in self.ids])
        self.lim = [tuple(math.radians(x) for x in j["limites_grados"]) for j in self.juntas]
        self.cuerpo_de = {cu.junta["id"]: cu.nombre for cu in cuerpos.values() if cu.junta is not None}
        self.masas = masas
        self._rejillas: dict = {}
        self.evaluaciones = 0          # mj_inverse de todas las búsquedas (la rejilla compartida, una vez)

    # --- el árbol de juntas ---
    def ascendientes(self, junta: str) -> list:
        out, cu = [], self.cuerpos[self.cuerpo_de[junta]]
        while cu.padre is not None:
            cu = self.cuerpos[cu.padre]
            if cu.junta is not None:
                out.append(cu.junta["id"])
        return out

    def subarbol(self, junta: str) -> list:
        """Los cuerpos que cuelgan de la junta (el suyo y los de debajo)."""
        out, pila = [], [self.cuerpo_de[junta]]
        while pila:
            n = pila.pop()
            out.append(n)
            pila.extend(self.cuerpos[n].hijos)
        return out

    def influyen(self, junta: str) -> list:
        abajo = {self.cuerpos[n].junta["id"] for n in self.subarbol(junta)}
        todas = abajo | set(self.ascendientes(junta))
        return [j for j in self.ids if j in todas]

    # --- MuJoCo ---
    def tau(self, q: np.ndarray) -> np.ndarray:
        """Par de cada junta (en el orden del conjunto) para sostener quieta la postura q (radianes)."""
        self.evaluaciones += 1
        d = self.sim.data
        d.qpos[:] = 0
        d.qvel[:] = 0
        d.qacc[:] = 0
        d.qpos[self.qadr] = q
        self.sim.mj.mj_inverse(self.sim.model, d)
        return d.qfrc_inverse[self.dadr].copy()

    def _coordenada(self, q: np.ndarray, i: int, k: int) -> tuple:
        """(θ, valor) del mayor |τ_k| moviendo solo la junta i desde la postura q; 3 evaluaciones."""
        f = []
        for n in range(3):
            qq = q.copy()
            qq[i] = q[i] + n * DOS_PI_TERCIOS
            f.append((qq[i], self.tau(qq)[k]))
        return maximo_cerrado(*trig(f), *self.lim[i])

    # --- la rejilla de un juego de juntas (la comparten las juntas con el mismo juego) ---
    def _rejilla(self, juego: tuple) -> dict:
        if juego in self._rejillas:
            return self._rejillas[juego]
        paso = self.paso
        while True:
            listas = [MO.angulos(self.juntas[self.pos[j]]["limites_grados"], paso) for j in juego]
            n = math.prod(len(x) for x in listas)
            minimo = all(len(x) <= 3 for x in listas)
            if n <= POSTURAS_MAX or minimo:
                break
            paso *= 2
        muestreo = n > POSTURAS_MAX
        Q = np.zeros((min(n, POSTURAS_MAX), len(self.ids)))
        for j, lista, cual in zip(juego, listas, _cuales([len(x) for x in listas], n)):
            Q[:, self.pos[j]] = np.radians(np.asarray(lista, dtype=float))[cual]
        T = np.array([self.tau(q) for q in Q])
        r = {"Q": Q, "T": T, "paso": paso, "muestreo": muestreo}
        self._rejillas[juego] = r
        return r

    def buscar(self, junta: str) -> Resultado:
        k = self.pos[junta]
        influyen = self.influyen(junta)
        cota = self.cota(junta)
        if influyen == [junta]:
            q = np.zeros(len(self.ids))
            q[k], _ = self._coordenada(q, k, k)
            return self._resultado(junta, q, cota, "cerrado", influyen, 3, {}, False)
        juego = tuple(influyen)
        r = self._rejilla(juego)
        Q, T = r["Q"], r["T"]
        evaluaciones = len(Q)
        orden = np.argsort(-np.abs(T[:, k]), kind="stable")[:MEJORES]
        idx = [self.pos[j] for j in influyen]
        mejor = None
        for s in orden:
            q = Q[s].copy()
            valor = abs(T[s, k])
            for _ in range(CICLOS):
                antes = valor
                for i in idx:
                    t, v = self._coordenada(q, i, k)
                    evaluaciones += 3
                    if abs(v) >= valor:
                        q[i], valor = t, abs(v)
                if valor - antes < MEJORA_MIN:
                    break
            if mejor is None or valor > mejor[1]:
                mejor = (q, valor)
        pasos = {j: r["paso"] for j in influyen}
        return self._resultado(junta, mejor[0], cota, "rejilla_y_ascenso", influyen, evaluaciones, pasos, r["muestreo"])

    def _resultado(self, junta, q, cota, metodo, influyen, evaluaciones, pasos, muestreo) -> Resultado:
        postura = {j: round(math.degrees(float(x)), 6) + 0.0 for j, x in zip(self.ids, q)}
        par = self.sim.par(postura)[junta]
        self.evaluaciones += 1
        return Resultado(junta, postura, par, cota, metodo, influyen, evaluaciones + 1, pasos, muestreo)

    # --- la cota segura ---
    def cota(self, junta: str) -> float:
        """g·Σ m·L (N·m) sobre las masas que cuelgan de la junta, con las juntas a cero (longitudes que no cambian con
        la postura): L = distancia del punto del eje de la junta siguiente a la recta del eje de `junta` + distancias
        entre los puntos de los ejes de la cadena hasta el cuerpo de la masa + distancia del centro de la masa al punto
        de su última junta; en el propio cuerpo de `junta`, la distancia de su centro a la recta."""
        j = self.juntas[self.pos[junta]]
        p0 = np.asarray(j["eje"]["punto_mm"], dtype=float)
        e0 = np.asarray(j["eje"]["direccion"], dtype=float)
        e0 = e0 / np.linalg.norm(e0)

        def a_recta(x):
            v = np.asarray(x, dtype=float) - p0
            return float(np.linalg.norm(v - (v @ e0) * e0))

        largo: dict = {}                 # cuerpo → (L hasta el punto de su junta, punto) ; el de J: None
        raiz = self.cuerpo_de[junta]
        pila = [(raiz, None)]
        while pila:
            n, acum = pila.pop()
            largo[n] = acum
            for h in self.cuerpos[n].hijos:
                ph = np.asarray(self.cuerpos[h].junta["eje"]["punto_mm"], dtype=float)
                if acum is None:
                    nuevo = (a_recta(ph), ph)
                else:
                    nuevo = (acum[0] + float(np.linalg.norm(ph - acum[1])), ph)
                pila.append((h, nuevo))
        total = 0.0
        for m in self.masas:
            if m.cuerpo not in largo:
                continue
            acum = largo[m.cuerpo]
            L = a_recta(m.centro_mm) if acum is None else acum[0] + float(np.linalg.norm(m.centro_mm - acum[1]))
            total += m.masa_g / 1000 * MO.G0 * L / 1000
        return total
