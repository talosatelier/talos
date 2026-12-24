"""La postura de cada cuerpo sin MuJoCo (encargo C6, 3.1): giros alrededor de los ejes de las juntas, de la base hacia
fuera, con la misma convención que el MJCF de `simula` (cada cuerpo, con las juntas a cero, en el sistema del conjunto;
el eje de cada junta, declarado en ese sistema, gira con su padre).

p_mundo = R·p₀ + t; el hijo: R = R_padre·Rθ, t = R_padre·(q₀ − Rθ·q₀) + t_padre (Rθ: giro de θ alrededor de e₀ por q₀,
mano derecha)."""

from __future__ import annotations

import math

import numpy as np


def giro(eje, grados: float) -> np.ndarray:
    k = np.asarray(eje, dtype=float)
    k = k / np.linalg.norm(k)
    a = math.radians(grados)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


class Postura:
    """R y t (mm) de cada cuerpo de `cuerpos` (simula.modelo.arbol) y el eje de cada junta, en la postura dada
    (junta → grados; las que faltan, a cero)."""

    def __init__(self, cuerpos: dict, postura: dict):
        self.R, self.t, self.ejes = {}, {}, {}
        for nombre, cu in cuerpos.items():          # arbol: de la base hacia fuera
            if cu.junta is None:
                self.R[nombre], self.t[nombre] = np.eye(3), np.zeros(3)
                continue
            j = cu.junta
            Rp, tp = self.R[cu.padre], self.t[cu.padre]
            q0 = np.asarray(j["axis"]["point_mm"], dtype=float)
            e0 = np.asarray(j["axis"]["direction"], dtype=float)
            e0 = e0 / np.linalg.norm(e0)
            Rt = giro(e0, float(postura.get(j["id"], 0.0)))
            self.R[nombre] = Rp @ Rt
            self.t[nombre] = Rp @ (q0 - Rt @ q0) + tp
            self.ejes[j["id"]] = (Rp @ q0 + tp, Rp @ e0)

    def punto(self, cuerpo: str, p) -> np.ndarray:
        return self.R[cuerpo] @ np.asarray(p, dtype=float) + self.t[cuerpo]

    def a_cero(self, cuerpo: str, p) -> np.ndarray:
        """Un punto de la postura llevado al sistema del cuerpo con las juntas a cero."""
        return self.R[cuerpo].T @ (np.asarray(p, dtype=float) - self.t[cuerpo])

    def vector_a_cero(self, cuerpo: str, v) -> np.ndarray:
        return self.R[cuerpo].T @ np.asarray(v, dtype=float)
