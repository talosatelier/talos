"""La operación «encaja»: lo que recibe el trabajador (`talos-trabajo/1`) → su recibo (`talos-recibo/1` sin
`id_trabajo`, `contexto` ni `entradas`, que pone el núcleo). No escribe nada en `salida` (todo va en el recibo) y
ninguna ruta del equipo entra en el recibo.

Paran antes de medir, por este orden (los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo. Sin cadquery instalado: SinCadquery, sin recibo.
2. El conjunto: forma y coherencia (conjunto.validar) → conjunto_invalido. Una ruta que nombra y no ha llegado con su
   papel (los STEP en `solido`, las fichas en `ficha`) → referencia_sin_entrada. Una ficha rota (`leer_ficha` y la
   forma de sus fijaciones y su actuador) → ficha_invalida. Lo que pide la ficha (la fijación existe en la del
   componente donde rosca, el último de `une`; el actuador lo es; cada junta separa un grupo que se mueve de uno fijo;
   el eje de la junta es el de su actuador) → conjunto_invalido. El STEP de una pieza que no es un sólido cerrado →
   solido_ilegible. Un dato de ficha sin valor que hace falta → ficha_incompleta.

Después se mide todo, aunque algo falle, y gana un código por PRECEDENCIA (codigos.py); `datos` lleva todo lo medido:
3. Cuerpos: cada pieza, su STEP colocado; cada componente, un sólido por parte (`comun.ficha`); cada unión, su
   tornillo (vástago de Ø nominal y cabeza supuesta). Grupos rígidos: las uniones juntan sus cuerpos (la parte del
   componente donde está la fijación); el cuerpo del actuador va con el lado de su junta que dice
   `actuador_cuerpo_en` (de serie, el padre) y su salida y su apoyo con el otro; un componente que no es actuador va
   entero.
4. Choques en posición montada entre cada par de cuerpos (salvo las partes de un mismo componente; de un tornillo con
   cada pieza de su `une`, también la pieza donde rosca, solo la cabeza) → choque_montado. La cabeza metida en un
   componente de su `une`, en 5: puede ser un rebaje que la ficha no dibuja. El vástago con las piezas que atraviesa,
   en 5; con la pieza donde rosca no se mira: tiene que meterse en ella.
5. Cada unión: con fijación, su punto y su punta a la recta de la fijación (union_desalineada) y su largo (lo que
   entra en el componente, L − lo que atraviesa antes, entre el tramo libre y tramo libre + profundidad útil:
   tornillo_no_cabe) y su métrica (si la designación de la rosca de la ficha nombra una, «M2 autorroscante», la del
   tornillo tiene que ser esa: tornillo_no_cabe); el vástago por un agujero de cada pieza que atraviesa
   (union_desalineada); y que sujete (tornillo_no_sujeta), también los componentes comprados: con el agujero de paso que
   declare su ficha, y si no lo declara, a mirar (`agujero_sin_comprobar`).
6. Barrido de cada junta (de un límite al otro con el paso, los dos límites y el cero): el grupo del hijo y los que
   cuelgan de él giran; choque de un cuerpo que se mueve con uno fijo → choque_al_girar. De un tornillo y un componente
   de su `une`, aquí y en 8, solo la cabeza: la ficha no dibuja el agujero del vástago.
7. Holguras: distancia mínima montada y, si sus cuerpos se mueven uno respecto al otro, en todo el barrido →
   holgura_insuficiente.
7b. Zonas de las fichas (sitios que un componente necesita libres; no son material): montado y en el barrido de cada
   junta (girando con su parte, con los mismos ángulos), el volumen común con cada cuerpo que no es de su componente
   (de los tornillos que lo atraviesan o roscan en él, solo la cabeza) → zona_invadida si la zona es de fuente o
   medida; «a mirar» (zona_supuesta_invadida) si es supuesta. Y el aire mínimo de la zona a lo demás.
8. Montaje, hacia atrás: lo de cada paso se saca en contra de su dirección en tramos hasta su recorrido, contra lo que
   sigue puesto; al final, la caja de lo movido libre de todo → no_se_puede_montar. De un tornillo y la pieza donde
   rosca, la cabeza y su caja. Sin montaje, o con algo (salvo la base) que no entra en ningún paso (va en
   `datos.fuera_de_montaje`) → montaje_sin_declarar.
9. A mirar: datos de ficha usados que no están medidos (uno por componente), uniones con hueco (lo que el tornillo
   cierra entre lo que une, más de recibo.HUECO_UNION_MAX), cuerpos sin unión y pares de grupos distintos a menos de
   recibo.CERCA sin holgura declarada → encaja_con_a_mirar; sin nada, encaja."""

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
TIPOS_DE_ZONA = ("conector", "cable", "acceso", "ventilacion")
ESTADOS_DE_ZONA = ("fuente", "medido", "supuesto")


class SinCadquery(RuntimeError):
    """cadquery (o OCP) no está instalado: fallo de instalación, sin recibo."""


def _occt():
    try:
        from ..comun import solido
        from . import geometria
    except ImportError as e:
        raise SinCadquery(f"cadquery is missing ({e.name or e}): it is in trabajadores/pyproject.toml and "
                          "trabajadores/probar.sh sets up the environment") from e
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
    datos = {"choques": [], "holguras": [], "uniones": [], "barrido": [], "montaje": [], "a_mirar": [],
             "fuera_de_montaje": [], "zonas": []}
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
        return _recibo(trabajo, pet, "malla_no_evaluable", {"cuerpos": cuerpos, "paso": paso, "motivo": e.motivo},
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
        datos["motor_de_malla"] = m.motor.resumen(m.piezas_malla)
        cuerpos = " and ".join(e.cuerpos) or "a body"
        return _recibo(trabajo, pet, "malla_no_evaluable", {"cuerpos": cuerpos, "paso": paso, "motivo": e.motivo},
                       datos, m, _medido(m, datos), completo=False, parado=(paso, cuerpos))
    avisa(6, ETAPAS, "writing the receipt")
    codigo, valores = _codigo(m, datos, montaje_completo)
    if m.motor is not None:
        datos["motor_de_malla"] = m.motor.resumen(m.piezas_malla)
    return _recibo(trabajo, pet, codigo, valores, datos, m, _medido(m, datos),
                   completo=montaje_completo and CODIGOS[codigo][0] not in ("rechazado", "no_evaluable"))


def _medido(m: Modelo, datos: dict) -> dict:
    return {"piezas": len(m.c["piezas"]), "componentes": len(m.fichas), "tornillos": len(m.tornillos),
            "arco_max_mm": max((b["arco_max_mm"] for b in datos["barrido"]), default=None)}


# ------------------------------------------------------------------------------------------------------------------
# Leer y validar
# ------------------------------------------------------------------------------------------------------------------
def _ficha_mal(ruta: str, motivo: str) -> Parada:
    return Parada("ficha_invalida", ruta=ruta, motivo=motivo)


def _dato(d, donde: str, ruta: str, tipo: str):
    """Un dato con procedencia ({valor, estado}) cuyo valor es None o de `tipo` (vec3, positivo, no_negativo)."""
    if not (isinstance(d, dict) and "valor" in d and isinstance(d.get("estado"), str)):
        raise _ficha_mal(ruta, f"{donde} is not a value with valor and estado")
    v = d["valor"]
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
    if f.get("tipo") not in ("actuador", "pasivo"):
        raise _ficha_mal(ruta, f"tipo “{f.get('tipo')!s:.40}” is neither actuador nor pasivo")
    fijaciones = f.get("fijaciones")
    if not isinstance(fijaciones, list):
        raise _ficha_mal(ruta, "it has no fijaciones (a list, which may be empty)")
    vistas = set()
    for i, x in enumerate(fijaciones):
        d = f"fijaciones[{i}]"
        if not (isinstance(x, dict) and isinstance(x.get("id"), str)):
            raise _ficha_mal(ruta, f"{d} is not a fixing with an id")
        if x["id"] in vistas:
            raise _ficha_mal(ruta, f"fixing {x['id']} is repeated")
        vistas.add(x["id"])
        if x.get("en") not in PARTES:
            raise _ficha_mal(ruta, f"{d}.en “{x.get('en')!s:.40}” is not one of {', '.join(PARTES)}")
        _dato(x.get("posicion_mm"), f"{d}.posicion_mm", ruta, "vec3")
        if not K.es_vec3(x.get("eje")) or not any(x["eje"]):
            raise _ficha_mal(ruta, f"{d}.eje is not three numbers, or is the zero vector")
        rosca = x.get("rosca")
        if not isinstance(rosca, dict):
            raise _ficha_mal(ruta, f"{d}.rosca is not an object")
        _dato(rosca.get("profundidad_util_mm"), f"{d}.rosca.profundidad_util_mm", ruta, "positivo")
        if "tramo_libre_mm" in rosca:
            _dato(rosca["tramo_libre_mm"], f"{d}.rosca.tramo_libre_mm", ruta, "no_negativo")
        if "diametro_agujero_mm" in rosca:
            _dato(rosca["diametro_agujero_mm"], f"{d}.rosca.diametro_agujero_mm", ruta, "positivo")
    _validar_zonas(f, ruta)
    if f["tipo"] == "actuador":
        a = f.get("actuador")
        eje = a.get("eje") if isinstance(a, dict) else None
        if not isinstance(eje, dict):
            raise _ficha_mal(ruta, "it is an actuator and has no actuador.eje")
        _dato(eje.get("punto_mm"), "actuador.eje.punto_mm", ruta, "vec3")
        if not K.es_vec3(eje.get("direccion")) or not any(eje["direccion"]):
            raise _ficha_mal(ruta, "actuador.eje.direccion is not three numbers, or is the zero vector")


def _validar_zonas(f: dict, ruta: str):
    """`zonas` (opcional): cada una con id único, tipo, parte, forma (caja o cilindro), para y estado."""
    if "zonas" not in f:
        return
    zonas = f["zonas"]
    if not isinstance(zonas, list):
        raise _ficha_mal(ruta, "zonas is not a list")
    vistas = set()
    for i, z in enumerate(zonas):
        d = f"zonas[{i}]"
        if not (isinstance(z, dict) and isinstance(z.get("id"), str) and K.ID.match(z["id"])):
            raise _ficha_mal(ruta, f"{d} is not a zone with an id")
        if z["id"] in vistas:
            raise _ficha_mal(ruta, f"zone {z['id']} is repeated")
        vistas.add(z["id"])
        if z.get("tipo") not in TIPOS_DE_ZONA:
            raise _ficha_mal(ruta, f"{d}.tipo “{z.get('tipo')!s:.40}” is not one of {', '.join(TIPOS_DE_ZONA)}")
        if z.get("parte") not in PARTES:
            raise _ficha_mal(ruta, f"{d}.parte “{z.get('parte')!s:.40}” is not one of {', '.join(PARTES)}")
        forma = z.get("forma")
        motivo = _motivo_de_forma({**forma, "parte": z["parte"]} if isinstance(forma, dict) else forma, f"{d}.forma")
        if motivo:
            raise _ficha_mal(ruta, motivo)
        if not (isinstance(z.get("para"), str) and z["para"]):
            raise _ficha_mal(ruta, f"{d}.para does not say what that place needs")
        if z.get("estado") not in ESTADOS_DE_ZONA:
            raise _ficha_mal(ruta, f"{d}.estado “{z.get('estado')!s:.40}” is not one of {', '.join(ESTADOS_DE_ZONA)}")


def _fijacion(fichas: dict, u: dict) -> dict:
    """La fijación de la ficha del componente donde rosca la unión (el último de `une`)."""
    return next(x for x in fichas[u["une"][-1]]["fijaciones"] if x["id"] == u["fijacion"])


def _nodo(c: dict, fichas: dict, x: str, u: dict | None = None) -> str:
    """El nodo de grupos de un cuerpo: la pieza, o la parte del componente (la de la fijación si `u` rosca en él)."""
    if x not in fichas:
        return x
    if u is not None and "fijacion" in u and x == u["une"][-1]:
        return f"{x}.{_fijacion(fichas, u)['en']}"
    return f"{x}.cuerpo"


DE_PARTE = {"cuerpo": "of the body", "salida": "of the output", "apoyo": "of the idler (`apoyo`)"}
A_PARTE = {"cuerpo": "to the body", "salida": "to the output", "apoyo": "to the idler (`apoyo`)"}


def _coherencia(c: dict, fichas: dict, actuadores: dict):
    """Cada unión que agarra el actuador de una junta: si agarra su cuerpo (una fijación `en: cuerpo`, o sin
    fijación), lo que une tiene que ir con el lado de `actuador_cuerpo_en`; si agarra su salida o su apoyo, con el
    otro. El lado de una pieza: con qué cuerpo de la junta queda unida por las uniones que no agarran ese actuador. Si
    no → conjunto_invalido diciendo qué unión y qué pieza (la junta dejaría de mover nada). El mensaje propone el otro
    valor del campo solo si con él todo cuadra (si no, cambiarlo lleva a otro rechazo y se volvería al de antes); y de
    una unión sin `fijacion` dice que se toma por el cuerpo y que, si agarra la salida o el apoyo, hay que declararla."""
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
                    padre[raiz(f"{k}.{parte}")] = raiz(f"{k}.cuerpo")
        for u in c.get("uniones", []):
            if comp in u["une"]:
                continue
            for x in u["une"]:
                padre[raiz(u["id"])] = raiz(_nodo(c, fichas, x, u))

        def primera_mal(cuerpo_en: str):
            """(unión, pieza, con fijación, parte, lado al que va la pieza) de la primera unión incoherente con
            `cuerpo_en`, o None."""
            otro = "hijo" if cuerpo_en == "padre" else "padre"
            lado = {"cuerpo": cuerpo_en, "salida": otro, "apoyo": otro}
            for u in c.get("uniones", []):
                if comp not in u["une"]:
                    continue
                con_fijacion = "fijacion" in u and u["une"][-1] == comp
                parte = _fijacion(fichas, u)["en"] if con_fijacion else "cuerpo"
                bien, mal = lado[parte], ("hijo" if lado[parte] == "padre" else "padre")
                r_bien, r_mal = raiz(_nodo(c, fichas, j[bien])), raiz(_nodo(c, fichas, j[mal]))
                for x in u["une"]:
                    if x != comp and raiz(_nodo(c, fichas, x, u)) == r_mal != r_bien:
                        return u, x, con_fijacion, parte, mal
            return None

        cuerpo_en = j.get("actuador_cuerpo_en", "padre")
        otro = "hijo" if cuerpo_en == "padre" else "padre"
        falla = primera_mal(cuerpo_en)
        if falla is None:
            continue
        u, x, con_fijacion, parte, mal = falla
        con_el_otro = primera_mal(otro)
        if con_fijacion:
            une = f"joins {x} to fixing {u['fijacion']} {DE_PARTE[parte]} of {comp}"
        else:
            une = (f"joins {x} {A_PARTE[parte]} of {comp} (it does not name `fijacion`, and a connection without "
                   "`fijacion` is taken to be on the body)")
        texto = (f"joint {j['id']} moves nothing: connection {u['id']} {une}, and {x} goes with the `{mal}` of the "
                 f"joint ({j[mal]}). With `actuador_cuerpo_en: "
                 f"{cuerpo_en}`{'' if 'actuador_cuerpo_en' in j else ' (the default)'} the body of {comp} goes with "
                 f"the `{cuerpo_en}` ({j[cuerpo_en]}), and its output and its idler (`apoyo`) with the `{otro}` "
                 f"({j[otro]})")
        if not con_fijacion:
            texto += (f"; if {u['id']} grips the output or the idler of {comp}, declare its `fijacion` (the "
                      f"one in the datasheet of {comp})")
        if con_el_otro is None:
            texto += f"; if the body is screwed to the `{otro}`, it is `actuador_cuerpo_en: {otro}`"
        else:
            u2, x2, f2, p2, _ = con_el_otro
            texto += (f"; changing the field to `{otro}` does not fix it: then the one that does not match is "
                      f"connection {u2['id']}, which joins {x2} "
                      + (f"to fixing {u2['fijacion']} {DE_PARTE[p2]} of {comp}" if f2 else
                         f"{A_PARTE[p2]} of {comp} without `fijacion`"))
        raise K.mal(texto)


def _grupos(c: dict, fichas: dict) -> tuple:
    """(raíz de cada nodo, cuerpos que gira cada junta) con las uniones y los actuadores: el cuerpo de cada actuador
    va con el lado de su junta que dice `actuador_cuerpo_en` (de serie, el padre) y su salida y su apoyo con el otro;
    lo que une cada unión al actuador tiene que ir con el lado de la parte que agarra (`_coherencia`). Una junta cuyo
    hijo queda unido a su padre (por uniones o por una cadena de juntas) → conjunto_invalido."""
    padre: dict = {}

    def raiz(n):
        padre.setdefault(n, n)
        while padre[n] != n:
            padre[n] = padre[padre[n]]
            n = padre[n]
        return n

    def juntar(a, b):
        padre[raiz(a)] = raiz(b)
    for p in c["piezas"]:
        raiz(p["id"])
    actuadores = {j["actuador"]: j for j in c.get("juntas", []) if "actuador" in j}
    for comp in fichas:
        for parte in PARTES:
            raiz(f"{comp}.{parte}")
        if comp not in actuadores:
            juntar(f"{comp}.salida", f"{comp}.cuerpo")
            juntar(f"{comp}.apoyo", f"{comp}.cuerpo")
    for u in c.get("uniones", []):
        for x in u["une"]:
            juntar(u["id"], _nodo(c, fichas, x, u))
    _coherencia(c, fichas, actuadores)
    for comp, j in actuadores.items():
        con_cuerpo, con_salida = K.lados(j)
        juntar(f"{comp}.cuerpo", _nodo(c, fichas, con_cuerpo))
        juntar(f"{comp}.salida", _nodo(c, fichas, con_salida))
        juntar(f"{comp}.apoyo", _nodo(c, fichas, con_salida))
    raices = {n: raiz(n) for n in list(padre)}
    aristas: dict = {}
    for j in c.get("juntas", []):
        aristas.setdefault(raices[_nodo(c, fichas, j["padre"])], set()).add(raices[_nodo(c, fichas, j["hijo"])])
    moviles = {}
    for j in c.get("juntas", []):
        de, a = raices[_nodo(c, fichas, j["padre"])], raices[_nodo(c, fichas, j["hijo"])]
        vistos, pila = set(), [a]
        while pila:
            g = pila.pop()
            if g in vistos:
                continue
            vistos.add(g)
            pila.extend(aristas.get(g, ()))
        if de in vistos:
            raise K.mal(f"joint {j['id']} moves nothing: {j['hijo']} is left joined to {j['padre']} (by connections or "
                        "by another joint)")
        moviles[j["id"]] = {n for n, g in raices.items() if g in vistos}
    return raices, moviles


def _con_fichas(G, c: dict, fichas: dict, rutas: dict):
    """Lo que el conjunto pide de sus fichas: la fijación de cada unión está en la ficha donde rosca y el actuador de
    cada junta lo es, con su eje en el de la junta (si la ficha lo da) → si no, conjunto_invalido."""
    for u in c.get("uniones", []):
        if "fijacion" in u:
            comp = u["une"][-1]
            if u["fijacion"] not in {x["id"] for x in fichas[comp]["fijaciones"]}:
                raise K.mal(f"fixing {u['fijacion']} of connection {u['id']} is not in the datasheet of {comp} "
                            f"({rutas[comp]})")
    colocacion = {p["id"]: p["colocacion"] for p in c.get("componentes", [])}
    for j in c.get("juntas", []):
        if "actuador" not in j:
            continue
        a = j["actuador"]
        if fichas[a]["tipo"] != "actuador":
            raise K.mal(f"the actuator {a} of joint {j['id']} is not an actuator according to its datasheet "
                        f"({rutas[a]})")
        eje = fichas[a]["actuador"]["eje"]
        if eje["punto_mm"]["valor"] is None:
            continue
        p = G.punto_colocado(colocacion[a], eje["punto_mm"]["valor"])
        d = G.unitario(G.vector_colocado(colocacion[a], eje["direccion"]))
        desvio = max(G.distancia_a_recta(q, j["eje"]["punto_mm"], j["eje"]["direccion"]) for q in (p, p + 10 * d))
        if desvio > recibo.DESVIO_MAX + EPS:
            raise K.mal(f"joint {j['id']} does not turn about the axis of its actuator {a}: it is {_num(desvio)} mm "
                        "off at 10 mm from its point")


def _incompleta(c: dict, fichas: dict):
    """Un dato de ficha sin valor que esta orden necesita → Parada ficha_incompleta."""
    def falta(comp, dato, d):
        raise Parada("ficha_incompleta", componente=comp, dato=f"{dato} ({d['estado']})")
    for u in c.get("uniones", []):
        if "fijacion" not in u:
            continue
        comp, f = u["une"][-1], _fijacion(fichas, u)
        if f["posicion_mm"]["valor"] is None:
            falta(comp, f"the position of fixing {f['id']}", f["posicion_mm"])
        rosca = f["rosca"]
        if rosca["profundidad_util_mm"]["valor"] is None:
            falta(comp, f"the usable depth of fixing {f['id']}", rosca["profundidad_util_mm"])
        if "tramo_libre_mm" in rosca and rosca["tramo_libre_mm"]["valor"] is None:
            falta(comp, f"the free stretch of fixing {f['id']}", rosca["tramo_libre_mm"])
        des = rosca.get("designacion")
        if isinstance(des, dict) and des.get("valor") is None:
            falta(comp, f"the thread designation of fixing {f['id']}", {"estado": des.get("estado", "no estado")})
    for j in c.get("juntas", []):
        if "actuador" in j:
            punto = fichas[j["actuador"]]["actuador"]["eje"]["punto_mm"]
            if punto["valor"] is None:
                falta(j["actuador"], "the point of the actuator's axis", punto)


def _leer(S, G, pet) -> Modelo:
    c = K.leer(pet.conjunto.camino)
    K.validar(c)
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    entradas_ficha = {K.normal(e.ruta): e for e in pet.fichas}
    K.referencias(c, solidos, entradas_ficha)
    fichas, leidas, rutas = {}, {}, {}
    for comp in c.get("componentes", []):
        r = K.normal(comp["ficha"])
        if r not in leidas:
            leidas[r] = leer_ficha(entradas_ficha[r].camino, comp["ficha"])
            _validar_ficha(leidas[r], comp["ficha"])
        fichas[comp["id"]], rutas[comp["id"]] = leidas[r], comp["ficha"]
    _con_fichas(G, c, fichas, rutas)
    raices, moviles = _grupos(c, fichas)
    formas, formatos = {}, {}
    for p in c["piezas"]:
        r = K.normal(p["solido"])
        if r not in formas:
            formas[r], formatos[r] = _leer_pieza(S, solidos[r], p["solido"])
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
        m.piezas_malla = [(p["id"], p["solido"], m.cuerpos[p["id"]].forma, formatos[K.normal(p["solido"])])
                          for p in c["piezas"] if formatos[K.normal(p["solido"])] is not None]
    return m


def _leer_pieza(S, entrada, ruta: str) -> tuple:
    """(forma, formato): un STEP con OCCT (formato None) o un STL como malla (formato «binario» o «ascii»): cerrada,
    orientada, de un cuerpo y que manifold3d acepta; si no, Parada solido_ilegible con el motivo."""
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
        raise Parada("solido_ilegible", ruta=ruta, motivo=str(e)) from None
    return Malla(base), P.formato


def _ilegible(p: Parada, ruta: str) -> Parada:
    if p.codigo == "varios_solidos":
        return Parada("solido_ilegible", ruta=ruta, motivo=f"it has {p.valores['n']} solids and a part is a single one")
    return Parada("solido_ilegible", ruta=ruta, motivo=p.valores.get("motivo", p.codigo))


def _leer_step(S, entrada, ruta: str):
    try:
        return S.un_solido(S.leer_step(entrada.camino))
    except Parada as p:
        raise _ilegible(p, ruta) from None


def _cabeza(u: dict, d: float) -> tuple:
    """(tipo, Ø, alto) de la cabeza supuesta del tornillo de la unión."""
    tipo = u["tornillo"].get("cabeza", "alomada")
    medidas = recibo.CABEZAS[tipo]
    if medidas is None:
        return tipo, None, None
    return tipo, medidas[0] * d, medidas[1] * d


def _modelo(G, c, fichas, formas, raices, moviles) -> Modelo:
    m = Modelo(c=c, fichas=fichas, grupo=raices, uniones={u["id"]: u for u in c.get("uniones", [])})
    nombrar = getattr(G, "nombrar", lambda forma, nombre: None)    # el motor de malla: qué cuerpo tesela
    for p in c["piezas"]:
        forma = formas[K.normal(p["solido"])]
        f = colocar(forma, p["colocacion"]) if hasattr(forma, "Located") else G.colocar(forma, p["colocacion"])
        m.cuerpos[p["id"]] = Cuerpo(p["id"], p["id"], "pieza", f, G.caja(f))
        nombrar(f, p["id"])
    for comp in c.get("componentes", []):
        for parte, s in solidos_de_ficha(fichas[comp["id"]]).items():
            f = colocar(s, comp["colocacion"])
            nombre = f"{comp['id']}.{parte}"
            m.cuerpos[nombre] = Cuerpo(nombre, comp["id"], "componente", f, G.caja(f))
            nombrar(f, nombre)
    for u in c.get("uniones", []):
        d, largo = K.designacion(u["tornillo"]["designacion"])
        eje = G.unitario(u["eje"])
        tipo, cd, ch = _cabeza(u, d)
        cabeza, vastago, entero = G.tornillo(d, largo, u["posicion_mm"], eje, cd, ch)
        m.cuerpos[u["id"]] = Cuerpo(u["id"], u["id"], "tornillo", entero, G.caja(entero), cabeza, vastago)
        m.tornillos[u["id"]] = (d, largo, np.asarray(u["posicion_mm"], dtype=float), eje)
        m.cabezas[u["id"]] = (tipo, cd, ch)
        for x, nombre in ((entero, u["id"]), (cabeza, f"{u['id']} (head)"), (vastago, f"{u['id']} (shank)")):
            if x is not None:
                nombrar(x, nombre)
    m.moviles = {j: {n for n in nodos if n in m.cuerpos} for j, nodos in moviles.items()}
    for comp in c.get("componentes", []):
        for z in fichas[comp["id"]].get("zonas", []):
            f = colocar(_solido_de_forma(z["forma"]), comp["colocacion"])
            m.zonas.append(Zona(comp["id"], z, f"{comp['id']}.{z['parte']}", f, G.caja(f)))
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
    out = {x for x in u["une"] if x in m.fichas}
    if u["tornillo"]["rosca_en"] != "tuerca":
        out.add(u["une"][-1])
    return out


def _excluido(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    if a.dueno == b.dueno:
        return True
    for t, x in ((a, b), (b, a)):
        if t.tipo == "tornillo" and x.dueno in _roscado_en(m, t.dueno):
            return True
    return False


def _solo_la_cabeza(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    """¿Uno es un tornillo con cabeza modelada y el otro uno de los que no se miden con él entero (_roscado_en)? De ese
    par, excluido entero (_excluido) por el vástago, sí cuenta la cabeza."""
    for t, x in ((a, b), (b, a)):
        if t.tipo == "tornillo" and t.cabeza is not None:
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
        if t.tipo == "tornillo" and x.tipo == "pieza" and x.dueno in m.uniones[t.dueno]["une"]:
            return t, x
    return None


def _grupo(m: Modelo, nombre: str) -> str:
    c = m.cuerpos[nombre]
    if c.tipo == "componente":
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
            if clase == "choque":
                datos["choques"].append({"a": na, "b": nb, "volumen_mm3": G.r(v),
                                         "volumen_entre_mm3": [G.r(lo), G.r(hi)], "donde": "montado"})
            elif clase == "duda":
                _duda(G, m, na, nb, (v, lo, hi), {"donde": "montado"})
            elif clase == "roce":
                _roce(G, m, na, nb, v, {"donde": "montado"})


def _clase(lo: float, hi: float) -> str | None:
    """Qué es un volumen común que de verdad queda entre lo y hi (G.comun_acotado; exacto, lo = hi): «choque» si pasa
    seguro de TOLERANCIA_CHOQUE; «duda» si puede pasar y puede no (con un cuerpo teselado, revisión F2b-R H5); «roce»
    si pasa seguro de TOLERANCIA_ROCE sin poder ser choque; None si no. Un roce que el teselado no deja ver no se anota
    (lo dice alcance.no_cubre)."""
    if lo > recibo.TOLERANCIA_CHOQUE:
        return "choque"
    if hi > recibo.TOLERANCIA_CHOQUE:
        return "duda"
    if lo > recibo.TOLERANCIA_ROCE:
        return "roce"
    return None


def _roce(G, m: Modelo, a: str, b: str, v: float, donde: dict):
    """Un volumen común entre TOLERANCIA_ROCE y TOLERANCIA_CHOQUE: no es choque, pero queda a mirar (el primero que se
    ve de cada par en cada sitio: montado, en cada junta, en cada paso)."""
    clave = (a, b, donde["donde"], donde.get("junta"), donde.get("paso"))
    if clave not in m.roces:
        m.roces[clave] = {"a": a, "b": b, "volumen_mm3": G.r(v), **donde}


def _duda(G, m: Modelo, a: str, b: str, volumenes: tuple, donde: dict):
    """Un volumen común (medido, cota inferior, cota superior) que con la malla teselada no se sabe si pasa de
    TOLERANCIA_CHOQUE: queda a mirar (el primero que se ve de cada par en cada sitio, como _roce)."""
    clave = (a, b, donde["donde"], donde.get("junta"), donde.get("paso"), donde.get("zona"))
    if clave not in m.dudas:
        v, lo, hi = volumenes
        m.dudas[clave] = {"a": a, "b": b, "volumen_mm3": G.r(v), "volumen_entre_mm3": [G.r(lo), G.r(hi)], **donde}


def _uniones(G, m: Modelo, datos: dict):
    colocacion = {p["id"]: p["colocacion"] for p in m.c.get("componentes", [])}
    for ident, u in m.uniones.items():
        d, largo, p, eje = m.tornillos[ident]
        t = m.cuerpos[ident]
        fila = {"union": ident, "designacion": u["tornillo"]["designacion"], "une": list(u["une"]),
                "fijacion": u.get("fijacion"), "desvio_mm": None, "desvio_max_mm": recibo.DESVIO_MAX,
                "agujeros": [], "largo": None, "alineada": True}
        if "fijacion" in u:
            comp = u["une"][-1]
            f = _fijacion(m.fichas, u)
            fp = G.punto_colocado(colocacion[comp], f["posicion_mm"]["valor"])
            fu = G.unitario(G.vector_colocado(colocacion[comp], f["eje"]))
            desvio = max(G.distancia_a_recta(q, fp, fu) for q in (p, p + largo * eje))
            fila["desvio_mm"] = G.r(desvio)
            if float(eje @ fu) <= 0:
                fila["sentido_contrario"] = True
                fila["alineada"] = False
            elif desvio > recibo.DESVIO_MAX + EPS:
                fila["alineada"] = False
            rosca = f["rosca"]
            atraviesa = float((fp - p) @ fu)
            entra = largo - atraviesa
            tramo = rosca["tramo_libre_mm"]["valor"] if "tramo_libre_mm" in rosca else 0.0
            prof = rosca["profundidad_util_mm"]["valor"]
            motivo = None
            if entra <= EPS:
                motivo = f"it does not go into {comp}: it stays {_num(G.r(-entra))} mm short of its face"
            elif entra <= tramo + EPS:
                motivo = (f"it goes {_num(G.r(entra))} mm into {comp} and does not get past the {_num(tramo)} mm of "
                          "free stretch: it does not reach where it grips")
            elif entra > tramo + prof + EPS:
                motivo = (f"it goes {_num(G.r(entra))} mm into {comp} and {_num(G.r(tramo + prof))} mm fit"
                          + (f" ({_num(tramo)} of free stretch and {_num(prof)} of thread)" if tramo else ""))
            fila["largo"] = {"largo_mm": largo, "atraviesa_mm": G.r(atraviesa), "entra_mm": G.r(entra),
                             "tramo_libre_mm": tramo, "profundidad_util_mm": prof, "cabe": motivo is None,
                             "motivo": motivo}
            texto = rosca["designacion"]["valor"] if isinstance(rosca.get("designacion"), dict) else None
            metricas = _metricas(texto)
            cabe, motivo = True, None
            if rosca.get("tipo") == "paso" and u["tornillo"]["rosca_en"] != "tuerca":
                cabe, motivo = False, (f"fixing {f['id']} of {comp} is a clearance hole, without a thread: it needs a "
                                       "nut")
            elif metricas and not any(abs(x - d) <= EPS for x in metricas):
                cabe, motivo = False, (f"fixing {f['id']} of {comp} is {' or '.join(f'M{_num(x)}' for x in metricas)} "
                                       f"(the datasheet says “{texto}”) and the screw is M{_num(d)}")
            fila["rosca"] = {"ficha": texto, "tipo": rosca.get("tipo"), "metrica_ficha": metricas[0] if metricas else None,
                             "metricas_ficha": metricas, "metrica_tornillo": d, "sin_metrica": not metricas,
                             "cabe": cabe, "motivo": motivo}
        else:
            fila["largo"] = _largo_sin_fijacion(G, m, ident)
        roscada = _roscado_en(m, ident)
        for x in u["une"]:
            if x in m.fichas or x in roscada:
                continue
            pieza = m.cuerpos[x]
            v, lo, hi = G.comun_acotado(t.vastago, pieza.forma, None, pieza.caja)
            clase = _clase(lo, hi)
            hueco = {"pieza": x, "volumen_comun_mm3": G.r(v), "volumen_entre_mm3": [G.r(lo), G.r(hi)],
                     "pasa": None if clase == "duda" else clase != "choque",
                     "por_dentro": None, "abierto": None, "agujero_d_mm": None, "ancho_mm": None, "eje_a_mm": None}
            if clase == "duda":
                _duda(G, m, ident, x, (v, lo, hi), {"donde": "vastago", "union": ident})
            if hueco["pasa"] is False:
                hueco.update(G.agujero(pieza.forma, t.vastago, p, eje, d))
                fila["alineada"] = False
            else:
                hueco.update(_por_dentro(G, m, ident, x))
            fila["agujeros"].append(hueco)
        _sujeta(G, m, ident, fila)
        (fila["hueco_mm"], fila["huecos"], fila["hueco_sin_material"],
         fila["hueco_incertidumbre_mm"]) = _hueco(G, m, ident)
        datos["uniones"].append(fila)


def _cuerpos_de_une(m: Modelo, u: dict, x: str) -> list:
    """Los cuerpos de un elemento de `une`: la pieza; de un componente, la parte de su fijación si la unión rosca en
    él con fijación (ninguno si su ficha no dibuja esa parte), y si no, todas sus partes."""
    if x not in m.fichas:
        return [x]
    if "fijacion" in u and x == u["une"][-1]:
        return [n for n in _de(m, x) if n == f"{x}.{_fijacion(m.fichas, u)['en']}"]
    return [n for n in _de(m, x)]


def _hueco(G, m: Modelo, ident: str) -> tuple:
    """(hueco_mm, huecos, sin_material, incertidumbre) de la unión. Lo que cuenta de cada elemento de `une` es su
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
    for k, x in enumerate(dict.fromkeys(u["une"])):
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
        huecos.append({"entre": [a, b], "hueco_mm": G.r(h)})
        total += h
        inc += G.incertidumbre(sa, sb)
    return G.r(total), huecos, [], G.r(inc)


def _largo_sin_fijacion(G, m: Modelo, ident: str) -> dict:
    """El largo de un tornillo sin fijación de ficha, a lo largo de su eje desde el punto bajo la cabeza. Con tuerca:
    el grueso hasta la cara de salida de la última pieza más la tuerca supuesta. En plástico, metal o inserto: la punta
    dentro de la pieza donde rosca (la última de `une`), pasada su cara de entrada y sin salir por la otra."""
    u = m.uniones[ident]
    d, largo, _, _ = m.tornillos[ident]
    rosca_en = u["tornillo"]["rosca_en"]
    ultima = u["une"][-1]
    fila = {"largo_mm": largo, "rosca_en": rosca_en, "pieza": ultima, "atraviesa_mm": None, "cabe": True,
            "motivo": None}
    if ultima in m.fichas:                 # un componente sin fijación: su envolvente no dice dónde rosca
        fila.update(cabe=None, motivo=None, sin_medir=f"{ultima} is a bought component and the connection does not "
                                                      "name its fixing: it is not known where it threads in")
        return fila
    _, tramo, _ = _perfil(G, m, ident, ultima)
    if rosca_en == "tuerca":
        tuerca = G.r(recibo.TUERCA_ALTO * d)
        fila["tuerca_alto_mm"], fila["hace_falta_mm"] = tuerca, None
        if tramo is None:
            fila.update(cabe=False, motivo=f"its axis does not go through {ultima}")
            return fila
        grueso = tramo[1]
        falta = G.r(grueso + tuerca)
        fila.update(atraviesa_mm=G.r(grueso), hace_falta_mm=falta)
        if largo < falta - EPS:
            fila.update(cabe=False, motivo=f"it goes through {_num(G.r(grueso))} mm and with the assumed nut "
                                           f"({_num(tuerca)} mm) it needs {_num(falta)} mm")
        return fila
    fila.update(agarre_mm=None, asoma_mm=None)
    if tramo is None:
        fila.update(cabe=False, motivo=f"it does not reach {ultima}: its axis does not go through it")
        return fila
    entrada, salida = tramo
    agarre = G.r(min(largo, salida) - entrada)
    asoma = G.r(largo - salida) if largo > salida + EPS else 0.0
    fila.update(atraviesa_mm=G.r(entrada), agarre_mm=agarre, salida_mm=G.r(salida), asoma_mm=asoma)
    if agarre <= EPS:
        fila.update(cabe=False, motivo=f"it does not reach {ultima}: it is {_num(G.r(entrada - largo))} mm short")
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
    por una ranura abierta. → {por_dentro, abierto, agujero_d_mm (la cuerda mínima del agujero cerrado a la primera
    altura rodeada), ancho_mm (el de la ranura abierta), eje_a_mm (si no pasa: distancia del eje a la pieza)}."""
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
                return {"por_dentro": True, "abierto": False, "agujero_d_mm": cuerda, "ancho_mm": None,
                        "eje_a_mm": None}
            if abierta is None and cuerda is not None:
                abierta = cuerda
        if abierta is not None:
            return {"por_dentro": True, "abierto": True, "agujero_d_mm": None, "ancho_mm": abierta, "eje_a_mm": None}
    lejos = G.distancia_a_segmento(m.cuerpos[x].forma, p - eje * ((ch or 0) + 0.5), p + eje * (largo + 100))
    return {"por_dentro": False, "abierto": None, "agujero_d_mm": None, "ancho_mm": None, "eje_a_mm": G.r(lejos)}


def _sujeta(G, m: Modelo, ident: str, fila: dict):
    """La cabeza supuesta (Ø, alto y distancia a la primera pieza) y si el tornillo sujeta lo que atraviesa: por cada
    pieza, en el orden de `une`, el eje por dentro de un agujero suyo; en la primera, además, el agujero menor que la
    cabeza y la cabeza apoyada (a no más de ASIENTO_MAX). La primera que falla da el motivo. Si la distancia de la
    cabeza a la pieza se mide con la malla teselada y con su incertidumbre (G.incertidumbre) puede pasar de ASIENTO_MAX
    y puede no, no se decide: `sujeta` None, el porqué en `no_sujeta` y a mirar (salvo que otra pieza falle). Con un
    componente comprado bajo la cabeza o en medio, True solo si su ficha declara el agujero (_componentes)."""
    u = m.uniones[ident]
    tipo, cd, ch = m.cabezas[ident]
    primera = u["une"][0]
    cab = {"tipo": tipo, "diametro_mm": None if cd is None else G.r(cd), "alto_mm": None if ch is None else G.r(ch),
           "pieza": primera, "a_la_pieza_mm": None, "a_la_pieza_incertidumbre_mm": 0.0}
    if cd is not None:
        cabeza, partes = m.cuerpos[ident].cabeza, [m.cuerpos[n].forma for n in _de(m, primera)]
        cab["a_la_pieza_mm"] = G.r(min(G.distancia(cabeza, x) for x in partes))
        cab["a_la_pieza_incertidumbre_mm"] = max(G.incertidumbre(cabeza, x) for x in partes)
    fila["cabeza"] = cab
    fila["sujeta"], fila["no_sujeta"] = True, None
    componentes = _componentes(G, m, ident, fila["largo"])
    if ident in m.agujeros_de_ficha:
        fila["agujeros_de_ficha"] = [
            {"componente": x, "fijacion": f["id"], "diametro_mm": f["rosca"].get("diametro_agujero_mm", {}).get("valor")}
            for x, f in m.agujeros_de_ficha[ident]]
    inc = cab["a_la_pieza_incertidumbre_mm"]
    for h in fila["agujeros"]:
        motivo = None
        if h["por_dentro"] is False:
            motivo = f"it does not go through it: the axis is {_num(h['eje_a_mm'])} mm away"
        elif h["por_dentro"] and h["pieza"] == primera and cd is not None:
            if h["abierto"] and h["ancho_mm"] >= cd - EPS:
                motivo = f"the head (Ø{_num(G.r(cd))}) slips through its open slot of {_num(h['ancho_mm'])} mm"
            elif not h["abierto"] and h["agujero_d_mm"] >= cd - EPS:
                motivo = f"the head (Ø{_num(G.r(cd))}) slips through its hole of Ø{_num(h['agujero_d_mm'])}"
            elif cab["a_la_pieza_mm"] - inc > recibo.ASIENTO_MAX + EPS:
                motivo = f"the head is {_num(cab['a_la_pieza_mm'])} mm from it: it does not rest on it"
            elif cab["a_la_pieza_mm"] + inc > recibo.ASIENTO_MAX + EPS:
                fila["sujeta"], fila["no_sujeta"] = None, {
                    "pieza": h["pieza"],
                    "motivo": f"the head is {_num(cab['a_la_pieza_mm'])} mm from it with the tessellated mesh (± "
                              f"{_num(inc)} mm): it cannot be decided whether it rests on it (at no more than "
                              f"{_num(recibo.ASIENTO_MAX)} mm)"}
        if motivo:
            fila["sujeta"], fila["no_sujeta"] = False, {"pieza": h["pieza"], "motivo": motivo}
            return
    if componentes["sujeta"] is False or (componentes["sujeta"] is None and fila["sujeta"]):
        fila.update(componentes)


def _componentes(G, m: Modelo, ident: str, largo_: dict) -> dict:
    """Los componentes comprados de `une`. Las formas de su ficha no dibujan los agujeros: que el tornillo los sujeta solo
    se dice si la ficha declara el de paso (_agujero_declarado) y la cabeza apoya en ellas con su sitio libre
    (_cabeza_sobre). Que no, midiendo contra esas formas: el eje no pasa por ellas, debajo de la cabeza no queda nada
    suyo, no apoya o no llega. → {sujeta: True, None o False, no_sujeta: el primero que falla o, si ninguno, el primero
    sin comprobar}; los que quedan a mirar, en `m.sin_agujero` (del último sin fijación, su agujero no: ya lo dice
    `largo_sin_comprobar`)."""
    u = m.uniones[ident]
    d = m.tornillos[ident][0]
    cd = m.cabezas[ident][1]
    falla = falta = None
    for k, x in enumerate(dict.fromkeys(u["une"])):
        if x not in m.fichas:
            continue
        ultimo = k > 0 and x == u["une"][-1]
        estorba = _en_la_cabeza(G, m, ident, x)
        agujero = cabeza = motivo = None
        if ultimo and "fijacion" in u:
            motivo = _fijacion_de_paso(m, ident, x)
        else:
            motivo, desde, hueco = _formas_en_el_eje(G, m, ident, x, k == 0)
            if motivo is None and not ultimo:
                motivo, agujero = _agujero_declarado(G, m, ident, x, k == 0, hueco)
            if motivo is None and k == 0:
                motivo, cabeza = _cabeza_sobre(G, m, ident, x, desde, hueco, estorba)
        if motivo:
            falla = falla or {"pieza": x, "motivo": motivo}
            continue
        if ultimo and "fijacion" not in u:
            falta = falta or {"pieza": x, "motivo": largo_["sin_medir"]}
        if k > 0 and any(estorba):
            cabeza = (f"a part of it takes up the place of the head: it rises {_num(estorba[0])} mm above its face"
                      if estorba[0] else f"a part of it cuts {_num(estorba[1])} mm into the head")
        sin_asiento = k == 0 and (cd is None or cabeza != APOYA)
        if not (agujero or sin_asiento or any(estorba)):
            continue
        motivo = "; ".join(t for t in (agujero, cabeza) if t)
        if any(estorba):
            motivo += ", and it is not known either whether it goes in that far"
        falta = falta or {"pieza": x, "motivo": motivo}
        nombre = "the head" + ("" if cd is None else f" (Ø{_num(G.r(cd))} mm)")
        que = [f"that the M{_num(d)} passes"] if agujero else []
        if any(estorba):
            que.append(f"that {nombre} has room")
        elif sin_asiento:
            que.append(f"that {nombre} seats")
        elif k == 0:
            que.append(f"that {nombre} does not slip through")
        declarar = "its datasheet, with its measured diameter (a fixing with a thread of type `paso`)"
        quitar = [f"by declaring that hole in {declarar}"] if agujero else []
        if any(estorba):
            quitar.append("by drawing the place of the head in the shapes of its datasheet")
        como = f". The warning goes away {' and '.join(quitar)}" if quitar else ""
        if sin_asiento and not any(estorba):
            como = f". With that hole declared in {declarar}, only the question of the head would be left" if agujero else ""
        m.sin_agujero.append({
            "tipo": "agujero_sin_comprobar", "union": ident, "componente": x, "metida_mm": estorba[0],
            "pisa_mm": estorba[1],
            "texto": f"it has not been checked that screw {ident} holds {x}: {motivo}. To review on the component: "
                     f"{' and '.join(que)}{como}"})
    return {"sujeta": False if falla else None if falta else True, "no_sujeta": falla or falta}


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
    """(metida_mm, pisa_mm): lo que el material del componente x que llega a la cara de la cabeza sube por encima de ella,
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
        dentro = [h for h in (_por_dentro(G, m, ident, n) for n in nombres) if h["por_dentro"]]
        if dentro:
            hueco = min(h["agujero_d_mm"] or h["ancho_mm"] for h in dentro)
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
    con rosca de tipo `paso` alineada con él (DESVIO_MAX, como la fijación donde rosca; un agujero pasante vale por sus
    dos lados) en lo que recorre su vástago. Falla (motivo) si es menor que el tornillo o, bajo la cabeza, si no es menor
    que ella. Queda pendiente si no hay ninguno, si a su dato le falta el diámetro o el largo, si no cubre todo lo macizo
    que atraviesa el vástago o si con su desvío no le queda aire."""
    d, largo, p, eje = m.tornillos[ident]
    _, cd, _ = m.cabezas[ident]
    colocacion = next(c["colocacion"] for c in m.c["componentes"] if c["id"] == x)
    suyos, faltan = [], []
    for f in m.fichas[x]["fijaciones"]:
        rosca = f["rosca"]
        if rosca.get("tipo") != "paso" or f["posicion_mm"]["valor"] is None:
            continue
        fp = G.punto_colocado(colocacion, f["posicion_mm"]["valor"])
        fu = G.unitario(G.vector_colocado(colocacion, f["eje"]))
        desvio = max(G.distancia_a_recta(q, fp, fu) for q in (p, p + largo * eje))
        if desvio > recibo.DESVIO_MAX + EPS:
            continue
        diametro = rosca.get("diametro_agujero_mm", {}).get("valor")
        hondo = [rosca[c]["valor"] for c in ("profundidad_util_mm", "tramo_libre_mm") if c in rosca]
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
    diametro = f["rosca"].get("diametro_agujero_mm", {}).get("valor")
    if f["rosca"].get("tipo") != "paso" or diametro is None:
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
        return None, "the `avellanada` head is not modeled: " + (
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
        self.G, self.m, self.eje = G, m, (junta["eje"]["punto_mm"], junta["eje"]["direccion"])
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
    for h in m.c.get("holguras", []):
        a, b = (_de(m, x) for x in h["entre"])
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
    """La distancia montada de cada holgura (la misma medida que pone _holguras en montado_mm), una vez."""
    if m.holguras_montadas is None:
        m.holguras_montadas = []
        for h in m.c.get("holguras", []):
            a, b = (_de(m, x) for x in h["entre"])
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
    con_holgura = {frozenset(h["entre"]) for h in m.c.get("holguras", [])}
    for j in m.c.get("juntas", []):
        moviles = m.moviles[j["id"]]
        orden = sorted(moviles, key=list(m.cuerpos).index)
        fijos = [n for n in m.cuerpos if n not in moviles]
        pares = [(a, b) for a in orden for b in fijos if not _excluido(m, m.cuerpos[a], m.cuerpos[b])]
        de_cabeza = {(a, b) for a in orden for b in fijos if _solo_la_cabeza(m, m.cuerpos[a], m.cuerpos[b])}
        pares += [(a, b) for a in orden for b in fijos if (a, b) in de_cabeza]
        radio = _radio_max(G, m, orden, j["eje"]["punto_mm"], j["eje"]["direccion"])
        for z in m.zonas:                  # una zona que gira con su parte cuenta para el arco como un cuerpo
            if z.nodo in m.nodos_moviles[j["id"]]:
                radio = max(radio, G.radio_de_caja(G.caja_ajustada(z.forma), j["eje"]["punto_mm"],
                                                   j["eje"]["direccion"]))
        paso = paso_pedido or _paso_de_serie(radio)
        arco = radio * math.radians(paso)
        angulos = _angulos(j["limites_grados"], paso)
        primero: dict = {1: None, -1: None}
        dudoso: dict = {1: None, -1: None}     # el primer ángulo de cada lado con un choque que no se puede decidir
        vistos: dict = {}
        posiciones[j["id"]] = {}
        sin_holgura = [(a, b) for a, b in pares
                       if frozenset((m.cuerpos[a].dueno, m.cuerpos[b].dueno)) not in con_holgura
                       and ((a, b) in de_cabeza or not _por_su_agujero(m, m.cuerpos[a], m.cuerpos[b]))]
        de_aire = set(sin_holgura)
        de_holgura = _pares_de_holgura(m, moviles)
        eje = (j["eje"]["punto_mm"], j["eje"]["direccion"])
        medida0: dict = {}                 # (x, y) → la mayor medida montada de las holguras que lo miden, redondeada
        for h, d in zip(m.c.get("holguras", []), _montadas(G, m)):
            ha, hb = (_de(m, x) for x in h["entre"])
            for x in ha:
                for y in hb:
                    medida0[(x, y)] = max(medida0.get((x, y), -math.inf), G.r(d))
        cribas = {par: _CribaHolgura(G, m, *par, eje, medida0[xy]) for par, xy in de_holgura.items()}
        cotas = _Cotas(G, m, j, {n: G.radio_de_caja(m.cuerpos[n].caja, j["eje"]["punto_mm"], j["eje"]["direccion"])
                        for n in m.cuerpos})
        for lado, lista in ((1, [a for a in angulos if a > 0]), (-1, [a for a in angulos if a < 0][::-1])):
            chocan: set = set()
            for ang in lista:
                chocaban = chocan          # si chocaban en el ángulo anterior, el volumen común primero (solo el orden)
                t = G.giro(j["eje"]["punto_mm"], j["eje"]["direccion"], ang)
                movidas = {n: (G.mover(m.cuerpos[n].forma, t), G.mover_caja(m.cuerpos[n].caja, t)) for n in moviles}
                posiciones[j["id"]][ang] = movidas
                medidas: dict = {}
                giradas: dict = {}         # tornillo que gira → su cabeza girada

                def formas(a, b):          # (a girado, b) con sus cajas: de un tornillo y su componente, la cabeza
                    if (a, b) not in de_cabeza:
                        return (*movidas[a], m.cuerpos[b].forma, m.cuerpos[b].caja)
                    if m.cuerpos[b].tipo == "tornillo":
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
                    donde = {"donde": "barrido", "junta": j["id"], "angulo": ang}
                    if clase == "roce":
                        _roce(G, m, a, b, v, donde)
                    elif clase == "duda":
                        _duda(G, m, a, b, (v, lo, hi), donde)
                        if dudoso[lado] is None or abs(ang) < abs(dudoso[lado]):
                            dudoso[lado] = ang
                    if clase != "choque":
                        continue
                    chocan.add((a, b))
                    choque = {"a": a, "b": b, "volumen_mm3": G.r(v), "volumen_entre_mm3": [G.r(lo), G.r(hi)],
                              "angulo": ang}
                    if (a, b, lado) not in vistos or abs(ang) < abs(vistos[(a, b, lado)]["angulo"]):
                        vistos[(a, b, lado)] = choque
                    if primero[lado] is None or abs(ang) < abs(primero[lado]["angulo"]):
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
                        if previo is None or d - inc < previo["distancia_mm"] - previo["incertidumbre_mm"] - EPS:
                            m.cercanos_giro[(a, b)] = {"distancia_mm": G.r(d), "incertidumbre_mm": inc,
                                                       "junta": j["id"], "angulo": ang}
        for (a, b, _), ch in sorted(vistos.items(), key=lambda kv: (kv[1]["angulo"] < 0, abs(kv[1]["angulo"]))):
            datos["choques"].append({"a": a, "b": b, "volumen_mm3": ch["volumen_mm3"],
                                     "volumen_entre_mm3": ch["volumen_entre_mm3"], "donde": "barrido",
                                     "junta": j["id"], "angulo": ch["angulo"]})
        positivos = [a for a in angulos if a > 0]
        negativos = [a for a in angulos if a < 0][::-1]
        hasta = _hasta_el_choque(positivos, primero[1], dudoso[1])
        desde = _hasta_el_choque(negativos, primero[-1], dudoso[-1])
        datos["barrido"].append({
            "junta": j["id"], "limites_grados": list(j["limites_grados"]), "paso_grados": paso,
            "paso_pedido": paso_pedido is not None, "radio_max_mm": G.r(radio), "arco_max_mm": G.r(arco),
            "angulos_mirados": len(angulos), "mueven": orden,
            "primer_choque_positivo": primero[1], "primer_choque_negativo": primero[-1],
            "libre_desde_grados": desde, "libre_hasta_grados": hasta})
    return posiciones


def _hasta_el_choque(angulos: list, choque, duda: float | None = None) -> float:
    """El último ángulo libre de la lista (ordenada desde el cero hacia fuera) antes del primer choque o del primer
    ángulo con un choque que no se puede decidir (`duda`: no se da por libre)."""
    libre = 0.0
    for a in angulos:
        if (choque is not None and a == choque["angulo"]) or a == duda:
            break
        libre = a
    return libre


def _de(m: Modelo, dueno: str) -> list:
    return [n for n, c in m.cuerpos.items() if c.dueno == dueno]


def _holguras(G, m: Modelo, datos: dict, posiciones: dict):
    for i, h in enumerate(m.c.get("holguras", [])):
        a, b = (_de(m, x) for x in h["entre"])
        medida = _montadas(G, m)[i]
        fila = {"nombre": h["nombre"], "entre": list(h["entre"]), "minimo_mm": h["minimo_mm"], "origen": h["origen"],
                "montado_mm": G.r(medida), "medida_mm": G.r(medida), "junta": None, "angulo": None,
                "incertidumbre_mm": max(G.incertidumbre(m.cuerpos[x].forma, m.cuerpos[y].forma) for x in a for y in b)}
        for j in m.c.get("juntas", []):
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
                if G.r(d) < fila["medida_mm"]:
                    fila.update(medida_mm=G.r(d), junta=j["id"], angulo=ang)
        # con la malla teselada, la de verdad queda a ± incertidumbre (y no baja de 0): cumple o no solo si lo hace
        # en todo ese tramo; si no, None (a mirar: holgura_sin_decidir)
        inc = fila["incertidumbre_mm"]
        if max(0.0, fila["medida_mm"] - inc) + EPS >= h["minimo_mm"]:
            fila["cumple"] = True
        elif fila["medida_mm"] + inc + EPS < h["minimo_mm"]:
            fila["cumple"] = False
        else:
            fila["cumple"] = None
        datos["holguras"].append(fila)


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
    if b.tipo == "tornillo" and z.componente in _roscado_en(m, b.dueno):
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
        fila = {"componente": z.componente, "zona": zf["id"], "tipo": zf["tipo"], "parte": zf["parte"],
                "para": zf["para"], "estado": zf["estado"], "invadida": False, "invasiones": [], "barrido": [],
                "aire_min_mm": None, "aire_incertidumbre_mm": 0.0, "aire_contra": None, "aire_junta": None,
                "aire_angulo": None}
        if "nota" in zf:
            fila["nota"] = zf["nota"]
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
            if clase == "duda":
                _duda(G, m, n, z.componente, (v, lo, hi), {"donde": "zona", "zona": zf["id"], "junta": junta,
                                                           "angulo": ang})
            return clase, {"cuerpo": n, "volumen_mm3": G.r(v), "volumen_entre_mm3": [G.r(lo), G.r(hi)],
                           "donde": "montado" if junta is None else "barrido", "junta": junta, "angulo": ang}
        cota0 = {}
        for n, (f, k) in sorted(cuenta.items(), key=lambda kv: z.caja.Distance(kv[1][1])):
            clase, x = invade(n, z.forma, z.caja, f, k, None, None)
            if clase == "choque":
                fila["invasiones"].append(x)
            lejos = z.caja.Distance(k)
            if lejos >= aire[0]:
                d, inc = lejos, 0.0
            else:
                d, inc = G.distancia(z.forma, f), G.incertidumbre(z.forma, f)
            cota0[n] = d
            anotar(d, n, None, None, inc)
        montada = bool(fila["invasiones"])
        for j in m.c.get("juntas", []):
            jid, (lim0, lim1) = j["id"], j["limites_grados"]
            punto, direccion = j["eje"]["punto_mm"], j["eje"]["direccion"]
            gira_zona = z.nodo in m.nodos_moviles[jid]
            pares = [n for n in cuenta if (n in m.moviles[jid]) != gira_zona]
            fb = {"junta": jid, "primera_positiva": None, "primera_negativa": None,
                  "libre_desde_grados": 0.0 if montada else lim0, "libre_hasta_grados": 0.0 if montada else lim1}
            fila["barrido"].append(fb)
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
                            if clase == "choque":
                                aqui.append(x)
                            parado = parado or clase == "duda"
                    if aqui:
                        fila["invasiones"].extend(aqui)
                        fb["primera_positiva" if lado == 1 else "primera_negativa"] = ang
                        break
                    if not parado:
                        libre = ang
                fb["libre_hasta_grados" if lado == 1 else "libre_desde_grados"] = libre if aqui or parado else (
                    lim1 if lado == 1 else lim0)
        fila["invadida"] = bool(fila["invasiones"])
        if aire[1] is not None:
            fila.update(aire_min_mm=G.r(aire[0]), aire_incertidumbre_mm=aire[4], aire_contra=aire[1],
                        aire_junta=aire[2], aire_angulo=aire[3])
        datos["zonas"].append(fila)


def _peor_invasion(fila: dict) -> tuple:
    """(invasión, dónde en palabras) que nombra el mensaje de una zona invadida: montada, la de más volumen; si no, la
    del ángulo más cerca del cero (el positivo antes), con el tramo libre de su junta."""
    montadas = [x for x in fila["invasiones"] if x["donde"] == "montado"]
    if montadas:
        return max(montadas, key=lambda x: x["volumen_mm3"]), "as assembled"
    x = min(fila["invasiones"], key=lambda x: (abs(x["angulo"]), x["angulo"] < 0, -x["volumen_mm3"]))
    b = next(b for b in fila["barrido"] if b["junta"] == x["junta"])
    return x, (f"when turning {x['junta']} to {_num(x['angulo'])}° (free from {_num(b['libre_desde_grados'])}° to "
               f"{_num(b['libre_hasta_grados'])}°)")


def _por_su_agujero(m: Modelo, a: Cuerpo, b: Cuerpo) -> bool:
    """¿Uno es un tornillo y el otro una pieza o componente de su `une`? (va por su agujero: su aire no cuenta)."""
    for t, x in ((a, b), (b, a)):
        if t.tipo == "tornillo" and x.dueno in m.uniones[t.dueno]["une"]:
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
    pasos = m.c.get("montaje") or []
    en_paso = {x for p in pasos for x in p["mueve"]}
    todos = [p["id"] for p in m.c["piezas"]] + [p["id"] for p in m.c.get("componentes", [])] + list(m.uniones)
    sin_paso = [x for x in todos if x != m.c.get("base") and x not in en_paso]
    datos["fuera_de_montaje"] = sin_paso
    if not pasos:
        return False
    fuera: set = {n for x in sin_paso for n in _de(m, x)}
    filas = {}
    for p in reversed(pasos):
        mueve = [n for x in p["mueve"] for n in _de(m, x)]
        puestos = [n for n in m.cuerpos if n not in fuera and n not in mueve]
        w = -G.unitario(p["direccion"])
        tramos, k = [], 1
        while k * recibo.TRAMO_MONTAJE < p["recorrido_mm"] - EPS:
            tramos.append(round(k * recibo.TRAMO_MONTAJE, 6))
            k += 1
        tramos.append(float(p["recorrido_mm"]))
        fila = {"paso": p["paso"], "mueve": list(p["mueve"]), "direccion": list(p["direccion"]),
                "recorrido_mm": p["recorrido_mm"], "tramo_mm": recibo.TRAMO_MONTAJE, "libre": True, "choques": [],
                "recorrido_corto": False}
        duenos_que_mueven = {m.cuerpos[n].dueno for n in mueve}
        for n in puestos:                  # un tornillo que sigue puesto no deja moverse a lo que lo rosca
            t = m.cuerpos[n]
            if t.tipo == "tornillo":
                for x in sorted(_roscado_en(m, n) & duenos_que_mueven):
                    fila["choques"].append({"a": x, "b": n, "mm": tramos[0], "volumen_mm3": None,
                                            "motivo": f"screw {n} is still threaded into {x}"})
        fila.update(aire_min_mm=None, aire_incertidumbre_mm=0.0, aire_de=None, aire_contra=None, aire_en_mm=None)
        dudoso = False                     # un tramo con un choque que no se puede decidir: el paso no es libre
        metidas = set(m.cabeza_metida)     # lo que ya estaba en la cabeza montada, hasta que la cabeza sale de ello
        if not fila["choques"]:
            for d in tramos:
                t = G.traslado(w * d)
                for a in mueve:
                    ca = m.cuerpos[a]
                    fa, ka = G.mover(ca.forma, t), G.mover_caja(ca.caja, t)
                    for b in puestos:
                        cb = m.cuerpos[b]
                        if _excluido(m, ca, cb):
                            if ca.tipo != "tornillo" or not _solo_la_cabeza(m, ca, cb):
                                continue
                            cabeza, caja = _su_cabeza(G, ca)
                            v, lo, hi = G.comun_acotado(G.mover(cabeza, t), cb.forma, G.mover_caja(caja, t), cb.caja)
                            if (a, b) in metidas:
                                if _clase(lo, hi) == "choque":
                                    dudoso = True
                                    continue
                                metidas.discard((a, b))
                        else:
                            v, lo, hi = G.comun_acotado(fa, cb.forma, ka, cb.caja)
                        clase = _clase(lo, hi)
                        if clase == "choque":
                            fila["choques"].append({"a": a, "b": b, "mm": d, "volumen_mm3": G.r(v),
                                                    "volumen_entre_mm3": [G.r(lo), G.r(hi)]})
                            continue
                        donde = {"donde": "montaje", "paso": p["paso"], "mm": d}
                        if clase == "duda":
                            _duda(G, m, a, b, (v, lo, hi), donde)
                            dudoso = True
                        elif clase == "roce":
                            _roce(G, m, a, b, v, donde)
                        if _por_su_agujero(m, ca, cb):
                            continue
                        minimo = fila["aire_min_mm"]
                        aire = _aire(G, fa, ka, cb, None if minimo is None else minimo - fila["aire_incertidumbre_mm"])
                        if aire is not None:
                            fila.update(aire_min_mm=G.r(aire[0]), aire_incertidumbre_mm=aire[1], aire_contra=b,
                                        aire_en_mm=d, aire_de=a)
                if fila["choques"]:
                    break
        if not fila["choques"]:            # al final del recorrido, la caja de lo movido fuera de la forma de lo puesto
            t = G.traslado(w * tramos[-1])
            for a in mueve:
                ca = m.cuerpos[a]
                rosca_en = [b for b in puestos if m.cuerpos[b].tipo == "pieza" and _solo_la_cabeza(m, ca, m.cuerpos[b])]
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
                            fila["choques"].append({"a": a, "b": b, "mm": tramos[-1], "volumen_mm3": None,
                                                    "comun_caja_mm3": G.r(v),
                                                    "motivo": f"at the end of its {_num(p['recorrido_mm'])} mm the box "
                                                              f"around {que} still goes into {b}: the travel is too "
                                                              "short"})
            fila["recorrido_corto"] = bool(fila["choques"])
        fila["libre"] = False if fila["choques"] else (None if dudoso else True)
        for ch in fila["choques"]:
            if ch["volumen_mm3"] is not None:
                datos["choques"].append({"a": ch["a"], "b": ch["b"], "volumen_mm3": ch["volumen_mm3"],
                                         "volumen_entre_mm3": ch["volumen_entre_mm3"], "donde": "montaje",
                                         "paso": p["paso"], "mm": ch["mm"]})
        filas[p["paso"]] = fila
        fuera.update(mueve)
    datos["montaje"].extend(filas[p["paso"]] for p in pasos)
    return not sin_paso


def _a_mirar(G, m: Modelo, datos: dict):
    usados = _datos_de_ficha_usados(m)
    for p in m.c.get("componentes", []):
        sin_medir = [(donde, estado) for donde, estado in usados[p["id"]] if estado != "medido"]
        if sin_medir:
            estados = sorted({e for _, e in sin_medir})
            datos["a_mirar"].append({
                "tipo": "ficha_sin_medir", "componente": p["id"], "ficha": p["ficha"],
                "datos": [donde for donde, _ in sin_medir],
                "texto": f"values of the datasheet of {p['id']} that this command uses and that are not measured on the "
                         f"component ({', '.join(estados)}): {len(sin_medir)}; not verified with the component in hand"})
    for u in datos["uniones"]:
        if u["cabeza"]["diametro_mm"] is None:
            datos["a_mirar"].append({
                "tipo": "cabeza_sin_modelar", "union": u["union"], "cabeza": u["cabeza"]["tipo"],
                "texto": f"the `{u['cabeza']['tipo']}` head of screw {u['union']} is not modeled: neither its seat nor "
                         "whether it slips through the hole has been checked"})
    datos["a_mirar"].extend(m.sin_agujero)
    for u in datos["uniones"]:
        rosca = u.get("rosca")
        if rosca is not None and rosca["sin_metrica"]:
            datos["a_mirar"].append({
                "tipo": "rosca_sin_metrica", "union": u["union"], "fijacion": u["fijacion"], "ficha": rosca["ficha"],
                "texto": f"the thread of fixing {u['fijacion']} of {u['une'][-1]} does not name a metric size that can "
                         "be read (the datasheet says "
                         f"{'“' + rosca['ficha'] + '”' if isinstance(rosca['ficha'], str) else 'nothing'}): it has not "
                         f"been compared with the M{_num(rosca['metrica_tornillo'])} of screw {u['union']}"})
    for u in datos["uniones"]:
        largo = u["largo"]
        if largo is not None and largo.get("cabe") is None:
            datos["a_mirar"].append({"tipo": "largo_sin_comprobar", "union": u["union"],
                                     "texto": f"the length of screw {u['union']} has not been checked: "
                                              f"{largo['sin_medir']}"})
    for u in datos["uniones"]:
        for h in u["agujeros"]:
            if h["abierto"]:
                datos["a_mirar"].append({
                    "tipo": "agujero_abierto", "union": u["union"], "pieza": h["pieza"], "ancho_mm": h["ancho_mm"],
                    "texto": f"screw {u['union']} goes through an open slot of {h['pieza']} ({_num(h['ancho_mm'])} mm "
                             "wide): it may come out sideways"})
    for u in datos["uniones"]:
        largo = u["largo"]
        if largo is not None and largo.get("asoma_mm"):
            datos["a_mirar"].append({
                "tipo": "punta_sale", "union": u["union"], "pieza": largo["pieza"], "asoma_mm": largo["asoma_mm"],
                "texto": f"screw {u['union']} sticks out {_num(largo['asoma_mm'])} mm on the other side of "
                         f"{largo['pieza']}"})
    for u in datos["uniones"]:
        inc = u["hueco_incertidumbre_mm"]
        if u["hueco_mm"] is not None and u["hueco_mm"] + inc > recibo.HUECO_UNION_MAX + EPS:
            a, b = u["une"][0], u["une"][-1]
            cierra = (f"closes a gap of {_num(u['hueco_mm'])} mm between {a} and {b}"
                      if u["hueco_mm"] - inc > recibo.HUECO_UNION_MAX + EPS else
                      f"closes a gap of {_num(u['hueco_mm'])} mm between {a} and {b} with the tessellated mesh (± "
                      f"{_num(inc)} mm): it may be more than {_num(recibo.HUECO_UNION_MAX)} mm, and then")
            datos["a_mirar"].append({
                "tipo": "union_con_hueco", "union": u["union"], "piezas": list(u["une"]), "hueco_mm": u["hueco_mm"],
                "incertidumbre_mm": inc, "huecos": u["huecos"],
                "texto": f"screw {u['union']} {cierra}: tightening it bends the part; the command does not calculate "
                         "that stress"})
        elif u["hueco_sin_material"]:
            sin = u["hueco_sin_material"]
            sin_dibujar = [x for x in sin if not _cuerpos_de_une(m, m.uniones[u["union"]], x)]
            sin_nada = [x for x in sin if x not in sin_dibujar]
            cd = u["cabeza"]["diametro_mm"]
            disco = (f"the Ø{_num(cd)} cylinder of its head" if cd is not None else
                     f"the Ø{_num(G.r(recibo.CABEZA_D * m.tornillos[u['union']][0]))} cylinder (that of an assumed "
                     "head)")
            porque = []
            if sin_nada:
                porque.append(f"{' and '.join(sin_nada)} {'is' if len(sin_nada) == 1 else 'are'} not under the head of "
                              f"screw {u['union']}: {'it has' if len(sin_nada) == 1 else 'they have'} no material in "
                              f"{disco} around its axis (a hole larger than the head)")
            porque += [f"the datasheet of {x} does not draw its `{_fijacion(m.fichas, m.uniones[u['union']])['en']}`, "
                       f"which screw {u['union']} threads into" for x in sin_dibujar]
            datos["a_mirar"].append({
                "tipo": "hueco_sin_medir", "union": u["union"], "piezas": list(u["une"]), "sin_material": list(sin),
                "texto": f"{' and '.join(porque)}, so the gap the screw closes when tightened has not been measured"})
    for z in datos["zonas"]:
        if z["invadida"] and z["estado"] == "supuesto":
            x, donde = _peor_invasion(z)
            datos["a_mirar"].append({
                "tipo": "zona_supuesta_invadida", "zona": z["zona"], "componente": z["componente"],
                "tipo_zona": z["tipo"], "para": z["para"], "cuerpo": x["cuerpo"], "volumen_mm3": x["volumen_mm3"],
                "donde": donde, "junta": x["junta"], "angulo": x["angulo"], "nota": z.get("nota"),
                "texto": f"{x['cuerpo']} takes up zone {z['zona']} of {z['componente']} ({z['para']}): "
                         f"{_num(x['volumen_mm3'])} mm³ {donde}; the zone has assumed values"
                         + (f" ({z['nota']})" if z.get("nota") else "")})
    cuerpos = [p["id"] for p in m.c["piezas"]] + [p["id"] for p in m.c.get("componentes", [])]
    unidos = {x for u in m.uniones.values() for x in u["une"]}
    if len(cuerpos) > 1:
        for x in cuerpos:
            if x not in unidos:
                datos["a_mirar"].append({"tipo": "cuerpo_sin_union", "cuerpo": x,
                                         "texto": f"{x} is not joined to anything: no connection names it"})
    con_holgura = {frozenset(h["entre"]) for h in m.c.get("holguras", [])}
    cercanos: dict = {}
    chocan = {frozenset((ch["a"], ch["b"])) for ch in datos["choques"] if ch["donde"] == "montado"}
    nombres = list(m.cuerpos)
    for i, na in enumerate(nombres):
        for nb in nombres[i + 1:]:
            a, b = m.cuerpos[na], m.cuerpos[nb]
            cabeza = _solo_la_cabeza(m, a, b)
            if _grupo(m, na) == _grupo(m, nb) or (_excluido(m, a, b) and not cabeza) \
                    or frozenset((na, nb)) in chocan or m.cabeza_metida & {(na, nb), (nb, na)} \
                    or frozenset((a.dueno, b.dueno)) in con_holgura:
                continue
            (fa, ka), (fb, kb) = (_su_cabeza(G, x) if cabeza and x.tipo == "tornillo" else (x.forma, x.caja) for x in (a, b))
            inc = G.incertidumbre(fa, fb)
            d = G.distancia(fa, fb, ka, kb, mas_alla=recibo.CERCA + inc)
            if d - inc < recibo.CERCA - EPS:
                cercanos[frozenset((na, nb))] = len(datos["a_mirar"])
                datos["a_mirar"].append(_cercano(m, na, nb, G.r(d), None, None, inc))
    for (na, nb), x in m.cercanos_giro.items():
        i = cercanos.get(frozenset((na, nb)))
        cerca = _cercano(m, na, nb, x["distancia_mm"], x["junta"], x["angulo"], x["incertidumbre_mm"])
        if i is None:
            datos["a_mirar"].append(cerca)
        elif (x["distancia_mm"] - x["incertidumbre_mm"]
              < datos["a_mirar"][i]["distancia_mm"] - datos["a_mirar"][i]["incertidumbre_mm"]):
            datos["a_mirar"][i] = cerca


def _cercano(m: Modelo, na: str, nb: str, d: float, junta, angulo, inc: float = 0.0) -> dict:
    """El par cercano sin holgura; con la malla teselada (`inc`), si la distancia más la incertidumbre no baja de CERCA,
    dice que puede que esté a menos."""
    a, b = m.cuerpos[na], m.cuerpos[nb]
    donde = f" when turning {junta} to {_num(angulo)}°" if junta else ""
    quedan = (f"are {_num(d)} mm apart, less than {_num(recibo.CERCA)} mm" if d + inc < recibo.CERCA - EPS else
              f"are {_num(d)} mm apart with the tessellated mesh (± {_num(inc)} mm): it may be less than "
              f"{_num(recibo.CERCA)} mm")
    return {"tipo": "par_cercano_sin_holgura", "a": na, "b": nb, "distancia_mm": d, "incertidumbre_mm": inc,
            "junta": junta, "angulo": angulo,
            "texto": f"{na} and {nb} move with respect to each other and{donde} {quedan}, with no clearance declared "
                     f"between {a.dueno} and {b.dueno}"}


def _a_mirar_de_lo_medido(G, m: Modelo, datos: dict):
    """Lo que no es falla y sale de medir: lo que la malla teselada no deja decidir (holguras, choques, asientos), los
    roces (interferencia pequeña) y los pasos que salen rozando."""
    for h in datos["holguras"]:
        if h["cumple"] is None:
            donde = f" (when turning {h['junta']} to {_num(h['angulo'])}°)" if h["junta"] else ""
            falta = G.r(h["minimo_mm"] - (h["medida_mm"] - h["incertidumbre_mm"]))
            datos["a_mirar"].append({
                "tipo": "holgura_sin_decidir", "nombre": h["nombre"], "medida_mm": h["medida_mm"],
                "incertidumbre_mm": h["incertidumbre_mm"], "minimo_mm": h["minimo_mm"], "junta": h["junta"],
                "angulo": h["angulo"],
                "texto": f"clearance {h['nombre']} measures {_num(h['medida_mm'])} mm{donde} with the tessellated mesh "
                         f"(± {_num(h['incertidumbre_mm'])} mm) and its minimum is {_num(h['minimo_mm'])} mm: with "
                         f"that mesh it cannot be decided whether it is met; to be sure of it, {_num(falta)} mm more "
                         "are needed (the measurement minus the uncertainty has to reach the minimum)"})
    for x in m.dudas.values():
        donde = {"montado": "as assembled", "vastago": "as assembled", "zona": "as assembled",
                 "barrido": f"when turning {x.get('junta')} to {_num(x.get('angulo'))}°",
                 "montaje": f"at step {x.get('paso')}, {_num(x.get('mm'))} mm from its place"}[x["donde"]]
        if x["donde"] == "zona" and x.get("junta"):
            donde = f"when turning {x['junta']} to {_num(x['angulo'])}°"
        quien = {"vastago": f"the shank of screw {x['a']} and {x['b']}",
                 "zona": f"{x['a']} and zone {x.get('zona')} of {x['b']}"}.get(x["donde"], f"{x['a']} and {x['b']}")
        lo, hi = x["volumen_entre_mm3"]
        datos["a_mirar"].append({
            "tipo": "volumen_sin_decidir", **x,
            "texto": f"{quien} have {_num(x['volumen_mm3'])} mm³ in common with the tessellated mesh ({donde}); the "
                     f"real bodies, between {_num(lo)} and {_num(hi)} mm³: it cannot be decided whether it goes over "
                     f"{_num(recibo.TOLERANCIA_CHOQUE)} mm³ ("
                     + ("whether the shank goes through its hole" if x["donde"] == "vastago" else
                        "whether it takes up the zone" if x["donde"] == "zona" else "whether they collide") + ")"})
    for u in datos["uniones"]:
        if u["sujeta"] is None and u["no_sujeta"]["pieza"] not in m.fichas:
            datos["a_mirar"].append({
                "tipo": "asiento_sin_decidir", "union": u["union"], "pieza": u["no_sujeta"]["pieza"],
                "a_la_pieza_mm": u["cabeza"]["a_la_pieza_mm"],
                "incertidumbre_mm": u["cabeza"]["a_la_pieza_incertidumbre_mm"],
                "texto": f"screw {u['union']}: {u['no_sujeta']['motivo']}"})
    for x in m.roces.values():
        donde = {"montado": "as assembled", "barrido": f"when turning {x.get('junta')} to {_num(x.get('angulo'))}°",
                 "montaje": f"at step {x.get('paso')}, {_num(x.get('mm'))} mm from its place"}[x["donde"]]
        datos["a_mirar"].append({
            "tipo": "interferencia_pequena", **x,
            "texto": f"{x['a']} and {x['b']} have {_num(x['volumen_mm3'])} mm³ in common ({donde}): less than "
                     f"{_num(recibo.TOLERANCIA_CHOQUE)} mm³, it is not a collision, but they touch with more than "
                     "faces"})
    for b in datos["barrido"]:
        if b["arco_max_mm"] > recibo.ARCO_MAX + EPS:
            datos["a_mirar"].append({
                "tipo": "barrido_grueso", "junta": b["junta"], "paso_grados": b["paso_grados"],
                "arco_max_mm": b["arco_max_mm"],
                "texto": f"when sweeping {b['junta']} in steps of {_num(b['paso_grados'])}°, between two angles looked "
                         f"at the tip travels {_num(b['arco_max_mm'])} mm (more than {_num(recibo.ARCO_MAX)} mm): a "
                         "collision between two angles may go unseen"})
    orden = {x: i for i, p in enumerate(m.c.get("montaje") or []) for x in p["mueve"]}
    for i, p in enumerate(datos["montaje"]):
        if p.get("aire_min_mm") is not None and p["aire_min_mm"] - p["aire_incertidumbre_mm"] < recibo.CERCA - EPS:
            mueve = _dueno_de(m, p["aire_de"]) if p.get("aire_de") else None
            contra = _dueno_de(m, p["aire_contra"])
            # la cara que aprieta luego un tornillo: lo que pasa y aquello contra lo que pasa los une una unión de un
            # paso posterior y el paso desliza a lo largo de esa cara (su dirección, normal al eje del tornillo); si
            # el paso va a lo largo del eje, esa cara se separa al sacar y el roce es de otra (una lengüeta en su
            # ranura)
            luego = next((u for u in m.uniones.values() if {mueve, contra} <= set(u["une"])
                          and orden.get(u["id"], -1) > i
                          and abs(float(G.unitario(p["direccion"]) @ G.unitario(u["eje"]))) < DESLIZA_MAX), None)
            datos["a_mirar"].append({
                "tipo": "paso_justo", "paso": p["paso"], "a": mueve, "b": contra,
                "aire_mm": p["aire_min_mm"], "incertidumbre_mm": p["aire_incertidumbre_mm"], "en_mm": p["aire_en_mm"],
                "aprieta_luego": None if luego is None else luego["id"],
                "texto": f"at step {p['paso']}, {mueve} passes {_num(p['aire_min_mm'])} mm from {contra}"
                         + ("" if p["aire_min_mm"] + p["aire_incertidumbre_mm"] < recibo.CERCA - EPS else
                            f" with the tessellated mesh (± {_num(p['aire_incertidumbre_mm'])} mm): it may be less "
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
    for p in m.c.get("componentes", []):
        f = m.fichas[p["id"]]
        filas = [(f"formas[{i}]", forma["estado"]) for i, forma in enumerate(f["formas"])]
        for u in m.uniones.values():
            if u.get("fijacion") and u["une"][-1] == p["id"]:
                fij = _fijacion(m.fichas, u)
                filas.append((f"fijaciones.{fij['id']}.posicion_mm", fij["posicion_mm"]["estado"]))
                for k in ("profundidad_util_mm", "tramo_libre_mm"):
                    if k in fij["rosca"]:
                        filas.append((f"fijaciones.{fij['id']}.rosca.{k}", fij["rosca"][k]["estado"]))
        for x, fij in (y for usadas in m.agujeros_de_ficha.values() for y in usadas):
            if x == p["id"]:
                filas.append((f"fijaciones.{fij['id']}.posicion_mm", fij["posicion_mm"]["estado"]))
                filas += [(f"fijaciones.{fij['id']}.rosca.{k}", fij["rosca"][k]["estado"])
                          for k in ("diametro_agujero_mm", "profundidad_util_mm", "tramo_libre_mm") if k in fij["rosca"]]
        if any(j.get("actuador") == p["id"] for j in m.c.get("juntas", [])):
            filas.append(("actuador.eje.punto_mm", f["actuador"]["eje"]["punto_mm"]["estado"]))
        filas += [(f"zonas.{z['id']}", z["estado"]) for z in f.get("zonas", [])]
        out[p["id"]] = list(dict.fromkeys(filas))
    return out


# ------------------------------------------------------------------------------------------------------------------
# El código que gana y el recibo
# ------------------------------------------------------------------------------------------------------------------
def _codigo(m: Modelo, datos: dict, montaje_completo: bool) -> tuple:
    aplican = {}
    montado = [ch for ch in datos["choques"] if ch["donde"] == "montado"]
    if montado:
        ch = max(montado, key=lambda x: x["volumen_mm3"])
        aplican["choque_montado"] = {"a": ch["a"], "b": ch["b"], "volumen": _num(ch["volumen_mm3"])}
    for u in datos["uniones"]:
        if not u["alineada"]:
            aplican["union_desalineada"] = {"union": u["union"], "motivo": _motivo_desalineada(m, u)}
            break
    for u in datos["uniones"]:
        if u["sujeta"] is False:
            aplican["tornillo_no_sujeta"] = {"union": u["union"], **u["no_sujeta"]}
            break
    for u in datos["uniones"]:
        mal = next((x for x in (u.get("rosca"), u["largo"]) if x is not None and x["cabe"] is False), None)
        if mal is not None:
            aplican["tornillo_no_cabe"] = {"union": u["union"], "designacion": u["designacion"],
                                           "motivo": mal["motivo"]}
            break
    for z in datos["zonas"]:
        if z["invadida"] and z["estado"] != "supuesto":
            x, donde = _peor_invasion(z)
            aplican["zona_invadida"] = {"cuerpo": x["cuerpo"], "zona": z["zona"], "componente": z["componente"],
                                        "para": z["para"], "volumen": _num(x["volumen_mm3"]), "donde": donde}
            break
    for h in datos["holguras"]:
        if h["cumple"] is False:
            donde = f"at {_num(h['angulo'])}°" if h["junta"] else "as assembled"
            aplican["holgura_insuficiente"] = {"nombre": h["nombre"], "medida": _num(h["medida_mm"]), "donde": donde,
                                               "minimo": _num(h["minimo_mm"])}
            break
    for b in datos["barrido"]:
        pos, neg = b["primer_choque_positivo"], b["primer_choque_negativo"]
        if pos or neg:
            ch = pos if pos and (not neg or abs(pos["angulo"]) <= abs(neg["angulo"])) else neg
            aplican["choque_al_girar"] = {"junta": b["junta"], "a": ch["a"], "b": ch["b"], "angulo": _num(ch["angulo"]),
                                          "desde": _num(b["libre_desde_grados"]),
                                          "hasta": _num(b["libre_hasta_grados"])}
            break
    for p in datos["montaje"]:
        if p["libre"] is False:
            ch = p["choques"][0]
            motivo = ch.get("motivo") or f"{ch['a']} collides with {ch['b']} {_num(ch['mm'])} mm from its place"
            aplican["no_se_puede_montar"] = {"paso": p["paso"], "motivo": motivo}
            break
    if not montaje_completo:
        aplican["montaje_sin_declarar"] = {}
    if datos["a_mirar"]:
        aplican["encaja_con_a_mirar"] = {"n": len(datos["a_mirar"]), "primera": datos["a_mirar"][0]["texto"]}
    aplican["encaja"] = {"n_pasos": len(m.c.get("montaje") or []), "n_holguras": len(datos["holguras"])}
    codigo = next(c for c in PRECEDENCIA if c in aplican)
    return codigo, aplican[codigo]


def _motivo_desalineada(m: Modelo, u: dict) -> str:
    """Por qué no coincide el tornillo: entra al revés que su fijación, su desvío de la recta de la fijación, o, en la
    primera pieza cuyo agujero no lo deja pasar, que no hay agujero (o, en malla, que la abertura no es redonda), que
    es menor que el tornillo o su desvío."""
    if u["fijacion"] is not None:
        comp = u["une"][-1]
        if u.get("sentido_contrario"):
            return f"it goes in the opposite way to fixing {u['fijacion']} of {comp}"
        if u["desvio_mm"] > recibo.DESVIO_MAX + EPS:
            return f"it is {_num(u['desvio_mm'])} mm off the line of fixing {u['fijacion']} of {comp}"
    h = next(x for x in u["agujeros"] if x["pasa"] is False)
    d = m.tornillos[u["union"]][0]
    if h["desvio_mm"] is None and h.get("abertura_no_redonda"):
        return (f"the opening of {h['pieza']} it goes through is not a round hole, and on a mesh how far off it is "
                "cannot be measured")
    if h["desvio_mm"] is None:
        return f"there is no hole in {h['pieza']} for it to go through"
    if h["desvio_mm"] <= recibo.DESVIO_MAX + EPS and h["diametro_mm"] < d - EPS:
        return f"the hole of {h['pieza']} measures Ø{_num(h['diametro_mm'])} mm and the screw Ø{_num(d)} mm"
    return f"it is {_num(h['desvio_mm'])} mm off the center of the hole of {h['pieza']}"


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, datos: dict, m: Modelo | None, medido: dict | None, *,
            completo: bool, parado: tuple | None = None) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    return {"formato": "talos-recibo/1", "orden": trabajo["orden"], "version_orden": trabajo["version_orden"],
            "veredicto": veredicto, "codigo": codigo, "mensaje": mensaje(codigo, valores),
            **({"que_si_funcionaria": que} if que else {}), "completo": completo,
            "herramientas": recibo.herramientas(recibo.BIBLIOTECAS_MALLA if m and m.motor else None),
            "umbrales": recibo.umbrales(pet.paso_grados, m.c.get("holguras", []) if m else [],
                                        (m.motor.tolerancia, m.motor.angular) if m and m.motor else None),
            "alcance": recibo.alcance(medido, len(m.piezas_malla) if m and m.motor else 0, parado,
                                      m.motor.muestreados if m and m.motor else ()),
            "datos": datos}
