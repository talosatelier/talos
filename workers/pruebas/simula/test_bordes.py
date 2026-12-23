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
    return {"id": ident, "tipo": "tornillo", "une": une, "posicion_mm": list(pos), "eje": [0, 0, -1],
            "tornillo": {"designacion": "M2x6", "rosca_en": "plastico", "masa_g": masa_g}}


class SoporteYAdaptador(ConPiezas):
    """s8: el servo atornillado a un soporte, atornillado a la base; la barra atornillada a un adaptador, atornillado
    a la salida. Cadena abierta: cada corte es isostático."""

    def conjunto(self, padre: str, hijo: str) -> dict:
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80)),
                              "soporte": cubo((0, 10, 20)), "adaptador": cubo((0, 20, 40), 3)},
                             {"base": 2.0, "barra": GR, "soporte": GR, "adaptador": 0.027})
        u = uniones_x("servo", Q, "soporte", "adaptador")
        for x in u:
            x["tornillo"]["masa_g"] = 0.3
        return {"formato": "talos-conjunto/1", "nombre": "soporte", "base": "base", "gravedad": [0, 0, -1],
                "piezas": piezas, "componentes": [servo_x("servo", Q)],
                "uniones": u + [tornillo("u_soporte_base", ["soporte", "base"], (0, 10, 10)),
                                tornillo("u_barra_adaptador", ["barra", "adaptador"], (0, 20, 45))],
                "juntas": [junta_x("codo", padre, hijo, "servo", Q)],
                "cargas": [carga("m_barra", 30, "barra", (0, 20, 80)), carga("m_adaptador", 2, "adaptador", (0, 20, 40)),
                           carga("m_soporte", 4, "soporte", (0, 10, 20))]}

    def test_declare_como_declare_padre_e_hijo_salen_los_mismos_cuatro_cortes_con_fuerzas(self):
        vistos = []
        for padre, hijo in (("base", "barra"), ("soporte", "adaptador")):
            rec, salida = self.correr_conjunto(self.conjunto(padre, hijo),
                                               {"fichas/servo.json": ficha_servo(fijaciones=FIJ)}, nombre=padre)
            k = C.cargas_de(rec, salida)
            caso = next(x for x in k["casos"] if x["id"] == "sostener_codo")
            cortes = {tuple(x["entre"]): x for x in caso["cortes"]}
            self.assertEqual(sorted(cortes), sorted([("adaptador", "servo"), ("soporte", "servo"),
                                                     ("soporte", "base"), ("barra", "adaptador")]))
            for x in cortes.values():
                self.assertFalse(x["hiperestatico"], x["entre"])
                self.assertIsNotNone(x["fuerza_n"], x["entre"])
            # por la salida cuelga barra + adaptador (con sus cargas) y los dos tornillos de ese lado
            colgado = 30 + 2 + 0.3 + 0.3 + self.masa(rec, "barra") + self.masa(rec, "adaptador")
            sal = cortes[("adaptador", "servo")]
            self.assertAlmostEqual(math.dist(sal["fuerza_n"], (0, 0, 0)), colgado / 1000 * G, delta=1e-9)
            # (sin los 0,035 g de los dos cubos, (30 + 2 + 0,3 + 0,3) g · g = 0,319697 N)
            [j] = rec["datos"]["juntas"]
            self.assertAlmostEqual(sal["momento_eje_nm"], j["par_nm"], delta=1e-9)
            self.assertEqual([x for x in rec["datos"]["a_mirar"] if x["tipo"] == "actuador_sin_uniones"], [])
            vistos.append({e: (x["fuerza_n"], x["momento_nm"], x["sobre"]) for e, x in cortes.items()})
        self.assertEqual(vistos[0], vistos[1])


class SinUniones(ConPiezas):
    def test_el_actuador_sin_uniones_lo_dice_en_la_nota_y_en_a_mirar(self):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80))}, {"base": 2.0, "barra": GR})
        c = {"formato": "talos-conjunto/1", "nombre": "suelto", "base": "base", "gravedad": [0, 0, -1],
             "piezas": piezas, "componentes": [servo_x("servo", Q)],
             "uniones": [uniones_x("servo", Q, "base", "barra")[0]],          # solo el cuerpo a la base
             "juntas": [junta_x("codo", "base", "barra", "servo", Q)],
             "cargas": [carga("m_barra", 30, "barra", (0, 20, 80))]}
        c["uniones"][0]["tornillo"]["masa_g"] = 0.3
        rec, salida = self.correr_conjunto(c, {"fichas/servo.json": ficha_servo(fijaciones=FIJ)})
        sin = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "actuador_sin_uniones"]
        self.assertEqual([(x["junta"], x["lado"], x["componente"]) for x in sin], [("codo", "hijo", "servo")])
        self.assertEqual(rec["codigo"], "sostiene_sin_contrastar")
        k = C.cargas_de(rec, salida)
        b = next(x for x in k["casos"] if x["id"] == "bloqueo_codo")
        self.assertEqual(b["cortes"], [])
        self.assertIn("has no connections with its `hijo` (barra): on that side there is no cut to calculate", b["nota"])
        s = next(x for x in k["casos"] if x["id"] == "sostener_codo")
        self.assertIn("there is no cut to calculate", s["nota"])


class Barra(ConPiezas):
    """Una barra con una carga de 30 g a 50 mm del eje, que a ±90° pide g·(30 + mb)·0,05 N·m."""

    def conjunto(self, nombre_barra="barra", limites=(-90, 90)):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), nombre_barra: cubo((0, 20, 80))},
                             {"base": 2.0, nombre_barra: GR})
        return {"formato": "talos-conjunto/1", "nombre": "barra", "base": "base", "gravedad": [0, 0, -1],
                "piezas": piezas, "componentes": [servo_x("servo", Q)],
                "juntas": [junta_x("codo", "base", nombre_barra, "servo", Q, limites)],
                "cargas": [carga("m_barra", 30, nombre_barra, (0, 20, 80))]}

    @staticmethod
    def ficha(filas):
        f = ficha_servo()
        f["actuador"]["par_bloqueo"] = [{"tension_v": t, "par_nm": {"valor": p, "estado": "medido", "nota": "prueba"}}
                                        for t, p in filas]
        return f

    def test_dos_filas_de_la_misma_tension_en_los_dos_ordenes_son_ficha_invalida(self):
        for n, filas in enumerate((((5.0, 1.0), (5.0, 0.1)), ((5.0, 0.1), (5.0, 1.0)))):
            rec, _ = self.correr_conjunto(self.conjunto(), {"fichas/servo.json": self.ficha(filas)}, nombre=f"f{n}")
            self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "ficha_invalida"))
            self.assertIn("same voltage (5 V)", rec["mensaje"])

    def test_entre_dos_filas_usa_el_menor_par_de_las_dos_y_lo_dice(self):
        rec, _ = self.correr_conjunto(self.conjunto(), {"fichas/servo.json": self.ficha(((3.7, 1.0), (6.0, 0.25)))},
                                      {"tension_v": 5.0})
        [j] = rec["datos"]["juntas"]
        self.assertEqual((j["par_bloqueo_nm"], j["tension_v"]), (min(1.0, 0.25), 5.0))
        self.assertIn("the lower torque of the two rows around it (3.7 and 6 V), that of 6 V", j["bloqueo_origen"])
        self.assertNotIn("safe side", j["bloqueo_origen"])
        # por encima de la fila más alta, esa fila, y dice que por encima el par no está en la ficha
        rec, _ = self.correr_conjunto(self.conjunto(), {"fichas/servo.json": self.ficha(((3.7, 1.0), (6.0, 0.25)))},
                                      {"tension_v": 7.0}, nombre="t7")
        [j] = rec["datos"]["juntas"]
        self.assertEqual(j["par_bloqueo_nm"], 0.25)
        self.assertIn("the highest in the datasheet (above it, the torque is not in the datasheet)", j["bloqueo_origen"])

    def test_limites_cero_cero_una_postura_y_los_que_no_contienen_el_cero_o_invertidos_conjunto_invalido(self):
        rec, _ = self.correr_conjunto(self.conjunto(limites=(0, 0)), {"fichas/servo.json": ficha_servo()})
        [j] = rec["datos"]["juntas"]
        self.assertEqual(j["angulo_grados"], 0.0)
        self.assertEqual(j["busqueda"]["metodo"], "cerrado")
        self.assertEqual(j["par_max_nm"], 0.0)        # a 0° la carga cuelga bajo el eje (en la vertical de g)
        self.assertIsNone(j["margen"])
        for n, lim in enumerate(((30, 30), (90, -90))):
            rec, _ = self.correr_conjunto(self.conjunto(limites=lim), {"fichas/servo.json": ficha_servo()},
                                          nombre=f"l{n}")
            self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "conjunto_invalido"))
            self.assertIn("do not contain zero", rec["mensaje"])

    def test_una_medida_con_masa_cero_o_negativa_es_medida_invalida(self):
        for n, masa in enumerate((0, -1.5)):
            c = self.conjunto()
            ruta = self.lanzar / "medidas/barra.json"
            r = json.loads(ruta.read_text(encoding="utf-8"))
            r["datos"]["masa"]["valor_g"] = masa
            ruta.write_text(json.dumps(r), encoding="utf-8")
            rec, _ = self.correr_conjunto(c, {"fichas/servo.json": ficha_servo()}, nombre=f"m{n}")
            self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "medida_invalida"))
            self.assertIn("masa > 0", rec["mensaje"])

    def test_par_bloqueo_vacio_es_ficha_sin_actuador(self):
        rec, _ = self.correr_conjunto(self.conjunto(), {"fichas/servo.json": self.ficha(())}, esquema=False)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "ficha_sin_actuador"))
        self.assertIn("servo", rec["mensaje"])

    def test_un_cuerpo_llamado_world_es_conjunto_invalido_y_no_modelo_no_carga(self):
        rec, _ = self.correr_conjunto(self.conjunto("world"), {"fichas/servo.json": ficha_servo()})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "conjunto_invalido"))
        self.assertIn("“world”", rec["mensaje"])
        self.assertIsNone(rec["datos"]["mjcf"])


class Precedencia(ConPiezas):
    """Las dos parejas que la revisión encontró cruzadas con PRECEDENCIA: se corrigió el orden del código."""

    def test_sin_juntas_y_sin_base_da_conjunto_invalido_que_va_antes(self):
        c = Barra.conjunto(self)
        del c["base"]
        c["juntas"] = []
        del c["componentes"]
        rec, _ = self.correr_conjunto(c, {})
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("it has no base", rec["mensaje"])
        self.assertLess(PRECEDENCIA.index("conjunto_invalido"), PRECEDENCIA.index("sin_juntas"))

    def test_ficha_con_tipo_mal_y_sin_actuador_da_ficha_invalida_que_va_antes(self):
        f = ficha_servo()
        f["tipo"] = "actuadorr"
        del f["actuador"]
        rec, _ = self.correr_conjunto(Barra.conjunto(self), {"fichas/servo.json": f}, esquema=False)
        self.assertEqual(rec["codigo"], "ficha_invalida")
        self.assertLess(PRECEDENCIA.index("ficha_invalida"), PRECEDENCIA.index("ficha_sin_actuador"))


if __name__ == "__main__":
    unittest.main()
