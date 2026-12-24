"""`demostracion.restos`: what is deleted of what a killed export or simulation left, and nothing else."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from talos_trabajadores.comun import demostracion as D

MARK = "talos-exportar"


class Leftovers(unittest.TestCase):
    def test_only_a_real_folder_with_the_exact_name_of_a_dead_process(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        for hidden, dot, other in ((True, ".", ""), (False, "", ".")):
            with self.subTest(hidden=hidden), tempfile.TemporaryDirectory() as t:
                t = Path(t)
                gone = f"{dot}{MARK}-{dead.pid}-abcd_123"
                stay = [f"{other}{MARK}-{dead.pid}-abcd_123", f"{dot}{MARK}-{dead.pid}-notes", f"{dot}{MARK}-{dead.pid}-abcd_1234",
                        f"{dot}{MARK}-{dead.pid}-ABCD_123", f"{dot}{MARK}-{os.getpid()}-abcd_123"]
                for n in (gone, *stay):
                    (t / n).mkdir()
                    (t / n / "x").write_text("x")
                (t / f"{dot}{MARK}-{dead.pid}-afile_12").write_text("x")
                (t / f"{dot}{MARK}-{dead.pid}-alink_12").symlink_to(t / stay[0])
                D.restos(t, MARK, oculta=hidden)
                self.assertEqual(sorted(x.name for x in t.iterdir()),
                                 sorted([*stay, f"{dot}{MARK}-{dead.pid}-afile_12", f"{dot}{MARK}-{dead.pid}-alink_12"]))
                self.assertTrue((t / stay[0] / "x").is_file())

    def test_the_names_that_are_made_are_the_ones_that_are_looked_for(self):
        with tempfile.TemporaryDirectory() as t:
            for n in range(50):
                dead = 4_000_000 + n
                for dot in (".", ""):
                    tempfile.mkdtemp(prefix=f"{dot}{MARK}-{dead}-", dir=t)
            D.restos(Path(t), MARK, oculta=True)
            D.restos(Path(t), MARK)
            self.assertEqual(os.listdir(t), [])


if __name__ == "__main__":
    unittest.main()
