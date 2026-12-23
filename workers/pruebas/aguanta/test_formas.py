"""aguanta junto a un agujero, un escalón o una esquina (encargo C12): las dos piezas a las que 0.3.0 daba más de 1
estando por debajo, tres casos de libro con la cuenta hecha aquí y uno que no se sabe calcular y lo dice.

Los números de elementos finitos son del cálculo de g1-generar-tensiones (tetraedros cuadráticos, la tensión junto a una
esquina viva a media pared de ella) y de uno plano, corridos el 20-12-2026 sobre estas mismas piezas."""

from __future__ import annotations

import unittest

from aguanta import _comun as C

from test_parts import _aguanta_formas as F  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

G = 9.80665
PLA_BREVE, PLA_MANTENIDA = 39 * 0.25, 39 * 0.10          # MPa, tumbada: la tracción de la ficha por el factor de carga


class Formas(C.ConCarpeta):
    def de(self, hecha: tuple, nombre: str) -> tuple:
        rec, salida = self.con(hecha[0], nombre=nombre)
        return rec, salida, rec["datos"]

    def peor(self, datos: dict, caso: str) -> dict:
        return next(x for x in datos["secciones"] if x["pieza"] == "tibia" and x["caso"] == caso)

    def test_los_brazos_de_10_6_mm_no_aguantan_en_su_arranque(self):
        rec, _, d = self.de(F.brazos_estrechos(), "brazos")
        self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
        x = self.peor(d, "bloqueo_rodilla")
        # 0,52 N·m a lo ancho de un brazo de 10,6 × 3: 6·520/(3·10,6²) = 9,26 MPa, y más en la esquina del arranque.
        # Elementos finitos: 10,08 MPa (coeficiente 0,97)
        viga = 6 * 520 / (3 * 10.6 ** 2)
        self.assertAlmostEqual(x["concentracion"]["sigma_viga_mpa"], viga, delta=0.01 * viga)
        self.assertGreaterEqual(x["sigma_mpa"], 10.08)
        self.assertLess(x["sigma_mpa"], 10.08 * 1.10)
        self.assertEqual(x["concentracion"]["tipo"], "esquina_viva")
        self.assertTrue(6 < x["s_mm"] < 9, x["s_mm"])            # donde el brazo sale del disco de Ø18

    def test_la_lengueta_no_aguanta_entre_los_agujeros_de_sus_tornillos(self):
        rec, salida, d = self.de(F.lengueta(), "lengueta")
        self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
        self.assertEqual(d["zonas_sin_calcular"], [])
        x = self.peor(d, "sostener_rodilla")
        # Elementos finitos: 19,98 MPa, coeficiente 0,20
        self.assertLess(x["coeficiente"], 0.20)
        self.assertGreater(x["coeficiente"], 0.10)
        # fuera de los tornillos, la cuenta de una viga: 1 kg a 31 − y mm (el cubo es rígido y va detrás), 18 × 2 mm
        filas = [e for e in C.estaciones(rec, salida) if e["pieza"] == "tibia" and e["caso"] == "sostener_rodilla"
                 and e["concentracion"] is None and 9.5 < e["punto_mm"][1] < 15 and abs(e["area_mm2"] - 36) < 0.1]
        self.assertGreater(len(filas), 3)
        for e in filas:
            sigma = 6 * 1.0 * G * (31 - e["punto_mm"][1]) / (18 * 2 ** 2)
            self.assertAlmostEqual(e["sigma_mpa"], sigma, delta=0.06 * sigma)      # y el peso de la pieza

    def test_placa_con_agujero_a_traccion(self):
        rec, _, d = self.de(F.placa_con_agujero(), "placa")
        self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
        x = self.peor(d, "sostener_rodilla")
        # libro: σ neta = 9 kg·g/((20 − 8)·3) y Kt = 2,24 para d/W = 0,4 (Peterson, carta 4.1, sobre la sección neta)
        self.assertAlmostEqual(x["sigma_mpa"], 2.24 * 9 * G / 36, delta=0.02 * 5.5)
        self.assertAlmostEqual(x["coeficiente"], PLA_MANTENIDA / 5.49, delta=0.02)
        self.assertEqual(x["concentracion"]["tipo"], "agujero")
        self.assertAlmostEqual(x["concentracion"]["radio_mm"], 4.0, delta=0.02)
        self.assertAlmostEqual(x["s_mm"], 44.0, delta=0.1)

    def test_escalon_con_radio_a_flexion(self):
        rec, _, d = self.de(F.escalon(), "escalon")
        self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
        x = self.peor(d, "bloqueo_rodilla")
        # libro: 0,52 N·m en 12 × 3 mm y Kt = 1,62 para D/d = 1,67 y r/d = 0,167 (Peterson, carta 3.8a)
        self.assertAlmostEqual(x["sigma_mpa"], 1.62 * 6 * 520 / (3 * 12 ** 2), delta=0.03 * 11.7)
        self.assertEqual(x["concentracion"]["tipo"], "escalon")
        self.assertAlmostEqual(x["concentracion"]["radio_mm"], 2.0, delta=0.05)
        self.assertAlmostEqual(x["concentracion"]["alto_mm"], 4.0, delta=0.05)

    def test_voladizo_con_agujero_en_el_arranque(self):
        rec, _, d = self.de(F.voladizo_con_agujero(), "voladizo")
        self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
        x = self.peor(d, "sostener_rodilla")
        # libro: 215 g a 45 mm, σ neta = 6·M/((20 − 6)·4²) y Kt = 1,99 para d/t = 1,5 y d/W = 0,3 (placa flexada a lo
        # fino: Pilkey); la pieza pesa 5 g y suma
        sin_peso = 1.99 * 6 * 0.215 * G * 45 / (14 * 16)
        self.assertGreater(x["sigma_mpa"], sin_peso)
        self.assertLess(x["sigma_mpa"], 1.06 * sin_peso)
        self.assertEqual(x["concentracion"]["tipo"], "agujero")
        self.assertAlmostEqual(x["s_mm"], 15.0, delta=0.2)

    def test_un_hueco_de_lados_torcidos_no_se_sabe_calcular_y_lo_dice(self):
        rec, _, d = self.de(F.marco(), "marco")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "zona_sin_calcular"), rec["mensaje"])
        # elementos finitos: 16,04 MPa en el arranque de un lado, coeficiente 0,61; lo calculado pasa de 1
        self.assertIsNone(d["coeficiente_min"])
        self.assertIsNone(d["donde"])
        self.assertGreater(d["lo_calculado"]["coeficiente"], 1.0)
        [z] = d["zonas_sin_calcular"]
        self.assertEqual(z["pieza"], "tibia")
        self.assertLess(z["cota"], 0.61)
        self.assertGreater(z["cota"], 0.3)
        self.assertTrue(15 < z["desde_mm"] < 20 and 44 < z["hasta_mm"] < 49, z)        # el hueco va de 16 a 48 mm
        self.assertIn("tibia from ", rec["mensaje"])
        self.assertIn("it is not the safety factor of the part", rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
