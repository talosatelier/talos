"""`actuator_body_on` en simula (encargo D2, D-059 ampliado). Cada par esperado sale de una estática escrita aquí
(Σ (rᵢ − q) × mᵢ·g · e con las masas y los centros del recibo, girados con una rotación propia), no del código de
simula.

- La rodilla de pie (X': base la tibia, cuelgan el muslo, el cuerpo del servo y sus tornillos): el par a cada ángulo
  del barrido es el de la estática, a 1e-6 N·m, y la carga del pie, que ahora va en la base, no cuenta.
- La pata con dos servos en el muslo: la peor postura de la cadera, con todo estirado y horizontal, pide g·Σ mᵢ·xᵢ de
  todo lo que cuelga de ella; la de la rodilla, lo mismo con lo que cuelga de la rodilla.
- El servo al revés de la revisión de C4 (s7) ya se declara y da la estática; sin el campo, el mensaje dice qué
  unión va al lado equivocado."""

from __future__ import annotations

import json
import math
import unittest

import numpy as np

from . import _comun as C
from ._comun import G
from .test_cadena import ConPiezas, ficha_servo
from .test_peor_postura import FIJ, GR, cubo, junta_x, servo_x, uniones_x

from test_parts import _pata_dos_servos as P2  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _rodilla as R  # noqa: E402

TOL_NM = 1e-6


def giro(eje, grados: float) -> np.ndarray:
    """Rodrigues, mano derecha (escrito aquí: no es el de simula)."""
    k = np.asarray(eje, dtype=float)
    k = k / np.linalg.norm(k)
    a = math.radians(grados)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def par_estatico(masas: list, gravedad, q, e, mover) -> float:
    """El par que tiene que hacer el actuador (N·m, a lo largo de `e`) para sostener `masas` (filas del recibo, g y
    mm), cada centro llevado a la postura con `mover(fila) → punto`: −Σ ((r − q) × m·g)·e."""
    g = np.asarray(gravedad, dtype=float)
    g = g / np.linalg.norm(g) * G
    e = np.asarray(e, dtype=float)
    e = e / np.linalg.norm(e)
    q = np.asarray(q, dtype=float)
    return -sum(float(np.cross((mover(m) - q) / 1000, m["mass_g"] / 1000 * g) @ e) for m in masas)


class RodillaDePie(C.ConCarpeta):
    def test_el_par_a_cada_angulo_es_el_de_la_estatica_del_muslo_colgado_de_la_tibia(self):
        c = R.desde_la_tibia(R.conjunto())
        rec, salida = self.rodilla(c=c, nombre="xp")
        self.assertEqual(rec["verdict"], "to_review", rec["message"])
        masas = {m["id"]: m for m in rec["data"]["masses"]}
        cuelgan = [m for m in masas.values() if m["moves"]]
        self.assertEqual(sorted(m["id"] for m in cuelgan),
                         sorted(["muslo", "servo_rodilla", "frente_1", "frente_2", "frente_3", "frente_4"]))
        self.assertFalse(masas["pie"]["moves"])
        self.assertFalse(masas["tibia"]["moves"])
        j = c["joints"][0]
        q, e = j["axis"]["point_mm"], j["axis"]["direction"]
        [junta] = C.cargas_de(rec, salida)["joints"]
        self.assertEqual(len(junta["torque_by_angle"]), 37)         # −90…90 cada 5°
        for fila in junta["torque_by_angle"]:
            a = fila["angle_deg"]
            Rg = giro(e, a)
            esperado = par_estatico(cuelgan, c["gravity"], q, e,
                                    lambda m: Rg @ (np.asarray(m["center_mm"]) - q) + np.asarray(q))
            self.assertAlmostEqual(fila["torque_nm"], esperado, delta=TOL_NM, msg=a)
        [d] = rec["data"]["joints"]
        self.assertAlmostEqual(d["max_torque_nm"], max(abs(f["torque_nm"]) for f in junta["torque_by_angle"]), delta=TOL_NM)

    def test_colgada_la_carga_del_pie_si_cuenta_y_de_pie_no(self):
        x, _ = self.rodilla(nombre="x")
        xp, _ = self.rodilla(c=R.desde_la_tibia(R.conjunto()), nombre="xp")
        mx = {m["id"]: m["moves"] for m in x["data"]["masses"]}
        mp = {m["id"]: m["moves"] for m in xp["data"]["masses"]}
        self.assertTrue(mx["pie"])
        self.assertFalse(mp["pie"])
        # lo que se mueve en una es lo que queda quieto en la otra (salvo nada: todo es de un lado o del otro)
        self.assertEqual({k for k, v in mx.items() if v}, {k for k, v in mp.items() if not v})


class PataDosServos(C.ConCarpeta):
    def test_la_cadera_y_la_rodilla_piden_la_estatica_de_lo_que_cuelga_de_cada_una(self):
        lanzar = self.t / "lanzar_pata"
        self.dejar(P2.ficheros("simulate"), lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_SIMULA)
        rec, _, salida = self.correr(entradas, extra, nombre="pata", lanzar=lanzar)
        self.assertNotEqual(rec["verdict"], "rejected", rec["message"])
        c = P2.conjunto()
        masas = rec["data"]["masses"]
        por_cuerpo = {}
        for m in masas:
            por_cuerpo.setdefault(m["body"], []).append(m["id"])
        # el cuerpo del servo de la cadera va con el muslo; su salida no se separa (la masa entera va con el cuerpo)
        self.assertEqual(sorted(por_cuerpo["cadera"]), ["cadera", "cadera_a_1", "cadera_a_2"])
        self.assertEqual(sorted(por_cuerpo["muslo"]), ["muslo", "muslo_a_1", "muslo_a_2", "muslo_b_1", "muslo_b_2",
                                                       "servo_cadera", "servo_rodilla"])
        self.assertEqual(sorted(por_cuerpo["tibia"]), ["pie", "tibia", "tibia_b_1", "tibia_b_2"])
        juntas = {j["id"]: j for j in c["joints"]}
        filas = {j["id"]: j for j in rec["data"]["joints"]}

        def mover(postura):
            """El centro de cada masa en la postura: la tibia gira con la rodilla y después todo con la cadera."""
            hc, rd = juntas["cadera_cabeceo"], juntas["rodilla"]
            Rc, Rr = giro(hc["axis"]["direction"], postura["cadera_cabeceo"]), giro(rd["axis"]["direction"],
                                                                                    postura["rodilla"])
            qc, qr = np.asarray(hc["axis"]["point_mm"], float), np.asarray(rd["axis"]["point_mm"], float)

            def f(m):
                p = np.asarray(m["center_mm"], float)
                if m["body"] == "tibia":
                    p = Rr @ (p - qr) + qr
                if m["body"] in ("muslo", "tibia"):
                    p = Rc @ (p - qc) + qc
                return p
            return f
        resultados = {}
        for jid, cuerpos in (("cadera_cabeceo", ("muslo", "tibia")), ("rodilla", ("tibia",))):
            fila = filas[jid]
            post = fila["pose"]
            cuelgan = [m for m in masas if m["body"] in cuerpos]
            f = mover(post)
            q = f({"center_mm": juntas[jid]["axis"]["point_mm"], "body": "muslo" if jid == "rodilla" else "cadera"})
            e = (giro(juntas["cadera_cabeceo"]["axis"]["direction"], post["cadera_cabeceo"])
                 @ np.asarray(juntas[jid]["axis"]["direction"], float))
            esperado = par_estatico(cuelgan, c["gravity"], q, e, f)
            self.assertAlmostEqual(fila["torque_nm"], esperado, delta=TOL_NM, msg=jid)
            resultados[jid] = (post, esperado, cuelgan)
        # la cadera: todo estirado y horizontal, g·Σ mᵢ·xᵢ (todos los centros en z = 0)
        post, par, cuelgan = resultados["cadera_cabeceo"]
        self.assertEqual(post, {"cadera_cabeceo": 0, "rodilla": 0})
        self.assertAlmostEqual(abs(par), G * sum(m["mass_g"] / 1000 * m["center_mm"][0] / 1000 for m in cuelgan),
                               delta=TOL_NM)
        for m in cuelgan:
            self.assertAlmostEqual(m["center_mm"][2], 0.0, places=9, msg=m["id"])
        # a mano: la carga sola, 100 g a 84 mm de la cadera
        self.assertAlmostEqual(0.1 * G * 0.084, 0.08238, places=5)
        # la rodilla: la tibia horizontal (cadera + rodilla = 0), g·Σ mᵢ·(xᵢ − 42)
        post, par, cuelgan = resultados["rodilla"]
        self.assertEqual(post["cadera_cabeceo"] + post["rodilla"], 0)
        self.assertAlmostEqual(abs(par), G * sum(m["mass_g"] / 1000 * (m["center_mm"][0] - P2.RODILLA_X) / 1000
                                                 for m in cuelgan), delta=TOL_NM)
        # el fichero de cargas: la fuerza de cada corte es el peso de lo que cuelga de él
        k = C.cargas_de(rec, salida)
        peso = {m["id"]: m["mass_g"] / 1000 * G for m in masas}
        for caso in k["cases"]:
            for x in caso["cuts"]:
                self.assertFalse(x["statically_indeterminate"], (caso["id"], x["between"]))
                self.assertAlmostEqual(np.linalg.norm(x["force_n"]), sum(peso[i] for i in x["hanging"]),
                                       delta=1e-6, msg=(caso["id"], x["between"]))


class AlReves(ConPiezas):
    """s7 de la revisión de C4: el cuerpo del servo atornillado a la pieza que gira y la salida a la base."""

    def conjunto(self) -> dict:
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80))}, {"base": 2.0, "barra": GR})
        return {"format": "talos-assembly/1", "name": "reves", "base": "base", "gravity": [0, 0, -1],
                "parts": piezas, "components": [servo_x("servo", (0, 20, 30))],
                "connections": uniones_x("servo", (0, 20, 30), "barra", "base"),       # cuerpo → barra, salida → base
                "joints": [junta_x("codo", "base", "barra", "servo", (0, 20, 30))]}

    def test_sin_el_campo_dice_que_union_va_al_lado_equivocado_y_con_el_da_la_estatica(self):
        c = self.conjunto()
        rec, _ = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo(fijaciones=FIJ)}, nombre="sin")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("joint codo moves nothing: connection", rec["message"])
        self.assertIn("actuator_body_on: child", rec["message"])
        self.assertNotIn("the other way round", C.DECLARACION["description"])
        c["joints"][0]["actuator_body_on"] = "child"
        rec, salida = self.correr_conjunto(c, {"datasheets/servo.json": ficha_servo(fijaciones=FIJ)}, nombre="con")
        self.assertNotEqual(rec["verdict"], "rejected", rec["message"])
        masas = rec["data"]["masses"]
        self.assertTrue(next(m for m in masas if m["id"] == "servo")["moves"])
        j = c["joints"][0]
        q, e = j["axis"]["point_mm"], j["axis"]["direction"]
        [junta] = C.cargas_de(rec, salida)["joints"]
        for fila in junta["torque_by_angle"]:
            Rg = giro(e, fila["angle_deg"])
            esperado = par_estatico([m for m in masas if m["moves"]], c["gravity"], q, e,
                                    lambda m: Rg @ (np.asarray(m["center_mm"]) - q) + np.asarray(q))
            self.assertAlmostEqual(fila["torque_nm"], esperado, delta=TOL_NM, msg=fila["angle_deg"])


class Reflejo(C.ConCarpeta):
    def test_explicito_padre_da_los_mismos_datos_que_sin_el_campo(self):
        a, sa = self.rodilla(nombre="sin")
        c = R.conjunto()
        c["joints"][0]["actuator_body_on"] = "parent"
        b, sb = self.rodilla(c=c, nombre="con")
        quitar = ("mjcf", "loads")
        self.assertEqual({k: v for k, v in a["data"].items() if k not in quitar},
                         {k: v for k, v in b["data"].items() if k not in quitar})
        self.assertEqual(a["data"]["mjcf"], b["data"]["mjcf"])     # el MJCF no lleva el conjunto: mismos bytes
        ka, kb = C.cargas_de(a, sa), C.cargas_de(b, sb)
        ka.pop("assembly"), kb.pop("assembly")                     # la huella del conjunto sí cambia
        self.assertEqual(json.dumps(ka, sort_keys=True), json.dumps(kb, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
