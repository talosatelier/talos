"""The doors of the fourth review of the rules, made without looking at them (26-12-2026): each one a small design that kept silent about a danger, or whose advice broke what was
right. Beside each wrong one, the right one that is like it, which is told nothing."""
import unittest

from .kit import Kit, battery, board, figure, motor, part, pin, regulator, two_ways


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


def relay(ident="relay", rest=None, names=("COM", "NO", "NC"), coil=("A1", "A2"), aux=False, both=True, amps=30):
    """A relay: `K.1` with `K.2` when its coil has voltage, and with `K.3`, if it has `both`, when it has not. `rest`: whether its part says which one is closed then. `aux`: one more contact, X.1 and X.2."""
    pins = [pin(f"K.{i}", "power", "passive", None, 60, amps) for i in range(1, 4 if both else 3)] + [pin("C.1", "power", "power_in", None, 60), pin("C.2", "ground", "power_in", 0)]
    pins += [pin(f"X.{i}", "control", "passive", None, 60, 5) for i in (1, 2)] if aux else []
    p = part(ident, "switch", pins, ("power", "K.1", "K.2"), *([("power", "K.1", "K.3")] if both else []), *([("control", "X.1", "X.2")] if aux else []), volts=(None, 60), amps=amps)
    for q in p["pins"]:
        q["name"] = {**{f"K.{i}": n for i, n in enumerate(names, 1)}, "C.1": coil[0], "C.2": coil[1], "X.1": "13", "X.2": "14"}[q["id"]]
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
        self.assertIn("If «ch» is the charger of «b», its part has to say so: its kind is `charger`", said)
        self.assertIn("With a diode in the battery it does not charge", said)

    def test_it_is_turned(self):
        kit = self.kit()
        for n in kit.design["nets"]:
            n["pins"] = [{"ch:O.1": "ch:O.2", "ch:O.2": "ch:O.1"}.get(p, p) for p in n["pins"]]
        self.assertIn("Swap the two wires of «ch»", kit.said("short_circuit", "error"))


if __name__ == "__main__":
    unittest.main()
