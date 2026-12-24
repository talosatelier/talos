"""The whole way, with parts of the library and without anything replaced: what the person would get. The first one is what was
asked for: the servo bracket in 6061, for a grbl machine without a tool changer."""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from talos_trabajadores.machining import part, pipeline, planner, post, setups, simulate
from talos_trabajadores.machining.model import Machine, Move, Notice, PartRef, Request, Stock, Text, Tool, Toolpath

HERE = Path(__file__).resolve().parents[2] / "talos_trabajadores/machining/data"


def magazine() -> list:
    return [Tool(**{k: v for k, v in t.items() if k in Tool.__dataclass_fields__})
            for t in json.loads((HERE / "tools.json").read_text(encoding="utf-8"))["tools"]]


def grbl(**more) -> Machine:
    return Machine(**{**dict(controller="grbl", kind="router", travel_mm=(400.0, 400.0, 80.0), rpm_min=8000, rpm_max=24000,
                             feed_max_mm_min=3000, plunge_max_mm_min=800, rapid_mm_min=3000, spindle_w=700, rigidity="low"), **more})


def ask(ident: str, **more) -> tuple:
    with tempfile.TemporaryDirectory() as folder:
        request = Request(**{**dict(part=PartRef("library", id=ident), material="al6061", machine=grbl(), tools=magazine()), **more})
        return pipeline.run(request, Path(folder))


def problems(plan: dict) -> list:
    return [(c["code"], c["op"], c["text"]["en"]) for c in plan["simulation"]["checks"] if c["level"] == "error"]


class Pieces(unittest.TestCase):
    def test_the_rows_of_a_path_begin_where_it_begins_and_arcs_come_in_chords(self):
        path = Toolpath("x", [Move("rapid", 0, 0, 5), Move("feed", 0, 0, -1, 100), Move("ccw", 0, 0, -1, 100, 10, 0)])
        rows = np.frombuffer(pipeline.moves(path), "<f4").reshape(-1, 4)
        self.assertEqual(rows[0].tolist(), [0, 0, 0, 5])
        self.assertEqual(rows[1].tolist(), [1, 0, 0, -1])
        self.assertTrue((rows[2:, 0] == 1).all())
        r = np.hypot(rows[2:, 1] - 10, rows[2:, 2])
        self.assertLess(np.abs(r - 10).max(), 1e-4)
        middle = (rows[2:-1, 1:3] + rows[3:, 1:3]) / 2
        self.assertLess(10 - np.hypot(middle[:, 0] - 10, middle[:, 1]).min(), 0.0101)

    def test_the_stl_is_the_solid(self):
        solid = part.manifold(part.load(PartRef("library", id="bearing_608"), Path(".")).shape)
        data = pipeline.stl(solid)
        n = int(np.frombuffer(data[80:84], "<u4")[0])
        self.assertEqual(len(data), 84 + 50 * n)
        rows = np.frombuffer(data[84:], np.dtype([("v", "<f4", (4, 3)), ("a", "<u2")]))["v"][:, 1:].astype(float)
        volume = np.einsum("ij,ij->i", rows[:, 0], np.cross(rows[:, 1], rows[:, 2])).sum() / 6
        self.assertAlmostEqual(volume / solid.volume(), 1, places=5)


class ServoBracket(unittest.TestCase):
    """§11 of what was asked: complete, with manual tool changes, a file per tool and a clean simulation."""
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.files = ask("servo_bracket")

    def test_nothing_wrong_and_nothing_left_over(self):
        self.assertEqual(problems(self.plan), [])
        self.assertTrue(self.plan["simulation"]["ok"])
        self.assertLess(self.plan["simulation"]["gouge_max_mm"], 0.02)
        self.assertLess(self.plan["simulation"]["leftover_max_mm"], 0.2)

    def test_one_file_per_tool_and_none_changes_it_inside(self):
        runs = [f for f in self.plan["gcode"]["files"] if f["kind"] == "run"]
        self.assertEqual((self.plan["gcode"]["mode"], self.plan["gcode"]["blocked"]), ("split", []))
        by_id = {o["id"]: o for o in self.plan["operations"]}
        for f in runs:
            self.assertEqual({by_id[o]["tool"] for o in f["operations"]}, {f["tool"]})
            text = self.files[f["file"]].decode("ascii")
            self.assertNotRegex(text, r"(?i)M0*6|G53|G28|\bM0\b")
            self.assertEqual(post.lint(text, "grbl", grbl()), [])
        self.assertGreater(len({f["tool"] for f in runs}), 2)

    def test_after_each_change_it_says_where_to_touch_and_that_is_where_the_material_is(self):
        changes = [o for o in self.plan["operations"] if o["change"] == "manual" and not o["manual"]]
        self.assertTrue(changes)
        for o in changes:
            self.assertTrue(o["change_steps"])
            self.assertIsNotNone(o["touch"], o["id"])
        faced = {}
        for o in self.plan["operations"]:
            if o["touch"] and faced.get(o["setup"]):
                self.assertLessEqual(o["touch"]["z_mm"], faced[o["setup"]] + 0.011, o["id"])
            if o["kind"] == "face":
                faced[o["setup"]] = o["z_bottom"]

    def test_every_step_is_complete(self):
        for o in self.plan["operations"]:
            for k in ("title", "goal", "why_here"):
                self.assertTrue(o[k]["en"] and o[k]["es"], (o["id"], k))
            if not o["manual"]:
                self.assertTrue(o["rpm"] and o["feed_mm_min"] and o["formulas"] and o["sources"] and o["path"] and o["files"], o["id"])
                tool = next(t for t in self.plan["tools"] if t["id"] == o["tool"])
                self.assertAlmostEqual(o["vc_m_min"], math.pi * tool["d_mm"] * o["rpm"] / 1000, delta=0.02 * o["vc_m_min"] + 0.1)

    def test_what_is_in_the_folder_is_what_the_plan_names(self):
        named = {"part.stl", "tools.csv", *(r["file"] for r in self.plan["simulation"]["results"]),
                 *(o["path"] for o in self.plan["operations"] if o["path"]), *(f["file"] for f in self.plan["gcode"]["files"])}
        self.assertEqual(named, set(self.files))

    def test_it_is_as_the_contract_says(self):
        import jsonschema
        schema = json.loads((Path(__file__).resolve().parents[3] / "contracts/machining/plan.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate({**self.plan, "id": "x", "made_at": "2026-12-23T00:00:00Z"}, schema)


class AtTheMachine(unittest.TestCase):
    """What the person is told to do before each file has to be true of the files there really are."""
    @classmethod
    def setUpClass(cls):
        import cadquery as cq
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.project = Path(cls.folder.name)
        (cls.project / "machining/imported").mkdir(parents=True)
        plate = cq.Workplane().box(30, 24, 8).faces(">Z").workplane().hole(6)
        cq.exporters.export(plate, str(cls.project / "machining/imported/plate.step"))

    def ask(self, **more) -> tuple:
        request = Request(**{**dict(part=PartRef("imported", id="plate.step"), material="brass", machine=grbl(), tools=magazine()), **more})
        return pipeline.run(request, self.project)

    def test_a_step_with_nothing_to_cut_does_not_take_the_tool_change_with_it(self):
        plan, files = self.ask(stock=Stock(allowance_side_mm=0, allowance_top_mm=0))
        operations = plan["operations"]
        self.assertEqual([o["n"] for o in operations], list(range(1, len(operations) + 1)))
        self.assertEqual([o["id"] for o in operations if not o["path"] and not o["manual"]], [])
        before = None
        for o in operations:
            if before is None or (before["setup"], before["tool"]) != (o["setup"], o["tool"]):
                self.assertIsNotNone(o["touch"], o["id"])
            if before is None or before["tool"] != o["tool"]:
                self.assertEqual((o["change"], bool(o["change_steps"])), ("manual", True), o["id"])
            before = o
        first = next(f["file"] for f in plan["gcode"]["files"] if f["kind"] == "run")
        self.assertNotIn("Z stays as it is", files[first].decode("ascii"))

    def test_with_the_change_inside_the_file_nobody_is_sent_to_touch_off_each_tool(self):
        plan, _ = self.ask(machine=grbl(controller="linuxcnc"), tool_change="m6")
        self.assertEqual(plan["gcode"]["mode"], "m6")
        for o in plan["operations"]:
            self.assertIsNone(o["touch"], o["id"])
            for step in o["change_steps"]:
                self.assertNotRegex(step["en"], r"(?i)load the file|paper|gauge block")

    def test_after_the_flip_z_goes_with_what_the_block_measures(self):
        plan, _ = self.ask()
        flipped = [o for o in plan["operations"] if o["setup"] == plan["setups"][-1]["id"] and o["touch"]]
        self.assertGreater(len(plan["setups"]), 1)
        self.assertEqual(flipped[0]["touch"]["measure_mm"], plan["setups"][-1]["stock_mm"][2])
        self.assertNotIn("measure_mm", plan["operations"][0]["touch"])

    def test_another_part_by_the_same_name_is_not_planned_with_the_notes_of_the_first(self):
        seen = pipeline.inspect(PartRef("imported", id="plate.step"), self.project)[0]["sha256"]
        with self.assertRaises(part.Fallo) as e:
            self.ask(part=PartRef("imported", id="plate.step", sha256="0" * 64))
        self.assertEqual(e.exception.codigo, "part_changed")
        self.assertRegex(seen, "^[0-9a-f]{64}$")
        self.assertTrue(self.ask(part=PartRef("imported", id="plate.step", sha256=seen))[0]["operations"])


class Blocked(unittest.TestCase):
    def test_with_an_error_there_is_no_file_for_the_machine(self):
        real = simulate.Simulator.run

        def hits(self, op, path):
            from talos_trabajadores.machining.model import Check
            return [*real(self, op, path), Check("gouge", "error", Text("x", "x"), op.id, op.setup)]
        simulate.Simulator.run = hits
        try:
            plan, files = ask("bearing_608")
        finally:
            simulate.Simulator.run = real
        self.assertFalse(plan["simulation"]["ok"])
        self.assertTrue(plan["gcode"]["blocked"])
        self.assertEqual((plan["gcode"]["files"], [f for f in files if f.startswith("gcode/")]), ([], []))
        self.assertTrue(all(not o["files"] for o in plan["operations"]))

    def test_how_it_is_held_is_decided_and_judged_for_the_material_that_was_asked_for(self):
        told = {}
        choose, notices = setups.choose, setups.notices

        def choosing(*x, material=None):
            told["choose"] = material
            return choose(*x, material=material)

        def judging(*x, material=None):
            told["notices"] = material
            return notices(*x, material=material)
        with mock.patch.object(setups, "choose", choosing), mock.patch.object(setups, "notices", judging):
            ask("bearing_608", material="pom")
        self.assertEqual(told, {"choose": "pom", "notices": "pom"})

    def test_a_plan_that_warns_of_a_danger_has_no_files_even_if_the_simulation_is_clean(self):
        real = planner.plan

        def of_the_plan(operations, notices):
            notices.append(Notice("thin_grip", "error", Text("Held by a thin wall.", "Sujeta por una pared fina.")))

        def of_a_step(operations, notices):
            operations[1].notices.append(Notice("over_power", "error", Text("The spindle cannot.", "El husillo no puede.")))
        for put, said in ((of_the_plan, "Held by a thin wall."), (of_a_step, "Step 2: The spindle cannot.")):
            with self.subTest(said):
                def warned(*x):
                    operations, tools, notices = real(*x)
                    put(operations, notices)
                    return operations, tools, notices
                with mock.patch.object(planner, "plan", warned):
                    plan, files = ask("bearing_608")
                self.assertTrue(plan["simulation"]["ok"])
                self.assertEqual([x["en"] for x in plan["gcode"]["blocked"]], [said])
                self.assertEqual((plan["gcode"]["files"], [f for f in files if f.startswith("gcode/")]), ([], []))
                self.assertTrue(all(not o["files"] for o in plan["operations"]))


if __name__ == "__main__":
    unittest.main()
