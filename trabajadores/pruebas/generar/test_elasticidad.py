"""El cálculo de `generar` contra la fórmula de la viga en voladizo y contra el equilibrio (encargo G1, punto 4). Las
mallas se hacen aquí (una caja partida en tetraedros): no hace falta gmsh."""

import unittest

import numpy as np

from talos_trabajadores.generar import elasticidad as EL

E, NU = 2680.0, 0.35


def caja(lados, partes):
    """Una caja [0, l] partida en nx × ny × nz ladrillos de seis tetraedros: (puntos, tetraedros)."""
    from skfem import MeshTet
    m = MeshTet.init_tensor(*(np.linspace(0, lado, n + 1) for lado, n in zip(lados, partes)))
    return m.p.T, m.t.T


def caras(modelo, cual):
    """Las caras del borde cuyo centro cumple `cual(centro)`."""
    b = modelo.m.boundary_facets()
    c = modelo.m.p[:, modelo.m.facets[:, b]].mean(axis=1).T
    return b[[bool(cual(x)) for x in c]]


class Voladizo(unittest.TestCase):
    """60 × 6 × 6 mm, empotrada en x = 0 y 10 N hacia −z en la punta."""
    L, H, F = 60.0, 6.0, 10.0

    @classmethod
    def setUpClass(cls):
        p, t = caja((cls.L, cls.H, cls.H), (30, 4, 4))
        cls.m = EL.Modelo(p, t, E, NU)
        cls.raiz = cls.m.nodos_de_caras(caras(cls.m, lambda x: x[0] < 1e-6))
        cls.punta = cls.m.nodos_de_caras(caras(cls.m, lambda x: x[0] > cls.L - 1e-6))
        cls.centro = np.array([cls.L, cls.H / 2, cls.H / 2])
        cls.f = cls.m.repartir(cls.punta, [0, 0, -cls.F], [0, 0, 0], cls.centro)
        cls.s = EL.resolver(cls.m, cls.f, [EL.Rigido(cls.raiz, np.zeros(3), True)])

    def test_la_flecha_es_la_de_la_formula(self):
        inercia = self.H ** 4 / 12
        teoria = self.F * self.L ** 3 / (3 * E * inercia)
        flecha = -self.s.u.reshape(-1, 3)[self.punta, 2].mean()
        self.assertLess(abs(flecha / teoria - 1), 0.01, (flecha, teoria))

    def test_la_tension_a_media_viga_es_la_de_la_formula(self):
        sig = EL.en_vertices(self.m, EL.tensiones(self.m, self.s.u))
        p = self.m.m.p.T
        arriba = np.linalg.norm(p - [self.L / 2, self.H / 2, self.H], axis=1).argmin()
        np.testing.assert_allclose(p[arriba], [self.L / 2, self.H / 2, self.H], atol=1e-6)
        teoria = 6 * self.F * self.L / 2 / self.H ** 3
        self.assertLess(abs(sig[arriba, 0, 0] / teoria - 1), 0.01, (sig[arriba, 0, 0], teoria))

    def test_las_reacciones_son_la_carga(self):
        F, M = self.m.resultante(self.s.reaccion, [0, self.H / 2, self.H / 2])
        np.testing.assert_allclose(F, [0, 0, self.F], atol=1e-5)
        np.testing.assert_allclose(M, [0, -self.F * self.L, 0], atol=1e-3)

    def test_el_peso_propio_suma_lo_que_pesa_y_en_su_centro(self):
        F, M = self.m.resultante(self.m.peso([0, 0, -0.5]), [self.L / 2, self.H / 2, self.H / 2])
        np.testing.assert_allclose(F, [0, 0, -0.5], atol=1e-12)
        np.testing.assert_allclose(M, 0, atol=1e-10)

    def test_cargar_por_una_parte_rigida_suelta_da_la_misma_flecha(self):
        s = EL.resolver(self.m, self.f, [EL.Rigido(self.raiz, np.zeros(3), True),
                                         EL.Rigido(self.punta, self.centro, False)])
        a = self.s.u.reshape(-1, 3)[self.punta, 2].mean()
        b = s.u.reshape(-1, 3)[self.punta, 2]
        self.assertLess(abs(b.mean() / a - 1), 0.005)
        x = self.m.x[self.punta]                                    # y se mueve como un rígido: w lineal en y, z
        ajuste = np.linalg.lstsq(np.c_[np.ones(len(x)), x[:, 1:]], b, rcond=None)[1]
        self.assertLess(float(ajuste.sum()) if len(ajuste) else 0.0, 1e-9)


class PartesRigidas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p, t = caja((20.0, 6.0, 4.0), (10, 3, 2))
        cls.m = EL.Modelo(p, t, E, NU)
        cls.a = cls.m.nodos_de_caras(caras(cls.m, lambda x: x[0] < 1e-6))
        cls.b = cls.m.nodos_de_caras(caras(cls.m, lambda x: x[0] > 20 - 1e-6))

    def test_por_lo_que_gira_libre_no_pasa_par(self):
        """Sujeta por los dos extremos y con un par repartido alrededor de x: con el extremo b libre de girar, el par
        sale entero por a; sin giro libre, se reparte."""
        eje = np.array([1.0, 0, 0])
        centro = np.array([10.0, 3, 2])
        medio = self.m.nodos_de_tetraedros(np.nonzero(abs(self.m.m.p[0][self.m.m.t].mean(axis=0) - 10) < 2)[0])
        f = self.m.repartir(medio, [0, 0, 0], [100.0, 0, 0], centro)

        def par_en(nodos, giros):
            s = EL.resolver(self.m, f, [EL.Rigido(self.a, centro, True), EL.Rigido(self.b, centro, True, giros)])
            r = np.zeros_like(s.reaccion).reshape(-1, 3)
            r[nodos] = s.reaccion.reshape(-1, 3)[nodos]
            return self.m.resultante(r.ravel(), centro)[1][0]
        libre = [EL.Giro(self.b, centro, eje)]
        self.assertAlmostEqual(par_en(self.b, libre), 0.0, places=5)
        self.assertAlmostEqual(par_en(self.a, libre), -100.0, places=4)
        self.assertAlmostEqual(par_en(self.b, []), -50.0, delta=1.0)

    def test_sin_sujecion_no_hay_resultado(self):
        f = self.m.peso([0, 0, -1])
        with self.assertRaises(EL.NoSeResuelve):
            EL.resolver(self.m, f, [])
        with self.assertRaises(EL.NoSeResuelve):
            EL.resolver(self.m, f, [EL.Rigido(self.a, np.zeros(3), False)])

    def test_dos_zonas_que_comparten_nodos_no_valen(self):
        with self.assertRaises(EL.NoSeResuelve):
            EL.resolver(self.m, self.m.peso([0, 0, -1]), [EL.Rigido(self.a, np.zeros(3), True),
                                                          EL.Rigido(self.a, np.zeros(3), False)])

    def test_una_traccion_uniforme_da_la_tension_uniforme(self):
        """24 N en 24 mm² son 1 MPa lejos de los extremos."""
        f = self.m.repartir(self.b, [24.0, 0, 0], [0, 0, 0], [20, 3, 2])
        s = EL.resolver(self.m, f, [EL.Rigido(self.a, np.zeros(3), True)])
        vm = EL.von_mises(EL.en_vertices(self.m, EL.tensiones(self.m, s.u)))
        medio = abs(self.m.m.p[0] - 10) < 1.5
        np.testing.assert_allclose(vm[medio], 1.0, atol=0.02)


if __name__ == "__main__":
    unittest.main()
