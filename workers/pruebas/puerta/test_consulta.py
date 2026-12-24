"""Consulta de un recibo guardado sin recalcular: filtros, paginación sin repetir ni saltar, tope de 8000 caracteres,
ids que no existen, zonas, vistas con un campo por magnitud y cobertura; un recibo de otra versión no se lee."""

from __future__ import annotations

import json
import time

from talos_trabajadores import puerta as PU
from talos_trabajadores.gcode_fino import analizar

from . import _comun as C
from .test_resumen import grande


@C.requiere_corte
class Consulta(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.r = grande()
        self.rec = self.guardado(self.r)

    def q(self, *args) -> tuple:
        rc, out = C.orden("query", self.rec, "--base", self.t, *args)
        return rc, out

    def test_consultar_filtra_por_tipo_capa_nivel_grupo_y_familia(self):
        t0 = time.time()
        rc, out = self.q("--type", "gaps", "--json")
        dt = time.time() - t0
        j = json.loads(out)
        n_huecos = self.r["checks"]["gaps"]["n_findings"]
        self.assertEqual((rc, j["total"]), (0, n_huecos))
        self.assertTrue(all(x["rule"] == "gaps" for x in j["rows"]))
        self.assertLess(dt, 10.0, dt)          # medido ~1 s (leer el recibo de ~10 MB); ~10×
        j = json.loads(self.q("--layers", "2-3", "--type", "walls", "--json")[1])
        self.assertTrue(j["total"] > 0 and all(2 <= x["layer"] <= 3 for x in j["rows"]))
        j = json.loads(self.q("--layer", "4", "--json")[1])
        self.assertTrue(all(x["layer"] == 4 for x in j["rows"]))
        j = json.loads(self.q("--level", "fails", "--json")[1])
        self.assertTrue(j["total"] > 0 and all(x["level"] == "fails" for x in j["rows"]))
        g, f = j["rows"][0]["group"], j["rows"][0]["family"]
        self.assertEqual({x["group"] for x in json.loads(self.q("--group", g, "--json")[1])["rows"]}, {g})
        self.assertEqual({x["family"] for x in json.loads(self.q("--family", f, "--json")[1])["rows"]}, {f})
        rc, out = self.q("--what", "families", "--level", "fails", "--json")
        self.assertEqual(rc, 0)
        self.assertTrue(all(x["level"] == "fails" for x in json.loads(out)["rows"]))

    def test_pagina_sin_repetir_ni_saltar_y_con_tope_de_8000_caracteres(self):
        n_par = self.r["checks"]["walls"]["n_findings"]
        p1 = json.loads(self.q("--type", "walls", "--limit", "20", "--json")[1])
        p2 = json.loads(self.q("--type", "walls", "--limit", "20", "--from", "20", "--json")[1])
        self.assertEqual((p1["total"], len(p1["rows"]), p1["next"], p2["from"]), (n_par, 20, 20, 20))
        self.assertFalse({json.dumps(x) for x in p1["rows"]} & {json.dumps(x) for x in p2["rows"]})
        rc, txt = self.q("--type", "walls", "--limit", "5")
        self.assertIn("--from 5", txt)
        self.assertLess(len(txt), 8000)
        rc, out = self.q("--limit", "100000", "--json")
        j = json.loads(out)
        total = sum(c["n_findings"] for c in self.r["checks"].values())
        self.assertLess(len(out), 8000)
        self.assertEqual((j["next"], j["total"]), (len(j["rows"]), total))
        self.assertIn("limit of 8000 characters", j["note"])

    def test_paginacion_rechaza_limite_0_y_desde_negativo(self):
        self.assertEqual(self.q("--limit", "0")[0], 2)
        self.assertEqual(self.q("--from", "-3", "--limit", "2")[0], 2)

    def test_consultar_un_id_que_no_existe_da_2(self):
        for o in ("--family", "--group", "--zone"):
            rc, txt = self.q(o, "F-hu-0000000000")
            self.assertEqual(rc, 2, txt)
            self.assertIn("is not in the receipt", txt)
            self.assertTrue(txt.startswith("error:") and len(txt.strip().splitlines()) == 1, txt)

    def test_consultar_zonas_y_lo_de_una_zona(self):
        rc, txt = self.q("--what", "zones", "--json")
        q = json.loads(txt)
        self.assertEqual((rc, q["total"]), (0, len(self.r["zones"])))
        self.assertLessEqual({"id", "bed_box", "repetition"}, set(q["rows"][0]))
        z = q["rows"][0]["id"]
        zona = next(x for x in self.r["zones"] if x["id"] == z)
        g = json.loads(self.q("--zone", z, "--what", "groups", "--limit", "1000", "--json")[1])
        self.assertEqual(g["total"], len(zona["groups"]))
        self.assertLessEqual({x["group"] for x in g["rows"]}, set(zona["groups"]))
        f = json.loads(self.q("--zone", z, "--what", "families", "--json")[1])["rows"]
        self.assertEqual({x["family"] for x in f}, set(zona["families"]))
        una = json.loads(self.q("--what", "zones", "--zone", z, "--json")[1])["rows"]
        self.assertEqual([x["groups"] for x in una], [zona["groups"]])
        t0 = time.time()
        rc, out = self.q("--what", "zones", "--level", "fails", "--json")
        self.assertEqual(rc, 0)
        self.assertGreater(json.loads(out)["total"], 0)
        self.assertLess(time.time() - t0, 10.0)


@C.requiere_corte
class ZonaQueNoCabe(C.ConCarpeta):
    """Una zona que sola no cabe en 8000 caracteres (en la placa de 12 × 10 de verdad: 1 zona de 567 grupos, 11 138
    caracteres) salía con 0 filas y «next page: --from 0»: no se podía avanzar."""

    N = 400

    def setUp(self):
        super().setUp()
        # 400 partes con un hueco en el mismo sitio: 400 grupos (uno por parte) en una sola zona; y una zona aparte
        hs = [C.hueco(1, 5, 5, ancho=0.2, pieza=f"parte_{k:03d}") for k in range(self.N)]
        self.r = C.puerta(*hs, C.hueco(1, 60, 60, ancho=0.38))
        self.rec = self.guardado(self.r)
        self.grande = max(self.r["zones"], key=lambda z: len(z["groups"]))

    def q(self, *args) -> dict:
        rc, out = C.orden("query", self.rec, "--base", self.t, "--what", "zones", "--json", *args)
        self.assertEqual(rc, 0, out[:300])
        self.assertLess(len(out), 8000)
        return json.loads(out)

    def test_la_zona_que_no_cabe_sale_recortada_con_sus_contadores_y_como_pedir_sus_grupos(self):
        self.assertEqual(len(self.grande["groups"]), self.N)
        self.assertGreater(len(json.dumps(self.grande, ensure_ascii=False)), 8000)
        q = self.q("--zone", self.grande["id"])
        self.assertEqual((q["total"], len(q["rows"]), q["next"]), (1, 1, None))
        z = q["rows"][0]
        self.assertEqual((z["id"], z["n_groups"], z["n_families"], z["findings"]),
                         (self.grande["id"], self.N, len(self.grande["families"]), self.grande["findings"]))
        self.assertNotIn("groups", z)
        self.assertIn(f"--zone {self.grande['id']} --what groups", z["recortada"])
        g = json.loads(C.orden("query", self.rec, "--base", self.t, "--zone", self.grande["id"], "--what",
                               "groups", "--limit", "1000", "--json")[1])
        self.assertEqual(g["total"], self.N)

    def test_las_paginas_de_zonas_avanzan_hasta_el_final_sin_repetir(self):
        vistas, desde = [], 0
        for _ in range(len(self.r["zones"]) + 1):
            q = self.q("--from", str(desde))
            self.assertTrue(q["rows"], q)
            vistas += [z["id"] for z in q["rows"]]
            if q["next"] is None:
                break
            self.assertGreater(q["next"], desde)
            desde = q["next"]
        self.assertEqual(vistas, [z["id"] for z in self.r["zones"]])

    def test_en_texto_la_zona_recortada_tambien_sale(self):
        rc, txt = C.orden("query", self.rec, "--base", self.t, "--what", "zones", "--zone", self.grande["id"])
        self.assertEqual(rc, 0)
        self.assertLess(len(txt), 8000)
        self.assertIn(self.grande["id"], txt)
        self.assertIn("there are no more", txt.splitlines()[0])


@C.requiere_corte
class Vistas(C.ConCarpeta):
    def test_paredes_en_las_vistas_con_perimetros_y_umbrales_y_su_regla_una_vez(self):
        rec = self.guardado(C.puerta(*[C.pared(c, 2, 2) for c in range(1, 4)]))
        pag = json.loads(C.orden("query", rec, "--type", "walls", "--json")[1])
        h0 = pag["rows"][0]
        self.assertEqual((h0["perimeters"], h0["failure_threshold"], h0["warning_threshold"]), (2, 2, 3))
        self.assertNotIn("measured", h0)
        self.assertTrue(pag["wall_thresholds"]["failure_threshold"].startswith("wall_min_perimeters_level"))
        self.assertTrue(pag["wall_thresholds"]["warning_threshold"].startswith("wall_min_lines"))
        grupos = json.loads(C.orden("query", rec, "--what", "groups", "--json")[1])
        resumen = json.loads(C.orden("summary", rec, "--json")[1])
        for f in (grupos["rows"][0], next(p for p in resumen["worst"] if p["check"] == "walls")):
            self.assertEqual((f["failure_threshold"], f["warning_threshold"]), (2, 3))
        for salida in (pag, grupos, resumen):
            self.assertEqual(salida["wall_thresholds"], {"failure_threshold": "wall_min_perimeters_level",
                                                          "warning_threshold": "wall_min_lines"})

    def test_hueco_en_las_vistas_con_un_campo_por_magnitud_y_el_recibo_crudo_igual(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3, soldar_capas=(2,))
        rc, out, _ = self.mirar(f)
        rec = self.t / "s" / "fine_gcode.json"
        crudo = analizar(f, [], base=self.t)["checks"]["gaps"]["findings"]
        guardado = json.loads(rec.read_text())["checks"]["gaps"]["findings"]
        de_la_puerta = ("level", "level_rule", "group", "family", "zone")
        self.assertEqual([{k: v for k, v in h.items() if k not in de_la_puerta} for h in guardado],
                         json.loads(json.dumps(crudo)))
        self.assertTrue(all("threshold" in h and "measured" in h for h in guardado))
        campos = {"width_mm", "min_gap_mm", "min_printable_gap_mm", "fused_mm", "length_mm"}
        filas = json.loads(C.orden("query", rec, "--type", "gaps", "--limit", "100", "--json")[1])["rows"]
        grupos = json.loads(C.orden("query", rec, "--type", "gaps", "--what", "groups", "--json")[1])["rows"]
        peores = [p for p in json.loads(C.orden("summary", rec, "--json", "--base", self.t)[1])["worst"]
                  if p["check"] == "gaps"]
        self.assertTrue(filas and grupos and peores)
        for x in filas + grupos + peores:
            self.assertLessEqual(campos, set(x))
            self.assertFalse({"threshold", "measured"} & set(x), x)
            self.assertEqual((x["min_gap_mm"], x["min_printable_gap_mm"]), (0.4, 0.3))
        por_capa = {h["layer"]: h for h in guardado}
        for x in filas:
            h = por_capa[x["layer"]]
            self.assertEqual((x["width_mm"], x["fused_mm"], x["length_mm"]),
                             (h["detail"]["gap_width_mm"], h["measured"], h["detail"]["centerline_length_mm"]))

    def test_cobertura_sale_en_hallazgo_grupo_y_familia(self):
        hs = ([C.detalle(c, 2, 2, ancho_trozo=1.0, area=1.0, cubierta=0.5 + 0.02 * c) for c in range(1, 6)] +
              [C.detalle(c, 8, 8, ancho_trozo=1.0, area=1.0, cubierta=0.4 + 0.01 * c) for c in range(1, 6)])
        r = C.puerta(*hs)
        rec = self.guardado(r)
        f = json.loads(C.orden("query", rec, "--type", "detail", "--limit", "3", "--json")[1])["rows"][0]
        self.assertLessEqual({"coverage", "missing_mm2", "missing_thickness_mm"}, set(f))
        self.assertIsNotNone(f["coverage"])
        g = json.loads(C.orden("query", rec, "--what", "groups", "--type", "detail", "--json")[1])["rows"][0]
        self.assertLessEqual(g["min_coverage"], g["median_coverage"])
        fa = json.loads(C.orden("query", rec, "--what", "families", "--type", "detail", "--json")[1])["rows"][0]
        self.assertLessEqual(fa["min_coverage"], fa["median_coverage"])
        self.assertEqual(fa["min_coverage"], min(x["min_coverage"] for x in r["checks"]["detail"]["groups"]))

    def test_sin_cobertura_las_vistas_dan_null_con_el_motivo_una_vez_y_no_inventan(self):
        hs = [C.detalle(c, 2, 2, ancho_trozo=1.0, area=1.0, cubierta=None) for c in range(1, 4)]
        rec = self.guardado(C.puerta(*hs))
        q = json.loads(C.orden("query", rec, "--type", "detail", "--json")[1])
        self.assertIsNone(q["rows"][0]["coverage"])
        self.assertNotIn("missing_thickness_mm", q["rows"][0])
        self.assertIn("without coverage", q["coverage_reason"])
        q = json.loads(C.orden("query", rec, "--what", "groups", "--json")[1])
        self.assertIsNone(q["rows"][0]["min_coverage"])
        self.assertIn("without coverage", q["coverage_reason"])
        rc, txt = C.orden("summary", rec)
        self.assertIn("Coverage: receipt earlier than 2.4.0, without coverage", txt)
        self.assertIn("covers ≥ —", txt)


@C.requiere_corte
class OtroRecibo(C.ConCarpeta):
    def test_un_recibo_de_otra_version_no_se_lee_y_dice_que_se_vuelva_a_mirar(self):
        r = C.puerta()
        rec = self.guardado(r)
        viejo = json.loads(rec.read_text())
        viejo["version"] = "2.0.0"
        viejo.pop("gate")
        rec.write_text(json.dumps(viejo))
        for orden in (("query", rec), ("summary", rec), ("explain", "rules", "--receipt", rec)):
            rc, txt = C.orden(*orden, "--base", self.t)
            self.assertEqual(rc, 2, (orden, txt))
            self.assertIn("check again with `python -m talos_trabajadores.puerta inspect`", txt)
            self.assertNotIn(str(self.t), txt)

    def test_un_fichero_que_no_es_un_recibo_o_no_existe_da_2_con_una_linea(self):
        (self.t / "x.json").write_text('{"module": "otro"}')
        for f, palabra in ((self.t / "x.json", "is not a gcode_fino receipt"), (self.t / "no.json", "cannot be read")):
            rc, txt = C.orden("query", f, "--base", self.t)
            self.assertEqual(rc, 2)
            self.assertIn(palabra, txt)
            self.assertEqual(len(txt.strip().splitlines()), 1)
            self.assertNotIn(str(self.t), txt)

    def test_leer_el_recibo_guardado_da_lo_mismo_que_se_guardo(self):
        r = C.puerta(C.hueco(1, 5, 5, ancho=0.2))
        rec = self.guardado(r)
        leido = PU.leer_recibo(rec, self.t)
        self.assertEqual(leido["_ruta_recibo"], "rec/fine_gcode.json")
        self.assertEqual(C.ids(leido), C.ids(r))
        self.assertTrue((self.t / "rec" / "process.json").is_file())
        self.assertEqual(json.loads((self.t / "rec" / "process.json").read_text())["generated_at"],
                         "2026-11-28T12:00:00+01:00")
