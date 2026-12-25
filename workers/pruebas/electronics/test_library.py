"""The parts of the library hold together: what their pins, their lines, their banks and their figures name is there."""
import json
import math
import re
import unittest

from talos_trabajadores.electronics import library
from talos_trabajadores.electronics.library.boards import BOARDS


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
                known = {s["id"] for s in p["sources"]}
                for f in figures(p):
                    if f["origin"] == "source":
                        self.assertIn(f.get("source"), known, f)

    def test_the_figures_of_a_board_are_those_that_were_written(self):
        """A quiescent current of 0.2 mA is not 0: only the drawing is rounded. The JSON has what `boards.py` says, letter by letter."""
        for ident, say in BOARDS.items():
            part = library.parts()[ident]
            with self.subTest(ident):
                for field in ("name", "maker", "kind", "summary", "drawn", "banks", "electrical", "sources"):
                    self.assertEqual(part[field], json.loads(json.dumps(say[field])), field)

    def test_the_figures_of_the_pins_of_a_board_are_those_that_were_written(self):
        for ident, say in BOARDS.items():
            part, seen = library.parts()[ident], 0
            line = {p: k for k in say["lines"].values() if "id" in k for x in part["links"] if x["id"] == k["id"] for p in x["pins"]}
            for p in part["pins"]:
                wanted = {**line.get(p["id"], {}).get("pin", {}), **say["pins"].get(p["id"], {})}
                for field in {"max_a", "max_v", "level_v", "type", "needed", "source"} & set(wanted):
                    with self.subTest(ident, pin=p["id"], field=field):
                        self.assertEqual(p[field], wanted[field])
                        seen += 1
            self.assertGreater(seen, 5, ident)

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
