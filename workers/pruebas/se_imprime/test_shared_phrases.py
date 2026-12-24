"""Code that decides by how a text starts, or by what it contains: `se_imprime` and `medir` read phrases written by
`gcode_fino`, `laminado` and their own lists. If the writer and the reader drift apart nothing crashes: the receipt just
gets another code or a wrong source. Here each phrase comes from its real writer and goes through its real reader, so
changing only one of the two fails."""

from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from laminado import _comun as LC
from talos_trabajadores.gcode_fino import analisis, lectura, umbrales
from talos_trabajadores.gcode_fino import proceso as PR
from talos_trabajadores.gcode_fino.lectura import NoEvaluable
from talos_trabajadores.laminado import errores as LE
from talos_trabajadores.laminado import proyecto as LP
from talos_trabajadores.medir import recibo as MR
from talos_trabajadores.puerta import comun as PC
from talos_trabajadores.se_imprime import operacion as OP
from talos_trabajadores.se_imprime import recibo as SR

HEADER = {"nozzle_diameter": "0.4", "line_width": "0.42", "outer_wall_line_width": "0.42", "min_bead_width": "85%"}


def codes_of_a_stopped_analysis(message: str) -> dict:
    """What `se_imprime` decides with the message of an analysis that stopped before looking at any layer."""
    lam = {"settings": {"differences": [], "unexplained": []}, "warnings": []}
    return OP._codigos({"lam": lam, "res": {"message": message, "gate": {}}, "summary": None})[0]


class SharedPhrases(unittest.TestCase):
    def test_unknown_line_types_reach_their_own_code(self):
        with self.assertRaises(NoEvaluable) as e:
            lectura.validar_etiquetas("; FEATURE: Outer wall\n; FEATURE: Odd one\n", {}, [])
        with mock.patch.object(analisis, "leer_laminado", side_effect=e.exception):
            message = analisis.analizar("does-not-matter.3mf", [])["message"]
        self.assertEqual(codes_of_a_stopped_analysis(message), {"unknown_line_type": {"type": "“Odd one”"}})

    def test_the_prefix_of_a_stopped_analysis_is_removed(self):
        for error, start in ((NoEvaluable("some reason"), "some reason"), (ValueError("some reason"), "unexpected")):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.object(analisis, "leer_laminado", side_effect=error):
                message = analisis.analizar("does-not-matter.3mf", [])["message"]
                que = codes_of_a_stopped_analysis(message)["check_not_done"]["what"]
                self.assertTrue(que.startswith(start), que)

    def test_a_part_off_the_bed_gives_only_the_reason(self):
        with tempfile.TemporaryDirectory() as t:
            stl = LC.stl_caja(Path(t) / "part.stl", 0, 0, -2, 10, 10, 10)
            cfg = {"printable_area": ["0x0", "200x0", "200x200", "0x200"], "printable_height": "200"}
            with self.assertRaises(LE.PiezaNoApoya) as e:
                LP.caja_en_cama(cfg, [("part", stl)], np.array([50.0, 50.0, 0.0]))
        with mock.patch.object(OP, "_cama", return_value=None):
            stop = OP._parada_del_laminado(e.exception, None, None, {})
        self.assertEqual(stop.codigo, "part_not_on_bed")
        self.assertTrue(stop.valores["reason"].startswith("the lowest point is at z = −2.00 mm"), stop.valores)

    def test_a_rejected_change_names_its_key(self):
        cfg = {"layer_height": "0.2", "speeds": ["1", "2"]}
        rejected = [({"layer_height": "abc"}, ()), ({"speeds": "1,2,3"}, ()), ({"layer_height": "1" * 2_000_000}, ()),
                    ({"speeds": ["1"] * 100_000}, ()), ({"layer_height": "0.3"}, ("layer_height",))]
        for changes, fixed in rejected:
            key = next(iter(changes))
            with self.subTest(key=key, fixed=fixed), self.assertRaises(LE.CambioInvalido) as e:
                LP.aplicar_cambios(cfg, changes, fixed)
            stop = OP._parada_del_laminado(e.exception, types.SimpleNamespace(cambios=changes), None, {})
            self.assertEqual((stop.codigo, stop.valores["key"]), ("invalid_override", key), str(e.exception))

    def test_a_value_that_is_not_in_the_header_is_never_said_to_come_from_it(self):
        names = ("elephant_foot_layers", "noise_gap_width", "simplify_outline", "noise_gap_length",
                 "extruder_offset")

        def sources(**more):
            u, _ = umbrales.umbrales({**HEADER, **more}, {})
            return {k: v["origin"] for k, v in SR.umbrales({"thresholds": {k: u[k] for k in names}}, None).items()}
        self.assertEqual(sources(), dict.fromkeys(names, "tool_decision"))
        self.assertEqual(sources(elefant_foot_compensation_layers="x")["elephant_foot_layers"], "tool_decision")
        self.assertEqual(sources(elefant_foot_compensation_layers="1", resolution="0.012", extruder_offset="0x0"),
                         {k: SR.ORIGEN_DEL_ANALISIS[k] for k in names})

    def test_with_an_stl_the_limits_do_not_talk_about_a_step(self):
        scope = MR.alcance("part.stl", {"path": "part.stl"}, None, "measured_without_mass", True, es_stl=True)
        self.assertFalse([x for x in scope["does_not_cover"] if "STEP" in x], scope["does_not_cover"])

    def test_what_is_stored_about_a_changed_rule_is_in_english(self):
        rules = [{**r, "value": {"min_gap": 0.3, "wall_min_lines": 4}.get(r["rule"], r["value"])} for r in PR.generar(HEADER)]
        changed = {c["rule"]: (c["direction"], c["source"]) for c in PR.cambiadas(rules, HEADER, [{"rule": "min_gap"}])}
        self.assertEqual(changed, {"min_gap": ("relaxed", "option"), "wall_min_lines": ("stricter", "process.json")})
        self.assertEqual(PC.NO_EVALUABLE_PARCIAL, "not evaluable (partial analysis)")


if __name__ == "__main__":
    unittest.main()
