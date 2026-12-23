"""La rodilla mínima: el conjunto de contracts/ejemplos/conjunto_rodilla.json con la ficha del XL330 (datasheets/), un muslo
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
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("a_mirar", "encaja_con_a_mirar", True),
                         rec["mensaje"])
        d = rec["datos"]
        [mirar] = d["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["componente"]), ("ficha_sin_medir", "servo_rodilla"))
        self.assertIn("fijaciones.plato_1.posicion_mm", mirar["datos"])
        self.assertIn("actuador.eje.punto_mm", mirar["datos"])
        self.assertEqual(rec["mensaje"], "It fits, with things to review: 1. The first: " + mirar["texto"] + ".")
        self.assertEqual(d["choques"], [])
        self.assertEqual([p["libre"] for p in d["montaje"]], [True] * 4)
        self.assertTrue(all(u["alineada"] and u["largo"]["cabe"] for u in d["uniones"]))
        muslo_1 = una(d["uniones"], union="muslo_servo_1")["largo"]
        self.assertEqual((muslo_1["atraviesa_mm"], muslo_1["entra_mm"], muslo_1["tramo_libre_mm"]), (2.5, 7.5, 3.5))
        h = una(d["holguras"], nombre="muslo_tibia")
        self.assertEqual((h["medida_mm"], h["cumple"]), (0.5, True))
        self.assertLess(segundos, 60)

    def test_el_plato_y_la_tibia_giran_juntos_y_el_cuerpo_del_servo_se_queda_con_el_muslo(self):
        rec = self.rodilla()
        [b] = rec["datos"]["barrido"]
        self.assertEqual(b["mueven"], ["tibia", "servo_rodilla.salida", "servo_rodilla.apoyo", "tibia_plato_1",
                                       "tibia_plato_2", "tibia_plato_3", "tibia_plato_4"])
        self.assertEqual((b["primer_choque_positivo"], b["primer_choque_negativo"]), (None, None))
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-90, 90))

    def test_el_m2x6_del_plato_que_da_por_bueno_robotis_cabe_justo_en_los_3_mm_del_plano(self):
        # El plano dice «DP3.0 (Max.)» y el e-manual da por bueno un M2x6 con bastidor de 3 mm: entra 3 mm y caben 3.
        rec = self.rodilla(C.rodilla("M2x6"))
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar")
        plato_1 = una(rec["datos"]["uniones"], union="tibia_plato_1")["largo"]
        self.assertEqual((plato_1["atraviesa_mm"], plato_1["entra_mm"]), (3.0, 3.0))


class RodillaRota(C.ConCarpeta):
    def test_la_tibia_que_invade_el_cuerpo_del_servo_choca_montada(self):
        # una pata de x = -3 a 3, y = 8,2 a 12, z = 2 a 9,5, pegada al disco y al brazo
        rec = self.rodilla(tibia_=C.tibia(extra=C.caja(-3, 8.2, 2.0, 3, 12, 9.5)))
        self.assertEqual(rec["codigo"], "choque_montado", rec["mensaje"])
        ch = una(rec["datos"]["choques"], a="tibia", b="servo_rodilla.cuerpo", donde="montado")
        self.assertAlmostEqual(ch["volumen_mm3"], 6 * 1.3 * 1.5, places=4)      # x 6, y 8,2 a 9,5, z 2 a 3,5

    def test_un_tope_en_el_muslo_choca_al_girar_aunque_la_holgura_tambien_falle(self):
        # tope de x = -10 a -9, y = 0 a 3, z = 6 a 9,5; el brazo (|x| ≤ 4 en su sistema, z = 8 a 9,5) toca la esquina
        # (-9, 3): r = √90, a atan(9/3) = 71,57° de +y, cuando r · sen(71,57° − θ) = 4 → θ = 46,6°
        rec = self.rodilla(muslo_=C.muslo(extra=C.caja(-10, 0, 6.0, -9, 3, 9.5)))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_al_girar"), rec["mensaje"])
        b = rec["datos"]["barrido"][0]
        # C3-A: paso de serie 1,2° (arco de la punta ≤ 1 mm); a 46,8° solo roza (menos de 0,01 mm³: a mirar)
        self.assertEqual(b["paso_grados"], 1.2)
        self.assertEqual(b["primer_choque_positivo"]["angulo"], 48)
        self.assertEqual((b["primer_choque_positivo"]["a"], b["primer_choque_positivo"]["b"]), ("tibia", "muslo"))
        self.assertEqual(b["libre_hasta_grados"], 46.8)
        self.assertIsNone(b["primer_choque_negativo"])
        self.assertFalse(una(rec["datos"]["holguras"], nombre="muslo_tibia")["cumple"])

    def test_el_servo_que_entra_por_el_otro_lado_no_se_puede_montar(self):
        c = C.rodilla()
        c["montaje"][0]["direccion"] = [0, 0, -1]
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "no_se_puede_montar")
        self.assertEqual(rec["mensaje"], "It cannot be assembled in the declared order: at step muslo_al_servo, "
                                         "servo_rodilla.cuerpo collides with muslo 0.5 mm from its place.")

    def test_un_tornillo_del_muslo_tapado_por_la_tibia_no_se_puede_montar(self):
        c = C.rodilla()
        c["montaje"][1], c["montaje"][2] = c["montaje"][2], c["montaje"][1]      # la tibia antes que esos tornillos
        ancha = C.caja(-10, 0, 8.0, 10, 45, 9.5)                                # brazo que tapa las cabezas de arriba
        rec = self.rodilla(c, tibia_=C.tibia(extra=ancha))
        self.assertEqual(rec["codigo"], "no_se_puede_montar", rec["mensaje"])
        p = una(rec["datos"]["montaje"], paso="tornillos_del_muslo")
        self.assertEqual((p["libre"], p["choques"][0]["b"], p["choques"][0]["mm"]), (False, "tibia", 0.5))

    def test_un_muslo_mas_grueso_deja_0_3_mm_de_holgura_con_la_tibia(self):
        c = C.rodilla()
        for u in c["uniones"]:
            if u["id"].startswith("muslo_servo"):
                u["posicion_mm"][2] = 6.2
        rec = self.rodilla(c, muslo_=C.muslo(caja_muslo=(-10, -50, 3.5, 10, 10, 6.2)))
        self.assertEqual(rec["codigo"], "holgura_insuficiente")
        self.assertEqual(rec["mensaje"], "Clearance muslo_tibia measures 0.3 mm (as assembled) and its minimum is 0.5 "
                                         "mm.")

    def test_un_agujero_del_muslo_a_1_mm_de_su_fijacion_desalinea_el_tornillo(self):
        agujeros = ((9, 7.5),) + C.AGUJEROS_MUSLO[1:]
        rec = self.rodilla(muslo_=C.muslo(agujeros=agujeros))
        self.assertEqual(rec["codigo"], "union_desalineada")
        self.assertEqual(rec["mensaje"], "Screw muslo_servo_1 does not line up with its hole: it is 1 mm off the "
                                         "center of the hole of muslo.")

    def test_un_m2x8_en_el_plato_no_cabe(self):
        rec = self.rodilla(C.rodilla("M2x8"))
        self.assertEqual(rec["mensaje"], "Screw tibia_plato_1 (M2x8) does not fit: it goes 5 mm into servo_rodilla "
                                         "and 3 mm fit.")

    def test_un_m2x6_en_el_muslo_se_queda_en_el_tramo_libre(self):
        c = C.rodilla()
        for u in c["uniones"]:
            if u["id"].startswith("muslo_servo"):
                u["tornillo"]["designacion"] = "M2x6"
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "tornillo_no_cabe")
        self.assertEqual(rec["mensaje"], "Screw muslo_servo_1 (M2x6) does not fit: it goes 3.5 mm into servo_rodilla "
                                         "and does not get past the 3.5 mm of free stretch: it does not reach where "
                                         "it grips.")

    def test_sin_montaje_es_no_evaluable(self):
        c = C.rodilla()
        del c["montaje"]
        rec = self.rodilla(c)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "montaje_sin_declarar"))
        self.assertEqual(len(rec["datos"]["uniones"]), 8)

    def test_una_junta_que_no_gira_por_el_eje_del_servo_no_vale(self):
        c = C.rodilla()
        c["juntas"][0]["eje"]["punto_mm"] = [1, 0, 0]
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("the axis of its actuator servo_rodilla", rec["mensaje"])

    def test_la_tibia_atornillada_tambien_al_cuerpo_del_servo_deja_la_junta_sin_mover_nada(self):
        c = C.rodilla()
        extra = copy.deepcopy(next(u for u in c["uniones"] if u["id"] == "muslo_servo_1"))
        extra.update(id="tibia_al_cuerpo", une=["tibia", "servo_rodilla"])
        c["uniones"].append(extra)
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("joint rodilla moves nothing", rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
