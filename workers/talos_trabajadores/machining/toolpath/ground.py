"""Where a tool may go: the part, the clamps and what is left of the block, as flat regions at each height (setup frame).

At height z the tool is a disc, and it must stay out of everything of the part that is at z or higher: the projection of what
`trim_by_plane` leaves above. Every curve is approximated from outside the part: a path never comes nearer than it should.

The block of the person may be up to `STOCK_OVER` larger than the one of the plan, and the simulator does not know. Here it is taken to be
that much larger where its raw sides still stand (to all sides: which one it is depends on how it was turned over) and, after a flip
(`by_height`), over its raw top."""

from __future__ import annotations

import math

import numpy as np
import shapely
from manifold3d import Manifold
from shapely import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from ..cutting import notice
from ..model import Text
from ..setups import SHEET_THROUGH, STOCK_OVER, lowest

EPS = 1e-3              # what is not higher than this over z is "at z": a floor does not forbid itself
SAGITTA = 0.003         # of the chords that stand for an arc
STRAY = 0.002           # what simplifying may move a path
SLACK = SAGITTA + STRAY + 0.001     # added to every offset, so that both errors stay outside the part (≤ 0.01 mm)
AIR = 1.0               # a rapid stops this far over the material
SIDE_AIR = 0.3          # and has this much free around the tool
SAFE = 5.0              # over the block and the clamps
FIXTURE_GAP = 1.0       # to jaws and clamps
TOUCH = 0.05            # the tool is taken this much narrower to ask if it touches something: the slack of the paths is not a touch
RAW = 0.02              # what is left this near a face of the block has that face still on it
SHAPE = 1e-4            # mm²: less than this is rounding noise
BOARD = 1.0             # into the sacrificial board under the block, where there is one
BREAK = 0.3             # mm the full diameter goes past a through hole; what opens it in a sheet, `SHEET_THROUGH`
ON_BOARD = ("clamps", "tabs", "vacuum")
UPRIGHT = 0.1           # a face is a wall up to this much off the vertical (its normal, up: 5.7°); from there on, a sloped one
ON_EDGE = 0.02          # mm between the outline of the part at a height and the wall it is of
SHORT = 0.3             # mm: less of a wall than this is where a sloped face crosses the line of one, not a wall


def quad(r: float, sagitta: float = SAGITTA) -> int:
    """Segments per quarter of a circle of radius r so that the chords stay within `sagitta`."""
    return max(2, math.ceil(math.pi / 4 / math.acos(max(0.0, 1 - sagitta / max(r, sagitta))))) if r > 0 else 2


def flat(section) -> shapely.Geometry:
    """CrossSection → shapely region."""
    out = []
    for piece in section.decompose():
        rings = [np.asarray(r) for r in piece.to_polygons() if len(r) >= 3]
        if rings:
            area = [abs(Polygon(r).area) for r in rings]
            shell = rings.pop(int(np.argmax(area)))
            out.append(Polygon(shell, rings))
    return shapely.make_valid(unary_union(out)) if out else Polygon()


def polygons(region) -> list:
    return [p for p in shapely.get_parts(region) if p.geom_type == "Polygon" and p.area > SHAPE]


def grow(region, r: float, rough: float = 1.0):
    """The region within r of `region` (r < 0: what is deeper than r inside), with few points: fewer if it may be `rough` times coarser."""
    return region.buffer(r, quad_segs=quad(abs(r), SAGITTA * rough)).simplify(STRAY * rough) if r else region


def opened(region, r: float):
    """Without what is thinner than 2r."""
    return region.buffer(-r, join_style="mitre").buffer(r, join_style="mitre") if not region.is_empty else region


def rings(region) -> list:
    """The outlines of a forbidden region as directed lines with the region on their right: with the spindle clockwise, climb."""
    out = []
    for p in polygons(region):
        p = orient(p, sign=-1.0)
        out += [LineString(p.exterior.coords)] + [LineString(r.coords) for r in p.interiors]
    return out


def disc(x: float, y: float, r: float):
    return Point(x, y).buffer(r, quad_segs=16)


class Ground:
    def __init__(self, op, setup, tool, part: Manifold, stock=None):
        """`stock`: a Manifold, None (the whole block) or anything with `above(z)` → region (the simulator's `seen`)."""
        self.op, self.setup, self.tool, self.part = op, setup, tool, part
        sx, sy, sz = setup.stock_mm
        self.block = shapely.box(-STOCK_OVER, -STOCK_OVER, sx + STOCK_OVER, sy + STOCK_OVER)      # the largest it may be
        self.stock = stock if stock is not None else Manifold.cube((sx, sy, sz)).translate((0, 0, -sz))
        self.r = tool.d_mm / 2
        self.raised = STOCK_OVER if getattr(setup, "by_height", False) and self._top() > -RAW else 0.0
        self.nose = self.r if tool.kind == "ball" else min(tool.corner_radius_mm or 0.0, self.r)  # height at which it has its full width
        self.flat = self.r - self.nose
        self.probe = self.r - TOUCH      # radius that is asked about before going down
        self.safe = max([0.0, *(b[5] for b in setup.keepout)]) + SAFE
        self.bottom = -sz + setup.grip_mm if setup.grip_mm > 0 else -sz - (BOARD if setup.holding in ON_BOARD else 0.0)
        mesh = part.to_mesh64()
        corners = np.asarray(mesh.tri_verts, dtype=np.int64)
        self.tri = np.asarray(mesh.vert_properties)[:, :3][corners] if part.num_tri() else np.zeros((0, 3, 3))
        self.corners, self._walls = corners.reshape(-1, 3), None
        n = np.cross(self.tri[:, 1] - self.tri[:, 0], self.tri[:, 2] - self.tri[:, 0])
        size = np.linalg.norm(n, axis=1)
        self.nz = np.divide(n[:, 2], size, out=np.zeros(len(n)), where=size > 0)
        self.area = size / 2
        self.notices, self._stays = [], []
        self._part, self._stock, self._cuts, self._removed = {}, {}, [], {}
        self._ladder = sorted({0.0, -sz, *(-float(i) for i in range(1, math.ceil(sz))), op.z_top, op.z_bottom, *op.levels, self.raised})

    def pointed(self, slope: float) -> None:
        """The tool ends in a cone, `slope` mm wider to each side per mm of height."""
        self.nose, self.flat = self.r / slope, 0.0

    # ------------------------------------------------------------------------------------------------ regions at a height
    def _above(self, solid, z: float):
        if hasattr(solid, "above"):
            return solid.above(z)
        return flat(solid.trim_by_plane((0.0, 0.0, 1.0), z + EPS).project())

    def part_above(self, z: float):
        key = round(z, 4)
        if key not in self._part:
            self._part[key] = self._above(self.part, z)
        return self._part[key]

    def stock_above(self, z: float):
        key = round(z, 4)
        if key not in self._stock:
            left = self._above(self.stock, min(z, -RAW) if self.raised and z < self.raised - EPS else z)
            self._stock[key] = unary_union([left, *self._beyond(left)])
        return self._stock[key]

    def stock_at(self, z: float):
        """The region where there is something of the block right at height z, whatever there is over it or under it."""
        return self.stock.at(z) if hasattr(self.stock, "at") else flat(self.stock.slice(float(z)))

    def under(self, h: dict, opens: bool = True) -> float:
        """How low the full width of the tool of a through hole should get. `opens`: it is this step that leaves it open."""
        return h["z_bottom"] - (SHEET_THROUGH if opens and self.setup.holding in ON_BOARD else BREAK)

    def limit(self, h: dict, tip: float = 0.0) -> float:
        """How low the tip of the tool of a hole may go: in a vise, between the jaws, lower than anything else (`setups.lowest`). `tip`: how
        much of it is a point, which into the board does not count."""
        if self.setup.grip_mm > 0:
            return lowest(self.setup, h["x"], h["y"], h["d_mm"] / 2)
        return self.bottom - (tip if self.bottom < -self.setup.stock_mm[2] else 0.0)

    def _beyond(self, left) -> list:
        """What a larger block has outside the one of the plan, beside what is left at its raw sides."""
        (sx, sy, _), m, out = self.setup.stock_mm, STOCK_OVER, []
        for k, size, other in ((0, sx, sy), (1, sy, sx)):
            for at, a, b in ((RAW, -m, 2 * RAW), (size - RAW, size - 2 * RAW, size + m)):
                side = LineString([(at, 0), (at, other)] if k == 0 else [(0, at), (other, at)])
                for piece in shapely.get_parts(left.intersection(side)):
                    if piece.length > 0:
                        c, d = piece.bounds[1 - k], piece.bounds[3 - k]
                        c, d = c - (m if c < 2 * RAW else 0), d + (m if d > other - 2 * RAW else 0)
                        out.append(shapely.box(a, c, b, d) if k == 0 else shapely.box(c, a, d, b))
        return out

    def silhouette(self):
        return self.part_above(-1e6)

    def floor(self, z: float):
        """The flat floors of the part at height z that a tool sees from above."""
        t = self.tri[(self.nz > 0.99999) & (np.abs(self.tri[:, :, 2] - z).max(axis=1) < 5 * EPS)]
        if not len(t):
            return Polygon()
        return unary_union(shapely.polygons(t[:, :, :2]).tolist()).buffer(1e-6).difference(self.part_above(z + 5 * EPS))

    def floors(self, low: float, high: float, area: float = 0.5) -> list:
        """Heights of the flat floors with low ≤ z < high, from top to bottom."""
        up = (self.nz > 0.99999) & (self.area > 0)
        z = np.round(self.tri[up][:, :, 2].mean(axis=1), 3)
        out = [float(v) for v in np.unique(z) if low - EPS <= v < high - EPS and self.area[up][z == v].sum() >= area]
        return sorted(out, reverse=True)

    def wall_ends(self, low: float, high: float) -> list:
        """Heights with low < z < high where some vertical wall may end: those of the level edges with the wall over them."""
        t, out = self.tri[(np.abs(self.nz) < 0.02) & (self.area > 0)], {}
        for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            foot = (np.abs(t[:, a, 2] - t[:, b, 2]) < 1e-4) & (t[:, c, 2] > t[:, a, 2] + 1e-4)
            size = np.hypot(*(t[foot, a] - t[foot, b])[:, :2].T)
            for z, length in zip(np.round(t[foot, a, 2], 3).tolist(), size.tolist()):
                out[z] = out.get(z, 0.0) + length
        return sorted((z for z, length in out.items() if length > 0.2 and low + EPS < z < high - EPS), reverse=True)

    def leaning(self, low: float, high: float) -> bool:
        """Whether from above some sloped or curved face is seen between those heights."""
        t = self.tri[(self.nz > UPRIGHT) & (self.nz < 0.99999)]
        return bool(((t[:, :, 2].max(axis=1) > low + EPS) & (t[:, :, 2].min(axis=1) < high - EPS)).any())

    def walls(self, z: float):
        """The outline of the part at height z, only where it is that of a wall: a face that is upright, or nearly, or that goes in below."""
        if self._walls is None:
            self._walls = self._upright()
        lines, tops = self._walls
        edge, some = self.part_above(z).boundary, lines[tops > z + EPS]
        if not len(some):
            return LineString()
        shapely.prepare(edge)
        near = unary_union(shapely.buffer(some[shapely.dwithin(some, edge, ON_EDGE)], ON_EDGE).tolist())
        if edge.length - edge.intersection(near).length < 1e-6:
            return edge
        found = edge.intersection(near)
        found = shapely.line_merge(found) if found.geom_type == "MultiLineString" else found
        return shapely.MultiLineString([p for p in shapely.get_parts(found) if p.geom_type == "LineString" and p.length > SHORT])

    def _upright(self) -> tuple:
        """(the walls seen from above, each triangle a line or a sliver; the height each gets to)."""
        wall = np.abs(self.nz) <= UPRIGHT
        shapes = [shapely.linearrings(self.tri[wall][:, :, :2]), shapely.polygons(self.tri[wall][:, :, :2])]
        tops = [self.tri[wall][:, :, 2].max(axis=1)] * 2
        # and where the part is widest without any wall: the edge between a face seen from above and one seen from below
        ends = np.sort(self.corners[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
        points = np.stack([self.tri, self.tri[:, [1, 2, 0]]], axis=2).reshape(-1, 2, 3)
        _, first, which = np.unique(ends, axis=0, return_index=True, return_inverse=True)
        seen, hidden = np.zeros(len(first), dtype=bool), np.zeros(len(first), dtype=bool)
        nz = np.repeat(self.nz, 3)
        np.logical_or.at(seen, which.ravel(), nz > 0)
        np.logical_or.at(hidden, which.ravel(), nz < -UPRIGHT)
        some = points[first[seen & hidden]]
        shapes.append(shapely.linestrings(some[:, :, :2]))
        tops.append(some[:, :, 2].max(axis=1))
        return np.concatenate(shapes), np.concatenate(tops)

    def fixtures(self, z: float):
        """Where the centre of the tool cannot be because of jaws and clamps."""
        out = []
        for x0, y0, _, x1, y1, top in self.setup.keepout:
            if top + FIXTURE_GAP / 2 > z:
                r = max(self.r, self.tool.shank_d_mm / 2) if self.tool.flute_length_mm and top > z + self.tool.flute_length_mm else self.r
                out.append(shapely.box(x0, y0, x1, y1).buffer(r + FIXTURE_GAP, join_style="mitre"))
        return unary_union(out) if out else Polygon()

    def held_off(self, path: np.ndarray) -> np.ndarray:
        """How much higher the tool would have to be at each point of a path (x, y, z of the tip) because of them. As `fixtures`, each
        point at its own height."""
        out = np.zeros(len(path))
        x, y, z = path.T
        for x0, y0, _, x1, y1, top in self.setup.keepout:
            long = self.tool.flute_length_mm and self.tool.shank_d_mm / 2 > self.r
            r = np.where(top > z + self.tool.flute_length_mm, self.tool.shank_d_mm / 2, self.r) if long else self.r
            r = r + FIXTURE_GAP
            over = (x > x0 - r) & (x < x1 + r) & (y > y0 - r) & (y < y1 + r)
            out = np.maximum(out, np.where(over, top + FIXTURE_GAP / 2 - z, 0.0))
        return out

    def near_part(self, z: float, leave: float):
        """Where the centre cannot be because of the part. Its outline is the finishing path of the walls."""
        out = grow(self.part_above(z - self.op.leave_floor_mm), self.r + leave + SLACK)
        shank, reach = self.tool.shank_d_mm / 2, self.tool.flute_length_mm
        if reach and shank > self.r:
            out = unary_union([out, grow(self.part_above(z + reach), shank + leave + 0.1)])
        return out

    def forbidden(self, z: float, leave: float):
        return unary_union([self.near_part(z, leave), self.fixtures(z)])

    # ------------------------------------------------------------------------------------------------ what is left of the block
    def cut(self, line, z: float) -> None:
        """The tool has gone along `line` at z: that is free now, for this operation."""
        done = [(z + self.nose, self.r)] + ([(z, self.flat)] if self.nose > 0 and self.flat > 0 else [])
        for height, r in done:
            height = round(height, 4)
            self._cuts.append((height, line.buffer(r, quad_segs=quad(r, 0.01))))
            if height not in self._ladder:
                self._ladder = sorted({*self._ladder, height})

    def removed(self, z: float):
        key = round(z, 4)
        known, seen = self._removed.get(key, (Polygon(), 0))
        if seen < len(self._cuts):                           # only what has been cut since it was asked for the last time
            new = [g for h, g in self._cuts[seen:] if h <= key + 1e-6]
            known = unary_union([known, *new]) if new else known
            self._removed[key] = known, len(self._cuts)
        return known

    def material(self, region, z: float):
        """What is left over z inside `region`."""
        left = self.stock_above(z)
        if not left.intersects(region):
            return Polygon()
        return left.intersection(region).difference(self.removed(z))

    def remains(self, region, z: float):
        """As `material`, without what this operation has cut down to where the other setup got, nor what is thinner than a point of the
        grid it is known by."""
        out = self.material(region, z)
        if out.is_empty or not hasattr(self.stock, "ended"):
            return out
        for height in sorted({h for h, _ in self._cuts if h > z}):
            out = out.difference(self.removed(height).intersection(self.stock.ended(height)))
        return opened(out, self.stock.cell / 2)

    def free(self, region, z: float) -> bool:
        return self.material(region, z).area < 0.01

    def height(self, region) -> float:
        """The lowest known height with nothing of the block, or of the clamps, over it in `region`."""
        zs, lo, hi = self._ladder, 0, len(self._ladder) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self.free(region, zs[mid]):
                hi = mid
            else:
                lo = mid + 1
        clamps = [b[5] for b in self.setup.keepout if shapely.box(b[0], b[1], b[3], b[4]).buffer(FIXTURE_GAP).intersects(region)]
        return max([zs[lo], *clamps])

    def highest(self) -> float:
        """Where the material begins. The plan says the height a face was left at; until it is finished it is a little higher."""
        return self._top() + self.raised

    def _top(self) -> float:
        return self.stock.highest() if hasattr(self.stock, "highest") else self.stock.bounding_box()[5]

    def alone(self, region, z: float):
        """`region` without the holes the operation names: they are made by others."""
        own = [disc(h["x"], h["y"], h["d_mm"] / 2 + 0.05) for h in self.op.holes if z < h["z_top"] + self.op.leave_floor_mm - EPS]
        return region.difference(unary_union(own)) if own else region

    # ------------------------------------------------------------------------------------------------ what is said
    def say(self, code: str, level: str, en: str, es: str, at=None, **values) -> None:
        """Once per place, although it is found at several heights."""
        if at is not None and any(n.code == code and n.at and math.dist(n.at[:2], at[:2]) < 1.0 for n in self.notices):
            return
        self.notices.append(notice(code, level, en, es, tuple(round(float(c), 2) for c in at) if at is not None else None, **values))

    def not_reached(self, left, part, z: float, level: str) -> None:
        """Notes what stays because the tool does not fit. `left`: the region; how much: how far from the part its surface is."""
        for p in polygons(opened(left, 0.02)):
            middle = shapely.maximum_inscribed_circle(p, tolerance=0.01)
            points = shapely.points(np.concatenate([np.asarray(p.exterior.segmentize(0.2).coords), np.asarray(middle.coords)[:1]]))
            much = np.full(len(points), middle.length) if part.is_empty else shapely.distance(points, part)
            i = int(np.argmax(much))
            if much[i] > 0.03:
                self._stays.append((float(much[i]), points[i].x, points[i].y, z, level))

    def tell_not_reached(self, limit: int = 8) -> None:
        """One notice per place (the same corner at several heights is one), the worst first. Of roughing, only the worst."""
        places = []
        for much, x, y, z, level in sorted(self._stays, reverse=True):
            if all(math.hypot(x - p[1], y - p[2]) > 1.0 for p in places):
                places.append((much, x, y, z, level))
        if places and places[0][4] == "info":
            limit = 1
        for much, x, y, z, level in places[:limit]:
            self.say("not_reached", level, "The {d} mm tool does not fit here: up to {much} mm of material stays.",
                     "La herramienta de {d} mm no cabe aquí: quedan hasta {much} mm de material.", (x, y, z),
                     d=self.tool.d_mm, much=Text(f"{much:.2f}", f"{much:.2f}".replace(".", ",")))
        if len(places) > limit:
            n = len(places) - limit
            self.say("not_reached", places[limit][4], "And in {n} more places, less than that.", "Y en {n} sitios más, menos que eso.", n=n)
