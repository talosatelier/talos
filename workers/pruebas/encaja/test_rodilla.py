"""La rodilla mínima: el conjunto de contracts/examples/assembly_knee.json con la ficha del XL330 (datasheets/), un muslo
(placa de 2,5 mm con los cuatro agujeros de las fijaciones frente_1..4 y el paso del plato) y una tibia (disco sobre el
plato y brazo por encima de las cabezas del muslo) hechos en la prueba. Bien hecha, encaja «a mirar» porque nadie ha
medido un servo de verdad (D-048); y sus variantes rotas principales, cada una con su código. Cada recibo, validado
contra contracts/."""

from __future__ import annotations

import copy
import sys
import time
import unittest

from . import _comun as C


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


class RodillaSana(C.ConCarpeta):
    def test_bien_hecha_encaja_a_mirar_solo_porque_la_ficha_del_servo_no_esta_medida(self):
        t0 = time.monotonic()
        rec = self.rodilla()
        segundos = time.monotonic() - t0
        print(f"\n[encaja] rodilla mínima entera, en el proceso: {segundos:.1f} s", file=sys.stderr)
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("to_review", "fits_with_items_to_review", True),
                         rec["message"])
        d = rec["data"]
        [mirar] = d["to_review"]
        self.assertEqual((mirar["type"], mirar["component"]), ("datasheet_not_measured", "servo_rodilla"))
        self.assertIn("mounting_holes.plato_1.position_mm", mirar["data"])
        self.assertIn("actuator.axis.point_mm", mirar["data"])
        self.assertEqual(rec["message"], "It fits, with things to review: 1. The first: " + mirar["text"] + ".")
        self.assertEqual(d["collisions"], [])
        self.assertEqual([p["free"] for p in d["assembly_steps"]], [True] * 4)
        self.assertTrue(all(u["aligned"] and u["length"]["goes_in"] for u in d["connections"]))
        muslo_1 = una(d["connections"], connection="muslo_servo_1")["length"]
        self.assertEqual((muslo_1["goes_through_mm"], muslo_1["goes_in_mm"], muslo_1["free_length_mm"]), (2.5, 7.5, 3.5))
        h = una(d["clearances"], name="muslo_tibia")
        self.assertEqual((h["measured_mm"], h["met"]), (0.5, True))
        self.assertLess(segundos, 60)

    def test_el_plato_y_la_tibia_giran_juntos_y_el_cuerpo_del_servo_se_queda_con_el_muslo(self):
        rec = self.rodilla()
        [b] = rec["data"]["sweep"]
        self.assertEqual(b["moving"], ["tibia", "servo_rodilla.output", "servo_rodilla.idler", "tibia_plato_1",
                                       "tibia_plato_2", "tibia_plato_3", "tibia_plato_4"])
        self.assertEqual((b["first_positive_collision"], b["first_negative_collision"]), (None, None))
        self.assertEqual((b["free_from_deg"], b["free_to_deg"]), (-90, 90))

    def test_el_m2x6_del_plato_que_da_por_bueno_robotis_cabe_justo_en_los_3_mm_del_plano(self):
        # El plano dice «DP3.0 (Max.)» y el e-manual da por bueno un M2x6 con bastidor de 3 mm: entra 3 mm y caben 3.
        rec = self.rodilla(C.rodilla("M2x6"))
        self.assertEqual(rec["code"], "fits_with_items_to_review")
        plato_1 = una(rec["data"]["connections"], connection="tibia_plato_1")["length"]
        self.assertEqual((plato_1["goes_through_mm"], plato_1["goes_in_mm"]), (3.0, 3.0))


class RodillaRota(C.ConCarpeta):
    def test_la_tibia_que_invade_el_cuerpo_del_servo_choca_montada(self):
        # una pata de x = -3 a 3, y = 8,2 a 12, z = 2 a 9,5, pegada al disco y al brazo
        rec = self.rodilla(tibia_=C.tibia(extra=C.caja(-3, 8.2, 2.0, 3, 12, 9.5)))
        self.assertEqual(rec["code"], "collision_when_assembled", rec["message"])
        ch = una(rec["data"]["collisions"], a="tibia", b="servo_rodilla.body", where="assembled")
        self.assertAlmostEqual(ch["volume_mm3"], 6 * 1.3 * 1.5, places=4)      # x 6, y 8,2 a 9,5, z 2 a 3,5

    def test_un_tope_en_el_muslo_choca_al_girar_aunque_la_holgura_tambien_falle(self):
        # tope de x = -10 a -9, y = 0 a 3, z = 6 a 9,5; el brazo (|x| ≤ 4 en su sistema, z = 8 a 9,5) toca la esquina
        # (-9, 3): r = √90, a atan(9/3) = 71,57° de +y, cuando r · sen(71,57° − θ) = 4 → θ = 46,6°
        rec = self.rodilla(muslo_=C.muslo(extra=C.caja(-10, 0, 6.0, -9, 3, 9.5)))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_turning"), rec["message"])
        b = rec["data"]["sweep"][0]
        # C3-A: paso de serie 1,2° (arco de la punta ≤ 1 mm); a 46,8° solo roza (menos de 0,01 mm³: a mirar)
        self.assertEqual(b["step_deg"], 1.2)
        self.assertEqual(b["first_positive_collision"]["angle"], 48)
        self.assertEqual((b["first_positive_collision"]["a"], b["first_positive_collision"]["b"]), ("tibia", "muslo"))
        self.assertEqual(b["free_to_deg"], 46.8)
        self.assertIsNone(b["first_negative_collision"])
        self.assertFalse(una(rec["data"]["clearances"], name="muslo_tibia")["met"])

    def test_el_servo_que_entra_por_el_otro_lado_no_se_puede_montar(self):
        c = C.rodilla()
        c["assembly_steps"][0]["direction"] = [0, 0, -1]
        rec = self.rodilla(c)
        self.assertEqual(rec["code"], "cannot_be_assembled")
        self.assertEqual(rec["message"], "It cannot be assembled in the declared order: at step muslo_al_servo, "
                                         "servo_rodilla.body collides with muslo 0.5 mm from its place.")

    def test_un_tornillo_del_muslo_tapado_por_la_tibia_no_se_puede_montar(self):
        c = C.rodilla()
        c["assembly_steps"][1], c["assembly_steps"][2] = c["assembly_steps"][2], c["assembly_steps"][1]      # la tibia antes que esos tornillos
        ancha = C.caja(-10, 0, 8.0, 10, 45, 9.5)                                # brazo que tapa las cabezas de arriba
        rec = self.rodilla(c, tibia_=C.tibia(extra=ancha))
        self.assertEqual(rec["code"], "cannot_be_assembled", rec["message"])
        p = una(rec["data"]["assembly_steps"], step="tornillos_del_muslo")
        self.assertEqual((p["free"], p["collisions"][0]["b"], p["collisions"][0]["mm"]), (False, "tibia", 0.5))

    def test_un_muslo_mas_grueso_deja_0_3_mm_de_holgura_con_la_tibia(self):
        c = C.rodilla()
        for u in c["connections"]:
            if u["id"].startswith("muslo_servo"):
                u["position_mm"][2] = 6.2
        rec = self.rodilla(c, muslo_=C.muslo(caja_muslo=(-10, -50, 3.5, 10, 10, 6.2)))
        self.assertEqual(rec["code"], "not_enough_clearance")
        self.assertEqual(rec["message"], "Clearance muslo_tibia measures 0.3 mm (as assembled) and its minimum is 0.5 "
                                         "mm.")

    def test_un_agujero_del_muslo_a_1_mm_de_su_fijacion_desalinea_el_tornillo(self):
        agujeros = ((9, 7.5),) + C.AGUJEROS_MUSLO[1:]
        rec = self.rodilla(muslo_=C.muslo(agujeros=agujeros))
        self.assertEqual(rec["code"], "misaligned_connection")
        self.assertEqual(rec["message"], "Screw muslo_servo_1 does not line up with its hole: it is 1 mm off the "
                                         "center of the hole of muslo.")

    def test_un_m2x8_en_el_plato_no_cabe(self):
        rec = self.rodilla(C.rodilla("M2x8"))
        self.assertEqual(rec["message"], "Screw tibia_plato_1 (M2x8) does not fit: it goes 5 mm into servo_rodilla "
                                         "and 3 mm fit.")

    def test_un_m2x6_en_el_muslo_se_queda_en_el_tramo_libre(self):
        c = C.rodilla()
        for u in c["connections"]:
            if u["id"].startswith("muslo_servo"):
                u["screw"]["designation"] = "M2x6"
        rec = self.rodilla(c)
        self.assertEqual(rec["code"], "screw_does_not_go_in")
        self.assertEqual(rec["message"], "Screw muslo_servo_1 (M2x6) does not fit: it goes 3.5 mm into servo_rodilla "
                                         "and does not get past the 3.5 mm of free stretch: it does not reach where "
                                         "it grips.")

    def test_sin_montaje_es_no_evaluable(self):
        c = C.rodilla()
        del c["assembly_steps"]
        rec = self.rodilla(c)
        self.assertEqual((rec["verdict"], rec["code"]), ("not_evaluable", "assembly_steps_not_declared"))
        self.assertEqual(len(rec["data"]["connections"]), 8)

    def test_una_junta_que_no_gira_por_el_eje_del_servo_no_vale(self):
        c = C.rodilla()
        c["joints"][0]["axis"]["point_mm"] = [1, 0, 0]
        rec = self.rodilla(c)
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("the axis of its actuator servo_rodilla", rec["message"])

    def test_la_tibia_atornillada_tambien_al_cuerpo_del_servo_deja_la_junta_sin_mover_nada(self):
        c = C.rodilla()
        extra = copy.deepcopy(next(u for u in c["connections"] if u["id"] == "muslo_servo_1"))
        extra.update(id="tibia_al_cuerpo", joins=["tibia", "servo_rodilla"])
        c["connections"].append(extra)
        rec = self.rodilla(c)
        self.assertEqual(rec["code"], "invalid_assembly")
        self.assertIn("joint rodilla moves nothing", rec["message"])


if __name__ == "__main__":
    unittest.main()
