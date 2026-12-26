"""The doors of the fourth review of the rules, made without looking at them (26-12-2026): each one a small design that kept silent about a danger, or whose advice broke what was
right. Beside each wrong one, the right one that is like it, which is told nothing."""
import unittest

from .kit import Kit, battery, board, motor, part, pin, regulator, two_ways


def supply(ident="mains", level=24, amps=6, kind="regulator", **more):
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


if __name__ == "__main__":
    unittest.main()
