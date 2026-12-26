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
        if to not in self._over:
            self._over[to] = self._from(to)
        known, dark = self._over[to]
        return known.get(at), at not in dark

    def _from(self, to) -> tuple[dict, set]:
        """The voltage of each point over this one. Two grounds that no supply joins are taken as one: that they are not is of another rule."""
        known, dark = {to: (0.0, 0.0)}, set()
        self._settle(known, dark)
        back = [to] if to not in self.under else []                 # past a diode: it is at what gets to it, and from there the rest is known
        for b in back:
            if new := [a for a in self.comes.get(b, ()) if a in self.live and a not in known]:
                known.update(dict.fromkeys(new, known[b]))
                back += [a for a in new if a not in self.under]
        if len(back) > 1 or len(known) > 1:
            self._settle(known, dark)
        for lot in (self.grounds, (None, *(x for x in self.order if x not in self.under and x not in self.comes))):
            if rest := [x for x in lot if x not in known]:
                low = widest(known[x] for x in self.grounds if x in known) or widest(known[x] for x in self.order if x in known and x not in self.under) or (0.0, 0.0)
                known.update(dict.fromkeys(rest, low))
                self._settle(known, dark)
        return known, dark

    def _settle(self, known: dict, dark: set):
        for _ in range(TURNS):
            before = len(known)
            for at in self.order:                                   # going up: each one after those it is over
                if at in known:
                    continue
                ways = self.under.get(at, ())
                there = [plus(known[minus], volts) for minus, volts in ways if minus in known]
                blind = None in there
                through = [known[a] for a in self.comes.get(at, ()) if a in known and a in self.live]
                there = [v for v in there if v]                     # two side by side, which `supplies_in_parallel` says: the one that gives more is what there is
                volts = (max(v[0] for v in there), max(v[1] for v in there)) if there else widest(through)
                if volts is None:
                    continue
                if through:                                         # what comes by a diode can only push up what is already there
                    volts = volts[0], max(volts[1], *(v[1] for v in through))
                known[at] = volts
                if blind or any(a in dark for a in (*(m for m, _ in ways), *self.comes.get(at, ()))) or any(a in self.live and a not in known for a in self.comes.get(at, ())):
                    dark.add(at)
            if len(known) == before and _:
                return
            middle = len(known)
            for at in reversed(self.order):                         # and going down: a supply whose plus is known, and its minus is not
                if at not in known and (volts := widest((known[p][0] - v[1], known[p][1] - v[0]) for p, v in self.above.get(at, ()) if p in known and v)):
                    known[at] = volts
            if len(known) == middle:
                return

    def stack(self, at) -> list:
        """The points that stand on this one, one supply on top of another."""
        out = [at]
        for x in out:                                               # it grows as it is gone through
            out += [p for p, _ in self.above.get(x, ()) if p not in out]
        return out[1:]
