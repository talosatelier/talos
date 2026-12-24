"""Por dónde va cada carga hasta la sujeción, qué lleva cada corte y qué se dice cuando algo no se ha podido mirar
(encargo C13). Cada prueba con una pieza es un fallo de la revisión de C12: 0.4.0 daba otra cosa.

Los números de elementos finitos son de un cálculo propio (tetraedros cuadráticos, la tensión junto a una esquina viva a
media pared de ella o a 1 mm como poco), corrido el 20-12-2026 sobre estas mismas piezas."""

from __future__ import annotations

import math
import unittest
import unittest.mock
from types import SimpleNamespace as N

import numpy as np
from shapely.geometry import box

from aguanta import _comun as C

from talos_trabajadores.aguanta import apoyo as AP
from talos_trabajadores.aguanta import camino as CM
from talos_trabajadores.aguanta import cobertura as CB
from talos_trabajadores.aguanta import concentracion as CO
from talos_trabajadores.aguanta import geometria as GA
from talos_trabajadores.aguanta import hueco as HU
from talos_trabajadores.aguanta import junto as JU
from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.aguanta import ramales as RA
from talos_trabajadores.aguanta import secciones as SE

from test_parts import _aguanta_formas as F  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

G = 9.80665
X, Y, Z = np.eye(3)
SOSTENER, BLOQUEO = "hold_rodilla", "stall_rodilla"


def cajas(grueso: float, *cuales):
    """Una placa hecha de rectángulos (x0, y0, x1, y1), en el plato."""
    forma, *resto = [F.S.caja(x0, y0, F.Z0, x1, y1, F.Z0 + grueso) for x0, y0, x1, y1 in cuales]
    return forma.fuse(*resto).clean()


class ConPieza(C.ConCarpeta):
    def de(self, hecha: tuple, nombre: str = "part") -> tuple:
        """(recibo, la peor fila de la tibia en cada caso, sus estaciones)."""
        rec, salida = self.con(hecha[0], nombre=nombre)
        peor = {x["case"]: x for x in rec["data"]["sections"] if x["part"] == "tibia"}
        return rec, peor, [e for e in C.estaciones(rec, salida) if e["part"] == "tibia"]


class CadaCargaConSuCamino(ConPieza):
    def test_h1_el_brazo_de_lado_con_la_carga_se_mira_y_no_aguanta(self):
        """0.4.0: 2,01 al sostener, mirando solo la barra. A mano, 6·M/(b·h²) en la raíz del brazo: 14,7 MPa de 3,9."""
        rec, peor, est = self.de(F.brazo_de_lado())
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        x = peor[SOSTENER]
        self.assertAlmostEqual(x["point_mm"][0], 10.0, delta=1.1)
        self.assertAlmostEqual(abs(x["point_mm"][1] - 40), 2.0, delta=0.3)
        self.assertLess(x["safety_factor"], 0.30)                       # elementos finitos, a 1 mm de la esquina
        self.assertGreater(x["safety_factor"], 0.18)
        # los cortes del brazo van de través a él, con su área y solo con lo que cuelga de él
        brazo = [e for e in est if e["case"] == SOSTENER and abs(e["u"][0]) > 0.999 and 12 < e["point_mm"][0] < 20]
        self.assertGreater(len(brazo), 5)
        for e in brazo:
            self.assertAlmostEqual(e["area_mm2"], 12.0, delta=0.05)
            self.assertAlmostEqual(e["v_n"], G, delta=0.02 * G)
            self.assertAlmostEqual(e["m_nm"], G * (22 - e["point_mm"][0]) / 1000, delta=0.003)

    def test_h4_un_brazo_con_5_g_no_se_come_la_carga_entera_en_una_esquirla(self):
        """0.4.0: 0,000005 en el corte oblicuo de una punta de 0,01 mm², que cargaba con todo."""
        forma = F._con_plato(cajas(3.0, (-10, -9, 10, 80), (9, 35, 36, 45)), 3.0)
        c = F._conjunto(10.0, (0, 76, F.Z0 + 1.5), (0, 1, 0), 3.0, quieta=True, mas=((5.0, (33, 40, F.Z0 + 1.5)),))
        rec, peor, est = self.de(F._ficheros(forma, c))
        self.assertGreater(peor[SOSTENER]["safety_factor"], 10)
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        self.assertGreater(rec["data"]["min_safety_factor"], 1.0)
        self.assertGreater(min(e["area_mm2"] for e in est), 20.0)

    def test_h6_un_ojo_con_la_carga_declarada_en_su_centro(self):
        """0.4.0: 0,014, del corte que pasa por el centro del ojo con el par entero de un lado."""
        rec, peor, _ = self.de(F.ojo())
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        # al bloquearse, la barra de 12 × 3 con 0,52 N·m: 6·520/(3·12²) = 7,2 MPa, y algo más en el arranque
        self.assertLess(peor[BLOQUEO]["safety_factor"], 9.75 / 7.2)
        self.assertGreater(peor[BLOQUEO]["safety_factor"], 1.0)
        self.assertGreater(peor[SOSTENER]["safety_factor"], 3.0)        # elementos finitos, 0,71 MPa en el ojo: 5,5

    def test_el_mismo_ojo_con_la_carga_declarada_en_la_otra_cara(self):
        """El tramo, algo inclinado, se salía de la pieza antes de llegar a donde se cierra el ojo: volvía el 0,014."""
        rec, peor, _ = self.de(F.ojo(alto=0.0))
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        self.assertGreater(peor[BLOQUEO]["safety_factor"], 0.8)
        self.assertGreater(peor[SOSTENER]["safety_factor"], 3.0)

    def test_h9_una_barra_lisa_con_el_punto_de_carga_a_media_pared_no_deja_zonas(self):
        rec, peor, _ = self.de(F.barra_lisa())
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        # entre los tornillos del plato: 12 kg en 18 × 6 menos un agujero de Ø2,4, y la K del agujero desde su cabeza, < 3
        sigma = 12 * G / ((18 - 2.4) * 6)
        self.assertLess(peor[SOSTENER]["safety_factor"], 3.9 / sigma)
        self.assertGreater(peor[SOSTENER]["safety_factor"], 3.9 / sigma / 3)
        self.assertGreater(peor[BLOQUEO]["safety_factor"], 2.0)

    def test_una_pieza_en_c_se_corta_por_donde_va_el_material(self):
        """De la sujeción a la carga, en línea recta, hay aire: la carga da la vuelta por los tres lados de la C."""
        forma = cajas(5.0, (-9, -9, 9, 20), (8, 8, 30, 20), (20, 19, 30, 60), (-9, 50, 21, 60))
        c = F._conjunto(50.0, (0, 55, F.Z0 + 2.5), (0, 1, 0), 5.0, quieta=True)
        rec, peor, est = self.de(F._ficheros(F._con_plato(forma, 5.0), c))
        # 0,52 N·m en el codo de 10 × 5: 6·520/(5·10²) = 6,24 MPa, y más en la esquina
        self.assertLess(peor[BLOQUEO]["safety_factor"], 9.75 / 6.24)
        self.assertGreater(peor[BLOQUEO]["safety_factor"], 1.0)
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        for eje, x0, x1, y0, y1 in ((0, 12, 18, 7, 21), (1, 19, 31, 25, 45), (0, 0, 18, 49, 61)):      # a lo largo de qué, dónde
            hay = [e for e in est if abs(e["u"][eje]) > 0.99 and x0 < e["point_mm"][0] < x1 and y0 < e["point_mm"][1] < y1]
            self.assertTrue(hay, (eje, x0, x1, y0, y1))

    def test_el_tramo_va_de_la_sujecion_a_una_carga_y_no_de_carga_a_carga(self):
        """Una T con una carga en cada punta: las dos están más lejos entre sí que del plato, y 0.4.0 iba de una a otra y no
        miraba el pie de la T."""
        forma = F._con_plato(cajas(5.0, (-6, -9, 6, 41), (-45, 40, 45, 50)), 5.0)
        c = F._conjunto(400.0, (42, 45, F.Z0 + 2.5), (0, 1, 0), 5.0, quieta=True, mas=((400.0, (-42, 45, F.Z0 + 2.5)),))
        rec, peor, est = self.de(F._ficheros(forma, c))
        pie = [e for e in est if e["case"] == SOSTENER and 15 < e["point_mm"][1] < 35 and abs(e["u"][1]) > 0.97]
        self.assertGreater(len(pie), 10)
        for e in pie:
            self.assertAlmostEqual(e["area_mm2"], 60.0, delta=0.6)
            self.assertAlmostEqual(abs(e["n_n"]), 0.8 * G, delta=0.06 * 0.8 * G)        # las dos cargas (y un poco de peso)
        ala = [e for e in est if e["case"] == SOSTENER and 20 < abs(e["point_mm"][0]) < 35 and abs(e["u"][0]) > 0.97]
        self.assertEqual({e["point_mm"][0] > 0 for e in ala}, {True, False})
        for e in ala:                                                                    # cada ala, con la suya
            self.assertAlmostEqual(e["m_nm"], 0.4 * G * (42 - abs(e["point_mm"][0])) / 1000, delta=0.004)


class LoQueNoSeMira(ConPieza):
    @staticmethod
    def zonas(rec: dict) -> set:
        return {(z["part"], z["reason"]) for z in rec["data"]["zones_not_calculated"]}

    def test_h8_el_mensaje_no_promete_un_coeficiente_que_luego_no_sale(self):
        """0.4.0, de pie: «impresa tumbada: coeficiente 1,418»; tumbada, no se sabe (la cota del hueco baja de 1)."""
        de_pie, _, _ = self.de(F.marco(lado=5.0, abre=8.0, alto=17.16, de_pie=True), "de_pie")
        self.assertEqual(de_pie["code"], "section_does_not_hold", de_pie["message"])
        self.assertNotIn("safety factor 1.", de_pie["message"])
        zonas = de_pie["data"]["zones_not_calculated"]
        self.assertEqual({z["part"] for z in zonas}, {"tibia"})
        # la del hueco y, desde D-292, la de sus cuatro esquinas a 115°, que no tienen ningún corte de través a sus tiras
        self.assertTrue(any("the two sides of the opening" in z["reason"] for z in zonas), zonas)
        self.assertTrue(all("the two sides of the opening" in z["reason"] or z["reason"] == JU.SIN_TIRA for z in zonas), zonas)

    def test_sin_material_en_una_seccion_o_sin_equilibrio_no_hay_coeficiente(self):
        """D-173, tres de los sitios que ninguna prueba miraba."""
        hecha, de_verdad = F.barra_lisa(), O._geometria_de_estaciones

        def con_un_hueco(ctx, t):
            geo = de_verdad(ctx, t)
            t.vacias.append(30.0)
            return geo
        with unittest.mock.patch.object(O, "_geometria_de_estaciones", con_un_hueco):
            rec, _, _ = self.de(hecha, "vacia")
        self.assertTrue(any("there is no material on the straight line" in m for _, m in self.zonas(rec)))
        self.assertIsNone(rec["data"]["min_safety_factor"])
        with unittest.mock.patch.object(O, "AREA_MIN_MM2", 200.0):
            rec, _, _ = self.de(hecha, "without_material")
        self.assertIn(("tibia", "the straight path between its loads leaves the material"), self.zonas(rec))
        self.assertIsNone(rec["data"]["min_safety_factor"])
        with unittest.mock.patch.object(O, "_equilibrio", lambda *a: False):
            rec, _, _ = self.de(hecha, "not_in_equilibrium")
        self.assertEqual(self.zonas(rec), {("tibia", "its loads do not balance")})
        self.assertIsNone(rec["data"]["min_safety_factor"])

    def test_lo_que_solo_es_una_cota_deja_zona_y_no_se_da_como_coeficiente(self):
        """Un brazo fino con 20 g: si es él lo que se traba, el par de bloqueo sale por ahí y no aguanta; el conjunto no lo
        dice. La cota va en la zona; el coeficiente de la pieza es el de lo que sí se sabe."""
        forma = F._con_plato(cajas(5.0, (-10, -9, 10, 60), (9, 34, 30, 38)), 5.0)
        c = F._conjunto(100.0, (0, 57, F.Z0 + 2.5), (0, 1, 0), 5.0, quieta=True, mas=((20.0, (27, 36, F.Z0 + 2.5)),))
        rec, peor, est = self.de(F._ficheros(forma, c))
        [cota] = [z["upper_bound"] for z in rec["data"]["zones_not_calculated"] if "if what jams" in z["reason"]]
        self.assertLess(cota, 1.0)
        self.assertAlmostEqual(min(e["safety_factor"] for e in est if e["case"] == BLOQUEO), cota, places=3)
        self.assertGreater(peor[BLOQUEO]["safety_factor"], 1.0)
        self.assertEqual(rec["code"], "zone_not_calculated", rec["message"])

    def test_un_brazo_que_arranca_delante_de_un_agujero_no_se_da_por_bueno(self):
        """La carga del brazo entra por una pared de 1,2 mm con un agujero de 10 detrás. La raíz del brazo da 1,15; el borde
        del agujero, 0,74 por elementos finitos. Sin el agujero, o con él lejos, no hay duda."""
        def con(x):
            forma = cajas(5.0, (-14, -9, 14, 16), (-10, 15, 10, 62), (9, 34, 30, 42))
            forma = forma.cut(F._disco(5.0, 60.0, x, 38.0)) if x is not None else forma
            c = F._conjunto(460.0, (0, 58, F.Z0 + 2.5), (0, 1, 0), 5.0, quieta=True, mas=((920.0, (27, 38, F.Z0 + 2.5)),))
            return self.de(F._ficheros(F._con_plato(forma, 5.0), c), f"x{x}")
        pegado, peor, _ = con(3.8)
        self.assertGreater(peor[SOSTENER]["safety_factor"], 1.0)
        [cota] = [z["upper_bound"] for z in pegado["data"]["zones_not_calculated"] if "opening right behind" in z["reason"] and
                  z["case"] == SOSTENER]
        self.assertLess(cota, 0.74)
        self.assertEqual(pegado["code"], "zone_not_calculated", pegado["message"])
        for x in (None, -4.0):
            rec, peor, _ = con(x)
            self.assertFalse([m for _, m in self.zonas(rec) if "opening right behind" in m], x)
            self.assertGreater(peor[SOSTENER]["safety_factor"], 1.0)

    def test_cada_motivo_de_una_duda_deja_zona_si_con_el_no_llega_al_minimo(self):
        base = dict(s_mm=3.0, sigma_mpa=4.0, tau_mpa=0.0, allowable=10.0, allowable_tau=3.0, factor=2.5, upper_bound=False, si=None,
                    stress_concentration=None)
        self.assertEqual(CB.dudosas([base], 1.0), [])
        self.assertEqual(CB.dudosas([{**base, "factor": 0.6, "upper_bound": True}], 1.0), [(3.0, "upper_bound", 0.6)])
        self.assertEqual(CB.dudosas([{**base, "factor": 0.6, "si": "locks"}], 1.0), [(3.0, "locks", 0.6)])
        [(_, que, c)] = CB.dudosas([{**base, "doubt_about": "fork", "doubt_mpa": 8.0}], 1.0)
        self.assertEqual((que, round(c, 4)), ("fork", round(10 / 12, 4)))
        self.assertEqual(CB.dudosas([{**base, "doubt_about": "fork", "doubt_mpa": 1.0}], 1.0), [])


def barra(largo: float = 100.0, lado: float = 10.0, mas=()):
    """Malla de una barra de sección cuadrada a lo largo de y, con las cajas de más que se digan."""
    import cadquery as cq
    f = cq.Workplane("XY").box(lado, largo, lado).translate((0, largo / 2, 0))
    for x0, y0, x1, y1 in mas:
        f = f.union(cq.Workplane("XY").box(x1 - x0, y1 - y0, lado).translate(((x0 + x1) / 2, (y0 + y1) / 2, 0)))
    return GA.malla(f.val().wrapped)


def arbol(malla, **puntos) -> CM.Arbol:
    """El de esos puntos de carga: el primero es la sujeción y el segundo, la carga más lejana."""
    return CM.de_pieza(malla, np.zeros(3), Y, [(n, np.array(p, float), [np.array(p, float)]) for n, p in puntos.items()], 0, 1)


class Arbol(unittest.TestCase):
    def test_la_carga_que_entra_justo_delante_de_una_seccion_la_lleva_esa_seccion(self):
        """El final del camino, que va de lado a buscar el punto de carga, no pide otro corte; el de una carga que entra por
        fuera de la sección, o lejos de ella, sí."""
        def entra(*punto, fiable=True):
            una = RA.Secciones([(np.zeros(3), Y, X, Z, box(-6, -2, 6, 2), fiable)])       # 12 × 4, de través a y
            return una.ya_entra(np.array([0, 1.0, 0]), np.array(punto, dtype=float))
        self.assertTrue(entra(4, 5, 1))
        self.assertFalse(entra(4, 5, 1, fiable=False))
        self.assertFalse(entra(4, 12, 1))                             # a más del lado de la sección
        self.assertFalse(entra(8, 3, 1))                              # en un dedo que sale de ella
        # en la esquina de una barra ancha, cortar de través al camino sería quedarse con una esquirla
        malla, carga = barra(100.0, 10.0, [(-15, 0, 15, 100)]), np.array([13.0, 99, 0])
        arb = arbol(malla, sujecion=(0, 2, 0), punta=tuple(carga))
        q, hacia = np.array([10.0, 96, 0]), (X + Y) / math.sqrt(2)
        for mitad, mirado in ((15.0, True), (8.0, False)):            # una sección entera, y una que no llega a la carga
            una = RA.Secciones([(np.array([0, 95.5, 0]), Y, X, Z, box(-mitad, -5, mitad, 5), True)])
            self.assertIs(una.mira(malla, arb, q, hacia, carga), mirado, mitad)

    def test_lo_que_suelta_un_corte_es_el_brazo_y_no_lo_que_cae_a_su_lado(self):
        """Una barra con un brazo que vuelve hacia la sujeción: su carga queda por detrás del corte de la barra, pero cuelga de
        lo de delante."""
        malla = barra(60.0, 10.0, [(5, 50, 25, 60), (15, 10, 25, 60)])
        arb = arbol(malla, sujecion=(0, 2, 0), punta=(0, 57, 0), vuelta=(20, 13, 0))
        self.assertEqual(arb.sueltas, [])
        self.assertEqual([c.nombre for c in arb.caminos], ["punta", "vuelta"])
        polis, plano = CM.cara(malla, np.array([0, 30.0, 0]), Y)
        self.assertEqual(len(polis), 2)
        s = RA.partir(arb, plano, [CM.la_suya(polis, plano, np.array([0, 30.0, 0]))])
        self.assertTrue(s.lado(np.array([20.0, 13, 0])))              # detrás del plano, y va con lo suelto
        self.assertTrue(s.lado(np.array([0, 57.0, 0])))
        self.assertFalse(s.lado(np.array([0, 2.0, 0])))
        # el peso: 30 de los 60 mm de barra, el codo y el brazo entero
        self.assertAlmostEqual(s.fraccion, (30 + 10 + 10 + 40) / (60 + 10 + 50), delta=0.02)
        otra = RA.partir(arb, plano, [CM.la_suya(polis, plano, np.array([20, 30.0, 0]))])
        self.assertEqual([bool(otra.lado(np.array(p, float))) for p in ((20, 13, 0), (0, 57, 0))], [True, False])
        # y el camino del brazo va de vuelta: hacia la carga es −y
        c = arb.caminos[1]
        k = int(np.argmin(np.linalg.norm(c.puntos - np.array([20, 30.0, 0]), axis=1)))
        self.assertLess(float(c.tangentes[k] @ Y), -0.99)

    def test_los_dos_lados_de_un_hueco_largo_solo_dan_una_cota(self):
        """Los de uno corto trabajan juntos. Los de uno largo no, si no se corta el hueco entero (eso lo mira marco.py)."""
        import cadquery as cq
        for alto, seguido, cota in ((6, False, False), (30, False, True), (30, True, False)):
            placa, hueco = (cq.Workplane("XY").box(*x).translate((0, 30, 0)) for x in ((24, 60, 4), (6, alto, 9)))
            malla = GA.malla(placa.cut(hueco).val().wrapped)
            arb = arbol(malla, sujecion=(0, 2, 0), punta=(0, 57, 0))
            polis, plano = CM.cara(malla, np.array([7.0, 30, 0]), Y)
            caras, suelto, dice, _ = RA._caras_que_parten(malla, arb, plano, polis, CM.la_suya(polis, plano, plano[0]), seguido)
            self.assertEqual(len(caras), 2)
            self.assertAlmostEqual(suelto.fraccion, 0.5, delta=0.03)
            self.assertIs(dice, cota, (alto, seguido))

    def test_el_eje_de_la_rueda_loca_empuja_lo_que_una_viga_apoyada(self):
        """Empotrada en un lado y apoyada en el otro, con la carga en el medio: 5/16 de ella."""
        largo, malla = 90.0, barra(100.0)
        arb = arbol(malla, plato=(0, 5, 0), rueda=(0, 95, 0))
        cortes = []
        for s in np.arange(1.0, 100.0, 1.0):
            [g] = GA.cortes(malla, np.zeros(3), Y, X, Z, [s])[0]
            e = N(suelto=None, derechas=None, cota=False, s=s)
            cortes.append(JU.Corte(e, 0, N(maciza=g, caras=[g]), np.array([0, s, 0]), Y, X, Z, False, Y, np.array([0, s, 0])))
        a = AP.Apoyo(arb, arb.caminos[0], cortes, np.array([0, 95.0, 0]), Y)
        p = np.array([0, 5 + largo / 2, 0])
        for carga, empuje in (([0, 0, -16.0], [0, 0, 5.0]), ([16.0, 0, 0], [-5.0, 0, 0]), ([0, 16.0, 0], [0, 0, 0])):
            r = a.empuje([(p, np.array(carga, float), np.zeros(3))])
            np.testing.assert_allclose(r, empuje, atol=0.12)          # y a lo largo de su eje, desliza


class JuntoAUnHueco(unittest.TestCase):
    """Una placa de 30 × 4 con un Ø6, cortada por el centro del agujero y con la carga puesta a mano."""

    @classmethod
    def setUpClass(cls):
        import cadquery as cq
        cls.malla = GA.malla(cq.Workplane("XY").box(30, 80, 4).faces(">Z").workplane().hole(6).val().wrapped)
        cls.aristas = CO.aristas(cls.malla)

    def mirar(self, s: float, sigma: float, v: float, minimo: float = 1.0, cargas=(), bloqueo: bool = False):
        """(filas nuevas, zonas) con σ a lo largo de la placa y el cortante v a lo ancho, en una sección a y = s."""
        caras = GA.cortes(self.malla, np.zeros(3), Y, X, Z, [s])[0]
        r = N(maciza=box(-15, -2, 15, 2).intersection(caras[0].union(caras[1]) if len(caras) > 1 else caras[0]), ventana=None)
        p = np.array([0, s, 0])
        c = JU.Corte(N(suelto=None, derechas=None, cota=False, s=s, propios=None), 0, r, p, Y, X, Z, False, Y, p)
        campo = (sigma, np.zeros(2), v, np.array([v, 0.0]), np.zeros(2), np.array([v * 96, 0.0]))
        f = dict(cut=c, upper_bound=False, si=None, stall=bloqueo, s_mm=s, sigma_mpa=sigma, tau_mpa=v, fields=[campo], allowable=10.0,
                 allowable_tau=3.0, factor=SE.coeficiente(sigma, v, 10.0, 3.0), solid_tau=v)
        return JU.Junto(self.malla, self.aristas, [c], [], list(cargas)).mirar([{**f, "solid": f}], minimo)

    def test_el_cortante_junto_a_un_agujero(self):
        """Mutante: sin el cortante, la tensión del borde en el eje neutro sale 0. Placa ancha: 4·τ (Kirsch)."""
        nuevas, zonas = self.mirar(0.01, 0.0, 1.0, minimo=5.0)
        self.assertEqual(zonas, [])
        self.assertAlmostEqual(nuevas[-1]["sigma_mpa"], 4.0, delta=0.05)
        self.assertIsNone(nuevas[-1]["stress_concentration"]["k"])           # la viga sola, ahí, no tiene tensión que multiplicar

    def test_el_agujero_del_que_tira_un_pasador_sube_mas(self):
        """d/W = 0,2 y 1 MPa en la sección neta: 2,51 en el agujero y 5,52 si la carga cuelga de él (Pilkey). Con el par de
        bloqueo, que va entero a lo largo del tramo, no se suma otra vez."""
        solo, cuelga, trabado = (self.mirar(0.01, 1.0, 0.0, 9.0, **kw)[0][-1]["sigma_mpa"] for kw in (
            {}, {"cargas": [(0.0, 0.0, 2.0)]}, {"cargas": [(0.0, 0.0, 2.0)], "bloqueo": True}))
        self.assertAlmostEqual(solo, 2.51, delta=0.02)
        self.assertAlmostEqual(cuelga, 5.52, delta=0.05)
        self.assertAlmostEqual(trabado, solo, delta=0.001)

    def test_lo_que_no_cabe_medir_es_una_zona(self):
        with unittest.mock.patch.object(JU, "MAX_SITIOS", 0):
            nuevas, zonas = self.mirar(0.01, 5.0, 0.0)
        self.assertEqual(nuevas, [])
        self.assertEqual({z[1] for z in zonas}, {JU.DEMASIADOS})

    def test_un_hueco_fuera_de_su_formula_es_una_zona_si_podria_mandar(self):
        with unittest.mock.patch.object(HU, "K_MAX", 0.9):            # como si el redondo se saliera ya por afilado
            nuevas, zonas = self.mirar(0.01, 5.0, 0.0)
            self.assertEqual(self.mirar(0.01, 0.1, 0.0)[1], [])
        self.assertEqual(nuevas, [])
        self.assertEqual({z[1] for z in zonas}, {JU.FUERA})

    def test_un_agujero_sin_ninguna_seccion_al_lado_es_una_zona_si_podria_mandar(self):
        """La sección más cercana pasa a 3,5 mm: con 5 MPa, el agujero llegaría a 14 y no aguanta; con 1, sobra."""
        nuevas, zonas = self.mirar(3.5, 5.0, 0.0)
        self.assertEqual(nuevas, [])
        self.assertEqual({z[1] for z in zonas}, {JU.SIN_SECCION})
        self.assertTrue(all(z[2] < 0.8 for z in zonas), zonas)
        self.assertEqual(self.mirar(3.5, 1.0, 0.0), ([], []))


class ConcentracionDeVerdad(ConPieza):
    """H2, H3, H5 y H7 con la pieza entera (las fórmulas, en test_huecos.py)."""

    def test_h3_la_esquina_viva_no_desaparece_al_inclinar_la_pared(self):
        """0.4.0: 0,81 a plomo y 1,21 con las paredes a 15°, por medir la esquina desde la pared inclinada."""
        a, b = (self.de(F.ranura_de_un_lado(g), f"g{g}")[1][BLOQUEO] for g in (0, 15))
        self.assertLess(a["safety_factor"], 0.84)                       # elementos finitos
        self.assertGreater(a["safety_factor"], 0.75)
        self.assertAlmostEqual(b["safety_factor"], a["safety_factor"], delta=0.02 * a["safety_factor"])
        self.assertEqual(a["stress_concentration"]["type"], "sharp_corner")

    def test_la_esquina_de_un_hombro_que_cae_justo_en_una_seccion(self):
        """Con cotas redondas y la carga en la cara, una sección pasa justo por la cara del hombro, y es la ancha: tapaba a la
        estrecha, a dos centésimas, y la esquina se quedaba sin mirar (1,10; con la carga a media pared, 0,73)."""
        forma = F._con_plato(cajas(2.0, (-12, -9, 24, 24), (-6.7, 23, 6.7, 80)), 2.0)
        for z in (2.0, 1.0):
            c = F._conjunto(100.0, (0, 78, F.Z0 + z), (0, 1, 0), 2.0, quieta=True)
            x = self.de(F._ficheros(forma, c), f"z{z}")[1][BLOQUEO]
            self.assertEqual(x["stress_concentration"]["type"], "sharp_corner", z)
            self.assertLess(x["safety_factor"], 0.87)                   # elementos finitos
            self.assertGreater(x["safety_factor"], 0.68)

    def test_h5_un_agujero_a_8_decimas_del_borde(self):
        """0.4.0: 1,057, como si estuviera en el medio."""
        rec, peor, _ = self.de(F.agujero_al_borde())
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        self.assertLess(peor[SOSTENER]["safety_factor"], 0.79)          # elementos finitos
        self.assertGreater(peor[SOSTENER]["safety_factor"], 0.65)

    def test_h7_girada_y_reflejada_da_lo_mismo(self):
        """0.4.0: 1,186 o 0,994 según la postura. Elementos finitos: 1,27 a 1 mm de la esquina del hombro."""
        coefs = [self.de(F.hombro_de_un_lado(v, e), f"v{v}{e}")[1][BLOQUEO]["safety_factor"] for v, e in ((0, False), (1, True))]
        self.assertAlmostEqual(coefs[0], coefs[1], delta=0.005 * coefs[0])
        self.assertTrue(1.0 < coefs[0] < 1.27, coefs)


class EntreCapas(ConPieza):
    """Encargo C14: una L tumbada con la carga de frente a la placa. Lo que la rompe es lo que va de capa a capa en la pared del
    tronco junto a la esquina del brazo, a media hondura; 0.5.0 miraba solo la flexión de las caras y daba 1,02."""

    def test_una_l_cargada_de_frente_se_rompe_de_capa_a_capa_junto_a_la_esquina(self):
        # tronco de 20 × 3 mm, brazo de 8 que sale 24 a la derecha arriba, cubo de Ø19,8 y 9 mm en el plato
        forma = cajas(3.0, (-16, -9, 16, 16), (-10, 16, 10, 52), (10, 44, 34, 52)).fuse(F._disco(9.9, 9.0)).clean()
        c = F._conjunto(135.0, (30, 48, F.Z0 + 1.5), (0, 0, -1), 9.0, quieta=True, tornillo="M2x12")
        rec, peor, est = self.de(F._ficheros(F._con_plato(forma, 9.0), c))
        x = peor[SOSTENER]
        self.assertLess(x["safety_factor"], 0.81)                       # elementos finitos, a 2 mm de la esquina
        self.assertGreater(x["safety_factor"], 0.65)
        self.assertEqual(x["stress_concentration"]["type"], "sharp_corner")
        self.assertTrue(x["stress_concentration"].get("between_layers"))
        self.assertAlmostEqual(x["point_mm"][0], 10.0, delta=0.1)
        self.assertAlmostEqual(x["point_mm"][1], 44.0, delta=0.1)
        self.assertAlmostEqual(x["point_mm"][2], F.Z0 + 1.5, delta=0.1)         # a media hondura, no en una cara
        self.assertEqual(x["sigma_mpa"], 0.0)

    def test_en_una_l_con_la_base_mas_ancha_el_corte_oblicuo_del_codo_no_cuenta(self):
        """Tronco de 35,4 × 5 sobre una base de 49,4 y brazo de 19,4 que sale 28,4: 0.5.0 daba 1,09. Medida por un corte oblicuo
        del codo, la esquina de la base sale sesgada (como una ranura de 40 mm) y daba 0,31; por elementos finitos, 0,89 en la
        del brazo."""
        forma = cajas(5.0, (-24.7, -9, 24.7, 19.38), (-17.7, 19.38, 17.7, 53.1), (17.7, 33.74, 46.07, 53.1))
        forma = forma.fuse(F._disco(9.9, 13.0)).clean()
        c = F._conjunto(487.0, (42.07, 43.42, F.Z0 + 2.5), (0, 0, -1), 13.0, quieta=True, tornillo="M2x16")
        x = self.de(F._ficheros(F._con_plato(forma, 13.0), c))[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.894)                      # elementos finitos, a 2,5 mm de la esquina del brazo
        self.assertGreater(x["safety_factor"], 0.7)
        self.assertTrue(x["stress_concentration"].get("between_layers"))
        self.assertAlmostEqual(x["point_mm"][0], 17.7, delta=0.1)
        self.assertAlmostEqual(x["point_mm"][1], 33.74, delta=0.1)

    def test_la_pared_de_una_esquina_viva_se_mide_como_en_la_0_5_0(self):
        """La pieza 2026_149 del barrido (un tronco de 19,4 × 4 con una ranura, espejada y girada 268°, tirada a lo largo
        con 4478 g). Con la pared de la esquina viva medida en un plano sin la parte de la normal a lo largo de la arista,
        la esquina de la ranura salía mirada más lejos y el coeficiente subía de 0,925 (el de 0.5.0) a 1,026."""
        cq = F.S._cq()
        a, b, c, d, e, f, g = (17.118950162799422, 22.63882176698928, 9.676545749995196, 70.3442270653521,
                               40.99563973391187, 2.629753976407362, 35.47137291274737)
        v = [cq.Vector(x, y, F.Z0) for x, y in ((a, -9.0), (-a, -9.0), (-a, b), (-c, b), (-c, d), (c, d), (c, e), (f, e),
                                                (f, g), (c, g), (c, b), (a, b))]
        forma = cq.Solid.extrudeLinear(cq.Face.makeFromWires(cq.Wire.makePolygon([*v, v[0]])), cq.Vector(0, 0, 4.0))
        forma = forma.clean().mirror("YZ").rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 268.01118854129584)
        c = F._conjunto(4478.104845804024, (66.3042628308164, -2.302432487830268, F.Z0 + 2.0),
                        (0.9993976230291095, -0.03470433811162299, 0.0), 4.0, quieta=True)
        x = self.de(F._ficheros(F._con_plato(forma, 4.0), c))[1][BLOQUEO]
        self.assertAlmostEqual(x["safety_factor"], 0.925, delta=0.005)
        self.assertEqual(x["stress_concentration"]["type"], "sharp_corner")
        self.assertAlmostEqual(x["point_mm"][0], 41.06, delta=0.05)
        self.assertAlmostEqual(x["point_mm"][1], 1.21, delta=0.05)
    def test_un_brazo_lejos_no_hace_mas_alto_el_hombro_de_la_base(self):
        """La pieza 2026_82 del barrido: un tronco de 21,6 × 5 que entra en una base de 33, y 31 mm más arriba un brazo que sale
        22. Con lo que sube el brazo tomado como lo que sube el hombro de la base, la fila de capa a capa daba 0,862 donde los
        elementos finitos dan 2,27; la pieza aguanta con 1,022 al bloquear, el de 0.5.0, por la flexión junto al brazo."""
        cq = F.S._cq()
        a, b, c, d, e, f, g, h, i, j = (16.538968739643163, 17.801645178447252, 10.818187855295822, 58.12517855310756,
                                        8.269033108138789, 29.971494429077012, 66.12161004515352, 33.21497931275476,
                                        57.31873274881419, 49.06647021127322)
        v = [cq.Vector(x, y, F.Z0) for x, y in ((a, -9.0), (-a, -9.0), (-a, b), (-c, b), (-c, d), (e, d), (f, g), (h, i),
                                                (c, j), (c, b), (a, b))]
        forma = cq.Solid.extrudeLinear(cq.Face.makeFromWires(cq.Wire.makePolygon([*v, v[0]])), cq.Vector(0, 0, 5.0))
        forma = forma.clean().rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 90)
        c = F._conjunto(299.4629133269569, (-54.12517855310756, 0.0, F.Z0 + 2.5), (0, 0, -1), 5.0, quieta=True,
                        mas=((89.83887399808707, (-60.68296534344859, 28.778240671538377, F.Z0 + 2.5)),))
        peor = self.de(F._ficheros(F._con_plato(forma, 5.0), c))[1]
        self.assertAlmostEqual(peor[BLOQUEO]["safety_factor"], 1.022, delta=0.005)
        self.assertGreater(peor[SOSTENER]["safety_factor"], 1.1)
        self.assertFalse((peor[SOSTENER]["stress_concentration"] or {}).get("between_layers"))

    # La L de arriba con una cosa cambiada cada vez (revisión de C14, 21-12-2026). Los elementos finitos: la misma cadena que
    # contrastó la ley (tetraedros cuadráticos, sin el plato ni a 5,5 mm de la carga), a media hondura junto a la esquina del brazo
    def l(self, masa: float = 135.0, tronco: float = 52.0, desde: float = 10.0, radio: float = 0.0, otra: float | None = None,
          marca: str = ""):
        """La L de 20 × 3 con el brazo de 8 que sale 24: el tronco sube hasta `tronco`, el brazo empieza en x = `desde` (antes
        de −10, asoma por el otro lado) y, con `otra`, en el otro lado del tronco cuelga otra carga de otra·masa."""
        forma = cajas(3.0, (-16, -9, 16, 16), (-10, 16, 10, tronco), (desde, 44, 34, 52))
        if radio:
            forma = forma.fillet(radio, [e for e in forma.Edges() if abs(e.Center().x - 10) < 1e-6 and
                                         abs(e.Center().y - 44) < 1e-6 and abs(e.tangentAt(0).z) > 0.99])
        forma = forma.fuse(F._disco(9.9, 9.0)).clean()
        mas = () if not otra else ((masa * otra, (-30, 48, F.Z0 + 1.5)),)
        c = F._conjunto(masa, (30, 48, F.Z0 + 1.5), (0, 0, -1), 9.0, quieta=True, tornillo="M2x12", mas=mas)
        nombre = f"l_{masa:g}_{tronco:g}_{desde:g}_{radio:g}_{otra}{marca}".replace(".", "_").replace("-", "m")
        return self.de(F._ficheros(F._con_plato(forma, 9.0), c), nombre)

    def junto_a_la_esquina(self, x, punto=(10.0, 44.0)):
        self.assertTrue(x["stress_concentration"].get("between_layers"), x["stress_concentration"])
        self.assertAlmostEqual(x["point_mm"][0], punto[0], delta=0.1)
        self.assertAlmostEqual(x["point_mm"][1], punto[1], delta=0.1)

    def test_la_esquina_viva_se_mide_aunque_el_corte_de_al_lado_vaya_oblicuo(self):
        """Hallazgo 1 de la revisión: con el tronco 4 mm más alto que el brazo, las secciones más cercanas a la esquina eran
        estaciones oblicuas (77° de las dos tiras), no había fila de capa a capa ni zona, y daba 1,19: «aguanta sin
        contrastar». Elementos finitos, 0,866. Ahora se mira desde el brazo, con su corte de través (D-292)."""
        rec, peor, _ = self.l(tronco=56.0)
        x = peor[SOSTENER]
        self.assertLess(x["safety_factor"], 0.866)
        self.assertGreater(x["safety_factor"], 0.65)
        self.junto_a_la_esquina(x)

    def test_un_brazo_inclinado_se_mide_con_el_ancho_de_su_corte(self):
        """Hallazgo 1, con el brazo girado 10° y el tronco hasta y = 60, a 148 g: 0.6.0 daba 1,0085 sin fila; elementos finitos,
        0,850. De través al brazo por la esquina se sale por el tronco (16,3 mm): el ancho del brazo es el de sus cortes (8)."""
        cq = F.S._cq()
        a = math.radians(10)
        d, n = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        o = np.array([10.0, 48.0])
        v = [cq.Vector(*(o + u * d + w * n), F.Z0) for u, w in ((-8, -4), (24, -4), (24, 4), (-8, 4))]
        brazo = cq.Solid.extrudeLinear(cq.Face.makeFromWires(cq.Wire.makePolygon([*v, v[0]])), cq.Vector(0, 0, 3.0))
        forma = cajas(3.0, (-16, -9, 16, 16), (-10, 16, 10, 60)).fuse(brazo).fuse(F._disco(9.9, 9.0)).clean()
        q = o + 20 * d
        c = F._conjunto(148.0, (q[0], q[1], F.Z0 + 1.5), (0, 0, -1), 9.0, quieta=True, tornillo="M2x12")
        x = self.de(F._ficheros(F._con_plato(forma, 9.0), c))[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.850)
        self.assertGreater(x["safety_factor"], 0.62)
        self.junto_a_la_esquina(x, (10.0, 43.94))
        self.assertAlmostEqual(x["stress_concentration"]["thin_mm"], 8.0, delta=0.05)

    def test_un_corte_oblicuo_que_pasa_por_lo_ancho_no_mide_la_tira(self):
        """Hallazgo 2: con el tronco 16 mm más alto, el corte de al lado iba a 12° del brazo (pasaba el filtro de ±15°) y medía
        un ancho de 24,5 a través del tronco; a 138 g, 1,001 y «aguanta sin contrastar». Elementos finitos, 0,868."""
        x = self.l(138.0, tronco=68.0)[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.868)
        self.assertGreater(x["safety_factor"], 0.65)
        self.junto_a_la_esquina(x)
        self.assertAlmostEqual(x["stress_concentration"]["thin_mm"], 8.0, delta=0.05)

    def test_con_radio_la_l_sigue_siendo_una_l(self):
        """Hallazgo 3 (a): con r = 3 en la esquina, lo que sigue la tira se medía desde la esquina y lo ancho desde pasada la
        curva: 3 mm de más daban la tira por seguida y quitaban el giro de la L (0,861). Elementos finitos, 0,790 (D-293)."""
        x = self.l(radio=3.0)[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.790)
        self.assertGreater(x["safety_factor"], 0.6)
        self.assertTrue(x["stress_concentration"].get("between_layers"))
        self.assertEqual(x["stress_concentration"]["type"], "step_change")

    def test_un_saliente_sin_carga_al_otro_lado_no_alivia_la_esquina(self):
        """Hallazgo 3 (b): con el brazo asomando 0,6 mm por el otro lado del tronco, 0.6.0 lo daba por seguido (0,900, y a
        121 g, 1,004). Elementos finitos: 0,809 con 0,6 mm y 0,807 con 16, como sin él (0,813): lo que sigue sin carga no
        se lleva nada (D-294)."""
        for asoma, ef in ((0.6, 0.809), (16.0, 0.807)):
            with self.subTest(asoma=asoma):
                x = self.l(desde=-10.0 - asoma)[1][SOSTENER]
                self.assertLess(x["safety_factor"], ef)
                self.assertGreater(x["safety_factor"], 0.65)
                self.junto_a_la_esquina(x)

    def test_una_t_cargada_igual_a_los_dos_lados_no_gira_en_el_tronco(self):
        """D-294: el brazo sigue al otro lado del tronco con la misma carga; su momento cruza el tronco y no lo retuerce (lo que
        lleva lo ancho es su torsión, casi nada). Elementos finitos, 0,993 (en la pared del tronco). Dándola por acabada en el
        tronco, como una L, saldría 0,74 junto a la esquina; con un 30 % al otro lado, elementos finitos 0,868, y sin carga,
        0,818 (como la L)."""
        x = self.l(desde=-34.0, otra=1.0)[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.993)
        self.assertGreater(x["safety_factor"], 0.8)
        # sin la torsión del tronco, por el equilibrio entre los dos brazos llevados con su cortante hasta su mitad: lo mismo.
        # Con el 30 %, gira casi todo (p = 1: 0,746, como con la torsión); con el signo del cortante al revés saldría 0,864
        with unittest.mock.patch.object(JU.Junto, "_torsion_de_lo_ancho", lambda *_: None):
            x = self.l(desde=-34.0, otra=1.0, marca="_equilibrio")[1][SOSTENER]
            self.assertLess(x["safety_factor"], 0.993)
            self.assertGreater(x["safety_factor"], 0.8)
            x = self.l(desde=-34.0, otra=0.3, marca="_equilibrio")[1][SOSTENER]
            self.assertLess(x["safety_factor"], 0.8)
        for otra, ef in ((0.3, 0.868), (0.0, 0.818)):
            with self.subTest(otra=otra):
                x = self.l(desde=-34.0, otra=otra)[1][SOSTENER]
                self.assertLess(x["safety_factor"], ef)
                self.assertGreater(x["safety_factor"], 0.7)

    def test_el_tronco_que_pasa_junto_a_un_brazo_no_lo_retuerce(self):
        """D-294: el tronco de 20 sigue 14 mm por encima de un brazo de 4 × 12 con 300 g arriba y otros 300 en la mitad del
        brazo. De perfil desde el tronco, lo ancho es el brazo, y el brazo no se retuerce: su carga va por su mitad. Elementos
        finitos: 0,44 (en la esquina de la base) y 0,49 junto al brazo. Si el momento del tronco girase en el brazo, saldría
        0,14 junto a él."""
        forma = cajas(3.0, (-16, -9, 16, 16), (-10, 16, 10, 64), (10, 46, 22, 50)).fuse(F._disco(9.9, 9.0)).clean()
        c = F._conjunto(300.0, (0, 60, F.Z0 + 1.5), (0, 0, -1), 9.0, quieta=True, tornillo="M2x12",
                        mas=((300.0, (20, 48, F.Z0 + 1.5)),))
        x = self.de(F._ficheros(F._con_plato(forma, 9.0), c))[1][SOSTENER]
        self.assertLess(x["safety_factor"], 0.44)
        self.assertGreater(x["safety_factor"], 0.3)

    def test_una_esquina_viva_sin_cortes_de_traves_a_sus_tiras_es_una_zona(self):
        """Hallazgo 1, lo mínimo: si ningún corte va de través a ninguna de las dos tiras, la esquina no se calla. La L sin ellos:
        sin la fila de capa a capa la sección da 1,02 (0,74 con ella); con la cota de la ley, zona sin calcular."""
        tiras = JU.Junto._tiras
        with unittest.mock.patch.object(JU.Junto, "_tiras",
                                        lambda s: {j: [(d, n, []) for d, n, _ in t] for j, t in tiras(s).items()}):
            rec, peor, _ = self.l()
        self.assertGreater(peor[SOSTENER]["safety_factor"], 1.0)
        zonas = [z for z in rec["data"]["zones_not_calculated"] if z["case"] == SOSTENER and z["reason"] == JU.SIN_TIRA]
        self.assertTrue(zonas, rec["data"]["zones_not_calculated"])
        self.assertLess(min(z["upper_bound"] for z in zonas), 0.74)
        self.assertNotEqual(rec["verdict"], "holds")


if __name__ == "__main__":
    unittest.main()
