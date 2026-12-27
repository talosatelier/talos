"""`skill/electronics.md` is all that an agent has to write a design with: its example opens, and its commands work from a folder laid out as the package."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from talos_trabajadores.electronics import library, reading

ROOT = Path(__file__).resolve().parents[3]
GUIDE = (ROOT / "skill" / "electronics.md").read_text(encoding="utf-8")
SCHEMA = json.loads((ROOT / "contracts" / "electronics" / "design.schema.json").read_text(encoding="utf-8"))


def blocks(kind):
    return re.findall(rf"^```{kind}\n(.*?)^```$", GUIDE, flags=re.S | re.M)


class Guide(unittest.TestCase):
    def setUp(self):
        (self.example,), (self.parts, self.look) = blocks("json"), blocks("sh")
        self.design = json.loads(self.example)

    def run_in(self, command, design):
        """What a command of the guide says in a project with this design, with only what the package has: `talos` beside the folders."""
        with tempfile.TemporaryDirectory() as folder:
            package, project = Path(folder, "package"), Path(folder, "project")
            (project / "electronics").mkdir(parents=True)
            (project / "electronics" / "imu-bench.json").write_text(design, encoding="utf-8")
            package.mkdir()
            (package / "talos").write_text("#!/bin/sh\n", encoding="utf-8")
            (package / "talos").chmod(0o755)
            for name in ("workers", "contracts"):
                (package / name).symlink_to(ROOT / name)
            return subprocess.run(["bash", "-c", command], cwd=project, capture_output=True, text=True, timeout=120,
                                  env={"PATH": f"{package}:{Path(sys.executable).parent}:/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"})

    def installed(self, folder, package, set_up=True):
        """TALOS as whoever brings their own agent has it, and the environment of a shell there: `python3` is that of the system, without numpy.
        `deb`: `talos` is that of the app, and the programs are not above it. `data`: it is that of the folder of data, beside its programs."""
        home, system = Path(folder, "la señora"), Path(folder, "system")
        data = home / ".local" / "share" / "talos"
        program, python = data / "program" / "ab12", data / "python" / "cd34" / "python" / "bin" / "python3.10"

        def script(path, text):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"#!/bin/sh\n{text}\n", encoding="utf-8")
            path.chmod(0o755)
        script(system / "python3", f'exec "{sys.executable}" -S "$@"')
        app = Path(folder, "opt", "TALOS")
        script(app / "talos", "")
        (app / "resources").mkdir()
        (app / "resources" / "skill").symlink_to(ROOT / "skill")
        if set_up:
            script(python, f'exec "{sys.executable}" "$@"')
            script(program / "talos", "")
            (data / "bin").mkdir()
            (data / "bin" / "talos").symlink_to(program / "talos")
            for name in ("workers", "contracts"):
                (program / name).symlink_to(ROOT / name)
            argv = [str(python), "-s", str(program / "workers" / "correr.py"), "prints"]
            (data / "executors.json").write_text(json.dumps({"format": "talos-executors/1", "commands": {"prints": {"argv": argv}}}, indent=2, ensure_ascii=False), encoding="utf-8")
        project = Path(folder, "project")
        (project / "electronics").mkdir(parents=True)
        (project / "electronics" / "imu-bench.json").write_text(self.example, encoding="utf-8")
        first = app if package == "deb" else data / "bin"
        return project, {"PATH": f"{first}:{system}:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}

    def test_the_commands_work_outside_the_app_too(self):
        """Tried on a clean Ubuntu: `talos` was that of the .deb, with no programs above it, or `python3` that of the system, without numpy."""
        for package in ("deb", "data"):
            with self.subTest(package=package), tempfile.TemporaryDirectory() as folder:
                project, env = self.installed(folder, package)
                for command, says in ((self.parts, "\nJP1.5 | "), (self.look, "The file can be opened. Nobody has checked the design.\n")):
                    r = subprocess.run(["bash", "-c", command], cwd=project, capture_output=True, text=True, timeout=120, env=env)
                    self.assertEqual((r.returncode, r.stderr), (0, ""))
                    self.assertIn(says, r.stdout)

    def test_without_its_programs_they_say_what_to_do_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as folder:
            project, env = self.installed(folder, "deb", set_up=False)
            for command in (self.parts, self.look):
                r = subprocess.run(["bash", "-c", command], cwd=project, capture_output=True, text=True, timeout=120, env=env)
                self.assertEqual((r.returncode, r.stderr, len(r.stdout.splitlines())), (1, "", 1), r.stdout)
                self.assertIn("«talos setup»", r.stdout)

    def test_where_it_says_that_the_schemas_are_they_are(self):
        said = self.run_in(re.sub(r'"\$P" - .* <<', '"$P" - <<', self.parts), self.example).stdout.splitlines()[0]
        parts, schemas = re.fullmatch(r"Each part, whole: (.*)/<id>\.json\. The schemas: (.*)/", said).groups()
        for path in (f"{parts}/openrb-150.json", f"{schemas}/part.schema.json", f"{schemas}/design.schema.json"):
            self.assertTrue(Path(ROOT, path.split("/package/")[1]).is_file(), said)

    def test_the_example_is_a_design(self):
        self.assertEqual([e.message for e in Draft202012Validator(SCHEMA).iter_errors(self.design)], [])
        d = reading.design(reading.parsed(self.example.encode()), library.parts().get, self.design["id"])
        reading.agrees(d, {c["part"]: library.parts()[c["part"]] for c in d["components"]})
        self.assertTrue(d["components"] and d["nets"] and d["cables"] and d["wires"])

    def test_the_command_of_the_parts_gives_their_pins(self):
        r = self.run_in(self.parts, self.example)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        for i in {c["part"] for c in self.design["components"]}:
            for p in library.parts()[i]["pins"]:
                self.assertIn(f"\n{p['id']} | {p['name']} | ", r.stdout)
        # The limit of a pin and what is said of it: without them an agent gives its ports what they do not stand.
        r = self.run_in(re.sub(r'"\$P" - .* <<', '"$P" - openrb-150 <<', self.parts), self.example)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertRegex(r.stdout, r"\nJ10\.2 \| VDD \| .*max 3 A.*count on 3 A between them all")
        self.assertIn("\nJ4: screw, faces [-1, 0, 0], its ways go along [0, -1, 0]\n", r.stdout)
        r = self.run_in(re.sub(r'"\$P" - .* <<', '"$P" - <<', self.parts), self.example)
        self.assertEqual((r.returncode, r.stderr, len(r.stdout.splitlines())), (0, "", len(library.parts()) + 1))

    def test_the_last_look_passes_the_example_and_says_what_is_wrong(self):
        r = self.run_in(self.look, self.example)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "The file can be opened. Nobody has checked the design.\n", ""))

        def spoiled(change):
            d = json.loads(self.example)
            change(d)
            r = self.run_in(self.look, json.dumps(d))
            return r.returncode, r.stdout + r.stderr
        code, said = spoiled(lambda d: d["wires"][0].pop("awg"))
        self.assertEqual((code, "wires[0].awg" in said), (1, True), said)
        code, said = spoiled(lambda d: d["wires"][0]["path_mm"].__setitem__(0, [-24.13, 10.23, 30]))
        self.assertEqual((code, "pi:J8.1 is at [-24.13, 10.23, 0" in said), (0, True), said)
        code, said = spoiled(lambda d: d["wires"].pop())
        self.assertEqual((code, "with no wire: imu:JP1.4 pi:J8.5" in said), (0, True), said)
        code, said = spoiled(lambda d: d["wires"][0].update(net="gnd"))
        self.assertEqual((code, "wires[0].from" in said), (1, True), said)

    def test_it_speaks_of_no_rule_and_of_no_order(self):
        """This version goes without the electrical rules (D-508): an agent that reads of them would tell the person that something has been checked."""
        self.assertNotRegex(GUIDE, r"(?i)\brules?\b|\bfindings?\b|`check`|-m talos_trabajadores|\bmake\b")
        self.assertIn("**TALOS only draws the design. It does not check whether it is right or dangerous.**", GUIDE)


if __name__ == "__main__":
    unittest.main()
