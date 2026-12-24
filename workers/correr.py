"""Arranca un trabajador de la copia instalada de TALOS (D-146): es lo que nombra el `executors.json` que genera
`talos setup`.

    python -s correr.py [--bambu RUTA] <orden> <request.json> <output/>
    python -s correr.py --doctor [--bambu RUTA]

Por ruta y no con `-m` y PYTHONPATH: Python pone esta carpeta en `sys.path`, y así da igual lo que lleve la ruta (espacios,
eñes, «:»). `--doctor` importa lo que usa cada orden, pregunta a Bambu Studio su versión y escribe un JSON:
{"commands": {orden: null o por qué no carga}, "bambu": null, {"version": …} o {"error": …}}."""

from __future__ import annotations

import importlib
import json
import os
import re
import runpy
import sys
import tempfile
from pathlib import Path

from talos_trabajadores import MODULES

ORDENES = ("prints", "measure", "fits", "simulate", "holds")
# Lo pesado que cada orden importa tarde, al usarlo (workers/pyproject.toml dice quién usa qué).
TARDE = {"prints": ("scipy.spatial", "trimesh", "networkx", "rtree", "cadquery"), "measure": ("cadquery", "trimesh"),
         "fits": ("cadquery", "manifold3d"), "simulate": ("cadquery", "mujoco"), "holds": ("cadquery",)}


def revisar_orden(orden: str) -> str | None:
    try:
        importlib.import_module(f"talos_trabajadores.{MODULES[orden]}.trabajador")
        for m in TARDE[orden]:
            if m == "cadquery":          # con la caché de ezdxf fuera del HOME
                importlib.import_module("talos_trabajadores.comun.solido")
            else:
                importlib.import_module(m)
    except Exception as e:               # cualquiera: es justo lo que se pregunta
        return f"{e}" or type(e).__name__
    return None


def revisar_bambu(ruta: str) -> dict:
    from talos_trabajadores.laminado import bambu
    try:
        with tempfile.TemporaryDirectory(prefix="talos-revisar-") as t:
            a = bambu.Aislamiento(Path(t), "doctor")
            try:
                rc, dicho = bambu.ejecutar([ruta, "--help"], a.entorno(), Path(t), 90)
            finally:
                a.borrar()
    except Exception as e:
        return {"error": f"{e}"}
    m = re.search(r"BambuStudio-([\d.]+)", dicho)
    if rc == 0 and m:
        return {"version": m.group(1)}
    lineas = [ln.strip() for ln in dicho.splitlines() if ln.strip()]
    return {"error": f"code {rc}: {' · '.join(lineas[-3:])}"}


def main(argv: list[str]) -> None:
    mirar = argv[:1] == ["--doctor"]
    if mirar:
        argv = argv[1:]
    if argv[:1] == ["--bambu"] and len(argv) > 1:
        os.environ["BAMBU_APPIMAGE"] = argv[1]
        argv = argv[2:]
    if mirar:
        ruta = os.environ.get("BAMBU_APPIMAGE")
        print(json.dumps({"commands": {o: revisar_orden(o) for o in ORDENES},
                          "bambu": revisar_bambu(ruta) if ruta else None}, ensure_ascii=False))
        return
    if not argv or argv[0] not in ORDENES:
        sys.exit(f"correr.py: expected one of {', '.join(ORDENES)}")
    sys.argv = argv
    runpy.run_module(f"talos_trabajadores.{MODULES[argv[0]]}", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
