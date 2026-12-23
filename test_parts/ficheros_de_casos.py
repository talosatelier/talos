#!/usr/bin/env python3
"""Junta en una carpeta base los ficheros que nombran los casos de contracts/cases/prints.json y no son la probeta
del caso: los auxiliares de `test_parts.AUXILIARES` (con sus guiones, cada uno en la ruta que le da la tabla), los de
`test_parts.PROPUESTOS` (casos propuestos que aún no están en la tabla) y, con Bambu Studio, el proyecto neutro en
`project.3mf` (`proyecto_neutro.generar`). Es la vía única: la usan el corredor
de casos del núcleo y las pruebas de workers/.

- Sin Bambu Studio (ni `--appimage` ni BAMBU_APPIMAGE) se genera lo que no lo necesita; `project.3mf`,
  `accepted/uno.json` y `projects/dos_filamentos.3mf` salen en `not_generated` con su motivo, y si ya estaban no se
  tocan.
- `accepted/uno.json` se hace siempre con el `project.3mf` de la misma pasada: el aceptado caduca si cambia la huella
  de ajustes del proyecto.
- `projects/truncado.3mf` es siempre el del 3MF mínimo de `proyecto_truncado`, no el del neutro: mismos bytes con o
  sin Bambu Studio y con cualquier versión, así que el caso `proyecto-truncado` es el mismo trabajo en todo equipo. Que
  el origen no cambia el código lo comprueban las pruebas (los dos dan `invalid_project`).
- Idempotente rehaciéndolo todo: dos pasadas sobre la misma base dan los mismos bytes en todo salvo
  `accepted/uno.json` (el laminado no es determinista), que se vuelve a laminar con el neutro de esa pasada (el
  neutro sí sale igual con el mismo Bambu Studio).
- Todo se genera primero en una carpeta temporal dentro de la base y se mueve a su sitio al final: con un error, la base
  queda como estaba.

Uso: python test_parts/ficheros_de_casos.py --output DIR [--appimage PATH]
Salida: JSON {"base", "files": {ruta relativa: sha256}, "not_generated": {ruta relativa: motivo}, "bambu_studio",
"profiles"}; código 0. Error: mensaje llano en stderr y código 2."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import AUXILIARES, PROPUESTOS, _malla, proyecto_neutro
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from test_parts import AUXILIARES, PROPUESTOS, _malla, proyecto_neutro

PROYECTO = "project.3mf"
# Auxiliares que necesitan Bambu Studio → lo que se les pasa: aceptados_uno lamina con PROYECTO
CON_BAMBU = {"aceptados_uno": ("proyecto", "appimage"), "proyecto_dos_filamentos": ("appimage",)}
SIN_BAMBU = "Bambu Studio is missing (--appimage or the BAMBU_APPIMAGE variable)"


def bambu(appimage: Path | str | None = None) -> Path | None:
    """El AppImage de `appimage` o de BAMBU_APPIMAGE; None si no hay ninguno. Uno dado que no es un ejecutable es un
    error (ErrorProbeta), no «sin Bambu Studio»."""
    ruta = appimage or os.environ.get("BAMBU_APPIMAGE")
    if not ruta:
        return None
    p = Path(ruta)
    if not (p.is_file() and os.access(p, os.X_OK)):
        raise _malla.ErrorProbeta(f"Bambu Studio is not an executable file: {p}")
    return p


def generar(base: Path, appimage: Path | str | None = None) -> dict:
    """Deja los ficheros en `base` (que ya tiene que existir) → {"files": {ruta: sha256}, "not_generated":
    {ruta: motivo}, "bambu_studio": versión, "profiles": los del neutro (los dos None sin Bambu Studio)}. Lanza
    `_malla.ErrorProbeta` sin tocar la base."""
    base = _malla.carpeta_de_salida(Path(base))
    app = bambu(appimage)
    try:
        tmp = Path(tempfile.mkdtemp(prefix=".ficheros_de_casos-", dir=base))
    except OSError as e:
        raise _malla.ErrorProbeta(f"cannot write in {base}: {e.strerror or e}") from e
    hechos, no_generados, version, perfiles = [], {}, None, None
    try:
        if app is None:
            no_generados[PROYECTO] = SIN_BAMBU
        else:
            try:
                info = proyecto_neutro.generar(app, tmp / PROYECTO, trabajo=str(tmp / ".neutro"))
            except (proyecto_neutro.ErrorNeutro, OSError) as e:
                raise _malla.ErrorProbeta(f"the neutral project was not generated: {e}") from e
            hechos.append(PROYECTO)
            version, perfiles = info["bambu_studio"], info["profiles"]
        for ruta, nombre in {**AUXILIARES, **PROPUESTOS}.items():
            opciones = {}
            if nombre in CON_BAMBU:
                if app is None:
                    no_generados[ruta] = SIN_BAMBU
                    continue
                opciones = {k: v for k, v in (("proyecto", tmp / PROYECTO), ("appimage", app))
                            if k in CON_BAMBU[nombre]}
            destino = tmp / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            escritos = importlib.import_module("test_parts." + nombre).generar(destino.parent, **opciones)
            if [Path(p) for p in escritos] != [destino]:
                raise _malla.ErrorProbeta(f"{nombre} did not write {ruta}: {[Path(p).name for p in escritos]}")
            hechos.append(ruta)
        for ruta in hechos:
            (base / ruta).parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp / ruta, base / ruta)
    except OSError as e:
        raise _malla.ErrorProbeta(f"the files could not be left in {base}: {e.strerror or e}") from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for ruta in no_generados:
        if (base / ruta).exists():
            no_generados[ruta] += "; the one already there is kept"
    return {"files": {r: hashlib.sha256((base / r).read_bytes()).hexdigest() for r in hechos},
            "not_generated": no_generados, "bambu_studio": version, "profiles": perfiles}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ficheros_de_casos.py",
                                description="Auxiliary files of the prints cases, and the neutral project.")
    p.add_argument("--output", dest="salida", metavar="OUTPUT", required=True, type=Path, help="base folder that already exists")
    p.add_argument("--appimage", type=Path, help="Bambu Studio (if not given, the BAMBU_APPIMAGE variable)")
    a = p.parse_args(argv)
    try:
        res = generar(a.salida, a.appimage)
    except _malla.ErrorProbeta as e:
        print(f"The files of the cases were not generated: {e}", file=sys.stderr)
        return 2
    print(json.dumps({"base": str(a.salida), **res}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
