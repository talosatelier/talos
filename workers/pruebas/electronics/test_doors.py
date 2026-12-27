"""The doors of the fourth review of the rules, made without looking at them (26-12-2026): each one a small design that kept silent about a danger, or whose advice broke what was
right. Beside each wrong one, the right one that is like it, which is told nothing."""
import copy
import itertools
import re
import unittest

from talos_trabajadores.electronics import library, reading, rules
from talos_trabajadores.electronics.circuit import Circuit

from .kit import Kit, battery, board, driver, figure, motor, part, pin, regulator, two_ways


def supply(ident="mains", level: float | None = 24, amps: float | None = 6, kind="regulator", **more):
    """What gives a voltage and takes it from outside the design: a supply that is plugged in, a charger."""
    return part(ident, kind, [pin("O.1", "power", "power_out", level, None, amps), pin("O.2", "ground", "passive", 0)], amps=amps, **more)


class Told(unittest.TestCase):
    def quiet(self, kit):
        self.assertEqual([(f["level"], f["code"], f["text"]["en"]) for f in kit.findings if f["level"] != "info"], [])


class TurnedBesideAnother(Told):
    """A battery the other way round on a line that something else feeds too: the two are in a ring, the plus of each one on the minus of the other, and there is no voltage to compare."""
    def beside(self, other, turned=True, fuse=True, load=True):
        kit = Kit(b=battery(volts=(20, 24)), o=other, **({"f": two_ways("fuse", "fuse")} if fuse else {}), **({"l": board(volts=(3, 30))} if load else {}))
        plus, minus = ("b:X.2", "b:X.1") if turned else ("b:X.1", "b:X.2")
        if fuse:
            kit.net("bat", "power", plus, "f:A.1")
        return kit.net("v", "power", "f:B.1" if fuse else plus, "o:O.1", *(["l:J.1"] if load else [])).net("g", "ground", minus, "o:O.2", *(["l:J.2"] if load else [])).wired(12)

    def test_it_is_a_short_circuit_and_it_is_said_which_one_is_turned(self):
        for name, other in (("a supply", supply()), ("a charger", supply("ch", kind="charger")), ("another battery", {**battery("other", volts=(20, 24)), "pins": supply()["pins"], "connectors": supply()["connectors"], "banks": supply()["banks"]})):
            for fuse in (True, False):
                for load in (True, False):
                    with self.subTest(name, fuse=fuse, load=load):
                        kit = self.beside(other, fuse=fuse, load=load)
                        said = kit.said("short_circuit", "error")
                        self.assertIn("Swap the two wires of «b»", said)
                        self.assertLessEqual({"b:X.1", "b:X.2"}, kit.lit("short_circuit", "error"))
                        self.assertEqual(len(kit.of("short_circuit", "error")), 1)

    def test_on_the_line_of_a_regulator(self):
        """The battery of the servos on the 5 V that the regulator of the computer gives."""
        for turned in (True, False):
            kit = Kit(b=battery(), r=regulator(level=6), s=battery("cells", volts=(5, 6)), l=board(volts=(3, 7))).net("v", "power", "b:X.1", "r:I.1")
            plus, minus = ("s:X.2", "s:X.1") if turned else ("s:X.1", "s:X.2")
            kit.net("five", "power", "r:O.1", plus, "l:J.1").net("g", "ground", "b:X.2", "r:I.2", minus, "l:J.2").wired(12)
            self.assertEqual("Swap the two wires of «s»" in kit.said("short_circuit", "error"), turned)

    def test_the_rest_is_looked_at_as_if_it_were_right(self):
        """What is wrong besides goes on being said: here, a board that takes less than what there is."""
        kit = self.beside(supply())
        kit.put("m", board("small", volts=(3, 12)))
        for n in kit.design["nets"]:
            n["pins"] += {"v": ["m:J.1"], "g": ["m:J.2"]}.get(n["id"], [])
        self.assertIn("m", {p.split(":")[0] for p in kit.lit("supply_out_of_range", "error")})
        self.assertIn("With that put right", kit.said("supply_out_of_range", "error"))

    def test_the_right_one_is_not_said_to_be_turned(self):
        kit = self.beside(supply(), turned=False)
        self.assertEqual(kit.codes("error"), {"supplies_in_parallel"})
        self.assertNotIn("Swap", kit.said("supplies_in_parallel"))

    def test_one_under_the_ground_is_no_ring(self):
        """Two batteries for +24 and -24 V, and a supply of -24 V: its plus is on the ground."""
        both = board("amp", pin("N.1", "power", "power_in", -24), volts=(3, 30))
        kit = Kit(b=battery(), c=battery(), l=both).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "c:X.1", "l:J.2").net("n", "power", "c:X.2", "l:N.1", volts=-24).wired(12)
        self.quiet(kit)


def diode(ident="diode", amps=30):
    return part(ident, "connector", [pin("A.1", "power", "passive", None, 50, amps), pin("K.1", "power", "passive", None, 50, amps)], ("power", "A.1", "K.1", "one_way"), volts=(None, 50), amps=amps)


def bare(ident="cell", amps=100, **more):
    """A battery that does not say whether it cuts by itself."""
    return battery(ident, amps=amps, cuts=None, **more)


class NoFuse(Told):
    """A diode lets the current of a short circuit through as a wire does: it is no end of the way, and it does not take the place of a fuse."""
    WORDS = "with no fuse on the way"

    def test_past_a_diode(self):
        for fused in (True, False):
            kit = Kit(b=bare(), d=diode(), l=board()).net("w", "power", "d:K.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
            if fused:
                kit.put("f", two_ways("fuse", "fuse")).net("v", "power", "b:X.1", "f:A.1").net("u", "power", "f:B.1", "d:A.1")
            else:
                kit.net("v", "power", "b:X.1", "d:A.1")
            kit.wired(12)
            self.assertEqual(self.WORDS in kit.said("too_much_current", "warning"), not fused)
            self.assertEqual("l:J.1" in kit.lit("too_much_current", "warning"), not fused)

    def test_two_batteries_by_a_double_diode(self):
        twin = part("twin", "connector", [pin(p, "power", "passive", None, 60, 10) for p in ("A.1", "B.1", "K.1")], ("power", "A.1", "K.1", "one_way"), ("power", "B.1", "K.1", "one_way"), volts=(None, 60), amps=10)
        kit = Kit(b=bare(), c="cell", d=twin, l=board()).net("v", "power", "b:X.1", "d:A.1").net("u", "power", "c:X.1", "d:B.1").net("w", "power", "d:K.1", "l:J.1").net("g", "ground", "b:X.2", "c:X.2", "l:J.2").wired(12)
        self.assertEqual(len([f for f in kit.of("too_much_current", "warning") if self.WORDS in f["text"]["en"]]), 2)

    def beside(self, *ends):
        """A diode beside the only fuse, from one of its ends to the other."""
        kit = Kit(b=bare(), f=two_ways("fuse", "fuse"), l=board(), d=diode())
        return kit.net("v", "power", "b:X.1", "f:A.1", f"d:{ends[0]}").net("w", "power", "f:B.1", "l:J.1", f"d:{ends[1]}").net("g", "ground", "b:X.2", "l:J.2").wired(12)

    def test_a_diode_round_a_fuse_takes_the_current_on_when_it_blows(self):
        kit = self.beside("A.1", "K.1")
        said = kit.said("own_switch_in_parallel", "warning")
        self.assertIn("«f» protects nothing", said)
        self.assertIn("by way of «d»", said)
        self.assertNotIn("«d» stops nothing", said)                 # the way round that one is the fuse: to take it out would leave none
        self.assertIn("l:J.1", kit.lit("own_switch_in_parallel", "warning"))

    def test_and_the_other_way_round_it_does_not(self):
        """It only takes back what the motors give, with the fuse blown: the fuse goes on protecting."""
        self.quiet(self.beside("K.1", "A.1"))


class PastItsProtection(Told):
    """The `VRP` of the Pololu 4091 is what gets in by its `VIN`: what hangs from there goes on with the contactor open."""
    REG = "pololu-4091-d36v50f5"

    def kit(self, before, after, motors, by_vout=0.5, by_vrp=2):
        """A battery, its fuse and a contactor; the regulator on the line `before`, and the motors `after`."""
        kit = Kit(b=battery(volts=(20, 25)), f=two_ways("fuse", "fuse", amps=30), k=two_ways("k", "estop", amps=30), r=self.REG, l=board("logic", volts=(4.5, 5.5), amps=by_vout), m=board("motors", kind="foc_driver", volts=(8, 30), amps=by_vrp))
        kit.net("bat", "power", "b:X.1", "f:A.1").net("fused", "power", "f:B.1", "k:A.1", *(["r:J1.4"] if before else [])).net("cut", "power", "k:B.1", *([] if before else ["r:J1.4"]), *(["m:J.1"] if "cut" in motors else []), *(["r:J1.5"] if motors == "cut and vrp" else []))
        if motors == "vrp":
            kit.net("vrp", "power", "r:J1.5", "m:J.1")
        return kit.net("five", "power", "r:J1.1", "l:J.1").net("g", "ground", "b:X.2", "r:J1.3", "r:J1.2", "l:J.2", "m:J.2").wired(10)

    def test_the_motors_go_round_the_contactor(self):
        kit = self.kit(before=True, after=False, motors="cut and vrp")
        self.assertIn("Opening «k» cuts nothing: its two ends go on being joined by way of «r»", kit.said("own_switch_in_parallel", "error"))

    def test_what_hangs_from_there_and_from_nowhere_else(self):
        """Behind the contactor all of it, or on it on purpose. What the regulator gives is what it makes, and not what goes on by there."""
        kit = self.kit(before=False, after=False, motors="vrp", by_vout=4, by_vrp=3)
        self.quiet(kit)
        self.assertNotIn("too_much_current", kit.codes())
        self.assertIn("«r»", kit.said("not_checkable"))              # how much goes on by there, nobody says


class ByAThinWire(Told):
    """What a part takes goes back to what feeds it by some wire: if there is only one way, and it is that of a USB or of a signal, all of it goes by there."""
    def kit(self, gauge=26):
        """A battery that feeds a computer by one regulator and the board of the servos by another one; and the USB between the two."""
        kit = Kit(b=battery(volts=(11, 12)), r=regulator("small", level=5, amps=3, efficiency=figure(0.9)), big=regulator("big", level=5, amps=8, efficiency=figure(0.9)),
                  pc=board("pc", pin("U.1", "ground", "passive", 0), volts=(4, 6), kind="sbc", links=(("ground", "J.2", "U.1"),)), s=board("servos", pin("U.1", "ground", "passive", 0), volts=(4, 6), amps=6, links=(("ground", "J.2", "U.1"),)))
        kit.net("v", "power", "b:X.1", "r:I.1", "big:I.1").net("five", "power", "r:O.1", "pc:J.1").net("servos", "power", "big:O.1", "s:J.1")
        kit.net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "pc:J.2", "pc:U.1", "s:U.1", "s:J.2", "big:O.2", "big:I.2")
        for net, a, b in (("v", "b:X.1", "r:I.1"), ("v", "b:X.1", "big:I.1"), ("five", "r:O.1", "pc:J.1"), ("servos", "big:O.1", "s:J.1"), ("g", "b:X.2", "r:I.2"), ("g", "r:O.2", "pc:J.2"), ("g", "s:J.2", "big:O.2"), ("g", "b:X.2", "big:I.2")):
            kit.wire(net, a, b, 12)
        return kit.wire("g", "pc:U.1", "s:U.1", gauge)

    def without(self, kit, *ends):
        kit.design["wires"] = [w for w in kit.design["wires"] if {w["from"], w["to"]} != set(ends)]
        return kit

    def test_the_minus_of_the_regulator_that_nobody_joined(self):
        self.quiet(self.kit())
        for gauge, level in ((26, "error"), (20, None)):
            with self.subTest(gauge):
                kit = self.without(self.kit(gauge), "b:X.2", "big:I.2")
                said = kit.said("needed_pin_free", "error")
                self.assertEqual("«big» takes its plus" in said and "«w8»" in said, level is not None, said)
                self.assertNotIn("too_much_current", kit.codes())
        kit = self.kit()
        next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].remove("big:I.2")
        self.assertIn("«big»", self.without(kit, "b:X.2", "big:I.2").said("needed_pin_free", "error"))     # off its line too

    def test_a_ground_that_its_line_names_and_no_wire_gets_to(self):
        """Its line says that they are joined: so does the wire of the USB, by another plug."""
        kit = self.without(self.kit(), "s:J.2", "big:O.2")
        self.assertIn("«s» takes its plus by s:J.1, and no wire gets to the minus that goes with it, s:J.2: 6.0 A go back by other parts, by «w8», of 26 AWG", kit.said("needed_pin_free", "error"))
        self.assertIn("s:J.2", kit.lit("needed_pin_free", "error"))

    def test_the_servos_by_the_ground_of_the_signal(self):
        """Nothing else joins them to the ground: 28 AWG for all that they take."""
        def kit(gauge):
            return Kit(b=battery(volts=(5, 6)), pc=board("pc", pin("K.1", "servo", "out", 3.3), pin("K.2", "ground", "passive", 0), links=(("ground", "J.2", "K.2"),)), h=part("hub", "distribution", [pin("P.1", "power", "power_in"), pin("P.2", "ground", "passive", 0), pin("Q.1", "power", "passive"), pin("Q.2", "ground", "passive", 0)],
                       ("power", "P.1", "Q.1"), ("ground", "P.2", "Q.2"), amps=20), s=board("s", pin("J.3", "servo", "in", None, 5), kind="servo_bus", volts=(4, 7), amps=4)).net("v", "power", "b:X.1", "pc:J.1", "h:P.1").net("w", "power", "h:Q.1", "s:J.1").net(
                       "g", "ground", "b:X.2", "pc:J.2").net("k", "ground", "pc:K.2", "h:P.2").net("m", "ground", "h:Q.2", "s:J.2").net("d", "servo", "pc:K.1", "s:J.3").wire("v", "b:X.1", "pc:J.1", 14).wire("v", "b:X.1", "h:P.1", 14).wire(
                       "w", "h:Q.1", "s:J.1", 14).wire("g", "b:X.2", "pc:J.2", 14).wire("k", "pc:K.2", "h:P.2", gauge).wire("m", "h:Q.2", "s:J.2", 14).wire("d", "pc:K.1", "s:J.3", 28)
        self.quiet(kit(14))
        self.assertIn("«w4»", (bad := kit(28)).said("too_much_current", "error"))
        self.assertIn("w4", bad.lit("too_much_current", "error"))

    def test_a_part_with_two_grounds_that_it_does_not_join(self):
        """What a driver takes from the battery comes back by the ground of that plug, and not by the one of its isolated logic."""
        d = part("drv", "foc_driver", [pin("L.1", "ground", "power_in", 0), pin("L.2", "power", "power_in", 5), pin("P.1", "power", "power_in"), pin("P.2", "ground", "power_in", 0), pin("P.3", "ground", "passive", 0)], ("ground", "P.2", "P.3"), volts=(8, 30), amps=20)
        d["connectors"][0]["family"] = d["connectors"][1]["family"] = "JST-PH"
        kit = Kit(b=battery(volts=(11, 12)), r=regulator(efficiency=figure(0.9)), d=d).net("v", "power", "b:X.1", "r:I.1", "d:P.1").net("five", "power", "r:O.1", "d:L.2").net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "d:P.2", "d:L.1")
        for net, a, b, gauge in (("v", "b:X.1", "r:I.1", 20), ("v", "b:X.1", "d:P.1", 12), ("five", "r:O.1", "d:L.2", 24), ("g", "b:X.2", "d:P.2", 12), ("g", "b:X.2", "r:I.2", 20), ("g", "r:O.2", "d:L.1", 24)):
            kit.wire(net, a, b, gauge)
        self.quiet(kit)

    def test_by_two_ways_it_is_not_known(self):
        kit = self.kit()
        kit.design["wires"] = [{**w, "id": f"x{i}"} for i, w in enumerate(self.without(kit, "b:X.2", "big:I.2").design["wires"])]
        kit.wire("g", "pc:J.2", "big:I.2", 12)
        self.quiet(kit)


def lever(ident="lever", names=(), poles=1, most=60, amps=30, kind="switch"):
    """A contact that chooses: `C1.1` with `A1.1` or with `B1.1`, and the same for each pole. `names`: what its part calls each side."""
    pins = [pin(f"{s}{k}.1", "power", "passive", None, most, amps) for k in range(1, poles + 1) for s in "ABC"]
    p = part(ident, kind, pins, *(("power", f"C{k}.1", f"{s}{k}.1") for k in range(1, poles + 1) for s in "AB"), volts=(None, most), amps=amps)
    for k, at in zip(p["links"], [*names] * poles):
        k["position"] = at
    return p


class OneThatChooses(Told):
    """A contact that chooses is never closed to its two sides at once: each of its positions is looked at by itself."""
    def two_supplies(self, one=(20, 24), other=(20, 24), names=(), load=(18, 30)):
        kit = Kit(b=battery("one", volts=one), o=battery("other", volts=other), s=lever(names=names), l=board(volts=load)).net("a", "power", "b:X.1", "s:A1.1").net("z", "power", "o:X.1", "s:B1.1")
        return kit.net("w", "power", "s:C1.1", "l:J.1").net("g", "ground", "b:X.2", "o:X.2", "l:J.2")

    def test_one_supply_or_the_other(self):
        for names in ((), ("up", "down"), ("rest", "on")):
            with self.subTest(names):
                self.quiet(self.two_supplies(names=names).wired(10))

    def test_what_is_so_in_one_position_says_which_one(self):
        for names, en, es in (((), "With «s» joining s:B1.1 and s:C1.1", "Con «s» uniendo s:B1.1 y s:C1.1"), (("up", "down"), "With «s» in «down»", "Con «s» en «down»"), (("on", "rest"), "With «s» at rest", "Con «s» en reposo")):
            with self.subTest(names):
                kit = self.two_supplies(other=(40, 50), names=names)
                self.assertIn(f"{en}: «l» gets 40 to 50 V and takes up to 30 V", kit.said("supply_out_of_range", "error"))
                self.assertIn(f"{es}: A «l» le llegan 40 a 50 V", kit.said("supply_out_of_range", "error", "es"))
                self.assertEqual(len(kit.of("supply_out_of_range")), 1)
                low = self.two_supplies(other=(7, 8), names=names)
                self.assertIn(f"{en}: «l» gets 7 to 8 V and needs at least 18 V", low.said("supply_out_of_range", "error"))

    def test_too_much_in_one_and_too_little_in_the_other(self):
        said = self.two_supplies(one=(7, 8), other=(40, 50)).said("supply_out_of_range", "error")
        self.assertIn("With «s» joining s:A1.1 and s:C1.1: «l» gets 7 to 8 V and needs at least 18 V", said)
        self.assertIn("With «s» joining s:B1.1 and s:C1.1: «l» gets 40 to 50 V and takes up to 30 V", said)

    def test_what_is_so_in_all_of_them_is_said_once_and_with_none(self):
        kit = self.two_supplies(one=(40, 50), other=(40, 50))
        said, = kit.of("supply_out_of_range")
        self.assertTrue(said["text"]["en"].startswith("«l» gets"))

    def test_what_is_off_in_one_of_them_is_not_missing(self):
        """A lamp for each side; and one that nothing feeds in any."""
        kit = Kit(b=battery(), s=lever(), l=board("lamp"), m="lamp").net("v", "power", "b:X.1", "s:C1.1").net("a", "power", "s:A1.1", "l:J.1").net("z", "power", "s:B1.1", "m:J.1").net("g", "ground", "b:X.2", "l:J.2", "m:J.2")
        self.quiet(kit)
        kit.put("n", "lamp").net("w", "power", "n:J.1")
        next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].append("n:J.2")
        kit.__dict__.pop("findings")
        self.assertIn("«n» is joined to «w», which nothing gives voltage to", kit.said("no_supply", "error"))
        self.assertNotIn("With «s»", kit.said("no_supply", "error"))

    def reversing(self, crossed=True, names=()):
        """The lever that turns a motor both ways."""
        m = part("m", "motor", [pin(f"M.{i}", "phase", "passive", None, 30, 5, needed=True) for i in (1, 2)], volts=(5, 30), amps=5)
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), s=lever(poles=2, names=names), m=m).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "s:A1.1", "s:B2.1" if crossed else "s:A2.1")
        return kit.net("g", "ground", "b:X.2", "s:B1.1", "s:A2.1" if crossed else "s:B2.1").net("m1", "phase", "s:C1.1", "m:M.1").net("m2", "phase", "s:C2.1", "m:M.2")

    def test_the_lever_that_turns_a_motor_both_ways(self):
        for names in ((), ("one way", "the other")):
            with self.subTest(names):
                kit = self.reversing(names=names)
                self.quiet(kit)
                self.assertEqual("Which of its contacts close together «s»" in kit.said("not_checkable"), not names)

    def test_by_which_of_them_close_together(self):
        """A lever that puts the plus of one supply and the minus of the other on what it feeds is a mistake of the drawing, or of what its part says."""
        def kit(second):
            s = lever(poles=2, names=("a", "b"))
            s["links"][2]["position"], s["links"][3]["position"] = second
            k = Kit(b=battery(volts=(20, 24)), s=s, l=board(volts=(18, 30))).net("v", "power", "b:X.1", "s:A1.1", "s:B1.1").net("g", "ground", "b:X.2", "s:A2.1").net("x", "power", "s:C1.1", "l:J.1", volts=None)
            return k.net("y", "ground", "s:C2.1", "l:J.2").net("sh", "power", "s:B2.1", "s:A1.1")
        self.assertIn("With «s» in «b»", kit(("a", "b")).said("short_circuit", "error") + kit(("a", "b")).said("supply_out_of_range", "error") + kit(("a", "b")).said("no_common_ground", "error") + kit(("a", "b")).said("needed_pin_free", "error"))

    def test_two_of_them_with_each_other(self):
        """The short circuit is only there with the two moved."""
        kit = Kit(b=battery(), s=lever(), t=lever("other"), l=board()).net("v", "power", "b:X.1", "s:A1.1", "s:B1.1").net("w", "power", "s:C1.1", "t:C1.1").net("x", "power", "t:A1.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2", "t:B1.1")
        self.assertIn("With «t» joining t:B1.1 and t:C1.1:", kit.said("short_circuit", "error"))
        kit = Kit(b=battery(), s=lever(), t=lever("other"), l=board()).net("v", "power", "b:X.1", "s:B1.1", "l:J.1").net("w", "power", "s:C1.1", "t:C1.1").net("g", "ground", "b:X.2", "l:J.2", "t:B1.1").net("x", "power", "s:A1.1", "t:A1.1")
        self.assertIn("With «s» joining s:B1.1 and s:C1.1 and «t» joining t:B1.1 and t:C1.1:", kit.said("short_circuit", "error"))

    def test_so_many_that_not_all_are_looked_at(self):
        kit = Kit(b=battery(), l=board())
        kit.net("v", "power", "b:X.1", "l:J.1", *(f"s{i}:C1.1" for i in range(5))).net("g", "ground", "b:X.2", "l:J.2")
        for i in range(5):
            kit.put(f"s{i}", lever() if not i else "lever").put(f"n{i}", "board").net(f"w{i}", "power", f"s{i}:A1.1", f"n{i}:J.1")
            next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].append(f"n{i}:J.2")
        self.assertIn("not all their positions have been looked at", kit.said("not_checkable"))
        self.quiet(kit)


def mover():
    return board("mover", kind="foc_driver", volts=(3, 50))


def relay(ident="relay", rest=None, names=("COM", "NO", "NC"), coil=("A1", "A2"), aux=False, both=True, amps=30, more=()):
    """A relay: `K.1` with `K.2` when its coil has voltage, and with `K.3`, if it has `both`, when it has not. `rest`: whether its part says which one is closed then. `aux`: one more contact, X.1 and X.2. `more`: other pins of it."""
    pins = [pin(f"K.{i}", "power", "passive", None, 60, amps) for i in range(1, 4 if both else 3)] + [pin("C.1", "power", "power_in", None, 60), pin("C.2", "ground", "power_in", 0)]
    pins += [pin(f"X.{i}", "control", "passive", None, 60, 5) for i in (1, 2)] if aux else []
    p = part(ident, "switch", [*pins, *more], ("power", "K.1", "K.2"), *([("power", "K.1", "K.3")] if both else []), *([("control", "X.1", "X.2")] if aux else []), volts=(None, 60), amps=amps)
    for q in p["pins"]:
        q["name"] = {**{f"K.{i}": n for i, n in enumerate(names, 1)}, "C.1": coil[0], "C.2": coil[1], "X.1": "13", "X.2": "14"}.get(q["id"], q["name"])
    if rest:
        p["links"][0]["position"], p["links"][1]["position"] = "on", "rest"
    return p


class Stopping(Told):
    """What the emergency stop does: with its contacts open, the coils it cuts let go, and what hangs from them is off."""
    def latched(self, round_the_stop=False, by=None):
        """A contactor that holds itself: the stop, the button that turns it on, and a contact of its own beside the button."""
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), s=two_ways("s", "switch", "control"), k=relay(both=False, aux=True), l=mover())
        kit.net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "e:A.1", "k:K.1", *(["k:X.1"] if round_the_stop else [])).net("s1", "power", "e:B.1", "s:A.1", *([] if round_the_stop else ["k:X.1"]))
        return kit.net("coil", "power", "s:B.1", "k:C.1", "k:X.2").net("m", "power", "k:K.2", "l:J.1").net("g", "ground", "b:X.2", "k:C.2", "l:J.2")

    def test_a_contactor_that_holds_itself(self):
        self.quiet(self.latched())

    def test_one_that_goes_on_holding_with_the_stop_open(self):
        kit = self.latched(round_the_stop=True)
        self.assertIn("Opening «e» does not turn «k» off: a contact of «k» itself, k:X.1 («13») with k:X.2 («14»), goes round «e», and it goes on holding. Take k:X.1 («13») to the other side of «e», e:B.1", kit.said("own_switch_in_parallel", "error"))
        self.assertNotIn("Put «k» after", kit.said("own_switch_in_parallel"))
        self.assertNotIn("Put «e» after", kit.said("own_switch_in_parallel"))
        self.assertEqual(len(kit.of("own_switch_in_parallel")), 1)

    def hanging(self, side="K.2", more=None, **how):
        """A driver that hangs from this side of a relay whose coil goes by the stop; and another one from where `more` says."""
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), k=relay(**how), l=mover()).net("bat", "power", "b:X.1", "f:A.1")
        kit.net("v", "power", "f:B.1", "e:A.1", "k:K.1", *(["m:J.1"] if more == "before" else [])).net("coil", "power", "e:B.1", "k:C.1").net("w", "power", f"k:{side}", "l:J.1", *(["m:J.1"] if more == "beside" else []))
        if more:
            kit.put("m", mover())
        return kit.net("g", "ground", "b:X.2", "k:C.2", "l:J.2", *(["m:J.2"] if more else []))

    def test_a_driver_on_the_side_that_is_closed_at_rest(self):
        said = self.hanging("K.3", rest=True).said("own_switch_in_parallel", "error")
        self.assertIn("Opening «e» turns «l» on: it hangs from k:K.3 («NC»), that «k» joins when its coil has no voltage. Take it to k:K.2", said)
        self.quiet(self.hanging("K.2", rest=True))

    def test_by_what_its_pins_are_called(self):
        """Its part does not say which side is closed at rest, and by their names it is seen: a warning."""
        for names in (("COM", "NO", "NC"), ("30", "87", "87a")):
            with self.subTest(names):
                self.assertIn("Opening «e» turns «l» on", self.hanging("K.3", names=names).said("own_switch_in_parallel", "warning"))
                self.quiet(self.hanging("K.2", names=names))

    def test_which_side_it_is_is_not_known(self):
        kit = self.hanging("K.3", names=("1", "2", "3"))
        self.quiet(kit)
        self.assertIn("Which side of «k» is closed with no voltage on its coil its part does not say", kit.said("not_checkable"))

    def test_one_that_it_does_not_cut(self):
        self.quiet(self.hanging(more="beside", both=False))
        self.assertIn("Opening «e» cuts «l», and «m» goes on with its supply", self.hanging(more="before", both=False).said("own_switch_in_parallel", "warning"))

    def test_with_its_own_contact_on_the_way(self):
        def kit(other):
            k = Kit(b=battery(), e=two_ways("e", "estop"), l=mover(), m=mover(), c=board("computer")).net("v", "power", "b:X.1", "e:A.1", "c:J.1", *(["m:J.1"] if other else []))
            return k.net("w", "power", "e:B.1", "l:J.1", *([] if other else ["m:J.1"])).net("g", "ground", "b:X.2", "l:J.2", "m:J.2", "c:J.2")
        self.quiet(kit(False))                                      # the computer goes on, and that is right
        self.assertIn("Opening «e» cuts «l», and «m» goes on with its supply", kit(True).said("own_switch_in_parallel", "warning"))

    def test_one_that_cuts_nothing_of_what_moves(self):
        """It turns the computer off, and the wheels go on."""
        kit = Kit(b=battery(), e=two_ways("e", "estop"), l=mover(), c=board("computer")).net("v", "power", "b:X.1", "e:A.1", "l:J.1").net("w", "power", "e:B.1", "c:J.1").net("g", "ground", "b:X.2", "l:J.2", "c:J.2")
        self.assertIn("Opening «e» cuts nothing of what moves: «l» goes on with its supply. Put it", kit.said("own_switch_in_parallel", "error"))
        told = Kit(b=battery(), e=two_ways("e", "estop", "control"), l=board("mover", pin("E.1", "control", "in", None, 5), kind="foc_driver"), c=board("computer", pin("O.1", "control", "out", 3.3))).net("v", "power", "b:X.1", "c:J.1", "l:J.1").net(
            "s", "control", "c:O.1", "e:A.1").net("t", "control", "e:B.1", "l:E.1").net("g", "ground", "b:X.2", "l:J.2", "c:J.2")
        self.assertIn("«l» goes on with its supply. It only tells «c» and «l», and it stops if their programs answer. Put it in the plus that feeds it, after the fuse, or in the coil of a contactor that feeds it", told.said("own_switch_in_parallel", "warning"))

    def test_one_that_tells_who_cannot_stop_it(self):
        """A sensor: nobody stops the wheels. The driver, by its own pin: it may."""
        for kind, level, words in (("imu", "error", "goes on with its supply. Put it"), ("foc_driver", "warning", "It only tells «x», and it stops if it answers."), ("mcu_board", "warning", "It only tells «x», and it stops if its program answers.")):
            who = part("x", kind, [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("E.1", "control", "in", None, 60)], volts=(3, 50), amps=1)
            kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), x=who, l=mover()).net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1", "x:J.1", "e:A.1")
            with self.subTest(kind):
                self.assertIn(words, kit.net("s", "control", "e:B.1", "x:E.1").net("g", "ground", "b:X.2", "l:J.2", "x:J.2").said("own_switch_in_parallel", level))

    def test_the_stop_cuts_one_of_two_supplies(self):
        """A battery and a mains supply, each one with its diode: after the two, it cuts; before one of them, the driver goes on with the other one, and nobody is told."""
        def kit(after):
            k = Kit(b=battery("b"), a=battery("a"), f=two_ways("fuse", "fuse"), h="fuse", d=diode(), i="diode", e=two_ways("e", "estop"), l=mover())
            k.net("b1", "power", "b:X.1", "f:A.1").net("a1", "power", "a:X.1", "h:A.1").net("a2", "power", "h:B.1", "i:A.1").net("g", "ground", "b:X.2", "a:X.2", "l:J.2")
            if after:
                return k.net("b2", "power", "f:B.1", "d:A.1").net("o", "power", "d:K.1", "i:K.1", "e:A.1").net("m", "power", "e:B.1", "l:J.1")
            return k.net("b2", "power", "f:B.1", "e:A.1").net("o", "power", "e:B.1", "d:A.1").net("m", "power", "d:K.1", "i:K.1", "l:J.1")
        self.quiet(kit(True))
        self.assertIn("Opening «e» cuts nothing of what moves: «l» goes on with its supply. Put it", kit(False).said("own_switch_in_parallel", "error"))

    def test_the_stop_and_some_servos(self):
        """A regulator for the servos and the computer: the stop before the servos, or before the computer."""
        def kit(servos):
            k = Kit(b=battery(volts=(24, 25)), f=two_ways("fuse", "fuse"), r=regulator(level=5, amps=10, efficiency=figure(0.9)), e=two_ways("e", "estop"), s=board("servo", kind="servo_bus", volts=(4, 6), amps=2), c=board("computer", kind="sbc", volts=(4, 6)))
            k.net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "r:I.1").net("g", "ground", "b:X.2", "r:I.2", "s:J.2", "c:J.2")
            cut, on = ("s:J.1", "c:J.1") if servos else ("c:J.1", "s:J.1")
            return k.net("five", "power", "r:O.1", "e:A.1", on).net("w", "power", "e:B.1", cut)
        self.assertEqual(kit(True).of("own_switch_in_parallel"), [])
        self.assertIn("«s» goes on with its supply", kit(False).said("own_switch_in_parallel", "error"))

    def test_the_stop_cuts_the_logic_of_the_driver_alone(self):
        """Many stop so, and not all of them: its sheet says it."""
        drv = board("mover", pin("L.1", "power", "power_in", 5, 5.5), kind="foc_driver", volts=(3, 50))
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), r=regulator(), e=two_ways("e", "estop"), l=drv).net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "r:I.1", "l:J.1").net("five", "power", "r:O.1", "e:A.1")
        said = kit.net("w", "power", "e:B.1", "l:L.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2").said("own_switch_in_parallel", "warning")
        self.assertIn("«l» goes on with its supply. It only takes from «l» another supply, such as that of its logic, and whether it stops with that is in its sheet.", said)

    def two_supplies(self, stop="motor", says=True):
        """A driver with a pin for the motor and another for its logic, and the stop in one of the two."""
        drv = board("driver", pin("L.1", "power", "power_in", None, 5.5 if says else None), kind="foc_driver", volts=(10 if says else None, 50))
        for p in drv["pins"]:
            if not says and p["id"] == "J.1":
                p["max_v"] = None
        kit = Kit(b=battery(volts=(20, 25)), f=two_ways("fuse", "fuse"), r=regulator(volts=(7, 36)), e=two_ways("e", "estop"), l=drv).net("bat", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "l:J.2")
        if stop == "motor":
            return kit.net("v", "power", "f:B.1", "e:A.1", "r:I.1").net("w", "power", "e:B.1", "l:J.1").net("five", "power", "r:O.1", "l:L.1")
        return kit.net("v", "power", "f:B.1", "r:I.1", "l:J.1").net("five", "power", "r:O.1", "e:A.1").net("w", "power", "e:B.1", "l:L.1")

    def test_a_driver_with_two_supplies(self):
        """The one of the logic does not take what the part needs: the other one is that of its motor."""
        self.assertEqual(self.two_supplies().of("own_switch_in_parallel"), [])
        self.assertIn("«l» goes on with its supply. It only takes from «l» another supply, such as that of its logic", self.two_supplies("logic").said("own_switch_in_parallel", "warning"))

    def test_which_of_its_supplies_is_that_of_the_motor_is_not_known(self):
        for stop in ("motor", "logic"):
            with self.subTest(stop):
                kit = self.two_supplies(stop, says=False)
                self.assertEqual(kit.of("own_switch_in_parallel"), [])
                self.assertIn("The emergency stop takes from «l» one of its supplies, and not the others, and its part does not say which one is that of the motor", kit.said("not_checkable"))
        kit = self.two_supplies(says=False).put("m", mover())
        next(n for n in kit.design["nets"] if n["id"] == "v")["pins"].append("m:J.1")
        next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].append("m:J.2")
        self.assertIn("Opening «e» cuts «l», and «m» goes on with its supply", kit.said("own_switch_in_parallel", "warning"))

    def test_a_coil_that_is_called_as_a_lamp(self):
        """`+` and `-`, `X1` and `X2`: of a relay they are its coil. It is taken so, and said."""
        for coil in (("+", "-"), ("X1", "X2")):
            for side, wrong in (("K.2", False), ("K.3", True)):
                with self.subTest(coil, side=side):
                    kit = self.hanging(side, rest=True, coil=coil)
                    self.assertEqual("turns «l» on" in kit.said("own_switch_in_parallel"), wrong)
                    self.assertEqual(kit.of("own_switch_in_parallel") == [], not wrong)
                    self.assertIn("may be those of its coil or those of a lamp: they have been taken for its coil", kit.said("not_checkable"))

    def test_a_lamp_that_nothing_feeds(self):
        """The button is moved by hand, and the stop, that goes to nothing of what moves, cuts nothing."""
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), k=relay(rest=False, coil=("+", "-"), both=False), l=mover(), c=board("logic")).net("bat", "power", "b:X.1", "f:A.1")
        kit.net("v", "power", "f:B.1", "e:A.1", "k:K.1").net("s", "power", "e:B.1", "c:J.1").net("w", "power", "k:K.2", "l:J.1").net("lamp", "power", "k:C.1").net("g", "ground", "b:X.2", "k:C.2", "l:J.2", "c:J.2")
        self.assertIn("Opening «e» cuts nothing of what moves: «l» goes on with its supply", kit.said("own_switch_in_parallel", "error"))

    def test_one_of_two_motors_with_brushes(self):
        """With no driver, behind a switch: one of the two hangs from before the stop."""
        def brushed(ident):
            return part(ident, "motor", [pin("A.1", "power", "power_in", needed=True), pin("A.2", "ground", "power_in", 0, needed=True)], volts=(6, 30), amps=3)

        def kit(both):
            k = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop"), w=two_ways("w", "switch"), m=brushed("m"), n=brushed("n")).net("a", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "m:A.2", "n:A.2")
            return k.net("v", "power", "f:B.1", "e:A.1", *([] if both else ["n:A.1"])).net("x", "power", "e:B.1", "w:A.1").net("y", "power", "w:B.1", "m:A.1", *(["n:A.1"] if both else []))
        self.quiet(kit(True))
        self.assertIn("Opening «e» cuts «m», and «n» goes on with its supply", kit(False).said("own_switch_in_parallel", "warning"))

    def test_one_with_a_second_contact_that_tells_the_computer(self):
        """One in the coil of the contactor, and another one to a pin of the computer: it cuts, and it tells it. With only the second one joined it cuts nothing."""
        def kit(in_the_coil):
            e = part("e", "estop", [pin(f"{s}.1", "control", "passive", None, 60, 5) for s in "ABCD"], ("control", "A.1", "B.1"), ("control", "C.1", "D.1"), volts=(None, 60), amps=5)
            k = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=e, k=relay(both=False), l=mover(), c=board("computer", pin("I.1", "gpio", "in", 3.3, 3.6))).net("bat", "power", "b:X.1", "f:A.1").net("m", "power", "k:K.2", "l:J.1").net("tell", "gpio", "c:I.1", "e:C.1")
            k.net("v", "power", "f:B.1", "k:K.1", "c:J.1", "e:A.1" if in_the_coil else "k:C.1").net("g", "ground", "b:X.2", "k:C.2", "l:J.2", "c:J.2", "e:D.1")
            return k.net("coil", "power", "e:B.1", "k:C.1") if in_the_coil else k
        self.quiet(kit(True))
        self.assertIn("It only tells «c», and it stops if its program answers", kit(False).said("own_switch_in_parallel", "warning"))

    def test_one_with_a_loose_end_is_said_once(self):
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop"), l=mover()).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1", "e:A.1").net("g", "ground", "b:X.2", "l:J.2")
        self.assertEqual([f["code"] for f in kit.findings if f["level"] != "info"], ["needed_pin_free"])

    def test_one_that_goes_to_a_power_board(self):
        """What this one cuts is decided by the board, and its part does not say what: it is not known, and it is said."""
        box = part("box", "distribution", [pin("I.1", "power", "power_in", None, 60, 30), pin("O.1", "power", "power_out", None, 60, 30), pin("G.1", "ground", "power_in", 0), pin("S.1", "control", "in", 3.3, 5), pin("S.2", "control", "out", 3.3)], ("power", "I.1", "O.1"), amps=30, volts=(8, 60))
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), x=box, l=mover()).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "x:I.1").net("w", "power", "x:O.1", "l:J.1")
        kit.net("g", "ground", "b:X.2", "x:G.1", "l:J.2").net("s", "control", "x:S.2", "e:A.1").net("t", "control", "x:S.1", "e:B.1")
        self.quiet(kit)
        self.assertIn("What «e» cuts when it is opened is decided by the power board it goes to", kit.said("not_checkable", "info"))
        kit.parts["box"]["own_switches"] = [{"id": "SW1", "pins": ["S.1", "S.2"]}]     # and if it says that these two pins turn it on, it is known: what hangs from it is off
        kit.__dict__.pop("findings")
        self.quiet(kit.set("x", SW1=False))
        self.assertNotIn("is decided by the power board", kit.said("not_checkable"))
        beside = kit.put("m", mover())
        next(n for n in beside.design["nets"] if n["id"] == "v")["pins"].append("m:J.1")
        next(n for n in beside.design["nets"] if n["id"] == "g")["pins"].append("m:J.2")
        kit.__dict__.pop("findings")
        self.assertIn("Opening «e» cuts «l», and «m» goes on with its supply", beside.said("own_switch_in_parallel", "warning"))

    def test_a_stop_in_the_minus(self):
        kit = Kit(b=battery(), e=two_ways("e", "estop", "ground"), l=mover(), m=mover()).net("v", "power", "b:X.1", "l:J.1", "m:J.1").net("g", "ground", "b:X.2", "e:A.1").net("h", "ground", "e:B.1", "l:J.2", "m:J.2")
        self.quiet(kit)

    def test_the_logic_of_a_driver_goes_on(self):
        """Its motors are off: it is what is wanted."""
        drv = board("mover", pin("L.1", "power", "power_in", 5, 5.5), kind="foc_driver", volts=(3, 50))
        kit = Kit(b=battery(), r=regulator(), e=two_ways("e", "estop"), l=drv).net("v", "power", "b:X.1", "e:A.1", "r:I.1").net("w", "power", "e:B.1", "l:J.1").net("five", "power", "r:O.1", "l:L.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2", "r:O.2")
        self.quiet(kit)

    def test_two_stops_one_after_the_other(self):
        kit = Kit(b=battery(), e=two_ways("e", "estop"), f=two_ways("e", "estop"), l=mover()).net("v", "power", "b:X.1", "e:A.1").net("w", "power", "e:B.1", "f:A.1").net("x", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
        self.quiet(kit)

    def test_the_coil_by_the_numbers_of_a_car(self):
        """`85` and `86`: it is a coil, and what it gives back is said."""
        self.assertIn("No diode is drawn across the coil of «k»", self.hanging(both=False, coil=("86", "85")).said("not_checkable"))


class ABoardWithARelay(Told):
    """A board with a relay, its supply, its ground and its pin of command: it is moved if it has its supply and something tells it. And the diode across a coil, by which the current of the coil does not come back."""
    def kit(self, side="K.2", stop="command", channels=1, tells="plus"):
        mod = relay("mod", rest=True, coil=("VCC", "GND"), more=[{**pin(f"I.{i}", "control", "in", 5, 5.5), "name": f"IN{i}"} for i in range(1, channels + 1)])
        next(p for p in mod["pins"] if p["id"] == "C.1").update(level_v=5, max_v=5.5)
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), r=regulator(), e=two_ways("e", "estop", "control"), k=mod, l=mover()).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "k:K.1", "r:I.1")
        kit.net("w", "power", f"k:{side}", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2", *(["e:B.1"] if tells == "minus" and stop == "command" else ["k:C.2"] if stop != "minus" else ["e:B.1"]), *(["k:C.2"] if tells == "minus" and stop == "command" else []))
        rest = [f"k:I.{i}" for i in range(2, channels + 1)]
        if stop == "command":
            return kit.net("five", "power", "r:O.1", "k:C.1", *(["e:A.1"] if tells == "plus" else []), *rest).net("in", "control", "e:B.1" if tells == "plus" else "e:A.1", "k:I.1")
        if stop == "minus":
            return kit.net("five", "power", "r:O.1", "k:C.1", "k:I.1", *rest).net("back", "ground", "k:C.2", "e:A.1")
        return kit.net("five", "power", "r:O.1", "e:A.1").net("s5", "power", "e:B.1", "k:C.1", "k:I.1", *rest)

    WAYS = (("command", "plus"), ("command", "minus"), ("supply", "plus"), ("minus", "plus"))

    def test_on_the_side_that_is_closed_at_rest(self):
        for stop, tells in self.WAYS:
            with self.subTest(stop, tells=tells):
                self.assertIn("Opening «e» turns «l» on: it hangs from k:K.3 («NC»), that «k» joins when its coil has no voltage", self.kit("K.3", stop, tells=tells).said("own_switch_in_parallel", "error"))

    def test_right(self):
        for stop, tells in self.WAYS:
            with self.subTest(stop, tells=tells):
                self.assertEqual(self.kit("K.2", stop, tells=tells).of("own_switch_in_parallel"), [])

    def test_two_of_them_in_one_board(self):
        """Which contact each command moves is not said: it is told, and neither that it stops nor that it does not."""
        kit = self.kit("K.2", channels=2)
        self.assertEqual(kit.of("own_switch_in_parallel"), [])
        self.assertIn("Which contact of «k» each of its pins of command moves its part does not say", kit.said("not_checkable"))
        self.assertNotIn("Which contact of", self.kit("K.2").said("not_checkable"))

    def low_side(self, across=True, round_it=False):
        """The stop in the minus of the coil, after it, with its diode across the coil; and a wire that goes round the stop."""
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop", "control"), k=relay(rest=True), l=mover()).net("bat", "power", "b:X.1", "f:A.1")
        for ident in ["y"] * across + ["z"] * round_it:
            kit.put(ident, diode("fly", 1))
        kit.net("v", "power", "f:B.1", "k:K.1", "k:C.1", *(["y:K.1"] if across else [])).net("w", "power", "k:K.2", "l:J.1").net("back", "ground", "k:C.2", "e:A.1", *(["y:A.1"] if across else []), *(["z:A.1"] if round_it else []))
        return kit.net("g", "ground", "b:X.2", "l:J.2", "e:B.1", *(["z:K.1"] if round_it else []))

    def test_the_stop_in_the_minus_of_a_coil(self):
        for across in (False, True):
            with self.subTest(across):
                self.assertEqual(self.low_side(across).of("own_switch_in_parallel"), [])

    def test_and_something_goes_round_it(self):
        """By a diode that goes to the ground the current of the coil does come back."""
        for across in (False, True):
            with self.subTest(across):
                self.assertNotEqual(self.low_side(across, True).of("own_switch_in_parallel"), [])


class BesideADiode(Told):
    """A contact with a diode after it has its two ends joined."""
    def kit(self, turned=False, loose=False):
        a, b = ("d:K.1", "d:A.1") if turned else ("d:A.1", "d:K.1")
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), d=diode(), s=two_ways("s", "switch"), l=board()).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", a, *(["l:J.1"] if loose else []))
        kit.net("w", "power", b, "s:A.1").net("g", "ground", "b:X.2", "l:J.2")
        return kit if loose else kit.net("x", "power", "s:B.1", "l:J.1")

    def test_a_switch_after_the_diode(self):
        self.quiet(self.kit())

    def test_with_nothing_past_it(self):
        self.assertIn("«s» has an end of its contact loose, s:B.1", self.kit(loose=True).said("needed_pin_free", "error"))

    def test_and_the_other_way_round(self):
        said = self.kit(turned=True)
        self.assertIn("The diode of «d» is the other way round", said.said("no_supply", "error"))
        self.assertNotIn("«s»", said.said("needed_pin_free"))


class TurnedInAStack(Told):
    """Of two batteries in series, one the other way round: the two take away from each other, and what hangs from them gets next to nothing, or it the other way round."""
    def kit(self, turned=None, volts=((9, 12.6), (9, 12.6)), minus="ground"):
        low, top = battery("low", volts=volts[0]), battery("top", volts=volts[1])
        for b in (low, top):
            next(p for p in b["pins"] if p["id"] == "X.2").update(function=minus, level_v=None if minus == "power" else 0)
        at = {x: (f"{x}:X.2", f"{x}:X.1") if x == turned else (f"{x}:X.1", f"{x}:X.2") for x in ("low", "top")}
        kit = Kit(low=low, top=top, f=two_ways("fuse", "fuse"), l=board(volts=(15, 50)), m="board").net("mid", "power", at["low"][0], at["top"][1]).net("a", "power", at["top"][0], "f:A.1")
        return kit.net("v", "power", "f:B.1", "l:J.1", "m:J.1").net("g", "ground", at["low"][1], "l:J.2", "m:J.2")

    def test_which_one_it_is(self):
        for minus in ("ground", "power"):
            self.quiet(self.kit(minus=minus))
            for turned, other in (("low", "top"), ("top", "low")):
                for volts in (((9, 12.6), (9, 12.6)), ((9, 12.6), (18, 25.2)), ((18, 25.2), (9, 12.6))):
                    with self.subTest(turned, volts=volts, minus=minus):
                        kit = self.kit(turned, volts, minus)
                        said = kit.said("short_circuit", "error")
                        self.assertIn(f"«{turned}» is the other way round in the series it makes with «{other}»", said)
                        self.assertIn(f"Swap the two wires of «{turned}», and no other ones", said)
                        self.assertEqual({(f["level"], f["code"]) for f in kit.findings if f["level"] != "info" and "«l»" in f["text"]["en"]} - {("error", "short_circuit")}, set())


class OnTheOneOfBelow(Told):
    """A regulator between the two poles of the lower battery, and what it feeds, on the ground of the two: what it gives is under that ground."""
    def test_it_is_said_of_its_ground(self):
        kit = Kit(low=battery("low", volts=(9, 12.6)), top=battery("top", volts=(9, 12.6)), r=regulator(), l=board(volts=(4, 6)), fan=board("fan", volts=(8, 14)), f=two_ways("fuse", "fuse"), h="fuse")
        kit.net("t", "power", "top:X.1", "f:A.1").net("tf", "power", "f:B.1", "fan:J.1").net("g", "ground", "low:X.1", "top:X.2", "l:J.2", "fan:J.2", "h:A.1").net("i", "power", "h:B.1", "r:I.1").net("n", "ground", "low:X.2", "r:I.2").net("five", "power", "r:O.1", "l:J.1")
        for n in kit.design["nets"]:
            n["voltage_v"] = {"n": -11.1, "g": 0}.get(n["id"], n["voltage_v"])      # it is what that line has over the ground of the rest
        said = kit.said("no_common_ground", "error")
        self.assertEqual(kit.said("voltage_differs"), "")
        self.assertIn("The ground of «r» is on «n», the minus of «low», and that of «l», which it feeds, on «g», its plus: what «r» gives gets to «l» under its ground", said)
        self.assertNotIn("is turned round", kit.said("short_circuit"))
        self.assertNotIn("the other way round", kit.said("short_circuit"))


class ThatOfTheMotors(Told):
    """The battery of the motors the other way round, and a driver whose logic is fed by something else, and right."""
    def kit(self, turned=True, volts=(6, 8.4), says=None):
        b = battery("b", volts=volts)
        if volts == (None, None):
            next(p for p in b["pins"] if p["id"] == "X.1")["level_v"] = None
        drv = board("drv", pin("L.1", "power", "power_in", 5, 5.5), kind="foc_driver", volts=(4, 14))
        plus, minus = ("b:X.2", "b:X.1") if turned else ("b:X.1", "b:X.2")
        kit = Kit(b=b, u=supply("usb", 5, 2, cuts_itself=True), d=drv, c=board("computer", volts=(4, 6)), f=two_ways("fuse", "fuse")).net("m", "power", plus, "f:A.1", volts=says).net("mf", "power", "f:B.1", "d:J.1")
        return kit.net("five", "power", "u:O.1", "c:J.1", "d:L.1").net("g", "ground", minus, "u:O.2", "c:J.2", "d:J.2")

    def test_of_another_thing_that_it_gets_it_under_its_ground(self):
        """An amplifier takes one supply over the ground and another one under it: nobody knows that the battery is the other way round."""
        for volts in ((6, 8.4), (None, None)):
            with self.subTest(volts):
                kit = self.kit(volts=volts)
                kit.parts["drv"]["kind"] = "encoder"
                self.assertIn("under its own ground, and its part does not say that it is made for it", kit.said("supply_out_of_range", "error"))

    def test_it_is_said_with_figures_and_without_them(self):
        for volts in ((6, 8.4), (None, None)):
            for says in (None, 7.4):
                with self.subTest(volts, says=says):
                    kit = self.kit(volts=volts, says=says)
                    self.assertIn("«b» has its supply the other way round", kit.said("short_circuit", "error"))
                    self.assertIn("Swap the two wires of «b», and no other ones", kit.said("short_circuit", "error"))
                    self.assertEqual({f["code"] for f in kit.findings if f["level"] == "error"}, {"short_circuit"})
                    self.assertEqual(self.kit(False, volts, says).codes("error"), set())


class ASignalOnALineOfASupply(Told):
    """What measures the battery, or an enable, is on its line on purpose, and does not say what that line is: that is for the pins that take a supply, and for those that give it."""
    def kit(self, signal, turned=False, after_the_stop=False):
        sees = {"measures": pin("G.1", "analog", "in", None, 30), "enable": pin("G.1", "control", "in", None, 40)}
        kit = Kit(b=battery(volts=(21, 25.2)), f=two_ways("fuse", "fuse", amps=30), s=two_ways("switch", "switch", amps=40), q=two_ways("stop", "estop", amps=40), r=regulator(volts=(7, 36)),
                  c=board("computer", *([sees[signal]] if signal else []), volts=(4.75, 5.25)), d=board("driver", kind="foc_driver", volts=(10, 44), amps=8))
        lines = {"bat": ["b:X.1", "f:A.1"], "fused": ["f:B.1", "s:A.1"], "on": ["s:B.1", "r:I.1", "q:A.1"], "motors": ["q:B.1", "d:J.1"], "five": ["r:O.1", "c:J.1"], "g": ["b:X.2", "r:I.2", "r:O.2", "d:J.2", "c:J.2"]}
        if signal:
            lines["motors" if after_the_stop else "on"].append("c:G.1")
        other = {f"{turned}.1": f"{turned}.2", f"{turned}.2": f"{turned}.1"} if turned else {}
        for n, pins in lines.items():
            kit.net(n, "ground" if n == "g" else "power", *(other.get(p, p) for p in pins))
        return kit.wired(12)

    def test_what_is_turned_is_said_of_it(self):
        for signal in (None, "measures", "enable"):
            for after in (False, True):
                for turned, who in (("r:I", "r"), ("d:J", "d"), ("b:X", "b")):
                    with self.subTest(signal, after_the_stop=after, turned=who):
                        kit = self.kit(signal, turned, after)
                        self.assertEqual([(f["code"], f["at"][0]["id"]) for f in kit.findings if f["level"] == "error"], [("short_circuit", who)])
                        self.assertIn("Swap the two wires", kit.said("short_circuit"))
                        self.assertEqual(kit.codes("warning") - {"wire_off_its_contact"}, set())

    def test_right(self):
        for signal in (None, "measures", "enable"):
            for after in (False, True):
                with self.subTest(signal, after_the_stop=after):
                    self.quiet(self.kit(signal, after_the_stop=after))


class APlugTheOtherWayRound(Told):
    """One of four ways, of a servo of RS485, whose first wire goes to its last way: none of them is in its place."""
    def kit(self, turned):
        ways = (("ground", "passive", None), ("power", "passive", None), ("rs485", "bidir", "dp"), ("rs485", "bidir", "dm"))
        def servo():
            pins = [pin(f"{s}.{i}", f, t, 0 if f == "ground" else None, None, role=r) for s in "PQ" for i, (f, t, r) in enumerate(ways, 1)]
            return part("servo", "servo_bus", pins, *((f, f"P.{i}", f"Q.{i}") for i, (f, _, _) in enumerate(ways, 1)), volts=(10, 15), amps=1)
        talker = board("u", pin("R.1", "rs485", "bidir", role="dp"), pin("R.2", "rs485", "bidir", role="dm"), volts=(10, 15), kind="can_transceiver")
        kit = Kit(b=battery(volts=(12, 12)), f=two_ways("fuse", "fuse"), u=talker, s=servo(), t="servo", z="servo").net("a", "power", "b:X.1", "f:A.1")
        lines = {"g": ["b:X.2", "u:J.2", "s:P.1", "s:Q.1", "t:P.1", "t:Q.1"], "v": ["f:B.1", "u:J.1", "s:P.2", "s:Q.2", "t:P.2", "t:Q.2"], "dp": ["u:R.1", "s:P.3", "s:Q.3", "t:P.3", "t:Q.3"], "dn": ["u:R.2", "s:P.4", "s:Q.4", "t:P.4", "t:Q.4"]}
        for (net, pins), way in zip(lines.items(), (4, 3, 2, 1) if turned else (1, 2, 3, 4)):
            pins.append(f"z:P.{way}")
            kit.net(net, {"g": "ground", "v": "power"}.get(net, "rs485"), *pins)
        return kit

    def test_it_is_said_once_and_of_the_plug(self):
        self.quiet(self.kit(False))
        kit = self.kit(True)
        self.assertIn("The plug z:P of «z» is turned round: its first wire goes to its last way", kit.said("short_circuit", "error"))
        self.assertEqual([(f["level"], f["code"]) for f in kit.findings if f["level"] != "info"], [("error", "short_circuit")])


class OfTheVoltageOfABattery(Told):
    """A coil of 12 V on a battery that goes from 11 to 12 V, and its part does not say the least it needs: a figure is missing, and no fault has been seen."""
    def kit(self, gets=(11, 12), least=None):
        coil = relay(rest=True)
        next(p for p in coil["pins"] if p["id"] == "C.1")["level_v"] = 12
        load = board("load", volts=(least, 30))
        load["pins"][0]["level_v"] = 12
        kit = Kit(b=battery(volts=gets), f=two_ways("fuse", "fuse"), k=coil, l=load).net("bat", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "k:K.1", "k:C.1").net("w", "power", "k:K.2", "l:J.1")
        return kit.net("g", "ground", "b:X.2", "k:C.2", "l:J.2")

    def test_the_least_is_not_known(self):
        kit = self.kit()
        self.assertEqual(kit.codes("error", "warning"), set())
        self.assertIn("The least voltage that «k» and «l» need", kit.said("not_checkable").replace("needs", "need"))
        self.assertNotIn("The least voltage that", self.kit((11.5, 12)).said("not_checkable"))

    def test_its_part_says_it(self):
        """The coil goes on not saying it."""
        self.assertIn("«l» gets 11 to 12 V and needs at least 11.5 V", self.kit(least=11.5).said("supply_out_of_range", "error"))
        right = self.kit(least=9)
        self.assertEqual(right.codes("error", "warning"), set())
        self.assertNotIn("«l»", right.said("not_checkable").partition("The least voltage that ")[2].partition("its part")[0])

    def test_it_never_gets_its_voltage(self):
        self.assertIn("«k» gets 9 to 10 V by «A1», which is of 12 V, and it does not say the least it needs: it may not start", self.kit((9, 10)).said("supply_out_of_range", "warning"))


class APhaseOnASupply(Told):
    """A phase of a motor past the stop or a switch, on what the battery feeds, or on its minus: it is a short circuit by the driver, whatever is written on that line."""
    def kit(self, written="power", way="estop", pole="plus"):
        kit = Kit(b=battery(volts=(22, 25)), f=two_ways("fuse", "fuse"), q=two_ways("q", way, amps=40), d=driver(), m=motor(amps=25)).net("a", "power", "b:X.1", "f:A.1")
        kit.net("v", "power", "f:B.1", "d:J.1", *(["q:A.1"] if pole == "plus" else [])).net("g", "ground", "b:X.2", "d:J.2", *(["q:A.1"] if pole == "minus" else [])).net("mot", written, "q:B.1", "m:PH.1")
        return kit.net("p2", "phase", "d:X2.1", "m:PH.2").net("p3", "phase", "d:X3.1", "m:PH.3")

    def test_said(self):
        for way in ("estop", "switch", "fuse", "connector"):
            for pole in ("plus", "minus"):
                for written in ("power", "phase", "control", "ground"):
                    with self.subTest(way, pole=pole, written=written):
                        self.assertIn("«m» has m:PH.1, of its phases, on «mot»", self.kit(written, way, pole).said("short_circuit", "error"))

    def test_a_contact_between_the_driver_and_the_motor(self):
        kit = Kit(b=battery(volts=(22, 25)), f=two_ways("fuse", "fuse"), d=driver(), m=motor(amps=25), **{f"q{i}": two_ways(f"q{i}", "switch", "phase", amps=40) for i in (1, 2, 3)})
        kit.net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "d:J.1").net("g", "ground", "b:X.2", "d:J.2")
        for i in (1, 2, 3):
            kit.net(f"p{i}", "phase", f"d:X{i}.1", f"q{i}:A.1").net(f"m{i}", "phase", f"q{i}:B.1", f"m:PH.{i}")
        self.quiet(kit)

    def test_one_with_brushes_goes_on_a_supply(self):
        """And its line, past a switch, is one: it is not told to be written as a phase."""
        brushed = part("m", "motor", [pin("PH.1", "phase", "passive", needed=True), pin("PH.2", "phase", "passive", needed=True)], volts=(6, 30), amps=3)
        for pole in ("plus", "minus"):
            with self.subTest(pole):
                kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), q=two_ways("q", "switch", amps=10), m=brushed).net("a", "power", "b:X.1", "f:A.1")
                if pole == "plus":
                    kit.net("v", "power", "f:B.1", "q:A.1").net("w", "power", "q:B.1", "m:PH.1").net("g", "ground", "b:X.2", "m:PH.2")
                else:
                    kit.net("v", "power", "f:B.1", "m:PH.1").net("w", "ground", "q:B.1", "m:PH.2").net("g", "ground", "b:X.2", "q:A.1")
                self.assertEqual([f["text"]["en"] for f in kit.of("supply_on_another_line")], [])
                self.assertEqual([f["text"]["en"] for f in kit.of("short_circuit")], [])


class TwoWaysOfAFuse(Told):
    """A holder of which two ways are between the same two lines: with two fuses, or with one and a second screw, it does not protect as what is written on it."""
    def make(self, second):
        holder = part("holder", "fuse", [pin("D.1", "power", "passive", None, 60, 30), pin("D.2", "power", "passive", None, 60, 10), pin("D.3", "power", "passive", None, 60, 10)], ("power", "D.1", "D.3"), ("power", "D.1", "D.2"), volts=(None, 32), amps=10)
        kit = Kit(b=battery(volts=(11, 12)), x=holder, l=board(volts=(6, 30), amps=2), m=board("m", volts=(6, 30), amps=2)).net("a", "power", "b:X.1", "x:D.1").net("g", "ground", "b:X.2", "l:J.2", "m:J.2")
        return kit.net("r", "power", "x:D.2", "x:D.3", "l:J.1", "m:J.1") if second else kit.net("r", "power", "x:D.2", "l:J.1").net("s", "power", "x:D.3", "m:J.1")

    def test_it_is_said(self):
        said = self.make(True).said("own_switch_in_parallel", "warning")
        for words in ("«x» has 2 of its ways between the same two lines", "x:D.1 to x:D.3", "x:D.1 to x:D.2"):
            self.assertIn(words, said)

    def test_each_one_for_its_own_line_is_right(self):
        self.quiet(self.make(False))


class AFuseAndItsWires(Told):
    """What the fuse lets through goes also by the thinnest of the wires after it, up to the next fuse, when there is a short circuit there."""
    def kit(self, awg, fuse=30, second=None):
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=fuse), l=board(amps=1)).net("a", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "l:J.2").wire("a", "b:X.1", "f:A.1", 10).wire("g", "b:X.2", "l:J.2", awg)
        if second:
            return kit.put("h", two_ways("h", "fuse", amps=second)).net("v", "power", "f:B.1", "h:A.1").net("w", "power", "h:B.1", "l:J.1").wire("v", "f:B.1", "h:A.1", 10).wire("w", "h:B.1", "l:J.1", awg)
        return kit.net("v", "power", "f:B.1", "l:J.1").wire("v", "f:B.1", "l:J.1", awg)

    def test_a_big_one_before_a_thin_wire(self):
        kit = self.kit(26)
        self.assertIn("«f» lets 30 A through, and the wire «w2» after it, with 26 AWG, is taken to stand 2.2 A in the open (PowerStream, assumed): in a short circuit there, or if what it feeds breaks, the wire may burn before the fuse blows", kit.said("too_much_current", "warning"))
        self.assertEqual(kit.codes("error"), set())

    def test_a_little_more_is_not_known(self):
        """20 A, and one of 20 AWG stands 11: one fuse for the robot and a thinner wire to each motor."""
        kit = self.kit(20, fuse=20)
        self.quiet(kit)
        self.assertIn("«f» lets through up to twice what some wire after it stands in the open", kit.said("not_checkable", "info"))
        self.assertIn("the wire may burn before the fuse blows", self.kit(20, fuse=23).said("too_much_current", "warning"))

    def test_what_is_right(self):
        self.quiet(self.kit(10))
        self.quiet(self.kit(26, fuse=2))
        self.assertNotIn("stands in the open", self.kit(26, fuse=2).said("not_checkable"))
        self.quiet(self.kit(26, second=2))                          # it has a smaller one of its own

    def test_with_the_diode_that_takes_what_a_motor_or_a_coil_gives_back(self):
        """It goes from the ground to the plus, and nothing gets to the wires by there."""
        for awg in (10, 26):
            with self.subTest(awg):
                kit = self.kit(awg).put("d", diode())
                for n, p in (("v", "d:K.1"), ("g", "d:A.1")):
                    next(x for x in kit.design["nets"] if x["id"] == n)["pins"].append(p)
                    kit.wire(n, "l:J.1" if n == "v" else "l:J.2", p, 10)
                if awg == 10:
                    self.quiet(kit)
                else:
                    self.assertIn("«f» lets 30 A through, and the wire «w2» after it, with 26 AWG", kit.said("too_much_current", "warning"))

    def by_diodes(self, fuses=(30, 5), first=26, bus=10, other="battery"):
        """Two supplies, each one with its fuse and its diode, on one line: `first` is the gauge after the first fuse, `bus`, that from the two diodes to what they feed."""
        small = two_ways("h", "fuse", amps=fuses[1]) if fuses[1] else None
        kit = Kit(b=battery(), p=supply(level=24, amps=5) if other == "supply" else battery("other"), f=two_ways("f", "fuse", amps=fuses[0]), d=diode(), e="diode", l=board(amps=1), **({"h": small} if small else {}))
        plus, minus = ("p:O.1", "p:O.2") if other == "supply" else ("p:X.1", "p:X.2")
        kit.net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "d:A.1").net("bus", "power", "d:K.1", "e:K.1", "l:J.1").net("g", "ground", "b:X.2", minus, "l:J.2")
        kit.wire("a", "b:X.1", "f:A.1", 10).wire("v", "f:B.1", "d:A.1", first).wire("bus", "d:K.1", "e:K.1", 10).wire("bus", "e:K.1", "l:J.1", bus).wire("g", "b:X.2", "l:J.2", 10).wire("g", minus, "l:J.2", 10)
        if small:
            return kit.net("m", "power", plus, "h:A.1").net("n", "power", "h:B.1", "e:A.1").wire("m", plus, "h:A.1", 10).wire("n", "h:B.1", "e:A.1", 10)
        return kit.net("m", "power", plus, "e:A.1").wire("m", plus, "e:A.1", 10)

    def test_two_supplies_by_diodes(self):
        """Nothing of the other one goes back by the diode of the first one: its wire is after its fuse alone."""
        said = self.by_diodes().said("too_much_current", "warning")
        self.assertIn("«f» lets 30 A through, and the wire «w1» after it, with 26 AWG", said)
        self.quiet(self.by_diodes(first=10))

    def test_what_two_of_them_let_through_goes_by_the_line_they_feed(self):
        said = self.by_diodes((30, 20), first=10, bus=18).said("too_much_current", "warning")
        self.assertIn("«f» and «h» let 50 A through between them, and the wire «w3» after them, with 18 AWG, is taken to stand 16 A", said)
        said = self.by_diodes((30, None), first=10, bus=18, other="supply").said("too_much_current", "warning")
        self.assertIn("«f» and the other supply of that line let 35 A through between them, and the wire «w3» after them", said)

    def test_the_wire_up_to_the_fuse_carries_the_same(self):
        kit = self.kit(10)
        next(w for w in kit.design["wires"] if w["net"] == "a")["awg"] = 26
        self.assertIn("«f» lets 30 A through, and the wire «w0» before it, with 26 AWG, is taken to stand 2.2 A in the open (PowerStream, assumed): in a short circuit after it", kit.said("too_much_current", "warning"))
        kit = self.kit(26)
        next(w for w in kit.design["wires"] if w["net"] == "a")["awg"] = 26
        self.assertEqual(len(kit.of("too_much_current")), 1)        # of one fuse, once
        self.assertIn("So it is with 1 more wire before it. Put one of 2.2 A or less where that wire begins", kit.said("too_much_current"))

    def test_two_wires_side_by_side(self):
        """What goes by there is shared by the two."""
        self.assertIn("«w2» after it, with 18 AWG", self.kit(18, fuse=40).said("too_much_current", "warning"))
        kit = self.kit(18, fuse=40).wire("v", "f:B.1", "l:J.1", 18)
        self.quiet(kit.wire("g", "b:X.2", "l:J.2", 18))
        self.assertIn("up to twice what some wire after it stands", kit.said("not_checkable", "info"))

    def test_one_that_does_not_say_how_much_it_lets_through(self):
        kit = self.kit(26, fuse=None)
        self.quiet(kit)
        self.assertIn("How much current «f» lets through before cutting is not known", kit.said("not_checkable", "info"))


class CalledAnotherThing(Told):
    """A part of the library that says that it is of another kind, joined by each of its lines: something is said of it or not, and the rules go on to the end."""
    def test_the_rules_do_not_fall(self):
        done = 0
        for name, p in library.parts().items():
            for kind in ("estop", "switch", "charger", "battery", "fuse", "distribution", "foc_driver"):
                it = {**copy.deepcopy(p), "id": "other", "kind": kind, "model": None, "electrical": {k: v for k, v in p["electrical"].items() if k not in ("efficiency", "linear", "max_charge_a")}}
                for k in it["links"]:
                    k.pop("position", None)
                kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), e=two_ways("e", "estop"), k=relay(both=False), l=mover(), x=it).net("a", "power", "b:X.1", "f:A.1")
                ways = [f"x:{q['id']}" for q in it["pins"] if q["type"] != "not_connected"][:12]
                lines = {"v": ["f:B.1", "e:A.1", "k:K.1", *ways[::3]], "w": ["e:B.1", "k:C.1", *ways[1::3]], "m": ["k:K.2", "l:J.1"], "g": ["b:X.2", "k:C.2", "l:J.2", *ways[2::3]]}
                for net, pins in lines.items():
                    kit.net(net, "ground" if net == "g" else "power", *pins)
                with self.subTest(name, kind=kind):
                    result = kit.check()
                    self.assertTrue(result["checked"])
                    self.assertEqual([t for f in result["findings"] for t in f["text"].values() if re.search(r", [:.,]|: [.,]|  |«»|\(\)", t)], [])      # an empty list in the middle of a sentence
                    done += 1
        self.assertGreater(done, 100)


class BackByTheGround(Told):
    """What a wire of ground between two hubs may carry: that of each load on its way back to each thing that may feed it, whatever else is on, and with batteries in series, in parallel or under the ground."""
    @staticmethod
    def hub(name):
        return part(name, "distribution", [pin(f"P.{i}", "ground", "passive", 0) for i in range(1, 9)], ("ground", *(f"P.{i}" for i in range(1, 9))), amps=50)

    def between(self, kit, near, far, thin, ways=1):
        """`near` on the first hub, `far` on the second one, and between the two, `ways` wires of this gauge."""
        kit.put("h1", self.hub("h1")).put("h2", self.hub("h2")).net("g", "ground", *near, *far, *(f"h{h}:P.{i}" for h in (1, 2) for i in range(1, 9)))
        for h, pins in ((1, near), (2, far)):
            for i, p in enumerate(pins, 1):
                kit.wire("g", p, f"h{h}:P.{i}", 10)
        for i in range(ways):
            kit.wire("g", f"h1:P.{8 - i}", f"h2:P.{8 - i}", thin)
        return kit

    def line(self, kit, net, first, *rest, awg=10):
        kit.net(net, "power", first, *rest)
        for p in rest:
            kit.wire(net, first, p, awg)
        return kit

    def one_by_one(self, make, amps="6.0 A"):
        """Told with 26 AWG, and quiet with 10, and with two thick ones, of which nobody knows how much goes by each."""
        said = make(26, 1).said("too_much_current", "error")
        self.assertIn(f"may carry {amps} and, with 26 AWG", said)
        self.assertNotIn("too_much_current", make(10, 1).codes())
        self.assertNotIn("too_much_current", make(10, 2).codes())
        self.assertIn(f"side by side, may come back {amps}, and in the open they take {'1.72' if amps < '5' else '4.4'} A between them all", make(30 if amps < "5" else 26, 2).said("too_much_current", "error"))

    def test_batteries_in_series(self):
        def make(thin, ways, cells=2):
            kit = Kit(m=board("motors", volts=(8, 40), amps=6), f=two_ways("fuse", "fuse"), **{f"b{i}": battery(f"b{i}", volts=(11, 12)) for i in range(cells)})
            for i in range(1, cells):
                self.line(kit, f"mid{i}", f"b{i - 1}:X.1", f"b{i}:X.2")
            self.line(kit, "a", f"b{cells - 1}:X.1", "f:A.1")
            return self.between(self.line(kit, "v", "f:B.1", "m:J.1"), ["b0:X.2"], ["m:J.2"], thin, ways)
        for cells in (1, 2, 3):
            with self.subTest(cells):
                self.one_by_one(lambda thin, ways: make(thin, ways, cells))

    def test_what_hangs_between_two_batteries(self):
        """It comes back to the middle of the two, and not to the minus of the lower one."""
        def make(thin, ways):
            kit = Kit(low=battery("low", volts=(11, 12)), top=battery("top", volts=(11, 12)), f=two_ways("fuse", "fuse"), g="fuse", m=board("motors", volts=(8, 14), amps=6), o=board("others", volts=(8, 14), amps=1))
            self.line(self.line(kit, "a", "top:X.1", "f:A.1"), "v", "f:B.1", "m:J.1")
            kit.net("n", "ground", "low:X.2", "o:J.2").wire("n", "low:X.2", "o:J.2", 10)
            kit = self.between(kit, ["low:X.1", "top:X.2", "g:A.1"], ["m:J.2"], thin, ways)
            return self.line(kit, "w", "g:B.1", "o:J.1")
        self.one_by_one(make)

    def test_two_supplies_by_diodes(self):
        """Both on the first hub; and the other one beside the load, where with the first one alone all of it goes by the wire."""
        for beside in (False, True):
            def make(thin, ways):
                diode = two_ways("diode", "distribution", amps=20)
                diode["links"][0]["one_way"] = True
                kit = Kit(b=battery("b", volts=(11, 12)), a=battery("a", volts=(11, 12)), f=two_ways("fuse", "fuse"), g="fuse", d=diode, e="diode", m=board("motors", volts=(8, 14), amps=6))
                for x, f, d in (("b", "f", "d"), ("a", "g", "e")):
                    self.line(self.line(kit, f"{x}1", f"{x}:X.1", f"{f}:A.1"), f"{x}2", f"{f}:B.1", f"{d}:A.1")
                kit.net("u", "power", "d:B.1", "e:B.1", "m:J.1").wire("u", "d:B.1", "m:J.1", 10).wire("u", "e:B.1", "m:J.1", 10)
                return self.between(kit, ["b:X.2"] if beside else ["b:X.2", "a:X.2"], ["m:J.2", "a:X.2"] if beside else ["m:J.2"], thin, ways)
            with self.subTest(beside=beside):
                self.one_by_one(make)

    def test_one_of_a_voltage_under_the_ground_somewhere_else(self):
        def make(thin, ways):
            neg = part("neg", "regulator", [pin("I.1", "power", "power_in", needed=True), pin("I.2", "ground", "power_in", 0, needed=True), pin("O.1", "power", "power_out", -5, None, 1)], volts=(6, 36), amps=1, efficiency=figure(0.9))
            amp = board("amp", pin("N.1", "power", "power_in", -5), volts=(8, 40), amps=0.1)
            kit = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), n=neg, o=amp, m=board("motors", volts=(8, 40), amps=6))
            self.line(self.line(self.line(kit, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "m:J.1", "n:I.1", "o:J.1"), "k", "n:O.1", "o:N.1")
            return self.between(kit, ["b:X.2", "n:I.2", "o:J.2"], ["m:J.2"], thin, ways)
        self.one_by_one(make)

    def test_two_that_go_against_each_other(self):
        """4 A one way and 4 A the other way: with one of the two off, those of the other one go by the wire."""
        def make(thin, ways):
            kit = Kit(b=battery("b", volts=(11, 12)), a=battery("a", volts=(5, 6)), f=two_ways("fuse", "fuse"), g="fuse", m=board("motors", volts=(8, 14), amps=4), s=board("servos", volts=(4, 7), amps=4))
            for x, f, load in (("b", "f", "m"), ("a", "g", "s")):
                self.line(self.line(kit, f"{x}1", f"{x}:X.1", f"{f}:A.1"), f"{x}2", f"{f}:B.1", f"{load}:J.1")
            return self.between(kit, ["b:X.2", "s:J.2"], ["a:X.2", "m:J.2"], thin, ways)
        self.one_by_one(make, "4.0 A")

    def test_what_gets_in_and_what_comes_out_of_a_regulator_go_together(self):
        """A board of 5 V beside the battery, and its regulator at the other side: 3 A of the board go to the regulator, and the 1.4 A that it takes for that come back by the same wire. They are never apart: 1.6 A go by it."""
        def make(thin, ways):
            kit = Kit(b=battery("b", volts=(12, 12)), f=two_ways("fuse", "fuse"), r=regulator(level=5, amps=5, efficiency=figure(0.9)), l=board(volts=(4, 6), amps=3))
            self.line(self.line(self.line(kit, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "r:I.1"), "five", "r:O.1", "l:J.1")
            return self.between(kit, ["b:X.2", "l:J.2"], ["r:I.2"], thin, ways)
        self.assertIn("may carry 1.6 A and, with 28 AWG", make(28, 1).said("too_much_current", "error"))
        self.assertNotIn("too_much_current", make(24, 1).codes())

    def test_a_chain_of_two_regulators(self):
        """What a board of 5 V takes goes back to its regulator, and what this one takes for it, to the battery: each wire has its own."""
        kit = Kit(b=battery("b", volts=(24, 24)), f=two_ways("fuse", "fuse"), r=regulator(level=5, amps=8, efficiency=figure(0.9)), l=board(volts=(4, 6), amps=6))
        self.line(self.line(self.line(kit, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "r:I.1"), "five", "r:O.1", "l:J.1")
        kit = self.between(kit, ["b:X.2"], ["r:I.2", "l:J.2"], 26, 1)
        self.assertNotIn("too_much_current", kit.codes())           # 6 A · 5 V / 24 V / 0.9 = 1.4 A, and not 6

    def test_both_regulators_of_a_chain_away_from_what_they_feed(self):
        """24 V to 12 and to 5: the 8 A of the servos go to the second one, and what each regulator takes, on wires of its own."""
        def make(thin, ways):
            kit = Kit(b=battery("b", volts=(24, 25)), f=two_ways("fuse", "fuse"), r=regulator(level=12, amps=10, efficiency=figure(0.9)), q=regulator(level=5, amps=10, efficiency=figure(0.9)), l=board(volts=(4, 6), amps=8))
            self.line(self.line(self.line(self.line(kit, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "r:I.1"), "w", "r:O.1", "q:I.1"), "five", "q:O.1", "l:J.1")
            return self.between(kit, ["b:X.2", "r:I.2", "q:I.2"], ["l:J.2"], thin, ways)
        self.one_by_one(make, "8.0 A")

    def test_through_a_plug_and_of_unlike_wires(self):
        """A plug in the ground, thick before it and thin after it; two wires side by side of which one alone is enough; and one of no known gauge."""
        def kit(first, *thin, plug=False):
            k = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), m=board("motors", volts=(8, 30), amps=8), h=self.hub("h1"), i=self.hub("h2"), **({"p": two_ways("plug", "connector", "ground")} if plug else {}))
            self.line(self.line(k, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "m:J.1").net("g", "ground", "b:X.2", "m:J.2", *(f"{h}:P.{n}" for h in "hi" for n in range(1, 9)), *(["p:A.1"] if plug else []))
            k.wire("g", "b:X.2", "h:P.1", 10).wire("g", "m:J.2", "i:P.1", 10)
            if plug:
                next(n for n in k.design["nets"] if n["id"] == "g")["pins"].append("p:B.1")
                return k.wire("g", "h:P.2", "p:A.1", first).wire("g", "p:B.1", "i:P.2", *thin)
            for n, awg in enumerate((first, *thin), 2):
                k.wire("g", f"h:P.{n}", f"i:P.{n}", awg)
            return k
        self.assertIn("may carry 8.0 A and, with 26 AWG", kit(10, 26, plug=True).said("too_much_current", "error"))
        self.assertEqual(kit(10, 26).of("too_much_current"), [])
        self.assertIn("The gauge of one wire is not known", kit(None).said("not_checkable"))

    def test_what_a_regulator_takes_for_what_hangs_behind_another_board(self):
        """The load hangs from a board that lets its supply through, and not from the regulator itself."""
        def make(thin, ways):
            hub = part("hub", "distribution", [pin("A.1", "power", "passive"), pin("B.1", "power", "passive")], ("power", "A.1", "B.1"), amps=50)
            kit = Kit(b=battery("b", volts=(12, 12)), f=two_ways("fuse", "fuse"), r=regulator(level=6, amps=10, efficiency=figure(1)), p=hub, l=board(volts=(4, 7), amps=8))
            self.line(self.line(self.line(self.line(kit, "a", "b:X.1", "f:A.1"), "v", "f:B.1", "r:I.1"), "five", "r:O.1", "p:A.1"), "six", "p:B.1", "l:J.1")
            return self.between(kit, ["b:X.2"], ["r:I.2", "l:J.2"], thin, ways)
        self.one_by_one(make, "4.0 A")


class OnTheWayOfTheGround(Told):
    """What is put in the minus: a plug, a fuse, a sensor of current. All that comes back goes by there, and it has its own limit, as in the plus."""
    def kit(self, what, awg=10):
        kit = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), t=what, l=board(volts=(6, 30), amps=8)).net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1")
        kit.net("g", "ground", "b:X.2", "t:A.1").net("h", "ground", "t:B.1", "l:J.2")
        return kit.wired(awg) if awg else kit

    def test_more_than_what_it_takes(self):
        """Drawn with its wires or without them, and whatever its two ends are called."""
        for kind in ("connector", "fuse", "distribution"):
            for function in ("ground", "power"):
                for awg in (10, None):
                    with self.subTest(kind, function=function, awg=awg):
                        self.assertIn("By «t», which is on the way of the ground, may come back 8.0 A, and it takes 2 A", self.kit(two_ways("t", kind, function, amps=2), awg).said("too_much_current", "error"))
                        self.quiet(self.kit(two_ways("t", kind, function, amps=10), awg))

    def test_a_diode_in_the_minus(self):
        for amps in (1, 20):
            d = two_ways("t", "distribution", "ground", amps=amps)
            d["links"][0].update(one_way=True, pins=["B.1", "A.1"])     # the current gets in by the end of the load
            for awg in (10, None):
                kit = self.kit(d, awg)
                with self.subTest(amps, awg=awg):
                    self.quiet(kit) if amps == 20 else self.assertIn("By «t», which is on the way of the ground, may come back 8.0 A, and it takes 1 A", kit.said("too_much_current", "error"))

    def test_a_sensor_with_the_ground_of_its_own_logic(self):
        """It is in the minus of the motors, and its own ground goes to the computer: the two are not one, and there is no ring. It lets the ground through: nobody is told to join it round the sensor."""
        def make(most):
            sensor = part("ina", "distribution", [pin("J.1", "power", "power_in", None, 5.5, needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("S.1", "power", "passive", None, 26, most), pin("S.2", "power", "passive", None, 26, most)],
                          ("power", "S.1", "S.2"), volts=(3, 5.5), amps=most)
            kit = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), r=regulator(), c=board("computer", pin("O.1", "power", "power_out", 3.3, None, 0.5), volts=(4, 6), amps=1), t=sensor, l=board(volts=(6, 30), amps=8))
            kit.net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1", "r:I.1").net("five", "power", "r:O.1", "c:J.1").net("three", "power", "c:O.1", "t:J.1").net("h", "ground", "t:S.2", "l:J.2")
            kit.net("g", "ground", "b:X.2", "t:S.1", "r:I.2", "c:J.2", "t:J.2")
            for net, a, z in (("a", "b:X.1", "f:A.1"), ("v", "f:B.1", "l:J.1"), ("v", "f:B.1", "r:I.1"), ("five", "r:O.1", "c:J.1"), ("three", "c:O.1", "t:J.1"), ("h", "l:J.2", "t:S.2"),
                              ("g", "b:X.2", "t:S.1"), ("g", "b:X.2", "r:I.2"), ("g", "r:I.2", "c:J.2"), ("g", "c:J.2", "t:J.2")):
                kit.wire(net, a, z, 10)
            return kit
        self.assertIn("«t», which is on the way of the ground, may come back 8.0 A, and it takes 3.2 A", make(3.2).said("too_much_current", "error"))
        self.quiet(make(20))
        self.assertEqual([f["text"]["en"] for f in make(20).findings if f["code"] == "ground_rings"], [])


class WhatIsLeft(Told):
    """Of a design with something taken off its line, what comes only of that is not a second fault."""
    def test_a_supply_that_only_the_rules_leave_with_nobody_to_feed(self):
        """A switch joins a battery and a supply; behind it, one load. Taken off, one of the two feeds nobody: nobody has drawn that."""
        def make(*more):
            kit = Kit(a=battery("a", volts=(11, 12)), b=battery("b", volts=(12, 13)), f=two_ways("fuse", "fuse"), g="fuse", s=two_ways("s", "switch"), l=board(volts=(6, 30), amps=2), z=battery("z", volts=(11, 12)))
            kit.net("a1", "power", "a:X.1", "f:A.1").net("b1", "power", "b:X.1", "g:A.1").net("u", "power", "f:B.1", "s:A.1").net("v", "power", "g:B.1", "s:B.1", "l:J.1")
            return kit.net("g", "ground", "a:X.2", "b:X.2", "l:J.2", "z:X.2")
        kit = make()
        self.assertIn("supplies_in_parallel", kit.codes())
        self.assertNotIn("«a» feeds nobody", kit.said("needed_pin_free"))
        self.assertIn("«z» feeds nobody", kit.said("needed_pin_free"))      # that one is so as it is drawn


    def test_a_diode_written_as_a_switch(self):
        """It neither opens nor closes: nothing is told to join a contact that it has not."""
        for loose in (False, True):
            diode = two_ways("diode", "switch", amps=20)
            diode["links"][0]["one_way"] = True
            kit = Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), d=diode, l=board(volts=(6, 30), amps=2)).net("a", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "l:J.2")
            kit = kit.net("u", "power", "f:B.1", "d:A.1", "l:J.1") if loose else kit.net("u", "power", "f:B.1", "d:A.1").net("v", "power", "d:B.1", "l:J.1")
            with self.subTest(loose=loose):
                self.quiet(kit)


class WhatIsRead(Told):
    """What is said is for a person: in what order, with what words, and which pin and where."""
    def test_what_to_do_first(self):
        """A plug the other way round, and a computer with too much voltage: the plug first, and it says so. With nothing else wrong there is no first."""
        for more in (False, True):
            kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), l=board("a"), pc=board("computer", volts=(4, 5.5) if more else (4, 30)))
            kit.net("m", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.2", "pc:J.1").net("g", "ground", "b:X.2", "l:J.1", "pc:J.2")
            errors = [f for f in kit.findings if f["level"] == "error"]
            with self.subTest(more):
                self.assertEqual([f["code"] for f in errors], ["short_circuit", "supply_out_of_range"][:1 + more])
                self.assertEqual([f["text"]["en"].startswith("Do this first: ") and f["text"]["es"].startswith("Haz esto primero: ") for f in errors], [more, False][:1 + more])

    def test_what_burns_goes_before_what_does_not_work(self):
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), l=board("a", pin("S.1", "gpio", "out", 3.3, 3.6)), pc=board("computer", pin("S.1", "gpio", "in", 3.3, 3.6), volts=(4, 5.5)), u=supply("usb", 5, 2, cuts_itself=True))
        kit.net("m", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "pc:J.1").net("g", "ground", "b:X.2", "pc:J.2").net("five", "power", "u:O.1", "l:J.1").net("h", "ground", "u:O.2", "l:J.2").net("s", "gpio", "l:S.1", "pc:S.1")
        self.assertEqual([f["code"] for f in kit.findings if f["level"] == "error"], ["supply_out_of_range", "no_common_ground"])

    def test_which_ground_and_where(self):
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), l=board("a", pin("S.1", "gpio", "out", 3.3, 3.6)), pc=board("computer", pin("S.1", "gpio", "in", 3.3, 3.6)), x="a", u=supply("usb", 5, 2, cuts_itself=True))
        kit.net("m", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "pc:J.1", "x:J.1").net("minus", "ground", "b:X.2", "pc:J.2", "x:J.2").net("five", "power", "u:O.1", "l:J.1").net("h", "ground", "u:O.2", "l:J.2").net("s", "gpio", "l:S.1", "pc:S.1")
        self.assertIn("Join its ground, l:J.2, to «minus»", kit.said("no_common_ground", "error"))

    def test_which_ground_of_an_isolated_one(self):
        """The bus is on one side of it and the computer on the other: the ground of the side of the bus, that is loose, and not the one that is joined, which would undo the isolation."""
        iso = part("iso", "can_transceiver", [pin("J.1", "power", "power_in", None, 5.5), pin("J.2", "ground", "power_in", 0), pin("B.1", "power", "power_in", None, 5.5), pin("B.2", "ground", "power_in", 0), pin("B.3", "can", "bidir", None, 40, role="canh")],
                   ("ground", "J.2", "K.2"), volts=(3, 5.5), amps=0.1)
        iso["pins"].append({**pin("K.2", "ground", "power_in", 0)})
        iso["connectors"].append({**iso["connectors"][0], "id": "K", "ways": 2, "at": [0, 30, 0]})
        iso["pins"].append(pin("K.1", "gpio", "in", 3.3, 5.5))
        iso["banks"][0]["left"] += ["K.1", "K.2"]
        kit = Kit(b=battery(volts=(5, 5)), i=iso, d=board("driver", pin("S.1", "can", "bidir", None, 40, role="canh")), l=board("logic"), u=supply("usb", 5, 2, cuts_itself=True))
        kit.net("v", "power", "b:X.1", "d:J.1", "i:B.1").net("bus", "ground", "b:X.2", "d:J.2").net("h", "can", "d:S.1", "i:B.3").net("five", "power", "u:O.1", "l:J.1", "i:J.1").net("logic", "ground", "u:O.2", "l:J.2", "i:J.2")
        self.assertIn("Join its ground, i:B.2, to «bus»", kit.said("no_common_ground", "error"))

    def test_a_bus_is_called_by_its_name(self):
        """The lines of a DYNAMIXEL of RS485 have the role of those of a USB, and it is no USB."""
        both_ = [{**pin("D.1", "rs485", "bidir", role="dp"), "name": "DATA+"}, {**pin("D.2", "rs485", "bidir", role="dm"), "name": "DATA-"}]
        kit = Kit(b=battery(volts=(12, 12)), f=two_ways("fuse", "fuse"), l=board("a", *both_), m="a").net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1", "m:J.1").net("g", "ground", "b:X.2", "l:J.2", "m:J.2").net("d", "rs485", "l:D.2", "m:D.2")
        self.assertIn("RS485 bus does not work without it", kit.said("needed_pin_free", "error"))
        self.assertNotIn("USB", kit.said("needed_pin_free"))

    def test_a_little_current_is_said_in_milliamperes(self):
        from talos_trabajadores.electronics.rules import ampere
        self.assertEqual([ampere(0.0036, True), ampere(0.04), ampere(0), ampere(0.1), ampere(2.25), ampere(2.2, True), ampere(125, True), ampere(1250, True)], ["3.6 mA", "40 mA", "0 A", "0.1 A", "2.2 A", "2.2 A", "125 A", "1250 A"])

    def test_no_word_of_the_file(self):
        """Nobody who has the board in front knows what `level_v` is: where each thing is written is in the README of the contract."""
        import ast, inspect
        from talos_trabajadores.electronics import rules
        tree = ast.parse(inspect.getsource(rules))
        docs = {n.body[0].value for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and isinstance(n.body[0], ast.Expr)}
        self.assertEqual([n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and "`" in n.value and n not in docs], [])


class InOnePositionAndNotInAnother(Told):
    def test_a_wire_that_is_taken_off_in_one_of_them(self):
        """With a lever in one place its supply goes beside another one, and is taken off to look at the rest; in the other place nobody has looked at the current of that wire. It is told, and nothing falls."""
        kit = Kit(b=battery(), l=board()).fed("l").wired()
        parts = {**{i: reading.part(copy.deepcopy(p), i) for i, p in kit.parts.items()}}
        design = reading.design(copy.deepcopy(kit.design), parts.get, "mine")
        less = {**design, "wires": design["wires"][1:]}
        whole, without = Circuit(design, parts), Circuit(less, parts)
        whole.open[("amps", design["wires"][0]["id"])] = True
        said = [f["text"]["en"] for f in rules.not_checkable(without, (whole,)) if any(a["id"] == design["wires"][0]["id"] for a in f["at"])]
        self.assertEqual(len(said), 1)
        self.assertIn("«v»", said[0])


class ToItsTransceiver(Told):
    """The TX of a CAN controller goes to the TX of its transceiver, and its RX to its RX: it is no serial port."""
    def kit(self, crossed=False, function="can", kinds=("can", "can")):
        a, b = kinds
        mcu = board("mcu", pin("S.1", a, "out", 3.3, 3.6, role="tx"), pin("S.2", a, "in", 3.3, 3.6, role="rx"), volts=(3, 5.5))
        tr = board("tr", pin("S.1", b, "in", 3.3, 3.6, role="tx"), pin("S.2", b, "out", 3.3, 3.6, role="rx"), kind="can_transceiver", volts=(3, 5.5))
        kit = Kit(b=battery(volts=(5, 5), amps=2), m=mcu, t=tr).net("v", "power", "b:X.1", "m:J.1", "t:J.1").net("g", "ground", "b:X.2", "m:J.2", "t:J.2")
        one, two = ("t:S.2", "t:S.1") if crossed else ("t:S.1", "t:S.2")
        return kit.net("tx", function, "m:S.1", one).net("rx", function, "m:S.2", two)

    def test_tx_with_tx(self):
        for function in ("can", "control", "gpio"):
            with self.subTest(function):
                self.assertEqual([f["text"]["en"] for f in self.kit(function=function).findings if f["code"] in ("uart_not_crossed", "bus_lines_crossed", "output_against_output")], [])

    def test_crossed(self):
        kit = self.kit(crossed=True)
        self.assertIn("the TX of a CAN controller goes to the TX of its transceiver, and its RX to its RX", kit.said("bus_lines_crossed", "error"))
        self.assertEqual(kit.codes("error", "warning"), {"bus_lines_crossed"})

    def test_a_serial_port_is_still_one(self):
        """Two that give, or that may: what takes on the TX of the other is another thing, and right (`test_which_way_each_pin_goes_is_its_type`)."""
        self.assertIn("change the two wires over at one end", self.serial("out", "in").said("output_against_output", "error"))
        self.assertIn("change the two wires over at one end", self.serial("bidir", "bidir").said("uart_not_crossed", "error"))


    def serial(self, tx="in", rx="out", crossed=False, kind="can_transceiver", line="uart"):
        """A module of RS485, of USB or of radio: its TXD is an input, or an output, by its type."""
        mcu = board("mcu", pin("S.1", "uart", "out", 3.3, 3.6, role="tx"), pin("S.2", "uart", "in", 3.3, 3.6, role="rx"), volts=(3, 5.5))
        mod = board("mod", pin("S.1", "uart", tx, 3.3, 3.6, role="tx"), pin("S.2", "uart", rx, 3.3, 3.6, role="rx"), kind=kind, volts=(3, 5.5))
        kit = Kit(b=battery(volts=(5, 5), amps=2), m=mcu, t=mod).net("v", "power", "b:X.1", "m:J.1", "t:J.1").net("g", "ground", "b:X.2", "m:J.2", "t:J.2")
        one, two = ("t:S.2", "t:S.1") if crossed else ("t:S.1", "t:S.2")
        return kit.net("tx", line, "m:S.1", one).net("rx", line, "m:S.2", two)

    def test_which_way_each_pin_goes_is_its_type(self):
        """What it is called is of whoever made it: some call their pins by what goes to them."""
        for line, kind in itertools.product(("uart", "control"), ("can_transceiver", "mcu_board")):
            with self.subTest(line, kind=kind):
                self.quiet(self.serial(kind=kind, line=line))                  # TX to the TXD that takes it
                self.quiet(self.serial("out", "in", True, kind=kind, line=line))
                self.assertIn("The outputs of «m» and «t» are joined on «tx»", self.serial(crossed=True, kind=kind, line=line).said("output_against_output", "error"))
                self.assertIn("The outputs of «m» and «t» are joined on «tx»", self.serial("out", "in", kind=kind, line=line).said("output_against_output", "error"))

    def test_two_that_take_and_nobody_gives(self):
        kit = Kit(b=battery(volts=(5, 5), amps=2), **{x: board(x, pin("S.1", "uart", "in", 3.3, 3.6, role="rx"), volts=(3, 5.5)) for x in ("m", "t")})
        kit.net("v", "power", "b:X.1", "m:J.1", "t:J.1").net("g", "ground", "b:X.2", "m:J.2", "t:J.2").net("rx", "uart", "m:S.1", "t:S.1")
        self.assertIn("«m» and «t» only listen: nobody talks", kit.said("uart_not_crossed", "error"))


class AnIsolatedInput(Told):
    """One whose way back is not called a ground: `IN+` and `IN-` on one plug, and its own supply and its ground on another one."""
    def kit(self, back="g", signal="control", own=True, more=()):
        opt = part("opt", "can_transceiver", [pin("I.1", signal, "in", None, 30), pin("I.2", signal, "passive"), pin("J.1", "power", "power_in", None, 5.5), pin("J.2", "ground", "power_in", 0), pin("J.3", "control", "open_drain")], volts=(3, 5.5), amps=0.01)
        k = relay(both=False, coil=("A1", "A2"))
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), s=two_ways("s", "switch"), k=k, l=board(), o=opt, cell=battery("small", volts=(5, 5), amps=2), c=board("computer", pin("L.1", "gpio", "bidir", 3.3, 5.5), volts=(4, 6)))
        lines = {"a": ["b:X.1", "f:A.1"], "v": ["f:B.1", "s:A.1", "k:K.1"], "w": ["k:K.2", "l:J.1"], "coil": ["s:B.1", "k:C.1", "o:I.1"], "g": ["b:X.2", "k:C.2", "l:J.2"], "five": ["cell:X.1", "c:J.1", "o:J.1"], "m": ["cell:X.2", "c:J.2", *(["o:J.2"] if own else [])]}
        if back:
            lines[back].append("o:I.2")
        for net, pins in lines.items():
            kit.net(net, "ground" if net in "gm" else "power", *pins)
        return kit.net("see", "gpio", "o:J.3", "c:L.1")

    def test_its_two_sides_have_each_one_its_ground(self):
        self.quiet(self.kit())

    def test_with_its_way_back_loose_or_on_the_other_side(self):
        self.assertIn("«o»", self.kit(back=None).said("no_common_ground", "error"))
        self.assertIn("«o»", self.kit(back="m").said("no_common_ground", "error"))


class ByAnotherLine(Told):
    def test_a_line_that_goes_round_by_another_one(self):
        """The ground goes on past a plug by a line of another name, and comes back to its own: no wire is missing, and what goes back by it is looked at."""
        plug, bar = two_ways("px", "connector", "ground"), part("bar", "distribution", [pin(f"W.{i}", "ground", "passive", 0) for i in (1, 2)], ("ground", "W.1", "W.2"))
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), x=plug, t=bar, l=board(amps=6)).net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "x:A.1", "t:W.2", "l:J.2").net("h", "ground", "x:B.1", "t:W.1")
        kit.wire("a", "b:X.1", "f:A.1", 12).wire("v", "f:B.1", "l:J.1", 12).wire("g", "b:X.2", "x:A.1", 28).wire("h", "x:B.1", "t:W.1", 28).wire("g", "t:W.2", "l:J.2", 12)
        self.assertEqual(kit.codes("error"), {"too_much_current"})
        self.assertEqual(kit.lit("too_much_current", "error"), {"w2", "w3"})


class FromOutside(Told):
    """A supply that comes by a plug, of which only its line says the voltage, with the ground of all."""
    def test_it_is_not_on_top_of_the_battery(self):
        d = part("d", "connector", [pin(p, "power", "passive", None, 45, 30) for p in ("D.1", "D.2", "D.3")], ("power", "D.1", "D.2", "one_way"), ("power", "D.3", "D.2", "one_way"), volts=(None, 45), amps=30)
        plug = part("j", "connector", [pin(f"{s}.{i}", "power" if i == 1 else "ground", "passive", None, 60, 30) for s in "AB" for i in (1, 2)], ("power", "A.1", "B.1"), ("ground", "A.2", "B.2"), volts=(None, 60), amps=30)
        kit = Kit(b=battery(volts=(18, 25.2)), f=two_ways("fuse", "fuse", max_v=32), h="fuse", j=plug, d=d, l=board(volts=(10, 30))).net("a", "power", "b:X.1", "f:A.1").net("u", "power", "f:B.1", "d:D.1")
        kit.net("ext", "power", "j:B.1", "h:A.1", volts=24).net("ex2", "power", "h:B.1", "d:D.3", volts=24).net("bus", "power", "d:D.2", "l:J.1").net("g", "ground", "b:X.2", "j:B.2", "l:J.2")
        self.quiet(kit)
        next(n for n in kit.design["nets"] if n["id"] == "ext")["voltage_v"] = next(n for n in kit.design["nets"] if n["id"] == "ex2")["voltage_v"] = 36
        kit.__dict__.pop("findings")
        self.assertIn("«h» gets 36 V and takes up to 32 V", kit.said("supply_out_of_range", "error"))
        self.assertIn("«l» gets", kit.said("supply_out_of_range", "error"))


class TwoWaysInsideOnePart(Told):
    def test_a_diode_that_its_own_part_goes_round(self):
        """A module with two ways in, one with a diode and another one without it, and the two that come out joined."""
        d = part("d", "connector", [pin(p, "power", "passive", None, 45, 30) for p in ("D.1", "D.2", "D.3")], ("power", "D.1", "D.3"), ("power", "D.1", "D.2", "one_way"), volts=(None, 45), amps=30)
        for wired in (False, True):
            kit = Kit(b=battery(), d=d, l=board()).net("v", "power", "b:X.1", "d:D.1").net("r", "power", "d:D.2", "d:D.3", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
            if wired:
                kit.wire("v", "b:X.1", "d:D.1", 10).wire("r", "d:D.2", "d:D.3", 10).wire("r", "d:D.2", "l:J.1", 10).wire("g", "b:X.2", "l:J.2", 10)
            with self.subTest(wired=wired):
                self.assertIn("«d» stops nothing: d:D.1 and d:D.3 are one line inside it, and «r» joins them to its other end, d:D.2. Take d:D.3 off «r»", kit.said("own_switch_in_parallel", "warning"))


class UnderTheGround(Told):
    """Two batteries with the ground in the middle: +12 and -12 V."""
    def kit(self, function="power", says=-12, minus="power", fuse=True, turned=False):
        low = battery("low", volts=(9, 12.6))
        next(p for p in low["pins"] if p["id"] == "X.2").update(function=minus, level_v=None if minus == "power" else 0)
        amp = board("amp", pin("V.1", "power", "power_in", -12, None, 1), volts=(8, 15))
        kit = Kit(b=battery(volts=(9, 12.6)), low=low, f=two_ways("fuse", "fuse"), a=amp, l=board(volts=(4, 30)), s=two_ways("s", "switch")).net("p", "power", "b:X.1", "f:A.1").net("p2", "power", "f:B.1", "a:J.1", "l:J.1")
        plus, down = ("low:X.2", "low:X.1") if turned else ("low:X.1", "low:X.2")
        if fuse:
            kit.put("h", "fuse").net("n1", function, down, "h:A.1", volts=says).net("n2", function, "h:B.1", "s:A.1", volts=says)
        else:
            kit.net("n1", function, down, "s:A.1", volts=says)
        return kit.net("n3", function, "s:B.1", "a:V.1", volts=says).net("g", "ground", "b:X.2", plus, "a:J.2", "l:J.2")

    def test_plus_and_minus(self):
        for how in (dict(), dict(says=None), dict(minus="ground"), dict(function="ground", says=None), dict(function="ground", says=None, minus="ground")):
            with self.subTest(how):
                kit = self.kit(**how)
                self.assertEqual([f["text"]["en"] for f in kit.findings if f["level"] != "info" and not (how.get("function") == "ground" and f["code"] == "supply_on_another_line" and f["level"] == "warning")], [])

    def test_with_no_fuse_in_the_one_of_below(self):
        kit = self.kit(fuse=False)
        kit.parts["low"]["electrical"]["cuts_itself"] = False
        self.assertIn("«low» feeds «a» with no fuse on the way", kit.said("too_much_current", "warning"))

    def test_the_one_of_below_the_other_way_round(self):
        for minus in ("ground", "power"):
            self.assertIn("«a» gets 9 to 12.6 V by «V.1», which is for -12 V, under its ground: it may be damaged. Swap the two wires of what gives it", self.kit(minus=minus, turned=True).said("supply_out_of_range", "error"))


class TheMinusOfABattery(Told):
    """Whoever writes the part of one that goes on top of another may call its minus `power`: it is still its minus."""
    def top(self, **minus):
        b = battery("top", volts=(18, 25.2))
        next(p for p in b["pins"] if p["id"] == "X.2").update(function="power", level_v=None, **minus)
        return b

    def kit(self, top, load=(5, 36)):
        kit = Kit(b=battery(volts=(18, 25.2)), t=top, f=two_ways("fuse", "fuse"), l=board(volts=load)).net("m", "power", "b:X.1", "t:X.2").net("v", "power", "t:X.1", "f:A.1")
        return kit.net("w", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")

    def test_the_two_add_up(self):
        said = self.kit(self.top()).said("supply_out_of_range", "error")
        self.assertIn("«l» gets 36 to 50.4 V and takes up to 36 V", said)
        self.assertEqual(said, self.kit(battery("top", volts=(18, 25.2))).said("supply_out_of_range", "error"))
        self.quiet(self.kit(self.top(), (30, 60)))

    def test_one_that_does_not_say_which_pole_is_which(self):
        kit = self.kit(self.top(type="power_out"), (30, 60))
        self.assertIn("Which pole of «t» is its minus its part does not say", kit.said("not_checkable"))


class SeveralGrounds(Told):
    """The grounds of a part that does not say which ones are joined are one, for all the rules."""
    def kit(self, said=False, joined=("Q.2", "J.2")):
        pwm = board("pwm", pin("Q.1", "power", "power_out", None, 6, 3), pin("Q.2", "ground", "passive", 0), pin("H.1", "ground", "passive", 0, needed=True), links=(*([("ground", "J.2", "Q.2", "H.1")] if said else []), ("power", "J.1", "Q.1")))
        lamp = board("lamp", volts=(3, 30))
        kit = Kit(b=battery(volts=(5, 5)), p=pwm, l=lamp).net("v", "power", "b:X.1", "p:J.1").net("o", "power", "p:Q.1", "l:J.1").net("g", "ground", "b:X.2", "p:J.2", "p:Q.2", "l:J.2")
        return kit.wire("v", "b:X.1", "p:J.1", 12).wire("o", "p:Q.1", "l:J.1", 12).wire("g", "b:X.2", "p:J.2", 12).wire("g", "p:Q.2", "l:J.2", 12)

    def test_no_wire_is_missing_and_no_pin_is_free(self):
        for said in (False, True):
            with self.subTest(said):
                self.quiet(self.kit(said))

    def test_two_that_it_leaves_apart(self):
        """An isolated one says which ones are joined: from one side to the other, a wire is missing."""
        kit = self.kit()
        kit.parts["pwm"]["links"].append({"id": "x", "function": "ground", "level_v": 0, "pins": ["J.2", "H.1"]})
        self.assertIn("«g» is missing wires", kit.said("net_not_wired", "error"))


class ADiodeInTheMinus(Told):
    """What it is in goes by the pins, and not by what its line is written as: against a battery the other way round, in the minus, in each pole, or a bridge."""
    def kit(self, how, minus="ground", ground="ground"):
        diodes = {"each": (("P.1", "P.2"), ("N.1", "N.2")), "minus": (("N.1", "N.2"),), "bridge": (("B.2", "B.1"), ("B.3", "B.1"), ("B.4", "B.2"), ("B.4", "B.3"))}[how]
        d = part("d", "connector", [pin(p, "power", "passive", None, 60, 30) for p in dict.fromkeys(p for pair in diodes for p in pair)], *(("power", a, b, "one_way") for a, b in diodes), volts=(None, 60), amps=30)
        kit = Kit(b=battery(), f=two_ways("fuse", "fuse"), d=d, l=board(), m="board").net("bat", "power", "b:X.1", "f:A.1")
        after, back, before = {"each": ("d:P.2", "d:N.1", "d:N.2"), "minus": ("f:B.1", "d:N.1", "d:N.2"), "bridge": ("d:B.1", "d:B.4", "d:B.3")}[how]
        kit.net("v", "power", *(["f:B.1", "l:J.1", "m:J.1"] if after == "f:B.1" else [after, "l:J.1", "m:J.1"]))
        if after != "f:B.1":
            kit.net("u", "power", "f:B.1", "d:P.1" if how == "each" else "d:B.2")
        return kit.net("g", ground, back, "l:J.2", "m:J.2").net("n", minus, "b:X.2", before)

    def test_it_is_right_whatever_its_line_is_written_as(self):
        for how in ("each", "minus", "bridge"):
            for minus, ground in (("ground", "ground"), ("power", "ground"), ("control", "ground"), ("ground", "power"), ("power", "power")):
                with self.subTest(how, minus=minus, ground=ground):
                    kit = self.kit(how, minus, ground)
                    self.assertEqual([f["text"]["en"] for f in kit.findings if f["level"] != "info" and f["code"] != "supply_on_another_line"], [])
                    self.assertEqual(kit.of("supply_on_another_line", "error"), [])

    def test_the_other_way_round(self):
        for minus in ("ground", "power"):
            kit = self.kit("minus", minus)
            for n in kit.design["nets"]:
                n["pins"] = [{"d:N.1": "d:N.2", "d:N.2": "d:N.1"}.get(p, p) for p in n["pins"]]
            self.assertIn("The diode of «d» is the other way round: the minus of «b» is on its anode", kit.said("no_supply", "error"), minus)


class Charging(Told):
    """What charges a battery is on its line on purpose: it is not a second supply. What it gives has to be of that battery."""
    def kit(self, full=16.8, amps=2, takes=5, by=("switch",), kind="charger", level=True, load=(10, 20), cells=(12, 16.8)):
        """A battery, a charger that hangs from it by these, and what the battery feeds, behind a lever that charges or feeds; or, with nothing in `by`, all of it on one line."""
        b = battery(volts=cells)
        if takes is not None:
            b["electrical"]["max_charge_a"] = figure(takes)
        ch = supply("ch", full if level else None, amps, kind=kind)
        kit = Kit(b=b, ch=ch, l=board(volts=load), f=two_ways("fuse", "fuse", amps=30)).net("bat", "power", "b:X.1", "f:A.1")
        if by == ("lever",):
            kit.put("s", lever()).net("com", "power", "f:B.1", "s:C1.1").net("run", "power", "s:A1.1", "l:J.1").net("charge", "power", "s:B1.1", "ch:O.1")
        else:
            last = "ch:O.1"
            for i, k in enumerate(by):
                kit.put(f"x{i}", two_ways(f"x{i}", k, amps=30)).net(f"c{i}", "power", last, f"x{i}:A.1")
                last = f"x{i}:B.1"
            kit.net("com", "power", "f:B.1", "l:J.1", last)
        return kit.net("g", "ground", "b:X.2", "ch:O.2", "l:J.2")

    def test_the_one_of_that_battery(self):
        for by in (("lever",), ("switch",), ("connector",)):
            with self.subTest(by):
                kit = self.kit(by=by)
                self.quiet(kit)
                self.assertNotIn("«ch»", kit.said("not_checkable"))

    def test_one_of_another_battery_is_an_error(self):
        for full, words in ((25.2, "«ch» ends the charge at 25.2 V, and «b» is full at 16.8 V: it goes on putting current into it once it is full, and it may burn"),
                            (12.6, "«ch» ends the charge at 12.6 V, and «b» is full at 16.8 V: it does not fill it, and while the battery has more than that, current goes from it into the charger")):
            for by in (("lever",), ("switch",)):
                with self.subTest(full, by=by):
                    said = self.kit(full=full, by=by, load=(10, 40)).said("supply_out_of_range", "error")
                    self.assertIn(words, said)
                    self.assertIn("Use the charger of that battery", said)
        self.quiet(self.kit(full=16.4))                             # one that stops a little before

    def test_with_more_current_than_it_takes(self):
        kit = self.kit(amps=10, takes=5)
        self.assertIn("«ch» puts up to 10 A into «b», which takes 5 A while it charges", kit.said("too_much_current", "error"))

    def test_a_figure_that_nobody_says_is_said(self):
        self.quiet(self.kit(takes=None))
        self.assertIn("With how much current «b» may be charged is not known", self.kit(takes=None).said("not_checkable"))
        kit = self.kit(level=False)
        self.quiet(kit)
        self.assertIn("At what voltage «ch» ends the charge is not known", kit.said("not_checkable"))
        self.assertIn("How much current «ch» gives is not known", self.kit(amps=None).said("not_checkable"))

    def test_what_there_is_on_the_way(self):
        """A plug, a fuse or a wire of less than what it gives, in the plus and in the minus."""
        self.assertIn("«ch» puts up to 40 A through «x0» and «f», which let 30 A through", self.kit(amps=40, takes=60).said("too_much_current", "error"))
        for thin in (("charge", "s:B1.1", "ch:O.1"), ("g", "b:X.2", "ch:O.2")):
            with self.subTest(thin):
                kit = self.kit(amps=10, takes=20, by=("lever",))
                for net, a, b in (("bat", "b:X.1", "f:A.1"), ("com", "f:B.1", "s:C1.1"), ("run", "s:A1.1", "l:J.1"), ("charge", "s:B1.1", "ch:O.1"), ("g", "b:X.2", "ch:O.2"), ("g", "b:X.2", "l:J.2")):
                    kit.wire(net, a, b, 26 if (net, a, b) == thin else 10)
                self.assertIn(f"The wire «w{3 if thin[0] == 'charge' else 4}» may carry 10.0 A", kit.said("too_much_current", "error"))

    def test_with_its_minus_loose(self):
        kit = self.kit()
        next(n for n in kit.design["nets"] if n["id"] == "g")["pins"].remove("ch:O.2")
        self.assertIn("«ch» does not share the ground with «b» and «l»", kit.said("no_common_ground", "error"))

    def test_with_the_battery_the_other_way_round(self):
        kit = self.kit()
        for n in kit.design["nets"]:
            n["pins"] = [{"b:X.1": "b:X.2", "b:X.2": "b:X.1"}.get(p, p) for p in n["pins"]]
        self.assertIn("«b»", kit.said("short_circuit", "error"))

    def test_by_a_diode(self):
        """One in the way of the charger, for the battery not to empty into it: it charges all the same."""
        def kit(full, a="A", k="K"):
            return Kit(b=battery(volts=(12, 16.8)), d=diode(), s=two_ways("s", "switch"), f=two_ways("fuse", "fuse"), l=board(volts=(10, 40)), ch=supply("ch", full, 2, kind="charger")).net("bat", "power", "b:X.1", "f:A.1").net(
                "v", "power", "f:B.1", "s:B.1", "l:J.1").net("w", "power", f"d:{k}.1", "s:A.1").net("c", "power", "ch:O.1", f"d:{a}.1").net("g", "ground", "b:X.2", "l:J.2", "ch:O.2")
        self.quiet(kit(16.8))
        self.assertIn("«ch» ends the charge at 25.2 V", kit(25.2).said("supply_out_of_range", "error"))
        self.assertIn("The diode of «d» is the other way round: «ch» feeds its cathode", kit(16.8, "K", "A").said("no_supply", "error"))

    def test_one_that_is_always_joined(self):
        """Nothing between the two takes it off: it goes on with the battery full, and it feeds the rest as well."""
        said = self.kit(by=()).said("supplies_in_parallel", "warning")
        self.assertIn("«ch» is always joined to «b»", said)
        self.assertEqual(self.kit(by=()).codes("error"), set())

    def test_one_that_gets_to_no_battery(self):
        kit = Kit(b=battery(), l=board(), d=diode(), ch=supply("ch", 24, 2, kind="charger")).net("v", "power", "b:X.1", "d:A.1").net("w", "power", "d:K.1", "l:J.1", "ch:O.1").net("g", "ground", "b:X.2", "l:J.2", "ch:O.2")
        self.assertIn("«ch» charges nothing", kit.said("needed_pin_free", "warning"))

    def test_two_batteries_one_on_the_other(self):
        """It is of the two together."""
        def kit(full):
            return Kit(b=battery(volts=(9, 12.6)), c="cell", s=two_ways("s", "switch"), l=board(volts=(15, 40)), ch=supply("ch", full, 2, kind="charger")).net("v", "power", "b:X.1", "l:J.1", "s:A.1").net("m", "power", "b:X.2", "c:X.1").net(
                "g", "ground", "c:X.2", "l:J.2", "ch:O.2").net("w", "power", "s:B.1", "ch:O.1")
        self.quiet(kit(25.2))
        self.assertIn("«b» and «c» are full at 25.2 V", kit(12.6).said("supply_out_of_range", "error"))

    def test_a_supply_that_does_not_say_that_it_is_one(self):
        said = self.kit(kind="regulator").said("supplies_in_parallel", "error")
        self.assertIn("If «ch» is the charger of «b», its part has to say that it is a charger", said)
        self.assertIn("With a diode in the battery it does not charge", said)

    def test_it_is_turned(self):
        kit = self.kit()
        for n in kit.design["nets"]:
            n["pins"] = [{"ch:O.1": "ch:O.2", "ch:O.2": "ch:O.1"}.get(p, p) for p in n["pins"]]
        self.assertIn("Swap the two wires of «ch»", kit.said("short_circuit", "error"))


if __name__ == "__main__":
    unittest.main()
