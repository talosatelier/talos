#!/usr/bin/env python3
"""Trabajador de pruebas que publica un recibo dado, para que pase por el núcleo. Solo biblioteca estándar.

    sintetico.py <ruta de peticion.json> <carpeta de salida>
Con `parametros.cuerpo` escribe ese recibo tal cual (sin `id_trabajo`, `contexto` ni `entradas`, que pone el núcleo): así
los recibos sintéticos de las probetas quedan publicados de verdad en una carpeta de estado de prueba (D-144). Sin él, un
`pasa` con los parámetros y la huella de cada entrada que leyó.
"""

import hashlib
import json
import sys
from pathlib import Path


def main(peticion, salida):
    t = json.loads(Path(peticion).read_text(encoding="utf-8"))
    base = Path(t["carpeta_base"])
    recibo = t["parametros"].get("cuerpo") or {
        "formato": "talos-recibo/1",
        "orden": t["orden"],
        "version_orden": t["version_orden"],
        "veredicto": "pasa",
        "codigo": "hecho",
        "mensaje": "Hecho.",
        "completo": True,
        "herramientas": [{"nombre": "sintetico", "version": "0.1.0"}],
        "umbrales": {},
        "alcance": {"medido_sobre": "nada", "no_cubre": []},
        "datos": {"parametros": t["parametros"],
                  "leidos": [hashlib.sha256((base / e["ruta"]).read_bytes()).hexdigest() for e in t["entradas"]]},
    }
    tmp = Path(salida) / "recibo.json.tmp"
    tmp.write_text(json.dumps(recibo, ensure_ascii=False), encoding="utf-8")
    tmp.rename(Path(salida) / "recibo.json")


main(*sys.argv[1:])
