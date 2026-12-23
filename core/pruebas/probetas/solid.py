#!/usr/bin/env python3
"""Probeta de operacion_falsa: deja `pieza.stl` (empieza por «solid») en la carpeta base que se le da.

Uso (el gancho `preparar` del corredor de casos): solid.py --output <carpeta base>
Imprime {"test_part", "files"} (el contrato de test_parts/README.md, sin ficha).
"""

import json
import os
import sys

if sys.argv[1:2] != ["--output"] or len(sys.argv) != 3:
    sys.exit("uso: solid.py --output <carpeta base>")
ruta = os.path.join(sys.argv[2], "pieza.stl")
with open(ruta, "w", encoding="utf-8") as f:
    f.write("solid probeta\nendsolid probeta\n")
print(json.dumps({"test_part": "solid", "files": [ruta]}))
