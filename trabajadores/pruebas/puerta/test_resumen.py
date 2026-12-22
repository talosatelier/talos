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
                hs.append(C.pared(c, x + 2.25, y + 0.6, perimetros=0, forma="rasgo", grosor=0.05 + 0.05 * (i % 8),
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
        n = sum(c["n_hallazgos"] for c in r["comprobaciones"].values())
        self.assertGreater(n, 4000)
        txt, js = PU.resumen_texto(r), PU.resumen_json(r)
        self.assertLess(len(txt), 8000)
        self.assertLess(len(js), 8000)
        self.assertTrue(txt.startswith("PUERTA ") and "[rc 1]" in txt.splitlines()[0], txt.splitlines()[0])
        j = json.loads(js)
        self.assertEqual(list(j)[0], "veredicto")
        n_fam = sum(len(c["familias"]) for c in r["comprobaciones"].values())
        self.assertGreater(n_fam, 10)
        self.assertEqual((j["codigo"], len(j["peores"]), j["peores_fuera"], j["recibo"]),
                         (1, 10, n_fam - 10, "rec/gcode_fino.json"))
        self.assertTrue(j["seguir"])
        self.assertEqual(sum(f["hallazgos"] for f in j["tabla"]), n)
        self.assertGreaterEqual({(f["comprobacion"], f["nivel"]) for f in j["tabla"]},
                                {("paredes", "falla"), ("huecos", "falla")})

    def test_lo_que_hay_que_mirar_va_en_peores_y_tabla_y_las_zonas_son_solo_las_de_falla(self):
        """Lo dice habilidad/etapas/3-piezas.md: un «a mirar» buscado en `zonas` no se encuentra."""
        for ancho, nivel, zonas in ((0.38, "a_mirar", 0), (0.2, "falla", 1)):
            with self.subTest(nivel=nivel):
                j = json.loads(PU.resumen_json(C.puerta(*[C.hueco(c, 5, 5, ancho=ancho, largo=9.0) for c in range(1, 9)])))
                self.assertEqual([f["nivel"] for f in j["tabla"]], [nivel])
                self.assertEqual([f["nivel"] for f in j["peores"]], [nivel])
                self.assertEqual((len(j["zonas"]), j["n_zonas_falla"]), (zonas, zonas))

    def test_el_resumen_es_el_mismo_desde_una_ruta_corta_y_desde_una_larga(self):
        r = grande()
        salidas = []
        with tempfile.TemporaryDirectory(prefix="p_") as corta, tempfile.TemporaryDirectory(prefix="p_" + "x" * 150) as d:
            larga = Path(d) / ("y" * 100) / ("z" * 100)
            for base in (Path(corta), larga):
                rec = PU.guardar(json.loads(json.dumps(r)), base / "trabajo" / "pieza", base=base, reloj=C.reloj)
                out = []
                for como in ("--json", None):
                    rc, s = C.orden("resumen", rec, "--base", base, *([como] if como else []))
                    self.assertEqual(rc, 1)
                    out.append(s)
                salidas.append(out)
                self.assertNotIn(str(base), out[0] + out[1])
        self.assertEqual(salidas[0], salidas[1])
        j = json.loads(salidas[0][0])
        self.assertEqual((len(j["peores"]), j["recibo"]), (10, "trabajo/pieza/gcode_fino.json"))

    def test_salida_acotada_es_siempre_json_valido_y_lleva_el_recibo(self):
        r = C.puerta(C.pared(1, 2, 2))
        r["partes_sin_mirar"] = ["parte_" + "n" * 400 + str(i) for i in range(60)]
        r["avisos"] = ["aviso " + "a" * 3000] * 30
        PU.evaluar(r, [], reloj=C.reloj)
        r["_ruta_recibo"] = "x/" + "r" * 300 + "/gcode_fino.json"
        js = PU.resumen_json(r)
        self.assertLess(len(js), 8000)
        self.assertEqual(json.loads(js)["recibo"], r["_ruta_recibo"])
        txt = PU.resumen_texto(r)
        self.assertIn("Recibo completo", txt)
        self.assertLess(len(txt), 8000)
        r["puerta"]["linea"] = "PUERTA " + "w" * 20000
        js = PU.resumen_json(r)
        self.assertLess(len(js), 8000)
        self.assertIn("(cadenas largas recortadas para caber en 8000 caracteres)", json.loads(js)["veredicto"])

    def test_un_valor_enorme_en_proceso_json_da_2_con_json_valido_que_lleva_el_recibo(self):
        f, s = C.cubo_3mf(self.t)
        (self.t / "p.json").write_text(json.dumps({"reglas": [{"regla": "nivel_sobra", "valor": "a_mirar " + "y" * 12000}]}))
        rc, out, j = self.mirar(f, "--proceso", self.t / "p.json")
        self.assertEqual(rc, 2)
        self.assertLess(len(out), 8000)
        self.assertEqual(j["recibo"], "s/gcode_fino.json")
        rc, txt, _ = self.mirar(f, "--proceso", self.t / "p.json", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("Recibo completo: s/gcode_fino.json", txt)
        self.assertLess(len(txt), 8000)


@C.requiere_corte
class Contenido(C.ConCarpeta):
    def test_resumen_no_repite_la_parte_si_solo_hay_una_y_si_hay_varias_si(self):
        r = C.puerta(*[C.hueco(c, 5, 5, ancho=0.2) for c in range(1, 4)])
        L = [x for x in PU.resumen_texto(r).splitlines() if re.match(r"\s*\d+\. F-", x)]
        self.assertTrue(L and not any(" cubo:" in x for x in L), L)
        self.assertEqual(json.loads(PU.resumen_json(r))["entrada"]["parte"], "cubo")
        r = C.recibo(*[C.hueco(c, 5, 5, ancho=0.2, pieza=p) for c in range(1, 4) for p in ("a", "b")])
        r["entradas"]["partes"] = [{"nombre": "a"}, {"nombre": "b"}]
        r = PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj)
        L = [x for x in PU.resumen_texto(r).splitlines() if re.match(r"\s*\d+\. F-", x)]
        self.assertTrue(any(" a:" in x or " b:" in x for x in L), L)

    def test_tabla_de_texto_sin_columna_del_analisis_y_en_json_veredicto_crudo(self):
        r = C.puerta(C.pared(1, 2, 2))
        txt = PU.resumen_texto(r)
        self.assertNotIn("(análisis)", txt)
        cab = next(x for x in txt.splitlines() if x.startswith("comprobación"))
        self.assertRegex(cab, r"hallazgos\s+aceptados\s+cuentan")
        tabla = json.loads(PU.resumen_json(r))["tabla"]
        self.assertTrue(tabla and all("veredicto_crudo" in f and "veredicto_analisis" not in f for f in tabla))

    def test_linea_de_niveles_corta_y_umbrales_solo_en_json_y_recibo(self):
        r = C.puerta(C.pared(1, 2, 2))
        txt = PU.resumen_texto(r)
        L = [x for x in txt.splitlines() if x.startswith("Niveles:")]
        self.assertEqual(L, ["Niveles: propuesta de Claude, sin confirmar por Ale (detalle: python -m "
                             "talos_trabajadores.puerta explicar reglas)"])
        self.assertNotIn("umbrales {", txt)
        self.assertNotIn("resolucion_cordon_esquina", txt)
        self.assertTrue(json.loads(PU.resumen_json(r))["criterio_niveles"]["umbrales_mm"]["resolucion_cordon_esquina"])
        self.assertTrue(r["puerta"]["criterio_niveles"]["umbrales_mm"])

    def test_las_tres_partes_de_la_huella_a_la_vista_y_sin_huella_si_no_es_evaluable(self):
        txt = PU.resumen_texto(C.puerta())
        self.assertRegex(txt, r"huella geometría [0-9a-f]{12} proceso [0-9a-f]{12} ajustes [0-9a-f]{12}")
        lineas = [GC_loop for GC_loop in C.GC.loop(100, 100, 110, 110)]
        lineas[0] = "; FEATURE: Flush"
        f, _ = C.cubo_3mf(self.t, capas=3, lineas_capa=lambda n: lineas)
        rc, out, _ = self.mirar(f, json_=False)
        l3 = next(x for x in out.splitlines() if x.startswith("3MF:"))
        self.assertEqual(rc, 2)
        self.assertIn("sin huella (no evaluable)", l3)
        self.assertNotIn("anterior a 2.2.0", out)

    def test_ni_el_recibo_ni_el_resumen_llevan_rutas_del_equipo(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3)
        rc, out, j = self.mirar(f, "--stl", s)
        self.assertEqual(rc, 1)
        rec = json.loads((self.t / "s" / "gcode_fino.json").read_text())
        prefijos = (str(self.t), str(Path.home()), str(C.RAIZ))
        self.assertEqual(C.rutas_absolutas(rec, prefijos), [])
        self.assertEqual(C.rutas_absolutas(j, prefijos), [])
        self.assertNotIn("ruta_absoluta", rec["entradas"]["3mf"])
        self.assertEqual((rec["puerta"]["recibo"], rec["puerta"]["aceptados_fichero"], j["proceso"]),
                         ("s/gcode_fino.json", "a.json", "s/proceso.json"))
        self.assertTrue(all("s/gcode_fino.json" in x for x in j["seguir"]))
        # fuera de la base: solo el nombre
        rc, out = C.orden("mirar", "--3mf", f, "--salida", self.t / "s2", "--aceptados", self.t / "a.json", "--base",
                          self.t / "otra", "--json")
        j = json.loads(out)
        self.assertEqual((j["recibo"], j["entrada"]["3mf"], j["aceptados_fichero"]),
                         ("gcode_fino.json", "bloques.3mf", "a.json"))

    def test_resumen_de_un_recibo_guardado_no_recalcula_y_tarda_poco(self):
        r = grande()
        rec = self.guardado(r)
        t0 = time.time()
        rc, j = self.resumen(rec)
        dt = time.time() - t0
        self.assertEqual(rc, 1)
        self.assertLess(dt, 15.0, dt)       # medido ~1,5 s en el portátil (incluye leer el JSON); ~10×
