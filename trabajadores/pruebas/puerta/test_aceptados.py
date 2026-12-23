"""Aceptados con motivo: aceptar un grupo, una familia o una regla relajada; caducan con la huella (geometría, proceso,
ajustes); una familia no cubre un grupo nuevo; un grupo que empeora deja de estar cubierto; fichero roto = rc 2; doce a
la vez guardan doce. Con la orden sobre 3MF sintéticos (sin Bambu Studio) y con evaluar sobre recibos sintéticos."""

from __future__ import annotations

import hashlib
import json
from talos_trabajadores import puerta as PU

from . import _comun as C
from ._comun import GC


@C.requiere_corte
class Aceptar(C.ConCarpeta):
    def falla(self, con_stl=True, **kw):
        """Hueco de 0,35 (a_mirar abierto) soldado en la capa 2 (falla): mirar, y el id de su familia con falla."""
        f, s = C.bloques_3mf(self.t, 0.35, capas=4, soldar_capas=(2,), **kw)
        rc, out, j = self.mirar(f, *(["--stl", s] if con_stl else []))
        self.assertEqual(rc, 1, j["veredicto"])
        fid = next(p["familia"] for p in j["peores"] if p["nivel"] == "falla")
        return f, s, fid

    def test_aceptar_con_motivo_pasa_la_puerta_y_sigue_saliendo_en_el_resumen(self):
        f, s, fid = self.falla()
        rec = self.t / "s" / "gcode_fino.json"
        rc, txt = self.aceptar(fid, rec, "soldadura a mano de la prueba: sabido")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(txt.splitlines()[0].split(" → ")[1].split(".")[0], "a")
        e = json.loads((self.t / "a.json").read_text())["aceptados"][0]
        self.assertEqual((e["id"], e["tipo"], e["recibo"]), (fid, "familia", "s/gcode_fino.json"))
        self.assertTrue(e["motivo"] and e["fecha"] and e["huella"]["geometria"] and e["huella"]["proceso"])
        rc, out, j = self.mirar(f, "--stl", s)
        self.assertEqual((rc, j["codigo"]), (0, 0), j["veredicto"])
        self.assertTrue(any(x["id"] == fid and "soldadura a mano" in x["motivo"] for x in j["aceptados"]))
        rc, txt = C.orden("resumen", rec, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertIn("soldadura a mano", txt)
        self.assertIn("Accepted and still valid (1", txt)
        rc, txt = C.orden("aceptados", "--aceptados", self.t / "a.json", "--recibo", rec, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertIn(fid, txt)
        self.assertIn("still valid", txt)
        self.assertEqual(C.rutas_absolutas(json.loads((self.t / "a.json").read_text()), (str(self.t),)), [])

    def test_sin_aceptados_aceptar_y_resumen_usan_el_fichero_que_uso_mirar_relativo_a_la_base(self):
        f, s, fid = self.falla()
        rec = self.t / "s" / "gcode_fino.json"
        self.assertEqual(json.loads(rec.read_text())["puerta"]["aceptados_fichero"], "a.json")
        rc, txt = C.orden("aceptar", fid, "--recibo", rec, "--motivo", "sabido", "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertTrue((self.t / "a.json").is_file())
        rc, j = self.resumen(rec, aceptados=None)
        self.assertEqual((rc, j["n_aceptados"]), (0, 1), j["veredicto"])

    def test_reaceptar_sustituye_al_anterior(self):
        f, s, fid = self.falla()
        rec = self.t / "s" / "gcode_fino.json"
        self.assertEqual(self.aceptar(fid, rec, "uno")[0], 0)
        rc, txt = self.aceptar(fid, rec, "dos")
        self.assertTrue(txt.startswith("accepted again (replaces the one of "), txt)
        self.assertEqual([e["motivo"] for e in json.loads((self.t / "a.json").read_text())["aceptados"]], ["dos"])

    def test_aceptado_caduca_si_cambia_la_malla_y_lo_dice(self):
        f, s, fid = self.falla(con_stl=False)        # sin STL: la parte se mira contra su malla del 3MF
        self.assertEqual(self.aceptar(fid, self.t / "s" / "gcode_fino.json")[0], 0)
        self.assertEqual(self.mirar(f)[0], 0)
        otro, _ = C.bloques_3mf(self.t, 0.35, capas=4, soldar_capas=(2,), nombre="movido", desplaza_malla=0.01)
        rc, out, j = self.mirar(otro)
        self.assertEqual(rc, 1, j["veredicto"])
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual(c["por"], ["geometría"])
        self.assertIn("orientation", " ".join(c["detalle"]))
        self.assertIn("Accepted but expired (they count again): 1", PU.resumen_texto(json.loads((self.t / "s" / "gcode_fino.json").read_text())))

    def test_aceptado_caduca_si_cambian_los_ajustes_de_laminado_con_la_misma_malla_y_el_mismo_proceso(self):
        import zipfile
        f, s, fid = self.falla()
        self.assertEqual(self.aceptar(fid, self.t / "s" / "gcode_fino.json")[0], 0)
        self.assertEqual(self.mirar(f, "--stl", s)[0], 0)
        # el mismo 3MF con otro ajuste en la cabecera (wall_loops no da ninguna regla de proceso): otro laminado
        otro = self.t / "otros_ajustes.3mf"
        with zipfile.ZipFile(f) as z, zipfile.ZipFile(otro, "w", zipfile.ZIP_DEFLATED) as o:
            for n in z.namelist():
                d = z.read(n)
                if n == "Metadata/plate_1.gcode":
                    d = d.replace(b"; wall_loops = 2", b"; wall_loops = 3")
                elif n == "Metadata/plate_1.gcode.md5":
                    g = z.read("Metadata/plate_1.gcode").replace(b"; wall_loops = 2", b"; wall_loops = 3")
                    d = hashlib.md5(g).hexdigest().upper().encode()
                o.writestr(n, d)
        rc, out, j = self.mirar(otro, "--stl", s)
        self.assertEqual(rc, 1, j["veredicto"])
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual(c["por"], ["ajustes de laminado"])

    def test_aceptado_caduca_si_cambia_el_proceso_y_dice_que_regla_cambio_de_que_valor_a_cual(self):
        f, s, fid = self.falla()
        e = None
        self.assertEqual(self.aceptar(fid, self.t / "s" / "gcode_fino.json")[0], 0)
        e = json.loads((self.t / "a.json").read_text())["aceptados"][0]
        self.assertEqual((e["reglas"]["hueco_min"], e["reglas"]["hueco_min_imprimible"]), (0.4, 0.3))
        rc, out, j = self.mirar(f, "--stl", s, "--umbral-lineas", "4")        # más exigente, no toca los huecos
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual((rc, c["por"]), (1, ["proceso"]))
        self.assertTrue(any("pared_min_lineas 3 → 4" in x for x in c["detalle"]), c)
        rc, txt = C.orden("resumen", self.t / "s" / "gcode_fino.json", "--base", self.t)
        self.assertIn("pared_min_lineas 3 → 4", txt)
        self.assertIn("expired because of a change in process", txt)
        # aceptación sin los valores de las reglas: mensaje genérico, caduca igual
        a = json.loads((self.t / "a.json").read_text())
        del a["aceptados"][0]["reglas"]
        (self.t / "a.json").write_text(json.dumps(a, ensure_ascii=False))
        rc, out, j = self.mirar(f, "--stl", s, "--umbral-lineas", "4")
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual((rc, c["por"]), (1, ["proceso"]))
        self.assertIn("no detail", " ".join(c["detalle"]))

    def test_aceptado_caduca_si_se_edita_una_regla_en_proceso_json(self):
        f, s, fid = self.falla()
        self.assertEqual(self.aceptar(fid, self.t / "s" / "gcode_fino.json")[0], 0)
        p = json.loads((self.t / "s" / "proceso.json").read_text())
        for x in p["reglas"]:
            if x["regla"] == "nivel_anchos":
                x["valor"] = "falla"
        (self.t / "editado.json").write_text(json.dumps(p, ensure_ascii=False))
        rc, out, j = self.mirar(f, "--stl", s, "--proceso", self.t / "editado.json")
        self.assertEqual(rc, 1)
        self.assertIn("proceso", j["caducados"][0]["por"])

    def test_motivo_vacio_o_id_que_no_existe_se_rechazan_sin_escribir_nada(self):
        f, s, fid = self.falla()
        rec = self.t / "s" / "gcode_fino.json"
        g = json.loads(rec.read_text())["comprobaciones"]["huecos"]["grupos"][0]["id"]
        for motivo in ("", "   "):
            rc, txt = self.aceptar(g, rec, motivo)
            self.assertEqual(rc, 2, txt)
            self.assertIn("reason", txt)
        rc, txt = self.aceptar("G-hu-0000000000", rec, "x")
        self.assertEqual(rc, 2)
        self.assertIn("“G-hu-0000000000” is not in the receipt", txt)
        self.assertFalse((self.t / "a.json").exists())

    def test_aceptados_rotos_o_a_medias_dan_rc_2_nunca_sin_aceptados(self):
        f, s = C.bloques_3mf(self.t, 0.35, capas=3)
        self.assertEqual(self.mirar(f, "--stl", s)[0], 0)
        for roto in ('{"formato": "gcode_fino.aceptados 1", "aceptados": [{"id": "G-hu-1"',
                     '{"formato": "gcode_fino.aceptados 1", "aceptados": [{"id": "G-hu-1", "motivo": ""}]}', "",
                     "[1, 2]"):
            with self.subTest(roto=roto):
                (self.t / "a.json").write_text(roto)
                rc, out, j = self.mirar(f, "--stl", s)
                self.assertEqual(rc, 2)
                self.assertIn("file of accepted findings", j["veredicto"])
                self.assertNotIn(str(self.t), out)
                rc, txt = C.orden("resumen", self.t / "s" / "gcode_fino.json", "--aceptados", self.t / "a.json",
                                  "--base", self.t)
                self.assertEqual(rc, 2, txt)

    def test_recibo_sin_huella_completa_no_admite_aceptar(self):
        t = self.t / "truncado.3mf"
        f, _ = C.cubo_3mf(self.t)
        t.write_bytes(f.read_bytes()[: f.stat().st_size * 6 // 10])
        rc, out, j = self.mirar(t)
        self.assertEqual(rc, 2)
        rc, txt = self.aceptar("G-hu-0000000000", self.t / "s" / "gcode_fino.json", "x")
        self.assertEqual(rc, 2)
        self.assertIn("fingerprint", txt)

    def test_aceptados_ensena_huellas_fecha_motivo_y_que_la_hace_caducar(self):
        f, s, fid = self.falla()
        rec = self.t / "s" / "gcode_fino.json"
        self.assertEqual(self.aceptar(fid, rec, "soldadura de prueba")[0], 0)
        e = json.loads((self.t / "a.json").read_text())["aceptados"][0]
        rc, txt = C.orden("aceptados", "--aceptados", self.t / "a.json", "--recibo", rec, "--base", self.t)
        self.assertEqual(rc, 0)
        for x in (fid, "still valid", "soldadura de prueba", e["fecha"], *(e["huella"][k][:12] for k in
                                                                         ("geometria", "proceso", "ajustes"))):
            self.assertIn(x, txt)
        self.assertIn("expires if the geometry or orientation of any piece, any process rule or any slicing setting "
                      "changes", " ".join(txt.split()))
        self.assertIn("accepted in a.json", txt)

    def test_doce_aceptar_a_la_vez_guardan_doce(self):
        hs = [C.hueco(2 + c, 1.0 + 3 * k, 2.0 + 2 * k, ancho=0.2 + 0.01 * k) for k in range(9) for c in range(k % 3 + 1)]
        r = C.puerta(*hs)
        rec = self.guardado(r)
        pares = [x["id"] for c in r["comprobaciones"].values() for x in c["grupos"] + c["familias"]][:12]
        self.assertEqual(len(pares), 12)
        import subprocess
        import sys
        env = {**C.os.environ, "PYTHONPATH": str(C.RAIZ / "trabajadores")}
        ps = [subprocess.Popen([sys.executable, "-m", "talos_trabajadores.puerta", "aceptar", i, "--recibo", str(rec),
                                "--aceptados", str(self.t / "a.json"), "--motivo", f"prueba {k}", "--base",
                                str(self.t)], stdout=subprocess.DEVNULL, env=env) for k, i in enumerate(pares)]
        self.assertEqual([p.wait(timeout=300) for p in ps], [0] * 12)
        self.assertEqual(len(json.loads((self.t / "a.json").read_text())["aceptados"]), 12)


@C.requiere_corte
class FamiliaYEmpeora(C.ConCarpeta):
    def test_familia_aceptada_no_cubre_un_grupo_nuevo_con_la_misma_firma(self):
        f1, s = C.bloques_3mf(self.t, 0.35, capas=10, soldar_capas=(2,), nombre="m1")
        rc, out, j = self.mirar(f1, "--stl", s, salida="m1")
        self.assertEqual(rc, 1)
        rec = json.loads((self.t / "m1" / "gcode_fino.json").read_text())
        fams = [x["id"] for c in rec["comprobaciones"].values() for x in c["familias"] if x["nivel"] == "falla"]
        for fid in fams:
            self.assertEqual(self.aceptar(fid, self.t / "m1" / "gcode_fino.json", "ranura decorativa")[0], 0)
        e = json.loads((self.t / "a.json").read_text())["aceptados"]
        self.assertTrue(all(x["tipo"] == "familia" and x["grupos_aceptados"] for x in e), e)
        self.assertEqual(self.mirar(f1, "--stl", s, salida="m1")[0], 0)
        f2, _ = C.bloques_3mf(self.t, 0.35, capas=10, soldar_capas=(2, 8), nombre="m2")
        rc, out, j = self.mirar(f2, "--stl", s, salida="m2", json_=False)
        self.assertEqual(rc, 1, out[:600])
        self.assertIn("new in an accepted family (not covered): 1", out.splitlines()[0])
        self.assertIn("NEW in an accepted family", out)

    def test_grupo_aceptado_no_cubre_el_mismo_grupo_si_empeora(self):
        r = C.puerta(C.hueco(2, 5, 5, ancho=0.35, estado="soldado_parcial", soldado=0.5))
        g = r["comprobaciones"]["huecos"]["grupos"][0]
        e = {"id": g["id"], "tipo": "grupo", "motivo": "sabido", "fecha": "2026-11-28T12:00:00+01:00",
             "huella": r["huella"], "peor": g["peor_medida"]}
        self.assertEqual(PU.evaluar(r, [e], reloj=C.reloj)["puerta"]["codigo"], 0)
        peor = C.puerta(C.hueco(2, 5, 5, ancho=0.35, estado="soldado", soldado=1.5), aceptados=[e])
        self.assertEqual(peor["comprobaciones"]["huecos"]["grupos"][0]["id"], g["id"])
        P = peor["puerta"]
        self.assertEqual((P["codigo"], len(P["empeorados"])), (1, 1))
        self.assertEqual(P["empeorados"][0]["empeora"], ["measurement 0.5 → 1.5", "partly fused → fused"])
        j = json.loads(PU.resumen_json(peor))
        self.assertEqual(j["n_empeorados"], 1)
        # dentro de la tolerancia (+0,02 mm) sigue cubierto
        casi = C.puerta(C.hueco(2, 5, 5, ancho=0.35, estado="soldado_parcial", soldado=0.515), aceptados=[e])
        self.assertEqual(casi["puerta"]["codigo"], 0, casi["puerta"]["linea"])


@C.requiere_corte
class Parcial(C.ConCarpeta):
    def test_con_analisis_parcial_las_aceptaciones_no_se_evaluan_ni_se_reescriben(self):
        malla_h = GC._malla.unir(GC.caja(100, 100, 110, 105, 0.6), GC.caja(110.35, 100, 120.35, 105, 0.6))
        x = 110.175
        sold = ["; FEATURE: Outer wall", "; LINE_WIDTH: 0.45", f"G1 X{x} Y100.300 F30000", f"G1 X{x} Y104.700 E0.1"]
        lineas = [GC.loop(100, 100, 110, 105) + GC.loop(110.35, 100, 120.35, 105) + GC.loop(130, 100, 140, 110) +
                  (sold if n == 2 else []) for n in (1, 2, 3)]
        f = GC.tmf(self.t / "dos.3mf", [{"partes": [("h", malla_h), ("c", GC.caja(130, 100, 140, 110, 0.6))]}],
                   GC.gcode(lineas))
        sh = GC.stl(self.t / "h.stl", GC._malla.unir(GC.caja(0, 0, 10, 5, 0.6), GC.caja(10.35, 0, 20.35, 5, 0.6)))
        sc = GC.stl(self.t / "c.stl", GC.caja(0, 0, 10, 10, 0.6))
        rc, out, j = self.mirar(f, "--stl", sh, "--stl", sc)
        self.assertEqual(rc, 1, j["veredicto"])
        fid = next(p["familia"] for p in j["peores"] if p["nivel"] == "falla")
        self.assertEqual(self.aceptar(fid, self.t / "s" / "gcode_fino.json")[0], 0)
        self.assertEqual(self.mirar(f, "--stl", sh, "--stl", sc)[0], 0)
        antes = hashlib.sha256((self.t / "a.json").read_bytes()).hexdigest()
        rc, out, _ = self.mirar(f, "--stl", sh, "--solo-stl", salida="parcial", json_=False)
        self.assertEqual(rc, 1, out[:900])
        self.assertIn("PARTIAL", out.splitlines()[0])
        self.assertNotIn("change in geometry", out)
        self.assertIn("not evaluable (partial analysis)", out)
        rec = json.loads((self.t / "parcial" / "gcode_fino.json").read_text())
        est = {g["aceptacion"]["estado"] for c in rec["comprobaciones"].values() for g in c["grupos"] if g.get("aceptacion")}
        self.assertEqual(est, {"no evaluable (análisis parcial)"})
        self.assertEqual((rec["puerta"]["aceptados"], rec["puerta"]["caducados"]), ([], []))
        self.assertEqual(hashlib.sha256((self.t / "a.json").read_bytes()).hexdigest(), antes)
        rc, txt = C.orden("aceptados", "--recibo", self.t / "parcial" / "gcode_fino.json", "--aceptados",
                          self.t / "a.json", "--base", self.t)
        self.assertEqual(rc, 0)
        self.assertIn(fid, txt)
        self.assertIn("not evaluable (partial analysis)", txt)
        self.assertNotIn("expired because of", txt)
