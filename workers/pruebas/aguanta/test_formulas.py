"""Las fórmulas de aguanta con números a la vista (encargo C6, apartado 4, pruebas 1 a 9): reparto entre tornillos,
aplastamiento, tornillo, borde, arrancamiento, secciones maciza y en cáscara, capas y voladizo. Cada valor esperado
sale de la fórmula escrita en la prueba, no de la salida."""

from __future__ import annotations

import math
import unittest

import numpy as np
from shapely.geometry import Point, Polygon, box

from talos_trabajadores.aguanta import materiales as MA
from talos_trabajadores.aguanta import secciones as SE
from talos_trabajadores.aguanta import uniones as UN

PLA, _ = MA.leer(None)
PLA = PLA["pla"]
Z = np.array([0.0, 0.0, 1.0])


class Reparto(unittest.TestCase):
    def circulo(self, r=6.0):
        return np.array([[r, 0, 0], [0, r, 0], [-r, 0, 0], [0, -r, 0]], dtype=float)

    def test_un_par_a_lo_largo_del_eje_da_cortante_tangencial_igual_en_cada_tornillo(self):
        pos = self.circulo()
        r = UN.reparto(pos, Z, np.zeros(3), np.array([0, 0, 0.52]), np.zeros(3), r_cabeza=2.0)
        esperado = 0.52 / (4 * 0.006)                      # T / (n·r) = 21,667 N
        for i, p in enumerate(pos):
            self.assertAlmostEqual(np.linalg.norm(r.cortante[i]), esperado, places=6)
            self.assertAlmostEqual(float(r.cortante[i] @ p), 0.0, places=9)          # tangencial
            self.assertAlmostEqual(float(np.cross(p, r.cortante[i])[2]) / 1000, esperado * 0.006, places=9)
        self.assertFalse(r.sin_brazo)

    def test_con_cortante_directo_el_mas_cargado_suma_y_el_opuesto_resta(self):
        pos = self.circulo()
        # 10 N en +Y: en (6, 0) el del par (+Y por mano derecha con T > 0) va con él; en (−6, 0), en contra
        r = UN.reparto(pos, Z, np.array([0, 10.0, 0]), np.array([0, 0, 0.52]), np.zeros(3), r_cabeza=2.0)
        t = 0.52 / (4 * 0.006)
        modulos = [np.linalg.norm(v) for v in r.cortante]
        self.assertAlmostEqual(max(modulos), t + 10 / 4, places=6)
        self.assertAlmostEqual(min(modulos), t - 10 / 4, places=6)

    def test_la_flexion_con_cuatro_tornillos_en_cuadrado_da_el_axil_de_su_brazo(self):
        pos = np.array([[5, 5, 0], [-5, 5, 0], [-5, -5, 0], [5, -5, 0]], dtype=float)
        r = UN.reparto(pos, Z, np.zeros(3), np.array([0.1, 0, 0]), np.zeros(3), r_cabeza=2.0)
        esperado = 0.1 * 0.005 / (4 * 0.005 ** 2)          # M·y / Σy² = 5 N
        for n in r.axil:
            self.assertAlmostEqual(n, esperado, places=6)

    def test_un_tornillo_solo_con_flexion_no_tiene_brazo_y_usa_el_radio_de_la_cabeza(self):
        r = UN.reparto(np.zeros((1, 3)), Z, np.zeros(3), np.array([0.01, 0, 0]), np.zeros(3), r_cabeza=2.0)
        self.assertTrue(r.sin_brazo)
        self.assertAlmostEqual(r.axil[0], 0.01 * 1000 / 2.0, places=6)            # M / r_cabeza = 5 N

    def test_la_fuerza_y_el_momento_se_llevan_al_centro_de_los_tornillos(self):
        # F a lo largo del eje aplicada a 10 mm del centro: su momento (F·0,01) lo reparte como flexión
        pos = np.array([[5, 5, 0], [-5, 5, 0], [-5, -5, 0], [5, -5, 0]], dtype=float)
        r = UN.reparto(pos, Z, np.array([0, 0, 4.0]), np.zeros(3), np.array([0, 10.0, 0]), r_cabeza=2.0)
        m = 4.0 * 0.010                                     # N·m respecto al centro
        de_flexion = m * 0.005 / (4 * 0.005 ** 2)
        self.assertAlmostEqual(max(r.axil), 1.0 + de_flexion, places=6)
        self.assertAlmostEqual(min(r.axil), abs(1.0 - de_flexion), places=6)


class Comprobaciones(unittest.TestCase):
    def test_aplastamiento_en_pla_con_el_cortante_en_el_plano_de_las_capas(self):
        v = 0.52 / (4 * 0.006)
        adm, nz = MA.admisible(PLA, [1, 0, 0], Z, MA.FACTOR_CARGA["short_term"])
        self.assertEqual(nz, 0.0)
        self.assertAlmostEqual(adm, 39 * 0.25)
        f = UN.aplastamiento(v, 2.0, 3.0, adm)
        self.assertAlmostEqual(f["demand_mpa"], v / (2 * 3), places=6)            # 3,611 MPa
        self.assertAlmostEqual(f["safety_factor"], 39 * 0.25 / (v / 6), places=6)        # 2,70
        self.assertAlmostEqual(round(f["safety_factor"], 2), 2.70)

    def test_tornillo_m2_area_resistente_y_cizalla_admisible(self):
        a_s = math.pi / 4 * (2 - 0.9382 * 0.4) ** 2
        self.assertAlmostEqual(MA.area_resistente(2.0), a_s)
        self.assertAlmostEqual(round(a_s, 3), 2.073)
        f = UN.cizalla_tornillo(100.0, 2.0)
        re = 0.8 * 400                                                                 # límite elástico de la 4.8
        self.assertAlmostEqual(f["allowable_n"], 0.6 * re * a_s)                       # 398,1 N
        self.assertAlmostEqual(round(0.6 * re * round(a_s, 3), 1), 398.0)            # con As redondeada a 2,073
        self.assertAlmostEqual(round(f["allowable_n"], 1), 398.1)
        self.assertAlmostEqual(f["safety_factor"], 0.6 * re * a_s / 100)
        self.assertAlmostEqual(UN.traccion_tornillo(100.0, 2.0)["allowable_n"], re * a_s)
        self.assertIsNone(UN.traccion_tornillo(1e-18, 2.0)["safety_factor"])            # ruido: sin coeficiente

    def test_borde_regla_formula_y_a_mirar(self):
        adm = 39 * 0.25
        regla = UN.borde(2.5, 2.0, 21.667, 3.0, adm)
        self.assertEqual(regla["by"], "rule")
        self.assertAlmostEqual(regla["safety_factor"], 2.5 / (1.5 * 2))
        self.assertFalse(regla["near"])
        cerca = UN.borde(4.0, 2.0, 21.667, 3.0, adm)
        self.assertEqual(cerca["by"], "formula")
        self.assertTrue(cerca["near"])
        tau = 21.667 / (2 * 4.0 * 3.0)
        self.assertAlmostEqual(cerca["demand_mpa"], tau)
        self.assertAlmostEqual(cerca["safety_factor"], adm / math.sqrt(3) / tau)
        lejos = UN.borde(7.0, 2.0, 21.667, 3.0, adm)
        self.assertEqual(lejos["by"], "formula")
        self.assertFalse(lejos["near"])

    def test_arrancamiento_de_m2_en_pla(self):
        dp = 2 - 0.6495 * 0.4
        zs = min(35, 0.5 * 39)
        f_ult = zs / math.sqrt(3) * math.pi * dp * 4
        self.assertAlmostEqual(round(dp, 3), 1.740)
        self.assertAlmostEqual(round(f_ult, 1), 246.2)
        f = UN.arrancamiento(10.0, 2.0, 4.0, PLA.z_estrella, MA.FACTOR_CARGA["short_term"])
        self.assertAlmostEqual(f["over_datasheet_n"], f_ult)
        self.assertAlmostEqual(f["allowable_n"], f_ult * 0.25)                          # 61,5 N
        self.assertAlmostEqual(round(f["allowable_n"], 1), 61.5)


class Secciones(unittest.TestCase):
    def test_barra_maciza_de_12_por_3_flectando_en_el_plano_de_los_12(self):
        p = SE.propiedades(box(-6, -1.5, 6, 1.5))
        self.assertAlmostEqual(p.area, 36)
        # momento a lo largo de Y del plano (el eje de los 3 mm): tensión con la x, I = 3·12³/12
        s = SE.tensiones(p, n=0.0, v=np.zeros(2), m=np.array([0.0, 0.52]), t=0.0)
        self.assertAlmostEqual(s["sigma_mpa"], 6 * 520 / (3 * 12 ** 2), places=6)      # 7,222 MPa
        coef = 39 * 0.25 / s["sigma_eq_mpa"]
        self.assertAlmostEqual(round(coef, 2), 1.35)
        fina = SE.tensiones(SE.propiedades(box(-6, -0.7, 6, 0.7)), n=0.0, v=np.zeros(2), m=np.array([0.0, 0.52]),
                            t=0.0)
        self.assertAlmostEqual(fina["sigma_mpa"], 6 * 520 / (1.4 * 12 ** 2), places=6)  # 15,48 MPa
        self.assertAlmostEqual(round(39 * 0.25 / fina["sigma_mpa"], 2), 0.63)

    def test_la_misma_barra_de_pie_rebaja_el_admisible_por_las_capas(self):
        adm, nz = MA.admisible(PLA, [0, 0, 1], Z, MA.FACTOR_CARGA["short_term"])
        self.assertEqual(nz, 1.0)
        self.assertAlmostEqual(adm, min(35, 19.5) * 0.25)                              # 4,875 MPa
        sigma = 6 * 520 / (3 * 12 ** 2)
        self.assertAlmostEqual(round(adm / sigma, 3), 0.675)

    def test_admisible_oblicuo_tsai_hill_en_pla_breve(self):
        x, z = 39.0, min(35.0, 0.5 * 39.0)                                             # XY y Z* = 19,5
        S = z / math.sqrt(3)

        def tsai_hill(nz):
            s2, c2 = nz * nz, 1 - nz * nz
            return 1 / math.sqrt(c2 * c2 / x ** 2 + s2 * s2 / z ** 2 + s2 * c2 * (1 / S ** 2 - 1 / x ** 2))
        for n, esperado in (([1.0, 0, 0], 9.75), ([0, 0, 1.0], 4.875),
                            ([math.sqrt(0.5), 0, math.sqrt(0.5)], 19.5 * 0.25)):
            adm, nz = MA.admisible(PLA, n, Z, MA.FACTOR_CARGA["short_term"])
            self.assertAlmostEqual(adm, tsai_hill(nz) * 0.25, places=9)
            self.assertAlmostEqual(adm, esperado, places=9)

    def test_criterio_sigma_tau_contra_la_union_entre_capas(self):
        adm_s, adm_t = 9.75, 19.5 * 0.25 / math.sqrt(3)
        self.assertAlmostEqual(SE.coeficiente(5.0, 1.0, adm_s, adm_t), 1 / math.sqrt((5 / adm_s) ** 2 + (1 / adm_t) ** 2))
        self.assertIsNone(SE.coeficiente(1e-12, 1e-12, adm_s, adm_t))
        self.assertEqual(SE.coeficiente(None, None, adm_s, adm_t), 0.0)

    def test_torsion_maciza_l_y_tubo_cerrado(self):
        T = 0.1                                                                          # N·m
        cuadrado = box(-5, -5, 5, 5)
        k = SE.k_torsion_maciza(cuadrado)
        self.assertAlmostEqual(k, 0.208 * 100 * 10, delta=0.208 * 100 * 10 * 1e-3)      # τ = T/(0,208·10³)
        ele = Polygon([(0, 0), (20, 0), (20, 2), (2, 2), (2, 20), (0, 20)])
        # el mayor círculo inscrito está en la esquina: centro (c, c) a c de las dos caras y de la esquina de dentro
        # (2, 2): √2·(2 − c) = c → d = 2c = 4√2/(1 + √2) ≈ 2,343 (antes, la dimensión exterior: 20)
        self.assertAlmostEqual(SE.t_inscrito(ele), 4 * math.sqrt(2) / (1 + math.sqrt(2)), delta=0.01)
        # tubo cuadrado de 20 con las cuatro pieles de 1 (la sección es oblicua: b = e2)
        cara = box(-10, -10, 10, 10)
        piel = SE.Piel(1.0, 1.0, 1.0)
        b = np.array([0.0, 1.0])
        c = SE.cascara(cara, piel, b)
        k = SE.k_torsion_cascara([(cara, c)], c.geometria, piel, b)
        a_m = (400 + 324) / 2                                                            # 362
        self.assertAlmostEqual(k, 2 * a_m * 1.0, places=6)
        self.assertAlmostEqual(T * 1000 / k, T * 1000 / (2 * 362 * 1), places=9)
        # un agujero que la cruza no la abre (0.4.0 la daba por abierta: 16 mm³). Exacto, por alabeo: 1000, 288, 749
        for largo, ancho, quita, exacto in ((24, 31.2, Point(12, 16).buffer(1.7, 32), 1000),
                                            (20, 12, Point(10, 6).buffer(3, 32), 288), (24, 24, box(5, 5, 19, 19), 749)):
            cara = box(0, 0, largo, ancho).difference(quita)
            fina = SE.Piel(0.84, 0.8, 0.8)
            c = SE.cascara(cara, fina, b)
            k = SE.k_torsion_cascara([(cara, c)], c.geometria, fina, b)
            self.assertLess(k, 1.12 * exacto)
            self.assertGreater(k, 0.6 * exacto)
            self.assertLessEqual(k, SE.k_torsion_maciza(cara))
        cara = box(-10, -10, 10, 10)
        # sin tapa de arriba la cáscara está abierta: la de maciza con su área y la piel más fina > 0
        c = SE.cascara(cara, SE.Piel(1.0, 0.0, 1.0), b)
        k = SE.k_torsion_cascara([(cara, c)], c.geometria, SE.Piel(1.0, 0.0, 1.0), b)
        self.assertAlmostEqual(k, 0.208 * c.geometria.area * 1.0, places=6)

    def test_cortante_en_cascara_3_v_entre_a_y_en_maciza_1_5(self):
        from talos_trabajadores.aguanta import operacion as O
        cara = box(-5, -5, 5, 5)
        V = 2.0
        for piel, k in ((SE.Piel(0.84, 0.8, 0.8), 3.0), (None, 1.5)):
            r = O._rama_geo([cara], piel, np.array([0.0, 1.0])).calc()
            p = SE.propiedades(r.geometria)
            ts = SE.tensiones(p, n=0.0, v=np.array([V, 0.0]), m=np.zeros(2), t=0.0, k_cortante=r.k_cortante,
                              k_torsion=r.k_torsion)
            self.assertAlmostEqual(ts["tau_mpa"], k * V / p.area, places=9)

    def test_cascara_por_direcciones_paredes_a_lo_largo_de_a_y_tapas_a_lo_largo_de_b(self):
        # cara de 12 (a = e1) × 3 (b = e2): dos paredes de w a lo largo de a y la tapa de abajo; sin tapa de arriba
        b = np.array([0.0, 1.0])
        cara = box(-6, -1.5, 6, 1.5)
        c = SE.cascara(cara, SE.Piel(0.84, 0.0, 0.6), b)
        self.assertAlmostEqual(c.geometria.area, 2 * 0.84 * 3 + 0.6 * (12 - 2 * 0.84), places=6)      # 11,232
        self.assertAlmostEqual(round(c.geometria.area, 3), 11.232)
        c = SE.cascara(cara, SE.Piel(0.84, 1.0, 0.6), b)
        self.assertAlmostEqual(c.geometria.area, 36 - (12 - 2 * 0.84) * (3 - 1.0 - 0.6), places=6)    # 21,552
        self.assertAlmostEqual(round(c.geometria.area, 3), 21.552)
        # la tapa de arriba está hacia +b: la de abajo (0,6) queda en y = −1,5…−0,9
        self.assertAlmostEqual(c.relleno.bounds[1], -1.5 + 0.6, places=9)
        self.assertAlmostEqual(c.relleno.bounds[3], 1.5 - 1.0, places=9)

    def test_cascara_de_10_por_10_inercia_respecto_al_eje_a(self):
        b = np.array([0.0, 1.0])
        c = SE.cascara(box(-5, -5, 5, 5), SE.Piel(2 * 0.42, 4 * 0.2, 4 * 0.2), b)
        p = SE.propiedades(c.geometria)
        k = int(np.argmax(np.abs(p.ejes @ np.array([1.0, 0.0]))))                # el eje principal que es a (e1)
        self.assertAlmostEqual(p.i_ejes[k], (10 * 10 ** 3 - 8.32 * 8.4 ** 3) / 12, places=6)       # 422,4 mm⁴
        self.assertAlmostEqual(round(p.i_ejes[k], 1), 422.4)
        maciza = SE.propiedades(box(-5, -5, 5, 5))
        self.assertAlmostEqual(maciza.i1, 10 ** 4 / 12, places=6)                       # 833,3 mm⁴

    def test_seccion_que_es_una_capa_solo_paredes_y_sin_paredes_area_cero(self):
        cara = box(-5, -5, 5, 5)
        c = SE.cascara(cara, SE.Piel(0.84, 0.8, 0.8), None)
        self.assertAlmostEqual(c.geometria.area, 100 - (10 - 2 * 0.84) ** 2, places=6)
        c = SE.cascara(cara, SE.Piel(0.0, 0.8, 0.8), None)
        self.assertIsNone(c.geometria)                                                 # área resistente 0
        self.assertFalse(c.maciza)
        # una cara más fina que dos paredes es toda piel: cuenta entera
        c = SE.cascara(box(-5, -0.5, 5, 0.5), SE.Piel(0.84, 0.0, 0.0), None)
        self.assertTrue(c.maciza)
        self.assertAlmostEqual(c.geometria.area, 10.0)

    def test_el_cortante_y_el_torsor_usan_la_seccion_y_su_grosor_menor(self):
        p = SE.propiedades(box(-6, -1.5, 6, 1.5))
        s = SE.tensiones(p, n=0.0, v=np.array([3.6, 0.0]), m=np.zeros(2), t=0.1)
        tau = 1.5 * 3.6 / 36 + 100 / (0.208 * 36 * 3)
        self.assertAlmostEqual(s["tau_mpa"], tau, places=6)
        self.assertAlmostEqual(s["sigma_eq_mpa"], math.sqrt(3) * tau, places=6)

    def test_dos_ramas_seccion_compuesta_y_la_torsion_como_par_de_fuerzas(self):
        # dos brazos de 12 (e1 = x) × 3 (e2 = y) con centros en y = ±16; tramo a lo largo de u = z; 2 N en +x en
        # (0, 10, 50): respecto al centro común (0, 0, 5), M = r × F con r = (0, 10, 45) mm
        F = np.array([2.0, 0, 0])
        carga = SE.Carga("punta", np.array([0, 10.0, 50.0]), F, np.zeros(3), punto_de_tramo=True)
        ramas = [box(-6, 14.5, 6, 17.5), box(-6, -17.5, 6, -14.5)]
        filas = SE.en_estacion([carga], np.zeros(3), np.array([0, 0, 1.0]), 5.0, np.array([1.0, 0, 0]),
                               np.array([0, 1.0, 0]), ramas)
        M = np.cross(np.array([0, 10.0, 45.0]) / 1000, F)                  # (0; 0,09; −0,02) N·m
        sigma = abs(M[1]) * 1000 * 6 / (2 * 3 * 12 ** 3 / 12)                # flexión con la x: I = 864 → 0,625 MPa
        t = abs(M[2]) * 1000                                                 # 20 N·mm
        tau = 1.5 * 2.0 / 72 + 1.5 * (t / 32) / 36                           # V con el área total + par ±T/h, h = 32
        for f in filas:
            self.assertAlmostEqual(f["sigma_mpa"], sigma, places=9)
            self.assertAlmostEqual(f["tau_mpa"], tau, places=9)
            self.assertAlmostEqual(f["torsion_branches_mpa"], math.sqrt(3) * 1.5 * (t / 32) / 36, places=9)

    def test_el_momento_de_una_carga_se_traslada_al_centro_de_la_estacion_con_su_signo(self):
        # 2 N en −z en (0, 50, 0) con el momento que anula su flexión en la estación s = 10 (centro (0, 10, 0)):
        # M_carga = (c − p) × F; bien trasladado, M = M_carga + (p − c) × F = 0 y solo queda el cortante
        F = np.array([0, 0, -2.0])
        p, c = np.array([0, 50.0, 0]), np.array([0, 10.0, 0])
        m_carga = np.cross((c - p) / 1000, F)                                  # (0,08; 0; 0) N·m
        carga = SE.Carga("punta", p, F, m_carga, punto_de_tramo=True)
        [f] = SE.en_estacion([carga], np.zeros(3), np.array([0, 1.0, 0]), 10.0, np.array([1.0, 0, 0]),
                             np.array([0, 0, -1.0]), [box(-3, -2, 3, 2)])
        self.assertAlmostEqual(f["m_nm"], 0.0, places=12)
        self.assertAlmostEqual(f["sigma_mpa"], 0.0, places=9)
        self.assertAlmostEqual(f["tau_mpa"], 1.5 * 2.0 / 24, places=9)
        # con el signo cambiado saldría 2·0,08 N·m: σ = 160·6/(6·4²)… lo que la prueba no deja pasar
        self.assertGreater(6 * 160 / (6 * 4 ** 2), 1.0)

    def test_voladizo_con_carga_en_la_punta_la_peor_estacion_es_la_mas_lejana_de_la_carga(self):
        # barra de b = 6 (x) por h = 4 (z) a lo largo de y, de y = 0 (empotrada) a y = 50, P = 2 N en −Z en la punta
        b, h, largo, p_n = 6.0, 4.0, 50.0, 2.0
        cargas = [SE.Carga("empotre", np.array([0, 0, 0.0]), np.array([0, 0, p_n]),
                           np.array([p_n * largo / 1000, 0, 0]), punto_de_tramo=True),
                  SE.Carga("punta", np.array([0, largo, 0.0]), np.array([0, 0, -p_n]), np.zeros(3),
                           punto_de_tramo=True)]
        u = np.array([0, 1.0, 0])

        def corte(s):          # la sección en la estación s: el rectángulo b × h en el plano (x, z)
            return [box(-b / 2, -h / 2, b / 2, h / 2)]
        filas = SE.estaciones_de_prueba(cargas, origen=np.zeros(3), u=u, desde=5.0, hasta=largo, paso=1.0,
                                        corte=corte, base_plano=(np.array([1.0, 0, 0]), np.array([0, 0, 1.0])))
        peor = max(filas, key=lambda f: f["sigma_eq_mpa"])
        x = largo - peor["s_mm"]
        self.assertAlmostEqual(peor["s_mm"], 5.0)
        self.assertAlmostEqual(peor["sigma_mpa"] - 0, 6 * p_n * x / (b * h ** 2), places=6)


if __name__ == "__main__":
    unittest.main()
