"""Lo común de las pruebas de exportar: proyectos como el que abre la ventana, con el recibo de `simula` corrida de verdad.

- `rodilla`: la sana de `generar` (gravedad +Y, un servo, el pie de 100 g).
- `pata`: la de dos servos en el muslo (gravedad −Z; el servo de la cadera, al revés).
- `cadena`: la de simula_pata_cadena (cajas; tres cargas; las piezas se tocan montadas y al girar).

`cambiado` rehace uno con otro conjunto (u otras piezas) y su recibo. Todo se monta una vez y cada prueba trabaja en su
copia."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from generar import _comun as GC

from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import choques

from test_parts import _aguanta as PA  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _pata_dos_servos as P2  # noqa: E402
from test_parts import _rodilla as R  # noqa: E402
from test_parts import _simula as PS  # noqa: E402
from test_parts import _solido as SO  # noqa: E402
from test_parts import simula_pata_cadena as PC  # noqa: E402

SIMULA = PA.SIMULACION
CONJUNTO = R.CONJUNTO
MEDIDA_TIBIA = PS.MEDIDAS[R.TIBIA]   # el recibo de `medir` de la tibia de la rodilla
G = 9.80665
PETICIONES = {"rodilla": PS.PETICION, "pata": P2.PETICION_SIMULA, "cadena": {**PS.PETICION, **PC.PETICION}}
_HECHO: dict = {}


def proyecto(nombre: str) -> dict:
    if nombre not in _HECHO:
        if nombre == "rodilla":
            _HECHO[nombre] = GC.proyecto()
        elif nombre == "pata":
            _HECHO[nombre] = P2.ficheros("aguanta")
        else:
            f, _ = PC._ficheros()
            _HECHO[nombre] = {**f, **PA.simulacion(f, PETICIONES["cadena"])}
    return dict(_HECHO[nombre])


def cambiado(nombre: str, cambiar=None, tension_v: float | None = None, gramos: dict | None = None) -> dict:
    """El proyecto con el conjunto pasado por `cambiar` (lo cambia en su sitio), lo que pesan las piezas de esos recibos de `medir`
    y `simula` otra vez, a esa tensión."""
    f = proyecto(nombre)
    for ruta, g in (gramos or {}).items():
        r = json.loads(f[ruta])
        r["datos"]["masa"]["valor_g"] = g
        f[ruta] = R.texto_json(r)
    c = json.loads(f[CONJUNTO])
    if cambiar is not None:
        cambiar(c)
    f = {k: v for k, v in f.items() if k not in (SIMULA, PA.CARGAS)}
    f[CONJUNTO] = R.texto_json(c)
    MC = SO._pruebas_de_medir()
    montar = MC.SC.montar

    def a_esa_tension(lanzar, base, entradas, parametros, umbrales, **mas):
        return montar(lanzar, base, entradas, None if tension_v is None else {"tension_v": tension_v}, umbrales, **mas)
    with mock.patch.object(MC.SC, "montar", a_esa_tension):
        return {**f, **PA.simulacion(f, PETICIONES[nombre])}


def con_cajas(**cajas) -> dict:
    """La cadena con esas cajas por piezas y su `simula`."""
    with mock.patch.dict(PC.CAJAS, cajas):
        f, _ = PC._ficheros()
    return {**f, **PA.simulacion(f, PETICIONES["cadena"])}


def gemelas() -> dict:
    """La cadena con la misma pieza en dos sitios: la tibia, del STEP del muslo y debajo de él."""
    f, _ = PC._ficheros()
    c = json.loads(f[CONJUNTO])
    [tibia] = [p for p in c["piezas"] if p["id"] == "tibia"]
    tibia.update(solido=PC.STEPS["muslo"], colocacion={"posicion_mm": [0, 0, -80]})
    f[CONJUNTO] = R.texto_json(c)
    fuera = {x["tibia"] for x in (PC.STEPS, PC.MEDIDAS, PC.IMPRESIONES)}
    f = {k: v for k, v in f.items() if k not in fuera}
    peticion = {**PETICIONES["cadena"], **{k: [x for x in PC.PETICION[k] if x not in fuera] for k in ("solidos", "medidas")}}
    return {**f, **PA.simulacion(f, peticion)}


def girar(c: dict, eje: list, grados: float):
    """Gira el conjunto entero alrededor de su origen, en su sitio: el mismo robot, con todo torcido."""
    giro = Rotation.from_rotvec(np.radians(grados) * np.array(eje) / np.linalg.norm(eje))

    def v(p) -> list:
        return [float(x) for x in giro.apply(p)]
    for x in c["piezas"] + c["componentes"]:
        g = x["colocacion"].get("giro", {"eje": [0, 0, 1], "grados": 0})
        r = (giro * Rotation.from_rotvec(np.radians(g["grados"]) * np.array(g["eje"]))).as_rotvec()
        n = float(np.linalg.norm(r))
        x["colocacion"] = {"posicion_mm": v(x["colocacion"]["posicion_mm"]),
                           "giro": {"eje": [float(q) for q in r / n], "grados": float(np.degrees(n))}}
    for u in c.get("uniones", []):
        u["posicion_mm"], u["eje"] = v(u["posicion_mm"]), v(u["eje"])
    for j in c["juntas"]:
        j["eje"] = {"punto_mm": v(j["eje"]["punto_mm"]), "direccion": v(j["eje"]["direccion"])}
    for k in c.get("cargas", []):
        k["posicion_mm"] = v(k["posicion_mm"])
    for m in c.get("montaje", []):
        m["direccion"] = v(m["direccion"])
    c["gravedad"] = v(c["gravedad"])


class ConProyecto(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="exportar_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.p = self.t / "proyecto"

    def poner(self, ficheros: dict, p: Path | None = None):
        for ruta, datos in ficheros.items():
            ((p or self.p) / ruta).parent.mkdir(parents=True, exist_ok=True)
            ((p or self.p) / ruta).write_bytes(datos)

    def exportar(self, ficheros: dict | None = None, sin_cargas: bool = False, **al_decir) -> "Exportado":
        return Exportado(self.hacer(ficheros, sin_cargas, "mjcf", **al_decir))

    def hacer(self, ficheros: dict | None, sin_cargas: bool, formato: str, **al_decir) -> Path:
        """La carpeta que deja la orden, corrida aquí mismo, con `ficheros` puestos antes en el proyecto. `al_decir`: fase → lo
        que pasa en el proyecto justo cuando la dice."""
        if ficheros is not None:
            self.poner(ficheros)

        def decir(x):
            al_decir.get(x.get("fase"), lambda: None)()
        with mock.patch.object(X, "decir", decir), mock.patch.object(X.D, "ya_no_se_para", lambda: None):
            self.hecho = X.hacer(str(self.p), "conjunto", sin_cargas, formato)
        return self.p / "exportado" / self.hecho["id"]


class Exportado:
    """Una carpeta exportada, leída con MuJoCo."""

    def __init__(self, carpeta: Path):
        self.carpeta = carpeta
        self.xml = (carpeta / "robot.xml").read_text(encoding="utf-8")
        self.json = json.loads((carpeta / "exportado.json").read_text(encoding="utf-8"))
        self.modelo = choques.cargar(carpeta / "robot.xml")
        g = self.json["sistema"]["giro"]
        # del sistema del conjunto al de lo exportado, según exportado.json
        self.R = np.eye(3) if g is None else Rotation.from_rotvec(np.radians(g["grados"]) * np.array(g["eje"])).as_matrix()

    def datos(self, **grados):
        d = mj.MjData(self.modelo)
        for junta, a in grados.items():
            d.qpos[self.modelo.joint(junta).qposadr[0]] = np.radians(a)
        mj.mj_forward(self.modelo, d)
        return d

    def cuerpo_de(self, forma: str) -> str:
        return self.modelo.body(self.modelo.geom(forma).bodyid[0]).name

    def puntos(self, forma: str, d=None) -> np.ndarray:
        """Los puntos de una forma en el sistema del conjunto (mm): los vértices de la malla, o las esquinas de la caja o de la
        que envuelve al cilindro."""
        m, d = self.modelo, d or self.datos()
        g = m.geom(forma).id
        if m.geom_type[g] == mj.mjtGeom.mjGEOM_MESH:
            k = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]].astype(float)
        else:
            s = m.geom_size[g]
            s = s if m.geom_type[g] == mj.mjtGeom.mjGEOM_BOX else (s[0], s[0], s[1])
            v = np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]) * s
        return (v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g]) @ self.R * 1000

    def caja(self, forma: str, d=None) -> np.ndarray:
        p = self.puntos(forma, d)
        return np.array([p.min(axis=0), p.max(axis=0)])


def recibo(ficheros: dict) -> dict:
    return json.loads(ficheros[SIMULA])
