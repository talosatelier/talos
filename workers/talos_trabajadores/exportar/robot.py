"""El conjunto descrito para llevarlo a otro programa, sin ningún formato: cuerpos, juntas, actuadores, inercias, formas y
pares que no chocan. Quien escribe un formato (`mjcf.py`) lee esto y nada más.

Unidades: m, kg, rad, N·m; giros como cuaterniones (w, x, y, z). Como en `simula`, un cuerpo por grupo rígido, y todos con el
mismo sistema con las juntas a cero: el del conjunto, girado alrededor de su origen para que la gravedad vaya hacia −Z
(`hacia_abajo`), que es lo que esperan los simuladores. El giro va hecho en cada dato (puntos, ejes, inercias, formas y
mallas) y no en la base: Isaac Sim 5.1 pierde el giro de un cuerpo fijo al mundo.

Lo que se ve y lo que choca salen de las mismas formas (`choca`): la malla de cada pieza y las cajas y los cilindros de cada
ficha. Los tornillos y las cargas solo se ven. Ninguna aporta masa: la masa es la de `inercia`."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np
from scipy.spatial.transform import Rotation

from ..comun.demostracion import Fallo
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..simula import masas as M
from ..simula import modelo as MO

ABAJO = (0.0, 0.0, -1.0)
CARGA_R_MM = 3.0                   # la bolita con que se ve una carga, que es un punto
CHOQUE = ".choque"                 # lo que lleva detrás el nombre de una forma que choca (la que se ve va sin él)
DINAMICA = ("inercia_rotor_kgm2", "rozamiento_seco_nm", "rozamiento_viscoso_nms_rad", "kt_nm_a", "resistencia_ohm",
            "error_a_par_maximo_grados")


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
    ligera: np.ndarray | None = None                       # lo que choca de ella, si no es entera ((n, 3, 3), m; libre.ligera)


class Dinamica(NamedTuple):
    """Cómo se mueve un motor medido, vista en su eje de salida (`actuador.dinamica` de su ficha)."""
    inercia: float                 # kg·m²: el rotor y los engranajes
    seco: float                    # N·m
    amortigua: float               # N·m·s/rad: el rozamiento viscoso y el freno eléctrico, kt²/R. Van en la junta: el motor
    #                                empuja con su tensión, y eso lo frena también cuando ya da todo su par
    grados: float                  # de error a los que da su par de bloqueo


@dataclass
class Junta:
    nombre: str
    punto: np.ndarray              # m
    eje: np.ndarray                # unitario
    limites: tuple                 # rad
    par: float                     # N·m: el de bloqueo de su actuador
    dinamica: Dinamica | None = None                       # None: su ficha no la trae


@dataclass
class Cuerpo:
    nombre: str
    padre: str | None              # None: la base, fija al mundo
    junta: Junta | None
    inercia: tuple                 # (kg, centro m, tensor kg·m² respecto a su centro y en los ejes del cuerpo)
    formas: list = field(default_factory=list)
    origen: np.ndarray | None = None                       # m: el de su sistema, si no es el de todos (libre.suelta)


@dataclass
class Robot:
    nombre: str
    gravedad: np.ndarray           # m/s², ya en −Z
    cuerpos: dict                  # nombre → Cuerpo, cada padre antes que sus hijos
    mallas: dict                   # pieza → mallas.Malla
    giro: dict | None              # el de `hacia_abajo`, ya hecho en todo lo demás
    excluidos: list = field(default_factory=list)          # [(cuerpo, cuerpo)] que no se empujan
    paso_s: float = 0.002                                  # el de la simulación (paso.py)
    suelto: bool = False                                   # la base no está fija al mundo (libre.suelta)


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


def hacia_abajo(gravedad) -> dict | None:
    """El giro más corto que lleva esa dirección a −Z, como el `giro` de una `colocacion` ({"eje", "grados"}), o None si ya va
    ahí. Si va justo al revés, media vuelta en X."""
    g = np.asarray(gravedad, dtype=float) / np.linalg.norm(gravedad)
    eje = np.cross(g, ABAJO)
    seno = float(np.linalg.norm(eje))
    if seno < 1e-12:
        return None if g[2] < 0 else {"eje": [1.0, 0.0, 0.0], "grados": 180.0}
    return {"eje": [float(v) for v in eje / seno], "grados": math.degrees(math.atan2(seno, float(g @ ABAJO)))}


def mirando(gravedad, delante) -> dict | None:
    """El giro, como el de `hacia_abajo`, que lleva esa gravedad a −Z y `delante`, sin lo que tenga de subir o bajar, a +X."""
    z = -np.asarray(gravedad, dtype=float) / np.linalg.norm(gravedad)
    x = np.asarray(delante, dtype=float) - (np.asarray(delante, dtype=float) @ z) * z
    x = x / np.linalg.norm(x)
    v = Rotation.from_matrix(np.array([x, np.cross(z, x), z])).as_rotvec()
    n = float(np.linalg.norm(v))
    return None if n < 1e-12 else {"eje": [float(a) for a in v / n], "grados": math.degrees(n)}


def _por(a: tuple, b: tuple) -> tuple:
    """El cuaternión de girar primero `b` y luego `a`."""
    (w, x, y, z), (p, q, r, s) = a, b
    return (w * p - x * q - y * r - z * s, w * q + x * p + y * s - z * r,
            w * r - x * s + y * p + z * q, w * s + x * r - y * q + z * p)


def giro_de(colocacion: dict) -> tuple:
    """El cuaternión del giro de una `colocacion` (el de `masas.rotacion`)."""
    g = colocacion.get("giro")
    if not g:
        return (1.0, 0.0, 0.0, 0.0)
    k = np.asarray(g["eje"], dtype=float)
    a = math.radians(g["grados"]) / 2
    return (math.cos(a), *(float(v) for v in k / np.linalg.norm(k) * math.sin(a)))


def dinamica_de(ficha: dict, componente: str) -> Dinamica | None:
    """La de la ficha de ese componente, o None si no la trae. A medias no vale: lo que faltara iría a cero sin decirlo."""
    d = ficha["actuador"].get("dinamica")
    if d is None:
        return None
    v = {}
    for campo in DINAMICA:
        x = d.get(campo) if isinstance(d, dict) else None
        v[campo] = x.get("valor") if isinstance(x, dict) else None
        if not (K.numero(v[campo]) and v[campo] > 0):
            raise Fallo("ficha_invalida", f"The datasheet of {componente} has `actuador.dinamica`, and in it {campo} "
                                          "is not a number greater than zero. Complete it or remove the whole block.")
    return Dinamica(v["inercia_rotor_kgm2"], v["rozamiento_seco_nm"],
                    v["kt_nm_a"] ** 2 / v["resistencia_ohm"] + v["rozamiento_viscoso_nms_rad"], v["error_a_par_maximo_grados"])


def describir(L, masas: list, mallas: dict, giro: dict | None) -> Robot:
    """El conjunto de `simula.operacion._leer` (`L`) con esas `masas` y la malla de cada pieza, ya girada (`giro`, el de
    `hacia_abajo`)."""
    por_cuerpo: dict = {}
    for m in masas:
        por_cuerpo.setdefault(m.cuerpo, []).append(m)
    cuerpos = {}
    for cu in L.cuerpos.values():
        junta = None if cu.junta is None else Junta(cu.junta["id"], *MO.eje_y_limites(cu.junta),
                                                    L.bloqueos[cu.junta["id"]]["par"],
                                                    dinamica_de(L.fichas[cu.junta["actuador"]], cu.junta["actuador"]))
        cuerpos[cu.nombre] = Cuerpo(cu.nombre, cu.padre, junta, MO.inercia(por_cuerpo[cu.nombre]))
    formas = list(_formas(L))
    for cuerpo, forma in [*formas, *_cargas(masas, [f.nombre for _, f in formas])]:
        cuerpos[cuerpo].formas.append(forma)
    if giro is not None:                                           # sin giro, ni un bit distinto de los de `simula`
        _girar(cuerpos, giro)
    return Robot(L.c["nombre"], MO.G0 * np.asarray(ABAJO), cuerpos, mallas, giro)


def _girar(cuerpos: dict, giro: dict):
    """Gira alrededor del origen todo lo de los cuerpos. Las mallas ya lo están (`mallas.hacer`)."""
    R, q = M.rotacion({"giro": giro}), giro_de({"giro": giro})
    for cu in cuerpos.values():
        kg, centro, i = cu.inercia
        cu.inercia = (kg, R @ centro, R @ i @ R.T)
        if cu.junta is not None:
            cu.junta.punto, cu.junta.eje = R @ cu.junta.punto, R @ cu.junta.eje
        for f in cu.formas:
            if f.malla is None:
                f.centro = R @ f.centro
                if f.tipo != "esfera":
                    f.giro = _por(q, f.giro)


def _formas(L):
    """(cuerpo, Forma) de cada pieza, componente y tornillo, en el orden del conjunto."""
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


def _cargas(masas: list, nombres: list):
    """(cuerpo, Forma) de cada carga: `carga.<id>`, con un número detrás si ese nombre ya está cogido (`nombres`, los de las
    demás formas). Al id de una carga el conjunto no le pide que sea único."""
    cogidos = {*nombres, *(n + CHOQUE for n in nombres)}
    for m in masas:
        if m.tipo == "carga":
            nombre, n = f"carga.{m.id}", 1
            while nombre in cogidos:
                n += 1
                nombre = f"carga.{m.id}.{n}"
            cogidos.add(nombre)
            yield m.cuerpo, Forma(nombre, "esfera", "carga", False, m.centro_mm / 1000, (1.0, 0.0, 0.0, 0.0),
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
