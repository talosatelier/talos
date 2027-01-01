"""La orden `python -m talos_trabajadores.puerta` sobre 3MF sintéticos (sin Bambu Studio): códigos de salida, JSON
válido siempre en mirar y resumen, mensajes llanos de una línea, process.json (reglas con nombre, editadas, relajadas,
rotas, incoherentes), parcial, error de disco y la ayuda."""

from __future__ import annotations

import json
import os
from datetime import datetime
from unittest import mock

from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C
from ._comun import GC

ORIGEN_IMPRIMIBLE = ("house rule 24-11-2026 (gaps < 0.3 mm do not print like in the CAD); level proposed by Claude "
                     "28-11-2026, not confirmed by the owner")
PARCIAL = ("checked only in part (--only-stl or --layers): rc 1 if there is already some failure in what was checked "
           "(the 1st line says PARTIAL), rc 2 if there is none; never rc 0")


@C.requiere_corte
class Mirar(C.ConCarpeta):
    def proceso_con(self, nombre="p.json", **cambios):
        """process.json tal cual lo deja mirar (reglas de serie del 3MF sintético) con `cambios`: {regla: {valor…}} o
        {regla: "uninstall"}."""
        if not (self.t / "gen" / "process.json").exists():
            f, _ = C.cubo_3mf(self.t, nombre="gen_cubo")
            self.assertEqual(self.mirar(f, salida="gen", aceptados="gen.json")[0], 0)
        p = json.loads((self.t / "gen" / "process.json").read_text())
        for x in p["rules"]:
            c = cambios.get(x["rule"])
            if isinstance(c, dict):
                x.update(c)
        p["rules"] = [x for x in p["rules"] if cambios.get(x["rule"]) != "uninstall"]
        (self.t / nombre).write_text(json.dumps(p, ensure_ascii=False))
        return self.t / nombre

    def test_mirar_escribe_el_recibo_entero_a_fichero_y_por_pantalla_solo_el_resumen(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3, soldar_capas=(2,))
        rc, out, j = self.mirar(f, "--stl", s)
        self.assertEqual(rc, 1)
        self.assertLess(len(out), 8000)
        self.assertEqual(j["receipt"], "s/fine_gcode.json")
        self.assertTrue((self.t / "s" / "process.json").is_file())
        rec = json.loads((self.t / "s" / "fine_gcode.json").read_text())
        for k in ("module", "version", "code", "message", "complete", "inputs", "checks", "warnings", "gcode",
                  "settings_read", "thresholds", "method", "layers", "fingerprint", "process", "gate", "zones"):
            self.assertIn(k, rec)
        h = rec["checks"]["gaps"]["findings"][0]
        for k in ("rule", "threshold", "measured", "unit", "layer", "z", "xy", "bed_xy_point", "part", "part_3mf",
                  "line_type", "detail", "level", "level_rule", "group", "family", "zone"):
            self.assertIn(k, h)
        rc, txt, _ = self.mirar(f, salida="t", json_=False)
        self.assertEqual(rc, 1)
        self.assertTrue(txt.splitlines()[0].startswith("GATE "))
        self.assertIn("query", txt)

    def test_sin_salida_deja_el_recibo_junto_al_3mf_y_dice_donde(self):
        f, _ = C.bloques_3mf(self.t, 0.35, capas=3, nombre="base")
        rc, txt = C.orden("inspect", "--3mf", f, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertTrue((self.t / "gcode_fino_base" / "fine_gcode.json").is_file())
        self.assertIn("Complete receipt: gcode_fino_base/fine_gcode.json", txt)
        self.assertIn("accepted findings: base.accepted.json", txt)

    def test_3mf_truncado_da_2_y_lo_dice_en_la_primera_linea(self):
        f, _ = C.cubo_3mf(self.t)
        t = self.t / "truncado.3mf"
        t.write_bytes(f.read_bytes()[: f.stat().st_size * 6 // 10])
        rc, txt, _ = self.mirar(t, json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("not evaluable", txt.splitlines()[0].lower())

    def test_rango_de_capas_no_da_nunca_0(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=4)
        rc, txt, _ = self.mirar(f, "--layers", "2-3", json_=False)
        self.assertEqual(rc, 2, txt[:400])
        self.assertIn("PARTIAL", txt.splitlines()[0])
        f, s = C.bloques_3mf(self.t, 0.35, capas=4, soldar_capas=(2,), nombre="sold")
        rc, txt, _ = self.mirar(f, "--layers", "2-2", json_=False)
        self.assertEqual(rc, 1, txt[:400])
        self.assertIn("PARTIAL", txt.splitlines()[0])

    def test_parcial_con_solo_stl_da_1_si_hay_fallas_y_2_si_no_y_la_ayuda_lo_dice(self):
        malla_h = GC._malla.unir(GC.caja(100, 100, 110, 105, 0.6), GC.caja(110.2, 100, 120.2, 105, 0.6))
        lineas = [GC.loop(100, 100, 110, 105) + GC.loop(110.2, 100, 120.2, 105) + GC.loop(130, 100, 140, 110)] * 3
        f = GC.tmf(self.t / "dos.3mf", [{"parts": [("h", malla_h), ("c", GC.caja(130, 100, 140, 110, 0.6))]}],
                   GC.gcode(lineas))
        sh = GC.stl(self.t / "h.stl", GC._malla.unir(GC.caja(0, 0, 10, 5, 0.6), GC.caja(10.2, 0, 20.2, 5, 0.6)))
        sc = GC.stl(self.t / "c.stl", GC.caja(0, 0, 10, 10, 0.6))
        rc, txt, _ = self.mirar(f, "--stl", sh, "--only-stl", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("FAILS", txt.splitlines()[0])
        self.assertIn("PARTIAL", txt.splitlines()[0])
        rc, txt, _ = self.mirar(f, "--stl", sc, "--only-stl", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("PARTIAL", txt.splitlines()[0])
        for args in (["--help"], ["inspect", "--help"]):
            self.assertIn(PARCIAL, " ".join(C.orden(*args)[1].split()))

    def test_pasa_con_a_mirar_lo_dice_en_la_cabecera_y_la_ayuda_dice_que_no_bloquea(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        rc, txt, _ = self.mirar(f, "--stl", s, json_=False)
        self.assertEqual(rc, 0)
        self.assertIn("PASSES WITH 3 TO REVIEW [rc 0]", txt.splitlines()[0])
        for args in (["--help"], ["inspect", "--help"], ["summary", "--help"]):
            txt = " ".join(C.orden(*args)[1].split())
            for x in ("to_review does not block", "ready to print", "has read them"):
                self.assertIn(x, txt, args)

    def test_proceso_json_tiene_reglas_con_nombre_origen_y_estado(self):
        f, _ = C.cubo_3mf(self.t)
        before = datetime.now().astimezone().replace(microsecond=0)
        self.assertEqual(self.mirar(f)[0], 0)
        after = datetime.now().astimezone()
        p = json.loads((self.t / "s" / "process.json").read_text())
        r = {x["rule"]: x for x in p["rules"]}
        self.assertLessEqual({"wall_min_lines", "min_gap", "min_detail", "detail_tolerance", "line_width",
                              "bead_resolution_detail", "wall_min_perimeters_level"}, set(r))
        for x in p["rules"]:
            self.assertEqual(x["process"], "fdm")
            self.assertLessEqual({"rule", "parameter", "value", "unit", "reference", "origin", "status"}, set(x))
            self.assertIn(x["status"], ("measured", "source", "proposal", "unverified"))
        self.assertTrue(r["line_width"]["origin"].startswith("3MF: line_width"))
        self.assertEqual(r["line_width"]["value"], 0.42)
        self.assertIn("house rule 24-11-2026", r["min_gap"]["origin"])
        self.assertEqual(r["bead_resolution_detail"]["status"], "proposal")
        self.assertEqual(p["3mf"], "cubo.3mf")
        self.assertTrue(before <= datetime.fromisoformat(p["generated_at"]) <= after, p["generated_at"])
        rec = json.loads((self.t / "s" / "fine_gcode.json").read_text())
        vals = {k: v["value"] for k, v in rec["thresholds"].items()}
        self.assertEqual((vals["min_lines"], vals["min_gap"], vals["wall_zone"], vals["min_width"],
                          vals["detail_tolerance"], vals["min_wall_length"]), (3, 0.4, 2.52, 0.2, 0.1, 1.0))
        self.assertTrue(rec["process"]["source"].startswith("generated from the 3MF"))

    def test_proceso_editado_cambia_el_veredicto_y_la_opcion_de_la_orden_sobrescribe_anotado(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        self.assertEqual(self.mirar(f, "--stl", s)[0], 0)
        p = self.proceso_con("e1.json", min_gap={"value": 0.1}, min_printable_gap={"value": 0.1})
        self.mirar(f, "--stl", s, "--process", p)
        rec = json.loads((self.t / "s" / "fine_gcode.json").read_text())
        self.assertEqual(rec["thresholds"]["min_gap"]["value"], 0.1)
        self.assertIn("process", rec["thresholds"]["min_gap"]["origin"])
        self.assertEqual(rec["checks"]["gaps"]["n_findings"], 0)
        self.mirar(f, "--stl", s, "--process", p, "--min-gap", "0.4")
        rec = json.loads((self.t / "s" / "fine_gcode.json").read_text())
        self.assertEqual((rec["thresholds"]["min_gap"]["value"], rec["checks"]["gaps"]["n_findings"]),
                         (0.4, 3))
        self.assertEqual(rec["process"]["overwritten"],
                         [{"rule": "min_gap", "option": "--min-gap", "process_value": 0.1, "command_value": 0.4}])
        self.assertEqual(rec["process"]["source"], "process.json e1.json")

    def test_proceso_json_roto_o_incoherente_da_2_y_lo_dice(self):
        f, _ = C.cubo_3mf(self.t)
        casos = {'{"rules": [{"rule": "min_gap", "value": "mucho"}]}': "process",
                 '{"rules": [{"rule": "not_found", "value": 1}]}': "not_found"}
        for texto, palabra in casos.items():
            (self.t / "p.json").write_text(texto)
            rc, out, j = self.mirar(f, "--process", self.t / "p.json")
            self.assertEqual(rc, 2)
            self.assertIn(palabra, j["verdict"])
        casos = {"unit": {"wall_zone": {"value": 1.0, "unit": "mm"}}, "invalid value in “min_gap”": {"min_gap": {"value": -0.4}},
                 "invalid value": {"excess_level": {"value": 3}}, "is missing": {"min_detail": "uninstall"}}
        for palabra, cambio in casos.items():
            with self.subTest(palabra=palabra):
                rc, out, j = self.mirar(f, "--process", self.proceso_con(**cambio))
                self.assertEqual(rc, 2)
                self.assertIn(palabra, j["verdict"])
                self.assertNotIn(str(self.t), out)

    def test_hueco_min_imprimible_por_encima_de_hueco_min_da_2_por_proceso_json_y_por_opcion(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        rc, out, j = self.mirar(f, "--process", self.proceso_con(min_printable_gap={"value": 0.5}))
        self.assertEqual(rc, 2)
        self.assertIn("min_printable_gap (0.5) cannot exceed min_gap (0.4): gaps of 0.4 or more are not looked "
                      "for", j["verdict"])
        rc, out, j = self.mirar(f, "--min-gap", "0.25")
        self.assertEqual(rc, 2)
        self.assertIn("min_printable_gap (0.3) cannot exceed min_gap (0.25)", j["verdict"])
        rc, out, j = self.mirar(f, "--process", self.proceso_con(min_printable_gap={"value": 0.4}))
        self.assertEqual(rc, 1, j["verdict"])        # igual a hueco_min vale (más exigente): el hueco de 0,35 falla

    def test_regla_relajada_por_opcion_o_proceso_json_no_deja_pasar_y_sale_en_la_segunda_linea(self):
        f, s = C.cubo_3mf(self.t)
        p0 = self.proceso_con("imp005.json", min_printable_gap={"value": 0.05})
        rc, out, _ = self.mirar(f, "--process", p0, "--min-gap", "0.1", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 1)
        self.assertIn("relaxed rule not accepted", L[0])
        self.assertTrue(L[1].startswith("CHANGED RULES:"), L[1])
        self.assertIn("min_gap 0.4 → 0.1 mm (option", L[1])
        rec = self.t / "s" / "fine_gcode.json"
        for n in ("rule:min_gap", "rule:min_printable_gap"):
            rc, txt = self.aceptar(n, rec, "prueba: hueco decorativo")
            self.assertEqual(rc, 0, txt)
        rc, out, _ = self.mirar(f, "--process", p0, "--min-gap", "0.1", json_=False)
        self.assertEqual(rc, 0, out[:500])
        self.assertTrue(out.splitlines()[1].startswith("CHANGED RULES:"))
        rc, out, _ = self.mirar(f, "--process", p0, "--min-gap", "0.05", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("relaxed", out.splitlines()[0])                 # otro valor: la aceptación ya no vale
        p = self.proceso_con("p.json", min_gap={"value": 0.1}, min_printable_gap={"value": 0.1})
        rc, out, _ = self.mirar(f, "--process", p, salida="s2", aceptados="b.json", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("min_gap 0.4 → 0.1 mm (process.json;", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--min-lines", "1", salida="s3", aceptados="b.json", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("wall_min_lines 3 → 1", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--min-gap", "0.5", salida="s4", aceptados="b.json", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertIn("stricter", L[1])
        self.assertNotIn("relaxed", L[0])
        rc, txt = self.aceptar("rule:not_found", rec)
        self.assertEqual(rc, 2)
        self.assertIn("is not a relaxed rule", txt)

    def test_regla_de_nivel_cambiada_se_ve_por_valor_aunque_el_origen_diga_propuesta(self):
        f, s = C.cubo_3mf(self.t)
        p = self.proceso_con(fused_gap_level={"value": "to_review", "origin": PR.PROPUESTA + " (ajustado)"})
        rc, out, _ = self.mirar(f, "--process", p, json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("fused_gap_level fails → to_review (process.json", out.splitlines()[1])

    def test_hueco_min_imprimible_y_su_nivel_son_reglas_con_nombre_que_se_relajan_como_las_demas(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        p = {x["rule"]: x for x in json.loads(self.proceso_con().read_text())["rules"]}
        hm, nv = p["min_printable_gap"], p["unprintable_gap_level"]
        self.assertEqual((hm["value"], hm["unit"], hm["origin"]), (0.3, "mm", ORIGEN_IMPRIMIBLE))
        self.assertEqual((nv["value"], nv["unit"], nv["origin"]), ("fails", "level", ORIGEN_IMPRIMIBLE))
        self.assertEqual((PR.EXIGENCIA["min_printable_gap"], PR.EXIGENCIA["unprintable_gap_level"]),
                         ("largest", "level"))
        casos = ((dict(min_printable_gap={"value": 0.2}), "min_printable_gap 0.3 → 0.2 mm (process.json; relaxed"),
                 (dict(unprintable_gap_level={"value": "to_review"}),
                  "unprintable_gap_level fails → to_review (process.json; relaxed"))
        for cambio, texto in casos:
            pj = self.proceso_con(**cambio)
            rc, out, _ = self.mirar(f, "--stl", s, "--process", pj, json_=False)
            L = out.splitlines()
            self.assertEqual(rc, 1)
            self.assertIn("relaxed rule not accepted", L[0])
            self.assertIn(texto, L[1])
        rc, txt = self.aceptar("rule:unprintable_gap_level", self.t / "s" / "fine_gcode.json", "prueba")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.mirar(f, "--stl", s, "--process", pj)[0], 0)
        pj = self.proceso_con(min_printable_gap={"value": 0.4})
        rc, out, _ = self.mirar(f, "--stl", s, "--process", pj, salida="e", aceptados="b.json", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 1)
        self.assertIn("stricter", L[1])
        self.assertNotIn("relaxed", L[0])
        self.assertIn("unprintable_gap_level", out)
        for falta in ("min_printable_gap", "unprintable_gap_level"):
            rc, out, j = self.mirar(f, "--process", self.proceso_con(**{falta: "uninstall"}))
            self.assertEqual(rc, 2)
            self.assertIn("is missing", j["verdict"])
            self.assertIn(falta, j["verdict"])

    def test_astilla_cobertura_min_relajada_da_1_y_una_fraccion_mayor_que_1_da_2(self):
        f, s = C.cubo_3mf(self.t)
        rc, out, _ = self.mirar(f, "--process", self.proceso_con(min_sliver_coverage={"value": 0.5}), json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("min_sliver_coverage", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--process", self.proceso_con("q.json", min_sliver_coverage={"value": 1.5}))
        self.assertEqual(rc, 2)

    def test_capa_que_no_se_pudo_mirar_da_2_aunque_lo_demas_sea_a_mirar(self):
        from talos_trabajadores.gcode_fino import analisis
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        orig = analisis.comprobar_huecos

        def roto(capa, *a, **k):
            if capa.get("n") == 2:
                raise RuntimeError("fallo simulado en la capa 2")
            return orig(capa, *a, **k)
        with mock.patch.object(analisis, "comprobar_huecos", roto):
            rc, out, _ = self.mirar(f, "--stl", s, json_=False)
        self.assertEqual(rc, 2, out[:400])
        self.assertIn("could not be checked", out.splitlines()[0])

    def test_sin_min_bead_width_en_la_cabecera_no_es_evaluable(self):
        f, _ = C.cubo_3mf(self.t, quitar=("min_bead_width",))
        self.assertEqual(self.mirar(f)[0], 2)

    def test_error_de_disco_da_2_con_una_linea_y_antes_de_analizar(self):
        f, _ = C.cubo_3mf(self.t)
        ro = self.t / "ro"
        ro.mkdir()
        ro.chmod(0o555)
        try:
            with mock.patch("talos_trabajadores.puerta.evaluacion.analizar",
                            side_effect=AssertionError("no debía analizar")):
                rc, out = C.orden("inspect", "--3mf", f, "--output", ro / "sal", "--json", "--base", self.t)
                self.assertEqual(rc, 2)
                self.assertIn("cannot write to the output folder", json.loads(out)["verdict"])
                self.assertNotIn(str(self.t), out)
                rc, txt = C.orden("inspect", "--3mf", f, "--output", ro / "sal", "--base", self.t)
                self.assertEqual(rc, 2)
                self.assertEqual(len(txt.strip().splitlines()), 1)
                self.assertNotIn("Traceback", txt)
            self.assertEqual(self.mirar(f, "--stl", C.cubo_3mf(self.t, nombre="otro")[1], salida="ok")[0], 0)
            fb, sb = C.bloques_3mf(self.t, 0.2, capas=3)
            self.mirar(fb, salida="ok2")
            g = json.loads((self.t / "ok2" / "fine_gcode.json").read_text())["checks"]["gaps"]["groups"][0]["id"]
            rc, txt = C.orden("accept", g, "--receipt", self.t / "ok2" / "fine_gcode.json", "--accepted",
                              ro / "a.json", "--reason", "x", "--base", self.t)
        finally:
            ro.chmod(0o755)
        self.assertEqual(rc, 2)
        self.assertTrue(txt.startswith("error:") and len(txt.strip().splitlines()) == 1, txt)
        self.assertIn("ro/a.json", txt)
        self.assertNotIn(str(self.t), txt)
        self.assertTrue(os.access(ro, os.W_OK))


class Ayuda(C.ConCarpeta):
    def test_ayuda_dice_codigos_rutas_por_defecto_y_ejemplo_con_el_nombre_del_modulo(self):
        for args in (["--help"], ["inspect", "--help"], ["accept", "--help"], ["summary", "--help"],
                     ["query", "--help"]):
            rc, txt = C.orden(*args)
            self.assertEqual(rc, 0)
            for x in ("rc 0", "rc 2", "Example", "python -m talos_trabajadores.puerta"):
                self.assertIn(x, txt, args)
        rc, txt = C.orden("inspect", "--help")
        for x in ("gcode_fino_", ".accepted.json", "relaxes", "--base"):
            self.assertIn(x, txt)
        from talos_trabajadores.gcode_fino import orden as GO
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            GO.main(["--help"])
        self.assertIn("RAW", buf.getvalue())
        self.assertIn("gate (puerta)", buf.getvalue())

    def test_argumento_desconocido_da_2_sin_traza(self):
        r = C.proceso("inspect", "--no-existe")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("Traceback", r.stderr)


@C.requiere_corte
class ComoProceso(C.ConCarpeta):
    def test_codigos_0_1_y_2_json_valido_siempre_y_rutas_relativas_a_la_carpeta_actual(self):
        bien, _ = C.bloques_3mf(self.t, 0.35, capas=3, nombre="bien")
        mal, _ = C.bloques_3mf(self.t, 0.2, capas=3, nombre="mal")
        roto = self.t / "roto.3mf"
        roto.write_bytes(b"no es un zip")
        for tmf, esperado in ((bien, 0), (mal, 1), (roto, 2), (self.t / "no_existe.3mf", 2)):
            with self.subTest(tmf=tmf.name):
                r = C.proceso("inspect", "--3mf", tmf.name, "--output", f"s_{tmf.stem}", "--json", cwd=self.t)
                self.assertEqual(r.returncode, esperado, r.stdout[:300] + r.stderr[-300:])
                j = json.loads(r.stdout)
                self.assertEqual(j["code"], esperado)
                self.assertNotIn(str(self.t), r.stdout)
                self.assertNotIn("Traceback", r.stdout + r.stderr)
        r = C.proceso("summary", "s_mal/fine_gcode.json", "--json", cwd=self.t)
        self.assertEqual(r.returncode, 1)
        j = json.loads(r.stdout)
        self.assertEqual((j["receipt"], j["input"]["3mf"], j["accepted_file"]),
                         ("s_mal/fine_gcode.json", "mal.3mf", "mal.accepted.json"))
        r = C.proceso("query", "s_mal/fine_gcode.json", "--group", "G-hu-0000000000", "--json", cwd=self.t)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stdout.startswith("error: the group “G-hu-0000000000” is not in the receipt"), r.stdout)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
