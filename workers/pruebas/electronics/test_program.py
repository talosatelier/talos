"""The program as the app runs it: what it answers, what it leaves, and that what is wrong stops it with its code and in the two languages."""
import contextlib
import errno
import io
import json
import math
import os
import signal
import re
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator

from talos_trabajadores import electronics
from talos_trabajadores.comun import demostracion as D
from talos_trabajadores.electronics import __main__ as P, circuit, examples, harness, library, reading, rules

from .kit import Kit, battery, board as plain, regulator
from .test_parts import board
from .test_reading import small

HERE = Path(__file__).resolve().parents[2]
CONTRACTS = HERE.parent / "contracts" / "electronics"
MINE = {"do": "open", "design": {"source": "project", "id": "mine"}}


def valid(name, x):
    schema = json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8"))
    return [f"{e.json_path}: {e.message[:200]}" for e in Draft202012Validator(schema).iter_errors(x)]


class Answers(unittest.TestCase):
    def setUp(self):
        self.project, self.preview = (Path(self.enter(tempfile.TemporaryDirectory())).resolve() for _ in range(2))
        (self.project / "electronics").mkdir()
        self.rules(True)                                            # said in each test, and not that of the program, which may be either
        before = {s: signal.getsignal(s) for s in D.SENALES}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in before.items()])

    def rules(self, on):
        self.enter(mock.patch.object(P, "WITH_RULES", on))

    def enter(self, manager):
        x = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        return x

    def write(self, design, name="mine"):
        file = self.project / "electronics" / f"{name}.json"
        file.write_text(design if isinstance(design, str) else json.dumps(design), encoding="utf-8")
        return file

    def with_part(self, part=None, name="my-board"):
        """The design with a part of the project in it, and that part, written."""
        x = small()
        x["components"].append({**x["components"][1], "id": "c", "part": name})
        self.write(x)
        (self.project / "electronics" / "parts").mkdir(exist_ok=True)
        return self.write(board() if part is None else part, f"parts/{name}")

    def run_it(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = P.main([str(a) for a in args])
        return code, [json.loads(x) for x in out.getvalue().splitlines()]

    def ask(self, x=MINE, preview=True):
        return self.run_it("make", "--project", self.project, "--request", json.dumps(x), *(("--preview", self.preview) if preview else ()))

    def fails(self, code, name, x=MINE, **k):
        got, said = self.ask(x, **k)
        failure = said[-1]["failure"]
        self.assertEqual((got, failure["code"]), (code, name))
        self.assertEqual(failure["text"], failure["texts"]["en"])
        self.assertTrue(failure["texts"]["es"] and failure["texts"]["es"] != failure["text"])
        self.assertFalse((self.preview / "design.json").exists())
        return failure["texts"]

    def test_a_design_of_the_project_is_opened(self):
        self.write(small())
        code, said = self.ask()
        self.assertEqual((code, said), (0, [{"phase": "reading"}, {"phase": "checking"}, {"phase": "saving"}, {"done": {"id": "preview"}}]))
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        self.assertEqual(valid("opened", opened), [])
        self.assertEqual((opened["design"], opened["mechanics"]), (small(), []))
        self.assertEqual(set(opened["parts"]), {"adafruit-4754-bno085"})
        self.assertEqual(opened["models"], {"adafruit-4754-bno085": "adafruit-4754-bno085.glb"})
        self.assertEqual({f.name for f in self.preview.iterdir()}, {"design.json", "adafruit-4754-bno085.glb"})
        self.assertEqual([f.name for f in self.project.rglob("*")], ["electronics", "mine.json"], "it writes nothing in the project")

    def test_a_design_with_errors_is_opened_too(self):
        self.write(small())
        self.assertEqual(self.ask()[0], 0)
        found = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))["check"]["findings"]
        self.assertIn("error", {f["level"] for f in found})

    def test_one_with_nothing_in_it(self):
        self.write({**small(), "components": [], "nets": [], "cables": [], "wires": []})
        self.assertEqual(self.ask()[0], 0)
        self.assertEqual(json.loads((self.preview / "design.json").read_text(encoding="utf-8"))["check"]["findings"], [])

    def test_with_the_rules_fallen_the_design_is_opened_all_the_same(self):
        """Whoever opens it sees their robot, and that nothing has been checked of it: neither «it cannot be opened», nor a page with no findings."""
        self.write(small())
        log = io.StringIO()
        with mock.patch.object(rules, "check", side_effect=KeyError("n0 0")), mock.patch.object(P.traceback, "print_exc", lambda: log.write(traceback.format_exc())):
            code, said = self.ask()
        self.assertEqual((code, said), (0, [{"phase": "reading"}, {"phase": "checking"}, {"phase": "saving"}, {"done": {"id": "preview"}}]))
        self.assertIn("KeyError: 'n0 0'", log.getvalue())
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        self.assertEqual(valid("opened", opened), [])
        self.assertEqual(opened["design"], small())
        check = opened["check"]
        found, = check["findings"]
        self.assertEqual((found["code"], found["level"], found["at"]), ("rules_failed", "error", []))
        self.assertIn("nothing has been checked", found["text"]["en"])
        self.assertIn("no se ha comprobado nada", found["text"]["es"])
        self.assertEqual((check["checked"], check["not_checked"], check["rules"]), ([], rules.NOT_CHECKED, electronics.RULES))
        self.assertEqual(set(check["wires"]), {w["id"] for w in small()["wires"]})      # what is worked out of their path does not need the rules

    def test_what_nobody_looks_at_and_may_do_harm_comes_first_and_says_it_in_one_line(self):
        harm = ["danger" in t for t in rules.NOT_CHECKED]
        self.assertEqual(harm, sorted(harm, reverse=True))
        for t in rules.NOT_CHECKED:                                 # and none that says a harm is without one
            self.assertFalse("danger" not in t and re.search(r"\b(burn|break|damage|ruin)", t["en"]), t["en"])
        said = [t["danger"] for t in rules.NOT_CHECKED if "danger" in t]
        self.assertTrue(all(0 < len(t[tongue]) <= 150 and "\n" not in t[tongue] for t in said for tongue in ("en", "es")), said)
        for word in ("emergency stop", "battery", "fuses", "heat", "ground wires", "connectors", "signal pins", "coils", "motors", "Braking", "joints"):
            self.assertEqual(sum(word in t["en"].split(":")[0] for t in said), 1, word)
        self.write(small())
        self.assertEqual(self.ask()[0], 0)
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        self.assertEqual((valid("opened", opened), opened["check"]["not_checked"]), ([], rules.NOT_CHECKED))

    def test_and_with_what_measures_the_wires_fallen_too(self):
        self.write(small())
        with mock.patch.object(circuit, "measure", side_effect=ZeroDivisionError("x")), mock.patch.object(harness, "measure", side_effect=ZeroDivisionError("x")):
            self.assertEqual(self.ask()[0], 0)                      # the rules fall by it, too
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        self.assertEqual(valid("opened", opened), [])
        self.assertEqual(([f["code"] for f in opened["check"]["findings"]], opened["check"]["wires"]), (["rules_failed"], {}))

    def test_with_the_rules_off_none_of_them_runs_and_nothing_of_theirs_is_written(self):
        """What an agent reads here, it tells: with only the page off, it went on giving the advice of rules that may miss a danger."""
        x = json.dumps({"do": "open", "design": {"source": "example", "id": "foc_biped"}})
        design = examples.design("foc_biped")
        parts = {p: library.parts()[p] for p in {c["part"] for c in design["components"]}}
        told = rules.check(design, parts)
        says = [t[k] for t in (*(f["text"] for f in told["findings"]), *told["not_checked"]) for k in ("en", "es")]
        self.assertGreater(len(says), 20)
        for on in (True, False):
            with self.subTest(on=on), mock.patch.object(P, "WITH_RULES", on), mock.patch.object(examples, "mechanics", return_value=[]):
                with mock.patch.object(rules, "check", wraps=rules.check) as ran:
                    code, said = self.run_it("make", "--project", self.project, "--request", x, "--preview", self.preview)
                written = (self.preview / "design.json").read_text(encoding="utf-8")
                opened = json.loads(written)
                self.assertEqual((code, valid("opened", opened), ran.called), (0, [], on))
                self.assertEqual({"phase": "checking"} in said, on)
                self.assertEqual({json.dumps(t, ensure_ascii=False)[1:-1] in written for t in says}, {on})
                self.assertEqual(opened["check"]["wires"], told["wires"])
                if not on:
                    self.assertEqual({k: v for k, v in opened["check"].items() if k != "wires"},
                                     {"format": "talos-electronics-check/1", "rules": 0, "findings": [], "checked": [], "not_checked": []})
                self.assertEqual(self.run_it("options")[1][0]["electronics"]["rules"], electronics.RULES if on else 0)

    def test_with_the_rules_off_a_design_that_contradicts_itself_is_not_drawn_in_silence(self):
        kit = Kit(b=battery(), r=regulator(), i=plain()).net("bat", "power", "b:X.1", "r:I.1").net("v3", "power", "r:O.1", "i:J.1").net("g", "ground", "b:X.2", "r:I.2", "i:J.2").wired()
        parts, right = kit.parts, {**kit.design, "id": "mine"}
        (self.project / "electronics" / "parts").mkdir()
        for name, part in parts.items():
            self.write(part, f"parts/{name}")
        wire = next(i for i, w in enumerate(right["wires"]) if w["net"] == "v3")
        places = {p: harness.contact(next(c for c in right["components"] if c["id"] == "i"), parts[next(c["part"] for c in right["components"] if c["id"] == "i")], p) for p in ("J.1", "J.2")}
        own = "to" if right["wires"][wire]["to"] == "i:J.1" else "from"

        def spoilt(change):
            x = json.loads(json.dumps(right))
            change(x, x["wires"][wire])
            return x

        def up_to_the_other(x, w):
            at = 0 if math.dist(w["path_mm"][0], places["J.1"]) < math.dist(w["path_mm"][-1], places["J.1"]) else -1
            w["path_mm"][at] = places["J.2"]
        wrongs = {
            "nets[2].pins[3]": spoilt(lambda x, w: x["nets"][2]["pins"].append("i:J.1")),
            f"wires[{wire}].{own}": spoilt(lambda x, w: w.update({own: "i:J.2"})),
            f"wires[{wire}].path_mm": spoilt(up_to_the_other),
        }
        self.rules(False)
        self.write(right)
        self.assertEqual(self.ask()[0], 0)
        (self.preview / "design.json").unlink()
        for at, x in wrongs.items():
            with self.subTest(at):
                self.write(x)
                said = self.fails(1, "design_unreadable")
                for text in said.values():
                    self.assertIn(f"«{at}»", text)
                    self.assertIn("i:J.", text)
                with mock.patch.object(P, "WITH_RULES", True):      # with them on it is opened, and it is they who say it
                    self.assertEqual(self.ask()[0], 0)
                (self.preview / "design.json").unlink()

    def test_that_nothing_was_checked_is_never_left_unsaid(self):
        """No rule run and no finding that says so: the contract does not take it."""
        self.write(small())
        self.assertEqual(self.ask()[0], 0)
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        opened["check"]["checked"] = []
        self.assertNotEqual(valid("opened", opened), [])
        opened["check"]["findings"] = []
        self.assertNotEqual(valid("opened", opened), [])
        opened["check"]["rules"] = 0                                # this says it; and then there is nothing of theirs
        self.assertNotEqual(valid("opened", opened), [])
        opened["check"]["not_checked"] = []
        self.assertEqual(valid("opened", opened), [])

    def test_a_stop_or_a_full_disk_while_it_checks_is_not_a_fault_of_the_rules(self):
        self.write(small())
        with mock.patch.object(rules, "check", side_effect=OSError(errno.ENOSPC, "x")):
            self.fails(1, "no_space")
        with mock.patch.object(rules, "check", side_effect=D.Parado(signal.SIGTERM)):
            code, said = self.ask()
        self.assertEqual((code, said), (128 + signal.SIGTERM, [{"phase": "reading"}, {"phase": "checking"}]))
        self.assertFalse((self.preview / "design.json").exists())

    def test_what_is_not_there(self):
        self.assertIn("mine", self.fails(1, "no_design")["es"])
        self.fails(1, "no_design", {"do": "open", "design": {"source": "example", "id": "mine"}})
        (self.project / "electronics").rmdir()
        self.fails(1, "no_design")

    def test_what_is_wrong_in_it(self):
        self.write("{")
        self.fails(1, "design_unreadable")
        self.write({**small(), "id": "other"})
        self.assertIn("«id»", self.fails(1, "design_unreadable")["en"])
        x = small()
        x["components"][0]["part"] = "moteus-x9"
        self.write(x)
        self.assertIn("moteus-x9", self.fails(1, "unknown_part")["en"])
        with mock.patch.object(reading, "MOST_BYTES", 100):
            self.write(small())
            self.fails(1, "too_big")

    def test_nothing_is_read_from_outside_the_project(self):
        with tempfile.TemporaryDirectory() as outside:
            Path(outside, "mine.json").write_text(json.dumps(small()), encoding="utf-8")
            os.symlink(Path(outside, "mine.json"), self.project / "electronics" / "mine.json")
            self.fails(1, "no_design")
            os.unlink(self.project / "electronics" / "mine.json")
            (self.project / "electronics").rmdir()
            os.symlink(outside, self.project / "electronics")
            self.fails(1, "bad_folder")

    def test_a_part_of_the_project(self):
        self.with_part()
        self.write("{", "parts/another")                            # nobody names it: it is not read
        before = {f: f.read_bytes() for f in self.project.rglob("*.json")}
        self.assertEqual(self.ask()[0], 0)
        opened = json.loads((self.preview / "design.json").read_text(encoding="utf-8"))
        self.assertEqual(valid("opened", opened), [])
        self.assertEqual(set(opened["parts"]), {"adafruit-4754-bno085", "my-board"})
        self.assertEqual(opened["parts"]["my-board"], board())
        self.assertEqual(set(opened["models"]), {"adafruit-4754-bno085"})
        self.assertIn("needed_pin_free", {f["code"] for f in opened["check"]["findings"]}, "the rules look at it")
        self.assertEqual({f: f.read_bytes() for f in self.project.rglob("*.json")}, before, "it writes nothing in the project")

    def test_what_is_wrong_in_a_part(self):
        x = board()
        x["pins"][3]["type"] = "output"
        self.with_part(x)
        text = self.fails(1, "design_unreadable")
        for language in text.values():
            self.assertIn("«parts/my-board.json: pins[3].type»", language)
        self.with_part("{")
        self.assertIn("my-board", self.fails(1, "design_unreadable")["es"])
        self.with_part({**board(), "id": "other"})
        self.assertIn("«parts/my-board.json: id»", self.fails(1, "design_unreadable")["en"])
        file = self.with_part()
        with mock.patch.object(reading, "MOST_PART_BYTES", 100):
            self.assertIn("my-board", self.fails(1, "too_big")["en"])
        with mock.patch.object(reading, "MOST_BYTES", file.stat().st_size - 1):
            self.assertIn("parts", self.fails(1, "too_big")["en"])
        file.unlink()
        self.assertIn("my-board", self.fails(1, "unknown_part")["en"])
        (self.project / "electronics" / "parts").rmdir()
        self.fails(1, "unknown_part")

    def test_a_part_does_not_take_the_place_of_one_of_the_library(self):
        ident = "adafruit-4754-bno085"
        self.with_part(board(ident), ident)
        self.assertIn(ident, self.fails(1, "part_twice")["es"])

    def test_no_part_is_read_from_outside_the_project(self):
        with tempfile.TemporaryDirectory() as outside:
            Path(outside, "my-board.json").write_text(json.dumps(board()), encoding="utf-8")
            file = self.with_part()
            file.unlink()
            os.symlink(Path(outside, "my-board.json"), file)
            self.fails(1, "unknown_part")
            file.unlink()
            os.mkfifo(file)                                         # it would wait for whoever writes in it
            self.fails(1, "unknown_part")
            file.unlink()
            file.parent.rmdir()
            os.symlink(outside, file.parent)
            self.assertIn("electronics/parts", self.fails(1, "bad_folder")["en"])

    @unittest.skipIf(os.geteuid() == 0, "root can read and write everything")
    def test_no_permission(self):
        part = self.with_part()
        for closed in (part, part.parent):
            before = closed.stat().st_mode
            closed.chmod(0)
            self.assertIn("my-board.json" if closed is part else "parts/", self.fails(1, "no_permission")["en"])
            closed.chmod(before)
        file = self.write(small())
        file.chmod(0)
        self.fails(1, "no_permission")
        file.chmod(0o600)
        self.preview.chmod(0o500)
        self.addCleanup(self.preview.chmod, 0o700)
        self.fails(1, "no_permission")

    def test_the_folder_of_the_preview_is_a_file(self):
        self.write(small())
        self.preview = self.preview / "a file"
        self.preview.write_text("mine", encoding="utf-8")
        self.fails(1, "bad_folder")
        self.assertEqual(self.preview.read_text(encoding="utf-8"), "mine")
        self.preview = self.preview / "inside it"
        self.fails(1, "bad_folder")

    def test_the_disk_is_full_or_it_is_our_fault(self):
        self.write(small())
        with mock.patch.object(P.shutil, "copyfile", side_effect=OSError(errno.ENOSPC, "x")):
            self.fails(1, "no_space")
        for e in (OSError(errno.EIO, "x"), RuntimeError("x")):
            with mock.patch.object(P.shutil, "copyfile", side_effect=e):
                self.fails(1, "internal")

    def test_a_bad_request_is_code_2(self):
        self.write(small())
        self.fails(2, "bad_request", {"do": "close"})
        self.fails(2, "bad_request", preview=False)
        for args in ((), ("erase",), ("make",), ("make", "--project", self.project / "no", "--request", json.dumps(MINE), "--preview", self.preview)):
            with self.subTest(args):
                code, said = self.run_it(*args)
                self.assertEqual((code, said[-1]["failure"]["code"]), (2, "bad_request"))


class Real(unittest.TestCase):
    """The program itself, in its process."""
    def run_it(self, *args, python=(), first=None):
        env = {x: v for x, v in os.environ.items() if not x.startswith("TALOS_")}
        if first:
            env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(first), env.get("PYTHONPATH"))))
        return subprocess.Popen([sys.executable, *python, "-m", "talos_trabajadores.electronics", *map(str, args)], cwd=HERE, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def test_what_there_is_is_one_short_line_and_loads_no_cad(self):
        out, err = self.run_it("options", python=("-X", "importtime")).communicate(timeout=60)
        self.assertNotRegex(err, r"\b(cadquery|OCP|numpy|foc_biped)\b")
        self.assertEqual(out.count("\n"), 1)
        self.assertLess(len(out), 200_000)
        x = json.loads(out)["electronics"]
        self.assertEqual(set(x), {"version", "rules", "examples", "parts"})
        self.assertEqual((x["version"], x["rules"]), (electronics.VERSION, electronics.RULES if electronics.WITH_RULES else 0))
        said = re.search(r'"rules": (\d+)', (CONTRACTS / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(int(said[1]), x["rules"])                  # the example of the contract is that of these rules, and not of the ones before
        self.assertEqual([e["id"] for e in x["examples"]], list(examples.ALL))
        self.assertEqual({p["id"] for p in x["parts"]}, set(library.parts()))
        started = time.monotonic()
        self.run_it("options").communicate(timeout=60)
        self.assertLess(time.monotonic() - started, 1)              # 0.1 s here

    def test_stopped_while_it_loads_a_library(self):
        """In place of NumPy, one in which the stop always arrives in the middle, and that turns it into something missing, as the real one does."""
        with tempfile.TemporaryDirectory() as folder:
            for x in ("project/electronics", "preview", "first/numpy"):
                Path(folder, x).mkdir(parents=True)
            Path(folder, "project/electronics/mine.json").write_text(json.dumps(small()), encoding="utf-8")
            Path(folder, "first/numpy/__init__.py").write_text(
                "import os, signal, time\ntry:\n    os.kill(os.getpid(), signal.SIGTERM)\n    time.sleep(0.2)\nexcept BaseException:\n    raise ImportError('half loaded') from None\n",
                encoding="utf-8")
            p = self.run_it("make", "--project", Path(folder, "project"), "--request", json.dumps(MINE), "--preview", Path(folder, "preview"), first=Path(folder, "first"))
            out, err = p.communicate(timeout=60)
            self.assertEqual((p.returncode, "internal" in out), (128 + signal.SIGTERM, False), err)

    def test_the_example_is_opened_and_can_be_stopped(self):
        x = json.dumps({"do": "open", "design": {"source": "example", "id": "foc_biped"}})
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as preview:
            p = self.run_it("make", "--project", project, "--request", x, "--preview", preview)
            out, err = p.communicate(timeout=300)
            self.assertEqual(p.returncode, 0, err)
            self.assertEqual([json.loads(line) for line in out.splitlines()],
                             [{"phase": "reading"}, {"phase": "mechanics"}, *([{"phase": "checking"}] if electronics.WITH_RULES else []), {"phase": "saving"}, {"done": {"id": "preview"}}])
            opened = json.loads(Path(preview, "design.json").read_text(encoding="utf-8"))
            self.assertEqual(valid("opened", opened), [])
            self.assertEqual(valid("design", opened["design"]), [])
            files = {"design.json", *(m["file"] for m in opened["mechanics"]), *opened["models"].values()}
            self.assertEqual({f.name for f in Path(preview).iterdir()}, files)
            self.assertEqual(os.listdir(project), [])
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as preview:
            p = self.run_it("make", "--project", project, "--request", x, "--preview", preview)
            while "mechanics" not in (line := p.stdout.readline()):
                self.assertTrue(line, "it ended before")
            p.send_signal(signal.SIGTERM)
            p.communicate(timeout=60)
            self.assertEqual(p.returncode, 128 + signal.SIGTERM)
            self.assertFalse(Path(preview, "design.json").exists())


if __name__ == "__main__":
    unittest.main()
