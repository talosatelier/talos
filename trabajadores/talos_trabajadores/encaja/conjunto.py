"""Leer y validar el conjunto (`talos-conjunto/1`, contratos/conjunto.schema.json) sin OCCT.

El paquete no lleva jsonschema ni lee el repo: la forma se comprueba a mano, campo a campo y con los mismos nombres que
el esquema (como hace `comun.ficha.leer_ficha`), y después lo que el esquema no puede mirar: identificadores únicos
entre piezas, componentes, uniones, juntas, holguras y pasos; que toda referencia apunte a algo que existe; que el
actuador sea un componente; padre ≠ hijo; vectores no nulos; la designación del tornillo («M2x8»). Todo lo que no vale
para con `conjunto_invalido` y un motivo llano. Lo que necesita la ficha (la fijación existe en la del componente
donde rosca, el actuador lo es según su ficha, cada junta separa algo) va en `con_fichas`."""

from __future__ import annotations

import json
import math
import posixpath
import re
from pathlib import Path

from ..comun.codigos import Parada

FORMATO = "talos-conjunto/1"
ID = re.compile(r"^[a-z][a-z0-9_]*$")
RUTA = re.compile(r"^(?!/)(?!~)(?![A-Za-z][A-Za-z0-9+.-]*:)(?!.*\\)(?!(?:.*/)?\.\.(?:/|$)).+$")
DESIGNACION = re.compile(r"^M(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)$")
ROSCA_EN = ("plastico", "metal", "inserto", "tuerca")
CABEZAS = ("cilindrica", "alomada", "avellanada")
LADOS = ("padre", "hijo")          # junta.actuador_cuerpo_en: con qué lado va el cuerpo del actuador (de serie, padre)
ORIGENES = ("proyecto", "cabecera_gcode", "regla_de_ale", "fuente", "medido", "propuesta", "peticion", "derivado",
            "decision_herramienta")
CLAVES = {
    "raiz": ({"formato", "nombre", "piezas"},
             {"formato", "nombre", "nota", "base", "gravedad", "piezas", "componentes", "uniones", "juntas", "holguras",
              "montaje", "cargas"}),
    "pieza": ({"id", "solido", "colocacion"}, {"id", "solido", "colocacion"}),
    "componente": ({"id", "ficha", "colocacion"}, {"id", "ficha", "colocacion"}),
    "colocacion": ({"posicion_mm"}, {"posicion_mm", "giro"}),
    "giro": ({"eje", "grados"}, {"eje", "grados"}),
    "union": ({"id", "tipo", "une", "tornillo", "posicion_mm", "eje"},
              {"id", "tipo", "une", "fijacion", "tornillo", "posicion_mm", "eje"}),
    "tornillo": ({"designacion", "rosca_en"}, {"designacion", "cabeza", "rosca_en", "masa_g"}),
    "junta": ({"id", "tipo", "padre", "hijo", "eje", "limites_grados"},
              {"id", "tipo", "padre", "hijo", "eje", "limites_grados", "actuador", "actuador_cuerpo_en", "origen"}),
    "eje": ({"punto_mm", "direccion"}, {"punto_mm", "direccion"}),
    "holgura": ({"nombre", "entre", "minimo_mm", "origen"},
                {"nombre", "entre", "minimo_mm", "origen", "detalle_origen"}),
    "paso": ({"paso", "mueve", "direccion", "recorrido_mm"}, {"paso", "mueve", "direccion", "recorrido_mm"}),
    "carga": ({"id", "masa_g", "en", "posicion_mm"}, {"id", "masa_g", "en", "posicion_mm"}),
}


def lados(j: dict) -> tuple:
    """(cuerpo con el que va el cuerpo del actuador de la junta, cuerpo con el que van su salida y su apoyo)."""
    if j.get("actuador_cuerpo_en", "padre") == "hijo":
        return j["hijo"], j["padre"]
    return j["padre"], j["hijo"]


def mal(motivo: str) -> Parada:
    return Parada("conjunto_invalido", motivo=motivo)


def numero(x) -> bool:
    try:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    except OverflowError:                                          # an integer of more than 308 digits: JSON allows them
        return False


def es_vec3(v) -> bool:
    return isinstance(v, list) and len(v) == 3 and all(numero(x) for x in v)


def normal(ruta: str) -> str:
    return posixpath.normpath(ruta)


def designacion(texto: str) -> tuple | None:
    """(diámetro, largo bajo cabeza) en mm de «M2x8», o None si no es métrica por largo con los dos > 0."""
    m = DESIGNACION.match(texto.strip()) if isinstance(texto, str) else None
    if not m:
        return None
    d, largo = (float(g.replace(",", ".")) for g in m.groups())
    return (d, largo) if d > 0 and largo > 0 else None


def leer(camino: Path) -> dict:
    """El conjunto del fichero, o Parada conjunto_invalido si no se lee como JSON."""
    try:
        return json.loads(Path(camino).read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        raise mal("no es texto UTF-8") from None
    except json.JSONDecodeError as e:
        raise mal(f"no es JSON (línea {e.lineno}, columna {e.colno}: {e.msg})") from None


# ------------------------------------------------------------------------------------------------------------------
# Forma
# ------------------------------------------------------------------------------------------------------------------
def _objeto(o, clase: str, donde: str):
    if not isinstance(o, dict):
        raise mal(f"{donde} no es un objeto")
    obligatorias, admitidas = CLAVES[clase]
    faltan = sorted(obligatorias - set(o))
    if faltan:
        raise mal(f"a {donde} le falta {', '.join(faltan)}")
    sobran = sorted(set(o) - admitidas)
    if sobran:
        raise mal(f"{donde} trae {', '.join(sobran)}, que el esquema no admite")


def _id(v, donde: str):
    if not (isinstance(v, str) and ID.match(v)):
        raise mal(f"{donde} «{v!s:.40}» no es un identificador (minúsculas, cifras y _, empezando por letra)")


def _vec(v, donde: str, no_nulo: bool = False):
    if not es_vec3(v):
        raise mal(f"{donde} no son tres números")
    if no_nulo and not any(v):
        raise mal(f"{donde} es un vector nulo")


def _lista(o: dict, clave: str, donde: str) -> list:
    v = o.get(clave, [])
    if not isinstance(v, list):
        raise mal(f"{donde}{clave} no es una lista")
    return v


def _colocacion(col, donde: str):
    _objeto(col, "colocacion", donde)
    _vec(col["posicion_mm"], f"{donde}.posicion_mm")
    if "giro" in col:
        _objeto(col["giro"], "giro", f"{donde}.giro")
        _vec(col["giro"]["eje"], f"{donde}.giro.eje", no_nulo=True)
        if not numero(col["giro"]["grados"]):
            raise mal(f"{donde}.giro.grados no es un número")


def _ruta(v, donde: str):
    if not (isinstance(v, str) and RUTA.match(v)):
        raise mal(f"{donde} «{v!s:.80}» no es una ruta relativa a la carpeta base")


def _forma(c) -> None:
    if not isinstance(c, dict) or c.get("formato") != FORMATO:
        formato = c.get("formato") if isinstance(c, dict) else None
        raise mal(f"no es un {FORMATO} (formato «{formato!s:.40}»)")
    _objeto(c, "raiz", "el conjunto")
    if not (isinstance(c["nombre"], str) and c["nombre"]):
        raise mal("nombre no es un texto")
    for clave in ("base",):
        if clave in c:
            _id(c[clave], clave)
    if "gravedad" in c:
        _vec(c["gravedad"], "gravedad")
    for i, p in enumerate(_lista(c, "piezas", "")):
        d = f"piezas[{i}]"
        _objeto(p, "pieza", d)
        _id(p["id"], f"{d}.id")
        _ruta(p["solido"], f"{d}.solido")
        _colocacion(p["colocacion"], f"{d}.colocacion")
    for i, p in enumerate(_lista(c, "componentes", "")):
        d = f"componentes[{i}]"
        _objeto(p, "componente", d)
        _id(p["id"], f"{d}.id")
        _ruta(p["ficha"], f"{d}.ficha")
        _colocacion(p["colocacion"], f"{d}.colocacion")
    for i, u in enumerate(_lista(c, "uniones", "")):
        d = f"la unión {u.get('id', i) if isinstance(u, dict) else i}"
        _objeto(u, "union", d)
        _id(u["id"], f"{d}: id")
        if u["tipo"] != "tornillo":
            raise mal(f"{d}: tipo «{u['tipo']!s:.40}» no es tornillo")
        une = u["une"]
        if not (isinstance(une, list) and len(une) >= 2):
            raise mal(f"{d}: une no es una lista de dos o más cuerpos")
        for x in une:
            _id(x, f"{d}: une")
        if "fijacion" in u:
            _id(u["fijacion"], f"{d}: fijacion")
        _objeto(u["tornillo"], "tornillo", f"{d}: tornillo")
        t = u["tornillo"]
        if not (isinstance(t["designacion"], str) and t["designacion"]):
            raise mal(f"{d}: la designación del tornillo no es un texto")
        if "cabeza" in t and t["cabeza"] not in CABEZAS:
            raise mal(f"{d}: la cabeza del tornillo «{t['cabeza']!s:.40}» no es {', '.join(CABEZAS)}")
        if t["rosca_en"] not in ROSCA_EN:
            raise mal(f"{d}: rosca_en «{t['rosca_en']!s:.40}» no es {', '.join(ROSCA_EN)}")
        if "masa_g" in t and not (numero(t["masa_g"]) and t["masa_g"] > 0):
            raise mal(f"{d}: la masa del tornillo no es un número > 0")
        _vec(u["posicion_mm"], f"{d}: posicion_mm")
        _vec(u["eje"], f"{d}: eje", no_nulo=True)
    for i, j in enumerate(_lista(c, "juntas", "")):
        d = f"la junta {j.get('id', i) if isinstance(j, dict) else i}"
        _objeto(j, "junta", d)
        _id(j["id"], f"{d}: id")
        if j["tipo"] != "giro":
            raise mal(f"{d}: tipo «{j['tipo']!s:.40}» no es giro")
        for k in ("padre", "hijo") + (("actuador",) if "actuador" in j else ()):
            _id(j[k], f"{d}: {k}")
        _objeto(j["eje"], "eje", f"{d}: eje")
        _vec(j["eje"]["punto_mm"], f"{d}: eje.punto_mm")
        _vec(j["eje"]["direccion"], f"{d}: eje.direccion", no_nulo=True)
        lim = j["limites_grados"]
        if not (isinstance(lim, list) and len(lim) == 2 and all(numero(x) for x in lim)):
            raise mal(f"{d}: limites_grados no son dos números")
        if not (-360 <= lim[0] and lim[1] <= 360):
            raise mal(f"{d}: limites_grados [{lim[0]:g}, {lim[1]:g}] pasan de una vuelta (entre -360° y 360°)")
        if not lim[0] <= 0 <= lim[1]:
            raise mal(f"{d}: limites_grados [{lim[0]:g}, {lim[1]:g}] no contienen el cero (el conjunto se describe "
                      "con las juntas a cero)")
        if "origen" in j and not isinstance(j["origen"], str):
            raise mal(f"{d}: origen no es un texto")
        if "actuador_cuerpo_en" in j and j["actuador_cuerpo_en"] not in LADOS:
            raise mal(f"{d}: actuador_cuerpo_en «{j['actuador_cuerpo_en']!s:.40}» no es {' ni '.join(LADOS)}")
        if "actuador_cuerpo_en" in j and "actuador" not in j:
            raise mal(f"{d}: lleva actuador_cuerpo_en y no tiene actuador: el campo dice con qué lado va el cuerpo "
                      "del actuador de la junta; sin actuador no significa nada (quítalo o nombra el actuador)")
    for i, h in enumerate(_lista(c, "holguras", "")):
        d = f"la holgura {h.get('nombre', i) if isinstance(h, dict) else i}"
        _objeto(h, "holgura", d)
        _id(h["nombre"], f"{d}: nombre")
        if not (isinstance(h["entre"], list) and len(h["entre"]) == 2):
            raise mal(f"{d}: entre no son dos cuerpos")
        for x in h["entre"]:
            _id(x, f"{d}: entre")
        if not (numero(h["minimo_mm"]) and h["minimo_mm"] >= 0):
            raise mal(f"{d}: minimo_mm no es un número ≥ 0")
        if h["origen"] not in ORIGENES:
            raise mal(f"{d}: origen «{h['origen']!s:.40}» no es de la lista del esquema")
    for i, p in enumerate(_lista(c, "montaje", "")):
        d = f"el paso {p.get('paso', i) if isinstance(p, dict) else i}"
        _objeto(p, "paso", d)
        _id(p["paso"], f"{d}: paso")
        if not (isinstance(p["mueve"], list) and p["mueve"]):
            raise mal(f"{d}: mueve no es una lista con algo")
        for x in p["mueve"]:
            _id(x, f"{d}: mueve")
        _vec(p["direccion"], f"{d}: direccion", no_nulo=True)
        if not (numero(p["recorrido_mm"]) and p["recorrido_mm"] > 0):
            raise mal(f"{d}: recorrido_mm no es un número > 0")
    for i, k in enumerate(_lista(c, "cargas", "")):
        d = f"la carga {k.get('id', i) if isinstance(k, dict) else i}"
        _objeto(k, "carga", d)
        _id(k["id"], f"{d}: id")
        _id(k["en"], f"{d}: en")
        if not (numero(k["masa_g"]) and k["masa_g"] > 0):
            raise mal(f"{d}: masa_g no es un número > 0")
        _vec(k["posicion_mm"], f"{d}: posicion_mm")


# ------------------------------------------------------------------------------------------------------------------
# Coherencia
# ------------------------------------------------------------------------------------------------------------------
def validar(c) -> None:
    """La forma y la coherencia interna del conjunto; si algo no vale, Parada conjunto_invalido."""
    _forma(c)
    vistos: dict = {}
    for clase, lista, clave in (("pieza", "piezas", "id"), ("componente", "componentes", "id"),
                                ("unión", "uniones", "id"), ("junta", "juntas", "id"),
                                ("holgura", "holguras", "nombre"), ("paso", "montaje", "paso")):
        for o in c.get(lista, []):
            ident = o[clave]
            if ident in vistos:
                raise mal(f"el identificador {ident} está repetido ({vistos[ident]} y {clase})")
            vistos[ident] = clase
    piezas = {p["id"] for p in c["piezas"]}
    componentes = {p["id"] for p in c.get("componentes", [])}
    cuerpos = piezas | componentes
    uniones = {u["id"]: u for u in c.get("uniones", [])}

    def cuerpo(x, donde):
        if x not in cuerpos:
            raise mal(f"{donde} nombra {x}, que no es ninguna pieza ni componente del conjunto")
    if "base" in c:
        cuerpo(c["base"], "la base")
    for u in uniones.values():
        for x in u["une"]:
            cuerpo(x, f"la unión {u['id']}")
        if len(set(u["une"])) != len(u["une"]):
            raise mal(f"la unión {u['id']} nombra dos veces el mismo cuerpo")
        if designacion(u["tornillo"]["designacion"]) is None:
            raise mal(f"la designación «{u['tornillo']['designacion']:.40}» de la unión {u['id']} no es métrica por "
                      "largo bajo cabeza (p. ej. M2x8)")
        if "fijacion" in u and u["une"][-1] not in componentes:
            raise mal(f"la unión {u['id']} rosca en la fijación {u['fijacion']}, pero el último cuerpo que atraviesa, "
                      f"{u['une'][-1]}, no es un componente")
    actuadores: dict = {}
    for j in c.get("juntas", []):
        cuerpo(j["padre"], f"la junta {j['id']}")
        cuerpo(j["hijo"], f"la junta {j['id']}")
        if j["padre"] == j["hijo"]:
            raise mal(f"la junta {j['id']} une {j['padre']} con él mismo")
        if "actuador" in j:
            a = j["actuador"]
            if a not in componentes:
                raise mal(f"el actuador {a} de la junta {j['id']} no es un componente del conjunto")
            if a in (j["padre"], j["hijo"]):
                raise mal(f"el actuador {a} de la junta {j['id']} es también su padre o su hijo: su cuerpo va con un "
                          "lado de la junta (`actuador_cuerpo_en`) y su salida con el otro")
            if a in actuadores:
                raise mal(f"el componente {a} mueve dos juntas ({actuadores[a]} y {j['id']})")
            actuadores[a] = j["id"]
    for h in c.get("holguras", []):
        for x in h["entre"]:
            cuerpo(x, f"la holgura {h['nombre']}")
        if h["entre"][0] == h["entre"][1]:
            raise mal(f"la holgura {h['nombre']} es entre {h['entre'][0]} y él mismo")
    en_paso: dict = {}
    for p in c.get("montaje", []):
        for x in p["mueve"]:
            if x not in cuerpos and x not in uniones:
                raise mal(f"el paso {p['paso']} mueve {x}, que no es ninguna pieza, componente ni unión del conjunto")
            if x == c.get("base"):
                raise mal(f"el paso {p['paso']} mueve la base, {x}, que queda fija")
            if x in en_paso:
                raise mal(f"{x} entra en dos pasos de montaje ({en_paso[x]} y {p['paso']})")
            en_paso[x] = p["paso"]
    for k in c.get("cargas", []):
        cuerpo(k["en"], f"la carga {k['id']}")


def referencias(c: dict, solidos: dict, fichas: dict) -> None:
    """Toda ruta que nombra el conjunto ha llegado como entrada con su papel: los STEP de las piezas en `solidos` y las
    fichas en `fichas` ({ruta normalizada: entrada}); si no, Parada referencia_sin_entrada."""
    for p in c["piezas"]:
        if normal(p["solido"]) not in solidos:
            raise Parada("referencia_sin_entrada", ruta=p["solido"])
    for p in c.get("componentes", []):
        if normal(p["ficha"]) not in fichas:
            raise Parada("referencia_sin_entrada", ruta=p["ficha"])
