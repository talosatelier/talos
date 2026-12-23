"""setups.py: that every face can be reached, that the block and the part are where the matrix says, and that what holds is not cut."""
import functools
import math
import sys
import unittest
from pathlib import Path

import numpy as np

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.machining import features, library
from talos_trabajadores.machining import setups as S
from talos_trabajadores.machining.library.catalog import PARTS
from talos_trabajadores.machining.model import DirectionView, Features, Hole, Machine, Stock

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
        self.assertEqual([n.code for n in S.notices(f, setups, shape) if n.level != "info"], ["low_grip"])      # 3.4 mm of plate: said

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

    def test_the_title_leaves_the_number_to_whoever_shows_it(self):
        for s in S.choose(box_part(), Stock(), ROUTER, "vise"):
            self.assertRegex(s.title.es, "^La cara .+ de la pieza hacia arriba$")
            self.assertNotRegex(s.title.en + s.title.es, "\\d|Setup|Montaje")

    def test_no_text_is_left_with_a_hole_in_it(self):
        for holding in ("vise", "tabs", "clamps", "vacuum", "fixture_plate"):
            for part in ("servo_bracket", "bearing_6800"):
                f, shape = catalogue(part)
                for s in S.choose(f, Stock(), ROUTER, holding, shape):
                    for t in (s.title, s.reference, *s.clamping, *s.zero):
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
