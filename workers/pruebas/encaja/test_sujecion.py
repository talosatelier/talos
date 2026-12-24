"""Que el tornillo sujete lo que dice que une (revisión C3-R, hallazgos 1 a 4 y los mutantes m1, m2 y m6): el eje
pasa por un agujero de cada pieza que atraviesa, la cabeza no se cuela por el agujero y apoya en la primera pieza; el
largo se mide también sin fijación de ficha (con tuerca, el grueso más la tuerca supuesta; en plástico, la punta dentro
de la pieza donde rosca); y la rosca de la ficha se lee entera (nula, ilegible, de paso, varias métricas). Un componente
comprado bajo la cabeza o en medio (encargo 4) no da «sujeta» si su ficha no declara el agujero; y su cabeza se mide
contra él montada, al girar y al montar (revisión 4), y contra la pieza impresa donde rosca, montada y al montar
(encargo 6). Cada recibo, validado contra contracts/."""

from __future__ import annotations

import math
import unittest
from pathlib import Path

from . import _comun as C


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def placas(diametro: float = C.AGUJERO, grosor_arriba: float = 3) -> dict:
    """Los STEP de dos_piezas con otro agujero o una placa de arriba más gruesa (de z = 3 a 3 + grosor_arriba)."""
    abajo = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], diametro)
    arriba = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, grosor_arriba), [(0, 0)], diametro)
    return {"piezas/abajo.step": abajo.val(), "piezas/arriba.step": arriba.val()}


def con_tornillo(designacion: str, posicion, rosca_en: str = "tuerca", grosor_arriba: float = 3, **k) -> tuple:
    c, _ = C.dos_piezas()
    c["uniones"] = [C.tornillo("t1", ["arriba", "abajo"], designacion, posicion, rosca_en=rosca_en)]
    return c, placas(grosor_arriba=grosor_arriba, **k)


class NoSujeta(C.ConCarpeta):
    def test_un_tornillo_a_50_mm_de_las_placas_no_sujeta_y_dice_a_cuanto_queda_el_eje(self):
        rec = self.encaja(*con_tornillo("M2x8", (50, 50, 6)))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_sujeta"), rec["mensaje"])
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertFalse(u["sujeta"])
        h = una(u["agujeros"], pieza="arriba")
        self.assertFalse(h["por_dentro"])
        self.assertAlmostEqual(h["eje_a_mm"], math.hypot(40, 40), places=3)
        self.assertTrue(rec["mensaje"].startswith("Screw t1 does not hold arriba: it does not go through it: the axis "
                                                  "is 56.56"), rec["mensaje"])

    def test_una_placa_a_10_mm_del_eje_de_un_tornillo_alineado_con_su_fijacion_no_la_sujeta(self):
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        c = C.conjunto([C.pieza("placa", (10, -5, 0))], base="placa",
                       componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                     "colocacion": {"posicion_mm": [0, 0, 0]}}],
                       uniones=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), fijacion="f1",
                                           rosca_en="metal")],
                       montaje=[{"paso": "poner_bloque", "mueve": ["bloque"], "direccion": [0, 0, 1],
                                 "recorrido_mm": 20},
                                {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
        placa = C.caja(10, -5, 0, 20, 5, 3)
        rec = self.encaja(c, {"piezas/placa.step": C.a_su_sistema(placa, (10, -5, 0))}, {"fichas/bloque.json": ficha})
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not hold placa: it does not go through it: the axis is 10 mm "
                                         "away.")

    def test_un_agujero_de_5_con_la_cabeza_supuesta_de_4_deja_colar_la_cabeza(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6), diametro=5.0))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not hold arriba: the head (Ø4) slips through its hole of Ø5.")
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertEqual((u["cabeza"]["diametro_mm"], una(u["agujeros"], pieza="arriba")["agujero_d_mm"]), (4.0, 5.0))

    def test_una_cabeza_2_mm_por_encima_de_la_placa_no_apoya(self):
        rec = self.encaja(*con_tornillo("M2x10", (0, 0, 8)))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not hold arriba: the head is 2 mm from it: it does not rest "
                                         "on it.")
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertEqual((u["cabeza"]["a_la_pieza_mm"], u["sujeta"]), (2.0, False))

    def test_la_cabeza_en_el_aire_de_un_m2x8_en_el_plato_falla_por_la_cabeza_y_el_largo_dice_lo_que_mide(self):
        c = C.rodilla("M2x8")
        for u in c["uniones"]:
            if u["id"].startswith("tibia_plato"):
                u["posicion_mm"][2] += 2.0
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw tibia_plato_1 does not hold tibia: the head is 2 mm from it: it does "
                                         "not rest on it.")
        largo = una(rec["datos"]["uniones"], union="tibia_plato_1")["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["entra_mm"]), (5.0, 3.0))

    def test_un_tornillo_que_sujeta_lo_dice_con_su_cabeza_apoyada_y_el_agujero_medido(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6)))
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertTrue(u["sujeta"], rec["mensaje"])
        self.assertIsNone(u["no_sujeta"])
        self.assertEqual(u["cabeza"], {"tipo": "alomada", "diametro_mm": 4.0, "alto_mm": 1.6, "pieza": "arriba",
                                       "a_la_pieza_mm": 0.0, "a_la_pieza_incertidumbre_mm": 0.0})
        for h in u["agujeros"]:
            self.assertEqual((h["por_dentro"], h["agujero_d_mm"], h["eje_a_mm"]), (True, 2.4, None), h)

    def test_la_cabeza_hundida_en_la_placa_es_choque_montado(self):
        # mata el mutante m1: la cabeza (z = 5 a 6,6) dentro de la placa de arriba (z = 3 a 6): π · 2² · 1 − el agujero
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 5)))
        self.assertEqual(rec["codigo"], "choque_montado", rec["mensaje"])
        ch = una(rec["datos"]["choques"], b="t1")
        self.assertEqual(ch["a"], "arriba")
        self.assertAlmostEqual(ch["volumen_mm3"], math.pi * (2 ** 2 - 1.2 ** 2) * 1, places=3)


class LargoSinFijacion(C.ConCarpeta):
    def test_un_m2x6_con_tuerca_en_6_mm_de_placas_no_deja_sitio_a_la_tuerca(self):
        rec = self.encaja(*con_tornillo("M2x6", (0, 0, 6)))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_cabe"), rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x6) does not fit: it goes through 6 mm and with the assumed nut "
                                         "(1.6 mm) it needs 7.6 mm.")
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual({k: largo[k] for k in ("largo_mm", "rosca_en", "atraviesa_mm", "tuerca_alto_mm",
                                                 "hace_falta_mm", "cabe")},
                         {"largo_mm": 6.0, "rosca_en": "tuerca", "atraviesa_mm": 6.0, "tuerca_alto_mm": 1.6,
                          "hace_falta_mm": 7.6, "cabe": False})
        self.assertIn("the nut: neither its place nor the room for the wrench", rec["alcance"]["no_cubre"])

    def test_un_m2x3_con_tuerca_mas_corto_que_las_placas_tampoco_cabe(self):
        rec = self.encaja(*con_tornillo("M2x3", (0, 0, 6)))
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])
        self.assertIn("it needs 7.6 mm", rec["mensaje"])

    def test_un_m2x8_con_tuerca_en_6_mm_de_placas_cabe(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6)))
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["hace_falta_mm"], largo["cabe"]), (6.0, 7.6, True))

    def test_un_m2x4_en_plastico_que_no_llega_a_la_pieza_donde_rosca_no_cabe(self):
        rec = self.encaja(*con_tornillo("M2x4", (0, 0, 13), rosca_en="plastico", grosor_arriba=10))
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x4) does not fit: it does not reach abajo: it is 6 mm short.")
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual((largo["pieza"], largo["atraviesa_mm"], largo["agarre_mm"]), ("abajo", 10.0, -6.0))

    def test_un_m2x5_en_plastico_que_acaba_dentro_de_la_pieza_donde_rosca_cabe_con_2_mm_de_agarre(self):
        rec = self.encaja(*con_tornillo("M2x5", (0, 0, 6), rosca_en="plastico"))
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["agarre_mm"], largo["cabe"]), (3.0, 2.0, True))

    def test_un_m2x8_en_plastico_que_asoma_2_mm_por_debajo_de_la_pieza_donde_rosca_cabe_y_queda_a_mirar(self):
        # C3-A2: un autorroscante que atraviesa la pieza donde rosca vale (sonda x5); si lo que asoma choca con algo,
        # ya lo dice choque_montado. Hasta C3-A2 era tornillo_no_cabe «la punta sale 2 mm por el otro lado de abajo».
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6), rosca_en="plastico"))
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["union"], mirar["pieza"], mirar["asoma_mm"]),
                         ("punta_sale", "t1", "abajo", 2.0))
        self.assertEqual(mirar["texto"], "screw t1 sticks out 2 mm on the other side of abajo")
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["agarre_mm"], largo["asoma_mm"], largo["cabe"]),
                         (3.0, 3.0, 2.0, True))

    def test_un_m2x5_en_plastico_que_acaba_dentro_no_asoma(self):
        rec = self.encaja(*con_tornillo("M2x5", (0, 0, 6), rosca_en="plastico"))
        self.assertEqual(una(rec["datos"]["uniones"], union="t1")["largo"]["asoma_mm"], 0.0)
        self.assertEqual([x for x in rec["datos"]["a_mirar"] if x["tipo"] == "punta_sale"], [])

    def test_un_tornillo_que_rosca_en_un_componente_sin_fijacion_deja_el_largo_sin_comprobar(self):
        ficha = C.ficha_bloque()
        c = C.conjunto([C.pieza("placa", (0, 0, 0))], base="placa",
                       componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                     "colocacion": {"posicion_mm": [0, 0, 0]}}],
                       uniones=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), rosca_en="metal")],
                       montaje=[{"paso": "poner_bloque", "mueve": ["bloque"], "direccion": [0, 0, 1],
                                 "recorrido_mm": 20},
                                {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        rec = self.encaja(c, {"piezas/placa.step": placa.val()}, {"fichas/bloque.json": ficha})
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertIsNone(largo["cabe"])
        [mirar] = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "largo_sin_comprobar"]
        self.assertEqual(mirar["union"], "t1")
        self.assertEqual(mirar["texto"], "the length of screw t1 has not been checked: bloque is a bought component "
                                         "and the connection does not name its fixing: it is not known where it "
                                         "threads in")

    def test_las_dos_placas_del_fixture_llevan_un_tornillo_que_cabe_con_su_tuerca(self):
        c, solidos = C.dos_piezas()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        self.assertTrue(rec["datos"]["uniones"][0]["largo"]["cabe"])


def placa_de_arriba(forma) -> tuple:
    """con_tornillo M2x8 con tuerca en (0, 0, 6) y otra placa de arriba (dibujada en su sistema, z = 0 a 3)."""
    c, solidos = con_tornillo("M2x8", (0, 0, 6))
    solidos["piezas/arriba.step"] = forma.val()
    return c, solidos


class RanuraAbierta(C.ConCarpeta):
    """C3-A2 (sonda x3): una ranura abierta por un canto (horquilla en U) con material a los dos lados del eje sujeta
    si es más estrecha que la cabeza, y queda a mirar; sin material a los dos lados sigue sin sujetar."""

    def test_el_tornillo_en_el_fondo_de_una_u_de_2_4_sujeta_y_queda_a_mirar_que_puede_salirse_de_lado(self):
        u = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(0, -1.2, -1, 11, 1.2, 4)).cut(C.cilindro(0, 0, -1, 4, 1.2))
        rec = self.encaja(*placa_de_arriba(u))
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        fila = una(rec["datos"]["uniones"], union="t1")
        self.assertTrue(fila["sujeta"])
        h = una(fila["agujeros"], pieza="arriba")
        self.assertEqual((h["por_dentro"], h["abierto"], h["ancho_mm"], h["agujero_d_mm"]), (True, True, 2.4, None))
        self.assertEqual(una(fila["agujeros"], pieza="abajo")["abierto"], False)
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["union"], mirar["pieza"], mirar["ancho_mm"]),
                         ("agujero_abierto", "t1", "arriba", 2.4))
        self.assertEqual(mirar["texto"], "screw t1 goes through an open slot of arriba (2.4 mm wide): it may come out "
                                         "sideways")

    def test_una_u_de_5_mm_deja_colar_la_cabeza_de_4(self):
        u = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(0, -2.5, -1, 11, 2.5, 4)).cut(C.cilindro(0, 0, -1, 4, 2.5))
        rec = self.encaja(*placa_de_arriba(u))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not hold arriba: the head (Ø4) slips through its open slot of "
                                         "5 mm.")

    def test_un_tornillo_junto_a_un_canto_recto_no_sujeta(self):
        # las dos placas acaban en x = 10 y el eje va en x = 11,5: material solo a un lado
        c, solidos = con_tornillo("M2x8", (11.5, 0, 6))
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not hold arriba: it does not go through it: the axis is 1.5 "
                                         "mm away.")
        h = una(una(rec["datos"]["uniones"], union="t1")["agujeros"], pieza="arriba")
        self.assertEqual((h["por_dentro"], h["abierto"]), (False, None))

    def test_una_ranura_cerrada_y_un_cajeado_pasan_limpios(self):
        cerrada = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(-3, -1.2, -1, 3, 1.2, 4)) \
            .cut(C.cilindro(-3, 0, -1, 4, 1.2)).cut(C.cilindro(3, 0, -1, 4, 1.2))
        rec = self.encaja(*placa_de_arriba(cerrada), nombre="cerrada")
        self.assertEqual((rec["codigo"], rec["datos"]["a_mirar"]), ("encaja", []), rec["mensaje"])
        h = una(una(rec["datos"]["uniones"], union="t1")["agujeros"], pieza="arriba")
        self.assertEqual((h["abierto"], h["ancho_mm"], h["agujero_d_mm"]), (False, None, 2.4))
        # placa de arriba de 5 mm (z = 3 a 8) con agujero de Ø2,4 y cajeado de Ø4,6 de z = 6 a 8: cabeza en z = 6
        cajeada = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 5), [(0, 0)], C.AGUJERO).cut(C.cilindro(0, 0, 3, 6, 2.3))
        c, solidos = placa_de_arriba(cajeada)
        rec = self.encaja(c, solidos, nombre="cajeado")
        self.assertEqual((rec["codigo"], rec["datos"]["a_mirar"]), ("encaja", []), rec["mensaje"])


    def test_no_cubre_dice_que_los_agujeros_se_miran_con_16_rayos_y_que_el_agujero_guia_es_de_aguanta(self):
        rec = self.encaja(*C.dos_piezas())
        no_cubre = rec["alcance"]["no_cubre"]
        self.assertTrue(any("16 directions" in x and "curved slots" in x for x in no_cubre), no_cubre)
        [guia] = [x for x in no_cubre if "pilot hole" in x]
        self.assertIn("threads into plastic", guia)
        self.assertIn("`aguanta`", guia)

class Cabeza(C.ConCarpeta):
    def con_cabeza(self, cabeza, **k) -> dict:
        c, solidos = C.dos_piezas()
        if cabeza is None:
            del c["uniones"][0]["tornillo"]["cabeza"]
        else:
            c["uniones"][0]["tornillo"]["cabeza"] = cabeza
        return self.encaja(c, solidos, nombre=f"t{len(list(self.t.iterdir()))}", **k)

    def test_una_cabeza_cilindrica_mide_2_d_por_1_d_y_sin_decir_es_alomada(self):
        rec = self.con_cabeza("cilindrica")
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        cab = rec["datos"]["uniones"][0]["cabeza"]
        self.assertEqual((cab["tipo"], cab["diametro_mm"], cab["alto_mm"]), ("cilindrica", 4.0, 2.0))
        cab = self.con_cabeza(None)["datos"]["uniones"][0]["cabeza"]
        self.assertEqual((cab["tipo"], cab["diametro_mm"], cab["alto_mm"]), ("alomada", 4.0, 1.6))

    def test_una_cabeza_avellanada_no_se_modela_y_queda_a_mirar(self):
        rec = self.con_cabeza("avellanada")
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["union"]), ("cabeza_sin_modelar", "t1"))
        cab = rec["datos"]["uniones"][0]["cabeza"]
        self.assertEqual((cab["tipo"], cab["diametro_mm"], cab["a_la_pieza_mm"]), ("avellanada", None, None))
        self.assertTrue(any("avellanada" in x for x in rec["alcance"]["no_cubre"]))

    def test_otra_cabeza_no_vale_y_dice_las_tres_que_valen(self):
        rec = self.con_cabeza("allen", validar=False)
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("cilindrica, alomada, avellanada", rec["mensaje"])
        self.assertNotEqual([], C.errores_de_esquema(C.dos_piezas()[0] | {"uniones": [
            {**C.dos_piezas()[0]["uniones"][0], "tornillo": {"designacion": "M2x8", "cabeza": "allen",
                                                             "rosca_en": "tuerca"}}]}, C.ESQUEMA_CONJUNTO))

    def test_no_cubre_dice_lo_fino_entre_dos_tramos_y_que_el_montaje_va_con_las_juntas_a_cero(self):
        rec = self.con_cabeza("alomada")
        no_cubre = " | ".join(rec["alcance"]["no_cubre"])
        self.assertIn("thinner than the assembly stretch", no_cubre)
        self.assertIn("joints at 0°", no_cubre)



def placa_comprada(*cajas, fijaciones=()) -> dict:
    """La ficha de una placa de 20 × 20 × 2 (z = 0 a 2) y, además, las cajas dadas: (min, max[, parte])."""
    f = C.ficha_bloque((-10, -10, 0), (10, 10, 2), fijaciones)
    f["formas"] += [{**f["formas"][0], "min": list(a), "max": list(b), "parte": (*parte, "cuerpo")[0]}
                    for a, b, *parte in cajas]
    return f


def con_componente(z_cabeza: float = 8, designacion: str = "M2x6", *, posicion=(0, 0), cabeza: str = "alomada",
                   tapa: bool = False, ficha: dict | None = None, eje=(0, 0, -1)) -> tuple:
    """(conjunto, sólidos, fichas): un bloque impreso de 20 × 20 × 6 con un agujero guía de Ø1,6 y, encima, una placa
    comprada de 20 × 20 × 2 (z = 6 a 8, todo «medido») que aprieta un tornillo; con `tapa`, otra pieza impresa de 3 mm
    encima de la placa, que queda en medio."""
    x, y = posicion
    piezas = [C.pieza("bloque")]
    solidos = {"piezas/bloque.step": C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 6), [(0, 0)], 1.6).val()}
    une, montaje = ["placa", "bloque"], [{"paso": "poner_placa", "mueve": ["placa"]}]
    if tapa:
        piezas.append(C.pieza("tapa", (0, 0, 8)))
        solidos["piezas/tapa.step"] = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO).val()
        une, montaje = ["tapa", *une], [*montaje, {"paso": "poner_tapa", "mueve": ["tapa"]}]
    t = C.tornillo("t1", une, designacion, (x, y, z_cabeza), eje, rosca_en="plastico")
    t["tornillo"]["cabeza"] = cabeza
    c = C.conjunto(piezas, base="bloque", uniones=[t],
                   componentes=[{"id": "placa", "ficha": "fichas/placa.json", "colocacion": {"posicion_mm": [0, 0, 6]}}],
                   montaje=[{"direccion": [0, 0, -1], "recorrido_mm": 20, **p}
                            for p in (*montaje, {"paso": "poner_t1", "mueve": ["t1"], "direccion": list(eje)})])
    return c, solidos, {"fichas/placa.json": ficha or placa_comprada()}


CONECTOR = ((1.5, -5, 2), (8, 5, 7))               # de la propia placa: 5 mm de alto, a 1,5 mm del eje del tornillo


class SobreUnComponente(C.ConCarpeta):
    """La ficha dibuja macizo un componente comprado: sin el agujero declarado en ella, con uno bajo la cabeza o en medio
    no se puede decir que el tornillo sujeta. Lo que sí se mide contra esas formas, se mide."""

    def de(self, *args, **k) -> tuple:
        rec = self.encaja(*con_componente(*args, **k))
        return rec, una(rec["datos"]["uniones"], union="t1")

    def sin_comprobar(self, rec: dict) -> dict:
        return una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")

    def test_la_cabeza_sobre_una_placa_comprada_queda_a_mirar_y_nunca_dice_que_sujeta(self):
        rec, u = self.de()
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        self.assertEqual(u["cabeza"], {"tipo": "alomada", "diametro_mm": 4.0, "alto_mm": 1.6, "pieza": "placa",
                                       "a_la_pieza_mm": 0.0, "a_la_pieza_incertidumbre_mm": 0.0})
        self.assertEqual(u["no_sujeta"]["pieza"], "placa")
        self.assertIn("solid", u["no_sujeta"]["motivo"])
        self.assertEqual(u["hueco_mm"], 0.0)
        x = self.sin_comprobar(rec)
        self.assertEqual((x["union"], x["componente"], x["metida_mm"], x["pisa_mm"]), ("t1", "placa", 0.0, 0.0))
        self.assertEqual(x["texto"], "it has not been checked that screw t1 holds placa: its datasheet does not "
                                     "declare the hole it goes through and its shapes are solid; the head rests on "
                                     "the component's shapes. To review on the component: that the M2 passes and that "
                                     "the head (Ø4 mm) does not slip through. The warning goes away by declaring that "
                                     "hole in its datasheet, with its measured diameter (a fixing with a thread of "
                                     "type `paso`)")
        self.assertEqual([a["tipo"] for a in rec["datos"]["a_mirar"]], ["agujero_sin_comprobar"])

    def test_la_cabeza_2_mm_por_encima_de_la_placa_comprada_no_apoya(self):
        rec, u = self.de(10, "M2x8")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_sujeta"), rec["mensaje"])
        self.assertIs(u["sujeta"], False)
        self.assertEqual(u["cabeza"]["a_la_pieza_mm"], 2.0)
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "the head is 2 mm from the shapes of its "
                                                                      "datasheet: it does not rest on them"})

    def test_la_cabeza_en_el_aire_no_apoya_aunque_tenga_al_lado_algo_del_componente(self):
        for nombre, conector, toca in (("lo_toca", ((2, -10, 2), (10, 10, 8)), 0.0), ("lo_pisa", CONECTOR, 0.0)):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(10, "M2x8", ficha=placa_comprada(conector)), nombre=nombre)
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
                self.assertEqual(u["cabeza"]["a_la_pieza_mm"], toca)        # el conector, no la placa de debajo
                self.assertEqual(u["no_sujeta"]["motivo"], "the head is 2 mm from the shapes of its datasheet: it "
                                                           "does not rest on them")

    def test_la_cabeza_apoya_hasta_0_05_mm_y_a_0_06_no(self):
        for z, sujeta, metida, dice in ((8.04, None, 0.0, "the head rests on the component's shapes"), (8.06, False, None, "is "
                                                                                                                "0.06 "
                                                                                                                "mm "
                                                                                                                "from"),
                                        (7.96, None, 0.0, "the head rests on the component's shapes"),
                                        (7.94, None, 0.06, "the head is 0.06 mm inside the component's shapes")):
            with self.subTest(z=z):
                rec = self.encaja(*con_componente(z), nombre=f"z{z}")
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertIs(u["sujeta"], sujeta, rec["mensaje"])
                self.assertIn(dice, u["no_sujeta"]["motivo"])
                if sujeta is None:
                    self.assertEqual(self.sin_comprobar(rec)["metida_mm"], metida)

    def test_la_cabeza_apoyada_con_otra_parte_encima_dice_que_apoya_y_cuanto_la_pisa(self):
        rec, u = self.de(8, ficha=placa_comprada(((-10, -10, 3), (10, 10, 9)), ((8, 8, 2), (10, 10, 3))))
        self.assertEqual((rec["veredicto"], u["sujeta"]), ("a_mirar", None), rec["mensaje"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["metida_mm"], x["pisa_mm"]), (0.0, 0.6))
        self.assertIn("the head rests on the component's shapes, but another part of it cuts 0.6 mm into it", x["texto"])

    def test_la_cabeza_apoyada_con_un_conector_en_su_sitio_dice_cuanto_sube(self):
        rec, u = self.de(ficha=placa_comprada(CONECTOR))
        self.assertEqual((rec["veredicto"], u["sujeta"]), ("a_mirar", None), rec["mensaje"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["metida_mm"], x["pisa_mm"]), (5.0, 0.0))
        self.assertIn("the head rests on the component's shapes, but another part of it takes up its place: it rises "
                      "5 mm above its face", x["texto"])

    def test_un_conector_del_componente_de_en_medio_en_el_sitio_de_la_cabeza_se_dice(self):
        c, solidos, fichas = con_componente(8.5, "M2x8", ficha=placa_comprada(CONECTOR))
        c["piezas"].append(C.pieza("arandela", (0, 0, 8)))
        solidos["piezas/arandela.step"] = C.con_agujeros(C.cilindro(0, 0, 0, 0.5, 1.4), [(0, 0)], 2.2).val()
        c["uniones"][0]["une"] = ["arandela", "placa", "bloque"]
        c["montaje"].insert(1, {**c["montaje"][0], "paso": "poner_arandela", "mueve": ["arandela"]})
        rec = self.encaja(c, solidos, fichas)
        self.assertIsNone(una(rec["datos"]["uniones"], union="t1")["sujeta"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["componente"], x["metida_mm"]), ("placa", 4.5))
        self.assertIn("a part of it takes up the place of the head: it rises 4.5 mm above its face", x["texto"])
        self.assertIn("that the head (Ø4 mm) has room", x["texto"])

    def test_con_la_placa_entera_por_encima_de_la_cara_de_la_cabeza_no_sujeta(self):
        rec, u = self.de(6, "M2x6")
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "nothing of it is left under the head: the "
                                                                      "shapes of its datasheet end above the face of "
                                                                      "the head"})

    def test_la_cabeza_metida_1_mm_en_la_placa_maciza_dice_cuanto(self):
        rec, u = self.de(7, "M2x6")
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        x = self.sin_comprobar(rec)
        self.assertEqual(x["metida_mm"], 1.0)
        self.assertIn("the head is 1 mm inside the component's shapes: either there is a recess there that the "
                      "datasheet does not draw, or it collides", x["texto"])

    def test_la_cabeza_metida_5_mm_dice_5_y_no_su_altura(self):
        rec, u = self.de(11, "M2x8", ficha=C.ficha_bloque((-10, -10, 0), (10, 10, 10)))
        x = self.sin_comprobar(rec)
        self.assertEqual((u["sujeta"], x["metida_mm"], x["pisa_mm"]), (None, 5.0, 0.0))
        self.assertIn("the head is 5 mm inside the component's shapes", x["texto"])

    def test_sin_nada_del_componente_bajo_la_cabeza_no_sujeta(self):
        rec, u = self.de(posicion=(13, 0))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "the axis does not go through the shapes of its "
                                                                      "datasheet: it is 3 mm from them"})

    def test_con_el_eje_fuera_de_la_placa_no_sujeta_aunque_la_cabeza_pise_su_canto(self):
        for x, lejos in ((11, "1"), (11.95, "1.95")):
            with self.subTest(x=x):
                rec = self.encaja(*con_componente(posicion=(x, 0)), nombre=f"x{x}")
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
                self.assertEqual(u["no_sujeta"]["motivo"], "the axis does not go through the shapes of its datasheet: "
                                                           f"it is {lejos} mm from them")

    def test_un_tornillo_torcido_que_solo_toca_con_el_borde_de_la_cabeza_no_dice_que_apoya(self):
        a = math.radians(30)
        rec, u = self.de(8 + 2 * math.sin(a), eje=(math.sin(a), 0, -math.cos(a)))
        self.assertIsNone(u["sujeta"], rec["mensaje"])
        self.assertIn("the head only touches the component's shapes with its edge: next to the axis they are 0.58 mm "
                      "away",
                      self.sin_comprobar(rec)["texto"])
        self.assertNotIn("rests", self.sin_comprobar(rec)["texto"])
        self.assertNotIn("The warning goes away", self.sin_comprobar(rec)["texto"])          # con el agujero no basta

    def test_el_eje_por_un_hueco_que_dibuja_la_ficha_no_es_que_no_pase(self):
        marco = [((-10, -10, 0), (-1.2, 10, 2)), ((1.2, -10, 0), (10, 10, 2)), ((-10, -10, 0), (10, -1.2, 2)),
                 ((-10, 1.2, 0), (10, 10, 2))]
        ficha = placa_comprada(*marco)
        ficha["formas"] = ficha["formas"][1:]                        # la placa, hecha de cuatro cajas alrededor del hueco
        rec, u = self.de(ficha=ficha)
        self.assertEqual((rec["veredicto"], u["sujeta"]), ("a_mirar", None), rec["mensaje"])
        self.assertIn("its datasheet does not declare the hole it goes through (its shapes leave a gap of 2.4 mm "
                      "there); the head rests on the component's shapes", self.sin_comprobar(rec)["texto"])
        rec = self.encaja(*con_componente(7, ficha=ficha), nombre="metida")
        self.assertIn("(its shapes leave a gap of 2.4 mm there); the head is 1 mm inside the component's shapes",
                      self.sin_comprobar(rec)["texto"])

    def test_la_cabeza_sobre_la_segunda_parte_de_un_componente_se_mide_contra_esa(self):
        ficha = placa_comprada(((-5, -5, 0), (5, 5, 2), "salida"))
        ficha["formas"][0]["min"] = [6, -10, 0]                      # el cuerpo queda a 6 mm del eje
        rec, u = self.de(ficha=ficha)
        self.assertEqual((rec["veredicto"], u["sujeta"], u["cabeza"]["a_la_pieza_mm"]), ("a_mirar", None, 0.0),
                         rec["mensaje"])
        self.assertIn("the head rests on the component's shapes", self.sin_comprobar(rec)["texto"])

    def test_una_cabeza_avellanada_sobre_un_componente_queda_a_mirar_con_lo_medido(self):
        """Dónde cae «bajo la cabeza» en una avellanada no lo dice el esquema: nada de eso es un «falla»."""
        for nombre, args, ficha, dice in (
                ("en_su_cara", (8,), None, "the component's shapes start at the point under the head"),
                ("enrasada", (6,), C.ficha_bloque((-10, -10, 0), (10, 10, 1)), "the component's shapes end at the "
                                                                               "point under the head or above it"),
                ("en_el_aire", (11, "M2x10"), None, "the component's shapes start 3 mm beyond the point under the "
                                                    "head")):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(*args, cabeza="avellanada", ficha=ficha), nombre=nombre)
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertEqual((rec["veredicto"], u["sujeta"]), ("a_mirar", None), rec["mensaje"])
                self.assertEqual(sorted(a["tipo"] for a in rec["datos"]["a_mirar"]),
                                 ["agujero_sin_comprobar", "cabeza_sin_modelar"])
                x = self.sin_comprobar(rec)
                self.assertEqual((x["metida_mm"], x["pisa_mm"]), (None, None))
                self.assertIn(dice, x["texto"])
                self.assertNotIn("the head rests", x["texto"])
                self.assertIn("To review on the component: that the M2 passes and that the head seats. With that hole "
                              "declared in its datasheet", x["texto"])
                self.assertIn("only the question of the head would be left", x["texto"])

    def test_una_avellanada_con_el_eje_fuera_del_componente_no_sujeta(self):
        rec, u = self.de(posicion=(13, 0), cabeza="avellanada")
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertIn("the axis does not go through the shapes of its datasheet: it is 3 mm from", u["no_sujeta"]["motivo"])

    def test_un_componente_en_medio_tampoco_dice_que_sujeta(self):
        rec, u = self.de(11, "M2x10", tapa=True)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        self.assertEqual(u["cabeza"]["a_la_pieza_mm"], 0.0)          # la cabeza apoya en la tapa impresa
        x = self.sin_comprobar(rec)
        self.assertEqual((x["componente"], x["metida_mm"], x["pisa_mm"]), ("placa", 0.0, 0.0))
        self.assertNotIn("head", x["texto"])

    def test_si_una_pieza_impresa_falla_el_motivo_es_el_suyo(self):
        c, solidos, fichas = con_componente(11, "M2x10", tapa=True)
        solidos["piezas/tapa.step"] = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], 5).val()
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertEqual((u["sujeta"], u["no_sujeta"]["pieza"]), (False, "tapa"))
        self.assertEqual(self.sin_comprobar(rec)["componente"], "placa")        # y lo de la placa se dice igual

    def test_dos_componentes_seguidos_quedan_a_mirar_los_dos(self):
        c, solidos, fichas = con_componente(10, "M2x8")
        c["componentes"].append({**c["componentes"][0], "id": "separador", "colocacion": {"posicion_mm": [0, 0, 8]}})
        c["uniones"][0]["une"] = ["separador", "placa", "bloque"]
        c["montaje"].insert(1, {**c["montaje"][0], "paso": "poner_separador", "mueve": ["separador"]})
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        self.assertEqual([(a["componente"], a["metida_mm"]) for a in rec["datos"]["a_mirar"]],
                         [("separador", 0.0), ("placa", 0.0)])
        self.assertEqual(una(rec["datos"]["uniones"], union="t1")["no_sujeta"]["pieza"], "separador")

    def test_un_tornillo_que_no_llega_al_componente_de_en_medio_no_lo_sujeta(self):
        rec, u = self.de(11, "M2x2", tapa=True)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "it does not reach the shapes of its datasheet: "
                                                                      "it is 1 mm short"})

    def test_un_tornillo_al_que_le_faltan_dos_decimas_tampoco_llega(self):
        for nombre, ficha, dice in (("a_0_2", C.ficha_bloque((-10, -10, 0), (10, 10, 1.8)),
                                     "it does not reach the shapes of its datasheet: it is 0.2 mm short"),
                                    ("a_ras", None, "it does not go into the shapes of its datasheet: the tip stays "
                                                    "at their face")):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(11, "M2x3", tapa=True, ficha=ficha), nombre=nombre)
                self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
                self.assertEqual(una(rec["datos"]["uniones"], union="t1")["no_sujeta"], {"pieza": "placa", "motivo": dice})

    def test_un_asiento_dudoso_en_una_malla_no_tapa_lo_que_falla_en_un_componente_ni_al_reves(self):
        for nombre, designacion, sujeta, culpable in (("falla", "M2x2", False, "placa"), ("a_mirar", "M2x10", None, "tapa")):
            with self.subTest(nombre):
                c, solidos, fichas = con_componente(11.05, designacion, tapa=True)       # a 0,05 ± 0,01 mm de la tapa
                next(p for p in c["piezas"] if p["id"] == "tapa")["solido"] = "piezas/tapa.stl"
                solidos["piezas/tapa.stl"] = solidos.pop("piezas/tapa.step")
                rec = self.encaja(c, solidos, fichas, nombre=nombre)
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertEqual((u["sujeta"], u["no_sujeta"]["pieza"]), (sujeta, culpable), rec["mensaje"])
                tipos = {a["tipo"] for a in rec["datos"]["a_mirar"]} & {"agujero_sin_comprobar", "asiento_sin_decidir"}
                self.assertEqual(tipos, {"agujero_sin_comprobar", "asiento_sin_decidir"} if sujeta is None else set())

    def test_un_componente_al_final_sin_fijacion_no_dice_que_sujeta_y_no_repite_el_aviso(self):
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        c = C.conjunto([C.pieza("placa")], base="placa",
                       componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                     "colocacion": {"posicion_mm": [0, 0, 0]}}],
                       uniones=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), rosca_en="metal")])
        rec = self.encaja(c, {"piezas/placa.step": placa.val()}, {"fichas/bloque.json": C.ficha_bloque()})
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertIsNone(u["sujeta"])
        self.assertEqual(u["no_sujeta"], {"pieza": "bloque", "motivo": u["largo"]["sin_medir"]})
        self.assertEqual([a["tipo"] for a in rec["datos"]["a_mirar"]], ["largo_sin_comprobar"])

    def test_con_una_pieza_en_stl_debajo_tampoco_dice_que_sujeta(self):
        c, solidos, fichas = con_componente()
        c["piezas"][0]["solido"] = "piezas/bloque.stl"
        rec = self.encaja(c, {"piezas/bloque.stl": solidos["piezas/bloque.step"]}, fichas)
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertIsNone(u["sujeta"])
        self.assertEqual(self.sin_comprobar(rec)["componente"], "placa")
        self.assertEqual([a for a in rec["datos"]["a_mirar"] if a["tipo"] == "asiento_sin_decidir"], [])

    def test_una_fijacion_en_una_parte_que_la_ficha_no_dibuja_deja_el_hueco_sin_medir_y_lo_dice(self):
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "en": "salida", "posicion": (0, 0, 0), "profundidad": 4}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        c = C.conjunto([C.pieza("placa")], base="placa",
                       componentes=[{"id": "servo", "ficha": "fichas/servo.json", "colocacion": {"posicion_mm": [0, 0, 0]}}],
                       uniones=[C.tornillo("t1", ["placa", "servo"], "M2x6", (0, 0, 3), fijacion="f1", rosca_en="metal")])
        rec = self.encaja(c, {"piezas/placa.step": placa.val()}, {"fichas/servo.json": ficha})
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertTrue(u["sujeta"])
        self.assertIsNone(u["hueco_mm"])
        x = una(rec["datos"]["a_mirar"], tipo="hueco_sin_medir")
        self.assertEqual(x["sin_material"], ["servo"])
        self.assertEqual(x["texto"], "the datasheet of servo does not draw its `salida`, which screw t1 threads into, "
                                     "so the gap the screw closes when tightened has not been measured")


class AgujeroDeclarado(C.ConCarpeta):
    """El agujero de paso que la ficha declara (una fijación con rosca de tipo `paso`), alineado con el tornillo: se usa
    para decir si el tornillo pasa, si la cabeza se cuela y, con la cabeza apoyada, que sujeta (revisión 4, H2)."""

    PASO = {"id": "esquina_1", "posicion": (0, 0, 2), "profundidad": 2, "tipo": "paso", "diametro": 2.4}

    def de(self, *cajas, nombre: str = "trabajo", z: float = 8, designacion: str = "M2x6", cota: dict | None = None,
           con: dict | None = None, **paso) -> tuple:
        ficha = placa_comprada(*cajas, fijaciones=[{**self.PASO, **paso}])
        if cota is not None:
            ficha["fijaciones"][0]["rosca"]["diametro_agujero_mm"] = cota
        rec = self.encaja(*con_componente(z, designacion, ficha=ficha, **(con or {})), nombre=nombre)
        return rec, una(rec["datos"]["uniones"], union="t1")

    def test_con_su_agujero_de_paso_declarado_y_la_cabeza_apoyada_sujeta_y_no_queda_nada_a_mirar(self):
        rec, u = self.de()
        self.assertEqual((rec["veredicto"], rec["codigo"], u["sujeta"], u["no_sujeta"]), ("pasa", "encaja", True, None),
                         rec["mensaje"])
        self.assertEqual(rec["datos"]["a_mirar"], [])
        self.assertEqual(u["agujeros_de_ficha"], [{"componente": "placa", "fijacion": "esquina_1", "diametro_mm": 2.4}])

    def test_un_agujero_menor_que_el_tornillo_no_lo_deja_pasar_y_uno_como_la_cabeza_la_deja_colar(self):
        for diametro, sujeta, motivo in (
                (1, False, "the M2 does not go through the Ø1 mm hole its datasheet declares (esquina_1)"),
                (1.95, False, "the M2 does not go through the Ø1.95 mm hole its datasheet declares (esquina_1)"),
                (2, True, None), (3.95, True, None),
                (4, False, "the head (Ø4) slips through the Ø4 mm hole its datasheet declares (esquina_1)"),
                (5, False, "the head (Ø4) slips through the Ø5 mm hole its datasheet declares (esquina_1)")):
            with self.subTest(diametro=diametro):
                rec, u = self.de(nombre=f"d{diametro}", diametro=diametro)
                self.assertIs(u["sujeta"], sujeta, rec["mensaje"])
                self.assertEqual(u["no_sujeta"], motivo and {"pieza": "placa", "motivo": motivo})
                self.assertEqual(rec["codigo"], "encaja" if sujeta else "tornillo_no_sujeta")

    def test_solo_cuenta_si_esta_alineado_con_el_tornillo_como_una_fijacion(self):
        for nombre, paso, sujeta, dice in (
                ("a_0_1", {"posicion": (0.1, 0, 2)}, True, None),
                ("a_0_11", {"posicion": (0.11, 0, 2)}, None, "its datasheet does not declare the hole it goes through"),
                ("torcido", {"eje": (0.1, 0, -1)}, None, "its datasheet does not declare the hole it goes through"),
                ("desde_abajo", {"posicion": (0, 0, 0), "eje": (0, 0, 1)}, True, None),
                ("con_rosca", {"tipo": "metrica"}, None, "its datasheet does not declare the hole it goes through"),
                ("justo", {"posicion": (0.1, 0, 2), "diametro": 2.1}, None,
                 "the Ø2.1 mm hole its datasheet declares (esquina_1) is 0.1 mm from the axis: the M2 is left without "
                 "clearance")):
            with self.subTest(nombre):
                rec, u = self.de(nombre=nombre, **paso)
                self.assertIs(u["sujeta"], sujeta, rec["mensaje"])
                if dice:
                    self.assertIn(dice, una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")["texto"])

    def test_la_cota_del_agujero_sin_medir_cuenta_como_las_demas_de_la_ficha(self):
        rec, u = self.de(cota={"valor": 2.4, "estado": "fuente", "fuente": "hoja"})
        self.assertIs(u["sujeta"], True)
        [x] = rec["datos"]["a_mirar"]
        self.assertEqual((x["tipo"], x["componente"], x["datos"]),
                         ("ficha_sin_medir", "placa", ["fijaciones.esquina_1.rosca.diametro_agujero_mm"]))

    def test_un_agujero_de_paso_sin_su_diametro_queda_a_mirar_y_dice_que_falta(self):
        rec, u = self.de(cota={"valor": None, "estado": "no_publicado"})
        self.assertIsNone(u["sujeta"], rec["mensaje"])
        self.assertIn("its datasheet declares a clearance hole there (esquina_1) without its diameter",
                      una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")["texto"])

    def test_un_agujero_que_no_llega_a_todo_lo_que_atraviesa_el_tornillo_no_basta(self):
        """Dos orejas del mismo componente, una encima de la otra, y solo la de arriba con su agujero declarado."""
        rec, u = self.de(((-10, -10, 4), (10, 10, 5)), ((8, 8, 2), (10, 10, 4)), z=11, designacion="M2x10",
                         posicion=(0, 0, 5), profundidad=1)
        self.assertIsNone(u["sujeta"], rec["mensaje"])
        self.assertIn("the hole its datasheet declares (esquina_1) does not cover everything it goes through: between "
                      "3 and 5 mm under the head its shapes are solid", una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")["texto"])

    def test_con_el_agujero_declarado_la_cabeza_metida_sigue_a_mirar_y_dice_como_se_quita(self):
        rec, u = self.de(CONECTOR)
        self.assertIsNone(u["sujeta"], rec["mensaje"])
        x = una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")
        self.assertEqual(x["metida_mm"], 5.0)
        self.assertNotIn("does not declare", x["texto"])
        self.assertIn("The warning goes away by drawing the place of the head in the shapes of its datasheet", x["texto"])

    def test_un_componente_en_medio_con_su_agujero_declarado_sujeta(self):
        for diametro, sujeta in ((2.4, True), (6, True), (1.5, False)):       # la cabeza apoya en la tapa, no se cuela aquí
            with self.subTest(diametro=diametro):
                rec, u = self.de(nombre=f"d{diametro}", z=11, designacion="M2x10", diametro=diametro, con={"tapa": True})
                self.assertIs(u["sujeta"], sujeta, rec["mensaje"])

    def test_una_avellanada_con_el_agujero_declarado_queda_a_mirar_por_su_asiento(self):
        rec, u = self.de(con={"cabeza": "avellanada"})
        self.assertIsNone(u["sujeta"], rec["mensaje"])
        self.assertEqual(sorted(a["tipo"] for a in rec["datos"]["a_mirar"]), ["agujero_sin_comprobar", "cabeza_sin_modelar"])
        self.assertIn("the `avellanada` head is not modeled", una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")["texto"])

    def test_con_tuerca_en_una_fijacion_de_paso_menor_que_el_tornillo_no_pasa(self):
        for diametro, sujeta in ((2.4, True), (1.5, False)):
            with self.subTest(diametro=diametro):
                placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
                c = C.conjunto([C.pieza("tapa")], base="tapa",
                               componentes=[{"id": "placa", "ficha": "fichas/placa.json",
                                             "colocacion": {"posicion_mm": [0, 0, -2]}}],
                               uniones=[C.tornillo("t1", ["tapa", "placa"], "M2x8", (0, 0, 3), fijacion="esquina_1")])
                ficha = placa_comprada(fijaciones=[{**self.PASO, "diametro": diametro, "profundidad": 5}])
                rec = self.encaja(c, {"piezas/tapa.step": placa.val()}, {"fichas/placa.json": ficha}, nombre=f"d{diametro}")
                self.assertIs(una(rec["datos"]["uniones"], union="t1")["sujeta"], sujeta, rec["mensaje"])


class CabezaContraElComponente(C.ConCarpeta):
    """La cabeza de un tornillo contra el componente que aprieta o atraviesa, al girar y al montar (revisión 4, H1). El
    vástago no: su agujero no lo dibuja la ficha."""

    def servo(self, brazo: str = "salida", z_brazo: float = 2.5, *, arandelas: bool = False, limites=(-100, 100),
              hacia_t1: bool = False, al_brazo: str | None = None, nombre: str = "trabajo") -> dict:
        """Un servo comprado atornillado por sus dos orejas (z = 6 a 8) a un bloque, con una barra que gira a la altura
        de las cabezas (z = 8 a 9,6): dibujada en la `salida` de su ficha (hacia +Y o, `hacia_t1`, sobre un tornillo) o,
        si no, en el brazo impreso. Con `al_brazo` (una designación), un tornillo por el eje une el brazo a la salida."""
        h = 0.5 if arandelas else 0
        barra = ((-2, -2, z_brazo + h), (16, 2, z_brazo + 2 + h) if hacia_t1 else (2, 16, z_brazo + 2 + h))
        cubo = [{"id": "cubo", "en": "salida", "posicion": (0, 0, 6), "profundidad": 6}] if al_brazo else []
        ficha = {**C.ficha_bloque((-16, -6, 0), (16, 6, 2), cubo), "tipo": "actuador", "actuador": C.FICHA_XL330["actuador"],
                 "fuentes": C.FICHA_XL330["fuentes"]}
        dato = ficha["masa_g"]
        ficha["actuador"] = {**ficha["actuador"], "eje": {"punto_mm": {**dato, "valor": [0, 0, 0]}, "direccion": [0, 0, 1]}}
        formas = [((-2, -2, 2.1), (2, 2, 6))] + ([barra] if brazo == "salida" else [])
        ficha["formas"] += [{**ficha["formas"][0], "parte": "salida", "min": list(a), "max": list(b)} for a, b in formas]
        pieza = C.caja(-2, 16, 0, 2, 30, 3) if brazo == "salida" else C.caja(-2, 2.2, 0, 2, 30, 2)
        if al_brazo:
            pieza = C.con_agujeros(C.caja(-3, -3, 0, 3, 30, 2), [(0, 0)], C.AGUJERO)
        solidos = {"piezas/bloque.step": C.con_agujeros(C.caja(-20, -20, 0, 20, 20, 6), [(-12, 0), (12, 0)], 1.6).val(),
                   "piezas/brazo.step": pieza.val()}
        piezas = [C.pieza("bloque"), C.pieza("brazo", (0, 0, 6 + z_brazo + h))]
        une = ["servo", "bloque"]
        if arandelas:
            solidos["piezas/arandela.step"] = C.con_agujeros(C.cilindro(0, 0, 0, 0.5, 2), [(0, 0)], 2.2).val()
            piezas += [C.pieza(f"a{i}", (x, 0, 8), "piezas/arandela.step") for i, x in enumerate((-12, 12))]
        def baja(paso, *mueve):
            return {"paso": paso, "mueve": list(mueve), "direccion": [0, 0, -1], "recorrido_mm": 30}
        c = C.conjunto(piezas, base="bloque",
                       montaje=[baja("poner_servo", "servo"), *(baja(f"poner_{p['id']}", p["id"]) for p in piezas[2:]),
                                baja("atornillar", "t0", "t1"), baja("poner_brazo", "brazo")],
                       componentes=[{"id": "servo", "ficha": "fichas/servo.json", "colocacion": {"posicion_mm": [0, 0, 6]}}],
                       uniones=[C.tornillo(f"t{i}", [f"a{i}", *une] if arandelas else une, "M2x8" if arandelas else "M2x6",
                                           (x, 0, 8 + h), rosca_en="plastico") for i, x in enumerate((-12, 12))],
                       juntas=[{"id": "giro", "tipo": "giro", "padre": "bloque", "hijo": "brazo", "actuador": "servo",
                                "eje": {"punto_mm": [0, 0, 6], "direccion": [0, 0, 1]}, "limites_grados": list(limites)}])
        if al_brazo:
            c["uniones"].append(C.tornillo("t2", ["brazo", "servo"], al_brazo, (0, 0, 8 + z_brazo + h), fijacion="cubo",
                                           rosca_en="plastico"))
            c["montaje"].append(baja("atornillar_brazo", "t2"))
        return self.encaja(c, solidos, {"fichas/servo.json": ficha}, nombre=nombre)

    def test_lo_que_gira_del_propio_servo_y_da_en_las_cabezas_que_lo_atornillan_es_choque_al_girar(self):
        libres = {}
        for nombre, k in (("pieza", {"brazo": "pieza"}), ("salida", {}), ("con_arandelas", {"arandelas": True})):
            with self.subTest(nombre):
                rec = self.servo(nombre=nombre, **k)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_al_girar"), rec["mensaje"])
                [b] = rec["datos"]["barrido"]
                libres[nombre] = (b["libre_desde_grados"], b["libre_hasta_grados"])
                self.assertIn(b["primer_choque_positivo"]["b"], ("t0", "t1"))
        self.assertEqual(libres["pieza"], (-70.3, 70.3))
        self.assertEqual(libres["salida"], libres["pieza"])                 # la misma barra, el mismo choque
        self.assertEqual(libres["con_arandelas"], libres["pieza"])

    def test_con_la_barra_por_encima_de_las_cabezas_gira_libre_y_el_aire_justo_queda_a_mirar(self):
        for nombre, z, cerca in (("a_0_1", 3.7, 0.1), ("a_0_5", 4.1, None)):       # las cabezas acaban en z = 3,6
            with self.subTest(nombre):
                rec = self.servo(z_brazo=z, nombre=nombre)
                self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
                [b] = rec["datos"]["barrido"]
                self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-100, 100))
                justos = [a for a in rec["datos"]["a_mirar"] if a["tipo"] == "par_cercano_sin_holgura"]
                self.assertEqual({(a["a"], a["b"], a["distancia_mm"]) for a in justos},
                                 {("servo.salida", t, 0.1) for t in ("t0", "t1")} if cerca else set())

    def test_montada_bajo_lo_que_gira_del_componente_el_aire_justo_se_dice_sin_angulo_y_dentro_es_choque(self):
        rec = self.servo(z_brazo=3.7, hacia_t1=True, nombre="a_0_1")
        [x] = [a for a in rec["datos"]["a_mirar"] if a["tipo"] == "par_cercano_sin_holgura"]
        self.assertEqual((x["a"], x["b"], x["distancia_mm"], x["junta"]), ("servo.salida", "t1", 0.1, None), x["texto"])
        rec = self.servo(hacia_t1=True, nombre="dentro")
        self.assertEqual(rec["codigo"], "choque_al_girar", rec["mensaje"])
        self.assertEqual([a["b"] for a in rec["datos"]["a_mirar"] if a["tipo"] == "par_cercano_sin_holgura"], [])

    def test_el_vastago_por_dentro_de_su_componente_no_es_choque_y_no_cubre_lo_dice(self):
        rec = self.servo(z_brazo=4.1)
        self.assertEqual(rec["datos"]["choques"], [])
        self.assertTrue(any("shank" in x and "component it clamps or goes through" in x
                            for x in rec["alcance"]["no_cubre"]), rec["alcance"]["no_cubre"])

    def test_un_tornillo_que_gira_con_la_salida_y_cuya_punta_entra_en_el_cuerpo_del_servo_no_se_mira(self):
        """Del brazo (z = 12 a 14) a la salida (8,1 a 12) con un M2x8: la punta, 2 mm dentro del cuerpo (6 a 8), quieto."""
        rec = self.servo("pieza", 6, al_brazo="M2x8")
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        [b] = rec["datos"]["barrido"]
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-100, 100))

    def montaje(self, *args, nombre: str = "trabajo", **k) -> tuple:
        rec = self.encaja(*con_componente(*args, **k), nombre=nombre)
        return rec, una(rec["datos"]["montaje"], paso="poner_t1")

    def test_una_pantalla_del_componente_encima_del_tornillo_no_lo_deja_entrar(self):
        rec, p = self.montaje(ficha=placa_comprada(((-10, -10, 8), (10, 10, 12)), ((8, 8, 2), (10, 10, 8))))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "no_se_puede_montar"), rec["mensaje"])
        self.assertIs(p["libre"], False)
        [ch] = p["choques"]
        self.assertEqual((ch["a"], ch["b"], ch["mm"]), ("t1", "placa.cuerpo", 4.5))      # la cabeza acaba en 3,6

    def test_si_la_cabeza_ya_esta_metida_montada_el_paso_queda_sin_decidir_y_no_choca(self):
        rec, p = self.montaje(7)
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        self.assertIsNone(p["libre"])
        self.assertEqual(p["choques"], [])
        self.assertIn("it is not known either whether it goes in that far", una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")["texto"])

    def test_metida_montada_pero_con_una_pantalla_mas_arriba_si_choca(self):
        rec, p = self.montaje(7, ficha=placa_comprada(((-10, -10, 8), (10, 10, 12)), ((8, 8, 2), (10, 10, 8))))
        self.assertEqual(rec["codigo"], "no_se_puede_montar", rec["mensaje"])
        self.assertIs(p["libre"], False)

    def test_un_pozo_que_la_ficha_dibuja_deja_entrar_la_cabeza(self):
        """La cabeza (Ø4) al fondo de un pozo de 5 × 5 y 8 mm de hondo hecho con las formas de la ficha."""
        paredes = [((-10, -10, 2), (-2.5, 10, 10)), ((2.5, -10, 2), (10, 10, 10)), ((-10, -10, 2), (10, -2.5, 10)),
                   ((-10, 2.5, 2), (10, 10, 10))]
        rec, p = self.montaje(ficha=placa_comprada(*paredes))
        self.assertIs(p["libre"], True, rec["mensaje"])
        x = una(rec["datos"]["a_mirar"], tipo="agujero_sin_comprobar")
        self.assertEqual((x["metida_mm"], x["pisa_mm"]), (0.0, 0.0))


class CabezaContraLaPiezaDondeRosca(C.ConCarpeta):
    """La cabeza de un tornillo contra la pieza impresa en la que rosca (la última de `une`, sin tuerca), montada y al
    montar: el STEP es su forma de verdad, así que falla como contra cualquier otra. El vástago no: rosca en ella."""

    PARED = 1.5                    # mm del eje a la pared de la pieza: 0,5 mm dentro de la cabeza (Ø4)
    AREA = 4 * math.acos(PARED / 2) - PARED * math.sqrt(4 - PARED ** 2)     # lo que la pared corta del disco de Ø4

    def con(self, sobre=None, *, quita=None, arriba=None, z: float = 8, designacion: str = "M2x6", guia: float = 1.6,
            cabeza: str = "alomada", rosca_en: str = "plastico", recorrido: float = 20, eje=(0, 0, -1), formato="step",
            gira=None, mas: dict | None = None, nombre: str = "trabajo", **resto) -> tuple:
        """(recibo, paso del tornillo): `t1` une `arriba` (de serie, una placa de z = 6 a 8 que acaba en x = 1,4) a `bloque`
        (20 × 20 × 6), en el que rosca, con lo que se le añade (`sobre`) y lo que se le `quita`, dibujado ya en el
        conjunto. `gira`: grados alrededor de X de todo el conjunto. `mas`: otras piezas, {ruta: sólido}."""
        bloque = C.caja(-10, -10, 0, 10, 10, 6)
        bloque = bloque if sobre is None else bloque.union(sobre)
        bloque = (bloque if quita is None else bloque.cut(quita)).cut(C.cilindro(0, 0, -1, 6, guia / 2))
        arriba = arriba or C.con_agujeros(C.caja(-10, -10, 6, 1.4, 10, 8), [(0, 0)], C.AGUJERO)
        donde = (0, 0, z)
        if gira:
            a = math.radians(gira)
            bloque, arriba = (x.rotate((0, 0, 0), (1, 0, 0), gira) for x in (bloque, arriba))
            donde, eje = (0, -z * math.sin(a), z * math.cos(a)), (0, math.sin(a), -math.cos(a))
        t = C.tornillo("t1", ["arriba", "bloque"], designacion, donde, eje, rosca_en=rosca_en)
        t["tornillo"]["cabeza"] = cabeza
        solidos = {f"piezas/bloque.{formato}": bloque.val(), "piezas/arriba.step": arriba.val(), **(mas or {})}
        c = C.conjunto([C.pieza(Path(ruta).stem, solido=ruta) for ruta in solidos], uniones=[t],
                       montaje=[{"paso": f"poner_{x}", "mueve": [x], "direccion": list(eje), "recorrido_mm": r}
                                for x, r in (("arriba", 20), ("t1", recorrido))], **{"base": "bloque", **resto})
        rec = self.encaja(c, solidos, nombre=nombre)
        return rec, una(rec["datos"]["montaje"], paso="poner_t1")

    def pared(self, x: float, z0: float = 6, z1: float = 12):
        """Una pared del bloque desde `x`; si no empieza en su cara (z = 6), colgada de una columna que no toca la cabeza."""
        pared = C.caja(x, -5, z0, 8, 5, z1)
        return pared if z0 == 6 else pared.union(C.caja(5, -5, 6, 8, 5, z1))

    def test_una_pared_de_la_pieza_donde_rosca_metida_en_la_cabeza_es_choque_montado(self):
        for formato in ("step", "stl"):
            with self.subTest(formato):
                rec, p = self.con(self.pared(self.PARED), formato=formato, nombre=formato)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_montado"), rec["mensaje"])
                ch = una(rec["datos"]["choques"], donde="montado")
                self.assertEqual((ch["a"], ch["b"]), ("bloque", "t1"))
                self.assertAlmostEqual(ch["volumen_mm3"], self.AREA * 1.6, places=3 if formato == "step" else 1)
                self.assertIs(p["libre"], False)
                self.assertEqual({(x["a"], x["b"], x["mm"]) for x in p["choques"]}, {("t1", "bloque", 0.5)})

    def test_lo_que_la_pieza_donde_rosca_tiene_en_el_camino_de_la_cabeza_no_la_deja_entrar(self):
        """Montada tiene 2,4 mm libres encima (de z = 9,6 a 12); al sacarla, a 2,5 mm entra 0,1 en lo que cuelga."""
        for formato in ("step", "stl"):
            with self.subTest(formato):
                rec, p = self.con(self.pared(self.PARED, 12, 14), formato=formato, nombre=formato)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "no_se_puede_montar"), rec["mensaje"])
                self.assertEqual(rec["mensaje"], "It cannot be assembled in the declared order: at step poner_t1, t1 "
                                                 "collides with bloque 2.5 mm from its place.")
                [ch] = rec["datos"]["choques"]
                self.assertEqual((ch["donde"], ch["a"], ch["b"], ch["mm"]), ("montaje", "t1", "bloque", 2.5))
                self.assertAlmostEqual(ch["volumen_mm3"], self.AREA * 0.1, places=3 if formato == "step" else 1)
                self.assertIs(p["libre"], False)

    def nada_del_tornillo(self, rec: dict, p: dict, *tambien: str):
        """Ni un choque ni nada a mirar del tornillo (salvo los tipos de `tambien`); su paso, libre."""
        self.assertEqual(rec["datos"]["choques"], [], rec["mensaje"])
        self.assertIn(rec["codigo"], ("encaja", "encaja_con_a_mirar"), rec["mensaje"])
        self.assertIs(p["libre"], True)
        raros = [a for a in rec["datos"]["a_mirar"] if not (a["tipo"] == "paso_justo" and a["a"] == "arriba")]
        self.assertEqual([a["tipo"] for a in raros], list(tambien))

    def test_la_cabeza_que_solo_toca_la_pieza_donde_rosca_no_choca(self):
        """A 0 mm de una pared, y apoyada a la vez en la arandela y en la cara de la pieza que la rodea."""
        self.nada_del_tornillo(*self.con(self.pared(2), nombre="pared_a_0"))
        hueco = C.cilindro(0, 0, 4, 6, 1.75)
        arandela = C.con_agujeros(C.cilindro(0, 0, 4, 6, 1.7), [(0, 0)], C.AGUJERO)
        for rosca_en in ("plastico", "inserto", "metal"):
            with self.subTest(rosca_en):
                self.nada_del_tornillo(*self.con(quita=hueco, arriba=arandela, z=6, rosca_en=rosca_en, nombre=rosca_en))
        self.nada_del_tornillo(*self.con(guia=3.2, rosca_en="inserto", nombre="agujero_del_inserto"))

    def test_en_el_fondo_de_un_cajeado_con_el_aire_que_sea_ni_choca_ni_deja_de_entrar(self):
        """La cabeza al fondo de un pozo de la propia pieza (de z = 8 a 14), del mismo diámetro que ella o mayor."""
        for formato, gira, cabeza, designacion, d, aire in (
                ("step", None, "alomada", "M2x6", 4, 0), ("step", None, "cilindrica", "M3x6", 6, 0.01),
                ("step", 30, "alomada", "M2x6", 4, 0), ("step", 30, "cilindrica", "M3x6", 6, 0.5),
                ("stl", None, "alomada", "M2x6", 4, 0.05)):
            nombre = f"{formato}_{gira}_{designacion}_{aire}"
            with self.subTest(nombre):
                rec, p = self.con(C.caja(-10, -10, 6, 10, 10, 14), quita=C.cilindro(0, 0, 6, 15, d / 2 + aire),
                                  arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, d / 2 - 0.2), [(0, 0)], d / 2 + 0.4),
                                  guia=d * 0.4, cabeza=cabeza, designacion=designacion, gira=gira, formato=formato,
                                  nombre=nombre)
                self.nada_del_tornillo(rec, p)

    def test_un_roce_por_debajo_de_la_tolerancia_queda_a_mirar_como_con_las_demas_piezas(self):
        rec, p = self.con(self.pared(1.99))                         # 0,0043 mm³
        self.assertEqual((rec["codigo"], rec["datos"]["choques"], p["libre"]), ("encaja_con_a_mirar", [], True), rec["mensaje"])
        roces = [a for a in rec["datos"]["a_mirar"] if a["tipo"] == "interferencia_pequena"]
        self.assertEqual({(a["a"], a["b"], a["donde"]) for a in roces}, {("bloque", "t1", "montado"), ("t1", "bloque", "montaje")})

    def test_si_al_final_de_su_paso_la_cabeza_sigue_dentro_de_la_pieza_el_recorrido_es_corto(self):
        """En un pozo de 8 mm de hondo desde la cara de la cabeza: a 7 mm sigue dentro; a 9, ya no. El vástago, 6 mm más
        abajo, sigue en el pozo en los dos casos y no cuenta."""
        for recorrido, codigo in ((7, "no_se_puede_montar"), (9, "encaja_con_a_mirar")):
            with self.subTest(recorrido=recorrido):
                rec, p = self.con(C.caja(-10, -10, 6, 10, 10, 16), quita=C.cilindro(0, 0, 6, 17, 2.1),
                                  arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, 2), [(0, 0)], C.AGUJERO),
                                  recorrido=recorrido, nombre=f"r{recorrido}")
                self.assertEqual(rec["codigo"], codigo, rec["mensaje"])
                self.assertIs(p["recorrido_corto"], recorrido == 7)
                if recorrido == 7:
                    self.assertIn("at the end of its 7 mm the box around the head of t1 still goes into bloque",
                                  rec["mensaje"])
                else:
                    self.nada_del_tornillo(rec, p)
        with self.subTest("si solo la atraviesa, se mira entero y una vez"):
            _, p = self.con(C.caja(-10, -10, 6, 10, 10, 16), quita=C.cilindro(0, 0, 6, 17, 2.1), rosca_en="tuerca", guia=2.4,
                            arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, 2), [(0, 0)], C.AGUJERO), recorrido=7, nombre="t")
            [ch] = p["choques"]
            self.assertIn("the box around t1 still goes into bloque", ch["motivo"])

    def test_la_cabeza_avellanada_no_se_modela_y_no_choca(self):
        rec, p = self.con(self.pared(self.PARED), cabeza="avellanada")
        self.nada_del_tornillo(rec, p, "cabeza_sin_modelar")

    def test_el_vastago_por_dentro_de_la_pieza_donde_rosca_no_es_choque_y_no_cubre_lo_dice(self):
        rec, p = self.con(guia=0.5)                                  # el M2 no cabe en Ø0,5: es de `aguanta`, no de aquí
        self.nada_del_tornillo(rec, p)
        [x] = [x for x in rec["alcance"]["no_cubre"] if "shank" in x and "printed part it threads into" in x]
        self.assertIn("the head is checked (as assembled and during assembly)", x)

    def test_al_girar_van_juntos_y_la_pared_solo_choca_montada(self):
        """Una junta mueve el bloque sobre un suelo: el tornillo que rosca en él va en su mismo grupo; nada que barrer."""
        suelo = {"piezas/suelo.step": C.caja(-10, -10, -5, 10, 10, -1).val()}
        rec, _ = self.con(self.pared(self.PARED), mas=suelo, base="suelo",
                          juntas=[{"id": "giro", "tipo": "giro", "padre": "suelo", "hijo": "bloque", "limites_grados": [-20, 20],
                                   "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}}])
        self.assertEqual(rec["codigo"], "choque_montado", rec["mensaje"])
        self.assertEqual([ch["donde"] for ch in rec["datos"]["choques"]], ["montado"])     # el bloque no entra en ningún paso
        [b] = rec["datos"]["barrido"]
        self.assertEqual((b["mueven"], b["libre_desde_grados"], b["libre_hasta_grados"]), (["bloque", "arriba", "t1"], -20, 20))


if __name__ == "__main__":
    unittest.main()
