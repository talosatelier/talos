"""Saca, con la función `transformacion` de `trabajadores/talos_trabajadores/comun/ficha.py` (la que usan
`colocar` y `encaja`), dónde caen unos puntos con unas colocaciones sintéticas, para que la prueba
`pruebas/unidad/colocacion.test.ts` compare la colocación de la página con la de TALOS.

Uso (necesita OCP, p. ej. el `.venv` del repo):
    <python con OCP> pruebas/herramientas/colocaciones_ficha.py > pruebas/unidad/datos/colocaciones_ficha.json
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "trabajadores"))

from OCP.gp import gp_Pnt  # noqa: E402

from talos_trabajadores.comun.ficha import transformacion  # noqa: E402

COLOCACIONES = [
    {"posicion_mm": [0, 0, 0]},
    {"posicion_mm": [10, -5, 2.5]},
    {"posicion_mm": [0, 0, 0], "giro": {"eje": [0, 0, 1], "grados": 90}},
    {"posicion_mm": [1, 2, 3], "giro": {"eje": [1, 0, 0], "grados": -90}},
    {"posicion_mm": [-12.5, 40, 7], "giro": {"eje": [0, 1, 0], "grados": 30}},
    {"posicion_mm": [3, -4, 5], "giro": {"eje": [1, 1, 0], "grados": 45}},
    {"posicion_mm": [0.25, 0.5, -0.75], "giro": {"eje": [2, -3, 6], "grados": 137.5}},
    {"posicion_mm": [100, 0, -50], "giro": {"eje": [0, 0, -2], "grados": -270}},
]
PUNTOS = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [3.5, -2.25, 8], [-10, 20, -30]]

casos = []
for c in COLOCACIONES:
    t = transformacion(c)
    salida = []
    for p in PUNTOS:
        q = gp_Pnt(*map(float, p)).Transformed(t)
        salida.append([q.X(), q.Y(), q.Z()])
    casos.append({"colocacion": c, "puntos": PUNTOS, "colocados": salida})

json.dump({"formato": "talos-ventana-prueba-colocacion/1",
           "origen": "trabajadores/talos_trabajadores/comun/ficha.py transformacion (OCP gp_Trsf)",
           "casos": casos}, sys.stdout, indent=1)
sys.stdout.write("\n")
