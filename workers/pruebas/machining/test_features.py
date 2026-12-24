"""What `features.find` says of solids whose answer is known by construction."""
import math
import unittest

from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from talos_trabajadores.comun.solido import cq
from talos_trabajadores.machining import features as F
from talos_trabajadores.machining import library
from talos_trabajadores.machining import model as M


def box(x, y, z):
    return cq.Workplane("XY").box(x, y, z, centered=False)


def cyl(d, z0, z1, x=0.0, y=0.0):
    return cq.Workplane("XY").workplane(offset=z0).center(x, y).circle(d / 2).extrude(z1 - z0)


def find(w, declared=None, annotations=None) -> M.Features:
    return F.find(w.val().wrapped, declared or {}, annotations or {})


def view(f, up) -> M.DirectionView:
    return next(v for v in f.views if tuple(v.up) == up)


TOP, BOTTOM = (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)


class Holes(unittest.TestCase):
    def one(self, w, **kw) -> M.Hole:
        f = find(w, **kw)
        self.assertEqual(len(f.holes), 1, f.holes)
        return f.holes[0]

    def near(self, a, b, delta=1e-3):
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, delta=delta)

    def test_through(self):
        h = self.one(box(40, 30, 6).cut(cyl(5, -1, 7, 10, 12)))
        self.assertTrue(h.through)
        self.assertEqual((h.bottom, h.stack, h.id), ("open", None, "h1"))
        self.near(h.position, (10, 12, 6))
        self.near(h.axis, (0, 0, 1))
        self.assertAlmostEqual(h.d_mm, 5, places=3)
        self.assertAlmostEqual(h.depth_mm, 6, places=3)

    def test_blind_from_below_points_down(self):
        h = self.one(box(40, 30, 10).cut(cyl(4, 0, 6, 10, 12)))
        self.assertFalse(h.through)
        self.assertEqual(h.bottom, "flat")
        self.near(h.position, (10, 12, 0))
        self.near(h.axis, (0, 0, -1))
        self.assertAlmostEqual(h.depth_mm, 6, places=3)

    def test_drilled_point_is_a_cone_and_not_freeform(self):
        point = cq.Solid.makeCone(0, 2.5, 1.5, pnt=cq.Vector(10, 12, 2.5))
        f = find(box(40, 30, 10).cut(cyl(5, 4, 11, 10, 12)).cut(cq.Workplane(point)))
        self.assertEqual([(h.bottom, round(h.depth_mm, 3)) for h in f.holes], [("cone", 6.0)])
        self.assertEqual(view(f, TOP).freeform_mm2, 0)

    def test_counterbore_is_one_stack(self):
        f = find(box(40, 30, 10).cut(cyl(3.4, -1, 11, 10, 12)).cut(cyl(6.5, 7, 11, 10, 12)))
        big, small = sorted(f.holes, key=lambda h: -h.d_mm)
        self.assertIsNotNone(big.stack)
        self.assertEqual(big.stack, small.stack)
        self.assertEqual((big.through, big.bottom, small.through, small.bottom), (False, "flat", True, "open"))
        self.near(big.position, (10, 12, 10))
        self.near(small.position, (10, 12, 7))

    def test_counterbore_from_below_turns_the_narrow_one_too(self):
        f = find(box(40, 30, 10).cut(cyl(3.4, -1, 11, 10, 12)).cut(cyl(6.5, -1, 3, 10, 12)))
        for h in f.holes:
            self.near(h.axis, (0, 0, -1))

    def test_wall_split_in_two_faces_is_one_hole(self):
        halves = [box(20, 30, 6).translate((x, 0, 0)).cut(cyl(8, -1, 7, 20, 15)) for x in (0, 20)]
        w = halves[0].union(halves[1], clean=False)
        self.assertEqual(len(w.faces("%CYLINDER").vals()), 2)
        self.assertAlmostEqual(self.one(w).d_mm, 8, places=3)

    def test_what_is_round_and_is_not_a_hole(self):
        slot = box(40, 30, 6).cut(cq.Workplane("XY").center(20, 15).slot2D(20, 6).extrude(6))
        self.assertEqual(find(slot).holes, [])
        groove = box(40, 40, 6).cut(cyl(24, 3, 7, 20, 20).cut(cyl(12, 3, 7, 20, 20)))
        self.assertEqual(find(groove).holes, [])
        self.assertEqual(find(cyl(20, 0, 10)).holes, [])

    def test_round_with_a_gap_is_said(self):
        f = find(box(40, 30, 6).cut(cyl(20, -1, 7, 20, 15)).cut(box(2, 20, 6).translate((19, 15, 0))))
        self.assertEqual(f.holes, [])
        self.assertIn("round_with_gap", [w.code for w in f.warnings])

    def test_two_arms_are_two_holes_each_from_its_side(self):
        fork = box(20, 40, 30).cut(box(20, 30, 20).translate((0, 10, 5))).cut(cyl(4, -1, 31, 10, 30))
        f = find(fork)
        self.assertEqual(len(f.holes), 2)
        self.assertEqual({h.stack for h in f.holes}, {None})
        self.assertTrue(all(h.through for h in f.holes))        # the other arm has the same hole: the drill goes through it

    def test_open_but_out_of_reach_from_the_other_side(self):
        fork = box(20, 40, 30).cut(box(20, 30, 20).translate((0, 10, 5))).cut(cyl(4, 20, 31, 10, 30))
        h = self.one(fork)
        self.assertEqual((h.through, h.bottom), (False, "open"))
        self.near(h.axis, (0, 0, 1))
        self.assertIsNotNone(h.note)

    def test_across(self):
        h = self.one(box(40, 30, 20).cut(cq.Workplane("XZ").center(10, 12).circle(2).extrude(-30)))
        self.near(h.axis, (0, 1, 0))
        self.near(h.position, (10, 30, 12))

    def test_crossing_holes(self):
        w = box(40, 30, 20).cut(cyl(8, -1, 21, 20, 15)).cut(cq.Workplane("YZ").center(15, 10).circle(1.5).extrude(40))
        f = find(w)
        self.assertEqual(sorted(round(h.d_mm, 2) for h in f.holes), [3, 3, 8])
        self.assertTrue(all(h.through for h in f.holes))

    def test_slanted_is_said(self):
        tilted = cyl(4, -40, 40).rotate((0, 0, 0), (1, 0, 0), 30).translate((20, 15, 5))
        f = find(box(40, 30, 10).cut(tilted))
        self.assertEqual(len(f.holes), 1)
        self.assertIn("hole_slanted", [w.code for w in f.warnings])

    def test_ids_do_not_depend_on_the_order_of_the_cuts(self):
        spots = [(5, 5), (35, 5), (35, 25), (5, 25)]
        a, b = box(40, 30, 6), box(40, 30, 6)
        for x, y in spots:
            a = a.cut(cyl(3, -1, 7, x, y))
        for x, y in reversed(spots):
            b = b.cut(cyl(3, -1, 7, x, y))
        ids = [{h.id: tuple(round(v, 3) for v in h.position) for h in find(w).holes} for w in (a, b)]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(sorted(ids[0]), ["h1", "h2", "h3", "h4"])


class Nurbs(unittest.TestCase):
    """Some CADs export every face as a NURBS: a round hole is still a round hole."""

    def test_the_same_as_with_planes_and_cylinders(self):
        w = box(40, 30, 10).faces(">Z").workplane(origin=(10, 12, 10)).cskHole(4, 8, 90)
        w = w.faces(">Z").workplane(origin=(28, 12, 10)).cboreHole(4, 8, 3).edges("|Z and >X").fillet(3)
        w = w.cut(box(10, 10, 4).translate((14, 20, 6)).edges("|Z").fillet(2)).translate((3, 2, 1))
        nurbs = cq.Workplane(cq.Shape.cast(BRepBuilderAPI_NurbsConvert(w.val().wrapped, True).Shape()))
        self.assertEqual({f.geomType() for f in nurbs.faces().vals()}, {"BSPLINE"})
        a, b = find(w), find(nurbs)
        self.assertEqual(len(a.holes), 3)
        for x, y in zip(a.holes, b.holes, strict=True):
            self.assertEqual((x.id, x.bottom, x.through, x.stack), (y.id, y.bottom, y.through, y.stack))
            for p, q in zip((x.d_mm, x.depth_mm, *x.position, *x.axis), (y.d_mm, y.depth_mm, *y.position, *y.axis)):
                self.assertAlmostEqual(p, q, places=3)
        self.assertEqual(b.warnings, a.warnings)
        for x, y in zip(a.views, b.views):
            self.assertEqual([s["z"] for s in x.floors], [s["z"] for s in y.floors])
            self.assertEqual(x.chamfers, y.chamfers)
            self.assertEqual(x.min_corner_radius_mm, y.min_corner_radius_mm)
            self.assertAlmostEqual(x.freeform_mm2, y.freeform_mm2, delta=0.5)

    def test_the_walls_of_a_pocket_are_upright(self):
        """The mesh of a NURBS cylinder has slivers that lean: they are not freeform, nor out of reach."""
        f = F.find(BRepBuilderAPI_NurbsConvert(library.make("cover", {})[0], True).Shape())
        self.assertEqual(f.warnings, [])
        self.assertEqual(view(f, TOP).freeform_mm2, 0)
        self.assertEqual(view(f, TOP).min_corner_radius_mm, 4)

    def test_what_is_not_round_is_not_taken_for_a_hole(self):
        w = box(60, 40, 12).cut(cq.Workplane("XY").center(30, 20).ellipse(10.1, 10).extrude(12))
        self.assertEqual(find(w).holes, [])


class Threads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plate = box(40, 30, 6).cut(cyl(2.5, -1, 7, 10, 12)).cut(cyl(22, 3, 7, 25, 15))
        cls.small, cls.big = sorted(find(cls.plate).holes, key=lambda h: h.d_mm)

    def test_suggested_and_never_taken_for_granted(self):
        self.assertEqual((self.small.thread, self.small.suggests), (None, "M3"))
        self.assertIsNone(self.big.suggests)

    def test_declared_by_the_part_from_either_end(self):
        f = find(self.plate, declared={(10.1, 12, 0): {"thread": "M3"}, (25, 15, 6): {"fit": "H7"}})
        small, big = sorted(f.holes, key=lambda h: h.d_mm)
        self.assertEqual((small.thread, small.suggests, big.fit), ("M3", None, "H7"))
        self.assertEqual(f.warnings, [])

    def test_declared_where_there_is_no_hole(self):
        f = find(self.plate, declared={(1, 1, 6): {"thread": "M3"}})
        self.assertIn("declared_not_found", [w.code for w in f.warnings])

    def test_the_person_decides(self):
        declared = {(10, 12, 6): {"thread": "M3"}}
        small, big = self.small.id, self.big.id
        f = find(self.plate, declared, {small: {"plain": True}, big: {"fit": "H7"}})
        by = {h.id: h for h in f.holes}
        self.assertEqual((by[small].thread, by[small].suggests, by[big].fit), (None, None, "H7"))

    def test_annotation_that_makes_no_sense_is_said(self):
        codes = [w.code for w in find(self.plate, {}, {self.big.id: {"thread": "M3"}, "h99": {"fit": "H7"}}).warnings]
        self.assertIn("thread_does_not_fit", codes)
        self.assertIn("annotation_without_hole", codes)


class Views(unittest.TestCase):
    def test_plain_block(self):
        f = find(box(40, 30, 10))
        self.assertEqual([tuple(v.up) for v in f.views],
                         [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)])
        self.assertAlmostEqual(f.volume_mm3, 12000, places=3)
        self.assertAlmostEqual(f.area_mm2, 3800, places=3)
        self.assertAlmostEqual(f.min_wall_mm, 10, places=2)
        v = view(f, TOP)
        self.assertEqual([(s["z"], round(s["area_mm2"], 2)) for s in v.floors], [(10, 1200)])
        self.assertAlmostEqual(v.hidden_mm2, 1200, places=2)                 # the face it lies on
        self.assertEqual((v.freeform_mm2, v.min_corner_radius_mm, v.min_gap_mm, v.chamfers), (0, None, None, []))
        self.assertEqual(view(f, BOTTOM).floors[0]["z"], 0)

    def test_pocket(self):
        w = box(60, 40, 12).cut(cq.Workplane("XY").workplane(offset=5).center(30, 20).rect(30, 16).extrude(7).edges("|Z").fillet(2.5))
        f = find(w)
        v = view(f, TOP)
        self.assertEqual([s["z"] for s in v.floors], [12, 5])
        self.assertAlmostEqual(v.floors[1]["area_mm2"], 480 - (4 - 3.14159) * 2.5 ** 2, delta=0.1)
        self.assertAlmostEqual(v.min_corner_radius_mm, 2.5, places=3)
        self.assertAlmostEqual(v.min_gap_mm, 16, delta=0.02)
        self.assertAlmostEqual(v.hidden_mm2, 2400, delta=0.5)
        self.assertIsNone(view(f, (1.0, 0.0, 0.0)).min_corner_radius_mm)

    def test_square_corner_is_radius_zero(self):
        self.assertEqual(view(find(box(60, 40, 12).cut(box(20, 10, 7).translate((20, 15, 5)))), TOP).min_corner_radius_mm, 0)
        self.assertIsNone(view(find(box(60, 40, 12).union(box(20, 10, 7).translate((20, 15, 12)))), TOP).min_corner_radius_mm)
        step = view(find(box(60, 40, 12).cut(box(20, 10, 12))), TOP)           # an L seen from above has one
        self.assertEqual(step.min_corner_radius_mm, 0)

    def test_corner_of_a_free_curve(self):
        w = box(60, 40, 12).cut(cq.Workplane("XY").center(30, 20).ellipse(20, 10).extrude(12))
        self.assertAlmostEqual(view(find(w), TOP).min_corner_radius_mm, 5, delta=0.1)      # b²/a

    def test_undercut(self):
        table = box(10, 40, 10).union(box(50, 40, 4).translate((-20, 0, 10)))
        f = find(table)
        v = view(f, TOP)
        # its own base, the underside of the table and the four walls of the leg but for the two that reach the edge
        self.assertAlmostEqual(v.hidden_mm2, 400 + 1600 + 800, delta=1)
        self.assertNotIn("unreachable", [w.code for w in f.warnings])

    def test_floor_under_another_is_cut_to_what_is_seen(self):
        c = box(40, 20, 20).cut(box(30, 20, 10).translate((10, 0, 5)))
        self.assertEqual([s["z"] for s in view(find(c), TOP).floors], [20])
        c = c.cut(box(10, 20, 20).translate((30, 0, 10)))                       # the upper arm is now shorter
        v = view(find(c), TOP)
        self.assertEqual([(s["z"], round(s["area_mm2"], 1)) for s in v.floors], [(20, 600), (5, 200)])

    def test_unreachable_says_where(self):
        cave = box(40, 40, 40).cut(box(20, 20, 20).translate((10, 10, 10))).cut(cyl(6, 29, 41, 20, 20))
        f = find(cave)
        w = [x for x in f.warnings if x.code == "unreachable"]
        self.assertEqual(len(w), 1)
        self.assertTrue(all(9.9 <= c <= 30.1 for c in w[0].at))
        area, at = F.hidden_from(cave.val().wrapped, [TOP])
        self.assertGreater(area, 2000)
        self.assertIsNotNone(at)

    def test_hidden_from_a_set_of_directions(self):
        self.assertEqual(F.hidden_from(box(40, 30, 10).val().wrapped, [TOP, BOTTOM]), (0.0, None))

    def test_chamfer(self):
        w = box(40, 30, 10).edges(">Z").chamfer(1)
        f = find(w)
        v = view(f, TOP)
        self.assertEqual(len(v.chamfers), 1)
        c = v.chamfers[0]
        self.assertAlmostEqual(c["width_mm"], 1, places=3)
        self.assertAlmostEqual(c["angle_deg"], 45, places=2)
        self.assertAlmostEqual(c["length_mm"], 136, delta=0.1)
        self.assertGreater(v.freeform_mm2, 0)
        self.assertEqual(view(f, BOTTOM).chamfers, [])

    def test_countersink_is_a_chamfer(self):
        w = box(40, 30, 10).faces(">Z").workplane(origin=(20, 15, 10)).cskHole(4, 8, 90)
        f = find(w)
        self.assertEqual([round(h.d_mm, 3) for h in f.holes], [4])
        self.assertAlmostEqual(view(f, TOP).chamfers[0]["width_mm"], 2, places=2)

    def test_dome_is_freeform(self):
        w = box(40, 40, 10).union(cq.Workplane("XY").sphere(10).translate((20, 20, 10)))
        self.assertAlmostEqual(view(find(w), TOP).freeform_mm2, 2 * 3.14159 * 100, delta=4)

    def test_the_top_of_a_lying_cylinder_is_not_a_floor(self):
        w = cq.Workplane("XZ").circle(10).extrude(-30)
        v = view(find(w), TOP)
        self.assertEqual(v.floors, [])
        self.assertAlmostEqual(v.freeform_mm2, 3.14159 * 10 * 30, delta=70)            # but for the facets that stand upright

    def test_thin_wall(self):
        w = box(60, 40, 12).cut(box(20, 39, 10).translate((1.2, 0.5, 2)))
        self.assertAlmostEqual(find(w).min_wall_mm, 0.5, delta=0.01)


class Curves(unittest.TestCase):
    """The mesh of these is finer in one place than in another: nothing comes out as thin as the difference."""

    def test_walls_of_free_curves(self):
        w = cq.Workplane("XY").moveTo(0, 0).spline([(10, 8), (25, -4), (40, 6)]).lineTo(40, 30).lineTo(0, 30).close().extrude(8)
        f = find(w)
        self.assertGreater(f.min_wall_mm, 7.9)
        self.assertIsNone(view(f, TOP).min_gap_mm)
        cone = find(cq.Workplane(cq.Solid.makeCone(10, 5, 20)))
        self.assertGreater(cone.min_wall_mm, 9)

    def test_a_pocket_with_a_curved_outline_has_upright_walls(self):
        """The triangles of a free curve lean up to 0.001: some of the wall was said to be out of reach, and some, to be a slope."""
        curve = [(12, 0), (8, 8), (-2, 9), (-10, 5), (-9, -6), (2, -8)]
        for name, tool, least in (("ellipse", cq.Workplane("XY").ellipse(9, 7), 49 / 9),
                                  ("spline", cq.Workplane("XY").spline(curve, periodic=True).close(), None)):
            part = cq.Workplane("XY").box(60, 50, 10).cut(tool.extrude(10))
            nurbs = cq.Workplane(cq.Shape.cast(BRepBuilderAPI_NurbsConvert(part.val().wrapped).Shape()))
            for how, w in (("as drawn", part), ("nurbs", nurbs)):
                with self.subTest(name=name, how=how):
                    f = find(w)
                    self.assertNotIn("unreachable", [x.code for x in f.warnings])
                    self.assertEqual([v.freeform_mm2 for v in f.views], [0.0] * 6)
                    if least:
                        self.assertAlmostEqual(view(f, TOP).min_corner_radius_mm, least, places=2)

    def test_a_curved_wall_that_does_lean_is_still_a_slope_or_out_of_reach(self):
        """Half a degree is enough: only what is upright to the last decimal is taken for a wall."""
        def pocket(lean, deep):
            return cq.Workplane("XY").box(60, 50, 10).cut(cq.Workplane("XY").ellipse(9, 7).extrude(deep, taper=lean))
        area = 2 * math.pi * math.sqrt((9 ** 2 + 7 ** 2) / 2) * 5
        opens = find(pocket(-0.5, 10))                                          # wider upwards
        self.assertAlmostEqual(view(opens, TOP).freeform_mm2, area, delta=0.03 * area)
        closes = find(pocket(0.5, 10))                                          # and narrower
        self.assertIn("unreachable", [w.code for w in closes.warnings])
        self.assertAlmostEqual(F.hidden_from(pocket(0.5, 10).val().wrapped, F.UPS)[0], area, delta=0.03 * area)

    def test_a_tilted_block_has_no_chamfers(self):
        f = find(box(40, 30, 10).rotate((0, 0, 0), (1, 2, 3), 37))
        self.assertEqual([v.chamfers for v in f.views], [[]] * 6)


if __name__ == "__main__":
    unittest.main()
