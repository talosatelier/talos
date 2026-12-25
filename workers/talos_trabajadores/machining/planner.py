"""The steps, in order, with the tool of each and why: `plan(features, request, setups) -> (operations, tools, notices)`.

In each setup: face, rough, floors, walls, spot, drill, and what has a tolerance at the end; then threads, and cutting the part out. A step
waits only for those it needs, and among those that can go the one with the tool already in the spindle goes first: fewer changes.

- A hole has **its own steps** if a drill makes it, if it is too small for the roughing tool, or if it has a fit. The others are walls like
  any other. Those with their own go in `holes` of `rough` and `contour_finish`, which do not touch them.
- The ids come from the setup, the kind and a count, so the same request gives the same ids. Those with `-in-` leave the outline alone,
  because another step makes it: `inside(op, operations)`.
- Before a hole is given to a setup and a tool, the whole tool is put there, with its shank and its holder, among what will be around it
  then (`setups.around`). Of two sides, the clear one. If nothing gets to it, the step is not in the plan and a notice says what it takes:
  the plan asks for nothing that the simulation would refuse.
- From a side, what is milled is what goes down from there and is shut at both ends for the main setups (`Place.closed`): the rest is
  theirs. A side where nothing can be made is taken out of the plan (`idle`), and what is lost with it is said by name.
- What a step leaves for a later one can be changed by hand up to what that one takes off, and that one is worked out for it. What no step
  takes off afterwards cannot be changed (`most` in `step`).
- Where Z is touched off is not decided here: `change_steps` and `zero_steps` put it into words when the pipeline knows it.

Ours, and not of a source: the constants below."""

from __future__ import annotations

import functools
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

import numpy as np
import shapely
from shapely import Polygon
from shapely.ops import unary_union

from ..comun.demostracion import Fallo
from . import cutting, setups as holding
from .cutting import fail, notice, text
from .model import Features, Hole, Machine, Operation, Request, Setup, Text, Tool
from .toolpath.ground import FIXTURE_GAP
from .toolpath.holes import POINT_DEG, SPOT

MILLS = ("flat", "o_flute")
EXACT = 0.05                # mm a drill may differ from its hole
TURNS = 1.1                 # a hole is opened in a helix from this many times the tool on
WIDE = 1.7                  # and from this many times on, the roughing does it
MOUTH = 2.5                 # x its diameter: how wide the bevel, the countersink or the round over a hole may be to be taken as its mouth
CORNER = 0.1                # mm that a corner may come out rounder than drawn: 0.04 mm of material in it
PLATE = 25.0                # mm of flat surface that a common touch plate needs
TABS = {"count": 4, "width_mm": 6.0}
TAB_HOLD = 1.5              # mm of part, at least, that a tab gets hold of on an outline with teeth. Ours: nobody publishes one
OVERLAP = 1.05              # of the radius of the tool that cuts the part out: what the thinner one opens for it. Ours: with more,
                            # it eats the tips of the teeth away too, and the part hangs from them
THROUGH = 0.3               # mm under the part a cut goes, so that no skin is left
HAND_MIN = (2.0, 1.5)       # minutes to tap by hand: getting ready, and each hole
AROUND = 8.0                # mm: the widest tool that cuts a part out of its sheet
DRY = ("pom", "cfrp")       # tapped without oil
NEAR = 0.04                 # mm that what is wider than a hole stays over its mouth, if its face was cut in another setup
SHARP = 0.21                # x its diameter: what a round tool leaves in a square corner
LONG = 8.0                  # hours of taking material off: from here on it is said
WALLS = {"pom": "plastic", "mdf": None, "cfrp": None}       # which figure of the thinnest wall is that of each; the others are metals
AIR = 0.15                  # mm between a tool and a wall, which may still have the last pass on it
HOLDER = 34.0               # mm of holder that are supposed if the tool does not say
HIGH = 500.0                # mm: over anything
OFF_JAWS = FIXTURE_GAP / 2 + 0.01     # mm that the milling stays over the jaws: lower, `toolpath` goes round them, and leaves a rim beside
                            # them. At just that gap, the heights are rounded and it may go round them too
TAP_OUT = 0.5               # mm of the thread of a tap that stay out of the hole, when its shank does not fit in it
ENOUGH = 1.5                # x its diameter: this much thread is taken as enough for a screw
FLOOR = 0.5                 # mm, the most that may be left on a floor for its last pass
OWN = (0.001, 0.0015)       # mm that the wall of a fit stays off its widest and its narrowest: what the rounding of the moves takes
TOUCHED = 0.02              # mm: the figures of a pass that finishes are not worked out for less
LEAVES = ("leave_side_mm", "leave_floor_mm")
RANK = {"face": 0, "rough": 1, "floor_finish": 3, "contour_finish": 4, "surface_finish": 5, "bore": 6, "spot": 7, "drill": 8, "chamfer": 10,
        "ream": 11, "tap": 12, "cutout": 14}


@functools.lru_cache(maxsize=1)
def dialects() -> dict:
    return json.loads((Path(__file__).parent / "data" / "dialects.json").read_text(encoding="utf-8"))["dialects"]


def reach(tool: Tool) -> float:
    """How deep under what is around it a tool cuts. A shank no wider than the edges may go a little under."""
    out = tool.stickout_mm - 1 if tool.stickout_mm else math.inf
    return min(tool.flute_length_mm + (0.4 if tool.shank_d_mm <= tool.d_mm else 0.0) if tool.flute_length_mm else 3 * tool.d_mm, out)


def deep(tool: Tool) -> float:
    """The same if the walls around are not finished yet: a shank no wider than the edges goes down between them without touching."""
    if tool.stickout_mm and tool.shank_d_mm and tool.shank_d_mm <= tool.d_mm + 1e-6:
        return max(reach(tool), tool.stickout_mm - 1)
    return reach(tool)


def point(tool: Tool) -> float:
    """How high the point of a drill is: over it, its full diameter begins."""
    return tool.d_mm / 2 / math.tan(math.radians((tool.tip_angle_deg or POINT_DEG) / 2))


def low_for(tool: Tool) -> float:
    """How deep the foot of a bevel may be: its tool goes up to 1 mm under it."""
    flute = tool.flute_length_mm if tool.flute_length_mm and tool.shank_d_mm > tool.d_mm else math.inf
    return min(tool.stickout_mm - 1 if tool.stickout_mm else math.inf, flute) - 1


def inside(op: Operation, operations: list) -> bool | float:
    """Whether `rough` or `contour_finish` leaves the outline of the part alone. A number: all but its gaps, those that a tool of that
    radius does not get into."""
    return getattr(op, "gaps", 0.0) or "-in-" in op.id


# ---------------------------------------------------------------------------------------------------- one setup
class Pocket(NamedTuple):
    """What goes down from a side between two heights."""
    top: float
    low: float
    region: object          # what has to be opened: halfway down, or at the top if its floor is not flat
    mouth: object           # with what a bevel opens at the top
    foot: object            # at its lowest, if anything of it is flat there
    uneven: bool            # its floor slopes, or is round
    through: bool           # there is nothing under its foot


class Place:
    """The part as it is in a setup: heights in its frame."""
    def __init__(self, f: Features, setup: Setup, before: list):
        self.f, self.setup, self.m = f, setup, np.array(setup.matrix)
        self.lo, self.hi = holding.placed(f, setup)
        self.view = holding.view(f, setup.up)
        self.sheet, self.side, self.raw = setup.holding in holding.SHEET, setup.side, setup.side and setup.raw
        self.turned = None if self.side else next((p for p in before if not p.side), None)
        self.near = NEAR if self.side and not self.raw else 0.0
        self.pockets, self.left = [], None              # of a side: [Pocket]; mm that the roughing leaves on the walls
        self.outline, self.low, self.around, self.covered = False, None, None, -math.inf
        self.opened = set()             # the holes with a fit, and those behind them, that the roughing goes into; of those made here, only
                                        # if it leaves nothing of them to open, or nothing else can open them
        self.down = math.inf            # how low the roughing goes; not at all, if nobody says
        self.mouths = {}                # {hole: (height, diameter, a cone)} of those that open out above their cylinder: `funnels`
        self.top, self.bottom, sz = float(self.hi[2]), float(self.lo[2]), setup.stock_mm[2]
        self.limit = -sz + setup.grip_mm if setup.grip_mm > 0 else -sz - (1.0 if self.sheet else 0.0)
        self.through = holding.SHEET_THROUGH if self.sheet else THROUGH                         # how far what goes through goes past it

    @functools.cached_property
    def there(self):
        """The part, in the frame of the setup; None if the solid is not known."""
        return holding._there(self.setup.solid, self.setup)

    def at(self, p) -> np.ndarray:
        return (self.m @ [*p, 1.0])[:3]

    def z(self, along: float) -> float:
        """A height given along `up` in the frame of the part."""
        return float(along + self.m[2, 3])

    def ends(self, h) -> tuple:
        """The two ends of a hole, the upper one first."""
        a, b = self.at(h.position), self.at(np.subtract(h.position, np.multiply(h.axis, h.depth_mm)))
        return (a, b) if a[2] >= b[2] else (b, a)

    def sees(self, h) -> bool:
        a = np.dot(h.axis, self.setup.up)
        return a > 0.999 or (h.through and a < -0.999)

    def above(self, q: dict, r: float) -> float:
        """How high over the mouth of a hole is the highest thing at less than `r` mm of its middle."""
        if self.around is None:
            return 0.0
        there = _cylinder(q["x"], q["y"], r, r, q["z_top"] + 0.02, HIGH) ^ self.around
        return max(there.bounding_box()[5] - q["z_top"], 0.0) if there.volume() > 1e-3 else 0.0

    def closed(self, mains: list) -> list:
        """[Pocket] of what goes down from this side and no tool gets into from the setups that look along `mains`: at each height, what has
        part at both ends of them. Without the round holes: they have their own steps."""
        solid = self.there
        ways = {tuple(int(x) for x in (self.m[:3, :3] @ up).round()) for up in mains}
        if solid is None or not ways or any(w[2] for w in ways):
            return []
        k = 0 if next(iter(ways))[0] else 1
        ends = [w[k] for w in ways]
        heights = sorted({round(self.top, 3), round(self.bottom, 3), *_flats(solid)}, reverse=True)
        holes, out, step = [], [], 0.25
        for h in self.f.holes:
            if holding.along(h, self.setup.up):
                (a, b), (high, wide) = self.ends(h), self.mouths.get(h.id, (-math.inf, 0.0))[:2]
                holes += [(a[2] + 0.02, b[2] - (0.02 if h.bottom == "flat" else h.d_mm), shapely.Point(a[:2]).buffer(h.d_mm / 2 + CORNER)),
                          (high, a[2], shapely.Point(a[:2]).buffer(wide / 2 + CORNER))]

        @functools.lru_cache(maxsize=None)
        def open_at(z: float):
            section = _region(solid.slice(z))
            if section.is_empty:
                return section
            x0, y0, x1, y1 = section.bounds
            at = np.arange((x0, y0)[1 - k] + step / 2, (x1, y1)[1 - k], step)
            lines = shapely.linestrings([[(x0 - 1, v), (x1 + 1, v)] if k == 0 else [(v, y0 - 1), (v, y1 + 1)] for v in at])
            strips = []
            for v, b in zip(at, shapely.bounds(shapely.intersection(lines, section))):
                if not np.isnan(b[0]):                                             # with one setup only, the other end is shut by the board
                    lo, hi = b[k] if -1 in ends else (x0, y0)[k], b[k + 2] if 1 in ends else (x1, y1)[k]
                    strips.append(shapely.box(lo, v - step / 2, hi, v + step / 2) if k == 0 else
                                  shapely.box(v - step / 2, lo, v + step / 2, hi))
            over = _region(solid.trim_by_plane((0.0, 0.0, 1.0), z).project())
            region = unary_union(strips).difference(unary_union([over, *(o for a, b, o in holes if b < z < a)]))
            return unary_union([p for p in shapely.get_parts(region.buffer(-step).buffer(step)) if p.area > 1.0])

        def end_of(high: float, low: float) -> float:
            """How low it gets, if at `low` there is nothing of it any more."""
            for _ in range(8):
                middle = (high + low) / 2
                high, low = (high, middle) if open_at(middle).is_empty else (middle, low)
            return round(high, 3)
        for top, low in zip(heights, heights[1:]):
            if top - low < 0.02:
                continue
            edge = min(0.05, (top - low) / 4)
            mouth, middle, foot = open_at(top - edge), open_at((top + low) / 2), open_at(low + edge)
            region, end = mouth if middle.is_empty else middle, low
            if region.is_empty:
                continue
            if foot.is_empty:
                end = end_of(top - edge if middle.is_empty else (top + low) / 2, low + edge)
            uneven, whole = region.difference(foot.buffer(0.05)).area > 1.0, unary_union([mouth, region])
            under = _region(solid.slice(low - 0.02)) if low > self.bottom + 0.03 else Polygon()
            out.append(Pocket(top, end, whole if uneven else region, whole, foot, uneven, foot.difference(under).area > 1.0))
        return out

    def funnels(self) -> dict:
        """{hole: (how high its mouth begins, how wide it is there, whether it is a cone)} of the holes with a countersink, a bevel or a
        round over their cylinder: that is still there when they are drilled, so the drill goes in from its top, and no mill gets into it
        before the step that cuts it."""
        if self.there is None or self.raw:
            return {}
        out, levels = {}, sorted({*_flats(self.there), self.top})
        section = functools.lru_cache(maxsize=None)(lambda z: _region(self.there.slice(z)))
        for h in self.f.holes:
            if not holding.along(h, self.setup.up):
                continue
            x, y, low = self.ends(h)[0]
            for top in (z for z in levels if z > low + 0.03):
                free = []
                for z in np.linspace(low + 0.01, top - 0.01, 6).round(3):
                    region = section(float(z))
                    free.append(float(region.distance(shapely.Point(x, y))) if not region.is_empty else math.inf)
                if not free[0] > 0.45 * h.d_mm or not free[-1] <= MOUTH * h.d_mm / 2 or min(np.diff(free)) < 1e-3:
                    break
                out[h.id] = float(top), round(2 * free[-1] + 0.04, 3), bool(np.ptp(np.diff(free)) < 0.02)
        return out

    def opens(self, q: dict) -> bool:
        """Whether there is nothing under a hole, so that a tap may go on past its end: neither its bottom nor, before the part is turned
        over, the rest of the block."""
        return q["through"] and (self.turned is not None or q["z_bottom"] <= 0.05 - self.setup.stock_mm[2])

    def outline_from_above(self):
        """The outline of the part, filled; None if the solid is not known."""
        if self.there is None:
            return None
        rings = [Polygon(r) for r in self.there.project().to_polygons()]
        return unary_union([Polygon(r.exterior).buffer(0) for r in rings if r.exterior.is_ccw])

    def tight_inside(self, d: float) -> tuple | None:
        """(widest tool, mm deep) that all that is open to this face takes, without its round holes nor its outline; None if a tool of
        diameter `d` does."""
        solid, filled = self.there, self.outline_from_above().buffer(CORNER)
        holes = [shapely.Point(self.ends(h)[0][:2]).buffer(h.d_mm / 2 + CORNER) for h in self.f.holes if self.sees(h)]
        sections = {}
        for z in {self.bottom, *self.floors}:
            above = solid.trim_by_plane((0.0, 0.0, 1.0), z + 0.02).project().to_polygons()
            rings = [Polygon(r) for r in above]
            whole = unary_union([r.buffer(0) for r in rings if r.exterior.is_ccw]).difference(
                unary_union([r.buffer(0) for r in rings if not r.exterior.is_ccw]))
            sections[z] = unary_union([whole, *holes])

        def tight(d: float) -> list:
            return [z for z, x in sections.items() if gaps(x, d, filled)]
        low = tight(d)
        if not low:
            return None
        lo, hi = 0.0, d
        for _ in range(8):
            middle = (lo + hi) / 2
            lo, hi = (lo, middle) if tight(middle) else (middle, hi)
        return lo, self.over - min(low)

    def fits(self, tool: Tool, q: dict, tip: float, round_: float = 0.0) -> bool:
        """Whether a tool gets down to the height `tip` in that hole, going round at `round_` mm of its middle: over the mouth of the hole
        there is nothing where its edges, its shank or its holder will be, and what is wider than the hole stays out of it."""
        if q["z_top"] < self.covered - 0.01:
            return False
        for wide, up in ((tool.shank_d_mm, tool.flute_length_mm), (tool.holder_d_mm or HOLDER, tool.stickout_mm)):
            if up and wide / 2 + round_ > q["d_mm"] / 2 + 0.01 and tip + up < q["z_top"] + self.near - 1e-6:
                return False
        if self.around is None:
            return True
        x, y, r = q["x"], q["y"], tool.d_mm / 2 + round_ + (0.05 if tool.kind == "drill" else AIR)
        full = tip + (tool.d_mm / 2 / math.tan(math.radians((tool.tip_angle_deg or 90) / 2)) if tool.kind == "spot" else 0.0)
        body = [_cylinder(x, y, r, r, full, HIGH)]
        if full > tip:
            body.append(_cylinder(x, y, AIR, r, tip, full))
        if tool.flute_length_mm and tool.shank_d_mm > tool.d_mm:
            r = tool.shank_d_mm / 2 + round_ + AIR
            body.append(_cylinder(x, y, r, r, tip + tool.flute_length_mm, HIGH))
        if tool.stickout_mm:
            r = (tool.holder_d_mm or HOLDER) / 2 + round_ + AIR
            body.append(_cylinder(x, y, r, r, tip + tool.stickout_mm, HIGH))
        return all((b.trim_by_plane((0.0, 0.0, 1.0), q["z_top"] + 0.02) ^ self.around).volume() < 1e-3 for b in body)

    def hole(self, h, bare: bool = False) -> dict:
        """What its steps are told. It begins at the top of its mouth, or, `bare`, where its cylinder does."""
        a, b = self.ends(h)
        top = 0.0 if self.raw else self.mouths[h.id][0] if h.id in self.mouths and not bare else float(a[2])
        return {"id": h.id, "x": round(float(a[0]), 4), "y": round(float(a[1]), 4), "z_top": round(top, 4),
                "z_bottom": round(float(b[2]), 4), "d_mm": h.d_mm, "through": h.bottom == "open"}

    def kept(self, h) -> dict:
        """The same for the mills that go by it: as wide as its mouth."""
        return {**self.hole(h), "d_mm": self.mouths[h.id][1]} if h.id in self.mouths else self.hole(h)


def _flats(solid) -> set:
    """Heights of its flat level faces, also of those with something in front: the back of a wall is only seen from inside."""
    tri, n, size = holding._triangles(solid)
    level = np.abs(n[:, 2]) > (1 - 1e-6) * np.maximum(size, 1e-9)
    heights, which = np.unique(np.round(tri[level][:, 0, 2], 3), return_inverse=True)
    return {float(z) for z, area in zip(heights, np.bincount(which.ravel(), size[level])) if area > 1.0}


def _region(section):
    """CrossSection → region."""
    rings = [Polygon(p).buffer(0) for p in section.to_polygons() if len(p) > 2]
    return functools.reduce(shapely.symmetric_difference, sorted(rings, key=lambda p: -p.area), Polygon())


def left_in(region, d: float) -> float:
    """mm of material that a tool of diameter `d` leaves in a region it cuts from the inside; infinite if it does not get into a piece."""
    worst = 0.0
    for piece in shapely.get_parts(region):
        got = piece.buffer(-d / 2).buffer(d / 2)
        if got.is_empty:
            return math.inf
        for bit in shapely.get_parts(piece.difference(got.buffer(CORNER))):
            if bit.geom_type == "Polygon" and bit.area > 0.05:
                worst = max(worst, float(shapely.distance(shapely.points(np.asarray(bit.exterior.segmentize(0.2).coords)), got).max()))
    return worst


def gaps(outline, d: float, within=None) -> float:
    """mm of material that a tool of diameter `d` leaves on the outline, or `within` a region."""
    closed = outline.buffer(d / 2).buffer(-d / 2)
    closed = closed if within is None else closed.intersection(within)
    left = [p for p in shapely.get_parts(closed.difference(outline.buffer(CORNER))) if p.geom_type == "Polygon" and p.area > 0.05]
    return max((float(shapely.distance(shapely.points(np.asarray(p.exterior.segmentize(0.2).coords)), outline).max()) for p in left),
               default=0.0)


def name_mills(operations: list) -> None:
    """If all that stops the plan are drills that the spindle cannot drive, and for each there is a mill that opens its holes, the error names
    it, with its measures: it is what is read first. Not if something else stops the plan: with that mill there would be no files either. The
    dimples of those holes do not count: a mill needs none."""
    opened = {q["id"] for o in operations if getattr(o, "way", None) for q in o.holes}
    stuck = [(o, [n for n in o.notices if n.level == "error"]) for o in operations
             if o.kind != "spot" or not {q["id"] for q in o.holes} <= opened]
    stuck = [(getattr(o, "way", None), bad) for o, bad in stuck if bad]
    if all(way and all(n.code == "over_power" for n in bad) for way, bad in stuck):
        for way, bad in stuck:
            for n in bad:
                n.text = Text(n.text.en.replace(cutting.ANY_MILL.en, way.en), n.text.es.replace(cutting.ANY_MILL.es, way.es))


def tab_width(outline, d: float) -> float:
    """How wide a tab has to be to hold `TAB_HOLD` of the part wherever it falls, once the gaps of the outline are empty (between two teeth
    there is nothing to hold, only their tips); or as wide as they fit, if that is less."""
    part, step = max(shapely.get_parts(outline), key=lambda p: p.area), 0.25
    ring = Polygon(part.buffer(d / 2).exterior).exterior
    points = shapely.line_interpolate_point(ring, np.arange(0, ring.length, step))
    along = shapely.line_locate_point(part.exterior, points)
    moved = np.abs(np.diff(along, append=along[:1]))
    open_ = shapely.distance(points, part) > shapely.distance(points, part.buffer(d).buffer(-d)) + 0.02
    held = np.where(open_, 0.0, np.minimum(np.minimum(moved, part.exterior.length - moved), step))
    total = np.concatenate([[0], np.cumsum(np.concatenate([held, held]))])
    most, own = math.floor(ring.length / TABS["count"] - 3 * d - 1), TABS["width_mm"]
    for wide in range(math.ceil(own), most + 1):
        n = round(wide / step)
        if (total[n:n + len(held)] - total[:len(held)]).min() >= TAB_HOLD:
            return float(wide)
    return float(max(own, most))


def _down(mm: float) -> float:
    """Of a depth, no more than there is: two decimals."""
    return math.floor(100 * mm + 1e-6) / 100


def _prism(region, low: float, high: float):
    """What there is under a region between two heights."""
    from manifold3d import CrossSection, FillRule, Manifold
    rings = [np.asarray(r.coords)[:-1] for p in shapely.get_parts(region) if p.geom_type == "Polygon" for r in (p.exterior, *p.interiors)]
    return Manifold.extrude(CrossSection(rings, FillRule.EvenOdd), high - low).translate((0, 0, low))


def _cylinder(x: float, y: float, r0: float, r1: float, low: float, high: float):
    from manifold3d import Manifold
    return Manifold.cylinder(high - low, r0, r1, 64).translate((x, y, low))


class Planner:
    def __init__(self, f: Features, request: Request, setups: list):
        self.f, self.r, self.setups, self.machine, self.material = f, request, setups, request.machine, request.material
        self.final, self.notices, self.operations = request.mode == "final", [], []
        self.tools, self.hand = list(request.tools), []
        self.data = cutting.data()["materials"][request.material]
        self.leave = cutting.data()["rules"]["finishing_allowance_mm"]["range"][1]
        self.places = []
        for s in setups:
            self.places.append(Place(f, s, self.places))
        self.overrides = {k: dict(v) for k, v in request.overrides.items()}
        self.told, self.missing, self.lost, self.weak, self.unmade = set(), [], set(), set(), []

    # ------------------------------------------------------------------------------------------------ tools
    def mills(self, depth: float, widest: float = math.inf, rough: bool = False) -> list:
        """The flat ones that reach, the best first: the widest; of two alike, the one with published figures for this. `rough`: something
        is left on the walls."""
        how = deep if rough else reach
        found = [t for t in self.tools if t.kind in MILLS and t.d_mm <= widest + 1e-6 and how(t) >= depth - 1e-6]

        def key(t: Tool) -> tuple:
            row, said = cutting.pick(self.material, t, self.machine.kind, "slot")
            one = t.kind == "o_flute"
            return -t.d_mm, len(said), one != (self.material == "pom"), -t.flutes, t.number
        return sorted(found, key=key)

    def none(self, depth: float, widest: float) -> Exception:
        """What is missing, with its measures."""
        if widest < 50:
            return fail("no_tool",
                        "No tool in your magazine can do this: a flat end mill of {d} mm or less with {l} mm of cutting length is needed.",
                        "Ninguna herramienta de tu almacén puede hacerlo: hace falta una fresa plana de {d} mm o menos con {l} mm de corte "
                        "útil.",
                        d=math.floor(widest * 10) / 10, l=math.ceil(depth * 2) / 2)
        return fail("no_tool",
                    "No tool in your magazine reaches deep enough: a flat end mill with {l} mm of cutting length, and sticking out more "
                    "than that, is needed. If you find none that long, split the part in the design into lower ones to join "
                    "afterwards.",
                    "Ninguna herramienta de tu almacén llega tan hondo: hace falta una fresa plana con {l} mm de corte útil, y que salga "
                    "más que eso de la pinza. Si no la encuentras tan larga, divide la pieza en el diseño en otras más bajas que se "
                    "unan después.", l=math.ceil(depth * 2) / 2)

    @staticmethod
    def through(place: Place, tool: Tool, high: float) -> float:
        """How deep a tool that gets `THROUGH` under something `high` goes there: in a sheet lower than that, but not past its reach."""
        return high + min(place.through, max(reach(tool) - high, THROUGH))

    # ------------------------------------------------------------------------------------------------ one step
    def step(self, place: Place, kind: str, tool: Tool, title, goal, why, z_top: float, z_bottom: float, geometry: dict | None = None,
             name: str | None = None, rank: float | None = None, after=(), notices=(), most: dict | None = None,
             least: float = 0.0, **more) -> Operation | None:
        """Works out the figures and keeps the step. None if they do not exist for this material or machine. `most`: how much of what it
        leaves the next steps can take off, {one of LEAVES: mm}, and not under `least`; what is not there cannot be changed."""
        name, most, notices = name or kind, most or {}, list(notices)
        ident = self.ident(place, name)
        asked = dict(self.overrides.get(ident, {}))
        for n in [n for n in LEAVES if n in asked and n not in most]:
            del asked[n]
            notices.append(notice("leave_not_used", "warning",
                                  "Your change to «{en_}» in this step is not used: no step after it can take that off as it should.",
                                  "Tu cambio en «{es_}» de este paso no se usa: ningún paso de después puede quitar eso como toca.",
                                  en_=cutting.NAME[n][0], es_=cutting.NAME[n][1]))
        editable = {n: {"min": least, "max": v, "step": 0.001 if name == "bore-fit" else 0.05, "calculated": round(more[n], 5),
                        "danger_above": None, "danger_below": None} for n, v in most.items()}
        fixed = cutting.checked({n: v for n, v in asked.items() if n in editable}, editable)
        more.update(fixed)
        figures = cutting.parameters(kind, tool, self.material, self.machine, self.r.mode,
                                     {"down_mm": z_top - z_bottom, **(geometry or {})},
                                     {n: v for n, v in asked.items() if n not in editable})
        if figures is None:
            return None
        self.overrides.pop(ident, None)
        said = [*figures.pop("notices"), *notices]
        figures["editable"] = {**figures["editable"], **editable}
        if fixed:
            figures["limited_by"] = ["override"]
        coolant, codes, how = self.coolant(kind, tool)
        o = Operation(ident, 0, place.setup.id, kind, title, goal, why, tool.id, round(z_top, 4), round(z_bottom, 4), coolant=coolant,
                      coolant_codes=codes, coolant_why=how, **{**figures, **more})
        o.notices = [n for n in said if n.level != "info" or not self.already(n.code, tool.id)]
        o.rank, o.after = RANK[kind] if rank is None else rank, [a for a in after if a is not None]
        self.operations.append(o)
        return o

    def ident(self, place: Place, name: str) -> str:
        """The id that the next step of that name will have."""
        k = 1 + sum(o.setup == place.setup.id and o.id.rsplit("-", 1)[0] == f"{place.setup.id}-{name}" for o in self.operations)
        return f"{place.setup.id}-{name}-{k}"

    def leaves(self, place: Place, name: str, what: str, own: float, most: float) -> float:
        """What the next step of that name is going to leave: `own`, or what the person asks for (`step` refuses it if it cannot be)."""
        asked = self.overrides.get(self.ident(place, name), {}).get(what, own)
        good = isinstance(asked, (int, float)) and not isinstance(asked, bool) and 0 <= asked <= most
        return asked if good else own

    def takes(self, *tools) -> float:
        """The most that a finishing pass of those tools takes off a wall: the width of cut that is published, up to half a millimetre."""
        out = 0.5
        for tool in tools:
            row = cutting.pick(self.material, tool, self.machine.kind, "finish")[0]
            out = min(out, (row["ae_xd"][1] if row and row.get("use") == "finish" and row.get("ae_xd") else 0.1) * tool.d_mm)
        return round(max(self.leave, out), 3)

    def already(self, *what) -> bool:
        """Whether that has been said before. From now on, it has."""
        seen = what in self.told
        self.told.add(what)
        return seen

    # ------------------------------------------------------------------------------------------------ coolant
    def coolant(self, kind: str, tool: Tool) -> tuple:
        """(which, codes that switch it, why)."""
        table, have = self.data["coolant"], set(self.machine.coolant)
        case = {"floor_finish": "finish", "contour_finish": "finish", "surface_finish": "finish", "drill": "drilling", "spot": "drilling",
                "tap": "tapping",
                "ream": "tapping"}.get(kind)
        by = table["by_operation"]
        order = [*by.get(case, []), *(by.get("router", []) if self.machine.kind == "router" else []),
                 *(by.get("hss", []) if tool.material != "carbide" else []), *table["preferred"], *table["allowed"], *table["discouraged"]]
        why = Text(table["why"]["en"], table["why"]["es"])
        if "vacuum" not in table["preferred"] and case not in ("drilling", "tapping"):
            why = Text(*(t.split(". ")[0].rstrip(".") + "." for t in (why.en, why.es)))
        if "vacuum" in table["preferred"]:
            return "vacuum", [], why
        order = [c for c in order if c not in table["forbidden"] and not (c == "flood" and self.machine.kind == "router")]
        got = next((c for c in order if c in have or c == "dry"), "dry")
        spoken = dialects()[self.machine.controller]
        code = {"flood": "M8" if spoken["m8"] else None, "mist": "M7" if spoken["m7"] else None}.get(got)
        if got in ("mist", "flood", "air") and not code:
            why = Text(why.en + " Your control cannot switch it from the file: turn it on by hand before this step.",
                       why.es + " Tu control no lo puede encender desde el fichero: enciéndelo a mano antes de este paso.")
        elif got == "dry" and "dry" in table["discouraged"]:
            why = Text(why.en + " Your machine is written down with neither mist nor air: stop now and then, and clear the chips with a "
                                "brush.",
                       why.es + " Tu máquina está apuntada sin niebla ni aire: para de vez en cuando y quita la viruta con un pincel.")
        return got, [code] if code else [], why

    # ------------------------------------------------------------------------------------------------ holes
    def assign(self) -> dict:
        """{hole id: the place where it is made}. A stack is made whole in the same one, so that its holes come out in line."""
        out = {}
        for h in sorted((h for h in self.f.holes if h.id not in self.lost), key=lambda h: h.through):
            able = [p for p in self.places if p.sees(h)]
            mates = [out[o.id] for o in self.f.holes if o.stack and o.stack == h.stack and o.id in out]
            tip = 0.3 * h.d_mm if self.drill_for(h, h.depth_mm) else 0.0
            under = tip + 0.35 if h.bottom == "open" else 0.0                                             # what comes out below
            own = self.lone(h)

            def whole(p, h=h, under=under, own=own) -> bool:
                x, y, low = p.ends(h)[1]
                return low - (under if p.setup.grip_mm > 0 else 0) >= (holding.lowest(p.setup, x, y, h.d_mm / 2) if own else p.limit) - 0.01

            def worse(p, h=h) -> tuple:
                q = p.hole(h)
                tool = self.maker(h, p, q)
                spotted = tool is None or tool.kind != "drill" or self.spot_for(h, p, q) is not None
                shut = self.turning(h.thread) is not None and not p.opens(q)
                return not whole(p), tool is None and h.d_mm < WIDE * self.widest(), p not in mates, h.id not in p.mouths, not spotted, \
                    shut, round(p.above(q, HOLDER / 2)), self.places.index(p)
            out[h.id] = best = min(able, key=worse, default=None)
            if best is None and any(holding.along(h, up) for t in self.setups for up, _ in t.not_held):
                continue                                      # there is no holding the part from that side: `setups.notices` says so
            if best is None:
                self.notices.append(notice("hole_not_seen", "warning",
                                           "Hole {name} is slanted, or no setup looks along it: it is not made.",
                                           "El agujero {name} está inclinado, o ningún montaje mira a lo largo de él: no se hace.",
                                           at=tuple(h.position), name=h.id))
            elif not whole(best) and (self.maker(h, best, best.hole(h)) or not best.side and h.d_mm >= WIDE * self.widest()) \
                    and not self.from_both(h):
                self.notices.append(notice(
                    "hole_not_whole", "warning", "Hole {name} cannot be made whole from any setup: the jaws are in its way. {what}",
                    "El agujero {name} no se puede hacer entero desde ningún montaje: las mordazas estorban. {what}", at=tuple(h.position),
                    name=h.id, what=self.out_of_the_jaws(self.higher_block(lambda p, h=h, fits=whole: fits(p, h)))))
        return out

    def lone(self, h) -> bool:
        """Whether it is steps of its own that get to its bottom, which may go down between the jaws, and not those of a floor or a wall."""
        seat = h.fit or h.stack and any(o.fit and o.stack == h.stack and o.d_mm > h.d_mm for o in self.f.holes)
        return bool(h.thread) or h.d_mm < WIDE * self.widest() or h.bottom == "open" and bool(seat)

    def drill_for(self, h, depth: float, place: Place | None = None, q: dict | None = None) -> Tool | None:
        """The drill of its diameter that reaches, and that fits in that place. None if there is none, or nobody publishes figures to drill
        this material. To a flat bottom goes its point, and nothing of it lower: `over_bottom`."""
        flat = h.bottom == "flat"
        able = [t for t in self.tools if t.kind == "drill" and -0.05 <= h.d_mm - t.d_mm <= EXACT and
                (reach(t) >= depth > point(t) + 0.05 if flat else reach(t) >= depth + 0.3 * t.d_mm)]
        able = [t for t in able if cutting.parameters("drill", t, self.material, self.machine) is not None]
        able = [t for t in able if place is None or place.fits(t, q, q["z_bottom"] - (0.0 if flat else 0.3 * t.d_mm) -
                                                                      (place.through + 0.1) * (h.bottom == "open"))]
        return min(able, key=lambda t: (abs(h.d_mm - t.d_mm), t.material != "carbide", t.number), default=None)

    @staticmethod
    def over_bottom(h, q: dict, drill: Tool) -> dict:
        """The hole as its drill makes it: `z_bottom` is where the full diameter gets to, and the point goes under it. In a flat bottom that
        is higher, so that the point stops at what is drawn: lower, it might come out at the other side."""
        return {**q, "z_bottom": math.ceil(1e4 * (q["z_bottom"] + point(drill)) - 1e-6) / 1e4} if h.bottom == "flat" else q

    def tapped(self, h) -> bool:
        """Whether a thread is cut in it."""
        return bool(h.thread and _thread(h.thread) and self.data["tapping"]["cutting"])

    def helix_for(self, d: float, place: Place, q: dict) -> Tool | None:
        """The end mill that opens a hole going round."""
        long, below = q["z_top"] - q["z_bottom"], place.through if q["through"] and not place.raw else 0.0          # to come out clean
        able = [t for t in self.mills(long, d / TURNS) if t.shank_d_mm <= t.d_mm or t.flute_length_mm >= long + below]
        low = q["z_bottom"] - below
        return next((t for t in able if place.fits(t, q, low + self.short(place, t, d, q, below), (d - t.d_mm) / 2)), None)

    def short(self, place: Place, tool: Tool, d: float, q: dict, below: float) -> float:
        """How much higher the bottom of a blind hole is left so that what is wider than it stays off its mouth: `NEAR` at the most."""
        if q["through"] or not place.near:
            return 0.0
        round_ = (d - tool.d_mm) / 2
        wider = (tool.shank_d_mm, tool.flute_length_mm), (tool.holder_d_mm or HOLDER, tool.stickout_mm)
        need = [q["z_top"] + place.near - (q["z_bottom"] - below + up) for wide, up in wider if up and wide / 2 + round_ > d / 2 + 0.01]
        much = max([0.0, *need])
        return round(much, 4) if much <= place.near + 1e-6 else 0.0

    def stalls(self, kind: str, tool: Tool, **geometry) -> bool:
        """Whether the spindle cannot drive it, with the figures of its step."""
        figures = cutting.parameters(kind, tool, self.material, self.machine, self.r.mode, geometry)
        return figures is not None and any(n.code == "over_power" and n.level == "error" for n in figures["notices"])

    def maker(self, h, place: Place, q: dict) -> Tool | None:
        """What a hole is made with in that place: its drill; or, if there is none or the spindle cannot drive it, an end mill going
        round. A flat bottom without a thread, the other way about: the mill leaves it flat, and the drill does not."""
        depth = q["z_top"] - q["z_bottom"]
        drill = None if h.fit else self.drill_for(h, depth, place, q)
        if drill is None or h.bottom == "flat" and not self.tapped(h):
            mill = self.helix_for(h.d_mm, place, q)
            if mill or drill is None:
                return mill
        if self.stalls("drill", drill, depth_mm=depth):
            mill = self.helix_for(h.d_mm, place, q)
            if mill and not self.stalls("bore", mill, d_mm=h.d_mm, depth_mm=depth):
                self.weak.add(h.id)
                return mill
            if h.bottom == "flat":                      # it is left out, and said: a step that cannot be done stops the whole plan
                return None
        return drill

    def spot_for(self, h, place: Place, q: dict) -> tuple | None:
        """(spot drill, mm of bevel it leaves, how deep it goes) where a hole begins; with the bevel of its thread if there is room."""
        thread = _thread(h.thread) if h.thread and self.data["tapping"]["cutting"] and not place.raw else None
        bevel = round((thread["nominal_mm"] - h.d_mm) / 2 + 0.05, 3) if thread else 0.0
        for t in sorted((t for t in self.tools if t.kind == "spot"), key=lambda t: ((t.tip_angle_deg or 90) != 90, t.number)):
            slope = math.tan(math.radians((t.tip_angle_deg or 90) / 2))
            for wide in dict.fromkeys((bevel, 0.0)):
                tip = q["z_top"] - (h.d_mm / 2 + wide) / slope
                if wide and h.bottom == "flat" and tip < q["z_bottom"]:
                    continue
                if (wide <= 0 or h.d_mm + 2 * wide <= t.d_mm) and place.fits(t, q, tip):
                    return t, wide, tip
        return None

    def reamer_for(self, h, place: Place, q: dict) -> Tool | None:
        able = [t for t in self.tools if t.kind == "reamer" and abs(t.d_mm - h.d_mm) < 0.005 and reach(t) >= q["z_top"] - q["z_bottom"]]
        return next((t for t in able if place.fits(t, q, q["z_bottom"] - place.through * q["through"])
                     and cutting.parameters("ream", t, self.material, self.machine) is not None), None)

    # ------------------------------------------------------------------------------------------------ all of it
    def run(self) -> tuple:
        where = self.look()
        if self.idle(where):
            where = self.look()                                                          # the setups that stay have other numbers
        self.first_words()
        for place in self.places:
            if place.side:
                flat, done = self.pocketed(place)
                if done or any(where.get(i) is place for i in place.mouths):
                    self.bevels(place, place.top, done)
                    place.setup.pockets += [(place.mouths[h.id][0], place.ends(h)[0][2],                  # cut, or said: `setups.notices`
                                             shapely.Point(place.ends(h)[0][:2]).buffer(place.mouths[h.id][1] / 2))
                                            for h in self.f.holes if place.mouths.get(h.id, (0, 0, False))[2] and place.view.chamfers]
                self.holes(place, [h for h in self.f.holes if where.get(h.id) is place], flat, done)
            else:
                self.milled(place, where)
        ordered = []
        for place in self.places:
            ordered += self.in_order([o for o in self.operations if o.setup == place.setup.id], ordered)
        self.operations = ordered
        self.changes()
        holding.comes_out(self.setups, self.operations)
        self.left_out()
        self.not_from_the_side()
        self.long_job()
        for ident in self.overrides:
            self.notices.append(notice("change_not_used", "warning",
                                       "Your change to «{name}» is not used: that step is no longer in the plan.",
                                       "Tu cambio en «{name}» no se usa: ese paso ya no está en el plan.", name=ident))
        used = {o.tool for o in self.operations}
        return self.operations, [t for t in [*self.tools, *self.hand] if t.id in used], self.notices

    def look(self) -> dict:
        """How far down each setup goes and what is around its holes; and where each hole is made: `assign`."""
        self.notices, mains = [], [p.setup.up for p in self.places if not p.side]
        for place in self.places:
            place.mouths = place.funnels()
            if place.side:
                place.pockets = place.closed(mains)
                place.setup.pockets = [(p.top, p.low, p.mouth) for p in place.pockets]                         # for `setups.notices`
            else:
                self.how_deep(place)
            place.around = holding.around(place.setup, place.low if place.outline else None)
        return self.assign()

    def idle(self, where: dict) -> bool:
        """Takes out of the list of setups those of a side in which nothing can be done, notes what is lost with them, and numbers the
        others again. Whether there was any."""
        kept = []
        for p in self.places:
            holes = [h for h in self.f.holes if where.get(h.id) is p]
            if not p.side or any(self.maker(h, p, p.hole(h)) for h in holes) or self.for_pockets(p):
                kept.append(p)
                continue
            self.missing += [(p, h, p.hole(h)) for h in holes]
            self.lost |= {h.id for h in holes}
            self.unmade += [p] if p.pockets else []
        if len(kept) == len(self.places):
            return False
        gone = tuple(p.setup for p in self.places if p not in kept)
        self.places = kept
        self.setups[:] = [p.setup for p in kept]
        self.setups[0].gone = gone                           # their holes and pockets have their own notice: `setups.notices` says the rest
        holding.number(self.f, self.setups, self.machine)
        return True

    def first_words(self) -> None:
        """What is said before anything else."""
        later, self.notices = self.notices, []
        have = self.machine.coolant
        weak = [p.setup.n for p in self.places if not p.sheet and p.setup.grip_mm < holding.GOOD_GRIP]
        if weak:
            deepest = max((reach(t) for t in self.tools if t.kind in MILLS), default=0.0)
            sheet = min(np.subtract(self.f.box_max, self.f.box_min)) + 2 < deepest and not self.places[0].sheet
            self.notices.append(notice(
                "hard_to_hold", "warning",
                "This part does not seem drawn to be milled: in setup {n} there is hardly anything to hold it by. Better print it{a}. Or "
                "change the design: leave it two flat parallel sides, {g} mm high at least, under what is cut there.",
                "Esta pieza no parece pensada para fresarse: en el montaje {n} casi no queda por dónde sujetarla. Mejor imprimirla{b}. O "
                "cambia el diseño: déjale dos caras planas y paralelas, de {g} mm de alto como poco, por debajo de lo que se corta ahí.",
                n=weak[0], g=holding.GRIP[0] + holding.OVER_JAW, a=", or cut it from a sheet, with tabs" if sheet else "",
                b=", o sacarla de una plancha, con puentes" if sheet else ""))
        if self.data["coolant"]["preferred"] == ["vacuum"] and "vacuum" not in have:
            self.notices.append(notice(
                "needs_extraction", "warning",
                "Do not cut {name} without dust extraction at the tool, and wear a mask: your machine is written down without one.",
                "No cortes {nombre} sin aspiración en la herramienta, y ponte mascarilla: tu máquina está apuntada sin ella.",
                name=self.data["name"]["en"], nombre=self.data["name"]["es"]))
        if self.data["tapping"]["cutting"] is None and any(h.thread for h in self.f.holes):
            self.notices.append(notice("no_thread_here", "warning",
                                       "No source we read recommends a thread cut in {name}: the holes are left at the size of the tap "
                                       "drill. Use inserts, or a screw with a nut.",
                                       "Ninguna fuente leída recomienda roscar {nombre}: los agujeros se dejan a la medida de la broca de "
                                       "roscar. Usa insertos, o un tornillo con tuerca.", name=self.data["name"]["en"],
                                       nombre=self.data["name"]["es"]))
        self.thin_wall()
        self.notices += later

    def thin_wall(self) -> None:
        advised = cutting.data()["rules"]["min_wall_mm"].get(WALLS.get(self.material, "metal"))
        thin, thickness = self.f.min_wall_mm, min(np.subtract(self.f.box_max, self.f.box_min))
        if not advised or thin is None or thin > advised - 0.01 or (self.places[0].sheet and thin > thickness - 0.01):      # on its board
            return
        self.notices.append(notice(
            "thin_wall", "warning",
            "The part has a wall only {w} mm thick: while it is cut it bends and shakes, and it may come out thinner than drawn, or break. "
            "In this material at least {m} mm are advised: make it thicker in the design.",
            "La pieza tiene una pared de solo {w} mm: al cortarla se dobla y vibra, y puede salir más fina de lo dibujado, o romperse. En "
            "este material se aconsejan {m} mm como poco: hazla más gruesa en el diseño.", w=round(thin, 2), m=advised))

    def long_job(self) -> None:
        """How long it takes just to turn into chips what the block has over, at the best rate of the roughing: at least that."""
        fast = max((o for o in self.operations if o.kind in ("face", "rough")), default=None,
                   key=lambda o: o.ap_mm * o.ae_mm * o.feed_mm_min)
        if fast is None or self.places[0].sheet:
            return
        over, rate = math.prod(self.setups[0].stock_mm) - self.f.volume_mm3, fast.ap_mm * fast.ae_mm * fast.feed_mm_min
        if over > 60 * LONG * rate > 0:
            tool = next(t for t in self.tools if t.id == fast.tool)
            self.notices.append(notice(
                "long_job", "warning",
                "This takes very long: there are {v} cm³ to turn into chips, and the {d} mm tool takes at most {q} cm³ a minute here. Just "
                "that is over {h} hours. Start from a block nearer to the size of the part.",
                "Esto tarda muchísimo: hay que convertir en viruta {v} cm³, y aquí la herramienta de {d} mm quita como mucho {q} cm³ por "
                "minuto. Solo eso son más de {h} horas. Parte de un bloque más parecido a la pieza.", v=round(over / 1000),
                d=tool.d_mm, q=round(rate / 1000, 2), h=math.floor(over / rate / 60)))

    # ------------------------------------------------------------------------------------------------ what a mill does
    def how_deep(self, place: Place) -> None:
        """How far down the outline goes in this setup, which floors are made and how far the roughing goes. A floor no tool gets down to,
        or lower than the jaws, is left, and said."""
        mills, high = [t for t in self.tools if t.kind in MILLS], place.hi[2] - place.lo[2]
        edge, most = (max((how(t) for t in mills), default=0.0) for how in (reach, deep))
        seen = [h for h in self.f.holes if place.sees(h)]
        place.last_sheet = place.sheet and not any(p.sheet for p in self.places[self.places.index(place) + 1:])
        place.over = 0.0 if place.sheet else place.top                                                   # the height of what is around
        floors = self.floors(place, seen, WIDE * self.widest(), True)
        gone, shut = [z for z in floors if place.over - z > most + 1e-6], [z for z in floors if z < place.limit - 0.01]
        place.floors = [z for z in floors if z not in gone and z not in shut]
        below, turned = place.bottom - holding.UNDER, place.turned
        if not place.sheet and turned is None:
            place.outline, low = True, max(below, place.limit + OFF_JAWS)
            if edge < place.top - low <= 2 * edge - 1:                                                                 # from both sides
                low = place.top - math.floor(edge)
            place.made = place.top - low                                                                  # of its height
        elif not place.sheet and turned.made < high - 0.01:
            place.outline, low = True, max(place.bottom + turned.made - 0.3, place.limit + OFF_JAWS)
            low = min([low, *place.floors])
        else:
            low = min([place.top, *place.floors])
            if place.last_sheet and self.opens(place, seen):
                low = -min([self.through(place, t, -place.bottom) for t in mills if reach(t) >= THROUGH - place.bottom - 1e-6],
                           default=place.through - place.bottom)
        place.low, place.under = low, min([low, *place.floors])
        if gone:                                                                                  # as far as they get, over the jaws
            place.under = min(place.under, max(place.over - math.floor(2 * most) / 2, place.limit + 0.05 if shut else -math.inf))
        if gone or shut:
            place.covered = place.under
        if gone:
            self.notices.append(notice(
                "floor_too_deep", "warning",
                "In setup {n} there is a floor {l} mm down, and your tools only get {m} mm down: it is left unfinished, at {z}. It takes "
                "an end mill that can stick out {o} mm.",
                "En el montaje {n} hay un suelo a {l} mm de hondo, y tus herramientas solo bajan {m} mm: se queda sin acabar, en {z}. Hace "
                "falta una fresa que pueda salir {o} mm.", n=place.setup.n, l=round(place.over - min(gone), 2),
                m=math.floor(2 * most) / 2, z=_z(place.covered), o=math.ceil(place.over - min(gone) + 1)))
        if shut:
            v = min(shut) - float(place.m[2, 3])
            self.notices.append(notice(
                "floor_in_the_jaws", "warning",
                "In setup {n} the jaws hold the block higher than a floor that is {l} mm down: it is left {m} mm short, at {z}. {what}",
                "En el montaje {n} las mordazas cogen el bloque más arriba que un suelo que está a {l} mm de hondo: se queda {m} mm corto, "
                "en {z}. {what}", n=place.setup.n, l=round(place.over - min(shut), 2), m=round(place.covered - min(shut), 2),
                z=_z(place.covered), what=self.out_of_the_jaws(self.higher_block(lambda p: p.z(v) >= p.limit - 0.01) if place.setup.raw else
                                                               None)))

    def from_both(self, h) -> bool:
        """Whether the roughing opens it like one more wall, half from each face, so that it does come out whole."""
        mains = [p for p in self.places if not p.side and p.sees(h)]
        rough = [next(iter(self.mills(p.over - p.under, rough=True)), None) for p in mains]
        return h.through and not h.stack and len(mains) == 2 and all(t and not self.own(h, p, t) for p, t in zip(mains, rough)) and \
            sum(p.top - p.low for p in mains) >= mains[0].top - mains[0].bottom - 1e-6

    def higher_block(self, clear) -> float | None:
        """How high the block of the person would have to be for `clear(place)` in the first setup, tried out with those that it would give;
        None if none is the way out."""
        stock, main = self.r.stock, next(p for p in self.places if not p.side)
        if stock.auto or main.sheet:
            return None
        k, up, size = holding._k(main.setup.up), main.setup.up, [float(v) for v in stock.size_mm]
        for more in range(1, 81):
            high = math.ceil(2 * size[k]) / 2 + more / 2
            try:
                higher = replace(stock, size_mm=tuple(high if i == k else v for i, v in enumerate(size)))
                first = holding._both(self.f, higher, self.machine, self.r.holding, up, holding._minus(up), None,
                                      holding._limits(self.material), mills=holding.Mills.of(self.tools))[0]
            except Fallo:                                                                                    # out of the machine
                return None
            if clear(Place(self.f, first, [])):
                return high
        return None

    @staticmethod
    def out_of_the_jaws(high: float | None) -> Text:
        """What to do about jaws that are in the way."""
        if high:
            return text("Start from a block {h} mm high or more, or let the plan choose it: then they hold it under the part.",
                        "Parte de un bloque de {h} mm de alto o más, o deja que lo elija el plan: así lo cogen por debajo de la pieza.",
                        h=high)
        return text("Cut the part from a sheet, with tabs: there are no jaws there.",
                    "Saca la pieza de una plancha, con puentes: ahí no hay mordazas.")

    def milled(self, place: Place, where: dict) -> None:
        """A setup that takes material off: outline, floors, walls and its holes."""
        f, view, setup, high = self.f, place.view, place.setup, place.hi[2] - place.lo[2]
        seen = [h for h in f.holes if place.sees(h)]
        mine = [h for h in seen if where.get(h.id) is place]
        outline, low, under, floors, over = place.outline, place.low, place.under, place.floors, place.over
        if self.curved(place):                                                 # how far down they go is not known: as far as can be
            under = min(under, max(place.bottom, place.limit, over - max((reach(t) for t in self.tools if t.kind in MILLS), default=0.0)))
        foot = max(low, over - max((reach(t) for t in self.tools if t.kind in MILLS), default=0.0)) if under <= low else low
        if place.last_sheet or (outline and low < foot - 1e-6):
            foot = low
        depth = over - foot                                                                              # that the walls are finished to

        # tools: the widest that reaches to rough, and to finish one that also gets into the corners
        gap = view.min_gap_mm if view.min_gap_mm else math.inf
        corner = view.min_corner_radius_mm or None
        work = outline or low < place.top - 0.01
        rough = next(iter(self.mills(over - under, rough=True)), None)
        if rough is None:
            raise self.none(depth, math.inf)
        limit = min(gap - 0.05, 2 * (corner + CORNER) if corner else math.inf)
        fine = next(iter(self.mills(depth, limit)), None) if work else rough
        small = fine                                                                      # for the corners of what does not go so deep
        if fine is None:
            fine = min(self.mills(depth), key=lambda t: t.d_mm, default=None)
            if fine is None:
                raise self.none(depth, math.inf)
            small = next(iter(self.mills(over - min(floors), limit, rough=True)), fine) if floors else fine
            wanted = limit, depth
            if small is fine and place.sheet and setup.solid is not None:      # the outline is for what cuts the part out: `around`
                wanted = place.tight_inside(fine.d_mm)
            if small is fine and wanted:
                self.notices.append(notice(
                    "corner_too_tight", "warning",
                    "In setup {n} there is a corner or a slot that no tool that reaches gets into: it asks for an end mill of {d} mm or "
                    "less with {l} mm of cutting length. With that of {t} mm it will come out rounder, or closed.",
                    "En el montaje {n} hay una esquina o una ranura donde no entra ninguna herramienta que llegue: pide una fresa de {d} "
                    "mm o menos con {l} mm de corte útil. Con la de {t} mm saldrá más redonda, o sin abrir.", n=setup.n,
                    d=math.floor(wanted[0] * 10) / 10, l=math.ceil(wanted[1] * 2) / 2, t=fine.d_mm))
            elif small is not fine:
                self.notices.append(notice(
                    "corner_not_to_the_end", "info",
                    "In setup {n} the {d} mm tool that gets into the corners reaches down to {z}. If one of them goes deeper, there it "
                    "will come out with radius {r} mm.",
                    "En el montaje {n} la herramienta de {d} mm que entra en las esquinas llega hasta {z}. Si alguna baja más, ahí saldrá "
                    "con radio {r} mm.", n=setup.n, d=small.d_mm, z=_z(min(floors)), r=fine.d_mm / 2))
        elif work and corner and corner < fine.d_mm / 2 - 0.005:
            self.notices.append(notice(
                "corner_rounder", "info", "In setup {n} a corner of radius {r} mm comes out with radius {t} mm, that of the tool.",
                "En el montaje {n} una esquina de radio {r} mm sale con radio {t} mm, el de la herramienta.", n=setup.n, r=round(corner, 2),
                t=fine.d_mm / 2))
        elif work and view.min_corner_radius_mm == 0:
            self.notices.append(notice(
                "corner_rounder", "info",
                "In setup {n} there are sharp inner corners, and a tool is round: they come out with radius {t} mm. If something has to go "
                "into them, round them in the design, or finish them with a file.",
                "En el montaje {n} hay esquinas interiores vivas, y una herramienta es redonda: salen con radio {t} mm. Si ahí tiene que "
                "entrar algo, redondéalas en el diseño o acábalas a lima.", n=setup.n, t=fine.d_mm / 2))

        own = [h for h in seen if self.own(h, place, rough)]
        behind = [h for h in seen if h not in own and h.stack and any(o.stack == h.stack and o.d_mm > h.d_mm for o in own)]
        walls = outline or self.walls(place, seen, [*own, *behind], low < place.bottom)
        flat_top = place.top < -0.05 and any(abs(place.z(v["z"]) - place.top) < 0.02 and v["area_mm2"] > 1.0 for v in view.floors)
        done, name, finish = [], "rough" if outline else "rough-in", self.leave if self.final else 0.0
        wide = not floors or over - min(floors) > deep(small) + 1e-6                             # only the top: no corner to get into
        # what a step leaves is what the one that finishes it can take, and that one is worked out for what it is really left
        side, floor = ({"leave_side_mm": self.takes(fine, small)} if walls else {}), {"leave_floor_mm": FLOOR} if self.final else {}
        leave = self.leaves(place, name, "leave_side_mm", self.leave, side.get("leave_side_mm", 0.0))
        flats = floors or (place.sheet and flat_top)                                              # those that this roughing leaves
        under_it = self.leaves(place, name, "leave_floor_mm", finish, FLOOR) if flats and self.final else finish
        over_it = under_it if place.sheet else 0.0
        if not place.sheet and place.top < -0.05:
            facing = max((t for t in self.tools if t.kind == "face_mill"), key=lambda t: t.d_mm, default=rough)
            done.append(self.step(
                place, "face", facing, text("Face the top", "Planear la cara de arriba"),
                text("Takes {h} mm off the whole top, down to {z}. From here on, this face is the reference.",
                     "Quita {h} mm de toda la cara de arriba, hasta {z}. Desde aquí, esta cara es la referencia.", h=-place.top,
                     z=_z(place.top)),
                text("First, because everything else is measured from this face, and a raw one is neither flat nor at its height.",
                     "Lo primero, porque todo lo demás se mide desde esta cara, y en bruto ni es plana ni está a su altura."),
                0.0, place.top, entry="outside", leave_floor_mm=finish, most=floor if flat_top else None))
            over_it = done[-1].leave_floor_mm if done[-1] else finish
        if work or under < place.top - 0.01 or (place.sheet and place.top < -0.05):
            top = 0.0 if place.sheet else place.top
            place.down = under
            place.opened = {h.id for h in [*(h for h in own if h.fit and h.d_mm >= WIDE * rough.d_mm), *behind]
                            if h not in mine or self.wholly(place, h) or not self.helix_for(h.d_mm, place, place.hole(h))}
            skip = [place.kept(h) for h in own if h.id not in place.opened]
            more = [self.chips(over - under, rough)] if over - under > 3 * rough.d_mm else []
            more.append(notice("listen", "info",
                               "If it sings or shakes, lower the speed 10 % at a time or the depth of cut; if it goes on, stop.",
                               "Si canta o tiembla, baja el giro de 10 en 10 % o la profundidad de pasada; si sigue, para."))
            if self.material == "pom":
                more.append(notice("plastic_melts", "warning",
                                   "If the chips come out stuck together or stringy, it is melting: raise the feed or lower the speed, and "
                                   "never let the tool turn without moving.",
                                   "Si la viruta sale pegada o en hilos, se está fundiendo: sube el avance o baja el giro, y no dejes la "
                                   "herramienta girando quieta."))
            both = {"leave_side_mm": leave, "leave_floor_mm": under_it}
            can = {**side, **(floor if flats else {})}
            rest = _leaves(leave, under_it if self.final and flats else None)
            goal = text("Takes off what is over the part and around it, down to {z}, and leaves {rest}.",
                        "Quita lo que hay por encima de la pieza y alrededor, hasta {z}, y deja {rest}.", z=_z(under), rest=rest) \
                if outline else \
                text("Opens what goes down from this face, to {z}, and leaves {rest}.",
                     "Abre lo que baja desde esta cara, hasta {z}, y deja {rest}.", z=_z(under), rest=rest)
            done.append(self.step(
                place, "rough", rough, text("Rough with the {d} mm tool", "Desbastar con la herramienta de {d} mm", d=rough.d_mm), goal,
                text("With the widest tool that reaches: it bends least and takes material off soonest. The good surface is left for "
                     "later.",
                     "Con la herramienta más gruesa que llega: es la que menos se dobla y antes acaba. La superficie buena se deja para "
                     "luego."),
                top, under, entry="helix", name=name, after=done[-1:], holes=skip, notices=more, most=can,
                **{"leave_side_mm": self.leave, "leave_floor_mm": finish}))
            if small.d_mm < rough.d_mm - 0.01:
                done.append(self.step(
                    place, "rough", small, text("Rough the corners with the {d} mm tool",
                                                "Desbastar los rincones con la herramienta de {d} mm", d=small.d_mm),
                    text("Takes off what the {d} mm tool could not reach: narrow places and corners.",
                         "Quita lo que la de {d} mm no pudo alcanzar: sitios estrechos y rincones.", d=rough.d_mm),
                    text("Before finishing, so that the thin tool never finds a corner full of material.",
                         "Antes de acabar, para que la herramienta fina no se encuentre nunca un rincón lleno de material."),
                    top, foot if small is fine else min(floors), entry="helix", name=name if small is fine else "rough-in", rank=2,
                    after=done[-1:], holes=skip, most=can, **both))
                if done[-1]:                                    # it only goes where the wide one did not
                    leave, under_it = max(leave, done[-1].leave_side_mm), max(under_it, done[-1].leave_floor_mm)
                    over_it = under_it if place.sheet else over_it
        base = done[-1:]
        if self.final and done:
            levels = [place.top, *floors] if flat_top else floors
            if levels:
                stays = max(over_it if flat_top else 0.0, under_it if floors else 0.0)
                done.append(self.step(
                    place, "floor_finish", rough if wide else small, text("Finish the flat faces", "Acabar las caras planas"),
                    text("Leaves at size the flat faces at {z}.", "Deja a medida las caras planas a {z}.",
                         z=", ".join(_z(v) for v in levels)),
                    text("After roughing, with the little that was left: the tool hardly bends. Before the walls, so that their foot comes "
                         "out clean.",
                         "Después del desbaste, con lo poco que se dejó: la herramienta apenas se dobla. Antes que las paredes, para que "
                         "su pie salga limpio."),
                    max(levels) + stays, min(levels), {"ap_mm": max(stays, TOUCHED)}, levels=[round(v, 4) for v in levels], entry="helix",
                    after=done[:1] if wide else base, leave_side_mm=leave, quality=self.heights(place, levels, high)))
        flat = done[:]
        place.left = leave
        if walls:
            skip = [place.kept(h) for h in own]
            for tool, bottom in ((fine, foot), (small, min(floors, default=low)))[:1 + (small is not fine)]:
                bottom = max(min(bottom, under), place.top - reach(tool)) if under < bottom and tool is fine else \
                    max(bottom, over - reach(tool))
                short = bottom - under if tool is fine and small is fine and not self.curved(place) else 0.0
                done.append(self.step(
                    place, "contour_finish", tool,
                    text("Finish the walls", "Acabar las paredes") if tool is fine else text("Finish the corners", "Acabar las esquinas"),
                    *_walls(leave, bottom),
                    0.0 if place.sheet else place.top, bottom, {"ae_mm": max(leave, TOUCHED)},
                    name="contour_finish" if outline and tool is fine else "contour_finish-in", entry="outside", after=done[:], holes=skip,
                    notices=[notice(
                        "wall_foot", "info",
                        "The edges of this tool are {h} mm short of the foot of the deepest walls: there they keep {s} mm more. If it is "
                        "in the way, take it off with a file.",
                        "Al filo de esta herramienta le faltan {h} mm para llegar al pie de las paredes más hondas: ahí les quedan {s} mm "
                        "de más. Si estorban, quítalos con una lima.", h=round(short, 2), s=leave)] if short > 0.05 else [],
                    quality=self.outline(place) if outline and tool is fine else []))
        self.slopes(place, over, under, done)
        around = self.around(place, corner, done) if place.last_sheet else None
        self.holes(place, [h for h in mine if h in own], flat, done, [h for h in behind if h in mine])
        if place.sheet and place.setup.pins and not place.last_sheet:
            self.pins(place, done[:])
        if place.last_sheet:
            self.cut_out(place, *around, [o for o in self.operations if o.setup == setup.id])

    # ------------------------------------------------------------------------------------------------ what is milled from a side
    def for_pockets(self, place: Place, tools: list | None = None) -> tuple | None:
        """(the tool that opens what goes down from a side, the one that finishes it, down to where, the floors); None if there is nothing
        of that, or nothing to do it with, or it cannot be done with the part held like this."""
        if not place.pockets or place.raw:
            return None
        regions, low = [p.region for p in place.pockets], min(p.low for p in place.pockets)
        flat = [place.z(v["z"]) for v in place.view.floors]
        floors = [p.low for p in place.pockets if any(abs(p.low - z) < 0.005 for z in flat) and
                  p.foot.difference(unary_union([x.region for x in place.pockets if abs(x.top - p.low) < 1e-6])).area > 1.0]
        if any(p.through for p in place.pockets if p.low == low):                                                  # no skin is left
            low -= THROUGH
        if low < place.limit - 0.01:
            return None
        depth = place.top - low

        def reaches(rough: bool) -> list:
            return [t for t in self.mills(depth, rough=rough) if t.shank_d_mm <= t.d_mm or t.flute_length_mm >= depth + NEAR]
        able = [(t, max(left_in(q, t.d_mm) for q in regions)) for t in reaches(False)]
        fine = next((t for t, left in able if not left), None) or next((t for t, left in able if left <= SHARP * t.d_mm + 0.02), None)
        if fine is None:
            return None
        wide = next(t for t in [*reaches(True), fine] if t is fine or all(
            not p.buffer(-t.d_mm / 2 - 0.2).is_empty for q in regions for p in shapely.get_parts(q)))
        return wide if wide.d_mm > fine.d_mm else fine, fine, low, floors

    def pocketed(self, place: Place) -> tuple:
        """The steps that open and finish what goes down from a side: (those that leave its floors flat, all of them)."""
        found = self.for_pockets(place)
        if found is None:
            self.unmade += [place] if place.pockets else []
            return [], []
        place.setup.milled = True
        wide, fine, low, floors = found
        skip, done, final = [place.kept(h) for h in self.f.holes if place.sees(h)], [], self.final and floors
        # beside a floor that is not flat the roughing leaves steps, too much for a finishing pass: there it takes the walls to size itself
        uneven = any(p.uneven for p in place.pockets)
        side, floor = {} if uneven else {"leave_side_mm": self.takes(fine)}, {"leave_floor_mm": FLOOR} if final else {}
        own, finish = 0.0 if uneven else self.leave, self.leave if final else 0.0
        leave = own if uneven else self.leaves(place, "rough-in", "leave_side_mm", own, side["leave_side_mm"])
        under = self.leaves(place, "rough-in", "leave_floor_mm", finish, FLOOR) if final else 0.0
        for tool in dict.fromkeys((wide.id, fine.id)):
            tool = next(t for t in self.tools if t.id == tool)
            again, depth = bool(done), place.top - low
            done.append(self.step(
                place, "rough", tool, text("Rough the corners with the {d} mm tool", "Desbastar los rincones con la herramienta de {d} mm",
                                           d=tool.d_mm) if again else
                text("Open the pockets of this side with the {d} mm tool", "Vaciar este costado con la herramienta de {d} mm", d=tool.d_mm),
                text("Opens what goes down from this side, to {z}, and leaves {rest}.",
                     "Abre lo que baja desde este costado, hasta {z}, y deja {rest}.", z=_z(low),
                     rest=_leaves(leave, under if final else None)),
                text("From this side, because from the others there is part in the way and no tool gets in.",
                     "Desde este costado, porque desde los demás hay pieza en medio y no entra ninguna herramienta."),
                place.top, low, entry="helix", name="rough-in", after=done[-1:], holes=skip,
                notices=[self.chips(depth, tool)] if depth > 3 * tool.d_mm else [], most={**side, **floor},
                leave_side_mm=leave if again else own, leave_floor_mm=under if again else finish))
            if done[-1]:
                leave, under = max(leave, done[-1].leave_side_mm) if again else done[-1].leave_side_mm, done[-1].leave_floor_mm
        if final:
            done.append(self.step(
                place, "floor_finish", fine, text("Finish the flat faces", "Acabar las caras planas"),
                text("Leaves at size the flat faces at {z}.", "Deja a medida las caras planas a {z}.", z=", ".join(_z(v) for v in floors)),
                text("After roughing, with the little that was left: the tool hardly bends.",
                     "Después del desbaste, con lo poco que se dejó: la herramienta apenas se dobla."),
                max(floors) + under, min(floors), {"ap_mm": max(under, TOUCHED)}, levels=[round(v, 4) for v in floors], entry="helix",
                after=done[-1:], leave_side_mm=leave, quality=self.heights(place, floors, place.hi[2] - place.lo[2])))
        flat = done[:]
        if not uneven:
            done.append(self.step(
                place, "contour_finish", fine, text("Finish the walls", "Acabar las paredes"),
                *_walls(leave, low),
                place.top, low, {"ae_mm": max(leave, TOUCHED)}, name="contour_finish-in", entry="outside", after=done[:], holes=skip))
        else:
            self.curves(place, place.top, low, done)
            ball = next((t for t in self.tools if done[-1] and done[-1].kind == "surface_finish" and t.id == done[-1].tool), None)
            self.notices.append(notice(
                "side_floor_not_flat", "warning",
                "In setup {n}, what goes down from the {a} side has a floor that is not flat. Its walls stay as the roughing leaves them, "
                "without a finishing pass, and that floor {what}. If something has to fit there, measure it and finish it with a file.",
                "En el montaje {n}, lo que baja desde la cara {a} tiene un fondo que no es plano. Sus paredes se quedan como las deja el "
                "desbaste, sin pasada de acabado, y ese fondo {what}. Si ahí tiene que encajar algo, mídelo y repásalo a lima.",
                n=place.setup.n, a=holding._axis(place.setup.up),
                what=text("is only finished where the ball nose of radius {r} mm gets in",
                          "solo queda acabado donde entra la fresa de bola de radio {r} mm", r=ball.d_mm / 2) if ball else
                text("stays in steps", "se queda en escalones")))
        if any(left_in(p.region, fine.d_mm) for p in place.pockets) and place.view.min_corner_radius_mm is not None:
            self.notices.append(notice(
                "corner_rounder", "info", "In setup {n} an inner corner comes out with radius {t} mm, that of the tool.",
                "En el montaje {n} una esquina interior sale con radio {t} mm, el de la herramienta.", n=place.setup.n, t=fine.d_mm / 2))
        return flat, [o for o in done if o]

    def not_from_the_side(self) -> None:
        """What goes down from a side and is not made: why, and what it would take."""
        for place in self.unmade:
            pockets = self.still(place)
            if not pockets:
                continue
            low, name = min(p.low for p in pockets), holding._axis(place.setup.up)
            depth, sides = place.top - low, {"a": name, "l": round(place.top - low, 2)}
            if place.raw or low < place.limit - 0.01:
                self.notices.append(notice(
                    "side_not_milled", "warning",
                    "Not made: what goes {l} mm down from the {a} side. The part, once cut, leaves too little to hold it by while that is "
                    "milled. Leave it two flat sides under it in the design, or make it in another part.",
                    "Sin hacer: lo que baja {l} mm desde la cara {a}. La pieza ya cortada deja muy poco por donde sujetarla mientras se "
                    "fresa eso. Déjale en el diseño dos caras planas por debajo, o hazlo en otra pieza.", **sides))
                continue
            lo, hi = 0.0, 50.0
            for _ in range(12):
                d = (lo + hi) / 2
                fits = max(left_in(p.region, d) for p in pockets) <= SHARP * d + 0.02
                lo, hi = (d, hi) if fits else (lo, d)
            self.notices.append(notice(
                "side_not_milled", "warning",
                "Not made: what goes {l} mm down from the {a} side. No tool in your magazine does it: it takes a flat end mill of {d} mm "
                "or less with {c} mm of cutting length.",
                "Sin hacer: lo que baja {l} mm desde la cara {a}. Ninguna herramienta de tu almacén puede: hace falta una fresa plana de "
                "{d} mm o menos con {c} mm de corte útil.", d=math.floor(lo * 10) / 10, c=math.ceil(2 * (depth + NEAR)) / 2, **sides))

    def still(self, place: Place) -> list:
        """Of the pockets of a side that are not made from it, those that the steps of the other setups do not open either: through a hole
        a side sees into what is opened from another one."""
        there = []
        for p in self.places:
            steps = [o for o in self.operations if o.setup == p.setup.id]
            open_ = [_prism(x.region.buffer(CORNER), x.low, x.top) for x in p.pockets] if any(o.kind == "rough" for o in steps) else []
            open_ += [_cylinder(q["x"], q["y"], *(2 * [q["d_mm"] / 2 + CORNER]), q["z_bottom"], q["z_top"])
                      for o in steps if o.kind in ("drill", "bore") for q in o.holes]
            there += [x.transform((place.m @ np.linalg.inv(p.m))[:3]) for x in open_]

        def left(pocket: Pocket) -> bool:
            whole = _prism(pocket.region, pocket.low, pocket.top)
            much = whole.volume()
            for x in there:
                whole -= x
            return whole.volume() > 0.02 * much
        return [p for p in place.pockets if left(p)]

    def widest(self) -> float:
        return max((t.d_mm for t in self.tools if t.kind in MILLS), default=0.0)

    def floors(self, place: Place, seen: list, narrow: float, all_: bool = False) -> list:
        """Heights of the flat floors under the top, but for the bottoms of the holes narrower than that. `all_`: those the jaws are in the
        way of too."""
        out = []
        for v in place.view.floors:
            z, area = place.z(v["z"]), v["area_mm2"]
            for h in seen:
                _, b = place.ends(h)
                if h.bottom == "flat" and abs(b[2] - z) < 0.02 and h.d_mm < narrow:
                    inner = max((o.d_mm for o in self.f.holes if o.stack and o.stack == h.stack and o.d_mm < h.d_mm), default=0.0)
                    area -= math.pi / 4 * (h.d_mm ** 2 - inner ** 2)
            if (all_ or z >= place.limit - 0.01) and z < place.top - 0.01 and area > 1.0:
                out.append(z)
        return out

    def opens(self, place: Place, seen: list) -> bool:
        """Whether something goes right through the part that is not a hole with its own steps."""
        return bool(place.view.min_gap_mm or place.view.min_corner_radius_mm) or any(
            h.bottom == "open" and h.d_mm >= WIDE * self.widest() and not (h.fit or h.thread) for h in seen)

    def walls(self, place: Place, seen: list, others: list, right_through: bool) -> bool:
        """Whether this setup cuts any besides the outline and those of `others`, the holes with their own steps."""
        slot = right_through and (place.view.min_gap_mm or place.view.min_corner_radius_mm)
        return bool(slot or self.floors(place, seen, math.inf)) or any(
            h not in others and h.d_mm >= WIDE * self.widest() and (right_through or h.bottom != "open") for h in seen)

    @staticmethod
    def wholly(place: Place, h) -> bool:
        """Whether the roughing of this setup, with that of the one before, leaves nothing of the hole to open: over the jaws it stops, and
        the last pass, that takes tenths of a millimetre, would go on into solid metal."""
        low, before = place.ends(h)[1][2], place.turned
        if before is not None and h.id in before.opened:
            low = max(low, place.bottom + before.top - before.down)
        return place.down <= low + 0.01

    def own(self, h, place: Place, rough: Tool) -> bool:
        """Whether a hole has its own steps, or is one more wall."""
        a, b = place.ends(h)
        return bool(h.fit or h.thread) or h.d_mm < WIDE * rough.d_mm or a[2] - b[2] > reach(rough)

    def chips(self, depth: float, tool: Tool):
        return notice("deep_pocket", "warning",
                      "It goes {l} mm down, {x} times the tool: chips pile up at the bottom and are cut again. Pause now and then, with "
                      "the tool up, and clear them.",
                      "Baja {l} mm, {x} veces la herramienta: la viruta se amontona en el fondo y se vuelve a cortar. Haz pausas, con la "
                      "herramienta arriba, y sácala.", l=round(depth, 1), x=round(depth / tool.d_mm, 1))

    def curved(self, place: Place) -> bool:
        """Whether there are sloped faces that are not bevels."""
        bevels = sum(c["width_mm"] / math.sin(math.radians(max(c["angle_deg"], 5))) * c["length_mm"] for c in place.view.chamfers)
        return place.view.freeform_mm2 - bevels > max(5.0, 0.002 * self.f.area_mm2)

    def slopes(self, place: Place, over: float, low: float, done: list) -> None:
        """Bevels and curved faces."""
        self.bevels(place, over, done)
        self.curves(place, over, low, done)

    def bevels(self, place: Place, over: float, done: list) -> None:
        view = place.view
        for angle in sorted({round(c["angle_deg"]) for c in view.chamfers}):
            tool = next((t for t in self.tools if t.kind in ("chamfer", "spot") and abs((t.tip_angle_deg or 90) / 2 - angle) <= 1), None)
            wide, foot = max(c["width_mm"] for c in view.chamfers if round(c["angle_deg"]) == angle), max(place.bottom, place.limit)
            if tool and over - low_for(tool) > foot + 0.01:
                foot = over - low_for(tool)
                self.notices.append(notice(
                    "bevel_too_deep", "info",
                    "In setup {n}, if there is a bevel lower than {z}, it is left as a sharp edge: the bevelling tool does not reach "
                    "there. With a file.",
                    "En el montaje {n}, si hay algún chaflán más abajo de {z}, se queda en canto vivo: la herramienta de achaflanar no "
                    "llega ahí. A lima.", n=place.setup.n, z=_z(foot)))
            made = tool and self.step(
                place, "chamfer", tool, text("Cut the bevels", "Hacer los chaflanes"),
                text("Goes along the bevels of the part, up to {w} mm wide, with a tool of their same angle.",
                     "Recorre los chaflanes de la pieza, de hasta {w} mm de ancho, con una herramienta de su mismo ángulo.", w=wide),
                text("With the walls finished: a bevel cut before would change width when they are.",
                     "Con las paredes acabadas: un chaflán hecho antes cambiaría de ancho al acabarlas."),
                place.top, foot, {"ap_mm": wide, "ae_mm": wide}, entry="outside", after=done[-1:])
            if not made:
                self.notices.append(notice("no_bevel_tool", "warning",
                                           "A chamfer tool of {a}° is missing for the bevels: they are left as sharp edges.",
                                           "Falta una herramienta de achaflanar de {a}° para los chaflanes: se quedan en canto vivo.",
                                           a=2 * angle))

    def curves(self, place: Place, over: float, low: float, done: list) -> None:
        if self.curved(place):
            balls = sorted((t for t in self.tools if t.kind == "ball"), key=lambda t: (-min(reach(t), over - low), -t.d_mm))
            if not balls:
                self.notices.append(notice("no_ball", "warning",
                                           "The curved faces are left in steps: a ball nose end mill that reaches {l} mm is missing.",
                                           "Las caras curvas se quedan en escalones: falta una fresa de bola que llegue a {l} mm.",
                                           l=round(over - low, 1)))
                return
            tool, low = balls[0], max(low, over - reach(balls[0]))
            done.append(self.step(
                place, "surface_finish", tool, text("Finish the curved faces", "Acabar las caras curvas"),
                text("Leaves the sloped and curved faces in close rows, with ridges of {h} mm. Where the roughing left more, it takes it "
                     "off first, layer by layer.",
                     "Deja las caras inclinadas y curvas en filas muy juntas, con crestas de {h} mm. Donde el desbaste dejó más material, "
                     "lo quita antes por capas.",
                     h=cutting.SCALLOP[self.r.mode]),
                text("After the flat faces and the walls, because a ball nose is slow and only has to do what the flat tool cannot.",
                     "Después de lo plano y de las paredes, porque la bola es lenta y solo tiene que hacer lo que la plana no puede."),
                place.top, low, entry="ramp", after=done[-1:]))

    def heights(self, place: Place, levels: list, high: float) -> list:
        out = []
        if place.turned is not None and place.top in levels:
            out.append(_measure(text("Thickness of the part, from the face it rests on to the top",
                                     "Alto de la pieza, de la cara en que apoya a la de arriba"),
                                high, text("caliper or micrometer", "calibre o micrómetro")))
        for z in levels:
            if z < place.top - 0.01:
                out.append(_measure(text("Depth from the top to the floor at {z}", "Fondo, de la cara de arriba al suelo de {z}", z=_z(z)),
                                    place.top - z,
                                    text("depth rod of the caliper", "sonda de profundidad del calibre")))
        return out

    def outline(self, place: Place) -> list:
        size = place.hi - place.lo
        if not self.final:
            return []
        return [_measure(text("Size of the part along {name}", "Medida de la pieza en {name}", name=axis), float(v),
                         text("caliper", "calibre"))
                for axis, v in zip("XY", size)]

    # ------------------------------------------------------------------------------------------------ what each hole needs
    def holes(self, place: Place, own: list, before: list, heavy: list, behind=()) -> None:
        """The steps of the holes that have theirs. `before`: what leaves the faces flat; `heavy`: all the milling, which a fit waits for.
        `behind`: those under a seat with a fit, which the finishing of the walls went by."""
        drilled, bored, out, number = {}, {}, [], {t.id: t.number for t in self.tools}
        for h, name in [*((h, h.fit) for h in own), *((h, "behind") for h in behind)]:
            q = place.hole(h)
            tool = self.helix_for(h.d_mm, place, q) if name else self.maker(h, place, q)
            if tool is None:
                self.missing.append((place, h, q))
            elif tool.kind == "drill":
                drilled.setdefault(tool.id, []).append((h, self.over_bottom(h, q, tool)))
            else:
                right = q["through"] and not place.raw
                up = self.short(place, tool, h.d_mm, q, place.through if right else 0.0)
                bored.setdefault((h.d_mm, name, tool.id), []).append((h, {**q, "through": right, "z_bottom": round(q["z_bottom"] + up, 4)}))
        spotted, alone = self.spots(place, [x for group in drilled.values() for x in group], before)
        for ident, group in sorted(drilled.items(), key=lambda g: number[g[0]]):
            tool = next(t for t in self.tools if t.id == ident)
            for slow in (False, True):
                some = [(h, q) for h, q in group if (h.id in alone) == slow]
                if some:
                    out.append(self.drill(place, tool, some, spotted, before, slow))
        for (d, fit, ident), group in sorted(bored.items(), key=lambda g: (g[0][0], str(g[0][1]), number[g[0][2]])):
            out += self.bored(place, next(t for t in self.tools if t.id == ident), d, fit, group, before, heavy)
        made = {q["id"]: q["z_bottom"] if o.kind == "drill" else None for o in out if o for q in o.holes}
        self.threads(place, [(h, {**q, "z_bottom": q["z_bottom"] if made[h.id] is None else made[h.id]})
                             for h in own if h.thread and h.id in made for q in [place.hole(h, True)]], [o for o in out if o])
        for o in self.operations:                             # a bevel over a hole, with the hole open: its tool has no edges in the middle
            if o.setup == place.setup.id and o.kind == "chamfer":
                o.after = [*o.after, *(x for x in out if x and any(q["id"] in place.mouths for q in x.holes))]

    def left_out(self) -> None:
        """The holes nothing gets to: what it would take, or by hand."""
        by, drilled = {}, any(row and row["f_mm_rev"] for row in self.data["drilling"].values())
        for place, h, q in self.missing:
            long, flat = q["z_top"] - q["z_bottom"], h.bottom == "flat"
            milled = bool(h.fit) or not drilled or flat and (long <= 0.5 * h.d_mm or self.drill_for(h, long) is not None)
            under = 0.0 if milled or flat else 0.3 * h.d_mm + 0.4 * (h.bottom == "open")
            out = long + under + place.above(q, HOLDER / 2 + AIR) + 1
            by.setdefault((h.d_mm, milled, math.ceil(2 * (long + under)) / 2, math.ceil(out)), []).append(h)
        for (d, milled, long, out), some in by.items():
            t = math.floor(d / TURNS * 10) / 10
            self.notices.append(notice(
                "no_tool_for_hole", "warning",
                "Not made: {names} (Ø{d}). No tool in your magazine gets there: it takes {what} with {l} mm of cutting length that can "
                "stick out {o} mm. Or do it by hand afterwards, with the part out.",
                "Sin hacer: {names} (Ø{d}). Ninguna herramienta de tu almacén llega: hace falta {que} con {l} mm de corte útil que pueda "
                "salir {o} mm de la pinza. O a mano después, con la pieza fuera.", at=tuple(some[0].position),
                names=", ".join(h.id for h in some), d=d, l=long, o=out,
                what=text("an end mill of {t} mm or less", "", t=t) if milled else
                text("a {d} mm drill, or an end mill of {t} mm or less,", "", d=d, t=t),
                que=text("", "una fresa de {t} mm o menos", t=t) if milled else
                text("", "una broca de {d} mm, o una fresa de {t} mm o menos,", d=d, t=t)))

    def spots(self, place: Place, group: list, before: list) -> tuple:
        """A dimple where each drill begins; where a thread goes, also its bevel. ({hole id: step}, those whose drill goes in alone)."""
        out, by = {}, {}
        found = {h.id: self.spot_for(h, place, q) for h, q in group}
        alone = {i for i, x in found.items() if x is None} if self.data["chamfering"]["spot_drill"] else set()
        if alone and not any(t.kind == "spot" for t in self.tools) and not self.already("no_spot"):
            self.notices.append(notice(
                "no_spot", "info",
                "There is no spot drill in your magazine: a thin drill may wander before it bites. It goes in at the lowest feed that is "
                "published for it: watch the first millimetre of each hole.",
                "En tu almacén no hay broca de puntear: una broca fina se puede ir de sitio antes de morder. Entra con el avance más bajo "
                "que se publica para ella: mira el primer milímetro de cada agujero."))
        for h, q in group:
            if found[h.id]:
                tool, wide, tip = found[h.id]
                whole = h.d_mm + 2 * wide if wide else SPOT * h.d_mm
                own, less = cutting.dimple(tool, self.material, self.machine, whole, h.d_mm), ()
                if own < whole - 1e-6:
                    own = min(own, SPOT * h.d_mm)                         # without its whole bevel it is only a guide
                    less = own, whole, h.d_mm, q["z_top"]
                    wide, tip = 0.0, q["z_top"] - own / 2 / math.tan(math.radians((tool.tip_angle_deg or 90) / 2))
                by.setdefault((wide, tool.number, less), []).append((h, q, tool, tip, found[h.id][1]))
        for (wide, _, less), some in sorted(by.items(), key=lambda x: x[0]):
            goal = text("A small cone that guides the drill, and is left as the bevel of the thread.",
                        "Un cono pequeño que guía la broca y que se queda como chaflán de la rosca.") if wide else \
                text("A small cone where each drill begins, narrower than its hole.",
                     "Un cono pequeño donde empieza cada broca, más estrecho que su agujero.")
            o = self.step(place, "spot", some[0][2], text("Spot {what}", "Puntear {what}", what=_count(some)), goal,
                          text("Before drilling: a thin drill on a flat face slips sideways before it bites.",
                               "Antes de taladrar: una broca fina sobre una cara plana se resbala de lado antes de morder."),
                          max(q["z_top"] for _, q, *_ in some), min(tip for *_, tip, _ in some),
                          {"d_mm": less[0], "whole_mm": less[1], "drill_mm": less[2], "guide_mm": SPOT * less[2]} if less else
                          {"d_mm": max(h.d_mm for h, *_ in some) + 2 * wide if wide else SPOT * max(h.d_mm for h, *_ in some)},
                          holes=[q for _, q, *_ in some], chamfer_mm=wide, entry="plunge", after=before,
                          notices=[self.small_dimple(*less[:2], any(bevel for *_, bevel in some))] if less else [])
            out.update({h.id: o for h, *_ in some if o})
        return out, alone

    def small_dimple(self, own: float, whole: float, sharp: bool):
        return notice("small_dimple", "info",
                      "The dimple is {w} mm wide and not {o}: your spindle does not have the power for more. It is enough to guide the "
                      "drill.{more}",
                      "El hoyuelo queda de {w} mm y no de {o}: tu husillo no tiene fuerza para más. Basta para guiar la broca.{mas}",
                      w=round(own, 2), o=round(whole, 2),
                      more=" The edge of the hole is left sharp: take it off by hand before the thread." if sharp else "",
                      mas=" El canto del agujero queda vivo: mátalo a mano antes de roscar." if sharp else "")

    def drill(self, place: Place, tool: Tool, group: list, spotted: dict, before: list, alone: bool = False) -> Operation | None:
        depth = max(q["z_top"] - q["z_bottom"] for _, q in group)
        deep = round(depth, 2)
        threads = sorted({h.thread for h, _ in group if h.thread})
        right = all(h.bottom == "open" for h, _ in group)
        goal = text("Drills them right through, {l} mm.", "Los taladra de lado a lado, {l} mm.", l=deep) if right else \
            text("Drills them {l} mm deep.", "Los taladra a {l} mm de fondo.", l=deep)
        if place.raw:
            goal = text("In through the raw face, {l} mm deep: what is left around them is cut afterwards.",
                        "Entra por la cara en bruto, a {l} mm de fondo: lo que queda alrededor se corta después.", l=deep)
        if threads:
            goal = Text(goal.en + f" It is the drill of the {', '.join(threads)} thread.",
                        goal.es + f" Es la broca de la rosca {', '.join(threads)}.")
        said = []
        if alone and any(t.kind == "spot" for t in self.tools):
            said.append(notice("not_spotted", "warning",
                               "Without a dimple first: the spot drill does not fit beside the wall. It goes in at the lowest feed that is "
                               "published, so that it does not wander: watch the first millimetre, and stop if it bends.",
                               "Sin puntear antes: la broca de puntear no cabe junto a la pared. Entra con el avance más bajo que se "
                               "publica, para que no se vaya de sitio: mira el primer milímetro y para si se dobla."))
        said += self.pointed(place, tool, group)
        if self.material == "pom":
            said.append(notice("plastic_closes", "info",
                               "In plastic the hole closes a little when it cools: try the screw before taking the part out.",
                               "En plástico el agujero se cierra un poco al enfriarse: prueba el tornillo antes de sacar la pieza."))
        why = text("With the block still whole: it is held well, and nothing is in the way of the tool. Once the part is cut there would "
                   "be hardly anything to hold it by.",
                   "Con el bloque todavía entero: se sujeta bien y nada estorba a la herramienta. Con la pieza ya hecha casi no habría por "
                   "dónde agarrarla.") if place.raw else \
            text("With the faces already flat: the drill comes in square, and does not have to go through what is taken off anyway.",
                              "Con las caras ya planas: la broca entra a escuadra, y no atraviesa material que se iba a quitar igual.")
        done = self.step(place, "drill", tool, text("Drill {what}", "Taladrar {what}", what=_count(group)), goal, why,
                         max(q["z_top"] for _, q in group), min(q["z_bottom"] for _, q in group),
                         {"depth_mm": depth, "alone": alone},
                         holes=[q for _, q in group],
                         entry="plunge", after=[*{id(o): o for o in (spotted.get(h.id) for h, _ in group) if o}.values(), *before],
                         notices=said,
                         quality=[_measure(text("Diameter of the holes", "Diámetro de los agujeros"), group[0][0].d_mm,
                                           text("the shank of a drill of that size, or its screw",
                                                "el mango de una broca de esa medida, o su tornillo"))]
                         if self.final else [])
        if done and any(n.code == "over_power" and n.level == "error" for n in done.notices):                # with what the person changed
            self.instead(place, group, done)
        return done

    def pointed(self, place: Place, drill: Tool, group: list) -> list:
        """What the point leaves in the bottoms that are drawn flat: under a thread, a note; if not, a warning."""
        flat = [h for h, _ in group if h.bottom == "flat"]
        if not flat:
            return []
        much, plain = round(point(drill), 2), [h for h in flat if not self.tapped(h)]
        if not plain:
            return [notice("pointed_bottom", "info",
                           "The point of the drill stops at the drawn bottom, which comes out as a cone: {s} mm are left at its edge.",
                           "La punta de la broca para en el fondo dibujado, que sale en cono: en su borde quedan {s} mm.", s=much)]
        return [notice("pointed_bottom", "warning",
                       "The bottom of {names} comes out pointed and not flat: at its edge {s} mm are left. No mill in your magazine gets "
                       "there. If it has to be flat, it takes an end mill of {t} mm or less with {l} mm of cutting length.",
                       "El fondo de {names} sale en punta y no plano: en su borde quedan {s} mm. Ninguna fresa de tu almacén llega ahí. Si "
                       "tiene que ser plano, hace falta una fresa plana de {t} mm o menos con {l} mm de corte útil.",
                       names=", ".join(h.id for h in plain), s=much, t=math.floor(plain[0].d_mm / TURNS * 10) / 10,
                       l=math.ceil(2 * max(h.depth_mm for h in plain)) / 2)]

    def with_mill(self, mill: Tool, place: Place, group: list) -> bool:
        """Whether, with that one in the magazine, all those holes are opened with it."""
        tools, weak = self.tools, set(self.weak)
        self.tools = [*tools, mill]
        try:
            return all(self.maker(h, place, q) is mill for h, q in group)
        finally:
            self.tools, self.weak = tools, weak

    def instead(self, place: Place, group: list, done: Operation) -> None:
        """What would open the holes that the spindle cannot drill, if something does: a longer end mill, worked out as if it were in the
        magazine; and one of those there are, if the holes were wider."""
        h, q = max(group, key=lambda x: x[1]["z_top"] - x[1]["z_bottom"])
        long = math.ceil(2 * (q["z_top"] - q["z_bottom"] + (place.through if q["through"] else 0.0) + NEAR)) / 2
        out = math.ceil(long + max(place.above(q, HOLDER / 2 + AIR) for _, q in group) + 1)
        flat, number = [t for t in self.tools if t.kind in MILLS], 1 + max(t.number for t in self.tools)
        longer = next((t.d_mm for t in sorted(flat, key=lambda t: -t.d_mm) if self.with_mill(
            replace(t, id="longer", number=number, flute_length_mm=long, stickout_mm=out), place, group)), None)
        if longer:
            way = text("Add to your magazine a flat end mill of {t} mm with {l} mm of cutting length that can stick out {o} mm, and it will be "
                       "opened going round; or lower the feed.",
                       "Añade a tu almacén una fresa plana de {t} mm con {l} mm de corte útil que pueda salir {o} mm de la pinza, y se abrirá "
                       "dando vueltas; o baja el avance.", t=longer, l=long, o=out)
            done.way = way                                # `name_mills` says it, if with that the plan comes out
        wider = {t.d_mm: math.ceil(10 * TURNS * t.d_mm) / 10 for t in flat if reach(t) >= out}
        wider = [d for t, d in sorted(wider.items()) if d > h.d_mm and self.helix_for(d, place, {**q, "d_mm": d})]
        if wider:
            done.notices.append(notice(
                "mill_instead", "warning",
                "Your spindle does not have the power for this drill. With the hole {d} mm wide or more in the design, a mill that you have "
                "opens it.",
                "Tu husillo no tiene fuerza para esta broca. Con el agujero de {d} mm o más en el diseño, lo abre una fresa que ya tienes.",
                d=wider[0]))

    def bored(self, place: Place, tool: Tool, d: float, fit: str | None, group: list, before: list, heavy: list) -> list:
        """Opened in a helix. With a fit, first with something left, and at size at the end: with a reamer, or with the same tool."""
        depth = max(q["z_top"] - q["z_bottom"] for _, q in group)
        holes, top, low = [q for _, q in group], max(q["z_top"] for _, q in group), min(q["z_bottom"] for _, q in group)
        what, geometry, out = _count(group), {"d_mm": d, "depth_mm": depth}, []
        more = [self.chips(depth, tool)] if depth > 3 * tool.d_mm else []
        if fit is None or fit == "behind":
            why = text("Behind the seat, with the tool that is going to finish it: both come out in line.",
                       "Detrás del alojamiento, con la herramienta que lo va a acabar: salen los dos en línea.") if fit else \
                text("In a helix, with a mill: your spindle does not have the power to drive the drill of this size.",
                     "En hélice, con una fresa: tu husillo no tiene fuerza para la broca de esta medida.")\
                if any(h.id in self.weak for h, _ in group) else \
                text("In a helix, because there is no drill of this size, or its bottom is flat.",
                     "En hélice, porque no hay broca de esta medida, o porque su fondo es plano.")
            return [self.step(place, "bore", tool, text("Open {what} in a helix", "Abrir {what} en hélice", what=what),
                              text("Goes round and down until the hole is at size.",
                                   "Baja dando vueltas hasta dejar el agujero a medida."), why,
                              top, low, {**geometry, **({"ae_mm": max(self.leave if place.left is None else place.left, TOUCHED)}
                                                        if fit and all(h.id in place.opened for h, _ in group) else {})},
                              holes=holes, entry="helix", after=before,
                              notices=more,
                              quality=[_measure(text("Diameter of the holes", "Diámetro de los agujeros"), d, text("caliper", "calibre"))]
                              if self.final else [])]
        table = _h7(d)
        if fit != "H7" or table is None:
            self.notices.append(notice("fit_not_known", "warning",
                                       "The limits of the fit {name} at Ø{d} are not in our table: the hole is left at {d} mm.",
                                       "Los límites del ajuste {name} en Ø{d} no están en nuestra tabla: el agujero se deja en {d} mm.",
                                       name=fit, d=d))
        plus = table["upper_um"] / 1000 if table and fit == "H7" else None
        reamer = next((t for t in (self.reamer_for(h, place, q) for h, q in group) if t), None)
        left = self.leave if place.left is None else place.left
        if reamer or place.side or not all(h.id in place.opened for h, _ in group):       # or not opened to what a reamer asks for
            left, can = (self.for_reamer(d), None) if reamer else (self.leave, {"leave_side_mm": self.takes(tool)})
            own, name = left, "bore"
            left = self.leaves(place, name, "leave_side_mm", own, can["leave_side_mm"]) if can else own
            out.append(self.step(
                place, "bore", tool, text("Open {what}, leaving a little", "Abrir {what}, dejando un poco", what=what),
                text("Goes round and down, and leaves {s} mm on the wall for the last pass.",
                     "Baja dando vueltas, y deja {s} mm en la pared para la última pasada.", s=left) if left else
                text("Goes round and down, to {d} mm. The last pass opens it to its fit.",
                     "Baja dando vueltas, hasta {d} mm. La última pasada lo abre hasta su ajuste.", d=d),
                text("The heavy cutting is done first: the last pass, with hardly any material, is what gives the size.",
                     "Lo que arranca más material va antes: la última pasada, casi sin material, es la que da la medida."),
                top, low, geometry, holes=holes, entry="helix", leave_side_mm=own, most=can,
                after=before, notices=more))
        measure = [_measure(text("Diameter of the hole", "Diámetro del agujero"), d,
                            text("bore gauge or inside micrometer; if you have none, the bearing or the pin that goes in it",
                                 "alesómetro o micrómetro de interiores; si no tienes, el rodamiento o el pasador que va dentro"), plus,
                                 0.0 if plus else None)]
        heavy = [*heavy, *out]
        if reamer:
            out.append(self.step(place, "ream", reamer, text("Ream {what} {name}", "Escariar {what} {name}", what=what, name=fit),
                                 text("The reamer takes the last {s} mm off and leaves the size it has itself.",
                                      "El escariador quita los últimos {s} mm y deja la medida que él mismo tiene.", s=left),
                                 text("At the end, with nothing heavy left that could move the part.",
                                      "Al final, sin nada pesado pendiente que pueda mover la pieza."),
                                 top, low, holes=holes, entry="plunge", after=heavy, quality=measure))
            return out
        if plus:                        # the size asked for is the most it may have, and what is left on the walls brings it to the middle
            holes = [{**q, "d_mm": round(d + plus, 4)} for q in holes]
        middle = round((plus or 0.0) / 4, 5)
        least = min(OWN[0], middle)              # in what the fit allows, and off its ends: the moves are rounded
        most = {"leave_side_mm": round(max(plus / 2 - OWN[1], middle), 5)} if plus else None
        last = text("The last {s} mm", "Los últimos {s} mm", s=left) if left else text("Once more", "Una vuelta más")
        thin, said = cutting.data()["rules"]["finishing_allowance_mm"], []
        if left < thin["range"][0] - 1e-6:
            said = [notice(
                "little_to_finish", "warning",
                "The last pass of a fit needs something to cut: from {a} to {b} mm on the wall are published. With {s} mm the tool rubs, "
                "and the size may not be the one calculated. Set «{en_}» to {b} mm in the step before.",
                "La última pasada de un ajuste necesita material que cortar: lo publicado es de {a} a {b} mm en la pared. Con {s} mm la "
                "herramienta roza, y puede que la medida no sea la calculada. Pon «{es_}» a {b} mm en el paso de antes.",
                a=thin["range"][0], b=thin["range"][1], s=left, en_=cutting.NAME["leave_side_mm"][0], es_=cutting.NAME["leave_side_mm"][1])]
        o = self.step(
            place, "bore", tool, text("Finish {what} {name}", "Acabar {what} {name}", what=what, name=fit),
            text("{what}, in a helix, to the middle of what the fit allows: {d} mm, from 0 to +{p}.",
                 "{what}, en hélice, al centro de lo que permite el ajuste: {d} mm, de 0 a +{p}.", what=last, d=d, p=plus) if plus else
            text("{what}, in a helix.", "{what}, en hélice.", what=last),
            text("At the end of the setup, with the part cold and nothing heavy left to cut: it is the measure that matters most.",
                 "Al final del montaje, con la pieza fría y sin nada pesado por cortar: es la medida que más importa."),
            top, low, {**geometry, "ae_mm": max(left, TOUCHED)}, name="bore-fit", rank=11, holes=holes, entry="helix",
            leave_side_mm=middle, after=heavy, least=least, most=most,
            quality=measure, notices=[*said, notice(
                "measure_before_unloading", "warning",
                "Measure it before letting go of the part. Tight: run this same step again, which takes off what the tool bent{more}. "
                "Large: there is no way back.",
                "Mídelo antes de soltar la pieza. Si queda justo: repite este mismo paso, que quita lo que la herramienta se dobló{more}. "
                "Si queda grande, no tiene arreglo.", more=text(
                    "; if it is still tight, lower «{en_}» in this step and make the plan again: with {v} it gets to the most the fit "
                    "allows",
                    "; si sigue justo, baja «{es_}» en este paso y vuelve a hacer el plan: con {v} llega al máximo del ajuste", v=least,
                    en_=cutting.NAME["leave_side_mm"][0], es_=cutting.NAME["leave_side_mm"][1]) if plus else Text("", ""))])
        for row in (table, thin if said else None):
            o.sources += [i for i in cutting.ids(row["source"]) if i not in o.sources] if row else []
        out.append(o)
        return out

    def for_reamer(self, d: float) -> float:
        """mm of wall that are left for a reamer: what is published for its diameter, and not another figure."""
        rule = cutting.data()["rules"]["reaming_allowance_mm"]
        much = next((x["mm"] for x in rule["table"] if d <= x["to_mm"]), rule["table"][-1]["mm"])
        return much / 2 if rule["on"] == "diameter" else much

    def threads(self, place: Place, group: list, after: list) -> None:
        by = {}
        for h, q in group:
            by.setdefault(h.thread, []).append((h, q))
        for name, some in sorted(by.items()):
            t = _thread(name)
            if t is None or self.data["tapping"]["cutting"] is None:
                continue
            tap = next((x for x in self.tools if x.kind == "tap" and x.thread == name), None)
            # by machine it runs on past the end: only where there is nothing for it to hit, nor for its shank or its holder
            free = [x for x in some if self.turning(name) and place.opens(self.threaded(place, tap, [x], True)[0][0])]
            for turned, group in ((True, free), (False, [x for x in some if x not in free])):
                if group:
                    self.thread(place, name, t, tap, group, turned, after)

    def turning(self, thread: str | None) -> Tool | None:
        """The tap for that thread, if this spindle follows its pitch."""
        able = self.machine.controller == "linuxcnc" and self.machine.rigid_tapping
        return next((x for x in self.tools if able and x.kind == "tap" and x.thread == thread), None) if thread else None

    def thread(self, place: Place, name: str, t: dict, tap: Tool | None, some: list, turned: bool, after: list) -> None:
        cut = self.threaded(place, tap, some, turned)
        kept = [c for c in cut if c[1] >= 2 * t["pitch_mm"]]
        said = self.short_thread(place, tap, name, t, cut, some)
        if not kept:
            self.notices += said
            return
        holes = [q for q, _, _ in kept]
        top, low, deep = max(q["z_top"] for q in holes), min(q["z_bottom"] for q in holes), max(got for _, got, _ in kept)
        what, stop = f"{len(kept)} × {name}", min((got for _, got, full in kept if got < full - 0.01), default=None)
        ready = [o for o in after if o.kind in ("drill", "bore")] or after
        try_ = [_measure(text("The thread", "La rosca"), None, text("a {name} screw: it has to go in by hand down to the bottom",
                                                                  "un tornillo {name}: tiene que entrar a mano hasta el fondo",
                                                                  name=name) if stop is None else
                         text("a {name} screw: it has to go in {l} mm by hand", "un tornillo {name}: tiene que entrar {l} mm a mano",
                              name=name, l=stop))]
        if turned:
            if self.step(place, "tap", tap, text("Tap {what}", "Roscar {what}", what=what),
                         text("The spindle and Z turn and go down together, {p} mm per turn, and come back out the same way. The "
                              "thread is {l} mm deep.",
                              "El husillo y Z giran y bajan a la vez, {p} mm por vuelta, y salen igual. La rosca queda de {l} mm de "
                              "fondo.", p=t["pitch_mm"], l=deep),
                         text("When the holes are drilled and bevelled. At the end: a tap that breaks inside spoils the part.",
                              "Con los agujeros taladrados y achaflanados. Al final: un macho que se parte dentro estropea la pieza.")
                         if self.bevelled(holes) else
                         text("When the holes are drilled. At the end: a tap that breaks inside spoils the part.",
                              "Con los agujeros taladrados. Al final: un macho que se parte dentro estropea la pieza."),
                         top, low, {"pitch_mm": t["pitch_mm"], "depth_mm": deep}, holes=holes, entry="none", after=ready, quality=try_,
                         notices=[self.breaks(), self.runs_on(), *said]):
                return
        self.by_hand(place, name, t, tap, what, holes, top, low, ready, try_, said, stop)

    def bevelled(self, holes: list) -> bool:
        done = {q["id"] for o in self.operations if o.kind == "spot" and o.chamfer_mm > 0 for q in o.holes}
        return all(q["id"] in done for q in holes)

    def threaded(self, place: Place, tap: Tool | None, some: list, turned: bool) -> list:
        """[(the hole as far as the tap goes, mm of thread, mm asked for)]: what is wider than the hole, its shank and its holder if it is
        in the spindle (`turned`), stays out."""
        out = []
        for _, q in some:
            low, full = q["z_bottom"] - place.through * q["through"], q["z_top"] - q["z_bottom"]
            for wide, up, room in self.over_tap(tap, turned):
                if wide / 2 > q["d_mm"] / 2 - 0.05:
                    low = max(low, q["z_top"] + place.above(q, wide / 2 + AIR) + room - up)
            if low > q["z_bottom"] - place.through * q["through"] + 1e-6:
                q = {**q, "z_bottom": round(low, 4), "through": False}
            out.append((q, min(round(q["z_top"] - low, 3), full), full))
        return out

    def over_tap(self, tap: Tool | None, turned: bool) -> list:
        """[(diameter, height over its tip where it begins, mm it stays away)]"""
        if tap is None:
            return []
        out = [(tap.shank_d_mm, tap.flute_length_mm, TAP_OUT)] if tap.shank_d_mm and tap.flute_length_mm else []
        return out + ([(tap.holder_d_mm or HOLDER, tap.stickout_mm, 1.0)] if turned and tap.stickout_mm else [])

    def short_thread(self, place: Place, tap: Tool | None, name: str, t: dict, cut: list, some: list) -> list:
        """What is said if the tap does not get to the end of a hole."""
        short = [(got, full, q) for (_, got, full), (_, q) in zip(cut, some) if got < full - 0.01]
        if not short:
            drawn = [(got, q["z_top"] - place.ends(h)[1][2]) for (_, got, _), (h, q) in zip(cut, some)]
            got, full = min(((got, full) for got, full in drawn if got < full - 0.01), default=(0.0, 0.0))
            if not full:
                return []
            least, few = ENOUGH * t["nominal_mm"], got < ENOUGH * t["nominal_mm"] - 1e-6
            more = text(" An {name} asks for {c} at least: draw the hole {d} mm deeper, if there is room.",
                        " Un {name} pide al menos {c}: dibuja el agujero {d} mm más hondo, si cabe.", name=name, c=least,
                        d=math.ceil(10 * (least - got)) / 10) if few else Text("", "")
            return [notice("thread_short", "warning" if few else "info",
                           "The thread gets to {a} of the {b} mm that are drawn: under it is the cone of the drill, and the tap does not go "
                           "in there.{more}",
                           "La rosca llega a {a} de los {b} mm dibujados: debajo está el cono de la broca, y ahí el macho no entra.{more}",
                           a=_down(got), b=full, more=more)]
        got, full, q = min(short, key=lambda x: x[0])
        if got >= ENOUGH * t["nominal_mm"] - 1e-6:
            return [notice("thread_short", "info",
                           "The thread gets to {a} of the {b} mm: plenty for an {name}. Any deeper, the shank of the tap, which is wider "
                           "than the hole, would hit the part.",
                           "La rosca llega a {a} de los {b} mm: para un {name} sobra. Más hondo, el mango del macho, que es más ancho que "
                           "el agujero, chocaría con la pieza.", a=got, b=full, name=name)]
        long = math.ceil(2 * (full + place.above(q, tap.shank_d_mm / 2 + AIR) + TAP_OUT)) / 2
        return [notice("thread_short", "warning",
                       "The thread only gets to {a} of the {b} mm, and an {name} asks for {c} at least. To make it whole it takes a tap "
                       "with {l} mm of thread, or with a shank under {d} mm, which goes into the hole.",
                       "La rosca solo llega a {a} de los {b} mm, y un {name} pide al menos {c}. Para hacerla entera hace falta un "
                       "macho con {l} mm de rosca, o con el mango de menos de {d} mm, que entra por el agujero.", a=max(got, 0.0), b=full,
                       name=name, c=ENOUGH * t["nominal_mm"], l=long, d=q["d_mm"])]

    def breaks(self):
        oil = self.material not in DRY
        return notice("tap_breaks", "warning",
                      "A tap breaks easily: {en_}clean holes, and if it stops turning freely, go back, never force it.",
                      "Un macho se parte con facilidad: {es_}agujeros limpios y, si deja de girar suelto, atrás; nunca lo fuerces.",
                      en_="cutting oil, " if oil else "", es_="aceite de corte, " if oil else "")

    def runs_on(self):
        return notice("tap_runs_on", "warning",
                      "The tap goes on down past the Z of the file until the spindle turns back: how much depends on your machine, and "
                      "LinuxCNC does not say. See that there is a gap under the hole, in the board too, and no parallel in its way.",
                      "El macho sigue bajando después de la Z del fichero hasta que el husillo da la vuelta: cuánto depende de tu máquina, "
                      "y LinuxCNC no lo dice. Comprueba que debajo del agujero hay hueco, también en el tablero, y que ninguna paralela "
                      "queda en su camino.")

    def by_hand(self, place: Place, name: str, t: dict, tap, what: str, holes: list, top: float, low: float, ready: list, try_: list,
                said: list, stop: float | None) -> None:
        if tap is None:
            tap = next((x for x in self.hand if x.thread == name), None)
        if tap is None:
            number = 1 + max([x.number for x in [*self.tools, *self.hand]], default=0)
            tap = Tool("hand-" + name.lower().replace(".", "-"), number, "tap", t["nominal_mm"], 3, material="hss", thread=name)
            self.hand.append(tap)
            self.notices.append(notice("no_tap", "info", "Your magazine has no {name} tap: you will need one, and its wrench.",
                                       "Tu almacén no tiene macho de {name}: hará falta uno, y su giramachos.", name=name))
        k = 1 + sum(o.setup == place.setup.id and o.kind == "tap" for o in self.operations)
        blind = stop is None and not all(q["through"] for q in holes)
        why_not = text("Your spindle cannot follow the pitch of a thread: by machine, the tap would break or strip it.",
                       "Tu husillo no puede seguir el paso de una rosca: a máquina, el macho se partiría o la arrancaría.") if not (
            self.machine.controller == "linuxcnc" and self.machine.rigid_tapping) else \
            text("There is no tap for the spindle that makes it.", "No hay macho para el husillo que la haga.") if not self.turning(name) \
            else text("By machine, a tap goes on down past the depth that is written until the spindle turns back, and nobody publishes "
                      "how much. Here it has no way out: the tap or the part would break.",
                      "A máquina, el macho sigue bajando después de la profundidad escrita hasta que el husillo da la vuelta, y nadie "
                      "publica cuánto. Aquí no tiene salida: se partiría el macho o la pieza.")
        steps = [
            text("Spindle stopped, and the tool out of the way. Clean the holes with a brush.",
                 "Husillo parado y la herramienta apartada. Limpia los agujeros con un pincel."),
            text("Put the {name} tap in its wrench, with a drop of cutting oil. Start it square to the face: look at it from the front and "
                 "from the side.",
                 "Pon el macho de {name} en el giramachos, con una gota de aceite de corte. Empieza a escuadra con la cara: míralo de "
                 "frente y de lado.",
                 name=name),
            text("Half a turn in, a quarter back to break the chip, all the way. It goes down {p} mm per turn.",
                 "Media vuelta adentro y un cuarto atrás para partir la viruta, hasta el final. Baja {p} mm por vuelta.", p=t["pitch_mm"])]
        if stop is not None:
            steps[2] = text("Half a turn in, a quarter back to break the chip, until it is {l} mm deep: some {n} turns. It goes down {p} "
                            "mm per turn. Stop there: any deeper, the shank of the tap hits the part and it breaks.",
                            "Media vuelta adentro y un cuarto atrás para partir la viruta, hasta {l} mm de fondo: unas {n} vueltas. Baja "
                            "{p} mm por vuelta. Para ahí: más hondo, el mango del macho choca con la pieza y se parte.", l=stop,
                            n=math.floor(stop / t["pitch_mm"]), p=t["pitch_mm"])
        if self.material in DRY:
            steps[1] = text("Put the {name} tap in its wrench, without oil. Start it square to the face: look at it from the front and "
                            "from the side.",
                            "Pon el macho de {name} en el giramachos, sin aceite. Empieza a escuadra con la cara: míralo de frente y de "
                            "lado.", name=name)
        if blind:
            steps.append(text("These holes have a bottom: count the turns, take the tap out halfway to empty it, and do not press when it "
                              "touches.",
                              "Estos agujeros tienen fondo: cuenta las vueltas, saca el macho a medio camino para vaciarlo y no aprietes "
                              "cuando toque."))
        steps.append(text("Take it out turning backwards, clean and try with a screw.",
                          "Sácalo girando al revés, limpia y prueba con un tornillo."))
        o = Operation(f"{place.setup.id}-tap-{k}", 0, place.setup.id, "tap", text("Tap {what} by hand", "Roscar {what} a mano", what=what),
                      text("Cuts the {name} thread, {l} mm deep.", "Talla la rosca {name}, de {l} mm de fondo.", name=name,
                           l=_down(max(q["z_top"] - q["z_bottom"] for q in holes))),
                      Text(why_not.en + " With the part still held, the tap goes in square more easily.",
                           why_not.es + " Con la pieza aún sujeta es más fácil que el macho entre a escuadra."),
                      tap.id, round(top, 4), round(low, 4), holes=holes, strategy="none", change_steps=steps, quality=try_,
                      notices=[self.breaks(), *said],
                      manual=True, coolant="dry", time={"manual": HAND_MIN[0] + HAND_MIN[1] * len(holes)},
                      sources=[s for s in cutting.ids(cutting.data()["rules"]["tapping"]["source"])])
        o.rank, o.after = 13, ready
        self.operations.append(o)

    # ------------------------------------------------------------------------------------------------ on a sheet
    def pins(self, place: Place, after: list) -> Operation | None:
        sz, pin = place.setup.stock_mm[2], place.setup.pins[0]
        holes = [{"id": f"pin{i + 1}", "x": p["x"], "y": p["y"], "z_top": 0.0, "z_bottom": -sz, "d_mm": p["d_mm"], "through": True}
                 for i, p in enumerate(place.setup.pins)]
        asked = Hole("pin", (0, 0, 0), (0, 0, 1), pin["d_mm"], sz, True)
        tool, other = (self.maker(asked, place, q) for q in holes)
        drill = tool is not None and tool.kind == "drill"
        if tool is None or other is not tool:
            self.notices.append(notice(
                "pins_by_hand", "warning",
                "No tool reaches to make the two {d} mm holes of the pins: drill them by hand before turning the sheet over, at X = {a} "
                "and X = {b}, Y = {y}.",
                "Ninguna herramienta llega para hacer los dos agujeros de {d} mm de los pasadores: taládralos a mano antes de dar la "
                "vuelta a la plancha, en X = {a} y X = {b}, Y = {y}.", d=pin["d_mm"],
                a=f"{holes[0]['x']:g}", b=f"{holes[1]['x']:g}", y=f"{pin['y']:g}"))
            return None
        return self.step(place, "drill" if drill else "bore", tool, text("Holes for the two pins", "Agujeros de los dos pasadores"),
                         text("Two {d} mm holes in the frame of the sheet: with a pin in each, it goes back to the same place when it is "
                              "turned over.",
                              "Dos agujeros de {d} mm en el marco de la plancha: con un pasador en cada uno, vuelve al mismo sitio al "
                              "darle la vuelta.", d=pin["d_mm"]),
                         text("The last thing on this side, before moving the sheet.",
                              "Lo último de esta cara, antes de mover la plancha."),
                         0.0, -sz, {"d_mm": pin["d_mm"], "depth_mm": sz}, rank=9, holes=holes,
                         entry="plunge" if drill else "helix", after=after)

    def around(self, place: Place, corner: float | None, done: list) -> tuple:
        """(the tool that cuts the part out, how wide its tabs are). Where it does not get into the outline (between two teeth), a thinner
        one goes first, with the sheet still whole."""
        depth = place.setup.stock_mm[2] + THROUGH
        able = self.mills(depth, AROUND)
        tool = next((t for t in able if not corner or t.d_mm / 2 <= corner + CORNER), None) or (able[-1] if able else None)
        if tool is None:
            raise self.none(depth, AROUND)
        outline = place.outline_from_above()
        left = gaps(outline, tool.d_mm) if outline is not None else 0.0
        if not left:
            return tool, TABS["width_mm"]
        fine = next((t for t in self.mills(-place.bottom) if t.d_mm < tool.d_mm - 0.01 and not gaps(outline, t.d_mm)), None)
        low = max(place.bottom - place.through, -reach(fine)) if fine else 0.0
        o = fine and self.step(
            place, "rough", fine, text("Open the gaps of the outline with the {d} mm tool",
                                       "Abrir los huecos del contorno con la herramienta de {d} mm", d=fine.d_mm),
            text("Cuts what is between the teeth and the narrow places of the outline, down to {z}: the {d} mm tool, which is going to cut "
                 "the part out, does not fit in them." if self.toothed() else
                 "Cuts the narrow places of the outline, down to {z}: the {d} mm tool, which is going to cut the part out, does not fit in "
                 "them.",
                 "Corta lo que hay entre los dientes, hasta {z}: la herramienta de {d} mm, que va a recortar la pieza, no cabe ahí."
                 if self.toothed() else
                 "Corta los sitios estrechos del contorno, hasta {z}: la herramienta de {d} mm, que va a recortar la pieza, no cabe ahí.",
                 z=_z(low), d=tool.d_mm),
            text("With the sheet still whole: once the part hangs from its tabs, a thin tool in a narrow place would shake it.",
                 "Con la plancha aún entera: con la pieza colgando de los puentes, una herramienta fina en un sitio estrecho la haría "
                 "temblar."),
            0.0, low, entry="ramp", name="rough-gaps", rank=RANK["contour_finish"], after=done[:])
        if o is None:
            self.too_narrow(place, outline, tool, left)
            return tool, TABS["width_mm"]
        o.gaps = OVERLAP * tool.d_mm / 2
        done.append(o)
        return tool, tab_width(outline, tool.d_mm)

    def toothed(self) -> bool:
        return self.r.part.source == "library" and self.r.part.id == "spur_gear"

    def too_narrow(self, place: Place, outline, tool: Tool, left: float) -> None:
        """Said once, and first: the simulation only sees material left over, here and there."""
        lo, hi = 0.0, tool.d_mm
        for _ in range(10):
            middle = (lo + hi) / 2
            lo, hi = (lo, middle) if gaps(outline, middle) else (middle, hi)
        self.notices.insert(0, notice(
            "outline_too_narrow", "warning",
            "{what}: the {t} mm tool does not get into the narrow places, and leaves up to {m} mm of material there. It takes an end mill "
            "of {d} mm or less with {l} mm of cutting length.",
            "{que}: la herramienta de {t} mm no entra en los sitios estrechos, y deja ahí hasta {m} mm de material. Hace falta una fresa "
            "de {d} mm o menos con {l} mm de corte útil.",
            what="The teeth do not come out" if self.toothed() else "The outline does not come out whole",
            que="Los dientes no salen" if self.toothed() else "El contorno no sale entero",
            d=math.floor(lo * 10) / 10, t=tool.d_mm, m=round(left, 1), l=math.ceil(-2 * place.bottom) / 2))

    def cut_out(self, place: Place, tool: Tool, wide: float, before: list) -> None:
        depth = self.through(place, tool, place.setup.stock_mm[2])
        high = place.hi[2] - place.lo[2]
        tabs = None if place.setup.holding == "vacuum" else \
            {**TABS, "width_mm": wide, "height_mm": round(min(max(0.3 * high, 0.8), 2.0), 1)}
        more = [self.chips(depth, tool)] if depth > 3 * tool.d_mm else []
        more.append(notice("cut_the_tabs", "info",
                           "Take the sheet off, cut the {n} tabs with a fine saw or side cutters and file them flush.",
                           "Quita la plancha, corta los {n} puentes con una sierra fina o un alicate de corte y enrásalos con una lima.",
                           n=tabs["count"]) if tabs else
                    notice("comes_loose", "warning",
                           "The part is held only by the vacuum at the end: if it is small it may fly off. Better with tabs.",
                           "Al final a la pieza solo la sujeta el vacío: si es pequeña puede salir despedida. Mejor con puentes."))
        self.step(place, "cutout", tool, text("Cut the part out", "Recortar la pieza"),
                  text("Goes round the outline down to {z}, {b} mm into the board, and leaves {n} tabs of {w} × {h} mm that hold the part.",
                       "Rodea el contorno hasta {z}, entrando {b} mm en el tablero, y deja {n} puentes de {w} × {h} mm que sujetan la "
                       "pieza.", z=_z(-depth), b=round(depth - place.setup.stock_mm[2], 2),
                       n=tabs["count"], w=tabs["width_mm"], h=tabs["height_mm"]) if tabs else
                  text("Goes round the outline down to {z}, {b} mm into the board.",
                       "Rodea el contorno hasta {z}, entrando {b} mm en el tablero.", z=_z(-depth),
                       b=round(depth - place.setup.stock_mm[2], 2)),
                  text("The last thing: until now the whole sheet was holding the part.",
                       "Lo último: hasta ahora sujetaba la pieza la plancha entera."),
                  0.0, -depth, entry="ramp", tabs=tabs, after=before, notices=more, quality=self.outline(place))

    # ------------------------------------------------------------------------------------------------ the order
    def in_order(self, todo: list, done: list) -> list:
        out, tool = [], next((o.tool for o in reversed(done) if not o.manual), None)
        while todo:
            ready = [o for o in todo if not any(a in todo for a in o.after)]
            numbers = {t.id: t.number for t in [*self.tools, *self.hand]}
            o = min(ready, key=lambda o: (o.rank >= 13, o.tool != tool, o.rank, numbers[o.tool], o.id))
            todo = [x for x in todo if x is not o]
            out.append(o)
            tool = tool if o.manual else o.tool
        return out

    def changes(self) -> None:
        from .post import mode
        how, by_id = mode(self.machine, self.r.tool_change), {t.id: t for t in [*self.tools, *self.hand]}
        places, before = {p.setup.id: p.setup for p in self.places}, None
        for n, o in enumerate(self.operations, 1):
            o.n = n
            if o.manual:
                continue
            if before is None or before.tool != o.tool:
                o.change = "atc" if how == "m6" and self.machine.atc else "manual"
                o.change_steps = change_steps(o, before, places[o.setup], by_id[o.tool], self.machine, None, how)
            before = o
        for s in places.values():
            first = next((o for o in self.operations if o.setup == s.id and not o.manual), None)
            if first:
                s.zero = zero_steps(s, by_id[first.tool], self.machine, None, how)


# ---------------------------------------------------------------------------------------------------- words
def _leaves(wall: float, floor: float | None) -> Text:
    """What a roughing leaves, each with its figure. `floor` is None if it takes the floors to size, or there are none."""
    if floor is None or max(wall, floor) == 0:
        return text("{s} mm on the walls", "{s} mm en las paredes", s=wall) if wall else \
            text("the walls at size", "las paredes a medida") if floor is None else \
            text("the walls and the floors at size", "las paredes y los suelos a medida")
    if wall == floor:
        return text("{s} mm on the walls and on the floors", "{s} mm en las paredes y en los suelos", s=wall)
    if wall and floor:
        return text("{s} mm on the walls and {f} mm on the floors", "{s} mm en las paredes y {f} mm en los suelos", s=wall, f=floor)
    return text("{f} mm on the floors and the walls at size", "{f} mm en los suelos y las paredes a medida", f=floor) if floor else \
        text("{s} mm on the walls and the floors at size", "{s} mm en las paredes y los suelos a medida", s=wall)


def _walls(left: float, low: float) -> tuple:
    """(what a finishing pass of the walls does, why then), for what the roughing left on them."""
    if not left:
        return (text("Goes round the walls, which the roughing left at size already, down to {z}.",
                     "Repasa las paredes, que el desbaste ya dejó a medida, hasta {z}.", z=_z(low)),
                text("After the floors: it takes off what the tool bent in the roughing.",
                     "Después de los suelos: quita lo que la herramienta se dobló en el desbaste."))
    return (text("Takes the last {s} mm off the walls and leaves them at size, down to {z}.",
                 "Quita los últimos {s} mm de las paredes y las deja a medida, hasta {z}.", s=left, z=_z(low)),
            text("After the floors: only this thin skin is left, the same everywhere, and so the wall comes out straight.",
                 "Después de los suelos: solo queda esta piel fina, igual en todas partes, y por eso la pared sale recta."))


def _z(v: float) -> str:
    return f"Z = {v + 0.0:.2f}"


def _count(group: list) -> Text:
    sizes = {}
    for h, *_ in group:
        sizes[h.d_mm] = sizes.get(h.d_mm, 0) + 1
    each = [text("{n} × Ø{d}", "{n} × Ø{d}", n=n, d=d) for d, n in sorted(sizes.items())]
    return Text(", ".join(t.en for t in each), ", ".join(t.es for t in each))


def _measure(what: Text, nominal: float | None, with_: Text, plus: float | None = None, minus: float | None = None) -> dict:
    return {"what": what, "nominal_mm": None if nominal is None else round(nominal, 3), "plus_mm": plus, "minus_mm": minus, "with": with_}


def _thread(name: str | None) -> dict | None:
    return next((t for t in cutting.data()["threads"] if t["id"] == name), None)


def _h7(d: float) -> dict | None:
    return next((r for r in cutting.data()["iso286_h7"] if r["over_mm"] < d <= r["to_mm"]), None)


def _where(setup: Setup, x: float, y: float) -> tuple:
    """In words, where on the block a point is."""
    sx, sy = setup.stock_mm[:2]
    i, j = min(int(3 * x / sx), 2) if sx else 1, min(int(3 * y / sy), 2) if sy else 1
    en, es = (("on the left", "", "on the right")[i], ("at the front", "", "at the back")[j]), (
        ("a la izquierda", "", "a la derecha")[i], ("delante", "", "al fondo")[j])
    a, b = (joint.join(w for w in reversed(words) if w) for words, joint in ((en, " and "), (es, " y ")))
    a, b = a or "in the middle", b or "en el centro"
    return a, b


def _touch_z(setup: Setup, tool: Tool, machine: Machine, touch: dict | None) -> list:
    """How Z is set again with the tool that is now in the spindle. All of them begin with «Z:»."""
    if touch is None:
        h = 50.0
        return [text("Z: nothing flat is left on top where this tool can be touched off safely. Use a tool setter; or put a gauge block of "
                     "known height beside the part, on the same surface it rests on: its top is at Z = its height − {sz} (with a {h} mm "
                     "block, Z = {z}).",
                     "Z: arriba no queda nada plano donde tocar con seguridad con esta herramienta. Usa un palpador de herramientas; o pon "
                     "un taco de altura conocida junto a la pieza, sobre lo mismo en que ella apoya: su cara está en Z = su altura − {sz} "
                     "(con un taco de {h} mm, Z = {z}).",
                     sz=setup.stock_mm[2], h=h, z=f"{h - setup.stock_mm[2]:.3f}"),
                text("Z: raise the tool until it is well over the gauge block. The file begins with a fast move: with the block there, the "
                     "tool would run into it.",
                     "Z: sube la herramienta hasta que quede bien por encima del taco. El fichero empieza con un movimiento rápido: con el "
                     "taco ahí, la herramienta chocaría con él."),
                text("Z: take the gauge block away: quite off the table.", "Z: quita el taco: fuera de la mesa.")]
    a, b = _where(setup, touch["x"], touch["y"])
    value, high = f"{touch['z_mm'] + 0.0:.3f}", _supposed(setup, touch)
    value = "0.000" if value == "-0.000" else value
    zero = value == "0.000"
    en, es = _written(touch["z_mm"], high) if high else (value, value)
    note = (" It is the top of the block as it is now.", " Es la cara de arriba del bloque tal como está ahora.") if zero else (
        ", not 0: that face is already cut, and with a 0 there everything would go {d} mm too deep.",
        ", no 0: esa cara ya está cortada, y con un 0 ahí todo iría {d} mm de más hondo.") if touch["z_mm"] < -0.02 else (".", ".")
    end = "." if zero and not high else ""
    note = ("", "") if high else note
    at = {"x": f"{touch['x']:.2f}", "y": f"{touch['y']:.2f}", "a": a, "b": b, "d": -touch["z_mm"], "f": touch["flat_mm"], "v": en, "w": es}
    out = [text("Z: spindle stopped, take the tool over X = {x}, Y = {y} ({a} of the block): there is a flat face there.",
                "Z: con el husillo parado, lleva la herramienta sobre X = {x}, Y = {y} ({b} del bloque): ahí hay una cara plana.", **at)]
    if machine.probe and touch["flat_mm"] >= PLATE:
        out.append(text("Z: put the touch plate there, its clip on the tool, and probe with the thickness of the plate written in your "
                        "sender. The face under the plate is Z = {v}" + end + note[0] + " Take the clip off.",
                        "Z: pon ahí la placa de contacto, la pinza en la herramienta, y sondea con el grosor de la placa escrito en tu "
                        "programa de envío. La cara bajo la placa es Z = {w}" + end + note[1] + " Quita la pinza.", **at))
    else:
        small = ("The flat place is only {f} mm wide, too small for a touch plate: use paper. ",
                 "El sitio plano solo mide {f} mm, poco para una placa de contacto: usa papel. ") if machine.probe else ("", "")
        out.append(text("Z: " + small[0] +
                        "Come down in steps of 0.1 mm, and then of 0.01, until a sheet of paper is pinched. Take the paper out, come down "
                        "the 0.1 mm it measures and there write Z = {v}" + end + note[0],
                        "Z: " + small[1] +
                        "Baja de 0,1 en 0,1 mm, y luego de 0,01 en 0,01, hasta pillar un papel. Saca el papel, baja los 0,1 mm que mide y "
                        "escribe ahí Z = {w}" + end + note[1], **at))
    out.append(text("Z: raise the tool and check: at Z = 5 it has to be {i} {h} mm over that face, never under it.",
                    "Z: sube la herramienta y comprueba: en Z = 5 tiene que quedar {j} {h} mm por encima de esa cara, nunca por debajo.",
                    h=round(5 - touch["z_mm"], 2), i="about" if high else "", j="unos" if high else ""))
    out[-1] = Text(out[-1].en.replace("  ", " "), out[-1].es.replace("  ", " "))
    return out


def _supposed(setup: Setup, touch: dict | None) -> float | None:
    """How high the plan supposes the block, if where its top is depends on that: not if that top is one of the marked faces."""
    return touch.get("measure_mm") if touch and setup.by_height else None


def _written(z: float, high: float) -> tuple:
    """What to write on a raw face that is as high as the block of each one: the sum, and an example."""
    t = text("{z} + (height of the block − {h}). If it is {m} mm high, write Z = {w}.",
             "{z} + (lo que alza el bloque − {h}). Si alza {m} mm, escribe Z = {w}.", z=f"{z + 0.0:.3f}", h=high, m=round(high + 0.4, 3),
             w=f"{z + 0.4:.3f}")
    return t.en, t.es


def _by_table(setup: Setup) -> list:
    en, es = _written(0.0, setup.stock_mm[2]) if setup.by_height else ("0.", "0.")
    return [text("Z: here the tool table rules. With a tool whose length is already in the table (and its offset on), touch the top face, "
                 "and there set Z = {v} The others need nothing.",
                 "Z: aquí manda la tabla de herramientas. Con una herramienta que ya tenga su longitud en la tabla (y su corrector "
                 "puesto), toca la cara de arriba y pon ahí Z = {w} Con las demás no hay que hacer nada.", v=en, w=es)]


def _height(setup: Setup) -> list:
    return [text("Height: measure with a caliper, from what the part rests on to the top, how high the block is now, and write it down. "
                 "The plan counts on {h} mm.",
                 "Altura: mide con un calibre, desde donde apoya la pieza hasta arriba, cuánto alza ahora el bloque, y apúntalo. El plan "
                 "cuenta con {h} mm.", h=setup.stock_mm[2])]


def zero_steps(setup: Setup, tool: Tool, machine: Machine, touch: dict | None, how: str | None = None) -> list:
    """The steps of `setup.zero`, with those of Z put again for this place to touch: before them, how to measure the block if Z depends on
    it. It can be called as many times as needed."""
    how = how or _mode(machine)
    measured = setup.by_height if how == "m6" else _supposed(setup, touch)
    return [*(t for t in setup.zero if not t.en.startswith(("Z:", "Height:"))), *(_height(setup) if measured else []),
            *(_by_table(setup) if how == "m6" else _touch_z(setup, tool, machine, touch))]


def _mode(machine: Machine) -> str:
    from .post import mode
    return mode(machine)


def _tool(tool: Tool) -> tuple:
    names = {"flat": ("{z}-flute flat end mill", "fresa plana de {z} labios"), "o_flute": ("single flute end mill", "fresa de un labio"),
             "ball": ("ball nose end mill", "fresa de bola"), "drill": ("drill", "broca"), "spot": ("spot drill", "broca de puntear"),
             "tap": ("tap", "macho"),
             "chamfer": ("chamfer mill", "fresa de achaflanar"), "face_mill": ("face mill", "plato de planear"),
             "reamer": ("reamer", "escariador")}
    en, es = names[tool.kind]
    t = text("T{n}, {d} mm " + en.format(z=tool.flutes), "T{n}, " + es.format(z=tool.flutes) + " de {d} mm", n=tool.number, d=tool.d_mm)
    return t.en, t.es


def change_steps(op: Operation, previous: Operation | None, setup: Setup, tool: Tool, machine: Machine, touch: dict | None,
                 how: str | None = None) -> list:
    """What to do to put this tool in and set its Z. `touch`: where, from the simulated material (`Operation.touch`); None: nowhere."""
    how = how or _mode(machine)
    en, es = _tool(tool)
    if how == "m6":
        first = text("The file asks for {t} by itself and the changer brings it. Check that it is in its pocket.",
                     "El fichero pide él solo {u} y el cambiador la trae. Comprueba que está en su hueco.", t=en,
                     u=es) if machine.atc else \
            text("The file stops by itself and asks for {t}: put it in and confirm.",
                 "El fichero se para él solo y pide {u}: ponla y confirma.", t=en, u=es)
        return [first, text("Its length has to be measured in the tool table before starting: Z is not touched in the middle of the file.",
                            "Su longitud tiene que estar medida en la tabla de herramientas antes de empezar: a mitad de fichero no se "
                            "toca Z.")]
    out = []
    if previous is not None:
        out.append(text("The file before has ended: the spindle is stopped and the tool is up. Check that it does not turn, and unplug or "
                        "lock the spindle.",
                        "El fichero anterior ha acabado: el husillo está parado y la herramienta arriba. Comprueba que no gira, y "
                        "desenchufa o bloquea el husillo."))
    out.append(text("Clean the collet and put in {t}, sticking out {l} mm. Tighten it well." if tool.stickout_mm else
                    "Clean the collet and put in {t}. Tighten it well.",
                    "Limpia la pinza y pon {u}, que salga {l} mm. Aprieta bien." if tool.stickout_mm else
                    "Limpia la pinza y pon {u}. Aprieta bien.",
                    t=en, u=es, l=tool.stickout_mm))
    if previous is not None and previous.setup == op.setup:
        out.append(text("Do not touch X nor Y: they are still right. Only Z changes, because each tool sticks out a different length.",
                        "No toques X ni Y: siguen valiendo. Solo cambia Z, porque cada herramienta sale distinto."))
        out += _touch_z(setup, tool, machine, touch)
    else:
        out.append(text("Set X, Y and Z as the «zero» of this setup says.", "Pon X, Y y Z como dice el «cero» de este montaje."))
    out.append(text("Load the file of this step and look at its name before pressing start.",
                    "Carga el fichero de este paso y mira su nombre antes de darle a empezar."))
    return out


def plan(features: Features, request: Request, setups: list) -> tuple:
    """([Operation] in order, [Tool] that are used, [Notice] of the whole plan). A setup with nothing to do is taken out of `setups`."""
    return Planner(features, request, setups).run()
