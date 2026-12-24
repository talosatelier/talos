"""De dónde sale lo que se exporta: el último recibo de `simulate` del conjunto con todas sus entradas como hoy (el mismo
criterio que `generar`), y el modelo rehecho con ellas por el camino de `simulate`. Si no salen los mismos bytes que pesó el
recibo (`datos.mjcf.sha256`), no se exporta: el recibo sería de otro modelo."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..comun.demostracion import Fallo
from ..comun.peticion import PeticionMal
from ..encaja.conjunto import normal, numero
from ..generar import proyecto as PR
from ..simula import modelo as MO
from ..simula import operacion as SO
from ..simula import peticion
from ..simula.codigos import Parada, mensaje

SIMULA = PR.ROTULO["simulate"]
PAPELES = ("assembly", "solid", "datasheet", "measure_receipt")
TEXTOS = ("command_version", "verdict", "code", "message")        # lo del recibo que se copia a export.json
PARA = "the masses and the joints come from it"


@dataclass
class Origen:
    ruta: str                      # la del conjunto
    ruta_recibo: str
    huella_recibo: str
    recibo: dict
    S: object                      # comun.solido
    G: object                      # encaja.geometria
    L: SO.Lectura
    masas: list                    # con las cargas del conjunto
    xml: str                       # model.xml, byte a byte
    solidos: dict                  # ruta normalizada → comun.peticion.Entrada de cada STEP
    sha256: str                    # del conjunto


def copiar(carpeta: PR.Carpeta, conjunto: str, destino: Path) -> PR.Carpeta:
    """El recibo del que sale lo exportado y todas sus entradas, leídos una vez y copiados a `destino`. De esa copia sale todo
    (`reunir` mira que cada una sea la del recibo): lo que cambie luego en el proyecto no se mezcla."""
    ruta, _ = PR.leer_conjunto(carpeta, conjunto)
    ruta_recibo, r = PR._simula(carpeta, carpeta.recibos(), ruta, PARA)
    for x in (ruta_recibo, *(e["path"] for e in PR.entradas(r) if isinstance(e.get("path"), str))):
        try:
            datos = carpeta.camino(x).read_bytes()
        except (AttributeError, FileNotFoundError):                 # ya no está, o ahora es un enlace que sale del proyecto
            raise _ha_cambiado(x) from None
        (destino / x).parent.mkdir(parents=True, exist_ok=True)
        (destino / x).write_bytes(datos)
    return PR.Carpeta(destino)


def sin_cambios(carpeta: PR.Carpeta, copia: PR.Carpeta, declared: str | None = None):
    """Para si algo de lo copiado ya no es lo que hay en el proyecto. `declared`: the file entrenable.leer copied, which does not come
    from `simulate`."""
    hoy = PR.Carpeta(carpeta.raiz)                                  # otra: `carpeta` guarda las huellas de cuando miró
    for f in sorted(copia.raiz.rglob("*")):
        ruta = str(f.relative_to(copia.raiz))
        if f.is_file() and hoy.huella(ruta) != copia.huella(ruta):
            raise _ha_cambiado(ruta, "" if ruta == declared else f"run “{SIMULA}” again and ")


def _ha_cambiado(ruta: str, first: str = f"run “{SIMULA}” again and ") -> Fallo:
    return Fallo("outdated_loads", f"{ruta} changed during the export: {first}export again.")


def dependencias() -> tuple:
    """(comun.solido, encaja.geometria), con mujoco ya cargado, o Fallo si falta algo."""
    try:
        return SO._dependencias()
    except SO.SinDependencia as e:
        raise Fallo("no_program", f"Cannot export: {e}.") from None


def con_giro(L: SO.Lectura):
    """Para si una junta no puede girar. `simulate` la admite; MuJoCo lee dos límites iguales como que no los tiene."""
    for j in L.c["joints"]:
        a, b = j["limits_deg"]
        if not a < b:
            raise Fallo("joint_without_rotation", f"Joint {j['id']} cannot turn: its limits are {a:g}° and {b:g}°. MuJoCo reads "
                                          "that as “no limits”, and it would spin all the way round. Give it some "
                                          "travel or, if it is meant to be fixed, use a connection instead of the joint.")


def reunir(carpeta: PR.Carpeta, conjunto: str) -> Origen:
    ruta, _ = PR.leer_conjunto(carpeta, conjunto)
    ruta_recibo, r = PR._simula(carpeta, carpeta.recibos(), ruta, PARA)
    malo = Fallo("bad_receipt", f"The receipt of “{SIMULA}” cannot be understood: run it again.")
    try:
        tension = (r.get("thresholds") or {}).get("voltage_v") or {}
        parametros = {"voltage_v": tension["value"]} if tension.get("origin") == "request" else {}
        huella_xml = (r["data"].get("mjcf") or {}).get("sha256")
    except (AttributeError, KeyError):                              # retocado a mano: lo que era un objeto ya no lo es
        raise malo from None
    if not all(isinstance(r.get(k), str) for k in TEXTOS):
        raise malo
    trabajo = {"format": "talos-job/1", "command": "simulate", "command_version": "export", "thresholds": {},
               "parameters": parametros,
               "inputs": [{k: e.get(k) for k in ("role", "path", "sha256", "bytes")} for e in PR.entradas(r)
                            if e.get("role") in PAPELES]}
    S, G = dependencias()
    try:
        pet = peticion.leer(trabajo, carpeta.raiz)
        L = SO._leer(S, G, pet)
        masas = SO._masas(L)
        con_giro(L)
    except PeticionMal:
        raise malo from None
    except Parada as p:
        raise Fallo("model_mismatch", f"Run today, “{SIMULA}” no longer gives the same "
                                        f"result: {mensaje(p.codigo, p.valores)} Run it again.") from None
    for datos, medida in L.medidas.values():                        # `simulate` no le pide el volumen, y el juez sí
        if not numero(datos.get("volume_mm3")):
            raise Fallo("bad_receipt", f"{medida} does not give the volume of its part: run "
                                       f"“{PR.ROTULO['measure']}” again, and then “{SIMULA}”.")
    xml = MO.mjcf(L.c["name"], L.cuerpos, masas, L.c.get("gravity", [0, 0, -1]),
                  {j: b["torque"] for j, b in L.bloqueos.items()})
    if hashlib.sha256(xml.encode("utf-8")).hexdigest() != huella_xml:
        raise Fallo("model_mismatch", f"The model that comes out today is not the one in the receipt of “{SIMULA}”, even though "
                                        "its files are the same (it is probably from another version of TALOS): run it again.")
    return Origen(ruta, ruta_recibo, carpeta.huella(ruta_recibo)[0], r, S, G, L, masas, xml, {normal(e.ruta): e for e in pet.solidos},
                  pet.conjunto.sha256)
