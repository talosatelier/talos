"""El cálculo entero (gmsh, zonas, fuerzas, dos mallas, corte) contra las fórmulas de un voladizo, y lo que se dice cuando no
converge."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cadquery as cq
import numpy as np
from generar._comun import requiere_gmsh

from talos_trabajadores.generar import calculo, mallador
from talos_trabajadores.generar.caso import Cara, Grupo, Planteo, Punto, Tornillo
from talos_trabajadores.generar.esquinas import vivas
from talos_trabajadores.generar.fallos import Fallo

L, B, H, F, E = 60.0, 8.0, 5.0, 10.0, 2000.0
Z = np.array([0.0, 0, 1])


def planteo(w, sujecion, puntos, empujan=(), seccion=None) -> Planteo:
    s = w.val()
    return Planteo("barra", "caso", "breve", None, "", sujecion, list(empujan), puntos, np.zeros(3), [], [], seccion, "PLA",
                   1.0, 2 * s.Volume() / s.Area(), s.Volume(), *vivas(s.wrapped))


@requiere_gmsh
class Voladizo(unittest.TestCase):
    def calcular(self, w, p) -> calculo.Final:
        fases = []
        with tempfile.TemporaryDirectory(prefix="calculo_") as t:
            paso = Path(t) / "barra.step"
            cq.exporters.export(w, str(paso))
            (Path(t) / "t").mkdir()
            f = calculo.calcular(p, paso, mallador.localizar(), Path(t) / "t", E, 0.3, fases.append)
        self.assertEqual(["mallando", "calculando", "mallando más fino", "calculando más fino"], fases)
        return f

    def test_una_barra_empotrada_da_la_flecha_la_tension_y_las_reacciones_de_la_formula(self):
        w = cq.Workplane("XY").box(L, B, H, centered=(False, True, True))
        p = planteo(w, Cara(np.zeros(3), np.array([-1.0, 0, 0]), B * H),
                    [Punto("carga", np.array([L, 0, 0]), np.array([1.0, 0, 0]), -F * Z, np.zeros(3))],
                    seccion={"punto": np.array([20.0, 0, 0]), "normal": np.array([1.0, 0, 0])})
        f = self.calcular(w, p)
        inercia = B * H ** 3 / 12
        self.assertTrue(f.converge)
        self.assertLess(f.cambio_pct, 3)
        np.testing.assert_allclose(f.fina.fuerza, F * Z, atol=1e-6)
        np.testing.assert_allclose(f.fina.momento, [0, -F * L, 0], atol=1e-4)
        # La carga entra repartida en los últimos milímetros: su flecha en la punta, la de un voladizo con cortante
        flecha = F * L ** 3 / (3 * E * inercia) + 1.2 * F * L / (E / 2.6 * B * H)
        self.assertAlmostEqual(1, f.fina.movimiento / flecha, delta=0.02)
        rama, = f.seccion["ramas"]
        self.assertAlmostEqual(B * H, rama["area_mm2"], places=6)
        np.testing.assert_allclose(rama["fuerza_n"], -F * Z, atol=0.05)
        self.assertAlmostEqual(F * (L - 20), np.linalg.norm(rama["momento_nmm"]), delta=0.01 * F * (L - 20))
        sigma = F * (L - 20) * (H / 2) / inercia
        self.assertAlmostEqual(1, rama["sigma_formula_mpa"] / sigma, delta=0.01)
        self.assertAlmostEqual(1, rama["sigma_max_mpa"] / sigma, delta=0.02)
        self.assertAlmostEqual(1, rama["von_mises_max_mpa"] / sigma, delta=0.02)
        self.assertAlmostEqual(0, rama["torsion_nmm"], delta=0.5)
        # y el máximo de la pieza, lejos del empotramiento, entre el de su borde y el de media pared más allá
        d = calculo.margen(p.grosor)
        self.assertLess(f.fina.maximo, 1.02 * F * L * (H / 2) / inercia)
        self.assertGreater(f.fina.maximo, 0.97 * F * (L - 1.5 * d) * (H / 2) / inercia)

    def test_un_par_puro_por_un_tornillo_llega_entero_al_otro(self):
        w = cq.Workplane("XY").box(L, 12, 4, centered=(False, True, False))
        for x in (6, L - 6):
            w = w.cut(cq.Workplane("XY").center(x, 0).circle(1.2).extrude(4))

        def grupo(nombre, x):
            return Grupo(nombre, np.array([x, 0, 2.0]), [Tornillo(nombre, np.array([x, 0, 4.0]), -Z, 0.0, 4.0, 2.2)])
        suelto = grupo("b", L - 6)
        suelto.momento = np.array([0, 300.0, 0])
        p = planteo(w, grupo("a", 6), [], [suelto], {"punto": np.array([30.0, 0, 2]), "normal": np.array([1.0, 0, 0])})
        f = self.calcular(w, p)
        np.testing.assert_allclose(f.fina.fuerza, 0, atol=1e-6)
        np.testing.assert_allclose(f.fina.momento, [0, -300, 0], atol=1e-3)
        rama, = f.seccion["ramas"]
        self.assertAlmostEqual(1, rama["sigma_max_mpa"] / (300 * 2 / (12 * 4 ** 3 / 12)), delta=0.02)
        self.assertGreater(f.fina.pico, f.fina.maximo)

    def test_en_una_esquina_viva_la_tension_se_da_aparte(self):
        w = cq.Workplane("XZ").polyline([(0, 0), (30, 0), (30, 4), (4, 4), (4, 30), (0, 30)]).close().extrude(8)
        p = planteo(w, Cara(np.array([2.0, -4, 30]), Z, 32.0),
                    [Punto("carga", np.array([30.0, -4, 2]), np.array([1.0, 0, 0]), -5 * Z, np.zeros(3))])
        f = self.calcular(w, p)
        self.assertGreater(f.fina.esquina, f.fina.maximo)
        self.assertGreater(f.fina.esquina, f.gruesa.esquina)           # sube con la malla
        self.assertLess(f.cambio_pct, f.cambio_esquina_pct)
        x = f.fina.modelo.m.p.T[f.fina.viva]
        self.assertLess(np.hypot(x[:, 0] - 4, x[:, 2] - 4).max(), calculo.margen(p.paredes.max()) + 1e-9)


    def test_una_carga_en_el_aire_entre_dos_brazos_iguales_entra_por_los_dos(self):
        # una horquilla: dos brazos y la carga entre sus puntas; antes entraba por el que la malla dejara más cerca
        w = cq.Workplane("XY").box(10, 10, 24, centered=(False, True, True)).union(
            cq.Workplane("XY").box(30, 10, 4, centered=(False, True, False)).translate((10, 0, 8))).union(
            cq.Workplane("XY").box(30, 10, 4, centered=(False, True, False)).translate((10, 0, -12)))
        p = planteo(w, Cara(np.zeros(3), np.array([-1.0, 0, 0]), 240.0),
                    [Punto("carga", np.array([38.0, 0, 0]), np.array([1.0, 0, 0]), -4 * Z, np.zeros(3))],
                    seccion={"punto": np.array([25.0, 0, 10]), "normal": np.array([1.0, 0, 0])})
        f = self.calcular(w, p)
        self.assertTrue(f.converge)
        self.assertLess(f.cambio_movimiento_pct, 3)
        a, b = f.seccion["ramas"]
        for x in (a, b):
            self.assertAlmostEqual(2.0, float(np.linalg.norm(x["fuerza_n"] @ Z)), delta=0.1)
        # y en el corte por donde entra no se compara nada
        p.seccion["punto"] = np.array([37.0, 0, 10])
        self.assertIsNone(self.calcular(w, p).seccion)


class Maximos(unittest.TestCase):
    def test_lo_que_se_aparta_junto_a_un_tornillo_es_lo_que_pisa_su_cabeza(self):
        for largo in (2.0, 30.0):                                  # en una pared fina y en un taco
            self.assertEqual(1.9, calculo.margen_tornillo(Tornillo("a", np.zeros(3), Z, 0.0, largo, 1.9)))
        self.assertEqual((1.0, 1.0, 2.5), (calculo.margen(0.8), calculo.margen(2.0), calculo.margen(5.0)))

    def test_lo_apartado_solo_avisa_si_pasa_de_lo_que_sube_un_agujero(self):
        def r(maximo, pico, esquina):
            return calculo.Resultado(None, None, None, None, None, [], maximo, pico, esquina, None, 0, None, None, 0, None, 1)
        for x in (r(3.61, 7.07, 5.23), r(3.0, 9.0, None), r(0.0, 0.0, None)):
            self.assertIsNone(calculo.lo_apartado(x))
        self.assertEqual((23.0, "junto a tornillos y cargas", 25.0), calculo.lo_apartado(r(0.92, 23.0, 13.0)))
        self.assertEqual("en las esquinas vivas", calculo.lo_apartado(r(1.0, 2.0, 4.0))[1])

    def test_lo_que_empuja_por_un_tornillo_entra_con_su_par_y_su_fuerza(self):
        # una placa con una cabeza en cada punta, sin gmsh: los apoyos devuelven justo lo que entra por la otra
        from generar._comun import malla_de_cajas
        x, t = malla_de_cajas([(0, 0, 0, 40, 12, 4)], [[(99, 1.5)], [(99, 1.5)], [(99, 2.0)]])

        def grupo(nombre, x):
            return Grupo(nombre, np.array([x, 6.0, 2]), [Tornillo(nombre, np.array([x, 6.0, 4]), -Z, 0.0, 4.0, 2.2)])
        otro = grupo("b", 34.0)
        otro.fuerza, otro.momento = np.array([0, 0, -2.0]), np.array([0, 300.0, 0])
        p = planteo(cq.Workplane("XY").box(40, 12, 4, centered=False), grupo("a", 6.0), [], [otro])
        r = calculo.resolver(p, x, t, E, 0.3, 1.5)
        np.testing.assert_allclose(r.fuerza, [0, 0, 2], atol=1e-6)
        np.testing.assert_allclose(r.momento, [0, -(300 + 2 * 28), 0], atol=1e-3)

    def test_una_malla_que_no_ocupa_lo_que_la_pieza_dice_que_son_las_redondas(self):
        from generar._comun import malla_de_cajas
        x, t = malla_de_cajas([(0, 0, 0, 10, 4, 4)], [[(99, 2.0)]] * 3)
        p = planteo(cq.Workplane("XY").box(10, 4, 4.12), Cara(np.zeros(3), np.array([-1.0, 0, 0]), 16.0), [])
        with self.assertRaises(Fallo) as e:
            calculo.resolver(p, x, t, E, 0.3, 2.0)
        self.assertEqual("malla_mala", e.exception.codigo)
        self.assertIn("ocupa un 2,9 % menos que barra, y se admite un 1 %", e.exception.texto)
        self.assertIn("redondas", e.exception.texto)

    def test_un_corte_que_no_toca_la_pieza_no_da_nada(self):
        from talos_trabajadores.generar import elasticidad as EL
        m = EL.Modelo([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], [[0, 1, 2, 3]], E, 0.3)
        r = calculo.Resultado(m, np.zeros((m.n, 3)), np.zeros(4), np.zeros(4, bool), np.zeros(4, bool), [], 0, 0, None,
                              np.zeros(3), 0, np.zeros(3), np.zeros(3), 0, np.zeros((1, 4, 3, 3)), 1)
        self.assertIsNone(calculo.en_seccion(r, np.array([5.0, 0, 0]), np.array([1.0, 0, 0])))


if __name__ == "__main__":
    unittest.main()
