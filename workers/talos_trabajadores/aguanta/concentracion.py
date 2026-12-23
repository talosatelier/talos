"""Lo que sube la tensión junto a un agujero, un escalón, una entalla o una esquina viva (encargo C12, D-170 y D-171).

La sección como viga da una tensión que cambia en línea recta de un borde a otro. Junto a un cambio de forma la de verdad
es mayor: K veces. K sale de fórmulas publicadas, cada una con su intervalo de validez, y de medir el cambio de forma en
la malla de la pieza. Sin red de elementos finitos y sin nada de fuera.

Fuentes (copiadas y contrastadas con un cálculo plano propio, ver D-170):
- Agujero y escalón con radio: W. D. Pilkey, «Formulas for Stress, Strain, and Structural Matrices», 2.ª ed., 2005,
  por amesweb.info. En su página, el C4 a flexión de h/r ≤ 2 lleva el último signo cambiado: aquí va el que casa con el
  otro tramo en h/r = 2 y con el cálculo plano.
- Campo alrededor de un agujero en una placa ancha: Kirsch (1898): junto al borde, σ·(1 + 2·√(1 + 4·(τ/σ)²)) y, a una
  distancia r del centro, σ·(1 + (a/r)²/2 + 3·(a/r)⁴/2).
- Entalla: N.-A. Noda, Y. Takase y K. Monda, «Formula of stress concentration factors for round and flat bars with
  notches», WIT 1996 (la de Neuber con exponente 2,8; error de 7 % como mucho en barra plana a tracción y flexión).
- Esquina viva: en elasticidad su tensión no tiene límite. Se da la que hay a `distancia_viva` de ella, que es la de
  una entalla de radio 8 veces esa distancia (campo de Creager y Paris, 1967): la misma distancia que usa el cálculo por
  elementos finitos de TALOS. En PLA impreso la rotura la decide la tensión a 2,3 mm de la entalla (Ahmed y Susmel 2018).

Unidades: mm y MPa."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import hueco as HU
from . import secciones as SE

VIVA_RAD = math.radians(20)        # dos caras que giran más de esto en una arista: esquina viva; menos, una curva
LLANA_RAD = 0.01                   # menos que esto no es un giro
VIVA_MIN_MM = 1.0                  # la tensión junto a una esquina viva se mira como poco a esta distancia
PENDIENTE_MIN = math.tan(math.radians(20))     # lo que sube el borde para contar como escalón
PELO_MM = 0.02                     # lo que se mete un punto en el material para saber qué hay
H_R_MIN, H_R_MAX = 0.1, 20.0       # validez de la fórmula del escalón (Pilkey)
LADOS_IGUALES = 0.10               # dos escalones enfrentados con menos de esto de diferencia: simétrico
SENO_MAX = 0.985                   # una arista que mira a menos de 10° de lo largo del material no estrecha nada
DESCENTRADO_MAX = 0.98             # un agujero más pegado al borde que esto se toma por a esto
ALCANCE_MM = 60.0                  # hasta dónde se mira, a lo largo del tramo, cuánto sube un escalón


# ------------------------------------------------------------------------------------------------------------------
# Fórmulas
# ------------------------------------------------------------------------------------------------------------------
def agujero_traccion(x: float) -> float:
    """K de un agujero de d en una placa de ancho W = d/x a tracción, sobre la sección neta (Pilkey, 0 ≤ x ≤ 1)."""
    x = min(max(x, 0.0), 1.0)
    return 3.0 - 3.140 * x + 3.667 * x * x - 1.527 * x ** 3


def agujero_placa(d_t: float, x: float) -> float:
    """K en el borde de un agujero de d en una placa de grueso t flexada a lo fino, sobre la sección neta (Pilkey,
    1 ≤ d/t ≤ 7 y x = d/W ≤ 0,3). Por debajo de 1, el límite de placa gruesa (3); por encima de 7 y de 0,3, el valor del
    extremo, que es mayor."""
    a = 3.0 if d_t < 1 else (lambda q: 1.793 + 0.131 / q + 2.052 / q ** 2 - 1.019 / q ** 3)(min(d_t, 7.0))
    x = min(max(x, 0.0), 0.3)
    return a * (1 - 1.04 * x + 1.22 * x * x)


def alargado_traccion(k: float, x: float) -> float:
    """K de un hueco elíptico centrado, de semiejes a (a lo ancho) y b = a/k, en una tira de ancho W = 2a/x a tracción,
    sobre la sección neta (Pilkey, 0,5 ≤ k ≤ 10). Un hueco de otra forma con la misma a y el mismo radio r en la punta
    lleva la de su elipse equivalente, k = √(a/r) (contrastado en ranuras: de −3 a +6 %)."""
    q, x = math.sqrt(k), min(max(x, 0.0), 1.0)
    return (1 + 2 * k) + (-0.351 - 0.021 * q - 2.483 * k) * x + (3.621 - 5.183 * q + 4.494 * k) * x * x + \
        (-2.270 + 5.204 * q - 4.011 * k) * x ** 3


def _junto_a_un_borde(x: float) -> float:
    """σ/σ lejos en el lado de un agujero de radio r a c = r/x del borde de una placa sin otro borde (Pilkey)."""
    x = min(max(x, 0.0), DESCENTRADO_MAX)
    return (3.0 - 3.140 * x + 3.667 * x * x - 1.527 * x ** 3) * math.sqrt(1 - x * x) / (1 - x)


def descentrado(a: float, c: float, ancho: float) -> float:
    """Cuánto más que en uno centrado sube la tensión en el lado cercano al borde de un hueco de semiancho a con el centro a
    c de ese borde, en una tira: la fórmula del agujero descentrado (Pilkey; Roark) entre la del centrado sobre la
    tensión de la sección neta, que ya se tuerce hacia ese lado. Pilkey queda hasta un 13 % corto cuando el borde está
    cerca y la tira es estrecha; lleva esa corrección (contrastado: de 0 a +19 % redondo, hasta +35 % alargado)."""
    c = min(c, ancho / 2)
    centrado = _del_lado(a, ancho / 2, ancho) - 1                  # lo que no casan las dos fórmulas cuando está centrado
    return max(1.0, _del_lado(a, c, ancho) - centrado * (2 * c / ancho) ** 4)


def _del_lado(a: float, c: float, ancho: float) -> float:
    x = min(a / c, DESCENTRADO_MAX)
    cd = c / ancho
    corto = 1 + 3 * x * x * cd * (1 - 2 * cd)
    bruta = _junto_a_un_borde(x) * (1 - cd) / (1 - cd * (2 - math.sqrt(1 - x * x))) * corto
    neta = ancho - 2 * a
    hueco = ancho / 2 - c
    centro = -2 * a * hueco / neta
    inercia = ancho ** 3 / 12 + ancho * centro ** 2 - ((2 * a) ** 3 / 12 + 2 * a * (hueco - centro) ** 2)
    en_el_hueco = ancho / neta - ancho * centro * (hueco - centro) / inercia
    return bruta / (agujero_traccion(2 * a / ancho) * en_el_hueco)


def ojo(x: float, queda: float) -> float:
    """Cuánto más que en un agujero sin carga sube la tensión en uno del que tira un pasador, sobre la sección neta (Pilkey,
    ojo con pasador, 0,15 ≤ x = d/W ≤ 0,75; por debajo manda lo que aprieta el pasador, que no depende de W). `queda`: el
    material que hay detrás del agujero entre el que hay a cada lado; con menos que a los lados, sube más (ajustado con un
    cálculo plano: de −4 a +50 %)."""
    y = min(max(x, 0.15), 0.75)
    k = (12.882 - 52.714 * y + 89.762 * y * y - 51.667 * y ** 3) * max(1.0, 0.15 / max(x, 1e-3))
    return max(1.0, k / agujero_traccion(x) * max(1.0, 1.3 * max(queda, 0.05) ** -0.35))


def con_vecino(a: float, separa: float, de_lado: float = 1.0) -> float:
    """Cuánto sube la tensión de un hueco de semiancho a por otro que tiene a `separa` mm: como un borde libre a esa
    distancia, y hasta un 10 % más; menos si está en diagonal (`de_lado`, el seno² de su ángulo con la carga), y nada en fila
    con ella: se tapan (contrastado con parejas de agujeros a 30°, 45°, 60° y 90°: de −1 a +28 %)."""
    x = a / (a + max(separa, 0.0))
    return 1 + max(0.0, _junto_a_un_borde(x) / 3.0 * (1 + 0.1 * min(1.0, x / 0.4)) - 1) * min(1.0, 1.45 * de_lado)


CASI_REDONDO = 0.5                 # un hueco de k y lados a menos de esto de 1 tiene algo de redondo
_A = np.linspace(0.0, 2 * np.pi, 121)
_COS, _SEN, _SEN3 = 1 - 2 * np.cos(2 * _A), np.sin(2 * _A), (np.sin(_A) - np.sin(3 * _A)) / 2


def borde_de_agujero(sigma: float, g_ancho: float, g_hondo: float, tau: float, r: float, ancho: float, hondo: float,
                     desde: float | None = None, *, k: float = 1.0, lados: float = 1.0, sube: float = 1.0) -> float:
    """La mayor tensión en el borde de un agujero que cruza la sección. De la viga, sobre la sección neta: `sigma` en
    el eje del agujero, a media hondura; `g_ancho` (MPa/mm) lo que cambia a lo ancho; `g_hondo`, a lo largo de su eje;
    `tau`, el cortante a lo ancho. `r`: medio ancho del hueco; `ancho`: entre los bordes libres a los dos lados; `hondo`: lo
    que mide el agujero en la pieza. Con `desde` (la cabeza del tornillo que lo ocupa), a esa distancia del centro y no en
    el borde. Si no es redondo: `k`, el de su elipse equivalente, y `lados`, lo largo entre lo ancho. `sube`, por un
    borde o un vecino cerca."""
    x = min(2 * r / ancho, 1.0) if ancho > 0 else 1.0
    redondo = k == 1.0 and lados == 1.0
    kw = agujero_traccion(x) / 3.0 if redondo else alargado_traccion(k, x) / (1 + 2 * k)
    s = abs(sigma)
    q = 1.0 if desde is None or desde <= r else r / desde
    s *= kw
    ancho_ = abs(g_ancho) * (r / q) * (1 + q ** 4) * (1 + k) / 2
    placa = 1 + (max(agujero_placa(2 * r / hondo if hondo > 0 else 7.0, x), 1.0) - 1) * max(k, 1.0)
    hondo_ = abs(g_hondo) * hondo / 2 * (1 + (placa - 1) * (q * q + 3 * q ** 4) / 4)
    if tau < 1e-12 or q < 1:
        recta = s * (1 + 0.5 * q * q + 1.5 * q ** 4) if redondo else s * (1 + 2 * k)
        return sube * (recta + hondo_) + ancho_
    # con σ sola, (1 + 2k)·σ; con τ sola, la de una elipse a cortante: (2 + a/b + b/a)·τ, que no baja con el ancho
    # (contrastado con τ = 1,5·V/A y 0,18 ≤ d/W ≤ 0,73: de +4 a +19 %)
    recta = s + 2 * k * math.sqrt(s * s + ((2 + lados + 1 / lados) / (2 * k) * tau) ** 2)
    suma = sube * (recta + hondo_) + ancho_
    raro = (max(k, 1 / k, lados, 1 / lados) - 1) / CASI_REDONDO
    if raro >= 1:
        return suma
    # en uno redondo (o casi) se sabe dónde da cada una: Kirsch, vuelta al borde
    vuelta = sube * (s * _COS + 4 * tau * _SEN + hondo_) + ancho_ * _SEN3
    return (1 - raro) * float(np.abs(vuelta).max()) + raro * suma


def escalon(h_r: float, x: float, modo: str) -> float:
    """K de una barra plana con un escalón de alto h y radio r a cada lado, sobre la tensión en la parte fina (Pilkey,
    0,1 ≤ h/r ≤ 20; x = 2h/D). `modo`: «traccion» o «flexion». Con h/r < 0,1, el de 0,1 (mayor)."""
    h = max(h_r, H_R_MIN)
    q = math.sqrt(h)
    if modo == "traccion":
        c = ((1.006 + 1.008 * q - 0.044 * h, -0.115 - 0.584 * q + 0.315 * h, 0.245 - 1.006 * q - 0.257 * h,
              -0.135 + 0.582 * q - 0.017 * h) if h <= 2 else
             (1.020 + 1.009 * q - 0.048 * h, -0.065 - 0.165 * q - 0.007 * h, -3.459 + 1.266 * q - 0.016 * h,
              3.505 - 2.109 * q + 0.069 * h))
    else:
        c = ((1.006 + 0.967 * q + 0.013 * h, -0.270 - 2.372 * q + 0.708 * h, 0.662 + 1.157 * q - 0.908 * h,
              -0.405 + 0.249 * q + 0.200 * h) if h <= 2 else
             (1.058 + 1.002 * q - 0.038 * h, -3.652 + 1.639 * q - 0.436 * h, 6.170 - 5.687 * q + 1.175 * h,
              -2.558 + 3.046 * q - 0.701 * h))
    x = min(max(x, 0.0), 1.0)
    return max(1.0, c[0] + c[1] * x + c[2] * x * x + c[3] * x ** 3)


def entalla(h: float, r: float, a: float) -> float:
    """K de una entalla de fondo h y radio r que deja media sección a, a tracción, sobre la sección neta (Noda 1996:
    cualquier fondo). A flexión es menor."""
    xi = math.sqrt(h / r)
    if xi < 1e-9:
        return 1.0
    recta = 1 + 2 * xi
    if xi < 1:
        ks = (1.000 - 0.120 * xi + 0.2683 * xi ** 2 - 0.1273 * xi ** 3) * recta
    else:
        n = 1 / xi
        ks = ((1.035 + 0.0261 * n - 0.1451 * n ** 2 + 0.0842 * n ** 3)
              * (1.121 - 0.2846 * n + 0.3397 * n ** 2 - 0.1544 * n ** 3) * recta)
    q = max(a / r, 1e-6)
    w = math.sqrt(q)
    kd = 2 * (q + 1) * w / ((q + 1) * math.atan(w) + w)
    s, d = max(ks - 1, 1e-9), max(kd - 1, 1e-9)
    return 1 + s * d / (s ** 2.8 + d ** 2.8) ** (1 / 2.8)


# Lo que va de capa a capa junto a una esquina. Con t el largo de la arista (lo grueso de la placa), contrastado con 93 casos
# de un cálculo propio por elementos finitos 3D: placas en L, hombros de uno y dos lados y ranuras (encargo C14, D-202)
REPISA = 0.196                     # τ/σ = REPISA·(w·h/t²)^(1/4), con w el ancho de la parte fina y h lo que sube la esquina
REPISA_ALTO = 4.0                  # de h no cuenta más que 4·w
REPISA_BAJO = 1.5                  # un escalón de menos de 1,5·t, con √(h/(1,5·t))
REPISA_V = 1.7, 2.8                # τ = REPISA_V·mín(1, h/w)^0,7·V/t², de una tira que sigue recta a una que gira (una L)
PARED_T, PARED_V = 0.63, 1.5       # τ = PARED_T·(w·h/t²)^(1/6)·(la de la torsión) + PARED_V·V/t²
REDONDEO, REDONDEO_EXP = 1.17, -0.17       # con radio r, REDONDEO·(r/t)^REDONDEO_EXP veces la de la viva


def entre_capas(w: float, h: float, fondo: float, t: float, sigma: float, v: float, tau_t: float,
                r: float | None = None, *, ranura: bool = False, acaba: float = 1.0) -> float:
    """τ (MPa) a lo hondo de la arista de una esquina hacia dentro, en la peor de sus dos paredes, a la distancia de
    `distancia_viva` o, con radio r, en la curva. Es la que separa una capa de otra en una placa tumbada, y ninguna sección
    la ve: donde una tira entra en algo más ancho, lo que la flexa a lo fino pasa al ancho retorciéndolo, y eso llega a sus
    cantos como un cortante apretado contra la esquina. De la viga, en la parte fina: `sigma`, la de flexión a lo fino; `v`
    (N), el cortante a lo fino; `tau_t`, la de la torsión. `fondo`: lo que mide el ancho a lo largo de la tira; `acaba`: la
    parte del momento de la tira que se queda en lo ancho (1, o True: se acaba en él; 0, o False: sale por el otro lado y
    sigue con todo él, D-294)."""
    # si lo ancho sigue más hacia un lado (h) que a lo largo de la tira (fondo), la carga gira en la esquina: el momento
    # de la tira lo lleva lo ancho retorciéndose (una L), con la τ de su torsión; si no, sigue recto por él (un hombro).
    # Lo ancho más estrecho que grueso se toma como grueso: esa torsión, más fuerte, la ven ya sus secciones
    peso = min(1.0, h / fondo) * min(1.0, max(0.0, float(acaba)))
    largo = max(fondo, t)
    gira = peso * w / (6 * SE.alfa_rectangulo(largo / t) * largo)
    sube = REPISA * math.sqrt(math.sqrt(w * min(h, REPISA_ALTO * w)) / t * min(1.0, h / (REPISA_BAJO * t)))
    corta = (REPISA_V[0] + peso * (REPISA_V[1] - REPISA_V[0])) * min(1.0, h / w) ** 0.7
    repisa = math.hypot(sube, gira) * abs(sigma) + corta * abs(v) / (t * t)
    pared = max(1.0, PARED_T * (w * h / (t * t)) ** (1 / 6)) * abs(tau_t) + \
        (REPISA_V[1] if ranura else PARED_V) * abs(v) / (t * t)
    return max(repisa, pared) * (1.0 if r is None else max(1.0, REDONDEO * (r / t) ** REDONDEO_EXP))


def distancia_viva(pared: float) -> float:
    """A qué distancia de una esquina viva se da su tensión: media pared del material que se junta allí, 1 mm como poco
    (la de D-151, en el cálculo por elementos finitos)."""
    return max(VIVA_MIN_MM, pared / 2)


def radio_de_viva(x: float) -> float:
    """El radio de la entalla que tiene en su fondo la tensión que una esquina viva tiene a x: 8·x."""
    return 8.0 * x


# ------------------------------------------------------------------------------------------------------------------
# Los cambios de forma de la malla
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class Aristas:
    """Las aristas de la malla donde la pieza gira hacia dentro (n filas): sus dos puntos, la normal media de sus dos
    caras (hacia fuera del material), su dirección, el radio de la curva (NaN en una esquina viva), lo que giran en ella
    sus dos caras (rad) y si es el principio o el final de la curva."""
    p0: np.ndarray
    p1: np.ndarray
    normal: np.ndarray
    eje: np.ndarray
    radio: np.ndarray
    gira: np.ndarray
    cabo: np.ndarray

    def manda(self, j: int, t) -> bool:
        """¿La tensión de su curva es la mayor en esta arista, con el material a lo largo de t? En una esquina viva,
        siempre que la estreche; en una curva, donde mira de través (o en su cabo, si no llega a mirar de través)."""
        seno = abs(float(self.normal[j] @ t))
        if abs(float(self.eje[j] @ t)) > 0.95 or seno > SENO_MAX:
            return False
        return not math.isfinite(self.radio[j]) or bool(self.cabo[j]) or seno <= math.sin(0.55 * self.gira[j])

    def __len__(self) -> int:
        return len(self.radio)


def aristas(malla) -> Aristas:
    """Las de una malla de trimesh. El radio de una curva sale de lo que giran y miden sus facetas: dos facetas iguales
    de ancho w que giran φ son de un arco de radio w/(2·sen(φ/2)); la primera, junto a la cara recta de la que sale,
    gira la mitad."""
    if len(malla.face_adjacency) == 0:
        vacio = np.zeros((0, 3))
        return Aristas(vacio, vacio, vacio, vacio, np.zeros(0), np.zeros(0), np.zeros(0, dtype=bool))
    ang = np.asarray(malla.face_adjacency_angles, dtype=float)
    dentro = ~np.asarray(malla.face_adjacency_convex) & (ang > LLANA_RAD)
    caras = np.asarray(malla.face_adjacency)[dentro]
    v = np.asarray(malla.vertices, dtype=float)
    ext = np.asarray(malla.face_adjacency_edges)[dentro]
    ang = ang[dentro]
    p0, p1 = v[ext[:, 0]], v[ext[:, 1]]
    largo = np.linalg.norm(p1 - p0, axis=1)
    vale = largo > 1e-9
    p0, p1, largo, ang, caras = p0[vale], p1[vale], largo[vale], ang[vale], caras[vale]
    n = np.asarray(malla.face_normals, dtype=float)[caras].sum(axis=1)
    n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    alto = 2 * np.asarray(malla.area_faces, dtype=float)[caras] / largo[:, None]
    fino, grueso = alto.min(axis=1), alto.max(axis=1)
    cabo = grueso > 1.5 * fino
    gira = np.where(cabo, ang, ang / 2)
    radio = np.where(ang > VIVA_RAD, np.nan, fino / (2 * np.sin(gira)))
    return Aristas(p0, p1, n, (p1 - p0) / largo[:, None], radio, ang, cabo)


# ------------------------------------------------------------------------------------------------------------------
# La forma junto a un punto
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class Sitio:
    """Un cambio de forma ya medido: lo que hace falta para su K."""
    tipo: str                          # agujero | escalon | entalla | liso
    radio: float                       # el de la curva (en una esquina viva, 8 × `distancia`); de un agujero, su medio ancho
    alto: float = 0.0                  # lo que sube el escalón o el fondo de la entalla
    fino: float = 0.0                  # lo que mide la parte fina, desde el punto hacia dentro
    otro: float = 0.0                  # lo que sube el escalón del otro lado
    distancia: float | None = None     # esquina viva: a cuánto de ella es la tensión
    ancho: float = 0.0                 # agujero: entre bordes libres
    centro: np.ndarray | None = None   # agujero: un punto de su eje
    hacia: np.ndarray | None = None    # hacia fuera del material, perpendicular al tramo
    k: float = 1.0                     # agujero: el de su elipse equivalente
    lados: float = 1.0                 # agujero: lo largo entre lo ancho
    sube: float = 1.0                  # agujero: por el borde o el vecino que tiene cerca
    redondo: bool = True               # agujero
    con_pasador: float = 1.0           # agujero: lo que sube si dentro tira una carga
    vale: bool = True                  # dentro del intervalo de su fórmula
    hondo: float = 0.0                 # escalón o entalla: lo que mide la pieza a lo largo de la arista
    fondo: float = 0.0                 # y lo que mide lo ancho a lo largo del tramo, justo por encima de la esquina
    sigue: float = 0.0                 # lo que sigue la tira por su mitad, desde donde empieza `fondo` (más que él: sale por el otro lado)
    alto_lado: float = 0.0             # lo que sube lo ancho del lado de `fondo` (`alto` puede venir de algo más lejos)
    ranura: bool = False               # y del otro lado sube otra pared a menos de dos veces `hondo`: una ranura
    al_ancho: np.ndarray | None = None     # hacia dónde queda lo ancho, a lo largo del tramo (3D)
    desde_ancho: float = 0.0           # a cuánto de la esquina empieza `fondo` (con radio, pasada la curva)


def _tramos(poligonos: list, a, b) -> list:
    """Los trozos [desde, hasta] (mm desde a) de la recta a→b que caen en los polígonos."""
    from shapely.geometry import LineString
    recta = LineString([a, b])
    a = np.asarray(a, dtype=float)
    out = []
    for g in poligonos:
        x = recta.intersection(g)
        for y in getattr(x, "geoms", [x]):
            if y.is_empty or y.geom_type != "LineString":
                continue
            c = np.asarray(y.coords, dtype=float)
            q = sorted(float(np.linalg.norm(z - a)) for z in (c[0], c[-1]))
            out.append(q)
    return _juntos(out)


def _juntos(trozos: list) -> list:
    trozos.sort()
    juntos = []
    for x in trozos:
        if juntos and x[0] - juntos[-1][1] < 1e-6:
            juntos[-1][1] = max(juntos[-1][1], x[1])
        else:
            juntos.append(list(x))
    return juntos


LEJOS_MM = 1e4


def _sin_otros_huecos(perfil: list) -> list:
    """El perfil sin los agujeros que pasan por dentro, salvo el que toca el punto (el origen): la sección neta ya los
    descuenta, y aquí solo estorban para medir cuánto sube el borde."""
    from shapely.geometry import Point, Polygon
    q = Point(0.0, 0.0)
    return [Polygon(g.exterior.coords, [h.coords for h in g.interiors if h.distance(q) <= 3 * PELO_MM]) for g in perfil]


def _verticales(perfil: list, ts: list, w: float) -> list:
    """Por cada t, el trozo de material [abajo, arriba] (coordenada w) que contiene la altura w en la recta t = cte; None si
    ahí no hay material. Los de `_tramos`, con todas las rectas de una vez."""
    import shapely
    rectas = shapely.linestrings([[(t, w - LEJOS_MM), (t, w + LEJOS_MM)] for t in ts])
    trozos: list = [[] for _ in ts]
    for g in perfil:
        partes, de = shapely.get_parts(shapely.intersection(rectas, g), return_index=True)
        vale = (shapely.get_type_id(partes) == 1) & ~shapely.is_empty(partes)
        partes = partes[vale]
        cabos = np.stack([shapely.get_coordinates(shapely.get_point(partes, k)) for k in (0, -1)], axis=1)
        for i, c in zip(de[vale], cabos):
            a = np.array([ts[i], w - LEJOS_MM], dtype=float)
            trozos[i].append(sorted(float(np.linalg.norm(z - a)) for z in c))
    out = []
    for x in trozos:
        juntos = [(a - LEJOS_MM + w, b - LEJOS_MM + w) for a, b in _juntos(x)]
        out.append(next(((a, b) for a, b in juntos if a - 1e-9 <= w <= b + 1e-9), None))
    return out


def medir(corte, p, normal, t, e, radio: float) -> Sitio | None:
    """Qué cambio de forma hay en el punto p de una arista hacia dentro, visto de perfil: en el plano que hacen el eje del
    tramo `t` y la dirección en que la arista mira hacia fuera. `corte(origen, normal, e1, e2)` corta la pieza y da los
    polígonos. None si la arista mira a lo largo del tramo (no estrecha nada). `e`, la dirección de la arista."""
    t = np.asarray(t, dtype=float)
    w = np.asarray(normal, dtype=float) - float(np.asarray(normal) @ t) * t
    lw = float(np.linalg.norm(w))
    if lw < 0.15:
        return None
    w = w / lw
    m = np.cross(t, w)
    entero = corte(np.asarray(p, dtype=float), m, t, w)
    perfil = _sin_otros_huecos(entero)
    viva = not math.isfinite(radio)
    hueco = HU.en(entero)
    pelo = PELO_MM if viva else min(PELO_MM, radio / 20)
    # A cada lado del punto y cada vez más lejos, el material que hay justo debajo de él: (cuánto lejos, abajo, arriba)
    lados = []
    pasos = [2 * pelo]
    while pasos[-1] * 1.35 < ALCANCE_MM:
        pasos.append(pasos[-1] * 1.35)
    for sg in (-1.0, 1.0):
        vistos = []
        for paso, x in zip(pasos, _verticales(perfil, [sg * paso for paso in pasos], -pelo)):
            if x is None:
                break
            vistos.append((paso, x[0], x[1]))
        lados.append(vistos)
    if not lados[0] and not lados[1]:
        return None
    fino = min(-a for x in lados for _, a, _ in x[:1])

    def sube(vistos, cuanto):
        return max((cuanto(a, b) for paso, a, b in vistos if cuanto(a, b) >= PENDIENTE_MIN * paso), default=0.0)
    subes = [sube(x, lambda a, b: b) for x in lados]
    otro = max(sube(x, lambda a, b: -a - fino) for x in lados)
    alto = max(subes)
    if alto < 2 * pelo:
        return Sitio("liso", radio, hacia=w, fino=fino)
    sg = -1.0 if subes[0] >= subes[1] else 1.0

    ee = np.asarray(e, dtype=float)

    def a_lo_largo_de_la_arista(x, n, recto: bool = True) -> list:
        """Lo que mide la pieza a lo largo de la arista, en un plano por x de normal n; `recto`: sin la parte de n a lo largo
        de la arista (la pared de la esquina viva se mide sin quitarla, como hasta la 0.5.0: con ella se contrastó)."""
        if recto:
            n = n - float(n @ ee) * ee
            n = n / max(float(np.linalg.norm(n)), 1e-12)
        plano = corte(x, n, ee, np.cross(n, ee))
        return [b - a for a, b in _tramos(plano, (-LEJOS_MM, 0.0), (LEJOS_MM, 0.0)) if a - 1e-6 <= LEJOS_MM <= b + 1e-6]
    p = np.asarray(p, dtype=float)
    # de serie, metido un pelo por la bisectriz de la esquina: el plano de la cara, en un corte oblicuo, roza la pared
    hondo = min(a_lo_largo_de_la_arista(p - 2 * pelo * np.asarray(normal, dtype=float), np.asarray(normal, dtype=float)),
                default=0.0)
    tipo = "entalla" if min(subes) > 0.25 * alto else "escalon"
    alli = pelo if viva else min(radio + pelo, 0.9 * alto)         # justo por encima de la esquina (o de su curva)

    desde = pelo if viva else 0.0

    def ancho_hacia(lado) -> list:
        """[(desde, hasta)] (mm desde la esquina, a lo largo del tramo) de lo ancho hacia `lado`, si empieza en la esquina
        misma (en una ranura, la pared de enfrente no cuenta)."""
        return [(desde + a, desde + b) for a, b in _tramos(perfil, (lado * desde, alli), (lado * LEJOS_MM, alli))
                if a < 2 * pelo + (0.0 if viva else radio)][:1]
    lado = sg if ancho_hacia(sg) or not ancho_hacia(-sg) else -sg
    ancho = ancho_hacia(lado)
    fondo = ancho[0][1] - ancho[0][0] if ancho else 0.0
    k = 0 if lado < 0 else 1
    sube_lado = subes[k]
    enfrente = min((paso for paso, a, b in lados[1 - k] if b >= PENDIENTE_MIN * paso), default=math.inf)
    ranura = tipo == "entalla" and enfrente <= 2 * hondo
    # lo que sigue la tira, por su mitad, contado desde donde empieza lo ancho, como `fondo` (con radio, lo ancho empieza
    # después de la curva: contado desde la esquina, un radio de más daba por seguida una L, D-293); más que `fondo`, sale
    # por el otro lado
    sigue = min([b for a, b in _tramos(perfil, (0.0, -fino / 2), (lado * LEJOS_MM, -fino / 2))][:1], default=0.0) - \
        (ancho[0][0] if ancho else 0.0)
    al_ancho, desde_ancho = lado * t, (ancho[0][0] if ancho else 0.0)
    if viva:
        # lo más fino de lo que se junta en la esquina: hacia dentro de sus dos caras y a lo largo de la arista
        hombro = [b - a for a, b in _tramos(perfil, (sg * pelo, pelo), (sg * LEJOS_MM, pelo)) if a < pelo * 2][:1]
        pared = a_lo_largo_de_la_arista(p - pelo * w + sg * pelo * t, w, recto=False)
        dist = distancia_viva(min([fino, *hombro, *pared]))
        if hueco is not None:
            return _hueco(entero, hueco, radio_de_viva(dist), p, w, fino, alto, dist)
        return Sitio(tipo, radio_de_viva(dist), alto, fino, otro, dist, hacia=w, hondo=hondo, fondo=fondo, sigue=sigue,
                     alto_lado=sube_lado, ranura=ranura, al_ancho=al_ancho,
                     desde_ancho=desde_ancho)
    if hueco is not None:
        return _hueco(entero, hueco, radio, p, w, fino, alto)
    return Sitio(tipo, radio, alto, fino, otro, hacia=w, hondo=hondo, fondo=fondo, sigue=sigue, alto_lado=sube_lado,
                 ranura=ranura, al_ancho=al_ancho, desde_ancho=desde_ancho)


def _hueco(perfil, cual, radio: float, p, w, fino: float, alto: float, dist: float | None = None) -> Sitio | None:
    x = HU.forma(perfil, *cual, radio, _tramos)
    if x is None:
        return None
    sube = descentrado(x.a, x.a + x.cerca, x.ancho) if x.cerca <= x.lejos else 1.0
    sube = max([sube, *(con_vecino(x.a, separa, de_lado) * neta for separa, de_lado, neta in x.vecinos)])
    queda = x.detras / max(min(x.cerca, x.lejos), 1e-6)
    return Sitio("agujero", x.a, alto, fino, distancia=dist, ancho=x.ancho, centro=p + x.al_centro * w, hacia=w,
                 k=x.k, lados=x.lados, sube=sube, redondo=x.redondo, vale=x.vale,
                 con_pasador=ojo(2 * x.a / x.ancho, queda))


def en_el_sitio(x: Sitio, sigma_p: float, sigma_media: float, g_hacia: float) -> tuple:
    """(σ, K) junto a un escalón o una entalla: `sigma_p`, la de la viga en el punto; `sigma_media`, a medio grueso de la
    parte fina; `g_hacia`, lo que cambia (MPa/mm) hacia fuera. Escalón igual a los dos lados: la tracción y la flexión
    cada una con su K. De un solo lado, el de tracción sobre la tensión en el punto (queda por encima: D-170)."""
    if x.tipo == "liso":
        return abs(sigma_p), 1.0
    if x.tipo == "entalla":
        k = entalla(x.alto, x.radio, x.fino / 2)
        return k * abs(sigma_p), k
    h_r, d = x.alto / x.radio, x.fino
    dos = d + 2 * x.alto
    if h_r > H_R_MAX:
        k = entalla(x.alto, x.radio, d / 2)
        return k * abs(sigma_p), k
    kt = escalon(h_r, 2 * x.alto / dos, "traccion")
    if abs(x.otro - x.alto) <= LADOS_IGUALES * x.alto:
        kb = escalon(h_r, 2 * x.alto / dos, "flexion")
        s = abs(kt * sigma_media + kb * g_hacia * d / 2)
        return s, (s / abs(sigma_p) if abs(sigma_p) > 1e-12 else kt)
    return kt * abs(sigma_p), kt
