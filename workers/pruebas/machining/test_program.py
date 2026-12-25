"""The program as the app runs it: what it answers, and that a request that is wrong is not carried out."""
import contextlib
import copy
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from talos_trabajadores.comun import demostracion as D
from talos_trabajadores import machining
from talos_trabajadores.machining import __main__ as P, freecad, memory, model as M, post

from .test_sheet import plan as whole_plan

HERE = Path(__file__).resolve().parents[2]
CONTRACTS = HERE.parent / "contracts" / "machining"
ASK = {"do": "plan", "part": {"source": "library", "id": "servo_bracket", "params": {"thickness": 4}}, "material": "al6061",
       "machine": {"controller": "grbl", "travel_mm": [300, 300, 80], "coolant": ["air"]},
       "tools": [{"id": "flat-6", "number": 1, "kind": "flat", "d_mm": 6},
                 {"id": "tap-m3", "number": 2, "kind": "tap", "d_mm": 3, "thread": "M3"}],
       "stock": {"auto": False, "size_mm": [50, 40, 20]}, "annotations": {"h1": {"thread": "M3"}, "h2": {"plain": True}},
       "overrides": {"s1-face-1": {"rpm": 12000}}, "cost": {"machine_eur_h": 30, "tool_eur": {"flat-6": 12.5}}}

LITTLE = """
import sys
from talos_trabajadores.machining import __main__, memory
memory.limit = lambda: memory.used() + (30 << 20)
sys.exit(__main__.main())
"""


def but(path: str, value) -> dict:
    x = copy.deepcopy(ASK)
    *inside, last = path.split(".")
    at = x
    for k in inside:
        at = at[int(k)] if isinstance(at, list) else at.setdefault(k, {})
    if value is KeyError:
        del at[last]
    else:
        at[last] = value
    return x


class Asked(unittest.TestCase):
    def wrong(self, x) -> str:
        with self.assertRaises(D.PeticionMala) as e:
            P.request(x if isinstance(x, str) else json.dumps(x))
        self.assertEqual(e.exception.codigo, "bad_request")
        self.assertTrue(e.exception.text.en and e.exception.text.es and e.exception.texto == e.exception.text.en)
        return e.exception.texto

    def test_a_good_one_is_read_whole(self):
        what, r = P.request(json.dumps(ASK))
        self.assertEqual((what, r.part.params, r.machine.coolant), ("plan", {"thickness": 4.0}, ["air"]))
        self.assertIsInstance(r.tools[0], M.Tool)
        self.assertEqual((r.stock.size_mm, r.machine.rpm_max, r.holding), ([50, 40, 20], M.Machine("grbl").rpm_max, "vise"))
        self.assertEqual(r.overrides, {"s1-face-1": {"rpm": 12000}})
        what, part = P.request('{"do": "inspect", "part": {"source": "assembly", "assembly": "leg", "id": "Fémur 2"}}')
        self.assertEqual((what, part.id), ("inspect", "Fémur 2"))

    def test_the_least_that_can_be_asked(self):
        self.assertEqual(P.request(json.dumps({k: ASK[k] for k in ("do", "part", "material", "machine", "tools")}))[1].stock.auto, True)

    def test_what_is_wrong_says_where(self):
        for path, value in {
                "extra": 1, "machine.extra": 1, "tools.0.extra": 1, "stock.extra": 1, "cost.extra": 1, "annotations.h1.extra": 1,
                "material": "wood", "material ": None, "part.id": "", "part.source": "web", "machine.controller": KeyError,
                "machine.travel_mm": [1, 2], "machine.travel_mm ": [0, 1, 1], "machine.rpm_max": "24000", "machine.rpm_max ": 0,
                "machine.rpm_max  ": True, "machine.rpm_min": 99999, "machine.spinup_s": 61, "machine.spinup_s ": 0, "machine.atc": 1,
                "machine.coolant": "air",
                "tools": [], "tools ": KeyError, "tools.0.d_mm": -1, "tools.0.d_mm ": 0, "tools.0.number": 1.5, "tools.0.number ": 2,
                "tools.1.id": "flat-6", "tools.0.id": "Flat 6", "tools.0.kind": "saw", "tools.1.thread": "M99",
                "annotations.h1.thread": "M3x9", "stock.size_mm": None, "stock.size_mm ": [1, 2, None], "holding": "tape",
                "tool_change": "m0", "mode": "", "overrides.s1-face-1.rpm": "a", "overrides.S1": {}, "cost.machine_eur_h": -1,
                "cost.tool_eur.flat-6": None, "part.params.thickness": [4], "machine.name": "a\nM3",
                "machine.name ": "half \ud800", "part.id ": "\udfff", "part.sha256": "abc", "part.sha256 ": "A" * 64,
                "tools.0.corner_radius_mm": 3.1}.items():
            with self.subTest(path, value=value):
                clean = path.strip()
                said = self.wrong(but(clean, value))
                self.assertIn(clean.split(".")[0], said)

    def test_a_tool_that_cannot_be(self):
        self.assertIn("tools[0].corner_radius_mm", self.wrong(but("tools.0.corner_radius_mm", 50)))
        long = but("tools.0.flute_length_mm", 30)
        P.request(json.dumps(long))                                 # how much sticks out is not known: nothing to say
        long["tools"][0]["stickout_mm"] = 4
        self.assertIn("tools[0].flute_length_mm", self.wrong(long))

    def test_the_part_that_was_looked_at(self):
        self.assertEqual(P.request(json.dumps(but("part.sha256", "a" * 64)))[1].part.sha256, "a" * 64)
        self.assertIsNone(P.request(json.dumps(but("part.sha256", None)))[1].part.sha256)

    def test_numbers_json_does_not_have(self):
        for bad in ("NaN", "Infinity", "-Infinity", "1e999", str(10 ** 400)):
            self.wrong(json.dumps(ASK).replace('"rpm": 12000', f'"rpm": {bad}'))

    def test_what_is_not_a_request(self):
        for x in ("", "{", "[]", "3", "null", "{}", '{"do": "erase"}', "[" * 100_000, '{"do": "inspect"}', '{"do": "inspect", "part": 3}',
                  '{"do": "inspect", "part": {"source": "library", "id": "x"}, "material": "pom"}'):
            with self.subTest(x[:40]):
                self.wrong(x)

    def test_a_part_from_outside_is_a_name_and_not_a_path(self):
        for ident in ("../x.step", "/etc/passwd", "a/b.step", ".hidden", "..", "a\\b.step"):
            self.wrong({"do": "inspect", "part": {"source": "imported", "id": ident}})
        P.request('{"do": "inspect", "part": {"source": "imported", "id": "My part.step"}}')
        self.wrong({"do": "inspect", "part": {"source": "assembly", "id": "femur"}})
        self.wrong({"do": "inspect", "part": {"source": "library", "id": "femur", "assembly": "leg"}})

    def test_it_knows_the_same_fields_as_the_contract(self):
        """Each property of the schema is asked with a value it cannot take: it has to be known and refused, not unknown."""
        schema = json.loads((CONTRACTS / "request.schema.json").read_text(encoding="utf-8"))
        defs, plan = schema["$defs"], next(x for x in schema["oneOf"] if "material" in x["properties"])
        for at, known in {"": plan["properties"], "part.": defs["part_ref"]["properties"], "machine.": defs["machine"]["properties"],
                          "tools.0.": defs["tool"]["properties"], "stock.": defs["stock"]["properties"]}.items():
            for k in known:
                if at + k != "do":
                    with self.subTest(at + k):
                        self.assertNotIn("does not exist", self.wrong(but(at + k, [None])))


class Answers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve()
        before = {s: signal.getsignal(s) for s in D.SENALES}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in before.items()])

    def run_it(self, *args, pipeline=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            if pipeline is None:
                code = P.main([str(a) for a in args])
            else:
                from talos_trabajadores.machining import store
                with mock.patch.object(P, "_pipeline", lambda: (pipeline, store)):
                    code = P.main([str(a) for a in args])
        return code, [json.loads(x) for x in out.getvalue().splitlines()]

    def ask(self, x, *more, **k):
        return self.run_it("make", "--project", self.project, "--request", json.dumps(x), *more, **k)

    def fake(self, run=None):
        def ok(request, project, say):
            say("reading")
            say("toolpaths", 1, 4)
            p = whole_plan()
            del p["id"], p["made_at"]
            return p, {"part.stl": b"", "tools.csv": b"id\n"}
        x = mock.Mock()
        x.run = run or ok
        x.inspect = lambda part, project: ({"format": "talos-machining-inspect/1", "name": part.id}, b"stl")
        return x

    def test_a_plan_is_left_in_the_project_and_said(self):
        code, said = self.ask(ASK, pipeline=self.fake())
        self.assertEqual((code, said), (0, [{"phase": "reading"}, {"phase": "toolpaths", "done": 1, "total": 4}, {"phase": "saving"},
                                            {"done": {"id": "servo_plate-al6061", "set_aside": None}}]))
        self.assertTrue((self.project / "machining/servo_plate-al6061/plan.json").is_file())

    def test_a_part_that_is_looked_at_leaves_nothing_in_the_project(self):
        with tempfile.TemporaryDirectory() as preview:
            code, said = self.ask({"do": "inspect", "part": ASK["part"]}, "--preview", preview, pipeline=self.fake())
            self.assertEqual((code, said[-1]), (0, {"done": {"id": "preview"}}))
            self.assertEqual(sorted(os.listdir(preview)), ["inspect.json", "part.stl"])
        self.assertEqual(os.listdir(self.project), [])
        self.assertEqual(self.ask({"do": "inspect", "part": ASK["part"]}, pipeline=self.fake())[0], 2, "without where to leave it")

    def test_failures_go_in_both_languages_with_their_code(self):
        def fails(e):
            def run(*_):
                raise e
            return self.fake(run)
        own = D.Fallo("no_tool", "There is no mill.")
        own.text = M.Text("There is no mill.", "No hay fresa.")
        for e, name, en in ((own, "no_tool", "There is no mill."),
                            (D.Fallo("no_space", "There is no room left on the disk."), "no_space", "The disk is full."),
                            (MemoryError(), "no_memory", "This part needs more memory than TALOS uses"),
                            (RuntimeError("x"), "internal", "Something has broken inside TALOS"),
                            (OSError(5, "x"), "internal", "Something has broken inside TALOS")):
            with self.subTest(name):
                got, said = self.ask(ASK, pipeline=fails(e))
                self.assertEqual((got, said[-1]["failure"]["code"]), (1, name))
                self.assertTrue(said[-1]["failure"]["texts"]["en"].startswith(en))
                self.assertEqual(said[-1]["failure"]["text"], said[-1]["failure"]["texts"]["en"])
                self.assertNotEqual(said[-1]["failure"]["texts"]["es"], said[-1]["failure"]["text"])
        self.assertFalse((self.project / "machining").exists())

    def test_a_failure_of_ours_says_what_can_be_done_and_not_to_look_where_there_is_nothing(self):
        """Nothing of what it prints can be seen from the app. And what it says of the project is true, also while it is being saved."""
        from talos_trabajadores.machining import store
        self.assertEqual(self.ask(ASK, pipeline=self.fake())[0], 0)
        sheet = self.project / "machining/servo_plate-al6061/sheet.es.html"
        sheet.write_text(sheet.read_text(encoding="utf-8") + "<!-- 11.98 measured -->", encoding="utf-8")
        tree = lambda: {p.relative_to(self.project): p.is_file() and p.read_bytes() for p in self.project.rglob("*")}
        before = tree()
        for what, broken in (("sheet.html", mock.patch.object(store.sheet, "html", side_effect=RuntimeError("x"))),
                             ("_sign", mock.patch.object(store, "_sign", side_effect=ValueError("x"))),
                             ("rename", mock.patch.object(store.os, "rename", side_effect=OSError(5, "x")))):
            with self.subTest(what), broken, mock.patch.object(D, "cambiar", return_value=False):
                code, said = self.ask(ASK, pipeline=self.fake())
                texts = said[-1]["failure"]["texts"]
                self.assertEqual((code, said[-1]["failure"]["code"]), (1, "internal"))
                for lang, log, kept in (("en", "log", "Your project is as it was"), ("es", "registro", "Tu proyecto está como estaba")):
                    self.assertNotRegex(texts[lang], rf"\b{log}\b")
                    self.assertIn(kept, texts[lang])
                    self.assertIn("github.com/talosatelier/talos/issues", texts[lang])
                self.assertEqual(tree(), before)

    def test_a_bad_request_is_code_2_and_loads_nothing(self):
        with mock.patch.object(P, "_pipeline", side_effect=AssertionError):
            for args in (("make", "--project", self.project, "--request", "{"), ("make",), (), ("erase",),
                         ("make", "--project", self.project / "no", "--request", json.dumps(ASK))):
                with self.subTest(args):
                    code, said = self.run_it(*args)
                    self.assertEqual((code, said[-1]["failure"]["code"]), (2, "bad_request"))

    def test_a_file_is_brought_in(self):
        source = self.project / "Mi pieza.dxf"
        source.write_text("0\nEOF\n")
        code, said = self.run_it("import", "--project", self.project, "--file", source)
        self.assertEqual((code, said[-1]), (0, {"done": {"id": "Mi_pieza.dxf"}}))
        self.assertEqual((self.project / "machining/imported/Mi_pieza.dxf").read_text(), "0\nEOF\n")
        self.assertEqual(self.run_it("import", "--project", self.project, "--file", self.project / "x.stl")[1][-1]["failure"]["code"],
                         "part_unreadable")

    def test_freecad_is_only_said_to_be_there_if_it_answers(self):
        exe = self.project / "freecadcmd"
        for script, version in (("echo 'FreeCAD 26.3.0 Revision: 1'", "26.3.0"), ("exit 1", None), ("echo nothing", None)):
            exe.write_text(f"#!/bin/sh\n{script}\n")
            exe.chmod(0o755)
            with mock.patch.dict(os.environ, {freecad.VARIABLE: str(exe)}):
                x = freecad.available()
            self.assertEqual((x["available"], x["version"]), (version is not None, version))
            self.assertEqual(x["why"] is None, version is not None)
        with mock.patch.dict(os.environ, {freecad.VARIABLE: str(self.project / "no")}):
            self.assertIn("freecad.org", freecad.available()["why"].es)


class Real(unittest.TestCase):
    """The program itself, in its process."""
    def run_it(self, *args, python=(), code=("-m", "talos_trabajadores.machining")):
        env = {x: v for x, v in os.environ.items() if not x.startswith("TALOS_")}
        return subprocess.Popen([sys.executable, *python, *code, *map(str, args)], cwd=HERE, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def test_what_can_be_done_is_one_short_line_and_loads_no_cad(self):
        out, err = self.run_it("options", python=("-X", "importtime")).communicate(timeout=60)
        self.assertNotRegex(err, r"\b(cadquery|OCP|ezdxf|manifold3d)\b")
        self.assertEqual(out.count("\n"), 1)
        self.assertLess(len(out), 200_000)
        x = json.loads(out)["machining"]
        self.assertEqual(set(x), {"version", "rules", "materials", "controllers", "machines", "tools", "tools_supposed", "threads", "library", "programs"})
        self.assertEqual((x["version"], x["rules"]), (machining.VERSION, post.RULES))
        self.assertEqual([m["id"] for m in x["materials"]], list(M.MATERIALS))
        self.assertEqual({c["id"]: c["atc"] for c in x["controllers"]},
                         {"linuxcnc": True, "grbl": False, "grblhal": False, "fluidnc": False})
        self.assertEqual(len(x["library"]), 14)
        self.assertTrue(x["machines"] and all(isinstance(m["source"], str) for m in x["machines"]))

    def test_what_is_supposed_goes_out_with_its_reason(self):
        """Of each machine and of the tools: which of their figures do not come from a maker, and why, in one line."""
        x = json.loads(self.run_it("options").communicate(timeout=60)[0])["machining"]
        of = {m["id"]: m for m in x["machines"]}
        for m in x["machines"]:
            with self.subTest(m["id"]):
                self.assertLessEqual(set(m["supposed"]), set(m["machine"]))
                self.assertLessEqual({"rigidity", "homing", "probe", "coolant", "spinup_s"}, set(m["supposed"]))
        for why in [*x["tools_supposed"].values(), *(w for m in x["machines"] for w in m["supposed"].values())]:
            self.assertEqual(set(why), {"en", "es"})
            self.assertTrue(all(0 < len(t) <= 150 and "\n" not in t for t in why.values()), why)
        self.assertIn("700 W", of["longmill-mk2-30x30"]["supposed"]["spindle_w"]["en"])
        self.assertNotIn("travel_mm", of["longmill-mk2-30x30"]["supposed"])
        # Without a data sheet, nothing of it is said to be known: only what makes it that machine.
        no_sheet = of["generic-3018"]
        known = set(no_sheet["machine"]) - set(no_sheet["supposed"])
        self.assertEqual((no_sheet["source"], known), ("", {"name", "controller", "kind", "atc", "rigid_tapping"}))
        self.assertTrue(all("typical" in w["en"] for w in no_sheet["supposed"].values()))
        self.assertEqual(set(x["tools_supposed"]), {"flute_length_mm", "stickout_mm", "shank_d_mm", "holder_d_mm", "tip_angle_deg"})

    def test_what_it_offers_is_what_it_accepts(self):
        """The magazine and the machines of the reference, sent back as they are: the first plan of whoever has touched nothing."""
        x = json.loads(self.run_it("options").communicate(timeout=60)[0])["machining"]
        for m in x["machines"]:
            with self.subTest(m["id"]):
                P.request(json.dumps({**ASK, "machine": m["machine"], "tools": x["tools"]}))
        self.assertLessEqual({t["thread"] for t in x["tools"] if t.get("thread")}, set(x["threads"]))

    def test_looked_at_for_real_and_stopped_half_way(self):
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as preview:
            x = {"do": "inspect", "part": {"source": "library", "id": "bearing_608"}}
            p = self.run_it("make", "--project", project, "--request", json.dumps(x), "--preview", preview)
            out, err = p.communicate(timeout=180)
            self.assertEqual((p.returncode, json.loads(out.splitlines()[-1])), (0, {"done": {"id": "preview"}}), err)
            seen = json.loads(Path(preview, "inspect.json").read_text(encoding="utf-8"))
            self.assertGreater(seen["features"]["volume_mm3"], 0)
            self.assertEqual(set(seen["mass_g"]), set(M.MATERIALS))
            tools = json.loads((HERE / "talos_trabajadores/machining/data/tools.json").read_text(encoding="utf-8"))["tools"]
            tools = [{k: v for k, v in t.items() if k in M.Tool.__dataclass_fields__} for t in tools]
            x = {"do": "plan", "part": x["part"], "material": "al6061", "machine": {"controller": "grbl"}, "tools": tools}
            p = self.run_it("make", "--project", project, "--request", json.dumps(x))
            before = ""
            while "toolpaths" not in (line := p.stdout.readline()):
                self.assertTrue(line, f"it ended before its toolpaths: {before}")
                before = line
            time.sleep(0.2)
            p.send_signal(signal.SIGTERM)
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 128 + signal.SIGTERM, out + err)
            self.assertEqual(os.listdir(project), [])

    @unittest.skipIf(memory.used() is None, "this system does not say how much memory a process has")
    def test_a_part_that_needs_too_much_memory_stops_by_itself(self):
        """With 30 MB more than it begins with, which a plan goes over at once: said in both languages, and nothing is left in the project."""
        x = {"do": "plan", "part": {"source": "library", "id": "bearing_608"}, "material": "al6061", "machine": {"controller": "grbl"},
             "tools": ASK["tools"]}
        with tempfile.TemporaryDirectory() as project:
            p = self.run_it("make", "--project", project, "--request", json.dumps(x), code=("-c", LITTLE))
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 1, out + err)
            said = json.loads(out.splitlines()[-1])["failure"]
            self.assertEqual(said["code"], "no_memory")
            self.assertTrue(said["texts"]["en"] == said["text"] and said["texts"]["es"].startswith("Esta pieza pide más memoria"), said)
            self.assertIn("pipeline.py", err, "where it was, for the log")
            self.assertEqual(os.listdir(project), [])


class Memory(unittest.TestCase):
    def test_the_limit_is_half_of_what_the_computer_has_and_4_GB_at_most(self):
        for gb, limit in ((4, 2), (8, 4), (32, 4)):
            with mock.patch.object(os, "sysconf", lambda name, gb=gb: {"SC_PAGE_SIZE": 4096, "SC_PHYS_PAGES": gb << 18}[name]):
                self.assertEqual(memory.limit(), limit << 30)
        with mock.patch.object(os, "sysconf", side_effect=ValueError):
            self.assertEqual(memory.limit(), 4 << 30)

    @unittest.skipUnless(memory.children() or os.path.exists(f"/proc/self/task/{os.getpid()}/children"), "only Linux says its children")
    def test_what_its_children_take_counts_too(self):
        before = memory.used()
        with subprocess.Popen([sys.executable, "-c", "x = bytearray(b'x' * (200 << 20)); print(flush=True); input()"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as child:
            child.stdout.readline()
            during = memory.used()
            child.communicate(b"\n")
        self.assertGreater(during - before, 180 << 20)
        self.assertLess(memory.used() - before, 100 << 20)

    def test_it_is_said_once_and_only_while_it_is_watched(self):
        said = []
        with memory.watched(lambda *x: said.append(x), 1):
            time.sleep(4 * memory.EVERY)
        self.assertEqual([most for _, most in said], [1])
        with memory.watched(lambda *x: said.append(x), 1 << 50):
            time.sleep(2 * memory.EVERY)
        self.assertEqual(len(said), 1)


if __name__ == "__main__":
    unittest.main()
