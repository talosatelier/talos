"""The design as the rules need it: what pin is on what line, what is one line inside a part, and what each line gives and asks for."""

from __future__ import annotations

from collections import defaultdict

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

    def fed(self, net: str, seen=()) -> bool:
        """Whether voltage gets to it from something that has it, and not only from a fuse with nothing before it."""
        if net in seen:
            return False
        return any(not self.passes(p) or any(self.fed(n, (*seen, net)) for n in self._other_side(p, "power_in"))
                   for p in self.feeders(net))

    def volts(self, net: str, seen=()) -> tuple | None:
        """(least, most) this line may have: that of what feeds it, or what the design says if nobody does."""
        if net in seen:
            return None
        ranges = []
        for p in self.feeders(net):
            part = self.part[p.split(":")[0]]
            if self.passes(p):
                ranges += [self.volts(n, (*seen, net)) for n in self._other_side(p, "power_in")]
            elif part["kind"] == "battery":
                least, most = (part["electrical"][k]["value"] for k in ("supply_min_v", "supply_max_v"))
                ranges.append((least, most) if least is not None and most is not None else None)
            elif self.pin[p]["level_v"] is not None:
                ranges.append((self.pin[p]["level_v"],) * 2)
        ranges = [r for r in ranges if r]
        if ranges:
            return min(r[0] for r in ranges), max(r[1] for r in ranges)
        said = self.nets[net]["voltage_v"]
        return None if said is None else (said, said)

    def asks(self, component: str, net: str, seen=()) -> tuple[float, set]:
        """(amperes a component may take from this line, with what hangs from it further on, and components of which it is not known)."""
        amps, unknown = self._own(component, net, seen)
        if self.part[component]["kind"] not in PASSES:
            for n in {n for p in self.nets[net]["pins"] if p.startswith(f"{component}:") and self.type[p] == "power_in"
                      for q in self.with_rail[self.rail[p]] if q in self.handed for n in self.on[q]} - {net}:
                more, blind = self.asked(n, (*seen, net))
                amps, unknown = amps + more, unknown | blind
        return amps, unknown

    def _own(self, component: str, net: str, seen=()) -> tuple[float, set]:
        part, settings, volts = self.part[component], self.components[component]["settings"], self.volts(net)
        ways_in = [p for p in self.nets[net]["pins"] if p.startswith(f"{component}:") and self.type[p] == "power_in"]
        if part["kind"] in PASSES or part["kind"] == "regulator":
            out = {n for p in ways_in for n in self._other_side(p, "power_out")} if part["kind"] in PASSES else \
                {n for n, pins in self.given_by(component).items() if not self.handed.issuperset(pins)}
            total, unknown = 0.0, set()
            for n in out - {net}:
                amps, more = self.asked(n, (*seen, net))
                unknown |= more
                if part["kind"] == "regulator" and amps:
                    gives = self.volts(n)
                    if not volts or not gives or not volts[0]:
                        unknown.add(component)
                        continue
                    amps *= gives[1] / volts[0] / EFFICIENCY
                total += amps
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

    def asked(self, net: str, seen=()) -> tuple[float, set]:
        """(amperes that everything on this line may take at once, components of which it is not known)."""
        if net in seen:
            return 0.0, set()
        total, unknown = 0.0, set()
        for c in self.takers(net):
            amps, more = self.asks(c, net, seen)
            total, unknown = total + amps, unknown | more
        return total, unknown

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
        out, seen, ring = {}, set(), False

        def below(node, back):
            nonlocal ring
            if node in seen:
                ring = True
                return 0.0
            seen.add(node)
            pins = self.with_rail[node]
            takes = any(self.type[p] == "power_in" and net in self.on.get(p, ()) for p in pins) and node not in roots
            total = self.asks(node.split(":")[0], net)[0] if takes else 0.0
            for other in near[node] - {back}:
                amps = below(other, node)
                for w in between[frozenset((node, other))]:
                    out[w] = amps / len(between[frozenset((node, other))])
                total += amps
            return total
        below(roots.pop(), None)
        return {} if ring else out
