"""The arithmetic of the gear: how large a radius fits at the foot of its teeth. Without CadQuery: `library.needs` asks it."""

from __future__ import annotations

import math

MILL_RADIUS = 1.6                  # mm: the smallest internal radius a 3 mm end mill leaves without stopping in the corner
PRESSURE = math.radians(20)


def space(module, teeth) -> tuple:
    """(base radius, root radius, half the angle of the space between teeth on the base circle)."""
    pitch = module * teeth / 2
    return pitch * math.cos(PRESSURE), pitch - 1.25 * module, math.pi / (2 * teeth) - (math.tan(PRESSURE) - PRESSURE)


def fillet(module, teeth, r) -> tuple:
    """(roll angle where the fillet meets the involute, or None if it meets the straight part under the base circle; centre of the fillet)
    for the upper flank of the space centred on the X axis."""
    rb, rf, half = space(module, teeth)
    far = rf + r
    along = math.sqrt(max(far * far - rb * rb, 0.0)) - r
    if far > rb and along >= 0:
        t = along / rb
        a = half + t
        return t, (rb * math.cos(a) + (along + r) * math.sin(a), rb * math.sin(a) - (along + r) * math.cos(a))
    a = half - math.asin(r / far)
    return None, (far * math.cos(a), far * math.sin(a))


def root_radius(module, teeth) -> tuple:
    """(radius at the foot of the tooth, whether a 3 mm end mill cuts it without touching the flank that works)."""
    low, high = 0.0, 2.0 * module
    for _ in range(60):                                                      # the largest one that fits between two teeth
        middle = (low + high) / 2
        low, high = (middle, high) if fillet(module, teeth, middle)[1][1] > 0 else (low, middle)
    r = min(max(MILL_RADIUS, 0.38 * module), 0.97 * low)                     # 0.38: that of the basic rack of ISO 53
    rb, rf, _ = space(module, teeth)
    t = fillet(module, teeth, r)[0]
    top = rb * math.hypot(1, t) if t is not None else math.sqrt((rf + r) ** 2 - r * r)
    pitch = module * teeth / 2
    works = math.hypot(rb, pitch * math.sin(PRESSURE) - module / math.sin(PRESSURE))         # with a rack, the one that goes deepest
    return r, r >= MILL_RADIUS and top <= works + 1e-6
