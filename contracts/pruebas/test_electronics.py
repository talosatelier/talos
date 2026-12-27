"""The schemas of contracts/electronics and `app/src/electronics/types.ts` say the same, and the parts of the library are as they say.

    python3 -m unittest discover -s contracts/pruebas -v
"""
import copy
import json
import re
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts" / "electronics"
TYPES = ROOT / "app" / "src" / "electronics" / "types.ts"
LIBRARY = ROOT / "workers" / "talos_trabajadores" / "electronics" / "library"


def schema(name: str) -> dict:
    return json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8"))


def types() -> dict:
    """interface → {field: (whether it may be missing, its type)}, of the top level of each one; and type → what it is."""
    text = re.sub(r"/\*.*?\*/", "", TYPES.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"(?m)//.*$", "", text)
    found = {}
    for m in re.finditer(r"export interface (\w+) \{", text):
        depth, i, fields, piece = 1, m.end(), {}, ""
        while depth:
            c = text[i]
            depth += (c in "{[(") - (c in "}])")
            if depth and not (depth == 1 and c in ";\n"):
                piece += c
            elif piece.strip():
                name, kind = piece.split(":", 1)
                fields[name.strip().rstrip("?")] = (name.strip().endswith("?"), kind.strip())
                piece = ""
            i += 1
        found[m[1]] = fields
    for m in re.finditer(r"export type (\w+) =((?:.(?!\n\n|\nexport))*.)", text, flags=re.S):
        found[m[1]] = m[2].strip()
    return found


def words(union: str) -> set:
    return set(re.findall(r"'([^']*)'", union))


def body(s: dict) -> dict:
    """The object of something that may also be null."""
    return next(x for x in s["anyOf"] if x.get("type") == "object") if "anyOf" in s else s


class SameAsTheTypes(unittest.TestCase):
    def setUp(self):
        self.types, self.design, self.part, self.opened = types(), schema("design"), schema("part"), schema("opened")

    def places(self):
        d, p, o = self.design, self.part, self.opened
        return {"Design": d, "Component": d["$defs"]["component"], "Net": d["$defs"]["net"], "Wire": d["$defs"]["wire"], "Part": p, "Figure": p["$defs"]["figure"],
                "AtTemperature": p["properties"]["electrical"]["properties"]["max_a_at"]["items"], "Pin": p["$defs"]["pin"], "Placed": p["$defs"]["placed"], "Connector": p["$defs"]["connector"], "Device": p["properties"]["devices"]["items"],
                "Link": p["properties"]["links"]["items"], "Source": p["properties"]["sources"]["items"], "Opened": o,
                "Check": o["$defs"]["check"], "Finding": o["$defs"]["check"]["properties"]["findings"]["items"]}

    def test_the_schemas_are_schemas(self):
        for s in (self.design, self.part, self.opened):
            with self.subTest(s["$id"]):
                Draft202012Validator.check_schema(s)

    def test_everything_that_is_written_has_a_limit(self):
        """What a person or an agent writes: each text, each number and each list."""
        def look(s, at):
            if isinstance(s, list):
                for i, x in enumerate(s):
                    look(x, f"{at}[{i}]")
            if not isinstance(s, dict):
                return
            kind = s.get("type")
            kinds = {kind} if isinstance(kind, str) else set(kind or ())
            with self.subTest(at):
                if "string" in kinds:
                    self.assertTrue("maxLength" in s or re.fullmatch(r"\^(?:[^*+\[]|\[[^\]]*\])*\$", s.get("pattern", "")), "a text")
                if kinds & {"number", "integer"}:
                    self.assertTrue("maximum" in s and ("minimum" in s or "exclusiveMinimum" in s), "a number")
                if "array" in kinds:
                    self.assertIn("maxItems", s)
            for k, x in s.items():
                if k not in ("if", "then", "else"):                 # what they say, they say of what is looked at already
                    look(x, f"{at}.{k}")
        for s in (self.design, self.part):
            look(s, s["$id"])

    def test_no_interface_is_left_out(self):
        self.assertEqual({k for k, v in self.types.items() if isinstance(v, dict)}, set(self.places()))

    def test_the_same_fields_and_the_same_needed(self):
        for name, s in self.places().items():
            with self.subTest(name):
                self.assertEqual(set(s["properties"]), set(self.types[name]))
                self.assertEqual(set(s["required"]), {f for f, (loose, _) in self.types[name].items() if not loose})
                self.assertFalse(s["additionalProperties"])

    def test_what_may_be_null_is_the_same(self):
        for name, s in self.places().items():
            for field, (_, kind) in self.types[name].items():
                with self.subTest(f"{name}.{field}"):
                    x = s["properties"][field]
                    null = {"type": "null"} in x.get("anyOf", ()) or "null" in x.get("type", ()) or None in x.get("enum", ())
                    self.assertEqual(null, bool(re.search(r"\| null$", kind)), kind)

    def test_the_same_words(self):
        t, d, p, o = self.types, self.design["$defs"], self.part["$defs"], self.opened["$defs"]["check"]["properties"]
        self.assertEqual(set(d["function"]["enum"]), words(t["Function"]))
        self.assertEqual(set(p["figure"]["properties"]["origin"]["enum"]), words(t["Origin"]))
        self.assertEqual(set(p["pin"]["properties"]["origin"]["enum"]), words(t["Origin"]))
        self.assertEqual(set(p["pin"]["properties"]["type"]["enum"]), words(t["PinType"]))
        self.assertEqual(set(p["pin"]["properties"]["figures_from"]["properties"]), words(t["PinFigure"]))
        self.assertEqual(set(self.part["properties"]["kind"]["enum"]), words(t["Part"]["kind"][1]))
        self.assertEqual(set(p["placed"]["properties"]["side"]["enum"]), words(t["Placed"]["side"][1]))
        self.assertEqual(set(self.part["properties"]["sources"]["items"]["properties"]["kind"]["enum"]), words(t["Source"]["kind"][1]))
        self.assertEqual(set(o["findings"]["items"]["properties"]["level"]["enum"]), words(t["Level"]))
        self.assertEqual(set(o["findings"]["items"]["properties"]["at"]["items"]["properties"]["kind"]["enum"]), words(t["Selection"]))
        self.assertEqual({s["properties"]["kind"]["const"] for s in self.part["properties"]["shapes"]["items"]["oneOf"]}, words(t["Shape"]))
        self.assertEqual({x for x in self.part["properties"]["electrical"]["properties"]["can_termination"]["enum"] if x},
                         words(re.search(r"can_termination:([^\n;]*)", t["Part"]["electrical"][1])[1]))

    def test_the_inner_objects(self):
        def names(kind):
            """The fields of the first object written in a type, without going into those inside it: (all of them, those that may be missing)."""
            flat = kind[kind.index("{") + 1:]
            while re.search(r"\{[^{}]*\}", flat[:flat.rindex("}")] if "}" in flat else flat):
                flat = re.sub(r"\{[^{}]*\}", "·", flat, count=1)
            return set(re.findall(r"(\w+)\??:", flat)), set(re.findall(r"(\w+)\?:", flat))
        t, part = self.types, self.part["properties"]
        said, figure = self.part["$defs"]["said"], self.part["$defs"]["figure"]
        self.assertEqual(set(said["properties"]), set(figure["properties"]) - {"value"})        # `Omit<Figure, 'value'>`
        shared, limits = part["shared_limits"]["items"], t["Part"]["shared_limits"]
        for place, kind in ((part["drawn"], t["Part"]["drawn"]), (body(part["board"]), t["Part"]["board"]), (part["banks"]["items"], t["Part"]["banks"]),
                            (part["electrical"], t["Part"]["electrical"]), (part["conditions"]["items"], t["Part"]["conditions"]), (part["own_switches"]["items"], t["Part"]["own_switches"]),
                            (shared, limits), (shared["properties"]["raised"], ("", "{" + limits[1].split("{", 2)[2])),
                            (self.design["properties"]["cables"]["items"], t["Design"]["cables"]), (self.opened["properties"]["mechanics"]["items"], t["Opened"]["mechanics"])):
            with self.subTest(kind[1][:60]):
                every, loose = names(kind[1])
                self.assertEqual(set(place["properties"]), every)
                self.assertEqual(set(place["required"]), every - loose)

    def test_shared_definitions_are_the_same(self):
        for name in ("text", "function"):
            self.assertEqual(self.design["$defs"][name], self.part["$defs"][name], name)
        self.assertEqual(self.design["$defs"]["text"], self.opened["$defs"]["text"])

    def test_the_program_and_the_page_have_the_rules_both_on_or_both_off(self):
        """With only the page off, the program would go on writing what they find, for any agent to read it out."""
        page = re.findall(r"^export const RULES: boolean = (true|false)$", (CONTRACTS.parents[1] / "app/src/electronics/rules.ts").read_text(encoding="utf-8"), re.M)
        program = re.findall(r"^WITH_RULES = (True|False)$", (LIBRARY.parent / "__init__.py").read_text(encoding="utf-8"), re.M)
        self.assertEqual([x.lower() for x in program], page)
        self.assertEqual(len(page), 1)

    def test_the_readme_names_every_rule_and_no_other(self):
        readme = (CONTRACTS / "README.md").read_text(encoding="utf-8")
        table = readme[readme.index("| Rule |"):readme.index("They are errors")]
        named = {code for row in table.splitlines()[2:] if row for code in re.findall(r"`(\w+)`", row.split("|")[1])}
        self.assertEqual(named, set(self.opened["$defs"]["check"]["properties"]["checked"]["items"]["enum"]))


class Library(unittest.TestCase):
    def setUp(self):
        self.valid = Draft202012Validator(schema("part"))
        self.parts = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(LIBRARY.glob("*.json"))}

    def test_every_part_is_as_its_schema_says(self):
        self.assertGreater(len(self.parts), 10)
        for name, part in self.parts.items():
            with self.subTest(name):
                self.assertEqual([f"{e.json_path}: {e.message}" for e in self.valid.iter_errors(part)], [])
                self.assertEqual(part["id"], name)

    def test_a_figure_without_its_origin_does_not_pass(self):
        part = self.parts["xl330-m288-t"]
        for change in ({"origin": "not_published"}, {"value": None}, {"source": None}, {"origin": "assumed"}):
            broken = copy.deepcopy(part)
            figure = broken["electrical"]["supply_min_v"]
            figure.update(change)
            if figure["source"] is None:
                del figure["source"]
            with self.subTest(change):
                self.assertFalse(self.valid.is_valid(broken))

    def test_packages_and_families_are_in_the_readme(self):
        readme = (CONTRACTS / "README.md").read_text(encoding="utf-8")
        for name, part in self.parts.items():
            used = {c["family"] for c in part["connectors"]} | {q["package"] for q in (part["board"] or {"placed": []})["placed"]}
            with self.subTest(name):
                self.assertEqual({u for u in used if f"`{u}`" not in readme and not re.fullmatch(r"[RC]\d{4}", u)}, set())


if __name__ == "__main__":
    unittest.main()
