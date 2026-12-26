"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from .harness import contact, measure
from .volts import Volts, in_order, plus, widest

SIGNALS = ("gpio", "pwm", "i2c", "spi", "uart", "servo", "control")   # lines whose voltage is that of a 1
CONTACTS = ("switch", "estop")                                      # those that open: what they join is not always joined
SERIAL = ("uart", "servo", "rs485")                                  # a servo of a bus talks by a serial port
COMPUTERS = ("mcu_board", "sbc")
PROGRAMMED = (*COMPUTERS, "foc_driver")                             # whoever uses them writes what their pins do
ROLES = {"can": ("canh", "canl"), "i2c": ("sda", "scl"), "usb": ("dp", "dm"), "spi": ("sck", "mosi", "miso", "cs"), "uart": ("tx", "rx"), "rs485": ("a", "b", "d+", "d-")}      # the lines of each bus
USES = {"can": {}, "usb": {}, "rs485": {}, "i2c": {"sda": "SDA", "scl": "SCL(?!K)"}, "uart": {"tx": r"(?<![A-Z])TXD?\d*(?![A-Z])", "rx": r"(?<![A-Z])RXD?\d*(?![A-Z])"},
        "spi": {"sck": "SCLK|SCK", "mosi": r"MOSI|COPI|SIO\[0\]|(?<![A-Z])TX", "miso": r"MISO|CIPO|SIO\[1\]|(?<![A-Z])RX", "cs": r"CSN?|CE\d|(?<![A-Z])SS"}}
RS485 = {"A": "a", "B": "b", "A+": "a", "B-": "b", "D+": "d+", "D-": "d-", "+": "d+", "-": "d-", "D0+": "d+", "D0-": "d-"}      # nobody agrees on which of A and B is D+
PLAIN = ("gpio", "control", "pwm")                                  # any of them is one more pin that says 0 or 1
# What the other uses of a pin are called in the sheets (`alternates`), for a line that is written as one of them
CALLED_LIKE = {"i2c": ("I2C", "SDA", "SCL"), "spi": ("SPI", "MOSI", "MISO", "SCK", "SCLK"), "uart": ("UART", "TX", "RX"), "analog": ("ADC", "DAC", "AIN"), "usb": ("USB",),
               "can": ("CAN",), "servo": ("PWM", "UART", "TX"), "rs485": ("RS485", "UART", "TX", "RX"), "pwm": ("PWM", "TIM"), "gpio": ("GPIO",), "control": ("GPIO",)}
CATEGORIES = ("power", "ground", "phase")                           # what a line can be; the others are signals
PASSES = ("fuse", "switch", "estop", "distribution", "connector")  # what goes in comes out: its links join the way in with the way out
MOST_NAMED = 20                                                     # of the pins that feed a line, those that are said
EFFICIENCY = 0.85                                                   # of a regulator whose part does not say it: assumed, and `not_checkable` says so
EXACT = 1e-6                                                        # what is nearer than this is the same figure, worked out by another way


def over(a: float, b: float) -> bool:
    """Whether a figure goes over another one, and not by the last decimals of a sum."""
    return a > b + EXACT * max(1.0, abs(b))


class Joined:
    """What is joined with what."""
    def __init__(self):
        self.up: dict = {}

    def of(self, x):
        while (above := self.up.setdefault(x, x)) != x:
            self.up[x] = x = self.up[above]                         # halfway up each time: long chains stay short
        return x

    def join(self, items):
        items = list(items)
        for x in items:
            self.up[self.of(x)] = self.of(items[0])


def listed(names, last: str = "", most: int = 4) -> str:
    """«a», «b» and «c». Of many, the first ones and how many more there are: nobody reads two hundred names. `last`: the word before the last one."""
    said = [f"«{n}»" for n in names]
    if len(said) > most + 1:                                        # "and 1 more" would be as long as its name
        said[most:] = [f"{len(said) - most} {'más' if last == 'y' else 'more'}"]
    return said[0] if len(said) == 1 else f"{', '.join(said[:-1])} {last} {said[-1]}"


def ones(bits: int) -> int:
    return bin(bits).count("1")


def summed(taken: list) -> tuple[float, int]:
    """(amperes, components of which it is not known) of several of the same."""
    blind = 0
    for _, more in taken:
        blind |= more
    return sum(amps for amps, _ in taken), blind


def by_name(ident: str) -> list:
    """The order of a name: that of its letters, and that of its numbers."""
    return [(0, int(x), "") if x.isdecimal() else (1, 0, x) for x in re.split(r"(\d+)", ident) if x]


def tidy(design: dict) -> dict:
    """The design with its things in the order of their names: what is said of it does not change with that of the file."""
    nets = [{**n, "pins": sorted(n["pins"], key=by_name)} for n in design["nets"]]
    return {**design, **{k: sorted(xs, key=lambda x: by_name(x["id"])) for k, xs in (("components", design["components"]), ("nets", nets), ("wires", design["wires"]))}}


def tidy_part(part: dict) -> dict:
    """The same for a part. The order of its pins and of its links says nothing, but for the first pin of a diode."""
    def link(k: dict) -> dict:
        first = 1 if k.get("one_way") else 0
        return {**k, "pins": k["pins"][:first] + sorted(k["pins"][first:], key=by_name)}
    more = {k: sorted(({**x, "pins": sorted(x["pins"], key=by_name)} for x in part[k]), key=lambda x: by_name(x["id"])) for k in ("own_switches", "shared_limits") if k in part}
    pins = part["pins"]
    if part["kind"] == "battery" and not any(p["function"] == "ground" for p in pins):      # its minus, called a supply by who thinks that it is not on the ground: what gives is the plus, and it is the other one
        gives = {p["id"] for p in pins if p["function"] == "power" and p["type"] == "power_out"}
        pins = [{**p, "function": "ground"} if gives and p["function"] == "power" and p["id"] not in gives and (p["level_v"] or 0) <= 0 else p for p in pins]
    return {**part, "pins": sorted(pins, key=lambda p: by_name(p["id"])), "links": sorted(map(link, part["links"]), key=lambda k: [by_name(p) for p in k["pins"]]), **more}


def _named(use: str, bus: str) -> list:
    """The lines of a bus that this other use of a pin is, by what the sheets call them: `I2C1 SDA`, `UART0_TX`, `SPI0_SIO[0]`."""
    use = use.upper()
    if bus == "spi" and "SPI" not in use or bus == "uart" and re.search("SPI|I2S|SAI", use):
        return []
    return [r for r, name in USES[bus].items() if re.search(name, use)]


def in_rings(pairs) -> set:
    """Of these pairs of nodes, those that are of a ring: without one of them, its two ends are still joined."""
    near = defaultdict(list)
    for a, b in pairs:
        near[a].append(b)
        near[b].append(a)
    back, depth = {}, {}                                            # a tree that gets everywhere: any pair out of it closes a ring
    for start in near:
        if start not in depth:
            depth[start], order = 0, [start]
            for node in order:                                      # it grows as it is gone through
                for other in near[node]:
                    if other not in depth:
                        back[other], depth[other] = node, depth[node] + 1
                        order.append(other)
    closed, top = set(), Joined()                                   # what is already in a ring is gone past in one step
    for a, b in pairs:
        if back.get(a) == b or back.get(b) == a:
            continue
        closed.add(frozenset((a, b)))
        a, b = top.of(a), top.of(b)
        while a != b:
            if depth[a] < depth[b]:
                a, b = b, a
            closed.add(frozenset((a, back[a])))
            top.up[a] = top.of(back[a])
            a = top.of(a)
    return closed


def poles(part: dict) -> list:
    """The links of a contact, by poles: those that have a pin in common are the two sides of one that chooses, or as many as it has."""
    one, out = Joined(), defaultdict(list)
    links = [k for k in part["links"] if part["kind"] in CONTACTS and not k.get("one_way")]
    for k in links:
        one.join(k["pins"])
    for k in links:
        out[one.of(k["pins"][0])].append(k)
    return list(out.values())


def positions(part: dict) -> dict:
    """What a contact that chooses may be at: position → the links that are closed in it. {} of one that only opens and closes. As its part calls them (`position`); of one that does not say
    it, each side of its pole is one, and of several poles, the first one of each goes with the first one of the others."""
    lots = poles(part)
    links = [k for lot in lots for k in lot]
    names = list(dict.fromkeys(k["position"] for k in links if "position" in k))
    if not names:
        most = max(map(len, lots), default=0)
        return {i: [lot[min(i, len(lot) - 1)] for lot in lots if i < len(lot) or len(lot) == 1] for i in range(most)} if most > 1 else {}
    alone = {id(k): i for lot in lots if len(lot) > 1 and any("position" in k for k in lot) for i, k in enumerate(k for k in lot if "position" not in k)}     # a side that it does not name is another one
    names += sorted(set(alone.values()))
    return {at: [k for k in links if k.get("position", alone.get(id(k), at)) == at] for at in names} if len(names) > 1 else {}


class Circuit:
    """What has to be asked of each thing of the design is told from its pins, its wires and its parts, before any rule looks (`ask`). A rule only
    answers by comparing two figures (`holds`), by saying which one is missing (`lack`) or because what it says of it makes them needless (`seen`):
    what nobody answers is said by `not_checkable`. So a rule that does not choose something cannot be silent about it."""
    def __init__(self, design: dict, parts: dict, whole: bool = False, at: dict | None = None):
        """`whole`: what takes its supply by several ways, and does not say by which one, is counted whole in each of them. `at`: where each contact that chooses is (component → position); of
        those that are not there, the first one. What it joins in the others is open, and any other contact is closed; or, of any of them, the links that are closed, by their number, in a frozenset."""
        self.design, self.parts, self.whole_in_each, self.doubtful, self._by_which = design, parts, whole, {}, {}
        self.nets = {n["id"]: n for n in design["nets"]}
        self.components = {c["id"]: c for c in design["components"]}
        self.part, self.made, self.at, ways, moved = {}, {}, {}, {}, []     # component → its part, with only the links that are closed; as it is made; and where it is, of one that chooses
        for c in design["components"]:
            x, ident = c["id"], c["part"]
            self.made[x] = self.part[x] = part = parts[ident]
            if ident not in ways:
                ways[ident] = positions(part) if part["kind"] in CONTACTS else {}
            there, here = ways[ident], (at or {}).get(x)
            if isinstance(here, frozenset):
                closed = {id(k) for i, k in enumerate(part["links"]) if i in here}
            elif there:
                self.at[x] = here = next(iter(there)) if here is None else here
                closed = set(map(id, there[here]))
            else:
                continue
            moved.append(x)
            self.part[x] = {**part, "links": [k for k in part["links"] if k.get("one_way") or id(k) in closed]}
        self.chosen = {f"{x}:{p}" for x in moved for k in self.made[x]["links"] if not k.get("one_way") for p in k["pins"]}     # the pins of these contacts, joined to something now or not
        self.pin = {f"{c}:{p['id']}": p for c, part in self.part.items() for p in part["pins"]}
        self._places, self._on_node, self._line_of, self._votes, self._level, self._main = {}, None, None, None, {}, {}
        self.pin_of = {c: [f"{c}:{p['id']}" for p in part["pins"]] for c, part in self.part.items()}
        self.used, self._kinds, self.lacking = {}, {}, defaultdict(dict)    # what the rules have leaned on that the maker does not say, and what they lacked
        inside, self.bus_of, diodes = Joined(), Joined(), []
        for c, part in self.part.items():
            ours = {p["id"] for p in part["pins"]}
            for k in part["links"]:
                pins = [f"{c}:{p}" for p in k["pins"] if p in ours]
                if not k.get("one_way"):
                    inside.join(pins)
                elif k["pins"][0] in ours:
                    diodes += [(pins[0], p) for p in pins[1:]]
        self.beside = defaultdict(dict)                             # pin of a contact → those it is joined to when it is closed: of one that has its middle in two links, not both ends at once
        for c, part in self.part.items():
            for k in part["links"] if part["kind"] in CONTACTS else ():
                for p in k["pins"]:
                    self.beside[f"{c}:{p}"].update((f"{c}:{q}", None) for q in k["pins"])     # in order: by a set, what is lit up would be another thing each time
        self.rail = {p: inside.of(p) for p in self.pin}             # pins with the same one are one line inside their part
        self.leads, self.comes = defaultdict(dict), defaultdict(dict)   # through a diode: a rail → those the current goes on to, and the other way
        for a, b in diodes:
            if self.rail[a] != self.rail[b]:
                self.leads[self.rail[a]][self.rail[b]] = self.comes[self.rail[b]][self.rail[a]] = None
        self.with_rail = defaultdict(list)
        for p, r in self.rail.items():
            self.with_rail[r].append(p)
        self.whole, self.nets, self.wires, self.blind = self.nets, {}, defaultdict(list), {}
        self.node, self.grounds = Joined(), defaultdict(list)       # what is one line with every fuse and contact closed; the rails of the grounds of each part
        for lot in (self.with_rail.values(), ((n["id"], *n["pins"]) for n in self.whole.values())):
            for together in lot:
                self.node.join(together)
        is_a, written = defaultdict(set), defaultdict(set)          # what each node is: by the pins of what is on it, and if there is nothing but ways through, by what its line is written as
        for n in self.whole.values():
            is_a[self.node.of(n["id"])].update(self.pin[p]["function"] for p in n["pins"] if self.part[p.split(":")[0]]["kind"] not in PASSES and self.pin[p]["type"] != "not_connected")
            written[self.node.of(n["id"])].add(n["function"])
        ground = {x for x in written if (is_a[x] if len(is_a[x]) == 1 else written[x]) == {"ground"}}
        self.back = [(a, b) for a, b in diodes if self.node.of(a) in ground and self.node.of(b) in ground]     # a diode in the minus, by which the current goes back: its two sides are one ground, less what it loses
        for pair in self.back:
            self.node.join(pair)
        self._isolated({x for x, there in is_a.items() if "ground" in there and "power" not in there})
        self._pins()
        plus, minus = ({self.node.of(p) for p in self.pin if self.type[p] == kind and self.pin[p]["function"] == f and (f == "power" or self.kind(p) == "battery")}
                       for kind, f in (("power_out", "power"), ("passive", "ground")))
        self.bottom = minus - plus                                  # the minus of a battery with no other one under it: no part gives a voltage there by a pin that also takes
        self._lines()
        written = defaultdict(list)
        for w in design["wires"]:
            written[w["net"]].append(w)
        for n in self.whole.values():
            self._stretches(n, written[n["id"]])
        self.on = defaultdict(list)                                 # pin → its nets
        for n in self.nets.values():
            self.node.join((self.line(n["id"]), n["id"]))
            for p in n["pins"]:
                self.on[p].append(n["id"])
        self.handed = set()                                         # supply pins that hand on what gets in by another one of their part
        self.charges = self._charges()
        self._through()
        self._stands()
        self._index()
        for pins in self.with_rail.values():                        # lines that a part joins, such as a bus that goes in and out of it
            nets = [n for p in pins for n in self.on.get(p, ()) if self.nets[n]["function"] not in ("power", "ground")]
            if nets:
                self.bus_of.join(nets)
        self.measured = {w["id"]: measure(w) for w in design["wires"]}
        self.ends = {w["id"]: tuple(self.place(p) for p in (w["from"], w["to"])) for w in design["wires"]}     # where its contacts are
        self.apart = {w: math.dist(*ends) if None not in ends else 0.0 for w, ends in self.ends.items()}
        self.ringed = self._rings()
        self.buses = defaultdict(list)
        for n in self.nets:
            self.buses[self.bus_of.of(n)].append(n)
        self.role = {p: x["role"] for p, x in self.pin.items()}     # which line of its bus each pin is: what it says, or what its name or its other uses do
        for nets in self.buses.values():
            self._roles(nets)
        self._carried, self._fed, self._signs, self.gone_round, self.lone, self.returns = {}, {}, None, None, None, None      # worked out once
        self._downstream()
        self.put_right = defaultdict(list)                          # rule → what it has said of what was wrong, and is not in this one
        self.silent = []                                            # [(the rule, what it says of the design as it is written, and nobody is told, the fault from which it comes, that is told)]
        self.turned = set()                                         # the pins of what still is
        self.shorted = set()                                        # and what is one line with a short circuit, the same
        self.told = set()                                           # and the pins that one rule has said what to do with, for another one not to say it again
        self.open = {}                                              # (question, whom) → whether it still has no answer
        self._ask()

    # ------------------------------------------------------------------------------------------------ what is asked, and who answers it
    def _ask(self):
        """`volts`, of each contact that is joined to something: what gets to it, and what it takes. `amps`, of each wire on a line with a supply or a
        phase: what it carries, and what it takes. `gives`, of each part from which something hangs: what it is asked for, and what it gives. `phase`,
        of each driver and each motor that is joined to something by a phase: what goes by it, and what it takes. It does not go by what the line is written as."""
        for n in self.whole.values():
            is_a, pins = {self.pin[p]["function"] for p in n["pins"] if p not in self.goes_through}, [p for p in n["pins"] if self.pin[p]["function"] != "ground"]
            if len({self.rail[p] for p in n["pins"]}) > 1:
                self.ask("volts", *(p for p in pins if self.pin[p]["function"] != "phase" or is_a - {"phase"}))
                self.ask("phase", *(p.split(":")[0] for p in pins if self.pin[p]["function"] == "phase" and self.kind(p) not in PASSES))

        def carries(pins) -> bool:                                  # the plus of a supply that is on the ground, to give a voltage under it, is one more ground
            return any(self.pin[p]["function"] in ("power", "phase") and p not in self.goes_through and p not in self.supplies for p in pins)
        lines = {n["id"] for n in self.whole.values() if n["function"] in ("power", "phase") or carries(n["pins"])}
        self.ask("amps", *(w["id"] for w in self.design["wires"] if w["net"] in lines or carries((w["from"], w["to"]))))
        self.ask("gives", *(c for c, lines in self._given_by.items() if any(self.takers(n) for n in lines)))

    def ask(self, question: str, *who: str):
        for x in who:
            self.open.setdefault((question, x), True)

    def seen(self, question: str, *who: str):
        """These have been looked at, though not by comparing two figures: what is said of them says why, or nothing gets there."""
        for x in who:
            if (question, x) in self.open:
                self.open[question, x] = False

    def holds(self, question: str, who: str, gets: float | None, takes: float | None) -> bool:
        """Whether it takes what it gets. Without one of the two figures the question goes on being open."""
        if gets is None or takes is None:
            return True
        self.seen(question, who)
        return not over(gets, takes)

    def unanswered(self, question: str) -> list:
        return [x for (q, x), still in self.open.items() if still and q == question]

    def _isolated(self, grounds: set):
        """An input that is isolated from the rest of its board has its way back in its own plug, and its part may not call it a ground: `IN+` and `IN-`. It is one if it is on the ground of others, in a plug
        with no supply and no ground, beside another pin that is not; and the ground of its part is on another one. `grounds`: the points where there is a ground, and no supply."""
        at = {p: self.node.of(n["id"]) for n in self.whole.values() for p in n["pins"]}
        for x, part in self.part.items():
            if part["kind"] in PASSES or part["kind"] == "battery":
                continue
            plugs = defaultdict(list)
            for p in self.pin_of[x]:
                plugs[p.rsplit(".", 1)[0]].append(p)
            own = {at[p] for p in self.pin_of[x] if p in at and self.pin[p]["function"] == "ground"}
            for pins in plugs.values() if own else ():
                if any(self.pin[p]["function"] in ("power", "ground", "phase") for p in pins):
                    continue
                back = [p for p in pins if at.get(p) in grounds - own and self.pin[p]["type"] in ("passive", "in")]
                if back and any(p in at and at[p] not in grounds for p in pins):
                    self.pin.update({p: {**self.pin[p], "function": "ground", "level_v": 0} for p in back})

    def _pins(self):
        """What each supply pin does, by all those that are one line with it inside its part, and not by what each one is written as. A rail that its
        part makes, such as its 3.3 V, gives by any of its pins. One that has a way in only hands on what gets in. And of one of which nothing is
        said, it may be either, as those that go both ways."""
        self.type, chips = {p: x["type"] for p, x in self.pin.items()}, {c: {d["id"] for d in part["devices"]} for c, part in self.part.items()}
        self.outer = {p for p in self.pin for c, way in (p.split(":"),) if way.split(".", 1)[0] not in chips[c]}   # those a wire can get to
        self.makes = set()                                          # the rails that their part makes
        self.goes_through = set()                                   # those of a plug, a fuse or a contact by which what gets in goes on
        for rail, pins in self.with_rail.items():
            outer = [p for p in pins if p in self.outer]
            if self.kind(rail) not in PASSES and any(self.pin[p]["function"] == "ground" for p in pins):
                self.grounds[rail.split(":")[0]].append(rail)
            if self.kind(rail) in PASSES:
                if len(outer) > 1 or rail in self.leads or rail in self.comes or rail in self.chosen:
                    self.goes_through.update(outer)
                    self.type.update((p, "passive") for p in outer if self.type[p] in ("power_in", "power_out", "bidir"))
                continue
            power = [p for p in pins if self.pin[p]["function"] == "power"]
            level = next((self.pin[p]["level_v"] for t in ("power_out", None) for p in power if self.pin[p]["level_v"] is not None and t in (None, self.type[p])), None)
            if level is not None:
                self._level[rail] = level
            ways, gives = [p for p in power if p in self.outer], any(self.type[p] == "power_out" for p in power)
            if rail in self.comes or rail in self.leads:
                continue
            if gives and not any(self.type[p] == "power_in" for p in ways):
                self.makes.add(rail)
                self.type.update((p, "power_out") for p in ways if self.type[p] in ("passive", "bidir"))
            elif gives:
                self.type.update((p, "bidir") for p in ways if self.type[p] == "power_out")
            else:
                self.type.update((p, "bidir") for p in ways if self.type[p] == "passive")

    def _lines(self):
        """What each line is: a supply, a ground, a phase or a signal, by the pins there are on it, past its plugs and its fuses. What somebody wrote
        only decides where they leave it open: the middle of two batteries is a supply or a ground by whoever draws it. `misread`: line → what it
        is, of those that say another thing."""
        one, gives = Joined(), defaultdict(list)                    # what is one line for whoever draws it; what is one line → the pins that may give there
        says = defaultdict(lambda: defaultdict(list))
        for n in self.whole.values():
            one.join((n["id"], *(self.rail[p] for p in n["pins"] if p in self.goes_through and self.kind(p) not in CONTACTS)))
            for p in n["pins"]:
                if self.pin[p]["function"] == "power" and self.type[p] in ("power_out", "bidir") and self.node.of(p) != self.ground_at(p) and not (
                        self.type[p] == "bidir" and self.node.of(p) in self.bottom):
                    gives[self.node.of(n["id"])].append(p)
        around = defaultdict(lambda: defaultdict(list))             # the same with every contact closed
        for n in self.whole.values():
            for p in n["pins"]:
                if p not in self.goes_through and self.type[p] != "not_connected":
                    says[one.of(n["id"])][self.pin[p]["function"]].append(p)
                    around[self.node.of(p)][self.pin[p]["function"]].append(p)
        under = {x for x, on in around.items() if any((self.pin[p]["level_v"] or 0) < 0 for p in on.get("power", ())) and all(self.kind(p) == "battery" for p in on.get("ground", ()))}     # where somebody takes a voltage under its ground
        self.drawn = one                                            # what is one line past its plugs and its fuses, and not past a contact
        self.misread, self.written = {}, {i: n["function"] for i, n in self.whole.items()}
        for i, n in list(self.whole.items()):
            on, written, there = says[one.of(i)], n["function"], gives[self.node.of(i)]
            if not on and written in CATEGORIES and not around[self.node.of(i)].keys() & set(CATEGORIES):
                on = around[self.node.of(i)]                        # between two contacts, and none of what is past them is of a supply
            supplies = all(self.kind(p) == "battery" for p in on.get("ground", ()))     # only the minus of some batteries: no part has its ground here
            signals = {f: ps for f, ps in on.items() if f not in CATEGORIES}
            if on.get("power"):
                if on.get("ground") and not ((there or self.node.of(i) in under) and supplies):
                    is_a = written if written in ("power", "ground") else "power" if there else "ground"
                elif there or not any(self.type[p] in ("out", "bidir") for ps in signals.values() for p in ps):
                    is_a = "power"
                else:                                               # a part so small that a signal feeds it: `supply_on_another_line` looks at it
                    is_a = written if written in signals else max(sorted(signals), key=lambda f: len(signals[f]))
            elif on.get("ground"):
                is_a = "power" if supplies and (there or self.node.of(i) in under) else "ground"
            elif on.get("phase"):                                   # what feeds it may be past a contact: it is a phase on a supply, and not one of a driver
                is_a = "power" if there else "ground" if around[self.node.of(i)].get("ground") else "phase"
            elif signals and written in CATEGORIES:
                is_a = max(sorted(signals), key=lambda f: len(signals[f]))
            else:
                is_a = written
            if is_a != written:
                if not (written == "ground" and is_a == "power" and on.get("ground")):      # the middle of two batteries: either is right
                    self.misread[i] = is_a
                self.whole[i] = {**n, "function": is_a}
            elif signals and written not in CATEGORIES and not all(self.can_be(p, written) for ps in signals.values() for p in ps):
                self.misread[i] = max(sorted(signals), key=lambda f: len(signals[f]))   # what it is written as goes on deciding which bus it is, and it is said

    def can_be(self, pin: str, function: str) -> bool:
        """Whether a signal pin can be used as this, by what it is or by the other uses its sheet gives it."""
        x = self.pin[pin]
        if x["function"] == function or {x["function"], function} <= {*SERIAL} or (x["function"] in PLAIN and (function in PLAIN or not x["alternates"])):
            return True                                             # one that says 0 and 1 can be anything by program, if its sheet does not say what
        if function in PLAIN and ("GPIO" in x["name"].upper() or (x["alternates"] and self.kind(pin) in PROGRAMMED)):
            return True                                             # and one of a chip with a program, that has other uses, can always say 0 and 1
        return any(name in other.upper() for other in x["alternates"] for name in CALLED_LIKE.get(function, ()))

    def _roles(self, nets: list):
        """Of the pins on one bus that do not say which line of it they are, or say that of another bus, what the other uses of their sheet call them; and of an RS485, their name."""
        pins, of = self.pins_of(nets), [f for f in dict.fromkeys(self.nets[n]["function"] for n in nets) if f in ROLES]
        of = of or [f for f in ROLES if any(x["role"] in ROLES[f] and x["function"] == f for _, x in pins)]
        for p, x in pins if len(of) == 1 else ():
            if x["role"] in ROLES[of[0]] or p in self.goes_through or self.kind(p) in PASSES:
                continue
            if of[0] == "rs485":
                self.role[p] = RS485.get(re.sub(r"DATA|RS485|[ _]", "", x["name"].upper())) if x["function"] in ("rs485", "uart") else None
            elif uses := {r for a in x["alternates"] for r in _named(a, of[0])}:
                self.role[p] = uses.pop() if len(uses) == 1 else None

    def ground_at(self, pin: str):
        """What is one line with the ground of the part of this pin, or None if it is not known which one it is."""
        ground = self.ground_of(pin)
        return ground and self.node.of(ground)

    def one_ground(self, pin: str) -> str:
        """What is one ground with this pin inside its part: all those of the part, unless it says which ones are joined and leaves some apart."""
        x = pin.split(":")[0]
        if self.kind(pin) in ("fuse", "connector", *CONTACTS) or (len(self.grounds.get(x, ())) > 1 and any(k["function"] == "ground" for k in self.part[x]["links"])):
            return self.rail[pin]
        return x

    def _stretches(self, net: dict, wires: list):
        """A supply line that keeps its name past a plug, a fuse or a servo of a chain is one line for each stretch, as if its author had given
        them different names: what goes through a part is what hangs from it. A ground, only at each contact, which leaves it in two when it opens. Its wires say where
        each one ends. Without all of them nobody knows (`blind`: the parts it cannot be said of), and the line is left whole."""
        ways = defaultdict(list)                                    # those that are one line inside their part
        for p in net["pins"] if net["function"] in ("power", "ground") else ():
            ways[self.rail[p] if net["function"] == "power" or self.kind(p) in CONTACTS else self.one_ground(p)].append(p)
        between, whole = Joined(), Joined()
        for w in wires:
            if w["from"] in self.pin and w["to"] in self.pin:
                between.join((w["from"], w["to"]))
                whole.join((w["from"], w["to"]))
        parted = set()
        for pins in ways.values():
            whole.join(pins)
            kind = self.kind(pins[0])
            through = kind in CONTACTS if net["function"] == "ground" else kind in PASSES or all(self.type[p] in ("power_in", "bidir") for p in pins)
            plugs = defaultdict(list)
            for p in pins:
                plugs[p.rsplit(".", 1)[0] if through else ""].append(p)
            if len(plugs) < 2 and kind in (*CONTACTS, "fuse"):      # its two ends are two ways of one connector
                plugs = {p: [p] for p in pins}
            for one in plugs.values():
                between.join(one)
            if len(plugs) > 1:
                parted.add(pins[0].split(":")[0])
        if parted and len({whole.of(p) for p in net["pins"]}) > 1:
            self.blind[net["id"]] = sorted(c for c in parted if self.part[c]["kind"] in PASSES)
            parted = set()
        if not parted:
            self.nets[net["id"]] = net
            self.wires[net["id"]] = wires
            return
        names = {}                                                  # no id of a design has a space
        for p in sorted(net["pins"]):                               # the same ones, whatever the order of the file is
            names.setdefault(between.of(p), f"{net['id']} {len(names)}")
        for p in net["pins"]:
            ident = names[between.of(p)]
            self.nets.setdefault(ident, {**net, "id": ident, "pins": []})["pins"].append(p)
        for w in wires:
            ident = names.get(between.of(w["from"]), names.get(between.of(w["to"])))
            if ident:
                self.wires[ident].append(w)

    def _gives(self, pin: str) -> bool:
        """Whether this supply pin gives a voltage of itself, and not one that gets in by another pin of its part."""
        return self.type[pin] == "power_out" and self.pin[pin]["function"] == "power" and not self.passes(pin)

    def _floats(self, pin: str) -> bool:
        """Whether the minus of what this pin gives may be anywhere, as that of a battery or of an isolated converter."""
        return self.kind(pin) == "battery" or len({self.node.of(r) for r in self.grounds.get(pin.split(":")[0], ())}) > 1

    def _charges(self) -> dict:
        """pin by which a charger gives → the batteries it charges, from its plus to its minus: [[a battery, the one under it, …], …], one list for each way there is, or [] if they do not get to its minus. A
        charger with a battery on its line, also past a diode, is not one more supply: it is the battery that holds the voltage of the line, and this one puts current into it."""
        cells, out = [p for p in self.on if self.kind(p) == "battery" and self.pin[p]["function"] == "power"], {}
        over = defaultdict(list)                                    # node → (a battery with its plus there, the node of its minus)
        for p in cells:
            over[self.node.of(p)].append((p, (minus := self.ground_of(p)) and self.node.of(minus)))
        for p in self.on:
            if self.kind(p) != "charger" or self.pin[p]["function"] != "power" or self.type[p] not in ("power_out", "bidir"):
                continue
            there = [self.node.of(p)]
            for x in there:                                         # it grows as it is gone through
                there += [y for a, ahead in self.leads.items() if self.node.of(a) == x for b in ahead if (y := self.node.of(b)) not in there]
            if not any(x in over for x in there):
                continue
            end, ways = (minus := self.ground_of(p)) and self.node.of(minus), [[one] for x in there for one in over[x]]
            for way in ways:
                if way[-1][1] != end and len(way) < len(cells):
                    ways += [[*way, one] for one in over.get(way[-1][1], ()) if one not in way]
            out[p] = [[q for q, _ in way] for way in ways if way[-1][1] == end]
            if not self.passes(p):
                self.type[p] = "passive"
        return out

    def _through(self):
        """What gives voltage to each line. A fuse or the contact of a switch works both ways: the current gets into it from the side where there
        is voltage. And so does a chain, in which the supply gets into a part by one connector and goes on by another. A supply pin that goes
        both ways gives, unless something else does. It goes by the names of the lines and of the pins, whatever their order in the file is."""
        lines = {p: {n for n in self.on.get(p, ()) if self.nets[n]["function"] == "power"} for p in self.pin}
        for r in {self.ground_of(p): 0 for p in self.on if self._gives(p) and self._floats(p)}:     # a supply under the ground: its plus is on it, and what it
            for q in self.with_rail.get(r, ()):                     # feeds hangs from its minus
                if lines[q] and not any(map(self._gives, self.on_node(q))):
                    self.type[q] = "power_out"
        given, seen = {n for p, t in self.type.items() if t == "power_out" for n in self.on.get(p, ())}, set()

        ways = {}                                                   # rail → its pins by which what gets in may go on

        def through(rail: str) -> dict:
            if rail not in ways:
                if self.kind(rail) in PASSES:
                    same = [q for q in self.with_rail[rail] if q in self.goes_through and lines[q]]
                else:
                    same = [q for q in self.with_rail[rail] if self.pin[q]["function"] == "power" and self.type[q] in ("power_in", "bidir") and lines[q]]
                    if len({n for q in same for n in lines[q]}) < 2:
                        same = []
                ways[rail] = dict.fromkeys(same)
            return ways[rail]

        def ahead(rail: str, by: str) -> list:
            """The lines that get voltage through the diodes that start here."""
            new = []
            if self.type[by] in ("passive", "bidir"):
                self.type[by] = "power_in"
            for r in self.leads[rail]:
                for q in self.with_rail[r]:
                    if not lines[q] or ((self.type[q] == "bidir" or self.pin[q]["type"] == "power_in") and given & lines[q]):
                        continue                                    # something else feeds that line: the diode does not let it in
                    self.type[q] = "power_out"
                    self.handed.add(q)
                    seen.add(r)
                    new += sorted(lines[q] - given)
                    given.update(lines[q])
            return new

        def goes_on(start):
            left = list(start)
            for net in left:                                        # it grows as it is gone through
                for p in sorted(self.nets[net]["pins"]):
                    if len(lines[p]) > 1:                           # a pin on two lines makes them one
                        left += sorted(lines[p] - given)
                        given.update(lines[p])
                    r = self.rail[p]
                    if r in seen or not lines[p] or (p not in (same := through(r)) and r not in self.leads):
                        continue
                    seen.add(r)
                    if r in self.leads:
                        left += ahead(r, p)
                    for q in same if p in same else ():
                        out = q != p and (self.kind(q) not in CONTACTS or q in self.beside[p]) and not lines[q] & lines[p] and (self.kind(q) in PASSES or not given & lines[q])
                        self.type[q] = "power_out" if out else "power_in"
                        if out:
                            self.handed.add(q)
                    for n in {n: 0 for q in same if q in self.handed for n in sorted(lines[q])}:
                        if n not in given:
                            given.add(n)
                            left.append(n)
        goes_on(sorted(given & self.nets.keys()))
        for _, n in sorted(self.nets.items()):
            either = sorted(p for p in n["pins"] if self.type[p] == "bidir" and self.pin[p]["function"] == "power")
            gives = self.node.of(n["id"]) in self.bottom or n["id"] in given or any(self.type[p] == "power_out" for p in n["pins"])
            for i, p in enumerate(either):
                self.type[p] = "power_in" if gives or i else "power_out"
                ways.pop(self.rail[p], None)
                if self.type[p] == "power_out" and any(self.type[q] == "power_in" and lines[q] for q in self.with_rail[self.rail[p]]):
                    self.handed.add(p)                              # its part has a way in to that rail, and nothing gets there
            if either and not gives and n["id"] not in given:
                given.add(n["id"])
                goes_on([n["id"]])
        for p in self.goes_through:                                 # nothing gets to it: it goes on being what its part says
            if self.type[p] == "passive":
                self.type[p] = self.pin[p]["type"]

    def minus_of(self, pin: str) -> str | None:
        """The rail of the ground by which what gets in, or out, by this pin comes back: that of its part, or that of its own plug if its part has several and does not join them, though something
        else does outside. None if it is not known."""
        rails = list(self.grounds.get(pin.split(":")[0], ()))
        if len(rails) > 1 and len({self.one_ground(r) for r in rails}) > 1:
            plug = f"{pin.rsplit('.', 1)[0]}."
            rails = [r for r in rails if any(q.startswith(plug) and self.pin[q]["function"] == "ground" for q in self.with_rail[r])]
            return rails[0] if len(rails) == 1 else None
        return next(iter(rails), None)

    def ground_of(self, pin: str) -> str | None:
        """The rail of the ground of its part that what this pin says is against, or None if it is not known: a part may have several that it does
        not join, as an isolated converter has, and then it is that of its own connector."""
        rails = self.grounds.get(pin.split(":")[0], ())
        if len(rails) > 1 and len({self.node.of(r) for r in rails}) > 1:
            plug = f"{pin.rsplit('.', 1)[0]}."
            rails = [r for r in rails if any(q.startswith(plug) and self.pin[q]["function"] == "ground" for q in self.with_rail[r])]
            return rails[0] if len(rails) == 1 else None
        return next(iter(rails), None)

    def _stands(self):
        """What stands on what. A battery, or the way out of an isolated converter, only says its voltage against its own minus: with this one on
        the plus of another one they are in series, and their voltages add up. `node`: what is one line with every fuse and contact closed."""
        self.supplies = {}                                          # pin that gives of itself → the rail of its minus
        for p in self.pin:
            if p in self.on and self._gives(p):
                self.supplies[p] = self.ground_of(p)
        gives_at = defaultdict(list)
        for p in self.supplies:
            gives_at[self.node.of(p)].append(p)
        self.under = {}                                             # the rail of a minus → the pins it stands on
        for minus in sorted({m for p, m in self.supplies.items() if m and self._floats(p)}):
            if below := sorted(p for p in gives_at.get(self.node.of(minus), ()) if self.supplies[p] != minus):
                self.under[minus] = below
        after = {m: [self.supplies[p] for p in pins if self.supplies[p] in self.under] for m, pins in self.under.items()}
        self.round = [sorted(together) for together in in_order(after) if len(together) > 1]    # those that go round
        self.loops = self._loops()
        self.stands_on = defaultdict(set)                           # component → the lines by whose plus what it gives gets in, through its minus
        for minus in self.under:
            for q in self.with_rail[minus]:
                if q in self.on:
                    self.type[q] = "power_in"
                    self.stands_on[q.split(":")[0]].update(self.on[q])
        self.gives = {*self.supplies, *self.charges}                # what gives, also into its battery
        at = [(self.node.of(p), self.ground_at(p), p) for p in self.supplies]
        diodes = [(self.node.of(a), self.node.of(b)) for a, ahead in self.leads.items() for b in ahead]
        grounds = [self.node.of(n["id"]) for n in self.whole.values() if n["function"] == "ground"]
        self._known = Volts([(x, minus, self.own_volts(p)) for x, minus, p in at], diodes, grounds)     # by what feeds each line, whatever the design says
        said = {}                                                   # where what feeds it does not say it, the word of its author is taken
        for n in self.whole.values():
            if n["function"] == "power" and n["voltage_v"] is not None:
                said.setdefault(self.node.of(n["id"]), (n["voltage_v"], n["voltage_v"]))
        nobody = [(x, None, v) for x, v in said.items() if x not in gives_at and x not in self._known.comes and x not in self._known.above]
        self._volts = Volts([(x, minus, self.own_volts(p) or said.get(x)) for x, minus, p in at] + nobody, diodes, grounds)
        self._gives_at, self.live = gives_at, self._volts.live

    def _loops(self) -> list:
        """The supplies that go round: from the minus of each one to its plus, that is the minus of another one, and back to the first. Whatever they are, floating or not, it is
        a short circuit: with nothing in between, there is no voltage that stops what they give. What gives to its own way in is not one of them, for nothing comes out of it. [the pins that give, of each one of these]"""
        after, ends = defaultdict(list), {}
        for p, minus in self.supplies.items():
            low, high = minus and self.node.of(minus), self.node.of(p)
            if minus and low != high and not any(q in self.on and q not in self.supplies and self.pin[q]["type"] == "power_in" and self.pin[q]["function"] == "power" and self.node.of(q) == high for q in self.pin_of[p.split(":")[0]]):
                if (volts := self.own_volts(p)) and volts[1] <= 0:      # of one under its ground, its plus is its ground
                    low, high = high, low
                ends[p] = low, high
                after[low].append(high)
                after.setdefault(high, [])
        ring = {x: i for i, together in enumerate(in_order(after)) if len(together) > 1 for x in together}
        out = defaultdict(list)
        for p, (low, high) in ends.items():
            if low in ring and ring[low] == ring.get(high):
                out[ring[low]].append(p)
        return list(out.values())

    def _rings(self) -> set:
        """The lines with wires that close a ring, also if it goes through plugs or servos and its stretches have different names."""
        between = defaultdict(set)                                  # the two ends of a wire → the lines it is of
        for ident, n in self.nets.items():
            for w in self.wires.get(ident, ()) if n["function"] == "power" else ():
                if w["from"] in self.rail and w["to"] in self.rail and self.rail[w["from"]] != self.rail[w["to"]]:
                    between[frozenset((self.rail[w["from"]], self.rail[w["to"]]))].add(ident)
        closed = {n for pair in in_rings(between) for n in between[pair]}
        for ident, n in self.nets.items():                          # and a line on both sides of a plug, joined also without it, is another one
            sides = {(self.rail[p], p.rsplit(".", 1)[0]) for p in n["pins"] if n["function"] == "power" and self.kind(p) in PASSES}
            if len({r for r, _ in sides}) < len(sides) and self.wires.get(ident) and self.line(ident) not in self.blind:
                closed.add(ident)
        return closed

    def votes(self, line: str, but: str) -> Counter:
        """How many pins of each function, those that only let through aside, there are on a line of the design that are not of this part. All the serial ones are one."""
        if self._votes is None:
            self._votes = {}
            for n in self.whole.values():
                every, of = self._votes[n["id"]] = Counter(), defaultdict(Counter)
                for p in n["pins"]:
                    if p not in self.goes_through and self.type[p] != "not_connected":
                        f = "uart" if (f := self.pin[p]["function"]) in SERIAL else f
                        every[f] += 1
                        of[p.split(":")[0]][f] += 1
        every, of = self._votes[line]
        return every - of[but] if but in of else every

    def line_of(self, pin: str) -> list:
        """The lines of the design that this pin is on."""
        if self._line_of is None:
            self._line_of = defaultdict(list)
            for n in self.whole.values():
                for p in n["pins"]:
                    self._line_of[p].append(n)
        return self._line_of.get(pin, [])

    def line(self, net: str) -> str:
        """The line of the design that this one is, or is a stretch of."""
        return net if net in self.whole else net.rsplit(" ", 1)[0]

    def called(self, nets) -> tuple[str, str]:
        """The names of some lines, or of stretches of them, each one once, in the two languages."""
        names = list(dict.fromkeys(self.whole[self.line(n)]["name"] for n in nets))
        return listed(names, "and"), listed(names, "y")

    def passes(self, pin: str) -> bool:
        """Whether what this pin gives comes from another one of its part."""
        return pin in self.goes_through or pin in self.handed

    def name(self, component: str) -> dict:
        return self.components[component]["label"]

    def kind(self, pin: str) -> str:
        return self.part[pin.split(":")[0]]["kind"]

    def rails_of(self, component: str) -> list:
        """(rail, its pins) of a part."""
        return [(r, self.with_rail[r]) for r in dict.fromkeys(self.rail[p] for p in self.pin_of[component])]

    def pins_of(self, nets) -> list:
        return [(p, self.pin[p]) for n in nets for p in self.nets[n]["pins"]]

    def _index(self):
        """What is on each line, once it is known which pins give and which ones take."""
        self._feeders = {n: [p for p in x["pins"] if self.type[p] == "power_out"] for n, x in self.nets.items()}
        self._takers, self._ways_in, self._pins_in, self._gets_in = {}, defaultdict(list), defaultdict(list), set()
        for n, x in self.nets.items():
            into = [p for p in x["pins"] if self.type[p] == "power_in"]
            self._takers[n] = sorted({c for p in into for c in (p.split(":")[0],) if self.pin[p]["function"] != "ground" or n in self.stands_on.get(c, ())})
            for p in into:
                self._ways_in[p.split(":")[0], n].append(self.rail[p])
                self._pins_in[p.split(":")[0], n].append(p)
                self._gets_in.add((self.rail[p], n))
        self._given_by = {c: defaultdict(list) for c in self.part}
        for p, kind in self.type.items():
            for n in self.on.get(p, ()) if kind == "power_out" else ():
                self._given_by[p.split(":")[0]][n].append(p)

    def place(self, pin: str) -> list | None:
        """Where this contact is, in the frame of the assembly."""
        if pin not in self._places:
            c, way = pin.split(":")
            self._places[pin] = contact(self.components[c], self.part[c], way)
        return self._places[pin]

    def could_take(self, component: str) -> list:
        """The pins by which a part could take its supply, whether they are joined to anything or not, and whether they also give or not."""
        return [p for p in self.pin_of[component] if self.pin[p]["function"] == "power" and p in self.outer and self.rail[p] not in self.makes and self.pin[p]["type"] not in ("power_out", "not_connected")]

    def unpowered(self) -> list:
        """The parts that take a supply and to which none gets from something that has it of itself, in groups that share their lines. That one gives to
        another one, and this one to the first, is no supply: a part gives once something feeds it, and the first of all is a battery, or what has no way in."""
        ways, live, left, near = {}, set(), dict.fromkeys(c for c in self.components if self.part[c]["kind"] not in PASSES), Joined()
        for c in left:
            could = self.could_take(c)
            ways[c] = {self.node.of(p) for p in could if p in self.on} if could and self.part[c]["kind"] != "battery" else None
            if self.part[c]["kind"] == "charger" and not ways[c]:
                ways[c] = None                                      # it is plugged in from outside
        fed_by_signal = {self.node.of(p) for p in self.on if self.pin[p]["function"] == "power" and self.nets[self.on[p][0]]["function"] not in ("power", "ground")}
        diodes, more = [(self.node.of(a), [self.node.of(r) for r in ahead]) for a, ahead in self.leads.items()], True
        while more:
            fed = [c for c in left if ways[c] is None or ways[c] & live]
            for c in fed:
                del left[c]
                live.update(self.node.of(p) for p in self.pin_of[c] if p in self.on and (
                    self.type[p] == "power_out" or (self.pin[p]["function"] == "power" and self.type[p] == "bidir") or (self.pin[p]["type"] in ("out", "bidir") and self.node.of(p) in fed_by_signal)))
            on = len(live)
            for a, ahead in diodes:
                if a in live:
                    live.update(ahead)
            diodes = [(a, ahead) for a, ahead in diodes if a not in live]
            more = bool(fed) or len(live) > on
        dead = [c for c in left if ways[c] or any(p in self.on and self.type[p] == "power_out" for p in self.pin_of[c])]
        for c in dead:
            near.join((c, *(("line", n) for n in ways[c]), *(("line", self.node.of(p)) for p in self.pin_of[c] if p in self.on and self.type[p] == "power_out")))
        groups = defaultdict(list)
        for c in dead:
            groups[near.of(c)].append(c)
        return list(groups.values())

    def on_node(self, it: str) -> list:
        """The pins that are one line with this one, or that are on this line, with every fuse and contact closed."""
        if self._on_node is None:
            self._on_node = defaultdict(list)
            for p in self.on:
                self._on_node[self.node.of(p)].append(p)
        return self._on_node.get(self.node.of(it), []) if it in self.on or it in self.nets else []

    def pins_in(self, component: str, net: str) -> list:
        """The pins by which a component takes from this line."""
        return self._pins_in[component, net]

    def feeders(self, net: str) -> list:
        """The pins that give voltage to this line."""
        return self._feeders[net]

    def given_by(self, component: str) -> dict:
        """line → the pins of this component that feed it."""
        return self._given_by[component]

    def takers(self, net: str) -> list:
        """The components that take from this line."""
        return self._takers[net]

    def sources(self, net: str) -> list:
        """The pins whose voltage gets to this line of themselves, also through a fuse or a diode, up to `MOST_NAMED` of them."""
        points = [self.node.of(net)]
        for x in points:                                            # it grows as it is gone through
            points += [a for a in self._known.comes.get(x, ()) if a not in points]
        by = [p for x in points for p in self._gives_at.get(x, ())]
        return (by or [p for x in self._known.above.get(points[0], ()) for p in self._gives_at.get(x[0], ())])[:MOST_NAMED]

    def fed(self, net: str) -> bool:
        """Whether voltage gets to it from something that has it, and not only from a fuse with nothing before it."""
        at = self.node.of(net)
        if at not in self._fed:
            self._fed[at] = at in self._known.live or any(self.type[p] == "power_out" and self.pin[p]["function"] == "ground" for p in self.on_node(net))
        return self._fed[at]

    def gets(self, pin: str) -> tuple | None:
        """(least, most) volts that the supplies put on this pin over the ground of its own part, or None if they are not known."""
        return self._volts.between(self.node.of(pin), self.ground_at(pin))[0]

    def leans(self, at, to) -> tuple | None:
        """The same as `volts_between`, of which only the sign counts: of a supply whose voltage nobody knows, its plus is over its minus all the same."""
        if (volts := self._volts.between(at, to)[0]) is None:
            if self._signs is None:
                self._signs = Volts([(self.node.of(p), self.ground_at(p), self.own_volts(p) or (1e-3, 1e3)) for p in self.supplies],
                                    [(self.node.of(a), self.node.of(b)) for a, ahead in self.leads.items() for b in ahead], self._volts.grounds)
            volts = self._signs.between(at, to)[0]
        return volts

    def volts_between(self, at, to) -> tuple | None:
        """(least, most) volts of what is one line over what is another one."""
        return self._volts.between(at, to)[0]

    def across(self, pin: str) -> tuple | None:
        """(least, most) volts there may be between the two ends of a fuse or a contact when it opens: all that is on top of it, and not only what is under it."""
        most = [volts for volts in [self._volts.between(self.node.of(pin), None)[0]] if volts]
        for x in self._volts.stack(self.node.of(pin)):
            most.append(self._volts.between(x, None)[0])
        volts = widest(most)
        return volts and (min(map(abs, volts)) if volts[0] * volts[1] > 0 else 0.0, max(map(abs, volts)))

    def ways_in(self, component: str) -> list:
        """The pins that are joined to something and by which a part may take a supply."""
        return [p for p in self.pin_of[component] if self.pin[p]["function"] == "power" and p in self.on and p not in self.supplies and p not in self.goes_through
                and self.type[p] != "not_connected"]

    def main(self, pin: str) -> bool:
        """Whether the voltages a part says that it takes are those of this pin. Of several ways in, they are of the one that says no voltage of its own,
        or of the greatest: a USB does not take the 12 V its board may take by another connector."""
        c = pin.split(":")[0]
        if c not in self._main:
            ways = {self.rail[p]: None for p in self.pin_of[c] if self.pin[p]["function"] == "power" and p in self.outer and self.pin[p]["type"] == "power_in" and self.rail[p] not in self.makes}
            level = {r: self._level.get(r) for r in ways}
            most = None if None in level.values() else max(level.values(), default=None)
            first = {r for r, v in level.items() if v == most}
            takes = {r: max((self.pin[p]["max_v"] for p in self.with_rail[r] if self.pin[p]["max_v"] is not None), default=None) for r in first}
            self._main[c] = first if None in takes.values() else {r for r in first if takes[r] == max(takes.values())}      # that of the motor takes more than that of the logic
        return not self._main[c] or self.rail[pin] in self._main[c]

    def own_volts(self, pin: str) -> tuple | None:
        """(least, most) this pin gives over its own ground."""
        c, level = pin.split(":")[0], self._level.get(self.rail[pin], self.pin[pin]["level_v"])
        if self.kind(pin) != "battery":
            return None if level is None else (level, level)
        said = (self.figure(c, "supply_min_v"), self.figure(c, "supply_max_v"))
        if None in said:                                            # the one it is called by, which is neither its least nor its most
            self.lack("battery_volts", c)
            said = tuple(level if v is None else v for v in said)
        return None if None in said else (min(said), max(said))

    def figure(self, component: str, key: str) -> float | None:
        """A figure of a part, and it is noted that the rules have leaned on it."""
        f = self.part[component]["electrical"].get(key)
        if f is None or f["value"] is None:
            return None
        self.lean(component, key, f)
        return f["value"]

    def lack(self, datum: str, *who: str, of: tuple = ()):
        """Notes what a rule has not been able to look at for want of a figure: `not_checkable` says it, one line for each datum. `of`: (the question
        that it leaves without another answer, of whom)."""
        self.lacking[datum].update(dict.fromkeys(who))
        if of:
            self.seen(*of)

    def lean(self, component: str, what: str, f: dict) -> str:
        """Notes that the rules use this figure, or this pin, if it is not one that the maker says, and gives why: `assumed`, `other` (of a document
        that is not of the maker) or `unsaid` (nobody says whose the document is)."""
        why = "assumed" if f["origin"] == "assumed" else ""
        if f["origin"] == "source":
            if component not in self._kinds:
                self._kinds[component] = {s["id"]: s.get("kind", "unsaid") for s in self.part[component]["sources"]}
            kind = self._kinds[component].get(f.get("source"), "unsaid")
            why = "" if kind == "maker" else kind
        if why:
            self.used.setdefault(why, {}).setdefault(self.components[component]["part"], {}).setdefault(what, component)
        return why

    def given(self, net: str) -> tuple[tuple | None, list]:
        """((least, most) volts that what feeds this line gives it, over the ground and whatever the design says; the pins that do). None if it is not known of all."""
        function, at = self.nets[net]["function"], self.node.of(net)
        if function == "ground":
            return (0.0, 0.0), []
        if function == "power" or at in self._known.live:
            (volts, all_of_them), by = self._known.between(at, None), self.sources(net)
            return volts if all_of_them and by else None, by
        by = [p for p in self.nets[net]["pins"] if function in SIGNALS and self.type[p] in ("out", "bidir", "power_out")]
        ranges = [self.own_volts(p) for p in by]
        return None if None in ranges else widest(ranges), by

    def volts(self, net: str) -> tuple | None:
        """(least, most) this line may have over the ground: that of what feeds it, or what the design says if nobody does."""
        said = self.nets[net]["voltage_v"]
        return self._volts.between(self.node.of(net), None)[0] or (None if said is None else (said, said))

    def volts_in(self, component: str, net: str) -> tuple | None:
        """(least, most) a component gets from this line, over its own ground."""
        return widest(self.gets(p) for p in self._pins_in[component, net])

    def _downstream(self):
        """What is taken from each line with all that hangs from it, from the last ones to the first: each line counts once, though it is got to by two
        ways. A regulator takes what is taken from the lines it feeds, at their voltage; if it feeds itself, without what it takes. A linear one,
        and what stands on another supply, takes the same amperes as it gives."""
        after = {n: list({self.rail[p]: 0 for p in x["pins"] if self.type[p] == "power_in" and self.pin[p]["function"] != "ground"}) for n, x in self.nets.items()}
        for r in {r: 0 for rails in list(after.values()) for r in rails}:
            after[r] = list({n: 0 for x in (r, *self.leads.get(r, ())) for p in self.with_rail[x] if self.type[p] == "power_out" and self.passes(p) for n in self.on.get(p, ())})
        self._after, self._names = after, list(self.nets)
        self._bit = {n: 1 << i for i, n in enumerate(self._names)}  # a set of lines is a whole number, with a bit for each one
        self._group, self._reach, self._total, inside, kids = {}, [], {}, [], []
        for i, together in enumerate(in_order(after)):
            self._group.update(dict.fromkeys(together, i))
            kids.append(list({self._group[m]: 0 for n in together for m in after[n] if self._group[m] != i}))
            inside.append([n for n in together if n in self.nets])
            lines = 0
            for x in (*(self._bit[n] for n in inside[i]), *(self._reach[k] for k in kids[i])):
                lines |= x
            self._reach.append(lines)

        feeds = {c: lines for c, part in self.part.items() if (lines := [n for n, pins in self._given_by[c].items() if any(not self.passes(p) for p in pins)])
                 or part["kind"] == "regulator"}
        self.guessed = {}                                           # what gives another voltage → what it takes with our efficiency, and what it would take if it were linear
        self._members = list(self.components)
        one = {c: 1 << i for i, c in enumerate(self._members)}      # and one of components, another
        self._takes, self._load, fed_from = {}, {}, defaultdict(list)
        for n, takers in self._takers.items():
            for c in takers:
                if c in feeds:
                    fed_from[c].append(n)
                else:
                    amps, known = self.own(c, n)
                    self._takes[c, n] = (amps, 0 if known else one[c])

        def load(n: str):
            taken = [self._takes[c, n] for c in self._takers[n] if (c, n) in self._takes]
            self._load[n] = summed(taken)

        returns = defaultdict(set)                                  # what is one line → the parts whose ground is there: what they take comes back by it
        for c, rails in self.grounds.items():
            for r in rails if self.stands_on else ():
                returns[self.node.of(r)].add(c)
        through = {}                                                # what stands on another supply → the lines that hang from it, also by those that stand on it
        whole = {**after, **{n: after[n] + [(c,) for c in self._takers[n] if c in feeds] for n in self.nets}, **{(c,): lines for c, lines in feeds.items()}}
        for together in in_order(whole):
            givers = [x[0] for x in together if isinstance(x, tuple)]
            for n in together:
                if n in self.nets:
                    load(n)
            for c in givers:
                watts, blind, dark, whole_amps, lines = 0.0, 0, 0, 0.0, 0
                for n in feeds[c]:
                    amps, more = self._sum(self._reach[self._group[n]], [self._group[n]])
                    gives = widest(self.own_volts(p) for p in self._given_by[c][n] if not self.passes(p) and self.pin[p]["function"] != "ground") or self.volts(n)
                    blind |= more
                    dark |= one[c] if amps and not gives else 0
                    watts += amps * max(map(abs, gives)) if gives else 0
                    whole_amps += amps
                    lines |= self._reach[self._group[n]]
                linear, share = self.part[c]["electrical"].get("linear"), self.figure(c, "efficiency")
                over_it = [n for n in fed_from[c] if n in self.stands_on.get(c, ())]
                if over_it:
                    for x in {x for n in self._these(lines) for x in self._takers[n] if x != c}:
                        lines |= through.get(x, 0)
                    through[c] = lines
                for n in fed_from[c]:
                    if n in over_it:                                # what comes back to its minus does not go on to the supply under it
                        back = sum(self._takes.get((x, m), (0.0, 0))[0] for m in self._these(lines) for x in self._takers[m] if x != c and x in returns[self.node.of(n)] and x not in self.stands_on)
                        self._takes[c, n] = (max(0.0, whole_amps - back), blind)
                        continue
                    volts, regulates = self.volts_in(c, n), self.part[c]["kind"] == "regulator"
                    known = volts and volts[0] > 0
                    amps = whole_amps if linear else watts / volts[0] / (share or EFFICIENCY) if known else 0.0
                    unknown = blind | dark | (one[c] if watts and not known and not linear else 0)
                    if not regulates:                               # what it takes counts what it gives, if it is enough for it
                        own, sure = self.own(c, n)
                        enough = sure and (not over(whole_amps, own) if linear else not known or not over(watts, own * volts[0]))
                        amps, unknown = own if enough else own + amps, (0 if sure else one[c]) | (0 if enough else unknown)
                        if enough:
                            self._takes[c, n] = (amps, unknown)
                            continue
                    self._takes[c, n] = (amps, unknown)
                    if share is None and not linear and amps and watts:
                        self.guessed[c] = (amps, whole_amps)
                for n in fed_from[c]:
                    if n in self._load:                             # it feeds itself
                        load(n)
            for k in sorted({self._group[x] for x in together if not isinstance(x, tuple)}):
                self._total[k] = self._sum(self._reach[k], kids[k], inside[k])

    def _these(self, lines: int) -> list:
        """The lines of a set of them."""
        return [n for n, b in zip(self._names, reversed(bin(lines)[2:])) if b == "1"]

    def _sum(self, lines: int, groups: list, own: list = ()) -> tuple[float, int]:
        """What is taken from these lines, that are those of some groups and some others. Those that are in two groups count once."""
        if all(k in self._total for k in groups) and sum(ones(self._reach[k]) for k in groups) + len(own) == ones(lines):
            return summed([self._total[k] for k in groups] + [self._load[n] for n in own])
        return summed([self._load[n] for n in self._these(lines) if n in self._load])

    def own(self, component: str, net: str) -> tuple[float, bool]:
        """(what a component that is not a regulator takes from this line for itself, whether it is the most it takes): if only what it takes
        as a rule is known, it is at least that."""
        settings, volts = self.components[component]["settings"], self.volts_in(component, net)
        if self.part[component]["kind"] in PASSES:
            return 0.0, True
        (sure, doubts), rails = self.by_which(component), {self.rail[p] for p in self._pins_in[component, net]}
        if not rails & sure:
            each = [self.pin[p]["max_a"] for p in self._pins_in[component, net] if not self.only_goes_on(p)]
            if None not in each:
                return sum(each), True
            if not rails & doubts:
                if self.part[component]["kind"] not in COMPUTERS:   # the USB of a computer is another way for the same
                    self.lack("by_pin", component)
                return sum(a or 0.0 for a in each), True
            self.doubtful[component] = None
            if not self.whole_in_each:
                return 0.0, True                                    # `too_much_current` looks at it again with all of it by each one
        if "max_a" in settings:
            return settings["max_a"], True
        if "max_power_w" in settings and volts and volts[0] > 0:
            return settings["max_power_w"] / volts[0], True
        most = self.figure(component, "max_a")
        return (self.figure(component, "typical_a") or 0.0, False) if most is None else (most, True)

    def by_which(self, component: str) -> tuple[set, set]:
        """The rails of a part by which what it says that it takes gets in: (the one that is known, those that may be). What a motor says is of its phases, and not of its
        encoder; of a driver with a supply for the motor and another for its logic, it is of the first one; and of two that are one line past their diodes, of either."""
        if component not in self._by_which:
            part, rails = self.part[component], {}
            for p in self.pin_of[component]:
                if self.pin[p]["function"] == "power" and p in self.on and self.type[p] in ("power_in", "bidir") and p not in self.supplies:
                    rails.setdefault(self.rail[p], []).append(p)
            if part["kind"] == "motor" and any(p["function"] == "phase" for p in part["pins"]):
                out = set(), set()
            elif len(rails) < 2:
                out = set(rails), set()
            else:
                by_itself = {r: pins for r, pins in rails.items() if not any(self.only_goes_on(p) for p in pins)}
                passing = [self.pin[p]["max_a"] for r in rails.keys() - by_itself.keys() for p in self.with_rail[r] if self.pin[p]["max_a"] is not None]
                whole = (part["electrical"].get("max_a") or {}).get("value")
                if by_itself and passing and whole in passing:
                    out = set(), set()                              # it is what goes through it, and not what it takes
                else:                                               # one under the ground takes as much as the one over it
                    under = {r: pins for r, pins in rails.items() if any((v := self.gets(p)) and over(0, v[0]) and not over(v[1], 0) or (self.pin[p]["level_v"] or 0) < 0 for p in pins)}
                    halves = [self._choose(some, (part["electrical"].get("supply_min_v") or {}).get("value")) for some in ({r: pins for r, pins in (by_itself or rails).items() if r not in under}, under) if some]
                    out = set().union(*(a for a, _ in halves)), set().union(*(b for _, b in halves))
            self._by_which[component] = out
        return self._by_which[component]

    def only_goes_on(self, pin: str) -> bool:
        """Whether what gets in by this pin goes on by another one of its part, as by the resistance of a current sensor."""
        return pin in self.goes_through or self.pin[pin]["type"] == "passive"

    def _choose(self, rails: dict, least: float | None = None) -> tuple[set, set]:
        """Of several ways in, the one of the most voltage: that says none of its own, or the greatest, or that takes the most. `least`: what the part needs, by the one that is known: one that does not take that is another one."""
        level = {r: self._level.get(r) for r in rails}
        small = {r for r in rails if least is not None and any(self.pin[p]["max_v"] is not None and self.pin[p]["max_v"] < least for p in rails[r])}
        first = [r for r in rails if level[r] is None and r not in small] or [r for r in rails if level[r] is None] or [r for r in rails if level[r] == max(level.values())]
        if len(first) > 1:
            most = {r: max((self.pin[p]["max_v"] for p in rails[r] if self.pin[p]["max_v"] is not None), default=None) for r in first}
            if None not in most.values():
                first = [r for r in first if most[r] == max(most.values())]
        beyond = {r: {r} for r in rails}                            # where each one gets to by its diodes
        for r, there in beyond.items():
            left = [r]
            for x in left:
                left += [y for y in self.leads.get(x, ()) if y not in left]
            there.update(left)
        either = {r for r in rails if any(r != f and beyond[r] & beyond[f] for f in first)}
        return (set(first), set()) if len(first) == 1 and not either else (set(), {*first, *either})

    def takes(self, component: str, net: str) -> float:
        """Amperes a component takes from this line for itself, or for what it feeds."""
        return self._takes.get((component, net), (0.0, 0))[0]

    def asks(self, component: str, net: str) -> float:
        """Amperes a component may take from this line, with what hangs from it further on."""
        own, lines = self._takes.get((component, net), (0.0, 0))[0], 0
        ways = list(dict.fromkeys(r for r in self._ways_in[component, net] if r in self._group))
        for r in ways:
            lines |= self._reach[self._group[r]]
        if not lines & self._bit[net]:
            return own + self._sum(lines, [self._group[r] for r in ways])[0]
        found = dict.fromkeys(ways)                                 # it is in a ring: what there is without going past the line again
        left = list(found)
        for x in left:
            for m in self._after[x]:
                if m not in found and m != net:
                    found[m] = None
                    left.append(m)
        return own + sum(self._load[n][0] for n in found if n in self._load)

    def asked(self, net: str) -> float:
        """Amperes that everything on this line, and on those that hang from it, may take at once."""
        return self._total[self._group[net]][0]

    def unknown(self, nets) -> list:
        """The components that take from these lines, or from those that hang from them, and nobody knows how much."""
        blind = 0
        for n in nets:
            blind |= self._total[self._group[n]][1]
        return [c for c, b in zip(self._members, reversed(bin(blind)[2:])) if b == "1"]

    def wires_of(self, nets) -> list:
        return [w for n in dict.fromkeys(nets) for w in self.wires.get(n, ())]

    def carried(self, net: str) -> dict:
        """wire → amperes it may carry, where its wires go from what feeds the line without closing a ring. Several between the same two ends
        share it out."""
        if net not in self._carried:
            self._carried[net] = self._shared_out(net)
        return self._carried[net]

    def _shared_out(self, net: str) -> dict:
        roots = {self.rail[p] for p in self.feeders(net)}
        if len(roots) != 1 or net in self.ringed:
            return {}
        between = defaultdict(list)
        for w in self.wires_of([net]):
            a, b = self.rail[w["from"]], self.rail[w["to"]]
            if a != b:
                between[frozenset((a, b))].append(w["id"])
        near = defaultdict(set)
        for a, b in between:
            near[a].add(b)
            near[b].add(a)
        order, back = [root := roots.pop()], {}
        for node in order:                                          # it grows as it is gone through
            for other in near[node] - {back.get(node)}:
                back[other] = node
                order.append(other)
        total, out = defaultdict(float), {}
        for node in reversed(order[1:]):
            if (node, net) in self._gets_in:
                total[node] += self.asks(node.split(":")[0], net)
            wires = between[frozenset((node, back[node]))]
            out.update({w: total[node] / len(wires) for w in wires})
            total[back[node]] += total[node]
        return out
