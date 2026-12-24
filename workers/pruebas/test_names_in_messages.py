"""The names that a message says are the ones the person can use: a field of the file that is wrong, an argument that the command takes."""

import copy
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from talos_trabajadores.comun.codigos import Parada
from talos_trabajadores.encaja import conjunto
from talos_trabajadores.puerta import evaluacion, resumen

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / "contracts/examples/assembly_knee.json").read_text(encoding="utf-8"))
GATE = [sys.executable, "-m", "talos_trabajadores.puerta"]


class FieldsOfAnAssembly(unittest.TestCase):
    def wrong(self, change) -> str:
        c = copy.deepcopy(EXAMPLE)
        c["clearances"] = [{"name": "a", "between": ["muslo", "tibia"], "min_mm": 0.3, "origin": "house_rule"}]
        change(c)
        with self.assertRaises(Parada) as e:
            conjunto.validar(c)
        return str(e.exception.valores)

    def test_a_name_that_is_not_one_is_said_with_its_field(self):
        cases = {
            "joins": lambda c: c["connections"][0]["joins"].__setitem__(0, "No"),
            "mounting_hole": lambda c: c["connections"][0].update(mounting_hole="No"),
            "screw": lambda c: c["connections"][0].update(screw=1),
            "name": lambda c: c["clearances"][0].update(name="No"),
            "between": lambda c: c["clearances"][0]["between"].__setitem__(0, "No"),
            "step": lambda c: c["assembly_steps"][0].update(step="No"),
            "moves": lambda c: c["assembly_steps"][0]["moves"].__setitem__(0, "No"),
            "on": lambda c: c["payloads"][0].update(on="No"),
        }
        for field, change in cases.items():
            with self.subTest(field):
                self.assertRegex(self.wrong(change), rf": {field}\b")


class WhatTheGateProposes(unittest.TestCase):
    def test_the_way_to_accept_a_relaxed_rule_is_the_one_that_accept_reads(self):
        receipt = {"gate": {"line": "", "code": 1, "relaxed_not_accepted": ["min_gap"], "receipt": "r.json"}, "checks": {}}
        said = [c for c in json.loads(resumen.resumen_json(receipt))["next_commands"] if " accept " in c]
        ident = re.search(r" accept (\w+):NAME ", said[-1])[1]
        self.assertIn(f'startswith("{ident}:")', Path(evaluacion.__file__).read_text(encoding="utf-8"))

    def test_the_example_of_explain_works(self):
        shown = subprocess.run([*GATE, "explain", "--help"], capture_output=True, text=True, timeout=120).stdout
        topic = re.search(r"explain ([a-z]+)\s*$", shown.strip())[1]
        r = subprocess.run([*GATE, "explain", topic], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
