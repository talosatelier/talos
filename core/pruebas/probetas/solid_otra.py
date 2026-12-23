#!/usr/bin/env python3
"""Probeta de operacion_falsa: `pieza.stl` válida pero con otro contenido que `solid.py` (otra huella).

Uso: solid_otra.py --output <carpeta base>
"""

import json
import os
import sys

if sys.argv[1:2] != ["--output"] or len(sys.argv) != 3:
    sys.exit("uso: solid_otra.py --output <carpeta base>")
ruta = os.path.join(sys.argv[2], "pieza.stl")
with open(ruta, "w", encoding="utf-8") as f:
    f.write("solid otra\nendsolid otra\n")
print(json.dumps({"test_part": "solid_otra", "files": [ruta]}))
