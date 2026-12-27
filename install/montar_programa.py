#!/usr/bin/env python3
"""Junta en una carpeta lo que va dentro del paquete además de la ventana (D-145): las órdenes `talos` y `talos-mcp`, los
trabajadores, la habilidad con su plantilla, los contratos, las fichas, el ejemplo y los manuales, con las mismas rutas que
en el repo, y su `talos-package.json` (`talos-package/1`) con la huella de cada fichero.

    python3 install/montar_programa.py --binaries core/target/release --version <la de app/package.json> --output <carpeta nueva>

Solo entra lo que git lleva (nada suelto de la carpeta de trabajo) y falla si algo nombra una ruta de este equipo.
Solo biblioteca estándar."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BINARIOS = ("talos", "talos-mcp")
# Lo que entra, como lo entiende `git ls-files`.
ENTRA = (
    "workers/talos_trabajadores", "workers/correr.py", "workers/ejecutores.ejemplo.json",
    "workers/README.md",
    "install/environment.json", "install/ejemplo", "install/README.md",
    "skill", "datasheets",
    ":(glob)contracts/*.schema.json", "contracts/commands", "contracts/core", "contracts/examples",
    # What an agent writes for «Electronics», with skill/electronics.md. Not its README: it is about the rules, and this version goes without them (D-508).
    "contracts/electronics/design.schema.json", "contracts/electronics/part.schema.json",
    "core/README.md", "docs/licencias-python.md",
    # Con lo que install/ejemplo/hacer.py dibuja la rodilla y pide a Bambu Studio un proyecto de sus perfiles.
    "test_parts/__init__.py", "test_parts/_aguanta.py", "test_parts/_auxiliares.py", "test_parts/_malla.py", "test_parts/_rodilla.py",
    "test_parts/_simula.py", "test_parts/_solido.py", "test_parts/ficheros_de_casos.py", "test_parts/proyecto_neutro.py",
)
# Una ruta de persona, o el repo: en un binario o en un texto, es de este equipo y no del paquete.
DE_AQUI = re.compile(rb"/home/[a-z][a-z0-9_-]*/|/Users/[A-Za-z]")


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(RAIZ), *args], check=True, capture_output=True, text=True).stdout


def ficheros() -> list[str]:
    hay = set()
    for e in ENTRA:
        de_esta = {f for f in git("ls-files", "-z", "--", e).split("\0") if f}
        if not de_esta:
            sys.exit(f"montar_programa: git tracks nothing under {e}")
        hay |= de_esta
    return sorted(hay)


def rutas_de_aqui(datos: bytes) -> list[str]:
    raiz = str(RAIZ).encode()
    malas = {m.group().decode() for m in DE_AQUI.finditer(datos)}
    if raiz in datos:
        malas.add(str(RAIZ))
    return sorted(malas)


def main() -> None:
    p = argparse.ArgumentParser(description="Puts together the TALOS programs for the package.")
    p.add_argument("--binaries", dest="binarios", metavar="BINARIES", type=Path, required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--output", dest="salida", metavar="OUTPUT", type=Path, required=True)
    a = p.parse_args()
    if a.salida.exists() and any(a.salida.iterdir()):
        sys.exit(f"montar_programa: {a.salida} is not empty")
    huellas, malas = {}, []
    for ruta, de, modo in [*((b, a.binarios / b, 0o755) for b in BINARIOS),
                           *((f, RAIZ / f, 0o755 if f.endswith(".sh") else 0o644) for f in ficheros())]:
        destino = a.salida / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(de, destino)
        destino.chmod(modo)
        datos = destino.read_bytes()
        huellas[ruta] = hashlib.sha256(datos).hexdigest()
        malas += [f"{ruta}: {m}" for m in rutas_de_aqui(datos)]
    if malas:
        sys.exit("montar_programa: paths of this computer inside the package:\n  " + "\n  ".join(malas))
    commit = git("rev-parse", "HEAD").strip()
    ficha = {"format": "talos-package/1",
             "id": hashlib.sha256(json.dumps([a.version, commit, huellas], sort_keys=True).encode()).hexdigest()[:16],
             "version": a.version, "commit": commit, "with_changes": bool(git("status", "--porcelain", "-uno").strip()),
             "files": huellas}
    (a.salida / "talos-package.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total = sum(f.stat().st_size for f in a.salida.rglob("*") if f.is_file())
    print(f"program: {len(huellas)} files, {total / 1e6:.1f} MB, package {ficha['id']}, commit {commit[:8]}"
          f"{' with uncommitted changes' if ficha['with_changes'] else ''}")


if __name__ == "__main__":
    main()
