"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

from collections import defaultdict

SIGNALS = ("gpio", "pwm", "i2c", "spi", "uart", "servo", "control")   # lines whose voltage is that of a 1
PASSES = ("fuse", "switch", "estop", "distribution", "connector")  # what goes in comes out: its links join the way in with the way out
EFFICIENCY = 0.85                                                   # of a regulator, where nobody says it: ours


class Joined:
    """What is joined with what."""
    def __init__(self):
        self.up: dict = {}

    def of(self, x):
        while self.up.setdefault(x, x) != x:
            x = self.up[x]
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
        self.on = defaultdict(list)                                 # pin → its nets
        for n in design["nets"]:
            for p in n["pins"]:
                self.on[p].append(n["id"])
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
        self.handed = set()                                         # supply pins that hand on what gets in by another one of their part
        self._through()
        for n in design["nets"]:                                    # a supply pin that goes both ways gives, unless something else does
            either = [p for p in n["pins"] if self.pin[p]["type"] == "bidir" and self.pin[p]["function"] == "power"]
            given = any(self.type[p] == "power_out" for p in n["pins"])
            for i, p in enumerate(either):
                self.type[p] = "power_in" if given or i else "power_out"
        self._through()
        for pins in self.with_rail.values():                        # lines that a part joins, such as a bus that goes in and out of it
            nets = [n for p in pins for n in self.on.get(p, ()) if self.nets[n]["function"] not in ("power", "ground")]
            if nets:
                self.bus_of.join(nets)
        self._volts, self._takes = {}, {}                           # worked out once
        self.buses = defaultdict(list)
        for n in self.nets:
            self.buses[self.bus_of.of(n)].append(n)

    def _through(self):
        """A fuse or the contact of a switch works both ways: the current gets into it from the side where there is voltage. And so does a
        chain, in which the supply gets into a part by one connector and goes on by another."""
        lines = {p: {n for n in self.on.get(p, ()) if self.nets[n]["function"] == "power"} for p in self.pin}
        loose = [p for p in self.pin if self.type[p] == "passive" and self.kind(p) in PASSES and lines[p]]
        for pins in self.with_rail.values():
            chain = [p for p in pins if self.kind(p) not in PASSES and self.pin[p]["function"] == "power"
                     and self.type[p] in ("power_in", "bidir") and lines[p]]
            if len({n for p in chain for n in lines[p]}) > 1:
                loose += chain
        while True:
            given = {n for p, t in self.type.items() if t == "power_out" for n in self.on.get(p, ())}
            way_in = next((p for p in loose if given & lines[p]), None)
            if way_in is None:
                return
            same = [p for p in self.with_rail[self.rail[way_in]] if p in loose]
            for p in same:
                goes_on = p != way_in and (self.kind(p) in PASSES or not given & lines[p])
                self.type[p] = "power_out" if goes_on else "power_in"
                if goes_on:
                    self.handed.add(p)
            loose = [p for p in loose if p not in same]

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

    def given(self, net: str) -> tuple[tuple | None, list]:
        """((least, most) volts that what feeds this line gives it, whatever the design says; the pins that do). None if it is not known of all."""
        function = self.nets[net]["function"]
        if function == "ground":
            return (0.0, 0.0), []
        if function == "power":
            by = [p for n in self._before(net) for p in self.feeders(n) if not self.passes(p)]
        else:
            by = [p for p in self.nets[net]["pins"] if function in SIGNALS and self.type[p] in ("out", "bidir", "open_drain", "power_out")]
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
        nets = set(nets)
        return [w for w in self.design["wires"] if w["net"] in nets]

    def carried(self, net: str) -> dict:
        """wire → amperes it may carry, where its wires go from what feeds the line without closing a ring. Several between the same two ends
        share it out."""
        roots = {self.rail[p] for p in self.feeders(net)}
        if len(roots) != 1:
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
                if other in back or other == root:
                    return {}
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
