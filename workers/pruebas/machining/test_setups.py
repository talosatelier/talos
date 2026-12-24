"""setups.py: that every face can be reached, that the block and the part are where the matrix says, and that what holds is not cut."""
import functools
import math
import sys
import unittest
from pathlib import Path

import manifold3d
import numpy as np

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.machining import features, library
from talos_trabajadores.machining import setups as S
from talos_trabajadores.machining.library.catalog import PARTS
from talos_trabajadores.machining.model import DirectionView, Features, Hole, Machine, Stock, Tool
from talos_trabajadores.machining.toolpath.ground import FIXTURE_GAP

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from test_parts import _rodilla  # noqa: E402

ROUTER = Machine("grbl", travel_mm=(800, 800, 120), feed_max_mm_min=4000, plunge_max_mm_min=3000)
UPS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


@functools.lru_cache(maxsize=None)
def catalogue(part: str) -> tuple:
    shape, declared = library.make(part, {})
    return features.find(shape, declared, {}), shape


@functools.lru_cache(maxsize=None)
def knee(part: str) -> tuple:
    """A part of the knee of the repository, which was drawn to be printed: `muslo`, an L with a high wall, or `tibia`, a fork."""
    shape = _rodilla.a_su_sistema(getattr(_rodilla, part)(), getattr(_rodilla, "COLOCACION_" + part.upper())).wrapped
    return features.find(shape, {}, {}), shape


def box_part(size=(60, 40, 10), holes=(), floors=None) -> Features:
    """A plain block with its lower corner at the origin. `floors`: {direction: [heights besides the face]}."""
    views = []
    for up in UPS:
        k = next(i for i in range(3) if up[i])
        top = size[k] if up[k] > 0 else 0
        area = math.prod(size) / size[k]
        lower = [{"z": z, "area_mm2": area / 4} for z in (floors or {}).get(up, [])]
        views.append(DirectionView(up, [{"z": top, "area_mm2": area - sum(f["area_mm2"] for f in lower)}, *lower], area, 0.0, None, None))
    return Features((0, 0, 0), size, math.prod(size), 0.0, list(holes), views)


def at(setup, p) -> np.ndarray:
    return (np.array(setup.matrix) @ [*p, 1.0])[:3]


def said(texts) -> str:
    return " ".join(t.en for t in texts)


@functools.lru_cache(maxsize=None)
def drawn(name: str) -> tuple:
    """The parts of the second review of the machining, by name."""
    import cadquery as cq

    def box(x, y, z, at=(0, 0, 0)):
        return cq.Workplane("XY").box(x, y, z, centered=(True, True, False)).translate(at)

    def profile(points, deep):
        return cq.Workplane("XZ").polyline(points).close().extrude(deep)

    def drilled(at, way, d=2.5, deep=8):
        """A blind hole with the point the drill leaves."""
        plane = cq.Workplane(cq.Plane(at, normal=way))
        tip = plane.workplane(offset=deep).circle(d / 2).workplane(offset=d / 2 / 1.664).circle(0.01).loft()
        return plane.circle(d / 2).extrude(deep).union(tip)

    def flats(wide):
        return cq.Workplane("XY").circle(20).extrude(24).intersect(box(60, 2 * math.sqrt(400 - wide ** 2 / 4), 24))

    def tee(wall=2.5, deep=30):
        return box(60, 30, 3).union(box(wall, deep, 26))

    def channel(leg, high):
        return box(40, 30, 3).union(box(leg, 30, high + 3, (leg / 2 - 20, 0, 0))).union(box(leg, 30, high + 3, (20 - leg / 2, 0, 0)))

    def step(half):
        return profile([(-half, 0), (half, 0), (half, 8), (15, 8), (15, 38), (-15, 38), (-15, 8), (-half, 8)], 12).cut(
            drilled((0, -6, 38), (0, 0, -1)))
    make = {
        "pinwheel": lambda: box(15, 15, 20, (-12.5, -12.5, 0)).union(box(15, 15, 20, (12.5, 12.5, 0))).union(box(24, 24, 20)),
        "flats 2.2": lambda: flats(2.2), "flats 6": lambda: flats(6), "flats 10.2": lambda: flats(10.2),
        "tee": lambda: tee(3, 24),
        "tee, bosses": lambda: tee(3, 24).union(cq.Workplane("XY").pushPoints([(20, 0), (-20, 0)]).circle(3).extrude(8)),
        "tee, corners 1.5": lambda: tee(3).edges("|Y").edges(cq.selectors.BoxSelector((-2, -20, 2.5), (2, 20, 3.5))).fillet(1.5),
        "tee, corners 4": lambda: tee(3).edges("|Y").edges(cq.selectors.BoxSelector((-2, -20, 2.5), (2, 20, 3.5))).fillet(4),
        "tee with ribs": lambda: tee().union(box(12, 3, 26, (0, 13.5, 0))).union(box(12, 3, 26, (0, -13.5, 0))),
        "tapered tee": lambda: box(60, 30, 3).union(cq.Workplane("XZ").polyline([(-5, 3), (5, 3), (2, 26), (-2, 26)]).close()
                                                    .extrude(15, both=True)),
        "legs 2 × 15": lambda: channel(2, 15), "legs 1.5 × 11": lambda: channel(1.5, 11), "legs 6 × 18": lambda: channel(6, 18),
        "1 mm plate": lambda: box(40, 30, 1), "4 mm plate": lambda: box(40, 30, 4),
        "sloped": lambda: profile([(0, 0), (50, 0), (50, 8), (0, 16)], 30),
        "round top": lambda: cq.Workplane("XZ").moveTo(-20, 0).lineTo(20, 0).lineTo(20, 8).threePointArc((0, 16), (-20, 8)).close()
        .extrude(30),
        "saddle": lambda: cq.Workplane("XZ").moveTo(-33, 0).lineTo(33, 0).lineTo(33, 9).threePointArc((0, 17), (-33, 9)).close().extrude(46),
        "low saddle": lambda: cq.Workplane("XZ").moveTo(-33, 0).lineTo(33, 0).lineTo(33, 6).threePointArc((0, 22), (-33, 6)).close()
        .extrude(46),
        "bowl": lambda: box(50, 50, 16).cut(cq.Workplane("XY").sphere(17.5).translate((0, 0, 23.5))),
        "tapered block": lambda: cq.Workplane("XY").rect(50, 40).workplane(offset=16).rect(48, 38).loft(),
        "wide step": lambda: step(40), "narrow step": lambda: step(23),
        "round ends": lambda: cq.Workplane("XY").slot2D(80, 24).extrude(10).faces(">Z").workplane().pushPoints(
            [(-28, 0), (28, 0)]).hole(8).cut(drilled((0, -12, 5), (0, 1, 0))),
        "one round end": lambda: cq.Workplane("XY").slot2D(80, 24).extrude(10).faces(">Z").workplane().pushPoints(
            [(28, 0)]).hole(8).cut(box(40, 40, 10, (-35, 0, 0))).cut(drilled((0, -12, 5), (0, 1, 0))),
        "three sides": lambda: box(50, 30, 20).cut(drilled((10, -15, 10), (0, 1, 0))).cut(drilled((-10, 15, 10), (0, -1, 0))).cut(
            drilled((25, 0, 10), (-1, 0, 0))),
        "holes across": lambda: box(50, 30, 16).cut(cq.Workplane("XZ").pushPoints([(0, 8), (-16, 8), (16, 8)]).circle(1.7).extrude(
            30, both=True)),
        "pocket in a side": lambda: box(60, 40, 20).cut(box(20, 6, 8, (0, -20, 6))),
        "slot along a side": lambda: box(60, 40, 20).cut(box(80, 6, 6, (0, -20, 7))),
        "bar 5 × 5 × 8": lambda: box(5, 5, 8), "bar 5.5 × 5.5 × 6": lambda: box(5.5, 5.5, 6), "bar 4 × 4 × 4": lambda: box(4, 4, 4),
        "hexagon 8": lambda: cq.Workplane("XY").polygon(6, 8 / math.cos(math.pi / 6)).extrude(10),
        "small flats": lambda: cq.Workplane("XY").circle(4).extrude(6).intersect(box(9, 2 * math.sqrt(15), 6)),
        **{f"round {d} × {h}": lambda d=d, h=h: cq.Workplane("XY").circle(d / 2).extrude(h).rotate((0, 0, 0), (1, 0, 0), 90)
           for d, h in ((14, 13), (14, 15), (20, 21), (12, 20), (12, 40))},
        "holes in a sheet": lambda: box(60, 40, 6).faces(">Z").workplane().rect(40, 20, forConstruction=True).vertices().hole(3.4)}
    shape = make[name]().val().wrapped
    return features.find(shape, {}, {}), shape


def ball(d: float) -> Tool:
    return Tool(f"ball-{d}", 1, "ball", d, 2, 2 * d, d, 4 * d)


def held(name: str, holding="vise", material=None) -> list:
    f, shape = drawn(name)
    return S.choose(f, Stock(), ROUTER, holding, shape, material)


class Frames(unittest.TestCase):
    def check(self, f, setups, size=None):
        lo, hi = S.block(setups)
        self.assertTrue(np.all(lo <= np.array(f.box_min) + 1e-6) and np.all(hi >= np.array(f.box_max) - 1e-6), (lo, hi))
        for s in setups:
            m = np.array(s.matrix)
            self.assertAlmostEqual(np.linalg.det(m[:3, :3]), 1.0)
            self.assertTrue(np.allclose(m[:3, :3] @ m[:3, :3].T, np.eye(3)))
            self.assertTrue(np.allclose(m[:3, :3] @ s.up, (0, 0, 1)))
            corners = np.array([at(s, p) for p in (f.box_min, f.box_max)])
            low, high = corners.min(axis=0), corners.max(axis=0)
            self.assertTrue(np.all(low[:2] >= -1e-6) and np.all(high[:2] <= np.array(s.stock_mm[:2]) + 1e-6), (low, high, s.stock_mm))
            self.assertTrue(high[2] <= 1e-6 and low[2] >= -s.stock_mm[2] - 1e-6, (low, high, s.stock_mm))
        first = setups[0]
        self.assertTrue(np.allclose(sorted(hi - lo), sorted(first.stock_mm)))

    def test_a_block_in_the_vise_is_done_from_two_sides(self):
        f = box_part()
        setups = S.choose(f, Stock(), ROUTER, "vise")
        self.assertEqual(len(setups), 2)
        self.assertTrue(np.allclose(setups[0].up, -np.array(setups[1].up)))
        self.check(f, setups)

    def test_what_the_person_puts_by_hand_is_respected(self):
        f = box_part()
        setups = S.choose(f, Stock(auto=False, size_mm=(70, 50, 30)), ROUTER, "vise")
        lo, hi = S.block(setups)
        self.assertTrue(np.allclose(lo, (-5, -5, -10)) and np.allclose(hi, (65, 45, 20)), (lo, hi))
        self.check(f, setups)

    def test_every_part_of_the_catalogue(self):
        for part in (p["id"] for p in PARTS):
            f, shape = catalogue(part)
            for holding in ("vise", "tabs", "clamps", "vacuum", "fixture_plate"):
                with self.subTest(part=part, holding=holding):
                    setups = S.choose(f, Stock(), ROUTER, holding, shape)
                    self.assertLessEqual(len(setups), 3)
                    self.check(f, setups)
                    self.assertEqual([s.id for s in setups], [f"s{i + 1}" for i in range(len(setups))])
                    for h in f.holes:
                        along = [np.dot(s.up, h.axis) for s in setups]
                        self.assertTrue(any(a > 0.999 or (h.through and a < -0.999) for a in along), h.id)
                    for s in setups:
                        self.assertTrue(s.clamping and s.zero and s.reference)
                        for k in s.keepout:                                    # nothing that holds is inside the part
                            box = np.array([at(s, p) for p in (f.box_min, f.box_max)])
                            low, high = box.min(axis=0), box.max(axis=0)
                            deep = np.minimum(high, k[3:]) - np.maximum(low, k[:3])
                            self.assertTrue((deep < 1e-6).any() or self.outside(shape, s, k), (s.id, k, low, high))

    @staticmethod
    def outside(shape, setup, box) -> bool:
        """A jaw may go into the box of the part where the part is not."""
        import manifold3d as m
        jaw = m.Manifold.cube(tuple(b - a for a, b in zip(box[:3], box[3:]))).translate(tuple(box[:3]))
        return (S._solid(shape).transform(np.array(setup.matrix)[:3]) ^ jaw).volume() < 0.5


class Choosing(unittest.TestCase):
    def test_the_nut_of_the_spindle_goes_by_the_clamps_of_a_thick_sheet(self):
        for thick, room in ((4, 22), (10, 34)):
            s = S.choose(box_part((60, 40, thick)), Stock(), ROUTER, "clamps")[-1]
            low, _ = S.placed(box_part((60, 40, thick)), s)
            self.assertAlmostEqual(low[1], room)
            foot = min(k[4] for k in s.keepout)
            self.assertTrue(thick < 6 or low[1] - 3 - S.NUT > foot, (low[1], foot))

    def test_the_servo_bracket_starts_by_its_flat_base(self):
        """The other way round there would only be the edge of the flange to hold it by."""
        f, shape = catalogue("servo_bracket")
        setups = S.choose(f, Stock(), ROUTER, "vise", shape)
        self.assertEqual([tuple(int(x) for x in s.up) for s in setups], [(0, 0, -1), (0, 0, 1), (0, -1, 0)])
        self.assertTrue(3 <= setups[1].grip_mm < 4)                            # under the 4 mm plate
        said = [n.code for n in S.notices(f, setups, shape) if n.level != "info"]
        self.assertEqual(said, ["low_grip", "thin_grip"])                      # 3.4 mm of plate; and drilled 27 mm over a 4 mm wall

    def test_a_plate_with_pockets_starts_by_the_pockets(self):
        for part in ("hip_plate", "femur", "cover", "tibia", "pulley", "foot_sole"):
            with self.subTest(part=part):
                f, shape = catalogue(part)
                self.assertGreater(S.choose(f, Stock(), ROUTER, "vise", shape)[0].up[2], 0.9)

    def test_a_long_part_is_not_stood_on_end_to_save_a_setup(self):
        hole = Hole("h1", (0, 20, 5), (-1, 0, 0), 4, 10, False, "cone")
        long = S.choose(box_part((60, 40, 10), [hole]), Stock(), ROUTER, "vise")
        self.assertEqual([tuple(s.up) for s in long][2:], [(-1, 0, 0)])
        self.assertEqual(len(S.choose(box_part((20, 24, 18), [hole]), Stock(), ROUTER, "vise")), 2)

    def test_a_through_hole_is_made_from_the_side_it_begins_at(self):
        hole = Hole("h1", (20, 12, 5), (0, 1, 0), 4, 12, True)                 # opens at y = 0, and at y = 12 deep in the part
        setups = S.choose(box_part(holes=[hole]), Stock(), ROUTER, "vise")
        self.assertEqual(tuple(setups[2].up), (0, -1, 0))

    def test_a_sheet_of_the_exact_thickness_is_done_in_one_go(self):
        f, shape = catalogue("chassis_plate")
        one = S.choose(f, Stock(allowance_top_mm=0), ROUTER, "tabs", shape)
        self.assertEqual((len(one), one[0].stock_mm[2], one[0].pins), (1, 4.0, []))
        two = S.choose(f, Stock(), ROUTER, "tabs", shape)
        self.assertEqual(len(two), 2)

    def test_the_pins_are_on_the_line_the_sheet_turns_about(self):
        f, shape = catalogue("cover")
        a, b = S.choose(f, Stock(), ROUTER, "tabs", shape)
        self.assertEqual(len(a.pins), 2)
        back = np.linalg.inv(np.array(a.matrix))
        for p, q in zip(a.pins, b.pins):
            there = np.array(b.matrix) @ back @ [p["x"], p["y"], 0, 1]
            self.assertTrue(np.allclose(there[:2], (p["x"], p["y"])) and np.allclose(there[:2], (q["x"], q["y"])), (there, p, q))
            low = min(at(a, f.box_min)[0], at(a, f.box_max)[0])
            r = p["d_mm"] / 2                                                  # and out of the cut around the part
            self.assertTrue(p["x"] + r < low - 6 or p["x"] - r > a.stock_mm[0] - low + 6, (p, low))

    def test_a_thin_block_is_held_by_the_part_itself(self):
        f = box_part((60, 40, 20))
        a, b = S.choose(f, Stock(auto=False, size_mm=(66, 46, 21)), ROUTER, "vise")
        self.assertGreater(a.grip_mm, 3)
        self.assertGreaterEqual(a.stock_mm[2] - a.grip_mm - 0.5, b.grip_mm)      # what the second one holds is already cut by the first


class Fork(unittest.TestCase):
    """Two thin arms 29 mm apart, with holes in both: finished, there is nothing to hold it by to drill them."""
    def setUp(self):
        self.f, self.shape = knee("tibia")
        self.setups = S.choose(self.f, Stock(), ROUTER, "vise", self.shape)

    def test_the_holes_of_each_arm_are_drilled_first_from_its_side_with_the_block_whole(self):
        ups = [tuple(int(x) for x in s.up) for s in self.setups]
        self.assertEqual(set(ups[:2]), {(0, 1, 0), (0, -1, 0)})
        self.assertEqual(set(ups[2:]), {(1, 0, 0), (-1, 0, 0)})
        self.assertEqual([s.raw for s in self.setups], [True, True, True, False])
        self.assertEqual([s.side for s in self.setups], [True, True, False, False])
        self.assertTrue(all(s.grip_mm >= 5 for s in self.setups), [s.grip_mm for s in self.setups])
        self.assertFalse({n.code for n in S.notices(self.f, self.setups, self.shape)} & {"low_grip", "round_outline"})

    def test_it_is_the_same_block_in_all_of_them_and_nothing_that_is_cut_is_held(self):
        Frames.check(self, self.f, self.setups)
        first = sorted(self.setups[0].stock_mm)
        for s in self.setups[:3]:
            self.assertEqual(sorted(s.stock_mm), first)
        for s in self.setups[:2]:
            for h in self.f.holes:
                a = at(s, h.position)[2] if np.dot(h.axis, s.up) > 0 else at(s, np.subtract(h.position, np.multiply(h.axis, h.depth_mm)))[2]
                if a > -15:                                                                      # those of the arm on top
                    self.assertGreater(a - h.depth_mm - 0.3 * h.d_mm, -s.stock_mm[2] + s.grip_mm)

    def test_each_zero_is_taken_from_the_same_three_faces_of_the_raw_block(self):
        """Another face would move the holes by as much as the block differs from what is written."""
        marks = {}
        for s in self.setups:
            for t in s.zero:
                if t.en.startswith(("X:", "Y:")):
                    face, k = t.en.split("face ")[1][0], "XY".index(t.en[0])
                    right = "right" in t.en or "back" in t.en
                    look = np.array(s.matrix)[k, :3] * (1 if right else -1)
                    marks.setdefault(face, []).append(tuple(int(x) for x in np.round(look)))
                    self.assertIn(f"{s.stock_mm[k] + 3.1:g}" if right else "-3.1", t.en)
        self.assertEqual(set(marks), set("ABC"))
        for face, looks in marks.items():
            self.assertEqual(len(set(looks)), 1, (face, looks))
        self.assertNotIn("{", said([t for s in self.setups for t in (*s.clamping, *s.zero, s.reference)]))

    def test_the_height_of_the_block_matters_only_if_the_face_it_is_measured_from_is_below(self):
        for s in self.setups:
            marks = {name: (np.array(s.matrix)[:3, :3] @ look)[2] for name, look in s.marks.items()}
            on_top = any(z > 0.9 for z in marks.values()) and s.raw
            self.assertEqual(s.by_height, not on_top, s.id)

    def test_a_part_that_can_be_held_afterwards_keeps_its_side_for_the_end(self):
        f, shape = catalogue("servo_bracket")
        self.assertEqual([s.side for s in S.choose(f, Stock(), ROUTER, "vise", shape)], [False, False, True])


@functools.lru_cache(maxsize=None)
def angle(wall: float, lip: float = 0.0) -> tuple:
    """A wall and, square to it, a thin plate 37 mm long with two holes: it can only be cut from the two sides of the plate. `lip`: how high
    is that of the far end of the plate, on the same side as the wall."""
    import cadquery as cq
    side = [(0, 0), (37, 0), (37, 2.5 + lip), (34, 2.5 + lip), (34, 2.5), (wall, 2.5), (wall, 25.5), (0, 25.5)]
    side = [p for i, p in enumerate(side) if lip or i not in (3, 4)]
    solid = cq.Workplane("XZ").polyline(side).close().extrude(-22)
    solid = solid.faces("<Z").workplane(origin=(0, 0, 0)).pushPoints([(27, -5), (27, -17)]).hole(4)
    return features.find(solid.val().wrapped, {}, {}), solid.val().wrapped


def apart(setup) -> float:
    """How far apart the jaws are."""
    a, b = setup.keepout[:2]
    return max(b[0] - a[3], b[1] - a[4])


def codes(found, material=None, holding="vise", level=("error", "warning")) -> list:
    """[(code, level, number of the setup)] of what is said of how it is held."""
    f, shape = found
    setups = S.choose(f, Stock(), ROUTER, holding, shape, material)
    return [(n.code, n.level, next(s.n for s in setups if f"setup {s.n}" in n.text.en)) for n in S.notices(f, setups, shape, material)
            if n.level in level and n.code.endswith(("_grip", "_rest", "_outline"))]


class Gripping(unittest.TestCase):
    """What the jaws get hold of, against how far from it the tool cuts."""
    def test_a_thin_wall_is_not_what_holds_a_part_alone(self):
        """The thigh of the knee: once it is turned over, the only thing under it is a wall 2.5 mm thick, with a plate 35 mm out of it."""
        for found in (knee("muslo"), angle(2.5)):
            f, shape = found
            setups = S.choose(f, Stock(), ROUTER, "vise", shape)
            last = setups[-1]
            self.assertEqual(len(setups), 2)
            self.assertGreater(apart(last), 30)
            self.assertEqual(len(last.keepout), 3)
            box = last.keepout[2]
            block = manifold3d.Manifold.cube([b - a for a, b in zip(box, box[3:])]).translate(box[:3])
            part = S._solid(shape).transform(np.array(last.matrix)[:3])
            self.assertLess((block ^ part).volume(), 1e-3)
            touch = [(block.translate(way) ^ part).volume() for way in ((0.1, 0, 0), (-0.1, 0, 0), (0, 0.1, 0), (0, -0.1, 0))]
            self.assertGreater(max(touch), 1)                                  # against the wall
            self.assertGreater((block.translate((0, 0, 3)) ^ part).volume(), 100)                          # and under the plate
            self.assertGreater(last.grip_mm, 5)
            self.assertLessEqual(-last.stock_mm[2] + last.grip_mm, box[5])
            self.assertIn(("thin_grip", "warning", 2), codes(found))           # without the block it would be held by the wall: said
            self.assertRegex(said(last.clamping), r"block of [\d.]+ × [\d.]+ × 23 mm")

    def test_a_wall_in_the_middle_takes_a_block_on_each_side(self):
        import cadquery as cq
        solid = cq.Workplane("XY").box(60, 30, 3, centered=(True, True, False))
        solid = solid.union(cq.Workplane("XY").box(3, 24, 26, centered=(True, True, False)))
        solid = solid.faces("<Z").workplane(origin=(0, 0, 0)).pushPoints([(20, 0), (-20, 0)]).hole(5)
        f, shape = features.find(solid.val().wrapped, {}, {}), solid.val().wrapped
        last = S.choose(f, Stock(), ROUTER, "vise", shape)[-1]
        self.assertAlmostEqual(apart(last), 60, places=2)
        self.assertEqual(len(last.keepout), 4)
        self.assertIn("two blocks, one of 30 × 28.5 × 23 mm and another of 30 × 28.5 × 23 mm", said(last.clamping))

    def test_if_nothing_can_be_put_beside_the_wall_there_is_no_going_on(self):
        self.assertEqual(codes(angle(2.5, 5)), [("thin_grip", "error", 2)])                      # a lip is in the way of the block

    def test_a_thicker_wall_is_said_and_one_that_is_thick_enough_is_not(self):
        self.assertEqual(codes(angle(6)), [("thin_grip", "warning", 2)])
        self.assertEqual(codes(angle(10)), [])
        for wall in (6, 10):
            f, shape = angle(wall)
            self.assertAlmostEqual(apart(S.choose(f, Stock(), ROUTER, "vise", shape)[-1]), wall, places=2)

    def test_a_plastic_bends_more_and_so_it_is_said_and_helped_before(self):
        self.assertEqual(codes(angle(10), "pom"), [("thin_grip", "warning", 2)])
        f, shape = angle(6)
        for material, blocks in (("al6061", 0), ("steel", 0), ("pom", 1), ("mdf", 1), ("cfrp", 1)):
            with self.subTest(material=material):
                self.assertEqual(len(S.choose(f, Stock(), ROUTER, "vise", shape, material)[-1].keepout) - 2, blocks)
        self.assertIn(("thin_grip", "error", 2), codes(angle(6, 5), "pom"))
        self.assertIn(("thin_grip", "warning", 2), codes(angle(6, 5), "al6061"))

    def test_where_only_holes_are_made_a_thin_wall_is_said_but_does_not_stop_it(self):
        self.assertIn(("thin_grip", "warning", 3), codes(catalogue("servo_bracket"), "pom", "tabs"))

    def test_two_short_faces_may_let_the_part_turn(self):
        """The pillow block stands on two feet 7 mm high: 42 mm² of each, 60 mm apart, and it goes 31 mm out of them."""
        self.assertIn(("short_grip", "warning", 2), codes(catalogue("bearing_6800")))

    def test_the_jaws_push_from_two_places_that_face_each_other(self):
        """A Z: its two longest edges look away from each other but do not face, and the jaws would turn it round."""
        import cadquery as cq
        z = cq.Workplane("XY").polyline([(0, 0), (25, 0), (25, 10), (60, 10), (60, 30), (35, 30), (35, 20), (0, 20)]).close().extrude(12)
        f = features.find(z.val().wrapped, {}, {})
        last = S.choose(f, Stock(), ROUTER, "vise", z.val().wrapped)[-1]
        self.assertAlmostEqual(apart(last), 60, places=2)

    def test_two_thin_arms_with_nothing_between_them_are_said(self):
        self.assertEqual({c for c, *_ in codes(knee("tibia"))}, {"hollow_grip", "no_rest"})

    def test_the_thin_legs_of_a_channel_bend_when_they_are_squeezed(self):
        """Two legs 23 mm high: the web that joins them is too far up to hold them where the jaws press."""
        self.assertEqual([c for c, *_ in codes(angle(2.5, 23))], ["hollow_grip"])
        self.assertEqual([c for c, *_ in codes(angle(6, 23))], ["hollow_grip"])                    # the far one is only 3 mm thick

    def test_a_part_that_has_nothing_flat_under_it_is_said(self):
        self.assertIn(("no_rest", "warning", 3), codes(catalogue("bearing_6800")))              # upside down, on its round top

    def test_of_the_parts_of_the_library_only_what_is_wrong_is_said(self):
        """A notice in every plan is a notice nobody reads."""
        for part, expected in (("hip_plate", []), ("foot_sole", []), ("servo_bracket_std", []), ("motor_mount", []), ("bearing_608", []),
                               ("chassis_plate", []), ("cover", []), ("ankle_bracket", ["thin_grip"]), ("femur", ["round_outline"]),
                               ("tibia", ["round_outline"]), ("pulley", ["round_outline"]), ("spur_gear", ["round_outline"]),
                               ("servo_bracket", ["low_grip", "thin_grip"]), ("bearing_6800", ["short_grip", "no_rest"])):
            with self.subTest(part=part):
                self.assertEqual([c for c, *_ in codes(catalogue(part))], expected)

    def test_a_round_outline_is_not_cut_between_flat_jaws(self):
        """They touch it in two lines: it would turn. On a sheet with tabs the same parts have nothing against them."""
        for part in ("femur", "tibia", "pulley", "spur_gear"):
            with self.subTest(part=part):
                self.assertIn(("round_outline", "error", 2), codes(catalogue(part)))
                self.assertFalse([c for c, level, _ in codes(catalogue(part), holding="tabs") if level != "info"])

    def test_the_taller_the_part_the_more_of_the_block_is_held(self):
        for high, held in ((10, 5), (20, 5), (27, 7), (36, 9), (60, 10)):
            with self.subTest(high=high):
                self.assertEqual(S.choose(box_part((60, 40, high)), Stock(), ROUTER, "vise")[0].grip_mm, held)

    def test_it_is_said_how_far_apart_the_jaws_end_up(self):
        """Whoever reads «2.5 mm apart» knows what is being held; and whether the vise opens so much."""
        for part in ("servo_bracket", "bearing_6800"):
            f, shape = catalogue(part)
            for s in S.choose(f, Stock(), ROUTER, "vise", shape):
                self.assertIn(f"{round(apart(s), 1):g} mm apart", said(s.clamping))


class SecondReview(unittest.TestCase):
    """What the second review found: each part here came out with files, or without a word, and should not have."""
    def test_jaws_that_do_not_face_each_other_turn_the_part(self):
        for name in ("pinwheel", "flats 2.2"):
            with self.subTest(name=name):
                self.assertIn(("short_grip", "error", 2), codes(drawn(name)))
        self.assertEqual(codes(drawn("flats 6")), [("short_grip", "warning", 2)])
        self.assertEqual(codes(drawn("flats 10.2")), [])

    def test_a_block_beside_the_wall_does_not_go_through_the_part(self):
        self.assertEqual(len(held("tee")[-1].blocks), 2)
        self.assertNotIn("break that edge", said(held("tee")[-1].clamping))
        for name in ("tee, bosses", "tee, corners 4"):
            with self.subTest(name=name):
                self.assertEqual(held(name)[-1].blocks, ())
                self.assertIn(("thin_grip", "error", 2), codes(drawn(name)))

    def test_a_small_round_in_the_corner_is_let_be_and_the_edge_of_the_block_is_broken(self):
        last = held("tee, corners 1.5")[-1]
        self.assertEqual(len(last.blocks), 2)
        self.assertIn("break that edge of the block", said(last.clamping))

    def test_how_thick_a_wall_is_does_not_come_from_the_box_around_it(self):
        self.assertAlmostEqual(held("tee with ribs")[-1].hold.thin, 9.0, places=1)       # 12 mm its box; not plain 2.5, as the ribs count
        self.assertLess(held("tapered tee")[-1].hold.thin, 4.3)                          # 4 mm at its end and 7.9 where the jaws let go
        self.assertIn(("thin_grip", "warning", 2), codes(drawn("tapered tee")))

    def test_how_thick_a_plain_wall_is(self):
        """Turned any way, with a hole through it or ending in a round, it is as thick as it is."""
        wall = manifold3d.Manifold.cube((40, 5, 20))
        hole = manifold3d.Manifold.cylinder(30, 6, circular_segments=60).rotate((90, 0, 0)).translate((20, 20, 8))
        end = manifold3d.Manifold.cylinder(5, 20, circular_segments=90).rotate((-90, 0, 0)).translate((20, 0, 20))
        for name, solid in (("plain", wall), ("turned", wall.rotate((0, 0, 33))), ("hole", wall - hole), ("round", wall ^ end)):
            with self.subTest(name=name):
                box = solid.bounding_box()
                self.assertAlmostEqual(S._wall(solid, 0, 15, 1, box[1], box[4]), 5.0, places=2)

    def test_thin_legs_squeezed_with_nothing_between_them_are_said(self):
        for name in ("legs 2 × 15", "legs 1.5 × 11"):
            with self.subTest(name=name):
                self.assertEqual(codes(drawn(name)), [("hollow_grip", "warning", 2)])
        self.assertEqual(codes(drawn("legs 6 × 18")), [])

    def test_a_small_square_bar_is_not_a_round_one(self):
        for name in ("bar 5 × 5 × 8", "bar 5.5 × 5.5 × 6", "bar 4 × 4 × 4", "hexagon 8"):
            with self.subTest(name=name):
                self.assertEqual(codes(drawn(name)), [])
        self.assertIn(("round_outline", "error", 2), codes(drawn("small flats")))

    def test_a_round_body_goes_on_its_end_while_the_tools_reach(self):
        """Lying down, its side is a curved face that is cut in steps, and it rolls."""
        for name, on_end in (("round 14 × 13", True), ("round 14 × 15", True), ("round 20 × 21", True), ("round 12 × 20", True),
                             ("round 12 × 40", False)):
            with self.subTest(name=name):
                f, shape = drawn(name)
                self.assertEqual(abs(S.directions(f, shape)[0][1]) > 0.9, on_end)
                if on_end:
                    self.assertEqual([c for c, *_ in codes(drawn(name))], ["round_outline"])      # and it says to use tabs
                    self.assertEqual(codes(drawn(name), holding="tabs"), [])

    def test_the_first_setup_is_also_said_if_it_is_held_by_little(self):
        f = box_part((40, 30, 15))
        setups = S.choose(f, Stock(auto=False, size_mm=(46, 36, 24)), ROUTER, "vise")
        self.assertTrue(setups[0].grip_mm < 4 and setups[0].stock_mm[2] == 24, setups[0].grip_mm)
        said_of = [n.text.en for n in S.notices(f, setups) if n.code == "low_grip" and n.level == "warning"]
        self.assertTrue(any("setup 1 " in t for t in said_of), said_of)

    def test_half_a_millimetre_holds_nothing(self):
        self.assertEqual(codes(drawn("1 mm plate")), [("low_grip", "error", 2)])
        self.assertEqual(codes(drawn("1 mm plate"), holding="tabs"), [])
        self.assertEqual(codes(drawn("4 mm plate")), [])

    def test_the_jaws_stay_under_what_is_slanted_or_round(self):
        for name, low in (("sloped", 8), ("round top", 8), ("bowl", 6)):
            with self.subTest(name=name):
                last = held(name)[-1]
                self.assertEqual(tuple(last.up), (0, 0, 1))
                self.assertLessEqual(last.grip_mm, low - S.OVER_JAW + 0.02)
                self.assertGreater(last.grip_mm, low - S.OVER_JAW - 1)

    def test_the_jaws_stay_under_the_tip_of_the_ball_and_not_only_under_what_it_touches(self):
        """The ends of a saddle, 9 mm high, look up by n: the ball touches them r · (1 − n) higher than its tip. What the jaws leave
        there has to be less than what the simulation says."""
        r = (33 ** 2 + 8 ** 2) / 16
        n, (f, shape) = (r - 8) / r, drawn("saddle")
        for tools, d in (((), 6), ((ball(6),), 6), ((ball(6), ball(12)), 12)):
            with self.subTest(d=d, tools=len(tools)):
                last = S.choose(f, Stock(), ROUTER, "vise", shape, tools=tools)[-1]
                self.assertEqual(tuple(last.up), (0, 0, 1))
                stays = (last.grip_mm + FIXTURE_GAP / 2 - (9 - d / 2 * (1 - n))) * n
                self.assertLess(stays, 0.1)
                self.assertGreater(stays, -0.5)                                 # and no lower than it takes

    def test_the_tip_of_the_ball_does_not_leave_the_part_without_grip(self):
        """A round edge ends upright: its last bit would ask for the whole radius of the ball. Better a little left than a loose part."""
        f, shape = drawn("low saddle")
        self.assertEqual(S.choose(f, Stock(), ROUTER, "vise", shape, tools=(ball(20),))[-1].grip_mm, S.GRIP[0])

    def test_a_part_that_is_all_slanted_is_still_held(self):
        """Its walls lean from top to bottom: there is nothing under them. What the jaws cover is left, and the simulation says so."""
        self.assertGreater(held("tapered block")[-1].grip_mm, 5)

    def test_holes_that_leave_nothing_to_hold_it_by_are_left_out_and_said(self):
        f, shape = drawn("holes across")
        setups = held("holes across")
        self.assertEqual([s.n for s in setups], [1, 2])
        found = S.notices(f, setups, shape)
        self.assertEqual([(n.code, n.level) for n in found], [("low_grip", "warning")])
        for text, words in ((found[0].text.en, "side of the part ({}) is not made"), (found[0].text.es, "de la pieza ({}) no se hace")):
            self.assertIn(words.format(", ".join(h.id for h in f.holes)), text)
        self.assertEqual(len(f.holes), 3)
        self.assertNotIn("setup 3", found[0].text.en)
        setups[0].not_held = (((0, 1, 0), 0.5), ((1, 0, 0), 0.5))
        found = [n.text.en for n in S.notices(f, setups, shape) if n.code == "low_grip"]
        self.assertTrue(any("+X side of the part is not made" in t for t in found), found)       # no hole goes in from there

    def test_a_side_that_is_milled_is_held_like_any_other_setup(self):
        f, shape = catalogue("bearing_6800")
        setups = S.choose(f, Stock(), ROUTER, "vise", shape)
        solid, last = S._solid(shape), setups[-1]
        self.assertTrue(last.side and not last.milled)
        for grip, code in ((last.hold._replace(arm=20 * last.hold.thin), "thin_grip"), (last.hold._replace(touched=1.0), "round_outline")):
            for milled, level in ((False, "warning"), (True, "error")):
                with self.subTest(code=code, milled=milled):
                    last.hold, last.milled = grip, milled
                    found = S._badly_held(f, last, S._there(solid, last), S._limits(None), S._empty(None))
                    self.assertIn((code, level), [(n.code, n.level) for n in found])

    def test_what_the_planner_leaves_out_of_a_side_is_not_said_twice(self):
        f, shape = drawn("pocket in a side")
        setups = held("pocket in a side")
        self.assertEqual(tuple(setups[-1].up), (0, -1, 0))
        del setups[-1]                                                           # as the planner does, if no tool gets there
        self.assertIn("cannot_reach", [n.code for n in S.notices(f, setups, shape)])
        setups[0].dropped = ((0, -1, 0),)
        self.assertNotIn("cannot_reach", [n.code for n in S.notices(f, setups, shape)])

    def test_the_face_under_a_sheet_cut_in_one_go_is_that_of_the_sheet(self):
        f, shape = drawn("holes in a sheet")
        for holding in ("tabs", "clamps", "vacuum"):
            setups = S.choose(f, Stock(allowance_top_mm=0), ROUTER, holding, shape)
            self.assertEqual(len(setups), 1)
            self.assertNotIn("cannot_reach", [n.code for n in S.notices(f, setups, shape)])

    def test_a_slot_along_a_side_is_cut_from_that_side_and_not_from_its_end(self):
        self.assertEqual([tuple(s.up) for s in held("slot along a side")][2:], [(0, -1, 0)])


class Touching(unittest.TestCase):
    """The faces the zero is taken from can be touched, and are where it says."""
    TOOL = 3.0

    def touches(self, setup, k: int, step) -> str:
        """Puts the tool where that step says, all along the face, and looks at whether it is a paper away from the part."""
        import re
        part, sz = S._there(setup.solid, setup), setup.stock_mm[2]
        jaws = -sz + setup.grip_mm

        def meets(centre: float, tip: float) -> bool:
            low, high = [-500.0, -500.0, tip], [500.0, 500.0, 50.0]
            low[k], high[k] = centre - self.TOOL, centre + self.TOOL
            tool = manifold3d.Manifold.cube([b - a for a, b in zip(low, high)]).translate(low)
            return (tool ^ part).volume() > 1e-3
        numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", step.en)]
        if "no flat face" in step.en:
            tip, middle = -numbers[0], numbers[-1]
            self.assertGreater(tip, jaws)
            ends = []
            for way in (1, -1):                                                 # comes in from each side until it touches
                at = -10.0 if way > 0 else setup.stock_mm[k] + 10.0
                while not meets(at, tip):
                    at += 0.01 * way
                ends.append(at)
            self.assertAlmostEqual(sum(ends) / 2, middle, delta=0.02)
            return "middle"
        flat = "flat face" in step.en
        self.assertIn("mm under the top", step.en)                         # how deep, whichever the face: nobody goes down to the jaws
        tip = -numbers[0]
        self.assertGreater(tip, jaws)
        self.assertGreaterEqual(tip, -S.OUT)
        centre = numbers[-1] if flat else next(x for x in numbers if x < 0)
        way = -1 if "on the right" in step.en or "at the back" in step.en else 1
        self.assertFalse(meets(centre, tip), step.en)
        self.assertTrue(meets(centre + 0.13 * way, tip), step.en)
        return "flat" if flat else "end"

    def test_every_side_setup_says_a_face_that_can_be_touched(self):
        got = {}
        for name in ("wide step", "narrow step", "round ends", "one round end", "three sides", "pocket in a side"):
            for s in held(name):
                if s.side and not s.raw:
                    for k in (0, 1):
                        with self.subTest(name=name, setup=s.id, axis="XY"[k]):
                            got[name, "XY"[k]] = self.touches(s, k, s.zero[k])
        for name in ("wide step", "narrow step"):
            self.assertEqual(got[name, "X"], "flat")                             # its leftmost side is 30 mm down
        self.assertEqual(got["round ends", "X"], "middle")
        self.assertEqual({got["one round end", x] for x in "XY"}, {"end"})
        self.assertEqual(got["three sides", "X"], "end")

    def test_every_side_setup_of_the_library(self):
        for part in (p["id"] for p in PARTS):
            f, shape = catalogue(part)
            for holding in ("vise", "tabs"):
                for s in S.choose(f, Stock(), ROUTER, holding, shape):
                    if s.side and not s.raw:
                        for k in (0, 1):
                            with self.subTest(part=part, holding=holding, setup=s.id):
                                self.touches(s, k, s.zero[k])


class BetweenTheJaws(unittest.TestCase):
    def test_a_hole_may_go_lower_than_the_jaws_but_not_beside_them(self):
        """The jaws press from the sides: what is between them is only held."""
        found = box_part((40, 30, 10))
        s = S.choose(found, Stock(auto=False, size_mm=(46, 36, 13)), ROUTER, "vise")[0]
        jaw, bottom = s.keepout[0], -s.stock_mm[2]
        k = 0 if s.keepout[1][0] >= jaw[3] else 1                               # the axis they close along
        for r in (0.5, 1.7, 6.0):
            for off, low in ((S.BESIDE_JAW + r, bottom - S.UNDER_BLOCK), (S.BESIDE_JAW + r - 0.01, bottom + s.grip_mm), (0.0, bottom + s.grip_mm)):
                x, y = (jaw[3] + off, 18.0) if k == 0 else (23.0, jaw[4] + off)
                self.assertAlmostEqual(S.lowest(s, x, y, r), low, places=6, msg=(r, off))

    def test_on_a_sheet_there_are_no_jaws(self):
        s = S.choose(box_part((40, 30, 10)), Stock(), ROUTER, "tabs")[0]
        self.assertEqual(S.lowest(s, 20, 20, 2), -s.stock_mm[2])


class Turning(unittest.TestCase):
    """What the person is told to do between two setups is what goes from the matrix of one to that of the other."""
    @staticmethod
    def told(setup, lang: str) -> np.ndarray | None:
        """Where each axis of the setup before goes, as it is written."""
        import re
        text = " ".join(getattr(t, lang) for t in setup.clamping)
        if {"en": "over away from you", "es": "hacia el fondo, como una hoja"}[lang] in text:
            return np.diag([1.0, -1.0, -1.0])
        found = re.search({"en": r"was (.+?) goes up, and what was (.+?) looks at you",
                           "es": r"estaba (.+?) va arriba, y lo que estaba (.+?) te mira"}[lang], text)
        if not found:
            return None
        looks = dict(zip(S.FACES[lang], ((0, 0, 1), (0, 0, -1), (-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0))))
        up, front = (np.array(looks[x], float) for x in found.groups())
        return np.array([np.cross(-front, up), -front, up])

    def check(self, setups) -> None:
        for before, now in zip(setups, setups[1:]):
            goes = np.array(now.matrix)[:3, :3] @ np.linalg.inv(np.array(before.matrix)[:3, :3])
            for lang in ("en", "es"):
                told = self.told(now, lang)
                self.assertIsNotNone(told, (now.id, lang))
                self.assertTrue(np.allclose(told, goes), (now.id, lang, told, goes))

    def test_in_every_way_of_holding(self):
        cases = [(p["id"], catalogue(p["id"])) for p in PARTS] + [(p, knee(p)) for p in ("muslo", "tibia")] + \
            [(p, drawn(p)) for p in ("three sides", "round ends", "wide step", "sloped", "pocket in a side")]
        for name, (f, shape) in cases:
            for holding in ("vise", "tabs", "clamps", "vacuum", "fixture_plate"):
                with self.subTest(part=name, holding=holding):
                    self.check(S.choose(f, Stock(), ROUTER, holding, shape))

    def test_a_first_setup_turned_half_way_round_would_be_seen(self):
        """The same block on the vise, the other way round: every sentence would stay as it is, and the second face come out turned."""
        first, half = S._matrix, np.diag([-1.0, -1.0, 1.0])

        def turned(up, x, lo, hi):
            return first(up, half @ x if tuple(up) == ups[0] else x, lo, hi)
        f = box_part()
        ups = [tuple(S.choose(f, Stock(), ROUTER, "vise")[0].up)]
        S._matrix = turned
        try:
            setups = S.choose(f, Stock(), ROUTER, "vise")
        finally:
            S._matrix = first
        with self.assertRaises(AssertionError):
            self.check(setups)


class Limits(unittest.TestCase):
    def test_what_does_not_fit_is_said_with_its_measures(self):
        small = Machine("grbl", travel_mm=(100, 60, 40))
        with self.assertRaises(Fallo) as e:
            S.choose(box_part((200, 40, 10)), Stock(), small, "vise")
        self.assertEqual(e.exception.codigo, "too_big")
        self.assertIn("206", e.exception.text.en)
        self.assertIn("100", e.exception.text.es)

    def test_it_is_turned_if_it_fits_the_other_way(self):
        tall = Machine("grbl", travel_mm=(100, 300, 60))
        s = S.choose(box_part((200, 40, 10)), Stock(), tall, "vise")[0]
        self.assertGreater(s.stock_mm[1], s.stock_mm[0])

    def test_a_block_smaller_than_the_part(self):
        with self.assertRaises(Fallo) as e:
            S.choose(box_part(), Stock(auto=False, size_mm=(50, 50, 30)), ROUTER, "vise")
        self.assertEqual(e.exception.codigo, "too_big")

    def test_a_sheet_without_room_for_the_cut_around(self):
        with self.assertRaises(Fallo):
            S.choose(box_part(), Stock(auto=False, size_mm=(64, 44, 10)), ROUTER, "tabs")


class Words(unittest.TestCase):
    def test_without_limit_switches_it_says_so(self):
        f = box_part()
        self.assertIn("no limit switches", said(S.choose(f, Stock(), ROUTER, "vise")[0].zero))
        full = S.choose(f, Stock(), Machine("grblhal", travel_mm=(800, 800, 120), homing=True), "vise")
        self.assertIn("Home", said(full[0].zero))

    def test_after_turning_it_over_the_same_edges_are_touched(self):
        a, b = S.choose(box_part(), Stock(), ROUTER, "vise")
        self.assertIn("back", said(b.zero))
        self.assertIn(f"Y = {b.stock_mm[1]:g}", said(b.zero))
        self.assertIn("front", said(a.zero))
        self.assertEqual([a.by_height, b.by_height], [False, True])            # now what is on top is a raw face

    def test_the_block_says_what_it_was_planned_for_and_how_much_more_it_may_be(self):
        self.assertTrue(0 < S.STOCK_OVER <= 0.5)
        for setups in (S.choose(box_part(), Stock(), ROUTER, "vise"), S.choose(box_part(), Stock(), ROUTER, "tabs"),
                       S.choose(knee("tibia")[0], Stock(), ROUTER, "vise", knee("tibia")[1])):
            t = next(t for t in setups[0].clamping if "easure" in t.en)
            for x in setups[0].stock_mm:
                self.assertIn(f"{x:g}", t.en)
            self.assertIn(f"{S.STOCK_OVER:g} mm", t.en)
            self.assertIn(f"{S.STOCK_OVER:g} mm".replace(".", ","), t.es)
            self.assertIn("«Material»", t.en)
            self.assertIn("«Material»", t.es)

    def test_the_block_has_to_be_square_as_the_same_sides_give_x_and_y_once_it_is_turned_over(self):
        for f, shape in ((box_part(), None), knee("tibia")):
            words = S.choose(f, Stock(), ROUTER, "vise", shape)[0].clamping
            self.assertIn("with a square", said(words))
            self.assertIn("escuadra", " ".join(t.es for t in words))

    def test_the_sides_of_the_block_have_the_names_the_step_material_gives_them(self):
        """It is asked for in the axes of the part, and the first setup may lie another way."""
        f, shape = knee("tibia")
        first = S.choose(f, Stock(), ROUTER, "vise", shape)[0]
        size = np.subtract(*S.block([first])[::-1])
        names = [("XYZ".index(x)) for x in S._named(first)]
        self.assertNotEqual(names, [0, 1, 2])
        self.assertTrue(np.allclose([size[k] for k in names], first.stock_mm))
        self.assertIn("({}, {} and {} of the part)".format(*S._named(first)), said(first.clamping))

    def test_after_turning_it_over_the_zero_is_checked_before_cutting(self):
        for f, shape in (catalogue("servo_bracket"), knee("tibia")):
            for s in S.choose(f, Stock(), ROUTER, "vise", shape):
                self.assertEqual("Check X and Y before cutting" in said(s.zero), s.n > 1 and (s.raw or not s.side), s.id)

    def test_the_title_leaves_the_number_to_whoever_shows_it(self):
        for s in S.choose(box_part(), Stock(), ROUTER, "vise"):
            self.assertRegex(s.title.es, "^La cara .+ de la pieza hacia arriba$")
            self.assertNotRegex(s.title.en + s.title.es, "\\d|Setup|Montaje")

    def test_no_text_is_left_with_a_hole_in_it(self):
        for holding in ("vise", "tabs", "clamps", "vacuum", "fixture_plate"):
            for f, shape in (catalogue("servo_bracket"), catalogue("bearing_6800"), knee("muslo"), knee("tibia")):
                setups = S.choose(f, Stock(), ROUTER, holding, shape)
                about = [n.text for n in S.notices(f, setups, shape)]
                for s in setups:
                    for t in (s.title, s.reference, *s.clamping, *s.zero, *about):
                        for one in (t.en, t.es):
                            self.assertNotRegex(one, r"[{}]|None|nan")
                            self.assertRegex(one, r"[.:)]$" if t is not s.title else r"\w")

    def test_what_nobody_sees_is_said_with_its_place(self):
        f, shape = catalogue("pulley")
        out = S.notices(f, S.choose(f, Stock(), ROUTER, "vise", shape), shape)
        hidden = [n for n in out if n.code == "cannot_reach"]
        self.assertTrue(all(n.at is not None for n in hidden))


if __name__ == "__main__":
    unittest.main()
