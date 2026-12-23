"""The rules of proceso.json and the accepted findings are stored in English, and a file of before that is rejected whole:
read halfway, a value edited by hand would pass for the default one and lose its mark."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from talos_trabajadores.gcode_fino import proceso as PR
from talos_trabajadores.puerta import aceptados as AC
from talos_trabajadores.puerta.comun import Error

HEADER = {"line_width": "0.42", "outer_wall_line_width": "0.42", "nozzle_diameter": "0.4", "layer_height": "0.2"}
SPANISH = re.compile(r"[áéíóúñ«»]|\b(de|la|el|los|las|que|sin|con|por|del|una|en|se|capas|cordones|paredes|falla|detalle|hueco)\b"
                     r"|\b(?:nivel|ancho|alto|largo|hueco|pared|zona|rasgo|resolucion|tolerancia|cobertura)_\w+", re.I)


class RulesInEnglish(unittest.TestCase):
    def test_every_default_rule_is_stored_in_english(self):
        for header in ({}, HEADER):
            for r in PR.generar(header):
                for key in ("rule", "parameter", "unit", "origin", "status"):
                    with self.subTest(rule=r["rule"], key=key):
                        self.assertIsNone(SPANISH.search(re.sub(r"= «.*?»", "", str(r[key]))), r[key])

    def test_what_is_not_confirmed_or_not_recalibrated_still_says_so(self):
        by_rule = {r["rule"]: r["origin"] for r in PR.generar({})}
        self.assertEqual(sum("not confirmed by the owner" in o for o in by_rule.values()), 19)
        self.assertEqual(sum("still to be recalibrated" in o for o in by_rule.values()), 6)

    def test_a_process_file_of_before_the_english_names_is_rejected_with_the_reason(self):
        old = {"formato": "gcode_fino.proceso 1", "reglas": [{"regla": "hueco_min", "valor": 0.3}]}      # old names
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "process.json"
            for d in (old, {"reglas": old["reglas"]}, {"format": PR.FORMATO, **old}):                    # old names
                with self.subTest(d=d):
                    f.write_text(json.dumps(d))
                    with self.assertRaisesRegex(PR.ProcesoRoto, "before the names were in English.*edited by hand"):
                        PR.cargar(f, "process.json")
            f.write_text(json.dumps({"format": "fine_gcode.process 2", "rules": []}))
            with self.assertRaisesRegex(PR.ProcesoRoto, "fine_gcode.process 1” expected"):
                PR.cargar(f, "process.json")
            f.write_text(json.dumps({"format": PR.FORMATO, "rules": PR.generar({})}))
            self.assertEqual(PR.cargar(f), PR.generar({}))

    def test_accepted_findings_of_before_the_english_names_are_rejected_with_the_reason(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "accepted.json"
            f.write_text(json.dumps({"formato": "gcode_fino.aceptados 1", "aceptados": []}))             # old names
            with self.assertRaisesRegex(Error, "before the names were in English.*Accept each finding again"):
                AC.leer_aceptados(f, "accepted.json")
            before = f.read_text()
            with self.assertRaises(Error):
                AC.anadir_aceptado(f, {"id": "G-hu-1"}, "accepted.json")
            self.assertEqual(f.read_text(), before)


if __name__ == "__main__":
    unittest.main()
