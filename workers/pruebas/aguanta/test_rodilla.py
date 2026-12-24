"""aguanta sobre la rodilla sana sintética (test_parts/_aguanta.py): cada código que no sale en la tabla, la cinemática
propia frente al fichero de cargas (prueba 10), el caso de bloqueo construido (prueba 11), el «pasa» con material
contrastado, el parámetro min_safety_factor y los rechazos de la tabla de materiales."""

from __future__ import annotations

import copy
import json
import unittest

import numpy as np

from talos_trabajadores.aguanta import CODIGOS, PeticionMal
from talos_trabajadores.aguanta import cinematica as CI
from talos_trabajadores.aguanta import operacion as O

from . import _comun as C
from ._comun import PA, R


class Rodilla(C.ConCarpeta):
    @classmethod
    def setUpClass(cls):
        cls.base, no = C.sana()
        assert no == {}

    def con_cambio(self, nombre: str, **cambios) -> dict:
        f = dict(self.base)
        f.update(cambios)
        return self.con(f, nombre=nombre)[0]

    def test_cada_codigo_que_no_sale_en_la_tabla_sale_aqui(self):
        from test_parts import _simula as PS
        vistos = {}
        c = json.loads(self.base[R.CONJUNTO])
        sin_juntas = copy.deepcopy(c)
        sin_juntas["joints"] = []
        ficha = json.loads(self.base[R.FICHA])
        pasiva = copy.deepcopy(ficha)
        pasiva["type"] = "passive"
        del pasiva["actuator"]
        sin_masa = copy.deepcopy(ficha)
        sin_masa["mass_g"] = {"value": None, "status": "not_published"}
        otra_tibia = R.ficheros()[R.TIBIA]
        medidas = PA.PETICION["measure_receipts"]
        casos = {
            "invalid_assembly": {R.CONJUNTO: b"{"},
            "no_joints": {R.CONJUNTO: R.texto_json(sin_juntas)},
            "invalid_datasheet": {R.FICHA: b"{"},
            "datasheet_without_actuator": {R.FICHA: R.texto_json(pasiva)},
            "incomplete_datasheet": {R.FICHA: R.texto_json(sin_masa)},
            "unreadable_solid": {R.TIBIA: self.base[R.TIBIA][:2000]},
            "invalid_measure_receipt": {medidas[1]: b"{"},
            "measure_receipt_of_another_solid": {medidas[1]: PS.recibo_de_medir(R.TIBIA, otra_tibia)},
            "part_without_mass": {medidas[1]: PS.recibo_de_medir(R.TIBIA, self.base[R.TIBIA])},
            "invalid_print_receipt": {PA.IMPRESIONES[R.TIBIA]: self.base[medidas[1]]},
        }
        for codigo, cambio in casos.items():
            with self.subTest(codigo=codigo):
                rec = self.con_cambio(codigo, **cambio)
                self.assertEqual(rec["code"], codigo, rec["message"])
                vistos[codigo] = rec
        self.assertIn("prints", vistos["invalid_print_receipt"]["message"])
        tabla = {x["expected"]["code"] for x in C.CASOS if "error" not in x["expected"]}
        # «aguanta» (pasa) lo da test_con_nada_a_mirar_y_material_contrastado_da_aguanta, y «recibo_demasiado_grande»,
        # test_recibo_grande.test_si_ni_asi_cabe_lo_dice_y_el_calculo_queda_publicado
        self.assertEqual(set(CODIGOS) - tabla - set(vistos), {"holds", "result_too_large"})

    def test_sin_el_recibo_de_simula_que_saco_las_cargas_no_hay_veredicto(self):
        simula = json.loads(self.base[PA.SIMULACION])
        sin_cargas = copy.deepcopy(simula)
        del sin_cargas["data"]["loads"]
        casos = {"b": (b"{", "it cannot be read as JSON"), "list": (b"[]", "it is not a talos-receipt/1 receipt"),
                 "loads": (self.base[PA.CARGAS], "it is not a talos-receipt/1 receipt"),
                 "print_receipt": (self.base[PA.IMPRESIONES[R.TIBIA]], "not of simulate"),
                 "sin": (json.dumps(sin_cargas).encode(), "wrote no loads file")}
        for nombre, (dentro, dice) in casos.items():
            with self.subTest(simulacion=nombre):
                rec = self.con_cambio(f"simula_{nombre}", **{PA.SIMULACION: dentro})
                self.assertEqual(rec["code"], "invalid_simulate_receipt", rec["message"])
                self.assertIn(dice, rec["message"])
        # las mismas cargas con otros bytes tampoco son las publicadas
        otras = json.dumps(json.loads(self.base[PA.CARGAS])).encode()
        rec = self.con_cambio("others", **{PA.CARGAS: otras})
        self.assertEqual(rec["code"], "loads_of_another_simulation", rec["message"])
        self.assertIsNone(rec["data"]["min_safety_factor"])

    def test_la_cinematica_propia_pone_cada_corte_en_su_punto_y_ve_un_punto_movido(self):
        cargas = json.loads(self.base[PA.CARGAS])
        c = json.loads(self.base[R.CONJUNTO])
        uniones = {u["id"]: u for u in c["connections"]}
        rec = self.con(self.base, nombre="sana")[0]
        self.assertEqual(rec["code"], "holds_unverified")
        # la tibia y sus tornillos giran con la rodilla; el muslo y los suyos, con la base
        from talos_trabajadores.simula import modelo as MO
        cuerpos = {"servo_rodilla": MO.Cuerpo("servo_rodilla", "b"),
                   "tibia": MO.Cuerpo("tibia", "time", "servo_rodilla", c["joints"][0])}
        for caso in cargas["cases"]:
            P = CI.Postura(cuerpos, caso["pose"])
            for k in caso["cuts"]:
                cu = "tibia" if "tibia" in k["between"] else "servo_rodilla"
                us = [x for i in k["interfaces"] for x in i["connections"]]
                centro = np.mean([P.punto(cu, uniones[x]["position_mm"]) for x in us], axis=0)
                self.assertLess(np.linalg.norm(centro - k["point_mm"]), 1e-6)
        for movido, codigo in ((0.0005, "holds_unverified"), (0.01, "invalid_loads")):
            m = copy.deepcopy(cargas)
            m["cases"][0]["cuts"][1]["point_mm"][1] += movido
            rec = self.con_cambio(f"movido_{movido}", **C.otras_cargas(self.base, json.dumps(m).encode()))
            self.assertEqual(rec["code"], codigo, rec["message"])

    def test_el_bloqueo_construye_muslo_servo_con_sostener_mas_delta_y_la_tibia_lleva_el_par_en_cada_estacion(self):
        rec, salida = self.con(self.base, nombre="stall")
        cargas = json.loads(self.base[PA.CARGAS])
        sost = next(x for x in cargas["cases"] if x["id"] == "hold_rodilla")
        bloq = next(x for x in cargas["cases"] if x["id"] == "stall_rodilla")
        eje_s = next(k for k in sost["cuts"] if k["joint"] == "rodilla")["axis_moment_nm"]
        eje_b = next(k for k in bloq["cuts"] if k["joint"] == "rodilla")["axis_moment_nm"]
        delta = eje_b - eje_s
        self.assertAlmostEqual(eje_b, 0.52)
        fila = next(x for x in rec["data"]["cases"] if x["id"] == "stall_rodilla")
        self.assertAlmostEqual(fila["delta_nm"], delta, places=6)
        [hecho] = [k for k in fila["cuts"] if k["built"]]
        self.assertEqual(hecho["between"], ["muslo", "servo_rodilla"])
        m_sost = next(k for k in sost["cuts"] if k["between"] == ["muslo", "servo_rodilla"])["moment_nm"]
        e = np.array([0.0, 0.0, 1.0])                       # el eje de la rodilla, con su padre en la base
        np.testing.assert_allclose(hecho["moment_nm"], np.asarray(m_sost) + delta * e, atol=1e-6)
        # la tibia en bloqueo: en cada estación, la rama del plato lleva a lo largo del eje el par de sostener de esa
        # estación más Δ (con el signo que más carga): entre Δ y 0,52 N·m; junto al corte, casi 0,52
        est = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and x["case"] == "stall_rodilla"]
        self.assertTrue(est)
        cercanas = [x for x in est if x["axis_moment_nm"] is not None and abs(x["axis_moment_nm"]) >= delta - 1e-6]
        por_s = {}
        for x in cercanas:
            por_s.setdefault(x["s_mm"], []).append(abs(x["axis_moment_nm"]))
        # en todas las estaciones por delante de los tornillos del plato (a r = 6 del eje); entre ellos va entrando
        # (las que van a lo largo de la pieza: en el puente entre los dos brazos, de través, el par es otro)
        # y hasta el pie (42): más allá, en el ojo de su tornillo, el par ya ha salido
        self.assertLessEqual({x["s_mm"] for x in est if 6 < x["s_mm"] <= 42 and x["u"][1] > 0.99}, set(por_s))
        for s, v in por_s.items():
            self.assertLessEqual(max(v), 0.52 + 1e-6)
        primera = min(s for s in por_s if s > 6)
        self.assertGreater(max(por_s[primera]), 0.50)

    def test_con_nada_a_mirar_y_material_contrastado_da_aguanta(self):
        from talos_trabajadores.aguanta import materiales as MA
        _, tabla = MA.leer(None)
        for m in tabla["materials"].values():
            m["verified_with_test_part"] = True
            for k in ("tensile_strength_xy_mpa", "tensile_strength_z_mpa", "elongation_at_break_z_pct"):
                m[k]["status"] = "test_part"
        f = {**self.base, "materials/contrastada.json": json.dumps(tabla).encode()}
        rec, salida = self.con(f, peticion={"materials": "materials/contrastada.json"}, nombre="contrastada")
        self.assertEqual(rec["code"], "holds_unverified")       # quedan cosas a mirar (borde, roscas…)
        self.assertNotIn("unverified_material", {a["type"] for a in rec["data"]["to_review"]})
        self.assertTrue(rec["data"]["verified_with_test_part"])
        # el veredicto con nada a mirar: «aguanta», y su recibo cumple el contrato
        datos = {**rec["data"], "to_review": []}

        class Ctx:
            coef_min, a_mirar, zonas = 1.0, [], []
        codigo, valores = O._codigo(Ctx(), datos, {})
        self.assertEqual(codigo, "holds")
        self.assertEqual(datos["calculated_only"], {"safety_factor": datos["min_safety_factor"], "where": datos["where"]})
        entradas, _ = C.entradas_de({**PA.PETICION, "materials": "materials/contrastada.json"})
        base = self.t / "pasa" / "inputs"
        base.mkdir(parents=True)
        trabajo = C.montar(self.t / "lanzar_contrastada", base, entradas)
        pet = O.peticion.leer(trabajo, base)
        r = O._recibo(trabajo, pet, codigo, valores, datos, None, {"cases": 2, "cuts": 3, "screws": 10,
                                                                     "parts": 1, "stations": 30})
        self.assertEqual(r["verdict"], "passes")
        self.assertEqual(C.errores_de_contrato(r, trabajo, salida), [])

    def test_coeficiente_min_y_paso_de_seccion(self):
        rec = self.con(self.base, parametros={"min_safety_factor": 1.5}, nombre="min15")[0]
        self.assertEqual(rec["code"], "section_does_not_hold")
        self.assertIn("minimum 1.5", rec["message"])
        self.assertEqual(rec["thresholds"]["min_safety_factor"]["origin"], "request")
        rec = self.con(self.base, parametros={"section_step_mm": 2.0}, nombre="paso2")[0]
        self.assertEqual(rec["code"], "holds_unverified")
        for malo in (0, 6, True, "1"):
            with self.subTest(paso=malo), self.assertRaises(PeticionMal):
                self.con(self.base, parametros={"section_step_mm": malo}, nombre=f"malo_{malo!s}")

    def test_tablas_de_materiales_que_no_valen(self):
        from talos_trabajadores.aguanta import materiales as MA
        _, tabla = MA.leer(None)
        cero = copy.deepcopy(tabla)
        cero["materials"]["PLA"]["tensile_strength_xy_mpa"]["value"] = 0
        doble = copy.deepcopy(tabla)
        doble["materials"]["pla"] = doble["materials"]["PLA"]
        for nombre, contenido, palabra in (("cero", json.dumps(cero).encode(), "> 0"),
                                           ("doble", json.dumps(doble).encode(), "upper and lower case"),
                                           ("rota", b"[", "JSON")):
            with self.subTest(tabla=nombre):
                f = {**self.base, "materials/m.json": contenido}
                rec = self.con(f, peticion={"materials": "materials/m.json"}, nombre=f"mat_{nombre}")[0]
                self.assertEqual(rec["code"], "invalid_materials")
                self.assertIn(palabra, rec["message"])


if __name__ == "__main__":
    unittest.main()
