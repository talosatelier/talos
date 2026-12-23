"""Ajustes del proyecto frente a la cabecera del G-code (comparar_ajustes) y lectura del 3MF laminado. Cabeceras
escritas a mano con la forma que tiene la de Bambu Studio 02.08 con perfiles de serie de un extrusor."""

from __future__ import annotations

import math
import tempfile
import unittest
import zipfile
from pathlib import Path

from talos_trabajadores.laminado import ajustes as A
from talos_trabajadores.laminado import cabecera_gcode, comparar_ajustes
from talos_trabajadores.laminado.resultado import leer_gcode

# variante en uso: «Direct Drive Standard», la primera de las dos de cada lista por variante
VARIANTES_CFG = {
    "filament_extruder_variant": ["Direct Drive Standard", "Direct Drive High Flow"],
    "filament_self_index": ["1", "1"],
    "print_extruder_variant": ["Direct Drive Standard", "Direct Drive High Flow"],
    "print_extruder_id": ["1", "1"],
}
VARIANTES_CAB = {
    "filament_extruder_variant": '"Direct Drive Standard"',
    "filament_self_index": "1",
    "print_extruder_variant": '"Direct Drive Standard"',
    "print_extruder_id": "1",
}


def comparar(cfg: dict, cab: dict, variantes: bool = True) -> dict:
    """comparar_ajustes con las claves de variante en uso añadidas, y `explicadas` sin ellas (ellas mismas salen como
    recorte_por_boquilla: son listas por variante)."""
    if not variantes:
        return comparar_ajustes(cfg, cab)
    r = comparar_ajustes({**VARIANTES_CFG, **cfg}, {**VARIANTES_CAB, **cab})
    r["explicadas"] = {k: v for k, v in r["explicadas"].items() if k not in VARIANTES_CFG or k in cfg}
    return r


class Comparar(unittest.TestCase):
    def test_ajustes_iguales_cuentan_como_iguales_y_no_hay_diferencias(self):
        r = comparar({"layer_height": "0.2", "printable_area": ["0x0", "256x0", "256x256", "0x256"],
                      "bed_custom_model": ""},
                     {"layer_height": "0.2", "printable_area": "0x0,256x0,256x256,0x256", "bed_custom_model": ""},
                     variantes=False)
        self.assertEqual((r["iguales"], r["diferencias"], r["explicadas"], r["sin_causa"]), (3, {}, {}, {}))
        self.assertEqual((r["claves_proyecto"], r["claves_cabecera"]), (3, 3))

    def test_un_ajuste_distinto_es_una_diferencia_con_los_dos_valores(self):
        r = comparar({"ironing_type": "top", "wall_loops": "2"}, {"ironing_type": "no ironing", "wall_loops": "2"})
        self.assertEqual(r["diferencias"], {"ironing_type": {"proyecto": "top", "cabecera": "no ironing"}})

    def test_un_ajuste_que_falta_en_la_cabecera_es_una_diferencia(self):
        r = comparar({"wall_loops": "2", "top_shell_layers": ["5", "6"]}, {"wall_loops": "2"})
        self.assertEqual(r["diferencias"], {"top_shell_layers": {"proyecto": '["5", "6"]', "cabecera": None}})

    def test_texto_de_varias_lineas_escrito_con_barra_n_es_el_mismo(self):
        r = comparar({"machine_start_gcode": "G28\nG1 Z5"}, {"machine_start_gcode": "G28\\nG1 Z5"})
        self.assertEqual(r["explicadas"], {"machine_start_gcode": "escrito_distinto"})
        r = comparar({"machine_start_gcode": "G28\nG1 Z5"}, {"machine_start_gcode": "G28\\nG1 Z5\\nM400"})
        self.assertEqual(list(r["diferencias"]), ["machine_start_gcode"])

    def test_lista_de_textos_con_punto_y_coma_y_comillas_es_la_misma(self):
        r = comparar({"different_settings_to_system": ["", "", ""], "filament_settings_id": ["PLA de prueba"]},
                     {"different_settings_to_system": ";;", "filament_settings_id": '"PLA de prueba"'})
        self.assertEqual(r["explicadas"], {"different_settings_to_system": "escrito_distinto",
                                           "filament_settings_id": "escrito_distinto"})

    def test_lista_por_variante_recortada_a_la_variante_en_uso_esta_explicada(self):
        r = comparar({"sparse_infill_speed": ["270", "370"]}, {"sparse_infill_speed": "270"})
        self.assertEqual(r["explicadas"]["sparse_infill_speed"], "recorte_por_boquilla")
        r = comparar({"sparse_infill_speed": ["270", "370"]}, {"sparse_infill_speed": "370"})
        self.assertEqual(list(r["diferencias"]), ["sparse_infill_speed"])

    def test_lista_por_variante_en_pares_recortada_esta_explicada(self):
        r = comparar({"machine_max_acceleration_x": ["20000", "9000", "15000", "8000"]},
                     {"machine_max_acceleration_x": "20000,9000"})
        self.assertEqual(r["explicadas"]["machine_max_acceleration_x"], "recorte_por_boquilla_en_pares")

    def test_lista_toda_nil_que_no_sale_en_la_cabecera_esta_explicada(self):
        r = comparar({"filament_retract_lift_above": ["nil", "nil"]}, {})
        self.assertEqual(r["explicadas"]["filament_retract_lift_above"], "nil")

    def test_nombre_origen_y_version_del_fichero_de_ajustes_no_son_ajustes(self):
        r = comparar({"name": "project_settings", "from": "project", "version": "02.08.02.61"}, {})
        self.assertEqual(r["explicadas"], {"name": "sin_cabecera", "from": "sin_cabecera", "version": "sin_cabecera"})
        self.assertEqual(r["diferencias"], {})

    def test_las_claves_que_pone_el_laminador_estan_explicadas_y_se_nombran(self):
        r = comparar({"filament_map": ["1"], "filament_nozzle_map": ["1"], "extruder_ams_count": ["1#0|4#0"]},
                     {"filament_map": "2", "filament_nozzle_map": "0", "extruder_ams_count": "1#0|4#1;1#0|4#1"})
        self.assertEqual(set(r["explicadas"].values()), {"la_pone_el_laminador"})
        self.assertEqual(sorted(r["las_pone_el_laminador"]), ["extruder_ams_count", "filament_map",
                                                              "filament_nozzle_map"])

    def test_una_clave_sin_causa_conocida_no_es_diferencia_pero_se_nombra_con_su_motivo(self):
        r = comparar({"filament_prime_volume": ["30"]}, {"filament_prime_volume": "45"})
        self.assertEqual(r["diferencias"], {})
        self.assertEqual(r["sin_causa"]["filament_prime_volume"]["cabecera"], "45")
        self.assertIn("30", r["sin_causa"]["filament_prime_volume"]["proyecto"])
        self.assertIn("sin verificar", r["sin_causa"]["filament_prime_volume"]["motivo"])

    def test_cada_motivo_usado_trae_su_texto(self):
        r = comparar({"name": "project_settings", "sparse_infill_speed": ["270", "370"]},
                     {"sparse_infill_speed": "270"})
        self.assertEqual(set(r["motivos"]), set(r["explicadas"].values()))
        self.assertTrue(all(r["motivos"].values()))

    def test_las_claves_que_solo_trae_la_cabecera_se_listan(self):
        r = comparar({"wall_loops": "2"}, {"wall_loops": "2", "z_hop_types": "Auto Lift"}, variantes=False)
        self.assertEqual(r["solo_en_cabecera"], ["z_hop_types"])


class ReglasNuevas(unittest.TestCase):
    """Las tres que daban falsos «ajuste no llegó» con proyectos de perfiles de serie (INFORME del proyecto neutro, §8)."""

    def test_lista_por_variante_con_nil_en_la_variante_en_uso_manda_la_impresora(self):
        r = comparar({"filament_retraction_length": ["nil", "0.4"], "filament_z_hop": ["nil", "0.6"]}, {})
        self.assertEqual(r["explicadas"], {"filament_retraction_length": "nil_en_la_variante",
                                           "filament_z_hop": "nil_en_la_variante"})
        self.assertEqual(r["diferencias"], {})
        self.assertIn("nil_en_la_variante", r["motivos"])

    def test_nil_en_otra_variante_que_la_en_uso_sigue_siendo_diferencia(self):
        r = comparar({"filament_retraction_length": ["0.4", "nil"]}, {})
        self.assertEqual(list(r["diferencias"]), ["filament_retraction_length"])

    def test_nil_en_la_variante_sin_saber_que_variante_se_usa_sigue_siendo_diferencia(self):
        r = comparar({"filament_retraction_length": ["nil", "0.4"]}, {}, variantes=False)
        self.assertEqual(list(r["diferencias"]), ["filament_retraction_length"])

    def test_lista_vacia_que_no_sale_en_la_cabecera_esta_explicada(self):
        r = comparar({"extruder_printable_height": []}, {}, variantes=False)
        self.assertEqual(r["explicadas"], {"extruder_printable_height": "lista_vacia"})
        self.assertEqual(r["diferencias"], {})

    def test_lista_vacia_que_si_sale_en_la_cabecera_cuenta_como_igual(self):
        r = comparar({"extruder_printable_area": []}, {"extruder_printable_area": ""}, variantes=False)
        self.assertEqual((r["iguales"], r["explicadas"], r["diferencias"]), (1, {}, {}))

    def test_texto_vacio_que_no_sale_en_la_cabecera_sigue_siendo_diferencia(self):
        r = comparar({"post_process": ""}, {}, variantes=False)
        self.assertEqual(list(r["diferencias"]), ["post_process"])

    def test_filament_map_2_la_pone_el_laminador(self):
        r = comparar({"filament_map_2": ["1"]}, {"filament_map_2": "0"}, variantes=False)
        self.assertEqual(r["explicadas"], {"filament_map_2": "la_pone_el_laminador"})
        self.assertIn("filament_map_2", r["las_pone_el_laminador"])
        self.assertEqual(r["diferencias"], {})

    def test_cada_motivo_explicado_tiene_texto_en_la_tabla(self):
        usados = {"nil_en_la_variante", "lista_vacia", "la_pone_el_laminador"}
        self.assertLessEqual(usados, set(A.MOTIVOS))
        self.assertIn("filament_map_2", A.LAS_PONE_EL_LAMINADOR)


class VolumenDePurga(unittest.TestCase):
    """filament_prime_volume: con un filamento la línea de órdenes escribe 45 sea cual sea el proyecto (medido con
    Bambu Studio 02.08.02.61: 15, 30, 60 y 500 dan el mismo bloque de ajustes y el mismo G-code, sin torre)."""

    def test_con_un_filamento_y_cabecera_45_esta_explicada_y_no_es_sin_causa(self):
        r = comparar({"filament_prime_volume": ["30"], "filament_settings_id": ["PLA de prueba"]},
                     {"filament_prime_volume": "45", "filament_settings_id": '"PLA de prueba"'})
        self.assertEqual(r["explicadas"]["filament_prime_volume"], "la_ignora_la_linea_de_ordenes")
        self.assertEqual((r["diferencias"], r["sin_causa"]), ({}, {}))
        self.assertIn("45", r["motivos"]["la_ignora_la_linea_de_ordenes"])
        self.assertIn("02.08.02.61", r["motivos"]["la_ignora_la_linea_de_ordenes"])

    def test_con_dos_filamentos_sigue_sin_causa(self):
        r = comparar({"filament_prime_volume": ["30", "30"], "filament_settings_id": ["PLA a", "PLA b"]},
                     {"filament_prime_volume": "45", "filament_settings_id": '"PLA a";"PLA b"'})
        self.assertNotIn("filament_prime_volume", r["explicadas"])
        self.assertEqual(list(r["sin_causa"]), ["filament_prime_volume"])

    def test_sin_saber_cuantos_filamentos_sigue_sin_causa(self):
        r = comparar({"filament_prime_volume": ["30"]}, {"filament_prime_volume": "45"})
        self.assertEqual(list(r["sin_causa"]), ["filament_prime_volume"])

    def test_con_un_filamento_y_otro_valor_en_la_cabecera_sigue_sin_causa(self):
        r = comparar({"filament_prime_volume": ["30"], "filament_settings_id": ["PLA de prueba"]},
                     {"filament_prime_volume": "50", "filament_settings_id": '"PLA de prueba"'})
        self.assertNotIn("filament_prime_volume", r["explicadas"])
        self.assertEqual(r["sin_causa"]["filament_prime_volume"]["cabecera"], "50")


class LeerLaminado(unittest.TestCase):
    def test_la_cabecera_se_lee_solo_del_bloque_de_configuracion(self):
        g = ("; HEADER_BLOCK_START\n; total layer number: 2\n; HEADER_BLOCK_END\n"
             "; CONFIG_BLOCK_START\n; layer_height = 0.2\n; bed_custom_model = \n; machine_start_gcode = G28\\nG1\n"
             "; CONFIG_BLOCK_END\n; wall_loops = 9\nG1 X1 Y1 E1\n")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "l.3mf"
            with zipfile.ZipFile(f, "w") as z:
                z.writestr("Metadata/plate_1.gcode", g)
            self.assertEqual(cabecera_gcode(f), {"layer_height": "0.2", "bed_custom_model": "",
                                                 "machine_start_gcode": "G28\\nG1"})
            sin = Path(t) / "sin.3mf"
            with zipfile.ZipFile(sin, "w") as z:
                z.writestr("Metadata/project_settings.config", "{}")
            self.assertEqual(cabecera_gcode(sin), {})

    def test_gramos_por_categoria_repartidos_por_mm_extruidos_solo_con_xy(self):
        g = "\n".join([
            "; HEADER_BLOCK_START", "; BambuStudio 02.08.02.61", "; total layer number: 2",
            "; total filament weight [g] : 10.00", "; total filament length [mm] : 100", "M83",
            "; CHANGE_LAYER", "; Z_HEIGHT: 0.2", "; FEATURE: Brim", "G1 X1 Y0 E10", "G1 E0.4",
            "; FEATURE: Outer wall", "G1 X2 Y0 E50", "G1 X3 Y0 E-0.4",
            "; CHANGE_LAYER", "; Z_HEIGHT: 0.4", "; FEATURE: Support", "G1 X4 Y0 E20",
            "; FEATURE: Support interface", "G2 X5 Y1 I1 J0 E20"])
        r = leer_gcode(g)
        self.assertEqual((r["capas"], r["z_max_gcode"], r["version_laminador"]), (2, 0.4, "02.08.02.61"))
        self.assertEqual((r["gramos_pieza"], r["gramos_soporte"], r["gramos_borde"]), (5.0, 4.0, 1.0))
        self.assertEqual((r["gramos_custom"], r["gramos_cuadran"]), (0.0, True))


def cabecera_bambu(mm: float, filamentos=((1.26, 1.75),)) -> list:
    """Las líneas de totales del HEADER_BLOCK de Bambu Studio 02.08.02.61 para `mm` de filamento: longitud, volumen
    (en mm³ aunque diga cm³), peso con dos decimales (longitud × sección × densidad del primero) y densidad y diámetro
    de cada filamento del proyecto separados por comas."""
    rho, d = filamentos[0]
    vol = mm * math.pi * d * d / 4
    return ["; HEADER_BLOCK_START", "; BambuStudio 02.08.02.61", "; total layer number: 2",
            f"; total filament length [mm] : {mm:.2f}", f"; total filament volume [cm^3] : {vol:.2f}",
            f"; total filament weight [g] : {vol * rho / 1000:.2f}",
            "; filament_density: " + ",".join(str(f[0]) for f in filamentos),
            "; filament_diameter: " + ",".join(str(f[1]) for f in filamentos), "; HEADER_BLOCK_END"]


# La purga de arranque tal como la escribe Bambu Studio 02.08.02.61 en el G-code del X1C (líneas copiadas de un
# laminado de verdad): bajo «; FEATURE: Custom», con G0 y sangradas; las de sin XY (al canal de purga) no entran en la
# longitud de la cabecera. Con XY: 15 + 0,7 + 11,9 + 1,24726 = 28,84726 mm.
PURGA_BAMBU = ["; FEATURE: Custom", "G1 E50 F200", "G0 E2 F300", "G0 X240 E15 F6033.27", "G0 Y11 E0.700 F1508.32",
               "    G0 X48.0 E11.9 F6033.27", "    G1 X65.000 E1.24726 F1508.32", "G1 E-0.8 F1800"]
PURGA_MM = 28.84726
G_MM_PLA = 1.26 / 1000 * math.pi * 1.75 ** 2 / 4        # g por mm de PLA de 1,75 mm


def capas_pieza(mm_pared: float = 1000, mm_relleno: float = 2000) -> list:
    return ["M83", "; CHANGE_LAYER", "; Z_HEIGHT: 0.2", "; FEATURE: Outer wall", f"G1 X2 Y0 E{mm_pared}",
            "G1 E0.8", "; CHANGE_LAYER", "; Z_HEIGHT: 0.4", "; FEATURE: Sparse infill", f"G1 X3 Y0 E{mm_relleno}"]


class GramosDelLaminado(unittest.TestCase):
    """Los gramos por categoría = mm de esa categoría × gramos por mm (densidad × sección con un filamento); toda la
    extrusión con XY cuenta en alguna categoría, también la purga de arranque, y la suma cuadra con la cabecera."""

    def test_la_purga_de_arranque_en_g0_y_sangrada_va_a_custom_y_no_a_la_pieza(self):
        g = "\n".join(cabecera_bambu(PURGA_MM + 3000) + ["M83", *PURGA_BAMBU] + capas_pieza())
        r = leer_gcode(g)
        self.assertEqual(r["filamento_mm_por_categoria"], {"custom": round(PURGA_MM, 1), "pieza": 3000.0})
        self.assertEqual(r["gramos_pieza"], round(3000 * G_MM_PLA, 2))          # 9,09 g; sin la purga, 9,18
        self.assertEqual(r["gramos_custom"], round(PURGA_MM * G_MM_PLA, 2))
        self.assertTrue(r["gramos_cuadran"])
        self.assertAlmostEqual(sum(r["gramos_por_categoria"].values()), r["filamento_g_total"], delta=0.01)

    def test_la_extrusion_antes_del_primer_feature_va_a_custom_y_no_infla_la_pieza(self):
        g = "\n".join(cabecera_bambu(110 + 3000) + ["M83", "G1 X10 Y0 E60", "G1 X20 Y0 E50"] + capas_pieza())
        r = leer_gcode(g)
        self.assertEqual(r["filamento_mm_por_tipo"]["sin etiqueta"], 110.0)
        self.assertEqual(r["filamento_mm_por_categoria"], {"custom": 110.0, "pieza": 3000.0})
        self.assertEqual((r["gramos_pieza"], r["gramos_custom"]), (round(3000 * G_MM_PLA, 2), round(110 * G_MM_PLA, 2)))
        self.assertTrue(r["gramos_cuadran"])

    def test_densidad_y_diametro_salen_de_la_cabecera_y_con_dos_filamentos_son_listas(self):
        uno = leer_gcode("\n".join(cabecera_bambu(3000) + capas_pieza()))
        self.assertEqual((uno["filamento_densidad_g_cm3"], uno["filamento_diametro_mm"]), (1.26, 1.75))
        dos = leer_gcode("\n".join(cabecera_bambu(3000, ((1.26, 1.75), (1.24, 1.75))) + capas_pieza()))
        self.assertEqual((dos["filamento_densidad_g_cm3"], dos["filamento_diametro_mm"]), ([1.26, 1.24], [1.75, 1.75]))
        # con dos, los gramos por mm son los de la cabecera (peso / longitud): no se sabe qué filamento hizo cada línea
        self.assertEqual(dos["gramos_pieza"], dos["filamento_g_total"])
        sin = leer_gcode("\n".join(l for l in cabecera_bambu(3000) if "filament_d" not in l) + "\n" +
                         "\n".join(capas_pieza()))
        self.assertNotIn("filamento_densidad_g_cm3", sin)
        self.assertNotIn("filamento_diametro_mm", sin)
        self.assertEqual(sin["gramos_pieza"], sin["filamento_g_total"])

    def test_la_densidad_que_no_es_un_numero_no_se_lee(self):
        cab = [l.replace("1.26", "abc") if l.startswith("; filament_density") else l for l in cabecera_bambu(3000)]
        r = leer_gcode("\n".join(cab + capas_pieza()))
        self.assertNotIn("filamento_densidad_g_cm3", r)
        self.assertEqual(r["filamento_diametro_mm"], 1.75)

    def test_si_la_suma_no_cuadra_con_la_cabecera_lo_dice_el_resultado(self):
        # Margen: 0,01 g (la resolución del peso de la cabecera) + 0,1 % del total. Medido con Bambu Studio 02.08.02.61
        # (cubo de 20 de serie y al 100 %): la suma se aparta 0,002 g.
        bien = leer_gcode("\n".join(cabecera_bambu(3000) + capas_pieza()))
        self.assertTrue(bien["gramos_cuadran"])
        for peso, cuadra in ((9.09 + 0.018, True), (9.09 + 0.022, False), (9.09 - 0.022, False)):
            with self.subTest(peso=peso):
                cab = [f"; total filament weight [g] : {peso:.3f}" if l.startswith("; total filament weight") else l
                       for l in cabecera_bambu(3000)]
                r = leer_gcode("\n".join(cab + capas_pieza()))
                self.assertEqual(r["gramos_cuadran"], cuadra, (peso, r["gramos_por_categoria"]))
        # la extrusión que se lee no es la de la cabecera (aquí, la cabecera cuenta el doble): no cuadra
        r = leer_gcode("\n".join(cabecera_bambu(6000) + capas_pieza()))
        self.assertFalse(r["gramos_cuadran"])
        self.assertEqual(r["gramos_pieza"], round(3000 * G_MM_PLA, 2))


class NumerosEscritosDeOtraForma(unittest.TestCase):
    """En las claves pedidas en `cambios`, el mismo número escrito de otra forma es el mismo valor (H10)."""

    def test_el_mismo_numero_de_una_clave_pedida_es_mismo_numero_y_de_una_no_pedida_sigue_siendo_diferencia(self):
        pares = {"layer_height": ("0.10", "0.1"), "wall_loops": ("3.0", "3"), "top_shell_layers": ("03", "3"),
                 "sparse_infill_density": ("20.0%", "20%"), "infill_density_b": ("15", "15%"),
                 "nozzle_temperature": (["215.0", "215"], "215,215")}
        cfg = {k: v for k, (v, _) in pares.items()}
        cab = {k: h for k, (_, h) in pares.items()}
        a = comparar_ajustes(cfg, cab, set(pares))
        self.assertEqual(a["diferencias"], {})
        self.assertEqual(set(a["explicadas"].values()), {"mismo_numero"})
        self.assertIn("mismo_numero", a["motivos"])
        self.assertEqual(set(comparar_ajustes(cfg, cab)["diferencias"]), set(pares))

    def test_un_si_no_escrito_como_texto_o_otro_numero_siguen_siendo_diferencia(self):
        cfg = {"enable_support": "true", "wall_loops": "1.5", "layer_height": "0.12"}
        cab = {"enable_support": "0", "wall_loops": "1", "layer_height": "0.1"}
        self.assertEqual(set(comparar_ajustes(cfg, cab, set(cfg))["diferencias"]), set(cfg))

    def test_has_scarf_joint_seam_lo_deriva_el_laminador_solo_con_costura_en_bisel(self):
        cfg = {"has_scarf_joint_seam": "0", "seam_slope_type": "all", "filament_scarf_seam_type": ["none"]}
        for cab, explicada in (
                ({"has_scarf_joint_seam": "1", "seam_slope_type": "all", "filament_scarf_seam_type": "none"}, True),
                ({"has_scarf_joint_seam": "1", "seam_slope_type": "none", "filament_scarf_seam_type": "all"}, True),
                ({"has_scarf_joint_seam": "1", "seam_slope_type": "none", "filament_scarf_seam_type": "none"}, False)):
            with self.subTest(cab=cab):
                a = comparar_ajustes({**cfg, "seam_slope_type": cab["seam_slope_type"]}, cab)
                self.assertEqual("has_scarf_joint_seam" in a["diferencias"], not explicada)
                if explicada:
                    self.assertEqual(a["explicadas"]["has_scarf_joint_seam"], "la_deriva_el_laminador")
                    self.assertIn("has_scarf_joint_seam", a["las_deriva_el_laminador"])


if __name__ == "__main__":
    unittest.main()
