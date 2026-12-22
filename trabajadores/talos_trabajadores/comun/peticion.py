"""Leer lo que recibe el trabajador (`talos-trabajo/1`, contratos/nucleo/trabajo.schema.json): la forma, las entradas
por papel con su huella y su tamaño, dentro de la carpeta base.

Lo que no tiene la forma de la orden no tiene código en el contrato: PeticionMal, y el trabajador sale sin recibo.
También una entrada anotada cuya copia no está en la carpeta de entradas: el núcleo copia cada una antes de arrancar al
trabajador (lo que no existe lo corta él, `entrada_ilegible`), así que es un fallo interno."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

FORMATO = "talos-trabajo/1"
# La carpeta `salida/` del trabajador dentro de la del trabajo, que es `contexto.ruta_detalle` del recibo
# (nucleo/README.md): una ruta de detalle que empieza por ella se encuentra desde ruta_detalle sin adivinar.
SALIDA = "salida"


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
        raise PeticionMal(f"la ruta de entrada «{ruta!s:.80}» no es relativa a la carpeta base")
    camino = base / ruta
    real, raiz = os.path.realpath(camino), os.path.realpath(base)
    if os.path.commonpath([real, raiz]) != raiz:
        raise PeticionMal(f"la entrada «{ruta:.80}» sale de la carpeta base")
    return camino


def entradas_por_papel(trabajo: dict, carpeta_base: Path, orden: str, papeles: dict) -> tuple:
    """(entradas {papel: [Entrada]}, umbrales, parámetros) de un `talos-trabajo/1` de `orden`. `papeles`: papel →
    (mínimo, máximo o None). Comprueba, por este orden, la forma (PeticionMal) y que cada entrada exista con la huella
    y el tamaño anotados (PeticionMal: falta la copia o no es la que pesó el núcleo)."""
    if not isinstance(trabajo, dict) or trabajo.get("formato") != FORMATO:
        raise PeticionMal(f"no es un {FORMATO}")
    if trabajo.get("orden") != orden:
        raise PeticionMal(f"la orden es «{trabajo.get('orden')!s:.40}» y este trabajador es el de «{orden}»")
    entradas, umbrales, parametros = trabajo.get("entradas"), trabajo.get("umbrales"), trabajo.get("parametros")
    if not isinstance(entradas, list) or not isinstance(umbrales, dict) or not isinstance(parametros, dict) \
            or not isinstance(trabajo.get("version_orden"), str):
        raise PeticionMal("faltan entradas, umbrales, parametros o version_orden, o no tienen su tipo")
    base = Path(carpeta_base)
    por_papel: dict = {p: [] for p in papeles}
    for e in entradas:
        if not isinstance(e, dict) or not {"papel", "ruta", "sha256", "bytes"} <= set(e):
            raise PeticionMal(f"entrada sin papel, ruta, sha256 o bytes: {e!r:.120}")
        if e["papel"] not in papeles:
            raise PeticionMal(f"papel desconocido «{e['papel']!s:.40}» (la orden admite {', '.join(papeles)})")
        por_papel[e["papel"]].append((e, dentro(base, e["ruta"])))
    for papel, (minimo, maximo) in papeles.items():
        n = len(por_papel[papel])
        if n < minimo or (maximo is not None and n > maximo):
            raise PeticionMal(f"{n} entradas con papel «{papel}» (se admiten de {minimo} a {maximo or 'n'})")
    for papel in papeles:
        for e, camino in por_papel[papel]:
            if not camino.is_file():
                raise PeticionMal(f"fallo interno: falta la copia de la entrada {e['ruta']!s:.80} (papel «{papel}») en "
                                  "la carpeta de entradas; el núcleo copia cada entrada antes de arrancar el "
                                  "trabajador")
            if sha256(camino) != (e["sha256"], e["bytes"]):
                raise PeticionMal(f"la copia de {e['ruta']} no tiene la huella o el tamaño anotados en la petición")
    return ({p: [Entrada(p, e["ruta"], c, e["sha256"], e["bytes"]) for e, c in filas] for p, filas in por_papel.items()},
            umbrales, parametros)
