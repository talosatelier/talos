"""`entrenable.json` (`robot_entrenable/1`): lo que hay que saber de un robot exportado para enseñarle a andar y no está en su USD.
Qué cuerpo es el tronco, hacia dónde mira, cuáles son los pies, qué juntas mueve la red, en qué orden, y cómo está de pie.

Nada de eso lo sabe TALOS, y no lo adivina: lo dice la persona en un fichero del proyecto (`talos-para-entrenar/1`), con los nombres y
el sistema de su conjunto. Lo que falte o no exista se dice todo junto. De lo demás (masas, límites, motores, altura) responde TALOS.

    {"formato": "talos-para-entrenar/1", "base": "torso", "delante": [1, 0, 0], "pies": {"izq": "pie_i", "der": "pie_d"},
     "juntas": [{"id": "cadera_i", "grupo": "pata_izq", "postura_grados": 0}, …]}

En lo que se deja: m, kg y rad; las rutas, desde el robot; las juntas, en el orden en que las da la persona. +X es delante, y la
izquierda, +Y."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import mujoco as mj
import numpy as np

from .. import __version__
from ..comun.demostracion import PeticionMala
from ..encaja.conjunto import normal, numero
from ..generar.proyecto import TOPE_JSON
from . import choques
from .robot import Forma, Robot

FORMATO, DICHO = "robot_entrenable/1", "talos-para-entrenar/1"
NOMBRE = "entrenable.json"
GRUPOS = ("pata_izq", "pata_der", "cuello", "otro")
PIES = ("izq", "der")
NIVEL_M = 0.0005                   # lo que se puede apartar del suelo un pie, de pie: más es otra postura
ARRIBA, IZQUIERDA = np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])
CAMPOS = {"formato", "base", "delante", "pies", "juntas"}
DE_JUNTA = {"id", "grupo", "postura_grados"}


@dataclass
class Dicho:
    """Lo que dice la persona. Los cuerpos, tras `cuadra`, por su nombre en el robot."""
    ruta: str
    sha256: str
    base: str
    delante: list                  # en el sistema del conjunto
    pies: dict                     # izq y der → cuerpo
    juntas: list                   # [{"id", "grupo", "postura_grados"}]

    @property
    def postura(self) -> dict:
        return {j["id"]: math.radians(j["postura_grados"]) for j in self.juntas}

    def cuadra(self, L):
        """Para si lo dicho no es de ese conjunto (simula.operacion.Lectura), con todo lo que falla."""
        piezas = {p["id"] for p in L.c["piezas"]}
        mal = [f"«{x}», que hace de {de}, no es una pieza del conjunto" for de, x in
               (("base", self.base), *((f"pie {k}", self.pies[k]) for k in PIES)) if x not in piezas]
        if not mal:
            self.base, self.pies = L.cuerpo(self.base), {k: L.cuerpo(x) for k, x in self.pies.items()}
            if len({self.base, *self.pies.values()}) < 3:
                mal.append("la base y los dos pies tienen que ser tres cuerpos distintos, y alguno va unido a otro")
        hay = {j["id"]: j for j in L.c["juntas"]}
        dichas = [j["id"] for j in self.juntas]
        mal += [f"no hay ninguna junta «{x}»" for x in dict.fromkeys(dichas) if x not in hay]
        mal += [f"la junta «{x}» está dos veces" for x in dict.fromkeys(dichas) if dichas.count(x) > 1]
        sin = [x for x in hay if x not in dichas]
        if sin:
            mal.append(f"falta{'n' * (len(sin) > 1)} en «juntas»: {', '.join(sin)}")
        for j in self.juntas:
            if j["id"] in hay:
                a, b = hay[j["id"]]["limites_grados"]
                if not a <= j["postura_grados"] <= b:
                    mal.append(f"la postura de «{j['id']}», {j['postura_grados']:g}°, se sale de sus límites ({a:g}° a {b:g}°)")
        g = np.asarray(L.c.get("gravedad", [0, 0, -1]), dtype=float)
        if np.linalg.norm(np.cross(self.delante, g)) < 1e-6 * np.linalg.norm(self.delante) * np.linalg.norm(g):
            mal.append("«delante» va hacia arriba o hacia abajo, y tiene que ir hacia donde anda")
        _para(self.ruta, mal)


def _bad_declaration(text: str) -> PeticionMala:
    """JSON and file names may hold half a character (`\\ud800`), which cannot be printed: it is said by its code."""
    return PeticionMala("declaracion_mala", text.encode("utf-8", "backslashreplace").decode("utf-8"))


def _para(ruta: str, mal: list):
    if mal:
        raise _bad_declaration(f"Con {ruta} no se puede preparar el robot para entrenar: {'; '.join(mal)}.")


def _read(folder, path: str) -> bytes | None:
    f = folder.camino(path)
    try:
        return f.read_bytes() if f is not None and f.is_file() and f.stat().st_size <= TOPE_JSON else None
    except OSError:
        return None


def _parse(path: str, data: bytes) -> tuple:
    """(what the JSON says, [each repeated key, already in words]). Integers are read as the other numbers: one of 400 digits is infinite
    and does not blow up."""
    repeated = []

    def no_repeats(pairs: list) -> dict:
        x = dict(pairs)
        where = f" en la junta «{x['id']}»" if isinstance(x.get("id"), str) else ""
        repeated.extend(f"«{k}» está dos veces{where}" for k, n in Counter(k for k, _ in pairs).items() if n > 1)
        return x
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=no_repeats, parse_int=float), repeated
    except UnicodeDecodeError:
        wrong = "no es texto UTF-8"
    except json.JSONDecodeError as e:
        wrong = f"no es JSON (línea {e.lineno}, columna {e.colno}: {e.msg})"
    except RecursionError:
        wrong = "tiene demasiados niveles, uno dentro de otro"
    raise _bad_declaration(f"Con {path} no se puede preparar el robot para entrenar: {wrong}.")


def leer(carpeta, ruta: str, copy) -> Dicho:
    """El fichero del proyecto (generar.proyecto.Carpeta), si dice todo lo que tiene que decir. It is read once and left in `copy`, with
    the other inputs: if it changes afterwards, proyecto.sin_cambios sees it."""
    if ruta.encode("utf-8", "replace").decode("utf-8") != ruta:
        raise _bad_declaration(f"The name «{ruta}» cannot be written in UTF-8: rename the file.")
    data = _read(carpeta, ruta)
    if data is None:
        raise _bad_declaration(f"No está o no se puede leer {ruta}: tiene que ser un JSON del proyecto con lo que TALOS no sabe del robot "
                               f"({', '.join(sorted(CAMPOS))}). Cómo es: trabajadores/README.md, «Export».")
    x, mal = _parse(ruta, data)
    if not isinstance(x, dict):
        _para(ruta, ["no es un objeto, { … }"])
    if x.get("formato") != DICHO:
        _para(ruta, [f"su «formato» no es {DICHO}"])
    mal += [f"no dice «{k}»" for k in ("base", "delante", "pies", "juntas") if k not in x]
    mal += [f"sobra «{k}»" for k in x if k not in CAMPOS]
    if "base" in x and not isinstance(x["base"], str):
        mal.append("«base» no es el nombre de una pieza")
    v = x.get("delante", [1, 0, 0])
    if not (isinstance(v, list) and len(v) == 3 and all(numero(a) for a in v) and any(v)):
        mal.append("«delante» no es una dirección, [x, y, z]")
    pies = x.get("pies", dict.fromkeys(PIES, ""))
    if not (isinstance(pies, dict) and set(pies) == set(PIES) and all(isinstance(p, str) for p in pies.values())):
        mal.append("«pies» no dice cuál es «izq» y cuál es «der», y nada más")
    juntas = x.get("juntas", [])
    if not isinstance(juntas, list):
        mal.append("«juntas» no es una lista")
        juntas = []
    for i, j in enumerate(juntas):
        if not (isinstance(j, dict) and isinstance(j.get("id"), str)):
            mal.append(f"la junta {i + 1} de la lista no tiene «id»")
            continue
        mal += [f"la junta «{j['id']}» no dice «{k}»" for k in ("grupo", "postura_grados") if k not in j]
        mal += [f"a la junta «{j['id']}» le sobra «{k}»" for k in j if k not in DE_JUNTA]
        if "grupo" in j and j["grupo"] not in GRUPOS:
            mal.append(f"el grupo de «{j['id']}» no es {', '.join(GRUPOS[:-1])} ni {GRUPOS[-1]}")
        if "postura_grados" in j and not numero(j["postura_grados"]):
            mal.append(f"la postura de «{j['id']}» no es un número")
    _para(ruta, mal)
    copied = copy.raiz / normal(ruta)
    copied.parent.mkdir(parents=True, exist_ok=True)
    copied.write_bytes(data)
    largest = max(abs(a) for a in v)                               # it is a direction: the squares of 1e200 do not fit
    return Dicho(normal(ruta), hashlib.sha256(data).hexdigest(), x["base"], [a / largest for a in v], pies, juntas)


# ---- de pie --------------------------------------------------------------------------------------------------------
def _puestos(r: Robot, postura: dict) -> dict:
    """{cuerpo: (giro, traslación)} con las juntas de `r` en esa `postura` (rad) y la base donde está."""
    puestos = {}
    for n, cu in r.cuerpos.items():
        R, t = np.eye(3), np.zeros(3)
        if cu.junta is not None:
            Rp, tp = puestos[cu.padre]
            m, q = np.zeros(9), np.zeros(4)
            mj.mju_axisAngle2Quat(q, cu.junta.eje, postura[cu.junta.nombre])
            mj.mju_quat2Mat(m, q)
            giro = m.reshape(3, 3)
            R, t = Rp @ giro, Rp @ (cu.junta.punto - giro @ cu.junta.punto) + tp
        puestos[n] = R, t
    return puestos


def de_pie(r: Robot, postura: dict) -> dict:
    """{cuerpo: la z (m) de lo más bajo que choca de él} en esa postura."""
    return {n: _desde(r.cuerpos[n], R, t, ARRIBA) for n, (R, t) in _puestos(r, postura).items()}


def _a_su_lado(r: Robot, dicho: Dicho):
    """+X es delante: si lo que choca del pie izquierdo no queda a +Y de lo del derecho, algo se ha dicho al revés. El origen del cuerpo no
    lo dice: es el punto de su eje, que puede ser cualquiera de esa recta."""
    puestos = _puestos(r, dicho.postura)

    def lado(n: str) -> float:                                     # a media anchura
        return (_desde(r.cuerpos[n], *puestos[n], IZQUIERDA) - _desde(r.cuerpos[n], *puestos[n], -IZQUIERDA)) / 2
    izq, der = (lado(dicho.pies[k]) for k in PIES)
    if not izq - der > NIVEL_M:
        _para(dicho.ruta, ["el pie izquierdo no queda a la izquierda del derecho: o están cambiados en «pies», o «delante» va hacia atrás"])


def _desde(cu, R, t, eje) -> float:
    """Dónde empieza, a lo largo de `eje`, lo que choca de ese cuerpo puesto con `R` y `t`: con ARRIBA, la z de lo más bajo."""
    return min((_empieza(f, eje @ R, float(eje @ t)) for f in cu.formas if f.choca), default=math.inf)


def _empieza(f: Forma, eje, t: float) -> float:
    """`eje`, visto desde el cuerpo; `t`, lo que se ha corrido el cuerpo a lo largo de él."""
    if f.malla is not None:
        return float((f.ligera.reshape(-1, 3).astype(float) @ eje).min() + t)
    m = np.zeros(9)
    mj.mju_quat2Mat(m, np.asarray(f.giro, dtype=float))
    suyo = eje @ m.reshape(3, 3)                                   # visto desde la forma
    if f.tipo == "caja":
        medio = float(np.abs(suyo) @ f.medidas)
    else:
        medio = float(np.hypot(suyo[0], suyo[1]) * f.medidas[0] + abs(suyo[2]) * f.medidas[1])
    return float(eje @ f.centro + t) - medio


def _altura(r: Robot, dicho: Dicho) -> float:
    """La del origen de la base sobre el suelo, de pie. Si en la postura que se ha dicho no lo está, para."""
    bajos = de_pie(r, dicho.postura)
    izq, der = (bajos[dicho.pies[k]] for k in PIES)
    if abs(izq - der) > NIVEL_M:
        alto = "izquierdo" if izq > der else "derecho"
        raise _bad_declaration(f"En la postura de {dicho.ruta}, con {dicho.base} derecho, el pie {alto} queda "
                               f"{abs(izq - der) * 1000:.1f} mm más alto que el otro: no está de pie. Cambia «postura_grados».")
    suelo = min(izq, der)
    n = min(bajos, key=bajos.get)
    if bajos[n] < suelo:
        raise _bad_declaration(f"En la postura de {dicho.ruta}, {n} queda {(suelo - bajos[n]) * 1000:.1f} mm por debajo de los pies: no "
                               "está de pie. Cambia «postura_grados» o mira cuáles son los pies.")
    return float(r.cuerpos[dicho.base].origen[2] - suelo)


def _se_empujan(modelo, postura: dict) -> list:
    """Los pares que se empujarían de pie (`modelo`, el de MuJoCo con la base fija)."""
    datos = mj.MjData(modelo)
    for n, q in postura.items():
        datos.qpos[modelo.joint(n).qposadr[0]] = q
    return [f"{a} y {b} se tocan en la postura de pie y se empujan ({x[0]:.2f} mm)" for (a, b), x in
            sorted(choques._tocan(modelo, datos).items())]


def componer(o, r: Robot, dicho: Dicho, rutas: dict, modelo, cargas: str) -> dict:
    """`o`: proyecto.Origen; `r`: el robot suelto; `rutas`: cuerpo o junta → su prim, desde el robot; `modelo`: el de MuJoCo; `cargas`: la
    frase de las cargas de exportado.json."""
    _a_su_lado(r, dicho)
    de = {cu.junta.nombre: cu.junta for cu in r.cuerpos.values() if cu.junta is not None}
    motor = {j["id"]: o.L.fichas[j["actuador"]]["nombre"] for j in o.L.c["juntas"]}
    voltios = sorted({b["tension_v"] for b in o.L.bloqueos.values()})
    x = {"formato": FORMATO, "usd": "robot.usdc", "masa_kg": float(sum(cu.inercia[0] for cu in r.cuerpos.values())),
         "base": {"cuerpo": rutas["cuerpos"][dicho.base], "libre": True, "altura_inicial_m": _altura(r, dicho)},
         "juntas": [{"nombre": j["id"], "prim": rutas["juntas"][j["id"]], "motor": motor[j["id"]],
                     "limite_rad": [float(a) for a in de[j["id"]].limites], "postura_rad": math.radians(j["postura_grados"]),
                     "grupo": j["grupo"]} for j in dicho.juntas],
         "pies": {k: rutas["cuerpos"][dicho.pies[k]] for k in PIES}}
    if len(voltios) == 1:                                          # con dos motores a tensiones distintas no hay una del robot
        x["alimentacion"] = {"nominal_V": voltios[0], "origen": "la tensión con que «Se sostiene» eligió el par de bloqueo"}
    x["origen"] = {"herramienta": "talos_trabajadores.exportar", "version": __version__, "supuestos": [
        f"la base, hacia dónde mira, los pies, la postura y el orden y el grupo de las juntas: lo dice {dicho.ruta} (sha256 {dicho.sha256})",
        cargas, "masas, motores y lo que no cubre: lo de exportado.json, en esta misma carpeta",
        *_se_empujan(modelo, dicho.postura)]}
    return x


def guardar(carpeta: Path, x: dict):
    (carpeta / NOMBRE).write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n", encoding="utf-8")
