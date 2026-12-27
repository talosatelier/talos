"""What is worked out of a wire, against figures worked out by hand; and where the ways of a connector are."""
import math
import unittest

from talos_trabajadores.electronics import harness as H, library


def arc(radius, step=0.05):
    return [[radius * math.cos(a * step), radius * math.sin(a * step), 0] for a in range(20)]


class Harness(unittest.TestCase):
    def test_length(self):
        self.assertEqual(H.length([[0, 0, 0], [3, 4, 0], [3, 4, 12]]), 17)

    def test_the_section_of_a_gauge(self):
        self.assertAlmostEqual(H.section_mm2(36), math.pi / 4 * 0.127 ** 2)
        self.assertAlmostEqual(H.section_mm2(12), 3.31, 2)          # ASTM B258
        self.assertAlmostEqual(H.section_mm2(24), 0.205, 3)

    def test_the_resistance_of_a_metre(self):
        wire = {"awg": 24, "d_mm": 1.4, "path_mm": [[0, 0, 0], [1000, 0, 0]]}
        self.assertAlmostEqual(H.measure(wire)["resistance_ohm"], 0.0842, 4)    # 84.2 mΩ/m
        self.assertIsNone(H.measure({**wire, "awg": None})["resistance_ohm"])

    def test_the_radius_of_an_arc(self):
        for r in (5, 20, 80):
            self.assertAlmostEqual(H.tightest(arc(r)), r, delta=0.01 * r)

    def test_a_straight_one_has_no_radius(self):
        self.assertIsNone(H.measure({"awg": 24, "d_mm": 1.4, "path_mm": [[0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 0, 0], [3, 0, 0]]})["min_radius_mm"])

    def test_a_corner_is_as_tight_as_its_sides_let(self):
        self.assertAlmostEqual(H.tightest([[0, 0, 0], [10, 0, 0], [10, 4, 0]]), 2)
        self.assertAlmostEqual(H.tightest([[0, 0, 0], [10, 0, 0], [0, 0, 0]]), 0, 3)    # back on itself


def along(path, step):
    """The same path with a point every so many millimetres, and its two ends."""
    whole = H.length(path)
    n, out, done, i = round(whole / step), [], 0.0, 0
    for k in range(n + 1):
        x = whole * k / n
        while i < len(path) - 2 and done + math.dist(path[i], path[i + 1]) < x:
            done += math.dist(path[i], path[i + 1])
            i += 1
        t = (x - done) / math.dist(path[i], path[i + 1])
        out.append([a + (b - a) * t for a, b in zip(path[i], path[i + 1])])
    return out


def hook(radius):
    """Straight, half a turn of this radius and straight again."""
    turn = [[radius * math.sin(a * math.pi / 2000), radius * (1 - math.cos(a * math.pi / 2000)), 0] for a in range(2001)]
    return [[-30, 0, 0], *turn, [-30, 2 * radius, 0]]


class Misplaced(unittest.TestCase):
    """A row of four contacts, 2.54 mm apart: a ground, 5 V, another ground of the same line, and one with nothing."""
    AT = {f"b:J.{i}": [2.54 * i, 0, 0] for i in (1, 2, 3, 4)}
    LINE = {"b:J.1": "gnd", "b:J.2": "5v", "b:J.3": "gnd"}

    def of(self, x, pin, y=0.0, at=None, line=None):
        return H.misplaced([("w", [x, y, 0], pin)], at or self.AT, line or self.LINE)

    def test_the_hole_of_another_line(self):
        (who, pin, own, other, far), = self.of(5.08, "b:J.1")
        self.assertEqual((who, pin, other, far), ("w", "b:J.1", "b:J.2", 0))
        self.assertAlmostEqual(own, 2.54)
        self.assertEqual([x[3] for x in self.of(10.16, "b:J.3")], ["b:J.4"])    # nothing is joined there, and it is not its hole either

    def test_its_own(self):
        self.assertEqual(self.of(2.54, "b:J.1"), [])
        self.assertEqual(self.of(2.54, "b:J.1", y=4), [])            # far from it, and from the others more
        self.assertEqual(self.of(2.54 * 1.5, "b:J.1"), [])           # half way
        self.assertEqual(len(self.of(2.54 * 1.55, "b:J.1")), 1)

    def test_another_one_of_its_line_is_no_fault(self):
        self.assertEqual(self.of(7.62, "b:J.1"), [])
        self.assertEqual(self.of(7.62, "b:J.1", at={**self.AT, "c:J.1": [7.62, 0, 0]}, line={**self.LINE, "c:J.1": "5v"}), [])     # nor if one of another line is in that same place

    def test_what_has_no_place_is_left_out(self):
        self.assertEqual(self.of(5.08, "b:J.1", at={**self.AT, "b:J.2": None}), [])
        self.assertEqual(H.misplaced([], self.AT, self.LINE), [])
        self.assertEqual(self.of(0, "b:J.1", at={"b:J.1": None}), [])

    def test_many(self):
        ends = [(i, [2.54 * (1 + i % 2), 0, 0], "b:J.1") for i in range(950)]
        self.assertEqual([x[0] for x in H.misplaced(ends, self.AT, self.LINE)], list(range(1, 950, 2)))

    def test_only_those_that_it_may_be_taken_for(self):
        """Each end is looked at against these, and against its own contact, which may be none of them: a design has 4000 ends, and each one with the contacts of all the others are 16 million."""
        def of(x, pin):
            return [(p, other) for _, p, _, other, _ in H.misplaced([("w", [x, 0, 0], pin)], self.AT, self.LINE, ["b:J.2", "b:J.3"])]
        self.assertEqual(of(5.08, "b:J.1"), [("b:J.1", "b:J.2")])
        self.assertEqual(of(2.54, "b:J.1"), [])                     # on its own one
        self.assertEqual(of(2.54 * 1.45, "b:J.1"), [])
        self.assertEqual(of(7.62, "b:J.1"), [])                     # on another one of its line
        self.assertEqual(of(7.62, "b:J.4"), [("b:J.4", "b:J.3")])
        self.assertEqual(of(10.16, "b:J.4"), [])

    def test_a_path_is_written_from_either_end(self):
        a, b = [0, 0, 0], [100, 0, 0]
        self.assertEqual(H.ends_at([[1, 0, 0], [50, 9, 0], [99, 0, 0]], a, b), ([1, 0, 0], [99, 0, 0]))
        self.assertEqual(H.ends_at([[99, 0, 0], [50, 9, 0], [1, 0, 0]], a, b), ([1, 0, 0], [99, 0, 0]))


class Bend(unittest.TestCase):
    """How tight a wire bends does not depend on how many points its path is drawn with."""
    def test_an_arc_is_as_tight_as_it_is(self):
        for radius in (4, 7, 20):
            for step in (0.2, 0.5, 1):
                with self.subTest(radius, step=step):
                    self.assertAlmostEqual(H.bend(along(hook(radius), step), 1.4), radius, delta=0.05 * radius)

    def test_the_noise_of_the_drawing_is_not_a_bend(self):
        """Points every 0.6 mm, that are 0.05 mm to one side and to the other."""
        path = [[p[0], p[1], 0.05 * (-1) ** i] for i, p in enumerate(along(hook(10), 0.6))]
        self.assertLess(H.tightest(path), 2)
        self.assertAlmostEqual(H.bend(path, 1.4), 10, delta=0.5)

    def test_a_kink_is_seen_however_it_is_drawn(self):
        for name, path in (("corner", [[0, 0, 0], [30, 0, 0], [30, 30, 0]]), ("back on itself", [[0, 0, 0], [30, 0, 0], [0, 0.01, 0]])):
            for step in (0.2, 0.5, 1, 30):
                with self.subTest(name, step=step):
                    self.assertLess(H.bend(along(path, step), 1.4), 0.5 * H.TIGHTEST * 1.4)

    def test_a_kink_close_to_an_end_is_seen(self):
        for step in (0.2, 0.5, 1):
            self.assertLess(H.bend(along([[0, 0, 0], [3, 0, 0], [3, 30, 0]], step), 1.4), 0.5 * H.TIGHTEST * 1.4)

    def test_two_points_or_the_same_one_twice(self):
        self.assertIsNone(H.bend([[0, 0, 0], [10, 0, 0]], 1.4))
        self.assertIsNone(H.bend([[0, 0, 0], [0, 0, 0]], 1.4))


class Ways(unittest.TestCase):
    def test_one_row(self):
        c = {"family": "JST-GH", "ways": 3, "rows": 1, "at": [10, 0, 2], "out": [0, 1, 0], "along": [-1, 0, 0], "pitch_mm": 1.25}
        self.assertEqual([library.way_at(c, i) for i in (1, 2, 3)], [[11.25, 0, 2], [10, 0, 2], [8.75, 0, 2]])

    def test_two_rows(self):
        c = {"family": "header-2.54", "ways": 40, "rows": 2, "at": [0, 0, 8], "out": [0, 0, 1], "along": [1, 0, 0], "pitch_mm": 2.54}
        first, second, third, last = (library.way_at(c, i) for i in (1, 2, 3, 40))
        self.assertEqual((first[0], first[1]), (-9.5 * 2.54, -1.27))
        self.assertEqual((second[0], second[1]), (-9.5 * 2.54, 1.27))
        self.assertAlmostEqual(third[0] - first[0], 2.54)
        self.assertEqual((last[0], last[1]), (9.5 * 2.54, 1.27))


if __name__ == "__main__":
    unittest.main()
