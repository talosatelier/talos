"""`actuador_cuerpo_en` en aguanta (encargo D2, D-059 ampliado), con el fichero de cargas de simula corrido en el
proceso. Lo esperado sale de las masas del recibo de simula y de la estática escrita aquí.

- La rodilla de pie (X'): por cada corte pasa el peso de lo que cuelga de él (a 1e-6 N) y, en sostener, el momento
  del corte de la salida alrededor de la recta del eje es el par de simula (a 1e-6 N·m).
- La pata con dos servos en el muslo: aguanta corre sin rechazar, cada corte lleva el peso de lo que cuelga y, en
  `bloqueo_rodilla`, el par añadido pasa por todos los cortes y las piezas del camino hasta la base (D-062)."""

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
        lanzar, base, salida = Path(t) / "lanzar", Path(t) / "entradas", Path(t) / "salida"
        for ruta, datos in ficheros.items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        base.mkdir()
        entradas, _ = SIM.entradas_de(peticion)
        trabajo = SC.montar(lanzar, base, entradas, None, None, orden="simula", version=SIM.VERSION)
        rec = simula(trabajo, base, salida)
        return rec, json.loads((salida / "cargas.json").read_text(encoding="utf-8"))


class Comun(C.ConCarpeta):
    def pesos_por_corte(self, rec_a: dict, rec_s: dict, cargas: dict):
        """Cada corte de cada caso de aguanta (sus filas en datos.casos, sin los construidos) lleva el peso de lo que
        cuelga de él según el fichero de cargas y las masas de simula."""
        peso = {m["id"]: m["masa_g"] / 1000 * G for m in rec_s["datos"]["masas"]}
        por_caso = {x["id"]: x for x in cargas["casos"]}
        n = 0
        for caso in rec_a["datos"]["casos"]:
            k = {tuple(x["entre"]): x for x in por_caso[caso["id"]]["cortes"]}
            for fila in caso["cortes"]:
                if fila["construido"]:
                    continue
                self.assertFalse(fila["hiperestatico"], (caso["id"], fila["entre"]))
                esperado = sum(peso[i] for i in k[tuple(fila["entre"])]["cuelgan"])
                self.assertAlmostEqual(float(np.linalg.norm(fila["fuerza_n"])), esperado, delta=1e-6,
                                       msg=(caso["id"], fila["entre"]))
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
        self.assertNotEqual(rec["veredicto"], "rechazado", rec["mensaje"])
        self.pesos_por_corte(rec, rec_s, cargas)
        # sostener: el momento del corte de la salida (tibia con el plato) alrededor de la recta del eje = par de simula
        j = c["juntas"][0]
        q, e = np.asarray(j["eje"]["punto_mm"], float), np.asarray(j["eje"]["direccion"], float)
        [fila_j] = rec_s["datos"]["juntas"]
        caso = next(x for x in rec["datos"]["casos"] if x["id"] == "sostener_rodilla")
        [salida] = [x for x in caso["cortes"] if x["entre"] == ["tibia", "servo_rodilla"]]
        # la postura del caso: la tibia es la base, así que el corte de la salida no se mueve
        p, F, M = (np.asarray(salida[k], float) for k in ("punto_mm", "fuerza_n", "momento_nm"))
        m_eje = float((M + np.cross((p - q) / 1000, F)) @ e)
        self.assertAlmostEqual(abs(m_eje), abs(fila_j["par_nm"]), delta=1e-6)
        self.assertAlmostEqual(abs(fila_j["par_nm"]), fila_j["par_max_nm"], delta=1e-9)


class PataDosServos(Comun):
    def test_corre_cada_corte_lleva_su_peso_y_el_bloqueo_de_la_rodilla_llega_a_la_base(self):
        ficheros = P2.ficheros("aguanta")
        rec_s, cargas = recibo_de_simula(ficheros, P2.PETICION_SIMULA)
        self.assertEqual(cargas, json.loads(ficheros[P2.CARGAS]))
        lanzar = self.t / "lanzar_pata"
        self.dejar(ficheros, lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_AGUANTA)
        rec, _, _ = self.correr(entradas, extra, nombre="pata", lanzar=lanzar)
        self.assertNotEqual(rec["veredicto"], "rechazado", rec["mensaje"])
        self.pesos_por_corte(rec, rec_s, cargas)
        casos = {x["id"]: x for x in rec["datos"]["casos"]}
        self.assertEqual(sorted(casos), ["bloqueo_cadera_cabeceo", "bloqueo_rodilla", "sostener_cadera_cabeceo",
                                         "sostener_rodilla"])
        # D-062: en bloqueo_rodilla el par añadido pasa por la salida (tibia) y por cada corte hasta la base
        b = casos["bloqueo_rodilla"]
        self.assertIsNotNone(b["delta_nm"])
        construidos = {tuple(x["entre"]) for x in b["cortes"] if x["construido"]}
        self.assertEqual(construidos, {("muslo", "servo_rodilla"), ("muslo", "servo_cadera"),
                                       ("cadera", "servo_cadera")})
        for x in b["cortes"]:
            if x["construido"]:
                self.assertAlmostEqual(abs(x["delta_nm"]), abs(b["delta_nm"]), delta=1e-9)
        piezas = {p for k in construidos | {("tibia", "servo_rodilla")} for p in k if p in P2.PIEZAS}
        self.assertEqual(piezas, {"tibia", "muslo", "cadera"})
        # en bloqueo_cadera_cabeceo, el cuerpo de su servo va en el muslo (hijo): el par entra por la salida (cadera)
        # y sale por el cuerpo (muslo)
        bc = casos["bloqueo_cadera_cabeceo"]
        self.assertEqual({tuple(x["entre"]) for x in bc["cortes"] if x["construido"]}, {("muslo", "servo_cadera")})
        # las secciones de las tres piezas se miran en algún caso (la cadera es la base: pieza_sin_sujecion)
        estados = {(s["pieza"], s["estado"]) for s in rec["datos"]["secciones"]}
        self.assertIn(("muslo", "calculada"), estados)
        self.assertIn(("tibia", "calculada"), estados)


if __name__ == "__main__":
    unittest.main()
