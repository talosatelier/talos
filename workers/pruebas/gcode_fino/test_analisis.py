"""El análisis entero sobre 3MF sintéticos (G-code corto escrito a mano): recibo, las comprobaciones que hallan algo
cuando el G-code lo tiene, partes sin STL, copias iguales, capas pedidas y rutas del recibo."""

from __future__ import annotations

import hashlib
import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import talos_trabajadores
from talos_trabajadores.gcode_fino import REGLAS, analizar, texto

from . import _comun as C


def dos_bloques(hueco: float = 0.2):
    """Dos bloques de 10 × 5 en la cama (100…110 y 110+hueco…120+hueco, y 100…105) con su perímetro."""
    return [C.loop(100, 100, 110, 105) + C.loop(110 + hueco, 100, 120 + hueco, 105)]


@C.requiere_corte
class Recibo(C.ConCarpeta):
    def test_cubo_con_su_perimetro_en_cada_capa_pasa_las_seis_con_codigo_0(self):
        f, s = self.cubo()
        r = analizar(f, [s], base=self.t)
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertTrue(r["completo"])
        self.assertEqual({k: c["veredicto"] for k, c in r["comprobaciones"].items()}, {k: "pasa" for k in REGLAS})
        self.assertTrue(all(c["capas_miradas"] == 3 for c in r["comprobaciones"].values()))
        self.assertTrue(r["mensaje"].startswith("No findings"))

    def test_el_recibo_lleva_version_del_paquete_procedencia_hashes_ajustes_y_umbrales_con_origen(self):
        f, s = self.cubo()
        r = analizar(f, [s], base=self.t)
        self.assertEqual((r["modulo"], r["version"], r["procede_de"]),
                         ("gcode_fino", talos_trabajadores.__version__, "gcode_fino 2.5.0"))
        self.assertEqual(r["entradas"]["3mf"]["sha256"], hashlib.sha256(f.read_bytes()).hexdigest())
        g = zipfile.ZipFile(f).read("Metadata/plate_1.gcode")
        self.assertEqual(r["gcode"]["sha256"], hashlib.sha256(g).hexdigest())
        self.assertIs(r["gcode"]["md5_coincide"], True)
        self.assertEqual(r["entradas"]["stl"][0]["sha256"], hashlib.sha256(s.read_bytes()).hexdigest())
        self.assertEqual(r["entradas"]["stl"][0]["desplazamiento_a_cama"], [100.0, 100.0, 0.0])
        self.assertEqual(r["ajustes_leidos"]["line_width"], "0.42")
        self.assertEqual(r["ajustes_leidos"]["laminador"], "BambuStudio 02.08.02.61")
        u = r["umbrales"]
        self.assertEqual(u["ancho_linea"]["valor"], 0.42)
        self.assertIn("line_width", u["ancho_linea"]["origen"])
        self.assertEqual(u["hueco_min"]["regla_proceso"], "hueco_min")
        self.assertAlmostEqual(u["ancho_cordon_min"]["valor"], 0.34)
        self.assertEqual(r["capas"], {"total": 3, "miradas": "1-3", "z_primera": 0.2, "z_ultima": 0.6})
        self.assertEqual(set(r["huella"]) >= {"geometria", "proceso", "ajustes"}, True)

    def test_las_rutas_del_recibo_van_relativas_a_la_base_o_con_solo_el_nombre(self):
        f, s = self.cubo()
        r = analizar(f, [s], base=self.t)
        self.assertEqual(r["entradas"]["3mf"]["ruta"], "cubo.3mf")
        self.assertEqual(r["entradas"]["partes"][0]["cad"], "STL cubo.stl")
        r = analizar(f, [s], base=self.t / "otra")
        self.assertEqual((r["entradas"]["3mf"]["ruta"], r["entradas"]["stl"][0]["ruta"]), ("cubo.3mf", "cubo.stl"))
        r = analizar(f, [s])
        self.assertEqual(C.rutas_absolutas(r, (str(self.t), str(Path.home()))), [])
        self.assertNotIn("ruta_absoluta", r["entradas"]["3mf"])

    def test_un_fallo_inesperado_es_no_evaluable_con_traza_sin_rutas_del_equipo(self):
        f, s = self.cubo()
        with mock.patch("talos_trabajadores.gcode_fino.analisis.umbrales",
                        side_effect=RuntimeError(f"fallo leyendo {self.t / 'cubo.3mf'}")):
            r = analizar(f, [s], base=self.t)
        self.assertEqual(r["codigo"], 2)
        self.assertIn("unexpected error (RuntimeError: fallo leyendo cubo.3mf)", r["mensaje"])
        self.assertIn('File "analisis.py"', r["traza"])
        self.assertEqual(C.rutas_absolutas(r, (str(self.t), str(Path.home()), "site-packages")), [])

    def test_una_capa_sin_perimetro_es_detalle_en_esa_capa(self):
        f, s = self.cubo(lineas_capa=lambda n: C.loop(100, 100, 110, 110) if n != 2 else [])
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1)
        hs = r["comprobaciones"]["detalle"]["hallazgos"]
        self.assertEqual({h["capa"] for h in hs}, {2})
        h = hs[0]
        self.assertEqual((h["regla"], h["pieza"], h["unidad"]), ("detalle", "cubo", "mm from the CAD to the nearest plastic"))
        self.assertTrue(h["detalle"]["nada_extruido_cerca"])
        self.assertTrue(set(h) >= {"umbral", "medido", "capa", "z", "xy", "xy_cama", "tipo_de_linea", "detalle"})

    def test_un_cordon_fuera_del_cad_es_sobra_con_su_distancia(self):
        extra = ["G1 X111.000 Y102.000 F30000", "G1 X111.000 Y108.000 E0.05"]
        f, s = self.cubo(lineas_capa=lambda n: C.loop(100, 100, 110, 110) + (extra if n == 3 else []))
        r = analizar(f, [s])
        hs = r["comprobaciones"]["sobra"]["hallazgos"]
        self.assertEqual({h["capa"] for h in hs}, {3})
        self.assertAlmostEqual(hs[0]["medido"], 1.21, delta=0.01)

    def test_un_cordon_mas_fino_que_media_boquilla_es_anchos_con_su_ancho_y_tipo(self):
        fino = ["; FEATURE: Gap infill", "; LINE_WIDTH: 0.1", "G1 X105 Y105 F30000", "G1 X106 Y105 E0.01"]
        f, s = self.cubo(lineas_capa=lambda n: C.loop(100, 100, 110, 110) + (fino if n == 2 else []))
        hs = analizar(f, [s])["comprobaciones"]["anchos"]["hallazgos"]
        self.assertEqual([(h["capa"], h["medido"], h["tipo_de_linea"]) for h in hs], [(2, 0.1, "Gap infill")])
        self.assertEqual(hs[0]["umbral"], 0.2)

    def test_un_hueco_de_0_2_entre_dos_bloques_es_abierto_y_un_cordon_que_lo_cruza_lo_suelda(self):
        malla = C._malla.unir(C.caja(100, 100, 110, 105, 0.6), C.caja(110.2, 100, 120.2, 105, 0.6))
        sold = ["; FEATURE: Outer wall", "; LINE_WIDTH: 0.45", "G1 X110.1 Y100.3 F30000", "G1 X110.1 Y104.7 E0.1"]
        for nombre, lineas, estado in (("abierto", dos_bloques() * 3, "abierto"),
                                       ("soldado", [dos_bloques()[0] + sold] * 3, "soldado")):
            with self.subTest(nombre):
                f = C.tmf(self.t / f"{nombre}.3mf", [{"partes": [("bloques", malla)]}], C.gcode(lineas))
                r = analizar(f, [])
                hs = r["comprobaciones"]["huecos"]["hallazgos"]
                self.assertIn(f"fine gap in the CAD, { {'abierto': 'open', 'soldado': 'fused'}[estado] }: width", texto(r))
                self.assertEqual(len(hs), 3)
                self.assertTrue(all(h["detalle"]["estado"] == estado for h in hs), hs[0]["detalle"])
                self.assertAlmostEqual(hs[0]["detalle"]["ancho_hueco_mm"], 0.2, delta=0.005)
                self.assertTrue(hs[0]["detalle"]["menor_que_cierre_del_laminador"] is False)

    def test_capas_pedidas_es_parcial_y_solo_mira_esas(self):
        f, s = self.cubo(capas=5, lineas_capa=lambda n: [] if n in (2, 4) else C.loop(100, 100, 110, 110))
        r = analizar(f, [s], capas=(3, 4))
        self.assertFalse(r["completo"])
        self.assertEqual(r["capas"]["miradas"], [3, 4])
        self.assertIn("PARTIAL: layers 3–4 of 5", r["mensaje"])
        self.assertEqual({h["capa"] for c in r["comprobaciones"].values() for h in c["hallazgos"]}, {4})

    def test_en_varios_procesos_da_los_mismos_hallazgos_que_en_uno(self):
        f, s = self.cubo(capas=6, lineas_capa=lambda n: [] if n % 2 else C.loop(100, 100, 110, 110))
        a, b = analizar(f, [s]), analizar(f, [s], procesos=3)
        for k in REGLAS:
            self.assertEqual(a["comprobaciones"][k]["hallazgos"], b["comprobaciones"][k]["hallazgos"])
        self.assertEqual(b["procesos"], 3)


@C.requiere_corte
class Partes(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        lineas = [C.loop(100, 100, 110, 110) + C.loop(120, 100, 130, 110)] * 3
        self.f = C.tmf(self.t / "dos.3mf", [{"partes": [("a", C.caja(100, 100, 110, 110, 0.6)),
                                                         ("b", C.caja(120, 100, 130, 110, 0.6))]}], C.gcode(lineas))
        self.sa = C.stl(self.t / "a.stl", C.caja(0, 0, 10, 10, 0.6))
        self.otra = C.tmf(self.t / "otra.3mf", [{"partes": [("a", C.caja(100, 100, 110, 110, 0.6)),
                                                             ("c", C.caja(120, 100, 125, 110, 0.6))]}],
                          C.gcode([C.loop(100, 100, 110, 110) + C.loop(120, 100, 125, 110)] * 3))

    def test_una_parte_sin_stl_se_mira_con_su_malla_del_3mf(self):
        r = analizar(self.otra, [self.sa], base=self.t)
        partes = {p["nombre"]: p for p in r["entradas"]["partes"]}
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertTrue(r["completo"])
        self.assertEqual(partes["a"]["cad"], "STL a.stl")
        self.assertEqual(partes["c"]["cad"], "mesh from the 3MF, not a separate STL")

    def test_sin_stl_se_miran_todas_las_partes_del_3mf(self):
        r = analizar(self.f, [])
        self.assertEqual(sorted(p["nombre"] for p in r["entradas"]["partes"]), ["a", "b"])
        self.assertTrue(all(p["cad"].startswith("mesh from the 3MF") for p in r["entradas"]["partes"]))

    def test_copias_iguales_casan_con_el_mismo_stl_y_se_miran_todas(self):
        r = analizar(self.f, [self.sa])
        self.assertEqual(sorted(r["entradas"]["stl"][0]["partes_3mf"]), ["a", "b"])
        self.assertEqual(sorted(p["nombre"] for p in r["entradas"]["partes"]), ["a@a", "a@b"])
        self.assertTrue(any("it matches 2 identical pieces" in a for a in r["avisos"]))

    def test_solo_stl_es_parcial_y_nombra_las_partes_sin_mirar(self):
        r = analizar(self.otra, [self.sa], solo_stl=True)
        self.assertFalse(r["completo"])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertIn("PARTIAL: pieces not checked: c", r["mensaje"])
        self.assertEqual(r["partes_sin_mirar"], ["c"])
        self.assertIn("pieces not checked", texto(r))

    def test_el_texto_agrupa_por_capas_y_dice_los_umbrales(self):
        f, s = self.cubo(capas=4, lineas_capa=lambda n: [] if n in (2, 3) else C.loop(100, 100, 110, 110))
        t = texto(analizar(f, [s], base=self.t))
        self.assertIn("gcode_fino 0.1.0 — cubo.3mf", t)
        self.assertIn("[detalle] falla — 2 findings in 4 layers", t)
        self.assertIn("layers 2–3", t)
        self.assertIn("Thresholds: umbral_lineas 3 cordones", t)
        json.dumps(analizar(f, [s]))


@C.requiere_corte
class CadFueraDelGcode(C.ConCarpeta):
    """Alturas del CAD que el G-code no cubre (por encima de su última capa o por debajo de la primera): se miran como
    capas sin ningún cordón, a la altura de capa del G-code. Y una parte que no corta ninguna capa del G-code nunca
    pasa."""

    def tres_capas(self, nombre: str, *otras) -> tuple:
        """Cubo de 10 × 10 × 0,6 con su perímetro en sus 3 capas + `otras` mallas en la misma parte (cama y STL)."""
        cama = C._malla.unir(C.caja(100, 100, 110, 110, 0.6), *[C.caja(*o) for o in otras])
        stl = C._malla.unir(C.caja(0, 0, 10, 10, 0.6), *[C.caja(o[0] - 100, o[1] - 100, o[2] - 100, o[3] - 100,
                                                                  *o[4:]) for o in otras])
        f = C.tmf(self.t / f"{nombre}.3mf", [{"partes": [(nombre, cama)]}], C.gcode([C.loop(100, 100, 110, 110)] * 3))
        return f, C.stl(self.t / f"{nombre}.stl", stl)

    def test_un_pasador_por_encima_de_la_ultima_capa_se_mira_en_las_capas_que_faltan_y_es_detalle(self):
        f, s = self.tres_capas("pasador", (104.875, 104.875, 105.125, 105.125, 0.6, 0.6))
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertTrue(r["completo"])
        self.assertEqual((r["capas"]["total"], r["capas"]["miradas"]), (3, "1-3"))
        self.assertEqual(r["capas"]["sin_gcode"], [{"lado": "encima", "capas": [4, 6], "z": [0.6, 1.2]}])
        self.assertEqual({h["capa"] for h in r["comprobaciones"]["detalle"]["hallazgos"]}, {4, 5, 6})
        self.assertTrue(all(h["detalle"]["nada_extruido_cerca"] for h in r["comprobaciones"]["detalle"]["hallazgos"]))
        self.assertIn("layers 4–6 with no G-code (z 0.6–1.2)", r["mensaje"])
        self.assertEqual(r["entradas"]["partes"][0]["capas_con_corte"], 3)
        self.assertEqual(r["entradas"]["partes"][0]["capas_sin_gcode_con_corte"], 3)

    def test_un_relieve_de_menos_de_media_capa_encima_no_se_ve_y_el_recibo_lo_dice(self):
        f, s = self.tres_capas("relieve", (102.5, 102.5, 107.5, 107.5, 0.09, 0.6))
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertNotIn("sin_gcode", r["capas"])
        self.assertEqual(r["capas"]["fuera_bajo_resolucion"], [{"lado": "encima", "mm": 0.09, "z_cad": 0.69,
                                                                 "z_capa": 0.6}])

    def test_el_cad_por_debajo_de_la_primera_capa_se_mira_en_capas_sin_plastico_por_debajo(self):
        cama = C.caja(100, 100, 110, 110, 1.0, -0.4)
        f = C.tmf(self.t / "hundido.3mf", [{"partes": [("hundido", cama)]}], C.gcode([C.loop(100, 100, 110, 110)] * 3))
        r = analizar(f, [C.stl(self.t / "hundido.stl", C.caja(0, 0, 10, 10, 1.0))])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(r["capas"]["sin_gcode"], [{"lado": "debajo", "capas": [-1, 0], "z": [-0.4, 0.0]}])
        self.assertEqual({h["capa"] for h in r["comprobaciones"]["detalle"]["hallazgos"]}, {-1, 0})

    def test_una_parte_que_no_corta_ninguna_capa_del_g_code_es_no_evaluable_aunque_lo_demas_pase(self):
        # b: lámina de 0,05 flotando encima de la última capa (ninguna capa ni capa sin G-code la corta) o entera bajo
        # la cama; el G-code solo trae el cubo a
        for nombre, b in (("flota", C.caja(120, 100, 130, 110, 0.05, 1.0)), ("bajo", C.caja(120, 100, 130, 110, 0.6, -5))):
            with self.subTest(nombre):
                f = C.tmf(self.t / f"{nombre}.3mf", [{"partes": [("a", C.caja(100, 100, 110, 110, 0.6)), ("b", b)]}],
                          C.gcode([C.loop(100, 100, 110, 110)] * 3))
                r = analizar(f, [])
                self.assertEqual(r["codigo"], 2, r["mensaje"])
                self.assertIn("b: no layer of the G-code cuts this piece", r["mensaje"])
                self.assertIn("it is not printed", r["mensaje"])


@C.requiere_corte
class TopesDeLaCabecera(C.ConCarpeta):
    """La cabecera del G-code (el proyecto o un `cambio`) puede hacer las comprobaciones más exigentes que con los
    perfiles de serie, nunca menos: los umbrales que salen de ella llevan un tope de la herramienta."""

    def test_un_hueco_de_0_2_con_resolution_0_5_sigue_siendo_hueco_y_el_umbral_dice_lo_pedido_y_lo_usado(self):
        malla = C._malla.unir(C.caja(100, 100, 110, 105, 0.6), C.caja(110.2, 100, 120.2, 105, 0.6))
        f = C.tmf(self.t / "hueco.3mf", [{"partes": [("bloques", malla)]}],
                  C.gcode(dos_bloques() * 3, {"resolution": "0.5"}))
        r = analizar(f, [])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(r["comprobaciones"]["huecos"]["n_hallazgos"], 3)
        u = r["umbrales"]
        self.assertEqual((u["ancho_hueco_ruido"]["valor"], u["ancho_hueco_ruido"]["pedido"]), (0.05, 1.0))
        self.assertEqual((u["largo_hueco_ruido"]["valor"], u["simplifica_contorno"]["valor"]), (0.25, 0.0125))
        self.assertIn("tool's limit: the header gave 1 and 0.05 is used", u["ancho_hueco_ruido"]["origen"])
        self.assertTrue(any("threshold ancho_hueco_ruido: the header gave 1 mm" in a for a in r["avisos"]), r["avisos"])

    def test_con_la_resolution_de_serie_el_umbral_de_ruido_no_cambia(self):
        f, s = self.cubo()
        u = analizar(f, [s])["umbrales"]
        self.assertEqual(u["ancho_hueco_ruido"]["valor"], 0.024)
        self.assertNotIn("pedido", u["ancho_hueco_ruido"])

    def test_la_pieza_entera_o_su_primera_capa_mas_pequenas_por_una_compensacion_enorme_no_pasan(self):
        for nombre, cab, lineas in (
                ("contorno", {"xy_contour_compensation": "-2"}, lambda n: C.loop(102, 102, 108, 108)),
                ("pata", {"elefant_foot_compensation": "3"},
                 lambda n: C.loop(103, 103, 107, 107) if n == 1 else C.loop(100, 100, 110, 110))):
            with self.subTest(nombre):
                f, s = self.cubo(lineas_capa=lineas, cabecera=cab, nombre=nombre)
                r = analizar(f, [s])
                self.assertEqual(r["codigo"], 1, r["mensaje"])
                self.assertTrue(r["comprobaciones"]["detalle"]["hallazgos"])

    def test_min_bead_width_no_baja_del_85_por_ciento_en_paredes_ni_sube_en_los_niveles(self):
        from talos_trabajadores.gcode_fino import proceso as PR
        from talos_trabajadores.gcode_fino.umbrales import umbrales
        cab = {**C.CABECERA, "min_bead_width": "10%"}
        u, _ = umbrales(cab, PR.opciones_de(PR.generar(cab), cab))
        self.assertEqual((u["ancho_cordon_min"]["valor"], u["ancho_cordon_min"]["pedido"]), (0.34, 0.04))
        cab = {**C.CABECERA, "min_bead_width": "300%"}
        self.assertEqual(PR.umbrales_mm(PR.generar(cab), cab)["resolucion_cordon_rasgo_grosor"], 0.68)


@C.requiere_corte
class DesplazamientoDelExtrusor(C.ConCarpeta):
    """Bambu Studio escribe el G-code en cama − extruder_offset (X1C y P1S de serie: 0x2, medido): el análisis le
    vuelve a sumar el de la cabecera para compararlo con el CAD."""

    def corrido(self, dx: float, dy: float, vacia: int | None = None):
        return lambda n: [] if n == vacia else C.loop(100 - dx, 100 - dy, 110 - dx, 110 - dy)

    def test_el_g_code_corrido_lo_que_dice_extruder_offset_casa_con_el_cad_y_el_recibo_dice_cuanto_se_sumo(self):
        f, s = self.cubo(lineas_capa=self.corrido(1.5, 2.0), cabecera={"extruder_offset": "1.5x2"})
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        u = r["umbrales"]["desplazamiento_extrusor"]
        self.assertEqual((u["valor"], u["unidad"]), ([1.5, 2.0], "mm"))
        self.assertTrue(u["origen"].startswith("header extruder_offset"), u["origen"])
        self.assertEqual(r["ajustes_leidos"]["extruder_offset"], "1.5x2")
        self.assertFalse([a for a in r["avisos"] if "extruder_offset" in a])

    def test_los_hallazgos_del_g_code_corrido_caen_en_el_cad_y_en_la_cama_donde_los_del_g_code_sin_correr(self):
        f0, s = self.cubo(lineas_capa=self.corrido(0, 0, vacia=2), cabecera={"extruder_offset": "0x0"}, nombre="c0")
        f1, _ = self.cubo(lineas_capa=self.corrido(1.5, 2.0, vacia=2), cabecera={"extruder_offset": "1.5x2"},
                          nombre="c1")
        a, b = analizar(f0, [s]), analizar(f1, [s])
        self.assertEqual((a["codigo"], b["codigo"]), (1, 1))
        for k in REGLAS:
            ha, hb = a["comprobaciones"][k]["hallazgos"], b["comprobaciones"][k]["hallazgos"]
            self.assertEqual([(h["capa"], h["xy"], h["xy_cama"]) for h in ha],
                             [(h["capa"], h["xy"], h["xy_cama"]) for h in hb], k)
        self.assertTrue(a["comprobaciones"]["detalle"]["hallazgos"])

    def test_sin_extruder_offset_en_la_cabecera_no_se_desplaza_y_el_recibo_lo_avisa(self):
        f, s = self.cubo(quitar=("extruder_offset",))
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        u = r["umbrales"]["desplazamiento_extrusor"]
        self.assertEqual(u["valor"], [0.0, 0.0])
        self.assertIn("not in the header", u["origen"])
        self.assertTrue([a for a in r["avisos"] if "extruder_offset" in a], r["avisos"])
        f, s = self.cubo(lineas_capa=self.corrido(0, 2.0), quitar=("extruder_offset",), nombre="corrido")
        self.assertEqual(analizar(f, [s])["codigo"], 1)

    def test_varios_extrusores_con_el_mismo_desplazamiento_se_suman_y_con_distinto_es_no_evaluable(self):
        f, s = self.cubo(lineas_capa=self.corrido(0, 2.0), cabecera={"extruder_offset": "0x2,0x2"})
        self.assertEqual(analizar(f, [s])["codigo"], 0)
        for v in ("0x0,0x2", "dos"):
            with self.subTest(v):
                f, s = self.cubo(cabecera={"extruder_offset": v}, nombre=f"cubo_{len(v)}")
                r = analizar(f, [s])
                self.assertEqual(r["codigo"], 2)
                self.assertIn("extruder_offset", r["mensaje"])


if __name__ == "__main__":
    unittest.main()


def _gcode_zs(capas: list, cabecera: dict | None = None) -> str:
    """G-code como el de Bambu Studio con capas a la z que se pida: `capas` = [(z, líneas)]; la cabecera de cada capa
    lleva LAYER_HEIGHT = z menos la de la capa anterior del G-code, y si una capa con pieza la lleva distinta de
    layer_height, otro «; LAYER_HEIGHT: <layer_height>» dentro, antes de la pieza (como lo escribe Bambu Studio
    02.08.02.61, también tras una capa de solo soporte: medido el 30-11-2026)."""
    cab = {**C.CABECERA, **(cabecera or {})}
    g = ["; HEADER_BLOCK_START", "; BambuStudio 02.08.02.61", f"; total layer number: {len(capas)}",
         "; HEADER_BLOCK_END", "", "; CONFIG_BLOCK_START", *[f"; {k} = {v}" for k, v in sorted(cab.items())],
         "; CONFIG_BLOCK_END", "M83"]
    z0 = 0.0
    for z, lineas in capas:
        g += ["; CHANGE_LAYER", f"; Z_HEIGHT: {z:g}", f"; LAYER_HEIGHT: {z - z0:g}"]
        alto = float(cab.get("layer_height", "0.2"))
        pieza = [i for i, ln in enumerate(lineas)
                 if ln.startswith("; FEATURE:") and ln[10:].strip() not in ("Support", "Support interface")]
        if pieza and abs(z - z0 - alto) > 1e-6:
            lineas = [*lineas[:pieza[0]], f"; LAYER_HEIGHT: {alto:g}", *lineas[pieza[0]:]]
        g += lineas
        z0 = z
    return "\n".join(g) + "\n"


BALSA = {"raft_layers": "3", "raft_contact_distance": "0.1", "layer_height": "0.2"}
SOPORTE = C.loop(98, 98, 112, 112, tipo="Support")
INTERFAZ = C.loop(98, 98, 112, 112, tipo="Support interface")
PIEZA = C.loop(100, 100, 110, 110)


@C.requiere_corte
class LoQueNoEsPieza(C.ConCarpeta):
    """C7 (B14): balsa y capas de solo soporte no se comparan con el CAD; lo de la pieza se sigue viendo."""

    def lamina(self, nombre: str, capas: list, alto: float = 0.6, cabecera: dict | None = None,
               malla=None) -> tuple:
        f = C.tmf(self.t / f"{nombre}.3mf", [{"partes": [(nombre, malla or C.caja(100, 100, 110, 110, alto))]}],
                  _gcode_zs(capas, cabecera))
        return f, C.stl(self.t / f"{nombre}.stl", C.caja(0, 0, 10, 10, alto))

    def test_cubo_sobre_balsa_pasa_y_la_pieza_va_en_z_del_cad(self):
        capas = [(0.2, SOPORTE), (0.5, INTERFAZ), (0.8, INTERFAZ), (1.1, PIEZA), (1.3, PIEZA), (1.5, PIEZA)]
        f, s = self.lamina("balsa", capas, cabecera=BALSA)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertTrue(r["completo"])
        self.assertEqual(r["capas"]["no_pieza"], {"balsa": [1, 2, 3], "solo_soporte": [], "suelo_pieza_gcode_mm": 0.9})
        self.assertEqual((r["capas"]["total"], r["capas"]["miradas"], r["capas"]["z_primera"]), (6, "1-6", 0.2))
        self.assertTrue(all(c["capas_miradas"] == 3 for c in r["comprobaciones"].values()))

    def test_la_misma_balsa_sin_raft_layers_en_la_cabecera_sigue_fallando(self):
        # sin decir que hay balsa no se inventa un suelo: como antes, la pieza no casa con el G-code (no evaluable)
        capas = [(0.2, SOPORTE), (0.5, INTERFAZ), (0.8, INTERFAZ), (1.1, PIEZA), (1.3, PIEZA), (1.5, PIEZA)]
        f, s = self.lamina("balsa_callada", capas, cabecera={"raft_layers": "0"})
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 2, r["mensaje"])
        self.assertIn("does not match the G-code", r["mensaje"])

    def test_sobre_balsa_una_capa_de_pieza_sin_perimetro_sigue_siendo_detalle(self):
        capas = [(0.2, SOPORTE), (0.5, INTERFAZ), (0.8, INTERFAZ), (1.1, PIEZA), (1.3, ["; FEATURE: Outer wall"]),
                 (1.5, PIEZA)]
        f, s = self.lamina("balsa_hueca", capas, cabecera=BALSA)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual({h["capa"] for h in r["comprobaciones"]["detalle"]["hallazgos"]}, {5})

    def test_balsa_y_cad_desalineados_sale_en_el_cad_que_sobra(self):
        # pieza de 0,8 en el CAD y 3 capas de pieza sobre la balsa: la cuarta falta y se ve (encima del G-code)
        capas = [(0.2, SOPORTE), (0.5, INTERFAZ), (0.8, INTERFAZ), (1.1, PIEZA), (1.3, PIEZA), (1.5, PIEZA)]
        f, s = self.lamina("balsa_corta", capas, alto=0.8, cabecera=BALSA)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(r["capas"]["sin_gcode"][0]["lado"], "encima")

    def test_una_capa_de_solo_soporte_entre_las_de_la_pieza_no_se_mira_y_la_pieza_pasa(self):
        capas = [(0.2, PIEZA), (0.4, PIEZA), (0.470588, SOPORTE), (0.6, PIEZA)]
        f, s = self.lamina("independiente", capas)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertEqual(r["capas"]["no_pieza"]["solo_soporte"], [3])
        self.assertTrue(all(c["capas_miradas"] == 3 for c in r["comprobaciones"].values()))

    def test_un_hueco_de_solo_soporte_donde_el_cad_sigue_es_falla_en_capas_sin_g_code_en_medio(self):
        # C7-R S1: la pieza sigue entre 0,4 y 0,8 y el G-code solo trae soporte ahí; antes «pasa» (capas quitadas) o
        # falla con la z corrida (la capa de 1,0 medía 0,6)
        capas = [(0.2, PIEZA), (0.4, PIEZA), (0.6, SOPORTE), (0.8, SOPORTE), (1.0, PIEZA)]
        f, s = self.lamina("hueco_con_cad", capas, alto=1.0)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(r["capas"]["sin_gcode"], [{"lado": "en_medio", "capas": [6, 7], "z": [0.4, 0.8]}])
        hall = {h["capa"] for rg in r["comprobaciones"].values() for h in rg.get("hallazgos", [])}
        self.assertEqual(hall, {6, 7})
        self.assertIn("in a gap between part layers of the G-code", r["mensaje"])

    def test_un_hueco_de_solo_soporte_donde_el_cad_no_sigue_pasa(self):
        # C7-R S12 sin aleta: bloque hasta 0,4 y placa desde 0,8 sobre soporte
        capas = [(0.2, PIEZA), (0.4, PIEZA), (0.6, SOPORTE), (0.8, SOPORTE), (1.0, PIEZA)]
        dos = C._malla.unir(C.caja(100, 100, 110, 110, 0.4), C.caja(100, 100, 110, 110, 0.2, 0.8))
        f = C.tmf(self.t / "hueco_sin_cad.3mf", [{"partes": [("hueco_sin_cad", dos)]}], _gcode_zs(capas))
        s = C.stl(self.t / "hueco_sin_cad.stl", C._malla.unir(C.caja(0, 0, 10, 10, 0.4), C.caja(0, 0, 10, 10, 0.2, 0.8)))
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertNotIn("sin_gcode", r["capas"])
        self.assertEqual(r["capas"]["no_pieza"]["solo_soporte"], [3, 4])

    def test_una_capa_de_solo_soporte_donde_falta_la_ultima_de_la_pieza_sigue_fallando(self):
        # el CAD llega a 0,8 y la capa de 0,8 solo trae soporte: la pieza no se imprimió ahí
        capas = [(0.2, PIEZA), (0.4, PIEZA), (0.6, PIEZA), (0.8, SOPORTE)]
        f, s = self.lamina("sin_techo", capas, alto=0.8)
        r = analizar(f, [s])
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(r["capas"]["sin_gcode"][0]["lado"], "encima")
