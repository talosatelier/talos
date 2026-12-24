"""Filtros geométricos del análisis, sin G-code: qué es un hueco fino del CAD y cuánto tarda paredes en un contorno de
muchos lados."""

from __future__ import annotations

import math
import time
import unittest

import numpy as np
import shapely
from shapely.geometry import Point, Polygon, box

from talos_trabajadores.gcode_fino import huecos as HC
from talos_trabajadores.gcode_fino import paredes as PA
from talos_trabajadores.gcode_fino.capa import _E
from talos_trabajadores.gcode_fino.umbrales import umbrales

from . import _comun as C


def fraccion_detectada(S, hueco) -> float:
    cs = HC.huecos_cad(S, 0.4)
    return sum(c.intersection(hueco.buffer(0.01)).area for c in cs) / hueco.area


class FiltroDeHuecos(unittest.TestCase):
    """Criterio: paredes del CAD a ≤ 30° de enfrentadas, o a ≤ 55° con la punta abierta ≥ 2 × resolution."""

    def test_toda_ranura_de_menos_de_0_4_sale_salvo_si_es_mas_somera_que_el_menisco_del_cierre(self):
        for w in (0.1, 0.2, 0.3, 0.38):
            for d in (0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 1.0):
                with self.subTest(ancho=w, fondo=d):
                    h = box(5 - w / 2, 0, 5 + w / 2, d)
                    f = fraccion_detectada(box(0, 0, 10, 5).difference(h), h)
                    # el cierre (radio 0,2) deja en la boca un menisco de hondo 0,2 − √(0,04 − w²/4): una ranura más
                    # somera solo se cierra en los dos rincones del fondo, que se quitan (límite del cierre)
                    if d > 0.2 - math.sqrt(0.04 - w * w / 4):
                        self.assertGreater(f, 0.25)
                    else:
                        self.assertEqual(f, 0)

    def test_toda_rendija_pasante_en_pared_fina_sale(self):
        for g in (0.1, 0.15, 0.2, 0.3):
            for t in (0.3, 0.5, 0.8, 1.2, 2.0):
                with self.subTest(rendija=g, pared=t):
                    h = box(5 - g / 2, 0, 5 + g / 2, t)
                    self.assertGreater(fraccion_detectada(box(0, 0, 10, t).difference(h), h), 0.5)

    def test_una_cuna_con_la_punta_abierta_sale(self):
        for L in (0.5, 1.0, 2.0, 10.0):
            with self.subTest(largo=L):
                S = box(-1, -2, L + 1, 0).union(Polygon([(0, 0.05), (L, 0.6), (L, 3), (0, 3)])).union(box(-1, -2, 0, 3))
                x4 = L * 0.35 / 0.55
                self.assertGreater(fraccion_detectada(S, Polygon([(0, 0), (x4, 0), (x4, 0.4), (0, 0.05)])), 0.5)

    def test_un_rincon_cerrado_de_45_a_150_grados_no_es_hueco_y_una_muesca_en_v_de_28_o_menos_si(self):
        def rincon(ang):
            a = math.radians(ang)
            return box(-5, -5, 15, 15).difference(Polygon([(0, 0), (30, 0), (30 * math.cos(a), 30 * math.sin(a))]))
        for ang in (45, 50, 60, 90, 120, 150):
            with self.subTest(rincon=ang):
                self.assertEqual(HC.huecos_cad(rincon(ang), 0.4), [])
        for ang in (10, 20, 28):
            with self.subTest(muesca=ang):
                cs = HC.huecos_cad(rincon(ang), 0.4)
                self.assertEqual(len(cs), 1)
                self.assertLess(cs[0].distance(Point(0, 0)), 1e-3)

    def test_un_bloque_macizo_no_tiene_huecos_y_un_agujero_de_0_3_si(self):
        self.assertEqual(HC.huecos_cad(box(0, 0, 20, 20), 0.4), [])
        agujero = Point(5, 5).buffer(0.15, quad_segs=16)
        self.assertGreater(fraccion_detectada(box(0, 0, 10, 10).difference(agujero), agujero), 0.95)


class ContornoDeMuchosLados(unittest.TestCase):
    def test_paredes_en_una_capa_de_un_disco_de_65536_lados_tarda_poco(self):
        """Paredes simplifica el contorno a resolution/2 antes del eje medio (antes, ~11 s por capa)."""
        t = np.linspace(0, 2 * np.pi, 65536, endpoint=False)
        S = shapely.Polygon(np.c_[8 + 8 * np.cos(t), 8 + 8 * np.sin(t)]).difference(box(7.95, 4, 8.05, 7))
        g = C.gcode([[]])
        from talos_trabajadores.gcode_fino.lectura import cabecera
        u, _ = umbrales(cabecera(g), {})
        _E.clear()
        _E.update(thresholds=u, segments={}, cache_capa={}, n_current=1, discards={"gaps": 0, "walls": 0},
                  gap_discards=[], layers={1: {"n": 1, "z": 0.2, "h": 0.2, "zmid": 0.1}})
        t0 = time.time()
        hs = PA.comprobar_paredes(_E["layers"][1], {"name": "disco", "part_3mf": "disco", "T_inv": np.eye(4)}, S)
        self.assertLess(time.time() - t0, 5)
        self.assertIsInstance(hs, list)
        _E.clear()



class PartesEnElAire(unittest.TestCase):
    """C7-R hallazgo 10: una parte entera en el aire, sostenida solo por soporte, se lamina sin aviso con soporte."""

    @staticmethod
    def _pieza(nombre, *cajas):
        import trimesh
        return {"name": nombre, "mesh": trimesh.util.concatenate(
            [trimesh.creation.box(bounds=[[a, b, c], [d, e, f]]) for a, b, c, d, e, f in cajas])}

    def test_una_parte_que_no_toca_la_cama_ni_otra_parte_esta_en_el_aire(self):
        from talos_trabajadores.gcode_fino.mallas import partes_en_el_aire
        out = partes_en_el_aire([self._pieza("bloque", (0, 0, 0, 10, 10, 5)), self._pieza("plate", (15, 0, 3, 25, 10, 4))])
        self.assertEqual(out, [{"component_part": "plate", "z_min": 3.0}])

    def test_un_voladizo_de_un_solo_cuerpo_o_una_parte_apoyada_en_otra_no(self):
        from talos_trabajadores.gcode_fino.mallas import partes_en_el_aire
        ele = self._pieza("voladizo", (0, 0, 0, 5, 10, 6), (0, 0, 5, 15, 10, 6))      # columna y techo que se tocan
        encima = self._pieza("above", (0, 0, 6, 15, 10, 7))
        self.assertEqual(partes_en_el_aire([ele, encima]), [])
        # una mesa: la columna toca el tablero en medio de su cara de abajo (ningún vértice del tablero toca la columna;
        # medido con Bambu real: salía «en el aire»); y un pasador metido 2 mm dentro de un bloque
        mesa = self._pieza("mesa", (10, 10, 0, 20, 20, 5.1), (0, 0, 5.1, 30, 30, 10))
        pasador = self._pieza("pasador", (2, 2, 3, 4, 4, 8))
        self.assertEqual(partes_en_el_aire([mesa, self._pieza("bloque", (0, 0, 0, 10, 10, 5)), pasador]), [])
        # dos cuerpos en la misma parte: el que flota se ve igual
        self.assertEqual(partes_en_el_aire([self._pieza("dos", (0, 0, 0, 5, 5, 2), (10, 0, 1, 15, 5, 2))]),
                         [{"component_part": "dos", "z_min": 1.0}])

if __name__ == "__main__":
    unittest.main()
