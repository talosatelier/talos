"""The voltage between two points of a design, going from one to the other by the supplies there are in between. None of them is «the» ground: a
part only knows what gets to it over its own."""

from __future__ import annotations

from collections import defaultdict

TURNS = 40                                                          # up and down again, from one stack of supplies to another: past this many, not known


def widest(ranges) -> tuple | None:
    """(the least, the most) of some (least, most), leaving out those that are not known."""
    known = [r for r in ranges if r]
    return (min(r[0] for r in known), max(r[1] for r in known)) if known else None


def plus(a: tuple | None, b: tuple | None) -> tuple | None:
    """(the least, the most) of two things one on top of the other, if both are known."""
    return None if None in (a, b) else (a[0] + b[0], a[1] + b[1])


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


class Volts:
    def __init__(self, supplies: list, diodes: list, grounds: list):
        """`supplies`: (the point of its plus, that of its minus, (least, most) volts or None). `diodes`: (from, to). `grounds`: the points that are
        a line of ground. A minus that is None is that of whoever does not say it: any ground."""
        self.grounds, self._over = list(dict.fromkeys(grounds)), {}
        self.under, self.above, self.comes = defaultdict(list), defaultdict(list), defaultdict(list)
        for at, minus, volts in supplies:
            if at != minus:                                         # a short circuit: it holds nothing up
                self.under[at].append((minus, volts))
                self.above[minus].append((at, volts))
        diodes = [(a, b) for a, b in diodes if a != b]
        order = self._sorted(diodes)
        for held in (True, False):                                  # one that closes a ring only lets a voltage through against its supplies: it is left out
            rings = {x: i for i, together in enumerate(order) if len(together) > 1 for x in together}
            if rings:
                diodes = [(a, b) for a, b in diodes if a not in rings or rings[a] != rings.get(b) or (held and b not in self.under and b not in self.above)]
                order = self._sorted(diodes)
        for a, b in diodes:
            self.comes[b].append(a)
        self.order = [together[0] for together in order if len(together) == 1]     # those that are one on top of the other in a ring are at no voltage
        self.live = {at for at in self.under}                       # the points something gives a voltage to
        for at in self.order:
            if self.live.intersection(self.comes.get(at, ())):
                self.live.add(at)

        self._isles()

    def _isles(self):
        """What no supply and no diode joins is worked out apart, once for each isle, and not again for each point: a chain of 500 regulators, each one
        with its ground, has 500. `_isle`: point → the number of its own; and of each one, its points in order, its grounds and what is under it all."""
        to = {}

        def top(x):
            while to.setdefault(x, x) != x:
                to[x] = x = to[to[x]]
            return x
        for x, ways in self.under.items():
            for minus, _ in ways:
                to[top(minus)] = top(x)
        for x, ways in self.comes.items():
            for a in ways:
                to[top(a)] = top(x)
        points, number = defaultdict(list), {}
        for x in self.order:
            points[number.setdefault(top(x), len(number))].append(x)
        self._isle = {x: i for i, xs in points.items() for x in xs}
        for x in list(to):                                          # those of a ring of supplies are at no voltage, and are of the isle all the same
            self._isle.setdefault(x, number.setdefault(top(x), len(number)))
        self._up = {i: [(x, self.under.get(x, ()), self.comes.get(x, ())) for x in xs if x in self.under or x in self.comes] for i, xs in points.items()}
        self._down = {i: [(x, self.above[x]) for x in reversed(xs) if x in self.above] for i, xs in points.items()}
        self._low = {i: [x for x in xs if x not in self.under] for i, xs in points.items()}
        held = {*self.above, *self.grounds}                         # and what only a diode starts from, and nothing feeds, is no ground: it is at no voltage that is known
        self._base = {i: [x for x in xs if x not in self.under and x not in self.comes and x in held] for i, xs in points.items()}
        self._ground = defaultdict(list)
        for x in self.grounds:
            self._ground[self._isle.get(x)].append(x)
        self._whole = {}                                            # isle → its voltages over the ground of all

    def _sorted(self, diodes: list) -> list:
        after = defaultdict(list)
        for at, ways in self.under.items():
            after[at] += [minus for minus, _ in ways]
        for a, b in diodes:
            after[b].append(a)
        for x in [m for ways in after.values() for m in ways]:
            after.setdefault(x, [])
        return in_order(after)

    def between(self, at, to) -> tuple[tuple | None, bool]:
        """((least, most) volts of a point over another one, whether they are those of all that feeds it). None if they are not known."""
        if at == to:
            return (0.0, 0.0), True
        if to not in self._over:
            self._over[to] = self._from(to)
        known, dark, low = self._over[to]
        isle = self._isle.get(at)
        if isle is not None and isle != self._isle.get(to):         # on another one: both have their ground on that of all
            if isle not in self._whole:
                self._whole[isle] = self._rest(isle, {}, set(), (0.0, 0.0))
            known, dark = self._whole[isle]
            return plus(low, known.get(at)), at not in dark
        return known.get(at) or (low if isle is None and (at is None or at in self._ground[None]) else None), at not in dark

    def _from(self, to) -> tuple[dict, set, tuple]:
        """The voltage of each point of its isle over this one, and that of the ground of all."""
        known, dark, isle = {to: (0.0, 0.0), **({None: (0.0, 0.0)} if to in self.grounds else {})}, set(), self._isle.get(to)     # any ground, over one of them
        self._settle(known, dark, isle)
        back, before = [to] if to not in self.under else [], len(known)     # past a diode: it is at what gets to it, and from there the rest is known
        for b in back:
            if new := [a for a in self.comes.get(b, ()) if a in self.live and a not in known]:
                known.update(dict.fromkeys(new, known[b]))
                back += [a for a in new if a not in self.under]
        if len(known) > before:
            self._settle(known, dark, isle)
        low = (0.0, 0.0) if to is None else widest(known[x] for x in self._ground.get(isle, ()) if x in known) or widest(known[x] for x in self._low.get(isle, ()) if x in known) or (0.0, 0.0)
        return *self._rest(isle, known, dark, low), low

    def _rest(self, isle, known: dict, dark: set, low: tuple) -> tuple[dict, set]:
        """Two grounds that no supply joins are taken as one: that they are not is of another rule."""
        for lot in (self._ground, self._base):
            if rest := [x for x in lot.get(isle, ()) if x not in known and not any(volts is None and p in known for p, volts in self.above.get(x, ()))] if isle is not None else ():      # under one that is known by nobody knows how much, it is not known
                known.update(dict.fromkeys(rest, low))
                self._settle(known, dark, isle)
        return known, dark

    def _settle(self, known: dict, dark: set, isle):
        for _ in range(TURNS):
            before = len(known)
            for at, ways, comes in self._up.get(isle, ()):                      # going up: each one after those it is over
                if at in known or not (any(m in known for m, _ in ways) or any(a in known for a in comes)):
                    continue
                there = [plus(known[minus], volts) for minus, volts in ways if minus in known]
                blind = None in there
                through = [known[a] for a in comes if a in known and a in self.live]
                there = [v for v in there if v]                     # two side by side, which `supplies_in_parallel` says: the one that gives more is what there is
                volts = (max(v[0] for v in there), max(v[1] for v in there)) if there else widest(through)
                if volts is None:
                    continue
                if through:                                         # what comes by a diode can only push up what is already there
                    volts = volts[0], max(volts[1], *(v[1] for v in through))
                known[at] = volts
                if blind or any(a in dark for a in (*(m for m, _ in ways), *comes)) or any(a in self.live and a not in known for a in comes):
                    dark.add(at)
            if len(known) == before and _:
                return
            middle = len(known)
            for at, over in self._down.get(isle, ()):                           # and going down: a supply whose plus is known, and its minus is not
                if at not in known and any(p in known for p, _ in over) and (volts := widest((known[p][0] - v[1], known[p][1] - v[0]) for p, v in over if p in known and v)):
                    known[at] = volts
            if len(known) == middle:
                return

    def stack(self, at) -> list:
        """The points that stand on this one, one supply on top of another."""
        out = [at]
        for x in out:                                               # it grows as it is gone through
            out += [p for p, _ in self.above.get(x, ()) if p not in out]
        return out[1:]
