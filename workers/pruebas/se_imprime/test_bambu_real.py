"""Con Bambu Studio de verdad (solo con BAMBU_APPIMAGE; sin ella se saltan diciéndolo): la tabla de casos de
contracts/casos/se_imprime.json entera contra la operación, con el proyecto neutro por defecto (X1 Carbon de serie, sin
forzar ningún ajuste), las probetas y los ficheros auxiliares generados en el momento con las órdenes del corredor de
casos (test_parts/ficheros_de_casos.py una vez, copiado a la base de cada caso, y la probeta del caso; aceptados/uno.json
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
CORREN = [c for c in C.CASOS if "error" not in c["espera"]]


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
        base, salida = d / "entradas", d / "salida"
        base.mkdir(parents=True)
        trabajo = C.montar(lanzar, base, entradas, parametros)
        t0 = time.monotonic()
        rec = se_imprime(trabajo, base, salida, appimage=C.appimage(), reloj=C.reloj)
        return {"rec": rec, "trabajo": trabajo, "salida": salida, "segundos": round(time.monotonic() - t0, 1)}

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
        print(f"\n[tabla] Bambu Studio {cls.info['bambu_studio']}, proyecto neutro {cls.info['perfiles']}",
              file=sys.stderr)
        for caso in C.CASOS:
            e = caso["espera"]
            if "error" in e:
                print(f"[tabla] {caso['id']:<30} espera error {e['error']}, salida {e['salida']}: saltado (lo da el "
                      "núcleo antes de arrancar la operación)", file=sys.stderr)
                continue
            x = cls.r[caso["id"]]
            rec = x["rec"]
            print(f"[tabla] {caso['id']:<30} espera {e.get('veredicto', '—')}/{e.get('codigo', '—'):<26} "
                  f"da {rec['veredicto']}/{rec['codigo']:<26} completo {rec['completo']!s:<5} {x['segundos']:>6} s "
                  f"— {rec['mensaje'][:150]}", file=sys.stderr)
        print(f"[tabla] {len(C.CASOS)} casos: {len(CORREN)} corridos contra la operación, {len(CON_ERROR)} saltados "
              f"({', '.join(c['id'] for c in CON_ERROR)})", file=sys.stderr)

    def test_los_casos_con_espera_error_se_saltan(self):
        self.assertEqual(len(CORREN) + len(CON_ERROR), len(C.CASOS))
        self.skipTest(SALTADOS.format(n=len(CON_ERROR), ids=", ".join(c["id"] for c in CON_ERROR)))

    def test_cada_recibo_cumple_el_contrato(self):
        for ident, x in self.r.items():
            with self.subTest(caso=ident):
                self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["salida"]))

    def test_cada_caso_con_codigo_da_el_veredicto_y_el_codigo_que_espera(self):
        for caso in C.CASOS:
            e = caso["espera"]
            if "codigo" not in e:
                continue
            with self.subTest(caso=caso["id"]):
                rec = self.r[caso["id"]]["rec"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), (e["veredicto"], e["codigo"]), rec["mensaje"])
                self.assertEqual(SALIDA[rec["veredicto"]], e["salida"])
                if "completo" in e:
                    self.assertEqual(rec["completo"], e["completo"])

    def test_el_cambio_fuera_de_rango_lo_dice_bambu_studio_y_el_mensaje_lleva_la_clave_y_el_valor(self):
        x = self.r["cambio-fuera-de-rango"]
        rec = x["rec"]
        self.assertEqual(rec["mensaje"], "The change sparse_infill_density = 200% is not valid.")
        log = (x["salida"].parent / rec["datos"]["laminado"]["log"]).read_text(encoding="utf-8", errors="replace")
        self.assertIn("sparse_infill_density: 200% not in range", log)

    def test_la_lamina_sin_capas_deja_su_registro_no_mira_el_g_code_y_el_motivo_va_sin_rutas(self):
        x = self.r["lamina-mas-fina-que-una-capa"]
        rec, lam = x["rec"], x["rec"]["datos"]["laminado"]
        self.assertEqual(lam["error"], "LaminadoFallido")
        log = (x["salida"].parent / lam["log"]).read_text(encoding="utf-8", errors="replace")
        self.assertIn("No layers were detected", log)
        self.assertIsNone(rec["datos"]["puerta"])
        self.assertIn("Bambu Studio says “No layers were detected", rec["mensaje"])
        for ruta in (str(x["salida"]), str(x["trabajo"]["carpeta_base"]), str(Path.home())):
            self.assertNotIn(ruta, rec["mensaje"])

    def test_el_modo_jarron_nombra_las_claves_que_no_llegaron(self):
        dif = self.r["modo-jarron"]["rec"]["datos"]["laminado"]["ajustes"]["diferencias"]
        self.assertLessEqual({"wall_loops", "sparse_infill_density", "top_shell_layers"}, set(dif))
        self.assertEqual((dif["wall_loops"]["proyecto"], dif["wall_loops"]["cabecera"]), ("2", "1"))

    def test_con_dos_filamentos_lo_sin_causa_es_la_purga_y_el_proyecto_trae_dos(self):
        rec = self.r["dos-filamentos-purga-sin-causa"]["rec"]
        a = rec["datos"]["laminado"]["ajustes"]
        self.assertEqual((list(a["sin_causa"]), a["diferencias"]), (["filament_prime_volume"], {}))
        cfg = ajustes_proyecto(self.comun / "proyectos" / "dos_filamentos.3mf")
        self.assertEqual(len(cfg["filament_settings_id"]), 2)
        self.assertTrue(zipfile.is_zipfile(self.comun / "proyectos" / "dos_filamentos.3mf"))

    def test_datos_impresion_es_la_cabecera_del_g_code_de_cada_laminado(self):
        from talos_trabajadores.gcode_fino.lectura import cabecera, leer_laminado

        vistos = 0
        for ident, x in self.r.items():
            rec = x["rec"]
            lam = rec["datos"].get("laminado") or {}
            if "error" in lam or "3mf" not in lam:
                self.assertNotIn("impresion", rec["datos"], ident)
                continue
            with self.subTest(caso=ident):
                cab = cabecera(leer_laminado(x["salida"].parent / lam["3mf"])["gcode"])
                i = rec["datos"]["impresion"]
                self.assertEqual(i["faltan"], [])
                self.assertEqual(i["perimetros"], int(cab["wall_loops"]))
                self.assertEqual(i["relleno_pct"], float(cab["sparse_infill_density"].rstrip("%")))
                self.assertEqual((i["capas_macizas_arriba"], i["capas_macizas_abajo"]),
                                 (int(cab["top_shell_layers"]), int(cab["bottom_shell_layers"])))
                self.assertEqual((i["altura_capa_mm"], i["altura_primera_capa_mm"]),
                                 (float(cab["layer_height"]), float(cab["initial_layer_print_height"])))
                self.assertEqual(i["soportes"]["activados"], cab["enable_support"] == "1")
                self.assertEqual(i["balsa"]["capas"], int(cab["raft_layers"]))
                self.assertEqual(i["material"]["densidad_g_cm3"], lam["filamento_densidad_g_cm3"])
                for campo, clave in i["claves"].items():
                    self.assertIn(clave, cab, campo)
                vistos += 1
        self.assertGreaterEqual(vistos, 25)
        i = self.r["cambios-en-datos-impresion"]["rec"]["datos"]["impresion"]
        self.assertEqual((i["perimetros"], i["relleno_pct"]), (3, 40.0))

    def test_los_gramos_de_soporte_son_lo_que_el_soporte_anade_al_laminado(self):
        # con y sin soporte la pieza es la misma: el total de más es el soporte (y la balsa), a ±0,02 g (redondeos)
        sin = self.r["voladizo-sin-soportes"]["rec"]["datos"]["laminado"]
        for ident in ("voladizo-con-soporte-normal", "voladizo-con-balsa", "voladizo-con-soporte-normal-y-balsa"):
            with self.subTest(caso=ident):
                con = self.r[ident]["rec"]["datos"]["laminado"]
                self.assertTrue(con["gramos_cuadran"])
                self.assertGreater(con["gramos_soporte"], 0.1)
                self.assertAlmostEqual(con["gramos_total"] - sin["gramos_total"], con["gramos_soporte"], delta=0.02)
                self.assertAlmostEqual(con["gramos_pieza"], sin["gramos_pieza"], delta=0.02)

    def test_balsa_y_soporte_normal_quitan_sus_capas_y_la_aleta_sigue_fallando_por_paredes(self):
        pu = {k: json.loads((self.r[k]["salida"].parent / self.r[k]["rec"]["datos"]["puerta"]["recibo"]).read_text())
              for k in ("voladizo-con-soporte-normal", "voladizo-con-balsa", "voladizo-con-aleta-soporte-y-balsa")}
        np_ = pu["voladizo-con-soporte-normal"]["capas"]["no_pieza"]
        self.assertEqual((np_["balsa"], np_["suelo_pieza_gcode_mm"]), ([], 0.0))
        self.assertGreater(len(np_["solo_soporte"]), 5)
        np_ = pu["voladizo-con-balsa"]["capas"]["no_pieza"]
        self.assertGreaterEqual(len(np_["balsa"]), 3)
        self.assertGreater(np_["suelo_pieza_gcode_mm"], 0.5)
        self.assertEqual(pu["voladizo-con-balsa"]["capas"]["z_primera"], 0.2)
        aleta = pu["voladizo-con-aleta-soporte-y-balsa"]["comprobaciones"]["paredes"]
        self.assertEqual(aleta["veredicto"], "falla")
        self.assertTrue(all(h["detalle"].get("grosor_cad_mm", 0.09) < 0.2 for h in aleta["hallazgos"]))

    def test_el_voladizo_sin_soportes_dice_el_aviso_de_bambu_studio(self):
        rec = self.r["voladizo-sin-soportes"]["rec"]
        self.assertIn("has floating cantilever", rec["mensaje"])
        self.assertEqual(rec["que_si_funcionaria"], C.DECLARADOS["aviso_del_laminador"]["que_si_funcionaria"])

    def test_el_bloque_hundido_dice_su_punto_mas_bajo(self):
        rec = self.r["bloque-hundido"]["rec"]
        self.assertIn("the lowest point is at z = −2.00 mm", rec["mensaje"])

    def test_otro_fichero_de_aceptados_es_otra_entrada_y_su_aceptado_vale_contra_el_laminado_nuevo(self):
        otro = POR_CASO["aceptados-cambian-el-id"]["espera"]["id_distinto_de"]
        con, sin = self.r["aceptados-cambian-el-id"], self.r[otro]
        self.assertNotEqual(con["trabajo"]["id_trabajo"], sin["trabajo"]["id_trabajo"])
        self.assertEqual([e["papel"] for e in con["trabajo"]["entradas"]], ["pieza", "proyecto", "aceptados"])
        pu = con["rec"]["datos"]["puerta"]
        self.assertEqual((pu["n_aceptados"], pu["n_caducados"]), (1, 0), pu)

    def test_la_misma_peticion_otra_vez_es_el_mismo_id_y_da_el_mismo_codigo(self):
        caso = POR_CASO["misma-peticion-mismo-recibo"]
        otra = self.correr_caso(caso, "misma-peticion-otra-vez")
        una = self.r[caso["id"]]
        self.assertEqual(otra["trabajo"]["id_trabajo"], una["trabajo"]["id_trabajo"])
        self.assertEqual((otra["rec"]["veredicto"], otra["rec"]["codigo"]),
                         (una["rec"]["veredicto"], una["rec"]["codigo"]))

    def test_el_neutro_cortado_a_medias_tambien_es_proyecto_invalido(self):
        # ficheros_de_casos corta el 3MF mínimo; cortar el neutro da el mismo código
        from test_parts import proyecto_truncado

        caso = POR_CASO["proyecto-truncado"]
        lanzar = self.t / "truncado-del-neutro" / "lanzar"
        shutil.copytree(self.comun, lanzar)
        proyecto_truncado.generar(lanzar / "proyectos", origen=self.neutro)
        self.assertNotEqual((lanzar / "proyectos" / "truncado.3mf").read_bytes(),
                            (self.comun / "proyectos" / "truncado.3mf").read_bytes())
        entradas, parametros = montar_caso(caso, lanzar)
        rec = self.correr("truncado-del-neutro", entradas, parametros, lanzar)["rec"]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "proyecto_invalido"), rec["mensaje"])

    def test_bloque_sano_con_el_neutro_de_serie_es_listo_sin_ajustes_perdidos_ni_sin_causa(self):
        rec = self.r["misma-peticion-mismo-recibo"]["rec"]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("pasa", "listo", True), rec["mensaje"])
        a = rec["datos"]["laminado"]["ajustes"]
        self.assertEqual((a["diferencias"], a["sin_causa"]), ({}, {}))
        self.assertEqual(a["explicadas_por_motivo"].get("la_ignora_la_linea_de_ordenes"), 1)

    def test_el_bloque_sano_en_step_da_lo_mismo_que_en_stl_y_lleva_su_malla(self):
        stl, step = (self.r[i] for i in ("bloque-sano-listo", "bloque-sano-en-step"))
        lam = {k: x["rec"]["datos"]["laminado"] for k, x in (("stl", stl), ("step", step))}
        print(f"\n[tabla] bloque_sano: STL {lam['stl']['gramos_pieza']} g {stl['segundos']} s, STEP "
              f"{lam['step']['gramos_pieza']} g {step['segundos']} s", file=sys.stderr)
        self.assertEqual((step["rec"]["veredicto"], step["rec"]["codigo"], step["rec"]["mensaje"]),
                         (stl["rec"]["veredicto"], stl["rec"]["codigo"], stl["rec"]["mensaje"]))
        [m] = step["rec"]["datos"]["mallas"]
        self.assertEqual((m["pieza"], m["ruta"]), ("bloque_sano.step", "salida/malla/bloque_sano.stl"))
        self.assertTrue((step["salida"].parent / m["ruta"]).is_file())
        self.assertNotIn("mallas", stl["rec"]["datos"])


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
                ("resolucion", hueco_0_20.generar, {"resolution": "0.5"}),
                ("pata", bloque_sano.generar, {"elefant_foot_compensation": "3"}),
                ("contorno", bloque_sano.generar, {"xy_contour_compensation": "-2"})):
            lanzar = cls.t / nombre / "lanzar"
            lanzar.mkdir(parents=True)
            shutil.copyfile(cls.neutro, lanzar / PROYECTO)
            stls = [p.name for p in generar(lanzar)]
            cls.x[nombre] = cls.correr(f"{nombre}/trabajo", [*(("pieza", s) for s in stls), ("proyecto", PROYECTO)],
                                       {"cambios": cambios} if cambios else {}, lanzar)
            rec = cls.x[nombre]["rec"]
            print(f"\n[no se imprime] {nombre:<11} da {rec['veredicto']}/{rec['codigo']} — {rec['mensaje'][:200]}",
                  file=sys.stderr)

    def test_cada_recibo_cumple_el_contrato(self):
        for nombre, x in self.x.items():
            with self.subTest(nombre):
                self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["salida"]))

    def test_el_pasador_que_el_g_code_no_trae_es_falla_con_las_capas_que_faltan(self):
        rec = self.x["pasador"]["rec"]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "fallas_en_gcode", True))
        self.assertEqual(rec["datos"]["laminado"]["capas"], 20)
        self.assertIn("layers 21–35 (z 4–7 mm) are not in the G-code", rec["mensaje"])

    def test_un_voladizo_o_una_parte_en_el_aire_sin_soporte_que_bambu_studio_avisa_nunca_pasa(self):
        for nombre in ("voladizo", "flotando"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                                 ("no_evaluable", "aviso_del_laminador", False), rec["mensaje"])
                self.assertIn("has floating cantilever", rec["mensaje"])
                self.assertIn("(overhang or region in mid-air without support)", rec["mensaje"])

    def test_un_relieve_de_menos_de_media_capa_no_es_falla_y_el_alcance_lo_dice(self):
        rec = self.x["relieve"]["rec"]
        self.assertEqual(rec["veredicto"], "pasa", rec["mensaje"])
        self.assertIn("what the CAD extends above the last layer of the G-code (0.09 mm, less than half a layer): below "
                      "the resolution in z, it is not checked", rec["alcance"]["no_cubre"])

    def test_resolution_0_5_no_tira_como_ruido_el_hueco_de_0_20(self):
        rec = self.x["resolucion"]["rec"]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "fallas_en_gcode"), rec["mensaje"])
        u = rec["umbrales"]["ancho_hueco_ruido"]
        self.assertEqual((u["valor"], u["origen"]), (0.05, "decision_herramienta"))

    def test_una_compensacion_enorme_de_la_primera_capa_o_del_contorno_no_pasa(self):
        for nombre in ("pata", "contorno"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "fallas_en_gcode"), rec["mensaje"])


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
        cls.x = cls.correr("placa/trabajo", [("pieza", "placa_muchos_rasgos.stl"), ("proyecto", PROYECTO)], {}, lanzar)
        print(f"\n[placa] {cls.x['rec']['codigo']} en {cls.x['segundos']} s, recibo de "
              f"{len(json.dumps(cls.x['rec'], ensure_ascii=False).encode())} bytes", file=sys.stderr)

    def test_el_recibo_de_la_placa_cumple_el_contrato_y_cabe_en_1_mib_con_el_resumen_de_la_puerta(self):
        rec = self.x["rec"]
        self.assertEqual([], C.errores_de_contrato(rec, self.x["trabajo"], self.x["salida"]))
        self.assertLess(len(json.dumps(rec, ensure_ascii=False).encode()), 1 << 20)
        self.assertLess(len(json.dumps(rec["datos"]["puerta"], ensure_ascii=False, separators=(",", ":"))), 8000)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "fallas_en_gcode"))
        self.assertTrue((self.x["salida"].parent / rec["datos"]["puerta"]["recibo"]).is_file())


if __name__ == "__main__":
    unittest.main()
