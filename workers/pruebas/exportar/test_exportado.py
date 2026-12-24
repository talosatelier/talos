"""Lo que hay en la carpeta exportada, leído con MuJoCo y contra lo que se sabe por otro lado: el recibo de `simulate`, los
sólidos dibujados en el sistema del conjunto y las cajas de cada ficha."""

from __future__ import annotations

import json
import os
import re
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import mujoco as mj
import numpy as np

from generar._comun import huella

from talos_trabajadores.exportar import choques, exportado, mallas, paso, proyecto
from talos_trabajadores.generar.proyecto import Carpeta
from talos_trabajadores.simula import modelo as MO

from ._comun import CONJUNTO, G, PA, PC, R, SIMULA, ConProyecto, Exportado, cambiado, con_cajas, recibo
from ._comun import proyecto as ficheros

ETIQUETAS = re.compile(r'<(?:joint|inertial|position)(?: \w+="[^"]*")+/>')


def caja_cq(forma) -> np.ndarray:
    b = forma.BoundingBox(tolerance=1e-6)
    return np.array([[b.xmin, b.ymin, b.zmin], [b.xmax, b.ymax, b.zmax]])


def caja_ficha(f: dict) -> np.ndarray:
    """La de una caja o un cilindro a lo largo de Z de una ficha, en su sistema."""
    if f["type"] == "box":
        return np.array([f["min"], f["max"]], dtype=float)
    (x, y, z), r = f["center"], f["radius"]
    return np.array([[x - r, y - r, z], [x + r, y + r, z + f["length"]]], dtype=float)


def pares(modelo, d, vel=0, acel=0) -> np.ndarray:
    """N·m que pide cada junta en la postura de `d` para llevar esa velocidad y esa aceleración, sin contactos ni topes."""
    antes = modelo.opt.disableflags
    modelo.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_CONSTRAINT)
    d.qvel[:], d.qacc[:] = vel, acel
    mj.mj_inverse(modelo, d)
    modelo.opt.disableflags = antes
    return d.qfrc_inverse.copy()


class ComoSimula(ConProyecto):
    def contra_el_recibo(self, e: Exportado, rec: dict):
        """Masa, centro y cuerpo de cada grupo, y el par de cada junta en su peor postura, contra los datos del recibo."""
        self.assertAlmostEqual(rec["data"]["total_mass_g"], e.json["total_mass_g"], delta=1e-5)
        por_cuerpo: dict = {}
        for m in rec["data"]["masses"]:
            por_cuerpo.setdefault(m["body"], []).append(m)
        self.assertEqual(set(por_cuerpo), {e.modelo.body(b).name for b in range(1, e.modelo.nbody)})
        for n, ms in por_cuerpo.items():
            kg = sum(m["mass_g"] for m in ms) / 1000
            centro = sum(m["mass_g"] * np.array(m["center_mm"]) for m in ms) / kg / 1e6
            self.assertAlmostEqual(kg, e.modelo.body(n).mass[0], delta=1e-8)
            np.testing.assert_allclose(e.R.T @ e.modelo.body(n).ipos, centro, atol=1e-8)
        for j in rec["data"]["joints"]:
            par = pares(e.modelo, e.datos(**j["pose"]))[e.modelo.joint(j["id"]).dofadr[0]]
            self.assertAlmostEqual(j["torque_nm"], par, delta=2e-6, msg=j["id"])

    def contra_el_modelo(self, e: Exportado, vertical: bool = False):
        """El par de cada junta en varias posturas, quieta y moviéndose, el mismo que en `model.xml`: un dato sin girar, o
        girado de más, lo cambia. `vertical`: los ejes lo son, y quietas no piden nada."""
        modelo = MO.cargar(proyecto.reunir(Carpeta(self.p), "assembly").xml)
        # lo que no es del conjunto sino del motor, que `model.xml` no lleva: test_dinamica lo mira contra la ficha
        modelo.dof_armature[:], modelo.dof_damping[:] = e.modelo.dof_armature, e.modelo.dof_damping
        rng = np.random.default_rng(5)
        lo, hi = np.degrees(modelo.jnt_range).T
        mayor = 0.0
        for _ in range(8):
            q = {modelo.joint(k).name: a for k, a in enumerate(rng.uniform(lo, hi))}
            d = mj.MjData(modelo)
            d.qpos[:] = np.radians(list(q.values()))
            es = pares(modelo, d)
            np.testing.assert_allclose(pares(e.modelo, e.datos(**q)), es, atol=1e-12, err_msg=str(q))
            mueve = rng.normal(scale=(5, 500), size=(modelo.nv, 2)).T      # rad/s y rad/s²: las inercias también cuentan
            np.testing.assert_allclose(pares(e.modelo, e.datos(**q), *mueve), pares(modelo, d, *mueve), atol=1e-11)
            mayor = max(mayor, np.abs(es).max())
        self.assertEqual(vertical, mayor < 1e-3)

    def test_masas_centros_y_pares_son_los_de_simula(self):
        for nombre in ("rodilla", "pata", "cadena"):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                e = self.exportar(ficheros(nombre))
                self.contra_el_recibo(e, recibo(ficheros(nombre)))
                self.contra_el_modelo(e)

    def test_con_la_gravedad_ya_hacia_abajo_los_textos_son_los_de_modelo_xml(self):
        for nombre in ("pata", "cadena"):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                e = self.exportar(ficheros(nombre))
                self.assertIsNone(e.json["frame"]["rotation"])
                modelo = proyecto.reunir(Carpeta(self.p), "assembly").xml
                # la junta lleva además su par máximo, que en model.xml solo va en el actuador
                suyas = [re.sub(r' actuatorfrcrange="[^"]*"', "", x) for x in ETIQUETAS.findall(e.xml)]
                self.assertEqual(ETIQUETAS.findall(modelo), suyas)
                self.assertEqual(3 + 2 + 2, len(suyas))              # tres cuerpos, dos juntas y sus actuadores

    def test_la_gravedad_del_conjunto_en_cualquier_direccion_queda_hacia_abajo(self):
        muslo = self.exportar(ficheros("pata")).caja("muslo")
        for g in ([0, 1, 0], [0, 0, 1], [1, -2, 0.5], [0, 0, -9.8]):
            with self.subTest(g):
                shutil.rmtree(self.p, ignore_errors=True)
                f = cambiado("pata", lambda c: c.update(gravity=g))
                e = self.exportar(f)
                np.testing.assert_allclose(e.modelo.opt.gravity, [0, 0, -G], atol=1e-12)
                np.testing.assert_allclose(e.R @ g / np.linalg.norm(g), [0, 0, -1], atol=1e-12)
                self.contra_el_recibo(e, recibo(f))
                self.contra_el_modelo(e, vertical=g == [0, 1, 0])     # sus juntas giran en Y
                # deshecho el giro que dice export.json, todo vuelve a su sitio del conjunto
                np.testing.assert_allclose(e.caja("muslo"), muslo, atol=0.05)
                np.testing.assert_allclose(e.caja("servo_cadera.body.0"), [[-5, -10, -5], [15, 0, 5]], atol=1e-6)
                # el giro va en los datos: ningún cuerpo lleva el suyo (Isaac Sim pierde el de la base)
                self.assertFalse(e.modelo.body_pos.any())
                self.assertTrue((e.modelo.body_quat == [1, 0, 0, 0]).all())
                self.assertNotRegex(e.xml, r"<body [^>]*quat")

    def test_el_par_maximo_va_en_el_actuador_y_en_la_junta(self):
        # Newton 1.0.0 pierde el del actuador y respeta el de la junta
        e, rec = self.exportar(ficheros("pata")), recibo(ficheros("pata"))
        self.assertEqual(2, len(rec["data"]["joints"]))
        for j in rec["data"]["joints"]:
            par = j["stall_torque_nm"]
            for tope in (e.modelo.actuator(j["id"]).forcerange, e.modelo.jnt_actfrcrange[e.modelo.joint(j["id"]).id]):
                np.testing.assert_allclose(tope, [-par, par], atol=1e-6, err_msg=j["id"])

    def test_la_tension_pedida_en_simula_es_la_del_actuador_exportado(self):
        f = cambiado("rodilla", tension_v=3.7)
        self.assertEqual("request", recibo(f)["thresholds"]["voltage_v"]["origin"])
        par = recibo(f)["data"]["joints"][0]["stall_torque_nm"]
        self.assertNotEqual(recibo(ficheros("rodilla"))["data"]["joints"][0]["stall_torque_nm"], par)
        np.testing.assert_allclose(self.exportar(f).modelo.actuator("rodilla").forcerange, [-par, par], atol=1e-6)


class EnSuSitio(ConProyecto):
    def test_cada_pieza_esta_en_metros_donde_se_dibujo(self):
        e = self.exportar(ficheros("rodilla"))
        muslo, tibia = caja_cq(R.muslo(PA.SANA)), caja_cq(R.tibia(PA.SANA))
        for pieza, caja in (("muslo", muslo), ("tibia", tibia)):
            for forma in (pieza, f"{pieza}.collision"):
                np.testing.assert_allclose(e.caja(forma), caja, atol=0.05, err_msg=forma)
        # y el STL, por su cuenta: en metros y con la gravedad (+Y) hacia -Z, o sea (x, y, z) → (x, z, −y)
        t = mallas.leer(e.carpeta / "meshes" / "tibia.stl")["vertices"].reshape(-1, 3)
        (x0, y0, z0), (x1, y1, z1) = tibia / 1000
        np.testing.assert_allclose([t.min(axis=0), t.max(axis=0)], [[x0, z0, -y1], [x1, z1, -y0]], atol=5e-5)

    def test_cada_forma_del_servo_esta_donde_dice_su_ficha(self):
        e = self.exportar(ficheros("rodilla"))                       # el servo, sin girar y en el origen
        formas = json.loads(R.texto_ficha())["shapes"]
        self.assertEqual(["body", "output", "idler"], [f["component_part"] for f in formas])
        for i, f in enumerate(formas):
            for forma in (f"servo_rodilla.{f['component_part']}.{i}", f"servo_rodilla.{f['component_part']}.{i}.collision"):
                np.testing.assert_allclose(e.caja(forma), caja_ficha(f), atol=1e-6, err_msg=forma)
        # plato_1: M2x6 alomado, bajo la cabeza en (6, 0, 9.5) y hacia -Z
        np.testing.assert_allclose(e.caja("plato_1.shank"), [[5, -1, 3.5], [7, 1, 9.5]], atol=1e-6)
        np.testing.assert_allclose(e.caja("plato_1.head"), [[4, -2, 9.5], [8, 2, 11.1]], atol=1e-6)
        np.testing.assert_allclose(e.puntos("payload.pie").mean(axis=0), [0, 42, -8], atol=1e-6)

    def test_en_el_servo_al_reves_cada_parte_va_en_su_lado_y_gira_con_el(self):
        e = self.exportar(ficheros("pata"))
        esperado = {"servo_cadera.body.0": "muslo", "servo_cadera.output.1": "cadera", "servo_rodilla.body.0": "muslo",
                    "servo_rodilla.output.1": "tibia", "muslo_a_1.shank": "muslo", "cadera_a_1.shank": "cadera",
                    "tibia_b_1.head": "tibia", "payload.pie": "tibia"}
        self.assertEqual(esperado, {n: e.cuerpo_de(n) for n in esperado})
        # montada: el cuerpo, caja x −5…15, y −5…5, z −10…0 del servo girada −90° en X, y la salida, y = 0…4
        np.testing.assert_allclose(e.caja("servo_cadera.body.0"), [[-5, -10, -5], [15, 0, 5]], atol=1e-6)
        np.testing.assert_allclose(e.caja("servo_cadera.output.1"), [[-4, 0, -4], [4, 4, 4]], atol=1e-6)
        # la cadera a 90° alrededor de +Y: (x, y, z) → (z, y, −x); gira el cuerpo y la salida se queda con la base
        d = e.datos(cadera_cabeceo=90)
        np.testing.assert_allclose(e.caja("servo_cadera.body.0", d), [[-5, -10, -15], [5, 0, 5]], atol=1e-6)
        np.testing.assert_allclose(e.caja("servo_cadera.output.1", d), [[-4, 0, -4], [4, 4, 4]], atol=1e-6)

    def test_una_cabeza_avellanada_no_se_dibuja(self):
        def avellanar(c):
            c["connections"][0]["screw"]["head"] = "countersunk"
        x = json.loads(ficheros("pata")[CONJUNTO])["connections"][0]["id"]
        e = self.exportar(cambiado("pata", avellanar))
        nombres = {e.modelo.geom(g).name for g in range(e.modelo.ngeom)}
        self.assertIn(f"{x}.shank", nombres)
        self.assertNotIn(f"{x}.head", nombres)

    def test_se_ven_y_chocan_por_separado_y_ninguna_pesa(self):
        e = self.exportar(ficheros("rodilla"))
        m = e.modelo
        for g in range(m.ngeom):
            choca = m.geom(g).name.endswith(".collision")
            self.assertEqual((int(choca), int(choca), 3 if choca else 2),
                             (m.geom_contype[g], m.geom_conaffinity[g], m.geom_group[g]), m.geom(g).name)
        chocan = [m.geom(g).name.removesuffix(".collision") for g in range(m.ngeom) if m.geom_contype[g]]
        self.assertEqual(["muslo", "servo_rodilla.body.0", "servo_rodilla.idler.2", "servo_rodilla.output.1", "tibia"],
                         sorted(chocan))
        self.assertEqual(m.ngeom - 5, e.xml.count('class="visual" type='))
        self.assertEqual(5, e.xml.count('class="collision" type='))
        # sin <inertial>, MuJoCo no saca masa de las formas: no hay cuerpo que mover
        (e.carpeta / "sin.xml").write_text(re.sub(r" *<inertial .*/>\n", "", e.xml), encoding="utf-8")
        with self.assertRaisesRegex(Exception, "mass and inertia"):
            choques.cargar(e.carpeta / "sin.xml")


class Suelto(ConProyecto):
    def test_simulado_dos_segundos_aguanta_en_su_sitio_y_no_sale_despedido(self):
        # la pata: un servo muy rígido para lo que pesa; a los 2 ms de serie de MuJoCo daba vueltas enteras
        for nombre, paso_s in (("pata", 0.0005), ("cadena", 0.002), ("rodilla", 0.002)):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                e = self.exportar(ficheros(nombre))
                m, d = e.modelo, e.datos()
                self.assertEqual((paso_s, paso_s), (m.opt.timestep, e.json["step"]["s"]))
                # quieto, cada servo cede par / kp; suelto y sin nada que frene, oscila entre 0 y el doble (y algo más si se
                # juntan dos juntas)
                cede = -pares(m, e.datos()) / m.actuator_gainprm[:, 0]
                q = []
                for _ in range(round(2 / paso_s)):
                    mj.mj_step(m, d)
                    q.append(d.qpos.copy())
                self.assertLess(np.abs(q).max(), 3 * np.abs(cede).max() + 1e-6)
                np.testing.assert_allclose(np.mean(q, axis=0), cede, atol=0.1 * np.abs(cede).max() + 1e-6)

    def test_soltado_lejos_de_la_consigna_no_gana_energia(self):
        # el servo da todo su par desde 5° de error: con el integrador de serie de MuJoCo subía de un 16 a un 250 % en 10 s
        for nombre in ("rodilla", "pata", "cadena"):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                m = self.exportar(ficheros(nombre)).modelo
                m.opt.enableflags |= int(mj.mjtEnableBit.mjENBL_ENERGY)
                m.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_CONTACT)
                kp, tope = m.actuator_gainprm[:, 0], m.actuator_forcerange[:, 1]

                def energia(d) -> float:
                    """La de moverse, la del peso y la que guarda cada servo como muelle, que cede desde su par máximo."""
                    otro = mj.MjData(m)
                    otro.qpos[:], otro.qvel[:] = d.qpos, d.qvel
                    mj.mj_forward(m, otro)
                    x, llega = np.abs(d.qpos), tope / kp
                    return otro.energy.sum() + np.where(x <= llega, kp * x ** 2 / 2, tope * (x - llega / 2)).sum()
                d = mj.MjData(m)
                d.qpos[:] = np.radians(20)
                antes, mayor = energia(d), -np.inf
                for _ in range(400):                                 # 4 s
                    mj.mj_step(m, d, nstep=round(0.01 / m.opt.timestep))
                    mayor = max(mayor, energia(d))
                self.assertLess(mayor, antes * 1.05)

    def test_la_frecuencia_es_la_de_la_peor_postura_y_no_la_de_cero(self):
        m = self.exportar(ficheros("cadena")).modelo                 # doblada mueve mucho menos que estirada
        rigidez = np.diag(m.actuator_gainprm[:, 0])

        def frecuencia(q) -> float:
            """Con la matriz de masas columna a columna: el par que pide acelerar cada junta, sin el del peso."""
            d = mj.MjData(m)
            d.qpos[:] = q
            peso = pares(m, d)
            masas = np.array([pares(m, d, acel=a) - peso for a in np.eye(m.nv)])
            return float(np.sqrt(np.linalg.eigvals(np.linalg.solve(masas, rigidez)).real.max()))
        lo, hi = m.jnt_range.T
        peor = max(frecuencia((a, b)) for a in np.linspace(lo[0], hi[0], 5) for b in np.linspace(lo[1], hi[1], 37))
        self.assertGreater(peor, 2 * frecuencia((0, 0)))
        self.assertAlmostEqual(1, paso.frecuencia(m) / peor, delta=0.02)


class Empujones(ConProyecto):
    def sin_excluir(self, e: Exportado, a: str, b: str):
        """El modelo de lo exportado sin el <exclude> de ese par."""
        linea = f'    <exclude body1="{a}" body2="{b}"/>\n'
        self.assertIn(linea, e.xml)
        (e.carpeta / "otro.xml").write_text(e.xml.replace(linea, ""), encoding="utf-8")
        return choques.cargar(e.carpeta / "otro.xml")

    def test_la_base_empuja_a_su_hijo_si_no_se_excluyen(self):
        e = self.exportar(ficheros("rodilla"))
        self.assertEqual(0, e.datos().ncon)
        self.assertEqual({("servo_rodilla", "tibia")}, set(choques.montado(self.sin_excluir(e, "servo_rodilla", "tibia"))))
        [x] = e.json["excluded"]
        self.assertEqual((["servo_rodilla", "tibia"], "joint rodilla connects them"), (x["bodies"], x["reason"]))
        self.assertGreater(x["penetration_mm"], 1)

    def test_lo_que_se_toca_montado_sin_unirlo_una_junta_se_excluye_y_se_dice(self):
        # la tibia de la cadena, alargada hacia arriba (z hasta −1): se mete 4 mm en la pelvis (z desde −5)
        e = self.exportar(con_cajas(tibia=(-2, 0, -42, 2, 60, -1)))
        self.assertEqual(0, e.datos().ncon)
        x = {tuple(x["bodies"]): x for x in e.json["excluded"]}
        self.assertEqual([("pelvis", "muslo"), ("muslo", "tibia"), ("pelvis", "tibia")], list(x))
        self.assertIn("touch when assembled", x["pelvis", "tibia"]["reason"])
        self.assertAlmostEqual(4, x["pelvis", "tibia"]["penetration_mm"], delta=0.05)
        self.assertIn("tibia.collision", x["pelvis", "tibia"]["shapes"])
        self.assertEqual({("pelvis", "tibia")}, set(choques.montado(self.sin_excluir(e, "pelvis", "tibia"))))
        self.assertEqual([], [t for t in e.json["when_turning"]["touching"] if t["bodies"] == ["pelvis", "tibia"] and not t["excluded"]])

    def test_lo_que_se_toca_al_girar_se_avisa_y_no_se_excluye(self):
        # la tibia (y 0…60, z −42…−38) gira en X por (0, 0, −40): a 90° sube hasta z = 20 y pasa por la pelvis (z −5…5)
        e = self.exportar(ficheros("cadena"))
        self.assertNotIn(["pelvis", "tibia"], [x["bodies"] for x in e.json["excluded"]])
        t = [t for t in e.json["when_turning"]["touching"] if (t["joint"], t["bodies"]) == ("rodilla", ["pelvis", "tibia"])]
        self.assertEqual(1, len(t), e.json["when_turning"])
        self.assertEqual(90, t[0]["to_deg"])
        # la esquina de la pelvis (y = 10, z = −5) está a atan2(35, 10) = 74,05° del eje; la tibia, 2 mm más gruesa por lado
        self.assertAlmostEqual(74.05 - np.degrees(np.arcsin(2 / np.hypot(35, 10))), t[0]["from_deg"], delta=1)
        self.assertGreater(t[0]["penetration_mm"], 1)
        self.assertFalse(t[0]["excluded"])
        self.assertGreater(e.datos(rodilla=90).ncon, 0)

    def test_si_se_tocan_en_los_dos_extremos_son_dos_tramos(self):
        # la tibia, 45 mm a cada lado de la rodilla: da en la pelvis (y ±20, z desde −5) girada hacia los dos lados, y en medio no
        e = self.exportar(con_cajas(pelvis=(-10, -20, -5, 10, 20, 5), tibia=(-2, -45, -42, 2, 45, -38)))
        t = [t for t in e.json["when_turning"]["touching"] if (t["joint"], t["bodies"]) == ("rodilla", ["pelvis", "tibia"])]
        # la esquina de la pelvis, a atan2(35, 20) del eje; la tibia, 2 mm más gruesa por lado
        desde = np.degrees(np.arctan2(35, 20) - np.arcsin(2 / np.hypot(35, 20)))
        self.assertEqual([(-90, -np.ceil(desde)), (np.ceil(desde), 90)], [(x["from_deg"], x["to_deg"]) for x in t])
        for x in t:
            self.assertTrue(x["from_deg"] <= x["in_deg"] <= x["to_deg"] and x["penetration_mm"] > 0, x)
        self.assertEqual((0, 0), (e.datos(rodilla=0).ncon, e.datos(rodilla=np.floor(desde) - 1).ncon))

    def test_un_par_excluido_que_choca_al_girar_se_dice(self):
        # la tibia roza la pelvis montada (0,01 mm): no se empujan nunca, y al girar la rodilla se mete más de un centímetro
        e = self.exportar(con_cajas(tibia=(-2, 0, -42, 2, 60, -4.99)))
        x = {tuple(x["bodies"]): x for x in e.json["excluded"]}["pelvis", "tibia"]
        self.assertAlmostEqual(0.01, x["penetration_mm"], delta=0.002)
        t = {(t["joint"], *t["bodies"]): t for t in e.json["when_turning"]["touching"]}
        self.assertEqual({(j, "pelvis", "tibia"): True for j in ("cadera", "rodilla")},      # y ninguno de los que une una junta
                         {k: t["excluded"] for k, t in t.items()})
        self.assertGreater(t["rodilla", "pelvis", "tibia"]["penetration_mm"], 10)
        self.assertLessEqual(t["rodilla", "pelvis", "tibia"]["from_deg"], 0)
        self.assertEqual(0, e.datos(rodilla=35).ncon)                # y sigue excluido en lo que se deja

    def test_mujoco_no_da_una_malla_anterior_de_la_misma_ruta(self):
        e = self.exportar(ficheros("rodilla"))
        f = e.carpeta / "meshes" / "muslo.stl"
        t = mallas.leer(f).copy()
        t["vertices"] *= 2
        n, fecha = e.modelo.mesh_vertnum[0], f.stat()
        f.write_bytes(mallas.CABECERA + np.uint32(len(t)).tobytes() + t.tobytes())
        os.utime(f, ns=(fecha.st_atime_ns, fecha.st_mtime_ns))       # como si se escribiera en el mismo segundo
        ahora = choques.cargar(e.carpeta / "robot.xml")
        np.testing.assert_allclose(np.ptp(ahora.mesh_vert[:n], axis=0), 2 * np.ptp(e.modelo.mesh_vert[:n], axis=0), rtol=1e-4)


class Cargas(ConProyecto):
    def test_sin_cargas_falta_justo_lo_que_pesaban_y_se_dice(self):
        for nombre, lista in (("rodilla", [("pie", "tibia", 100)]),
                              ("cadena", [("m_muslo", "muslo", 20), ("m_tibia", "tibia", 20), ("pie", "tibia", 50)])):
            with self.subTest(nombre):
                shutil.rmtree(self.p, ignore_errors=True)
                con = self.exportar(ficheros(nombre))
                sin = self.exportar(sin_cargas=True)
                gramos = sum(g for _, _, g in lista)
                self.assertAlmostEqual(con.json["total_mass_g"] - gramos, sin.json["total_mass_g"], delta=1e-6)
                quedan = [m for m in recibo(ficheros(nombre))["data"]["masses"] if m["type"] != "payload"]
                for n in {m["body"] for m in quedan}:
                    ms = [m for m in quedan if m["body"] == n]
                    g = sum(m["mass_g"] for m in ms)
                    self.assertAlmostEqual(g / 1000, sin.modelo.body(n).mass[0], delta=1e-8)
                    np.testing.assert_allclose(sin.R.T @ sin.modelo.body(n).ipos,
                                               sum(m["mass_g"] * np.array(m["center_mm"]) for m in ms) / g / 1000, atol=1e-8)
                self.assertEqual((True, False), (con.json["payloads"]["inside"], sin.json["payloads"]["inside"]))
                for e in (con, sin):
                    self.assertEqual(lista, [(k["id"], k["body"], k["mass_g"]) for k in e.json["payloads"]["list"]])
                    for ident, _, g in lista:
                        self.assertIn(f"{ident} ({g} g)", e.json["payloads"]["text"])
                formas = [{x.modelo.geom(i).name for i in range(x.modelo.ngeom)} for x in (con, sin)]
                self.assertEqual({f"payload.{k}" for k, _, _ in lista}, formas[0] - formas[1])
                self.assertEqual(set(), formas[1] - formas[0])

    def test_una_carga_con_el_id_repetido_o_que_se_llama_como_otra_cosa_se_exporta(self):
        # `simulate` no mira los ids de las cargas entre sí ni con los de lo demás; MuJoCo no admite dos formas con el mismo nombre
        def con(cargas, de="", a=""):
            def cambiar(c):
                x = json.loads(json.dumps(c).replace(f'"{de}"', f'"{a}"')) if de else dict(c)
                [pie] = x["payloads"]
                x["payloads"] = [{**pie, "id": k, "mass_g": 10 + i, "position_mm": [i, 2 * i, -30 - i]} for i, k in enumerate(cargas)]
                c.clear()
                c.update(x)
            return cambiar
        for de, cargas, nombres, *cambio in (
                ("pata", ["pie", "pie", "pie"], ["payload.pie", "payload.pie.2", "payload.pie.3"]),
                ("pata", ["muslo", "servo_rodilla"], ["payload.muslo", "payload.servo_rodilla"]),      # una pieza y un componente
                # y lo demás, llamándose «carga»: lo que choca de una pieza, los cilindros de un tornillo y la parte de un componente
                ("pata", ["collision"], ["payload.collision.2"], "cadera", "payload"),
                ("pata", ["shank", "head"], ["payload.shank.2", "payload.head.2"], "muslo_a_1", "payload"),
                ("rodilla", ["idler", "idler"], ["payload.idler", "payload.idler.3"], "servo_rodilla", "payload")):
            with self.subTest(nombres):
                shutil.rmtree(self.p, ignore_errors=True)
                e = self.exportar(cambiado(de, con(cargas, *cambio)))
                bolas = [g for g in range(e.modelo.ngeom) if e.modelo.geom_type[g] == mj.mjtGeom.mjGEOM_SPHERE]
                self.assertEqual(nombres, [e.modelo.geom(g).name for g in bolas])
                for i, n in enumerate(nombres):
                    np.testing.assert_allclose(e.puntos(n).mean(axis=0), [i, 2 * i, -30 - i], atol=1e-6)
                    self.assertEqual("tibia", e.cuerpo_de(n))
                self.assertEqual(cargas, [k["id"] for k in e.json["payloads"]["list"]])
                self.assertEqual(sum(10 + i for i in range(len(cargas))), e.json["payloads"]["mass_g"])


class Avisos(ConProyecto):
    def test_si_simula_da_falla_se_exporta_y_se_avisa(self):
        # con 50 kg en el pie: se puede querer ver cómo cae, pero no por sorpresa
        e = self.exportar(cambiado("rodilla", lambda c: c["payloads"][0].update(mass_g=50_000)))
        self.assertEqual(("fails", "not_enough_torque"), (e.json["simulate"]["verdict"], e.json["simulate"]["code"]))
        self.assertEqual([f"TALOS's check that the motors hold the robot (“Stands”) fails: {e.json['simulate']['message']}"], e.json["warnings"])

    def test_un_paso_de_tiempo_muy_corto_se_avisa(self):
        self.assertEqual([], self.exportar(ficheros("pata")).json["warnings"])          # 0,5 ms
        shutil.rmtree(self.p)
        e = self.exportar(cambiado("cadena", lambda c: c.update(payloads=[]), gramos={PC.MEDIDAS["tibia"]: 0.001}))
        self.assertEqual(2e-5, e.json["step"]["s"])
        [aviso] = e.json["warnings"]
        self.assertIn("2e-05 s, 50000 steps for each second", aviso)

    def test_lo_que_avisa_mujoco_se_dice(self):
        montado = choques.montado

        def con_susto(modelo, **k):
            d = mj.MjData(modelo)
            d.qpos[:] = np.nan
            mj.mj_step(modelo, d)
            return montado(modelo, **k)
        with mock.patch.object(choques, "montado", con_susto):
            [aviso] = self.exportar(ficheros("rodilla")).json["warnings"]
        self.assertRegex(aviso, "^MuJoCo warns: .*QPOS")


class Mallas(ConProyecto):
    def test_una_pieza_con_demasiados_triangulos_va_mas_gruesa_y_se_dice(self):
        fina = {p["id"]: p for p in self.exportar(ficheros("rodilla")).json["parts"]}
        self.assertEqual({0.05}, {p["tolerance_mm"] for p in fina.values()})
        tope = fina["tibia"]["triangles"] - 1
        with mock.patch.object(mallas, "TRIANGULOS_MAX", tope):
            e = self.exportar()
        p = {p["id"]: p for p in e.json["parts"]}
        self.assertEqual(fina["muslo"], p["muslo"])
        self.assertGreater(p["tibia"]["tolerance_mm"], 0.05)
        self.assertLessEqual(p["tibia"]["triangles"], tope)
        self.assertEqual([f"tibia: the mesh is at {p['tibia']['tolerance_mm']:g} mm and not at 0.05, so that MuJoCo can read it"],
                         e.json["warnings"])

    def test_la_envolvente_dice_cuanto_rellena(self):
        p = {p["id"]: p for p in self.exportar(ficheros("pata")).json["parts"]}
        # la cadera: una placa de 12 × 2,5 × 12 con dos agujeros de Ø2,4 que la envolvente tapa
        solido = 12 * 2.5 * 12 - 2 * np.pi * 1.2 ** 2 * 2.5
        self.assertAlmostEqual(solido, p["cadera"]["volume_mm3"], delta=0.01)
        self.assertAlmostEqual(12 * 2.5 * 12 / solido, p["cadera"]["envelope_to_solid"], delta=0.001)


class Carpetas(ConProyecto):
    def test_la_carpeta_se_mueve_a_otro_sitio_y_sigue_cargando(self):
        e = self.exportar(ficheros("rodilla"))
        otra = self.t / "otro sitio" / "robot de prueba"
        shutil.copytree(e.carpeta, otra)
        shutil.rmtree(self.p)
        self.assertEqual(e.modelo.nmeshface, choques.cargar(otra / "robot.xml").nmeshface)
        for f in otra.rglob("*"):
            if f.is_file():
                for ruta in (self.t, Path.home()):
                    self.assertNotIn(str(ruta).encode(), f.read_bytes(), f.name)
                if f.suffix != ".stl":
                    self.assertNotRegex(f.read_text(encoding="utf-8"), r'"/\w', f.name)

    def test_exportado_json_dice_de_donde_sale(self):
        x, r = self.exportar(ficheros("rodilla")).json, recibo(ficheros("rodilla"))
        self.assertEqual("talos-export/1", x["format"])
        self.assertEqual({"id": "assembly", "path": CONJUNTO, "sha256": huella(ficheros("rodilla")[CONJUNTO]),
                          "name": "rodilla"}, x["assembly"])
        self.assertEqual((SIMULA, huella(ficheros("rodilla")[SIMULA]), r["code"], r["verdict"], r["command_version"]),
                         tuple(x["simulate"][k] for k in ("path", "sha256", "code", "verdict", "command_version")))
        self.assertIn("demonstration", x["what_it_is"])
        self.assertIn("mujoco", [h["name"] for h in x["tools"]])
        self.assertTrue(x["assumptions"] and x["does_not_cover"])


class SharedPhrases(unittest.TestCase):
    """Some sentences of `export.json` are replaced by others, found by how they begin. If one of the two sides is reworded alone, the
    robot keeps saying what is no longer true of it, and nothing else notices."""

    def replaced(self, before: list, after: list, begins) -> None:
        """Each beginning in `begins` is that of exactly one sentence of `before`, and that sentence is not in `after`."""
        for begin in begins:
            with self.subTest(begin):
                [sentence] = [t for t in before if t.startswith(begin)]
                self.assertNotIn(sentence, after)

    def test_in_the_usd(self):
        self.replaced(exportado.NO_CUBRE, self.in_usd()["does_not_cover"], exportado.NO_CUBRE_USD)

    def test_with_the_base_free(self):
        x, r = self.in_usd(), self.robot(None)
        r.cuerpos["b"].origen = (0, 0, 0)
        y = exportado.sin_sujetar({**x, "step": {"what_it_is": ""}}, "b", "b", r, {})
        self.replaced([*x["assumptions"], *x["does_not_cover"]], [*y["assumptions"], *y["does_not_cover"]], exportado.SUELTA)

    def test_with_every_motor_measured(self):
        begins = ("the gain of each actuator", "damping:", "the inertia of the rotor", "friction, play")
        for formato, x in (("mjcf", self.in_mjcf()), ("usd", self.in_usd())):
            with self.subTest(formato), mock.patch.object(exportado, "_motores", lambda o, r: [{"joint": "j"}]):
                y = exportado.con_motores(x, None, self.robot("measured"), formato)
                self.replaced([*x["assumptions"], *x["does_not_cover"]], [*y["assumptions"], *y["does_not_cover"]], begins)

    def in_mjcf(self) -> dict:
        return {"assumptions": exportado.SUPUESTOS, "does_not_cover": exportado.NO_CUBRE, "verified": [], "parts": [], "excluded": [], "step": {},
                "when_turning": {"touching": []}, "tools": []}

    def in_usd(self) -> dict:
        return exportado.en_usd(self.in_mjcf(), {}, "1.2.3")

    def robot(self, dinamica):
        return SimpleNamespace(cuerpos={"b": SimpleNamespace(junta=SimpleNamespace(nombre="j", dinamica=dinamica))})


if __name__ == "__main__":
    unittest.main()
