"""The designs of the blind review: each wrong one is told of its fault and of nothing else, done what it is told it is right, and the right ones are told nothing. And what
that review did to the right ones, one thing at a time: each plug turned, each wire on the pin beside, each contact gone round… Nobody has to have thought of the design."""
import itertools
import random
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


class TheFourthReview(Blind):
    """The 250 designs of the fourth review, sealed by who drew them before looking at what the rules said, and the doors that were tried after: without the ones that were only another name for each thing."""
    @classmethod
    def setUpClass(cls):
        every = blind.designs("blind_designs_4.txt").values()
        cls.right, cls.wrong, cls.doors = ([d for d in every if d.id[0] == x] for x in "bmp")

    def told(self, d):
        kit = d.kit()
        self.same(kit, d.says)
        for mark, x in d.says:
            if mark == "?":
                self.assertTrue(any(set(x.split()) <= lit(f) for f in kit.findings if f["code"] == "not_checkable"), [f["text"]["en"] for f in kit.findings])

    def test_they_are_all_there(self):
        self.assertEqual((len(self.right), len(self.wrong), len(self.doors)), (43, 138, 19))

    def test_the_right_ones_are_told_nothing(self):
        """But one, of which the plugs of a board that does not say how much they give between them all are asked for more than the 3 A of one."""
        for d in self.right:
            with self.subTest(d.id, what=d.title):
                self.assertEqual(bool(d.says), d.id == "b08")
                self.told(d)

    def test_each_wrong_one_is_told_of_its_fault(self):
        for d in self.wrong:
            with self.subTest(d.id, what=d.title):
                self.assertTrue(d.says)
                self.told(d)

    def test_the_doors(self):
        for d in self.doors:
            with self.subTest(d.id, what=d.title):
                self.assertEqual(not d.says, d.id in ("p8", "p18", "p21", "p23"))
                self.told(d)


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

    def test_each_thing_on_the_way_gone_round(self):
        """The same with a fuse, a diode or a sensor of current: with a wire beside it, it is as if it were not there, and it is said of it by its name."""
        for d in self.right:
            for c in d.kit().design["components"]:
                kit = d.kit()
                part, on = self.part(kit, c["id"]), {p: n for n in kit.design["nets"] for p in n["pins"]}
                for link in part["links"] if part["kind"] in ("fuse", "connector", "distribution") else ():
                    ends = [f"{c['id']}:{w}" for w in link["pins"] if f"{c['id']}:{w}" in on]
                    if len(link["pins"]) != 2 or len(ends) != 2 or on[ends[0]]["function"] != "power" or not kit.design["wires"] or not self.once(d.id, c["id"], link["id"]):
                        continue
                    kit = d.kit()
                    kit.wire(on[ends[0]]["id"], *ends, 10)
                    next(n for n in kit.design["nets"] if n["id"] == on[ends[0]]["id"])["pins"].append(ends[1])
                    with self.subTest(d.id, part=c["id"]):
                        self.assertTrue(any(f["code"] == "own_switch_in_parallel" and c["id"] in lit(f) for f in strong(kit)), [f["text"]["en"] for f in strong(kit)])
        self.assertGreater(len(self.done), 30)

    def fed_by(self, kit, battery):
        """The supply pins that the plus of this one gets to, by the lines and by what the parts join inside, with every contact closed: it is not asked of the rules."""
        pins, near = self.pins(kit), {}
        for n in kit.design["nets"]:
            for p in n["pins"]:
                near.setdefault(p, []).extend(n["pins"])
        for c in kit.design["components"]:
            for link in self.part(kit, c["id"])["links"]:
                ways = [p for w in link["pins"] if (p := f"{c['id']}:{w}") in pins]     # and not those of what is soldered on its board
                for i, p in enumerate(ways if link["function"] == "power" else ()):
                    near.setdefault(p, []).extend(ways if not link.get("one_way") else ways[1:] if i == 0 else ())
        left = [p for p in pins if owner(p) == battery and pins[p]["function"] == "power"]
        for p in left:                                              # it grows as it is gone through
            left += [q for q in dict.fromkeys(near.get(p, ())) if q not in left]
        return [p for p in left if pins[p]["function"] == "power" and pins[p]["type"] == "power_in" and owner(p) != battery]

    def test_each_one_with_another_battery(self):
        """What takes less than the new one gives, or needs more, is told so, and what it is good for is not. How much each one takes is read here from its sheet."""
        batteries = [p for p in ({**library.parts(), **blind.parts()}).values() if p["kind"] == "battery" and p["electrical"]["supply_max_v"]["value"] is not None and sorted(x["function"] for x in p["pins"]) == ["ground", "power"]]
        told = right = 0
        for d in self.right:
            cells = [c for c in d.kit().design["components"] if self.part(d.kit(), c["id"])["kind"] == "battery"]
            for new in batteries if len(cells) == 1 else ():
                kit, x = d.kit(), cells[0]["id"]
                old = {p["function"]: p["id"] for p in self.part(kit, x)["pins"]}
                if new["id"] == cells[0]["part"] or not self.once(d.id, new["id"]):
                    continue
                kit.parts[new["id"]] = new
                next(c for c in kit.design["components"] if c["id"] == x)["part"] = new["id"]
                go = {f"{x}:{old[p['function']]}": f"{x}:{p['id']}" for p in new["pins"]}
                for n in kit.design["nets"]:
                    n["pins"] = [go.get(p, p) for p in n["pins"]]
                for w in kit.design["wires"]:
                    w["from"], w["to"] = (go.get(w[end], w[end]) for end in ("from", "to"))
                    w["path_mm"] = [kit.at(w["from"]), kit.at(w["to"])]
                least, most = (new["electrical"][k]["value"] for k in ("supply_min_v", "supply_max_v"))
                found = [f for f in strong(kit) if f["code"] in ("supply_out_of_range", "supply_on_another_line")]
                for p in self.fed_by(kit, x):
                    its, pin = self.part(kit, owner(p))["electrical"], self.pins(kit)[p]
                    takes, needs = [v for v in (pin["max_v"], its["supply_max_v"]["value"]) if v is not None], its["supply_min_v"]["value"]
                    said = [f for f in found if owner(p) in lit(f)]
                    with self.subTest(d.id, battery=new["id"], pin=p):
                        if takes and most > max(takes) or needs is not None and most < needs:
                            self.assertTrue(said, f"{most} V, and it takes {takes} and needs {needs}")
                            told += 1
                        elif takes and most <= min(takes) and needs is not None and least >= needs:
                            self.assertEqual([f["text"]["en"] for f in said], [])
                            right += 1
        self.assertGreater(told, 100)
        self.assertGreater(right, 60)

    # What a wire that joins two lines puts right of itself: what was not joined is joined
    MENDED = ("no_common_ground", "no_supply")

    def test_one_more_wire_hides_nothing(self):
        """In the wrong ones: with a wire between two of its supplies, or two of its grounds, what is no longer said has another one in its place that is of that wire, or says by its name what cannot be looked at any more."""
        gone = 0
        for d in self.wrong:
            nets, r = {n["id"]: n for n in d.kit().design["nets"]}, random.Random(d.id)
            pairs = [(a, b) for f in SUPPLY for a, b in itertools.combinations([n["id"] for n in nets.values() if n["function"] == f], 2)]
            on, base = {p: n["id"] for n in nets.values() for p in n["pins"]}, d.kit()
            sides = {frozenset(on.get(f"{c['id']}:{w}") for w in link["pins"]) for c in base.design["components"] for part in [self.part(base, c["id"])] if part["kind"] in ("fuse", "connector", "distribution") for link in part["links"]}
            first = [pair for pair in pairs if frozenset(pair) in sides]     # what a fuse or a sensor has at its two ends, always; and some of the others
            before = base.check()["findings"]
            for one, other in [*first, *r.sample(pairs, min(len(pairs), self.WIRES))] if base.design["wires"] else ():
                a, b, kit = r.choice(nets[one]["pins"]), r.choice(nets[other]["pins"]), d.kit()
                if a in nets[other]["pins"] or b in nets[one]["pins"]:
                    continue
                joined = next(n for n in kit.design["nets"] if n["id"] == one)
                joined["pins"] += [p for p in nets[other]["pins"] if p not in joined["pins"]]
                joined["voltage_v"] = None
                kit.design["nets"] = [n for n in kit.design["nets"] if n["id"] != other]
                for w in kit.design["wires"]:
                    w["net"] = one if w["net"] == other else w["net"]
                kit.wire(one, a, b, 14)
                after = kit.check()["findings"]
                new = [f for f in after if f["text"]["en"] not in {g["text"]["en"] for g in before}]
                its, line = {a, b, one, kit.design["wires"][-1]["id"]}, {w["id"]: w["net"] for w in kit.design["wires"]}
                mine = [f for f in new if its & {x["id"] for x in f["at"]}]
                for f in (f for f in before if f["level"] != "info"):
                    who = {x for x in lit(f) if x[0] != "@" and x not in ("wire", "cable")} or lit(f)
                    if any(g["code"] == f["code"] and who & lit(g) for g in after if g["level"] != "info"):
                        continue
                    gone += 1
                    who = who - {"wire"} | {f"@{line[x['id']]}" for x in f["at"] if x["kind"] == "wire"}     # of a wire, what is not known is said of its line
                    if f["code"] not in self.MENDED:
                        with self.subTest(d.id, wire=(a, b), gone=f["text"]["en"]):
                            self.assertTrue(any(g["level"] != "info" for g in mine) or any(g["code"] == "not_checkable" and who & lit(g) for g in new), [g["text"]["en"] for g in new])
        self.assertGreater(gone, 5)

    WIRES = 2                                                       # for each design, besides those; with all of them it takes a minute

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
