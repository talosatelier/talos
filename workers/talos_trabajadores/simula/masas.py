"""Cada masa del modelo con su centro, su inercia y de dónde sale, en el sistema del conjunto con las juntas a cero
(mm, g, g·mm²). Sin OCCT: lo que hay que medir sobre una forma (las de una ficha) llega ya medido.

- Pieza impresa: masa del laminado, centro e inercia del sólido con densidad uniforme (recibo de `medir`, en el
  sistema del sólido), llevados al conjunto con su `colocacion`. Estado «medido» (lo midió `medir`).
- Componente: `masa_g` de su ficha; centro, `center_of_mass_mm` de la ficha o, si falta, el centro de volumen de sus
  formas (supuesto); inercia, la de sus formas con densidad uniforme (supuesta). Va entera en el cuerpo del componente
  (con el lado de su junta donde va su cuerpo si es un actuador, `actuator_body_on`): lo que gira con la salida
  no se separa.
- Tornillo: `tornillo.masa_g` del conjunto (declarada) o acero sobre el vástago y la cabeza supuestos (supuesta).
- Carga del conjunto: masa puntual (declarada)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..puerta.comun import _fmt as _num

ACERO_G_MM3 = 7.85e-3              # g/mm³ (7,85 g/cm³): acero al carbono, supuesto para los tornillos sin masa_g
ESTADOS = ("measured", "source", "declared", "assumed")


@dataclass
class Masa:
    id: str
    tipo: str                      # pieza | componente | tornillo | carga
    nodo: str                      # el nodo de la estática de cortes (la pieza, «componente.cuerpo»…)
    cuerpo: str                    # el cuerpo de MuJoCo (el grupo rígido)
    masa_g: float
    centro_mm: np.ndarray
    inercia_g_mm2: np.ndarray      # 3 × 3, respecto a su centro, en los ejes del conjunto
    masa_estado: str
    centro_estado: str
    inercia_estado: str
    origen: str
    mueve: bool = False

    def fila(self) -> dict:
        return {"id": self.id, "type": self.tipo, "body": self.cuerpo, "moves": self.mueve,
                "mass_g": _r(self.masa_g), "center_mm": [_r(x) for x in self.centro_mm],
                "mass_status": self.masa_estado, "center_status": self.centro_estado,
                "inertia_status": self.inercia_estado, "origin": self.origen}


def _r(x: float) -> float:
    return round(float(x), 6) + 0.0


def rotacion(colocacion: dict) -> np.ndarray:
    """La matriz del giro de una `colocacion` (eje unitario, grados, mano derecha; identidad sin giro): la misma que
    aplica comun.ficha.colocar antes del traslado."""
    g = colocacion.get("rotation")
    if not g:
        return np.eye(3)
    k = np.asarray(g["axis"], dtype=float)
    k = k / np.linalg.norm(k)
    a = math.radians(g["degrees"])
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def colocar_punto(colocacion: dict, p) -> np.ndarray:
    return rotacion(colocacion) @ np.asarray(p, dtype=float) + np.asarray(colocacion["position_mm"], dtype=float)


def pieza(ident: str, nodo: str, cuerpo: str, colocacion: dict, medida: dict, ruta_medida: str) -> Masa:
    """`medida` = los datos del recibo de `medir` (masa.valor_g, centro_mm, inertia_per_mass_mm2)."""
    R = rotacion(colocacion)
    m = float(medida["mass"]["value_g"])
    centro = colocar_punto(colocacion, medida["center_mm"])
    inercia = m * (R @ np.asarray(medida["inertia_per_mass_mm2"], dtype=float) @ R.T)
    return Masa(ident, "part", nodo, cuerpo, m, centro, inercia, "measured", "measured", "measured",
                f"receipt of measure {ruta_medida}: grams from slicing; center and inertia of the solid with uniform "
                "density")


def componente(ident: str, nodo: str, cuerpo: str, colocacion: dict, ficha: dict, ruta_ficha: str,
               formas: dict) -> Masa:
    """`formas` = {volume_mm3, centro_mm, inertia_per_mass_mm2} de la unión de las formas de la ficha (su sistema propio)."""
    R = rotacion(colocacion)
    masa = ficha["mass_g"]
    m = float(masa["value"])
    declarado = ficha.get("center_of_mass_mm")
    if isinstance(declarado, dict) and declarado.get("value") is not None:
        centro_propio, centro_estado = declarado["value"], declarado["status"]
        de_centro = "center_of_mass_mm of the datasheet"
    else:
        centro_propio, centro_estado = formas["center_mm"], "assumed"
        de_centro = "center of volume of its shapes (the datasheet does not give center_of_mass_mm)"
    inercia = m * (R @ np.asarray(formas["inertia_per_mass_mm2"], dtype=float) @ R.T)
    return Masa(ident, "component", nodo, cuerpo, m, colocar_punto(colocacion, centro_propio), inercia,
                masa["status"], centro_estado, "assumed",
                f"datasheet {ruta_ficha}: mass_g; {de_centro}; inertia of its shapes with uniform density")


def _cilindro(m: float, r: float, h: float, eje: np.ndarray) -> np.ndarray:
    """Inercia de un cilindro macizo respecto a su centro: m·r²/2 a lo largo del eje, m·(3r² + h²)/12 a través."""
    axial, traves = m * r * r / 2, m * (3 * r * r + h * h) / 12
    return traves * np.eye(3) + (axial - traves) * np.outer(eje, eje)


def tornillo(u: dict, nodo: str, cuerpo: str, d: float, largo: float, cabeza: tuple) -> Masa:
    """El tornillo de la unión `u` (designación d × largo, cabeza (tipo, Ø, alto) o (tipo, None, None) si no se
    modela): vástago de Ø d y `largo` desde `position_mm` a lo largo de `eje`, cabeza encima (en contra del eje)."""
    p = np.asarray(u["position_mm"], dtype=float)
    e = np.asarray(u["axis"], dtype=float)
    e = e / np.linalg.norm(e)
    tipo, cd, ch = cabeza
    sin_cabeza = cd is None
    if sin_cabeza:                                  # avellanada: no se modela; como la alomada para pesarla
        from ..encaja import recibo as RE
        cd, ch = RE.CABEZA_D * d, RE.CABEZA_H * d
    v_vastago, v_cabeza = math.pi * (d / 2) ** 2 * largo, math.pi * (cd / 2) ** 2 * ch
    c_vastago, c_cabeza = p + e * largo / 2, p - e * ch / 2
    declarada = u["screw"].get("mass_g")
    m = float(declarada) if declarada is not None else ACERO_G_MM3 * (v_vastago + v_cabeza)
    mv, mc = m * v_vastago / (v_vastago + v_cabeza), m * v_cabeza / (v_vastago + v_cabeza)
    centro = (mv * c_vastago + mc * c_cabeza) / m
    inercia = (_cilindro(mv, d / 2, largo, e) + _paralelo(mv, c_vastago - centro)
               + _cilindro(mc, cd / 2, ch, e) + _paralelo(mc, c_cabeza - centro))
    forma = (f"shank Ø{_num(d)} × {_num(largo)} mm and "
             f"{'assumed `button_head` (the `countersunk` one is not modeled)' if sin_cabeza else f'`{tipo}`'} head "
             f"Ø{_num(cd)} × {_num(ch)} mm")
    if declarada is not None:
        return Masa(u["id"], "screw", nodo, cuerpo, m, centro, inercia, "declared", "assumed", "assumed",
                    f"screw.mass_g of the assembly; center and inertia of the {forma} with uniform density")
    return Masa(u["id"], "screw", nodo, cuerpo, m, centro, inercia, "assumed", "assumed", "assumed",
                f"steel, {_num(ACERO_G_MM3 * 1000)} g/cm³, over the {forma} (assumed: the assembly does not give "
                "screw.mass_g)")


def carga(k: dict, nodo: str, cuerpo: str) -> Masa:
    return Masa(k["id"], "payload", nodo, cuerpo, float(k["mass_g"]), np.asarray(k["position_mm"], dtype=float),
                np.zeros((3, 3)), "declared", "declared", "declared",
                f"load {k['id']} of the assembly, a point mass on {k['on']}")


def _paralelo(m: float, d: np.ndarray) -> np.ndarray:
    """Lo que suma a la inercia una masa m desplazada d del centro (Steiner): m·(|d|²·I − d·dᵀ)."""
    return m * (float(d @ d) * np.eye(3) - np.outer(d, d))


def combinar(masas: list) -> tuple:
    """(masa g, centro mm, inercia g·mm² respecto a ese centro) de varias masas juntas."""
    m = sum(x.masa_g for x in masas)
    c = sum(x.masa_g * x.centro_mm for x in masas) / m
    inercia = sum(x.inercia_g_mm2 + _paralelo(x.masa_g, x.centro_mm - c) for x in masas)
    return m, c, inercia
