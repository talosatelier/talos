"""`actuador_cuerpo_en` en simula (encargo D2, D-059 ampliado). Cada par esperado sale de una estática escrita aquí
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
    return -sum(float(np.cross((mover(m) - q) / 1000, m["masa_g"] / 1000 * g) @ e) for m in masas)


class RodillaDePie(C.ConCarpeta):
    def test_el_par_a_cada_angulo_es_el_de_la_estatica_del_muslo_colgado_de_la_tibia(self):
        c = R.desde_la_tibia(R.conjunto())
        rec, salida = self.rodilla(c=c, nombre="xp")
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        masas = {m["id"]: m for m in rec["datos"]["masas"]}
        cuelgan = [m for m in masas.values() if m["mueve"]]
        self.assertEqual(sorted(m["id"] for m in cuelgan),
                         sorted(["muslo", "servo_rodilla", "frente_1", "frente_2", "frente_3", "frente_4"]))
        self.assertFalse(masas["pie"]["mueve"])
        self.assertFalse(masas["tibia"]["mueve"])
        j = c["juntas"][0]
        q, e = j["eje"]["punto_mm"], j["eje"]["direccion"]
        [junta] = C.cargas_de(rec, salida)["juntas"]
        self.assertEqual(len(junta["par_por_angulo"]), 37)         # −90…90 cada 5°
        for fila in junta["par_por_angulo"]:
            a = fila["angulo_grados"]
            Rg = giro(e, a)
            esperado = par_estatico(cuelgan, c["gravedad"], q, e,
                                    lambda m: Rg @ (np.asarray(m["centro_mm"]) - q) + np.asarray(q))
            self.assertAlmostEqual(fila["par_nm"], esperado, delta=TOL_NM, msg=a)
        [d] = rec["datos"]["juntas"]
        self.assertAlmostEqual(d["par_max_nm"], max(abs(f["par_nm"]) for f in junta["par_por_angulo"]), delta=TOL_NM)

    def test_colgada_la_carga_del_pie_si_cuenta_y_de_pie_no(self):
        x, _ = self.rodilla(nombre="x")
        xp, _ = self.rodilla(c=R.desde_la_tibia(R.conjunto()), nombre="xp")
        mx = {m["id"]: m["mueve"] for m in x["datos"]["masas"]}
        mp = {m["id"]: m["mueve"] for m in xp["datos"]["masas"]}
        self.assertTrue(mx["pie"])
        self.assertFalse(mp["pie"])
        # lo que se mueve en una es lo que queda quieto en la otra (salvo nada: todo es de un lado o del otro)
        self.assertEqual({k for k, v in mx.items() if v}, {k for k, v in mp.items() if not v})


class PataDosServos(C.ConCarpeta):
    def test_la_cadera_y_la_rodilla_piden_la_estatica_de_lo_que_cuelga_de_cada_una(self):
        lanzar = self.t / "lanzar_pata"
        self.dejar(P2.ficheros("simula"), lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_SIMULA)
        rec, _, salida = self.correr(entradas, extra, nombre="pata", lanzar=lanzar)
        self.assertNotEqual(rec["veredicto"], "rechazado", rec["mensaje"])
        c = P2.conjunto()
        masas = rec["datos"]["masas"]
        por_cuerpo = {}
        for m in masas:
            por_cuerpo.setdefault(m["cuerpo"], []).append(m["id"])
        # el cuerpo del servo de la cadera va con el muslo; su salida no se separa (la masa entera va con el cuerpo)
        self.assertEqual(sorted(por_cuerpo["cadera"]), ["cadera", "cadera_a_1", "cadera_a_2"])
        self.assertEqual(sorted(por_cuerpo["muslo"]), ["muslo", "muslo_a_1", "muslo_a_2", "muslo_b_1", "muslo_b_2",
                                                       "servo_cadera", "servo_rodilla"])
        self.assertEqual(sorted(por_cuerpo["tibia"]), ["pie", "tibia", "tibia_b_1", "tibia_b_2"])
        juntas = {j["id"]: j for j in c["juntas"]}
        filas = {j["id"]: j for j in rec["datos"]["juntas"]}

        def mover(postura):
            """El centro de cada masa en la postura: la tibia gira con la rodilla y después todo con la cadera."""
            hc, rd = juntas["cadera_cabeceo"], juntas["rodilla"]
            Rc, Rr = giro(hc["eje"]["direccion"], postura["cadera_cabeceo"]), giro(rd["eje"]["direccion"],
                                                                                    postura["rodilla"])
            qc, qr = np.asarray(hc["eje"]["punto_mm"], float), np.asarray(rd["eje"]["punto_mm"], float)

            def f(m):
                p = np.asarray(m["centro_mm"], float)
                if m["cuerpo"] == "tibia":
                    p = Rr @ (p - qr) + qr
                if m["cuerpo"] in ("muslo", "tibia"):
                    p = Rc @ (p - qc) + qc
                return p
            return f
        resultados = {}
        for jid, cuerpos in (("cadera_cabeceo", ("muslo", "tibia")), ("rodilla", ("tibia",))):
            fila = filas[jid]
            post = fila["postura"]
            cuelgan = [m for m in masas if m["cuerpo"] in cuerpos]
            f = mover(post)
            q = f({"centro_mm": juntas[jid]["eje"]["punto_mm"], "cuerpo": "muslo" if jid == "rodilla" else "cadera"})
            e = (giro(juntas["cadera_cabeceo"]["eje"]["direccion"], post["cadera_cabeceo"])
                 @ np.asarray(juntas[jid]["eje"]["direccion"], float))
            esperado = par_estatico(cuelgan, c["gravedad"], q, e, f)
            self.assertAlmostEqual(fila["par_nm"], esperado, delta=TOL_NM, msg=jid)
            resultados[jid] = (post, esperado, cuelgan)
        # la cadera: todo estirado y horizontal, g·Σ mᵢ·xᵢ (todos los centros en z = 0)
        post, par, cuelgan = resultados["cadera_cabeceo"]
        self.assertEqual(post, {"cadera_cabeceo": 0, "rodilla": 0})
        self.assertAlmostEqual(abs(par), G * sum(m["masa_g"] / 1000 * m["centro_mm"][0] / 1000 for m in cuelgan),
                               delta=TOL_NM)
        for m in cuelgan:
            self.assertAlmostEqual(m["centro_mm"][2], 0.0, places=9, msg=m["id"])
        # a mano: la carga sola, 100 g a 84 mm de la cadera
        self.assertAlmostEqual(0.1 * G * 0.084, 0.08238, places=5)
        # la rodilla: la tibia horizontal (cadera + rodilla = 0), g·Σ mᵢ·(xᵢ − 42)
        post, par, cuelgan = resultados["rodilla"]
        self.assertEqual(post["cadera_cabeceo"] + post["rodilla"], 0)
        self.assertAlmostEqual(abs(par), G * sum(m["masa_g"] / 1000 * (m["centro_mm"][0] - P2.RODILLA_X) / 1000
                                                 for m in cuelgan), delta=TOL_NM)
        # el fichero de cargas: la fuerza de cada corte es el peso de lo que cuelga de él
        k = C.cargas_de(rec, salida)
        peso = {m["id"]: m["masa_g"] / 1000 * G for m in masas}
        for caso in k["casos"]:
            for x in caso["cortes"]:
                self.assertFalse(x["hiperestatico"], (caso["id"], x["entre"]))
                self.assertAlmostEqual(np.linalg.norm(x["fuerza_n"]), sum(peso[i] for i in x["cuelgan"]),
                                       delta=1e-6, msg=(caso["id"], x["entre"]))


class AlReves(ConPiezas):
    """s7 de la revisión de C4: el cuerpo del servo atornillado a la pieza que gira y la salida a la base."""

    def conjunto(self) -> dict:
        piezas = self.piezas({"base": (-10, 0, -5, 10, 10, 5), "barra": cubo((0, 20, 80))}, {"base": 2.0, "barra": GR})
        return {"formato": "talos-conjunto/1", "nombre": "reves", "base": "base", "gravedad": [0, 0, -1],
                "piezas": piezas, "componentes": [servo_x("servo", (0, 20, 30))],
                "uniones": uniones_x("servo", (0, 20, 30), "barra", "base"),       # cuerpo → barra, salida → base
                "juntas": [junta_x("codo", "base", "barra", "servo", (0, 20, 30))]}

    def test_sin_el_campo_dice_que_union_va_al_lado_equivocado_y_con_el_da_la_estatica(self):
        c = self.conjunto()
        rec, _ = self.correr_conjunto(c, {"fichas/servo.json": ficha_servo(fijaciones=FIJ)}, nombre="sin")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("joint codo moves nothing: connection", rec["mensaje"])
        self.assertIn("actuador_cuerpo_en: hijo", rec["mensaje"])
        self.assertNotIn("the other way round", C.DECLARACION["descripcion"])
        c["juntas"][0]["actuador_cuerpo_en"] = "hijo"
        rec, salida = self.correr_conjunto(c, {"fichas/servo.json": ficha_servo(fijaciones=FIJ)}, nombre="con")
        self.assertNotEqual(rec["veredicto"], "rechazado", rec["mensaje"])
        masas = rec["datos"]["masas"]
        self.assertTrue(next(m for m in masas if m["id"] == "servo")["mueve"])
        j = c["juntas"][0]
        q, e = j["eje"]["punto_mm"], j["eje"]["direccion"]
        [junta] = C.cargas_de(rec, salida)["juntas"]
        for fila in junta["par_por_angulo"]:
            Rg = giro(e, fila["angulo_grados"])
            esperado = par_estatico([m for m in masas if m["mueve"]], c["gravedad"], q, e,
                                    lambda m: Rg @ (np.asarray(m["centro_mm"]) - q) + np.asarray(q))
            self.assertAlmostEqual(fila["par_nm"], esperado, delta=TOL_NM, msg=fila["angulo_grados"])


class Reflejo(C.ConCarpeta):
    def test_explicito_padre_da_los_mismos_datos_que_sin_el_campo(self):
        a, sa = self.rodilla(nombre="sin")
        c = R.conjunto()
        c["juntas"][0]["actuador_cuerpo_en"] = "padre"
        b, sb = self.rodilla(c=c, nombre="con")
        quitar = ("mjcf", "cargas")
        self.assertEqual({k: v for k, v in a["datos"].items() if k not in quitar},
                         {k: v for k, v in b["datos"].items() if k not in quitar})
        self.assertEqual(a["datos"]["mjcf"], b["datos"]["mjcf"])     # el MJCF no lleva el conjunto: mismos bytes
        ka, kb = C.cargas_de(a, sa), C.cargas_de(b, sb)
        ka.pop("conjunto"), kb.pop("conjunto")                     # la huella del conjunto sí cambia
        self.assertEqual(json.dumps(ka, sort_keys=True), json.dumps(kb, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
