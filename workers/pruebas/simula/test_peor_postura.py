"""La peor postura por la orden entera (piezas de caja con recibos de `medir` de verdad, fichas de prueba): cadenas en
que la junta de abajo cambia el par de la de arriba y al revés, la cota segura que demuestra o no, el paso grande, y el
eje fuera del origen en los cortes y en lo que arreglaría. Cada esperado sale de la estática escrita aquí."""

from __future__ import annotations

import math
import unittest

import numpy as np

from . import _comun as C
from ._comun import G
from .test_cadena import ConPiezas, ficha_servo

RY90 = np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]])          # giro de 90° alrededor de Y: Z del servo → +X
FIJ = [("s1", "output", (0, 3, 5)), ("c1", "body", (0, -4, -5))]
M_TORNILLO = 1e-6                                                # g: el tornillo no cambia el par (< 1e-11 N·m)
GR = 0.008                                                       # g: cada pieza es un cubo de 2 mm (8 mm³)


def cubo(centro, lado=2.0):
    """Un cubo centrado en `centro`; laminado a 1 g/cm³ (lado³/1000 g; GR con el de 2 mm)."""
    x, y, z = centro
    h = lado / 2
    return (x - h, y - h, z - h, x + h, y + h, z + h)


def carga(ident, gramos, en, centro):
    return {"id": ident, "mass_g": gramos, "on": en, "position_mm": list(centro)}


def servo_x(ident, pos):
    return {"id": ident, "datasheet": "datasheets/servo.json",
            "placement": {"position_mm": list(pos), "rotation": {"axis": [0, 1, 0], "degrees": 90}}}


def junta_x(ident, padre, hijo, actuador, punto, limites=(-90, 90)):
    return {"id": ident, "type": "revolute", "parent": padre, "child": hijo, "actuator": actuador,
            "axis": {"point_mm": list(punto), "direction": [1, 0, 0]}, "limits_deg": list(limites)}


def uniones_x(servo, pos, padre, hijo):
    """Un tornillo del cuerpo del servo (girado como servo_x) al padre y otro de su salida al hijo, en sus
    fijaciones."""
    out = []
    for ident, x, fij in ((f"u_{servo}_c", padre, FIJ[1]), (f"u_{servo}_s", hijo, FIJ[0])):
        out.append({"id": ident, "type": "screw", "joins": [x, servo], "mounting_hole": fij[0],
                    "position_mm": list(RY90 @ np.asarray(fij[2], dtype=float) + np.asarray(pos, dtype=float)),
                    "axis": list(RY90 @ np.array([0, 0, -1.0])),
                    "screw": {"designation": "M2x4", "threads_into": "metal", "mass_g": M_TORNILLO}})
    return out


class Cadenas(ConPiezas):
    def pata_s2(self, limites=(-90, 90), par_nm=0.12, con_uniones=False, nombre="trabajo"):
        """s2 (b): cadera en el origen y rodilla en (0, 0, −40), ejes X, g −Z; muslo 20 g en z −20, servo de la
        rodilla 10 g en la rodilla, tibia 20 g en (0, 30, −40), pie 50 g en (0, 60, −40): la rodilla doblada a cero.
        Las piezas son cubos de 2 mm (su masa del laminado, mm y mt, en esos centros) y los 20 g, cargas."""
        piezas = self.piezas({"pelvis": (-10, 0, -5, 10, 10, 5), "muslo": cubo((0, 0, -20)),
                              "tibia": cubo((0, 30, -40))}, {"pelvis": 2.0, "muslo": GR, "tibia": GR})
        c = {"format": "talos-assembly/1", "name": "pata", "base": "pelvis", "gravity": [0, 0, -1],
             "parts": piezas, "components": [servo_x("s_cadera", (0, 0, 0)), servo_x("s_rodilla", (0, 0, -40))],
             "joints": [junta_x("cadera", "pelvis", "muslo", "s_cadera", (0, 0, 0), limites),
                        junta_x("rodilla", "muslo", "tibia", "s_rodilla", (0, 0, -40), limites)],
             "payloads": [carga("m_muslo", 20, "muslo", (0, 0, -20)), carga("m_tibia", 20, "tibia", (0, 30, -40)),
                        carga("pie", 50, "tibia", (0, 60, -40))]}
        if con_uniones:
            c["connections"] = (uniones_x("s_cadera", (0, 0, 0), "pelvis", "muslo")
                            + uniones_x("s_rodilla", (0, 0, -40), "muslo", "tibia"))
        rec, salida = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo(par_nm=par_nm, fijaciones=FIJ)},
                                           nombre=nombre)
        return rec, salida, self.masa(rec, "muslo") + 20, self.masa(rec, "tibia") + 20

    def test_cadena_la_cadera_pide_mas_con_la_rodilla_estirada_y_da_sostiene_justo(self):
        rec, salida, mm, mt = self.pata_s2(con_uniones=True)
        # Σ m·d con la pata estirada (rodilla a −90°): muslo·20 + 10·40 + tibia·70 + 50·100 g·mm
        cadera = G * (mm * 20 + 10 * 40 + mt * 70 + 50 * 100) * 1e-6
        self.assertAlmostEqual(cadera, 0.1 * G * 0.072, delta=2e-4)           # con 20 g y 20 g, 0,070608 N·m
        rodilla = G * (mt * 30 + 50 * 60) * 1e-6
        j = {x["id"]: x for x in rec["data"]["joints"]}
        self.assertAlmostEqual(j["cadera"]["max_torque_nm"], cadera, delta=1e-8)
        self.assertAlmostEqual(j["cadera"]["torque_bound_nm"], cadera, delta=1e-8)
        self.assertAlmostEqual(j["cadera"]["pose"]["rodilla"], -90.0, delta=1e-4)
        self.assertEqual(j["cadera"]["search"]["method"], "grid_and_climb")
        self.assertEqual(j["cadera"]["search"]["joints"], ["cadera", "rodilla"])
        self.assertAlmostEqual(j["rodilla"]["max_torque_nm"], rodilla, delta=1e-8)
        self.assertAlmostEqual(j["cadera"]["margin"], 0.12 / cadera, delta=1e-6)
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "low_torque_margin"))
        self.assertIn("cadera", rec["message"])
        # hold_cadera va en esa postura (las dos juntas) y su corte con la salida lleva ese par a lo largo del eje
        k = C.cargas_de(rec, salida)
        caso = next(x for x in k["cases"] if x["id"] == "hold_cadera")
        self.assertEqual(caso["pose"], j["cadera"]["pose"])
        [corte] = [x for x in caso["cuts"] if x["joint"] == "cadera"]
        self.assertAlmostEqual(corte["axis_moment_nm"], j["cadera"]["torque_nm"], delta=1e-9)
        self.assertAlmostEqual(abs(corte["axis_moment_nm"]), cadera, delta=1e-8)
        # el barrido de torque_by_angle es el de la cadera con la rodilla en esa postura: no pasa del exacto
        [jk] = [x for x in k["joints"] if x["id"] == "cadera"]
        self.assertLessEqual(max(abs(p["torque_nm"]) for p in jk["torque_by_angle"]), j["cadera"]["max_torque_nm"] + 1e-12)
        self.assertEqual([x for x in rec["data"]["to_review"] if x["type"] == "actuator_without_connections"], [])

    def test_con_la_cota_que_alcanza_sostiene_y_con_la_que_no_queda_sin_contrastar(self):
        # par de bloqueo 1,0: la cota de la cadera (7200 g·mm) deja ~14× → demostrado, «sostiene»
        rec, _, mm, mt = self.pata_s2(par_nm=1.0, con_uniones=True)
        self.assertEqual((rec["verdict"], rec["code"]), ("passes", "enough_torque"), rec["data"]["to_review"])
        # límites ±10° y 0,12 N·m: lo encontrado deja más de 2× y la cota (la de cualquier postura) no
        rec, _, mm, mt = self.pata_s2(limites=(-10, 10), con_uniones=True, nombre="limites")
        j = {x["id"]: x for x in rec["data"]["joints"]}
        cota = G * (mm * 20 + 10 * 40 + mt * 70 + 50 * 100) * 1e-6
        self.assertAlmostEqual(j["cadera"]["torque_bound_nm"], cota, delta=1e-8)
        self.assertGreater(j["cadera"]["margin"], 2)
        self.assertLess(0.12 / cota, 2)
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "enough_torque_unverified"))
        sin = [x for x in rec["data"]["to_review"] if x["type"] == "worst_pose_not_proven"]
        self.assertEqual([x["joint"] for x in sin], ["cadera"])
        self.assertIn("things not verified", rec["message"])
        self.assertIn("the worst pose of cadera was searched for", rec["message"])
        # la rodilla con ±10°: su cota (g·(tibia·30 + 50·60)) deja 0,12/0,0355 ≈ 3,4×: demostrada, sin entrada
        self.assertNotIn("rodilla", [x["joint"] for x in sin])

    def test_la_junta_de_arriba_cambia_la_gravedad_que_ve_la_de_abajo(self):
        # m1b: cadera eje Y; «giro» eje Z en (0, 0, −40), paralelo a g con todo a cero; pie 50 g a 30 mm de su eje.
        # Con la cadera a ±90° el eje de «giro» queda horizontal: m·g·r = 0,05·g·0,030 → bloqueo 0,02 → 1,36×
        piezas = self.piezas({"pelvis": (-10, 0, -5, 10, 10, 5), "muslo": cubo((0, 0, -20)),
                              "tibia": cubo((19, 0, -40))}, {"pelvis": 2.0, "muslo": GR, "tibia": GR})
        c = {"format": "talos-assembly/1", "name": "arriba", "base": "pelvis", "gravity": [0, 0, -1],
             "parts": piezas,
             "components": [{"id": "s_cadera", "datasheet": "datasheets/fuerte.json",
                              "placement": {"position_mm": [0, 0, 0], "rotation": {"axis": [1, 0, 0], "degrees": -90}}},
                             {"id": "s_giro", "datasheet": "datasheets/servo.json", "placement": {"position_mm": [0, 0, -40]}}],
             "joints": [{"id": "cadera", "type": "revolute", "parent": "pelvis", "child": "muslo", "actuator": "s_cadera",
                         "axis": {"point_mm": [0, 0, 0], "direction": [0, 1, 0]}, "limits_deg": [-90, 90]},
                        {"id": "giro", "type": "revolute", "parent": "muslo", "child": "tibia", "actuator": "s_giro",
                         "axis": {"point_mm": [0, 0, -40], "direction": [0, 0, 1]}, "limits_deg": [-90, 90]}],
             "payloads": [{"id": "pie", "mass_g": 50, "on": "tibia", "position_mm": [30, 0, -40]}]}
        rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo(par_nm=0.02),
                                          "datasheets/fuerte.json": ficha_servo(par_nm=1.0)})
        mt = self.masa(rec, "tibia")
        giro = G * (50 * 30 + mt * 19) * 1e-6                  # la tibia, centrada a 19 mm del eje
        j = {x["id"]: x for x in rec["data"]["joints"]}
        self.assertAlmostEqual(j["giro"]["max_torque_nm"], giro, delta=1e-9)
        self.assertAlmostEqual(abs(j["giro"]["pose"]["cadera"]), 90.0, delta=1e-4)
        self.assertEqual(j["giro"]["search"]["joints"], ["cadera", "giro"])
        self.assertAlmostEqual(j["giro"]["margin"], 0.02 / giro, delta=1e-6)
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "low_torque_margin"))
        self.assertIn("giro", rec["message"])

    def test_una_junta_sola_da_el_maximo_exacto_con_cualquier_paso_y_el_contrato_no_admite_90(self):
        # s2 (a): 611,8 g a 100 mm con el brazo a 45° (en (0, r, r)): m·g·r a −45°, que una rejilla de 30° no mira
        r = 100 / math.sqrt(2)
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 0, 1))},
                             {"base": 2.0, "barra": GR})
        c = {"format": "talos-assembly/1", "name": "p45", "base": "base", "gravity": [0, 0, -1],
             "parts": piezas, "components": [servo_x("servo", (0, 0, 0))],
             "joints": [junta_x("codo", "base", "barra", "servo", (0, 0, 0))],
             "payloads": [{"id": "peso", "mass_g": 611.8, "on": "barra", "position_mm": [0, r, r]}]}
        for n, parametros in enumerate((None, {"step_deg": 30})):
            rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()}, parametros, nombre=f"p{n}")
            mb = self.masa(rec, "barra")
            [j] = rec["data"]["joints"]
            # la barra (centrada a 1 mm del eje) mueve el máximo menos de lo que pesa: entre m·g·r y m·g·r + mb·g·1 mm
            self.assertGreaterEqual(j["max_torque_nm"], 0.6118 * G * 0.1 - 1e-9)
            self.assertLessEqual(j["max_torque_nm"], (611.8 * 100 + mb * 1) * G * 1e-6 + 1e-9)
            self.assertAlmostEqual(j["angle_deg"], -45.0, delta=0.01)
            self.assertEqual(j["search"]["method"], "closed_form")
            self.assertEqual((rec["code"]), "low_torque_margin")
        from talos_trabajadores.comun.peticion import PeticionMal
        with self.assertRaises(PeticionMal):
            self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo()}, {"step_deg": 90}, nombre="p90")
        self.assertEqual(C.DECLARACION["input"]["properties"]["step_deg"]["maximum"], 30)


class EjeFueraDelOrigen(ConPiezas):
    """El eje de la junta en (0, 20, 30), X; servo girado como servo_x. El brazo se mide desde el eje, no desde el
    origen (los mutantes C y D de la revisión)."""
    Q = (0, 20, 30)

    def conjunto(self, uniones: bool, carga_g: float = 0, carga_mm: float = 0):
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80))},
                             {"base": 2.0, "barra": GR})
        c = {"format": "talos-assembly/1", "name": "fuera", "base": "base", "gravity": [0, 0, -1],
             "parts": piezas, "components": [servo_x("servo", self.Q)],
             "joints": [junta_x("codo", "base", "barra", "servo", self.Q)],
             "payloads": [carga("m_barra", 30, "barra", (0, 20, 80))]}
        if uniones:
            c["connections"] = uniones_x("servo", self.Q, "base", "barra")
        if carga_g:
            c["payloads"].append(carga("peso", carga_g, "barra", (0, self.Q[1], self.Q[2] + carga_mm)))
        return c

    def test_el_corte_de_la_salida_lleva_el_par_de_la_junta_medido_desde_su_eje(self):
        rec, salida = self.correr_conjunto(self.conjunto(True), {"datasheets/servo.json": ficha_servo(fijaciones=FIJ)})
        mb = self.masa(rec, "barra") + 30
        [j] = rec["data"]["joints"]
        self.assertAlmostEqual(j["max_torque_nm"], G * mb * 50 * 1e-6, delta=1e-9)     # centro a 50 mm del eje
        k = C.cargas_de(rec, salida)
        caso = next(x for x in k["cases"] if x["id"] == "hold_codo")
        [corte] = [x for x in caso["cuts"] if x["joint"] == "codo"]
        self.assertAlmostEqual(corte["axis_moment_nm"], j["torque_nm"], delta=1e-9)
        # bloqueo: a lo largo del eje solo el par de bloqueo (1,0), con el signo con que sostiene
        b = next(x for x in k["cases"] if x["id"] == "stall_codo")
        [cb] = b["cuts"]
        self.assertEqual(cb["axis_moment_nm"], math.copysign(1.0, j["torque_nm"]))
        q, p0, F = np.asarray(self.Q, dtype=float), np.asarray(cb["point_mm"]), np.asarray(cb["force_n"])
        e = np.array([1.0, 0, 0])
        self.assertAlmostEqual(float(e @ (np.asarray(cb["moment_nm"]) + np.cross((p0 - q) / 1000, F))),
                               math.copysign(1.0, j["torque_nm"]), delta=1e-9)

    def test_lo_que_arreglaria_se_mide_desde_el_eje(self):
        # barra (mb a 50 mm, con su carga de 30 g) y carga «peso» de 50 g a 40 mm, en la misma recta desde el eje: a ±90°
        # par = g·(mb·50 + 50·40); con bloqueo 0,02 N·m no sostiene. La carga que admite más escala es «peso»: su masa
        # como mucho (0,02/g·1e6 − mb·50)/40 g, su distancia como mucho (0,02/g·1e6 − mb·50)/50 mm, a 0,1 hacia abajo
        rec, _ = self.correr_conjunto(self.conjunto(False, 50, 40), {"datasheets/servo.json": ficha_servo(par_nm=0.02)})
        mb = self.masa(rec, "barra") + 30
        self.assertEqual(rec["code"], "not_enough_torque")
        [j] = rec["data"]["joints"]
        self.assertAlmostEqual(j["max_torque_nm"], G * (mb * 50 + 50 * 40) * 1e-6, delta=1e-9)
        libre = 0.02 / G * 1e6 - mb * 50                                            # g·mm que le quedan a la carga
        a = j["fix"]
        self.assertEqual(a["load"], "peso")
        self.assertAlmostEqual(a["max_mass_g"], math.floor(libre / 40 * 10) / 10, delta=1e-9)
        self.assertAlmostEqual(a["max_distance_mm"], math.floor(libre / 50 * 10) / 10, delta=1e-9)
        self.assertAlmostEqual(a["distance_mm"], 40.0, delta=1e-9)
        self.assertIn("checked", rec["message"])


if __name__ == "__main__":
    unittest.main()
