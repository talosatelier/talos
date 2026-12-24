"""The library: every part, at its default and extreme measures, is one valid solid and has what it says it has."""
import functools
import itertools
import json
import math
import multiprocessing
import subprocess
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from talos_trabajadores.comun.demostracion import PeticionMala
from talos_trabajadores.machining import features, library, planner, setups
from talos_trabajadores.machining.library import catalog, gear, shapes
from talos_trabajadores.machining.model import HOLDINGS, MATERIALS, Machine, PartRef, Request, Text, Tool, to_json

SUBSYSTEMS = {"structure", "servo_mounts", "motor_mounts", "bearing_housings", "plates", "gears", "pulleys", "covers"}
WORKERS = Path(library.__file__).resolve().parents[3]


def defaults(part) -> dict:
    return {p["id"]: p["default"] for p in part["params"]}


def extremes(part) -> list:
    """Every combination of least and most."""
    ids = [p["id"] for p in part["params"]]
    return [dict(zip(ids, v)) for v in itertools.product(*((p["min"], p["max"]) for p in part["params"]))]


class Catalog(unittest.TestCase):
    def test_entries_as_the_contract_says(self):
        entries = library.entries()
        self.assertEqual(len(entries), 14)
        self.assertEqual(len({e["id"] for e in entries}), 14)
        for e in entries:
            with self.subTest(e["id"]):
                self.assertEqual(set(e), {"id", "name", "subsystem", "description", "params", "material", "holding", "difficulty", "needs",
                                          "minutes", "critical", "thumb"})
                self.assertIn(e["holding"], (None, *HOLDINGS))
                self.assertIn(e["subsystem"], SUBSYSTEMS)
                self.assertIn(e["material"], MATERIALS)
                self.assertIn(e["difficulty"], (1, 2, 3))
                self.assertEqual(e["needs"], "router3")
                self.assertTrue(e["critical"])
                self.assertTrue(e["thumb"]["paths"])
                self.assertEqual(e["thumb"]["texts"], [])
                self.assertLessEqual(len(json.dumps(to_json(e["thumb"]))), 6144)
                for t in [e["name"], e["description"], *e["critical"], *(p["name"] for p in e["params"])]:
                    self.assertIsInstance(t, Text)
                    self.assertTrue(t.en and t.es)
                for p in e["params"]:
                    self.assertTrue(p["min"] <= p["default"] <= p["max"] and p["step"] > 0)
                    self.assertEqual(p["unit"], None if p["id"] == "teeth" else "mm")
        self.assertEqual({e["subsystem"] for e in entries}, SUBSYSTEMS)
        self.assertLess(len(json.dumps(to_json(entries), ensure_ascii=False)), 100_000)

    def test_listing_does_not_load_cadquery(self):
        code = ("import sys; from talos_trabajadores.machining import library; library.entries(); library.needs('spur_gear', {});"
                "sys.exit(any(m in sys.modules for m in ('cadquery', 'OCP', 'numpy')))")
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=WORKERS).returncode, 0)

    def test_wrong_measures(self):
        wrong = [{"thickness": v} for v in (100, 1, "6", True, math.nan, math.inf, None)]
        for params in (*wrong, {"nothing": 3}, None):
            with self.subTest(params), self.assertRaises(PeticionMala) as e:
                library.make("cover", params)
            self.assertTrue(e.exception.text.en)
        self.assertRaises(PeticionMala, library.make, "spur_gear", {"teeth": 20.5})
        self.assertRaises(PeticionMala, library.make, "nothing", {})


@functools.lru_cache(maxsize=1)
def workshop() -> tuple:
    """(the machine the minutes are given with, the tools the program brings)."""
    data = Path(library.__file__).resolve().parents[1] / "data"
    machines = json.loads((data / "machines.json").read_text(encoding="utf-8"))["machines"]
    tools = json.loads((data / "tools.json").read_text(encoding="utf-8"))["tools"]
    return (Machine(**next(m["machine"] for m in machines if m["id"] == "longmill-mk2-30x30")),
            [Tool(**{k: v for k, v in t.items() if k in Tool.__dataclass_fields__}) for t in tools])


def apart(f, *args):
    """f, in another process: a Fallo cannot travel back as it is, and would take the other parts down with it."""
    try:
        return f(*args)
    except Exception as e:  # noqa: BLE001 — whatever it is, it is what the test has to show
        raise AssertionError(f"{type(e).__name__}: {getattr(e, 'text', e)}") from None


def left_unmade(ident: str, params: dict) -> list:
    """What the plan says it does not make, held as the library says, without moving the tool; a Fallo if there is no plan at all."""
    machine, tools = workshop()
    own = library.entry(ident)
    request = Request(PartRef("library", id=ident, params=params), own["material"], machine, tools, holding=own["holding"] or "vise")
    shape, declared = library.make(ident, params)
    found = features.find(shape, declared)
    places = setups.choose(found, request.stock, machine, request.holding, shape, request.material)
    operations, _, notices = planner.plan(found, request, places)
    if {s.id for s in places} != {o.setup for o in operations}:
        raise AssertionError("a setup without steps")
    held = setups.notices(found, places, shape, request.material)
    return [n.code for n in notices if n.level != "info" and n.code != "pins_by_hand"] + [n.code for n in held if n.level == "error"]


def look_at(ident: str, params: dict, look: bool):
    """In a process of its own: it raises what is wrong."""
    t = unittest.TestCase()
    shape, declared = library.make(ident, params)                                    # one solid, closed and valid, or it raises
    if not look:
        return
    f = features.find(shape, declared)
    t.assertEqual([w.code for w in f.warnings], [])
    got = sorted(str(h.thread or h.fit) for h in f.holes if h.thread or h.fit)
    t.assertEqual(got, sorted(str(d.get("thread") or d["fit"]) for d in declared.values()))
    if params == defaults(library.entry(ident)):
        t.assertEqual([h for h in f.holes if h.suggests], [])                        # none looks like a thread nobody declared
    t.assertGreaterEqual(f.min_wall_mm, 0.95)
    if library.needs(ident, params) == "router3":
        for v in f.views[4:]:
            t.assertTrue(v.min_corner_radius_mm is None or v.min_corner_radius_mm >= 1.6, v)
            t.assertTrue(v.min_gap_mm is None or v.min_gap_mm > 3.05, v)


class Shapes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Two at a time: they are most of the time of these tests. New processes, not copies of this one, where OCCT may have threads."""
        cls.pool = ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn"))
        cls.addClassCleanup(cls.pool.shutdown, cancel_futures=True)

    def test_whoever_picks_one_gets_a_plan(self):
        """With the tools and the machine the program brings, and everything made: `no_tool` would stop them at their first part."""
        ankle = next(p for p in catalog.PARTS if p["id"] == "ankle_bracket")
        cases = [(p["id"], defaults(p)) for p in catalog.PARTS] + [("ankle_bracket", e) for e in (extremes(ankle)[0], extremes(ankle)[-1])]
        for ident, params, done in [(i, p, self.pool.submit(apart, left_unmade, i, p)) for i, p in cases]:
            with self.subTest(ident, **params):
                self.assertEqual(done.result(), [])

    def test_the_most_and_the_least_that_it_offers_are_made_too(self):
        """Those limits were set where a hole, a floor or a corner began to be left out."""
        ends = {"hip_plate": ("thickness", "max"), "femur": ("thickness", "max"), "tibia": ("thickness", "max"),
                "servo_bracket": ("flange", "max"), "spur_gear": ("width", "max"), "pulley": ("belt", "max")}
        ends = [*ends.items(), ("tibia", ("ankle_pin", "min")), ("spur_gear", ("module", "min")), ("pulley", ("bore", "min"))]
        cases = [(i, {p: next(x for x in library.entry(i)["params"] if x["id"] == p)[end]}) for i, (p, end) in ends]
        for ident, params, done in [(i, p, self.pool.submit(apart, left_unmade, i, p)) for i, p in cases]:
            with self.subTest(ident, **params):
                self.assertEqual(done.result(), [])

    def test_the_ankle_brackets_go_on_the_foot_sole(self):
        """The screws of two of them, face to face, are the threads of the sole."""
        sole = {(round(x, 3), round(y, 3)) for x, y, _ in library.make("foot_sole", {})[1]}
        shape, _ = library.make("ankle_bracket", {})
        screws = {round(h.position[0], 3) for h in features.find(shape).holes if abs(h.axis[1]) == 1}
        self.assertEqual({(s * x, y) for x in screws for y in (14, -14) for s in (1, -1)}, sole)

    def check(self, cases: list):
        for ident, params, done in [(i, p, self.pool.submit(apart, look_at, i, p, look)) for i, p, look in cases]:
            with self.subTest(ident, **params):
                done.result()

    def test_default_measures(self):
        self.check([(part["id"], defaults(part), True) for part in catalog.PARTS])

    def test_extreme_measures(self):
        """All of them are made; what they have is looked at in the largest (the 132 took over three minutes)."""
        every = [(part["id"], extremes(part)) for part in catalog.PARTS]
        self.assertEqual(sum(len(e) for _, e in every), 132)
        self.check([(i, params, k == len(e) - 1) for i, e in every for k, params in enumerate(e)])


class Gear(unittest.TestCase):
    def test_the_arcs_follow_the_involute(self):
        for module, teeth in ((3, 20), (4, 40), (2.75, 18), (4, 18)):
            with self.subTest(module=module, teeth=teeth):
                rb, _, half = gear.space(module, teeth)
                shape, _ = library.make("spur_gear", {"module": module, "teeth": teeth})
                worst, seen = 0.0, 0
                for e in shapes.cq.Shape.cast(shape).Edges():
                    points = [e.positionAt(k / 6) for k in range(7)]
                    polar = [(math.hypot(p.x, p.y), math.atan2(p.y, p.x)) for p in points]
                    low, high = min(r for r, _ in polar), max(r for r, _ in polar)
                    if any(p.z != 0 for p in points) or high - low < 0.02 * module or e.geomType() != "CIRCLE":
                        continue
                    if low < gear_start(module, teeth) - 1e-6:
                        continue                                                      # the radius at the foot
                    for r, a in polar:
                        t = math.sqrt(max((r / rb) ** 2 - 1, 0))
                        flank = half + t - math.atan(t)
                        a = abs((a + math.pi / teeth) % (2 * math.pi / teeth) - math.pi / teeth)
                        worst, seen = max(worst, abs(a - flank) * rb), seen + 1
                self.assertGreater(seen, teeth * 2 * 7)
                self.assertLess(worst, 0.01)
                corners = [math.hypot(v.X, v.Y) for v in shapes.cq.Shape.cast(shape).Vertices()]
                self.assertAlmostEqual(max(corners), module * teeth / 2 + module, places=4)

    def test_says_when_a_3_mm_mill_does_not_fit(self):
        self.assertEqual(library.needs("spur_gear", {}), "router3")
        self.assertEqual(library.needs("spur_gear", {"module": 2.75}), "axis4")
        self.assertEqual([n.code for n in library.notices("spur_gear", {"module": 2.75})], ["needs_axis4"])
        self.assertEqual(library.notices("spur_gear", {}), [])

    def test_teeth_as_thick_as_the_space(self):
        shape, _ = library.make("spur_gear", {"module": 3, "teeth": 20, "width": 8, "bore": 8})
        ring = shapes.cq.Workplane("XY").circle(30.01).circle(29.99).extrude(8)
        common = ring.intersect(shapes.cq.Workplane(shapes.cq.Shape.cast(shape))).val().Volume()
        self.assertAlmostEqual(common / ring.val().Volume(), 0.5, delta=0.005)


def gear_start(module, teeth) -> float:
    r, _ = gear.root_radius(module, teeth)
    rb = gear.space(module, teeth)[0]
    t = gear.fillet(module, teeth, r)[0]
    return rb if t is None else rb * math.hypot(1, t)


if __name__ == "__main__":
    unittest.main()
