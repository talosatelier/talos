"""The whole way, with parts of the library and without anything replaced: what the person would get. The first one is what was
asked for: the servo bracket in 6061, for a grbl machine without a tool changer."""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from talos_trabajadores.machining import __main__ as program, features, part, pipeline, planner, post, setups, simulate, toolpath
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


def free_form(solid):
    """The same solid with every face a free-form surface, as some CAD programs export it."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    return BRepBuilderAPI_NurbsConvert(solid, True).Shape()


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

    def test_it_says_which_rules_it_was_made_by(self):
        """The app compares it with the number of `options`, and gives no files if it is another one."""
        now = program.what_can_be_done()
        self.assertEqual((self.plan["version"], self.plan["rules"]), (now["version"], now["rules"]))
        self.assertIs(type(self.plan["rules"]), int)
        self.assertGreaterEqual(self.plan["rules"], 1)
        with mock.patch.object(post, "RULES", 7):
            self.assertEqual(program.what_can_be_done()["rules"], 7)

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


class RoundFloor(unittest.TestCase):
    """A bowl: a normal part, that had no files."""
    def test_a_bowl_with_a_hole_gets_its_files_and_comes_out_whole(self):
        import cadquery as cq
        with tempfile.TemporaryDirectory() as folder:
            at = Path(folder) / "machining/imported/bowl.step"
            at.parent.mkdir(parents=True)
            bowl = cq.Workplane().box(50, 40, 12).cut(cq.Workplane(origin=(0, 0, 11)).sphere(8)).faces("<Z").workplane().hole(4.5)
            cq.exporters.export(bowl, str(at))
            machine = next(m["machine"] for m in json.loads((HERE / "machines.json").read_text(encoding="utf-8"))["machines"]
                           if m["id"] == "altmill-4x4")
            plan, _ = pipeline.run(Request(PartRef("imported", id="bowl.step"), "al6061", Machine(**machine), magazine()), Path(folder))
        self.assertEqual(problems(plan), [])
        self.assertTrue(plan["gcode"]["files"])
        self.assertLess(plan["simulation"]["gouge_max_mm"], 0.02)
        self.assertLess(plan["simulation"]["leftover_max_mm"], 0.1)


class AnotherPart(unittest.TestCase):
    """The mesh is what the moves and the simulation are made from: if it is not the part, both agree and both are wrong."""
    def test_a_mesh_that_is_not_the_part_leaves_no_file(self):
        real = part.manifold
        stud = simulate.Manifold.cube((4, 4, 2.5)).translate((-2, 8, 5))
        for name, wrong in (("larger", lambda m: m.scale((1.01, 1.01, 1.0))), ("aside", lambda m: m.translate((0.1, 0, 0))),
                            ("with something more inside its box", lambda m: m + stud), ("with a hole less", lambda m: m.hull())):
            with self.subTest(name), mock.patch.object(part, "manifold", lambda shape, wrong=wrong: wrong(real(shape))):
                solid = part.load(PartRef("library", id="bearing_608"), Path(".")).shape
                found = features.find(solid)
                said = pipeline._another(part.manifold(solid), solid, found)
                self.assertEqual([(c.code, c.level) for c in said], [("mesh_differs", "error")])
        with mock.patch.object(part, "manifold", lambda shape: real(shape).scale((1.01, 1.01, 1.0))):
            plan, files = ask("bearing_608")
        self.assertIn("mesh_differs", [x[0] for x in problems(plan)])
        self.assertTrue(plan["gcode"]["blocked"])
        self.assertEqual((plan["gcode"]["files"], [f for f in files if f.startswith("gcode/")]), ([], []))

    def test_the_chords_of_what_is_curved_are_not_another_part(self):
        import cadquery as cq
        plate = cq.Workplane().box(50, 50, 16)
        for name, shape in (("ball", cq.Workplane().sphere(8)), ("pin", cq.Workplane().circle(1).extrude(6)),
                            ("bowl", plate.cut(cq.Workplane(origin=(0, 0, 12)).sphere(14))),
                            ("torus", cq.Workplane("XZ").center(20, 0).circle(4).revolve(360, (-20, 0, 0), (-20, 1, 0))),
                            ("round edges", plate.edges().fillet(2)),
                            ("many holes", cq.Workplane().box(60, 60, 2).faces(">Z").workplane().rarray(4, 4, 14, 14).hole(2))):
            with self.subTest(name):
                solid = shape.val().wrapped
                self.assertEqual(pipeline._another(part.manifold(solid), solid, features.find(solid)), [])

    def test_a_round_part_exported_with_free_form_faces_is_the_same_part(self):
        """OCCT gets its volume wrong by 0.9 %: the mesh was right, and the plan was left without files. Asking it for a precision made it worse
        with a spline outline, by 8.5 % (D-387)."""
        import cadquery as cq
        turns = [2 * math.pi * i / 16 for i in range(16)]
        lobes = [(30 * math.cos(t) * (1 + 0.15 * math.cos(3 * t)), 20 * math.sin(t) * (1 + 0.15 * math.cos(3 * t))) for t in turns]
        for name, shape in (("roller", cq.Workplane().circle(12).extrude(20)), ("pin", cq.Workplane().circle(4).extrude(10)),
                            ("disc", cq.Workplane().circle(30).extrude(10)), ("ball", cq.Workplane().sphere(8)),
                            ("spline outline", cq.Workplane().spline(lobes, periodic=True).close().extrude(8))):
            with self.subTest(name):
                solid = free_form(shape.val().wrapped)
                found, mesh = features.find(solid), part.manifold(solid)
                self.assertEqual(pipeline._another(mesh, solid, found), [])
                said = pipeline._another(mesh - simulate.Manifold.cube((3, 3, 3), True), solid, found)
                self.assertEqual([c.code for c in said], ["mesh_differs"])


class ByHand(unittest.TestCase):
    def test_a_step_that_is_left_with_nothing_to_cut_says_the_value(self):
        """It is out of the plan, and the warning about its value with it."""
        real = toolpath.generate
        for by_hand, level in (({"ae_mm": 2.1, "rpm": 14000}, "warning"), ({"rpm": 14000}, "info")):
            with mock.patch.object(toolpath, "generate", lambda op, *a, **k: Toolpath(op.id, [], [], [Notice(
                    "nothing_to_cut", "info", Text("x", "x"))]) if op.id == "s1-floor_finish-1" else real(op, *a, **k)):
                plan, _ = ask("bearing_608", overrides={"s1-floor_finish-1": by_hand})
            self.assertNotIn("s1-floor_finish-1", [o["id"] for o in plan["operations"]])
            said = [c for c in plan["simulation"]["checks"] if c["code"] == "nothing_to_cut"]
            self.assertEqual([c["level"] for c in said], [level])
            if level == "warning":
                self.assertIn("(Width of cut 2.1)", said[0]["text"]["en"])
                self.assertIn("(Ancho de pasada 2,1)", said[0]["text"]["es"])
        self.assertTrue(plan["gcode"]["files"])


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

        def choosing(*x, material=None, **more):
            told["choose"] = material
            return choose(*x, material=material, **more)

        def judging(*x, material=None):
            told["notices"] = material
            return notices(*x, material=material)
        with mock.patch.object(setups, "choose", choosing), mock.patch.object(setups, "notices", judging):
            ask("bearing_608", material="pom")
        self.assertEqual(told, {"choose": "pom", "notices": "pom"})

    def test_what_the_simulation_is_told(self):
        """All the holes of the part, and which ones the plan already says that it does not make; and how much each mill takes off in a slot."""
        said = Notice("no_tool_for_hole", "warning", Text("Not made: h2 (Ø3).", "Sin hacer: h2 (Ø3)."))
        with mock.patch.object(simulate.Simulator, "holes", autospec=True, return_value=[]) as looked, \
                mock.patch.object(setups, "notices", return_value=[said]):
            plan, _ = ask("motor_mount")
        sim, every, told = looked.call_args.args
        self.assertEqual([h.id for h in every], [h["id"] for h in plan["features"]["holes"]])
        self.assertGreater(len(every), 2)
        self.assertEqual(told, {"h2"})
        rough = next(o for o in plan["operations"] if o["kind"] == "rough")
        d = next(t["d_mm"] for t in plan["tools"] if t["id"] == rough["tool"])
        self.assertAlmostEqual(sim.slots[rough["tool"]], d * rough["ap_mm"])

    def test_a_jaw_in_the_way_of_what_is_done_at_the_end_is_not_told(self):
        """Another setup got there. With something left over, or if it is an error, it is."""
        real, of_the_part = toolpath.generate, simulate.Simulator.leftover
        for level, over, stays in (("warning", 0.0, False), ("warning", 0.5, True), ("error", 0.0, True)):
            def generate(*x, level=level):
                path = real(*x)
                path.notices.append(Notice("clamp_in_the_way", level, Text("A jaw.", "Una mordaza.")))
                return path

            def leftover(sim, over=over):
                out = of_the_part(sim)
                sim.leftover_max_mm = max(sim.leftover_max_mm, over)
                return out
            with self.subTest(level, over=over), mock.patch.object(toolpath, "generate", generate), \
                    mock.patch.object(simulate.Simulator, "leftover", leftover):
                plan, _ = ask("bearing_608")
                self.assertEqual("clamp_in_the_way" in {c["code"] for c in plan["simulation"]["checks"]}, stays)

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
