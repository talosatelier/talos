"""`exportar --formato usd --base-libre`: el mismo robot sin sujetar. Se compara con el `robot.xml` de MuJoCo del mismo conjunto, que
sale de otro código y con la base fija: movidas las juntas igual, cada cuerpo queda en el mismo sitio respecto a los demás."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import mujoco as mj
import numpy as np
from pxr import UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from talos_trabajadores.comun.demostracion import Fallo, PeticionMala
from talos_trabajadores.comun.solido import cq
from talos_trabajadores.exportar import juez, libre, paso, usd

from ._comun import BIPEDO, SO, bipedo, cambiado, girar
from ._comun import proyecto as ficheros
from .test_usd import ConUsd, Usado, a_mundo, abrir

LIBRE = {"base_libre": True}
W = cq.Workplane


def movido(u: Usado, base: str, grados: dict) -> dict:
    """{cuerpo: 4 × 4, por filas como USD} con la base donde está escrita y las juntas a esos grados, por los marcos que lee OpenUSD."""
    def marco(p, q):
        m = np.eye(4)
        m[:3, :3], m[3, :3] = a_mundo(q, np.eye(3)), np.array(p, dtype=float)
        return m
    puestos = {base: np.array(u.mundo.GetLocalToWorldTransform(u.cuerpos[base]))}
    faltan = dict(u.juntas)
    while faltan:
        n, j = next((n, j) for n, j in faltan.items() if u.nombre(j.body0) in puestos)
        del faltan[n]
        giro = np.eye(4)
        giro[:3, :3] = Rotation.from_euler("z", grados.get(n, 0), degrees=True).as_matrix().T
        puestos[u.nombre(j.body1)] = (np.linalg.inv(marco(j.localPose1Position, j.localPose1Orientation)) @ giro
                                      @ marco(j.localPose0Position, j.localPose0Orientation) @ puestos[u.nombre(j.body0)])
    return puestos


class ConLibre(ConUsd):
    def exportar_libre(self, f: dict | None = None, opciones: dict | None = None, id_: str = "conjunto_usd_libre", **mas) -> Usado:
        carpeta = self.hacer(f, False, "usd", opciones or LIBRE, **mas)
        self.assertEqual(id_, carpeta.name)
        u = Usado(abrir(carpeta / "robot.usdc"))
        u.carpeta, u.json = carpeta, json.loads((carpeta / "exportado.json").read_text(encoding="utf-8"))
        return u

    def como_en_mujoco(self, u: Usado, e, base: str):
        """Cada cuerpo, en el mismo sitio que en MuJoCo respecto a la base, en varias posturas."""
        m, rng = e.modelo, np.random.default_rng(0)
        quieto = {n: np.array(u.mundo.GetLocalToWorldTransform(p)) for n, p in u.cuerpos.items()}
        for _ in range(6):
            grados = {m.joint(i).name: float(np.degrees(rng.uniform(*m.jnt_range[i]))) for i in range(m.njnt)}
            d, aqui = e.datos(**grados), movido(u, base, grados)

            def en_mujoco(n):                                      # lo que se ha movido el cuerpo desde el montaje
                t = np.eye(4)
                t[:3, :3], t[3, :3] = d.body(n).xmat.reshape(3, 3).T, d.body(n).xpos
                return t
            quien = np.linalg.inv(en_mujoco(base))
            for n in u.cuerpos:
                np.testing.assert_allclose(np.linalg.inv(quieto[n]) @ aqui[n], en_mujoco(n) @ quien, atol=2e-6, err_msg=f"{n} {grados}")


class BaseLibre(ConLibre):
    def test_no_la_sujeta_nada_y_la_articulacion_empieza_en_ella(self):
        u = self.exportar_libre(bipedo())
        self.assertNotIn("FixedJoint", u.leido)
        [x] = u.leido["Articulation"]
        self.assertEqual("pie_i", u.nombre(x.primPath))
        self.assertTrue(u.etapa.GetPrimAtPath(x.primPath).HasAPI(UsdPhysics.RigidBodyAPI))
        self.assertFalse(u.etapa.GetDefaultPrim().HasAPI(UsdPhysics.ArticulationRootAPI))
        self.assertEqual({"cuerpo": "pie_i", "prim": "pie_i", "libre": True}, {k: u.json["base"][k] for k in ("cuerpo", "prim", "libre")})

    def test_es_el_mismo_robot_que_en_mujoco(self):
        for como, f in (("bípedo", bipedo()), ("pata torcida", cambiado("pata", lambda c: c.update(gravedad=[1, -2, 0.5])))):
            with self.subTest(como):
                e = self.exportar(f)
                u = self.exportar_libre()
                self.como_en_mujoco(u, e, e.modelo.body(1).name)
                for n in u.cuerpos:
                    kg, centro, tensor = u.inercia(n)
                    o = np.array(u.mundo.GetLocalToWorldTransform(u.cuerpos[n]))
                    np.testing.assert_allclose(o[:3, :3], np.eye(3), atol=0)
                    b = e.modelo.body(n).id
                    R = np.zeros(9)
                    mj.mju_quat2Mat(R, e.modelo.body_iquat[b])
                    R = R.reshape(3, 3)
                    self.assertAlmostEqual(1, kg / e.modelo.body_mass[b], delta=1e-6)
                    np.testing.assert_allclose(centro + o[3, :3], e.modelo.body_ipos[b], atol=2e-8)
                    np.testing.assert_allclose(tensor, R @ np.diag(e.modelo.body_inertia[b]) @ R.T, atol=2e-6 * np.trace(tensor))
                    for f_, prim in u.formas(n, "visual").items():
                        g = e.modelo.geom(f_).id
                        if e.modelo.geom_type[g] != mj.mjtGeom.mjGEOM_SPHERE:
                            np.testing.assert_allclose(u.puntos(prim).mean(axis=0) * 1000 @ e.R, e.puntos(f_).mean(axis=0), atol=2e-3)

    def test_cada_cuerpo_tiene_el_origen_en_su_junta_y_la_base_en_su_centro(self):
        u = self.exportar_libre(bipedo())
        for j in u.juntas.values():
            np.testing.assert_array_equal(np.zeros(3), np.array(j.localPose1Position))
        np.testing.assert_array_equal(np.zeros(3), u.inercia("pie_i")[1])

    def test_lo_que_choca_no_pasa_de_64_vertices_y_dice_cuanto_se_queda_corto(self):
        u = self.exportar_libre(ficheros("rodilla"))
        reducidas = 0
        for n in u.cuerpos:
            visto, choca = u.formas(n, "visual"), u.formas(n, "choque")
            for pieza in [p for p in u.json["piezas"] if p["cuerpo"] == n]:
                v, c = u.puntos(visto[pieza["id"]]), u.puntos(choca[pieza["id"]])
                self.assertLessEqual(len(c), libre.VERTICES)
                self.assertTrue({tuple(x) for x in c} <= {tuple(x) for x in v})
                planos = ConvexHull(c).equations
                corto = float((v @ planos[:, :3].T + planos[:, 3]).max()) * 1000
                self.assertLessEqual(corto, pieza["envolvente_corta_mm"] + 1e-3)
                self.assertLess(pieza["envolvente_corta_mm"], 0.3)
                reducidas += len(ConvexHull(v).vertices) > libre.VERTICES
        self.assertGreater(reducidas, 0, "ninguna pieza tenía más de 64: esta prueba no mira nada")

    def test_quien_lo_coloca_coloca_la_base(self):
        """Isaac Lab pone donde se le diga el prim del robot, no el de su base: si la base estuviera aparte, saldría a doble altura."""
        fija, suelta = self.exportar_usd(bipedo()), self.exportar_libre()
        donde = lambda u, prim: np.array(UsdGeom.Xformable(prim).GetLocalTransformation())[3, :3]  # noqa: E731
        robot = suelta.etapa.GetDefaultPrim()
        np.testing.assert_allclose(donde(suelta, robot), suelta.json["base"]["origen_m"], atol=1e-12)
        np.testing.assert_array_equal(donde(suelta, robot.GetChild(suelta.json["base"]["prim"])), 0)
        self.assertFalse(fija.etapa.GetDefaultPrim().GetAttribute("xformOp:translate"))

    def test_newton_no_busca_contactos_de_lejos(self):
        """Isaac Lab da por contacto lo que está a menos de 10 mm: en el robot de 15 servos, de pie, 166 en vez de 16. Con la base fija no
        se escribe."""
        fija, suelta = self.exportar_usd(bipedo()), self.exportar_libre()
        for u, hay in ((fija, None), (suelta, 0.0)):
            for ruta in u.que_chocan:
                self.assertEqual(hay, u.etapa.GetPrimAtPath(ruta).GetAttribute("newton:contactGap").Get(), ruta)

    def test_every_joint_says_how_soft_its_stops_are(self):
        """With the ones Newton puts by default, a joint bounces on its limit until the robot blows up. With the base fixed they are not
        written: nobody has measured it there."""
        fixed, free = self.exportar_usd(bipedo()), self.exportar_libre()
        for u, written in ((fixed, None), (free, ("double[]", [0.02, 1.0]))):
            self.assertEqual(4, len(u.juntas))
            for name, x in u.juntas.items():
                a = u.etapa.GetPrimAtPath(x.primPath).GetAttribute("mjc:solreflimit")
                self.assertEqual(written, (str(a.GetTypeName()), list(a.Get())) if a else None, name)

    def test_with_rounded_parts_at_an_angle_and_feet_of_a_few_millimetres(self):
        """Legs with rounded edges opened 6°, and pads with rounded edges for feet: not the shapes that come out of boxes."""
        def rounded(x0, y0, z0, x1, y1, z1):
            box = W(origin=((x0 + x1) / 2, (y0 + y1) / 2, z0)).box(x1 - x0, y1 - y0, z1 - z0, centered=(True, True, False))
            return (box.edges().fillet(1) if z1 - z0 < 5 else box.edges("|Z").fillet(3.99)).val()

        def open_legs(c):
            for p, degrees in zip(c["piezas"], (0, -6, 0, 6, 0), strict=True):
                if degrees:
                    p["colocacion"]["giro"] = {"eje": [1, 0.4, 0], "grados": degrees}
        with mock.patch.object(SO, "caja", rounded), mock.patch.dict(BIPEDO, pie_i=(-3, 12, 0, 3, 18, 3), pie_d=(-3, -18, 0, 3, -12, 3)):
            u = self.exportar_libre(bipedo(open_legs))
        short = {p["id"]: p["envolvente_corta_mm"] for p in u.json["piezas"]}
        self.assertGreater(short["pie_i"], 0.01)
        self.assertLess(max(short.values()), 0.15)

    def test_solo_en_usd(self):
        with self.assertRaises(PeticionMala) as e:
            self.hacer(bipedo(), False, "mjcf", LIBRE)
        self.assertIn("--formato usd", e.exception.texto)

    def test_no_pisa_la_de_la_base_fija_y_lo_dice_en_su_json(self):
        fija = self.exportar_usd(bipedo())
        suelta = self.exportar_libre()
        self.assertTrue((fija.carpeta / "robot.usdc").exists())
        self.assertIn("the base, fixed to the world", fija.json["supuestos"])
        self.assertNotIn("the base, fixed to the world", suelta.json["supuestos"])
        self.assertNotIn("base", fija.json)
        self.assertTrue(any("the ground" in x for x in suelta.json["no_cubre"]))
        [probado] = [x for x in suelta.json["no_cubre"] if x.startswith("the simulators:")]
        self.assertIn("in Isaac Lab 3.0.0 (with Newton), on the CPU; in Isaac Sim, it was not", probado)

    def test_el_paso_de_tiempo_vale_con_la_base_suelta(self):
        """Suelta, la base también se mueve y el muelle del servo tiene menos masa que mover: en la cadena, oscila seis veces más deprisa."""
        e, u = self.exportar(ficheros("cadena")), self.exportar_libre()
        espec = mj.MjSpec.from_file(str(e.carpeta / "robot.xml"))
        espec.body("pelvis").add_freejoint()
        suelto = espec.compile()
        self.assertLess(u.json["paso"]["s"], e.json["paso"]["s"] / 5)
        self.assertLessEqual(u.json["paso"]["s"] * paso.frecuencia(suelto), paso.FRECUENCIA_POR_PASO)
        with self.assertRaisesRegex(Fallo, "the time step"):     # y el juez no da por bueno el de la base fija
            juez.ritmo_suelto(e.carpeta / "robot.xml", e.json["paso"]["s"])


class Ligera(unittest.TestCase):
    def test_una_esfera_se_queda_en_64_por_dentro_y_cerrada(self):
        p = np.random.default_rng(3).normal(size=(4000, 3))
        p = (p / np.linalg.norm(p, axis=1, keepdims=True) * 0.02 + [1, 2, 3]).astype(np.float32)
        t = libre.ligera(p)
        self.assertEqual(np.float32, t.dtype)
        v = np.unique(t.reshape(-1, 3), axis=0)
        self.assertEqual(64, len(v))
        self.assertTrue({tuple(x) for x in v} <= {tuple(x) for x in p})
        a, b, c = t.astype(float).transpose(1, 0, 2)
        volumen = np.einsum("ij,ij->i", a - [1, 2, 3], np.cross(b - a, c - a)).sum() / 6      # las caras, hacia fuera
        self.assertAlmostEqual(ConvexHull(v.astype(float)).volume, volumen, delta=1e-9 * 0.02)
        self.assertGreater(volumen, 0.88 * 4 / 3 * np.pi * 0.02 ** 3)

    def test_una_caja_sale_entera(self):
        p = np.array([(a, b, c) for a in (0, 1) for b in (0, 2) for c in (0, 3)] * 5 + [(0.5, 1, 1.5)], dtype=np.float32)
        self.assertEqual(8, len(np.unique(libre.ligera(p).reshape(-1, 3), axis=0)))


class DesdeOtroCuerpo(ConLibre):
    """Colgado de otro cuerpo, el robot es el mismo: lo mira `como_en_mujoco` con la base fija en el pie."""

    def test_todos_los_cuerpos_valen_de_base(self):
        vistos = []

        def espia(r, carpeta, destino):
            for base in r.cuerpos:
                usd_, camino = libre.suelta(r, base), self.t / f"desde_{base}.usdc"
                escribir(usd_, carpeta, camino)
                vistos.append((base, camino))
            return escribir(r, carpeta, destino)
        escribir = usd.escribir
        e = self.exportar(bipedo(lambda c: girar(c, [1, 2, 3], 40)))
        with mock.patch.object(usd, "escribir", espia):
            self.hacer(None, False, "usd")
        self.assertEqual(5, len(vistos))
        for base, camino in vistos:
            with self.subTest(base):
                u = Usado(abrir(camino))
                [x] = u.leido["Articulation"]
                self.assertEqual(base, u.nombre(x.primPath))
                self.assertEqual(sorted(set(u.cuerpos) - {base}), sorted(u.nombre(j.body1) for j in u.juntas.values()))
                self.como_en_mujoco(u, e, base)


if __name__ == "__main__":
    unittest.main()
