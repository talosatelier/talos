"""The parts of the library hold together: what their pins, their lines, their banks and their figures name is there."""
import json
import math
import re
import unittest

from talos_trabajadores.electronics import library
from talos_trabajadores.electronics.library.boards import BOARDS


# What its maker warns of, word for word: before it is joined, or it breaks.
WARNED = {
    "xl330-m288-t": ("Do not connect or disconnect DYNAMIXEL cables while power is being supplied", "Check input polarity before installing or energizing wiring or cables"),
    "openrb-150": ("Do not connect or disconnect DYNAMIXEL cables while power is being supplied", "Incorrect polarity can permanently damage the microcontroller",
                   "Do not charge the battery when connected to the controller", "Resetting the microcontroller will also reset the power of any connected DYNAMIXELs"),
    "moteus-c1": ("It is important to never hot plug an XT30 connector", "Polarity should be triple checked before applying power",
                  "The voltage can increase without bound", "It is recommended to use T-spliced power"),
    "mjpower-ss": ("Do not connect or disconnect while the connector and wiring are energized",),
    "tattu-funfly-6s-1300": ("Never charge Batteries inside of the model", "Never allow the temperature of Batteries to exceed 140° F during discharge", "Always disconnect Batteries when not in use"),
    "raspberry-pi-5": ("check the orientation and alignment of the GPIO header before applying power", "leaving it vulnerable to damage in the event of a power surge"),
    "raspberry-pi-zero-2-w": ("check the orientation and alignment of the GPIO header before applying power",),
    "adafruit-4754-bno085": ("leave it be or risk damaging your sensor",),
    "pololu-4091-d36v50f5": ("be careful to avoid installing header pins in a way that shorts EN to PG", "this product can get hot enough to burn you"),
    "schneider-xb5as8442": ("10 A cartridge fuse type gG",),
}
PINS = {ident: {q["id"]: q for q in [*p["pins"], *(q for d in p["devices"] for q in d["pins"])]} for ident, p in library.parts().items()}


class Library(unittest.TestCase):
    def test_no_pin_is_twice_and_what_names_one_finds_it(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                own = [x["id"] for x in p["pins"]]
                chips = [x["id"] for d in p["devices"] for x in d["pins"]]
                self.assertEqual(len(own + chips), len(set(own + chips)))
                self.assertLessEqual({i for b in p["banks"] for i in b["left"] + b["right"]}, set(own))
                self.assertLessEqual({i for k in p["links"] for i in k["pins"]}, set(own + chips))
                measured = {i for k in p["links"] if k["function"] == "analog" for i in k["pins"] if i in own and k["pins"].index(i)}
                linked = [i for k in p["links"] for i in k["pins"] if not (k["function"] == "analog" and i in measured)]
                self.assertEqual(len(linked), len(set(linked)), "a pin on two lines")
                for k in p["links"]:
                    self.assertFalse(k["function"] == "analog" and len(set(k["pins"]) & set(own)) > 1, "a divider that joins two pins")

    def test_every_way_of_a_connector_is_a_pin_and_no_other(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                ways = {f"{c['id']}.{i}" for c in p["connectors"] for i in range(1, c["ways"] + 1)}
                self.assertEqual({x["id"] for x in p["pins"]} - ways, set())
                self.assertEqual(ways - {x["id"] for x in p["pins"]}, set())

    def test_a_pin_is_in_one_bank(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                banked = [i for b in p["banks"] for i in b["left"] + b["right"]]
                self.assertEqual(len(banked), len(set(banked)))
                self.assertEqual(set(banked), {x["id"] for x in p["pins"]})

    def test_the_holes_of_the_openrb_are_where_its_solid_has_them(self):
        """Measured on the solid of ROBOTIS; which one is which, from the square pads of its Gerber and the picture of its manual."""
        part = library.parts()["openrb-150"]
        ways = {f"{c['id']}.{i}": library.way_at(c, i) for c in part["connectors"] for i in range(1, c["ways"] + 1)}
        for pin, at in (("J5.1", (-24.26, 3.61)), ("J5.2", (-24.26, -3.59)), ("J12.1", (-15.7, -2.59)), ("J12.2", (-15.7, -0.59)), ("J12.3", (-15.7, 1.41)), ("J12.4", (-15.7, 3.41))):
            with self.subTest(pin):
                for a, b in zip(ways[pin], at):
                    self.assertAlmostEqual(a, b, delta=0.01)

    def test_the_two_supplies_of_the_openrb(self):
        """The green terminal it comes with, whose two ways can be joined, and the place for an XT60 of right angle, that looks at the same edge."""
        part = library.parts()["openrb-150"]
        at = {c["id"]: c for c in part["connectors"]}
        self.assertEqual((at["J4"]["pitch_mm"], at["J4"]["ways"], at["J4"]["out"], at["J5"]["out"]), (3.5, 2, [-1, 0, 0], [-1, 0, 0]))
        pins = {p["id"]: (p["name"], p["function"], p["type"]) for p in part["pins"]}
        self.assertEqual({pins[f"{j}.1"] for j in ("J4", "J5")} | {pins[f"{j}.2"] for j in ("J4", "J5")}, {pins["J4.1"], pins["J4.2"]})
        self.assertNotIn("not_connected", {pins[i][2] for i in ("J4.1", "J4.2")})

    def test_every_figure_has_its_source(self):
        def figures(x):
            if isinstance(x, dict):
                if "origin" in x:
                    yield x
                for v in x.values():
                    yield from figures(v)
            elif isinstance(x, list):
                for v in x:
                    yield from figures(v)
        for p in library.parts().values():
            with self.subTest(p["id"]):
                makers = {s["id"]: s for s in p["sources"] if s.get("kind") == "maker" and s.get("revision", "").strip()}
                for f in figures(p):
                    if f["origin"] == "source":                     # a document of the maker, which one of its revisions, and where in it
                        self.assertIn(f.get("source"), makers, f)
                        self.assertTrue(f.get("at", "").strip(), f)
                for f in p["electrical"].get("max_a_at", ()):       # it has no origin: without its document it would be assumed
                    self.assertIn(f.get("source"), makers, f)
                    self.assertTrue(f.get("at", "").strip(), f)
                for f in [*p.get("summary_from", ()), *(c for c in p.get("conditions", ()) if "source" in c)]:
                    self.assertIn(f["source"], makers, f)
                    self.assertTrue(f.get("at", "").strip(), f)

    def test_every_document_says_whose_it_is_and_its_revision(self):
        for p in library.parts().values():
            for s in p["sources"]:
                with self.subTest(p["id"], source=s["id"]):
                    self.assertIn(s.get("kind"), ("maker", "other"))
                    self.assertTrue(s.get("revision", "").strip())

    def test_what_is_assumed_says_why(self):
        for p in library.parts().values():
            for k, f in p["electrical"].items():
                if isinstance(f, dict) and f.get("origin") in ("assumed", "not_published", "not_read"):
                    with self.subTest(p["id"], figure=k):
                        self.assertTrue(f.get("note", "").strip())
            if any(q["origin"] == "assumed" for q in p["pins"]):
                with self.subTest(p["id"], figure="its pins"):
                    said = " ".join([p["drawn"]["note"]["en"], p["summary"]["en"], *(c["text"]["en"] for c in p.get("conditions", ()))])
                    self.assertIn("assumed", said)

    def test_the_figures_of_a_board_are_those_that_were_written(self):
        """A quiescent current of 0.2 mA is not 0: only the drawing is rounded. The JSON has what `boards.py` says, letter by letter."""
        for ident, say in BOARDS.items():
            part = library.parts()[ident]
            with self.subTest(ident):
                for field in ("name", "maker", "kind", "summary", "summary_from", "conditions", "drawn", "banks", "electrical", "sources", "own_switches"):
                    self.assertEqual(part.get(field), json.loads(json.dumps(say.get(field))), field)

    def test_the_figures_of_the_pins_of_a_board_are_those_that_were_written(self):
        for ident, say in BOARDS.items():
            part, seen = library.parts()[ident], 0
            line = {p: k for k in say["lines"].values() if "id" in k and "pin" in k for x in part["links"] if x["id"] == k["id"] for p in x["pins"]}
            for p in part["pins"]:
                wanted = {**line.get(p["id"], {}).get("pin", {}), **say["pins"].get(p["id"], {})}
                for field in {"max_a", "peak_a", "max_v", "abs_max_v", "level_v", "type", "needed", "source", "alternates"} & set(wanted):
                    with self.subTest(ident, pin=p["id"], field=field):
                        self.assertEqual(p[field], wanted[field])
                        seen += 1
            self.assertGreater(seen, 5, ident)
                                                                    # and each figure, from the document that is written for it
            for p in part["pins"]:
                wanted = {**line.get(p["id"], {}).get("pin", {}).get("figures_from", {}), **say["pins"].get(p["id"], {}).get("figures_from", {})}
                for field, f in p.get("figures_from", {}).items():
                    with self.subTest(ident, pin=p["id"], figure=field):
                        self.assertEqual(f, wanted[field])
                for field in set(wanted) - set(p.get("figures_from", {})):
                    with self.subTest(ident, pin=p["id"], lost=field):
                        self.assertIn(p.get(field), (None, []))

    def test_what_a_pin_of_a_chip_takes_is_of_the_sheet_of_the_chip(self):
        """And what else it can be, of the file of ST: the board does not say either."""
        for ident, chip in (("moteus-c1", "U3"), ("mjcanfd-usb-1x", "U1")):
            pins = next(d["pins"] for d in library.parts()[ident]["devices"] if d["id"] == chip)
            ports = [p for p in pins if re.fullmatch(r"P[A-G]\d+", p["name"])]
            self.assertEqual(len(ports), 42)
            for p in ports:
                with self.subTest(ident, pin=p["id"]):
                    f = p["figures_from"]
                    self.assertEqual((p["source"], f["max_v"]["source"], f["alternates"]["source"]), ("pcb", "mcu", "mcu_pins"))
                    self.assertRegex(f["max_v"]["at"], r"^p\. \d+, table 12; p\. 84, table 17$")
                                                                    # those of 3.6 V too: with the board off they take less
                    self.assertIn({5: "3.6 V", 3.6: "0.3 V"}[p["max_v"]], f["max_v"]["condition"]["en"])
                    self.assertEqual(p["abs_max_v"], 5.5 if p["name"] in ("PB4", "PB6") else 7.3 if p["max_v"] == 5 else 4)
                    self.assertEqual((f["abs_max_v"]["source"], f["abs_max_v"]["at"]), ("mcu", "p. 82, table 14"))

    def test_what_is_only_for_a_moment_is_not_what_it_gives_without_stopping(self):
        parts = library.parts()
        for ident, pins, amps in (("moteus-c1", ("X1.1", "X2.1", "X3.1"), 20), ("bldc-60", ("PH.1", "PH.2", "PH.3"), 20)):
            for p in parts[ident]["pins"]:
                if p["id"] in pins:
                    self.assertEqual((p["max_a"], p["peak_a"]), (None, amps), p["id"])
        plug = next(p for p in parts["tattu-funfly-6s-1300"]["pins"] if p["id"] == "XT60.1")
        self.assertEqual((plug["max_a"], plug["peak_a"]), (30, 60))     # of its plug: the 130 A are of its cells

    def test_what_breaks_it_when_it_is_joined_is_said_in_the_words_of_its_maker(self):
        for ident, warnings in WARNED.items():
            said = library.parts()[ident].get("conditions", ())
            for words in warnings:
                with self.subTest(ident, words=words):
                    self.assertTrue([c for c in said if f"«{words}" in c.get("at", "")])

    def test_what_may_be_put_on_it_is_not_what_breaks_it(self):
        """51 V break a moteus-c1: its maker asks for no more than 12 cells, 50.4 V."""
        figures = library.parts()["moteus-c1"]["electrical"]
        self.assertEqual((figures["supply_max_v"]["value"], figures["supply_abs_max_v"]["value"]), (50.4, 51))
        for ident, pin, most, breaks in (("moteus-c1", "J1.1", 50.4, 51), ("moteus-c1", "VP1.1", 50.4, 51), ("openrb-150", "J6.1", 2.7, 3.3), ("openrb-150", "U1.PA03", 2.7, 3.3), ("openrb-150", "J6.2", 3.3, 3.3)):
            with self.subTest(ident, pin=pin):
                self.assertEqual((PINS[ident][pin]["max_v"], PINS[ident][pin]["abs_max_v"]), (most, breaks))
        self.assertIsNone(PINS["openrb-150"]["J6.1"]["level_v"])        # it gives nothing: it is what the others are measured against

    def test_what_a_fuse_lets_through_when_it_is_hot_is_that_of_its_sheet(self):
        """Littelfuse 287, page 3, «Max. allowed current load (A) at ambient temperature»."""
        for ident, amps in (("fuse-ato-30a", (30, 29, 27, 23, 21, 18, 15)), ("fuse-ato-5a", (5, 5, 5, 4, 4, 3, 3))):
            with self.subTest(ident):
                self.assertEqual([(f["temp_c"], f["value"]) for f in library.parts()[ident]["electrical"]["max_a_at"]], list(zip((-40, 0, 20, 65, 85, 110, 125), amps)))

    def test_what_a_plug_takes_goes_with_its_wire(self):
        for ident, pins, words in (("moteus-c1", ("J1.1",), "16 AWG"), ("mjpower-ss", tuple(f"P{i}.1" for i in range(1, 7)), "with 20 AWG, 10 A")):
            for pin in pins:
                q = PINS[ident][pin]
                with self.subTest(ident, pin=pin):
                    self.assertEqual((q["max_a"], q["peak_a"], q["figures_from"]["max_a"]["source"]), (15, 30, "xt30"))
                    self.assertIn(words, q["figures_from"]["max_a"]["condition"]["en"])

    def test_the_wires_of_the_emergency_stop_are_at_the_voltage_of_the_battery(self):
        """In the KiCad file, J2.4 is on the battery through R8, of 3.3 kΩ; the way back goes to the ground by R6 and R7, 639 kΩ."""
        swp = PINS["mjpower-ss"]["J2.4"]
        self.assertIsNone(swp["level_v"])                           # it is that of the battery: there is no one figure
        for text in (swp["condition"]["en"], " ".join(c["text"]["en"] for c in library.parts()["mjpower-ss"]["conditions"])):
            self.assertIn("voltage of the battery", text)

    def test_none_of_the_three_supplies_of_the_openrb_is_the_one_it_needs(self):
        """«OpenRB-150 can be powered with three sources»: with USB alone it works."""
        self.assertEqual([i for i, q in PINS["openrb-150"].items() if q["needed"]], [])

    def test_what_was_said_and_the_sheets_do_not_say(self):
        for part in library.parts().values():
            said = json.dumps(part, ensure_ascii=False)
            for words in ("no sheet of the plug marks it", "a few milliamperes"):
                with self.subTest(part["id"], words=words):
                    self.assertNotIn(words, said)
        chip = [c for c in library.parts()["raspberry-pi-5"]["conditions"] if c["source"] == "rp1"]
        self.assertTrue(any("12 mA" in c["text"]["en"] for c in chip))
        self.assertEqual({q["source"] for i, q in PINS["can-terminator-ph3"].items() if i != "P1.3"}, {"pcb"})     # that text does not say which contacts

    def test_no_figure_is_taken_from_a_shop(self):
        """Nor from anything else that is not the maker's: those are `assumed`, and say why."""
        for p in library.parts().values():
            others = {s["id"] for s in p["sources"] if s.get("kind") == "other"}
            said = [*(f for f in p["electrical"].values() if isinstance(f, dict)), *p["pins"]]
            with self.subTest(p["id"]):
                self.assertEqual([x for x in said if x.get("source") in others], [])

    def test_the_four_usb_ports_of_a_pi_5_share_what_they_give(self):
        part = library.parts()["raspberry-pi-5"]
        limit, = part["shared_limits"]
        self.assertEqual((limit["max_a"]["value"], limit["raised"]["max_a"]["value"]), (0.6, 1.6))
        ports = {p["id"]: p["max_a"] for p in part["pins"] if p["id"] in limit["pins"]}
        self.assertEqual(ports, {f"USB{i}.1": None for i in range(1, 5)})

    def test_the_switch_of_the_power_board_is_said(self):
        """In parallel with the pins of the emergency stop: on, this one cuts nothing."""
        part = library.parts()["mjpower-ss"]
        self.assertEqual(part["own_switches"], [{"id": "SW1", "pins": ["J2.3", "J2.4"]}])
        self.assertIn("SW1", {q["ref"] for q in part["board"]["placed"]})
        self.assertIn("only while the small switch of the board itself is off", part["summary"]["en"])
        self.assertIn("solo si el interruptor pequeño de la propia placa está apagado", part["summary"]["es"])

    def test_the_mouths_of_the_power_board_are_where_their_sheets_say(self):
        """Its XT90 is 27.10 mm long and has its holes 2.50 from its back (Amass, 2026V0E, p. 1); the header of its switch is 6.6 high (JST, ePH, p. 4)."""
        at = {c["id"]: c["at"] for c in library.parts()["mjpower-ss"]["connectors"]}
        self.assertEqual((at["P7"], at["J2"][2]), ([-34.9, 4.9, 5.2], 6.6))

    def test_the_directions_of_a_connector_are_square(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                for c in p["connectors"]:
                    self.assertAlmostEqual(math.hypot(*c["out"]), 1)
                    self.assertAlmostEqual(math.hypot(*c["along"]), 1)
                    self.assertAlmostEqual(sum(a * b for a, b in zip(c["out"], c["along"])), 0)
                    self.assertEqual(c["pitch_mm"] > 0, c["ways"] > 1)

    def test_two_rows_are_full_and_no_two_ways_are_in_one_place(self):
        two = set()
        for p in library.parts().values():
            for c in p["connectors"]:
                with self.subTest(p["id"], connector=c["id"]):
                    if c["rows"] == 2:
                        two.add(p["id"])
                        self.assertEqual(c["ways"] % 2, 0)
                    self.assertNotIn("2x", c["family"])
                    self.assertEqual(len({tuple(round(v, 3) for v in library.way_at(c, i)) for i in range(1, c["ways"] + 1)}), c["ways"])
        self.assertEqual(two, {"raspberry-pi-5", "raspberry-pi-zero-2-w"})

    def test_the_parts_of_a_board_are_on_it(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                if p["board"]:
                    xs, ys = zip(*p["board"]["outline"])
                    for q in p["board"]["placed"]:
                        self.assertTrue(min(xs) <= q["at"][0] <= max(xs) and min(ys) <= q["at"][1] <= max(ys), q["ref"])
                    self.assertEqual(len(p["board"]["placed"]), len({q["ref"] for q in p["board"]["placed"]}))

    def test_the_long_side_of_what_has_legs_goes_from_the_legs_to_the_tab(self):
        """In the footprints of mjpower-ss the legs of the D2PAK are at X = -6.4 and its tab at 3.8; those of the TO-277A, at Y = 2.75 and -1."""
        placed = library.parts()["mjpower-ss"]["board"]["placed"]
        sizes = {package: {tuple(q["size_mm"][:2]) for q in placed if q["package"] == package} for package in ("D2PAK", "TO-277A")}
        self.assertEqual(sizes, {"D2PAK": {(15.3, 10)}, "TO-277A": {(4.6, 6.5)}})

    def test_a_model_is_there_with_its_notice(self):
        notice = (library.HERE / "models" / "README.md").read_text(encoding="utf-8")
        for p in library.parts().values():
            with self.subTest(p["id"]):
                if p["model"]:
                    file = library.HERE / p["model"]
                    data = file.read_bytes()
                    self.assertEqual(data[:4], b"glTF")
                    self.assertLess(len(data), 1_000_000)
                    self.assertTrue(p["drawn"]["licence"])
                    self.assertIn(file.name, notice)
                    size = int.from_bytes(data[12:16], "little")
                    scene = json.loads(data[20:20 + size])
                    box = [(a["min"], a["max"]) for a in scene["accessors"] if a.get("type") == "VEC3" and "min" in a]
                    wide = max(hi[0] for _, hi in box) - min(lo[0] for lo, _ in box)
                    xs = [x for x, _ in p["board"]["outline"]]
                    self.assertAlmostEqual(wide, max(xs) - min(xs), delta=2)    # in millimetres, and in its frame

    def test_what_is_of_others_is_in_the_readme(self):
        readme = (library.HERE / "README.md").read_text(encoding="utf-8")
        for p in library.parts().values():
            with self.subTest(p["id"]):
                if p["drawn"]["licence"]:
                    repo = re.match(r"https://github\.com/[^/]+/[^/]+", p["drawn"]["from"])[0]
                    self.assertIn(f"`{p['id']}`", readme)
                    self.assertIn(repo, readme)

    def test_the_two_languages_are_there(self):
        for p in library.parts().values():
            with self.subTest(p["id"]):
                for t in [p["summary"], p["drawn"]["note"], *(b["name"] for b in p["banks"])]:
                    self.assertTrue(t is None or (t["en"].strip() and t["es"].strip()))


if __name__ == "__main__":
    unittest.main()
