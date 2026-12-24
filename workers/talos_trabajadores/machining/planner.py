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
- Where Z is touched off is not decided here: `change_steps` and `zero_steps` put it into words when the pipeline knows it.

Ours, and not of a source: the constants below."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path

import numpy as np
import shapely
from shapely import Polygon
from shapely.ops import unary_union

from . import cutting, setups as holding
from .cutting import fail, notice, text
from .model import Features, Hole, Machine, Operation, Request, Setup, Text, Tool
from .toolpath.holes import SPOT

MILLS = ("flat", "o_flute")
EXACT = 0.05                # mm a drill may differ from its hole
TURNS = 1.1                 # a hole is opened in a helix from this many times the tool on
WIDE = 1.7                  # and from this many times on, the roughing does it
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
AIR = 0.15                  # mm between a tool and a wall, which may still have the last pass on it
HOLDER = 34.0               # mm of holder that are supposed if the tool does not say
HIGH = 500.0                # mm: over anything
TAP_OUT = 0.5               # mm of the thread of a tap that stay out of the hole, when its shank does not fit in it
ENOUGH = 1.5                # x its diameter: this much thread is taken as enough for a screw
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


def low_for(tool: Tool) -> float:
    """How deep the foot of a bevel may be: its tool goes up to 1 mm under it."""
    flute = tool.flute_length_mm if tool.flute_length_mm and tool.shank_d_mm > tool.d_mm else math.inf
    return min(tool.stickout_mm - 1 if tool.stickout_mm else math.inf, flute) - 1


def inside(op: Operation, operations: list) -> bool | float:
    """Whether `rough` or `contour_finish` leaves the outline of the part alone. A number: all but its gaps, those that a tool of that
    radius does not get into."""
    return getattr(op, "gaps", 0.0) or "-in-" in op.id


# ---------------------------------------------------------------------------------------------------- one setup
class Place:
    """The part as it is in a setup: heights in its frame."""
    def __init__(self, f: Features, setup: Setup, before: list):
        self.f, self.setup, self.m = f, setup, np.array(setup.matrix)
        self.lo, self.hi = holding.placed(f, setup)
        self.view = holding.view(f, setup.up)
        self.sheet, self.side, self.raw = setup.holding in holding.SHEET, setup.side, setup.side and setup.raw
        self.turned = None if self.side else next((p for p in before if not p.side), None)
        self.outline, self.low, self.around, self.covered = False, None, None, -math.inf
        self.top, self.bottom, sz = float(self.hi[2]), float(self.lo[2]), setup.stock_mm[2]
        self.limit = -sz + setup.grip_mm if setup.grip_mm > 0 else -sz - (1.0 if self.sheet else 0.0)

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

    def opens(self, q: dict) -> bool:
        """Whether there is nothing under a hole, so that a tap may go on past its end: neither its bottom nor, before the part is turned
        over, the rest of the block."""
        return q["through"] and (self.turned is not None or q["z_bottom"] <= 0.05 - self.setup.stock_mm[2])

    def outline_from_above(self):
        """The outline of the part, filled; None if the solid is not known."""
        if self.setup.solid is None:
            return None
        rings = [Polygon(r) for r in holding._there(self.setup.solid, self.setup).project().to_polygons()]
        return unary_union([Polygon(r.exterior).buffer(0) for r in rings if r.exterior.is_ccw])

    def tight_inside(self, d: float) -> tuple | None:
        """(widest tool, mm deep) that all that is open to this face takes, without its round holes nor its outline; None if a tool of
        diameter `d` does."""
        solid, filled = holding._there(self.setup.solid, self.setup), self.outline_from_above().buffer(CORNER)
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
            if up and wide / 2 + round_ > q["d_mm"] / 2 + 0.01 and tip + up < q["z_top"]:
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

    def hole(self, h) -> dict:
        a, b = self.ends(h)
        return {"id": h.id, "x": round(float(a[0]), 4), "y": round(float(a[1]), 4), "z_top": 0.0 if self.raw else round(float(a[2]), 4),
                "z_bottom": round(float(b[2]), 4), "d_mm": h.d_mm, "through": h.bottom == "open"}


def gaps(outline, d: float, within=None) -> float:
    """mm of material that a tool of diameter `d` leaves on the outline, or `within` a region."""
    closed = outline.buffer(d / 2).buffer(-d / 2)
    closed = closed if within is None else closed.intersection(within)
    left = [p for p in shapely.get_parts(closed.difference(outline.buffer(CORNER))) if p.geom_type == "Polygon" and p.area > 0.05]
    return max((float(shapely.distance(shapely.points(np.asarray(p.exterior.segmentize(0.2).coords)), outline).max()) for p in left),
               default=0.0)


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
        self.told, self.missing = set(), []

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
                    "than that, is needed.",
                    "Ninguna herramienta de tu almacén llega tan hondo: hace falta una fresa plana con {l} mm de corte útil, y que salga "
                    "más que eso de la pinza.", l=math.ceil(depth * 2) / 2)

    # ------------------------------------------------------------------------------------------------ one step
    def step(self, place: Place, kind: str, tool: Tool, title, goal, why, z_top: float, z_bottom: float, geometry: dict | None = None,
             name: str | None = None, rank: float | None = None, after=(), notices=(), **more) -> Operation | None:
        """Works out the figures and keeps the step. None if they do not exist for this material or machine."""
        name = name or kind
        k = 1 + sum(o.setup == place.setup.id and o.id.rsplit("-", 1)[0] == f"{place.setup.id}-{name}" for o in self.operations)
        ident = f"{place.setup.id}-{name}-{k}"
        asked = self.overrides.get(ident, {})
        leaves = {n: more[n] for n in ("leave_side_mm", "leave_floor_mm") if n in more}
        editable = {n: {"min": 0.0,
                        "max": 0.5,
                        "step": 0.001 if name ==
                        "bore-fit" else 0.05,
                        "calculated": round(v, 5),
                        "danger_above": None,
                        "danger_below": None} for n, v in leaves.items()}
        fixed = cutting.checked({n: v for n, v in asked.items() if n in editable}, editable)
        more.update(fixed)
        figures = cutting.parameters(kind, tool, self.material, self.machine, self.r.mode, geometry,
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
        for h in sorted(self.f.holes, key=lambda h: h.through):
            able = [p for p in self.places if p.sees(h)]
            mates = [out[o.id] for o in self.f.holes if o.stack and o.stack == h.stack and o.id in out]
            tip = 0.3 * h.d_mm if self.drill_for(h, h.depth_mm) else 0.0
            under = tip + 0.35 if h.bottom == "open" else 0.0                                             # what comes out below

            def whole(p, h=h, under=under) -> bool:
                return p.ends(h)[1][2] - (under if p.setup.grip_mm > 0 else 0) >= p.limit - 0.01

            def worse(p, h=h) -> tuple:
                q = p.hole(h)
                tool = self.maker(h, p, q)
                spotted = tool is None or tool.kind != "drill" or self.spot_for(h, p, q) is not None
                shut = self.turning(h.thread) is not None and not p.opens(q)
                return not whole(p), tool is None and h.d_mm < WIDE * self.widest(), p not in mates, not spotted, shut, round(
                    p.above(q, HOLDER / 2)), self.places.index(p)
            out[h.id] = best = min(able, key=worse, default=None)
            if best is None:
                self.notices.append(notice("hole_not_seen", "warning",
                                           "Hole {name} is slanted, or no setup looks along it: it is not made.",
                                           "El agujero {name} está inclinado, o ningún montaje mira a lo largo de él: no se hace.",
                                           at=tuple(h.position), name=h.id))
            elif not whole(best):
                self.notices.append(notice("hole_not_whole", "warning",
                                           "Hole {name} cannot be made whole from any setup: the jaws are in its way.",
                                           "El agujero {name} no se puede hacer entero desde ningún montaje: las mordazas estorban.",
                                           at=tuple(h.position), name=h.id))
        return out

    def drill_for(self, h, depth: float, place: Place | None = None, q: dict | None = None) -> Tool | None:
        """The drill of its diameter that reaches, and that fits in that place. None if there is none, or nobody publishes figures to drill
        this material."""
        if h.bottom == "flat":
            return None
        able = [t for t in self.tools if t.kind == "drill" and -0.05 <= h.d_mm - t.d_mm <= EXACT and reach(t) >= depth + 0.3 * t.d_mm]
        able = [t for t in able if cutting.parameters("drill", t, self.material, self.machine) is not None]
        able = [t for t in able if place is None or place.fits(t, q, q["z_bottom"] - 0.3 * t.d_mm - 0.4 * (h.bottom == "open"))]
        return min(able, key=lambda t: (abs(h.d_mm - t.d_mm), t.material != "carbide", t.number), default=None)

    def helix_for(self, d: float, place: Place, q: dict) -> Tool | None:
        """The end mill that opens a hole going round."""
        long, below = q["z_top"] - q["z_bottom"], 0.3 if q["through"] and not place.raw else 0.0                    # to come out clean
        able = [t for t in self.mills(long, d / TURNS) if t.shank_d_mm <= t.d_mm or t.flute_length_mm >= long + below]
        return next((t for t in able if place.fits(t, q, q["z_bottom"] - below, (d - t.d_mm) / 2)), None)

    def maker(self, h, place: Place, q: dict) -> Tool | None:
        """What a hole is made with in that place."""
        return (None if h.fit else self.drill_for(h, q["z_top"] - q["z_bottom"], place, q)) or self.helix_for(h.d_mm, place, q)

    def spot_for(self, h, place: Place, q: dict) -> tuple | None:
        """(spot drill, mm of bevel it leaves, how deep it goes) where a hole begins; with the bevel of its thread if there is room."""
        thread = _thread(h.thread) if h.thread and self.data["tapping"]["cutting"] and not place.raw else None
        bevel = round((thread["nominal_mm"] - h.d_mm) / 2 + 0.05, 3) if thread else 0.0
        for t in sorted((t for t in self.tools if t.kind == "spot"), key=lambda t: ((t.tip_angle_deg or 90) != 90, t.number)):
            slope = math.tan(math.radians((t.tip_angle_deg or 90) / 2))
            for wide in dict.fromkeys((bevel, 0.0)):
                tip = q["z_top"] - (h.d_mm / 2 + wide) / slope
                if (wide <= 0 or h.d_mm + 2 * wide <= t.d_mm) and place.fits(t, q, tip):
                    return t, wide, tip
        return None

    def reamer_for(self, h, place: Place, q: dict) -> Tool | None:
        able = [t for t in self.tools if t.kind == "reamer" and abs(t.d_mm - h.d_mm) < 0.005 and reach(t) >= q["z_top"] - q["z_bottom"]]
        return next((t for t in able if place.fits(t, q, q["z_bottom"] - 0.3 * q["through"])
                     and cutting.parameters("ream", t, self.material, self.machine) is not None), None)

    # ------------------------------------------------------------------------------------------------ all of it
    def run(self) -> tuple:
        self.first_words()
        for place in self.places:
            if not place.side:
                self.how_deep(place)
            place.around = holding.around(place.setup, place.low if place.outline else None)
        where = self.assign()
        self.idle(where)
        for place in self.places:
            if place.side and any(p is place for p in where.values()):
                self.holes(place, [h for h in self.f.holes if where[h.id] is place], [], [])
            else:
                self.milled(place, where)
        ordered = []
        for place in self.places:
            ordered += self.in_order([o for o in self.operations if o.setup == place.setup.id], ordered)
        self.operations = ordered
        self.changes()
        self.left_out()
        for ident in self.overrides:
            self.notices.append(notice("change_not_used", "warning",
                                       "Your change to «{name}» is not used: that step is no longer in the plan.",
                                       "Tu cambio en «{name}» no se usa: ese paso ya no está en el plan.", name=ident))
        used = {o.tool for o in self.operations}
        return self.operations, [t for t in [*self.tools, *self.hand] if t.id in used], self.notices

    def idle(self, where: dict) -> None:
        """Takes out of the list of setups those of a side in which nothing can be done, and numbers the others again."""
        def works(p) -> bool:
            made = any(self.maker(h, p, p.hole(h)) for h in self.f.holes if where[h.id] is p)
            return not p.side or made or (not p.raw and not any(q is p for q in where.values()) and len(p.view.floors) > 1)
        kept = [p for p in self.places if works(p)]
        if len(kept) < len(self.places):
            self.places = kept
            self.setups[:] = [p.setup for p in kept]
            holding.number(self.f, self.setups, self.machine)

    def first_words(self) -> None:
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

    # ------------------------------------------------------------------------------------------------ what a mill does
    def how_deep(self, place: Place) -> None:
        """How far down the outline goes in this setup, which floors are made and how far the roughing goes. A floor no tool gets down to is
        left, and said."""
        mills, high = [t for t in self.tools if t.kind in MILLS], place.hi[2] - place.lo[2]
        edge, most = (max((how(t) for t in mills), default=0.0) for how in (reach, deep))
        seen = [h for h in self.f.holes if place.sees(h)]
        place.last_sheet = place.sheet and not any(p.sheet for p in self.places[self.places.index(place) + 1:])
        place.over = 0.0 if place.sheet else place.top                                                   # the height of what is around
        floors = self.floors(place, seen, WIDE * self.widest())
        place.floors = [z for z in floors if place.over - z <= most + 1e-6]
        below, turned = place.bottom - holding.UNDER, place.turned
        if not place.sheet and turned is None:
            place.outline, low = True, max(below, place.limit + (0.05 if below < place.limit else 0.0))
            if edge < place.top - low <= 2 * edge - 1:                                                                 # from both sides
                low = place.top - math.floor(edge)
            place.made = place.top - low                                                                  # of its height
        elif not place.sheet and turned.made < high - 0.01:
            place.outline, low = True, max(place.bottom + turned.made - 0.3, place.limit)
            low = min([low, *place.floors])
        else:
            low = min([place.top, *place.floors])
            if place.last_sheet and self.opens(place, seen):
                low = place.bottom - 0.3
        place.low, place.under = low, min([low, *place.floors])
        gone = [z for z in floors if z not in place.floors]
        if gone:
            place.covered = place.over - math.floor(2 * most) / 2
            place.under = min(place.under, place.covered)
            self.notices.append(notice(
                "floor_too_deep", "warning",
                "In setup {n} there is a floor {l} mm down, and your tools only get {m} mm down: it is left unfinished, at {z}. It takes "
                "an end mill that can stick out {o} mm.",
                "En el montaje {n} hay un suelo a {l} mm de hondo, y tus herramientas solo bajan {m} mm: se queda sin acabar, en {z}. Hace "
                "falta una fresa que pueda salir {o} mm.", n=place.setup.n, l=round(place.over - min(gone), 2),
                m=round(place.over - place.covered, 1), z=_z(place.covered), o=math.ceil(place.over - min(gone) + 1)))

    def milled(self, place: Place, where: dict) -> None:
        """A setup that takes material off: outline, floors, walls and its holes."""
        f, view, setup, high = self.f, place.view, place.setup, place.hi[2] - place.lo[2]
        seen = [h for h in f.holes if place.sees(h)]
        mine = [h for h in seen if where[h.id] is place]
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
        done, leave, name = [], self.leave, "rough" if outline else "rough-in"
        side = {"leave_side_mm": leave, "leave_floor_mm": leave if self.final else 0.0}
        if not place.sheet and place.top < -0.05:
            facing = max((t for t in self.tools if t.kind == "face_mill"), key=lambda t: t.d_mm, default=rough)
            done.append(self.step(
                place, "face", facing, text("Face the top", "Planear la cara de arriba"),
                text("Takes {h} mm off the whole top, down to {z}. From here on, this face is the reference.",
                     "Quita {h} mm de toda la cara de arriba, hasta {z}. Desde aquí, esta cara es la referencia.", h=-place.top,
                     z=_z(place.top)),
                text("First, because everything else is measured from this face, and a raw one is neither flat nor at its height.",
                     "Lo primero, porque todo lo demás se mide desde esta cara, y en bruto ni es plana ni está a su altura."),
                0.0, place.top, entry="outside", leave_floor_mm=side["leave_floor_mm"]))
        if work or under < place.top - 0.01 or (place.sheet and place.top < -0.05):
            top = 0.0 if place.sheet else place.top
            skip = [place.hole(h) for h in own if not (h.fit and h.d_mm >= WIDE * rough.d_mm)]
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
            goal = text("Takes off what is over the part and around it, down to {z}, and leaves {s} mm on the walls{more}.",
                        "Quita lo que hay por encima de la pieza y alrededor, hasta {z}, y deja {s} mm en las paredes{mas}.", z=_z(under),
                        s=leave,
                        more=" and on the floors" if self.final else "", mas=" y en los suelos" if self.final else "") if outline else \
                text("Opens what goes down from this face, to {z}, and leaves {s} mm on the walls.",
                     "Abre lo que baja desde esta cara, hasta {z}, y deja {s} mm en las paredes.", z=_z(under), s=leave)
            done.append(self.step(
                place, "rough", rough, text("Rough with the {d} mm tool", "Desbastar con la herramienta de {d} mm", d=rough.d_mm), goal,
                text("With the widest tool that reaches: it bends least and takes material off soonest. The good surface is left for "
                     "later.",
                     "Con la herramienta más gruesa que llega: es la que menos se dobla y antes acaba. La superficie buena se deja para "
                     "luego."),
                top, under, entry="helix", name=name, after=done[-1:], holes=skip, notices=more, **side))
            if small.d_mm < rough.d_mm - 0.01:
                done.append(self.step(
                    place, "rough", small, text("Rough the corners with the {d} mm tool",
                                                "Desbastar los rincones con la herramienta de {d} mm", d=small.d_mm),
                    text("Takes off what the {d} mm tool could not reach: narrow places and corners.",
                         "Quita lo que la de {d} mm no pudo alcanzar: sitios estrechos y rincones.", d=rough.d_mm),
                    text("Before finishing, so that the thin tool never finds a corner full of material.",
                         "Antes de acabar, para que la herramienta fina no se encuentre nunca un rincón lleno de material."),
                    top, foot if small is fine else min(floors), entry="helix", name=name if small is fine else "rough-in", rank=2,
                    after=done[-1:], holes=skip, **side))
        base = done[-1:]
        if self.final and done:
            flat_top = any(abs(place.z(v["z"]) - place.top) < 0.02 and v["area_mm2"] > 1.0 for v in view.floors)
            levels = [place.top, *floors] if place.top < -0.05 and flat_top else floors
            if levels:
                wide = not floors or over - min(floors) > deep(small) + 1e-6             # only the top: no corner to get into
                done.append(self.step(
                    place, "floor_finish", rough if wide else small, text("Finish the flat faces", "Acabar las caras planas"),
                    text("Leaves at size the flat faces at {z}.", "Deja a medida las caras planas a {z}.",
                         z=", ".join(_z(v) for v in levels)),
                    text("After roughing, with the little that was left: the tool hardly bends. Before the walls, so that their foot comes "
                         "out clean.",
                         "Después del desbaste, con lo poco que se dejó: la herramienta apenas se dobla. Antes que las paredes, para que "
                         "su pie salga limpio."),
                    max(levels) + leave, min(levels), {"ap_mm": leave}, levels=[round(v, 4) for v in levels], entry="helix",
                    after=done[:1] if wide else base, leave_side_mm=leave, quality=self.heights(place, levels, high)))
        flat = done[:]
        behind = [h for h in seen if h not in own and h.stack and any(o.stack == h.stack and o.d_mm > h.d_mm for o in own)]
        if outline or self.walls(place, seen, [*own, *behind], low < place.bottom):
            skip = [place.hole(h) for h in own]
            for tool, bottom in ((fine, foot), (small, min(floors, default=low)))[:1 + (small is not fine)]:
                bottom = max(min(bottom, under), place.top - reach(tool)) if under < bottom and tool is fine else \
                    max(bottom, over - reach(tool))
                short = bottom - under if tool is fine and small is fine and not self.curved(place) else 0.0
                done.append(self.step(
                    place, "contour_finish", tool,
                    text("Finish the walls", "Acabar las paredes") if tool is fine else text("Finish the corners", "Acabar las esquinas"),
                    text("Takes the last {s} mm off the walls and leaves them at size, down to {z}.",
                         "Quita los últimos {s} mm de las paredes y las deja a medida, hasta {z}.", s=leave, z=_z(bottom)),
                    text("After the floors: only this thin skin is left, the same everywhere, and so the wall comes out straight.",
                         "Después de los suelos: solo queda esta piel fina, igual en todas partes, y por eso la pared sale recta."),
                    0.0 if place.sheet else place.top, bottom, {"ae_mm": leave},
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

    def widest(self) -> float:
        return max((t.d_mm for t in self.tools if t.kind in MILLS), default=0.0)

    def floors(self, place: Place, seen: list, narrow: float) -> list:
        """Heights of the flat floors under the top, but for the bottoms of the holes narrower than that."""
        out = []
        for v in place.view.floors:
            z, area = place.z(v["z"]), v["area_mm2"]
            for h in seen:
                _, b = place.ends(h)
                if h.bottom == "flat" and abs(b[2] - z) < 0.02 and h.d_mm < narrow:
                    inner = max((o.d_mm for o in self.f.holes if o.stack and o.stack == h.stack and o.d_mm < h.d_mm), default=0.0)
                    area -= math.pi / 4 * (h.d_mm ** 2 - inner ** 2)
            if place.limit - 0.01 <= z < place.top - 0.01 and area > 1.0:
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
                drilled.setdefault(tool.id, []).append((h, q))
            else:
                bored.setdefault((h.d_mm, name, tool.id), []).append((h, {**q, "through": q["through"] and not place.raw}))
        spotted, alone = self.spots(place, [x for group in drilled.values() for x in group], before)
        for ident, group in sorted(drilled.items(), key=lambda g: number[g[0]]):
            tool = next(t for t in self.tools if t.id == ident)
            for slow in (False, True):
                some = [(h, q) for h, q in group if (h.id in alone) == slow]
                if some:
                    out.append(self.drill(place, tool, some, spotted, before, slow))
        for (d, fit, ident), group in sorted(bored.items(), key=lambda g: (g[0][0], str(g[0][1]), number[g[0][2]])):
            out += self.bored(place, next(t for t in self.tools if t.id == ident), d, fit, group, before, heavy)
        made = {q["id"] for o in out if o for q in o.holes}
        self.threads(place, [(h, place.hole(h)) for h in own if h.thread and h.id in made], [o for o in out if o])

    def left_out(self) -> None:
        """The holes nothing gets to: what it would take, or by hand."""
        by, drilled = {}, any(row and row["f_mm_rev"] for row in self.data["drilling"].values())
        for place, h, q in self.missing:
            milled, long = h.bottom == "flat" or bool(h.fit) or not drilled, q["z_top"] - q["z_bottom"]
            point = 0.0 if milled else 0.3 * h.d_mm + 0.4 * (h.bottom == "open")
            out = long + point + place.above(q, HOLDER / 2 + AIR) + 1
            by.setdefault((h.d_mm, milled, math.ceil(2 * (long + point)) / 2, math.ceil(out)), []).append(h)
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
        threads = sorted({h.thread for h, _ in group if h.thread})
        right = all(h.bottom == "open" for h, _ in group)
        goal = text("Drills them right through, {l} mm.", "Los taladra de lado a lado, {l} mm.", l=depth) if right else \
            text("Drills them {l} mm deep.", "Los taladra a {l} mm de fondo.", l=depth)
        if place.raw:
            goal = text("In through the raw face, {l} mm deep: what is left around them is cut afterwards.",
                        "Entra por la cara en bruto, a {l} mm de fondo: lo que queda alrededor se corta después.", l=depth)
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
        return self.step(place, "drill", tool, text("Drill {what}", "Taladrar {what}", what=_count(group)), goal, why,
                         max(q["z_top"] for _, q in group), min(q["z_bottom"] for _, q in group),
                         {"depth_mm": depth, "alone": alone},
                         holes=[q for _, q in group],
                         entry="plunge", after=[*{id(o): o for o in (spotted.get(h.id) for h, _ in group) if o}.values(), *before],
                         notices=said,
                         quality=[_measure(text("Diameter of the holes", "Diámetro de los agujeros"), group[0][0].d_mm,
                                           text("the shank of a drill of that size, or its screw",
                                                "el mango de una broca de esa medida, o su tornillo"))]
                         if self.final else [])

    def bored(self, place: Place, tool: Tool, d: float, fit: str | None, group: list, before: list, heavy: list) -> list:
        """Opened in a helix. With a fit, first with something left, and at size at the end: with a reamer, or with the same tool."""
        depth = max(q["z_top"] - q["z_bottom"] for _, q in group)
        holes, top, low = [q for _, q in group], max(q["z_top"] for _, q in group), min(q["z_bottom"] for _, q in group)
        what, geometry, out = _count(group), {"d_mm": d, "depth_mm": depth}, []
        more = [self.chips(depth, tool)] if depth > 3 * tool.d_mm else []
        if fit is None or fit == "behind":
            why = text("Behind the seat, with the tool that is going to finish it: both come out in line.",
                       "Detrás del alojamiento, con la herramienta que lo va a acabar: salen los dos en línea.") if fit else \
                text("In a helix, because there is no drill of this size, or its bottom is flat.",
                     "En hélice, porque no hay broca de esta medida, o porque su fondo es plano.")
            return [self.step(place, "bore", tool, text("Open {what} in a helix", "Abrir {what} en hélice", what=what),
                              text("Goes round and down until the hole is at size.",
                                   "Baja dando vueltas hasta dejar el agujero a medida."), why,
                              top, low, {**geometry, **({"ae_mm": self.leave} if fit else {})}, holes=holes, entry="helix", after=before,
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
        if d < WIDE * tool.d_mm or place.side:                                                           # the roughing did not open it
            out.append(self.step(
                place, "bore", tool, text("Open {what}, leaving a little", "Abrir {what}, dejando un poco", what=what),
                text("Goes round and down, and leaves {s} mm on the wall for the last pass.",
                     "Baja dando vueltas, y deja {s} mm en la pared para la última pasada.", s=self.leave),
                text("The heavy cutting is done first: the last pass, with hardly any material, is what gives the size.",
                     "Lo que arranca más material va antes: la última pasada, casi sin material, es la que da la medida."),
                top, low, geometry, holes=holes, entry="helix", leave_side_mm=self.leave,
                after=before, notices=more))
        measure = [_measure(text("Diameter of the hole", "Diámetro del agujero"), d,
                            text("bore gauge or inside micrometer; if you have none, the bearing or the pin that goes in it",
                                 "alesómetro o micrómetro de interiores; si no tienes, el rodamiento o el pasador que va dentro"), plus,
                                 0.0 if plus else None)]
        heavy = [*heavy, *out]
        if reamer:
            out.append(self.step(place, "ream", reamer, text("Ream {what} {name}", "Escariar {what} {name}", what=what, name=fit),
                                 text("The reamer takes the last {s} mm off and leaves the size it has itself.",
                                      "El escariador quita los últimos {s} mm y deja la medida que él mismo tiene.", s=self.leave),
                                 text("At the end, with nothing heavy left that could move the part.",
                                      "Al final, sin nada pesado pendiente que pueda mover la pieza."),
                                 top, low, holes=holes, entry="plunge", after=heavy, quality=measure))
            return out
        if plus:                        # the size asked for is the most it may have, and what is left on the walls brings it to the middle
            holes = [{**q, "d_mm": round(d + plus, 4)} for q in holes]
        o = self.step(
            place, "bore", tool, text("Finish {what} {name}", "Acabar {what} {name}", what=what, name=fit),
            text("The last {s} mm, in a helix, to the middle of what the fit allows: {d} mm, from 0 to +{p}.",
                 "Los últimos {s} mm, en hélice, al centro de lo que permite el ajuste: {d} mm, de 0 a +{p}.", s=self.leave, d=d,
                 p=plus) if plus else
            text("The last {s} mm, in a helix.", "Los últimos {s} mm, en hélice.", s=self.leave),
            text("At the end of the setup, with the part cold and nothing heavy left to cut: it is the measure that matters most.",
                 "Al final del montaje, con la pieza fría y sin nada pesado por cortar: es la medida que más importa."),
            top, low, {**geometry, "ae_mm": self.leave}, name="bore-fit", rank=11, holes=holes, entry="helix",
            leave_side_mm=round((plus or 0.0) / 4, 5), after=heavy,
            quality=measure, notices=[notice(
                "measure_before_unloading", "warning",
                "Measure it before letting go of the part. Tight: run this same step again, which takes off what the tool bent; if it is "
                "still tight, lower «{en_}» in this step and make the plan again: with 0 it goes to the most the fit allows. Large: there "
                "is no way back.",
                "Mídelo antes de soltar la pieza. Si queda justo: repite este mismo paso, que quita lo que la herramienta se dobló; si "
                "sigue justo, baja «{es_}» en este paso y vuelve a hacer el plan: con 0 llega al máximo del ajuste. Si queda grande, no "
                "tiene arreglo.",
                en_=cutting.NAME["leave_side_mm"][0], es_=cutting.NAME["leave_side_mm"][1])])
        o.sources += [i for i in cutting.ids(table["source"]) if i not in o.sources] if table else []
        out.append(o)
        return out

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
            low, full = q["z_bottom"] - 0.3 * q["through"], q["z_top"] - q["z_bottom"]
            for wide, up, room in self.over_tap(tap, turned):
                if wide / 2 > q["d_mm"] / 2 - 0.05:
                    low = max(low, q["z_top"] + place.above(q, wide / 2 + AIR) + room - up)
            if low > q["z_bottom"] - 0.3 * q["through"] + 1e-6:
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
            return []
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
                           l=max(q["z_top"] - q["z_bottom"] for q in holes)),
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
        low = max(place.bottom - THROUGH, -reach(fine)) if fine else 0.0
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
        depth = place.setup.stock_mm[2] + THROUGH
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
                  text("Goes round the outline down to {z}, just into the board, and leaves {n} tabs of {w} × {h} mm that hold the part.",
                       "Rodea el contorno hasta {z}, entrando apenas en el tablero, y deja {n} puentes de {w} × {h} mm que sujetan la "
                       "pieza.", z=_z(-depth),
                       n=tabs["count"], w=tabs["width_mm"], h=tabs["height_mm"]) if tabs else
                  text("Goes round the outline down to {z}, just into the board.",
                       "Rodea el contorno hasta {z}, entrando apenas en el tablero.", z=_z(-depth)),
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
