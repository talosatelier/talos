"""A chain of servos on their board: the supply gets into each one by a connector and goes on by the other."""
import time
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

    def test_two_ports_of_the_board_may_share_what_it_gives(self):
        """Its manual says 3 A, and not whether that is of each port: it is a doubt, and it is told as one."""
        b = chain(2, amps=1.6)
        b.nets["v2"]["pins"][0], b.nets["d2"]["pins"][0] = "board:J9.2", "board:J9.3"
        self.assertEqual(self.errors(b), set())
        said, = [f for f in b.check()["findings"] if f["code"] == "too_much_current" and any(a["id"] == "board" for a in f["at"])]
        self.assertEqual(said["level"], "warning")
        self.assertIn("does not say whether that is of each one or of them all together", said["text"]["en"])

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

    def test_the_battery_may_get_in_by_the_xt60_of_the_board(self):
        """It is the line of the terminal: nothing is missing, and the servos get the same."""
        b = chain()
        b.nets["five"]["pins"], b.nets["gnd"]["pins"] = ["reg:J1.1", "board:J5.2"], [p.replace("board:J4.1", "board:J5.1") for p in b.nets["gnd"]["pins"]]
        self.assertEqual(self.errors(b), set())
        b.nets["bat"]["pins"] = ["battery:XT60.1", "board:J5.2"]
        b.off("reg:J1.1")
        self.assertLessEqual({"board:J5.2", "s1:TTL-A.2"}, b.lit("supply_out_of_range"))

    def test_the_serial_port_of_the_board_is_not_that_of_its_pins(self):
        b = chain()
        b.put("pi", "raspberry-pi-5")
        b.nets["gnd"]["pins"].append("pi:J8.6")
        b.net("a", "uart", "pi:J8.8", "board:J12.3")
        b.net("b", "uart", "pi:J8.10", "board:J12.4")
        b.net("c", "uart", "board:J7.8")
        self.assertNotIn("uart_not_crossed", self.errors(b))
        self.assertNotIn("output_against_output", self.errors(b))
        b.nets["a"]["pins"][1] = "board:J12.4"
        b.nets["b"]["pins"][1] = "board:J12.3"
        self.assertIn("output_against_output", self.errors(b))       # TX with TX and RX with RX are one thing, that is said once
        self.assertNotIn("uart_not_crossed", self.errors(b))
        self.assertTrue(any("On «B» they only listen" in f["text"]["en"] for f in b.of("output_against_output")))

    def test_two_supplies_at_the_two_ends_of_a_chain(self):
        b = chain()
        b.put("other", "pololu-4091-d36v50f5")
        b.nets["bat"]["pins"].append("other:J1.4")
        b.nets["gnd"]["pins"].append("other:J1.2")
        b.net("end", "power", "other:J1.1", "s2:TTL-B.2")
        self.assertEqual(self.errors(b), {"supplies_in_parallel", "needed_pin_free"})      # and by that plug there is no minus
        b.nets["gnd"]["pins"].append("s2:TTL-B.1")
        self.assertEqual(self.errors(b), {"supplies_in_parallel"})

    def test_what_hangs_from_two_fuses_at_once_is_counted_once(self):
        b = chain(1)
        b.nets["v1"]["pins"].remove("board:J8.2")
        for i in (1, 2):
            b.put(f"f{i}", "fuse-ato-5a")
            b.nets["v1"]["pins"].append(f"f{i}:OUT.1")
        b.net("before", "power", "board:J8.2", "f1:IN.1", "f2:IN.1")
        b.components["s1"]["settings"]["max_a"] = 2.0               # twice that would be more than the port gives
        self.assertEqual(self.errors(b), set())

    def test_rings_of_fuses_do_not_hang_it(self):
        b = chain(1)
        lines = [f"r{i}" for i in range(12)]
        for n in lines:
            b.net(n, "power")
        for i, n in enumerate(lines):
            for m in lines[:i]:
                b.put(f"{n}{m}", "fuse-ato-5a")
                b.nets[n]["pins"].append(f"{n}{m}:IN.1")
                b.nets[m]["pins"].append(f"{n}{m}:OUT.1")
        b.nets["bat"]["pins"].append("r0r1:IN.1" if "r0r1" in b.components else "r1r0:OUT.1")
        started = time.monotonic()
        b.check()
        self.assertLess(time.monotonic() - started, 5)              # it is 0.02 s; going through each path took minutes

    def test_wires_in_a_ring_say_that_their_current_is_not_known(self):
        b = chain(1)
        ends = ["reg:J1.1", "board:J4.2"]
        b.put("tap", "pololu-4091-d36v50f5")
        b.nets["five"]["pins"].append("tap:J1.4")
        ends.append("tap:J1.4")
        for i in range(3):
            b.design["wires"].append({"id": f"w{i}", "net": "five", "from": ends[i], "to": ends[(i + 1) % 3], "cable": None, "awg": 28, "colour": None,
                                      "d_mm": 1, "path_mm": [[0, 0, 0], [50, 0, 0]]})
        self.assertIn("five", b.lit("not_checkable"))
        b.design["wires"].pop()
        self.assertNotIn("five", b.lit("not_checkable"))

    def test_the_longest_chain(self):
        b = chain(240, amps=0.001)
        self.assertEqual(self.errors(b), set())

    def test_a_line_of_3v3_that_gets_5v_from_the_servos(self):
        b = chain()
        b.nets["d1"]["pins"].append("board:J6.9")                   # D0, which takes 3.3 V: the data wire has 5 V
        b.put("pi", "raspberry-pi-5")
        b.nets["d1"]["pins"].append("pi:J8.11")
        self.assertIn("level_too_high", self.errors(b))


if __name__ == "__main__":
    unittest.main()
