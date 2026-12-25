"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

from collections import defaultdict

from .harness import measure

SIGNALS = ("gpio", "pwm", "i2c", "spi", "uart", "servo", "control")   # lines whose voltage is that of a 1
PASSES = ("fuse", "switch", "estop", "distribution", "connector")  # what goes in comes out: its links join the way in with the way out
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
        for n in self.whole.values():
            self._stretches(n)
        self.on = defaultdict(list)                                 # pin → its nets
        for n in self.nets.values():
            for p in n["pins"]:
                self.on[p].append(n["id"])
        self.handed = set()                                         # supply pins that hand on what gets in by another one of their part
        self._through()
        for pins in self.with_rail.values():                        # lines that a part joins, such as a bus that goes in and out of it
            nets = [n for p in pins for n in self.on.get(p, ()) if self.nets[n]["function"] not in ("power", "ground")]
            if nets:
                self.bus_of.join(nets)
        self.measured = {w["id"]: measure(w) for w in design["wires"]}
        self._volts, self._takes = {}, {}                           # worked out once
        self.ringed = self._rings()
        self.buses = defaultdict(list)
        for n in self.nets:
            self.buses[self.bus_of.of(n)].append(n)

    def _stretches(self, net: dict):
        """A supply line that keeps its name past a plug, a fuse or a servo of a chain is one line for each stretch, as if its author had given
        them different names: what goes through a part is what hangs from it. Its wires say where each one ends. Without all of them nobody
        knows (`blind`: the parts it cannot be said of), and the line is left whole."""
        wires = [w for w in self.design["wires"] if w["net"] == net["id"]]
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

        def goes_on(start):
            left = list(start)
            while left:
                for p in self.nets[left.pop(0)]["pins"]:
                    if self.rail[p] in seen or not lines[p]:
                        continue
                    if self.kind(p) in PASSES:
                        same = [q for q in self.with_rail[self.rail[p]] if self.type[q] == "passive" and lines[q]]
                    else:
                        same = [q for q in self.with_rail[self.rail[p]] if self.pin[q]["function"] == "power" and self.type[q] in ("power_in", "bidir") and lines[q]]
                        if len({n for q in same for n in lines[q]}) < 2:
                            continue
                    if p not in same:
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

    def called(self, nets) -> str:
        """The names of some lines, each one once."""
        return ", ".join(dict.fromkeys(f"«{self.nets[n]['name']}»" for n in nets))

    def passes(self, pin: str) -> bool:
        """Whether what this pin gives comes from another one of its part."""
        return self.kind(pin) in PASSES or pin in self.handed

    def name(self, component: str) -> dict:
        return self.components[component]["label"]

    def kind(self, pin: str) -> str:
        return self.part[pin.split(":")[0]]["kind"]

    def pins_of(self, nets) -> list:
        return [(p, self.pin[p]) for n in nets for p in self.nets[n]["pins"]]

    def feeders(self, net: str) -> list:
        """The pins that give voltage to this line."""
        return [p for p in self.nets[net]["pins"] if self.type[p] == "power_out"]

    def _other_side(self, pin: str, kind: str) -> list:
        """The lines at the other side of a fuse, a switch… : those of its pins of this type."""
        return [n for p in self.with_rail[self.rail[pin]] if self.type[p] == kind for n in self.on.get(p, ())]

    def _goes_on_to(self, component: str, net: str) -> set:
        """The lines that this component feeds with what it gets from this one, as it is."""
        return {n for p in self.nets[net]["pins"] if p.startswith(f"{component}:") and self.type[p] == "power_in"
                for q in self.with_rail[self.rail[p]] if self.type[q] == "power_out" and self.passes(q) for n in self.on.get(q, ())} - {net}

    def _all_from(self, nets, next_ones) -> list:
        """These lines and those that follow them, each one once: a design may close rings."""
        found, left = dict.fromkeys(nets), list(nets)
        while left:
            for n in next_ones(left.pop()):
                if n not in found:
                    found[n] = None
                    left.append(n)
        return list(found)

    def _before(self, net: str) -> list:
        return self._all_from([net], lambda n: [m for p in self.feeders(n) if self.passes(p) for m in self._other_side(p, "power_in")])

    def fed(self, net: str) -> bool:
        """Whether voltage gets to it from something that has it, and not only from a fuse with nothing before it."""
        return any(not self.passes(p) for n in self._before(net) for p in self.feeders(n))

    def _gives(self, pin: str) -> tuple | None:
        """(least, most) this pin gives of itself."""
        figures, level = self.part[pin.split(":")[0]]["electrical"], self.pin[pin]["level_v"]
        both = (figures["supply_min_v"]["value"], figures["supply_max_v"]["value"]) if self.kind(pin) == "battery" else (level, level)
        return None if None in both else both

    def behind(self, net: str) -> tuple[tuple | None, list]:
        """The same as `given`, of a line that is not of supply and gets its voltage by a passive pin that is one inside its part."""
        ranges, by = [], []
        for p in self.nets[net]["pins"]:
            if self.type[p] == "passive":
                lines = {n for q in self.with_rail[self.rail[p]] for n in self.on.get(q, ()) if self.nets[n]["function"] == "power"}
                known = [gives for n in sorted(lines) if (gives := self.given(n)[0])]
                if known:
                    ranges += known
                    by.append(p)
        return (min(r[0] for r in ranges), max(r[1] for r in ranges)) if ranges else None, by

    def given(self, net: str) -> tuple[tuple | None, list]:
        """((least, most) volts that what feeds this line gives it, whatever the design says; the pins that do). None if it is not known of all."""
        function = self.nets[net]["function"]
        if function == "ground":
            return (0.0, 0.0), []
        if function == "power":
            by = [p for n in self._before(net) for p in self.feeders(n) if not self.passes(p)]
        else:
            by = [p for p in self.nets[net]["pins"] if function in SIGNALS and self.type[p] in ("out", "bidir", "open_drain", "power_out")]
            if not by:
                return self.behind(net)
        ranges = [self._gives(p) for p in by]
        return (min(r[0] for r in ranges), max(r[1] for r in ranges)) if ranges and None not in ranges else None, by

    def volts(self, net: str) -> tuple | None:
        """(least, most) this line may have: that of what feeds it, or what the design says if nobody does."""
        if net not in self._volts:
            ranges = []
            for n in self._before(net):
                known = [r for p in self.feeders(n) if not self.passes(p) and (r := self._gives(p))]
                said = self.nets[n]["voltage_v"]
                if not known and said is not None and not any(self.passes(p) for p in self.feeders(n)):
                    known = [(said, said)]
                ranges += known
            said = self.nets[net]["voltage_v"]
            self._volts[net] = (min(r[0] for r in ranges), max(r[1] for r in ranges)) if ranges else None if said is None else (said, said)
        return self._volts[net]

    def asks(self, component: str, net: str) -> tuple[float, set]:
        """(amperes a component may take from this line, with what hangs from it further on, and components of which it is not known)."""
        amps, unknown = self._own(component, net)
        more, blind = self._loads(self._goes_on_to(component, net), but=net)
        return amps + more, unknown | blind

    def asked(self, net: str) -> tuple[float, set]:
        """(amperes that everything on this line may take at once, components of which it is not known)."""
        return self._loads([net])

    def _loads(self, nets, but: str | None = None) -> tuple[float, set]:
        """What takes everything that hangs from these lines, each thing once."""
        every = self._all_from(nets, lambda n: [m for c in self.takers(n) for m in self._goes_on_to(c, n) if m != but])
        each = [self._own(c, n) for n in every for c in self.takers(n)]
        return sum(amps for amps, _ in each), set().union(*(unknown for _, unknown in each))

    def _own(self, component: str, net: str) -> tuple[float, set]:
        """What it takes for itself. Of a regulator, that of what it feeds, at its voltage."""
        if (component, net) not in self._takes:
            self._takes[component, net] = 0.0, set()                # a regulator that feeds itself ends here
            self._takes[component, net] = self._worked_out(component, net)
        return self._takes[component, net]

    def _worked_out(self, component: str, net: str) -> tuple[float, set]:
        part, settings, volts = self.part[component], self.components[component]["settings"], self.volts(net)
        if part["kind"] in PASSES:
            return 0.0, set()
        if part["kind"] == "regulator":
            total, unknown = 0.0, set()
            for n, pins in self.given_by(component).items():
                if self.handed.issuperset(pins):
                    continue
                amps, more = self.asked(n)
                unknown |= more
                gives = self.volts(n)
                if amps and not (volts and gives and volts[0] > 0):
                    unknown.add(component)
                elif amps:
                    total += amps * gives[1] / volts[0] / EFFICIENCY
            return total, unknown
        if "max_a" in settings:
            return settings["max_a"], set()
        if "max_power_w" in settings and volts and volts[0] > 0:
            return settings["max_power_w"] / volts[0], set()
        most = part["electrical"]["max_a"]["value"]
        return (0.0, {component}) if most is None else (most, set())

    def given_by(self, component: str) -> dict:
        """line → the pins of this component that feed it."""
        out = defaultdict(list)
        for x in self.part[component]["pins"]:
            pin = f"{component}:{x['id']}"
            if self.type[pin] == "power_out":
                for n in self.on.get(pin, ()):
                    out[n].append(pin)
        return out

    def takers(self, net: str) -> list:
        return sorted({p.split(":")[0] for p in self.nets[net]["pins"] if self.type[p] == "power_in" and self.pin[p]["function"] != "ground"})

    def wires_of(self, nets) -> list:
        return [w for n in dict.fromkeys(nets) for w in self.wires.get(n, ())]

    def carried(self, net: str) -> dict:
        """wire → amperes it may carry, where its wires go from what feeds the line without closing a ring. Several between the same two ends
        share it out."""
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
            if any(self.type[p] == "power_in" and net in self.on.get(p, ()) for p in self.with_rail[node]):
                total[node] += self.asks(node.split(":")[0], net)[0]
            wires = between[frozenset((node, back[node]))]
            out.update({w: total[node] / len(wires) for w in wires})
            total[back[node]] += total[node]
        return out
