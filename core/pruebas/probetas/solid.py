#!/usr/bin/env python3
"""Probeta de operacion_falsa: deja `pieza.stl` (empieza por «solid») en la carpeta base que se le da.

Uso (el gancho `preparar` del corredor de casos): solid.py --salida <carpeta base>
Imprime {"probeta", "ficheros"} (el contrato de test_parts/README.md, sin ficha).
"""

import json
import os
import sys

if sys.argv[1:2] != ["--salida"] or len(sys.argv) != 3:
    sys.exit("uso: solid.py --salida <carpeta base>")
ruta = os.path.join(sys.argv[2], "pieza.stl")
with open(ruta, "w", encoding="utf-8") as f:
    f.write("solid probeta\nendsolid probeta\n")
print(json.dumps({"probeta": "solid", "ficheros": [ruta]}))
