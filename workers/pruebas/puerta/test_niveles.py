"""Niveles (falla | a_mirar) y la regla que los decide, sobre recibos crudos sintéticos con la forma de los de verdad.
Cabecera del cubo sintético: ancho de línea 0,42, capa 0,2, min_bead_width 85 % de 0,4 (= 0,34)."""

from __future__ import annotations

import math
import unittest
from unittest import mock

from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C


@C.requiere_corte
class Paredes(unittest.TestCase):
    def test_pared_de_dos_perimetros_es_a_mirar_y_de_uno_falla(self):
        r = C.puerta(*[C.pared(n, 5, 1, perimetros=2) for n in range(1, 4)],
                     *[C.pared(n, 5, 8, perimetros=1, grosor=0.5) for n in range(1, 4)])
        por_y = {round(h["xy"][1]): (h["nivel"], h["regla_nivel"]) for h in r["comprobaciones"]["paredes"]["hallazgos"]}
        self.assertEqual(por_y, {1: ("a_mirar", "nivel_pared_perimetros_min"), 8: ("falla", "nivel_pared_perimetros_min")})

    def test_rasgo_de_un_perimetro_falla_si_caben_dos_cordones_y_es_a_mirar_si_no_y_en_una_capa(self):
        # resolucion_cordon_rasgo_grosor = 2 × min_bead_width = 0,68 mm; resolucion_cordon_rasgo_capas = 1 capa
        uno = C.puerta(C.pared(5, 5, 5, perimetros=1, forma="rasgo", grosor=0.8))
        self.assertEqual(C.niveles(uno, "paredes"), {("falla", "nivel_pared_perimetros_min")})
        punta = C.puerta(C.pared(5, 5, 5, perimetros=0, forma="rasgo", grosor=0.455))
        self.assertEqual(C.niveles(punta, "paredes"), {("a_mirar", "resolucion_cordon_rasgo")})
        self.assertIn("the feature is thinner than 0.68 mm (resolucion_cordon_rasgo_grosor) in 1 layer: a_mirar",
                      punta["comprobaciones"]["paredes"]["grupos"][0]["texto"])
        tres = C.puerta(*[C.pared(5 + i, 5, 5, perimetros=0, forma="rasgo", grosor=0.455) for i in range(3)])
        self.assertEqual(C.niveles(tres, "paredes"), {("falla", "nivel_pared_perimetros_min")})

    def test_rasgo_en_capas_alternas_es_un_solo_grupo_y_falla_y_con_un_salto_mayor_son_dos_a_mirar(self):
        alt = C.puerta(*[C.pared(c, 5, 5, perimetros=0, forma="rasgo", grosor=0.455) for c in range(1, 12, 2)])
        gs = alt["comprobaciones"]["paredes"]["grupos"]
        self.assertEqual([(g["nivel"], g["n_hallazgos"]) for g in gs], [("falla", 6)])
        # salto de 4 capas > 1 + rasgo_salto_capas_max (2): dos rasgos de una capa
        dos = C.puerta(*[C.pared(c, 5, 5, perimetros=0, forma="rasgo", grosor=0.455) for c in (2, 6)])
        gs = dos["comprobaciones"]["paredes"]["grupos"]
        self.assertEqual(sorted((g["nivel"], g["regla_nivel"]) for g in gs), [("a_mirar", "resolucion_cordon_rasgo")] * 2)

    def test_texto_de_pared_a_mirar_no_se_lee_como_dos_menor_que_dos_y_uno_de_un_perimetro_tampoco_se_contradice(self):
        r = C.puerta(C.pared(1, 5, 1), C.pared(1, 5, 8, perimetros=1, grosor=0.5))
        g = {x["nivel"]: x for x in r["comprobaciones"]["paredes"]["grupos"]}
        self.assertTrue(g["a_mirar"]["texto"].startswith(
            "2 perimeters: meets the minimum (fails with < 2) but not the rule of 3 lines (pared_min_lineas 3)"),
            g["a_mirar"]["texto"])
        self.assertTrue(g["falla"]["texto"].startswith("1 perimeter: below the minimum (fails with < 2)"),
                        g["falla"]["texto"])


@C.requiere_corte
class Astilla(unittest.TestCase):
    """astilla_cubierta está DESACTIVADA (niveles.ASTILLA_ACTIVA = False, como en la puerta 2.5.0): su lógica se prueba
    activándola con mock."""

    def grupos(self, grosor, cubierta, n_capas=4, otro_grosor=None, falta_grosor=0.08, forma="rasgo", rasgo=None,
               activa=False):
        hs = []
        for i in range(n_capas):
            g = otro_grosor if (otro_grosor is not None and i == n_capas - 1) else grosor
            fg = falta_grosor if i == n_capas - 1 else 0.08
            hs.append(C.pared(3 + i, 5, 5, perimetros=0, forma=forma, grosor=g, cubierta=cubierta, falta_grosor=fg,
                              rasgo=rasgo))
            if cubierta is None:
                hs[-1].pop("cobertura_rasgo", None)
        with mock.patch("talos_trabajadores.puerta.niveles.ASTILLA_ACTIVA", activa):
            r = C.puerta(*hs)
        return [(x["nivel"], x["regla_nivel"]) for x in r["comprobaciones"]["paredes"]["grupos"]], r

    def test_astilla_bajo_tolerancia_y_cubierta_es_a_mirar_solo_con_la_regla_activa_y_lo_demas_sigue_falla(self):
        falla = [("falla", "nivel_pared_perimetros_min")]
        self.assertEqual(self.grupos(0.08, 0.99)[0], falla)
        nv, r = self.grupos(0.08, 0.99, activa=True)
        self.assertEqual(nv, [("a_mirar", "astilla_cubierta")])
        self.assertIn("astilla", r["comprobaciones"]["paredes"]["grupos"][0]["texto"])
        for activa in (False, True):
            for caso in ((0.25, 0.99), (0.45, 0.80), (0.08, 0.93), (0.08, None), (0.1, 0.99)):
                with self.subTest(activa=activa, caso=caso):
                    self.assertEqual(self.grupos(*caso, activa=activa)[0], falla)
            self.assertEqual(self.grupos(0.08, 0.99, otro_grosor=0.12, activa=activa)[0], falla)

    def test_astilla_cubierta_al_99_con_un_trozo_sin_cubrir_mas_grueso_que_la_tolerancia_falla(self):
        lim = {x["regla"]: x for x in PR.generar({})}["astilla_cobertura_min"]["valor"]
        falla = [("falla", "nivel_pared_perimetros_min")]
        for activa in (False, True):
            for kw in ({"falta_grosor": 0.15}, {"falta_grosor": 0.1}, {"falta_grosor": None}):
                with self.subTest(activa=activa, **kw):
                    self.assertEqual(self.grupos(0.08, 0.99, activa=activa, **kw)[0], falla)
            self.assertEqual(self.grupos(0.08, round(lim - 0.001, 4), activa=activa)[0], falla)
        self.assertEqual(self.grupos(0.08, lim, activa=True)[0], [("a_mirar", "astilla_cubierta")])
        self.assertEqual(self.grupos(0.08, 0.99, falta_grosor=0.099, activa=True)[0], [("a_mirar", "astilla_cubierta")])
        # manda la cobertura del rasgo, no la de la ventana: ventana al 99 % y rasgo al 0 % → falla
        self.assertEqual(self.grupos(0.08, 0.99, rasgo=0.0, activa=True)[0], falla)
        for caso in ((0.08, lim), (0.08, 0.99)):
            self.assertEqual(self.grupos(*caso, falta_grosor=0.099)[0], falla)

    def test_astilla_cubierta_es_solo_de_rasgos_nunca_de_una_pared(self):
        self.assertEqual(self.grupos(0.08, 0.99, forma="pared", activa=True)[0], [("falla", "nivel_pared_perimetros_min")])
        self.assertEqual(self.grupos(0.08, 0.99, activa=True)[0], [("a_mirar", "astilla_cubierta")])


@C.requiere_corte
class Huecos(unittest.TestCase):
    def test_hueco_abierto_de_0_38_es_a_mirar_y_soldado_es_falla(self):
        r = C.puerta(*[C.hueco(c, 5, 5) for c in range(1, 6)],
                     C.hueco(6, 5, 5, estado="soldado", soldado=3.0))
        por = {h["capa"]: (h["nivel"], h["regla_nivel"]) for h in r["comprobaciones"]["huecos"]["hallazgos"]}
        self.assertEqual(por.pop(6), ("falla", "nivel_hueco_soldado"))
        self.assertEqual(set(por.values()), {("a_mirar", "nivel_hueco_abierto")})
        self.assertEqual((r["puerta"]["codigo"], r["puerta"]["veredicto"]), (1, "falla"))

    def test_hueco_mas_estrecho_que_hueco_min_imprimible_falla_abierto_o_soldado(self):
        esperado = {0.20: ("falla", "nivel_hueco_no_imprimible"), 0.29: ("falla", "nivel_hueco_no_imprimible"),
                    0.30: ("a_mirar", "nivel_hueco_abierto"), 0.35: ("a_mirar", "nivel_hueco_abierto")}
        r = C.puerta(*[C.hueco(c, 4 * k, 5, ancho=w) for k, w in enumerate(esperado) for c in range(1, 4)])
        por = {}
        for h in r["comprobaciones"]["huecos"]["hallazgos"]:
            por.setdefault(h["detalle"]["ancho_hueco_mm"], set()).add((h["nivel"], h["regla_nivel"]))
        self.assertEqual(por, {w: {n} for w, n in esperado.items()})
        self.assertEqual(r["puerta"]["falla_sin_aceptar"]["hallazgos"], 6)
        s = C.puerta(C.hueco(6, 5, 5, ancho=0.2, estado="soldado", soldado=3.0))
        self.assertEqual(C.niveles(s, "huecos"), {("falla", "nivel_hueco_no_imprimible")})

    def test_hueco_con_un_tramo_mas_estrecho_que_hueco_min_imprimible_falla_por_su_ancho_minimo(self):
        r = C.puerta(*[C.hueco(c, 5, 5, ancho=0.38, ancho_min=0.2, largo_bajo=3.0) for c in range(1, 4)])
        self.assertEqual(C.niveles(r, "huecos"), {("falla", "nivel_hueco_no_imprimible")})
        self.assertIn("does not print open", r["comprobaciones"]["huecos"]["grupos"][0]["texto"])
        u = C.puerta(*[C.hueco(c, 5, 5, ancho=0.38, ancho_min=0.38, largo_bajo=0.0) for c in range(1, 4)])
        self.assertEqual(C.niveles(u, "huecos"), {("a_mirar", "nivel_hueco_abierto")})
        self.assertEqual(u["puerta"]["codigo"], 0)

    def test_hueco_que_cruza_hueco_min_imprimible_entre_capas_falla_en_las_capas_estrechas(self):
        hs = [C.hueco(c, 5, 5, ancho=0.29 if c % 2 else 0.31, ancho_min=0.29 if c % 2 else 0.31,
                      largo_bajo=9.0 if c % 2 else 0.0) for c in range(1, 19)]
        x = C.puerta(*hs)
        gs = {(g["nivel"], g["regla_nivel"]) for g in x["comprobaciones"]["huecos"]["grupos"]}
        self.assertEqual(gs, {("falla", "nivel_hueco_no_imprimible"), ("a_mirar", "nivel_hueco_abierto")})
        self.assertEqual({(h["nivel"], h["capa"] % 2) for h in x["comprobaciones"]["huecos"]["hallazgos"]},
                         {("falla", 1), ("a_mirar", 0)})
        self.assertEqual((x["puerta"]["codigo"], x["puerta"]["falla_sin_aceptar"]["hallazgos"]), (1, 9))

    def test_ancho_minimo_decide_sin_redondear_y_un_tramo_mas_corto_que_el_ruido_no_cuenta(self):
        # largo_hueco_ruido del recibo (10 × resolution 0,012) = 0,12 mm
        self.assertEqual(C.recibo()["umbrales"]["largo_hueco_ruido"]["valor"], 0.12)
        casos = ((0.3, 0.2995, 9.0, "falla"), (0.38, 0.3, 0.0, "a_mirar"), (0.38, 0.3, 9.0, "a_mirar"),
                 (0.38, 0.2, 0.05, "a_mirar"), (0.38, 0.2, 0.13, "falla"), (0.299, 0.299, 0.05, "falla"))
        for med, amin, largo, nivel in casos:
            with self.subTest(mediana=med, minimo=amin, largo=largo):
                x = C.puerta(*[C.hueco(c, 5, 5, ancho=med, ancho_min=amin, largo_bajo=largo) for c in range(1, 4)])
                self.assertEqual({g["nivel"] for g in x["comprobaciones"]["huecos"]["grupos"]}, {nivel})

    def test_nivel_no_imprimible_relajado_no_baja_un_hueco_soldado(self):
        r = C.recibo(C.hueco(1, 5, 5, ancho=0.2), C.hueco(2, 5, 5, ancho=0.2), C.hueco(3, 5, 5, ancho=0.2),
                     C.hueco(6, 5, 5, ancho=0.2, estado="soldado", soldado=3.0))
        for x in r["proceso"]["reglas"]:
            if x["regla"] == "nivel_hueco_no_imprimible":
                x["valor"] = "a_mirar"
        x = C.PU.evaluar(C.PU.enriquecer(r), [], reloj=C.reloj)
        hs = x["comprobaciones"]["huecos"]["hallazgos"]
        self.assertEqual({(h["nivel"], h["regla_nivel"]) for h in hs if h["detalle"]["estado"] != "abierto"},
                         {("falla", "nivel_hueco_soldado")})
        self.assertEqual({(h["nivel"], h["regla_nivel"]) for h in hs if h["detalle"]["estado"] == "abierto"},
                         {("a_mirar", "nivel_hueco_no_imprimible")})
        self.assertEqual(x["puerta"]["codigo"], 1)
        self.assertIn("nivel_hueco_no_imprimible", x["puerta"]["relajadas_sin_aceptar"])


@C.requiere_corte
class DetalleSobraAnchos(unittest.TestCase):
    def test_detalle_grande_sin_extruir_es_falla_y_esquina_por_radio_del_cordon_es_a_mirar(self):
        r = C.puerta(*[C.detalle(c, 5, 5, ancho_trozo=1.5, area=2.0) for c in range(8, 13)],
                     C.detalle(1, 1, 9, ancho_trozo=0.045, area=0.0069))
        g = {x["capa_ini"]: (x["nivel"], x["regla_nivel"]) for x in r["comprobaciones"]["detalle"]["grupos"]}
        self.assertEqual(g, {8: ("falla", "nivel_detalle"), 1: ("a_mirar", "resolucion_cordon_esquina")})
        U = r["puerta"]["criterio_niveles"]["umbrales_mm"]
        self.assertAlmostEqual(U["resolucion_cordon_esquina"], 1.5 * (1 - math.pi / 4) * 0.21 ** 2, delta=1e-4)

    def test_esquina_en_muchas_capas_es_a_mirar_y_trozo_mayor_solo_si_sale_en_una_capa(self):
        def con(area, capas):
            return C.puerta(*[C.detalle(c, 5, 5, ancho_trozo=0.045, area=area) for c in capas])["comprobaciones"][
                "detalle"]["grupos"]
        self.assertEqual([g["nivel"] for g in con(0.012, range(1, 11))], ["a_mirar"])
        g1 = con(0.03, [4])
        self.assertEqual([(g["nivel"], g["regla_nivel"]) for g in g1], [("a_mirar", "resolucion_cordon_detalle")])
        self.assertEqual([g["nivel"] for g in con(0.03, range(4, 6))], ["falla"])

    def test_aleta_sin_extruir_en_z_y_capa_corrida_son_falla_y_lineas_finas_a_mirar(self):
        r = C.puerta(*[C.detalle_z(c, 5, 5) for c in range(3, 6)], *[C.sobra(c, 8, 8) for c in range(3, 6)],
                     C.ancho(10, 2, 2))
        self.assertEqual(C.niveles(r, "detalle_z"), {("falla", "nivel_detalle_z")})
        self.assertEqual(C.niveles(r, "sobra"), {("falla", "nivel_sobra")})
        self.assertEqual(C.niveles(r, "anchos"), {("a_mirar", "nivel_anchos")})


@C.requiere_corte
class Resolucion(unittest.TestCase):
    def test_resolucion_esta_en_unidades_del_proceso_y_en_mm_en_el_recibo(self):
        r = C.puerta()
        reglas = {x["regla"]: x for x in r["proceso"]["reglas"]}
        self.assertEqual(reglas["resolucion_cordon_detalle"]["unidad"], "anchos de línea")
        self.assertEqual(reglas["resolucion_cordon_detalle"]["referencia"], "outer_wall_line_width")
        self.assertEqual(reglas["resolucion_cordon_rasgo_capas"]["unidad"], "altos de capa")
        self.assertEqual(r["puerta"]["criterio_niveles"]["umbrales_mm"]["resolucion_cordon_detalle"], 0.21)
        self.assertEqual(r["puerta"]["criterio_niveles"]["origen"], "Claude's proposal 27-11-2026, not confirmed by the owner")
