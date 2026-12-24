"""La rodilla de test_parts/_rodilla.py por la operación, con los recibos de `medir` de verdad sobre sus STEP y el
laminado sintético (muslo 2,41 g, tibia 4,64 g). Cada número esperado sale de la estática escrita aquí: el centro de
masas de cada pieza con CadQuery sobre la pieza dibujada en el conjunto, los tornillos con su cilindro de acero y la
carga del pie a 42 mm del eje.

Sistema del conjunto: eje de la rodilla = Z por el origen; gravedad +Y; a 0° la tibia cuelga hacia +Y. Girada 90°
alrededor de Z, un punto (x, y) pasa a (−y, x): el par de la gravedad (+Y) alrededor de Z es −Σ m·g·x' = Σ m·g·y,
así que a ±90° el par que pide la rodilla vale g·Σ m·y de lo que cuelga."""

from __future__ import annotations

import copy
import json
import math
import unittest

import numpy as np
from unittest import mock

from . import _comun as C
from ._comun import G, PS, R

ACERO = 7.85e-3                                   # g/mm³
# M2x6 alomado: vástago Ø2 × 6 y cabeza Ø4 × 1,6 (2·d y 0,8·d, las supuestas de encaja)
M_PLATO = ACERO * (math.pi * 1 ** 2 * 6 + math.pi * 2 ** 2 * 1.6)
M_MUSLO_T = ACERO * (math.pi * 1 ** 2 * 10 + math.pi * 2 ** 2 * 1.6)     # M2x10


def centro_cq(forma) -> tuple:
    c = forma.Center() if hasattr(forma, "Center") else forma.val().Center()
    return c.x, c.y, c.z


def por_id(lista: list) -> dict:
    return {x["id"]: x for x in lista}


class Rodilla(C.ConCarpeta):
    def test_masas_centros_par_maximo_a_90_y_margen_con_la_ficha_de_verdad(self):
        rec, salida = self.rodilla()
        masas = por_id(rec["data"]["masses"])
        # las masas de los recibos de medir: las del laminado sintético
        self.assertAlmostEqual(masas["muslo"]["mass_g"], 2.41, delta=0.005)
        self.assertAlmostEqual(masas["tibia"]["mass_g"], 4.64, delta=0.005)
        # el centro de cada pieza en el conjunto: el de CadQuery de la pieza dibujada en el conjunto
        for ident, forma in (("muslo", R.muslo()), ("tibia", R.tibia())):
            for a, b in zip(masas[ident]["center_mm"], centro_cq(forma)):
                self.assertAlmostEqual(a, b, delta=1e-4, msg=ident)
        self.assertAlmostEqual(masas["plato_1"]["mass_g"], M_PLATO, delta=1e-6)
        self.assertEqual(masas["plato_1"]["mass_status"], "assumed")
        self.assertEqual(masas["pie"]["mass_g"], 100)
        self.assertEqual(masas["servo_rodilla"]["mass_g"], 18)
        total = sum(m["mass_g"] for m in rec["data"]["masses"])
        self.assertAlmostEqual(rec["data"]["total_mass_g"], total, delta=1e-5)
        self.assertAlmostEqual(total, masas["muslo"]["mass_g"] + masas["tibia"]["mass_g"] + 18 + 100
                               + 4 * M_MUSLO_T + 8 * M_PLATO, delta=1e-5)
        # lo que cuelga de la rodilla: tibia, sus 8 tornillos (y = 0, 6, 0, −6 en el plato y en la rueda loca) y el pie
        cuelga = masas["tibia"]["mass_g"] * centro_cq(R.tibia())[1] + 100 * 42 + 2 * M_PLATO * (0 + 6 + 0 - 6)
        esperado = G * cuelga * 1e-6
        [j] = rec["data"]["joints"]
        self.assertAlmostEqual(j["max_torque_nm"], esperado, delta=1e-6)
        self.assertIn(j["angle_deg"], (-90.0, 90.0))
        self.assertEqual((j["stall_torque_nm"], j["voltage_v"], j["stall_status"]), (0.52, 5.0, "source"))
        self.assertAlmostEqual(j["margin"], 0.52 / esperado, delta=1e-4)
        # con la ficha de verdad (par de bloqueo y masa «fuente»): no pasa
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "enough_torque_unverified"))
        self.assertIn("rodilla", rec["message"])
        tipos = [(x["type"], x.get("datum")) for x in rec["data"]["to_review"]]
        self.assertEqual(tipos[:3], [("datasheet_not_measured", "stall_torque"), ("datasheet_not_measured", "mass_g"),
                                     ("datasheet_not_measured", "center_of_mass_mm")])
        self.assertEqual(sorted(x["mass"] for x in rec["data"]["to_review"][3:]),
                         sorted([f"plato_{i}" for i in range(1, 5)] + [f"apoyo_{i}" for i in range(1, 5)]))
        self.assertEqual(rec["thresholds"]["min_margin"]["origin"], "proposal")
        self.assertTrue(rec["complete"])

    def test_a_3_7_v_usa_0_42_y_a_4_5_v_la_fila_de_3_7_y_lo_dice_y_a_3_v_ficha_incompleta(self):
        rec37, _ = self.rodilla(parametros={"voltage_v": 3.7}, nombre="t37")
        [j] = rec37["data"]["joints"]
        self.assertEqual((j["stall_torque_nm"], j["voltage_v"]), (0.42, 3.7))
        self.assertAlmostEqual(j["margin"], 0.42 / j["max_torque_nm"], delta=1e-4)
        rec45, _ = self.rodilla(parametros={"voltage_v": 4.5}, nombre="t45")
        [j] = rec45["data"]["joints"]
        self.assertEqual((j["stall_torque_nm"], j["voltage_v"]), (0.42, 4.5))
        self.assertIn("there is no row for 4.5 V: the lower torque of the two rows around it (3.7 and 5 V), that of "
                      "3.7 V",
                      j["stall_origin"])
        rec3, _ = self.rodilla(parametros={"voltage_v": 3.0}, nombre="t3")
        self.assertEqual((rec3["verdict"], rec3["code"]), ("not_evaluable", "incomplete_datasheet"))
        self.assertIn("3 V", rec3["message"])
        self.assertIn("3.7 V", rec3["message"])
        self.assertIsNone(rec3["data"]["mjcf"])

    def test_los_cortes_a_90_llevan_el_peso_de_lo_que_cuelga_y_el_par_de_mj_inverse(self):
        rec, salida = self.rodilla()
        masas = por_id(rec["data"]["masses"])
        k = C.cargas_de(rec, salida)
        [j] = k["joints"]
        caso = next(x for x in k["cases"] if x["id"] == "hold_rodilla")
        self.assertEqual(caso["type"], "sustained")
        angulo = caso["pose"]["rodilla"]
        self.assertIn(angulo, (-90.0, 90.0))
        cortes = {tuple(c["between"]): c for c in caso["cuts"]}
        tibia = cortes[("tibia", "servo_rodilla")]
        self.assertEqual((tibia["on_body"], tibia["from_body"], tibia["joint"]), ("tibia", "servo_rodilla", "rodilla"))
        self.assertEqual(tibia["interfaces"], [{"component_part": "output", "connections": [f"plato_{i}" for i in range(1, 5)]},
                                               {"component_part": "idler", "connections": [f"apoyo_{i}" for i in range(1, 5)]}])
        peso = G * (masas["tibia"]["mass_g"] + 8 * M_PLATO + 100) / 1000
        for a, b in zip(tibia["force_n"], (0, -peso, 0)):      # recibe del servo lo que equilibra el peso (+Y)
            self.assertAlmostEqual(a, b, delta=1e-6)
        par = next(p["torque_nm"] for p in j["torque_by_angle"] if p["angle_deg"] == angulo)
        self.assertAlmostEqual(tibia["axis_moment_nm"], par, delta=1e-6)
        self.assertAlmostEqual(abs(par), rec["data"]["joints"][0]["max_torque_nm"], delta=1e-6)
        self.assertEqual(sorted(tibia["hanging"]), sorted(["tibia", "pie"] + [f"plato_{i}" for i in range(1, 5)]
                                                          + [f"apoyo_{i}" for i in range(1, 5)]))
        muslo = cortes[("muslo", "servo_rodilla")]
        self.assertEqual((muslo["on_body"], muslo["joint"], muslo["axis_moment_nm"]), ("muslo", None, None))
        peso_muslo = G * (masas["muslo"]["mass_g"] + 4 * M_MUSLO_T) / 1000
        for a, b in zip(muslo["force_n"], (0, -peso_muslo, 0)):
            self.assertAlmostEqual(a, b, delta=1e-6)
        # el bloqueo: el mismo corte, y a lo largo del eje solo el par de bloqueo en el sentido en que sostiene (el
        # del peso lo toma el tope): ±0,52 exacto, también el vector momento llevado a la recta del eje (Z por el origen)
        bloqueo = next(x for x in k["cases"] if x["id"] == "stall_rodilla")
        self.assertEqual((bloqueo["type"], bloqueo["pose"]), ("short_term", caso["pose"]))
        [b] = bloqueo["cuts"]
        self.assertEqual(b["between"], ["tibia", "servo_rodilla"])
        self.assertEqual(b["axis_moment_nm"], math.copysign(0.52, par))
        p0, F = np.asarray(b["point_mm"]) / 1000, np.asarray(b["force_n"])
        self.assertAlmostEqual(float(np.asarray(b["moment_nm"]) @ (0, 0, 1) + np.cross(p0, F)[2]),
                               math.copysign(0.52, par), delta=1e-9)
        # fuera del eje, el momento es el del peso, como en sostener
        for i in (0, 1):
            self.assertAlmostEqual(b["moment_nm"][i], tibia["moment_nm"][i], delta=1e-12)
        self.assertEqual(b["force_n"], tibia["force_n"])
        self.assertIn("The reaction of the stop is MISSING", bloqueo["note"])
        self.assertEqual(k["usage"], {"temperature_c": None, "holding_hours": None, "cycles": None,
                                    "undeclared": ["temperature_c", "holding_hours", "cycles"]})
        self.assertEqual(k["assembly"]["path"], "assembly.json")

    def test_la_misma_peticion_da_los_mismos_bytes_de_modelo_y_cargas(self):
        a, sa = self.rodilla(nombre="a")
        b, sb = self.rodilla(nombre="b")
        for clave in ("mjcf", "loads"):
            self.assertEqual(a["data"][clave], b["data"][clave])
            self.assertEqual((sa.parent / a["data"][clave]["path"]).read_bytes(),
                             (sb.parent / b["data"][clave]["path"]).read_bytes())

    def test_el_uso_pedido_va_al_fichero_de_cargas(self):
        rec, salida = self.rodilla(parametros={"temperature_c": 35, "cycles": 1000})
        self.assertEqual(C.cargas_de(rec, salida)["usage"], {"temperature_c": 35.0, "holding_hours": None,
                                                           "cycles": 1000, "undeclared": ["holding_hours"]})


class TodoMedido(C.ConCarpeta):
    def test_con_la_ficha_toda_medida_y_la_masa_de_cada_tornillo_pasa(self):
        c = PS.con_masa_de_tornillos(R.conjunto())
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual((rec["verdict"], rec["code"]), ("passes", "enough_torque"), rec["message"])
        self.assertEqual(rec["data"]["to_review"], [])
        self.assertIn("rodilla", rec["message"])

    def test_sin_la_masa_de_un_tornillo_que_se_mueve_no_pasa(self):
        c = PS.con_masa_de_tornillos(R.conjunto())
        del next(u for u in c["connections"] if u["id"] == "plato_3")["screw"]["mass_g"]
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "enough_torque_unverified"))
        self.assertEqual([(x["type"], x.get("mass")) for x in rec["data"]["to_review"]], [("assumed_mass", "plato_3")])

    def test_sin_la_masa_de_un_tornillo_fijo_pasa(self):
        # frente_1 rosca el muslo al servo, la base: su masa supuesta no entra en ningún par
        c = PS.con_masa_de_tornillos(R.conjunto())
        del next(u for u in c["connections"] if u["id"] == "frente_1")["screw"]["mass_g"]
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual(rec["code"], "enough_torque")

    def test_un_dato_de_ficha_fuente_impide_pasar(self):
        f = json.loads(PS.ficha_toda_medida())
        f["actuator"]["stall_torque"][1]["torque_nm"] = {"value": 0.52, "status": "source", "source": "emanual"}
        c = PS.con_masa_de_tornillos(R.conjunto())
        rec, _ = self.rodilla(c=c, ficha=R.texto_json(f))
        self.assertEqual(rec["code"], "enough_torque_unverified")
        self.assertEqual(rec["data"]["to_review"][0]["datum"], "stall_torque")


class NoSostiene(C.ConCarpeta):
    def test_lo_que_dice_que_lo_arreglaria_sostiene_al_volver_a_correr(self):
        c = R.conjunto()
        c["payloads"][0].update(mass_g=500, position_mm=[0, 120, -8])
        rec, _ = self.rodilla(c=c, nombre="long_running")
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "not_enough_torque"))
        [j] = rec["data"]["joints"]
        a = j["fix"]
        self.assertEqual((a["load"], a["distance_mm"]), ("pie", 120.0))
        # el par que pide con 500 g a 120 mm (tibia y tornillos aparte): g·0,5·0,12 = 0,588 N·m > 0,52
        self.assertGreater(j["max_torque_nm"], G * 0.5 * 0.12)
        self.assertLess(j["margin"], 1)
        for palabra in ("The motor of rodilla cannot hold the pose", "0.52 N·m at 5 V", f"{a['max_mass_g']:g}", "pie"):
            self.assertIn(palabra, rec["message"])
        con_menos = copy.deepcopy(c)
        con_menos["payloads"][0]["mass_g"] = a["max_mass_g"]
        rec_m, _ = self.rodilla(c=con_menos, nombre="menos")
        self.assertIn(rec_m["code"], ("low_torque_margin", "enough_torque_unverified", "enough_torque"), rec_m["message"])
        self.assertGreaterEqual(rec_m["data"]["joints"][0]["margin"], 1)
        mas_cerca = copy.deepcopy(c)
        mas_cerca["payloads"][0]["position_mm"] = [0, a["max_distance_mm"], -8]
        rec_c, _ = self.rodilla(c=mas_cerca, nombre="near")
        self.assertGreaterEqual(rec_c["data"]["joints"][0]["margin"], 1)
        self.assertNotEqual(rec_c["code"], "not_enough_torque")
        # y una décima más que lo dicho ya no sostiene: el número es el justo, no uno cualquiera
        de_mas = copy.deepcopy(c)
        de_mas["payloads"][0]["mass_g"] = a["max_mass_g"] + 1
        rec_d, _ = self.rodilla(c=de_mas, nombre="de_mas")
        self.assertEqual(rec_d["code"], "not_enough_torque")

    def test_con_un_contrapeso_corto_dice_cuanto_hace_falta_entre_dos_valores(self):
        # el pie (100 g a 42 mm) y un contrapeso de 50 g al otro lado, a −120 mm: g·(0,1·0,042 − 0,05·0,12) ≈ −0,018 N·m;
        # con 0,015 N·m de bloqueo (ficha de prueba) no sostiene, y el contrapeso que lo arregla está entre dos masas
        c = R.conjunto()
        c["payloads"].append({"id": "contrapeso", "mass_g": 50, "on": "tibia", "position_mm": [0, -120, -8]})
        f = json.loads(R.texto_ficha())
        for fila in f["actuator"]["stall_torque"]:
            fila["torque_nm"]["value"] = 0.015
        rec, _ = self.rodilla(c=c, ficha=R.texto_json(f), nombre="contrapeso")
        self.assertEqual(rec["code"], "not_enough_torque")
        a = rec["data"]["joints"][0]["fix"]
        # pie: 100 g → hay que subirlo (o bajar el contrapeso); el intervalo no contiene la masa de hoy
        i = next(n for n, k in enumerate(c["payloads"]) if k["id"] == a["load"])
        hoy = c["payloads"][i]["mass_g"]
        self.assertIn("between", rec["message"])
        self.assertGreater(a["min_mass_g"], 0)
        self.assertFalse(a["min_mass_g"] <= hoy <= a["max_mass_g"], a)
        for masa in (a["min_mass_g"], a["max_mass_g"]):
            c2 = copy.deepcopy(c)
            c2["payloads"][i]["mass_g"] = masa
            r2, _ = self.rodilla(c=c2, ficha=R.texto_json(f), nombre=f"contrapeso_{masa}")
            self.assertNotEqual(r2["code"], "not_enough_torque", (masa, r2["message"]))

    def test_margen_entre_1_y_el_minimo_da_sostiene_justo_y_el_minimo_se_puede_pedir(self):
        c = R.conjunto()
        c["payloads"][0]["mass_g"] = 1100
        rec, _ = self.rodilla(c=c, nombre="justa")
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "low_torque_margin"))
        m = rec["data"]["joints"][0]["margin"]
        self.assertTrue(1 <= m < 2, m)
        rec2, _ = self.rodilla(c=c, parametros={"min_margin": m * 0.99}, nombre="requested")
        self.assertEqual(rec2["code"], "enough_torque_unverified")
        self.assertEqual(rec2["thresholds"]["min_margin"]["origin"], "request")


class Rechazos(C.ConCarpeta):
    def test_una_medida_sin_laminado_da_pieza_sin_masa_y_no_se_estima(self):
        rec, _ = self.rodilla(modo="no_mass")
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "part_without_mass"))
        self.assertIn("muslo", rec["message"])
        self.assertEqual((rec["data"]["masses"], rec["data"]["mjcf"], rec["data"]["loads"]), ([], None, None))
        self.assertFalse(rec["complete"])

    def test_la_medida_de_otro_solido(self):
        otra = R.ficheros(R.replace(R.SERIE, tobillo_y=40.0))[R.TIBIA]
        rec, _ = self.rodilla(medidas_de={R.TIBIA: otra})
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "measure_receipt_of_another_solid"))
        self.assertIn("medidas/tibia.measure.json", rec["message"])

    def test_una_medida_que_no_es_un_recibo_de_medir(self):
        lanzar = self.t / "l"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="no_mass")
        ficheros["medidas/tibia.measure.json"] = b'{"format": "talos-receipt/1", "command": "prints"}'
        self.dejar(ficheros, lanzar)
        entradas, _ = C.entradas_de(PS.PETICION)
        rec = self.correr(entradas, lanzar=lanzar)[0]
        self.assertEqual((rec["code"], rec["verdict"]), ("invalid_measure_receipt", "rejected"))
        self.assertIn("prints", rec["message"])

    def test_dos_medidas_del_mismo_solido(self):
        lanzar = self.t / "l"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="no_mass")
        ficheros["medidas/otra.measure.json"] = ficheros["medidas/tibia.measure.json"]
        self.dejar(ficheros, lanzar)
        entradas, _ = C.entradas_de({**PS.PETICION, "measure_receipts": [*PS.PETICION["measure_receipts"], "medidas/otra.measure.json"]})
        rec = self.correr(entradas, lanzar=lanzar)[0]
        self.assertEqual(rec["code"], "invalid_measure_receipt")
        self.assertIn("two measurements of the same solid", rec["message"])

    def test_sin_base_sin_actuador_y_sin_juntas(self):
        c = R.conjunto()
        del c["base"]
        rec, _ = self.rodilla(c=c, nombre="sin_base")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("base", rec["message"])
        c = R.conjunto()
        del c["joints"][0]["actuator"]
        rec, _ = self.rodilla(c=c, nombre="sin_actuador")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("has no actuator", rec["message"])
        c = R.conjunto()
        c["joints"] = []
        rec, _ = self.rodilla(c=c, nombre="no_joints")
        self.assertEqual((rec["code"], rec["verdict"]), ("no_joints", "rejected"))

    def test_una_gravedad_nula_es_conjunto_invalido_y_no_un_trabajo_caido(self):
        c = R.conjunto()
        c["gravity"] = [0, 0, 0]
        rec, _ = self.rodilla(c=c, nombre="sin_gravedad")
        self.assertEqual((rec["code"], rec["verdict"]), ("invalid_assembly", "rejected"))
        self.assertIn("gravity", rec["message"])

    def test_ficha_sin_bloque_actuador_y_sin_masa(self):
        f = json.loads(R.texto_ficha())
        f["type"] = "passive"
        del f["actuator"]
        rec, _ = self.rodilla(ficha=R.texto_json(f), nombre="passive")
        self.assertEqual((rec["code"], rec["verdict"]), ("datasheet_without_actuator", "rejected"))
        self.assertIn("servo_rodilla", rec["message"])
        f = json.loads(R.texto_ficha())
        f["mass_g"] = {"value": None, "status": "not_published"}
        rec, _ = self.rodilla(ficha=R.texto_json(f), nombre="no_mass")
        self.assertEqual((rec["code"], rec["verdict"]), ("incomplete_datasheet", "not_evaluable"))
        self.assertIn("the mass", rec["message"])


class ModeloRoto(C.ConCarpeta):
    def test_un_mjcf_que_mujoco_no_carga_no_se_da_por_bueno(self):
        from talos_trabajadores.simula import modelo as MO
        real = MO.inercial

        def roto(lista):
            t = real(lista)
            return t.replace('mass="', 'mass="-') if t and any(m.tipo == "part" and m.id == "tibia" for m in lista) \
                else t
        with mock.patch.object(MO, "inercial", roto):
            rec, salida = self.rodilla()
        self.assertEqual((rec["verdict"], rec["code"]), ("not_evaluable", "model_does_not_load"))
        self.assertTrue((salida.parent / rec["data"]["mjcf"]["path"]).is_file())
        self.assertIsNone(rec["data"]["loads"])
        self.assertEqual(rec["data"]["joints"], [])

    def test_una_masa_del_modelo_que_no_es_la_suma_da_masa_no_cuadra(self):
        from talos_trabajadores.simula import modelo as MO
        real = MO.masa_g
        with mock.patch.object(MO, "masa_g", lambda model: real(model) * (1 + 1e-5)):
            rec, _ = self.rodilla()
        self.assertEqual((rec["verdict"], rec["code"]), ("not_evaluable", "mass_mismatch"))


if __name__ == "__main__":
    unittest.main()
