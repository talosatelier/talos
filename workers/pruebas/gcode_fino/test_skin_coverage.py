"""How much of a face the beads of its layer cover (`tapas._cubierta`): the area under each bead with its width, also when its
axis runs outside the face; and that only the beads that go inside count as infill. First with beads placed by hand; then in the
whole analysis, on a part with a narrow step and on a cube that is empty inside."""

from __future__ import annotations

import unittest

import numpy as np
from shapely.geometry import MultiPolygon, Polygon, box

from talos_trabajadores.gcode_fino import analizar
from talos_trabajadores.gcode_fino import tapas as TA
from talos_trabajadores.gcode_fino.capa import _E

from . import _comun as C

WIDTH, PITCH = 0.42, 0.40     # mm: beads that overlap a little, as in a solid layer
LENGTH = 10.0                 # mm: of the faces


def beads(ys, width: float = WIDTH, kind: str = "Top surface") -> list:
    """Straight beads along x, longer than the face, with their axis at each y. → [(x0, y0, x1, y1, width, kind)]"""
    return [(-5.0, float(y), LENGTH + 5.0, float(y), width, kind) for y in ys]


def solid(shift: float) -> list:
    """A layer full of beads, moved `shift` in y."""
    return beads(np.arange(-15, 45) * PITCH + shift)


def strip(width: float):
    return box(0, 0, LENGTH, width)


class Coverage(unittest.TestCase):
    def setUp(self):
        before = dict(_E)
        self.addCleanup(lambda: (_E.clear(), _E.update(before)))

    def covered(self, region, layer: list, only: set | None = None, **options) -> float:
        T = np.array([b[:5] for b in layer], float).reshape(-1, 5)
        kinds = np.array([b[5] for b in layer], object)
        _E.clear()
        _E.update(segments={1: (T, kinds, None)}, cache_capa={})
        return TA._cubierta(1, region, only, **options)

    def test_a_face_under_a_solid_layer_is_all_covered_whatever_its_width_and_wherever_the_axes_fall(self):
        for width in (0.1, 0.3, 0.5, 0.6, 0.8, 1.0, 10.0):
            for shift in np.arange(0, PITCH, 0.05):
                with self.subTest(width=width, shift=round(float(shift), 2)):
                    self.assertAlmostEqual(self.covered(strip(width), solid(shift)), 1.0, places=6)

    def test_a_face_between_two_axes_is_covered_by_the_two(self):
        layer = beads((-0.05, 0.35))
        self.assertAlmostEqual(self.covered(strip(0.3), layer), 1.0, places=6)

    def test_the_widest_bead_of_the_layer_counts_even_if_the_others_are_narrow(self):
        # its axis is at 0.5 mm of the face, more than half the width of any other
        layer = beads((-0.5,), width=1.6) + beads((5.0, 5.4), width=0.3)
        self.assertAlmostEqual(self.covered(strip(0.3), layer), 1.0, places=6)

    def test_each_bead_covers_with_its_own_width_not_with_that_of_the_widest(self):
        # the narrow one reaches 0.05 mm into the face; the wide one is far away
        layer = beads((-0.1,), width=0.3) + beads((8.0,), width=1.6)
        self.assertAlmostEqual(self.covered(strip(0.5), layer), 0.05 / 0.5, places=6)

    def test_a_face_with_no_bead_over_it_is_not_covered(self):
        self.assertEqual(self.covered(strip(0.5), []), 0.0)
        self.assertEqual(self.covered(strip(0.5), beads((-3.0, 4.0))), 0.0)
        # they pass next to it and do not reach it
        self.assertEqual(self.covered(strip(0.5), beads((-0.22, 0.72))), 0.0)

    def test_a_face_covered_in_part_gives_the_part_and_stays_below_the_minimum(self):
        for ys, part in (((0.0,), 0.21 / 0.6), ((-0.1,), 0.11 / 0.6), ((-0.1, 0.7), 0.22 / 0.6), ((-0.01, 0.61), 0.40 / 0.6)):
            with self.subTest(axes=ys):
                covered = self.covered(strip(0.6), beads(ys))
                self.assertAlmostEqual(covered, part, places=6)
                self.assertLess(covered, TA.TAPA_CUBIERTA_MIN)

    def test_what_is_not_of_the_part_or_not_of_the_kind_asked_for_does_not_cover(self):
        self.assertEqual(self.covered(strip(0.3), beads((-0.05, 0.35), kind="Support")), 0.0)
        layer = beads((-0.05,), kind="Sparse infill") + beads((0.35,), kind="Inner wall")
        self.assertAlmostEqual(self.covered(strip(0.3), layer, TA.RALO), 0.16 / 0.3, places=6)

    def test_in_a_region_of_several_pieces_each_one_counts(self):
        region = MultiPolygon([strip(0.3), box(0, 5, LENGTH, 5.3)])
        self.assertAlmostEqual(self.covered(region, beads((-0.05, 0.35))), 0.5, places=6)

    def test_with_axis_inside_the_beads_that_only_overlap_the_edge_do_not_count(self):
        edges = beads((-0.05, 5.05), kind="Inner wall")
        self.assertEqual(self.covered(strip(5.0), edges, axis_inside=True), 0.0)
        self.assertAlmostEqual(self.covered(strip(5.0), edges), 2 * 0.16 / 5, places=6)
        self.assertAlmostEqual(self.covered(strip(5.0), edges + beads((2.5,), kind="Sparse infill"), axis_inside=True),
                               0.42 / 5, places=6)


LAYERS, STEP_LAYER = 6, 3
STEP = 1.22                   # mm: up to here in y, the part ends at the step layer; from here on it goes up
# With a wall of 0.42 and half a nozzle, the face that is looked at goes from 0.62 to 1.22 of the step: 0.6 mm
TOP = (0.51, 0.93, 1.35)      # mm: axes that cover it all with 0.42 mm beads; only the one in the middle is inside


@C.requiere_corte
class NarrowStep(C.ConCarpeta):
    def skins(self, axes: tuple) -> dict:
        """The part of 10 × 10 with a step along one side; at the step layer, a bead at each of `axes` over the step."""
        lower, upper = 0.2 * STEP_LAYER, 0.2 * (LAYERS - STEP_LAYER)

        def part(x, y):
            side = Polygon([(0, 0), (0, 10), (lower + upper, 10), (lower + upper, STEP), (lower, STEP), (lower, 0)])
            v, f = C._malla.extruir(side, 10.0)      # (z, y) by x: the axes are turned to (x, y, z)
            return np.stack([v[:, 2] + x, v[:, 1] + y, v[:, 0]], axis=1), np.asarray(f)[:, ::-1]

        def lines(n):
            if n > STEP_LAYER:
                return C.loop(100, 100 + STEP, 110, 110) + C.macizo(100, 100 + STEP, 110, 110, C.tipo_macizo(n, LAYERS))
            if n < STEP_LAYER:
                return C.loop(100, 100, 110, 110) + C.macizo(100, 100, 110, 110, C.tipo_macizo(n, LAYERS))
            out = C.loop(100, 100, 110, 110) + C.macizo(100, 101.14, 110, 110)
            out += ["; FEATURE: Top surface", "; LINE_WIDTH: 0.42"]
            for y in axes:
                out += [f"G1 X100.42 Y{100 + y:.3f} F30000", f"G1 X109.58 Y{100 + y:.3f} E0.3"]
            return out

        f = C.tmf(self.t / "step.3mf", [{"parts": [("step", part(100, 100))]}],
                  C.gcode([lines(n) for n in range(1, LAYERS + 1)]))
        s = C.stl(self.t / "step.stl", part(0, 0))
        r = analizar(f, [s], base=self.t)
        self.assertNotEqual(r["code"], 2, r["message"])
        self.assertTrue(r["skins"]["checked"], r["skins"])
        return r["skins"]

    def step_faces(self, axes: tuple) -> list:
        return [c for c in self.skins(axes)["faces_without_skin"] if c["layer"] == STEP_LAYER]

    def test_a_step_covered_by_beads_whose_axis_is_outside_it_has_its_skin(self):
        t = self.skins(TOP)
        self.assertEqual(t["faces_checked"], 3)                 # below, the step and above
        self.assertEqual(t["faces_without_skin"], [])

    def test_a_step_with_no_bead_over_it_does_not(self):
        [c] = self.step_faces(())
        self.assertEqual((c["side"], c["covered"]), ("top", 0.0))

    def test_a_step_covered_in_part_does_not_either(self):
        for axes, part in ((TOP[:1], 0.10 / 0.6), (TOP[1:2], 0.42 / 0.6), (TOP[::2], 0.18 / 0.6)):
            with self.subTest(axes=axes):
                [c] = self.step_faces(axes)
                self.assertAlmostEqual(c["covered"], part, delta=0.02)


@C.requiere_corte
class EmptyInside(C.ConCarpeta):
    def skins(self, inside) -> dict:
        """The cube of 10 × 10 × 1.2 with its skins; between them, a wall 0.3 mm too far in and whatever `inside(n)` gives."""
        def lines(n):
            if n in (1, LAYERS):
                return C.loop(100, 100, 110, 110) + C.macizo(100, 100, 110, 110, C.tipo_macizo(n, LAYERS))
            return C.loop(100.3, 100.3, 109.7, 109.7) + inside(n)

        f, s = self.cubo(LAYERS, lines)
        t = analizar(f, [s], base=self.t)["skins"]
        self.assertTrue(t["checked"], t)
        self.assertEqual(t["layers_with_interior"], LAYERS)
        return t

    def test_the_walls_that_overlap_the_edge_of_the_interior_do_not_fill_it(self):
        # they cover more of it (about 4 %) than the minimum of infill, as the walls of a sphere do
        t = self.skins(lambda n: [])
        self.assertEqual([c["layer"] for c in t["empty_layers"]], list(range(2, LAYERS)))
        self.assertEqual(t["faces_without_skin"], [])

    def test_infill_that_crosses_it_does(self):
        line = ["; FEATURE: Sparse infill", "; LINE_WIDTH: 0.42"]
        for x in (102, 104, 106, 108):
            line += [f"G1 X{x} Y100.72 F30000", f"G1 X{x} Y109.28 E0.3"]
        self.assertEqual(self.skins(lambda n: line)["empty_layers"], [])


if __name__ == "__main__":
    unittest.main()
