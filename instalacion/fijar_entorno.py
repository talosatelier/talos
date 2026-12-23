#!/usr/bin/env python3
"""Escribe `instalacion/entorno.json` (`talos-entorno/1`): el Python y las ruedas que baja `talos preparar`, cada uno con
su dirección, sus bytes y su sha256. Se corre a mano al cambiar `trabajadores/requirements.lock` (pide red: PyPI).

    .venv/bin/python instalacion/fijar_entorno.py [--ocupa-mb N]

Las versiones son las de requirements.lock; de cada paquete, la rueda que elegiría pip para CPython 3.10 en Linux x86_64
con glibc 2.31 (la que pide cadquery-ocp). `scripts/pruebas/test_instalacion.py` falla si los dos ficheros no casan.
`--ocupa-mb`: lo que ocupa montado (`du -sm` de `<datos>/python/<id>`); sin él, se queda el que había."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import parse_wheel_filename

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "instalacion" / "entorno.json"
GLIBC = (2, 31)
# CPython 3.10 (D-017) de python-build-standalone: es la última publicación suya con 3.10 (9-10-2026). Huella: la que da
# GitHub para el fichero.
PYTHON = {
    "nombre": "cpython", "version": "3.10.22",
    "fichero": "cpython-3.10.22+20261009-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
    "url": "https://github.com/astral-sh/python-build-standalone/releases/download/20261009/"
           "cpython-3.10.22%2B20261009-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
    "bytes": 29319438, "sha256": "caa66b308e10f35b8114054df7d927903f971f631cfa3237b84c40d5d5f35549",
}


def etiquetas() -> dict:
    """{etiqueta: orden de preferencia} de un CPython 3.10 con esa glibc."""
    viejas = {17: "manylinux2014_x86_64", 12: "manylinux2010_x86_64", 5: "manylinux1_x86_64"}
    plataformas = []
    for m in range(GLIBC[1], 4, -1):
        plataformas.append(f"manylinux_2_{m}_x86_64")
        if m in viejas:
            plataformas.append(viejas[m])
    plataformas.append("linux_x86_64")
    todas = [*cpython_tags((3, 10), ["cp310"], plataformas), *compatible_tags((3, 10), "cp310", plataformas)]
    return {t: i for i, t in reversed(list(enumerate(todas)))}


def rueda(nombre: str, version: str, orden: dict) -> dict:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{nombre}/{version}/json", timeout=30) as r:
        ficheros = json.load(r)["urls"]
    valen = []
    for f in ficheros:
        if f["packagetype"] == "bdist_wheel" and not f["yanked"]:
            mejor = min((orden[t] for t in parse_wheel_filename(f["filename"])[3] if t in orden), default=None)
            if mejor is not None:
                valen.append((mejor, f["filename"], f))
    if not valen:
        sys.exit(f"{nombre} {version}: there is no wheel for CPython 3.10 on Linux x86_64 with glibc {GLIBC[0]}.{GLIBC[1]}")
    f = min(valen)[2]
    return {"nombre": nombre, "version": version, "fichero": f["filename"], "url": f["url"], "bytes": f["size"],
            "sha256": f["digests"]["sha256"]}


def fijadas(texto: str) -> list[tuple[str, str]]:
    """Los (nombre, versión) de un requirements.lock de uv."""
    return re.findall(r"^([a-z0-9][a-z0-9.-]*)==(\S+)$", texto, re.MULTILINE)


def main() -> None:
    p = argparse.ArgumentParser(description="Pins the downloads of «talos preparar».")
    p.add_argument("--ocupa-mb", type=int)
    a = p.parse_args()
    if a.ocupa_mb is None:
        a.ocupa_mb = json.loads(SALIDA.read_text(encoding="utf-8"))["ocupa_bytes"] >> 20
    orden = etiquetas()
    lista = fijadas((RAIZ / "trabajadores" / "requirements.lock").read_text(encoding="utf-8"))
    ruedas = [rueda(n, v, orden) for n, v in lista]
    d = {"formato": "talos-entorno/1", "glibc_min": list(GLIBC), "ocupa_bytes": a.ocupa_mb << 20, "python": PYTHON,
         "ruedas": ruedas}
    SALIDA.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{SALIDA}: Python {PYTHON['version']} and {len(ruedas)} wheels, "
          f"{(PYTHON['bytes'] + sum(r['bytes'] for r in ruedas)) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
