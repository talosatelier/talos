"""`exportar --formato usd`: `robot.usdc`, abierto desde el disco con el lector de física de OpenUSD, contra el `robot.xml` del
mismo conjunto en MuJoCo (que test_exportado compara con `simula`); y la orden, con y sin usd-core."""

from __future__ import annotations

import json
import math
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
import warnings
from importlib import metadata
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from unittest import mock

import numpy as np
from pxr import Gf, Sdf, Tf, Usd, UsdGeom, UsdPhysics, UsdValidation
from scipy.spatial.transform import Rotation

from generar._comun import huella, ocultas

from talos_trabajadores.comun import solido
from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.comun.ficha import _solido_de_forma, colocar
from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import juez, juez_usd, mallas, robot, usd
from talos_trabajadores.simula import modelo as MO

from ._comun import G, ConProyecto, cambiado, con_cajas
from ._comun import proyecto as ficheros

ID = "conjunto_usd"
SIN_USD = "sys.modules['pxr'] = None"                            # `import pxr` falla como si no estuviera
NOMBRE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
VERSION = re.compile(r"^usd-core==(\S+)$", re.MULTILINE)
TRABAJADORES = Path(__file__).resolve().parents[2]


def abrir(camino: Path):
    """La etapa del disco: por su ruta, USD daría la que ya tuviera abierta."""
    return Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(camino)))


def a_mundo(q, puntos) -> np.ndarray:
    """Los puntos girados por un cuaternión de Gf."""
    return Rotation.from_quat([*q.GetImaginary(), q.GetReal()]).apply(puntos)


class Usado:
    """Un USD con lo que lee de él OpenUSD; las cosas, por su nombre de verdad (displayName)."""

    def __init__(self, etapa):
        self.etapa, self.mundo = etapa, UsdGeom.XformCache()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            leido = UsdPhysics.LoadUsdPhysicsFromRange(etapa, ["/"])
        self.leido = {str(tipo).split(".")[-1]: list(x[1]) for tipo, x in leido.items()}
        self.cuerpos = {self.nombre(x.primPath): etapa.GetPrimAtPath(x.primPath) for x in self.leido["RigidBody"]}
        self.juntas = {self.nombre(x.primPath): x for x in self.leido.get("RevoluteJoint", [])}
        self.que_chocan = {x.primPath: x for tipo, xs in self.leido.items() if tipo.endswith("Shape") for x in xs}

    def nombre(self, ruta) -> str:
        return self.etapa.GetPrimAtPath(ruta).GetDisplayName()

    def chocan(self, cuerpo: str) -> list:
        """Las rutas de las formas que chocan de ese cuerpo."""
        [x] = [x for x in self.leido["RigidBody"] if x.primPath == self.cuerpos[cuerpo].GetPath()]
        return list(x.collisions)

    def inercia(self, cuerpo: str) -> tuple:
        """(kg, centro, tensor en los ejes del cuerpo)."""
        m = UsdPhysics.MassAPI(self.cuerpos[cuerpo])
        ejes = a_mundo(m.GetPrincipalAxesAttr().Get(), np.eye(3))        # por filas: adónde va cada eje principal
        return (m.GetMassAttr().Get(), np.array(m.GetCenterOfMassAttr().Get()),
                ejes.T @ np.diag(m.GetDiagonalInertiaAttr().Get()) @ ejes)

    def marcos(self, junta: str) -> list:
        """[(punto, los tres ejes por filas)] del marco de la junta en el mundo, por el padre y por el hijo."""
        j, out = self.juntas[junta], []
        for cuerpo, p, q in ((j.body0, j.localPose0Position, j.localPose0Orientation),
                             (j.body1, j.localPose1Position, j.localPose1Orientation)):
            m = np.array(self.mundo.GetLocalToWorldTransform(self.etapa.GetPrimAtPath(cuerpo)))
            out.append((np.array(p) @ m[:3, :3] + m[3, :3], a_mundo(q, np.eye(3)) @ m[:3, :3]))
        return out

    def formas(self, cuerpo: str, scope: str) -> dict:
        """nombre → prim de lo que hay en `visual` o en `choque` de ese cuerpo."""
        s = self.cuerpos[cuerpo].GetChild(scope)
        hijos = s.GetChildren() if s else []
        out = {h.GetDisplayName(): h for h in hijos}
        assert len(out) == len(hijos), "dos formas con el mismo nombre"
        return out

    def puntos(self, forma) -> np.ndarray:
        """Los puntos de una forma en el mundo (m): los de la malla, o las esquinas de la caja que envuelve a las demás."""
        if forma.IsA(UsdGeom.Mesh):
            p = np.array(UsdGeom.Mesh(forma).GetPointsAttr().Get(), dtype=float)
        else:
            if forma.IsA(UsdGeom.Cube):
                s = [UsdGeom.Cube(forma).GetSizeAttr().Get() / 2] * 3
            elif forma.IsA(UsdGeom.Cylinder):
                c = UsdGeom.Cylinder(forma)
                assert c.GetAxisAttr().Get() == "Z"
                s = [c.GetRadiusAttr().Get()] * 2 + [c.GetHeightAttr().Get() / 2]
            else:
                s = [UsdGeom.Sphere(forma).GetRadiusAttr().Get()] * 2 + [0]              # como la da Exportado.puntos
            p = np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]) * s
        m = np.array(self.mundo.GetLocalToWorldTransform(forma))
        return p @ m[:3, :3] + m[3, :3]


class ConUsd(ConProyecto):
    def exportar_usd(self, ficheros: dict | None = None, sin_cargas: bool = False, **al_decir) -> Usado:
        carpeta = self.hacer(ficheros, sin_cargas, "usd", **al_decir)
        self.assertEqual(ID, carpeta.name)
        u = Usado(abrir(carpeta / "robot.usdc"))
        u.carpeta, u.json = carpeta, json.loads((carpeta / "exportado.json").read_text(encoding="utf-8"))
        return u


class ComoElMjcf(ConUsd):
    """El USD y el MJCF del mismo conjunto son el mismo robot."""

    def comparar(self, u: Usado, e):
        m, d = e.modelo, e.datos()
        nombres = [m.body(b).name for b in range(1, m.nbody)]
        self.assertEqual(sorted(nombres), sorted(u.cuerpos))
        for n in nombres:
            b = m.body(n).id
            kg, centro, tensor = u.inercia(n)
            self.assertAlmostEqual(1, kg / m.body_mass[b], delta=1e-6)
            np.testing.assert_allclose(centro, m.body_ipos[b], atol=1e-8)
            R = Rotation.from_quat(m.body_iquat[b][[1, 2, 3, 0]]).as_matrix()
            es = R @ np.diag(m.body_inertia[b]) @ R.T
            np.testing.assert_allclose(tensor, es, atol=1e-6 * np.trace(es), err_msg=n)
            np.testing.assert_array_equal(np.array(u.mundo.GetLocalToWorldTransform(u.cuerpos[n])), np.eye(4))
        self.assertEqual([m.joint(j).name for j in range(m.njnt)], list(u.juntas))
        for j, (n, x) in enumerate(u.juntas.items()):
            hijo = m.jnt_bodyid[j]
            self.assertEqual((m.body(m.body_parentid[hijo]).name, m.body(hijo).name), (u.nombre(x.body0), u.nombre(x.body1)))
            (p0, ejes0), (p1, ejes1) = u.marcos(n)
            np.testing.assert_allclose([p0, p1], [d.xanchor[j]] * 2, atol=1e-8)
            np.testing.assert_allclose(ejes0, ejes1, atol=1e-6)
            np.testing.assert_allclose(ejes0["XYZ".index(str(x.axis))], d.xaxis[j], atol=1e-6)
            self.assertTrue(x.limit.enabled and x.drive.enabled and not x.drive.acceleration)
            np.testing.assert_allclose([x.limit.lower, x.limit.upper], np.degrees(m.jnt_range[j]), atol=1e-5)
            # N·m por grado de error: lo que da el motor a un grado, igual que con el kp de MuJoCo a un grado
            self.assertAlmostEqual(1, x.drive.stiffness / (m.actuator_gainprm[j, 0] * math.radians(1)), delta=1e-6)
            self.assertAlmostEqual(1, x.drive.forceLimit / m.actuator_forcerange[j, 1], delta=1e-6)
            self.assertEqual((0, 0, 0), (x.drive.damping, x.drive.targetPosition, x.drive.targetVelocity))
        self.assertEqual({frozenset(x["cuerpos"]) for x in e.json["excluidos"]},
                         {frozenset((n, u.nombre(o))) for n, b in u.cuerpos.items()
                          for o in UsdPhysics.FilteredPairsAPI(b).GetFilteredPairsRel().GetTargets()})
        self.assertEqual({frozenset((f, g)) for x in e.json["excluidos"] for f in u.chocan(x["cuerpos"][0])
                          for g in u.chocan(x["cuerpos"][1])},
                         {frozenset((n, o)) for n, x in u.que_chocan.items() for o in x.filteredCollisions})
        [escena] = u.leido["Scene"]
        np.testing.assert_allclose(np.array(escena.gravityDirection) * escena.gravityMagnitude, m.opt.gravity, atol=1e-6)
        self.comparar_formas(u, e, d)

    def comparar_formas(self, u: Usado, e, d):
        m, vistas = e.modelo, 0
        for n in u.cuerpos:
            suyas = {m.geom(g).name for g in range(m.ngeom) if m.geom_bodyid[g] == m.body(n).id}
            ve, choca = u.formas(n, "visual"), u.formas(n, "choque")
            self.assertEqual(suyas, {*ve, *(f"{x}.choque" for x in choca)})
            for k, f in [*ve.items(), *((f"{x}.choque", f) for x, f in choca.items())]:
                p, es = u.puntos(f) * 1000, e.puntos(k, d) @ e.R.T
                np.testing.assert_allclose([p.min(axis=0), p.max(axis=0)], [es.min(axis=0), es.max(axis=0)], atol=1e-4,
                                           err_msg=k)
                self.assertEqual("guide" if k.endswith(".choque") else "default",
                                 UsdGeom.Imageable(f).ComputePurpose(), k)
                material = m.geom(k.removesuffix(".choque")).matid[0]                     # el color con que se ve en MuJoCo
                np.testing.assert_allclose(UsdGeom.Gprim(f).GetDisplayColorAttr().Get(), [m.mat_rgba[material][:3]], atol=1e-6)
                vistas += 1
            self.assertEqual({f.GetPath() for f in choca.values()}, set(u.chocan(n)))
        self.assertEqual(m.ngeom, vistas)

    def test_es_el_mismo_robot_que_en_mujoco(self):
        for nombre in ("rodilla", "pata", "cadena"):               # gravedad en +Y; dos juntas y un servo al revés; tres cargas
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                e = self.exportar(ficheros(nombre))
                self.comparar(self.exportar_usd(), e)

    def test_con_todos_los_ejes_torcidos(self):
        e = self.exportar(cambiado("pata", lambda c: c.update(gravedad=[1, -2, 0.5])))
        u = self.exportar_usd()
        for n in u.cuerpos:
            q = UsdPhysics.MassAPI(u.cuerpos[n]).GetPrincipalAxesAttr().Get()
            self.assertLess(np.abs([q.GetReal(), *q.GetImaginary()]).max(), 0.99, "sus ejes de inercia no van torcidos")
        self.comparar(u, e)

    def test_un_par_que_se_toca_montado_y_no_lo_une_una_junta(self):
        # la junta ya separa a los que une; a estos solo los separa el filtro, y Newton 1.0.0 solo lee el de las formas
        e = self.exportar(con_cajas(tibia=(-2, 0, -42, 2, 60, -3)))
        self.assertIn(["pelvis", "tibia"], [x["cuerpos"] for x in e.json["excluidos"]])
        u = self.exportar_usd()
        self.comparar(u, e)
        pelvis, tibia = u.chocan("pelvis"), u.chocan("tibia")
        self.assertGreater(len(pelvis) * len(tibia), 1)
        for f in pelvis:
            self.assertLessEqual(set(tibia), set(u.que_chocan[f].filteredCollisions))

    def test_dos_cargas_con_el_mismo_id(self):
        def dos(c):
            [pie] = c["cargas"]
            c["cargas"] = [pie, {**pie, "masa_g": 10, "posicion_mm": [0, 0, -30]}]
        e = self.exportar(cambiado("pata", dos))
        u = self.exportar_usd()
        self.assertLessEqual({"carga.pie", "carga.pie.2"}, set(u.formas("tibia", "visual")))
        self.comparar(u, e)

    def test_sin_cargas(self):
        e = self.exportar(ficheros("cadena"), sin_cargas=True)
        u = self.exportar_usd(sin_cargas=True)
        self.comparar(u, e)
        self.assertEqual(e.json["cargas"], u.json["cargas"])
        self.assertNotIn("carga.pie", u.formas("tibia", "visual"))

    def test_es_una_sola_articulacion_con_la_base_fija(self):
        for nombre, base in (("rodilla", "servo_rodilla"), ("pata", "cadera")):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                u = self.exportar_usd(ficheros(nombre))
                [a], [fija] = u.leido["Articulation"], u.leido["FixedJoint"]
                self.assertEqual(u.etapa.GetDefaultPrim().GetPath(), a.primPath)
                # colgada de la junta fija y no de un cuerpo: así PhysX no la tiene por flotante
                self.assertEqual([fija.primPath], list(a.rootPrims))
                self.assertEqual((a.primPath, base), (fija.rel0, u.nombre(fija.body1)))
                self.assertEqual({fija.primPath, *(j.primPath for j in u.juntas.values())}, set(a.articulatedJoints))
                self.assertEqual("component", Usd.ModelAPI(u.etapa.GetDefaultPrim()).GetKind())

    def test_openusd_no_le_ve_pegas(self):
        validar = UsdValidation.ValidationContext(UsdValidation.ValidationRegistry().GetOrLoadAllValidators())
        u = self.exportar_usd(ficheros("pata"))
        self.assertEqual([], [(e.GetName(), e.GetMessage()) for e in validar.Validate(u.etapa)])
        UsdPhysics.MassAPI(u.cuerpos["tibia"]).GetMassAttr().Set(-1.0)            # y mira: una masa negativa la ve
        self.assertTrue(validar.Validate(u.etapa))

    def test_cada_cara_mira_hacia_fuera(self):
        u = self.exportar_usd(ficheros("rodilla"))
        for f in (u.formas("tibia", "visual")["tibia"], u.formas("tibia", "choque")["tibia"]):
            malla = UsdGeom.Mesh(f)
            self.assertEqual(("none", "rightHanded", "uniform"), (malla.GetSubdivisionSchemeAttr().Get(),
                                                                  malla.GetOrientationAttr().Get(),
                                                                  malla.GetNormalsInterpolation()))
            p, caras = u.puntos(f), np.array(malla.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)
            a, b, c = (p[caras[:, k]] for k in range(3))
            hacia = np.cross(b - a, c - a)
            self.assertGreater(np.einsum("ij,ij->i", a, hacia).sum(), 0)          # volumen con signo: la malla no va del revés
            n = np.array(malla.GetNormalsAttr().Get(), dtype=float)
            np.testing.assert_allclose(n, hacia / np.linalg.norm(hacia, axis=1, keepdims=True), atol=1e-4)

    def test_la_malla_es_la_del_stl_con_sus_vertices_en_el_mismo_orden(self):
        # Newton recorta la envolvente a 64 vértices, y lo que le queda fuera cambia con el orden: 3 mm en una pieza ordenada
        stl = mallas.leer(self.exportar(ficheros("rodilla")).carpeta / "mallas" / "tibia.stl")["vertices"]
        u = self.exportar_usd()
        for scope in ("visual", "choque"):
            malla = UsdGeom.Mesh(u.formas("tibia", scope)["tibia"])
            puntos = np.array(malla.GetPointsAttr().Get())
            np.testing.assert_array_equal(list(dict.fromkeys(map(tuple, stl.reshape(-1, 3).tolist()))), puntos)
            np.testing.assert_array_equal(stl.reshape(-1, 3), puntos[np.array(malla.GetFaceVertexIndicesAttr().Get())])

    def test_metido_por_referencia_en_otra_escena_va_entero_y_sin_su_gravedad(self):
        u = self.exportar_usd(ficheros("pata"))
        otra = Usd.Stage.CreateInMemory()
        puesto = UsdGeom.Xform.Define(otra, "/mundo/robot")
        puesto.GetPrim().GetReferences().AddReference(str(u.carpeta / "robot.usdc"))
        puesto.AddTranslateOp().Set(Gf.Vec3d(1.5, -0.7, 0.8))
        puesto.AddRotateZOp().Set(37.0)
        v = Usado(otra)
        self.assertNotIn("Scene", v.leido)
        self.assertEqual(set(u.cuerpos), set(v.cuerpos))
        gira = Rotation.from_euler("z", 37, degrees=True)
        for n in u.juntas:
            for (p, ejes), (p1, ejes1) in zip(u.marcos(n), v.marcos(n)):
                np.testing.assert_allclose(p1, gira.apply(p) + [1.5, -0.7, 0.8], atol=1e-7)
                np.testing.assert_allclose(ejes1, gira.apply(ejes), atol=1e-6)


class Escrito(unittest.TestCase):
    """Un Robot hecho a mano, para lo que ningún conjunto de las pruebas trae."""

    def escribir(self, nombre: str, cuerpos: list, solido_mm=None) -> Usado:
        """`solido_mm`: el sólido de todas las formas; sin él, el de `caja`."""
        r = robot.Robot(nombre, np.array([0, 0, -G]), {c.nombre: c for c in cuerpos}, {}, None)
        su = solido_mm or _solido_de_forma({"tipo": "caja", "min": [-10, -20, -30], "max": [10, 20, 30]})
        suyos = {f.nombre: (c.nombre, su, None, True) for c in cuerpos for f in c.formas}
        with tempfile.TemporaryDirectory() as t:
            usd.escribir(r, Path(t), Path(t) / "robot.usdc")
            u = Usado(abrir(Path(t) / "robot.usdc"))
            with mock.patch.multiple(juez_usd, solidos=lambda *_: suyos, piezas=lambda *_: {}, motores=lambda _: {}):
                juez_usd.juzgar(Path(t) / "robot.usdc", r, SimpleNamespace(S=solido, G=None, L=None), {})
        return u

    def caja(self, nombre: str) -> robot.Forma:
        return robot.Forma(nombre, "caja", "componente", True, np.zeros(3), (1.0, 0.0, 0.0, 0.0), (0.01, 0.02, 0.03))

    def test_la_inercia_conserva_sus_ejes(self):
        rng = np.random.default_rng(3)
        casos = [np.diag(d) for d in ([1, 2, 3], [3, 2, 1], [2, 3, 1.5], [2, 2, 2], [1, 1, 1.5])]
        for R in Rotation.random(20, random_state=4).as_matrix():
            casos.append(R @ np.diag(1 + rng.random(3)) @ R.T)
        for k, tensor in enumerate(casos):
            with self.subTest(k):
                tensor = np.array(tensor) * 1e-7                     # una pieza de unos gramos
                u = self.escribir("r", [robot.Cuerpo("base", None, None, (0.01, np.array([1, 2, 3]) / 100, tensor),
                                                     [self.caja("x")])])
                kg, centro, es = u.inercia("base")
                np.testing.assert_allclose(es, tensor, atol=3e-7 * np.trace(tensor))
                np.testing.assert_allclose([kg, *centro], [0.01, 0.01, 0.02, 0.03], rtol=1e-7)

    def test_un_componente_de_varios_metros_no_se_rechaza_por_el_redondeo_de_su_giro(self):
        # a 4 m, el giro redondeado a 32 bits mueve las puntas más de 0,1 µm: antes se rechazaba uno de cada veinte
        for largo in (4000, 20000):
            medio = np.array([10, 10, largo]) / 2
            for k, q in enumerate(Rotation.random(30, random_state=largo)):
                with self.subTest(largo=largo, giro=k):
                    r, (x, y, z, w) = q.as_rotvec(), q.as_quat()
                    angulo = float(np.linalg.norm(r))
                    su = colocar(_solido_de_forma({"tipo": "caja", "min": (-medio).tolist(), "max": medio.tolist()}), {
                        "posicion_mm": [0, 0, 0], "giro": {"eje": (r / angulo).tolist(), "grados": math.degrees(angulo)}})
                    f = robot.Forma("x", "caja", "componente", True, np.zeros(3), (w, x, y, z), tuple(medio / 1000))
                    self.escribir("r", [robot.Cuerpo("base", None, None, (0.01, np.zeros(3), np.eye(3) * 1e-6), [f])], su)

    def test_cada_numero_va_con_todo_lo_que_cabe_en_32_bits(self):
        q = np.array([1, -2, 3, 5]) / math.sqrt(39)
        x = usd._cuaternion(q)
        np.testing.assert_allclose([x.GetReal(), *x.GetImaginary()], q, rtol=6e-8)
        junta = robot.Junta("j", np.zeros(3), np.array([0, 0, 1.0]), (-1, 1), 1 / 3)
        inercia = (0.01, np.zeros(3), np.eye(3) * 1e-6)
        u = self.escribir("r", [robot.Cuerpo("a", None, None, inercia, [self.caja("x")]),
                                robot.Cuerpo("b", "a", junta, inercia, [self.caja("y")])])
        self.assertAlmostEqual(1, u.juntas["j"].drive.stiffness * MO.KP_GRADOS * 3, delta=1e-7)

    def test_una_cara_sin_area_no_deja_una_normal_que_no_es_un_numero(self):
        t = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 0], [1, 0, 0], [2, 0, 0]]], dtype="f4")
        etapa = Usd.Stage.CreateInMemory()
        malla = usd._malla(etapa, "/m", t)
        np.testing.assert_array_equal([[0, 0, 1], [0, 0, 0]], np.array(malla.GetNormalsAttr().Get()))

    def test_los_nombres_valen_en_usd_y_el_de_verdad_se_conserva(self):
        def cuerpo(nombre, padre, junta, *formas):
            return robot.Cuerpo(nombre, padre, junta and robot.Junta(junta, np.zeros(3), np.array([0, 0, 1.0]), (-1, 1), 0.5),
                                (0.01, np.zeros(3), np.eye(3) * 1e-6), [self.caja(f) for f in formas])
        u = self.escribir("escena", [cuerpo("juntas", None, None, "a.b.0", "a_b_0", "a_b.0"),
                                     cuerpo("visual", "juntas", "base_fija", "x")])
        for p in u.etapa.TraverseAll():
            self.assertTrue(NOMBRE.fullmatch(p.GetName()), p.GetPath())
        self.assertEqual({"juntas", "visual"}, set(u.cuerpos))
        self.assertEqual({"a.b.0", "a_b_0", "a_b.0"}, set(u.formas("juntas", "visual")))
        self.assertEqual(["base_fija"], list(u.juntas))
        for nombre, es in (("Rodilla ñandú 2.0 / prueba", "Rodilla_nandu_2_0___prueba"), ("2 patas", "_2_patas"),
                           ("机器人", "___"), ("\u0301", "_")):
            with self.subTest(nombre):
                u = self.escribir(nombre, [cuerpo("base", None, None, "x")])
                raiz = u.etapa.GetDefaultPrim()
                self.assertEqual((es, nombre), (raiz.GetName(), raiz.GetDisplayName()))


class Orden(ConUsd):
    def setUp(self):
        super().setUp()
        self.todas = self.p / "exportado"

    def correr(self, *mas, antes: str = "") -> tuple:
        return self.orden("hacer", "--proyecto", str(self.p), "--conjunto", "conjunto", *mas, antes=antes)

    def orden(self, *args, antes: str = "", despues: str = "") -> tuple:
        """(código, líneas JSON, errores) de la orden en otro proceso; `antes` y `despues`: lo que hace además ese Python."""
        codigo = (f"import sys\n{antes}\nfrom talos_trabajadores.exportar.__main__ import main\nrc = main(sys.argv[1:])\n{despues}\n"
                  "sys.exit(rc)")
        p = subprocess.run([sys.executable, "-c", codigo, *args], capture_output=True, text=True, timeout=300)
        return p.returncode, [json.loads(x) for x in p.stdout.splitlines()], p.stderr

    def bytes_de(self, carpeta) -> dict:
        return {str(f.relative_to(carpeta)): f.read_bytes() for f in sorted(carpeta.rglob("*")) if f.is_file()}

    def test_deja_el_usd_y_su_json_al_lado_del_mjcf(self):
        self.poner(ficheros("rodilla"))
        rc, x, err = self.correr("--formato", "usd")
        self.assertEqual((0, {"hecho": {"id": ID}}), (rc, x[-1]), err)
        self.assertEqual(["leyendo", "mallando", "escribiendo", "comprobando", "guardando"], [f["fase"] for f in x[:-1]])
        self.assertEqual({"robot.usdc", "exportado.json"}, set(self.bytes_de(self.todas / ID)))
        usd_solo = self.bytes_de(self.todas / ID)
        rc, x, err = self.correr(antes=SIN_USD)                      # sin --formato, el MJCF de siempre, y sin usd-core
        self.assertEqual((0, {"hecho": {"id": "conjunto_mjcf"}}), (rc, x[-1]), err)
        self.assertEqual({"conjunto_mjcf", ID}, set(os.listdir(self.todas)))
        self.assertEqual(usd_solo, self.bytes_de(self.todas / ID))

    def test_lo_que_la_persona_ha_tocado_se_aparta_y_lo_demas_se_sustituye(self):
        self.poner(ficheros("rodilla"))
        self.exportar()
        limpia = self.exportar_usd().carpeta
        una, mjcf = self.bytes_de(limpia), self.bytes_de(self.todas / "conjunto_mjcf")
        datos = una["robot.usdc"]
        self.assertEqual([{"ruta": "robot.usdc", "bytes": len(datos), "sha256": huella(datos)}],
                         json.loads(una["exportado.json"])["ficheros"])
        self.exportar_usd()
        self.assertEqual({"id": ID}, self.hecho)
        etapa = abrir(limpia / "robot.usdc")                         # con algo cambiado por quien simula
        [motor] = [p for p in etapa.Traverse() if p.IsA(UsdPhysics.RevoluteJoint)]
        UsdPhysics.DriveAPI(motor, "angular").GetDampingAttr().Set(0.001)
        etapa.GetRootLayer().Export(str(limpia / "robot.usdc"))
        tocada = self.bytes_de(limpia)
        rc, x, err = self.correr("--formato", "usd")
        self.assertEqual((0, {"hecho": {"id": ID, "apartada": f"{ID}_1"}}), (rc, x[-1]), err)
        for nombre, es in ((ID, una), (f"{ID}_1", tocada), ("conjunto_mjcf", mjcf)):
            self.assertTrue(es == self.bytes_de(self.todas / nombre), nombre)
        self.assertEqual({ID, f"{ID}_1", "conjunto_mjcf"}, set(os.listdir(self.todas)))

    def test_una_junta_que_no_puede_girar_no_se_exporta(self):
        self.poner(cambiado("pata", lambda c: c["juntas"][1].update(limites_grados=[0, 0])))
        rc, x, err = self.correr("--formato", "usd")
        self.assertEqual((1, "junta_sin_giro"), (rc, x[-1]["fallo"]["codigo"]), err)
        self.assertIn("Joint rodilla", x[-1]["fallo"]["texto"])
        self.assertFalse(self.todas.exists())

    def test_una_pieza_corrida_al_mallar_no_se_exporta_en_ningun_formato(self):
        # quien malla da también el sólido con que se comparaba la malla: los dos, en el mismo sitio malo
        self.poner(ficheros("rodilla"))
        mallar = mallas.hacer

        def corrida(S, pieza, solido, colocacion, *mas):
            if pieza == "tibia":
                colocacion = {**colocacion, "posicion_mm": [colocacion["posicion_mm"][0] + 5, *colocacion["posicion_mm"][1:]]}
            return mallar(S, pieza, solido, colocacion, *mas)
        for formato in X.FORMATOS:
            with self.subTest(formato), mock.patch.object(mallas, "hacer", corrida), self.assertRaises(Fallo) as e:
                self.hacer(None, False, formato)
            self.assertEqual("no_cuadra", e.exception.codigo)
            self.assertIn("the mesh of tibia is not that of its part", e.exception.texto)
            self.assertFalse(self.todas.exists())

    def test_sin_usd_core_dice_que_falta_y_como_ponerla(self):
        self.poner(ficheros("rodilla"))
        rc, x, err = self.correr("--formato", "usd", antes=SIN_USD)
        self.assertEqual((1, "sin_usd"), (rc, x[-1]["fallo"]["codigo"]), err)
        self.assertEqual(["leyendo"], [f["fase"] for f in x[:-1]])
        texto = x[-1]["fallo"]["texto"]
        self.assertIn(X.USD_CORE, texto)
        self.assertIn(sys.executable, texto)                         # en qué Python ponerlo
        self.assertFalse(self.todas.exists())

    def test_usd_core_que_esta_y_no_carga_dice_que_se_ponga_otra_vez_y_deja_por_que(self):
        self.poner(ficheros("rodilla"))
        porque = "libusd_ms.so: cannot open shared object file"
        # con un plugInfo.json roto se importa, y no falla hasta la primera escena
        a_la_primera = dedent(f"""
            import pxr
            class Usd:
                class Stage:
                    def CreateInMemory():
                        raise RuntimeError({porque!r})
            pxr.Usd = Usd""")
        for que, init, fisica, dice in (("sin sus bibliotecas", f"raise ImportError({porque!r})", None, porque),
                                        ("sin una de sus partes", "", None, "No module named 'pxr.UsdPhysics'"),
                                        ("con un fichero suyo estropeado", "", a_la_primera, porque)):
            with self.subTest(que):
                rota = self.t / que / "pxr"
                rota.mkdir(parents=True)
                (rota / "__init__.py").write_text(init)
                if fisica is not None:
                    (rota / "UsdPhysics.py").write_text(fisica)
                antes = f"sys.path.insert(0, {str(rota.parent)!r})"
                rc, x, err = self.correr("--formato", "usd", antes=antes)
                self.assertEqual((1, "sin_usd"), (rc, x[-1]["fallo"]["codigo"]), err)
                self.assertRegex(x[-1]["fallo"]["texto"], rf"does not load.*(--force-reinstall|--reinstall) {re.escape(X.USD_CORE)}”")
                self.assertIn(dice, err)                             # al registro
                self.assertFalse(self.todas.exists())
        rc, x, err = self.correr(antes=antes)                                                    # el MJCF sale igual
        self.assertEqual((0, {"hecho": {"id": "conjunto_mjcf"}}), (rc, x[-1]), err)

    def test_una_carpeta_que_se_llama_pxr_no_es_usd_core(self):
        # la que deja una desinstalación a medias, o una cualquiera donde se lanza la orden
        (self.t / "pxr").mkdir()
        self.poner(ficheros("rodilla"))
        solo_esa = ("import importlib.util as U\nfrom importlib.machinery import PathFinder\nbuscar = U.find_spec\n"
                    f"U.find_spec = lambda n, *a: PathFinder.find_spec(n, [{str(self.t)!r}]) if n == 'pxr' else buscar(n, *a)")
        for puesta, dice in ((False, "does not come with TALOS"), (True, "does not load")):
            with self.subTest(puesta=puesta):
                # sin apuntar que está puesta, basta con instalarla; si está apuntada, pip y uv no harían nada
                apuntada = f"{solo_esa}\nimport importlib.metadata as M\n" + ("" if puesta else dedent("""
                    def ninguna(nombre):
                        raise M.PackageNotFoundError(nombre)
                    M.distribution = ninguna"""))
                rc, x, err = self.orden("que-se-puede", antes=apuntada)
                usd_core = x[0]["formatos"][1]
                self.assertEqual((0, "usd", False), (rc, usd_core["formato"], usd_core["se_puede"]), err)
                self.assertIn(dice, usd_core["motivo"])

    def test_la_orden_de_instalar_se_puede_pegar_tal_cual(self):
        # un Python con espacios y comillas en su ruta, y un uv, que solo apuntan lo que se les pide
        donde = self.t / "mi carpeta d'aquí"
        donde.mkdir()
        for nombre in ("python", "uv"):
            (donde / nombre).write_text('#!/bin/sh\nprintf "%s\\n" "$0" "$@"\n')
            (donde / nombre).chmod(0o755)
        py, entorno = str(donde / "python"), {**os.environ, "PATH": f"{donde}:{os.environ['PATH']}"}
        for pip in (True, False):
            for esta in (True, False):
                def hay(nombre, pip=pip, esta=esta):
                    return SimpleNamespace(origin="x") if {"pip": pip, "pxr": esta}[nombre] else None
                with self.subTest(pip=pip, esta=esta), mock.patch.object(X, "find_spec", hay), \
                        mock.patch.object(X, "_apuntada", lambda: False), mock.patch.object(sys, "executable", py):
                    [orden] = re.findall("“(.*)”", X._sin_usd())
                    p = subprocess.run(["bash", "-c", orden], capture_output=True, text=True, env=entorno)
                    es = [py, "-m", "pip", "install"] if pip else [str(donde / "uv"), "pip", "install", "--python", py]
                    otra_vez = [("--force-reinstall" if pip else "--reinstall")] * esta
                    self.assertEqual([*es, *otra_vez, X.USD_CORE], p.stdout.splitlines(), p.stderr)

    def test_sin_sitio_en_el_disco_al_escribir_el_usd_lo_dice(self):
        # USD da el suyo, que no es un OSError: aquí, de verdad, con un tope al tamaño de lo que se escribe
        self.poner(ficheros("rodilla"))
        escribir, antes = usd.escribir, resource.getrlimit(resource.RLIMIT_FSIZE)

        def sin_que_quepa(*a):
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, antes[1]))
            try:
                return escribir(*a)
            finally:
                resource.setrlimit(resource.RLIMIT_FSIZE, antes)
        for libre, falla, dice in ((100_000, Fallo, "There is no room left on the disk"), (10 ** 12, Tf.ErrorException, "")):
            hay = mock.Mock(return_value=mock.Mock(free=libre))
            with self.subTest(libre), mock.patch.object(usd, "escribir", sin_que_quepa), \
                    mock.patch.object(shutil, "disk_usage", hay), self.assertRaisesRegex(falla, dice):
                self.exportar_usd()
            self.assertFalse(self.todas.exists())

    def test_si_el_mjcf_de_paso_no_se_puede_quitar_no_se_deja_dentro(self):
        self.poner(ficheros("rodilla"))
        quitar = shutil.rmtree

        def no_ese(sitio, ignore_errors=False, **mas):
            if Path(sitio).name != "mjcf":
                quitar(sitio, ignore_errors, **mas)
            elif not ignore_errors:
                raise PermissionError(13, "no se deja", str(sitio))
        with mock.patch.object(shutil, "rmtree", no_ese), self.assertRaises(Fallo) as e:
            self.exportar_usd()
        self.assertEqual("sin_permiso", e.exception.codigo)
        self.assertFalse(self.todas.exists())

    def test_que_se_puede_da_los_dos_formatos_y_por_que_no(self):
        # la ventana la pide al abrir el panel: sin cargar nada de lo que tarda
        ligera = "print([m for m in ('OCP', 'cadquery', 'mujoco', 'trimesh', 'pxr') if sys.modules.get(m)], file=sys.stderr)"
        mjcf = {"formato": "mjcf", "se_puede": True}
        rc, x, err = self.orden("que-se-puede", despues=ligera)
        self.assertEqual((0, [{"formatos": [mjcf, {"formato": "usd", "se_puede": True}]}], "[]\n"), (rc, x, err))
        rc, x, err = self.orden("que-se-puede", antes=SIN_USD, despues=ligera)
        self.poner(ficheros("rodilla"))
        _, falla, _ = self.correr("--formato", "usd", antes=SIN_USD)                             # lo mismo que dirá al exportar
        self.assertEqual((0, [{"formatos": [mjcf, {"formato": "usd", "se_puede": False, "motivo": falla[-1]["fallo"]["texto"]}]}],
                          "[]\n"), (rc, x, err))

    def test_la_version_que_pide_es_la_del_extra_y_la_de_las_pruebas(self):
        [fijada] = VERSION.findall((TRABAJADORES / "requirements-pruebas.lock").read_text(encoding="utf-8"))
        self.assertEqual(f"usd-core=={fijada}", X.USD_CORE)
        self.assertIn(f'\nusd = ["{X.USD_CORE}"]\n', (TRABAJADORES / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual([], VERSION.findall((TRABAJADORES / "requirements.lock").read_text(encoding="utf-8")))

    def test_un_formato_que_no_hay_es_una_peticion_mala(self):
        self.poner(ficheros("rodilla"))
        rc, x, _ = self.correr("--formato", "urdf")
        self.assertEqual((2, "peticion_mala"), (rc, x[-1]["fallo"]["codigo"]))

    def test_lo_mismo_da_los_mismos_bytes_tambien_en_otro_sitio(self):
        self.exportar_usd(ficheros("pata"))
        una = self.bytes_de(self.todas / ID)
        rc, _, err = self.correr("--formato", "usd")                 # otro proceso, encima de la que hay
        self.assertEqual(0, rc, err)
        self.assertEqual(una, self.bytes_de(self.todas / ID))
        self.p = self.t / "otra carpeta" / "con espacios"
        u = self.exportar_usd(ficheros("pata"))
        self.assertEqual(una, self.bytes_de(self.p / "exportado" / ID))
        # y nada de dentro dice dónde se hizo, ni pide otro fichero
        texto = u.etapa.GetRootLayer().ExportToString() + una["exportado.json"].decode("utf-8")
        for ruta in (self.t, Path.home()):
            self.assertNotIn(str(ruta), texto)
        self.assertEqual([], u.etapa.GetRootLayer().GetCompositionAssetDependencies())

    def test_si_el_juez_no_lo_da_por_bueno_no_queda_nada(self):
        self.poner(ficheros("rodilla"))
        escribir = usd.escribir

        def con_otra_masa(r, mallas, destino):
            rutas = escribir(r, mallas, destino)
            etapa = abrir(destino)
            p = next(p for p in etapa.Traverse() if p.GetDisplayName() == "tibia")
            UsdPhysics.MassAPI(p).GetMassAttr().Set(1.0)
            etapa.GetRootLayer().Export(str(destino))
            return rutas
        with mock.patch.object(usd, "escribir", con_otra_masa), self.assertRaises(Fallo) as e:
            self.exportar_usd()
        self.assertEqual("no_cuadra", e.exception.codigo)
        self.assertIn("tibia weighs 1000 g", e.exception.texto)
        self.assertFalse(self.todas.exists())

    def test_si_la_descripcion_no_es_la_de_simula_tampoco(self):
        # el USD se compara con la descripción; la descripción, con «Se sostiene»: un fallo de antes no pasa por bueno
        self.poner(ficheros("rodilla"))
        describir = robot.describir

        def con_otra_masa(*a):
            r = describir(*a)
            kg, centro, tensor = r.cuerpos["tibia"].inercia
            r.cuerpos["tibia"].inercia = (kg * 1.01, centro, tensor)
            return r
        with mock.patch.object(robot, "describir", con_otra_masa), self.assertRaises(Fallo) as e:
            self.exportar_usd()
        self.assertEqual("no_cuadra", e.exception.codigo)
        self.assertFalse(self.todas.exists())

    def test_a_project_in_a_folder_with_an_odd_name_leaves_the_same_bytes(self):
        plain = huella((self.hacer(ficheros("rodilla"), False, "usd") / "robot.usdc").read_bytes())
        self.p = self.t / os.fsdecode(b"odd ^ | \\ \xf1")
        self.assertEqual(plain, huella((self.hacer(ficheros("rodilla"), False, "usd") / "robot.usdc").read_bytes()))

    def test_parada_a_medias_no_deja_nada(self):
        self.poner(ficheros("rodilla"))
        p = subprocess.Popen([sys.executable, "-m", "talos_trabajadores.exportar", "hacer", "--proyecto", str(self.p),
                              "--conjunto", "conjunto", "--formato", "usd"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        for linea in p.stdout:
            if json.loads(linea).get("fase") == "comprobando":
                self.assertEqual(1, len(ocultas(self.todas)))
                p.send_signal(signal.SIGTERM)
                break
        p.communicate(timeout=60)
        self.assertEqual(128 + signal.SIGTERM, p.returncode)
        self.assertFalse(self.todas.exists())


class Json(ConUsd):
    def test_exportado_json_lleva_los_mismos_apartados_y_dice_lo_del_usd(self):
        e = self.exportar(ficheros("pata"))
        u = self.exportar_usd()
        x, y = e.json, u.json
        self.assertEqual(list(x), list(y))
        distintos = {k for k in x if x[k] != y[k]}
        self.assertEqual({"fichero", "paso", "piezas", "comprobado", "herramientas", "no_cubre", "ficheros", "huella"}, distintos)
        self.assertEqual("robot.usdc", y["fichero"])
        self.assertEqual(x["paso"]["s"], y["paso"]["s"])             # el USD no lo lleva: se dice aquí
        self.assertRegex(y["paso"]["que_es"], "carries neither the step nor the integrator.*by hand")
        self.assertRegex(y["paso"]["que_es"], "RK4.*MuJoCo.*MJCF")   # con qué se midió, y nada de PhysX
        self.assertRegex(y["paso"]["que_es"], r'Newton.*SolverMuJoCo\(model, integrator="rk4"\).*gains energy.*blowing up')
        self.assertRegex(y["paso"]["que_es"], "PhysX.*has not been measured")
        self.assertEqual(len(x["no_cubre"]), len(y["no_cubre"]))
        self.assertEqual(4, len(set(y["no_cubre"]) - set(x["no_cubre"])))
        [pares] = [t for t in y["no_cubre"] if "excluidos" in t]
        self.assertRegex(pares, "from each shape.*Newton.*Isaac.*have not been tried")
        for texto in (*y["no_cubre"], *y["comprobado"], y["paso"]["que_es"]):
            self.assertNotRegex(texto, r"<joint>|robot\.xml")
        self.assertEqual([*x["herramientas"], {"nombre": "usd-core", "version": X.USD_CORE.split("==")[1]}], y["herramientas"])
        for a, b in zip(x["piezas"], y["piezas"]):
            self.assertEqual({k: v for k, v in a.items() if k != "malla"}, {k: v for k, v in b.items() if k != "malla"})
            malla = u.etapa.GetPrimAtPath(b["malla"])
            self.assertEqual((a["id"], a["triangulos"]), (malla.GetDisplayName(), UsdGeom.Mesh(malla).GetFaceCount()))
            self.assertEqual((a["cuerpo"], "visual"), (malla.GetParent().GetParent().GetDisplayName(), malla.GetParent().GetName()))

    def test_las_formas_se_llaman_como_en_el_usd(self):
        e = self.exportar(con_cajas(tibia=(-2, 0, -42, 2, 60, -4.99)))                          # y al girar se meten más
        u = self.exportar_usd()
        for x, y in ((e.json["excluidos"], u.json["excluidos"]), (e.json["al_girar"]["se_tocan"], u.json["al_girar"]["se_tocan"])):
            self.assertTrue(x and all(f.endswith(".choque") for p in x for f in p["formas"]))
            self.assertEqual([{**p, "formas": [f.removesuffix(".choque") for f in p["formas"]]} for p in x], y)
            for p in y:
                self.assertLessEqual(set(p["formas"]), {f for cuerpo in p["cuerpos"] for f in u.formas(cuerpo, "choque")})
        self.assertEqual({**e.json["al_girar"], "se_tocan": None}, {**u.json["al_girar"], "se_tocan": None})

    def test_lo_que_dice_el_usd_de_si_mismo_es_verdad(self):
        with mock.patch.object(solido, "comparar_malla", wraps=solido.comparar_malla) as medir, \
                mock.patch.object(usd, "version", lambda: "1.2.3"):
            u = self.exportar_usd(ficheros("pata"))
        self.assertEqual({(p["tolerancia_mm"], juez.MUESTRA) for p in u.json["piezas"]}, {a.args[3:] for a in medir.call_args_list})
        [mallas_] = [t for t in u.json["comprobado"] if t.startswith("each mesh of the USD")]
        self.assertRegex(mallas_, rf"{juez.MUESTRA} of its vertices, within its tolerance; and all of them, against those OCCT gives")
        self.assertIn({"nombre": "usd-core", "version": "1.2.3"}, u.json["herramientas"])
        self.assertEqual(metadata.version("usd-core"), usd.version())
        dice = u.etapa.GetRootLayer().comment
        self.assertIn("a demonstration, not a check", dice)
        self.assertRegex(dice, r'Newton, SolverMuJoCo\(model, integrator="rk4"\).*gained energy by itself')


if __name__ == "__main__":
    unittest.main()
