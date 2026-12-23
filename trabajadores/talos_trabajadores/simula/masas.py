"""Cada masa del modelo con su centro, su inercia y de dónde sale, en el sistema del conjunto con las juntas a cero
(mm, g, g·mm²). Sin OCCT: lo que hay que medir sobre una forma (las de una ficha) llega ya medido.

- Pieza impresa: masa del laminado, centro e inercia del sólido con densidad uniforme (recibo de `medir`, en el
  sistema del sólido), llevados al conjunto con su `colocacion`. Estado «medido» (lo midió `medir`).
- Componente: `masa_g` de su ficha; centro, `centro_de_masas_mm` de la ficha o, si falta, el centro de volumen de sus
  formas (supuesto); inercia, la de sus formas con densidad uniforme (supuesta). Va entera en el cuerpo del componente
  (con el lado de su junta donde va su cuerpo si es un actuador, `actuador_cuerpo_en`): lo que gira con la salida
  no se separa.
- Tornillo: `tornillo.masa_g` del conjunto (declarada) o acero sobre el vástago y la cabeza supuestos (supuesta).
- Carga del conjunto: masa puntual (declarada)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..puerta.comun import _fmt as _num

ACERO_G_MM3 = 7.85e-3              # g/mm³ (7,85 g/cm³): acero al carbono, supuesto para los tornillos sin masa_g
ESTADOS = ("medido", "fuente", "declarado", "supuesto")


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
        return {"id": self.id, "tipo": self.tipo, "cuerpo": self.cuerpo, "mueve": self.mueve,
                "masa_g": _r(self.masa_g), "centro_mm": [_r(x) for x in self.centro_mm],
                "masa_estado": self.masa_estado, "centro_estado": self.centro_estado,
                "inercia_estado": self.inercia_estado, "origen": self.origen}


def _r(x: float) -> float:
    return round(float(x), 6) + 0.0


def rotacion(colocacion: dict) -> np.ndarray:
    """La matriz del giro de una `colocacion` (eje unitario, grados, mano derecha; identidad sin giro): la misma que
    aplica comun.ficha.colocar antes del traslado."""
    g = colocacion.get("giro")
    if not g:
        return np.eye(3)
    k = np.asarray(g["eje"], dtype=float)
    k = k / np.linalg.norm(k)
    a = math.radians(g["grados"])
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def colocar_punto(colocacion: dict, p) -> np.ndarray:
    return rotacion(colocacion) @ np.asarray(p, dtype=float) + np.asarray(colocacion["posicion_mm"], dtype=float)


def pieza(ident: str, nodo: str, cuerpo: str, colocacion: dict, medida: dict, ruta_medida: str) -> Masa:
    """`medida` = los datos del recibo de `medir` (masa.valor_g, centro_mm, giro2_mm2)."""
    R = rotacion(colocacion)
    m = float(medida["masa"]["valor_g"])
    centro = colocar_punto(colocacion, medida["centro_mm"])
    inercia = m * (R @ np.asarray(medida["giro2_mm2"], dtype=float) @ R.T)
    return Masa(ident, "pieza", nodo, cuerpo, m, centro, inercia, "medido", "medido", "medido",
                f"receipt of medir {ruta_medida}: grams from slicing; center and inertia of the solid with uniform "
                "density")


def componente(ident: str, nodo: str, cuerpo: str, colocacion: dict, ficha: dict, ruta_ficha: str,
               formas: dict) -> Masa:
    """`formas` = {volumen_mm3, centro_mm, giro2_mm2} de la unión de las formas de la ficha (su sistema propio)."""
    R = rotacion(colocacion)
    masa = ficha["masa_g"]
    m = float(masa["valor"])
    declarado = ficha.get("centro_de_masas_mm")
    if isinstance(declarado, dict) and declarado.get("valor") is not None:
        centro_propio, centro_estado = declarado["valor"], declarado["estado"]
        de_centro = "centro_de_masas_mm of the datasheet"
    else:
        centro_propio, centro_estado = formas["centro_mm"], "supuesto"
        de_centro = "center of volume of its shapes (the datasheet does not give centro_de_masas_mm)"
    inercia = m * (R @ np.asarray(formas["giro2_mm2"], dtype=float) @ R.T)
    return Masa(ident, "componente", nodo, cuerpo, m, colocar_punto(colocacion, centro_propio), inercia,
                masa["estado"], centro_estado, "supuesto",
                f"datasheet {ruta_ficha}: masa_g; {de_centro}; inertia of its shapes with uniform density")


def _cilindro(m: float, r: float, h: float, eje: np.ndarray) -> np.ndarray:
    """Inercia de un cilindro macizo respecto a su centro: m·r²/2 a lo largo del eje, m·(3r² + h²)/12 a través."""
    axial, traves = m * r * r / 2, m * (3 * r * r + h * h) / 12
    return traves * np.eye(3) + (axial - traves) * np.outer(eje, eje)


def tornillo(u: dict, nodo: str, cuerpo: str, d: float, largo: float, cabeza: tuple) -> Masa:
    """El tornillo de la unión `u` (designación d × largo, cabeza (tipo, Ø, alto) o (tipo, None, None) si no se
    modela): vástago de Ø d y `largo` desde `posicion_mm` a lo largo de `eje`, cabeza encima (en contra del eje)."""
    p = np.asarray(u["posicion_mm"], dtype=float)
    e = np.asarray(u["eje"], dtype=float)
    e = e / np.linalg.norm(e)
    tipo, cd, ch = cabeza
    sin_cabeza = cd is None
    if sin_cabeza:                                  # avellanada: no se modela; como la alomada para pesarla
        from ..encaja import recibo as RE
        cd, ch = RE.CABEZA_D * d, RE.CABEZA_H * d
    v_vastago, v_cabeza = math.pi * (d / 2) ** 2 * largo, math.pi * (cd / 2) ** 2 * ch
    c_vastago, c_cabeza = p + e * largo / 2, p - e * ch / 2
    declarada = u["tornillo"].get("masa_g")
    m = float(declarada) if declarada is not None else ACERO_G_MM3 * (v_vastago + v_cabeza)
    mv, mc = m * v_vastago / (v_vastago + v_cabeza), m * v_cabeza / (v_vastago + v_cabeza)
    centro = (mv * c_vastago + mc * c_cabeza) / m
    inercia = (_cilindro(mv, d / 2, largo, e) + _paralelo(mv, c_vastago - centro)
               + _cilindro(mc, cd / 2, ch, e) + _paralelo(mc, c_cabeza - centro))
    forma = (f"shank Ø{_num(d)} × {_num(largo)} mm and "
             f"{'assumed `alomada` (the `avellanada` one is not modeled)' if sin_cabeza else f'`{tipo}`'} head "
             f"Ø{_num(cd)} × {_num(ch)} mm")
    if declarada is not None:
        return Masa(u["id"], "tornillo", nodo, cuerpo, m, centro, inercia, "declarado", "supuesto", "supuesto",
                    f"tornillo.masa_g of the assembly; center and inertia of the {forma} with uniform density")
    return Masa(u["id"], "tornillo", nodo, cuerpo, m, centro, inercia, "supuesto", "supuesto", "supuesto",
                f"steel, {_num(ACERO_G_MM3 * 1000)} g/cm³, over the {forma} (assumed: the assembly does not give "
                "tornillo.masa_g)")


def carga(k: dict, nodo: str, cuerpo: str) -> Masa:
    return Masa(k["id"], "carga", nodo, cuerpo, float(k["masa_g"]), np.asarray(k["posicion_mm"], dtype=float),
                np.zeros((3, 3)), "declarado", "declarado", "declarado",
                f"load {k['id']} of the assembly, a point mass on {k['en']}")


def _paralelo(m: float, d: np.ndarray) -> np.ndarray:
    """Lo que suma a la inercia una masa m desplazada d del centro (Steiner): m·(|d|²·I − d·dᵀ)."""
    return m * (float(d @ d) * np.eye(3) - np.outer(d, d))


def combinar(masas: list) -> tuple:
    """(masa g, centro mm, inercia g·mm² respecto a ese centro) de varias masas juntas."""
    m = sum(x.masa_g for x in masas)
    c = sum(x.masa_g * x.centro_mm for x in masas) / m
    inercia = sum(x.inercia_g_mm2 + _paralelo(x.masa_g, x.centro_mm - c) for x in masas)
    return m, c, inercia
