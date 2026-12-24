"""Entradas malas → no evaluable (código 2) con su motivo en el mensaje, sin traza. Sin Bambu Studio: 3MF sintéticos."""

from __future__ import annotations

import re
import unittest
import zipfile

from talos_trabajadores.gcode_fino import analizar

from . import _comun as C


class EntradasMalas(C.ConCarpeta):
    def no_evaluable(self, r: dict, *textos):
        self.assertEqual(r["codigo"], 2, r["mensaje"])
        self.assertTrue(r["mensaje"].startswith("Not evaluable: "), r["mensaje"])
        for t in textos:
            self.assertIn(t, r["mensaje"])
        self.assertNotIn("traza", r)

    def test_3mf_truncado_es_no_evaluable_por_danado(self):
        f, s = self.cubo()
        datos = f.read_bytes()
        corto = self.t / "truncado.3mf"
        corto.write_bytes(datos[: len(datos) * 6 // 10])
        self.no_evaluable(analizar(corto, [s]), "damaged or truncated")

    def test_3mf_que_no_existe_es_no_evaluable_y_nombra_la_ruta_del_recibo(self):
        r = analizar(self.t / "sub" / "no_existe.3mf", [], base=self.t)
        self.no_evaluable(r, "the 3MF sub/no_existe.3mf does not exist")
        self.assertEqual(r["entradas"]["3mf"]["ruta"], "sub/no_existe.3mf")

    def test_proyecto_sin_gcode_es_no_evaluable_porque_no_esta_laminado(self):
        f = C.tmf(self.t / "sin.3mf", [{"partes": [("cubo", C.caja(100, 100, 110, 110, 0.6))]}], None)
        self.no_evaluable(analizar(f, []), "has no G-code", "is not sliced")

    def test_stl_que_no_existe_es_no_evaluable(self):
        f, _ = self.cubo()
        self.no_evaluable(analizar(f, [self.t / "no_existe.stl"], base=self.t), "the STL no_existe.stl does not exist")

    def test_etiqueta_feature_desconocida_es_no_evaluable_y_la_nombra(self):
        f, s = self.cubo(lineas_capa=lambda n: [ln.replace("Outer wall", "Pared exterior") for ln in
                                                 C.loop(100, 100, 110, 110)])
        self.no_evaluable(analizar(f, [s]), "unknown “; FEATURE:” labels", "“Pared exterior”")

    def test_sin_line_width_es_no_evaluable(self):
        f, s = self.cubo(lineas_capa=lambda n: [ln for ln in C.loop(100, 100, 110, 110)
                                                 if not ln.startswith("; LINE_WIDTH:")])
        self.no_evaluable(analizar(f, [s]), "LINE_WIDTH")

    def test_m82_dentro_de_las_capas_es_no_evaluable(self):
        f, s = self.cubo(lineas_capa=lambda n: (["M82"] if n == 2 else []) + C.loop(100, 100, 110, 110))
        self.no_evaluable(analizar(f, [s]), "“M82”")

    def test_extrusion_absoluta_en_la_cabecera_es_no_evaluable(self):
        f, s = self.cubo(cabecera={"use_relative_e_distances": "0"})
        self.no_evaluable(analizar(f, [s]), "absolute extrusion")

    def test_cabecera_que_dice_mas_capas_que_las_que_trae_es_no_evaluable(self):
        f, s = self.cubo(total=5)
        self.no_evaluable(analizar(f, [s]), "the header says 5 layers")

    def test_sin_bloque_de_ajustes_es_no_evaluable(self):
        f, s = self.cubo()
        g = zipfile.ZipFile(f).read("Metadata/plate_1.gcode").decode()
        g = g.replace("; CONFIG_BLOCK_START", "; NADA").replace("; CONFIG_BLOCK_END", "; NADA")
        f2 = C.tmf(self.t / "sin_bloque.3mf", [{"partes": [("cubo", C.caja(100, 100, 110, 110, 0.6))]}], g)
        self.no_evaluable(analizar(f2, [s]), "CONFIG_BLOCK_START")

    def test_extrusion_sin_feature_antes_es_no_evaluable(self):
        f, s = self.cubo(lineas_capa=lambda n: [ln for ln in C.loop(100, 100, 110, 110)
                                                 if not ln.startswith("; FEATURE:")] if n == 1 else
                         C.loop(100, 100, 110, 110))
        self.no_evaluable(analizar(f, [s]), "before the first")

    def test_stl_de_otra_pieza_es_no_evaluable_y_lo_nombra(self):
        f, _ = self.cubo()
        otra = C.stl(self.t / "pasador_0_3.stl", C.caja(0, 0, 3, 3, 0.6))
        self.no_evaluable(analizar(f, [otra]), "pasador_0_3", "does not match any mesh")

    def test_stl_con_la_misma_caja_y_otra_forma_no_es_la_version_laminada(self):
        from shapely.geometry import box
        f, _ = self.cubo()
        muesca = box(0, 0, 10, 10).difference(box(4, -1, 6, 3))
        otra = C.stl(self.t / "cubo_con_muesca.stl", C._malla.extruir(muesca, 0.6))
        r = analizar(f, [otra])
        self.no_evaluable(r, "is not the sliced version", "volume")

    @C.requiere_corte
    def test_stl_que_casa_con_una_parte_escalada_en_el_3mf_es_no_evaluable_con_las_dos_medidas(self):
        # la malla de la parte mide 5 × 5 × 0,3 en su marco y el <item> la escala ×2: lo laminado (y el G-code, que casa
        # con ello) es un cubo de 10 × 10 × 0,6, no el STL pedido de 5 × 5 × 0,3
        g = C.gcode([C.loop(100, 100, 110, 110) for _ in range(3)])
        f = C.tmf(self.t / "escalado.3mf", [{"partes": [("cubo", C.caja(50, 50, 55, 55, 0.3))]}], g)
        with zipfile.ZipFile(f) as z:
            datos = {n: z.read(n) for n in z.namelist()}
        datos["3D/3dmodel.model"] = datos["3D/3dmodel.model"].replace(
            b'<item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 0"',
            b'<item objectid="2" transform="2 0 0 0 2 0 0 0 2 0 0 0"')
        with zipfile.ZipFile(f, "w") as z:
            for n, d in datos.items():
                z.writestr(n, d)
        s = C.stl(self.t / "cubo.stl", C.caja(0, 0, 5, 5, 0.3))
        self.no_evaluable(analizar(f, [s]), "the piece “cubo” measures 10.000 × 10.000 × 0.600 mm in the sliced 3MF "
                                            "and the requested STL cubo.stl 5.000 × 5.000 × 0.300 mm")

    @C.requiere_corte
    def test_un_g_code_para_otra_boquilla_que_la_de_la_impresora_es_no_evaluable(self):
        for k, (variante, boquilla) in enumerate((("0.4", "0.2"), ("0.4", "0.4,0.6"), ("0.4 HF", "0.4"))):
            with self.subTest(variante=variante, boquilla=boquilla):
                f, s = self.cubo(nombre=f"cubo{k}", cabecera={"printer_variant": variante, "nozzle_diameter": boquilla})
                self.no_evaluable(analizar(f, [s]), "the G-code says nozzle", "and the project's printer has "
                                                                               f"{variante} (printer_variant)")
        f, s = self.cubo(nombre="igual", cabecera={"printer_variant": "0.4", "nozzle_diameter": "0.4,0.4"})
        self.assertEqual(analizar(f, [s])["codigo"], 0)
        f, s = self.cubo(nombre="sin", cabecera={"nozzle_diameter": "0.4"})
        self.assertEqual(analizar(f, [s])["codigo"], 0)

    @C.requiere_corte
    def test_sin_min_bead_width_paredes_queda_sin_mirar_y_el_codigo_es_2_aunque_haya_hallazgos(self):
        f, s = self.cubo(quitar=("min_bead_width",), lineas_capa=lambda n: C.loop(100, 100, 110, 110) if n != 2 else [])
        r = analizar(f, [s])
        self.assertEqual(r["comprobaciones"]["paredes"]["veredicto"], "no_evaluado")
        self.assertEqual(r["comprobaciones"]["detalle"]["veredicto"], "falla")
        self.assertEqual(r["codigo"], 2, r["mensaje"])
        self.assertIn("paredes not checked", r["mensaje"])
        self.assertIn("also 1 findings", r["mensaje"])

    def test_alturas_de_capa_distintas_por_objeto_no_admitido(self):
        g = C.gcode([C.loop(100, 100, 110, 110) + C.loop(120, 100, 130, 110)] * 3)
        f = C.tmf(self.t / "dos.3mf", [{"partes": [("a", C.caja(100, 100, 110, 110, 0.6))], "altura_capa": 0.2},
                                        {"partes": [("b", C.caja(120, 100, 130, 110, 0.6))], "altura_capa": 0.08}], g)
        self.no_evaluable(analizar(f, []), "different layer height per object", "not supported")

    def test_perfil_de_capa_variable_con_dos_objetos_no_admitido(self):
        g = C.gcode([C.loop(100, 100, 110, 110) + C.loop(120, 100, 130, 110)] * 3)
        f = C.tmf(self.t / "dos.3mf", [{"partes": [("a", C.caja(100, 100, 110, 110, 0.6))]},
                                        {"partes": [("b", C.caja(120, 100, 130, 110, 0.6))]}], g,
                  perfil_capas="object_id=1|0.2|0.6|0.1\n")
        self.no_evaluable(analizar(f, []), "variable layer height profile", "not supported")

    def test_solo_stl_sin_ningun_stl_es_no_evaluable(self):
        f, _ = self.cubo()
        self.no_evaluable(analizar(f, [], solo_stl=True), "--solo-stl without any --stl")

    def test_capas_pedidas_fuera_del_g_code_es_no_evaluable(self):
        f, s = self.cubo()
        self.no_evaluable(analizar(f, [s], capas=(7, 9)), "the G-code has 3 layers")

    @C.requiere_corte
    def test_pieza_que_no_sale_en_el_g_code_es_no_evaluable(self):
        f, s = self.cubo(lineas_capa=lambda n: C.loop(150, 150, 160, 160))
        self.no_evaluable(analizar(f, [s]), "no bead of the G-code falls inside cubo")

    def test_ningun_mensaje_lleva_la_ruta_del_equipo(self):
        f, _ = self.cubo()
        for r in (analizar(self.t / "no.3mf", [], base=self.t), analizar(f, [self.t / "x.stl"], base=self.t),
                  analizar(f, [self.t / "x.stl"])):
            self.assertNotIn(str(self.t), r["mensaje"])
            self.assertFalse(re.search(r"(^|\s)/[A-Za-z]", r["mensaje"]), r["mensaje"])


if __name__ == "__main__":
    unittest.main()
