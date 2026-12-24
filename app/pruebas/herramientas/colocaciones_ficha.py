"""Saca, con la función `transformacion` de `workers/talos_trabajadores/comun/ficha.py` (la que usan
`colocar` y `encaja`), dónde caen unos puntos con unas colocaciones sintéticas, para que la prueba
`pruebas/unidad/colocacion.test.ts` compare la colocación de la página con la de TALOS.

Uso (necesita OCP, p. ej. el `.venv` del repo):
    <python con OCP> pruebas/herramientas/colocaciones_ficha.py > pruebas/unidad/datos/colocaciones_ficha.json
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "workers"))

from OCP.gp import gp_Pnt  # noqa: E402

from talos_trabajadores.comun.ficha import transformacion  # noqa: E402

COLOCACIONES = [
    {"position_mm": [0, 0, 0]},
    {"position_mm": [10, -5, 2.5]},
    {"position_mm": [0, 0, 0], "rotation": {"axis": [0, 0, 1], "degrees": 90}},
    {"position_mm": [1, 2, 3], "rotation": {"axis": [1, 0, 0], "degrees": -90}},
    {"position_mm": [-12.5, 40, 7], "rotation": {"axis": [0, 1, 0], "degrees": 30}},
    {"position_mm": [3, -4, 5], "rotation": {"axis": [1, 1, 0], "degrees": 45}},
    {"position_mm": [0.25, 0.5, -0.75], "rotation": {"axis": [2, -3, 6], "degrees": 137.5}},
    {"position_mm": [100, 0, -50], "rotation": {"axis": [0, 0, -2], "degrees": -270}},
]
PUNTOS = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [3.5, -2.25, 8], [-10, 20, -30]]

casos = []
for c in COLOCACIONES:
    t = transformacion(c)
    salida = []
    for p in PUNTOS:
        q = gp_Pnt(*map(float, p)).Transformed(t)
        salida.append([q.X(), q.Y(), q.Z()])
    casos.append({"placement": c, "points": PUNTOS, "colocados": salida})

json.dump({"format": "talos-app-placement-test/1",
           "origin": "workers/talos_trabajadores/comun/ficha.py transformacion (OCP gp_Trsf)",
           "cases": casos}, sys.stdout, indent=1)
sys.stdout.write("\n")
