"""On the axis of each hole: `spot`, `drill`, `ream`, `tap`; and `bore`, around it."""

from __future__ import annotations

import math

import numpy as np
from shapely import Point

from ..model import Cycle
from .ground import SHAPE, disc
from .path import TOUCH

POINT_DEG = 118.0       # of a twist drill, if the tool does not say
SPOT = 0.8              # of the diameter of the hole: the drill opens the rest
BACK = 0.5              # mm over where it had got to: from there the drill goes on at feed
START = 0.2             # mm over the material where a helix begins


def in_turn(g, w):
    """The holes, each time the nearest."""
    left = list(g.op.holes)
    x, y = (w.x, w.y) if w.moves else (0.0, 0.0)
    while left:
        h = min(left, key=lambda q: math.hypot(q["x"] - x, q["y"] - y))
        left.remove(h)
        x, y = h["x"], h["y"]
        yield h


def refuse(g, h: dict, code: str, en: str, es: str) -> None:
    g.say(code, "error", en, es, (h["x"], h["y"], h["z_top"]), d=g.tool.d_mm, hole=h["d_mm"])


def fits(g, h: dict, tip: float, slope: float) -> bool:
    """Whether a pointed tool, narrower than the hole, can have its tip there without touching the part."""
    r = min(g.r, h["d_mm"] / 2)
    return all(g.part_above(tip + part * r / slope).intersection(disc(h["x"], h["y"], max(part * r - 0.03, 0.02))).area < SHAPE
               for part in (0.0, 0.25, 0.5, 0.75, 1.0))


def blocked(g, h: dict, r: float) -> bool:
    """Whether there is something of the part over the hole where the body of the tool has to go."""
    return g.part_above(h["z_top"] + 0.01).intersection(disc(h["x"], h["y"], r - 0.03)).area > SHAPE


def in_the_way(g, h: dict) -> None:
    refuse(g, h, "something_in_the_way", "There is something of the part, or a clamp, inside this hole or over it.",
           "Dentro de este agujero, o encima, hay algo de la pieza o una brida.")


def not_through(g, h: dict, low: float) -> None:
    g.say("not_through", "warning", "The hole does not go right through from here: below it is the vise or the table.",
          "Desde aquí el agujero no sale entero por el otro lado: debajo está la mordaza o la mesa.", (h["x"], h["y"], low))


def cut_short(g, h: dict, low: float) -> None:
    g.say("held_below", "warning", "This hole stops at Z {z}, {much} mm before its bottom: below that is the vise or the table.",
          "Este agujero se queda en Z {z}, a {much} mm de su fondo: más abajo está la mordaza o la mesa.", (h["x"], h["y"], low),
          z=round(low, 2), much=round(low - h["z_bottom"], 2))


def bottom(g, h: dict, blind: float = 0.0, opens: bool = True) -> float:
    """How low a tool without a point goes in a hole, and if that is not to its bottom, it says so. `blind`: what it leaves there in one that
    does not go through; `opens`: see `Ground.under`."""
    wanted, low = g.under(h, opens) if h["through"] else h["z_bottom"] + blind, g.limit(h)
    if h["z_bottom"] < low - 0.01:
        (not_through if h["through"] else cut_short)(g, h, low)
    return max(wanted, low)


def deepest(g, h: dict, wanted: float, limit: float, slope: float) -> float:
    """The lowest height between `wanted` and `limit` (which always fits) for the tip."""
    if fits(g, h, wanted, slope):
        return wanted
    low, high = wanted, limit
    while high - low > 0.005:
        mid = (low + high) / 2
        low, high = (low, mid) if fits(g, h, mid, slope) else (mid, high)
    return high


def spot(g, w) -> None:
    op, slope = g.op, math.tan(math.radians((g.tool.tip_angle_deg or 90.0) / 2))
    g.pointed(slope)
    for h in in_turn(g, w):
        d = h["d_mm"] + 2 * op.chamfer_mm if op.chamfer_mm > 0 else SPOT * h["d_mm"]
        if d > g.tool.d_mm:
            d = g.tool.d_mm
            if op.chamfer_mm > 0:
                g.say("bevel_short", "warning", "The tool is too narrow for the whole bevel of this hole.",
                      "La herramienta es estrecha para todo el chaflán de este agujero.", (h["x"], h["y"], h["z_top"]))
        z = h["z_top"] - d / 2 / slope
        z = max(z, op.z_bottom) if op.z_bottom < h["z_top"] else z
        z = deepest(g, {**h, "d_mm": d}, z, h["z_top"], slope) if op.chamfer_mm <= 0 else z
        if any(g.part_above(at).intersection(disc(h["x"], h["y"], min((at - z) * slope, g.r) - 0.03)).area > SHAPE
               for at in np.append(np.linspace(h["z_top"] + 0.01, z + g.r / slope, 6), h["z_top"] + 0.01) if (at - z) * slope > 0.05):
            g.say("not_spotted", "warning", "This hole is not spotted: the tool does not fit down there. The drill may wander.",
                  "Este agujero no se puntea: la herramienta no cabe ahí abajo. La broca se puede desviar.", (h["x"], h["y"], h["z_top"]))
            continue
        w.approach(h["x"], h["y"], z)
        up = w.z
        w.feed(h["x"], h["y"], z, w.f_down)
        w.rapid(h["x"], h["y"], up)


def drill(g, w) -> list:
    op, slope = g.op, math.tan(math.radians((g.tool.tip_angle_deg or POINT_DEG) / 2))
    tip, cycles = g.r / slope, []
    g.pointed(slope)
    for h in in_turn(g, w):
        x, y = h["x"], h["y"]
        if g.tool.d_mm > h["d_mm"] + 0.05:
            refuse(g, h, "tool_too_big", "The {d} mm drill is wider than this {hole} mm hole.",
                   "La broca de {d} mm es más ancha que este agujero de {hole} mm.")
            continue
        if blocked(g, h, g.r):
            in_the_way(g, h)
            continue
        if h["through"]:
            z, low = g.under(h) - tip, g.limit(h, tip)
            if z < low:
                if h["z_bottom"] - tip < low - 0.01:
                    not_through(g, h, low)
                z = low
        else:
            low = g.limit(h)
            z = max(deepest(g, h, h["z_bottom"] - tip, h["z_bottom"], slope), low)
            if h["z_bottom"] < low - 0.01:
                cut_short(g, h, low)
            elif z > h["z_bottom"] - tip + 0.05:
                g.say("cone_left", "info", "The point of the drill leaves a cone of up to {much} mm at the bottom.",
                      "La punta de la broca deja en el fondo un cono de hasta {much} mm.", (x, y, h["z_bottom"]),
                      much=round(z + tip - h["z_bottom"], 2))
        w.approach(x, y, z)
        retract, start, f = w.z, len(w.moves), op.plunge_mm_min or op.feed_mm_min
        at = retract
        while at > z + 1e-6:
            at = max(at - op.peck_mm, z) if op.peck_mm > 0 else z
            w.feed(x, y, at, f)
            if at > z + 1e-6:
                w.rapid(x, y, retract)
                w.rapid(x, y, min(at + BACK, retract))
        w.rapid(x, y, retract)
        cycles.append(Cycle(w.x, w.y, retract, round(z, 4), op.peck_mm, round(f, 1), start, len(w.moves)))
        g.cut(Point(x, y), z)
    return cycles


def straight(g, w) -> None:
    """Reaming and rigid tapping: in and out at the feed."""
    op, tap = g.op, g.op.kind == "tap"
    for h in in_turn(g, w):
        if not tap and g.tool.d_mm > h["d_mm"] + 0.05:
            refuse(g, h, "tool_too_big", "The {d} mm tool is wider than this {hole} mm hole.",
                   "La herramienta de {d} mm es más ancha que este agujero de {hole} mm.")
            continue
        if blocked(g, h, min(g.r, h["d_mm"] / 2)):
            in_the_way(g, h)
            continue
        z = bottom(g, h, opens=False)
        w.approach(h["x"], h["y"], z)
        up, f = w.z, op.feed_mm_min
        w.feed(h["x"], h["y"], z, f)
        w.feed(h["x"], h["y"], up, f)


def bore(g, w) -> None:
    """In a helix down to the bottom, as many times as it takes from the middle outwards; the last one, at size."""
    op = g.op
    ae = min(op.ae_mm or 0.4 * g.tool.d_mm, 0.95 * g.tool.d_mm)
    for h in in_turn(g, w):
        x, y, r = h["x"], h["y"], h["d_mm"] / 2 - op.leave_side_mm - g.r
        z = bottom(g, h, op.leave_floor_mm)
        if r < 0.05:
            refuse(g, h, "tool_too_big", "The {d} mm tool cannot go round inside this {hole} mm hole.",
                   "La herramienta de {d} mm no puede girar dentro de este agujero de {hole} mm.")
            continue
        if g.part_above(max(z, h["z_bottom"])).intersection(disc(x, y, r + g.r - 0.03)).area > 100 * SHAPE \
                or Point(x, y).buffer(r).intersects(g.fixtures(z)):
            in_the_way(g, h)
            continue
        first = min(r, 0.8 * g.r)
        radii = np.linspace(first, r, math.ceil((r - first) / ae - 1e-6) + 1) if r > first else [r]
        for k, radius in enumerate(float(v) for v in radii):
            around = Point(x, y).buffer(radius + g.r - TOUCH, quad_segs=32)
            if k < len(radii) - 1 and g.free(around, z):
                continue
            w.approach(x + radius, y, z)
            top = max(g.height(around), z) + START
            w.feed(x + radius, y, top, w.f_down) if top < w.z else w.rapid(x + radius, y, top)
            per_turn = min(op.ap_mm or math.inf, 2 * math.pi * radius * w.slope)
            ccw = op.strategy != "conventional"
            w.circle(x, y, math.ceil((top - z) / per_turn), z, ccw, w.f_ramp)
            w.circle(x, y, 1, z, ccw)
            g.cut(Point(x, y).buffer(radius, quad_segs=32).exterior, z)
            w.feed(x + radius - min(radius, 0.5), y, z)
