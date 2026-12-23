"""La operación «simula»: lo que recibe el trabajador (`talos-job/1`) → su recibo (`talos-receipt/1` sin
`job_id`, `contexto` ni `entradas`, que pone el núcleo). Deja en `output/` el MJCF (`model.xml`) y el fichero de
cargas (`loads.json`); en el recibo van con su ruta relativa a `context.detail_path` (`output/…`) y su huella.

Paran, por este orden (los rechazos no concurren):
1. Forma de la petición: PeticionMal, sin recibo. Sin cadquery o sin mujoco: SinDependencia, sin recibo.
2. El conjunto solo (el mismo camino que `encaja`: conjunto.validar; sin `base`; gravedad nula) → invalid_assembly.
   Sin juntas → no_joints. Una junta sin `actuador` → invalid_assembly. Una ruta que nombra y no llega →
   reference_without_input.
3. Las fichas: rota → invalid_datasheet (se miran todas antes que los actuadores); la del actuador de una junta sin bloque
   `actuador`, sin eje o sin par de bloqueo → datasheet_without_actuator; lo que el conjunto pide de ellas y los grupos
   rígidos (encaja: el eje de la junta es el de su actuador, cada junta mueve algo), que las juntas formen un árbol
   desde la base y que ningún cuerpo se llame «world» → invalid_assembly. Este invalid_assembly va DESPUÉS de los de
   ficha: en PRECEDENCIA, invalid_assembly va primero por el del punto 2.
4. El STEP de cada pieza, un sólido cerrado → si no (o si es un STL), unreadable_solid.
5. Las medidas: un recibo de `measure` como lo publica el núcleo (con la huella de su sólido en `entradas`) → si no,
   invalid_measure_receipt; de un sólido que no es ninguna pieza → measure_receipt_of_another_solid; una pieza sin medida con masa del
   laminado → part_without_mass (nada se estima).
6. Los datos de ficha que hacen falta (masa, par de bloqueo a la tensión pedida o a una inferior) → incomplete_datasheet.
7. El MJCF: MuJoCo no lo carga → model_does_not_load; su masa no es la suma de las masas → mass_mismatch.
Después, la peor postura de cada junta (postura.py: exacta con una junta sola; buscada, con su cota segura, si
influyen otras) y el veredicto con la junta más justa (margen = par de bloqueo / par máximo encontrado): < 1
not_enough_torque; < margen_minimo low_torque_margin; si hay algo en datos.a_mirar (una peor postura que la cota no demuestra,
un actuador sin uniones, un dato de ficha usado sin medir, una masa supuesta de lo que se mueve, avisos de MuJoCo),
enough_torque_unverified; si no, sostiene."""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from ..comun.ficha import _unir, leer_ficha, solidos_de_ficha
from ..comun.peticion import SALIDA
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..puerta.comun import _fmt as _num
from . import cortes as CO
from . import masas as M
from . import modelo as MO
from . import peticion, recibo
from . import postura as PO
from .codigos import CODIGOS, PRECEDENCIA, Parada, mensaje

ETAPAS = 6
MODELO = "model.xml"
CARGAS = "loads.json"
TENSION_IGUAL = 1e-9               # V: dos tensiones a menos de esto son la misma fila


class SinDependencia(RuntimeError):
    """cadquery (OCP) o mujoco no están instalados: fallo de instalación, sin recibo."""


def _dependencias():
    try:
        from ..comun import solido
        from ..encaja import geometria
        import mujoco  # noqa: F401
    except ImportError as e:
        raise SinDependencia(f"{e.name or e} is missing: it is in workers/pyproject.toml and "
                             "workers/probar.sh sets up the environment") from e
    return solido, geometria


@dataclass
class Lectura:
    c: dict
    fichas: dict                   # componente → ficha
    rutas: dict                    # componente → ruta de su ficha
    raices: dict
    moviles: dict
    cuerpos: dict                  # nombre → modelo.Cuerpo
    medidas: dict                  # pieza → (datos del recibo de medir, ruta de la medida)
    bloqueos: dict                 # junta → {par, estado, origen, tension_v, fila_v}
    tension: dict                  # para umbrales

    def nodo(self, x: str, u: dict | None = None) -> str:
        return E._nodo(self.c, self.fichas, x, u)

    def cuerpo(self, nodo: str) -> str:
        return self.cuerpo_de_raiz[self.raices[nodo]]

    @property
    def cuerpo_de_raiz(self) -> dict:
        return {cu.raiz: cu.nombre for cu in self.cuerpos.values()}


def simula(trabajo: dict, carpeta_base: Path, salida: Path, *, progreso=None) -> dict:
    """Valida la petición, lee el conjunto, sus fichas, sus sólidos y sus medidas, monta el modelo, barre cada junta y
    devuelve el recibo. PeticionMal, SinDependencia y KeyboardInterrupt salen sin recibo."""
    avisa = progreso or (lambda etapa, de, texto: None)
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    avisa(1, ETAPAS, "checking the request")
    pet = peticion.leer(trabajo, Path(carpeta_base))
    S, G = _dependencias()
    datos = {"mjcf": None, "total_mass_g": None, "masses": [], "joints": [], "loads": None, "to_review": []}
    L = None
    try:
        avisa(2, ETAPAS, "reading the assembly, the datasheets, the solids and the measurements")
        L = _leer(S, G, pet)
        avisa(3, ETAPAS, "masses and MuJoCo model")
        masas = _masas(L)
        datos["masses"] = [m.fila() for m in masas]
        datos["total_mass_g"] = M._r(sum(m.masa_g for m in masas))
        xml = MO.mjcf(L.c["name"], L.cuerpos, masas, L.c.get("gravity", [0, 0, -1]),
                      {j: b["torque"] for j, b in L.bloqueos.items()})
        datos["mjcf"] = _escribir(salida, MODELO, xml.encode("utf-8"))
        avisos: list = []
        model = MO.cargar(xml, avisos)
        total, del_modelo = sum(m.masa_g for m in masas), MO.masa_g(model)
        if abs(del_modelo - total) > recibo.TOLERANCIA_MASA * total:
            raise Parada("mass_mismatch", model=_num(del_modelo), receipts=_num(total))
    except Parada as p:
        avisa(ETAPAS, ETAPAS, "writing the receipt")
        return _recibo(trabajo, pet, p.codigo, p.valores, datos, L, None)
    avisa(4, ETAPAS, "searching for the worst pose of each joint (mj_inverse)")
    sim = MO.Simulador(model, avisos)
    paso = pet.paso_grados if pet.paso_grados is not None else recibo.PASO_GRADOS
    margen_minimo = pet.margen_minimo if pet.margen_minimo is not None else recibo.MARGEN_MINIMO
    buscador = PO.Buscador(sim, L.cuerpos, L.c["joints"], masas, paso)
    tablas = _peores(L, buscador, paso, datos)
    avisa(5, ETAPAS, "cuts and loads file")
    grafo = CO.Grafo(L.c, L.fichas, L.nodo)
    estatica = CO.Estatica(grafo, masas, _cuerpo_de_nodo(L), L.c.get("gravity", [0, 0, -1]),
                           {j["actuator"]: j["id"] for j in L.c["joints"]})
    contenido = _fichero_de_cargas(pet, L, sim, estatica, tablas, datos, margen_minimo)
    datos["loads"] = _escribir(salida, CARGAS, contenido)
    datos["to_review"] = _sin_demostrar(datos, margen_minimo) + _sin_uniones(L, grafo) + _a_mirar(L, masas, pet) + [
        {"type": "mujoco_warning", "text": f"MuJoCo warns: {a}"} for a in dict.fromkeys(avisos)]
    avisa(6, ETAPAS, "writing the receipt")
    codigo, valores = _codigo(L, buscador, masas, datos, paso, margen_minimo, model)
    medido = {"bodies": len(L.cuerpos), "masses": len(masas), "step": paso,
              "poses": buscador.evaluaciones}
    return _recibo(trabajo, pet, codigo, valores, datos, L, medido)


# ------------------------------------------------------------------------------------------------------------------
# Leer y validar
# ------------------------------------------------------------------------------------------------------------------
def _leer(S, G, pet) -> Lectura:
    c = K.leer(pet.conjunto.camino)
    K.validar(c)
    if "base" not in c:
        raise K.mal("it has no base: simulate needs the body that stays fixed to the world")
    if "gravity" in c and not any(c["gravity"]):
        raise K.mal("gravity is the zero vector: simulate needs its direction")
    if not c.get("joints"):
        raise Parada("no_joints")
    for j in c["joints"]:
        if "actuator" not in j:
            raise K.mal(f"joint {j['id']} has no actuator: simulate needs the torque of what moves it")
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    entradas_ficha = {K.normal(e.ruta): e for e in pet.fichas}
    K.referencias(c, solidos, entradas_ficha)
    fichas, leidas, rutas = {}, {}, {}
    actuador_de = {j["actuator"]: j for j in c["joints"]}
    for comp in c.get("components", []):
        r = K.normal(comp["datasheet"])
        if r not in leidas:
            leidas[r] = leer_ficha(entradas_ficha[r].camino, comp["datasheet"])
        fichas[comp["id"]], rutas[comp["id"]] = leidas[r], comp["datasheet"]
    for r, f in leidas.items():
        ruta = next(rutas[k] for k in rutas if K.normal(rutas[k]) == r)
        E._validar_ficha(f, ruta)
        _validar_ficha(f, ruta)
    for comp, j in actuador_de.items():
        _con_actuador(fichas[comp], comp, j["id"])
    E._con_fichas(G, c, fichas, rutas)
    raices, moviles = E._grupos(c, fichas)
    cuerpos = MO.arbol(c, raices, lambda x: E._nodo(c, fichas, x))
    if "world" in cuerpos:
        raise K.mal("a body moved by a joint (or the base) is called “world”, the name MuJoCo keeps for the world: it "
                    "has to be given another id")
    huellas = {}
    for p in c["parts"]:
        r = K.normal(p["solid"])
        if r not in huellas:
            if r.lower().endswith(".stl"):     # F2b: simula (y aguanta, que lee por aquí) pide el STEP
                raise Parada("unreadable_solid", path=p["solid"],
                             reason="it is an STL mesh, and simulate and holds read each part as a STEP (an OCCT "
                                    "solid); only measure and fits read meshes")
            E._leer_step(S, solidos[r], p["solid"])
            huellas[r] = solidos[r].sha256
    medidas = _medidas(c, pet, huellas)
    bloqueos, tension = _bloqueos(c, fichas, pet.tension_v)
    for comp, f in fichas.items():
        if f["mass_g"]["value"] is None:
            raise Parada("incomplete_datasheet", component=comp, datum=f"the mass ({f['mass_g']['status']})")
    return Lectura(c, fichas, rutas, raices, moviles, cuerpos, medidas, bloqueos, tension)


def _con_actuador(f: dict, comp: str, junta: str):
    a = f.get("actuator")
    if not (isinstance(a, dict) and isinstance(a.get("axis"), dict) and isinstance(a.get("stall_torque"), list)
            and a["stall_torque"]):
        raise Parada("datasheet_without_actuator", component=comp, joint=junta)


def _validar_ficha(f: dict, ruta: str):
    """Lo que usa simula de la ficha además de lo que mira encaja: masa, centro de masas y el par de bloqueo."""
    E._dato(f.get("mass_g"), "mass_g", ruta, "positivo")
    if "center_of_mass_mm" in f:
        E._dato(f["center_of_mass_mm"], "center_of_mass_mm", ruta, "vec3")
    a = f.get("actuator")
    if not isinstance(a, dict):
        return
    filas = a.get("stall_torque")
    if not isinstance(filas, list):
        raise E._ficha_mal(ruta, "actuator.stall_torque is not a list")
    for i, fila in enumerate(filas):
        d = f"actuator.stall_torque[{i}]"
        if not (isinstance(fila, dict) and K.numero(fila.get("voltage_v")) and fila["voltage_v"] > 0):
            raise E._ficha_mal(ruta, f"{d}.voltage_v is not a number greater than 0")
        E._dato(fila.get("torque_nm"), f"{d}.torque_nm", ruta, "positivo")
        for k, otra in enumerate(filas[:i]):
            if abs(otra["voltage_v"] - fila["voltage_v"]) <= TENSION_IGUAL:
                raise E._ficha_mal(ruta, f"actuator.stall_torque[{k}] and [{i}] are for the same voltage "
                                         f"({_num(fila['voltage_v'])} V): it is not known which one is right")
    t = a.get("voltage_v")
    if isinstance(t, dict) and "recommended" in t:
        E._dato(t["recommended"], "actuator.voltage_v.recommended", ruta, "positivo")


def _medidas(c: dict, pet, huellas: dict) -> dict:
    """pieza → (datos del recibo de medir, ruta de la medida)."""
    por_huella: dict = {}
    for e in pet.medidas:
        def mala(motivo):
            return Parada("invalid_measure_receipt", path=e.ruta, reason=motivo)
        try:
            r = json.loads(e.camino.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise mala("it cannot be read as JSON") from None
        if not isinstance(r, dict) or r.get("format") != "talos-receipt/1":
            raise mala("it is not a talos-receipt/1 receipt")
        if r.get("command") != "measure":
            raise mala(f"it is a receipt of the command “{r.get('command')!s:.40}”, not of measure")
        entradas = r.get("inputs")
        solido = [x for x in entradas if isinstance(x, dict) and x.get("role") == "solid"] \
            if isinstance(entradas, list) else []
        if len(solido) != 1 or not isinstance(solido[0].get("sha256"), str):
            raise mala("it does not have the fingerprint of its solid in inputs: it is not the receipt the core "
                       "publishes")
        huella = solido[0]["sha256"]
        if huella in por_huella:
            raise mala(f"there are two measurements of the same solid ({por_huella[huella][1]} and {e.ruta})")
        if not isinstance(r.get("data"), dict):
            raise mala("it has no data")
        por_huella[huella] = (r, e.ruta)
    de_piezas = set(huellas.values())
    for huella, (r, ruta) in por_huella.items():
        if huella not in de_piezas:
            raise Parada("measure_receipt_of_another_solid", path=ruta)
    out = {}
    for p in c["parts"]:
        r, ruta = por_huella.get(huellas[K.normal(p["solid"])], (None, None))
        masa = (r or {}).get("data", {}).get("mass")
        if r is None or r.get("code") != "measured" or not isinstance(masa, dict) or masa.get("value_g") is None:
            raise Parada("part_without_mass", part=p["id"])
        d = r["data"]
        if not (K.numero(masa["value_g"]) and masa["value_g"] > 0 and K.es_vec3(d.get("center_mm"))
                and isinstance(d.get("inertia_per_mass_mm2"), list) and len(d["inertia_per_mass_mm2"]) == 3
                and all(K.es_vec3(f) for f in d["inertia_per_mass_mm2"])):
            raise Parada("invalid_measure_receipt", path=ruta, reason="its data do not have mass > 0, center_mm and "
                                                              "inertia_per_mass_mm2 with numbers")
        out[p["id"]] = (d, ruta)
    return out


def _bloqueos(c: dict, fichas: dict, pedida: float | None) -> tuple:
    """(junta → par de bloqueo con su origen, la tensión para umbrales)."""
    out, usadas = {}, []
    for j in c["joints"]:
        comp = j["actuator"]
        a = fichas[comp]["actuator"]
        if pedida is None:
            rec = (a.get("voltage_v") or {}).get("recommended")
            if not isinstance(rec, dict) or rec.get("value") is None:
                raise Parada("incomplete_datasheet", component=comp,
                             datum="the recommended voltage (the request does not give voltage_v)")
            t = float(rec["value"])
        else:
            t = pedida
        usadas.append(t)
        filas = sorted(a["stall_torque"], key=lambda f: f["voltage_v"])
        igual = [f for f in filas if abs(f["voltage_v"] - t) <= TENSION_IGUAL]
        debajo = [f for f in filas if f["voltage_v"] < t - TENSION_IGUAL]
        encima = [f for f in filas if f["voltage_v"] > t + TENSION_IGUAL]

        def con_par(f):
            if f["torque_nm"]["value"] is None:
                raise Parada("incomplete_datasheet", component=comp,
                             datum=f"the stall torque at {_num(f['voltage_v'])} V ({f['torque_nm']['status']})")
            return f
        if igual:
            fila = con_par(igual[0])
            origen = f"the {_num(fila['voltage_v'])} V row of the datasheet"
        elif not debajo:
            raise Parada("incomplete_datasheet", component=comp,
                         datum=f"the stall torque at {_num(t)} V or at a lower voltage (the lowest row is for "
                              f"{_num(filas[0]['voltage_v'])} V)")
        elif not encima:
            fila = con_par(debajo[-1])
            origen = (f"there is no row for {_num(t)} V: the one for {_num(fila['voltage_v'])} V, the highest in the "
                      "datasheet (above it, the torque is not in the datasheet)")
        else:
            fa, fb = con_par(debajo[-1]), con_par(encima[0])
            fila = fa if fa["torque_nm"]["value"] <= fb["torque_nm"]["value"] else fb
            origen = (f"there is no row for {_num(t)} V: the lower torque of the two rows around it "
                      f"({_num(fa['voltage_v'])} and {_num(fb['voltage_v'])} V), that of {_num(fila['voltage_v'])} V")
        par = fila["torque_nm"]
        tmax = ((a.get("voltage_v") or {}).get("max") or {}).get("value")
        out[j["id"]] = {"torque": float(par["value"]), "status": par["status"], "origin": origen, "voltage_v": t,
                        "row_v": fila["voltage_v"], "over_max": tmax is not None and t > tmax + TENSION_IGUAL,
                        "max_v": tmax}
    if pedida is not None:
        tension = {"value": pedida, "origin": "request", "detail": "voltage_v from the request"}
    else:
        valor = usadas[0] if len(set(usadas)) == 1 else {j["id"]: t for j, t in zip(c["joints"], usadas)}
        tension = {"value": valor, "origin": "derived",
                   "detail": "the recommended one in the datasheet of each actuator (the request does not give "
                              "voltage_v)"}
    return out, tension


# ------------------------------------------------------------------------------------------------------------------
# Masas
# ------------------------------------------------------------------------------------------------------------------
def _propiedades_de_formas(ficha: dict) -> dict:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    forma = _unir(list(solidos_de_ficha(ficha).values()))
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, g)
    v, c, m = g.Mass(), g.CentreOfMass(), g.MatrixOfInertia()
    return {"volume_mm3": v, "center_mm": [c.X(), c.Y(), c.Z()],
            "inertia_per_mass_mm2": [[m.Value(i, j) / v for j in (1, 2, 3)] for i in (1, 2, 3)]}


def _masas(L: Lectura) -> list:
    c = L.c
    base = L.raices[L.nodo(c["base"])]
    out = []
    for p in c["parts"]:
        d, ruta = L.medidas[p["id"]]
        out.append(M.pieza(p["id"], p["id"], L.cuerpo(p["id"]), p["placement"], d, ruta))
    for comp in c.get("components", []):
        nodo = f"{comp['id']}.body"
        out.append(M.componente(comp["id"], nodo, L.cuerpo(nodo), comp["placement"], L.fichas[comp["id"]],
                                L.rutas[comp["id"]], _propiedades_de_formas(L.fichas[comp["id"]])))
    piezas = {p["id"] for p in c["parts"]}
    for u in c.get("connections", []):
        d, largo = K.designacion(u["screw"]["designation"])
        x = next((y for y in reversed(u["joins"]) if y in piezas), u["joins"][-1])
        out.append(M.tornillo(u, L.nodo(x, u), L.cuerpo(u["id"]), d, largo, E._cabeza(u, d)))
    for k in c.get("payloads", []):
        nodo = L.nodo(k["on"])
        out.append(M.carga(k, nodo, L.cuerpo(nodo)))
    for m in out:
        m.mueve = L.raices[m.nodo] != base
    return out


def _cuerpo_de_nodo(L: Lectura) -> dict:
    return {n: L.cuerpo(n) for n in L.raices}


# ------------------------------------------------------------------------------------------------------------------
# Barrido, cortes y fichero de cargas
# ------------------------------------------------------------------------------------------------------------------
def _peores(L: Lectura, B: PO.Buscador, paso: float, datos: dict) -> dict:
    """junta → [(ángulo, par N·m)] (su barrido con las demás juntas en su peor postura), y una fila por junta en
    datos.juntas con la peor postura encontrada, la cota segura y cómo se buscó."""
    tablas = {}
    for j in L.c["joints"]:
        r = B.buscar(j["id"])
        tablas[j["id"]] = [(a, B.sim.par({**r.postura, j["id"]: a})[j["id"]])
                           for a in MO.angulos(j["limits_deg"], paso)]
        b = L.bloqueos[j["id"]]
        par = r.par
        margen = None if abs(par) < MO.PAR_CERO else b["torque"] / abs(par)
        margen_cota = None if r.cota < MO.PAR_CERO else b["torque"] / r.cota
        busqueda = {"method": r.metodo, "joints": r.juntas, "poses": r.posturas,
                    "steps_deg": r.pasos}
        if r.muestreo:
            busqueda["sample"] = (f"the grid with only limits and zero of {len(r.juntas)} joints goes over "
                                   f"{PO.POSTURAS_MAX} poses: {PO.POSTURAS_MAX} chosen with a fixed seed were looked "
                                   "at")
        datos["joints"].append({"id": j["id"], "actuator": j["actuator"], "max_torque_nm": CO._r(abs(par)),
                                "torque_nm": CO._r(par), "angle_deg": r.postura[j["id"]], "pose": r.postura,
                                "stall_torque_nm": b["torque"], "voltage_v": b["voltage_v"],
                                "stall_origin": b["origin"], "stall_status": b["status"],
                                "margin": None if margen is None else CO._r(margen),
                                "torque_bound_nm": CO._r(r.cota),
                                "margin_bound": None if margen_cota is None else CO._r(margen_cota),
                                "search": busqueda, "step_deg": paso, "poses": r.posturas})
    return tablas


def _fichero_de_cargas(pet, L: Lectura, sim: MO.Simulador, estatica: CO.Estatica, tablas: dict, datos: dict,
                       margen_minimo: float) -> bytes:
    g = np.asarray(L.c.get("gravity", [0, 0, -1]), dtype=float)
    casos, juntas = [], []
    sin_uniones = {}
    for jid, lado, cuerpo in estatica.grafo.sin_uniones:
        sin_uniones.setdefault(jid, []).append(f"`{lado}` ({cuerpo})")
    for fila in datos["joints"]:
        jid = fila["id"]
        j = next(x for x in L.c["joints"] if x["id"] == jid)
        postura = fila["pose"]
        p = sim.postura(postura)
        cortes = [estatica.corte(k, p) for k in estatica.lista]
        falta = ""
        if jid in sin_uniones:
            falta = (f"; {j['actuator']} has no connections with its {' or with its '.join(sin_uniones[jid])}: on that "
                     "side there is no cut to calculate")
        casos.append({"id": f"hold_{jid}", "type": "sustained", "joint": jid, "pose": postura,
                      "note": f"the worst pose of {jid} under gravity that simulate found (all the joints in `pose`; "
                              f"{fila['search']['method']}): the actuator gives {_num(fila['torque_nm'])} N·m to hold "
                              f"it still{falta}",
                      "cuts": cortes})
        par = fila["torque_nm"]
        signo = 1.0 if par >= 0 else -1.0
        bloqueo = fila["stall_torque_nm"]
        casos.append({"id": f"stall_{jid}", "type": "short_term", "joint": jid, "pose": postura,
                      "note": f"{jid} jammed in that pose and its actuator pushing with its stall torque "
                              f"({_num(bloqueo)} N·m) in the direction it holds in: only the cut with the actuator's "
                              "output; along the axis only the stall torque goes through (the rest is taken by the "
                              "stop). The reaction of the stop is MISSING (stall torque divided by the lever arm of "
                              "the stop), which the assembly does not declare: the force of the cut is only that of "
                              f"the weight{falta}",
                      "cuts": [estatica.corte(k, p, signo * bloqueo) for k in estatica.con_salida(jid)]})
        juntas.append({"id": jid, "actuator": j["actuator"],
                       "axis": {"point_mm": [float(x) for x in j["axis"]["point_mm"]],
                               "direction": [float(x) for x in j["axis"]["direction"]]},
                       "limits_deg": j["limits_deg"], "stall_torque_nm": bloqueo, "voltage_v": fila["voltage_v"],
                       "max_torque_nm": fila["max_torque_nm"], "angle_deg": fila["angle_deg"],
                       "torque_by_angle": [{"angle_deg": a, "torque_nm": CO._r(t)} for a, t in tablas[jid]]})
    uso = {k: pet.uso[k] for k in peticion.USO}
    contenido = {"format": CO.FORMATO, "assembly": {"path": pet.conjunto.ruta, "sha256": pet.conjunto.sha256},
                 "gravity": {"direction": [float(x) for x in g / np.linalg.norm(g)], "m_s2": MO.G0},
                 "voltage_v": L.tension["value"], "min_margin": margen_minimo,
                 "usage": {**uso, "undeclared": [k for k in peticion.USO if uso[k] is None]},
                 "joints": juntas, "cases": casos, "does_not_cover": CO.NO_CUBRE}
    return (json.dumps(contenido, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode("utf-8")


def _escribir(salida: Path, nombre: str, contenido: bytes) -> dict:
    destino = salida / nombre
    tmp = salida / f".{nombre}.tmp"
    tmp.write_bytes(contenido)
    os.replace(tmp, destino)
    return {"path": f"{SALIDA}/{nombre}", "sha256": hashlib.sha256(contenido).hexdigest()}


# ------------------------------------------------------------------------------------------------------------------
# A mirar, código y recibo
# ------------------------------------------------------------------------------------------------------------------
def _a_mirar(L: Lectura, masas: list, pet) -> list:
    """Lo que no deja dar «sostiene»: cada dato de ficha usado sin medir (par de bloqueo, masa, centro de masas), cada
    masa supuesta de un cuerpo que se mueve y una tensión por encima de la máxima de la ficha."""
    out = []
    for j in L.c["joints"]:
        b = L.bloqueos[j["id"]]
        if b["status"] != "measured":
            out.append({"type": "datasheet_not_measured", "component": j["actuator"], "datum": "stall_torque",
                        "status": b["status"],
                        "text": f"the stall torque of {j['actuator']} at {_num(b['row_v'])} V is “{b['status']}” "
                                 "(not measured)"})
        if b["over_max"]:
            out.append({"type": "voltage_outside_datasheet", "component": j["actuator"],
                        "text": f"the voltage asked for ({_num(b['voltage_v'])} V) is above the maximum in the "
                                 f"datasheet of {j['actuator']} ({_num(b['max_v'])} V)"})
    for m in masas:
        if m.tipo == "component":
            if m.masa_estado != "measured":
                out.append({"type": "datasheet_not_measured", "component": m.id, "datum": "mass_g", "status": m.masa_estado,
                            "text": f"the mass of {m.id} is “{m.masa_estado}” (not measured)"})
            if m.centro_estado != "measured":
                out.append({"type": "datasheet_not_measured", "component": m.id, "datum": "center_of_mass_mm",
                            "status": m.centro_estado,
                            "text": f"the center of mass of {m.id} is “{m.centro_estado}” (not measured)"})
        elif m.mueve and m.masa_estado == "assumed":
            out.append({"type": "assumed_mass", "mass": m.id,
                        "text": f"the mass of {m.id}, which moves, is assumed ({m.origen})"})
    return out


def _sin_demostrar(datos: dict, margen_minimo: float) -> list:
    """Cada junta con otras que influyen cuyo margen encontrado pasa el mínimo y cuya cota segura no lo alcanza: su
    peor postura se ha buscado, no demostrado."""
    out = []
    for f in datos["joints"]:
        b = f["search"]
        if b["method"] == "closed_form":
            continue
        encontrado = math.inf if f["margin"] is None else f["margin"]
        cota = math.inf if f["margin_bound"] is None else f["margin_bound"]
        if encontrado >= margen_minimo and cota < margen_minimo:
            out.append({"type": "worst_pose_not_proven", "joint": f["id"], "torque_nm": f["max_torque_nm"],
                        "torque_bound_nm": f["torque_bound_nm"], "poses": b["poses"],
                        "text": f"the worst pose of {f['id']} was searched for in {b['poses']} poses of "
                                 f"{', '.join(b['joints'])}, not proved: the worst one found needs "
                                 f"{_num(f['max_torque_nm'])} N·m and the safe bound, {_num(f['torque_bound_nm'])} N·m, "
                                 f"leaves a margin of {_num(f['margin_bound'])}× ({_num(margen_minimo)}× is asked for)"})
    return out


def _sin_uniones(L: Lectura, grafo: CO.Grafo) -> list:
    """Cada actuador sin uniones a su padre o a su hijo: al fichero de cargas le falta ese corte."""
    out = []
    actuador = {j["id"]: j["actuator"] for j in L.c["joints"]}
    for jid, lado, cuerpo in grafo.sin_uniones:
        out.append({"type": "actuator_without_connections", "joint": jid, "component": actuador[jid], "side": lado,
                    "text": f"no connection joins {actuador[jid]} (joint {jid}) to its `{lado}` {cuerpo}: the loads "
                             "file does not have the cut on that side"})
    return out


def _buscador_con(L: Lectura, masas: list, paso: float) -> PO.Buscador:
    """El buscador de otro juego de masas (para comprobar un arreglo): su MJCF, su modelo y su simulador."""
    xml = MO.mjcf(L.c["name"], L.cuerpos, masas, L.c.get("gravity", [0, 0, -1]),
                  {j: b["torque"] for j, b in L.bloqueos.items()})
    model = MO.cargar(xml, [])
    return PO.Buscador(MO.Simulador(model, []), L.cuerpos, L.c["joints"], masas, paso)


INTENTOS_ARREGLO = 6


def _que(L: Lectura, B: PO.Buscador, masas: list, j: dict, fila: dict, paso: float) -> tuple:
    """(texto de lo que lo arreglaría, {carga, min_mass_g, max_mass_g, min_distance_mm, max_distance_mm,
    distance_mm} o None). Para cada carga que cuelga de la junta, la escala s de su masa con la que, en las posturas
    miradas (la peor encontrada y el barrido de la junta en ella), cada junta de la que cuelga la carga queda con
    |par sin ella + s · su par| ≤ su bloqueo; de las cargas que lo arreglan, la que admite la mayor s. Redondeado a 0,1
    hacia dentro del intervalo y COMPROBADO volviendo a buscar la peor postura con la carga cambiada: si alguna junta no
    sostiene, su peor postura entra en las miradas y se vuelve a sacar (hasta INTENTOS_ARREGLO veces). La distancia al
    eje (el par de la carga en su junta es proporcional a ella) solo se propone si la carga va en el cuerpo de la
    junta y comprobada igual; si no, solo la masa."""
    g = np.asarray(L.c.get("gravity", [0, 0, -1]), dtype=float)
    g = g / np.linalg.norm(g) * MO.G0
    cargas = [m for m in masas if m.tipo == "payload" and m.nodo in L.moviles[j["id"]]]
    miradas = [fila["pose"]] + [{**fila["pose"], j["id"]: a} for a in MO.angulos(j["limits_deg"], paso)]
    restricciones = [(j["id"], p) for p in miradas]

    def de_la_carga(k):
        """Las juntas de las que cuelga la carga k."""
        return [x["id"] for x in L.c["joints"] if k.nodo in L.moviles[x["id"]]]

    def intervalo(k):
        lo, hi = 0.0, math.inf
        for jid, p in restricciones:
            if k.nodo not in L.moviles[jid]:
                continue
            total = B.sim.par(p)[jid]
            pos = B.sim.postura(p)
            q, e = pos.ejes[jid]
            r = pos.punto(k.cuerpo, k.centro_mm)
            tk = -float(e @ np.cross((r - q) / 1000, k.masa_g / 1000 * g))
            resto, bloqueo = total - tk, L.bloqueos[jid]["torque"]
            if abs(tk) < MO.PAR_CERO:
                if abs(resto) > bloqueo:
                    hi = -1
                continue
            x, y = sorted(((-bloqueo - resto) / tk, (bloqueo - resto) / tk))
            lo, hi = max(lo, x), min(hi, y)
        return (0.0 if lo < 1e-12 else lo), hi

    def falla(cambiadas, juntas):
        """La primera (junta, postura) que no sostiene con las masas cambiadas, o None."""
        Bk = _buscador_con(L, cambiadas, paso)
        for jid in juntas:
            r = Bk.buscar(jid)
            if abs(r.par) > L.bloqueos[jid]["torque"]:
                return jid, r.postura
        return None

    def con(k, **cambio):
        return [replace(m, **cambio) if m is k else m for m in masas]

    eje_p = np.asarray(j["axis"]["point_mm"], dtype=float)
    eje_d = np.asarray(j["axis"]["direction"], dtype=float)
    eje_d = eje_d / np.linalg.norm(eje_d)
    for _ in range(INTENTOS_ARREGLO):
        mejor = None
        for k in cargas:
            lo, hi = intervalo(k)
            m_lo, m_hi = math.ceil(k.masa_g * lo * 10) / 10, math.floor(k.masa_g * hi * 10) / 10
            if hi > lo and hi > 0 and m_lo <= m_hi and (mejor is None or hi > mejor[2]):
                mejor = (k, lo, hi)
        if mejor is None:
            break
        k, lo, hi = mejor
        m_lo, m_hi = math.ceil(k.masa_g * lo * 10) / 10, math.floor(k.masa_g * hi * 10) / 10
        juntas = de_la_carga(k)
        mal = None
        for m in ([m_lo] if lo > 0 else []) + [m_hi]:
            mal = mal or falla(con(k, masa_g=m), juntas)
        if mal is not None:
            restricciones.append(mal)
            continue
        v = k.centro_mm - eje_p
        axial = (v @ eje_d) * eje_d
        d = float(np.linalg.norm(v - axial))
        d_lo, d_hi = math.ceil(d * lo * 10) / 10, math.floor(d * hi * 10) / 10
        distancia = k.cuerpo == B.cuerpo_de[j["id"]] and d > 0 and d_lo <= d_hi
        if distancia:
            radial = (v - axial) / d
            for x in ([d_lo] if lo > 0 else []) + [d_hi]:
                if distancia and falla(con(k, centro_mm=eje_p + axial + x * radial), juntas) is not None:
                    distancia = False
        arreglo = {"load": k.id, "min_mass_g": m_lo, "max_mass_g": m_hi,
                   "min_distance_mm": d_lo if distancia else None, "max_distance_mm": d_hi if distancia else None,
                   "distance_mm": M._r(d)}
        if lo == 0:
            texto = f"the load {k.id} weighing {_num(m_hi)} g at most (now {_num(k.masa_g)} g)"
            if distancia:
                texto += f", or {_num(d_hi)} mm from the axis at most (now {_num(d)} mm)"
        else:
            texto = f"the load {k.id} weighing between {_num(m_lo)} and {_num(m_hi)} g (now {_num(k.masa_g)} g)"
            if distancia:
                texto += f", or between {_num(d_lo)} and {_num(d_hi)} mm from the axis (now {_num(d)} mm)"
        return texto + " (checked: the worst pose was searched for again with that change)", arreglo
    par = fila["max_torque_nm"]
    if cargas:
        return (f"an actuator that gives at least {_num(par)} N·m, or parts that are lighter or closer to the axis: no "
                "load on its own fixes it (checked by searching again)", None)
    return (f"an actuator that gives at least {_num(par)} N·m, or parts that are lighter or closer to the axis: no "
            f"declared load hangs from {j['id']}", None)


def _codigo(L: Lectura, B: PO.Buscador, masas: list, datos: dict, paso: float, margen_minimo: float, model) -> tuple:
    filas = datos["joints"]
    justa = min(filas, key=lambda f: math.inf if f["margin"] is None else f["margin"])
    margen = justa["margin"]
    texto_margen = "∞" if margen is None else _num(margen)
    if margen is not None and margen < 1:
        j = next(x for x in L.c["joints"] if x["id"] == justa["id"])
        que, arreglo = _que(L, B, masas, j, justa, paso)
        justa["fix"] = arreglo
        return "not_enough_torque", {"joint": justa["id"], "torque": _num(justa["max_torque_nm"]),
                               "angle": _num(justa["angle_deg"]), "stall": _num(justa["stall_torque_nm"]),
                               "voltage": _num(justa["voltage_v"]), "what": que}
    if margen is not None and margen < margen_minimo:
        return "low_torque_margin", {"joint": justa["id"], "margin": texto_margen, "minimum": _num(margen_minimo)}
    if datos["to_review"]:
        return "enough_torque_unverified", {"margin": texto_margen, "joint": justa["id"], "n": len(datos["to_review"]),
                                           "first": datos["to_review"][0]["text"]}
    return "enough_torque", {"mass": _num(MO.masa_g(model)), "joint": justa["id"], "margin": texto_margen}


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, datos: dict, L: Lectura | None, medido: dict | None) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    assert codigo in PRECEDENCIA
    return {"format": "talos-receipt/1", "command": trabajo["command"], "command_version": trabajo["command_version"],
            "verdict": veredicto, "code": codigo, "message": mensaje(codigo, valores),
            **({"what_would_work": que} if que else {}),
            "complete": medido is not None and veredicto in ("passes", "to_review", "fails"),
            "tools": recibo.herramientas(),
            "thresholds": recibo.umbrales(pet, L.tension if L is not None else None),
            "scope": recibo.alcance(medido),
            "data": datos}
