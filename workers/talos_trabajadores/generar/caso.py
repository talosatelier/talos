"""Cómo se sujeta y se carga una pieza en el peor de los casos que mira `aguanta`, con sus mismas lecturas: el fichero
de cargas (`talos-loads/1`), los cortes, las masas, los tornillos y el material. Aquí no se calcula ninguna tensión.

Todo sale en el sistema del sólido de la pieza (mm, N, N·mm), con las juntas a cero y las fuerzas giradas con su postura.

- **Caso:** el de menor coeficiente entre las filas de `aguanta` de ESTA pieza (sus uniones y sus secciones).
- **Sujeción:** los tornillos del corte del que cuelga (los que la unen a lo que la lleva hacia la base). Lo que hay al
  otro lado se toma rígido; la rueda loca de un servo gira libre (no pasa par a lo largo del eje), como en `aguanta`.
- **La base** del conjunto no cuelga de nada y el conjunto no tiene dónde decir por dónde se sujeta: no se calcula, como
  `aguanta` (`part_not_held_anywhere`). Adivinar la cara cambiaba el resultado ×2,9 (D-150).
- **Si ese caso no se puede plantear, no hay simulación** (D-150): el siguiente peor sería un número pequeño de otra cosa.
- **Fuerzas:** lo que le llega por cada uno de los demás cortes (con el signo cambiado: el fichero da lo que recibe el
  lado colgado), su peso, el de sus tornillos y las cargas declaradas en ella.
- **Trabada** (`stall_<joint>`): el proyecto no declara el tope. Como `aguanta`, el par que sobra pasa por toda la
  pieza: entra por donde cuelga y sale por su otro extremo. Se dice."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np

from ..aguanta import cinematica as CI
from ..aguanta import operacion as O
from ..aguanta import peticion as AP
from ..aguanta.codigos import Parada, mensaje
from ..comun.peticion import PeticionMal
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..encaja import recibo as ER
from ..puerta.comun import _fmt as _num
from ..simula import masas as M
from ..simula import operacion as SO
from .esquinas import vivas
from .fallos import Fallo
from .proyecto import Datos

COTEJO = 0.02                      # lo que sujeta la pieza frente al corte de las cargas: el mismo margen que `aguanta`
# Lo que `aguanta` deja a mirar porque no lo ha calculado (no lo que ha calculado con reparos)
SIN_CALCULAR = frozenset((
    "print_receipt_without_settings", "screw_without_length", "open_hole", "edge_not_measured",
    "stretch_outside_material", "path_off_axis", "part_without_stations", "part_not_in_equilibrium", "part_not_held_anywhere",
    "branch_without_path", "case_without_factor", "stall_without_hold", "stall_without_output", "cut_without_forces"))
JUNTO_MM = 2.0                     # dos trozos de una sección a esta distancia más o menos de la carga: entra por los dos
JUNTO_AL_EXTREMO_MM = 0.1


@dataclass
class Tornillo:
    """La zona de un tornillo en la pieza: la pared de su agujero y lo que pisan la cabeza y el asiento."""
    id: str
    punto: np.ndarray
    eje: np.ndarray                # unitario
    desde: float                   # a lo largo del eje, dentro de la pieza
    hasta: float
    radio: float                   # el de la cabeza


@dataclass
class Grupo:
    """Los tornillos de un corte, unidos por lo que hay al otro lado (rígido)."""
    nombre: str                    # con qué la unen
    punto: np.ndarray
    tornillos: list
    libres: list = field(default_factory=list)         # los de la rueda loca: giran alrededor de `eje`
    punto_eje: np.ndarray | None = None
    eje: np.ndarray | None = None
    fuerza: np.ndarray = field(default_factory=lambda: np.zeros(3))      # sobre la pieza, en `punto`
    momento: np.ndarray = field(default_factory=lambda: np.zeros(3))     # N·mm
    esperada: tuple | None = None  # sujeción: (fuerza, momento) del corte en el fichero de cargas


@dataclass
class Cara:
    """Una cara plana sujeta. Ningún proyecto dice todavía por qué cara se sujeta su base: hoy solo la usan las pruebas,
    contra la fórmula de un voladizo."""
    punto: np.ndarray
    normal: np.ndarray
    area: float


@dataclass
class Punto:
    """Una carga declarada en la pieza (o el par del tope): entra repartida en la sección de la pieza a su altura."""
    nombre: str
    punto: np.ndarray
    hacia: np.ndarray              # la dirección perpendicular a esa sección
    fuerza: np.ndarray
    momento: np.ndarray
    pared: float | None = None     # la de la pieza en ese sitio, mm, sin pasar del grosor de toda ella


@dataclass
class Flecha:
    """Lo que se dibuja."""
    tipo: str                      # fuerza | par
    punto: np.ndarray
    vector: np.ndarray
    unidad: str
    texto: str


@dataclass
class Planteo:
    pieza: str
    caso: str
    tipo: str                      # breve | mantenida
    junta: str | None
    porque: str                    # por qué ese caso
    sujecion: Grupo | Cara
    empujan: list                  # [Grupo]
    puntos: list                   # [Punto]
    peso: np.ndarray               # N, el propio de la pieza
    flechas: list
    supuestos: list
    seccion: dict | None           # la peor de `aguanta` en este caso, para comparar
    material: str
    plastico: float | None         # fracción de plástico de la pieza impresa frente a la maciza
    grosor: float                  # 2·V/A, mm: el de toda la pieza, para el tamaño de la malla
    volumen: float
    esquinas: np.ndarray           # puntos de las esquinas vivas hacia dentro
    paredes: np.ndarray            # mm, lo fino que es el material en cada uno, sin pasar del grosor de la pieza
    sin_mirar: bool = False        # `aguanta` ha dejado sin calcular algo de esta pieza: puede haber un caso peor


class Lectura:
    """El proyecto leído por el camino de `aguanta` (sus funciones, sin cambiarlas) y sus filas."""

    def __init__(self, datos: Datos):
        try:
            pet = AP.leer(datos.trabajo(), datos.raiz)
            S, G = O._dependencias()
            pet.tension_v = O._tension_de_cargas(pet.cargas.camino)
            L = SO._leer(S, G, pet)
            cargas = O._cargas(pet, L)
            mats, tabla = O._materiales(pet)
            piezas = O._impresiones(pet, L, mats)
        except Parada as p:
            raise Fallo(p.codigo, mensaje(p.codigo, p.valores)) from None
        except PeticionMal as e:
            raise Fallo("has_changed", f"The project changed while it was being read: {e}.") from None
        self.S, self.L, self.pet = S, L, pet
        self.formas = {}
        solidos = {K.normal(e.ruta): e for e in pet.solidos}
        for p in L.c["parts"]:
            r = K.normal(p["solid"])
            if r not in self.formas:
                self.formas[r] = E._leer_step(S, solidos[r], p["solid"])
        em = E._modelo(G, L.c, L.fichas, self.formas, L.raices, L.moviles)
        g = np.asarray(cargas["gravity"]["direction"], dtype=float) * float(cargas["gravity"]["m_s2"])
        self.ctx = O.Contexto(pet, L, em, SO._masas(L), cargas, mats, tabla, piezas, g, O.COEFICIENTE_MIN,
                              O.PASO_SECCION_MM)
        self.casos = O._casos(self.ctx, {"cases": []})
        self.uniones, _ = O._uniones(self.ctx, G, self.casos)
        self.secciones, _, _, self.estaciones = O._secciones(self.ctx, self.casos)
        self.G = G

    def de_la_pieza(self, pid: str) -> dict:
        return next(p for p in self.L.c["parts"] if p["id"] == pid)

    def forma(self, pid: str):
        return self.formas[K.normal(self.de_la_pieza(pid)["solid"])]

    def step(self, pid: str):
        r = K.normal(self.de_la_pieza(pid)["solid"])
        return next(e for e in self.pet.solidos if K.normal(e.ruta) == r)

    def sin_mirar(self, pid: str) -> bool:
        """¿Ha dejado `aguanta` sin calcular una zona de esta pieza que puede mandar (D-173), otra cosa suya, o un caso
        entero (sin `pieza` ni `cut`)?"""
        return any(z["part"] == pid for z in self.ctx.zonas) or \
            any(x["type"] in SIN_CALCULAR and pid in (x["cut"] if "cut" in x else [x.get("part", pid)])
                for x in self.ctx.a_mirar)

    def ordenados(self, pid: str) -> list:
        """[(coeficiente, caso, dónde)] de los casos con alguna fila de la pieza, el peor primero."""
        peor: dict = {}
        for f in self.uniones + self.secciones:
            if f.get("part") != pid or f.get("safety_factor") is None or f.get("by") == "rule":
                continue
            if f["case"] not in peor or f["safety_factor"] < peor[f["case"]][0]:
                donde = f"{f['mode'].replace('_', ' ')} in {f['connection']}" if "mode" in f else \
                    f"the section at {_num(round(f['s_mm'], 1))} mm"
                peor[f["case"]] = (f["safety_factor"], donde)
        casos = {c.id: c for c in self.casos}
        return sorted(((v[0], casos[k], v[1]) for k, v in peor.items()), key=lambda x: x[0])


def plantear(lec: Lectura, pid: str) -> Planteo:
    """El peor caso de la pieza, planteado. Si no se puede, no hay otro que valga: se dice por qué y qué falta."""
    if pid == lec.L.c.get("base"):
        raise Fallo("part_not_held_anywhere", f"{pid} is the base of the assembly, and the assembly does not say where it is held: "
                                          f"depending on where, the stress would be different. Add to the assembly what "
                                          f"it is screwed to, with its screws, and make that the base.")
    casos = lec.ordenados(pid)
    if not casos:
        raise Fallo("no_loads", f"No force that TALOS knows of reaches {pid}: it is not screwed to anything or its "
                                  "connections cannot be calculated.")
    coef, caso, donde = casos[0]
    try:
        p = _caso(lec, pid, caso)
    except Fallo as e:
        raise type(e)(e.codigo, f"{pid} cannot be calculated in its worst case, {_caso_en_llano(lec, caso)}: {e.texto} The other "
                                "cases are milder and would be misleading, so none is shown.") from None
    p.sin_mirar = lec.sin_mirar(pid)
    p.porque = f"the worst of those that “Holds” {'could calculate' if p.sin_mirar else 'looks at'} in this part " \
               f"(safety factor {_num(round(coef, 2))}, {donde})"
    p.supuestos[:0] = [f"Case: {_caso_en_llano(lec, caso)}; it is {p.porque}."]
    return p


def _caso_en_llano(lec: Lectura, caso) -> str:
    grados = ", ".join(f"{j} at {_num(round(a, 1))}°" for j, a in caso.postura.items())
    if caso.delta is not None:
        par = next(x["stall_torque_nm"] for x in lec.ctx.cargas["joints"] if x["id"] == caso.junta)
        return f"{caso.junta} jammed and its motor pushing as hard as it can, {_num(round(par, 3))} N·m ({caso.id}, {grados})"
    return f"still, holding in the worst pose of {caso.junta} ({caso.id}, {grados})"


def _caso(lec: Lectura, pid: str, caso) -> Planteo:
    ctx, L, em = lec.ctx, lec.L, lec.ctx.em
    P = CI.Postura(L.cuerpos, caso.postura)
    cuerpo = L.cuerpo(pid)
    col = lec.de_la_pieza(pid)["placement"]
    R, t = M.rotacion(col), np.asarray(col["position_mm"], dtype=float)

    def punto(p):                  # del conjunto con las juntas a cero al sólido
        return R.T @ (np.asarray(p, dtype=float) - t)

    def vector(v):
        return R.T @ np.asarray(v, dtype=float)

    cortes = {tuple(k["between"]): k for k in caso.cortes_secciones}
    cortes.update({tuple(k["between"]): k for k in caso.cortes_uniones})
    cortes = [k for k in cortes.values() if pid in k["between"]]
    if any(k["statically_indeterminate"] for k in cortes):
        raise Fallo("statically_indeterminate", f"{pid} is joined to the rest by two paths and TALOS does not know how much goes through each.")
    grupos: dict = {}

    def grupo(k) -> Grupo:
        otro = next(x for x in k["between"] if x != pid)
        cu = O._cuerpo_del_corte(L, k)
        s = 1.0 if k["on_body"] == pid else -1.0
        g = Grupo(otro, punto(P.a_cero(cu, k["point_mm"])), [])
        F = s * vector(P.vector_a_cero(cu, k["force_n"]))
        Mo = s * vector(P.vector_a_cero(cu, k["moment_nm"])) * 1000
        if k["on_body"] == pid:
            g.esperada = (F, Mo)
        else:
            g.fuerza, g.momento = F, Mo
        for i in k["interfaces"]:
            tornillos = [x for x in (_tornillo(lec, uid, pid, punto, vector) for uid in i["connections"]) if x is not None]
            g.tornillos += tornillos
            if len(k["interfaces"]) > 1 and k["joint"] is not None and i["component_part"] != "output":
                q, e = P.ejes[k["joint"]]
                g.libres += tornillos
                g.punto_eje, g.eje = punto(P.a_cero(cu, q)), vector(P.vector_a_cero(cu, e))
        if not g.tornillos:
            raise Fallo("screws_outside", f"the screws that join {pid} and {otro} do not go through its material: check their "
                                             "positions in the assembly.")
        grupos[tuple(k["between"])] = g
        return g

    de_aqui = [grupo(k) for k in cortes if k["on_body"] == pid]
    empujan = [grupo(k) for k in cortes if k["on_body"] != pid]
    if len(de_aqui) != 1:
        raise Fallo("not_held", f"it is not known where {pid} is held, because it does not hang from just one thing.")
    tramo = O._tramo(ctx, pid)
    supuestos, flechas, puntos = [], [], []
    g0 = vector(P.vector_a_cero(cuerpo, ctx.g))

    # El peso y las cargas declaradas en la pieza
    peso = np.zeros(3)
    por_union = {x.id: g for g in grupos.values() for x in g.tornillos}
    centro = None
    cargas = []
    for m in ctx.masas:
        if m.nodo != pid:
            continue
        f, c = m.masa_g / 1000 * g0, punto(m.centro_mm)
        if m.tipo == "part":
            peso, centro = f, c
        elif m.tipo == "payload":
            cargas.append((m, f, c))
        elif m.id in por_union:
            g = por_union[m.id]
            g.fuerza = g.fuerza + f
            g.momento = g.momento + np.cross(c - g.punto, f)
        else:
            peso = peso + f        # un tornillo cuya zona no está: con el peso de la pieza

    sujecion = de_aqui[0]
    desde = sujecion.punto
    libre = f"; {len(sujecion.libres)} of them, at the idler, let it turn" if sujecion.libres else ""
    supuestos.append(f"Held by its {len(sujecion.tornillos)} screws to {sujecion.nombre}, which is taken as rigid{libre}.")
    if sujecion.libres:
        supuestos.append("The idler is taken without play. If it has any, the part is held only by the output: the stress and "
                         "the displacement go up, by how much is not calculated.")

    def hacia(p):
        if tramo is not None:
            return vector(tramo.u)
        d = p - desde
        n = float(np.linalg.norm(d))
        return d / n if n > 1e-6 else np.array([0.0, 0, 1])

    for g in empujan:
        flechas += _flechas(g.nombre, g.punto, g.fuerza, g.momento)
    if empujan:
        otros = " and ".join(dict.fromkeys(g.nombre for g in empujan))
        supuestos.append(f"What hangs pushes through the screws of {otros}, taken as rigid.")
    for m, f, c in cargas:
        puntos.append(Punto(m.id, c, hacia(c), f, np.zeros(3)))
        flechas.append(Flecha("force", c, f, "N", f"{_num(round(float(np.linalg.norm(f)), 3))} N: {m.id}, "
                                                   f"{_num(m.masa_g)} g"))
        supuestos.append(f"{m.id} ({_num(m.masa_g)} g) enters spread over the section of the part at its height.")

    # Lo que tiene que hacer la sujeción es su corte del fichero de cargas. Trabada, el par que sobra sale por el tope, que
    # no está en el proyecto
    if not _cuadra(sujecion, caso, pid, peso, centro, empujan, puntos):
        par = _par_del_tope(L, P, vector, caso, pid)
        if par is None:
            raise no_cuadra(pid, caso)
        if tramo is None:
            raise Fallo("unknown_stop", f"the project does not say what {pid} hits when it jams. The assembly is missing "
                                            f"what is attached to {pid} at its other side, with its screws.")
        x = max(tramo.extremos, key=lambda y: np.linalg.norm(punto(y["point"]) - desde))
        lejos = punto(x["point"])
        g = next((por_union[y] for y in x["connections"] if y in por_union), None)
        mio = next((y for y in puntos if np.linalg.norm(y.punto - lejos) < 1e-6), None)
        if g is not None and g is not sujecion:
            g.momento = g.momento + par
        elif mio is not None:
            mio.momento = mio.momento + par
        else:
            puntos.append(Punto("stop", lejos, hacia(lejos), np.zeros(3), par))
        if not _cuadra(sujecion, caso, pid, peso, centro, empujan, puntos):
            raise no_cuadra(pid, caso)
        nm = _num(round(float(np.linalg.norm(par)) / 1000, 3))
        flechas.append(Flecha("torque", lejos, par / 1000, "N·m", f"{nm} N·m: the stop that jams it (assumed)"))
        supuestos.append(f"The stop that jams it is not in the project: its torque ({nm} N·m) leaves through the end of the "
                         "part, as “Holds” assumes.")

    x = lec.S.medidas(lec.forma(pid))
    volumen, area = x["volume_mm3"], x["area_mm2"]
    grosor = 2 * volumen / area
    for q in puntos:
        q.pared = min(grosor, _pared_en(lec.forma(pid), q.punto, q.hacia))
    esquinas, paredes = vivas(lec.forma(pid))
    pz = ctx.piezas[pid]
    return Planteo(pid, caso.id, caso.tipo, caso.junta, "", sujecion, empujan, puntos, peso, flechas, supuestos,
                   _seccion(lec, pid, caso, punto, vector), pz.material.clave,
                   _plastico(lec, pid, volumen), grosor, volumen, esquinas, np.minimum(paredes, grosor))


def _pared_en(forma, punto, hacia) -> float:
    """La pared de la pieza a la altura de una carga, mm: 2·área/contorno de su sección perpendicular a `hacia` (en una
    placa, casi su grueso), la más fina de los trozos que quedan junto al punto. Si a esa altura no hay pieza (la carga
    cuelga más allá de su punta), la de su extremo."""
    import cadquery as cq
    pieza = cq.Shape.cast(forma)
    caja = pieza.BoundingBox()
    lado = 4 * (caja.DiagonalLength + float(np.linalg.norm(np.array(caja.center.toTuple()) - punto)))
    vertices, _ = pieza.tessellate(0.1)
    s = (np.array([v.toTuple() for v in vertices]) - punto) @ hacia
    s = float(np.clip(0.0, s.min() + JUNTO_AL_EXTREMO_MM, s.max() - JUNTO_AL_EXTREMO_MM))
    plano = cq.Face.makePlane(lado, lado, cq.Vector(*map(float, punto + s * hacia)), cq.Vector(*map(float, hacia)))
    aqui = cq.Vertex.makeVertex(*map(float, punto))
    trozos = [(f.distance(aqui), 2 * f.Area() / sum(e.Length() for e in f.Edges())) for f in plano.intersect(pieza).Faces()]
    if not trozos:
        raise Fallo("load_outside", "A load is outside the part.")
    cerca = min(d for d, _ in trozos)
    return min(g for d, g in trozos if d <= cerca + JUNTO_MM)


def _tornillo(lec: Lectura, uid: str, pid: str, punto, vector) -> Tornillo | None:
    em = lec.ctx.em
    d, largo, p, eje = em.tornillos[uid]
    _, tramo, _ = E._perfil(lec.G, em, uid, pid)
    if tramo is None:
        return None
    a, b = max(tramo[0], 0.0), min(tramo[1], largo)
    if b - a <= 0:
        return None
    return Tornillo(uid, punto(p), vector(eje), a, b, float(em.cabezas[uid][1] or ER.CABEZA_D * d) / 2)


def _flechas(nombre: str, punto, F, Mo) -> list:
    f, m = float(np.linalg.norm(F)), float(np.linalg.norm(Mo)) / 1000
    out = []
    if f > 1e-4:
        out.append(Flecha("force", punto, F, "N", f"{_num(round(f, 3))} N: what comes through {nombre}"))
    if m > 1e-5:
        out.append(Flecha("torque", punto, Mo / 1000, "N·m", f"{_num(round(m, 3))} N·m: what comes through {nombre}"))
    return out


def no_cuadra(pid: str, caso) -> Fallo:
    return Fallo("mismatch", f"what reaches {pid} does not match the loads of “Stands” ({caso.id}): either someone has changed "
                              "that file, or it is a case that TALOS cannot set up.")


def _par_del_tope(L, P, vector, caso, pid: str) -> np.ndarray | None:
    """El par (N·mm, sobre la pieza) que falta para el equilibrio con la junta trabada: lo que sube el corte del que cuelga
    de sostener a trabada, con el signo cambiado."""
    def de(cortes):
        return next((k for k in cortes if k["on_body"] == pid), None)
    trabada, quieta = de(caso.cortes_uniones), de(caso.cortes_secciones)
    if caso.delta is None or trabada is None or quieta is None:
        return None
    sobra = np.asarray(trabada["moment_nm"], dtype=float) - np.asarray(quieta["moment_nm"], dtype=float)
    return -vector(P.vector_a_cero(O._cuerpo_del_corte(L, quieta), sobra)) * 1000


def _cuadra(s: Grupo, caso, pid: str, peso, centro, empujan: list, puntos: list) -> bool:
    """¿La suma de todo lo que llega a la pieza es lo que su sujeción hace según el corte del fichero de cargas? En un corte
    construido por `aguanta` (el par del tope camino de la base, con el signo que más carga) solo cuentan los módulos."""
    F, Mo = s.fuerza.copy(), s.momento.copy()
    fuerzas = [(g.punto, g.fuerza, g.momento) for g in empujan] + [(p.punto, p.fuerza, p.momento) for p in puntos]
    if centro is not None:
        fuerzas.append((centro, peso, np.zeros(3)))
    for p, f, m in fuerzas:
        F = F + f
        Mo = Mo + m + np.cross(p - s.punto, f)
    eF, eM = s.esperada
    dF, dM = np.linalg.norm(F + eF), np.linalg.norm(Mo + eM)
    if any(k["on_body"] == pid for k in caso.construidos):
        dM = min(dM, abs(np.linalg.norm(Mo) - np.linalg.norm(eM)))
    tope_f = COTEJO * max(np.linalg.norm(eF), max((np.linalg.norm(f) for _, f, _ in fuerzas), default=0)) + 1e-6
    tope_m = COTEJO * max(np.linalg.norm(eM), max((np.linalg.norm(m) for _, _, m in fuerzas), default=0)) + 1e-3
    return bool(dF <= tope_f and dM <= tope_m)


def _plastico(lec: Lectura, pid: str, volumen: float) -> float | None:
    """Gramos del laminado entre los que pesaría maciza (con la densidad del filamento de su recibo de impresión)."""
    ctx = lec.ctx
    ruta = ctx.piezas[pid].impresion
    e = next(x for x in lec.pet.impresiones if x.ruta == ruta)
    imp = json.loads(e.camino.read_bytes().decode("utf-8"))["data"].get("print_settings") or {}
    densidad = (imp.get("material") or {}).get("density_g_cm3") if isinstance(imp.get("material"), dict) else None
    densidad = densidad[0] if isinstance(densidad, list) and densidad else densidad
    gramos = next(m.masa_g for m in ctx.masas if m.tipo == "part" and m.nodo == pid)
    if not K.numero(densidad) or densidad <= 0:
        return None
    return gramos / (densidad * volumen / 1000)


def _seccion(lec: Lectura, pid: str, caso, punto, vector) -> dict | None:
    """La peor sección de `aguanta` de la pieza en ese caso, en el sistema de la pieza, con su tensión si fuera maciza."""
    fila = next((f for f in lec.secciones if f["part"] == pid and f["case"] == caso.id and f["status"] == "calculated"),
                None)
    if fila is None or fila["sigma_mpa"] is None:
        return None
    _, filas = lec.estaciones[pid][caso.id]
    f = next(x for x in filas if x["factor"] is not None and math.isclose(O._r(x["s_mm"]), fila["s_mm"])
             and np.allclose(O._rv(x["point_mm"]), fila["point_mm"]) and math.isclose(O._r(x["sigma_mpa"]), fila["sigma_mpa"]))
    return {"point": punto(fila["point_mm"]), "normal": vector(fila["u"]), "s_mm": fila["s_mm"], "branches": fila["branches"],
            "sigma_mpa": fila["sigma_mpa"], "solid_sigma_mpa": float(f["solid_sigma"]), "section": fila["section"],
            "moment_nm": fila["m_nm"], "area_mm2": fila["area_mm2"], "safety_factor": fila["safety_factor"],
            "goes_up": O._por_que_sube(fila)}
