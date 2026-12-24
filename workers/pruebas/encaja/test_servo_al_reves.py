"""`actuator_body_on` en encaja (encargo D2, D-059 ampliado): el servo con el cuerpo en la parte que gira.

- Invariancia al cambiar de base: la rodilla de las probetas (`test_parts/_rodilla.py`, la de serie) descrita como hoy
  (X: base el servo, padre el muslo, hijo la tibia) y de pie (X': base, padre la tibia, hijo el muslo y el cuerpo del
  servo en el hijo; mismo eje, límites con el signo cambiado) es el mismo objeto: mismos choques, holguras, uniones,
  zonas y tramo libre del barrido (con el signo cambiado).
- La pata con dos servos en el muslo (`test_parts/_pata_dos_servos.py`): sin choques en el giro de las dos juntas y el
  cuerpo del servo de la cadera gira con el muslo (sus coordenadas a 90°).
- Rechazos: una unión a una fijación del cuerpo con una pieza del lado de la salida (y al revés) → invalid_assembly
  diciendo cuál; un valor desconocido del campo lo rechazan el esquema y la orden."""

from __future__ import annotations

import copy
import unittest

from talos_trabajadores.encaja import operacion as E

from . import _comun as C

from test_parts import _pata_dos_servos as P2  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _rodilla as R  # noqa: E402

TOL_MM = 0.01


def por(lista: list, clave: str) -> dict:
    return {x[clave]: x for x in lista}


class ConFicheros(C.ConCarpeta):
    def con(self, ficheros: dict, peticion: dict, nombre: str = "trabajo") -> dict:
        lanzar = self.t / f"lanzar_{nombre}"
        for ruta, datos in ficheros.items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        entradas = [("assembly", peticion["assembly"]), *(("solid", s) for s in peticion["solids"]),
                    *(("datasheet", f) for f in peticion["datasheets"])]
        return self.correr(entradas, nombre=nombre, lanzar=lanzar)[0]

    def probeta(self, c: dict, nombre: str) -> dict:
        self.assertEqual([], C.errores_de_esquema(c, C.ESQUEMA_CONJUNTO))
        return self.con(R.ficheros(R.SERIE, c), R.PETICION, nombre)


class Invariancia(ConFicheros):
    def test_la_rodilla_de_las_probetas_de_pie_es_el_mismo_objeto_que_colgada(self):
        # sus zonas de cable quedan invadidas montada (assumed_zone_invaded, D1): no se barren en ninguna de las dos
        self.comparar(self.probeta(R.conjunto(), "x"), self.probeta(R.desde_la_tibia(R.conjunto()), "xp"))

    def test_la_rodilla_minima_de_pie_tambien_y_sus_zonas_libres_giran_con_el_muslo(self):
        x = self.rodilla(C.rodilla(), nombre="x")
        xp = self.rodilla(R.desde_la_tibia(C.rodilla()), nombre="xp")
        self.comparar(x, xp)
        for z in xp["data"]["zones"]:
            self.assertFalse(z["invaded"], z)
            [b] = z["sweep"]
            self.assertEqual((b["free_from_deg"], b["free_to_deg"]), (-90, 90), z)
        self.assertTrue(all(p["free"] for p in xp["data"]["assembly_steps"]), xp["data"]["assembly_steps"])

    def comparar(self, x: dict, xp: dict):
        dx, dp = x["data"], xp["data"]
        self.assertEqual((x["code"], xp["code"]), ("fits_with_items_to_review", "fits_with_items_to_review"), xp["message"])
        self.assertEqual((dx["collisions"], dp["collisions"]), ([], []))
        # holguras
        hx, hp = por(dx["clearances"], "name"), por(dp["clearances"], "name")
        self.assertEqual(sorted(hx), sorted(hp))
        for n in hx:
            self.assertAlmostEqual(hx[n]["measured_mm"], hp[n]["measured_mm"], delta=TOL_MM, msg=n)
            self.assertEqual(hx[n]["met"], hp[n]["met"], n)
        # uniones: sujeta, largos y huecos
        ux, up = por(dx["connections"], "connection"), por(dp["connections"], "connection")
        self.assertEqual(sorted(ux), sorted(up))
        for n in ux:
            self.assertEqual((ux[n]["clamped"], ux[n]["aligned"]), (up[n]["clamped"], up[n]["aligned"]), n)
            for k, v in ux[n]["length"].items():
                if isinstance(v, float):
                    self.assertAlmostEqual(v, up[n]["length"][k], delta=TOL_MM, msg=(n, k))
                else:
                    self.assertEqual(v, up[n]["length"][k], (n, k))
            self.assertAlmostEqual(ux[n]["gap_mm"], up[n]["gap_mm"], delta=TOL_MM, msg=n)
        # barrido: el mismo tramo libre con el signo cambiado; en X' gira el muslo con el cuerpo del servo
        [bx], [bp] = dx["sweep"], dp["sweep"]
        self.assertEqual((bx["free_from_deg"], bx["free_to_deg"]),
                         (-bp["free_to_deg"], -bp["free_from_deg"]))
        self.assertEqual((bx["first_positive_collision"], bx["first_negative_collision"]),
                         (bp["first_negative_collision"], bp["first_positive_collision"]))
        self.assertIn("servo_rodilla.body", bp["moving"])
        self.assertIn("muslo", bp["moving"])
        self.assertNotIn("servo_rodilla.output", bp["moving"])
        self.assertNotIn("tibia", bp["moving"])
        # zonas (los dos cables del cuerpo): en X' giran con el muslo
        zx, zp = por(dx["zones"], "zone"), por(dp["zones"], "zone")
        self.assertEqual(sorted(zx), sorted(zp))
        for n in zx:
            self.assertEqual(zx[n]["invaded"], zp[n]["invaded"], n)
            self.assertAlmostEqual(zx[n]["min_air_gap_mm"], zp[n]["min_air_gap_mm"], delta=TOL_MM, msg=n)
            [ax], [ap] = zx[n]["sweep"], zp[n]["sweep"]
            self.assertEqual((ax["free_from_deg"], ax["free_to_deg"]),
                             (-ap["free_to_deg"], -ap["free_from_deg"]), n)


class PataDosServos(ConFicheros):
    def test_sin_choques_al_girar_las_dos_juntas_y_el_cuerpo_de_la_cadera_gira_con_el_muslo(self):
        rec = self.con(P2.ficheros("fits"), P2.PETICION_ENCAJA)
        d = rec["data"]
        self.assertNotEqual(rec["verdict"], "fails", rec["message"])
        self.assertEqual(d["collisions"], [])
        b = por(d["sweep"], "joint")
        self.assertEqual(sorted(b), ["cadera_cabeceo", "rodilla"])
        for j, x in b.items():
            self.assertEqual((x["free_from_deg"], x["free_to_deg"]), (-90, 90), j)
        self.assertIn("servo_cadera.body", b["cadera_cabeceo"]["moving"])
        self.assertNotIn("servo_cadera.output", b["cadera_cabeceo"]["moving"])
        self.assertTrue({"muslo", "servo_rodilla.body", "servo_rodilla.output", "tibia"}
                        <= set(b["cadera_cabeceo"]["moving"]))
        self.assertEqual(set(b["rodilla"]["moving"]) & {"servo_rodilla.body", "muslo", "servo_cadera.body"}, set())
        self.assertTrue(all(u["clamped"] and u["length"]["goes_in"] for u in d["connections"]), d["connections"])

    def test_a_90_grados_de_la_cadera_el_cuerpo_de_su_servo_esta_donde_toca(self):
        # El cuerpo del servo de la cadera (caja x −5…15, y −5…5, z −10…0 en su ficha) colocado: x −5…15, y −10…0,
        # z −5…5. Girado +90° alrededor de +Y por el origen (x' = z, z' = −x): x −5…5, y −10…0, z −15…5.
        lanzar = self.t / "lanzar_geo"
        for ruta, datos in P2.ficheros("fits").items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        S, G = E._occt()
        from types import SimpleNamespace

        def entrada(papel, ruta):
            return SimpleNamespace(papel=papel, ruta=ruta, camino=lanzar / ruta)
        pet = SimpleNamespace(conjunto=entrada("assembly", P2.CONJUNTO),
                              solidos=[entrada("solid", r) for r in P2.STEPS.values()],
                              fichas=[entrada("datasheet", P2.FICHA_SERVO)])
        m = E._leer(S, G, pet)
        j = next(x for x in m.c["joints"] if x["id"] == "cadera_cabeceo")
        self.assertIn("servo_cadera.body", m.moviles["cadera_cabeceo"])
        self.assertNotIn("servo_cadera.output", m.moviles["cadera_cabeceo"])
        giro = G.giro(j["axis"]["point_mm"], j["axis"]["direction"], 90)
        cuerpo = G.caja_exacta(G.mover(m.cuerpos["servo_cadera.body"].forma, giro))
        for got, want in zip(cuerpo, (-5, -10, -15, 5, 0, 5)):
            self.assertAlmostEqual(got, want, places=6)
        salida = G.caja_exacta(m.cuerpos["servo_cadera.output"].forma)
        for got, want in zip(salida, (-4, 0, -4, 4, 4, 4)):
            self.assertAlmostEqual(got, want, places=6)


class Rechazos(ConFicheros):
    def test_la_rodilla_de_pie_sin_el_campo_dice_que_union_va_al_lado_equivocado(self):
        c = R.desde_la_tibia(R.conjunto())
        del c["joints"][0]["actuator_body_on"]
        rec = self.probeta(c, "sin_campo")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("joint rodilla moves nothing", rec["message"])
        self.assertIn("frente_1", rec["message"])
        self.assertIn("muslo", rec["message"])
        self.assertIn("actuator_body_on", rec["message"])

    def test_el_cuerpo_en_el_hijo_con_el_cuerpo_atornillado_al_padre_tambien(self):
        c = R.conjunto()
        c["joints"][0]["actuator_body_on"] = "child"
        rec = self.probeta(c, "hijo_mal")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("frente_1", rec["message"])
        self.assertIn("of the body of servo_rodilla", rec["message"])

    def test_el_plato_atornillado_al_lado_del_cuerpo_dice_cual(self):
        c = R.desde_la_tibia(R.conjunto())
        u = next(x for x in c["connections"] if x["id"] == "plato_1")
        u["joins"] = ["muslo", "servo_rodilla"]
        rec = self.probeta(c, "plato_mal")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("plato_1", rec["message"])
        self.assertIn("of the output of servo_rodilla", rec["message"])

    def test_un_valor_desconocido_lo_rechazan_el_esquema_y_la_orden(self):
        c = R.conjunto()
        c["joints"][0]["actuator_body_on"] = "al_reves"
        self.assertNotEqual([], C.errores_de_esquema(c, C.ESQUEMA_CONJUNTO))
        rec = self.con(R.ficheros(R.SERIE, c), R.PETICION, "value")
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("actuator_body_on “al_reves” is neither parent nor child", rec["message"])

    def test_explicito_padre_da_lo_mismo_que_sin_el_campo(self):
        a = self.probeta(R.conjunto(), "sin")
        c = R.conjunto()
        c["joints"][0]["actuator_body_on"] = "parent"
        b = self.probeta(c, "con")
        self.assertEqual(a["data"], b["data"])
        self.assertEqual((a["code"], a["message"]), (b["code"], b["message"]))


if __name__ == "__main__":
    unittest.main()
