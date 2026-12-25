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
from .ground import EPS, SLACK, disc, flat, grow, opened, polygons, rings
from .path import turned

LEAD = (0.5, 0.3, 0.15)     # radius of the arc it comes in by, in diameters
OVERLAP = 1.0               # mm a closed wall is gone over twice, so that the beginning leaves no mark
EDGE, EDGE_HIGH = 0.25, 0.5             # mm along the outline, and up it, between the points where it is looked at for the tabs
FRAME = 0.6                 # mm past the cut around the part, where a tab has to find the frame
BEVEL = 1.0                 # mm behind the edge that it is looked at too: with a bevel, the part gets lower than its edge
TAB_HOLD = 1.5              # mm of edge that is the least a tab holds the part by: ours, the same as in `planner`
HEAVY = 7.0                 # times its width of cut that a finishing pass may find beside a sloped face: ours, under the 8 the simulator says
BEVEL_PASS = 0.08           # of the diameter, sideways, that a pass of a bevelling tool takes off: the most that Haas publishes for them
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


def too_much(g, lines, upright, z: float):
    """Where the centre of the tool would find, beside a face that is not upright, more than a finishing pass takes: a strip too wide (how
    far it is from the part does not count: in a sharp corner a sliver is far from both walls), or, where there is none, a circle so tight
    that what is around is many times longer than its own way. What is a twentieth of its depth high, or less, is not counted. `lines`:
    where it is going to go. What is beside the rest of the outline (the frame of a sheet), past its ends or under a clamp, it does not
    find."""
    op, high = g.op, z + 0.05 * g.op.ap_mm
    wide = op.leave_side_mm + HEAVY * (op.ae_mm or 0.1)
    beside = upright.buffer(g.r + op.leave_side_mm + SLACK + 0.05, cap_style="flat")
    strips = opened(g.material(lines.buffer(g.r, cap_style="flat"), high), wide / 2).buffer(g.r)
    tight = [part.buffer(0.02) for part in pieces(lines.difference(beside).difference(strips))
             if g.material(part.buffer(g.r, cap_style="flat"), high).area > wide * part.length]
    return unary_union([strips, *tight]).difference(beside)


def contour_finish(g, w, inside: bool) -> None:
    """The walls, every `ap_mm` at most. A wall that ends between two levels is finished at its own height, after the lower level. Beside a
    sloped or curved face the roughing leaves steps, or did not fit: where that is more than a finishing pass takes, it does not go."""
    op, (top, low) = g.op, limits(g)
    top = max(top, g.highest())
    n = max(1, math.ceil((top - low) / (op.ap_mm or top - low or 1) - 1e-6))
    outline = outlines(g.silhouette()).buffer(0.05) if inside else Polygon()
    leaning = g.leaning(low, top)
    for k in range(1, n + 1):
        z0, z = top - (top - low) * (k - 1) / n, top - (top - low) * k / n
        deeper = None
        for h in [z, *(e + op.leave_floor_mm for e in reversed(g.wall_ends(z - op.leave_floor_mm, z0 - op.leave_floor_mm)))]:
            near, blocked = g.near_part(h, op.leave_side_mm), g.fixtures(h)
            walls = g.part_above(h - op.leave_floor_mm).boundary.difference(outline) if inside else None
            # only while it touches a wall that is not the outline: beyond the end of a step there is nothing to finish
            along = walls.buffer(g.r + op.leave_side_mm + SLACK + 0.05, cap_style="flat") if inside else None
            upright = g.walls(h - op.leave_floor_mm) if leaning else None
            heavy = Polygon()
            if leaning:
                goes = near.boundary.intersection(along) if inside else near.boundary
                heavy = too_much(g, goes.difference(blocked), upright, h)
            lines = []
            for ring in rings(near):
                if g.alone(ring, h).length < 0.05:
                    continue
                part = ring if deeper is None else ring.difference(deeper.boundary.buffer(0.02))
                part = part.intersection(along) if inside else part
                part = part.difference(heavy)
                kept = part.intersection(blocked)
                if kept.length > 0.5:
                    left = polygons(g.remains(g.alone(kept.buffer(g.r).difference(g.part_above(h - op.leave_floor_mm)), h), h))
                    if left:                                        # and not where the other setup had already made the wall
                        p = max(left, key=lambda q: q.area).representative_point()
                        g.say("clamp_in_the_way", "warning", "A clamp or a jaw keeps the tool away from this wall, and something is left there. "
                              "Move the clamp; in a vise, a higher block is held lower down.",
                              "Una brida o una mordaza no deja llegar a esta pared, y ahí queda material. Mueve la brida; en la mordaza, un "
                              "bloque más alto se coge más abajo.", (p.x, p.y, h))
                part = part.difference(blocked)
                lines += [ring] if part.length > ring.length - 1e-6 else [p for p in pieces(part) if p.length > 0.05]
            forbidden = unary_union([near, blocked, heavy])
            for line in in_turn(w, lines):
                for at in w.layers(line, h):
                    along_wall(g, w, line if side(g) > 0 else line.reverse(), at, forbidden)
            covered = near.buffer(-(g.r + op.leave_side_mm + SLACK))
            part = g.part_above(h - op.leave_floor_mm).buffer(op.leave_side_mm)
            stays = covered.difference(part)
            if leaning:             # a corner it has gone by; where it has not, beside a sloped face, the ball that comes after may fit
                stays = stays.intersection(unary_union([upright.buffer(g.r), *(line.buffer(g.r + 0.2) for line in lines)]))
            g.not_reached(g.alone(stays, h), part, h, "warning")
            if h == z:
                deeper = near


# ---------------------------------------------------------------------------------------------------- cutting the part out
class Edge:
    """What a tab would get hold of at each point along the line that cuts the part out: at which heights the part gets to its outline there,
    and there is sheet from it to the frame. A step, or a lip half way up, gets to it higher than the bottom of the part; and what the other
    setup took off outside the outline is no sheet any more."""
    def __init__(self, g, ring, outline, low: float):
        n = max(8, math.ceil(ring.length / EDGE))
        self.at, self.length = np.arange(n) * ring.length / n, ring.length
        points = shapely.line_interpolate_point(ring, self.at)
        wall = outline.exterior
        along = shapely.line_locate_point(wall, points)
        p, q = shapely.get_coordinates(points), shapely.get_coordinates(shapely.line_interpolate_point(wall, along))
        inward = (q - p) / np.maximum(np.hypot(*(q - p).T), 1e-9)[:, None]
        go = np.abs(np.roll(along, -1) - along)
        go, straight = np.minimum(go, wall.length - go), np.hypot(*(np.roll(q, -1, axis=0) - q).T)
        self.long = np.where(go > 1.6 * straight + 0.01, 0.0, np.minimum(go, ring.length / n))      # from tooth to tooth there is no edge
        flats = g.tri[(np.abs(g.nz) > 0.99999) & (g.area > 0)][:, 0, 2]
        ends = sorted({low, *np.round([*flats, g.tri[:, :, 2].max()], 3).tolist()})
        self.z = np.array([a + (b - a) * k / m for a, b in zip(ends, ends[1:]) if b > low + 1e-6
                           for m in [math.ceil((b - a) / EDGE_HIGH - 1e-6)] for k in range(m)] + ends[-1:])
        across = [p - inward * (g.r * far) for far in (-0.9, 0.0, 0.9)] + [p - inward * (g.r + FRAME)]
        self.held, self.behind = np.zeros((2, n, len(self.z) - 1), dtype=bool)       # `behind` the bevel that the edge may have
        for k, z in enumerate((self.z[1:] + self.z[:-1]) / 2):
            sheet, part = g.stock_at(z), flat(g.part.slice(float(z)))
            there = np.logical_and.reduce([shapely.contains_xy(sheet, some) for some in across])
            self.held[:, k], self.behind[:, k] = (there & shapely.contains_xy(part, q + far * inward) for far in (0.1, BEVEL))

    def tab(self, d: float, width: float, height: float) -> tuple:
        """A tab with its middle at `d`: (how well it holds: 2 all it should, 1 enough, 0 next to nothing; how thick it is, negative; where
        its top goes)."""
        off = np.abs((self.at - d + self.length / 2) % self.length - self.length / 2)
        some = off <= width / 2
        long = self.long[some] @ self.held[some]                                     # mm of edge at each height
        share = self.held[some].mean(axis=0)                                         # and how much of the tab has edge in front
        there = np.flatnonzero(long >= min(TAB_HOLD, width / 2))
        if not len(there):
            return 0, 0.0, None
        first = np.flatnonzero((self.long[some] @ self.behind[some])[:there[0] + 1] >= min(TAB_HOLD, width / 2))
        first, best = int(first[0]) if len(first) else int(there[0]), None
        for k in range(first, there[-1] + 1):
            top = min(float(self.z[k]) + height, float(self.z[there[-1] + 1]))
            high = np.clip(np.minimum(self.z[1:], top) - np.maximum(self.z[:-1], self.z[k]), 0, None)
            thick = round(top - float(self.z[first]), 2)
            much = round(min(1.0, float(high @ share) / height), 1)
            what = 0 if high @ long < 0.7 * TAB_HOLD * height else 1 + much if much >= 0.7 and thick <= 1.5 * height else 1
            found = what, -thick, top
            best = max(best or found, found, key=lambda t: t[:2])
        return best


def tab_places(ring, count: int, width: float, between: float, tab) -> list:
    """Where along the line the tabs go, and how high: [(mm along it, height)]. Evenly, each moved to where it holds best, and there to the
    straightest place, never nearer to the next than `between`. What would hold nothing goes anywhere else it does, far from the others,
    or is left out. `tab(d)`: what one holds there."""
    out, lost, gap = [], 0, ring.length / count

    def worth(d: float) -> tuple:
        a, b = ring.interpolate((d - width / 2) % ring.length), ring.interpolate((d + width / 2) % ring.length)
        what, thin, top = tab(d % ring.length)
        return (what, thin, round(a.distance(b) / width, 3)), d % ring.length, top
    for i in range(count):
        best = None
        for move in np.linspace(0, min(gap / 4, (gap - width - between) / 2), 13):
            for d in ((i + 0.5) * gap + move, (i + 0.5) * gap - move):
                found = worth(d)
                best = found if best is None or found[0] > best[0] else best
        if best[0][0]:
            out.append(best[1:])
        else:
            lost += 1
    for _ in range(lost):
        found = []
        for d in np.arange(0, ring.length, 1.0):
            far = min((abs((d - o + ring.length / 2) % ring.length - ring.length / 2) for o, _ in out), default=math.inf)
            if far >= width + between:
                how, at, top = worth(d)
                if how[0]:
                    found.append((far, how, at, top))
        if not found:
            break
        out.append(max(found)[2:])
    return sorted(out)


def cutout(g, w) -> None:
    """Around the part, `ap_mm` per lap at most, to under it. The tabs are gone over."""
    op, (top, low) = g.op, limits(g)
    outline = grow(g.part_above(low), g.r + op.leave_side_mm + SLACK)
    blocked = g.fixtures(low)
    for solid in (Polygon(p.exterior) for p in polygons(outline)):
        ring = rings(solid)[0] if side(g) > 0 else rings(solid)[0].reverse()
        if ring.intersects(blocked):
            c = ring.intersection(blocked).representative_point()
            g.say("clamp_in_the_way", "error", "A clamp is in the way of the cut around the part: move it.",
                  "Una brida estorba al corte que rodea la pieza: hay que moverla.", (c.x, c.y, low))
            continue
        tabs, whole = [], unary_union([Polygon(q.exterior) for q in polygons(g.part_above(low))])
        if op.tabs and op.tabs.get("count"):
            ring, tabs = with_tabs(g, ring, whole.intersection(solid), op.tabs, low)
        around(w, ring, start_height(w, *ring.coords[0], low, ring), low, tabs)
        g.cut(ring, max([low, *(h for _, _, h in tabs)]))
        covered = solid.buffer(-(g.r + op.leave_side_mm + SLACK))
        g.not_reached(opened(g.material(covered.difference(whole), low), SLIVER), whole, low, "warning")


def with_tabs(g, ring, outline, wanted: dict, low: float) -> tuple:
    """The line, begun where the highest tab ends, and where along it each tab begins and ends, and its top: [(from, to, height)]."""
    width = wanted["width_mm"] + g.tool.d_mm
    count = max(int(ring.length / (width + 2 * g.tool.d_mm)), min(2, int(ring.length / (width + g.tool.d_mm))))     # a part does not
    count = min(int(wanted["count"]), count)                                                                         # hang from one
    places = []
    if count:
        edge = Edge(g, ring, max(polygons(outline), key=lambda p: p.area), max(low, -g.setup.stock_mm[2]))
        places = tab_places(ring, count, width, g.tool.d_mm, lambda d: edge.tab(d, wanted["width_mm"], wanted["height_mm"]))
    if len(places) < wanted["count"]:
        g.say("fewer_tabs", "warning",
              "This step should leave {count} tabs, and leaves {n}: there is no room for more, or nothing of the part for them to hold. If it "
              "goes in the vise, it is safer there.",
              "Este paso debería dejar {count} puentes y deja {n}: no caben más, o en el resto del contorno no hay de dónde coger la pieza. "
              "Si cabe en la mordaza, ahí va más segura.", n=len(places), count=int(wanted["count"]))
    if not places:
        return ring, []
    begin = max(places, key=lambda t: (t[1], t[0]))[0] + width / 2
    return turned(ring, begin), sorted(((t - begin) % ring.length - width / 2, (t - begin) % ring.length + width / 2, high)
                                       for t, high in places)


def around(w, ring, top: float, low: float, tabs: list) -> None:
    """Laps along a closed line, going down all the time from `top`, and a last one level, at `low`. With tabs that one is at the highest of
    them, and from there on only what is between those that are higher is cut, level by level: into each stretch it goes down where it has
    already been, and then there and back along the stretch itself. The height of each tab is a level, for it to be cut at."""
    size, ap = ring.length, w.op.ap_mm or math.inf
    flat = min(max(h for _, _, h in tabs), top) if tabs else low
    laps = math.ceil((top - flat) / min(w.slope * size, ap) - 1e-9)
    own = np.cumsum(np.hypot(*np.diff(np.asarray(ring.coords)[:, :2], axis=0).T))
    for k in range(laps):
        for s, (x, y) in zip(own, np.asarray(ring.coords)[1:, :2]):
            w.feed(x, y, top - (top - flat) * (k + s / size) / laps, w.f_ramp)
    w.follow(ring, flat)
    if not tabs:
        return
    before, heights = flat, sorted({h for _, _, h in tabs if low + 1e-6 < h < flat - 1e-6} | {flat, low}, reverse=True)
    for high, end in zip(heights, heights[1:]):
        levels = max(1, math.ceil((high - end) / ap - 1e-6))
        for k in range(levels):
            z, begin = high - (high - end) * (k + 1) / levels, 0.0
            for a, b, h in tabs:
                if h < z + 1e-6:                                                    # it is not there yet: it is cut like the rest
                    continue
                stretch, tab, over = substring(ring, begin, a), substring(ring, a, b), min(h, flat)
                w.feed(*stretch.coords[0], before, w.f_down)
                w.ramp(stretch, before, z)
                w.follow(stretch, z)
                w.feed(*stretch.coords[-1], over)
                w.follow(tab, over)
                begin = b
            before = z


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
    """The sloped faces the solid has, with a tool of the same angle; if it has none, `chamfer_mm` off the edges of its flat faces. A wide
    one, in several passes, each a little lower."""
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
            if high - low > g.r / slope - 0.1:
                g.say("not_reached", "warning", "This bevel is {w} mm wide, and the edge of the bevelling tool only {r} mm: it is not made. It "
                      "takes a wider tool, or doing it by hand.",
                      "Este chaflán tiene {w} mm de ancho, y el filo de la herramienta de achaflanar solo {r}: no se hace. Hace falta una más "
                      "ancha, o hacerlo a mano.", (c.x, c.y, high), w=round((high - low) * slope, 2), r=round(g.r, 2))
            else:
                g.say("not_reached", "warning", "The bevelling tool does not fit at this edge: do it by hand, with a file.",
                      "La herramienta de achaflanar no cabe en este borde: hazlo a mano, con una lima.", (c.x, c.y, high))
            continue
        deep, lines, forbidden = best
        g.probe = deep * slope
        solid = g.stock_at(low - deep / 2)
        for line in in_turn(w, lines):                                               # and where its way is not open, from the face
            much = high - low + (deep if solid.intersection(line).length > 0.1 * line.length else 0.0)
            n = max(1, math.ceil(much * slope / (BEVEL_PASS * g.tool.d_mm) - 0.1))
            for k in reversed(range(n)):
                along_wall(g, w, line if side(g) > 0 else line.reverse(), low - deep + k * much / n, forbidden)
