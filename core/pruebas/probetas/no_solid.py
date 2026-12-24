#!/usr/bin/env python3
"""Probeta de operacion_falsa: `pieza.stl` que no empieza por «solid» (la orden la rechaza).

Uso: no_solid.py --output <carpeta base>
"""

import json
import os
import sys

if sys.argv[1:2] != ["--output"] or len(sys.argv) != 3:
    sys.exit("uso: no_solid.py --output <carpeta base>")
ruta = os.path.join(sys.argv[2], "pieza.stl")
with open(ruta, "w", encoding="utf-8") as f:
    f.write("esto no es un stl\n")
print(json.dumps({"test_part": "no_solid", "files": [ruta]}))
