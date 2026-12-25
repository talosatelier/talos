"""planner.py: that the order, the tool, the coolant, the changes and the measures of each step are the ones a careful machinist would
choose, and that whatever is missing is said. Whether the moves are right is seen in test_pipeline.py, with the simulation."""
import dataclasses
import functools
import itertools
import json
import math
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cadquery as cq

from talos_trabajadores.comun.demostracion import Fallo, PeticionMala
from talos_trabajadores.machining import cutting, features, library, pipeline, planner, setups, toolpath
from talos_trabajadores.machining.library import shapes
from talos_trabajadores.machining.library.catalog import PARTS
from talos_trabajadores.machining.model import OP_KINDS, Hole, Machine, PartRef, Request, Stock, Tool

from .test_cutting import outside
from .test_setups import box_part, catalogue, knee

DATA = Path(planner.__file__).parent / "data"
UP, DOWN = (0, 0, 1), (0, 0, -1)
ROUTER = Machine("grbl", "router", travel_mm=(800, 800, 120), rpm_min=8000, rpm_max=24000, feed_max_mm_min=3000, plunge_max_mm_min=800,
                 spindle_w=700)
CENTRE = Machine("linuxcnc", "mill", travel_mm=(500, 400, 400), rpm_min=100, rpm_max=10000, feed_max_mm_min=5000, plunge_max_mm_min=3000,
                 spindle_w=1500, rigidity="high", coolant=["flood", "mist", "air"], atc=True, rigid_tapping=True)


def magazine(*but: str) -> list:
    known, tools = Tool.__dataclass_fields__, json.loads((DATA / "tools.json").read_text(encoding="utf-8"))["tools"]
    return [Tool(**{k: v for k, v in t.items() if k in known}) for t in tools if t["id"] not in but]


def hole(ident="h1", at=(20, 20, 10), d=2.5, depth=10, **more) -> Hole:
    """From the top of the 60 × 40 × 10 block and through it, unless told otherwise."""
    return Hole(ident, at, UP, d, depth, **{"through": depth == 10, "bottom": "open" if depth == 10 else "cone", **more})


def made(f, material="al6061", machine=ROUTER, tools=None, held="vise", mode="final", stock=None, **more) -> tuple:
    tools = magazine() if tools is None else tools
    request = Request(PartRef("library", id="x"), material, machine, tools, stock or Stock(), held, mode, **more)
    places = setups.choose(f, request.stock, machine, held)
    return (*planner.plan(f, request, places), places)


def seen(work) -> tuple:
    """(features, solid) of a drawing."""
    shape = work.val().Solids()[0].wrapped
    return features.find(shape, {}, {}), shape


def cut_from_a_sheet(part: str, f, shape, tools=None) -> tuple:
    """`made` in POM, with tabs and with the solid: the outline is known."""
    request = Request(PartRef("library", id=part), "pom", ROUTER, magazine() if tools is None else tools, Stock(), "tabs")
    places = setups.choose(f, request.stock, ROUTER, "tabs", shape)
    return (*planner.plan(f, request, places), places)


def planned(f, shape, tools=None, held="vise", material="al6061", stock=None, **more) -> tuple:
    """With the solid: what is around each hole is known."""
    request = Request(PartRef("library", id="x"), material, ROUTER, magazine() if tools is None else tools, stock or Stock(), held, **more)
    places = setups.choose(f, request.stock, ROUTER, held, shape, material=material, tools=request.tools)
    return (*planner.plan(f, request, places), places)


def whole(shape, material="al6061", held="vise", tools=None, stock=None, machine=ROUTER) -> dict:
    """The plan as the person gets it: with its moves, simulated."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "machining/imported/part.step"
        file.parent.mkdir(parents=True)
        cq.exporters.export(cq.Workplane(cq.Shape.cast(shape)), str(file))
        request = Request(PartRef("imported", id="part.step"), material, machine, magazine() if tools is None else tools,
                          stock or Stock(), held)
        return pipeline.run(request, Path(folder))[0]


def refused(f, ops: list, tools: list, places: list, machine: Machine, shape=None) -> list:
    """What the simulation would refuse, worked out on its own: how low each tool gets with what `toolpath` adds, and whether there its
    shank, if it is wider than its edges, or its holder are under the top of something."""
    out, by_id, before = [], {t.id: t for t in tools}, []
    for s in places:
        p = planner.Place(f, s, before)
        before.append(p)
        p.around = setups.around(s, None) if shape is not None else None
        lowest = 0.0
        for o in (o for o in ops if o.setup == s.id and not o.manual):
            t = by_id[o.tool]
            shank, stick, flute = t.shank_d_mm / 2, t.stickout_mm or 1e9, t.flute_length_mm or 1e9
            tip = t.d_mm / 2 / math.tan(math.radians((t.tip_angle_deg or 118) / 2)) if o.kind == "drill" else 0.0
            for q in o.holes if o.kind in ("spot", "drill", "bore", "ream", "tap") else []:
                low = o.z_bottom if o.kind == "spot" else q["z_bottom"] - tip - (0.3 if q["through"] else 0.0)
                wide = (q["d_mm"] - t.d_mm) / 2 if o.kind == "bore" else 0.0
                for name, r, up in (("shank", shank + wide, flute), ("holder", t.holder_d_mm / 2 + wide, stick)):
                    top = q["z_top"] + p.above(q, r) if r > q["d_mm"] / 2 + 0.01 else -1e9
                    if low + up < top - 0.02:
                        out.append((o.id, name, round(top - low - up, 2)))
                lowest = min(lowest, low)
            if o.kind not in ("spot", "drill", "bore", "ream", "tap"):
                over = 0.0 if p.sheet or o.kind == "face" else p.top
                for name, up in (("holder", stick), *([("shank", flute)] if shank > t.d_mm / 2 + 1e-6 else [])):
                    if o.z_bottom + up < over - 0.02:
                        out.append((o.id, name, round(over - o.z_bottom - up, 2)))
                lowest = min(lowest, o.z_bottom)
        lowest = max(lowest, -s.stock_mm[2] - 1.05)
        out += [(s.id, "travel")] if max([0.0, *(k[5] for k in s.keepout)]) + 5 - lowest > machine.travel_mm[2] else []
    return out


def block(*away, x=60, y=40, z=20):
    """A block on z = 0, centred, without what is taken away."""
    out = cq.Workplane().box(x, y, z, centered=(True, True, False))
    for a in away:
        out = out.cut(a)
    return out


def bore_y(d: float, deep: float, x=0, z=10, y=-20):
    """A flat-bottomed hole that goes into the block from its −Y side."""
    return cq.Workplane(cq.Plane((x, y, z), normal=(0, 1, 0))).circle(d / 2).extrude(deep)


def pocket_y(wide=20, deep=3, high=8, x=0, z=6):
    """A pocket that goes into the block from its −Y side, closed all round."""
    return cq.Workplane().box(wide, 2 * deep, high, centered=(True, True, False)).translate((x, -20, z))


def step_of(ops: list, name: str):
    """The only step with that name, whichever its setup."""
    found = [o for o in ops if o.id.split("-", 1)[1].rsplit("-", 1)[0] == name]
    assert len(found) == 1, (name, [o.id for o in ops])
    return found[0]


def errors(plan: dict) -> list:
    return [(c["code"], c["op"], c["text"]["en"]) for c in plan["simulation"]["checks"] if c["level"] == "error"]


def by_wall(high: float, away=2.5, deep=6.0) -> tuple:
    """A 50 × 30 plate, 10 mm thick, with a wall `high` mm over it, and a blind Ø2.5 hole at `away` mm from its foot."""
    return seen(cq.Workplane().box(50, 30, 10, centered=False).union(cq.Workplane().box(5, 30, 10 + high, centered=False))
                .cut(cq.Workplane(origin=(5 + away, 15, 10 - deep)).circle(1.25).extrude(deep + 1))
                .cut(cq.Workplane(cq.Solid.makeCone(0, 1.25, 0.455, cq.Vector(5 + away, 15, 10 - deep - 0.455)))))


def kinds(operations, setup=None) -> list:
    return [o.kind for o in operations if setup in (None, o.setup)]


def codes(notices) -> set:
    return {n.code for n in notices}


def said(texts, lang="en") -> str:
    return " ".join(getattr(t, lang) for t in texts)


class Order(unittest.TestCase):
    def test_heavy_before_fine_and_what_needs_the_hole_after_the_hole(self):
        ops, tools, notices, _ = made(box_part(holes=[hole(thread="M3")], floors={UP: [5]}))
        for s in ("s1", "s2"):
            got = kinds(ops, s)
            self.assertEqual(got, sorted(got, key=["face", "rough", "floor_finish", "contour_finish", "spot", "drill", "tap"].index), s)
            self.assertEqual(got[0], "face")
        self.assertEqual([o.n for o in ops], list(range(1, len(ops) + 1)))
        self.assertEqual({t.id for t in tools}, {o.tool for o in ops})
        self.assertEqual([n.code for n in notices if n.level != "info"], [])

    def test_the_first_setup_makes_the_outline_and_the_second_leaves_it_alone(self):
        ops, _, _, places = made(box_part(floors={UP: [5], DOWN: [-2]}))
        heavy = [o for o in ops if o.kind in ("rough", "contour_finish")]
        self.assertEqual([planner.inside(o, ops) for o in heavy if o.setup == "s1"], [False, False])
        self.assertEqual({planner.inside(o, ops) for o in heavy if o.setup == "s2"}, {True})
        first = next(o for o in heavy if o.setup == "s1")
        self.assertGreaterEqual(first.z_bottom, -places[0].stock_mm[2] + places[0].grip_mm)      # never into the jaws

    def test_the_same_request_gives_the_same_plan_and_no_id_twice(self):
        a, b = (made(box_part(holes=[hole(), hole("h2", (40, 20, 10))], floors={UP: [5]}))[0] for _ in range(2))
        self.assertEqual([(o.id, o.tool, o.rpm) for o in a], [(o.id, o.tool, o.rpm) for o in b])
        self.assertEqual(len({o.id for o in a}), len(a))

    def test_a_tool_is_not_put_in_twice_in_a_setup(self):
        holes = [hole(d=2.5), hole("h2", (40, 20, 10), 3.3), hole("h3", (30, 10, 10), 2.05, 6), hole("h4", (30, 30, 10), 8.0)]
        ops, _, _, _ = made(box_part(holes=holes, floors={UP: [5]}))
        for s in ("s1", "s2"):
            put = [o.tool for o in ops if o.setup == s and o.change != "none"]
            self.assertEqual(len(put), len(set(put)), put)

    def test_a_part_from_a_sheet_is_cut_out_at_the_end_and_held_by_tabs(self):
        ops, _, notices, places = made(box_part((60, 40, 4), [hole(at=(20, 20, 4), depth=4, through=True, bottom="open")]), held="tabs")
        self.assertEqual(ops[-1].kind, "cutout")
        self.assertGreaterEqual(ops[-1].tabs["count"], 3)
        self.assertLess(ops[-1].tabs["height_mm"], 4)
        self.assertLess(ops[-1].z_bottom, -places[-1].stock_mm[2])                               # through it, and hardly into the board
        self.assertGreater(ops[-1].z_bottom, -places[-1].stock_mm[2] - 1)
        self.assertNotIn("face", kinds(ops))                                                     # the clamps are on top of it

    def test_a_sheet_is_cut_through_with_what_the_thickest_one_needs(self):
        ops, _, _, places = made(box_part(), held="tabs")
        o = next(o for o in ops if o.kind == "cutout")
        self.assertAlmostEqual(o.z_bottom, -places[-1].stock_mm[2] - setups.SHEET_THROUGH, places=4)
        self.assertIn(f"{setups.SHEET_THROUGH:g} mm into the board", o.goal.en)
        self.assertNotIn("apenas", o.goal.es)
        for flute, low in ((12.2, 12.5), (12.0, 12.4), (11.9, 12.3)):                         # 0.3 is what a sheet may be thicker: enough
            mill = dataclasses.replace(next(t for t in magazine() if t.id == "flat-6-3f"), flute_length_mm=flute)
            o = next(o for o in made(box_part(), held="tabs", tools=[mill])[0] if o.kind == "cutout")
            self.assertAlmostEqual(o.z_bottom, -low, places=4)
            self.assertIn(f"{low - 12:.1f} mm into the board", o.goal.en)

    def test_every_step_says_what_for_and_why_there_in_both_languages(self):
        for o in made(box_part(holes=[hole(thread="M3"), hole("h2", (40, 20, 10), 22, fit="H7")], floors={UP: [5]}))[0]:
            for words in (o.title, o.goal, o.why_here):
                self.assertTrue(words.en and words.es and "{" not in words.en + words.es, (o.id, words))
            self.assertIn(o.kind, OP_KINDS)


class Tools(unittest.TestCase):
    def test_the_widest_roughs_and_one_that_gets_into_the_corner_finishes(self):
        f = box_part((60, 40, 7), floors={UP: [5]})
        for v in f.views:
            v.min_corner_radius_mm = 1.5 if v.up == UP else None
        ops = made(f)[0]
        plan = [(o.kind, o.tool) for o in ops if o.setup == "s1"]
        self.assertIn(("rough", "flat-6-3f"), plan)
        self.assertIn(("rough", "flat-3-2f"), plan)
        self.assertIn(("contour_finish", "flat-3-2f"), plan)

    def test_a_thin_tool_that_does_not_reach_the_outline_still_goes_into_the_corners_of_the_pocket(self):
        f = box_part((60, 40, 14), floors={UP: [9]})
        next(v for v in f.views if v.up == UP).min_corner_radius_mm = 1.5
        ops, _, notices, _ = made(f)
        thin = [o for o in ops if o.tool == "flat-3-2f"]
        self.assertEqual({o.kind for o in thin}, {"rough", "floor_finish", "contour_finish"})
        self.assertEqual({(o.z_bottom, planner.inside(o, ops)) for o in thin if o.kind != "floor_finish"}, {(-6.0, True)})
        self.assertIn("corner_not_to_the_end", codes(notices))

    def test_curved_faces_are_roughed_in_steps_and_then_gone_over_with_a_ball(self):
        f = box_part(floors={DOWN: [-2]})
        next(v for v in f.views if v.up == UP).freeform_mm2 = 900
        ops, _, _, places = made(f)
        s = next(s.id for s in places if tuple(s.up) == UP)
        own = {o.kind: o for o in ops if o.setup == s}
        self.assertEqual(own["surface_finish"].tool, "ball-6-2f")
        self.assertLessEqual(own["rough"].z_bottom, own["surface_finish"].z_top - 4)             # not only the flat top
        self.assertLessEqual(own["surface_finish"].z_bottom, own["surface_finish"].z_top - 4)
        self.assertIn("no_ball", codes(made(f, tools=magazine("ball-6-2f"))[2]))

    def test_a_corner_that_nothing_gets_into_is_said(self):
        f = box_part(floors={UP: [5]})
        next(v for v in f.views if v.up == UP).min_corner_radius_mm = 0.4
        self.assertIn("corner_too_tight", codes(made(f)[2]))

    def test_if_nothing_reaches_the_bottom_it_says_which_tool_is_missing(self):
        with self.assertRaises(Fallo) as e:
            made(box_part((60, 40, 60)), stock=Stock(auto=False, size_mm=(66, 46, 70)))
        self.assertEqual(e.exception.codigo, "no_tool")
        self.assertRegex(e.exception.text.en, r"flat end mill with \d")

    def test_a_wall_deeper_than_every_tool_is_a_missing_tool_and_not_a_crash(self):
        with self.assertRaises(Fallo) as e:
            made(box_part((60, 40, 24), floors={UP: [2]}), held="tabs")
        self.assertEqual(e.exception.codigo, "no_tool")

    def test_spotting_says_its_power_for_the_width_of_the_bevel_it_leaves(self):
        """And not for the 6 mm of the tool, nor nothing."""
        o = next(o for o in made(box_part(holes=[hole(d=2.5)]))[0] if o.kind == "spot")
        self.assertGreater(o.power_w, 0)
        whole_ = cutting.parameters("spot", next(t for t in magazine() if t.id == o.tool), "al6061", ROUTER)
        self.assertTrue(whole_["power_w"] is None or whole_["power_w"] > o.power_w)

    def test_the_drill_is_that_of_the_hole_and_without_it_the_hole_is_opened_in_a_helix(self):
        by = {}
        for o in made(box_part(holes=[hole(d=2.5), hole("h2", (40, 20, 10), 8.0)]))[0]:
            for h in o.holes:
                by.setdefault(h["id"], []).append((o.kind, o.tool))
        self.assertIn(("drill", "drill-2-5"), by["h1"])
        self.assertIn(("bore", "flat-6-3f"), by["h2"])

    def test_a_hole_that_no_tool_makes_is_said_with_the_drill_it_asks_for_and_the_rest_goes_on(self):
        ops, _, notices, _ = made(box_part(holes=[hole(d=1.4)]))
        told = next(n for n in notices if n.code == "no_tool_for_hole")
        self.assertIn("1.4 mm drill", told.text.en)
        self.assertIn("broca de 1,4 mm", told.text.es)
        self.assertTrue(ops)
        self.assertFalse([o for o in ops if o.kind in ("drill", "bore")])

    def test_in_mdf_no_drill_is_asked_for_because_nobody_publishes_its_figures(self):
        told = next(n for n in made(box_part(holes=[hole(d=1.4)]), "mdf")[2] if n.code == "no_tool_for_hole")
        self.assertNotRegex(told.text.en, r"(?i)drill")
        self.assertNotRegex(told.text.es, r"(?i)broca")
        self.assertIn("fresa de 1,2 mm o menos", told.text.es)
        self.assertIn("a mano", told.text.es)

    def test_a_blind_hole_is_made_from_its_mouth_even_if_its_bottom_is_open(self):
        f = box_part(holes=[Hole("h1", (20, 20, 0), DOWN, 2.5, 6, through=False, bottom="open")])
        ops, _, _, places = made(f)
        o = next(o for o in ops if o.kind == "drill")
        self.assertEqual(tuple(next(s for s in places if s.id == o.setup).up), DOWN)
        self.assertTrue(o.holes[0]["through"])                                                   # its tip may come out

    def test_only_a_flat_bottom_keeps_the_drill_away(self):
        self.assertIn("bore", kinds(made(box_part(holes=[hole(d=4.5, depth=5, bottom="flat")]))[0]))
        self.assertNotIn("bore", kinds(made(box_part(holes=[hole(d=4.5, depth=5, bottom="cone")]))[0]))


class Blind(unittest.TestCase):
    """A blind hole drawn with a flat bottom, as beginners draw them: a thin one is drilled, and what the point leaves is said."""
    @staticmethod
    def drawn(d=2.5, deep=8.0, high=12, **more):
        return box_part((60, 40, high), [Hole("h1", (20, 20, high), UP, d, deep, through=False, bottom="flat", **more)])

    @staticmethod
    def point(d=2.5) -> float:
        return d / 2 / math.tan(math.radians(70))

    def test_with_a_thread_it_is_drilled_and_tapped_and_the_point_stays_over_the_bottom(self):
        ops, _, notices, _ = made(self.drawn(thread="M3"))
        drill, tap = (next((o for o in ops if o.kind == k), None) for k in ("drill", "tap"))
        self.assertIsNotNone(drill, codes(notices))
        self.assertIsNotNone(tap)
        self.assertNotIn("no_tool_for_hole", codes(notices))
        q = drill.holes[0]
        self.assertGreaterEqual(q["z_bottom"] - self.point(), q["z_top"] - 8.0)
        self.assertAlmostEqual(q["z_bottom"] - self.point(), q["z_top"] - 8.0, delta=0.001)
        self.assertEqual(tap.holes[0]["z_bottom"], q["z_bottom"])                      # the tap stays out of the cone
        left = next(n for n in drill.notices if n.code == "pointed_bottom")
        self.assertEqual(left.level, "info")
        self.assertIn("0.45 mm", left.text.en)
        self.assertIn("0,45 mm", left.text.es)
        short = next(n for n in tap.notices if n.code == "thread_short")
        self.assertEqual(short.level, "info")
        self.assertIn("7.54 of the 8 mm", short.text.en)

    def test_a_thread_that_is_left_too_short_by_the_point_is_a_warning(self):
        ops = made(self.drawn(deep=4.6, thread="M3"))[0]
        told, = [n for o in ops if o.kind == "tap" for n in o.notices if n.code == "thread_short"]
        self.assertEqual(told.level, "warning")
        self.assertIn("draw the hole 0.4 mm deeper", told.text.en)
        self.assertIn("0,4 mm más hondo", told.text.es)

    def test_without_a_thread_it_is_drilled_if_no_mill_gets_there_and_that_is_a_warning(self):
        ops, _, notices, _ = made(self.drawn())
        drill = next((o for o in ops if o.kind == "drill"), None)
        self.assertIsNotNone(drill, codes(notices))
        left = next(n for n in drill.notices if n.code == "pointed_bottom")
        self.assertEqual(left.level, "warning")
        self.assertIn("0.45 mm", left.text.en)

    def test_the_mill_that_leaves_it_flat_goes_first_and_a_fit_is_never_drilled(self):
        for deep, d in ((5, 4.5), (5, 2.4)):
            self.assertIn("bore", kinds(made(self.drawn(d, deep))[0]))
            self.assertNotIn("drill", kinds(made(self.drawn(d, deep))[0]))
        ops, _, notices, _ = made(self.drawn(fit="H7"))
        self.assertNotIn("drill", kinds(ops))
        self.assertIn("no_tool_for_hole", codes(notices))

    def test_a_drill_that_the_spindle_cannot_drive_does_not_leave_the_part_without_files(self):
        machine = dataclasses.replace(ROUTER, spindle_w=100)
        f = self.drawn(4.5, 10)
        self.assertTrue(any(n.code == "over_power" and n.level == "error" for o in made(
            box_part((60, 40, 12), [hole(at=(20, 20, 12), d=4.5, depth=10, through=False, bottom="cone")]), machine=machine)[0]
            for n in o.notices if o.kind == "drill"))
        ops, _, notices, _ = made(f, machine=machine)
        self.assertNotIn("drill", kinds(ops))
        self.assertIn("end mill of 4 mm or less", next(n.text.en for n in notices if n.code == "no_tool_for_hole"))

    def test_one_shallower_than_the_point_is_not_drilled_nor_is_the_dimple_deeper_than_the_hole(self):
        self.assertNotIn("drill", kinds(made(self.drawn(deep=0.4))[0]))
        spot = next(o for o in made(self.drawn(deep=1.4, thread="M3"), machine=CENTRE)[0] if o.kind == "spot")
        self.assertGreaterEqual(spot.z_bottom, spot.z_top - 1.4)                       # with the bevel of its thread it would go to 1.55
        f, shape = seen(block(cq.Workplane(origin=(0, 0, 18.8)).circle(1.25).extrude(5)))
        f.holes[0].thread = "M3"
        ops, tools, _, places = planned(f, shape)
        self.assertLessEqual({"spot", "drill"}, set(kinds(ops)))
        for o in (o for o in ops if o.kind in ("spot", "drill")):
            s = next(s for s in places if s.id == o.setup)
            path = toolpath.generate(o, s, next(t for t in tools if t.id == o.tool), setups._there(s.solid, s))
            self.assertGreater(min(m.z for m in path.moves), o.holes[0]["z_top"] - 1.2 - 0.02, o.kind)

    def test_what_is_missing_names_the_drill_that_would_do(self):
        told = next(n for n in made(self.drawn(1.4, 5))[2] if n.code == "no_tool_for_hole").text
        self.assertIn("1.4 mm drill", told.en)
        self.assertIn("1.2 mm or less", told.en)

    def test_the_whole_plan_has_files_and_never_cuts_under_the_drawn_bottom(self):
        away = [cq.Workplane(origin=(x, 0, 4)).circle(1.25).extrude(20) for x in (-20, 20)]
        plan = whole(seen(block(*away, z=12))[1])
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])
        self.assertIn("drill", {o["kind"] for o in plan["operations"]})
        self.assertEqual(plan["simulation"]["gouge_max_mm"], 0)
        self.assertNotIn("leftover", {c["code"] for c in plan["simulation"]["checks"]})      # it is said once, by the step


class Gaps(unittest.TestCase):
    """What the tool that cuts a part out of its sheet does not get into: between the teeth of a gear."""

    def gear(self, tools=None, **params) -> tuple:
        part = shapes.spur_gear(**{**{p["id"]: float(p["default"]) for p in library.entry("spur_gear")["params"]}, **params})
        shape, declared = part.made().wrapped, part.declared
        return cut_from_a_sheet("spur_gear", features.find(shape, declared, {}), shape, tools)

    def test_the_gaps_are_opened_with_a_thinner_tool_while_the_sheet_is_whole(self):
        ops, _, notices, places = self.gear()
        last = [o for o in ops if o.setup == places[-1].id]
        thin, out = next(o for o in last if "gaps" in o.id), next(o for o in last if o.kind == "cutout")
        self.assertLess(last.index(thin), last.index(out))
        self.assertEqual((thin.kind, thin.tool, out.tool), ("rough", "flat-3-2f", "flat-6-3f"))
        self.assertLess(thin.z_bottom, -places[-1].stock_mm[2] + places[0].stock_mm[2] - 8)       # through the 8 mm of the part
        self.assertAlmostEqual(planner.inside(thin, ops), 3.15)
        self.assertNotIn("outline_too_narrow", codes(notices))

    def test_with_the_gaps_open_the_part_still_hangs_from_the_frame_and_comes_out_whole(self):
        """The whole program: a tool that sweeps past the gaps cuts the tips free too, and the part flies."""
        with tempfile.TemporaryDirectory() as folder:
            plan, _ = pipeline.run(Request(PartRef("library", id="spur_gear"), "pom", ROUTER, magazine(), Stock(), "tabs"), Path(folder))
        self.assertEqual([c["code"] for c in plan["simulation"]["checks"] if c["level"] != "info"], [])
        self.assertLess(plan["simulation"]["leftover_max_mm"], 0.05)

    def test_each_tab_holds_more_than_the_edge_of_one_tooth(self):
        """With 6 mm of tab, of which most falls on a gap that is already empty, the part would hang from almost nothing."""
        ops, _, _, _ = self.gear()
        self.assertGreater(next(o for o in ops if o.kind == "cutout").tabs["width_mm"], 10)

    def test_if_nothing_thin_gets_through_it_is_said_once_with_the_tool_that_is_missing(self):
        for params, tools, size in (({}, magazine("flat-3-2f", "flat-2-2f"), 3.5), ({"module": 4}, magazine("flat-3-2f", "flat-2-2f"), 3.9),
                                    ({"width": 12}, None, 3.5), ({"module": 1.5}, None, 1.8)):                 # the last two, not offered
            with self.subTest(params=params):
                ops, _, notices, _ = self.gear(tools, **params)
                told = [n for n in notices if n.code == "outline_too_narrow"]
                self.assertEqual([n.level for n in told], ["warning"])
                self.assertFalse([o for o in ops if "gaps" in o.id])                             # half open they are no good, and hold less
                self.assertIs(notices[0], told[0])
                self.assertIn("teeth do not come out", told[0].text.en)
                self.assertIn("Los dientes no salen", told[0].text.es)
                self.assertIn(f"{size} mm or less", told[0].text.en)

    def test_in_a_part_that_is_no_gear_it_does_not_talk_of_teeth(self):
        work = cq.Workplane().box(60, 40, 8, centered=False).cut(cq.Workplane(origin=(30, 0, -1)).rect(1.5, 30).extrude(10))
        _, _, notices, _ = cut_from_a_sheet("x", *seen(work))
        told = next(n for n in notices if n.code == "outline_too_narrow")
        self.assertTrue(told.text.en.startswith("The outline does not come out whole: the 6 mm tool"), told.text.en)
        self.assertNotRegex(told.text.en + told.text.es, r"teeth|dientes")
        self.assertRegex(told.text.en, r"end mill of 1\.[45] mm or less")

    def test_what_the_outline_does_not_let_in_is_not_told_twice_but_a_pocket_is(self):
        for params, tools in (({"width": 12}, None), ({"module": 1.5}, None), ({}, magazine("flat-3-2f", "flat-2-2f"))):
            with self.subTest(params=params):
                told = codes(self.gear(tools, **params)[2])
                self.assertIn("outline_too_narrow", told)
                self.assertNotIn("corner_too_tight", told)
        notched = cq.Workplane().box(60, 40, 8, centered=False).cut(cq.Workplane(origin=(30, 0, -1)).rect(1.5, 30).extrude(10))
        pocket = cq.Workplane(origin=(15, 28, 5)).rect(16, 1.0).extrude(5)
        plain = cq.Workplane().box(60, 40, 8, centered=False)
        for work, told in ((notched, {"outline_too_narrow"}), (notched.cut(pocket), {"outline_too_narrow", "corner_too_tight"}),
                           (plain.cut(pocket), {"corner_too_tight"}), (plain, set())):
            _, _, notices, _ = cut_from_a_sheet("x", *seen(work))
            self.assertEqual(codes(notices) & {"outline_too_narrow", "corner_too_tight"}, told)
            for n in notices:
                if n.code == "corner_too_tight":
                    self.assertRegex(n.text.en, r"end mill of (1|0\.9) mm or less with 4 mm of")            # of the slot, 3 mm deep

    def test_a_thin_tool_without_figures_does_not_open_them_and_it_is_said(self):
        real = cutting.parameters
        def none_for_the_thin_one(kind, tool, *a, **k):
            return None if tool.id == "flat-3-2f" else real(kind, tool, *a, **k)
        with mock.patch.object(cutting, "parameters", none_for_the_thin_one):
            ops, _, notices, _ = self.gear()
        self.assertFalse([o for o in ops if "gaps" in o.id])
        self.assertEqual(notices[0].code, "outline_too_narrow")

    def test_a_part_without_gaps_has_neither_the_step_nor_the_notice(self):
        for part in ("motor_mount", "hip_plate"):
            with self.subTest(part=part):
                ops, _, notices, _ = cut_from_a_sheet(part, *catalogue(part))
                self.assertIn("cutout", kinds(ops))
                self.assertFalse([o for o in ops if "gaps" in o.id])
                self.assertNotIn("outline_too_narrow", codes(notices))


class Dimples(unittest.TestCase):
    """With little power, a narrower dimple: at the same speed and feed, what it asks for goes with the square of its width."""
    MACHINES = {m["id"]: Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]}

    def spots(self, name: str, material: str, d=3.3, thread="M4") -> tuple:
        ops = made(box_part(holes=[hole(d=d, thread=thread)]), material, self.MACHINES[name])[0]
        return next(o for o in ops if o.kind == "spot"), ops

    def test_the_dimple_is_the_widest_that_the_spindle_drives_and_nothing_goes_under_what_is_published(self):
        for name, material in (("longmill-mk2-30x30", "brass"), ("sherline-5410", "al6061"), ("sherline-5410", "steel")):
            with self.subTest(machine=name, material=material):
                machine, (o, _) = self.MACHINES[name], self.spots(name, material)
                self.assertNotIn("over_power", codes(o.notices))
                self.assertLessEqual(o.power_w, cutting.SHAFT * machine.spindle_w + 0.1)
                wide = 2 * (o.z_top - o.z_bottom)                                                # 90° tip
                self.assertGreaterEqual(wide, cutting.DIMPLE * 3.3 - 1e-3)
                self.assertLess(wide, 3.3 + 2 * 0.4)
                self.assertIn("power", o.limited_by)
                tool = next(t for t in magazine() if t.id == o.tool)
                whole_ = cutting.parameters("spot", tool, material, machine, geometry={"d_mm": wide})
                self.assertEqual((o.rpm, o.feed_mm_min, o.power_w), (whole_["rpm"], whole_["feed_mm_min"], whole_["power_w"]))
                self.assertIn("small_dimple", codes(o.notices))

    def test_an_edge_that_is_left_sharp_is_not_called_a_bevel(self):
        o, ops = self.spots("longmill-mk2-30x30", "brass")
        self.assertEqual(o.chamfer_mm, 0)
        self.assertNotRegex(said([o.goal]) + said([o.goal], "es"), r"bevel|chafl")
        self.assertIn("left sharp", said([n.text for n in o.notices if n.code == "small_dimple"]))
        tap = next(x for x in made(box_part((60, 40, 8), [hole(at=(20, 20, 8), d=3.3, depth=8, thread="M4", through=True, bottom="open")]),
                                   "brass", Machine(**{**CENTRE.__dict__, "spindle_w": 200}), held="tabs")[0] if x.kind == "tap")
        self.assertFalse(tap.manual)
        self.assertNotRegex(said([tap.why_here], "es"), "achaflanad")

    def test_if_not_even_the_least_dimple_can_be_driven_it_is_said_as_before(self):
        weak = Machine(**{**self.MACHINES["sherline-5410"].__dict__, "spindle_w": 5})
        o = next(o for o in made(box_part(holes=[hole(d=3.3)]), "steel", weak)[0] if o.kind == "spot")
        self.assertIn("over_power", codes(o.notices))
        self.assertAlmostEqual(2 * (o.z_top - o.z_bottom), cutting.DIMPLE * 3.3, places=2)

    def test_with_power_enough_nothing_changes(self):
        o, _ = self.spots("tormach-1100mx", "al6061")
        self.assertGreater(o.chamfer_mm, 0)
        self.assertNotIn("small_dimple", codes(o.notices))
        self.assertNotIn("power", o.limited_by)


class Fits(unittest.TestCase):
    def test_a_seat_is_left_small_and_finished_to_the_middle_of_its_limits(self):
        ops = made(box_part(holes=[hole(d=22, fit="H7")]))[0]
        last = next(o for o in ops if o.id.endswith("bore-fit-1"))
        self.assertAlmostEqual(last.holes[0]["d_mm"] - 2 * last.leave_side_mm, 22 + 0.021 / 2)   # H7 at 22 mm: +0.021 / 0
        self.assertEqual((last.holes[0]["d_mm"], last.editable["leave_side_mm"]["min"]), (22.021, 0.001))      # and it cannot go over
        self.assertEqual((last.quality[0]["nominal_mm"], last.quality[0]["plus_mm"], last.quality[0]["minus_mm"]), (22, 0.021, 0.0))
        same = [o for o in ops if o.setup == last.setup and o.kind == "contour_finish"]
        self.assertTrue(all("h1" in [h["id"] for h in o.holes] for o in same))                   # nobody takes that skin off before
        self.assertIn("measure_before_unloading", codes(last.notices))

    def test_a_seat_with_a_hole_behind_leaves_no_walls_for_anybody_else(self):
        f = box_part(holes=[Hole("h1", (30, 20, 10), UP, 22, 7, False, "flat", "k", fit="H7"),
                            Hole("h2", (30, 20, 3), UP, 17, 3, True, "open", "k")],
                     floors={UP: [3]})
        f.views[4].floors[1]["area_mm2"] = 153.1
        ops = made(f, held="tabs")[0]
        self.assertFalse([o.id for o in ops if o.kind == "contour_finish"])
        self.assertEqual([o.holes[0]["id"] for o in ops if o.kind == "bore" and o.holes[0]["id"] in ("h1", "h2")], ["h2", "h1"])

    def test_the_floor_of_a_wide_seat_is_finished_with_the_other_floors_and_not_in_rings(self):
        f = box_part(holes=[Hole("h1", (30, 20, 10), UP, 22, 7, False, "flat", fit="H7")], floors={UP: [3]})
        ops = made(f)[0]
        seat = next(o for o in ops if "bore-fit" in o.id)
        self.assertIn(seat.z_bottom, next(o for o in ops if o.kind == "floor_finish" and o.setup == seat.setup).levels)

    def test_a_narrow_one_is_first_opened_leaving_a_little(self):
        ops = [o for o in made(box_part(holes=[hole(d=8, fit="H7")]))[0] if o.kind == "bore"]
        self.assertEqual([o.id.split("-", 1)[1] for o in ops], ["bore-1", "bore-fit-1"])
        self.assertGreater(ops[0].leave_side_mm, 0.04)
        self.assertGreater(ops[1].holes[0]["d_mm"] - 2 * ops[1].leave_side_mm, 8)

    def test_with_its_reamer_and_a_spindle_slow_enough_it_is_reamed(self):
        reamer = Tool("reamer-8", 20, "reamer", 8, 6, 25, 35, 8, material="hss_e")
        ops = made(box_part(holes=[hole(d=8, fit="H7")]), machine=CENTRE, tools=[*magazine(), reamer])[0]
        self.assertEqual([o.kind for o in ops if o.holes and o.kind in ("bore", "ream")], ["bore", "ream"])
        self.assertNotIn("ream", kinds(made(box_part(holes=[hole(d=8, fit="H7")]), tools=[*magazine(), reamer])[0]))      # too fast

    def test_a_fit_too_narrow_for_the_roughing_mill_is_opened_before_its_last_pass(self):
        """12 mm hole and a 12 mm mill: the roughing left it, the thinner one of the helix took it for open, and the last pass, with the
        figures of a skin of 0.1 mm, went into solid metal."""
        wide = dataclasses.replace(next(t for t in magazine() if t.id == "flat-6-3f"), id="flat-12", number=90, d_mm=12.0, shank_d_mm=12.0,
                                   flute_length_mm=30, stickout_mm=40)
        for d, opened in ((12, True), (22, False)):
            ops = made(box_part(holes=[hole(d=d, fit="H7")]), tools=[*magazine(), wide])[0]
            self.assertEqual(next(o for o in ops if o.kind == "rough").tool, "flat-12")
            names = [o.id for o in ops if o.kind == "bore"]
            self.assertEqual(names, ["s1-bore-1", "s1-bore-fit-1"] if opened else ["s1-bore-fit-1"], d)

    def test_a_fit_that_the_roughing_does_not_open_to_its_bottom_is_opened_before_its_last_pass(self):
        """The roughing stops over the jaws, or at the floor of a pocket, and the last pass, that takes 0.1 mm off, went on into solid metal."""
        def block(more: float, *cuts):
            part = cq.Workplane().box(60, 40, 20, centered=(True, True, False))
            f, shape = seen(functools.reduce(lambda s, c: s.cut(c), cuts, part))
            for h in f.holes:
                h.fit = "H7"
            return planned(f, shape, **({"stock": Stock(auto=False, size_mm=(64, 44, 20 + more))} if more else {}))
        through = cq.Workplane().circle(8).extrude(20)
        for more, cuts, opened in ((1, [through], ["bore", "bore-fit"]), (8, [through], ["bore-fit"]), (0, [through], ["bore-fit"]),
                                   (1, [through, cq.Workplane(origin=(0, 0, 13)).circle(11).extrude(7)], ["bore", "bore-fit", "bore-fit"])):
            ops, _, notices, _ = block(more, *cuts)
            bored = [o for o in ops if o.kind == "bore"]
            self.assertEqual([o.id.split("-", 1)[1].rsplit("-", 1)[0] for o in bored], opened, (more, len(cuts)))
            self.assertLess(bored[-1].z_bottom, 0)
            self.assertNotIn("hole_not_whole", codes(notices), more)                    # it goes down between the jaws, as any other hole
        self.assertGreater(ops[0].z_top, -20)

    def test_what_no_tool_opens_whole_is_roughed_as_far_as_it_gets(self):
        """40 mm deep, and the tools reach 22: said as a hole that is not made, and not left solid besides."""
        f, shape = seen(cq.Workplane().box(60, 40, 30, centered=(True, True, False))
                        .cut(cq.Workplane("XZ", origin=(0, 21, 15)).circle(8).extrude(42)))
        f.holes[0].fit = "H7"
        ops, _, notices, _ = planned(f, shape)
        self.assertIn("no_tool_for_hole", codes(notices))
        self.assertFalse([h["id"] for o in ops if o.kind == "rough" for h in o.holes])

    def test_a_fit_wider_than_the_table_is_said_and_the_plan_goes_on(self):
        ops, _, notices, _ = made(box_part(holes=[hole(d=54, fit="H7")], size=(90, 80, 10)))
        self.assertIn("fit_not_known", codes(notices))
        self.assertTrue([o for o in ops if "bore-fit" in o.id])

    def test_only_a_fit_of_the_table_carries_limits(self):
        for o in made(box_part(holes=[hole(d=2.5), hole("h2", (40, 20, 10), 22, fit="H7")]))[0]:
            for q in o.quality:
                self.assertEqual(q["plus_mm"] is not None, o.id.endswith("bore-fit-1"))


class Around(unittest.TestCase):
    """What the simulation would refuse is not asked for: the whole tool is looked at, with its shank and its holder."""
    def test_a_hole_that_goes_through_is_made_from_the_side_with_nothing_around_it(self):
        ops, _, notices, places = planned(*knee("muslo"))
        up = {s.id: tuple(int(x) for x in s.up) for s in places}
        for kind in ("spot", "drill"):
            o = [o for o in ops if o.kind == kind]
            self.assertEqual([(up[x.setup], len(x.holes)) for x in o], [((0, 0, -1), 4)], kind)          # and not inside the L
        self.assertFalse(codes(notices) & {"no_tool_for_hole", "not_spotted"})

    def test_if_the_spot_drill_does_not_fit_but_the_drill_does_it_goes_in_slowly_and_says_so(self):
        f, shape = by_wall(8)
        ops, _, _, _ = planned(f, shape)
        self.assertFalse([o for o in ops if o.kind == "spot"])
        o = next(o for o in ops if o.kind == "drill")
        told = next(n for n in o.notices if n.code == "not_spotted")
        self.assertEqual(told.level, "warning")
        self.assertIn("puntear", told.text.es)
        clear = next(o for o in planned(*by_wall(8, away=20))[0] if o.kind == "drill")
        self.assertLessEqual(o.feed_mm_min, clear.feed_mm_min)
        self.assertAlmostEqual(o.fz_mm, o.ranges["fz_mm"][0], delta=1e-4)                       # and never less: it would rub
        self.assertEqual(errors(whole(shape)), [])

    def test_a_hole_nothing_gets_to_is_left_out_with_what_it_takes_and_the_rest_comes_whole(self):
        f, shape = by_wall(20)
        f.holes[0].thread = "M3"
        ops, _, notices, _ = planned(f, shape)
        self.assertFalse([o for o in ops if o.kind in ("spot", "drill", "bore", "tap")])
        told = next(n for n in notices if n.code == "no_tool_for_hole")
        self.assertIn(f.holes[0].id, told.text.en)
        self.assertIn("stick out 28 mm", told.text.en)                          # 20 of wall, 6 of hole, its point, and 1 to spare
        self.assertIn("a mano", told.text.es)
        long = [*magazine("drill-2-5"), Tool("long", 30, "drill", 2.5, 2, 30, 34, 2.5, 34, tip_angle_deg=140)]
        self.assertIn("drill", kinds(planned(f, shape, long)[0]))
        plan = whole(shape)
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])

    def test_a_pocket_deeper_than_the_tools_is_left_unfinished_and_said(self):
        f, shape = seen(cq.Workplane().box(50, 40, 36, centered=False).cut(
            cq.Workplane(origin=(10, 10, 6)).box(30, 20, 40, centered=False).edges("|Z").fillet(4)))
        ops, _, notices, places = planned(f, shape)
        told = next(n for n in notices if n.code == "floor_too_deep")
        self.assertIn("31", told.text.en)                                                       # it has to stick out 30 + 1
        s = next(s for s in places if s.up[2] > 0)
        top = setups.placed(f, s)[1][2]
        for o in ops:
            if o.setup == s.id:
                self.assertGreaterEqual(o.z_bottom, top - 23.01, o.id)
        self.assertEqual(errors(whole(shape)), [])

    def test_a_floor_lower_than_the_jaws_is_said_with_the_block_it_takes(self):
        """A block of one's own is held by the part itself: what was under the jaws was not in the plan, and nobody said it."""
        f, shape = seen(block(cq.Workplane(origin=(0, 0, 1.5)).rect(25, 25).extrude(30).edges("|Z").fillet(4), x=60, y=60, z=24))

        def plan(high: float) -> tuple:
            request = Request(PartRef("library", id="x"), "al6061", ROUTER, magazine(), Stock(False, (66.0, 66.0, high)))
            places = setups.choose(f, request.stock, ROUTER, "vise", shape)
            ops, _, notices = planner.plan(f, request, places)
            up = next(s for s in places if s.up[2] > 0)
            lowest = min(o.z_bottom for o in ops if o.setup == up.id)
            return [n for n in notices if n.code == "floor_in_the_jaws"], round(lowest - setups.placed(f, up)[0][2] - 1.5, 2)
        told, short = plan(27.0)
        self.assertEqual([n.level for n in told], ["warning"])
        self.assertGreater(short, 0.5)
        self.assertIn("22.5 mm down", told[0].text.en)
        self.assertIn(f"is left {short:g} mm short", told[0].text.en)
        high = float(re.search(r"block ([\d.]+) mm high or more", told[0].text.en)[1])
        self.assertEqual(plan(high), ([], 0.0))
        self.assertTrue(plan(high - 0.5)[0])

    def test_a_hole_goes_down_between_the_jaws_and_one_that_cannot_says_with_which_block_it_would(self):
        """With a block of one's own the jaws hold the part, and no hole was made under their top."""
        points = [(x, y) for x in (-14, 14) for y in (-9, 9)]
        f, shape = seen(cq.Workplane().box(40, 30, 10, centered=(True, True, False)).faces(">Z").workplane().pushPoints(points).hole(3.4))
        for high in (13, 10):
            ops, _, notices, places = planned(f, shape, stock=Stock(auto=False, size_mm=(46, 36, high)))
            self.assertNotIn("hole_not_whole", codes(notices), high)
            drill = step_of(ops, "drill")
            self.assertEqual((drill.setup, len(drill.holes)), ("s1", 4), high)
            self.assertLess(drill.z_bottom, -places[0].stock_mm[2] + places[0].grip_mm, high)
            self.assertEqual("Some tools come out under it: h1, h2, h3, h4" in said(places[0].clamping), high == 10, high)

        def wide(high: float, fit: str | None = None, d: float = 22, size: float = 62) -> list:
            f, shape = seen(cq.Workplane().box(56, 56, 8, centered=(True, True, False)).faces(">Z").workplane().hole(d))
            f.holes[0].fit = fit
            return planned(f, shape, stock=Stock(auto=False, size_mm=(size, size, high)))[2]

        def beside(high: float) -> list:                                                     # 1 mm of wall between it and each jaw
            return wide(high, "H7", 54, 56)
        told = next(n for n in beside(11) if n.code == "hole_not_whole")
        high = float(re.search(r"Start from a block ([\d.]+) mm high", told.text.en).group(1))
        self.assertGreater(high, 11)
        self.assertNotIn("hole_not_whole", codes(beside(high)))
        self.assertNotIn("hole_not_whole", codes(wide(11)))                                  # without a fit, half of its wall from each
        self.assertNotIn("hole_not_whole", codes(wide(11, "H7")))                            # with one, whole, between the jaws

    def test_nothing_is_milled_so_low_that_the_moves_have_to_go_round_the_jaws(self):
        """5 hundredths over them, `toolpath` kept off and left a rim of 0.4 mm half way up, that the other setup did not know of."""
        for high in (10, 20):
            f, shape = seen(cq.Workplane().box(60, 60, high, centered=(True, True, False)))
            ops, _, _, places = planned(f, shape, stock=Stock(auto=False, size_mm=(66, 66, high + 3)))
            for o in (o for o in ops if o.kind in ("rough", "contour_finish")):
                s = next(s for s in places if s.id == o.setup)
                self.assertGreaterEqual(o.z_bottom, -s.stock_mm[2] + s.grip_mm + 0.5 - 1e-6, (high, o.id))

    def test_a_floor_is_roughed_down_to_it_before_its_last_pass(self):
        """The flange of the L is 23 mm high: 1 more than what the tool cuts, but its shank is no wider."""
        ops = planned(*knee("muslo"))[0]
        rough, floor, wall = (next(o for o in ops if o.setup == "s1" and o.kind == k) for k in ("rough", "floor_finish", "contour_finish"))
        self.assertEqual(rough.z_bottom, floor.z_bottom)
        self.assertGreaterEqual(wall.z_bottom, wall.z_top - 22.4)

    def test_a_sharp_inner_corner_is_said(self):
        f, shape = seen(cq.Workplane().box(50, 40, 12, centered=False).cut(cq.Workplane(origin=(10, 10, 6)).box(30, 20, 9, centered=False)))
        ops, _, notices, _ = planned(f, shape)
        told = next(n for n in notices if n.code == "corner_rounder")
        self.assertIn("3 mm", told.text.en)
        self.assertIn("contour_finish", kinds(ops))
        self.assertNotIn("corner_too_tight", codes(notices))


class Knee(unittest.TestCase):
    """The two parts of the knee of the repository. Nobody drew them to be milled: they are whole, or the plan says what is not."""
    def check(self, name: str, material: str) -> dict:
        plan = whole(knee(name)[1], material)
        self.assertEqual(errors(plan), [])
        self.assertEqual(plan["simulation"]["gouge_max_mm"], 0)
        self.assertTrue(plan["gcode"]["files"])
        made_ = {h["id"] for o in plan["operations"] for h in o["holes"]}
        self.assertEqual({h["id"] for h in plan["features"]["holes"] if h["d_mm"] < 10} - made_, set())
        self.assertFalse({n["code"] for n in plan["notices"]} & {"hole_not_whole", "low_grip", "no_tool_for_hole", "hard_to_hold"})
        return plan

    def test_the_thigh(self):
        plan = self.check("muslo", "al6061")
        told = [(o["id"], n["text"]["es"]) for o in plan["operations"] for n in o["notices"] if n["code"] == "wall_foot"]
        self.assertEqual([i for i, _ in told], ["s1-contour_finish-1"])                      # a wall 23 mm deep, a cutting length of 22
        self.assertIn("0,6 mm", told[0][1])

    def test_with_a_marked_face_on_top_z_is_measured_from_it_whatever_the_block_measures(self):
        """The holes of the sides were placed from that same face: to add there what the block has over would move everything else."""
        ops, tools, _, places = planned(*knee("tibia"))
        touch = {"x": 5, "y": 5, "z_mm": 0.0, "flat_mm": 20.0, "measure_mm": 25.0}
        steps = {s.id: said(planner.zero_steps(s, tools[0], ROUTER, touch), "es") for s in places}
        self.assertEqual({i for i, t in steps.items() if "lo que alza el bloque" in t}, {"s2", "s4"})
        self.assertEqual({i for i, t in steps.items() if "Altura:" in t}, {"s2", "s4"})

    def test_a_round_edge_on_top_is_not_a_flat_face_to_finish(self):
        """From its sides the shin shows its discs edge on: nothing flat at the height where it begins."""
        levels = {o.setup: o.levels for o in planned(*knee("tibia"))[0] if o.kind == "floor_finish"}
        self.assertEqual(levels, {"s3": [-4.0], "s4": [-9.0]})

    def test_the_shin(self):
        """A fork: its holes go first, with the block whole."""
        plan = self.check("tibia", "pom")
        self.assertEqual([o["setup"] for o in plan["operations"] if o["kind"] == "drill"], ["s1", "s2"])
        for o in plan["operations"]:
            if o["setup"] in ("s1", "s2"):
                self.assertIn("todavía entero" if o["kind"] == "drill" else "", o["why_here"]["es"])

    def test_if_there_is_hardly_anything_to_hold_it_by_it_is_the_first_thing_said(self):
        f, shape = knee("tibia")
        places = setups.choose(f, Stock(), ROUTER, "vise", shape)
        places[-1].grip_mm = 0.5
        notices = planner.plan(f, Request(PartRef("library", id="x"), "pom", ROUTER, magazine()), places)[2]
        self.assertEqual(notices[0].code, "hard_to_hold")
        self.assertIn("imprimir", notices[0].text.es)


class Sides(unittest.TestCase):
    """What only a side lets in: pockets, holes, and what is said when there is nothing to make them with."""
    def test_a_pocket_in_a_side_without_holes_is_milled_from_there(self):
        ops, _, notices, places = planned(*seen(block(pocket_y())))
        self.assertEqual([p.up for p in places][-1], (0.0, -1.0, 0.0))
        self.assertEqual(kinds(ops, "s3"), ["rough", "floor_finish", "contour_finish"])
        self.assertEqual({o.z_bottom for o in ops if o.setup == "s3"}, {-3.0})
        self.assertTrue(all(planner.inside(o, ops) for o in ops if o.setup == "s3" and o.kind != "floor_finish"))
        self.assertTrue(places[-1].milled)
        self.assertNotIn("side_not_milled", codes(notices))

    def test_it_comes_out_whole_and_with_its_files(self):
        plan = whole(seen(block(pocket_y().edges("|Y").fillet(3.2)))[1])
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])
        self.assertNotIn("not_reached", {c["code"] for c in plan["simulation"]["checks"]})

    def test_a_pocket_and_a_hole_in_the_same_side_are_both_made(self):
        ops, _, notices, _ = planned(*seen(block(pocket_y(x=-8), bore_y(4.5, 5, x=20))))
        self.assertEqual(kinds(ops, "s3"), ["rough", "floor_finish", "contour_finish", "bore"])
        self.assertTrue(all([q["id"] for q in o.holes] == ["h1"] for o in ops if o.setup == "s3" and o.kind != "floor_finish"))
        self.assertEqual([n.code for n in notices if n.level != "info"], [])

    def test_what_is_open_to_the_top_is_not_milled_again_from_the_side(self):
        step = cq.Workplane().box(70, 10, 10, centered=(True, True, False)).translate((0, -20, 10))
        ops, _, notices, places = planned(*seen(block(step, bore_y(4.5, 5, z=5))))
        self.assertEqual(kinds(ops, places[-1].id), ["bore"])
        self.assertNotIn("side_not_milled", codes(notices))

    def test_a_pocket_that_no_tool_makes_is_said_with_the_tool_it_takes(self):
        ops, _, notices, places = planned(*seen(block(pocket_y(wide=20, deep=14, high=3, z=8))))
        self.assertEqual(len(places), 2)                                                          # nothing to do in that side
        told = next(n for n in notices if n.code == "side_not_milled")
        self.assertIn("14 mm", told.text.en)
        self.assertRegex(told.text.en, r"end mill of (2[.,]\d|3) mm or less with 14[.,]5 mm")
        self.assertEqual([g.up for g in places[0].gone], [(0.0, -1.0, 0.0)])

    @staticmethod
    def fork(*more):
        """A base with two ears and a pin across them, and holes in the base that the gap between them is seen through."""
        part = cq.Workplane().box(40, 30, 6, centered=(True, True, False))
        for x in (-12, 12):
            part = part.union(cq.Workplane().box(6, 30, 28, centered=(True, True, False)).translate((x, 0, 0)))
        for y in (-9, 9):
            part = part.cut(cq.Workplane(origin=(0, y, -1)).circle(2.25).extrude(8))
        for x in (cq.Workplane("YZ", origin=(-50, 0, 19)).circle(3).extrude(100), *more):
            part = part.cut(x)
        return part

    def test_what_another_side_opens_is_not_told_as_missing_from_this_one(self):
        f, shape = seen(self.fork())
        ops, _, notices, places = planned(f, shape)
        self.assertTrue([o for o in ops if o.kind == "rough" and next(s for s in places if s.id == o.setup).side])
        self.assertNotIn("side_not_milled", codes(notices))

    def test_and_what_nobody_opens_still_is_and_only_that(self):
        f, shape = seen(self.fork(cq.Workplane().box(1.0, 12, 5, centered=(True, True, False)).translate((6, 0, 0))))
        _, _, notices, _ = planned(f, shape)
        told = [n for n in notices if n.code == "side_not_milled"]
        self.assertEqual(len(told), 1)
        self.assertIn("−Z", told[0].text.en)
        self.assertIn(" 5 mm down", told[0].text.en)

    def test_a_window_in_the_wall_of_a_box_is_opened_from_its_side(self):
        """The back of that wall is only seen from inside the box: without its height nothing told the window from what the top opens."""
        window = cq.Workplane("YZ", origin=(24, 0, 12)).slot2D(14, 7).extrude(10)
        f, shape = seen(self.box().cut(window).cut(cq.Workplane("YZ", origin=(24, 14, 12)).circle(2.25).extrude(10)))
        ops, _, notices, places = planned(f, shape)
        self.assertEqual(places[-1].up, (1.0, 0.0, 0.0))
        self.assertEqual({(o.kind, o.z_bottom) for o in ops if o.id.startswith("s3-") and "-in-" in o.id},
                         {("rough", -5.3), ("contour_finish", -5.3)})
        self.assertNotIn("side_not_milled", codes(notices))
        plan = whole(shape)
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])
        self.assertLess(plan["simulation"]["leftover_max_mm"], 0.15)

    def test_a_pocket_with_a_slanted_or_round_floor_gets_its_files_and_says_how_it_is_left(self):
        """Its walls were finished on top of the steps of the roughing, and the simulation stopped the whole plan."""
        slanted = cq.Workplane("XY", origin=(0, 6, 8)).polyline([(26, -6), (26, 8), (20, 8), (23, -6)]).close().extrude(8)
        round_ = cq.Workplane("XY", origin=(31, 0, 12)).sphere(10)
        for name, away in (("slanted", slanted), ("round", round_)):
            f, shape = seen(block(away, x=50, y=40, z=24))
            plan = whole(shape)
            self.assertEqual(errors(plan), [], name)
            self.assertTrue(plan["gcode"]["files"], name)
            ops, _, notices, places = planned(f, shape)
            self.assertEqual(places[-1].up, (1.0, 0.0, 0.0), name)
            self.assertNotIn("contour_finish", kinds(ops, "s3"), name)
            self.assertEqual(step_of([o for o in ops if o.setup == "s3"], "rough-in").leave_side_mm, 0.0, name)
            self.assertIn("side_floor_not_flat", codes(notices), name)
        self.assertNotIn("side_floor_not_flat", codes(planned(*seen(block(pocket_y())))[2]))

    def test_what_is_opened_from_a_side_and_the_sides_left_out_are_told_to_the_setups(self):
        """`setups.notices` says what nobody makes there: it has to know what is made, and what has its own notice."""
        _, _, _, places = planned(*seen(block(pocket_y())))
        (top, low, region), = places[-1].pockets
        self.assertAlmostEqual(top, 0.0, delta=0.05)
        self.assertAlmostEqual(low, -3.0, delta=0.05)
        self.assertAlmostEqual(region.area, 20 * 8, delta=2)
        _, _, _, places = planned(*seen(block(pocket_y(wide=20, deep=14, high=3, z=8))))
        self.assertEqual([len(g.pockets) for g in places[0].gone], [1])

    @staticmethod
    def box():
        """60 × 50 × 22, open at the top, with a wall of 5 mm all round."""
        return block(cq.Workplane(origin=(0, 0, 4)).rect(50, 40).extrude(20).edges("|Z").fillet(4), x=60, y=50, z=22)

    def test_a_hole_of_a_side_that_is_left_out_is_named_with_the_tool_it_takes(self):
        ops, _, notices, places = planned(*seen(block(bore_y(4.5, 12))), tools=magazine("drill-4-5"))
        self.assertEqual(len(places), 2)
        told = next(n for n in notices if n.code == "no_tool_for_hole")
        self.assertIn("h1", told.text.en)
        self.assertIn("12 mm", told.text.en)
        self.assertEqual([g.up for g in places[0].gone], [(0.0, -1.0, 0.0)])

    def test_holes_right_across_blame_neither_the_jaws_nor_their_angle_nor_a_setup_that_is_gone(self):
        """What is missing is a long tool, or somewhere to hold the finished part by: `setups.notices` says the second."""
        _, _, notices, places = planned(*seen(block(*(bore_y(10, 30, x=x, y=-15) for x in (-16, 0, 16)), x=50, y=30, z=16)))
        self.assertEqual(len(places), 2)
        text = said([n.text for n in notices])
        for wrong in ("setup 3", "jaws", "slanted"):
            self.assertNotIn(wrong, text)
        self.assertTrue(places[0].not_held or "no_tool_for_hole" in codes(notices))

    def test_a_bowl_in_the_middle_is_cut_to_its_bottom(self):
        """It is not seen among the floors nor the walls: the jaws were set over it, and its last 3.6 mm stayed there without a word."""
        plan = whole(seen(block(cq.Workplane("XY").sphere(20).translate((0, 0, 26)), x=50, y=50, z=16))[1])
        self.assertEqual(errors(plan), [])
        self.assertLess(plan["simulation"]["leftover_max_mm"], 0.3)

    def test_the_shank_stays_over_the_mouth_of_a_hole_as_deep_as_the_edges(self):
        """The flat-2-2f has 6 mm of edges and a 3 mm shank: at 6 mm sharp the simulation stops the plan for two hundredths."""
        f, shape = seen(block(bore_y(2.4, 6)))
        o = next(o for o in planned(f, shape)[0] if o.kind == "bore")
        self.assertEqual((o.tool, o.holes[0]["z_bottom"]), ("flat-2-2f", -5.96))
        plan = whole(shape)
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])


class Mouths(unittest.TestCase):
    """Holes that open out at their mouth: countersunk, bevelled or rounded. The drill touched the cone by 0.006 mm³ and was refused."""
    @staticmethod
    def plate(mouth: str, d=4.5, high=8):
        out = cq.Workplane().box(50, 40, high, centered=(True, True, False)).faces(">Z").workplane()
        if mouth == "countersunk":
            return out.rect(30, 20, forConstruction=True).vertices().cskHole(d, 2 * d, 90)
        out = out.pushPoints([(10, 0)]).hole(d).faces(">Z").edges("%CIRCLE")
        return out.chamfer(0.3) if mouth == "bevelled" else out.fillet(1)

    def test_they_are_drilled_whole_and_opened_afterwards(self):
        for mouth, many in (("countersunk", 4), ("bevelled", 1), ("rounded", 1)):
            f, shape = seen(self.plate(mouth))
            ops, _, notices, _ = planned(f, shape)
            self.assertEqual([n.code for n in notices if n.level != "info"], [], mouth)
            drill = step_of(ops, "drill")
            self.assertEqual(len(drill.holes), many, mouth)
            bevels = [o.n for o in ops if o.setup == drill.setup and o.kind == "chamfer"]
            if mouth == "rounded":                                                  # with a ball nose, that needs no hole to get into
                self.assertIn("surface_finish", kinds(ops, drill.setup))
            else:
                self.assertTrue(bevels and min(bevels) > drill.n, mouth)

    def test_a_countersunk_plate_comes_out_whole_and_with_its_files(self):
        plan = whole(seen(self.plate("countersunk"))[1])
        self.assertEqual(errors(plan), [])
        self.assertTrue(plan["gcode"]["files"])
        self.assertLess(plan["simulation"]["leftover_max_mm"], 0.1)

    def test_the_mills_keep_off_the_whole_mouth_and_not_only_the_hole(self):
        ops = planned(*seen(self.plate("countersunk")))[0]
        rough = next(o for o in ops if o.kind == "rough" and o.holes)
        self.assertEqual({round(q["d_mm"], 1) for q in rough.holes}, {9.0})
        self.assertEqual({q["d_mm"] for q in step_of(ops, "drill").holes}, {4.5})

    def test_one_in_a_side_is_opened_there(self):
        cone = cq.Workplane("YZ", origin=(25, 0, 12)).circle(4.5).workplane(offset=-2.25).circle(2.25).loft()
        f, shape = seen(block(cq.Workplane("YZ", origin=(17, 0, 12)).circle(2.25).extrude(10), cone, x=50, y=40, z=24))
        ops, _, notices, places = planned(f, shape)
        self.assertEqual(places[-1].up, (1.0, 0.0, 0.0))
        self.assertIn("chamfer", kinds(ops, "s3"))
        self.assertTrue({"drill", "bore"} & set(kinds(ops, "s3")))
        self.assertNotIn("side_not_milled", codes(notices))


class Threads(unittest.TestCase):
    def test_a_router_leaves_the_tap_for_the_hand_with_its_steps(self):
        ops, _, _, _ = made(box_part(holes=[hole(thread="M3")]))
        o = next(o for o in ops if o.kind == "tap")
        self.assertTrue(o.manual)
        self.assertEqual((o.change, o.rpm, o.tool), ("none", 0, "tap-m3"))
        self.assertGreaterEqual(len(o.change_steps), 3)
        self.assertIn("0,5 mm por vuelta", said(o.change_steps, "es"))
        self.assertGreater(o.time["manual"], 0)
        self.assertIn("tap_breaks", codes(o.notices))
        self.assertGreater(o.n, next(o.n for o in ops if o.kind == "drill"))

    def test_only_linuxcnc_with_a_spindle_that_follows_the_pitch_taps_by_machine(self):
        f = box_part((60, 40, 8), [hole(at=(20, 20, 8), depth=8, thread="M3", through=True, bottom="open")])
        o = next(o for o in made(f, machine=CENTRE, held="tabs")[0] if o.kind == "tap")
        self.assertFalse(o.manual)
        self.assertAlmostEqual(o.feed_mm_min, o.rpm * 0.5, delta=0.5)
        other = Machine(**{**CENTRE.__dict__, "controller": "grblhal", "atc": False})
        self.assertTrue(next(o for o in made(f, machine=other, held="tabs")[0] if o.kind == "tap").manual)

    def plate(self, *through: bool, held="vise", y=20) -> tuple:
        """8 mm thick, with M4 threads: right through, or 6 mm deep with a bottom."""
        work = cq.Workplane().box(60, 40, 8, centered=False)
        for i, right in enumerate(through):
            work = work.cut(cq.Workplane(origin=(15 + 30 * i, y, -1 if right else 2)).circle(1.65).extrude(10))
        f, shape = seen(work)
        for h in f.holes:
            h.thread = "M4"
        self.assertEqual(sorted(h.through for h in f.holes), sorted(through))
        request = Request(PartRef("library", id="x"), "al6061", self.TORMACH, magazine(), Stock(), held)
        places = setups.choose(f, request.stock, request.machine, held, shape)
        return f, [o for o in planner.plan(f, request, places)[0] if o.kind == "tap"], places

    TORMACH = next(Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]
                   if m["id"] == "tormach-1100mx")

    def test_a_hole_with_a_bottom_is_never_tapped_by_machine_and_it_says_why(self):
        """The tap goes on down past the Z that is written until the spindle turns back, and nobody publishes how much."""
        for held, through in itertools.product(("vise", "tabs"), ((False,), (False, True))):
            with self.subTest(held=held, through=through):
                f, taps, _ = self.plate(*through, held=held)
                blind = {h.id for h in f.holes if not h.through}
                self.assertEqual({q["id"] for o in taps for q in o.holes}, {h.id for h in f.holes})
                for o in taps:
                    if not o.manual:
                        self.assertFalse(blind & {q["id"] for q in o.holes})
                own = next(o for o in taps if blind & {q["id"] for q in o.holes})
                self.assertIn("goes on down", own.why_here.en)
                self.assertIn("sigue bajando", own.why_here.es)

    def test_what_is_tapped_by_machine_comes_out_below_and_says_that_the_tap_runs_on(self):
        _, taps, places = self.plate(False, True, held="tabs")
        o = next(o for o in taps if not o.manual)
        self.assertEqual([q["through"] for q in o.holes], [True])
        told = next(n for n in o.notices if n.code == "tap_runs_on")
        self.assertEqual(told.level, "warning")
        self.assertNotRegex(told.text.en + told.text.es, r"\d")                                 # how much is not published
        self.assertEqual(o.setup, places[-1].id)                                                 # the block under it is gone by then

    def test_a_through_hole_with_the_block_still_under_it_is_tapped_by_hand(self):
        """In the vise the jaws hold some millimetres of block under the part: for the tap, that is a bottom."""
        _, taps, _ = self.plate(True, y=3.3)                                                  # beside a jaw once it is turned over
        self.assertEqual([(o.setup, o.manual) for o in taps], [("s1", True)])
        _, taps, places = self.plate(True)                                                    # far from them it goes out between the two
        self.assertEqual([(o.setup, o.manual) for o in taps], [("s2", False)])
        self.assertIn("tap_runs_on", codes(taps[0].notices))
        self.assertIn("Some tools come out under it: h1", said(places[1].clamping))

    def test_the_bevel_of_the_thread_is_made_when_spotting(self):
        strong = dataclasses.replace(ROUTER, spindle_w=2200)
        o = next(o for o in made(box_part(holes=[hole(thread="M3")]), machine=strong)[0] if o.kind == "spot")
        self.assertGreater(2 * o.chamfer_mm + 2.5, 3.0)

    def test_a_thread_stops_before_the_shank_of_its_tap_touches_the_part(self):
        """Ø2.5 right through 10 mm, and a tap with 10 mm of thread and a shank of 3.5: it does not go in to the end."""
        f = box_part(holes=[hole(thread="M3")])
        for machine, held in itertools.product((CENTRE, ROUTER), ("vise", "tabs")):
            ops, tools, _, places = made(f, machine=machine, held=held)
            o = next(o for o in ops if o.kind == "tap")
            self.assertTrue(o.manual)                                                            # by machine, the shank would run into it
            q = o.holes[0]
            self.assertAlmostEqual(q["z_top"] - q["z_bottom"], 9.5, delta=0.01)
            self.assertFalse(q["through"])                                                      # it does not come out below
            self.assertEqual(o.z_bottom, q["z_bottom"])
            told = next(n for n in o.notices if n.code == "thread_short")
            self.assertEqual(told.level, "info")
            self.assertIn("9,5 de los 10 mm", told.text.es)
            self.assertIn("M3", told.text.es)
            self.assertIn("9,5 mm", said([o.goal], "es") + said([o.quality[0]["with"]], "es"))
            self.assertNotIn("hasta el final", said(o.change_steps, "es"))
            self.assertTrue(next(o for o in ops if o.kind == "drill").holes[0]["through"])

    def test_a_thread_too_short_to_hold_says_which_tap_it_takes_and_the_plan_goes_on(self):
        short = next(t for t in magazine() if t.id == "tap-m3")
        short.flute_length_mm = 4
        for machine in (CENTRE, ROUTER):
            ops = made(box_part(holes=[hole(thread="M3")]), machine=machine, tools=[*magazine("tap-m3"), short])[0]
            o = next(o for o in ops if o.kind == "tap")
            told = next(n for n in o.notices if n.code == "thread_short")
            self.assertEqual(told.level, "warning")
            self.assertIn("3,5", told.text.es)
            self.assertIn("10,5 mm", told.text.es)                                              # the tap that would do

    def test_a_tap_with_a_thin_shank_threads_the_whole_hole(self):
        thin = next(t for t in magazine() if t.id == "tap-m3")
        thin.shank_d_mm = 2.2
        ops = made(box_part(holes=[hole(thread="M3")]), machine=CENTRE, tools=[*magazine("tap-m3"), thin], held="tabs")[0]
        o = next(o for o in ops if o.kind == "tap")
        self.assertFalse(o.manual)
        self.assertNotIn("thread_short", codes(o.notices))
        self.assertTrue(o.holes[0]["through"])

    def test_without_the_tap_the_plan_says_that_one_is_needed(self):
        ops, tools, notices, _ = made(box_part(holes=[hole(thread="M3")]), tools=magazine("tap-m3"))
        self.assertIn("no_tap", codes(notices))
        self.assertIn(next(o.tool for o in ops if o.kind == "tap"), {t.id for t in tools})

    def test_mdf_is_neither_drilled_nor_tapped(self):
        ops, _, notices, _ = made(box_part(holes=[hole(d=4.0, depth=6, thread="M3")]), "mdf")
        self.assertFalse({"drill", "spot", "tap"} & set(kinds(ops)))
        self.assertIn("bore", kinds(ops))
        self.assertIn("no_thread_here", codes(notices))
        self.assertTrue(all(o.power_w is None for o in ops))


class Coolant(unittest.TestCase):
    def test_dust_is_always_sucked_and_never_wetted(self):
        for material in ("mdf", "cfrp"):
            wet = Machine(**{**CENTRE.__dict__, "coolant": ["flood", "mist"]})
            ops, _, notices, _ = made(box_part(), material, wet)
            self.assertEqual({(o.coolant, tuple(o.coolant_codes)) for o in ops}, {("vacuum", ())}, material)
            self.assertIn("needs_extraction", codes(notices))

    def test_a_router_is_never_flooded(self):
        wet = Machine(**{**ROUTER.__dict__, "coolant": ["flood"]})
        self.assertNotIn("flood", {o.coolant for o in made(box_part(holes=[hole(thread="M3")]), machine=wet)[0]})

    def test_the_code_is_one_the_control_knows(self):
        f = box_part(holes=[hole()])
        for control, code in (("grbl", []), ("grblhal", ["M7"]), ("linuxcnc", ["M7"])):
            m = Machine(**{**ROUTER.__dict__, "controller": control, "coolant": ["mist"]})
            wet = [o for o in made(f, machine=m)[0] if o.coolant == "mist"]
            self.assertTrue(wet)
            self.assertEqual([o.coolant_codes for o in wet], [code] * len(wet), control)
        by_hand = next(o for o in made(f, machine=Machine(**{**ROUTER.__dict__, "coolant": ["mist"]}))[0] if o.coolant == "mist")
        self.assertIn("by hand", by_hand.coolant_why.en)
        mill = [o for o in made(f, machine=CENTRE)[0] if o.coolant == "flood"]
        self.assertTrue(mill)
        self.assertEqual({tuple(o.coolant_codes) for o in mill}, {("M8",)})

    def test_every_material_gets_one_that_exists(self):
        for material in cutting.data()["materials"]:
            for m in (ROUTER, CENTRE):
                for o in made(box_part(), material, m)[0]:
                    self.assertTrue(o.coolant in ("dry", "vacuum", *m.coolant), (material, o.id, o.coolant))


class Changes(unittest.TestCase):
    TOUCH = {"x": 10.0, "y": 30.0, "z_mm": -1.0, "flat_mm": 12.0}

    def setUp(self):
        self.ops, tools, _, self.places = made(box_part(holes=[hole()]))
        self.tools = {t.id: t for t in tools}
        self.second = next(o for a, o in zip(self.ops, self.ops[1:]) if o.change != "none" and a.setup == o.setup)
        self.before = self.ops[self.second.n - 2]

    def steps(self, touch, machine=ROUTER, o=None, before="same"):
        o = o or self.second
        place = next(s for s in self.places if s.id == o.setup)
        return planner.change_steps(o, self.before if before == "same" else before, place, self.tools[o.tool], machine, touch)

    def test_a_change_is_marked_only_when_the_tool_is_another(self):
        before = None
        for o in (o for o in self.ops if not o.manual):
            self.assertEqual(o.change != "none", before != o.tool, o.id)
            self.assertEqual(bool(o.change_steps), before != o.tool, o.id)
            before = o.tool

    def test_it_says_which_z_to_write_and_not_to_touch_x_nor_y(self):
        en, es = said(self.steps(self.TOUCH)), said(self.steps(self.TOUCH), "es")
        self.assertIn("there write Z = -1.000, not 0", en)
        self.assertIn("escribe ahí Z = -1.000, no 0", es)
        self.assertIn("No toques X ni Y", es)
        self.assertNotRegex(en + es, r"M0|M6|G28|G53|probe")

    def test_on_a_top_that_nobody_has_cut_z_is_zero(self):
        self.assertIn("write Z = 0.000. ", said(self.steps({**self.TOUCH, "z_mm": 0.0})))

    def test_a_touch_plate_only_where_it_fits(self):
        probe = Machine(**{**ROUTER.__dict__, "probe": True})
        self.assertIn("too small for a touch plate", said(self.steps(self.TOUCH, probe)))
        self.assertIn("put the touch plate there", said(self.steps({**self.TOUCH, "flat_mm": 30.0}, probe)))

    def test_with_nowhere_to_touch_it_does_not_make_one_up(self):
        en = said(self.steps(None))
        self.assertIn("tool setter", en)
        self.assertNotIn("write Z", en)

    def test_the_first_of_a_setup_sends_to_its_zero_which_has_x_y_and_z(self):
        for s in self.places:
            first = next(o for o in self.ops if o.setup == s.id)
            self.assertIn("«zero» of this setup", said(self.steps(self.TOUCH, o=first, before=None)))
            again = planner.zero_steps(s, self.tools[first.tool], ROUTER, self.TOUCH)
            for axis in "XYZ":
                self.assertRegex(said(again), axis + " = -?\\d", s.id)
            s.zero = again
            self.assertEqual(planner.zero_steps(s, self.tools[first.tool], ROUTER, self.TOUCH), again)

    def test_with_a_tool_table_nothing_is_touched_off_in_the_middle(self):
        ops, tools, _, places = made(box_part(holes=[hole()]), machine=CENTRE)
        changed = [o for o in ops if o.change != "none"]
        self.assertEqual({o.change for o in changed}, {"atc"})
        for o in changed:
            self.assertIn("tool table", said(o.change_steps))
            self.assertNotIn("paper", said(o.change_steps))
        self.assertTrue(all("tool table" in said(s.zero) for s in places))

    def test_a_hundredth_over_the_face_is_not_told_as_a_face_that_is_cut(self):
        for z in (0.01, -0.01, 0.3):
            es = said(self.steps({**self.TOUCH, "z_mm": z}), "es")
            self.assertIn(f"escribe ahí Z = {z:.3f}. ", es)
            self.assertNotIn("de más hondo", es)

    def test_with_one_file_for_all_nothing_is_said_of_blocks_paper_or_files_even_without_a_changer(self):
        by_hand = Machine(**{**CENTRE.__dict__, "atc": False})
        ops, tools, _, places = made(box_part(holes=[hole()]), machine=by_hand, tool_change="m6")
        for o in ops:
            if o.change_steps:
                words = said(planner.change_steps(o, None, places[0], next(t for t in tools if t.id == o.tool), by_hand, None, "m6"), "es")
                self.assertEqual(words, said(o.change_steps, "es"))
                for no in ("taco", "papel", "Carga el fichero"):
                    self.assertNotIn(no, words)
        for s in places:
            z = [t.es for t in s.zero if t.es.startswith("Z:")]
            self.assertTrue(z)
            self.assertNotRegex(" ".join(z), "taco|papel")
        self.assertIn("− 16,5)", " ".join(t.es for t in places[1].zero))           # turned over, with the table too: how high the block is

    def test_after_touching_off_on_a_gauge_block_the_tool_goes_up_and_the_block_is_taken_away(self):
        """The file begins by going to Z = 5, which may be lower than the block."""
        for steps in (self.steps(None), planner.zero_steps(self.places[0], self.tools["flat-6-3f"], ROUTER, None)):
            words = [t.es for t in steps]
            on, up, away = (next(i for i, w in enumerate(words) if x in w) for x in ("pon un taco", "por encima del taco", "quita el taco"))
            self.assertTrue(on < up < away)
            self.assertTrue(all(words[i].startswith("Z:") for i in (on, up, away)))
            self.assertFalse([w for w in words[:away] if all(x in w for x in ("Carga", "fichero"))])

    def test_on_a_raw_face_after_turning_it_over_what_the_block_measures_is_added_with_an_example(self):
        s = self.places[1]
        touch = {"x": 5, "y": 5, "z_mm": 0.0, "flat_mm": 20.0, "measure_mm": s.stock_mm[2]}
        for lang, high in (("es", "Altura:"), ("en", "Height:")):
            steps = [getattr(t, lang) for t in planner.zero_steps(s, self.tools["flat-6-3f"], ROUTER, touch)]
            self.assertEqual(sum(t.startswith(high) for t in steps), 1)
            z = next(t for t in steps if "Z = 0.000 + (" in t)
            self.assertIn(f"− {s.stock_mm[2]:g})", z.replace(",", "."))
            self.assertIn("Z = 0.400", z)
            self.assertGreater(steps.index(z), next(i for i, t in enumerate(steps) if t.startswith(high)))
            self.assertNotRegex(" ".join(steps), r"Z = 0\.000\.|\{")                        # never a bare number that contradicts it
        for other in ({**touch, "measure_mm": None}, {k: v for k, v in touch.items() if k != "measure_mm"}, None):
            self.assertNotIn("Height:", said(planner.zero_steps(s, self.tools["flat-6-3f"], ROUTER, other)))


class Asked(unittest.TestCase):
    def test_a_change_of_the_person_rules_and_says_what_it_would_have_been(self):
        f = box_part()
        was = next(o for o in made(f)[0] if o.id == "s1-rough-1")
        o = next(o for o in made(f, overrides={"s1-rough-1": {"rpm": 12000, "leave_side_mm": 0.2}})[0] if o.id == "s1-rough-1")
        self.assertEqual((o.rpm, o.leave_side_mm), (12000, 0.2))
        self.assertIn("override", o.limited_by)
        self.assertEqual(o.editable["rpm"]["calculated"], was.rpm)
        self.assertEqual(o.editable["leave_side_mm"]["calculated"], was.leave_side_mm)

    def test_a_dangerous_one_is_said_and_an_impossible_one_refused(self):
        f = box_part()
        edge = next(o for o in made(f)[0] if o.id == "s1-rough-1").editable["ap_mm"]
        o = next(o for o in made(f, overrides={"s1-rough-1": {"ap_mm": edge["max"]}})[0] if o.id == "s1-rough-1")
        self.assertIn("dangerous_value", codes(o.notices))
        for bad in ({"rpm": 60000}, {"rpm": -1}, {"leave_side_mm": 4}, {"no_such_thing": 1}):
            with self.assertRaises(PeticionMala):
                made(f, overrides={"s1-rough-1": bad})

    def test_the_finishing_pass_is_worked_out_for_what_the_roughing_is_told_to_leave(self):
        f = box_part(floors={UP: [5]})
        ops, *_ = made(f)
        edge = next(o for o in ops if o.id == "s1-rough-1").editable
        fine = next(o for o in ops if o.id == "s1-contour_finish-1")
        self.assertLess(edge["leave_side_mm"]["max"], 0.61)
        much = edge["leave_side_mm"]["max"]
        after = made(f, overrides={"s1-rough-1": {"leave_side_mm": much, "leave_floor_mm": 0.3}})[0]
        wall, floor = (next(o for o in after if o.id == f"s1-{k}_finish-1") for k in ("contour", "floor"))
        self.assertAlmostEqual(wall.ae_mm, much)
        self.assertGreater(wall.power_w, fine.power_w)
        self.assertIn(cutting.text("{v}", "{v}", v=much).en, wall.goal.en)
        self.assertAlmostEqual(floor.ap_mm, 0.3)
        self.assertAlmostEqual(floor.leave_side_mm, much)
        self.assertEqual([outside(o.__dict__) for o in (wall, floor)], [[], []])

    def test_the_last_pass_over_a_sheet_takes_what_its_roughing_left(self):
        """There is no facing there: the roughing takes the top down too."""
        f, shape = catalogue("spur_gear")
        for asked in (None, 0.3):
            request = Request(PartRef("library", id="spur_gear"), "pom", ROUTER, magazine(), Stock(), "tabs",
                              overrides={} if asked is None else {
                                  k: {"leave_floor_mm": asked} for k in ("s1-rough-1", "s1-rough-in-1", "s2-rough-1", "s2-rough-in-1")})
            ops = planner.plan(f, request, setups.choose(f, request.stock, ROUTER, "tabs", shape))[0]
            for o in (o for o in ops if o.kind == "floor_finish"):
                rough = next(r for r in ops if r.setup == o.setup and r.kind.startswith("rough"))
                self.assertEqual((o.ap_mm, rough.leave_floor_mm), (asked or 0.1, asked or 0.1))

    def test_what_each_step_leaves_is_said_with_its_two_figures(self):
        f = box_part(floors={UP: [5]})

        def told(**change) -> tuple:
            ops = made(f, overrides={"s1-rough-1": change} if change else {})[0]
            return tuple(next(o for o in ops if o.id == i).goal.es for i in ("s1-rough-1", "s1-contour_finish-1"))
        self.assertIn("0,1 mm en las paredes y en los suelos", told()[0])
        self.assertIn("0,3 mm en las paredes y 0,1 mm en los suelos", told(leave_side_mm=0.3)[0])
        rough, walls = told(leave_side_mm=0)
        self.assertIn("0,1 mm en los suelos y las paredes a medida", rough)
        self.assertTrue(walls.startswith("Repasa las paredes, que el desbaste ya dejó a medida"), walls)
        self.assertIn("las paredes y los suelos a medida", told(leave_side_mm=0, leave_floor_mm=0)[0])

    def test_a_fit_with_next_to_nothing_left_says_what_is_published(self):
        def last(left):
            ops = made(box_part(holes=[hole(d=8, fit="H7")]), overrides={"s1-bore-1": {"leave_side_mm": left}})[0]
            return next(o for o in ops if o.id == "s1-bore-fit-1")
        for left, told in ((0.0, True), (0.02, True), (0.05, False), (0.1, False)):
            o = last(left)
            self.assertEqual("little_to_finish" in codes(o.notices), told, left)
            self.assertEqual("datron_hsc" in o.sources, told, left)
            self.assertNotRegex(o.goal.es, r"\b0 mm")
        n = next(n for n in last(0.02).notices if n.code == "little_to_finish")
        self.assertIn("de 0,05 a 0,1 mm", n.text.es)

    def test_a_depth_of_cut_that_would_take_for_ever_is_refused_with_the_range(self):
        """0.02 mm in a part of 38 × 26 × 9: it went on for minutes and ran out of memory."""
        shape, mine = seen(cq.Workplane().box(38, 26, 9, centered=(True, True, False)).edges("|Z").fillet(4)), \
            Stock(auto=False, size_mm=(44, 32, 18))
        with self.assertRaises(PeticionMala) as bad:
            planned(*shape, stock=mine, overrides={"s1-rough-1": {"ap_mm": 0.02}})
        ops = planned(*shape, stock=mine)[0]
        for o in (o for o in ops if "ap_mm" in o.editable):
            self.assertLessEqual((o.z_top - o.z_bottom) / o.editable["ap_mm"]["min"], cutting.PASSES + 1e-6, o.id)
        low = next(o for o in ops if o.id == "s1-rough-1").editable["ap_mm"]["min"]
        self.assertIn(f"from {low:g} to", bad.exception.text.en)
        self.assertEqual(planned(*shape, stock=mine, overrides={"s1-rough-1": {"ap_mm": low}})[0][1].ap_mm, low)

    def test_what_nobody_takes_off_later_cannot_be_left(self):
        """The facing in a quick plan, the last pass of a fit, what is left for a reamer: not offered, and if it comes it is not used."""
        f = box_part(floors={UP: [5]})
        quick = made(f, mode="fast", overrides={"s1-face-1": {"leave_floor_mm": 0.5}})[0]
        for o in (o for o in quick if o.kind in ("face", "rough")):
            self.assertNotIn("leave_floor_mm", o.editable)
            self.assertEqual(o.leave_floor_mm, 0)
        self.assertIn("leave_not_used", codes(quick[0].notices))
        for o in made(f)[0]:
            self.assertEqual("leave_side_mm" in o.editable, o.kind == "rough", o.id)

    def test_a_reamer_gets_what_is_published_for_its_diameter_and_nobody_changes_it(self):
        reamer = Tool("reamer-8", 20, "reamer", 8, 6, 25, 35, 8, material="hss_e")
        rule = cutting.data()["rules"]["reaming_allowance_mm"]["table"]
        most = next(x["mm"] for x in rule if x["to_mm"] >= 8)
        for asked in (None, 0.0, 0.5):
            change = {} if asked is None else {"s1-bore-1": {"leave_side_mm": asked}}
            ops = made(box_part(holes=[hole(d=8, fit="H7")]), machine=CENTRE, tools=[*magazine(), reamer], overrides=change)[0]
            bore = step_of(ops, "bore")
            self.assertAlmostEqual(2 * bore.leave_side_mm, most)
            self.assertNotIn("leave_side_mm", bore.editable)
            self.assertEqual("leave_not_used" in codes(bore.notices), asked is not None)

    def test_the_last_pass_of_a_fit_never_goes_out_of_its_limits(self):
        f = box_part(holes=[hole(d=8, fit="H7")])
        edge = step_of(made(f)[0], "bore-fit").editable["leave_side_mm"]
        for v in (edge["min"], edge["max"]):
            o = step_of(made(f, overrides={"s1-bore-fit-1": {"leave_side_mm": v}})[0], "bore-fit")
            size = o.holes[0]["d_mm"] - 2 * o.leave_side_mm      # 0.001 to spare: the moves are rounded
            self.assertTrue(8.001 <= size <= 8.014, size)
        with self.assertRaises(PeticionMala):
            made(f, overrides={"s1-bore-fit-1": {"leave_side_mm": 0.5}})
        wide = made(f, overrides={"s1-bore-1": {"leave_side_mm": 0.2}})[0]
        self.assertAlmostEqual(step_of(wide, "bore-fit").ae_mm, 0.2)

    def test_one_for_a_step_that_is_gone_is_said(self):
        self.assertIn("change_not_used", codes(made(box_part(), overrides={"s7-rough-9": {"rpm": 12000}})[2]))

    def test_quick_and_good_are_two_plans(self):
        f = box_part(holes=[hole()], floors={UP: [5]})
        quick, good = (made(f, mode=m)[0] for m in ("fast", "final"))
        self.assertIn("floor_finish", kinds(good))
        self.assertNotIn("floor_finish", kinds(quick))
        self.assertGreater(len([q for o in good for q in o.quality]), len([q for o in quick for q in o.quality]))


class Catalogue(unittest.TestCase):
    def test_every_part_has_a_plan_in_every_way_of_holding_it(self):
        """Or says which tool is missing. And no hole is forgotten: it is made, or the plan says why not."""
        for part in (p["id"] for p in PARTS):
            f, _ = catalogue(part)
            for held in ("vise", "tabs", "clamps", "vacuum", "fixture_plate"):
                with self.subTest(part=part, held=held):
                    try:
                        ops, tools, notices, places = made(f, held=held)
                    except Fallo as e:
                        self.assertIn(e.codigo, ("no_tool", "too_big"))
                        continue
                    self.assertEqual(len({o.id for o in ops}), len(ops))
                    self.assertTrue({o.setup for o in ops} <= {s.id for s in places})
                    for o in ops:
                        self.assertGreaterEqual(o.z_top, o.z_bottom)
                        self.assertNotIn("{", said([o.title, o.goal, o.why_here, *o.change_steps]))

    def test_what_is_proposed_is_among_what_is_published_or_the_machine_is_the_reason(self):
        """Every part in every material, each time in three of the machines of reference; `test_cutting` tries every tool in all of them."""
        machines = [Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]]
        tried = 0
        for i, (part, material) in enumerate(itertools.product((p["id"] for p in PARTS), cutting.data()["materials"])):
            f, _ = catalogue(part)
            for machine in (machines[(i + j) % len(machines)] for j in (0, 3, 5)):
                try:
                    ops = made(f, material, machine, mode="fast" if i % 2 else "final")[0]
                except Fallo as e:
                    self.assertIn(e.codigo, ("no_tool", "too_big"))
                    continue
                for o in (o for o in ops if not o.manual):
                    tried += 1
                    self.assertEqual(outside(o.__dict__), [], (part, material, machine.kind, o.id, o.tool))
        self.assertGreater(tried, 1000)

    def test_nothing_is_asked_for_that_the_simulation_would_refuse(self):
        """Every part and material in four machines: how low each tool gets, its shank, its holder, and the travel in Z."""
        machines = {m["id"]: Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]}
        tried = 0
        for part, name in itertools.product((p["id"] for p in PARTS), ("tormach-1100mx", "sherline-5410", "generic-3018",
                                                                       "longmill-mk2-30x30")):
            f, _ = catalogue(part)
            for material in cutting.data()["materials"]:
                try:
                    ops, tools, _, places = made(f, material, machines[name])
                except Fallo as e:
                    self.assertIn(e.codigo, ("no_tool", "too_big"))
                    continue
                tried += len(ops)
                self.assertEqual(refused(f, ops, tools, places, machines[name]), [], (part, name, material))
        self.assertGreater(tried, 2000)

    def test_no_step_asks_for_more_than_the_motor_gives_without_saying_so(self):
        """Every part, in every metal, in every machine of reference: milling, drilling, spotting."""
        machines = {m["id"]: Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]}
        tried = 0
        for part, material in itertools.product((p["id"] for p in PARTS), ("al6061", "al7075", "brass", "steel")):
            f, _ = catalogue(part)
            for name, machine in machines.items():
                try:
                    ops = made(f, material, machine)[0]
                except Fallo as e:
                    self.assertIn(e.codigo, ("no_tool", "too_big"))
                    continue
                for o in (o for o in ops if o.power_w is not None):
                    tried += 1
                    told = {n.level for n in o.notices if n.code == "over_power"}
                    always, most, _ = cutting.gives(machine, o.rpm)
                    if o.power_w > most + 0.1:
                        self.assertEqual(told, {"error"}, (part, material, name, o.id, o.power_w))
                    elif o.power_w > always + 0.1:
                        self.assertEqual(told, {"warning"}, (part, material, name, o.id, o.power_w))
        self.assertGreater(tried, 1000)

    def test_a_drill_the_motor_cannot_drive_gives_way_to_a_mill_that_goes_round(self):
        """And if no mill gets there, the way out left to the person: files with the feed lowered by hand, told that it is under what is
        published."""
        machine = next(Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]
                       if m["id"] == "sherline-5410")

        def plan(tools, **more) -> dict:
            with tempfile.TemporaryDirectory() as folder:
                return pipeline.run(Request(PartRef("library", id="hip_plate"), "al6061", machine, tools, **more), Path(folder))[0]

        def stuck(p) -> list:
            return [o for o in p["operations"] if any(n["code"] == "over_power" and n["level"] == "error" for n in o["notices"])]
        by_mill = plan(magazine())
        self.assertEqual(stuck(by_mill), [])
        self.assertTrue(by_mill["gcode"]["files"])
        self.assertTrue(any("power to drive the drill" in o["why_here"]["en"] for o in by_mill["operations"] if o["kind"] == "bore"))
        thick = magazine("flat-3-2f", "flat-2-2f", "flat-1-2f")
        before = plan(thick)
        self.assertEqual({(o["kind"], o["tool"]) for o in stuck(before)}, {("drill", "drill-4-5")})
        for o in stuck(before):                                                   # the thinnest there is, of 6 mm, wants a hole of 6.6
            self.assertIn("6.6 mm wide", next(n["text"]["en"] for n in o["notices"] if n["code"] == "mill_instead"))
        self.assertEqual(before["gcode"]["files"], [])
        after = plan(thick, overrides={o["id"]: {"feed_mm_min": 80} for o in stuck(before)})
        self.assertTrue(after["gcode"]["files"])
        for o in (o for o in after["operations"] if o["id"] in {x["id"] for x in stuck(before)}):
            self.assertIn("dangerous_value", {n["code"] for n in o["notices"]})
            self.assertNotIn("mill_instead", {n["code"] for n in o["notices"]})
        self.assertEqual(stuck(after), [])
        self.assertIn("by_hand_values", {x["id"] for x in after["safety"]})

    def test_a_drill_the_motor_cannot_drive_in_a_deep_hole_says_which_mill_would_do(self):
        """No mill in the magazine gets 20 mm down a Ø4.5 hole: the one it asks for, put in the magazine, makes it."""
        machine = next(Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]
                       if m["id"] == "sherline-5410")
        f = box_part((60, 40, 20), [hole(at=(20, 20, 20), d=4.5, depth=20, through=True, bottom="open")])
        ops = made(f, machine=machine)[0]
        drill = next(o for o in ops if o.kind == "drill")
        planner.name_mills(ops)
        told = next(n for n in drill.notices if n.code == "over_power").text.en
        asked = re.search(r"end mill of ([\d.]+) mm with ([\d.]+) mm of cutting length that can stick out (\d+)", told)
        d, long, out = map(float, asked.groups())
        mill = dataclasses.replace(next(t for t in magazine() if t.d_mm == d and t.kind == "flat"), id="long", number=90,
                                   flute_length_mm=long, stickout_mm=out)
        ops = made(f, machine=machine, tools=[*magazine(), mill])[0]
        self.assertEqual([o.tool for o in ops if o.kind in ("drill", "bore")], ["long"])

    def test_the_mill_to_add_is_named_where_it_is_read_only_if_with_it_there_are_files(self):
        """The plate of 10 mm with four holes of 4.5 that a hand router cannot drill: with the mill that the reason of the block names, the
        plan has its files. Where not even with it, what is said is what was said."""
        machine = next(Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]
                       if m["id"] == "longmill-mk2-30x30")
        shape = seen(block(*(cq.Workplane(origin=(x, 0, -1)).circle(2.25).extrude(20) for x in (-20, 20)), z=10))[1]
        before = whole(shape, machine=machine)
        self.assertEqual(before["gcode"]["files"], [])
        said_ = before["gcode"]["blocked"][0]
        self.assertIn("end mill of 3 mm with 10.5 mm of cutting length that can stick out 12 mm", said_["en"])
        self.assertIn("fresa plana de 3 mm con 10,5 mm de corte útil que pueda salir 12 mm", said_["es"])
        mill = dataclasses.replace(next(t for t in magazine() if t.id == "flat-3-2f"), id="long", number=90, flute_length_mm=10.5,
                                   stickout_mm=12)
        after = whole(shape, tools=[*magazine(), mill], machine=machine)
        self.assertTrue(after["gcode"]["files"])
        self.assertIn(("bore", "long"), {(o["kind"], o["tool"]) for o in after["operations"]})

    def test_a_mill_is_not_named_if_it_stalls_too_or_if_something_else_stops_the_plan(self):
        f = box_part((60, 40, 20), [hole(at=(20, 20, 20), d=4.5, depth=20, through=True, bottom="open")])
        for watts, more, named in ((300, [], True), (60, [], True), (1, [], False),              # with 60, its dimple stalls as well
                                   (300, [cutting.notice("other", "error", "No.", "No.")], False)):
            ops = made(f, machine=dataclasses.replace(ROUTER, spindle_w=watts))[0]
            next(o for o in ops if o.kind == "rough").notices += more
            planner.name_mills(ops)
            told = next(n.text.en for o in ops if o.kind == "drill" for n in o.notices if n.code == "over_power")
            self.assertEqual("that can stick out" in told, named, told)
            self.assertEqual(cutting.ANY_MILL.en in told, not named, told)

    def test_a_wall_thinner_than_what_is_advised_is_said(self):
        for wall, told in ((0.5, True), (0.8, False)):
            cut = [cq.Workplane().box(18, 20, 8, centered=(True, True, False)).translate((s * (9 + wall / 2), 0, 2)) for s in (-1, 1)]
            _, _, notices, _ = planned(*seen(block(*cut, x=40, y=30, z=10)))
            self.assertEqual("thin_wall" in codes(notices), told, wall)
        thin = seen(cq.Workplane().box(40, 30, 0.5, centered=False))
        self.assertNotIn("thin_wall", codes(planned(*thin, held="tabs")[2]))                      # the sheet itself, on its board

    def test_a_block_that_takes_days_to_cut_is_said(self):
        f, _ = seen(block(x=40, y=30, z=10))
        long = [n for n in made(f, stock=Stock(auto=False, size_mm=(200, 200, 60)))[2] if n.code == "long_job"]
        self.assertEqual(len(long), 1)
        self.assertNotIn("long_job", codes(made(f)[2]))

    def test_the_servo_bracket_changes_tools_as_little_as_it_can(self):
        f, _ = catalogue("servo_bracket")
        ops = made(f)[0]
        self.assertEqual(sum(o.change != "none" for o in ops), 6)                                # mill, spot, drill; mill; spot, drill
        self.assertEqual([o.id for o in ops if o.manual], ["s3-tap-1"])

    def test_the_machines_and_tools_of_reference_are_what_the_program_reads(self):
        machines = json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]
        f = box_part(holes=[hole(thread="M3")])
        for m in machines:
            with self.subTest(machine=m["id"]):
                self.assertTrue(m["source"] is None or m["source"].startswith("https://"))
                if m["source"] is None:
                    self.assertTrue(m["assumed"])
                machine = Machine(**m["machine"])
                ops = made(f, machine=machine)[0]
                self.assertTrue(all(machine.rpm_min <= o.rpm <= machine.rpm_max for o in ops if not o.manual))
        self.assertEqual(len({t.number for t in magazine()}), len(magazine()))


if __name__ == "__main__":
    unittest.main()
