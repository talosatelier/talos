"""A chain of servos on their board: the supply gets into each one by a connector and goes on by the other."""
import unittest

from .bench import Bench


def chain(servos=2, amps=1.0):
    """A battery, a regulator to 5 V, the board and the servos, one after another, each stretch with its own line."""
    b = Bench(empty=True)
    b.put("battery", "tattu-funfly-6s-1300")
    b.put("reg", "pololu-4091-d36v50f5")
    b.put("board", "openrb-150")
    b.net("bat", "power", "battery:XT60.1", "reg:J1.4")
    b.net("five", "power", "reg:J1.1", "board:J4.2")
    b.net("gnd", "ground", "battery:XT60.2", "reg:J1.2", "board:J4.1")
    back, data = "board:J8", ["board:J8.3"]
    for i in range(1, servos + 1):
        b.put(f"s{i}", "xl330-m288-t", max_a=amps)
        b.net(f"v{i}", "power", f"{back}.2", f"s{i}:TTL-A.2")
        b.net(f"d{i}", "servo", f"{back}.3", f"s{i}:TTL-A.3")
        b.nets["gnd"]["pins"].append(f"s{i}:TTL-A.1")
        back = f"s{i}:TTL-B"
    return b


class Servos(unittest.TestCase):
    def errors(self, b):
        return {f["code"] for f in b.check()["findings"] if f["level"] == "error"}

    def test_a_chain_that_is_right_breaks_no_rule(self):
        self.assertEqual(self.errors(chain()), set())

    def test_the_first_servo_carries_the_current_of_all(self):
        self.assertEqual(self.errors(chain(3)), set())
        b = chain(4)                                                # 4 A by a port that gives 3
        self.assertEqual(self.errors(b), {"too_much_current"})
        self.assertIn("board", b.lit("too_much_current"))

    def test_with_the_lines_as_one_net_it_says_the_same(self):
        b = chain(4)
        b.nets["v1"]["pins"] += [p for i in (2, 3, 4) for p in b.nets[f"v{i}"]["pins"]]
        b.design["nets"] = [n for n in b.design["nets"] if n["id"] not in ("v2", "v3", "v4")]
        self.assertEqual(self.errors(b), {"too_much_current"})

    def test_two_ports_of_the_board_share_what_it_gives(self):
        b = chain(2, amps=1.6)
        b.nets["v2"]["pins"][0], b.nets["d2"]["pins"][0] = "board:J9.2", "board:J9.3"
        self.assertEqual(self.errors(b), {"too_much_current"})

    def test_nobody_feeds_the_chain(self):
        b = chain()
        b.off("reg:J1.1")
        self.assertEqual(self.errors(b), {"no_supply"})
        self.assertIn("board:J4.2", b.lit("no_supply"))

    def test_a_chain_of_servos_alone_is_not_fed_by_itself(self):
        b = chain()
        b.off("board:J8.2")
        self.assertIn("no_supply", self.errors(b))

    def test_the_voltage_of_the_terminal_gets_to_the_servos(self):
        b = chain()
        b.nets["bat"]["pins"] = ["battery:XT60.1", "board:J4.2"]
        b.off("reg:J1.1")
        lit = b.lit("supply_out_of_range")
        self.assertLessEqual({"board:J4.2", "s1:TTL-A.2", "s2:TTL-A.2"}, lit)

    def test_two_supplies_at_the_two_ends_of_a_chain(self):
        b = chain()
        b.put("other", "pololu-4091-d36v50f5")
        b.nets["bat"]["pins"].append("other:J1.4")
        b.nets["gnd"]["pins"].append("other:J1.2")
        b.net("end", "power", "other:J1.1", "s2:TTL-B.2")
        self.assertEqual(self.errors(b), {"supplies_in_parallel"})

    def test_a_line_of_3v3_that_gets_5v_from_the_servos(self):
        b = chain()
        b.nets["d1"]["pins"].append("board:J6.9")                   # D0, which takes 3.3 V: the data wire has 5 V
        b.put("pi", "raspberry-pi-5")
        b.nets["d1"]["pins"].append("pi:J8.11")
        self.assertIn("level_too_high", self.errors(b))


if __name__ == "__main__":
    unittest.main()
