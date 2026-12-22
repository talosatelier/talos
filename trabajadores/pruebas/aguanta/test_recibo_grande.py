"""Encargo 5, A5: el recibo de un robot entero cabe. De cada unión lleva su peor fila y cuántas hay, y todas las filas van a
`salida/filas.json`, con su huella. Si aun así no cabe, primero recorta lo demás y, en último caso, lo dice con un código y
el cálculo queda publicado: nunca una caída."""

from __future__ import annotations

import json
import math
import unittest
from unittest import mock

from talos_trabajadores.aguanta import operacion as O

from . import _comun as C
from ._comun import PA


def bytes_de(rec: dict) -> int:
    """Lo que ocupa `recibo.json` como lo escribe el trabajador (comun/trabajador.py)."""
    return len(json.dumps(rec, ensure_ascii=False, allow_nan=False, indent=1).encode())


def peor(filas: list) -> dict:
    return min(filas, key=lambda f: math.inf if f["coeficiente"] is None else f["coeficiente"])


class PeorFilaDeCadaUnion(C.ConCarpeta):
    def test_de_cada_union_la_peor_fila_y_cuantas_hay_y_todas_en_el_fichero(self):
        rec, salida = self.con(C.sana()[0])
        d, todas = rec["datos"], C.filas(rec, salida)
        self.assertEqual(sorted(todas), ["a_mirar", "casos", "secciones", "uniones", "zonas_sin_calcular"])
        ids = [u["union"] for u in d["uniones"]]
        self.assertEqual(ids, list(dict.fromkeys(f["union"] for f in todas["uniones"])))    # una vez, por su orden
        self.assertGreater(len(todas["uniones"]), 5 * len(ids))
        for u in d["uniones"]:
            suyas = [f for f in todas["uniones"] if f["union"] == u["union"]]
            self.assertEqual(u, {**peor(suyas), "filas": len(suyas)})
        # en uno que cabe, lo demás va entero, como hasta 0.6.0
        for k in ("secciones", "casos", "a_mirar", "zonas_sin_calcular"):
            self.assertEqual(d[k], todas[k])

    def test_una_union_sin_ningun_coeficiente_tambien_esta(self):
        filas = [{"union": "a", "coeficiente": None, "modo": "arrancamiento"}, {"union": "b", "coeficiente": 3.0, "modo": "x"},
                 {"union": "a", "coeficiente": None, "modo": "otro"}, {"union": "b", "coeficiente": 2.0, "modo": "y"},
                 {"union": "b", "coeficiente": 2.0, "modo": "z"}]
        self.assertEqual(O._la_peor_de_cada(filas, "union"),
                         [{"union": "a", "coeficiente": None, "modo": "arrancamiento", "filas": 2},
                          {"union": "b", "coeficiente": 2.0, "modo": "y", "filas": 3}])

    def test_si_falla_una_union_esta_en_el_recibo_la_fila_que_da_el_veredicto(self):
        rec, _ = self.con(C.sana(r=C.R.replace(PA.SANA, rebaje_r=(8.5, 13.5), rebaje_z1=7.0))[0])
        self.assertEqual(rec["codigo"], "union_no_aguanta", rec["mensaje"])
        d = rec["datos"]
        f = min((u for u in d["uniones"] if u["coeficiente"] is not None), key=lambda u: u["coeficiente"])
        self.assertEqual(f["coeficiente"], d["coeficiente_min"])
        for x in (f["union"], f["modo"], f["caso"]):
            self.assertIn(x, d["donde"])


class SiNoCabe(C.ConCarpeta):
    """El tope de verdad es de 1 MiB: aquí se baja para no tener que montar un robot de 30 servos."""

    def con_tope(self, tope: int, nombre: str) -> tuple:
        with mock.patch.object(O, "TOPE_RECIBO", tope):
            return self.con(C.sana()[0], nombre=nombre)

    def test_recorta_las_secciones_y_los_cortes_de_los_casos_sin_cambiar_el_veredicto(self):
        entero, s0 = self.con(C.sana()[0], nombre="entero")
        tope = bytes_de(entero) - 1
        rec, salida = self.con_tope(tope, "justo")
        self.assertLessEqual(bytes_de(rec), tope)
        for k in ("veredicto", "codigo", "mensaje", "completo", "umbrales", "alcance"):
            self.assertEqual(rec[k], entero[k])
        d, e, todas = rec["datos"], entero["datos"], C.filas(rec, salida)
        self.assertEqual(todas, C.filas(entero, s0))
        self.assertEqual([f["pieza"] for f in d["secciones"]], list(dict.fromkeys(f["pieza"] for f in e["secciones"])))
        for f in d["secciones"]:
            suyas = [x for x in e["secciones"] if x["pieza"] == f["pieza"]]
            self.assertEqual(f, {**peor(suyas), "filas": len(suyas)})
        self.assertEqual(d["casos"], [{k: v for k, v in c.items() if k != "cortes"} for c in e["casos"]])
        for k in set(e) - {"secciones", "casos"}:
            self.assertEqual(d[k], e[k], k)

    def test_uno_de_30_servos_cabe_en_el_tope_de_verdad(self):
        """Con las filas de este repetidas hasta lo que tiene un robot de 30 servos: el doble de lo medido en uno de 15 (80
        uniones con 160 filas cada una, 16 piezas en 30 casos, 32 cortes por caso, 234 cosas a mirar y 47 zonas)."""
        rec, salida = self.con(C.sana()[0])
        d = rec["datos"]

        def hasta(n, filas, **cambia):
            return [{**filas[i % len(filas)], **{k: v.format(i) for k, v in cambia.items()}} for i in range(n)]
        uniones = [{**f, "filas": 640} for f in hasta(160, d["uniones"], union="tornillo_de_la_pieza_{}")]
        secciones = [f for i in range(32) for f in hasta(60, [x for x in d["secciones"] if x["coeficiente"] is not None],
                                                         pieza=f"pieza_del_robot_{i}", caso="caso_{}")]
        casos = [{**c, "cortes": hasta(64, c["cortes"])} for c in hasta(60, d["casos"], id="caso_{}")]
        mirar = hasta(468, d["a_mirar"], pieza="pieza_del_robot_{}")
        zona = {"pieza": "", "desde_mm": 12.345678, "hasta_mm": 23.456789, "motivo": "m" * 160, "cota": 0.123456, "caso": "caso_1"}
        rec["datos"] = {**d, "uniones": uniones, "secciones": secciones, "casos": casos, "a_mirar": mirar,
                        "zonas_sin_calcular": hasta(94, [zona], pieza="pieza_del_robot_{}")}
        self.assertGreater(bytes_de(rec), 2 * O.TOPE_RECIBO)
        corto = O._que_quepa(rec, lambda *_: self.fail("no cabe"))
        self.assertLess(bytes_de(corto), O.TOPE_RECIBO // 2)
        self.assertEqual([(f["pieza"], f["filas"]) for f in corto["datos"]["secciones"]],
                         [(f"pieza_del_robot_{i}", 60) for i in range(32)])

    def test_si_ni_asi_cabe_lo_dice_y_el_calculo_queda_publicado(self):
        entero, s0 = self.con(C.sana()[0], nombre="entero")
        rec, salida = self.con_tope(bytes_de({**entero, "datos": {}}) + 4000, "nada")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "recibo_demasiado_grande"))
        self.assertIn("salida/filas.json", rec["mensaje"])
        self.assertIn(entero["mensaje"], rec["mensaje"])            # lo que ha dado el cálculo, dicho entero
        self.assertTrue(rec["que_si_funcionaria"])
        self.assertFalse(rec["completo"])
        d = rec["datos"]
        self.assertEqual(C.filas(rec, salida), C.filas(entero, s0))
        self.assertEqual(C.estaciones(rec, salida), C.estaciones(entero, s0))
        for k in ("uniones", "secciones", "casos", "a_mirar", "zonas_sin_calcular"):
            self.assertEqual(d[k], [])
        for k in ("coeficiente_min", "donde", "lo_calculado", "secciones_por_pieza"):
            self.assertEqual(d[k], entero["datos"][k])


if __name__ == "__main__":
    unittest.main()
