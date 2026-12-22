"""El conjunto descrito para llevarlo a otro programa, sin ningún formato: cuerpos, juntas, actuadores, inercias, formas y
pares que no chocan. Quien escribe un formato (`mjcf.py`) lee esto y nada más.

Unidades: m, kg, rad, N·m; giros como cuaterniones (w, x, y, z). Como en `simula`, un cuerpo por grupo rígido, y el sistema
de cada uno es el del conjunto con las juntas a cero: todo va con sus coordenadas del conjunto. Solo la base lleva un giro
(`giro`), el que pone la gravedad del conjunto en −Z, que es lo que esperan los simuladores.

Lo que se ve y lo que choca salen de las mismas formas (`choca`): la malla de cada pieza y las cajas y los cilindros de cada
ficha. Los tornillos y las cargas solo se ven. Ninguna aporta masa: la masa es la de `inercia`."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..simula import masas as M
from ..simula import modelo as MO

ABAJO = (0.0, 0.0, -1.0)
CARGA_R_MM = 3.0                   # la bolita con que se ve una carga, que es un punto


@dataclass
class Forma:
    nombre: str
    tipo: str                      # malla | caja | cilindro | esfera
    de: str                        # pieza | componente | tornillo | carga
    choca: bool
    centro: np.ndarray             # m
    giro: tuple                    # del sistema de la forma (el cilindro, a lo largo de su Z) al del cuerpo
    medidas: tuple = ()            # m: caja, sus tres semilados; cilindro, radio y medio largo; esfera, radio
    malla: str | None = None       # la pieza de `Robot.mallas`; sus vértices van ya en el sistema del cuerpo


@dataclass
class Junta:
    nombre: str
    punto: np.ndarray              # m
    eje: np.ndarray                # unitario
    limites: tuple                 # rad
    par: float                     # N·m: el de bloqueo de su actuador


@dataclass
class Cuerpo:
    nombre: str
    padre: str | None              # None: la base, fija al mundo
    junta: Junta | None
    inercia: tuple                 # (kg, centro m, tensor kg·m² respecto a su centro y en los ejes del cuerpo)
    giro: tuple = (1.0, 0.0, 0.0, 0.0)
    formas: list = field(default_factory=list)


@dataclass
class Robot:
    nombre: str
    gravedad: np.ndarray           # m/s², ya en −Z
    cuerpos: dict                  # nombre → Cuerpo, cada padre antes que sus hijos
    mallas: dict                   # pieza → mallas.Malla
    excluidos: list = field(default_factory=list)          # [(cuerpo, cuerpo)] que no se empujan


def giro_entre(a, b) -> tuple:
    """El cuaternión del giro más corto que lleva la dirección `a` a la `b`. Opuestas, el eje no está definido: media vuelta
    alrededor del eje de coordenadas más de través de `a`, hecho perpendicular a ella."""
    a, b = (np.asarray(v, dtype=float) / np.linalg.norm(v) for v in (a, b))
    eje, coseno = np.cross(a, b), float(a @ b)
    seno = float(np.linalg.norm(eje))
    if seno > 1e-12:
        mitad = math.atan2(seno, coseno) / 2
        return (math.cos(mitad), *(float(v) for v in eje / seno * math.sin(mitad)))
    if coseno > 0:
        return (1.0, 0.0, 0.0, 0.0)
    x = np.eye(3)[int(np.argmin(np.abs(a)))]
    eje = x - (x @ a) * a
    return (0.0, *(float(v) for v in eje / np.linalg.norm(eje)))


def giro_de(colocacion: dict) -> tuple:
    """El cuaternión del giro de una `colocacion` (el de `masas.rotacion`)."""
    g = colocacion.get("giro")
    if not g:
        return (1.0, 0.0, 0.0, 0.0)
    k = np.asarray(g["eje"], dtype=float)
    a = math.radians(g["grados"]) / 2
    return (math.cos(a), *(float(v) for v in k / np.linalg.norm(k) * math.sin(a)))


def describir(L, masas: list, mallas: dict) -> Robot:
    """El conjunto de `simula.operacion._leer` (`L`) con esas `masas` y la malla de cada pieza."""
    por_cuerpo: dict = {}
    for m in masas:
        por_cuerpo.setdefault(m.cuerpo, []).append(m)
    gravedad = L.c.get("gravedad", [0, 0, -1])
    cuerpos = {}
    for cu in L.cuerpos.values():
        junta = None if cu.junta is None else Junta(cu.junta["id"], *MO.eje_y_limites(cu.junta),
                                                    L.bloqueos[cu.junta["id"]]["par"])
        cuerpos[cu.nombre] = Cuerpo(cu.nombre, cu.padre, junta, MO.inercia(por_cuerpo[cu.nombre]))
        if cu.padre is None:
            cuerpos[cu.nombre].giro = giro_entre(gravedad, ABAJO)
    for cuerpo, forma in _formas(L, masas):
        cuerpos[cuerpo].formas.append(forma)
    return Robot(L.c["nombre"], MO.G0 * np.asarray(ABAJO), cuerpos, mallas)


def _formas(L, masas: list):
    """(cuerpo, Forma) de cada pieza, componente, tornillo y carga, en el orden del conjunto."""
    for p in L.c["piezas"]:
        yield L.cuerpo(p["id"]), Forma(p["id"], "malla", "pieza", True, np.zeros(3), (1.0, 0.0, 0.0, 0.0),
                                       malla=p["id"])
    for comp in L.c.get("componentes", []):
        for i, f in enumerate(L.fichas[comp["id"]]["formas"]):
            nodo = f"{comp['id']}.{f['parte']}"
            yield L.cuerpo(nodo), _de_ficha(f"{nodo}.{i}", f, comp["colocacion"])
    for u in L.c.get("uniones", []):
        d, largo = K.designacion(u["tornillo"]["designacion"])
        _, cabeza_d, cabeza_h = E._cabeza(u, d)
        p, e = np.asarray(u["posicion_mm"], dtype=float), np.asarray(u["eje"], dtype=float)
        e = e / np.linalg.norm(e)
        yield L.cuerpo(u["id"]), _cilindro(f"{u['id']}.vastago", "tornillo", False, p, e, d / 2, largo)
        if cabeza_d is not None:                                   # la avellanada no se modela (encaja)
            yield L.cuerpo(u["id"]), _cilindro(f"{u['id']}.cabeza", "tornillo", False, p, -e, cabeza_d / 2, cabeza_h)
    for m in masas:
        if m.tipo == "carga":
            yield m.cuerpo, Forma(m.id, "esfera", "carga", False, m.centro_mm / 1000, (1.0, 0.0, 0.0, 0.0),
                                  (CARGA_R_MM / 1000,))


def _de_ficha(nombre: str, f: dict, colocacion: dict) -> Forma:
    if f["tipo"] == "caja":
        a, b = np.asarray(f["min"], dtype=float), np.asarray(f["max"], dtype=float)
        return Forma(nombre, "caja", "componente", True, M.colocar_punto(colocacion, (a + b) / 2) / 1000,
                     giro_de(colocacion), tuple((b - a) / 2000))
    return _cilindro(nombre, "componente", True, M.colocar_punto(colocacion, f["centro"]),
                     M.rotacion(colocacion) @ np.asarray(f["eje"], dtype=float), f["radio"], f["largo"])


def _cilindro(nombre: str, de: str, choca: bool, desde, eje, radio: float, largo: float) -> Forma:
    """El cilindro que va de `desde` (mm, el centro de su tapa) a lo largo de `eje`."""
    e = np.asarray(eje, dtype=float) / np.linalg.norm(eje)
    return Forma(nombre, "cilindro", de, choca, (np.asarray(desde, dtype=float) + e * largo / 2) / 1000,
                 giro_entre((0, 0, 1), e), (radio / 1000, largo / 2000))
