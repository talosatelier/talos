"""Draws the cables of an example: each one follows a smooth line through the points it is given, and its wires go side by side around that
line, without touching, from their pin to their pin."""

from __future__ import annotations

import math

from .. import harness
from ..library import way_at

class TooTight(ValueError):
    """A cable that cannot go through its points without bending too much."""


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


def mirrored(v, n):
    """On the other side of the plane whose normal is `n`."""
    square = dot(n, n)
    return add(v, times(-2 * dot(v, n) / square, n)) if square > 1e-18 else v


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


def nearest(line: list, p: list) -> tuple[int, float]:
    """Which stretch of the line is the closest to the point, and where in it: from 0 to 1."""
    far = [math.dist(p, q) for q in line]
    top, best = far.index(min(far)), (math.inf, 0, 0.0)
    for i in range(max(0, top - 1), min(len(line) - 1, top + 1)):
        ab = add(line[i + 1], times(-1, line[i]))
        t = max(0.0, min(1.0, dot(add(p, times(-1, line[i])), ab) / (dot(ab, ab) or 1)))
        best = min(best, (math.dist(p, add(line[i], times(t, ab))), i, t))
    return best[1:]


def rod(line: list, first: list, last: list, via: list, holds: list) -> list:
    """The line that a springy rod takes, held at its ends with their direction, and with a spring from it to each point of `via`: `holds`
    says how stiff each one is. The least bending, solved at once: a system of five diagonals."""
    n, h = len(line), math.dist(line[0], line[1])
    fixed = {0: line[0], n - 1: line[-1]}
    k = 1 / h ** 3
    main, one, two = [0.0] * n, [0.0] * n, [0.0] * n                # the diagonal, and the two over it
    right = [[0.0] * 3 for _ in range(n)]
    for i in range(1, n - 1):
        for j, c in ((i - 1, 1), (i, -2), (i + 1, 1)):
            main[j] += k * c * c
        one[i - 1] -= 2 * k
        one[i] -= 2 * k
        two[i - 1] += k
    for i, wanted in ((1, add(line[0], times(h, first))), (n - 2, add(line[-1], times(-h, last)))):
        main[i] += 2 * k                                            # the ends keep their direction
        right[i] = add(right[i], times(2 * k, wanted))
    for v, hold in zip(via, holds):
        i, t = nearest(line, v)
        main[i] += hold * (1 - t) ** 2
        main[i + 1] += hold * t ** 2
        one[i] += hold * t * (1 - t)
        right[i] = add(right[i], times(hold * (1 - t), v))
        right[i + 1] = add(right[i + 1], times(hold * t, v))
    free = range(1, n - 1)
    for i in free:                                                  # what the fixed ones pull goes to the other side
        for j, c in ((i - 2, two[max(i - 2, 0)]), (i - 1, one[i - 1]), (i + 1, one[i]), (i + 2, two[i])):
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


def bends(line: list) -> list:
    """The radius of the line at each of its points."""
    return [math.inf, *(harness.tightest(line[i:i + 3]) or math.inf for i in range(len(line) - 2)), math.inf]


def through(points: list, first: list, last: list, radius: float) -> list:
    """A smooth line from the first point to the last one, close to those in between: as close as it can without bending under `radius`.
    Where it would bend more, the points around let go of it little by little. If it does not get there, the line that bends the least: whoever
    uses it has to measure it, as `bundle` does."""
    via, best = points[1:-1], (0.0, points)
    holds = [10.0] * len(via)
    line = points
    for _ in range(60):
        line = rod(evenly(line, max(8, round(harness.length(line) / STEP) + 1)), first, last, via, holds)
        bent = bends(line)
        if min(bent) > best[0]:
            best = min(bent), line
        if min(bent) >= radius:
            break
        for p, r in zip(line, bent):
            if r < radius:
                for i in sorted(range(len(via)), key=lambda i: math.dist(via[i], p))[:2]:
                    holds[i] *= 0.8
    return best[1]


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
           keep: float = 0.0) -> list:
    """The path of each wire of a cable. `starts` and `finishes`: (point, direction out) of each one. `via`: the points the cable goes through.
    `radius`: the least a wire of this `d` may bend, measured as the rules do; the line of the cable bends a bit less, until they all do. If
    there is no way, it is said (`TooTight`), and nothing is drawn. `pitch`: how long each turn is, if it is
    twisted. `keep`: how long the wires stay as far from each other as the pins they come from."""
    best = 0.0
    for more in (1.05, 1.1, 1.2, 1.35, 1.5, 1.8):
        paths = [[[round(c, 2) for c in p] for p in path] for path in wires(starts, finishes, via, d, radius * more, pitch, gap, keep)]
        bend = min(harness.bend(p, d) or math.inf for p in paths)
        if bend >= radius:
            return paths
        best = max(best, bend)
    raise TooTight(f"it bends to {best:.1f} mm, and it may only to {radius:g} mm: move the points it goes through")


def levels(a: list, b: list) -> list:
    """How far out of the row each wire has to go for those that change places not to touch: 0, 1, 2…"""
    def cross(i, j):
        return (a[i] - a[j]) * (b[i] - b[j]) < 0
    out = {}
    for i in sorted(range(len(a)), key=lambda i: -sum(cross(i, j) for j in range(len(a)))):
        out[i] = next(k for k in range(len(a)) if not any(cross(i, j) and out[j] == k for j in out))
    return [out[i] for i in range(len(a))]


def wires(starts: list, finishes: list, via: list, d: float, radius: float, pitch: float | None, gap: float, keep: float) -> list:
    count = len(starts)
    a, b = (times(1 / count, add(*(p for p, _ in side))) for side in (starts, finishes))
    out_a, out_b = unit(starts[0][1]), unit(times(-1, finishes[0][1]))
    line = through([a, *via, b], out_a, out_b, radius)
    along = [unit(add(q, times(-1, p))) for p, q in zip([line[0], *line], [*line[1:], line[-1]])]
    along[0], along[-1] = out_a, out_b
    side = [unit(cross(along[0], [0.31, 0.47, 0.83]))]              # carried along the line without turning around it: two reflections
    for p, q, t, after in zip(line, line[1:], along, along[1:]):
        step = add(q, times(-1, p))
        s = mirrored(side[-1], step)
        side.append(unit(mirrored(s, add(after, times(-1, mirrored(t, step))))))
    up = [cross(t, s) for t, s in zip(along, side)]
    travelled = [0.0]
    for p, q in zip(line, line[1:]):
        travelled.append(travelled[-1] + math.dist(p, q))
    total = travelled[-1]

    def seen(pins, middle, k):
        return [(dot(add(p, times(-1, middle)), side[k]), dot(add(p, times(-1, middle)), up[k])) for p, _ in pins]
    in_a, in_b = seen(starts, a, 0), seen(finishes, b, -1)

    def order(pins):                                                # along the row that the pins make
        axis = max(pins, key=lambda p: math.hypot(*p))
        return [p[0] * axis[0] + p[1] * axis[1] for p in pins], axis
    # Their places around the line: in a row, or in a triangle if there are three twisted ones. Turned to be as the pins of each end
    wide = gap * d
    if count == 1:
        places = [(0.0, 0.0)]
    elif pitch and count == 3:                                      # three pins in a row: the middle one goes to the top
        r = wide / math.sqrt(3)
        places = [(r * math.cos(t), r * math.sin(t)) for t in (math.radians(210), math.radians(90), math.radians(330))]
    else:
        far = order(in_b)[0]
        rank = sorted(range(count), key=lambda i: far[i])
        places = [((rank.index(i) - (count - 1) / 2) * wide, 0.0) for i in range(count)]

    def turned_to(pins):
        if pitch or count == 1:
            s = sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(places, pins))
            return math.atan2(s, sum(p[0] * q[0] + p[1] * q[1] for p, q in zip(places, pins)))
        far, axis = order(pins)                                     # along the row, in the sense in which fewer wires change places
        row, angle = [x for x, _ in places], math.atan2(axis[1], axis[0])
        return angle if max(levels(far, row)) <= max(levels([-f for f in far], row)) else angle + math.pi

    def opens(pins, angle):                                         # how long a wire takes to get to its place without bending under the radius
        c, n = math.cos(angle), math.sin(angle)
        off = max(math.dist(q, (x * c - y * n, x * n + y * c)) for q, (x, y) in zip(pins, places))
        return min(max(6.0, 1.6 * math.sqrt(6 * off * radius)), 0.48 * total)
    start, finish = turned_to(in_a), turned_to(in_b)
    open_a, open_b = opens(in_a, start), opens(in_b, finish)
    turn = (finish - start + math.pi) % (2 * math.pi) - math.pi
    if pitch:
        turn += 2 * math.pi * round((total - open_a - open_b) / pitch)
    row = math.cos(start), math.sin(start)
    lift = [0] * count if pitch else levels([dot(p, row) for p in in_a], [x for x, _ in places])
    paths = [[] for _ in starts]
    for p, s, u, far in zip(line, side, up, travelled):
        turned = (far - open_a) / (total - open_a - open_b)
        angle = start + turn * (max(0.0, min(1.0, turned)) if pitch else smooth(turned))
        c, n = math.cos(angle), math.sin(angle)
        near_a, near_b = 1 - smooth((far - keep) / open_a), 1 - smooth((total - far) / open_b)
        for i, (x, y) in enumerate(places):
            y += lift[i] * wide * smooth(4 * far / open_a) * (1 - smooth((far - open_a) / (0.5 * (total - open_a - open_b) or 1)))
            x, y = x * c - y * n, x * n + y * c
            x += near_a * (in_a[i][0] - x) + near_b * (in_b[i][0] - x)
            y += near_a * (in_a[i][1] - y) + near_b * (in_b[i][1] - y)
            paths[i].append(add(p, times(x, s), times(y, u)))
    for path, (p, _), (q, _) in zip(paths, starts, finishes):
        path[0], path[-1] = p, q
    return paths
