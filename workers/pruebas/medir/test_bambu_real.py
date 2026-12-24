"""Con Bambu Studio de verdad (solo con BAMBU_APPIMAGE; sin ella se saltan diciéndolo) y el proyecto neutro (X1 Carbon
de serie): las dos cadenas de la rebanada 2 con el cubo de 20, la nueva (se_imprime del STEP → medir con `impresion`) y
la vieja (medir → su STL → se_imprime → medir con `mesh` e `impresion`), las dos «medido» con la masa = gramos de la
pieza del recibo; que se_imprime del STEP lamina los mismos bytes que el STL de medir y da sus gramos (dentro de lo que
cambian dos laminados del mismo STL); y el criterio del plan: laminado al 100 % de relleno, los gramos
cuadran con volumen × densidad (la del recibo de se_imprime, que la prueba compara con la cabecera del G-code de ese
laminado, filament_density), sin la purga de arranque (custom_g). Cada paso imprime en stderr lo medido."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_parts import proyecto_neutro
from talos_trabajadores.medir import medir

from . import _comun as C

# Tolerancia de gramos del laminado al 100 % frente a volumen × densidad: ±5 %. Origen: decisión de la prueba a partir
# de lo medido el 29-11-2026 con 02.08.02.61: con se_imprime 0.4.0, 10,23 g frente a 10,08 g (+1,5 %), con la purga de
# arranque (≈ 110 mm de filamento, 0,33 g) metida en la pieza; desde 0.4.1, sin ella, 9,90 g (−1,8 %), lo que deja
# filament_flow_ratio 0,98 del perfil (−2 %) y el solape de los cordones.
TOLERANCIA_MACIZO = 0.05
# Lo más que pueden apartarse los gramos de la pieza de se_imprime del STEP de los del STL que saca medir de él (la
# misma malla, byte a byte): RUIDO_G o lo que se aparten dos laminados del mismo STL, lo mayor. Origen: decisión de la
# prueba; medido el 29-11-2026 con 02.08.02.61 (C2c), relleno de serie: 3,63 g en los tres laminados (dos del STL y el
# del STEP), ruido 0.
RUIDO_G = 0.02


@C.SC.requiere_bambu
@C.PC.requiere_corte
class Cadena(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="medir_real_")
        cls.t = Path(cls._tmp.name)
        cls.lanzar = cls.t / "lanzar"
        C.step(C.cubo(), cls.lanzar / "pieza.step")
        proyecto_neutro.generar(C.SC.appimage(), cls.lanzar / "project.3mf")
        cls.primera = cls.medir("first", [("solid", "pieza.step")])
        (cls.lanzar / "meshes").mkdir()
        shutil.copyfile(cls.primera["output"].parent / cls.primera["rec"]["data"]["mesh"]["path"],
                        cls.lanzar / "meshes" / "pieza.stl")
        cls.serie = cls.imprimir("serie", {})
        cls.serie_otra = cls.imprimir("serie_otra", {})
        cls.desde_step = cls.imprimir("step", {}, pieza="pieza.step")
        cls.macizo = cls.imprimir("macizo", {"sparse_infill_density": "100%", "sparse_infill_pattern": "zig-zag"})
        cls.con_serie = cls.medir("con_serie", [("solid", "pieza.step"), ("mesh", "meshes/pieza.stl"),
                                                ("print_receipt", "receipts/serie.json")])
        cls.con_macizo = cls.medir("con_macizo", [("solid", "pieza.step"), ("mesh", "meshes/pieza.stl"),
                                                  ("print_receipt", "receipts/macizo.json")])
        cls.con_step = cls.medir("con_step", [("solid", "pieza.step"), ("print_receipt", "receipts/step.json")])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def medir(cls, nombre: str, entradas: list) -> dict:
        base, salida = cls.t / nombre / "inputs", cls.t / nombre / "output"
        base.mkdir(parents=True)
        trabajo = C.montar(cls.lanzar, base, entradas)
        rec = medir(trabajo, base, salida)
        print(f"\n[medir] {nombre}: {rec['verdict']}/{rec['code']} — {rec['message']}", file=sys.stderr)
        return {"rec": rec, "trabajo": trabajo, "output": salida}

    @classmethod
    def imprimir(cls, nombre: str, cambios: dict, pieza: str = "meshes/pieza.stl") -> dict:
        """se_imprime de verdad con `pieza` (de serie, la malla de la primera medida); el recibo, completado como lo
        publica el núcleo, en t/lanzar/receipts/<name>.json."""
        x = C.se_imprime_de_verdad(cls.t / f"imp_{nombre}", cls.lanzar, pieza, cambios, C.SC.appimage())
        rec = x["rec"]
        (cls.lanzar / "receipts").mkdir(exist_ok=True)
        (cls.lanzar / "receipts" / f"{nombre}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        lam = rec["data"]["slicing"]
        print(f"\n[prints] {nombre} ({pieza}): {rec['verdict']}/{rec['code']} — gramos pieza "
              f"{lam.get('part_g')}, soporte {lam.get('support_g')}, borde {lam.get('brim_g')}; "
              f"{x['seconds']:.2f} s", file=sys.stderr)
        return x

    def test_cada_recibo_de_medir_cumple_el_contrato(self):
        for x in (self.primera, self.con_serie, self.con_macizo, self.con_step):
            self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["output"]))

    def test_se_imprime_del_step_lamina_los_bytes_del_stl_de_medir_y_da_sus_gramos(self):
        step, stl, otra = (x["rec"]["data"]["slicing"]["part_g"] for x in (self.desde_step, self.serie,
                                                                                   self.serie_otra))
        ruido = abs(stl - otra)
        print(f"\n[prints] gramos de la pieza: STEP {step} g, STL {stl} g y {otra} g (ruido {ruido:.3f} g); "
              f"tiempo STEP {self.desde_step['seconds']:.2f} s, STL {self.serie['seconds']:.2f} s y "
              f"{self.serie_otra['seconds']:.2f} s", file=sys.stderr)
        [m] = self.desde_step["rec"]["data"]["meshes"]
        self.assertEqual(m["sha256"], self.primera["rec"]["data"]["mesh"]["sha256"])
        self.assertEqual((self.desde_step["output"].parent / m["path"]).read_bytes(),
                         (self.lanzar / "meshes" / "pieza.stl").read_bytes())
        self.assertEqual(self.desde_step["rec"]["inputs"][0]["sha256"],
                         self.con_step["trabajo"]["inputs"][0]["sha256"])
        self.assertEqual((self.desde_step["rec"]["verdict"], self.desde_step["rec"]["code"]),
                         (self.serie["rec"]["verdict"], self.serie["rec"]["code"]))
        self.assertLessEqual(abs(step - stl), max(RUIDO_G, ruido))

    def test_la_cadena_nueva_se_imprime_del_step_y_medir_con_su_recibo_da_medido(self):
        rec = self.con_step["rec"]
        self.assertEqual((rec["verdict"], rec["code"]), ("passes", "measured"), rec["message"])
        self.assertEqual(rec["data"]["mass"]["value_g"], self.desde_step["rec"]["data"]["slicing"]["part_g"])
        self.assertEqual(rec["data"]["mesh"]["generated"], True)
        self.assertIn("which sliced this same STEP", rec["scope"]["measured_on"])

    def test_el_stl_de_medir_lamina_y_su_recibo_da_la_masa_de_la_pieza(self):
        lam = self.serie["rec"]["data"]["slicing"]
        self.assertNotIn("error", lam)
        self.assertEqual(self.serie["rec"]["inputs"][0]["sha256"], self.primera["rec"]["data"]["mesh"]["sha256"])
        rec = self.con_serie["rec"]
        self.assertEqual((rec["verdict"], rec["code"]), ("passes", "measured"), rec["message"])
        self.assertEqual(rec["data"]["mass"]["value_g"], lam["part_g"])
        self.assertEqual(rec["data"]["mass"]["origin"], "slicing")
        self.assertEqual(rec["data"]["mesh"]["generated"], False)

    def test_al_100_por_100_los_gramos_cuadran_con_volumen_por_densidad(self):
        x = self.macizo
        lam = x["rec"]["data"]["slicing"]
        with zipfile.ZipFile(x["output"].parent / lam["3mf"]) as z:          # relativa a detail_path (0.6.0)
            g = z.read("Metadata/plate_1.gcode").decode(errors="replace")
        densidad = float(re.search(r"^; filament_density = ([\d.]+)", g, re.M).group(1))          # g/cm³
        self.assertEqual(lam["filament_density_g_cm3"], densidad)
        self.assertEqual(lam["filament_diameter_mm"],
                         float(re.search(r"^; filament_diameter = ([\d.]+)", g, re.M).group(1)))
        rec = self.con_macizo["rec"]
        self.assertEqual(rec["code"], "measured", rec["message"])
        macizo = rec["data"]["volume_mm3"] / 1000 * densidad
        desvio = rec["data"]["mass"]["value_g"] / macizo - 1
        print(f"\n[medir] al 100 %: {rec['data']['mass']['value_g']} g del laminado frente a "
              f"{rec['data']['volume_mm3']:.0f} mm³ × {densidad} g/cm³ = {macizo:.2f} g: {desvio:+.1%} "
              f"(tolerancia ±{TOLERANCIA_MACIZO:.0%})", file=sys.stderr)
        self.assertLessEqual(abs(desvio), TOLERANCIA_MACIZO)

    def test_la_purga_de_arranque_no_entra_en_la_pieza_y_las_categorias_suman_el_total(self):
        for nombre, x in (("serie", self.serie), ("macizo", self.macizo)):
            with self.subTest(laminado=nombre):
                lam = x["rec"]["data"]["slicing"]
                suma = sum(lam["grams_by_category"].values())
                print(f"\n[prints] {nombre}: pieza {lam['part_g']} g, custom (purga) {lam['custom_g']} g "
                      f"({lam['filament_mm_by_category'].get('custom')} mm), suma {suma:.2f} g, cabecera "
                      f"{lam['filament_total_g']} g ({lam['filament_total_mm']} mm)", file=sys.stderr)
                self.assertTrue(lam["grams_match"])
                self.assertAlmostEqual(suma, lam["filament_total_g"], delta=0.01)
                self.assertAlmostEqual(sum(lam["filament_mm_by_category"].values()), lam["filament_total_mm"],
                                       delta=0.5)
                # la purga del X1C: ≈ 110 mm (medido el 29-11-2026), igual con relleno de serie que al 100 %
                self.assertGreater(lam["filament_mm_by_category"]["custom"], 50)
                self.assertLess(lam["part_g"], lam["filament_total_g"] - 0.1)

    def test_el_recibo_de_se_imprime_de_las_pruebas_tiene_las_claves_del_de_verdad(self):
        with tempfile.TemporaryDirectory() as t:
            falso = C.recibo_de_se_imprime(Path(t) / "d", self.lanzar / "meshes" / "pieza.stl", 9.5)
        real = self.serie["rec"]
        self.assertEqual(set(falso) - {"what_would_work"}, set(real) - {"what_would_work"})
        # datos.tapas solo está si el análisis llegó a mirar las capas: el G-code sintético del falso no casa con la
        # pieza y para antes; medir no lee datos.tapas
        self.assertEqual(set(falso["data"]), set(real["data"]) - {"skins"})
        self.assertIn("skins", real["data"])
        self.assertEqual(set(falso["data"]["print_settings"]), set(real["data"]["print_settings"]))
        self.assertEqual(set(falso["data"]["slicing"]), set(real["data"]["slicing"]))
        self.assertEqual([e["role"] for e in falso["inputs"]], [e["role"] for e in real["inputs"]])


if __name__ == "__main__":
    unittest.main()
