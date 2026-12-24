"""Removing an area at one height: lines parallel to the walls, or straight rows where there is no wall. And the operations made of it:
`face`, `rough` and `floor_finish`."""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import LineString, Point, Polygon
from shapely.ops import nearest_points, unary_union

from .ground import AIR, EPS, disc, grow, opened, polygons, rings
from .path import turned

LEAST = 0.02            # mm²: less than this left to cut is not worth a pass
SLIVER = 0.15           # roughing leaves alone what is thinner than twice this: it is for finishing
HELIX = (0.4, 0.3, 0.2, 0.1)    # radius of the helix, in diameters: more than half would leave a post in the middle


class Line:
    """A line to cut. `under`: those that have to be cut before it."""
    def __init__(self, line):
        self.line, self.under, self.done = line, [], False


def pieces(lines) -> list:
    """The parts of a cut-up directed line, joined again where they touch."""
    parts = [LineString(p.coords) for p in shapely.get_parts(lines) if p.geom_type in ("LineString", "LinearRing") and p.length > 1e-3]
    if len(parts) < 2:
        return parts
    joined = shapely.line_merge(shapely.MultiLineString(parts), directed=True)
    return [p for p in shapely.get_parts(joined) if p.length > 1e-3]


def parallel(g, area, forbidden, ae: float) -> list:
    """Lines at 0, 1, 2… times `ae` from the walls that touch `area`, each with those further from the wall `under` it. Climb."""
    reach, touch = area.buffer(g.r + AIR), area.buffer(g.r - 0.02)
    out, last, k = [], [], 0
    while True:
        off = grow(forbidden, k * ae, 5.0)
        now = [Line(p) for ring in rings(off) for p in ([ring] if reach.covers(ring) else pieces(ring.intersection(reach)))
               if p.intersects(touch)]
        for line in now:
            near = min(last, key=lambda other: other.line.distance(line.line), default=None)
            if near and near.line.distance(line.line) < 2 * ae:
                near.under.append(line)
        out += now
        if off.covers(area):
            return out
        last, k = now, k + 1


def rows(g, area, forbidden, ae: float, one_way: bool) -> list:
    """Straight rows that cover `area`, along its longer side, in the order they are cut. One way: climb in all of them."""
    x0, y0, x1, y1 = area.bounds
    lying = x1 - x0 >= y1 - y0
    if not lying:                        # a quarter turn and back: climb stays climb
        area, forbidden = (shapely.transform(s, lambda p: np.column_stack([-p[:, 1], p[:, 0]])) for s in (area, forbidden))
        x0, y0, x1, y1 = area.bounds
    high = y1 - y0 + 0.05
    n = max(1, math.ceil(high / ae - 1e-6))
    out, reach = [], area.buffer(g.r + AIR)
    for i in range(n):
        y = y0 + (i + 1) * high / n - g.r
        whole = LineString([(x1 + 3 * g.r, y), (x0 - 3 * g.r, y)])
        if not one_way and i % 2:
            whole = whole.reverse()
        cut = [p for p in pieces(whole.intersection(reach).difference(forbidden)) if p.buffer(g.r - 0.02).intersection(area).area > LEAST]
        out += sorted(cut, key=lambda p: whole.project(Point(p.coords[0])))
    return out if lying else [shapely.transform(s, lambda p: np.column_stack([p[:, 1], -p[:, 0]])) for s in out]


class Clearing:
    """Clears `area` at height z. The walls keep `leave` of material."""
    def __init__(self, g, w, z: float, leave: float, level: str):
        self.g, self.w, self.z, self.level = g, w, z, level
        self.forbidden, self.part = g.forbidden(z, leave), g.part_above(z - g.op.leave_floor_mm).buffer(leave)
        self.inside = self.forbidden.buffer(-0.02)
        self.ae = min(g.op.ae_mm or 0.4 * g.tool.d_mm, 0.95 * g.tool.d_mm)

    def run(self, area, straight: bool = False) -> None:
        g = self.g
        if area.is_empty or area.area < LEAST:
            return
        self.left = area
        if straight or not self.forbidden.intersects(area.buffer(g.r)):
            for line in rows(g, area, self.forbidden, self.ae, g.op.strategy != "none"):
                self.pass_along(line if g.op.strategy != "conventional" else line.reverse())
        else:
            self.in_order(parallel(g, area, self.forbidden, self.ae))
        centres = area.buffer(g.r + AIR).difference(self.forbidden)
        reach = grow(centres, g.r)
        self.corners(centres, reach)
        g.not_reached(area.difference(reach), self.part, self.z, self.level)

    def in_order(self, lines: list) -> None:
        """Those far from the wall first; then the one they were under, or the nearest that can be cut already."""
        waiting = list(reversed(lines))
        parent = {id(u): line for line in lines for u in line.under}
        last = None
        while waiting:
            ready = [line for line in waiting if all(u.done for u in line.under)]
            up = parent.get(id(last))
            here = Point(self.w.x, self.w.y) if self.w.moves else Point(0, 0)
            line = up if up in ready else min(ready, key=lambda r: r.line.distance(here))
            waiting.remove(line)
            line.done, last = True, line
            self.pass_along(line.line if self.g.op.strategy != "conventional" else line.line.reverse())

    def corners(self, centres, reach) -> None:
        """What the parallel lines have not touched (a sharp corner between two of them) is gone over on its own."""
        for _ in range(6):
            bits = polygons(opened(self.left.intersection(reach.buffer(-0.01)), 0.03))
            if not bits:
                return
            for p in bits:
                box = np.asarray(shapely.minimum_rotated_rectangle(p).exterior.coords)[:4]
                if np.hypot(*(box[1] - box[0])) < np.hypot(*(box[2] - box[1])):
                    box = np.roll(box, -1, axis=0)
                ends = [nearest_points(centres, Point(*c))[0] for c in ((box[0] + box[3]) / 2, (box[1] + box[2]) / 2)]
                way = LineString(ends)
                if way.length < 1e-3 or way.intersects(self.inside):
                    way = LineString([ends[0], (ends[0].x + 1e-3, ends[0].y)])
                self.pass_along(way, always=True)
        for p in polygons(opened(self.left.intersection(reach.buffer(-0.01)), 0.03)):
            c = p.representative_point()
            if any(n.code == "no_way_in" and math.dist(n.at[:2], (c.x, c.y)) < 2 * self.g.tool.d_mm for n in self.g.notices):
                continue
            self.g.say("not_cut", "warning", "Some material is left here that the tool could reach.",
                       "Aquí queda algo de material al que la herramienta sí llegaría.", (c.x, c.y, self.z))

    # ------------------------------------------------------------------------------------------------ one line
    def pass_along(self, line, always: bool = False) -> None:
        if not always and line.buffer(self.g.r - 0.02).intersection(self.left).area < LEAST:
            return
        for z in self.w.layers(line, self.z):
            line = self.enter(line, z)
            if line is None:
                return
            self.w.cut(line, z)
        self.left = self.left.difference(line.buffer(self.g.r, quad_segs=32))

    def enter(self, line, z: float):
        """Leaves the tool at height z at the beginning of the line; a closed line may be given back begun at another point."""
        w, step = self.w, 1.6 * self.ae
        if line.is_ring and w.moves:
            line = turned(line, line.project(Point(w.x, w.y)))
        if w.moves and w.clear_to(*line.coords[0], z, self.inside, step):
            w.feed(*line.coords[0], z)
            return line
        if w.touches(*line.coords[0], z):
            for d in np.linspace(0, line.length, 24, endpoint=False) if line.is_ring else [0.0]:
                begin = self.beside(line, float(d), z)
                if begin:
                    w.approach(*begin, z)
                    w.feed(*begin, z, w.f_down)
                    line = turned(line, d) if line.is_ring else line
                    w.feed(*line.coords[0], z)
                    return line
        return down(w, line, z, self.forbidden)

    def beside(self, line, d: float, z: float):
        """A place where the tool goes down through the air: at the point of the line, before it or on its free side. Or None."""
        p, (tx, ty), s = line.interpolate(d), tangent(line, d), side(self.g)
        for far in (0.0, 1.0, self.g.r, self.g.r + 1, 2 * self.g.r):
            for ux, uy in ((-s * ty, s * tx), (-tx, -ty)):
                x, y = p.x + ux * far, p.y + uy * far
                if not self.w.touches(x, y, z) and not LineString([(x, y), (p.x, p.y)]).intersects(self.inside):
                    return x, y
        return None


def side(g) -> int:
    """Which side of a path along a wall is free: +1 left (climb), −1 right."""
    return -1 if g.op.strategy == "conventional" else 1


def tangent(line, d: float) -> tuple:
    a, b = line.interpolate(max(d - 1e-3, 0)), line.interpolate(min(d + 1e-3, line.length))
    n = math.hypot(b.x - a.x, b.y - a.y) or 1.0
    return (b.x - a.x) / n, (b.y - a.y) / n


def down(w, line, z: float, forbidden):
    """From above to height z at the beginning of the line: through the air, in a helix or along the line itself. None if there is no
    room for any of them."""
    x, y = line.coords[0]
    if w.touches(x, y, z) and w.op.entry not in ("ramp", "plunge") and line.is_ring:
        found = helix_at(w.g, line, forbidden)
        if found:
            (cx, cy), r = found
            on = nearest_points(line, Point(cx, cy))[0]
            a = math.atan2(on.y - cy, on.x - cx)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            top = start_height(w, x, y, z, LineString(disc(cx, cy, r).exterior.coords))
            w.circle(cx, cy, max((top - z) / (2 * math.pi * r * w.slope), 0.5), z, f=w.f_ramp)
            w.circle(cx, cy, 1, z)
            w.g.cut(LineString(disc(cx, cy, r).exterior.coords), z)
            line = turned(line, line.project(on))
            w.feed(*line.coords[0], z)
            return line
    if not w.touches(x, y, z) or w.op.entry == "plunge":
        w.approach(x, y, z)
        w.feed(x, y, z, w.f_down)
        return line
    if line.length < 0.5 * w.g.tool.d_mm:
        w.g.say("no_way_in", "info" if w.op.kind == "rough" else "warning",
                "There is no room here for the tool to go down little by little: it is left.",
                "Aquí la herramienta no tiene sitio para ir bajando poco a poco: se deja sin hacer.", (x, y, z))
        return None
    return w.ramp(line, start_height(w, x, y, z, line), z)


def start_height(w, x: float, y: float, z: float, line) -> float:
    """Goes to just over the material at (x, y), and over all of what it is going to come down through."""
    w.approach(x, y, z)
    top = max(w.g.height(line.buffer(w.g.r - 0.05)), z) + 0.2
    if top < w.z:
        w.feed(x, y, top, w.f_down)
    elif top > w.z:
        w.rapid(x, y, top)
    return top


def helix_at(g, ring, forbidden):
    """((x, y), radius) of the widest helix that fits inside a closed line and ends on it, or None."""
    if shapely.is_ccw(shapely.LinearRing(ring.coords)) != (side(g) > 0):         # the free side is the outer one
        return None
    inside = Polygon(ring.coords).buffer(0).difference(forbidden)
    if inside.is_empty:
        return None
    start = Point(ring.coords[0])
    c = shapely.get_point(shapely.maximum_inscribed_circle(inside, tolerance=0.01), 0)
    room = min(HELIX[0] * g.tool.d_mm, c.distance(forbidden) - 0.01)
    for part in HELIX:
        r = part * g.tool.d_mm
        if r <= room:
            break
        inner = inside.buffer(-r)
        if not inner.is_empty:
            p = nearest_points(inner, start)[0]
            return (p.x, p.y), r
    return ((c.x, c.y), room) if room >= HELIX[-1] * g.tool.d_mm else None


# ---------------------------------------------------------------------------------------------------- operations
def limits(g) -> tuple:
    """Top and bottom of the operation, never under what is held or the table."""
    op, low = g.op, g.op.z_bottom
    if low < g.bottom - 1e-6:
        g.say("held_below", "warning", "It stops at Z {z}: below that the block is held, or it is the table.",
              "Se queda en Z {z}: más abajo el bloque está sujeto o está la mesa.", z=round(g.bottom, 2))
        low = g.bottom
    return op.z_top, low


def face(g, w) -> None:
    top, low = limits(g)
    low += g.op.leave_floor_mm
    n = max(1, math.ceil((top - low) / (g.op.ap_mm or top - low or 1) - 1e-6))
    for k in range(1, n + 1):
        z = top - (top - low) * k / n
        Clearing(g, w, z, g.op.leave_side_mm, "warning").run(g.material(g.block, z), straight=True)


def rough(g, w, inside: bool | float) -> None:
    """Every `ap_mm` at most, the whole height; and after each of those levels, the floors that ended half way. `inside`: only what is over
    the part; with a number, also the gaps of its outline that a tool of that radius does not get into."""
    op, (top, low) = g.op, limits(g)
    leave = op.leave_floor_mm
    if leave and any(abs(f - low) < 0.01 for f in g.floors(low - 0.02, low + 0.02)):
        low += leave
    top = max(top, g.highest())
    n = max(1, math.ceil((top - low) / (op.ap_mm or top - low or 1) - 1e-6))
    for k in range(1, n + 1):
        z0, z = top - (top - low) * (k - 1) / n, top - (top - low) * k / n
        level(g, w, z, inside)
        for f in reversed(g.floors(z - leave + 0.01, z0 - leave - 0.01)):
            level(g, w, f + leave, inside, g.floor(f))


def level(g, w, z: float, inside: bool | float, only=None) -> None:
    op = g.op
    part = g.part_above(z - op.leave_floor_mm)
    left = g.material(g.block, z).difference(part.buffer(op.leave_side_mm) if op.leave_side_mm else part)
    if inside:
        whole = unary_union([Polygon(p.exterior) for p in polygons(g.silhouette())])
        left = left.intersection(whole if inside is True else whole.buffer(inside).buffer(-inside))
    left = g.alone(left, z)
    if only is not None:
        left = left.intersection(only)
    Clearing(g, w, z, op.leave_side_mm, "info").run(opened(left, SLIVER))


def floor_finish(g, w) -> None:
    op, (top, low) = g.op, limits(g)
    for f in sorted(op.levels or g.floors(low, top + 2 * EPS), reverse=True):
        floor = g.floor(f)
        if floor.is_empty:
            g.say("no_floor", "warning", "There is no flat floor at Z {z}.", "No hay ningún suelo plano en Z {z}.", z=round(f, 2))
        Clearing(g, w, f + op.leave_floor_mm, op.leave_side_mm, "warning").run(floor)
