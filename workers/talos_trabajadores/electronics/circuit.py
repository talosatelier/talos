"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

import math
import re
from collections import defaultdict

from .harness import contact, measure

SIGNALS = ("gpio", "pwm", "i2c", "spi", "uart", "servo", "control")   # lines whose voltage is that of a 1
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


def widest(ranges) -> tuple | None:
    """(the least, the most) of some (least, most), leaving out those that are not known."""
    known = [r for r in ranges if r]
    return (min(r[0] for r in known), max(r[1] for r in known)) if known else None


def ones(bits: int) -> int:
    return bin(bits).count("1")


def plus(a: tuple | None, b: tuple | None) -> tuple | None:
    """(the least, the most) of two things one on top of the other, if both are known."""
    return None if None in (a, b) else (a[0] + b[0], a[1] + b[1])


def summed(taken: list) -> tuple[float, int]:
    """(amperes, components of which it is not known) of several of the same."""
    blind = 0
    for _, more in taken:
        blind |= more
    return sum(amps for amps, _ in taken), blind


def in_order(after: dict) -> list:
    """The nodes of a graph (node → those it leads to), each one after all those it leads to. Those that lead to each other go together."""
    number, low, stack, held, out = {}, {}, [], set(), []
    for start in after:
        if start in number:
            continue
        way = [(start, iter(after[start]))]
        number[start] = low[start] = len(number)
        stack.append(start)
        held.add(start)
        while way:
            node, left = way[-1]
            for m in left:
                if m not in number:
                    number[m] = low[m] = len(number)
                    stack.append(m)
                    held.add(m)
                    way.append((m, iter(after[m])))
                    break
                if m in held:
                    low[node] = min(low[node], number[m])
            else:
                way.pop()
                if way:
                    low[way[-1][0]] = min(low[way[-1][0]], low[node])
                if low[node] == number[node]:
                    together = [stack.pop()]
                    while together[-1] != node:
                        together.append(stack.pop())
                    held.difference_update(together)
                    out.append(together[::-1])
    return out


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
    return {**part, "pins": sorted(part["pins"], key=lambda p: by_name(p["id"])), "links": sorted(map(link, part["links"]), key=lambda k: [by_name(p) for p in k["pins"]]), **more}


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


class Circuit:
    """What has to be asked of each thing of the design is told from its pins, its wires and its parts, before any rule looks (`ask`). A rule only
    answers by comparing two figures (`holds`), by saying which one is missing (`lack`) or because what it says of it makes them needless (`seen`):
    what nobody answers is said by `not_checkable`. So a rule that does not choose something cannot be silent about it."""
    def __init__(self, design: dict, parts: dict):
        self.design, self.nets = design, {n["id"]: n for n in design["nets"]}
        self.components = {c["id"]: c for c in design["components"]}
        self.part = {c["id"]: parts[c["part"]] for c in design["components"]}
        self.pin = {f"{c}:{p['id']}": p for c, part in self.part.items() for p in part["pins"]}
        self._places, self._on_node = {}, None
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
        self.rail = {p: inside.of(p) for p in self.pin}             # pins with the same one are one line inside their part
        self.leads, self.comes = defaultdict(dict), defaultdict(dict)   # through a diode: a rail → those the current goes on to, and the other way
        for a, b in diodes:
            if self.rail[a] != self.rail[b]:
                self.leads[self.rail[a]][self.rail[b]] = self.comes[self.rail[b]][self.rail[a]] = None
        self.with_rail = defaultdict(list)
        for p, r in self.rail.items():
            self.with_rail[r].append(p)
        self.type = {p: x["type"] for p, x in self.pin.items()}
        self.whole, self.nets, self.wires, self.blind = self.nets, {}, defaultdict(list), {}
        written = defaultdict(list)
        for w in design["wires"]:
            written[w["net"]].append(w)
        for n in self.whole.values():
            self._stretches(n, written[n["id"]])
        self.on = defaultdict(list)                                 # pin → its nets
        for n in self.nets.values():
            for p in n["pins"]:
                self.on[p].append(n["id"])
        self.handed = set()                                         # supply pins that hand on what gets in by another one of their part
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
        self._carried, self._inside = {}, {}                        # worked out once
        self._upstream()
        self._downstream()
        self.open = {}                                              # (question, whom) → whether it still has no answer
        self._ask()

    # ------------------------------------------------------------------------------------------------ what is asked, and who answers it
    def _ask(self):
        """`volts`, of each contact that is joined to something: what gets to it, and what it takes. `amps`, of each wire on a line with a supply or a
        phase: what it carries, and what it takes. `gives`, of each part from which something hangs: what it is asked for, and what it gives. `phase`,
        of each driver and each motor that is joined to something by a phase: what goes by it, and what it takes. It does not go by what the line is written as."""
        for n in self.whole.values():
            is_a, pins = {self.pin[p]["function"] for p in n["pins"]}, [p for p in n["pins"] if self.pin[p]["function"] != "ground"]
            if len({self.rail[p] for p in n["pins"]}) > 1:
                self.ask("volts", *(p for p in pins if self.pin[p]["function"] != "phase" or is_a != {"phase"}))
                self.ask("phase", *(p.split(":")[0] for p in pins if self.pin[p]["function"] == "phase" and self.kind(p) not in PASSES))
        for w in self.design["wires"]:
            n = self.whole[w["net"]]
            if {"power", "phase"} & {n["function"], *(self.pin[p]["function"] for p in (*n["pins"], w["from"], w["to"]))}:
                self.ask("amps", w["id"])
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

    def _stretches(self, net: dict, wires: list):
        """A supply line that keeps its name past a plug, a fuse or a servo of a chain is one line for each stretch, as if its author had given
        them different names: what goes through a part is what hangs from it. Its wires say where each one ends. Without all of them nobody
        knows (`blind`: the parts it cannot be said of), and the line is left whole."""
        ways = defaultdict(list)                                    # those that are one line inside their part
        for p in net["pins"] if net["function"] == "power" else ():
            ways[self.rail[p]].append(p)
        between, whole = Joined(), Joined()
        for w in wires:
            if w["from"] in self.pin and w["to"] in self.pin:
                between.join((w["from"], w["to"]))
                whole.join((w["from"], w["to"]))
        parted = set()
        for pins in ways.values():
            whole.join(pins)
            through = self.kind(pins[0]) in PASSES or all(self.type[p] in ("power_in", "bidir") for p in pins)
            plugs = defaultdict(list)
            for p in pins:
                plugs[p.rsplit(".", 1)[0] if through else ""].append(p)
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

    def _through(self):
        """What gives voltage to each line. A fuse or the contact of a switch works both ways: the current gets into it from the side where there
        is voltage. And so does a chain, in which the supply gets into a part by one connector and goes on by another. A supply pin that goes
        both ways gives, unless something else does. It goes by the names of the lines and of the pins, whatever their order in the file is."""
        lines = {p: {n for n in self.on.get(p, ()) if self.nets[n]["function"] == "power"} for p in self.pin}
        given, seen = {n for p, t in self.type.items() if t == "power_out" for n in self.on.get(p, ())}, set()

        ways = {}                                                   # rail → its pins by which what gets in may go on

        def through(rail: str) -> dict:
            if rail not in ways:
                if self.kind(rail) in PASSES:
                    same = [q for q in self.with_rail[rail] if self.type[q] == "passive" and lines[q]]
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
                    if not lines[q] or (self.type[q] == "bidir" and given & lines[q]):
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
                    r = self.rail[p]
                    if r in seen or not lines[p] or (p not in (same := through(r)) and r not in self.leads):
                        continue
                    seen.add(r)
                    if r in self.leads:
                        left += ahead(r, p)
                    for q in same if p in same else ():
                        out = q != p and not lines[q] & lines[p] and (self.kind(q) in PASSES or not given & lines[q])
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
            gives = any(self.type[p] == "power_out" for p in n["pins"])
            for i, p in enumerate(either):
                self.type[p] = "power_in" if gives or i else "power_out"
                ways.pop(self.rail[p], None)
            if either and not gives and n["id"] not in given:
                given.add(n["id"])
                goes_on([n["id"]])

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
        self.node, self.grounds = Joined(), defaultdict(list)
        for p, nets in self.on.items():
            self.node.join((self.rail[p], *nets))
        for p, x in self.pin.items():
            c = p.split(":")[0]
            if x["function"] == "ground" and self.kind(p) not in PASSES and self.rail[p] not in self.grounds[c]:
                self.grounds[c].append(self.rail[p])
        self.supplies, self.floating = {}, set()                    # pin that gives of itself → the rail of its minus; the minus that can go anywhere
        gives_on = defaultdict(list)
        for p, x in self.pin.items():
            if x["type"] == "power_out" and x["function"] == "power" and p in self.on and p not in self.handed and self.kind(p) not in PASSES:
                self.supplies[p] = minus = self.ground_of(p)
                gives_on[self.node.of(self.rail[p])].append(p)
                if minus and (self.kind(p) == "battery" or len(self.grounds[p.split(":")[0]]) > 1):
                    self.floating.add(minus)
        used, self.earth = {self.rail[p] for p in self.on}, defaultdict(list)   # what is one line → the grounds on it of what is not a supply
        for rails in self.grounds.values():
            for r in rails:
                if r in used and r not in self.floating:
                    self.earth[self.node.of(r)].append(r)
        self.under = {}                                             # the rail of a minus → the pins it stands on
        for minus in sorted(self.floating):
            at = self.node.of(minus)
            below = sorted(p for p in gives_on.get(at, ()) if self.supplies[p] != minus)
            if below and at not in self.earth:
                self.under[minus] = below
        after = {m: [self.supplies[p] for p in pins if self.supplies[p] in self.under] for m, pins in self.under.items()}
        self.lifted, self.round = {}, []                            # the rail of a minus → (least, most) volts it is at; those that go round
        for together in in_order(after):
            if len(together) > 1:                                   # each one stands on the next
                self.round.append(sorted(together))
                self.lifted.update(dict.fromkeys(together))
            else:
                gives = [self.gives(p) for p in self.under[together[0]]]
                self.lifted[together[0]] = None if None in gives else widest(gives)
        self.stands_on = defaultdict(set)                           # component → the lines by whose plus what it gives gets in, through its minus
        for minus in self.under:
            for q in self.with_rail[minus]:
                if q in self.on:
                    self.type[q] = "power_in"
                    self.stands_on[q.split(":")[0]].update(self.on[q])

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

    def line(self, net: str) -> str:
        """The line of the design that this one is, or is a stretch of."""
        return net if net in self.whole else net.rsplit(" ", 1)[0]

    def called(self, nets) -> tuple[str, str]:
        """The names of some lines, or of stretches of them, each one once, in the two languages."""
        names = list(dict.fromkeys(self.whole[self.line(n)]["name"] for n in nets))
        return listed(names, "and"), listed(names, "y")

    def passes(self, pin: str) -> bool:
        """Whether what this pin gives comes from another one of its part."""
        return self.kind(pin) in PASSES or pin in self.handed

    def name(self, component: str) -> dict:
        return self.components[component]["label"]

    def kind(self, pin: str) -> str:
        return self.part[pin.split(":")[0]]["kind"]

    def pins_of(self, nets) -> list:
        return [(p, self.pin[p]) for n in nets for p in self.nets[n]["pins"]]

    def _index(self):
        """What is on each line, once it is known which pins give and which ones take."""
        self._feeders = {n: [p for p in x["pins"] if self.type[p] == "power_out"] for n, x in self.nets.items()}
        self._takers, self._ways_in, self._gets_in = {}, defaultdict(list), set()
        for n, x in self.nets.items():
            into = [p for p in x["pins"] if self.type[p] == "power_in"]
            self._takers[n] = sorted({c for p in into for c in (p.split(":")[0],) if self.pin[p]["function"] != "ground" or n in self.stands_on.get(c, ())})
            for p in into:
                self._ways_in[p.split(":")[0], n].append(self.rail[p])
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

    def on_node(self, pin: str) -> list:
        """The pins that are one line with this one, with every fuse and contact closed."""
        if self._on_node is None:
            self._on_node = defaultdict(list)
            for p in self.on:
                self._on_node[self.node.of(self.rail[p])].append(p)
        return self._on_node.get(self.node.of(self.rail[pin]), []) if pin in self.on else []

    def feeders(self, net: str) -> list:
        """The pins that give voltage to this line."""
        return self._feeders[net]

    def given_by(self, component: str) -> dict:
        """line → the pins of this component that feed it."""
        return self._given_by[component]

    def takers(self, net: str) -> list:
        """The components that take from this line."""
        return self._takers[net]

    def _upstream(self):
        """What gets to each line from those before it, going back through fuses, plugs and chains: each line is worked out once, also in a ring."""
        after = {n: [self.rail[p] for p in self._feeders[n] if self.passes(p)] for n in self.nets}
        for r in {r: 0 for rails in list(after.values()) for r in rails}:
            after[r] = [n for x in (r, *self.comes.get(r, ())) for p in self.with_rail[x] if self.type[p] == "power_in" for n in self.on.get(p, ())]
        nothing = (None, None, False, ())
        self._gets, group = {}, {}                                  # line → (volts, the same with what the design says, whether some are not known, by what pins)
        for i, together in enumerate(in_order(after)):
            group.update(dict.fromkeys(together, i))
            comes = [self._gets[m] for m in {group[m]: m for n in together for m in after[n] if group[m] != i}.values()]
            for n in together:
                if n not in self.nets:
                    continue
                own = [p for p in self._feeders[n] if not self.passes(p)]
                known = [gives for p in own if (gives := self.gives(p))]
                said = self.nets[n]["voltage_v"]
                or_said = [(said, said)] if not known and said is not None and not after[n] else known
                if own or or_said:
                    comes.append((widest(known), widest(or_said), len(known) < len(own), tuple(own)))
            if len(comes) > 1:
                pins = dict.fromkeys(p for x in reversed(comes) for p in x[3])
                comes = [(widest(x[0] for x in comes), widest(x[1] for x in comes), any(x[2] for x in comes), tuple(pins)[:MOST_NAMED])]
            self._gets.update(dict.fromkeys(together, comes[0] if comes else nothing))

    def fed(self, net: str) -> bool:
        """Whether voltage gets to it from something that has it, and not only from a fuse with nothing before it."""
        return bool(self._gets[net][3])

    def gives(self, pin: str) -> tuple | None:
        """(least, most) this pin gives, with what its part stands on."""
        return plus(self._own_volts(pin), self.lifted.get(self.supplies.get(pin), (0, 0)))

    def _own_volts(self, pin: str) -> tuple | None:
        """(least, most) this pin gives over its own ground."""
        c, level = pin.split(":")[0], self.pin[pin]["level_v"]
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

    def behind(self, net: str) -> tuple[tuple | None, list]:
        """The same as `given`, of a line that is not of supply and gets its voltage by a passive pin that is one inside its part."""
        by = {}
        for p in self.nets[net]["pins"]:
            if self.type[p] == "passive":
                r = self.rail[p]
                if r not in self._inside:
                    self._inside[r] = widest(self.given(n)[0] for q in self.with_rail[r] for n in self.on.get(q, ()) if self.nets[n]["function"] == "power")
                if self._inside[r]:
                    by[p] = self._inside[r]
        return widest(by.values()), list(by)

    def given(self, net: str) -> tuple[tuple | None, list]:
        """((least, most) volts that what feeds this line gives it, whatever the design says; the pins that do). None if it is not known of all."""
        function = self.nets[net]["function"]
        if function == "ground":
            return (0.0, 0.0), []
        if function == "power":
            volts, _, blind, by = self._gets[net]
            return None if blind else volts, list(by)
        by = [p for p in self.nets[net]["pins"] if function in SIGNALS and self.type[p] in ("out", "bidir", "open_drain", "power_out")]
        if not by:
            return self.behind(net)
        ranges = [self.gives(p) for p in by]
        return None if None in ranges else widest(ranges), by

    def volts(self, net: str) -> tuple | None:
        """(least, most) this line may have: that of what feeds it, or what the design says if nobody does."""
        said = self.nets[net]["voltage_v"]
        return self._gets[net][1] or (None if said is None else (said, said))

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

        feeds = {c: [n for n, pins in self._given_by[c].items() if not self.handed.issuperset(pins)] for c, part in self.part.items()
                 if part["kind"] == "regulator" or c in self.stands_on}
        self.guessed = {}                                           # regulator → what it takes with our efficiency, and what it would take if it were linear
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

        whole = {**after, **{n: after[n] + [(c,) for c in self._takers[n] if c in feeds] for n in self.nets}, **{(c,): lines for c, lines in feeds.items()}}
        for together in in_order(whole):
            regulators = [x[0] for x in together if isinstance(x, tuple)]
            for n in together:
                if n in self.nets:
                    load(n)
            for c in regulators:
                watts, blind, dark, whole_amps = 0.0, 0, 0, 0.0
                for n in feeds[c]:
                    amps, more = self._sum(self._reach[self._group[n]], [self._group[n]])
                    gives = widest(self._own_volts(p) for p in self._given_by[c][n] if p not in self.handed) or self.volts(n)
                    blind |= more
                    dark |= one[c] if amps and not gives else 0
                    watts += amps * gives[1] if gives else 0
                    whole_amps += amps
                linear, share = self.part[c]["electrical"].get("linear"), self.figure(c, "efficiency")
                for n in fed_from[c]:
                    if linear or n in self.stands_on.get(c, ()):
                        self._takes[c, n] = (whole_amps, blind)
                    else:
                        volts = self.volts(n)
                        known = volts and volts[0] > 0
                        amps = watts / volts[0] / (share or EFFICIENCY) if known else 0.0
                        self._takes[c, n] = (amps, blind | dark | (one[c] if watts and not known else 0))
                        if share is None and amps:
                            self.guessed[c] = (amps, whole_amps)
                    if n in self._load:                             # it feeds itself
                        load(n)
            for k in sorted({self._group[x] for x in together if not isinstance(x, tuple)}):
                self._total[k] = self._sum(self._reach[k], kids[k], inside[k])

    def _sum(self, lines: int, groups: list, own: list = ()) -> tuple[float, int]:
        """What is taken from these lines, that are those of some groups and some others. Those that are in two groups count once."""
        if all(k in self._total for k in groups) and sum(ones(self._reach[k]) for k in groups) + len(own) == ones(lines):
            return summed([self._total[k] for k in groups] + [self._load[n] for n in own])
        return summed([self._load[n] for n, b in zip(self._names, reversed(bin(lines)[2:])) if b == "1" and n in self._load])

    def own(self, component: str, net: str) -> tuple[float, bool]:
        """(what a component that is not a regulator takes from this line for itself, whether it is the most it takes): if only what it takes
        as a rule is known, it is at least that."""
        settings, volts = self.components[component]["settings"], self.volts(net)
        if self.part[component]["kind"] in PASSES:
            return 0.0, True
        if "max_a" in settings:
            return settings["max_a"], True
        if "max_power_w" in settings and volts and volts[0] > 0:
            return settings["max_power_w"] / volts[0], True
        most = self.figure(component, "max_a")
        return (self.figure(component, "typical_a") or 0.0, False) if most is None else (most, True)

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
