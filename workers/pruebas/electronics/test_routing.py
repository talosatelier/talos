"""The cables of an example are drawn without bending too much, or it is said that they cannot be."""
import unittest

from talos_trabajadores.electronics.examples import foc_biped, routing
from talos_trabajadores.electronics.harness import TIGHTEST, bend

UP, DOWN = [0.0, 0.0, 1.0], [0.0, 0.0, -1.0]


class Bundle(unittest.TestCase):
    def test_a_cable_with_room_bends_as_much_as_it_may(self):
        path, = routing.bundle([([0, 0, 0], UP)], [([80, 0, 0], UP)], [[40, 0, 50]], 2.0, 10.0)
        self.assertGreaterEqual(bend(path, 2.0), 10)
        self.assertEqual((path[0], path[-1]), ([0, 0, 0], [80, 0, 0]))

    def test_one_that_has_no_room_is_said_and_not_drawn(self):
        """It has to turn right round in 4 mm."""
        with self.assertRaisesRegex(routing.TooTight, "it may only to 13 mm"):
            routing.bundle([([0, 0, 0], UP)], [([4, 0, 0], UP)], [[2, 0, 6]], 2.6, 13.0)

    def test_the_example_says_which_cable_it_is(self):
        h = foc_biped.Harness()
        frame = routing.Frame([0, 0, 0])
        h.put("a", "xl330-m288-t", "a", "a", frame, None)
        h.net("gnd", "GND", "ground", 0)
        with self.assertRaisesRegex(routing.TooTight, "^folded: "):
            h.cable("folded", None, None, "ground", [("gnd", "a:TTL-A.1", "a:TTL-A.3", 12, "#24272c")])

    def test_the_wires_are_as_thick_as_the_datasheet_says(self):
        """HELUKABEL SiFF up to 20 AWG, and Alpha Wire under that, as in docs/electronics/components.md."""
        said, thin = {}, {}
        for row in (foc_biped.Path(__file__).resolve().parents[3] / "docs/electronics/components.md").read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in row.strip("|").split("|")]
            if len(cells) == 6 and cells[0].isdigit() and int(cells[0]) in foc_biped.OUTSIDE:
                said[int(cells[0])] = None if cells[3] == "not in the sheet" else float(cells[3])
            if len(cells) == 5 and cells[0].isdigit():
                thin[int(cells[0])] = float(cells[3].split(" ± ")[0]), float(cells[4].split(" × ")[0])
        self.assertEqual(foc_biped.OUTSIDE, {**{k: said[k] for k in (12, 18, 20)}, **{k: v for k, (v, _) in thin.items()}})
        self.assertEqual({k: foc_biped.BEND.get(k, TIGHTEST) for k in thin}, {k: v for k, (_, v) in thin.items()})
        self.assertEqual(TIGHTEST, 5)


if __name__ == "__main__":
    unittest.main()
