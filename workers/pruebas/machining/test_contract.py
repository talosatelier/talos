"""model.py and the schemas of contracts/machining say the same."""
import json
import re
import unittest
from dataclasses import MISSING, fields
from pathlib import Path

from talos_trabajadores.machining import model as M

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts" / "machining"
SHARED = ("Text", "PartRef", "Machine", "Tool", "Stock", "Request", "Hole", "DirectionView", "Features", "Notice", "Setup", "Operation", "Check")


def snake(name: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower()


class Contract(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((CONTRACTS / "plan.schema.json").read_text(encoding="utf-8"))
        self.request = json.loads((CONTRACTS / "request.schema.json").read_text(encoding="utf-8"))

    def test_same_fields_and_same_required(self):
        for name in SHARED:
            with self.subTest(name):
                cls, schema = getattr(M, name), self.plan["$defs"][snake(name)]
                self.assertEqual(set(schema["properties"]), {f.name for f in fields(cls)})
                self.assertEqual(set(schema["required"]), {f.name for f in fields(cls) if f.default is MISSING and f.default_factory is MISSING})
                self.assertFalse(schema["additionalProperties"])

    def test_both_schemas_share_definitions(self):
        for name, schema in self.request["$defs"].items():
            with self.subTest(name):
                self.assertEqual(schema, self.plan["$defs"][name])

    def test_same_lists(self):
        defs = self.plan["$defs"]
        self.assertEqual(defs["operation"]["properties"]["kind"]["enum"], list(M.OP_KINDS))
        self.assertEqual(defs["tool"]["properties"]["kind"]["enum"], list(M.TOOL_KINDS))
        self.assertEqual(defs["machine"]["properties"]["controller"]["enum"], list(M.CONTROLLERS))
        self.assertEqual(defs["request"]["properties"]["material"]["enum"], list(M.MATERIALS))


if __name__ == "__main__":
    unittest.main()
