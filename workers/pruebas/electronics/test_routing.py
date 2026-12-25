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
        """HELUKABEL SiFF, as in docs/electronics/components.md. It does not have 26 and 28 AWG, and the description says so."""
        said = {}
        for row in (foc_biped.Path(__file__).resolve().parents[3] / "docs/electronics/components.md").read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in row.strip("|").split("|")]
            if len(cells) == 6 and cells[0].isdigit() and int(cells[0]) in foc_biped.OUTSIDE:
                said[int(cells[0])] = None if cells[3] == "not in the sheet" else float(cells[3])
        self.assertEqual({k: v for k, v in foc_biped.OUTSIDE.items() if said[k]}, {k: v for k, v in said.items() if v})
        self.assertEqual([k for k, v in said.items() if not v], [26, 28])
        self.assertEqual(TIGHTEST, 5)


if __name__ == "__main__":
    unittest.main()
