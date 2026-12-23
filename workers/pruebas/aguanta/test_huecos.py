"""Los huecos que no son un agujero redondo en el medio de una tira (encargo C13): alargados, junto a un borde, junto a otro,
con una carga dentro. Y lo que falla si se rompe lo de alrededor: cuánto se mira, con qué se corta la pieza, la torsión de
un rectángulo, unos tornillos casi en línea.

Los números de elementos finitos son de un cálculo plano propio (tensión plana, triángulos cuadráticos, 20-12-2026)."""

from __future__ import annotations

import math
import unittest
from types import SimpleNamespace as N

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from aguanta.test_concentracion import _perfil

from talos_trabajadores.aguanta import concentracion as CO
from talos_trabajadores.aguanta import detras as DT
from talos_trabajadores.aguanta import geometria as GA
from talos_trabajadores.aguanta import hueco as HU
from talos_trabajadores.aguanta import junto as JU
from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.aguanta import ramales as RA
from talos_trabajadores.aguanta import secciones as SE

X, Y, Z = np.eye(3)


def medir(forma, p, normal, radio):
    n = np.asarray(normal, dtype=float)
    return CO.medir(_perfil(forma), np.array([*p, 0.0]), n / np.linalg.norm(n), X, Z, radio)


def atravesada(entre: float, r: float, ancho: float = 26.0):
    """Una tira de ese ancho con una ranura de radio r atravesada, `entre` de centro a centro."""
    hueco = LineString([(0, -entre / 2), (0, entre / 2)]).buffer(r, quad_segs=64) if entre else Point(0, 0).buffer(r, quad_segs=64)
    return box(-60, -ancho / 2, 60, ancho / 2).difference(hueco)


class FormulasDeHuecos(unittest.TestCase):
    def test_un_hueco_alargado_atravesado_contra_elementos_finitos(self):
        # (ancho, medio ancho del hueco, radio de la punta, K a tracción sobre la sección neta)
        for w, a, r, ef in ((26, 3.5, 2.5, 2.673), (26, 4.5, 2.5, 2.748), (26, 6.5, 2.5, 2.773), (24, 4.6, 1.6, 3.145),
                            (40, 7.6, 1.6, 3.823), (40, 10, 1, 4.612), (30, 12, 2, 2.722), (30, 9, 3, 2.691)):
            k = CO.alargado_traccion(math.sqrt(a / r), 2 * a / w)
            self.assertGreater(k, 0.97 * ef)
            self.assertLess(k, 1.07 * ef)

    def test_un_agujero_que_se_alarga_no_baja_su_tension(self):
        """H2: hasta 0.4.0, pasar un Ø5 a 5,6 mm de largo lo cambiaba de «agujero» a «entalla» y bajaba de 2,35 a 1,92 MPa."""
        antes = 0.0
        for entre in (0.0, 0.4, 0.6, 1.0, 2.0, 4.0, 8.0):
            x = medir(atravesada(entre, 2.5), (0.0, -entre / 2 - 2.5), (0, 1, 0), 2.5)
            self.assertEqual(x.tipo, "hole")
            neta = 26 - 5 - entre
            s = CO.borde_de_agujero(26 / neta, 0, 0, 0, x.radio, x.ancho, 3.0, k=x.k, lados=x.lados, sube=x.sube)
            self.assertGreater(s, 0.995 * antes, entre)
            antes = s
        self.assertAlmostEqual(antes, 2.773 * 26 / 13, delta=0.05 * antes)                      # el último, con su número

    def test_un_agujero_junto_al_borde_sube_mas_que_en_el_medio(self):
        """H5. Placa de 40 con un Ø6 y `queda` mm de material a un lado: tensión en su borde entre la de la sección bruta."""
        x = {q: medir(box(-60, -20, 60, 20).difference(Point(0, -20 + q + 3).buffer(3, quad_segs=64)), (0.0, -20 + q),
                      (0, 1, 0), 3.0) for q in (17.0, 3.0, 1.5, 0.8)}
        self.assertAlmostEqual(x[17.0].sube, 1.0, places=3)
        self.assertGreater(x[1.5].sube, 1.1)
        self.assertGreater(x[0.8].sube, 1.3 * x[1.5].sube / 1.1)
        for a in x.values():
            self.assertAlmostEqual(a.ancho, 40, delta=0.05)

    def test_dos_agujeros_juntos_contra_elementos_finitos(self):
        # (radio del que se mira, radio del otro, material entre los dos, ángulo con la carga, K sobre la tensión lejana)
        for r, r2, separa, grados, ef in ((2.5, 2.5, 1, 45, 4.80), (2.5, 2.5, 2.5, 45, 3.75), (2.5, 2.5, 5, 60, 3.61),
                                          (2.5, 2.5, 1, 30, 3.58), (4, 1.5, 1, 60, 5.54), (4, 1.5, 3, 60, 4.35),
                                          (2.5, 2.5, 5, 90, 3.18)):
            k = 3 * CO.con_vecino(r, separa, math.sin(math.radians(grados)) ** 2)
            self.assertGreater(k, 0.97 * ef)
            self.assertLess(k, 1.30 * ef)
        self.assertEqual(CO.con_vecino(2.5, 1.0, 0.0), 1.0)                                     # en fila se tapan

    def test_un_vecino_que_la_seccion_ya_corta_no_cuenta_dos_veces(self):
        agujeros = unary_union([Point(0, y).buffer(r, quad_segs=64) for y, r in ((0, 3), (6, 1.2), (-6, 1.2))])
        tira = box(-60, -9, 60, 9).difference(agujeros)
        g = affinity.translate(tira, 0, 3)                                                      # el origen, en el borde del grande
        # por el centro, la sección neta ya descuenta los dos de al lado: 18 − 6 − 2·2,4 = 7,2 de los 12 que deja él solo
        for _, de_lado, neta in HU.forma([g], *HU.en([g]), 3.0, CO._tramos).vecinos:
            self.assertAlmostEqual(de_lado, 1.0, places=6)
            self.assertAlmostEqual(neta, 7.2 / 12, delta=0.01)
        self.assertLess(medir(tira, (0.0, -3.0), (0, 1, 0), 3.0).sube, 1.0 + 0.1)               # a 1,8 mm suben ya casi nada
        una = box(-60, -9, 60, 9).difference(Point(0, 0).buffer(3, quad_segs=64)).difference(Point(5, 5).buffer(1.2, quad_segs=64))
        self.assertGreater(medir(una, (0.0, 3.0), (0, -1, 0), 3.0).sube, 1.1)                   # en diagonal, sí

    def test_el_ojo_del_que_cuelga_algo_contra_elementos_finitos(self):
        # (ancho, radio, del centro al final, K sobre la sección neta): barra con pasador
        for w, r, e, ef in ((12, 2.5, 10, 2.61), (12, 2.5, 6, 3.14), (12, 2.5, 4.5, 3.93), (12, 4, 6, 2.94),
                            (20, 2.5, 10, 4.27), (30, 2.5, 15, 6.37), (30, 2.5, 5, 9.56)):
            x = 2 * r / w
            k = CO.ojo(x, (e - r) / (w / 2 - r)) * CO.agujero_traccion(x)
            self.assertGreater(k, 0.96 * ef)
            self.assertLess(k, 1.55 * ef)

    def test_ninguna_k_pasa_de_la_que_se_usa_para_decidir_que_se_mide(self):
        """El plausible 1 de la revisión de C12: la cota que decide si un sitio se mide quedaba hasta 1,39 veces por debajo
        de su K, y se podía saltar el que manda."""
        for queda in (0.2, 0.6, 2.0):
            for a in (1.0, 3.0, 12.0):
                for holgado in (0.0, 5.0, 60.0):
                    w = 2 * (a + queda) + holgado
                    sube = max(CO.descentrado(a, a + queda, w), CO.con_vecino(a, queda))
                    for k in (0.5, 1.0, 10.0):
                        self.assertLess(CO.borde_de_agujero(1, 0, 0, 0, a, w, 3, k=k, lados=1 / k, sube=sube), JU.TOPE_K)
        for h in (1.0, CO.ALCANCE_MM):
            self.assertLess(CO.entalla(h, 0.05, 50.0), JU.TOPE_K)


class LoQueSeMide(unittest.TestCase):
    """Mutantes de la revisión de C12 que ninguna prueba notaba."""

    def test_un_escalon_de_medio_milimetro_no_es_liso(self):
        x = medir(unary_union([box(-50, -6, 0, 6.5), box(0, -6, 50, 6)]), (0.0, 6.0), (1, 1, 0), math.nan)
        self.assertEqual(x.tipo, "step_change")
        self.assertAlmostEqual(x.alto, 0.5, delta=0.01)

    def test_un_escalon_de_un_solo_lado_a_flexion_lleva_la_k_de_traccion_sobre_la_tension_en_el_punto(self):
        x = CO.Sitio("step_change", 8.0, 8.0, 13.0, 0.0, 1.0)
        s, k = CO.en_el_sitio(x, 8.0, 0.0, 16.0 / 13.0)
        self.assertGreater(k, 1.2)
        self.assertAlmostEqual(s, 8.0 * k)
        dos, _ = CO.en_el_sitio(CO.Sitio("step_change", 8.0, 8.0, 13.0, 8.0, 1.0), 8.0, 0.0, 16.0 / 13.0)
        self.assertLess(dos, s)                                                                  # igual a los dos lados, menos

    def _junto(self, forma, corte_en, arista, normal):
        """Una sola sección por x = corte_en y una sola arista, la que pasa por `arista` a lo largo de z."""
        p = np.array([*arista, 0.0])
        n = np.array([normal], dtype=float) / np.linalg.norm(normal)
        a = CO.Aristas(np.array([p - Z]), np.array([p + Z]), n, np.array([Z]), np.array([math.nan]),
                       np.array([math.pi / 2]), np.array([False]))
        [(_, lo, _, hi)] = [forma.intersection(LineString([(corte_en, -99), (corte_en, 99)])).bounds]
        rama = N(maciza=box(lo, -1.5, hi, 1.5))
        q = np.array([corte_en, 0, 0.0])
        c = JU.Corte(N(suelto=None, derechas=None, cota=False, s=corte_en), 0, rama, q, X, Y, Z, False, X, q)
        return JU.Junto(None, a, [c], []).pares

    def test_una_seccion_junto_a_una_esquina_de_pared_inclinada_vale_para_ella(self):
        """La pared se estrecha 15° y la sección más cercana pasa a medio milímetro: la esquina le queda 0,13 mm por fuera."""
        e = math.tan(math.radians(15))
        cuna = Polygon([(0, -6), (20, -6 + 20 * e), (20, 6 - 20 * e), (0, 6)])
        forma = unary_union([box(-50, -12, 0, 12), cuna])
        self.assertEqual(len(self._junto(forma, 0.5, (0.0, 6.0), (1, 1, 0))), 1)
        self.assertEqual(len(self._junto(forma, 1.7, (0.0, 6.0), (1, 1, 0))), 0)                 # y a más de CERCA_MM, no

    def test_dos_secciones_pegadas_a_cada_esquina_viva(self):
        """Los dos lados de un hombro se cortan a 0,02 mm de él: a más, con la pared inclinada, la tensión es otra."""
        import cadquery as cq
        ancha, fina = (cq.Workplane("XY").box(w, h, 3).translate((0, h / 2, 0)) for w, h in ((24, 24), (12, 60)))
        forma = ancha.union(fina)
        malla = GA.malla(forma.val().wrapped)
        ar = CO.aristas(malla)
        self.assertTrue(np.isnan(ar.radio).any())
        ctx = N(_mallas={"p": malla}, _aristas={"p": ar}, paso=1.0)
        s = np.array(O._estaciones_de_malla(ctx, "p", np.array([0.0, 2.5, 0.0]), Y, 0.0, 50.0))
        for sg in (-1, 1):
            self.assertLess(np.abs(s - (21.5 + sg * 0.02)).min(), 1e-6)
        self.assertLessEqual(RA.JUNTO_MM, 0.02)


class Cortes(unittest.TestCase):
    def test_el_corte_de_una_pieza_con_agujeros_es_el_de_su_geometria(self):
        import cadquery as cq
        pieza = cq.Workplane("XY").box(40, 20, 6).faces(">Z").workplane().hole(8)
        malla = GA.malla(pieza.val().wrapped)
        e1, e2 = GA.base(Z)
        [[g], fuera] = GA.cortes(malla, np.zeros(3), Z, e1, e2, [1.0, 4.0])
        self.assertEqual((len(g.interiors), fuera), (1, []))
        self.assertAlmostEqual(g.area, 800 - math.pi * 16, delta=0.05)
        # de través por el agujero, dos caras; y sus coordenadas, en la base que se pide
        caras = GA.cortes(malla, np.array([0, 0, 0.0]), X, Y, Z, [0.0])[0]
        self.assertEqual(sorted(tuple(round(x, 2) for x in c.bounds) for c in caras), [(-10, -3, -4, 3), (4, -3, 10, 3)])
        # con la base cambiada de mano, lo mismo
        self.assertAlmostEqual(sum(c.area for c in GA.cortes(malla, np.zeros(3), X, Z, Y, [0.0])[0]), 72, delta=0.02)

    def test_un_plano_que_pasa_por_una_cara_da_la_seccion_de_un_lado(self):
        import cadquery as cq
        pieza = cq.Workplane("XY").box(10, 10, 10).union(cq.Workplane("XY").box(4, 4, 10).translate((0, 0, 10)))
        e1, e2 = GA.base(Z)
        [[a], [b], [c]] = GA.cortes(GA.malla(pieza.val().wrapped), np.zeros(3), Z, e1, e2, [5.0 - 1e-6, 5.0, 5.0 + 1e-6])
        self.assertEqual([round(x.area, 3) for x in (a, b, c)], [100, 100, 16])


class TorsionDeUnRectangulo(unittest.TestCase):
    def test_contra_la_serie_de_saint_venant(self):
        """El plausible de C12: 0,208·A·t en todo. En una pletina es un 60 % de más tensión de la que hay."""
        n = np.arange(1, 60, 2)
        for b in (1.0, 1.5, 2.0, 4.0, 10.0):                                                      # t = 1
            j = 1 / 3 - 64 / (math.pi ** 5 * b) * np.sum(np.tanh(n * math.pi * b / 2) / n ** 5)
            w = j * b / (1 - 8 / math.pi ** 2 * np.sum(1 / (n ** 2 * np.cosh(np.minimum(n * math.pi * b / 2, 300)))))
            self.assertAlmostEqual(SE.beta_rectangulo(b), j, delta=0.005 * j)
            self.assertAlmostEqual(SE.alfa_rectangulo(b) * b, w, delta=0.005 * w)
            self.assertAlmostEqual(SE.k_torsion_maciza(box(0, 0, 3 * b, 3)), 27 * w, delta=0.006 * 27 * w)


class TornillosCasiEnLinea(unittest.TestCase):
    def test_uno_que_se_aparta_una_decima_no_mete_mil_newton(self):
        """El plausible 2 de la revisión de C12: 0,1 N·m alrededor de la línea de tres tornillos daba 0 N alineados y 1000 N por
        tornillo con uno a 0,1 mm de ella."""
        def peor(aparta):
            partes = SE.en_tornillos(np.array([[0, 0, 0], [5, aparta, 0], [12, 0, 0]], dtype=float), np.zeros(3),
                                     np.array([0.1, 0, 0]), np.zeros(3))
            f, m = SE._suma(partes, np.zeros(3))
            np.testing.assert_allclose(f, 0, atol=1e-9)
            np.testing.assert_allclose(m, [0.1, 0, 0], atol=1e-9)                                # la carga entera, siempre
            return max(float(np.linalg.norm(x)) for _, x, _ in partes)
        self.assertLess(peor(0.0), 1e-9)
        self.assertLess(peor(0.1), 25.0)
        # sin saltos al apartarlo, y con brazo de verdad, la del equilibrio: 0,1/0,006 entre los dos lados
        pasos = [peor(x) for x in np.linspace(0, 8, 81)]
        self.assertLess(max(abs(b - a) for a, b in zip(pasos, pasos[1:])), 12.0)
        self.assertAlmostEqual(peor(8.0), 0.1 / 0.008, delta=0.2)


class DetrasDeUnBrazo(unittest.TestCase):
    """Un hueco justo detrás de donde un brazo se une a la pieza (D-200), contra el cálculo plano del que sale la tabla."""

    def test_la_tabla_da_lo_calculado_y_no_baja_al_acercarse_ni_al_crecer(self):
        tira, flexa = DT.cuanto(1.0, 0.2, True)
        self.assertAlmostEqual(tira, 5.75, places=6)
        self.assertAlmostEqual(flexa, 2.24, places=6)
        # entre dos de la tabla: 0,75 y 0,2 altos del brazo, el hueco delante, 3,60 y 1,57
        tira, flexa = DT.cuanto(0.75, 0.2, True)
        self.assertGreater(tira, 3.60)
        self.assertGreater(flexa, 1.57)
        for redondo in (True, False):
            for a in (0.1, 0.3, 0.7, 2.0, 5.0):
                for k in (0, 1):
                    v = [DT.cuanto(a, t, redondo)[k] for t in (0.03, 0.1, 0.3, 0.5, 0.9, 1.4)]
                    self.assertEqual(v, sorted(v, reverse=True))
                    self.assertGreaterEqual(DT.cuanto(a * 1.5, 0.2, redondo)[k], DT.cuanto(a, 0.2, redondo)[k])

    def test_solo_cuenta_si_el_hueco_esta_delante_y_el_material_se_abre(self):
        import cadquery as cq
        from trimesh import Trimesh

        def detras(ancho, x, tornillos=()):
            """Un brazo de 8 a lo largo de x que llega a una pieza de `ancho`, con la cara en x = 10 y el agujero en `x`."""
            g = cq.Workplane("XY").box(20, ancho, 4).union(cq.Workplane("XY").box(20, 8, 4).translate((20, 0, 0)))
            g = g.cut(cq.Workplane("XY").cylinder(20, 2.0).translate((x, 0, 0))).val()
            v, f = g.tessellate(0.01, 0.1)
            m = Trimesh([p.toTuple() for p in v], f)
            e1, e2 = GA.base(X)
            [cara] = GA.cortes(m, np.array([10.02, 0, 0]), X, e1, e2, [0.0])[0]
            suelto = N(centro=np.array([20.0, 0, 0]))
            c = JU.Corte(N(suelto=suelto, derechas=None, cota=False, s=0.0, propios=None, a_lo_largo=0.0), 0, N(maciza=cara),
                         np.array([10.02, 0, 0]), X, e1, e2, False, X, np.array([10.02, 0, 0]))
            return DT.huecos([c], m, CO.aristas(m), tornillos, [])
        [d] = detras(40.0, 7.0)                                       # a 1 mm de la cara
        self.assertAlmostEqual(d.medio, 4.0, places=3)
        self.assertAlmostEqual(d.medio_hondo, 2.0, places=3)
        self.assertAlmostEqual(d.tira, DT.cuanto(0.25, 1.02 / 8, True)[0], delta=0.02)
        self.assertEqual(detras(8.0, 7.0), [])                        # la pieza no se abre: es un agujero en una tira
        self.assertEqual(detras(40.0, -5.0), [])                      # a 13 mm: la carga ya se ha repartido
        self.assertEqual(detras(40.0, 20.0), [])                      # en el brazo, no detrás de él
        self.assertEqual(detras(40.0, 7.0, [(np.array([7.0, 0, 9]), Z)]), [])      # el de un tornillo: por ahí sale la carga


if __name__ == "__main__":
    unittest.main()
