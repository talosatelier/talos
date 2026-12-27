"""The wires, one by one: how long, how tight they bend and what resistance they have. Worked out from their path, not measured."""

from __future__ import annotations

import math

from .library import way_at

# Copper at 20 °C, 1.7241 microhm·cm: NBS Handbook 100, «Copper Wire Tables», issued on 21 February 1966, page 3. A stranded wire has 2 %
# more, in every gauge used here (table 17, page 13). The section of a gauge, of its definition in the same document, section 2.2, page 6: No. 0000 is 0.4600 inch, and No. 36, 0.0050.
COPPER_OHM_M = 1.7241e-8
# Times the outside of the wire. Of a silicone wire of one core, laid to stay still: HELUKABEL, sheet of the SiFF, file of 17 March 2025, page 1,
# «Minimum bending radius: fixed 5x Outer-Ø» (https://docs.rs-online.com/2dd7/A700000013423595.pdf). Of any other wire, assumed.
TIGHTEST = 5.0
OVER = 2.0                                                          # how far the bend of a wire is measured, in times its outside: assumed, ours
ARC = math.pi / 4
NEAR_MM = 5.0                                                       # how far from its contact a wire may end, and a contact from its part: assumed, ours
SAME_MM = 0.1                                                       # up to here, two contacts are at the same distance of an end: assumed, ours


def contact(component: dict, part: dict, pin: str) -> list | None:
    """Where a contact of a component is, in the frame of the assembly (contracts/electronics/README.md, «Frames and places»). None if its part
    has not got that connector, which the reader does not let through."""
    plug, way = pin.rsplit(".", 1)
    of = next((k for k in part["connectors"] if k["id"] == plug), None)
    if of is None:
        return None
    at = way_at(of, int(way))
    return [sum(r * a for r, a in zip(row, at)) + p for row, p in zip(component["rotation"], component["position_mm"])]


def ends_at(path: list, a: list, b: list) -> tuple[list, list]:
    """The end of a path that is for `a`, and the one for `b`: it may be written from either one."""
    p, q = path[0], path[-1]
    return (p, q) if max(math.dist(p, a), math.dist(q, b)) <= max(math.dist(q, a), math.dist(p, b)) else (q, p)


def misplaced(ends: list, contacts: dict, line_of: dict, near: list | None = None) -> list:
    """The ends that are drawn in the hole of another line. `ends`: (whose, where it is drawn, the pin it goes to); `contacts`: pin → where it is;
    `line_of`: pin → its line, the pins with no line being each one of its own; `near`: the pins that an end may be taken for, or None if they are all of them.
    Answers (whose, its pin, how far it is, the other pin, how far that is). Another contact of its own line may be nearer, or in the same place: it is the same pole."""
    import numpy as np

    pins = [p for p in (contacts if near is None else near) if contacts[p] is not None]
    if not ends or not pins:
        return []
    at, lines, found = np.array([contacts[p] for p in pins], float), {}, []
    whose = np.array([lines.setdefault(line_of.get(p, p), len(lines)) for p in pins])
    for i in range(0, len(ends), 200):                              # a design may have 4000 ends and 20,000 contacts
        some = ends[i:i + 200]
        far = np.linalg.norm(np.array([p for _, p, _ in some], float)[:, None] - at, axis=-1)
        own = whose == np.array([lines.get(line_of.get(pin, pin), -1) for *_, pin in some])[:, None]
        other = np.where(own, np.inf, far)
        its = [math.dist(p, contacts[pin]) if contacts.get(pin) is not None else math.inf for _, p, pin in some]     # its own contact is not one more for all the others
        nearest, best = other.argmin(1), np.minimum(np.where(own, far, np.inf).min(1), its)
        for j in np.flatnonzero(other.min(1) + SAME_MM < best):
            who, p, pin = some[j]
            found.append((who, pin, math.dist(p, contacts[pin]), pins[nearest[j]], float(other[j, nearest[j]])))
    return found


def section_mm2(awg: float) -> float:
    """Of the definition of the gauge: 0.127 mm · 92^((36 − n) / 39)."""
    return math.pi / 4 * (0.127 * 92 ** ((36 - awg) / 39)) ** 2


def length(path: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _turn(a: list, b: list, c: list) -> tuple:
    """(length of the first side, of the second one, how much the path turns between them)."""
    u, v = math.dist(a, b), math.dist(b, c)
    if not u or not v:
        return u, v, 0.0
    cos = sum((q - p) * (r - q) for p, q, r in zip(a, b, c)) / (u * v)
    return u, v, math.acos(max(-1.0, min(1.0, cos)))


def tightest(path: list) -> float | None:
    """The radius of the arc that fits in the tightest corner of the path, or None if it is straight. With points close together, what it
    measures is how well they are drawn: of a wire, `bend`."""
    least = None
    for a, b, c in zip(path, path[1:], path[2:]):
        u, v, turn = _turn(a, b, c)
        if turn > 1e-4:
            radius = min(u, v) / 2 / math.tan(min(turn, math.pi - 1e-6) / 2)
            least = radius if least is None else min(least, radius)
    return least


def bend(path: list, outside: float) -> float | None:
    """The tightest radius of a wire of this outside, or None if it is straight: that of the arc through a point of its path and those that
    are `OVER` times its outside before and after it, whatever points it is drawn with. So nothing reads tighter than its own outside.

    A turn of up to `ARC` beside another one is taken for an arc drawn with points, and between them the path goes along that arc. Any other
    turn is a corner, as it looks."""
    import numpy as np                                              # `options` does without it
    points = np.asarray(path, float)
    points = points[np.concatenate(([True], np.any(points[1:] != points[:-1], axis=1)))]
    if len(points) < 3:
        return None
    sides = np.diff(points, axis=0)
    long = np.linalg.norm(sides, axis=1)
    at, ways = np.concatenate(([0.0], np.cumsum(long))), sides / long[:, None]

    def turn(a, b):
        return np.arccos(np.clip(np.sum(a * b, axis=1), -1.0, 1.0))
    turns = np.concatenate(([0.0], turn(ways[:-1], ways[1:]), [0.0]))
    arc = (turns[1:-1] <= ARC) & (np.maximum(turns[:-2], turns[2:]) > turns[1:-1] / 3)
    curved = np.zeros_like(points)                                  # how much the direction changes per millimetre at each point of an arc
    curved[1:-1] = np.where(arc[:, None], 2 * np.diff(ways, axis=0) / (long[:-1] + long[1:])[:, None], 0.0)

    def on(x):
        """The points of the path at these lengths of it."""
        i = np.clip(np.searchsorted(at, x) - 1, 0, len(long) - 1)
        t = ((x - at[i]) / long[i])[:, None]
        out = long[i][:, None] ** 2 * t * (1 - t) / 6               # with the change of direction going evenly from one to the other
        return points[i] + t * sides[i] - out * ((2 - t) * curved[i] + (1 + t) * curved[i + 1])
    side = min(OVER * outside, at[-1] / 2)
    # What is nearer to an end than that is seen from the first and from the last place where both sides fit
    x = np.concatenate(([side, at[-1] - side], at[1:-1][(side <= at[1:-1]) & (at[1:-1] <= at[-1] - side)]))
    before, here, after = on(x - side), on(x), on(x + side)
    u, v = np.linalg.norm(here - before, axis=1), np.linalg.norm(after - here, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        turned = turn((here - before) / u[:, None], (after - here) / v[:, None])
        radii = (u + v) / 4 / np.sin(turned / 2)
    radii = radii[turned > 1e-3]
    return float(radii.min()) if len(radii) else None


def measure(wire: dict) -> dict:
    long, radius = length(wire["path_mm"]), bend(wire["path_mm"], wire["d_mm"])
    ohm = None if wire["awg"] is None else COPPER_OHM_M * long * 1e-3 / (section_mm2(wire["awg"]) * 1e-6)
    return {"length_mm": round(long, 1), "min_radius_mm": None if radius is None or radius > 1e4 else round(radius, 1),
            "resistance_ohm": None if ohm is None else float(f"{ohm:.3g}")}
