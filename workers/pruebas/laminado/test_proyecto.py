"""Leer y escribir el proyecto 3MF (sin laminador): errores de entrada, cambios, ajustes del objeto, colocación de las
piezas y la copia con las piezas como partes de un objeto."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from talos_trabajadores.laminado import AjusteDesconocido, CambioInvalido, FormatoNoAdmitido, PiezaNoApoya, \
    PiezaNoCabe, ProyectoInvalido, ProyectoNoAdmitido
from talos_trabajadores.laminado import proyecto as P

from . import _comun as C


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="laminado_")
        self.t = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class EntradaMala(ConCarpeta):
    def test_proyecto_que_no_existe_es_proyecto_invalido_con_su_nombre(self):
        with self.assertRaisesRegex(ProyectoInvalido, r"no-esta\.3mf does not exist"):
            P.ajustes_proyecto(self.t / "no-esta.3mf")

    def test_proyecto_truncado_es_proyecto_invalido_danado(self):
        f = C.proyecto(self.t / "entero.3mf")
        trunc = self.t / "truncado.3mf"
        trunc.write_bytes(f.read_bytes()[: f.stat().st_size // 2])
        with self.assertRaisesRegex(ProyectoInvalido, r"truncado\.3mf is damaged"):
            P.ajustes_proyecto(trunc)

    def test_proyecto_sin_project_settings_no_es_de_bambu_studio(self):
        f = C.proyecto(self.t / "sin.3mf", quitar={"Metadata/project_settings.config"})
        with self.assertRaisesRegex(ProyectoInvalido, r"Metadata/project_settings\.config is missing"):
            P.ajustes_proyecto(f)

    def test_project_settings_que_no_es_json_o_no_es_diccionario(self):
        for texto in ("{no es json", "[1, 2]"):
            with self.subTest(texto=texto):
                f = C.proyecto(self.t / "malo.3mf", extra={"Metadata/project_settings.config": texto})
                with self.assertRaises(ProyectoInvalido):
                    P.ajustes_proyecto(f)

    def test_proyecto_con_dos_items_en_la_placa_no_admitido(self):
        f = C.proyecto(self.t / "dos.3mf", items=2)
        with self.assertRaisesRegex(ProyectoNoAdmitido, r"dos\.3mf has 2 <item>.*not supported yet"):
            P.ajustes_objeto_proyecto(f)

    def test_pieza_que_no_es_stl_o_no_se_lee_es_formato_no_admitido(self):
        step = self.t / "pieza.step"
        step.write_text("ISO-10303-21;")
        with self.assertRaisesRegex(FormatoNoAdmitido, r"pieza\.step is not an STL"):
            P.leer_malla(step)
        roto = self.t / "roto.stl"
        roto.write_bytes(b"\x00" * 80 + b"\xff\xff\xff\x7f")
        with self.assertRaises(FormatoNoAdmitido):
            P.leer_malla(roto)


class Cambios(unittest.TestCase):
    def test_en_clave_de_lista_un_valor_vale_para_todas_o_uno_por_posicion(self):
        cfg = dict(C.AJUSTES)
        nuevo, det = P.aplicar_cambios(cfg, {"sparse_infill_speed": "200"})
        self.assertEqual(nuevo["sparse_infill_speed"], ["200", "200"])
        self.assertEqual(cfg["sparse_infill_speed"], ["270", "370"])
        self.assertEqual(det, {"sparse_infill_speed": {"proyecto": ["270", "370"], "nuevo": ["200", "200"]}})
        nuevo, _ = P.aplicar_cambios(cfg, {"sparse_infill_speed": "1,2"})
        self.assertEqual(nuevo["sparse_infill_speed"], ["1", "2"])
        with self.assertRaisesRegex(CambioInvalido, r"sparse_infill_speed: 3 values for a list of 2"):
            P.aplicar_cambios(cfg, {"sparse_infill_speed": "1,2,3"})

    def test_clave_que_no_esta_en_el_proyecto_es_ajuste_desconocido_y_solo_se_nombra_ella(self):
        with self.assertRaises(AjusteDesconocido) as e:
            P.aplicar_cambios(dict(C.AJUSTES), {"wall_loops": "3", "pared_inventada": "3"})
        self.assertIn("pared_inventada", str(e.exception))
        self.assertNotIn("wall_loops", str(e.exception))

    def test_ajuste_del_objeto_se_lee_y_el_cambio_llega_tambien_al_objeto(self):
        with tempfile.TemporaryDirectory() as t:
            f = C.proyecto(Path(t) / "objeto.3mf", ajustes={**C.AJUSTES, "enable_support": "1"},
                           objeto_meta='\n    <metadata key="enable_support" value="0"/>')
            sobre = P.ajustes_objeto_proyecto(f)
            self.assertEqual(sobre["objeto"], {"enable_support": "0"})
            self.assertEqual(sobre["objeto_otros"], {"extruder": "1"})
            self.assertEqual(sobre["placa"], {})
            ms = zipfile.ZipFile(f).read(P.MODEL_SETTINGS).decode()
            cambiado = P.cambiar_sobre_objeto(ms, {"enable_support": "1"})
            self.assertIn('<metadata key="enable_support" value="1"/>', cambiado.split("<part ", 1)[0])


class CambiosQueNoSonNumero(unittest.TestCase):
    def test_un_texto_que_no_es_numero_donde_el_proyecto_tiene_un_numero_es_cambio_invalido(self):
        cfg = {"layer_height": "0.2", "wall_loops": "2", "sparse_infill_density": "15%", "nozzle_diameter": ["0.4"],
               "enable_support": "0", "seam_slope_type": "none"}
        for k, v in (("layer_height", "abc"), ("wall_loops", "abc"), ("sparse_infill_density", "mucho"),
                     ("nozzle_diameter", "grande")):
            with self.subTest(k=k):
                with self.assertRaisesRegex(CambioInvalido, f"^{k}: “{v}” is not a number"):
                    P.aplicar_cambios(cfg, {k: v})
        # números escritos de cualquier forma, sí/no (0/1: no se adivina) y enumerados pasan a Bambu Studio
        for k, v in (("layer_height", "-1"), ("wall_loops", "1.5"), ("sparse_infill_density", "20"),
                     ("nozzle_diameter", "0.6"), ("enable_support", "true"), ("seam_slope_type", "all")):
            with self.subTest(k=k, v=v):
                self.assertEqual(P.aplicar_cambios(cfg, {k: v})[1][k]["proyecto"], cfg[k])

    def test_en_una_clave_que_vale_0_o_1_solo_pasan_numeros_y_true_o_false(self):
        # print_flow_ratio y bridge_flow valen 1 en el neutro: con «abc», Bambu Studio 02.08.02.61 muere con SIGSEGV
        cfg = {"print_flow_ratio": "1", "enable_support": "0", "filament_map": ["1", "1"]}
        for k, v in (("print_flow_ratio", "abc"), ("enable_support", "abc"), ("enable_support", ""),
                     ("filament_map", "1,x"), ("filament_map", ["1", "sí"]), ("enable_support", "True")):
            with self.subTest(k=k, v=v):
                with self.assertRaisesRegex(CambioInvalido, f"^{k}: “.*” is not a number"):
                    P.aplicar_cambios(cfg, {k: v})
        for k, v in (("print_flow_ratio", "0.95"), ("enable_support", "true"), ("enable_support", "false"),
                     ("filament_map", "1,2"), ("filament_map", ["true", "2"])):
            with self.subTest(k=k, v=v):
                self.assertEqual(P.aplicar_cambios(cfg, {k: v})[1][k]["proyecto"], cfg[k])

    def test_un_valor_de_mas_de_1000_caracteres_o_una_lista_de_mas_de_64_no_se_admiten(self):
        cfg = {"wall_loops": "2", "filament_notes": "", "nozzle_diameter": ["0.4"]}
        for cambios, texto in (({"wall_loops": "a" * 1_100_000}, "wall_loops: a value of 1100000 characters"),
                               ({"filament_notes": "x" * 1001}, "filament_notes: a value of 1001 characters"),
                               ({"nozzle_diameter": ["0.4"] * 50_000}, "nozzle_diameter: a list of 50000 values")):
            with self.subTest(texto=texto):
                with self.assertRaisesRegex(CambioInvalido, f"^{texto}") as e:
                    P.aplicar_cambios(cfg, cambios)
                self.assertLess(len(str(e.exception)), 200)
        self.assertEqual(P.aplicar_cambios(cfg, {"filament_notes": "x" * 1000})[0]["filament_notes"], "x" * 1000)
        self.assertEqual(len(P.aplicar_cambios(cfg, {"nozzle_diameter": ["0.4"] * 64})[0]["nozzle_diameter"]), 64)


class AjustesDeLaImpresora(unittest.TestCase):
    def test_con_las_claves_de_maquina_fijas_ningun_ajuste_de_la_impresora_se_cambia(self):
        self.assertLessEqual({"nozzle_diameter", "printable_area", "printable_height", "extruder_offset",
                              "bed_exclude_area", "extruder_printable_area", "extruder_printable_height",
                              "printer_model", "printer_variant", "printer_settings_id", "nozzle_type",
                              "nozzle_volume_type"}, P.CLAVES_DE_MAQUINA)
        cfg = {k: "0.4" for k in P.CLAVES_DE_MAQUINA} | {"layer_height": "0.2"}
        for k in sorted(P.CLAVES_DE_MAQUINA):
            with self.subTest(k=k):
                with self.assertRaisesRegex(CambioInvalido, f"^{k} is a setting of the project's printer: it cannot "
                                                            "be changed from the request$") as e:
                    P.aplicar_cambios(cfg, {"layer_height": "0.16", k: "0.2"}, P.CLAVES_DE_MAQUINA)
                self.assertNotIsInstance(e.exception, AjusteDesconocido)
        self.assertEqual(P.aplicar_cambios(cfg, {"layer_height": "0.16"}, P.CLAVES_DE_MAQUINA)[0]["layer_height"],
                         "0.16")


class Colocacion(ConCarpeta):
    def test_las_piezas_van_donde_esta_el_objeto_del_proyecto_conservando_su_sitio_relativo(self):
        f = C.proyecto(self.t / "p.3mf")
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        b = C.stl_caja(self.t / "b.stl", 10.38, 0, 0, 10, 10, 3)
        d = P.desplazamiento_plantilla(f, [a, b])
        self.assertEqual([round(float(x), 6) for x in d], [95.0, 95.0, 0.0])
        caja = P.caja_en_cama(C.AJUSTES, [("a", a), ("b", b)], d)
        self.assertEqual(caja, [[95.0, 95.0, 0.0], [115.38, 105.0, 3.0]])

    def test_pieza_que_se_sale_de_la_cama_o_del_alto_no_cabe(self):
        grande = C.stl_caja(self.t / "grande.stl", 0, 0, 0, 400, 400, 2)
        alta = C.stl_caja(self.t / "alta.stl", 0, 0, 0, 10, 10, 160)
        with self.assertRaisesRegex(PiezaNoCabe, r"grande does not fit.*x 95\.0…495\.0 mm \(bed 0…200\)"):
            P.caja_en_cama(C.AJUSTES, [("grande", grande)], [95, 95, 0])
        with self.assertRaisesRegex(PiezaNoCabe, r"height 160\.0 mm \(maximum 150\)"):
            P.caja_en_cama(C.AJUSTES, [("alta", alta)], [95, 95, 0])

    def test_pieza_que_se_sale_de_la_cama_por_menos_de_un_milimetro_tampoco_cabe(self):
        # 0,9 mm fuera en x (95 + 105,9 = 200,9 con la cama hasta 200): la holgura es numérica, no de un milímetro
        justa = C.stl_caja(self.t / "justa.stl", 0, 0, 0, 105.9, 10, 3)
        with self.assertRaisesRegex(PiezaNoCabe, r"x 95\.0…200\.9 mm \(bed 0…200\)"):
            P.caja_en_cama(C.AJUSTES, [("justa", justa)], [95, 95, 0])

    def test_pieza_hundida_o_flotando_no_apoya_y_dice_su_punto_mas_bajo(self):
        for z0, texto in ((-2.0, "z = −2.00 mm"), (3.0, "z = 3.00 mm"), (-0.5, "z = −0.50 mm"), (0.5, "z = 0.50 mm")):
            with self.subTest(z0=z0):
                s = C.stl_caja(self.t / f"z{z0}.stl", 0, 0, z0, 20, 20, 4)
                with self.assertRaisesRegex(PiezaNoApoya, f"the lowest point is at {texto}"):
                    P.caja_en_cama(C.AJUSTES, [("pieza", s)], [95, 95, 0])

    def test_apoya_el_conjunto_aunque_una_parte_flote_y_no_apoya_si_una_parte_se_hunde(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        arriba = C.stl_caja(self.t / "arriba.stl", 20, 0, 3, 10, 10, 3)
        abajo = C.stl_caja(self.t / "abajo.stl", 20, 0, -5, 10, 10, 4)
        self.assertEqual(P.caja_en_cama(C.AJUSTES, [("a", a), ("arriba", arriba)], [95, 95, 0])[0][2], 0.0)
        with self.assertRaisesRegex(PiezaNoApoya, r"a, abajo does not rest.*z = −5.00 mm"):
            P.caja_en_cama(C.AJUSTES, [("a", a), ("abajo", abajo)], [95, 95, 0])

    def test_un_error_de_redondeo_en_z_menor_que_la_holgura_si_apoya(self):
        for z0 in (0.005, -0.005, 1e-6, -1e-6):
            with self.subTest(z0=z0):
                s = C.stl_caja(self.t / f"r{z0}.stl", 0, 0, z0, 20, 20, 4)
                caja = P.caja_en_cama(C.AJUSTES, [("pieza", s)], [95, 95, 0])
                self.assertAlmostEqual(caja[0][2], z0, places=4)

    def test_proyecto_sin_cama_legible_es_proyecto_invalido(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        with self.assertRaisesRegex(ProyectoInvalido, r"printable_area"):
            P.caja_en_cama({"layer_height": "0.2"}, [("a", a)], [0, 0, 0])

    def test_copia_con_piezas_tiene_un_objeto_con_una_parte_por_pieza_y_los_cambios(self):
        f = C.proyecto(self.t / "p.3mf", extra={"Metadata/plate_1.gcode": "; viejo\n", "Metadata/plate_1.gcode.md5": "x"})
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        b = C.stl_caja(self.t / "b.stl", 10.38, 0, 0, 10, 10, 3)
        sal = P.proyecto_con_piezas(f, [("parte_a", a), ('b "&" <b>', b)], self.t / "entrada.3mf", [95, 95, 0],
                                    {"layer_height": "0.16"})
        with zipfile.ZipFile(sal) as z:
            nombres = z.namelist()
            ms = z.read(P.MODEL_SETTINGS).decode()
            modelo = z.read(P.MODELO).decode()
            obj = z.read("3D/Objects/object_1.model").decode()
            cfg = json.loads(z.read(P.AJUSTES))
        self.assertNotIn("Metadata/plate_1.gcode", nombres)
        self.assertNotIn("Metadata/plate_1.gcode.md5", nombres)
        self.assertEqual(len(re.findall(r"<object id=", ms)), 1)
        self.assertEqual(len(re.findall(r"<part ", ms)), 2)
        self.assertIn('value="parte_a"', ms)
        self.assertIn('value="b &quot;&amp;&quot; &lt;b&gt;"', ms)
        self.assertEqual(len(re.findall(r"<component ", modelo)), 2)
        self.assertEqual(len(re.findall(r"<item\b", modelo)), 1)
        self.assertEqual(obj.count("<triangle "), 24)
        self.assertEqual(cfg["layer_height"], "0.16")
        self.assertNotIn("<assemble>", ms)

    def test_minimo_del_objeto_del_proyecto_en_su_cama(self):
        f = C.proyecto(self.t / "p.3mf")
        self.assertEqual(P.minimo_objeto_proyecto(f).tolist(), [95.0, 95.0, 0.0])

    def proyecto_con(self, item: str | None = None, componente: str | None = None, matriz: str | None = None,
                     montaje: str = "") -> Path:
        """El proyecto mínimo con otra transformación en el <item>, el <component> o la matrix de su parte."""
        modelo = C.MODELO.replace("{items}", C.ITEM if item is None else
                                  C.ITEM.replace("1 0 0 0 1 0 0 0 1 95 95 0", item))
        if componente is not None:
            modelo = modelo.replace('transform="1 0 0 0 1 0 0 0 1 5 5 5"', f'transform="{componente}"')
        ms = C.MODEL_SETTINGS.format(objeto_meta="")
        if matriz is not None:
            ms = ms.replace('value="1 0 0 5 0 1 0 5 0 0 1 5 0 0 0 1"', f'value="{matriz}"')
        ms = ms.replace("<assemble>\n", "<assemble>\n" + montaje)
        return C.proyecto(self.t / "p.3mf", extra={P.MODELO: modelo, P.MODEL_SETTINGS: ms})

    def test_objeto_escalado_girado_o_en_espejo_no_admitido_antes_de_laminar(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        for item, que in (("2 0 0 0 2 0 0 0 2 95 95 0", "scaled"), ("2 0 0 0 2 0 0 0 1 95 95 0", "scaled"),
                          ("1 0 0 0 -1 0 0 0 -1 95 95 10", "rotated"), ("1 0 0 0 0 1 0 -1 0 95 95 0", "rotated"),
                          ("-1 0 0 0 1 0 0 0 1 105 95 0", "mirrored"), ("0 0 0 0 0 0 0 0 0 95 95 0", "scaled")):
            with self.subTest(item=item):
                f = self.proyecto_con(item=item)
                with self.assertRaisesRegex(ProyectoNoAdmitido, f"p\\.3mf: the object of the project is {que} "
                                                                f".*<item>.*“{item}”.*not supported"):
                    P.desplazamiento_plantilla(f, [a])
                with self.assertRaises(ProyectoNoAdmitido):
                    P.proyecto_con_piezas(f, [("a", a)], self.t / "entrada.3mf", [95, 95, 0])
                self.assertFalse((self.t / "entrada.3mf").exists())

    def test_componente_o_matriz_de_la_parte_que_no_son_una_traslacion_tampoco(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        for kw, que in (({"componente": "0 1 0 -1 0 0 0 0 1 5 5 5"}, "rotated .*<component>"),
                        ({"matriz": "2 0 0 5 0 2 0 5 0 0 2 5 0 0 0 1"}, "scaled .*matrix"),
                        ({"matriz": "1 0 0 5 0 1 0 5 0 0 1 5 0 0 0.5 1"}, "deformed .*matrix")):
            with self.subTest(kw=kw):
                with self.assertRaisesRegex(ProyectoNoAdmitido, que):
                    P.desplazamiento_plantilla(self.proyecto_con(**kw), [a])

    def test_una_transformacion_que_no_se_entiende_es_proyecto_invalido(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        for kw in ({"item": "1 0 0 0 1 0 0 0 1 95 95"}, {"item": "1 0 0 0 1 0 0 0 1 95 95 x"},
                   {"item": "nan 0 0 0 1 0 0 0 1 95 95 0"}, {"item": "1 0 0 0 1 0 0 0 1 95 inf 0"},
                   {"componente": "1 0 0 0 1 0 0 0 1 5 5 5 5"}, {"matriz": "1 0 0 5 0 1 0 5 0 0 1 5"}):
            with self.subTest(kw=kw):
                with self.assertRaisesRegex(ProyectoInvalido, "cannot be understood") as e:
                    P.desplazamiento_plantilla(self.proyecto_con(**kw), [a])
                self.assertNotIsInstance(e.exception, ProyectoNoAdmitido)

    def test_la_identidad_con_ruido_numerico_y_la_vista_de_montaje_no_cuentan(self):
        a = C.stl_caja(self.t / "a.stl", 0, 0, 0, 10, 10, 3)
        f = self.proyecto_con(item="1.0000000001 1e-12 0 0 1 -1e-9 0 0 1 95 95 0",
                              montaje='    <assemble_item object_id="2" instance_id="0" '
                                      'transform="2 0 0 0 2 0 0 0 2 0 0 0" offset="0 0 0"/>\n')
        self.assertEqual([round(float(x), 6) for x in P.desplazamiento_plantilla(f, [a])], [95.0, 95.0, 0.0])

    def test_objeto_sin_componentes_no_admitido(self):
        f = C.proyecto(self.t / "p.3mf", extra={P.MODELO: C.MODELO.replace(
            '<component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 5 5 5"/>', "")
            .replace("{items}", C.ITEM)})
        with self.assertRaises(ProyectoNoAdmitido):
            P.minimo_objeto_proyecto(f)


if __name__ == "__main__":
    unittest.main()
