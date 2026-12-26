"""Two faults at once: what is wrong in a design is said, though something else is said, and put right, before it. What the rules say of it as it is drawn is never lost with nobody knowing why."""
import itertools
import unittest

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.electronics import library, reading, rules
from talos_trabajadores.electronics.circuit import tidy, tidy_part
from talos_trabajadores.electronics.rules import owner

from .kit import Kit, battery, board, driver, figure, motor, pin, regulator, two_ways


def line(kit, ident):
    return next(n for n in kit.design["nets"] if n["id"] == ident)


def wire(kit, a, b):
    return next(w for w in kit.design["wires"] if {w["from"], w["to"]} == {a, b})


def limit(kit, ident, amps):
    """What a part gives, lets through or takes, whole and by each of its pins of a supply or a phase."""
    kit.parts[ident]["electrical"]["max_a"] = figure(amps)
    for p in kit.parts[ident]["pins"]:
        if p["max_a"] is not None:
            p["max_a"] = amps


def swap(kit, *pairs):
    other = {a: b for pair in pairs for a, b in (pair, pair[::-1])}
    for n in kit.design["nets"]:
        n["pins"] = [other.get(p, p) for p in n["pins"]]
    for w in kit.design["wires"]:
        w["from"], w["to"] = other.get(w["from"], w["from"]), other.get(w["to"], w["to"])


def join(kit, net, *pins, awg=12):
    """More pins on a line, each one with a wire from the first one that is there."""
    first = line(kit, net)["pins"][0]
    line(kit, net)["pins"] += pins
    for p in pins:
        kit.wire(net, first, p, awg)


def cut(kit, pin):
    for n in kit.design["nets"]:
        n["pins"] = [p for p in n["pins"] if p != pin]
    kit.design["wires"] = [w for w in kit.design["wires"] if pin not in (w["from"], w["to"])]


def robot():
    """A battery with its fuse and its switch; from there, a regulator that feeds a computer, and by the emergency stop, the driver of a motor. The two talk by CAN."""
    can = [pin("C.1", "can", "bidir", 3.3, 58, role="canh"), pin("C.2", "can", "bidir", 3.3, 58, role="canl")]

    kit = Kit(b=battery("cell", volts=(21, 25.2), amps=60, cuts=False), f=two_ways("fuse", "fuse", amps=30), s=two_ways("switch", "switch", amps=40), q=two_ways("stop", "estop", amps=40),
              r=regulator("buck", level=5, amps=5, volts=(7, 36), efficiency=figure(0.9)), c=board("computer", *can, kind="sbc", volts=(4.75, 5.25), amps=2.5, termination="fixed"),
              d=board("driver", *can, pin("C.3", "ground", "passive", 0), *(pin(f"X{i}.1", "phase", "out", None, None, 20) for i in (1, 2, 3)), kind="foc_driver", volts=(10, 44), amps=8, termination="fixed", links=(("ground", "J.2", "C.3"),)), m=motor(amps=20))
    kit.net("bat", "power", "b:X.1", "f:A.1").net("fused", "power", "f:B.1", "s:A.1").net("on", "power", "s:B.1", "r:I.1", "q:A.1").net("motors", "power", "q:B.1", "d:J.1").net("five", "power", "r:O.1", "c:J.1")
    kit.net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "d:J.2", "c:J.2").net("h", "can", "c:C.1", "d:C.1").net("l", "can", "c:C.2", "d:C.2")
    for i in (1, 2, 3):
        kit.net(f"p{i}", "phase", f"d:X{i}.1", f"m:PH.{i}")
    return kit.wired(12)


def another(kit, net, fused=True):
    """A second battery on a line, with its fuse or with none."""
    kit.put("a", battery("other", volts=(21, 25.2), amps=60, cuts=False))
    if fused:
        kit.put("i", two_ways("spare", "fuse", amps=30)).net("ab", "power", "a:X.1", "i:A.1").wire("ab", "a:X.1", "i:A.1", 12)
    join(kit, net, "i:B.1" if fused else "a:X.1")
    join(kit, "g", "a:X.2")


def no_fuse(kit):
    start = next(p for p in line(kit, "bat")["pins"] if owner(p) == "b")
    for p in ("f:A.1", "f:B.1"):
        cut(kit, p)
    kit.design["components"] = [c for c in kit.design["components"] if c["id"] != "f"]
    kit.design["nets"].remove(line(kit, "fused"))
    line(kit, "bat")["pins"].append("s:A.1")
    kit.wire("bat", start, "s:A.1", 12)


def by_its_signals(kit):
    """The minus of the driver has no wire, and what it takes goes back by a thin one, that of the ground of its signals."""
    cut(kit, "d:J.2")
    join(kit, "g", "d:C.3", awg=26)


# What is put right, in a copy, before the rest is looked at
FIRST = {
    "another battery on the line": lambda k: another(k, "on"),
    "another battery after the stop": lambda k: another(k, "motors"),
    "another battery on the 5 V": lambda k: another(k, "five"),
    "another battery with no fuse": lambda k: another(k, "on", fused=False),
    "the battery the other way round": lambda k: swap(k, ("b:X.1", "b:X.2")),
    "the driver the other way round": lambda k: swap(k, ("d:J.1", "d:J.2")),
    "the regulator the other way round": lambda k: swap(k, ("r:I.1", "r:I.2")),
    "its output the other way round": lambda k: swap(k, ("r:O.1", "r:O.2")),
    "a ground on the plus": lambda k: (cut(k, "r:O.2"), join(k, "on", "r:O.2")),
    "the bus crossed": lambda k: swap(k, ("d:C.1", "d:C.2")),
}
# What that does not cause: (what is done, the code, whom it has to point at)
DANGERS = {
    "no fuse": (no_fuse, "too_much_current", "b"),
    "a fuse of 200 A": (lambda k: limit(k, "fuse", 200), "too_much_current", "f"),
    "a battery of 5 A": (lambda k: limit(k, "cell", 5), "too_much_current", "b"),
    "a regulator of 1 A": (lambda k: limit(k, "buck", 1), "too_much_current", "r"),
    "a switch of 2 A": (lambda k: limit(k, "switch", 2), "breaks_too_much", "s"),
    "a stop of 2 A": (lambda k: limit(k, "stop", 2), "breaks_too_much", "q"),
    "a thin wire to the driver": (lambda k: wire(k, "q:B.1", next(p for p in line(k, "motors")["pins"] if owner(p) == "d")).update(awg=28), "too_much_current", "wire"),
    "a thin wire of its minus": (lambda k: next(w for w in k.design["wires"] if w["net"] == "g" and "d:J.2" in (w["from"], w["to"])).update(awg=28), "too_much_current", "wire"),
    "its minus with no wire": (lambda k: cut(k, "d:J.2"), "needed_pin_free", "d"),
    "its minus loose, and that of its signals not": (by_its_signals, "needed_pin_free", "d"),
    "a motor of 5 A": (lambda k: limit(k, "mot", 5), "too_much_current", "m"),
}


def numbered(kit):
    for i, w in enumerate(kit.design["wires"]):                     # some have been taken off, and others put
        w["id"] = f"w{i}"
    return kit


def told(kit):
    """[(code, whom it points at)] of the errors and the warnings."""
    return [(f["code"], {a["kind"] if a["kind"] == "wire" else owner(a["id"]) for a in f["at"]}) for f in numbered(kit).check()["findings"] if f["level"] != "info"]


class TheSecondOneIsSaid(unittest.TestCase):
    def test_the_design_is_right(self):
        self.assertEqual(told(robot()), [])

    def test_each_one_alone(self):
        for name, do in FIRST.items():
            with self.subTest(name):
                kit = robot()
                do(kit)
                self.assertTrue({"short_circuit", "supplies_in_parallel", "bus_lines_crossed"} & numbered(kit).codes())

    def test_each_danger_with_each_of_them(self):
        for (first, do), (danger, (also, code, who)) in itertools.product((("nothing else", lambda k: None), *FIRST.items()), DANGERS.items()):
            with self.subTest(danger, beside=first):
                kit = robot()
                also(kit)                                           # it goes by the pins of the right design
                do(kit)
                self.assertTrue(any(code == c and who in lit for c, lit in told(kit)), told(kit))


class NothingIsLostInSilence(unittest.TestCase):
    """What the rules say of the design as it is drawn is said, or it is known of which fault, that is said, it comes."""
    def looked(self, kit):
        parts = {i: tidy_part(reading.part(p, i)) for i, p in kit.parts.items()}
        return rules._looked(tidy(reading.design(kit.design, lambda i: parts.get(i) or library.parts().get(i), "mine")), parts)

    def test_of_two_at_once(self):
        lost = 0
        every = {**FIRST, **{name: do for name, (do, *_) in DANGERS.items()}}
        for (a, one), (b, other) in itertools.combinations(every.items(), 2):
            kit = robot()
            try:
                other(kit)
                one(kit)
                c, right, out = self.looked(numbered(kit))
            except (StopIteration, Fallo):                  # the two are of the same place
                continue
            with self.subTest(a, beside=b):
                said, causes = [(code, rules._skeleton(text["en"].partition(" is the one that is left: ")[2] or text["en"]), {i for kind, i in lit if kind != "net"}) for code, _, text, lit, *_ in out], {text["en"] for _, _, text, *_ in out}
                for code, level, look in rules.ALL:
                    if code in ("not_checkable", *rules.AS_DRAWN):
                        continue
                    for f in look(c):
                        who = {x["id"] for x in f["at"] if x["kind"] != "net"}
                        if (f["level"] or level) == "info" or any(code == c_ and rules._skeleton(f["text"]["en"]) == text and (who & lit or not who) for c_, text, lit in said):
                            continue
                        why = [cause["en"] for c_, text, cause in right.silent if c_ == code and text["en"] == f["text"]["en"]]
                        self.assertTrue(why, f["text"]["en"])
                        self.assertLessEqual(set(why), causes)      # and that one is said
                        lost += 1
        self.assertGreater(lost, 50)                                # it is not that nothing is put right


if __name__ == "__main__":
    unittest.main()
