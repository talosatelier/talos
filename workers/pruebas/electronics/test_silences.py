"""What the rules let through without a word: each bad design here came out clean, or with advice that made it worse. Beside each one goes
the right one, about which nothing is said."""
import copy
import os
import random
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from talos_trabajadores.electronics import examples, library, rules, volts
from talos_trabajadores.electronics.circuit import Circuit

from . import right
from .kit import CAN, CAN_LINKS, I2C, POWER, SPI, UART, Kit, battery, board, driver, figure, motor, part, pin, regulator, text, two_ways


class Quiet(unittest.TestCase):
    def quiet(self, kit, *but):
        """Neither an error nor a warning, but for these."""
        self.assertEqual([(f["code"], f["text"]["en"]) for f in kit.findings if f["level"] != "info" and f["code"] not in but], [])


class NothingIsLeftOut(Quiet):
    """What has to be looked at is told from the pins, the wires and the parts, before any rule looks. What no rule has compared is said."""
    def all_of_it(self):
        """A stop, a regulator, a driver with its motor and two boards that talk, with every figure. It is right."""
        kit = Kit(b=battery(amps=40), s=two_ways("s", "estop", amps=20), r=regulator(efficiency=figure(0.9)), d=driver(), m=motor(), p=board("p", *UART, volts=(4.5, 5.5), amps=0.2), q="p")
        kit.set("d", max_phase_a=10, max_a=5).net("v", "power", "b:X.1", "s:A.1").net("on", "power", "s:B.1", "r:I.1", "d:J.1").net("five", "power", "r:O.1", "p:J.1", "q:J.1")
        kit.net("g", "ground", "b:X.2", "r:I.2", "d:J.2", "p:J.2", "q:J.2").net("tx", "uart", "p:J.3", "q:J.4").net("rx", "uart", "p:J.4", "q:J.3")
        for i in (1, 2, 3):
            kit.net(f"p{i}", "phase", f"d:X{i}.1", f"m:PH.{i}")
        return kit.wired(12)

    def test_a_design_that_is_right_and_has_its_figures_is_not_told_anything(self):
        self.assertEqual(self.all_of_it().findings, [])

    def test_without_any_of_its_rules_it_is_said_that_nobody_has_looked(self):
        """However a rule goes wrong, or whatever it does not choose, the count is not kept by it."""
        rest = list(rules.ALL)
        for code, left in (("supply_out_of_range", {"s:A.1", "r:I.1", "d:J.1", "p:J.1", "q:J.1"}), ("level_too_high", {"p:J.3", "p:J.4", "q:J.3", "q:J.4"}),
                           ("supplies_in_parallel", {"b:X.1", "r:O.1"}), ("breaks_too_much", {"s"}), ("too_much_current", {"b", "r", "d", "m", *(f"w{i}" for i in range(5)), "w11", "w12", "w13"})):
            with self.subTest(code):
                with mock.patch.object(rules, "ALL", [r for r in rest if r[0] != code]):
                    self.assertLessEqual(left, self.all_of_it().lit("not_checkable", "info"))

    def test_what_is_asked_is_told_from_the_pins(self):
        """Each contact that is joined to something, whatever its line is written as, and each wire that carries a supply or a phase."""
        for function in ("power", "ground", "phase", "gpio", "can"):
            kit = self.all_of_it()
            for n in kit.design["nets"]:
                n["function"] = function
            c = Circuit(kit.design, {**library.parts(), **kit.parts})
            pins = {p for n in kit.design["nets"] for p in n["pins"] if c.pin[p]["function"] not in ("ground", "phase")}
            asked = {q: {x for a, x in c.open if a == q} for q in ("volts", "amps", "phase")}
            self.assertEqual((asked["volts"], asked["phase"]), (pins, {"d", "m"}))
            self.assertLessEqual({w["id"] for w in kit.design["wires"] if w["net"] in ("v", "on", "five", "p1", "p2", "p3")}, asked["amps"])

    def looked_at(self, kit, *who):
        """Something is said of these, whatever it is."""
        lit = {a["id"] for f in kit.findings for a in f["at"]}
        self.assertLessEqual(set(who), lit, [f["text"]["en"] for f in kit.findings])

    def test_a_supply_pin_however_it_is_written(self):
        """Of the library: a way in that is `passive`, one of 3.3 V made by its board, and one that goes both ways."""
        for part_, way, ground, fed in (("openrb-150", "J7.13", "J4.1", None), ("openrb-150", "J1.1", "J4.1", None), ("moteus-c1", "SWD1.6", "J1.2", "J1.1"), ("raspberry-pi-5", "J8.2", "J8.6", None)):
            for function in ("power", "ground", "control", "phase"):
                with self.subTest(part_, way=way, function=function):
                    kit = Kit(b=battery(), x=part_).net("v", function, "b:X.1", f"x:{way}", *([f"x:{fed}"] if fed else [])).net("g", "ground", "b:X.2", f"x:{ground}").wired(12)
                    self.looked_at(kit, f"x:{way}")
        self.looked_at(Kit(b=battery(), x="moteus-c1").net("v", "power", "b:X.1", "x:J1.1").net("g", "ground", "b:X.2", "x:J1.2", "x:SWD1.6").wired(12), "x:SWD1.6")

    def test_a_pin_that_is_not_connected_inside(self):
        nc = board("nc", pin("K.1", "gpio", "not_connected"))
        self.looked_at(Kit(b=battery(), x=nc).net("v", "power", "b:X.1", "x:J.1", "x:K.1").net("g", "ground", "b:X.2", "x:J.2").wired(), "x:K.1")

    def test_a_motor_on_the_supply(self):
        kit = Kit(b=battery(), m=motor(), l=board()).net("v", "power", "b:X.1", "l:J.1", "m:PH.1").net("g", "ground", "b:X.2", "l:J.2", "m:PH.2", "m:PH.3").wired()
        self.looked_at(kit, "m", "m:PH.1", "m:PH.2")

    def test_a_motor_that_does_not_say_what_it_takes_and_a_driver_that_does_not_say_what_it_gives(self):
        for amps, takes in ((20, None), (None, 5), (None, None)):
            kit = Kit(b=battery(), d=driver("d", amps), m=motor("m", takes)).fed("d").set("d", max_phase_a=20)
            for i in (1, 2, 3):
                kit.net(f"p{i}", "phase", f"d:X{i}.1", f"m:PH.{i}")
            self.looked_at(kit.wired(8), *(["d"] if amps is None else []), "m")


class ShortCircuits(Quiet):
    def two(self, plus, minus):
        """A battery and a board, whose lines have also these pins."""
        return Kit(b=battery(), l=board()).net("v", "power", *plus).net("g", "ground", *minus).wired()

    def test_the_right_one_says_nothing(self):
        self.quiet(self.two(["b:X.1", "l:J.1"], ["b:X.2", "l:J.2"]))

    def test_the_plus_and_the_minus_of_a_battery_on_one_line(self):
        for plus, minus in ((["l:J.1"], ["b:X.1", "b:X.2", "l:J.2"]), (["b:X.1", "l:J.1", "b:X.2"], ["l:J.2"])):
            with self.subTest(plus):
                kit = self.two(plus, minus)
                self.assertLessEqual({"b:X.1", "b:X.2"}, kit.lit("short_circuit", "error"))
                self.assertNotIn("Join", kit.said("no_common_ground"))   # that would be joining what is already burning

    def test_another_battery_with_both_on_the_ground_while_the_first_one_works(self):
        kit = Kit(b=battery(), b2="cell", l=board()).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2", "b2:X.1", "b2:X.2").wired()
        self.assertEqual(kit.lit("short_circuit", "error") & {"b:X.1", "b2:X.1", "b2:X.2"}, {"b2:X.1", "b2:X.2"})

    def test_the_way_out_of_a_regulator_on_the_ground(self):
        kit = Kit(b=battery(), r=regulator()).net("v", "power", "b:X.1", "r:I.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.1").wired()
        self.assertIn("r:O.1", kit.lit("short_circuit", "error"))

    def test_past_a_plug_a_fuse_or_a_closed_switch(self):
        for kind in ("connector", "fuse", "switch"):
            with self.subTest(kind):
                kit = Kit(b=battery(), p=two_ways("p", kind), l=board()).net("v", "power", "b:X.1", "l:J.1", "p:A.1").net("g", "ground", "b:X.2", "l:J.2", "p:B.1").wired()
                self.assertLessEqual({"b:X.1", "b:X.2"}, kit.lit("short_circuit", "error"))

    def test_the_two_wires_of_a_board_the_other_way_round(self):
        kit = self.two(["b:X.1", "l:J.2"], ["b:X.2", "l:J.1"])
        found, = kit.of("short_circuit", "error")                   # it is one mistake, and it is said once
        self.assertIn("the other way round", found["text"]["en"])
        self.assertLessEqual({"l:J.1", "l:J.2"}, kit.lit("short_circuit"))

    def test_an_output_on_a_supply_or_on_the_ground(self):
        for net in ("v", "g"):
            with self.subTest(net):
                kit = Kit(b=battery(volts=(5, 5)), m=board("m", *UART)).fed("m")
                self.assertNotIn("short_circuit", kit.codes())
                kit = Kit(b=battery(volts=(5, 5)), m=board("m", *UART)).fed("m")
                next(n for n in kit.design["nets"] if n["id"] == net)["pins"].append("m:J.3")
                self.assertIn("m:J.3", kit.lit("short_circuit", "error"))

    def test_a_pin_tied_high_or_low_is_no_short_circuit(self):
        """An address, or a way of starting, is chosen so."""
        kit = Kit(b=battery(volts=(3.3, 3.3)), m=board("m", pin("J.3", "gpio", "bidir", 3.3, 3.6), pin("J.4", "control", "in", 3.3, 3.6)))
        kit.net("v", "power", "b:X.1", "m:J.1", "m:J.3").net("g", "ground", "b:X.2", "m:J.2", "m:J.4").wired()
        self.quiet(kit)

    def test_the_rail_that_a_board_makes_on_the_ground(self):
        """The 3.3 V of a moteus, by a pin that is written as `passive`."""
        kit = Kit(b=battery(volts=(24, 24)), m="moteus-c1").set("m", max_a=2).net("v", "power", "b:X.1", "m:J1.1").net("g", "ground", "b:X.2", "m:J1.2", "m:SWD1.6").wired(14)
        self.assertIn("m:SWD1.6", kit.lit("short_circuit", "error"))

    def test_one_the_other_way_round_does_not_accuse_the_ones_that_are_right(self):
        kit = Kit(b=battery(), d1=board("d"), d2="d", d3="d").net("v", "power", "b:X.1", "d1:J.1", "d2:J.1", "d3:J.2").net("g", "ground", "b:X.2", "d1:J.2", "d2:J.2", "d3:J.1").wired()
        found, = [f for f in kit.findings if f["level"] != "info"]
        self.assertIn("the other way round", found["text"]["en"])
        self.assertEqual({a["id"].split(":")[0] for a in found["at"]}, {"d3"})

    def test_two_diodes_one_after_the_other_from_the_plus_to_the_ground(self):
        diode = part("d", "connector", [pin("A.1", "power", "passive", None, 60, 5), pin("K.1", "power", "passive", None, 60, 5)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=5)
        kit = Kit(b=battery(), l=board(), d1=diode, d2="d").net("v", "power", "b:X.1", "l:J.1", "d1:A.1").net("m", "power", "d1:K.1", "d2:A.1").net("g", "ground", "b:X.2", "l:J.2", "d2:K.1").wired()
        self.assertLessEqual({"d1", "d2"}, kit.lit("short_circuit", "error"))
        self.assertEqual(kit.codes(), {"short_circuit"})
        kit.design["nets"][0]["pins"][2], kit.design["nets"][2]["pins"][2] = "d2:K.1", "d1:A.1"
        kit.design["wires"] = []
        del kit.findings
        self.quiet(kit.wired())                                     # and the other way round, they take away what a coil gives back

    def test_the_diode_of_a_board_is_not_turned_round(self):
        """Its 5 V, that come from its USB by a diode of its own, on the ground."""
        esp = board("e", pin("V.1", "power", "power_out", 5), links=[("power", "J.1", "V.1", "one_way")], volts=(4.5, 5.5))
        kit = Kit(b=battery(volts=(5, 5)), e=esp).net("v", "power", "b:X.1", "e:J.1").net("g", "ground", "b:X.2", "e:J.2", "e:V.1").wired()
        self.assertIn("e:V.1", kit.lit("short_circuit", "error"))
        self.assertNotIn("Turn it round", kit.said("short_circuit"))

    def test_a_diode_from_the_plus_to_the_ground(self):
        """The one that goes the other way, from the ground to the plus, takes away what a coil gives back: it is right."""
        diode = part("d", "connector", [pin("A.1", "power", "passive", None, 60, 5), pin("K.1", "power", "passive", None, 60, 5)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=5)
        for a, k, right in (("g", "v", True), ("v", "g", False)):
            with self.subTest(right=right):
                kit = Kit(b=battery(), l=board(), d=diode).fed("l")
                for net, p in ((a, "d:A.1"), (k, "d:K.1")):
                    next(n for n in kit.design["nets"] if n["id"] == net)["pins"].append(p)
                self.assertEqual("short_circuit" in kit.codes("error"), not right, kit.findings)
                if right:
                    self.quiet(kit)

    def test_a_negative_supply_that_says_so_is_none(self):
        """The plus of the second battery is on the ground, and its line says -12 V."""
        kit = Kit(b=battery("cell", (12, 12)), b2="cell", l=board("l", pin("J.3", "power", "passive", -12), volts=(10, 14)))
        kit.net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2", "b2:X.1").net("neg", "power", "b2:X.2", "l:J.3", volts=-12).wired()
        self.quiet(kit)                                             # and the first one does not stand on it: its plus is at 12 V

    def split(self, kind="power_in", level=-12, said=None, most=5, amps=1, half=None):
        """+12 and -12 V, of two batteries: the plus of the second one is on the ground."""
        kit = Kit(b=battery("cell", (12, 12), most), b2="cell", l=board("l", pin("J.3", "power", kind, level), volts=(10, 14), amps=amps))
        ground = ["b:X.2", "l:J.2", "b2:X.1"]
        if half:
            kit.put("h", half)
            ground.append("h:J.2")
        return kit.net("v", "power", "b:X.1", "l:J.1", *(["h:J.1"] if half else [])).net("g", "ground", *ground).net("neg", "power", "b2:X.2", "l:J.3", volts=said).wired()

    def test_a_split_supply_can_be_written_clean(self):
        for kind in ("power_in", "passive", "bidir"):
            for said in (None, -12):
                with self.subTest(kind, said=said):
                    self.assertEqual(self.split(kind, said=said).findings, [])
        self.assertEqual(self.split(half=board("h", volts=(10, 14), amps=3.5)).findings, [])    # what only takes from the upper one does not go through the lower one

    def test_a_pin_that_does_not_say_that_it_is_of_a_voltage_under_the_ground(self):
        kit = self.split(level=None)
        self.assertEqual((kit.codes("error"), kit.lit("supply_out_of_range")), ({"supply_out_of_range"}, {"l:J.3", "neg"}))
        self.assertIn("write in its part the voltage of that pin, with its minus sign", kit.said("supply_out_of_range"))
        for f in kit.findings:                                      # its board is well joined: to swap its two wires would burn it
            self.assertNotIn("wap the two wires", f["text"]["en"])
        self.assertEqual(self.split(level=-8).codes("warning"), {"supply_out_of_range"})        # one of -8 V that gets -12
        self.assertEqual(self.split(level=-5).codes("error"), {"supply_out_of_range"})          # and one of -5, over twice

    def test_what_it_takes_goes_by_the_supply_under_the_ground_too(self):
        """The 3 A of an amplifier of ±12 V get in by the one over the ground and get out by the one under it: a thin wire there is as bad as in the other."""
        kit = self.split(amps=3)
        for w in kit.design["wires"]:
            w["awg"] = 28 if w["net"] == "neg" else 14
        self.assertIn("may carry 3.0 A", kit.said("too_much_current", "error"))
        self.assertTrue({w["id"] for w in kit.design["wires"] if w["net"] == "neg"} & kit.lit("too_much_current", "error"))


class OnTheirOwn(unittest.TestCase):
    """The voltages, without a design."""
    def test_a_supply_on_its_own_minus_holds_nothing_up(self):
        x = volts.Volts([("a", "a", (5, 5)), ("b", "a", (12, 12))], [("a", "c")], ["a"])
        self.assertEqual((x.live, x.between("b", "a")), ({"b"}, ((12, 12), True)))       # neither on that point nor past the diode is there a voltage


class TheOtherWayRound(Quiet):
    """That nothing feeds it, and that its supply is to be joined to one of its ways in, is what must not be said of what has its plus on the minus: it would join the plus to the minus."""
    LOOK = ("the other way round", "turned round", "changed over", "changes its lines over")

    def only(self, kit, *who):
        """One finding, that is of these, and none about what comes of it."""
        self.assertEqual([(f["code"], f["text"]["en"]) for f in kit.findings if f["level"] != "info" and f["code"] != "short_circuit"], [])
        found, = kit.of("short_circuit", "error")
        self.assertTrue(any(words in found["text"]["en"] for words in self.LOOK), found["text"]["en"])
        self.assertEqual({a["id"].split(":")[0] for a in found["at"] if a["kind"] != "net"}, set(who))
        return found["text"]["en"]

    def hands_on(self, level):
        """A controller whose way in also gives, as that of an OpenRB: it hands on what gets in to two servos."""
        both = [pin("J.1", "power", "power_in", level, 12), pin("J.2", "ground", "passive", 0), pin("S1.1", "power", "bidir", level), pin("S1.2", "ground", "passive", 0), pin("S2.1", "power", "bidir", level), pin("S2.2", "ground", "passive", 0)]
        return part("rb", "mcu_board", both, ("power", "J.1", "S1.1", "S2.1"), ("ground", "J.2", "S1.2", "S2.2"), volts=(3.7, 12.6), amps=1)

    def test_a_controller_that_hands_on_what_gets_in(self):
        """Its plus is a pin that takes and gives, of no known voltage: on the ground, it was taken for a supply, and then nothing had a voltage."""
        for level in (None, 5):
            for written in (5, None):
                with self.subTest(level=level, written=written):
                    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), rb=self.hands_on(level), s1=board("s", volts=(3.7, 6), amps=0.3), s2="s")
                    kit.net("v", "power", "b:X.1", "r:I.1").net("o", "power", "r:O.1", "rb:J.2", volts=written).net("g", "ground", "b:X.2", "r:I.2", "rb:J.1")
                    for i in (1, 2):
                        kit.net(f"v{i}", "power", f"rb:S{i}.1", f"s{i}:J.1", volts=written).net(f"g{i}", "ground", f"rb:S{i}.2", f"s{i}:J.2")
                    self.assertNotIn("one of its ways in", " ".join(f["text"]["en"] for f in kit.findings))
                    self.only(kit.wired(14), "rb")

    def test_the_way_out_of_what_gives(self):
        """The Nano on it takes and gives by one pin, and what it is on is the ground of what feeds it."""
        nano = part("nano", "mcu_board", [pin("K.1", "power", "bidir", 5, 5.5), pin("K.2", "ground", "passive", 0)], volts=(4.5, 5.5), amps=0.1)
        kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), n=nano).net("v", "power", "b:X.1", "r:I.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.1", "n:K.2").net("o", "power", "r:O.2", "n:K.1").wired(14)
        self.assertIn("«r» has its output the other way round", self.only(kit, "r"))

    def test_one_that_also_measures_a_voltage(self):
        """A current sensor: what it measures is over its ground all the same, and that does not make its supply right."""
        sensor = board("ina", pin("K.1", "power", "passive", None, 26), pin("K.2", "power", "passive", None, 26), volts=(3, 5.5), amps=0.001, kind="imu", links=[("power", "K.1", "K.2")])
        kit = Kit(b=battery(volts=(12, 12)), r=regulator(level=3.3, efficiency=figure(0.9)), i=sensor, l=board("l", volts=(9, 14)), m=board("m", volts=(3, 3.6)))
        kit.net("v", "power", "b:X.1", "r:I.1", "i:K.1").net("w", "power", "i:K.2", "l:J.1").net("o", "power", "r:O.1", "i:J.2", "m:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2", "m:J.2", "i:J.1").wired(14)
        self.assertIn("the other way round", " ".join(f["text"]["en"] for f in kit.of("short_circuit", "error")))
        self.assertNotIn("no_supply", kit.codes())

    def test_with_no_voltage_known(self):
        kit = Kit(b=battery(volts=(None, None)), d1=board("d", volts=(None, None)), d2="d", d3="d").net("v", "power", "b:X.1", "d1:J.1", "d2:J.1", "d3:J.2").net("g", "ground", "b:X.2", "d1:J.2", "d2:J.2", "d3:J.1").wired()
        kit.parts["cell"]["pins"][0]["level_v"] = None
        self.only(kit, "d3")

    def test_what_is_wrong_besides_is_seen(self):
        """Another board does not take the voltage of the line, and the one that is turned does not take it either: both are said, as if it were already right."""
        kit = Kit(b=battery(volts=(24, 24)), d1=board("d"), d2=board("low", volts=(3, 12)), d3="low").net("v", "power", "b:X.1", "d1:J.1", "d2:J.1", "d3:J.2").net("g", "ground", "b:X.2", "d1:J.2", "d2:J.2", "d3:J.1").wired()
        self.assertEqual(kit.lit("supply_out_of_range", "error"), {"d2:J.1", "d3:J.1", "v"})
        self.assertIn("With that put right: «d3» gets 24 V", kit.said("supply_out_of_range"))

    def test_a_short_circuit_hides_nothing_of_the_rest(self):
        """The fault of another place is said with it and without it."""
        for more in ((), ("d1:J.2",)):
            kit = Kit(b=battery(volts=(24, 24)), d1=board("d"), d2=board("low", volts=(3, 12))).net("v", "power", "b:X.1", "d1:J.1", "d2:J.1", *more).net("g", "ground", "b:X.2", "d2:J.2", *(() if more else ("d1:J.2",))).wired()
            with self.subTest(more):
                self.assertIn("d2:J.1", kit.lit("supply_out_of_range", "error"))
                self.assertEqual(kit.codes(), {"supply_out_of_range"} | ({"short_circuit"} if more else set()))
        kit = Kit(b=battery(volts=(24, 24)), d1=board("d"), d2=board("low", volts=(3, 12))).net("v", "power", "b:X.1", "d1:J.1", "d2:J.1", "b:X.2").net("g", "ground", "d1:J.2", "d2:J.2").wired()
        self.assertIn("d2:J.1", kit.lit("supply_out_of_range", "error"))
        self.assertIn("Take b:X.2 off that line", kit.said("short_circuit"))

    def test_the_tap_in_the_middle_of_two_batteries(self):
        """The ground of a regulator there is the one that is out of its place, and not the plus of the battery."""
        kit = Kit(a=battery("cell", (12, 12)), b="cell", r=regulator(efficiency=figure(0.9)), l=board("l", volts=(9, 30)), m=board("m", volts=(4, 6)))
        kit.net("v", "power", "a:X.1", "l:J.1", "r:I.1").net("mid", "power", "a:X.2", "b:X.1", "r:I.2").net("g", "ground", "b:X.2", "l:J.2", "r:O.2", "m:J.2").net("o", "power", "r:O.1", "m:J.1").wired(14)
        found, = kit.of("short_circuit", "error")
        self.assertIn("Take r:I.2 off that line, and to that of b:X.2, with the other grounds.", found["text"]["en"])

    def test_where_the_minus_is_on_a_line_that_goes_through_a_switch(self):
        """A ground with a switch in it is looked at in stretches, and on that of the minus there are as many supplies as grounds: the rules asked what a stretch is written as, and fell."""
        kit = Kit(b=battery(), r=regulator(), l=board(), m="board", k=two_ways("k", "switch", amps=30))
        kit.net("v", "power", "b:X.1", "r:I.1", "r:I.2").net("g", "ground", "b:X.2", "l:J.1", "k:A.1", "k:B.1", "r:O.2", "m:J.2")
        kit.wire("v", "b:X.1", "r:I.1").wire("v", "r:I.1", "r:I.2").wire("g", "b:X.2", "k:A.1").wire("g", "b:X.2", "l:J.1").wire("g", "k:B.1", "r:O.2").wire("g", "r:O.2", "m:J.2")
        self.assertIn("Take r:I.2 off that line, and to that of b:X.2, with the other grounds.", kit.said("short_circuit", "error"))
        self.assertNotIn("voltage_differs", kit.codes())

    def test_what_it_gives_on_its_own_way_in(self):
        """A battery the other way round, and the way out of the regulator joined to its way in: no voltage comes out of that ring, and it was said that no battery gets there. One does, by its minus."""
        kit = Kit(b=battery(volts=(12, 12)), r=regulator(), l=board()).net("a", "power", "b:X.2", "r:I.1", "r:O.1", "l:J.1").net("z", "ground", "b:X.1", "r:I.2").net("g", "ground", "r:O.2", "l:J.2")
        said = kit.said("no_supply", "error")
        self.assertNotIn("no battery", said)
        self.assertIn("The minus of «b» is on the supply of «l» and «r», and its plus on their ground: it gets there the other way round, and they may be damaged. Swap the two wires of «b», and take r:O.1, by which «r» gives a voltage, off that line and to what it has to feed.", said)
        self.assertIn("El negativo de «b» está en la alimentación de «l» y «r», y su positivo en la masa: les llega al revés, y se pueden estropear. Cambia los dos hilos de «b», y saca de esa línea r:O.1, por la que da voltaje «r», y llévala a lo que tiene que alimentar.", kit.said("no_supply", "error", "es"))
        self.assertLessEqual({"b:X.1", "b:X.2", "r:I.1", "r:I.2"}, kit.lit("no_supply"))

    def test_what_a_battery_says_of_itself_is_neither_of_its_poles(self):
        """Its alarm and its thermometer on the ground of what nothing feeds: the rules took them for its minus and its plus, and fell."""
        b = battery(volts=(12, 12))
        b = part("cell", "battery", [*b["pins"], pin("S.1", "control", "out", 3.3), pin("S.2", "analog", "passive")], volts=(12, 12), amps=100, cuts_itself=True, cuts_itself_from=b["electrical"]["cuts_itself_from"])
        kit = Kit(b=b, r=regulator(), l=board()).net("a", "power", "r:I.1", "r:O.1", "l:J.1").net("g", "ground", "r:I.2", "r:O.2", "l:J.2").net("s", "control", "b:S.1", "b:S.2", "r:I.2")
        self.assertIn("no battery, and nothing that is fed, gets there", kit.said("no_supply"))


class WhoseIsAFigure(Quiet):
    """What a part says that it takes is of one of its pins, and not of every pin of it by which a supply gets in."""
    ENCODER = (pin("E.1", "power", "power_in", None, 20), pin("E.2", "ground", "passive", 0), pin("E.3", "gpio", "out", None, 20))

    def geared(self, *encoder, amps=5, most=12):
        """A motor of 5 A when it is stopped, with an encoder on its back that has wires of its own."""
        m = part("m", "motor", [pin("M.1", "phase", "passive", max_a=5, needed=True), pin("M.2", "phase", "passive", max_a=5, needed=True), *(encoder or self.ENCODER)], volts=(None, most), amps=amps)
        d = board("d", pin("M.1", "phase", "out", None, None, 5), pin("M.2", "phase", "out", None, None, 5), kind="foc_driver", volts=(6, 30), amps=5)
        kit = Kit(b=battery(volts=(24, 24)), r=regulator(amps=1, volts=(6, 36), efficiency=figure(0.9)), d=d, m=m, c=board("c", pin("K.1", "gpio", "in", 5, 5.5), volts=(4, 6), amps=0.1))
        kit.net("v", "power", "b:X.1", "r:I.1", "d:J.1").net("five", "power", "r:O.1", "c:J.1", "m:E.1", volts=5).net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "d:J.2", "c:J.2", "m:E.2")
        return kit.net("p", "phase", "d:M.1", "m:M.1").net("q", "phase", "d:M.2", "m:M.2").net("e", "gpio", "m:E.3", "c:K.1")

    def test_what_a_motor_takes_does_not_get_in_by_its_encoder(self):
        """5 A when it is stopped, by its phases: a regulator of 1 A feeds its encoder."""
        self.assertEqual([f for f in self.geared().wired(14).findings if f["level"] != "info"], [])
        self.assertIn("What «m» takes by a pin that is not that of its figure", self.geared().wired(14).said("not_checkable"))

    def test_nor_are_its_volts_those_of_its_encoder(self):
        """A motor of 3 V, with its encoder at 5: this one takes up to 20."""
        self.assertFalse(self.geared(most=3).of("supply_out_of_range"))
        self.assertIn("5", self.geared(pin("E.1", "power", "power_in", None, 3.6), *self.ENCODER[1:]).said("supply_out_of_range", "error"))

    def test_what_the_pin_of_the_encoder_says_that_it_takes_is_counted(self):
        for amps, told in ((0.01, set()), (2, {"too_much_current"})):
            kit = self.geared({**self.ENCODER[0], "max_a": amps}, *self.ENCODER[1:]).wired(14)
            self.assertEqual(kit.codes("error"), told)
            self.assertNotIn("not that of its figure", kit.said("not_checkable"))

    def test_an_encoder_that_nobody_uses_and_one_that_nobody_feeds(self):
        for used in (False, True):
            kit = self.geared().wired(14)
            for n in kit.design["nets"]:
                n["pins"] = [p for p in n["pins"] if p != "m:E.1" and (used or not p.startswith("m:E"))]
            kit.design["nets"], kit.design["wires"] = [n for n in kit.design["nets"] if len(n["pins"]) > 1], []
            self.assertEqual("nothing feeds what measures it" in kit.said("no_supply", "warning"), used)

    def stepper(self, vm=(None, 35), vdd=(None, 5.5), amps=2, links=()):
        """A driver with a supply for its motor, of 2 A, and another for its logic."""
        d = part("d", "foc_driver", [pin("J.1", "power", "power_in", *vm, needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("L.1", "power", "power_in", *vdd)], *links, volts=(4, 35), amps=amps)
        c = board("c", pin("K.1", "power", "power_out", 3.3, None, 0.3), volts=(7, 30), amps=0.5)
        return Kit(b=battery(volts=(12, 12)), d=d, c=c).net("v", "power", "b:X.1", "d:J.1", "c:J.1").net("l", "power", "c:K.1", "d:L.1").net("g", "ground", "b:X.2", "d:J.2", "c:J.2").wired(16)

    def test_what_a_driver_takes_gets_in_by_the_supply_of_its_motor(self):
        """That of the logic says its voltage, or takes less."""
        for vdd in ((3.3, 5.5), (3.3, None), (None, 5.5)):
            with self.subTest(vdd):
                self.assertEqual([f for f in self.stepper(vdd=vdd).findings if f["level"] != "info"], [])
        kit = self.stepper()
        kit.parts["cell"]["electrical"]["max_a"] = figure(1)
        self.assertEqual(kit.codes("error"), {"too_much_current"})

    def test_if_it_is_not_known_by_which_one_it_is_a_doubt(self):
        kit = self.stepper(vm=(None, None), vdd=(None, None))
        self.assertEqual(kit.codes("error"), set())
        said = kit.said("too_much_current", "warning")
        self.assertIn("It is not known by which of its ways in the current goes: «d» by «J.1» or «L.1»", said)
        self.assertIn("«c» gives 0.3 A", said)
        self.assertEqual(self.stepper(vm=(None, None), vdd=(None, None), amps=0.2).codes("warning"), set())

    def test_two_ways_in_that_are_one_past_their_diodes(self):
        """The one of the most voltage feeds it all, and it may be either: a supply of 0.3 A on one of them is a doubt."""
        c = part("c", "mcu_board", [pin("U.1", "power", "power_in", 5, 5.5), pin("J.1", "power", "power_in", None, 5.5), pin("J.2", "ground", "power_in", 0, needed=True)], ("power", "U.1", "J.1", "one_way"), volts=(1.8, 5.5), amps=1)
        for small, big in (("U.1", "J.1"), ("J.1", "U.1")):
            kit = Kit(b=battery("one", (5, 5), 0.3), z=battery("two", (5, 5), 3), c=c).net("u", "power", "b:X.1", f"c:{small}").net("v", "power", "z:X.1", f"c:{big}").net("g", "ground", "b:X.2", "z:X.2", "c:J.2").wired(18)
            self.assertNotIn("too_much_current", kit.codes("error"))
            self.assertIn("«b» gives 0.3 A", kit.said("too_much_current", "warning"))

    def test_a_pin_that_takes_more_than_its_part_says(self):
        """Of a board of servos and of a current sensor, `supply_max_v` is that of their chip; and what goes through them takes more."""
        def through(most, kind="distribution"):
            return part("h", kind, [pin("V.1", "power", "power_in", None, 5.5), pin("V.2", "ground", "power_in", 0, needed=True), pin("T.1", "power", "passive", None, most, 5), pin("O.1", "power", "passive", None, None, 5)],
                        ("power", "T.1", "O.1"), volts=(3, 5.5), amps=5)
        for kind in ("distribution", "encoder", "imu"):
            for most, volts, told in ((26, (18, 25.2), False), (12, (6, 6), False), (12, (18, 25.2), True), (None, (18, 25.2), True)):
                with self.subTest(kind, most=most, volts=volts):
                    kit = Kit(b=battery(volts=volts), z=battery("logic", (3.3, 3.3), 0.3), h=through(most, kind), l=board("l", volts=(5, 30), amps=1))
                    kit.net("v", "power", "b:X.1", "h:T.1").net("o", "power", "h:O.1", "l:J.1").net("s", "power", "z:X.1", "h:V.1").net("g", "ground", "b:X.2", "z:X.2", "h:V.2", "l:J.2").wired(14)
                    self.assertEqual(kit.codes("error"), {"supply_out_of_range"} if told else set())

    def test_a_board_fed_by_its_usb_does_not_need_its_other_pin(self):
        """Its USB gets to that pin by a diode that it has inside."""
        c = part("c", "mcu_board", [pin("U.1", "power", "power_in", 5, 5.5), pin("U.2", "ground", "passive", 0), pin("J.1", "power", "power_in", None, 5.5, needed=True), pin("J.2", "ground", "power_in", 0)],
                 ("power", "U.1", "J.1", "one_way"), ("ground", "U.2", "J.2"), volts=(1.8, 5.5), amps=0.1)
        self.quiet(Kit(b=battery(volts=(5, 5)), c=c).net("v", "power", "b:X.1", "c:U.1").net("g", "ground", "b:X.2", "c:U.2").wired())
        bare = {**c, "links": c["links"][1:]}
        self.assertEqual(Kit(b=battery(volts=(5, 5)), c=bare).net("v", "power", "b:X.1", "c:U.1").net("g", "ground", "b:X.2", "c:U.2").wired().codes("error"), {"needed_pin_free"})

    def test_the_way_of_the_minus_of_a_lead_says_0_v_and_takes_what_the_others_do(self):
        """Two batteries in series by a plug of two ways: the one marked «−» of the upper one is in the middle, and 2 times 0 V is no limit."""
        for level in (0, None):
            for function in ("power", "ground"):
                with self.subTest(level=level, function=function):
                    lead = part("s", "connector", [pin(p, "power" if p[-1] == "1" else function, "passive", None if p[-1] == "1" else level, 60, 30) for p in ("A.1", "A.2", "B.1", "B.2")], ("power", "A.2", "B.1"), volts=(None, 60), amps=30)
                    lead["pins"][1]["max_v"] = None
                    kit = Kit(b=battery("one", (9, 12.6), 30, 11.1), z="one", s=lead, l=board("l", volts=(16, 30), amps=5))
                    kit.net("v", "power", "b:X.1", "s:A.1", "l:J.1").net("m", "power", "b:X.2", "s:A.2").net("n", "power", "s:B.1", "z:X.1").net("g", "ground", "z:X.2", "l:J.2").wired(12)
                    self.assertEqual(kit.codes("error"), set())


class PastAContact(Quiet):
    """Two supplies on the two sides of a contact are on one line as soon as somebody closes it."""
    def two(self, contact, one=(18, 25.2), other=(12, 16.8), takes=(9, 30)):
        kit = Kit(b=battery("one", one, 30), z=battery("two", other, 30), s=contact, l=board("l", volts=takes), m="l")
        return kit.net("v", "power", "b:X.1", "s:A.1", "l:J.1").net("u", "power", "z:X.1", "s:B.1", "m:J.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2", "m:J.2")

    def test_two_batteries(self):
        """With their voltages written, and without them; of the same one, and of two."""
        for kind in ("switch", "estop"):
            for one, volts in (((18, 25.2), (22.2, 14.8)), ((18, 25.2), (None, None)), ((12, 16.8), (14.8, 14.8))):
                with self.subTest(kind, one=one, volts=volts):
                    kit = self.two(two_ways("s", kind, amps=30), one)
                    for n, v in zip(kit.design["nets"], volts):
                        n["voltage_v"] = v
                    found, = [f for f in kit.wired(12).findings if f["level"] != "info"]
                    self.assertEqual((found["code"], found["level"]), ("supplies_in_parallel", "error"))
                    self.assertIn("As soon as «s» is closed, «b» and «z» feed the same line", found["text"]["en"])
                    self.assertEqual("«z» gives 12 to 16.8 V" in found["text"]["en"], one != (12, 16.8))

    def test_what_does_not_take_the_other_one_is_named(self):
        kit = self.two(two_ways("s", "switch", amps=30), takes=(9, 20))
        kit.parts["l2"] = {**board("l2", volts=(9, 30))}
        kit.design["components"][3]["part"] = "l2"
        self.assertEqual(kit.wired(12).codes(), {"supplies_in_parallel"})
        self.assertIn("«m» would get 25.2 V and takes up to 20 V", kit.said("supplies_in_parallel"))

    def test_the_rail_that_a_board_makes(self):
        """5 V, by a switch, on the 3.3 V that a small computer gives. It is no way in, and a diode puts nothing right."""
        pico = board("pico", pin("K.1", "power", "power_out", 3.3, 3.6, 0.3), volts=(1.8, 5.5), amps=0.1)
        for fed in (True, False):
            with self.subTest(fed=fed):
                kit = Kit(b=battery(volts=(5, 5)), p=pico, s=two_ways("s", "switch"), i=board("i", volts=(3, 3.6), amps=0.01))
                kit.net("v", "power", "b:X.1", "s:A.1", *(["p:J.1"] if fed else [])).net("o", "power", "s:B.1", "p:K.1", "i:J.1").net("g", "ground", "b:X.2", "p:J.2", "i:J.2").wired()
                self.assertLessEqual({"p:K.1", "b:X.1", "s"}, kit.lit("supplies_in_parallel", "error"))
                self.assertNotIn("diode", kit.said("supplies_in_parallel"))
                self.assertIn("take «b» off it: «p» already has its supply by another way in." if fed else "take «b» off it, and to p:J.1, by which «p» takes its supply, with its minus on the ground of that same plug.",
                              kit.said("supplies_in_parallel"))
                self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})      # that nothing gets to its way in is said there, with what to do about it
        kit = Kit(b=battery(volts=(5, 5)), p=pico).net("v", "power", "b:X.1", "p:J.1", "p:K.1").net("g", "ground", "b:X.2", "p:J.2").wired()
        self.assertIn("«p» takes its supply from that line, by p:J.1: take p:K.1, which gives a voltage and is no way in, off it.", kit.said("supplies_in_parallel"))
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})

    def test_a_battery_on_the_way_out_of_a_regulator(self):
        kit = Kit(b=battery(volts=(9, 12.6)), r=regulator(efficiency=figure(0.9)), s=two_ways("s", "switch"), l=board("l", volts=(4.5, 5.5)))
        kit.net("v", "power", "b:X.1", "r:I.1", "s:A.1").net("o", "power", "r:O.1", "s:B.1", "l:J.1", volts=5).net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "l:J.2").wired(14)
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})
        self.assertIn("«l» would get 12.6 V and takes up to 5.5 V", kit.said("supplies_in_parallel"))

    def test_the_two_throws_of_one_are_never_closed_at_once(self):
        """And a contact that joins the three of them is."""
        self.quiet(right.one_battery_or_the_other())
        kit = right.one_battery_or_the_other()
        kit.parts["two"]["links"] = [{"id": "L0", "function": "power", "level_v": None, "pins": ["A.1", "B.1", "C.1"]}]
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})

    def test_two_contacts_have_to_be_closed_at_once(self):
        """Each battery by a switch of its own to one line: with only one of them closed, it is right."""
        for more in (False, True):
            kit = Kit(b=battery("one", (18, 25.2), 30), z=battery("two", (12, 16.8), 30), s=two_ways("s", "switch", amps=30), t="s", l=board("l", volts=(9, 30)))
            kit.net("v", "power", "b:X.1", "s:A.1").net("u", "power", "z:X.1", "t:A.1").net("w", "power", "s:B.1", "t:B.1", "l:J.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2")
            if more:                                                # and a third one beside the first
                kit.put("x", "s")
                kit.design["nets"][0]["pins"].append("x:A.1")
                kit.design["nets"][2]["pins"].append("x:B.1")
            found, = [f for f in kit.wired(10).findings if f["code"] == "supplies_in_parallel"]
            self.assertEqual(found["level"], "warning")
            self.assertIn("With «s» and «t» closed at once", found["text"]["en"])


class SupplyOnAnotherLine(Quiet):
    def test_a_line_between_two_contacts_is_what_there_is_past_them(self):
        kit = LeftLoose().cut("A", "B")
        kit.put("s2", "stop")
        kit.design["nets"][-1]["pins"][-1] = "s2:B.1"
        kit.net("mid", "ground", "s:B.1", "s2:A.1").wired()
        self.assertEqual(kit.lit("supply_on_another_line", "warning"), {"mid"})
        minus = Kit(b=battery(), s=two_ways("stop", "estop", "control", 125, 5), s2="stop", l=board()).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "s:A.1")
        self.assertNotIn("supply_on_another_line", minus.net("mid", "ground", "s:B.1", "s2:A.1").net("h", "ground", "s2:B.1", "l:J.2").wired().codes())

    def test_24_v_to_a_board_of_5_on_a_line_of_control(self):
        """It is looked at as what it is by its pins, and what it is written as is said besides."""
        for function in ("power", "control", "gpio", "ground", "phase"):
            with self.subTest(function):
                kit = Kit(b=battery(), l=board(volts=(3, 5.5))).net("v", function, "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired()
                self.assertEqual(kit.codes("error"), {"supply_out_of_range"})
                self.assertEqual(kit.codes("warning"), {"supply_on_another_line"} if function != "power" else set())     # what a line is written as is never above a danger

    def test_only_a_line_with_nothing_but_pins_that_listen_may_be_written_as_a_signal(self):
        """A 3.3 V that chooses the address of a chip feeds nobody. With a pin that also speaks, or that feeds something, it is not only that."""
        for kind, function, said in (("in", "spi", set()), ("bidir", "spi", {"high"}), ("in", "power", {"high"})):
            with self.subTest(kind, function=function):
                s = board("s", pin("V.1", "power", "power_out", 3.3, None, 0.1), pin("C.1", "spi", "in", 3.3, 3.6), pin("C.2", function, "power_in" if function == "power" else kind, 3.3, 3.6), volts=(3, 5.5), amps=0.01)
                kit = Kit(b=battery(volts=(5, 5)), s=s).fed("s").net("high", "control", "s:V.1", "s:C.1", "s:C.2").wired(24)
                self.assertEqual(kit.lit("supply_on_another_line") & {"high"}, said)

    def into(self, part_, way, ground, volts, function="power"):
        """This voltage, by this pin of a part of the library."""
        return Kit(b=battery(volts=(volts, volts)), x=part_).set("x", max_a=0.2).net("v", function, "b:X.1", f"x:{way}").net("g", "ground", "b:X.2", f"x:{ground}").wired(14)

    def test_a_way_in_of_the_library_however_its_pin_and_its_line_are_written(self):
        for part_, way, ground in (("openrb-150", "J7.13", "J4.1"), ("raspberry-pi-5", "J8.2", "J8.6"), ("raspberry-pi-zero-2-w", "PWR.1", "PWR.4"), ("moteus-c1", "VP1.1", "J1.2"), ("pololu-4091-d36v50f5", "J1.5", "J1.3")):
            for function in ("power", "control", "ground", "phase", "can"):
                with self.subTest(part_, way=way, function=function):
                    self.assertIn(f"x:{way}", self.into(part_, way, ground, 60, function).lit("supply_out_of_range", "error"))

    def test_a_usb_does_not_take_what_its_board_takes_by_another_connector(self):
        """An OpenRB-150 takes 12 V by its terminal, and its USB is of 5."""
        self.quiet(self.into("openrb-150", "J1.1", "J1.4", 5.1), "needed_pin_free")
        self.assertIn("x:J1.1", self.into("openrb-150", "J1.1", "J1.4", 12).lit("supply_out_of_range"))

    def test_another_supply_on_the_rail_that_a_board_makes(self):
        kit = Kit(b=battery(volts=(24, 24)), m="moteus-c1").set("m", max_a=2).net("v", "power", "b:X.1", "m:J1.1", "m:SWD1.6").net("g", "ground", "b:X.2", "m:J1.2").wired(14)
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})
        self.assertIn("m:SWD1.6", kit.lit("supplies_in_parallel"))

    def fed_by_a_pin(self, amps, gives, level=3.3, typical=None):
        sensor = board("sensor", kind="imu", volts=(2.7, 5.5), amps=amps, typical=typical)
        kit = Kit(b=battery(volts=(5, 5)), m=board("m", pin("J.3", "gpio", "bidir", level, 3.6, gives)), s=sensor)
        return kit.net("v", "power", "b:X.1", "m:J.1").net("g", "ground", "b:X.2", "m:J.2", "s:J.2").net("s", "gpio", "m:J.3", "s:J.1").wired()

    def test_a_sensor_fed_by_a_pin_that_gives_enough_is_right(self):
        self.quiet(self.fed_by_a_pin(0.002, 0.016))

    def test_a_sensor_fed_by_a_pin_that_does_not(self):
        self.assertEqual(self.fed_by_a_pin(0.05, 0.016).codes(), {"supply_on_another_line"})
        self.assertEqual(self.fed_by_a_pin(0.002, 0.016, level=1.8).codes(), {"supply_on_another_line"})
        both = self.fed_by_a_pin(0.05, 0.016, level=1.8)
        self.assertEqual(len(both.of("supply_on_another_line")), 1)    # what to do is the same
        for words in ("1.8 V", "2.7 V", "50 mA", "16 mA"):
            self.assertIn(words, both.said("supply_on_another_line"))

    def test_a_sensor_fed_by_a_pin_that_does_not_say_how_much_it_gives(self):
        self.assertEqual(self.fed_by_a_pin(0.002, None).codes("warning"), {"supply_on_another_line"})
        self.assertEqual(self.fed_by_a_pin(None, 0.016, typical=0.002).codes("warning"), {"supply_on_another_line"})    # nor how much the other takes at most


class InSeries(Quiet):
    """Two batteries of 9 to 12.6 V, one on top of the other."""
    def stack(self, *volts, function="power", said=None, amps=1, cells=2, most=30):
        cell = battery("cell", (9, 12.6), most, 11.1)
        kit = Kit(**{f"b{i}": cell if not i else "cell" for i in range(cells)}, l=board("l", volts=volts, amps=amps))
        kit.net("v", "power", "b0:X.1", "l:J.1", volts=said).net("g", "ground", f"b{cells - 1}:X.2", "l:J.2")
        for i in range(cells - 1):
            kit.net(f"mid{i}", function, f"b{i}:X.2", f"b{i + 1}:X.1")
        return kit.wired(14)

    def test_their_voltages_add_up(self):
        for function in ("power", "ground"):
            for said in (None, 22.2):
                with self.subTest(function, said=said):
                    self.quiet(self.stack(16, 30, function=function, said=said))
                    kit = self.stack(8, 16, function=function, said=said)
                    self.assertEqual(kit.codes(), {"supply_out_of_range"})
                    self.assertIn("18 to 25.2 V", kit.said("supply_out_of_range"))

    def test_fifty_of_them_too(self):
        self.assertIn("450 to 630 V", self.stack(8, 16, cells=50).said("supply_out_of_range"))

    def test_nobody_says_to_join_the_minus_of_the_one_above(self):
        self.assertEqual(self.stack(8, 16).of("no_common_ground"), [])

    def test_the_minus_of_the_one_above_on_the_ground_leaves_the_other_in_a_short_circuit(self):
        kit = Kit(b1=battery("cell", (9, 12.6), 30), b2="cell", l=board(volts=(8, 16)))
        kit.net("v", "power", "b1:X.1", "l:J.1").net("g", "ground", "b2:X.2", "l:J.2", "b1:X.2", "b2:X.1").wired()
        self.assertLessEqual({"b2:X.1", "b2:X.2"}, kit.lit("short_circuit", "error"))

    def test_each_one_on_the_next_and_the_last_on_the_first(self):
        kit = Kit(b1=battery("cell", (9, 12.6), 30), b2="cell").net("a", "power", "b1:X.1", "b2:X.2").net("c", "power", "b2:X.1", "b1:X.2").wired()
        self.assertIn("short_circuit", kit.codes("error"))

    def test_the_one_below_carries_what_goes_through_the_one_above(self):
        self.assertNotIn("too_much_current", self.stack(16, 30, amps=29, function="power").codes("error"))
        kit = Kit(b1=battery("big", (9, 12.6), 100), b2=battery("small", (9, 12.6), 5), l=board(volts=(16, 30), amps=20))
        kit.net("v", "power", "b1:X.1", "l:J.1").net("mid", "power", "b1:X.2", "b2:X.1").net("g", "ground", "b2:X.2", "l:J.2").wired(26)
        self.assertIn("b2", kit.lit("too_much_current", "error"))
        self.assertIn("w1", kit.lit("too_much_current", "error"))   # and so does the wire between the two

    def on_top(self, most=30, fan=1, amps=1, function="power"):
        """What takes from the upper one alone: a fan of 12 V whose ground is the middle."""
        kit = Kit(b1=battery("cell", (9, 12.6), most, 11.1), b2="cell", fan=board("fan", volts=(8, 16), amps=fan), l=board("l", volts=(16, 30), amps=amps))
        return kit.net("v", "power", "b1:X.1", "fan:J.1", "l:J.1").net("m", function, "b1:X.2", "b2:X.1", "fan:J.2").net("g", "ground", "b2:X.2", "l:J.2").wired(12)

    def test_what_hangs_from_the_upper_one_alone_is_right(self):
        """It was told to join the minus of the upper one to the ground, which leaves the lower one in a short circuit."""
        for function in ("power", "ground"):
            with self.subTest(function):
                self.assertEqual(self.on_top(function=function).findings, [])

    def test_and_what_it_takes_does_not_go_through_the_lower_one(self):
        kit = self.on_top(most=5, fan=4.5, amps=1)                  # 5.5 A by the upper one, and 1 by the lower one
        self.assertEqual(kit.lit("too_much_current", "error") & {"b1", "b2"}, {"b1"})

    def test_a_board_between_the_two_ends_gets_what_the_two_give(self):
        kit = self.on_top()
        kit.parts["l"]["electrical"]["supply_max_v"] = figure(16)
        self.assertIn("18 to 25.2 V", kit.said("supply_out_of_range", "error"))

    def test_a_fuse_between_the_two_sees_them_both_when_it_blows(self):
        for most, right in ((16, False), (30, True)):
            kit = Kit(b1=battery("cell", (9, 12.6), 30, 11.1), b2="cell", f=two_ways("f", "fuse", max_v=most, amps=5), l=board(volts=(16, 30)))
            kit.net("v", "power", "b1:X.1", "l:J.1").net("m", "power", "b1:X.2", "f:A.1").net("m2", "power", "f:B.1", "b2:X.1").net("g", "ground", "b2:X.2", "l:J.2").wired(14)
            self.assertEqual(kit.codes("error"), set() if right else {"supply_out_of_range"})

    def test_a_board_that_takes_from_the_middle(self):
        kit = self.stack(16, 30)
        kit.put("low", board("low", volts=(8, 16)))
        nets = {n["id"]: n for n in kit.design["nets"]}
        nets["mid0"]["pins"].append("low:J.1")
        nets["g"]["pins"].append("low:J.2")
        kit.design["wires"] = []
        self.quiet(kit.wired(14))


class Grounds(Quiet):
    def two_boards(self, *between, links=(), join=False):
        """Two boards that talk to each other, each one on a side of a converter with two grounds."""
        converter = part("iso", "regulator", [pin("I.1", "power", "power_in", needed=True), pin("I.2", "ground", "power_in", 0, needed=True), pin("I.3", "ground", "passive", 0),
                                              pin("O.1", "power", "power_out", 5, None, 1), pin("O.2", "ground", "passive", 0)], *links, volts=(4.5, 36), amps=1, linear=False)
        kit = Kit(b=battery(volts=(5, 5)), iso=converter, m1=board("m", *UART, volts=(4.5, 5.5), amps=0.2), m2="m")
        kit.net("v", "power", "b:X.1", "iso:I.1", "m1:J.1").net("v2", "power", "iso:O.1", "m2:J.1")
        kit.net("g", "ground", "b:X.2", "iso:I.2", "m1:J.2", *(["iso:O.2", "m2:J.2"] if join else []))
        if not join:
            kit.net("g2", "ground", "iso:O.2", "m2:J.2")
        return kit.net("s", "uart", "m1:J.3", "m2:J.4").wired()

    def test_an_isolated_converter_does_not_join_them(self):
        kit = self.two_boards(links=[("ground", "I.2", "I.3")])     # it says what ground is joined to which
        self.assertLessEqual({"m1", "s"}, kit.lit("no_common_ground", "error") | {"m1"})
        self.assertIn("no_common_ground", kit.codes("error"))

    def test_one_that_does_not_say_whether_it_joins_them(self):
        kit = self.two_boards()
        self.assertEqual(kit.codes(), {"no_common_ground"})
        self.assertEqual({f["level"] for f in kit.of("no_common_ground")}, {"warning"})
        self.assertIn("iso", kit.lit("no_common_ground"))

    def test_one_that_joins_them_or_whose_grounds_are_joined_outside(self):
        self.quiet(self.two_boards(links=[("ground", "I.2", "I.3", "O.2")]))
        self.quiet(self.two_boards(join=True))
        self.quiet(self.two_boards(links=[("ground", "I.2", "I.3")], join=True))

    def behind_a_switch(self, *cut, talk=True):
        """The second board, with its plus, its ground or both behind a switch of two contacts."""
        switch = part("sw", "switch", [pin(p, "control", "passive", None, 60, 10) for p in ("A.1", "B.1", "C.1", "D.1")], ("control", "A.1", "B.1"), ("control", "C.1", "D.1"), volts=(None, 60), amps=10)
        kit = Kit(b=battery(volts=(5, 5)), sw=switch, m1=board("m", *UART, volts=(4.5, 5.5), amps=0.2), m2="m")
        for net, function, x, way, (a, b) in (("v", "power", "X.1", "J.1", ("A.1", "B.1")), ("g", "ground", "X.2", "J.2", ("C.1", "D.1"))):
            if net in cut:
                kit.net(net, function, f"b:{x}", f"m1:{way}", f"sw:{a}").net(f"{net}2", function, f"sw:{b}", f"m2:{way}")
            else:
                kit.net(net, function, f"b:{x}", f"m1:{way}", f"m2:{way}")
        if talk:
            kit.net("s", "uart", "m1:J.3", "m2:J.4")
        return kit.wired()

    def test_a_ground_behind_a_switch_leaves_the_signal_as_the_only_way_back(self):
        kit = self.behind_a_switch("g")
        self.assertEqual({(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"}, {("no_common_ground", "warning")})
        self.assertLessEqual({"m2", "sw", "s"}, kit.lit("no_common_ground"))

    def test_the_plus_behind_it_or_both_or_nothing_that_talks_is_right(self):
        for cut, talk in ((("v",), True), (("v", "g"), True), (("g",), False)):
            with self.subTest(cut, talk=talk):
                self.quiet(self.behind_a_switch(*cut, talk=talk))

    def stop(self, where, amps=30):
        """An emergency stop that breaks 0.55 A, in the plus or in the minus of a battery."""
        kit = Kit(b=battery(), s=two_ways("s", "estop", "control", 125, 0.55), l=board(amps=amps))
        for net, function, x, way in (("v", "power", "X.1", "J.1"), ("g", "ground", "X.2", "J.2")):
            if net == where:
                kit.net(f"{net}0", function, f"b:{x}", "s:A.1").net(net, function, "s:B.1", f"l:{way}")
            else:
                kit.net(net, function, f"b:{x}", f"l:{way}")
        return kit.wired(10)

    def test_a_contact_in_the_minus_breaks_the_same_current_as_in_the_plus(self):
        for where in ("v", "g"):
            with self.subTest(where):
                kit = self.stop(where)
                self.assertEqual(kit.codes("error"), {"breaks_too_much"})
                self.assertIn("30.0 A", kit.said("breaks_too_much"))
                self.assertIn("s", kit.lit("breaks_too_much"))
                self.quiet(self.stop(where, amps=0.5))

    def one_ground(self, amps=30, ways=("A.1", "B.1"), talk=False):
        """The same stop in the minus, with one line of ground on both sides of it: its wires say where each one ends."""
        stop = part("s", "estop", [pin(w, "control", "passive", None, 125, 0.55) for w in ways], ("control", *ways), volts=(None, 125), amps=0.55)
        kit = Kit(b=battery(volts=(5, 5)), s=stop, l=board("m", *UART, amps=amps), m2=board("n", *UART, amps=0.1)).net("v", "power", "b:X.1", "l:J.1", "m2:J.1")
        kit.net("g", "ground", "b:X.2", f"s:{ways[0]}", f"s:{ways[1]}", "l:J.2", "m2:J.2")
        if talk:
            kit.net("u", "uart", "l:J.3", "m2:J.4").wire("u", "l:J.3", "m2:J.4")
        for a, b in (("b:X.1", "l:J.1"), ("b:X.1", "m2:J.1")):
            kit.wire("v", a, b, 10)
        return kit.wire("g", "b:X.2", f"s:{ways[0]}", 10).wire("g", f"s:{ways[1]}", "l:J.2", 10).wire("g", "b:X.2", "m2:J.2", 10)

    def test_with_one_name_on_both_sides_of_the_contact(self):
        for ways in (("A.1", "B.1"), ("A.1", "A.2")):               # its two ends, on two connectors or on one
            with self.subTest(ways):
                kit = self.one_ground(ways=ways)
                self.assertEqual(kit.codes("error"), {"breaks_too_much"})
                self.assertIn("30.0 A", kit.said("breaks_too_much"))
                self.assertEqual(self.one_ground(amps=0.4, ways=ways).findings, [])
        kit = self.one_ground(amps=0.4, talk=True)                  # and what is left without its ground
        self.assertEqual(kit.codes(), {"no_common_ground"})
        self.assertIn("l", kit.lit("no_common_ground", "warning"))

    def test_with_one_name_and_a_wire_missing_it_is_not_known(self):
        kit = self.one_ground()
        kit.design["wires"] = [w for w in kit.design["wires"] if w["to"] != "l:J.2"]
        self.assertIn("s", kit.lit("not_checkable"))
        self.assertIn("on both sides", kit.said("not_checkable"))

    def test_the_current_of_a_regulator_behind_it_counts_and_that_of_its_own_loads_does_not(self):
        """Its loads close their circuit on this side: what crosses the contact is only what the regulator takes."""
        stop = two_ways("s", "estop", "control", 125, 1)
        kit = Kit(b=battery(volts=(50, 50)), s=stop, r=regulator(volts=(6, 60), amps=9, efficiency=figure(1)), l=board(volts=(4, 6), amps=9))
        kit.net("v", "power", "b:X.1", "r:I.1").net("five", "power", "r:O.1", "l:J.1").net("g0", "ground", "b:X.2", "s:A.1").net("g", "ground", "s:B.1", "r:I.2", "r:O.2", "l:J.2").wired(10)
        self.assertNotIn("breaks_too_much", kit.codes())            # 9 A at 5 V are 0.9 A at 50 V

    def test_more_than_one_way_for_the_ground_is_told(self):
        """That of the supply and that of a signal cable: what the motors take comes back by the two."""
        kit = Kit(b=battery(volts=(5, 5)), m1=board("m", *UART, pin("K.1", "ground", "passive", 0), links=[("ground", "J.2", "K.1")]), m2="m")
        kit.net("v", "power", "b:X.1", "m1:J.1", "m2:J.1").net("g", "ground", "b:X.2", "m1:J.2", "m2:J.2").net("s", "uart", "m1:J.3", "m2:J.4").wired(cable="supply")
        self.assertEqual(kit.of("ground_rings"), [])
        kit.design["nets"][1]["pins"] += ["m1:K.1", "m2:K.1"]
        kit.wire("g", "m1:K.1", "m2:K.1", 28, "signal")
        del kit.findings
        found, = kit.of("ground_rings", "info")
        self.assertIn(kit.design["wires"][-1]["id"], kit.lit("ground_rings"))
        self.quiet(kit)

    def test_two_wires_side_by_side_are_one_way(self):
        kit = Kit(b=battery(), l=board()).fed("l").wired()
        kit.wire("g", "b:X.2", "l:J.2")
        self.assertEqual(kit.of("ground_rings"), [])
        kit.wire("g", "b:X.2", "l:J.2", cable="another")            # and by another cable, two
        del kit.findings
        self.assertEqual(len(kit.of("ground_rings", "info")), 1)


class MissingFigures(Quiet):
    """The rule cannot look, and says so: one line for each figure that is missing, and not one for each pin."""
    def lacks(self, kit, *words):
        said = [f["text"]["en"] for f in kit.of("not_checkable", "info") if all(w in f["text"]["en"] for w in words)]
        self.assertEqual(len(said), 1, (words, [f["text"]["en"] for f in kit.findings]))
        return said[0]

    def test_what_a_supply_gives(self):
        kit = Kit(b=battery(amps=None), l=board(amps=500)).fed("l").wired(8)
        self.lacks(kit, "«b»", "How much current can be taken")
        for kind in ("fuse", "distribution", "connector"):
            with self.subTest(kind):
                kit = Kit(b=battery(), p=two_ways("p", kind, amps=None), l=board(amps=60))
                kit.net("v", "power", "b:X.1", "p:A.1").net("w", "power", "p:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(8)
                self.lacks(kit, "«p»", "How much current can be taken")
        kit = Kit(b=battery(), r=regulator(amps=None), l=board(amps=60))
        kit.net("v", "power", "b:X.1", "r:I.1").net("w", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2").wired(8)
        self.lacks(kit, "«r»", "How much current can be taken")

    def test_the_range_of_a_supply(self):
        self.lacks(Kit(b=battery(), l=board(volts=(None, None))).fed("l").wired(), "«l»", "voltage", "take")
        self.lacks(Kit(b=battery(), l=board(volts=(3, None))).fed("l").wired(), "«l»", "voltage", "take")
        self.assertEqual(Kit(b=battery(), l=board()).fed("l").wired().of("not_checkable"), [])

    def test_a_supply_pin_of_5_v_that_gets_25_and_does_not_say_what_it_takes(self):
        usb = part("usb", "can_transceiver", [pin("J.1", "power", "power_in", 5, needed=True), pin("J.2", "ground", "power_in", 0, needed=True)], amps=0.1)
        for volts, right in ((25, False), (5, True)):
            kit = Kit(b=battery(volts=(volts, volts)), u=usb).fed("u").wired()
            self.assertEqual(kit.codes(), set() if right else {"supply_out_of_range"})

    def one_to_another(self, gives, takes, kind="in", function="gpio", said=None):
        """A pin of one board to a pin of another: (level, most) of each one."""
        out, into = board("out", pin("J.3", function, "out", *gives), volts=(3, 5.5)), board("into", pin("J.3", function, kind, *takes), volts=(3, 5.5))
        return Kit(b=battery(volts=(5, 5)), a=out, c=into).fed("a", "c").net("s", function, "a:J.3", "c:J.3", volts=said).wired()

    def test_5_v_on_a_pin_of_3_3_that_does_not_say_what_it_takes(self):
        kit = self.one_to_another((5, None), (3.3, None))
        self.assertEqual({(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"}, {("level_too_high", "warning")})
        self.quiet(self.one_to_another((3.3, None), (3.3, None)))   # it takes its own level, at least
        self.assertEqual(self.one_to_another((3.3, None), (3.3, None)).of("not_checkable"), [])

    def test_an_output_that_does_not_say_what_it_gives(self):
        self.lacks(self.one_to_another((None, None), (3.3, 3.3)), "«a»", "voltage", "give")

    def test_a_pin_of_which_nothing_is_known(self):
        self.lacks(self.one_to_another((5, None), (None, None)), "«c»", "voltage", "take")

    def bus(self, *sensors, host=I2C, volts=None, hosted=None):
        asks = {"default_address": 0, "addresses": [], "pullup_ohm": 2200} if hosted is None else hosted
        kit = Kit(b=battery(volts=(5, 5)), h=board("host", *host, volts=(3, 5.5), i2c=asks))
        for i, s in enumerate(sensors, 1):
            kit.put(f"s{i}", s)
        who = [c["id"] for c in kit.design["components"][1:]]
        return kit.fed(*who).net("sda", "i2c", *(f"{x}:J.3" for x in who), volts=volts).net("scl", "i2c", *(f"{x}:J.4" for x in who), volts=volts).wired()

    def sensor(self, address=0x40, pins=I2C, ident="sensor"):
        return board(ident, *pins, kind="imu", volts=(3, 5.5), amps=0.05,
                     i2c=address and {"default_address": address, "addresses": [address], "pullup_ohm": None})

    def test_the_address_of_two_sensors_alike(self):
        self.lacks(self.bus(self.sensor(None), "sensor"), "«s1» and «s2»", "address")
        self.assertEqual(self.bus(self.sensor(None)).of("not_checkable"), [])     # alone on its bus, it does not matter
        self.assertEqual(self.bus(self.sensor(0x40)).of("not_checkable"), [])

    def test_an_i2c_line_has_the_voltage_of_its_pull_ups(self):
        """A pin that only pulls down gives none: that the design says 5 V is not put right by writing the 3.3 V of the pins."""
        kit = self.bus(self.sensor(), volts=5)
        self.assertEqual(kit.codes("error"), {"level_too_high"})
        self.assertNotIn("voltage_differs", kit.codes())

    def test_where_the_pull_ups_go_and_how_they_are_written(self):
        """A board of 3.3 V and a sensor fed at 5: they go to 3.3."""
        host = {**board("host", *(pin(p["id"], "i2c", "open_drain", 3.3, 3.6, role=p["role"]) for p in I2C), volts=(3, 6), i2c={"default_address": 0, "addresses": [], "pullup_ohm": None})}
        kit = Kit(b=battery(volts=(5, 5)), h=host, s=self.sensor(pins=tuple(pin(p["id"], "i2c", "open_drain", 5, 5.5, role=p["role"]) for p in I2C))).fed("h", "s")
        kit.parts["sensor"]["electrical"]["i2c"]["pullup_ohm"] = None
        kit.net("sda", "i2c", "h:J.3", "s:J.3").net("scl", "i2c", "h:J.4", "s:J.4").wired()
        self.assertIn("to 3.3 V, the lowest", kit.said("i2c_no_pullup"))
        self.assertIn("write it there, with its ohms", kit.said("i2c_no_pullup"))
        kit.parts["host"]["electrical"]["i2c"]["pullup_ohm"] = 4700
        del kit.findings
        self.assertNotIn("i2c_no_pullup", kit.codes())

    def test_the_voltage_of_the_pull_ups(self):
        """Those of a board that says neither to what level they go nor by which of its two supplies."""
        blind = [{**p, "level_v": None, "max_v": 5.5} for p in I2C]
        twice = part("two", "imu", [*({**p} for p in POWER), pin("Q.1", "power", "power_in"), *blind], volts=(3, 5.5), amps=0.05, i2c={"default_address": 0x40, "addresses": [0x40], "pullup_ohm": 10000})
        kit = self.bus(twice)
        next(n for n in kit.design["nets"] if n["id"] == "v")["pins"].append("s1:Q.1")
        self.lacks(kit.wired(), "«scl» and «sda»", "pull-up")

    def can(self, *kinds, settings=({}, {}, {}), terminations=("fixed", "none", "fixed"), apart=300):
        kit = Kit(apart=apart, b=battery())
        for i, (kind, end, s) in enumerate(zip(kinds, terminations, settings)):
            kit.put(f"n{i}", board(f"p{i}", *CAN, links=CAN_LINKS, kind=kind, termination=end), **s)
        who = [f"n{i}" for i in range(len(kinds))]
        kit.fed(*who)
        for net, way in (("can_h", 1), ("can_l", 2)):
            kit.net(net, "can", *(f"{x}:C{k}.{way}" for x in who for k in (1, 2)))
        kit.wired(only=("v", "g"))
        for a, b in zip(who, who[1:]):
            kit.wire("can_h", f"{a}:C2.1", f"{b}:C1.1", 26).wire("can_l", f"{a}:C2.2", f"{b}:C1.2", 26)
        return kit

    def test_the_can_identifier_of_whatever_has_one(self):
        for kind in ("imu", "servo_bus", "encoder", "foc_driver"):
            with self.subTest(kind):
                self.lacks(self.can(*[kind] * 3), "«n0», «n1» and «n2»", "CAN identifier")
        self.assertEqual(self.can(*["imu"] * 3, settings=[{"can_id": i} for i in (1, 2, 3)]).findings, [])

    def test_a_termination_that_is_not_known_is_not_none(self):
        ids = [{"can_id": i} for i in (1, 2, 3)]
        for middle, more in ((None, {}), ("selectable", {})):       # with two at the ends, a third one would be one too many
            kit = self.can(*["imu"] * 3, settings=[ids[0], {**ids[1], **more}, ids[2]], terminations=("fixed", middle, "fixed"))
            self.assertEqual([(f["code"], f["level"]) for f in kit.findings], [("can_termination", "info")])
            self.assertIn("n1", kit.lit("can_termination"))

    def test_one_termination_and_another_that_is_not_known_is_no_error(self):
        ids = [{"can_id": i} for i in (1, 2, 3)]
        kit = self.can(*["imu"] * 3, settings=ids, terminations=("fixed", "none", "selectable"), apart=900)
        found, = kit.findings
        self.assertEqual((found["code"], found["level"]), ("can_termination", "info"))
        self.assertIn("«n2»", found["text"]["en"])
        kit = self.can(*["imu"] * 3, settings=[ids[0], ids[1], {**ids[2], "can_termination": False}], terminations=("fixed", "none", "selectable"), apart=900)
        self.assertEqual([(f["code"], f["level"]) for f in kit.findings], [("can_termination", "error")])

    def test_what_the_settings_say_of_a_termination_counts(self):
        """As the finding asks for, also in a part that says nothing of it."""
        ids = [{"can_id": i} for i in (1, 2, 3)]
        def kit(*said, ends=(None, "none", None)):
            return self.can(*["imu"] * 3, settings=[{**x, **({} if put is None else {"can_termination": put})} for x, put in zip(ids, said)], terminations=ends, apart=900)
        self.assertEqual(kit(True, None, True).findings, [])
        self.assertEqual([(f["code"], f["level"]) for f in kit(None, None, True).findings], [("can_termination", "info")])
        self.assertEqual(kit(False, None, True).codes("error"), {"can_termination"})
        self.assertIn("has 1 termination of", kit(False, None, True).said("can_termination"))
        self.assertIn("tiene 1 terminación de", kit(False, None, True).said("can_termination", tongue="es"))
        self.assertEqual(kit(None, True, None, ends=("fixed", None, "fixed")).codes("error"), {"can_termination"})    # three
        self.assertEqual(kit(True, None, True, ends=("none", "none", "none")).codes(), set())      # a resistor that somebody solders

    def test_three_that_are_known_are_too_many_whatever_the_others_are(self):
        kit = self.can(*["imu"] * 4, settings=[{"can_id": i} for i in range(4)], terminations=("fixed", "fixed", None, "fixed"))
        self.assertIn("can_termination", kit.codes("error"))

    def test_two_that_do_not_talk_at_the_same_speed(self):
        ids = [{"can_id": i, "baud": 1_000_000} for i in (1, 2, 3)]
        self.quiet(self.can(*["imu"] * 3, settings=ids))
        kit = self.can(*["imu"] * 3, settings=[ids[0], {**ids[1], "baud": 500_000}, ids[2]])
        self.assertEqual(kit.codes(), {"baud_differs"})
        self.assertLessEqual({"n1", "can_h"}, kit.lit("baud_differs"))
        kit.put("ttl", board("ttl", pin("D.1", "servo", "bidir", 3.3, 5, role="data"), kind="servo_bus", volts=(3, 50)), baud=57_600)
        kit.parts["p1"]["pins"].append(pin("D.1", "servo", "bidir", 3.3, 5, role="data"))
        kit.parts["p1"]["banks"][0]["left"].append("D.1")
        kit.parts["p1"]["connectors"].append({**kit.parts["p1"]["connectors"][0], "id": "D", "ways": 1})
        kit.net("ttl", "servo", "n1:D.1", "ttl:D.1").wire("ttl", "n1:D.1", "ttl:D.1")
        for n, way in (("v", "J.1"), ("g", "J.2")):
            next(x for x in kit.design["nets"] if x["id"] == n)["pins"].append(f"ttl:{way}")
            kit.wire(n, f"n0:{way}", f"ttl:{way}")
        del kit.findings
        self.quiet(kit)                                             # one that is on two buses: of which one its speed is, nobody says

    def test_the_wire_of_a_bus_that_goes_nowhere_does_not_make_it_short(self):
        ids = [{"can_id": i} for i in (1, 2, 3)]
        short = self.can(*["imu"] * 2, settings=ids, terminations=("fixed", "none"), apart=100)
        self.assertEqual({f["level"] for f in short.of("can_termination")}, {"warning"})
        far = self.can(*["imu"] * 2, settings=ids, terminations=("fixed", "none"), apart=9000)
        for w in far.design["wires"]:
            w["path_mm"] = [[0, 0, 0], [5, 0, 0]]
        self.assertEqual({f["level"] for f in far.of("can_termination")}, {"error"})


class Edges(Quiet):
    """Just over what it takes, and just what it takes."""
    def signal(self, gives, takes, function="gpio"):
        a, c = board("a", pin("J.3", function, "out", gives), volts=(3, 5.5)), board("c", pin("J.3", function, "in", 3.3, takes), volts=(3, 5.5))
        return Kit(b=battery(volts=(5, 5)), a=a, c=c).fed("a", "c").net("s", function, "a:J.3", "c:J.3").wired()

    def test_what_may_be_put_on_it_is_not_what_breaks_it(self):
        """`abs_max_v` is said with the best of conditions (that of an STM32, with the board on and without its own resistor): over it, it breaks. Under it, nothing
        says that it holds, and what is over the figure of use is an error as without it."""
        for gets, breaks, level, words in ((5.1, None, "warning", "2.0 % over. Look in its sheet"), (5.1, 6.5, "warning", "2.0 % over what its maker allows in use"), (6, 6.5, "error", "may be damaged"),
                                           (7, 6.5, "error", "over 6.5 V, says its sheet, it is damaged"), (5.1, 5.05, "error", "over 5.05 V, says its sheet"), (6, None, "error", "may be damaged")):
            with self.subTest(gets, breaks=breaks):
                fed = Kit(b=battery(volts=(gets, gets)), l=board(volts=(3, 5))).fed("l").wired()
                fed.parts["board"]["electrical"]["supply_abs_max_v"] = figure(breaks)
                said = Kit(a=board("a", pin("J.3", "gpio", "out", gets)), z=board("z", {**pin("J.3", "gpio", "in", 3.3, 5), "abs_max_v": breaks})).net("s", "gpio", "a:J.3", "z:J.3").net("g", "ground", "a:J.2", "z:J.2").wired()
                for kit, code in ((fed, "supply_out_of_range"), (said, "level_too_high")):
                    f, = [f for f in kit.findings if f["code"] == code]
                    self.assertEqual(f["level"], level)
                    self.assertIn(words, f["text"]["en"])
                    self.assertNotIn("burn", f["text"]["en"])
                    self.assertEqual("6.5" in f["text"]["en"], gets == 7)   # it is not told that there is room up to it

    def test_a_pin_that_gets_a_little_more_than_it_takes(self):
        """Under 5 %, how much, and a look at its sheet: that figure may be the one of use, with room over it. It is never said that it burns."""
        self.quiet(self.signal(3.6, 3.6))
        self.assertEqual({(f["code"], f["level"]) for f in self.signal(3.7, 3.6).findings}, {("level_too_high", "warning")})
        self.assertIn("2.8 %", self.signal(3.7, 3.6).said("level_too_high"))
        self.assertEqual(self.signal(3.8, 3.6).codes("error"), {"level_too_high"})

    def test_an_analog_pin_too(self):
        self.quiet(self.signal(3.3, 3.6, "analog"))
        self.assertEqual(self.signal(5, 3.6, "analog").codes("error"), {"level_too_high"})
        self.assertIn("divider", self.signal(5, 3.6, "analog").said("level_too_high"))

    def test_a_pin_of_which_only_what_breaks_it_is_known(self):
        for gets, code in ((3.3, "not_checkable"), (5, "level_too_high")):
            kit = Kit(a=board("a", pin("J.3", "gpio", "out", gets)), z=board("z", {**pin("J.3", "gpio", "in"), "abs_max_v": 4})).net("s", "gpio", "a:J.3", "z:J.3").net("g", "ground", "a:J.2", "z:J.2").wired()
            with self.subTest(gets):
                self.assertIn("z:J.3", kit.lit(code))
                self.assertEqual("level_too_high" in kit.codes("error"), gets == 5)

    def test_a_supply_pin_that_only_says_of_what_voltage_it_is(self):
        """A little more, it may take; over twice, no; and with less it may not start."""
        for gets, level, words in ((5, None, None), (6, "warning", "it may be damaged"), (12, "error", "over 2 times its voltage"), (3.3, "warning", "it may not start")):
            kit = Kit(b=battery(volts=(gets, gets)), l=part("l", "mcu_board", [pin("J.1", "power", "power_in", 5), pin("J.2", "ground", "power_in", 0)], amps=1)).fed("l").wired()
            with self.subTest(gets):
                self.assertEqual({f["level"] for f in kit.of("supply_out_of_range")}, {level} - {None})
                self.assertIn(words or "", kit.said("supply_out_of_range"))
        sensor = Kit(a=board("a", pin("J.3", "gpio", "out", 24)), z=board("z", pin("J.3", "gpio", "in", 3.3))).net("s", "gpio", "a:J.3", "z:J.3").net("g", "ground", "a:J.2", "z:J.2").wired()
        self.assertIn("z:J.3", sensor.lit("level_too_high", "error"))

    def test_the_least_voltage_of_a_board_that_shares_out(self):
        """That of one that turns its outputs on is a figure like any other; a strip of terminals works with any."""
        for kind, told in (("power_in", True), ("passive", False)):
            hub = part("hub", "distribution", [pin("I.1", "power", kind, None, 60, 20), pin("O.1", "power", "power_out" if told else "passive", None, 60, 20)], ("power", "I.1", "O.1"), volts=(None, 60), amps=20)
            kit = Kit(b=battery(), p=hub, l=board()).net("v", "power", "b:X.1", "p:I.1").net("w", "power", "p:O.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(14)
            self.assertEqual("p" in kit.lit("not_checkable"), told)

    def test_a_contact_that_does_not_say_what_it_joins(self):
        stop = two_ways("s", "estop", "control", 125, 1)
        stop["links"] = []
        kit = Kit(p=board("power", pin("K.1", "control", "in", 3.3, 5), pin("K.2", "control", "out", 3.3)), b=battery(), s=stop).fed("p").net("a", "control", "p:K.2", "s:A.1").net("z", "control", "p:K.1", "s:B.1").wired()
        self.assertIn("Which of the pins of «s» are joined by its contact is not said, in its part", kit.said("not_checkable"))
        self.assertIn("s", kit.lit("not_checkable"))

    def test_a_battery_is_looked_at_full_and_empty(self):
        for volts, words, level in (((9, 12.6), None, None), ((9.1, 13), "at least 9.1 V", "error"), ((8, 12.5), "up to 12.5 V", "warning"), ((8, 12), "up to 12 V", "error")):
            kit = Kit(b=battery(volts=(9, 12.6)), l=board(volts=volts)).fed("l").wired()
            if words:
                self.assertEqual({(f["code"], f["level"]) for f in kit.findings}, {("supply_out_of_range", level)})
                self.assertIn(words, kit.said("supply_out_of_range"))
            else:
                self.quiet(kit)

    def test_a_supply_under_the_ground_to_a_board_that_does_not_say_what_it_takes(self):
        self.assertEqual(Kit(b=battery(volts=(-24, -24)), l=board(volts=(None, 5.5))).fed("l").wired().codes("error"), {"supply_out_of_range"})

    def test_two_wires_side_by_side_share_the_current(self):
        for wires, each in ((1, "24.0 A"), (2, "12.0 A"), (3, "8.0 A")):
            kit = Kit(b=battery(), l=board(amps=24)).fed("l").wired(24)     # 3.5 A in the open
            kit.design["wires"][1]["awg"] = 10                      # that of the minus, which takes them all
            for _ in range(wires - 1):
                kit.wire("v", "b:X.1", "l:J.1", 24)
            self.assertIn(f"may carry {each}", kit.said("too_much_current", "error"))
            self.assertEqual(len(kit.lit("too_much_current", "error")), wires)


class WhereFiguresComeFrom(Quiet):
    def over(self, source, amps=1):
        b = board("l", volts=(3, 12), amps=amps)
        b["electrical"]["supply_max_v"] = figure(12, source)
        return Kit(b=battery(), l=b).fed("l").wired()

    def test_what_is_assumed_or_is_not_of_the_maker_is_said_beside_the_figure(self):
        for source, words, palabras in (("assumed", "12 V (assumed)", "12 V (supuesto)"), ("shop", "12 V (not of its maker)", "12 V (no es de su fabricante)")):
            with self.subTest(source):
                self.assertIn(words, self.over(source).said("supply_out_of_range"))
                self.assertIn(palabras, self.over(source).said("supply_out_of_range", tongue="es"))
        for source in ("sheet", "measured"):
            self.assertIn("up to 12 V:", self.over(source).said("supply_out_of_range"))

    def right(self, source):
        b = board("l")
        b["electrical"]["supply_max_v"] = figure(50, source)
        return Kit(b=battery(), l=b).fed("l").wired()

    def test_a_design_that_is_right_by_an_assumed_figure_says_so(self):
        for source, word in (("assumed", "assumed"), ("shop", "not of the maker"), ("somebody", "does not say whether")):
            with self.subTest(source):
                found, = self.right(source).findings
                self.assertEqual((found["code"], found["level"]), ("not_checkable", "info"))
                self.assertIn(word, found["text"]["en"])
                self.assertIn("«l»", found["text"]["en"])
        for source in ("sheet", "measured"):
            self.assertEqual(self.right(source).findings, [])

    def test_a_termination_says_where_it_comes_from(self):
        """It is the word of a document too: two that are assumed are not a bus that has been looked at."""
        def bus(*origins, ends=("fixed", "none", "fixed")):
            kit = Kit(b=battery(volts=(24, 24)))
            for i, (end, origin) in enumerate(zip(ends, origins)):
                p = board(f"p{i}", *CAN, links=CAN_LINKS, kind="foc_driver", termination=end)
                p["electrical"]["can_termination_from"] = {k: v for k, v in figure(1, origin).items() if k != "value"}
                if origin is None:                                  # as before there was that field
                    del p["electrical"]["can_termination_from"]
                kit.put(f"n{i}", p, can_id=i)
            for role, way in (("h", 1), ("l", 2)):
                kit.net(role, "can", f"n0:C2.{way}", f"n1:C1.{way}", f"n1:C2.{way}", f"n2:C1.{way}").wire(role, f"n0:C2.{way}", f"n1:C1.{way}").wire(role, f"n1:C2.{way}", f"n2:C1.{way}")
            return kit.fed("n0", "n1", "n2").wired(only=("v", "g"))
        self.assertEqual(bus("sheet", "sheet", "sheet").findings, [])
        for origin, word in (("assumed", "assumed"), ("shop", "not of the maker"), ("somebody", "does not say whether"), (None, "does not say whether")):
            with self.subTest(origin):
                found, = bus("sheet", "sheet", origin).findings
                self.assertEqual((found["code"], found["level"]), ("not_checkable", "info"))
                self.assertIn(word, found["text"]["en"])
                self.assertIn("«n2», its CAN termination", found["text"]["en"])
        wrong = bus("sheet", "assumed", "sheet", ends=("fixed", "fixed", "fixed"))
        self.assertIn("3 terminations of 120 ohms (assumed)", wrong.said("can_termination", "error"))
        self.assertIn("3 terminaciones de 120 ohmios (supuesto)", wrong.said("can_termination", "error", "es"))

    def test_a_figure_that_was_not_used_is_not_counted(self):
        b = board("l")
        b["electrical"]["max_a"] = figure(1, "assumed")
        self.assertEqual(Kit(b=battery(), l=b).set("l", max_a=1).fed("l").wired().findings, [])


class Phases(Quiet):
    def past_a_plug(self, awg=14, told=15, amps=30, plug=30, function="phase"):
        """A driver, three bullet connectors and a motor."""
        ways = part("bullets", "connector", [pin(f"{q}.{n}", "phase", "passive", None, None, plug) for q in "AB" for n in (1, 2, 3)], *(("phase", f"A.{n}", f"B.{n}") for n in (1, 2, 3)))
        kit = Kit(b=battery(volts=(24, 24)), d=driver(), p=ways, m=motor(amps=amps)).set("d", max_phase_a=told, max_a=5).fed("d")
        for n in (1, 2, 3):
            kit.net(f"a{n}", function, f"d:X{n}.1", f"p:A.{n}").net(f"z{n}", function, f"p:B.{n}", f"m:PH.{n}")
        return kit.wired(12, only=("v", "g", "a1", "a2", "a3")).wired(awg, only=("z1", "z2", "z3"))

    def test_past_a_plug_they_are_the_same_phases(self):
        self.quiet(self.past_a_plug())
        self.assertIn("m", self.past_a_plug(amps=5).lit("too_much_current", "error"))
        self.assertIn("p", self.past_a_plug(plug=10).lit("too_much_current", "error"))
        kit = self.past_a_plug(awg=30)
        self.assertEqual({w["id"] for w in kit.design["wires"] if w["net"][0] == "z"}, {a["id"] for f in kit.findings if f["code"] == "too_much_current" for a in f["at"] if a["kind"] == "wire"})

    def test_whatever_they_are_written_as(self):
        for function in ("control", "power", "ground", "can"):
            with self.subTest(function):
                self.assertIn("m", self.past_a_plug(amps=5, function=function).lit("too_much_current", "error"))
                self.assertIn("supply_on_another_line", self.past_a_plug(function=function).codes("warning"))

    def test_what_a_motor_takes_may_be_said_of_the_whole_of_it(self):
        silent = motor(amps=None)
        kit = Kit(b=battery(volts=(24, 24)), d=driver(), m=silent).set("d", max_phase_a=20, max_a=5).fed("d")
        for n in (1, 2, 3):
            kit.net(f"a{n}", "phase", f"d:X{n}.1", f"m:PH.{n}")
        self.assertIn("by each phase is not known", kit.wired(10).said("not_checkable"))
        self.assertIn("m", kit.lit("not_checkable"))
        silent["electrical"]["max_a"] = figure(5)
        del kit.findings
        self.assertIn("m", kit.lit("too_much_current", "error"))

    def test_a_driver_that_is_told_and_does_not_say_what_it_can_give(self):
        kit = Kit(b=battery(volts=(24, 24)), d=driver(amps=None), m=motor(amps=600)).set("d", max_phase_a=500, max_a=5).fed("d")
        for n in (1, 2, 3):
            kit.net(f"a{n}", "phase", f"d:X{n}.1", f"m:PH.{n}")
        self.assertIn("whether it can give what it has been told", kit.wired(10).said("not_checkable"))

    def robot(self, awg=14, told=None, lines=None, amps=20, takes=30, cable=None):
        """Two drivers, and the motor of the first one."""
        kit = Kit(b=battery(), d1=driver("drv", amps), m1=motor("mot", takes), d2="drv", m2="mot")
        for d in ("d1", "d2") if told else ():
            kit.set(d, max_phase_a=told)
        kit.net("v", "power", "b:X.1", "d1:J.1", "d2:J.1").net("g", "ground", "b:X.2", "d1:J.2", "d2:J.2")
        for i in (1, 2, 3):
            kit.net(f"p{i}", "phase", f"d1:X{i}.1", f"m1:PH.{i}").net(f"q{i}", "phase", f"d2:X{i}.1", f"m2:PH.{i}")
        for net, pins in (lines or {}).items():
            next(n for n in kit.design["nets"] if n["id"] == net)["pins"] = pins
        return kit.wired(8, only=("v", "g")).wired(awg, cable, only=[f"{x}{i}" for x in "pq" for i in (1, 2, 3)])

    def test_a_driver_for_each_motor_is_right(self):
        self.quiet(self.robot(12))

    def test_two_drivers_on_the_phases_of_one_motor(self):
        kit = self.robot(12, lines={f"p{i}": [f"d1:X{i}.1", f"d2:X{i}.1", f"m1:PH.{i}"] for i in (1, 2, 3)})
        self.assertIn("output_against_output", kit.codes("error"))
        self.assertLessEqual({"d1:X1.1", "d2:X1.1"}, kit.lit("output_against_output"))

    def test_two_phases_of_one_driver_on_one_line(self):
        kit = self.robot(12, lines={"p1": ["d1:X1.1", "d1:X2.1", "m1:PH.1"], "p2": ["m1:PH.2"]})
        self.assertLessEqual({"d1:X1.1", "d1:X2.1"}, kit.lit("output_against_output", "error"))
        self.assertIn("m1:PH.2", kit.lit("needed_pin_free", "error"))   # on a line of its own, it is joined to nothing

    def test_a_wire_thinner_than_what_the_driver_may_give(self):
        """What a driver gives at most is a peak: it is an error only against what it has been told to give."""
        self.assertEqual({(f["code"], f["level"]) for f in self.robot(28).findings if f["level"] != "info"}, {("too_much_current", "warning")})
        self.assertIn("tell the driver how much to give, in its firmware and here", self.robot(28).said("too_much_current"))
        self.assertEqual(self.robot(28, told=5).codes("error"), {"too_much_current"})
        self.quiet(self.robot(20, told=5))

    def test_a_motor_that_takes_less_than_what_its_driver_gives(self):
        self.assertIn("m1", self.robot(12, takes=10).lit("too_much_current"))
        self.assertEqual({f["level"] for f in self.robot(12, takes=10, told=15).of("too_much_current")}, {"error"})
        self.quiet(self.robot(12, takes=10, told=9))

    def test_a_driver_told_to_give_more_than_it_can(self):
        self.assertIn("d1", self.robot(8, told=25).lit("too_much_current", "error"))

    def test_a_driver_that_does_not_say_what_it_gives(self):
        kit = self.robot(12, amps=None)
        self.assertTrue([f for f in kit.of("not_checkable") if "phase" in f["text"]["en"] and "d1" in str(f["at"])])

    def peaks(self, awg=28, told=None, drives=20, takes=None, takes_peak=30):
        """A driver and a motor of which only what they give and take for a moment is known."""
        kit = Kit(b=battery(), d=driver("drv", None, peak_a=drives), m=motor("mot", takes, **({} if takes_peak is None else {"peak_a": takes_peak})))
        if told:
            kit.set("d", max_phase_a=told)
        kit.net("v", "power", "b:X.1", "d:J.1").net("g", "ground", "b:X.2", "d:J.2")
        for i in (1, 2, 3):
            kit.net(f"p{i}", "phase", f"d:X{i}.1", f"m:PH.{i}")
        return kit.wired(8, only=("v", "g")).wired(awg, only=("p1", "p2", "p3"))

    def test_a_peak_is_not_taken_for_a_current_that_goes_on(self):
        """The tables of the wires are of a current that does not stop: with only the peak, they are not used, and it is said."""
        kit = self.peaks()
        self.assertEqual(kit.of("too_much_current"), [])
        self.assertIn("known only for a moment", kit.said("not_checkable"))
        self.assertIn("solo para un momento", kit.said("not_checkable", tongue="es"))
        self.assertIn("Say in its settings what it is told to give by each phase", kit.said("not_checkable"))
        self.assertIn("d", kit.lit("not_checkable"))

    def test_told_how_much_the_wires_are_looked_at(self):
        self.assertEqual(self.peaks(told=9).codes("error"), {"too_much_current"})       # 28 AWG
        self.assertEqual(self.peaks(16, told=9).of("too_much_current"), [])
        self.assertNotIn("known only for a moment", self.peaks(16, told=9).said("not_checkable"))

    def test_more_than_the_peak_is_never_right(self):
        self.assertIn("peaks of 20 A", self.peaks(8, told=25).said("too_much_current", "error"))
        self.assertIn("picos de 20 A", self.peaks(8, told=25).said("too_much_current", "error", "es"))
        self.assertIn("m", self.peaks(12, told=15, takes_peak=10).lit("too_much_current", "error"))

    def test_the_peak_of_a_driver_against_its_motor(self):
        for more in ({"takes": 10, "takes_peak": None}, {"takes_peak": 10}):
            with self.subTest(more):
                kit = self.peaks(12, **more)
                self.assertEqual({f["level"] for f in kit.of("too_much_current")}, {"warning"})
                self.assertIn("peaks of up to 20 A", kit.said("too_much_current"))
        self.assertEqual(self.peaks(12, takes_peak=30).of("too_much_current"), [])

    def test_a_figure_of_a_pin_has_a_document_of_its_own(self):
        """That of the pin is of its name and its line: what the rules use is as good as where the figure comes from."""
        for of, word in (({"origin": "assumed", "note": "By eye"}, "(assumed)"), ({"origin": "source", "source": "shop"}, "(not of its maker)"), ({"origin": "source", "source": "sheet"}, "")):
            with self.subTest(of):
                r = regulator(amps=1)
                r["pins"][2]["figures_from"] = {"max_a": of}
                r["electrical"]["max_a"] = figure(None)
                kit = Kit(b=battery(), r=r, l=board(volts=(4, 6), amps=2)).net("v", "power", "b:X.1", "r:I.1").net("five", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2")
                said = kit.said("too_much_current", "error")
                self.assertIn(f"gives 1 A {word}".strip(), said)
                self.assertEqual("(" in said, bool(word))

    def test_the_cautious_table_says_what_wire_it_is_of(self):
        kit = self.peaks(18, told=10)
        for word in ("200 °C", "150 °C", "80 %", "PVC"):
            self.assertIn(word, kit.said("too_much_current", "warning"))
            self.assertIn(word, kit.said("too_much_current", "warning", "es"))
            self.assertTrue(any(word in t["es"] and "table" in t["en"] for t in kit.check()["not_checked"]))


class Currents(Quiet):
    def lossy(self, fuse=1, awg=16, **more):
        """24 V, a fuse of 1 A, and a regulator to 5 V with 3 A."""
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=fuse), r=regulator(amps=3, **more), l=board(volts=(4, 6), amps=3))
        return kit.net("v", "power", "b:X.1", "f:A.1").net("vf", "power", "f:B.1", "r:I.1").net("five", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2").wired(awg)

    def test_a_linear_regulator_takes_what_it_gives(self):
        kit = self.lossy(linear=True)
        self.assertEqual(kit.codes("error"), {"too_much_current"})
        self.assertIn("3.0 A", kit.said("too_much_current"))
        self.quiet(self.lossy(fuse=3, linear=True))

    def test_one_that_says_its_efficiency(self):
        self.quiet(self.lossy(efficiency=figure(0.9)))              # 15 W of 24 V: 0.69 A
        self.assertEqual(self.lossy(efficiency=figure(0.6)).codes("error"), {"too_much_current"})     # 1.04 A
        self.assertEqual(self.lossy(efficiency=figure(0.9)).of("not_checkable"), [])

    def test_one_that_says_nothing_is_said_with_both_figures(self):
        kit = self.lossy()
        said = kit.said("not_checkable")
        for word in ("85 %", "assumed", "0.7 A", "3.0 A", "«r»"):
            self.assertIn(word, said)
        self.assertEqual(len(kit.of("not_checkable")), 1)

    def two_ports(self, big, small):
        """A board with a port of 0.5 A and another one of 10, that are one line inside."""
        ports = board("p", pin("P.1", "power", "power_out", 5, None, 0.5), pin("Q.1", "power", "power_out", 5, None, 10), links=[("power", "P.1", "Q.1")], volts=(10, 50), amps=5)
        kit = Kit(b=battery(), p=ports, l=board("l", volts=(3, 6), amps=big), l2=board("l2", volts=(3, 6), amps=small))
        return kit.net("v", "power", "b:X.1", "p:J.1").net("x", "power", "p:P.1", "l:J.1").net("y", "power", "p:Q.1", "l2:J.1").net("g", "ground", "b:X.2", "p:J.2", "l:J.2", "l2:J.2").wired(10)

    def test_the_limit_of_a_pin_is_not_that_of_the_one_beside_it(self):
        self.quiet(self.two_ports(0.4, 8))
        kit = self.two_ports(8, 0.1)
        self.assertEqual(kit.codes("error"), {"too_much_current"})
        self.assertIn("p:P.1", kit.lit("too_much_current"))
        kit = self.two_ports(0.5, 9.9)                              # each one is right, and it is not known whether the two together are
        self.assertEqual((kit.codes("error"), kit.codes("warning")), (set(), {"too_much_current"}))
        kit.parts["p"]["shared_limits"] = [{"id": "all", "name": text("Its outputs"), "pins": ["P.1", "Q.1"], "max_a": figure(10)}]
        del kit.findings
        self.assertEqual(kit.codes("error"), {"too_much_current"})  # and if its part says it, it is known
        kit.parts["p"]["shared_limits"][0]["max_a"] = figure(11)
        del kit.findings
        self.quiet(kit)

    def test_each_output_of_a_power_board_has_the_limit_of_its_plug_and_the_board_its_own(self):
        """`mjpower-ss`: 15 A by each of its six plugs, and 45 A by them all."""
        def shared(*amps):
            kit = Kit(b=battery(volts=(24, 24), amps=200), p="mjpower-ss", **{f"l{i}": board(f"l{i}", amps=a) for i, a in enumerate(amps, 1)})
            kit.net("v", "power", "b:X.1", "p:P7.1").net("g", "ground", "b:X.2", "p:P7.2", *(f"l{i + 1}:J.2" for i in range(len(amps))))
            for i in range(1, len(amps) + 1):
                kit.net(f"o{i}", "power", f"p:P{i}.1", f"l{i}:J.1")
            return kit.wired(4).lit("too_much_current", "error")
        self.assertEqual(shared(14, 14, 14), set())
        self.assertEqual(shared(16, 1), {"p", "p:P1.1", "o1"})
        self.assertEqual(shared(14, 14, 14, 14), {"p", "o1", "o2", "o3", "o4"})

    def test_what_hangs_from_a_board_gets_in_by_its_way_in(self):
        """A board of 0.2 A that gives 5 V to servos of 5 A, from a battery, a fuse and wires made for the 0.2."""
        def kit(amps, fuse=1):
            hub = board("hub", pin("P.1", "power", "power_out", 5, None, 6), amps=0.2, volts=(6, 30))
            return Kit(b=battery(volts=(12, 12), amps=10), f=two_ways("fu", "fuse", amps=fuse), l=hub, s=board("ser", volts=(4, 6), amps=amps)).net("v", "power", "b:X.1", "f:A.1") \
                .net("w", "power", "f:B.1", "l:J.1").net("five", "power", "l:P.1", "s:J.1").net("g", "ground", "b:X.2", "l:J.2", "s:J.2").wired(26, only=("v", "w")).wired(12, only=("five", "g"))
        self.quiet(kit(0.3))                                        # 1.5 W of the 2.4 that its 0.2 A are: what it takes counts what it gives
        self.assertIn("f", kit(5).lit("too_much_current", "error"))
        self.assertLessEqual({"w0", "w1"}, kit(5, fuse=5).lit("too_much_current", "error"))
        self.assertIn("2.7 A", kit(5).said("too_much_current"))     # its own 0.2, and 25 W at 12 V with 85 %

    def test_a_fuse_whose_way_in_takes_less_than_its_way_out(self):
        fuse = part("f", "fuse", [pin("A.1", "power", "passive", None, 60, 2), pin("B.1", "power", "passive", None, 60, 20)], ("power", "A.1", "B.1"), volts=(None, 60), amps=20)
        for amps, right in ((8, False), (1.5, True)):
            kit = Kit(b=battery(), f=fuse, l=board(amps=amps)).net("v", "power", "b:X.1", "f:A.1").net("w", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(14)
            self.assertEqual(kit.lit("too_much_current", "error") & {"f", "f:A.1"}, set() if right else {"f", "f:A.1"})

    def test_two_pins_that_do_not_take_the_same(self):
        """8 A by two pins of one line, that share it alike: one of 1 A, and the other one of 20 or that does not say it."""
        for other in (20, None):
            def kit(first):
                wide = part("l", "mcu_board", [pin("J.1", "power", "power_in", max_a=first), pin("J.2", "ground", "power_in", 0), pin("J.3", "power", "power_in", max_a=other)], ("power", "J.1", "J.3"), volts=(3, 50), amps=8)
                return Kit(b=battery(), l=wide).net("v", "power", "b:X.1", "l:J.1", "l:J.3").net("g", "ground", "b:X.2", "l:J.2").wired(12)
            with self.subTest(other):
                self.assertIn("l:J.1", kit(1).lit("too_much_current", "warning"))
                self.assertIn("4.0 A by each one", kit(1).said("too_much_current"))
                self.quiet(kit(5))

    def hot(self, amps, source="sheet"):
        fuse = {**two_ways("f", "fuse", max_v=60, amps=30)}
        for p in fuse["pins"]:
            p["max_a"] = None
        fuse["electrical"]["max_a_at"] = [{"temp_c": t, "value": a, **({"source": source, "at": "Fig. 2"} if source else {})} for t, a in ((-40, 30), (20, 27), (65, 23), (110, 18))]
        return Kit(b=battery(), f=fuse, l=board(amps=amps)).net("v", "power", "b:X.1", "f:A.1").net("w", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(8)

    def test_a_fuse_lets_less_through_when_it_is_hot(self):
        """One called of 30 A lets 27 through at 20 °C, and 23 at 65."""
        self.assertEqual(self.hot(22).findings, [])                 # at 110 °C it would not do: nobody has said that it is there
        for amps, level, words in ((25, "warning", "with 65 °C around it «f» lets 23 A through"), (28, "warning", "with 20 °C around it «f» lets 27 A through"), (31, "error", "gives 30 A")):
            with self.subTest(amps):
                f, = [f for f in self.hot(amps).findings if "f" in {a["id"] for a in f["at"]}]
                self.assertEqual((f["code"], f["level"]), ("too_much_current", level))
                self.assertIn(words, f["text"]["en"])
        self.assertIn("27 A (assumed)", self.hot(28, None).said("too_much_current"))

    def test_the_fuse_of_the_library(self):
        kit = Kit(b=battery(), f="fuse-ato-30a", l=board(amps=28)).net("v", "power", "b:X.1", "f:IN.1").net("w", "power", "f:OUT.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(8)
        self.assertIn("f", kit.lit("too_much_current", "warning"))

    def test_a_linear_one_does_not_give_more_than_what_gets_in(self):
        for gets, right in ((6.5, False), (14, True)):
            kit = Kit(b=battery(volts=(gets, gets)), r=regulator(level=12, volts=(5, 40), linear=True), l=board(volts=(10, 14)))
            kit.net("v", "power", "b:X.1", "r:I.1").net("o", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2").wired(14)
            self.assertEqual(kit.lit("supply_out_of_range", "error"), set() if right else {"r", "r:O.1", "r:I.1"})

    def test_what_gets_in_by_a_pin(self):
        for amps, right in ((8, False), (2, True)):
            taker = board("l", amps=amps)
            taker["pins"][0] = {**taker["pins"][0], "max_a": 2}
            kit = Kit(b=battery(), l=taker).fed("l").wired(10)
            self.assertEqual(kit.lit("too_much_current", "error"), set() if right else {"l", "l:J.1", "v"})

    def test_a_chain_puts_through_its_first_servo_what_all_take(self):
        def chain(n):
            kit = Kit(b=battery(volts=(5, 5)), **{f"s{i}": "xl330-m288-t" for i in range(n)}).set("s0", servo_id=1)
            kit.net("g", "ground", "b:X.2", *(f"s{i}:TTL-A.1" for i in range(n)))
            back, data = "b:X.1", None
            for i in range(n):
                kit.set(f"s{i}", servo_id=i + 1, max_a=1.74).net(f"v{i}", "power", back, f"s{i}:TTL-A.2")
                if data:
                    kit.net(f"d{i}", "servo", data, f"s{i}:TTL-A.3")
                back, data = f"s{i}:TTL-B.2", f"s{i}:TTL-B.3"
            return kit.wired(16)
        self.assertIn("s0:TTL-A.2", chain(2).lit("too_much_current", "error"))   # 3.48 A, and the plug is of 3
        self.assertNotIn("too_much_current", chain(1).codes())

    def test_what_several_pins_give_between_them_all(self):
        """The four USB ports of a computer: 0.6 A for all of them, and 1.6 if it is told that its supply is of 5 A."""
        def computer(used, amps, raised=None, group=0.6):
            ports = [pin(f"U.{i}", "power", "power_out", 5) for i in (1, 2, 3, 4)]
            pc = board("pc", *ports, kind="sbc", volts=(4.5, 5.5), amps=3, shared_limits=[
                {"id": "usb", "name": text("Its USB ports"), "pins": [p["id"] for p in ports], "max_a": figure(group), "raised": {"setting": "usb_max", "max_a": figure(1.6)}}])
            kit = Kit(b=battery(volts=(5, 5)), pc=pc)
            if raised is not None:
                kit.set("pc", usb_max=raised)
            for i in range(1, used + 1):
                kit.put(f"d{i}", board("dev", kind="can_transceiver", volts=(4.5, 5.5), amps=amps) if i == 1 else "dev")
                kit.net(f"u{i}", "power", f"pc:U.{i}", f"d{i}:J.1")
            return kit.net("v", "power", "b:X.1", "pc:J.1").net("g", "ground", "b:X.2", "pc:J.2", *(f"d{i}:J.2" for i in range(1, used + 1))).wired()
        self.quiet(computer(1, 0.55))
        self.assertEqual(computer(1, 0.55).of("not_checkable"), [])
        for kit in (computer(2, 0.55), computer(2, 0.55, raised=False), computer(4, 0.55, raised=True)):
            self.assertEqual(kit.codes("error"), {"too_much_current"})
            self.assertIn("pc", kit.lit("too_much_current"))
        self.assertIn("«usb_max»", computer(2, 0.55).said("too_much_current"))
        self.quiet(computer(2, 0.55, raised=True))
        self.assertTrue(any("«pc»" in f["text"]["en"] and "How much current" in f["text"]["en"] for f in computer(2, 0.55, group=None).of("not_checkable")))

    def test_what_it_takes_as_a_rule_is_enough_to_know_that_a_wire_is_thin(self):
        kit = Kit(b=battery(), l=board(amps=None, typical=8)).fed("l").wired(26)
        self.assertEqual(kit.codes("error"), {"too_much_current"})
        self.assertIn("«l»", kit.said("not_checkable"))             # and how much it takes at most is still not known
        self.quiet(Kit(b=battery(), l=board(amps=None, typical=0.1)).fed("l").wired(26))

    def test_a_wire_in_a_cable_with_others_takes_less(self):
        """NASA EEE-INST-002, table 4A: 20 AWG, 6.5 A alone and 3.7 A with others."""
        load = board(amps=6)
        self.quiet(Kit(b=battery(), l=load).fed("l").wired(20))
        kit = Kit(b=battery(), l=load).fed("l").wired(20, "both")
        self.assertEqual(kit.codes("warning"), {"too_much_current"})
        self.assertIn("3.7 A", kit.said("too_much_current"))
        self.quiet(Kit(b=battery(), l=load).fed("l").wire("v", "b:X.1", "l:J.1", 20, "one").wire("g", "b:X.2", "l:J.2", 20))    # a cable of one wire is a wire


class Diodes(Quiet):
    def two_batteries(self, *types, kind="connector", link=True):
        diode = part("di", kind, [pin("A.1", "power", types[0], None, 50, 20), pin("K.1", "power", types[1], None, 50, 20)],
                     *([("power", "A.1", "K.1", "one_way")] if link else []), volts=(None, 50), amps=1 if kind == "mcu_board" else 20)
        kit = Kit(b1=battery(), b2="cell", d1=diode, d2="di", l=board(amps=8))
        return kit.net("v1", "power", "b1:X.1", "d1:A.1").net("v2", "power", "b2:X.1", "d2:A.1").net("w", "power", "d1:K.1", "d2:K.1", "l:J.1") \
            .net("g", "ground", "b1:X.2", "b2:X.2", "l:J.2").wired(10)

    def test_what_the_finding_asks_for_can_be_written(self):
        kit = Kit(b1=battery(), b2="cell", l=board(amps=8)).net("w", "power", "b1:X.1", "b2:X.1", "l:J.1").net("g", "ground", "b1:X.2", "b2:X.2", "l:J.2").wired(10)
        self.assertIn("put a diode in each", kit.said("supplies_in_parallel", "error"))
        for types in (("passive", "passive"), ("power_in", "power_out")):
            for kind in ("connector", "distribution", "regulator", "mcu_board"):
                with self.subTest(types, kind=kind):
                    self.quiet(self.two_batteries(*types, kind=kind))

    def beside_one_without(self, high, low, both=False):
        """`high`, by a diode, on the line of `low`, which has none, or has one."""
        diode = part("di", "connector", [pin("A.1", "power", "passive", None, 50), pin("K.1", "power", "passive", None, 50)], ("power", "A.1", "K.1", "one_way"), volts=(None, 50), amps=50)
        kit = Kit(b=battery("one", high, 30), z=battery("two", low, 30), d=diode, l=board(volts=(3, 20), amps=2))
        kit.net("a", "power", "b:X.1", "d:A.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2")
        if both:
            return kit.put("d2", "di").net("a2", "power", "z:X.1", "d2:A.1").net("o", "power", "d:K.1", "d2:K.1", "l:J.1").wired(14)
        return kit.net("o", "power", "d:K.1", "z:X.1", "l:J.1").wired(14)

    def test_one_diode_alone_does_not_keep_the_current_out_of_the_other(self):
        """A LiPo of four cells, by a diode, onto one of three without one."""
        kit = self.beside_one_without((13.2, 16.8), (9.9, 12.6))
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})
        self.assertIn("«z»", kit.said("supplies_in_parallel"))
        self.quiet(self.beside_one_without((13.2, 16.8), (9.9, 12.6), both=True))   # and done what it says, it is right
        self.quiet(self.beside_one_without((5, 5), (9.9, 12.6)))    # the one with the diode never has more
        self.quiet(self.beside_one_without((5.1, 5.1), (5, 5)))     # 2 %: the same voltage

    def test_one_by_a_diode_whose_voltage_is_not_known(self):
        kit = self.beside_one_without((None, None), (9.9, 12.6))
        self.assertIn("by a diode to the line of another one", kit.said("not_checkable"))

    def test_with_nothing_before_them_they_feed_nothing(self):
        kit = self.two_batteries("power_in", "power_out", kind="regulator")
        kit.design["nets"], kit.design["wires"] = [n for n in kit.design["nets"] if n["id"] not in ("v1", "v2")], []
        kit.wired(10)
        self.assertEqual(kit.codes(), {"no_supply"})
        self.assertLessEqual({"d1", "d2"}, kit.lit("no_supply"))

    def test_the_voltage_and_the_current_go_through_it_one_way_only(self):
        kit = self.two_batteries("passive", "passive")
        kit.design["components"][-1]["part"] = "small"
        kit.parts["small"] = board("small", volts=(3, 12), amps=30)
        self.assertLessEqual({"supply_out_of_range", "too_much_current"}, kit.codes("error"))
        self.assertIn("d1", kit.lit("too_much_current"))
        kit = self.two_batteries("passive", "passive")
        kit.parts["cell"]["electrical"]["max_a"] = figure(5)        # the battery before the diode gives what the load after it takes, 8 A
        self.assertLessEqual({"b1", "b2"}, kit.lit("too_much_current", "error"))
        back = self.two_batteries("passive", "passive")
        for net, pins in (("v1", ["b1:X.1", "d1:K.1"]), ("v2", ["b2:X.1", "d2:K.1"]), ("w", ["d1:A.1", "d2:A.1", "l:J.1"])):
            next(n for n in back.design["nets"] if n["id"] == net)["pins"] = pins
        back.design["wires"] = []
        self.assertIn("no_supply", back.wired(10).codes("error"))


class Buses(Quiet):
    def spi(self, *chosen, sensor=SPI, second_bus=False, i2c=None):
        """A computer and as many sensors: `chosen`, the line of the chip select of each one, or None."""
        host = board("host", *(pin(f"J.{3 + i}", "spi", "in" if r == "miso" else "out", 3.3, 5.5, role=r) for i, r in enumerate(("sck", "mosi", "miso") * 2)),
                     *(pin(f"K.{i}", "gpio", "bidir", 3.3, 5.5) for i in (1, 2)), volts=(3, 5.5))
        kit = Kit(b=battery(volts=(3.3, 3.3)), h=host)
        for i, _ in enumerate(chosen, 1):
            kit.put(f"s{i}", board("s", *sensor, kind="imu", volts=(3, 5.5), amps=0.05, i2c=i2c))
        who = [f"s{i}" for i in range(1, len(chosen) + 1)]
        kit.fed("h", *who)
        for i, x in enumerate(who):
            bus = i if second_bus else 0
            for way in (3, 4, 5):
                net = next((n for n in kit.design["nets"] if n["id"] == f"spi{way}{bus}"), None)
                if net:
                    net["pins"].append(f"{x}:J.{way}")
                else:
                    kit.net(f"spi{way}{bus}", "spi", f"h:J.{way + 3 * bus}", f"{x}:J.{way}")
        for x, line in zip(who, chosen):
            net = next((n for n in kit.design["nets"] if n["id"] == line), None)
            if net:
                net["pins"].append(f"{x}:J.6")
            elif line:
                kit.net(line, "spi", f"h:K.{line[-1]}", f"{x}:J.6")
        return kit.wired()

    def test_two_sensors_with_a_chip_select_each_share_their_miso(self):
        """The one that is not chosen lets the line go."""
        self.quiet(self.spi("cs1", "cs2"))

    def test_the_same_chip_select_or_none(self):
        self.assertEqual(self.spi("cs1", "cs1").codes(), {"spi_cs_shared"})
        self.assertEqual(self.spi("cs1", None).codes(), {"spi_no_cs"})

    def test_a_chip_select_on_the_ground_is_always_chosen(self):
        self.quiet(self.spi("g"))                                   # alone on its bus, it may be
        self.quiet(self.spi("g", "g", second_bus=True))
        self.assertEqual(self.spi("g", "g").codes(), {"spi_cs_shared"})
        self.assertIn("ground", self.spi("g", "g").said("spi_cs_shared"))

    def test_a_chip_select_on_the_supply_is_never_chosen(self):
        self.assertEqual(self.spi("v", "cs1").codes(), {"spi_no_cs"})

    def test_a_sensor_that_also_speaks_i2c(self):
        """Its pins say what they are on I2C: on an SPI bus its address does not matter, and its chip select does."""
        both = (pin("J.3", "i2c", "open_drain", None, 5, role="scl"), SPI[1], pin("J.5", "i2c", "open_drain", None, 5, role="sda"), SPI[3])
        address = {"default_address": 0x4A, "addresses": [0x4A, 0x4B], "pullup_ohm": 10000}
        self.quiet(self.spi("cs1", "cs2", sensor=both, i2c=address))
        self.assertEqual(self.spi("cs1", "cs1", sensor=both, i2c=address).codes(), {"spi_cs_shared"})
        self.assertEqual(self.spi("cs1", None, sensor=both, i2c=address).codes(), {"spi_no_cs"})

    def test_a_chip_select_on_the_supply_chooses_i2c(self):
        """As the sheet of a BME280 asks for: with two of them, the two are on the supply."""
        sensor = board("bme", *I2C, pin("J.5", "spi", "in", 3.3, 3.6, role="cs"), kind="imu", volts=(1.7, 3.6), amps=0.01,
                       i2c={"default_address": 0x76, "addresses": [0x76, 0x77], "pullup_ohm": None})
        host = board("host", *I2C, volts=(3, 5.5), i2c={"default_address": 0, "addresses": [], "pullup_ohm": 2200})
        kit = Kit(b=battery(volts=(3.3, 3.3)), h=host, s1=sensor, s2="bme").set("s2", i2c_address=0x77)
        kit.net("v", "power", "b:X.1", "h:J.1", "s1:J.1", "s2:J.1", "s1:J.5", "s2:J.5").net("g", "ground", "b:X.2", "h:J.2", "s1:J.2", "s2:J.2")
        self.quiet(kit.net("sda", "i2c", "h:J.3", "s1:J.3", "s2:J.3").net("scl", "i2c", "h:J.4", "s1:J.4", "s2:J.4").wired())

    def uart(self, *pins, function="uart", kind=None):
        ways = UART if kind is None else [{**p, "type": kind} for p in UART]
        return Kit(b=battery(volts=(5, 5)), m1=board("m", *ways), m2="m").fed("m1", "m2").net("s", function, *pins).wired()

    def test_a_port_that_talks_to_another_that_talks(self):
        """By what the pins are, and not by their type nor by the name of the line."""
        self.quiet(self.uart("m1:J.3", "m2:J.4", kind="bidir"))
        self.assertEqual(self.uart("m1:J.3", "m2:J.3", kind="bidir").codes("error"), {"uart_not_crossed"})
        self.assertEqual(self.uart("m1:J.3", "m2:J.3").codes("error"), {"output_against_output"})    # said once
        self.assertEqual(self.uart("m1:J.4", "m2:J.4", function="gpio").codes(), {"uart_not_crossed"})
        self.assertEqual(self.uart("m1:J.4", "m2:J.4", function="gpio", kind="bidir").codes("warning"), {"uart_not_crossed"})
        kit = self.uart("m1:J.4", "m2:J.4", function="gpio")        # two pins of a port used for another thing: somebody else drives them
        kit.put("k", board("k", pin("J.3", "gpio", "out", 3.3, 3.6)))
        for n, way in (("v", "J.1"), ("g", "J.2"), ("s", "J.3")):
            next(x for x in kit.design["nets"] if x["id"] == n)["pins"].append(f"k:{way}")
            kit.wire(n, f"m2:{'J.4' if n == 's' else way}", f"k:{way}")
        self.quiet(kit)


class SaidInOtherWords(Quiet):
    """Which line of a bus a pin is, when it does not say it (`role`): the other uses of its sheet do, or its name."""
    def with_uses(self, one, other, function="i2c", also=("gpio", "bidir")):
        """A small computer with two pins that are of a bus in their other uses, and a sensor."""
        roles, more = (("sda", "scl"), {"i2c": {"default_address": 0x4A, "addresses": [0x4A], "pullup_ohm": 10000}}) if function == "i2c" else (("tx", "rx"), {})
        kinds = ("open_drain", "open_drain") if function == "i2c" else ("out", "in")
        c = board("c", *({**pin(f"K.{i}", *also, 3.3, 3.6), "alternates": uses} for i, uses in ((1, one), (2, other))), volts=(3, 5.5), amps=0.1)
        s = board("s", *(pin(f"S.{i}", function, t, 3.3, 5.5, role=r) for i, (t, r) in enumerate(zip(kinds, roles), 1)), kind="imu", volts=(3, 5.5), amps=0.01, **more)
        return Kit(b=battery(volts=(3.3, 3.3)), c=c, s=s).fed("c", "s").net("a", function, "c:K.1", "s:S.1").net("z", function, "c:K.2", "s:S.2").wired()

    def test_the_lines_of_an_i2c_by_the_other_uses_of_the_computer(self):
        for sda, scl in ((["I2C1 SDA"], ["I2C1 SCL"]), (["SPI0_SCLK", "I2C0_SDA", "UART1 TX"], ["I2C0_SCL", "PWM2"]), (["SDA0"], ["SCL0"])):
            with self.subTest(sda=sda):
                self.quiet(self.with_uses(sda, scl))
                kit = self.with_uses(scl, sda)
                self.assertEqual(kit.codes("error"), {"bus_lines_crossed"})
                self.assertIn("By the other uses that its sheet gives it, c:K.1 («K.1») is SCL", kit.said("bus_lines_crossed"))
        for blind in ((["ADC0"], ["ADC1"]), ([], []), (["I2C0 SDA", "I2C1 SCL"], ["I2C0 SCL", "I2C1 SDA"])):
            kit = self.with_uses(*blind)                            # its sheet does not say it, or that it can be either
            self.assertEqual(kit.codes(), set())
            self.assertLessEqual({"c:K.1", "c:K.2"}, kit.lit("not_checkable"))

    def test_a_pin_that_is_of_another_port_in_its_first_use(self):
        """Declared as SDA, on a serial port: what counts there is that it is its TX."""
        c = board("c", {**pin("K.1", "i2c", "open_drain", 3.3, 3.6, role="sda"), "alternates": ["UART1 TX"]}, {**pin("K.2", "i2c", "open_drain", 3.3, 3.6, role="scl"), "alternates": ["UART1 RX"]}, volts=(3, 5.5), amps=0.1)
        for crossed in (True, False):
            r = board("r", *UART, volts=(3, 5.5), amps=0.1)
            kit = Kit(b=battery(volts=(3.3, 3.3)), c=c, r=r).fed("c", "r").net("t", "uart", "c:K.1", "r:J.4" if crossed else "r:J.3").net("u", "uart", "c:K.2", "r:J.3" if crossed else "r:J.4").wired()
            self.assertEqual("uart_not_crossed" in kit.codes(), not crossed)

    def rs485(self, first, second, same=True):
        def one(ident, names):
            return board(ident, *({**pin(f"R.{i}", "rs485", "bidir", None, 12), "name": n} for i, n in enumerate(names, 1)), kind="can_transceiver", volts=(3, 5.5), amps=0.05)
        a = one("a", first)
        kit = Kit(b=battery(volts=(5, 5)), a=a, z="a" if same and first == second else one("z", second))
        return kit.fed("a", "z")

    def test_an_rs485_by_the_names_of_its_pins(self):
        for names in (("A", "B"), ("D+", "D-"), ("DATA+", "DATA-"), ("A/D+", "B/D-")):
            straight = self.rs485(names, names).net("a", "rs485", "a:R.1", "z:R.1").net("z", "rs485", "a:R.2", "z:R.2").wired()
            crossed = self.rs485(names, names).net("a", "rs485", "a:R.1", "z:R.2").net("z", "rs485", "a:R.2", "z:R.1").wired()
            with self.subTest(names):
                self.assertNotIn("bus_lines_crossed", straight.codes())
                self.assertEqual("bus_lines_crossed" in crossed.codes("error"), names[0] != "A/D+")
                self.assertEqual("do not say which of its lines they are" in crossed.said("not_checkable"), names[0] == "A/D+")

    def test_two_makers_may_call_them_the_other_way_round(self):
        crossed = self.rs485(("A", "B"), ("A", "B")).net("a", "rs485", "a:R.1", "z:R.2").net("z", "rs485", "a:R.2", "z:R.1").wired()
        for part_ in crossed.parts.values():                        # and with its pins written as those of a serial port, as the sheets of some do
            for p in part_["pins"]:
                p["function"] = "uart" if p["function"] == "rs485" else p["function"]
        self.assertIn("bus_lines_crossed", crossed.codes("error"))
        kit = self.rs485(("A", "B"), ("A", "B"), same=False).net("a", "rs485", "a:R.1", "z:R.2").net("z", "rs485", "a:R.2", "z:R.1").wired()
        self.assertEqual(kit.codes("error"), set())
        self.assertIn("Not all the makers call them the same", kit.said("bus_lines_crossed", "warning"))

    def test_past_a_level_converter_it_is_not_known_and_it_is_said(self):
        """Its part does not say which pin of one side goes with which of the other one; with its `links`, a TX with a TX is seen."""
        for linked in (False, True):
            links = [("gpio", f"L.{i}", f"H.{i}") for i in (1, 2)] if linked else []
            shift = part("x", "distribution", [pin(f"{s}.{i}", "gpio", "bidir", 3.3, 5.5) for s in "LH" for i in (1, 2)], *links)
            kit = Kit(b=battery(volts=(5, 5)), a=board("a", *UART, volts=(3, 5.5), amps=0.1), z="a", x=shift).fed("a", "z")
            kit.net("t", "uart", "a:J.3", "x:L.1").net("u", "uart", "a:J.4", "x:L.2").net("v5", "uart", "x:H.1", "z:J.3").net("w5", "uart", "x:H.2", "z:J.4").wired()
            with self.subTest(linked=linked):
                self.assertEqual("whose part does not say by which pin each one comes out" in kit.said("not_checkable"), not linked)
                self.assertEqual(bool(kit.codes("error")), linked)
                if not linked:
                    self.assertLessEqual({"t", "u", "v5", "w5", "x"}, kit.lit("not_checkable"))


class BesideItsBus(Quiet):
    """The wire of a serial port on the pin beside, one that only says 1 or 0."""
    def pair(self, *ways):
        mine = [pin("K.1", "uart", "in", 3.3, 3.6, role="rx"), {**pin("K.2", "control", "in", 3.3, 3.6), "name": "RESET"}, pin("K.3", "uart", "out", 3.3, 3.6, role="tx")]
        other = [pin("K.1", "uart", "out", 3.3, 3.6, role="tx"), pin("K.2", "uart", "in", 3.3, 3.6, role="rx")]
        kit = Kit(b=battery(volts=(5, 5)), m=board("m", *mine, volts=(4, 6)), o=board("o", *other, volts=(4, 6))).fed("m", "o")
        return kit.net("one", "uart", "o:K.1", *(f"m:{way}" for way in ways)).net("two", "uart", "o:K.2", "m:K.3").wired(24)

    def test_on_its_reset(self):
        self.quiet(self.pair("K.1"))
        kit = self.pair("K.2")
        self.assertEqual([(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"], [("bus_lines_crossed", "warning")])
        self.assertIn("gets to «m» by m:K.2 («RESET»), which is no pin of one, and m:K.1 of «m», which is, on no line of it", kit.said("bus_lines_crossed"))

    def test_with_its_own_pin_there_too_it_may_be_on_purpose(self):
        """Such as the enable of an RS485 that goes with what is sent."""
        self.quiet(self.pair("K.1", "K.2"))

    def test_what_turns_the_supply_of_a_small_computer_off(self):
        """`3V3_EN` of a Pico, beside its ground."""
        pico = board("p", {**pin("K.1", "control", "in", None, 5.5), "name": "3V3_EN"}, volts=(1.8, 5.5), amps=0.1)
        kit = Kit(b=battery(volts=(5, 5)), p=pico).net("v", "power", "b:X.1", "p:J.1").net("g", "ground", "b:X.2", "p:J.2", "p:K.1").wired()
        self.assertEqual([(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"], [("no_supply", "warning")])


class FeedsNobody(Quiet):
    """A supply that nothing hangs from, in a design where another one feeds everything. With nobody fed, it is said of who is not."""
    def two(self, *off, way="d:K.1"):
        diode = part("diode", "connector", [pin("A.1", "power", "passive", None, 60, 5), pin("K.1", "power", "passive", None, 60, 5)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=5)
        kit = Kit(b=battery(volts=(12, 12)), z=battery("z", volts=(12, 12)), d=diode, e="diode", l=board()).net("a", "power", "b:X.1", "d:A.1").net("c", "power", "z:X.1", "e:A.1")
        kit.net("o", "power", "l:J.1", "d:K.1", "e:K.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2")
        for n in kit.design["nets"]:
            n["pins"] = [p for p in n["pins"] if p not in off]
        kit.design["nets"] = [n for n in kit.design["nets"] if n["pins"]]
        return kit.wired(14)

    def test_the_other_one_hides_it(self):
        self.quiet(self.two())
        for off in (("e:K.1",), ("z:X.1", "e:A.1")):
            with self.subTest(off):
                kit = self.two(*off)
                self.assertEqual([(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"], [("needed_pin_free", "warning")])
                self.assertIn("«z» feeds nobody", kit.said("needed_pin_free"))

    def test_nobody_fed_is_said_of_who_is_not(self):
        self.assertNotIn("feeds nobody", self.two("d:K.1", "e:K.1").said("no_supply") + self.two("d:K.1", "e:K.1").said("needed_pin_free"))

    def test_a_regulator_too(self):
        kit = Kit(b=battery(volts=(12, 12)), r=regulator(), l=board()).net("v", "power", "b:X.1", "r:I.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2").wired(14)
        self.assertIn("«r» feeds nobody", kit.said("needed_pin_free", "warning"))


class NobodyTalks(Quiet):
    """A servo that takes its supply and whose signal gets to nobody that could command it."""
    def test_a_servo_by_pwm(self):
        self.quiet(right.servos_by_pwm())
        kit = right.servos_by_pwm()
        next(n for n in kit.design["nets"] if n["id"] == "a")["pins"].remove("s:J.3")
        kit.design["wires"] = [w for w in kit.design["wires"] if w["net"] != "a"]
        found, = [f for f in kit.findings if f["level"] == "error"]
        self.assertEqual(found["code"], "needed_pin_free")
        self.assertIn("Nobody tells «s» what to do", found["text"]["en"])

    def test_the_first_of_a_chain(self):
        """All of them talk to each other, and none to the board."""
        for data in (True, False):
            kit = Kit(b=battery(volts=(5, 5)), o="openrb-150", s="xl330-m288-t", s2="xl330-m288-t").set("o", max_a=0.3).set("s", servo_id=1).set("s2", servo_id=2)
            kit.net("v", "power", "b:X.1", "o:J4.2").net("g", "ground", "b:X.2", "o:J4.1").net("a", "power", "o:J8.2", "s:TTL-A.2").net("ag", "ground", "o:J8.1", "s:TTL-A.1")
            kit.net("c", "power", "s:TTL-B.2", "s2:TTL-A.2").net("cg", "ground", "s:TTL-B.1", "s2:TTL-A.1").net("cd", "servo", "s:TTL-B.3", "s2:TTL-A.3")
            if data:
                kit.net("ad", "servo", "o:J8.3", "s:TTL-A.3")
            with self.subTest(data=data):
                self.assertEqual("Nobody tells «s» and «s2» what to do" in kit.said("needed_pin_free", "error"), not data)

    def test_with_nothing_in_the_design_that_could_it_is_said_and_no_more(self):
        kit = right.library_two_servos_in_a_chain()
        self.assertEqual(kit.codes("error") | kit.codes("warning"), set())
        self.assertIn("Nothing in the design tells «s1» and «s2» what to do", kit.said("not_checkable"))


class OffForGood(Quiet):
    """What has its enable, or its reset, on the ground does not work."""
    def one(self, name, kind, by=None):
        if kind == "regulator":
            r = regulator()
            r = part("r", "regulator", [*r["pins"], {**pin("K.1", "control", "in", None, 40), "name": name}], ("ground", "I.2", "O.2"), volts=(6, 36), amps=3, efficiency=figure(0.9))
        else:
            r = board("r", {**pin("K.1", "control", "in", None, 5.5), "name": name}, kind=kind, volts=(5, 30), amps=1)
        kit = Kit(b=battery(), r=r)
        if kind == "regulator":
            kit.put("l", board("l", volts=(4, 6), amps=0.1)).net("o", "power", "r:O.1", "l:J.1").net("v", "power", "b:X.1", "r:I.1")
            ground = ["b:X.2", "r:I.2", "r:O.2", "l:J.2"]
        else:
            kit.net("v", "power", "b:X.1", "r:J.1")
            ground = ["b:X.2", "r:J.2"]
        if by:
            kit.put("s", two_ways("s", by, "control", 60, 1)).net("k", "control", "r:K.1", "s:A.1")
        return kit.net("g", "ground", *ground, "s:B.1" if by else "r:K.1").wired(16)

    def test_the_enable_of_a_regulator(self):
        for name in ("EN", "ENABLE", "SHDN", "EN (enable)", "ON/OFF"):
            with self.subTest(name):
                kit = self.one(name, "regulator")
                self.assertIn("so it stays off and what hangs from it gets nothing", kit.said("no_supply", "warning"))
                self.assertLessEqual({"r", "r:K.1"}, kit.lit("no_supply"))
        self.quiet(self.one("PG", "regulator"))

    def test_of_the_others_only_what_is_off_with_0_v_whoever_makes_it(self):
        for name, told in (("nSLEEP", True), ("STBY", True), ("RESET", True), ("RUN", True), ("EN", False), ("~ENABLE", False), ("OE", False), ("DIR", False)):
            with self.subTest(name):
                self.assertEqual("no_supply" in self.one(name, "foc_driver").codes("warning"), told)

    def test_by_a_contact_it_is_how_one_turns_it_off(self):
        kit = self.one("EN", "regulator", by="switch")
        self.assertEqual(kit.codes("warning") | kit.codes("error"), set())
        self.assertIn("What is off while a contact that takes its enable", kit.said("not_checkable"))
        self.assertEqual(self.one("EN", "regulator", by="connector").codes("warning"), {"no_supply"})       # past a plug, it is on the ground

    def test_the_ground_of_another_supply_is_not_its_own(self):
        """On a ground that nothing joins to that of the regulator, what voltage its enable gets is not known: it is not said that it stays off."""
        kit = self.one("EN", "regulator").put("c", "cell").put("m", "l")
        for n in kit.design["nets"]:
            n["pins"] = [p for p in n["pins"] if p != "r:K.1"]
        kit.net("u", "power", "c:X.1", "m:J.1").net("h", "ground", "c:X.2", "m:J.2", "r:K.1")
        self.assertNotIn("so it stays off", kit.said("no_supply"))

    def test_what_depends_on_who_makes_it_is_not_known(self):
        """`EN` on the ground turns some drivers on and others off: it is said of each one that has it so, by its name."""
        for name, by, told in (("EN", None, True), ("ENABLE", None, True), ("SHDN", None, True), ("EN", "connector", True), ("~ENABLE", None, False), ("nEN", None, False), ("EN#", None, False), ("nSLEEP", None, False), ("DIR", None, False)):
            with self.subTest(name, by=by):
                self.assertEqual("Whether «r» works with its enable on the ground is not known" in self.one(name, "foc_driver", by=by).said("not_checkable"), told)
        self.assertNotIn("its enable on the ground is not known", self.one("EN", "regulator").said("not_checkable"))     # of a regulator it is


class Coils(Quiet):
    """The coil of a relay gives back a voltage when it is switched off."""
    def one(self, *diode, names=("COIL+", "COIL-")):
        coil = part("relay", "switch", [{**pin("C.1", "control", "passive"), "name": names[0]}, {**pin("C.2", "control", "passive"), "name": names[1]}, pin("A.1", "power", "passive", None, 60, 40),
                                        pin("B.1", "power", "passive", None, 60, 40)], ("power", "A.1", "B.1"), volts=(None, 60), amps=40)
        kit = Kit(b=battery(volts=(12, 12)), o=board("od", pin("D.1", "control", "open_drain", None, 30), volts=(4.5, 30), amps=0.1), r=coil, l=board(amps=20))
        if diode:
            kit.put("d", part("d", "connector", [pin("A.1", "power", "passive", None, 60, 5), pin("K.1", "power", "passive", None, 60, 5)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=5))
        plus, minus = diode or ((), ())
        kit.net("v", "power", "b:X.1", "o:J.1", "r:C.1", "r:A.1", *plus).net("w", "power", "r:B.1", "l:J.1").net("c", "control", "o:D.1", "r:C.2", *minus)
        return kit.net("g", "ground", "b:X.2", "o:J.2", "l:J.2").wired(10)

    def test_with_a_diode_across_it_and_without_it(self):
        said = "No diode is drawn across the coil of «r»"
        self.assertIn(said, self.one().said("not_checkable"))
        self.assertNotIn(said, self.one(["d:K.1"], ["d:A.1"]).said("not_checkable"))
        self.assertIn(said, self.one(["d:K.1", "d:A.1"], []).said("not_checkable"))     # its two ends on one side
        self.assertIn(said, self.one(names=("A1", "A2")).said("not_checkable"))
        self.assertNotIn(said, self.one(names=("IN+", "IN-")).said("not_checkable"))     # a solid state one has no coil


class ThinMinus(Quiet):
    """All that a battery gives goes back by the wires of its minus, and what a part takes, by those of its ground."""
    def one(self, *minus, amps=20, plus=10):
        """A battery and a board of 20 A: a wire of each one of these gauges in the minus."""
        kit = Kit(b=battery(), l=board(amps=amps)).fed("l").wire("v", "b:X.1", "l:J.1", plus)
        for awg in minus:
            kit.wire("g", "b:X.2", "l:J.2", awg)
        return kit

    def test_one_wire(self):
        self.quiet(self.one(10))
        kit = self.one(22)
        self.assertIn("The wire «w1» may carry 20.0 A and, with 22 AWG, it is taken to stand 7 A in the open", kit.said("too_much_current", "error"))
        self.assertEqual(kit.lit("too_much_current"), {"w1"})       # once, though it is that of the battery and that of the board
        self.assertIn("a cautious table, that of NASA, gives it", self.one(14).said("too_much_current", "warning"))
        self.assertIn("2 wires may carry more", self.one(22, plus=22).said("too_much_current", "error"))

    def test_several_between_them_all(self):
        """How much goes by each one is not known, but if they do not take it all together, one of them carries more than it takes."""
        self.quiet(self.one(16, 16))
        kit = self.one(22, 22)
        self.assertIn("The 20.0 A of «b» go back by 2 wires, «w1» and «w2», that take 14 A between them all in the open", kit.said("too_much_current", "error"))
        self.assertIn("Los 20,0 A de «b» vuelven por 2 hilos, «w1» y «w2», que entre todos aguantan 14 A al aire", kit.said("too_much_current", "error", "es"))
        self.assertEqual(kit.lit("too_much_current"), {"b", "w1", "w2"})

    def test_what_is_not_known_is_not_said(self):
        self.quiet(self.one(None, 22))                              # of one of them, not how much it takes
        kit = Kit(b=battery(), l=board(amps=20), m="board").fed("l", "m").wire("v", "b:X.1", "l:J.1", 10).wire("v", "b:X.1", "m:J.1", 10).wire("g", "b:X.2", "l:J.2", 8).wire("g", "l:J.2", "m:J.2", 22)
        self.assertIn("«w3» may carry 20.0 A", kit.said("too_much_current", "error"))     # that of `m` alone, and not that of the battery, that takes the 40 of the two
        self.assertNotIn("«w2» may carry", kit.said("too_much_current", "error"))

    def test_with_the_minus_of_its_plug_loose(self):
        """It is told to join that one, and not to put a thicker wire where it goes back now."""
        for alone, one_inside in ((False, True), (True, True), (False, False), (True, False)):
            with self.subTest(alone_on_a_line=alone, one_inside=one_inside):
                l = board("l", pin("S.1", "ground", "passive", 0), amps=20, links=[("ground", "J.2", "S.1")] if one_inside else ())
                for k in l["connectors"]:
                    k["family"] = {"J": "XT30", "S": "JST-PH"}[k["id"]]
                kit = Kit(b=battery(), l=l).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:S.1")
                if alone:
                    kit.net("h", "ground", "l:J.2")
                kit.wire("v", "b:X.1", "l:J.1", 10).wire("g", "b:X.2", "l:S.1", 26)
                self.assertIn("all that it takes comes back by l:S.1", kit.said("needed_pin_free", "error"))
                self.assertIn("Join l:J.2 to the ground", kit.said("needed_pin_free", "error"))
                self.assertNotIn("«w1» may carry", kit.said("too_much_current"))

    def test_what_feeds_others_is_not_asked(self):
        """What gets out of a regulator comes back by its ground, and goes on to the battery: which of its wires each thing goes by is not known."""
        kit = Kit(b=battery(), r=regulator(amps=10, efficiency=figure(0.9)), l=board(amps=9, volts=(4, 6))).net("v", "power", "b:X.1", "r:I.1").net("o", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "l:J.2")
        kit.wire("v", "b:X.1", "r:I.1", 16).wire("o", "r:O.1", "l:J.1", 14).wire("g", "b:X.2", "r:I.2", 16).wire("g", "r:O.2", "l:J.2", 14)
        self.quiet(kit)

    def test_two_batteries_on_one_line(self):
        """How much each one gives with the two there is not known: what the board takes is looked at, and what each one would give alone, for it is told to leave one."""
        kit = Kit(b=battery(), c="cell", l=board(amps=20)).net("v", "power", "b:X.1", "c:X.1", "l:J.1").net("g", "ground", "b:X.2", "c:X.2", "l:J.2")
        kit.wire("v", "b:X.1", "l:J.1", 10).wire("v", "c:X.1", "l:J.1", 10).wire("g", "b:X.2", "l:J.2", 22).wire("g", "c:X.2", "l:J.2", 14)
        self.assertNotIn("«b» go back", kit.said("too_much_current"))
        self.assertIn("If «b» is the one that is left: The wire «w2» may carry 20.0 A", kit.said("too_much_current"))
        self.assertNotIn("«w2» may carry", kit.said("too_much_current").replace("If «b» is the one that is left: The wire «w2» may carry", ""))


class NoFuse(Quiet):
    """A battery that feeds something with nothing on the way that cuts a short circuit."""
    def one(self, *way, cuts=None, amps=30, loads=1):
        """A battery, what there is on the way one after another, and what hangs from there."""
        kit, last, line = Kit(b=battery(cuts=cuts, amps=amps)), "b:X.1", 0
        for i, kind in enumerate(way):
            kit.put(f"w{i}", two_ways(f"w{i}", kind, amps=30)).net(f"v{i}", "power", last, f"w{i}:A.1")
            last, line = f"w{i}:B.1", line + 1
        for i in range(loads):
            kit.put(f"l{i}", board(f"l{i}"))
        return kit.net("w", "power", last, *(f"l{i}:J.1" for i in range(loads))).net("g", "ground", "b:X.2", *(f"l{i}:J.2" for i in range(loads))).wired(10)

    def told(self, kit):
        return [f for f in kit.of("too_much_current") if "no fuse on the way" in f["text"]["en"]]

    def test_with_a_fuse_and_without_it(self):
        for way, told in (((), 1), (("switch",), 1), (("connector", "switch"), 1), (("fuse",), 0), (("switch", "fuse"), 0), (("fuse", "connector"), 0)):
            with self.subTest(way):
                found = self.told(self.one(*way))
                self.assertEqual(len(found), told)
                self.assertTrue(all(f["level"] == "warning" and "«b» feeds «l0»" in f["text"]["en"] for f in found))
        self.assertEqual(len(self.told(self.one(loads=4))), 1)      # one for each battery, whatever hangs from it

    def test_what_hangs_before_the_fuse(self):
        kit = self.one("fuse")
        kit.put("x", "l0")
        kit.design["nets"][0]["pins"].append("x:J.1")
        kit.design["nets"][2]["pins"].append("x:J.2")
        self.assertIn("«b» feeds «x» with no fuse on the way", kit.said("too_much_current", "warning"))

    def test_what_cuts_by_itself(self):
        """Its part says it (`cuts_itself`), or it is not known. Of one that gives little, that nobody says it is not a warning."""
        for cuts, amps, told in ((True, 30, 0), (False, 30, 1), (None, 30, 1), (True, 3, 0), (False, 3, 1), (None, 3, 0), (None, None, 1)):
            with self.subTest(cuts, amps=amps):
                kit = self.one(cuts=cuts, amps=amps)
                found = self.told(kit)
                self.assertEqual(len(found), told)
                self.assertEqual("With no fuse: «b»" in kit.said("not_checkable"), (cuts, amps) == (None, 3))
                if found:
                    self.assertEqual("its part does not say whether it cuts by itself" in found[0]["text"]["en"], cuts is None)
                    self.assertEqual("nothing cuts a short circuit" in found[0]["text"]["en"], cuts is False)

    def test_no_word_of_its_sentences_says_that_it_cuts(self):
        """The only one with which a short circuit is not a fire is the one whose part says so in its field: a sentence is for who reads it."""
        for says in ("One lithium cell, with its own protection against shorts.", "Unprotected 6S pack, 10 Ah: a short circuit can start a fire. Protect its wires with a fuse.", "It has no protection against short circuits.",
                     "Protected against dust.", "With a BMS that balances its cells."):
            with self.subTest(says):
                kit = self.one()
                kit.parts["cell"]["conditions"] = [{"text": text(says)}]
                self.assertEqual(len(self.told(kit)), 1)
                kit.parts["cell"]["electrical"].update(cuts_itself=True, cuts_itself_from={"origin": "source", "source": "sheet"})
                kit.__dict__.pop("findings")
                self.assertEqual(self.told(kit), [])

    def test_a_small_one_in_series_with_a_big_one(self):
        """What is asked, and not told, is only of those that give little: of the big one, its wires may burn."""
        for amps, told in (((30, 3), True), ((3, 30), True), ((3, 3), False)):
            with self.subTest(amps):
                kit = self.one(amps=amps[0])
                kit.put("c", battery("other", cuts=None, amps=amps[1])).net("m", "power", "b:X.2", "c:X.1")
                g = next(n for n in kit.design["nets"] if n["id"] == "g")
                g["pins"] = ["c:X.2", *g["pins"][1:]]
                self.assertEqual((bool(self.told(kit)), "With no fuse: «b» and «c»" in kit.said("not_checkable")), (told, not told))

    def test_two_in_series_are_said_once(self):
        kit = self.one()
        kit.put("c", "cell").net("m", "power", "b:X.2", "c:X.1")
        g = next(n for n in kit.design["nets"] if n["id"] == "g")
        g["pins"] = ["c:X.2", *g["pins"][1:]]
        kit.parts["l0"]["electrical"]["supply_max_v"] = figure(60)
        self.assertEqual(["«b» and «c» feed «l0»" in f["text"]["en"] for f in self.told(kit)], [True])


class PullUps(Quiet):
    """What the resistors of each part do to a bus: they go to the level its pin says or, if it says none, to its supply."""
    def bus(self, *ohms, fed=5, host=1800, says="", level=None, takes=3.6, more=()):
        """A computer of 3.3 V that has its own, or not, fed at 5 V, and sensors with these ones, fed at `fed`."""
        asks = {"default_address": 0, "addresses": [], "pullup_ohm": host}
        kit = Kit(b=battery(volts=(5, 5)), q=battery("other", (fed, fed)), h=board("host", *({**p, "max_v": takes} for p in I2C), *more, volts=(3, 5.5), amps=0.5, i2c=asks))
        kit.net("v", "power", "b:X.1", "h:J.1").net("g", "ground", "b:X.2", "q:X.2", "h:J.2")
        for i, ohm in enumerate(ohms):
            pins = [{**p, "level_v": level, "max_v": 5.5} for p in I2C]
            kit.put(f"s{i}", board(f"sensor{i}", *pins, kind="imu", volts=(3, 5.5), amps=0.05, i2c={"default_address": 0x40 + i, "addresses": [0x40 + i], "pullup_ohm": ohm}, **({"conditions": [{"text": text(says)}]} if says else {})))
        who = [f"s{i}" for i in range(len(ohms))]
        kit.net("w", "power", "q:X.1", *(f"{x}:J.1" for x in who))
        next(n for n in kit.design["nets"] if n["id"] == "g")["pins"] += [f"{x}:J.2" for x in who]
        return kit.net("sda", "i2c", "h:J.3", *(f"{x}:J.3" for x in who)).net("scl", "i2c", "h:J.4", *(f"{x}:J.4" for x in who)).wired()

    def test_those_of_a_sensor_at_5_v_on_a_computer_of_3v3(self):
        """Of 10 kΩ, against those of 1.8 of the computer, they leave the line at (3.3 / 1.8 + 5 / 10) / (1 / 1.8 + 1 / 10) = 3.56 V."""
        for host, volts in ((1800, "3.56"), (None, "5")):
            for says, level in (("SDA and SCL have 10 kΩ up to J.1.", "error"), ("", "warning"), ("Up to J.1 it is 5 mm thick.", "warning")):
                with self.subTest(host=host, says=says):
                    if host:
                        self.quiet(self.bus(10000, host=host, says=says))      # it is under 3.6 V
                    found, = self.bus(10000, host=host, says=says, takes=3.3).of("level_too_high")
                    self.assertEqual(found["level"], level)
                    self.assertIn(f"at {volts} V", found["text"]["en"])
                    self.assertEqual("its part does not say it" in found["text"]["en"], level == "warning")
                    self.assertLessEqual({"h:J.3", "h:J.4", "s0:J.3", "s0:J.4"}, {a["id"] for a in found["at"]})

    def test_from_a_battery_they_go_to_all_that_it_gives_when_full(self):
        """A cell gives from 3 to 4.2 V: a sensor fed by it leaves the line at 4.2, and not at 3."""
        kit = self.bus(10000, host=None, says="10 kΩ up to J.1")
        kit.parts["other"]["electrical"].update(supply_min_v=figure(3), supply_max_v=figure(4.2))
        next(p for p in kit.parts["other"]["pins"] if p["id"] == "X.1")["level_v"] = 3.7
        self.assertIn("at 4.2 V", kit.said("level_too_high", "error"))

    def test_it_is_the_same_with_5_v_written_and_with_3v3(self):
        for volts in (None, 3.3, 5):
            kit = self.bus(10000, host=None, says="10 kΩ up to J.1")
            for n in kit.design["nets"]:
                n["voltage_v"] = volts if n["function"] == "i2c" else n["voltage_v"]
            with self.subTest(volts):
                self.assertIn("level_too_high", kit.codes("error"))

    def test_with_the_supply_it_should_have_or_with_a_level_of_its_own_nothing_is_said(self):
        for kit in (self.bus(10000, fed=3.3), self.bus(10000, level=3.3), self.bus(None), self.bus(10000, 10000, 4700, fed=3.3)):
            self.quiet(kit)

    def test_those_of_the_first_i2c_of_a_computer_are_not_of_its_other_pins(self):
        """A Raspberry Pi has 1.8 kΩ on GPIO2 and GPIO3, and on no other one."""
        kit = self.bus(None, fed=3.3, more=[{**pin(f"K.{i}", "gpio", "bidir", 3.3, 3.6), "alternates": [f"I2C3 {use}"]} for i, use in ((1, "SDA"), (2, "SCL"))])
        self.quiet(kit)
        kit = self.bus(None, fed=3.3, more=[{**pin(f"K.{i}", "gpio", "bidir", 3.3, 3.6), "alternates": [f"I2C3 {use}"]} for i, use in ((1, "SDA"), (2, "SCL"))])
        for n in kit.design["nets"]:
            n["pins"] = [{"h:J.3": "h:K.1", "h:J.4": "h:K.2"}.get(p, p) for p in n["pins"]]
        kit.design["wires"] = []
        self.assertIn("i2c_no_pullup", kit.codes("error"))

    def test_too_many_of_them(self):
        """At 3.3 V, 3 mA is 0.97 kΩ: 1.8 with three of 10 is 1.17, and with one of 2.2 more, 0.76."""
        self.quiet(self.bus(10000, 10000, 10000, fed=3.3))
        kit = self.bus(10000, 10000, 10000, 2200, fed=3.3)
        found, = kit.of("i2c_no_pullup")
        self.assertEqual(found["level"], "warning")
        for words in ("are of 0.76 kΩ", "«h», 1.8 kΩ", "at least 0.97 kΩ"):
            self.assertIn(words, found["text"]["en"])
        self.assertLessEqual({"sda", "scl", "h", "s3"}, {a["id"] for a in found["at"]})


class DiodesTurnedRound(Quiet):
    def one(self, turned, minus=False, second=False, others=False):
        """A battery, a diode in its plus or in its minus, and a load."""
        kit = Kit(b=battery(), d=right.diode(), l=board())
        a, k = ("d:K.1", "d:A.1") if turned != minus else ("d:A.1", "d:K.1")       # in the minus, the current gets in from the side of the load
        plus, ground = (["b:X.1", "l:J.1"], None) if minus else (["b:X.1", a], ["b:X.2", "l:J.2"])
        if minus:
            kit.net("v", "power", *plus).net("g", "ground", "b:X.2", a).net("h", "ground", k, "l:J.2")
        else:
            kit.net("v", "power", *plus).net("w", "power", k, "l:J.1").net("g", "ground", *ground)
        if second:                                                  # another battery, with its own diode, right
            kit.put("z", "cell").put("e", "diode").net("u", "power", "z:X.1", "e:A.1")
            next(n for n in kit.design["nets"] if n["id"] == "w")["pins"].append("e:K.1")
            next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].append("z:X.2")
        if others:                                                  # and something that the battery feeds before the diode
            kit.put("m", "board")
            next(n for n in kit.design["nets"] if n["id"] == "v")["pins"].append("m:J.1")
            next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].append("m:J.2")
        return kit.wired(12)

    def test_two_diodes_in_one_package(self):
        """Their cathodes are one pin: with the battery on it nothing gets to what hangs from the anodes, and there are not two wires to swap."""
        twin = part("twin", "connector", [pin(p, "power", "passive", None, 60, 10) for p in ("A.1", "B.1", "K.1")], ("power", "A.1", "K.1", "one_way"), ("power", "B.1", "K.1", "one_way"), volts=(None, 60), amps=10)
        for turned in (False, True):
            kit = Kit(b=battery(), d=twin, l=board(), m="board").net("g", "ground", "b:X.2", "l:J.2", "m:J.2")
            if turned:
                kit.net("v", "power", "b:X.1", "d:K.1").net("w", "power", "d:A.1", "l:J.1").net("u", "power", "d:B.1", "m:J.1").wired(12)
                self.assertNotIn("wap its two wires", kit.said("no_supply"))
                self.assertLessEqual({"l:J.1", "m:J.1"}, kit.lit("no_supply", "error"))
            else:
                self.quiet(kit.net("v", "power", "b:X.1", "d:A.1", "d:B.1").net("w", "power", "d:K.1", "l:J.1", "m:J.1").wired(12))

    def test_right_nothing_is_said(self):
        for minus in (False, True):
            with self.subTest(minus=minus):
                self.quiet(self.one(False, minus=minus))

    def test_the_other_way_round_it_is_said_and_nothing_else_is(self):
        for more in ({}, {"minus": True}, {"second": True}, {"others": True}):
            with self.subTest(more):
                kit = self.one(True, **more)
                found, = [f for f in kit.findings if f["level"] != "info"]
                self.assertEqual((found["code"], found["level"]), ("no_supply", "error"))
                self.assertIn("The diode of «d» is the other way round", found["text"]["en"])
                self.assertLessEqual({"d", "d:A.1", "d:K.1"}, {a["id"] for a in found["at"]})

    def test_what_is_wrong_besides_is_said_too_and_after(self):
        kit = self.one(True)
        kit.parts["board"]["electrical"]["supply_max_v"] = figure(12)
        said = [f["text"]["en"] for f in kit.findings if f["level"] == "error"]
        self.assertEqual([t.startswith("With that put right:") for t in said], [False, True])
        self.assertIn("takes up to 12 V", said[1])

    def test_one_that_is_there_on_purpose(self):
        """Across the coil of a relay, and from a charger to the battery that something else hangs from."""
        self.quiet(right.relay_with_its_flyback_diode())
        kit = Kit(b=battery(), c=regulator(level=24, volts=(30, 60)), p=battery("psu", (48, 48)), d=right.diode(), l=board(), m="board")
        kit.net("p", "power", "p:X.1", "c:I.1").net("o", "power", "c:O.1", "d:A.1", "m:J.1").net("v", "power", "d:K.1", "b:X.1", "l:J.1").net("g", "ground", "p:X.2", "c:I.2", "c:O.2", "b:X.2", "l:J.2", "m:J.2").wired(12)
        self.assertFalse(any("the other way round" in f["text"]["en"] for f in kit.findings))


class Joined(Quiet):
    def test_a_pin_alone_on_its_line_is_joined_to_nothing(self):
        encoder = board("e", pin("J.3", "gpio", "out", 3.3, needed=True), kind="encoder")
        kit = Kit(b=battery(), e=encoder).fed("e").net("a", "gpio", "e:J.3").wired()
        self.assertEqual(kit.lit("needed_pin_free", "error"), {"e:J.3"})
        self.assertEqual(Kit(b=battery(), m=motor()).net("p", "phase", "m:PH.1").net("q", "phase", "m:PH.2").net("r", "phase", "m:PH.3").lit("needed_pin_free", "error"),
                         {"m:PH.1", "m:PH.2", "m:PH.3"})

    def test_a_ground_alone_on_another_line_of_ground(self):
        kit = Kit(b=battery(), l=board()).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2").net("g2", "ground", "l:J.2").wired()
        self.assertIn("l:J.2", kit.lit("needed_pin_free", "error"))

    def test_a_pin_tied_to_another_one_of_its_own_part_is_joined(self):
        """An enable that goes to the 3.3 V of its board."""
        m = board("m", pin("J.3", "power", "power_out", 3.3, None, 0.1), pin("J.4", "control", "in", 3.3, 3.6, needed=True))
        self.quiet(Kit(b=battery(), m=m).fed("m").net("en", "power", "m:J.3", "m:J.4").wired())

    def test_a_wire_that_does_not_get_to_its_contact(self):
        kit = Kit(b=battery(), l=board()).fed("l").wired()
        self.quiet(kit)
        kit = Kit(b=battery(), l=board()).fed("l").wired()
        kit.design["wires"][0]["path_mm"] = [[0, 0, 0], [1, 0, 0]]
        found, = kit.of("wire_off_its_contact", "warning")
        self.assertEqual(kit.lit("wire_off_its_contact"), {"w0"})
        self.assertIn("l:J.1", found["text"]["en"])
        kit = Kit(b=battery(), l=board()).fed("l").wired()
        kit.design["wires"][0]["path_mm"].reverse()                 # drawn from the other end, it gets there the same
        self.quiet(kit)


class NothingFeedsIt(Quiet):
    def servo(self, *more, minus=None):
        """An OpenRB-150 with a servo on one of its ports, whose supply pins give or take, and what it is fed by."""
        kit = Kit(o="openrb-150", s="xl330-m288-t", b=battery(volts=(5, 5))).set("o", max_a=0.3).set("s", servo_id=1)
        kit.net("vs", "power", "o:J8.2", "s:TTL-A.2").net("gs", "ground", "o:J8.1", "s:TTL-A.1", *(["b:X.2"] if more else []), *([minus] if minus else [])).net("ds", "servo", "o:J8.3", "s:TTL-A.3")
        for i, way in enumerate(more):
            kit.net(f"v{i}", "power", "b:X.1", way)
        return kit.wired(18)

    def test_two_that_feed_each_other_are_not_fed(self):
        kit = self.servo()
        self.assertEqual(kit.codes("error"), {"no_supply"})
        self.assertLessEqual({"o", "s", "vs"}, kit.lit("no_supply"))
        for way, minus in (("o:J4.2", "o:J4.1"), ("o:J5.2", "o:J5.1"), ("o:J1.1", "o:J1.4"), ("o:J7.13", "o:J7.11"), ("o:J9.2", "o:J9.1")):    # by any of its ways in, and by another of its ports
            with self.subTest(way):
                self.quiet(self.servo(way, minus=minus))

    def test_nor_a_chain_nor_a_board_that_goes_on_by_a_diode(self):
        kit = Kit(o="openrb-150", s="xl330-m288-t", s2="xl330-m288-t").set("s", servo_id=1).set("s2", servo_id=2)
        kit.net("v", "power", "o:J8.2", "s:TTL-A.2").net("w", "power", "s:TTL-B.2", "s2:TTL-A.2").net("g", "ground", "o:J8.1", "s:TTL-A.1").net("h", "ground", "s:TTL-B.1", "s2:TTL-A.1").wired(18)
        self.assertEqual(kit.lit("no_supply", "error") & {"o", "s", "s2"}, {"o", "s", "s2"})
        both = [board(x, pin("V.1", "power", "bidir", 5, 5.5), links=[("power", "J.1", "V.1", "one_way")], volts=(4, 6)) for x in "ab"]
        for p in both:
            p["pins"][0]["needed"] = False
        kit = Kit(a=both[0], z=both[1]).net("v", "power", "a:V.1", "z:V.1").net("g", "ground", "a:J.2", "z:J.2").wired()
        self.assertEqual(kit.lit("no_supply", "error") & {"a", "z"}, {"a", "z"})

    def test_a_computer_that_is_off_feeds_nothing(self):
        """The 5 V of a Raspberry Pi give and take; and what it is asked for is said once, of the first one."""
        for part_, way, ground in (("raspberry-pi-5", "J8.2", "J8.6"), ("raspberry-pi-zero-2-w", "J8.2", "J8.6")):
            kit = Kit(pi=part_, l=board(volts=(4, 6))).net("v", "power", f"pi:{way}", "l:J.1").net("g", "ground", f"pi:{ground}", "l:J.2").wired()
            with self.subTest(part_):
                self.assertEqual(len([f for f in kit.findings if f["level"] == "error"]), 1)
                self.assertLessEqual(kit.codes("error"), {"no_supply", "needed_pin_free"})
                kit = Kit(b=battery(volts=(5, 5)), pi=part_, l=board(volts=(4, 6))).net("v", "power", f"pi:{way}", "l:J.1", "b:X.1").net("g", "ground", f"pi:{ground}", "l:J.2", "b:X.2").wired(12)
                self.quiet(kit)

    def two_inputs(self, *used):
        """A board that is fed by one of two pins, whichever, and gives 3.3 V to a sensor."""
        m = part("m", "mcu_board", [pin("U.1", "power", "power_in", 5), pin("J.1", "power", "power_in", 5), pin("J.2", "ground", "power_in", 0, needed=True),
                                    pin("O.1", "power", "power_out", 3.3, None, 0.5)], volts=(4.5, 5.5), amps=0.5)
        kit = Kit(b=battery(volts=(5, 5)), m=m, s=board("s", volts=(3, 3.6), amps=0.01))
        for i, p in enumerate(used):
            kit.net(f"v{i}", "power", "b:X.1", p)
        return kit.net("g", "ground", "b:X.2", "m:J.2", "s:J.2").net("three", "power", "m:O.1", "s:J.1").wired()

    def test_a_board_fed_by_its_usb_alone(self):
        """«OpenRB-150 can be powered with three sources», says its manual, and the USB is one of them."""
        kit = Kit(b=battery(volts=(5.1, 5.1)), pi="raspberry-pi-5", o="openrb-150").net("v", "power", "b:X.1", "pi:USBC.1").net("g", "ground", "b:X.2", "pi:USBC.4")
        kit.net("u", "power", "pi:USB1.1", "o:J1.1").net("ug", "ground", "pi:USB1.4", "o:J1.4").wired(20)
        self.assertEqual(kit.codes("error") | kit.codes("warning"), set())
        kit = Kit(pi="raspberry-pi-5", o="openrb-150").net("g", "ground", "pi:USB1.4", "o:J1.4").wired(20)
        self.assertIn("o", kit.lit("no_supply", "warning"))

    def test_a_board_with_two_ways_in_and_none_of_them_used(self):
        kit = self.two_inputs()
        self.assertEqual({(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"}, {("no_supply", "error")})
        self.assertEqual(kit.lit("no_supply"), {"m"})               # the first one, and not the sensor that is off because of it
        for one in ("m:U.1", "m:J.1"):
            self.quiet(self.two_inputs(one))


class OwnSwitch(Quiet):
    """A board that is turned on by a contact outside or by a small switch of its own, one beside the other."""
    def stop(self, **settings):
        power = board("power", pin("K.1", "control", "in"), pin("K.2", "control", "out", 3.3), own_switches=[{"id": "SW1", "pins": ["K.1", "K.2"]}])
        kit = Kit(b=battery(), p=power, s=two_ways("stop", "estop", "control", 125, 0.55)).set("p", **settings)
        return kit.fed("p").net("k1", "control", "p:K.2", "s:A.1").net("k2", "control", "s:B.1", "p:K.1").wired()

    def test_closed_the_stop_cuts_nothing(self):
        self.assertEqual(self.stop(SW1=True).codes("error"), {"own_switch_in_parallel"})
        self.assertLessEqual({"p", "s"}, self.stop(SW1=True).lit("own_switch_in_parallel"))

    def test_nobody_says_how_it_is(self):
        kit = self.stop()
        self.assertEqual({(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"}, {("own_switch_in_parallel", "warning")})
        self.assertIn("«SW1»", kit.said("own_switch_in_parallel"))

    def test_the_input_that_is_at_the_voltage_of_the_battery_is_not_told_to_be_joined_to_anything(self):
        """`SWP` of the mjpower-ss is at the voltage of the battery, and there is no figure for that. Through a stop to the other pin of the same board, it is what it is made for,
        and nothing is said; and if it gets to a pin of another part, it is said that it is not known, and nothing else."""
        kit = Kit(b=battery(volts=(24, 24)), p="mjpower-ss", s="schneider-xb5as8442").set("p", SW1=False).net("v", "power", "b:X.1", "p:P7.1").net("g", "ground", "b:X.2", "p:P7.2")
        kit.net("a", "control", "p:J2.4", "s:T11.1").net("z", "control", "p:J2.3", "s:T12.1").wired(14)
        self.assertEqual(kit.codes("error") | kit.codes("warning"), set())
        self.assertNotIn("p:J2.4", kit.lit("not_checkable"))
        for reads in (pin("K.1", "control", "in", 3.3, 3.6), pin("K.1", "control", "in"), pin("K.1", "gpio", "bidir", 3.3)):
            kit = Kit(b=battery(volts=(24, 24)), p="mjpower-ss", l=board("l", reads)).set("p", SW1=False).net("v", "power", "b:X.1", "p:P7.1", "l:J.1").net("g", "ground", "b:X.2", "p:P7.2", "l:J.2").net("a", "control", "p:J2.4", "l:K.1").wired(14)
            self.assertEqual(kit.codes("error") | kit.codes("warning"), set())
            self.assertTrue({"p:J2.4", "l:K.1"} & kit.lit("not_checkable"))

    def test_open_it_is_right_and_so_is_a_board_with_nothing_there(self):
        self.quiet(self.stop(SW1=False))
        kit = self.stop()
        kit.design["nets"], kit.design["wires"] = kit.design["nets"][:2], []
        self.assertEqual({(f["code"], *(a["id"] for a in f["at"])) for f in kit.wired().findings if f["level"] == "error"}, {("needed_pin_free", "s")})     # the stop is there, joined to nothing
        kit.design["components"] = [x for x in kit.design["components"] if x["id"] != "s"]
        del kit.findings
        self.quiet(kit)


class GoneRound(Quiet):
    """A contact with another way between its two ends cuts nothing."""
    def cut(self, kind, *more):
        """A battery, a fuse, this contact and a board; the contact has another way round it."""
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=30), c=two_ways("c", kind, amps=40), l=board(amps=20), **dict(more))
        return kit.net("v", "power", "b:X.1", "f:A.1").net("u", "power", "f:B.1", "c:A.1").net("w", "power", "c:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")

    def both_sides(self, kit, x, one="A.1", other="B.1"):
        for n in kit.design["nets"]:
            n["pins"] += [f"{x}:{way}" for way, net in ((one, "u"), (other, "w")) if n["id"] == net]
        return kit.wired(10)

    def test_each_kind_of_contact_and_each_kind_of_way(self):
        """Another contact, a plug, or a board that joins two of its pins."""
        ways = {"switch": two_ways("s", "switch", amps=40), "connector": two_ways("s", "connector", amps=40),
                "board": part("s", "distribution", [pin("A.1", "power", "passive", None, 60, 40), pin("B.1", "power", "passive", None, 60, 40)], ("power", "A.1", "B.1"), volts=(None, 60), amps=40)}
        for kind, level in (("estop", "error"), ("switch", "warning")):
            self.quiet(self.cut(kind).wired(10))
            for way, x in ways.items():
                with self.subTest(kind, way=way):
                    kit = self.both_sides(self.cut(kind, ("x", x)), "x")
                    found, = [f for f in kit.findings if f["code"] == "own_switch_in_parallel"]
                    self.assertEqual(found["level"], level)
                    self.assertIn("Opening «c» cuts nothing", found["text"]["en"])
                    self.assertIn("«x»", found["text"]["en"])
                    self.assertLessEqual({"c", "c:A.1", "c:B.1"}, kit.lit("own_switch_in_parallel"))

    def test_the_way_round_is_the_same_one_each_time(self):
        """Of two that are as short, the first by its name, and not the one that the seed of the hashes of that process puts before: what is lit up changed from one time to the next."""
        code = """if True:
            import json
            from pruebas.electronics.kit import *
            each = part("s", "switch", [pin(f"{x}.1", "power", "passive", None, 60, 40) for x in "ABC"], ("power", "A.1", "B.1", "C.1"), volts=(None, 60), amps=40)
            kit = Kit(b=battery(), s=each, t=each, l=board()).net("v", "power", "b:X.1", "s:A.1", "t:A.1").net("w", "power", "s:B.1", "t:B.1", "t:C.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
            print(json.dumps([[a["id"] for a in f["at"]] for f in kit.wired(10).findings if f["code"] == "own_switch_in_parallel"]))"""
        said = {subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[2], env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, check=True).stdout for seed in "01234"}
        self.assertEqual(len(said), 1, said)
        self.assertIn("t:B.1", said.pop())

    def test_past_two_contacts_one_after_the_other(self):
        kit = self.cut("estop", ("s", two_ways("s", "switch", amps=40)), ("t", "s"))
        next(n for n in kit.design["nets"] if n["id"] == "u")["pins"].append("s:A.1")
        next(n for n in kit.design["nets"] if n["id"] == "w")["pins"].append("t:B.1")
        self.assertIn("while «s» and «t» are closed", kit.net("x", "power", "s:B.1", "t:A.1").wired(10).said("own_switch_in_parallel", "error"))

    def test_a_diode_round_it(self):
        """From the side of the battery it feeds what the stop has to cut; from the other one, it only takes back what the motors give."""
        diode = part("d", "connector", [pin("A.1", "power", "passive", None, 60, 40), pin("K.1", "power", "passive", None, 60, 40)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=40)
        self.assertEqual(self.both_sides(self.cut("estop", ("d", diode)), "d", "A.1", "K.1").codes("error"), {"own_switch_in_parallel"})
        self.assertNotIn("own_switch_in_parallel", self.both_sides(self.cut("estop", ("d", diode)), "d", "K.1", "A.1").codes())

    def test_the_relay_that_a_stop_lets_go(self):
        """The stop opens its coil, and it is the relay that has to cut."""
        for level, stop in (("error", True), ("warning", False)):
            kit = right.relay().put("x", two_ways("x", "connector", amps=40))
            for n in kit.design["nets"]:
                n["pins"] += {"v": ["x:A.1"], "w": ["x:B.1"]}.get(n["id"], [])
            if stop:
                kit.put("e", two_ways("e", "estop", "control", amps=1)).net("k", "control", "e:B.1", "r:C.2")
                n = next(n for n in kit.design["nets"] if n["id"] == "c")
                n["pins"] = ["o:D.1", "e:A.1"]
            kit.design["wires"] = []
            self.assertIn("Opening «r» cuts nothing", kit.wired(10).said("own_switch_in_parallel", level))

    def test_the_two_ends_on_one_line_without_wires(self):
        """Its line keeps its name on both sides, and nobody has drawn its wires: it is not known, and it is said."""
        kit = Kit(b=battery(), e=two_ways("es", "estop", amps=40), l=board(amps=20)).net("v", "power", "b:X.1", "e:A.1", "e:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
        self.assertNotIn("own_switch_in_parallel", kit.codes())
        self.assertIn("on both sides, and it lacks the wires", kit.said("not_checkable"))

    def test_the_two_poles_of_one_stop_side_by_side(self):
        """They open at once: together they take twice the current, and they cut."""
        two = part("e2", "estop", [pin(f"{s}{k}.1", "power", "passive", None, 60, 40) for k in (1, 2) for s in "AB"], ("power", "A1.1", "B1.1"), ("power", "A2.1", "B2.1"), volts=(None, 60), amps=40)
        kit = Kit(b=battery(), e=two, l=board(amps=20)).net("v", "power", "b:X.1", "e:A1.1", "e:A2.1").net("w", "power", "e:B1.1", "e:B2.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(10)
        self.assertNotIn("own_switch_in_parallel", kit.codes())


class LeftOut(Quiet):
    """A fuse, a diode or a sensor of current that something goes round is as if it were not there: what was wrong with it is no longer looked at, and that has to be said."""
    def on_the_way(self, x, *more, one="A.1", other="B.1", cuts=None, plus=(), past=()):
        """A battery, a fuse, this and a board: with `plus`, on the line before it too, and `past`, on the one after it."""
        kit = Kit(b=battery(cuts=cuts), f=two_ways("f", "fuse", amps=30), x=x, l=board(amps=20), **dict(more))
        kit.net("v", "power", "b:X.1", "f:A.1").net("u", "power", "f:B.1", f"x:{one}", *plus).net("w", "power", f"x:{other}", "l:J.1", *past)
        return kit.net("g", "ground", "b:X.2", "l:J.2")

    def told(self, kit, tongue="en"):
        return [f["text"][tongue] for f in kit.of("own_switch_in_parallel", "warning")]

    def fused(self, *more, cuts=None, plus=(), past=()):
        return Kit(b=battery(cuts=cuts), f=two_ways("f", "fuse", amps=30), l=board(amps=20), **dict(more)).net("v", "power", "b:X.1", "f:A.1", *plus).net("w", "power", "f:B.1", "l:J.1", *past).net("g", "ground", "b:X.2", "l:J.2")

    def test_a_fuse_with_a_wire_beside_it(self):
        self.quiet(self.fused().wired(10))
        kit = self.fused(plus=["f:B.1"]).wired(10)
        said, = self.told(kit)
        self.assertIn("«f» protects nothing: a wire of «v» goes from one of its ends to the other, and «b» feeds «l» with no fuse on the way.", said)
        self.assertIn("Take that wire to one side of it alone.", said)
        self.assertIn("«f» no protege nada: un hilo de «v» va de uno de sus extremos al otro, y «b» alimenta a «l» sin ningún fusible en medio.", self.told(kit, "es")[0])
        self.assertLessEqual({"f", "f:A.1", "f:B.1", "l:J.1", "v"}, kit.lit("own_switch_in_parallel"))
        self.assertEqual(kit.codes(), {"own_switch_in_parallel", "pin_in_two_nets"})     # and not once more, as a battery with no fuse
        one = Kit(b=battery(cuts=None), f=two_ways("f", "fuse", amps=30), l=board(amps=20)).net("v", "power", "b:X.1", "f:A.1", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
        one.wire("v", "b:X.1", "f:A.1", 10).wire("v", "f:B.1", "l:J.1", 10).wire("v", "f:A.1", "l:J.1", 10).wire("g", "b:X.2", "l:J.2", 10)
        self.assertEqual(one.codes(), {"own_switch_in_parallel"})   # all of it on one line
        self.assertIn("«f» protects nothing", self.told(one)[0])

    def test_whatever_goes_round_it(self):
        for name, x, by in (("plug", two_ways("p", "connector", amps=40), "by way of «p»"), ("switch", two_ways("p", "switch", amps=40), "while «p» is closed"),
                            ("board", part("p", "distribution", [pin(f"{x}.1", "power", "passive", None, 60, 40) for x in "ABC"], ("power", "A.1", "B.1", "C.1"), volts=(None, 60), amps=40), "by way of «p»")):
            with self.subTest(name):
                said, = [x for x in self.told(self.fused(("p", x), plus=["p:A.1"], past=["p:B.1"]).wired(10)) if "protects nothing" in x]
                self.assertIn(by, said)

    def test_what_else_the_battery_feeds_with_no_fuse_is_not_lost(self):
        kit = self.fused(("m", "board"), plus=["f:B.1", "m:J.1"]).wired(10)
        kit.design["nets"][-1]["pins"].append("m:J.2")
        self.assertIn("«b» feeds «l» and «m» with no fuse", " ".join(self.told(kit)).replace("«m» and «l»", "«l» and «m»"))

    def test_one_that_cuts_by_itself(self):
        said, = self.told(self.fused(cuts=True, plus=["f:B.1"]).wired(10))
        self.assertIn("«f» protects nothing", said)
        self.assertNotIn("«b»", said)

    def test_two_fuses_side_by_side(self):
        """Each one cuts its own: neither goes round the other."""
        self.assertNotIn("own_switch_in_parallel", self.fused(("h", "f"), plus=["h:A.1"], past=["h:B.1"]).wired(10).codes())

    def test_one_that_chooses_does_not_join_its_two_sides(self):
        """To the fuse or past it, and never both at once. That one of the two has no fuse is said of the battery."""
        two = part("s", "switch", [pin(f"{x}.1", "power", "passive", None, 60, 40) for x in "ABC"], ("power", "C.1", "A.1"), ("power", "C.1", "B.1"), volts=(None, 60), amps=40)
        kit = Kit(b=battery(cuts=None), f=two_ways("f", "fuse", amps=30), s=two, l=board(amps=20)).net("v", "power", "b:X.1", "f:A.1", "s:B.1").net("w", "power", "f:B.1", "s:A.1")
        kit.net("u", "power", "s:C.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(10)
        self.assertNotIn("own_switch_in_parallel", kit.codes())
        self.assertIn("«b» feeds «l» with no fuse on the way", kit.said("too_much_current", "warning"))

    def test_a_diode(self):
        diode = part("d", "connector", [pin("A.1", "power", "passive", None, 60, 40), pin("K.1", "power", "passive", None, 60, 40)], ("power", "A.1", "K.1", "one_way"), volts=(None, 60), amps=40)
        self.assertEqual(self.told(self.on_the_way(diode, one="A.1", other="K.1").wired(10)), [])
        said, = self.told(self.on_the_way(diode, one="A.1", other="K.1", plus=["x:K.1"]).wired(10))
        self.assertIn("«x» stops nothing: a wire of «u» goes from one of its ends to the other. Take that wire to one side of it alone.", said)

    def test_a_sensor_of_current(self):
        """By a wire from one end to the other, nobody would do it on purpose. By way of other parts, how much goes by each one is not known, and it is said."""
        sensor = part("s", "distribution", [pin("A.1", "power", "passive", None, 60, 25), pin("B.1", "power", "passive", None, 60, 25)], ("power", "A.1", "B.1"), volts=(None, 60), amps=25)
        self.quiet(self.on_the_way(sensor).wired(10))
        said, = self.told(self.on_the_way(sensor, plus=["x:B.1"]).wired(10))
        self.assertIn("Only a part of the current goes through «x»: a wire of «u» goes from one of its ends to the other. Take that wire to one side of it alone.", said)
        three = part("p", "distribution", [pin(f"{x}.1", "power", "passive", None, 60, 40) for x in "ABC"], ("power", "A.1", "B.1", "C.1"), volts=(None, 60), amps=40)
        kit = self.on_the_way(sensor, ("p", three), plus=["p:A.1"], past=["p:B.1"]).wired(10)
        self.assertEqual(self.told(kit), [])
        self.assertIn("What part of the current goes through «x» has not been worked out", kit.said("not_checkable"))

    def test_a_link_that_is_said_twice(self):
        """It is one: with two between the same two pins, each one was taken for a way round the other, and the rules fell."""
        sensor = part("s", "distribution", [pin("A.1", "power", "passive", None, 60, 25), pin("B.1", "power", "passive", None, 60, 25)], ("power", "A.1", "B.1"), ("power", "A.1", "B.1"), volts=(None, 60), amps=25)
        self.assertEqual(self.told(self.on_the_way(sensor).wired(10)), [])

    def test_without_wires_it_is_not_known(self):
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=30), l=board(amps=20)).net("v", "power", "b:X.1", "f:A.1", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
        self.assertNotIn("own_switch_in_parallel", kit.codes())
        self.assertIn("on both sides, and it lacks the wires", kit.said("not_checkable"))


class ItsOwnGround(Quiet):
    """What takes its plus by a plug takes its minus by it too. With that one loose, all that it takes comes back by the wires of the signals."""
    def one(self, plus, family, minus, signals="JST-PH", loose=False):
        """A driver with its supply on a plug of this family and its signals on another one, each with its ground, and a small computer it talks to."""
        d = part("d", "foc_driver", [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("S.1", "can", "bidir", None, 5, role="canh"),
                                     pin("S.2", "can", "bidir", None, 5, role="canl"), pin("S.3", "ground", "passive", 0)], ("ground", "J.2", "S.3"), volts=(10, 51), amps=5)
        for k in d["connectors"]:
            k["family"] = {"J": family, "S": signals}[k["id"]]
        c = board("c", pin("S.1", "can", "bidir", None, 5, role="canh"), pin("S.2", "can", "bidir", None, 5, role="canl"), pin("S.3", "ground", "passive", 0), volts=(10, 51), amps=0.1)
        kit = Kit(b=battery(), d=d, c=c).net("v", "power", "b:X.1", "c:J.1", *(["d:J.1"] if plus else [])).net("h", "can", "d:S.1", "c:S.1").net("l", "can", "d:S.2", "c:S.2")
        return kit.net("g", "ground", "b:X.2", "c:J.2", *(["d:J.2"] if minus else []), *(["d:S.3"] if loose else [])).net("s", "ground", *([] if loose else ["d:S.3"]), "c:S.3")

    def test_the_minus_of_a_plug_whose_plus_is_joined(self):
        for family in ("XT30", "screw", "JST-PH", "usb-c"):
            with self.subTest(family):
                self.assertFalse(self.one(True, family, True).of("needed_pin_free"))
                kit = self.one(True, family, False)
                self.assertLessEqual({"d", "d:J.1", "d:J.2", "d:S.3"}, kit.lit("needed_pin_free", "error"))
                said = kit.said("needed_pin_free", "error")
                self.assertIn("comes back by d:S.3", said)
                self.assertIn("Join d:J.2 to the ground", said)

    def test_on_the_same_line_as_the_others_it_is_told_as_well(self):
        """All the grounds are one line in most designs, and who draws it leaves the pin out of it."""
        self.assertIn("d:J.2", self.one(True, "XT30", False, loose=True).lit("needed_pin_free", "error"))

    def test_the_wire_it_comes_back_by_is_named(self):
        self.assertIn("«w5», of 26 AWG", self.one(True, "XT30", False, loose=True).wired(26).said("needed_pin_free", "error"))

    def test_the_loose_pins_of_a_board_are_as_good_one_as_another(self):
        """A small computer that takes its supply by a pin of one side and its ground by one of the other."""
        nano = part("n", "mcu_board", [pin("A.1", "gpio", "bidir", 5, 5.5), pin("A.2", "ground", "passive", 0), pin("B.1", "power", "power_in"), pin("B.2", "ground", "passive", 0), pin("U.1", "power", "power_in", 5, 5.5),
                                       pin("U.2", "ground", "passive", 0)], volts=(7, 12), amps=0.1)
        for k in nano["connectors"]:
            k["family"] = {"A": "header-2.54", "B": "header-2.54", "U": "micro-usb"}[k["id"]]
        for ground, right_ in (("A.2", True), ("B.2", True), ("U.2", False)):
            with self.subTest(ground):
                kit = Kit(b=battery(volts=(9, 9)), n=nano).net("v", "power", "b:X.1", "n:B.1").net("g", "ground", "b:X.2", f"n:{ground}")
                self.assertEqual(kit.codes("error"), set() if right_ else {"needed_pin_free"})

    def test_a_part_that_only_hands_its_supply_on(self):
        """A board of servos: by its terminals it takes the plus of all of them, and its ground is joined by the pin of the signals alone."""
        hub = part("h", "distribution", [pin("T.1", "power", "passive", None, 12, 10), pin("T.2", "ground", "passive", 0), pin("S.1", "ground", "passive", 0), pin("O.1", "power", "passive", None, 12, 5), pin("O.2", "ground", "passive", 0)],
                   ("power", "T.1", "O.1"), ("ground", "T.2", "S.1", "O.2"), volts=(None, 12), amps=10)
        for k in hub["connectors"]:
            k["family"] = {"T": "screw", "S": "header-2.54", "O": "header-2.54"}[k["id"]]
        for more in ((), ("h:T.2",)):
            kit = Kit(b=battery(volts=(6, 6)), h=hub, l=board(volts=(5, 7), amps=3)).net("v", "power", "b:X.1", "h:T.1").net("o", "power", "h:O.1", "l:J.1").net("g", "ground", "b:X.2", "h:S.1", "h:O.2", "l:J.2", *more)
            self.assertEqual(kit.codes("error"), set() if more else {"needed_pin_free"})

    def test_a_lead_with_its_minus_cut(self):
        """The driver has its minus joined to a lead, and the lead to nothing: it is the same."""
        for more in ((), ("x:A.2",)):
            x = part("x", "connector", [pin(p, "power" if p[-1] == "1" else "ground", "passive", None if p[-1] == "1" else 0, 60, 30) for p in ("A.1", "A.2", "B.1", "B.2")], ("power", "A.1", "B.1"), ("ground", "A.2", "B.2"), volts=(None, 60), amps=30)
            kit = self.one(False, "XT30", False, loose=True).put("x", x).net("w", "power", "x:B.1", "d:J.1").net("m", "ground", "x:B.2", "d:J.2")
            for n in kit.design["nets"]:
                n["pins"] += {"v": ["x:A.1"], "g": [*more]}.get(n["id"], [])
            self.assertEqual("needed_pin_free" in kit.codes("error"), not more)


class FedByData(Quiet):
    def test_a_supply_pin_on_a_line_of_data_or_on_a_phase(self):
        """As who puts two wires of a plug in each other's place does: the plus is on the data, that nobody else feeds."""
        for function, way, type_, role in (("uart", "J.3", "out", "tx"), ("i2c", "J.3", "open_drain", "sda"), ("can", "J.3", "bidir", "canh"), ("servo", "J.3", "bidir", None), ("phase", "J.3", "out", None)):
            talker = board("a", pin(way, function, type_, 5, 5.5, 0.04, role=role), volts=(4, 6), kind="foc_driver" if function == "phase" else "mcu_board")
            kit = Kit(b=battery(volts=(5, 5)), a=talker, z=board("z", pin(way, function, "in" if type_ == "out" else type_, None, 5.5, role=None if function == "servo" else role), volts=(4, 6), amps=0.001))
            kit.net("v", "power", "b:X.1", "a:J.1", "z:J.3").net("g", "ground", "b:X.2", "a:J.2", "z:J.2").net("d", function, "a:J.3", "z:J.1")
            with self.subTest(function):
                self.assertIn("z:J.1", kit.lit("supply_on_another_line", "error"), [f["text"]["en"] for f in kit.findings])


class MadeForEachOther(Quiet):
    """What does not say its figures and is looked at all the same: it is with those of its kind."""
    def can(self, *more, volts=None):
        blind = [{**p, "max_v": None, "level_v": None} for p in CAN]
        kit = Kit(b=battery(), **{f"n{i}": board(f"p{i}", *blind, links=CAN_LINKS, kind="foc_driver", termination="fixed") for i in (0, 1)}).fed("n0", "n1").set("n0", can_id=1).set("n1", can_id=2)
        for net, way in (("h", 1), ("l", 2)):
            kit.net(net, "can", f"n0:C2.{way}", f"n1:C1.{way}", volts=volts)
        for x, function, type_, level in more:
            kit.put("x", board("x", pin("K.1", function, type_, level, 60))).put("q", two_ways("q", "switch", function, 60, 1))
            kit.design["nets"][0]["pins"].append("x:J.1")
            kit.design["nets"][1]["pins"].append("x:J.2")
            kit.net("k", function, "x:K.1", "q:A.1")
            next(n for n in kit.design["nets"] if n["id"] == "h")["pins"].append("q:B.1")
        return kit

    def test_can_with_can(self):
        for kit in (self.can(), self.can(volts=3.5)):
            self.assertEqual({a["id"] for f in kit.findings for a in f["at"]} - {"h", "l"}, set())

    def test_anything_else_on_that_line_opens_it_again(self):
        """By a contact too; and what the design says that there is there."""
        for kit in (self.can(("x", "gpio", "out", 24)), self.can(("x", "gpio", "out", None)), self.can(("x", "control", "in", None)), self.can(volts=12)):
            pins = {a["id"] for f in kit.findings for a in f["at"] if f["code"] in ("not_checkable", "level_too_high", "bus_lines_crossed")}
            self.assertLessEqual({"n0:C2.1", "n1:C1.1"}, pins, [f["text"]["en"] for f in kit.findings])

    def stop(self, *more, kind="foc_driver"):
        """A board with two pins for a stop, that do not say their figures."""
        kit = Kit(b=battery(), d=board("d", pin("K.1", "control", "out", None), pin("K.2", "control", "in", None), kind=kind), s=two_ways("s", "estop", "control", 60, 1)).fed("d")
        kit.net("u", "control", "d:K.1", "s:A.1").net("w", "control", "d:K.2", "s:B.1", *(p for _, p in more))
        for part_, p in more:
            kit.put("m", part_)
            kit.design["nets"][0]["pins"].append("m:J.1")
            kit.design["nets"][1]["pins"].append("m:J.2")
        return kit

    def test_the_stop_of_a_board_between_two_pins_of_it(self):
        for kind in ("foc_driver", "distribution"):
            self.assertEqual({a["id"] for f in self.stop(kind=kind).findings for a in f["at"] if a["kind"] == "pin"}, set())
        for other in (pin("K.1", "gpio", "in", 3.3, 3.6), pin("K.1", "control", "in", None), pin("K.1", "gpio", "out", 5, 5.5)):
            kit = self.stop((board("m", other), "m:K.1"))
            self.assertTrue({"d:K.1", "d:K.2"} & {a["id"] for f in kit.of("not_checkable") for a in f["at"]}, other)

    def test_what_a_pin_neither_gives_nor_takes_is_said_once(self):
        e = board("e", pin("K.1", "gpio", "out", None), kind="encoder", amps=0.01)
        kit = Kit(b=battery(), e=e, l=board("l", pin("K.1", "gpio", "in", 3.3, 3.6)), m="e").fed("e", "l", "m").net("a", "gpio", "e:K.1", "l:K.1", "m:K.1")
        said = [f["text"]["en"] for f in kit.of("not_checkable") if "pins" in f["text"]["en"] or "Outputs" in f["text"]["en"]]
        self.assertEqual(len(said), 1)
        self.assertIn("neither what voltage they give nor what they take: 2, of «e» and «m»", said[0])


class OneFaultOnce(Quiet):
    """What comes of a fault is not another one, with an advice of its own."""
    def serious(self, kit):
        return [f for f in kit.findings if f["level"] != "info"]

    def test_two_wires_of_a_serial_port(self):
        kit = Kit(b=battery(volts=(5, 5)), a=board("a", *UART, volts=(3, 6)), z="a").fed("a", "z").net("t", "uart", "a:J.3", "z:J.3").net("r", "uart", "a:J.4", "z:J.4")
        found, = self.serious(kit)
        self.assertEqual(found["code"], "output_against_output")
        self.assertIn("they only listen, because of the same", found["text"]["en"])

    def test_a_bus_crossed_at_one_part_has_no_terminations_missing(self):
        """And one that is missing besides is said."""
        for ends in (("fixed", "none", "fixed"), ("fixed", "none", "none")):
            kit = Kit(b=battery())
            for i, end in enumerate(ends):
                kit.put(f"n{i}", board(f"p{i}", *CAN, links=CAN_LINKS, kind="foc_driver", termination=end), can_id=i)
            kit.fed("n0", "n1", "n2")
            for net, way, other in (("h", 1, 2), ("l", 2, 1)):
                kit.net(net, "can", f"n0:C2.{way}", f"n1:C1.{way}", f"n1:C2.{way}", f"n2:C1.{other}")
            with self.subTest(ends):
                first, *rest = self.serious(kit)
                self.assertEqual(first["code"], "bus_lines_crossed")
                self.assertIn("Change its two wires over at «n2»", first["text"]["en"])
                self.assertEqual([f["code"] for f in rest], ["can_termination"] * (ends[2] == "none"))

    def test_a_wire_on_the_pin_beside(self):
        """It is told where it had to go, and the pin that it leaves without any is not another fault."""
        kit = Kit(b=battery(), l=board("l", pin("J.3", "gpio", "in", None, 60))).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(14)
        next(w for w in kit.design["wires"] if w["net"] == "v")["to"] = "l:J.3"
        found = [f for f in self.serious(kit) if f["code"] in ("wire_off_its_net", "net_not_wired")]
        self.assertEqual([f["code"] for f in found], ["wire_off_its_net"])
        self.assertIn("Take that end to l:J.1, which no wire gets to", found[0]["text"]["en"])

    def test_what_a_line_says_when_two_fight_for_it(self):
        kit = Kit(b=battery("a", (18, 25.2)), z=battery("b", (12, 16.8)), l=board()).net("v", "power", "b:X.1", "z:X.1", "l:J.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2")
        kit.design["nets"][0]["voltage_v"] = 40
        self.assertEqual({f["code"] for f in self.serious(kit)}, {"supplies_in_parallel"})


class APoleLoose(Quiet):
    def test_the_minus_of_one_of_two_batteries_in_series(self):
        """By a lead of two ways: its plus is joined, and nothing comes back to it."""
        for loose in (False, True):
            lead = part("s", "connector", [pin(p, "power", "passive", None, 60, 30) for p in ("A.1", "A.2", "B.1", "B.2", "C.1", "C.2")], ("power", "A.1", "C.1"), ("power", "A.2", "B.1"), ("power", "B.2", "C.2"), volts=(None, 60), amps=30)
            kit = Kit(b=battery("one", (9, 12.6), 30, 11.1), z="one", s=lead, l=board("l", volts=(16, 30), amps=5))
            kit.net("v", "power", "s:C.1", "l:J.1").net("a", "power", "b:X.1", "s:A.1").net("m", "power", "b:X.2", "s:A.2").net("n", "power", "s:B.1", "z:X.1").net("g", "ground", "s:C.2", "l:J.2")
            kit.net("o", "ground", *([] if loose else ["z:X.2"]), "s:B.2")
            with self.subTest(loose=loose):
                self.assertEqual("«z» has its plus joined and its minus loose, X.2" in kit.said("needed_pin_free", "error").replace("z:X.2", "X.2"), loose)
                if not loose:
                    self.assertEqual(kit.codes("error"), set())


class LeftLoose(Quiet):
    """What is there and does nothing: a contact with an end in the air, a bus with one of its two lines."""
    def cut(self, *ends, plug=False, way=("p:K.2", "p:K.1")):
        """A stop in the input that turns a board on, with only these ends of its contact joined."""
        kit = Kit(b=battery(), p=board("power", pin("K.1", "control", "in", 3.3, 5), pin("K.2", "control", "out", 3.3)), s=two_ways("stop", "estop", "control", 125, 0.55)).fed("p")
        for end, pin_ in zip("AB", way):
            if end in ends:
                if plug:
                    kit.put(f"c{end}", two_ways("plug", "connector", "control")).net(f"m{end}", "control", f"c{end}:B.1", f"s:{end}.1")
                kit.net(f"k{end}", "control", pin_, f"c{end}:A.1" if plug else f"s:{end}.1")
        return kit

    def test_a_stop_with_one_wire_or_none(self):
        self.quiet(self.cut("A", "B").wired())
        self.quiet(self.cut("A", "B", plug=True).wired())
        for ends in ("A", "B", ""):
            with self.subTest(ends):
                self.assertEqual(self.cut(*ends).wired().codes("error"), {"needed_pin_free"})
                self.assertIn("s", self.cut(*ends).wired().lit("needed_pin_free"))

    def test_a_stop_whose_wire_ends_at_a_plug(self):
        kit = self.cut("A", "B", plug=True)
        kit.design["nets"] = [n for n in kit.design["nets"] if n["id"] != "kB"]
        self.assertIn("s:B.1", kit.wired().lit("needed_pin_free", "error"))

    def test_the_wires_of_the_stop_of_the_library(self):
        whole = Kit(b="tattu-funfly-6s-1300", p="mjpower-ss", e="schneider-xb5as8442", d="moteus-c1").set("p", SW1=False).set("d", can_id=1, max_power_w=100)
        whole.net("v", "power", "b:XT60.1", "p:P7.1").net("g", "ground", "b:XT60.2", "p:P7.2").net("w", "power", "p:P1.1", "d:J1.1").net("gw", "ground", "p:P1.2", "d:J1.2")
        self.assertIn("e:T12.1", whole.net("sg", "control", "p:J2.3", "e:T11.1").wired(14).lit("needed_pin_free", "error"))

    def test_the_second_pole_of_a_switch_may_be_free(self):
        poles = part("two", "switch", [pin(f"{q}.{n}", "power", "passive", None, 60, 10) for q in "AB" for n in (1, 2)], ("power", "A.1", "B.1"), ("power", "A.2", "B.2"), volts=(None, 60), amps=10)
        kit = Kit(b=battery(), s=poles, l=board()).net("v", "power", "b:X.1", "s:A.1").net("w", "power", "s:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired()
        self.quiet(kit)

    def test_half_a_bus(self):
        for pins, links, lines in ((I2C, (), ("i2c", "J.3", "J.4")), (CAN, CAN_LINKS, ("can", "C1.1", "C1.2")), ((pin("J.3", "usb", "bidir", 3.3, 3.6, role="dp"), pin("J.4", "usb", "bidir", 3.3, 3.6, role="dm")), (), ("usb", "J.3", "J.4"))):
            function, *two = lines
            more = {"i2c": {"default_address": 0x40, "addresses": [0x40, 0x41], "pullup_ohm": 4700}} if function == "i2c" else {"termination": "fixed"} if function == "can" else {}
            for left in ((0, 1), (0,), (1,)):
                with self.subTest(function, left=left):
                    kit = Kit(b=battery(volts=(5, 5)), a=board("a", *pins, links=links, kind="imu", volts=(3, 6), **more), z=board("z", *pins, links=links, kind="imu", volts=(3, 6), **more))
                    kit.set("a", **{"can_id": 1} if function == "can" else {"i2c_address": 0x41} if function == "i2c" else {}).set("z", **{"can_id": 2} if function == "can" else {}).fed("a", "z")
                    for i in left:
                        kit.net(f"s{i}", function, f"a:{two[i]}", f"z:{two[i]}")
                    self.assertEqual(kit.wired().codes("error"), set() if len(left) == 2 else {"needed_pin_free"})
                    if len(left) == 1:
                        self.assertLessEqual({f"a:{two[1 - left[0]]}", f"z:{two[1 - left[0]]}"}, kit.lit("needed_pin_free"))

    def test_an_spi_without_its_clock(self):
        kit = Buses().spi("cs1")
        kit.design["nets"] = [n for n in kit.design["nets"] if n["id"] != "spi30"]
        kit.design["wires"] = []
        self.assertEqual(kit.wired().lit("needed_pin_free", "error") & {"h", "s1"}, {"h", "s1"})

    def test_pins_of_a_bus_that_do_not_say_which_line_they_are(self):
        """H and L crossed, the identifiers alike, no termination: without `role` nothing of it can be looked at, and that is said."""
        dumb = [{**p, "role": None} for p in CAN]
        kit = Kit(b=battery(), a=board("a", *dumb, links=CAN_LINKS), z=board("z", *dumb, links=CAN_LINKS)).fed("a", "z")
        kit.net("h", "can", "a:C1.1", "z:C1.2").net("l", "can", "a:C1.2", "z:C1.1").wired()
        self.assertIn("Pins of a bus that do not say which of its lines they are", kit.said("not_checkable"))
        self.assertLessEqual({"a:C1.1", "z:C1.2"}, kit.lit("not_checkable"))


class OutOfPlace(Quiet):
    """What is neither a supply nor a ground on one of them."""
    def test_a_motor_between_the_plus_and_the_ground(self):
        for lines in ((("v", "PH.1"), ("g", "PH.2"), ("g", "PH.3")), (("v", "PH.1"),), (("g", "PH.1"), ("g", "PH.2"))):
            kit = Kit(b=battery(volts=(24, 24)), l=board(), m="bldc-60").fed("l")
            for net, way in lines:
                next(n for n in kit.design["nets"] if n["id"] == net)["pins"].append(f"m:{way}")
            with self.subTest(lines):
                self.assertLessEqual({"m", *(f"m:{way}" for _, way in lines)}, kit.wired(12).lit("short_circuit", "error"))
                self.assertEqual("windings" in kit.said("short_circuit"), len(lines) == 3)

    def test_a_motor_of_two_wires_goes_on_a_supply(self):
        two = part("dc", "motor", [pin(f"PH.{i}", "phase", "passive", max_a=3, needed=True) for i in (1, 2)], amps=3)
        self.assertNotIn("short_circuit", Kit(b=battery(volts=(12, 12)), m=two).net("v", "power", "b:X.1", "m:PH.1").net("g", "ground", "b:X.2", "m:PH.2").wired(12).codes())

    def test_a_line_of_a_bus_on_a_ground_or_on_a_supply(self):
        for part_, way, power, ground, volts in (("raspberry-pi-5", "J8.3", "J8.2", "J8.6", 5), ("xl330-m288-t", "TTL-A.3", "TTL-A.2", "TTL-A.1", 5), ("moteus-c1", "CAN1.1", "J1.1", "J1.2", 24)):
            for net in "vg":
                kit = Kit(b=battery(volts=(volts, volts)), x=part_).set("x", max_a=1).net("v", "power", "b:X.1", f"x:{power}").net("g", "ground", "b:X.2", f"x:{ground}")
                next(n for n in kit.design["nets"] if n["id"] == net)["pins"].append(f"x:{way}")
                with self.subTest(part_, net=net):
                    self.assertTrue(any(f"x:{way}" in kit.wired(14).lit(code, "error") for code in ("short_circuit", "level_too_high")), kit.findings)

    def test_a_button_that_takes_one_to_the_ground_is_right(self):
        kit = Kit(b=battery(volts=(5, 5)), x="raspberry-pi-5", s=two_ways("button", "switch", "gpio", 30, 1)).set("x", max_a=1)
        kit.net("v", "power", "b:X.1", "x:J8.2").net("g", "ground", "b:X.2", "x:J8.6", "s:B.1").net("k", "gpio", "x:J8.5", "s:A.1").wired(18)
        self.quiet(kit)


class OnlyWhatIs(unittest.TestCase):
    """What was found by changing the program on purpose, and that no test had noticed."""
    def test_a_board_with_a_diode_inside_on_its_own_ground(self):
        one = part("one", "mcu_board", [pin("J.1", "power", "power_in"), pin("J.2", "ground", "power_in", 0), pin("N.1", "power", "passive")], ("power", "J.1", "N.1", "one_way"), volts=(4, 6), amps=1)
        kit = Kit(b=battery(volts=(5, 5)), l=one, k=board("k")).fed("k")
        kit.design["nets"][1]["pins"] += ["l:J.1", "l:J.2"]
        self.assertIn("l:J.1", kit.wired().lit("short_circuit", "error"))

    def test_a_switch_of_its_own_with_nothing_beside_it(self):
        power = board("power", pin("K.1", "control", "in", 3.3, 5), pin("K.2", "control", "out", 3.3), own_switches=[{"id": "SW1", "pins": ["K.1", "K.2"]}])
        kit = Kit(b=battery(), p=power).fed("p").net("k", "control", "p:K.1").net("z", "control", "p:K.2")
        self.assertNotIn("own_switch_in_parallel", kit.wired().codes())

    def test_the_speed_of_a_board_that_also_has_a_serial_port(self):
        """Of which of the two is its `baud`, nobody says."""
        both, alone = board("both", *CAN, *({**p, "id": f"S.{k}"} for k, p in enumerate(UART, 1)), links=CAN_LINKS, kind="imu", termination="fixed"), board("alone", *CAN, links=CAN_LINKS, kind="imu", termination="fixed")
        for talks in (True, False):
            kit = Kit(b=battery(), x=both, y=alone, z=board("z", *UART)).set("x", can_id=1, baud=115200).set("y", can_id=2, baud=1000000).fed("x", "y", "z")
            kit.net("h", "can", "x:C1.1", "y:C1.1").net("l", "can", "x:C1.2", "y:C1.2")
            if talks:
                kit.net("s", "uart", "x:S.1", "z:J.4").net("t", "uart", "x:S.2", "z:J.3")
            with self.subTest(talks):
                self.assertEqual("baud_differs" in kit.wired().codes(), not talks)

    def test_a_way_in_that_takes_less_than_the_rest_of_its_board(self):
        """The least of the two figures: that of its pin, or that of the whole part."""
        for by_pin, by_part, told in ((12, 50, True), (50, 12, True), (50, 50, False)):
            one = part("one", "mcu_board", [pin("J.1", "power", "power_in", max_v=by_pin), pin("J.2", "ground", "power_in", 0)], volts=(4, by_part), amps=1)
            with self.subTest(by_pin=by_pin, by_part=by_part):
                self.assertEqual("supply_out_of_range" in Kit(b=battery(), l=one).fed("l").wired().codes("error"), told)

    def test_what_a_signal_pin_feeds_and_does_not_say_its_least_or_its_most(self):
        for volts, told in (((None, 3), True), ((4, None), True), ((None, None), False), ((3, 3.6), False)):
            kit = Kit(b=battery(volts=(5, 5)), h=board("h", pin("K.1", "gpio", "out", 3.3, 5.5, 0.02)), s=board("s", kind="imu", volts=volts, amps=0.005)).fed("h").net("k", "gpio", "h:K.1", "s:J.1")
            kit.design["nets"][1]["pins"].append("s:J.2")
            with self.subTest(volts=volts):
                self.assertEqual("and it needs" in kit.wired().said("supply_on_another_line"), told)

    def test_a_way_in_that_is_needed_is_said_once(self):
        kit = Kit(b=battery(), l=board(), k=board("k")).fed("k")
        kit.design["nets"][1]["pins"].append("l:J.2")
        self.assertEqual(kit.wired().codes("error") | kit.codes("warning"), {"needed_pin_free"})

    def test_two_drivers_on_one_motor_are_said_once(self):
        kit = Kit(b=battery(), d=driver(amps=None), e="drv", m=motor()).set("d", max_a=5).set("e", max_a=5).fed("d", "e")     # what each one gives is not known, and it is the least of it
        for n in (1, 2, 3):
            kit.net(f"a{n}", "phase", f"d:X{n}.1", f"e:X{n}.1", f"m:PH.{n}")
        self.assertEqual(kit.wired(14).codes("error", "warning", "info"), {"output_against_output"})

    def test_two_grounds_of_one_connector_that_are_not_said_to_be_joined(self):
        """Over which of the two is what gets to it, nobody knows: it is looked at over the one of all, whichever comes first."""
        two = part("two", "imu", [pin("J.1", "power", "power_in"), pin("J.2", "ground", "passive", 0), pin("J.3", "ground", "passive", 0)], volts=(4, 6), amps=0.1)
        for high, low in ((2, 3), (3, 2)):
            kit = Kit(b=battery("one", (5, 5)), z=battery("two5", (5, 5)), l=two, k=board("k", volts=(4, 11))).net("v", "power", "b:X.1", "l:J.1", "k:J.1").net("m", "power", "b:X.2", "z:X.1", f"l:J.{high}")
            with self.subTest(high=high):
                self.assertIn("l:J.1", kit.net("g", "ground", "z:X.2", f"l:J.{low}", "k:J.2").wired().lit("supply_out_of_range", "error"))


class TheSameWhateverTheOrder(unittest.TestCase):
    def test_the_example(self):
        """Its things in another order, and each wire drawn from the other end: not a word changes. With some things broken, for there to be what to say."""
        design = copy.deepcopy(examples.design("foc_biped"))
        parts = {c["part"]: library.parts()[c["part"]] for c in design["components"]}
        nets = {n["id"]: n for n in design["nets"]}
        nets["gnd"]["pins"] = nets["gnd"]["pins"][:-3]
        nets["motors_l_b"]["pins"].append("regulator:J2.1")
        for c in design["components"][:6]:
            c["settings"].update(can_id=1, baud=1000)
        before = rules.check(design, parts)
        self.assertGreater(len({f["code"] for f in before["findings"]}), 5)
        for seed in range(5):
            r = random.Random(seed)
            for k in ("components", "nets", "wires"):
                r.shuffle(design[k])
            for n in design["nets"]:
                r.shuffle(n["pins"])
            for w in design["wires"]:
                if r.random() < 0.5:
                    w["from"], w["to"], w["path_mm"] = w["to"], w["from"], w["path_mm"][::-1]
            self.assertEqual(rules.check(design, parts)["findings"], before["findings"])

    def test_inside_a_part(self):
        """That of its pins, of its links and of what these join says nothing, but for the first pin of a diode. A bus on a board of two grounds, of
        which only one is joined, came with a warning or without it."""
        two = [pin("J0.1", "servo", "bidir"), pin("J1.1", "ground", "power_out"), pin("J2.1", "ground", "power_out"), pin("J3.1", "power", "power_in"), pin("K.1", "power", "power_out", 5)]
        said = set()
        for seed in range(12):
            r = random.Random(seed)
            board_ = part("two", "can_transceiver", [*two], ("servo", "J2.1", "J0.1"), ("power", "J3.1", "K.1", "one_way"), own_switches=[{"id": x, "pins": ["J0.1", "J2.1"]} for x in "BA"])
            for things in (board_["pins"], board_["links"], board_["own_switches"], *(k["pins"] for k in (*board_["links"], *board_["own_switches"]) if not k.get("one_way"))):
                r.shuffle(things)
            kit = Kit(c1=board_, c5="two", c7="two").net("n0", "servo", "c1:J0.1", "c7:J0.1", "c7:J1.1").net("n2", "ground", "c5:J2.1", "c7:J1.1").net("v", "power", "c1:K.1", "c5:J3.1")
            said.add(repr(sorted((f["code"], f["level"], f["text"]["en"], str(f["at"])) for f in kit.findings)))
        self.assertEqual(len(said), 1)

    def test_two_that_could_feed_the_same_line(self):
        """Two boards whose 5 V go both ways, and nothing else that gives: which of the two does is not a matter of the order of the file."""
        both = board("both", pin("K.1", "power", "bidir", 5, 5.5), volts=(4, 6))
        said = set()
        for turned in (False, True):
            kit = Kit(p=both, z="both", l=board("l", volts=(8, 12))).net("v", "power", "p:K.1", "z:K.1", "l:J.1").net("g", "ground", "p:J.2", "z:J.2", "l:J.2")
            if turned:
                kit.design["components"].reverse()
                for n in kit.design["nets"]:
                    n["pins"].reverse()
            said.add(frozenset((f["code"], f["text"]["en"], frozenset(a["id"] for a in f["at"])) for f in kit.findings))
        self.assertEqual(len(said), 1)


if __name__ == "__main__":
    unittest.main()
