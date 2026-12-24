"""Mutaciones del G-code de un 3MF (utilidad de las pruebas): cambian solo lo pedido y rehacen el .md5."""

from __future__ import annotations

import hashlib
import unittest
import zipfile

from talos_trabajadores.gcode_fino import mutaciones as MU

from . import _comun as C


class Mutaciones(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.f, self.s = self.cubo(capas=4)

    def gcode(self, f):
        with zipfile.ZipFile(f) as z:
            g = z.read("Metadata/plate_1.gcode").decode()
            return g, z.read("Metadata/plate_1.gcode.md5").decode(), sorted(z.namelist())

    def test_cambiar_gcode_rehace_el_md5_y_deja_el_resto_igual(self):
        m = MU.cambiar_gcode(self.f, self.t / "m.3mf", lambda g: g.replace("Outer wall", "Inner wall"))
        g, md5, nombres = self.gcode(m)
        self.assertNotIn("Outer wall", g)
        self.assertEqual(md5, hashlib.md5(g.encode()).hexdigest().upper())
        self.assertEqual(nombres, self.gcode(self.f)[2])
        with zipfile.ZipFile(self.f) as a, zipfile.ZipFile(m) as b:
            self.assertEqual(a.read("3D/3dmodel.model"), b.read("3D/3dmodel.model"))

    def test_borrar_circulo_quita_la_e_solo_en_las_capas_y_cerca_del_centro(self):
        m = MU.borrar_circulo(self.f, self.t / "m.3mf", centro=(0.21, 5.0), radio=1.0, capas=[2], desplaza=[100, 100, 0])
        g, _, _ = self.gcode(m)
        quitadas = [ln for ln in g.split("\n") if "mutacion: E quitada" in ln]
        self.assertEqual(len(quitadas), 1)
        self.assertNotIn(" E", quitadas[0].split(";")[0])

    def test_soldar_mete_un_cordon_al_final_de_la_capa_y_vuelve_al_tipo_y_ancho_de_antes(self):
        m = MU.soldar(self.f, self.t / "m.3mf", 2, (1, 1), (2, 1), ancho=0.45, desplaza=[100, 100, 0])
        lineas = self.gcode(m)[0].split("\n")
        i = next(k for k, ln in enumerate(lineas) if "soldadura a mano" in ln)
        self.assertEqual(lineas[i + 1:i + 3], ["; FEATURE: Outer wall", "; LINE_WIDTH: 0.45"])
        self.assertTrue(lineas[i + 3].startswith("G1 X102.000 Y101.000 E"))
        self.assertEqual(lineas[i + 5:i + 8], ["; FEATURE: Outer wall", "; LINE_WIDTH: 0.42", "; CHANGE_LAYER"])

    def test_borrar_y_soldar_restan_el_extruder_offset_de_la_cabecera_para_escribir_en_el_g_code(self):
        f, _ = self.cubo(capas=4, cabecera={"extruder_offset": "0x2"}, nombre="corrido",
                         lineas_capa=lambda n: C.loop(100, 98, 110, 108))
        m = MU.soldar(f, self.t / "s.3mf", 2, (1, 1), (2, 1), ancho=0.45, desplaza=[100, 100, 0])
        self.assertIn("G1 X102.000 Y99.000 E", self.gcode(m)[0])
        m = MU.borrar_circulo(f, self.t / "b.3mf", centro=(5.0, 0.21), radio=1.0, capas=[2], desplaza=[100, 100, 0])
        quitadas = [ln for ln in self.gcode(m)[0].split("\n") if "mutacion: E quitada" in ln]
        self.assertEqual(len(quitadas), 1, quitadas)
        self.assertTrue(quitadas[0].startswith("G1 X109.790 Y98.210"), quitadas[0])

    def test_bajar_ancho_cambia_todas_las_etiquetas_de_ancho_de_la_capa(self):
        g = self.gcode(MU.bajar_ancho(self.f, self.t / "m.3mf", 3, 0.05))[0]
        self.assertEqual(g.count("; LINE_WIDTH: 0.05"), 1)
        self.assertEqual(g.count("; LINE_WIDTH: 0.42"), 3)

    def test_sin_desplazamiento_ni_pieza_de_referencia_es_un_error_claro(self):
        with self.assertRaisesRegex(ValueError, r"`desplaza` \(STL → bed\) or `ref`"):
            MU.soldar(self.f, self.t / "m.3mf", 2, (1, 1), (2, 1))

    @C.requiere_corte
    def test_con_la_pieza_de_referencia_saca_el_desplazamiento_del_analisis(self):
        m = MU.soldar(self.f, self.t / "m.3mf", 2, (1, 1), (2, 1), ref=self.s)
        self.assertIn("G1 X102.000 Y101.000 E", self.gcode(m)[0])


if __name__ == "__main__":
    unittest.main()
