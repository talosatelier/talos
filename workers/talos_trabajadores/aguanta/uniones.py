"""Las uniones por fórmula (encargo C6, 3.4): el reparto de la fuerza y el momento de una interfaz entre sus tornillos
(sólido rígido) y las comprobaciones de cada tornillo. Funciones puras: N, N·m y mm; lo geométrico (el tramo de cada
pieza, la distancia al borde) llega ya medido.

Reparto: F y M se llevan al centro c de las posiciones. Con el eje a de los tornillos: cortante directo F⊥/n más el del
par a lo largo de a, T·(a × rᵢ)/Σ|rᵢ|²; axil F∥/n más el de la flexión con un campo lineal Nᵢ = rᵢ·g que la equilibra
(Σ Nᵢ·rᵢ = a × M⊥, g = J⁺·(a × M⊥), J = Σ rᵢ·rᵢᵀ). Lo que el patrón no puede equilibrar (un tornillo solo, o en línea
con el momento) lo lleva cada tornillo con el radio de la cabeza de brazo (`sin_brazo`). El axil, en valor absoluto
como tracción (del lado seguro)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import materiales as MA

TOL_BRAZO = 1e-9                   # mm²: un autovalor de J por debajo no da brazo


@dataclass
class Reparto:
    centro: np.ndarray             # mm
    cortante: np.ndarray           # n × 3, N (vector)
    axil: list                     # N, ≥ 0
    sin_brazo: bool
    momento_sin_brazo_nm: float


def reparto(posiciones, eje, fuerza, momento, punto, r_cabeza: float) -> Reparto:
    """`posiciones` n × 3 (mm), `eje` unitario, `fuerza` (N) y `momento` (N·m) respecto a `punto` (mm)."""
    pos = np.asarray(posiciones, dtype=float).reshape(-1, 3)
    a = np.asarray(eje, dtype=float)
    a = a / np.linalg.norm(a)
    F = np.asarray(fuerza, dtype=float)
    c = pos.mean(axis=0)
    M = np.asarray(momento, dtype=float) + np.cross((np.asarray(punto, dtype=float) - c) / 1000, F)
    n = len(pos)
    r = pos - c
    r = r - np.outer(r @ a, a)                       # perpendicular al eje
    f_ax = float(F @ a)
    f_perp = F - f_ax * a
    t = float(M @ a) * 1000                          # N·mm
    m_perp = (M - (M @ a) * a) * 1000                # N·mm
    suma_r2 = float(np.sum(r * r))
    cortante = np.tile(f_perp / n, (n, 1))
    if suma_r2 > TOL_BRAZO:
        cortante = cortante + t * np.cross(a, r) / suma_r2
    sin_brazo_t = suma_r2 <= TOL_BRAZO and abs(t) > 0
    objetivo = np.cross(a, m_perp)                   # Σ Nᵢ·rᵢ tiene que valer esto
    J = r.T @ r
    w, v = np.linalg.eigh(J)
    g = np.zeros(3)
    sobrante = objetivo.copy()
    for k in range(3):
        vk = v[:, k]
        if abs(float(vk @ a)) > 0.5:                 # la dirección del eje (autovalor 0 siempre)
            continue
        if w[k] > TOL_BRAZO:
            g = g + float(objetivo @ vk) / w[k] * vk
            sobrante = sobrante - float(objetivo @ vk) * vk
    sobra = float(np.linalg.norm(sobrante))
    axil = []
    for i in range(n):
        x = f_ax / n + float(r[i] @ g)
        x = abs(x) + (sobra / r_cabeza if sobra > 1e-12 else 0.0)
        axil.append(x)
    sin_brazo = sobra > 1e-12 or sin_brazo_t
    if sin_brazo_t:                                  # un par a lo largo del eje sin brazo: el radio de la cabeza
        lado = f_perp if np.linalg.norm(f_perp) > 1e-12 else np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0])
        cortante = cortante + abs(t) / r_cabeza / n * lado / np.linalg.norm(lado)
        sobra = max(sobra, abs(t))
    return Reparto(c, cortante, axil, sin_brazo, sobra / 1000)


SOLICITACION_MIN = 1e-9            # por debajo, ruido: sin coeficiente (B2)


def _fila(solicitacion: float, admisible: float, unidad: str, **extra) -> dict:
    coef = None if solicitacion < SOLICITACION_MIN else admisible / solicitacion
    return {f"solicitacion_{unidad}": solicitacion, f"admisible_{unidad}": admisible, "coeficiente": coef, **extra}


def cizalla_tornillo(v: float, d: float) -> dict:
    a_s = MA.area_resistente(d)
    return _fila(v, MA.CIZALLA_SOBRE_RM * MA.RE_ACERO_MPA * a_s, "n", area_resistente_mm2=a_s)


def traccion_tornillo(n: float, d: float) -> dict:
    a_s = MA.area_resistente(d)
    return _fila(n, MA.RE_ACERO_MPA * a_s, "n", area_resistente_mm2=a_s)


def aplastamiento(v: float, d: float, t: float, adm: float) -> dict:
    """σ = V/(d·t) frente al admisible a tracción en la dirección del cortante."""
    return _fila(v / (d * t), adm, "mpa", grosor_mm=t)


def borde(e: float, d: float, v: float, t: float, adm: float, holgura: float = 0.0) -> dict:
    """e < 1,5·d → no aguanta por regla (coeficiente e/(1,5·d)); si no, desgarro τ = V/(2·e·t) ≤ adm/√3 y, con
    e < 3·d, `cerca` (a mirar). `holgura`: lo que puede errar la medida de e (la malla): e a menos de ella de un umbral
    cuenta como el umbral."""
    if e < 1.5 * d - holgura:
        return {"por": "regla", "solicitacion_mm": 1.5 * d, "admisible_mm": e, "coeficiente": e / (1.5 * d),
                "cerca": False, "distancia_mm": e, "grosor_mm": t}
    f = _fila(v / (2 * e * t), adm / math.sqrt(3), "mpa", distancia_mm=e, grosor_mm=t)
    return {"por": "formula", **f, "cerca": e < 3 * d - holgura}


def arrancamiento(n: float, d: float, largo: float, z_estrella: float, factor: float) -> dict:
    """F = (Z*/√3)·π·Dp·L (DuPont p. 78 con τ = σ/√3), admisible = F·factor."""
    dp = d - MA.K_DP * MA.paso(d)
    f = z_estrella / math.sqrt(3) * math.pi * dp * largo
    return {**_fila(n, f * factor, "n"), "sobre_ficha_n": f, "diametro_medio_mm": dp, "largo_roscado_mm": largo}
