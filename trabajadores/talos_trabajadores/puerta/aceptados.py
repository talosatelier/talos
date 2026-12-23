"""El fichero de aceptados en disco: leerlo (que no exista = ningún aceptado; roto o a medias = Error, nunca «sin
aceptados») y añadir o sustituir una entrada de uno en uno (cerrojo de fichero + escritura atómica)."""

from __future__ import annotations

import fcntl
import json
from pathlib import Path

from .comun import Error, escribir_atomico

FORMATO_ACEPTADOS = "gcode_fino.aceptados 1"


def leer_aceptados(ruta: Path | None, nombre: str | None = None) -> list:
    """Fichero que no existe = ningún aceptado. Existe pero no se lee, está a medias o una entrada no vale = Error
    (rc 2), nunca «sin aceptados». `nombre`: cómo se nombra el fichero en los mensajes (si falta, la ruta tal cual)."""
    if ruta is None or not Path(ruta).exists():
        return []
    nombre = str(ruta) if nombre is None else nombre
    try:
        d = json.loads(Path(ruta).read_text())
    except (OSError, ValueError) as e:
        que = e.strerror if isinstance(e, OSError) and e.strerror else e
        raise Error(f"file of accepted findings {nombre} damaged or incomplete ({type(e).__name__}: {que})") from e
    if not isinstance(d, dict) or d.get("formato") != FORMATO_ACEPTADOS or not isinstance(d.get("aceptados"), list):
        raise Error(f"file of accepted findings {nombre} damaged: {{\"formato\": \"{FORMATO_ACEPTADOS}\", "
                    f"\"aceptados\": [...]}} expected")
    for e in d["aceptados"]:
        if not (isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("motivo"), str)
                and e["motivo"].strip() and isinstance(e.get("fecha"), str) and isinstance(e.get("huella"), dict)
                and e["huella"].get("geometria") and e["huella"].get("proceso")):
            raise Error(f"file of accepted findings {nombre} damaged: entry without id, motivo, fecha or huella: "
                        f"{e!r:.120}")
    return d["aceptados"]


def anadir_aceptado(ruta: Path, entrada: dict, nombre: str | None = None) -> list:
    """Añade `entrada` al fichero (sustituye la de su mismo id). Leer–modificar–escribir de uno en uno con un cerrojo
    en «ruta.lock»; escritura atómica. → las entradas que había con ese id (vacía si es nueva)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta.with_name(ruta.name + ".lock"), "a") as cerrojo:
        fcntl.flock(cerrojo, fcntl.LOCK_EX)
        lst = leer_aceptados(ruta, nombre)
        previo = [e for e in lst if e["id"] == entrada["id"]]
        lst = [e for e in lst if e["id"] != entrada["id"]]
        lst.append(entrada)
        escribir_atomico(ruta, json.dumps({"formato": FORMATO_ACEPTADOS, "aceptados": lst}, indent=1,
                                          ensure_ascii=False))
    return previo
