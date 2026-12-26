"""The most that gets to each point of a graph: worked out once for all of them, it is the same as asked of each one."""
import math
import random
import unittest

from talos_trabajadores.electronics.flow import Flow, most_flow


class HowMuchGetsThere(unittest.TestCase):
    def test_one_after_another_and_side_by_side(self):
        ways = [("a", "b", 30, ["f"]), ("b", "c", 10, ["g"]), ("b", "d", math.inf, []), ("e", "d", 5, ["h"])]
        flow = Flow(ways, [("a", math.inf, []), ("e", math.inf, [])])
        self.assertEqual(flow.into("c", "x"), (10, ["g"]))          # the smallest of those on its way
        self.assertEqual(flow.into("b", "a"), (0, []))              # and nothing goes back
        self.assertEqual(flow.into("d", "x"), (35, ["f", "h"]))     # by the two at once

    def test_as_one_by_one(self):
        some = random.Random(4)
        for _ in range(1500):
            n, ways = some.randint(2, 9), []
            for i in range(some.randint(1, 12)):
                a, b, most = some.randrange(n), some.randrange(n), some.choice([1, 2, 3, 5, math.inf])
                ways += [(a, b, most, [] if most == math.inf else [f"f{i}"]), (b, a, most, [] if most == math.inf else [f"f{i}"])][:some.randint(1, 2)]
            gives = [(some.randrange(n), some.choice([1, 4, math.inf]), [f"b{i}"]) for i in range(some.randint(1, 3))]
            flow = Flow(ways, gives)
            for a, b in {pair for x, y, *_ in ways if x != y for pair in ((x, y), (y, x))}:
                amps, who = most_flow([*((None, x, most, names) for x, most, names in gives if x != b), *(w for w in ways if b not in w[:2])], None, a)
                got = flow.into(a, b)
                self.assertEqual((got[0], set(got[1]) if amps < math.inf else set()), (amps, set(who)), (ways, gives, a, b))


if __name__ == "__main__":
    unittest.main()
