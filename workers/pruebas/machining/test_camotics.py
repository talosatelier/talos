"""The second opinion: with a stand-in for `camsim` that does what the real one was seen to do, and with the real one if TALOS_CAMSIM says
where it is."""
import json
import math
import os
import shutil
import subprocess
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from manifold3d import Manifold

from talos_trabajadores.machining import camotics as C
from talos_trabajadores.machining import post as P
from talos_trabajadores.machining.model import Machine, Move, Operation, Setup, Text, Tool, Toolpath

NONE = Text("", "")
TOP = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, -10], [0, 0, 0, 1]]
UNDER = [[1, 0, 0, 0], [0, -1, 0, 30], [0, 0, -1, 0], [0, 0, 0, 1]]
MILL = Tool("flat-6", 2, "flat", 6.0, flute_length_mm=20)
SETUPS = [Setup("s1", 1, NONE, (0, 0, 1), TOP, (40.0, 30.0, 10.0)), Setup("s2", 2, NONE, (0, 0, -1), UNDER, (40.0, 30.0, 10.0))]
SLOT = 6 * 40 * 3                                                    # what each setup takes away


def compare(files, setups, tools, left, **more):
    return C.second_opinion(files, setups, tools, left.volume(), left, **more)


def block(*slots):
    """The part frame: 40×30×10 less a slot along X, 3 mm deep, from above (1) or from under (2)."""
    out = Manifold.cube((40, 30, 10))
    for s in slots:
        out = out - Manifold.cube((42, 6, 4)).translate((-1, 12, 7 if s == 1 else -1))
    return out

# It leaves the block it is given less a slot along X, in the middle, 3 mm deep: what the G-code of these tests orders.
STAND_IN = """#!{python}
import json, sys, time
import numpy as np
from manifold3d import Manifold
if sys.argv[1:] == ["--version"]:
    print("1.2")
    sys.exit(0)
how = {how!r}
project = json.load(open(sys.argv[-2]))
json.dump({{"args": sys.argv[1:], "project": project, "files": {{f: open(f).read() for f in project["files"]}}}}, open({seen!r}, "a"))
open({seen!r}, "a").write("\\n")
if how == "slow":
    time.sleep(60)
if how == "warns":
    print("\\x1b[93mWARNING:/tmp/x/./01_a.nc:14:Not implemented: G83 (Peck Drilling)\\x1b[0m")
if how == "length":
    print("\\x1b[93mWARNING:/tmp/x/./01_a.nc:14:Tool Length Offset not supported\\x1b[0m")
if how == "g43.1":
    print("WARNING:/tmp/x/./01_a.nc:14:Dynamic Tool Length Offset not supported")
if how == "error":
    print("ERROR:/tmp/x/a.nc:3:Invalid word")
lo, hi = (np.array(project["workpiece"]["bounds"][k], float) for k in ("min", "max"))
solid = Manifold.cube(tuple(hi - lo)).translate(tuple(lo))
if how != "nothing done":
    solid = solid - Manifold.cube((hi[0] - lo[0] + 2, 6, 4)).translate((lo[0] - 1, 12, -3))
mesh = solid.to_mesh()
t = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts)]
if how == "open":
    t = t[:-1]
if how == "twice":
    t = np.concatenate([t, t[:3]])
rows = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
rows["v"] = t
data = b" " * 80 + np.uint32(len(t)).tobytes() + rows.tobytes()
if how != "no solid":
    open(sys.argv[-1], "wb").write(data[:84] if how == "empty" else data)
sys.exit(3 if how == "code" else 0)
"""


def job(controller="grbl", **more):
    ops = [Operation(f"{s.id}-rough-1", s.n, s.id, "rough", NONE, NONE, NONE, MILL.id, 0, -3, rpm=1000.0) for s in SETUPS]
    moves = [Move("rapid", -5, 15, 5), Move("rapid", -5, 15, -3), Move("feed", 45, 15, -3, 300.0), Move("rapid", 45, 15, 5)]
    files = P.write(SETUPS, ops, {o.id: Toolpath(o.id, moves) for o in ops}, [MILL], Machine(controller, rpm_min=0, **more), "auto", "x")
    return files


@unittest.skipIf(os.name != "posix", "it is run with its limits, which are of POSIX")
class StandIn(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.seen = self.folder / "seen"

    def ask(self, how="", files=None, left=None, **more):
        exe = self.folder / "camsim"
        exe.write_text(textwrap.dedent(STAND_IN).format(python=subprocess.sys.executable, how=how, seen=str(self.seen)))
        exe.chmod(0o755)
        with mock.patch.dict(os.environ, {C.VARIABLE: str(exe)}):
            return compare(job() if files is None else files, SETUPS, [MILL], block(1, 2) if left is None else left, **more)

    def test_what_is_left_after_both_sides_is_put_together(self):
        x = self.ask()
        self.assertEqual((x["program"], x["state"]), ("camotics", "agrees"))
        self.assertAlmostEqual(x["volume_mm3"], 12000 - 2 * SLOT, places=1)
        self.assertAlmostEqual(x["expected_mm3"], 12000 - 2 * SLOT, places=3)
        for word in ("clamps", "rapids"):
            self.assertIn(word, x["text"].en, "it says what it does not look at")

    def test_it_runs_the_same_bytes_that_are_exported(self):
        files = job()
        self.ask(files=files)
        runs = [json.loads(line) for line in self.seen.read_text().splitlines()]
        self.assertEqual(len(runs), 2)
        for run, f in zip(runs, (x for x in files if x.kind == "run")):
            before, name = run["project"]["files"]
            self.assertEqual(run["files"][before], "T2 M6\n")
            self.assertEqual(run["files"][name], f.text)
            self.assertIn("--threads 1", " ".join(run["args"]))
            self.assertEqual(run["project"]["workpiece"]["bounds"], {"min": [0, 0, -10], "max": [40, 30, 0]})

    def test_a_file_that_changes_its_own_tools_goes_alone(self):
        self.ask("length", files=job("linuxcnc", atc=True))
        self.assertEqual(len(json.loads(self.seen.read_text().splitlines()[0])["project"]["files"]), 1)

    def test_another_volume_is_not_the_same(self):
        x = self.ask("nothing done")
        self.assertEqual(x["state"], "differs")
        self.assertGreater(x["volume_mm3"], x["expected_mm3"])

    def test_a_hole_nobody_drilled_is_seen_and_where(self):
        """2.5 mm wide and 4 deep: the volume alone does not notice."""
        x = self.ask(left=block(1, 2) - Manifold.cylinder(4, 1.25, 1.25, 32).translate((30, 5, 3)))
        self.assertLess(x["volume_mm3"] - x["expected_mm3"], 25)
        self.assertEqual(x["state"], "differs")
        self.assertIn("X30 Y5 Z3", x["text"].en)

    def test_with_only_the_volume_it_says_that_it_is_only_that(self):
        with mock.patch.object(C, "find", lambda: "camsim"), mock.patch.object(C, "_run", lambda *a: block(1)):
            x = C.second_opinion(job(), SETUPS[:1], [MILL], block(1).volume())
            self.assertEqual(x["state"], "agrees")
            self.assertIn("Solo se ha comparado el volumen", x["text"].es)
            self.assertEqual(C.second_opinion(job(), SETUPS[:1], [MILL], block().volume())["state"], "differs")

    def test_the_point_of_a_drill_is_not_a_difference(self):
        """A 10 mm drill into the middle of the block: CAMotics leaves a flat bottom, and a real one a cone 3 mm high."""
        drill = Tool("drill-10", 2, "drill", 10.0, flute_length_mm=40, tip_angle_deg=118)
        h = 5 / math.tan(math.radians(59))
        o = Operation("s1-drill-1", 1, "s1", "drill", NONE, NONE, NONE, drill.id, 0, -8, rpm=1000.0)
        moves = [Move("rapid", 20, 15, 5), Move("feed", 20, 15, -8, 100.0), Move("rapid", 20, 15, 5)]
        files = P.write(SETUPS[:1], [o], {o.id: Toolpath(o.id, moves)}, [drill], Machine("grbl", rpm_min=0))
        flat = Manifold.cube((40, 30, 10)) - Manifold.cylinder(9, 5, 5, 64).translate((20, 15, 2))
        hole = Manifold.cylinder(h, 0, 5, 64) + Manifold.cylinder(9, 5, 5, 64).translate((0, 0, h))
        real = Manifold.cube((40, 30, 10)) - hole.translate((20, 15, 2))
        with mock.patch.object(C, "_run", lambda *a: flat), mock.patch.object(C, "find", lambda: "camsim"):
            self.assertEqual(compare(files, SETUPS[:1], [drill], real)["state"], "agrees")
            self.assertEqual(compare(files, SETUPS[:1], [drill], Manifold.cube((40, 30, 10)))["state"], "differs")

    def test_code_0_proves_nothing(self):
        for how in ("warns", "g43.1", "error", "code", "no solid", "empty", "open"):
            with self.subTest(how):
                x = self.ask(how)
                self.assertEqual(x["state"], "failed", x["text"].en)
                self.assertIsNone(x["volume_mm3"])
        self.assertIn("G83", self.ask("warns")["text"].es)

    def test_what_is_known_to_be_harmless(self):
        self.assertEqual(self.ask("length")["state"], "agrees")
        self.assertEqual(self.ask("twice")["state"], "agrees")

    def test_it_is_stopped_if_it_does_not_end(self):
        t = time.monotonic()
        self.assertEqual(self.ask("slow", timeout_s=1.0)["state"], "failed")
        self.assertLess(time.monotonic() - t, 20)

    def test_nothing_is_left_behind(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(tempfile, "tempdir", t):
            self.ask()
            self.ask("slow", timeout_s=0.5)
            self.assertEqual(os.listdir(t), [])


class Apart(unittest.TestCase):
    """Whether two solids differ, where a slice falls just on a floor: there are 40, at 0.125, 0.375… of a block 10 mm high."""
    def left(self, floor: float) -> Manifold:
        return Manifold.cube((40, 30, 10)) - Manifold.cube((20, 20, 10)).translate((10, 5, floor))

    def test_a_floor_a_hundredth_off_is_no_difference(self):
        self.assertIsNone(C._apart(self.left(3.13), self.left(3.12), 0.5))
        self.assertIsNone(C._apart(self.left(3.12), self.left(3.13), 0.5))

    def test_a_floor_that_is_really_higher_is(self):
        for a, b in ((3.7, 3.1), (3.1, 3.7)):
            x, y, z = C._apart(self.left(a), self.left(b), 0.5)
            self.assertEqual((round(x), round(y)), (20, 15))
            self.assertTrue(3.1 < z < 3.7)


class NotThere(unittest.TestCase):
    def test_without_it_the_plan_goes_on(self):
        for where in ("/nowhere/camsim", ""):
            with mock.patch.dict(os.environ, {C.VARIABLE: where, "PATH": "/nowhere"}):
                x = compare(job(), SETUPS, [MILL], block())
                self.assertEqual(x["state"], "not_installed")
                self.assertIn(C.WHERE, x["text"].es)
                self.assertEqual({k: v for k, v in C.available().items() if k != "why"}, {"available": False, "version": None})

    def test_one_that_does_not_start_is_not_available(self):
        with mock.patch.dict(os.environ, {C.VARIABLE: "/bin/false"}):
            self.assertFalse(C.available()["available"])
            self.assertEqual(compare(job(), SETUPS, [MILL], block())["state"], "failed")


@unittest.skipUnless(os.environ.get(C.VARIABLE), f"set {C.VARIABLE} to try the real one")
class Real(unittest.TestCase):
    def test_the_real_one(self):
        self.assertTrue(C.available()["available"])
        for files in (job(), job("linuxcnc", atc=True)):
            x = compare(files, SETUPS, [MILL], block(1, 2))
            self.assertEqual(x["state"], "agrees", x["text"].en)
        self.assertEqual(compare(job(), SETUPS, [MILL], block(1))["state"], "differs")

    def test_a_pointed_tool_and_a_ball(self):
        ball = Manifold.sphere(3, 64).translate((20, 15, 10)) + Manifold.cylinder(9, 3, 3, 64).translate((20, 15, 10))
        cone = Manifold.cylinder(3, 0, 3, 64).translate((20, 15, 7))
        for t, taken in ((Tool("spot", 2, "spot", 6.0, tip_angle_deg=90), cone), (Tool("ball", 2, "ball", 6.0, flute_length_mm=20), ball)):
            o = Operation("s1-spot-1", 1, "s1", "spot", NONE, NONE, NONE, t.id, 0, -3, rpm=1000.0)
            moves = [Move("rapid", 20, 15, 5), Move("feed", 20, 15, -3, 100.0), Move("rapid", 20, 15, 5)]
            files = P.write(SETUPS[:1], [o], {o.id: Toolpath(o.id, moves)}, [t], Machine("grbl", rpm_min=0))
            x = compare(files, SETUPS[:1], [t], block() - taken)
            with self.subTest(t.kind):
                self.assertEqual(x["state"], "agrees", x["text"].en)


if __name__ == "__main__":
    unittest.main()
