"""El MJCF y MuJoCo con masas hechas a mano (sin OCCT ni recibos): el par que pide cada junta sale de la fórmula de la
estática escrita en la propia prueba, no de lo que da el código."""

from __future__ import annotations

import math
import unittest

import numpy as np

from talos_trabajadores.comun.codigos import Parada
from talos_trabajadores.simula import masas as M
from talos_trabajadores.simula import modelo as MO

G = 9.80665


def puntual(ident, cuerpo, masa_g, centro, inercia_g_mm2=0.0):
    """Una masa en `centro` (mm); con inercia_g_mm2 > 0, la de una esfera pequeña (para que MuJoCo la admita sola)."""
    return M.Masa(ident, "payload", cuerpo, cuerpo, masa_g, np.asarray(centro, dtype=float),
                  inercia_g_mm2 * np.eye(3), "declared", "declared", "declared", "prueba")


def junta(ident, padre, hijo, eje=(0, 0, 1), punto=(0, 0, 0), limites=(-90, 90)):
    return {"id": ident, "type": "revolute", "parent": padre, "child": hijo, "axis": {"point_mm": list(punto),
            "direction": list(eje)}, "limits_deg": list(limites), "actuator": f"servo_{ident}"}


def cuerpos_en_cadena(*juntas):
    """{nombre: Cuerpo}: la base «base» y cada junta con su hijo colgando de su padre."""
    out = {"base": MO.Cuerpo("base", "base")}
    for j in juntas:
        out[j["child"]] = MO.Cuerpo(j["child"], j["child"], j["parent"], j)
        out[j["parent"]].hijos.append(j["child"])
    return out


class MasaPuntual(unittest.TestCase):
    def setUp(self):
        # gravedad hacia −Y; junta de giro alrededor de Z por el origen; la masa cuelga en (0, −L, 0) a 0°
        self.m_g, self.L_mm = 50.0, 30.0
        j = junta("rodilla", "base", "pata")
        masas = [puntual("base_m", "base", 10, (0, 0, 0), 1.0),
                 puntual("disco", "pata", 5, (0, 0, 0), 2.0),          # en el eje: no pide par
                 puntual("pie", "pata", self.m_g, (0, -self.L_mm, 0))]
        self.xml = MO.mjcf("prueba", cuerpos_en_cadena(j), masas, [0, -1, 0], {"rodilla": 1.0})
        self.sim = MO.Simulador(MO.cargar(self.xml))

    def test_el_par_es_m_g_l_por_el_seno_en_tres_angulos(self):
        for grados in (0.0, 30.0, 90.0, -45.0):
            esperado = self.m_g / 1000 * G * self.L_mm / 1000 * abs(math.sin(math.radians(grados)))
            par = self.sim.par({"rodilla": grados})["rodilla"]
            self.assertAlmostEqual(abs(par), esperado, delta=1e-12, msg=f"{grados}°")

    def test_la_masa_del_modelo_es_la_suma(self):
        self.assertAlmostEqual(MO.masa_g(MO.cargar(self.xml)), 10 + 5 + self.m_g, delta=1e-9)

    def test_el_signo_del_par_es_el_que_sostiene(self):
        # a +90° la masa queda en (+L, 0, 0) (giro antihorario alrededor de Z): la gravedad −Y la hace girar a −Z;
        # para sostenerla, el actuador empuja a +Z
        self.assertGreater(self.sim.par({"rodilla": 90.0})["rodilla"], 0)
        self.assertLess(self.sim.par({"rodilla": -90.0})["rodilla"], 0)

    def test_la_postura_lleva_cada_masa_a_su_sitio(self):
        p = self.sim.postura({"rodilla": 90.0})
        np.testing.assert_allclose(p.punto("pata", (0, -self.L_mm, 0)), (self.L_mm, 0, 0), atol=1e-9)
        punto, eje = p.ejes["rodilla"]
        np.testing.assert_allclose(punto, (0, 0, 0), atol=1e-12)
        np.testing.assert_allclose(eje, (0, 0, 1), atol=1e-12)

    def test_los_mismos_datos_dan_los_mismos_bytes(self):
        j = junta("rodilla", "base", "pata")
        masas = [puntual("base_m", "base", 10, (0, 0, 0), 1.0), puntual("disco", "pata", 5, (0, 0, 0), 2.0),
                 puntual("pie", "pata", self.m_g, (0, -self.L_mm, 0))]
        self.assertEqual(self.xml, MO.mjcf("prueba", cuerpos_en_cadena(j), masas, [0, -1, 0], {"rodilla": 1.0}))


class BarraYCarga(unittest.TestCase):
    def test_par_es_g_por_m1_r1_mas_m2_r2(self):
        # barra de 40 × 4 × 4 mm (m1 = 6 g) del eje (x = 0) a x = 40, centro en r1 = 20; carga m2 = 30 g en r2 = 40.
        # Gravedad −Z, eje Y: horizontal a 0°, el par es g·(m1·r1 + m2·r2) y a 90° (vertical), cero.
        m1, r1, m2, r2 = 6.0, 20.0, 30.0, 40.0
        a, b = 40.0, 4.0
        barra = M.Masa("barra", "part", "pata", "pata", m1, np.array([r1, 0.0, 0.0]),
                       m1 / 12 * np.diag([b * b + b * b, a * a + b * b, a * a + b * b]), "measured", "measured",
                       "measured", "prueba")
        j = junta("codo", "base", "pata", eje=(0, 1, 0), limites=(-90, 90))
        xml = MO.mjcf("barra", cuerpos_en_cadena(j), [puntual("b", "base", 1, (0, 0, 0), 1.0), barra,
                                                       puntual("load", "pata", m2, (r2, 0, 0))],
                      [0, 0, -1], {"codo": 1.0})
        sim = MO.Simulador(MO.cargar(xml))
        esperado = G * (m1 / 1000 * r1 / 1000 + m2 / 1000 * r2 / 1000)
        self.assertAlmostEqual(abs(sim.par({"codo": 0.0})["codo"]), esperado, delta=1e-12)
        self.assertAlmostEqual(abs(sim.par({"codo": 90.0})["codo"]), 0.0, delta=1e-12)
        self.assertAlmostEqual(abs(sim.par({"codo": 60.0})["codo"]), esperado * math.cos(math.radians(60)),
                               delta=1e-12)


class DosJuntas(unittest.TestCase):
    def test_el_par_de_la_cadera_incluye_lo_que_cuelga_de_la_rodilla(self):
        # cadera en el origen, rodilla a 40 mm por debajo; gravedad −Y; ejes Z. Muslo 20 g en (0, −20); tibia 10 g en
        # (0, −60); pie 50 g en (0, −80). Cadera a 90° con la rodilla a 0: todo queda horizontal a +X:
        # par cadera = g·(20·20 + 10·60 + 50·80) g·mm; par rodilla (su eje en (40, 0)) = g·(10·20 + 50·40)
        cadera = junta("cadera", "base", "muslo")
        rodilla = junta("rodilla", "muslo", "tibia", punto=(0, -40, 0))
        masas = [puntual("b", "base", 1, (0, 0, 0), 1.0), puntual("muslo", "muslo", 20, (0, -20, 0), 1.0),
                 puntual("tibia", "tibia", 10, (0, -60, 0), 1.0), puntual("pie", "tibia", 50, (0, -80, 0))]
        sim = MO.Simulador(MO.cargar(MO.mjcf("dos", cuerpos_en_cadena(cadera, rodilla), masas, [0, -1, 0],
                                             {"cadera": 1.0, "rodilla": 1.0})))
        par = sim.par({"cadera": 90.0, "rodilla": 0.0})
        self.assertAlmostEqual(abs(par["cadera"]), G * (20 * 20 + 10 * 60 + 50 * 80) * 1e-6, delta=1e-12)
        self.assertAlmostEqual(abs(par["rodilla"]), G * (10 * 20 + 50 * 40) * 1e-6, delta=1e-12)
        # con la cadera a 0 y la rodilla a 90, la cadera sostiene lo que la rodilla saca de la vertical
        par = sim.par({"cadera": 0.0, "rodilla": 90.0})
        self.assertAlmostEqual(abs(par["rodilla"]), G * (10 * 20 + 50 * 40) * 1e-6, delta=1e-12)
        self.assertAlmostEqual(abs(par["cadera"]), G * (10 * 20 + 50 * 40) * 1e-6, delta=1e-12)


class ModeloQueNoCarga(unittest.TestCase):
    def test_una_masa_negativa_da_modelo_no_carga_con_el_mensaje_de_mujoco(self):
        j = junta("rodilla", "base", "pata")
        xml = MO.mjcf("roto", cuerpos_en_cadena(j), [puntual("b", "base", 1, (0, 0, 0), 1.0),
                                                     puntual("p", "pata", -5, (0, -10, 0), 1.0)],
                      [0, -1, 0], {"rodilla": 1.0})
        with self.assertRaises(Parada) as e:
            MO.cargar(xml)
        self.assertEqual(e.exception.codigo, "model_does_not_load")
        self.assertTrue(e.exception.valores["reason"])


class AvisosDeMujoco(unittest.TestCase):
    def test_un_aviso_al_cargar_se_recoge_y_no_escribe_mujoco_log_en_la_carpeta(self):
        import os
        import tempfile
        j = junta("rodilla", "base", "pata")
        xml = MO.mjcf("aviso", cuerpos_en_cadena(j), [puntual("b", "base", 1, (0, 0, 0), 1.0),
                                                      puntual("p", "pata", 5, (0, -10, 0), 1.0)],
                      [0, -1, 0], {"rodilla": 1.0}).replace('mass="0.001"', 'mass="nan"', 1)
        antes = os.getcwd()
        with tempfile.TemporaryDirectory() as t:
            os.chdir(t)
            try:
                avisos = []
                try:
                    MO.cargar(xml, avisos)
                except Parada:
                    pass
                self.assertEqual(os.listdir(t), [])
            finally:
                os.chdir(antes)
        self.assertTrue(any("NaN" in a for a in avisos), avisos)


class Combinar(unittest.TestCase):
    def test_dos_puntuales_dan_el_centro_y_la_inercia_de_steiner(self):
        a = puntual("a", "x", 2, (0, 0, 0))
        b = puntual("b", "x", 6, (4, 0, 0))
        m, c, inercia = M.combinar([a, b])
        self.assertEqual(m, 8)
        np.testing.assert_allclose(c, (3, 0, 0))
        # Iyy = Izz = 2·3² + 6·1² = 24; Ixx = 0
        np.testing.assert_allclose(inercia, np.diag([0, 24, 24]), atol=1e-12)

    def test_la_rotacion_de_la_colocacion_es_la_de_mano_derecha(self):
        R = M.rotacion({"position_mm": [0, 0, 0], "rotation": {"axis": [0, 0, 1], "degrees": 90}})
        np.testing.assert_allclose(R @ np.array([1.0, 0, 0]), (0, 1, 0), atol=1e-15)


if __name__ == "__main__":
    unittest.main()
