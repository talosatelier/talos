"""The most that may get to each point of a graph, in which each way lets through so much and no more: what a short circuit takes from the supplies before the first thing cuts."""
from __future__ import annotations

import math
from collections import defaultdict

from .circuit import Joined, in_rings


def most_flow(ways: list, start, end) -> tuple[float, list]:
    """(the most that gets from one point to the other by these ways, [(from, to, its limit, its names)], the names of those that limit it). Without a limit, infinite."""
    left, near = defaultdict(float), defaultdict(dict)
    for a, b, most, _ in ways:
        if a != b:
            left[a, b] += most
            near[a][b] = near[b][a] = None
    total = 0.0
    while True:
        back, order = {start: None}, [start]
        for a in order:                                             # it grows as it is gone through
            ahead = [b for b in near[a] if b not in back and left[a, b] > 1e-9]
            back.update(dict.fromkeys(ahead, a))
            order += ahead
        if end not in back:
            return total, list(dict.fromkeys(name for a, b, _, names in ways for name in names if a in back and b not in back))
        way = [end]
        while way[-1] != start:
            way.append(back[way[-1]])
        steps = list(zip(way[1:], way))
        if (amps := min(left[s] for s in steps)) == math.inf:
            return math.inf, []
        total += amps
        for a, b in steps:
            left[a, b] -= amps
            left[b, a] += amps


def _add(some: list) -> tuple[float, list]:
    return sum(amps for amps, _ in some), list(dict.fromkeys(name for _, names in some for name in names))


class Flow:
    """`ways`: [(from, to, its limit, its names)]. `gives`: [(where, how much, its names)], what each supply lets through. Where there is one way alone to each place it is worked out once for them all, from one to the next; where they close
    a ring, in that ring, with what gets to it from out of it."""
    def __init__(self, ways: list, gives: list):
        self.most, self.names, self.gives = defaultdict(float), defaultdict(list), defaultdict(list)
        for a, b, most, names in ways:
            if a != b:
                self.most[a, b] += most
                self.names[a, b] += names
        for a, most, names in gives:
            self.gives[a].append((most, names))
        pairs = {frozenset(pair): pair for pair in self.most}
        rings, self.ring, self.within, self.beside = in_rings(list(pairs.values())), Joined(), defaultdict(list), defaultdict(list)
        for pair in rings:
            self.ring.join(pair)
        for pair, (a, b) in pairs.items():
            if pair in rings:
                self.within[self.ring.of(a)] += [(x, y) for x, y in ((a, b), (b, a)) if (x, y) in self.most]
            else:
                self.beside[a].append(b)
                self.beside[b].append(a)
        self.points = defaultdict(list)                             # a ring, or a point that is of none → its points
        for x in dict.fromkeys((*(x for pair in self.most for x in pair), *self.gives)):
            self.points[self.ring.of(x)].append(x)
        self.by = {}                                                # (from, to), of two that are of no ring → what gets to the second one by the first one
        self._each()

    def _each(self):
        seen, order = set(), []
        for root in self.points:
            if root not in seen:
                seen.add(root)
                left = [(root, None, None)]
                for ring, *_ in left:                               # it grows as it is gone through
                    for x in self.points[ring]:
                        for y in self.beside[x]:
                            if (there := self.ring.of(y)) not in seen:
                                seen.add(there)
                                left.append((there, y, x))
                order.append(left)
        for tree in order:
            for ring, x, up in reversed(tree[1:]):                  # from the ends to the first one, and back
                self._go(x, up)
            for ring, *_ in tree:
                out = [(x, y) for x in self.points[ring] for y in self.beside[x] if (x, y) not in self.by]
                if len(self.points[ring]) == 1 and len(out) > 2:    # of a point that many hang from, what gets there is added up once
                    x, some = self.points[ring][0], self._gets(self.points[ring][0])
                    before, after = [(0.0, [])], [(0.0, [])]
                    for one in some[:-1]:
                        before.append(_add([before[-1], one[1]]))
                    for one in some[:0:-1]:
                        after.append(_add([after[-1], one[1]]))
                    all_but = {y: _add([a, b]) for (y, _), a, b in zip(some, before, reversed(after)) if y is not None}
                    whole = _add([one for _, one in some])
                    for _, y in out:
                        self._go(x, y, all_but.get(y, whole))
                else:
                    for x, y in out:
                        self._go(x, y)

    def _gets(self, x) -> list:
        """[(by whom, how much)] of what gets to a point, but for its ring: None, of its own."""
        return [*((None, one) for one in self.gives.get(x, ())), *((y, self.by[y, x]) for y in self.beside[x] if (y, x) in self.by)]

    def _go(self, x, y, there: tuple | None = None):
        amps, names = there or self._into(x, y)
        most = self.most.get((x, y), 0.0)
        self.by[x, y] = (amps, names) if amps <= most else (most, list(dict.fromkeys(self.names[x, y])))

    def _into(self, x, but) -> tuple[float, list]:
        ring = self.ring.of(x)
        if len(self.points[ring]) == 1:
            return _add([one for y, one in self._gets(x) if y != but])
        ways = [(None, p, amps, names) for p in self.points[ring] if p != but for y, (amps, names) in self._gets(p) if y is None or (y, p) != (but, x)]
        return most_flow([*ways, *((a, b, self.most[a, b], self.names[a, b]) for a, b in self.within[ring] if but not in (a, b))], None, x)

    def into(self, x, but) -> tuple[float, list]:
        """(the most that gets to this point without going through the other one, which it is joined to; who limits it)."""
        return self._into(x, but)
