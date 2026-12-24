"""The simulator, with moves written here by hand: right ones and spoiled ones. Nothing of `toolpath/` comes in."""
import math
import re
import struct
import unittest

import numpy as np
import shapely
from manifold3d import Manifold

from talos_trabajadores.machining import simulate as S
from talos_trabajadores.machining.model import Hole, Machine, Move, Operation, Setup, Text, Tool, Toolpath

NONE = Text("", "")
SAFE = 5.0


def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def cylinder(x, y, z0, z1, d, sides=128):
    return Manifold.cylinder(z1 - z0, d / 2, d / 2, sides).translate((x, y, z0))


def tool(kind="flat", d=6.0, **more):
    return Tool(f"{kind}-{d:g}", 1, kind, d, **{"flute_length_mm": 20.0, "stickout_mm": 30.0, "shank_d_mm": d, "holder_d_mm": 34.0, **more})


def setup(stock, id="s1", n=1, up=(0, 0, 1), matrix=None, **more):
    return Setup(id, n, NONE, up, matrix or np.eye(4).tolist(), stock, **more)


def operation(kind, t, z_top, z_bottom, setup="s1", **more):
    more = {"rpm": 18000, "feed_mm_min": 1000.0, "plunge_mm_min": 300.0, "entry": "helix", "ramp_deg": 3.0, **more}
    return Operation(f"{setup}-{kind}", 1, setup, kind, NONE, NONE, NONE, t.id, z_top, z_bottom, **more)


def path(*points, f=1000.0):
    """("r", x, y, z) in rapid, ("f", …) cutting; whatever goes down, slowly."""
    down = [False] + [q[3] < p[3] for p, q in zip(points, points[1:])]
    return Toolpath("op", [Move({"r": "rapid", "f": "feed"}[k], x, y, z, 0.0 if k == "r" else min(f, 300.0) if d else f)
                           for (k, x, y, z), d in zip(points, down)])


def slot(z, y=20.0, x0=-5.0, x1=45.0):
    """One pass along X at height z, from outside to outside."""
    return path(("r", x0, y, SAFE), ("r", x0, y, z), ("f", x1, y, z), ("r", x1, y, SAFE))


def decimals(texts) -> tuple:
    """The numbers with a decimal point in English, and those in Spanish that have it too: there it is a comma."""
    return tuple({n for t in texts for n in re.findall(r"\d+\.\d+", said(t))} for said in (lambda t: t.en, lambda t: t.es))


def codes(checks, level="error"):
    return sorted({c.code for c in checks if c.level == level})


class Flat(unittest.TestCase):
    """A 40×40×10 block, and a part with a slot of 6 mm, 4 deep, along the middle."""
    block = box(0, 0, -10, 40, 40, 0)
    part = block - box(-1, 17, -4, 41, 23, 1)
    low = box(0, 0, -10, 40, 40, -5)

    def simulator(self, t, part=None, machine=None, slots=None, **more):
        return S.Simulator([setup((40, 40, 10), **more)], self.part if part is None else part, self.block, [t], machine, slots=slots)

    def run_one(self, moves, t=None, part=None, machine=None, kind="contour_finish", op=None, **more):
        t = t or tool()
        sim = self.simulator(t, part, machine, **more)
        return sim, sim.run(operation(kind, t, 0, -4, **(op or {})), moves)

    def test_a_right_slot_is_clean_and_leaves_the_volume_of_the_part(self):
        sim, checks = self.run_one(slot(-4))
        self.assertEqual(checks, [])
        self.assertEqual(sim.leftover(), [])
        self.assertAlmostEqual(sim.remaining_volume(), self.part.volume(), delta=0.01)
        self.assertEqual((sim.gouge_max_mm, sim.leftover_max_mm), (0.0, 0.0))

    def test_a_rapid_that_goes_through_material(self):
        moves = path(("r", -5, 20, SAFE), ("r", -5, 20, -1), ("r", 45, 20, -1), ("r", 45, 20, SAFE))
        _, checks = self.run_one(moves)
        self.assertEqual(codes(checks), ["rapid_in_material"])
        self.assertAlmostEqual(checks[0].value_mm, 1.0, delta=0.01)

    def test_a_rapid_down_into_the_block(self):
        moves = path(("r", 20, 20, SAFE), ("r", 20, 20, -0.5), ("r", 20, 20, SAFE))
        _, checks = self.run_one(moves)
        self.assertEqual(codes(checks), ["rapid_in_material"])
        self.assertAlmostEqual(checks[0].at[0], 20, delta=3)

    def test_an_operation_that_begins_inside_the_block(self):
        _, checks = self.run_one(path(("r", 20, 20, -2), ("f", 21, 20, -2)))
        self.assertIn("rapid_in_material", codes(checks))

    def test_a_rapid_over_what_is_already_cut_is_right(self):
        there = slot(-4).moves
        back = path(("r", 45, 20, -3.9), ("r", -5, 20, -3.9), ("r", -5, 20, SAFE)).moves
        _, checks = self.run_one(Toolpath("op", there + back))
        self.assertEqual(checks, [])

    def test_a_pass_inside_the_part_is_seen_whatever_the_grid(self):
        for much, caught in ((0.3, True), (0.1, True), (0.05, True), (0.01, False)):
            for shift in (0.0, 0.037, 0.081):                # where the wall falls between the points of the grid does not matter
                with self.subTest(much=much, shift=shift):
                    part = self.block - box(-1, 17 + shift, -4, 41, 23 + shift, 1)
                    sim, checks = self.run_one(slot(-4, 20 + shift + much), part=part)
                    self.assertEqual("gouge" in codes(checks), caught)
                    if caught:
                        self.assertAlmostEqual(sim.gouge_max_mm, 4.0, delta=0.01)

    def test_a_floor_too_deep(self):
        for much, caught in ((0.3, True), (0.05, True), (0.01, False)):
            with self.subTest(much):
                _, checks = self.run_one(slot(-4 - much))
                self.assertEqual("gouge" in codes(checks), caught)
                if caught:
                    self.assertAlmostEqual(checks[0].value_mm, much, delta=0.005)

    def test_cutting_length_too_short(self):
        _, checks = self.run_one(slot(-4), tool(flute_length_mm=3.0))
        self.assertEqual(codes(checks), ["shank_hit"])
        self.assertAlmostEqual(checks[0].value_mm, 1.0, delta=0.01)

    def test_by_levels_a_short_tool_only_rubs_on_the_wall(self):
        t = tool(flute_length_mm=2.5)
        sim = self.simulator(t)
        op = operation("contour_finish", t, 0, -4)
        self.assertEqual(sim.run(op, slot(-2)), [])
        checks = sim.run(op, slot(-4))
        self.assertEqual((codes(checks), codes(checks, "warning")), ([], ["shank_hit"]))

    def test_a_thinner_shank_does_not_rub(self):
        t = tool(flute_length_mm=2.5, shank_d_mm=5.0)
        sim = self.simulator(t)
        op = operation("contour_finish", t, 0, -4)
        self.assertEqual(sim.run(op, slot(-2)) + sim.run(op, slot(-4)), [])

    def test_a_shank_wider_than_the_cut(self):
        _, checks = self.run_one(slot(-4), tool(flute_length_mm=3.0, shank_d_mm=8.0))
        self.assertIn("shank_hit", codes(checks))

    def test_the_holder_comes_down_on_the_block(self):
        _, checks = self.run_one(slot(-4), tool(flute_length_mm=20.0, stickout_mm=3.0))
        self.assertEqual(codes(checks), ["shank_hit"])
        self.assertIn("sobresalir", checks[0].text.es)

    def test_a_tool_without_lengths_is_said_once(self):
        t = tool(flute_length_mm=0.0, stickout_mm=0.0)
        sim = self.simulator(t)
        op = operation("contour_finish", t, 0, -4)
        self.assertEqual(codes(sim.run(op, slot(-4)), "info"), ["shank_unknown"])
        self.assertEqual(sim.run(op, slot(-4)), [])

    def test_a_holder_without_diameter_is_supposed_and_said_once(self):
        """A step 12 mm from the pass: a nut of 20 mm goes by, the supposed one hits it."""
        part = box(0, 0, -10, 40, 5, 0) + box(0, 0, -10, 40, 40, -6)
        rows = path(*(p for y in np.arange(10, 41, 5) for p in (("r", -5, y, SAFE), ("f", -5, y, -4), ("f", 45, y, -4),
                                                                ("r", 45, y, SAFE))))
        low = path(("r", -20, 23, SAFE), ("f", -20, 23, -6), ("f", 60, 23, -6), ("r", 60, 23, SAFE))
        for d, errors, said in ((20.0, [], []), (0.0, ["shank_hit"], ["holder_unknown"])):
            with self.subTest(d):
                long, t = tool(holder_d_mm=d), tool("flat", 4.0, stickout_mm=5.0, flute_length_mm=4.0, holder_d_mm=d)
                sim = self.simulator(long, part)
                sim.tools[t.id] = t
                checks = sim.run(operation("rough", long, 0, -4), rows)
                self.assertEqual((codes(checks), codes(checks, "info")), ([], said))
                checks = sim.run(operation("rough", t, 0, -6), low)
                self.assertEqual((codes(checks), codes(checks, "info")), (errors, []))

    def test_a_clamp_in_the_way(self):
        clamp = [30, 15, 0, 50, 25, 8]
        for name, moves in {"cutting": slot(-4),
                            "rapid": path(("r", -5, 20, SAFE), ("r", 45, 20, SAFE)),
                            "ramp": path(("r", 0, 20, 12), ("f", 45, 20, 2), ("r", 45, 20, 12))}.items():
            with self.subTest(name):
                _, checks = self.run_one(moves, keepout=[clamp])
                self.assertIn("fixture_hit", codes(checks))
        for name, moves in {"over it": path(("r", 20, 20, 8.5), ("r", 45, 20, 8.5)), "beside it": slot(-4, 28.1),
                            "a ramp that ends before": path(("r", 0, 20, 12), ("f", 26, 20, 9), ("f", 26, 20, 1),
                                                            ("r", 26, 20, 12))}.items():
            with self.subTest(name):
                _, checks = self.run_one(moves, part=box(0, 0, -10, 40, 17, 0), keepout=[clamp])
                self.assertNotIn("fixture_hit", codes(checks))

    def test_too_low(self):
        deep = slot(-10.5)
        nothing = box(0, 0, -10, 40, 10, 0)
        self.assertEqual(codes(self.run_one(deep, part=nothing, holding="vise")[1]), ["too_deep"])
        self.assertEqual(codes(self.run_one(deep, part=nothing, holding="clamps")[1]), [])            # half a millimetre into the board
        self.assertEqual(codes(self.run_one(slot(-11.5), part=nothing, holding="clamps")[1]), ["too_deep"])
        self.assertEqual(codes(self.run_one(slot(-6), part=nothing, holding="vise", grip_mm=5.0)[1]), ["too_deep"])
        self.assertEqual(codes(self.run_one(slot(-5), part=nothing, holding="vise", grip_mm=5.0)[1]), [])

    def test_between_the_jaws_only_the_holes_go_lower_than_them(self):
        """The jaws press from the sides, up to 5 mm over the bottom: a hole may go right through the block between them, but not 1 mm from one
        of them, nor much lower than the block, where the bed of the vise is. The rest of the steps stay over them."""
        jaws, nothing = [[-20, -30, -10, 60, 0, -5], [-20, 40, -10, 60, 70, -5]], box(0, 0, -10, 1, 1, 0)

        def down(kind, y, z, t):
            moves = path(("r", 20, y, SAFE), ("f", 20, y, z), ("r", 20, y, SAFE))
            hole = {"id": "h", "x": 20, "y": y, "z_top": 0, "z_bottom": z, "d_mm": t.d_mm, "through": False}
            return codes(self.run_one(moves, t, part=nothing, kind=kind, op={"entry": "plunge", "holes": [hole]}, holding="vise", grip_mm=5.0,
                                      keepout=jaws)[1])
        drill, mill = tool("drill", 6.0, tip_angle_deg=118, flute_length_mm=30.0, stickout_mm=40.0), tool()
        for kind, t in (("drill", drill), ("bore", mill), ("spot", tool("spot", 6.0, flute_length_mm=30.0, stickout_mm=40.0))):
            for y, z, said in ((20, -9.5, []), (20, -13, []), (20, -15.5, ["too_deep"]), (5.1, -13, []), (4, -13, ["too_deep"]), (4, -4.9, []),
                               (36, -9.5, ["too_deep"]), (34.9, -9.5, [])):
                with self.subTest(kind, y=y, z=z):
                    self.assertEqual(down(kind, y, z, t), said)
        for kind in ("contour_finish", "rough", "chamfer", "cutout"):
            self.assertIn("too_deep", down(kind, 20, -6, mill), kind)

    def test_travel_is_that_of_the_whole_setup(self):
        t = tool()
        sim = self.simulator(t, machine=Machine("grbl", travel_mm=(52.0, 60.0, 80.0)))
        op = operation("contour_finish", t, 0, -4)
        self.assertEqual(sim.run(op, slot(-4)), [])
        checks = sim.run(op, path(("r", -8, 20, SAFE), ("r", 0, 20, SAFE)))
        self.assertEqual(codes(checks), ["out_of_travel"])
        self.assertAlmostEqual(checks[0].value_mm, 1.0, places=3)

    def test_down_too_fast(self):
        """Straight, down a slope or along a helix: what counts is how fast it goes down; along a wide helix it is not much."""
        up, end = Move("rapid", 20, 20, SAFE), Move("rapid", 20, 20, SAFE)
        for last, said in ((Move("feed", 20, 20, -1, 300), False), (Move("feed", 20, 20, -1, 400), True),
                           (Move("feed", 32, 20, -4, 400), False), (Move("feed", 32, 20, -4, 1000), True),
                           (Move("ccw", 20, 20, -4, 1000, 2, 0), True), (Move("ccw", 20, 20, -4, 1000, 8, 0), False)):
            moves = Toolpath("op", [up, last, end])
            with self.subTest(last=last):
                self.assertEqual("falls_fast" in codes(self.run_one(moves)[1]), said)

    def test_straight_down_into_material(self):
        moves = path(("r", 20, 20, SAFE), ("r", 20, 20, 1), ("f", 20, 20, -2), ("r", 20, 20, SAFE))
        self.assertEqual(codes(self.run_one(moves)[1], "warning"), ["plunge"])
        self.assertEqual(self.run_one(moves, op={"entry": "plunge"})[1], [])

    def test_down_a_slope_steeper_than_the_ramp_of_the_plan(self):
        """What a mill that does not cut at its centre cannot do, in one move or in many; where there is nothing left, it may."""
        def slope(degrees, bits=1, top=0.5, low=-2.0):
            way = (top - low) / math.tan(math.radians(degrees))
            return [("f", 5 + way * k / bits, 20, top + (low - top) * k / bits) for k in range(bits + 1)]
        begin, end = ("r", 5, 20, SAFE), ("r", 5, 20, SAFE)
        for degrees, ramp, said in ((45, 3.0, True), (43, 0.0, True), (6, 3.0, True), (3.0, 3.0, False), (3.0, 0.0, False),
                                    (7, 7.0, False)):
            for bits in (1, 20):
                with self.subTest(degrees=degrees, ramp=ramp, bits=bits):
                    way = slope(degrees, bits)
                    checks = self.run_one(path(begin, *way, ("r", *way[-1][1:3], SAFE), f=300), op={"ramp_deg": ramp}, part=self.low)[1]
                    self.assertEqual(codes(checks, "warning"), ["plunge"] * said)
                    if said:
                        self.assertAlmostEqual(checks[0].value_mm, 2.0, delta=0.12)
        again = path(begin, ("r", 5, 20, 0.5), *slope(3.0, low=-1.0), ("f", 5, 20, -1), *slope(45, low=-1.0), ("f", 40, 20, -1), end)
        self.assertEqual(self.run_one(again, part=self.low)[1], [])
        self.assertEqual(self.run_one(path(begin, *slope(45), end), op={"entry": "plunge"}, part=self.low)[1], [])
        skin = path(begin, *slope(3.0, low=-1.0), ("f", 5, 20, -1), ("r", 5, 20, SAFE), ("r", 5, 20.4, SAFE),
                    *[("f", x, 20.4, z) for _, x, _, z in slope(45, low=-1.0)], ("r", 6.5, 20.4, SAFE))
        self.assertEqual(self.run_one(skin, part=self.low)[1], [])                   # only its rim is in material

    def test_a_ball_down_a_curved_face_may_take_its_depth_of_cut(self):
        ball = tool("ball")
        way = path(("r", -4, 20, SAFE), ("f", -4, 20, -0.5), ("f", 5, 20, -0.5), ("f", 8, 20, -3.5), ("r", 8, 20, SAFE))
        for ap, said in ((4.0, False), (0.3, True)):
            sim = self.simulator(ball, self.low)
            sim.run(operation("rough", ball, 0, -4, entry="plunge"),
                    path(("r", -4, 20, SAFE), ("f", -4, 20, 0), ("f", 5, 20, 0), ("f", 8, 20, -3), ("r", 8, 20, SAFE)))
            before = sim.fields["s1"].h.copy()
            checks = sim.run(operation("surface_finish", ball, 0, -4, ap_mm=ap), way)
            self.assertLess((before - sim.fields["s1"].h).max(), 1.3)
            self.assertEqual(any(c.code == "plunge" for c in checks), said, checks)

    def test_a_pass_deeper_than_the_plan_says(self):
        """What it really cuts, with what there was: not what the plan says it cuts."""
        for ap, warned, stopped in ((4.0, [], []), (3.7, [], []), (3.0, ["deeper_than_ap"], []), (1.9, [], ["deeper_than_ap"]),
                                    (0.0, [], [])):
            with self.subTest(ap):
                checks = self.run_one(slot(-4), op={"ap_mm": ap})[1]
                self.assertEqual((codes(checks, "warning"), codes(checks)), (warned, stopped))
                if checks:
                    self.assertAlmostEqual(checks[0].value_mm, 4.0, delta=0.01)
                    self.assertIn(f"{ap:g}".replace(".", ","), checks[0].text.es)
        t = tool()
        sim, op = self.simulator(t), operation("rough", t, 0, -4, ap_mm=2.0)
        self.assertEqual(sim.run(op, slot(-2)) + sim.run(op, slot(-4)), [])
        fine = operation("floor_finish", t, 0, -4, ap_mm=0.1)                          # three tenths where one was expected break nothing
        for z, level in ((-0.3, "warning"), (-1.5, "error")):
            self.assertEqual(codes(self.simulator(t).run(fine, slot(z)), level), ["deeper_than_ap"])
        for skin, said in ((0.1, []), (0.25, []), (0.8, ["deeper_than_ap"])):          # along a wall, all of it or only its skin
            sim, op = self.simulator(t), operation("rough", t, 0, -4)
            sim.run(op, slot(-4))
            checks = sim.run(operation("contour_finish", t, 0, -4, ap_mm=1.0), slot(-4, 20 + skin))
            self.assertEqual([c for c in codes(checks) if c != "gouge"], said)

    def test_a_ball_straight_down_where_it_has_already_been(self):
        ball = tool("ball")
        way = (("r", 10, 20, SAFE), ("r", 10, 20, 0.5), ("f", 30, 20, -1), ("f", 10, 20, -1))
        sim, checks = self.run_one(path(*way, ("r", 10, 20, SAFE), ("r", 20, 20, 1), ("f", 20, 20, -1), ("r", 20, 20, SAFE)), ball)
        self.assertEqual(checks, [])
        self.assertEqual(codes(self.run_one(path(("r", 20, 20, SAFE), ("f", 20, 20, -1), ("r", 20, 20, SAFE)), ball)[1], "warning"),
                         ["plunge"])

    def test_what_is_left_over(self):
        sim, _ = self.run_one(slot(-3.8))                    # 0.2 over the floor
        left = sim.leftover()
        self.assertEqual({c.code for c in left}, {"leftover"})
        self.assertAlmostEqual(sim.leftover_max_mm, 0.2, delta=0.005)
        self.assertAlmostEqual(sim.remaining_volume() - self.part.volume(), 40 * 6 * 0.2, delta=0.6)

    def test_what_is_left_on_a_wall_thinner_than_the_grid(self):
        for much, said in ((0.02, []), (0.08, []), (0.12, ["leftover"]), (0.2, ["leftover"])):
            with self.subTest(much):
                part = self.block - box(-1, 17 - much, -4, 41, 23, 1)
                sim, checks = self.run_one(slot(-4), part=part)
                self.assertEqual(checks, [])
                self.assertEqual([c.code for c in sim.leftover()], said)  # the whole wall is one, and what is thin is not said
                self.assertAlmostEqual(sim.leftover_max_mm, much if much > 0.05 else 0, delta=0.006 if much < 0.15 else 0.06)

    def test_a_curved_wall_is_one_and_two_walls_are_two(self):
        part = self.block - Manifold.cylinder(20, 6, 6, 64).translate((20, 20, -4))
        around = [("f", 20 + 2.8 * math.cos(a), 20 + 2.8 * math.sin(a), -4) for a in np.linspace(0, 2 * math.pi, 65)]
        middle = [("r", 20, 20, SAFE), ("f", 20, 20, -4)]
        sim, checks = self.run_one(path(*middle, *around, ("r", 22.8, 20, SAFE)), part=part, op={"entry": "plunge"})
        self.assertEqual(checks, [])
        self.assertEqual([c.code for c in sim.leftover()], ["leftover"])
        self.assertAlmostEqual(sim.leftover_max_mm, 0.2, delta=0.06)
        narrow = self.block - box(-1, 16.8, -4, 41, 23.2, 1)
        sim, _ = self.run_one(slot(-4), part=narrow)
        self.assertEqual([(c.code, c.at[1] > 20) for c in sorted(sim.leftover(), key=lambda c: c.at[1])],
                         [("leftover", False), ("leftover", True)])

    def test_a_forgotten_corner(self):
        """A square pocket gone round by a 6 mm tool: in each corner stays what is between the circle and the corner."""
        part = self.block - box(10, 10, -4, 30, 30, 1)
        t = tool()
        moves = [("r", 20, 20, SAFE), ("f", 20, 20, -4)]
        for y in np.linspace(13, 27, 8):
            moves += [("f", 13, y, -4), ("f", 27, y, -4)]
        moves += [("f", 13, 27, -4), ("f", 13, 13, -4), ("f", 27, 13, -4), ("f", 27, 27, -4), ("r", 27, 27, SAFE)]
        sim, checks = self.run_one(path(*moves), t, part, op={"entry": "plunge"})
        self.assertEqual(checks, [])
        left = sim.leftover()
        self.assertEqual(len(left), 4)
        self.assertAlmostEqual(sim.leftover_max_mm, 3 * (1 - math.sqrt(0.5)), delta=0.15)
        self.assertAlmostEqual(sim.remaining_volume() - part.volume(), (4 - math.pi) * 9 * 4, delta=1.5)


class Shapes(unittest.TestCase):
    """The profile of each tool, against the volume it takes out."""
    block = box(0, 0, -10, 40, 40, 0)

    def taken(self, t, moves, kind="contour_finish"):
        sim = S.Simulator([setup((40, 40, 10))], self.block, self.block, [t], cell=0.1)
        sim.run(operation(kind, t, 0, -4, holes=[]), moves)
        return self.block.volume() - sim.remaining_volume()

    def test_along_a_slot(self):
        r, z = 3.0, 2.0
        cap = r * r * math.acos((r - z) / r) - (r - z) * math.sqrt(2 * r * z - z * z)
        for t, area in ((tool("flat"), 2 * r * z), (tool("ball"), cap), (tool("chamfer", tip_angle_deg=90), z * z),
                        (tool("chamfer", tip_angle_deg=60), z * z * math.tan(math.radians(30))),
                        (tool("flat", corner_radius_mm=1.0), 2 * r * z - 2 * (1 - math.pi / 4))):
            with self.subTest(t.id, tip=t.tip_angle_deg, corner=t.corner_radius_mm):
                self.assertAlmostEqual(self.taken(t, slot(-z)), 40 * area, delta=40 * area * 0.005)

    def test_drills(self):
        t = tool("drill", 5.0, tip_angle_deg=118)
        tip = 2.5 / math.tan(math.radians(59))
        moves = path(("r", 20, 20, SAFE), ("f", 20, 20, -6), ("r", 20, 20, SAFE))
        self.assertAlmostEqual(self.taken(t, moves, "drill"), math.pi * 2.5 ** 2 * (6 - tip + tip / 3), delta=0.8)

    def test_a_sloped_move_is_exact_at_any_point(self):
        """Against going along it in very small steps."""
        a, b = np.array([1.0, 2.0, -1.0]), np.array([6.0, 3.5, -3.0])
        rng = np.random.default_rng(1)
        p = np.column_stack([rng.uniform(-3, 10, 400), rng.uniform(-3, 8, 400)])
        for t in (tool("flat"), tool("ball"), tool("drill", tip_angle_deg=118), tool("chamfer", tip_angle_deg=20),
                  tool("flat", corner_radius_mm=1.0)):
            for a_, b_ in ((a, b), (b, a)):
                with self.subTest(t.id, corner=t.corner_radius_mm):
                    shape = S.Shape(t)
                    fine = np.full(len(p), np.inf)
                    for s in np.linspace(0, 1, 4001):
                        q = a_ + (b_ - a_) * s
                        fine = np.minimum(fine, shape.lowest(p[:, 0], p[:, 1], q, q))
                    got = shape.lowest(p[:, 0], p[:, 1], a_, b_)
                    both = np.isfinite(fine) & np.isfinite(got)
                    self.assertGreater(both.sum(), 100)
                    self.assertLess(np.abs(fine[both] - got[both]).max(), 0.06 if t.kind == "ball" else 0.003)
                    self.assertTrue((got[both] <= fine[both] + 5e-4).all())
                    self.assertLess((np.isfinite(fine) != np.isfinite(got)).sum(), 5)

    def test_arcs_go_round_the_right_way(self):
        t = tool("flat", 2.0)
        quarter = {"ccw": Move("ccw", 20, 30, -2, 500, -10, 0), "cw": Move("cw", 20, 30, -2, 500, -10, 0)}
        for kind, share in (("ccw", 0.25), ("cw", 0.75)):
            with self.subTest(kind):
                moves = Toolpath("op", [Move("rapid", 30, 20, SAFE), Move("feed", 30, 20, -2, 300), quarter[kind],
                                        Move("rapid", 20, 30, SAFE)])
                self.assertAlmostEqual(self.taken(t, moves), 2 * (share * 2 * math.pi * 10 * 2 + math.pi), delta=1.2)
        whole = Toolpath("op", [Move("rapid", 30, 20, SAFE), Move("feed", 30, 20, -2, 300), Move("cw", 30, 20, -2, 500, -10, 0)])
        self.assertAlmostEqual(self.taken(t, whole), 2 * 2 * math.pi * 10 * 2, delta=1.2)


class TwoSides(unittest.TestCase):
    """A 40×30×10 part in a 40×30×12 block: a pocket from above, another from below that meets nothing, and a through hole."""
    block = box(0, 0, -11, 40, 30, 1)
    part = box(0, 0, -10, 40, 30, 0) - box(5, 5, -4, 20, 25, 1) - box(25, 5, -11, 35, 25, -7) - cylinder(22.5, 15, -11, 1, 3)
    first = setup((40, 30, 12), matrix=[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, -1], [0, 0, 0, 1]])
    second = setup((40, 30, 11), "s2", 2, (0, 0, -1), [[1, 0, 0, 0], [0, -1, 0, 30], [0, 0, -1, -11], [0, 0, 0, 1]])

    def rows(self, x0, y0, x1, y1, z, r=3.0):
        moves = [("r", x0 + r, y0 + r, SAFE), ("f", x0 + r, y0 + r, z)]
        for k, y in enumerate(np.linspace(y0 + r, y1 - r, math.ceil((y1 - y0) / 4))):
            moves += [("f", x0 + r if k % 2 == 0 else x1 - r, y, z), ("f", x1 - r if k % 2 == 0 else x0 + r, y, z)]
        return path(*moves, ("f", x0 + r, y1 - r, z), ("f", x0 + r, y0 + r, z), ("f", x1 - r, y0 + r, z), ("f", x1 - r, y1 - r, z),
                    ("r", x1 - r, y1 - r, SAFE))

    def test_what_is_left_of_the_first_goes_on_to_the_second(self):
        t, d = tool(), tool("drill", 3.0, tip_angle_deg=118)
        sim = S.Simulator([self.first, self.second], self.part, self.block, [t, d])
        mill = {"entry": "plunge"}
        checks = sim.run(operation("face", t, 0, -1, **mill), self.rows(-6, -6, 46, 36, -1))
        checks += sim.run(operation("rough", t, -1, -5, **mill), self.rows(5, 5, 20, 25, -5))
        checks += sim.run(operation("drill", d, -1, -11), path(("r", 22.5, 15, SAFE), ("f", 22.5, 15, -11.95), ("r", 22.5, 15, SAFE)))
        self.assertEqual(checks, [])
        self.assertAlmostEqual(sim.state("s1").volume(), 40 * 30 * 11 - 4 * (15 * 20 - (4 - math.pi) * 9) - math.pi * 1.5 ** 2 * 6,
                               delta=60)

        # from the other side the pocket is not seen, but the hole, which comes out, is
        checks = sim.run(operation("face", t, 0, -1, "s2", **mill), self.rows(-6, -6, 46, 36, -1))
        checks += sim.run(operation("rough", t, -1, -4, "s2", **mill), self.rows(25, 5, 35, 25, -4))
        self.assertEqual(checks, [])
        self.assertEqual(len([c for c in sim.leftover() if c.value_mm]), 8)                          # the corners of the two pockets
        self.assertAlmostEqual(sim.leftover_max_mm, 0.88, delta=0.15)
        corners = (4 - math.pi) * 9 * (4 + 3)
        self.assertAlmostEqual(sim.remaining_volume() - self.part.volume(), corners, delta=2.5)
        self.assertAlmostEqual(sim.state("s2").volume(), sim.remaining_volume(), delta=0.005 * self.part.volume())

    def test_a_rapid_where_the_first_setup_has_already_cut_is_free_and_elsewhere_is_not(self):
        t = tool("flat", 2.0)
        part = self.part - box(5, 5, -11, 20, 25, 1)
        sim = S.Simulator([self.first, self.second], part, self.block, [t, tool()])
        sim.run(operation("rough", tool(), 0, -11.9, entry="plunge"), self.rows(5, 5, 20, 25, -12))
        down = lambda x, y: path(("r", x, y, SAFE), ("r", x, y, -8), ("r", x, y, SAFE))     # noqa: E731
        self.assertEqual(codes(sim.run(operation("rough", t, 0, -9, "s2"), down(12, 15))), [])
        self.assertIn("rapid_in_material", codes(sim.run(operation("rough", t, 0, -9, "s2"), down(30, 15))))

    def test_what_is_cut_down_to_where_the_first_setup_got_is_not_there(self):
        """3 mm of material over the pocket of the other side: neither deeper than that nor, after it, in the way of anything."""
        t, part = tool(), self.part - box(5, 5, -11, 20, 25, 1)
        sim = S.Simulator([self.first, self.second], part, self.block, [t])
        sim.run(operation("rough", t, 0, -9, entry="plunge"), self.rows(5, 5, 20, 25, -9))
        op = operation("rough", t, 0, -8, "s2", entry="plunge", ap_mm=3.0)
        self.assertEqual(sim.run(op, path(("r", 12, -5, SAFE), ("r", 12, -5, 0.5), ("f", 12, 8, 0.5), ("f", 12, 8, -6), ("f", 12, 20, -6),
                                          ("r", 12, 20, SAFE))), [])
        self.assertEqual(sim.seen("s2").above(-7).intersection(shapely.box(10, 10, 14, 18)).area, 0)
        self.assertEqual(sim.run(op, path(("r", 12, 12, SAFE), ("r", 12, 12, -7.5), ("r", 12, 18, -7.5), ("r", 12, 18, SAFE))), [])

    def test_a_zero_that_is_not_on_the_material(self):
        t = tool()
        sim = S.Simulator([self.first, self.second], self.part, self.block, [t])
        sim.run(operation("face", t, 0, -1), Toolpath("op", []))
        high = self.second.matrix[2][3]
        self.assertEqual(high, -11)
        wrong = setup((40, 30, 10), "s2", 2, (0, 0, -1), [[1, 0, 0, 0], [0, -1, 0, 30], [0, 0, -1, -10], [0, 0, 0, 1]])
        sim = S.Simulator([self.first, wrong], self.part, self.block, [t])
        sim.run(operation("face", t, 0, -1), Toolpath("op", []))
        sim.seen("s2")                                           # to ask before does not make it go unsaid
        checks = sim.run(operation("face", t, 0, -1, "s2"), Toolpath("op", []))
        self.assertEqual(codes(checks), ["stock_differs"])
        self.assertAlmostEqual(checks[0].value_mm, 1.0, places=3)

    def test_a_setup_does_not_come_back(self):
        t = tool()
        sim = S.Simulator([self.first, self.second], self.part, self.block, [t])
        sim.run(operation("face", t, 0, -1, "s2"), Toolpath("op", []))
        with self.assertRaises(ValueError):
            sim.run(operation("face", t, 0, -1), Toolpath("op", []))

    def test_a_setup_on_its_side(self):
        """The front face up: a slot across what the first setup left."""
        block = box(0, 0, -20, 40, 30, 0)
        part = block - box(-1, 10, -5, 41, 20, 1) - box(15, -1, -15, 25, 31, -8)
        first = setup((40, 30, 20))
        side = setup((40, 20, 30), "s2", 2, (0, -1, 0), [[1, 0, 0, 0], [0, 0, 1, 20], [0, -1, 0, 0], [0, 0, 0, 1]])
        t = tool("flat", 10.0, flute_length_mm=40.0, stickout_mm=50.0)
        t7 = tool("flat", 7.0, flute_length_mm=40.0, stickout_mm=50.0)
        sim = S.Simulator([first, side], part, block, [t, t7])
        self.assertEqual(sim.run(operation("rough", t, 0, -5), slot(-5, 15, -6, 46)), [])
        passes = path(("r", 18.5, 8.5, SAFE), ("f", 18.5, 8.5, -30), ("f", 21.5, 8.5, -30), ("r", 21.5, 8.5, SAFE))
        self.assertEqual(codes(sim.run(operation("rough", t7, 0, -30, "s2", entry="plunge"), passes)), [])
        self.assertAlmostEqual(sim.remaining_volume() - part.volume(), 30 * (4 - math.pi) * 3.5 ** 2, delta=12)
        self.assertAlmostEqual(sim.state("s2").volume(), sim.remaining_volume(), delta=0.01 * part.volume())
        self.assertAlmostEqual(sim.leftover_max_mm if sim.leftover() else 0, 1.02, delta=0.2)

    def test_a_hole_from_the_side_leaves_nothing(self):
        """Into a face that another setup cut: seen from the side, where that face is, is only known to half a point of the grid. Beside a
        hole that is 0.01 mm narrow, that is still a skin, not a piece as high as the hole is deep."""
        block, first = box(0, 0, -20, 60, 43, 0), setup((60, 43, 20))
        side = setup((60, 20, 40), "s2", 2, (0, -1, 0), [[1, 0, 0, 0], [0, 0, 1, 20], [0, -1, 0, 3], [0, 0, 0, 1]])
        mill = tool("flat", 10.0, flute_length_mm=40.0, stickout_mm=50.0)
        for d, deep, short in ((4.5, 5.0, 0.0), (5.0, 5.0, 0.0), (12.0, 6.0, 0.0), (5.0, 5.0, 0.4)):
            with self.subTest(d=d, short=short):
                t = tool("flat", d - 0.02, flute_length_mm=40.0, stickout_mm=50.0)
                part = box(0, 3, -20, 60, 43, 0) - cylinder(30, 0, 0, deep, d).rotate((-90, 0, 0)).translate((0, 3, -10))
                sim = S.Simulator([first, side], part, block, [mill, t], cell=0.11)
                sim.run(operation("contour_finish", mill, 0, -20), slot(-20, -2, -6, 66))
                sim.run(operation("bore", t, 0, -deep, "s2", entry="plunge"),
                        path(("r", 30, 10, SAFE), ("f", 30, 10, short - deep), ("r", 30, 10, SAFE)))
                left = [c.value_mm for c in sim.leftover() if c.code == "leftover"]
                self.assertEqual(len(left), 1 if short else 0, left)
                if short:
                    self.assertAlmostEqual(left[0], short, delta=0.05)


class CutOut(unittest.TestCase):
    block = box(0, 0, -5, 60, 50, 0)
    part = box(10, 10, -5, 50, 40, 0)

    def laps(self, tab):
        moves = [("r", 8.5, 8.5, SAFE)]
        for z in (-2, -4, -5.4):
            over = lambda x, a, b: [("f", x, a, z), ("f", x, a, max(z, -5 + tab)), ("f", x, b, max(z, -5 + tab)), ("f", x, b, z)] if tab else []
            moves += [("f", 8.5, 8.5, z), *over(8.5, 20, 27), ("f", 8.5, 41.5, z), ("f", 51.5, 41.5, z), *over(51.5, 27, 20),
                      ("f", 51.5, 8.5, z), ("f", 8.5, 8.5, z)]
        return path(*moves, ("r", 8.5, 8.5, SAFE))

    def run_cut(self, tabs, tab):
        t = tool("flat", 3.0)
        sim = S.Simulator([setup((60, 50, 5), holding="tabs")], self.part, self.block, [t])
        return sim, sim.run(operation("cutout", t, 0, -5.4, entry="plunge", tabs=tabs), self.laps(tab))

    def test_the_frame_does_not_count_and_the_tabs_are_said(self):
        sim, checks = self.run_cut({"count": 2, "width_mm": 4, "height_mm": 1.5}, 1.5)
        self.assertEqual(checks, [])
        left = sim.leftover()
        self.assertEqual([(c.code, c.level) for c in left], [("tabs_left", "info")])
        self.assertAlmostEqual(left[0].value_mm, 1.5, places=2)
        self.assertEqual(sim.leftover_max_mm, 0)

    def test_without_tabs(self):
        sim, checks = self.run_cut(None, 0)
        self.assertEqual((checks, sim.leftover()), ([], []))
        kerf = (40 + 30) * 2 * 3 + math.pi * 9 - (4 - math.pi) * 2.25                       # outer corners rounded by the tool
        self.assertAlmostEqual(sim.remaining_volume(), 60 * 50 * 5 - 5 * kerf, delta=40)


class Held(unittest.TestCase):
    """Whether there is still something for the jaws and the clamps to hold, and whether a piece has come loose."""
    block = box(0, 0, -20, 60, 40, 0)
    part = box(5, 5, -16, 55, 35, -1)
    jaws = [[-10, -15, -20, 70, 0, -15], [-10, 40, -20, 70, 55, -15]]

    def simulator(self, *setups, part=None, block=None):
        return S.Simulator(list(setups), part or self.part, block or self.block, [tool()], cell=0.2)

    def said(self, checks) -> list:
        return [(c.code, c.level) for c in checks if c.code in ("grip_gone", "loose_piece")]

    def touch_off(self, sim, setup="s1"):
        return sim.run(operation("face", tool(), 0, -1, setup), path(("r", 30, 20, SAFE), ("r", 31, 20, SAFE)))

    def test_in_the_jaws(self):
        for name, jaws, said in (("held", self.jaws, []),
                                 ("one of them does not get to it", [self.jaws[0], [-10, 41, -20, 70, 55, -15]], [("grip_gone", "error")]),
                                 ("beside it", [[-40, -15, -20, -2, 0, -15], [-40, 40, -20, -2, 55, -15]], [("grip_gone", "error")])):
            with self.subTest(name):
                sim = self.simulator(setup((60, 40, 20), grip_mm=5.0, keepout=jaws))
                self.assertEqual(self.said(self.touch_off(sim)), said)
                self.assertEqual(self.said(self.touch_off(sim)), [])                       # once is enough

    def test_what_the_first_setup_cut_is_not_held_in_the_second(self):
        """The outline is done down to 16 mm; turned over, the jaws have to go to the part, not to where the block was."""
        over = [[1, 0, 0, 0], [0, -1, 0, 40], [0, 0, -1, -20], [0, 0, 0, 1]]
        lap = path(("r", 2, 2, SAFE), *[("f", x, y, z) for z in (-8, -16.5) for x, y in ((2, 2), (58, 2), (58, 38), (2, 38), (2, 2))],
                   ("r", 2, 2, SAFE))
        for y0, y1, said in ((5, 35, []), (0, 40, [("grip_gone", "error")])):
            with self.subTest(y0):
                jaws = [[-10, y0 - 15, -20, 70, y0, -10], [-10, y1, -20, 70, y1 + 15, -10]]
                sim = self.simulator(setup((60, 40, 20), grip_mm=3.0),
                                     setup((60, 40, 20), "s2", 2, (0, 0, -1), over, grip_mm=10.0, keepout=jaws))
                self.assertEqual(self.said(sim.run(operation("rough", tool(), 0, -16.5, entry="plunge"), lap)), [])
                self.assertEqual(self.said(self.touch_off(sim, "s2")), said)

    def test_with_blocks_beside_a_thin_wall(self):
        """The jaw holds the block, and the block the wall. With the block in the other gap, or low, nothing holds the wall by one side."""
        wall = box(0, 18, -20, 60, 22, 0)
        jaws = [[-10, -15, -20, 70, 0, -10], [-10, 22, -20, 70, 37, -10]]
        gone = [("grip_gone", "error")]
        for block, said in (([5, 0, -20, 55, 18, -10], []), ([5, 0, -20, 55, 17, -10], gone), (None, gone)):
            with self.subTest(block):
                keepout = [*jaws, *([block] if block else [])]
                sim = self.simulator(setup((60, 40, 20)), setup((60, 40, 20), "s2", 2, (0, 0, 1), np.eye(4).tolist(), grip_mm=10.0,
                                                                keepout=keepout), part=wall)
                rows = [("r", -5, 0, SAFE)] + [p for y in (*np.arange(0, 15, 4), 15, *np.arange(25, 41, 4)) for p in
                                               (("r", -5, y, SAFE), ("f", -5, y, -20), ("f", 65, y, -20), ("r", 65, y, SAFE))]
                sim.run(operation("rough", tool(), 0, -20), path(*rows))
                self.assertEqual(self.said(self.touch_off(sim, "s2")), said)

    def test_under_the_clamps(self):
        clamps = [[0, 0, 0, 20, 12, 12], [40, 28, 0, 60, 40, 12]]
        cut_under = path(("r", 63, 36, SAFE), ("f", 63, 36, -2), ("f", 38, 36, -2), ("f", 38, 32, -2), ("f", 63, 32, -2),
                         ("r", 63, 32, SAFE),
                         ("r", 63, 39, SAFE), ("f", 63, 39, -2), ("f", 38, 39, -2), ("r", 38, 39, SAFE))
        sim = self.simulator(setup((60, 40, 20), holding="clamps", keepout=clamps))
        self.assertEqual(self.said(self.touch_off(sim)), [])
        checks = sim.run(operation("rough", tool(), 0, -2), cut_under)
        self.assertEqual(self.said(checks), [("grip_gone", "error")])
        at = next(c.at for c in checks if c.code == "grip_gone")
        self.assertTrue(40 <= at[0] <= 60 and 28 <= at[1] <= 40)
        sim = self.simulator(setup((60, 40, 20), holding="clamps", keepout=[[-30, 0, 0, -2, 12, 12]]))
        self.assertEqual(self.said(self.touch_off(sim)), [("grip_gone", "error")])

    def around(self, x0, y0, x1, y1, z, tab=None):
        """A lap, as wide as the tool, around a rectangle; `tab`: over it, at that height, along part of the first side."""
        way = [("f", x0 - 3, y0 - 3, z)]
        if tab is not None:
            way += [("f", x0 + 4, y0 - 3, z), ("f", x0 + 4, y0 - 3, tab), ("f", x0 + 14, y0 - 3, tab), ("f", x0 + 14, y0 - 3, z)]
        return path(("r", x0 - 3, y0 - 3, SAFE), *way, ("f", x1 + 3, y0 - 3, z), ("f", x1 + 3, y1 + 3, z), ("f", x0 - 3, y1 + 3, z),
                    ("f", x0 - 3, y0 - 3, z), ("r", x0 - 3, y0 - 3, SAFE))

    def test_a_piece_that_comes_loose(self):
        """Cut out all around: the part, an error; a bit of waste, a warning that says where and how big; with a tab, nothing."""
        block, part = box(0, 0, -5, 80, 60, 0), box(15, 15, -5, 65, 45, 0) - box(24, 22, -6, 50, 38, 1)
        screws = [[0, 0, 0, 8, 8, 4], [72, 52, 0, 80, 60, 4]]
        for name, moves, said in (("the part", self.around(15, 15, 65, 45, -5.3), [("loose_piece", "error")]),
                                  ("with a tab", self.around(15, 15, 65, 45, -5.3, -4), []),
                                  ("not to the bottom", self.around(15, 15, 65, 45, -4.9), []),
                                  ("the middle", self.around(30, 28, 44, 32, -5.3), [("loose_piece", "warning")]),
                                  ("a crumb", self.around(36.5, 29.6, 37.5, 30.4, -5.3), [])):
            for holding in ("clamps", "tabs"):
                with self.subTest(name, holding=holding):
                    sim = self.simulator(setup((80, 60, 5), holding=holding, keepout=screws), part=part, block=block)
                    checks = sim.run(operation("rough", tool(), 0, -5.3, entry="plunge"), moves)
                    self.assertEqual(self.said(checks), said)
                    if name == "the middle":
                        c = next(c for c in checks if c.code == "loose_piece")
                        self.assertTrue(30 < c.at[0] < 44 and 28 < c.at[1] < 32)
                        self.assertIn("14", c.text.es)
                    self.assertEqual(self.said(self.touch_off(sim)), [])                   # and it is not said again
        sim = self.simulator(setup((80, 60, 5), holding="vacuum"), part=part, block=block)
        self.assertEqual(self.said(sim.run(operation("cutout", tool(), 0, -5.3, entry="plunge"), self.around(15, 15, 65, 45, -5.3))), [])

    def test_tabs_that_do_not_hold_the_part(self):
        """They are counted where they join the part to the frame, not where the step says: a part hangs from none, from one or from one side.
        What the step meant to leave does not matter, nor how high the part is there, if the tab is at its height."""
        block, part, screws = box(0, 0, -8, 80, 60, 0), box(15, 15, -8, 65, 45, -4), [[0, 0, 0, 8, 8, 4], [72, 52, 0, 80, 60, 4]]
        high = box(15, 15, -8, 30, 45, -4) + box(15, 15, -4, 65, 45, 0)                # beyond x = 30 it does not get to the bottom
        sides = {"left": (12, 26, 12, 34), "right": (68, 34, 68, 26), "left again": (12, 36, 12, 43), "front": (40, 12, 30, 12)}
        corners = [(12, 12), (12, 48), (68, 48), (68, 12), (12, 12)]

        def lap(tabs, z, tops):
            out = [("f", 12, 12, z)]
            for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
                here = [(sides[t], tops[t]) for t in tabs if all(min(x0, x1) <= sides[t][k] <= max(x0, x1) and
                                                                 min(y0, y1) <= sides[t][k + 1] <= max(y0, y1) for k in (0, 2))]
                for (xa, ya, xb, yb), top in here:
                    out += [("f", xa, ya, z), ("f", xa, ya, max(z, top)), ("f", xb, yb, max(z, top)), ("f", xb, yb, z)]
                out.append(("f", x1, y1, z))
            return out
        for name, part_, tabs, tops, said in (
                ("one", part, ["left"], {}, [("tabs_do_not_hold", "error", 1)]),
                ("none", part, [], {}, [("tabs_do_not_hold", "error", 0)]),
                ("one side", part, ["left", "left again"], {}, [("tabs_do_not_hold", "error", 2)]),
                ("two sides", part, ["left", "right"], {}, []),
                ("three", part, ["left", "right", "front"], {}, []),
                ("under the part", high, ["left", "right"], {}, [("tabs_do_not_hold", "error", 1)]),
                ("at its height", high, ["left", "right"], {"right": -2.5}, []),
                ("one under it", high, ["left", "right", "front"], {"front": -2.5}, [("tabs_do_not_hold", "error", 2)])):
            with self.subTest(name):
                below = box(0, 0, -8, 80, 60, 0)
                over = [[1, 0, 0, 0], [0, -1, 0, 60], [0, 0, -1, -8], [0, 0, 0, 1]]
                sim = self.simulator(setup((80, 60, 8), "s0", 1, (0, 0, -1), over, holding="tabs", keepout=screws),
                                     setup((80, 60, 8), "s1", 2, holding="tabs", keepout=screws), part=part_, block=below)
                if part_ is high:                            # what is under the part, and the cut around it, from the other side
                    rows = [("r", 34, -5, SAFE)] + [p for x in (*np.arange(34, 71, 4), 71) for p in
                                                    (("r", x, 8, SAFE), ("f", x, 8, -4), ("f", x, 52, -4), ("r", x, 52, SAFE))]
                    sim.run(operation("rough", tool(), 0, -4, "s0", entry="plunge"), path(*rows))
                tops = {t: tops.get(t, -6.5) for t in sides}
                moves = [p for z in (-1, -2.5, -4, -5.5, -8.3) for p in lap(tabs, z, tops)]
                op = operation("cutout", tool(), 0, -8.3, entry="plunge", tabs={"count": 4, "width_mm": 4, "height_mm": 1.5})
                checks = sim.run(op, path(("r", 12, 12, SAFE), *moves, ("r", 12, 12, SAFE)))
                self.assertEqual([(c.code, c.level, c.value_mm) for c in checks if c.code in ("tabs_do_not_hold", "loose_piece")], said)
                if not said:                                 # and they are tabs, however high they are
                    self.assertEqual([c.code for c in sim.leftover() if c.code == "tabs_left"], ["tabs_left"])

    def test_a_piece_cut_apart_between_the_two_sides(self):
        """A groove half way from each face, one on the other or just beside it: they cut it in two in the second setup, and then there is
        no column with nothing. With something left between them, not."""
        over = [[1, 0, 0, 0], [0, -1, 0, 60], [0, 0, -1, -5], [0, 0, 0, 1]]
        block, part, screws = box(0, 0, -5, 80, 60, 0), box(5, 5, -5, 15, 55, 0), [[0, 0, 0, 8, 8, 4], [0, 52, 0, 8, 60, 4]]
        loose = [("loose_piece", "warning")]
        for x, z, said in ((27, -2.5, loose), (21, -2.5, loose), (21, -1.8, []), (20, -2.5, [])):
            with self.subTest(x=x, z=z):
                sim = self.simulator(setup((80, 60, 5), holding="clamps", keepout=screws),
                                     setup((80, 60, 5), "s2", 2, (0, 0, -1), over, holding="clamps", keepout=screws),
                                     part=part, block=block)
                for name, x1, z1, now in (("s1", 27, -3, []), ("s2", x, z, said)):
                    groove = path(("r", x1, -5, SAFE), ("f", x1, -5, z1), ("f", x1, 65, z1), ("r", x1, 65, SAFE))
                    checks = sim.run(operation("rough", tool(), 0, z1, name, entry="plunge"), groove)
                    self.assertEqual(self.said(checks), now)


class Threads(unittest.TestCase):
    def test_a_tapped_hole_is_neither_a_cut_into_the_part_nor_left_over(self):
        block = box(0, 0, -10, 20, 20, 0)
        for drawn, manual in ((2.5, False), (3.0, True)):
            with self.subTest(drawn=drawn):
                part = block - cylinder(10, 10, -11, 1, drawn)
                drill, tap = tool("drill", 2.5, tip_angle_deg=118), tool("tap", 3.0, thread="M3")
                sim = S.Simulator([setup((20, 20, 10), holding="clamps")], part, block, [drill, tap])
                down = path(("r", 10, 10, SAFE), ("f", 10, 10, -11), ("r", 10, 10, SAFE))
                holes = [{"id": "h1", "x": 10, "y": 10, "z_top": 0, "z_bottom": -10, "d_mm": drawn, "through": True}]
                self.assertEqual(codes(sim.run(operation("drill", drill, 0, -10, holes=holes), down)), [])
                tapping = Toolpath("op", []) if manual else path(("r", 10, 10, SAFE), ("f", 10, 10, -10), ("f", 10, 10, SAFE))
                self.assertEqual(codes(sim.run(operation("tap", tap, 0, -10, holes=holes, manual=manual), tapping)), [])
                self.assertEqual(sim.leftover(), [])

    def test_a_tap_or_a_reamer_where_there_is_no_hole(self):
        """Nothing drilled, only spotted, or drilled less deep than it goes: it breaks."""
        block = box(0, 0, -10, 20, 20, 0)
        drill, spot = tool("drill", 2.5, tip_angle_deg=118), tool("spot", 6.0, tip_angle_deg=90)
        holes = [{"id": "h1", "x": 10, "y": 10, "z_top": 0, "z_bottom": -6, "d_mm": 2.6, "through": False}]
        down = lambda z: path(("r", 10, 10, SAFE), ("f", 10, 10, z), ("f", 10, 10, SAFE))
        for t, kind in ((tool("tap", 3.0, thread="M3"), "tap"), (tool("reamer", 2.6), "ream")):
            for before, z, said in ((drill, -7, []), (None, 0, ["plunge"]), (spot, -1.2, ["plunge"]), (drill, -4, ["plunge"])):
                with self.subTest(kind, before=before and before.id, z=z):
                    part = block - cylinder(10, 10, -7, 1, 2.6)
                    sim = S.Simulator([setup((20, 20, 10), holding="clamps")], part, block, [drill, spot, t])
                    if before:
                        sim.run(operation(before.kind, before, 0, z, holes=holes), down(z))
                    self.assertEqual(codes(sim.run(operation(kind, t, 0, -6, holes=holes), down(-6))), said)


class Touch(unittest.TestCase):
    """Where Z is touched off with the next tool: from that height hangs how deep all the rest of the file goes."""
    block = box(0, 0, -10, 60, 40, 0)
    part = box(5, 5, -10, 55, 35, -1)

    def simulator(self, part=None, block=None, **more):
        return S.Simulator([setup((60, 40, 10), **more)], part or self.part, block or self.block, [tool()], cell=0.2)

    def pass_over(self, sim, z, y0=-1.0, y1=41.0):
        rows = [p for y in np.arange(y0, y1 + 0.1, 5) for p in (("r", -5, y, SAFE), ("f", -5, y, z), ("f", 65, y, z), ("r", 65, y, SAFE))]
        self.assertEqual(codes(sim.run(operation("face", tool(), 0, z), path(*rows))), [])

    def test_the_block_untouched(self):
        got = self.simulator().touch("s1", tool())
        self.assertEqual(got["z_mm"], 0.0)
        self.assertAlmostEqual(got["flat_mm"], 40, delta=0.5)
        self.assertAlmostEqual(math.hypot(got["x"] - 30, got["y"] - 20), 0, delta=0.5)

    def test_faced(self):
        for z in (-1.0, -0.5, -0.8637):
            with self.subTest(z):
                sim = self.simulator()
                self.pass_over(sim, z)
                self.assertEqual(sim.touch("s1", tool())["z_mm"], z)

    def test_faced_only_in_part_the_highest_is_what_is_left_raw(self):
        sim = self.simulator()
        self.pass_over(sim, -1.0, y1=14.0)                       # to y = 17
        got = sim.touch("s1", tool())
        self.assertEqual(got["z_mm"], 0.0)
        self.assertAlmostEqual(got["y"], 28.5, delta=0.4)
        self.assertAlmostEqual(got["flat_mm"], 23, delta=0.7)
        narrow = self.simulator()
        self.pass_over(narrow, -1.0, y1=29.0)                    # 8 mm of raw block are left
        self.assertEqual(narrow.touch("s1", tool("flat", 5.0))["z_mm"], 0.0)
        self.assertEqual(narrow.touch("s1", tool("flat", 7.0))["z_mm"], -1.0)

    def test_everything_above_is_gone(self):
        part = box(5, 5, -10, 55, 35, -6) + box(28, 5, -10, 30, 35, -1)
        sim = self.simulator(part)
        moves = [p for x0, x1 in ((-5, 25), (33, 65)) for y in np.arange(-1, 41.1, 5)
                 for p in (("r", x0, y, SAFE), ("f", x0, y, -5.9), ("f", x1, y, -5.9), ("r", x1, y, SAFE))]
        self.assertEqual(codes(sim.run(operation("rough", tool(), 0, -6), path(*moves))), [])
        got = sim.touch("s1", tool())                            # on top there is only a rib, narrower than the tool
        self.assertEqual(got["z_mm"], -5.9)
        self.assertTrue(got["x"] < 24 or got["x"] > 34)
        self.assertIsNone(sim.touch("s1", tool("face_mill", 60.0)))

    def test_what_is_beside_does_not_let_a_short_tool_down(self):
        part = box(5, 5, -10, 55, 35, -6) + box(5, 24, -10, 55, 26, -1)
        sim = self.simulator(part)
        for y0, y1 in ((-1, 20), (30, 41)):
            rows = [p for y in (*np.arange(y0, y1, 5), y1) for p in (("r", -5, y, SAFE), ("f", -5, y, -6), ("f", 65, y, -6),
                                                                     ("r", 65, y, SAFE))]
            self.assertEqual(codes(sim.run(operation("rough", tool(), 0, -6), path(*rows))), [])
        # a rib from y = 23 to 27, and the floor on both sides
        self.assertEqual(sim.touch("s1", tool("flat", 3.0))["z_mm"], -6)
        near = sim.touch("s1", tool("flat", 3.0, stickout_mm=4.0, flute_length_mm=3.0))
        self.assertLess(near["y"], 23 - 17)
        self.assertLess(sim.touch("s1", tool("flat", 3.0, flute_length_mm=3.0, shank_d_mm=40.0))["y"], 23 - 20)
        self.assertIsNone(sim.touch("s1", tool("flat", 3.0, flute_length_mm=3.0, shank_d_mm=44.0)))

    def test_away_from_the_clamps(self):
        clamps = [[-10, -5, 0, 40, 45, 8]]
        got = self.simulator(holding="clamps", keepout=clamps).touch("s1", tool())
        self.assertGreaterEqual(got["x"], 44)
        thin = self.simulator(holding="clamps", keepout=clamps).touch("s1", tool("flat", 6.0, stickout_mm=6.0, holder_d_mm=26.0))
        self.assertGreaterEqual(thin["x"], 54)
        self.assertIsNone(self.simulator(holding="clamps", keepout=clamps).touch("s1", tool("flat", 6.0, stickout_mm=6.0)))
        self.assertIsNone(self.simulator(holding="clamps", keepout=[[-10, -5, 0, 55, 45, 8]]).touch("s1", tool()))

    def test_a_pointed_tool_only_needs_room_for_its_tip(self):
        """The edge of a plate 4 mm thick, on its side, with the jaws well under it."""
        block, plate = box(0, 0, -30, 26, 4, 0), box(1, 0, -30, 25, 4, 0)
        jaws = [[-20, -30, -30, 46, 0, -8], [-20, 4, -30, 46, 34, -8]]
        sim = S.Simulator([setup((26, 4, 30), grip_mm=22.0, keepout=jaws)], plate, block, [tool()], cell=0.1)
        for t in (tool("spot", 6.0, tip_angle_deg=90), tool("drill", 2.5, tip_angle_deg=118), tool("ball", 6.0), tool("chamfer", 6.0)):
            got = sim.touch("s1", t)
            self.assertEqual((got["z_mm"], round(got["y"])), (0.0, 2), t.kind)
            self.assertAlmostEqual(got["flat_mm"], 4, delta=0.3)
        for t in (tool("flat", 6.0), tool("flat", 6.0, corner_radius_mm=1.0), tool("reamer", 3.0), tool("tap", 3.0)):
            self.assertIsNone(sim.touch("s1", t), t.kind)
        self.assertEqual(sim.touch("s1", tool("flat", 1.5))["z_mm"], 0.0)

    def test_the_body_of_a_pointed_tool_keeps_away_from_what_is_higher(self):
        """A step 4 mm wide beside a wall: the tip has room, a body of 6 mm does not; one of 1.5 mm, yes."""
        part = box(0, 0, -10, 60, 20, 0) + box(0, 20, -10, 60, 24, -5)
        sim = self.simulator(part)
        rows = [p for y in (23, 27, 32, 37, 41) for p in (("r", -5, y, SAFE), ("f", -5, y, -5), ("f", 65, y, -5), ("r", 65, y, SAFE))]
        self.assertEqual(codes(sim.run(operation("rough", tool(), 0, -5), path(*rows))), [])
        rows = [p for y in (27, 32, 37, 41) for p in (("r", -5, y, SAFE), ("f", -5, y, -10), ("f", 65, y, -10), ("r", 65, y, SAFE))]
        sim.run(operation("rough", tool(), 0, -10), path(*rows))
        rows = [p for y in (0, 5, 10, 15, 17) for p in (("r", -5, y, SAFE), ("f", -5, y, -0.5), ("f", 65, y, -0.5), ("r", 65, y, SAFE))]
        sim.run(operation("face", tool(), 0, -0.5), path(*rows))
        high = sim.touch("s1", tool("spot", 6.0))
        self.assertEqual(high["z_mm"], -0.5)
        field = sim.fields["s1"]
        field.h[field.h > -4] = np.where(np.indices(field.h.shape)[0][field.h > -4] % 2, -0.5, -0.7)        # nothing flat up there now
        self.assertIsNone(sim.touch("s1", tool("spot", 6.0)))
        self.assertEqual(sim.touch("s1", tool("drill", 1.5))["z_mm"], -5.0)

    def test_not_over_what_ends_up_loose(self):
        """A big window in the part: what is over it is as high as the rest, and wider, but it is going away."""
        got = self.simulator(box(2, 2, -10, 58, 38, 0) - box(20, 5, -11, 55, 35, 1)).touch("s1", tool())
        self.assertLess(got["x"], 16.5)
        self.assertEqual(got["z_mm"], 0)

    def test_after_cutting_the_part_out(self):
        part = box(10, 10, -10, 26, 30, 0)
        lap = [("r", 7, 7, SAFE), ("f", 7, 7, -10.5), ("f", 7, 33, -10.5), ("f", 29, 33, -10.5), ("f", 29, 7, -10.5), ("f", 7, 7, -10.5),
               ("r", 7, 7, SAFE)]
        tabbed = [*lap[:2], ("f", 7, 15, -10.5), ("f", 7, 15, -9), ("f", 7, 24, -9), ("f", 7, 24, -10.5), *lap[2:4],
                  ("f", 29, 24, -10.5), ("f", 29, 24, -9), ("f", 29, 15, -9), ("f", 29, 15, -10.5), *lap[4:]]
        for holding, tabs, moves, there in (("tabs", {"count": 2, "width_mm": 3, "height_mm": 1.0}, tabbed, True),
                                            ("clamps", None, lap, False),
                                            ("vacuum", None, lap, True)):
            with self.subTest(holding):
                sim = self.simulator(part, holding=holding)
                self.assertIsNotNone(sim.touch("s1", tool()))
                self.assertEqual(codes(sim.run(operation("cutout", tool(), 0, -10.5, entry="plunge", tabs=tabs), path(*moves))), [])
                got = sim.touch("s1", tool())
                self.assertEqual(got is not None, there)
                if there:
                    self.assertTrue(14 <= got["x"] <= 22 and 14 <= got["y"] <= 26)
                    self.assertEqual(got["z_mm"], 0)

    def test_a_piece_already_apart(self):
        """The wider half of the block, cut off from the one with the part by a groove right through."""
        sim = self.simulator(box(5, 5, -10, 20, 35, 0), holding="clamps")
        sim.run(operation("rough", tool(), 0, -10.5), path(("r", 25, -5, SAFE), ("r", 25, -5, -10.5), ("f", 25, 45, -10.5),
                                                           ("r", 25, 45, SAFE)))
        self.assertLess(sim.touch("s1", tool())["x"], 18.1)

    def test_in_the_second_setup(self):
        second = setup((60, 40, 9), "s2", 2, (0, 0, -1), [[1, 0, 0, 0], [0, -1, 0, 40], [0, 0, -1, -10], [0, 0, 0, 1]])
        sim = S.Simulator([setup((60, 40, 10)), second], box(5, 5, -9, 55, 35, -1), self.block, [tool()], cell=0.2)
        self.pass_over(sim, -1.0)
        self.assertEqual(sim.touch("s2", tool())["z_mm"], 0.0)
        rows = path(*(p for y in np.arange(-1, 41.1, 5) for p in (("r", -5, y, SAFE), ("f", -5, y, -0.25), ("f", 65, y, -0.25),
                                                                  ("r", 65, y, SAFE))))
        self.assertEqual(sim.run(operation("face", tool(), 0, -0.25, "s2"), rows), [])
        self.assertEqual(sim.touch("s2", tool())["z_mm"], -0.25)


class OffTheBoard(unittest.TestCase):
    """A plate cut out of a sheet, and then held on its side: the person has cut the tabs and filed them, and there is no frame."""
    sheet = box(0, 0, -6, 60, 50, 0)
    part = box(10, 10, -6, 50, 40, 0) - Manifold.cylinder(60, 1.5, 1.5, 48).rotate((90, 0, 0)).translate((30, 70, -3))
    side = [[1, 0, 0, -10], [0, 0, 1, 6], [0, -1, 0, 10], [0, 0, 0, 1]]              # what looked at −Y looks up

    def simulator(self, holding="vise"):
        first = setup((60, 50, 6), holding="tabs")
        second = Setup("s2", 2, Text("", ""), (0, -1, 0), self.side, (40, 6, 30), holding, grip_mm=20.0 if holding == "vise" else 0.0)
        return S.Simulator([first, second], self.part, self.sheet, [tool(), tool("drill", 3.0, tip_angle_deg=118, flute_length_mm=40.0)],
                           cell=0.2)

    def cut_out(self, sim, tabs=True):
        lap = [("r", 7, 7, SAFE), ("f", 7, 7, -6.5), ("f", 53, 7, -6.5), ("f", 53, 43, -6.5), ("f", 7, 43, -6.5), ("f", 7, 7, -6.5),
               ("r", 7, 7, SAFE)]
        if tabs:
            lap[5:5] = [("f", 7, 30, -6.5), ("f", 7, 30, -4.5), ("f", 7, 20, -4.5), ("f", 7, 20, -6.5)]
            lap[3:3] = [("f", 53, 20, -6.5), ("f", 53, 20, -4.5), ("f", 53, 30, -4.5), ("f", 53, 30, -6.5)]
        op = operation("cutout", tool(), 0, -6.5, entry="plunge", tabs={"count": 2, "width_mm": 4, "height_mm": 1.5} if tabs else None)
        self.assertEqual(codes(sim.run(op, path(*lap))), [])

    def drill(self, sim):
        t = sim.tools["drill-3"]
        way = path(("r", 20, 3, SAFE), ("f", 20, 3, -9), ("r", 20, 3, SAFE))
        return sim.run(operation("drill", t, 0, -9, "s2", holes=[{"id": "h", "x": 20, "y": 3, "z_top": 0, "z_bottom": -30, "d_mm": 3.0,
                                                                  "through": True}]), way)

    def test_the_next_setup_begins_with_the_part_alone(self):
        for tabs in (True, False):
            with self.subTest(tabs=tabs):
                sim = self.simulator()
                self.cut_out(sim, tabs)
                before = sim.remaining_volume()
                self.assertEqual("tabs_left" in codes(sim.leftover(), "info"), tabs)
                self.assertAlmostEqual(sim.touch("s2", tool("spot", 3.0))["z_mm"], 0.0, delta=0.001)
                self.assertEqual(codes(self.drill(sim)), [])
                self.assertLess(sim.remaining_volume(), before - 5000)
                self.assertAlmostEqual(sim.remaining_volume() - self.part.volume(), math.pi * 1.5 ** 2 * (30 - 9), delta=8)
                self.assertNotIn("tabs_left", codes(sim.leftover(), "info"))
                low, high = np.asarray(sim.state("s2").bounding_box()).reshape(2, 3)
                np.testing.assert_allclose([*low, *high], [0, 0, -30, 40, 6, 0], atol=0.25)

    def test_the_height_of_a_wall_cut_from_another_side_is_that_of_the_cut(self):
        """The points of the grid are 0.2 mm apart: the height comes from the moves."""
        for out in (0.0, 0.043, 0.11):
            with self.subTest(out):
                sim = self.simulator()
                y = 7 - out
                sim.run(operation("cutout", tool(), 0, -6.5, entry="plunge"), path(("r", 7, y, SAFE), ("f", 7, y, -6.5), ("f", 53, y, -6.5),
                        ("f", 53, 43, -6.5), ("f", 7, 43, -6.5), ("f", 7, y, -6.5), ("r", 7, y, SAFE)))
                self.assertAlmostEqual(sim.touch("s2", tool("spot", 3.0))["z_mm"], out, delta=0.001)

    def test_what_was_not_cut_well_is_still_left(self):
        """The cut goes half a millimetre further out than it should on one side: that is not a tab nor the frame."""
        sim = self.simulator()
        lap = [("r", 7, 7, SAFE), ("f", 7, 7, -6.5), ("f", 53.5, 7, -6.5), ("f", 53.5, 43, -6.5), ("f", 7, 43, -6.5), ("f", 7, 7, -6.5),
               ("r", 7, 7, SAFE)]
        sim.run(operation("cutout", tool(), 0, -6.5, entry="plunge"), path(*lap))
        self.drill(sim)
        left = [c for c in sim.leftover() if c.value_mm and c.value_mm < 1]
        self.assertTrue(any(abs(c.value_mm - 0.5) < 0.12 for c in left), left)

    def test_on_the_board_the_frame_stays(self):
        first = setup((60, 50, 6), holding="tabs")
        over = setup((60, 50, 6), "s2", 2, (0, 0, -1), [[1, 0, 0, 0], [0, -1, 0, 50], [0, 0, -1, -6], [0, 0, 0, 1]], holding="tabs")
        part = box(10, 10, -5, 50, 40, 0)
        sim = S.Simulator([first, over], part, self.sheet, [tool()], cell=0.2)
        rows = [p for y in np.arange(9, 42, 5) for p in (("r", 9, y, SAFE), ("f", 9, y, 0), ("f", 51, y, 0), ("r", 51, y, SAFE))]
        sim.run(operation("face", tool(), 0, 0), path(*rows))
        rows = [p for y in (*np.arange(10, 40, 5), 40) for p in (("r", 10, y, SAFE), ("f", 10, y, -1), ("f", 50, y, -1),
                                                                 ("r", 50, y, SAFE))]
        self.assertEqual(codes(sim.run(operation("face", tool(), 0, -1, "s2", entry="plunge"), path(*rows))), [])       # only over the part
        lap = [("r", 7, 7, SAFE), ("f", 7, 7, -6.5), ("f", 53, 7, -6.5), ("f", 53, 20, -6.5), ("f", 53, 20, -4.5), ("f", 53, 30, -4.5),
               ("f", 53, 30, -6.5), ("f", 53, 43, -6.5), ("f", 7, 43, -6.5), ("f", 7, 30, -6.5), ("f", 7, 30, -4.5), ("f", 7, 20, -4.5),
               ("f", 7, 20, -6.5), ("f", 7, 7, -6.5), ("r", 7, 7, SAFE)]
        op = operation("cutout", tool(), 0, -6.5, "s2", entry="plunge", tabs={"count": 2, "width_mm": 4, "height_mm": 1.5})
        self.assertEqual(codes(sim.run(op, path(*lap))), [])
        self.assertEqual(codes(sim.leftover(), "info"), ["tabs_left"])
        self.assertEqual([c for c in sim.leftover() if c.code == "leftover"], [])


class Results(unittest.TestCase):
    def test_the_mesh_is_closed_light_and_of_that_volume(self):
        block = box(0, 0, -10, 80, 60, 0)
        part = block - cylinder(40, 30, -11, 1, 30)
        t = tool()
        sim = S.Simulator([setup((80, 60, 10), holding="clamps")], part, block, [t])
        moves = [Move("rapid", 52, 30, SAFE), Move("feed", 52, 30, -5, 300), Move("ccw", 52, 30, -5, 500, -12, 0),
                 Move("feed", 52, 30, -10.5, 300), Move("ccw", 52, 30, -10.5, 500, -12, 0), Move("rapid", 52, 30, SAFE)]
        sim.run(operation("bore", t, 0, -10, entry="plunge"), Toolpath("op", moves))
        stl = sim.result_mesh("s1")
        count = struct.unpack("<I", stl[80:84])[0]
        self.assertEqual(len(stl), 84 + 50 * count)
        self.assertLess(count, 300_000)
        rows = np.frombuffer(stl[84:], dtype=np.dtype([("v", "<f4", (4, 3)), ("a", "<u2")]))["v"].astype(float)
        t3 = rows[:, 1:]
        points, index = np.unique(np.round(t3.reshape(-1, 3), 3), axis=0, return_inverse=True)
        edges = np.sort(np.concatenate([index.reshape(-1, 3)[:, [0, 1]], index.reshape(-1, 3)[:, [1, 2]], index.reshape(-1, 3)[:, [2, 0]]]),
                        axis=1)
        _, times = np.unique(edges, axis=0, return_counts=True)
        self.assertTrue((times % 2 == 0).all())
        volume = np.einsum("ij,ij->i", t3[:, 0], np.cross(t3[:, 1], t3[:, 2])).sum() / 6
        ring = math.pi * (15 ** 2 - 9 ** 2) * 10                  # the middle stays, loose
        self.assertAlmostEqual(volume, 80 * 60 * 10 - ring, delta=30)
        self.assertAlmostEqual(sim.remaining_volume(), 80 * 60 * 10 - ring, delta=15)

    def test_seen_is_the_region_that_is_still_higher(self):
        block = box(0, 0, -10, 40, 40, 0)
        t = tool()
        sim = S.Simulator([setup((40, 40, 10))], block, block, [t])
        self.assertAlmostEqual(sim.seen("s1").above(-0.5).area, 1600, delta=0.1)
        sim.run(operation("rough", t, 0, -4), slot(-4))
        self.assertAlmostEqual(sim.seen("s1").above(-1).area, 1600 - 240, delta=6)
        self.assertAlmostEqual(sim.seen("s1").above(-4).area, 1600 - 240, delta=6)
        self.assertAlmostEqual(sim.seen("s1").above(-4.1).area, 1600, delta=0.1)

    def test_only_a_block(self):
        with self.assertRaises(ValueError):
            S.Simulator([setup((10, 10, 10))], box(0, 0, -5, 5, 5, 0), cylinder(5, 5, -10, 0, 10), [tool()])


class AsTheStepSays(unittest.TestCase):
    """What the step says, against what the moves do: how fast it cuts and how far the drill goes in at once."""
    block = box(0, 0, -20, 20, 20, 0)

    def test_faster_than_its_feed(self):
        for f, said in ((1000.0, []), (1040.0, []), (1100.0, ["over_feed"]), (3000.0, ["over_feed"])):
            with self.subTest(f):
                _, checks = Flat.run_one(Flat(), Toolpath("op", [Move(m.kind, m.x, m.y, m.z, f if m.f else 0.0) for m in slot(-4).moves]))
                self.assertEqual(codes(checks), said)
        self.assertIn("3000 mm/min", checks[0].text.en)
        self.assertIn("1000", checks[0].text.es)

    def test_an_arc_too_fast_counts_and_a_plunge_faster_than_the_feed_does_not(self):
        moves = [Move("rapid", 10, 20, SAFE), Move("rapid", 10, 20, 0.5), Move("feed", 10, 20, 0.4, 300)]
        arc = Move("ccw", 10, 20, 0.4, 3000, 5, 0)
        for more, said in ((arc, ["over_feed"]), (Move("feed", 10, 20, 0.3, 300), [])):
            _, checks = Flat.run_one(Flat(), Toolpath("op", [*moves, more]), op={"feed_mm_min": 200.0 if not said else 1000.0})
            self.assertEqual(codes(checks), said)

    def test_as_deep_as_it_should_and_much_wider(self):
        """A finishing pass where nothing was roughed: a slot 4 mm deep and as wide as the tool, with 0.1 mm of width of cut."""
        flat = Flat()
        for ap, ae, y, said in ((4.0, 0.1, 20, "error"), (4.0, 0.6, 20, "warning"), (4.0, 2.4, 20, None), (4.0, 0.1, -2.9, None),
                                (4.0, 0.1, -2.4, None), (4.0, 0.0, 20, None)):
            with self.subTest(ae=ae, y=y):
                _, checks = flat.run_one(slot(-4, y), op={"ap_mm": ap, "ae_mm": ae}, part=flat.low if y < 0 else None)
                self.assertEqual([(c.code, c.level) for c in checks], [("wider_than_ae", said)] if said else [])
                if said:
                    self.assertAlmostEqual(checks[0].value_mm, 24.0, delta=1.5)
                    self.assertIn(f"{checks[0].value_mm / ap / ae:.0f} times", checks[0].text.en)

    def test_what_opens_its_own_way_is_as_wide_as_the_tool(self):
        """With a narrower width of cut written by hand, the first groove of a pocket is the same as ever: its figures are those of a slot. How
        deep it goes still counts."""
        flat = Flat()
        for kind in ("rough", "face", "cutout", "bore"):
            for ap, said in ((4.0, []), (2.0, ["deeper_than_ap"])):
                with self.subTest(kind, ap=ap):
                    sim = flat.simulator(tool(), slots={"flat-6": 24.0})
                    checks = sim.run(operation(kind, tool(), 0, -4, ap_mm=ap, ae_mm=3.0 if kind == "bore" else 0.1), slot(-4))
                    self.assertEqual(sorted({c.code for c in checks if c.code != "loose_piece"}), said)

    def test_the_last_pass_of_a_hole_opens_nothing(self):
        """It is a `bore` like the one before it, and only takes the skin off the wall: into solid metal, it is said."""
        checks = Flat().simulator(tool(), slots={"flat-6": 24.0}).run(operation("bore", tool(), 0, -4, ap_mm=4.0, ae_mm=0.1), slot(-4))
        self.assertEqual([(c.code, c.level) for c in checks if c.code != "loose_piece"], [("wider_than_ae", "error")])

    def test_a_finishing_pass_takes_off_less_than_a_slot_of_that_tool(self):
        """However wide it says it cuts. A tool as thin as 1 mm is there before anything is many times its width of cut."""
        flat = Flat()
        for d, ap, ae, takes, said in ((6.0, 4.0, 0.8, 30.0, []), (6.0, 4.0, 0.8, 16.0, ["error"]), (6.0, 4.0, 0.5, 30.0, ["warning"]),
                                       (6.0, 4.0, 0.5, 16.0, ["error"]), (1.0, 0.25, 0.2, 0.1, ["error"]), (1.0, 0.25, 0.2, 0.3, [])):
            with self.subTest(d=d, ae=ae, takes=takes):
                t = tool(d=d)
                sim = flat.simulator(t, flat.low, slots={t.id: takes})
                checks = sim.run(operation("contour_finish", t, 0, -ap, ap_mm=ap, ae_mm=ae), slot(-ap))
                self.assertEqual([c.level for c in checks if c.code == "wider_than_ae"], said)

    def test_a_bevel_in_one_go(self):
        """In a sheet the tool opens a groove for it: 3 mm deep at once is not a pass of a bevel."""
        flat, t = Flat(), tool("chamfer", 6.0, tip_angle_deg=90)
        for z, wide, said in ((-3, 2.0, ["warning"]), (-3, 0.5, ["error"]), (-1.5, 0.5, []), (-1.0, 2.0, [])):
            with self.subTest(z=z, wide=wide):
                _, checks = flat.run_one(slot(z), t, flat.low, kind="chamfer", op={"ap_mm": wide, "ae_mm": wide})
                self.assertEqual([c.level for c in checks if c.code == "wider_than_ae"], said)

    def test_the_chip_is_the_same_wherever_the_pass_ends(self):
        """Inside the material, with half a tool of it in front; and in one move or in many."""
        flat, xs = Flat(), np.arange(-5, 20.1, 0.5)
        for name, moves in {"through": slot(-4), "one move": slot(-4, x1=20.0), "from inside": slot(-4, x0=20.0, x1=45.0),
                            "many": path(("r", -5, 20, SAFE), *(("f", x, 20, -4) for x in xs), ("r", 20, 20, SAFE))}.items():
            with self.subTest(name):
                _, checks = flat.run_one(moves, op={"ap_mm": 4.0, "ae_mm": 0.5})
                self.assertAlmostEqual(next(c.value_mm for c in checks if c.code == "wider_than_ae"), 24.0, delta=1.0)

    def test_a_short_wide_bit_in_a_long_pass_counts(self):
        """What is left standing across the way of a finishing pass, 3 mm thick."""
        part = box(0, 0, -10, 40, 40, -5)
        done = [p for y in (3, 8, 13, 18, 23, 28, 33, 38) for p in (("r", -5, y, SAFE), ("f", -5, y, -4), ("f", 18 if y == 18 else 45, y, -4),
                                                                      ("r", 18 if y == 18 else 45, y, SAFE))]
        t = tool()
        sim = S.Simulator([setup((40, 40, 10))], part, box(0, 0, -10, 40, 40, 0), [t])
        sim.run(operation("rough", t, 0, -4), path(*done))
        checks = sim.run(operation("contour_finish", t, 0, -4, ap_mm=4.0, ae_mm=0.1), slot(-4, 18))
        self.assertEqual([(c.code, c.level) for c in checks], [("wider_than_ae", "error")])

    def drilled(self, heights, peck, out=SAFE, z=-15.0, d=2.5, before=None) -> list:
        """Down to each height, out to `out` after each one."""
        drill, part = tool("drill", d, tip_angle_deg=118, flute_length_mm=30.0), self.block - cylinder(10, 10, -21, 1, d)
        sim = S.Simulator([setup((20, 20, 20), holding="clamps")], part, self.block, [drill])
        points = [("r", 10, 10, SAFE)]
        for h in heights:
            points += [("f", 10, 10, h), ("r", 10, 10, out)]
        holes = [{"id": "h1", "x": 10, "y": 10, "z_top": 0, "z_bottom": z, "d_mm": d, "through": True}]
        op = operation("drill", drill, 0, z, holes=holes, peck_mm=peck, feed_mm_min=300.0)
        return [c for c in sim.run(op, path(*points)) if c.level != "info"]

    def test_a_drill_that_does_not_come_out_as_often_as_the_step_says(self):
        five = [-5, -10, -15]
        self.assertEqual(self.drilled(five, 5.0), [])
        self.assertEqual(codes(self.drilled([-15], 5.0)), ["long_peck"])
        self.assertAlmostEqual(self.drilled([-15], 5.0)[0].value_mm, 15.0, delta=0.06)
        self.assertEqual(codes(self.drilled([-4, -15], 5.0)), ["long_peck"])
        self.assertEqual(codes(self.drilled(five, 5.0, out=-1.0)), ["long_peck"], "without coming out the chips stay in the hole")

    def test_a_deep_hole_in_one_go(self):
        """The step says so, and nobody publishes it: it is said, and how not to see it any more."""
        checks = self.drilled([-15], 0.0)
        self.assertEqual([(c.code, c.level) for c in checks], [("no_pecks", "warning")])
        self.assertIn("Peck", checks[0].text.en)
        self.assertIn("Picada", checks[0].text.es)
        self.assertEqual(self.drilled([-7.5], 0.0, z=-7.5), [])                  # 3 times its diameter
        self.assertEqual(self.drilled([-15], 0.0, d=5.0), [])


class AtTheEnd(unittest.TestCase):
    """Whether the holes are what the part needs: open, if they go right through; and within their fit."""
    block = box(0, 0, -20, 40, 40, 0)

    def test_a_hole_that_does_not_come_out(self):
        drill, mill = tool("drill", 5.0, tip_angle_deg=118, flute_length_mm=30.0), tool(flute_length_mm=30.0)
        part = box(0, 0, -20, 40, 40, -1) - cylinder(10, 10, -21, 1, 5) - cylinder(30, 30, -8, 1, 5)
        holes = [{"id": f"h{n}", "x": x, "y": x, "z_top": -1, "z_bottom": z, "d_mm": 5.0, "through": n == 1}
                 for n, x, z in ((1, 10, -20), (2, 30, -8))]
        rows = [p for y in np.arange(0, 44, 5) for p in (("r", -5, y, SAFE), ("f", -5, y, -1), ("f", 45, y, -1), ("r", 45, y, SAFE))]
        for z, faced, much in ((-21.8, True, None), (-19.2, True, 1.55), (-20.2, True, 0.55), (-21.8, False, None)):
            with self.subTest(z=z, faced=faced):
                sim = S.Simulator([setup((40, 40, 20), holding="clamps")], part, self.block, [drill, mill])
                if faced:
                    sim.run(operation("face", mill, 0, -1), path(*rows))
                sim.run(operation("drill", drill, -1, -20, holes=holes),
                        path(("r", 10, 10, SAFE), ("f", 10, 10, z), ("r", 10, 10, SAFE), ("r", 30, 30, SAFE), ("f", 30, 30, -8),
                             ("r", 30, 30, SAFE)))
                checks = sim.holes()
                self.assertEqual([(c.code, c.level, c.op) for c in checks], [("hole_closed", "error", "s1-drill")] if much else [])
                if much:
                    self.assertAlmostEqual(checks[0].value_mm, much, delta=0.06)
                    self.assertIn("h1", checks[0].text.en)
                    self.assertIn("h1", checks[0].text.es)

    def test_a_hole_covered_by_a_face_that_was_left_high(self):
        """It was drilled from the other side, and not up to there."""
        back = np.array([[1, 0, 0, 0], [0, -1, 0, 40], [0, 0, -1, -20], [0, 0, 0, 1.0]]).tolist()
        drill, part = tool("drill", 5.0, tip_angle_deg=118, flute_length_mm=30.0), box(0, 0, -18, 40, 40, 0) - cylinder(10, 10, -21, 1, 5)
        sim = S.Simulator([setup((40, 40, 20), holding="clamps"), setup((40, 40, 20), "s2", 2, (0, 0, -1), back, holding="clamps")], part,
                          self.block, [drill, tool()])
        holes = [{"id": "h1", "x": 10, "y": 10, "z_top": 0, "z_bottom": -18, "d_mm": 5.0, "through": True}]
        sim.run(operation("drill", drill, 0, -18, holes=holes), path(("r", 10, 10, SAFE), ("f", 10, 10, -19.8), ("r", 10, 10, SAFE)))
        rows = lambda z: [p for y in np.arange(0, 44, 5) for p in (("r", -5, y, SAFE), ("f", -5, y, z), ("f", 45, y, z), ("r", 45, y, SAFE))]
        sim.run(operation("face", tool(), 0, -2, setup="s2"), path(*rows(-0.5)))
        checks = sim.holes()
        self.assertEqual([(c.code, c.op, c.value_mm) for c in checks], [("hole_closed", None, 0.45)])           # the drill did its part
        self.assertIn("sticks out more", checks[0].text.en)
        self.assertNotIn("holding", checks[0].text.en)
        self.assertNotIn("sujetar", checks[0].text.es)
        sim.run(operation("face", tool(), 0, -2, setup="s2"), path(*rows(-2)))
        self.assertEqual(sim.holes(), [])

    def test_a_hole_that_the_roughing_opens(self):
        """It has no step of its own: it is looked at all the same, unless the plan already says that it is not made."""
        back = np.array([[1, 0, 0, 0], [0, -1, 0, 40], [0, 0, -1, -20], [0, 0, 0, 1.0]]).tolist()
        part, through = box(0, 0, -18, 40, 40, 0) - cylinder(20, 20, -21, 1, 12), {"depth_mm": 18.0, "through": True}
        hole, blind = Hole("h1", (20, 20, 0), (0, 0, 1), 12.0, **through), Hole("h2", (5, 5, 0), (0, 0, 1), 4.0, 6.0, False, "flat")
        turned, across = Hole("h1", (20, 20, -18), (0, 0, -1), 12.0, **through), Hole("h3", (0, 20, -9), (-1, 0, 0), 4.0, 40.0, True)
        ring = lambda z: path(("r", 23, 20, SAFE), ("f", 23, 20, z), ("f", 20, 23, z), ("f", 17, 20, z), ("f", 20, 17, z), ("f", 23, 20, z),
                              ("f", 20, 20, z), ("r", 20, 20, SAFE))
        for z, h, much in ((-18.3, hole, 1.7), (-18.3, turned, 1.7), (-12, hole, 8.0), (-20.3, hole, 0.0)):
            with self.subTest(z=z, axis=h.axis):
                sim = S.Simulator([setup((40, 40, 20), holding="clamps"), setup((40, 40, 20), "s2", 2, (0, 0, -1), back, holding="clamps")],
                                  part, self.block, [tool(flute_length_mm=30.0)])
                sim.run(operation("rough", tool(flute_length_mm=30.0), 0, z), ring(z))
                checks = sim.holes([hole if h is hole else turned, blind, across])
                self.assertEqual([(c.code, c.level, c.op) for c in checks], [("hole_closed", "error", None)] if much else [])
                if much:
                    self.assertAlmostEqual(checks[0].value_mm, much, delta=0.06)
                    self.assertIn("h1", checks[0].text.es)
                self.assertEqual(sim.holes([h], {"h1"}), [])
                self.assertEqual(sim.holes(), [])

    def test_a_fit(self):
        """An H7 of 9 mm: from 9 to 9.015."""
        part, mill = self.block - cylinder(20, 20, -21, 1, 9, 512), tool(flute_length_mm=30.0)
        holes = [{"id": "h1", "x": 20, "y": 20, "z_top": 0, "z_bottom": -20, "d_mm": 9.015, "through": True}]
        quality = [{"what": NONE, "nominal_mm": 9.0, "plus_mm": 0.015, "minus_mm": 0.0, "with": NONE}]
        for d, level in ((9.0075, None), (9.001, None), (9.015, None), (8.98, "warning"), (8.9, "warning"), (9.03, "error")):
            with self.subTest(d):
                r = (d - 6) / 2
                turns = [Move("ccw", 20 + r, 20, -0.5 * k, 200, -r, 0) for k in range(1, 42)] + [Move("ccw", 20 + r, 20, -20.5, 200, -r, 0)]
                sim = S.Simulator([setup((40, 40, 20), holding="clamps")], part, self.block, [mill])
                sim.run(operation("bore", mill, 0, -20, holes=holes, quality=quality),
                        Toolpath("op", [Move("rapid", 20 + r, 20, SAFE), Move("feed", 20 + r, 20, 0, 300), *turns, Move("rapid", 20 + r, 20, SAFE)]))
                checks = sim.holes()
                self.assertEqual([(c.code, c.level) for c in checks], [("fit_missed", level)] if level else [])
                if level:
                    self.assertAlmostEqual(checks[0].value_mm, 9 - d if level == "warning" else d - 9.015, delta=0.004)
                    self.assertIn("9.015", checks[0].text.en)
                    self.assertIn("9,015", checks[0].text.es)


class Words(unittest.TestCase):
    def test_in_spanish_the_decimals_go_with_a_comma(self):
        """A bit of everything goes wrong: too deep, too steep, into the part, the shank, a clamp, too fast; and material is left."""
        block = box(0, 0, -10, 40, 40, 0)
        part = block - box(-1, 17, -4.27, 41, 23, 1) - box(-1, 2, -3.63, 41, 9, 1)
        t = tool(holder_d_mm=0.0, flute_length_mm=2.35, stickout_mm=6.45, shank_d_mm=6.6)
        sim = S.Simulator([setup((40, 40, 10), holding="clamps", keepout=[[30.2, 24.15, 0, 40, 40, 9.35]]),
                           setup((40, 40, 10), "s2", 2, matrix=[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 1.57], [0, 0, 0, 1]])],
                          part, block, [t], Machine("grbl", travel_mm=(41.3, 41.3, 41.3)), cell=0.2)
        moves = path(("r", -5, 21.37, SAFE), ("f", -5, 21.37, 0.4), ("f", 20, 21.37, -4.63), ("f", 45, 21.37, -4.63), ("r", 45, 30, -1.37))
        moves.moves[2].f = 9000.0
        checks = sim.run(operation("rough", t, 0, -4, ap_mm=0.55, plunge_mm_min=301.5), moves)
        checks += sim.run(operation("face", t, 0, -1, "s2"), Toolpath("op", [])) + sim.leftover()
        found = {c.code for c in checks}
        self.assertLessEqual({"plunge", "deeper_than_ap", "gouge", "shank_hit", "fixture_hit", "falls_fast", "stock_differs", "leftover",
                              "out_of_travel", "holder_unknown"}, found)
        english, spanish = decimals([c.text for c in checks])
        self.assertGreater(len(english), 6)
        self.assertEqual(spanish, set())


class Times(unittest.TestCase):
    machine = Machine("grbl", feed_max_mm_min=2000.0, rapid_mm_min=3000.0)

    def test_each_move_at_its_feed(self):
        op = operation("rough", tool(), 0, -4)
        moves = Toolpath("op", [Move("rapid", 0, 0, 5), Move("rapid", 30, 40, 5), Move("feed", 30, 40, -5, 200),
                                Move("feed", 130, 40, -5, 1000),
                                Move("ccw", 130, 60, -5, 500, 0, 10), Move("cw", 130, 60, -8, 500, 0, -10), Move("feed", 0, 60, -8, 9000)])
        got = S.times(moves, op, self.machine)
        self.assertAlmostEqual(got["rapid"], 50 / 3000)
        self.assertAlmostEqual(got["cut"], 10 / 200 + 100 / 1000 + math.pi * 10 / 500 + math.hypot(20 * math.pi, 3) / 500 + 130 / 2000,
                               places=6)

    def test_nothing(self):
        self.assertEqual(S.times(Toolpath("op", []), operation("tap", tool(), 0, -1), self.machine), {"cut": 0.0, "rapid": 0.0})


if __name__ == "__main__":
    unittest.main()
