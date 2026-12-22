#!/usr/bin/env python3
"""Probeta de operacion_falsa: `fuera.stl` es un enlace simbólico relativo que sale de la carpeta base (a un fichero
que sí existe, junto a ella). El núcleo no lo abre: `entrada_no_admitida` (D-023, D-030).

Uso: enlace_fuera.py --salida <carpeta base>
"""

import json
import os
import sys

if sys.argv[1:2] != ["--salida"] or len(sys.argv) != 3:
    sys.exit("uso: enlace_fuera.py --salida <carpeta base>")
base = os.path.abspath(sys.argv[2])
destino = os.path.join(os.path.dirname(base), "fuera-de-la-base.stl")
with open(destino, "w", encoding="utf-8") as f:
    f.write("solid de fuera\nendsolid\n")
ruta = os.path.join(base, "fuera.stl")
os.symlink(os.path.join("..", os.path.basename(destino)), ruta)
print(json.dumps({"probeta": "enlace_fuera", "ficheros": [ruta]}))
