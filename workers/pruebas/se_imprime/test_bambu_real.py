"""Con Bambu Studio de verdad (solo con BAMBU_APPIMAGE; sin ella se saltan diciéndolo): la tabla de casos de
contracts/cases/prints.json entera contra la operación, con el proyecto neutro por defecto (X1 Carbon de serie, sin
forzar ningún ajuste), las probetas y los ficheros auxiliares generados en el momento con las órdenes del corredor de
casos (test_parts/ficheros_de_casos.py una vez, copiado a la base de cada caso, y la probeta del caso; accepted/uno.json
acepta de verdad el hueco de hueco_0_38); y el recibo de la placa grande (12 × 10 celdas), que cabe en 1 MiB. Cada caso imprime
en stderr una fila: esperado frente a obtenido y segundos. Los casos con `espera.error` no se corren contra la
operación (los da el núcleo antes de arrancarla): se saltan, con su fila y su cuenta en el resumen."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from puerta import _comun as PC

from talos_trabajadores.laminado.proyecto import ajustes_proyecto
from talos_trabajadores.se_imprime import se_imprime

from . import _comun as C
from .test_contrato import CON_ERROR, PROYECTO, SALIDA, SALTADOS, montar_caso

POR_CASO = {c["id"]: c for c in C.CASOS}
CORREN = [c for c in C.CASOS if "error" not in c["expected"]]


class ConNeutro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="se_imprime_real_")
        cls.t = Path(cls._tmp.name)
        cls.comun = cls.t / "comun"
        cls.comun.mkdir()
        cls.info = C.ficheros_de_casos(cls.comun, C.appimage())
        cls.neutro = cls.comun / PROYECTO

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def correr(cls, nombre: str, entradas: list, parametros: dict, lanzar: Path) -> dict:
        d = cls.t / nombre
        base, salida = d / "inputs", d / "output"
        base.mkdir(parents=True)
        trabajo = C.montar(lanzar, base, entradas, parametros)
        t0 = time.monotonic()
        rec = se_imprime(trabajo, base, salida, appimage=C.appimage(), reloj=C.reloj)
        return {"rec": rec, "trabajo": trabajo, "output": salida, "seconds": round(time.monotonic() - t0, 1)}

    @classmethod
    def correr_caso(cls, caso: dict, nombre: str | None = None) -> dict:
        lanzar = cls.t / (nombre or caso["id"]) / "lanzar"
        shutil.copytree(cls.comun, lanzar)
        entradas, parametros = montar_caso(caso, lanzar)
        return cls.correr(nombre or caso["id"], entradas, parametros, lanzar)


@C.requiere_bambu
@PC.requiere_corte
class TablaDeCasos(ConNeutro):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.r = {caso["id"]: cls.correr_caso(caso) for caso in CORREN}
        print(f"\n[tabla] Bambu Studio {cls.info['bambu_studio']}, proyecto neutro {cls.info['profiles']}",
              file=sys.stderr)
        for caso in C.CASOS:
            e = caso["expected"]
            if "error" in e:
                print(f"[tabla] {caso['id']:<30} espera error {e['error']}, salida {e['exit_code']}: saltado (lo da el "
                      "núcleo antes de arrancar la operación)", file=sys.stderr)
                continue
            x = cls.r[caso["id"]]
            rec = x["rec"]
            print(f"[tabla] {caso['id']:<30} espera {e.get('verdict', '—')}/{e.get('code', '—'):<26} "
                  f"da {rec['verdict']}/{rec['code']:<26} completo {rec['complete']!s:<5} {x['seconds']:>6} s "
                  f"— {rec['message'][:150]}", file=sys.stderr)
        print(f"[tabla] {len(C.CASOS)} casos: {len(CORREN)} corridos contra la operación, {len(CON_ERROR)} saltados "
              f"({', '.join(c['id'] for c in CON_ERROR)})", file=sys.stderr)

    def test_los_casos_con_espera_error_se_saltan(self):
        self.assertEqual(len(CORREN) + len(CON_ERROR), len(C.CASOS))
        self.skipTest(SALTADOS.format(n=len(CON_ERROR), ids=", ".join(c["id"] for c in CON_ERROR)))

    def test_cada_recibo_cumple_el_contrato(self):
        for ident, x in self.r.items():
            with self.subTest(caso=ident):
                self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["output"]))

    def test_cada_caso_con_codigo_da_el_veredicto_y_el_codigo_que_espera(self):
        for caso in C.CASOS:
            e = caso["expected"]
            if "code" not in e:
                continue
            with self.subTest(caso=caso["id"]):
                rec = self.r[caso["id"]]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), (e["verdict"], e["code"]), rec["message"])
                self.assertEqual(SALIDA[rec["verdict"]], e["exit_code"])
                if "complete" in e:
                    self.assertEqual(rec["complete"], e["complete"])

    def test_el_cambio_fuera_de_rango_lo_dice_bambu_studio_y_el_mensaje_lleva_la_clave_y_el_valor(self):
        x = self.r["cambio-fuera-de-rango"]
        rec = x["rec"]
        self.assertEqual(rec["message"], "The change sparse_infill_density = 200% is not valid.")
        log = (x["output"].parent / rec["data"]["slicing"]["log"]).read_text(encoding="utf-8", errors="replace")
        self.assertIn("sparse_infill_density: 200% not in range", log)

    def test_la_lamina_sin_capas_deja_su_registro_no_mira_el_g_code_y_el_motivo_va_sin_rutas(self):
        x = self.r["lamina-mas-fina-que-una-capa"]
        rec, lam = x["rec"], x["rec"]["data"]["slicing"]
        self.assertEqual(lam["error"], "LaminadoFallido")
        log = (x["output"].parent / lam["log"]).read_text(encoding="utf-8", errors="replace")
        self.assertIn("No layers were detected", log)
        self.assertIsNone(rec["data"]["gate"])
        self.assertIn("Bambu Studio says “No layers were detected", rec["message"])
        for ruta in (str(x["output"]), str(x["trabajo"]["base_folder"]), str(Path.home())):
            self.assertNotIn(ruta, rec["message"])

    def test_el_modo_jarron_nombra_las_claves_que_no_llegaron(self):
        dif = self.r["modo-jarron"]["rec"]["data"]["slicing"]["settings"]["differences"]
        self.assertLessEqual({"wall_loops", "sparse_infill_density", "top_shell_layers"}, set(dif))
        self.assertEqual((dif["wall_loops"]["project"], dif["wall_loops"]["header"]), ("2", "1"))

    def test_con_dos_filamentos_lo_sin_causa_es_la_purga_y_el_proyecto_trae_dos(self):
        rec = self.r["dos-filamentos-purga-sin-causa"]["rec"]
        a = rec["data"]["slicing"]["settings"]
        self.assertEqual((list(a["unexplained"]), a["differences"]), (["filament_prime_volume"], {}))
        cfg = ajustes_proyecto(self.comun / "projects" / "dos_filamentos.3mf")
        self.assertEqual(len(cfg["filament_settings_id"]), 2)
        self.assertTrue(zipfile.is_zipfile(self.comun / "projects" / "dos_filamentos.3mf"))

    def test_datos_impresion_es_la_cabecera_del_g_code_de_cada_laminado(self):
        from talos_trabajadores.gcode_fino.lectura import cabecera, leer_laminado

        vistos = 0
        for ident, x in self.r.items():
            rec = x["rec"]
            lam = rec["data"].get("slicing") or {}
            if "error" in lam or "3mf" not in lam:
                self.assertNotIn("print_settings", rec["data"], ident)
                continue
            with self.subTest(caso=ident):
                cab = cabecera(leer_laminado(x["output"].parent / lam["3mf"])["gcode"])
                i = rec["data"]["print_settings"]
                self.assertEqual(i["missing"], [])
                self.assertEqual(i["perimeters"], int(cab["wall_loops"]))
                self.assertEqual(i["infill_pct"], float(cab["sparse_infill_density"].rstrip("%")))
                self.assertEqual((i["top_solid_layers"], i["bottom_solid_layers"]),
                                 (int(cab["top_shell_layers"]), int(cab["bottom_shell_layers"])))
                self.assertEqual((i["layer_height_mm"], i["first_layer_height_mm"]),
                                 (float(cab["layer_height"]), float(cab["initial_layer_print_height"])))
                self.assertEqual(i["supports"]["enabled"], cab["enable_support"] == "1")
                self.assertEqual(i["raft"]["layers"], int(cab["raft_layers"]))
                self.assertEqual(i["material"]["density_g_cm3"], lam["filament_density_g_cm3"])
                for campo, clave in i["keys"].items():
                    self.assertIn(clave, cab, campo)
                vistos += 1
        self.assertGreaterEqual(vistos, 25)
        i = self.r["cambios-en-datos-impresion"]["rec"]["data"]["print_settings"]
        self.assertEqual((i["perimeters"], i["infill_pct"]), (3, 40.0))

    def test_los_gramos_de_soporte_son_lo_que_el_soporte_anade_al_laminado(self):
        # con y sin soporte la pieza es la misma: el total de más es el soporte (y la balsa), a ±0,02 g (redondeos)
        sin = self.r["voladizo-sin-soportes"]["rec"]["data"]["slicing"]
        for ident in ("voladizo-con-soporte-normal", "voladizo-con-balsa", "voladizo-con-soporte-normal-y-balsa"):
            with self.subTest(caso=ident):
                con = self.r[ident]["rec"]["data"]["slicing"]
                self.assertTrue(con["grams_match"])
                self.assertGreater(con["support_g"], 0.1)
                self.assertAlmostEqual(con["total_g"] - sin["total_g"], con["support_g"], delta=0.02)
                self.assertAlmostEqual(con["part_g"], sin["part_g"], delta=0.02)

    def test_balsa_y_soporte_normal_quitan_sus_capas_y_la_aleta_sigue_fallando_por_paredes(self):
        pu = {k: json.loads((self.r[k]["output"].parent / self.r[k]["rec"]["data"]["gate"]["receipt"]).read_text())
              for k in ("voladizo-con-soporte-normal", "voladizo-con-balsa", "voladizo-con-aleta-soporte-y-balsa")}
        np_ = pu["voladizo-con-soporte-normal"]["layers"]["not_part"]
        self.assertEqual((np_["raft"], np_["part_floor_gcode_mm"]), ([], 0.0))
        self.assertGreater(len(np_["support_only"]), 5)
        np_ = pu["voladizo-con-balsa"]["layers"]["not_part"]
        self.assertGreaterEqual(len(np_["raft"]), 3)
        self.assertGreater(np_["part_floor_gcode_mm"], 0.5)
        self.assertEqual(pu["voladizo-con-balsa"]["layers"]["z_first"], 0.2)
        aleta = pu["voladizo-con-aleta-soporte-y-balsa"]["checks"]["walls"]
        self.assertEqual(aleta["verdict"], "fails")
        self.assertTrue(all(h["detail"].get("cad_thickness_mm", 0.09) < 0.2 for h in aleta["findings"]))

    def test_el_voladizo_sin_soportes_dice_el_aviso_de_bambu_studio(self):
        rec = self.r["voladizo-sin-soportes"]["rec"]
        self.assertIn("has floating cantilever", rec["message"])
        self.assertEqual(rec["what_would_work"], C.DECLARADOS["slicer_warning"]["what_would_work"])

    def test_el_bloque_hundido_dice_su_punto_mas_bajo(self):
        rec = self.r["bloque-hundido"]["rec"]
        self.assertIn("the lowest point is at z = −2.00 mm", rec["message"])

    def test_otro_fichero_de_aceptados_es_otra_entrada_y_su_aceptado_vale_contra_el_laminado_nuevo(self):
        otro = POR_CASO["aceptados-cambian-el-id"]["expected"]["id_other_than"]
        con, sin = self.r["aceptados-cambian-el-id"], self.r[otro]
        self.assertNotEqual(con["trabajo"]["job_id"], sin["trabajo"]["job_id"])
        self.assertEqual([e["role"] for e in con["trabajo"]["inputs"]], ["part", "project", "accepted"])
        pu = con["rec"]["data"]["gate"]
        self.assertEqual((pu["n_accepted"], pu["n_out_of_date"]), (1, 0), pu)

    def test_la_misma_peticion_otra_vez_es_el_mismo_id_y_da_el_mismo_codigo(self):
        caso = POR_CASO["misma-peticion-mismo-recibo"]
        otra = self.correr_caso(caso, "misma-peticion-otra-vez")
        una = self.r[caso["id"]]
        self.assertEqual(otra["trabajo"]["job_id"], una["trabajo"]["job_id"])
        self.assertEqual((otra["rec"]["verdict"], otra["rec"]["code"]),
                         (una["rec"]["verdict"], una["rec"]["code"]))

    def test_el_neutro_cortado_a_medias_tambien_es_proyecto_invalido(self):
        # ficheros_de_casos corta el 3MF mínimo; cortar el neutro da el mismo código
        from test_parts import proyecto_truncado

        caso = POR_CASO["proyecto-truncado"]
        lanzar = self.t / "truncado-del-neutro" / "lanzar"
        shutil.copytree(self.comun, lanzar)
        proyecto_truncado.generar(lanzar / "projects", origen=self.neutro)
        self.assertNotEqual((lanzar / "projects" / "truncado.3mf").read_bytes(),
                            (self.comun / "projects" / "truncado.3mf").read_bytes())
        entradas, parametros = montar_caso(caso, lanzar)
        rec = self.correr("truncado-del-neutro", entradas, parametros, lanzar)["rec"]
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_project"), rec["message"])

    def test_bloque_sano_con_el_neutro_de_serie_es_listo_sin_ajustes_perdidos_ni_sin_causa(self):
        rec = self.r["misma-peticion-mismo-recibo"]["rec"]
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("passes", "ready", True), rec["message"])
        a = rec["data"]["slicing"]["settings"]
        self.assertEqual((a["differences"], a["unexplained"]), ({}, {}))
        self.assertEqual(a["explained_by_reason"].get("ignored_by_command_line"), 1)

    def test_el_bloque_sano_en_step_da_lo_mismo_que_en_stl_y_lleva_su_malla(self):
        stl, step = (self.r[i] for i in ("bloque-sano-listo", "bloque-sano-en-step"))
        lam = {k: x["rec"]["data"]["slicing"] for k, x in (("stl", stl), ("step", step))}
        print(f"\n[tabla] bloque_sano: STL {lam['stl']['part_g']} g {stl['seconds']} s, STEP "
              f"{lam['step']['part_g']} g {step['seconds']} s", file=sys.stderr)
        self.assertEqual((step["rec"]["verdict"], step["rec"]["code"], step["rec"]["message"]),
                         (stl["rec"]["verdict"], stl["rec"]["code"], stl["rec"]["message"]))
        [m] = step["rec"]["data"]["meshes"]
        self.assertEqual((m["part"], m["path"]), ("bloque_sano.step", "output/mesh/bloque_sano.stl"))
        self.assertTrue((step["output"].parent / m["path"]).is_file())
        self.assertNotIn("meshes", stl["rec"]["data"])


@C.requiere_bambu
@PC.requiere_corte
class LoQueNoSeImprime(ConNeutro):
    """Piezas que Bambu Studio lamina sin decir nada y no salen como el CAD: nunca «pasa». Lo que el G-code deja fuera
    por encima (pasador_arriba), y los umbrales que salen de la cabecera con un `cambio` que los aflojaría (tope de la
    herramienta). Y las que lamina avisando de un voladizo o una parte en el aire sin soporte (voladizo_10, una parte
    flotando junto a otra apoyada): la orden no mira voladizos."""

    @classmethod
    def setUpClass(cls):
        from shapely.geometry import box

        from test_parts import _malla, bloque_sano, hueco_0_20, pasador_arriba, voladizo_10

        super().setUpClass()
        cls.x = {}
        for nombre, generar, cambios in (
                ("pasador", pasador_arriba.generar, {}),
                ("voladizo", voladizo_10.generar, {}),
                ("flotando", lambda d: _malla.escribir_partes(d, {"A_apoyada": _malla.extruir(box(0, 0, 20, 20), 4.0),
                                                                  "B_flotando": _malla.extruir(box(30, 0, 40, 10), 4.0,
                                                                                               2.0)}), {}),
                ("relieve", lambda d: _malla.escribir_partes(d, {"relieve": _malla.escalonar(
                    box(0, 0, 20, 20), box(7.5, 7.5, 12.5, 12.5), 0.0, 4.0, 4.09)}), {}),
                ("resolution", hueco_0_20.generar, {"resolution": "0.5"}),
                ("pata", bloque_sano.generar, {"elefant_foot_compensation": "3"}),
                ("contorno", bloque_sano.generar, {"xy_contour_compensation": "-2"})):
            lanzar = cls.t / nombre / "lanzar"
            lanzar.mkdir(parents=True)
            shutil.copyfile(cls.neutro, lanzar / PROYECTO)
            stls = [p.name for p in generar(lanzar)]
            cls.x[nombre] = cls.correr(f"{nombre}/trabajo", [*(("part", s) for s in stls), ("project", PROYECTO)],
                                       {"overrides": cambios} if cambios else {}, lanzar)
            rec = cls.x[nombre]["rec"]
            print(f"\n[no se imprime] {nombre:<11} da {rec['verdict']}/{rec['code']} — {rec['message'][:200]}",
                  file=sys.stderr)

    def test_cada_recibo_cumple_el_contrato(self):
        for nombre, x in self.x.items():
            with self.subTest(nombre):
                self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["output"]))

    def test_el_pasador_que_el_g_code_no_trae_es_falla_con_las_capas_que_faltan(self):
        rec = self.x["pasador"]["rec"]
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("fails", "failures_in_gcode", True))
        self.assertEqual(rec["data"]["slicing"]["layers"], 20)
        self.assertIn("layers 21–35 (z 4–7 mm) are not in the G-code", rec["message"])

    def test_un_voladizo_o_una_parte_en_el_aire_sin_soporte_que_bambu_studio_avisa_nunca_pasa(self):
        for nombre in ("voladizo", "flotando"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"], rec["complete"]),
                                 ("not_evaluable", "slicer_warning", False), rec["message"])
                self.assertIn("has floating cantilever", rec["message"])
                self.assertIn("(overhang or region in mid-air without support)", rec["message"])

    def test_un_relieve_de_menos_de_media_capa_no_es_falla_y_el_alcance_lo_dice(self):
        rec = self.x["relieve"]["rec"]
        self.assertEqual(rec["verdict"], "passes", rec["message"])
        self.assertIn("what the CAD extends above the last layer of the G-code (0.09 mm, less than half a layer): below "
                      "the resolution in z, it is not checked", rec["scope"]["does_not_cover"])

    def test_resolution_0_5_no_tira_como_ruido_el_hueco_de_0_20(self):
        rec = self.x["resolution"]["rec"]
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"), rec["message"])
        u = rec["thresholds"]["noise_gap_width"]
        self.assertEqual((u["value"], u["origin"]), (0.05, "tool_decision"))

    def test_una_compensacion_enorme_de_la_primera_capa_o_del_contorno_no_pasa(self):
        for nombre in ("pata", "contorno"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"), rec["message"])


@C.requiere_bambu
@PC.requiere_corte
class PlacaGrande(ConNeutro):
    """placa_muchos_rasgos de 12 × 10 celdas: miles de hallazgos y una zona de cientos de grupos."""

    @classmethod
    def setUpClass(cls):
        from test_parts import placa_muchos_rasgos

        super().setUpClass()
        lanzar = cls.t / "placa" / "lanzar"
        lanzar.mkdir(parents=True)
        shutil.copyfile(cls.neutro, lanzar / PROYECTO)
        placa_muchos_rasgos.generar(lanzar, n=12, m=10)
        cls.x = cls.correr("placa/trabajo", [("part", "placa_muchos_rasgos.stl"), ("project", PROYECTO)], {}, lanzar)
        print(f"\n[placa] {cls.x['rec']['code']} en {cls.x['seconds']} s, recibo de "
              f"{len(json.dumps(cls.x['rec'], ensure_ascii=False).encode())} bytes", file=sys.stderr)

    def test_el_recibo_de_la_placa_cumple_el_contrato_y_cabe_en_1_mib_con_el_resumen_de_la_puerta(self):
        rec = self.x["rec"]
        self.assertEqual([], C.errores_de_contrato(rec, self.x["trabajo"], self.x["output"]))
        self.assertLess(len(json.dumps(rec, ensure_ascii=False).encode()), 1 << 20)
        self.assertLess(len(json.dumps(rec["data"]["gate"], ensure_ascii=False, separators=(",", ":"))), 8000)
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"))
        self.assertTrue((self.x["output"].parent / rec["data"]["gate"]["receipt"]).is_file())


if __name__ == "__main__":
    unittest.main()
