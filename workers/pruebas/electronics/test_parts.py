"""A part of the project is read as strictly as a design: what is wrong is said with its file and its place, and one that is taken can be
drawn and checked, however strange it is."""
import contextlib
import copy
import json
import random
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator

from talos_trabajadores.comun import demostracion as D
from talos_trabajadores.electronics import library, reading, rules

from .test_reading import put

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts" / "electronics"
TEXT = {"en": "a", "es": "b"}
VOLTS = {"value": 5, "origin": "source", "source": "sheet", "at": "p. 3, table 2"}
UNKNOWN = {"value": None, "origin": "not_published", "note": "Nobody says it"}


def schema(name):
    return Draft202012Validator(json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8")))


def pin(ident, function="power", kind="passive", **more):
    return {"id": ident, "name": ident, "function": function, "type": kind, "alternates": [], "level_v": None, "max_v": None, "max_a": None, "role": None,
            "needed": False, "origin": "measured", **more}


def board(ident="my-board"):
    """A board of one's own that has one of everything."""
    return json.loads(json.dumps({                                  # so that no two fields are the same object
        "format": "talos-electronic-part/1", "id": ident, "name": "Mine", "maker": "Me", "kind": "mcu_board", "summary": TEXT, "summary_from": [{"source": "sheet", "at": "p. 1"}],
        "conditions": [{"text": TEXT, "source": "sheet", "at": "p. 2"}, {"text": TEXT}],
        "drawn": {"by": "Me", "from": None, "licence": None, "note": TEXT}, "model": None,
        "board": {"outline": [[-10, -5], [10, -5], [10, 5], [-10, 5]], "thickness_mm": 1.6, "colour": "#1f5fa8", "holes": [{"at": [8, 3], "d_mm": 2}],
                  "placed": [{"ref": "U1", "package": "QFN-48", "value": "", "at": [0, 0], "rotation": 90, "side": "top", "size_mm": [7, 7, 0.9]}]},
        "shapes": [{"kind": "box", "at": [0, 0, 1], "size_mm": [1, 2, 3], "radius_mm": 0, "colour": "#ffffff", "metal": False},
                   {"kind": "cylinder", "at": [0, 0, 1], "axis": [0, 0, 1], "d_mm": 2, "length_mm": 3, "colour": "#ffffff", "metal": True}],
        "connectors": [{"id": "J1", "family": "JST-PH", "ways": 2, "rows": 1, "at": [-9, 0, 1], "out": [-1, 0, 0], "along": [0, 1, 0], "pitch_mm": 2},
                       {"id": "J2", "family": "header-2.54", "ways": 4, "rows": 2, "at": [5, 0, 8], "out": [0, 0, 1], "along": [0, 1, 0], "pitch_mm": 2.54},
                       {"id": "J3", "family": "pads", "ways": 2, "rows": 1, "at": [0, -4, 0], "out": [0, 0, 1], "along": [1, 0, 0], "pitch_mm": 7.2, "pad_mm": 4, "hole_mm": 3}],
        "pins": [pin("J1.1", kind="power_in", needed=True, max_v=6, abs_max_v=7, max_a=2, peak_a=4, source="sheet", at="p. 4, figure 1", condition=TEXT,
                     figures_from={"max_v": {"origin": "assumed", "note": "By eye"}, "abs_max_v": {"origin": "source", "source": "sheet", "at": "p. 4"},
                                   "peak_a": {"origin": "source", "source": "sheet", "at": "p. 5", "condition": TEXT}}), pin("J1.2", "ground"), pin("J2.1", "i2c", "bidir", role="sda", level_v=3.3),
                 pin("J2.2", "i2c", "out", role="scl"), pin("J2.3", kind="power_out", level_v=3.3, max_a=0.5), pin("J2.4", "ground"), pin("J3.1", "ground"), pin("J3.2")],
        "banks": [{"name": TEXT, "left": ["J1.1", "J1.2", "J3.1", "J3.2"], "right": ["J2.1", "J2.2", "J2.3", "J2.4"], "verified": True}],
        "devices": [{"id": "U1", "name": "Chip", "kind": "mcu", "pins": [pin("U1.PA0", "i2c", "bidir", alternates=["ADC1"], figures_from={"alternates": {"origin": "source", "source": "sheet"}}), pin("U1.PA1", "i2c", "out", source="sheet")]}],
        "links": [{"id": "sda", "function": "i2c", "level_v": 3.3, "pins": ["J2.1", "U1.PA0"]}, {"id": "gnd", "function": "ground", "level_v": 0, "pins": ["J1.2", "J2.4"]},
                  {"id": "diode", "function": "power", "level_v": None, "pins": ["J1.1", "J2.3"], "one_way": True}],
        "own_switches": [{"id": "SW1", "pins": ["J1.1", "J2.3"]}],
        "shared_limits": [{"id": "outs", "name": TEXT, "pins": ["J2.3"], "max_a": VOLTS, "raised": {"setting": "more", "max_a": {"value": 8, "origin": "measured"}}}],
        "electrical": {"supply_min_v": {**VOLTS, "condition": TEXT}, "supply_max_v": {"value": 6, "origin": "measured"}, "supply_abs_max_v": UNKNOWN, "typical_a": UNKNOWN,
                       "max_a": {"value": 0.3, "origin": "assumed", "note": "By eye"}, "can_termination": "fixed",
                       "max_a_at": [{"temp_c": 20, "value": 0.27, "source": "sheet", "at": "p. 3"}, {"temp_c": 65, "value": 0.23}],
                       "can_termination_from": {"origin": "source", "source": "sheet", "at": "p. 6"}, "cuts_itself": False, "cuts_itself_from": {"origin": "source", "source": "sheet", "at": "p. 7"},
                       "i2c": {"default_address": 74, "addresses": [74, 75], "pullup_ohm": 4700}},
        "sources": [{"id": "sheet", "title": "Datasheet", "url": "https://example.com/a.pdf", "read": "2026-12-25", "revision": "Rev. 7", "kind": "maker"}]}))


J1, U1 = ["connectors", 0], ["devices", 0]
# (path, what goes there, where it says that it is wrong): what the schema stops too
SHAPE = [
    (["extra"], 1, "extra"), (["banks"], KeyError, "banks"), (["format"], "talos-electronic-part/2", "format"), (["id"], "../a", "id"), (["name"], "", "name"),
    (["maker"], None, "maker"), (["kind"], "toaster", "kind"), (["summary", "es"], KeyError, "summary.es"), (["drawn", "by"], "", "drawn.by"),
    (["drawn", "from"], 3, "drawn.from"), (["drawn", "note"], "a", "drawn.note"), (["model"], "../../etc/passwd", "model"), (["board"], [], "board"),
    (["board", "outline"], [[0, 0], [1, 0]], "board.outline"), (["board", "outline", 0], [0], "board.outline[0]"), (["board", "outline", 0, 0], 1e9, "board.outline[0][0]"),
    (["board", "thickness_mm"], 0, "board.thickness_mm"), (["board", "colour"], "blue", "board.colour"), (["board", "holes", 0, "d_mm"], -1, "board.holes[0].d_mm"),
    (["board", "placed", 0, "side"], "left", "board.placed[0].side"), (["board", "placed", 0, "size_mm"], [1, 1], "board.placed[0].size_mm"),
    (["board", "placed", 0, "rotation"], "90", "board.placed[0].rotation"), (["shapes", 0, "kind"], "cone", "shapes[0].kind"), (["shapes", 0, "kind"], [], "shapes[0].kind"),
    (["shapes", 0], "box", "shapes[0]"), (["shapes", 0, "axis"], [0, 0, 1], "shapes[0].axis"), (["shapes", 1, "axis"], KeyError, "shapes[1].axis"),
    (["shapes", 1, "d_mm"], 0, "shapes[1].d_mm"), (["shapes", 0, "metal"], 1, "shapes[0].metal"), (["shapes", 0, "radius_mm"], -1, "shapes[0].radius_mm"),
    ([*J1, "ways"], 0, "connectors[0].ways"), ([*J1, "ways"], 1.5, "connectors[0].ways"), ([*J1, "rows"], 3, "connectors[0].rows"), ([*J1, "id"], "", "connectors[0].id"),
    ([*J1, "at"], [0, 0], "connectors[0].at"), ([*J1, "pitch_mm"], -1, "connectors[0].pitch_mm"), ([*J1, "rows"], KeyError, "connectors[0].rows"),
    (["pins", 3, "type"], "output", "pins[3].type"), (["pins", 3, "function"], "gnd", "pins[3].function"), (["pins", 3, "role"], "clock", "pins[3].role"),
    (["pins", 3, "id"], "J2 2", "pins[3].id"), (["pins", 3, "id"], "J2:2", "pins[3].id"), (["pins", 3, "id"], "J2." + "1" * 60, "pins[3].id"),
    (["pins", 3, "level_v"], "3.3", "pins[3].level_v"), (["pins", 3, "max_a"], True, "pins[3].max_a"), (["pins", 3, "needed"], None, "pins[3].needed"),
    (["pins", 3, "origin"], "me", "pins[3].origin"), (["pins", 3, "alternates"], [""], "pins[3].alternates[0]"), (["pins", 3, "alternates"], KeyError, "pins[3].alternates"),
    (["pins", 3, "source"], None, "pins[3].source"), (["banks", 0, "verified"], "no", "banks[0].verified"), (["banks", 0, "left"], "J1.1", "banks[0].left"),
    ([*U1, "pins", 0, "type"], "x", "devices[0].pins[0].type"), ([*U1, "name"], "", "devices[0].name"), (["links", 0, "pins"], ["J2.1"], "links[0].pins"),
    (["links", 0, "function"], "x", "links[0].function"), (["links", 0, "level_v"], [], "links[0].level_v"), (["electrical", "max_a"], 3, "electrical.max_a"),
    (["electrical", "max_a", "note"], KeyError, "electrical.max_a.note"), (["electrical", "max_a", "value"], None, "electrical.max_a.value"),
    (["electrical", "typical_a", "value"], 1, "electrical.typical_a.value"), (["electrical", "supply_min_v", "source"], KeyError, "electrical.supply_min_v.source"),
    (["electrical", "supply_min_v", "by"], "me", "electrical.supply_min_v.by"), (["electrical", "can_termination"], "yes", "electrical.can_termination"),
    (["electrical", "i2c", "addresses", 0], 200, "electrical.i2c.addresses[0]"), (["electrical", "i2c", "default_address"], "0x4A", "electrical.i2c.default_address"),
    (["electrical", "i2c", "pullup_ohm"], 0, "electrical.i2c.pullup_ohm"), (["sources", 0, "url"], "javascript:alert(1)", "sources[0].url"),
    (["sources", 0, "url"], "file:///etc/passwd", "sources[0].url"), (["sources", 0, "read"], "yesterday", "sources[0].read"), (["sources", 0, "id"], KeyError, "sources[0].id"),
    (["sources", 0, "revision"], "", "sources[0].revision"), (["sources", 0, "kind"], "shop", "sources[0].kind"), (["electrical", "supply_min_v", "at"], "", "electrical.supply_min_v.at"),
    (["electrical", "supply_max_v", "at"], "p. 3", "electrical.supply_max_v.at"), (["pins", 0, "at"], 3, "pins[0].at"), (["pins", 3, "at"], "p. 3", "pins[3].at"),
    (["links", 2, "one_way"], "yes", "links[2].one_way"), (["own_switches", 0, "pins"], ["J1.1"], "own_switches[0].pins"), (["own_switches", 0, "id"], "a b", "own_switches[0].id"),
    (["shared_limits", 0, "pins"], [], "shared_limits[0].pins"), (["shared_limits", 0, "max_a"], 0.6, "shared_limits[0].max_a"), (["shared_limits", 0, "name"], KeyError, "shared_limits[0].name"),
    (["shared_limits", 0, "raised", "setting"], KeyError, "shared_limits[0].raised.setting"), (["electrical", "linear"], 1, "electrical.linear"),
    (["electrical", "efficiency"], 0.9, "electrical.efficiency"), (["summary_from"], [], "summary_from"), (["summary_from", 0, "source"], KeyError, "summary_from[0].source"),
    (["summary_from", 0, "origin"], "source", "summary_from[0].origin"), (["electrical", "can_termination_from"], "sheet", "electrical.can_termination_from"),
    (["electrical", "can_termination_from", "source"], KeyError, "electrical.can_termination_from.source"),
    (["electrical", "can_termination_from", "origin"], "not_published", "electrical.can_termination_from.origin"),
    (["electrical", "can_termination"], None, "electrical.can_termination_from.origin"), (["electrical", "can_termination_from", "origin"], "assumed", "electrical.can_termination_from.note"),
    (["electrical", "can_termination_from"], {"origin": "measured", "at": "p. 3"}, "electrical.can_termination_from.at"),
    (["conditions"], [], "conditions"), (["conditions", 0, "text"], "a", "conditions[0].text"), (["conditions", 1, "at"], "p. 1", "conditions[1].at"), (["pins", 0, "peak_a"], "4", "pins[0].peak_a"),
    (["pins", 0, "condition"], "a", "pins[0].condition"), (["pins", 0, "figures_from"], {}, "pins[0].figures_from"), (["pins", 0, "figures_from", "role"], {"origin": "measured"}, "pins[0].figures_from.role"),
    (["pins", 0, "figures_from", "max_v", "note"], KeyError, "pins[0].figures_from.max_v.note"), (["pins", 0, "figures_from", "peak_a", "source"], KeyError, "pins[0].figures_from.peak_a.source"),
    (["pins", 0, "figures_from", "max_v", "at"], "p. 1", "pins[0].figures_from.max_v.at"), (["electrical", "supply_min_v", "condition", "es"], KeyError, "electrical.supply_min_v.condition.es"),
    (["pins", 0, "abs_max_v"], "7", "pins[0].abs_max_v"), (["pins", 0, "abs_max_v"], 1001, "pins[0].abs_max_v"), (["pins", 0, "figures_from", "abs_max_v", "source"], KeyError, "pins[0].figures_from.abs_max_v.source"),
    (["electrical", "max_a_at"], [], "electrical.max_a_at"), (["electrical", "max_a_at"], {"20": 27}, "electrical.max_a_at"), (["electrical", "max_a_at", 0, "temp_c"], KeyError, "electrical.max_a_at[0].temp_c"),
    (["electrical", "max_a_at", 0, "temp_c"], "20", "electrical.max_a_at[0].temp_c"), (["electrical", "max_a_at", 0, "temp_c"], -300, "electrical.max_a_at[0].temp_c"),
    (["electrical", "max_a_at", 0, "value"], None, "electrical.max_a_at[0].value"), (["electrical", "max_a_at", 0, "value"], -1, "electrical.max_a_at[0].value"),
    (["electrical", "max_a_at", 0, "origin"], "source", "electrical.max_a_at[0].origin"), (["electrical", "max_a_at", 1, "at"], "p. 3", "electrical.max_a_at[1].at"),
    (["links", 0, "position"], "", "links[0].position"), (["links", 0, "position"], 1, "links[0].position"), (["links", 0, "position"], None, "links[0].position"), (["links", 0, "position"], "a" * 41, "links[0].position"),
    (["electrical", "cuts_itself"], "yes", "electrical.cuts_itself"), (["electrical", "cuts_itself"], None, "electrical.cuts_itself"), (["electrical", "cuts_itself_from"], "sheet", "electrical.cuts_itself_from"),
    (["electrical", "cuts_itself_from", "source"], KeyError, "electrical.cuts_itself_from.source"), (["electrical", "cuts_itself_from", "origin"], "assumed", "electrical.cuts_itself_from.note"),
    (["electrical", "cuts_itself_from", "origin"], "not_published", "electrical.cuts_itself_from.origin"), (["electrical", "cuts_itself"], KeyError, "electrical.cuts_itself_from.origin"),
    *((["connectors", 2, field], bad, f"connectors[2].{field}") for field in ("pad_mm", "hole_mm") for bad in (0, -1, "4", None, 201))]
# What only the reader sees
MEANING = [
    (["id"], "another", "id"), (["model"], "models/adafruit-4754-bno085.glb", "model"), (["\ud800"], 1, "\ufffd"), (["name"], "a" * 101, "name"), (["name"], "a\nb", "name"),
    (["board", "outline"], [[0, 0], [1, 1], [2, 2]], "board.outline"), (["board", "outline", 0, 0], 201, "board.outline[0][0]"),
    (["board", "placed", 0, "package"], "QFN-999999999", "board.placed[0].package"), (["board", "placed", 0, "size_mm", 0], 0, "board.placed[0].size_mm[0]"),
    (["board", "placed", None], board()["board"]["placed"][0], "board.placed[1]"), (["shapes", 0, "size_mm", 1], -2, "shapes[0].size_mm[1]"),
    (["shapes", 1, "axis"], [0, 0, 0], "shapes[1].axis"), (["shapes", 1, "d_mm"], float("nan"), "shapes[1].d_mm"), (["shapes", 1, "d_mm"], 10**400, "shapes[1].d_mm"),
    ([*J1, "out"], [0, 0, 0], "connectors[0].out"), ([*J1, "along"], [-1, 0, 0], "connectors[0].along"), ([*J1, "ways"], 3, "connectors[0].ways"),
    ([*J1, "ways"], 1, "pins[1].id"), ([*J1, "ways"], 10**9, "connectors[0].ways"), ([*J1, "pitch_mm"], 0, "connectors[0].pitch_mm"),
    (["connectors", 1, "ways"], 5, "connectors[1].ways"), ([*J1, "id"], "J2", "connectors[1]"), ([*J1, "id"], "J:1", "connectors[0].id"),
    (["pins", 3, "id"], "J2.1", "pins[3]"), (["pins", 3, "id"], "J9.1", "pins[3].id"), (["pins", 3, "id"], "J2.02", "pins[3].id"), (["pins", 3, "max_a"], -1, "pins[3].max_a"),
    (["pins", 3, "source"], "none", "pins[3].source"), (["pins", 3, "level_v"], float("inf"), "pins[3].level_v"), ([*U1, "pins", 0, "source"], "none", "devices[0].pins[0].source"),
    ([*U1, "pins", 0, "id"], "PA0", "devices[0].pins[0].id"), ([*U1, "pins", 0, "id"], "U1.\ufeff", "devices[0].pins[0].id"), ([*U1, "id"], "J1", "devices[0].id"),
    ([*U1, "id"], "~J1", "devices[0].id"), (["devices", None], board()["devices"][0], "devices[1]"), (["links", 0, "pins", 1], "U1.PB7", "links[0].pins[1]"),
    (["links", 0, "pins", 1], "J2.1", "links[0].pins[1]"), (["links", 1, "id"], "sda", "links[1]"), (["banks", 0, "left", 0], "J7.1", "banks[0].left[0]"),
    (["banks", 0, "left", 0], "U1.PA0", "banks[0].left[0]"), (["banks", 0, "left", 0], "J2.1", "banks[0].right[0]"), (["banks", 0, "left"], ["J1.1"], "banks"),
    (["electrical", "supply_min_v", "source"], "none", "electrical.supply_min_v.source"), (["electrical", "supply_max_v", "value"], 4, "electrical.supply_max_v.value"),
    (["electrical", "max_a", "value"], -1, "electrical.max_a.value"), (["electrical", "i2c", "default_address"], 10, "electrical.i2c.default_address"),
    (["electrical", "i2c", "addresses", 1], 74, "electrical.i2c.addresses[1]"), (["sources", None], board()["sources"][0], "sources[1]"),
    (["sources", 0, "url"], "https://a b", "sources[0].url"), (["summary_from", 0, "source"], "none", "summary_from[0].source"), (["summary_from", None], {"source": "sheet", "at": "p. 1"}, "summary_from[1]"),
    (["electrical", "can_termination_from", "source"], "none", "electrical.can_termination_from.source"), (["own_switches", 0, "pins", 1], "J7.1", "own_switches[0].pins[1]"),
    (["own_switches", None], board()["own_switches"][0], "own_switches[1]"), (["shared_limits", 0, "pins", 0], "U1.PA0", "shared_limits[0].pins[0]"),
    (["shared_limits", None], board()["shared_limits"][0], "shared_limits[1]"), (["shared_limits", 0, "raised", "max_a", "value"], 1, "shared_limits[0].raised.max_a.value"),
    (["shared_limits", 0, "max_a", "source"], "none", "shared_limits[0].max_a.source"),
    (["conditions", 0, "source"], "none", "conditions[0].source"), (["pins", 0, "peak_a"], 1, "pins[0].peak_a"), (["pins", 0, "max_v"], None, "pins[0].figures_from.max_v.origin"),
    (["pins", 0, "figures_from", "max_v", "origin"], "not_published", "pins[0].figures_from.max_v.origin"), (["pins", 0, "figures_from", "peak_a", "source"], "none", "pins[0].figures_from.peak_a.source"),
    ([*U1, "pins", 0, "figures_from", "alternates", "source"], "none", "devices[0].pins[0].figures_from.alternates.source"), ([*U1, "pins", 0, "alternates"], [], "devices[0].pins[0].figures_from.alternates.origin"),
    (["electrical", "linear"], True, "electrical.linear"), (["electrical", "efficiency"], {"value": 0.9, "origin": "measured"}, "electrical.efficiency"),
    (["pins", 0, "abs_max_v"], 5.9, "pins[0].abs_max_v"), (["pins", 0, "abs_max_v"], None, "pins[0].figures_from.abs_max_v.origin"),
    (["pins", 0, "figures_from", "abs_max_v", "source"], "none", "pins[0].figures_from.abs_max_v.source"), (["electrical", "max_a_at", 0, "source"], "none", "electrical.max_a_at[0].source"),
    (["electrical", "max_a_at", 1, "temp_c"], 10, "electrical.max_a_at[1].temp_c"), (["electrical", "max_a_at", 1, "temp_c"], 20, "electrical.max_a_at[1]"),
    (["electrical", "cuts_itself_from", "source"], "none", "electrical.cuts_itself_from.source"), (["links", 0, "position"], "on", "links[0].position"),
    (["connectors", 2, "hole_mm"], 4, "connectors[2].hole_mm"), (["connectors", 2, "pad_mm"], 3, "connectors[2].hole_mm"), (["connectors", 2, "pad_mm"], KeyError, "connectors[2].hole_mm"),
    (["connectors", 2, "pad_mm"], 7.3, "connectors[2].pad_mm"), (["connectors", 0, "pad_mm"], 1, "connectors[0].pad_mm"), (["connectors", 2, "family"], "screw", "connectors[2].pad_mm")]


class Parts(unittest.TestCase):
    def setUp(self):
        self.schema = schema("part")

    def wrong(self, x, ident="my-board"):
        with self.assertRaises(D.Fallo) as e:
            reading.part(x, ident)
        self.assertEqual(e.exception.codigo, "design_unreadable")
        return e.exception.text

    def test_what_is_right_comes_out_as_it_went_in(self):
        self.assertEqual([e.message for e in self.schema.iter_errors(board())], [])
        self.assertEqual(json.dumps(reading.part(board(), "my-board"), sort_keys=True), json.dumps(board(), sort_keys=True))
        self.assertEqual(reading.part({**board(), "sources": [{**board()["sources"][0], "url": "http://example.com"}]}, "my-board")["sources"][0]["url"], "http://example.com")

    def test_a_part_written_before_there_were_places_and_revisions_goes_on_being_good(self):
        x = board()
        for field in ("own_switches", "shared_limits", "summary_from", "conditions"):
            del x[field]
        del x["pins"][0]["peak_a"], x["pins"][0]["abs_max_v"], x["electrical"]["max_a_at"], x["pins"][0]["condition"], x["pins"][0]["figures_from"], x["devices"][0]["pins"][0]["figures_from"], x["electrical"]["supply_min_v"]["condition"]
        del x["electrical"]["can_termination_from"], x["electrical"]["cuts_itself"], x["electrical"]["cuts_itself_from"]
        del x["sources"][0]["revision"], x["sources"][0]["kind"], x["electrical"]["supply_min_v"]["at"], x["pins"][0]["at"], x["links"][2]["one_way"]
        self.assertEqual([e.message for e in self.schema.iter_errors(x)], [])
        self.assertEqual(reading.part(copy.deepcopy(x), "my-board"), x)

    def test_a_regulator_says_what_it_loses_in_one_way_or_the_other(self):
        """Either it is linear, or it has an efficiency, that is over 0 and up to 1."""
        x = {**board(), "kind": "regulator"}
        for more in ({"linear": True}, {"linear": False}, {"efficiency": {"value": 0.93, "origin": "source", "source": "sheet", "at": "p. 2, efficiency graph"}},
                     {"efficiency": UNKNOWN}, {"linear": False, "efficiency": {"value": 1, "origin": "measured"}}):
            with self.subTest(more):
                y = put(x, ["electrical"], {**x["electrical"], **more})
                self.assertEqual([e.message for e in self.schema.iter_errors(y)], [])
                self.assertEqual(reading.part(copy.deepcopy(y), "my-board"), y)
        for more, where in (({"efficiency": {"value": 0, "origin": "measured"}}, "electrical.efficiency.value"), ({"efficiency": {"value": 93, "origin": "measured"}}, "electrical.efficiency.value"),
                            ({"linear": True, "efficiency": {"value": 0.9, "origin": "measured"}}, "electrical.efficiency")):
            with self.subTest(more):
                self.assertIn(f"«parts/my-board.json: {where}»", self.wrong(put(x, ["electrical"], {**x["electrical"], **more}))["en"])

    def test_those_of_the_library_are_as_it_asks(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                mine = {**p, "model": None}
                self.assertEqual(reading.part(copy.deepcopy(mine), p["id"]), mine)

    def test_what_is_badly_shaped_says_where_and_the_schema_agrees(self):
        for path, value, where in SHAPE:
            x = put(board(), path, value)
            with self.subTest(path=path, value=value):
                text = self.wrong(x)
                self.assertIn(f"«parts/my-board.json: {where}»", text["en"])
                self.assertIn(f"«parts/my-board.json: {where}»", text["es"])
                self.assertFalse(self.schema.is_valid(x))

    def test_a_termination_that_nobody_says_says_where_it_was_looked_for(self):
        x = put(put(board(), ["electrical", "can_termination"], None), ["electrical", "can_termination_from"], {"origin": "not_published", "source": "sheet", "at": "p. 6", "note": "Its drawing has no resistor"})
        self.assertEqual([e.message for e in self.schema.iter_errors(x)], [])
        self.assertEqual(reading.part(copy.deepcopy(x), "my-board"), x)

    def test_whether_it_cuts_by_itself_is_said_with_its_document_or_not_known(self):
        for more in ({"cuts_itself": True}, {"cuts_itself": False}, {"cuts_itself": True, "cuts_itself_from": {"origin": "source", "source": "sheet", "at": "p. 7"}},
                     {"cuts_itself": True, "cuts_itself_from": {"origin": "assumed", "note": "It has a board"}}, {"cuts_itself_from": {"origin": "not_published", "source": "sheet", "note": "Its page does not say it"}}, {}):
            for kind in ("battery", "charger", "regulator"):
                x = {**board(), "kind": kind}
                for field in ("cuts_itself", "cuts_itself_from"):
                    del x["electrical"][field]
                x["electrical"].update(more)
                with self.subTest(more, kind=kind):
                    self.assertEqual([e.message for e in self.schema.iter_errors(x)], [])
                    self.assertEqual(reading.part(copy.deepcopy(x), "my-board"), x)

    def test_a_bare_pad_says_how_big_it_is_and_its_hole(self):
        """Both may be left out, or only that of its hole; and one alone has no other beside it to touch."""
        for more in ({"pad_mm": 4, "hole_mm": 3}, {"pad_mm": 7.2}, {}, {"ways": 1, "pitch_mm": 0, "pad_mm": 9, "hole_mm": 5}):
            x = board()
            pads = x["connectors"][2]
            del pads["pad_mm"], pads["hole_mm"]
            pads.update(more)
            if pads["ways"] == 1:
                x["pins"], x["banks"][0]["left"] = [q for q in x["pins"] if q["id"] != "J3.2"], ["J1.1", "J1.2", "J3.1"]
            with self.subTest(more):
                self.assertEqual([e.message for e in self.schema.iter_errors(x)], [])
                self.assertEqual(reading.part(copy.deepcopy(x), "my-board"), x)

    def test_a_battery_says_with_how_much_it_may_be_charged(self):
        for f in ({"value": 2.6, "origin": "source", "source": "sheet", "at": "p. 1"}, {"value": 1.3, "origin": "assumed", "note": "1C, as a rule"}, UNKNOWN):
            x = {**board(), "kind": "battery"}
            x["electrical"]["max_charge_a"] = f
            self.assertEqual([e.message for e in self.schema.iter_errors(x)], [])
            self.assertEqual(reading.part(copy.deepcopy(x), "my-board"), x)
            for kind in ("charger", "regulator"):
                self.assertIn("«parts/my-board.json: electrical.max_charge_a»", self.wrong({**x, "kind": kind})["en"])
        for bad in (2.6, {"value": -1, "origin": "measured"}, {"value": 10_001, "origin": "measured"}):
            y = put(x, ["electrical", "max_charge_a"], bad)
            self.assertFalse(self.schema.is_valid(y))
            self.assertIn("electrical.max_charge_a", self.wrong(y)["en"])

    def test_a_contact_says_in_which_position_each_of_its_links_is_closed(self):
        """Those that share it close together. Only of what opens, and never of a diode, that is always there."""
        x = put({**board(), "kind": "switch"}, ["links", 0, "position"], "rest")
        x["links"][1]["position"] = "x" * 40
        for kind in ("switch", "estop"):
            y = {**x, "kind": kind}
            self.assertEqual([e.message for e in self.schema.iter_errors(y)], [])
            self.assertEqual(reading.part(copy.deepcopy(y), "my-board"), y)
        for kind in ("connector", "fuse", "distribution", "regulator"):
            self.assertIn("«parts/my-board.json: links[0].position»", self.wrong({**x, "kind": kind})["en"])
        self.assertIn("«parts/my-board.json: links[2].position»", self.wrong(put(x, ["links", 2, "position"], "1"))["en"])

    def test_the_schema_has_the_same_limits(self):
        """In each place of a part, at the limit of some place and just over it, the two take the same and stop the same."""
        x = put(put(put(board(), ["drawn", "from"], "a"), ["drawn", "licence"], "MIT"), ["links", 0, "position"], "1")
        longs = [n + more for n in (40, 60, 64, 100, 200, 500, 1000, 2000) for more in (0, 1)]
        numbers = [n * sign for n in (0, 1, 1.01, 2, 50, 51, 119, 120, 200, 201, 300, 301, 360, 361, 1000, 1001, 1e4, 10_001, 1e9, 1.1e9) for sign in (1, -1)]
        seen, stopped = set(), 0

        def leaves(at, path):
            for k, v in at.items() if isinstance(at, dict) else enumerate(at):
                yield from leaves(v, [*path, k]) if isinstance(v, (dict, list)) else [([*path, k], v)]

        def takes(y, value):
            try:
                reading.PART(y, "")
            except D.Fallo as e:
                return "a direction" in e.text["en"] and abs(value) <= 1        # the schema cannot say its length: only that of each number
            return True
        for path, was in leaves(x, []):
            place = tuple("*" if isinstance(k, int) else k for k in path)
            if place in seen or was is None or isinstance(was, bool):
                continue
            seen.add(place)
            for value in [("https://a/" + "a" * n)[:n] if path[-1] == "url" else "a" * n for n in longs] if isinstance(was, str) else numbers:
                y = put(x, path, value)
                with self.subTest(path, value=str(value)[:9], long=len(str(value))):
                    taken = takes(y, value)
                    self.assertEqual(self.schema.is_valid(y), taken)
                    stopped += not taken
        self.assertGreater(len(seen), 60)
        self.assertGreater(stopped, 500)

    def test_and_the_same_longest_lists(self):
        def every(errors):
            for e in errors:
                yield e.validator
                yield from every(e.context)
        for path, most in ((["pins"], 2000), (["pins", 0, "alternates"], 100), (["banks"], 100), (["banks", 0, "left"], 2000), (["banks", 0, "right"], 2000), (["devices"], 100),
                           (["devices", 0, "pins"], 2000), (["links"], 1000), (["links", 0, "pins"], 2000), (["own_switches"], 20), (["own_switches", 0, "pins"], 2),
                           (["shared_limits"], 50), (["shared_limits", 0, "pins"], 2000), (["connectors"], 100), (["shapes"], 500), (["sources"], 200), (["summary_from"], 50), (["conditions"], 50), (["electrical", "max_a_at"], 50),
                           (["board", "outline"], 400), (["board", "holes"], 500), (["board", "placed"], 300), (["electrical", "i2c", "addresses"], 117)):
            one = board()
            for step in path:
                one = one[step]
            for n in (most, most + 1):
                x = put(board(), path, [one[0] if one else "a"] * n)
                with self.subTest(path, n=n), self.assertRaises(D.Fallo) if n > most else contextlib.nullcontext():
                    self.assertEqual("maxItems" in every(self.schema.iter_errors(x)), n > most)
                    try:
                        reading.PART(x, "")
                    except D.Fallo as said:                         # that they are all the same one is another matter
                        if "a list of" in said.text["en"]:
                            raise

    def test_what_makes_no_sense_says_where(self):
        for path, value, where in MEANING:
            with self.subTest(path=path, value=value):
                text = self.wrong(put(board(), path, value))
                self.assertIn(f"«parts/my-board.json: {where}»", text["en"])
                (text["en"] + text["es"]).encode("utf-8")           # it can be said, whatever it quotes

    def test_what_is_not_an_object(self):
        for x in (None, [], "a", 3):
            self.assertIn("«parts/my-board.json»", self.wrong(x)["en"])

    def test_the_bytes(self):
        for data in (b"", b"{", b"\xff\xfe", b"[" * 200_000, b'{"id": 1, "id": 2}'):
            with self.subTest(data[:20]), self.assertRaises(D.Fallo) as e:
                reading.parsed(data, "my-board")
            self.assertEqual(e.exception.codigo, "design_unreadable")
            self.assertIn("my-board", e.exception.text["en"])
        with self.assertRaises(D.Fallo) as e:
            reading.parsed(b" " * (reading.MOST_PART_BYTES + 1), "my-board")
        self.assertEqual(e.exception.codigo, "too_big")


HOSTILE = [None, True, False, 0, -1, 1, 1e-300, 1e300, 10**400, float("nan"), float("inf"), "", " ", "a", "__proto__", "constructor", "\ud800", "\ufeff", "\U0001F916" * 40,
           "a" * 5000, "J1.1", "J2.4", "U1.PA0", "»", "0.5", [], {}, [[]], [None], {"en": "a", "es": "b"}, -1000, 1000, 74]
WORDS = {"type": reading.PIN_TYPES, "function": reading.FUNCTIONS, "role": (*reading.ROLES, None), "kind": reading.KINDS, "origin": reading.ORIGINS,
         "needed": (True, False), "level_v": (None, 0, 3.3, 5, -12, 1000, 1e-300), "max_v": (None, 0, 3.3, 1000, -5), "max_a": (None, 0, 0.5, 1e4),
         "can_termination": ("fixed", "selectable", "none", None), "i2c": (None, {"default_address": 0, "addresses": [], "pullup_ohm": None})}


def places(x):
    """Each object or list inside this one, with each of its keys."""
    for k in list(x) if isinstance(x, dict) else range(len(x)):
        yield x, k
        if isinstance(x[k], (dict, list)):
            yield from places(x[k])


def spoilt(part, dice):
    """The part with some of its fields changed: by words of the contract, which mostly pass, or by anything."""
    x = copy.deepcopy(part)
    for _ in range(dice.choice((1, 2, 5, 30))):
        where = [(o, k) for o, k in places(x) if k in WORDS] if dice.random() < 0.85 else list(places(x))
        o, k = dice.choice(where or [(x, "id")])
        roll = dice.random()
        if isinstance(o, dict) and k in WORDS and roll < 0.97:
            o[k] = dice.choice(WORDS[k])
            if k == "origin" and "value" in o:                      # a figure that holds together
                o.update(value=None if o[k] in reading.UNKNOWN else dice.choice((0, 1e-300, 5, 1000)), note="a", source=o.get("source", "sheet"))
        elif roll < 0.5:
            o[k] = copy.deepcopy(dice.choice(HOSTILE))
        elif roll < 0.7:
            del o[k]
        elif isinstance(o, list):
            o.insert(k, copy.deepcopy(o[k]))
        else:
            o[f"{k}x"] = o[k]
    return x


def wired(part, dice):
    """A design with three of this part, a battery and a regulator, and lines and wires between any of their pins."""
    parts = {**library.parts(), part["id"]: part}
    label, still = {"en": "a", "es": "b"}, {"position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "body": None}
    components = [{"id": i, "part": p, "label": label, **still, "settings": dice.choice(({}, {"can_id": 1, "servo_id": 1, "max_a": 2}, {"can_termination": True, "max_power_w": 5}))}
                  for i, p in (("a", part["id"]), ("b", part["id"]), ("c", part["id"]), ("bat", "tattu-funfly-6s-1300"), ("reg", "pololu-4091-d36v50f5"))]
    pins = [f"{c['id']}:{q['id']}" for c in components for q in parts[c["part"]]["pins"]]
    nets = [{"id": f"n{i}", "name": f"N{i}", "function": dice.choice(reading.FUNCTIONS[:2] * 6 + reading.FUNCTIONS), "voltage_v": dice.choice((None, 0, 3.3, 24)),
             "pins": dice.sample(pins, min(len(pins), dice.choice((0, 1, 2, 2, 3, 6))))} for i in range(dice.choice((0, 3, 12, 30)))]
    wires = [{"id": f"w{i}.{j}", "net": n["id"], "from": a, "to": b, "cable": None, "awg": dice.choice((None, 0, 20, 28)), "colour": None, "d_mm": 1.5,
              "path_mm": dice.choice(([[0, 0, 0], [0, 0, 0]], [[0, 0, 0], [9, 0, 0], [0, 0, 0]], [[0, 0, 0], [50, 0, 0], [50, 50, 0]]))}
             for i, n in enumerate(nets) if dice.random() < 0.7 for j, (a, b) in enumerate(zip(n["pins"], n["pins"][1:]))]
    design = {"format": "talos-electronics/1", "id": "mine", "name": label, "description": label, "built": False, "assembly": None, "components": components,
              "nets": nets, "cables": [], "wires": wires}
    return reading.design(json.loads(json.dumps(design)), parts.get, "mine"), {c["part"]: parts[c["part"]] for c in components}


class Drawn(unittest.TestCase):
    def test_a_design_has_a_limit_of_things_to_draw(self):
        """A part with 300 packages of 2000 legs left the page without memory."""
        part = board()
        parts = {**library.parts(), "my-board": part}
        design = wired(board(), random.Random(0))[0]
        reading.design(design, parts.get, "mine")
        placed = part["board"]["placed"][0]
        part["board"]["placed"] = [{**placed, "ref": f"U{i}", "package": "qfn-2000"} for i in range(300)]
        with self.assertRaises(D.Fallo) as e:
            reading.design(design, {**parts, "my-board": reading.part(part, "my-board")}.get, "mine")
        self.assertEqual(e.exception.codigo, "too_big")
        part["board"]["placed"] = [{**placed, "ref": f"F{i}", "package": "FUSE-1812"} for i in range(300)]
        reading.design(design, {**parts, "my-board": reading.part(part, "my-board")}.get, "mine")


class Spoilt(unittest.TestCase):
    """What the reader lets through, the rules work with; and it lets nothing through that is not in the contract."""
    SEEDS = 300

    def test_a_spoilt_part_is_stopped_or_can_be_checked(self):
        part_schema, opened_schema, taken, stopped = schema("part"), schema("opened"), 0, 0
        good = [board(), *({**p, "id": f"my-{p['id']}"[:64], "model": None} for p in library.parts().values() if len(p["pins"]) < 20)]
        for seed in range(self.SEEDS):
            dice = random.Random(seed)
            x = spoilt(dice.choice(good), dice)
            with self.subTest(seed=seed):
                ident = x["id"] if isinstance(x, dict) and isinstance(x.get("id"), str) else "a"
                try:
                    part = reading.part(x, ident)
                except D.Fallo as e:
                    self.assertEqual(e.codigo, "design_unreadable")
                    json.dumps(e.text, ensure_ascii=False).encode("utf-8")
                    stopped += 1
                    continue
                taken += 1
                self.assertEqual([e.message for e in part_schema.iter_errors(part)], [])
                design, parts = wired(part, dice)
                opened = {"format": "talos-electronics-opened/1", "design": design, "parts": parts, "check": rules.check(design, parts), "mechanics": [], "models": {}}
                json.dumps(opened, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.assertEqual([e.message for e in opened_schema.iter_errors(opened)], [])
        self.assertGreater(taken, self.SEEDS // 5)
        self.assertGreater(stopped, self.SEEDS // 5)


if __name__ == "__main__":
    unittest.main()
