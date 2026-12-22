"""Elasticidad lineal en 3D con tetraedros cuadráticos: matriz de rigidez (scikit-fem, BSD), partes rígidas que
sujetan o empujan por un grupo de nodos, resolución y tensiones. No sabe nada de TALOS: mallas, zonas y fuerzas.

Unidades: mm, N, MPa (N/mm²), N·mm en los momentos. Cada nodo (vértices y puntos medios de las aristas) tiene tres
grados de libertad, seguidos: 3·nodo + eje.

Las partes rígidas: los nodos de una zona no se mueven por su cuenta, sino como un sólido rígido (`Rigido`), sujeto
(no se mueve) o suelto (seis incógnitas, y por ellas entra la carga). Una parte de sus nodos puede girar libre alrededor
de un eje (`Giro`: la rueda loca de un servo, que no pasa par). Se resuelve con u = T·q: q son los nodos que quedan
libres y las incógnitas de los rígidos.

El sistema se resuelve con gradiente conjugado y dos niveles: el grueso son los tetraedros lineales de la misma malla
(una factorización directa, ocho veces menos incógnitas) y el fino se suaviza con un polinomio de Chebyshev. No hace falta
ningún otro programa."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

RESIDUO = 1e-9                     # relativo, del gradiente conjugado
ITERACIONES_MAX = 400
GRADO_CHEBYSHEV = 3
PROPORCION_CHEBYSHEV = 8.0         # el suavizado trabaja entre λmáx/8 y λmáx


class NoSeResuelve(RuntimeError):
    """El sistema no tiene solución (la pieza no está sujeta) o el gradiente conjugado no llega."""


class Modelo:
    """La malla con sus nodos cuadráticos y su matriz de rigidez."""

    def __init__(self, puntos, tetraedros, young: float, poisson: float):
        from skfem import Basis, ElementTetP2, MeshTet
        # sort_t=False: el orden de los vértices de cada tetraedro es el que llega
        self.m = MeshTet(np.asarray(puntos, dtype=float).T.copy(), np.asarray(tetraedros, dtype=np.int64).T.copy())
        self.base = Basis(self.m, ElementTetP2())
        self.young, self.poisson = float(young), float(poisson)
        self.nv = self.m.p.shape[1]
        self.n = self.base.N
        self.x = self.base.doflocs.T                              # n × 3
        self.nodo_vertice = self.base.nodal_dofs[0]
        self.nodo_arista = self.base.edge_dofs[0]
        self.volumenes = np.abs(np.linalg.det(self._jacobianos())) / 6
        self._K = None

    def _jacobianos(self):
        p = self.m.p.T[self.m.t.T]                                 # ne × 4 × 3
        return p[:, 1:] - p[:, :1]

    @property
    def lame(self) -> tuple:
        e, v = self.young, self.poisson
        return e * v / ((1 + v) * (1 - 2 * v)), e / (2 * (1 + v))

    @property
    def K(self):
        """La rigidez (BSR de 3 × 3). K[a, b] = λ·∫∂ₐv·∂ᵦu + μ·∫∂ᵦv·∂ₐu + δ·μ·∫∇v·∇u."""
        if self._K is None:
            from skfem import BilinearForm
            lam, mu = self.lame
            G, sitio = {}, None
            for a in range(3):
                for b in range(3):
                    c = BilinearForm(lambda u, v, w, a=a, b=b: v.grad[a] * u.grad[b]).coo_data(self.base)
                    if sitio is None:                               # el mismo patrón para los nueve bloques
                        clave = c.indices[0].astype(np.int64) * self.n + c.indices[1]
                        unicas, sitio = np.unique(clave, return_inverse=True)
                    G[a, b] = np.bincount(sitio, weights=c.data, minlength=len(unicas))
            datos = np.empty((len(unicas), 3, 3))
            escalar = mu * (G[0, 0] + G[1, 1] + G[2, 2])
            for a in range(3):
                for b in range(3):
                    datos[:, a, b] = lam * G[a, b] + mu * G[b, a] + (escalar if a == b else 0.0)
            filas = np.r_[0, np.cumsum(np.bincount(unicas // self.n, minlength=self.n))]
            self._K = sp.bsr_matrix((datos, unicas % self.n, filas), shape=(3 * self.n, 3 * self.n))
        return self._K

    # -- nodos ---------------------------------------------------------------------------------------------------
    def nodos_de_caras(self, caras) -> np.ndarray:
        """Los nodos (vértices y puntos medios) de esas caras de la malla (índices de `m.facets`)."""
        caras = np.asarray(caras, dtype=np.int64)
        v = self.nodo_vertice[np.unique(self.m.facets[:, caras])]
        aristas = self._aristas_de(np.sort(self.m.facets[:, caras], axis=0))
        return np.unique(np.r_[v, self.nodo_arista[aristas]])

    def nodos_de_tetraedros(self, cuales) -> np.ndarray:
        return np.unique(self.base.element_dofs[:, np.asarray(cuales, dtype=np.int64)])

    def _aristas_de(self, caras) -> np.ndarray:
        """Índices de las aristas de unas caras (3 × n vértices, en orden)."""
        e = np.sort(self.m.edges, axis=0)
        clave = e[0].astype(np.int64) * self.nv + e[1]
        orden = np.argsort(clave)
        pedidas = np.r_[caras[0] * self.nv + caras[1], caras[0] * self.nv + caras[2], caras[1] * self.nv + caras[2]]
        return np.unique(orden[np.searchsorted(clave[orden], np.unique(pedidas))])

    # -- fuerzas -------------------------------------------------------------------------------------------------
    def peso(self, fuerza) -> np.ndarray:
        """`fuerza` (N) repartida por igual en todo el volumen: fuerzas en los nodos."""
        return self.volumen(np.arange(self.m.t.shape[1]), fuerza)

    def volumen(self, cuales, fuerza) -> np.ndarray:
        """`fuerza` (N) repartida por igual en el volumen de esos tetraedros (P2: −V/20 en cada vértice y V/5 en cada
        punto medio)."""
        cuales = np.asarray(cuales, dtype=np.int64)
        v = self.volumenes[cuales]
        d = self.base.element_dofs[:, cuales]
        pesos = np.where(np.arange(10)[:, None] < 4, -1 / 20, 1 / 5) * v / v.sum()
        escalar = np.bincount(d.ravel(), weights=pesos.ravel(), minlength=self.n)
        return np.outer(escalar, np.asarray(fuerza, dtype=float)).ravel()

    def resultante(self, f, punto) -> tuple:
        """(fuerza N, momento N·mm respecto a `punto`) de unas fuerzas en los nodos."""
        f = np.asarray(f, dtype=float).reshape(-1, 3)
        return f.sum(axis=0), np.cross(self.x - np.asarray(punto, dtype=float), f).sum(axis=0)

    def repartir(self, nodos, fuerza, momento, punto) -> np.ndarray:
        """Fuerzas en esos nodos con resultante (`fuerza`, `momento` en N·mm respecto a `punto`): fᵢ = A + B × rᵢ."""
        nodos = np.asarray(nodos, dtype=np.int64)
        r = self.x[nodos] - np.asarray(punto, dtype=float)
        S = _cruz(r)                                                # S·b = r × b
        n = len(nodos)
        M = np.zeros((6, 6))
        # f = A − r × B → ΣF = n·A − Σr × B; ΣM = Σr × A − Σ r × (r × B)
        M[:3, :3] = n * np.eye(3)
        M[:3, 3:] = -S.sum(axis=0)
        M[3:, :3] = S.sum(axis=0)
        M[3:, 3:] = -np.einsum("nij,njk->ik", S, S)
        ab = np.linalg.lstsq(M, np.r_[np.asarray(fuerza, dtype=float), np.asarray(momento, dtype=float)], rcond=1e-12)[0]
        f = np.zeros((self.n, 3))
        f[nodos] = ab[:3] - np.cross(r, ab[3:])
        F, Mo = self.resultante(f.ravel(), punto)
        error = np.linalg.norm(F - fuerza) + np.linalg.norm(Mo - momento) / max(1.0, float(np.abs(r).max()))
        if error > 1e-6 * (np.linalg.norm(fuerza) + np.linalg.norm(momento) / max(1.0, float(np.abs(r).max()))) + 1e-12:
            raise NoSeResuelve("una carga no se puede repartir en su zona (sus nodos están en línea)")
        return f.ravel()


def _cruz(r) -> np.ndarray:
    """[r]× de cada fila."""
    r = np.atleast_2d(r)
    S = np.zeros((len(r), 3, 3))
    S[:, 0, 1], S[:, 0, 2] = -r[:, 2], r[:, 1]
    S[:, 1, 0], S[:, 1, 2] = r[:, 2], -r[:, 0]
    S[:, 2, 0], S[:, 2, 1] = -r[:, 1], r[:, 0]
    return S


@dataclass
class Giro:
    """Nodos de un rígido que además giran libres alrededor de un eje."""
    nodos: np.ndarray
    punto: np.ndarray
    eje: np.ndarray                # unitario


@dataclass
class Rigido:
    nodos: np.ndarray              # todos los suyos, también los de sus giros
    punto: np.ndarray
    sujeto: bool
    giros: list = field(default_factory=list)


def _union(modelo: Modelo, rigidos: list) -> tuple:
    """(T, libres): u = T·q, con q = los nodos libres (3 cada uno) y, detrás, las incógnitas de los rígidos."""
    n = modelo.n
    atado = np.zeros(n, dtype=bool)
    for r in rigidos:
        if atado[r.nodos].any():
            raise NoSeResuelve("dos zonas rígidas comparten nodos")
        atado[r.nodos] = True
    libres = np.nonzero(~atado)[0]
    filas, cols, vals = [], [], []
    nl = len(libres)
    filas.append((3 * libres[:, None] + np.arange(3)).ravel())
    cols.append(np.arange(3 * nl))
    vals.append(np.ones(3 * nl))
    q = 3 * nl

    def bloque(nodos, matrices):                                    # matrices: nodos × 3 × k
        nonlocal q
        k = matrices.shape[2]
        f = np.broadcast_to((3 * nodos[:, None, None] + np.arange(3)[None, :, None]), matrices.shape)
        c = np.broadcast_to(q + np.arange(k)[None, None, :], matrices.shape)
        filas.append(f.ravel())
        cols.append(c.ravel())
        vals.append(matrices.ravel())
        q += k
    for r in rigidos:
        x = modelo.x[r.nodos] - r.punto
        largo = max(1.0, float(np.abs(x).max()))                    # giros en mm de arco: todas las incógnitas en mm
        if not r.sujeto:
            bloque(r.nodos, np.concatenate([np.broadcast_to(np.eye(3), (len(x), 3, 3)), -_cruz(x) / largo], axis=2))
        for g in r.giros:
            brazo = np.cross(g.eje, modelo.x[g.nodos] - g.punto)
            bloque(g.nodos, (brazo / largo)[:, :, None])
    T = sp.csr_matrix((np.concatenate(vals), (np.concatenate(filas), np.concatenate(cols))), shape=(3 * n, q))
    T.eliminate_zeros()
    return T, libres


@dataclass
class Solucion:
    u: np.ndarray                  # 3·n, mm
    reaccion: np.ndarray           # 3·n, N: lo que hacen los rígidos sujetos sobre la pieza
    iteraciones: int
    residuo: float


def resolver(modelo: Modelo, f: np.ndarray, rigidos: list, *, avisa=None) -> Solucion:
    """K·u = f con las partes rígidas. `f`: fuerzas en los nodos (las de un rígido suelto, en los suyos)."""
    if not any(r.sujeto for r in rigidos):
        raise NoSeResuelve("la pieza no está sujeta por ningún sitio")
    K = modelo.K
    T, libres = _union(modelo, rigidos)
    A = (T.T @ (K @ T)).tocsr()
    b = T.T @ f
    n_rig = A.shape[0] - 3 * len(libres)
    P = _prolongacion(modelo, T, libres, n_rig)
    M = _DosNiveles(A, P)
    cuenta = [0]
    x, info = spl.cg(A, b, M=spl.LinearOperator(A.shape, M.aplicar), rtol=RESIDUO, maxiter=ITERACIONES_MAX,
                     callback=lambda _x: cuenta.__setitem__(0, cuenta[0] + 1))
    norma = float(np.linalg.norm(b))
    residuo = float(np.linalg.norm(A @ x - b)) / norma if norma > 0 else 0.0
    if info != 0 or not np.isfinite(x).all() or residuo > 100 * RESIDUO:
        raise NoSeResuelve(f"el cálculo no converge (residuo {residuo:.1e} tras {cuenta[0]} vueltas)")
    u = T @ x
    r = K @ u - f
    atados = np.zeros(modelo.n, dtype=bool)
    for k in rigidos:
        if k.sujeto:
            atados[k.nodos] = True
    r = np.where(np.repeat(atados, 3), r, 0.0)
    return Solucion(u, r, cuenta[0], residuo)


def _prolongacion(modelo: Modelo, T, libres, n_rig: int):
    """De las incógnitas de los tetraedros lineales (los vértices libres y los mismos rígidos) a las de los
    cuadráticos."""
    nv = modelo.nv
    e = modelo.m.edges
    fila = np.r_[modelo.nodo_vertice, modelo.nodo_arista, modelo.nodo_arista]
    col = np.r_[np.arange(nv), e[0], e[1]]
    val = np.r_[np.ones(nv), np.full(2 * e.shape[1], 0.5)]
    P1 = sp.kron(sp.csr_matrix((val, (fila, col)), shape=(modelo.n, nv)), sp.identity(3), format="csr")
    # T restringida a los vértices: sus filas, y las columnas que usan (vértices libres y rígidos)
    filas_v = (3 * modelo.nodo_vertice[:, None] + np.arange(3)).ravel()
    Tv = T[filas_v]
    libre_es_vertice = np.zeros(modelo.n, dtype=bool)
    libre_es_vertice[modelo.nodo_vertice] = True
    usa = np.nonzero(libre_es_vertice[libres])[0]
    columnas = np.r_[(3 * usa[:, None] + np.arange(3)).ravel(), 3 * len(libres) + np.arange(n_rig)]
    Tc = Tv[:, columnas]
    lleno = P1 @ Tc                                                 # 3·n × gruesas
    arriba = lleno.tocsr()[(3 * libres[:, None] + np.arange(3)).ravel()]
    nc = len(columnas)
    abajo = sp.csr_matrix((np.ones(n_rig), (np.arange(n_rig), nc - n_rig + np.arange(n_rig))), shape=(n_rig, nc))
    return sp.vstack([arriba, abajo], format="csr")


class _DosNiveles:
    def __init__(self, A, P):
        self.A, self.P, self.Pt = A, P, P.T.tocsr()
        Ac = (self.Pt @ (A @ P)).tocsc()
        Ac = ((Ac + Ac.T) * 0.5).tocsc()
        try:
            self.lu = spl.splu(Ac, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        except RuntimeError as e:
            raise NoSeResuelve("la pieza no está bien sujeta: el sistema es singular") from e
        self.d = 1.0 / A.diagonal()
        self.lmax = 1.1 * self._lambda()

    def _lambda(self) -> float:
        x = np.random.default_rng(0).standard_normal(self.A.shape[0])
        lam = 1.0
        for _ in range(15):
            x /= np.linalg.norm(x)
            y = self.d * (self.A @ x)
            lam = float(x @ y) if x @ y > 0 else float(np.linalg.norm(y))
            x = y
        return max(lam, float(np.linalg.norm(self.d * (self.A @ (x / np.linalg.norm(x))))))

    def _suaviza(self, r):
        """Chebyshev sobre D⁻¹·A entre λmáx/8 y λmáx, desde cero."""
        b, a = self.lmax, self.lmax / PROPORCION_CHEBYSHEV
        centro, radio = (b + a) / 2, (b - a) / 2
        sigma = centro / radio
        rho = 1 / sigma
        p = self.d * r / centro
        x = p.copy()
        res = r - self.A @ p
        for _ in range(GRADO_CHEBYSHEV - 1):
            rho2 = 1 / (2 * sigma - rho)
            p = rho2 * rho * p + 2 * rho2 / radio * (self.d * res)
            x += p
            res = res - self.A @ p
            rho = rho2
        return x, res

    def aplicar(self, r):
        r = np.asarray(r).ravel()
        x, res = self._suaviza(r)
        x = x + self.P @ self.lu.solve(self.Pt @ res)
        y, _ = self._suaviza(r - self.A @ x)
        return x + y


# ------------------------------------------------------------------------------------------------------------------
# Tensiones
# ------------------------------------------------------------------------------------------------------------------
def tensiones(modelo: Modelo, u: np.ndarray) -> np.ndarray:
    """La tensión (MPa) en los cuatro vértices de cada tetraedro: ne × 4 × 3 × 3. En un tetraedro cuadrático la
    tensión es lineal: con esos cuatro valores está entera."""
    J = modelo._jacobianos()                                        # ne × 3 × 3: filas = aristas desde el vértice 0
    iJ = np.linalg.inv(J)                                           # ∂ξ/∂x: gradientes de las baricéntricas 1..3
    g = np.concatenate([-iJ.sum(axis=2, keepdims=True), iJ], axis=2)     # ne × 3 × 4: ∇λₖ en columnas
    d = modelo.base.element_dofs.T                                  # ne × 10
    U = u.reshape(-1, 3)[d]                                         # ne × 10 × 3
    pares = _orden_aristas(modelo)
    lam, mu = modelo.lame
    out = np.empty((len(d), 4, 3, 3))
    for v in range(4):
        # λ = e_v: ∂N/∂λₖ de los vértices = (4λₖ − 1)·δ; de la arista (i, j) = 4λⱼ en i y 4λᵢ en j
        dN = np.zeros((10, 4))
        for k in range(4):
            dN[k, k] = 3.0 if k == v else -1.0
        for a, (i, j) in enumerate(pares):
            dN[4 + a, i] += 4.0 if j == v else 0.0
            dN[4 + a, j] += 4.0 if i == v else 0.0
        grad = np.einsum("nka,ab,ncb->nkc", np.swapaxes(U, 1, 2), dN, g)       # ∂u_k/∂x_c
        eps = 0.5 * (grad + np.swapaxes(grad, 1, 2))
        s = 2 * mu * eps
        tr = np.trace(eps, axis1=1, axis2=2)
        for k in range(3):
            s[:, k, k] += lam * tr
        out[:, v] = s
    return out


def _orden_aristas(modelo: Modelo) -> list:
    """Los pares de vértices locales de los seis nodos de arista de cada tetraedro, en el orden de `element_dofs`."""
    t = modelo.m.t[:, 0]
    d = modelo.base.element_dofs[:, 0]
    x = modelo.x
    p = modelo.m.p.T
    pares = []
    for k in range(4, 10):
        for i in range(4):
            for j in range(i + 1, 4):
                if np.allclose(x[d[k]], (p[t[i]] + p[t[j]]) / 2, atol=1e-9 * (1 + np.abs(p).max())):
                    pares.append((i, j))
    if len(pares) != 6:
        raise RuntimeError("no se reconoce el orden de las aristas de scikit-fem")
    return pares


def von_mises(s: np.ndarray) -> np.ndarray:
    """De tensiones … × 3 × 3."""
    a = (s[..., 0, 0] - s[..., 1, 1]) ** 2 + (s[..., 1, 1] - s[..., 2, 2]) ** 2 + (s[..., 2, 2] - s[..., 0, 0]) ** 2
    b = s[..., 0, 1] ** 2 + s[..., 1, 2] ** 2 + s[..., 2, 0] ** 2
    return np.sqrt(0.5 * a + 3 * b)


def en_vertices(modelo: Modelo, s: np.ndarray) -> np.ndarray:
    """La media de la tensión en cada vértice (nv × 3 × 3), pesada con el volumen de cada tetraedro que llega a él."""
    t = modelo.m.t.T.ravel()
    w = np.repeat(modelo.volumenes, 4)
    total = np.bincount(t, weights=w, minlength=modelo.nv)
    out = np.empty((modelo.nv, 3, 3))
    for i in range(3):
        for j in range(3):
            out[:, i, j] = np.bincount(t, weights=w * s[:, :, i, j].ravel(), minlength=modelo.nv) / total
    return out
