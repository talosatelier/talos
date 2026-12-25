"""The wires, one by one: how long, how tight they bend and what resistance they have. Worked out from their path, not measured."""

from __future__ import annotations

import math

COPPER_OHM_M = 1.7241e-8                                            # IACS, at 20 °C; a stranded wire has a few per cent more
# Times the outside of the wire. Of a silicone wire of one core, laid to stay still: HELUKABEL SiFF, page of the SiFF, read on 2026-12-25.
TIGHTEST = 5.0
SIFF = "https://docs.rs-online.com/2dd7/A700000013423595.pdf"


def section_mm2(awg: float) -> float:
    """Of the definition of the gauge (ASTM B258): 0.127 mm · 92^((36 − n) / 39)."""
    return math.pi / 4 * (0.127 * 92 ** ((36 - awg) / 39)) ** 2


def length(path: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def tightest(path: list) -> float | None:
    """The radius of the arc that fits in the tightest corner of the path, or None if it is straight."""
    least = None
    for a, b, c in zip(path, path[1:], path[2:]):
        u, v = math.dist(a, b), math.dist(b, c)
        if not u or not v:
            continue
        cos = sum((q - p) * (r - q) for p, q, r in zip(a, b, c)) / (u * v)
        turn = math.acos(max(-1.0, min(1.0, cos)))
        if turn > 1e-4:
            radius = min(u, v) / 2 / math.tan(min(turn, math.pi - 1e-6) / 2)
            least = radius if least is None else min(least, radius)
    return least


def measure(wire: dict) -> dict:
    long, radius = length(wire["path_mm"]), tightest(wire["path_mm"])
    ohm = None if wire["awg"] is None else COPPER_OHM_M * long * 1e-3 / (section_mm2(wire["awg"]) * 1e-6)
    return {"length_mm": round(long, 1), "min_radius_mm": None if radius is None or radius > 1e4 else round(radius, 1),
            "resistance_ohm": None if ohm is None else float(f"{ohm:.3g}")}
