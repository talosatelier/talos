"""Along the walls and the edges: `contour_finish`, `cutout` and `chamfer`."""

from __future__ import annotations

import math

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely import LineString, Point, Polygon
from shapely.ops import substring, unary_union

from .clear import SKIM, SLIVER, down, limits, outlines, pieces, side, start_height, tangent
from .ground import EPS, SLACK, disc, grow, opened, polygons, rings
from .path import turned

LEAD = (0.5, 0.3, 0.15)     # radius of the arc it comes in by, in diameters
OVERLAP = 1.0               # mm a closed wall is gone over twice, so that the beginning leaves no mark
BREAK = 0.3                 # mm under the part, to cut it through
CHAMFER_TIP = (1.0, 0.6, 0.3, 0.15)     # mm the tip goes under the edge: what is nearer the tip cuts badly


def arc_line(cx: float, cy: float, r: float, a: float, turn: float):
    t = a + np.linspace(0, turn, 33)
    return LineString(np.column_stack([cx + r * np.cos(t), cy + r * np.sin(t)]))


def lead_in(g, line, z: float, inside):
    """The line (closed: begun where it is best) and the centre and radius of an arc that comes to its beginning without a corner. The
    widest that begins where there is next to nothing left; if none does, the widest that fits."""
    s, places = side(g), [0.0]
    if line.is_ring:
        xy = np.asarray(line.coords)[:, :2]
        size = np.hypot(*np.diff(xy, axis=0).T)
        along = np.concatenate([[0], np.cumsum(size)])
        places = [float(along[i] + size[i] / 2) for i in np.argsort(-size)[:6]] + list(np.linspace(0, line.length, 12, endpoint=False))
    best = None
    for part in LEAD:
        r = part * g.tool.d_mm
        for d in places:
            p, (tx, ty) = line.interpolate(d), tangent(line, d)
            c = p.x - s * ty * r, p.y + s * tx * r
            whole = arc_line(*c, r, 0, 2 * math.pi)
            if whole.intersects(inside):
                continue
            begin = c[0] - tx * r, c[1] - ty * r
            found = (turned(line, d) if line.is_ring else line), c, r, begin
            if g.free(disc(*begin, g.probe), z + SKIM):
                return found
            best = best or found
    return best


def along_wall(g, w, line, z: float, forbidden) -> None:
    """One pass along a line that touches the finished wall: in and out by arcs, and never straight down into material."""
    inside, ccw = forbidden.buffer(-0.02), side(g) > 0
    lead = lead_in(g, line, z, inside)
    if lead:
        line, (cx, cy), r, begin = lead
        if not w.touches(*begin, z + SKIM) or g.op.entry == "plunge":
            w.approach(*begin, z)
            w.feed(*begin, z, w.f_down)
        else:
            top = start_height(w, *begin, z, arc_line(cx, cy, r, 0, 2 * math.pi))
            w.circle(cx, cy, math.ceil((top - z) / min(2 * math.pi * r * w.slope, g.op.ap_mm or math.inf)), z, ccw, w.f_ramp)
        w.arc(ccw, *line.coords[0][:2], z, cx, cy)
    else:
        line = down(w, line, z, forbidden)
        if line is None:
            return
    w.cut(line, z, OVERLAP)
    whole = LineString([*line.coords, *list(substring(line, 0, min(OVERLAP, line.length / 2)).coords)[1:]]) if line.is_ring else line
    (tx, ty), s = tangent(whole, whole.length), side(g)
    for part in LEAD:
        r = part * g.tool.d_mm
        cx, cy = w.x - s * ty * r, w.y + s * tx * r
        a = math.atan2(w.y - cy, w.x - cx)
        if not arc_line(cx, cy, r, a, s * math.pi / 2).intersects(inside):
            w.arc(ccw, cx + tx * r, cy + ty * r, z, cx, cy)
            return


def in_turn(w, lines: list):
    """The lines, each time the nearest."""
    lines = list(lines)
    while lines:
        here = Point(w.x, w.y) if w.moves else Point(0, 0)
        line = min(lines, key=lambda p: p.distance(here))
        lines.remove(line)
        yield line


def contour_finish(g, w, inside: bool) -> None:
    """The walls, every `ap_mm` at most. A wall that ends between two levels is finished at its own height, after the lower level."""
    op, (top, low) = g.op, limits(g)
    top = max(top, g.highest())
    n = max(1, math.ceil((top - low) / (op.ap_mm or top - low or 1) - 1e-6))
    outline = outlines(g.silhouette()).buffer(0.05) if inside else Polygon()
    for k in range(1, n + 1):
        z0, z = top - (top - low) * (k - 1) / n, top - (top - low) * k / n
        deeper = None
        for h in [z, *(e + op.leave_floor_mm for e in reversed(g.wall_ends(z - op.leave_floor_mm, z0 - op.leave_floor_mm)))]:
            near, blocked = g.near_part(h, op.leave_side_mm), g.fixtures(h)
            walls = g.part_above(h - op.leave_floor_mm).boundary.difference(outline) if inside else None
            # only while it touches a wall that is not the outline: beyond the end of a step there is nothing to finish
            along = walls.buffer(g.r + op.leave_side_mm + SLACK + 0.05, cap_style="flat") if inside else None
            lines = []
            for ring in rings(near):
                if g.alone(ring, h).length < 0.05:
                    continue
                part = ring if deeper is None else ring.difference(deeper.boundary.buffer(0.02))
                part = part.intersection(along) if inside else part
                kept = part.intersection(blocked)
                if kept.length > 0.5:
                    left = polygons(g.remains(g.alone(kept.buffer(g.r).difference(g.part_above(h - op.leave_floor_mm)), h), h))
                    if left:                                        # and not where the other setup had already made the wall
                        p = max(left, key=lambda q: q.area).representative_point()
                        g.say("clamp_in_the_way", "warning", "A clamp or a jaw keeps the tool away from this wall.",
                              "Una brida o una mordaza no deja llegar a esta pared.", (p.x, p.y, h))
                part = part.difference(blocked)
                lines += [ring] if part.length > ring.length - 1e-6 else [p for p in pieces(part) if p.length > 0.05]
            forbidden = unary_union([near, blocked])
            for line in in_turn(w, lines):
                for at in w.layers(line, h):
                    along_wall(g, w, line if side(g) > 0 else line.reverse(), at, forbidden)
            covered = near.buffer(-(g.r + op.leave_side_mm + SLACK))
            part = g.part_above(h - op.leave_floor_mm).buffer(op.leave_side_mm)
            g.not_reached(g.alone(covered.difference(part), h), part, h, "warning")
            if h == z:
                deeper = near


# ---------------------------------------------------------------------------------------------------- cutting the part out
def tab_places(ring, count: int, width: float, between: float) -> list:
    """Where along the line the tabs go: evenly, each moved to the straightest place nearby, and never nearer to the next than
    `between`."""
    out, gap = [], ring.length / count
    for i in range(count):
        best = (-1.0, 0.0)
        for move in np.linspace(0, min(gap / 4, (gap - width - between) / 2), 13):
            for d in ((i + 0.5) * gap + move, (i + 0.5) * gap - move):
                a, b = ring.interpolate((d - width / 2) % ring.length), ring.interpolate((d + width / 2) % ring.length)
                straight = round(a.distance(b) / width, 3)
                if straight > best[0]:
                    best = (straight, d % ring.length)
        out.append(best[1])
    return sorted(out)


def cutout(g, w) -> None:
    """Around the part, `ap_mm` per lap at most, to under it. The tabs are gone over."""
    op, (top, low) = g.op, limits(g)
    outline = grow(g.part_above(low), g.r + op.leave_side_mm + SLACK)
    blocked, bottom = g.fixtures(low), float(g.tri[:, :, 2].min())
    for solid in (Polygon(p.exterior) for p in polygons(outline)):
        ring = rings(solid)[0] if side(g) > 0 else rings(solid)[0].reverse()
        if ring.intersects(blocked):
            c = ring.intersection(blocked).representative_point()
            g.say("clamp_in_the_way", "error", "A clamp is in the way of the cut around the part: move it.",
                  "Una brida estorba al corte que rodea la pieza: hay que moverla.", (c.x, c.y, low))
            continue
        tabs, high = [], low
        if op.tabs and op.tabs.get("count"):
            ring, tabs = with_tabs(g, ring, op.tabs)
            high = max(low, bottom + op.tabs["height_mm"])
        around(w, ring, start_height(w, *ring.coords[0], low, ring), low, high, tabs)
        g.cut(ring, high if tabs else low)
        covered = solid.buffer(-(g.r + op.leave_side_mm + SLACK))
        whole = unary_union([Polygon(q.exterior) for q in polygons(g.part_above(low))])
        g.not_reached(opened(g.material(covered.difference(whole), low), SLIVER), whole, low, "warning")


def with_tabs(g, ring, wanted: dict) -> tuple:
    """The line, begun where the last tab ends, and where along it each tab begins and ends: [(from, to)]."""
    width = wanted["width_mm"] + g.tool.d_mm
    count = min(int(wanted["count"]), int(ring.length / (width + 2 * g.tool.d_mm)))
    if count < wanted["count"]:
        g.say("fewer_tabs", "warning", "Only {n} tabs fit around the part.", "Alrededor de la pieza solo caben {n} puentes.", n=count)
    if not count:
        return ring, []
    places = tab_places(ring, count, width, g.tool.d_mm)
    begin = places[-1] + width / 2
    return turned(ring, begin), [((t - begin) % ring.length - width / 2, (t - begin) % ring.length + width / 2) for t in places]


def around(w, ring, top: float, low: float, high: float, tabs: list) -> None:
    """Laps along a closed line, going down all the time from `top`, and a last one level, at `low`. With tabs that one is at `high`, and
    from there on only what is between them is cut, level by level: into each stretch it goes down where it has already been, and then
    there and back along the stretch itself."""
    size, ap = ring.length, w.op.ap_mm or math.inf
    flat = min(high, top) if tabs else low
    laps = math.ceil((top - flat) / min(w.slope * size, ap) - 1e-9)
    own = np.cumsum(np.hypot(*np.diff(np.asarray(ring.coords)[:, :2], axis=0).T))
    for k in range(laps):
        for s, (x, y) in zip(own, np.asarray(ring.coords)[1:, :2]):
            w.feed(x, y, top - (top - flat) * (k + s / size) / laps, w.f_ramp)
    w.follow(ring, flat)
    if not tabs:
        return
    levels = max(1, math.ceil((flat - low) / ap - 1e-6))
    ends = [0.0, *(b for _, b in tabs)]
    between = [(substring(ring, a, b), substring(ring, b, c)) for a, (b, c) in zip(ends, tabs)]
    for k in range(levels):
        before, z = flat - (flat - low) * k / levels, flat - (flat - low) * (k + 1) / levels
        for stretch, tab in between:
            w.feed(*stretch.coords[0], before, w.f_down)
            w.ramp(stretch, before, z)
            w.follow(stretch, z)
            w.feed(*stretch.coords[-1], flat)
            w.follow(tab, flat)


# ---------------------------------------------------------------------------------------------------- edges
def sloped_faces(g, nz: float, low: float, high: float) -> list:
    """The faces of the part with that slope, between two heights: [(z of the lower edge, of the upper one, footprint)]."""
    t = g.tri[(np.abs(g.nz - nz) < 0.02) & (g.area > 1e-6)]
    t = t[(t[:, :, 2].min(axis=1) > low - 0.01) & (t[:, :, 2].max(axis=1) < high + 0.01)]
    if not len(t):
        return []
    corners, index = np.unique(np.round(t.reshape(-1, 3), 3), axis=0, return_inverse=True)
    index = index.reshape(-1, 3)
    pairs = np.concatenate([index[:, [0, 1]], index[:, [1, 2]]])
    _, label = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), shape=(len(corners),) * 2), directed=False)
    faces = {}
    for face in np.unique(label[index[:, 0]]):
        mine = t[label[index[:, 0]] == face]
        key = round(float(mine[:, :, 2].min()), 2), round(float(mine[:, :, 2].max()), 2)
        faces.setdefault(key, []).extend(shapely.polygons(mine[:, :, :2]))
    return [(a, b, unary_union(shapes)) for (a, b), shapes in sorted(faces.items(), reverse=True)]


def cone_forbidden(g, tip: float, slope: float, skip: tuple = (1.0, 0.0)):
    """Where the centre of a cone (radius `slope` per mm over its tip) cannot be. Between the heights `skip` the part does not count:
    it is what is going to be bevelled."""
    tall = g.r / slope
    heights = {tip + tall * k / 32 for k in range(33)}
    heights |= {h - 0.01 for h in g.floors(tip, tip + tall, 0.0) + g.wall_ends(tip, tip + tall) if h - 0.01 > tip}
    return unary_union([g.part_above(h).buffer(max((h - tip) * slope - 0.02, 0.01), quad_segs=32) for h in sorted(heights)
                        if not skip[0] <= h + EPS <= skip[1]] or [Polygon()])


def chamfer(g, w) -> None:
    """The sloped faces the solid has, with a tool of the same angle; if it has none, `chamfer_mm` off the edges of its flat faces."""
    op, slope = g.op, math.tan(math.radians((g.tool.tip_angle_deg or 90.0) / 2))
    g.pointed(slope)
    faces = sloped_faces(g, math.sin(math.atan(slope)), op.z_bottom, op.z_top)
    drawn = bool(faces)
    if not drawn and op.chamfer_mm > 0:
        levels = op.levels or g.floors(op.z_bottom, op.z_top + 2 * EPS)
        faces = [(f - op.chamfer_mm / slope, f, g.floor(f).boundary.buffer(0.02)) for f in levels]
    if not faces:
        g.say("no_edge", "warning", "The part has no bevel of the angle of this tool.",
              "La pieza no tiene ningún chaflán con el ángulo de esta herramienta.")
    for low, high, where in faces:
        best, length = None, 0.0
        for deep in CHAMFER_TIP:
            deep = min(deep, g.r / slope - (high - low) - 0.05)
            if deep <= 0.05:
                continue
            forbidden = unary_union([cone_forbidden(g, low - deep, slope, (1.0, 0.0) if drawn else (low, high)), g.fixtures(low - deep)])
            edge = grow(g.part_above(low if drawn else high - 0.02), deep * slope + SLACK)
            lines = []
            for ring in rings(edge):
                part = ring.intersection(where.buffer(deep * slope + 0.1)).difference(forbidden.buffer(-0.01))
                lines += [ring] if part.length > ring.length - 1e-6 else [p for p in pieces(part) if p.length > 0.2]
            if sum(p.length for p in lines) > length * 1.02:
                best, length = (deep, lines, forbidden), sum(p.length for p in lines)
        if not best:
            c = where.representative_point()
            g.say("not_reached", "warning", "The bevelling tool does not fit at this edge.",
                  "La herramienta de achaflanar no cabe en este borde.",
                  (c.x, c.y, high))
            continue
        deep, lines, forbidden = best
        g.probe = deep * slope
        for line in in_turn(w, lines):
            along_wall(g, w, line if side(g) > 0 else line.reverse(), low - deep, forbidden)
