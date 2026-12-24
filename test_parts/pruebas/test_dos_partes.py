"""Pruebas de la probeta `dos_partes`: dos STL con los nombres del caso, un cuerpo cada uno, y entre los dos el hueco de
la ficha medido sobre los STL escritos. Lo común (estancas, mismos bytes, ficha, ejecutable) va en test_probetas.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from test_parts import dos_partes
from test_parts.pruebas import _medidas as M

RAIZ = Path(__file__).resolve().parents[2]
CASOS = RAIZ / "contracts" / "cases" / "prints.json"
TOL = 1e-6


class DosPartes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="dos_partes_")
        self.tmp = Path(self._tmp.name)
        self.rutas = dos_partes.generar(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def test_escribe_los_dos_stl_que_pide_el_caso_en_ese_orden(self):
        casos = {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}
        caso = casos[dos_partes.FICHA["case"]]
        self.assertEqual([r.name for r in self.rutas], caso["request"]["parts"])
        self.assertEqual([r.name for r in self.rutas], ["parte_a.stl", "parte_b.stl"])

    def test_cada_parte_es_un_solo_cuerpo_del_tamano_de_la_ficha(self):
        cotas = dos_partes.FICHA["upper_bounds"]
        for ruta in self.rutas:
            with self.subTest(parte=ruta.name):
                malla = M.leer(ruta)
                self.assertEqual(len(malla.split(only_watertight=False)), 1)
                for medido, esperado in zip(malla.extents, cotas["bloque_mm"]):
                    self.assertAlmostEqual(medido, esperado, delta=TOL)

    def test_entre_las_dos_partes_hay_un_hueco_uniforme_de_0_38_en_10_mm(self):
        cotas = dos_partes.FICHA["upper_bounds"]
        mat = M.seccion(self.rutas, cotas["height_mm"] / 2)
        self.assertEqual(len(mat.geoms), 2)
        tramos = M.perfil_hueco(mat)
        self.assertEqual(len(tramos), 1)
        y0, y1, ancho = tramos[0]
        self.assertAlmostEqual(ancho, cotas["min_gap_mm"], delta=TOL)
        self.assertAlmostEqual(y1 - y0, cotas["largo_hueco_mm"], delta=TOL)

    def test_las_dos_partes_no_se_solapan_y_apoyan_en_la_cama(self):
        (a0, a1), (b0, b1) = (M.leer(r).bounds for r in self.rutas)
        self.assertLess(a1[0], b0[0])
        self.assertAlmostEqual(b0[0] - a1[0], dos_partes.FICHA["upper_bounds"]["min_gap_mm"], delta=TOL)
        self.assertEqual((a0[2], b0[2]), (0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
