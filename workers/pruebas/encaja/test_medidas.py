"""Lo que mide encaja sobre conjuntos sintéticos pequeños, con la medida comprobada a mano: un choque de volumen
conocido, una holgura de 0,3 mm, un brazo que choca al girar a un ángulo sacado con trigonometría, un tornillo que
entra 5 mm donde caben 3, una pieza encerrada que no sale por la dirección declarada y sí por otra. Y lo que no debe
pasar: caras en contacto no son choque, un tornillo en su agujero exacto tampoco, girar el hijo no mueve el padre.
Cada recibo, validado contra contracts/."""

from __future__ import annotations

import copy
import math
import unittest

from talos_trabajadores.comun import solido as S
from talos_trabajadores.encaja import geometria as G
from talos_trabajadores.encaja import operacion as OP

from . import _comun as C


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


class PasaLimpio(C.ConCarpeta):
    def test_dos_placas_atornilladas_con_montaje_y_holgura_encajan_sin_nada_a_mirar(self):
        c, solidos = C.dos_piezas()
        rec = self.encaja(c, solidos)
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("passes", "fits", True), rec["message"])
        self.assertEqual(rec["message"], "It fits: no collisions as assembled or when turning; free assembly steps: "
                                         "2; clearances met: 1.")
        d = rec["data"]
        self.assertEqual((d["collisions"], d["to_review"], d["sweep"]), ([], [], []))
        self.assertEqual([p["free"] for p in d["assembly_steps"]], [True, True])
        u = una(d["connections"], connection="t1")
        self.assertTrue(u["aligned"])
        self.assertEqual([(a["part"], a["goes_through"]) for a in u["holes"]], [("arriba", True), ("abajo", True)])
        self.assertEqual(una(d["clearances"], name="placas")["measured_mm"], 0.0)
        self.assertIn("screw_head_diameter", rec["thresholds"])
        self.assertEqual(rec["thresholds"]["clearance_placas_mm"]["origin"], "proposal")

    def test_un_tornillo_en_su_agujero_del_mismo_diametro_no_es_choque(self):
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], 2.0)
        c, _ = C.dos_piezas()
        rec = self.encaja(c, {"parts/abajo.step": placa.val(), "parts/arriba.step": placa.val()})
        self.assertEqual(rec["code"], "fits", rec["message"])
        self.assertTrue(all(a["shared_volume_mm3"] == 0 for a in rec["data"]["connections"][0]["holes"]))


class ChoqueMontado(C.ConCarpeta):
    def test_dos_cajas_que_se_solapan_2_x_3_x_4_chocan_con_24_mm3(self):
        c = C.conjunto([C.pieza("a"), C.pieza("b", (8, 7, 6))])
        rec = self.encaja(c, {"parts/a.step": C.caja(0, 0, 0, 10, 10, 10).val(),
                              "parts/b.step": C.a_su_sistema(C.caja(8, 7, 6, 20, 20, 20), (8, 7, 6))})
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_assembled"))
        self.assertEqual(rec["message"], "Collision as assembled: a with b, 24 mm³ in common.")
        [ch] = rec["data"]["collisions"]
        self.assertEqual((ch["a"], ch["b"], ch["where"]), ("a", "b", "assembled"))
        self.assertAlmostEqual(ch["volume_mm3"], 2 * 3 * 4, places=6)
        self.assertFalse(rec["complete"])                 # sin montaje no se miró si se monta

    def test_caras_en_contacto_no_son_choque_y_sin_union_ni_holgura_quedan_a_mirar(self):
        c = C.conjunto([C.pieza("a"), C.pieza("b", (10, 0, 0))])
        rec = self.encaja(c, {"parts/a.step": C.caja(0, 0, 0, 10, 10, 10).val(),
                              "parts/b.step": C.caja(0, 0, 0, 10, 10, 10).val()})
        self.assertEqual(rec["data"]["collisions"], [])
        self.assertEqual(rec["code"], "assembly_steps_not_declared")
        tipos = [x["type"] for x in rec["data"]["to_review"]]
        self.assertEqual(tipos, ["body_without_connection", "body_without_connection", "close_pair_without_clearance"])
        self.assertEqual(rec["data"]["to_review"][2]["distance_mm"], 0.0)

    def test_la_cabeza_de_un_tornillo_que_pisa_otra_pieza_es_choque_montado(self):
        c, solidos = C.dos_piezas()
        c["parts"].append(C.pieza("tapa", (-10, -10, 6.5)))
        solidos["parts/tapa.step"] = C.caja(0, 0, 0, 20, 20, 2).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "collision_when_assembled")
        ch = una(rec["data"]["collisions"], a="tapa")
        self.assertEqual(ch["b"], "t1")
        # cabeza Ø4 de z = 6 a 7,6 dentro de la tapa (z ≥ 6,5): π · 2² · 1,1
        self.assertAlmostEqual(ch["volume_mm3"], math.pi * 4 * 1.1, places=4)


class Tornillos(C.ConCarpeta):
    def bloque(self, designacion: str, tramo_libre=None, profundidad: float = 3, posicion=(0, 0, 3), eje=(0, 0, -1),
               agujero: float = C.AGUJERO, rosca: str = "M2", cambiar=None, validar: bool = True) -> dict:
        """Una placa de 3 mm (z = 0 a 3) sobre un bloque comprado con una fijación en (0, 0, 0) hacia −z; el tornillo
        atraviesa la placa y rosca en el bloque."""
        fij = {"id": "f1", "posicion": (0, 0, 0), "profundidad": profundidad}
        if tramo_libre is not None:
            fij["tramo_libre"] = tramo_libre
        ficha = C.ficha_bloque(fijaciones=[fij])
        ficha["mounting_holes"][0]["thread"]["designation"]["value"] = rosca
        if cambiar is not None:
            cambiar(ficha["mounting_holes"][0]["thread"])
        c = C.conjunto([C.pieza("placa", (-5, -5, 0))], base="placa",
                       components=[{"id": "bloque", "datasheet": "datasheets/bloque.json",
                                     "placement": {"position_mm": [0, 0, 0]}}],
                       connections=[C.tornillo("t1", ["placa", "bloque"], designacion, posicion, eje, fijacion="f1",
                                           rosca_en="metal")],
                       assembly_steps=[{"step": "poner_bloque", "moves": ["bloque"], "direction": [0, 0, 1],
                                 "travel_mm": 20},
                                {"step": "screw", "moves": ["t1"], "direction": [0, 0, -1], "travel_mm": 20}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], agujero)
        return self.encaja(c, {"parts/placa.step": C.a_su_sistema(placa, (-5, -5, 0))},
                           {"datasheets/bloque.json": ficha}, nombre=f"t{len(list(self.t.iterdir()))}", validar=validar)

    def test_un_m2x6_en_una_placa_de_3_sobre_3_de_rosca_encaja(self):
        rec = self.bloque("M2x6")
        self.assertEqual(rec["code"], "fits", rec["message"])
        largo = rec["data"]["connections"][0]["length"]
        self.assertEqual((largo["goes_through_mm"], largo["goes_in_mm"], largo["goes_in"]), (3.0, 3.0, True))

    def test_a_thread_type_that_does_not_exist_is_refused_and_not_taken_as_a_thread(self):
        """With `through` it needs a nut, and fails; `step` (what a warning of `fits` once asked for) gave `passes`."""
        self.assertEqual(self.bloque("M2x6", cambiar=lambda r: r.update(type="through"))["code"], "screw_does_not_go_in")
        admitted = C.ESQUEMA_FICHA["$defs"]["mounting_hole"]["properties"]["thread"]["properties"]["type"]["enum"]
        for name, change in (("step", lambda r: r.update(type="step")), ("missing", lambda r: r.pop("type"))):
            with self.subTest(name):
                rec = self.bloque("M2x6", cambiar=change, validar=False)
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_datasheet"), rec["message"])
                self.assertIn(f"is not one of {', '.join(admitted)}", rec["message"])

    def test_un_m2x8_que_entra_5_mm_donde_caben_3_no_cabe(self):
        rec = self.bloque("M2x8")
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_go_in"))
        self.assertEqual(rec["message"], "Screw t1 (M2x8) does not fit: it goes 5 mm into bloque and 3 mm fit.")
        largo = rec["data"]["connections"][0]["length"]
        self.assertEqual((largo["length_mm"], largo["goes_through_mm"], largo["goes_in_mm"], largo["usable_depth_mm"]),
                         (8.0, 3.0, 5.0, 3))
        self.assertEqual(rec["data"]["collisions"], [])     # la punta en la envolvente del bloque no es un choque

    def test_medio_milimetro_de_mas_en_el_largo_ya_no_cabe(self):
        # mata el mutante m2 (1 mm de tolerancia en el largo): un M2x6,5 entra 3,5 mm donde caben 3
        rec = self.bloque("M2x6.5")
        self.assertEqual(rec["code"], "screw_does_not_go_in", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 (M2x6.5) does not fit: it goes 3.5 mm into bloque and 3 mm fit.")

    def test_un_tornillo_inclinado_con_la_cabeza_en_la_recta_y_la_punta_fuera_esta_desalineado(self):
        # mata el mutante m6 (el desvío solo en el punto bajo la cabeza): la punta, a 6 mm, se va 0,3 mm de la recta.
        # La cabeza, 0,2 mm por encima de la placa para que su canto inclinado no la pise (sería collision_when_assembled)
        rec = self.bloque("M2x6", posicion=(0, 0, 3.2), eje=(0.05, 0, -1))
        self.assertEqual(rec["code"], "misaligned_connection", rec["message"])
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: it is 0.3 mm off the line of "
                                         "fixing f1 of bloque.")
        self.assertTrue(rec["data"]["connections"][0]["holes"][0]["goes_through"])

    def test_un_tornillo_que_no_pasa_del_tramo_libre_o_no_llega_no_cabe(self):
        rec = self.bloque("M2x5", tramo_libre=2)
        self.assertEqual(rec["code"], "screw_does_not_go_in")
        self.assertEqual(rec["message"], "Screw t1 (M2x5) does not fit: it goes 2 mm into bloque and does not get "
                                         "past the 2 mm of free stretch: it does not reach where it grips.")
        rec = self.bloque("M2x3")
        self.assertEqual(rec["message"], "Screw t1 (M2x3) does not fit: it does not go into bloque: it stays 0 mm "
                                         "short of its face.")

    def test_un_tornillo_fuera_de_la_recta_de_su_fijacion_esta_desalineado(self):
        # el agujero de la placa es de Ø2,4: el vástago corrido 0,15 mm pasa por él, pero no por la fijación
        rec = self.bloque("M2x6", posicion=(0.15, 0, 3))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "misaligned_connection"))
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: it is 0.15 mm off the line of "
                                         "fixing f1 of bloque.")
        u = rec["data"]["connections"][0]
        self.assertAlmostEqual(u["deviation_mm"], 0.15, places=6)
        self.assertTrue(u["holes"][0]["goes_through"])

    def test_un_vastago_que_pisa_la_pared_de_su_agujero_esta_desalineado_y_dice_cuanto(self):
        c, solidos = C.dos_piezas()
        c["connections"][0]["position_mm"] = [0.5, 0, 6]
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "misaligned_connection")
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: it is 0.5 mm off the center of the "
                                         "hole of arriba.")
        aguj = rec["data"]["connections"][0]["holes"]
        self.assertEqual([(a["part"], a["goes_through"], a["deviation_mm"], a["diameter_mm"]) for a in aguj],
                         [("arriba", False, 0.5, 2.4), ("abajo", False, 0.5, 2.4)])

    def test_un_agujero_menor_que_el_tornillo_lo_dice_con_los_dos_diametros(self):
        rec = self.bloque("M2x6", agujero=1.8)
        self.assertEqual(rec["code"], "misaligned_connection")
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: the hole of placa measures Ø1.8 mm "
                                         "and the screw Ø2 mm.")

    def test_un_tornillo_que_entra_al_reves_que_su_fijacion_lo_dice(self):
        rec = self.bloque("M2x6", posicion=(0, 0, -3), eje=(0, 0, 1))
        self.assertEqual(rec["code"], "misaligned_connection")
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: it goes in the opposite way to "
                                         "fixing f1 of bloque.")
        self.assertTrue(rec["data"]["connections"][0]["opposite_direction"])

    def test_un_m3_en_una_fijacion_de_m2_de_la_ficha_no_cabe(self):
        rec = self.bloque("M3x6", agujero=3.4, rosca="M2 autorroscante")
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_go_in"))
        self.assertEqual(rec["message"], "Screw t1 (M3x6) does not fit: fixing f1 of bloque is M2 (the datasheet says "
                                         "“M2 autorroscante”) and the screw is M3.")
        rosca = rec["data"]["connections"][0]["thread"]
        self.assertEqual((rosca["datasheet"], rosca["datasheet_metric"], rosca["screw_metric"], rosca["goes_in"]),
                         ("M2 autorroscante", 2.0, 3.0, False))

    def test_una_rosca_de_la_ficha_sin_metrica_no_se_compara(self):
        # C3-A: ya no pasa limpio (hallazgo 4): sin métrica legible queda a mirar, con la unión y el texto de la ficha
        rec = self.bloque("M2x6", rosca="autorroscante para plástico")
        self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
        rosca = rec["data"]["connections"][0]["thread"]
        self.assertEqual((rosca["datasheet_metric"], rosca["goes_in"]), (None, True))
        [mirar] = rec["data"]["to_review"]
        self.assertEqual((mirar["type"], mirar["connection"], mirar["datasheet"]),
                         ("thread_without_metric", "t1", "autorroscante para plástico"))

    def test_una_rosca_que_no_nombra_metrica_o_sin_designacion_con_un_m3_queda_a_mirar(self):
        for nombre, cambiar, texto in (("text", None, "rosca de 2 mm"),
                                       ("no_key", lambda r: r.pop("designation"), None)):
            with self.subTest(nombre):
                rec = self.bloque("M3x6", agujero=3.4, rosca="rosca de 2 mm", cambiar=cambiar, validar=False)
                self.assertEqual(rec["code"], "fits_with_items_to_review", rec["message"])
                [mirar] = rec["data"]["to_review"]
                self.assertEqual((mirar["type"], mirar["connection"], mirar["datasheet"]), ("thread_without_metric", "t1", texto))

    def test_una_designacion_de_rosca_sin_valor_es_ficha_incompleta(self):
        def nula(r):
            r["designation"] = {"value": None, "status": "not_published", "note": "sin dato"}
        rec = self.bloque("M3x6", agujero=3.4, cambiar=nula)
        self.assertEqual((rec["verdict"], rec["code"]), ("not_evaluable", "incomplete_datasheet"), rec["message"])
        self.assertEqual(rec["message"], "The datasheet of bloque is missing a value this command needs: the thread "
                                         "designation of fixing f1 (not_published).")

    def test_una_ficha_que_nombra_dos_metricas_admite_cualquiera(self):
        rec = self.bloque("M2.5x6", agujero=2.9, rosca="M2/M2.5")
        self.assertEqual(rec["code"], "fits", rec["message"])
        self.assertTrue(rec["data"]["connections"][0]["thread"]["goes_in"])
        rec = self.bloque("M3x6", agujero=3.4, rosca="M2/M2.5")
        self.assertEqual(rec["code"], "screw_does_not_go_in", rec["message"])

    def test_una_fijacion_de_paso_sin_rosca_con_un_tornillo_que_no_va_con_tuerca_no_cabe(self):
        def paso(r):
            r["type"] = "through"
        rec = self.bloque("M2x6", cambiar=paso)
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "screw_does_not_go_in"), rec["message"])
        self.assertEqual(rec["message"], "Screw t1 (M2x6) does not fit: fixing f1 of bloque is a clearance hole, "
                                         "without a thread: it needs a nut.")

    def test_una_pieza_sin_agujero_dice_que_no_lo_hay(self):
        c, solidos = C.dos_piezas()
        solidos["parts/arriba.step"] = C.caja(-10, -10, 0, 10, 10, 3).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "misaligned_connection")
        self.assertEqual(rec["message"], "Screw t1 does not line up with its hole: there is no hole in arriba for it "
                                         "to go through.")


class Holguras(C.ConCarpeta):
    def test_una_holgura_de_0_3_mm_se_mide_0_3_y_no_llega_a_su_minimo(self):
        c, solidos = C.dos_piezas()
        c["parts"].append(C.pieza("vecina", (10.3, -10, 0)))
        c["clearances"].append({"name": "a_la_vecina", "between": ["abajo", "vecina"], "min_mm": 0.5,
                              "origin": "house_rule", "origin_detail": "FDM: 0,5 mm"})
        solidos["parts/vecina.step"] = C.caja(0, 0, 0, 5, 20, 3).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "not_enough_clearance")
        self.assertEqual(rec["message"], "Clearance a_la_vecina measures 0.3 mm (as assembled) and its minimum is 0.5 "
                                         "mm.")
        h = una(rec["data"]["clearances"], name="a_la_vecina")
        self.assertAlmostEqual(h["measured_mm"], 0.3, places=6)
        self.assertEqual((h["met"], h["joint"]), (False, None))
        self.assertEqual(rec["thresholds"]["clearance_a_la_vecina_mm"],
                         {"value": 0.5, "unit": "mm", "origin": "house_rule", "origin_detail": "FDM: 0,5 mm"})

    def test_la_precedencia_da_el_choque_pero_los_datos_llevan_tambien_la_holgura_corta(self):
        c, solidos = C.dos_piezas()
        c["parts"] += [C.pieza("vecina", (10.3, -10, 0)), C.pieza("intrusa", (-12, -12, 0))]
        c["clearances"].append({"name": "a_la_vecina", "between": ["abajo", "vecina"], "min_mm": 0.5,
                              "origin": "house_rule"})
        solidos["parts/vecina.step"] = C.caja(0, 0, 0, 5, 20, 3).val()
        solidos["parts/intrusa.step"] = C.caja(0, 0, 0, 4, 4, 3).val()          # 2 × 2 × 3 dentro de abajo
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "collision_when_assembled")
        self.assertAlmostEqual(una(rec["data"]["collisions"], b="intrusa")["volume_mm3"], 12, places=6)
        self.assertFalse(una(rec["data"]["clearances"], name="a_la_vecina")["met"])


# El brazo: caja de x = 0 a 40, |y| ≤ 2, z = 0 a 10, girando alrededor del eje z por el origen. El tope: x = 20 a 30,
# y = 10 a 20. El canto y = +2 del brazo toca primero la esquina (30, 10): r = √1000, φ = atan(10/30) y la toca cuando
# r · sen(φ − θ) = 2, θ = φ − asen(2/r) = 14,809°.
ANGULO_TOPE = math.degrees(math.atan2(10, 30) - math.asin(2 / math.sqrt(1000)))


def brazo_y_tope(limites=(-90, 90)) -> tuple:
    c = C.conjunto([C.pieza("tope", (20, 10, 0)), C.pieza("brazo", (0, -2, 0))],
                   joints=[{"id": "codo", "type": "revolute", "parent": "tope", "child": "brazo",
                            "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": list(limites)}])
    return c, {"parts/tope.step": C.caja(0, 0, 0, 10, 10, 10).val(),
               "parts/brazo.step": C.caja(0, 0, 0, 40, 4, 10).val()}


class Barrido(C.ConCarpeta):
    def test_el_brazo_choca_con_el_tope_en_el_primer_paso_despues_del_angulo_calculado(self):
        self.assertAlmostEqual(ANGULO_TOPE, 14.809, places=3)
        rec = self.encaja(*brazo_y_tope())
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_turning"))
        # C3-A: el paso de serie es el que deja el arco de la punta ≤ 1 mm: la esquina (40, ±2) a 40,05 mm → 1,4°
        self.assertEqual(rec["message"], "Collision when turning codo: brazo with tope at 15.4°. Free from -90° to "
                                         "14°.")
        [b] = rec["data"]["sweep"]
        ang = b["first_positive_collision"]["angle"]
        self.assertTrue(ANGULO_TOPE <= ang <= ANGULO_TOPE + 1.4, ang)
        self.assertIsNone(b["first_negative_collision"])
        self.assertEqual((b["free_from_deg"], b["free_to_deg"], b["step_deg"]), (-90, 14, 1.4))
        self.assertEqual(b["angles_checked"], 131)
        self.assertAlmostEqual(b["max_arc_mm"], math.hypot(40, 2) * math.radians(1.4), places=5)
        self.assertEqual(b["moving"], ["brazo"])
        self.assertEqual(una(rec["data"]["collisions"], where="sweep")["angle"], 15.4)

    def test_con_paso_de_2_grados_el_primer_choque_es_a_16(self):
        rec = self.encaja(*brazo_y_tope(), parametros={"step_deg": 2})
        self.assertEqual(rec["data"]["sweep"][0]["first_positive_collision"]["angle"], 16)
        self.assertEqual(rec["thresholds"]["step_deg"]["origin"], "request")

    def test_dentro_de_limites_que_no_llegan_al_tope_no_choca(self):
        rec = self.encaja(*brazo_y_tope((-90, 14)))
        self.assertEqual(rec["data"]["sweep"][0]["first_positive_collision"], None)
        self.assertEqual(rec["data"]["sweep"][0]["free_to_deg"], 14)
        self.assertNotEqual(rec["code"], "collision_when_turning")

    def test_una_holgura_que_solo_falla_al_girar_dice_a_cuantos_grados(self):
        c, solidos = brazo_y_tope((-90, 10))
        c["clearances"] = [{"name": "brazo_tope", "between": ["brazo", "tope"], "min_mm": 3, "origin": "proposal"}]
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "not_enough_clearance", rec["message"])
        h = rec["data"]["clearances"][0]
        self.assertEqual((h["assembled_mm"], h["joint"], h["angle"]), (8, "codo", 10))
        # a 10° el canto del brazo pasa a r · sen(φ − 10°) − 2 de la esquina (30, 10): 2,639 mm
        r, phi = math.sqrt(1000), math.atan2(10, 30)
        self.assertAlmostEqual(h["measured_mm"], r * math.sin(phi - math.radians(10)) - 2, places=3)
        self.assertEqual(rec["message"], "Clearance brazo_tope measures 2.639 mm (at 10°) and its minimum is 3 mm.")

    def test_la_holgura_baja_al_girar_por_un_dedo_aunque_el_resto_del_brazo_quede_lejos_a_lo_largo_del_eje(self):
        # C3-A3: el brazo es una placa por encima del tope (z = 16,3 a 20: a 6,3 mm de él a lo largo del eje en
        # cualquier ángulo) y un dedo x = 35 a 40, |y| ≤ 2, z = 0 a 16,3 que baja a la altura del tope (x = 30 a 45,
        # y = 8 a 18, z = 0 a 10). Montado, el dedo está a 6 mm; a 0,4° su esquina (40, 2) sube a
        # 40 · sen 0,4° + 2 · cos 0,4° y queda a 8 menos eso: 5,7208 mm. Solo el dedo puede bajar la holgura, pero la baja.
        brazo = C.caja(35, -2, 0, 40, 2, 16.3).union(C.caja(0, -10, 16.3, 40, 10, 20))
        c = C.conjunto([C.pieza("tope", (30, 8, 0)), C.pieza("brazo")],
                       joints=[{"id": "codo", "type": "revolute", "parent": "tope", "child": "brazo",
                                "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-90, 0.4]}],
                       clearances=[{"name": "dedo_tope", "between": ["brazo", "tope"], "min_mm": 5,
                                  "origin": "proposal"}])
        rec = self.encaja(c, {"parts/tope.step": C.caja(0, 0, 0, 15, 10, 10).val(), "parts/brazo.step": brazo.val()})
        h = una(rec["data"]["clearances"], name="dedo_tope")
        self.assertEqual((h["assembled_mm"], h["joint"], h["angle"], h["met"]), (6, "codo", 0.4, True))
        a = math.radians(0.4)
        self.assertAlmostEqual(h["measured_mm"], 8 - (40 * math.sin(a) + 2 * math.cos(a)), places=5)

    def test_girar_el_hijo_no_mueve_el_padre(self):
        c, solidos = brazo_y_tope()
        base = self.t / "base"
        base.mkdir()
        trabajo = C.montar(self.lanzar, base, self.escribir(c, solidos))
        m = OP._leer(S, G, OP.peticion.leer(trabajo, base))
        self.assertEqual(m.moviles["codo"], {"brazo"})
        antes = {n: G.caja_exacta(cu.forma) for n, cu in m.cuerpos.items()}
        datos = {"collisions": [], "sweep": []}
        posiciones = OP._barrido(G, m, datos, 5)
        self.assertEqual({n: G.caja_exacta(cu.forma) for n, cu in m.cuerpos.items()}, antes)
        self.assertEqual(set(posiciones["codo"][90]), {"brazo"})
        x0, y0, _, x1, y1, _ = G.caja_exacta(posiciones["codo"][90]["brazo"][0])
        self.assertEqual((x0, y0, x1, y1), (-2, 0, 2, 40))                # a 90° el brazo apunta a +y


class Montaje(C.ConCarpeta):
    # La caja: de 30 × 30 × 20 con un hueco de x = 5 a 30 (abierto a +x), y = 5 a 25, z = 5 a 15. Dentro, una pieza
    # de x = 10 a 20, y = 10 a 20, z = 6 a 14: por arriba le queda 1 mm hasta el techo; por +x, libre.
    def encerrada(self, direccion, recorrido=30) -> dict:
        caja = C.caja(0, 0, 0, 30, 30, 20).cut(C.caja(5, 5, 5, 30, 25, 15))
        c = C.conjunto([C.pieza("caja"), C.pieza("dentro", (10, 10, 6))], base="caja",
                       assembly_steps=[{"step": "meterla", "moves": ["dentro"], "direction": list(direccion),
                                 "travel_mm": recorrido}])
        return self.encaja(c, {"parts/caja.step": caja.val(), "parts/dentro.step": C.caja(0, 0, 0, 10, 10, 8).val()},
                           nombre=f"t{len(list(self.t.iterdir()))}")

    def test_la_pieza_encerrada_no_sale_hacia_arriba_y_choca_con_el_techo_a_1_5_mm(self):
        rec = self.encerrada((0, 0, -1))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "cannot_be_assembled"))
        self.assertEqual(rec["message"], "It cannot be assembled in the declared order: at step meterla, dentro "
                                         "collides with caja 1.5 mm from its place.")
        [p] = rec["data"]["assembly_steps"]
        self.assertEqual((p["free"], p["short_travel"], p["collisions"][0]["mm"]), (False, False, 1.5))
        self.assertEqual(una(rec["data"]["collisions"], where="assembly_steps")["step"], "meterla")

    def test_la_misma_pieza_sale_por_el_lado_abierto(self):
        rec = self.encerrada((-1, 0, 0))
        self.assertEqual(rec["data"]["assembly_steps"][0]["free"], True)
        self.assertEqual(rec["code"], "fits_with_items_to_review")                 # dos cuerpos sin unión
        self.assertEqual([x["type"] for x in rec["data"]["to_review"]], ["body_without_connection", "body_without_connection"])

    def test_un_recorrido_que_la_deja_en_el_hueco_abierto_sin_tocar_nada_ya_cuenta_como_fuera(self):
        # C3-A (hallazgo 8): el final del recorrido se mira con la caja de lo movido contra la FORMA de lo que sigue
        # puesto. A 5 mm, la pieza sigue en el hueco abierto de la caja, pero sin tocarla: libre (hasta C3-A, «recorrido
        # corto» por caja contra caja). El recorrido corto de verdad: test_roces.LibreAlFinal (un pasador en su agujero)
        rec = self.encerrada((-1, 0, 0), recorrido=5)
        p = rec["data"]["assembly_steps"][0]
        self.assertEqual((p["free"], p["short_travel"]), (True, False), rec["message"])
        self.assertEqual(rec["code"], "fits_with_items_to_review")                 # dos cuerpos sin unión

    def test_sin_montaje_o_con_algo_fuera_de_todo_paso_es_montaje_sin_declarar_con_lo_demas_medido(self):
        c, solidos = C.dos_piezas()
        sin = copy.deepcopy(c)
        del sin["assembly_steps"]
        rec = self.encaja(sin, solidos, nombre="sin")
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("not_evaluable", "assembly_steps_not_declared",
                                                                              False))
        self.assertEqual(len(rec["data"]["connections"]), 1)
        self.assertEqual(len(rec["data"]["clearances"]), 1)
        self.assertEqual((rec["data"]["assembly_steps"], rec["data"]["not_in_assembly_steps"]), ([], ["arriba", "t1"]))
        falta = copy.deepcopy(c)
        falta["assembly_steps"] = falta["assembly_steps"][:1]
        rec = self.encaja(falta, solidos, nombre="missing")
        self.assertEqual(rec["code"], "assembly_steps_not_declared")
        self.assertEqual(rec["data"]["not_in_assembly_steps"], ["t1"])
        self.assertEqual([p["step"] for p in rec["data"]["assembly_steps"]], ["placa_de_arriba"])

    def test_un_tornillo_que_sigue_puesto_no_deja_sacar_las_placas(self):
        c, solidos = C.dos_piezas()
        c["assembly_steps"].reverse()                     # el tornillo antes que la placa de arriba
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["code"], "cannot_be_assembled")
        self.assertEqual(rec["data"]["assembly_steps"][0]["step"], "screw")
        self.assertEqual(rec["data"]["assembly_steps"][1]["free"], False)


if __name__ == "__main__":
    unittest.main()
