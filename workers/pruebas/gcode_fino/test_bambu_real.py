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
    e = r["entradas"]["stl"][0]
    if parte is None:
        return e["desplazamiento_a_cama"]
    import trimesh
    lo = trimesh.load_mesh(str(stl)).bounds[0]
    p = next(p for p in r["entradas"]["partes"] if p.get("parte_3mf") == parte)
    return [round(float(a - b), 4) for a, b in zip(p["caja_cama"][0], lo)]


@C.requiere_bambu
@C.requiere_corte
class Trio(C.ConLaminado):
    """cubo_20 + pared_1_0 + hueco_0_20 como partes de un objeto (20 capas de 0,2)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("cubo_20", "pared_1_0", "hueco_0_20"))
        cls.stl = {Path(s).stem: s for s in cls.lam["stl"]}
        cls.res = analizar(cls.lam["3mf"], cls.lam["stl"], base=cls.lam["carpeta"])

    def mutado(self, nombre: str, cambio) -> Path:
        return MU.cambiar_gcode(self.lam["3mf"], self.lam["carpeta"] / f"{nombre}.3mf", cambio)

    def test_el_recibo_lleva_version_hashes_ajustes_y_hallazgos_completos(self):
        r = self.res
        self.assertEqual(r["procede_de"], "gcode_fino 2.5.0")
        self.assertIs(r["gcode"]["md5_coincide"], True)
        self.assertEqual(r["ajustes_leidos"]["line_width"], "0.42")
        self.assertEqual(r["capas"]["total"], 20)
        for k, c in r["comprobaciones"].items():
            self.assertIn(c["veredicto"], ("pasa", "falla"))
            self.assertEqual(c["n_hallazgos"], len(c["hallazgos"]))
            self.assertEqual(c["capas_miradas"], 20)
            for h in c["hallazgos"]:
                self.assertTrue(set(h) >= {"regla", "umbral", "medido", "unidad", "capa", "z", "xy", "pieza",
                                           "tipo_de_linea", "detalle"}, h)
        self.assertTrue(all(len(s["sha256"]) == 64 for s in r["entradas"]["stl"]))
        self.assertEqual(C.rutas_absolutas(r, (str(self.tmp), str(Path.home()))), [])

    def test_avisa_de_la_pared_de_1_0_en_todas_sus_capas_y_del_hueco_de_0_20_abierto(self):
        r = self.res
        self.assertEqual(r["codigo"], 1, r["mensaje"])
        self.assertEqual(capas_con(r, "paredes", "pared_1_0"), set(range(1, 21)))
        self.assertFalse(de(r, "paredes", "cubo_20"))
        hs = de(r, "huecos", "hueco_0_20")
        self.assertEqual({h["capa"] for h in hs}, set(range(1, 16)))
        self.assertTrue(all(h["detalle"]["estado"] == "abierto" and h["medido"] == 0 for h in hs), hs[0])
        self.assertTrue(all(abs(h["detalle"]["ancho_hueco_mm"] - 0.2) < 0.005 for h in hs))

    def test_la_pared_de_1_0_dice_cordones_y_grosor(self):
        h = de(self.res, "paredes", "pared_1_0")[5]
        self.assertEqual((h["umbral"], h["unidad"]), (3, "cordones"))
        self.assertLess(h["medido"], 3)
        self.assertAlmostEqual(h["detalle"]["grosor_cad_mm"], 1.0, delta=0.05)
        self.assertTrue(-10 <= h["xy"][0] <= 10 and 15 <= h["xy"][1] <= 16, h["xy"])

    def test_sin_mutar_no_da_sobra_ni_detalle_ni_detalle_z(self):
        for k in ("sobra", "detalle", "detalle_z"):
            self.assertEqual(self.res["comprobaciones"][k]["veredicto"], "pasa", self.res["comprobaciones"][k])

    def test_el_cubo_solo_pasa_y_en_el_trio_con_solo_stl_pasa_pero_parcial(self):
        cubo = self.laminar(("cubo_20",))
        r = analizar(cubo["3mf"], cubo["stl"])
        self.assertEqual((r["codigo"], r["completo"]), (0, True), r["mensaje"])
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]], solo_stl=True)
        self.assertEqual((r["codigo"], r["completo"]), (0, False), r["mensaje"])
        self.assertIn("PARTIAL: pieces not checked: pared_1_0, hueco_0_20", r["mensaje"])
        self.assertIn("PARTIAL: pieces not checked", texto(r))

    def test_la_pieza_va_desplazada_del_stl_a_la_cama_y_el_recibo_dice_cuanto(self):
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]], solo_colocar=True)
        e = r["entradas"]["stl"][0]
        parte = next(p for p in r["entradas"]["partes"] if p["nombre"] == "cubo_20")
        esperado = [round(a - b, 4) for a, b in zip(parte["caja_cama"][0], (-40.0, 0.0, 0.0))]
        self.assertEqual(e["desplazamiento_a_cama"], esperado)
        self.assertGreater(abs(esperado[0]) + abs(esperado[1]), 10)
        self.assertEqual(e["casa_por"], "vertices")

    def test_una_parte_sin_stl_se_mira_con_su_malla_y_sin_stl_se_miran_todas(self):
        r = analizar(self.lam["3mf"], [self.stl["cubo_20"]])
        partes = {p["nombre"]: p for p in r["entradas"]["partes"]}
        self.assertEqual(set(partes), {"cubo_20", "pared_1_0", "hueco_0_20"})
        self.assertTrue(partes["hueco_0_20"]["cad"].startswith("mesh from the 3MF"))
        self.assertTrue(partes["cubo_20"]["cad"].startswith("STL"))
        self.assertEqual((r["codigo"], r["completo"]), (1, True), r["mensaje"])
        self.assertTrue(de(r, "paredes", "pared_1_0") and de(r, "huecos", "hueco_0_20"))
        r = analizar(self.lam["3mf"], [])
        self.assertEqual({p["nombre"] for p in r["entradas"]["partes"]}, {"cubo_20", "pared_1_0", "hueco_0_20"})
        self.assertTrue(de(r, "paredes", "pared_1_0"))
        self.assertEqual(analizar(self.lam["3mf"], [], solo_stl=True)["codigo"], 2)

    def test_capas_pedidas_es_parcial_y_solo_las_mira_a_ellas(self):
        r = analizar(self.lam["3mf"], self.lam["stl"], capas=(5, 7))
        self.assertFalse(r["completo"])
        self.assertEqual(r["capas"]["miradas"], [5, 6, 7])
        self.assertTrue(all(5 <= h["capa"] <= 7 for c in r["comprobaciones"].values() for h in c["hallazgos"]))

    def test_cordones_borrados_en_un_circulo_del_contorno_salen_en_detalle_en_esas_capas(self):
        d = desplazamiento(self.lam, self.stl["cubo_20"])
        m = MU.borrar_circulo(self.lam["3mf"], self.lam["carpeta"] / "circulo.3mf", centro=(-40.0, 10.0), radio=1.5,
                              capas=range(8, 13), desplaza=d)
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["codigo"], 1)
        hs = [h for h in de(r, "detalle", "cubo_20") if abs(h["xy"][0] + 40) < 2 and abs(h["xy"][1] - 10) < 2]
        self.assertEqual({h["capa"] for h in hs}, set(range(8, 13)), [(h["capa"], h["xy"]) for h in hs])

    def test_un_cordon_que_cruza_el_hueco_en_una_capa_lo_suelda_solo_en_esa(self):
        d = desplazamiento(self.lam, self.stl["cubo_20"])
        m = MU.soldar(self.lam["3mf"], self.lam["carpeta"] / "soldado.3mf", 6, (0.1, 1.0), (0.1, 4.0), ancho=0.45,
                      desplaza=d)
        hs = {h["capa"]: h for h in de(analizar(m, self.lam["stl"]), "huecos", "hueco_0_20")}
        self.assertGreater(hs[6]["medido"], 2.5)
        self.assertNotEqual(hs[6]["detalle"]["estado"], "abierto")
        self.assertTrue(all(h["medido"] == 0 for c, h in hs.items() if c != 6))

    def test_un_ancho_bajado_a_0_05_en_una_capa_sale_en_anchos(self):
        m = MU.bajar_ancho(self.lam["3mf"], self.lam["carpeta"] / "ancho.3mf", 10, 0.05)
        r = analizar(m, [self.stl["cubo_20"]])
        hs = r["comprobaciones"]["anchos"]["hallazgos"]
        self.assertEqual(r["codigo"], 1)
        self.assertTrue(any(h["capa"] == 10 and h["medido"] == 0.05 for h in hs), hs[:3])

    def test_una_capa_corrida_0_15_o_0_19_sale_en_detalle_por_un_lado_y_en_sobra_por_el_otro(self):
        for dx in (0.15, 0.19):
            with self.subTest(dx=dx):
                m = correr_x(self.lam["3mf"], self.lam["carpeta"] / f"corrida_{dx}.3mf", set(range(8, 13)), dx)
                r = analizar(m, self.lam["stl"])
                det = [h for h in de(r, "detalle", "cubo_20") if h["detalle"]["area_mm2"] > 0.5]
                sob = [h for h in de(r, "sobra", "cubo_20") if h["detalle"]["area_mm2"] > 0.5]
                self.assertEqual({h["capa"] for h in det}, set(range(8, 13)))
                self.assertEqual({h["capa"] for h in sob}, set(range(8, 13)))
                self.assertTrue(all(h["medido"] >= 0.14 for h in det + sob), [h["medido"] for h in det + sob])
                self.assertLess(min(h["xy"][0] for h in det), min(h["xy"][0] for h in sob))
        u = r["umbrales"]
        self.assertEqual(u["tolerancia_efectiva_detalle"]["valor"], 0.1)
        self.assertEqual(u["tolerancia_sobra"]["valor"], 0.1)
        self.assertIn("xy_contour_compensation", u["tolerancia_sobra"]["origen"])

    def test_sin_min_bead_width_en_la_cabecera_paredes_queda_sin_mirar_y_el_codigo_es_2(self):
        m = self.mutado("sin_min_bead", lambda g: re.sub(r"^; min_bead_width = .*\n", "", g, flags=re.M))
        r = analizar(m, self.lam["stl"])
        self.assertEqual(r["comprobaciones"]["paredes"]["veredicto"], "no_evaluado")
        self.assertEqual(r["codigo"], 2)
        self.assertIn("paredes not checked", r["mensaje"])

    def test_m82_tras_el_primer_cambio_de_capa_es_no_evaluable(self):
        m = self.mutado("m82", lambda g: g.replace("; CHANGE_LAYER\n", "; CHANGE_LAYER\nM82\n", 1))
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["codigo"], 2)
        self.assertIn("M82", r["mensaje"])

    def test_una_feature_renombrada_o_sin_line_width_es_no_evaluable(self):
        m = self.mutado("feature", lambda g: g.replace("; FEATURE: Outer wall", "; FEATURE: Pared exterior"))
        r = analizar(m, [self.stl["cubo_20"]])
        self.assertEqual(r["codigo"], 2)
        self.assertIn("Pared exterior", r["mensaje"])
        m = self.mutado("sin_lw", lambda g: re.sub(r"^; LINE_WIDTH: .*\n", "", g, flags=re.M))
        self.assertEqual(analizar(m, [self.stl["cubo_20"]])["codigo"], 2)

    def test_3mf_truncado_proyecto_sin_g_code_stl_que_no_existe_y_stl_de_otra_pieza_dan_2(self):
        datos = self.lam["3mf"].read_bytes()
        corto = self.lam["carpeta"] / "truncado.3mf"
        corto.write_bytes(datos[: len(datos) * 6 // 10])
        self.assertEqual(analizar(corto, [self.stl["cubo_20"]])["codigo"], 2)
        r = analizar(self.neutro, [self.stl["cubo_20"]])
        self.assertEqual(r["codigo"], 2)
        self.assertIn("G-code", r["mensaje"])
        self.assertEqual(analizar(self.lam["3mf"], [self.tmp / "no_existe.stl"])["codigo"], 2)
        import trimesh
        m = trimesh.load_mesh(str(self.stl["cubo_20"]))
        m.apply_scale(1.01)
        m.export(self.lam["carpeta"] / "cubo_20_escalado.stl")
        self.assertEqual(analizar(self.lam["3mf"], [self.lam["carpeta"] / "cubo_20_escalado.stl"])["codigo"], 2)

    def test_la_orden_deja_texto_y_json_y_sale_con_1(self):
        out = self.lam["carpeta"] / "orden"
        r = subprocess.run([sys.executable, "-m", "talos_trabajadores.gcode_fino", "--3mf", str(self.lam["3mf"]),
                            "--stl", str(self.stl["cubo_20"]), "--stl", str(self.stl["pared_1_0"]), "--salida", str(out),
                            "--json"], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 1, r.stderr)
        j = json.loads((out / "gcode_fino.json").read_text(encoding="utf-8"))
        self.assertEqual(j["codigo"], 1)
        self.assertGreaterEqual((out / "gcode_fino.txt").read_text(encoding="utf-8").count("paredes"), 1)

    def test_con_el_extruder_offset_de_serie_del_x1c_el_g_code_se_lleva_a_la_cama_y_el_cubo_pasa(self):
        """X1C de serie: extruder_offset 0x2, el G-code sale 2 mm más abajo en y; el análisis lo suma. Control: 0x0."""
        for cambios, valor in (({}, [0.0, 2.0]), ({"extruder_offset": "0x0"}, [0.0, 0.0])):
            with self.subTest(cambios=cambios):
                lam = self.laminar(("cubo_20",), cambios)
                r = analizar(lam["3mf"], lam["stl"])
                self.assertEqual(r["ajustes_leidos"]["laminador"], "BambuStudio 02.08.02.61")
                self.assertEqual(r["ajustes_leidos"]["extruder_offset"], cambios.get("extruder_offset", "0x2"))
                self.assertEqual(r["umbrales"]["desplazamiento_extrusor"]["valor"], valor)
                self.assertEqual(r["codigo"], 0, r["mensaje"])


@C.requiere_bambu
@C.requiere_corte
class ExtrusorDeSerie(C.ConLaminado):
    """Proyecto neutro de cada impresora sin forzar nada (ni FIJOS): X1C y P1S traen extruder_offset 0x2 (el G-code
    sale 2 mm más abajo en y que la malla del 3MF) y el A1, 0x0. Con 0x0 forzado en X1C y P1S, los mismos hallazgos."""
    IMPRESORAS = {"x1c": "Bambu Lab X1 Carbon 0.4 nozzle", "p1s": "Bambu Lab P1S 0.4 nozzle",
                  "a1": "Bambu Lab A1 0.4 nozzle"}
    DE_SERIE = {"x1c": "0x2", "p1s": "0x2", "a1": "0x0"}
    CASOS = {"cubo_20": ("cubo_20",), "pared_1_0": ("pared_1_0",), "trio": ("cubo_20", "pared_1_0", "hueco_0_20")}
    ESPERADO = {"cubo_20": {}, "pared_1_0": {"paredes": 20}, "trio": {"paredes": 20, "huecos": 15}}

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
                    self.assertTrue(self.IMPRESORAS[k].startswith(r["ajustes_leidos"]["printer_model"]))
                    self.assertEqual(r["ajustes_leidos"]["extruder_offset"], self.DE_SERIE[k])
                    u = r["umbrales"]["desplazamiento_extrusor"]
                    self.assertEqual(u["valor"], [0.0, 2.0] if self.DE_SERIE[k] == "0x2" else [0.0, 0.0])
                    self.assertTrue(u["origen"].startswith("header extruder_offset"), u["origen"])
                    self.assertEqual(r["codigo"], 1 if esperado else 0, r["mensaje"])
                    self.assertEqual({c: v["n_hallazgos"] for c, v in r["comprobaciones"].items()},
                                     {c: esperado.get(c, 0) for c in r["comprobaciones"]})

    def test_con_el_offset_de_serie_y_con_0x0_forzado_salen_los_mismos_hallazgos_en_el_mismo_sitio(self):
        """Mismos veredictos, cuántos por comprobación y sitio en el CAD (xy, z_cad) a 1e-3 mm; xy_cama también,
        porque el análisis ya da la cama del 3MF, no la del G-code."""
        for k in ("x1c", "p1s"):
            for caso in self.CASOS:
                with self.subTest(impresora=k, caso=caso):
                    a, b = self.res[k, caso, False], self.res[k, caso, True]
                    self.assertEqual(b["umbrales"]["desplazamiento_extrusor"]["valor"], [0.0, 0.0])
                    for c in a["comprobaciones"]:
                        ca, cb = a["comprobaciones"][c], b["comprobaciones"][c]
                        self.assertEqual((ca["veredicto"], ca["n_hallazgos"]), (cb["veredicto"], cb["n_hallazgos"]), c)
                        sitio = lambda h: (h["capa"], h["pieza"], *h["xy"], h["z_cad"], *h["xy_cama"])  # noqa: E731
                        for ha, hb in zip(sorted(map(sitio, ca["hallazgos"])), sorted(map(sitio, cb["hallazgos"]))):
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
                self.assertEqual(capas_con(r, "paredes", "pared_1_0"), set(range(1, 26)))
                self.assertEqual(capas_con(r, "paredes", "pared_0_6"), set(range(1, 26)))
                self.assertTrue(all(h["capa"] == 1 and h["detalle"]["perimetros_completos"] == 2 and
                                    h["detalle"]["rellenos"] >= 1 for h in de(r, "paredes", "pared_2_0")))

    def test_con_relleno_cuenta_la_pared_de_2_0_tampoco_avisa(self):
        lam = self.laminar(("banco_rasgos",))
        r = analizar(lam["3mf"], lam["stl"], relleno_cuenta=True)
        self.assertIs(r["umbrales"]["relleno_cuenta"]["valor"], True)
        self.assertFalse(de(r, "paredes", "pared_2_0"))

    def test_los_huecos_de_0_1_y_0_2_salen_abiertos_en_todas_sus_capas_y_el_de_0_6_no_es_hallazgo(self):
        for v, r in self.res.items():
            for n, w in (("hueco_0_1", 0.1), ("hueco_0_2", 0.2)):
                with self.subTest(variante=v, hueco=n):
                    hs = de(r, "huecos", n)
                    self.assertEqual({h["capa"] for h in hs}, set(range(1, 16)))
                    self.assertTrue(all(h["detalle"]["estado"] == "abierto" and h["medido"] == 0 for h in hs))
                    self.assertTrue(all(abs(h["detalle"]["ancho_hueco_mm"] - w) < 0.03 for h in hs))
            self.assertFalse(de(r, "huecos", "hueco_0_6"))

    def test_el_pasador_de_0_3_sale_en_detalle_y_el_de_1_2_no(self):
        self.assertEqual(capas_con(self.res["clasico"], "detalle", "pasador_0_3"), set(range(6, 21)))
        self.assertGreaterEqual(len(capas_con(self.res["arachne_pie0"], "detalle", "pasador_0_3")), 9)
        for v, r in self.res.items():
            self.assertFalse(de(r, "detalle", "pasador_1_2"), v)

    def test_sin_falsos_positivos_de_detalle_en_paredes_huecos_puente_y_voladizo(self):
        for v, r in self.res.items():
            for n in ("pared_2_0", "hueco_0_1", "hueco_0_2", "hueco_0_6", "puente_20", "voladizo_10"):
                with self.subTest(variante=v, pieza=n):
                    self.assertFalse(de(r, "detalle", n))

    def test_del_cono_solo_puede_salir_la_punta(self):
        for v, r in self.res.items():
            self.assertTrue(all(h["capa"] <= 2 for h in de(r, "detalle", "cono_30")), (v, de(r, "detalle", "cono_30")))

    def test_la_punta_de_la_cuna_queda_sin_extruir_en_todas_sus_capas(self):
        for v, r in self.res.items():
            with self.subTest(variante=v):
                hs = de(r, "detalle", "cuna")
                self.assertEqual({h["capa"] for h in hs}, set(range(1, 16)))
                self.assertTrue(all(36 <= h["xy"][0] <= 40 and abs(h["xy"][1] - 21) < 0.5 for h in hs))
                self.assertTrue(all(h["medido"] is not None and h["medido"] > 0.1 for h in hs))

    def test_en_la_punta_de_la_cuna_salen_lineas_de_menos_de_media_boquilla_con_su_tipo(self):
        hs = de(self.res["clasico"], "anchos", "cuna")
        self.assertEqual({h["capa"] for h in hs}, set(range(1, 16)))
        self.assertTrue(all(h["tipo_de_linea"] == "Gap infill" and h["medido"] < 0.15 for h in hs), hs[:2])

    def test_la_muesca_de_0_01_por_0_1_es_ruido_y_se_cuenta_aparte(self):
        for v, r in self.res.items():
            with self.subTest(variante=v):
                u, c = r["umbrales"], r["comprobaciones"]["huecos"]
                self.assertAlmostEqual(u["ancho_hueco_ruido"]["valor"], 0.024)
                self.assertIn("resolution", u["ancho_hueco_ruido"]["origen"])
                self.assertAlmostEqual(u["largo_hueco_ruido"]["valor"], 0.12)
                self.assertGreaterEqual(c["descartados_por_ruido"], 15)
                self.assertLess(c["descartados_ancho_max_mm"], 0.024)
                self.assertLess(c["descartados_largo_max_mm"], 0.12)
                self.assertFalse(de(r, "huecos", "muesca_ruido"))
                self.assertFalse([h for h in c["hallazgos"] if h["detalle"]["ancho_max_mm"] < 0.024
                                  and h["detalle"]["largo_linea_media_mm"] < 0.12])
                self.assertTrue(any(h["detalle"]["ancho_hueco_mm"] < 0.15 for h in c["hallazgos"]))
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
        for h in de(r, "huecos", pieza):
            out.setdefault(h["capa"], []).append(h)
        return out

    def soldar(self, nombre, capas, tramos):
        actual = self.lam["3mf"]
        for i, capa in enumerate(capas):
            for j, (a, b) in enumerate(tramos):
                actual = MU.soldar(actual, self.lam["carpeta"] / f"{nombre}_{i}_{j}.3mf", capa, a, b, ancho=0.45,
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
                    self.assertEqual([h["detalle"]["estado"] for h in a], ["abierto"])
                    self.assertEqual([h["detalle"]["estado"] for h in s], ["soldado"])
                    self.assertGreater(s[0]["medido"], 0)
            self.assertEqual((len(abierto[c]), len(soldado[c])), (3, 3))

    def test_las_seis_ranuras_salen_en_cada_capa_con_su_ancho_y_soldadas_en_la_capa_9(self):
        xs = [1.5 + 2.5 * k for k in range(6)]
        por = self.por_capa(self.res, "ranuras")
        for c in range(1, 16):
            self.assertEqual(len(por.get(c, [])), 6, c)
            self.assertTrue(all(len([h for h in por[c] if abs(h["xy"][0] - x) < 0.3]) == 1 for x in xs), c)
        for k, w in enumerate((0.30, 0.30, 0.30, 0.20, 0.35, 0.30)):
            anchos = [h["detalle"]["ancho_hueco_mm"] for hs in por.values() for h in hs if abs(h["xy"][0] - xs[k]) < 0.5]
            self.assertTrue(all(abs(a - w) < 0.03 for a in anchos), (k, w, anchos[:3]))
        sold = self.soldar("seis", [9], [((x - 0.4, 0.12), (x + 0.4, 0.12)) for x in xs])
        s = self.por_capa(analizar(sold, self.lam["stl"], capas=(9, 9)), "ranuras")[9]
        est = {k: [h["detalle"]["estado"] for h in s if abs(h["xy"][0] - x) < 0.5] for k, x in enumerate(xs)}
        for k in (0, 1, 3, 4):
            self.assertEqual(est[k], ["soldado"], est)
        for k in (2, 5):
            self.assertTrue(est[k] and est[k][0] != "abierto", est)

    def test_las_rendijas_de_0_20_y_0_15_en_pared_fina_salen_en_cada_capa(self):
        por = self.por_capa(self.res, "anillos_partidos")
        for c in range(1, 16):
            cerca = {x: [h for h in por.get(c, []) if math.dist(h["xy"], (x, 0.75)) < 0.5] for x in (38.0, 47.0)}
            self.assertTrue(all(cerca.values()), (c, por.get(c)))
            self.assertAlmostEqual(cerca[38.0][0]["detalle"]["ancho_hueco_mm"], 0.2, delta=0.03)
            self.assertAlmostEqual(cerca[47.0][0]["detalle"]["ancho_hueco_mm"], 0.15, delta=0.03)

    def test_agujeros_compactos_tapados_salen_soldados_y_el_ranurado_sin_tapar_abierto(self):
        sold = self.soldar("agujeros", [6], [((x - 0.5, 15.0), (x + 0.5, 15.0)) for x in (2.0, 4.5, 7.0, 9.5)])
        hs = de(analizar(sold, self.lam["stl"], capas=(6, 6)), "huecos", "agujeros")
        for x, w in ((2.0, 0.2), (4.5, 0.3), (7.0, 0.35), (9.5, 0.3)):
            with self.subTest(x=x):
                h = [h for h in hs if math.dist(h["xy"], (x, 15.0)) < 0.3]
                self.assertEqual([q["detalle"]["estado"] for q in h], ["soldado"])
                self.assertAlmostEqual(h[0]["medido"], w, delta=0.05)
                self.assertAlmostEqual(h[0]["detalle"]["ancho_hueco_mm"], w, delta=0.03)
        rn = [h for h in hs if math.dist(h["xy"], (12.0, 15.0)) < 1.1]
        self.assertEqual(len(rn), 1)
        self.assertEqual(rn[0]["detalle"]["estado"], "abierto")
        self.assertGreater(rn[0]["detalle"]["largo_linea_media_mm"], 1.5)
        sin = de(analizar(self.lam["3mf"], self.lam["stl"], capas=(6, 6)), "huecos", "agujeros")
        self.assertTrue(sin and all(h["detalle"]["estado"] == "abierto" for h in sin))

    def test_una_holgura_larga_de_0_02_es_hueco_soldado_y_no_ruido(self):
        hs = de(self.res, "huecos", "holgura")
        self.assertEqual({h["capa"] for h in hs}, set(range(1, 7)))
        self.assertTrue(all(h["detalle"]["largo_linea_media_mm"] > 4.5 and h["detalle"]["estado"] != "abierto"
                            for h in hs), hs[:2])
        self.assertIn("discarded as tessellation noise", texto(self.res))

    def test_el_recibo_de_un_hueco_soldado_en_parte_cae_sobre_lo_soldado(self):
        sold = self.soldar("eje", [9], [((46.0, 15.0), (46.8, 15.0))])
        hs = [h for h in de(analizar(sold, self.lam["stl"], capas=(9, 9)), "huecos", "eje_casquillo")
              if h["detalle"]["estado"] != "abierto"]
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
        return [h for h in de(r, "paredes", "pasadores") if math.dist(h["xy"], xy) < dist]

    def test_pasadores_nervios_y_pestana_de_un_lazo_salen_en_paredes_en_todas_sus_capas(self):
        sitios = {"pasador 0,8": (2, 2), "pasador 1,0": (5, 2), "pasador 1,2": (8, 2), "nervio 0,8 × 0,9": (11, 2),
                  "pestaña 1,2 × 0,9": (3, 5.45), "nervio 0,8 × 3": (8, 6)}
        for n, xy in sitios.items():
            with self.subTest(n):
                hs = self.cerca(self.res, xy, 1.6 if n == "nervio 0,8 × 3" else 0.6)
                self.assertGreaterEqual(len({h["capa"] for h in hs} & set(range(6, 21))), 13)
                self.assertTrue(all(h["medido"] < 3 for h in hs))
        h = self.cerca(self.res, (8, 2), 0.6)[0]
        self.assertEqual(h["detalle"]["forma"], "rasgo")
        self.assertLessEqual(h["detalle"]["perimetros_completos"], 2)

    def test_un_relleno_de_hueco_no_cuenta_como_cordon_salvo_con_relleno_cuenta(self):
        r = self.res
        self.assertIs(r["umbrales"]["relleno_cuenta"]["valor"], False)
        for y in (4.6, 8.625):
            with self.subTest(y=y):
                hs = [h for h in de(r, "paredes", "paredes_1_2") if abs(h["xy"][1] - y) < 0.3]
                self.assertGreaterEqual({h["capa"] for h in hs}, set(range(2, 15)))
                d = hs[5]["detalle"]
                self.assertEqual((d["perimetros_completos"], d["rellenos"] >= 1), (2, True), d)
                self.assertGreaterEqual(len(d["anchos_mm"]), 3)
                self.assertTrue(any(0.35 < a < 0.5 for a in d["anchos_mm"]), d)
        r2 = analizar(self.lam["3mf"], self.lam["stl"], relleno_cuenta=True)
        for y in (4.6, 8.625):
            self.assertFalse([h for h in de(r2, "paredes", "paredes_1_2") if abs(h["xy"][1] - y) < 0.3
                              and h["capa"] > 1], y)

    def test_las_aletas_mas_finas_que_la_capa_salen_en_detalle_z_y_la_de_control_no(self):
        r = self.res
        self.assertEqual(r["codigo"], 1)
        hs = de(r, "detalle_z", "aletas")
        en = [h for h in hs if 52 <= h["xy"][0] <= 54 and 0 <= h["xy"][1] <= 8]
        self.assertEqual({h["capa"] for h in en}, {6, 11})
        self.assertFalse([h for h in hs if 40 <= h["xy"][0] <= 42])
        self.assertTrue(all(h["detalle"]["area_mm2"] > 1 and h["detalle"]["corte"] in ("suelo", "techo") for h in en))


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
        self.assertEqual(r["codigo"], 2)
        self.assertIn("is not the sliced version", r["mensaje"])
        self.assertRegex(r["mensaje"], r"0[.,]2\d* mm")
        self.assertEqual(analizar(lam["3mf"], [self.stl("sin_rendija")])["codigo"], 2)
        bueno = analizar(lam["3mf"], lam["stl"])
        self.assertEqual(bueno["codigo"], 1, bueno["mensaje"])
        self.assertEqual(bueno["entradas"]["stl"][0]["casa_por"], "vertices")

    def test_una_ranura_interior_de_otra_version_no_casa_por_volumen_y_en_poco_tiempo(self):
        lam = self.laminar((("otra_version", {"version": "ranura_0_1"}),))
        t0 = time.time()
        r = analizar(lam["3mf"], [self.stl("ranura_0_5")])
        self.assertLess(time.time() - t0, 20)
        self.assertEqual(r["codigo"], 2)
        self.assertIn("is not the sliced version", r["mensaje"])
        self.assertIn("; volume ", r["mensaje"])
        self.assertEqual(analizar(lam["3mf"], lam["stl"])["codigo"], 1)


@C.requiere_bambu
@C.requiere_corte
class CopiasIguales(C.ConLaminado):
    def test_con_el_stl_de_cualquiera_se_miran_las_dos_y_el_defecto_sale_en_su_copia(self):
        lam = self.laminar(("copias_iguales",))
        stl = {Path(s).stem: s for s in lam["stl"]}
        d = desplazamiento(lam, stl["copia_1"], parte="copia_1")
        m = MU.borrar_circulo(lam["3mf"], lam["carpeta"] / "sin_pared.3mf", centro=(5.0, 0.0), radio=1.0,
                              capas=range(5, 9), desplaza=d)
        for nombre in ("copia_1", "copia_2"):
            with self.subTest(stl=nombre):
                r = analizar(m, [stl[nombre]], solo_stl=True)
                self.assertEqual((r["completo"], r["codigo"]), (True, 1), r["mensaje"])
                self.assertEqual(sorted(r["entradas"]["stl"][0]["partes_3mf"]), ["copia_1", "copia_2"])
                hs = r["comprobaciones"]["detalle"]["hallazgos"]
                self.assertGreaterEqual({h["capa"] for h in hs if h["parte_3mf"] == "copia_1"}, {5, 6, 7, 8})
                self.assertFalse([h for h in hs if h["parte_3mf"] == "copia_2"])


if __name__ == "__main__":
    unittest.main()
