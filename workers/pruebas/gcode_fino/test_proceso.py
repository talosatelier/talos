"""Reglas de proceso con nombre (process.json): las de serie salen de la cabecera, un process.json se valida entero, las
opciones de la orden sobrescriben y quedan dichas, y una regla incoherente es no evaluable."""

from __future__ import annotations

import json
import unittest

from talos_trabajadores.gcode_fino import analizar
from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C

CAB = {**C.CABECERA}


class ReglasDeSerie(unittest.TestCase):
    def test_las_del_3mf_salen_de_la_cabecera_con_su_origen_y_las_demas_con_su_valor_de_serie(self):
        R = {r["rule"]: r for r in PR.generar(CAB)}
        self.assertEqual(R["line_width"]["value"], 0.42)
        self.assertAlmostEqual(R["min_bead_width"]["value"], 0.34)
        self.assertEqual(R["min_bead_width"]["origin"], "3MF: min_bead_width = «85%»")
        self.assertEqual(R["min_gap"]["value"], 0.4)
        self.assertEqual(R["min_printable_gap"]["value"], 0.3)
        self.assertEqual(R["wall_min_lines"]["value"], 3)
        self.assertEqual(len(R), 37)

    def test_las_reglas_medidas_en_una_pieza_real_dicen_que_estan_pendientes_de_recalibrar(self):
        R = {r["rule"]: r for r in PR.generar(CAB)}
        for n in ("bead_resolution_detail", "bead_resolution_detail_area", "bead_resolution_feature_thickness",
                  "bead_resolution_feature_layers", "coverage_window", "min_sliver_coverage"):
            with self.subTest(regla=n):
                self.assertIn("measured on 26–28-11-2026 on a large real part", R[n]["origin"])
                self.assertIn("still to be recalibrated with test parts", R[n]["origin"])

    def test_opciones_de_multiplica_los_de_factor(self):
        op = PR.opciones_de(PR.generar(CAB), CAB)
        self.assertEqual(op["wall_zone"], round(2 * 3 * 0.42, 4))
        self.assertEqual(op["min_width"], 0.2)


class ProcesoJson(C.ConCarpeta):
    def escribir(self, reglas, nombre="process.json"):
        f = self.t / nombre
        f.write_text(json.dumps({"rules": reglas}) if not isinstance(reglas, str) else reglas)
        return f

    def todas(self, **cambios):
        out = []
        for r in PR.generar(CAB):
            r = dict(r)
            if r["rule"] in cambios:
                r["value"] = cambios[r["rule"]]
            out.append(r)
        return out

    def test_json_roto_no_se_lee(self):
        with self.assertRaisesRegex(PR.ProcesoRoto, r"process.json p.json cannot be read \(JSONDecodeError"):
            PR.cargar(self.escribir("{roto", "p.json"), "p.json")

    def test_fichero_que_no_existe_no_lleva_la_ruta_del_equipo_en_el_mensaje(self):
        with self.assertRaises(PR.ProcesoRoto) as e:
            PR.cargar(self.t / "no.json", "no.json")
        self.assertNotIn(str(self.t), str(e.exception))

    def test_regla_desconocida_repetida_de_otro_proceso_o_con_otra_unidad_se_rechaza(self):
        casos = [([{"rule": "inventada", "value": 1}], "unknown rule “inventada”"),
                 ([{"rule": "min_gap", "value": 0.4}] * 2, "is repeated"),
                 ([{"rule": "min_gap", "value": 0.4, "process": "sla"}], "only fdm"),
                 ([{"rule": "min_gap", "value": 0.4, "unit": "cm"}], "units are not converted"),
                 ([{"rule": "min_gap"}], "needs `rule` and `value`"),
                 ({"no": "rules"}, "expected")]
        for reglas, texto in casos:
            with self.subTest(texto=texto):
                f = self.t / "p.json"
                f.write_text(json.dumps({"rules": reglas} if isinstance(reglas, list) else reglas))
                with self.assertRaisesRegex(PR.ProcesoRoto, texto):
                    PR.cargar(f)

    def test_valor_no_valido_se_rechaza(self):
        for regla, valor in (("min_gap", -1), ("min_gap", "mucho"), ("infill_counts", 1),
                             ("detail_level", "grave"), ("min_sliver_coverage", 1.5),
                             ("max_feature_layer_jump", 1.5), ("min_gap", True)):
            with self.subTest(regla=regla, valor=valor):
                with self.assertRaisesRegex(PR.ProcesoRoto, "invalid value"):
                    PR.cargar(self.escribir([{"rule": regla, "value": valor}]))

    def test_falta_una_regla_del_analisis(self):
        reglas = [r for r in self.todas() if r["rule"] != "min_gap"]
        with self.assertRaisesRegex(PR.ProcesoRoto, "the rule “min_gap” is missing"):
            PR.efectivas(CAB, self.escribir(reglas), None, mostrar="p.json")

    def test_hueco_min_imprimible_mayor_que_hueco_min_es_incoherente(self):
        with self.assertRaisesRegex(PR.ProcesoRoto, r"min_printable_gap \(0.5\) cannot exceed min_gap \(0.4\)"):
            PR.efectivas(CAB, self.escribir(self.todas(min_printable_gap=0.5)), None)

    def test_un_valor_editado_queda_sin_verificar_y_uno_del_3mf_manda_el_3mf_con_aviso(self):
        reglas, info = PR.efectivas(CAB, self.escribir(self.todas(min_gap=0.5, line_width=0.5)), None,
                                    mostrar="p.json")
        R = {r["rule"]: r for r in reglas}
        self.assertEqual(R["min_gap"]["value"], 0.5)
        self.assertEqual(R["min_gap"]["status"], "unverified")
        self.assertEqual(R["line_width"]["value"], 0.42)
        self.assertTrue(any("the 3MF wins" in a for a in info["warnings"]))
        self.assertEqual(info["source"], "process.json p.json")

    def test_la_opcion_de_la_orden_sobrescribe_y_queda_en_sobrescritas(self):
        reglas, info = PR.efectivas(CAB, None, {"min_gap": 0.3, "wall_zone": 1.0})
        self.assertEqual({s["rule"] for s in info["overwritten"]}, {"min_gap", "wall_zone"})
        R = {r["rule"]: r for r in reglas}
        self.assertEqual(PR.opciones_de(reglas, CAB)["wall_zone"], 1.0)
        self.assertEqual(R["min_gap"]["value"], 0.3)
        cam = {c["rule"]: c for c in PR.cambiadas(reglas, CAB, info["overwritten"])}
        self.assertEqual(cam["min_gap"]["direction"], "relaxed")
        self.assertEqual(cam["wall_zone"]["direction"], "relaxed")


class EnElAnalisis(C.ConCarpeta):
    def test_un_proceso_json_roto_deja_el_analisis_no_evaluable_sin_ruta_del_equipo(self):
        f, s = self.cubo()
        (self.t / "p.json").write_text("{roto")
        r = analizar(f, [s], proceso=self.t / "p.json", base=self.t)
        self.assertEqual(r["code"], 2)
        self.assertIn("process.json p.json cannot be read", r["message"])
        self.assertNotIn(str(self.t), json.dumps(r, default=str))

    def test_reglas_incoherentes_dejan_el_analisis_no_evaluable(self):
        f, s = self.cubo()
        reglas = [dict(r, value=0.5) if r["rule"] == "min_printable_gap" else r for r in PR.generar(CAB)]
        (self.t / "p.json").write_text(json.dumps({"rules": reglas}))
        r = analizar(f, [s], proceso=self.t / "p.json", base=self.t)
        self.assertEqual(r["code"], 2)
        self.assertIn("cannot exceed min_gap", r["message"])

    @C.requiere_corte
    def test_un_proceso_json_valido_se_usa_y_el_recibo_lo_nombra_relativo_a_la_base(self):
        f, s = self.cubo()
        (self.t / "r").mkdir()
        (self.t / "r" / "p.json").write_text(json.dumps({"rules": PR.generar(CAB)}))
        r = analizar(f, [s], proceso=self.t / "r" / "p.json", base=self.t)
        self.assertEqual(r["code"], 0, r["message"])
        self.assertEqual(r["process"]["source"], "process.json r/p.json")


if __name__ == "__main__":
    unittest.main()
