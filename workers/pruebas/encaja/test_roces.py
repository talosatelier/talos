"""Lo que roza sin llegar a chocar (revisión C3-R, hallazgos 5 a 8): un volumen común por debajo de la tolerancia de
choque, el aire de lo que se mueve en cada paso de montaje, el aire al girar sin holgura declarada, el barrido con su
arco máximo y el final del recorrido mirado contra la forma de lo que sigue puesto. Cada recibo, validado contra
contracts/."""

from __future__ import annotations

import math
import unittest

import cadquery as cq

from . import _comun as C

from test_parts import _rodilla as R  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def dos_placas(abajo, arriba_en_el_conjunto) -> tuple:
    """dos_piezas con otras placas (la de arriba dibujada en el conjunto, de z = 3 a 6)."""
    c, _ = C.dos_piezas()
    return c, {"piezas/abajo.step": abajo.val(), "piezas/arriba.step": C.a_su_sistema(arriba_en_el_conjunto, (0, 0, 3))}


ABAJO = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
ARRIBA = C.con_agujeros(C.caja(-10, -10, 3, 10, 10, 6), [(0, 0)], C.AGUJERO)


class InterferenciaPequena(C.ConCarpeta):
    def test_una_punta_conica_que_se_clava_0_2_mm_no_es_choque_pero_queda_a_mirar_con_su_volumen(self):
        # cono de 90° con la punta en z = 0,8, en un bolsillo de la placa de abajo cuyo fondo está en z = 1
        cono = cq.Workplane("XY").add(cq.Solid.makeCone(2.2, 0.0, 2.2, cq.Vector(6, 6, 3), cq.Vector(0, 0, -1)))
        abajo = ABAJO.cut(C.caja(3, 3, 1, 9, 9, 3))
        rec = self.encaja(*dos_placas(abajo, ARRIBA.union(cono)))
        self.assertEqual(rec["datos"]["choques"], [])
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["a"], mirar["b"], mirar["donde"]),
                         ("interferencia_pequena", "abajo", "arriba", "montado"))
        self.assertAlmostEqual(mirar["volumen_mm3"], math.pi / 3 * 0.2 ** 3, places=4)
        self.assertIn("tolerancia_roce_mm3", rec["umbrales"])


    def test_una_punta_que_roza_el_resalte_al_girar_queda_a_mirar_con_la_junta_y_el_angulo(self):
        # C3-A2: cono de 90° bajo la barra de la palanca, a r = 30, con la punta en z = 0,25: al girar sobre el
        # resalte (techo en z = 0,45, a 30°) se clava 0,2 mm: como mucho π/3 · 0,2³ mm³, menos que la tolerancia
        c, solidos = palanca_sobre_resalte()
        cono = cq.Solid.makeCone(0.5, 0.0, 0.5, cq.Vector(30, 0, 0.75), cq.Vector(0, 0, -1))
        solidos["piezas/palanca.step"] = cq.Workplane("XY").add(solidos["piezas/palanca.step"]).union(
            cq.Workplane("XY").add(cono)).val()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["datos"]["choques"], [])
        self.assertEqual(rec["codigo"], "montaje_sin_declarar", rec["mensaje"])     # la palanca no lleva montaje
        [roce] = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "interferencia_pequena"]
        self.assertEqual((roce["a"], roce["b"], roce["donde"], roce["junta"]), ("palanca", "base", "barrido", "giro"))
        self.assertTrue(20 < roce["angulo"] < 40, roce)
        self.assertTrue(1e-6 < roce["volumen_mm3"] <= math.pi / 3 * 0.2 ** 3 + 1e-4, roce)
        self.assertIn(f"al girar giro a {str(roce['angulo']).replace('.', ',')}°", roce["texto"])

    def test_un_bulto_que_roza_la_placa_al_deslizarla_en_el_montaje_queda_a_mirar_con_el_paso(self):
        # C3-A2: la placa de arriba entra de lado (25 mm por −x) sobre un cono de 0,2 mm de alto en la de abajo; en su
        # sitio el cono queda en un bolsillo de la de arriba (no toca), pero al deslizar se clava 0,2 mm
        cono = cq.Workplane("XY").add(cq.Solid.makeCone(0.5, 0.0, 0.5, cq.Vector(6, 6, 2.7), cq.Vector(0, 0, 1)))
        c, solidos = dos_placas(ABAJO.union(cono), ARRIBA.cut(C.caja(4, 4, 2, 8, 8, 4)))
        c["montaje"][0].update(direccion=[-1, 0, 0], recorrido_mm=25)
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["datos"]["choques"], [])
        [roce] = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "interferencia_pequena"]
        self.assertEqual((roce["a"], roce["b"], roce["donde"], roce["paso"]),
                         ("arriba", "abajo", "montaje", "placa_de_arriba"))
        self.assertTrue(0 < roce["mm"] < 25, roce)
        self.assertTrue(1e-6 < roce["volumen_mm3"] <= math.pi / 3 * 0.2 ** 3 + 1e-4, roce)
        self.assertIn("en el paso placa_de_arriba, a ", roce["texto"])


class AireEnElMontaje(C.ConCarpeta):
    def test_cada_paso_dice_su_aire_minimo_contra_que_y_a_cuantos_mm(self):
        c, solidos = C.dos_piezas()
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        placa, tornillo = rec["datos"]["montaje"]
        self.assertEqual((placa["aire_min_mm"], placa["aire_contra"], placa["aire_en_mm"]), (0.5, "abajo", 0.5))
        # el tornillo solo pasa por las piezas que une: nada contra qué medir
        self.assertEqual((tornillo["aire_min_mm"], tornillo["aire_contra"]), (None, None))

    def test_una_lengueta_sin_aire_en_su_ranura_sale_rozando_y_queda_a_mirar(self):
        abajo = ABAJO.cut(C.caja(4, -5, 0, 8, 5, 3))
        rec = self.encaja(*dos_placas(abajo, ARRIBA.union(C.caja(4, -5, 0, 8, 5, 3))))
        self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
        p = una(rec["datos"]["montaje"], paso="placa_de_arriba")
        self.assertTrue(p["libre"])
        self.assertEqual((p["aire_min_mm"], p["aire_contra"], p["aire_en_mm"]), (0.0, "abajo", 0.5))
        [mirar] = rec["datos"]["a_mirar"]
        self.assertEqual((mirar["tipo"], mirar["paso"], mirar["a"], mirar["b"]),
                         ("paso_justo", "placa_de_arriba", "arriba", "abajo"))
        self.assertEqual(mirar["texto"], "en el paso placa_de_arriba, arriba pasa a 0 mm de abajo")
        self.assertTrue(any("lengüeta en su ranura" in x for x in rec["alcance"]["no_cubre"]))


class RodillaDeLasProbetas(C.ConCarpeta):
    def rodilla(self, r, nombre: str) -> dict:
        lanzar = self.lanzar / nombre
        for ruta, contenido in R.ficheros(r).items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(contenido)
        entradas = [("conjunto", R.PETICION["conjunto"]), *(("solido", s) for s in R.PETICION["solidos"]),
                    *(("ficha", f) for f in R.PETICION["fichas"])]
        return self.correr(entradas, nombre=nombre, lanzar=lanzar)[0]

    def test_los_tornillos_del_muslo_salen_a_0_mm_de_la_barra_y_con_la_barra_de_11_mm_ya_no(self):
        rec = self.rodilla(R.SERIE, "serie")
        justos = [(x["paso"], x["a"], x["b"], x["aire_mm"]) for x in rec["datos"]["a_mirar"] if x["tipo"] == "paso_justo"]
        self.assertIn(("tornillos_del_muslo", "frente_1", "tibia", 0.0), justos)
        self.assertIn(("tibia_al_servo", "tibia", "servo_rodilla", 0.0), justos)
        rec = self.rodilla(R.replace(R.SERIE, barra_ancho_delantera=11.0), "barra11")
        p = una(rec["datos"]["montaje"], paso="tornillos_del_muslo")
        self.assertGreater(p["aire_min_mm"], 0.4)                 # el rebaje deja 0,47 mm a las cabezas
        self.assertEqual([x for x in rec["datos"]["a_mirar"] if x["tipo"] == "paso_justo" and
                          x["paso"] == "tornillos_del_muslo"], [])


def palanca_sobre_resalte(limites=(-40, 40)) -> tuple:
    """Una palanca (disco de r 5 y barra de 50 × 1,6, de z = 0,5 a 2,5) que gira sobre una base (z = −3 a 0) con un
    resalte de 0,45 mm de alto a 30° (r 20 a 45, 6 de ancho): al girar, la barra pasa 0,05 mm por encima de él, sin
    holgura declarada (la sonda b3 de la revisión, sin sus tornillos)."""
    resalte = C.caja(20, -3, 0, 45, 3, 0.45).rotate((0, 0, 0), (0, 0, 1), 30)
    base = C.caja(-60, -60, -3, 60, 60, 0).union(resalte)
    palanca = C.cilindro(0, 0, 0.5, 2.5, 5).union(C.caja(0, -0.8, 0.5, 50, 0.8, 2.5))
    c = C.conjunto([C.pieza("base"), C.pieza("palanca")], base="base",
                   juntas=[{"id": "giro", "tipo": "giro", "padre": "base", "hijo": "palanca",
                            "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": list(limites)}])
    return c, {"piezas/base.step": base.val(), "piezas/palanca.step": palanca.val()}


class AireAlGirar(C.ConCarpeta):
    def test_la_palanca_que_pasa_a_0_05_mm_del_resalte_al_girar_queda_a_mirar_con_la_junta_y_el_angulo(self):
        rec = self.encaja(*palanca_sobre_resalte())
        self.assertEqual(rec["datos"]["choques"], [])
        cerca = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "par_cercano_sin_holgura"]
        self.assertEqual(len(cerca), 1, cerca)
        x = cerca[0]
        self.assertEqual((x["a"], x["b"], x["junta"]), ("palanca", "base", "giro"))
        self.assertAlmostEqual(x["distancia_mm"], 0.05, places=4)
        self.assertGreater(x["angulo"], 15)
        self.assertIn("al girar giro", x["texto"])


class BarridoConCota(C.ConCarpeta):
    def test_el_paso_de_serie_deja_el_arco_de_la_punta_por_debajo_de_1_mm(self):
        rec = self.encaja(*palanca_sobre_resalte())
        [b] = rec["datos"]["barrido"]
        # cota superior del radio: la esquina más lejana de la caja ajustada de la palanca (x = 50, y = ±5, por el
        # disco), a √(50² + 5²) del eje; el mayor paso en décimas de grado con arco ≤ 1 mm es 1,1°
        radio = math.hypot(50, 5)
        self.assertAlmostEqual(b["radio_max_mm"], radio, places=3)
        self.assertEqual(b["paso_grados"], 1.1)
        self.assertAlmostEqual(b["arco_max_mm"], radio * math.radians(1.1), places=3)
        self.assertLessEqual(b["arco_max_mm"], 1.0)
        self.assertEqual(rec["umbrales"]["arco_max_mm"]["valor"], 1.0)
        self.assertTrue(any("1 mm" in x and "entre dos ángulos" in x for x in rec["alcance"]["no_cubre"]),
                        rec["alcance"]["no_cubre"])
        self.assertEqual([x for x in rec["datos"]["a_mirar"] if x["tipo"] == "barrido_grueso"], [])

    def test_un_paso_pedido_que_deja_mas_de_1_mm_de_arco_queda_a_mirar(self):
        rec = self.encaja(*palanca_sobre_resalte(), parametros={"paso_grados": 180})
        [b] = rec["datos"]["barrido"]
        self.assertEqual((b["paso_grados"], b["angulos_mirados"]), (180, 3))
        [grueso] = [x for x in rec["datos"]["a_mirar"] if x["tipo"] == "barrido_grueso"]
        self.assertEqual(grueso["junta"], "giro")
        self.assertIn("entre dos ángulos mirados la punta recorre", grueso["texto"])
        self.assertAlmostEqual(grueso["arco_max_mm"], math.hypot(50, 5) * math.pi, places=2)

    def test_limites_de_mas_de_una_vuelta_no_valen(self):
        c, solidos = palanca_sobre_resalte((-400, 10))
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("360", rec["mensaje"])


class LibreAlFinal(C.ConCarpeta):
    def test_un_taco_que_sale_junto_a_un_muro_alto_ya_esta_libre_aunque_su_caja_quede_en_la_de_la_base(self):
        # la base en L: placa de z = 0 a 3 y un muro en x = 15 a 20 hasta z = 30; el taco sube 10 mm (z = 13 a 16):
        # su caja queda dentro de la de la base, pero no toca su forma
        ele = C.con_agujeros(C.caja(-20, -10, 0, 20, 10, 3).union(C.caja(15, -10, 3, 20, 10, 30)), [(0, 0)],
                             C.AGUJERO)
        taco = C.con_agujeros(C.caja(-5, -5, 3, 5, 5, 6), [(0, 0)], C.AGUJERO)
        c = C.conjunto([C.pieza("ele"), C.pieza("taco", (-5, -5, 3))], base="ele",
                       uniones=[C.tornillo("t1", ["taco", "ele"], "M2x8", (0, 0, 6))],
                       montaje=[{"paso": "poner_taco", "mueve": ["taco"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                                {"paso": "atornillar", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 30}])
        rec = self.encaja(c, {"piezas/ele.step": ele.val(), "piezas/taco.step": C.a_su_sistema(taco, (-5, -5, 3))})
        p = una(rec["datos"]["montaje"], paso="poner_taco")
        self.assertEqual((p["libre"], p["recorrido_corto"]), (True, False), rec["mensaje"])
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        self.assertTrue(any("contra la forma de lo que sigue puesto" in x for x in rec["alcance"]["no_cubre"]))

    def test_un_pasador_que_sale_2_mm_de_su_agujero_de_10_tiene_el_recorrido_corto(self):
        bloque = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 10), [(0, 0)], 4.4)
        pasador = C.cilindro(0, 0, 0, 10, 2)
        c = C.conjunto([C.pieza("bloque"), C.pieza("pasador")], base="bloque",
                       montaje=[{"paso": "meter_pasador", "mueve": ["pasador"], "direccion": [0, 0, -1], "recorrido_mm": 2}])
        rec = self.encaja(c, {"piezas/bloque.step": bloque.val(), "piezas/pasador.step": pasador.val()})
        self.assertEqual(rec["codigo"], "no_se_puede_montar", rec["mensaje"])
        self.assertEqual(rec["mensaje"], "No se puede montar en el orden declarado: en el paso meter_pasador, al final de sus "
                                         "2 mm la caja que envuelve a pasador todavía se mete en bloque: el recorrido "
                                         "es corto.")


if __name__ == "__main__":
    unittest.main()
