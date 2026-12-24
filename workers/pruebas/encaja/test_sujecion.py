"""Que el tornillo sujete lo que dice que une (revisión C3-R, hallazgos 1 a 4 y los mutantes m1, m2 y m6): el eje
pasa por un agujero de cada pieza que atraviesa, la cabeza no se cuela por el agujero y apoya en la primera pieza; el
largo se mide también sin fijación de ficha (con tuerca, el grueso más la tuerca supuesta; en plástico, la punta dentro
de la pieza donde rosca); y la rosca de la ficha se lee entera (nula, ilegible, de paso, varias métricas). Un componente
comprado bajo la cabeza o en medio (encargo 4) no da «sujeta» si su ficha no declara el agujero; y su cabeza se mide
contra él montada, al girar y al montar (revisión 4), y contra la pieza impresa donde rosca, montada y al montar
(encargo 6). Cada recibo, validado contra contracts/."""

from __future__ import annotations

import copy
import functools
import math
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from . import _comun as C


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def textos(x, path: tuple = ()) -> list:
    """The path of every text inside `x`."""
    if isinstance(x, str):
        return [path]
    pairs = x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()
    return [p for k, v in pairs for p in textos(v, (*path, k))]


def placas(diametro: float = C.AGUJERO, grosor_arriba: float = 3) -> dict:
    """Los STEP de dos_piezas con otro agujero o una placa de arriba más gruesa (de z = 3 a 3 + grosor_arriba)."""
    abajo = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], diametro)
    arriba = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, grosor_arriba), [(0, 0)], diametro)
    return {"parts/abajo.step": abajo.val(), "parts/arriba.step": arriba.val()}


def con_tornillo(designacion: str, posicion, rosca_en: str = "nut", grosor_arriba: float = 3, **k) -> tuple:
    c, _ = C.dos_piezas()
    c["connections"] = [C.tornillo("t1", ["arriba", "abajo"], designacion, posicion, rosca_en=rosca_en)]
    return c, placas(grosor_arriba=grosor_arriba, **k)


class NoSujeta(C.ConCarpeta):
    def test_un_tornillo_a_50_mm_de_las_placas_no_sujeta_y_dice_a_cuanto_queda_el_eje(self):
        rec = self.encaja(*con_tornillo("M2x8", (50, 50, 6)))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_clamp"), rec["message"])
        u = una(rec["data"]["connections"], connection="t1")
        self.assertFalse(u["clamped"])
        h = una(u["holes"], part="arriba")
        self.assertFalse(h["inside"])
        self.assertAlmostEqual(h["axis_to_mm"], math.hypot(40, 40), places=3)
        self.assertTrue(rec["message"].startswith("Screw t1 does not hold arriba: it does not go through it: the axis "
                                                  "is 56.56"), rec["message"])

    def test_una_placa_a_10_mm_del_eje_de_un_tornillo_alineado_con_su_fijacion_no_la_sujeta(self):
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        c = C.conjunto([C.pieza("placa", (10, -5, 0))], base="placa",
                       components=[{"id": "bloque", "datasheet": "datasheets/bloque.json",
                                     "placement": {"position_mm": [0, 0, 0]}}],
                       connections=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), fijacion="f1",
                                           rosca_en="metal")],
                       assembly_steps=[{"step": "poner_bloque", "moves": ["bloque"], "direction": [0, 0, 1],
                                 "travel_mm": 20},
                                {"step": "screw", "moves": ["t1"], "direction": [0, 0, -1], "travel_mm": 20}])
        placa = C.caja(10, -5, 0, 20, 5, 3)
        rec = self.encaja(c, {"parts/placa.step": C.a_su_sistema(placa, (10, -5, 0))}, {"datasheets/bloque.json": ficha})
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not hold placa: it does not go through it: the axis is 10 mm "
                                         "away.")

    def test_un_agujero_de_5_con_la_cabeza_supuesta_de_4_deja_colar_la_cabeza(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6), diametro=5.0))
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not hold arriba: the head (Ø4) slips through its hole of Ø5.")
        u = una(rec["data"]["connections"], connection="t1")
        self.assertEqual((u["head"]["diameter_mm"], una(u["holes"], part="arriba")["hole_d_mm"]), (4.0, 5.0))

    def test_una_cabeza_2_mm_por_encima_de_la_placa_no_apoya(self):
        rec = self.encaja(*con_tornillo("M2x10", (0, 0, 8)))
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not hold arriba: the head is 2 mm from it: it does not rest "
                                         "on it.")
        u = una(rec["data"]["connections"], connection="t1")
        self.assertEqual((u["head"]["to_part_mm"], u["clamped"]), (2.0, False))

    def test_la_cabeza_en_el_aire_de_un_m2x8_en_el_plato_falla_por_la_cabeza_y_el_largo_dice_lo_que_mide(self):
        c = C.rodilla("M2x8")
        for u in c["connections"]:
            if u["id"].startswith("tibia_plato"):
                u["position_mm"][2] += 2.0
        rec = self.rodilla(c)
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw tibia_plato_1 does not hold tibia: the head is 2 mm from it: it does "
                                         "not rest on it.")
        largo = una(rec["data"]["connections"], connection="tibia_plato_1")["length"]
        self.assertEqual((largo["goes_through_mm"], largo["goes_in_mm"]), (5.0, 3.0))

    def test_un_tornillo_que_sujeta_lo_dice_con_su_cabeza_apoyada_y_el_agujero_medido(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6)))
        u = una(rec["data"]["connections"], connection="t1")
        self.assertTrue(u["clamped"], rec["message"])
        self.assertIsNone(u["not_clamped"])
        self.assertEqual(u["head"], {"type": "button_head", "diameter_mm": 4.0, "height_mm": 1.6, "part": "arriba",
                                       "to_part_mm": 0.0, "to_part_uncertainty_mm": 0.0})
        for h in u["holes"]:
            self.assertEqual((h["inside"], h["hole_d_mm"], h["axis_to_mm"]), (True, 2.4, None), h)

    def test_la_cabeza_hundida_en_la_placa_es_choque_montado(self):
        # mata el mutante m1: la cabeza (z = 5 a 6,6) dentro de la placa de arriba (z = 3 a 6): π · 2² · 1 − el agujero
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 5)))
        self.assertEqual(rec["code"], "collision_when_assembled", rec["message"])
        ch = una(rec["data"]["collisions"], b="t1")
        self.assertEqual(ch["a"], "arriba")
        self.assertAlmostEqual(ch["volume_mm3"], math.pi * (2 ** 2 - 1.2 ** 2) * 1, places=3)


class LargoSinFijacion(C.ConCarpeta):
    def test_un_m2x6_con_tuerca_en_6_mm_de_placas_no_deja_sitio_a_la_tuerca(self):
        rec = self.encaja(*con_tornillo("M2x6", (0, 0, 6)))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_go_in"), rec["message"])
        self.assertEqual(rec["message"], "Screw t1 (M2x6) does not fit: it goes through 6 mm and with the assumed nut "
                                         "(1.6 mm) it needs 7.6 mm.")
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertEqual({k: largo[k] for k in ("length_mm", "threads_into", "goes_through_mm", "nut_height_mm",
                                                 "needed_mm", "goes_in")},
                         {"length_mm": 6.0, "threads_into": "nut", "goes_through_mm": 6.0, "nut_height_mm": 1.6,
                          "needed_mm": 7.6, "goes_in": False})
        self.assertIn("the nut: neither its place nor the room for the wrench", rec["scope"]["does_not_cover"])

    def test_un_m2x3_con_tuerca_mas_corto_que_las_placas_tampoco_cabe(self):
        rec = self.encaja(*con_tornillo("M2x3", (0, 0, 6)))
        self.assertEqual(rec["code"], "screw_does_not_go_in", rec["message"])
        self.assertIn("it needs 7.6 mm", rec["message"])

    def test_un_m2x8_con_tuerca_en_6_mm_de_placas_cabe(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6)))
        self.assertEqual(rec["code"], "fits", rec["message"])
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertEqual((largo["goes_through_mm"], largo["needed_mm"], largo["goes_in"]), (6.0, 7.6, True))

    def test_un_m2x4_en_plastico_que_no_llega_a_la_pieza_donde_rosca_no_cabe(self):
        rec = self.encaja(*con_tornillo("M2x4", (0, 0, 13), rosca_en="plastic", grosor_arriba=10))
        self.assertEqual(rec["code"], "screw_does_not_go_in", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 (M2x4) does not fit: it does not reach abajo: it is 6 mm short.")
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertEqual((largo["part"], largo["goes_through_mm"], largo["grip_mm"]), ("abajo", 10.0, -6.0))

    def test_un_m2x5_en_plastico_que_acaba_dentro_de_la_pieza_donde_rosca_cabe_con_2_mm_de_agarre(self):
        rec = self.encaja(*con_tornillo("M2x5", (0, 0, 6), rosca_en="plastic"))
        self.assertEqual(rec["code"], "fits", rec["message"])
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertEqual((largo["goes_through_mm"], largo["grip_mm"], largo["goes_in"]), (3.0, 2.0, True))

    def test_un_m2x8_en_plastico_que_asoma_2_mm_por_debajo_de_la_pieza_donde_rosca_cabe_y_queda_a_mirar(self):
        # C3-A2: un autorroscante que atraviesa la pieza donde rosca vale (sonda x5); si lo que asoma choca con algo,
        # ya lo dice collision_when_assembled. Hasta C3-A2 era screw_does_not_go_in «la punta sale 2 mm por el otro lado de abajo».
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6), rosca_en="plastic"))
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        [mirar] = rec["data"]["to_review"]
        self.assertEqual((mirar["type"], mirar["connection"], mirar["part"], mirar["sticks_out_mm"]),
                         ("tip_sticks_out", "t1", "abajo", 2.0))
        self.assertEqual(mirar["text"], "screw t1 sticks out 2 mm on the other side of abajo")
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertEqual((largo["goes_through_mm"], largo["grip_mm"], largo["sticks_out_mm"], largo["goes_in"]),
                         (3.0, 3.0, 2.0, True))

    def test_un_m2x5_en_plastico_que_acaba_dentro_no_asoma(self):
        rec = self.encaja(*con_tornillo("M2x5", (0, 0, 6), rosca_en="plastic"))
        self.assertEqual(una(rec["data"]["connections"], connection="t1")["length"]["sticks_out_mm"], 0.0)
        self.assertEqual([x for x in rec["data"]["to_review"] if x["type"] == "tip_sticks_out"], [])

    def test_un_tornillo_que_rosca_en_un_componente_sin_fijacion_deja_el_largo_sin_comprobar(self):
        ficha = C.ficha_bloque()
        c = C.conjunto([C.pieza("placa", (0, 0, 0))], base="placa",
                       components=[{"id": "bloque", "datasheet": "datasheets/bloque.json",
                                     "placement": {"position_mm": [0, 0, 0]}}],
                       connections=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), rosca_en="metal")],
                       assembly_steps=[{"step": "poner_bloque", "moves": ["bloque"], "direction": [0, 0, 1],
                                 "travel_mm": 20},
                                {"step": "screw", "moves": ["t1"], "direction": [0, 0, -1], "travel_mm": 20}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        rec = self.encaja(c, {"parts/placa.step": placa.val()}, {"datasheets/bloque.json": ficha})
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        largo = una(rec["data"]["connections"], connection="t1")["length"]
        self.assertIsNone(largo["goes_in"])
        [mirar] = [x for x in rec["data"]["to_review"] if x["type"] == "length_not_checked"]
        self.assertEqual(mirar["connection"], "t1")
        self.assertEqual(mirar["text"], "the length of screw t1 has not been checked: bloque is a bought component "
                                         "and the connection does not name its fixing: it is not known where it "
                                         "threads in")

    def test_las_dos_placas_del_fixture_llevan_un_tornillo_que_cabe_con_su_tuerca(self):
        c, solidos = C.dos_piezas()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "fits", rec["message"])
        self.assertTrue(rec["data"]["connections"][0]["length"]["goes_in"])


def placa_de_arriba(forma) -> tuple:
    """con_tornillo M2x8 con tuerca en (0, 0, 6) y otra placa de arriba (dibujada en su sistema, z = 0 a 3)."""
    c, solidos = con_tornillo("M2x8", (0, 0, 6))
    solidos["parts/arriba.step"] = forma.val()
    return c, solidos


class RanuraAbierta(C.ConCarpeta):
    """C3-A2 (sonda x3): una ranura abierta por un canto (horquilla en U) con material a los dos lados del eje sujeta
    si es más estrecha que la cabeza, y queda a mirar; sin material a los dos lados sigue sin sujetar."""

    def test_el_tornillo_en_el_fondo_de_una_u_de_2_4_sujeta_y_queda_a_mirar_que_puede_salirse_de_lado(self):
        u = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(0, -1.2, -1, 11, 1.2, 4)).cut(C.cilindro(0, 0, -1, 4, 1.2))
        rec = self.encaja(*placa_de_arriba(u))
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        fila = una(rec["data"]["connections"], connection="t1")
        self.assertTrue(fila["clamped"])
        h = una(fila["holes"], part="arriba")
        self.assertEqual((h["inside"], h["open"], h["width_mm"], h["hole_d_mm"]), (True, True, 2.4, None))
        self.assertEqual(una(fila["holes"], part="abajo")["open"], False)
        [mirar] = rec["data"]["to_review"]
        self.assertEqual((mirar["type"], mirar["connection"], mirar["part"], mirar["width_mm"]),
                         ("open_hole", "t1", "arriba", 2.4))
        self.assertEqual(mirar["text"], "screw t1 goes through an open slot of arriba (2.4 mm wide): it may come out "
                                         "sideways")

    def test_una_u_de_5_mm_deja_colar_la_cabeza_de_4(self):
        u = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(0, -2.5, -1, 11, 2.5, 4)).cut(C.cilindro(0, 0, -1, 4, 2.5))
        rec = self.encaja(*placa_de_arriba(u))
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not hold arriba: the head (Ø4) slips through its open slot of "
                                         "5 mm.")

    def test_un_tornillo_junto_a_un_canto_recto_no_sujeta(self):
        # las dos placas acaban en x = 10 y el eje va en x = 11,5: material solo a un lado
        c, solidos = con_tornillo("M2x8", (11.5, 0, 6))
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not hold arriba: it does not go through it: the axis is 1.5 "
                                         "mm away.")
        h = una(una(rec["data"]["connections"], connection="t1")["holes"], part="arriba")
        self.assertEqual((h["inside"], h["open"]), (False, None))

    def test_una_ranura_cerrada_y_un_cajeado_pasan_limpios(self):
        cerrada = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(-3, -1.2, -1, 3, 1.2, 4)) \
            .cut(C.cilindro(-3, 0, -1, 4, 1.2)).cut(C.cilindro(3, 0, -1, 4, 1.2))
        rec = self.encaja(*placa_de_arriba(cerrada), nombre="closed")
        self.assertEqual((rec["code"], rec["data"]["to_review"]), ("fits", []), rec["message"])
        h = una(una(rec["data"]["connections"], connection="t1")["holes"], part="arriba")
        self.assertEqual((h["open"], h["width_mm"], h["hole_d_mm"]), (False, None, 2.4))
        # placa de arriba de 5 mm (z = 3 a 8) con agujero de Ø2,4 y cajeado de Ø4,6 de z = 6 a 8: cabeza en z = 6
        cajeada = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 5), [(0, 0)], C.AGUJERO).cut(C.cilindro(0, 0, 3, 6, 2.3))
        c, solidos = placa_de_arriba(cajeada)
        rec = self.encaja(c, solidos, nombre="cajeado")
        self.assertEqual((rec["code"], rec["data"]["to_review"]), ("fits", []), rec["message"])


    def test_no_cubre_dice_que_los_agujeros_se_miran_con_16_rayos_y_que_el_agujero_guia_es_de_aguanta(self):
        rec = self.encaja(*C.dos_piezas())
        no_cubre = rec["scope"]["does_not_cover"]
        self.assertTrue(any("16 directions" in x and "curved slots" in x for x in no_cubre), no_cubre)
        [guia] = [x for x in no_cubre if "pilot hole" in x]
        self.assertIn("threads into plastic", guia)
        self.assertIn("`holds`", guia)

class Cabeza(C.ConCarpeta):
    def con_cabeza(self, cabeza, **k) -> dict:
        c, solidos = C.dos_piezas()
        if cabeza is None:
            del c["connections"][0]["screw"]["head"]
        else:
            c["connections"][0]["screw"]["head"] = cabeza
        return self.encaja(c, solidos, nombre=f"t{len(list(self.t.iterdir()))}", **k)

    def test_una_cabeza_cilindrica_mide_2_d_por_1_d_y_sin_decir_es_alomada(self):
        rec = self.con_cabeza("socket_head")
        self.assertEqual(rec["code"], "fits", rec["message"])
        cab = rec["data"]["connections"][0]["head"]
        self.assertEqual((cab["type"], cab["diameter_mm"], cab["height_mm"]), ("socket_head", 4.0, 2.0))
        cab = self.con_cabeza(None)["data"]["connections"][0]["head"]
        self.assertEqual((cab["type"], cab["diameter_mm"], cab["height_mm"]), ("button_head", 4.0, 1.6))

    def test_una_cabeza_avellanada_no_se_modela_y_queda_a_mirar(self):
        rec = self.con_cabeza("countersunk")
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        [mirar] = rec["data"]["to_review"]
        self.assertEqual((mirar["type"], mirar["connection"]), ("head_not_modelled", "t1"))
        cab = rec["data"]["connections"][0]["head"]
        self.assertEqual((cab["type"], cab["diameter_mm"], cab["to_part_mm"]), ("countersunk", None, None))
        self.assertTrue(any("countersunk" in x for x in rec["scope"]["does_not_cover"]))

    def test_otra_cabeza_no_vale_y_dice_las_tres_que_valen(self):
        rec = self.con_cabeza("allen", validar=False)
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("socket_head, button_head, countersunk", rec["message"])
        self.assertNotEqual([], C.errores_de_esquema(C.dos_piezas()[0] | {"connections": [
            {**C.dos_piezas()[0]["connections"][0], "screw": {"designation": "M2x8", "head": "allen",
                                                             "threads_into": "nut"}}]}, C.ESQUEMA_CONJUNTO))

    def test_no_cubre_dice_lo_fino_entre_dos_tramos_y_que_el_montaje_va_con_las_juntas_a_cero(self):
        rec = self.con_cabeza("button_head")
        no_cubre = " | ".join(rec["scope"]["does_not_cover"])
        self.assertIn("thinner than the assembly stretch", no_cubre)
        self.assertIn("joints at 0°", no_cubre)



def placa_comprada(*cajas, fijaciones=()) -> dict:
    """La ficha de una placa de 20 × 20 × 2 (z = 0 a 2) y, además, las cajas dadas: (min, max[, parte])."""
    f = C.ficha_bloque((-10, -10, 0), (10, 10, 2), fijaciones)
    f["shapes"] += [{**f["shapes"][0], "min": list(a), "max": list(b), "component_part": (*parte, "body")[0]}
                    for a, b, *parte in cajas]
    return f


def con_componente(z_cabeza: float = 8, designacion: str = "M2x6", *, posicion=(0, 0), cabeza: str = "button_head",
                   tapa: bool = False, ficha: dict | None = None, eje=(0, 0, -1)) -> tuple:
    """(conjunto, sólidos, fichas): un bloque impreso de 20 × 20 × 6 con un agujero guía de Ø1,6 y, encima, una placa
    comprada de 20 × 20 × 2 (z = 6 a 8, todo «medido») que aprieta un tornillo; con `tapa`, otra pieza impresa de 3 mm
    encima de la placa, que queda en medio."""
    x, y = posicion
    piezas = [C.pieza("bloque")]
    solidos = {"parts/bloque.step": C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 6), [(0, 0)], 1.6).val()}
    une, montaje = ["placa", "bloque"], [{"step": "poner_placa", "moves": ["placa"]}]
    if tapa:
        piezas.append(C.pieza("tapa", (0, 0, 8)))
        solidos["parts/tapa.step"] = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO).val()
        une, montaje = ["tapa", *une], [*montaje, {"step": "poner_tapa", "moves": ["tapa"]}]
    t = C.tornillo("t1", une, designacion, (x, y, z_cabeza), eje, rosca_en="plastic")
    t["screw"]["head"] = cabeza
    c = C.conjunto(piezas, base="bloque", connections=[t],
                   components=[{"id": "placa", "datasheet": "datasheets/placa.json", "placement": {"position_mm": [0, 0, 6]}}],
                   assembly_steps=[{"direction": [0, 0, -1], "travel_mm": 20, **p}
                            for p in (*montaje, {"step": "poner_t1", "moves": ["t1"], "direction": list(eje)})])
    return c, solidos, {"datasheets/placa.json": ficha or placa_comprada()}


CONECTOR = ((1.5, -5, 2), (8, 5, 7))               # de la propia placa: 5 mm de alto, a 1,5 mm del eje del tornillo


class SobreUnComponente(C.ConCarpeta):
    """La ficha dibuja macizo un componente comprado: sin el agujero declarado en ella, con uno bajo la cabeza o en medio
    no se puede decir que el tornillo sujeta. Lo que sí se mide contra esas formas, se mide."""

    def de(self, *args, **k) -> tuple:
        rec = self.encaja(*con_componente(*args, **k))
        return rec, una(rec["data"]["connections"], connection="t1")

    def sin_comprobar(self, rec: dict) -> dict:
        return una(rec["data"]["to_review"], type="hole_not_checked")

    def test_la_cabeza_sobre_una_placa_comprada_queda_a_mirar_y_nunca_dice_que_sujeta(self):
        rec, u = self.de()
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        self.assertIsNone(u["clamped"])
        self.assertEqual(u["head"], {"type": "button_head", "diameter_mm": 4.0, "height_mm": 1.6, "part": "placa",
                                       "to_part_mm": 0.0, "to_part_uncertainty_mm": 0.0})
        self.assertEqual(u["not_clamped"]["part"], "placa")
        self.assertIn("solid", u["not_clamped"]["reason"])
        self.assertEqual(u["gap_mm"], 0.0)
        x = self.sin_comprobar(rec)
        self.assertEqual((x["connection"], x["component"], x["inserted_mm"], x["overlaps_mm"]), ("t1", "placa", 0.0, 0.0))
        self.assertEqual(x["text"], "it has not been checked that screw t1 holds placa: its datasheet does not "
                                     "declare the hole it goes through and its shapes are solid; the head rests on "
                                     "the component's shapes. To review on the component: that the M2 passes and that "
                                     "the head (Ø4 mm) does not slip through. The warning goes away by declaring that "
                                     "hole in its datasheet, with its measured diameter (a fixing with a thread of "
                                     "type `through`)")
        # What it asks for is something the datasheet admits.
        thread = C.ESQUEMA_FICHA["$defs"]["mounting_hole"]["properties"]["thread"]["properties"]["type"]
        self.assertIn(x["text"].split("type `")[1].split("`")[0], thread["enum"])
        self.assertEqual([a["type"] for a in rec["data"]["to_review"]], ["hole_not_checked"])

    def test_la_cabeza_2_mm_por_encima_de_la_placa_comprada_no_apoya(self):
        rec, u = self.de(10, "M2x8")
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_clamp"), rec["message"])
        self.assertIs(u["clamped"], False)
        self.assertEqual(u["head"]["to_part_mm"], 2.0)
        self.assertEqual(u["not_clamped"], {"part": "placa", "reason": "the head is 2 mm from the shapes of its "
                                                                      "datasheet: it does not rest on them"})

    def test_la_cabeza_en_el_aire_no_apoya_aunque_tenga_al_lado_algo_del_componente(self):
        for nombre, conector, toca in (("lo_toca", ((2, -10, 2), (10, 10, 8)), 0.0), ("lo_pisa", CONECTOR, 0.0)):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(10, "M2x8", ficha=placa_comprada(conector)), nombre=nombre)
                u = una(rec["data"]["connections"], connection="t1")
                self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
                self.assertEqual(u["head"]["to_part_mm"], toca)        # el conector, no la placa de debajo
                self.assertEqual(u["not_clamped"]["reason"], "the head is 2 mm from the shapes of its datasheet: it "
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
                u = una(rec["data"]["connections"], connection="t1")
                self.assertIs(u["clamped"], sujeta, rec["message"])
                self.assertIn(dice, u["not_clamped"]["reason"])
                if sujeta is None:
                    self.assertEqual(self.sin_comprobar(rec)["inserted_mm"], metida)

    def test_la_cabeza_apoyada_con_otra_parte_encima_dice_que_apoya_y_cuanto_la_pisa(self):
        rec, u = self.de(8, ficha=placa_comprada(((-10, -10, 3), (10, 10, 9)), ((8, 8, 2), (10, 10, 3))))
        self.assertEqual((rec["verdict"], u["clamped"]), ("to_review", None), rec["message"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["inserted_mm"], x["overlaps_mm"]), (0.0, 0.6))
        self.assertIn("the head rests on the component's shapes, but another part of it cuts 0.6 mm into it", x["text"])

    def test_la_cabeza_apoyada_con_un_conector_en_su_sitio_dice_cuanto_sube(self):
        rec, u = self.de(ficha=placa_comprada(CONECTOR))
        self.assertEqual((rec["verdict"], u["clamped"]), ("to_review", None), rec["message"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["inserted_mm"], x["overlaps_mm"]), (5.0, 0.0))
        self.assertIn("the head rests on the component's shapes, but another part of it takes up its place: it rises "
                      "5 mm above its face", x["text"])

    def test_un_conector_del_componente_de_en_medio_en_el_sitio_de_la_cabeza_se_dice(self):
        c, solidos, fichas = con_componente(8.5, "M2x8", ficha=placa_comprada(CONECTOR))
        c["parts"].append(C.pieza("arandela", (0, 0, 8)))
        solidos["parts/arandela.step"] = C.con_agujeros(C.cilindro(0, 0, 0, 0.5, 1.4), [(0, 0)], 2.2).val()
        c["connections"][0]["joins"] = ["arandela", "placa", "bloque"]
        c["assembly_steps"].insert(1, {**c["assembly_steps"][0], "step": "poner_arandela", "moves": ["arandela"]})
        rec = self.encaja(c, solidos, fichas)
        self.assertIsNone(una(rec["data"]["connections"], connection="t1")["clamped"])
        x = self.sin_comprobar(rec)
        self.assertEqual((x["component"], x["inserted_mm"]), ("placa", 4.5))
        self.assertIn("a part of it takes up the place of the head: it rises 4.5 mm above its face", x["text"])
        self.assertIn("that the head (Ø4 mm) has room", x["text"])

    def test_con_la_placa_entera_por_encima_de_la_cara_de_la_cabeza_no_sujeta(self):
        rec, u = self.de(6, "M2x6")
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(u["not_clamped"], {"part": "placa", "reason": "nothing of it is left under the head: the "
                                                                      "shapes of its datasheet end above the face of "
                                                                      "the head"})

    def test_la_cabeza_metida_1_mm_en_la_placa_maciza_dice_cuanto(self):
        rec, u = self.de(7, "M2x6")
        self.assertEqual(rec["verdict"], "to_review", rec["message"])
        self.assertIsNone(u["clamped"])
        x = self.sin_comprobar(rec)
        self.assertEqual(x["inserted_mm"], 1.0)
        self.assertIn("the head is 1 mm inside the component's shapes: either there is a recess there that the "
                      "datasheet does not draw, or it collides", x["text"])

    def test_la_cabeza_metida_5_mm_dice_5_y_no_su_altura(self):
        rec, u = self.de(11, "M2x8", ficha=C.ficha_bloque((-10, -10, 0), (10, 10, 10)))
        x = self.sin_comprobar(rec)
        self.assertEqual((u["clamped"], x["inserted_mm"], x["overlaps_mm"]), (None, 5.0, 0.0))
        self.assertIn("the head is 5 mm inside the component's shapes", x["text"])

    def test_sin_nada_del_componente_bajo_la_cabeza_no_sujeta(self):
        rec, u = self.de(posicion=(13, 0))
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(u["not_clamped"], {"part": "placa", "reason": "the axis does not go through the shapes of its "
                                                                      "datasheet: it is 3 mm from them"})

    def test_con_el_eje_fuera_de_la_placa_no_sujeta_aunque_la_cabeza_pise_su_canto(self):
        for x, lejos in ((11, "1"), (11.95, "1.95")):
            with self.subTest(x=x):
                rec = self.encaja(*con_componente(posicion=(x, 0)), nombre=f"x{x}")
                u = una(rec["data"]["connections"], connection="t1")
                self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
                self.assertEqual(u["not_clamped"]["reason"], "the axis does not go through the shapes of its datasheet: "
                                                           f"it is {lejos} mm from them")

    def test_un_tornillo_torcido_que_solo_toca_con_el_borde_de_la_cabeza_no_dice_que_apoya(self):
        a = math.radians(30)
        rec, u = self.de(8 + 2 * math.sin(a), eje=(math.sin(a), 0, -math.cos(a)))
        self.assertIsNone(u["clamped"], rec["message"])
        self.assertIn("the head only touches the component's shapes with its edge: next to the axis they are 0.58 mm "
                      "away",
                      self.sin_comprobar(rec)["text"])
        self.assertNotIn("rests", self.sin_comprobar(rec)["text"])
        self.assertNotIn("The warning goes away", self.sin_comprobar(rec)["text"])          # con el agujero no basta

    def test_el_eje_por_un_hueco_que_dibuja_la_ficha_no_es_que_no_pase(self):
        marco = [((-10, -10, 0), (-1.2, 10, 2)), ((1.2, -10, 0), (10, 10, 2)), ((-10, -10, 0), (10, -1.2, 2)),
                 ((-10, 1.2, 0), (10, 10, 2))]
        ficha = placa_comprada(*marco)
        ficha["shapes"] = ficha["shapes"][1:]                        # la placa, hecha de cuatro cajas alrededor del hueco
        rec, u = self.de(ficha=ficha)
        self.assertEqual((rec["verdict"], u["clamped"]), ("to_review", None), rec["message"])
        self.assertIn("its datasheet does not declare the hole it goes through (its shapes leave a gap of 2.4 mm "
                      "there); the head rests on the component's shapes", self.sin_comprobar(rec)["text"])
        rec = self.encaja(*con_componente(7, ficha=ficha), nombre="metida")
        self.assertIn("(its shapes leave a gap of 2.4 mm there); the head is 1 mm inside the component's shapes",
                      self.sin_comprobar(rec)["text"])

    def test_la_cabeza_sobre_la_segunda_parte_de_un_componente_se_mide_contra_esa(self):
        ficha = placa_comprada(((-5, -5, 0), (5, 5, 2), "output"))
        ficha["shapes"][0]["min"] = [6, -10, 0]                      # el cuerpo queda a 6 mm del eje
        rec, u = self.de(ficha=ficha)
        self.assertEqual((rec["verdict"], u["clamped"], u["head"]["to_part_mm"]), ("to_review", None, 0.0),
                         rec["message"])
        self.assertIn("the head rests on the component's shapes", self.sin_comprobar(rec)["text"])

    def test_una_cabeza_avellanada_sobre_un_componente_queda_a_mirar_con_lo_medido(self):
        """Dónde cae «bajo la cabeza» en una avellanada no lo dice el esquema: nada de eso es un «falla»."""
        for nombre, args, ficha, dice in (
                ("en_su_cara", (8,), None, "the component's shapes start at the point under the head"),
                ("enrasada", (6,), C.ficha_bloque((-10, -10, 0), (10, 10, 1)), "the component's shapes end at the "
                                                                               "point under the head or above it"),
                ("en_el_aire", (11, "M2x10"), None, "the component's shapes start 3 mm beyond the point under the "
                                                    "head")):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(*args, cabeza="countersunk", ficha=ficha), nombre=nombre)
                u = una(rec["data"]["connections"], connection="t1")
                self.assertEqual((rec["verdict"], u["clamped"]), ("to_review", None), rec["message"])
                self.assertEqual(sorted(a["type"] for a in rec["data"]["to_review"]),
                                 ["head_not_modelled", "hole_not_checked"])
                x = self.sin_comprobar(rec)
                self.assertEqual((x["inserted_mm"], x["overlaps_mm"]), (None, None))
                self.assertIn(dice, x["text"])
                self.assertNotIn("the head rests", x["text"])
                self.assertIn("To review on the component: that the M2 passes and that the head seats. With that hole "
                              "declared in its datasheet", x["text"])
                self.assertIn("only the question of the head would be left", x["text"])

    def test_una_avellanada_con_el_eje_fuera_del_componente_no_sujeta(self):
        rec, u = self.de(posicion=(13, 0), cabeza="countersunk")
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertIn("the axis does not go through the shapes of its datasheet: it is 3 mm from", u["not_clamped"]["reason"])

    def test_un_componente_en_medio_tampoco_dice_que_sujeta(self):
        rec, u = self.de(11, "M2x10", tapa=True)
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        self.assertIsNone(u["clamped"])
        self.assertEqual(u["head"]["to_part_mm"], 0.0)          # la cabeza apoya en la tapa impresa
        x = self.sin_comprobar(rec)
        self.assertEqual((x["component"], x["inserted_mm"], x["overlaps_mm"]), ("placa", 0.0, 0.0))
        self.assertNotIn("head", x["text"])

    def test_si_una_pieza_impresa_falla_el_motivo_es_el_suyo(self):
        c, solidos, fichas = con_componente(11, "M2x10", tapa=True)
        solidos["parts/tapa.step"] = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], 5).val()
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        u = una(rec["data"]["connections"], connection="t1")
        self.assertEqual((u["clamped"], u["not_clamped"]["part"]), (False, "tapa"))
        self.assertEqual(self.sin_comprobar(rec)["component"], "placa")        # y lo de la placa se dice igual

    def test_dos_componentes_seguidos_quedan_a_mirar_los_dos(self):
        c, solidos, fichas = con_componente(10, "M2x8")
        c["components"].append({**c["components"][0], "id": "separador", "placement": {"position_mm": [0, 0, 8]}})
        c["connections"][0]["joins"] = ["separador", "placa", "bloque"]
        c["assembly_steps"].insert(1, {**c["assembly_steps"][0], "step": "poner_separador", "moves": ["separador"]})
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual(rec["verdict"], "to_review", rec["message"])
        self.assertEqual([(a["component"], a["inserted_mm"]) for a in rec["data"]["to_review"]],
                         [("separador", 0.0), ("placa", 0.0)])
        self.assertEqual(una(rec["data"]["connections"], connection="t1")["not_clamped"]["part"], "separador")

    def test_un_tornillo_que_no_llega_al_componente_de_en_medio_no_lo_sujeta(self):
        rec, u = self.de(11, "M2x2", tapa=True)
        self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
        self.assertEqual(u["not_clamped"], {"part": "placa", "reason": "it does not reach the shapes of its datasheet: "
                                                                      "it is 1 mm short"})

    def test_un_tornillo_al_que_le_faltan_dos_decimas_tampoco_llega(self):
        for nombre, ficha, dice in (("a_0_2", C.ficha_bloque((-10, -10, 0), (10, 10, 1.8)),
                                     "it does not reach the shapes of its datasheet: it is 0.2 mm short"),
                                    ("a_ras", None, "it does not go into the shapes of its datasheet: the tip stays "
                                                    "at their face")):
            with self.subTest(nombre):
                rec = self.encaja(*con_componente(11, "M2x3", tapa=True, ficha=ficha), nombre=nombre)
                self.assertEqual(rec["code"], "screw_does_not_clamp", rec["message"])
                self.assertEqual(una(rec["data"]["connections"], connection="t1")["not_clamped"], {"part": "placa", "reason": dice})

    def test_un_asiento_dudoso_en_una_malla_no_tapa_lo_que_falla_en_un_componente_ni_al_reves(self):
        for nombre, designacion, sujeta, culpable in (("fails", "M2x2", False, "placa"), ("to_review", "M2x10", None, "tapa")):
            with self.subTest(nombre):
                c, solidos, fichas = con_componente(11.05, designacion, tapa=True)       # a 0,05 ± 0,01 mm de la tapa
                next(p for p in c["parts"] if p["id"] == "tapa")["solid"] = "parts/tapa.stl"
                solidos["parts/tapa.stl"] = solidos.pop("parts/tapa.step")
                rec = self.encaja(c, solidos, fichas, nombre=nombre)
                u = una(rec["data"]["connections"], connection="t1")
                self.assertEqual((u["clamped"], u["not_clamped"]["part"]), (sujeta, culpable), rec["message"])
                tipos = {a["type"] for a in rec["data"]["to_review"]} & {"hole_not_checked", "seating_undecided"}
                self.assertEqual(tipos, {"hole_not_checked", "seating_undecided"} if sujeta is None else set())

    def test_un_componente_al_final_sin_fijacion_no_dice_que_sujeta_y_no_repite_el_aviso(self):
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        c = C.conjunto([C.pieza("placa")], base="placa",
                       components=[{"id": "bloque", "datasheet": "datasheets/bloque.json",
                                     "placement": {"position_mm": [0, 0, 0]}}],
                       connections=[C.tornillo("t1", ["placa", "bloque"], "M2x6", (0, 0, 3), rosca_en="metal")])
        rec = self.encaja(c, {"parts/placa.step": placa.val()}, {"datasheets/bloque.json": C.ficha_bloque()})
        u = una(rec["data"]["connections"], connection="t1")
        self.assertIsNone(u["clamped"])
        self.assertEqual(u["not_clamped"], {"part": "bloque", "reason": u["length"]["not_measured"]})
        self.assertEqual([a["type"] for a in rec["data"]["to_review"]], ["length_not_checked"])

    def test_con_una_pieza_en_stl_debajo_tampoco_dice_que_sujeta(self):
        c, solidos, fichas = con_componente()
        c["parts"][0]["solid"] = "parts/bloque.stl"
        rec = self.encaja(c, {"parts/bloque.stl": solidos["parts/bloque.step"]}, fichas)
        u = una(rec["data"]["connections"], connection="t1")
        self.assertIsNone(u["clamped"])
        self.assertEqual(self.sin_comprobar(rec)["component"], "placa")
        self.assertEqual([a for a in rec["data"]["to_review"] if a["type"] == "seating_undecided"], [])

    def test_una_fijacion_en_una_parte_que_la_ficha_no_dibuja_deja_el_hueco_sin_medir_y_lo_dice(self):
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "on": "output", "posicion": (0, 0, 0), "profundidad": 4}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
        c = C.conjunto([C.pieza("placa")], base="placa",
                       components=[{"id": "servo", "datasheet": "datasheets/servo.json", "placement": {"position_mm": [0, 0, 0]}}],
                       connections=[C.tornillo("t1", ["placa", "servo"], "M2x6", (0, 0, 3), fijacion="f1", rosca_en="metal")])
        rec = self.encaja(c, {"parts/placa.step": placa.val()}, {"datasheets/servo.json": ficha})
        u = una(rec["data"]["connections"], connection="t1")
        self.assertTrue(u["clamped"])
        self.assertIsNone(u["gap_mm"])
        x = una(rec["data"]["to_review"], type="gap_not_measured")
        self.assertEqual(x["without_material"], ["servo"])
        self.assertEqual(x["text"], "the datasheet of servo does not draw its `output`, which screw t1 threads into, "
                                     "so the gap the screw closes when tightened has not been measured")


class AgujeroDeclarado(C.ConCarpeta):
    """El agujero de paso que la ficha declara (una fijación con rosca de tipo `through`), alineado con el tornillo: se usa
    para decir si el tornillo pasa, si la cabeza se cuela y, con la cabeza apoyada, que sujeta (revisión 4, H2)."""

    PASO = {"id": "esquina_1", "posicion": (0, 0, 2), "profundidad": 2, "type": "through", "diametro": 2.4}

    def de(self, *cajas, nombre: str = "trabajo", z: float = 8, designacion: str = "M2x6", cota: dict | None = None,
           con: dict | None = None, **paso) -> tuple:
        ficha = placa_comprada(*cajas, fijaciones=[{**self.PASO, **paso}])
        if cota is not None:
            ficha["mounting_holes"][0]["thread"]["hole_diameter_mm"] = cota
        rec = self.encaja(*con_componente(z, designacion, ficha=ficha, **(con or {})), nombre=nombre)
        return rec, una(rec["data"]["connections"], connection="t1")

    def test_con_su_agujero_de_paso_declarado_y_la_cabeza_apoyada_sujeta_y_no_queda_nada_a_mirar(self):
        rec, u = self.de()
        self.assertEqual((rec["verdict"], rec["code"], u["clamped"], u["not_clamped"]), ("passes", "fits", True, None),
                         rec["message"])
        self.assertEqual(rec["data"]["to_review"], [])
        self.assertEqual(u["datasheet_holes"], [{"component": "placa", "mounting_hole": "esquina_1", "diameter_mm": 2.4}])

    def test_no_value_outside_a_closed_list_of_the_schemas_ends_in_passes(self):
        """Every field of the datasheet and of the assembly that only admits the values of a list, with one that is not in it:
        whatever is said, never `passes`. Only the status of what `fits` does not
        weigh by its status can say anything: there, `source` or `assumed` do not change its verdict either."""
        zone = {"id": "plug", "type": "connector", "component_part": "body", "purpose": "its cable", "status": "measured",
                "note": "measured with a caliper", "shape": {"type": "box", "min": [8, 8, 2], "max": [9, 9, 3]}}
        c, solids, sheets = con_componente(ficha={**placa_comprada(fijaciones=[self.PASO]), "zones": [zone]})
        files = {"assembly": (c, C.ESQUEMA_CONJUNTO), **{k: (v, C.ESQUEMA_FICHA) for k, v in sheets.items()}}
        self.assertEqual(self.encaja(c, solids, sheets)["verdict"], "passes")
        tried, passed = set(), set()
        for name, (whole, schema) in files.items():
            for path in textos(whole):
                other = copy.deepcopy(whole)
                functools.reduce(lambda o, k: o[k], path[:-1], other)[path[-1]] = "nonsense"
                if not {e.validator for e in Draft202012Validator(schema).iter_errors(other)} & {"enum", "const", "oneOf"}:
                    continue
                field = ".".join(str(k) for k in path if not isinstance(k, int))
                tried.add(field)
                rec = self.encaja(other if name == "assembly" else c, solids,
                                  sheets if name == "assembly" else {**sheets, name: other}, validar=False,
                                  nombre=f"closed{len(list(self.t.iterdir()))}")
                if rec["verdict"] == "passes":
                    passed.add(field)
        self.assertEqual({"mass_g.status", "box_mm.x.status", "box_mm.y.status", "box_mm.z.status",
                          "mounting_holes.thread.designation.status", "mounting_holes.tightening_torque_nm.status"}, passed)
        self.assertLessEqual({"type", "mounting_holes.on", "mounting_holes.thread.type", "mounting_holes.position_mm.status",
                              "shapes.type", "shapes.component_part", "zones.type", "zones.status", "connections.type",
                              "connections.screw.head", "connections.screw.threads_into"}, tried)

    def test_un_agujero_menor_que_el_tornillo_no_lo_deja_pasar_y_uno_como_la_cabeza_la_deja_colar(self):
        for diametro, sujeta, motivo in (
                (1, False, "the M2 does not go through the Ø1 mm hole its datasheet declares (esquina_1)"),
                (1.95, False, "the M2 does not go through the Ø1.95 mm hole its datasheet declares (esquina_1)"),
                (2, True, None), (3.95, True, None),
                (4, False, "the head (Ø4) slips through the Ø4 mm hole its datasheet declares (esquina_1)"),
                (5, False, "the head (Ø4) slips through the Ø5 mm hole its datasheet declares (esquina_1)")):
            with self.subTest(diametro=diametro):
                rec, u = self.de(nombre=f"d{diametro}", diametro=diametro)
                self.assertIs(u["clamped"], sujeta, rec["message"])
                self.assertEqual(u["not_clamped"], motivo and {"part": "placa", "reason": motivo})
                self.assertEqual(rec["code"], "fits" if sujeta else "screw_does_not_clamp")

    def test_solo_cuenta_si_esta_alineado_con_el_tornillo_como_una_fijacion(self):
        for nombre, paso, sujeta, dice in (
                ("a_0_1", {"posicion": (0.1, 0, 2)}, True, None),
                ("a_0_11", {"posicion": (0.11, 0, 2)}, None, "its datasheet does not declare the hole it goes through"),
                ("torcido", {"axis": (0.1, 0, -1)}, None, "its datasheet does not declare the hole it goes through"),
                ("desde_abajo", {"posicion": (0, 0, 0), "axis": (0, 0, 1)}, True, None),
                ("con_rosca", {"type": "metric"}, None, "its datasheet does not declare the hole it goes through"),
                ("justo", {"posicion": (0.1, 0, 2), "diametro": 2.1}, None,
                 "the Ø2.1 mm hole its datasheet declares (esquina_1) is 0.1 mm from the axis: the M2 is left without "
                 "clearance")):
            with self.subTest(nombre):
                rec, u = self.de(nombre=nombre, **paso)
                self.assertIs(u["clamped"], sujeta, rec["message"])
                if dice:
                    self.assertIn(dice, una(rec["data"]["to_review"], type="hole_not_checked")["text"])

    def test_la_cota_del_agujero_sin_medir_cuenta_como_las_demas_de_la_ficha(self):
        rec, u = self.de(cota={"value": 2.4, "status": "source", "source": "hoja"})
        self.assertIs(u["clamped"], True)
        [x] = rec["data"]["to_review"]
        self.assertEqual((x["type"], x["component"], x["data"]),
                         ("datasheet_not_measured", "placa", ["mounting_holes.esquina_1.thread.hole_diameter_mm"]))

    def test_un_agujero_de_paso_sin_su_diametro_queda_a_mirar_y_dice_que_falta(self):
        rec, u = self.de(cota={"value": None, "status": "not_published"})
        self.assertIsNone(u["clamped"], rec["message"])
        self.assertIn("its datasheet declares a clearance hole there (esquina_1) without its diameter",
                      una(rec["data"]["to_review"], type="hole_not_checked")["text"])

    def test_un_agujero_que_no_llega_a_todo_lo_que_atraviesa_el_tornillo_no_basta(self):
        """Dos orejas del mismo componente, una encima de la otra, y solo la de arriba con su agujero declarado."""
        rec, u = self.de(((-10, -10, 4), (10, 10, 5)), ((8, 8, 2), (10, 10, 4)), z=11, designacion="M2x10",
                         posicion=(0, 0, 5), profundidad=1)
        self.assertIsNone(u["clamped"], rec["message"])
        self.assertIn("the hole its datasheet declares (esquina_1) does not cover everything it goes through: between "
                      "3 and 5 mm under the head its shapes are solid", una(rec["data"]["to_review"], type="hole_not_checked")["text"])

    def test_con_el_agujero_declarado_la_cabeza_metida_sigue_a_mirar_y_dice_como_se_quita(self):
        rec, u = self.de(CONECTOR)
        self.assertIsNone(u["clamped"], rec["message"])
        x = una(rec["data"]["to_review"], type="hole_not_checked")
        self.assertEqual(x["inserted_mm"], 5.0)
        self.assertNotIn("does not declare", x["text"])
        self.assertIn("The warning goes away by drawing the place of the head in the shapes of its datasheet", x["text"])

    def test_un_componente_en_medio_con_su_agujero_declarado_sujeta(self):
        for diametro, sujeta in ((2.4, True), (6, True), (1.5, False)):       # la cabeza apoya en la tapa, no se cuela aquí
            with self.subTest(diametro=diametro):
                rec, u = self.de(nombre=f"d{diametro}", z=11, designacion="M2x10", diametro=diametro, con={"tapa": True})
                self.assertIs(u["clamped"], sujeta, rec["message"])

    def test_una_avellanada_con_el_agujero_declarado_queda_a_mirar_por_su_asiento(self):
        rec, u = self.de(con={"cabeza": "countersunk"})
        self.assertIsNone(u["clamped"], rec["message"])
        self.assertEqual(sorted(a["type"] for a in rec["data"]["to_review"]), ["head_not_modelled", "hole_not_checked"])
        self.assertIn("the `countersunk` head is not modeled", una(rec["data"]["to_review"], type="hole_not_checked")["text"])

    def test_con_tuerca_en_una_fijacion_de_paso_menor_que_el_tornillo_no_pasa(self):
        for diametro, sujeta in ((2.4, True), (1.5, False)):
            with self.subTest(diametro=diametro):
                placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], C.AGUJERO)
                c = C.conjunto([C.pieza("tapa")], base="tapa",
                               components=[{"id": "placa", "datasheet": "datasheets/placa.json",
                                             "placement": {"position_mm": [0, 0, -2]}}],
                               connections=[C.tornillo("t1", ["tapa", "placa"], "M2x8", (0, 0, 3), fijacion="esquina_1")])
                ficha = placa_comprada(fijaciones=[{**self.PASO, "diametro": diametro, "profundidad": 5}])
                rec = self.encaja(c, {"parts/tapa.step": placa.val()}, {"datasheets/placa.json": ficha}, nombre=f"d{diametro}")
                self.assertIs(una(rec["data"]["connections"], connection="t1")["clamped"], sujeta, rec["message"])


class CabezaContraElComponente(C.ConCarpeta):
    """La cabeza de un tornillo contra el componente que aprieta o atraviesa, al girar y al montar (revisión 4, H1). El
    vástago no: su agujero no lo dibuja la ficha."""

    def servo(self, brazo: str = "output", z_brazo: float = 2.5, *, arandelas: bool = False, limites=(-100, 100),
              hacia_t1: bool = False, al_brazo: str | None = None, nombre: str = "trabajo") -> dict:
        """Un servo comprado atornillado por sus dos orejas (z = 6 a 8) a un bloque, con una barra que gira a la altura
        de las cabezas (z = 8 a 9,6): dibujada en la `output` de su ficha (hacia +Y o, `hacia_t1`, sobre un tornillo) o,
        si no, en el brazo impreso. Con `al_brazo` (una designación), un tornillo por el eje une el brazo a la salida."""
        h = 0.5 if arandelas else 0
        barra = ((-2, -2, z_brazo + h), (16, 2, z_brazo + 2 + h) if hacia_t1 else (2, 16, z_brazo + 2 + h))
        cubo = [{"id": "cubo", "on": "output", "posicion": (0, 0, 6), "profundidad": 6}] if al_brazo else []
        ficha = {**C.ficha_bloque((-16, -6, 0), (16, 6, 2), cubo), "type": "actuator", "actuator": C.FICHA_XL330["actuator"],
                 "sources": C.FICHA_XL330["sources"]}
        dato = ficha["mass_g"]
        ficha["actuator"] = {**ficha["actuator"], "axis": {"point_mm": {**dato, "value": [0, 0, 0]}, "direction": [0, 0, 1]}}
        formas = [((-2, -2, 2.1), (2, 2, 6))] + ([barra] if brazo == "output" else [])
        ficha["shapes"] += [{**ficha["shapes"][0], "component_part": "output", "min": list(a), "max": list(b)} for a, b in formas]
        pieza = C.caja(-2, 16, 0, 2, 30, 3) if brazo == "output" else C.caja(-2, 2.2, 0, 2, 30, 2)
        if al_brazo:
            pieza = C.con_agujeros(C.caja(-3, -3, 0, 3, 30, 2), [(0, 0)], C.AGUJERO)
        solidos = {"parts/bloque.step": C.con_agujeros(C.caja(-20, -20, 0, 20, 20, 6), [(-12, 0), (12, 0)], 1.6).val(),
                   "parts/brazo.step": pieza.val()}
        piezas = [C.pieza("bloque"), C.pieza("brazo", (0, 0, 6 + z_brazo + h))]
        une = ["servo", "bloque"]
        if arandelas:
            solidos["parts/arandela.step"] = C.con_agujeros(C.cilindro(0, 0, 0, 0.5, 2), [(0, 0)], 2.2).val()
            piezas += [C.pieza(f"a{i}", (x, 0, 8), "parts/arandela.step") for i, x in enumerate((-12, 12))]
        def baja(paso, *mueve):
            return {"step": paso, "moves": list(mueve), "direction": [0, 0, -1], "travel_mm": 30}
        c = C.conjunto(piezas, base="bloque",
                       assembly_steps=[baja("poner_servo", "servo"), *(baja(f"poner_{p['id']}", p["id"]) for p in piezas[2:]),
                                baja("atornillar", "t0", "t1"), baja("poner_brazo", "brazo")],
                       components=[{"id": "servo", "datasheet": "datasheets/servo.json", "placement": {"position_mm": [0, 0, 6]}}],
                       connections=[C.tornillo(f"t{i}", [f"a{i}", *une] if arandelas else une, "M2x8" if arandelas else "M2x6",
                                           (x, 0, 8 + h), rosca_en="plastic") for i, x in enumerate((-12, 12))],
                       joints=[{"id": "giro", "type": "revolute", "parent": "bloque", "child": "brazo", "actuator": "servo",
                                "axis": {"point_mm": [0, 0, 6], "direction": [0, 0, 1]}, "limits_deg": list(limites)}])
        if al_brazo:
            c["connections"].append(C.tornillo("t2", ["brazo", "servo"], al_brazo, (0, 0, 8 + z_brazo + h), fijacion="cubo",
                                           rosca_en="plastic"))
            c["assembly_steps"].append(baja("atornillar_brazo", "t2"))
        return self.encaja(c, solidos, {"datasheets/servo.json": ficha}, nombre=nombre)

    def test_lo_que_gira_del_propio_servo_y_da_en_las_cabezas_que_lo_atornillan_es_choque_al_girar(self):
        libres = {}
        for nombre, k in (("part", {"brazo": "part"}), ("output", {}), ("con_arandelas", {"arandelas": True})):
            with self.subTest(nombre):
                rec = self.servo(nombre=nombre, **k)
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_turning"), rec["message"])
                [b] = rec["data"]["sweep"]
                libres[nombre] = (b["free_from_deg"], b["free_to_deg"])
                self.assertIn(b["first_positive_collision"]["b"], ("t0", "t1"))
        self.assertEqual(libres["part"], (-70.3, 70.3))
        self.assertEqual(libres["output"], libres["part"])                 # la misma barra, el mismo choque
        self.assertEqual(libres["con_arandelas"], libres["part"])

    def test_con_la_barra_por_encima_de_las_cabezas_gira_libre_y_el_aire_justo_queda_a_mirar(self):
        for nombre, z, cerca in (("a_0_1", 3.7, 0.1), ("a_0_5", 4.1, None)):       # las cabezas acaban en z = 3,6
            with self.subTest(nombre):
                rec = self.servo(z_brazo=z, nombre=nombre)
                self.assertEqual(rec["verdict"], "to_review", rec["message"])
                [b] = rec["data"]["sweep"]
                self.assertEqual((b["free_from_deg"], b["free_to_deg"]), (-100, 100))
                justos = [a for a in rec["data"]["to_review"] if a["type"] == "close_pair_without_clearance"]
                self.assertEqual({(a["a"], a["b"], a["distance_mm"]) for a in justos},
                                 {("servo.output", t, 0.1) for t in ("t0", "t1")} if cerca else set())

    def test_montada_bajo_lo_que_gira_del_componente_el_aire_justo_se_dice_sin_angulo_y_dentro_es_choque(self):
        rec = self.servo(z_brazo=3.7, hacia_t1=True, nombre="a_0_1")
        [x] = [a for a in rec["data"]["to_review"] if a["type"] == "close_pair_without_clearance"]
        self.assertEqual((x["a"], x["b"], x["distance_mm"], x["joint"]), ("servo.output", "t1", 0.1, None), x["text"])
        rec = self.servo(hacia_t1=True, nombre="inside")
        self.assertEqual(rec["code"], "collision_when_turning", rec["message"])
        self.assertEqual([a["b"] for a in rec["data"]["to_review"] if a["type"] == "close_pair_without_clearance"], [])

    def test_el_vastago_por_dentro_de_su_componente_no_es_choque_y_no_cubre_lo_dice(self):
        rec = self.servo(z_brazo=4.1)
        self.assertEqual(rec["data"]["collisions"], [])
        self.assertTrue(any("shank" in x and "component it clamps or goes through" in x
                            for x in rec["scope"]["does_not_cover"]), rec["scope"]["does_not_cover"])

    def test_un_tornillo_que_gira_con_la_salida_y_cuya_punta_entra_en_el_cuerpo_del_servo_no_se_mira(self):
        """Del brazo (z = 12 a 14) a la salida (8,1 a 12) con un M2x8: la punta, 2 mm dentro del cuerpo (6 a 8), quieto."""
        rec = self.servo("part", 6, al_brazo="M2x8")
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        [b] = rec["data"]["sweep"]
        self.assertEqual((b["free_from_deg"], b["free_to_deg"]), (-100, 100))

    def montaje(self, *args, nombre: str = "trabajo", **k) -> tuple:
        rec = self.encaja(*con_componente(*args, **k), nombre=nombre)
        return rec, una(rec["data"]["assembly_steps"], step="poner_t1")

    def test_una_pantalla_del_componente_encima_del_tornillo_no_lo_deja_entrar(self):
        rec, p = self.montaje(ficha=placa_comprada(((-10, -10, 8), (10, 10, 12)), ((8, 8, 2), (10, 10, 8))))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "cannot_be_assembled"), rec["message"])
        self.assertIs(p["free"], False)
        [ch] = p["collisions"]
        self.assertEqual((ch["a"], ch["b"], ch["mm"]), ("t1", "placa.body", 4.5))      # la cabeza acaba en 3,6

    def test_si_la_cabeza_ya_esta_metida_montada_el_paso_queda_sin_decidir_y_no_choca(self):
        rec, p = self.montaje(7)
        self.assertEqual(rec["verdict"], "to_review", rec["message"])
        self.assertIsNone(p["free"])
        self.assertEqual(p["collisions"], [])
        self.assertIn("it is not known either whether it goes in that far", una(rec["data"]["to_review"], type="hole_not_checked")["text"])

    def test_metida_montada_pero_con_una_pantalla_mas_arriba_si_choca(self):
        rec, p = self.montaje(7, ficha=placa_comprada(((-10, -10, 8), (10, 10, 12)), ((8, 8, 2), (10, 10, 8))))
        self.assertEqual(rec["code"], "cannot_be_assembled", rec["message"])
        self.assertIs(p["free"], False)

    def test_un_pozo_que_la_ficha_dibuja_deja_entrar_la_cabeza(self):
        """La cabeza (Ø4) al fondo de un pozo de 5 × 5 y 8 mm de hondo hecho con las formas de la ficha."""
        paredes = [((-10, -10, 2), (-2.5, 10, 10)), ((2.5, -10, 2), (10, 10, 10)), ((-10, -10, 2), (10, -2.5, 10)),
                   ((-10, 2.5, 2), (10, 10, 10))]
        rec, p = self.montaje(ficha=placa_comprada(*paredes))
        self.assertIs(p["free"], True, rec["message"])
        x = una(rec["data"]["to_review"], type="hole_not_checked")
        self.assertEqual((x["inserted_mm"], x["overlaps_mm"]), (0.0, 0.0))


class CabezaContraLaPiezaDondeRosca(C.ConCarpeta):
    """La cabeza de un tornillo contra la pieza impresa en la que rosca (la última de `une`, sin tuerca), montada y al
    montar: el STEP es su forma de verdad, así que falla como contra cualquier otra. El vástago no: rosca en ella."""

    PARED = 1.5                    # mm del eje a la pared de la pieza: 0,5 mm dentro de la cabeza (Ø4)
    AREA = 4 * math.acos(PARED / 2) - PARED * math.sqrt(4 - PARED ** 2)     # lo que la pared corta del disco de Ø4

    def con(self, sobre=None, *, quita=None, arriba=None, z: float = 8, designacion: str = "M2x6", guia: float = 1.6,
            cabeza: str = "button_head", rosca_en: str = "plastic", recorrido: float = 20, eje=(0, 0, -1), formato="step",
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
        t["screw"]["head"] = cabeza
        solidos = {f"parts/bloque.{formato}": bloque.val(), "parts/arriba.step": arriba.val(), **(mas or {})}
        c = C.conjunto([C.pieza(Path(ruta).stem, solido=ruta) for ruta in solidos], connections=[t],
                       assembly_steps=[{"step": f"poner_{x}", "moves": [x], "direction": list(eje), "travel_mm": r}
                                for x, r in (("arriba", 20), ("t1", recorrido))], **{"base": "bloque", **resto})
        rec = self.encaja(c, solidos, nombre=nombre)
        return rec, una(rec["data"]["assembly_steps"], step="poner_t1")

    def pared(self, x: float, z0: float = 6, z1: float = 12):
        """Una pared del bloque desde `x`; si no empieza en su cara (z = 6), colgada de una columna que no toca la cabeza."""
        pared = C.caja(x, -5, z0, 8, 5, z1)
        return pared if z0 == 6 else pared.union(C.caja(5, -5, 6, 8, 5, z1))

    def test_una_pared_de_la_pieza_donde_rosca_metida_en_la_cabeza_es_choque_montado(self):
        for formato in ("step", "stl"):
            with self.subTest(formato):
                rec, p = self.con(self.pared(self.PARED), formato=formato, nombre=formato)
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_assembled"), rec["message"])
                ch = una(rec["data"]["collisions"], where="assembled")
                self.assertEqual((ch["a"], ch["b"]), ("bloque", "t1"))
                self.assertAlmostEqual(ch["volume_mm3"], self.AREA * 1.6, places=3 if formato == "step" else 1)
                self.assertIs(p["free"], False)
                self.assertEqual({(x["a"], x["b"], x["mm"]) for x in p["collisions"]}, {("t1", "bloque", 0.5)})

    def test_lo_que_la_pieza_donde_rosca_tiene_en_el_camino_de_la_cabeza_no_la_deja_entrar(self):
        """Montada tiene 2,4 mm libres encima (de z = 9,6 a 12); al sacarla, a 2,5 mm entra 0,1 en lo que cuelga."""
        for formato in ("step", "stl"):
            with self.subTest(formato):
                rec, p = self.con(self.pared(self.PARED, 12, 14), formato=formato, nombre=formato)
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "cannot_be_assembled"), rec["message"])
                self.assertEqual(rec["message"], "It cannot be assembled in the declared order: at step poner_t1, t1 "
                                                 "collides with bloque 2.5 mm from its place.")
                [ch] = rec["data"]["collisions"]
                self.assertEqual((ch["where"], ch["a"], ch["b"], ch["mm"]), ("assembly_steps", "t1", "bloque", 2.5))
                self.assertAlmostEqual(ch["volume_mm3"], self.AREA * 0.1, places=3 if formato == "step" else 1)
                self.assertIs(p["free"], False)

    def nada_del_tornillo(self, rec: dict, p: dict, *tambien: str):
        """Ni un choque ni nada a mirar del tornillo (salvo los tipos de `tambien`); su paso, libre."""
        self.assertEqual(rec["data"]["collisions"], [], rec["message"])
        self.assertIn(rec["code"], ("fits", "fits_with_items_to_review"), rec["message"])
        self.assertIs(p["free"], True)
        raros = [a for a in rec["data"]["to_review"] if not (a["type"] == "tight_step" and a["a"] == "arriba")]
        self.assertEqual([a["type"] for a in raros], list(tambien))

    def test_la_cabeza_que_solo_toca_la_pieza_donde_rosca_no_choca(self):
        """A 0 mm de una pared, y apoyada a la vez en la arandela y en la cara de la pieza que la rodea."""
        self.nada_del_tornillo(*self.con(self.pared(2), nombre="pared_a_0"))
        hueco = C.cilindro(0, 0, 4, 6, 1.75)
        arandela = C.con_agujeros(C.cilindro(0, 0, 4, 6, 1.7), [(0, 0)], C.AGUJERO)
        for rosca_en in ("plastic", "insert", "metal"):
            with self.subTest(rosca_en):
                self.nada_del_tornillo(*self.con(quita=hueco, arriba=arandela, z=6, rosca_en=rosca_en, nombre=rosca_en))
        self.nada_del_tornillo(*self.con(guia=3.2, rosca_en="insert", nombre="agujero_del_inserto"))

    def test_en_el_fondo_de_un_cajeado_con_el_aire_que_sea_ni_choca_ni_deja_de_entrar(self):
        """La cabeza al fondo de un pozo de la propia pieza (de z = 8 a 14), del mismo diámetro que ella o mayor."""
        for formato, gira, cabeza, designacion, d, aire in (
                ("step", None, "button_head", "M2x6", 4, 0), ("step", None, "socket_head", "M3x6", 6, 0.01),
                ("step", 30, "button_head", "M2x6", 4, 0), ("step", 30, "socket_head", "M3x6", 6, 0.5),
                ("stl", None, "button_head", "M2x6", 4, 0.05)):
            nombre = f"{formato}_{gira}_{designacion}_{aire}"
            with self.subTest(nombre):
                rec, p = self.con(C.caja(-10, -10, 6, 10, 10, 14), quita=C.cilindro(0, 0, 6, 15, d / 2 + aire),
                                  arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, d / 2 - 0.2), [(0, 0)], d / 2 + 0.4),
                                  guia=d * 0.4, cabeza=cabeza, designacion=designacion, gira=gira, formato=formato,
                                  nombre=nombre)
                self.nada_del_tornillo(rec, p)

    def test_un_roce_por_debajo_de_la_tolerancia_queda_a_mirar_como_con_las_demas_piezas(self):
        rec, p = self.con(self.pared(1.99))                         # 0,0043 mm³
        self.assertEqual((rec["code"], rec["data"]["collisions"], p["free"]), ("fits_with_items_to_review", [], True), rec["message"])
        roces = [a for a in rec["data"]["to_review"] if a["type"] == "small_interference"]
        self.assertEqual({(a["a"], a["b"], a["where"]) for a in roces}, {("bloque", "t1", "assembled"), ("t1", "bloque", "assembly_steps")})

    def test_si_al_final_de_su_paso_la_cabeza_sigue_dentro_de_la_pieza_el_recorrido_es_corto(self):
        """En un pozo de 8 mm de hondo desde la cara de la cabeza: a 7 mm sigue dentro; a 9, ya no. El vástago, 6 mm más
        abajo, sigue en el pozo en los dos casos y no cuenta."""
        for recorrido, codigo in ((7, "cannot_be_assembled"), (9, "fits_with_items_to_review")):
            with self.subTest(recorrido=recorrido):
                rec, p = self.con(C.caja(-10, -10, 6, 10, 10, 16), quita=C.cilindro(0, 0, 6, 17, 2.1),
                                  arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, 2), [(0, 0)], C.AGUJERO),
                                  recorrido=recorrido, nombre=f"r{recorrido}")
                self.assertEqual(rec["code"], codigo, rec["message"])
                self.assertIs(p["short_travel"], recorrido == 7)
                if recorrido == 7:
                    self.assertIn("at the end of its 7 mm the box around the head of t1 still goes into bloque",
                                  rec["message"])
                else:
                    self.nada_del_tornillo(rec, p)
        with self.subTest("si solo la atraviesa, se mira entero y una vez"):
            _, p = self.con(C.caja(-10, -10, 6, 10, 10, 16), quita=C.cilindro(0, 0, 6, 17, 2.1), rosca_en="nut", guia=2.4,
                            arriba=C.con_agujeros(C.cilindro(0, 0, 6, 8, 2), [(0, 0)], C.AGUJERO), recorrido=7, nombre="time")
            [ch] = p["collisions"]
            self.assertIn("the box around t1 still goes into bloque", ch["reason"])

    def test_la_cabeza_avellanada_no_se_modela_y_no_choca(self):
        rec, p = self.con(self.pared(self.PARED), cabeza="countersunk")
        self.nada_del_tornillo(rec, p, "head_not_modelled")

    def test_el_vastago_por_dentro_de_la_pieza_donde_rosca_no_es_choque_y_no_cubre_lo_dice(self):
        rec, p = self.con(guia=0.5)                                  # el M2 no cabe en Ø0,5: es de `aguanta`, no de aquí
        self.nada_del_tornillo(rec, p)
        [x] = [x for x in rec["scope"]["does_not_cover"] if "shank" in x and "printed part it threads into" in x]
        self.assertIn("the head is checked (as assembled and during assembly)", x)

    def test_al_girar_van_juntos_y_la_pared_solo_choca_montada(self):
        """Una junta mueve el bloque sobre un suelo: el tornillo que rosca en él va en su mismo grupo; nada que barrer."""
        suelo = {"parts/suelo.step": C.caja(-10, -10, -5, 10, 10, -1).val()}
        rec, _ = self.con(self.pared(self.PARED), mas=suelo, base="suelo",
                          joints=[{"id": "giro", "type": "revolute", "parent": "suelo", "child": "bloque", "limits_deg": [-20, 20],
                                   "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}}])
        self.assertEqual(rec["code"], "collision_when_assembled", rec["message"])
        self.assertEqual([ch["where"] for ch in rec["data"]["collisions"]], ["assembled"])     # el bloque no entra en ningún paso
        [b] = rec["data"]["sweep"]
        self.assertEqual((b["moving"], b["free_from_deg"], b["free_to_deg"]), (["bloque", "arriba", "t1"], -20, 20))


if __name__ == "__main__":
    unittest.main()
