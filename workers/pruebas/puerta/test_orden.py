"""La orden `python -m talos_trabajadores.puerta` sobre 3MF sintéticos (sin Bambu Studio): códigos de salida, JSON
válido siempre en mirar y resumen, mensajes llanos de una línea, proceso.json (reglas con nombre, editadas, relajadas,
rotas, incoherentes), parcial, error de disco y la ayuda."""

from __future__ import annotations

import json
import os
from unittest import mock

from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C
from ._comun import GC

ORIGEN_IMPRIMIBLE = ("regla de Ale 24-11-2026 (huecos < 0,3 mm no se imprimen como en el CAD); nivel propuesto por "
                     "Claude 28-11-2026, sin confirmar por Ale")
PARCIAL = ("checked only in part (--solo-stl or --capas): rc 1 if there is already some failure in what was checked "
           "(the 1st line says PARTIAL), rc 2 if there is none; never rc 0")


@C.requiere_corte
class Mirar(C.ConCarpeta):
    def proceso_con(self, nombre="p.json", **cambios):
        """proceso.json tal cual lo deja mirar (reglas de serie del 3MF sintético) con `cambios`: {regla: {valor…}} o
        {regla: "quitar"}."""
        if not (self.t / "gen" / "proceso.json").exists():
            f, _ = C.cubo_3mf(self.t, nombre="gen_cubo")
            self.assertEqual(self.mirar(f, salida="gen", aceptados="gen.json")[0], 0)
        p = json.loads((self.t / "gen" / "proceso.json").read_text())
        for x in p["reglas"]:
            c = cambios.get(x["regla"])
            if isinstance(c, dict):
                x.update(c)
        p["reglas"] = [x for x in p["reglas"] if cambios.get(x["regla"]) != "quitar"]
        (self.t / nombre).write_text(json.dumps(p, ensure_ascii=False))
        return self.t / nombre

    def test_mirar_escribe_el_recibo_entero_a_fichero_y_por_pantalla_solo_el_resumen(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3, soldar_capas=(2,))
        rc, out, j = self.mirar(f, "--stl", s)
        self.assertEqual(rc, 1)
        self.assertLess(len(out), 8000)
        self.assertEqual(j["recibo"], "s/gcode_fino.json")
        self.assertTrue((self.t / "s" / "proceso.json").is_file())
        rec = json.loads((self.t / "s" / "gcode_fino.json").read_text())
        for k in ("modulo", "version", "codigo", "mensaje", "completo", "entradas", "comprobaciones", "avisos", "gcode",
                  "ajustes_leidos", "umbrales", "metodo", "capas", "huella", "proceso", "puerta", "zonas"):
            self.assertIn(k, rec)
        h = rec["comprobaciones"]["huecos"]["hallazgos"][0]
        for k in ("regla", "umbral", "medido", "unidad", "capa", "z", "xy", "xy_cama", "pieza", "parte_3mf",
                  "tipo_de_linea", "detalle", "nivel", "regla_nivel", "grupo", "familia", "zona"):
            self.assertIn(k, h)
        rc, txt, _ = self.mirar(f, salida="t", json_=False)
        self.assertEqual(rc, 1)
        self.assertTrue(txt.splitlines()[0].startswith("GATE "))
        self.assertIn("consultar", txt)

    def test_sin_salida_deja_el_recibo_junto_al_3mf_y_dice_donde(self):
        f, _ = C.bloques_3mf(self.t, 0.35, capas=3, nombre="base")
        rc, txt = C.orden("mirar", "--3mf", f, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertTrue((self.t / "gcode_fino_base" / "gcode_fino.json").is_file())
        self.assertIn("Complete receipt: gcode_fino_base/gcode_fino.json", txt)
        self.assertIn("accepted findings: base.aceptados.json", txt)

    def test_3mf_truncado_da_2_y_lo_dice_en_la_primera_linea(self):
        f, _ = C.cubo_3mf(self.t)
        t = self.t / "truncado.3mf"
        t.write_bytes(f.read_bytes()[: f.stat().st_size * 6 // 10])
        rc, txt, _ = self.mirar(t, json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("not evaluable", txt.splitlines()[0].lower())

    def test_rango_de_capas_no_da_nunca_0(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=4)
        rc, txt, _ = self.mirar(f, "--capas", "2-3", json_=False)
        self.assertEqual(rc, 2, txt[:400])
        self.assertIn("PARTIAL", txt.splitlines()[0])
        f, s = C.bloques_3mf(self.t, 0.35, capas=4, soldar_capas=(2,), nombre="sold")
        rc, txt, _ = self.mirar(f, "--capas", "2-2", json_=False)
        self.assertEqual(rc, 1, txt[:400])
        self.assertIn("PARTIAL", txt.splitlines()[0])

    def test_parcial_con_solo_stl_da_1_si_hay_fallas_y_2_si_no_y_la_ayuda_lo_dice(self):
        malla_h = GC._malla.unir(GC.caja(100, 100, 110, 105, 0.6), GC.caja(110.2, 100, 120.2, 105, 0.6))
        lineas = [GC.loop(100, 100, 110, 105) + GC.loop(110.2, 100, 120.2, 105) + GC.loop(130, 100, 140, 110)] * 3
        f = GC.tmf(self.t / "dos.3mf", [{"partes": [("h", malla_h), ("c", GC.caja(130, 100, 140, 110, 0.6))]}],
                   GC.gcode(lineas))
        sh = GC.stl(self.t / "h.stl", GC._malla.unir(GC.caja(0, 0, 10, 5, 0.6), GC.caja(10.2, 0, 20.2, 5, 0.6)))
        sc = GC.stl(self.t / "c.stl", GC.caja(0, 0, 10, 10, 0.6))
        rc, txt, _ = self.mirar(f, "--stl", sh, "--solo-stl", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("FAILS", txt.splitlines()[0])
        self.assertIn("PARTIAL", txt.splitlines()[0])
        rc, txt, _ = self.mirar(f, "--stl", sc, "--solo-stl", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("PARTIAL", txt.splitlines()[0])
        for args in (["--help"], ["mirar", "--help"]):
            self.assertIn(PARCIAL, " ".join(C.orden(*args)[1].split()))

    def test_pasa_con_a_mirar_lo_dice_en_la_cabecera_y_la_ayuda_dice_que_no_bloquea(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        rc, txt, _ = self.mirar(f, "--stl", s, json_=False)
        self.assertEqual(rc, 0)
        self.assertIn("PASSES WITH 3 TO REVIEW [rc 0]", txt.splitlines()[0])
        for args in (["--help"], ["mirar", "--help"], ["resumen", "--help"]):
            txt = " ".join(C.orden(*args)[1].split())
            for x in ("a_mirar does not block", "ready to print", "has read them"):
                self.assertIn(x, txt, args)

    def test_proceso_json_tiene_reglas_con_nombre_origen_y_estado(self):
        f, _ = C.cubo_3mf(self.t)
        self.assertEqual(self.mirar(f)[0], 0)
        p = json.loads((self.t / "s" / "proceso.json").read_text())
        r = {x["regla"]: x for x in p["reglas"]}
        self.assertLessEqual({"pared_min_lineas", "hueco_min", "detalle_min", "tolerancia_detalle", "ancho_linea",
                              "resolucion_cordon_detalle", "nivel_pared_perimetros_min"}, set(r))
        for x in p["reglas"]:
            self.assertEqual(x["proceso"], "fdm")
            self.assertLessEqual({"regla", "parametro", "valor", "unidad", "referencia", "origen", "estado"}, set(x))
            self.assertIn(x["estado"], ("medido", "fuente", "propuesta", "sin_verificar"))
        self.assertTrue(r["ancho_linea"]["origen"].startswith("3MF: line_width"))
        self.assertEqual(r["ancho_linea"]["valor"], 0.42)
        self.assertIn("Ale", r["hueco_min"]["origen"])
        self.assertEqual(r["resolucion_cordon_detalle"]["estado"], "propuesta")
        self.assertEqual((p["3mf"], p["generado"][:4]), ("cubo.3mf", "2026"))
        rec = json.loads((self.t / "s" / "gcode_fino.json").read_text())
        vals = {k: v["valor"] for k, v in rec["umbrales"].items()}
        self.assertEqual((vals["umbral_lineas"], vals["hueco_min"], vals["zona_pared"], vals["ancho_min"],
                          vals["tolerancia_detalle"], vals["largo_pared_min"]), (3, 0.4, 2.52, 0.2, 0.1, 1.0))
        self.assertTrue(rec["proceso"]["fuente"].startswith("generated from the 3MF"))

    def test_proceso_editado_cambia_el_veredicto_y_la_opcion_de_la_orden_sobrescribe_anotado(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        self.assertEqual(self.mirar(f, "--stl", s)[0], 0)
        p = self.proceso_con("e1.json", hueco_min={"valor": 0.1}, hueco_min_imprimible={"valor": 0.1})
        self.mirar(f, "--stl", s, "--proceso", p)
        rec = json.loads((self.t / "s" / "gcode_fino.json").read_text())
        self.assertEqual(rec["umbrales"]["hueco_min"]["valor"], 0.1)
        self.assertIn("proceso", rec["umbrales"]["hueco_min"]["origen"])
        self.assertEqual(rec["comprobaciones"]["huecos"]["n_hallazgos"], 0)
        self.mirar(f, "--stl", s, "--proceso", p, "--hueco-min", "0.4")
        rec = json.loads((self.t / "s" / "gcode_fino.json").read_text())
        self.assertEqual((rec["umbrales"]["hueco_min"]["valor"], rec["comprobaciones"]["huecos"]["n_hallazgos"]),
                         (0.4, 3))
        self.assertEqual(rec["proceso"]["sobrescritas"],
                         [{"regla": "hueco_min", "opcion": "--hueco-min", "valor_proceso": 0.1, "valor_orden": 0.4}])
        self.assertEqual(rec["proceso"]["fuente"], "proceso.json e1.json")

    def test_proceso_json_roto_o_incoherente_da_2_y_lo_dice(self):
        f, _ = C.cubo_3mf(self.t)
        casos = {'{"reglas": [{"regla": "hueco_min", "valor": "mucho"}]}': "proceso",
                 '{"reglas": [{"regla": "no_existe", "valor": 1}]}': "no_existe"}
        for texto, palabra in casos.items():
            (self.t / "p.json").write_text(texto)
            rc, out, j = self.mirar(f, "--proceso", self.t / "p.json")
            self.assertEqual(rc, 2)
            self.assertIn(palabra, j["veredicto"])
        casos = {"unidad": {"zona_pared": {"valor": 1.0, "unidad": "mm"}}, "invalid value in “hueco_min”": {"hueco_min": {"valor": -0.4}},
                 "invalid value": {"nivel_sobra": {"valor": 3}}, "is missing": {"detalle_min": "quitar"}}
        for palabra, cambio in casos.items():
            with self.subTest(palabra=palabra):
                rc, out, j = self.mirar(f, "--proceso", self.proceso_con(**cambio))
                self.assertEqual(rc, 2)
                self.assertIn(palabra, j["veredicto"])
                self.assertNotIn(str(self.t), out)

    def test_hueco_min_imprimible_por_encima_de_hueco_min_da_2_por_proceso_json_y_por_opcion(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        rc, out, j = self.mirar(f, "--proceso", self.proceso_con(hueco_min_imprimible={"valor": 0.5}))
        self.assertEqual(rc, 2)
        self.assertIn("hueco_min_imprimible (0.5) cannot exceed hueco_min (0.4): gaps of 0.4 or more are not looked "
                      "for", j["veredicto"])
        rc, out, j = self.mirar(f, "--hueco-min", "0.25")
        self.assertEqual(rc, 2)
        self.assertIn("hueco_min_imprimible (0.3) cannot exceed hueco_min (0.25)", j["veredicto"])
        rc, out, j = self.mirar(f, "--proceso", self.proceso_con(hueco_min_imprimible={"valor": 0.4}))
        self.assertEqual(rc, 1, j["veredicto"])        # igual a hueco_min vale (más exigente): el hueco de 0,35 falla

    def test_regla_relajada_por_opcion_o_proceso_json_no_deja_pasar_y_sale_en_la_segunda_linea(self):
        f, s = C.cubo_3mf(self.t)
        p0 = self.proceso_con("imp005.json", hueco_min_imprimible={"valor": 0.05})
        rc, out, _ = self.mirar(f, "--proceso", p0, "--hueco-min", "0.1", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 1)
        self.assertIn("relaxed rule not accepted", L[0])
        self.assertTrue(L[1].startswith("CHANGED RULES:"), L[1])
        self.assertIn("hueco_min 0.4 → 0.1 mm (option", L[1])
        rec = self.t / "s" / "gcode_fino.json"
        for n in ("regla:hueco_min", "regla:hueco_min_imprimible"):
            rc, txt = self.aceptar(n, rec, "prueba: hueco decorativo")
            self.assertEqual(rc, 0, txt)
        rc, out, _ = self.mirar(f, "--proceso", p0, "--hueco-min", "0.1", json_=False)
        self.assertEqual(rc, 0, out[:500])
        self.assertTrue(out.splitlines()[1].startswith("CHANGED RULES:"))
        rc, out, _ = self.mirar(f, "--proceso", p0, "--hueco-min", "0.05", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("relaxed", out.splitlines()[0])                 # otro valor: la aceptación ya no vale
        p = self.proceso_con("p.json", hueco_min={"valor": 0.1}, hueco_min_imprimible={"valor": 0.1})
        rc, out, _ = self.mirar(f, "--proceso", p, salida="s2", aceptados="b.json", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("hueco_min 0.4 → 0.1 mm (proceso.json;", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--umbral-lineas", "1", salida="s3", aceptados="b.json", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("pared_min_lineas 3 → 1", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--hueco-min", "0.5", salida="s4", aceptados="b.json", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertIn("stricter", L[1])
        self.assertNotIn("relaxed", L[0])
        rc, txt = self.aceptar("regla:no_existe", rec)
        self.assertEqual(rc, 2)
        self.assertIn("is not a relaxed rule", txt)

    def test_regla_de_nivel_cambiada_se_ve_por_valor_aunque_el_origen_diga_propuesta(self):
        f, s = C.cubo_3mf(self.t)
        p = self.proceso_con(nivel_hueco_soldado={"valor": "a_mirar", "origen": PR.PROPUESTA + " (ajustado)"})
        rc, out, _ = self.mirar(f, "--proceso", p, json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("nivel_hueco_soldado falla → a_mirar (proceso.json", out.splitlines()[1])

    def test_hueco_min_imprimible_y_su_nivel_son_reglas_con_nombre_que_se_relajan_como_las_demas(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        p = {x["regla"]: x for x in json.loads(self.proceso_con().read_text())["reglas"]}
        hm, nv = p["hueco_min_imprimible"], p["nivel_hueco_no_imprimible"]
        self.assertEqual((hm["valor"], hm["unidad"], hm["origen"]), (0.3, "mm", ORIGEN_IMPRIMIBLE))
        self.assertEqual((nv["valor"], nv["unidad"], nv["origen"]), ("falla", "nivel", ORIGEN_IMPRIMIBLE))
        self.assertEqual((PR.EXIGENCIA["hueco_min_imprimible"], PR.EXIGENCIA["nivel_hueco_no_imprimible"]),
                         ("mayor", "nivel"))
        casos = ((dict(hueco_min_imprimible={"valor": 0.2}), "hueco_min_imprimible 0.3 → 0.2 mm (proceso.json; relaxed"),
                 (dict(nivel_hueco_no_imprimible={"valor": "a_mirar"}),
                  "nivel_hueco_no_imprimible falla → a_mirar (proceso.json; relaxed"))
        for cambio, texto in casos:
            pj = self.proceso_con(**cambio)
            rc, out, _ = self.mirar(f, "--stl", s, "--proceso", pj, json_=False)
            L = out.splitlines()
            self.assertEqual(rc, 1)
            self.assertIn("relaxed rule not accepted", L[0])
            self.assertIn(texto, L[1])
        rc, txt = self.aceptar("regla:nivel_hueco_no_imprimible", self.t / "s" / "gcode_fino.json", "prueba")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.mirar(f, "--stl", s, "--proceso", pj)[0], 0)
        pj = self.proceso_con(hueco_min_imprimible={"valor": 0.4})
        rc, out, _ = self.mirar(f, "--stl", s, "--proceso", pj, salida="e", aceptados="b.json", json_=False)
        L = out.splitlines()
        self.assertEqual(rc, 1)
        self.assertIn("stricter", L[1])
        self.assertNotIn("relaxed", L[0])
        self.assertIn("nivel_hueco_no_imprimible", out)
        for falta in ("hueco_min_imprimible", "nivel_hueco_no_imprimible"):
            rc, out, j = self.mirar(f, "--proceso", self.proceso_con(**{falta: "quitar"}))
            self.assertEqual(rc, 2)
            self.assertIn("is missing", j["veredicto"])
            self.assertIn(falta, j["veredicto"])

    def test_astilla_cobertura_min_relajada_da_1_y_una_fraccion_mayor_que_1_da_2(self):
        f, s = C.cubo_3mf(self.t)
        rc, out, _ = self.mirar(f, "--proceso", self.proceso_con(astilla_cobertura_min={"valor": 0.5}), json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("astilla_cobertura_min", out.splitlines()[1])
        rc, out, _ = self.mirar(f, "--proceso", self.proceso_con("q.json", astilla_cobertura_min={"valor": 1.5}))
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
                rc, out = C.orden("mirar", "--3mf", f, "--salida", ro / "sal", "--json", "--base", self.t)
                self.assertEqual(rc, 2)
                self.assertIn("cannot write to the output folder", json.loads(out)["veredicto"])
                self.assertNotIn(str(self.t), out)
                rc, txt = C.orden("mirar", "--3mf", f, "--salida", ro / "sal", "--base", self.t)
                self.assertEqual(rc, 2)
                self.assertEqual(len(txt.strip().splitlines()), 1)
                self.assertNotIn("Traceback", txt)
            self.assertEqual(self.mirar(f, "--stl", C.cubo_3mf(self.t, nombre="otro")[1], salida="ok")[0], 0)
            fb, sb = C.bloques_3mf(self.t, 0.2, capas=3)
            self.mirar(fb, salida="ok2")
            g = json.loads((self.t / "ok2" / "gcode_fino.json").read_text())["comprobaciones"]["huecos"]["grupos"][0]["id"]
            rc, txt = C.orden("aceptar", g, "--recibo", self.t / "ok2" / "gcode_fino.json", "--aceptados",
                              ro / "a.json", "--motivo", "x", "--base", self.t)
        finally:
            ro.chmod(0o755)
        self.assertEqual(rc, 2)
        self.assertTrue(txt.startswith("error:") and len(txt.strip().splitlines()) == 1, txt)
        self.assertIn("ro/a.json", txt)
        self.assertNotIn(str(self.t), txt)
        self.assertTrue(os.access(ro, os.W_OK))


class Ayuda(C.ConCarpeta):
    def test_ayuda_dice_codigos_rutas_por_defecto_y_ejemplo_con_el_nombre_del_modulo(self):
        for args in (["--help"], ["mirar", "--help"], ["aceptar", "--help"], ["resumen", "--help"],
                     ["consultar", "--help"]):
            rc, txt = C.orden(*args)
            self.assertEqual(rc, 0)
            for x in ("rc 0", "rc 2", "Example", "python -m talos_trabajadores.puerta"):
                self.assertIn(x, txt, args)
        rc, txt = C.orden("mirar", "--help")
        for x in ("gcode_fino_", ".aceptados.json", "relaxes", "--base"):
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
        r = C.proceso("mirar", "--no-existe")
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
                r = C.proceso("mirar", "--3mf", tmf.name, "--salida", f"s_{tmf.stem}", "--json", cwd=self.t)
                self.assertEqual(r.returncode, esperado, r.stdout[:300] + r.stderr[-300:])
                j = json.loads(r.stdout)
                self.assertEqual(j["codigo"], esperado)
                self.assertNotIn(str(self.t), r.stdout)
                self.assertNotIn("Traceback", r.stdout + r.stderr)
        r = C.proceso("resumen", "s_mal/gcode_fino.json", "--json", cwd=self.t)
        self.assertEqual(r.returncode, 1)
        j = json.loads(r.stdout)
        self.assertEqual((j["recibo"], j["entrada"]["3mf"], j["aceptados_fichero"]),
                         ("s_mal/gcode_fino.json", "mal.3mf", "mal.aceptados.json"))
        r = C.proceso("consultar", "s_mal/gcode_fino.json", "--grupo", "G-hu-0000000000", "--json", cwd=self.t)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stdout.startswith("error: the group “G-hu-0000000000” is not in the receipt"), r.stdout)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
