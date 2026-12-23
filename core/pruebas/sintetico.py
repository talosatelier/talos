#!/usr/bin/env python3
"""Trabajador de pruebas que publica un recibo dado, para que pase por el núcleo. Solo biblioteca estándar.

    sintetico.py <ruta de request.json> <carpeta de salida>
Con `parametros.cuerpo` escribe ese recibo tal cual (sin `job_id`, `contexto` ni `inputs`, que pone el núcleo): así
los recibos sintéticos de las probetas quedan publicados de verdad en una carpeta de estado de prueba (D-144). Sin él, un
`passes` con los parámetros y la huella de cada entrada que leyó.
"""

import hashlib
import json
import sys
from pathlib import Path


def main(peticion, salida):
    t = json.loads(Path(peticion).read_text(encoding="utf-8"))
    base = Path(t["base_folder"])
    recibo = t["parameters"].get("body") or {
        "format": "talos-receipt/1",
        "command": t["command"],
        "command_version": t["command_version"],
        "verdict": "passes",
        "code": "done",
        "message": "Hecho.",
        "complete": True,
        "tools": [{"name": "sintetico", "version": "0.1.0"}],
        "thresholds": {},
        "scope": {"measured_on": "nothing", "does_not_cover": []},
        "data": {"parameters": t["parameters"],
                  "leidos": [hashlib.sha256((base / e["path"]).read_bytes()).hexdigest() for e in t["inputs"]]},
    }
    tmp = Path(salida) / "receipt.json.tmp"
    tmp.write_text(json.dumps(recibo, ensure_ascii=False), encoding="utf-8")
    tmp.rename(Path(salida) / "receipt.json")


main(*sys.argv[1:])
