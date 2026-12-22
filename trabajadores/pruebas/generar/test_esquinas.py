"""Las esquinas vivas hacia dentro: solo donde las caras se juntan por el lado del hueco y sin redondeo."""

from __future__ import annotations

import unittest

import cadquery as cq
import numpy as np

from talos_trabajadores.generar.esquinas import vivas


def en(w) -> np.ndarray:
    return vivas(w.val().wrapped)[0]


class Esquinas(unittest.TestCase):
    ele = staticmethod(lambda: cq.Workplane("XY").box(20, 20, 5, centered=False).cut(
        cq.Workplane("XY").box(15, 15, 5, centered=False).translate((5, 5, 0))))

    def test_una_caja_y_un_agujero_no_tienen(self):
        self.assertEqual(0, len(en(cq.Workplane("XY").box(10, 10, 5))))
        self.assertEqual(0, len(en(cq.Workplane("XY").box(10, 10, 5).faces(">Z").workplane().hole(4))))

    def test_una_ele_tiene_una_en_su_rincon(self):
        x = en(self.ele())
        np.testing.assert_allclose(x[:, :2], 5, atol=1e-6)
        self.assertEqual((0.0, 5.0), (round(x[:, 2].min(), 6), round(x[:, 2].max(), 6)))

    def test_redondeada_ya_no(self):
        self.assertEqual(0, len(en(self.ele().edges(cq.selectors.BoxSelector((4, 4, -1), (6, 6, 6))).fillet(1.0))))

    def test_el_fondo_de_un_avellanado_si(self):
        x = en(cq.Workplane("XY").box(20, 20, 8).faces(">Z").workplane().cboreHole(3, 8, 3))
        np.testing.assert_allclose(np.hypot(x[:, 0], x[:, 1]), 4, atol=1e-6)

    def test_la_pared_de_cada_esquina_es_la_mas_fina_de_alli_y_no_la_de_la_pieza(self):
        # una lengüeta de 2 mm que entra en un bloque de 20: por arriba, por abajo y por los costados, lo fino es ella
        w = cq.Workplane("XY").box(10, 12, 2, centered=(True, False, True)).union(
            cq.Workplane("XY").box(20, 20, 20, centered=(True, False, True)).translate((0, 12, 0)))
        x, pared = vivas(w.val().wrapped)
        self.assertEqual((len(x), 2.0, 2.0), (len(pared), round(pared.min(), 6), round(pared.max(), 6)))
        # en la ele, sus brazos son de 5
        np.testing.assert_allclose(vivas(self.ele().val().wrapped)[1], 5, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
