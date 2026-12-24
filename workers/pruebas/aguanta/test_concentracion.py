"""Las fórmulas de la tensión junto a un cambio de forma (encargo C12) contra lo publicado y contra un cálculo plano por
elementos finitos propio (tensión plana, triángulos cuadráticos, red de d/60 en el borde, 20-12-2026); y cómo se mide el
cambio de forma en la pieza."""

from __future__ import annotations

import math
import unittest
from types import SimpleNamespace as N

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from talos_trabajadores.aguanta import concentracion as CO
from talos_trabajadores.aguanta import geometria as GA
from talos_trabajadores.aguanta import junto as JU
from talos_trabajadores.aguanta import marco as MC
from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.aguanta import secciones as SE


class Formulas(unittest.TestCase):
    def test_agujero_a_traccion_es_el_de_howland(self):
        # Howland 1930, sobre la sección neta
        for d_w, k in ((0.0, 3.0), (0.1, 2.73), (0.2, 2.51), (0.3, 2.35), (0.4, 2.24), (0.5, 2.16)):
            self.assertAlmostEqual(CO.agujero_traccion(d_w), k, delta=0.015 * k)

    def test_borde_de_agujero_en_placa_ancha_es_kirsch(self):
        r, ancho = 1.0, 1e6
        self.assertAlmostEqual(CO.borde_de_agujero(10, 0, 0, 0, r, ancho, 3), 30, places=3)
        self.assertAlmostEqual(CO.borde_de_agujero(0, 0, 0, 10, r, ancho, 3), 40, places=3)          # cortante puro: 4·τ
        # a dos radios del centro: 1 + (1/2)²/2 + 3·(1/2)⁴/2 = 1,219
        self.assertAlmostEqual(CO.borde_de_agujero(10, 0, 0, 0, r, ancho, 3, 2.0), 12.19, places=2)
        # nunca por debajo de la de la viga
        self.assertGreater(CO.borde_de_agujero(10, 0, 0, 0, r, ancho, 3, 50.0), 10)

    def test_agujero_en_una_tira_contra_elementos_finitos(self):
        # (ancho, d, modo) → tensión en el borde con N = 1 N o M = 1 N·mm por mm de grueso
        for w, d, n, m, ef in ((20, 8, 1, 0, 0.1895), (20, 8, 0, 1, 0.0126), (20, 14, 1, 0, 0.3533), (20, 14, 0, 1, 0.0311),
                               (20, 2, 1, 0, 0.1518)):
            inercia = (w ** 3 - d ** 3) / 12
            s = CO.borde_de_agujero(n / (w - d), m / inercia, 0, 0, d / 2, w, 1)
            self.assertAlmostEqual(s, ef, delta=0.04 * ef)

    def test_agujero_con_cortante_contra_elementos_finitos(self):
        # tira de 1 mm de grueso con V = 1 N y un momento V·y en el centro del agujero: (ancho, d, y, tensión en el borde)
        for w, d, y, ef in ((20, 2, 0, 0.3064), (20, 6, 0, 0.3679), (20, 8, 0, 0.4252), (20, 8, 4, 0.4279), (20, 8, 20, 0.4679),
                            (20, 8, 60, 0.8381), (18, 6, 0, 0.4279), (18, 6, 54, 0.7738)):
            s = CO.borde_de_agujero(0.0, 12 * y / (w ** 3 - d ** 3), 0.0, 1.5 / (w - d), d / 2, w, 1.0)
            self.assertGreater(s, 0.87 * ef)
            self.assertLess(s, 1.42 * ef)

    def test_escalon_con_radio_contra_elementos_finitos(self):
        # (D, d, r, K a tracción, K a flexión)
        for a, d, r, kn, km in ((20, 12, 2, 2.020, 1.648), (20, 12, 4, 1.651, 1.372), (20, 12, 1, 2.539, 2.043),
                                (24, 12, 3, 1.843, 1.479), (30, 10, 2, 2.063, 1.576), (16, 12, 8, 1.388, 1.214)):
            h = (a - d) / 2
            self.assertAlmostEqual(CO.escalon(h / r, 2 * h / a, "traccion"), kn, delta=0.05 * kn)
            self.assertAlmostEqual(CO.escalon(h / r, 2 * h / a, "flexion"), km, delta=0.05 * km)

    def test_entalla_en_sus_dos_limites(self):
        self.assertAlmostEqual(CO.entalla(1.0, 1.0, 1e6), 3.06, delta=0.05)       # media caña poco honda
        self.assertAlmostEqual(CO.entalla(1e6, 1.0, 1.0), 4 / (2 * math.atan(1) + 1), delta=0.02)   # honda: Neuber
        self.assertEqual(CO.entalla(0.0, 1.0, 1.0), 1.0)

    def test_esquina_viva_por_encima_de_los_elementos_finitos_a_la_misma_distancia(self):
        # (D, d, distancia, K a tracción, K a flexión): la tensión a `distancia` de la esquina
        for a, d, x, kn, km in ((18, 12, 1.0, 1.310, 1.088), (18, 12, 1.5, 1.182, 1.053), (18, 10.6, 1.5, 1.175, 1.043),
                                (30, 10, 1.0, 1.348, 1.046), (40, 4, 1.0, 1.090, 1.000)):
            h, r = (a - d) / 2, CO.radio_de_viva(x)
            for modo, ef in (("traccion", kn), ("flexion", km)):
                k = CO.escalon(h / r, 2 * h / a, modo)
                self.assertGreater(k, ef)
                self.assertLess(k, 1.16 * ef)


class EntreCapas(unittest.TestCase):
    """Lo que va de capa a capa junto a una esquina (encargo C14, D-202) contra un cálculo 3D propio por elementos finitos
    (tetraedros cuadráticos, placas de 4 mm, a la distancia de `distancia_viva` de una esquina viva o en la curva; 20-12-2026)."""

    def test_una_l_contra_elementos_finitos(self):
        # (b, w, τ con M = 1 N·mm en el brazo, τ con V = 1 N): brazo de w × 4 mm que sale de un tronco de b × 4, 50 de alto
        t = 4.0
        for b, w, m, v in ((10, 7, 0.02746, 0.17663), (16, 12, 0.01858, 0.16403), (24, 24, 0.01285, 0.1628),
                           (40, 7, 0.01972, 0.15732), (40, 24, 0.01077, 0.15624)):
            f = CO.entre_capas(w, 50.0, b, t, 6 / (w * t * t), 0.0, 0.0)
            self.assertGreater(f, 0.95 * m, (b, w))
            self.assertLess(f, 1.2 * m, (b, w))
            f = CO.entre_capas(w, 50.0, b, t, 0.0, 1.0, 0.0)
            self.assertGreater(f, 0.95 * v, (b, w))
            self.assertLess(f, 1.2 * v, (b, w))

    def test_un_hombro_contra_elementos_finitos(self):
        # (b, h, r, τ/σ con flexión a lo fino, τ/τ de la torsión, τ/(V/t²)): tira de b × 4 que entra en otra h más ancha
        t = 4.0
        for b, h, r, m, tt, v in ((24, 30, 0, 0.499, 1.138, 1.551), (24, 2, 0, 0.144, 0.861, 0.891), (12, 30, 0, 0.401, 0.967, 1.755),
                                  (40, 40, 0, 0.625, 1.305, 1.601), (24, 16, 1, 0.647, 1.319, 2.142), (24, 16, 4, 0.494, 1.144, 1.454)):
            largo, alfa = max(2.5 * b, 8 * t), SE.alfa_rectangulo(b / t) * b * t * t
            radio = r or None
            for f, ef, tope in ((CO.entre_capas(b, h, largo, t, 1.0, 0.0, 0.0, radio), m, 1.3),
                                (CO.entre_capas(b, h, largo, t, 0.0, 0.0, 1 / alfa, radio), tt / alfa, 1.3),
                                (CO.entre_capas(b, h, largo, t, 0.0, 1.0, 0.0, radio), v / t ** 2, 1.75)):
                self.assertGreater(f, 0.95 * ef, (b, h, r))
                self.assertLess(f, tope * ef, (b, h, r))

    def test_la_tira_que_sigue_mas_alla_no_retuerce_lo_ancho(self):
        a, b = (CO.entre_capas(10, 50, 10, 4, 1.0, 0.0, 0.0, acaba=x) for x in (True, False))
        self.assertGreater(a, 1.5 * b)

    def test_lo_que_gira_es_la_parte_del_momento_que_se_queda_en_lo_ancho(self):
        """D-294: `acaba` es la parte del momento de la tira que lleva lo ancho retorciéndose; True y False son 1 y 0."""
        def tau(x):
            return CO.entre_capas(10, 50, 10, 4, 1.0, 0.0, 0.0, acaba=x)
        self.assertEqual(tau(True), tau(1.0))
        self.assertEqual(tau(False), tau(0.0))
        self.assertLess(tau(0.0), tau(0.5))
        self.assertLess(tau(0.5), tau(1.0))
        self.assertEqual(tau(1.7), tau(1.0))
        self.assertEqual(tau(-1.0), tau(0.0))

    def test_con_radio_nunca_por_debajo_de_la_viva(self):
        viva = CO.entre_capas(24, 16, 60, 4, 1.0, 0.0, 0.0)
        con = [CO.entre_capas(24, 16, 60, 4, 1.0, 0.0, 0.0, r) for r in (0.5, 1.0, 2.0, 4.0, 8.0, 40.0)]
        self.assertEqual(con, sorted(con, reverse=True))
        self.assertGreaterEqual(min(con), viva)


def _perfil(forma):
    """El «corte» de medir() de una pieza de perfil plano (x a lo largo del tramo, y hacia fuera) y 10 mm de fondo."""
    def corte(o, m, e1, e2):
        z = np.array([0.0, 0.0, 1.0])
        if abs(float(m @ z)) > 0.99:
            giro = [e1[0], e2[0], e1[1], e2[1]]                 # de las coordenadas del corte a (x, y)
            from shapely import affinity
            g = affinity.translate(forma, -float(o[0]), -float(o[1]))
            g = affinity.affine_transform(g, [giro[0], giro[2], giro[1], giro[3], 0, 0])
            return [g]
        return [box(-5, -5, 5, 5)]
    return corte


class Medir(unittest.TestCase):
    X, Y, Z = np.eye(3)

    def mide(self, forma, p, normal, radio):
        n = np.asarray(normal, dtype=float)
        return CO.medir(_perfil(forma), np.array([*p, 0.0]), n / np.linalg.norm(n), self.X, self.Z, radio)

    def test_escalon_con_redondeo(self):
        forma = unary_union([box(-50, -10, 0, 10), box(0, -6, 50, 6)])
        curva = box(0, 6, 2, 8).difference(Point(2, 8).buffer(2, quad_segs=64))
        x = self.mide(unary_union([forma, curva]), (2.0, 6.0), (0, 1, 0), 2.0)
        self.assertEqual(x.tipo, "step_change")
        self.assertAlmostEqual(x.alto, 4, delta=0.02)
        self.assertAlmostEqual(x.fino, 12, delta=0.05)
        self.assertAlmostEqual(x.otro, 4, delta=0.05)

    def test_agujero_y_su_medio_lado_no_es_un_escalon(self):
        forma = box(-50, -10, 50, 10).difference(Point(0, 0).buffer(4, quad_segs=64))
        x = self.mide(forma, (0.0, -4.0), (0, 1, 0), 4.0)
        self.assertEqual(x.tipo, "hole")
        self.assertAlmostEqual(x.radio, 4, delta=0.05)
        self.assertAlmostEqual(x.ancho, 20, delta=0.05)

    def test_un_agujero_de_al_lado_no_hace_mas_alto_el_escalon(self):
        forma = unary_union([box(-50, -10, 0, 10), box(0, -6, 50, 6)])
        con = forma.difference(Point(3.0, 2.0).buffer(1.5))
        a, b = (self.mide(g, (0.0, 6.0), (1, 1, 0), math.nan) for g in (forma, con))
        self.assertEqual((a.tipo, b.tipo), ("step_change", "step_change"))
        self.assertAlmostEqual(a.fino, b.fino, places=6)
        self.assertAlmostEqual(a.alto, b.alto, places=6)

    def test_ranura_y_borde_liso(self):
        forma = box(-50, -6, 50, 6).difference(box(-1, 3, 1, 7))
        x = self.mide(forma, (1.0, 3.0), (-1, 1, 0), math.nan)
        self.assertEqual(x.tipo, "notch")
        self.assertAlmostEqual(x.alto, 3, delta=0.05)
        self.assertAlmostEqual(x.distancia, 4.5, delta=0.05)                     # media pared: quedan 9 mm
        self.assertEqual(self.mide(box(-50, -6, 50, 6), (0.0, 6.0), (0, 1, 0), 5.0).tipo, "plain")

    def test_lo_que_mide_una_l_y_una_tira_que_la_cruza(self):
        """Un brazo de 10 que sale de un tronco de 24 que sube 35 por encima: lo ancho a lo largo del brazo, el grueso a lo largo
        de la arista (10 en `_perfil`) y lo que sigue el brazo por su mitad (acaba en el tronco, o lo cruza y sigue 50)."""
        for desde, sigue in ((-24.0, 24.0), (-74.0, 74.0)):
            forma = unary_union([box(desde, -5, 50, 5), box(-24, -5, 0, 40)])
            x = self.mide(forma, (0.0, 5.0), (1, 1, 0), math.nan)
            self.assertEqual(x.tipo, "step_change")
            self.assertAlmostEqual(x.fino, 10, delta=0.05)
            self.assertAlmostEqual(x.alto, 35, delta=0.05)
            self.assertAlmostEqual(x.fondo, 24, delta=0.05)
            self.assertAlmostEqual(x.hondo, 10, delta=0.05)
            self.assertAlmostEqual(x.sigue, sigue, delta=0.05)

    def test_con_radio_lo_que_sigue_se_cuenta_desde_donde_empieza_lo_ancho(self):
        """Hallazgo 3 (a) de la revisión de C14: con r = 3 en la esquina de la L, lo ancho se medía desde pasada la curva y lo
        que sigue el brazo desde la esquina: 3 mm de más daban por seguida una L (D-293). Los dos, desde el mismo sitio."""
        for desde, acaba in ((-24.0, True), (-74.0, False)):
            forma = unary_union([box(desde, -5, 50, 5), box(-24, -5, 0, 40)])
            curva = box(0, 5, 3, 8).difference(Point(3, 8).buffer(3, quad_segs=64))
            x = self.mide(unary_union([forma, curva]), (3 - 3 / math.sqrt(2), 8 - 3 / math.sqrt(2)), (1, 1, 0), 3.0)
            self.assertEqual(x.tipo, "step_change")
            self.assertEqual(x.sigue <= x.fondo + JU.ACABA_MM, acaba, (desde, x.sigue, x.fondo))

    def test_en_una_ranura_lo_ancho_se_mide_desde_la_pared_de_cada_esquina(self):
        """Las dos esquinas del fondo de una ranura de 2 mm: lo ancho sigue 49 mm desde la pared de cada una, no desde la de
        enfrente (con la de enfrente salía 0 y la esquina se quedaba sin la fila de capa a capa)."""
        forma = box(-50, -6, 50, 6).difference(box(-1, 3, 1, 7))
        for p, n in (((1.0, 3.0), (-1, 1, 0)), ((-1.0, 3.0), (1, 1, 0))):
            x = self.mide(forma, p, n, math.nan)
            self.assertEqual(x.tipo, "notch")
            self.assertAlmostEqual(x.fondo, 49, delta=0.05)
            self.assertAlmostEqual(x.sigue, 49, delta=0.05)

    def test_un_brazo_lejos_no_hace_mas_alto_el_hombro_de_al_lado(self):
        """Un hombro de 6 mm donde la tira entra en lo ancho y, 20 mm más allá, un brazo que sube 20: el perfil lo ve como una
        entalla de 20, pero lo que sube junto a la esquina, del lado de lo ancho, son 6, y enfrente no hay pared cerca."""
        forma = unary_union([box(-40, -12, 0, 12), box(0, -6, 60, 6), box(20, 6, 26, 26)])
        x = self.mide(forma, (0.0, 6.0), (1, 1, 0), math.nan)
        self.assertEqual(x.tipo, "notch")
        self.assertAlmostEqual(x.alto, 20, delta=0.05)
        self.assertAlmostEqual(x.alto_lado, 6, delta=0.05)
        self.assertAlmostEqual(x.fondo, 40, delta=0.05)
        self.assertFalse(x.ranura)
        r = self.mide(box(-50, -6, 50, 6).difference(box(-1, 3, 1, 7)), (1.0, 3.0), (-1, 1, 0), math.nan)
        self.assertTrue(r.ranura)

    def test_la_distancia_a_la_esquina_viva_es_media_pared_y_un_milimetro_como_poco(self):
        self.assertEqual([CO.distancia_viva(x) for x in (0.8, 2.0, 3.0, 12.0)], [1.0, 1.0, 1.5, 6.0])


class AristasDeLaMalla(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import cadquery as cq
        import trimesh
        forma = cq.Workplane().box(40, 20, 3).union(cq.Workplane().box(80, 12, 3)).edges("|Z").edges(
            cq.selectors.BoxSelector((19, -7, -5), (21, 7, 5))).fillet(2).faces(">Z").workplane().hole(8)
        v, t = forma.val().tessellate(0.005, 0.1)
        cls.malla = trimesh.Trimesh([x.toTuple() for x in v], t, process=True)
        cls.a = CO.aristas(cls.malla)

    def test_el_radio_de_cada_curva_hacia_dentro_y_las_esquinas_vivas(self):
        a, medio = self.a, (self.a.p0 + self.a.p1) / 2
        agujero = np.hypot(medio[:, 0], medio[:, 1]) < 4.2
        redondeo = (medio[:, 0] > 19) & ~agujero
        viva = (medio[:, 0] < -19) & ~agujero
        self.assertGreater(agujero.sum(), 20)
        np.testing.assert_allclose(a.radio[agujero], 4.0, rtol=0.02)
        self.assertGreater(redondeo.sum(), 4)
        np.testing.assert_allclose(a.radio[redondeo], 2.0, rtol=0.03)
        self.assertEqual(viva.sum(), 2)
        self.assertTrue(np.isnan(a.radio[viva]).all())
        self.assertEqual(len(a), (agujero | redondeo | viva).sum())              # las de fuera no cuentan

    def test_en_un_agujero_mandan_las_dos_aristas_de_los_costados(self):
        a, medio = self.a, (self.a.p0 + self.a.p1) / 2
        x = np.array([1.0, 0.0, 0.0])
        mandan = [j for j in range(len(a)) if np.hypot(*medio[j, :2]) < 4.2 and a.manda(j, x)]
        self.assertTrue(2 <= len(mandan) <= 4, len(mandan))
        for j in mandan:
            self.assertGreater(abs(medio[j, 1]), 3.95)
        # a lo largo del agujero no estrecha nada
        self.assertFalse(any(a.manda(j, np.array([0.0, 0.0, 1.0])) for j in range(len(a))))


class Marco(unittest.TestCase):
    """Los dos lados de un hueco. Por 1 mm de grueso."""

    @staticmethod
    def lados(x, h):
        s = np.ones_like(x)
        return [(sg * x, h * s, h ** 3 / 12 * s, h / 2 * s) for sg in (-1, 1)]

    def test_hueco_recto_a_cortante_es_el_marco_de_libro(self):
        # dos lados rectos de canto 4 y largo 30, con V = 10 N: en las puntas cada uno flexa V·L/4 = 75 N·mm
        s = np.linspace(0, 30, 61)
        sigma, tangente = MC.marco(s, self.lados(np.full(61, 8.0), 4.0), np.zeros(61), 10 * (s - 15))
        self.assertAlmostEqual(sigma[0], 6 * 75 / 4 ** 2, delta=0.02 * 28)
        self.assertAlmostEqual(sigma[-1], sigma[0], places=6)
        self.assertEqual(float(tangente.max()), 0.0)

    def test_lados_torcidos_por_encima_de_los_elementos_finitos_y_la_seccion_compuesta_muy_por_debajo(self):
        # dos lados de canto `c` (cortado recto) a `ang`; (tensión con N = 1 N, con M = 1 N·mm)
        for ang, abre, c, en, em in ((45, 16, 3, 2.2294, 0.2512), (45, 16, 4, 1.1195, 0.1171), (45, 16, 6, 0.4695, 0.0498),
                                     (45, 16, 8, 0.2570, 0.0246), (25, 16, 4, 1.4014, 0.1474), (25, 16, 8, 0.3550, 0.0320)):
            t = math.tan(math.radians(ang))
            alto, oblicuo = abre / t, c * math.sqrt(1 + t * t)
            oblicuo = c / math.cos(math.radians(ang))
            s = np.linspace(-alto, alto, 201)
            x = (alto - np.abs(s)) * t + oblicuo / 2
            for n, m, ef in ((1, 0, en), (0, 1, em)):
                sigma, _ = MC.marco(s, self.lados(x, oblicuo), np.full(201, n), np.full(201, m))
                self.assertGreater(sigma.max(), ef)
                self.assertLess(sigma.max(), 1.75 * ef)
            compuesta = 1 / (2 * oblicuo)
            self.assertLess(compuesta, 0.2 * en)

    def test_lo_que_retuerce_un_lado_torcido_va_con_la_torsion_de_su_seccion(self):
        """La flexión a lo fino de un lado torcido: τ = M·tan/k, con la k de cada sección y no con la de otra."""
        def con(ks):
            n, s = np.array([0.0, 0, 1]), np.linspace(0.0, 8.0, len(ks))
            cortes, filas = [], []
            for x, k in zip(s, ks):
                caras = [box(sg * (3 + x) - 1.5, -2, sg * (3 + x) + 1.5, 2) for sg in (-1, 1)]
                rama = O._rama_geo(caras, None, None)
                rama.k_torsion_maciza = k
                p = np.array([0.0, 0, x])
                cortes.append(JU.Corte(N(s=x), 0, rama, p, n, np.eye(3)[0], np.eye(3)[1], False, n, p))
                campo = (0.0, np.array([0.0, 0.5]), 0.0, np.zeros(2), np.zeros(2), np.zeros(2))
                fila = {"fields": [campo], "area_mm2": 24.0, "sigma_mpa": 1.0, "cut": cortes[-1]}
                filas.append({**fila, "solid": fila})
            lados = [tuple(np.array(v) for v in zip(*[(sg * (3 + x), 12.0, 9.0, 1.5) for x in s])) for sg in (-1, 1)]
            MC.dudas(filas, [MC.Hueco(cortes, np.array([1.0, 0.0]), lados)])
            return [f["tau_doubt_mpa"] for f in filas]
        ks = [40.0, 50.0, 80.0, 100.0, 160.0]
        # los dos lados a 45°: el momento a lo fino (J·g = 32 mm⁴ · 0,5 MPa/mm) retuerce entero
        np.testing.assert_allclose(con(ks), [32 * 0.5 / k for k in ks])

    def test_un_agujero_redondo_entero_o_a_medias_no_va_por_marco(self):
        """Con piezas de verdad: una tira de 20 × 3 con cada hueco, cortada por las alturas que se dicen, también con el
        tramo un poco torcido (encargo C13, H9: antes, un agujero cortado en diagonal pasaba por ranura)."""
        import cadquery as cq
        tira = cq.Workplane("XY").box(60, 20, 3)
        agujero, grande = tira.faces(">Z").workplane().hole(8), tira.faces(">Z").workplane().hole(16)
        losange = tira.cut(cq.Workplane("XY").polyline([(4, 0), (0, 4), (-4, 0), (0, -4)]).close().extrude(5, both=True))
        ranura = tira.faces(">Z").workplane().slot2D(24, 8).cutThruAll()

        def redondo(pieza, alturas, grados=0.0):
            malla, a = GA.malla(pieza.val().wrapped), math.radians(grados)
            n, e1, e2 = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0]), np.array([0, 0, 1.0])
            pasos = []
            for s, caras in zip(alturas, GA.cortes(malla, np.zeros(3), n, e1, e2, alturas)):
                (x0, _, x1, _), (x2, _, x3, _) = sorted(g.bounds for g in caras)
                c = JU.Corte(None, 0, None, s * n, n, e1, e2, False, n, s * n + (x0 + x3) / 2 * e1)
                pasos.append((c, [((p + q) / 2, 3 * (q - p), 0.0, (q - p) / 2) for p, q in ((x0, x1), (x2, x3))], (x1, x2)))
            return MC._redondo(malla, pasos, np.array([1.0, 0.0]))
        for grados in (0.0, 10.0, 30.0):
            self.assertTrue(redondo(agujero, np.linspace(-3.8, 3.8, 30), grados), grados)
            self.assertTrue(redondo(agujero, np.linspace(-3.8, -0.1, 15), grados), grados)
            self.assertFalse(redondo(ranura, np.linspace(-6, 6, 30), grados), grados)
        self.assertFalse(redondo(grande, np.linspace(-7.8, 7.8, 30)))                          # d/W = 0,8
        self.assertFalse(redondo(losange, np.linspace(-3.8, 3.8, 30)))


class EntreTornillos(unittest.TestCase):
    """D-170: la carga entra tornillo a tornillo."""

    POS = np.array([[6, 0, 0], [0, 6, 0], [-6, 0, 0], [0, -6, 0]], dtype=float)

    def test_el_reparto_suma_la_carga_entera(self):
        F, M, p = np.array([3.0, -5.0, 2.0]), np.array([0.1, 0.2, -0.5]), np.array([1.0, 2.0, 4.0])
        partes = SE.en_tornillos(self.POS, F, M, p)
        f, m = SE._suma(partes, p)
        np.testing.assert_allclose(f, F, atol=1e-12)
        np.testing.assert_allclose(m, M, atol=1e-12)
        # un par alrededor del eje del plato: M/(4·r) = 0,52/(4·0,006) = 21,7 N en cada uno
        for q, f, resto in SE.en_tornillos(self.POS, np.zeros(3), np.array([0, 0, 0.52]), np.zeros(3)):
            self.assertAlmostEqual(float(np.linalg.norm(f)), 0.52 / 0.024, places=6)
            self.assertAlmostEqual(float(f @ q), 0.0, places=9)

    def test_entre_los_tornillos_pasa_lo_que_ha_entrado(self):
        u, e1, e2 = np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])
        par = np.array([0, 0, 0.5])
        cero = np.zeros(3)
        carga = SE.Carga("cut", cero, cero, par, True, tornillos=[
            SE.EnTornillo(p, f, m) for p, f, m in SE.en_tornillos(self.POS, cero, par, cero)])
        punta = SE.Carga("pie", np.array([0.0, 40.0, 0.0]), cero, -par, True)
        forma = box(-1.5, -9, 1.5, 9)

        def momento(s):
            [f] = SE.en_estacion([carga, punta], cero, u, s, e1, e2, [forma])
            return f["m_nm"], f["v_n"]
        self.assertAlmostEqual(momento(-6.5)[0], 0.0, places=9)
        # pasado solo el de detrás (a −6): 20,8 N de lado, con su brazo
        m, v = momento(-3.0)
        self.assertAlmostEqual(v, 0.5 / 0.024, places=6)
        self.assertAlmostEqual(m, 0.5 / 0.024 * 0.003, places=6)
        # pasados los tres primeros; y pasado el último, el par entero y nada de lado
        self.assertAlmostEqual(momento(3.0)[0], 0.5 / 0.024 * 0.009 + 2 * 0.5 / 0.024 * 0.006, places=6)
        self.assertAlmostEqual(momento(6.5)[0], 0.5, places=9)
        self.assertAlmostEqual(momento(6.5)[1], 0.0, places=9)


class Torsion(unittest.TestCase):
    def test_una_astilla_junto_a_un_agujero_no_multiplica_la_torsion(self):
        grande, astilla = box(0, 0, 12, 3), box(14, 0, 14.2, 3)
        sola, dos = SE.k_torsion_maciza(grande), SE.k_torsion_maciza(unary_union([grande, astilla]))
        self.assertAlmostEqual(dos, sola, delta=0.01 * sola)
        # y en dos caras iguales, el doble
        self.assertAlmostEqual(SE.k_torsion_maciza(unary_union([grande, box(20, 0, 32, 3)])), 2 * sola, delta=1e-3 * sola)


class Ventana(unittest.TestCase):
    def test_el_cortante_flexa_los_dos_lados_de_una_ventana(self):
        caras = [box(-10, 0, -6, 3), box(6, 0, 10, 3)]

        class Rama:
            ventana = (10.0, 40.0)

            def __init__(self):
                self.caras = caras

            def props_caras(self):
                return [SE.propiedades(x) for x in caras]
        campo = (0.0, np.zeros(2), 0.0, np.zeros(2), np.zeros(2), np.array([12.0, 0.0]))
        f = {"s_mm": 12.0, "sigma_mpa": 1.0, "tau_mpa": 0.0, "fields": [campo]}
        JU.ventana(f, Rama())
        # cada lado lleva 6 N y flexa 6·13 = 78 N·mm a 13 mm del medio: 78·6/(3·4²) = 9,75 MPa más
        self.assertAlmostEqual(f["sigma_mpa"], 1.0 + 9.75, places=6)

    def test_en_el_borde_de_un_agujero_redondo_su_propia_ventana_no_cuenta_dos_veces(self):
        self.assertEqual(JU.de_la_ventana(0.5, (-3.0, 2.97), 3.0), 0.0)
        self.assertEqual(JU.de_la_ventana(0.5, (-3.0, 2.97), 1.2), 0.5)          # un tornillo en el lado de otro hueco
        self.assertEqual(JU.de_la_ventana(0.5, None, 1.2), 0.0)

    def test_la_duda_de_los_brazos_de_una_horquilla(self):
        """La torsión pasa por los dos brazos como ±F, y cada uno flexa F·s desde donde entra la carga."""
        from types import SimpleNamespace as N
        t = N(origen=np.zeros(3), u=np.array([0.0, 1.0, 0.0]), e1=np.array([0.0, 0.0, 1.0]), e2=np.array([1.0, 0.0, 0.0]))
        caras = [box(6.5, -6, 9.5, 6), box(-25.5, -6, -22.5, 6)]           # dos brazos de 12 × 3, a 32 mm
        e = N(propios=None, horquilla=(0.0, 30.0), s=20.0)
        filas = [{"cut": N(rama=N(calc=lambda g=g: SE.RamaCalc(g))), "sigma_mpa": 1.0, "torque_force_n": 5.0,
                  "point_mm": np.array([0.0, 20.0, z])} for g, z in zip(caras, (8.0, -24.0))]
        JU.dudas(filas, e, t, [], 0.0)
        # 5 N · 20 mm = 100 N·mm a lo ancho de 12 × 3: 6·100/(3·12²) = 1,39 MPa
        for f in filas:
            self.assertAlmostEqual(f["doubt_mpa"], 6 * 100 / (3 * 144), places=6)
            self.assertEqual(f["doubt_about"], "fork")
        # y el par de la junta (0,5 N·m en z), en el brazo de la rueda loca: 1,5·T/(1 + 1) al final de los brazos
        junta = SE.Carga("cut", np.zeros(3), np.zeros(3), np.zeros(3), True, (np.array([0.0, 0.0, 1.0]), 0.5),
                         {"near": np.array([0.0, 0.0, 8.0]), "idler": True})
        for f in filas:
            f["torque_force_n"] = 0.0
        JU.dudas(filas, e, t, [junta], 0.0)
        self.assertAlmostEqual(filas[0]["doubt_mpa"], 0.0, places=9)
        self.assertAlmostEqual(filas[1]["doubt_mpa"], 6 * (1.5 * 500 / 2 * 20 / 30) / (3 * 144), places=6)


if __name__ == "__main__":
    unittest.main()
