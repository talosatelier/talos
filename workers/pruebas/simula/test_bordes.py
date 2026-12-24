"""Bordes de simula por la orden entera: el servo en un soporte y la barra en un adaptador (cortes isostáticos con las
dos maneras de declarar padre e hijo), el actuador sin uniones, filas de la ficha repetidas o que no llegan a la
tensión pedida, límites raros, medidas sin masa, un cuerpo llamado «world» y el orden de los rechazos (el servo
montado al revés, que antes se rechazaba aquí, está en test_servo_al_reves.py). Cada esperado sale de una fórmula o de una regla escrita aquí."""

from __future__ import annotations

import json
import math
import unittest

from talos_trabajadores.simula.codigos import PRECEDENCIA

from . import _comun as C
from ._comun import G
from .test_cadena import ConPiezas, ficha_servo
from .test_peor_postura import FIJ, GR, carga, cubo, junta_x, servo_x, uniones_x

Q = (0, 20, 30)


def tornillo(ident, une, pos, masa_g=0.3):
    return {"id": ident, "type": "screw", "joins": une, "position_mm": list(pos), "axis": [0, 0, -1],
            "screw": {"designation": "M2x6", "threads_into": "plastic", "mass_g": masa_g}}


class SoporteYAdaptador(ConPiezas):
    """s8: el servo atornillado a un soporte, atornillado a la base; la barra atornillada a un adaptador, atornillado
    a la salida. Cadena abierta: cada corte es isostático."""

    def conjunto(self, padre: str, hijo: str) -> dict:
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80)),
                              "support": cubo((0, 10, 20)), "adaptador": cubo((0, 20, 40), 3)},
                             {"base": 2.0, "barra": GR, "support": GR, "adaptador": 0.027})
        u = uniones_x("servo", Q, "support", "adaptador")
        for x in u:
            x["screw"]["mass_g"] = 0.3
        return {"format": "talos-assembly/1", "name": "support", "base": "base", "gravity": [0, 0, -1],
                "parts": piezas, "components": [servo_x("servo", Q)],
                "connections": u + [tornillo("u_soporte_base", ["support", "base"], (0, 10, 10)),
                                tornillo("u_barra_adaptador", ["barra", "adaptador"], (0, 20, 45))],
                "joints": [junta_x("codo", padre, hijo, "servo", Q)],
                "payloads": [carga("m_barra", 30, "barra", (0, 20, 80)), carga("m_adaptador", 2, "adaptador", (0, 20, 40)),
                           carga("m_soporte", 4, "support", (0, 10, 20))]}

    def test_declare_como_declare_padre_e_hijo_salen_los_mismos_cuatro_cortes_con_fuerzas(self):
        vistos = []
        for padre, hijo in (("base", "barra"), ("support", "adaptador")):
            rec, salida = self.correr_conjunto(self.conjunto(padre, hijo),
                                               {"datasheets/servo.json": ficha_servo(fijaciones=FIJ)}, nombre=padre)
            k = C.cargas_de(rec, salida)
            caso = next(x for x in k["cases"] if x["id"] == "hold_codo")
            cortes = {tuple(x["between"]): x for x in caso["cuts"]}
            self.assertEqual(sorted(cortes), sorted([("adaptador", "servo"), ("support", "servo"),
                                                     ("support", "base"), ("barra", "adaptador")]))
            for x in cortes.values():
                self.assertFalse(x["statically_indeterminate"], x["between"])
                self.assertIsNotNone(x["force_n"], x["between"])
            # por la salida cuelga barra + adaptador (con sus cargas) y los dos tornillos de ese lado
            colgado = 30 + 2 + 0.3 + 0.3 + self.masa(rec, "barra") + self.masa(rec, "adaptador")
            sal = cortes[("adaptador", "servo")]
            self.assertAlmostEqual(math.dist(sal["force_n"], (0, 0, 0)), colgado / 1000 * G, delta=1e-9)
            # (sin los 0,035 g de los dos cubos, (30 + 2 + 0,3 + 0,3) g · g = 0,319697 N)
            [j] = rec["data"]["joints"]
            self.assertAlmostEqual(sal["axis_moment_nm"], j["torque_nm"], delta=1e-9)
            self.assertEqual([x for x in rec["data"]["to_review"] if x["type"] == "actuator_without_connections"], [])
            vistos.append({e: (x["force_n"], x["moment_nm"], x["on_body"]) for e, x in cortes.items()})
        self.assertEqual(vistos[0], vistos[1])


class SinUniones(ConPiezas):
    def test_el_actuador_sin_uniones_lo_dice_en_la_nota_y_en_a_mirar(self):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80))}, {"base": 2.0, "barra": GR})
        c = {"format": "talos-assembly/1", "name": "suelto", "base": "base", "gravity": [0, 0, -1],
             "parts": piezas, "components": [servo_x("servo", Q)],
             "connections": [uniones_x("servo", Q, "base", "barra")[0]],          # solo el cuerpo a la base
             "joints": [junta_x("codo", "base", "barra", "servo", Q)],
             "payloads": [carga("m_barra", 30, "barra", (0, 20, 80))]}
        c["connections"][0]["screw"]["mass_g"] = 0.3
        rec, salida = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo(fijaciones=FIJ)})
        sin = [x for x in rec["data"]["to_review"] if x["type"] == "actuator_without_connections"]
        self.assertEqual([(x["joint"], x["side"], x["component"]) for x in sin], [("codo", "child", "servo")])
        self.assertEqual(rec["code"], "enough_torque_unverified")
        k = C.cargas_de(rec, salida)
        b = next(x for x in k["cases"] if x["id"] == "stall_codo")
        self.assertEqual(b["cuts"], [])
        self.assertIn("has no connections with its `child` (barra): on that side there is no cut to calculate", b["note"])
        s = next(x for x in k["cases"] if x["id"] == "hold_codo")
        self.assertIn("there is no cut to calculate", s["note"])


class Barra(ConPiezas):
    """Una barra con una carga de 30 g a 50 mm del eje, que a ±90° pide g·(30 + mb)·0,05 N·m."""

    def conjunto(self, nombre_barra="barra", limites=(-90, 90)):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), nombre_barra: cubo((0, 20, 80))},
                             {"base": 2.0, nombre_barra: GR})
        return {"format": "talos-assembly/1", "name": "barra", "base": "base", "gravity": [0, 0, -1],
                "parts": piezas, "components": [servo_x("servo", Q)],
                "joints": [junta_x("codo", "base", nombre_barra, "servo", Q, limites)],
                "payloads": [carga("m_barra", 30, nombre_barra, (0, 20, 80))]}

    @staticmethod
    def ficha(filas):
        f = ficha_servo()
        f["actuator"]["stall_torque"] = [{"voltage_v": t, "torque_nm": {"value": p, "status": "measured", "note": "prueba"}}
                                        for t, p in filas]
        return f

    def test_dos_filas_de_la_misma_tension_en_los_dos_ordenes_son_ficha_invalida(self):
        for n, filas in enumerate((((5.0, 1.0), (5.0, 0.1)), ((5.0, 0.1), (5.0, 1.0)))):
            rec, _ = self.correr_conjunto(self.conjunto(), {"datasheets/servo.json": self.ficha(filas)}, nombre=f"f{n}")
            self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_datasheet"))
            self.assertIn("same voltage (5 V)", rec["message"])

    def test_entre_dos_filas_usa_el_menor_par_de_las_dos_y_lo_dice(self):
        rec, _ = self.correr_conjunto(self.conjunto(), {"datasheets/servo.json": self.ficha(((3.7, 1.0), (6.0, 0.25)))},
                                      {"voltage_v": 5.0})
        [j] = rec["data"]["joints"]
        self.assertEqual((j["stall_torque_nm"], j["voltage_v"]), (min(1.0, 0.25), 5.0))
        self.assertIn("the lower torque of the two rows around it (3.7 and 6 V), that of 6 V", j["stall_origin"])
        self.assertNotIn("safe side", j["stall_origin"])
        # por encima de la fila más alta, esa fila, y dice que por encima el par no está en la ficha
        rec, _ = self.correr_conjunto(self.conjunto(), {"datasheets/servo.json": self.ficha(((3.7, 1.0), (6.0, 0.25)))},
                                      {"voltage_v": 7.0}, nombre="t7")
        [j] = rec["data"]["joints"]
        self.assertEqual(j["stall_torque_nm"], 0.25)
        self.assertIn("the highest in the datasheet (above it, the torque is not in the datasheet)", j["stall_origin"])

    def test_limites_cero_cero_una_postura_y_los_que_no_contienen_el_cero_o_invertidos_conjunto_invalido(self):
        rec, _ = self.correr_conjunto(self.conjunto(limites=(0, 0)), {"datasheets/servo.json": ficha_servo()})
        [j] = rec["data"]["joints"]
        self.assertEqual(j["angle_deg"], 0.0)
        self.assertEqual(j["search"]["method"], "closed_form")
        self.assertEqual(j["max_torque_nm"], 0.0)        # a 0° la carga cuelga bajo el eje (en la vertical de g)
        self.assertIsNone(j["margin"])
        for n, lim in enumerate(((30, 30), (90, -90))):
            rec, _ = self.correr_conjunto(self.conjunto(limites=lim), {"datasheets/servo.json": ficha_servo()},
                                          nombre=f"l{n}")
            self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_assembly"))
            self.assertIn("do not contain zero", rec["message"])

    def test_una_medida_con_masa_cero_o_negativa_es_medida_invalida(self):
        for n, masa in enumerate((0, -1.5)):
            c = self.conjunto()
            ruta = self.lanzar / "medidas/barra.json"
            r = json.loads(ruta.read_text(encoding="utf-8"))
            r["data"]["mass"]["value_g"] = masa
            ruta.write_text(json.dumps(r), encoding="utf-8")
            rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()}, nombre=f"m{n}")
            self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_measure_receipt"))
            self.assertIn("mass > 0", rec["message"])

    def test_par_bloqueo_vacio_es_ficha_sin_actuador(self):
        rec, _ = self.correr_conjunto(self.conjunto(), {"datasheets/servo.json": self.ficha(())}, esquema=False)
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "datasheet_without_actuator"))
        self.assertIn("servo", rec["message"])

    def test_un_cuerpo_llamado_world_es_conjunto_invalido_y_no_modelo_no_carga(self):
        rec, _ = self.correr_conjunto(self.conjunto("world"), {"datasheets/servo.json": ficha_servo()})
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_assembly"))
        self.assertIn("“world”", rec["message"])
        self.assertIsNone(rec["data"]["mjcf"])


class Precedencia(ConPiezas):
    """Las dos parejas que la revisión encontró cruzadas con PRECEDENCIA: se corrigió el orden del código."""

    def test_sin_juntas_y_sin_base_da_conjunto_invalido_que_va_antes(self):
        c = Barra.conjunto(self)
        del c["base"]
        c["joints"] = []
        del c["components"]
        rec, _ = self.correr_conjunto(c, {})
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("it has no base", rec["message"])
        self.assertLess(PRECEDENCIA.index("invalid_assembly"), PRECEDENCIA.index("no_joints"))

    def test_ficha_con_tipo_mal_y_sin_actuador_da_ficha_invalida_que_va_antes(self):
        f = ficha_servo()
        f["type"] = "actuadorr"
        del f["actuator"]
        rec, _ = self.correr_conjunto(Barra.conjunto(self), {"datasheets/servo.json": f}, esquema=False)
        self.assertEqual(rec["code"], "invalid_datasheet")
        self.assertLess(PRECEDENCIA.index("invalid_datasheet"), PRECEDENCIA.index("datasheet_without_actuator"))


if __name__ == "__main__":
    unittest.main()
