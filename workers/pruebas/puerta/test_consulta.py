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
        rc, out = C.orden("consultar", self.rec, "--base", self.t, *args)
        return rc, out

    def test_consultar_filtra_por_tipo_capa_nivel_grupo_y_familia(self):
        t0 = time.time()
        rc, out = self.q("--tipo", "huecos", "--json")
        dt = time.time() - t0
        j = json.loads(out)
        n_huecos = self.r["comprobaciones"]["huecos"]["n_hallazgos"]
        self.assertEqual((rc, j["total"]), (0, n_huecos))
        self.assertTrue(all(x["regla"] == "huecos" for x in j["filas"]))
        self.assertLess(dt, 10.0, dt)          # medido ~1 s (leer el recibo de ~10 MB); ~10×
        j = json.loads(self.q("--capas", "2-3", "--tipo", "paredes", "--json")[1])
        self.assertTrue(j["total"] > 0 and all(2 <= x["capa"] <= 3 for x in j["filas"]))
        j = json.loads(self.q("--capa", "4", "--json")[1])
        self.assertTrue(all(x["capa"] == 4 for x in j["filas"]))
        j = json.loads(self.q("--nivel", "falla", "--json")[1])
        self.assertTrue(j["total"] > 0 and all(x["nivel"] == "falla" for x in j["filas"]))
        g, f = j["filas"][0]["grupo"], j["filas"][0]["familia"]
        self.assertEqual({x["grupo"] for x in json.loads(self.q("--grupo", g, "--json")[1])["filas"]}, {g})
        self.assertEqual({x["familia"] for x in json.loads(self.q("--familia", f, "--json")[1])["filas"]}, {f})
        rc, out = self.q("--que", "familias", "--nivel", "falla", "--json")
        self.assertEqual(rc, 0)
        self.assertTrue(all(x["nivel"] == "falla" for x in json.loads(out)["filas"]))

    def test_pagina_sin_repetir_ni_saltar_y_con_tope_de_8000_caracteres(self):
        n_par = self.r["comprobaciones"]["paredes"]["n_hallazgos"]
        p1 = json.loads(self.q("--tipo", "paredes", "--limite", "20", "--json")[1])
        p2 = json.loads(self.q("--tipo", "paredes", "--limite", "20", "--desde", "20", "--json")[1])
        self.assertEqual((p1["total"], len(p1["filas"]), p1["siguiente"], p2["desde"]), (n_par, 20, 20, 20))
        self.assertFalse({json.dumps(x) for x in p1["filas"]} & {json.dumps(x) for x in p2["filas"]})
        rc, txt = self.q("--tipo", "paredes", "--limite", "5")
        self.assertIn("--desde 5", txt)
        self.assertLess(len(txt), 8000)
        rc, out = self.q("--limite", "100000", "--json")
        j = json.loads(out)
        total = sum(c["n_hallazgos"] for c in self.r["comprobaciones"].values())
        self.assertLess(len(out), 8000)
        self.assertEqual((j["siguiente"], j["total"]), (len(j["filas"]), total))
        self.assertIn("limit of 8000 characters", j["nota"])

    def test_paginacion_rechaza_limite_0_y_desde_negativo(self):
        self.assertEqual(self.q("--limite", "0")[0], 2)
        self.assertEqual(self.q("--desde", "-3", "--limite", "2")[0], 2)

    def test_consultar_un_id_que_no_existe_da_2(self):
        for o in ("--familia", "--grupo", "--zona"):
            rc, txt = self.q(o, "F-hu-0000000000")
            self.assertEqual(rc, 2, txt)
            self.assertIn("is not in the receipt", txt)
            self.assertTrue(txt.startswith("error:") and len(txt.strip().splitlines()) == 1, txt)

    def test_consultar_zonas_y_lo_de_una_zona(self):
        rc, txt = self.q("--que", "zonas", "--json")
        q = json.loads(txt)
        self.assertEqual((rc, q["total"]), (0, len(self.r["zonas"])))
        self.assertLessEqual({"id", "caja_cama", "repeticion"}, set(q["filas"][0]))
        z = q["filas"][0]["id"]
        zona = next(x for x in self.r["zonas"] if x["id"] == z)
        g = json.loads(self.q("--zona", z, "--que", "grupos", "--limite", "1000", "--json")[1])
        self.assertEqual(g["total"], len(zona["grupos"]))
        self.assertLessEqual({x["grupo"] for x in g["filas"]}, set(zona["grupos"]))
        f = json.loads(self.q("--zona", z, "--que", "familias", "--json")[1])["filas"]
        self.assertEqual({x["familia"] for x in f}, set(zona["familias"]))
        una = json.loads(self.q("--que", "zonas", "--zona", z, "--json")[1])["filas"]
        self.assertEqual([x["grupos"] for x in una], [zona["grupos"]])
        t0 = time.time()
        rc, out = self.q("--que", "zonas", "--nivel", "falla", "--json")
        self.assertEqual(rc, 0)
        self.assertGreater(json.loads(out)["total"], 0)
        self.assertLess(time.time() - t0, 10.0)


@C.requiere_corte
class ZonaQueNoCabe(C.ConCarpeta):
    """Una zona que sola no cabe en 8000 caracteres (en la placa de 12 × 10 de verdad: 1 zona de 567 grupos, 11 138
    caracteres) salía con 0 filas y «siguiente página: --desde 0»: no se podía avanzar."""

    N = 400

    def setUp(self):
        super().setUp()
        # 400 partes con un hueco en el mismo sitio: 400 grupos (uno por parte) en una sola zona; y una zona aparte
        hs = [C.hueco(1, 5, 5, ancho=0.2, pieza=f"parte_{k:03d}") for k in range(self.N)]
        self.r = C.puerta(*hs, C.hueco(1, 60, 60, ancho=0.38))
        self.rec = self.guardado(self.r)
        self.grande = max(self.r["zonas"], key=lambda z: len(z["grupos"]))

    def q(self, *args) -> dict:
        rc, out = C.orden("consultar", self.rec, "--base", self.t, "--que", "zonas", "--json", *args)
        self.assertEqual(rc, 0, out[:300])
        self.assertLess(len(out), 8000)
        return json.loads(out)

    def test_la_zona_que_no_cabe_sale_recortada_con_sus_contadores_y_como_pedir_sus_grupos(self):
        self.assertEqual(len(self.grande["grupos"]), self.N)
        self.assertGreater(len(json.dumps(self.grande, ensure_ascii=False)), 8000)
        q = self.q("--zona", self.grande["id"])
        self.assertEqual((q["total"], len(q["filas"]), q["siguiente"]), (1, 1, None))
        z = q["filas"][0]
        self.assertEqual((z["id"], z["n_grupos"], z["n_familias"], z["hallazgos"]),
                         (self.grande["id"], self.N, len(self.grande["familias"]), self.grande["hallazgos"]))
        self.assertNotIn("grupos", z)
        self.assertIn(f"--zona {self.grande['id']} --que grupos", z["recortada"])
        g = json.loads(C.orden("consultar", self.rec, "--base", self.t, "--zona", self.grande["id"], "--que",
                               "grupos", "--limite", "1000", "--json")[1])
        self.assertEqual(g["total"], self.N)

    def test_las_paginas_de_zonas_avanzan_hasta_el_final_sin_repetir(self):
        vistas, desde = [], 0
        for _ in range(len(self.r["zonas"]) + 1):
            q = self.q("--desde", str(desde))
            self.assertTrue(q["filas"], q)
            vistas += [z["id"] for z in q["filas"]]
            if q["siguiente"] is None:
                break
            self.assertGreater(q["siguiente"], desde)
            desde = q["siguiente"]
        self.assertEqual(vistas, [z["id"] for z in self.r["zonas"]])

    def test_en_texto_la_zona_recortada_tambien_sale(self):
        rc, txt = C.orden("consultar", self.rec, "--base", self.t, "--que", "zonas", "--zona", self.grande["id"])
        self.assertEqual(rc, 0)
        self.assertLess(len(txt), 8000)
        self.assertIn(self.grande["id"], txt)
        self.assertIn("there are no more", txt.splitlines()[0])


@C.requiere_corte
class Vistas(C.ConCarpeta):
    def test_paredes_en_las_vistas_con_perimetros_y_umbrales_y_su_regla_una_vez(self):
        rec = self.guardado(C.puerta(*[C.pared(c, 2, 2) for c in range(1, 4)]))
        pag = json.loads(C.orden("consultar", rec, "--tipo", "paredes", "--json")[1])
        h0 = pag["filas"][0]
        self.assertEqual((h0["perimetros"], h0["umbral_falla"], h0["umbral_aviso"]), (2, 2, 3))
        self.assertNotIn("medido", h0)
        self.assertTrue(pag["umbrales_paredes"]["umbral_falla"].startswith("nivel_pared_perimetros_min"))
        self.assertTrue(pag["umbrales_paredes"]["umbral_aviso"].startswith("pared_min_lineas"))
        grupos = json.loads(C.orden("consultar", rec, "--que", "grupos", "--json")[1])
        resumen = json.loads(C.orden("resumen", rec, "--json")[1])
        for f in (grupos["filas"][0], next(p for p in resumen["peores"] if p["comprobacion"] == "paredes")):
            self.assertEqual((f["umbral_falla"], f["umbral_aviso"]), (2, 3))
        for salida in (pag, grupos, resumen):
            self.assertEqual(salida["umbrales_paredes"], {"umbral_falla": "nivel_pared_perimetros_min",
                                                          "umbral_aviso": "pared_min_lineas"})

    def test_hueco_en_las_vistas_con_un_campo_por_magnitud_y_el_recibo_crudo_igual(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3, soldar_capas=(2,))
        rc, out, _ = self.mirar(f)
        rec = self.t / "s" / "gcode_fino.json"
        crudo = analizar(f, [], base=self.t)["comprobaciones"]["huecos"]["hallazgos"]
        guardado = json.loads(rec.read_text())["comprobaciones"]["huecos"]["hallazgos"]
        de_la_puerta = ("nivel", "regla_nivel", "grupo", "familia", "zona")
        self.assertEqual([{k: v for k, v in h.items() if k not in de_la_puerta} for h in guardado],
                         json.loads(json.dumps(crudo)))
        self.assertTrue(all("umbral" in h and "medido" in h for h in guardado))
        campos = {"ancho_mm", "hueco_min_mm", "hueco_min_imprimible_mm", "soldado_mm", "largo_mm"}
        filas = json.loads(C.orden("consultar", rec, "--tipo", "huecos", "--limite", "100", "--json")[1])["filas"]
        grupos = json.loads(C.orden("consultar", rec, "--tipo", "huecos", "--que", "grupos", "--json")[1])["filas"]
        peores = [p for p in json.loads(C.orden("resumen", rec, "--json", "--base", self.t)[1])["peores"]
                  if p["comprobacion"] == "huecos"]
        self.assertTrue(filas and grupos and peores)
        for x in filas + grupos + peores:
            self.assertLessEqual(campos, set(x))
            self.assertFalse({"umbral", "medido"} & set(x), x)
            self.assertEqual((x["hueco_min_mm"], x["hueco_min_imprimible_mm"]), (0.4, 0.3))
        por_capa = {h["capa"]: h for h in guardado}
        for x in filas:
            h = por_capa[x["capa"]]
            self.assertEqual((x["ancho_mm"], x["soldado_mm"], x["largo_mm"]),
                             (h["detalle"]["ancho_hueco_mm"], h["medido"], h["detalle"]["largo_linea_media_mm"]))

    def test_cobertura_sale_en_hallazgo_grupo_y_familia(self):
        hs = ([C.detalle(c, 2, 2, ancho_trozo=1.0, area=1.0, cubierta=0.5 + 0.02 * c) for c in range(1, 6)] +
              [C.detalle(c, 8, 8, ancho_trozo=1.0, area=1.0, cubierta=0.4 + 0.01 * c) for c in range(1, 6)])
        r = C.puerta(*hs)
        rec = self.guardado(r)
        f = json.loads(C.orden("consultar", rec, "--tipo", "detalle", "--limite", "3", "--json")[1])["filas"][0]
        self.assertLessEqual({"cobertura", "falta_mm2", "falta_grosor_mm"}, set(f))
        self.assertIsNotNone(f["cobertura"])
        g = json.loads(C.orden("consultar", rec, "--que", "grupos", "--tipo", "detalle", "--json")[1])["filas"][0]
        self.assertLessEqual(g["cobertura_min"], g["cobertura_mediana"])
        fa = json.loads(C.orden("consultar", rec, "--que", "familias", "--tipo", "detalle", "--json")[1])["filas"][0]
        self.assertLessEqual(fa["cobertura_min"], fa["cobertura_mediana"])
        self.assertEqual(fa["cobertura_min"], min(x["cobertura_min"] for x in r["comprobaciones"]["detalle"]["grupos"]))

    def test_sin_cobertura_las_vistas_dan_null_con_el_motivo_una_vez_y_no_inventan(self):
        hs = [C.detalle(c, 2, 2, ancho_trozo=1.0, area=1.0, cubierta=None) for c in range(1, 4)]
        rec = self.guardado(C.puerta(*hs))
        q = json.loads(C.orden("consultar", rec, "--tipo", "detalle", "--json")[1])
        self.assertIsNone(q["filas"][0]["cobertura"])
        self.assertNotIn("falta_grosor_mm", q["filas"][0])
        self.assertIn("without coverage", q["cobertura_motivo"])
        q = json.loads(C.orden("consultar", rec, "--que", "grupos", "--json")[1])
        self.assertIsNone(q["filas"][0]["cobertura_min"])
        self.assertIn("without coverage", q["cobertura_motivo"])
        rc, txt = C.orden("resumen", rec)
        self.assertIn("Coverage: receipt earlier than 2.4.0, without coverage", txt)
        self.assertIn("covers ≥ —", txt)


@C.requiere_corte
class OtroRecibo(C.ConCarpeta):
    def test_un_recibo_de_otra_version_no_se_lee_y_dice_que_se_vuelva_a_mirar(self):
        r = C.puerta()
        rec = self.guardado(r)
        viejo = json.loads(rec.read_text())
        viejo["version"] = "2.0.0"
        viejo.pop("puerta")
        rec.write_text(json.dumps(viejo))
        for orden in (("consultar", rec), ("resumen", rec), ("explicar", "reglas", "--recibo", rec)):
            rc, txt = C.orden(*orden, "--base", self.t)
            self.assertEqual(rc, 2, (orden, txt))
            self.assertIn("check again with `python -m talos_trabajadores.puerta mirar`", txt)
            self.assertNotIn(str(self.t), txt)

    def test_un_fichero_que_no_es_un_recibo_o_no_existe_da_2_con_una_linea(self):
        (self.t / "x.json").write_text('{"modulo": "otro"}')
        for f, palabra in ((self.t / "x.json", "is not a gcode_fino receipt"), (self.t / "no.json", "cannot be read")):
            rc, txt = C.orden("consultar", f, "--base", self.t)
            self.assertEqual(rc, 2)
            self.assertIn(palabra, txt)
            self.assertEqual(len(txt.strip().splitlines()), 1)
            self.assertNotIn(str(self.t), txt)

    def test_leer_el_recibo_guardado_da_lo_mismo_que_se_guardo(self):
        r = C.puerta(C.hueco(1, 5, 5, ancho=0.2))
        rec = self.guardado(r)
        leido = PU.leer_recibo(rec, self.t)
        self.assertEqual(leido["_ruta_recibo"], "rec/gcode_fino.json")
        self.assertEqual(C.ids(leido), C.ids(r))
        self.assertTrue((self.t / "rec" / "proceso.json").is_file())
        self.assertEqual(json.loads((self.t / "rec" / "proceso.json").read_text())["generado"],
                         "2026-11-28T12:00:00+01:00")
