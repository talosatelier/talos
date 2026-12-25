"""The wires, one by one: how long, how tight they bend and what resistance they have. Worked out from their path, not measured."""

from __future__ import annotations

import math

COPPER_OHM_M = 1.7241e-8                                            # IACS, at 20 °C; a stranded wire has a few per cent more
# Times the outside of the wire. Of a silicone wire of one core, laid to stay still: HELUKABEL SiFF, page of the SiFF, read on 2026-12-25.
TIGHTEST = 5.0
OVER = 2.0                                                          # how far the bend of a wire is measured, in times its outside (ours)
ARC = math.pi / 4
SIFF = "https://docs.rs-online.com/2dd7/A700000013423595.pdf"


def section_mm2(awg: float) -> float:
    """Of the definition of the gauge (ASTM B258): 0.127 mm · 92^((36 − n) / 39)."""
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
    points, at = [path[0]], [0.0]
    for p in path[1:]:
        step = math.dist(points[-1], p)
        if step:
            points.append(p)
            at.append(at[-1] + step)
    last = len(points) - 1
    if last < 2:
        return None
    turns = [0.0, *(_turn(*points[i - 1:i + 2])[2] for i in range(1, last)), 0.0]
    curved = [(0.0, 0.0, 0.0)] * (last + 1)                         # how much the direction changes per millimetre at each point of an arc
    for i in range(1, last):
        if turns[i] <= ARC and max(turns[i - 1], turns[i + 1]) > turns[i] / 3:
            u, v = at[i] - at[i - 1], at[i + 1] - at[i]
            curved[i] = tuple(2 * ((r - q) / v - (q - p) / u) / (u + v) for p, q, r in zip(*points[i - 1:i + 2]))

    def on(x: float, i: int) -> list:
        """The point of the path at this length of it, looked for from the stretch `i` on."""
        while i < last - 1 and at[i + 1] < x:
            i += 1
        while i > 0 and at[i] > x:
            i -= 1
        long = at[i + 1] - at[i]
        t = (x - at[i]) / long
        out = long * long * t * (1 - t) / 6                         # with the change of direction going evenly from one to the other
        return [p + t * (q - p) - out * ((2 - t) * k + (1 + t) * m) for p, q, k, m in zip(points[i], points[i + 1], curved[i], curved[i + 1])]
    side, least = min(OVER * outside, at[-1] / 2), None
    # What is nearer to an end than that is seen from the first and from the last place where both sides fit
    for x, i in [(side, 0), (at[-1] - side, last - 1), *((at[i], i) for i in range(1, last) if side <= at[i] <= at[-1] - side)]:
        u, v, turn = _turn(on(x - side, i), on(x, i), on(x + side, i))
        if turn > 1e-3:
            radius = (u + v) / 4 / math.sin(turn / 2)
            least = radius if least is None else min(least, radius)
    return least


def measure(wire: dict) -> dict:
    long, radius = length(wire["path_mm"]), bend(wire["path_mm"], wire["d_mm"])
    ohm = None if wire["awg"] is None else COPPER_OHM_M * long * 1e-3 / (section_mm2(wire["awg"]) * 1e-6)
    return {"length_mm": round(long, 1), "min_radius_mm": None if radius is None or radius > 1e4 else round(radius, 1),
            "resistance_ohm": None if ohm is None else float(f"{ohm:.3g}")}
