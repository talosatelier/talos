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
        r = self.run_in(re.sub(r"python3 - .* <<", "python3 - openrb-150 <<", self.parts), self.example)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertRegex(r.stdout, r"\nJ10\.2 \| VDD \| .*max 3 A.*count on 3 A between them all")
        self.assertIn("\nJ4: screw, faces [-1, 0, 0], its ways go along [0, -1, 0]\n", r.stdout)
        r = self.run_in(re.sub(r"python3 - .* <<", "python3 - <<", self.parts), self.example)
        self.assertEqual((r.returncode, r.stderr, len(r.stdout.splitlines())), (0, "", len(library.parts())))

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
