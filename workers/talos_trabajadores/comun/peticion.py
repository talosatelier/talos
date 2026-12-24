"""Leer lo que recibe el trabajador (`talos-job/1`, contracts/core/job.schema.json): la forma, las entradas
por papel con su huella y su tamaño, dentro de la carpeta base.

Lo que no tiene la forma de la orden no tiene código en el contrato: PeticionMal, y el trabajador sale sin recibo.
También una entrada anotada cuya copia no está en la carpeta de entradas: el núcleo copia cada una antes de arrancar al
trabajador (lo que no existe lo corta él, `unreadable_input`), así que es un fallo interno."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

FORMATO = "talos-job/1"
# La carpeta `output/` del trabajador dentro de la del trabajo, que es `context.detail_path` del recibo
# (core/README.md): una ruta de detalle que empieza por ella se encuentra desde detail_path sin adivinar.
SALIDA = "output"


class PeticionMal(ValueError):
    """La petición no tiene la forma de la orden: no hay código del contrato para decirlo."""


@dataclass
class Entrada:
    papel: str
    ruta: str              # relativa a la carpeta base, tal cual llega
    camino: Path           # en el disco
    sha256: str = ""
    bytes: int = 0


def sha256(camino: Path) -> tuple:
    """(huella sha256, bytes) del fichero."""
    h, n = hashlib.sha256(), 0
    with open(camino, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
            n += len(trozo)
    return h.hexdigest(), n


def dentro(base: Path, ruta: str) -> Path:
    """La ruta dentro de la carpeta base (D-023: ni absoluta, ni `..`, ni un enlace que salga). Si no, PeticionMal."""
    if not isinstance(ruta, str) or not ruta or ruta.startswith(("/", "~")) or "\\" in ruta \
            or ".." in Path(ruta).parts:
        raise PeticionMal(f"the input path “{ruta!s:.80}” is not relative to the base folder")
    camino = base / ruta
    real, raiz = os.path.realpath(camino), os.path.realpath(base)
    if os.path.commonpath([real, raiz]) != raiz:
        raise PeticionMal(f"the input “{ruta:.80}” is outside the base folder")
    return camino


def entradas_por_papel(trabajo: dict, carpeta_base: Path, orden: str, papeles: dict) -> tuple:
    """(entradas {papel: [Entrada]}, umbrales, parámetros) de un `talos-job/1` de `orden`. `papeles`: papel →
    (mínimo, máximo o None). Comprueba, por este orden, la forma (PeticionMal) y que cada entrada exista con la huella
    y el tamaño anotados (PeticionMal: falta la copia o no es la que pesó el núcleo)."""
    if not isinstance(trabajo, dict) or trabajo.get("format") != FORMATO:
        raise PeticionMal(f"it is not a {FORMATO}")
    if trabajo.get("command") != orden:
        raise PeticionMal(f"the command is “{trabajo.get('command')!s:.40}” and this worker is the one for “{orden}”")
    entradas, umbrales, parametros = trabajo.get("inputs"), trabajo.get("thresholds"), trabajo.get("parameters")
    if not isinstance(entradas, list) or not isinstance(umbrales, dict) or not isinstance(parametros, dict) \
            or not isinstance(trabajo.get("command_version"), str):
        raise PeticionMal("inputs, thresholds, parameters or command_version is missing, or does not have its type")
    base = Path(carpeta_base)
    por_papel: dict = {p: [] for p in papeles}
    for e in entradas:
        if not isinstance(e, dict) or not {"role", "path", "sha256", "bytes"} <= set(e):
            raise PeticionMal(f"input without role, path, sha256 or bytes: {e!r:.120}")
        if e["role"] not in papeles:
            raise PeticionMal(f"unknown role “{e['role']!s:.40}” (the command takes {', '.join(papeles)})")
        por_papel[e["role"]].append((e, dentro(base, e["path"])))
    for papel, (minimo, maximo) in papeles.items():
        n = len(por_papel[papel])
        if n < minimo or (maximo is not None and n > maximo):
            raise PeticionMal(f"{n} inputs with role “{papel}” (from {minimo} to {maximo or 'n'} are allowed)")
    for papel in papeles:
        for e, camino in por_papel[papel]:
            if not camino.is_file():
                raise PeticionMal(f"internal failure: the copy of the input {e['path']!s:.80} (role “{papel}”) is "
                                  "missing from the input folder; the core copies every input before it starts the "
                                  "worker")
            if sha256(camino) != (e["sha256"], e["bytes"]):
                raise PeticionMal(f"the copy of {e['path']} does not have the fingerprint or the size written in the "
                                  "request")
    return ({p: [Entrada(p, e["path"], c, e["sha256"], e["bytes"]) for e, c in filas] for p, filas in por_papel.items()},
            umbrales, parametros)
