"""Pruebas de lo común de las probetas: extruir, STL binario determinista y estanqueidad."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import MultiPolygon, box

from test_parts import _malla


class Extruir(unittest.TestCase):
    def test_una_caja_extruida_es_estanca_y_tiene_su_volumen(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "c.stl"
            _malla.escribir_stl(_malla.extruir(box(0, 0, 2, 3), 4.0), ruta)
            self.assertTrue(_malla.es_estanca(ruta))
            import trimesh
            self.assertAlmostEqual(trimesh.load(str(ruta), file_type="stl").volume, 24.0, places=5)

    def test_un_poligono_con_agujero_y_vertices_alineados_sale_estanco(self):
        placa = box(0, 0, 10, 10).difference(box(4, 4, 6, 6)).union(box(2, 9.99, 2.09, 10.3))
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "p.stl"
            _malla.escribir_stl(_malla.extruir(placa, 2.0), ruta)
            self.assertTrue(_malla.es_estanca(ruta))

    def test_dos_cuerpos_separados_son_dos_cuerpos_estancos(self):
        dos = MultiPolygon([box(0, 0, 1, 1), box(1.2, 0, 2, 1)])
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "d.stl"
            _malla.escribir_stl(_malla.extruir(dos, 1.0), ruta)
            self.assertTrue(_malla.es_estanca(ruta))
            import trimesh
            self.assertEqual(len(trimesh.load(str(ruta), file_type="stl").split(only_watertight=False)), 2)

    def test_extruir_algo_vacio_o_con_alto_no_positivo_es_error(self):
        with self.assertRaises(_malla.ErrorProbeta):
            _malla.extruir(box(0, 0, 1, 1).difference(box(-1, -1, 2, 2)), 1.0)
        with self.assertRaises(_malla.ErrorProbeta):
            _malla.extruir(box(0, 0, 1, 1), 0.0)


class StlBinario(unittest.TestCase):
    def test_cabecera_a_cero_y_normales_no_nulas(self):
        datos = _malla.stl_binario(_malla.extruir(box(0, 0, 1, 1), 1.0))
        self.assertEqual(datos[:80], b"\0" * 80)
        (n,) = struct.unpack_from("<I", datos, 80)
        self.assertEqual(n, 12)
        tri = np.frombuffer(datos[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
        self.assertTrue(np.allclose(np.linalg.norm(tri["n"], axis=1), 1.0, atol=1e-6))

    def test_un_triangulo_degenerado_se_rechaza_en_vez_de_escribir_normal_cero(self):
        vertices = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0]], float)
        with self.assertRaises(_malla.ErrorProbeta):
            _malla.stl_binario((vertices, np.array([[0, 1, 2]])))

    def test_es_estanca_dice_no_a_una_malla_abierta(self):
        vertices, caras = _malla.extruir(box(0, 0, 1, 1), 1.0)
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "abierta.stl"
            _malla.escribir_stl((vertices, caras[:-1]), ruta)
            self.assertFalse(_malla.es_estanca(ruta))


if __name__ == "__main__":
    unittest.main()
