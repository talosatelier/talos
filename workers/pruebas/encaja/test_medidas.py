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
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("pasa", "encaja", True), rec["mensaje"])
        self.assertEqual(rec["mensaje"], "It fits: no collisions as assembled or when turning; free assembly steps: "
                                         "2; clearances met: 1.")
        d = rec["datos"]
        self.assertEqual((d["choques"], d["a_mirar"], d["barrido"]), ([], [], []))
        self.assertEqual([p["libre"] for p in d["montaje"]], [True, True])
        u = una(d["uniones"], union="t1")
        self.assertTrue(u["alineada"])
        self.assertEqual([(a["pieza"], a["pasa"]) for a in u["agujeros"]], [("arriba", True), ("abajo", True)])
        self.assertEqual(una(d["holguras"], nombre="placas")["medida_mm"], 0.0)
        self.assertIn("cabeza_tornillo_diametro", rec["umbrales"])
        self.assertEqual(rec["umbrales"]["holgura_placas_mm"]["origen"], "propuesta")

    def test_un_tornillo_en_su_agujero_del_mismo_diametro_no_es_choque(self):
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], 2.0)
        c, _ = C.dos_piezas()
        rec = self.encaja(c, {"piezas/abajo.step": placa.val(), "piezas/arriba.step": placa.val()})
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        self.assertTrue(all(a["volumen_comun_mm3"] == 0 for a in rec["datos"]["uniones"][0]["agujeros"]))


class ChoqueMontado(C.ConCarpeta):
    def test_dos_cajas_que_se_solapan_2_x_3_x_4_chocan_con_24_mm3(self):
        c = C.conjunto([C.pieza("a"), C.pieza("b", (8, 7, 6))])
        rec = self.encaja(c, {"piezas/a.step": C.caja(0, 0, 0, 10, 10, 10).val(),
                              "piezas/b.step": C.a_su_sistema(C.caja(8, 7, 6, 20, 20, 20), (8, 7, 6))})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_montado"))
        self.assertEqual(rec["mensaje"], "Collision as assembled: a with b, 24 mm³ in common.")
        [ch] = rec["datos"]["choques"]
        self.assertEqual((ch["a"], ch["b"], ch["donde"]), ("a", "b", "montado"))
        self.assertAlmostEqual(ch["volumen_mm3"], 2 * 3 * 4, places=6)
        self.assertFalse(rec["completo"])                 # sin montaje no se miró si se monta

    def test_caras_en_contacto_no_son_choque_y_sin_union_ni_holgura_quedan_a_mirar(self):
        c = C.conjunto([C.pieza("a"), C.pieza("b", (10, 0, 0))])
        rec = self.encaja(c, {"piezas/a.step": C.caja(0, 0, 0, 10, 10, 10).val(),
                              "piezas/b.step": C.caja(0, 0, 0, 10, 10, 10).val()})
        self.assertEqual(rec["datos"]["choques"], [])
        self.assertEqual(rec["codigo"], "montaje_sin_declarar")
        tipos = [x["tipo"] for x in rec["datos"]["a_mirar"]]
        self.assertEqual(tipos, ["cuerpo_sin_union", "cuerpo_sin_union", "par_cercano_sin_holgura"])
        self.assertEqual(rec["datos"]["a_mirar"][2]["distancia_mm"], 0.0)

    def test_la_cabeza_de_un_tornillo_que_pisa_otra_pieza_es_choque_montado(self):
        c, solidos = C.dos_piezas()
        c["piezas"].append(C.pieza("tapa", (-10, -10, 6.5)))
        solidos["piezas/tapa.step"] = C.caja(0, 0, 0, 20, 20, 2).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "choque_montado")
        ch = una(rec["datos"]["choques"], a="tapa")
        self.assertEqual(ch["b"], "t1")
        # cabeza Ø4 de z = 6 a 7,6 dentro de la tapa (z ≥ 6,5): π · 2² · 1,1
        self.assertAlmostEqual(ch["volumen_mm3"], math.pi * 4 * 1.1, places=4)


class Tornillos(C.ConCarpeta):
    def bloque(self, designacion: str, tramo_libre=None, profundidad: float = 3, posicion=(0, 0, 3), eje=(0, 0, -1),
               agujero: float = C.AGUJERO, rosca: str = "M2", cambiar=None, validar: bool = True) -> dict:
        """Una placa de 3 mm (z = 0 a 3) sobre un bloque comprado con una fijación en (0, 0, 0) hacia −z; el tornillo
        atraviesa la placa y rosca en el bloque."""
        fij = {"id": "f1", "posicion": (0, 0, 0), "profundidad": profundidad}
        if tramo_libre is not None:
            fij["tramo_libre"] = tramo_libre
        ficha = C.ficha_bloque(fijaciones=[fij])
        ficha["fijaciones"][0]["rosca"]["designacion"]["valor"] = rosca
        if cambiar is not None:
            cambiar(ficha["fijaciones"][0]["rosca"])
        c = C.conjunto([C.pieza("placa", (-5, -5, 0))], base="placa",
                       componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                     "colocacion": {"posicion_mm": [0, 0, 0]}}],
                       uniones=[C.tornillo("t1", ["placa", "bloque"], designacion, posicion, eje, fijacion="f1",
                                           rosca_en="metal")],
                       montaje=[{"paso": "poner_bloque", "mueve": ["bloque"], "direccion": [0, 0, 1],
                                 "recorrido_mm": 20},
                                {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
        placa = C.con_agujeros(C.caja(-5, -5, 0, 5, 5, 3), [(0, 0)], agujero)
        return self.encaja(c, {"piezas/placa.step": C.a_su_sistema(placa, (-5, -5, 0))},
                           {"fichas/bloque.json": ficha}, nombre=f"t{len(list(self.t.iterdir()))}", validar=validar)

    def test_un_m2x6_en_una_placa_de_3_sobre_3_de_rosca_encaja(self):
        rec = self.bloque("M2x6")
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        largo = rec["datos"]["uniones"][0]["largo"]
        self.assertEqual((largo["atraviesa_mm"], largo["entra_mm"], largo["cabe"]), (3.0, 3.0, True))

    def test_un_m2x8_que_entra_5_mm_donde_caben_3_no_cabe(self):
        rec = self.bloque("M2x8")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_cabe"))
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x8) does not fit: it goes 5 mm into bloque and 3 mm fit.")
        largo = rec["datos"]["uniones"][0]["largo"]
        self.assertEqual((largo["largo_mm"], largo["atraviesa_mm"], largo["entra_mm"], largo["profundidad_util_mm"]),
                         (8.0, 3.0, 5.0, 3))
        self.assertEqual(rec["datos"]["choques"], [])     # la punta en la envolvente del bloque no es un choque

    def test_medio_milimetro_de_mas_en_el_largo_ya_no_cabe(self):
        # mata el mutante m2 (1 mm de tolerancia en el largo): un M2x6,5 entra 3,5 mm donde caben 3
        rec = self.bloque("M2x6.5")
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x6.5) does not fit: it goes 3.5 mm into bloque and 3 mm fit.")

    def test_un_tornillo_inclinado_con_la_cabeza_en_la_recta_y_la_punta_fuera_esta_desalineado(self):
        # mata el mutante m6 (el desvío solo en el punto bajo la cabeza): la punta, a 6 mm, se va 0,3 mm de la recta.
        # La cabeza, 0,2 mm por encima de la placa para que su canto inclinado no la pise (sería choque_montado)
        rec = self.bloque("M2x6", posicion=(0, 0, 3.2), eje=(0.05, 0, -1))
        self.assertEqual(rec["codigo"], "union_desalineada", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: it is 0.3 mm off the line of "
                                         "fixing f1 of bloque.")
        self.assertTrue(rec["datos"]["uniones"][0]["agujeros"][0]["pasa"])

    def test_un_tornillo_que_no_pasa_del_tramo_libre_o_no_llega_no_cabe(self):
        rec = self.bloque("M2x5", tramo_libre=2)
        self.assertEqual(rec["codigo"], "tornillo_no_cabe")
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x5) does not fit: it goes 2 mm into bloque and does not get "
                                         "past the 2 mm of free stretch: it does not reach where it grips.")
        rec = self.bloque("M2x3")
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x3) does not fit: it does not go into bloque: it stays 0 mm "
                                         "short of its face.")

    def test_un_tornillo_fuera_de_la_recta_de_su_fijacion_esta_desalineado(self):
        # el agujero de la placa es de Ø2,4: el vástago corrido 0,15 mm pasa por él, pero no por la fijación
        rec = self.bloque("M2x6", posicion=(0.15, 0, 3))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "union_desalineada"))
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: it is 0.15 mm off the line of "
                                         "fixing f1 of bloque.")
        u = rec["datos"]["uniones"][0]
        self.assertAlmostEqual(u["desvio_mm"], 0.15, places=6)
        self.assertTrue(u["agujeros"][0]["pasa"])

    def test_un_vastago_que_pisa_la_pared_de_su_agujero_esta_desalineado_y_dice_cuanto(self):
        c, solidos = C.dos_piezas()
        c["uniones"][0]["posicion_mm"] = [0.5, 0, 6]
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "union_desalineada")
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: it is 0.5 mm off the center of the "
                                         "hole of arriba.")
        aguj = rec["datos"]["uniones"][0]["agujeros"]
        self.assertEqual([(a["pieza"], a["pasa"], a["desvio_mm"], a["diametro_mm"]) for a in aguj],
                         [("arriba", False, 0.5, 2.4), ("abajo", False, 0.5, 2.4)])

    def test_un_agujero_menor_que_el_tornillo_lo_dice_con_los_dos_diametros(self):
        rec = self.bloque("M2x6", agujero=1.8)
        self.assertEqual(rec["codigo"], "union_desalineada")
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: the hole of placa measures Ø1.8 mm "
                                         "and the screw Ø2 mm.")

    def test_un_tornillo_que_entra_al_reves_que_su_fijacion_lo_dice(self):
        rec = self.bloque("M2x6", posicion=(0, 0, -3), eje=(0, 0, 1))
        self.assertEqual(rec["codigo"], "union_desalineada")
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: it goes in the opposite way to "
                                         "fixing f1 of bloque.")
        self.assertTrue(rec["datos"]["uniones"][0]["sentido_contrario"])

    def test_un_m3_en_una_fijacion_de_m2_de_la_ficha_no_cabe(self):
        rec = self.bloque("M3x6", agujero=3.4, rosca="M2 autorroscante")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_cabe"))
        self.assertEqual(rec["mensaje"], "Screw t1 (M3x6) does not fit: fixing f1 of bloque is M2 (the datasheet says "
                                         "“M2 autorroscante”) and the screw is M3.")
        rosca = rec["datos"]["uniones"][0]["rosca"]
        self.assertEqual((rosca["ficha"], rosca["metrica_ficha"], rosca["metrica_tornillo"], rosca["cabe"]),
                         ("M2 autorroscante", 2.0, 3.0, False))

    def test_una_rosca_de_la_ficha_sin_metrica_no_se_compara(self):
        # C3-A: ya no pasa limpio (hallazgo 4): sin métrica legible queda a mirar, con la unión y el texto de la ficha
        rec = self.bloque("M2x6", rosca="autorroscante para plástico")
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        rosca = rec["datos"]["uniones"][0]["rosca"]
        self.assertEqual((rosca["metrica_ficha"], rosca["cabe"]), (None, True))
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["union"], mirar["ficha"]),
                         ("rosca_sin_metrica", "t1", "autorroscante para plástico"))

    def test_una_rosca_que_no_nombra_metrica_o_sin_designacion_con_un_m3_queda_a_mirar(self):
        for nombre, cambiar, texto in (("texto", None, "rosca de 2 mm"),
                                       ("sin_clave", lambda r: r.pop("designacion"), None)):
            with self.subTest(nombre):
                rec = self.bloque("M3x6", agujero=3.4, rosca="rosca de 2 mm", cambiar=cambiar, validar=False)
                self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
                [mirar] = rec["datos"]["a_mirar"]
                self.assertEqual((mirar["tipo"], mirar["union"], mirar["ficha"]), ("rosca_sin_metrica", "t1", texto))

    def test_una_designacion_de_rosca_sin_valor_es_ficha_incompleta(self):
        def nula(r):
            r["designacion"] = {"valor": None, "estado": "no_publicado", "nota": "sin dato"}
        rec = self.bloque("M3x6", agujero=3.4, cambiar=nula)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "ficha_incompleta"), rec["mensaje"])
        self.assertEqual(rec["mensaje"], "The datasheet of bloque is missing a value this command needs: the thread "
                                         "designation of fixing f1 (no_publicado).")

    def test_una_ficha_que_nombra_dos_metricas_admite_cualquiera(self):
        rec = self.bloque("M2.5x6", agujero=2.9, rosca="M2/M2.5")
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        self.assertTrue(rec["datos"]["uniones"][0]["rosca"]["cabe"])
        rec = self.bloque("M3x6", agujero=3.4, rosca="M2/M2.5")
        self.assertEqual(rec["codigo"], "tornillo_no_cabe", rec["mensaje"])

    def test_una_fijacion_de_paso_sin_rosca_con_un_tornillo_que_no_va_con_tuerca_no_cabe(self):
        def paso(r):
            r["tipo"] = "paso"
        rec = self.bloque("M2x6", cambiar=paso)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "tornillo_no_cabe"), rec["mensaje"])
        self.assertEqual(rec["mensaje"], "Screw t1 (M2x6) does not fit: fixing f1 of bloque is a clearance hole, "
                                         "without a thread: it needs a nut.")

    def test_una_pieza_sin_agujero_dice_que_no_lo_hay(self):
        c, solidos = C.dos_piezas()
        solidos["piezas/arriba.step"] = C.caja(-10, -10, 0, 10, 10, 3).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "union_desalineada")
        self.assertEqual(rec["mensaje"], "Screw t1 does not line up with its hole: there is no hole in arriba for it "
                                         "to go through.")


class Holguras(C.ConCarpeta):
    def test_una_holgura_de_0_3_mm_se_mide_0_3_y_no_llega_a_su_minimo(self):
        c, solidos = C.dos_piezas()
        c["piezas"].append(C.pieza("vecina", (10.3, -10, 0)))
        c["holguras"].append({"nombre": "a_la_vecina", "entre": ["abajo", "vecina"], "minimo_mm": 0.5,
                              "origen": "regla_de_ale", "detalle_origen": "FDM: 0,5 mm"})
        solidos["piezas/vecina.step"] = C.caja(0, 0, 0, 5, 20, 3).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "holgura_insuficiente")
        self.assertEqual(rec["mensaje"], "Clearance a_la_vecina measures 0.3 mm (as assembled) and its minimum is 0.5 "
                                         "mm.")
        h = una(rec["datos"]["holguras"], nombre="a_la_vecina")
        self.assertAlmostEqual(h["medida_mm"], 0.3, places=6)
        self.assertEqual((h["cumple"], h["junta"]), (False, None))
        self.assertEqual(rec["umbrales"]["holgura_a_la_vecina_mm"],
                         {"valor": 0.5, "unidad": "mm", "origen": "regla_de_ale", "detalle_origen": "FDM: 0,5 mm"})

    def test_la_precedencia_da_el_choque_pero_los_datos_llevan_tambien_la_holgura_corta(self):
        c, solidos = C.dos_piezas()
        c["piezas"] += [C.pieza("vecina", (10.3, -10, 0)), C.pieza("intrusa", (-12, -12, 0))]
        c["holguras"].append({"nombre": "a_la_vecina", "entre": ["abajo", "vecina"], "minimo_mm": 0.5,
                              "origen": "regla_de_ale"})
        solidos["piezas/vecina.step"] = C.caja(0, 0, 0, 5, 20, 3).val()
        solidos["piezas/intrusa.step"] = C.caja(0, 0, 0, 4, 4, 3).val()          # 2 × 2 × 3 dentro de abajo
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "choque_montado")
        self.assertAlmostEqual(una(rec["datos"]["choques"], b="intrusa")["volumen_mm3"], 12, places=6)
        self.assertFalse(una(rec["datos"]["holguras"], nombre="a_la_vecina")["cumple"])


# El brazo: caja de x = 0 a 40, |y| ≤ 2, z = 0 a 10, girando alrededor del eje z por el origen. El tope: x = 20 a 30,
# y = 10 a 20. El canto y = +2 del brazo toca primero la esquina (30, 10): r = √1000, φ = atan(10/30) y la toca cuando
# r · sen(φ − θ) = 2, θ = φ − asen(2/r) = 14,809°.
ANGULO_TOPE = math.degrees(math.atan2(10, 30) - math.asin(2 / math.sqrt(1000)))


def brazo_y_tope(limites=(-90, 90)) -> tuple:
    c = C.conjunto([C.pieza("tope", (20, 10, 0)), C.pieza("brazo", (0, -2, 0))],
                   juntas=[{"id": "codo", "tipo": "giro", "padre": "tope", "hijo": "brazo",
                            "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": list(limites)}])
    return c, {"piezas/tope.step": C.caja(0, 0, 0, 10, 10, 10).val(),
               "piezas/brazo.step": C.caja(0, 0, 0, 40, 4, 10).val()}


class Barrido(C.ConCarpeta):
    def test_el_brazo_choca_con_el_tope_en_el_primer_paso_despues_del_angulo_calculado(self):
        self.assertAlmostEqual(ANGULO_TOPE, 14.809, places=3)
        rec = self.encaja(*brazo_y_tope())
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_al_girar"))
        # C3-A: el paso de serie es el que deja el arco de la punta ≤ 1 mm: la esquina (40, ±2) a 40,05 mm → 1,4°
        self.assertEqual(rec["mensaje"], "Collision when turning codo: brazo with tope at 15.4°. Free from -90° to "
                                         "14°.")
        [b] = rec["datos"]["barrido"]
        ang = b["primer_choque_positivo"]["angulo"]
        self.assertTrue(ANGULO_TOPE <= ang <= ANGULO_TOPE + 1.4, ang)
        self.assertIsNone(b["primer_choque_negativo"])
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"], b["paso_grados"]), (-90, 14, 1.4))
        self.assertEqual(b["angulos_mirados"], 131)
        self.assertAlmostEqual(b["arco_max_mm"], math.hypot(40, 2) * math.radians(1.4), places=5)
        self.assertEqual(b["mueven"], ["brazo"])
        self.assertEqual(una(rec["datos"]["choques"], donde="barrido")["angulo"], 15.4)

    def test_con_paso_de_2_grados_el_primer_choque_es_a_16(self):
        rec = self.encaja(*brazo_y_tope(), parametros={"paso_grados": 2})
        self.assertEqual(rec["datos"]["barrido"][0]["primer_choque_positivo"]["angulo"], 16)
        self.assertEqual(rec["umbrales"]["paso_grados"]["origen"], "peticion")

    def test_dentro_de_limites_que_no_llegan_al_tope_no_choca(self):
        rec = self.encaja(*brazo_y_tope((-90, 14)))
        self.assertEqual(rec["datos"]["barrido"][0]["primer_choque_positivo"], None)
        self.assertEqual(rec["datos"]["barrido"][0]["libre_hasta_grados"], 14)
        self.assertNotEqual(rec["codigo"], "choque_al_girar")

    def test_una_holgura_que_solo_falla_al_girar_dice_a_cuantos_grados(self):
        c, solidos = brazo_y_tope((-90, 10))
        c["holguras"] = [{"nombre": "brazo_tope", "entre": ["brazo", "tope"], "minimo_mm": 3, "origen": "propuesta"}]
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "holgura_insuficiente", rec["mensaje"])
        h = rec["datos"]["holguras"][0]
        self.assertEqual((h["montado_mm"], h["junta"], h["angulo"]), (8, "codo", 10))
        # a 10° el canto del brazo pasa a r · sen(φ − 10°) − 2 de la esquina (30, 10): 2,639 mm
        r, phi = math.sqrt(1000), math.atan2(10, 30)
        self.assertAlmostEqual(h["medida_mm"], r * math.sin(phi - math.radians(10)) - 2, places=3)
        self.assertEqual(rec["mensaje"], "Clearance brazo_tope measures 2.639 mm (at 10°) and its minimum is 3 mm.")

    def test_la_holgura_baja_al_girar_por_un_dedo_aunque_el_resto_del_brazo_quede_lejos_a_lo_largo_del_eje(self):
        # C3-A3: el brazo es una placa por encima del tope (z = 16,3 a 20: a 6,3 mm de él a lo largo del eje en
        # cualquier ángulo) y un dedo x = 35 a 40, |y| ≤ 2, z = 0 a 16,3 que baja a la altura del tope (x = 30 a 45,
        # y = 8 a 18, z = 0 a 10). Montado, el dedo está a 6 mm; a 0,4° su esquina (40, 2) sube a
        # 40 · sen 0,4° + 2 · cos 0,4° y queda a 8 menos eso: 5,7208 mm. Solo el dedo puede bajar la holgura, pero la baja.
        brazo = C.caja(35, -2, 0, 40, 2, 16.3).union(C.caja(0, -10, 16.3, 40, 10, 20))
        c = C.conjunto([C.pieza("tope", (30, 8, 0)), C.pieza("brazo")],
                       juntas=[{"id": "codo", "tipo": "giro", "padre": "tope", "hijo": "brazo",
                                "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [-90, 0.4]}],
                       holguras=[{"nombre": "dedo_tope", "entre": ["brazo", "tope"], "minimo_mm": 5,
                                  "origen": "propuesta"}])
        rec = self.encaja(c, {"piezas/tope.step": C.caja(0, 0, 0, 15, 10, 10).val(), "piezas/brazo.step": brazo.val()})
        h = una(rec["datos"]["holguras"], nombre="dedo_tope")
        self.assertEqual((h["montado_mm"], h["junta"], h["angulo"], h["cumple"]), (6, "codo", 0.4, True))
        a = math.radians(0.4)
        self.assertAlmostEqual(h["medida_mm"], 8 - (40 * math.sin(a) + 2 * math.cos(a)), places=5)

    def test_girar_el_hijo_no_mueve_el_padre(self):
        c, solidos = brazo_y_tope()
        base = self.t / "base"
        base.mkdir()
        trabajo = C.montar(self.lanzar, base, self.escribir(c, solidos))
        m = OP._leer(S, G, OP.peticion.leer(trabajo, base))
        self.assertEqual(m.moviles["codo"], {"brazo"})
        antes = {n: G.caja_exacta(cu.forma) for n, cu in m.cuerpos.items()}
        datos = {"choques": [], "barrido": []}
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
                       montaje=[{"paso": "meterla", "mueve": ["dentro"], "direccion": list(direccion),
                                 "recorrido_mm": recorrido}])
        return self.encaja(c, {"piezas/caja.step": caja.val(), "piezas/dentro.step": C.caja(0, 0, 0, 10, 10, 8).val()},
                           nombre=f"t{len(list(self.t.iterdir()))}")

    def test_la_pieza_encerrada_no_sale_hacia_arriba_y_choca_con_el_techo_a_1_5_mm(self):
        rec = self.encerrada((0, 0, -1))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "no_se_puede_montar"))
        self.assertEqual(rec["mensaje"], "It cannot be assembled in the declared order: at step meterla, dentro "
                                         "collides with caja 1.5 mm from its place.")
        [p] = rec["datos"]["montaje"]
        self.assertEqual((p["libre"], p["recorrido_corto"], p["choques"][0]["mm"]), (False, False, 1.5))
        self.assertEqual(una(rec["datos"]["choques"], donde="montaje")["paso"], "meterla")

    def test_la_misma_pieza_sale_por_el_lado_abierto(self):
        rec = self.encerrada((-1, 0, 0))
        self.assertEqual(rec["datos"]["montaje"][0]["libre"], True)
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar")                 # dos cuerpos sin unión
        self.assertEqual([x["tipo"] for x in rec["datos"]["a_mirar"]], ["cuerpo_sin_union", "cuerpo_sin_union"])

    def test_un_recorrido_que_la_deja_en_el_hueco_abierto_sin_tocar_nada_ya_cuenta_como_fuera(self):
        # C3-A (hallazgo 8): el final del recorrido se mira con la caja de lo movido contra la FORMA de lo que sigue
        # puesto. A 5 mm, la pieza sigue en el hueco abierto de la caja, pero sin tocarla: libre (hasta C3-A, «recorrido
        # corto» por caja contra caja). El recorrido corto de verdad: test_roces.LibreAlFinal (un pasador en su agujero)
        rec = self.encerrada((-1, 0, 0), recorrido=5)
        p = rec["datos"]["montaje"][0]
        self.assertEqual((p["libre"], p["recorrido_corto"]), (True, False), rec["mensaje"])
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar")                 # dos cuerpos sin unión

    def test_sin_montaje_o_con_algo_fuera_de_todo_paso_es_montaje_sin_declarar_con_lo_demas_medido(self):
        c, solidos = C.dos_piezas()
        sin = copy.deepcopy(c)
        del sin["montaje"]
        rec = self.encaja(sin, solidos, nombre="sin")
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("no_evaluable", "montaje_sin_declarar",
                                                                              False))
        self.assertEqual(len(rec["datos"]["uniones"]), 1)
        self.assertEqual(len(rec["datos"]["holguras"]), 1)
        self.assertEqual((rec["datos"]["montaje"], rec["datos"]["fuera_de_montaje"]), ([], ["arriba", "t1"]))
        falta = copy.deepcopy(c)
        falta["montaje"] = falta["montaje"][:1]
        rec = self.encaja(falta, solidos, nombre="falta")
        self.assertEqual(rec["codigo"], "montaje_sin_declarar")
        self.assertEqual(rec["datos"]["fuera_de_montaje"], ["t1"])
        self.assertEqual([p["paso"] for p in rec["datos"]["montaje"]], ["placa_de_arriba"])

    def test_un_tornillo_que_sigue_puesto_no_deja_sacar_las_placas(self):
        c, solidos = C.dos_piezas()
        c["montaje"].reverse()                     # el tornillo antes que la placa de arriba
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "no_se_puede_montar")
        self.assertEqual(rec["datos"]["montaje"][0]["paso"], "tornillo")
        self.assertEqual(rec["datos"]["montaje"][1]["libre"], False)


if __name__ == "__main__":
    unittest.main()
