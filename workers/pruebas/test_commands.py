"""Each command has its code in a folder with another name: who goes from one to the other does not get lost."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from talos_trabajadores import MODULES

WORKERS = Path(__file__).resolve().parents[1]
ROOT = WORKERS.parent
CONTRACTS = next((ROOT / n for n in ("contracts", "contratos") if (ROOT / n).is_dir()), ROOT / "contracts")


class FolderOfEachCommand(unittest.TestCase):
    def test_every_command_of_the_contract_has_its_worker(self):
        declared = {json.loads(f.read_text(encoding="utf-8"))["name"] for f in (CONTRACTS / "commands").glob("*.json")}
        self.assertEqual(set(MODULES), declared)
        for command, folder in MODULES.items():
            for name in ("__main__", "trabajador"):
                with self.subTest(command, module=name):
                    self.assertIsNotNone(importlib.util.find_spec(f"talos_trabajadores.{folder}.{name}"))

    def test_correr_starts_the_worker_of_each_command(self):
        for command, folder in MODULES.items():
            with self.subTest(command):
                r = subprocess.run([sys.executable, "-s", str(WORKERS / "correr.py"), command], capture_output=True,
                                   text=True, timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                self.assertEqual(r.returncode, 2, r.stderr[-400:])          # nothing to do: it says how to call it
                self.assertIn(f"python -m talos_trabajadores.{folder} ", r.stderr)


if __name__ == "__main__":
    unittest.main()
