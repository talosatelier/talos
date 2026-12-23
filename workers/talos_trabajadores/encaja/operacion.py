"""La operación «encaja»: lo que recibe el trabajador (`talos-job/1`) → su recibo (`talos-receipt/1` sin
`job_id`, `contexto` ni `entradas`, que pone el núcleo). No escribe nada en `salida` (todo va en el recibo) y
ninguna ruta del equipo entra en el recibo.

Paran antes de medir, por este orden (los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo. Sin cadquery instalado: SinCadquery, sin recibo.
2. El conjunto: forma y coherencia (conjunto.validar) → invalid_assembly. Una ruta que nombra y no ha llegado con su
   papel (los STEP en `solido`, las fichas en `ficha`) → reference_without_input. Una ficha rota (`leer_ficha` y la
   forma de sus fijaciones y su actuador) → invalid_datasheet. Lo que pide la ficha (la fijación existe en la del
   componente donde rosca, el último de `une`; el actuador lo es; cada junta separa un grupo que se mueve de uno fijo;
   el eje de la junta es el de su actuador) → invalid_assembly. El STEP de una pieza que no es un sólido cerrado →
   unreadable_solid. Un dato de ficha sin valor que hace falta → incomplete_datasheet.

Después se mide todo, aunque algo falle, y gana un código por PRECEDENCIA (codigos.py); `datos` lleva todo lo medido:
3. Cuerpos: cada pieza, su STEP colocado; cada componente, un sólido por parte (`comun.ficha`); cada unión, su
   tornillo (vástago de Ø nominal y cabeza supuesta). Grupos rígidos: las uniones juntan sus cuerpos (la parte del
   componente donde está la fijación); el cuerpo del actuador va con el lado de su junta que dice
   `actuator_body_on` (de serie, el padre) y su salida y su apoyo con el otro; un componente que no es actuador va
   entero.
4. Choques en posición montada entre cada par de cuerpos (salvo las partes de un mismo componente; de un tornillo con
   cada pieza de su `une`, también la pieza donde rosca, solo la cabeza) → collision_when_assembled. La cabeza metida en un
   componente de su `une`, en 5: puede ser un rebaje que la ficha no dibuja. El vástago con las piezas que atraviesa,
   en 5; con la pieza donde rosca no se mira: tiene que meterse en ella.
5. Cada unión: con fijación, su punto y su punta a la recta de la fijación (misaligned_connection) y su largo (lo que
   entra en el componente, L − lo que atraviesa antes, entre el tramo libre y tramo libre + profundidad útil:
   screw_does_not_go_in) y su métrica (si la designación de la rosca de la ficha nombra una, «M2 autorroscante», la del
   tornillo tiene que ser esa: screw_does_not_go_in); el vástago por un agujero de cada pieza que atraviesa
   (misaligned_connection); y que sujete (screw_does_not_clamp), también los componentes comprados: con el agujero de paso que
   declare su ficha, y si no lo declara, a mirar (`hole_not_checked`).
6. Barrido de cada junta (de un límite al otro con el paso, los dos límites y el cero): el grupo del hijo y los que
   cuelgan de él giran; choque de un cuerpo que se mueve con uno fijo → collision_when_turning. De un tornillo y un componente
   de su `une`, aquí y en 8, solo la cabeza: la ficha no dibuja el agujero del vástago.
7. Holguras: distancia mínima montada y, si sus cuerpos se mueven uno respecto al otro, en todo el barrido →
   not_enough_clearance.
7b. Zonas de las fichas (sitios que un componente necesita libres; no son material): montado y en el barrido de cada
   junta (girando con su parte, con los mismos ángulos), el volumen común con cada cuerpo que no es de su componente
   (de los tornillos que lo atraviesan o roscan en él, solo la cabeza) → zone_invaded si la zona es de fuente o
   medida; «a mirar» (assumed_zone_invaded) si es supuesta. Y el aire mínimo de la zona a lo demás.
8. Montaje, hacia atrás: lo de cada paso se saca en contra de su dirección en tramos hasta su recorrido, contra lo que
   sigue puesto; al final, la caja de lo movido libre de todo → cannot_be_assembled. De un tornillo y la pieza donde
   rosca, la cabeza y su caja. Sin montaje, o con algo (salvo la base) que no entra en ningún paso (va en
   `datos.fuera_de_montaje`) → assembly_steps_not_declared.
9. A mirar: datos de ficha usados que no están medidos (uno por componente), uniones con hueco (lo que el tornillo
   cierra entre lo que une, más de recibo.HUECO_UNION_MAX), cuerpos sin unión y pares de grupos distintos a menos de
   recibo.CERCA sin holgura declarada → fits_with_items_to_review; sin nada, encaja."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..comun.ficha import PARTES, _motivo_de_forma, _solido_de_forma, colocar, leer_ficha, solidos_de_ficha
from ..puerta.comun import _fmt as _num
from . import conjunto as K
from . import peticion, recibo
from .codigos import CODIGOS, PRECEDENCIA, Parada, mensaje

ETAPAS = 6
EPS = 1e-6                         # mm: redondeo de OCCT al comparar medidas con sus límites
SEPARADOS = 1e-3                   # mm: dos sólidos a más de esto no tienen volumen común (ni choque ni roce)
MARGEN_TUBO = 0.01                 # mm: lo que el tubo de _Cotas.lejos_siempre ensancha CERCA
DESLIZA_MAX = 0.1                  # |cos| entre un paso y el eje de un tornillo: por debajo, el paso desliza por la cara
#                                    que aprieta (≈ 84° o más entre los dos)
TIPOS_DE_ZONA = ("connector", "cable", "access", "ventilation")
THREAD_TYPES = ("thread_forming_in_plastic", "metric", "through")
ESTADOS_DE_ZONA = ("source", "measured", "assumed")


class SinCadquery(RuntimeError):
    """cadquery (o OCP) no está instalado: fallo de instalación, sin recibo."""


def _occt():
    try:
        from ..comun import solido
        from . import geometria
    except ImportError as e:
        raise SinCadquery(f"cadquery is missing ({e.name or e}): it is in workers/pyproject.toml and "
                          "workers/probar.sh sets up the environment") from e
    return solido, geometria


@dataclass
class Cuerpo:
    nombre: str                    # la pieza, «componente.parte» o la unión
    dueno: str                     # la pieza, el componente o la unión
    tipo: str                      # pieza | componente | tornillo
    forma: object
    caja: object
    cabeza: object = None          # solo tornillos
    vastago: object = None
    ajustada: object = None        # la caja ajustada, al pedirla
    caja_cabeza: object = None     # la de la cabeza, al pedirla (_su_cabeza)


@dataclass
class Zona:
    """Un sitio que un componente necesita libre (`zonas` de su ficha), colocado en el conjunto. No es material."""
    componente: str
    ficha: dict                    # la zona tal como la da la ficha
    nodo: str                      # «componente.parte»: con qué se mueve
    forma: object
    caja: object


@dataclass
class Modelo:
    c: dict
    fichas: dict                   # componente → ficha
    cuerpos: dict = field(default_factory=dict)          # nombre → Cuerpo, en el orden del conjunto
    grupo: dict = field(default_factory=dict)            # nombre de nodo → raíz
    moviles: dict = field(default_factory=dict)          # junta → nombres de los cuerpos que gira
    uniones: dict = field(default_factory=dict)          # id → unión del conjunto
    tornillos: dict = field(default_factory=dict)        # id → (d, L, punto, eje unitario)
    cabezas: dict = field(default_factory=dict)          # id → (tipo, Ø, alto) de la cabeza supuesta
    perfiles: dict = field(default_factory=dict)         # (unión, pieza) → lo que hay de la pieza a lo largo del eje
    roces: dict = field(default_factory=dict)            # (a, b, dónde) → interferencia pequeña (a mirar)
    dudas: dict = field(default_factory=dict)            # (a, b, dónde) → choque que el teselado no deja decidir
    sin_agujero: list = field(default_factory=list)      # componentes que un tornillo aprieta o atraviesa (a mirar)
    agujeros_de_ficha: dict = field(default_factory=dict)    # unión → [(componente, fijación de paso)] usadas
    cabeza_metida: set = field(default_factory=set)      # (unión, cuerpo de un componente de su `une`) en su cabeza
    cercanos_giro: dict = field(default_factory=dict)    # (a, b) → {distancia_mm, junta, angulo} al girar, < CERCA
    distancias_giro: dict = field(default_factory=dict)  # (junta, ángulo, x, y) → G.distancia medida en el barrido
    #                                                    (None: demostrado que no baja la holgura, _CribaHolgura)
    holguras_montadas: list | None = None               # la distancia montada de cada holgura (_montadas)
    zonas: list = field(default_factory=list)            # Zona de cada componente, en el orden del conjunto
    nodos_moviles: dict = field(default_factory=dict)    # junta → nodos que gira (con las partes sin forma)
    motor: object = None                                 # malla.Mixto si alguna pieza llega en STL; si no, None
    piezas_malla: list = field(default_factory=list)     # (id, ruta, Malla, formato) de las piezas en STL


def encaja(trabajo: dict, carpeta_base: Path, salida: Path, *, progreso=None) -> dict:
    """Valida la petición, lee el conjunto, sus fichas y sus sólidos, mide todo y devuelve el recibo.
    `progreso(etapa, de, texto)`: una llamada por etapa. PeticionMal, SinCadquery y KeyboardInterrupt salen sin
    recibo (no deja nada en `salida`)."""
    avisa = progreso or (lambda etapa, de, texto: None)
    Path(salida).mkdir(parents=True, exist_ok=True)
    avisa(1, ETAPAS, "checking the request")
    pet = peticion.leer(trabajo, Path(carpeta_base))
    S, G = _occt()
    datos = {"collisions": [], "clearances": [], "connections": [], "sweep": [], "assembly_steps": [], "to_review": [],
             "not_in_assembly_steps": [], "zones": []}
    from .malla import MallaRota
    try:
        avisa(2, ETAPAS, "reading the assembly, the datasheets and the solids")
        m = _leer(S, G, pet)
    except Parada as p:
        avisa(ETAPAS, ETAPAS, "writing the receipt")
        return _recibo(trabajo, pet, p.codigo, p.valores, datos, None, None, completo=False)
    except MallaRota as e:             # al colocar una pieza en STL (sus cajas): no evaluable, como al medir
        avisa(ETAPAS, ETAPAS, "writing the receipt")
        paso, cuerpos = "the STL parts when they are placed", " and ".join(e.cuerpos) or "an STL part"
        return _recibo(trabajo, pet, "mesh_not_evaluable", {"bodies": cuerpos, "step": paso, "reason": e.motivo},
                       datos, None, None, completo=False, parado=(paso, cuerpos))
    G = m.motor or G                   # con una pieza en STL, el motor de malla (malla.Mixto); si no, geometria
    paso = ""
    try:
        avisa(3, ETAPAS, "collisions as assembled and screws")
        paso = "the collisions as assembled"
        _montado(G, m, datos)
        paso = "the screw connections"
        _uniones(G, m, datos)
        avisa(4, ETAPAS, "sweep of the joints and clearances")
        paso = "the sweep of the joints"
        en_barrido = _barrido(G, m, datos, pet.paso_grados)
        paso = "the clearances"
        _holguras(G, m, datos, en_barrido)
        paso = "the zones of the datasheets"
        _zonas(G, m, datos, en_barrido)
        avisa(5, ETAPAS, "assembly step by step")
        paso = "the assembly step by step"
        montaje_completo = _montaje(G, m, datos)
        paso = "what is left to review"
        _a_mirar(G, m, datos)
        _a_mirar_de_lo_medido(G, m, datos)
    except MallaRota as e:             # el motor de malla no pudo: no evaluable, con el cuerpo y el paso
        if m.motor is None:
            raise
        avisa(6, ETAPAS, "writing the receipt")
        datos["mesh_engine"] = m.motor.resumen(m.piezas_malla)
        cuerpos = " and ".join(e.cuerpos) or "a body"
        return _recibo(trabajo, pet, "mesh_not_evaluable", {"bodies": cuerpos, "step": paso, "reason": e.motivo},
                       datos, m, _medido(m, datos), completo=False, parado=(paso, cuerpos))
    avisa(6, ETAPAS, "writing the receipt")
    codigo, valores = _codigo(m, datos, montaje_completo)
    if m.motor is not None:
        datos["mesh_engine"] = m.motor.resumen(m.piezas_malla)
    return _recibo(trabajo, pet, codigo, valores, datos, m, _medido(m, datos),
                   completo=montaje_completo and CODIGOS[codigo][0] not in ("rejected", "not_evaluable"))


def _medido(m: Modelo, datos: dict) -> dict:
    return {"parts": len(m.c["parts"]), "components": len(m.fichas), "screws": len(m.tornillos),
            "max_arc_mm": max((b["max_arc_mm"] for b in datos["sweep"]), default=None)}


# ------------------------------------------------------------------------------------------------------------------
# Leer y validar
# ------------------------------------------------------------------------------------------------------------------
def _ficha_mal(ruta: str, motivo: str) -> Parada:
    return Parada("invalid_datasheet", path=ruta, reason=motivo)


def _dato(d, donde: str, ruta: str, tipo: str):
    """Un dato con procedencia ({valor, estado}) cuyo valor es None o de `tipo` (vec3, positivo, no_negativo)."""
    if not (isinstance(d, dict) and "value" in d and isinstance(d.get("status"), str)):
        raise _ficha_mal(ruta, f"{donde} is not a value with value and status")
    v = d["value"]
    if v is None:
        return
    if tipo == "vec3" and not K.es_vec3(v):
        raise _ficha_mal(ruta, f"{donde} is not three numbers")
    if tipo == "positivo" and not (K.numero(v) and v > 0):
        raise _ficha_mal(ruta, f"{donde} is not a number greater than 0")
    if tipo == "no_negativo" and not (K.numero(v) and v >= 0):
        raise _ficha_mal(ruta, f"{donde} is not a number ≥ 0")


def _validar_ficha(f: dict, ruta: str):
    """Lo que usa encaja de la ficha, además de las formas que ya mira `leer_ficha`: fijaciones y actuador."""
    if f.get("type") not in ("actuator", "passive"):
        raise _ficha_mal(ruta, f"type “{f.get('type')!s:.40}” is neither actuator nor passive")
    fijaciones = f.get("mounting_holes")
    if not isinstance(fijaciones, list):
        raise _ficha_mal(ruta, "it has no mounting_holes (a list, which may be empty)")
    vistas = set()
    for i, x in enumerate(fijaciones):
        d = f"mounting_holes[{i}]"
        if not (isinstance(x, dict) and isinstance(x.get("id"), str)):
            raise _ficha_mal(ruta, f"{d} is not a fixing with an id")
        if x["id"] in vistas:
            raise _ficha_mal(ruta, f"fixing {x['id']} is repeated")
        vistas.add(x["id"])
        if x.get("on") not in PARTES:
            raise _ficha_mal(ruta, f"{d}.on “{x.get('on')!s:.40}” is not one of {', '.join(PARTES)}")
        _dato(x.get("position_mm"), f"{d}.position_mm", ruta, "vec3")
        if not K.es_vec3(x.get("axis")) or not any(x["axis"]):
            raise _ficha_mal(ruta, f"{d}.axis is not three numbers, or is the zero vector")
        rosca = x.get("thread")
        if not isinstance(rosca, dict):
            raise _ficha_mal(ruta, f"{d}.thread is not an object")
        if rosca.get("type") not in THREAD_TYPES:
            raise _ficha_mal(ruta, f"{d}.thread.type “{rosca.get('type')!s:.40}” is not one of {', '.join(THREAD_TYPES)}")
        _dato(rosca.get("usable_depth_mm"), f"{d}.thread.usable_depth_mm", ruta, "positivo")
        if "free_length_mm" in rosca:
            _dato(rosca["free_length_mm"], f"{d}.thread.free_length_mm", ruta, "no_negativo")
        if "hole_diameter_mm" in rosca:
            _dato(rosca["hole_diameter_mm"], f"{d}.thread.hole_diameter_mm", ruta, "positivo")
    _validar_zonas(f, ruta)
    if f["type"] == "actuator":
        a = f.get("actuator")
        eje = a.get("axis") if isinstance(a, dict) else None
        if not isinstance(eje, dict):
            raise _ficha_mal(ruta, "it is an actuator and has no actuator.axis")
        _dato(eje.get("point_mm"), "actuator.axis.point_mm", ruta, "vec3")
        if not K.es_vec3(eje.get("direction")) or not any(eje["direction"]):
            raise _ficha_mal(ruta, "actuator.axis.direction is not three numbers, or is the zero vector")


def _validar_zonas(f: dict, ruta: str):
    """`zonas` (opcional): cada una con id único, tipo, parte, forma (caja o cilindro), para y estado."""
    if "zones" not in f:
        return
    zonas = f["zones"]
    if not isinstance(zonas, list):
        raise _ficha_mal(ruta, "zones is not a list")
    vistas = set()
    for i, z in enumerate(zonas):
        d = f"zones[{i}]"
        if not (isinstance(z, dict) and isinstance(z.get("id"), str) and K.ID.match(z["id"])):
            raise _ficha_mal(ruta, f"{d} is not a zone with an id")
        if z["id"] in vistas:
            raise _ficha_mal(ruta, f"zone {z['id']} is repeated")
        vistas.add(z["id"])
        if z.get("type") not in TIPOS_DE_ZONA:
            raise _ficha_mal(ruta, f"{d}.type “{z.get('type')!s:.40}” is not one of {', '.join(TIPOS_DE_ZONA)}")
        if z.get("component_part") not in PARTES:
            raise _ficha_mal(ruta, f"{d}.component_part “{z.get('component_part')!s:.40}” is not one of {', '.join(PARTES)}")
        forma = z.get("shape")
        motivo = _motivo_de_forma({**forma, "component_part": z["component_part"]} if isinstance(forma, dict) else forma, f"{d}.shape")
        if motivo:
            raise _ficha_mal(ruta, motivo)
        if not (isinstance(z.get("purpose"), str) and z["purpose"]):
            raise _ficha_mal(ruta, f"{d}.purpose does not say what that place needs")
        if z.get("status") not in ESTADOS_DE_ZONA:
            raise _ficha_mal(ruta, f"{d}.status “{z.get('status')!s:.40}” is not one of {', '.join(ESTADOS_DE_ZONA)}")


def _fijacion(fichas: dict, u: dict) -> dict:
    """La fijación de la ficha del componente donde rosca la unión (el último de `une`)."""
    return next(x for x in fichas[u["joins"][-1]]["mounting_holes"] if x["id"] == u["mounting_hole"])


def _nodo(c: dict, fichas: dict, x: str, u: dict | None = None) -> str:
    """El nodo de grupos de un cuerpo: la pieza, o la parte del componente (la de la fijación si `u` rosca en él)."""
    if x not in fichas:
        return x
    if u is not None and "mounting_hole" in u and x == u["joins"][-1]:
        return f"{x}.{_fijacion(fichas, u)['on']}"
    return f"{x}.body"


DE_PARTE = {"body": "of the body", "output": "of the output", "idler": "of the idler"}
A_PARTE = {"body": "to the body", "output": "to the output", "idler": "to the idler"}


def _coherencia(c: dict, fichas: dict, actuadores: dict):
    """Cada unión que agarra el actuador de una junta: si agarra su cuerpo (una fijación `en: cuerpo`, o sin
    fijación), lo que une tiene que ir con el lado de `actuator_body_on`; si agarra su salida o su apoyo, con el
    otro. El lado de una pieza: con qué cuerpo de la junta queda unida por las uniones que no agarran ese actuador. Si
    no → invalid_assembly diciendo qué unión y qué pieza (la junta dejaría de mover nada). El mensaje propone el otro
    valor del campo solo si con él todo cuadra (si no, cambiarlo lleva a otro rechazo y se volvería al de antes); y de
    una unión sin `mounting_hole` dice que se toma por el cuerpo y que, si agarra la salida o el apoyo, hay que declararla."""
    for comp, j in actuadores.items():
        padre: dict = {}

        def raiz(n):
            padre.setdefault(n, n)
            while padre[n] != n:
                padre[n] = padre[padre[n]]
                n = padre[n]
            return n
        for k in fichas:
            if k not in actuadores:
                for parte in PARTES[1:]:
                    padre[raiz(f"{k}.{parte}")] = raiz(f"{k}.body")
        for u in c.get("connections", []):
            if comp in u["joins"]:
                continue
            for x in u["joins"]:
                padre[raiz(u["id"])] = raiz(_nodo(c, fichas, x, u))

        def primera_mal(cuerpo_en: str):
            """(unión, pieza, con fijación, parte, lado al que va la pieza) de la primera unión incoherente con
            `cuerpo_en`, o None."""
            otro = "child" if cuerpo_en == "parent" else "parent"
            lado = {"body": cuerpo_en, "output": otro, "idler": otro}
            for u in c.get("connections", []):
                if comp not in u["joins"]:
                    continue
                con_fijacion = "mounting_hole" in u and u["joins"][-1] == comp
                parte = _fijacion(fichas, u)["on"] if con_fijacion else "body"
                bien, mal = lado[parte], ("child" if lado[parte] == "parent" else "parent")
                r_bien, r_mal = raiz(_nodo(c, fichas, j[bien])), raiz(_nodo(c, fichas, j[mal]))
                for x in u["joins"]:
                    if x != comp and raiz(_nodo(c, fichas, x, u)) == r_mal != r_bien:
                        return u, x, con_fijacion, parte, mal
            return None

        cuerpo_en = j.get("actuator_body_on", "parent")
        otro = "child" if cuerpo_en == "parent" else "parent"
        falla = primera_mal(cuerpo_en)
        if falla is None:
            continue
        u, x, con_fijacion, parte, mal = falla
        con_el_otro = primera_mal(otro)
        if con_fijacion:
            une = f"joins {x} to fixing {u['mounting_hole']} {DE_PARTE[parte]} of {comp}"
        else:
            une = (f"joins {x} {A_PARTE[parte]} of {comp} (it does not name `mounting_hole`, and a connection without "
                   "`mounting_hole` is taken to be on the body)")
        texto = (f"joint {j['id']} moves nothing: connection {u['id']} {une}, and {x} goes with the `{mal}` of the "
                 f"joint ({j[mal]}). With `actuator_body_on: "
                 f"{cuerpo_en}`{'' if 'actuator_body_on' in j else ' (the default)'} the body of {comp} goes with "
                 f"the `{cuerpo_en}` ({j[cuerpo_en]}), and its output and its idler with the `{otro}` "
                 f"({j[otro]})")
        if not con_fijacion:
            texto += (f"; if {u['id']} grips the output or the idler of {comp}, declare its `mounting_hole` (the "
                      f"one in the datasheet of {comp})")
        if con_el_otro is None:
            texto += f"; if the body is screwed to the `{otro}`, it is `actuator_body_on: {otro}`"
        else:
            u2, x2, f2, p2, _ = con_el_otro
            texto += (f"; changing the field to `{otro}` does not fix it: then the one that does not match is "
                      f"connection {u2['id']}, which joins {x2} "
                      + (f"to fixing {u2['mounting_hole']} {DE_PARTE[p2]} of {comp}" if f2 else
                         f"{A_PARTE[p2]} of {comp} without `mounting_hole`"))
        raise K.mal(texto)


def _grupos(c: dict, fichas: dict) -> tuple:
    """(raíz de cada nodo, cuerpos que gira cada junta) con las uniones y los actuadores: el cuerpo de cada actuador
    va con el lado de su junta que dice `actuator_body_on` (de serie, el padre) y su salida y su apoyo con el otro;
    lo que une cada unión al actuador tiene que ir con el lado de la parte que agarra (`_coherencia`). Una junta cuyo
    hijo queda unido a su padre (por uniones o por una cadena de juntas) → invalid_assembly."""
    padre: dict = {}

    def raiz(n):
        padre.setdefault(n, n)
        while padre[n] != n:
            padre[n] = padre[padre[n]]
            n = padre[n]
        return n

    def juntar(a, b):
        padre[raiz(a)] = raiz(b)
    for p in c["parts"]:
        raiz(p["id"])
    actuadores = {j["actuator"]: j for j in c.get("joints", []) if "actuator" in j}
    for comp in fichas:
        for parte in PARTES:
            raiz(f"{comp}.{parte}")
        if comp not in actuadores:
            juntar(f"{comp}.output", f"{comp}.body")
            juntar(f"{comp}.idler", f"{comp}.body")
    for u in c.get("connections", []):
        for x in u["joins"]:
            juntar(u["id"], _nodo(c, fichas, x, u))
    _coherencia(c, fichas, actuadores)
    for comp, j in actuadores.items():
        con_cuerpo, con_salida = K.lados(j)
        juntar(f"{comp}.body", _nodo(c, fichas, con_cuerpo))
        juntar(f"{comp}.output", _nodo(c, fichas, con_salida))
        juntar(f"{comp}.idler", _nodo(c, fichas, con_salida))
    raices = {n: raiz(n) for n in list(padre)}
    aristas: dict = {}
    for j in c.get("joints", []):
        aristas.setdefault(raices[_nodo(c, fichas, j["parent"])], set()).add(raices[_nodo(c, fichas, j["child"])])
    moviles = {}
    for j in c.get("joints", []):
        de, a = raices[_nodo(c, fichas, j["parent"])], raices[_nodo(c, fichas, j["child"])]
        vistos, pila = set(), [a]
        while pila:
            g = pila.pop()
            if g in vistos:
                continue
            vistos.add(g)
            pila.extend(aristas.get(g, ()))
        if de in vistos:
            raise K.mal(f"joint {j['id']} moves nothing: {j['child']} is left joined to {j['parent']} (by connections or "
                        "by another joint)")
        moviles[j["id"]] = {n for n, g in raices.items() if g in vistos}
    return raices, moviles


def _con_fichas(G, c: dict, fichas: dict, rutas: dict):
    """Lo que el conjunto pide de sus fichas: la fijación de cada unión está en la ficha donde rosca y el actuador de
    cada junta lo es, con su eje en el de la junta (si la ficha lo da) → si no, invalid_assembly."""
    for u in c.get("connections", []):
        if "mounting_hole" in u:
            comp = u["joins"][-1]
            if u["mounting_hole"] not in {x["id"] for x in fichas[comp]["mounting_holes"]}:
                raise K.mal(f"fixing {u['mounting_hole']} of connection {u['id']} is not in the datasheet of {comp} "
                            f"({rutas[comp]})")
    colocacion = {p["id"]: p["placement"] for p in c.get("components", [])}
    for j in c.get("joints", []):
        if "actuator" not in j:
            continue
        a = j["actuator"]
        if fichas[a]["type"] != "actuator":
            raise K.mal(f"the actuator {a} of joint {j['id']} is not an actuator according to its datasheet "
                        f"({rutas[a]})")
        eje = fichas[a]["actuator"]["axis"]
        if eje["point_mm"]["value"] is None:
            continue
        p = G.punto_colocado(colocacion[a], eje["point_mm"]["value"])
        d = G.unitario(G.vector_colocado(colocacion[a], eje["direction"]))
        desvio = max(G.distancia_a_recta(q, j["axis"]["point_mm"], j["axis"]["direction"]) for q in (p, p + 10 * d))
        if desvio > recibo.DESVIO_MAX + EPS:
            raise K.mal(f"joint {j['id']} does not turn about the axis of its actuator {a}: it is {_num(desvio)} mm "
                        "off at 10 mm from its point")


def _incompleta(c: dict, fichas: dict):
    """Un dato de ficha sin valor que esta orden necesita → Parada incomplete_datasheet."""
    def falta(comp, dato, d):
        raise Parada("incomplete_datasheet", component=comp, datum=f"{dato} ({d['status']})")
    for u in c.get("connections", []):
        if "mounting_hole" not in u:
            continue
        comp, f = u["joins"][-1], _fijacion(fichas, u)
        if f["position_mm"]["value"] is None:
            falta(comp, f"the position of fixing {f['id']}", f["position_mm"])
        rosca = f["thread"]
        if rosca["usable_depth_mm"]["value"] is None:
            falta(comp, f"the usable depth of fixing {f['id']}", rosca["usable_depth_mm"])
        if "free_length_mm" in rosca and rosca["free_length_mm"]["value"] is None:
            falta(comp, f"the free stretch of fixing {f['id']}", rosca["free_length_mm"])
        des = rosca.get("designation")
        if isinstance(des, dict) and des.get("value") is None:
            falta(comp, f"the thread designation of fixing {f['id']}", {"status": des.get("status", "no status")})
    for j in c.get("joints", []):
        if "actuator" in j:
            punto = fichas[j["actuator"]]["actuator"]["axis"]["point_mm"]
            if punto["value"] is None:
                falta(j["actuator"], "the point of the actuator's axis", punto)


def _leer(S, G, pet) -> Modelo:
    c = K.leer(pet.conjunto.camino)
    K.validar(c)
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    entradas_ficha = {K.normal(e.ruta): e for e in pet.fichas}
    K.referencias(c, solidos, entradas_ficha)
    fichas, leidas, rutas = {}, {}, {}
    for comp in c.get("components", []):
        r = K.normal(comp["datasheet"])
        if r not in leidas:
            leidas[r] = leer_ficha(entradas_ficha[r].camino, comp["datasheet"])
            _validar_ficha(leidas[r], comp["datasheet"])
        fichas[comp["id"]], rutas[comp["id"]] = leidas[r], comp["datasheet"]
    _con_fichas(G, c, fichas, rutas)
    raices, moviles = _grupos(c, fichas)
    formas, formatos = {}, {}
    for p in c["parts"]:
        r = K.normal(p["solid"])
        if r not in formas:
            formas[r], formatos[r] = _leer_pieza(S, solidos[r], p["solid"])
    _incompleta(c, fichas)
    motor = None
    if any(f is not None for f in formatos.values()):
        from ..medir.recibo import ANGULAR_MALLA, TOLERANCIA_MALLA
        from .malla import Mixto
        motor = G = Mixto(TOLERANCIA_MALLA, ANGULAR_MALLA)
    m = _modelo(G, c, fichas, formas, raices, moviles)
    m.nodos_moviles = moviles
    if motor is not None:
        m.motor = motor
        m.piezas_malla = [(p["id"], p["solid"], m.cuerpos[p["id"]].forma, formatos[K.normal(p["solid"])])
                          for p in c["parts"] if formatos[K.normal(p["solid"])] is not None]
    return m


def _leer_pieza(S, entrada, ruta: str) -> tuple:
    """(forma, formato): un STEP con OCCT (formato None) o un STL como malla (formato «binario» o «ascii»): cerrada,
    orientada, de un cuerpo y que manifold3d acepta; si no, Parada unreadable_solid con el motivo."""
    if Path(ruta).suffix.lower() != ".stl":
        return _leer_step(S, entrada, ruta), None
    from ..comun import malla as LM
    from .malla import Base, Malla, MallaRota
    try:
        P = LM.leer(entrada.camino)
    except Parada as p:
        raise _ilegible(p, ruta) from None
    base = Base(P.vertices, P.caras)
    try:
        base.manifold
    except MallaRota as e:
        raise Parada("unreadable_solid", path=ruta, reason=str(e)) from None
    return Malla(base), P.formato


def _ilegible(p: Parada, ruta: str) -> Parada:
    if p.codigo == "several_solids":
        return Parada("unreadable_solid", path=ruta, reason=f"it has {p.valores['n']} solids and a part is a single one")
    return Parada("unreadable_solid", path=ruta, reason=p.valores.get("reason", p.codigo))


def _leer_step(S, entrada, ruta: str):
    try:
        return S.un_solido(S.leer_step(entrada.camino))
    except Parada as p:
        raise _ilegible(p, ruta) from None


def _cabeza(u: dict, d: float) -> tuple:
    """(tipo, Ø, alto) de la cabeza supuesta del tornillo de la unión."""
    tipo = u["screw"].get("head", "button_head")
    medidas = recibo.CABEZAS[tipo]
    if medidas is None:
        return tipo, None, None
    return tipo, medidas[0] * d, medidas[1] * d


def _modelo(G, c, fichas, formas, raices, moviles) -> Modelo:
    m = Modelo(c=c, fichas=fichas, grupo=raices, uniones={u["id"]: u for u in c.get("connections", [])})
    nombrar = getattr(G, "nombrar", lambda forma, nombre: None)    # el motor de malla: qué cuerpo tesela
    for p in c["parts"]:
        forma = formas[K.normal(p["solid"])]
        f = colocar(forma, p["placement"]) if hasattr(forma, "Located") else G.colocar(forma, p["placement"])
        m.cuerpos[p["id"]] = Cuerpo(p["id"], p["id"], "part", f, G.caja(f))
        nombrar(f, p["id"])
    for comp in c.get("components", []):
        for parte, s in solidos_de_ficha(fichas[comp["id"]]).items():
            f = colocar(s, comp["placement"])
            nombre = f"{comp['id']}.{parte}"
            m.cuerpos[nombre] = Cuerpo(nombre, comp["id"], "component", f, G.caja(f))
            nombrar(f, nombre)
    for u in c.get("connections", []):
        d, largo = K.designacion(u["screw"]["designation"])
        eje = G.unitario(u["axis"])
        tipo, cd, ch = _cabeza(u, d)
        cabeza, vastago, entero = G.tornillo(d, largo, u["position_mm"], eje, cd, ch)
        m.cuerpos[u["id"]] = Cuerpo(u["id"], u["id"], "screw", entero, G.caja(entero), cabeza, vastago)
        m.tornillos[u["id"]] = (d, largo, np.asarray(u["position_mm"], dtype=float), eje)
        m.cabezas[u["id"]] = (tipo, cd, ch)
        for x, nombre in ((entero, u["id"]), (cabeza, f"{u['id']} (head)"), (vastago, f"{u['id']} (shank)")):
            if x is not None:
                nombrar(x, nombre)
    m.moviles = {j: {n for n in nodos if n in m.cuerpos} for j, nodos in moviles.items()}
    for comp in c.get("components", []):
        for z in fichas[comp["id"]].get("zones", []):
            f = colocar(_solido_de_forma(z["shape"]), comp["placement"])
            m.zonas.append(Zona(comp["id"], z, f"{comp['id']}.{z['component_part']}", f, G.caja(f)))
            nombrar(f, f"zone {z['id']} of {comp['id']}")
    return m


# ------------------------------------------------------------------------------------------------------------------
# Qué pares se miran
# ------------------------------------------------------------------------------------------------------------------
def _roscado_en(m: Modelo, ident: str) -> set:
    """Los dueños con los que un tornillo no se mide entero, solo su cabeza (_solo_la_cabeza): los componentes que
    atraviesa (su envolvente no tiene agujeros) y la pieza donde rosca, si no es con tuerca (el vástago se mete en su
    material a propósito)."""
    u = m.uniones[ident]
    out = {x for x in u["joins"] if x in m.fichas}
    if u["screw"]["threads_into"] != "nut":
        out.add(u["joins"][-1])
    return out


def _excluido(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    if a.dueno == b.dueno:
        return True
    for t, x in ((a, b), (b, a)):
        if t.tipo == "screw" and x.dueno in _roscado_en(m, t.dueno):
            return True
    return False


def _solo_la_cabeza(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    """¿Uno es un tornillo con cabeza modelada y el otro uno de los que no se miden con él entero (_roscado_en)? De ese
    par, excluido entero (_excluido) por el vástago, sí cuenta la cabeza."""
    for t, x in ((a, b), (b, a)):
        if t.tipo == "screw" and t.cabeza is not None:
            return x.dueno in _roscado_en(m, t.dueno)
    return False


def _su_cabeza(G, t: Cuerpo) -> tuple:
    """(forma, caja) de la cabeza de un tornillo."""
    if t.caja_cabeza is None:
        t.caja_cabeza = G.caja(t.cabeza)
    return t.cabeza, t.caja_cabeza


def _pieza_de_su_une(m: Modelo, a: Cuerpo, b: Cuerpo):
    """(tornillo, pieza) si uno es un tornillo y el otro una pieza impresa de su `une`; si no, None."""
    for t, x in ((a, b), (b, a)):
        if t.tipo == "screw" and x.tipo == "part" and x.dueno in m.uniones[t.dueno]["joins"]:
            return t, x
    return None


def _grupo(m: Modelo, nombre: str) -> str:
    c = m.cuerpos[nombre]
    if c.tipo == "component":
        return m.grupo[nombre]
    return m.grupo[c.dueno]


# ------------------------------------------------------------------------------------------------------------------
# Medidas
# ------------------------------------------------------------------------------------------------------------------
def _montado(G, m: Modelo, datos: dict):
    nombres = list(m.cuerpos)
    for i, na in enumerate(nombres):
        for nb in nombres[i + 1:]:
            a, b = m.cuerpos[na], m.cuerpos[nb]
            suya = _pieza_de_su_une(m, a, b)
            if suya is None and _excluido(m, a, b):
                continue
            if suya:                       # la cabeza; el vástago, en _uniones (¿pasa por un agujero?), salvo si rosca
                t, x = suya
                v = lo = hi = 0.0
                if t.cabeza is not None:
                    v, lo, hi = G.comun_acotado(t.cabeza, x.forma, None, x.caja)
            else:
                v, lo, hi = G.comun_acotado(a.forma, b.forma, a.caja, b.caja)
            clase = _clase(lo, hi)
            if clase == "collision":
                datos["collisions"].append({"a": na, "b": nb, "volume_mm3": G.r(v),
                                         "volume_between_mm3": [G.r(lo), G.r(hi)], "where": "assembled"})
            elif clase == "undecided":
                _duda(G, m, na, nb, (v, lo, hi), {"where": "assembled"})
            elif clase == "contact":
                _roce(G, m, na, nb, v, {"where": "assembled"})


def _clase(lo: float, hi: float) -> str | None:
    """Qué es un volumen común que de verdad queda entre lo y hi (G.comun_acotado; exacto, lo = hi): «choque» si pasa
    seguro de TOLERANCIA_CHOQUE; «duda» si puede pasar y puede no (con un cuerpo teselado, revisión F2b-R H5); «roce»
    si pasa seguro de TOLERANCIA_ROCE sin poder ser choque; None si no. Un roce que el teselado no deja ver no se anota
    (lo dice alcance.no_cubre)."""
    if lo > recibo.TOLERANCIA_CHOQUE:
        return "collision"
    if hi > recibo.TOLERANCIA_CHOQUE:
        return "undecided"
    if lo > recibo.TOLERANCIA_ROCE:
        return "contact"
    return None


def _roce(G, m: Modelo, a: str, b: str, v: float, donde: dict):
    """Un volumen común entre TOLERANCIA_ROCE y TOLERANCIA_CHOQUE: no es choque, pero queda a mirar (el primero que se
    ve de cada par en cada sitio: montado, en cada junta, en cada paso)."""
    clave = (a, b, donde["where"], donde.get("joint"), donde.get("step"))
    if clave not in m.roces:
        m.roces[clave] = {"a": a, "b": b, "volume_mm3": G.r(v), **donde}


def _duda(G, m: Modelo, a: str, b: str, volumenes: tuple, donde: dict):
    """Un volumen común (medido, cota inferior, cota superior) que con la malla teselada no se sabe si pasa de
    TOLERANCIA_CHOQUE: queda a mirar (el primero que se ve de cada par en cada sitio, como _roce)."""
    clave = (a, b, donde["where"], donde.get("joint"), donde.get("step"), donde.get("zone"))
    if clave not in m.dudas:
        v, lo, hi = volumenes
        m.dudas[clave] = {"a": a, "b": b, "volume_mm3": G.r(v), "volume_between_mm3": [G.r(lo), G.r(hi)], **donde}


def _uniones(G, m: Modelo, datos: dict):
    colocacion = {p["id"]: p["placement"] for p in m.c.get("components", [])}
    for ident, u in m.uniones.items():
        d, largo, p, eje = m.tornillos[ident]
        t = m.cuerpos[ident]
        fila = {"connection": ident, "designation": u["screw"]["designation"], "joins": list(u["joins"]),
                "mounting_hole": u.get("mounting_hole"), "deviation_mm": None, "max_deviation_mm": recibo.DESVIO_MAX,
                "holes": [], "length": None, "aligned": True}
        if "mounting_hole" in u:
            comp = u["joins"][-1]
            f = _fijacion(m.fichas, u)
            fp = G.punto_colocado(colocacion[comp], f["position_mm"]["value"])
            fu = G.unitario(G.vector_colocado(colocacion[comp], f["axis"]))
            desvio = max(G.distancia_a_recta(q, fp, fu) for q in (p, p + largo * eje))
            fila["deviation_mm"] = G.r(desvio)
            if float(eje @ fu) <= 0:
                fila["opposite_direction"] = True
                fila["aligned"] = False
            elif desvio > recibo.DESVIO_MAX + EPS:
                fila["aligned"] = False
            rosca = f["thread"]
            atraviesa = float((fp - p) @ fu)
            entra = largo - atraviesa
            tramo = rosca["free_length_mm"]["value"] if "free_length_mm" in rosca else 0.0
            prof = rosca["usable_depth_mm"]["value"]
            motivo = None
            if entra <= EPS:
                motivo = f"it does not go into {comp}: it stays {_num(G.r(-entra))} mm short of its face"
            elif entra <= tramo + EPS:
                motivo = (f"it goes {_num(G.r(entra))} mm into {comp} and does not get past the {_num(tramo)} mm of "
                          "free stretch: it does not reach where it grips")
            elif entra > tramo + prof + EPS:
                motivo = (f"it goes {_num(G.r(entra))} mm into {comp} and {_num(G.r(tramo + prof))} mm fit"
                          + (f" ({_num(tramo)} of free stretch and {_num(prof)} of thread)" if tramo else ""))
            fila["length"] = {"length_mm": largo, "goes_through_mm": G.r(atraviesa), "goes_in_mm": G.r(entra),
                             "free_length_mm": tramo, "usable_depth_mm": prof, "goes_in": motivo is None,
                             "reason": motivo}
            texto = rosca["designation"]["value"] if isinstance(rosca.get("designation"), dict) else None
            metricas = _metricas(texto)
            cabe, motivo = True, None
            if rosca.get("type") == "through" and u["screw"]["threads_into"] != "nut":
                cabe, motivo = False, (f"fixing {f['id']} of {comp} is a clearance hole, without a thread: it needs a "
                                       "nut")
            elif metricas and not any(abs(x - d) <= EPS for x in metricas):
                cabe, motivo = False, (f"fixing {f['id']} of {comp} is {' or '.join(f'M{_num(x)}' for x in metricas)} "
                                       f"(the datasheet says “{texto}”) and the screw is M{_num(d)}")
            fila["thread"] = {"datasheet": texto, "type": rosca.get("type"), "datasheet_metric": metricas[0] if metricas else None,
                             "datasheet_metrics": metricas, "screw_metric": d, "no_metric": not metricas,
                             "goes_in": cabe, "reason": motivo}
        else:
            fila["length"] = _largo_sin_fijacion(G, m, ident)
        roscada = _roscado_en(m, ident)
        for x in u["joins"]:
            if x in m.fichas or x in roscada:
                continue
            pieza = m.cuerpos[x]
            v, lo, hi = G.comun_acotado(t.vastago, pieza.forma, None, pieza.caja)
            clase = _clase(lo, hi)
            hueco = {"part": x, "shared_volume_mm3": G.r(v), "volume_between_mm3": [G.r(lo), G.r(hi)],
                     "goes_through": None if clase == "undecided" else clase != "collision",
                     "inside": None, "open": None, "hole_d_mm": None, "width_mm": None, "axis_to_mm": None}
            if clase == "undecided":
                _duda(G, m, ident, x, (v, lo, hi), {"where": "shank", "connection": ident})
            if hueco["goes_through"] is False:
                hueco.update(G.agujero(pieza.forma, t.vastago, p, eje, d))
                fila["aligned"] = False
            else:
                hueco.update(_por_dentro(G, m, ident, x))
            fila["holes"].append(hueco)
        _sujeta(G, m, ident, fila)
        (fila["gap_mm"], fila["gaps"], fila["gap_without_material"],
         fila["gap_uncertainty_mm"]) = _hueco(G, m, ident)
        datos["connections"].append(fila)


def _cuerpos_de_une(m: Modelo, u: dict, x: str) -> list:
    """Los cuerpos de un elemento de `une`: la pieza; de un componente, la parte de su fijación si la unión rosca en
    él con fijación (ninguno si su ficha no dibuja esa parte), y si no, todas sus partes."""
    if x not in m.fichas:
        return [x]
    if "mounting_hole" in u and x == u["joins"][-1]:
        return [n for n in _de(m, x) if n == f"{x}.{_fijacion(m.fichas, u)['on']}"]
    return [n for n in _de(m, x)]


def _hueco(G, m: Modelo, ident: str) -> tuple:
    """(gap_mm, huecos, sin_material, incertidumbre) de la unión. Lo que cuenta de cada elemento de `une` es su
    material dentro del cilindro del radio de la cabeza alrededor del eje del tornillo (de la cara de abajo de la
    cabeza a la punta, medio milímetro más a cada lado): lo que la cabeza aprieta contra la tuerca o la rosca. Sus
    sólidos se ordenan por la geometría, desde la cabeza (su punto más bajo a lo largo del eje), no por el orden
    escrito en `une`; el hueco entre
    dos seguidos de elementos distintos es la distancia mínima entre ellos (0 si se tocan o se solapan) y el de la
    unión, la suma: lo que el tornillo cierra al apretar. Con la distancia, y no con lo que ocupa cada uno a lo largo
    del eje, el hueco entre dos caras paralelas no cambia si el tornillo va inclinado. Dos sólidos seguidos del mismo
    elemento no suman (es la misma pieza); un elemento que el tornillo atraviesa dos veces con otro en medio (una
    horquilla) suma sus dos huecos. Un elemento sin material en el cilindro (un espaciador con el agujero mayor que la
    cabeza, o la parte de un componente que su ficha no dibuja) deja el hueco sin medir: (None, [], [los elementos], 0).
    La incertidumbre, la suma de las de cada distancia
    (G.incertidumbre: con un trozo de OCCT teselado frente a una malla)."""
    u = m.uniones[ident]
    d, largo, p, eje = m.tornillos[ident]
    _, cd, _ = m.cabezas[ident]
    radio = (cd if cd is not None else recibo.CABEZA_D * d) / 2
    marco = G.marco(p, eje)
    trozos, sin_material = [], []
    for k, x in enumerate(dict.fromkeys(u["joins"])):
        suyos = [(z, k, x, s) for n in _cuerpos_de_une(m, u, x)
                 for z, s in G.solidos_en_eje(G.mover(m.cuerpos[n].forma, marco), radio, -0.5, largo + 0.5)]
        if not suyos:
            sin_material.append(x)
        trozos.extend(suyos)
    if sin_material:
        return None, [], sin_material, 0.0
    trozos.sort(key=lambda t: (t[0], t[1]))
    total, huecos, inc = 0.0, [], 0.0
    for (_, _, a, sa), (_, _, b, sb) in zip(trozos, trozos[1:]):
        if a == b:
            continue
        h = G.distancia(sa, sb)
        huecos.append({"between": [a, b], "gap_mm": G.r(h)})
        total += h
        inc += G.incertidumbre(sa, sb)
    return G.r(total), huecos, [], G.r(inc)


def _largo_sin_fijacion(G, m: Modelo, ident: str) -> dict:
    """El largo de un tornillo sin fijación de ficha, a lo largo de su eje desde el punto bajo la cabeza. Con tuerca:
    el grueso hasta la cara de salida de la última pieza más la tuerca supuesta. En plástico, metal o inserto: la punta
    dentro de la pieza donde rosca (la última de `une`), pasada su cara de entrada y sin salir por la otra."""
    u = m.uniones[ident]
    d, largo, _, _ = m.tornillos[ident]
    rosca_en = u["screw"]["threads_into"]
    ultima = u["joins"][-1]
    fila = {"length_mm": largo, "threads_into": rosca_en, "part": ultima, "goes_through_mm": None, "goes_in": True,
            "reason": None}
    if ultima in m.fichas:                 # un componente sin fijación: su envolvente no dice dónde rosca
        fila.update(goes_in=None, reason=None, not_measured=f"{ultima} is a bought component and the connection does not "
                                                      "name its fixing: it is not known where it threads in")
        return fila
    _, tramo, _ = _perfil(G, m, ident, ultima)
    if rosca_en == "nut":
        tuerca = G.r(recibo.TUERCA_ALTO * d)
        fila["nut_height_mm"], fila["needed_mm"] = tuerca, None
        if tramo is None:
            fila.update(goes_in=False, reason=f"its axis does not go through {ultima}")
            return fila
        grueso = tramo[1]
        falta = G.r(grueso + tuerca)
        fila.update(goes_through_mm=G.r(grueso), needed_mm=falta)
        if largo < falta - EPS:
            fila.update(goes_in=False, reason=f"it goes through {_num(G.r(grueso))} mm and with the assumed nut "
                                           f"({_num(tuerca)} mm) it needs {_num(falta)} mm")
        return fila
    fila.update(grip_mm=None, sticks_out_mm=None)
    if tramo is None:
        fila.update(goes_in=False, reason=f"it does not reach {ultima}: its axis does not go through it")
        return fila
    entrada, salida = tramo
    agarre = G.r(min(largo, salida) - entrada)
    asoma = G.r(largo - salida) if largo > salida + EPS else 0.0
    fila.update(goes_through_mm=G.r(entrada), grip_mm=agarre, output_mm=G.r(salida), sticks_out_mm=asoma)
    if agarre <= EPS:
        fila.update(goes_in=False, reason=f"it does not reach {ultima}: it is {_num(G.r(entrada - largo))} mm short")
    return fila


def _perfil(G, m: Modelo, ident: str, x: str):
    """(forma de la pieza x en el marco del tornillo, primer tramo [a, b] de Z con material de x alrededor del eje,
    radio con que se halló) o (forma, None, None) si el eje no tiene material de x a menos de BUSCA_AGUJERO · d. Se
    busca primero a menos de d (lo que pisa la cabeza: un agujero de paso normal) y después más lejos."""
    clave = (ident, x)
    if clave not in m.perfiles:
        d, largo, p, eje = m.tornillos[ident]
        _, _, ch = m.cabezas[ident]
        local = G.mover(m.cuerpos[x].forma, G.marco(p, eje))
        hallado = (local, None, None)
        for radio in (d, recibo.BUSCA_AGUJERO * d):
            tramos = [tr for tr in G.tramos_en_eje(local, radio, -(ch or 0) - 0.5, largo + 100) if tr[1] > EPS]
            if tramos:
                hallado = (local, tramos[0], radio)
                break
        m.perfiles[clave] = hallado
    return m.perfiles[clave]


def _por_dentro(G, m: Modelo, ident: str, x: str) -> dict:
    """¿El eje del tornillo pasa por un agujero de la pieza x (rodeado de su material)? Se mira a varias alturas del
    primer tramo de x a lo largo del eje, empezando justo bajo la cabeza o en la cara de entrada. Si a ninguna altura
    está rodeado pero a alguna tiene material a los dos lados opuestos (a menos de BUSCA_AGUJERO · d por cada lado), pasa
    por una ranura abierta. → {inside, abierto, hole_d_mm (la cuerda mínima del agujero cerrado a la primera
    altura rodeada), width_mm (el de la ranura abierta), axis_to_mm (si no pasa: distancia del eje a la pieza)}."""
    d, largo, p, eje = m.tornillos[ident]
    _, _, ch = m.cabezas[ident]
    local, tramo, _ = _perfil(G, m, ident, x)
    if tramo is not None:
        a, b = tramo
        a0 = max(a, 0.0)
        if b - a0 > 2 * EPS:
            delta = min(0.05, (b - a0) / 2)
            niveles = [a0 + delta, a0 + (b - a0) / 4, (a0 + b) / 2, a0 + 3 * (b - a0) / 4, b - delta]
        else:
            niveles = [(a + b) / 2]
        abierta = None
        for z in niveles:
            golpes = G.rayos(local, z, recibo.BUSCA_AGUJERO * d)
            cuerda = G.cuerda_minima(golpes)
            if all(g is not None for g in golpes):
                return {"inside": True, "open": False, "hole_d_mm": cuerda, "width_mm": None,
                        "axis_to_mm": None}
            if abierta is None and cuerda is not None:
                abierta = cuerda
        if abierta is not None:
            return {"inside": True, "open": True, "hole_d_mm": None, "width_mm": abierta, "axis_to_mm": None}
    lejos = G.distancia_a_segmento(m.cuerpos[x].forma, p - eje * ((ch or 0) + 0.5), p + eje * (largo + 100))
    return {"inside": False, "open": None, "hole_d_mm": None, "width_mm": None, "axis_to_mm": G.r(lejos)}


def _sujeta(G, m: Modelo, ident: str, fila: dict):
    """La cabeza supuesta (Ø, alto y distancia a la primera pieza) y si el tornillo sujeta lo que atraviesa: por cada
    pieza, en el orden de `une`, el eje por dentro de un agujero suyo; en la primera, además, el agujero menor que la
    cabeza y la cabeza apoyada (a no más de ASIENTO_MAX). La primera que falla da el motivo. Si la distancia de la
    cabeza a la pieza se mide con la malla teselada y con su incertidumbre (G.incertidumbre) puede pasar de ASIENTO_MAX
    y puede no, no se decide: `clamped` None, el porqué en `not_clamped` y a mirar (salvo que otra pieza falle). Con un
    componente comprado bajo la cabeza o en medio, True solo si su ficha declara el agujero (_componentes)."""
    u = m.uniones[ident]
    tipo, cd, ch = m.cabezas[ident]
    primera = u["joins"][0]
    cab = {"type": tipo, "diameter_mm": None if cd is None else G.r(cd), "height_mm": None if ch is None else G.r(ch),
           "part": primera, "to_part_mm": None, "to_part_uncertainty_mm": 0.0}
    if cd is not None:
        cabeza, partes = m.cuerpos[ident].cabeza, [m.cuerpos[n].forma for n in _de(m, primera)]
        cab["to_part_mm"] = G.r(min(G.distancia(cabeza, x) for x in partes))
        cab["to_part_uncertainty_mm"] = max(G.incertidumbre(cabeza, x) for x in partes)
    fila["head"] = cab
    fila["clamped"], fila["not_clamped"] = True, None
    componentes = _componentes(G, m, ident, fila["length"])
    if ident in m.agujeros_de_ficha:
        fila["datasheet_holes"] = [
            {"component": x, "mounting_hole": f["id"], "diameter_mm": f["thread"].get("hole_diameter_mm", {}).get("value")}
            for x, f in m.agujeros_de_ficha[ident]]
    inc = cab["to_part_uncertainty_mm"]
    for h in fila["holes"]:
        motivo = None
        if h["inside"] is False:
            motivo = f"it does not go through it: the axis is {_num(h['axis_to_mm'])} mm away"
        elif h["inside"] and h["part"] == primera and cd is not None:
            if h["open"] and h["width_mm"] >= cd - EPS:
                motivo = f"the head (Ø{_num(G.r(cd))}) slips through its open slot of {_num(h['width_mm'])} mm"
            elif not h["open"] and h["hole_d_mm"] >= cd - EPS:
                motivo = f"the head (Ø{_num(G.r(cd))}) slips through its hole of Ø{_num(h['hole_d_mm'])}"
            elif cab["to_part_mm"] - inc > recibo.ASIENTO_MAX + EPS:
                motivo = f"the head is {_num(cab['to_part_mm'])} mm from it: it does not rest on it"
            elif cab["to_part_mm"] + inc > recibo.ASIENTO_MAX + EPS:
                fila["clamped"], fila["not_clamped"] = None, {
                    "part": h["part"],
                    "reason": f"the head is {_num(cab['to_part_mm'])} mm from it with the tessellated mesh (± "
                              f"{_num(inc)} mm): it cannot be decided whether it rests on it (at no more than "
                              f"{_num(recibo.ASIENTO_MAX)} mm)"}
        if motivo:
            fila["clamped"], fila["not_clamped"] = False, {"part": h["part"], "reason": motivo}
            return
    if componentes["clamped"] is False or (componentes["clamped"] is None and fila["clamped"]):
        fila.update(componentes)


def _componentes(G, m: Modelo, ident: str, largo_: dict) -> dict:
    """Los componentes comprados de `une`. Las formas de su ficha no dibujan los agujeros: que el tornillo los sujeta solo
    se dice si la ficha declara el de paso (_agujero_declarado) y la cabeza apoya en ellas con su sitio libre
    (_cabeza_sobre). Que no, midiendo contra esas formas: el eje no pasa por ellas, debajo de la cabeza no queda nada
    suyo, no apoya o no llega. → {sujeta: True, None o False, not_clamped: el primero que falla o, si ninguno, el primero
    sin comprobar}; los que quedan a mirar, en `m.sin_agujero` (del último sin fijación, su agujero no: ya lo dice
    `length_not_checked`)."""
    u = m.uniones[ident]
    d = m.tornillos[ident][0]
    cd = m.cabezas[ident][1]
    falla = falta = None
    for k, x in enumerate(dict.fromkeys(u["joins"])):
        if x not in m.fichas:
            continue
        ultimo = k > 0 and x == u["joins"][-1]
        estorba = _en_la_cabeza(G, m, ident, x)
        agujero = cabeza = motivo = None
        if ultimo and "mounting_hole" in u:
            motivo = _fijacion_de_paso(m, ident, x)
        else:
            motivo, desde, hueco = _formas_en_el_eje(G, m, ident, x, k == 0)
            if motivo is None and not ultimo:
                motivo, agujero = _agujero_declarado(G, m, ident, x, k == 0, hueco)
            if motivo is None and k == 0:
                motivo, cabeza = _cabeza_sobre(G, m, ident, x, desde, hueco, estorba)
        if motivo:
            falla = falla or {"part": x, "reason": motivo}
            continue
        if ultimo and "mounting_hole" not in u:
            falta = falta or {"part": x, "reason": largo_["not_measured"]}
        if k > 0 and any(estorba):
            cabeza = (f"a part of it takes up the place of the head: it rises {_num(estorba[0])} mm above its face"
                      if estorba[0] else f"a part of it cuts {_num(estorba[1])} mm into the head")
        sin_asiento = k == 0 and (cd is None or cabeza != APOYA)
        if not (agujero or sin_asiento or any(estorba)):
            continue
        motivo = "; ".join(t for t in (agujero, cabeza) if t)
        if any(estorba):
            motivo += ", and it is not known either whether it goes in that far"
        falta = falta or {"part": x, "reason": motivo}
        nombre = "the head" + ("" if cd is None else f" (Ø{_num(G.r(cd))} mm)")
        que = [f"that the M{_num(d)} passes"] if agujero else []
        if any(estorba):
            que.append(f"that {nombre} has room")
        elif sin_asiento:
            que.append(f"that {nombre} seats")
        elif k == 0:
            que.append(f"that {nombre} does not slip through")
        declarar = "its datasheet, with its measured diameter (a fixing with a thread of type `through`)"
        quitar = [f"by declaring that hole in {declarar}"] if agujero else []
        if any(estorba):
            quitar.append("by drawing the place of the head in the shapes of its datasheet")
        como = f". The warning goes away {' and '.join(quitar)}" if quitar else ""
        if sin_asiento and not any(estorba):
            como = f". With that hole declared in {declarar}, only the question of the head would be left" if agujero else ""
        m.sin_agujero.append({
            "type": "hole_not_checked", "connection": ident, "component": x, "inserted_mm": estorba[0],
            "overlaps_mm": estorba[1],
            "text": f"it has not been checked that screw {ident} holds {x}: {motivo}. To review on the component: "
                     f"{' and '.join(que)}{como}"})
    return {"clamped": False if falla else None if falta else True, "not_clamped": falla or falta}


APOYA = "the head rests on the component's shapes"


def _locales(G, m: Modelo, ident: str, x: str) -> list:
    """Las partes del componente x en el marco del tornillo (el eje, +Z; el punto bajo la cabeza, el origen)."""
    _, _, p, eje = m.tornillos[ident]
    return [G.mover(m.cuerpos[n].forma, G.marco(p, eje)) for n in _de(m, x)]


def _tramos_desde_arriba(G, local, radio: float) -> list:
    """Los tramos de la forma (en el marco del tornillo) a menos de `radio` del eje, desde su punto más alto hasta 1 mm por
    debajo de la cara de la cabeza."""
    arriba = G.caja(local).Get()[2]
    return G.tramos_en_eje(local, radio, arriba - 1, 1) if arriba < 1 else []


def _en_la_cabeza(G, m: Modelo, ident: str, x: str) -> tuple:
    """(inserted_mm, overlaps_mm): lo que el material del componente x que llega a la cara de la cabeza sube por encima de ella,
    y lo que otro suyo que no llega entra en la cabeza por arriba. 0 lo que no pasa de ASIENTO_MAX (o de
    TOLERANCIA_CHOQUE en volumen); (None, None) sin cabeza modelada. Las partes que estorban, en `m.cabeza_metida`."""
    _, cd, ch = m.cabezas[ident]
    if cd is None:
        return None, None
    dentro = G.cilindro((0, 0, -ch), (0, 0, 1), cd / 2, ch - recibo.ASIENTO_MAX)
    metida = pisa = 0.0
    for n, local in zip(_de(m, x), _locales(G, m, ident, x)):
        if G.comun(local, dentro) <= recibo.TOLERANCIA_CHOQUE:
            continue
        m.cabeza_metida.add((ident, n))
        for a, b in _tramos_desde_arriba(G, local, cd / 2):
            if b > -recibo.ASIENTO_MAX:
                metida = max(metida, -a)
            elif b > -ch:
                pisa = max(pisa, b - max(a, -ch))
    return G.r(metida), G.r(pisa)


def _formas_en_el_eje(G, m: Modelo, ident: str, x: str, primera: bool) -> tuple:
    """(motivo, desde, hueco): por qué el tornillo no puede sujetar el componente x según sus formas, o None; la z a la
    que empieza lo suyo bajo la cabeza, a menos de su radio (None: nada); y, si el eje pasa por un hueco que dejan esas
    formas, su ancho."""
    d, largo, p, eje = m.tornillos[ident]
    _, cd, _ = m.cabezas[ident]
    nombres, lejos = _de(m, x), largo + 100
    locales = _locales(G, m, ident, x)
    desde = min((t[0] for f in locales for t in G.tramos_en_eje(f, (cd or recibo.CABEZA_D * d) / 2, 0, lejos)),
                default=None)
    eje_a = min(G.distancia_a_segmento(m.cuerpos[n].forma, p, p + eje * lejos) for n in nombres)
    hueco = None
    if eje_a > EPS:
        dentro = [h for h in (_por_dentro(G, m, ident, n) for n in nombres) if h["inside"]]
        if dentro:
            hueco = min(h["hole_d_mm"] or h["width_mm"] for h in dentro)
        else:
            fuera = min(G.distancia_a_segmento(m.cuerpos[n].forma, p - eje * lejos, p + eje * lejos) for n in nombres)
            if fuera > EPS:
                return (f"the axis does not go through the shapes of its datasheet: it is {_num(G.r(fuera))} mm from "
                        "them", desde, None)
    if desde is None and hueco is None and (cd is not None or not primera):
        return ("nothing of it is left under the head: the shapes of its datasheet end above the face of the head", None,
                None)
    if desde is None and primera and cd is not None:
        return f"the head (Ø{_num(G.r(cd))}) slips through the gap of {_num(hueco)} mm its shapes leave", None, hueco
    llega = min((t[0] for f in locales for t in G.tramos_en_eje(f, d / 2, 0, lejos)), default=desde)
    if llega is not None and llega > largo - EPS:
        falta = G.r(llega - largo)
        return (f"it does not reach the shapes of its datasheet: it is {_num(falta)} mm short" if falta > EPS else
                "it does not go into the shapes of its datasheet: the tip stays at their face", desde, hueco)
    return None, desde, hueco


def _agujero_declarado(G, m: Modelo, ident: str, x: str, primera: bool, hueco) -> tuple:
    """(motivo, pendiente) del agujero del componente x por el que pasa el tornillo: el que declara su ficha, una fijación
    con rosca de tipo `through` alineada con él (DESVIO_MAX, como la fijación donde rosca; un agujero pasante vale por sus
    dos lados) en lo que recorre su vástago. Falla (motivo) si es menor que el tornillo o, bajo la cabeza, si no es menor
    que ella. Queda pendiente si no hay ninguno, si a su dato le falta el diámetro o el largo, si no cubre todo lo macizo
    que atraviesa el vástago o si con su desvío no le queda aire."""
    d, largo, p, eje = m.tornillos[ident]
    _, cd, _ = m.cabezas[ident]
    colocacion = next(c["placement"] for c in m.c["components"] if c["id"] == x)
    suyos, faltan = [], []
    for f in m.fichas[x]["mounting_holes"]:
        rosca = f["thread"]
        if rosca.get("type") != "through" or f["position_mm"]["value"] is None:
            continue
        fp = G.punto_colocado(colocacion, f["position_mm"]["value"])
        fu = G.unitario(G.vector_colocado(colocacion, f["axis"]))
        desvio = max(G.distancia_a_recta(q, fp, fu) for q in (p, p + largo * eje))
        if desvio > recibo.DESVIO_MAX + EPS:
            continue
        diametro = rosca.get("hole_diameter_mm", {}).get("value")
        hondo = [rosca[c]["value"] for c in ("usable_depth_mm", "free_length_mm") if c in rosca]
        z = float((fp - p) @ eje)
        z0, z1 = sorted((z, z + (0 if None in hondo else sum(hondo)) * float(fu @ eje)))
        if None not in hondo and (z1 <= EPS or z0 >= largo - EPS):
            continue
        m.agujeros_de_ficha.setdefault(ident, []).append((x, f))
        if diametro is None or None in hondo:
            faltan.append(f"its datasheet declares a clearance hole there ({f['id']}) without its "
                          f"{'diameter' if diametro is None else 'depth'}")
            continue
        suyos.append((z0, z1, diametro, desvio, f["id"]))
    for z0, _, diametro, _, nombre in suyos:
        if diametro < d - EPS:
            return (f"the M{_num(d)} does not go through the Ø{_num(diametro)} mm hole its datasheet declares "
                    f"({nombre})"), None
        if primera and cd is not None and z0 <= recibo.ASIENTO_MAX and diametro >= cd - EPS:
            return (f"the head (Ø{_num(G.r(cd))}) slips through the Ø{_num(diametro)} mm hole its datasheet declares "
                    f"({nombre})"), None
    if faltan:
        return None, faltan[0]
    if not suyos:
        return None, "its datasheet does not declare the hole it goes through" + (
            " and its shapes are solid" if hueco is None else f" (its shapes leave a gap of {_num(hueco)} mm there)")
    macizo = [t for f in _locales(G, m, ident, x) for t in G.tramos_en_eje(f, d / 2, 0, largo)]
    for a, b in macizo:
        for z0, z1, *_ in sorted(suyos):
            if z0 <= a + recibo.ASIENTO_MAX:
                a = max(a, z1)
            else:
                b = min(b, z0)
                break
        if b - a > recibo.ASIENTO_MAX:
            return None, (f"the hole its datasheet declares ({', '.join(s[4] for s in suyos)}) does not cover "
                          f"everything it goes through: between {_num(G.r(a))} and {_num(G.r(b))} mm under the head "
                          "its shapes are solid")
    for _, _, diametro, desvio, nombre in suyos:
        if diametro < d + 2 * desvio - EPS:
            return None, (f"the Ø{_num(diametro)} mm hole its datasheet declares ({nombre}) is {_num(G.r(desvio))} mm "
                          f"from the axis: the M{_num(d)} is left without clearance")
    return None, None


def _fijacion_de_paso(m: Modelo, ident: str, x: str):
    """Por qué no pasa el tornillo por la fijación que nombra su unión, si es un agujero de paso (con tuerca) y su ficha
    lo declara menor que él; si no, None."""
    d = m.tornillos[ident][0]
    f = _fijacion(m.fichas, m.uniones[ident])
    diametro = f["thread"].get("hole_diameter_mm", {}).get("value")
    if f["thread"].get("type") != "through" or diametro is None:
        return None
    m.agujeros_de_ficha.setdefault(ident, []).append((x, f))
    if diametro < d - EPS:
        return f"the M{_num(d)} does not go through the Ø{_num(diametro)} mm hole its datasheet declares ({f['id']})"
    return None


def _cabeza_sobre(G, m: Modelo, ident: str, x: str, desde, hueco, estorba: tuple) -> tuple:
    """(motivo, cómo queda) de la cabeza sobre el componente x, el primero de `une`: falla (motivo) si lo primero que
    queda debajo de su cara está a más de ASIENTO_MAX, haya lo que haya al lado; si no, si apoya (APOYA), si solo toca
    con el borde, si está metida en sus formas o, avellanada, lo medido."""
    d, largo, _, _ = m.tornillos[ident]
    _, cd, _ = m.cabezas[ident]
    locales = _locales(G, m, ident, x)
    if cd is None:
        sube = min((t[0] for f in locales for t in _tramos_desde_arriba(G, f, recibo.CABEZA_D * d / 2) if t[1] > EPS),
                   default=0.0)
        return None, "the `countersunk` head is not modeled: " + (
            "the component's shapes end at the point under the head or above it" if desde is None else
            f"the component's shapes start {_num(desde)} mm beyond the point under the head" if desde > EPS else
            f"the point under the head is {_num(G.r(-sube))} mm inside the component's shapes" if sube < -EPS else
            "the component's shapes start at the point under the head")
    metida, pisa = estorba
    bajo = G.bajo_el_disco(locales, cd / 2, recibo.ASIENTO_MAX, largo + 100)
    junto = G.bajo_el_disco(locales, d / 2, recibo.ASIENTO_MAX, largo + 100)
    if metida and (bajo is None or (junto is None and hueco is None)):     # lo de debajo sigue por encima de la cara
        como = (f"the head is {_num(metida)} mm inside the component's shapes: either there is a recess there that the "
                "datasheet does not draw, or it collides")
        return None, como + (f"; another part of it cuts {_num(pisa)} mm into the head" if pisa else "")
    if bajo is not None and bajo > recibo.ASIENTO_MAX + EPS:
        return f"the head is {_num(bajo)} mm from the shapes of its datasheet: it does not rest on them", None
    como = APOYA
    if junto is not None and junto > recibo.ASIENTO_MAX + EPS:
        como = ("the head only touches the component's shapes with its edge: next to the axis they are "
                f"{_num(round(junto, 2))} mm away")
    if metida:
        como += f", but another part of it takes up its place: it rises {_num(metida)} mm above its face"
    if pisa:
        como += f", but another part of it cuts {_num(pisa)} mm into it"
    return None, como


METRICA = re.compile(r"(?<![A-Za-z0-9])M(\d+(?:[.,]\d+)?)(?![\d.,])")


def _metricas(texto) -> list:
    """Los diámetros de las métricas que nombra la designación de una rosca de ficha («M2 autorroscante» → [2.0],
    «M2/M2.5» → [2.0, 2.5]); vacía si no nombra ninguna o no es un texto."""
    if not isinstance(texto, str):
        return []
    return list(dict.fromkeys(float(g.replace(",", ".")) for g in METRICA.findall(texto)))


def _angulos(limites, paso: float) -> list:
    """De limites[0] a limites[1] con el paso, los dos extremos y el cero, ordenados."""
    out = {0.0, float(limites[0]), float(limites[1])}
    for signo, tope in ((1, limites[1]), (-1, limites[0])):
        k = 1
        while k * paso < abs(tope) - EPS:
            out.add(round(signo * k * paso, 6))
            k += 1
    return sorted(out)


def _paso_de_serie(radio: float) -> float:
    """El mayor paso en décimas de grado, entre PASO_MIN y PASO_GRADOS, con el que un punto a `radio` del eje recorre
    como mucho ARCO_MAX entre dos ángulos mirados."""
    if radio <= EPS:
        return recibo.PASO_GRADOS
    p = math.floor(math.degrees(recibo.ARCO_MAX / radio) * 10 + 1e-9) / 10
    return min(recibo.PASO_GRADOS, max(recibo.PASO_MIN, p))


def _radio_max(G, m: Modelo, nombres, punto, direccion) -> float:
    """Cota superior de la distancia al eje de lo que gira: la esquina más lejana de la caja ajustada de cada cuerpo."""
    radio = 0.0
    for n in nombres:
        x0, y0, z0, x1, y1, z1 = _caja_ajustada(G, m.cuerpos[n]).Get()
        for q in ((x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)):
            radio = max(radio, G.distancia_a_recta(q, punto, direccion))
    return radio


class _Cotas:
    """Cotas inferiores de la distancia de cada par (a, que gira con la junta, y b, fijo) sacadas de lo ya medido en
    otros ángulos. Entre dos ángulos, un punto de a a radio ρ del eje se mueve como mucho ρ·Δθ (Δθ en radianes: el arco,
    que no es menor que la cuerda), así que la distancia no baja más que eso. Y solo cuentan los puntos de a que pueden
    quedar a menos de CERCA de b: los que están a más de (radio de b + CERCA) del eje no se acercan a b a menos de
    CERCA en ningún ángulo (la distancia al eje cambia menos que la distancia entre dos puntos). Los radios, de la caja
    de cada cuerpo (`Cuerpo.caja`, la misma con que se descartan pares): las esquinas más lejanas del eje. Con piezas en
    malla, los umbrales llegan hasta CERCA + `margen` (la mayor incertidumbre de un par, G.incertidumbre_max): con eso
    se ensanchan el radio y el tubo."""

    def __init__(self, G, m: Modelo, junta: dict, radios: dict):
        self.G, self.m, self.eje = G, m, (junta["axis"]["point_mm"], junta["axis"]["direction"])
        self.radios = radios
        self.margen = G.incertidumbre_max()
        self.ultima: dict = {}         # (a, b, lado) → (ángulo, cota) de la última medida de ese lado
        self.primera: dict = {}        # (a, b) → (ángulo, cota) de la medida más cerca del cero
        self.bandas: dict = {}         # cuerpo → su banda alrededor del eje (geometria.banda_al_eje)
        self.lejos: dict = {}          # (a, b) → ¿a más de CERCA en cualquier ángulo? (por el tubo)

    def anotar(self, a: str, b: str, lado: int, ang: float, d: float):
        """`d`: la distancia medida en `ang` o una cota inferior suya (la de las cajas)."""
        self.ultima[(a, b, lado)] = (ang, d)
        p = self.primera.get((a, b))
        if p is None or abs(ang) < abs(p[0]):
            self.primera[(a, b)] = (ang, d)

    def _banda(self, n: str) -> tuple:
        if n not in self.bandas:
            self.bandas[n] = self.G.banda_al_eje(self.m.cuerpos[n].forma, *self.eje)
        return self.bandas[n]

    def lejos_siempre(self, a: str, b: str) -> bool:
        """¿a, girado a cualquier ángulo, queda a más de CERCA + margen de b, y su malla teselada también? Sí si uno no
        tiene material en el tubo coaxial que envuelve al otro ensanchado CERCA + MARGEN_TUBO + 2·margen
        (geometria.sin_nada_en_el_tubo): de verdad quedan a más de eso y la malla se aparta como mucho `margen`. Se
        mira una vez."""
        if (a, b) not in self.lejos:
            G, x, y = self.G, self.m.cuerpos[a], self.m.cuerpos[b]
            margen = recibo.CERCA + MARGEN_TUBO + 2 * self.margen
            self.lejos[(a, b)] = (G.sin_nada_en_el_tubo(x.forma, *self.eje, self._banda(b), margen)
                                  or G.sin_nada_en_el_tubo(y.forma, *self.eje, self._banda(a), margen))
        return self.lejos[(a, b)]

    def cota(self, a: str, b: str, lado: int, ang: float, tubo: bool = False) -> float:
        """Cota de la distancia de a girado a `ang` a b, para compararla con un umbral que no pase de CERCA + margen
        (SEPARADOS o CERCA, más la incertidumbre del par): si la cota llega al umbral, la distancia también (con el
        radio «de b + CERCA + margen», los puntos de a que no cuenta están a más de eso de b; por eso no sirve como
        cota contra umbrales mayores). -inf sin nada medido. Con `tubo`, si lo medido no llega a CERCA + margen, se
        mira además el tubo (lejos_siempre): si a nunca se acerca a b, CERCA + margen."""
        tope = recibo.CERCA + self.margen
        radio = min(self.radios[a], self.radios[b] + tope)
        mejor = -math.inf
        for x in (self.ultima.get((a, b, lado)), self.primera.get((a, b))):
            if x is not None:
                mejor = max(mejor, x[1] - radio * math.radians(abs(ang - x[0])))
        if tubo and mejor < tope and self.lejos_siempre(a, b):
            return tope
        return mejor


def _pares_de_holgura(m: Modelo, moviles: set) -> dict:
    """{(a que gira, b fijo): (x, y)}: los pares cuya distancia en cada ángulo de la junta mide _holguras, en su orden."""
    out: dict = {}
    for h in m.c.get("clearances", []):
        a, b = (_de(m, x) for x in h["between"])
        if all(n in moviles for n in a + b) or not any(n in moviles for n in a + b):
            continue
        for x in a:
            for y in b:
                if (x in moviles) != (y in moviles):
                    out.setdefault((x, y) if x in moviles else (y, x), (x, y))
    return out


class _CribaHolgura:
    """¿Puede la distancia de a (que gira) a b (fijo), redondeada, bajar de `medida` (la montada de su holgura) en un
    ángulo? Lo que gira se parte en tres losas normales al eje: la de por debajo y la de por encima de lo que ocupa b a
    lo largo del eje (las esquinas de su caja) ensanchado medida − 3e-7, y la del medio. Un punto de una losa de fuera
    queda de b a no menos que la diferencia de z, que girar no cambia: si esa diferencia, redondeada, no baja de
    `medida`, la losa no cuenta en ningún ángulo. La del medio (sus sólidos) se mide en cada ángulo con OCCT: si queda
    a `medida` + 1e-6 o más, la distancia de a a b no baja de `medida` redondeada y la holgura no cambia en ese ángulo.
    No criba (se mide todo) si una losa de fuera no cumple, si la del medio es casi todo a, si OCCT no la parte bien o
    si casi nunca demuestra nada (deja de mirar tras 5 fallos con más del doble de fallos que aciertos)."""

    def __init__(self, G, m: Modelo, a: str, b: str, eje: tuple, medida: float):
        self.G, self.medida, self.fija = G, medida, m.cuerpos[b].forma
        self.activa, self.piezas, self.cota_fuera = False, [], math.inf
        self.sirve = self.falla = 0
        zb0, zb1 = G.z_de_caja(m.cuerpos[b].caja, *eje)
        za0, za1 = G.z_de_caja(m.cuerpos[a].caja, *eje)
        c0, c1 = zb0 - medida + 3e-7, zb1 + medida - 3e-7
        for hueco, hay in ((zb0 - c0, za0 < c0), (c1 - zb1, za1 > c1)):
            if hay:
                if G.r(hueco) < medida:
                    return
                self.cota_fuera = min(self.cota_fuera, hueco)
        if za1 > c0 and za0 < c1:
            piezas = G.en_losa(m.cuerpos[a].forma, *eje, max(c0, za0 - 1), min(c1, za1 + 1))
            if piezas is None or sum(G.volumen(x) for x in piezas) > 0.6 * G.volumen(m.cuerpos[a].forma):
                return
            self.piezas = piezas
        self.activa = True

    def cota(self, t):
        """Con a girado por t: una cota inferior de su distancia a b si demuestra que, redondeada, no baja de la
        medida; si no, None (hay que medirla)."""
        if not self.activa:
            return None
        d = min((self.G.distancia(self.G.mover(x, t), self.fija) for x in self.piezas), default=math.inf)
        if d >= self.medida + 1e-6:
            self.sirve += 1
            return min(self.cota_fuera, d)
        self.falla += 1
        if self.falla >= 5 and self.falla > 2 * self.sirve:
            self.activa = False            # casi nunca demuestra nada: deja de costar (solo cambia el tiempo)
        return None


def _montadas(G, m: Modelo) -> list:
    """La distancia montada de cada holgura (la misma medida que pone _holguras en assembled_mm), una vez."""
    if m.holguras_montadas is None:
        m.holguras_montadas = []
        for h in m.c.get("clearances", []):
            a, b = (_de(m, x) for x in h["between"])
            m.holguras_montadas.append(min(G.distancia(m.cuerpos[x].forma, m.cuerpos[y].forma) for x in a for y in b))
    return m.holguras_montadas


def _barrido(G, m: Modelo, datos: dict, paso_pedido: float | None) -> dict:
    """Cada junta barrida; → {junta: {ángulo: {nombre del cuerpo que gira: (forma, caja)}}} para las holguras. El paso,
    el pedido o el de serie de la junta (_paso_de_serie). En cada ángulo, además del choque, el aire entre lo que gira y
    lo que no sin holgura declarada (m.cercanos_giro). Por cada par, con las cajas primero y, después, con lo medido en
    otros ángulos (_Cotas): el aire no se mide donde la cota no baja de CERCA (ahí no hay nada que anotar) y el volumen
    común no se calcula donde la cota o la distancia medida en ese ángulo pasan de SEPARADOS (no hay volumen común).
    Las distancias que piden las holguras se miden aquí una vez y se guardan en m.distancias_giro."""
    posiciones: dict = {}
    con_holgura = {frozenset(h["between"]) for h in m.c.get("clearances", [])}
    for j in m.c.get("joints", []):
        moviles = m.moviles[j["id"]]
        orden = sorted(moviles, key=list(m.cuerpos).index)
        fijos = [n for n in m.cuerpos if n not in moviles]
        pares = [(a, b) for a in orden for b in fijos if not _excluido(m, m.cuerpos[a], m.cuerpos[b])]
        de_cabeza = {(a, b) for a in orden for b in fijos if _solo_la_cabeza(m, m.cuerpos[a], m.cuerpos[b])}
        pares += [(a, b) for a in orden for b in fijos if (a, b) in de_cabeza]
        radio = _radio_max(G, m, orden, j["axis"]["point_mm"], j["axis"]["direction"])
        for z in m.zonas:                  # una zona que gira con su parte cuenta para el arco como un cuerpo
            if z.nodo in m.nodos_moviles[j["id"]]:
                radio = max(radio, G.radio_de_caja(G.caja_ajustada(z.forma), j["axis"]["point_mm"],
                                                   j["axis"]["direction"]))
        paso = paso_pedido or _paso_de_serie(radio)
        arco = radio * math.radians(paso)
        angulos = _angulos(j["limits_deg"], paso)
        primero: dict = {1: None, -1: None}
        dudoso: dict = {1: None, -1: None}     # el primer ángulo de cada lado con un choque que no se puede decidir
        vistos: dict = {}
        posiciones[j["id"]] = {}
        sin_holgura = [(a, b) for a, b in pares
                       if frozenset((m.cuerpos[a].dueno, m.cuerpos[b].dueno)) not in con_holgura
                       and ((a, b) in de_cabeza or not _por_su_agujero(m, m.cuerpos[a], m.cuerpos[b]))]
        de_aire = set(sin_holgura)
        de_holgura = _pares_de_holgura(m, moviles)
        eje = (j["axis"]["point_mm"], j["axis"]["direction"])
        medida0: dict = {}                 # (x, y) → la mayor medida montada de las holguras que lo miden, redondeada
        for h, d in zip(m.c.get("clearances", []), _montadas(G, m)):
            ha, hb = (_de(m, x) for x in h["between"])
            for x in ha:
                for y in hb:
                    medida0[(x, y)] = max(medida0.get((x, y), -math.inf), G.r(d))
        cribas = {par: _CribaHolgura(G, m, *par, eje, medida0[xy]) for par, xy in de_holgura.items()}
        cotas = _Cotas(G, m, j, {n: G.radio_de_caja(m.cuerpos[n].caja, j["axis"]["point_mm"], j["axis"]["direction"])
                        for n in m.cuerpos})
        for lado, lista in ((1, [a for a in angulos if a > 0]), (-1, [a for a in angulos if a < 0][::-1])):
            chocan: set = set()
            for ang in lista:
                chocaban = chocan          # si chocaban en el ángulo anterior, el volumen común primero (solo el orden)
                t = G.giro(j["axis"]["point_mm"], j["axis"]["direction"], ang)
                movidas = {n: (G.mover(m.cuerpos[n].forma, t), G.mover_caja(m.cuerpos[n].caja, t)) for n in moviles}
                posiciones[j["id"]][ang] = movidas
                medidas: dict = {}
                giradas: dict = {}         # tornillo que gira → su cabeza girada

                def formas(a, b):          # (a girado, b) con sus cajas: de un tornillo y su componente, la cabeza
                    if (a, b) not in de_cabeza:
                        return (*movidas[a], m.cuerpos[b].forma, m.cuerpos[b].caja)
                    if m.cuerpos[b].tipo == "screw":
                        return (*movidas[a], *_su_cabeza(G, m.cuerpos[b]))
                    if a not in giradas:
                        cabeza, caja = _su_cabeza(G, m.cuerpos[a])
                        giradas[a] = (G.mover(cabeza, t), G.mover_caja(caja, t))
                    return (*giradas[a], m.cuerpos[b].forma, m.cuerpos[b].caja)

                def medir(a, b):           # la distancia de a girado a b en este ángulo, una vez
                    if (a, b) not in medidas:
                        if (a, b) in de_holgura:
                            x, y = de_holgura[(a, b)]
                            d = G.distancia(*(movidas[n][0] if n in movidas else m.cuerpos[n].forma for n in (x, y)))
                            m.distancias_giro[(j["id"], ang, x, y)] = d
                        else:
                            fa, _, fb, _ = formas(a, b)
                            d = G.distancia(fa, fb)
                        medidas[(a, b)] = d
                        cotas.anotar(a, b, lado, ang, d)
                    return medidas[(a, b)]

                for (a, b), (x, y) in de_holgura.items():      # las holguras las piden en cada ángulo
                    c = cribas[(a, b)].cota(t)
                    if c is None:
                        medir(a, b)
                    else:                  # no puede bajar la holgura: no se mide
                        m.distancias_giro[(j["id"], ang, x, y)] = None
                        cotas.anotar(a, b, lado, ang, c)
                chocan = set()
                for a, b in pares:
                    fa, ka, fb, kb = formas(a, b)
                    aire = (a, b) in de_aire and (a, b) not in de_holgura
                    separados = SEPARADOS + G.incertidumbre(fa, fb)     # con la malla teselada, más allá
                    if ka.IsOut(kb) or cotas.cota(a, b, lado, ang, tubo=aire) > separados:
                        continue
                    if ((aire and (a, b) not in chocaban) or (a, b) in de_holgura) and medir(a, b) > separados:
                        continue           # su distancia se mide igual
                    v, lo, hi = G.comun_acotado(fa, fb, ka, kb)
                    clase = _clase(lo, hi)
                    donde = {"where": "sweep", "joint": j["id"], "angle": ang}
                    if clase == "contact":
                        _roce(G, m, a, b, v, donde)
                    elif clase == "undecided":
                        _duda(G, m, a, b, (v, lo, hi), donde)
                        if dudoso[lado] is None or abs(ang) < abs(dudoso[lado]):
                            dudoso[lado] = ang
                    if clase != "collision":
                        continue
                    chocan.add((a, b))
                    choque = {"a": a, "b": b, "volume_mm3": G.r(v), "volume_between_mm3": [G.r(lo), G.r(hi)],
                              "angle": ang}
                    if (a, b, lado) not in vistos or abs(ang) < abs(vistos[(a, b, lado)]["angle"]):
                        vistos[(a, b, lado)] = choque
                    if primero[lado] is None or abs(ang) < abs(primero[lado]["angle"]):
                        primero[lado] = choque
                for a, b in sin_holgura:
                    fa, ka, fb, kb = formas(a, b)
                    inc = G.incertidumbre(fa, fb)
                    if (a, b) in chocan or cotas.cota(a, b, lado, ang, tubo=True) >= recibo.CERCA + inc:
                        continue
                    lejos = ka.Distance(kb)
                    d, inc = (lejos, 0.0) if lejos > recibo.CERCA else (medir(a, b), inc)    # cajas: cota de verdad
                    cotas.anotar(a, b, lado, ang, d)
                    if d - inc < recibo.CERCA - EPS:
                        previo = m.cercanos_giro.get((a, b))
                        if previo is None or d - inc < previo["distance_mm"] - previo["uncertainty_mm"] - EPS:
                            m.cercanos_giro[(a, b)] = {"distance_mm": G.r(d), "uncertainty_mm": inc,
                                                       "joint": j["id"], "angle": ang}
        for (a, b, _), ch in sorted(vistos.items(), key=lambda kv: (kv[1]["angle"] < 0, abs(kv[1]["angle"]))):
            datos["collisions"].append({"a": a, "b": b, "volume_mm3": ch["volume_mm3"],
                                     "volume_between_mm3": ch["volume_between_mm3"], "where": "sweep",
                                     "joint": j["id"], "angle": ch["angle"]})
        positivos = [a for a in angulos if a > 0]
        negativos = [a for a in angulos if a < 0][::-1]
        hasta = _hasta_el_choque(positivos, primero[1], dudoso[1])
        desde = _hasta_el_choque(negativos, primero[-1], dudoso[-1])
        datos["sweep"].append({
            "joint": j["id"], "limits_deg": list(j["limits_deg"]), "step_deg": paso,
            "requested_step": paso_pedido is not None, "max_radius_mm": G.r(radio), "max_arc_mm": G.r(arco),
            "angles_checked": len(angulos), "moving": orden,
            "first_positive_collision": primero[1], "first_negative_collision": primero[-1],
            "free_from_deg": desde, "free_to_deg": hasta})
    return posiciones


def _hasta_el_choque(angulos: list, choque, duda: float | None = None) -> float:
    """El último ángulo libre de la lista (ordenada desde el cero hacia fuera) antes del primer choque o del primer
    ángulo con un choque que no se puede decidir (`duda`: no se da por libre)."""
    libre = 0.0
    for a in angulos:
        if (choque is not None and a == choque["angle"]) or a == duda:
            break
        libre = a
    return libre


def _de(m: Modelo, dueno: str) -> list:
    return [n for n, c in m.cuerpos.items() if c.dueno == dueno]


def _holguras(G, m: Modelo, datos: dict, posiciones: dict):
    for i, h in enumerate(m.c.get("clearances", [])):
        a, b = (_de(m, x) for x in h["between"])
        medida = _montadas(G, m)[i]
        fila = {"name": h["name"], "between": list(h["between"]), "min_mm": h["min_mm"], "origin": h["origin"],
                "assembled_mm": G.r(medida), "measured_mm": G.r(medida), "joint": None, "angle": None,
                "uncertainty_mm": max(G.incertidumbre(m.cuerpos[x].forma, m.cuerpos[y].forma) for x in a for y in b)}
        for j in m.c.get("joints", []):
            moviles = m.moviles[j["id"]]
            if all(n in moviles for n in a + b) or not any(n in moviles for n in a + b):
                continue                   # no se mueven uno respecto al otro con esta junta
            for ang, movidas in posiciones[j["id"]].items():
                def forma(n):
                    return movidas[n][0] if n in movidas else m.cuerpos[n].forma
                medidas = [_distancia_giro(G, m, j["id"], ang, x, y, forma) for x in a for y in b]
                medidas = [d for d in medidas if d is not None]    # None: no baja de la montada (_CribaHolgura)
                if not medidas:
                    continue
                d = min(medidas)
                if G.r(d) < fila["measured_mm"]:
                    fila.update(measured_mm=G.r(d), joint=j["id"], angle=ang)
        # con la malla teselada, la de verdad queda a ± incertidumbre (y no baja de 0): cumple o no solo si lo hace
        # en todo ese tramo; si no, None (a mirar: clearance_undecided)
        inc = fila["uncertainty_mm"]
        if max(0.0, fila["measured_mm"] - inc) + EPS >= h["min_mm"]:
            fila["met"] = True
        elif fila["measured_mm"] + inc + EPS < h["min_mm"]:
            fila["met"] = False
        else:
            fila["met"] = None
        datos["clearances"].append(fila)


def _distancia_giro(G, m: Modelo, junta: str, ang: float, x: str, y: str, forma) -> float:
    """La distancia de x a y con la junta a `ang`: la que ya midió el barrido (None si demostró que no baja de la
    montada) o, si no la miró, medida aquí."""
    clave = (junta, ang, x, y)
    return m.distancias_giro[clave] if clave in m.distancias_giro else G.distancia(forma(x), forma(y))


def _contra_zona(G, m: Modelo, z: Zona, b: Cuerpo):
    """(forma, caja) de lo que cuenta de b contra la zona z, o None: nada de su propio componente; de un tornillo que
    atraviesa o rosca en él, solo la cabeza (su vástago va por la fijación del componente, que es suya)."""
    if b.dueno == z.componente:
        return None
    if b.tipo == "screw" and z.componente in _roscado_en(m, b.dueno):
        return None if b.cabeza is None else (b.cabeza, G.caja(b.cabeza))
    return b.forma, b.caja


def _zonas(G, m: Modelo, datos: dict, posiciones: dict):
    """Cada zona contra cada cuerpo que cuenta (_contra_zona): montado y, en cada junta que mueve uno respecto al otro,
    en los mismos ángulos del barrido de choques (el paso ya cuenta la zona si gira), de la junta a cero hacia cada
    límite hasta el primer ángulo en que alguno la invade (volumen común > TOLERANCIA_CHOQUE). Además, el aire mínimo
    de la zona a todo lo que cuenta en lo mirado (`aire_min_mm`). Para no medir de más: la distancia entre cajas y, de
    un ángulo al siguiente, que lo que gira a radio ρ se mueve como mucho ρ·Δθ (la cota de _Cotas): donde la cota no
    deja ni invadir ni bajar el aire mínimo, no se mide. Con la malla teselada (G.comun_acotado), una invasión que no
    se puede decidir queda a mirar (_duda) y corta el tramo libre en ese ángulo sin contar como invasión."""
    for z in m.zonas:
        zf = z.ficha
        fila = {"component": z.componente, "zone": zf["id"], "type": zf["type"], "component_part": zf["component_part"],
                "purpose": zf["purpose"], "status": zf["status"], "invaded": False, "invasions": [], "sweep": [],
                "min_air_gap_mm": None, "air_gap_uncertainty_mm": 0.0, "air_gap_against": None, "air_gap_joint": None,
                "air_gap_angle": None}
        if "note" in zf:
            fila["note"] = zf["note"]
        cuenta = {}
        for n, b in m.cuerpos.items():
            x = _contra_zona(G, m, z, b)
            if x is not None:
                cuenta[n] = x
        aire = [math.inf, None, None, None, 0.0]       # distancia, cuerpo, junta, ángulo, incertidumbre

        def anotar(d, n, junta, ang, inc=0.0):
            if d < aire[0] - EPS:
                aire[:] = [d, n, junta, ang, inc]

        def invade(n, forma, caja, f, k, junta, ang):
            v, lo, hi = G.comun_acotado(forma, f, caja, k)
            clase = _clase(lo, hi)
            if clase == "undecided":
                _duda(G, m, n, z.componente, (v, lo, hi), {"where": "zone", "zone": zf["id"], "joint": junta,
                                                           "angle": ang})
            return clase, {"body": n, "volume_mm3": G.r(v), "volume_between_mm3": [G.r(lo), G.r(hi)],
                           "where": "assembled" if junta is None else "sweep", "joint": junta, "angle": ang}
        cota0 = {}
        for n, (f, k) in sorted(cuenta.items(), key=lambda kv: z.caja.Distance(kv[1][1])):
            clase, x = invade(n, z.forma, z.caja, f, k, None, None)
            if clase == "collision":
                fila["invasions"].append(x)
            lejos = z.caja.Distance(k)
            if lejos >= aire[0]:
                d, inc = lejos, 0.0
            else:
                d, inc = G.distancia(z.forma, f), G.incertidumbre(z.forma, f)
            cota0[n] = d
            anotar(d, n, None, None, inc)
        montada = bool(fila["invasions"])
        for j in m.c.get("joints", []):
            jid, (lim0, lim1) = j["id"], j["limits_deg"]
            punto, direccion = j["axis"]["point_mm"], j["axis"]["direction"]
            gira_zona = z.nodo in m.nodos_moviles[jid]
            pares = [n for n in cuenta if (n in m.moviles[jid]) != gira_zona]
            fb = {"joint": jid, "first_positive": None, "first_negative": None,
                  "free_from_deg": 0.0 if montada else lim0, "free_to_deg": 0.0 if montada else lim1}
            fila["sweep"].append(fb)
            if montada or not pares:
                continue
            rho = {n: G.radio_de_caja(z.caja if gira_zona else cuenta[n][1], punto, direccion) for n in pares}
            angulos = sorted(posiciones[jid])
            for lado, lista in ((1, [a for a in angulos if a > 0]), (-1, [a for a in angulos if a < 0][::-1])):
                ultima = {n: (0.0, cota0[n]) for n in pares}
                libre, aqui = 0.0, []      # sin ángulos a este lado del cero (un límite en 0): libre hasta el límite
                parado = False             # un ángulo con una invasión que no se puede decidir: no es libre
                for ang in lista:
                    t = G.giro(punto, direccion, ang)
                    if gira_zona:
                        za, zk = G.mover(z.forma, t), G.mover_caja(z.caja, t)
                    else:
                        za, zk = z.forma, z.caja
                    aqui = []
                    for n in pares:
                        a0, d0 = ultima[n]
                        cota = d0 - rho[n] * math.radians(abs(ang - a0))
                        f, k = cuenta[n]
                        inc = G.incertidumbre(z.forma, f)       # con la malla teselada, SEPARADOS más allá
                        if cota > SEPARADOS + inc and cota >= aire[0]:
                            continue
                        if not gira_zona:
                            f, k = (posiciones[jid][ang][n] if f is m.cuerpos[n].forma
                                    else (G.mover(f, t), G.mover_caja(k, t)))
                        lejos = zk.Distance(k)
                        if lejos > SEPARADOS and lejos >= aire[0]:      # cajas: cota de la distancia de verdad
                            ultima[n] = (ang, lejos)
                            continue
                        d = G.distancia(za, f)
                        ultima[n] = (ang, d)
                        anotar(d, n, jid, ang, inc)
                        if d <= SEPARADOS + inc:
                            clase, x = invade(n, za, zk, f, k, jid, ang)
                            if clase == "collision":
                                aqui.append(x)
                            parado = parado or clase == "undecided"
                    if aqui:
                        fila["invasions"].extend(aqui)
                        fb["first_positive" if lado == 1 else "first_negative"] = ang
                        break
                    if not parado:
                        libre = ang
                fb["free_to_deg" if lado == 1 else "free_from_deg"] = libre if aqui or parado else (
                    lim1 if lado == 1 else lim0)
        fila["invaded"] = bool(fila["invasions"])
        if aire[1] is not None:
            fila.update(min_air_gap_mm=G.r(aire[0]), air_gap_uncertainty_mm=aire[4], air_gap_against=aire[1],
                        air_gap_joint=aire[2], air_gap_angle=aire[3])
        datos["zones"].append(fila)


def _peor_invasion(fila: dict) -> tuple:
    """(invasión, dónde en palabras) que nombra el mensaje de una zona invadida: montada, la de más volumen; si no, la
    del ángulo más cerca del cero (el positivo antes), con el tramo libre de su junta."""
    montadas = [x for x in fila["invasions"] if x["where"] == "assembled"]
    if montadas:
        return max(montadas, key=lambda x: x["volume_mm3"]), "as assembled"
    x = min(fila["invasions"], key=lambda x: (abs(x["angle"]), x["angle"] < 0, -x["volume_mm3"]))
    b = next(b for b in fila["sweep"] if b["joint"] == x["joint"])
    return x, (f"when turning {x['joint']} to {_num(x['angle'])}° (free from {_num(b['free_from_deg'])}° to "
               f"{_num(b['free_to_deg'])}°)")


def _por_su_agujero(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    """¿Uno es un tornillo y el otro una pieza o componente de su `une`? (va por su agujero: su aire no cuenta)."""
    for t, x in ((a, b), (b, a)):
        if t.tipo == "screw" and x.dueno in m.uniones[t.dueno]["joins"]:
            return True
    return False


def _aire(G, forma, caja, cb: Cuerpo, minimo):
    """(distancia, incertidumbre) de `forma` (con su caja) al cuerpo cb si la distancia menos su incertidumbre
    (G.incertidumbre: con la malla teselada) baja de `minimo` (None: la primera); si no, None. Si las cajas distan más
    de CERCA, la distancia entre cajas (una cota inferior de la de verdad, sin incertidumbre), sin medir las formas."""
    lejos = caja.Distance(cb.caja)
    inc = G.incertidumbre(forma, cb.forma)
    if minimo is not None and lejos - inc >= minimo:
        return None
    if lejos > recibo.CERCA:
        d, inc = lejos, 0.0
    else:
        d = G.distancia(forma, cb.forma, techo=None if minimo is None else minimo + inc)
    return (d, inc) if minimo is None or d - inc < minimo else None


def _caja_ajustada(G, cuerpo: Cuerpo):
    if cuerpo.ajustada is None:
        cuerpo.ajustada = G.caja_ajustada(cuerpo.forma)
    return cuerpo.ajustada


def _montaje(G, m: Modelo, datos: dict) -> bool:
    """El montaje recorrido hacia atrás; → True si está declarado y todo (salvo la base) entra en algún paso. Lo que no
    entra en ningún paso no se sabe cuándo llega: queda fuera de la simulación (ni puesto ni movido)."""
    pasos = m.c.get("assembly_steps") or []
    en_paso = {x for p in pasos for x in p["moves"]}
    todos = [p["id"] for p in m.c["parts"]] + [p["id"] for p in m.c.get("components", [])] + list(m.uniones)
    sin_paso = [x for x in todos if x != m.c.get("base") and x not in en_paso]
    datos["not_in_assembly_steps"] = sin_paso
    if not pasos:
        return False
    fuera: set = {n for x in sin_paso for n in _de(m, x)}
    filas = {}
    for p in reversed(pasos):
        mueve = [n for x in p["moves"] for n in _de(m, x)]
        puestos = [n for n in m.cuerpos if n not in fuera and n not in mueve]
        w = -G.unitario(p["direction"])
        tramos, k = [], 1
        while k * recibo.TRAMO_MONTAJE < p["travel_mm"] - EPS:
            tramos.append(round(k * recibo.TRAMO_MONTAJE, 6))
            k += 1
        tramos.append(float(p["travel_mm"]))
        fila = {"step": p["step"], "moves": list(p["moves"]), "direction": list(p["direction"]),
                "travel_mm": p["travel_mm"], "stretch_mm": recibo.TRAMO_MONTAJE, "free": True, "collisions": [],
                "short_travel": False}
        duenos_que_mueven = {m.cuerpos[n].dueno for n in mueve}
        for n in puestos:                  # un tornillo que sigue puesto no deja moverse a lo que lo rosca
            t = m.cuerpos[n]
            if t.tipo == "screw":
                for x in sorted(_roscado_en(m, n) & duenos_que_mueven):
                    fila["collisions"].append({"a": x, "b": n, "mm": tramos[0], "volume_mm3": None,
                                            "reason": f"screw {n} is still threaded into {x}"})
        fila.update(min_air_gap_mm=None, air_gap_uncertainty_mm=0.0, air_gap_of=None, air_gap_against=None, air_gap_at_mm=None)
        dudoso = False                     # un tramo con un choque que no se puede decidir: el paso no es libre
        metidas = set(m.cabeza_metida)     # lo que ya estaba en la cabeza montada, hasta que la cabeza sale de ello
        if not fila["collisions"]:
            for d in tramos:
                t = G.traslado(w * d)
                for a in mueve:
                    ca = m.cuerpos[a]
                    fa, ka = G.mover(ca.forma, t), G.mover_caja(ca.caja, t)
                    for b in puestos:
                        cb = m.cuerpos[b]
                        if _excluido(m, ca, cb):
                            if ca.tipo != "screw" or not _solo_la_cabeza(m, ca, cb):
                                continue
                            cabeza, caja = _su_cabeza(G, ca)
                            v, lo, hi = G.comun_acotado(G.mover(cabeza, t), cb.forma, G.mover_caja(caja, t), cb.caja)
                            if (a, b) in metidas:
                                if _clase(lo, hi) == "collision":
                                    dudoso = True
                                    continue
                                metidas.discard((a, b))
                        else:
                            v, lo, hi = G.comun_acotado(fa, cb.forma, ka, cb.caja)
                        clase = _clase(lo, hi)
                        if clase == "collision":
                            fila["collisions"].append({"a": a, "b": b, "mm": d, "volume_mm3": G.r(v),
                                                    "volume_between_mm3": [G.r(lo), G.r(hi)]})
                            continue
                        donde = {"where": "assembly_steps", "step": p["step"], "mm": d}
                        if clase == "undecided":
                            _duda(G, m, a, b, (v, lo, hi), donde)
                            dudoso = True
                        elif clase == "contact":
                            _roce(G, m, a, b, v, donde)
                        if _por_su_agujero(m, ca, cb):
                            continue
                        minimo = fila["min_air_gap_mm"]
                        aire = _aire(G, fa, ka, cb, None if minimo is None else minimo - fila["air_gap_uncertainty_mm"])
                        if aire is not None:
                            fila.update(min_air_gap_mm=G.r(aire[0]), air_gap_uncertainty_mm=aire[1], air_gap_against=b,
                                        air_gap_at_mm=d, air_gap_of=a)
                if fila["collisions"]:
                    break
        if not fila["collisions"]:            # al final del recorrido, la caja de lo movido fuera de la forma de lo puesto
            t = G.traslado(w * tramos[-1])
            for a in mueve:
                ca = m.cuerpos[a]
                rosca_en = [b for b in puestos if m.cuerpos[b].tipo == "part" and _solo_la_cabeza(m, ca, m.cuerpos[b])]
                for que, forma, contra in (
                        (a, ca.forma, [b for b in puestos if not _excluido(m, ca, m.cuerpos[b])]),
                        (f"the head of {a}", ca.cabeza, rosca_en)):      # el vástago, en la pieza donde rosca, no cuenta
                    if not contra:
                        continue
                    caja = G.caja_ajustada(G.mover(forma, t))
                    solido = G.caja_solida(caja)
                    for b in contra:
                        v = G.comun(solido, m.cuerpos[b].forma, caja, m.cuerpos[b].caja)
                        if v > recibo.TOLERANCIA_CHOQUE:
                            fila["collisions"].append({"a": a, "b": b, "mm": tramos[-1], "volume_mm3": None,
                                                    "box_overlap_mm3": G.r(v),
                                                    "reason": f"at the end of its {_num(p['travel_mm'])} mm the box "
                                                              f"around {que} still goes into {b}: the travel is too "
                                                              "short"})
            fila["short_travel"] = bool(fila["collisions"])
        fila["free"] = False if fila["collisions"] else (None if dudoso else True)
        for ch in fila["collisions"]:
            if ch["volume_mm3"] is not None:
                datos["collisions"].append({"a": ch["a"], "b": ch["b"], "volume_mm3": ch["volume_mm3"],
                                         "volume_between_mm3": ch["volume_between_mm3"], "where": "assembly_steps",
                                         "step": p["step"], "mm": ch["mm"]})
        filas[p["step"]] = fila
        fuera.update(mueve)
    datos["assembly_steps"].extend(filas[p["step"]] for p in pasos)
    return not sin_paso


def _a_mirar(G, m: Modelo, datos: dict):
    usados = _datos_de_ficha_usados(m)
    for p in m.c.get("components", []):
        sin_medir = [(donde, estado) for donde, estado in usados[p["id"]] if estado != "measured"]
        if sin_medir:
            estados = sorted({e for _, e in sin_medir})
            datos["to_review"].append({
                "type": "datasheet_not_measured", "component": p["id"], "datasheet": p["datasheet"],
                "data": [donde for donde, _ in sin_medir],
                "text": f"values of the datasheet of {p['id']} that this command uses and that are not measured on the "
                         f"component ({', '.join(estados)}): {len(sin_medir)}; not verified with the component in hand"})
    for u in datos["connections"]:
        if u["head"]["diameter_mm"] is None:
            datos["to_review"].append({
                "type": "head_not_modelled", "connection": u["connection"], "head": u["head"]["type"],
                "text": f"the `{u['head']['type']}` head of screw {u['connection']} is not modeled: neither its seat nor "
                         "whether it slips through the hole has been checked"})
    datos["to_review"].extend(m.sin_agujero)
    for u in datos["connections"]:
        rosca = u.get("thread")
        if rosca is not None and rosca["no_metric"]:
            datos["to_review"].append({
                "type": "thread_without_metric", "connection": u["connection"], "mounting_hole": u["mounting_hole"], "datasheet": rosca["datasheet"],
                "text": f"the thread of fixing {u['mounting_hole']} of {u['joins'][-1]} does not name a metric size that can "
                         "be read (the datasheet says "
                         f"{'“' + rosca['datasheet'] + '”' if isinstance(rosca['datasheet'], str) else 'nothing'}): it has not "
                         f"been compared with the M{_num(rosca['screw_metric'])} of screw {u['connection']}"})
    for u in datos["connections"]:
        largo = u["length"]
        if largo is not None and largo.get("goes_in") is None:
            datos["to_review"].append({"type": "length_not_checked", "connection": u["connection"],
                                     "text": f"the length of screw {u['connection']} has not been checked: "
                                              f"{largo['not_measured']}"})
    for u in datos["connections"]:
        for h in u["holes"]:
            if h["open"]:
                datos["to_review"].append({
                    "type": "open_hole", "connection": u["connection"], "part": h["part"], "width_mm": h["width_mm"],
                    "text": f"screw {u['connection']} goes through an open slot of {h['part']} ({_num(h['width_mm'])} mm "
                             "wide): it may come out sideways"})
    for u in datos["connections"]:
        largo = u["length"]
        if largo is not None and largo.get("sticks_out_mm"):
            datos["to_review"].append({
                "type": "tip_sticks_out", "connection": u["connection"], "part": largo["part"], "sticks_out_mm": largo["sticks_out_mm"],
                "text": f"screw {u['connection']} sticks out {_num(largo['sticks_out_mm'])} mm on the other side of "
                         f"{largo['part']}"})
    for u in datos["connections"]:
        inc = u["gap_uncertainty_mm"]
        if u["gap_mm"] is not None and u["gap_mm"] + inc > recibo.HUECO_UNION_MAX + EPS:
            a, b = u["joins"][0], u["joins"][-1]
            cierra = (f"closes a gap of {_num(u['gap_mm'])} mm between {a} and {b}"
                      if u["gap_mm"] - inc > recibo.HUECO_UNION_MAX + EPS else
                      f"closes a gap of {_num(u['gap_mm'])} mm between {a} and {b} with the tessellated mesh (± "
                      f"{_num(inc)} mm): it may be more than {_num(recibo.HUECO_UNION_MAX)} mm, and then")
            datos["to_review"].append({
                "type": "connection_with_gap", "connection": u["connection"], "parts": list(u["joins"]), "gap_mm": u["gap_mm"],
                "uncertainty_mm": inc, "gaps": u["gaps"],
                "text": f"screw {u['connection']} {cierra}: tightening it bends the part; the command does not calculate "
                         "that stress"})
        elif u["gap_without_material"]:
            sin = u["gap_without_material"]
            sin_dibujar = [x for x in sin if not _cuerpos_de_une(m, m.uniones[u["connection"]], x)]
            sin_nada = [x for x in sin if x not in sin_dibujar]
            cd = u["head"]["diameter_mm"]
            disco = (f"the Ø{_num(cd)} cylinder of its head" if cd is not None else
                     f"the Ø{_num(G.r(recibo.CABEZA_D * m.tornillos[u['connection']][0]))} cylinder (that of an assumed "
                     "head)")
            porque = []
            if sin_nada:
                porque.append(f"{' and '.join(sin_nada)} {'is' if len(sin_nada) == 1 else 'are'} not under the head of "
                              f"screw {u['connection']}: {'it has' if len(sin_nada) == 1 else 'they have'} no material in "
                              f"{disco} around its axis (a hole larger than the head)")
            porque += [f"the datasheet of {x} does not draw its `{_fijacion(m.fichas, m.uniones[u['connection']])['on']}`, "
                       f"which screw {u['connection']} threads into" for x in sin_dibujar]
            datos["to_review"].append({
                "type": "gap_not_measured", "connection": u["connection"], "parts": list(u["joins"]), "without_material": list(sin),
                "text": f"{' and '.join(porque)}, so the gap the screw closes when tightened has not been measured"})
    for z in datos["zones"]:
        if z["invaded"] and z["status"] == "assumed":
            x, donde = _peor_invasion(z)
            datos["to_review"].append({
                "type": "assumed_zone_invaded", "zone": z["zone"], "component": z["component"],
                "zone_type": z["type"], "purpose": z["purpose"], "body": x["body"], "volume_mm3": x["volume_mm3"],
                "where": donde, "joint": x["joint"], "angle": x["angle"], "note": z.get("note"),
                "text": f"{x['body']} takes up zone {z['zone']} of {z['component']} ({z['purpose']}): "
                         f"{_num(x['volume_mm3'])} mm³ {donde}; the zone has assumed values"
                         + (f" ({z['note']})" if z.get("note") else "")})
    cuerpos = [p["id"] for p in m.c["parts"]] + [p["id"] for p in m.c.get("components", [])]
    unidos = {x for u in m.uniones.values() for x in u["joins"]}
    if len(cuerpos) > 1:
        for x in cuerpos:
            if x not in unidos:
                datos["to_review"].append({"type": "body_without_connection", "body": x,
                                         "text": f"{x} is not joined to anything: no connection names it"})
    con_holgura = {frozenset(h["between"]) for h in m.c.get("clearances", [])}
    cercanos: dict = {}
    chocan = {frozenset((ch["a"], ch["b"])) for ch in datos["collisions"] if ch["where"] == "assembled"}
    nombres = list(m.cuerpos)
    for i, na in enumerate(nombres):
        for nb in nombres[i + 1:]:
            a, b = m.cuerpos[na], m.cuerpos[nb]
            cabeza = _solo_la_cabeza(m, a, b)
            if _grupo(m, na) == _grupo(m, nb) or (_excluido(m, a, b) and not cabeza) \
                    or frozenset((na, nb)) in chocan or m.cabeza_metida & {(na, nb), (nb, na)} \
                    or frozenset((a.dueno, b.dueno)) in con_holgura:
                continue
            (fa, ka), (fb, kb) = (_su_cabeza(G, x) if cabeza and x.tipo == "screw" else (x.forma, x.caja) for x in (a, b))
            inc = G.incertidumbre(fa, fb)
            d = G.distancia(fa, fb, ka, kb, mas_alla=recibo.CERCA + inc)
            if d - inc < recibo.CERCA - EPS:
                cercanos[frozenset((na, nb))] = len(datos["to_review"])
                datos["to_review"].append(_cercano(m, na, nb, G.r(d), None, None, inc))
    for (na, nb), x in m.cercanos_giro.items():
        i = cercanos.get(frozenset((na, nb)))
        cerca = _cercano(m, na, nb, x["distance_mm"], x["joint"], x["angle"], x["uncertainty_mm"])
        if i is None:
            datos["to_review"].append(cerca)
        elif (x["distance_mm"] - x["uncertainty_mm"]
              < datos["to_review"][i]["distance_mm"] - datos["to_review"][i]["uncertainty_mm"]):
            datos["to_review"][i] = cerca


def _cercano(m: Modelo, na: str, nb: str, d: float, junta, angulo, inc: float = 0.0) -> dict:
    """El par cercano sin holgura; con la malla teselada (`inc`), si la distancia más la incertidumbre no baja de CERCA,
    dice que puede que esté a menos."""
    a, b = m.cuerpos[na], m.cuerpos[nb]
    donde = f" when turning {junta} to {_num(angulo)}°" if junta else ""
    quedan = (f"are {_num(d)} mm apart, less than {_num(recibo.CERCA)} mm" if d + inc < recibo.CERCA - EPS else
              f"are {_num(d)} mm apart with the tessellated mesh (± {_num(inc)} mm): it may be less than "
              f"{_num(recibo.CERCA)} mm")
    return {"type": "close_pair_without_clearance", "a": na, "b": nb, "distance_mm": d, "uncertainty_mm": inc,
            "joint": junta, "angle": angulo,
            "text": f"{na} and {nb} move with respect to each other and{donde} {quedan}, with no clearance declared "
                     f"between {a.dueno} and {b.dueno}"}


def _a_mirar_de_lo_medido(G, m: Modelo, datos: dict):
    """Lo que no es falla y sale de medir: lo que la malla teselada no deja decidir (holguras, choques, asientos), los
    roces (interferencia pequeña) y los pasos que salen rozando."""
    for h in datos["clearances"]:
        if h["met"] is None:
            donde = f" (when turning {h['joint']} to {_num(h['angle'])}°)" if h["joint"] else ""
            falta = G.r(h["min_mm"] - (h["measured_mm"] - h["uncertainty_mm"]))
            datos["to_review"].append({
                "type": "clearance_undecided", "name": h["name"], "measured_mm": h["measured_mm"],
                "uncertainty_mm": h["uncertainty_mm"], "min_mm": h["min_mm"], "joint": h["joint"],
                "angle": h["angle"],
                "text": f"clearance {h['name']} measures {_num(h['measured_mm'])} mm{donde} with the tessellated mesh "
                         f"(± {_num(h['uncertainty_mm'])} mm) and its minimum is {_num(h['min_mm'])} mm: with "
                         f"that mesh it cannot be decided whether it is met; to be sure of it, {_num(falta)} mm more "
                         "are needed (the measurement minus the uncertainty has to reach the minimum)"})
    for x in m.dudas.values():
        donde = {"assembled": "as assembled", "shank": "as assembled", "zone": "as assembled",
                 "sweep": f"when turning {x.get('joint')} to {_num(x.get('angle'))}°",
                 "assembly_steps": f"at step {x.get('step')}, {_num(x.get('mm'))} mm from its place"}[x["where"]]
        if x["where"] == "zone" and x.get("joint"):
            donde = f"when turning {x['joint']} to {_num(x['angle'])}°"
        quien = {"shank": f"the shank of screw {x['a']} and {x['b']}",
                 "zone": f"{x['a']} and zone {x.get('zone')} of {x['b']}"}.get(x["where"], f"{x['a']} and {x['b']}")
        lo, hi = x["volume_between_mm3"]
        datos["to_review"].append({
            "type": "volume_undecided", **x,
            "text": f"{quien} have {_num(x['volume_mm3'])} mm³ in common with the tessellated mesh ({donde}); the "
                     f"real bodies, between {_num(lo)} and {_num(hi)} mm³: it cannot be decided whether it goes over "
                     f"{_num(recibo.TOLERANCIA_CHOQUE)} mm³ ("
                     + ("whether the shank goes through its hole" if x["where"] == "shank" else
                        "whether it takes up the zone" if x["where"] == "zone" else "whether they collide") + ")"})
    for u in datos["connections"]:
        if u["clamped"] is None and u["not_clamped"]["part"] not in m.fichas:
            datos["to_review"].append({
                "type": "seating_undecided", "connection": u["connection"], "part": u["not_clamped"]["part"],
                "to_part_mm": u["head"]["to_part_mm"],
                "uncertainty_mm": u["head"]["to_part_uncertainty_mm"],
                "text": f"screw {u['connection']}: {u['not_clamped']['reason']}"})
    for x in m.roces.values():
        donde = {"assembled": "as assembled", "sweep": f"when turning {x.get('joint')} to {_num(x.get('angle'))}°",
                 "assembly_steps": f"at step {x.get('step')}, {_num(x.get('mm'))} mm from its place"}[x["where"]]
        datos["to_review"].append({
            "type": "small_interference", **x,
            "text": f"{x['a']} and {x['b']} have {_num(x['volume_mm3'])} mm³ in common ({donde}): less than "
                     f"{_num(recibo.TOLERANCIA_CHOQUE)} mm³, it is not a collision, but they touch with more than "
                     "faces"})
    for b in datos["sweep"]:
        if b["max_arc_mm"] > recibo.ARCO_MAX + EPS:
            datos["to_review"].append({
                "type": "coarse_sweep", "joint": b["joint"], "step_deg": b["step_deg"],
                "max_arc_mm": b["max_arc_mm"],
                "text": f"when sweeping {b['joint']} in steps of {_num(b['step_deg'])}°, between two angles looked "
                         f"at the tip travels {_num(b['max_arc_mm'])} mm (more than {_num(recibo.ARCO_MAX)} mm): a "
                         "collision between two angles may go unseen"})
    orden = {x: i for i, p in enumerate(m.c.get("assembly_steps") or []) for x in p["moves"]}
    for i, p in enumerate(datos["assembly_steps"]):
        if p.get("min_air_gap_mm") is not None and p["min_air_gap_mm"] - p["air_gap_uncertainty_mm"] < recibo.CERCA - EPS:
            mueve = _dueno_de(m, p["air_gap_of"]) if p.get("air_gap_of") else None
            contra = _dueno_de(m, p["air_gap_against"])
            # la cara que aprieta luego un tornillo: lo que pasa y aquello contra lo que pasa los une una unión de un
            # paso posterior y el paso desliza a lo largo de esa cara (su dirección, normal al eje del tornillo); si
            # el paso va a lo largo del eje, esa cara se separa al sacar y el roce es de otra (una lengüeta en su
            # ranura)
            luego = next((u for u in m.uniones.values() if {mueve, contra} <= set(u["joins"])
                          and orden.get(u["id"], -1) > i
                          and abs(float(G.unitario(p["direction"]) @ G.unitario(u["axis"]))) < DESLIZA_MAX), None)
            datos["to_review"].append({
                "type": "tight_step", "step": p["step"], "a": mueve, "b": contra,
                "air_gap_mm": p["min_air_gap_mm"], "uncertainty_mm": p["air_gap_uncertainty_mm"], "at_mm": p["air_gap_at_mm"],
                "tightens_later": None if luego is None else luego["id"],
                "text": f"at step {p['step']}, {mueve} passes {_num(p['min_air_gap_mm'])} mm from {contra}"
                         + ("" if p["min_air_gap_mm"] + p["air_gap_uncertainty_mm"] < recibo.CERCA - EPS else
                            f" with the tessellated mesh (± {_num(p['air_gap_uncertainty_mm'])} mm): it may be less "
                            f"than {_num(recibo.CERCA)} mm")
                         + ("" if luego is None else
                            f": it is the face that a screw clamps later ({luego['id']}): light contact there is to be "
                            "expected")})


def _dueno_de(m: Modelo, nombre: str) -> str:
    return m.cuerpos[nombre].dueno


def _datos_de_ficha_usados(m: Modelo) -> dict:
    """componente → [(dónde, estado)] de los datos de su ficha que usa esta orden: las formas, las fijaciones de sus
    uniones (posición, profundidad útil y tramo libre), las de paso por las que pasan sus tornillos (además, el diámetro)
    y el punto del eje si mueve una junta."""
    out = {}
    for p in m.c.get("components", []):
        f = m.fichas[p["id"]]
        filas = [(f"shapes[{i}]", forma["status"]) for i, forma in enumerate(f["shapes"])]
        for u in m.uniones.values():
            if u.get("mounting_hole") and u["joins"][-1] == p["id"]:
                fij = _fijacion(m.fichas, u)
                filas.append((f"mounting_holes.{fij['id']}.position_mm", fij["position_mm"]["status"]))
                for k in ("usable_depth_mm", "free_length_mm"):
                    if k in fij["thread"]:
                        filas.append((f"mounting_holes.{fij['id']}.thread.{k}", fij["thread"][k]["status"]))
        for x, fij in (y for usadas in m.agujeros_de_ficha.values() for y in usadas):
            if x == p["id"]:
                filas.append((f"mounting_holes.{fij['id']}.position_mm", fij["position_mm"]["status"]))
                filas += [(f"mounting_holes.{fij['id']}.thread.{k}", fij["thread"][k]["status"])
                          for k in ("hole_diameter_mm", "usable_depth_mm", "free_length_mm") if k in fij["thread"]]
        if any(j.get("actuator") == p["id"] for j in m.c.get("joints", [])):
            filas.append(("actuator.axis.point_mm", f["actuator"]["axis"]["point_mm"]["status"]))
        filas += [(f"zones.{z['id']}", z["status"]) for z in f.get("zones", [])]
        out[p["id"]] = list(dict.fromkeys(filas))
    return out


# ------------------------------------------------------------------------------------------------------------------
# El código que gana y el recibo
# ------------------------------------------------------------------------------------------------------------------
def _codigo(m: Modelo, datos: dict, montaje_completo: bool) -> tuple:
    aplican = {}
    montado = [ch for ch in datos["collisions"] if ch["where"] == "assembled"]
    if montado:
        ch = max(montado, key=lambda x: x["volume_mm3"])
        aplican["collision_when_assembled"] = {"a": ch["a"], "b": ch["b"], "volume": _num(ch["volume_mm3"])}
    for u in datos["connections"]:
        if not u["aligned"]:
            aplican["misaligned_connection"] = {"connection": u["connection"], "reason": _motivo_desalineada(m, u)}
            break
    for u in datos["connections"]:
        if u["clamped"] is False:
            aplican["screw_does_not_clamp"] = {"connection": u["connection"], **u["not_clamped"]}
            break
    for u in datos["connections"]:
        mal = next((x for x in (u.get("thread"), u["length"]) if x is not None and x["goes_in"] is False), None)
        if mal is not None:
            aplican["screw_does_not_go_in"] = {"connection": u["connection"], "designation": u["designation"],
                                           "reason": mal["reason"]}
            break
    for z in datos["zones"]:
        if z["invaded"] and z["status"] != "assumed":
            x, donde = _peor_invasion(z)
            aplican["zone_invaded"] = {"body": x["body"], "zone": z["zone"], "component": z["component"],
                                        "purpose": z["purpose"], "volume": _num(x["volume_mm3"]), "where": donde}
            break
    for h in datos["clearances"]:
        if h["met"] is False:
            donde = f"at {_num(h['angle'])}°" if h["joint"] else "as assembled"
            aplican["not_enough_clearance"] = {"name": h["name"], "measurement": _num(h["measured_mm"]), "where": donde,
                                               "minimum": _num(h["min_mm"])}
            break
    for b in datos["sweep"]:
        pos, neg = b["first_positive_collision"], b["first_negative_collision"]
        if pos or neg:
            ch = pos if pos and (not neg or abs(pos["angle"]) <= abs(neg["angle"])) else neg
            aplican["collision_when_turning"] = {"joint": b["joint"], "a": ch["a"], "b": ch["b"], "angle": _num(ch["angle"]),
                                          "from": _num(b["free_from_deg"]),
                                          "until": _num(b["free_to_deg"])}
            break
    for p in datos["assembly_steps"]:
        if p["free"] is False:
            ch = p["collisions"][0]
            motivo = ch.get("reason") or f"{ch['a']} collides with {ch['b']} {_num(ch['mm'])} mm from its place"
            aplican["cannot_be_assembled"] = {"step": p["step"], "reason": motivo}
            break
    if not montaje_completo:
        aplican["assembly_steps_not_declared"] = {}
    if datos["to_review"]:
        aplican["fits_with_items_to_review"] = {"n": len(datos["to_review"]), "first": datos["to_review"][0]["text"]}
    aplican["fits"] = {"n_steps": len(m.c.get("assembly_steps") or []), "n_clearances": len(datos["clearances"])}
    codigo = next(c for c in PRECEDENCIA if c in aplican)
    return codigo, aplican[codigo]


def _motivo_desalineada(m: Modelo, u: dict) -> str:
    """Por qué no coincide el tornillo: entra al revés que su fijación, su desvío de la recta de la fijación, o, en la
    primera pieza cuyo agujero no lo deja pasar, que no hay agujero (o, en malla, que la abertura no es redonda), que
    es menor que el tornillo o su desvío."""
    if u["mounting_hole"] is not None:
        comp = u["joins"][-1]
        if u.get("opposite_direction"):
            return f"it goes in the opposite way to fixing {u['mounting_hole']} of {comp}"
        if u["deviation_mm"] > recibo.DESVIO_MAX + EPS:
            return f"it is {_num(u['deviation_mm'])} mm off the line of fixing {u['mounting_hole']} of {comp}"
    h = next(x for x in u["holes"] if x["goes_through"] is False)
    d = m.tornillos[u["connection"]][0]
    if h["deviation_mm"] is None and h.get("opening_not_round"):
        return (f"the opening of {h['part']} it goes through is not a round hole, and on a mesh how far off it is "
                "cannot be measured")
    if h["deviation_mm"] is None:
        return f"there is no hole in {h['part']} for it to go through"
    if h["deviation_mm"] <= recibo.DESVIO_MAX + EPS and h["diameter_mm"] < d - EPS:
        return f"the hole of {h['part']} measures Ø{_num(h['diameter_mm'])} mm and the screw Ø{_num(d)} mm"
    return f"it is {_num(h['deviation_mm'])} mm off the center of the hole of {h['part']}"


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, datos: dict, m: Modelo | None, medido: dict | None, *,
            completo: bool, parado: tuple | None = None) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    return {"format": "talos-receipt/1", "command": trabajo["command"], "command_version": trabajo["command_version"],
            "verdict": veredicto, "code": codigo, "message": mensaje(codigo, valores),
            **({"what_would_work": que} if que else {}), "complete": completo,
            "tools": recibo.herramientas(recibo.BIBLIOTECAS_MALLA if m and m.motor else None),
            "thresholds": recibo.umbrales(pet.paso_grados, m.c.get("clearances", []) if m else [],
                                        (m.motor.tolerancia, m.motor.angular) if m and m.motor else None),
            "scope": recibo.alcance(medido, len(m.piezas_malla) if m and m.motor else 0, parado,
                                      m.motor.muestreados if m and m.motor else ()),
            "data": datos}
