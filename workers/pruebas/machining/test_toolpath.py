"""The moves of each operation, run through the simulator: clean, and with the volume that has to be left. Then the same moves spoiled on
purpose, which the simulator has to catch."""
import copy
import dataclasses
import math
import random
import subprocess
import sys
import tracemalloc
import unittest
from pathlib import Path

import numpy as np
import shapely
from manifold3d import Manifold
from scipy import ndimage

from talos_trabajadores.machining import simulate as S
from talos_trabajadores.machining.model import Machine
from talos_trabajadores.machining.setups import SHEET_THROUGH, STOCK_OVER
from talos_trabajadores.machining.toolpath import generate
from talos_trabajadores.machining.toolpath.ground import SAFE
from talos_trabajadores.machining.toolpath.surface import Dropper

from .test_simulate import box, codes, cylinder, decimals, operation, setup, tool

CELL = 0.2
F6, F3, F2 = tool(), tool("flat", 3.0, flute_length_mm=15.0), tool("flat", 2.0, flute_length_mm=12.0)
B6 = tool("ball", 6.0)
D5 = tool("drill", 5.0, tip_angle_deg=118, flute_length_mm=40.0, stickout_mm=50.0)
D4 = tool("drill", 4.0, tip_angle_deg=118, flute_length_mm=40.0, stickout_mm=50.0)
CH = tool("chamfer", 6.0, tip_angle_deg=90)
SP = tool("spot", 6.0, tip_angle_deg=90)
RE = tool("reamer", 5.0, flute_length_mm=30.0, stickout_mm=40.0)
ROUGH = {"ap_mm": 2.0, "ae_mm": 2.4, "leave_side_mm": 0.3, "leave_floor_mm": 0.2}


def hole(x, y, z_top, z_bottom, d, through=False):
    return {"id": f"h{x}", "x": x, "y": y, "z_top": z_top, "z_bottom": z_bottom, "d_mm": d, "through": through}


def falls_at(path, op) -> float:
    """How fast it goes down at most, against what the operation allows: more than 1 is too fast, sloped moves and helices too."""
    a, b, rapid, index = S.straight(path.moves)
    f = np.array([m.f for m in path.moves])[index]
    way, down = np.linalg.norm(b - a, axis=1), a[:, 2] - b[:, 2]
    some = ~rapid & (way > 0.01)
    return float((f * down / np.maximum(way, 1e-9))[some].max(initial=0.0)) / op.plunge_mm_min


def drops(path, degrees=3.1) -> list:
    """The moves at feed that go down steeper than that where nothing had gone as low before: [(x, y, from, to)]."""
    a, b, rapid, _ = S.straight(path.moves)
    down = a[:, 2] - b[:, 2] > math.tan(math.radians(degrees)) * np.hypot(*(b - a)[:, :2].T) + 1e-3
    been = [np.hypot(*(b[:k, :2] - b[k, :2]).T) < 0.01 for k in range(len(b))]
    return [(*b[k, :2], a[k, 2], b[k, 2]) for k in np.flatnonzero(down & ~rapid) if not (b[:k, 2][been[k]] < b[k, 2] + 1e-6).any()]


# MB that a finishing pass over a cone drawn with many triangles gets to, over what there was; in a process of its own, where nothing is free
FINE = """
import re
from pathlib import Path
from pruebas.machining.test_toolpath import B6, Manifold, box, generate, operation, setup
part = box(0, 0, -8, 16, 16, -4) + Manifold.cylinder(4.5, 6, 3, 1500).translate((8, 8, -4.5))
mb = lambda name: int(re.search(name + r":\\s+(\\d+)", Path("/proc/self/status").read_text())[1]) >> 10
before = mb("VmRSS")
Path("/proc/self/clear_refs").write_text("5")
path = generate(operation("surface_finish", B6, 0, -4, ae_mm=0.6), setup((16, 16, 8)), B6, part)
print(len(path.moves), mb("VmHWM") - before)
"""


class Job:
    """A part in one setup, going through its operations; it keeps what each one gave."""
    def __init__(self, part, stock, cell=CELL, **more):
        sx, sy, sz = stock
        self.part, self.setup = part, setup(stock, **more)
        self.block = box(0, 0, -sz, sx, sy, 0)
        self.cell, self.sim, self.paths, self.checks, self.notices, self.steps = cell, None, [], [], [], []

    def run(self, *steps, **more):
        self.sim = self.sim or S.Simulator([self.setup], self.part, self.block, list({t.id: t for t, _ in steps}.values()), cell=self.cell)
        for t, op in steps:
            self.sim.tools[t.id] = t
            path = generate(op, self.setup, t, self.part, self.sim.seen(self.setup), **more)
            self.paths.append(path)
            self.steps.append(op)
            self.checks += self.sim.run(op, path)
            self.notices += path.notices
        return self

    def over(self):
        """mm³ that are left over (or missing, if negative) with respect to the part."""
        return self.sim.remaining_volume() - self.part.volume()


class Case(unittest.TestCase):
    def nothing_left(self, job):
        """Not even what is too thin to be said."""
        self.assertEqual([c for c in job.sim.leftover() if c.value_mm], [])
        self.assertEqual(job.sim.leftover_max_mm, 0)

    def clean(self, job):
        self.assertEqual([(c.code, c.value_mm, c.at) for c in job.checks if c.level != "info"], [])
        for path, op in zip(job.paths, job.steps):
            if path.moves:
                self.assertLess(falls_at(path, op), 1.01, op.kind)
                self.assertEqual((path.moves[0].kind, path.moves[-1].kind), ("rapid", "rapid"))
                self.assertTrue(path.moves[0].z == path.moves[-1].z >= SAFE)


class Milling(Case):
    def test_face(self):
        for strategy in ("climb", "conventional", "none"):
            with self.subTest(strategy):
                job = Job(box(0, 0, -10, 60, 40, -1.5), (60, 40, 10)).run((F6,
                                                                           operation("face", F6, 0, -1.5, ap_mm=1, ae_mm=4,
                                                                                     strategy=strategy)))
                self.clean(job)
                self.assertAlmostEqual(job.over(), 0, delta=0.01)
                self.assertEqual(sorted({m.z for m in job.paths[0].moves if m.kind == "feed"}), [-1.5, -0.75])

    def test_pocket_with_an_island(self):
        """Rough, floor and walls. What stays is known: the corners of the pocket, that the tool does not reach."""
        part = box(3, 3, -12, 57, 47, 0) - box(12, 10, -5, 42, 40, 1) + cylinder(27, 25, -6, -2, 10)
        job = Job(part, (60, 50, 12)).run((F6, operation("rough", F6, 0, -12, **ROUGH)))
        self.clean(job)
        skin = (30 * 30 - math.pi * 25) * 0.2 + 25 * math.pi * 0.2 + (4 * 30 * 4.8 + 10 * math.pi * 2.8 + 196 * 12) * 0.3
        corners = (4 - math.pi) * 9 * 4.8
        self.assertAlmostEqual(job.over(), skin + corners, delta=0.06 * (skin + corners))
        job.run((F3, operation("floor_finish", F3, 0, -12, ae_mm=1.5)), (F3, operation("contour_finish", F3, 0, -12, ap_mm=6)))
        self.clean(job)
        self.assertAlmostEqual(job.over(), (4 - math.pi) * 1.5 ** 2 * 5, delta=2.5)                 # and under 0.01 mm on the walls
        left = [c for c in job.sim.leftover() if c.code == "leftover"]
        self.assertEqual(len(left), 4)
        self.assertLess(job.sim.leftover_max_mm, 1.5 * (1 - math.sqrt(0.5)) + 0.01)
        said = [n for n in job.notices if n.code == "not_reached" and n.level == "warning" and n.at]
        self.assertEqual({(round(n.at[0] / 30), round(n.at[1] / 30)) for n in said}, {(0, 0), (0, 1), (1, 0), (1, 1)})
        self.assertIn("0.44", said[-1].text.en)

    def test_walls_are_climbed(self):
        """With the spindle clockwise the wall goes on the right of the feed: clockwise around a boss, the other way inside a pocket."""
        part = box(0, 0, -6, 60, 40, 0) - box(5, 5, -4, 55, 35, 1) + box(25, 15, -5, 35, 25, 0)
        for strategy, sign in (("climb", 1), ("conventional", -1)):
            job = Job(part, (60, 40, 6)).run((F6, operation("rough", F6, 0, -4, strategy=strategy, **ROUGH)),
                                             (F6, operation("contour_finish", F6, 0, -4, strategy=strategy)))
            self.clean(job)
            seen = set()
            for path, leave in zip(job.paths, (0.3, 0)):
                for a, b in zip(path.moves, path.moves[1:]):
                    if b.kind == "feed" and a.z == b.z == (-4 if not leave else -3.8) and math.hypot(b.x - a.x, b.y - a.y) > 5:
                        right = np.array([b.y - a.y, a.x - b.x]) / math.hypot(b.x - a.x, b.y - a.y) * sign
                        middle = np.array([a.x + b.x, a.y + b.y]) / 2 + right * (3 + leave + 0.1)
                        if abs(middle[0] - 30) < 5.2 and abs(middle[1] - 20) < 5.2:
                            seen.add(("boss", leave))
                        elif min(middle[0] - 5, 55 - middle[0], middle[1] - 5, 35 - middle[1]) < 0:
                            seen.add(("pocket", leave))
                        left = middle - 2 * right * (3 + leave + 0.1)
                        self.assertFalse(abs(left[0] - 30) < 4.9 and abs(left[1] - 20) < 4.9, "the boss is on the other side")
            self.assertEqual(seen, {("boss", 0), ("pocket", 0), ("boss", 0.3), ("pocket", 0.3)})

    def test_steps_and_open_sides(self):
        part = box(3, 3, -14, 77, 57, 0) - box(40, -1, -8, 81, 61, 1) - box(-1, 25, -3.3, 41, 37, 1)
        job = Job(part, (80, 60, 14)).run((F6, operation("rough", F6, 0, -14, **ROUGH)),
                                          (F6, operation("floor_finish", F6, 0, -14, ae_mm=3)),
                                          (F6, operation("contour_finish", F6, 0, -14, ap_mm=7)))
        self.clean(job)
        self.nothing_left(job)
        self.assertAlmostEqual(job.over(), 0, delta=14 * 260 * 0.01)

    def test_each_wall_down_to_where_it_ends(self):
        """The levels do not fall on the floors, and even so each wall is finished to its foot."""
        part = box(0, 0, -10, 60, 40, 0) - box(5, 5, -3.7, 25, 35, 1) - box(30, 5, -8.1, 55, 35, 1)
        job = Job(part, (60, 40, 10)).run((F3, operation("rough", F3, 0, -8.1, ap_mm=1.5, ae_mm=1.2, leave_side_mm=0.2,
                                                         leave_floor_mm=0.1)),
                                          (F3, operation("contour_finish", F3, 0, -8.1, ap_mm=3)))
        self.clean(job)
        heights = {m.z for m in job.paths[1].moves if m.kind == "feed" and abs(m.x - 23.49) < 0.02}
        self.assertEqual(min(heights), -3.7)

    def test_a_slot_as_wide_as_the_tool_and_one_narrower(self):
        part = box(0, 0, -10, 60, 40, 0) - box(10, 5, -4, 50, 11.5, 1) - box(10, 25, -4, 50, 28, 1)
        job = Job(part, (60, 40, 10)).run((F6, operation("rough", F6, 0, -4, ap_mm=2, ae_mm=2.4, leave_side_mm=0.1)),
                                          (F6, operation("contour_finish", F6, 0, -4)))
        self.clean(job)
        wide = next(n for n in job.notices if n.code == "not_reached" and n.level == "warning")
        self.assertIn("1.50", wide.text.en)                      # the middle of the 3 mm slot, where nothing gets in
        self.assertTrue(24.9 < wide.at[1] < 28.1)
        self.assertAlmostEqual(job.over(), 40 * 3 * 4 + (4 - math.pi) * 9 * 4, delta=3)

    def test_a_thin_wall_stays(self):
        part = box(0, 0, -10, 60, 40, -9) + box(5, 18, -10, 55, 18.6, 0)
        job = Job(part, (60, 40, 10)).run((F6, operation("rough", F6, 0, -9, ap_mm=1.5, ae_mm=2.4, leave_side_mm=0.3, leave_floor_mm=0.1)),
                                          (F6, operation("floor_finish", F6, 0, -9, ae_mm=3)),
                                          (F6, operation("contour_finish", F6, 0, -9, ap_mm=3)))
        self.clean(job)
        self.assertAlmostEqual(job.over(), 0, delta=10)

    def test_the_second_roughing_only_goes_where_something_is_left(self):
        part = box(0, 0, -6, 60, 40, 0) - box(5, 5, -5, 55, 35, 1)
        again = dict(ROUGH, ae_mm=1.2)
        job = Job(part, (60, 40, 6)).run((F6, operation("rough", F6, 0, -5, **ROUGH)), (F3, operation("rough", F3, 0, -5, **again)))
        self.clean(job)
        whole = generate(operation("rough", F3, 0, -5, **again), job.setup, F3, part)
        time = [S.times(p, operation("rough", F3, 0, -5), Machine("grbl"))["cut"] for p in (job.paths[1], whole)]
        self.assertLess(time[0], time[1] / 4)
        self.assertGreater(len(job.paths[1].moves), 10)

    def test_never_straight_down_unless_asked(self):
        part = box(0, 0, -6, 60, 40, 0) - box(5, 5, -5, 25, 35, 1) - cylinder(40, 20, -5, 1, 9)
        for entry in ("helix", "ramp", "outside", "none", "plunge"):
            with self.subTest(entry):
                job = Job(part, (60, 40, 6)).run((F6, operation("rough", F6, 0, -5, entry=entry, **ROUGH)))
                self.assertEqual(job.checks, [])
                slopes = [(a.z - b.z) / max(math.hypot(b.x - a.x, b.y - a.y), 1e-9) for a,
                          b in zip(job.paths[0].moves, job.paths[0].moves[1:])
                          if b.kind == "feed" and b.z < a.z - 1e-3 and b.f == 1000.0]
                self.assertLess(max(slopes, default=0), math.tan(math.radians(3.1)))

    def test_a_hole_with_no_room_to_go_down(self):
        part = box(0, 0, -6, 40, 40, 0) - cylinder(20, 20, -5, 1, 6.4)
        job = Job(part, (40, 40, 6)).run((F6, operation("rough", F6, 0, -5, ap_mm=2, ae_mm=2.4)))
        self.clean(job)
        self.assertEqual((job.paths[0].moves, [n.code for n in job.notices]), ([], ["no_way_in"]))

    def test_clamps_are_gone_around(self):
        part = box(3, 3, -8, 77, 57, -1) - box(20, 20, -5, 60, 40, 1)
        clamps = [[-10, 22, -8, 8, 38, 6], [70, -5, -8, 90, 12, 9]]
        job = Job(part, (80, 60, 8), keepout=clamps, holding="clamps").run(
            (F6, operation("face", F6, 0, -1, ap_mm=1, ae_mm=4)), (F6, operation("rough", F6, -1, -8, **ROUGH)),
            (F6, operation("contour_finish", F6, -1, -8, ap_mm=7)))
        self.clean(job)
        self.assertIn("clamp_in_the_way", {n.code for n in job.notices})
        self.assertEqual(job.paths[0].moves[0].z, 9 + SAFE)

    def test_nothing_is_cut_where_it_is_held(self):
        part, holes = box(3, 3, -12, 57, 47, 0) - cylinder(30, 25, -13, 1, 5), [hole(30, 25, 0, -12, 5.0, True)]
        job = Job(part, (60, 50, 14), grip_mm=5.0).run((F6, operation("rough", F6, 0, -12, **ROUGH)),
                                                       (F6, operation("contour_finish", F6, 0, -12, holes=holes)),
                                                       (D5, operation("drill", D5, 0, -12, holes=holes)))
        self.clean(job)
        rough, walls, drill = (min(m.z for m in p.moves) for p in job.paths)
        self.assertEqual((rough, walls), (-9.0, -9.0))
        self.assertAlmostEqual(drill, -12 - 0.3 - 2.5 / math.tan(math.radians(59)), places=3)       # the drill, between the jaws, right through
        self.assertEqual({n.code for n in job.notices if n.level == "warning"}, {"held_below"})

    def test_holes_with_steps_of_their_own_are_not_touched(self):
        """An H7 seat that the finishing of the walls left at its nominal size would have nothing for its last pass."""
        part = box(0, 0, -8, 60, 40, 0) - box(5, 5, -2, 55, 35, 1) - cylinder(20, 20, -9, 0, 22, 256) - cylinder(45, 20, -9, 0, 8)
        seat, plain = hole(20, 20, -2, -8, 22.0, True), hole(45, 20, -2, -8, 8.0, True)
        for kind, more in (("rough", dict(ROUGH, ae_mm=1.2)), ("contour_finish", {"ap_mm": 2.0})):
            for named in ([seat], [seat, plain], []):
                with self.subTest(kind, named=len(named)):
                    job = Job(part, (60, 40, 8), holding="clamps").run((F3, operation(kind, F3, 0, -8, holes=named, **more)))
                    self.clean(job)
                    field = job.sim.fields["s1"]
                    x, y = np.meshgrid(field.xs, field.ys)
                    for h in (seat, plain):
                        lowest = field.h[np.hypot(x - h["x"], y - h["y"]) < h["d_mm"] / 2].min()
                        (self.assertGreaterEqual if h in named else self.assertLess)(lowest, -2.0)
                        if h in named:
                            self.assertFalse([n for n in job.notices if n.at and math.hypot(n.at[0] - h["x"],
                                                                                            n.at[1] - h["y"]) < h["d_mm"] / 2])

    def test_a_seat_keeps_its_allowance_until_its_last_pass(self):
        part = box(3, 3, -8, 57, 37, 0) - cylinder(30, 20, -9, 1, 22, 256)
        holes = [hole(30, 20, 0, -8, 22.0, True)]
        job = Job(part, (60, 40, 8), holding="clamps").run(
            (F6, operation("rough", F6, 0, -8, holes=holes, **ROUGH)),
            (F6, operation("bore", F6, 0, -8, ap_mm=1.0, ae_mm=2.4, leave_side_mm=0.2, holes=holes)),
            (F6, operation("contour_finish", F6, 0, -8, holes=holes)))
        self.clean(job)
        left = [c for c in job.sim.leftover() if c.value_mm]
        self.assertTrue(left and all(math.hypot(c.at[0] - 30, c.at[1] - 20) < 11.1 for c in left))
        self.assertAlmostEqual(job.over(), math.pi * (11 ** 2 - 10.8 ** 2) * 8, delta=12)
        job.run((F6, operation("bore", F6, 0, -8, ap_mm=8.0, ae_mm=2.4, holes=holes)))
        self.clean(job)
        self.nothing_left(job)

    def test_few_points(self):
        part = box(0, 0, -6, 60, 40, 0) - cylinder(30, 20, -5, 1, 30, 720)
        path = generate(operation("contour_finish", F6, 0, -5), setup((60, 40, 6)), F6, part)
        around = [m for m in path.moves if m.kind == "feed" and m.z == -5 and math.hypot(m.x - 30, m.y - 20) < 12.5]
        self.assertLess(len(around), 360)
        away = [15 - math.hypot(m.x - 30, m.y - 20) for m in around]
        self.assertGreaterEqual(min(away), 3)
        self.assertLess(sorted(away)[len(away) - 5], 3.01)                                      # all but the way in and out


class LargerBlock(Case):
    """The block of the person may be up to 0.3 mm larger than the one of the plan, and what is cut has to stand it."""
    def grown(self, part, stock, steps, high=0.0, **more):
        """The moves made for `stock`, on a block 0.3 mm larger to all sides, and `high` mm higher."""
        job, m = Job(part, stock, **more), STOCK_OVER
        job.setup.by_height = bool(high)
        job.run(*steps)
        self.clean(job)
        there = setup((stock[0] + 2 * m, stock[1] + 2 * m, stock[2] + high), matrix=[[1, 0, 0, m], [0, 1, 0, m], [0, 0, 1, -high], [0, 0, 0, 1]],
                      **more)
        sim, out = S.Simulator([there], part, box(-m, -m, -stock[2], stock[0] + m, stock[1] + m, high), [t for t, _ in steps], cell=0.15), []
        for (_, op), path in zip(steps, job.paths):
            moves = [dataclasses.replace(k, x=k.x + m, y=k.y + m, z=k.z - high) for k in path.moves]
            out += sim.run(dataclasses.replace(op, z_top=op.z_top - high, z_bottom=op.z_bottom - high), dataclasses.replace(path, moves=moves))
        return job, sim, [(c.code, c.op, c.value_mm) for c in out if c.level != "info"]

    def test_no_wall_is_left_around_it(self):
        """A plate in a block that is as good as its size: what it is larger is roughed too, not left for the finishing pass."""
        part = box(0.1, 0.1, -10, 24.1, 20.1, -1)
        _, _, said = self.grown(part, (24.2, 20.2, 10), [
            (F6, operation("face", F6, 0, -1, ap_mm=0.6, ae_mm=2.5)), (F6, operation("rough", F6, -1, -10, ap_mm=0.6, ae_mm=2.5, leave_side_mm=0.2)),
            (F6, operation("contour_finish", F6, -1, -10, ap_mm=0.6, ae_mm=0.1))])
        self.assertEqual(said, [])

    def test_a_raw_top_that_is_higher(self):
        part = box(0, 0, -10, 40, 32, -1.2)
        steps = [(F6, operation("face", F6, 0, -1.2, ap_mm=0.6, ae_mm=2.5))]
        job, _, said = self.grown(part, (40, 32, 10), steps, high=STOCK_OVER)
        self.assertEqual(said, [])
        self.assertEqual(len({m.z for m in job.paths[0].moves if m.kind == "feed" and m.z < 0.3}), 3)
        self.assertEqual(len({m.z for m in Job(part, (40, 32, 10)).run(*steps).paths[0].moves if m.kind == "feed"}), 2, "it was touched")

    def test_it_comes_down_clear_of_the_margin(self):
        """In rapid, beside the block: with what it may be larger, there still is air."""
        part = box(4, 4, -30, 36, 28, -1)
        job = Job(part, (40, 32, 30)).run((F6, operation("rough", F6, 0, -20, ap_mm=2, ae_mm=2.4)))
        a, b, rapid, _ = S.straight(job.paths[0].moves)
        down = b[rapid & (b[:, 2] < a[:, 2]) & (b[:, 2] < 0)]
        off = np.hypot(np.maximum(np.maximum(-down[:, 0], down[:, 0] - 40), 0), np.maximum(np.maximum(-down[:, 1], down[:, 1] - 32), 0))
        beside = off[off > 1e-6]
        self.assertTrue(len(beside))
        self.assertGreater(beside.min(), 3 + STOCK_OVER + 0.2)


class Surfaces(Case):
    def test_the_jaws_only_stop_it_at_their_height(self):
        """A rounded edge over the jaws: finished up to the end. With higher jaws it is not, and it is said."""
        r = 4.0
        outer = box(0, 0, -20, 40, 30, -r) + (box(0, 0, -r, 40, 30, 0) ^ Manifold.hull(
            cylinder(0, r, 0, 40, 2 * r, 256).rotate((0, 90, 0)).translate((0, 0, -r))
            + cylinder(0, 30 - r, 0, 40, 2 * r, 256).rotate((0, 90, 0)).translate((0, 0, -r))))
        for top, held in ((-6.5, False), (-1.0, True)):
            with self.subTest(top):
                jaws = [[-10, -15, -20, 50, 0, top], [-10, 30, -20, 50, 45, top]]
                job = Job(outer, (40, 30, 20), holding="vise", grip_mm=8.0, keepout=jaws)
                job.run((F6, operation("rough", F6, 0, -r, ap_mm=0.5, ae_mm=2.4)), (B6, operation("surface_finish", B6, 0, -7.5, ae_mm=0.4)))
                self.assertEqual("clamp_in_the_way" in {n.code for n in job.paths[1].notices}, held)
                self.assertEqual([c for c in job.checks if c.code == "fixture_hit"], [])
                job.sim.leftover()
                (self.assertGreater if held else self.assertLess)(job.sim.leftover_max_mm, 0.1)

    def test_a_rounded_edge(self):
        r = 6.0
        corner = box(-1, -1, -r, r, 41, 1) - Manifold.cylinder(60, r, r, 256).rotate((90, 0, 0)).translate((r, 50, -r))
        part = box(0, 0, -10, 50, 40, 0) - corner
        job = Job(part, (50, 40, 10), cell=0.15).run((F6, operation("rough", F6, 0, -6, ap_mm=0.5, ae_mm=3, leave_side_mm=0.2,
                                                                    leave_floor_mm=0.1)),
                                                     (B6, operation("surface_finish", B6, 0, -10, ae_mm=0.4)))
        self.clean(job)
        self.nothing_left(job)
        self.assertAlmostEqual(job.over(), 0, delta=40 * 9.4 * 0.012)                  # scallops of ae²/8r, and the 0.004 it stays over

    @unittest.skipUnless(Path("/proc/self/clear_refs").exists(), "only Linux says how much memory it got to")
    def test_a_finely_drawn_face_does_not_take_the_memory(self):
        """A cone of 1500 slivers, as OCCT draws a loft from a rectangle to a circle: the loose bits of where the ball rests on it, grown
        all at once, took 579 MB; those of a real loft, more than 4 GB."""
        said = subprocess.run([sys.executable, "-c", FINE], capture_output=True, text=True, cwd=Path(__file__).parents[2], timeout=300)
        self.assertEqual(said.returncode, 0, said.stderr)
        moves, grown = map(int, said.stdout.split())
        self.assertGreater(moves, 500)
        self.assertLess(grown, 200)

    def test_it_goes_straight_down_no_more_than_it_may(self):
        """Beside a bevel, where between two points of its own grid there is more material than at them."""
        for bevel, step, d in ((1.0, 0.3, 4.0), (1.0, 0.3, 6.0), (1.5, 0.3, 6.0)):
            with self.subTest(bevel=bevel, step=step, d=d):
                top = [(x, y, -1.0) for x in (3 + bevel, 57 - bevel) for y in (3 + bevel, 47 - bevel)]
                foot, ball = [(x, y, -1.0 - bevel) for x in (3, 57) for y in (3, 47)], tool("ball", d)
                job = Job(box(3, 3, -12, 57, 47, -1 - bevel) + Manifold.hull_points(np.array(foot + top)), (60, 50, 12), cell=0.12).run(
                    (F6, operation("rough", F6, 0, -12, ap_mm=1, ae_mm=2.4, leave_side_mm=0.3, leave_floor_mm=0.2)),
                    (F3, operation("contour_finish", F3, -1, -12, ap_mm=4)), (ball, operation("surface_finish", ball, -1, -11, ae_mm=step)))
                self.clean(job)

    def test_a_block_rounded_all_around_its_top(self):
        """Where two rounded edges meet, the corner has no rows of its own: it is gone over in both ways."""
        def round_edges(other, turned):
            rods = [Manifold.cylinder(200, 4, 4, 128, True).rotate((0, 90, 0) if turned else (90, 0, 0)).translate(
                (0, at, -4) if turned else (at, 0, -4)) for at in (4, other - 4)]
            low = box(-100, 0, -14, 100, other, -4.001) if turned else box(0, -100, -14, other, 100, -4.001)
            return Manifold.batch_hull([*rods, low])
        part = (round_edges(50, False) ^ round_edges(30, True)).translate((3, 3, 0))
        job = Job(part, (56, 36, 14), cell=0.15).run(
            (F6, operation("rough", F6, 0, -14, **ROUGH)), (F6, operation("contour_finish", F6, 0, -14)),
            (B6, operation("surface_finish", B6, 0, -14, ae_mm=0.4)))
        self.clean(job)
        self.nothing_left(job)
        self.assertAlmostEqual(job.over(), 0, delta=2 * (50 + 30) * 6.3 * 0.02)

    def bowl(self, *also, wall=0.0, r=8.0, up=5.0, finest=B6):
        """A block with a bowl, a ball of radius `r` with its centre `up` mm over the end of its straight wall, and what leaves it finished."""
        ball = Manifold.sphere(r, 256).translate((25, 20, up - wall))
        gone = ball + cylinder(25, 20, -wall, 1, 2 * math.sqrt(r * r - up * up), 256) if wall else ball
        part, deep = box(0, 0, -12, 50, 40, 0) - gone, r - up + wall
        return Job(part, (50, 40, 12), cell=0.15).run(
            (F6, operation("rough", F6, 0, -deep, ap_mm=0.65, ae_mm=2.52, leave_side_mm=0.1, leave_floor_mm=0.1)),
            (F6, operation("contour_finish", F6, 0, -deep, ap_mm=0.72, ae_mm=0.1)), *also,
            (finest, operation("surface_finish", finest, 0, -deep, ap_mm=0.6, ae_mm=0.3)))

    @staticmethod
    def inside(path) -> list:
        """The moves that cut in the bowl, and not around the block."""
        return [m for m in path.moves if m.kind != "rapid" and abs(m.x - 25) < 24 and abs(m.y - 20) < 19]

    def test_the_pass_along_the_walls_does_not_open_a_round_floor(self):
        """Down there the roughing did not fit, for what it leaves at the sides, and that pass did: it went in at its full width."""
        job = self.bowl()
        self.clean(job)
        self.nothing_left(job)

    def test_the_straight_wall_over_a_round_floor_is_finished_to_where_it_ends(self):
        job = self.bowl(wall=3.0)
        self.assertLess(min(m.z for m in self.inside(job.paths[1])), -2.98)
        self.clean(job)
        self.nothing_left(job)

    @staticmethod
    def pocket(degrees, skin=0.0):
        """A block with a pocket whose walls lean, with sharp corners; or with `skin` mm still on its walls."""
        out = 8 * math.tan(math.radians(degrees))
        return box(0, 0, -12, 50, 40, 0) - Manifold.hull_points(np.array(
            [(25 + i * (10 + o - skin), 20 + j * (8 + o - skin), z) for z, o in ((-8, 0), (0, out)) for i in (-1, 1) for j in (-1, 1)]))

    def leaning(self, degrees, *before):
        """The pass along the walls of that pocket, and what goes before it. (Its path, how far a corner is in)."""
        job = Job(self.pocket(degrees), (50, 40, 12)).run(*before, (F6, operation("contour_finish", F6, 0, -8, ap_mm=2, ae_mm=0.1)))
        return self.inside(job.paths[-1])

    def test_beside_a_wall_that_leans_it_goes_where_the_roughing_left_little(self):
        """The roughing goes down to levels of its own: over each one it leaves a step, as wide as the wall leans up to the next."""
        rough, every = (F6, operation("rough", F6, 0, -8, ap_mm=0.65, ae_mm=2.4, leave_side_mm=0.1)), {-8, -6, -4, -2}
        for degrees, before, goes, stays in ((0, [], every, set()), (3, [], every, set()), (20, [], set(), every), (20, [rough], every, set()),
                                             (55, [rough], {-8}, {-2})):
            with self.subTest(degrees, before=len(before)):
                path = self.leaning(degrees, *before)
                middle = {round(m.z, 2) for a, m in zip(path, path[1:]) if a.z == m.z and (a.x - 25) * (m.x - 25) < 0}      # of a wall
                self.assertLessEqual(goes, middle)
                self.assertFalse(stays & middle)

    def test_a_sharp_corner_between_walls_that_lean_is_not_too_much(self):
        """What the roughing leaves there is far from both walls, and thin."""
        path = self.leaning(10, (F6, operation("rough", F6, 0, -8, ap_mm=0.5, ae_mm=2.4, leave_side_mm=0.1)))
        for i in (-1, 1):
            for j in (-1, 1):
                self.assertLess(min(math.hypot(m.x - 25 - 7 * i, m.y - 20 - 5 * j) for m in path if m.z < -7.9), 0.2)

    def test_the_corners_between_walls_that_lean_are_said(self):
        """The tool does not get into them, whatever comes after. What it has not gone by is not its own to say: there the ball may fit, as
        it does in the bottom of a bowl."""
        bowl = box(0, 0, -12, 50, 40, 0) - Manifold.sphere(8, 128).translate((25, 20, 5))
        for name, part, stock, low, corners in (("roughed", self.pocket(10), self.pocket(10, skin=0.1), -8, 4),
                                                ("not roughed", self.pocket(10), None, -8, 0), ("a bowl", bowl, None, -2.7, 0)):
            with self.subTest(name):
                path = generate(operation("contour_finish", F6, 0, low, ap_mm=2, ae_mm=0.1), setup((50, 40, 12)), F6, part, stock)
                said = [n for n in path.notices if n.code == "not_reached" and n.at]
                self.assertEqual(len({(n.at[0] > 25, n.at[1] > 20) for n in said}), corners)
                for n in said:
                    self.assertLess(math.hypot(abs(n.at[0] - 25) - 10.7, abs(n.at[1] - 20) - 8.7), 2.5)

    def test_the_round_foot_of_a_wall_as_wide_as_the_ball(self):
        """The ball touches all of it from a single line: each row is less than 1 mm long, too short to go down along it."""
        def foot(r, turn, wide=(12, 5), around=5.0, deep=8.0):
            some = [(i * wide[0] + (around - r + r * math.cos(a)) * math.cos(b), j * wide[1] + (around - r + r * math.cos(a)) * math.sin(b),
                     r - r * math.sin(a) - deep) for i in (-1, 1) for j in (-1, 1) for a in np.linspace(0, math.pi / 2, 25)
                    for b in np.linspace(0, 2 * math.pi, 64, endpoint=False)]
            top = [(i * wide[0] + around * math.cos(b), j * wide[1] + around * math.sin(b), 1.0) for i in (-1, 1) for j in (-1, 1)
                   for b in np.linspace(0, 2 * math.pi, 64, endpoint=False)]
            return Manifold.hull_points(np.array(some + top)).rotate((0, 0, turn)).translate((25, 20, 0))
        for r, turn in ((3.0, 0), (3.0, 25), (4.0, 0)):
            with self.subTest(r=r, turn=turn):
                job = Job(box(0, 0, -12, 50, 40, 0) - foot(r, turn), (50, 40, 12), cell=0.15).run(
                    (F6, operation("rough", F6, 0, -8, ap_mm=0.65, ae_mm=2.52, leave_side_mm=0.1, leave_floor_mm=0.1)),
                    (F6, operation("floor_finish", F6, 0, -8, ae_mm=2.52, leave_side_mm=0.1)),
                    (F6, operation("contour_finish", F6, 0, -8, ap_mm=0.72, ae_mm=0.1)),
                    (B6, operation("surface_finish", B6, 0, -8, ap_mm=0.58, ae_mm=0.4)))
                self.clean(job)
                self.nothing_left(job)
                self.assertEqual(codes(job.paths[-1].notices), [])

    def test_the_outline_of_a_part_round_below_is_cut_all_the_way_down(self):
        """Its widest is half way up: from there down the tool goes straight, along a line where no wall stands."""
        part = Manifold.cylinder(40, 6, 6, 24).rotate((0, 90, 0)).translate((5, 14, -6))
        path = generate(operation("contour_finish", F6, 0, -12, ap_mm=2, ae_mm=0.1), setup((50, 28, 12)), F6, part)
        self.assertAlmostEqual(min(m.z for m in path.moves), -12.0, delta=0.02)
        low = [m for m in path.moves if m.kind != "rapid" and m.z < -11.9]
        self.assertGreater(max(m.x for m in low) - min(m.x for m in low), 40)

    def test_it_never_cuts_deeper_than_its_depth_of_cut(self):
        """Over the steps of a coarse roughing, and with none at all: what is over the face goes off in layers, and it ends as finished."""
        corner = box(-1, -1, -6, 6, 41, 1) - Manifold.cylinder(60, 6, 6, 128).rotate((90, 0, 0)).translate((6, 50, -6))
        groove = Manifold.cylinder(100, 7, 7, 96, True).rotate((90, 0, 20)).translate((25, 20, 3))
        bowl = Manifold.sphere(9, 96).translate((25, 20, 4))
        for name, part in (("edge", box(0, 0, -10, 50, 40, 0) - corner), ("groove", box(0, 0, -10, 50, 40, 0) - groove),
                           ("bowl", box(0, 0, -10, 50, 40, 0) - bowl)):
            for ap, coarse in ((0.5, 2.5), (1.2, None)):
                with self.subTest(name, ap=ap, coarse=coarse):
                    finish = (B6, operation("surface_finish", B6, 0, -8, ae_mm=0.5, ap_mm=ap, entry="ramp"))
                    rough = (F6, operation("rough", F6, 0, -8, **{**ROUGH, "ap_mm": coarse}))
                    job = Job(part, (50, 40, 10), cell=0.2).run(*([rough] if coarse else []), finish)
                    self.clean(job)
                    self.nothing_left(job)

    def test_what_it_cannot_finish_is_said(self):
        corner = box(-1, -1, -6, 6, 41, 1) - Manifold.cylinder(60, 6, 6, 128).rotate((90, 0, 0)).translate((6, 50, -6))
        rounded, clamp = box(0, 0, -10, 50, 40, 0) - corner, [[-9, -5, -10, 8, 45, 3]]
        narrow = box(0, 0, -10, 50, 40, 0) - cylinder(25, 15, -3, 1, 4) - Manifold.cylinder(3, 0.5, 2, 64).translate((25, 15, -6))
        for part, keepout, code in ((rounded, clamp, "clamp_in_the_way"), (narrow, [], "not_reached")):
            with self.subTest(code):
                op, place = operation("surface_finish", B6, 0, -8, ae_mm=0.4), setup((50, 40, 10), keepout=keepout)
                path = generate(op, place, B6, part)
                self.assertEqual(path.moves, [])
                self.assertEqual([(n.code, n.level) for n in path.notices], [(code, "warning")])
                self.assertIsNotNone(path.notices[0].at)

    def test_no_operation_comes_out_empty_without_a_word(self):
        part = box(3, 3, -9, 47, 27, -1)
        job = Job(part, (50, 30, 10)).run((F6, operation("rough", F6, 0, -9, ap_mm=3, ae_mm=2.4)))
        path = generate(operation("rough", F6, 0, -9, ap_mm=3, ae_mm=2.4), job.setup, F6, part, job.sim.seen(job.setup))
        self.assertEqual((path.moves, [(n.code, n.level) for n in path.notices]), ([], [("nothing_to_cut", "info")]))

    def test_beside_a_wall_the_ball_does_not_bite_it(self):
        slope = Manifold.hull_points(np.array([(x, y, z) for y in (0, 40) for x, z in ((0, -10), (0, -8), (30, -2), (30, -10))],
                                              dtype=float))
        part = slope + box(30, 0, -10, 50, 40, 0)
        job = Job(part, (50, 40, 10), cell=0.15).run((F6, operation("rough", F6, 0, -8, ap_mm=0.5, ae_mm=3, leave_side_mm=0.2,
                                                                    leave_floor_mm=0.1)),
                                                     (B6, operation("surface_finish", B6, 0, -10, ae_mm=0.3)))
        self.clean(job)
        self.assertLess(job.over(), 60)

    def test_it_does_not_fall_into_a_hole_that_is_not_drilled_yet(self):
        slope = Manifold.hull_points(np.array([(x, y, z) for y in (0, 40) for x, z in ((0, -10), (0, -6), (50, -1), (50, -10))],
                                              dtype=float))
        part = slope - cylinder(25, 20, -11, 1, 9)
        job = Job(part, (50, 40, 10), holding="clamps").run(
            (F6, operation("rough", F6, 0, -6, ap_mm=1, ae_mm=3, leave_side_mm=0.2, leave_floor_mm=0.1,
                           holes=[hole(25, 20, 0, -10, 9.0, True)])),
            (B6, operation("surface_finish", B6, 0, -10, ae_mm=0.4)))
        self.clean(job)
        self.assertGreater(min(m.z for m in job.paths[-1].moves if math.hypot(m.x - 25, m.y - 20) < 4.5), -4.6)
        for c in job.sim.leftover():                             # and the slope, right up to its mouth
            self.assertLess(math.hypot(c.at[0] - 25, c.at[1] - 20), 4.6)

    def test_the_flat_facet_at_the_bottom_of_a_groove(self):
        for angle in (0.0, 30.0):
            with self.subTest(angle):
                groove = Manifold.cylinder(100, 8, 8, 32, True).rotate((90, 0, 0)).rotate((0, 360 / 64, 0)).translate((25, 20, 3))
                part = box(0, 0, -10, 50, 40, -1) - groove.translate((-25, -20, 0)).rotate((0, 0, angle)).translate((25, 20, 0))
                job = Job(part, (50, 40, 10), cell=0.15).run(
                    (F6, operation("face", F6, 0, -1, ap_mm=1, ae_mm=4)),
                    (F6, operation("rough", F6, -1, -6, ap_mm=0.5, ae_mm=3, leave_side_mm=0.2, leave_floor_mm=0.1)),
                    (B6, operation("surface_finish", B6, -1, -6, ae_mm=0.4)))
                self.clean(job)
                self.nothing_left(job)

    def test_heights_written_without_decimals_are_the_same(self):
        t = np.array([[[0, 0, 0], [10, 0, 5], [0, 10, 0]]], dtype=float)
        xy = np.array([[2.0, 2.0], [3.0, 1.0]])
        np.testing.assert_array_equal(Dropper(t, 1.5, True)(xy, -11), Dropper(t, 1.5, True)(xy, -11.0))

    def test_many_points_over_many_edges_do_not_take_the_memory(self):
        """Hundreds of edges under each point: a few points at a time, and the same heights as one by one."""
        mesh = Manifold.cylinder(4, 5, 2, 1500).to_mesh64()
        drop = Dropper(np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)], 3.0, True)
        xy = np.random.default_rng(3).uniform(-6, 6, (4000, 2))
        tracemalloc.start()
        try:
            got = drop(xy, -20.0)
            most = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(most, 200e6)
        np.testing.assert_array_equal(got[::40], np.concatenate([drop(p[None], -20.0) for p in xy[::40]]))

    def test_the_drop_against_going_through_every_point(self):
        """The height of the tool, by brute force over a fine cloud of points of the part: never under it, and over it by no more than
        what the cloud misses."""
        rng = np.random.default_rng(3)
        part = Manifold.sphere(6, 48).translate((0, 0, -6)) + box(3, -9, -12, 9, 2, -3) + Manifold.cylinder(8, 5, 1,
                                                                                                            32).translate((-7, 5, -12))
        mesh = part.to_mesh64()
        t = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
        fine = part.refine_to_length(0.12).to_mesh64()
        cloud = np.asarray(fine.vert_properties)[:, :3]
        xy = rng.uniform(-12, 12, (250, 2))
        for ball in (True, False):
            with self.subTest(ball=ball):
                got = Dropper(t, 2.0, ball)(xy, -20.0)
                for p, z in zip(xy, got):
                    d = np.hypot(cloud[:, 0] - p[0], cloud[:, 1] - p[1])
                    near = d <= 2.0
                    up = 2.0 - np.sqrt(4.0 - d[near] ** 2) if ball else 0.0
                    brute = max(-20.0, (cloud[near, 2] - up).max(initial=-20.0))
                    self.assertGreaterEqual(z, brute - 1e-5)
                    if brute > -20:
                        self.assertLess(z - brute, 0.1 if ball and brute > -13 else 9)


class Holes(Case):
    block = box(0, 0, -10, 60, 40, 0)

    def test_drill_by_pecks_as_a_canned_cycle(self):
        part = self.block - cylinder(20, 20, -11, 1, 5)
        op = operation("drill", D5, 0, -10, peck_mm=3, holes=[hole(20, 20, 0, -10, 5.0, True)])
        job = Job(part, (60, 40, 10), holding="clamps").run((D5, op))
        self.clean(job)
        self.nothing_left(job)
        path, tip = job.paths[0], 2.5 / math.tan(math.radians(59))
        cycle = path.cycles[0]
        self.assertAlmostEqual(cycle.z_bottom, -10 - tip - SHEET_THROUGH, places=3)
        self.assertEqual((cycle.x, cycle.y, cycle.z_retract, cycle.peck_mm, cycle.f), (20, 20, 1.0, 3, 300.0))
        before, inside = path.moves[cycle.start - 1], path.moves[cycle.start:cycle.end]
        self.assertEqual((before.x, before.y, before.z, inside[-1].z), (20, 20, 1.0, 1.0))
        downs = [m.z for m in inside if m.kind == "feed"]
        self.assertEqual(downs, [-2.0, -5.0, -8.0, -11.0, cycle.z_bottom])
        again = [b.z for a, b in zip(inside, inside[1:]) if b.kind == "rapid" and b.z < a.z]
        self.assertEqual(again, [-1.5, -4.5, -7.5, -10.5])

    def test_between_the_jaws(self):
        """In a vise a hole goes down between the jaws, right through the block; beside one of them, only to its top, and it is said."""
        jaws, tip = [[-20, -30, -10, 80, 0, -4], [-20, 40, -10, 80, 70, -4]], 2.5 / math.tan(math.radians(59))
        for kind, t, d, y, through, low, said in (
                ("drill", D5, 5.0, 20, True, -10 - tip - 0.3, []), ("drill", D5, 5.0, 20, False, -8, []),
                ("bore", F3, 5.0, 20, True, -10.3, []), ("bore", F3, 5.0, 20, False, -8, []),
                ("ream", RE, 5.0, 20, True, -10.3, []), ("drill", D5, 5.0, 4.6, True, -10 - tip - 0.3, []),
                ("drill", D5, 5.0, 4, True, -4, ["not_through"]), ("bore", F3, 5.0, 36, True, -4, ["not_through"]),
                ("drill", D5, 5.0, 4, False, -4, ["held_below"]), ("bore", F3, 5.0, 36, False, -4, ["held_below"])):
            with self.subTest(kind, y=y, through=through):
                z = -10 if through else -8
                part = self.block - cylinder(30, y, -11 if through else z, 1, d)
                op = operation(kind, t, 0, z, ap_mm=1.0, ae_mm=1.2, holes=[hole(30, y, 0, z, d, through)])
                job = Job(part, (60, 40, 10), grip_mm=6.0, keepout=jaws)
                if kind == "ream":
                    d48 = tool("drill", 4.8, tip_angle_deg=118, flute_length_mm=40.0, stickout_mm=50.0)
                    job.run((d48, operation("drill", d48, 0, z, holes=op.holes)))
                job.run((t, op))
                self.clean(job)
                self.assertAlmostEqual(min(m.z for m in job.paths[-1].moves), low, delta=0.01)
                self.assertEqual([n.code for n in job.paths[-1].notices if n.level != "info"], said)
                self.assertEqual([c.code for c in job.sim.holes()], ["hole_closed"] if said and through else [])

    def test_blind_holes_keep_their_bottom(self):
        tip = 2.0 / math.tan(math.radians(59))
        cone = Manifold.cylinder(tip, 0.0, 2.0, 128).translate((40, 20, -6 - tip))
        part = self.block - cylinder(20, 20, -6, 1, 4) - cylinder(40, 20, -6, 1, 4) - cone
        op = operation("drill", D4, 0, -6, holes=[hole(20, 20, 0, -6, 4.0), hole(40, 20, 0, -6, 4.0)])
        job = Job(part, (60, 40, 10)).run((D4, op))
        self.clean(job)
        flat, pointed = (c.z_bottom for c in sorted(job.paths[0].cycles, key=lambda c: c.x))
        self.assertAlmostEqual(flat, -6, delta=0.01)
        self.assertAlmostEqual(pointed, -6 - tip, delta=0.05)
        self.assertEqual([(n.code, n.at[0]) for n in job.notices], [("cone_left", 20)])

    def test_a_hole_that_begins_under_something_narrower_than_the_tool(self):
        """At the bottom of a well of 7 mm: a drill of 5 goes in; a spotting tool of 10 does not, and a drill does not under a roof."""
        part = self.block - cylinder(20, 20, -6, 1, 7) - cylinder(20, 20, -11, 1, 5)
        holes, wide = [hole(20, 20, -6, -10, 5.0, True)], tool("spot", 10.0, tip_angle_deg=90)
        job = Job(part, (60, 40, 10), holding="clamps").run(
            (wide, operation("spot", wide, -6, -9, holes=holes)), (D5, operation("drill", D5, -6, -10, holes=holes)))
        self.clean(job)
        self.assertEqual(job.paths[0].moves, [])
        self.assertEqual([n.code for n in job.notices], ["not_spotted"])
        roofed = self.block - cylinder(20, 20, -11, -6, 5)
        for t, kind in ((D5, "drill"), (tool("reamer", 5.0), "ream"), (tool("tap", 3.0), "tap"), (F3, "bore")):
            made = generate(operation(kind, t, -6, -10, ap_mm=1, manual=False, holes=holes), setup((60, 40, 10), holding="clamps"), t,
                            roofed)
            self.assertEqual(([n.code for n in made.notices], len(made.moves)), (["something_in_the_way"], 0), kind)

    def test_spot_then_drill_then_ream(self):
        part = self.block - cylinder(30, 20, -11, 1, 5)
        holes = [hole(30, 20, 0, -10, 5.0, True)]
        d48 = tool("drill", 4.8, tip_angle_deg=118, flute_length_mm=40.0, stickout_mm=50.0)
        job = Job(part, (60, 40, 10), holding="clamps").run((SP, operation("spot", SP, 0, -3, holes=holes)),
                                                            (d48, operation("drill", d48, 0, -10, holes=holes)))
        self.clean(job)
        self.assertAlmostEqual(min(m.z for m in job.paths[0].moves), -2.0)
        self.assertEqual(job.sim.leftover(), [])
        self.assertAlmostEqual(job.sim.leftover_max_mm, 0.1, delta=0.01)                     # what the reamer has to take
        job.run((RE, operation("ream", RE, 0, -10, holes=holes)))
        self.clean(job)
        self.nothing_left(job)
        self.assertTrue(all(m.kind == "feed" for m in job.paths[2].moves[2:-1]))

    def test_spot_with_a_bevel(self):
        part = self.block - cylinder(30, 20, -11, 1, 3) - Manifold.cylinder(2.5, 0, 2.5, 128).translate((30, 20, -2.0))
        holes = [hole(30, 20, 0, -10, 3.0, True)]
        job = Job(part, (60, 40, 10), holding="clamps").run((SP, operation("spot", SP, 0, -3, holes=holes, chamfer_mm=0.5)))
        self.clean(job)
        self.assertEqual(min(m.z for m in job.paths[0].moves), -2.0)

    def test_bore(self):
        for d, through in ((22.0, True), (9.0, False), (30.0, False), (6.6, True)):
            with self.subTest(d):
                part = self.block - cylinder(30, 20, -11 if through else -7, 1, d, 256)
                z = -10 if through else -7
                job = Job(part, (60, 40, 10), holding="clamps").run(
                    (F6, operation("bore", F6, 0, z, ap_mm=1.0, ae_mm=2.4, holes=[hole(30, 20, 0, z, d, through)])))
                self.clean(job)
                self.nothing_left(job)
                self.assertAlmostEqual(job.over(), 0, delta=math.pi * d * -z * 0.01 + 0.1)
                arcs = [m for m in job.paths[0].moves if m.kind in ("cw", "ccw")]
                self.assertEqual({m.kind for m in arcs}, {"ccw"})                               # climb, inside a hole
                self.assertAlmostEqual(max(math.hypot(m.i, m.j) for m in arcs), d / 2 - 3, delta=1e-3)

    def test_bore_to_size_after_roughing_only_goes_round_the_wall(self):
        part = self.block - cylinder(30, 20, -11, 1, 22, 256)
        holes = [hole(30, 20, 0, -10, 22.0, True)]
        job = Job(part, (60, 40, 10), holding="clamps").run(
            (F6, operation("bore", F6, 0, -10, ap_mm=1.0, ae_mm=2.4, leave_side_mm=0.2, holes=holes)),
            (F6, operation("bore", F6, 0, -10, ap_mm=5.0, ae_mm=2.4, holes=holes)))
        self.clean(job)
        self.assertEqual({round(math.hypot(m.i, m.j), 2) for m in job.paths[1].moves if m.kind == "ccw"}, {8.0})
        self.nothing_left(job)

    def test_what_cannot_be_is_refused(self):
        part = self.block - cylinder(20, 20, -11, 1, 4)
        for t, kind in ((D5, "drill"), (F6, "bore"), (RE, "ream")):
            with self.subTest(kind):
                path = generate(operation(kind, t, 0, -10, holes=[hole(20, 20, 0, -10, 4.0, True)]), setup((60, 40, 10)), t, part)
                self.assertEqual((path.moves, [(n.code, n.level) for n in path.notices]), ([], [("tool_too_big", "error")]))
        path = generate(operation("bore", F3, 0, -10, holes=[hole(40, 20, 0, -10, 8.0, True)]), setup((60, 40, 10)), F3, part)
        self.assertEqual((path.moves, [n.code for n in path.notices]), ([], ["something_in_the_way"]))

    def test_by_hand_there_are_no_moves(self):
        t = tool("tap", 3.0, thread="M3")
        self.assertEqual(generate(operation("tap", t, 0, -8, manual=True, holes=[hole(9, 9, 0, -8, 2.5)]), setup((20, 20, 10)), t,
                                  self.block).moves, [])
        path = generate(operation("tap", t, 0, -8, feed_mm_min=250.0, holes=[hole(9, 9, 0, -8, 2.5)]), setup((20, 20, 10)), t, self.block)
        self.assertEqual([(m.kind, m.z, m.f) for m in path.moves[1:]],
                         [("rapid", 1.0, 0.0), ("feed", -8.0, 250.0), ("feed", 1.0, 250.0), ("rapid", 5.0, 0.0)])


class Edges(Case):
    def test_a_bevel_the_part_has(self):
        """Around the top of a block, one millimetre at 45°; and not on the wall that goes on up."""
        def frustum(x0, y0, x1, y1, z0, z1, c):
            return Manifold.hull_points(np.array([(x, y, z0) for x in (x0, x1) for y in (y0, y1)]
                                                 + [(x, y, z1) for x in (x0 + c, x1 - c) for y in (y0 + c, y1 - c)], dtype=float))
        part = box(5, 5, -10, 55, 35, -4) + frustum(5, 5, 55, 35, -4, -3, 1.0) + box(20, 5, -10, 40, 35, 0)
        job = Job(part, (60, 40, 10), cell=0.15).run((F6, operation("rough", F6, 0, -10, ap_mm=1, ae_mm=2.4)),
                                                     (F6, operation("contour_finish", F6, 0, -10)),
                                                     (CH, operation("chamfer", CH, 0, -10, chamfer_mm=1.0)))
        self.clean(job)
        self.assertTrue(all(c.value_mm < 1.0 for c in job.sim.leftover() if c.value_mm), job.sim.leftover())     # beside the middle block
        self.assertLess(job.over(), 25)

    def test_breaking_the_edges_of_a_part_drawn_sharp(self):
        part = box(5, 5, -10, 55, 35, 0) - box(20, 12, -4, 40, 28, 1)
        job = Job(part, (60, 40, 10), cell=0.15).run((F6, operation("rough", F6, 0, -10, ap_mm=2, ae_mm=2.4)),
                                                     (F6, operation("contour_finish", F6, 0, -10)))
        before = job.over()
        job.run((CH, operation("chamfer", CH, 0, -1, chamfer_mm=0.4)))
        self.clean(job)
        self.assertAlmostEqual(before - job.over(), (2 * 80 + 2 * 36) * 0.4 ** 2 / 2, delta=5)
        deeper = operation("chamfer", CH, 0, -1, chamfer_mm=0.2)
        fresh = Job(part, (60, 40, 10), cell=0.15).run((F6, operation("rough", F6, 0, -10, ap_mm=2, ae_mm=2.4)))
        fresh.sim.tools[CH.id] = CH
        self.assertEqual(codes(fresh.sim.run(deeper, job.paths[-1])), ["gouge"])                       # 0.4 where 0.2 were asked for

    def test_a_wide_bevel_goes_in_several_passes(self):
        """The cone of a countersunk screw, around its hole, and a bevel in a sheet, where the tool opens its own way: each pass takes off, sideways,
        what is published for a tool of 6 mm at the most. If the cone is wider than the edge of the tool, it is said."""
        block, most = box(0, 0, -8, 40, 30, 0), 0.08 * 6 * 1.15
        bevelled = Manifold.hull_points(np.array([(x, y, -2.0) for x in (6, 34) for y in (6, 24)] + [(x, y, 0) for x in (8, 32) for y in (8, 22)],
                                                 dtype=float)) + box(6, 6, -8, 34, 24, -2)
        for name, part, wide, solid in (("screw", 2.25, 2.25, 0.0), ("wide screw", 3.3, 3.1, 0.0), ("sheet", bevelled, 2.0, 1.0)):
            with self.subTest(name):
                op, steps = operation("chamfer", CH, 0, -4, ap_mm=wide, ae_mm=wide, entry="outside"), []
                if not solid:
                    r, d = part, tool("drill", 2 * part, tip_angle_deg=118)
                    part = block - cylinder(20, 15, -9, 1, 2 * r) - Manifold.cylinder(wide, r, r + wide, 128).translate((20, 15, -wide))
                    steps = [(d, operation("drill", d, 0, -8, holes=[hole(20, 15, -wide, -8, 2 * r, True)]))]
                job = Job(part, (40, 30, 8), holding="clamps").run(*steps, (CH, op))
                self.clean(job)
                if wide > 3:
                    self.assertEqual((job.paths[-1].moves, [n.code for n in job.notices]), ([], ["not_reached"]))
                    self.assertIn("3.1 mm wide", job.notices[0].text.en)
                    continue
                self.assertEqual(job.notices, [])
                level = sorted({round(m.z, 3) for a, m in zip(job.paths[-1].moves, job.paths[-1].moves[1:]) if m.kind != "rapid" and a.z == m.z},
                               reverse=True)
                self.assertGreater(len(level), 3)
                self.assertLess(max(a - b for a, b in zip(level, level[1:])), most)
                self.assertAlmostEqual(level[0], level[-1] + wide + solid, delta=most)
                self.assertLess(job.over(), 1 if not solid else 1e9)

    def test_no_bevel(self):
        path = generate(operation("chamfer", CH, 0, -10), setup((60, 40, 10)), CH, box(5, 5, -10, 55, 35, 0))
        self.assertEqual((path.moves, [n.code for n in path.notices]), ([], ["no_edge"]))


class CuttingOut(Case):
    def test_around_the_part_with_tabs(self):
        part = box(10, 10, -5, 60, 45, 0) - box(20, 20, -6, 35, 35, 1) - box(55, 10, -6, 61, 20, 1)
        op = operation("cutout", F3, 0, -5.3, ap_mm=1.2, entry="ramp", tabs={"count": 4, "width_mm": 4, "height_mm": 1.2})
        job = Job(part, (70, 55, 5), holding="tabs").run((F3, op))
        self.clean(job)
        self.assertEqual(min(m.z for m in job.paths[0].moves), -5.3)
        field = job.sim.fields["s1"]
        tabs = (field.length == 0) & (field.h > -5) & (field.h < -3)
        name, count = ndimage.label(tabs)
        self.assertEqual(count, 4)
        for size in ndimage.sum(tabs, name, range(1, 5)) * CELL ** 2 / 3:                            # across a kerf 3 mm wide
            self.assertTrue(4 <= size <= 4 + 3 + 1.5, size)  # what the round of the tool and the slope add
        left = job.sim.leftover()
        self.assertEqual(sum(c.code == "tabs_left" for c in left), 1)
        self.assertEqual({(round(c.at[0]), round(c.at[1])) for c in left if c.code == "leftover" and c.value_mm and c.at[0] > 45},
                         {(55, 19)})

    def test_after_a_tab_it_goes_down_by_the_ramp(self):
        """Also with the tabs so near that a whole ramp does not fit between them. The bottom is cut from one tab to the next."""
        for size, stock, t, more in (((50, 35), (70, 55, 5), F3, {"ap_mm": 1.2, "ramp_deg": 3.0}),
                                     ((50, 35), (70, 55, 5), F6, {"ap_mm": 0.64, "ramp_deg": 2.0, "strategy": "conventional"}),
                                     ((14, 12), (34, 32, 5), F3, {"ap_mm": 1.0, "ramp_deg": 3.0})):
            for high in (0.8, 2.5):
                with self.subTest(size, high=high, ap=more["ap_mm"]):
                    part = box(10, 10, -5, 10 + size[0], 10 + size[1], 0)
                    op = operation("cutout", t, 0, -5.3, entry="ramp", tabs={"count": 4, "width_mm": 4, "height_mm": high}, **more)
                    job = Job(part, stock, holding="tabs", cell=0.1).run((t, op))
                    self.clean(job)
                    self.assertEqual([d for d in drops(job.paths[0], more["ramp_deg"] + 0.1) if d[3] < -0.01], [])
                    field, r = job.sim.fields["s1"], t.d_mm / 2
                    x, y = np.meshgrid(field.xs, field.ys)
                    out = np.hypot(np.maximum(np.maximum(10 - x, x - 10 - size[0]), 0), np.maximum(np.maximum(10 - y, y - 10 - size[1]), 0))
                    middle = np.abs(out - r) < 0.2                                      # the line the middle of the tool goes along
                    self.assertAlmostEqual(field.h[middle].max(), -5 + high, places=3)
                    name, count = ndimage.label((np.abs(out - r) < r - 0.2) & (field.h > -5.29))
                    self.assertEqual(count, 4)
                    for area in ndimage.sum(middle & (field.h > -5.29), name, range(1, 5)) * 0.1 ** 2 / 0.4:
                        self.assertAlmostEqual(area, 4, delta=0.4)                      # as long as was asked for, and no wedge after it

    def held_by(self, sim, id, part, d) -> list:
        """The tabs that join the part to the frame, from the moves alone, without the grid: [(x, y, mm² of the part they touch)]."""
        f, z = sim.fields[id], np.arange(-sim.fields[id].setup.stock_mm[2] + 0.05, 0, 0.1)
        inner = max((shapely.Polygon(p) for p in part.project().to_polygons()), key=lambda p: p.area)
        ring = inner.buffer(d / 2).exterior
        at = shapely.line_interpolate_point(ring, np.arange(0, ring.length, 0.5))
        ways = [shapely.get_coordinates(shapely.line_interpolate_point(e, shapely.line_locate_point(e, at)))
                for e in (inner.buffer(-0.1).exterior, inner.buffer(0.2).exterior, ring, inner.buffer(d + 0.7).exterior)]
        joined = np.logical_and.reduce([[sim._left_at(f, np.column_stack([np.tile(q, (len(z), 1)), z])) for q in way] for way in ways])
        name, _ = ndimage.label(np.roll(joined.any(axis=1), -int(np.argmin(joined.any(axis=1)))))          # begun where there is none
        name = np.roll(name, int(np.argmin(joined.any(axis=1))))
        return [(*ways[2][name == k].mean(axis=0), joined[name == k].sum() * 0.5 * 0.1) for k in range(1, name.max() + 1)]

    def test_each_tab_at_the_height_the_part_gets_to_its_outline(self):
        """A plate that only gets down to the bottom of the sheet on one edge, on one half or nowhere: with all the tabs at the bottom, it hung
        from one of them. What the other setup took off outside it is no sheet to hold it by."""
        plate = box(20, 20, -9, 80, 60, -5)
        over = [[1, 0, 0, 0], [0, -1, 0, 80], [0, 0, -1, -14], [0, 0, 0, 1]]
        for name, part in (("one edge", plate + box(20, 20, -13, 80, 28, -5) + box(20, 52, -9, 80, 60, -1)),
                           ("one half", box(20, 20, -13, 50, 60, -10) + box(50, 20, -4, 80, 60, -1) + box(46, 20, -13, 54, 60, -1)),
                           ("a lip", box(20, 20, -8, 80, 60, -6) + box(25, 25, -13, 75, 55, -1)),
                           ("a thin lip", box(20, 20, -8, 80, 60, -7) + box(25, 25, -13, 75, 55, -1))):
            with self.subTest(name):
                down, up = setup((100, 80, 14), holding="tabs", up=(0, 0, -1), matrix=over), setup((100, 80, 14), "s2", 2, holding="tabs")
                sim = S.Simulator([down, up], part, box(0, 0, -14, 100, 80, 0), [F6], cell=CELL)
                seen = part.transform(np.array(over, dtype=float)[:3])
                tabs = {"count": 4, "width_mm": 6, "height_mm": 2.0}
                for s, solid, op in ((down, seen, operation("rough", F6, 0, -13, "s1", ap_mm=1.5, ae_mm=2.5)),
                                     (up, part, operation("rough", F6, 0, -13, "s2", ap_mm=1.5, ae_mm=2.5)),
                                     (up, part, operation("cutout", F6, 0, -14.3, "s2", ap_mm=1.5, entry="ramp", tabs=tabs))):
                    path = generate(op, s, F6, solid, sim.seen(s))
                    self.assertEqual([(c.code, c.value_mm, c.at) for c in sim.run(op, path) if c.level != "info"], [], op.id)
                self.assertEqual([n for n in path.notices if n.code == "fewer_tabs"], [])
                self.assertEqual([c for c in sim.leftover() if c.code == "leftover"], [])
                held = self.held_by(sim, "s2", part, 6.0)
                self.assertEqual(len(held), 4, held)
                self.assertGreater(min(area for _, _, area in held), 5 if name == "a thin lip" else 10, held)
                turn = np.sort([math.atan2(y - 40, x - 50) for x, y, _ in held])
                self.assertLess(np.diff(np.append(turn, turn[0] + 2 * math.pi)).max(), math.radians(130))

    def test_two_tabs_at_least(self):
        """Around the smallest parts there is not much room: two, one opposite the other, before leaving it hanging from one."""
        for size, stock in ((5, 41), (10, 46)):
            part = box(18, 18, -5, 18 + size, 18 + size, 0)
            op = operation("cutout", F6, 0, -5.3, ap_mm=0.8, entry="ramp", tabs={"count": 4, "width_mm": 6, "height_mm": 1.5})
            job = Job(part, (stock, stock, 5), holding="tabs").run((F6, op))
            self.clean(job)
            self.assertEqual([n.code for n in job.notices], ["fewer_tabs"])
            (xa, ya, _), (xb, yb, _) = self.held_by(job.sim, "s1", part, 6.0)
            self.assertGreater(math.hypot(xa - xb, ya - yb), size + 4)

    def test_roughing_inside_leaves_the_frame(self):
        part = box(10, 10, -5, 60, 45, 0) - box(20, 20, -3, 35, 35, 1) - cylinder(48, 28, -6, 1, 12)
        job = Job(part, (70, 55, 5), holding="tabs").run((F3, operation("rough", F3, 0, -5, ap_mm=1.5, ae_mm=1.2, leave_side_mm=0.2)),
                                                         (F3, operation("contour_finish", F3, 0, -5, ap_mm=2.5)))
        self.clean(job)
        self.assertAlmostEqual(job.over(), (70 * 55 - 50 * 35) * 5 + (4 - math.pi) * 1.5 ** 2 * 3, delta=5)
        outside = generate(operation("rough", F3, 0, -5, ap_mm=1.5, ae_mm=1.2), job.setup, F3, part, inside=False)
        self.assertTrue(any(m.x < 9 for m in outside.moves))

    def test_a_step_that_gets_to_the_outline(self):
        """Outside there is sheet, not air: the finishing pass of its wall does not go through what nobody has roughed."""
        plate, wheel, frame = box(20, 20, -10, 70, 60, -5), cylinder(45, 40, -10, -5, 42), (90, 80, 10)
        for name, part in (("across", plate + box(35, 20, -5, 55, 60, 0)), ("3 mm in", plate + box(35, 23, -5, 55, 57, 0)),
                           ("corner", plate + box(20, 20, -5, 35, 35, 0)), ("wheel", wheel + cylinder(45, 40, -5, 0, 36))):
            for ap in (0.6, 3.0):
                with self.subTest(name, ap=ap):
                    job = Job(part, frame, holding="tabs")
                    job.run((F6, operation("rough", F6, 0, -10, ap_mm=ap, ae_mm=2.5, leave_side_mm=0.1, leave_floor_mm=0.1)),
                            (F6, operation("floor_finish", F6, 0, -10, ap_mm=0.1, ae_mm=2.5)),
                            (F6, operation("contour_finish", F6, 0, -10, ap_mm=1.8 * ap, ae_mm=0.1)))
                    self.clean(job)
                    self.assertGreater(min(m.x for p in job.paths for m in p.moves if m.kind == "feed"), 20 - 2 * 6)

    def wedge(self, x, foot, y0, y1, degrees):
        """What a step 5 mm deep leaves standing, with the wall at `foot` leaning back."""
        top = foot - 5 * math.tan(math.radians(degrees))
        return Manifold.hull_points(np.array([(a, y, z) for y in (y0, y1) for a, z in ((x, -5.0), (foot, -5.0), (x, 0.0), (top, 0.0))]))

    def end_to_end(self, path, foot, y0, y1):
        """The pass along the wall at `foot` gets to both ends of it at every height."""
        goes = [m for m in path.moves if m.kind == "feed" and m.x > foot - 1]
        self.assertEqual(len({round(m.z, 2) for m in goes}), math.ceil(5 / 0.72))
        for z in {round(m.z, 2) for m in goes}:
            ends = [m.y for m in goes if abs(m.z - z) < 0.01]
            self.assertLess(min(ends), y0 + 0.1)
            self.assertGreater(max(ends), y1 - 0.1)

    def test_a_wall_that_leans_and_gets_to_the_outline(self):
        """The sheet beside the rest of the outline, that nobody has roughed, is not what its finishing pass finds, nor what is under a
        clamp: over the wall there is no more left than the steps from one height to the next."""
        plate, one, short = box(8, 8, -8, 44, 34, -5), self.wedge(8, 24, 8, 34, 10), self.wedge(20, 25, 16, 26, 10)
        bowl = box(8, 8, -10, 70, 34, -5) + self.wedge(8, 46, 8, 34, 10) - Manifold.sphere(8, 96).translate((22, 21, 5))
        for name, part, foot, y0, y1, degrees, clamps in (
                ("10°", plate + one, 24, 8, 34, 10, []), ("30°", plate + self.wedge(8, 24, 8, 34, 30), 24, 8, 34, 30, []),
                ("beside a straight one", plate + box(8, 8, -5, 24, 34, 0) + short, 25, 17, 25, 10, []),
                ("beside a bowl, that the pass does not open", bowl, 46, 8, 34, 10, []),
                ("held by clamps", plate + one, 24, 8, 34, 10, [[0, 0, 0, 3, 10, 6]]),
                ("under a clamp", plate + one, 24, 16, 34, 10, [[18, 0, 0, 36, 12, 6]])):
            with self.subTest(name):
                x0, _, z0, x1, _, _ = part.bounding_box()
                job = Job(part, (x1 + 8, 42, -z0), holding="clamps" if clamps else "tabs", keepout=clamps).run(
                    (F6, operation("rough", F6, 0, -5, ap_mm=0.65, ae_mm=2.5, leave_side_mm=0.1, leave_floor_mm=0.1)),
                    (F6, operation("floor_finish", F6, 0, -5, ae_mm=2.5)), (F6, operation("contour_finish", F6, 0, -5, ap_mm=0.72, ae_mm=0.1)),
                    inside=True)
                self.clean(job)
                over = box(foot - 5, y0, -4.9, foot + 1, y1, 0)
                left = (job.sim.state(job.setup) ^ over).volume() - (part ^ over).volume()
                self.assertLess(left, 1.2 * (y1 - y0) * 5 * 0.72 * math.tan(math.radians(degrees)) / 2)
                self.end_to_end(job.paths[-1], foot, y0, y1)

    def test_what_is_past_the_end_of_a_wall_is_not_beside_it(self):
        """Out there the roughing leaves its skin over the floor, that is not of the part. Beside the wall, a strip like that is too much:
        the pass goes only between two of them, and neither comes in nor goes out through them."""
        part = box(8, 8, -8, 44, 34, -5) + self.wedge(8, 24, 8, 34, 10)
        op = operation("contour_finish", F6, 0, -5, ap_mm=0.72, ae_mm=0.1)
        for y0, y1, goes in ((6, 36, True), (15, 27, False)):
            with self.subTest(goes=goes):
                stock = box(0, 0, -8, 52, 42, -4.9) - box(20, y0, -5, 53, y1, 0) + self.wedge(8, 24.1, 8, 34, 10)
                path = generate(op, setup((52, 42, 8), holding="tabs"), F6, part, stock)
                if goes:
                    self.end_to_end(path, 24, 8, 34)
                else:
                    low = [m.y for m in path.moves if m.kind != "rapid" and m.z < -4.99]
                    self.assertGreater(max(low, default=0) - min(low, default=0), 5.8)
                    self.assertGreater(min(low), y0 + 3 - 0.1)
                    self.assertLess(max(low), y1 - 3 + 0.1)

    def test_a_curve_that_gets_to_the_outline(self):
        """Half a cylinder across the sheet: at each height the wall ends further out."""
        part = box(20, 20, -14, 70, 50, -10) + (cylinder(0, 0, 0, 30, 24).rotate((90, 0, 0)).translate((45, 50, -12)) ^ box(20, 20, -12, 70, 50, 0))
        job = Job(part, (90, 70, 14), holding="tabs").run((F6, operation("rough", F6, 0, -14, ap_mm=0.6, ae_mm=2.5, leave_side_mm=0.1)),
                                                          (F6, operation("contour_finish", F6, 0, -14, ap_mm=0.6, ae_mm=0.1)))
        self.assertEqual([(c.code, c.op, c.value_mm) for c in job.checks if c.level == "error"], [])

    def test_a_depth_of_cut_higher_than_the_slope(self):
        """At the lower level alone the part fills everything: it goes also in between, or all is left for the finishing."""
        part = box(0, 0, -10, 40, 30, -5) + Manifold.hull_points(np.array(
            [(x, y, z) for x in (0.0, 40.0) for y, z in ((0.0, -5.0), (30.0, -5.0), (5.0, 0.0), (25.0, 0.0))]))
        for ap in (1.0, 5.0, 22.0):
            job = Job(part, (40, 30, 10)).run((F6, operation("rough", F6, 0, -5, ap_mm=ap, ae_mm=2.4)))
            self.assertTrue(job.paths[0].moves)
            left = job.sim.state(job.setup) - part
            self.assertLess(left.volume(), 2 * 40 * 5 * 1.5 / 2 + 5, ap)

    def test_the_gaps_of_the_outline_the_wide_tool_does_not_get_into(self):
        """Slots of 3 mm in the outline: with the radius of the tool that cuts out, they are roughed before it; the frame, not. And cutting
        out, it is said that the wide tool does not fit there only if something is left."""
        part = box(10, 10, -5, 60, 45, 0)
        for x in (20, 32, 44):
            part -= box(x, 38, -6, x + 3, 46, 1) + cylinder(x + 1.5, 38, -6, 1, 3)
        cut = operation("cutout", F6, 0, -5.3, ap_mm=1.5, entry="ramp", tabs={"count": 4, "width_mm": 4, "height_mm": 1.2})
        gaps = operation("rough", F2, 0, -5, ap_mm=1.0, ae_mm=0.8)
        for inside, done in ((True, False), (3.0, True), (2.0, True)):
            with self.subTest(inside=inside):
                job = Job(part, (70, 55, 5), holding="tabs", cell=0.15).run((F2, gaps), inside=inside)
                wide = {round(m.y) for m in job.paths[0].moves if m.kind == "feed" and m.z < 0}
                self.assertEqual(bool(wide), done)
                self.assertLess(max(wide, default=0), 48)
                before = job.over()
                job.run((F6, cut))
                self.clean(job)
                stays = [c.value_mm for c in job.sim.leftover() if c.code == "leftover"]
                self.assertTrue(stays == [] if done else max(stays) > 1.4, stays)
                said = [n for n in job.paths[1].notices if n.code == "not_reached"]
                self.assertEqual(len([n for n in said if n.at and 38 < n.at[1] < 46]), 0 if done else 3)
                self.assertEqual(len(said), 0 if done else 3)
                self.assertGreater(before, (70 * 55 - 50 * 35 - 3 * 3 * 4) * 5)           # into the frame, less than the wide tool will

    def test_a_clamp_on_the_way(self):
        path = generate(operation("cutout", F3, 0, -5.3), setup((70, 55, 5), holding="clamps", keepout=[[0, 20, 0, 12, 30, 5]]), F3,
                        box(10, 10, -5, 60, 45, 0))
        self.assertEqual((path.moves, [(n.code, n.level) for n in path.notices]), ([], [("clamp_in_the_way", "error")]))


class BothSides(Case):
    def test_a_part_made_from_above_and_from_below(self):
        """Faced on both sides, a pocket on each, the walls half and half, a hole right through: at the end, the part and nothing else."""
        part = box(3, 3, -13, 57, 47, -1) - box(10, 10, -5, 30, 40, 0) - cylinder(45, 25, -14, -8, 14, 128) - cylinder(45, 25, -14, 0, 5)
        for x, y in ((10, 10), (10, 40), (30, 10), (30, 40)):                          # corners the tool can do
            sx, sy = (1 if x == 10 else -1), (1 if y == 10 else -1)
            square = box(min(x, x + 2 * sx), min(y, y + 2 * sy), -5, max(x, x + 2 * sx), max(y, y + 2 * sy), -1)
            part += square - cylinder(x + 2 * sx, y + 2 * sy, -6, 0, 4, 128)
        over = [[1, 0, 0, 0], [0, -1, 0, 50], [0, 0, -1, -14], [0, 0, 0, 1]]
        up, down = setup((60, 50, 14), grip_mm=3.0), setup((60, 50, 13), "s2", 2, (0, 0, -1), over, grip_mm=5.0)
        block, below = box(0, 0, -14, 60, 50, 0), part.transform(np.array(over, dtype=float)[:3])
        sim = S.Simulator([up, down], part, block, [F6, F3, D5], cell=CELL)
        for s, seen, low, floors, drilled in ((up, part, -9, -5, [hole(45, 25, -1, -8, 5.0, True)]),
                                              (down, below, -7, -6, [hole(45, 25, -6, -13, 5.0, True)])):
            steps = [(F6, operation("face", F6, 0, -1, s.id, ap_mm=1, ae_mm=4)),
                     (F6, operation("rough", F6, -1, low, s.id, holes=drilled, **ROUGH)),
                     (F3, operation("floor_finish", F3, -1, floors, s.id, ae_mm=1.5)),
                     (F3, operation("contour_finish", F3, -1, low, s.id, ap_mm=3, holes=drilled))]
            if s is up:
                steps.append((D5, operation("drill", D5, -1, -8, s.id, peck_mm=3, holes=drilled)))
            for t, op in steps:
                path = generate(op, s, t, seen, sim.seen(s))
                self.assertEqual([(c.code, c.value_mm, c.at) for c in sim.run(op, path) if c.level != "info"], [], op.id)
        self.assertEqual([c for c in sim.leftover() if c.value_mm], [])
        self.assertAlmostEqual(sim.remaining_volume(), part.volume(), delta=30)
        made = sim.state("s2").transform(np.linalg.inv(np.array(over, dtype=float))[:3])
        walls = (2 * (54 + 44) * 12 + 100 * 4 + math.pi * (14 * 5 + 5 * 7))
        self.assertLess((part - made).volume(), walls * CELL / 4)                      # the mesh to look at is as good as its grid
        self.assertLess((made - part).volume(), walls * CELL / 4)

    def test_a_jaw_in_the_way_of_a_wall_is_said_only_if_something_is_left_there(self):
        """The jaws of the second setup keep the tool from the lower half of two walls. The first one had made it, or left its 0.3 mm on, or
        had not got there. What the tool takes above them, down to where the first setup got, is not there either."""
        part, over = box(25, 3, -12, 35, 47, 0), [[1, 0, 0, 0], [0, -1, 0, 50], [0, 0, -1, -12], [0, 0, 0, 1]]
        part += cylinder(25, 25, -12, 0, 44, 128) + cylinder(35, 25, -12, 0, 44, 128)
        below = part.transform(np.array(over, dtype=float)[:3])
        for name, low, jaw, finished, stays in (("made", -9, 3, True, 0), ("roughed", -9, 3, False, 0.3),
                                                ("not there yet", -4, 0, True, 2.75)):
            with self.subTest(name):
                jaws = [[-10, -15, -12, 70, jaw, -6], [-10, 50 - jaw, -12, 70, 65, -6]]
                up, down = setup((60, 50, 12), grip_mm=2.0), setup((60, 50, 12), "s2", 2, (0, 0, -1), over, grip_mm=4.0, keepout=jaws)
                sim, notices = S.Simulator([up, down], part, box(0, 0, -12, 60, 50, 0), [F6], cell=CELL), []
                for s, seen, z in ((up, part, low), (down, below, -7)):
                    for op in (operation("rough", F6, 0, z, s.id, **ROUGH), operation("contour_finish", F6, 0, z, s.id, ap_mm=2)):
                        if s is up and op.kind == "contour_finish" and not finished:
                            continue
                        path = generate(op, s, F6, seen, sim.seen(s))
                        self.assertEqual([(c.code, c.value_mm, c.at) for c in sim.run(op, path) if c.level != "info"], [], op.id)
                        notices = path.notices
                self.assertAlmostEqual(sim.leftover_max_mm if sim.leftover() else 0, stays, delta=0.05)
                self.assertEqual({(n.code, n.level) for n in notices}, {("clamp_in_the_way", "warning")} if stays else set())
                for n in notices:
                    self.assertTrue(min(n.at[1], 50 - n.at[1]) < 7 and n.at[2] == -7, n.at)


class Words(Case):
    def test_in_spanish_the_decimals_go_with_a_comma(self):
        mill, ball, drill = tool("flat", 6.35), tool("ball", 6.35), tool("drill", 4.2, tip_angle_deg=118, flute_length_mm=40.0)
        part = box(0, 0, -12, 60, 50, 0) - box(12, 10, -5.27, 42, 40, 1) - cylinder(50, 25, -4.13, 1, 4.2)
        groove = Manifold.cylinder(100, 1.2, 1.2, 48, True).rotate((90, 0, 0)).translate((6, 20, 0.2))
        job = Job(part - groove, (60, 50, 12), grip_mm=5.33).run(
            (mill, operation("rough", mill, 0, -12, **ROUGH)), (mill, operation("floor_finish", mill, 0, -5.61, ae_mm=1.5, levels=[-5.61])),
            (drill, operation("drill", drill, 0, -4.13, holes=[hole(50, 25, 0, -4.13, 4.2)])),
            (ball, operation("surface_finish", ball, 0, -2, ae_mm=0.5, ap_mm=1.0)))
        self.assertLessEqual({"not_reached", "held_below", "cone_left", "no_floor"}, {n.code for n in job.notices})
        english, spanish = decimals([n.text for n in job.notices])
        self.assertGreater(len(english), 4)
        self.assertEqual(spanish, set())


class SeenFromTheSide(Case):
    SIDE = [[1, 0, 0, 0], [0, 0, 1, 14], [0, -1, 0, 0], [0, 0, 0, 1]]

    def made(self, corner, finished=True):
        """A step with a round inner corner, cut from above and then looked at from its front."""
        step = box(0, 7, -14, 20, 40, 1) - (box(17, 7, -14, 20, 10, 1) - cylinder(17, 10, -15, 2, 6, 256))
        part = box(0, 0, -14, 60, 40, 0) - box(-1, 10, -15, 20, 41, 1) - (step if corner else box(-1, 7, -15, 20, 41, 1))
        up, side = setup((60, 40, 14)), setup((60, 14, 40), "s2", 2, (0, -1, 0), self.SIDE)
        sim = S.Simulator([up, side], part, box(0, 0, -14, 60, 40, 0), [F6, D5], cell=CELL)
        steps = [operation("rough", F6, 0, -14, **ROUGH)] + [operation("contour_finish", F6, 0, -14, ap_mm=7)] * finished
        for op in steps:
            sim.run(op, generate(op, up, F6, part, sim.seen(up)))
        sim.seen(side)
        return sim, sim.leftover()

    def test_a_round_corner_of_the_radius_of_the_tool_is_not_left_over(self):
        sim, left = self.made(True)
        self.assertEqual([(c.value_mm, c.setup, c.at) for c in left], [])
        self.assertLess(sim.leftover_max_mm, 0.05)

    def test_the_allowance_of_the_roughing_is(self):
        sim, left = self.made(True, finished=False)
        self.assertTrue(left)
        self.assertAlmostEqual(sim.leftover_max_mm, 0.3 * math.sqrt(2), delta=0.04)      # in the corner, across


class Spoiled(Case):
    """Right moves, spoiled one thing at a time."""
    part = box(3, 3, -12, 57, 47, 0) - box(12, 10, -5, 42, 40, 1)

    @classmethod
    def setUpClass(cls):
        cls.job = Job(cls.part, (60, 50, 12)).run((F6, operation("rough", F6, 0, -12, **ROUGH)))
        cls.op = operation("contour_finish", F6, 0, -12, ap_mm=6)
        cls.path = generate(cls.op, cls.job.setup, F6, cls.part, cls.job.sim.seen("s1"))

    def caught(self, path=None, op=None, t=F6, **more):
        sim = S.Simulator([setup((60, 50, 12), **more)], self.part, self.job.block, [t], Machine("grbl", travel_mm=(120, 120, 80)),
                          cell=CELL)
        rough = operation("rough", F6, 0, -12, **ROUGH)
        sim.tools[F6.id] = F6
        sim.run(rough, self.job.paths[0])
        sim.tools[t.id] = t
        return codes(sim.run(op or self.op, path or self.path))

    def changed(self, change):
        path = copy.deepcopy(self.path)
        change(path.moves)
        return path

    def test_as_it_is(self):
        self.assertEqual(self.caught(), [])

    def test_moved_three_tenths(self):
        for dx, dy in ((0.3, 0), (0, 0.3), (-0.3, 0), (0.05, 0.05)):
            def shift(moves, dx=dx, dy=dy):
                for m in moves:
                    m.x, m.y = m.x + dx, m.y + dy
            self.assertIn("gouge", self.caught(self.changed(shift)))

    def test_deeper(self):
        def sink(moves):
            for m in moves:
                m.z -= 0.1
        self.assertIn("gouge", self.caught(self.changed(sink)))

    def test_one_corner_cut_short(self):
        def skip(moves):
            moves[:] = [m for m in moves if not (m.kind == "feed" and m.z == -12 and m.x > 54 and m.y > 44)]
        self.assertIn("gouge", self.caught(self.changed(skip)))

    def test_a_lift_forgotten(self):
        def stay(moves):
            for k in range(2, len(moves) - 1):
                if moves[k].kind == "rapid" and moves[k].z > moves[k - 1].z:
                    z = moves[k - 1].z
                    for m in moves[k:k + 2]:
                        m.z = z
                    return
        self.assertIn("rapid_in_material", self.caught(self.changed(stay)))

    def test_an_arc_the_other_way(self):
        def turn(moves):
            for m in moves:
                m.i, m.j, m.kind = -m.i, -m.j, {"ccw": "cw"}.get(m.kind, m.kind)
        self.assertIn("gouge", self.caught(self.changed(turn)))

    def test_a_slope_at_full_feed(self):
        def hurry(moves):
            for m in moves:
                m.f = m.f and self.op.feed_mm_min * 7
        self.assertIn("falls_fast", self.caught(self.changed(hurry)))

    def test_too_short_a_tool(self):
        self.assertIn("shank_hit", self.caught(t=tool("flat", 6.0, flute_length_mm=4.0, shank_d_mm=8.0)))
        self.assertIn("shank_hit", self.caught(t=tool("flat", 6.0, flute_length_mm=20.0, stickout_mm=8.0)))

    def test_a_wider_tool(self):
        t = tool("flat", 6.2)
        t.id = F6.id
        self.assertIn("gouge", self.caught(t=t))

    def test_a_clamp_that_was_not_there(self):
        self.assertIn("fixture_hit", self.caught(keepout=[[-10, 20, -12, 1, 30, 10]]))


class SpoiledPlan(Case):
    """The whole plan of a part in the vise, with one mistake. The simulator has the right plan, and says what is wrong with the moves."""
    pocket = Manifold.batch_hull([cylinder(x, y, -5, 1, 5) for x in (12, 26) for y in (12, 22)])
    part = box(3, 3, -9, 47, 37, -1) - pocket - cylinder(38, 10, -10, 1, 5)
    holes = [hole(38, 10, 0, -9, 5.0, True)]
    held = {"grip_mm": 3.0, "keepout": [[-10, -15, -14, 60, 0, -11], [-10, 40, -14, 60, 55, -11]]}
    ops = [operation("face", F6, 0, -1, ap_mm=1, ae_mm=4), operation("rough", F6, -1, -9, holes=holes, **ROUGH),
           operation("floor_finish", F6, -1, -9, ae_mm=2.5, leave_side_mm=0.3),
           operation("contour_finish", F3, -1, -9, ap_mm=2, holes=holes),
           operation("drill", D5, -1, -9, holes=holes)]

    @classmethod
    def simulator(cls, *tools):
        return S.Simulator([setup((50, 40, 14), **cls.held)], cls.part, box(0, 0, -14, 50, 40, 0), list(tools or (F6, F3, D5)), cell=0.25)

    @classmethod
    def made(cls, wrong=lambda op: op, **held) -> dict:
        sim, tools, paths = cls.simulator(), {t.id: t for t in (F6, F3, D5)}, {}
        for op in cls.ops:
            paths[op.id] = generate(wrong(op), setup((50, 40, 14), **{**cls.held, **held}), tools[op.tool], cls.part, sim.seen("s1"))
            sim.run(op, paths[op.id])
        return paths

    @classmethod
    def setUpClass(cls):
        cls.right = cls.made()

    def said(self, order=lambda ops: ops, moves=None, tools=(), **spoiled) -> tuple:
        """(errors, warnings). `spoiled`: how the moves are made; `moves`: each one, afterwards; `order` and `tools`: how they are cut."""
        paths, sim, checks = self.made(**spoiled) if spoiled else self.right, self.simulator(*tools), []
        for op in order(self.ops):
            path = paths[op.id]
            checks += sim.run(op, dataclasses.replace(path, moves=[moves(m) for m in path.moves]) if moves else path)
        checks += [c for c in sim.leftover() if c.at and c.at[2] > -9]                       # under that there is only what the jaws hold
        return codes(checks), codes(checks, "warning")

    def test_as_it_is(self):
        self.assertEqual(self.said(), ([], []))

    def test_one_mistake_at_a_time(self):
        but = dataclasses.replace
        for name, error, how in (
                ("all in one pass", "deeper_than_ap", {"wrong": lambda op: but(op, ap_mm=0.0)}),
                ("the jaws ignored", "fixture_hit", {"grip_mm": 0.0, "keepout": [], "wrong": lambda op: but(op, z_bottom=op.z_bottom - 3)}),
                ("turned 180°", "gouge", {"moves": lambda m: but(m, x=50 - m.x, y=40 - m.y, i=-m.i, j=-m.j)}),
                ("the allowance, into the part", "gouge",
                 {"wrong": lambda op: but(op, leave_side_mm=-op.leave_side_mm, leave_floor_mm=-op.leave_floor_mm)}),
                ("a wider tool", "gouge", {"tools": (F6, but(F3, d_mm=3.175), D5)}),
                ("backwards", "rapid_in_material", {"order": lambda ops: ops[::-1]}),
                ("without roughing", "rapid_in_material", {"order": lambda ops: [op for op in ops if op.kind != "rough"]})):
            with self.subTest(name):
                self.assertIn(error, self.said(**how)[0])

    def test_what_is_not_done_is_left_over(self):
        for kind in ("floor_finish", "contour_finish", "drill"):
            with self.subTest(kind):
                self.assertIn("leftover", self.said(lambda ops, kind=kind: [op for op in ops if op.kind != kind])[1])


class AnyPart(Case):
    """Parts put together at random: pockets, bosses, holes, slots, turned, on top of each other."""
    def part(self, rng):
        part = box(3, 3, -11, 47, 37, -1)
        for _ in range(rng.randint(2, 5)):
            x, y, z, pick = rng.uniform(3, 47), rng.uniform(3, 37), round(rng.uniform(-9.5, -1.6), 1), rng.random()
            if pick < 0.5:
                a, b = rng.uniform(4, 25), rng.uniform(4, 20)
                part -= box(-a / 2, -b / 2, z, a / 2, b / 2, 5).rotate((0, 0, rng.choice((0, rng.uniform(0, 90))))).translate((x, y, 0))
            elif pick < 0.8:
                part -= cylinder(x, y, rng.choice((z, -12)), 5, rng.uniform(4, 22), 64)
            else:
                part -= box(x - 8, y - 8, z, x + 8, y + 8, 5) - cylinder(x, y, z - 1, 6, rng.uniform(3, 9), 32)
        return max(part.decompose(), key=lambda p: p.volume())

    def test_never_into_the_part_nor_in_rapid_through_material(self):
        for seed in range(4):
            rng = random.Random(seed)
            strategy, clamps = rng.choice(("climb", "conventional", "none")), [[-5, 14, -11, rng.uniform(1, 6), 26, 5]] if seed % 2 else []
            with self.subTest(seed=seed, strategy=strategy):
                job = Job(self.part(rng), (50, 40, 12), cell=0.3, holding="clamps", keepout=clamps).run(
                    (F6, operation("rough", F6, 0, -11, strategy=strategy, entry=rng.choice(("helix", "ramp")), **ROUGH)),
                    (F2, operation("rough", F2, 0, -11, strategy=strategy, ap_mm=1.5, ae_mm=0.9, leave_side_mm=0.2, leave_floor_mm=0.2)),
                    (F2, operation("floor_finish", F2, 0, -11, ae_mm=1.0, strategy=strategy)),
                    (F2, operation("contour_finish", F2, 0, -11, ap_mm=4, strategy=strategy)))
                self.clean(job)
                self.assertNotIn("not_cut", {n.code for n in job.notices})


if __name__ == "__main__":
    unittest.main()
