"""The designs of the blind review: each wrong one is told of its fault and of nothing else, done what it is told it is right, and the right ones are told nothing. And what
that review did to the right ones, one thing at a time: each plug turned, each wire on the pin beside, each contact gone round… Nobody has to have thought of the design."""
import unittest

from talos_trabajadores.electronics import library, rules

from . import blind

SUPPLY = ("power", "ground")


def strong(kit):
    return [f for f in kit.check()["findings"] if f["level"] != "info"]


def lit(f):
    """What a finding points at: the parts, those of its pins among them, and the lines as `@line`."""
    return {f"@{a['id']}" if a["kind"] == "net" else a["kind"] if a["kind"] in ("wire", "cable") else a["id"].split(":")[0] for a in f["at"]}


def owner(p):
    return p.split(":")[0]


class Blind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.right = [d for d in blind.designs().values() if d.id[0] == "b"]
        cls.wrong = [d for d in blind.designs().values() if d.id[0] == "m"]

    def same(self, kit, says):
        """These errors and warnings, each one pointing at whom it has to, and no other one."""
        left = strong(kit)
        for level, code, *who in (x.split() for mark, x in says if mark == "!"):
            it = next((f for f in left if (f["level"], f["code"]) == (level, code) and set(who) <= lit(f)), None)
            self.assertIsNotNone(it, f"nobody says {level} {code} of {who}: {[(f['level'], f['code'], sorted(lit(f)), f['text']['en']) for f in left]}")
            left.remove(it)
        self.assertEqual([(f["level"], f["code"], f["text"]["en"]) for f in left], [])


class TheDesigns(Blind):
    def test_they_are_all_there(self):
        self.assertEqual((len(self.right), len(self.wrong)), (33, 74))

    def test_the_right_ones_are_told_nothing(self):
        known = 0
        for d in self.right:
            with self.subTest(d.id, what=d.title):
                self.same(d.kit(), [])
                known += len(d.kit().findings)
        self.assertLessEqual(known, 105)                            # what has not been checked in them: it was 126, and the 26 that helped nobody are gone

    def test_each_wrong_one_is_told_of_its_fault(self):
        for d in self.wrong:
            with self.subTest(d.id, what=d.title):
                self.assertTrue(d.says)
                kit = d.kit()
                self.same(kit, d.says)
                for mark, x in d.says:
                    if mark == "?":
                        self.assertTrue(any(set(x.split()) <= lit(f) for f in kit.findings if f["code"] == "not_checkable"), [f["text"]["en"] for f in kit.findings])
                    elif mark == "~":
                        self.assertTrue(any(x in t["en"] for t in rules.NOT_CHECKED), x)

    def test_done_what_they_are_told_they_are_right(self):
        done = 0
        for d in self.wrong:
            self.assertEqual(bool(d.fixes), any(mark == "!" for mark, _ in d.says), d.id)
            for mended in d.mended():
                with self.subTest(mended.id, what=d.title):
                    self.same(mended.kit(), mended.says)
                    done += 1
        self.assertGreater(done, 65)


class OneThingAtATime(Blind):
    """In the right ones. What is alike in two designs, such as the lead of a joint, is done once."""
    def setUp(self):
        self.done, self.quiet = set(), set()

    def part(self, kit, ident):
        name = next(c["part"] for c in kit.design["components"] if c["id"] == ident)
        return kit.parts.get(name) or library.parts()[name]

    def pins(self, kit):
        return {f"{c['id']}:{p['id']}": p for c in kit.design["components"] for p in self.part(kit, c["id"])["pins"]}

    def once(self, *key):
        new = key not in self.done
        self.done.add(key)
        return new

    def moved(self, d, go):
        """With what gets to one pin on another one."""
        kit = d.kit()
        for n in kit.design["nets"]:
            n["pins"] = [go.get(p, p) for p in n["pins"]]
        for w in kit.design["wires"]:
            w["from"], w["to"] = (go.get(w[end], w[end]) for end in ("from", "to"))
            w["path_mm"] = [kit.at(w["from"]), kit.at(w["to"])]
        return kit

    def off(self, kit, *wires):
        """Without these wires, nor the pins that no other one gets to."""
        gone = {w[end] for w in wires for end in ("from", "to")}
        kit.design["wires"] = [w for w in kit.design["wires"] if w["id"] not in {x["id"] for x in wires}]
        left = {(w["net"], w[end]) for w in kit.design["wires"] for end in ("from", "to")}
        for n in kit.design["nets"]:
            n["pins"] = [p for p in n["pins"] if p not in gone or (n["id"], p) in left]
        kit.design["nets"] = [n for n in kit.design["nets"] if n["pins"]]
        return kit

    def plugs(self):
        """(a design, a component, its pins, the ways of each plug of it with something joined, the line of each pin)."""
        for d in self.right:
            kit = d.kit()
            on = {p: n for n in kit.design["nets"] for p in n["pins"]}
            for c in kit.design["components"]:
                pins = {p["id"]: p for p in self.part(kit, c["id"])["pins"]}
                for plug in dict.fromkeys(w.rpartition(".")[0] for w in pins):
                    ways = [w for w in pins if w.rpartition(".")[0] == plug]
                    here = {w: on[f"{c['id']}:{w}"] for w in ways if f"{c['id']}:{w}" in on}
                    if here:
                        yield d, c, pins, plug, ways, here

    def changes(self, a, b):
        """Whether a supply or a ground gets to a pin that is not one, or the other way round."""
        return a["function"] != b["function"] and {a["function"], b["function"]} & set(SUPPLY)

    # What may be done without anybody saying anything: (the design, the part, …) → why
    BESIDE = {("b07", "a17-pico", "GND", "GP1"): "its other ground is joined, and a pin that a program moves may be on the ground",
              ("b16", "a17-pico", "GND", "GP1"): "the same",
              ("b10", "a17-pca9685", "GND", "OE"): "it is on with 0 V, and its other ground is joined"}
    OUT = {("b07", "ground"): "its boards have another ground, and how the current is shared among them is not looked at",
           ("b10", "ground"): "the same", ("b16", "ground"): "the same, and the diode of a coil", ("b29", "ground"): "the same",
           ("b25", "i2c"): "the level converter does not say which of its pins goes with which, and that is said"}
    NO_GROUND = {("b07", "a17-drv8833", "P"): "another ground of the same board, beside it, is joined", ("b07", "a17-pico", "J2"): "the same", ("b10", "a17-pca9685", "J1"): "the same"}

    def test_each_plug_turned_round(self):
        """Its supply on its ground is said as that, or as a short circuit, and never as something that nobody feeds: whoever joined it would join the plus to the minus."""
        for d, c, pins, plug, ways, here in self.plugs():
            go = {a: b for a, b in zip(ways, reversed(ways)) if a != b}
            if len(ways) < 3 or not any(a in here and self.changes(pins[a], pins[b]) for a, b in go.items()) or not self.once(c["part"], plug, *((w, n["function"]) for w, n in here.items())):
                continue
            with self.subTest(d.id, plug=f"{c['id']}:{plug}"):
                found = strong(self.moved(d, {f"{c['id']}:{a}": f"{c['id']}:{b}" for a, b in go.items()}))
                if not found and any(pins[a]["type"] == "power_in" for a in here):
                    self.quiet.add((c["part"], plug))
                if any({pins[a]["function"], pins[b]["function"]} == set(SUPPLY) and a in here and b in here for a, b in go.items()):
                    said = " ".join(f["text"]["en"] for f in found if not f["text"]["en"].startswith("With that put right"))
                    self.assertRegex(said, "other way round|turned round|changed over|changes its lines over|Short circuit|short circuit")
                    self.assertNotRegex(said, "which nothing gives voltage to")
        self.assertEqual(self.quiet, set())
        self.assertGreater(len(self.done), 30)

    def test_each_wire_on_the_pin_beside(self):
        for d, c, pins, plug, ways, here in self.plugs():
            for i, a in enumerate(ways):
                for b in (ways[j] for j in (i - 1, i + 1) if 0 <= j < len(ways) and a in here):
                    if self.changes(pins[a], pins[b]) and self.once(c["part"], a, b, here[a]["function"], b in here):
                        there = strong(self.moved(d, {f"{c['id']}:{a}": f"{c['id']}:{b}", f"{c['id']}:{b}": f"{c['id']}:{a}"}))
                        if not there:
                            self.quiet.add((d.id, c["part"], pins[a]["name"], pins[b]["name"]))
        self.assertLessEqual(self.quiet, set(self.BESIDE))
        self.assertGreater(len(self.done), 100)

    def test_each_wire_taken_out(self):
        for d in self.right:
            kit = d.kit()
            part, on = {c["id"]: c["part"] for c in kit.design["components"]}, {n["id"]: n for n in kit.design["nets"]}
            for w in kit.design["wires"]:
                ends = sorted((part[owner(w[end])], w[end].split(":")[1]) for end in ("from", "to"))
                if on[w["net"]]["function"] in ("gpio", "control", "pwm", "uart") or not self.once(*ends, len(on[w["net"]]["pins"]) > 2):
                    continue
                if not strong(self.off(d.kit(), w)):
                    self.quiet.add((d.id, on[w["net"]]["function"]))
        self.assertLessEqual(self.quiet, set(self.OUT))
        self.assertGreater(len(self.done), 150)

    def test_each_contact_gone_round(self):
        """By a wire from one end to the other: whatever it cuts, it does not."""
        for d in self.right:
            for c in d.kit().design["components"]:
                kit = d.kit()
                part, pins = self.part(kit, c["id"]), {p for n in kit.design["nets"] for p in n["pins"]}
                for link in part["links"] if part["kind"] in ("switch", "estop") else ():
                    ends = [f"{c['id']}:{w}" for w in link["pins"] if f"{c['id']}:{w}" in pins]
                    if len(ends) != 2 or not self.once(d.id, c["id"], link["id"]) or not kit.design["wires"]:
                        continue
                    kit = d.kit()
                    kit.wire(next(n["id"] for n in kit.design["nets"] if ends[0] in n["pins"]), *ends, 18)
                    kit.design["nets"] = [{**n, "pins": [*n["pins"], *([ends[1]] if n["id"] == kit.design["wires"][-1]["net"] else [])]} for n in kit.design["nets"]]
                    with self.subTest(d.id, contact=c["id"]):
                        said = {f["level"] for f in strong(kit) if f["code"] == "own_switch_in_parallel" and c["id"] in lit(f)}
                        self.assertEqual(said, {"error"} if part["kind"] == "estop" or c["id"] == "k" else {"warning"}, [f["text"]["en"] for f in strong(kit)])    # `k`: the stop opens its coil
        self.assertGreater(len(self.done), 12)

    def test_each_ground_of_a_supply_taken_out(self):
        """All those of the plug by which a part takes its plus."""
        for d, c, pins, plug, ways, here in self.plugs():
            plus = [w for w in here if pins[w]["function"] == "power" and pins[w]["type"] == "power_in"]
            minus = [f"{c['id']}:{w}" for w in here if pins[w]["function"] == "ground"]
            if not plus or not minus or not self.once(c["part"], plug, *here):
                continue
            kit = d.kit()
            found = strong(self.off(kit, *(w for w in kit.design["wires"] if {w["from"], w["to"]} & set(minus))))
            if not any(f["level"] == "error" for f in found):
                self.quiet.add((d.id, c["part"], plug))
        self.assertLessEqual(self.quiet, set(self.NO_GROUND))
        self.assertGreater(len(self.done), 30)
