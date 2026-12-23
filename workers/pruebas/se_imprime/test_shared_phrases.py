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
    lam = {"ajustes": {"diferencias": [], "sin_causa": []}, "avisos": []}
    return OP._codigos({"lam": lam, "res": {"mensaje": message, "puerta": {}}, "resumen": None})[0]


class SharedPhrases(unittest.TestCase):
    def test_unknown_line_types_reach_their_own_code(self):
        with self.assertRaises(NoEvaluable) as e:
            lectura.validar_etiquetas("; FEATURE: Outer wall\n; FEATURE: Odd one\n", {}, [])
        with mock.patch.object(analisis, "leer_laminado", side_effect=e.exception):
            message = analisis.analizar("does-not-matter.3mf", [])["mensaje"]
        self.assertEqual(codes_of_a_stopped_analysis(message), {"tipo_de_linea_desconocido": {"tipo": "“Odd one”"}})

    def test_the_prefix_of_a_stopped_analysis_is_removed(self):
        for error, start in ((NoEvaluable("some reason"), "some reason"), (ValueError("some reason"), "unexpected")):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.object(analisis, "leer_laminado", side_effect=error):
                message = analisis.analizar("does-not-matter.3mf", [])["mensaje"]
                que = codes_of_a_stopped_analysis(message)["comprobacion_sin_mirar"]["que"]
                self.assertTrue(que.startswith(start), que)

    def test_a_part_off_the_bed_gives_only_the_reason(self):
        with tempfile.TemporaryDirectory() as t:
            stl = LC.stl_caja(Path(t) / "part.stl", 0, 0, -2, 10, 10, 10)
            cfg = {"printable_area": ["0x0", "200x0", "200x200", "0x200"], "printable_height": "200"}
            with self.assertRaises(LE.PiezaNoApoya) as e:
                LP.caja_en_cama(cfg, [("part", stl)], np.array([50.0, 50.0, 0.0]))
        with mock.patch.object(OP, "_cama", return_value=None):
            stop = OP._parada_del_laminado(e.exception, None, None, {})
        self.assertEqual(stop.codigo, "pieza_no_apoya")
        self.assertTrue(stop.valores["motivo"].startswith("the lowest point is at z = −2.00 mm"), stop.valores)

    def test_a_rejected_change_names_its_key(self):
        cfg = {"layer_height": "0.2", "speeds": ["1", "2"]}
        rejected = [({"layer_height": "abc"}, ()), ({"speeds": "1,2,3"}, ()), ({"layer_height": "1" * 2_000_000}, ()),
                    ({"speeds": ["1"] * 100_000}, ()), ({"layer_height": "0.3"}, ("layer_height",))]
        for changes, fixed in rejected:
            key = next(iter(changes))
            with self.subTest(key=key, fixed=fixed), self.assertRaises(LE.CambioInvalido) as e:
                LP.aplicar_cambios(cfg, changes, fixed)
            stop = OP._parada_del_laminado(e.exception, types.SimpleNamespace(cambios=changes), None, {})
            self.assertEqual((stop.codigo, stop.valores["clave"]), ("cambio_invalido", key), str(e.exception))

    def test_a_value_that_is_not_in_the_header_is_never_said_to_come_from_it(self):
        names = ("capas_pata_elefante", "ancho_hueco_ruido", "simplifica_contorno", "largo_hueco_ruido",
                 "desplazamiento_extrusor")

        def sources(**more):
            u, _ = umbrales.umbrales({**HEADER, **more}, {})
            return {k: v["origen"] for k, v in SR.umbrales({"umbrales": {k: u[k] for k in names}}, None).items()}
        self.assertEqual(sources(), dict.fromkeys(names, "decision_herramienta"))
        self.assertEqual(sources(elefant_foot_compensation_layers="x")["capas_pata_elefante"], "decision_herramienta")
        self.assertEqual(sources(elefant_foot_compensation_layers="1", resolution="0.012", extruder_offset="0x0"),
                         {k: SR.ORIGEN_DEL_ANALISIS[k] for k in names})

    def test_with_an_stl_the_limits_do_not_talk_about_a_step(self):
        scope = MR.alcance("part.stl", {"ruta": "part.stl"}, None, "medido_sin_masa", True, es_stl=True)
        self.assertFalse([x for x in scope["no_cubre"] if "STEP" in x], scope["no_cubre"])

    def test_the_stored_states_of_a_relaxed_rule_are_written_in_english(self):
        for reasons in (["geometría"], ["proceso", "ajustes de laminado"], ["geometría", "proceso", "otro valor"]):
            stored = f"aceptada caducada ({' y '.join(reasons)})"
            self.assertTrue(PC._en(stored).startswith("accepted but expired ("), PC._en(stored))
        for stored in ("sin aceptar", "aceptada", PC.NO_EVALUABLE_PARCIAL, "más exigente", "relajada", "opción"):
            self.assertNotEqual(PC._en(stored), stored)


if __name__ == "__main__":
    unittest.main()
