"""El análisis sobre G-code de verdad: cada clase lamina en el momento sus probetas con el proyecto neutro (perfiles de
serie del AppImage) y los ajustes geométricos fijados en `_comun.FIJOS`. Solo corren con BAMBU_APPIMAGE.

El laminado no es determinista en unas pocas líneas de movimiento (INFORME del proyecto neutro, §6): se afirman hechos
geométricos (qué capas, qué pieza, qué estado, anchos con margen), no cifras exactas del G-code."""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

from talos_trabajadores.gcode_fino import analizar, texto
from talos_trabajadores.gcode_fino import mutaciones as MU

from . import _comun as C
from ._comun import capas_con, de


def correr_x(base: Path, destino: Path, capas: set, dx: float) -> Path:
    """Capa corrida: suma dx a toda X de los movimientos (G0–G3) de esas capas."""
    def cambio(g):
        out, capa = [], 0
        for ln in g.split("\n"):
            if ln.startswith("; CHANGE_LAYER"):
                capa += 1
            if capa in capas and ln[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
                cod, _, com = ln.partition(";")
                cod = re.sub(r"(?<=\s)X(-?[\d.]+)", lambda m: f"X{float(m.group(1)) + dx:.3f}", cod)
                ln = cod + (";" + com if com else "")
            out.append(ln)
        return "\n".join(out)
    return MU.cambiar_gcode(base, destino, cambio)


def desplazamiento(lam: dict, stl: Path, parte: str | None = None) -> list:
    """STL → cama de la parte `parte` del 3MF (por defecto, la primera con la que casa el STL)."""
    r = analizar(lam["3mf"], [stl], solo_colocar=True, solo_stl=True)
    e = r["inputs"]["stl"][0]
    if parte is None:
        return e["offset_to_bed"]
    import trimesh
    lo = trimesh.load_mesh(str(stl)).bounds[0]
    p = next(p for p in r["inputs"]["parts"] if p.get("part_3mf") == parte)
    return [round(float(a - b), 4) for a, b in zip(p["bed_box"][0], lo)]


@C.requiere_bambu
@C.requiere_corte
class Trio(C.ConLaminado):
    """cubo_20 + pared_1_0 + hueco_0_20 como partes de un objeto (20 capas de 0,2)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("cubo_20", "pared_1_0", "hueco_0_20"))
        cls.stl = {Path(s).stem: s for s in cls.lam["stl"]}
        cls.res = analizar(cls.lam["3mf"], cls.lam["stl"], base=cls.lam["folder"])

    def mutado(self, nombre: str, cambio) -> Path:
        return MU.cambiar_gcode(self.lam["3mf"], self.lam["folder"] / f"{nombre}.3mf", cambio)

    def test_el_recibo_lleva_version_hashes_ajustes_y_hallazgos_completos(self):
        r = self.res
        self.assertEqual(r["comes_from"], "gcode_fino 2.5.0")
        self.assertIs(r["gcode"]["md5_matches"], True)
        self.assertEqual(r["settings_read"]["line_width"], "0.42")
        self.assertEqual(r["layers"]["total"], 20)
        for k, c in r["checks"].items():
            self.assertIn(c["verdict"], ("passes", "fails"))
            self.assertEqual(c["n_findings"], len(c["findings"]))
            self.assertEqual(c["layers_inspected"], 20)
            for h in c["findings"]:
                self.assertTrue(set(h) >= {"rule", "threshold", "measured", "unit", "layer", "z", "xy", "part",
                                           "line_type", "detail"}, h)
        self.assertTrue(all(len(s["sha256"]) == 64 for s in r["inputs"]["stl"]))
        self.assertEqual(C.rutas_absolutas(r, (str(self.tmp), str(Path.home()))), [])

    def test_avisa_de_la_pared_de_1_0_en_todas_sus_capas_y_del_hueco_de_0_20_abierto(self):
        r = self.res
        self.assertEqual(r["code"], 1, r["message"])
        self.assertEqual(capas_con(r, "walls", "pared_1_0"), set(range(1, 21)))
        self.assertFalse(de(r, "walls", "cubo_20"))
        hs = de(r, "gaps", "hueco_0_20")
        self.assertEqual({h["layer"] for h in hs}, set(range(1, 16)))
        self.assertTrue(all(h["detail"]["status"] == "open" and h["measured"] == 0 for h in hs), hs[0])
        self.assertTrue(all(abs(h["detail"]["gap_width_mm"] - 0.2) < 0.005 for h in hs))

    def test_la_pared_de_1_0_dice_cordones_y_grosor(self):
        h = de(self.res, "walls", "pared_1_0")[5]
        self.assertEqual((h["threshold"], h["unit"]), (3, "beads"))
        self.assertLess(h["measured"], 3)
        self.assertAlmostEqual(h["detail"]["cad_thickness_mm"], 1.0, delta=0.05)
        self.assertTrue(-10 <= h["xy"][0] <= 10 and 15 <= h["xy"][1] <= 16, h["xy"])

    def test_sin_mutar_no_da_sobra_ni_detalle_ni_detalle_z(self):
        for k in ("excess", "detail", "detail_z"):
            self.assertEqual(self.res["checks"][k]["verdict"], "passes", self.res["checks"][k])

    def test_el_cubo_solo_pasa_y_en_el_trio_con_solo_stl_pasa_pero_parcial(self):
        cubo = self.laminar(("cubo_20",))
        r = analizar(cubo["3mf"], cubo["stl"])
        self.assertEqual((r["code"], r["complete"]), (0, True), r["message"])
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]], solo_stl=True)
        self.assertEqual((r["code"], r["complete"]), (0, False), r["message"])
        self.assertIn("PARTIAL: pieces not checked: pared_1_0, hueco_0_20", r["message"])
        self.assertIn("PARTIAL: pieces not checked", texto(r))

    def test_la_pieza_va_desplazada_del_stl_a_la_cama_y_el_recibo_dice_cuanto(self):
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]], solo_colocar=True)
        e = r["inputs"]["stl"][0]
        parte = next(p for p in r["inputs"]["parts"] if p["name"] == "cubo_20")
        esperado = [round(a - b, 4) for a, b in zip(parte["bed_box"][0], (-40.0, 0.0, 0.0))]
        self.assertEqual(e["offset_to_bed"], esperado)
        self.assertGreater(abs(esperado[0]) + abs(esperado[1]), 10)
        self.assertEqual(e["matched_by"], "vertices")

    def test_una_parte_sin_stl_se_mira_con_su_malla_y_sin_stl_se_miran_todas(self):
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]])
        partes = {p["name"]: p for p in r["inputs"]["parts"]}
        self.assertEqual(set(partes), {"cubo_20", "pared_1_0", "hueco_0_20"})
        self.assertTrue(partes["hueco_0_20"]["cad"].startswith("mesh from the 3MF"))
        self.assertTrue(partes["cubo_20"]["cad"].startswith("STL"))
        self.assertEqual((r["code"], r["complete"]), (1, True), r["message"])
        self.assertTrue(de(r, "walls", "pared_1_0") and de(r, "gaps", "hueco_0_20"))
        r = analizar(self.lam["3mf"], [])
        self.assertEqual({p["name"] for p in r["inputs"]["parts"]}, {"cubo_20", "pared_1_0", "hueco_0_20"})
        self.assertTrue(de(r, "walls", "pared_1_0"))
        self.assertEqual(analizar(self.lam["3mf"], [], solo_stl=True)["code"], 2)

    def test_capas_pedidas_es_parcial_y_solo_las_mira_a_ellas(self):
        r = analizar(self.lam["3mf"], self.lam["stl"], capas=(5, 7))
        self.assertFalse(r["complete"])
        self.assertEqual(r["layers"]["inspected"], [5, 6, 7])
        self.assertTrue(all(5 <= h["layer"] <= 7 for c in r["checks"].values() for h in c["findings"]))

    def test_cordones_borrados_en_un_circulo_del_contorno_salen_en_detalle_en_esas_capas(self):
        d = desplazamiento(self.lam, self.stl["cubo_20"])
        m = MU.borrar_circulo(self.lam["3mf"], self.lam["folder"] / "circulo.3mf", centro=(-40.0, 10.0), radio=1.5,
                              capas=range(8, 13), desplaza=d)
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["code"], 1)
        hs = [h for h in de(r, "detail", "cubo_20") if abs(h["xy"][0] + 40) < 2 and abs(h["xy"][1] - 10) < 2]
        self.assertEqual({h["layer"] for h in hs}, set(range(8, 13)), [(h["layer"], h["xy"]) for h in hs])

    def test_un_cordon_que_cruza_el_hueco_en_una_capa_lo_suelda_solo_en_esa(self):
        d = desplazamiento(self.lam, self.stl["cubo_20"])
        m = MU.soldar(self.lam["3mf"], self.lam["folder"] / "soldado.3mf", 6, (0.1, 1.0), (0.1, 4.0), ancho=0.45,
                      desplaza=d)
        hs = {h["layer"]: h for h in de(analizar(m, self.lam["stl"]), "gaps", "hueco_0_20")}
        self.assertGreater(hs[6]["measured"], 2.5)
        self.assertNotEqual(hs[6]["detail"]["status"], "open")
        self.assertTrue(all(h["measured"] == 0 for c, h in hs.items() if c != 6))

    def test_un_ancho_bajado_a_0_05_en_una_capa_sale_en_anchos(self):
        m = MU.bajar_ancho(self.lam["3mf"], self.lam["folder"] / "ancho.3mf", 10, 0.05)
        r = analizar(m, [self.stl["cubo_20"]])
        hs = r["checks"]["widths"]["findings"]
        self.assertEqual(r["code"], 1)
        self.assertTrue(any(h["layer"] == 10 and h["measured"] == 0.05 for h in hs), hs[:3])

    def test_una_capa_corrida_0_15_o_0_19_sale_en_detalle_por_un_lado_y_en_sobra_por_el_otro(self):
        for dx in (0.15, 0.19):
            with self.subTest(dx=dx):
                m = correr_x(self.lam["3mf"], self.lam["folder"] / f"corrida_{dx}.3mf", set(range(8, 13)), dx)
                r = analizar(m, self.lam["stl"])
                det = [h for h in de(r, "detail", "cubo_20") if h["detail"]["area_mm2"] > 0.5]
                sob = [h for h in de(r, "excess", "cubo_20") if h["detail"]["area_mm2"] > 0.5]
                self.assertEqual({h["layer"] for h in det}, set(range(8, 13)))
                self.assertEqual({h["layer"] for h in sob}, set(range(8, 13)))
                self.assertTrue(all(h["measured"] >= 0.14 for h in det + sob), [h["measured"] for h in det + sob])
                self.assertLess(min(h["xy"][0] for h in det), min(h["xy"][0] for h in sob))
        u = r["thresholds"]
        self.assertEqual(u["effective_detail_tolerance"]["value"], 0.1)
        self.assertEqual(u["excess_tolerance"]["value"], 0.1)
        self.assertIn("xy_contour_compensation", u["excess_tolerance"]["origin"])

    def test_sin_min_bead_width_en_la_cabecera_paredes_queda_sin_mirar_y_el_codigo_es_2(self):
        m = self.mutado("sin_min_bead", lambda g: re.sub(r"^; min_bead_width = .*\n", "", g, flags=re.M))
        r = analizar(m, self.lam["stl"])
        self.assertEqual(r["checks"]["walls"]["verdict"], "not_evaluated")
        self.assertEqual(r["code"], 2)
        self.assertIn("walls not checked", r["message"])

    def test_m82_tras_el_primer_cambio_de_capa_es_no_evaluable(self):
        m = self.mutado("m82", lambda g: g.replace("; CHANGE_LAYER\n", "; CHANGE_LAYER\nM82\n", 1))
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["code"], 2)
        self.assertIn("M82", r["message"])

    def test_una_feature_renombrada_o_sin_line_width_es_no_evaluable(self):
        m = self.mutado("feature", lambda g: g.replace("; FEATURE: Outer wall", "; FEATURE: Pared exterior"))
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["code"], 2)
        self.assertIn("Pared exterior", r["message"])
        m = self.mutado("sin_lw", lambda g: re.sub(r"^; LINE_WIDTH: .*\n", "", g, flags=re.M))
        self.assertEqual(analizar(m, [self.stl["cubo_20"]])["code"], 2)

    def test_3mf_truncado_proyecto_sin_g_code_stl_que_no_existe_y_stl_de_otra_pieza_dan_2(self):
        datos = self.lam["3mf"].read_bytes()
        corto = self.lam["folder"] / "truncado.3mf"
        corto.write_bytes(datos[: len(datos) * 6 // 10])
        self.assertEqual(analizar(corto, [self.stl["cubo_20"]])["code"], 2)
        r = analizar(self.neutro, [self.stl["cubo_20"]])
        self.assertEqual(r["code"], 2)
        self.assertIn("G-code", r["message"])
        self.assertEqual(analizar(self.lam["3mf"], [self.tmp / "no_existe.stl"])["code"], 2)
        import trimesh
        m = trimesh.load_mesh(str(self.stl["cubo_20"]))
        m.apply_scale(1.01)
        m.export(self.lam["folder"] / "cubo_20_escalado.stl")
        self.assertEqual(analizar(self.lam["3mf"], [self.lam["folder"] / "cubo_20_escalado.stl"])["code"], 2)

    def test_la_orden_deja_texto_y_json_y_sale_con_1(self):
        out = self.lam["folder"] / "orden"
        r = subprocess.run([sys.executable, "-m", "talos_trabajadores.gcode_fino", "--3mf", str(self.lam["3mf"]),
                            "--stl", str(self.stl["cubo_20"]), "--stl", str(self.stl["pared_1_0"]), "--output", str(out),
                            "--json"], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 1, r.stderr)
        j = json.loads((out / "fine_gcode.json").read_text(encoding="utf-8"))
        self.assertEqual(j["code"], 1)
        self.assertGreaterEqual((out / "fine_gcode.txt").read_text(encoding="utf-8").count("walls"), 1)

    def test_con_el_extruder_offset_de_serie_del_x1c_el_g_code_se_lleva_a_la_cama_y_el_cubo_pasa(self):
        """X1C de serie: extruder_offset 0x2, el G-code sale 2 mm más abajo en y; el análisis lo suma. Control: 0x0."""
        for cambios, valor in (({}, [0.0, 2.0]), ({"extruder_offset": "0x0"}, [0.0, 0.0])):
            with self.subTest(cambios=cambios):
                lam = self.laminar(("cubo_20",), cambios)
                r = analizar(lam["3mf"], lam["stl"])
                self.assertEqual(r["settings_read"]["slicer"], "BambuStudio 02.08.02.61")
                self.assertEqual(r["settings_read"]["extruder_offset"], cambios.get("extruder_offset", "0x2"))
                self.assertEqual(r["thresholds"]["extruder_offset"]["value"], valor)
                self.assertEqual(r["code"], 0, r["message"])


@C.requiere_bambu
@C.requiere_corte
class ExtrusorDeSerie(C.ConLaminado):
    """Proyecto neutro de cada impresora sin forzar nada (ni FIJOS): X1C y P1S traen extruder_offset 0x2 (el G-code
    sale 2 mm más abajo en y que la malla del 3MF) y el A1, 0x0. Con 0x0 forzado en X1C y P1S, los mismos hallazgos."""
    IMPRESORAS = {"x1c": "Bambu Lab X1 Carbon 0.4 nozzle", "p1s": "Bambu Lab P1S 0.4 nozzle",
                  "a1": "Bambu Lab A1 0.4 nozzle"}
    DE_SERIE = {"x1c": "0x2", "p1s": "0x2", "a1": "0x0"}
    CASOS = {"cubo_20": ("cubo_20",), "pared_1_0": ("pared_1_0",), "trio": ("cubo_20", "pared_1_0", "hueco_0_20")}
    ESPERADO = {"cubo_20": {}, "pared_1_0": {"walls": 20}, "trio": {"walls": 20, "gaps": 15}}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from test_parts import proyecto_neutro
        cls.neutros = {"x1c": cls.neutro}
        for k in ("p1s", "a1"):
            cls.neutros[k] = cls.tmp / f"neutro_{k}.3mf"
            proyecto_neutro.generar(C.appimage(), cls.neutros[k], impresora=cls.IMPRESORAS[k],
                                    trabajo=str(cls.tmp / f"trabajo_neutro_{k}"))
        cls.res = {}
        for k, neutro in cls.neutros.items():
            for caso, probetas in cls.CASOS.items():
                for cambios in ({}, {"extruder_offset": "0x0"}) if k != "a1" else ({},):
                    lam = cls.laminar(probetas, cambios, proyecto=neutro, fijos=False)
                    cls.res[k, caso, bool(cambios)] = analizar(lam["3mf"], lam["stl"])

    def test_sin_forzar_nada_el_cubo_pasa_y_la_pared_y_el_trio_dan_sus_hallazgos_en_las_tres_impresoras(self):
        for k in self.neutros:
            for caso, esperado in self.ESPERADO.items():
                with self.subTest(impresora=k, caso=caso):
                    r = self.res[k, caso, False]
                    self.assertTrue(self.IMPRESORAS[k].startswith(r["settings_read"]["printer_model"]))
                    self.assertEqual(r["settings_read"]["extruder_offset"], self.DE_SERIE[k])
                    u = r["thresholds"]["extruder_offset"]
                    self.assertEqual(u["value"], [0.0, 2.0] if self.DE_SERIE[k] == "0x2" else [0.0, 0.0])
                    self.assertTrue(u["origin"].startswith("header extruder_offset"), u["origin"])
                    self.assertEqual(r["code"], 1 if esperado else 0, r["message"])
                    self.assertEqual({c: v["n_findings"] for c, v in r["checks"].items()},
                                     {c: esperado.get(c, 0) for c in r["checks"]})

    def test_con_el_offset_de_serie_y_con_0x0_forzado_salen_los_mismos_hallazgos_en_el_mismo_sitio(self):
        """Mismos veredictos, cuántos por comprobación y sitio en el CAD (xy, z_cad) a 1e-3 mm; bed_xy_point también,
        porque el análisis ya da la cama del 3MF, no la del G-code."""
        for k in ("x1c", "p1s"):
            for caso in self.CASOS:
                with self.subTest(impresora=k, caso=caso):
                    a, b = self.res[k, caso, False], self.res[k, caso, True]
                    self.assertEqual(b["thresholds"]["extruder_offset"]["value"], [0.0, 0.0])
                    for c in a["checks"]:
                        ca, cb = a["checks"][c], b["checks"][c]
                        self.assertEqual((ca["verdict"], ca["n_findings"]), (cb["verdict"], cb["n_findings"]), c)
                        sitio = lambda h: (h["layer"], h["part"], *h["xy"], h["z_cad"], *h["bed_xy_point"])  # noqa: E731
                        for ha, hb in zip(sorted(map(sitio, ca["findings"])), sorted(map(sitio, cb["findings"]))):
                            self.assertEqual(ha[:2], hb[:2])
                            self.assertTrue(all(abs(x - y) <= 1e-3 for x, y in zip(ha[2:], hb[2:])), (c, ha, hb))


@C.requiere_bambu
@C.requiere_corte
class BancoRasgos(C.ConLaminado):
    VARIANTES = {"clasico": {}, "arachne_pie0": C.ARACHNE_PIE0}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.res = {}
        for v, cambios in cls.VARIANTES.items():
            lam = cls.laminar(("banco_rasgos",), cambios)
            cls.res[v] = analizar(lam["3mf"], lam["stl"])

    def test_las_paredes_de_0_6_y_1_0_avisan_en_todas_sus_capas_y_la_de_2_0_no(self):
        for v, r in self.res.items():
            with self.subTest(variante=v):
                self.assertEqual(capas_con(r, "walls", "pared_1_0"), set(range(1, 26)))
                self.assertEqual(capas_con(r, "walls", "pared_0_6"), set(range(1, 26)))
                self.assertTrue(all(h["layer"] == 1 and h["detail"]["complete_perimeters"] == 2 and
                                    h["detail"]["infills"] >= 1 for h in de(r, "walls", "pared_2_0")))

    def test_con_relleno_cuenta_la_pared_de_2_0_tampoco_avisa(self):
        lam = self.laminar(("banco_rasgos",))
        r = analizar(lam["3mf"], lam["stl"], relleno_cuenta=True)
        self.assertIs(r["thresholds"]["infill_counts"]["value"], True)
        self.assertFalse(de(r, "walls", "pared_2_0"))

    def test_los_huecos_de_0_1_y_0_2_salen_abiertos_en_todas_sus_capas_y_el_de_0_6_no_es_hallazgo(self):
        for v, r in self.res.items():
            for n, w in (("hueco_0_1", 0.1), ("hueco_0_2", 0.2)):
                with self.subTest(variante=v, hueco=n):
                    hs = de(r, "gaps", n)
                    self.assertEqual({h["layer"] for h in hs}, set(range(1, 16)))
                    self.assertTrue(all(h["detail"]["status"] == "open" and h["measured"] == 0 for h in hs))
                    self.assertTrue(all(abs(h["detail"]["gap_width_mm"] - w) < 0.03 for h in hs))
            self.assertFalse(de(r, "gaps", "hueco_0_6"))

    def test_el_pasador_de_0_3_sale_en_detalle_y_el_de_1_2_no(self):
        self.assertEqual(capas_con(self.res["clasico"], "detail", "pasador_0_3"), set(range(6, 21)))
        self.assertGreaterEqual(len(capas_con(self.res["arachne_pie0"], "detail", "pasador_0_3")), 9)
        for v, r in self.res.items():
            self.assertFalse(de(r, "detail", "pasador_1_2"), v)

    def test_sin_falsos_positivos_de_detalle_en_paredes_huecos_puente_y_voladizo(self):
        for v, r in self.res.items():
            for n in ("pared_2_0", "hueco_0_1", "hueco_0_2", "hueco_0_6", "puente_20", "voladizo_10"):
                with self.subTest(variante=v, pieza=n):
                    self.assertFalse(de(r, "detail", n))

    def test_del_cono_solo_puede_salir_la_punta(self):
        for v, r in self.res.items():
            self.assertTrue(all(h["layer"] <= 2 for h in de(r, "detail", "cono_30")), (v, de(r, "detail", "cono_30")))

    def test_la_punta_de_la_cuna_queda_sin_extruir_en_todas_sus_capas(self):
        for v, r in self.res.items():
            with self.subTest(variante=v):
                hs = de(r, "detail", "cuna")
                self.assertEqual({h["layer"] for h in hs}, set(range(1, 16)))
                self.assertTrue(all(36 <= h["xy"][0] <= 40 and abs(h["xy"][1] - 21) < 0.5 for h in hs))
                self.assertTrue(all(h["measured"] is not None and h["measured"] > 0.1 for h in hs))

    def test_en_la_punta_de_la_cuna_salen_lineas_de_menos_de_media_boquilla_con_su_tipo(self):
        hs = de(self.res["clasico"], "widths", "cuna")
        self.assertEqual({h["layer"] for h in hs}, set(range(1, 16)))
        self.assertTrue(all(h["line_type"] == "Gap infill" and h["measured"] < 0.15 for h in hs), hs[:2])

    def test_la_muesca_de_0_01_por_0_1_es_ruido_y_se_cuenta_aparte(self):
        for v, r in self.res.items():
            with self.subTest(variante=v):
                u, c = r["thresholds"], r["checks"]["gaps"]
                self.assertAlmostEqual(u["noise_gap_width"]["value"], 0.024)
                self.assertIn("resolution", u["noise_gap_width"]["origin"])
                self.assertAlmostEqual(u["noise_gap_length"]["value"], 0.12)
                self.assertGreaterEqual(c["discarded_as_noise"], 15)
                self.assertLess(c["discarded_max_width_mm"], 0.024)
                self.assertLess(c["discarded_max_length_mm"], 0.12)
                self.assertFalse(de(r, "gaps", "muesca_ruido"))
                self.assertFalse([h for h in c["findings"] if h["detail"]["max_width_mm"] < 0.024
                                  and h["detail"]["centerline_length_mm"] < 0.12])
                self.assertTrue(any(h["detail"]["gap_width_mm"] < 0.15 for h in c["findings"]))
        self.assertIn("discarded as tessellation noise", texto(self.res["clasico"]))


@C.requiere_bambu
@C.requiere_corte
class BancoHuecos(C.ConLaminado):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("banco_huecos",))
        cls.stl = {Path(s).stem: s for s in cls.lam["stl"]}
        cls.res = analizar(cls.lam["3mf"], cls.lam["stl"])
        cls.d = desplazamiento(cls.lam, cls.stl["ranuras"])

    def por_capa(self, r, pieza):
        out = {}
        for h in de(r, "gaps", pieza):
            out.setdefault(h["layer"], []).append(h)
        return out

    def soldar(self, nombre, capas, tramos):
        actual = self.lam["3mf"]
        for i, capa in enumerate(capas):
            for j, (a, b) in enumerate(tramos):
                actual = MU.soldar(actual, self.lam["folder"] / f"{nombre}_{i}_{j}.3mf", capa, a, b, ancho=0.45,
                                   desplaza=self.d)
        return actual

    def test_las_tres_ranuras_someras_salen_abiertas_y_soldadas_a_mano_salen_soldadas(self):
        xs = (22.0, 25.0, 28.0)
        sold = self.soldar("someras", range(1, 15), [((x - 0.4, 0.12), (x + 0.4, 0.12)) for x in xs])
        abierto, soldado = self.por_capa(self.res, "ranuras_someras"), self.por_capa(analizar(sold, self.lam["stl"]),
                                                                                      "ranuras_someras")
        for c in range(1, 15):
            for x in xs:
                with self.subTest(capa=c, x=x):
                    a = [h for h in abierto.get(c, []) if abs(h["xy"][0] - x) < 0.3]
                    s = [h for h in soldado.get(c, []) if abs(h["xy"][0] - x) < 0.3]
                    self.assertEqual([h["detail"]["status"] for h in a], ["open"])
                    self.assertEqual([h["detail"]["status"] for h in s], ["fused"])
                    self.assertGreater(s[0]["measured"], 0)
            self.assertEqual((len(abierto[c]), len(soldado[c])), (3, 3))

    def test_las_seis_ranuras_salen_en_cada_capa_con_su_ancho_y_soldadas_en_la_capa_9(self):
        xs = [1.5 + 2.5 * k for k in range(6)]
        por = self.por_capa(self.res, "ranuras")
        for c in range(1, 16):
            self.assertEqual(len(por.get(c, [])), 6, c)
            self.assertTrue(all(len([h for h in por[c] if abs(h["xy"][0] - x) < 0.3]) == 1 for x in xs), c)
        for k, w in enumerate((0.30, 0.30, 0.30, 0.20, 0.35, 0.30)):
            anchos = [h["detail"]["gap_width_mm"] for hs in por.values() for h in hs if abs(h["xy"][0] - xs[k]) < 0.5]
            self.assertTrue(all(abs(a - w) < 0.03 for a in anchos), (k, w, anchos[:3]))
        sold = self.soldar("seis", [9], [((x - 0.4, 0.12), (x + 0.4, 0.12)) for x in xs])
        s = self.por_capa(analizar(sold, self.lam["stl"], capas=(9, 9)), "ranuras")[9]
        est = {k: [h["detail"]["status"] for h in s if abs(h["xy"][0] - x) < 0.5] for k, x in enumerate(xs)}
        for k in (0, 1, 3, 4):
            self.assertEqual(est[k], ["fused"], est)
        for k in (2, 5):
            self.assertTrue(est[k] and est[k][0] != "open", est)

    def test_las_rendijas_de_0_20_y_0_15_en_pared_fina_salen_en_cada_capa(self):
        por = self.por_capa(self.res, "anillos_partidos")
        for c in range(1, 16):
            cerca = {x: [h for h in por.get(c, []) if math.dist(h["xy"], (x, 0.75)) < 0.5] for x in (38.0, 47.0)}
            self.assertTrue(all(cerca.values()), (c, por.get(c)))
            self.assertAlmostEqual(cerca[38.0][0]["detail"]["gap_width_mm"], 0.2, delta=0.03)
            self.assertAlmostEqual(cerca[47.0][0]["detail"]["gap_width_mm"], 0.15, delta=0.03)

    def test_agujeros_compactos_tapados_salen_soldados_y_el_ranurado_sin_tapar_abierto(self):
        sold = self.soldar("holes", [6], [((x - 0.5, 15.0), (x + 0.5, 15.0)) for x in (2.0, 4.5, 7.0, 9.5)])
        hs = de(analizar(sold, self.lam["stl"], capas=(6, 6)), "gaps", "holes")
        for x, w in ((2.0, 0.2), (4.5, 0.3), (7.0, 0.35), (9.5, 0.3)):
            with self.subTest(x=x):
                h = [h for h in hs if math.dist(h["xy"], (x, 15.0)) < 0.3]
                self.assertEqual([q["detail"]["status"] for q in h], ["fused"])
                self.assertAlmostEqual(h[0]["measured"], w, delta=0.05)
                self.assertAlmostEqual(h[0]["detail"]["gap_width_mm"], w, delta=0.03)
        rn = [h for h in hs if math.dist(h["xy"], (12.0, 15.0)) < 1.1]
        self.assertEqual(len(rn), 1)
        self.assertEqual(rn[0]["detail"]["status"], "open")
        self.assertGreater(rn[0]["detail"]["centerline_length_mm"], 1.5)
        sin = de(analizar(self.lam["3mf"], self.lam["stl"], capas=(6, 6)), "gaps", "holes")
        self.assertTrue(sin and all(h["detail"]["status"] == "open" for h in sin))

    def test_una_holgura_larga_de_0_02_es_hueco_soldado_y_no_ruido(self):
        hs = de(self.res, "gaps", "clearance")
        self.assertEqual({h["layer"] for h in hs}, set(range(1, 7)))
        self.assertTrue(all(h["detail"]["centerline_length_mm"] > 4.5 and h["detail"]["status"] != "open"
                            for h in hs), hs[:2])
        self.assertIn("discarded as tessellation noise", texto(self.res))

    def test_el_recibo_de_un_hueco_soldado_en_parte_cae_sobre_lo_soldado(self):
        sold = self.soldar("axis", [9], [((46.0, 15.0), (46.8, 15.0))])
        hs = [h for h in de(analizar(sold, self.lam["stl"], capas=(9, 9)), "gaps", "eje_casquillo")
              if h["detail"]["status"] != "open"]
        self.assertEqual(len(hs), 1, hs)
        self.assertLess(math.dist(hs[0]["xy"], (46.4, 15.0)), 0.5, hs[0]["xy"])


@C.requiere_bambu
@C.requiere_corte
class BancoParedes(C.ConLaminado):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("banco_paredes",))
        cls.res = analizar(cls.lam["3mf"], cls.lam["stl"])

    def cerca(self, r, xy, dist):
        return [h for h in de(r, "walls", "pasadores") if math.dist(h["xy"], xy) < dist]

    def test_pasadores_nervios_y_pestana_de_un_lazo_salen_en_paredes_en_todas_sus_capas(self):
        sitios = {"pasador 0,8": (2, 2), "pasador 1,0": (5, 2), "pasador 1,2": (8, 2), "nervio 0,8 × 0,9": (11, 2),
                  "pestaña 1,2 × 0,9": (3, 5.45), "nervio 0,8 × 3": (8, 6)}
        for n, xy in sitios.items():
            with self.subTest(n):
                hs = self.cerca(self.res, xy, 1.6 if n == "nervio 0,8 × 3" else 0.6)
                self.assertGreaterEqual(len({h["layer"] for h in hs} & set(range(6, 21))), 13)
                self.assertTrue(all(h["measured"] < 3 for h in hs))
        h = self.cerca(self.res, (8, 2), 0.6)[0]
        self.assertEqual(h["detail"]["shape"], "feature")
        self.assertLessEqual(h["detail"]["complete_perimeters"], 2)

    def test_un_relleno_de_hueco_no_cuenta_como_cordon_salvo_con_relleno_cuenta(self):
        r = self.res
        self.assertIs(r["thresholds"]["infill_counts"]["value"], False)
        for y in (4.6, 8.625):
            with self.subTest(y=y):
                hs = [h for h in de(r, "walls", "paredes_1_2") if abs(h["xy"][1] - y) < 0.3]
                self.assertGreaterEqual({h["layer"] for h in hs}, set(range(2, 15)))
                d = hs[5]["detail"]
                self.assertEqual((d["complete_perimeters"], d["infills"] >= 1), (2, True), d)
                self.assertGreaterEqual(len(d["widths_mm"]), 3)
                self.assertTrue(any(0.35 < a < 0.5 for a in d["widths_mm"]), d)
        r2 = analizar(self.lam["3mf"], self.lam["stl"], relleno_cuenta=True)
        for y in (4.6, 8.625):
            self.assertFalse([h for h in de(r2, "walls", "paredes_1_2") if abs(h["xy"][1] - y) < 0.3
                              and h["layer"] > 1], y)

    def test_las_aletas_mas_finas_que_la_capa_salen_en_detalle_z_y_la_de_control_no(self):
        r = self.res
        self.assertEqual(r["code"], 1)
        hs = de(r, "detail_z", "aletas")
        en = [h for h in hs if 52 <= h["xy"][0] <= 54 and 0 <= h["xy"][1] <= 8]
        self.assertEqual({h["layer"] for h in en}, {6, 11})
        self.assertFalse([h for h in hs if 40 <= h["xy"][0] <= 42])
        self.assertTrue(all(h["detail"]["area_mm2"] > 1 and h["detail"]["cut"] in ("bottom", "top") for h in en))


@C.requiere_bambu
@C.requiere_corte
class OtraVersion(C.ConLaminado):
    def stl(self, version):
        d = self.tmp / f"v_{version}"
        d.mkdir(exist_ok=True)
        from test_parts import otra_version
        return otra_version.generar(d, version=version)[0]

    def test_un_stl_de_otra_version_con_la_misma_caja_no_casa_y_el_de_la_laminada_si(self):
        lam = self.laminar((("otra_version", {"version": "rendija_0_1"}),))
        r = analizar(lam["3mf"], [self.stl("rendija_0_5")])
        self.assertEqual(r["code"], 2)
        self.assertIn("is not the sliced version", r["message"])
        self.assertRegex(r["message"], r"0[.,]2\d* mm")
        self.assertEqual(analizar(lam["3mf"], [self.stl("sin_rendija")])["code"], 2)
        bueno = analizar(lam["3mf"], lam["stl"])
        self.assertEqual(bueno["code"], 1, bueno["message"])
        self.assertEqual(bueno["inputs"]["stl"][0]["matched_by"], "vertices")

    def test_una_ranura_interior_de_otra_version_no_casa_por_volumen_y_en_poco_tiempo(self):
        lam = self.laminar((("otra_version", {"version": "ranura_0_1"}),))
        t0 = time.time()
        r = analizar(lam["3mf"], [self.stl("ranura_0_5")])
        self.assertLess(time.time() - t0, 20)
        self.assertEqual(r["code"], 2)
        self.assertIn("is not the sliced version", r["message"])
        self.assertIn("; volume ", r["message"])
        self.assertEqual(analizar(lam["3mf"], lam["stl"])["code"], 1)


@C.requiere_bambu
@C.requiere_corte
class CopiasIguales(C.ConLaminado):
    def test_con_el_stl_de_cualquiera_se_miran_las_dos_y_el_defecto_sale_en_su_copia(self):
        lam = self.laminar(("copias_iguales",))
        stl = {Path(s).stem: s for s in lam["stl"]}
        d = desplazamiento(lam, stl["copia_1"], parte="copia_1")
        m = MU.borrar_circulo(lam["3mf"], lam["folder"] / "sin_pared.3mf", centro=(5.0, 0.0), radio=1.0,
                              capas=range(5, 9), desplaza=d)
        for nombre in ("copia_1", "copia_2"):
            with self.subTest(stl=nombre):
                r = analizar(m, [stl[nombre]], solo_stl=True)
                self.assertEqual((r["complete"], r["code"]), (True, 1), r["message"])
                self.assertEqual(sorted(r["inputs"]["stl"][0]["parts_3mf"]), ["copia_1", "copia_2"])
                hs = r["checks"]["detail"]["findings"]
                self.assertGreaterEqual({h["layer"] for h in hs if h["part_3mf"] == "copia_1"}, {5, 6, 7, 8})
                self.assertFalse([h for h in hs if h["part_3mf"] == "copia_2"])


if __name__ == "__main__":
    unittest.main()
