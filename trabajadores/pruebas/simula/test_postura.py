"""La peor postura (simula/postura.py) con masas hechas a mano: la forma cerrada contra mj_inverse, el máximo cerrado
con sus límites, la búsqueda contra una rejilla fina independiente en numpy (sin código de la orden), qué posturas mira
la rejilla de una cadena larga contra la lista entera hecha aquí y la cota segura contra su fórmula escrita aquí."""

from __future__ import annotations

import itertools
import math
import tracemalloc
import unittest

import numpy as np

from talos_trabajadores.simula import modelo as MO
from talos_trabajadores.simula import postura as P

from .test_modelo import cuerpos_en_cadena, junta, puntual

G = 9.80665


def rot(eje, grados):
    k = np.asarray(eje, dtype=float)
    k = k / np.linalg.norm(k)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    a = math.radians(grados)
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


def buscador(juntas, masas, gravedad, paso=5.0):
    cuerpos = cuerpos_en_cadena(*juntas)
    xml = MO.mjcf("prueba", cuerpos, masas, gravedad, {j["id"]: 1.0 for j in juntas})
    sim = MO.Simulador(MO.cargar(xml))
    return P.Buscador(sim, cuerpos, juntas, masas, paso)


def par_cadena(cadena, masas_de, postura, gravedad, k):
    """Estática independiente de una cadena serie: `cadena` = [(id, punto, eje)] de la base hacia fuera; `masas_de`:
    {id de la junta que mueve su cuerpo: [(g, centro con todo a cero)]}; par (N·m) que hace la junta k-ésima."""
    g = np.asarray(gravedad, dtype=float)
    g = g / np.linalg.norm(g) * G
    R, t = np.eye(3), np.zeros(3)               # transformación acumulada (x → R x + t)
    ejes, puestas = [], {}
    for jid, p, e in cadena:
        p, e = np.asarray(p, dtype=float), np.asarray(e, dtype=float) / np.linalg.norm(e)
        pw, ew = R @ p + t, R @ e
        Rj = rot(ew, postura[jid])
        R, t = Rj @ R, Rj @ (t - pw) + pw
        ejes.append((pw, ew))
        puestas[jid] = [(m, R @ np.asarray(c, dtype=float) + t) for m, c in masas_de.get(jid, [])]
    q, e = ejes[k]
    tau = 0.0
    for jid, _, _ in cadena[k:]:
        for m, r in puestas[jid]:
            tau += e @ np.cross((r - q) / 1000, m / 1000 * g)
    return -tau


# s2 (b): cadera en el origen y rodilla en (0, 0, −40), ejes X, g −Z; muslo 20 g a z −20, servo de la rodilla 10 g en
# la rodilla, tibia 20 g en (0, 30, −40), pie 50 g en (0, 60, −40): la rodilla doblada a cero
CADENA_S2 = [("cadera", (0, 0, 0), (1, 0, 0)), ("rodilla", (0, 0, -40), (1, 0, 0))]
MASAS_S2 = {"cadera": [(20, (0, 0, -20)), (10, (0, 0, -40))], "rodilla": [(20, (0, 30, -40)), (50, (0, 60, -40))]}
# m1b: cadera eje Y en el origen; «giro» eje Z en (0, 0, −40), paralelo a g con todo a cero; pie 50 g a 30 mm del eje
CADENA_M1B = [("cadera", (0, 0, 0), (0, 1, 0)), ("giro", (0, 0, -40), (0, 0, 1))]
MASAS_M1B = {"giro": [(50, (30, 0, -40))]}


def modelo_de(cadena, masas_de, padres=None):
    juntas, masas, padre = [], [puntual("b", "base", 1, (0, 0, 0), 1.0)], "base"
    for jid, p, e in cadena:
        hijo = f"c_{jid}"
        juntas.append(junta(jid, padre, hijo, eje=e, punto=p))
        for i, (m, c) in enumerate(masas_de.get(jid, [])):
            masas.append(puntual(f"{jid}_{i}", hijo, m, c, 1.0))
        if not masas_de.get(jid):            # MuJoCo no admite un cuerpo con junta y sin masa: 1 mg en su eje
            masas.append(puntual(f"{jid}_eje", hijo, 1e-3, p, 1.0))
        padre = hijo
    return juntas, masas


def rejilla_fina(cadena, masas_de, gravedad, k, paso=1.0):
    """El mayor |par| de la junta k en una rejilla fina de todas las juntas de la cadena (numpy, sin la orden)."""
    ids = [c[0] for c in cadena]
    angulos = np.arange(-90, 90 + 1e-9, paso)
    mejor = (0.0, None)
    for combo in np.array(np.meshgrid(*[angulos] * len(ids))).T.reshape(-1, len(ids)):
        v = abs(par_cadena(cadena, masas_de, dict(zip(ids, combo)), gravedad, k))
        if v > mejor[0]:
            mejor = (v, combo)
    return mejor


class FormaCerrada(unittest.TestCase):
    def test_a_cos_mas_b_sen_mas_c_ajustado_con_tres_coincide_con_mj_inverse_en_otros_cinco(self):
        # cadena de 3 juntas con ejes no paralelos y masas fuera de los ejes; 20 posturas al azar (semilla fija)
        cadena = [("a", (0, 0, 0), (1, 0, 0)), ("b", (0, 10, -30), (0, 1, 1)), ("c", (5, 20, -60), (1, 1, 0))]
        masas = {"a": [(20, (3, 5, -15))], "b": [(15, (8, 15, -45))], "c": [(30, (20, 40, -70))]}
        juntas, ms = modelo_de(cadena, masas)
        B = buscador(juntas, ms, [0.2, -0.3, -1])
        rng = np.random.default_rng(1234)
        peor = 0.0
        for _ in range(20):
            q = np.radians(rng.uniform(-90, 90, 3))
            i, k = int(rng.integers(3)), int(rng.integers(3))
            f = []
            for n in range(3):
                qq = q.copy()
                qq[i] = q[i] + n * 2 * math.pi / 3
                f.append((qq[i], B.tau(qq)[k]))
            a, b, c = P.trig(f)
            for th in rng.uniform(-math.pi, math.pi, 5):
                qq = q.copy()
                qq[i] = th
                peor = max(peor, abs(a * math.cos(th) + b * math.sin(th) + c - B.tau(qq)[k]))
        self.assertLessEqual(peor, 1e-9)

    def test_el_maximo_cerrado_mira_los_limites_y_los_estacionarios(self):
        # f = cos θ: en [−90°, 90°] su mayor |f| es 1 en 0 (estacionario); en [30°, 60°] es cos 30° en el límite
        self.assertAlmostEqual(P.maximo_cerrado(1, 0, 0, -math.pi / 2, math.pi / 2)[0], 0.0, delta=1e-15)
        t, v = P.maximo_cerrado(1, 0, 0, math.radians(30), math.radians(60))
        self.assertAlmostEqual(t, math.radians(30), delta=1e-15)
        self.assertAlmostEqual(v, math.cos(math.radians(30)), delta=1e-15)
        # f = sen θ + 0,5: el mayor |f| en [−90°, 90°] es 1,5 en 90°; el mínimo (−0,5 en −90°) pierde
        t, v = P.maximo_cerrado(0, 1, 0.5, -math.pi / 2, math.pi / 2)
        self.assertAlmostEqual((t, v), (math.pi / 2, 1.5), delta=1e-15)
        # f = −sen θ en [−170°, 170°]: el mayor |f| es 1 en ±90° (dentro); sin mirar los estacionarios saldría sen 170°
        t, v = P.maximo_cerrado(0, -1, 0, math.radians(-170), math.radians(170))
        self.assertAlmostEqual(abs(v), 1.0, delta=1e-15)
        # límites de más de media vuelta: el estacionario + π también entra
        # (f = cos θ − 0,2 en [10°, 350°]: 1,2 en 180° frente a cos 10° − 0,2 = 0,78 en los límites)
        t, v = P.maximo_cerrado(1, 0, -0.2, math.radians(10), math.radians(350))
        self.assertAlmostEqual(t, math.pi, delta=1e-12)
        self.assertAlmostEqual(v, -1.2, delta=1e-12)


class PeorPostura(unittest.TestCase):
    def test_cadena_con_la_rodilla_doblada_la_cadera_pide_la_pata_estirada(self):
        juntas, ms = modelo_de(CADENA_S2, MASAS_S2)
        B = buscador(juntas, ms, [0, 0, -1])
        cadera = B.buscar("cadera")
        # Σ m·d con la pata estirada: 20·20 + 10·40 + 20·70 + 50·100 = 7200 g·mm
        esperado = 0.1 * G * 0.072
        self.assertAlmostEqual(abs(cadera.par), esperado, delta=1e-9)
        self.assertAlmostEqual(cadera.cota, esperado, delta=1e-12)
        self.assertEqual(cadera.metodo, "rejilla_y_ascenso")
        self.assertEqual(cadera.juntas, ["cadera", "rodilla"])
        self.assertAlmostEqual(cadera.postura["rodilla"], -90.0, delta=1e-6)
        rodilla = B.buscar("rodilla")
        self.assertAlmostEqual(abs(rodilla.par), G * (20 * 30 + 50 * 60) * 1e-6, delta=1e-9)
        # contra una rejilla fina independiente (1°)
        for k, r in ((0, cadera), (1, rodilla)):
            fina, _ = rejilla_fina(CADENA_S2, MASAS_S2, [0, 0, -1], k)
            self.assertGreaterEqual(abs(r.par), fina - 1e-12)
            self.assertAlmostEqual(abs(r.par), abs(par_cadena(CADENA_S2, MASAS_S2, r.postura, [0, 0, -1], k)),
                                   delta=1e-12)

    def test_la_junta_de_arriba_cambia_la_gravedad_que_ve_la_de_abajo(self):
        juntas, ms = modelo_de(CADENA_M1B, MASAS_M1B)
        B = buscador(juntas, ms, [0, 0, -1])
        giro = B.buscar("giro")
        self.assertEqual(giro.juntas, ["cadera", "giro"])
        self.assertAlmostEqual(abs(giro.par), 0.05 * G * 0.030, delta=1e-9)
        self.assertAlmostEqual(abs(giro.postura["cadera"]), 90.0, delta=1e-6)
        fina, _ = rejilla_fina(CADENA_M1B, MASAS_M1B, [0, 0, -1], 1, paso=2.0)
        self.assertGreaterEqual(abs(giro.par), fina - 1e-12)
        self.assertAlmostEqual(giro.cota, 0.05 * G * 0.030, delta=1e-12)

    def test_una_junta_sola_es_exacta_con_tres_evaluaciones_y_cualquier_paso(self):
        # s2 (a): 611,8 g a 100 mm con el brazo a 45°: el máximo m·g·r a −45°, que el paso de 30° no mira
        r = 100 / math.sqrt(2)
        for paso in (5.0, 30.0):
            juntas, ms = modelo_de([("codo", (0, 0, 0), (1, 0, 0))], {"codo": [(611.8, (0, r, r))]})
            res = buscador(juntas, ms, [0, 0, -1], paso).buscar("codo")
            self.assertEqual(res.metodo, "cerrado")
            self.assertAlmostEqual(abs(res.par), 0.6118 * G * 0.1, delta=1e-9)
            self.assertAlmostEqual(res.postura["codo"], -45.0, delta=1e-6)
            self.assertEqual(res.posturas, 4)

    def test_las_ramas_no_influyen_y_dos_juntas_iguales_comparten_rejilla(self):
        # dos patas colgando de la base: la de una no influye en la otra
        j1 = junta("izq", "base", "pi", eje=(1, 0, 0), punto=(0, 10, 0))
        j2 = junta("der", "base", "pd", eje=(1, 0, 0), punto=(0, -10, 0))
        ms = [puntual("b", "base", 1, (0, 0, 0), 1.0), puntual("mi", "pi", 10, (0, 10, -30), 1.0),
              puntual("md", "pd", 10, (0, -10, -30), 1.0)]
        B = buscador([j1, j2], ms, [0, 0, -1])
        self.assertEqual(B.influyen("izq"), ["izq"])
        self.assertEqual(B.buscar("der").metodo, "cerrado")


class Rejilla(unittest.TestCase):
    """Qué posturas mira la rejilla (encargo 4): sin hacer la lista de todas, las mismas que si se hiciera. El par de cada
    una no se calcula (`tau` de pega): aquí solo cuentan las posturas."""

    def buscador_de(self, n: int, paso: float = 90.0) -> P.Buscador:
        cadena = [(f"j{i}", (0, 0, -10 * i), ((1, 0, 0), (0, 1, 0), (1, 1, 1))[i % 3]) for i in range(n)]
        juntas, ms = modelo_de(cadena, {f"j{n - 1}": [(5, (0, 3, -10 * n))]})
        for i, j in enumerate(juntas):
            j["limites_grados"] = [-20.0 - i, 90.0 - 2 * i]
        B = buscador(juntas, ms, [0, 0, -1], paso)
        B.tau = lambda q: np.zeros(n)
        return B

    def lista_entera(self, B: P.Buscador, paso: float) -> list:
        return list(itertools.product(*[MO.angulos(j["limites_grados"], paso) for j in B.juntas]))

    def test_si_caben_todas_las_mira_todas_en_el_orden_de_siempre(self):
        B = self.buscador_de(4, 30.0)
        r = B._rejilla(tuple(B.ids))
        todas = self.lista_entera(B, r["paso"])
        self.assertGreater(len(todas), 200)
        self.assertFalse(r["muestreo"])
        self.assertTrue(np.array_equal(r["Q"], np.radians(np.array(todas, dtype=float))))

    def test_si_no_caben_la_muestra_es_la_que_sale_de_la_lista_entera(self):
        for n in (10, 11):
            B = self.buscador_de(n)
            r = B._rejilla(tuple(B.ids))
            todas = self.lista_entera(B, r["paso"])
            self.assertEqual(len(todas), 3 ** n)
            elegidas = np.random.default_rng(0).choice(len(todas), P.POSTURAS_MAX, replace=False)
            esperada = np.radians(np.array([todas[i] for i in sorted(elegidas)], dtype=float))
            self.assertTrue(r["muestreo"])
            self.assertTrue(np.array_equal(r["Q"], esperada))

    def test_con_justo_20000_posturas_las_mira_todas_y_con_una_mas_por_junta_toma_la_muestra(self):
        juntas, ms = modelo_de([(f"j{i}", (0, 0, -10 * i), (1, 0, 0)) for i in range(4)], {"j3": [(5, (0, 3, -40))]})
        for j, hasta in zip(juntas, (45, 45, 45, 95)):          # de 5 en 5 grados: 10 · 10 · 10 · 20 posturas
            j["limites_grados"] = [0.0, float(hasta)]
        B = buscador(juntas, ms, [0, 0, -1], 5.0)
        B.tau = lambda q: np.zeros(4)
        r = B._rejilla(tuple(B.ids))
        self.assertEqual((r["muestreo"], r["paso"], len(r["Q"])), (False, 5.0, P.POSTURAS_MAX))
        self.assertTrue(np.array_equal(r["Q"], np.radians(np.array(self.lista_entera(B, 5.0), dtype=float))))
        self.assertTrue(np.array_equal(np.array(P._cuales([2, 10000], 20000)).T,
                                       list(itertools.product(range(2), range(10000)))))
        numeros = np.sort(np.random.default_rng(0).choice(20002, P.POSTURAS_MAX, replace=False))
        self.assertTrue(np.array_equal(np.array(P._cuales([2, 10001], 20002)).T, [divmod(int(x), 10001) for x in numeros]))

    def test_mientras_quepan_en_64_bits_la_muestra_son_sus_numeros_descifrados(self):
        for juntas in (20, 39):             # 3³⁹ es la mayor potencia de 3 que cuenta un entero de 64 bits
            elegidas = np.random.default_rng(0).choice(3 ** juntas, P.POSTURAS_MAX, replace=False)
            esperada = []
            for x in sorted(int(e) for e in elegidas):
                cifras = []
                for _ in range(juntas):
                    x, cifra = divmod(x, 3)
                    cifras.append(cifra)
                esperada.append(cifras[::-1])
            self.assertTrue(np.array_equal(np.array(P._cuales([3] * juntas, 3 ** juntas)).T, esperada), juntas)

    def test_con_mas_de_64_bits_la_muestra_tambien_es_siempre_la_misma(self):
        una, otra = (np.array(P._cuales([3] * 41, 3 ** 41)) for _ in range(2))
        self.assertEqual(una.shape, (41, P.POSTURAS_MAX))
        self.assertTrue(np.array_equal(una, otra))

    def test_con_20_y_con_45_juntas_la_muestra_no_pide_la_lista_entera(self):
        for n in (20, 45):              # 3²⁰ son 3.487 millones de posturas; 3⁴⁵ no cabe en un entero de 64 bits
            B = self.buscador_de(n)
            tracemalloc.start()
            try:
                r = B._rejilla(tuple(B.ids))
                pico = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            self.assertLess(pico, 60e6)
            self.assertTrue(r["muestreo"])
            self.assertEqual(r["Q"].shape, (P.POSTURAS_MAX, n))
            self.assertEqual(len(np.unique(r["Q"], axis=0)), P.POSTURAS_MAX)
            for i, j in enumerate(B.juntas):        # cada junta, en sus límites y en cero, los tres a menudo
                valores, veces = np.unique(r["Q"][:, i], return_counts=True)
                self.assertTrue(np.array_equal(valores, np.radians(MO.angulos(j["limites_grados"], r["paso"]))))
                self.assertGreater(veces.min(), P.POSTURAS_MAX / 4)


class Cota(unittest.TestCase):
    def test_la_cota_con_el_eje_fuera_del_origen_es_la_distancia_a_la_recta_del_eje(self):
        # eje X por (0, 20, 30); masa 40 g en (5, 20, −10): a 40 mm de la recta (y a √(5²+20²+10²) del origen)
        juntas, ms = modelo_de([("codo", (0, 20, 30), (1, 0, 0))], {"codo": [(40, (5, 20, -10))]})
        B = buscador(juntas, ms, [0, 0, -1])
        self.assertAlmostEqual(B.cota("codo"), 0.040 * G * 0.040, delta=1e-12)

    def test_la_cota_de_una_cadena_suma_las_distancias_entre_los_ejes(self):
        # cadera eje Y en (0, 0, 10); rodilla eje Z en (3, 4, −20): d(rodilla, recta cadera) = √(3² + 30²);
        # pie 10 g en (3, 16, −25): a √(12² + 5²) = 13 mm del punto de la rodilla
        cadena = [("cadera", (0, 0, 10), (0, 1, 0)), ("rodilla", (3, 4, -20), (0, 0, 1))]
        juntas, ms = modelo_de(cadena, {"rodilla": [(10, (3, 16, -25))]})
        B = buscador(juntas, ms, [0, 0, -1])
        self.assertAlmostEqual(B.cota("cadera"), 0.010 * G * (math.hypot(3, 30) + 13) / 1000, delta=1e-12)
        self.assertAlmostEqual(B.cota("rodilla"), 0.010 * G * 12 / 1000, delta=1e-12)


if __name__ == "__main__":
    unittest.main()
