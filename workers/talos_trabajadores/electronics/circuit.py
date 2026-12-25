"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

from collections import defaultdict

from .harness import measure

SIGNALS = ("gpio", "pwm", "i2c", "spi", "uart", "servo", "control")   # lines whose voltage is that of a 1
PASSES = ("fuse", "switch", "estop", "distribution", "connector")  # what goes in comes out: its links join the way in with the way out
MOST_NAMED = 20                                                     # of the pins that feed a line, those that are said
EFFICIENCY = 0.85                                                   # of a regulator, where nobody says it: ours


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


class Circuit:
    def __init__(self, design: dict, parts: dict):
        self.design, self.nets = design, {n["id"]: n for n in design["nets"]}
        self.components = {c["id"]: c for c in design["components"]}
        self.part = {c["id"]: parts[c["part"]] for c in design["components"]}
        self.pin = {f"{c}:{p['id']}": p for c, part in self.part.items() for p in part["pins"]}
        inside, self.bus_of = Joined(), Joined()
        for c, part in self.part.items():
            ours = {p["id"] for p in part["pins"]}
            for k in part["links"]:
                inside.join(f"{c}:{p}" for p in k["pins"] if p in ours)
        self.rail = {p: inside.of(p) for p in self.pin}             # pins with the same one are one line inside their part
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
        self._index()
        for pins in self.with_rail.values():                        # lines that a part joins, such as a bus that goes in and out of it
            nets = [n for p in pins for n in self.on.get(p, ()) if self.nets[n]["function"] not in ("power", "ground")]
            if nets:
                self.bus_of.join(nets)
        self.measured = {w["id"]: measure(w) for w in design["wires"]}
        self.ringed = self._rings()
        self.buses = defaultdict(list)
        for n in self.nets:
            self.buses[self.bus_of.of(n)].append(n)
        self._carried, self._inside = {}, {}                        # worked out once
        self._upstream()
        self._downstream()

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
        for p in net["pins"]:
            ident = names.setdefault(between.of(p), f"{net['id']} {len(names)}")
            self.nets.setdefault(ident, {**net, "id": ident, "pins": []})["pins"].append(p)
        for w in wires:
            ident = names.get(between.of(w["from"]), names.get(between.of(w["to"])))
            if ident:
                self.wires[ident].append(w)

    def _through(self):
        """What gives voltage to each line. A fuse or the contact of a switch works both ways: the current gets into it from the side where there
        is voltage. And so does a chain, in which the supply gets into a part by one connector and goes on by another. A supply pin that goes
        both ways gives, unless something else does."""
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

        def goes_on(start):
            left = list(start)
            for net in left:                                        # it grows as it is gone through
                for p in self.nets[net]["pins"]:
                    if self.rail[p] in seen or not lines[p] or p not in (same := through(self.rail[p])):
                        continue
                    seen.add(self.rail[p])
                    for q in same:
                        out = q != p and not lines[q] & lines[p] and (self.kind(q) in PASSES or not given & lines[q])
                        self.type[q] = "power_out" if out else "power_in"
                        if out:
                            self.handed.add(q)
                    for n in {n: 0 for q in same if q in self.handed for n in sorted(lines[q])}:
                        if n not in given:
                            given.add(n)
                            left.append(n)
        goes_on([n for n in self.nets if n in given])
        for n in self.nets.values():
            either = [p for p in n["pins"] if self.type[p] == "bidir" and self.pin[p]["function"] == "power"]
            gives = any(self.type[p] == "power_out" for p in n["pins"])
            for i, p in enumerate(either):
                self.type[p] = "power_in" if gives or i else "power_out"
                ways.pop(self.rail[p], None)
            if either and not gives and n["id"] not in given:
                given.add(n["id"])
                goes_on([n["id"]])

    def _rings(self) -> set:
        """The lines with wires that close a ring, also if it goes through plugs or servos and its stretches have different names."""
        between = defaultdict(set)                                  # the two ends of a wire → the lines it is of
        for ident, n in self.nets.items():
            for w in self.wires.get(ident, ()) if n["function"] == "power" else ():
                if w["from"] in self.rail and w["to"] in self.rail and self.rail[w["from"]] != self.rail[w["to"]]:
                    between[frozenset((self.rail[w["from"]], self.rail[w["to"]]))].add(ident)
        near = defaultdict(list)
        for a, b in between:
            near[a].append(b)
            near[b].append(a)
        back, depth = {}, {}                                        # a tree that gets everywhere: any wire out of it closes a ring
        for start in near:
            if start not in depth:
                depth[start], order = 0, [start]
                for node in order:                                  # it grows as it is gone through
                    for other in near[node]:
                        if other not in depth:
                            back[other], depth[other] = node, depth[node] + 1
                            order.append(other)
        closed, top = set(), Joined()                               # what is already in a ring is gone past in one step
        for ident, n in self.nets.items():                          # and a line on both sides of a plug, joined also without it, is another one
            sides = {(self.rail[p], p.rsplit(".", 1)[0]) for p in n["pins"] if n["function"] == "power" and self.kind(p) in PASSES}
            if len({r for r, _ in sides}) < len(sides) and self.wires.get(ident) and self.line(ident) not in self.blind:
                closed.add(ident)
        for a, b in between:
            if back.get(a) == b or back.get(b) == a:
                continue
            closed |= between[frozenset((a, b))]
            a, b = top.of(a), top.of(b)
            while a != b:
                if depth[a] < depth[b]:
                    a, b = b, a
                closed |= between[frozenset((a, back[a]))]
                top.up[a] = top.of(back[a])
                a = top.of(a)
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
            self._takers[n] = sorted({p.split(":")[0] for p in into if self.pin[p]["function"] != "ground"})
            for p in into:
                self._ways_in[p.split(":")[0], n].append(self.rail[p])
                self._gets_in.add((self.rail[p], n))
        self._given_by = {c: defaultdict(list) for c in self.part}
        for p, kind in self.type.items():
            for n in self.on.get(p, ()) if kind == "power_out" else ():
                self._given_by[p.split(":")[0]][n].append(p)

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
            after[r] = [n for p in self.with_rail[r] if self.type[p] == "power_in" for n in self.on.get(p, ())]
        nothing = (None, None, False, ())
        self._gets, group = {}, {}                                  # line → (volts, the same with what the design says, whether some are not known, by what pins)
        for i, together in enumerate(in_order(after)):
            group.update(dict.fromkeys(together, i))
            comes = [self._gets[m] for m in {group[m]: m for n in together for m in after[n] if group[m] != i}.values()]
            for n in together:
                if n not in self.nets:
                    continue
                own = [p for p in self._feeders[n] if not self.passes(p)]
                known = [gives for p in own if (gives := self._gives(p))]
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

    def _gives(self, pin: str) -> tuple | None:
        """(least, most) this pin gives of itself."""
        figures, level = self.part[pin.split(":")[0]]["electrical"], self.pin[pin]["level_v"]
        both = (figures["supply_min_v"]["value"], figures["supply_max_v"]["value"]) if self.kind(pin) == "battery" else (level, level)
        return None if None in both else both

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
        ranges = [self._gives(p) for p in by]
        return None if None in ranges else widest(ranges), by

    def volts(self, net: str) -> tuple | None:
        """(least, most) this line may have: that of what feeds it, or what the design says if nobody does."""
        said = self.nets[net]["voltage_v"]
        return self._gets[net][1] or (None if said is None else (said, said))

    def _downstream(self):
        """What is taken from each line with all that hangs from it, from the last ones to the first: each line counts once, though it is got to by two
        ways. A regulator takes what is taken from the lines it feeds, at their voltage; if it feeds itself, without what it takes."""
        after = {n: list({self.rail[p]: 0 for p in x["pins"] if self.type[p] == "power_in" and self.pin[p]["function"] != "ground"}) for n, x in self.nets.items()}
        for r in {r: 0 for rails in list(after.values()) for r in rails}:
            after[r] = list({n: 0 for p in self.with_rail[r] if self.type[p] == "power_out" and self.passes(p) for n in self.on.get(p, ())})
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

        feeds = {c: [n for n, pins in self._given_by[c].items() if not self.handed.issuperset(pins)] for c, part in self.part.items() if part["kind"] == "regulator"}
        self._members = list(self.components)
        one = {c: 1 << i for i, c in enumerate(self._members)}      # and one of components, another
        self._takes, self._load, fed_from = {}, {}, defaultdict(list)
        for n, takers in self._takers.items():
            for c in takers:
                if c in feeds:
                    fed_from[c].append(n)
                else:
                    amps = self._own(c, n)
                    self._takes[c, n] = (0.0, one[c]) if amps is None else (amps, 0)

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
                watts, blind = 0.0, 0
                for n in feeds[c]:
                    (amps, more), gives = self._sum(self._reach[self._group[n]], [self._group[n]]), self.volts(n)
                    blind |= more | (one[c] if amps and not gives else 0)
                    watts += amps * gives[1] if gives else 0
                for n in fed_from[c]:
                    volts = self.volts(n)
                    known = volts and volts[0] > 0
                    self._takes[c, n] = (watts / volts[0] / EFFICIENCY if known else 0.0, blind | (one[c] if watts and not known else 0))
                    if n in self._load:                             # it feeds itself
                        load(n)
            for k in sorted({self._group[x] for x in together if not isinstance(x, tuple)}):
                self._total[k] = self._sum(self._reach[k], kids[k], inside[k])

    def _sum(self, lines: int, groups: list, own: list = ()) -> tuple[float, int]:
        """What is taken from these lines, that are those of some groups and some others. Those that are in two groups count once."""
        if all(k in self._total for k in groups) and sum(ones(self._reach[k]) for k in groups) + len(own) == ones(lines):
            return summed([self._total[k] for k in groups] + [self._load[n] for n in own])
        return summed([self._load[n] for n, b in zip(self._names, reversed(bin(lines)[2:])) if b == "1" and n in self._load])

    def _own(self, component: str, net: str) -> float | None:
        """What a component that is not a regulator takes from this line for itself, or None if it is not known."""
        part, settings, volts = self.part[component], self.components[component]["settings"], self.volts(net)
        if part["kind"] in PASSES:
            return 0.0
        if "max_a" in settings:
            return settings["max_a"]
        if "max_power_w" in settings and volts and volts[0] > 0:
            return settings["max_power_w"] / volts[0]
        return part["electrical"]["max_a"]["value"]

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
