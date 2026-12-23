"""`talos convert`, the terminal order (core/talos/src/convert.rs), and then real checks on what comes out: a knee of before, with its
parts drawn by test_parts/conjunto_rodilla.py, fits and is measured with the `talos` binary of today. How the order speaks and ends is in
core/talos/tests/old_project.rs. It needs the binary, like se_imprime/test_ejecutor.py."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import jsonschema
from se_imprime.test_ejecutor import EJEMPLO, bin_del_entorno, binario, requiere_talos

from talos_trabajadores.convert.__main__ import main as convert
from talos_trabajadores.convert.project import DATA


@requiere_talos
class Terminal(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="convert_terminal_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def talos(self, where: Path, *args) -> tuple:
        p = subprocess.run([str(binario()), *args], cwd=where, text=True, capture_output=True, timeout=300,
                           env={**os.environ, "PATH": f"{bin_del_entorno()}:{os.environ['PATH']}", "TALOS_EXECUTORS": str(EJEMPLO),
                                "TALOS_STATE": str(self.tmp / "state")})
        self.assertTrue(p.stdout, p.stderr)
        return p.returncode, json.loads(p.stdout)

    def test_the_converted_project_goes_through_the_checks_of_today(self):
        from test_parts import _rodilla, conjunto_rodilla

        today, old, new = self.tmp / "today", self.tmp / "la rodilla de Íñigo", self.tmp / "the knee, new"
        today.mkdir()
        conjunto_rodilla.generar(today)
        (today / "args").mkdir()
        for name, args in (("assembly.fits", _rodilla.PETICION), ("muslo.measure", {"solid": _rodilla.MUSLO})):
            (today / f"args/{name}.json").write_text(json.dumps(args), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(convert([str(today), str(old), "--undo"]), 0)
        assembly = json.loads((old / "conjunto.json").read_text(encoding="utf-8"))
        jsonschema.validate(assembly, DATA["schemas"]["conjunto"])              # it is one of before
        rc, x = self.talos(old, "fits", "args/assembly.encaja.json")            # as it is, it is not read, and it says so
        self.assertEqual((rc, x["code"]), (3, "old_project"), x)
        rc, x = self.talos(self.tmp, "convert", old.name, new.name, "--json")
        self.assertEqual((rc, x["done"], x["problems"]), (0, True, []), x)
        for folder in (today, new):                                             # the same files, the same answers
            rc, x = self.talos(folder, "fits", "args/assembly.fits.json", "--until-done")
            self.assertEqual((rc, x["verdict"], x["command"]), (0, "to_review", "fits"), x)     # the servo's datasheet is not measured
            rc, x = self.talos(folder, "measure", "args/muslo.measure.json", "--until-done")
            self.assertEqual((rc, x["complete"], x["command"]), (0, True, "measure"), x)
        files = [{f.relative_to(d).as_posix(): f.read_bytes() if f.suffix == ".step" else json.loads(f.read_text(encoding="utf-8"))
                  for f in d.rglob("*") if f.is_file()} for d in (today, new)]
        self.assertEqual(files[0], files[1])


if __name__ == "__main__":
    unittest.main()
