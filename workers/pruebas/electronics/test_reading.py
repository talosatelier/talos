"""The reader takes a design whole or not at all, says where it is wrong, and agrees with the schema."""
import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator

from talos_trabajadores.comun import demostracion as D
from talos_trabajadores.electronics import library, reading

from .bench import Bench

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "electronics" / "design.schema.json").read_text(encoding="utf-8"))


def small():
    """The least that has one of everything."""
    text = {"en": "a", "es": "a"}
    c = {"part": "adafruit-4754-bno085", "label": text, "position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "body": None}
    return {"format": "talos-electronics/1", "id": "mine", "name": text, "description": text, "built": False, "assembly": None,
            "components": [{"id": "a", **c, "settings": {"i2c_address": 0x4A, "colour": "green", "weight": 1.5}}, {"id": "b", **copy.deepcopy(c), "settings": {}}],
            "nets": [{"id": "n", "name": "3V3", "function": "power", "voltage_v": 3.3, "pins": ["a:JP1.1", "b:JP1.1"]}],
            "cables": [{"id": "k", "name": text, "function": "i2c", "twisted": False}],
            "wires": [{"id": "w", "net": "n", "from": "a:JP1.1", "to": "b:JP1.1", "cable": "k", "awg": 26, "colour": "#ff0000", "d_mm": 1.3, "path_mm": [[0, 0, 0], [1, 2, 3]]}]}


def put(x, path, value):
    """The design with something else in a place: `None` as the last step of the path adds to a list."""
    x = copy.deepcopy(x)
    at = x
    for step in path[:-1]:
        at = at[step]
    if value is KeyError:
        del at[path[-1]]
    elif path[-1] is None:
        at.append(value)
    else:
        at[path[-1]] = value
    return x


# (path, what goes there, where it says that it is wrong)
SHAPE = [
    (["extra"], 1, "extra"), (["built"], KeyError, "built"), (["built"], 0, "built"), (["format"], "talos-electronics/2", "format"),
    (["id"], "../mine", "id"), (["name"], "a", "name"), (["name", "es"], KeyError, "name.es"), (["name", "en"], "", "name.en"),
    (["assembly"], 3, "assembly"), (["components"], {}, "components"), (["components", 0, "id"], "a b", "components[0].id"),
    (["components", 0, "id"], "a:b", "components[0].id"), (["components", 0, "position_mm"], [0, 0], "components[0].position_mm"),
    (["components", 0, "position_mm", 1], "0", "components[0].position_mm[1]"), (["components", 0, "position_mm", 1], True, "components[0].position_mm[1]"),
    (["components", 0, "position_mm", 1], 1e9, "components[0].position_mm[1]"), (["components", 0, "settings"], [], "components[0].settings"),
    (["components", 0, "settings", "can_id"], 1.5, "components[0].settings.can_id"), (["components", 0, "settings", "can_id"], -1, "components[0].settings.can_id"),
    (["components", 0, "settings", "servo_id"], 254, "components[0].settings.servo_id"), (["components", 0, "settings", "servo_id"], "1", "components[0].settings.servo_id"),
    (["components", 0, "settings", "can_termination"], "yes", "components[0].settings.can_termination"),
    (["components", 0, "settings", "max_power_w"], 0, "components[0].settings.max_power_w"), (["components", 0, "settings", "other"], None, "components[0].settings.other"),
    (["components", 0, "settings", "max_phase_a"], 0, "components[0].settings.max_phase_a"),
    (["components", 0, "settings", "other"], "a" * 201, "components[0].settings.other"), (["components", 0, "settings", "other"], [1], "components[0].settings.other"),
    (["nets", 0, "function"], "gnd", "nets[0].function"), (["nets", 0, "voltage_v"], "3.3", "nets[0].voltage_v"), (["nets", 0, "pins", 0], "JP1.1", "nets[0].pins[0]"),
    (["nets", 0, "pins", None], "a:JP1.1", "nets[0].pins[2]"), (["cables", 0, "twisted"], None, "cables[0].twisted"), (["wires", 0, "awg"], 26.5, "wires[0].awg"),
    (["wires", 0, "awg"], 51, "wires[0].awg"), (["wires", 0, "colour"], "red", "wires[0].colour"), (["wires", 0, "d_mm"], 0, "wires[0].d_mm"),
    (["wires", 0, "path_mm"], [[0, 0, 0]], "wires[0].path_mm"), (["wires", 0, "from"], KeyError, "wires[0].from"), (["wires", 0, "to"], "b:", "wires[0].to")]
# What only the reader sees: the schema cannot say it.
MEANING = [
    (["id"], "another", "id"), (["components", 1, "id"], "a", "components[1]"), (["nets", None], {"id": "n", "name": "x", "function": "power", "voltage_v": None, "pins": []}, "nets[1]"),
    (["components", 0, "rotation", 0], [2, 0, 0], "components[0].rotation"), (["components", 0, "rotation", 0], [-1, 0, 0], "components[0].rotation"),
    (["components", 0, "settings", "i2c_address"], 0x29, "components[0].settings.i2c_address"), (["nets", 0, "pins", 0], "c:JP1.1", "nets[0].pins[0]"),
    (["nets", 0, "pins", 0], "a:JP1.99", "nets[0].pins[0]"), (["wires", 0, "net"], "m", "wires[0].net"), (["wires", 0, "cable"], "z", "wires[0].cable"),
    (["wires", 0, "to"], "b:JP9.1", "wires[0].to"), (["wires", 0, "path_mm", 0, 0], float("nan"), "wires[0].path_mm[0][0]"),
    (["wires", 0, "path_mm", 0, 0], float("inf"), "wires[0].path_mm[0][0]"), (["nets", 0, "name"], "\U0001F916" * 51, "nets[0].name"),
    (["\ud800"], 1, "\ufffd"), (["wires", 0, "d_mm"], 10**400, "wires[0].d_mm"), (["components", 0, "settings", "can_id"], 10**400, "components[0].settings.can_id")]


class Reading(unittest.TestCase):
    def setUp(self):
        self.schema = Draft202012Validator(SCHEMA)

    def read(self, x, ident="mine"):
        return reading.design(x, library.parts().get, ident)

    def wrong(self, x):
        with self.assertRaises(D.Fallo) as e:
            self.read(x)
        return e.exception

    def test_a_line_break_is_said_to_be_one(self):
        """It said that a text of up to 2000 characters was needed, and an agent cut one of 1347 twice before it looked at the program."""
        for bad in ("a\nb", "a\tb", "\r"):
            with self.assertRaises(D.Fallo) as e:
                reading.design(put(small(), ["description"], {"en": bad, "es": "a"}), library.parts().get, "mine")
            self.assertIn("description.en", str(e.exception))
            self.assertIn("line break", str(e.exception))
        with self.assertRaises(D.Fallo) as e:
            reading.design(put(small(), ["description"], {"en": "a" * 2001, "es": "a"}), library.parts().get, "mine")
        self.assertIn("up to 2000 characters", str(e.exception))

    def test_what_is_right_comes_out_as_it_went_in(self):
        self.assertEqual(self.read(small()), small())
        self.assertTrue(self.schema.is_valid(small()))
        biped = Bench().design
        self.assertEqual(self.read(json.loads(json.dumps(biped)), "foc_biped"), json.loads(json.dumps(biped)))

    def test_what_is_badly_shaped_says_where_and_the_schema_agrees(self):
        for path, value, where in SHAPE:
            x = put(small(), path, value)
            with self.subTest(path=path, value=value):
                e = self.wrong(x)
                self.assertEqual(e.codigo, "design_unreadable")
                self.assertIn(f"«{where}»", e.text["en"])
                self.assertIn(f"«{where}»", e.text["es"])
                self.assertFalse(self.schema.is_valid(x))

    def test_what_makes_no_sense_says_where(self):
        for path, value, where in MEANING:
            with self.subTest(path=path, value=value):
                e = self.wrong(put(small(), path, value))
                self.assertEqual(e.codigo, "design_unreadable")
                self.assertIn(f"«{where}»", e.text["en"])
                e.text["en"].encode("utf-8")                        # it can be said, whatever it quotes

    def test_the_components_have_a_limit_of_pins(self):
        x = small()
        self.read(x)
        pins = 2 * len(library.parts()["adafruit-4754-bno085"]["pins"])
        with mock.patch.object(reading, "MOST_PINS", pins):
            self.read(x)
        with mock.patch.object(reading, "MOST_PINS", pins - 1):
            self.assertEqual(self.wrong(x).codigo, "too_big")

    def test_the_lines_have_a_limit_of_pins(self):
        """Twice those there are: a pin in two lines is a fault that the rules say, and all of them in all the lines would never end."""
        x = small()
        parts = library.parts()
        pins = [f"{c['id']}:{p['id']}" for c in x["components"] for p in parts[c["part"]]["pins"]]
        with mock.patch.object(reading, "MOST_PINS", len(pins)):
            x["wires"], line = [], {**x["nets"][0], "pins": pins}
            x["nets"] = [{**line, "id": f"n{i}"} for i in range(2)]
            self.read(x)
            x["nets"].append({**line, "id": "n2", "pins": pins[:1]})
            self.assertEqual(self.wrong(x).codigo, "too_big")

    def test_the_wires_have_a_limit_of_points(self):
        x = small()
        points = sum(len(w["path_mm"]) for w in x["wires"])
        with mock.patch.object(reading, "MOST_POINTS", points):
            self.read(x)
        with mock.patch.object(reading, "MOST_POINTS", points - 1):
            self.assertEqual(self.wrong(x).codigo, "too_big")

    def test_a_part_that_is_not_there(self):
        e = self.wrong(put(small(), ["components", 1, "part"], "moteus-x9"))
        self.assertEqual(e.codigo, "unknown_part")
        self.assertIn("components[1]", e.text["en"])

    def test_the_switch_of_a_board_is_on_or_off(self):
        """And what raises a limit of its pins, on or not: «off», in letters, would be taken for on."""
        parts = {**library.parts()}
        parts["adafruit-4754-bno085"] = {**parts["adafruit-4754-bno085"], "own_switches": [{"id": "SW1", "pins": ["JP1.1", "JP1.2"]}], "shared_limits": [
            {"id": "all", "name": {"en": "a", "es": "a"}, "pins": ["JP1.2"], "max_a": {"value": 1, "origin": "measured"},
             "raised": {"setting": "more", "max_a": {"value": 2, "origin": "measured"}}}]}
        for key in ("SW1", "more"):
            for value, right in ((True, True), (False, True), ("off", False), (0, False)):
                x = put(small(), ["components", 0, "settings", key], value)
                with self.subTest(key, value=value):
                    if right:
                        self.assertEqual(reading.design(x, parts.get, "mine"), x)
                        continue
                    with self.assertRaises(D.Fallo) as e:
                        reading.design(x, parts.get, "mine")
                    self.assertIn(f"«components[0].settings.{key}»", e.exception.text["en"])

    def test_a_wire_of_kilometres_is_a_mistake_and_says_which(self):
        """The page does not take one of 1700 km, and showed nothing of the design."""
        x = put(small(), ["wires", 0, "path_mm"], [[-1e5, 0, 0], [1e5, 0, 0]] * 2)
        self.read(x)                                                # 600 m: strange, and it can be
        x["wires"][0]["path_mm"] *= 2500
        self.assertIn("«wires[0].path_mm»", self.wrong(x).text["en"])

    def test_the_mark_that_some_editors_leave_at_the_start_is_not_an_error(self):
        self.assertEqual(reading.parsed(b"\xef\xbb\xbf" + json.dumps(small()).encode("utf-8")), small())

    def test_what_is_not_an_object(self):
        for x in (None, [], "a", 3):
            self.assertEqual(self.wrong(x).codigo, "design_unreadable")

    def test_the_bytes(self):
        for data in (b"", b"{", b"\xff\xfe", b"[" * 200_000, b'{"id": 1, "id": 2}'):
            with self.subTest(data[:20]), self.assertRaises(D.Fallo) as e:
                reading.parsed(data)
            self.assertEqual(e.exception.codigo, "design_unreadable")
        with self.assertRaises(D.Fallo) as e:
            reading.parsed(b" " * (reading.MOST_BYTES + 1))
        self.assertEqual(e.exception.codigo, "too_big")

    def test_the_request(self):
        good = {"do": "open", "design": {"source": "example", "id": "foc_biped"}}
        self.assertEqual(reading.request(json.dumps(good)), ("example", "foc_biped"))
        for bad in ("", "[]", "{}", '{"do": "open"}', json.dumps({**good, "do": "close"}), json.dumps({**good, "more": 1}),
                    json.dumps({"do": "open", "design": {"source": "disk", "id": "a"}}), json.dumps({"do": "open", "design": {"source": "project", "id": "../a"}}),
                    json.dumps({"do": "open", "design": {"source": "project", "id": "a/b"}}), json.dumps({"do": "open", "design": {"source": "project", "id": 3}})):
            with self.subTest(bad), self.assertRaises(D.PeticionMala) as e:
                reading.request(bad)
            self.assertEqual(e.exception.codigo, "bad_request")


if __name__ == "__main__":
    unittest.main()
