"""Lo común de las pruebas de generar: un proyecto como el que abre la ventana, con la rodilla sana de aguanta (sintética,
sin Bambu Studio), sus recibos y el de `simula` corrido de verdad. Se monta una vez y cada prueba trabaja en su copia."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from aguanta import _comun as AC

from talos_trabajadores.generar import hijo, mallador

from test_parts import _aguanta_formas as AF  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _rodilla as R  # noqa: E402
from test_parts import _simula as PS  # noqa: E402
from test_parts import _solido as SO  # noqa: E402

RAIZ = AC.RAIZ
SIMULA = AC.PA.SIMULACION           # el recibo de `simula`, que sale corrida de verdad junto con sus cargas
requiere_gmsh = unittest.skipUnless(mallador.localizar(), "falta gmsh (workers/montar_gmsh.sh)")
_HECHO: dict = {}


def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


CADERA = "parts/cadera.step"


def _con_cadera() -> dict:
    """La rodilla sana colgada de un bloque al que el muslo va atornillado por su ala, y que es la base: lo que se dice que
    hay que añadir para poder calcular el muslo."""
    f, _ = AC.sana()
    c = json.loads(f[R.CONJUNTO])
    sitio = {"position_mm": [0, 0, -19.5]}
    c["parts"].append({"id": "cadera", "solid": CADERA, "placement": sitio})
    c["base"], c["assembly_steps"] = "cadera", []
    for n, (x, z) in enumerate(((7, -15), (-7, -15), (-7, -2), (7, -2)), 1):
        u = R._union(f"cadera_{n}", ["muslo", "cadera"], None, "M2x8", (x, -25.0, z), (0, -1, 0))
        del u["mounting_hole"]
        c["connections"].append(u)
    impresion, medida = "receipts/cadera.prints.json", "medidas/cadera.measure.json"
    f[R.CONJUNTO] = R.texto_json(c)
    f[CADERA] = SO.texto_step(R.a_su_sistema(R._caja(-11, -37.5, -19.5, 11, -27.5, 6), sitio))
    f[impresion] = AC.PA.impresion_sintetica(CADERA, f[CADERA])
    f[medida] = PS.recibo_de_medir(CADERA, f[CADERA], f[impresion])
    mas = {"solids": [*PS.PETICION["solids"], CADERA], "measure_receipts": [*PS.PETICION["measure_receipts"], medida]}
    del f[AC.PA.CARGAS], f[SIMULA]
    f.update(AC.PA.simulacion(f, mas))
    return f


FORMAS = {"hueco_torcido": AF.marco, "placa_con_agujero": AF.placa_con_agujero}


def proyecto(base: str | None = None) -> dict:
    """{ruta: bytes} del proyecto de la rodilla sana (con `base`, si se da, como base del conjunto), o de una probeta de
    aguanta, por su nombre en FORMAS."""
    if base not in _HECHO:
        if base in FORMAS:
            _HECHO[base], _ = FORMAS[base]()
            return dict(_HECHO[base])
        if base == "cadera":
            _HECHO[base] = _con_cadera()
            return dict(_HECHO[base])
        c = AC.PA.conjunto_sano()
        if base is not None:        # la base no se mueve: entra lo otro
            c["base"], paso = base, c["assembly_steps"][0]
            paso.update(moves=[x if x != base else "servo_rodilla" for x in paso["moves"]], direction=[0, 0, 1])
        ficheros, _ = AC.sana(c=c)
        _HECHO[base] = ficheros
    return dict(_HECHO[base])


class ConProyecto(unittest.TestCase):
    base = None

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="generar_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.p = self.t / "proyecto"
        for ruta, datos in proyecto(self.base).items():
            (self.p / ruta).parent.mkdir(parents=True, exist_ok=True)
            (self.p / ruta).write_bytes(datos)

    def cambiar(self, ruta: str, f):
        """El JSON de `ruta` pasado por `f` (que lo cambia en su sitio)."""
        x = json.loads((self.p / ruta).read_bytes())
        f(x)
        (self.p / ruta).write_text(json.dumps(x), encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------------
# Piezas hechas de cajas en el sitio de la tibia: el programa entero sin gmsh, con una malla que se hace aquí
# ------------------------------------------------------------------------------------------------------------------
def conjunto_de_cajas(carga: dict, gravedad: list, rosca: float = 9.5, apoyo: bool = True) -> dict:
    """El de la rodilla sana con otra carga; `rosca`: la z de las cabezas del plato; sin `apoyo`, sin la rueda loca."""
    c = AC.PA.conjunto_sano()
    if not apoyo:
        c["connections"] = [u for u in c["connections"] if not u["id"].startswith("apoyo_")]
        c["assembly_steps"] = [p for p in c["assembly_steps"] if not any(x.startswith("apoyo_") for x in p["moves"])]
    for u in c["connections"]:
        if u["id"].startswith("plato_"):
            u["position_mm"][2] = rosca
    c["gravity"], c["payloads"] = gravedad, [{"id": "pie", "on": "tibia", **carga}]
    return c


def proyecto_de_cajas(cajas: list, c: dict) -> dict:
    """{ruta: bytes} de la rodilla con la tibia hecha de esas cajas ((x0, y0, z0, x1, y1, z1) del sistema del conjunto),
    maciza y sin agujeros (las zonas de los tornillos son lo que pisan sus cabezas)."""
    c = copy.deepcopy(c)
    sitio = {"position_mm": [0.0, 0.0, float(min(x[2] for x in cajas))]}
    forma = None
    for x in cajas:
        una = R._caja(*x)
        forma = una if forma is None else forma.union(una)
    for p in c["parts"]:
        p["placement"] = copy.deepcopy(sitio if p["id"] == "tibia" else R.COLOCACION_MUSLO)
    f = {R.CONJUNTO: R.texto_json(c), R.FICHA: R.texto_ficha(), R.TIBIA: SO.texto_step(R.a_su_sistema(forma, sitio)),
         R.MUSLO: SO.texto_step(R.a_su_sistema(R.muslo(AC.PA.SANA), R.COLOCACION_MUSLO))}
    for ruta, ajustes in ((R.MUSLO, None), (R.TIBIA, {**AC.PA.AJUSTES, **AC.PA.MACIZA})):
        f[AC.PA.IMPRESIONES[ruta]] = AC.PA.impresion_sintetica(ruta, f[ruta], ajustes)
        f[PS.MEDIDAS[ruta]] = PS.recibo_de_medir(ruta, f[ruta], f[AC.PA.IMPRESIONES[ruta]])
    f.update(AC.PA.simulacion(f))
    return f


def malla_de_cajas(cajas: list, pasos: list) -> tuple:
    """(puntos, tetraedros) de la unión de las cajas. `pasos`: por eje, [(hasta dónde, tamaño)], en orden."""
    from skfem import MeshTet
    cajas = np.asarray(cajas, dtype=float)
    lineas = []
    for k in range(3):
        cortes = np.unique(cajas[:, [k, k + 3]])
        x = [cortes[0]]
        for a, b in zip(cortes[:-1], cortes[1:]):
            paso = next(h for hasta, h in pasos[k] if b <= hasta)
            x += np.linspace(a, b, max(1, math.ceil((b - a) / paso - 1e-9)) + 1)[1:].tolist()
        lineas.append(np.array(x))
    m = MeshTet.init_tensor(*lineas)
    centro = m.p[:, m.t].mean(axis=1).T
    dentro = np.zeros(len(centro), dtype=bool)
    for x in cajas:
        dentro |= ((centro > x[:3]) & (centro < x[3:])).all(axis=1)
    usados, t = np.unique(m.t.T[dentro], return_inverse=True)
    return m.p.T[usados], t.reshape(-1, 4)


class Hecha:
    """Lo que el programa ha dejado escrito de una pieza, leído como lo lee la ventana, en el sistema del conjunto."""

    def __init__(self, carpeta: Path, z0: float):
        self.s = s = json.loads((carpeta / "simulation.json").read_text(encoding="utf-8"))
        self.x = np.fromfile(carpeta / s["mesh"]["vertices"], "<f4").reshape(-1, 3).astype(float) + [0, 0, z0]
        self.vm, self.u = (np.fromfile(carpeta / k["file"], "<f4").reshape(len(self.x), -1).astype(float)
                           for k in s["fields"])
        self.vm = self.vm[:, 0]

    def numero(self, nombre: str) -> dict:
        return next(n for n in self.s["numbers"] if n["name"].startswith(nombre))


def hacer_de_cajas(cajas: list, c: dict, pasos: list, raiz: Path) -> Hecha:
    """El programa que calcula, de los ficheros del proyecto a los de la simulación; solo se cambia gmsh por una malla de
    ladrillos de los mismos tamaños (`pasos`; la primera, 1,6 veces más gruesa)."""
    for ruta, datos in proyecto_de_cajas(cajas, c).items():
        (raiz / "p" / ruta).parent.mkdir(parents=True, exist_ok=True)
        (raiz / "p" / ruta).write_bytes(datos)
    for x in ("nueva", "trabajo"):
        (raiz / x).mkdir()
    z0 = min(x[2] for x in cajas)
    propias = [(a, b, x - z0, d, e, f - z0) for a, b, x, d, e, f in cajas]

    def mallar(exe, carpeta, h, finas, nombre):
        veces = 1.6 if nombre == "coarse" else 1.0
        return (*malla_de_cajas(propias, [[(hasta if k < 2 else hasta - z0, veces * p) for hasta, p in eje]
                                          for k, eje in enumerate(pasos)]), h)
    with mock.patch.object(mallador, "mallar", mallar), mock.patch.object(mallador, "version", lambda exe: "ninguna"):
        hijo.calcular(str(raiz / "p"), "assembly", "tibia", "tibia_finite_elements", "sin gmsh", str(raiz / "nueva"),
                      str(raiz / "trabajo"), lambda fase: None)
    return Hecha(raiz / "nueva", z0)


def ocultas(carpeta: Path) -> list:
    return sorted(x for x in os.listdir(carpeta) if x.startswith(".")) if carpeta.is_dir() else []


