"""Que el tornillo sujete lo que dice que une (revisión C3-R, hallazgos 1 a 4 y los mutantes m1, m2 y m6): el eje
pasa por un agujero de cada pieza que atraviesa, la cabeza no se cuela por el agujero y apoya en la primera pieza; el
largo se mide también sin fijación de ficha (con tuerca, el grueso más la tuerca supuesta; en plástico, la punta dentro
de la pieza donde rosca); y la rosca de la ficha se lee entera (nula, ilegible, de paso, varias métricas). Un componente
comprado bajo la cabeza o en medio (encargo 4) nunca da «sujeta»: su ficha no dice los agujeros. Cada recibo, validado
contra contratos/."""

from __future__ import annotations

import math
import unittest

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
        self.assertTrue(rec["mensaje"].startswith("El tornillo t1 no sujeta arriba: no pasa por ella: el eje queda a "
                                                  "56,56"), rec["mensaje"])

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
        self.assertEqual(rec["mensaje"], "El tornillo t1 no sujeta placa: no pasa por ella: el eje queda a 10 mm.")

    def test_un_agujero_de_5_con_la_cabeza_supuesta_de_4_deja_colar_la_cabeza(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6), diametro=5.0))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo t1 no sujeta arriba: la cabeza (Ø4) se cuela por su agujero de "
                                         "Ø5.")
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertEqual((u["cabeza"]["diametro_mm"], una(u["agujeros"], pieza="arriba")["agujero_d_mm"]), (4.0, 5.0))

    def test_una_cabeza_2_mm_por_encima_de_la_placa_no_apoya(self):
        rec = self.encaja(*con_tornillo("M2x10", (0, 0, 8)))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo t1 no sujeta arriba: la cabeza queda a 2 mm de ella: no apoya.")
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertEqual((u["cabeza"]["a_la_pieza_mm"], u["sujeta"]), (2.0, False))

    def test_la_cabeza_en_el_aire_de_un_m2x8_en_el_plato_falla_por_la_cabeza_y_el_largo_dice_lo_que_mide(self):
        c = C.rodilla("M2x8")
        for u in c["uniones"]:
            if u["id"].startswith("tibia_plato"):
                u["posicion_mm"][2] += 2.0
        rec = self.rodilla(c)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo tibia_plato_1 no sujeta tibia: la cabeza queda a 2 mm de ella: "
                                         "no apoya.")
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
        self.assertEqual(rec["mensaje"], "El tornillo t1 (M2x6) no cabe: atraviesa 6 mm y con la tuerca supuesta "
                                         "(1,6 mm) hacen falta 7,6 mm.")
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual({k: largo[k] for k in ("largo_mm", "rosca_en", "atraviesa_mm", "tuerca_alto_mm",
                                                 "hace_falta_mm", "cabe")},
                         {"largo_mm": 6.0, "rosca_en": "tuerca", "atraviesa_mm": 6.0, "tuerca_alto_mm": 1.6,
                          "hace_falta_mm": 7.6, "cabe": False})
        self.assertIn("la tuerca: ni su sitio ni el hueco para la llave", rec["alcance"]["no_cubre"])

    def test_un_m2x3_con_tuerca_mas_corto_que_las_placas_tampoco_cabe(self):
        rec = self.encaja(*con_tornillo("M2x3", (0, 0, 6)))
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])
        self.assertIn("hacen falta 7,6 mm", rec["mensaje"])

    def test_un_m2x8_con_tuerca_en_6_mm_de_placas_cabe(self):
        rec = self.encaja(*con_tornillo("M2x8", (0, 0, 6)))
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        largo = una(rec["datos"]["uniones"], union="t1")["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["hace_falta_mm"], largo["cabe"]), (6.0, 7.6, True))

    def test_un_m2x4_en_plastico_que_no_llega_a_la_pieza_donde_rosca_no_cabe(self):
        rec = self.encaja(*con_tornillo("M2x4", (0, 0, 13), rosca_en="plastico", grosor_arriba=10))
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo t1 (M2x4) no cabe: no llega a abajo: le faltan 6 mm.")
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
        self.assertEqual(mirar["texto"], "el tornillo t1 asoma 2 mm por el otro lado de abajo")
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
        self.assertEqual(mirar["texto"], "el largo del tornillo t1 no se ha comprobado: bloque es un componente "
                                         "comprado y la unión no nombra su fijación: no se sabe dónde rosca")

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
        self.assertEqual(mirar["texto"], "el tornillo t1 pasa por una ranura abierta de arriba (2,4 mm de ancho): "
                                         "puede salirse de lado")

    def test_una_u_de_5_mm_deja_colar_la_cabeza_de_4(self):
        u = C.caja(-10, -10, 0, 10, 10, 3).cut(C.caja(0, -2.5, -1, 11, 2.5, 4)).cut(C.cilindro(0, 0, -1, 4, 2.5))
        rec = self.encaja(*placa_de_arriba(u))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo t1 no sujeta arriba: la cabeza (Ø4) se cuela por su ranura "
                                         "abierta de 5 mm.")

    def test_un_tornillo_junto_a_un_canto_recto_no_sujeta(self):
        # las dos placas acaban en x = 10 y el eje va en x = 11,5: material solo a un lado
        c, solidos = con_tornillo("M2x8", (11.5, 0, 6))
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "El tornillo t1 no sujeta arriba: no pasa por ella: el eje queda a 1,5 mm.")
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
        self.assertTrue(any("16 direcciones" in x and "ranuras curvas" in x for x in no_cubre), no_cubre)
        [guia] = [x for x in no_cubre if "agujero guía" in x]
        self.assertIn("plástico", guia)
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
        self.assertIn("más finos que el tramo", no_cubre)
        self.assertIn("juntas a 0°", no_cubre)



def con_componente(z_cabeza: float = 8, designacion: str = "M2x6", *, posicion=(0, 0), cabeza: str = "alomada",
                   tapa: bool = False, ficha: dict | None = None) -> tuple:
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
    t = C.tornillo("t1", une, designacion, (x, y, z_cabeza), rosca_en="plastico")
    t["tornillo"]["cabeza"] = cabeza
    c = C.conjunto(piezas, base="bloque", uniones=[t],
                   componentes=[{"id": "placa", "ficha": "fichas/placa.json", "colocacion": {"posicion_mm": [0, 0, 6]}}],
                   montaje=[{**p, "direccion": [0, 0, -1], "recorrido_mm": 20}
                            for p in (*montaje, {"paso": "poner_t1", "mueve": ["t1"]})])
    return c, solidos, {"fichas/placa.json": ficha or C.ficha_bloque((-10, -10, 0), (10, 10, 2))}


class SobreUnComponente(C.ConCarpeta):
    """La ficha da las formas macizas de un componente comprado, sin sus agujeros: con uno bajo la cabeza o en medio no se
    puede decir que el tornillo sujeta. Lo que sí se mide contra esas formas, se mide."""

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
        self.assertIn("macizas", u["no_sujeta"]["motivo"])
        self.assertEqual(u["hueco_mm"], 0.0)
        x = self.sin_comprobar(rec)
        self.assertEqual((x["union"], x["componente"], x["metida_mm"]), ("t1", "placa", 0.0))
        self.assertEqual(x["texto"], "no se ha comprobado que el tornillo t1 sujete placa: las formas de su ficha son "
                                     "macizas y no dicen si ahí tiene un agujero ni de qué tamaño; la cabeza apoya en "
                                     "ellas. A mirar en el componente: que el M2 pase y que la cabeza (Ø4 mm) no se cuele")
        self.assertEqual([a["tipo"] for a in rec["datos"]["a_mirar"]], ["agujero_sin_comprobar"])

    def test_la_cabeza_2_mm_por_encima_de_la_placa_comprada_no_apoya(self):
        rec, u = self.de(10, "M2x8")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_sujeta"), rec["mensaje"])
        self.assertIs(u["sujeta"], False)
        self.assertEqual(u["cabeza"]["a_la_pieza_mm"], 2.0)
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "la cabeza queda a 2 mm de las formas de su ficha: "
                                                                      "no apoya"})

    def test_la_cabeza_que_toca_un_resalte_de_lado_con_2_mm_de_aire_debajo_no_apoya(self):
        ficha = C.ficha_bloque((-10, -10, 0), (10, 10, 2))
        ficha["formas"].append({**ficha["formas"][0], "min": [2, -10, 2], "max": [10, 10, 8]})
        rec, u = self.de(10, "M2x8", ficha=ficha)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["cabeza"]["a_la_pieza_mm"], 0.0)          # toca el resalte (x = 2), no la placa de debajo
        self.assertIn("la cabeza queda a 2 mm de las formas de su ficha", u["no_sujeta"]["motivo"])

    def test_la_cabeza_metida_1_mm_en_la_placa_maciza_dice_cuanto(self):
        rec, u = self.de(7, "M2x6")
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        x = self.sin_comprobar(rec)
        self.assertEqual(x["metida_mm"], 1.0)
        self.assertIn("la cabeza queda metida 1 mm en ellas: o ahí hay un rebaje que la ficha no dibuja, o choca", x["texto"])

    def test_sin_nada_del_componente_bajo_la_cabeza_no_sujeta(self):
        rec, u = self.de(posicion=(13, 0))
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "no pasa por ella: el eje queda a 3 mm de las formas "
                                                                      "de su ficha"})

    def test_la_cabeza_que_pisa_el_canto_de_la_placa_queda_a_mirar_con_su_eje_fuera(self):
        rec, u = self.de(posicion=(11, 0))
        self.assertIsNot(u["sujeta"], True)
        self.assertIn("el eje queda a 1 mm de ellas", self.sin_comprobar(rec)["texto"])

    def test_una_cabeza_avellanada_sobre_un_componente_tampoco_dice_que_sujeta(self):
        rec, u = self.de(cabeza="avellanada")
        self.assertEqual(rec["veredicto"], "a_mirar", rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        self.assertEqual(sorted(a["tipo"] for a in rec["datos"]["a_mirar"]), ["agujero_sin_comprobar", "cabeza_sin_modelar"])
        self.assertNotIn("apoya en ellas", self.sin_comprobar(rec)["texto"])

    def test_un_componente_en_medio_tampoco_dice_que_sujeta(self):
        rec, u = self.de(11, "M2x10", tapa=True)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        self.assertIsNone(u["sujeta"])
        self.assertEqual(u["cabeza"]["a_la_pieza_mm"], 0.0)          # la cabeza apoya en la tapa impresa
        x = self.sin_comprobar(rec)
        self.assertEqual((x["componente"], x["metida_mm"]), ("placa", None))
        self.assertNotIn("cabeza", x["texto"])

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
                         [("separador", 0.0), ("placa", None)])
        self.assertEqual(una(rec["datos"]["uniones"], union="t1")["no_sujeta"]["pieza"], "separador")

    def test_un_tornillo_que_no_llega_al_componente_de_en_medio_no_lo_sujeta(self):
        rec, u = self.de(11, "M2x2", tapa=True)
        self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])
        self.assertEqual(u["no_sujeta"], {"pieza": "placa", "motivo": "no llega a ella: le faltan 1 mm"})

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
        self.assertEqual(x["texto"], "la ficha de servo no dibuja su salida, donde rosca el tornillo t1, así que no se ha "
                                     "medido el hueco que cierra el tornillo al apretar")


if __name__ == "__main__":
    unittest.main()
