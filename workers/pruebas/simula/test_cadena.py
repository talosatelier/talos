"""Conjuntos hechos aquí con piezas de caja (recibos de `medir` de verdad con el laminado sintético) y fichas de
prueba de un servo (todo «medido», con nota): una barra impresa con una carga, y cadera y rodilla encadenadas. El par
esperado sale de la estática escrita en la prueba: gravedad −Y, ejes Z; a ±90° un punto (0, y) queda a |y| del eje en
horizontal, así que el par vale g·Σ m·|y − y_eje| de lo que cuelga."""

from __future__ import annotations

import json
import unittest

from encaja import _comun as EC

from . import _comun as C
from ._comun import G, PS

from test_parts import _solido as S  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

NOTA = "dato de la prueba (workers/pruebas/simula/test_cadena.py), no de un servo de verdad"


def dato(valor):
    return {"value": valor, "status": "measured", "note": NOTA}


def ficha_servo(masa_g: float = 10.0, par_nm: float = 1.0, fijaciones=()) -> dict:
    """Un servo de prueba: cubo de 10 mm centrado en su eje (Z por el origen), todo medido; `fijaciones`: [(id, parte,
    (x, y, z))] con el tornillo entrando a −Z."""
    fij = [{"id": i, "on": parte, "position_mm": dato(list(p)), "axis": [0, 0, -1],
            "thread": {"type": "metric", "designation": dato("M2"), "usable_depth_mm": dato(4)}}
           for i, parte, p in fijaciones]
    return {"format": "talos-datasheet/1", "name": "servo de prueba", "manufacturer": "prueba", "type": "actuator",
            "sources": [{"id": "hoja", "title": "Hoja de la prueba", "url": "https://example.com/hoja",
                         "read_on": "2026-11-30"}],
            "mass_g": dato(masa_g), "center_of_mass_mm": dato([0, 0, 0]),
            "box_mm": {"x": dato(10), "y": dato(10), "z": dato(10)},
            "shapes": [{"type": "box", "component_part": "body", "min": [-5, -5, -5], "max": [5, 5, 5], "status": "measured",
                        "note": NOTA}],
            "mounting_holes": fij,
            "actuator": {"axis": {"point_mm": dato([0, 0, 0]), "direction": [0, 0, 1]},
                         "voltage_v": {"min": dato(4.0), "max": dato(6.0), "recommended": dato(5.0)},
                         "stall_torque": [{"voltage_v": 5.0, "torque_nm": dato(par_nm)}]}}


class ConPiezas(C.ConCarpeta):
    def piezas(self, cajas: dict, gramos: dict) -> list:
        """Escribe en time/submit cada pieza (caja en el conjunto, (x0, y0, z0, x1, y1, z1)) en su sistema propio (z = 0
        abajo) y su medida; → las piezas del conjunto."""
        out = []
        for ident, k in cajas.items():
            posicion = (0, 0, k[2])
            step = S.texto_step(EC.a_su_sistema(EC.caja(*k), posicion))
            ruta = f"parts/{ident}.step"
            self.dejar({ruta: step, f"medidas/{ident}.json":
                        PS.recibo_de_medir(ruta, step, S.recibo_sintetico(ruta, step, gramos[ident]))})
            out.append({"id": ident, "solid": ruta, "placement": {"position_mm": list(posicion)}})
        return out

    def correr_conjunto(self, c: dict, fichas: dict, parametros: dict | None = None, nombre: str = "trabajo",
                        esquema: bool = True) -> tuple:
        """`esquema=False`: las fichas no se miran contra su esquema (las que tienen que llegar rotas)."""
        self.assertEqual([], C.errores_de_esquema(c, EC.ESQUEMA_CONJUNTO))
        for ruta, f in fichas.items():
            if esquema:
                self.assertEqual([], C.errores_de_esquema(f, EC.ESQUEMA_FICHA))
            self.dejar({ruta: json.dumps(f).encode()})
        self.dejar({"assembly.json": json.dumps(c).encode()})
        pet = {"assembly": "assembly.json", "solids": [p["solid"] for p in c["parts"]], "datasheets": list(fichas),
               "measure_receipts": [f"medidas/{p['id']}.json" for p in c["parts"]]}
        entradas, _ = C.entradas_de(pet)
        rec, _, salida = self.correr(entradas, parametros, nombre=nombre)
        return rec, salida

    @staticmethod
    def masa(rec: dict, ident: str) -> float:
        return next(m["mass_g"] for m in rec["data"]["masses"] if m["id"] == ident)


def junta(ident, padre, hijo, actuador, y):
    return {"id": ident, "type": "revolute", "parent": padre, "child": hijo, "actuator": actuador,
            "axis": {"point_mm": [0, y, 0], "direction": [0, 0, 1]}, "limits_deg": [-90, 90]}


def servo(ident, y):
    return {"id": ident, "datasheet": "datasheets/servo.json", "placement": {"position_mm": [0, y, 0]}}


class BarraConCarga(ConPiezas):
    def test_par_es_g_por_m1_r1_mas_m2_r2_y_pasa_con_todo_medido(self):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": (-2, -40, -2, 2, 0, 2)},
                             {"base": 2.0, "barra": 0.8})
        c = {"format": "talos-assembly/1", "name": "barra", "base": "base", "gravity": [0, -1, 0],
             "parts": piezas, "components": [servo("servo", 0)],
             "joints": [junta("codo", "base", "barra", "servo", 0)],
             "payloads": [{"id": "peso", "mass_g": 30, "on": "barra", "position_mm": [0, -40, 0]}]}
        rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()})
        m1 = self.masa(rec, "barra")
        self.assertAlmostEqual(m1, 0.8, delta=0.005)
        esperado = G * (m1 * 20 + 30 * 40) * 1e-6           # r1 = 20 mm (centro de la barra), r2 = 40 mm
        [j] = rec["data"]["joints"]
        self.assertAlmostEqual(j["max_torque_nm"], esperado, delta=1e-7)
        self.assertEqual(abs(j["angle_deg"]), 90.0)
        # sin tornillos entre el servo y la base ni entre el servo y la barra, el fichero de cargas no tiene esos
        # cortes: no pasa (con todo lo demás medido, solo por eso)
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "enough_torque_unverified"))
        self.assertEqual([(x["type"], x["joint"], x["side"]) for x in rec["data"]["to_review"]],
                         [("actuator_without_connections", "codo", "parent"), ("actuator_without_connections", "codo", "child")])
        self.assertEqual(j["search"]["method"], "closed_form")


class SeCaeriaDeLado(ConPiezas):
    def test_un_brazo_que_volcaria_su_base_sostiene_y_el_recibo_dice_que_no_se_mira_si_se_cae(self):
        # una base de 20 mm posada en el suelo (x de −10 a 10) con un brazo tumbado y 30 g a x = 60: el centro de masas de
        # todo queda fuera de la base, y de verdad se caería. El modelo tiene la base fija al mundo.
        piezas = self.piezas({"base": (-10, -10, -5, 10, 10, 5), "brazo": (0, -2, 5, 60, 2, 7)}, {"base": 4.0, "brazo": 0.5})
        c = {"format": "talos-assembly/1", "name": "brazo tumbado", "base": "base", "gravity": [0, -1, 0],
             "parts": piezas, "components": [servo("servo", 0)],
             "joints": [{**junta("hombro", "base", "brazo", "servo", 0), "limits_deg": [-10, 10]}],
             "payloads": [{"id": "peso", "mass_g": 30, "on": "brazo", "position_mm": [60, 0, 6]}]}
        rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()})
        masas = {m["id"]: m["mass_g"] for m in rec["data"]["masses"]}
        x = (masas["brazo"] * 30 + 30 * 60) / sum(masas.values())
        self.assertGreater(x, 10)
        self.assertEqual(rec["code"], "enough_torque_unverified", rec["message"])
        [dice] = [t for t in rec["scope"]["does_not_cover"] if "tips over" in t]
        self.assertIn("the base is fixed to the world", dice)


class CaderaYRodilla(ConPiezas):
    def test_el_par_de_la_cadera_incluye_lo_que_cuelga_de_la_rodilla(self):
        piezas = self.piezas({"pelvis": (-10, 0, -5, 10, 10, 5), "muslo": (-3, -40, -3, 3, -6, 3),
                              "tibia": (-3, -80, -3, 3, -52, 3)}, {"pelvis": 2.0, "muslo": 1.5, "tibia": 1.2})
        c = {"format": "talos-assembly/1", "name": "pata", "base": "pelvis", "gravity": [0, -1, 0],
             "parts": piezas, "components": [servo("servo_cadera", 0), servo("servo_rodilla", -46)],
             "joints": [junta("cadera", "pelvis", "muslo", "servo_cadera", 0),
                        junta("rodilla", "muslo", "tibia", "servo_rodilla", -46)],
             "payloads": [{"id": "pie", "mass_g": 20, "on": "tibia", "position_mm": [0, -80, 0]}]}
        rec, salida = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()})
        mm, mt = self.masa(rec, "muslo"), self.masa(rec, "tibia")
        # muslo centro y = −23; servo de la rodilla (10 g) en y = −46, con el muslo; tibia y = −66; pie y = −80
        cadera = G * (mm * 23 + 10 * 46 + mt * 66 + 20 * 80) * 1e-6
        rodilla = G * (mt * (66 - 46) + 20 * (80 - 46)) * 1e-6
        juntas = {j["id"]: j for j in rec["data"]["joints"]}
        self.assertAlmostEqual(juntas["cadera"]["max_torque_nm"], cadera, delta=1e-7)
        self.assertAlmostEqual(juntas["rodilla"]["max_torque_nm"], rodilla, delta=1e-7)
        self.assertGreater(cadera, rodilla)
        mueve = {m["id"]: m["moves"] for m in rec["data"]["masses"]}
        self.assertEqual(mueve, {"pelvis": False, "muslo": True, "tibia": True, "servo_cadera": False,
                                 "servo_rodilla": True, "pie": True})
        # sin uniones entre los servos y las piezas: actuator_without_connections por cada lado de cada junta
        self.assertEqual(rec["code"], "enough_torque_unverified")
        self.assertEqual({x["type"] for x in rec["data"]["to_review"]}, {"actuator_without_connections"})
        self.assertEqual(len(rec["data"]["to_review"]), 4)
        # la cota de la cadera (g·Σ m·distancia más larga al eje) es la pata estirada: el máximo
        self.assertAlmostEqual(juntas["cadera"]["torque_bound_nm"], cadera, delta=1e-7)
        # el MJCF anida la tibia dentro del muslo, y el muslo dentro de la pelvis
        xml = (salida.parent / rec["data"]["mjcf"]["path"]).read_text(encoding="utf-8")
        self.assertLess(xml.index('name="pelvis"'), xml.index('name="muslo"'))
        self.assertLess(xml.index('name="muslo"'), xml.index('name="tibia"'))
        self.assertEqual(xml.count("</body>"), 3)

    def test_un_servo_de_la_rodilla_flojo_falla_y_dice_cuanto_pie_aguanta(self):
        piezas = self.piezas({"pelvis": (-10, 0, -5, 10, 10, 5), "muslo": (-3, -40, -3, 3, -6, 3),
                              "tibia": (-3, -80, -3, 3, -52, 3)}, {"pelvis": 2.0, "muslo": 1.5, "tibia": 1.2})
        c = {"format": "talos-assembly/1", "name": "pata", "base": "pelvis", "gravity": [0, -1, 0],
             "parts": piezas, "components": [servo("servo_cadera", 0), servo("servo_rodilla", -46)],
             "joints": [junta("cadera", "pelvis", "muslo", "servo_cadera", 0),
                        junta("rodilla", "muslo", "tibia", "servo_rodilla", -46)],
             "payloads": [{"id": "pie", "mass_g": 20, "on": "tibia", "position_mm": [0, -80, 0]}]}
        f = ficha_servo(par_nm=0.005)            # la rodilla pide ~0,0069 N·m: 0,005 no basta
        rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": f})
        self.assertEqual(rec["code"], "not_enough_torque")
        # la junta más justa es la de menos margen; aquí las dos fallan y la cadera, que pide más, es la peor
        self.assertTrue(rec["message"].startswith("The motor of cadera cannot hold the pose"))


if __name__ == "__main__":
    unittest.main()


class CorteHiperestatico(ConPiezas):
    def test_un_cuerpo_unido_por_dos_caminos_da_cortes_hiperestaticos_sin_fuerzas_y_el_par_sigue(self):
        # la barra va a la salida del servo por un tornillo y además por un tirante atornillado a la barra y a la salida:
        # quitar cualquier corte deja otro camino a la base, así que ninguno se calcula
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": (-2, -40, 5, 2, 0, 7),
                              "tirante": (-6, -10, 7, 6, -6, 9)}, {"base": 2.0, "barra": 0.1, "tirante": 0.1})

        def tornillo(ident, une, pos, fijacion=None):
            u = {"id": ident, "type": "screw", "joins": une, "position_mm": list(pos), "axis": [0, 0, -1],
                 "screw": {"designation": "M2x4", "threads_into": "metal", "mass_g": 0.2}}
            if fijacion:
                u["mounting_hole"] = fijacion
            return u
        c = {"format": "talos-assembly/1", "name": "lazo", "base": "base", "gravity": [0, -1, 0],
             "parts": piezas, "components": [servo("servo", 0)],
             "connections": [tornillo("u1", ["barra", "servo"], (3, -3, 7), "s1"),
                         tornillo("u2", ["tirante", "barra"], (0, -8, 9)),
                         tornillo("u3", ["tirante", "servo"], (-3, -8, 9), "s2")],
             "joints": [junta("codo", "base", "barra", "servo", 0)]}
        f = ficha_servo(fijaciones=[("s1", "output", (3, -3, 5)), ("s2", "output", (-3, -8, 5))])
        rec, salida = self.correr_conjunto(c, {"datasheets/servo.json": f})
        k = C.cargas_de(rec, salida)
        sostener = next(x for x in k["cases"] if x["id"] == "hold_codo")
        self.assertEqual(sorted(tuple(x["between"]) for x in sostener["cuts"]),
                         [("barra", "servo"), ("tirante", "barra"), ("tirante", "servo")])
        for corte in sostener["cuts"]:
            self.assertTrue(corte["statically_indeterminate"], corte["between"])
            self.assertEqual((corte["force_n"], corte["moment_nm"], corte["axis_moment_nm"], corte["on_body"]),
                             (None, None, None, None))
        bloqueo = next(x for x in k["cases"] if x["id"] == "stall_codo")
        self.assertEqual(sorted(tuple(x["between"]) for x in bloqueo["cuts"]), [("barra", "servo"), ("tirante", "servo")])
        self.assertGreater(rec["data"]["joints"][0]["max_torque_nm"], 0)
