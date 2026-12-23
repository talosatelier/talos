"""The rules are stored in Spanish and shown in English: nothing that is stored changes, and no rule is left out."""

from __future__ import annotations

import re
import unittest

from talos_trabajadores.gcode_fino import proceso as PR
from talos_trabajadores.gcode_fino import rule_texts as RT

HEADER = {"line_width": "0.42", "outer_wall_line_width": "0.42", "nozzle_diameter": "0.4", "layer_height": "0.2"}
SPANISH = re.compile(r"[áéíóúñ«»]|\b(de|la|el|los|las|que|sin|con|por|del|una|en|se|capas|cordones)\b", re.I)


class RuleTexts(unittest.TestCase):
    def test_every_default_rule_is_shown_in_english(self):
        for header in ({}, HEADER):
            for r in PR.generar(header):
                with self.subTest(rule=r["regla"]):
                    origin = RT.origin_text(r["origen"])
                    self.assertIsNone(SPANISH.search(re.sub(r"= «.*?»", "", origin)), origin)
                    self.assertIsNone(SPANISH.search(RT.unit_text(r["unidad"])), r["unidad"])
        for name, (_, parameter) in PR.DEL_3MF.items():
            self.assertIn(parameter, RT.PARAMETERS, name)

    def test_the_numbers_and_the_warnings_survive(self):
        for r in PR.generar({}):
            shown = RT.origin_text(r["origen"])
            with self.subTest(rule=r["regla"]):
                self.assertEqual(re.findall(r"\d+(?:\.\d+)?", r["origen"].replace(",", ".")),
                                 re.findall(r"\d+(?:\.\d+)?", shown.replace(",", ".")))
                self.assertEqual("sin confirmar por Ale" in r["origen"], "not confirmed by the owner" in shown)
                self.assertEqual("pendiente de recalibrar" in r["origen"], "still to be recalibrated" in shown)

    def test_every_phrase_of_the_table_is_still_written_by_a_rule(self):
        written = "\n".join(r["origen"] for h in ({}, HEADER) for r in PR.generar(h))
        self.assertEqual([p for p in RT.ORIGINS if p not in written], [])
        self.assertEqual(set(RT.UNITS), {r["unidad"] for r in PR.generar({})} - {"mm"})

    def test_an_origin_written_by_a_person_is_shown_as_it_is(self):
        self.assertEqual(RT.origin_text("medido por mí con tres probetas"), "medido por mí con tres probetas")


if __name__ == "__main__":
    unittest.main()
