"""Los dos lados de un hueco (una ventana, un agujero grande) como un marco plano (encargo C12, D-170).

La sección compuesta supone que los dos lados trabajan juntos como una sección plana. Entre lados rectos casi es verdad;
si se abren y se vuelven a juntar, cada uno flexa por su cuenta y la tensión puede ser veinte veces mayor. Aquí los dos
lados son dos vigas empotradas en el material de los dos extremos del hueco. Lo que una pasa a la otra (una fuerza a lo
largo del tramo, un cortante y un momento) sale de la mínima energía de flexión y de tracción (segundo teorema de
Castigliano). Contra un cálculo plano por elementos finitos queda siempre por encima: de +7 % en lados largos al doble en
lados cortos (D-170). Por eso es una cota: dice si hay duda, no cuánto aguanta.

Un agujero redondo no se mira así: tiene su fórmula (concentracion.py), que vale hasta d/W = 0,75 contrastada.

Unidades: mm, N, N·mm y MPa."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import geometria as GA
from . import hueco as HU
from . import secciones as SE

REDONDO_MAX = 0.75                 # la fórmula del agujero vale si no pasa de esto del ancho de la pieza

COS_MIN = 0.17                     # un lado a más de 80° de la recta entre cargas: la punta de un hueco redondo


def pendiente(s: np.ndarray, x: np.ndarray, ventana: float) -> np.ndarray:
    """dx/ds en cada estación, entre dos puntos a ± `ventana`/2 (las estaciones pueden estar a centésimas)."""
    a, b = np.clip(s - ventana / 2, s[0], s[-1]), np.clip(s + ventana / 2, s[0], s[-1])
    return (np.interp(b, s, x) - np.interp(a, s, x)) / np.maximum(b - a, 1e-9)


def marco(s, lados, n, m) -> tuple:
    """(la mayor tensión en MPa, la mayor pendiente) en cada estación de los dos lados. `s`: las estaciones, de menor a
    mayor. `lados`: por lado, (x, área, inercia, canto al borde) en cada una, cortados perpendicular al tramo; x, su
    centro a lo ancho. `n`, la fuerza a lo largo del tramo, y `m`, el momento respecto a x = 0, que llevan entre los dos
    en cada estación."""
    s, n, m = (np.asarray(v, dtype=float) for v in (s, n, m))
    lados = [[np.asarray(v, dtype=float) for v in x] for x in lados]
    if len(s) < 3 or s[-1] - s[0] < 1e-6:
        return np.zeros(len(s)), np.zeros(len(s))
    ds = np.gradient(s)
    z = s - s[0]
    areas = sum(x[1] for x in lados)
    uno, cero = np.ones_like(s), np.zeros_like(s)
    # Del lado k: fuerza P = parte de n ± c2 y momento respecto a x = 0, µ = parte de m ± (c0 + c1·z)
    filas, sueltas, guardo = [], [], []
    for k, (x, area, inercia, canto) in enumerate(lados):
        sg = 1.0 if k == 0 else -1.0
        parte = area / areas
        coseno = np.maximum(1 / np.sqrt(1 + pendiente(s, x, min(1.0, z[-1] / 4)) ** 2), COS_MIN)
        fuerza = (sg * np.stack([cero, cero, uno], axis=1), parte * n)
        momento = (sg * np.stack([uno, z, -x], axis=1), parte * (m - n * x))
        for (a, b), w in ((momento, np.sqrt(ds / inercia) / coseno ** 2), (fuerza, np.sqrt(ds / area))):
            filas.append(a * w[:, None])
            sueltas.append(b * w)
        guardo.append((fuerza, momento, area, inercia, canto, coseno))
    a, b = np.vstack(filas), np.concatenate(sueltas)
    escala = np.maximum(np.linalg.norm(a, axis=0), 1e-12)
    c = np.linalg.lstsq(a / escala, -b, rcond=1e-10)[0] / escala
    sigma = np.max([np.abs(f[0] @ c + f[1]) / area + np.abs(q[0] @ c + q[1]) * canto / inercia / coseno ** 2
                    for f, q, area, inercia, canto, coseno in guardo], axis=0)
    return sigma, np.max([np.sqrt(1 / x[5] ** 2 - 1) for x in guardo], axis=0)


@dataclass
class Hueco:
    """Un hueco que cruza la pieza a lo largo de varias estaciones, y sus dos lados."""
    cortes: list                       # junto.Corte, de menor a mayor s
    w: np.ndarray                      # la dirección a lo ancho (2D, en la base del plano)
    lados: list                        # [(x, área, inercia, canto)] de los dos lados, por estación


def huecos(cortes: list, malla) -> list:
    """Los huecos no redondos de las ramas de varias caras, seguidos de una estación a la siguiente."""
    grupos: dict = {}
    for c in cortes:
        if c.rama.ventana is not None and len(c.rama.caras) > 1:
            grupos.setdefault(id(c.rama.ventana), []).append(c)
    out = []
    for cs in grupos.values():
        props = [c.rama.props_caras() for c in cs]
        a, b = max(((p, q) for ps in props for i, p in enumerate(ps) for q in ps[i + 1:]),
                   key=lambda x: float(np.linalg.norm(x[0].centro - x[1].centro)))
        w = (b.centro - a.centro) / np.linalg.norm(b.centro - a.centro)
        vivos: list = []               # los huecos que siguen: [(desde, hasta) del último, [(corte, lados)]]
        hechos = []
        for c, ps in zip(cs, props):
            tiras = sorted(((float(p.centro @ w + (p.vertices @ w).min()), float(p.centro @ w + (p.vertices @ w).max()), p)
                            for p in ps), key=lambda x: x[0])
            siguen = []
            alto = tiras[0][1]
            for i in range(1, len(tiras)):
                if tiras[i][0] > alto + 1e-6:
                    v = next((v for v in vivos if v[0][0] < tiras[i][0] and v[0][1] > alto), None)
                    if v is None:
                        v = [None, []]
                        hechos.append(v)
                    else:
                        vivos.remove(v)
                    v[0] = (alto, tiras[i][0])
                    v[1].append((c, [_lado([x[2] for x in tiras[:i]], w), _lado([x[2] for x in tiras[i:]], w)], v[0]))
                    siguen.append(v)
                alto = max(alto, tiras[i][1])
            vivos = siguen
        for _, pasos in hechos:
            if len(pasos) >= 3 and not _redondo(malla, pasos, w):
                out.append(Hueco([x[0] for x in pasos], w, [tuple(np.array(v) for v in zip(*[x[1][k] for x in pasos]))
                                                            for k in (0, 1)]))
    return out


def _lado(ps: list, w) -> tuple:
    """(centro, área, inercia, canto) a lo ancho de las caras de un lado, juntas."""
    area = sum(p.area for p in ps)
    x = sum(float(p.centro @ w) * p.area for p in ps) / area
    inercia = sum(float(w @ p.j @ w) + p.area * (float(p.centro @ w) - x) ** 2 for p in ps)
    canto = max(float(np.abs(p.vertices @ w + float(p.centro @ w) - x).max()) for p in ps)
    return x, area, inercia, canto


def _redondo(malla, pasos: list, w) -> bool:
    """¿Es un agujero redondo que no pasa de REDONDO_MAX del ancho de la pieza? Se mira su anillo, en el corte que hacen el
    tramo y lo ancho: las secciones lo cortan a trozos, y torcidas si el tramo va un poco inclinado (encargo C13)."""
    from shapely.geometry import Point
    c, lados, (a, b) = pasos[len(pasos) // 2]
    n, w3 = c.n, w[0] * c.e1 + w[1] * c.e2
    v = c.centro - c.punto
    p = c.punto + (v - float(v @ w3) * w3) + (a + b) / 2 * w3
    o = Point(0.0, 0.0)
    anillo = next((h for g in GA.cortes(malla, p, np.cross(n, w3), n, w3, [0.0])[0] for h in g.interiors
                   if HU.dentro(h, o)), None)
    total = float(lados[1][0] + lados[1][3] - lados[0][0] + lados[0][3])
    return anillo is not None and HU.es_redondo(anillo) and float(np.ptp(np.asarray(anillo.coords)[:, 1])) <= REDONDO_MAX * total


def dudas(filas: list, los_huecos: list):
    """`doubt_mpa` y `tau_doubt_mpa` de cada sección que cruza un hueco no redondo: lo que le falta a la sección compuesta
    para llegar a la cota del marco. La flexión a lo fino de un lado torcido lo retuerce: `tau_doubt_mpa`."""
    suya = {id(f["cut"]): f for f in filas}
    for h in los_huecos:
        fs = [suya.get(id(c)) for c in h.cortes]
        cs = [(c, f) for c, f in zip(h.cortes, fs) if f is not None and f["sigma_mpa"] is not None]
        if len(cs) < 3 or len(cs) < len(h.cortes):
            continue
        props = [c.rama.calc_maciza().propiedades() for c, _ in cs]
        torsion = [c.rama.k_torsion_maciza or SE.k_torsion_maciza(c.rama.maciza) for c, _ in cs]
        s = np.array([c.altura for c, _ in cs])
        for q in range(max(len(f["solid"]["fields"]) for _, f in cs)):
            campos = [f["solid"]["fields"][min(q, len(f["solid"]["fields"]) - 1)] for _, f in cs]
            n = np.array([k[0] * p.area for k, p in zip(campos, props)])
            par = np.array([p.j @ k[1] for k, p in zip(campos, props)])            # ∫σ·r dA (N·mm)
            m = par @ h.w + n * np.array([float(p.centro @ h.w) for p in props])
            sigma, tangente = marco(s, h.lados, n, m)
            otra = np.array([-h.w[1], h.w[0]])
            for i, ((_, f), k, p) in enumerate(zip(cs, campos, props)):
                a_lo_ancho = abs(k[0]) + abs(float(k[1] @ h.w)) * float(np.abs(p.vertices @ h.w).max())
                escala = p.area / f["area_mm2"]
                sigue = max(0.0, float(sigma[i]) - a_lo_ancho - f.get("window_mpa", 0.0)) * escala
                retuerce = abs(float(par[i] @ otra)) * float(tangente[i]) / torsion[i] * escala
                if sigue > f.get("doubt_mpa", 0.0) or retuerce > f.get("tau_doubt_mpa", 0.0):
                    f["doubt_mpa"] = max(sigue, f.get("doubt_mpa", 0.0))
                    f["tau_doubt_mpa"] = max(retuerce, f.get("tau_doubt_mpa", 0.0))
                    f["doubt_about"] = "frame"
