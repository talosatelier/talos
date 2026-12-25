"""Draws the cables of an example: each one follows a smooth line through the points it is given, and its wires go side by side around that
line, without touching, from their pin to their pin."""

from __future__ import annotations

import math

from .. import harness
from ..library import way_at

STEP = 3.0                                                          # mm between the points of a wire


def add(*vs):
    return [sum(c) for c in zip(*vs)]


def times(k, v):
    return [k * c for c in v]


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def unit(v):
    long = math.hypot(*v)
    return [c / long for c in v]


class Frame:
    """Where something is: `at` its origin, and `rows` those of its rotation, as in the design."""
    def __init__(self, at, x=(1, 0, 0), y=(0, 1, 0)):
        x, y = unit(x), unit(y)
        self.at, self.rows = list(at), [list(r) for r in zip(x, y, cross(x, y))]

    def turn(self, v):
        return [dot(r, v) for r in self.rows]

    def __call__(self, *p):
        return add(self.turn(p), self.at)

    def inside(self, p):
        """The other way round: a point of the assembly, in this frame."""
        d = add(p, times(-1, self.at))
        return [sum(self.rows[i][k] * d[i] for i in range(3)) for k in range(3)]


def evenly(line: list, count: int) -> list:
    """The same line, with this many points at the same distance."""
    far = [0.0]
    for a, b in zip(line, line[1:]):
        far.append(far[-1] + math.dist(a, b))
    out, i = [], 0
    for k in range(count):
        want = far[-1] * k / (count - 1)
        while i < len(line) - 2 and far[i + 1] < want:
            i += 1
        u = (want - far[i]) / ((far[i + 1] - far[i]) or 1)
        out.append(add(times(1 - u, line[i]), times(u, line[i + 1])))
    return out


def rod(line: list, first: list, last: list, via: list, hold: float) -> list:
    """The line that a springy rod takes, held at its ends with their direction, and with a spring of stiffness `hold` from it to each point
    of `via`. The least bending, solved at once: a system of five diagonals."""
    n, h = len(line), math.dist(line[0], line[1])
    fixed = {0: line[0], 1: add(line[0], times(h, first)), n - 2: add(line[-1], times(-h, last)), n - 1: line[-1]}
    k = 1 / h ** 3
    main, one, two = [0.0] * n, [0.0] * n, [0.0] * n                # the diagonal, and the two over it
    right = [[0.0] * 3 for _ in range(n)]
    for i in range(1, n - 1):
        for j, c in ((i - 1, 1), (i, -2), (i + 1, 1)):
            main[j] += k * c * c
        one[i - 1] -= 2 * k
        one[i] -= 2 * k
        two[i - 1] += k
    for v in via:
        i = min(range(2, n - 2), key=lambda j: math.dist(line[j], v))
        main[i] += hold
        right[i] = add(right[i], times(hold, v))
    free = range(2, n - 2)
    for i in free:                                                  # what the fixed ones pull goes to the other side
        for j, c in ((i - 2, two[i - 2]), (i - 1, one[i - 1]), (i + 1, one[i]), (i + 2, two[i])):
            if j in fixed:
                right[i] = add(right[i], times(-c, fixed[j]))
    d, l1, l2 = {}, {}, {}
    for i in free:
        l2[i] = two[i - 2] / d[i - 2] if i - 2 in d else 0.0
        l1[i] = (one[i - 1] - (l2[i] * d[i - 2] * l1[i - 1] if i - 2 in d else 0.0)) / d[i - 1] if i - 1 in d else 0.0
        d[i] = main[i] - (l1[i] ** 2 * d[i - 1] if i - 1 in d else 0.0) - (l2[i] ** 2 * d[i - 2] if i - 2 in d else 0.0)
        for j, c in ((i - 1, l1[i]), (i - 2, l2[i])):
            if j in d:
                right[i] = add(right[i], times(-c, right[j]))
    out = [fixed.get(i) for i in range(n)]
    for i in reversed(free):
        v = times(1 / d[i], right[i])
        for j, c in ((i + 1, l1), (i + 2, l2)):
            if j in d:
                v = add(v, times(-c[j], out[j]))
        out[i] = v
    return out


def through(points: list, first: list, last: list, radius: float) -> list:
    """A smooth line from the first point to the last one, close to those in between: as close as it can without bending under `radius`."""
    hold, line = 0.3, points
    for _ in range(14):
        for _ in range(3):
            count = max(8, round(harness.length(line) / STEP) + 1)
            line = rod(evenly(line, count), first, last, points[1:-1], hold)
        if (harness.tightest(line) or radius) >= radius:
            break
        hold /= 2.2
    return line


def ends(component: dict, part: dict, pin: str) -> tuple[list, list]:
    """Where a wire of this pin starts and towards where it leaves, in the assembly."""
    name, way = pin.rsplit(".", 1)
    k = next(k for k in part["connectors"] if k["id"] == name)
    where = Frame(component["position_mm"])
    where.rows = component["rotation"]
    return where(*way_at(k, int(way))), where.turn(k["out"])


def smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def bundle(starts: list, finishes: list, via: list, d: float, radius: float, pitch: float | None = None, gap: float = 1.25,
           open_mm: float = 22.0) -> list:
    """The path of each wire of a cable. `starts` and `finishes`: (point, direction out) of each one. `via`: the points the cable goes through.
    `radius`: the least it may bend. `pitch`: how long each turn is, if it is twisted."""
    count = len(starts)
    a, b = (times(1 / count, add(*(p for p, _ in side))) for side in (starts, finishes))
    out_a, out_b = starts[0][1], finishes[0][1]
    line = through([a, *via, b], unit(out_a), unit(times(-1, out_b)), radius)
    along = [unit(add(q, times(-1, p))) for p, q in zip([line[0], *line], [*line[1:], line[-1]])]
    along[0], along[-1] = unit(out_a), unit(times(-1, out_b))
    side = [unit(cross(along[0], [0.31, 0.47, 0.83]))]              # carried along the line without turning around it
    for t in along[1:]:
        s = add(side[-1], times(-dot(side[-1], t), t))
        side.append(unit(s))
    up = [cross(t, s) for t, s in zip(along, side)]
    travelled = [0.0]
    for p, q in zip(line, line[1:]):
        travelled.append(travelled[-1] + math.dist(p, q))
    total = travelled[-1]
    in_a = [(dot(add(p, times(-1, a)), side[0]), dot(add(p, times(-1, a)), up[0])) for p, _ in starts]
    in_b = [(dot(add(p, times(-1, b)), side[-1]), dot(add(p, times(-1, b)), up[-1])) for p, _ in finishes]
    # Their places around the line: in a row, or as close as they go if they are twisted. Turned to be as in the pins of each end
    wide = gap * d
    if count == 1:
        places = [(0.0, 0.0)]
    elif pitch and count == 3:
        r = wide / math.sqrt(3)
        order = sorted(range(3), key=lambda i: math.atan2(in_a[i][1], in_a[i][0]) if math.hypot(*in_a[i]) > 1e-6 else 0)
        places = [(0.0, 0.0)] * 3
        for k, i in enumerate(order):
            places[i] = (r * math.cos(2 * math.pi * k / 3), r * math.sin(2 * math.pi * k / 3))
    else:
        far = max(range(count), key=lambda i: math.hypot(*in_a[i]))
        axis = in_a[far]
        rank = sorted(range(count), key=lambda i: in_a[i][0] * axis[0] + in_a[i][1] * axis[1])
        places = [(0.0, 0.0)] * count
        for k, i in enumerate(rank):
            places[i] = ((k - (count - 1) / 2) * wide, 0.0)

    def turned_to(pins):
        s = sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(places, pins))
        c = sum(p[0] * q[0] + p[1] * q[1] for p, q in zip(places, pins))
        return math.atan2(s, c)
    start, finish = turned_to(in_a), turned_to(in_b)
    turn = (finish - start + math.pi) % (2 * math.pi) - math.pi
    if pitch:
        turn += 2 * math.pi * round(total / pitch)
    opens = min(open_mm, total * 0.4)
    paths = [[] for _ in starts]
    for p, s, u, far in zip(line, side, up, travelled):
        angle = start + turn * (smooth(far / total) if not pitch else far / total)
        c, n = math.cos(angle), math.sin(angle)
        near_a, near_b = 1 - smooth(far / opens), 1 - smooth((total - far) / opens)
        for i, (x, y) in enumerate(places):
            x, y = x * c - y * n, x * n + y * c
            x += near_a * (in_a[i][0] - x) + near_b * (in_b[i][0] - x)
            y += near_a * (in_a[i][1] - y) + near_b * (in_b[i][1] - y)
            paths[i].append(add(p, times(x, s), times(y, u)))
    for path, (p, _), (q, _) in zip(paths, starts, finishes):
        path[0], path[-1] = p, q
    return [[[round(c, 2) for c in p] for p in path] for path in paths]
