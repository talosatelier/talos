"""Reglas de proceso con nombre (proceso.json): las de serie salen de la cabecera, un proceso.json se valida entero, las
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
        R = {r["regla"]: r for r in PR.generar(CAB)}
        self.assertEqual(R["ancho_linea"]["valor"], 0.42)
        self.assertAlmostEqual(R["ancho_cordon_min"]["valor"], 0.34)
        self.assertEqual(R["ancho_cordon_min"]["origen"], "3MF: min_bead_width = «85%»")
        self.assertEqual(R["hueco_min"]["valor"], 0.4)
        self.assertEqual(R["hueco_min_imprimible"]["valor"], 0.3)
        self.assertEqual(R["pared_min_lineas"]["valor"], 3)
        self.assertEqual(len(R), 37)

    def test_las_reglas_medidas_en_una_pieza_real_dicen_que_estan_pendientes_de_recalibrar(self):
        R = {r["regla"]: r for r in PR.generar(CAB)}
        for n in ("resolucion_cordon_detalle", "resolucion_cordon_detalle_area", "resolucion_cordon_rasgo_grosor",
                  "resolucion_cordon_rasgo_capas", "cobertura_ventana", "astilla_cobertura_min"):
            with self.subTest(regla=n):
                self.assertIn("medido el 26–28-11-2026 en una pieza real grande", R[n]["origen"])
                self.assertIn("pendiente de recalibrar con probetas", R[n]["origen"])

    def test_opciones_de_multiplica_los_de_factor(self):
        op = PR.opciones_de(PR.generar(CAB), CAB)
        self.assertEqual(op["zona_pared"], round(2 * 3 * 0.42, 4))
        self.assertEqual(op["ancho_min"], 0.2)


class ProcesoJson(C.ConCarpeta):
    def escribir(self, reglas, nombre="proceso.json"):
        f = self.t / nombre
        f.write_text(json.dumps({"reglas": reglas}) if not isinstance(reglas, str) else reglas)
        return f

    def todas(self, **cambios):
        out = []
        for r in PR.generar(CAB):
            r = dict(r)
            if r["regla"] in cambios:
                r["valor"] = cambios[r["regla"]]
            out.append(r)
        return out

    def test_json_roto_no_se_lee(self):
        with self.assertRaisesRegex(PR.ProcesoRoto, r"proceso.json p.json cannot be read \(JSONDecodeError"):
            PR.cargar(self.escribir("{roto", "p.json"), "p.json")

    def test_fichero_que_no_existe_no_lleva_la_ruta_del_equipo_en_el_mensaje(self):
        with self.assertRaises(PR.ProcesoRoto) as e:
            PR.cargar(self.t / "no.json", "no.json")
        self.assertNotIn(str(self.t), str(e.exception))

    def test_regla_desconocida_repetida_de_otro_proceso_o_con_otra_unidad_se_rechaza(self):
        casos = [([{"regla": "inventada", "valor": 1}], "unknown rule “inventada”"),
                 ([{"regla": "hueco_min", "valor": 0.4}] * 2, "is repeated"),
                 ([{"regla": "hueco_min", "valor": 0.4, "proceso": "sla"}], "only fdm"),
                 ([{"regla": "hueco_min", "valor": 0.4, "unidad": "cm"}], "units are not converted"),
                 ([{"regla": "hueco_min"}], "needs `regla` and `valor`"),
                 ({"no": "reglas"}, "expected")]
        for reglas, texto in casos:
            with self.subTest(texto=texto):
                f = self.t / "p.json"
                f.write_text(json.dumps({"reglas": reglas} if isinstance(reglas, list) else reglas))
                with self.assertRaisesRegex(PR.ProcesoRoto, texto):
                    PR.cargar(f)

    def test_valor_no_valido_se_rechaza(self):
        for regla, valor in (("hueco_min", -1), ("hueco_min", "mucho"), ("relleno_cuenta", 1),
                             ("nivel_detalle", "grave"), ("astilla_cobertura_min", 1.5),
                             ("rasgo_salto_capas_max", 1.5), ("hueco_min", True)):
            with self.subTest(regla=regla, valor=valor):
                with self.assertRaisesRegex(PR.ProcesoRoto, "invalid value"):
                    PR.cargar(self.escribir([{"regla": regla, "valor": valor}]))

    def test_falta_una_regla_del_analisis(self):
        reglas = [r for r in self.todas() if r["regla"] != "hueco_min"]
        with self.assertRaisesRegex(PR.ProcesoRoto, "the rule “hueco_min” is missing"):
            PR.efectivas(CAB, self.escribir(reglas), None, mostrar="p.json")

    def test_hueco_min_imprimible_mayor_que_hueco_min_es_incoherente(self):
        with self.assertRaisesRegex(PR.ProcesoRoto, r"hueco_min_imprimible \(0.5\) cannot exceed hueco_min \(0.4\)"):
            PR.efectivas(CAB, self.escribir(self.todas(hueco_min_imprimible=0.5)), None)

    def test_un_valor_editado_queda_sin_verificar_y_uno_del_3mf_manda_el_3mf_con_aviso(self):
        reglas, info = PR.efectivas(CAB, self.escribir(self.todas(hueco_min=0.5, ancho_linea=0.5)), None,
                                    mostrar="p.json")
        R = {r["regla"]: r for r in reglas}
        self.assertEqual(R["hueco_min"]["valor"], 0.5)
        self.assertEqual(R["hueco_min"]["estado"], "sin_verificar")
        self.assertEqual(R["ancho_linea"]["valor"], 0.42)
        self.assertTrue(any("the 3MF wins" in a for a in info["avisos"]))
        self.assertEqual(info["fuente"], "proceso.json p.json")

    def test_la_opcion_de_la_orden_sobrescribe_y_queda_en_sobrescritas(self):
        reglas, info = PR.efectivas(CAB, None, {"hueco_min": 0.3, "zona_pared": 1.0})
        self.assertEqual({s["regla"] for s in info["sobrescritas"]}, {"hueco_min", "zona_pared"})
        R = {r["regla"]: r for r in reglas}
        self.assertEqual(PR.opciones_de(reglas, CAB)["zona_pared"], 1.0)
        self.assertEqual(R["hueco_min"]["valor"], 0.3)
        cam = {c["regla"]: c for c in PR.cambiadas(reglas, CAB, info["sobrescritas"])}
        self.assertEqual(cam["hueco_min"]["sentido"], "relajada")
        self.assertEqual(cam["zona_pared"]["sentido"], "relajada")


class EnElAnalisis(C.ConCarpeta):
    def test_un_proceso_json_roto_deja_el_analisis_no_evaluable_sin_ruta_del_equipo(self):
        f, s = self.cubo()
        (self.t / "p.json").write_text("{roto")
        r = analizar(f, [s], proceso=self.t / "p.json", base=self.t)
        self.assertEqual(r["codigo"], 2)
        self.assertIn("proceso.json p.json cannot be read", r["mensaje"])
        self.assertNotIn(str(self.t), json.dumps(r, default=str))

    def test_reglas_incoherentes_dejan_el_analisis_no_evaluable(self):
        f, s = self.cubo()
        reglas = [dict(r, valor=0.5) if r["regla"] == "hueco_min_imprimible" else r for r in PR.generar(CAB)]
        (self.t / "p.json").write_text(json.dumps({"reglas": reglas}))
        r = analizar(f, [s], proceso=self.t / "p.json", base=self.t)
        self.assertEqual(r["codigo"], 2)
        self.assertIn("cannot exceed hueco_min", r["mensaje"])

    @C.requiere_corte
    def test_un_proceso_json_valido_se_usa_y_el_recibo_lo_nombra_relativo_a_la_base(self):
        f, s = self.cubo()
        (self.t / "r").mkdir()
        (self.t / "r" / "p.json").write_text(json.dumps({"reglas": PR.generar(CAB)}))
        r = analizar(f, [s], proceso=self.t / "r" / "p.json", base=self.t)
        self.assertEqual(r["codigo"], 0, r["mensaje"])
        self.assertEqual(r["proceso"]["fuente"], "proceso.json r/p.json")


if __name__ == "__main__":
    unittest.main()
