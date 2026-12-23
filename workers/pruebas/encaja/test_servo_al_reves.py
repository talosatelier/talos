"""`actuador_cuerpo_en` en encaja (encargo D2, D-059 ampliado): el servo con el cuerpo en la parte que gira.

- Invariancia al cambiar de base: la rodilla de las probetas (`test_parts/_rodilla.py`, la de serie) descrita como hoy
  (X: base el servo, padre el muslo, hijo la tibia) y de pie (X': base, padre la tibia, hijo el muslo y el cuerpo del
  servo en el hijo; mismo eje, límites con el signo cambiado) es el mismo objeto: mismos choques, holguras, uniones,
  zonas y tramo libre del barrido (con el signo cambiado).
- La pata con dos servos en el muslo (`test_parts/_pata_dos_servos.py`): sin choques en el giro de las dos juntas y el
  cuerpo del servo de la cadera gira con el muslo (sus coordenadas a 90°).
- Rechazos: una unión a una fijación del cuerpo con una pieza del lado de la salida (y al revés) → conjunto_invalido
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
        entradas = [("conjunto", peticion["conjunto"]), *(("solido", s) for s in peticion["solidos"]),
                    *(("ficha", f) for f in peticion["fichas"])]
        return self.correr(entradas, nombre=nombre, lanzar=lanzar)[0]

    def probeta(self, c: dict, nombre: str) -> dict:
        self.assertEqual([], C.errores_de_esquema(c, C.ESQUEMA_CONJUNTO))
        return self.con(R.ficheros(R.SERIE, c), R.PETICION, nombre)


class Invariancia(ConFicheros):
    def test_la_rodilla_de_las_probetas_de_pie_es_el_mismo_objeto_que_colgada(self):
        # sus zonas de cable quedan invadidas montada (zona_supuesta_invadida, D1): no se barren en ninguna de las dos
        self.comparar(self.probeta(R.conjunto(), "x"), self.probeta(R.desde_la_tibia(R.conjunto()), "xp"))

    def test_la_rodilla_minima_de_pie_tambien_y_sus_zonas_libres_giran_con_el_muslo(self):
        x = self.rodilla(C.rodilla(), nombre="x")
        xp = self.rodilla(R.desde_la_tibia(C.rodilla()), nombre="xp")
        self.comparar(x, xp)
        for z in xp["datos"]["zonas"]:
            self.assertFalse(z["invadida"], z)
            [b] = z["barrido"]
            self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-90, 90), z)
        self.assertTrue(all(p["libre"] for p in xp["datos"]["montaje"]), xp["datos"]["montaje"])

    def comparar(self, x: dict, xp: dict):
        dx, dp = x["datos"], xp["datos"]
        self.assertEqual((x["codigo"], xp["codigo"]), ("encaja_con_a_mirar", "encaja_con_a_mirar"), xp["mensaje"])
        self.assertEqual((dx["choques"], dp["choques"]), ([], []))
        # holguras
        hx, hp = por(dx["holguras"], "nombre"), por(dp["holguras"], "nombre")
        self.assertEqual(sorted(hx), sorted(hp))
        for n in hx:
            self.assertAlmostEqual(hx[n]["medida_mm"], hp[n]["medida_mm"], delta=TOL_MM, msg=n)
            self.assertEqual(hx[n]["cumple"], hp[n]["cumple"], n)
        # uniones: sujeta, largos y huecos
        ux, up = por(dx["uniones"], "union"), por(dp["uniones"], "union")
        self.assertEqual(sorted(ux), sorted(up))
        for n in ux:
            self.assertEqual((ux[n]["sujeta"], ux[n]["alineada"]), (up[n]["sujeta"], up[n]["alineada"]), n)
            for k, v in ux[n]["largo"].items():
                if isinstance(v, float):
                    self.assertAlmostEqual(v, up[n]["largo"][k], delta=TOL_MM, msg=(n, k))
                else:
                    self.assertEqual(v, up[n]["largo"][k], (n, k))
            self.assertAlmostEqual(ux[n]["hueco_mm"], up[n]["hueco_mm"], delta=TOL_MM, msg=n)
        # barrido: el mismo tramo libre con el signo cambiado; en X' gira el muslo con el cuerpo del servo
        [bx], [bp] = dx["barrido"], dp["barrido"]
        self.assertEqual((bx["libre_desde_grados"], bx["libre_hasta_grados"]),
                         (-bp["libre_hasta_grados"], -bp["libre_desde_grados"]))
        self.assertEqual((bx["primer_choque_positivo"], bx["primer_choque_negativo"]),
                         (bp["primer_choque_negativo"], bp["primer_choque_positivo"]))
        self.assertIn("servo_rodilla.cuerpo", bp["mueven"])
        self.assertIn("muslo", bp["mueven"])
        self.assertNotIn("servo_rodilla.salida", bp["mueven"])
        self.assertNotIn("tibia", bp["mueven"])
        # zonas (los dos cables del cuerpo): en X' giran con el muslo
        zx, zp = por(dx["zonas"], "zona"), por(dp["zonas"], "zona")
        self.assertEqual(sorted(zx), sorted(zp))
        for n in zx:
            self.assertEqual(zx[n]["invadida"], zp[n]["invadida"], n)
            self.assertAlmostEqual(zx[n]["aire_min_mm"], zp[n]["aire_min_mm"], delta=TOL_MM, msg=n)
            [ax], [ap] = zx[n]["barrido"], zp[n]["barrido"]
            self.assertEqual((ax["libre_desde_grados"], ax["libre_hasta_grados"]),
                             (-ap["libre_hasta_grados"], -ap["libre_desde_grados"]), n)


class PataDosServos(ConFicheros):
    def test_sin_choques_al_girar_las_dos_juntas_y_el_cuerpo_de_la_cadera_gira_con_el_muslo(self):
        rec = self.con(P2.ficheros("encaja"), P2.PETICION_ENCAJA)
        d = rec["datos"]
        self.assertNotEqual(rec["veredicto"], "falla", rec["mensaje"])
        self.assertEqual(d["choques"], [])
        b = por(d["barrido"], "junta")
        self.assertEqual(sorted(b), ["cadera_cabeceo", "rodilla"])
        for j, x in b.items():
            self.assertEqual((x["libre_desde_grados"], x["libre_hasta_grados"]), (-90, 90), j)
        self.assertIn("servo_cadera.cuerpo", b["cadera_cabeceo"]["mueven"])
        self.assertNotIn("servo_cadera.salida", b["cadera_cabeceo"]["mueven"])
        self.assertTrue({"muslo", "servo_rodilla.cuerpo", "servo_rodilla.salida", "tibia"}
                        <= set(b["cadera_cabeceo"]["mueven"]))
        self.assertEqual(set(b["rodilla"]["mueven"]) & {"servo_rodilla.cuerpo", "muslo", "servo_cadera.cuerpo"}, set())
        self.assertTrue(all(u["sujeta"] and u["largo"]["cabe"] for u in d["uniones"]), d["uniones"])

    def test_a_90_grados_de_la_cadera_el_cuerpo_de_su_servo_esta_donde_toca(self):
        # El cuerpo del servo de la cadera (caja x −5…15, y −5…5, z −10…0 en su ficha) colocado: x −5…15, y −10…0,
        # z −5…5. Girado +90° alrededor de +Y por el origen (x' = z, z' = −x): x −5…5, y −10…0, z −15…5.
        lanzar = self.t / "lanzar_geo"
        for ruta, datos in P2.ficheros("encaja").items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        S, G = E._occt()
        from types import SimpleNamespace

        def entrada(papel, ruta):
            return SimpleNamespace(papel=papel, ruta=ruta, camino=lanzar / ruta)
        pet = SimpleNamespace(conjunto=entrada("conjunto", P2.CONJUNTO),
                              solidos=[entrada("solido", r) for r in P2.STEPS.values()],
                              fichas=[entrada("ficha", P2.FICHA_SERVO)])
        m = E._leer(S, G, pet)
        j = next(x for x in m.c["juntas"] if x["id"] == "cadera_cabeceo")
        self.assertIn("servo_cadera.cuerpo", m.moviles["cadera_cabeceo"])
        self.assertNotIn("servo_cadera.salida", m.moviles["cadera_cabeceo"])
        giro = G.giro(j["eje"]["punto_mm"], j["eje"]["direccion"], 90)
        cuerpo = G.caja_exacta(G.mover(m.cuerpos["servo_cadera.cuerpo"].forma, giro))
        for got, want in zip(cuerpo, (-5, -10, -15, 5, 0, 5)):
            self.assertAlmostEqual(got, want, places=6)
        salida = G.caja_exacta(m.cuerpos["servo_cadera.salida"].forma)
        for got, want in zip(salida, (-4, 0, -4, 4, 4, 4)):
            self.assertAlmostEqual(got, want, places=6)


class Rechazos(ConFicheros):
    def test_la_rodilla_de_pie_sin_el_campo_dice_que_union_va_al_lado_equivocado(self):
        c = R.desde_la_tibia(R.conjunto())
        del c["juntas"][0]["actuador_cuerpo_en"]
        rec = self.probeta(c, "sin_campo")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("joint rodilla moves nothing", rec["mensaje"])
        self.assertIn("frente_1", rec["mensaje"])
        self.assertIn("muslo", rec["mensaje"])
        self.assertIn("actuador_cuerpo_en", rec["mensaje"])

    def test_el_cuerpo_en_el_hijo_con_el_cuerpo_atornillado_al_padre_tambien(self):
        c = R.conjunto()
        c["juntas"][0]["actuador_cuerpo_en"] = "hijo"
        rec = self.probeta(c, "hijo_mal")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("frente_1", rec["mensaje"])
        self.assertIn("of the body of servo_rodilla", rec["mensaje"])

    def test_el_plato_atornillado_al_lado_del_cuerpo_dice_cual(self):
        c = R.desde_la_tibia(R.conjunto())
        u = next(x for x in c["uniones"] if x["id"] == "plato_1")
        u["une"] = ["muslo", "servo_rodilla"]
        rec = self.probeta(c, "plato_mal")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("plato_1", rec["mensaje"])
        self.assertIn("of the output of servo_rodilla", rec["mensaje"])

    def test_un_valor_desconocido_lo_rechazan_el_esquema_y_la_orden(self):
        c = R.conjunto()
        c["juntas"][0]["actuador_cuerpo_en"] = "al_reves"
        self.assertNotEqual([], C.errores_de_esquema(c, C.ESQUEMA_CONJUNTO))
        rec = self.con(R.ficheros(R.SERIE, c), R.PETICION, "valor")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("actuador_cuerpo_en “al_reves” is neither padre nor hijo", rec["mensaje"])

    def test_explicito_padre_da_lo_mismo_que_sin_el_campo(self):
        a = self.probeta(R.conjunto(), "sin")
        c = R.conjunto()
        c["juntas"][0]["actuador_cuerpo_en"] = "padre"
        b = self.probeta(c, "con")
        self.assertEqual(a["datos"], b["datos"])
        self.assertEqual((a["codigo"], a["mensaje"]), (b["codigo"], b["mensaje"]))


if __name__ == "__main__":
    unittest.main()
