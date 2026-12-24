"""Las secciones de una pieza impresa como viga (encargo C6, 3.5): propiedades de una cara plana (shapely), cáscara con
relleno < 100 %, esfuerzos de las cargas de un lado de la estación y tensiones.

Unidades: mm, N, N·m (×1000 → N·mm), MPa. Una «rama» es lo que se comprueba como si llevara ella sola todas las
cargas: una cara del plano, o varias caras que separa un agujero (las junta operacion.py).

- Propiedades: área, centro y momentos de segundo orden por la fórmula de Green sobre cada anillo (el exterior en
  sentido antihorario y los agujeros al revés); ejes principales; c = la mayor distancia de un vértice a cada eje;
  dimensiones = lo que ocupa a lo largo de cada eje.
- σ = el mayor |N/A + g·r| en los vértices (g, el campo lineal que da M; C6-A: antes la suma de los dos ejes con c
  máximo, que en una sección cuadrada dobla σ); τ = 1,5·|V|/A + |T|/(0,208·A·t_min); σ_eq = √(σ² + 3τ²).
- Cáscara por direcciones (C6-A, 3.3): paredes a lo largo de a, tapas a lo largo de b (la normal a las capas
  proyectada en el plano); ver `cascara`."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

BRAZO_MIN_MM = 2.0                  # tornillos a menos de esto (media cuadrática) de una línea: no hacen par alrededor de ella
RECTANGULO = 0.985                  # la parte de su rectángulo que llena una cara para llamarla así
ALFA_TORSION = 0.208               # τ = T/(α·b·t²): α de la sección cuadrada, el menor de las rectangulares
BETA_TORSION = 0.1408                         # la rigidez del cuadrado: J = 0,1408·A·t²
CORTANTE_MAX = 1.5                 # τ máx = 1,5·V/A (sección rectangular)


@dataclass
class Propiedades:
    area: float
    centro: np.ndarray             # 2D
    ejes: np.ndarray               # 2 × 2: fila k = eje principal k
    i_ejes: np.ndarray             # I respecto a cada eje (mm⁴)
    c_ejes: np.ndarray             # distancia máxima a cada eje (mm)
    dims: np.ndarray               # lo que ocupa a lo largo de cada eje (mm)
    j: np.ndarray | None = None    # [[∫x², ∫xy], [∫xy, ∫y²]] respecto al centro (mm⁴, base del plano)
    vertices: np.ndarray | None = None   # los vértices de todos los anillos, respecto al centro (mm)

    @property
    def i1(self) -> float:
        return float(max(self.i_ejes))

    @property
    def i2(self) -> float:
        return float(min(self.i_ejes))

    @property
    def t_min(self) -> float:
        return float(min(self.dims))


def _poligonos(g) -> list:
    if isinstance(g, Polygon):
        return [] if g.is_empty else [g]
    if isinstance(g, MultiPolygon):
        return [p for p in g.geoms if not p.is_empty]
    if hasattr(g, "geoms"):
        return [p for x in g.geoms for p in _poligonos(x)]
    return []


def _anillo(coords) -> tuple:
    x = np.asarray(coords, dtype=float)
    x0, y0 = x[:-1, 0], x[:-1, 1]
    x1, y1 = x[1:, 0], x[1:, 1]
    cr = x0 * y1 - x1 * y0
    a = cr.sum() / 2
    sx = ((x0 + x1) * cr).sum() / 6
    sy = ((y0 + y1) * cr).sum() / 6
    ixx = ((y0 * y0 + y0 * y1 + y1 * y1) * cr).sum() / 12          # ∫y²
    iyy = ((x0 * x0 + x0 * x1 + x1 * x1) * cr).sum() / 12          # ∫x²
    ixy = ((x0 * y1 + 2 * x0 * y0 + 2 * x1 * y1 + x1 * y0) * cr).sum() / 24
    return a, sx, sy, ixx, iyy, ixy


def propiedades(g) -> Propiedades:
    """De un Polygon o MultiPolygon (coordenadas del plano, mm)."""
    tot = np.zeros(6)
    vertices = []
    for p in _poligonos(g):
        p = orient(p, sign=1.0)
        tot += _anillo(p.exterior.coords)
        vertices.append(np.asarray(p.exterior.coords))
        for h in p.interiors:
            tot += _anillo(h.coords)
            vertices.append(np.asarray(h.coords))
    a, sx, sy, ixx, iyy, ixy = tot
    if a <= 0:
        raise ValueError("face without area")
    c = np.array([sx / a, sy / a])
    cxx = iyy - a * c[0] ** 2                     # ∫x'²
    cyy = ixx - a * c[1] ** 2                     # ∫y'²
    cxy = ixy - a * c[0] * c[1]
    w, v = np.linalg.eigh(np.array([[cxx, cxy], [cxy, cyy]]))
    ejes = v.T                                    # fila k = autovector k (∫(r·eje_k)² = w[k])
    pts = np.vstack(vertices) - c
    proy = pts @ ejes.T                           # columnas: coordenada a lo largo de cada eje
    # respecto al eje k, la tensión va con la coordenada a lo largo del otro eje
    i_ejes = np.array([w[1], w[0]])
    c_ejes = np.array([np.abs(proy[:, 1]).max(), np.abs(proy[:, 0]).max()])
    dims = proy.max(axis=0) - proy.min(axis=0)
    return Propiedades(float(a), c, ejes, i_ejes, c_ejes, dims, np.array([[cxx, cxy], [cxy, cyy]]), pts)


def gradiente(p: Propiedades, m) -> np.ndarray:
    """g (MPa/mm) del campo de flexión σ = g·r (r desde el centro, base del plano) que da el momento m (N·m, 2D en la
    base (e1, e2), con u = e1 × e2): ∫ (r × u) σ dA = m → J·g = (−m₂, m₁)."""
    m = np.asarray(m, dtype=float) * 1000
    if not m.any():
        return np.zeros(2)
    return np.linalg.lstsq(p.j, np.array([-m[1], m[0]]), rcond=None)[0]


def sigma_max(p: Propiedades, n: float, m) -> float:
    """El mayor |σ| en los vértices (el campo es lineal: el máximo está en un vértice): N/A + g·r."""
    return float(np.max(np.abs(n / p.area + p.vertices @ gradiente(p, m))))


def tensiones(p: Propiedades, *, n: float, v, m, t: float, k_cortante: float = CORTANTE_MAX,
              k_torsion: float | None = None) -> dict:
    """N (N), V (N, 2D en el plano), M de flexión (N·m, 2D en el plano), T (N·m) → tensiones (MPa). τ = k·V/A +
    |T|·1000/k_torsion (de serie, 0,208·A·t_min)."""
    v = np.asarray(v, dtype=float)
    sigma = sigma_max(p, n, m)
    k_t = k_torsion if k_torsion is not None else ALFA_TORSION * p.area * p.t_min
    tau = k_cortante * float(np.linalg.norm(v)) / p.area + abs(t) * 1000 / k_t
    return {"sigma_mpa": sigma, "tau_mpa": tau, "sigma_eq_mpa": math.sqrt(sigma * sigma + 3 * tau * tau)}


@dataclass(frozen=True)
class Piel:
    """Los gruesos de piel de una impresión (mm): w = perímetros × ancho de pared; arriba (abajo) = capas macizas de
    arriba (abajo) × altura de capa."""
    w: float
    arriba: float
    abajo: float


@dataclass
class Cascara:
    geometria: object | None       # lo que cuenta: la cara menos el relleno (None: área resistente 0)
    relleno: object | None         # lo que no cuenta (None: todo es piel y cuenta la cara entera)
    maciza: bool                   # todo es piel


def direccion_b(normal, u, e1, e2):
    """b (2D, unitaria): la proyección de la normal a las capas sobre el plano de la sección (base e1, e2); None si la
    normal es perpendicular al plano (nz = ±1: la sección es una capa)."""
    normal, u = np.asarray(normal, dtype=float), np.asarray(u, dtype=float)
    b3 = normal - float(normal @ u) * u
    n = float(np.linalg.norm(b3))
    if n < 1e-9:
        return None
    return np.array([float(b3 @ np.asarray(e1)), float(b3 @ np.asarray(e2))]) / n


def cascara(g, piel: Piel, b) -> Cascara:
    """La cáscara de una cara por direcciones (encargo C6-A, 3.3). Con b (en el plano) y a ⟂ b: un punto es relleno
    si tiene material a w por los dos lados a lo largo de a, a `arriba` hacia +b y a `abajo` hacia −b:
    relleno = cara ∩ (cara + w·a) ∩ (cara − w·a) ∩ (cara − arriba·b) ∩ (cara + abajo·b); un grueso 0 no recorta.
    Con b = None (la sección es una capa), solo paredes: relleno = desfase hacia dentro w (con w = 0, la cara entera).
    Relleno sin área → todo es piel (la cara entera, maciza); cara − relleno sin área → área resistente 0."""
    from shapely import affinity
    if b is None:
        relleno = g.buffer(-piel.w, join_style="mitre", mitre_limit=10.0) if piel.w > 0 else g
    else:
        b = np.asarray(b, dtype=float)
        a = np.array([-b[1], b[0]])
        relleno = g
        for d in (piel.w * a, -piel.w * a, -piel.arriba * b, piel.abajo * b):
            if float(np.linalg.norm(d)) > 0:
                relleno = relleno.intersection(affinity.translate(g, float(d[0]), float(d[1])))
    if relleno.is_empty or relleno.area <= 1e-9:
        return Cascara(g, None, True)
    resto = g.difference(relleno)
    if resto.is_empty or resto.area <= 1e-9:
        return Cascara(None, relleno, False)
    return Cascara(resto, relleno, False)


CORTANTE_CASCARA = 3.0             # τ = 3·V/A en cáscara (pared delgada, aproximado; propuesta)


def _inscrito(q) -> float:
    import shapely
    return 2 * float(shapely.maximum_inscribed_circle(q).length)


def t_inscrito(g) -> float:
    """El diámetro del mayor círculo inscrito (mm): el grueso de la pared que trabaja a torsión; con varias caras, el de
    la más fina."""
    return min(_inscrito(q) for q in _poligonos(g))


def k_torsion_maciza(g) -> float:
    """k de τ = T/k (mm³). Una cara cualquiera: 0,208·A·t, con t el diámetro del mayor círculo inscrito (0,208 es el del
    cuadrado); la que es un rectángulo, la suya (D-184). Con varias caras (a los lados de un agujero), cada una lleva según
    su rigidez y manda la que más τ tiene (encargo C12: antes, con la más fina para toda el área, una astilla junto a un
    agujero daba varias veces la τ de verdad)."""
    caras = []
    for q in _poligonos(g):
        a = _rectangulo(q)
        if a is None:
            t = _inscrito(q)
            caras.append((ALFA_TORSION * q.area * t, BETA_TORSION * q.area * t * t))
        else:
            caras.append((alfa_rectangulo(a[0] / a[1]) * a[0] * a[1] ** 2, beta_rectangulo(a[0] / a[1]) * a[0] * a[1] ** 3))
    return sum(j for _, j in caras) * min(w / j for w, j in caras)


def _rectangulo(g) -> tuple | None:
    """(largo, grueso) de una cara que llena su rectángulo, sin agujeros; None si no lo es."""
    if g.interiors:
        return None
    r = g.minimum_rotated_rectangle
    if r.area <= 1e-9 or g.area < RECTANGULO * r.area:
        return None
    x = np.asarray(r.exterior.coords)
    a, b = float(np.linalg.norm(x[1] - x[0])), float(np.linalg.norm(x[2] - x[1]))
    return (max(a, b), min(a, b)) if min(a, b) > 1e-6 else None


def alfa_rectangulo(b_t: float) -> float:
    """α de τ = T/(α·b·t²) de un rectángulo a torsión, b ≥ t: 0,208 el cuadrado y 1/3 la pletina (Roark, barras macizas
    a torsión; contrastada con la serie de Saint-Venant en las pruebas, a menos del 0,5 %)."""
    x = 1 / max(b_t, 1.0)
    return 1 / (3 * (1 + 0.6095 * x + 0.8865 * x ** 2 - 1.8023 * x ** 3 + 0.9100 * x ** 4))


def beta_rectangulo(b_t: float) -> float:
    """β de la rigidez J = β·b·t³ del mismo rectángulo: 0,141 el cuadrado y 1/3 la pletina (Roark)."""
    x = 1 / max(b_t, 1.0)
    return 1 / 3 - 0.21 * x * (1 - x ** 4 / 12)


def pieles(piel: Piel, b) -> list:
    """Los gruesos de piel que tiene una sección: las dos paredes y las dos tapas; si la sección es una capa (b None),
    solo las paredes."""
    return [piel.w] if b is None else [piel.w, piel.arriba, piel.abajo]


def k_torsion_cascara(partes: list, geometria, piel: Piel, b, maciza: tuple | None = None) -> float:
    """La cáscara de una rama a torsión (C6-A 3.8). Cerrada (una cara, todas sus pieles > 0 y relleno con área): Bredt,
    τ = T/(2·A_m·t_piel), A_m = (área de la cara + área del relleno)/2, t_piel la menor piel. Un agujero no la abre: la piel
    de fuera sigue dando la vuelta, y de A_m se quita el agujero (D-201: contra la torsión exacta de seis secciones, entre
    0,6 y 1,11 veces). Abierta: la de maciza con el área de la cáscara y t_w = la menor piel > 0. Nunca más que la maciza.
    `maciza`: (geometría, su k_torsion_maciza), para no medir otra vez la misma cara."""
    gruesos = pieles(piel, b)
    if len(partes) == 1:
        cara, c = partes[0]
        if min(gruesos) > 0 and c.relleno is not None and c.relleno.area > 1e-9:
            k = maciza[1] if maciza is not None and cara.wkb == maciza[0].wkb else k_torsion_maciza(cara)
            return min(2 * (cara.area + c.relleno.area) / 2 * min(gruesos), k)
    positivos = [x for x in gruesos if x > 0]
    return ALFA_TORSION * geometria.area * (min(positivos) if positivos else t_inscrito(geometria))


def coeficiente(sigma, tau, adm_sigma: float, adm_tau: float):
    """1/√((σ/adm_σ)² + (τ/adm_τ)²) (C6-A 3.8); 0 sin área (σ None); None si σ y τ son ruido (< 1e-9)."""
    if sigma is None:
        return 0.0
    if sigma < 1e-9 and tau < 1e-9:
        return None
    return 1 / math.sqrt((sigma / adm_sigma) ** 2 + (tau / adm_tau) ** 2)


# ------------------------------------------------------------------------------------------------------------------
# Cargas y estaciones
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class Carga:
    nombre: str
    punto: np.ndarray              # mm, sistema del conjunto con las juntas a cero
    fuerza: np.ndarray             # N
    momento: np.ndarray            # N·m respecto a `punto`
    punto_de_tramo: bool = False   # cuenta para el eje u (cortes y cargas declaradas; el peso propio, no)
    par_eje: tuple | None = None   # (dirección, N·m): el par de una junta que entra aquí (va a la rama más cercana)
    extra: dict = field(default_factory=dict)
    tornillos: list = field(default_factory=list)    # [EnTornillo]: la misma carga, repartida donde entra
    masa: str | None = None        # if it is a weight, the id of its mass; None: what a cut brings


@dataclass
class EnTornillo:
    """Lo que entra por un tornillo: el par de la junta (`f_par`, `m_par`) va aparte del resto."""
    punto: np.ndarray              # mm
    fuerza: np.ndarray             # N
    momento: np.ndarray            # N·m
    f_par: np.ndarray = field(default_factory=lambda: np.zeros(3))
    m_par: np.ndarray = field(default_factory=lambda: np.zeros(3))


def en_tornillos(posiciones, fuerza, momento, punto) -> list:
    """[(punto, F, M)]: la fuerza (N) y el momento (N·m, respecto a `punto`) de una unión rígida, tornillo a tornillo
    y con signo: fᵢ = F/n + ω × rᵢ, con ω tal que Σ rᵢ × fᵢ = M. Lo que los tornillos no pueden con su brazo (uno solo, o
    el giro alrededor de la línea que hacen) entra como momento, a partes iguales; y lo mismo, poco a poco, si están casi
    en línea: con un brazo de décimas la fuerza saldría enorme y no la da ningún tornillo (D-199). La suma es siempre la
    carga entera."""
    pos = np.asarray(posiciones, dtype=float).reshape(-1, 3)
    F, n = np.asarray(fuerza, dtype=float), len(pos)
    c = pos.mean(axis=0)
    M = np.asarray(momento, dtype=float) + np.cross((np.asarray(punto, dtype=float) - c) / 1000, F)
    r = (pos - c) / 1000
    J = np.sum(r * r) * np.eye(3) - r.T @ r
    w, v = np.linalg.eigh(J)
    justo = n * (BRAZO_MIN_MM / 1000) ** 2
    omega = sum((float(M @ v[:, k]) / w[k] * min(1.0, w[k] / justo) ** 2 * v[:, k] for k in range(3) if w[k] > 1e-12),
                np.zeros(3))
    f = F / n + np.cross(omega, r)
    resto = (M - np.cross(r, f).sum(axis=0)) / n
    return [(p, x, resto) for p, x in zip(pos, f)]


def _cruz(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """np.cross de dos vectores de 3, cuenta por cuenta (los mismos bits), sin lo que tarda en mirar qué le dan."""
    (a0, a1, a2), (b0, b1, b2) = a.tolist(), b.tolist()
    return np.array([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0])


def resultante(cargas: list, centro) -> tuple:
    """(F, M respecto a `centro`) de las cargas."""
    F, M = np.zeros(3), np.zeros(3)
    for k in cargas:
        F = F + k.fuerza
        M = M + k.momento + _cruz((k.punto - centro) / 1000, k.fuerza)
    return F, M


def _suma(partes: list, centro) -> tuple:
    """(F, M respecto a `centro`) de [(punto, F, M)]."""
    F, M = np.zeros(3), np.zeros(3)
    for p, f, m in partes:
        F = F + f
        M = M + m + _cruz((p - centro) / 1000, f)
    return F, M


@dataclass
class Reparto:
    """Un par (el de la junta o el que añade un bloqueo) visto desde una estación que pasa entre los tornillos por los
    que entra: los de detrás y los de delante."""
    detras: list
    delante: list


@dataclass
class RamaCalc:
    """Una rama de una estación para calcular: lo que cuenta, τ = k_cortante·V/A y la torsión τ = |T|·1000/k_torsion
    (mm³; None: 0,208·A·t_min)."""
    geometria: object
    k_cortante: float = CORTANTE_MAX
    k_torsion: float | None = None
    _props: Propiedades | None = None
    _compuestas: dict = field(default_factory=dict)

    def propiedades(self) -> Propiedades:
        """Las de su geometría, hechas una sola vez (una estación se mira en cada caso)."""
        if self._props is None:
            self._props = propiedades(self.geometria)
        return self._props

    def compuesta(self, ramas: list) -> Propiedades:
        """Las de la sección que hacen todas sus ramas (esta es la primera), también una sola vez."""
        geometrias = [r.geometria for r in ramas]
        clave = tuple(map(id, geometrias))
        if clave not in self._compuestas:
            self._compuestas[clave] = propiedades(_compuesta(geometrias)), geometrias
        return self._compuestas[clave][0]


def _rama(r) -> RamaCalc:
    return r if isinstance(r, RamaCalc) else RamaCalc(r)


def _k_torsion(r: RamaCalc, p: Propiedades) -> float:
    return r.k_torsion if r.k_torsion is not None else ALFA_TORSION * p.area * p.t_min


def _compuesta(geometrias: list):
    return MultiPolygon([q for g in geometrias for q in _poligonos(g)])


def _delante(cargas: list, delante) -> tuple:
    """(las cargas de delante de la estación, {carga partida: Reparto de su par}). `delante(punto)` dice de qué lado cae.
    Una carga con tornillos a los dos lados entra partida: la parte de los de delante."""
    lado, partidas = [], {}
    for k in cargas:
        if k.tornillos:
            ahead = [delante(x.punto) for x in k.tornillos]
            if any(ahead) and not all(ahead):
                F, M = _suma([(x.punto, x.fuerza + x.f_par, x.momento + x.m_par)
                              for x, si in zip(k.tornillos, ahead) if si], k.punto)
                lado.append(Carga(k.nombre, k.punto, F, M))
                par = [[(x.punto, x.f_par, x.m_par) for x, si in zip(k.tornillos, ahead) if si == lado_]
                       for lado_ in (False, True)]
                partidas[id(k)] = Reparto(*par)
                continue
            if all(ahead):
                lado.append(k)
            continue
        if delante(k.punto):
            lado.append(k)
    return lado, partidas


def _deltas(delta, delante, tornillos, salidas) -> list:
    """Lo que el par añadido Δ puede meter en la estación, [(F, M en función del centro)] con los dos signos. Sin
    `tornillos`, o fuera de ellos, el par entero. Entre ellos, lo que ha entrado ya hacia cada extremo por el que puede
    salir (`salidas`: +1 hacia +u, −1 hacia −u)."""
    if delta is None:
        return [None]
    d = np.asarray(delta[0], dtype=float) * float(delta[1])
    out = []
    ahead = [delante(p) for p, _, _ in tornillos or []]
    if tornillos and any(ahead) and not all(ahead):
        for sg in salidas or (1, -1):
            partes = [x for x, si in zip(tornillos, ahead) if si == (sg < 0)]
            out += [[(p, q * f, q * m) for p, f, m in partes] for q in (1, -1)]
        return out
    if tornillos and salidas and ((all(ahead) and tuple(salidas) == (1,)) or (not any(ahead) and tuple(salidas) == (-1,))):
        return [None]                                  # la cola de la pieza, al otro lado de donde entra y sale
    cero = np.zeros(3)
    return [[(cero, cero, d)], [(cero, cero, -d)]]


def en_estacion(cargas: list, origen, u, s: float, e1, e2, ramas: list, *, cerca_de=None, delta=None,
                eje=None, plano=None, delante=None, tornillos_delta=None, salidas_delta=None, deltas=None,
                peso_tau: float = 3.0, hecho: dict | None = None) -> list:
    """Una fila por rama en la estación s (encargo C6-A, 3.6). `ramas`: geometrías o RamaCalc (planas, coordenadas
    (e1, e2) desde origen + s·u) de las ramas que llevan carga. `delta`: (dirección, N·m) par que pasa entero por la rama
    más cercana a `cerca_de`, con el signo que más carga; `eje`: dirección de la que se da la componente del momento
    (`axis_moment_nm`).
    - Una rama: todas las cargas del lado en su centro (Δ sumado).
    - Varias: N, V, M y T de la sección compuesta en su centro común; σ en cada vértice = N/A + flexión de la compuesta
      (área e inercias de todas juntas), el mayor |σ| de cada rama; cortante k·V/A con el área total. El par de una
      junta (`par_eje`, a la rama más cercana a `extra['cerca']` o a su punto) y Δ no se reparten: van enteros a su
      rama, calculados sobre ella sola, y se suman. Con el corte en cualquier lado (C6-A2), esa rama lleva a lo largo del
      eje ê de la junta el mayor en |·| entre la componente ê de la compuesta y el par del corte, y de la compuesta todo
      menos esa componente; las demás ramas, la compuesta (sin el par de los cortes del lado +). T de la compuesta: un par de
      fuerzas ±T/h en las dos ramas más alejadas (h entre sus centros), sumado a su cortante (`torsion_branches_mpa`: √3·esa τ; la flexión
      que mete a lo largo de cada brazo no se calcula).
    - Entre los tornillos de un corte (encargo C12, D-170), la carga entra tornillo a tornillo: cuentan los de delante.
    - `plano`: (punto, n, e1, e2) de una sección perpendicular al material cuando este va torcido respecto a u
      (D-172); `delante(punto)`, qué cargas cuentan (de serie, las que quedan delante de s a lo largo de u). `deltas`:
      lo que el par añadido mete en la sección, ya repartido (en la forma de `_deltas`), en lugar de `delta`.
    - De los signos de Δ queda el peor: el de mayor σ² + `peso_tau`·τ² (el del coeficiente, (adm_σ/adm_τ)²).
    - `hecho`: un diccionario para no repetir, en otra llamada igual salvo las ramas, qué cargas caen delante.
    Cada fila lleva `campos`: la tensión de la viga en el plano, por cada signo de Δ, para lo que se mira junto a un
    cambio de forma: (σ en el centro de la rama, su gradiente en (e1, e2), τ, la τ del cortante en (e1, e2), centro,
    cortante que lleva en N)."""
    origen, u, e1, e2 = (np.asarray(x, dtype=float) for x in (origen, u, e1, e2))
    ramas = [_rama(r) for r in ramas]
    if delante is None:
        def delante(p):
            return float((p - origen) @ u) > s + 1e-9
    hecho = {} if hecho is None else hecho
    if not hecho:
        hecho["side"] = _delante(cargas, delante)
        hecho["deltas"] = deltas if deltas is not None else _deltas(delta, delante, tornillos_delta, salidas_delta)
    (lado, partidas), deltas = hecho["side"], hecho["deltas"]
    props = [r.propiedades() for r in ramas]
    corte = origen + s * u
    largo = u
    if plano is not None:
        corte, largo, e1, e2 = (np.asarray(x, dtype=float) for x in plano)

    def a3(c2):
        return corte + c2[0] * e1 + c2[1] * e2
    centros = [a3(p.centro) for p in props]

    def mas_cercana(punto):
        return int(np.argmin([np.linalg.norm(c - punto) for c in centros]))
    cercana = 0 if cerca_de is None or len(props) == 1 else mas_cercana(np.asarray(cerca_de, dtype=float))
    n_ramas = len(ramas)
    comp = props[0] if n_ramas == 1 else ramas[0].compuesta(ramas)
    cc = a3(comp.centro)
    F, M = resultante(lado, cc)
    M_comp = M.copy()                                        # el momento de la sección compuesta, entero
    propio = [(np.zeros(3), np.zeros(3)) for _ in ramas]     # lo que va entero por cada rama (sin repartir)
    ejes = [[] for _ in ramas]                               # (ê, valor): par de junta que la rama lleva sola (C6-A2)
    for k in cargas if n_ramas > 1 else []:
        if k.par_eje is None:
            continue
        e = np.asarray(k.par_eje[0], dtype=float)
        e = e / np.linalg.norm(e)
        p_k = float(k.par_eje[1])
        i = mas_cercana(np.asarray(k.extra.get("near", k.punto), dtype=float))
        partida = partidas.get(id(k))
        if partida is not None:                              # entre sus tornillos: lo que ha entrado hasta aquí
            (Fd, Md), (Fe, Me) = _suma(partida.detras, centros[i]), _suma(partida.delante, centros[i])
            antes = all(float((x.punto - origen) @ u) >= float((k.punto - origen) @ u) - 1e-9 for x in cargas
                        if x.punto_de_tramo)                  # el corte del principio: ha entrado lo de detrás
            despues = all(float((x.punto - origen) @ u) <= float((k.punto - origen) @ u) + 1e-9 for x in cargas
                          if x.punto_de_tramo)
            atras = antes or (not despues and abs(float(Md @ e)) >= abs(float(Me @ e)))
            p_l, f_l = (-float(Md @ e), -Fd) if atras else (float(Me @ e), Fe)
            propio[i] = (propio[i][0] + f_l, propio[i][1])
            Fp, Mp = _suma(partida.detras if atras else partida.delante, cc)
            F, M = (F + Fp, M + Mp) if atras else (F - Fp, M - Mp)       # las demás ramas no ven ese par
            p_k = p_l
        else:
            en_lado = any(k is x for x in lado)
            if en_lado:                                      # como antes: las demás ramas no ven ese par
                M = M - p_k * e
            p_l = p_k if en_lado else -p_k
        # por la rueda loca no pasa par: la rama de la salida lleva sola, a lo largo de ê, el mayor entre la
        # componente de la compuesta y el par del corte (visto desde el lado +), esté el corte en el lado que esté
        m_ax = float(M_comp @ e)
        val = m_ax if abs(m_ax) >= abs(p_k) else p_l
        igual = next((j for j, (e2_, _) in enumerate(ejes[i]) if abs(float(e2_ @ e)) > 0.999), None)
        if igual is None:
            ejes[i].append((e, val))
        elif abs(val) > abs(ejes[i][igual][1]):
            ejes[i][igual] = (ejes[i][igual][0], val * float(np.sign(ejes[i][igual][0] @ e)))
    a_tot = comp.area
    h, i1, j1 = max([(float(np.linalg.norm(centros[i] - centros[j])), i, j) for i in range(n_ramas)
                     for j in range(i + 1, n_ramas)], default=(0.0, 0, 0))
    filas = []
    for i, (p, r) in enumerate(zip(props, ramas)):
        Mi = M.copy()
        Fo, Mo = propio[i]
        if ejes[i]:
            base_o = []                                      # ejes ortonormales que se quitan a la compuesta
            for e, _ in ejes[i]:
                w = e - sum((float(e @ b) * b for b in base_o), np.zeros(3))
                if np.linalg.norm(w) > 1e-9:
                    base_o.append(w / np.linalg.norm(w))
            for b in base_o:
                Mi = Mi - float(Mi @ b) * b
            for e, val in ejes[i]:
                Mo = Mo + val * e
        t, m = float(Mi @ largo), np.array([Mi @ e1, Mi @ e2])
        par_t = abs(t) * 1000 / h if (n_ramas > 1 and abs(t) > 1e-12 and h > 1e-9 and i in (i1, j1)) else 0.0
        k_t = _k_torsion(r, p)
        g_comp = gradiente(comp, m)
        mejor, campos = None, []
        for partes in (deltas if n_ramas == 1 or i == cercana else [None]):
            Fx, Mx = (np.zeros(3), np.zeros(3)) if partes is None else _suma(partes, centros[i])
            Fx, Mx = Fx + Fo, Mx + Mo                        # lo que lleva esta rama sola
            g_prop = gradiente(p, [Mx @ e1, Mx @ e2])
            n = float(F @ largo)
            sigma_c = n / a_tot + float((p.centro - comp.centro) @ g_comp) + float(Fx @ largo) / p.area
            g = g_comp + g_prop
            sigma = float(np.max(np.abs(sigma_c + p.vertices @ g)))
            v, vx = np.array([F @ e1, F @ e2]), np.array([Fx @ e1, Fx @ e2])
            if n_ramas == 1:
                v, vx, n = v + vx, np.zeros(2), n + float(Fx @ largo)
                tau_v, tau_t, t_propio = r.k_cortante * float(np.linalg.norm(v)) / a_tot, 0.0, t + float(Mx @ largo)
            else:
                tau_v = r.k_cortante * (float(np.linalg.norm(v)) / a_tot + float(np.linalg.norm(vx)) / p.area)
                tau_t, t_propio = r.k_cortante * par_t / p.area, float(Mx @ largo)
            tau = tau_v + tau_t + abs(t_propio) * 1000 / k_t
            ts = {"sigma_mpa": sigma, "tau_mpa": tau, "sigma_eq_mpa": math.sqrt(sigma * sigma + 3 * tau * tau)}
            campos.append((sigma_c, g, tau, r.k_cortante * (v / a_tot + vx / p.area), p.centro,
                           v * p.area / a_tot + vx))
            malo = sigma * sigma + peso_tau * tau * tau
            if mejor is None or malo > mejor[4]:
                suyo = (n, v) if n_ramas == 1 else (n + float(Fx @ largo), v + vx)
                mejor = (ts, Mi + Mx, suyo[0], float(np.linalg.norm(suyo[1])), malo)
        ts, Mx, n, v, _ = mejor
        filas.append(_fila_rama(s, i, n_ramas, centros[i], p.area, n, v, np.array([Mx @ e1, Mx @ e2]),
                                float(Mx @ largo), Mx, eje, ts, torsion_branches=math.sqrt(3) * tau_t if n_ramas > 1 else 0.0,
                                total_area=a_tot, fields=campos, torque_force_n=par_t))
    return filas


def _fila_rama(s, i, nr, c, area, n, v, m, t, Mx, eje, ts, **extra) -> dict:
    return {"s_mm": s, "branch": i, "branches": nr, "point_mm": c, "area_mm2": area, "n_n": n, "v_n": v,
            "m_nm": float(np.linalg.norm(m)), "t_nm": t,
            "axis_moment_nm": None if eje is None else float(Mx @ np.asarray(eje, dtype=float)), **ts,
            "torsion_branches_mpa": extra["torsion_branches"], "total_area_mm2": extra["total_area"],
            "fields": extra["fields"], "torque_force_n": extra["torque_force_n"]}


def estaciones_de_prueba(cargas: list, *, origen, u, desde: float, hasta: float, paso: float, corte, base_plano,
                         **kw) -> list:
    """Para las pruebas: todas las filas de las estaciones de `desde` a `hasta` con la sección que da corte(s)."""
    e1, e2 = base_plano
    out = []
    s = desde
    while s <= hasta + 1e-9:
        out += en_estacion(cargas, origen, u, s, e1, e2, corte(s), **kw)
        s += paso
    return out
