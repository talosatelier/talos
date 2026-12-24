"""Encargo 5, A5: el recibo de un robot entero cabe. De cada unión lleva su peor fila y cuántas hay, y todas las filas van a
`output/rows.json`, con su huella. Si aun así no cabe, primero recorta lo demás y, en último caso, lo dice con un código y
el cálculo queda publicado: nunca una caída."""

from __future__ import annotations

import contextlib
import json
import math
import resource
import unittest
from unittest import mock

from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.puerta.comun import _fmt as _num

from . import _comun as C
from ._comun import PA


def bytes_de(rec: dict) -> int:
    """Lo que ocupa `receipt.json` como lo escribe el trabajador (comun/trabajador.py)."""
    return len(json.dumps(rec, ensure_ascii=False, allow_nan=False, indent=1).encode())


def peor(filas: list) -> dict:
    return min(filas, key=lambda f: math.inf if f["safety_factor"] is None else f["safety_factor"])


class PeorFilaDeCadaUnion(C.ConCarpeta):
    def test_de_cada_union_la_peor_fila_y_cuantas_hay_y_todas_en_el_fichero(self):
        rec, salida = self.con(C.sana()[0])
        d, todas = rec["data"], C.filas(rec, salida)
        self.assertEqual(sorted(todas), ["cases", "connections", "sections", "to_review", "zones_not_calculated"])
        ids = [u["connection"] for u in d["connections"]]
        self.assertEqual(ids, list(dict.fromkeys(f["connection"] for f in todas["connections"])))    # una vez, por su orden
        self.assertGreater(len(todas["connections"]), 5 * len(ids))
        for u in d["connections"]:
            suyas = [f for f in todas["connections"] if f["connection"] == u["connection"]]
            sin = sum(f["safety_factor"] is None and f["demand"] != 0 for f in suyas)
            self.assertEqual(u, {**peor(suyas), "rows": len(suyas), **({"not_calculated": sin} if sin else {})})
        # en uno que cabe, lo demás va entero, como hasta 0.6.0
        for k in ("sections", "cases", "to_review", "zones_not_calculated"):
            self.assertEqual(d[k], todas[k])

    def test_una_union_sin_ningun_coeficiente_tambien_esta(self):
        filas = [{"connection": "a", "safety_factor": None, "mode": "pull_out"}, {"connection": "b", "safety_factor": 3.0, "mode": "x"},
                 {"connection": "a", "safety_factor": None, "mode": "otro"}, {"connection": "b", "safety_factor": 2.0, "mode": "y"},
                 {"connection": "b", "safety_factor": 2.0, "mode": "z"}]
        self.assertEqual(O._la_peor_de_cada(filas, "connection"),
                         [{"connection": "a", "safety_factor": None, "mode": "pull_out", "rows": 2},
                          {"connection": "b", "safety_factor": 2.0, "mode": "y", "rows": 3}])

    def test_lo_que_va_sin_calcular_se_ve_sin_abrir_el_fichero(self):
        """Encargo 5b, M1: la fila de la rosca en el servo, sin coeficiente, la tapa otra que sí lo tiene. El aviso dice la
        peor tracción y en qué caso, y la fila de la unión, cuántas van sin calcular."""
        rec, salida = self.con(C.sana()[0])
        d, todas = rec["data"], C.filas(rec, salida)["connections"]
        avisos = {x["connection"]: x for x in d["to_review"] if x["type"] == "thread_without_data"}
        self.assertEqual(set(avisos), {f["connection"] for f in todas if f.get("component")})
        con, sin = set(), set()
        for u in d["connections"]:
            roscas = [f for f in todas if f["connection"] == u["connection"] and f.get("component")]
            mayor, aviso = max(roscas, key=lambda f: f["demand"]), avisos[u["connection"]]
            self.assertNotIn("row", aviso["text"])
            if mayor["demand"]:
                con.add(u["connection"])
                self.assertEqual((aviso["axial_n"], aviso["case"]), (mayor["demand"], mayor["case"]))
                self.assertIn(f"{_num(round(mayor['demand'], 3))} N of tension ({mayor['case']})", aviso["text"])
                self.assertEqual(u["not_calculated"], sum(f["demand"] > 0 for f in roscas))
            else:                                           # nada que aguantar no es algo sin calcular
                sin.add(u["connection"])
                self.assertEqual((aviso["axial_n"], aviso["case"]), (0, None))
                self.assertIn("no tension reaches it", aviso["text"])
                self.assertNotIn("not_calculated", u)
        self.assertTrue(con and sin)

    def test_la_traccion_del_aviso_es_la_peor_de_todos_los_casos(self):
        """No la del primer caso que se mira."""
        L = mock.Mock(fichas={"servo": {}})
        union = {"joins": ["servo"], "screw": {"threads_into": "plastic"}, "mounting_hole": "x"}
        em = mock.Mock(uniones={"a": union}, tornillos={"a": (2.0, 8.0, None, None)})
        ctx = O.Contexto(None, L, em, [], {}, {}, {}, {}, None, 1.0, 1.0)
        filas = []
        for caso, axil in (("sostener", 1.0), ("stall", 7.12345), ("otro", 3.0)):
            filas += O._filas_tornillo(ctx, None, {}, mock.Mock(id=caso), {"between": ["a", "b"]}, "output", "a",
                                       O.np.zeros(3), axil)
        O._traccion_de_las_roscas(ctx, filas)
        [aviso] = ctx.a_mirar
        self.assertEqual((aviso["axial_n"], aviso["case"]), (7.12345, "stall"))
        self.assertIn("7.123 N of tension (stall)", aviso["text"])
        [u] = O._la_peor_de_cada(filas, "connection")
        self.assertEqual((u["rows"], u["not_calculated"], u["mode"], u["case"]), (9, 3, "screw_tension", "stall"))

    def test_si_falla_una_union_esta_en_el_recibo_la_fila_que_da_el_veredicto(self):
        rec, _ = self.con(C.sana(r=C.R.replace(PA.SANA, rebaje_r=(8.5, 13.5), rebaje_z1=7.0))[0])
        self.assertEqual(rec["code"], "connection_does_not_hold", rec["message"])
        d = rec["data"]
        f = min((u for u in d["connections"] if u["safety_factor"] is not None), key=lambda u: u["safety_factor"])
        self.assertEqual(f["safety_factor"], d["min_safety_factor"])
        for x in (f["connection"], f["mode"], f["case"]):
            self.assertIn(x, d["where"])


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
        for k in ("verdict", "code", "message", "complete", "thresholds", "scope"):
            self.assertEqual(rec[k], entero[k])
        d, e, todas = rec["data"], entero["data"], C.filas(rec, salida)
        self.assertEqual(todas, C.filas(entero, s0))
        self.assertEqual([f["part"] for f in d["sections"]], list(dict.fromkeys(f["part"] for f in e["sections"])))
        for f in d["sections"]:
            suyas = [x for x in e["sections"] if x["part"] == f["part"]]
            self.assertEqual(f, {**peor(suyas), "rows": len(suyas)})
        self.assertEqual(d["cases"], [{k: v for k, v in c.items() if k != "cuts"} for c in e["cases"]])
        for k in set(e) - {"sections", "cases"}:
            self.assertEqual(d[k], e[k], k)

    def test_uno_de_30_servos_cabe_en_el_tope_de_verdad(self):
        """Con las filas de este repetidas hasta lo que tiene un robot de 30 servos: el doble de lo medido en uno de 15 (120
        uniones con de 80 a 150 filas cada una, 16 piezas en 30 casos, hasta 30 cortes por caso, 234 cosas a mirar y 47 zonas); y en cada
        caso, la postura de sus 30 juntas, que crece con el cuadrado."""
        rec, salida = self.con(C.sana()[0])
        d = rec["data"]

        def hasta(n, filas, **cambia):
            return [{**filas[i % len(filas)], **{k: v.format(i) for k, v in cambia.items()}} for i in range(n)]
        uniones = [{**f, "rows": 300} for f in hasta(240, d["connections"], connection="tornillo_de_la_pieza_{}")]
        secciones = [f for i in range(32) for f in hasta(60, [x for x in d["sections"] if x["safety_factor"] is not None],
                                                         part=f"pieza_del_robot_{i}", case="caso_{}")]
        casos = [{**c, "cuts": hasta(60, c["cuts"]), "pose": {f"cadera_balanceo_{i}": -12.345678 for i in range(30)}}
                 for c in hasta(60, d["cases"], id="caso_{}")]
        mirar = hasta(468, d["to_review"], part="pieza_del_robot_{}")
        zona = {"part": "", "from_mm": 12.345678, "to_mm": 23.456789, "reason": "m" * 160, "upper_bound": 0.123456, "case": "caso_1"}
        rec["data"] = {**d, "connections": uniones, "sections": secciones, "cases": casos, "to_review": mirar,
                        "zones_not_calculated": hasta(94, [zona], part="pieza_del_robot_{}")}
        self.assertGreater(bytes_de(rec), 2 * O.TOPE_RECIBO)
        corto = O._que_quepa(rec, lambda *_: self.fail("no cabe"))
        self.assertLess(bytes_de(corto), O.TOPE_RECIBO // 2)
        self.assertEqual([(f["part"], f["rows"]) for f in corto["data"]["sections"]],
                         [(f"pieza_del_robot_{i}", 60) for i in range(32)])

    def test_el_tope_es_exacto_en_los_dos_recortes(self):
        """Un byte de más en `receipt.json` y el trabajador no lo publica (`caida`): justo cabe; con uno menos, ya no. Y lo que
        se dice que ocupa es siempre más que el tope (encargo 5b, B6: «ocuparía 1024 KiB y el tope es 1024»)."""
        seccion = {"part": "tibia", "safety_factor": 1.5, "case": "ñ" * 40}
        rec = {"message": "It holds.", "data": {
            "sections": [seccion] * 200, "cases": [{"id": "c", "cuts": [1] * 50}], "connections": [], "to_review": [],
            "zones_not_calculated": [], "all_rows": {"path": "output/rows.json"}}}
        corto = {**rec, "data": {**rec["data"], "sections": [{**seccion, "rows": 200}], "cases": [{"id": "c"}]}}

        def con(tope):
            with mock.patch.object(O, "TOPE_RECIBO", tope):
                return O._que_quepa(rec, lambda valores, datos: valores)
        self.assertEqual(con(bytes_de(rec)), rec)
        self.assertEqual(con(bytes_de(rec) - 1), corto)
        self.assertEqual(con(bytes_de(corto)), corto)
        dicho = con(bytes_de(corto) - 1)
        self.assertEqual(set(dicho), {"takes", "limit", "path", "result"})
        for tope in (1024, 1 << 20):
            with mock.patch.object(O, "_ocupa", lambda _: tope + 1):
                dicho = con(tope)
            self.assertEqual((dicho["takes"], dicho["limit"]), (str(tope // 1024 + 1), str(tope // 1024)))

    def test_si_ni_asi_cabe_lo_dice_y_el_calculo_queda_publicado(self):
        entero, s0 = self.con(C.sana()[0], nombre="entero")
        rec, salida = self.con_tope(bytes_de({**entero, "data": {}}) + 4000, "nothing")
        self.assertEqual((rec["verdict"], rec["code"]), ("not_evaluable", "result_too_large"))
        self.assertIn("output/rows.json", rec["message"])
        self.assertIn(entero["message"], rec["message"])            # lo que ha dado el cálculo, dicho entero
        self.assertTrue(rec["what_would_work"])
        self.assertFalse(rec["complete"])
        d = rec["data"]
        self.assertEqual(C.filas(rec, salida), C.filas(entero, s0))
        self.assertEqual(C.estaciones(rec, salida), C.estaciones(entero, s0))
        for k in ("connections", "sections", "cases", "to_review", "zones_not_calculated"):
            self.assertEqual(d[k], [])
        for k in ("min_safety_factor", "where", "calculated_only", "sections_by_part"):
            self.assertEqual(d[k], entero["data"][k])


@contextlib.contextmanager
def sin_sitio(tope: int):
    """Ningún fichero puede pasar de `tope` bytes: escribir falla como con el disco lleno (EFBIG en vez de ENOSPC)."""
    antes = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (tope, antes[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, antes)


class DiscoLleno(C.ConCarpeta):
    """Encargo 5b, B3: sin sitio, ni el fichero a medias ni su temporal, que con 15 servos son 180 MB."""

    def quedan(self) -> list:
        return sorted(p.name for p in self.t.iterdir() if p.is_file())

    def test_un_fichero_de_detalle_que_no_cabe_no_deja_su_temporal(self):
        (self.t / "rows.json").write_bytes(b"lo de antes")
        with sin_sitio(1000), self.assertRaises(OSError):
            O._escribir(self.t, "rows.json", b"x" * 5000)
        self.assertEqual((self.quedan(), (self.t / "rows.json").read_bytes()), (["rows.json"], b"lo de antes"))

    def test_las_estaciones_que_no_caben_no_dejan_su_temporal_falle_al_escribir_o_al_cerrar(self):
        for filas in (3, 3000):                    # 3 se quedan en la memoria intermedia: falla al cerrar
            with self.subTest(filas=filas):
                hechas = 0
                with sin_sitio(100), self.assertRaises(OSError), O._Estaciones(self.t) as e:
                    for i in range(filas):
                        e.append({"part": "tibia", "s_mm": i})
                        hechas += 1
                self.assertEqual(hechas == filas, filas == 3)
                self.assertIsNone(e.escrito)
                self.assertEqual(self.quedan(), [])


if __name__ == "__main__":
    unittest.main()
