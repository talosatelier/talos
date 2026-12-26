"""The doors are looked for by a program, and not one by one: whatever is taken out of a design, turned round or written otherwise is said, or it is in a
short list with its reason. Whoever adds a rule or a part does not have to remember any of this."""
import collections
import copy
import unittest

from talos_trabajadores.electronics import examples, library, reading, rules
from talos_trabajadores.electronics.circuit import Circuit, tidy, tidy_part

from . import right
from .kit import Kit, battery, board

FUNCTIONS = ("power", "ground", "phase", "gpio", "analog", "pwm", "i2c", "spi", "uart", "can", "servo", "rs485", "usb", "control")


def said(findings):
    """(rule, level, what it is about) → what it lights up. How many figures are assumed changes with any of them, and says nothing of the one that is missing."""
    out = collections.defaultdict(set)
    for f in findings:
        text = "".join(c for c in f["text"]["en"] if not c.isdigit())
        if not text.startswith("Figures the rules have used"):
            out[f["code"], f["level"], text[:22] if f["code"] == "not_checkable" else ""] |= {(a["kind"], a["id"]) for a in f["at"]}
    return out


def new(before, after):
    return any(at - before.get(key, set()) for key, at in after.items())


class RightDesigns(unittest.TestCase):
    def test_none_of_them_is_told_that_it_is_wrong(self):
        self.assertGreaterEqual(len(right.RIGHT), 40)
        for name, make in right.RIGHT.items():
            with self.subTest(name):
                findings = make().findings
                self.assertEqual([f["text"]["en"] for f in findings if f["level"] != "info"], [])
                self.assertEqual(bool(findings), name in right.SAYS, [f["text"]["en"] for f in findings])

    def test_one_a_little_over_its_sheet_is_told_how_much(self):
        """A sensor «up to 5 V» on the 5.1 V of the supply of a Raspberry Pi."""
        kit = right.library_sensor_by_i2c()
        next(n for n in kit.design["nets"] if n["id"] == "v3")["pins"][0] = "pi:J8.2"
        for w in kit.design["wires"]:
            if w["from"] == "pi:J8.1":
                w["from"], w["path_mm"][0] = "pi:J8.2", kit.at("pi:J8.2")
        self.assertEqual([(f["code"], f["level"]) for f in kit.findings if f["level"] != "info"], [("level_too_high", "error"), ("supply_out_of_range", "warning")])
        self.assertIn("The pull-ups of «i» go to its supply, of 5.1 V", kit.said("level_too_high"))      # of the 3.3 V of that computer it is over too
        self.assertIn("2.0 %", kit.said("supply_out_of_range"))


class TheLibrary(unittest.TestCase):
    def supply_pins(self):
        for ident, part in library.parts().items():
            if part["kind"] != "battery":
                c = Circuit(tidy({"components": [{"id": "x", "part": ident, "settings": {}, "position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}], "nets": [], "wires": [], "cables": []}),
                            {ident: tidy_part(part)})
                for p in c.pin_of["x"]:
                    if c.pin[p]["function"] == "power" and p in c.outer and c.pin[p]["type"] != "not_connected":
                        yield ident, part, p.split(":")[1]

    def on(self, ident, way, *nets):
        kit = Kit(b=battery(volts=(900, 900)), x=ident, l=board("l", volts=(1, 1000), amps=0.1)).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
        for net, pin in nets:
            next(n for n in kit.design["nets"] if n["id"] == net)["pins"].append(f"x:{pin}")
        with_it = kit.wired(10)
        return with_it, {p for p in with_it.design["nets"][0]["pins"] + with_it.design["nets"][1]["pins"] if p == f"x:{way}"}

    def test_each_supply_pin_at_900_v(self):
        """However its part writes it: as one that takes, as one that gives, as both or as neither."""
        seen = 0
        for ident, part, way in self.supply_pins():
            ground = next((p["id"] for p in part["pins"] if p["function"] == "ground" and p["type"] != "not_connected" and not p["id"].startswith(tuple(f"{d['id']}." for d in part["devices"]))), None)
            kit, pins = self.on(ident, way, ("v", way), *([("g", ground)] if ground else []))
            with self.subTest(ident, way=way):
                self.assertTrue(any(pins & {a["id"] for a in f["at"]} for f in kit.findings if f["level"] == "error"), [f["text"]["en"] for f in kit.findings])
            seen += 1
        self.assertGreater(seen, 30)

    def test_each_supply_pin_on_the_ground_of_its_part(self):
        for ident, part, way in self.supply_pins():
            ground = next((p["id"] for p in part["pins"] if p["function"] == "ground" and p["type"] != "not_connected" and not p["id"].startswith(tuple(f"{d['id']}." for d in part["devices"]))), None)
            if ground is None:
                continue                                            # a fuse or a contact may be in the minus
            kit, pins = self.on(ident, way, ("g", way), ("g", ground))
            with self.subTest(ident, way=way):
                self.assertTrue(any(pins & {a["id"] for a in f["at"]} for f in kit.findings if f["level"] == "error"), [f["text"]["en"] for f in kit.findings])


class TheExample(unittest.TestCase):
    """One leg of the biped, which has a part of each kind, changed in one thing each time. Two things that are alike, such as the drivers of two joints, are one."""
    @classmethod
    def setUpClass(cls):
        whole = examples.design("foc_biped")
        gone = {c["id"] for c in whole["components"] if "_r" in c["id"][-2:] or "_r_" in c["id"]}
        wires = [w for w in whole["wires"] if not {w["from"].split(":")[0], w["to"].split(":")[0]} & gone]
        wired = {(w["net"], p) for w in wires for p in (w["from"], w["to"])}
        cls.design = {**whole, "components": [c for c in whole["components"] if c["id"] not in gone], "wires": wires,
                      "nets": [{**n, "pins": pins} for n in whole["nets"] if len(pins := [p for p in n["pins"] if (n["id"], p) in wired]) > 1]}
        cls.parts = {i: library.parts()[i] for i in {c["part"] for c in cls.design["components"]}}
        cls.kind = {c["id"]: c["part"] for c in cls.design["components"]}
        cls.before = cls.look(cls.design)

    @classmethod
    def look(cls, design, **parts):
        return said(rules.check(design, {**cls.parts, **{p["id"]: p for p in parts.values()}})["findings"])

    def like(self, *pins):
        return tuple(sorted({(self.kind[p.split(":")[0]], p.split(":")[1]) for p in pins}))

    def lines(self):
        """A line of each kind."""
        return {(n["function"], self.like(*n["pins"])): n for n in reversed(self.design["nets"])}.values()

    def without(self, net, *pins):
        """The design with these pins off this line, and without their wires; without pins, the whole line."""
        gone = set(pins or net["pins"])
        nets = [n if n is not net else {**n, "pins": [p for p in n["pins"] if p not in gone]} for n in self.design["nets"]]
        return {**self.design, "nets": [n for n in nets if n["pins"]], "wires": [w for w in self.design["wires"] if w["net"] != net["id"] or not {w["from"], w["to"]} & gone]}

    def test_the_leg_is_as_right_as_the_whole(self):
        self.assertGreater(len(self.lines()), 20)
        self.assertFalse([k for k in self.before if k[1] == "error"])

    def test_each_line_taken_out_whole(self):
        for net in self.lines():
            with self.subTest(net["id"]):
                self.assertTrue(new(self.before, self.look(self.without(net))))

    def test_each_contact_taken_off_its_line(self):
        tried = set()
        for net in self.design["nets"]:
            for p in net["pins"]:
                if (what := (net["function"], self.like(p), len(net["pins"]) > 2)) not in tried:
                    tried.add(what)
                    with self.subTest(net["id"], pin=p):
                        self.assertTrue(new(self.before, self.look(self.without(net, p))))
        self.assertGreater(len(tried), 40)

    def test_each_signal_taken_to_another_line(self):
        """One of each function, and the other lines of its own bus: it is an error, or somebody is told at least."""
        tried = set()
        for net in self.design["nets"]:
            for p in net["pins"] if net["function"] not in ("power", "ground") else ():
                for to in self.lines():
                    if to is net or (what := (self.like(p), to["function"], to["function"] != net["function"] or self.like(*to["pins"]))) in tried:
                        continue
                    tried.add(what)
                    without = self.without(net, p)
                    now = self.look({**without, "nets": [n if n["id"] != to["id"] else {**n, "pins": [*n["pins"], p]} for n in without["nets"]]})
                    with self.subTest(p, to=to["id"]):          # that it has no wires there is of this test
                        self.assertTrue(new(self.before, {k: at for k, at in now.items() if k[0] != "net_not_wired" and k[1] != "info"}))
        self.assertGreater(len(tried), 200)

    def test_two_contacts_of_one_part_changed_over(self):
        """As who puts them in the wrong hole of a plug does."""
        line, tried, silent = {p: n for n in self.design["nets"] for p in n["pins"]}, set(), set()
        for p, one in line.items():
            for q, other in line.items():
                if p >= q or p.split(":")[0] != q.split(":")[0] or one is other or (what := self.like(p, q)) in tried:
                    continue
                tried.add(what)
                over = {p: q, q: p}
                nets = [{**n, "pins": [over.get(x, x) for x in n["pins"]]} for n in self.design["nets"]]
                wires = [{**w, "from": over.get(w["from"], w["from"]), "to": over.get(w["to"], w["to"])} for w in self.design["wires"]]
                now = self.look({**self.design, "nets": nets, "wires": wires})      # where the wires end is of another rule
                if not new(self.before, {k: at for k, at in now.items() if k[1] != "info" and k[0] not in ("wire_off_its_contact", "bend_too_tight")}):
                    silent.add((*what, one["function"], other["function"]))
        self.assertGreater(len(tried), 60)
        kinds = {(a[0], *f) for a, _, *f in silent}
        self.assertEqual(kinds, self.MAY_CHANGE_OVER.keys(), silent)

    # (part, what the two lines are) → why nobody says it
    MAY_CHANGE_OVER = {**{(part, "phase", "phase"): "the motor turns the other way" for part in ("moteus-c1", "bldc-60")},
                       **{(part, f, f): "the two ends of a fuse or of a contact" for part, f in (("fuse-ato-5a", "power"), ("fuse-ato-30a", "power"), ("nkk-s821", "power"), ("nkk-s821", "control"), ("schneider-xb5as8442", "control"))},
                       ("mjpower-ss", "power", "power"): "they are one line inside", ("mjpower-ss", "control", "control"): "the two ends of what the stop opens"}

    # What it is written as may be changed without anybody saying it, since nothing depends on it: (what it is, what it is written as) → why
    MAY_BE = {**{("control", x): "the pins of that line only say 0 or 1, and their sheets give them no other use: they are what the program says" for x in ("gpio", "pwm", "analog")},
              ("i2c", "servo"): "the sheets of the two parts give those pins that other use, and which of the two it is, only whoever draws it knows"}

    def test_each_line_written_as_another_thing(self):
        """The rules go by the pins; and what whoever draws it wrote wrong, or did not know, is told."""
        silent = set()
        for net in self.lines():
            for function in FUNCTIONS:
                if function != net["function"] and not new(self.before, self.look({**self.design, "nets": [{**n, "function": function} if n is net else n for n in self.design["nets"]]})):
                    silent.add((net["function"], function))
        self.assertEqual(silent, self.MAY_BE.keys())

    def test_written_as_another_thing_nothing_stops_being_looked_at(self):
        """What was wrong goes on being said: a motor that takes 1 A, a sensor that takes 1 V and wires too thin."""
        bad = {"bldc-60": copy.deepcopy(self.parts["bldc-60"]), "moteus-c1": copy.deepcopy(self.parts["moteus-c1"])}
        for p in bad["bldc-60"]["pins"]:
            p["max_a"] = 1
        bad["moteus-c1"]["electrical"]["supply_max_v"]["value"] = 15
        for p in bad["moteus-c1"]["pins"]:                          # what the pin says goes before what the part does
            p["max_v"] = 15 if p["function"] == "power" and p["type"] != "power_out" and p["max_v"] else p["max_v"]
        before = {k: at for k, at in self.look(self.design, **{k.replace("-", "_"): p for k, p in bad.items()}).items() if k[1] == "error"}
        self.assertEqual({k[0] for k in before}, {"too_much_current", "supply_out_of_range"})
        for net in self.lines():
            if net["function"] in ("power", "ground", "phase"):
                for function in FUNCTIONS:
                    now = self.look({**self.design, "nets": [{**n, "function": function} if n is net else n for n in self.design["nets"]]}, **{k.replace("-", "_"): p for k, p in bad.items()})
                    with self.subTest(net["id"], function=function):
                        self.assertEqual({k: {a for a in at - now.get(k, set()) if a[0] == "component" or a[0] == "pin"} for k, at in before.items() if at - now.get(k, set())}.keys() - {("too_much_current", "error", "")}, set())
                        self.assertIn(("too_much_current", "error", ""), now)

    # Figures that some rule uses and that may be missing in silence: datum → why
    MAY_LACK = {
        "the link of its grounds": "the grounds of a part that says nothing of them are one, as the README says: of an isolated one, it is said if something hangs on it",
        "shared_limits": "the same: a part that does not say it is taken to give by each pin what this says",
        "max_a of a pin": "what a plug lets through, of which `not_checked` says that it is not looked at if its part does not say it",
        "typical_a": "what is looked at is the most it takes, and of the one that does not say it, that is said already",
        "can_termination": "the settings say how it is, and that counts whatever its part says",
        "i2c": "it is alone on its bus, where its address meets no other, and the computer has pull-ups of its own",
        "i2c_address": "it is the one its part leaves the factory with",
        "supply_max_v of a contact in a signal": "`not_checked` says that neither its voltage nor its current is looked at",
    }

    def figures(self):
        """(part, datum, the part without it) of each one: what is said twice, of the whole part and of its pins, or of two pins that are one line, is taken away at once."""
        used = collections.defaultdict(set)
        for n in self.design["nets"]:
            for p in n["pins"]:
                used[self.kind[p.split(":")[0]]].add(p.split(":")[1])
        for ident, part in self.parts.items():
            c = Circuit(tidy({"components": [{"id": "x", "part": ident, "settings": {}, "position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}], "nets": [], "wires": [], "cables": []}), {ident: tidy_part(part)})
            rail = {p.split(":")[1]: r for p, r in c.rail.items()}
            power = {p["id"] for p in part["pins"] if p["function"] == "power" or p["function"] == "control" and p["type"] in ("power_in", "passive", "bidir")}
            signal = {n["function"] for n in self.design["nets"] if any(self.kind[p.split(":")[0]] == ident for p in n["pins"])} == {"control"} and part["kind"] == "estop"
            nobody = {"value": None, "origin": "not_published", "note": "Taken away"}
            for key, twin in (("supply_min_v", None), ("supply_max_v", "max_v"), ("max_a", "max_a"), ("typical_a", None)):
                if part["electrical"][key]["value"] is not None:
                    bare = copy.deepcopy(part)
                    bare["electrical"][key] = nobody
                    bare["electrical"].pop("max_a_at", None) if key == "max_a" else None
                    for p in bare["pins"]:
                        if twin and (p["id"] in power or key == "max_a"):
                            p[twin] = None
                        if key.startswith("supply") and p["id"] in power and p["function"] == "power":
                            p["level_v"] = None                     # of what voltage it is stands for what it takes
                    yield ident, f"{key} of a contact in a signal" if signal and key == "supply_max_v" else key, bare
            for rails in {rail[p] for p in used[ident]}:
                for key in ("level_v", "max_v", "max_a", "role"):
                    pins = [p for p in part["pins"] if rail[p["id"]] == rails and p[key] is not None and p["function"] != "ground"]
                    if pins and not (key in ("level_v", "max_v") and (pins[0]["id"] in power or part["kind"] == "battery") and part["electrical"]["supply_max_v"]["value"] is not None):     # said of the whole part, too
                        bare = copy.deepcopy(part)
                        for p in bare["pins"]:
                            if rail[p["id"]] == rails:
                                p[key] = None
                                p["alternates"] = [] if key == "role" else p["alternates"]      # they say it too
                                if key in ("level_v", "max_v") and p["function"] not in ("power", "ground"):
                                    p["level_v"] = p["max_v"] = None        # of a signal, one stands for the other
                        yield ident, f"{key} of a pin", bare
            for key in ("can_termination", "i2c"):
                if part["electrical"].get(key):
                    yield ident, key, {**part, "electrical": {**{k: v for k, v in part["electrical"].items() if k != "can_termination_from"}, key: None}}
            for key in ("own_switches", "shared_limits"):
                if part.get(key):
                    yield ident, key, {k: v for k, v in part.items() if k != key}
            for i, link in enumerate(part["links"]):
                if len(used[ident] & set(link["pins"])) > 1:
                    yield ident, "the link of its grounds" if link["function"] == "ground" else "links", {**part, "links": part["links"][:i] + part["links"][i + 1:]}

    def test_each_figure_that_a_rule_uses_taken_away(self):
        silent, tried = collections.defaultdict(set), 0
        for ident, datum, bare in self.figures():
            now, tried = self.look(self.design, it=bare), tried + 1
            if not new(self.before, now):
                silent[datum].add(ident)
        self.assertGreater(tried, 80)
        self.assertEqual({k: v for k, v in silent.items() if k not in self.MAY_LACK}, {})
        for i, c in enumerate(self.design["components"]):
            for key in c["settings"]:
                bare = {**self.design, "components": [x if x is not c else {**c, "settings": {k: v for k, v in c["settings"].items() if k != key}} for x in self.design["components"]]}
                if not new(self.before, self.look(bare)):
                    silent[key].add(c["part"])
        self.assertEqual(silent.keys(), self.MAY_LACK.keys(), dict(silent))

    def test_the_gauge_of_each_wire(self):
        tried = {(w["awg"], self.like(w["from"], w["to"])): w for w in self.design["wires"]}
        for w in tried.values():
            with self.subTest(w["id"]):
                self.assertTrue(new(self.before, self.look({**self.design, "wires": [x if x is not w else {**x, "awg": None} for x in self.design["wires"]]})))
