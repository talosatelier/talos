"""Piezas conocidas por el programa entero (del proyecto a los ficheros que lee la ventana), mirando sus números. Sin gmsh:
las piezas son cajas y la malla se hace aquí, así que el CI las corre."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from generar._comun import conjunto_de_cajas, hacer_de_cajas

from talos_trabajadores.generar import calculo

G, E, PAR = 9.80665, 2680.0, 520.0         # m/s², MPa (PLA, ficha), N·mm del motor del XL330 trabado
FIN = 1e9


class ConPrograma(unittest.TestCase):
    cajas: list
    conjunto: dict
    pasos: list

    @classmethod
    def setUpClass(cls):
        t = tempfile.TemporaryDirectory(prefix="programa_")
        cls.addClassCleanup(t.cleanup)
        cls.h = hacer_de_cajas(cls.cajas, cls.conjunto, cls.pasos, Path(t.name))

    def cerca(self, quiero: float, hay: float, parte: float):
        self.assertAlmostEqual(1, hay / quiero, delta=parte, msg=f"se esperaba {quiero}, hay {hay}")


class Barra(ConPrograma):
    """Un listón de 18 × 3 mm atornillado al plato, con 100 g a 65 mm del eje y el motor trabado: flexión en sus dos
    planos, de la que se sabe todo. Las cabezas (M2, radio 2) pisan hasta y = 8."""
    B, T, CABEZA, LEJOS, PUNTA = 18.0, 3.0, 8.0, 65.0, 71.0
    cajas = [(-9, -9, 6.5, 9, 71, 9.5)]
    conjunto = conjunto_de_cajas({"masa_g": 100, "posicion_mm": [0, 65, 8]}, [0, 0, -1], apoyo=False)
    pasos = [[(FIN, 1.5)]] * 3

    def sigma(self, y: float) -> float:
        """En la arista más cargada: N/A no hay; M/W de los dos planos."""
        return 6 * self.flector(y) / (self.B * self.T ** 2) + 6 * PAR / (self.T * self.B ** 2)

    def flector(self, y: float) -> float:
        largo = self.PUNTA - y
        return 0.1 * G * (self.LEJOS - y) + self.peso() * largo ** 2 / 2

    def peso(self) -> float:
        """N/mm, con los gramos del laminado sintético de la pieza."""
        return 1.26e-6 * G * self.B * self.T * self.plastico()

    def plastico(self) -> float:
        return float(next(x for x in self.h.s["supuestos"] if "printed part has" in x).split("printed part has ")[1].split("%")[0]) / 100

    def test_la_tension_en_cada_punto_es_la_de_la_formula(self):
        for y in (20.0, 35.0, 50.0):
            aqui = (np.abs(self.h.x[:, 1] - y) < 0.8) & (np.abs(np.abs(self.h.x[:, 0]) - 9) < 1e-3)
            self.cerca(self.sigma(y), self.h.vm[aqui].max(), 0.03)

    def test_la_tension_maxima_es_la_de_junto_a_las_cabezas(self):
        n = self.h.numero("Maximum stress")
        self.assertEqual("MPa", n["unidad"])
        self.cerca(self.sigma(self.CABEZA + 2), n["valor"], 0.06)
        self.assertEqual("Stress in tibia", self.h.s["titulo"])

    def test_lo_que_se_mueve_es_la_flecha_con_el_material_de_la_pieza_y_en_milimetros(self):
        a, fuera = self.LEJOS - self.CABEZA, self.PUNTA - self.LEJOS
        debil, fuerte = self.B * self.T ** 3 / 12, self.T * self.B ** 3 / 12
        largo = a + fuera
        w = 0.1 * G * (a ** 3 / 3 + a ** 2 / 2 * fuera) / (E * debil) + self.peso() * largo ** 4 / (8 * E * debil)
        v = PAR * (a ** 2 / 2 + a * fuera) / (E * fuerte)                   # el par entra en la carga
        flecha = float(np.hypot(w, v))
        n = self.h.numero("Largest displacement")
        self.assertEqual("mm", n["unidad"])
        self.cerca(flecha, n["valor"], 0.1)        # entre las cabezas la barra aún cede algo: sale un 7 % más
        campo = next(k for k in self.h.s["campos"] if k["id"] == "desplazamiento")
        self.assertEqual("mm", campo["unidad"])
        modulo = np.linalg.norm(self.h.u, axis=1).max()
        self.cerca(n["valor"], modulo, 1e-3)
        self.cerca(modulo, campo["max"], 1e-6)

    def test_dice_el_material_con_que_se_ha_hecho(self):
        self.assertTrue(any("made of PLA with E 2680 MPa" in x for x in self.h.s["supuestos"]), self.h.s["supuestos"])


class Horquilla(ConPrograma):
    """Dos brazos y un puente, cogida por el plato delante y por la rueda loca detrás. No tiene fórmula: los números son los
    de la misma pieza mallada con gmsh (19-12-2026: 0,2274 mm y 3,83 MPa). Con la rueda loca fija daría 0,054 mm y
    1,98 MPa; sin ella, 0,167 mm."""
    cajas = [(-9, -9, 6.5, 9, 40, 9.5), (-9, -9, -25.5, 9, 40, -22.5), (-9, 30, -22.5, 9, 40, 6.5)]
    conjunto = conjunto_de_cajas({"masa_g": 100, "posicion_mm": [0, 35, -8]}, [0, 1, 0])
    pasos = [[(FIN, 1.5)], [(FIN, 1.5)], [(-22.5, 1.5), (6.5, 4.0), (FIN, 1.5)]]

    def test_la_rueda_loca_sujeta_y_deja_girar(self):
        self.cerca(0.2274, self.h.numero("Largest displacement")["valor"], 0.03)
        self.cerca(3.83, self.h.numero("Maximum stress")["valor"], 0.18)

    def test_atras_gira_alrededor_del_eje_del_servo_y_delante_no_se_mueve(self):
        s = self.h.s
        self.assertEqual(["empotrado", "gira"], [a["tipo"] for a in s["apoyos"]])
        for z, gira in ((9.5, False), (-25.5, True)):                    # bajo las cabezas, a 6 mm del eje
            pisa = (np.hypot(self.h.x[:, 0] - 6, self.h.x[:, 1]) < 1.6) & (np.abs(self.h.x[:, 2] - z) < 1e-3)
            self.assertGreater(pisa.sum(), 2)
            u, x = self.h.u[pisa], self.h.x[pisa]
            if not gira:
                np.testing.assert_allclose(u, 0, atol=1e-9)
                continue
            angulo = u[:, 1] / x[:, 0]                                    # u = θ × r
            self.assertGreater(abs(angulo.mean()), 1e-3)
            np.testing.assert_allclose(angulo, angulo.mean(), rtol=1e-3)
            np.testing.assert_allclose(u[:, 0], -angulo.mean() * x[:, 1], atol=1e-5)

    def test_dice_que_cuenta_con_que_la_rueda_loca_no_tiene_juego(self):
        self.assertTrue(any("The idler is taken without play" in x for x in self.h.s["supuestos"]))


class Lengueta(ConPrograma):
    """Una lengüeta de 18 × 2 mm y 13 mm de largo con un bloque de 40 mm detrás (medio kilo): lo cargado es la lengüeta.
    Apartando media pared de TODA la pieza (6,2 mm) desaparecía, y el número grande era el del bloque: 0,9 MPa."""
    cajas = [(-9, -9, 6.5, 9, 13, 8.5), (-20, 13, 6.5, 20, 53, 46.5)]
    conjunto = conjunto_de_cajas({"masa_g": 500, "posicion_mm": [0, 33, 26.5]}, [0, 0, -1], rosca=8.5, apoyo=False)
    pasos = [[(-9, 5.0), (9, 1.5), (FIN, 5.0)], [(13, 1.0), (FIN, 5.0)], [(8.5, 1.0), (FIN, 5.0)]]

    def test_el_numero_grande_es_el_de_la_lengueta(self):
        sigma = 6 * 0.5 * G * (33 - 10) / (18 * 2 ** 2) + 6 * PAR / (2 * 18 ** 2)       # en y = 10, donde acaba lo apartado
        self.cerca(sigma, self.h.numero("Maximum stress")["valor"], 0.2)
        donde = self.h.x[np.isclose(self.h.vm, self.h.numero("Maximum stress")["valor"], rtol=1e-3)]
        self.assertTrue((donde[:, 1] < 13).any(), donde)
        self.assertEqual("Stress in tibia", self.h.s["titulo"])
        self.assertIn("tope_escala", next(k for k in self.h.s["campos"] if k["id"] == "von_mises"))


class LoCargadoApartado(Lengueta):
    """Cómo se dice que lo más cargado está en lo que se aparta. Cuándo se dice, en `test_calculo.Maximos`: aquí se baja el
    listón para que la lengüeta, que tiene lo mismo junto a las cabezas que fuera, cuente."""

    @classmethod
    def setUpClass(cls):
        with mock.patch.object(calculo, "VECES_NORMAL", 0.5):
            super().setUpClass()

    test_el_numero_grande_es_el_de_la_lengueta = None

    def test_va_en_el_titulo_y_en_el_primer_numero_y_la_escala_no_se_corta(self):
        s = self.h.s
        primero, segundo, pico = s["numeros"][:3]
        self.assertRegex(s["titulo"], r"^Stress in tibia · WARNING: \d+(\.\d+)? MPa next to screws and loads, ×1(\.\d)? the "
                                      "maximum elsewhere$")
        self.assertEqual("WARNING: the highest stress is next to screws and loads", primero["nombre"])
        self.assertEqual("Maximum stress elsewhere", segundo["nombre"])
        self.assertEqual(pico["valor"], primero["valor"])
        self.assertNotIn("tope_escala", next(k for k in s["campos"] if k["id"] == "von_mises"))


if __name__ == "__main__":
    unittest.main()
