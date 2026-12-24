"""What `simula` says when it goes well is quoted in its receipt and in its declaration, and it is not what `holds` says: one
looks at the motors and the pose; the other, at whether the parts break. If one side is reworded and the other is not, this fails."""

from __future__ import annotations

import json
import re
import types
import unittest

from talos_trabajadores.aguanta import CODIGOS as OF_AGUANTA
from talos_trabajadores.simula import CODIGOS, recibo

from . import _comun as C

SAYS = "the motors hold the pose"


class TheMotorsHoldThePose(unittest.TestCase):
    def test_the_messages_the_receipt_and_the_declaration_say_it_with_the_same_words(self):
        for code in ("low_torque_margin", "enough_torque_unverified"):
            self.assertTrue(CODIGOS[code][1].lower().startswith(SAYS), CODIGOS[code][1])
        self.assertIn("cannot hold the pose", CODIGOS["not_enough_torque"][1])
        asked = types.SimpleNamespace(margen_minimo=None, paso_grados=None)
        for where, text in (("does_not_cover", " ".join(recibo.NO_CUBRE)),
                            ("thresholds", json.dumps(recibo.umbrales(asked, None), ensure_ascii=False)),
                            ("declaration", json.dumps(C.DECLARACION, ensure_ascii=False))):
            with self.subTest(where):
                quoted = {q for q in re.findall(r"“([^”]*)”", text) if "hold" in q}
                self.assertEqual({SAYS}, quoted)

    def test_it_is_not_what_aguanta_says(self):
        for code, (_, message, _) in CODIGOS.items():
            self.assertNotRegex(message.lower(), r"\bit holds\b|does not hold", code)
        self.assertTrue(OF_AGUANTA["holds"][1].startswith("It holds"))


if __name__ == "__main__":
    unittest.main()
