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
            _HECHO[nombre] = P2.ficheros("holds")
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
        r["data"]["mass"]["value_g"] = g
        f[ruta] = R.texto_json(r)
    c = json.loads(f[CONJUNTO])
    if cambiar is not None:
        cambiar(c)
    f = {k: v for k, v in f.items() if k not in (SIMULA, PA.CARGAS)}
    f[CONJUNTO] = R.texto_json(c)
    MC = SO._pruebas_de_medir()
    montar = MC.SC.montar

    def a_esa_tension(lanzar, base, entradas, parametros, umbrales, **mas):
        return montar(lanzar, base, entradas, None if tension_v is None else {"voltage_v": tension_v}, umbrales, **mas)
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
    [tibia] = [p for p in c["parts"] if p["id"] == "tibia"]
    tibia.update(solid=PC.STEPS["muslo"], placement={"position_mm": [0, 0, -80]})
    f[CONJUNTO] = R.texto_json(c)
    fuera = {x["tibia"] for x in (PC.STEPS, PC.MEDIDAS, PC.IMPRESIONES)}
    f = {k: v for k, v in f.items() if k not in fuera}
    peticion = {**PETICIONES["cadena"], **{k: [x for x in PC.PETICION[k] if x not in fuera] for k in ("solids", "measure_receipts")}}
    return {**f, **PA.simulacion(f, peticion)}


# Un robot de dos patas: cada una, con tobillo y cadera. Está de pie en el suelo (z = 0) y mira a +X
BIPEDO = {"pie_i": (-15, 7, 0, 20, 23, 4), "pata_i": (-4, 11, 12, 4, 19, 48), "torso": (-12, -25, 56, 12, 25, 76),
          "pata_d": (-4, -19, 12, 4, -11, 48), "pie_d": (-15, -23, 0, 20, -7, 4)}


def conjunto_bipedo() -> dict:
    """La base es un pie, que es como se declara en TALOS un robot de pie: de ahí al otro van las cuatro juntas."""
    def servo(ident, pos, giro):
        return {"id": ident, "datasheet": PC.FICHA_SERVO, "placement": {"position_mm": pos, "rotation": giro}}

    def junta(ident, padre, hijo, punto, direccion, limites):
        return {"id": ident, "type": "revolute", "parent": padre, "child": hijo, "actuator": f"s_{ident}",
                "axis": {"point_mm": punto, "direction": direccion}, "limits_deg": limites}
    en_x, en_y = {"axis": [0, 1, 0], "degrees": 90}, {"axis": [1, 0, 0], "degrees": -90}
    return {"format": "talos-assembly/1", "name": "bípedo", "base": "pie_i", "gravity": [0, 0, -1],
            "parts": [{"id": k, "solid": f"parts/{k}.step", "placement": {"position_mm": [0, 0, c[2]]}}
                       for k, c in BIPEDO.items()],
            "components": [servo("s_tobillo_i", [0, 15, 9], en_y), servo("s_cadera_i", [0, 15, 52], en_x),
                            servo("s_cadera_d", [0, -15, 52], en_x), servo("s_tobillo_d", [0, -15, 9], en_y)],
            "joints": [junta("tobillo_i", "pie_i", "pata_i", [0, 15, 9], [0, 1, 0], [-30, 40]),
                       junta("cadera_i", "pata_i", "torso", [0, 15, 52], [1, 0, 0], [-20, 25]),
                       junta("cadera_d", "torso", "pata_d", [0, -15, 52], [1, 0, 0], [-25, 20]),
                       junta("tobillo_d", "pata_d", "pie_d", [0, -15, 9], [0, 1, 0], [-40, 30])],
            "payloads": [{"id": "pila", "mass_g": 30, "on": "torso", "position_mm": [5, 0, 66]}]}


def bipedo(cambiar=None) -> dict:
    c, f = conjunto_bipedo(), {PC.FICHA_SERVO: R.texto_json(PC.ficha_servo())}
    if cambiar is not None:
        cambiar(c)
    for p in c["parts"]:
        k, caja = p["id"], BIPEDO[p["id"]]
        step = SO.texto_step(SO.caja(*(v - (caja[2] if i in (2, 5) else 0) for i, v in enumerate(caja))))
        gramos = (caja[3] - caja[0]) * (caja[4] - caja[1]) * (caja[5] - caja[2]) / 1000
        f[p["solid"]] = step
        f[f"receipts/{k}.prints.json"] = SO.recibo_sintetico(p["solid"], step, gramos)
        f[f"medidas/{k}.measure.json"] = PS.recibo_de_medir(p["solid"], step, f[f"receipts/{k}.prints.json"])
    f[CONJUNTO] = R.texto_json(c)
    return {**f, **PA.simulacion(f, {**PS.PETICION, "solids": [p["solid"] for p in c["parts"]], "datasheets": [PC.FICHA_SERVO],
                                     "measure_receipts": [f"medidas/{k}.measure.json" for k in BIPEDO]})}


def declaracion() -> dict:
    """Lo que la persona dice de `bipedo` para entrenarlo."""
    return {"format": "talos-for-training/1", "base": "torso", "forward": [1, 0, 0], "feet": {"left": "pie_i", "right": "pie_d"},
            "joints": [{"id": "cadera_i", "group": "left_leg", "pose_deg": 0},
                       {"id": "tobillo_i", "group": "left_leg", "pose_deg": 0},
                       {"id": "cadera_d", "group": "right_leg", "pose_deg": 0},
                       {"id": "tobillo_d", "group": "right_leg", "pose_deg": 0}]}


def girar(c: dict, eje: list, grados: float):
    """Gira el conjunto entero alrededor de su origen, en su sitio: el mismo robot, con todo torcido."""
    giro = Rotation.from_rotvec(np.radians(grados) * np.array(eje) / np.linalg.norm(eje))

    def v(p) -> list:
        return [float(x) for x in giro.apply(p)]
    for x in c["parts"] + c["components"]:
        g = x["placement"].get("rotation", {"axis": [0, 0, 1], "degrees": 0})
        r = (giro * Rotation.from_rotvec(np.radians(g["degrees"]) * np.array(g["axis"]))).as_rotvec()
        n = float(np.linalg.norm(r))
        x["placement"] = {"position_mm": v(x["placement"]["position_mm"]),
                           "rotation": {"axis": [float(q) for q in r / n], "degrees": float(np.degrees(n))}}
    for u in c.get("connections", []):
        u["position_mm"], u["axis"] = v(u["position_mm"]), v(u["axis"])
    for j in c["joints"]:
        j["axis"] = {"point_mm": v(j["axis"]["point_mm"]), "direction": v(j["axis"]["direction"])}
    for k in c.get("payloads", []):
        k["position_mm"] = v(k["position_mm"])
    for m in c.get("assembly_steps", []):
        m["direction"] = v(m["direction"])
    c["gravity"] = v(c["gravity"])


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

    def hacer(self, ficheros: dict | None, sin_cargas: bool, formato: str, opciones: dict | None = None, **al_decir) -> Path:
        """La carpeta que deja la orden, corrida aquí mismo, con `ficheros` puestos antes en el proyecto. `al_decir`: fase → lo
        que pasa en el proyecto justo cuando la dice; `opciones`: las demás de `hacer`."""
        if ficheros is not None:
            self.poner(ficheros)

        def decir(x):
            al_decir.get(x.get("phase"), lambda: None)()
        with mock.patch.object(X, "decir", decir), mock.patch.object(X.D, "ya_no_se_para", lambda: None):
            self.hecho = X.hacer(str(self.p), "assembly", sin_cargas, formato, **(opciones or {}))
        return self.p / "exported" / self.hecho["id"]


class Exportado:
    """Una carpeta exportada, leída con MuJoCo."""

    def __init__(self, carpeta: Path):
        self.carpeta = carpeta
        self.xml = (carpeta / "robot.xml").read_text(encoding="utf-8")
        self.json = json.loads((carpeta / "export.json").read_text(encoding="utf-8"))
        self.modelo = choques.cargar(carpeta / "robot.xml")
        g = self.json["frame"]["rotation"]
        # del sistema del conjunto al de lo exportado, según export.json
        self.R = np.eye(3) if g is None else Rotation.from_rotvec(np.radians(g["degrees"]) * np.array(g["axis"])).as_matrix()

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
