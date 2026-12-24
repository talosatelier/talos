"""La cobertura que la puerta usa en sus vistas y en covered_sliver, medida por gcode_fino sobre formas construidas
(verdad conocida por construcción): ventana cubierta 1, sin extruir 0 y mitad; banda de contorno; y la cobertura del
rasgo solo cuenta cordones de pieza de su propia parte."""

from __future__ import annotations

import unittest

from . import _comun as C

TOL_COB = 0.01            # fracción: polígonos de los cordones (quad_segs) frente a la forma construida
TOL_MM = 0.01             # mm: grosor de lo que falta (círculo inscrito) frente al construido


@C.requiere_corte
class Cobertura(unittest.TestCase):
    def test_pared_cubierta_da_1_sin_extruir_0_y_con_un_cordon_la_mitad(self):
        import numpy as np
        from shapely.geometry import box
        from talos_trabajadores.gcode_fino.detalle import cobertura_ventana
        pared = box(0, 0, 1, 4)
        dos = np.array([[0.25, -1, 0.25, 5, 0.5], [0.75, -1, 0.75, 5, 0.5]])
        c = cobertura_ventana(pared, dos, 0.5, 2.0, 1.0)
        self.assertLess(abs(c["covered"] - 1), TOL_COB)
        self.assertLess(c["missing_mm2"], 1e-3)
        self.assertLess(c["missing_thickness_mm"], TOL_MM)
        self.assertEqual((round(c["cad_mm2"], 6), c["window_mm"]), (2.0, 1.0))
        c = cobertura_ventana(box(0.4, 0, 0.6, 4), np.empty((0, 5)), 0.5, 2.0, 1.0)
        self.assertEqual(c["covered"], 0)
        self.assertAlmostEqual(c["missing_mm2"], 0.4, delta=1e-3)
        self.assertAlmostEqual(c["missing_thickness_mm"], 0.2, delta=TOL_MM)
        c = cobertura_ventana(pared, dos[:1], 0.5, 2.0, 1.0)
        self.assertAlmostEqual(c["covered"], 0.5, delta=TOL_COB)
        self.assertAlmostEqual(c["missing_thickness_mm"], 0.5, delta=TOL_MM)
        self.assertAlmostEqual(c["missing_mm2"], 1.0, delta=0.01)
        # banda de contorno: borde cubierto e interior vacío (relleno poco denso) → sin banda cuenta el interior
        bloque, borde = box(0, 0, 4, 4), np.array([[0.25, -1, 0.25, 5, 0.5]])
        sin = cobertura_ventana(bloque, borde, 0.5, 2.0, 1.0)
        con = cobertura_ventana(bloque, borde, 0.5, 2.0, 1.0, banda=0.42)
        self.assertAlmostEqual(sin["covered"], 0.5 / 1.5, delta=TOL_COB)
        self.assertAlmostEqual(con["covered"], 1, delta=TOL_COB)
        self.assertAlmostEqual(con["cad_mm2"], 0.42 * 2, delta=1e-3)
        self.assertEqual(con["band_mm"], 0.42)

    def test_la_cobertura_del_rasgo_solo_cuenta_cordones_de_pieza_de_su_propia_parte(self):
        """Aleta de 0,09 × 0,3 en el lado de un bloque y un cordón de 0,3 encima: si es soporte, borde, falda o de otra
        parte no la cubre (0); si es pared de la misma parte, sí (≈ 1)."""
        import numpy as np
        import shapely
        from shapely.geometry import box
        from talos_trabajadores.gcode_fino.capa import _E
        from talos_trabajadores.gcode_fino.detalle import _con_cobertura
        S = shapely.union_all([box(0, 0, 6, 3), box(2.955, 2.99, 3.045, 3.3)])
        pared = [0.21, 2.79, 5.79, 2.79, 0.42]
        encima = [3.0, 2.9, 3.0, 3.45, 0.3]
        viejo = dict(_E)
        try:
            for tipo, etiqueta, esperado in (("Support", "1", 0.0), ("Brim", "1", 0.0), ("Skirt", "1", 0.0),
                                             ("Outer wall", "2", 0.0), ("Outer wall", "1", 1.0)):
                with self.subTest(tipo=tipo, etiqueta=etiqueta):
                    _E.clear()
                    _E.update(n_current=7, cache_capa={}, coverage_window=1.0,
                              thresholds={"outline_band": {"value": 0.42}, "detail_tolerance": {"value": 0.1}},
                              segments={7: (np.array([pared, encima]), np.array(["Outer wall", tipo], object),
                                          np.array(["1", etiqueta], object))})
                    h = {"rule": "walls", "bed_xy_point": [3.0, 3.15], "detail": {"shape": "feature", "cad_thickness_mm": 0.09}}
                    _con_cobertura([h], {"name": "bloque", "label": "1"}, S)
                    c = h["feature_coverage"]
                    self.assertAlmostEqual(c["covered"], esperado, delta=TOL_COB)
                    self.assertAlmostEqual(c["feature_mm2"], 0.09 * 0.31, delta=0.004)
        finally:
            _E.clear()
            _E.update(viejo)
