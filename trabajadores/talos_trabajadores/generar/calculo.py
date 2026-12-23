"""El cálculo de un planteo (`caso.Planteo`): la malla, las zonas de los tornillos, las fuerzas en los nodos, la solución y
lo que se comprueba en CADA cálculo:

- la malla ocupa lo mismo que la pieza;
- lo que hacen los apoyos es igual y contrario a todo lo que empuja (fuerza y momento);
- dos mallas, la segunda más fina: cuánto cambian la tensión máxima y lo que se mueve. Si cambian demasiado, se dice.

Hay dos sitios donde la tensión no es de fiar, porque sube con cada malla: junto a un tornillo o una carga (una zona que se
supone rígida acaba en un borde) y en las esquinas vivas hacia dentro (`esquinas.py`). Cada uno se da aparte, con su número, y
el máximo que se enseña es el del resto de la pieza. Cuánto se aparta sale de la pared que hay en ESE sitio, no de la de toda
la pieza (D-151): una lengüeta fina junto a un bloque no desaparece."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..puerta.comun import _fmt as _num
from . import elasticidad as EL
from . import mallador
from .caso import Cara, Grupo, Planteo
from .fallos import Fallo

POISSON = 0.35                     # supuesto: las fichas de los filamentos no lo dan
TETRAEDROS = 90_000                # los que se buscan como mucho en la malla fina
H_MIN, H_MAX = 0.25, 8.0           # mm
GRUESA = 1.6                       # la primera malla, tantas veces más gruesa
CONVERGE_PCT = 10.0                # si algo cambia más que esto entre las dos mallas, no converge
VOLUMEN_PCT = 1.0
EQUILIBRIO = 1e-5
CERCA_MIN = 1.0                    # mm: lo que se aparta como poco en cada sitio
# Cuántas veces puede pasar lo apartado al máximo que se enseña sin que haya que avisar arriba. Es lo que sube la tensión en
# el borde de un agujero redondo de una placa ancha a tracción (Kirsch): hasta ahí, lo normal junto a un tornillo. Por
# encima no lo explica el agujero: lo más cargado de la pieza está en lo que se ha apartado.
VECES_NORMAL = 3.0


@dataclass
class Resultado:
    modelo: EL.Modelo
    u: np.ndarray                  # n × 3, mm
    von_mises: np.ndarray          # por vértice, MPa
    cerca: np.ndarray              # por vértice: junto a un tornillo o una carga
    viva: np.ndarray               # por vértice: junto a una esquina viva (y no a un tornillo)
    zonas: list                    # [(nombre, gira, por vértice)] de los apoyos
    maximo: float                  # MPa, en el resto
    pico: float                    # MPa, junto a un tornillo o una carga
    esquina: float | None          # MPa, en las esquinas vivas
    donde: np.ndarray
    movimiento: float              # mm
    fuerza: np.ndarray             # N, de los apoyos
    momento: np.ndarray            # N·mm, respecto al punto de la sujeción
    error_equilibrio: float
    tensiones: np.ndarray
    h: float


@dataclass
class Final:
    fina: Resultado
    gruesa: Resultado
    cambio_pct: float              # de la tensión máxima, de la malla gruesa a la fina
    cambio_esquina_pct: float | None
    cambio_movimiento_pct: float
    converge: bool
    seccion: dict | None           # la de `aguanta` en la malla fina; None si no la hay o es donde entra una carga


def lo_apartado(r: Resultado) -> tuple | None:
    """(MPa, dónde, cuántas veces el máximo) de lo más alto que se ha apartado, si pasa de VECES_NORMAL; None si no."""
    alto, donde = max((r.pico, "junto a tornillos y cargas"), (r.esquina or 0.0, "en las esquinas vivas"))
    if alto <= VECES_NORMAL * r.maximo:
        return None
    return alto, donde, alto / r.maximo if r.maximo > 0 else float("inf")


def margen(pared: float) -> float:
    """Hasta dónde llega lo «cercano» en un sitio con esa pared: la mitad, 1 mm como poco."""
    return max(CERCA_MIN, pared / 2)


def margen_tornillo(x) -> float:
    """El de un tornillo: el radio de su cabeza. Lo que ahí no es de fiar es tomar rígido lo que pisa, y eso se nota hasta
    una distancia como su tamaño, atraviese 2 mm o 30."""
    return max(CERCA_MIN, x.radio)


def margenes(p: Planteo) -> tuple:
    """(el menor, el mayor) de los sitios de la pieza, mm."""
    m = [margen_tornillo(x) for x in _tornillos(p)] + [margen(_pared_de(p, q)) for q in p.puntos]
    m += [margen(p.grosor)] if isinstance(p.sujecion, Cara) else []
    m += [margen(float(f(p.paredes))) for f in (np.min, np.max)] if len(p.esquinas) else []
    return min(m), max(m)


def calcular(p: Planteo, paso: Path, exe: str, carpeta: Path, young: float, poisson: float, fase) -> Final:
    (carpeta / "pieza.step").write_bytes(Path(paso).read_bytes())
    h = float(np.clip(max(p.grosor / 3, (8.5 * p.volumen / TETRAEDROS) ** (1 / 3)), H_MIN, H_MAX))
    fase("meshing")
    x, t, _ = mallador.mallar(exe, carpeta, GRUESA * h, _finas(p, GRUESA), "gruesa")
    fase("solving")
    gruesa = resolver(p, x, t, young, poisson, GRUESA * h)
    fase("meshing finer")
    x, t, hecha = mallador.mallar(exe, carpeta, h, _finas(p, 1.0), "fina")
    if len(t) < 1.3 * len(gruesa.modelo.volumenes):
        raise Fallo("demasiado_detalle", "The part has too much fine detail: there is no room for two meshes to "
                                         "compare.")
    fase("solving finer")
    fina = resolver(p, x, t, young, poisson, hecha)
    def cambio(a, b):
        return 100 * abs(a - b) / b if b > 0 else 0.0
    tension = cambio(gruesa.maximo, fina.maximo)
    esquina = cambio(gruesa.esquina, fina.esquina) if fina.esquina is not None and gruesa.esquina is not None else None
    seccion = None
    if p.seccion is not None and not any(abs((p.seccion["punto"] - q.punto) @ q.hacia) <= 2 * _medio(p, q)
                                         for q in p.puntos):
        seccion = en_seccion(fina, p.seccion["punto"], p.seccion["normal"])
    movimiento = cambio(gruesa.movimiento, fina.movimiento)
    return Final(fina, gruesa, tension, esquina, movimiento, max(tension, movimiento) <= CONVERGE_PCT, seccion)


def _tornillos(p: Planteo) -> list:
    return [x for g in ([p.sujecion] if isinstance(p.sujecion, Grupo) else []) + p.empujan for x in g.tornillos]


def _finas(p: Planteo, veces: float) -> list:
    """Alrededor de cada tornillo, un tercio del radio de su cabeza."""
    return [mallador.Fina(x.punto + x.eje * (x.desde + x.hasta) / 2, x.eje, (x.hasta - x.desde) / 2 + 0.5, 1.5 * x.radio,
                          veces * x.radio / 3) for x in _tornillos(p)]


class _Zonas:
    """Las caras del contorno de la malla."""

    def __init__(self, m: EL.Modelo):
        self.m = m
        self.caras = m.m.boundary_facets()
        p = m.m.p[:, m.m.facets[:, self.caras]]                     # 3 × 3 vértices × caras
        self.centros = p.mean(axis=1).T
        n = np.cross((p[:, 1] - p[:, 0]).T, (p[:, 2] - p[:, 0]).T)
        self.normales = n / np.linalg.norm(n, axis=1, keepdims=True)

    def tornillo(self, x) -> np.ndarray:
        r = self.centros - x.punto
        z = r @ x.eje
        lejos = np.linalg.norm(r - z[:, None] * x.eje, axis=1)
        cuales = self.caras[(lejos <= x.radio) & (z >= x.desde - 0.1) & (z <= x.hasta + 0.1)]
        if not len(cuales):
            raise Fallo("tornillos_fuera", f"The screw {x.id} does not touch the part in its mesh.")
        return self.m.nodos_de_caras(cuales)

    def cara(self, c: Cara) -> np.ndarray:
        en = np.abs((self.centros - c.punto) @ c.normal) < 1e-3
        cuales = self.caras[en & (np.abs(self.normales @ c.normal) > 0.999)]
        if not len(cuales):
            raise Fallo("base_sin_sujecion", "The face that holds the base is not in the mesh.")
        return self.m.nodos_de_caras(cuales)


def resolver(p: Planteo, x, t, young: float, poisson: float, h: float) -> Resultado:
    m = EL.Modelo(x, t, young, poisson)
    falta = 100 * (m.volumenes.sum() / p.volumen - 1)
    if abs(falta) > VOLUMEN_PCT:
        raise Fallo("malla_mala", f"The mesh takes up {_num(round(abs(falta), 1))}% "
                                  f"{'less' if falta < 0 else 'more'} than {p.pieza}, and {_num(VOLUMEN_PCT)}% is "
                                  "allowed. It happens with solid round parts (bars, balls): the mesh gives them "
                                  "flat sides. TALOS cannot calculate them yet; it is not a fault of the part.")
    zonas = _Zonas(m)
    usados = np.zeros(m.n, dtype=bool)
    cercanos = []                  # (nodos, hasta dónde) de las zonas y de las cargas
    f = m.peso(p.peso) if np.linalg.norm(p.peso) > 0 else np.zeros(3 * m.n)
    apoyos, rigidos = [], []

    def nodos_de(g: Grupo, cuales: list) -> np.ndarray:
        n = np.unique(np.concatenate([zonas.tornillo(y) for y in cuales]))
        n = n[~usados[n]]                                           # dos zonas que se tocan: manda la primera
        if len(n) < 3:
            raise Fallo("tornillos_juntos", f"The screws that join {p.pieza} and {g.nombre} take the place of others.")
        usados[n] = True
        cercanos.extend((zonas.tornillo(y), margen_tornillo(y)) for y in cuales)
        return n

    s = p.sujecion
    if isinstance(s, Grupo):
        libres = {y.id for y in s.libres}
        fijos = [y for y in s.tornillos if y.id not in libres]
        a = nodos_de(s, fijos) if fijos else np.empty(0, dtype=np.int64)
        b = nodos_de(s, s.libres) if s.libres else np.empty(0, dtype=np.int64)
        giros = [EL.Giro(b, s.punto_eje, s.eje)] if len(b) else []
        rigidos.append(EL.Rigido(np.r_[a, b], s.punto, True, giros))
        apoyos += [(s.nombre, False, a)] if len(a) else []
        apoyos += [(s.nombre, True, b)] if len(b) else []
        punto = s.punto
    else:
        a = zonas.cara(s)
        usados[a] = True
        cercanos.append((a, margen(p.grosor)))
        rigidos.append(EL.Rigido(a, s.punto, True))
        apoyos.append(("the face", False, a))
        punto = s.punto
    for g in p.empujan:
        fijos = [y for y in g.tornillos if y.id not in {z.id for z in g.libres}]
        a = nodos_de(g, fijos) if fijos else np.empty(0, dtype=np.int64)
        b = nodos_de(g, g.libres) if g.libres else np.empty(0, dtype=np.int64)
        rigidos.append(EL.Rigido(np.r_[a, b], g.punto, False, [EL.Giro(b, g.punto_eje, g.eje)] if len(b) else []))
        f = f + m.repartir(a if len(a) >= 3 else np.r_[a, b], g.fuerza, g.momento, g.punto)
    for q in p.puntos:
        cuales = _rodaja(m, q, _medio(p, q), max(2.0, _pared_de(p, q)))
        nodos = m.nodos_de_tetraedros(cuales)
        fv = m.volumen(cuales, q.fuerza) if np.linalg.norm(q.fuerza) > 0 else np.zeros(3 * m.n)
        _, mv = m.resultante(fv, q.punto)
        f = f + fv + m.repartir(nodos, np.zeros(3), q.momento - mv, q.punto)
        cercanos.append((nodos, margen(_pared_de(p, q))))
    try:
        sol = EL.resolver(m, f, rigidos)
    except EL.NoSeResuelve as e:
        raise Fallo("no_se_resuelve", f"{p.pieza} cannot be calculated: {e}.") from None
    Fa, Ma = m.resultante(f, punto)
    Fr, Mr = m.resultante(sol.reaccion, punto)
    tam = float(np.ptp(m.m.p, axis=1).max())
    escala = max(np.abs(f).sum(), 1e-12)
    error = (np.linalg.norm(Fa + Fr) + np.linalg.norm(Ma + Mr) / tam) / escala
    if error > EQUILIBRIO:
        raise Fallo("no_cuadra", "What the supports do does not balance the loads: the calculation is not valid.")
    s_ = EL.tensiones(m, sol.u)
    vm = EL.von_mises(EL.en_vertices(m, s_))
    u = sol.u.reshape(-1, 3)
    cerca = np.zeros(len(vm), dtype=bool)
    for nodos, hasta in cercanos:
        cerca |= _cerca(m, m.x[nodos], hasta)
    viva = np.zeros(len(vm), dtype=bool)
    hasta = np.array([margen(x) for x in p.paredes])
    for x in np.unique(hasta):
        viva |= _cerca(m, p.esquinas[hasta == x], x)
    viva &= ~cerca
    if (cerca | viva).all():       # nada lejos de todo: se enseña el máximo de las esquinas, que no convergerá
        viva[:] = False
    if cerca.all():
        raise Fallo("pieza_pequena", "The part is so short that everything is next to a screw: the stress there "
                                     "cannot be trusted.")
    resto = np.where(cerca | viva, -1.0, vm)
    k = int(resto.argmax())
    return Resultado(m, u, vm, cerca, viva, [(n, g, _en_vertices(m, a)) for n, g, a in apoyos], float(vm[k]),
                     float(vm[cerca].max()) if cerca.any() else 0.0, float(vm[viva].max()) if viva.any() else None, m.m.p[:, k].copy(),
                     float(np.linalg.norm(u, axis=1).max()), Fr, Mr, float(error), s_, h)


def _en_vertices(m: EL.Modelo, nodos) -> np.ndarray:
    x = np.zeros(m.n, dtype=bool)
    x[nodos] = True
    return x[m.nodo_vertice]


def _cerca(m: EL.Modelo, puntos, distancia: float) -> np.ndarray:
    from scipy.spatial import cKDTree
    d, _ = cKDTree(puntos).query(m.m.p.T, distance_upper_bound=distancia)
    return np.isfinite(d)


def _componentes(m: EL.Modelo, cuales: np.ndarray) -> np.ndarray:
    """A qué trozo conexo (por caras) pertenece cada uno de esos tetraedros."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components
    sitio = np.full(m.m.t.shape[1], -1, dtype=np.int64)
    sitio[cuales] = np.arange(len(cuales))
    a, b = m.m.f2t
    v = b >= 0
    a, b = sitio[a[v]], sitio[b[v]]
    v = (a >= 0) & (b >= 0)
    g = sp.coo_matrix((np.ones(v.sum()), (a[v], b[v])), shape=(len(cuales), len(cuales)))
    return connected_components(g, directed=False)[1]


def _pared_de(p: Planteo, q) -> float:
    """La pared de la pieza donde entra la carga, mm; la de toda la pieza si el planteo no la trae."""
    return p.grosor if q.pared is None else q.pared


def _medio(p: Planteo, q) -> float:
    """Medio ancho de la rodaja de pieza por la que entra una carga, mm."""
    return max(2.0, _pared_de(p, q) / 2)


def _rodaja(m: EL.Modelo, q, medio: float, junto: float) -> np.ndarray:
    """Los tetraedros de la sección de la pieza a la altura de la carga (±`medio` mm): los del trozo que la tiene más cerca y
    los de los que la tienen igual de cerca (a menos de `junto` mm más: el punto está en el aire, entre dos brazos)."""
    c = m.m.p[:, m.m.t].mean(axis=1).T - q.punto
    for veces in (1, 2, 4):
        cuales = np.nonzero(np.abs(c @ q.hacia) <= veces * medio)[0]
        if len(cuales) >= 4:
            grupo = _componentes(m, cuales)
            lejos = np.full(grupo.max() + 1, np.inf)
            np.minimum.at(lejos, grupo, np.linalg.norm(c[cuales], axis=1))
            return cuales[(lejos <= lejos.min() + junto)[grupo]]
    raise Fallo("carga_fuera", f"The load {q.nombre} is outside the part.")


def en_seccion(r: Resultado, punto, normal) -> dict | None:
    """Lo que pasa por el corte de la pieza con un plano, por ramas: área, fuerza y momento (integrando la tensión), la
    tensión más alta en un punto (a lo largo de la normal y de von Mises) y la que da la fórmula N/A ± M·c/I con esas
    fuerzas, sin la torsión."""
    m, n = r.modelo, np.asarray(normal, dtype=float)
    d = (m.m.p.T - punto) @ n
    d = np.where(np.abs(d) < 1e-9, 1e-9, d)                        # un vértice en el plano: a un lado
    dt = d[m.m.t.T]
    cuales = np.nonzero((dt.min(axis=1) < 0) & (dt.max(axis=1) > 0))[0]
    if not len(cuales):
        return None
    ramas = _componentes(m, cuales)
    out = []
    for k in range(ramas.max() + 1):
        trozos, tens = [], []
        for e in cuales[ramas == k]:
            v, s, de = m.m.p.T[m.m.t[:, e]], r.tensiones[e], d[m.m.t[:, e]]
            abajo, arriba = np.nonzero(de < 0)[0], np.nonzero(de > 0)[0]
            pares = [(i, j) for i in abajo for j in arriba]
            if len(pares) == 4:                                     # cuadrilátero: en orden alrededor
                (i0, i1), (j0, j1) = abajo, arriba
                pares = [(i0, j0), (i0, j1), (i1, j1), (i1, j0)]
            w = [de[i] / (de[i] - de[j]) for i, j in pares]
            pp = np.array([v[i] + a * (v[j] - v[i]) for a, (i, j) in zip(w, pares)])
            ss = np.array([s[i] + a * (s[j] - s[i]) for a, (i, j) in zip(w, pares)])
            for a in range(1, len(pares) - 1):
                trozos.append(pp[[0, a, a + 1]])
                tens.append(ss[[0, a, a + 1]])
        P, S = np.array(trozos), np.array(tens)
        areas = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) / 2
        A = areas.sum()
        c = (areas[:, None] * P.mean(axis=1)).sum(axis=0) / A
        # medios de los lados: exactos para lo cuadrático
        Pm = (P + np.roll(P, -1, axis=1)) / 2 - c
        Tm = ((S + np.roll(S, -1, axis=1)) / 2) @ n                  # tracción, MPa
        w = np.repeat(areas / 3, 3)
        Pm, Tm = Pm.reshape(-1, 3), Tm.reshape(-1, 3)
        F = (w[:, None] * Tm).sum(axis=0)
        M = (w[:, None] * np.cross(Pm, Tm)).sum(axis=0)
        # σ = N/A + a·r, con a en el plano: ∫ r rᵀ dA · a = ∫ σ r dA
        inercia = (w[:, None, None] * Pm[:, :, None] * Pm[:, None, :]).sum(axis=0)
        a = np.linalg.pinv(inercia, rcond=1e-9) @ np.cross(n, M)
        vert = P.reshape(-1, 3) - c
        lineal = F @ n / A + vert @ a
        normal_en = np.einsum("i,nij,j->n", n, S.reshape(-1, 3, 3), n)
        out.append({"area_mm2": float(A), "centro": c, "fuerza_n": F, "momento_nmm": M,
                    "sigma_formula_mpa": float(np.abs(lineal).max()), "sigma_max_mpa": float(np.abs(normal_en).max()),
                    "von_mises_max_mpa": float(EL.von_mises(S).max()), "torsion_nmm": float(M @ n),
                    "donde": P.reshape(-1, 3)[int(np.abs(normal_en).argmax())]})
    return {"ramas": sorted(out, key=lambda y: -y["sigma_formula_mpa"])}
