"""`actuator_body_on` en aguanta (encargo D2, D-059 ampliado), con el fichero de cargas de simula corrido en el
proceso. Lo esperado sale de las masas del recibo de simula y de la estática escrita aquí.

- La rodilla de pie (X'): por cada corte pasa el peso de lo que cuelga de él (a 1e-6 N) y, en sostener, el momento
  del corte de la salida alrededor de la recta del eje es el par de simula (a 1e-6 N·m).
- La pata con dos servos en el muslo: aguanta corre sin rechazar, cada corte lleva el peso de lo que cuelga y, en
  `stall_rodilla`, el par añadido pasa por todos los cortes y las piezas del camino hasta la base (D-062)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from se_imprime import _comun as SC
from simula import _comun as SIM

from talos_trabajadores.simula import simula

from . import _comun as C

from test_parts import _aguanta as PA  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _pata_dos_servos as P2  # noqa: E402
from test_parts import _rodilla as R  # noqa: E402

G = SIM.G


def recibo_de_simula(ficheros: dict, peticion: dict) -> tuple:
    """(recibo, fichero de cargas) de simula de verdad sobre estos ficheros (lo mismo que hace la probeta)."""
    with tempfile.TemporaryDirectory(prefix="prueba_simula_") as t:
        lanzar, base, salida = Path(t) / "lanzar", Path(t) / "inputs", Path(t) / "output"
        for ruta, datos in ficheros.items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        base.mkdir()
        entradas, _ = SIM.entradas_de(peticion)
        trabajo = SC.montar(lanzar, base, entradas, None, None, orden="simulate", version=SIM.VERSION)
        rec = simula(trabajo, base, salida)
        return rec, json.loads((salida / "loads.json").read_text(encoding="utf-8"))


class Comun(C.ConCarpeta):
    def pesos_por_corte(self, rec_a: dict, rec_s: dict, cargas: dict):
        """Cada corte de cada caso de aguanta (sus filas en datos.casos, sin los construidos) lleva el peso de lo que
        cuelga de él según el fichero de cargas y las masas de simula."""
        peso = {m["id"]: m["mass_g"] / 1000 * G for m in rec_s["data"]["masses"]}
        por_caso = {x["id"]: x for x in cargas["cases"]}
        n = 0
        for caso in rec_a["data"]["cases"]:
            k = {tuple(x["between"]): x for x in por_caso[caso["id"]]["cuts"]}
            for fila in caso["cuts"]:
                if fila["built"]:
                    continue
                self.assertFalse(fila["statically_indeterminate"], (caso["id"], fila["between"]))
                esperado = sum(peso[i] for i in k[tuple(fila["between"])]["hanging"])
                self.assertAlmostEqual(float(np.linalg.norm(fila["force_n"])), esperado, delta=1e-6,
                                       msg=(caso["id"], fila["between"]))
                n += 1
        self.assertGreater(n, 0)


class RodillaDePie(Comun):
    def test_cada_corte_lleva_el_peso_de_lo_que_cuelga_y_el_par_de_la_salida_es_el_de_simula(self):
        c = R.desde_la_tibia(R.conjunto())
        ficheros, no = PA.ficheros(R.SERIE, c)
        self.assertEqual(no, {})
        rec_s, cargas = recibo_de_simula(ficheros, {**PA.PETICION})
        self.assertEqual(cargas, json.loads(ficheros[PA.CARGAS]))
        rec, _ = self.con(ficheros)
        self.assertNotEqual(rec["verdict"], "rejected", rec["message"])
        self.pesos_por_corte(rec, rec_s, cargas)
        # sostener: el momento del corte de la salida (tibia con el plato) alrededor de la recta del eje = par de simula
        j = c["joints"][0]
        q, e = np.asarray(j["axis"]["point_mm"], float), np.asarray(j["axis"]["direction"], float)
        [fila_j] = rec_s["data"]["joints"]
        caso = next(x for x in rec["data"]["cases"] if x["id"] == "hold_rodilla")
        [salida] = [x for x in caso["cuts"] if x["between"] == ["tibia", "servo_rodilla"]]
        # la postura del caso: la tibia es la base, así que el corte de la salida no se mueve
        p, F, M = (np.asarray(salida[k], float) for k in ("point_mm", "force_n", "moment_nm"))
        m_eje = float((M + np.cross((p - q) / 1000, F)) @ e)
        self.assertAlmostEqual(abs(m_eje), abs(fila_j["torque_nm"]), delta=1e-6)
        self.assertAlmostEqual(abs(fila_j["torque_nm"]), fila_j["max_torque_nm"], delta=1e-9)


class PataDosServos(Comun):
    def test_corre_cada_corte_lleva_su_peso_y_el_bloqueo_de_la_rodilla_llega_a_la_base(self):
        ficheros = P2.ficheros("holds")
        rec_s, cargas = recibo_de_simula(ficheros, P2.PETICION_SIMULA)
        self.assertEqual(cargas, json.loads(ficheros[P2.CARGAS]))
        lanzar = self.t / "lanzar_pata"
        self.dejar(ficheros, lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_AGUANTA)
        rec, _, _ = self.correr(entradas, extra, nombre="pata", lanzar=lanzar)
        self.assertNotEqual(rec["verdict"], "rejected", rec["message"])
        self.pesos_por_corte(rec, rec_s, cargas)
        casos = {x["id"]: x for x in rec["data"]["cases"]}
        self.assertEqual(sorted(casos), ["hold_cadera_cabeceo", "hold_rodilla", "stall_cadera_cabeceo",
                                         "stall_rodilla"])
        # D-062: en stall_rodilla el par añadido pasa por la salida (tibia) y por cada corte hasta la base
        b = casos["stall_rodilla"]
        self.assertIsNotNone(b["delta_nm"])
        construidos = {tuple(x["between"]) for x in b["cuts"] if x["built"]}
        self.assertEqual(construidos, {("muslo", "servo_rodilla"), ("muslo", "servo_cadera"),
                                       ("cadera", "servo_cadera")})
        for x in b["cuts"]:
            if x["built"]:
                self.assertAlmostEqual(abs(x["delta_nm"]), abs(b["delta_nm"]), delta=1e-9)
        piezas = {p for k in construidos | {("tibia", "servo_rodilla")} for p in k if p in P2.PIEZAS}
        self.assertEqual(piezas, {"tibia", "muslo", "cadera"})
        # en stall_cadera_cabeceo, el cuerpo de su servo va en el muslo (hijo): el par entra por la salida (cadera)
        # y sale por el cuerpo (muslo)
        bc = casos["stall_cadera_cabeceo"]
        self.assertEqual({tuple(x["between"]) for x in bc["cuts"] if x["built"]}, {("muslo", "servo_cadera")})
        # las secciones de las tres piezas se miran en algún caso (la cadera es la base: part_not_held_anywhere)
        estados = {(s["part"], s["status"]) for s in rec["data"]["sections"]}
        self.assertIn(("muslo", "calculated"), estados)
        self.assertIn(("tibia", "calculated"), estados)


if __name__ == "__main__":
    unittest.main()
