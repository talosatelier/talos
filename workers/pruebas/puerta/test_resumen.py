"""El recibo pequeño: siempre < 8000 caracteres, en JSON siempre JSON válido, con el recibo y cómo seguir; sus rutas no
dependen de dónde esté la carpeta (D-020); la tabla, la parte, la línea de niveles y la huella."""

from __future__ import annotations

import json
import re
import tempfile
import time
from pathlib import Path

from talos_trabajadores import puerta as PU

from . import _comun as C


def muchos(nx: int = 20, ny: int = 15, capas: int = 8) -> list:
    """Miles de hallazgos repetidos en una rejilla de nx × ny celdas de 4 × 3 mm: en cada celda una aleta sin cordones
    (paredes «rasgo», falla; de 0,05 a 0,40 mm según la columna) y una ranura (huecos, falla; de 0,10 a 0,28 mm según
    la fila) en todas las capas; detalle y sobra en unas pocas. Unas 30 familias."""
    hs = []
    for i in range(nx):
        for j in range(ny):
            x, y = 1 + 4 * i, 1 + 3 * j
            for c in range(1, capas + 1):
                hs.append(C.pared(c, x + 2.25, y + 0.6, perimetros=0, forma="feature", grosor=0.05 + 0.05 * (i % 8),
                                  largo=0.3, cubierta=0.0, falta_grosor=0.8, rasgo=0.0))
                hs.append(C.hueco(c, x + 0.6, y + 1.25, ancho=round(0.1 + 0.06 * (j % 4), 2), largo=1.4))
    hs += [C.detalle(c, 3, 3, ancho_trozo=1.0, area=1.0) for c in range(1, 4)]
    hs += [C.sobra(c, 50, 2) for c in range(2, 4)] + [C.ancho(5, 30, 20)]
    return hs


_GRANDE: dict = {}


def grande() -> dict:
    if "r" not in _GRANDE:
        _GRANDE["r"] = C.puerta(*muchos())
    return json.loads(json.dumps(_GRANDE["r"]))


@C.requiere_corte
class Acotado(C.ConCarpeta):
    def test_el_resumen_de_miles_de_hallazgos_cabe_en_8000_caracteres_en_texto_y_json(self):
        r = grande()
        self.guardado(r)
        n = sum(c["n_findings"] for c in r["checks"].values())
        self.assertGreater(n, 4000)
        txt, js = PU.resumen_texto(r), PU.resumen_json(r)
        self.assertLess(len(txt), 8000)
        self.assertLess(len(js), 8000)
        self.assertTrue(txt.startswith("GATE ") and "[rc 1]" in txt.splitlines()[0], txt.splitlines()[0])
        j = json.loads(js)
        self.assertEqual(list(j)[0], "verdict")
        n_fam = sum(len(c["families"]) for c in r["checks"].values())
        self.assertGreater(n_fam, 10)
        self.assertEqual((j["code"], len(j["worst"]), j["worst_left_out"], j["receipt"]),
                         (1, 10, n_fam - 10, "rec/fine_gcode.json"))
        self.assertTrue(j["next_commands"])
        self.assertEqual(sum(f["findings"] for f in j["table"]), n)
        self.assertGreaterEqual({(f["check"], f["level"]) for f in j["table"]},
                                {("walls", "fails"), ("gaps", "fails")})

    def test_lo_que_hay_que_mirar_va_en_peores_y_tabla_y_las_zonas_son_solo_las_de_falla(self):
        """Lo dice skill/stages/3-parts.md: un «a mirar» buscado en `zonas` no se encuentra."""
        for ancho, nivel, zonas in ((0.38, "to_review", 0), (0.2, "fails", 1)):
            with self.subTest(nivel=nivel):
                j = json.loads(PU.resumen_json(C.puerta(*[C.hueco(c, 5, 5, ancho=ancho, largo=9.0) for c in range(1, 9)])))
                self.assertEqual([f["level"] for f in j["table"]], [nivel])
                self.assertEqual([f["level"] for f in j["worst"]], [nivel])
                self.assertEqual((len(j["zones"]), j["n_failing_zones"]), (zonas, zonas))

    def test_el_resumen_es_el_mismo_desde_una_ruta_corta_y_desde_una_larga(self):
        r = grande()
        salidas = []
        with tempfile.TemporaryDirectory(prefix="p_") as corta, tempfile.TemporaryDirectory(prefix="p_" + "x" * 150) as d:
            larga = Path(d) / ("y" * 100) / ("z" * 100)
            for base in (Path(corta), larga):
                rec = PU.guardar(json.loads(json.dumps(r)), base / "trabajo" / "pieza", base=base, reloj=C.reloj)
                out = []
                for como in ("--json", None):
                    rc, s = C.orden("summary", rec, "--base", base, *([como] if como else []))
                    self.assertEqual(rc, 1)
                    out.append(s)
                salidas.append(out)
                self.assertNotIn(str(base), out[0] + out[1])
        self.assertEqual(salidas[0], salidas[1])
        j = json.loads(salidas[0][0])
        self.assertEqual((len(j["worst"]), j["receipt"]), (10, "trabajo/pieza/fine_gcode.json"))

    def test_salida_acotada_es_siempre_json_valido_y_lleva_el_recibo(self):
        r = C.puerta(C.pared(1, 2, 2))
        r["parts_not_inspected"] = ["parte_" + "n" * 400 + str(i) for i in range(60)]
        r["warnings"] = ["aviso " + "a" * 3000] * 30
        PU.evaluar(r, [], reloj=C.reloj)
        r["_ruta_recibo"] = "x/" + "r" * 300 + "/fine_gcode.json"
        js = PU.resumen_json(r)
        self.assertLess(len(js), 8000)
        self.assertEqual(json.loads(js)["receipt"], r["_ruta_recibo"])
        txt = PU.resumen_texto(r)
        self.assertIn("Complete receipt", txt)
        self.assertLess(len(txt), 8000)
        r["gate"]["line"] = "PUERTA " + "w" * 20000
        js = PU.resumen_json(r)
        self.assertLess(len(js), 8000)
        self.assertIn("(long strings cut short to fit in 8000 characters)", json.loads(js)["verdict"])

    def test_un_valor_enorme_en_proceso_json_da_2_con_json_valido_que_lleva_el_recibo(self):
        f, s = C.cubo_3mf(self.t)
        (self.t / "p.json").write_text(json.dumps({"rules": [{"rule": "excess_level", "value": "to_review " + "y" * 12000}]}))
        rc, out, j = self.mirar(f, "--process", self.t / "p.json")
        self.assertEqual(rc, 2)
        self.assertLess(len(out), 8000)
        self.assertEqual(j["receipt"], "s/fine_gcode.json")
        rc, txt, _ = self.mirar(f, "--process", self.t / "p.json", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("Complete receipt: s/fine_gcode.json", txt)
        self.assertLess(len(txt), 8000)


@C.requiere_corte
class Contenido(C.ConCarpeta):
    def test_resumen_no_repite_la_parte_si_solo_hay_una_y_si_hay_varias_si(self):
        r = C.puerta(*[C.hueco(c, 5, 5, ancho=0.2) for c in range(1, 4)])
        L = [x for x in PU.resumen_texto(r).splitlines() if re.match(r"\s*\d+\. F-", x)]
        self.assertTrue(L and not any(" cubo:" in x for x in L), L)
        self.assertEqual(json.loads(PU.resumen_json(r))["input"]["component_part"], "cubo")
        r = C.recibo(*[C.hueco(c, 5, 5, ancho=0.2, pieza=p) for c in range(1, 4) for p in ("a", "b")])
        r["inputs"]["parts"] = [{"name": "a"}, {"name": "b"}]
        r = PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj)
        L = [x for x in PU.resumen_texto(r).splitlines() if re.match(r"\s*\d+\. F-", x)]
        self.assertTrue(any(" a:" in x or " b:" in x for x in L), L)

    def test_tabla_de_texto_sin_columna_del_analisis_y_en_json_veredicto_crudo(self):
        r = C.puerta(C.pared(1, 2, 2))
        txt = PU.resumen_texto(r)
        self.assertNotIn("(analysis)", txt)
        cab = next(x for x in txt.splitlines() if x.startswith("check "))
        self.assertRegex(cab, r"findings\s+accepted\s+count")
        tabla = json.loads(PU.resumen_json(r))["table"]
        self.assertTrue(tabla)
        for f in tabla:
            self.assertEqual([k for k in f if "verdict" in k], ["raw_verdict"])

    def test_linea_de_niveles_corta_y_umbrales_solo_en_json_y_recibo(self):
        r = C.puerta(C.pared(1, 2, 2))
        txt = PU.resumen_texto(r)
        L = [x for x in txt.splitlines() if x.startswith("Levels:")]
        self.assertEqual(L, ["Levels: Claude's proposal, not confirmed by the owner (detail: python -m "
                             "talos_trabajadores.puerta explain rules)"])
        self.assertNotIn("thresholds {", txt)
        self.assertNotIn("bead_resolution_corner", txt)
        self.assertTrue(json.loads(PU.resumen_json(r))["level_criteria"]["thresholds_mm"]["bead_resolution_corner"])
        self.assertTrue(r["gate"]["level_criteria"]["thresholds_mm"])

    def test_las_tres_partes_de_la_huella_a_la_vista_y_sin_huella_si_no_es_evaluable(self):
        txt = PU.resumen_texto(C.puerta())
        self.assertRegex(txt, r"fingerprint: geometry [0-9a-f]{12} process [0-9a-f]{12} settings [0-9a-f]{12}")
        lineas = [GC_loop for GC_loop in C.GC.loop(100, 100, 110, 110)]
        lineas[0] = "; FEATURE: Flush"
        f, _ = C.cubo_3mf(self.t, capas=3, lineas_capa=lambda n: lineas)
        rc, out, _ = self.mirar(f, json_=False)
        l3 = next(x for x in out.splitlines() if x.startswith("3MF:"))
        self.assertEqual(rc, 2)
        self.assertIn("no fingerprint (not evaluable)", l3)
        self.assertNotIn("earlier than 2.2.0", out)

    def test_ni_el_recibo_ni_el_resumen_llevan_rutas_del_equipo(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3)
        rc, out, j = self.mirar(f, "--stl", s)
        self.assertEqual(rc, 1)
        rec = json.loads((self.t / "s" / "fine_gcode.json").read_text())
        prefijos = (str(self.t), str(Path.home()), str(C.RAIZ))
        self.assertEqual(C.rutas_absolutas(rec, prefijos), [])
        self.assertEqual(C.rutas_absolutas(j, prefijos), [])
        self.assertEqual(set(rec["inputs"]["3mf"]), {"path", "sha256"})            # and no other path
        self.assertEqual((rec["gate"]["receipt"], rec["gate"]["accepted_file"], j["process"]),
                         ("s/fine_gcode.json", "a.json", "s/process.json"))
        self.assertTrue(all("s/fine_gcode.json" in x for x in j["next_commands"]))
        # fuera de la base: solo el nombre
        rc, out = C.orden("inspect", "--3mf", f, "--output", self.t / "s2", "--accepted", self.t / "a.json", "--base",
                          self.t / "otra", "--json")
        j = json.loads(out)
        self.assertEqual((j["receipt"], j["input"]["3mf"], j["accepted_file"]),
                         ("fine_gcode.json", "bloques.3mf", "a.json"))

    def test_resumen_de_un_recibo_guardado_no_recalcula_y_tarda_poco(self):
        r = grande()
        rec = self.guardado(r)
        t0 = time.time()
        rc, j = self.resumen(rec)
        dt = time.time() - t0
        self.assertEqual(rc, 1)
        self.assertLess(dt, 15.0, dt)       # medido ~1,5 s en el portátil (incluye leer el JSON); ~10×
