"""Los giros de la descripción interna, sin conjunto ni MuJoCo: cada cuaternión, contra una matriz escrita aquí."""

from __future__ import annotations

import math
import unittest

import numpy as np

from talos_trabajadores.exportar.robot import _de_ficha, giro_de, giro_entre, hacia_abajo
from talos_trabajadores.simula import masas as M


def matriz(q) -> np.ndarray:
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


class Giros(unittest.TestCase):
    def test_el_giro_mas_corto_lleva_una_direccion_a_la_otra(self):
        rng = np.random.default_rng(7)
        abajo = np.array([0.0, 0, -1])
        casos = [(0, 1, 0), (0, 0, -1), (0, 0, 1), (1, 0, 0), (1, -2, 0.5), (0, 0, 9.8), (1e-9, 0, 1), (1e-13, 0, 1),
                 (3e-5, -2e-6, 1), *rng.normal(size=(50, 3))]
        for g in casos:
            with self.subTest(g):
                a = np.asarray(g, dtype=float) / np.linalg.norm(g)
                q = giro_entre(g, abajo)
                self.assertAlmostEqual(1.0, float(np.dot(q, q)), delta=1e-14)
                np.testing.assert_allclose(matriz(q) @ a, abajo, atol=2e-13)
                # el más corto: el ángulo que gira es el que hay entre las dos
                self.assertAlmostEqual(2 * math.atan2(np.linalg.norm(q[1:]), q[0]),
                                       math.atan2(np.linalg.norm(np.cross(a, abajo)), a @ abajo), delta=1e-12)

    def test_hacia_abajo_es_el_mas_corto_en_el_formato_de_una_colocacion(self):
        rng = np.random.default_rng(8)
        for g in [(0, 1, 0), (0, 0, 1), (1, 0, 0), (1, -2, 0.5), (0, 0, 9.8), (1e-9, 0, 1), (1e-13, 0, 1),
                  (3e-5, -2e-6, 1), (1e-9, 0, -1), *rng.normal(size=(50, 3))]:
            with self.subTest(g):
                a, x = np.asarray(g, dtype=float) / np.linalg.norm(g), hacia_abajo(g)
                self.assertEqual({"axis", "degrees"}, set(x))
                self.assertAlmostEqual(1.0, float(np.linalg.norm(x["axis"])), delta=1e-14)
                for R in (M.rotacion({"rotation": x}), matriz(giro_de({"rotation": x}))):
                    np.testing.assert_allclose(R @ a, [0, 0, -1], atol=2e-13)
                self.assertAlmostEqual(math.degrees(math.atan2(np.linalg.norm(a[:2]), -a[2])), x["degrees"], delta=1e-10)

    def test_ya_hacia_abajo_no_gira_nada(self):
        self.assertEqual((1.0, 0.0, 0.0, 0.0), giro_entre((0, 0, -3), (0, 0, -1)))
        self.assertIsNone(hacia_abajo((0, 0, -3)))

    def test_justo_al_reves_es_media_vuelta_siempre_en_el_mismo_eje(self):
        self.assertEqual({"axis": [1.0, 0.0, 0.0], "degrees": 180.0}, hacia_abajo((0, 0, 2)))

    def test_el_giro_de_una_colocacion_es_el_de_simula(self):
        self.assertEqual((1.0, 0.0, 0.0, 0.0), giro_de({"position_mm": [1, 2, 3]}))
        for eje, grados in (((0, 1, 0), 180), ((1, 0, 0), -90), ((1, 2, -3), 37.5), ((0, 0, 2), 270)):
            with self.subTest(eje, grados=grados):
                c = {"position_mm": [0, 0, 0], "rotation": {"axis": eje, "degrees": grados}}
                np.testing.assert_allclose(matriz(giro_de(c)), M.rotacion(c), atol=1e-15)

    def test_una_forma_de_ficha_va_girada_como_su_componente(self):
        # las medidas, todas distintas: con dos iguales, un giro de 90° perdido no se ve
        colocacion = {"position_mm": [3, -4, 5], "rotation": {"axis": [1, 2, -3], "degrees": 37.5}}
        caja = _de_ficha("x", {"type": "box", "min": [1, 2, 3], "max": [5, 12, 23]}, colocacion)
        esquinas = [(a, b, c) for a in (1, 5) for b in (2, 12) for c in (3, 23)]
        signos = [(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
        np.testing.assert_allclose([caja.centro + matriz(caja.giro) @ (np.array(s) * caja.medidas) for s in signos],
                                   [M.colocar_punto(colocacion, e) / 1000 for e in esquinas], atol=1e-15)
        eje = np.array([2, -1, 2]) / 3
        cil = _de_ficha("x", {"type": "cylinder", "center": [1, 2, 3], "axis": list(eje), "radius": 4, "length": 10}, colocacion)
        self.assertEqual((0.004, 0.005), cil.medidas)
        largo = matriz(cil.giro)[:, 2] * cil.medidas[1]
        np.testing.assert_allclose([cil.centro - largo, cil.centro + largo],
                                   [M.colocar_punto(colocacion, p) / 1000 for p in ([1, 2, 3], [1, 2, 3] + eje * 10)],
                                   atol=1e-15)


if __name__ == "__main__":
    unittest.main()
