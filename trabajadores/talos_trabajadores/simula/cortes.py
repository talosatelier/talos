"""Lo que pasa por cada corte entre cuerpos, por estática, y el fichero de cargas (`talos-cargas/1`).

Un corte es el conjunto de uniones que juntan dos cuerpos (`entre`). Los nodos de la estática son las piezas y las
partes de cada componente (`cuerpo`, `salida`, `apoyo`); las aristas, las uniones (entre los nodos de su `une`, en la
parte de la fijación donde rosca) y, dentro de cada componente, su cuerpo con su salida y su apoyo. Quitar las uniones
del corte deja un lado unido a la base y otro colgado: lo colgado recibe por el corte, del otro cuerpo, lo que equilibra
su peso. Si no queda nada colgado (hay otro camino a la base), el corte es hiperestático y no se calcula.

Fuerza (N) y momento (N·m, respecto a `punto_mm`, el centro de las posiciones de sus uniones) son lo que recibe `sobre`
(el cuerpo del lado colgado) de `de`, en el sistema del conjunto y en la postura del caso. `momento_eje_nm`: en el
corte con la salida de un actuador, la componente a lo largo del eje de su junta, respecto a la recta del eje: es el
par que hace el actuador (el de `mj_inverse`)."""

from __future__ import annotations

import numpy as np

from ..comun.ficha import PARTES
from . import modelo as MO

FORMATO = "talos-cargas/1"
DECIMALES = 9

NO_CUBRE = [
    "impacts, starts and stops: it is not integrated over time; there are only cases of holding still (`mantenida`) "
    "and of pushing while jammed (`breve`), and none `repetida` or `golpe`",
    "the worst pose of a joint that others influence is searched for, not proved (the simula receipt says whether its "
    "safe bound proves it); `par_por_angulo` is the sweep of the joint with the others in the pose found, and its "
    "maximum may end up slightly below `par_max_nm`",
    "the split between two interfaces of the same cut (a servo's output plate and idler wheel): it is statically "
    "indeterminate; the sum over the whole cut is given, and the torque along the axis goes whole through the output "
    "(the idler wheel turns freely)",
    "the split between the connections of one interface (each screw)",
    "in `bloqueo_<junta>`, only the cut with the actuator's output, and the reaction of the stop is MISSING (stall "
    "torque divided by the lever arm of the stop), which the assembly does not declare: its force is only that of the "
    "weight; what goes through the other cuts is not calculated",
    "an actuator without connections to its parent or its child: on that side there is no cut (it goes in the "
    "receipt's `a_mirar`)",
    "statically indeterminate cuts (a body connected to the base by two paths): they go with `hiperestatico` and "
    "without forces",
    "friction, backlash and elasticity of the gearbox and of the parts",
    "the heat of the motor while holding: the stall torque is instantaneous, not continuous",
    "nothing is assembled or weighed for real: masses from slicing, from the datasheets and assumed",
]


def _r(x) -> float:
    return round(float(x), DECIMALES) + 0.0


def _rv(v) -> list:
    return [_r(x) for x in v]


class Grafo:
    def __init__(self, c: dict, fichas: dict, nodo):
        """`nodo(x, u=None)`: el nodo de un cuerpo del conjunto (la parte de la fijación si la unión rosca en él)."""
        self.c, self.fichas, self.nodo = c, fichas, nodo
        self.nodos = [p["id"] for p in c["piezas"]] + [f"{k}.{p}" for k in fichas for p in PARTES]
        self.internas = [(f"{k}.cuerpo", f"{k}.{p}") for k in fichas for p in PARTES[1:]]
        self.uniones = {u["id"]: u for u in c.get("uniones", [])}
        self.base = nodo(c["base"])
        # el actuador va con un lado de su junta (su cuerpo: `actuador_cuerpo_en`, de serie el padre) y con el otro (su
        # salida y su apoyo) como en los grupos de encaja. Si esa parte
        # del actuador ya llega a ese cuerpo por uniones (y por dentro de los componentes que no son actuadores: un
        # soporte, un adaptador), no hace falta nada. Si no llega, el conjunto no dice por dónde agarran: van juntos
        # sin corte que calcular por ese lado (sin_uniones: [(junta, «padre»|«hijo», cuerpo)])
        actuadores = {j["actuador"] for j in c.get("juntas", []) if j.get("actuador")}
        rigidas = [(a, b) for a, b in self.internas if a.split(".")[0] not in actuadores]
        v = self._vecinos(set(), rigidas)
        self.sin_uniones = []
        for j in c.get("juntas", []):
            a = j.get("actuador")
            if a is None:
                continue
            cuerpo_en = j.get("actuador_cuerpo_en", "padre")
            otro = "hijo" if cuerpo_en == "padre" else "padre"
            for cuerpo, partes, lado in ((j[cuerpo_en], ("cuerpo",), cuerpo_en), (j[otro], ("salida", "apoyo"), otro)):
                if nodo(cuerpo) not in _alcanza(v, [f"{a}.{p}" for p in partes]):
                    self.internas.append((nodo(cuerpo), f"{a}.{partes[0]}"))
                    self.sin_uniones.append((j["id"], lado, cuerpo))

    def _vecinos(self, sin: set, internas: list | None = None) -> dict:
        v = {n: set() for n in self.nodos}
        for a, b in (self.internas if internas is None else internas):
            v[a].add(b)
            v[b].add(a)
        for ident, u in self.uniones.items():
            if ident in sin:
                continue
            ns = [self.nodo(x, u) for x in u["une"]]
            for a in ns:
                for b in ns:
                    if a != b:
                        v[a].add(b)
        return v

    def colgado(self, sin: set) -> set:
        """Los nodos que dejan de llegar a la base sin las uniones `sin`."""
        return set(self.nodos) - _alcanza(self._vecinos(sin), [self.base])

    def cortes(self) -> list:
        """[(a, b, [uniones])] por cada par de cuerpos que juntan una o más uniones, en el orden del conjunto."""
        out: dict = {}
        for u in self.c.get("uniones", []):
            une = u["une"]
            for i, a in enumerate(une):
                for b in une[i + 1:]:
                    out.setdefault((a, b), []).append(u["id"])
        return [(a, b, us) for (a, b), us in out.items()]

    def de_cuerpo(self, x: str) -> set:
        return {f"{x}.{p}" for p in PARTES} if x in self.fichas else {x}


def _alcanza(v: dict, desde: list) -> set:
    vistos, pila = set(), list(desde)
    while pila:
        n = pila.pop()
        if n not in vistos:
            vistos.add(n)
            pila.extend(v[n])
    return vistos


def _parte(grafo: Grafo, u: dict, a: str, b: str):
    """La parte del componente del corte donde agarra la unión: la de su fijación si rosca en él; si no, su cuerpo;
    None si ninguno de los dos es un componente."""
    comp = next((x for x in reversed(u["une"]) if x in (a, b) and x in grafo.fichas), None)
    if comp is None:
        return None
    if "fijacion" in u and u["une"][-1] == comp:
        return next(f["en"] for f in grafo.fichas[comp]["fijaciones"] if f["id"] == u["fijacion"])
    return "cuerpo"


class Estatica:
    def __init__(self, grafo: Grafo, masas: list, cuerpo_de_nodo: dict, gravedad, actuadores: dict):
        """`cuerpo_de_nodo`: nodo (o id de unión) → cuerpo de MuJoCo; `actuadores`: componente → junta que mueve."""
        g = np.asarray(gravedad, dtype=float)
        self.g = g / np.linalg.norm(g) * MO.G0
        self.grafo, self.masas, self.cuerpo_de, self.actuadores = grafo, masas, cuerpo_de_nodo, actuadores
        self.lista = []
        for a, b, us in grafo.cortes():
            colgado = grafo.colgado(set(us))
            interfaces: dict = {}
            for ident in us:
                interfaces.setdefault(_parte(grafo, grafo.uniones[ident], a, b), []).append(ident)
            if not colgado:
                sobre = de = None
            else:
                sobre = a if grafo.de_cuerpo(a) & colgado else b
                de = b if sobre == a else a
            junta = None
            for comp in (a, b):
                if comp in actuadores and "salida" in interfaces:
                    junta = actuadores[comp]
            self.lista.append({"entre": [a, b], "uniones": us, "colgado": colgado, "sobre": sobre, "de": de,
                               "interfaces": [{"parte": p, "uniones": x} for p, x in interfaces.items()],
                               "junta": junta})

    def corte(self, k: dict, postura: MO.Postura, bloqueo: float | None = None) -> dict:
        """El corte `k` en la postura. `bloqueo` (N·m, con signo): la junta trabada y el actuador empujando con ese
        par: a lo largo del eje (respecto a su recta) pasa solo él, y no el del peso (el resto lo toma el tope)."""
        puntos = [postura.punto(self.cuerpo_de[u], self.grafo.uniones[u]["posicion_mm"]) for u in k["uniones"]]
        p0 = np.mean(puntos, axis=0)
        out = {"entre": k["entre"], "sobre": k["sobre"], "de": k["de"], "interfaces": k["interfaces"],
               "punto_mm": _rv(p0), "hiperestatico": not k["colgado"], "fuerza_n": None, "momento_nm": None,
               "junta": k["junta"], "momento_eje_nm": None, "cuelgan": []}
        if not k["colgado"]:
            return out
        F, M = np.zeros(3), np.zeros(3)
        cuelgan = [m for m in self.masas if m.nodo in k["colgado"]]
        for m in cuelgan:
            r = postura.punto(m.cuerpo, m.centro_mm)
            f = m.masa_g / 1000 * self.g
            F -= f
            M -= np.cross((r - p0) / 1000, f)
        if k["junta"] is not None:
            q, e = postura.ejes[k["junta"]]
            eje = -sum(float(e @ np.cross((postura.punto(m.cuerpo, m.centro_mm) - q) / 1000, m.masa_g / 1000 * self.g))
                       for m in cuelgan)
            if bloqueo is not None:
                M = M + (bloqueo - eje) * e
                eje = bloqueo
            out["momento_eje_nm"] = _r(eje)
        out["fuerza_n"], out["momento_nm"] = _rv(F), _rv(M)
        out["cuelgan"] = [m.id for m in cuelgan]
        return out

    def con_salida(self, junta: str) -> list:
        return [k for k in self.lista if k["junta"] == junta]
