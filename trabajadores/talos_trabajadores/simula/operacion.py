"""La operación «simula»: lo que recibe el trabajador (`talos-trabajo/1`) → su recibo (`talos-recibo/1` sin
`id_trabajo`, `contexto` ni `entradas`, que pone el núcleo). Deja en `salida/` el MJCF (`modelo.xml`) y el fichero de
cargas (`cargas.json`); en el recibo van con su ruta relativa a `contexto.ruta_detalle` (`salida/…`) y su huella.

Paran, por este orden (los rechazos no concurren):
1. Forma de la petición: PeticionMal, sin recibo. Sin cadquery o sin mujoco: SinDependencia, sin recibo.
2. El conjunto solo (el mismo camino que `encaja`: conjunto.validar; sin `base`; gravedad nula) → conjunto_invalido.
   Sin juntas → sin_juntas. Una junta sin `actuador` → conjunto_invalido. Una ruta que nombra y no llega →
   referencia_sin_entrada.
3. Las fichas: rota → ficha_invalida (se miran todas antes que los actuadores); la del actuador de una junta sin bloque
   `actuador`, sin eje o sin par de bloqueo → ficha_sin_actuador; lo que el conjunto pide de ellas y los grupos
   rígidos (encaja: el eje de la junta es el de su actuador, cada junta mueve algo), que las juntas formen un árbol
   desde la base y que ningún cuerpo se llame «world» → conjunto_invalido. Este conjunto_invalido va DESPUÉS de los de
   ficha: en PRECEDENCIA, conjunto_invalido va primero por el del punto 2.
4. El STEP de cada pieza, un sólido cerrado → si no (o si es un STL), solido_ilegible.
5. Las medidas: un recibo de `medir` como lo publica el núcleo (con la huella de su sólido en `entradas`) → si no,
   medida_invalida; de un sólido que no es ninguna pieza → medida_de_otro_solido; una pieza sin medida con masa del
   laminado → pieza_sin_masa (nada se estima).
6. Los datos de ficha que hacen falta (masa, par de bloqueo a la tensión pedida o a una inferior) → ficha_incompleta.
7. El MJCF: MuJoCo no lo carga → modelo_no_carga; su masa no es la suma de las masas → masa_no_cuadra.
Después, la peor postura de cada junta (postura.py: exacta con una junta sola; buscada, con su cota segura, si
influyen otras) y el veredicto con la junta más justa (margen = par de bloqueo / par máximo encontrado): < 1
no_sostiene; < margen_minimo sostiene_justo; si hay algo en datos.a_mirar (una peor postura que la cota no demuestra,
un actuador sin uniones, un dato de ficha usado sin medir, una masa supuesta de lo que se mueve, avisos de MuJoCo),
sostiene_sin_contrastar; si no, sostiene."""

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
from ..puerta.comun import _num
from . import cortes as CO
from . import masas as M
from . import modelo as MO
from . import peticion, recibo
from . import postura as PO
from .codigos import CODIGOS, PRECEDENCIA, Parada, mensaje

ETAPAS = 6
MODELO = "modelo.xml"
CARGAS = "cargas.json"
TENSION_IGUAL = 1e-9               # V: dos tensiones a menos de esto son la misma fila


class SinDependencia(RuntimeError):
    """cadquery (OCP) o mujoco no están instalados: fallo de instalación, sin recibo."""


def _dependencias():
    try:
        from ..comun import solido
        from ..encaja import geometria
        import mujoco  # noqa: F401
    except ImportError as e:
        raise SinDependencia(f"falta {e.name or e}: está en trabajadores/pyproject.toml y trabajadores/probar.sh "
                             "monta el entorno") from e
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
    avisa(1, ETAPAS, "validar la petición")
    pet = peticion.leer(trabajo, Path(carpeta_base))
    S, G = _dependencias()
    datos = {"mjcf": None, "masa_total_g": None, "masas": [], "juntas": [], "cargas": None, "a_mirar": []}
    L = None
    try:
        avisa(2, ETAPAS, "leer el conjunto, las fichas, los sólidos y las medidas")
        L = _leer(S, G, pet)
        avisa(3, ETAPAS, "masas y modelo de MuJoCo")
        masas = _masas(L)
        datos["masas"] = [m.fila() for m in masas]
        datos["masa_total_g"] = M._r(sum(m.masa_g for m in masas))
        xml = MO.mjcf(L.c["nombre"], L.cuerpos, masas, L.c.get("gravedad", [0, 0, -1]),
                      {j: b["par"] for j, b in L.bloqueos.items()})
        datos["mjcf"] = _escribir(salida, MODELO, xml.encode("utf-8"))
        avisos: list = []
        model = MO.cargar(xml, avisos)
        total, del_modelo = sum(m.masa_g for m in masas), MO.masa_g(model)
        if abs(del_modelo - total) > recibo.TOLERANCIA_MASA * total:
            raise Parada("masa_no_cuadra", modelo=_num(del_modelo), recibos=_num(total))
    except Parada as p:
        avisa(ETAPAS, ETAPAS, "componer el recibo")
        return _recibo(trabajo, pet, p.codigo, p.valores, datos, L, None)
    avisa(4, ETAPAS, "buscar la peor postura de cada junta (mj_inverse)")
    sim = MO.Simulador(model, avisos)
    paso = pet.paso_grados if pet.paso_grados is not None else recibo.PASO_GRADOS
    margen_minimo = pet.margen_minimo if pet.margen_minimo is not None else recibo.MARGEN_MINIMO
    buscador = PO.Buscador(sim, L.cuerpos, L.c["juntas"], masas, paso)
    tablas = _peores(L, buscador, paso, datos)
    avisa(5, ETAPAS, "cortes y fichero de cargas")
    grafo = CO.Grafo(L.c, L.fichas, L.nodo)
    estatica = CO.Estatica(grafo, masas, _cuerpo_de_nodo(L), L.c.get("gravedad", [0, 0, -1]),
                           {j["actuador"]: j["id"] for j in L.c["juntas"]})
    contenido = _fichero_de_cargas(pet, L, sim, estatica, tablas, datos, margen_minimo)
    datos["cargas"] = _escribir(salida, CARGAS, contenido)
    datos["a_mirar"] = _sin_demostrar(datos, margen_minimo) + _sin_uniones(L, grafo) + _a_mirar(L, masas, pet) + [
        {"tipo": "aviso_de_mujoco", "texto": f"MuJoCo avisa: {a}"} for a in dict.fromkeys(avisos)]
    avisa(6, ETAPAS, "componer el recibo")
    codigo, valores = _codigo(L, buscador, masas, datos, paso, margen_minimo, model)
    medido = {"cuerpos": len(L.cuerpos), "masas": len(masas), "paso": paso,
              "posturas": buscador.evaluaciones}
    return _recibo(trabajo, pet, codigo, valores, datos, L, medido)


# ------------------------------------------------------------------------------------------------------------------
# Leer y validar
# ------------------------------------------------------------------------------------------------------------------
def _leer(S, G, pet) -> Lectura:
    c = K.leer(pet.conjunto.camino)
    K.validar(c)
    if "base" not in c:
        raise K.mal("no tiene base: simula necesita el cuerpo que queda fijo al mundo")
    if "gravedad" in c and not any(c["gravedad"]):
        raise K.mal("la gravedad es un vector nulo: simula necesita su dirección")
    if not c.get("juntas"):
        raise Parada("sin_juntas")
    for j in c["juntas"]:
        if "actuador" not in j:
            raise K.mal(f"la junta {j['id']} no tiene actuador: simula necesita el par de lo que la mueve")
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    entradas_ficha = {K.normal(e.ruta): e for e in pet.fichas}
    K.referencias(c, solidos, entradas_ficha)
    fichas, leidas, rutas = {}, {}, {}
    actuador_de = {j["actuador"]: j for j in c["juntas"]}
    for comp in c.get("componentes", []):
        r = K.normal(comp["ficha"])
        if r not in leidas:
            leidas[r] = leer_ficha(entradas_ficha[r].camino, comp["ficha"])
        fichas[comp["id"]], rutas[comp["id"]] = leidas[r], comp["ficha"]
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
        raise K.mal("un cuerpo que mueve una junta (o la base) se llama «world», el nombre que MuJoCo reserva para el "
                    "mundo: hay que darle otro id")
    huellas = {}
    for p in c["piezas"]:
        r = K.normal(p["solido"])
        if r not in huellas:
            if r.lower().endswith(".stl"):     # F2b: simula (y aguanta, que lee por aquí) pide el STEP
                raise Parada("solido_ilegible", ruta=p["solido"],
                             motivo="es una malla STL, y simula y aguanta leen cada pieza en STEP (un sólido de "
                                    "OCCT); las mallas solo las leen medir y encaja")
            E._leer_step(S, solidos[r], p["solido"])
            huellas[r] = solidos[r].sha256
    medidas = _medidas(c, pet, huellas)
    bloqueos, tension = _bloqueos(c, fichas, pet.tension_v)
    for comp, f in fichas.items():
        if f["masa_g"]["valor"] is None:
            raise Parada("ficha_incompleta", componente=comp, dato=f"la masa ({f['masa_g']['estado']})")
    return Lectura(c, fichas, rutas, raices, moviles, cuerpos, medidas, bloqueos, tension)


def _con_actuador(f: dict, comp: str, junta: str):
    a = f.get("actuador")
    if not (isinstance(a, dict) and isinstance(a.get("eje"), dict) and isinstance(a.get("par_bloqueo"), list)
            and a["par_bloqueo"]):
        raise Parada("ficha_sin_actuador", componente=comp, junta=junta)


def _validar_ficha(f: dict, ruta: str):
    """Lo que usa simula de la ficha además de lo que mira encaja: masa, centro de masas y el par de bloqueo."""
    E._dato(f.get("masa_g"), "masa_g", ruta, "positivo")
    if "centro_de_masas_mm" in f:
        E._dato(f["centro_de_masas_mm"], "centro_de_masas_mm", ruta, "vec3")
    a = f.get("actuador")
    if not isinstance(a, dict):
        return
    filas = a.get("par_bloqueo")
    if not isinstance(filas, list):
        raise E._ficha_mal(ruta, "actuador.par_bloqueo no es una lista")
    for i, fila in enumerate(filas):
        d = f"actuador.par_bloqueo[{i}]"
        if not (isinstance(fila, dict) and K.numero(fila.get("tension_v")) and fila["tension_v"] > 0):
            raise E._ficha_mal(ruta, f"{d}.tension_v no es un número > 0")
        E._dato(fila.get("par_nm"), f"{d}.par_nm", ruta, "positivo")
        for k, otra in enumerate(filas[:i]):
            if abs(otra["tension_v"] - fila["tension_v"]) <= TENSION_IGUAL:
                raise E._ficha_mal(ruta, f"actuador.par_bloqueo[{k}] y [{i}] son de la misma tensión "
                                         f"({_num(fila['tension_v'])} V): no se sabe cuál vale")
    t = a.get("tension_v")
    if isinstance(t, dict) and "recomendada" in t:
        E._dato(t["recomendada"], "actuador.tension_v.recomendada", ruta, "positivo")


def _medidas(c: dict, pet, huellas: dict) -> dict:
    """pieza → (datos del recibo de medir, ruta de la medida)."""
    por_huella: dict = {}
    for e in pet.medidas:
        def mala(motivo):
            return Parada("medida_invalida", ruta=e.ruta, motivo=motivo)
        try:
            r = json.loads(e.camino.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise mala("no se lee como JSON") from None
        if not isinstance(r, dict) or r.get("formato") != "talos-recibo/1":
            raise mala("no es un recibo talos-recibo/1")
        if r.get("orden") != "medir":
            raise mala(f"es un recibo de la orden «{r.get('orden')!s:.40}», no de medir")
        entradas = r.get("entradas")
        solido = [x for x in entradas if isinstance(x, dict) and x.get("papel") == "solido"] \
            if isinstance(entradas, list) else []
        if len(solido) != 1 or not isinstance(solido[0].get("sha256"), str):
            raise mala("no trae la huella de su sólido en entradas: no es el recibo que publica el núcleo")
        huella = solido[0]["sha256"]
        if huella in por_huella:
            raise mala(f"hay dos medidas del mismo sólido ({por_huella[huella][1]} y {e.ruta})")
        if not isinstance(r.get("datos"), dict):
            raise mala("no trae datos")
        por_huella[huella] = (r, e.ruta)
    de_piezas = set(huellas.values())
    for huella, (r, ruta) in por_huella.items():
        if huella not in de_piezas:
            raise Parada("medida_de_otro_solido", ruta=ruta)
    out = {}
    for p in c["piezas"]:
        r, ruta = por_huella.get(huellas[K.normal(p["solido"])], (None, None))
        masa = (r or {}).get("datos", {}).get("masa")
        if r is None or r.get("codigo") != "medido" or not isinstance(masa, dict) or masa.get("valor_g") is None:
            raise Parada("pieza_sin_masa", pieza=p["id"])
        d = r["datos"]
        if not (K.numero(masa["valor_g"]) and masa["valor_g"] > 0 and K.es_vec3(d.get("centro_mm"))
                and isinstance(d.get("giro2_mm2"), list) and len(d["giro2_mm2"]) == 3
                and all(K.es_vec3(f) for f in d["giro2_mm2"])):
            raise Parada("medida_invalida", ruta=ruta, motivo="sus datos no traen masa > 0, centro_mm y giro2_mm2 "
                                                              "con números")
        out[p["id"]] = (d, ruta)
    return out


def _bloqueos(c: dict, fichas: dict, pedida: float | None) -> tuple:
    """(junta → par de bloqueo con su origen, la tensión para umbrales)."""
    out, usadas = {}, []
    for j in c["juntas"]:
        comp = j["actuador"]
        a = fichas[comp]["actuador"]
        if pedida is None:
            rec = (a.get("tension_v") or {}).get("recomendada")
            if not isinstance(rec, dict) or rec.get("valor") is None:
                raise Parada("ficha_incompleta", componente=comp,
                             dato="la tensión recomendada (la petición no da tension_v)")
            t = float(rec["valor"])
        else:
            t = pedida
        usadas.append(t)
        filas = sorted(a["par_bloqueo"], key=lambda f: f["tension_v"])
        igual = [f for f in filas if abs(f["tension_v"] - t) <= TENSION_IGUAL]
        debajo = [f for f in filas if f["tension_v"] < t - TENSION_IGUAL]
        encima = [f for f in filas if f["tension_v"] > t + TENSION_IGUAL]

        def con_par(f):
            if f["par_nm"]["valor"] is None:
                raise Parada("ficha_incompleta", componente=comp,
                             dato=f"el par de bloqueo a {_num(f['tension_v'])} V ({f['par_nm']['estado']})")
            return f
        if igual:
            fila = con_par(igual[0])
            origen = f"la fila de {_num(fila['tension_v'])} V de la ficha"
        elif not debajo:
            raise Parada("ficha_incompleta", componente=comp,
                         dato=f"el par de bloqueo a {_num(t)} V o a una tensión menor (la fila más baja es de "
                              f"{_num(filas[0]['tension_v'])} V)")
        elif not encima:
            fila = con_par(debajo[-1])
            origen = (f"no hay fila de {_num(t)} V: la de {_num(fila['tension_v'])} V, la más alta de la ficha (por "
                      "encima de ella el par no está en la ficha)")
        else:
            fa, fb = con_par(debajo[-1]), con_par(encima[0])
            fila = fa if fa["par_nm"]["valor"] <= fb["par_nm"]["valor"] else fb
            origen = (f"no hay fila de {_num(t)} V: el menor par de las dos filas que la rodean "
                      f"({_num(fa['tension_v'])} y {_num(fb['tension_v'])} V), el de {_num(fila['tension_v'])} V")
        par = fila["par_nm"]
        tmax = ((a.get("tension_v") or {}).get("max") or {}).get("valor")
        out[j["id"]] = {"par": float(par["valor"]), "estado": par["estado"], "origen": origen, "tension_v": t,
                        "fila_v": fila["tension_v"], "sobre_maxima": tmax is not None and t > tmax + TENSION_IGUAL,
                        "maxima_v": tmax}
    if pedida is not None:
        tension = {"valor": pedida, "origen": "peticion", "detalle": "tension_v de la petición"}
    else:
        valor = usadas[0] if len(set(usadas)) == 1 else {j["id"]: t for j, t in zip(c["juntas"], usadas)}
        tension = {"valor": valor, "origen": "derivado",
                   "detalle": "la recomendada de la ficha de cada actuador (la petición no da tension_v)"}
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
    return {"volumen_mm3": v, "centro_mm": [c.X(), c.Y(), c.Z()],
            "giro2_mm2": [[m.Value(i, j) / v for j in (1, 2, 3)] for i in (1, 2, 3)]}


def _masas(L: Lectura) -> list:
    c = L.c
    base = L.raices[L.nodo(c["base"])]
    out = []
    for p in c["piezas"]:
        d, ruta = L.medidas[p["id"]]
        out.append(M.pieza(p["id"], p["id"], L.cuerpo(p["id"]), p["colocacion"], d, ruta))
    for comp in c.get("componentes", []):
        nodo = f"{comp['id']}.cuerpo"
        out.append(M.componente(comp["id"], nodo, L.cuerpo(nodo), comp["colocacion"], L.fichas[comp["id"]],
                                L.rutas[comp["id"]], _propiedades_de_formas(L.fichas[comp["id"]])))
    piezas = {p["id"] for p in c["piezas"]}
    for u in c.get("uniones", []):
        d, largo = K.designacion(u["tornillo"]["designacion"])
        x = next((y for y in reversed(u["une"]) if y in piezas), u["une"][-1])
        out.append(M.tornillo(u, L.nodo(x, u), L.cuerpo(u["id"]), d, largo, E._cabeza(u, d)))
    for k in c.get("cargas", []):
        nodo = L.nodo(k["en"])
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
    for j in L.c["juntas"]:
        r = B.buscar(j["id"])
        tablas[j["id"]] = [(a, B.sim.par({**r.postura, j["id"]: a})[j["id"]])
                           for a in MO.angulos(j["limites_grados"], paso)]
        b = L.bloqueos[j["id"]]
        par = r.par
        margen = None if abs(par) < MO.PAR_CERO else b["par"] / abs(par)
        margen_cota = None if r.cota < MO.PAR_CERO else b["par"] / r.cota
        busqueda = {"metodo": r.metodo, "juntas": r.juntas, "posturas": r.posturas,
                    "pasos_grados": r.pasos}
        if r.muestreo:
            busqueda["muestra"] = (f"la rejilla con solo límites y cero de {len(r.juntas)} juntas pasa de "
                                   f"{PO.POSTURAS_MAX} posturas: se miraron {PO.POSTURAS_MAX} elegidas con semilla fija")
        datos["juntas"].append({"id": j["id"], "actuador": j["actuador"], "par_max_nm": CO._r(abs(par)),
                                "par_nm": CO._r(par), "angulo_grados": r.postura[j["id"]], "postura": r.postura,
                                "par_bloqueo_nm": b["par"], "tension_v": b["tension_v"],
                                "bloqueo_origen": b["origen"], "bloqueo_estado": b["estado"],
                                "margen": None if margen is None else CO._r(margen),
                                "par_cota_nm": CO._r(r.cota),
                                "margen_cota": None if margen_cota is None else CO._r(margen_cota),
                                "busqueda": busqueda, "paso_grados": paso, "posturas": r.posturas})
    return tablas


def _fichero_de_cargas(pet, L: Lectura, sim: MO.Simulador, estatica: CO.Estatica, tablas: dict, datos: dict,
                       margen_minimo: float) -> bytes:
    g = np.asarray(L.c.get("gravedad", [0, 0, -1]), dtype=float)
    casos, juntas = [], []
    sin_uniones = {}
    for jid, lado, cuerpo in estatica.grafo.sin_uniones:
        sin_uniones.setdefault(jid, []).append(f"{lado} ({cuerpo})")
    for fila in datos["juntas"]:
        jid = fila["id"]
        j = next(x for x in L.c["juntas"] if x["id"] == jid)
        postura = fila["postura"]
        p = sim.postura(postura)
        cortes = [estatica.corte(k, p) for k in estatica.lista]
        falta = ""
        if jid in sin_uniones:
            falta = (f"; {j['actuador']} no tiene uniones con su {' ni con su '.join(sin_uniones[jid])}: por ese lado no "
                     "hay corte que calcular")
        casos.append({"id": f"sostener_{jid}", "tipo": "mantenida", "junta": jid, "postura": postura,
                      "nota": f"la peor postura de {jid} por gravedad que encontró simula (todas las juntas en "
                              f"`postura`; {fila['busqueda']['metodo']}): el actuador hace {_num(fila['par_nm'])} N·m "
                              f"para sostenerla quieta{falta}",
                      "cortes": cortes})
        par = fila["par_nm"]
        signo = 1.0 if par >= 0 else -1.0
        bloqueo = fila["par_bloqueo_nm"]
        casos.append({"id": f"bloqueo_{jid}", "tipo": "breve", "junta": jid, "postura": postura,
                      "nota": f"{jid} trabada en esa postura y su actuador empujando con su par de bloqueo "
                              f"({_num(bloqueo)} N·m) en el sentido en que sostiene: solo el corte con la salida del "
                              "actuador; a lo largo del eje pasa solo el par de bloqueo (el resto lo toma el tope). "
                              "FALTA la reacción del tope (par de bloqueo entre el brazo del tope), que el conjunto no "
                              f"declara: la fuerza del corte es solo la del peso{falta}",
                      "cortes": [estatica.corte(k, p, signo * bloqueo) for k in estatica.con_salida(jid)]})
        juntas.append({"id": jid, "actuador": j["actuador"],
                       "eje": {"punto_mm": [float(x) for x in j["eje"]["punto_mm"]],
                               "direccion": [float(x) for x in j["eje"]["direccion"]]},
                       "limites_grados": j["limites_grados"], "par_bloqueo_nm": bloqueo, "tension_v": fila["tension_v"],
                       "par_max_nm": fila["par_max_nm"], "angulo_grados": fila["angulo_grados"],
                       "par_por_angulo": [{"angulo_grados": a, "par_nm": CO._r(t)} for a, t in tablas[jid]]})
    uso = {k: pet.uso[k] for k in peticion.USO}
    contenido = {"formato": CO.FORMATO, "conjunto": {"ruta": pet.conjunto.ruta, "sha256": pet.conjunto.sha256},
                 "gravedad": {"direccion": [float(x) for x in g / np.linalg.norm(g)], "m_s2": MO.G0},
                 "tension_v": L.tension["valor"], "margen_minimo": margen_minimo,
                 "uso": {**uso, "sin_declarar": [k for k in peticion.USO if uso[k] is None]},
                 "juntas": juntas, "casos": casos, "no_cubre": CO.NO_CUBRE}
    return (json.dumps(contenido, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode("utf-8")


def _escribir(salida: Path, nombre: str, contenido: bytes) -> dict:
    destino = salida / nombre
    tmp = salida / f".{nombre}.tmp"
    tmp.write_bytes(contenido)
    os.replace(tmp, destino)
    return {"ruta": f"{SALIDA}/{nombre}", "sha256": hashlib.sha256(contenido).hexdigest()}


# ------------------------------------------------------------------------------------------------------------------
# A mirar, código y recibo
# ------------------------------------------------------------------------------------------------------------------
def _a_mirar(L: Lectura, masas: list, pet) -> list:
    """Lo que no deja dar «sostiene»: cada dato de ficha usado sin medir (par de bloqueo, masa, centro de masas), cada
    masa supuesta de un cuerpo que se mueve y una tensión por encima de la máxima de la ficha."""
    out = []
    for j in L.c["juntas"]:
        b = L.bloqueos[j["id"]]
        if b["estado"] != "medido":
            out.append({"tipo": "ficha_sin_medir", "componente": j["actuador"], "dato": "par_bloqueo",
                        "estado": b["estado"],
                        "texto": f"el par de bloqueo de {j['actuador']} a {_num(b['fila_v'])} V es «{b['estado']}» "
                                 "(no medido)"})
        if b["sobre_maxima"]:
            out.append({"tipo": "tension_fuera_de_ficha", "componente": j["actuador"],
                        "texto": f"la tensión pedida ({_num(b['tension_v'])} V) pasa de la máxima de la ficha de "
                                 f"{j['actuador']} ({_num(b['maxima_v'])} V)"})
    for m in masas:
        if m.tipo == "componente":
            if m.masa_estado != "medido":
                out.append({"tipo": "ficha_sin_medir", "componente": m.id, "dato": "masa_g", "estado": m.masa_estado,
                            "texto": f"la masa de {m.id} es «{m.masa_estado}» (no medida)"})
            if m.centro_estado != "medido":
                out.append({"tipo": "ficha_sin_medir", "componente": m.id, "dato": "centro_de_masas_mm",
                            "estado": m.centro_estado,
                            "texto": f"el centro de masas de {m.id} es «{m.centro_estado}» (no medido)"})
        elif m.mueve and m.masa_estado == "supuesto":
            out.append({"tipo": "masa_supuesta", "masa": m.id,
                        "texto": f"la masa de {m.id}, que se mueve, es supuesta ({m.origen})"})
    return out


def _sin_demostrar(datos: dict, margen_minimo: float) -> list:
    """Cada junta con otras que influyen cuyo margen encontrado pasa el mínimo y cuya cota segura no lo alcanza: su
    peor postura se ha buscado, no demostrado."""
    out = []
    for f in datos["juntas"]:
        b = f["busqueda"]
        if b["metodo"] == "cerrado":
            continue
        encontrado = math.inf if f["margen"] is None else f["margen"]
        cota = math.inf if f["margen_cota"] is None else f["margen_cota"]
        if encontrado >= margen_minimo and cota < margen_minimo:
            out.append({"tipo": "peor_postura_sin_demostrar", "junta": f["id"], "par_nm": f["par_max_nm"],
                        "par_cota_nm": f["par_cota_nm"], "posturas": b["posturas"],
                        "texto": f"la peor postura de {f['id']} se ha buscado en {b['posturas']} posturas de "
                                 f"{', '.join(b['juntas'])}, no demostrado: lo peor encontrado pide "
                                 f"{_num(f['par_max_nm'])} N·m y la cota segura, {_num(f['par_cota_nm'])} N·m, deja "
                                 f"{_num(f['margen_cota'])}× de margen (se piden {_num(margen_minimo)}×)"})
    return out


def _sin_uniones(L: Lectura, grafo: CO.Grafo) -> list:
    """Cada actuador sin uniones a su padre o a su hijo: al fichero de cargas le falta ese corte."""
    out = []
    actuador = {j["id"]: j["actuador"] for j in L.c["juntas"]}
    for jid, lado, cuerpo in grafo.sin_uniones:
        out.append({"tipo": "actuador_sin_uniones", "junta": jid, "componente": actuador[jid], "lado": lado,
                    "texto": f"{actuador[jid]} (junta {jid}) no está unido por ninguna unión a su {lado} {cuerpo}: el "
                             "fichero de cargas no tiene el corte por ese lado"})
    return out


def _buscador_con(L: Lectura, masas: list, paso: float) -> PO.Buscador:
    """El buscador de otro juego de masas (para comprobar un arreglo): su MJCF, su modelo y su simulador."""
    xml = MO.mjcf(L.c["nombre"], L.cuerpos, masas, L.c.get("gravedad", [0, 0, -1]),
                  {j: b["par"] for j, b in L.bloqueos.items()})
    model = MO.cargar(xml, [])
    return PO.Buscador(MO.Simulador(model, []), L.cuerpos, L.c["juntas"], masas, paso)


INTENTOS_ARREGLO = 6


def _que(L: Lectura, B: PO.Buscador, masas: list, j: dict, fila: dict, paso: float) -> tuple:
    """(texto de lo que lo arreglaría, {carga, masa_min_g, masa_max_g, distancia_min_mm, distancia_max_mm,
    distancia_mm} o None). Para cada carga que cuelga de la junta, la escala s de su masa con la que, en las posturas
    miradas (la peor encontrada y el barrido de la junta en ella), cada junta de la que cuelga la carga queda con
    |par sin ella + s · su par| ≤ su bloqueo; de las cargas que lo arreglan, la que admite la mayor s. Redondeado a 0,1
    hacia dentro del intervalo y COMPROBADO volviendo a buscar la peor postura con la carga cambiada: si alguna junta no
    sostiene, su peor postura entra en las miradas y se vuelve a sacar (hasta INTENTOS_ARREGLO veces). La distancia al
    eje (el par de la carga en su junta es proporcional a ella) solo se propone si la carga va en el cuerpo de la
    junta y comprobada igual; si no, solo la masa."""
    g = np.asarray(L.c.get("gravedad", [0, 0, -1]), dtype=float)
    g = g / np.linalg.norm(g) * MO.G0
    cargas = [m for m in masas if m.tipo == "carga" and m.nodo in L.moviles[j["id"]]]
    miradas = [fila["postura"]] + [{**fila["postura"], j["id"]: a} for a in MO.angulos(j["limites_grados"], paso)]
    restricciones = [(j["id"], p) for p in miradas]

    def de_la_carga(k):
        """Las juntas de las que cuelga la carga k."""
        return [x["id"] for x in L.c["juntas"] if k.nodo in L.moviles[x["id"]]]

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
            resto, bloqueo = total - tk, L.bloqueos[jid]["par"]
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
            if abs(r.par) > L.bloqueos[jid]["par"]:
                return jid, r.postura
        return None

    def con(k, **cambio):
        return [replace(m, **cambio) if m is k else m for m in masas]

    eje_p = np.asarray(j["eje"]["punto_mm"], dtype=float)
    eje_d = np.asarray(j["eje"]["direccion"], dtype=float)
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
        arreglo = {"carga": k.id, "masa_min_g": m_lo, "masa_max_g": m_hi,
                   "distancia_min_mm": d_lo if distancia else None, "distancia_max_mm": d_hi if distancia else None,
                   "distancia_mm": M._r(d)}
        if lo == 0:
            texto = f"la carga {k.id} de {_num(m_hi)} g como mucho (hoy {_num(k.masa_g)} g)"
            if distancia:
                texto += f", o a {_num(d_hi)} mm del eje como mucho (hoy {_num(d)} mm)"
        else:
            texto = f"la carga {k.id} de entre {_num(m_lo)} y {_num(m_hi)} g (hoy {_num(k.masa_g)} g)"
            if distancia:
                texto += f", o a entre {_num(d_lo)} y {_num(d_hi)} mm del eje (hoy {_num(d)} mm)"
        return texto + " (comprobado: vuelta a buscar la peor postura con ese cambio)", arreglo
    par = fila["par_max_nm"]
    if cargas:
        return (f"un actuador que dé al menos {_num(par)} N·m, o piezas más ligeras o más cerca del eje: ninguna "
                "carga sola lo arregla (comprobado al volver a buscar)", None)
    return (f"un actuador que dé al menos {_num(par)} N·m, o piezas más ligeras o más cerca del eje: no cuelga "
            f"ninguna carga declarada de {j['id']}", None)


def _codigo(L: Lectura, B: PO.Buscador, masas: list, datos: dict, paso: float, margen_minimo: float, model) -> tuple:
    filas = datos["juntas"]
    justa = min(filas, key=lambda f: math.inf if f["margen"] is None else f["margen"])
    margen = justa["margen"]
    texto_margen = "∞" if margen is None else _num(margen)
    if margen is not None and margen < 1:
        j = next(x for x in L.c["juntas"] if x["id"] == justa["id"])
        que, arreglo = _que(L, B, masas, j, justa, paso)
        justa["arreglo"] = arreglo
        return "no_sostiene", {"junta": justa["id"], "par": _num(justa["par_max_nm"]),
                               "angulo": _num(justa["angulo_grados"]), "bloqueo": _num(justa["par_bloqueo_nm"]),
                               "tension": _num(justa["tension_v"]), "que": que}
    if margen is not None and margen < margen_minimo:
        return "sostiene_justo", {"junta": justa["id"], "margen": texto_margen, "minimo": _num(margen_minimo)}
    if datos["a_mirar"]:
        return "sostiene_sin_contrastar", {"margen": texto_margen, "junta": justa["id"], "n": len(datos["a_mirar"]),
                                           "primero": datos["a_mirar"][0]["texto"]}
    return "sostiene", {"masa": _num(MO.masa_g(model)), "junta": justa["id"], "margen": texto_margen}


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, datos: dict, L: Lectura | None, medido: dict | None) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    assert codigo in PRECEDENCIA
    return {"formato": "talos-recibo/1", "orden": trabajo["orden"], "version_orden": trabajo["version_orden"],
            "veredicto": veredicto, "codigo": codigo, "mensaje": mensaje(codigo, valores),
            **({"que_si_funcionaria": que} if que else {}),
            "completo": medido is not None and veredicto in ("pasa", "a_mirar", "falla"),
            "herramientas": recibo.herramientas(),
            "umbrales": recibo.umbrales(pet, L.tension if L is not None else None),
            "alcance": recibo.alcance(medido),
            "datos": datos}
