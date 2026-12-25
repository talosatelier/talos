"""Removes material with the moves of each operation and says what goes wrong. It watches over `toolpath/`, and shares no geometry with it.

**How.** For each setup, a grid of heights: at each point, how high the material still is, seen from the spindle. A tool that only comes
from above cannot tell a column with a hollow under it from a full one, so nothing is lost. The solid that is left is what all the
setups together leave: the block, cut by the heights of each one. All the grids are laid on the same lines of the part, so that a flip
finds the same points.

**Error.** The heights are exact at each point (the tool is a formula, not a stamp); what the grid does not see is what happens between
points. That is why the walls of the part have witnesses, points of their own whatever the size of the grid: 0.03 mm inside each wall,
to notice a tool that goes in, and 0.05 and 0.15 mm outside, to notice what is left. So a cut into the part is seen from 0.03 mm
sideways and 0.02 mm in depth; material left on a wall, from 0.05 mm; anywhere else, from the size of the grid.

**The plan, against the real cut.** How deep each pass cuts is measured on the material there is, and compared with `ap_mm` (what is only
the skin of a wall does not count); how steeply a mill goes down, with `ramp_deg`; how fast it cuts, with `feed_mm_min`; how far a drill
goes in before it comes out, with `peck_mm`; how thick a chip a finishing pass takes off, with `ap_mm` by `ae_mm` and with a slot of its
tool. At the end (`holes`), whether what has to go right through does, and whether what has a fit is within its limits. And at the beginning
of each setup and after each step that cuts, whether the jaws and the clamps still have something to hold, and whether a piece is loose;
and once the part is cut out of its sheet, whether its tabs hold it, and from both sides. How hard they hold is not known.

**Not simulated:** bending, vibration, temperature, wear, chips, or how fast the machine really speeds up. The nut that holds the tool
is taken as a cylinder of `holder_d_mm`, or of `HOLDER_D` mm if the tool does not say it."""

from __future__ import annotations

import math

import numpy as np
import shapely
from manifold3d import Manifold, Mesh64
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .cutting import NAME, data, text
from .model import Check, Text
from .setups import lowest

SIDE = 0.02             # mm a tool may be inside a wall: the mesh of a curved wall is that far from it at most, and some
DEPTH = 0.02            # mm it may be under a floor
INSIDE = 0.03           # where the witnesses of a cut into the wall are
OUTSIDE = (0.05, 0.15)  # and those of what is left on it
SPACING = 0.4           # between witnesses along a wall: a tool 3 mm wide that goes 0.03 mm in touches 0.6 mm of it
GRAZE = 0.03            # a tool that goes up along a wall it has just cut does not hit it
CHORD = 0.002           # of the arcs
COARSE = 4              # chords in one, for the shank and the holder: 0.03 mm off the arc
HOLDER_D = 34.0         # supposed when the tool does not say it: about an ER20 nut
BOARD = 1.05            # mm the full width of a tool may go into the board under the block, where there is one
ON_BOARD = ("clamps", "tabs", "vacuum")
POINTS = 250_000        # about the size of the grid
LINE = 0.381966         # the lines of the grid are at (n + LINE)·cell: never on a round number
SMALL = 0.1             # mm left over that are not worth a warning
BEND = 30.0             # degrees two edges may turn and still be the same wall
POINTED = ("drill", "spot", "chamfer", "ball")
TOUCH_ROOM = 1.0        # mm flat around the tool where Z is touched off
FLAT = 0.005            # mm two points may differ and still be the same flat
NEAR = 4.0              # mm around what is told of a place that belong to it
MILLS = ("flat", "o_flute", "ball", "face_mill")
OPENS = ("face", "rough", "cutout", "bore")            # the steps that open their own way in the block; of `bore`, not the ones that
LAST = 0.49             # only take the skin off the wall: a width of cut under this, of the diameter. The others open half of it (`cutting`)
OWN = ("spot", "drill", "bore", "ream", "tap")         # the steps of the holes, which in a vise may go down between the jaws
PLUNGE = 0.35           # mm a mill may go straight down into material, or by a slope steeper than the ramp of the plan
RAMP, STEEPER = 3.0, 2.0        # degrees: the ramp, if the operation does not say it; and how much steeper is still that ramp
CORE = 0.8              # of the radius: beyond it, what a mill has under it as it goes down is a cut from the side
PILOT = 0.6             # of the radius: a tap or a reamer needs the hole made at least up to there
DEEPER = 0.25           # a pass may be this much deeper than the depth of cut of the plan, and 0.02 mm, without a word
SKIN = 0.4              # mm: of something narrower than this it does not matter how deep it is cut: it is the skin of a wall
WIDE = 8.0, 20.0        # times its depth by its width of cut that a pass over what others left may take off at once: more, a word; and much
                        # more, or over what the tool takes in a slot, an error. In a corner it is over once: 7.2 at the most, and half a slot,
                        # in the 30 plans of the catalogue
WIDE_BEVEL = 2.0, 4.0   # and the same of a bevel, which goes in passes as wide as is published: ours
BEVEL, UNDER_EDGE = 0.08, 1.0          # that width, of the diameter (Haas, for its chamfer mills); and mm the tip of the tool goes under the edge
TOO_DEEP = 2.0          # times that depth: an error, if it is also a tenth of the tool more: a finishing pass takes tenths of a millimetre
GONE = -1e6             # height of a column with nothing
REACHES = 0.3           # mm between a jaw or a clamp and the material, and it still holds it: they are closed until they touch
HOLDS = 2.0             # mm² a jaw has to touch to hold something; `setups` is who says whether that is enough
UNDER_CLAMP = 0.25      # of the foot of a clamp there has to be material under
FOIL = 0.05             # mm: what is thinner than this does not hold two pieces together
TAB = 1.2               # mm of the outline, by the height of the tabs, that one has to be joined to, to hold the part: ours
AROUND = 0.1            # of the size of the part that its middle may be outside what its tabs embrace, and they are not all on one side
CRUMB = 10.0            # mm³: a loose piece smaller than this is one more chip
PART = 0.1              # of the volume of the part that a piece has, and it is the part
FASTER = 1.05           # times the feed of the step that a move may go at: the figures are rounded
PECK = 0.02             # mm a drill may go in over what the step says
OPEN = 0.5              # of the radius of a hole: with nothing left within it, it is open
ROUND = 0.001           # mm a hole may be over the most its fit allows: the moves are rounded, and so is the fit


# ---------------------------------------------------------------------------------------------------- the part, as heights
class Surface:
    """The upper surface of a mesh, at any point; and the length of material on the vertical through it."""
    def __init__(self, solid: Manifold, matrix: np.ndarray):
        mesh = solid.to_mesh64()
        v = np.asarray(mesh.vert_properties)[:, :3] @ matrix[:3, :3].T + matrix[:3, 3]
        self.t = v[np.asarray(mesh.tri_verts, dtype=np.int64)]
        n = np.cross(self.t[:, 1] - self.t[:, 0], self.t[:, 2] - self.t[:, 0])
        self.size = np.linalg.norm(n, axis=1)
        self.n = np.divide(n, self.size[:, None], out=np.zeros_like(n), where=self.size[:, None] > 1e-14)
        self.lying = np.flatnonzero(np.abs(n[:, 2]) > 1e-9)
        self.tree = shapely.STRtree(shapely.box(*self.t[self.lying][:, :, :2].min(axis=1).T, *self.t[self.lying][:, :, :2].max(axis=1).T))

    def _z(self, tri: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        n, a = self.n[tri], self.t[tri, 0]
        return a[:, 2] - (n[:, 0] * (x - a[:, 0]) + n[:, 1] * (y - a[:, 1])) / n[:, 2]

    def on_grid(self, xs: np.ndarray, ys: np.ndarray) -> tuple:
        """(upper surface, lower surface, length of material) at each point; GONE, −GONE and 0 where there is nothing."""
        cell, t = xs[1] - xs[0], self.t[self.lying]
        lo = np.clip(np.ceil((t[:, :, 1].min(axis=1) - ys[0]) / cell).astype(int), 0, len(ys))
        hi = np.clip(np.floor((t[:, :, 1].max(axis=1) - ys[0]) / cell).astype(int) + 1, 0, len(ys))
        tri, row = spread(lo, hi)
        y, left, right = ys[row], np.full(len(tri), np.inf), np.full(len(tri), -np.inf)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            p, q = t[tri, a], t[tri, b]
            crosses = (p[:, 1] <= y) != (q[:, 1] <= y)
            x = p[:, 0] + (q[:, 0] - p[:, 0]) * np.divide(y - p[:, 1], q[:, 1] - p[:, 1], out=np.zeros(len(tri)), where=crosses)
            left, right = np.where(crosses, np.minimum(left, x), left), np.where(crosses, np.maximum(right, x), right)
        there = left < right
        tri, row, left, right = tri[there], row[there], left[there], right[there]
        k, col = spread(np.clip(np.ceil((left - xs[0]) / cell).astype(int), 0, len(xs)),
                        np.clip(np.ceil((right - xs[0]) / cell).astype(int), 0, len(xs)))
        tri, row = self.lying[tri[k]], row[k]
        z, at = self._z(tri, xs[col], ys[row]), row * len(xs) + col
        shape, size = (len(ys), len(xs)), len(xs) * len(ys)
        top, bottom, length = np.full(size, GONE), np.full(size, -GONE), np.zeros(size)
        np.maximum.at(top, at, z)
        np.minimum.at(bottom, at, z)
        np.add.at(length, at, np.sign(self.n[tri, 2]) * z)
        return top.reshape(shape), bottom.reshape(shape), length.reshape(shape)

    def at(self, xy: np.ndarray, side: int = 1) -> np.ndarray:
        """The upper surface at some points; with side −1, the lower one."""
        out = np.full(len(xy), GONE * side)
        if len(xy):
            p, k = self.tree.query(shapely.points(xy))
            tri, q = self.lying[k], xy[p]
            t, inside = self.t[tri][:, :, :2], np.ones(len(p), dtype=bool)
            turn = np.sign(self.n[tri, 2])
            for a, b in ((0, 1), (1, 2), (2, 0)):
                d, r = t[:, b] - t[:, a], q - t[:, a]
                inside &= (d[:, 0] * r[:, 1] - d[:, 1] * r[:, 0]) * turn >= -1e-9
            (np.maximum if side > 0 else np.minimum).at(out, p[inside], self._z(tri[inside], q[inside, 0], q[inside, 1]))
        return out

    def rims(self, side: int) -> tuple:
        """The edges where the upper surface falls (side −1: the lower one rises): (points along them, unit vector in XY into the part,
        ends of the edge of each point)."""
        ends = np.unique(np.round(self.t.reshape(-1, 3), 5), axis=0, return_inverse=True)[1].reshape(-1, 3)
        pairs, face, corner = [], [], []
        for k in range(3):
            pairs.append(np.sort(ends[:, [k, (k + 1) % 3]], axis=1))
            face.append(np.arange(len(self.t)))
            corner.append(np.full(len(self.t), k))
        pairs, face, corner = np.concatenate(pairs), np.concatenate(face), np.concatenate(corner)
        order = np.lexsort((pairs[:, 1], pairs[:, 0]))
        pairs, face, corner = pairs[order], face[order], corner[order]
        twice = np.flatnonzero((np.diff(pairs, axis=0) == 0).all(axis=1))
        up = self.n[:, 2] * side > 0.02
        out, inward, edge = [], [], []
        for i, j in ((twice, twice + 1), (twice + 1, twice)):
            rim = up[face[i]] & ~up[face[j]]
            f, k = face[i][rim], corner[i][rim]
            a, b, c = self.t[f, k], self.t[f, (k + 1) % 3], self.t[f, (k + 2) % 3]
            d = (b - a)[:, :2]
            size = np.hypot(d[:, 0], d[:, 1])
            ok = size > 1e-6
            a, b, c, d, size = a[ok], b[ok], c[ok], d[ok], size[ok]
            normal = np.column_stack([-d[:, 1], d[:, 0]]) / size[:, None]
            normal *= np.sign((normal * (c - a)[:, :2]).sum(axis=1))[:, None]
            middle = (a + b) / 2
            beyond = self.at(middle[:, :2] - normal * OUTSIDE[0], side)
            falls = (middle[:, 2] - beyond) * side > DEPTH              # and not the foot of a wall that goes on
            a, b, size, normal = a[falls], b[falls], size[falls], normal[falls]
            n = np.maximum(2, np.ceil(size / SPACING).astype(int) + 1)
            e, step = spread(np.zeros(len(n), dtype=int), n)
            share = (step / (n[e] - 1) * (1 - 2 * np.minimum(0.45, INSIDE / size[e])) + np.minimum(0.45, INSIDE / size[e]))[:, None]
            out.append((a[e] + (b - a)[e] * share)[:, :2])
            inward.append(normal[e])
            edge.append(np.stack([a, b], axis=1)[e, :, :2])
        return np.concatenate(out), np.concatenate(inward), np.concatenate(edge)


def walls(edges: np.ndarray) -> np.ndarray:
    """A number for each edge (n × 2 × 2): the same for those that go on from one another without a corner, which are one wall."""
    turn = edges[:, 1] - edges[:, 0]
    turn = np.degrees(np.arctan2(turn[:, 1], turn[:, 0])) % 180
    _, ends = np.unique(np.round(edges.reshape(-1, 2), 3), axis=0, return_inverse=True)
    order = np.argsort(ends.ravel(), kind="stable")
    ends, who = ends.ravel()[order], order // 2
    first, second = [], []
    for skip in range(1, 5):                                 # at a corner of the mesh few edges of the rim meet
        same = np.flatnonzero(ends[skip:] == ends[:-skip])
        i, j = who[same], who[same + skip]
        bend = np.abs(turn[i] - turn[j])
        on = np.minimum(bend, 180 - bend) < BEND
        first.append(i[on])
        second.append(j[on])
    first, second = np.concatenate(first), np.concatenate(second)
    return connected_components(coo_matrix((np.ones(len(first)), (first, second)), shape=(len(edges),) * 2), directed=False)[1]


def spread(lo: np.ndarray, hi: np.ndarray) -> tuple:
    """(i, v) for each v in range(lo[i], hi[i])."""
    n = np.maximum(hi - lo, 0)
    i = np.repeat(np.arange(len(n)), n)
    return i, np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + lo[i]


# ---------------------------------------------------------------------------------------------------- the tool and its moves
class Shape:
    """How high the tool is over its tip at each distance from its axis: flat, cone or round corner; and its full radius."""
    def __init__(self, tool, r: float | None = None):
        self.r = tool.d_mm / 2 if r is None else r
        self.cone, self.nose = 0.0, 0.0
        if tool.kind in ("drill", "spot", "chamfer") and r is None:
            angle = tool.tip_angle_deg or (118.0 if tool.kind == "drill" else 90.0)
            self.cone = 1 / math.tan(math.radians(angle / 2))
        elif r is None:
            self.nose = self.r if tool.kind == "ball" else min(tool.corner_radius_mm or 0.0, self.r)
        self.full = self.r * self.cone + self.nose          # height over the tip at which it is at its widest

    def up(self, d):
        if self.cone:
            return d * self.cone
        if self.nose:
            e = np.maximum(d - (self.r - self.nose), 0)
            return self.nose - np.sqrt(np.maximum(self.nose ** 2 - e ** 2, 0))
        return 0.0

    def lowest(self, px, py, a, b):
        """How low the tool gets at the points while it goes from a to b (inf where it does not get to). Everything broadcasts."""
        ax, ay, az = a[..., 0], a[..., 1], a[..., 2]
        dx, dy, dz = b[..., 0] - ax, b[..., 1] - ay, b[..., 2] - az
        length = np.sqrt(dx * dx + dy * dy)
        safe = np.where(length > 1e-9, length, 1.0)
        ux, uy = dx / safe, dy / safe
        rx, ry = px - ax, py - ay
        s = rx * ux + ry * uy
        e2 = np.maximum(rx * rx + ry * ry - s * s, 0)
        half = np.sqrt(np.maximum(self.r ** 2 - e2, 0))
        lo, hi = np.maximum(s - half, 0), np.minimum(s + half, length)
        there = (e2 <= self.r ** 2) & (lo <= hi)
        slope = np.where(length > 1e-9, dz / safe, 0.0)
        if self.nose and self.nose < self.r and np.any(np.abs(slope) > 1e-9):
            at = self._search(s, e2, lo, hi, slope)
        else:
            at = np.clip(s + self._lead(e2, half, slope), lo, hi)
        z = az + slope * at + np.where(length > 1e-9, 0.0, np.minimum(dz, 0)) + self.up(np.sqrt(e2 + (at - s) ** 2))
        return np.where(there, z, np.inf)

    def width(self, height):
        """Its radius at some height over the tip."""
        if self.cone:
            return np.clip(height / self.cone, 0, self.r)
        if self.nose:
            u = np.clip(height, 0, self.nose)
            return np.where(height <= 0, 0.0, self.r - self.nose + np.sqrt(self.nose ** 2 - (self.nose - u) ** 2))
        return np.where(height > 0, self.r, 0.0)

    def _lead(self, e2, half, slope):
        """From the nearest point of the axis, how far along the move the lowest is: there the slope of the tool makes up for its own."""
        if self.cone:
            steep = np.abs(slope) >= self.cone
            return np.where(steep, -np.sign(slope) * half, -slope * np.sqrt(e2 / np.where(steep, 1, self.cone ** 2 - slope ** 2)))
        if self.nose:
            return -slope * half / np.sqrt(1 + slope ** 2)
        return -np.sign(slope) * half

    def _search(self, s, e2, lo, hi, slope):
        lo, hi = np.broadcast_arrays(lo, hi)
        for _ in range(22):              # to less than a micron of height
            p, q = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            better = slope * p + self.up(np.sqrt(e2 + (p - s) ** 2)) < slope * q + self.up(np.sqrt(e2 + (q - s) ** 2))
            lo, hi = np.where(better, lo, p), np.where(better, q, hi)
        return (lo + hi) / 2


def straight(moves: list) -> tuple:
    """The moves as segments, arcs in chords: (from, to, is it rapid, index of the move). The first one only says where it begins."""
    if not moves:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=bool), np.zeros(0, dtype=int)
    points, rapid, index = [(moves[0].x, moves[0].y, moves[0].z)], [], []
    for k, m in enumerate(moves):
        x, y, z = points[-1]
        if m.kind in ("cw", "ccw"):
            cx, cy = x + m.i, y + m.j
            r, a = math.hypot(m.i, m.j), math.atan2(-m.j, -m.i)
            turn = math.atan2(m.y - cy, m.x - cx) - a
            turn = turn % (2 * math.pi) or 2 * math.pi
            if m.kind == "cw":
                turn = turn - 2 * math.pi or -2 * math.pi
            n = max(1, math.ceil(abs(turn) / (2 * math.acos(max(0.0, 1 - CHORD / max(r, CHORD))))))
            for i in range(1, n):
                t = a + turn * i / n
                points.append((cx + r * math.cos(t), cy + r * math.sin(t), z + (m.z - z) * i / n))
            rapid += [False] * (n - 1)
            index += [k] * (n - 1)
        points.append((m.x, m.y, m.z))
        rapid.append(m.kind == "rapid")
        index.append(k)
    p = np.asarray(points, dtype=float)
    return p[:-1], p[1:], np.asarray(rapid, dtype=bool), np.asarray(index)


# ---------------------------------------------------------------------------------------------------- one setup
class Field:
    """The heights of a setup: on the grid (`h`) and at the witnesses (`wh`); and those of the part at the same points."""
    def __init__(self, setup, part: Manifold, cell: float):
        self.setup, self.cell, self.matrix = setup, cell, np.asarray(setup.matrix, dtype=float)
        sx, sy, _ = setup.stock_mm
        self.xs, self.ys = (self._lines(axis, size) for axis, size in ((0, sx), (1, sy)))
        self.surface = Surface(part, self.matrix)
        self.top, self.bottom, self.length = self.surface.on_grid(self.xs, self.ys)
        self.h, self.under, self.begun, self.sideways, self.reach = None, None, False, False, None      # `under`: where what is left ends
        self.w = self.off = self.wh = self.wtop = self.wall = self.out = None
        self.done = []                   # (tool, from, to) of all its moves
        self.let_go, self.apart = False, None        # what has been said already: that nothing holds it, and the pieces that are loose
        self.kerf = self.tabs = self.filed = None    # where the part was cut out along; its tabs; and up to where they are filed after it
        self.solid = None, None          # what is under its heights, and after how many steps

    def _lines(self, axis: int, size: float) -> np.ndarray:
        row = self.matrix[axis, :3]
        along = row[np.argmax(np.abs(row))]
        if abs(abs(along) - 1) > 1e-9:
            raise ValueError(f"setup {self.setup.id} is not along the axes of the part")
        phase = (along * LINE * self.cell + self.matrix[axis, 3]) % self.cell
        return phase + self.cell * np.arange(max(2, math.ceil((size - phase) / self.cell)))

    def grid(self) -> np.ndarray:
        x, y = np.meshgrid(self.xs, self.ys)
        return np.column_stack([x.ravel(), y.ravel()])

    def look(self, xy: np.ndarray) -> np.ndarray:
        """The height at the nearest point of the grid."""
        i, j = self.index(xy)
        return self.h[j, i]

    def index(self, xy: np.ndarray) -> tuple:
        return (np.clip(np.rint((xy[:, 0] - self.xs[0]) / self.cell).astype(int), 0, len(self.xs) - 1),
                np.clip(np.rint((xy[:, 1] - self.ys[0]) / self.cell).astype(int), 0, len(self.ys) - 1))

    def window(self, a: np.ndarray, b: np.ndarray, r: float) -> tuple:
        x0, x1 = (a[0], b[0]) if a[0] < b[0] else (b[0], a[0])
        y0, y1 = (a[1], b[1]) if a[1] < b[1] else (b[1], a[1])
        c = self.cell
        i0, i1 = max(0, math.ceil((x0 - r - self.xs[0]) / c)), min(len(self.xs), math.floor((x1 + r - self.xs[0]) / c) + 1)
        j0, j1 = max(0, math.ceil((y0 - r - self.ys[0]) / c)), min(len(self.ys), math.floor((y1 + r - self.ys[0]) / c) + 1)
        return slice(j0, max(j0, j1)), slice(i0, max(i0, i1))


class Seen:
    """What is left, seen from the spindle: what `toolpath.generate` asks of its `stock`."""
    def __init__(self, field: Field):
        self.h = np.where(field.h > field.under, field.h, GONE)  # what is cut down to where it was cut from the other side is not there
        self.under, self.xs, self.ys, self.cell = field.under, field.xs, field.ys, field.cell
        self.size = field.setup.stock_mm

    def highest(self) -> float:
        return float(self.h.max())

    def above(self, z: float):
        """The region where there is something over z, to the size of a point of the grid."""
        return self._region(self.h > z + 0.01)

    def at(self, z: float):
        """The region where there is something right at z."""
        return self._region((self.h > z) & (self.under < z))

    def ended(self, z: float):
        """The region where the other side is already cut up to z: once cut down to z, there is nothing there."""
        return self._region(self.under > z - 0.01)

    def _region(self, some: np.ndarray):
        full = np.pad(some, ((0, 0), (1, 1)))
        step = np.diff(full.astype(np.int8), axis=1)
        row, first = np.nonzero(step == 1)
        last = np.nonzero(step == -1)[1] - 1
        order = np.lexsort((row, last, first))               # rows alike, one after another, are one box
        row, first, last = row[order], first[order], last[order]
        new = np.append(True, (np.diff(row) != 1) | (np.diff(first) != 0) | (np.diff(last) != 0))[:len(row)]
        end, row, first, last = row[np.append(new[1:], True)[:len(row)]], row[new], first[new], last[new]
        c, (sx, sy, _) = self.cell / 2, self.size
        x0, x1 = np.where(first == 0, 0, self.xs[first] - c), np.where(last == len(self.xs) - 1, sx, self.xs[last] + c)
        y0, y1 = np.where(row == 0, 0, self.ys[row] - c), np.where(end == len(self.ys) - 1, sy, self.ys[end] + c)
        return shapely.union_all(shapely.box(x0, y0 - 1e-6, x1, y1 + 1e-6)).simplify(c)


# ---------------------------------------------------------------------------------------------------- all of them
class Simulator:
    def __init__(self, setups: list, part: Manifold, stock: Manifold, tools: list, machine=None, cell: float | None = None,
                 slots: dict | None = None):
        """`part` and `stock` (the block, a box) in the frame of the part. Without `machine` its travel is not looked at. `slots`: {tool: mm²
        that it takes off at its full width, roughing this material}."""
        self.part, self.machine, self.tools = part, machine, {t.id: t for t in tools}
        box = stock.bounding_box()
        self.block = np.asarray(box[:3]), np.asarray(box[3:])
        if abs(stock.volume() - np.prod(self.block[1] - self.block[0])) > 1e-3 * stock.volume():
            raise ValueError("the stock is not a block with its faces along the axes")
        area = max(s.stock_mm[0] * s.stock_mm[1] for s in setups)
        self.cell_mm = cell or round(min(max(math.sqrt(area / POINTS), 0.1), max(0.25, math.sqrt(area / (4 * POINTS)))), 3)
        self.fields = {s.id: Field(s, part, self.cell_mm) for s in sorted(setups, key=lambda s: s.n)}
        self.gouge_max_mm, self.leftover_max_mm = 0.0, None
        self._told, self._cut_out, self._free, self._said, self._pending = [], {}, set(), set(), {}
        self.slots = slots or {}
        self._made = {}                  # {(setup, hole): (its field, the hole, the last step that makes it, [limits of its fit])}
        for group in self._axes():
            self._witnesses(group)

    # ------------------------------------------------------------------------------------------------ geometry between setups
    def _axes(self) -> list:
        """The setups by the axis of the part they are seen along."""
        out = []
        for f in self.fields.values():
            for group in out:
                if abs(abs(f.matrix[2, :3] @ group[0].matrix[2, :3]) - 1) < 1e-9:
                    group.append(f)
                    break
            else:
                out.append([f])
        return out

    def _witnesses(self, group: list) -> None:
        """The same points for all the setups that look along the same line."""
        first, points, kind, edges, out = group[0], [], [], [], []
        for side in (1, -1):
            p, inward, edge = first.surface.rims(side)
            for off in (-INSIDE, *OUTSIDE):
                points.append(p - inward * off)
                kind.append(np.full(len(p), off))
                edges.append(edge)
                out.append(-inward)
        points, kind, edges, out = (np.concatenate(v) for v in (points, kind, edges, out))
        # the upper and the lower edge of a wall
        _, one = np.unique(np.round(np.column_stack([points, kind]), 2), axis=0, return_index=True)
        points, kind, edges, out = points[one], kind[one], edges[one], out[one]
        alike, which = np.unique(np.round(np.sort(edges.reshape(-1, 4).view("f8,f8").reshape(-1, 2), axis=1).view("f8").reshape(-1, 4), 3),
                                 axis=0, return_inverse=True)
        wall = walls(alike.reshape(-1, 2, 2))[which.ravel()] if len(alike) else np.zeros(0, dtype=int)
        in_part = np.linalg.inv(first.matrix)
        flat = np.column_stack([points, np.zeros(len(points)), np.ones(len(points))]) @ in_part.T
        for f in group:
            f.w, f.off = (flat @ f.matrix.T)[:, :2], kind
            f.wtop, f.wall = f.surface.at(f.w), wall
            f.out = out @ (f.matrix @ in_part)[:2, :2].T

    def columns(self, f: Field, fields: list, witnesses: bool = False) -> tuple:
        """(top, bottom, length) of what is left on the vertical through each point of the grid (or witness) of `f`, after `fields`."""
        xy = f.w if witnesses else f.grid()
        back = np.linalg.inv(f.matrix)
        (x0, y0, z0), (x1, y1, z1) = self.block
        corners = np.array([[x, y, z, 1] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]) @ f.matrix.T
        lo, hi = corners[:, :3].min(axis=0), corners[:, :3].max(axis=0)
        inside = ((xy >= lo[:2]) & (xy <= hi[:2])).all(axis=1)
        top, bottom, across = np.where(inside, hi[2], GONE), np.full(len(xy), lo[2]), []
        for other in fields:
            to = other.matrix @ back
            there = np.column_stack([xy, np.zeros(len(xy)), np.ones(len(xy))]) @ to.T
            if abs(abs(to[2, 2]) - 1) > 1e-9:
                across.append((other, to))
                continue
            h = other.wh if witnesses else other.look(there[:, :2])
            if to[2, 2] > 0:
                top = np.minimum(top, h - to[2, 3])
            else:
                bottom = np.maximum(bottom, to[2, 3] - h)
        there = top > bottom + 1e-6
        length = np.where(there, top - bottom, 0.0)
        for k in range(0, len(xy) if across else 0, 20000):
            some = slice(k, k + 20000)
            top[some], bottom[some], length[some] = self._across(xy[some], across, top[some], bottom[some], lo[2], hi[2])
        there = length > 0
        return np.where(there, top, GONE), np.where(there, bottom, -GONE), length

    def _across(self, xy, across: list, top, bottom, low: float, high: float) -> tuple:
        """The same, when some setup looks sideways: each column, cut in slices as thick as a point of the grid of that setup."""
        cell, (one, to) = self.cell_mm, across[0]
        axis = int(np.argmax(np.abs(to[:2, 2])))                              # the one of that setup that goes along these columns
        z = np.sort(((one.xs if axis == 0 else one.ys) - to[axis, 3]) / to[axis, 2])
        under, over = z - cell / 2, z + cell / 2
        under[0], over[-1] = min(low, under[0]), max(high, over[-1])
        size = np.maximum(np.minimum(top[:, None], over) - np.maximum(bottom[:, None], under), 0.0)
        for other, to in across:
            axis = int(np.argmax(np.abs(to[:2, 2])))
            along = np.zeros((len(z), 2))
            along[:, axis] = to[axis, 2] * z + to[axis, 3]
            flat = np.column_stack([xy, np.zeros(len(xy)), np.ones(len(xy))]) @ to.T
            i, (col, row) = other.index(along)[axis], other.index(flat[:, :2])
            h = other.h[:, i][row] if axis == 0 else other.h[i, :].T[col]
            size[h < flat[:, 2, None]] = 0.0
        there = size > 0
        first, last = np.argmax(there, axis=1), len(z) - 1 - np.argmax(there[:, ::-1], axis=1)
        return np.minimum(top, over[last]), np.maximum(bottom, under[first]), size.sum(axis=1)

    def _begin(self, f: Field) -> None:
        """The heights a setup starts from. If its zero is not on the material, the next `run` says so."""
        before = [g for g in self.fields.values() if g.begun]
        if any(g.setup.n > f.setup.n for g in before):
            raise ValueError(f"setup {f.setup.id} after a later one")
        if f.setup.holding not in ON_BOARD:
            for g in before:
                if g.setup.id in self._cut_out and g.setup.id not in self._free:
                    self._free.add(g.setup.id)
                    self._alone(g)
        f.h, f.under, _ = (v.reshape(len(f.ys), len(f.xs)) for v in self.columns(f, before))
        f.wh = self.columns(f, before, witnesses=True)[0]
        f.begun = True
        f.sideways = any(abs(g.matrix[2, :3] @ f.matrix[2, :3]) < 0.5 for g in before)
        over = float(f.h.max())
        if over > 0.05 + (self.cell_mm / 2 if f.sideways else 0):
            j, i = np.unravel_index(np.argmax(f.h), f.h.shape)
            self._pending[f.setup.id] = [Check("stock_differs", "error", text(
                "The block that is left stands {over} mm over the zero of this setup.",
                "El bloque que queda sobresale {over} mm por encima del cero de este montaje.", over=round(over, 2)),
                None, f.setup.id, (float(f.xs[i]), float(f.ys[j]), over), over)]

    # ------------------------------------------------------------------------------------------------ one operation
    def run(self, op, toolpath) -> list:
        """Removes the material of an operation. Returns what is wrong, each thing once, at its worst place."""
        f, tool = self.fields[op.setup], self.tools[op.tool]
        found = Found(op, f.setup)
        if not f.begun:
            self._begin(f)
        found.other += self._pending.pop(f.setup.id, [])
        if op.kind == "tap":
            self._told += [(f, h["x"], h["y"], h["d_mm"] / 2 + 0.6, None) for h in op.holes]
        if any(n.code == "pointed_bottom" for n in op.notices):
            self._told += [(f, h["x"], h["y"], h["d_mm"] / 2 + 0.6, h["z_bottom"]) for h in op.holes if not h["through"]]
        if op.kind == "cutout":
            self._cut_out[f.setup.id] = (op.tabs or {}).get("height_mm", 0.0) if (op.tabs or {}).get("count") else 0.0
        if op.kind in ("drill", "bore", "ream"):
            fit = next(((q["nominal_mm"] - (q["minus_mm"] or 0.0), q["nominal_mm"] + q["plus_mm"]) for q in op.quality
                        if q.get("plus_mm") is not None and q["nominal_mm"]), None)
            for h in op.holes:
                known = self._made.get((op.setup, h["id"]))
                self._made[op.setup, h["id"]] = f, h, op.id, fit or (known and known[3])
        if not toolpath.moves:
            return found.checks()
        shape = Shape(tool, op.holes[0]["d_mm"] / 2 if op.kind == "tap" and op.holes else None)
        a, b, rapid, index = straight(toolpath.moves)
        first = np.array([[toolpath.moves[0].x, toolpath.moves[0].y, toolpath.moves[0].z]])
        a, b, rapid = np.concatenate([first, a]), np.concatenate([first, b]), np.concatenate([[True], rapid])
        index = np.concatenate([[-1], index])
        if f.apart is None:
            self._holding(f, op, found, begins=True)
        f.done.append((shape, a, b))
        before, wbefore = f.h.copy(), f.wh.copy()
        self._material(f, tool, shape, a, b, rapid, index, before, found)
        if op.kind == "cutout" and self._cut_out[f.setup.id]:
            self._hangs(f, op, found)
        self._walls(f, tool, shape, a, b, found)
        self._gouges(f, op, tool, before, wbefore, found)
        self._clamps(f, tool, shape, a, b, found)
        if (f.h < before).any():
            self._holding(f, op, found)
        self._limits(f, shape, a, b, found)
        self._falls(op, toolpath.moves, a[1:], b[1:], rapid[1:], index[1:], found)
        self._feeds(op, toolpath.moves, a[1:], b[1:], rapid[1:], index[1:], found)
        if op.kind == "drill":
            self._pecks(f, op, tool, shape, a, b, before, found)
        if not (tool.flute_length_mm and tool.stickout_mm) and tool.id not in self._said:
            self._said.add(tool.id)
            found.other.append(Check("shank_unknown", "info", text(
                "Tool {n} has no cutting length or no stick-out: whether its shank touches anything was not checked.",
                "La herramienta {n} no trae longitud de corte o voladizo: no se ha mirado si su mango toca algo.", n=tool.number), op.id,
                f.setup.id))
        elif tool.stickout_mm and not tool.holder_d_mm and "holder" not in self._said:
            self._said.add("holder")
            found.other.append(Check("holder_unknown", "info", text(
                "Of some tools the diameter of the holder is not known: {d} mm is supposed.",
                "De alguna herramienta no se sabe el diámetro del portaherramientas: se suponen {d} mm.", d=HOLDER_D), op.id, f.setup.id))
        return found.checks()

    def _falls(self, op, moves, a, b, rapid, index, found) -> None:
        """Whether it goes down faster than its plunge feed, down a slope or a helix too. A tap goes at that of its thread."""
        if not op.plunge_mm_min or op.kind == "tap" or not len(a):
            return
        down, way = a[:, 2] - b[:, 2], np.linalg.norm(b - a, axis=1)
        speed = np.where(rapid | (down < 0.005), 0.0, np.array([m.f for m in moves])[index] * down / np.maximum(way, 1e-9))
        k = int(np.argmax(speed))
        if speed[k] > 1.05 * op.plunge_mm_min:
            found.other.append(Check("falls_fast", "error", text(
                "The tool goes down at {f} mm/min: at most {most} for it.",
                "La herramienta baja a {f} mm/min: como mucho, {most} para ella.",
                f=round(float(speed[k])), most=round(op.plunge_mm_min)), op.id, found.setup.id,
                tuple(round(float(c), 2) for c in b[k])))

    def _feeds(self, op, moves, a, b, rapid, index, found) -> None:
        """Whether it cuts faster than the step says. Straight up or down, its plunge feed counts too: of how fast it falls, `_falls`."""
        if not op.feed_mm_min or not len(a):
            return
        flat = np.hypot(*(b - a)[:, :2].T) > 1e-6
        most = np.where(flat, op.feed_mm_min, max(op.feed_mm_min, op.plunge_mm_min))
        over = np.where(rapid, 0.0, np.array([m.f for m in moves])[index] / most)
        k = int(np.argmax(over))
        if over[k] > FASTER:
            found.other.append(Check("over_feed", "error", text(
                "The tool cuts at {f} mm/min here, and the step says {most}: it may break.",
                "Aquí la herramienta corta a {f} mm/min, y el paso dice {most}: se puede romper.",
                f=round(float(over[k] * most[k])), most=round(float(most[k]))), op.id, found.setup.id,
                tuple(round(float(c), 2) for c in b[k])))

    def _pecks(self, f: Field, op, tool, shape: Shape, a, b, before, found) -> None:
        """How far the drill goes into material each time, until it comes out of the hole: against the step, and, if the step says in one
        go, against what is published."""
        where, at, worst, top, start, low = None, None, 0.0, GONE, GONE, GONE       # `start`: how low it had got when it came out last
        for p, q in zip(a, b):
            if where is None or math.hypot(q[0] - where[0], q[1] - where[1]) > 1e-6:           # another hole: where it begins to cut
                where = q[:2]
                j, i = f.window(p * (0, 0, 1) + (*where, 0), p * (0, 0, 1) + (*where, 0), shape.r)
                off = np.hypot(f.xs[None, i] - where[0], f.ys[j, None] - where[1])
                top = start = low = float(np.where(off <= shape.r, before[j, i] - shape.up(off), GONE).max(initial=GONE))
            if q[2] >= top - 1e-6:
                start = low                                          # out: the chips come out with it
            low = min(low, float(q[2]))
            if start - low > worst:
                worst, at = start - low, (*where, low)
        if not worst:
            return
        if op.peck_mm > 0:
            if worst > FASTER * op.peck_mm + PECK:
                found.note("long_peck", worst, at, None, None, op.peck_mm)
            return
        deepest = max((h["z_top"] - h["z_bottom"] for h in op.holes), default=0.0)
        times = data()["rules"]["peck"]["start_peck_depth_xd"]
        if min(worst, deepest) > times * tool.d_mm + PECK:
            found.other.append(Check("no_pecks", "warning", text(
                "The drill goes {deep} mm down in one go. From {times} times its diameter on, what is published is to pull it out now and "
                "then, or the chips jam in the hole and it breaks: write in «{en_}» of this step how far each time.",
                "La broca baja {deep} mm de una vez. A partir de {times} veces su diámetro, lo publicado es sacarla cada poco, o la viruta "
                "se atasca en el agujero y se parte: escribe en «{es_}» de este paso cuánto cada vez.", deep=round(deepest, 1),
                times=f"{times:g}", en_=NAME["peck_mm"][0], es_=NAME["peck_mm"][1]), op.id, f.setup.id,
                tuple(round(float(c), 2) for c in at), round(deepest, 3)))

    def _material(self, f: Field, tool, shape: Shape, a, b, rapid, index, before, found) -> None:
        h, highest = f.h, float(f.h.max())
        begins = np.flatnonzero(np.append(True, np.diff(index) != 0))
        nth = np.arange(len(a)) - np.repeat(begins, np.diff(np.append(begins, len(a))))
        last = np.append(begins[1:], len(a))[np.searchsorted(begins, np.arange(len(a)), side="right") - 1] - 1
        far = b[np.minimum(np.arange(len(a)) + COARSE - 1, last)]        # of an arc, the wide bodies only need some of its chords
        thin = Shape(tool, None if shape.cone or shape.nose else shape.r - GRAZE)
        thin.r = max(shape.r - GRAZE, 0.01)
        shank = Shape(tool, max((tool.shank_d_mm or tool.d_mm) / 2 - GRAZE, 0.01))
        holder = Shape(tool, holder_d(tool) / 2)
        flute, stick = tool.flute_length_mm or math.inf, tool.stickout_mm or math.inf
        low = np.minimum(a[:, 2], b[:, 2])
        fall, way, mill, ap = a[:, 2] - b[:, 2], np.hypot(*(a - b)[:, :2].T), tool.kind in MILLS, found.op.ap_mm
        long = np.hypot(way, fall)
        steep = (fall > 1e-6) & (fall > way * math.tan(math.radians((found.op.ramp_deg or RAMP) + STEEPER))) & ~rapid
        steep &= mill and found.op.entry != "plunge"
        descent, sunk, been = np.cumsum(~steep), np.zeros(h.shape) if steep.any() else None, []
        bites, most_ap = None, (1 + DEEPER) * ap + 0.02
        if found.op.kind == "cutout" and f.kerf is None:
            f.kerf = np.zeros(h.shape, dtype=bool)
        # what opens its own way does it as wide as the tool, whatever its width of cut: its figures are those of a slot, and how deep it goes
        # is looked at apart
        bevel = found.op.kind == "chamfer"
        over_it = found.op.kind not in OPENS or found.op.kind == "bore" and (found.op.ae_mm or math.inf) < LAST * tool.d_mm
        chip = np.zeros((2, len(a))) if ap and found.op.ae_mm and (bevel or mill and over_it) else None
        # along a curved face it goes down with the face, and cuts with its side: there, its depth of cut
        most = np.where((way > 1e-6) & (found.op.kind == "surface_finish"), max(PLUNGE, most_ap if ap else math.inf), PLUNGE)
        for i in np.flatnonzero(low < highest):
            for body, up, code in ((shank, flute, "shank_hit"), (holder, stick, "holder_hit")) if nth[i] % COARSE == 0 else ():
                bottom = min(low[i], far[i, 2]) + up
                if bottom < highest:
                    j, k = f.window(a[i], far[i], body.r)
                    if h[j, k].max(initial=GONE) <= bottom:
                        continue
                    over = h[j, k] - np.maximum(up + body.lowest(f.xs[None, k], f.ys[j, None], a[i], far[i]), f.under[j, k])
                    if over.max() > 0.02:
                        found.worse(code, float(over.max()), f, over, j, k, low[i])
            j, k = f.window(a[i], b[i], shape.r)
            here = h[j, k]
            if not here.size:
                continue
            xs, ys = f.xs[None, k], f.ys[j, None]
            if rapid[i]:
                over = here - np.maximum(thin.lowest(xs, ys, a[i], b[i]), f.under[j, k])
                if over.max() > 0.02:
                    found.worse("rapid_in_material", float(over.max()), f, over, j, k, low[i])
                np.minimum(here, shape.lowest(xs, ys, a[i], b[i]), out=here)
                continue
            left = shape.lowest(xs, ys, a[i], b[i])
            if found.op.kind == "cutout":
                f.kerf[j, k] |= np.isfinite(left)
            if found.op.kind in ("ream", "tap"):
                over = np.where(near_way(xs, ys, a[i], b[i]) < PILOT * shape.r, here - np.maximum(left, f.under[j, k]), 0.0)
                if over.max() > PLUNGE:
                    found.worse("no_hole", float(over.max()), f, over, j, k, low[i])
            if bevel and chip is not None or mill and (ap or steep[i]):
                over = here - np.maximum(left, f.under[j, k])
                if chip is not None and not steep[i] and over.max() > 0:
                    chip[:, i] = self._chip(xs, ys, a[i], b[i], over, way[i], long[i], shape.r)
                if ap and over.max() > most_ap and not bevel:
                    bites = np.zeros(h.shape) if bites is None else bites
                    np.maximum(bites[j, k], over, out=bites[j, k])
                if steep[i]:                                                    # all of the same descent counts, though it comes in bits
                    if been and been[-1][0] != descent[i]:
                        for _, some in been:
                            sunk[some] = 0.0
                        been = []
                    been.append((descent[i], (j, k)))
                    sunk[j, k] += np.maximum(np.where(near_way(xs, ys, a[i], b[i]) < CORE * shape.r, over, 0.0), 0.0)
                    if sunk[j, k].max() > most[i]:
                        found.worse("plunge", float(sunk[j, k].max()), f, sunk[j, k], j, k, low[i])
            np.minimum(here, left, out=here)
        if chip is not None:
            self._wide(chip, b, long, rapid | steep, shape.r, found)
        if bites is not None:
            deep = ndimage.binary_opening(bites > most_ap, np.ones((math.floor(SKIN / f.cell) + 1,) * 2))
            much = float(bites[deep].max(initial=0.0))
            if much:
                j, i = np.unravel_index(np.argmax(np.where(deep, bites, 0.0)), h.shape)
                found.note("much_deeper" if much > max(TOO_DEEP * ap, ap + 0.1 * tool.d_mm) else "deeper", much,
                           (f.xs[i], f.ys[j], before[j, i] - much))

    def _chip(self, xs, ys, a, b, over, way: float, long: float, stretch: float) -> tuple:
        """(mm³ that a move takes off; and, if it is longer than `stretch`, mm² of the thickest chip of one of its stretches: without what it
        has in front as it ends, nor behind as it begins, that are of no stretch). `way`: seen from above; `long`: as it goes, up and down
        too."""
        over = np.maximum(over, 0.0)
        volume, n = float(over.sum()) * self.cell_mm ** 2, int(way / stretch)
        if n < 1:
            return volume, 0.0
        along = ((xs - a[0]) * (b[0] - a[0]) + (ys - a[1]) * (b[1] - a[1])) / way ** 2 * n
        there = (along >= 0) & (along < n)
        each = np.bincount(along[there].astype(int), over[there], n)
        return volume, float(each.max()) * self.cell_mm ** 2 * n / long

    def _wide(self, chip, b, way, apart, stretch: float, found) -> None:
        """How thick a chip it cuts, square to its way, against the depth by the width of cut of the step: a finishing pass where nothing was
        roughed is no deeper than it should, and as wide as the tool. A bevel, against both sides of the groove it opens in a sheet, as wide
        as a pass of it is. Over a stretch of half a diameter, to leave out how it goes in."""
        op, tool, most, worst, at = found.op, self.tools[found.op.tool], WIDE, 0.0, 0
        whole, slot = op.ap_mm * op.ae_mm, self.slots.get(op.tool, math.inf)
        if op.kind == "chamfer":
            high = op.ap_mm / math.tan(math.radians((tool.tip_angle_deg or 90.0) / 2)) + UNDER_EDGE
            whole, most, slot = 2 * BEVEL * tool.d_mm * high, WIDE_BEVEL, math.inf
        volume, length, first = 0.0, 0.0, 0
        for i in range(len(b)):
            if apart[i] or chip[1, i]:
                volume, length, first, much = 0.0, 0.0, i + 1, chip[1, i]
            else:
                volume, length = volume + chip[0, i], length + way[i]
                while length - way[first] >= stretch:
                    volume, length, first = volume - chip[0, first], length - way[first], first + 1
                much = volume / max(length, stretch)
            if much > worst:
                worst, at = much, i
        if worst > min(most[0] * whole, slot):
            found.note("much_wider" if worst > min(most[1] * whole, slot) else "wider", float(worst), tuple(b[at]), None, None,
                       round(worst / whole))

    def _walls(self, f: Field, tool, shape: Shape, a, b, found) -> None:
        """The same at the witnesses. And whether the smooth part of the tool rubs on a wall that is higher than its cutting length."""
        if not len(f.w):
            return
        rub = (tool.shank_d_mm or tool.d_mm) / 2 + INSIDE + SIDE if tool.flute_length_mm else 0.0
        tree, low = shapely.STRtree(shapely.points(f.w)), np.minimum(a[:, 2], b[:, 2])
        useful = np.flatnonzero(low < f.wh.max())
        for some in np.array_split(useful, len(useful) // 500 + 1):
            if not len(some):
                continue
            ways = shapely.linestrings(np.stack([a[some, :2], b[some, :2]], axis=1))
            s, p = tree.query(ways, predicate="dwithin", distance=max(shape.r, rub))
            s = some[s]
            if rub:
                over = f.wtop[p] - shape_at(Shape(tool, rub), f.w[p], a[s], b[s]) - tool.flute_length_mm
                over = np.where(f.off[p] < 0, over, -np.inf)
                if len(over) and over.max() > 0.5:
                    i = int(np.argmax(over))
                    found.note("shank_rubs", float(over[i]), (*f.w[p[i]], low[s[i]] + tool.flute_length_mm))
            np.minimum.at(f.wh, p, shape_at(shape, f.w[p], a[s], b[s]))

    def _gouges(self, f: Field, op, tool, before, wbefore, found) -> None:
        j, i = np.nonzero((f.h < before - 1e-9) & (f.top - f.h > DEPTH))
        k = np.flatnonzero((f.wh < wbefore - 1e-9) & (f.wtop - f.wh > DEPTH) & (f.off < 0))
        xy = np.concatenate([np.column_stack([f.xs[i], f.ys[j]]), f.w[k]])
        if not len(xy):
            return
        h, top = np.concatenate([f.h[j, i], f.wh[k]]), np.concatenate([f.top[j, i], f.wtop[k]])
        for t in np.arange(8) * math.pi / 4:
            top = np.minimum(top, f.surface.at(xy + SIDE * np.array([math.cos(t), math.sin(t)])))
        bad = top - h > DEPTH
        if op.kind in ("chamfer", "spot") and op.chamfer_mm > 0:
            bad[bad] = ~self._bevel(f, op.chamfer_mm, tool, xy[bad], h[bad], top[bad])
        if bad.any():
            worst = int(np.argmax(np.where(bad, top - h, -np.inf)))
            much = float(top[worst] - h[worst])
            self.gouge_max_mm = max(self.gouge_max_mm, much)
            found.note("gouge", much, (*xy[worst], h[worst]))

    def _bevel(self, f: Field, width: float, tool, xy, h, top) -> np.ndarray:
        """Which of those cuts are the bevel that was asked for: no deeper than it at that distance from the edge."""
        slope, fine = 1 / math.tan(math.radians((tool.tip_angle_deg or 90.0) / 2)), np.zeros(len(xy), dtype=bool)
        for part in np.linspace(0, 1, 17):
            allowed = (1 - part) * width * slope + 0.05 + width / 16 * slope
            for t in np.arange(16 if part else 1) * math.pi / 8:
                k = np.flatnonzero(~fine & (top - h <= allowed))
                near = f.surface.at(xy[k] + part * width * np.array([math.cos(t), math.sin(t)]))
                fine[k[near < h[k] + DEPTH]] = True
        return fine

    def _clamps(self, f: Field, tool, shape: Shape, a, b, found) -> None:
        boxes = f.setup.keepout
        if not boxes:
            return
        still = (np.abs(a[:, 2] - b[:, 2]) < 1e-9) | (np.hypot(*(a - b)[:, :2].T) < 1e-9)
        cut = [np.linspace(p, q, 33) for p, q in zip(a[~still], b[~still])]            # those that go down along the way, in bits
        a = np.concatenate([a[still], *(c[:-1] for c in cut)])
        b = np.concatenate([b[still], *(c[1:] for c in cut)])
        ways, low = shapely.linestrings(np.stack([a[:, :2], b[:, :2]], axis=1)), np.minimum(a[:, 2], b[:, 2])
        shank, flute, stick = (tool.shank_d_mm or tool.d_mm) / 2, tool.flute_length_mm or math.inf, tool.stickout_mm or math.inf
        for x0, y0, _, x1, y1, top in boxes:
            gap, up = shapely.distance(ways, shapely.box(x0, y0, x1, y1)), top - low
            wide = np.maximum.reduce([shape.width(up), np.where(up > flute, shank, 0.0), np.where(up > stick, holder_d(tool) / 2, 0.0)])
            into = np.where(up > 1e-6, wide - gap, -1.0)
            i = int(np.argmax(into))
            if into[i] > 0.01:
                p = shapely.shortest_line(shapely.box(x0, y0, x1, y1), ways[i]).coords[0]
                found.note("fixture_hit", float(into[i]), (*p, low[i]))

    def _holding(self, f: Field, op, found, begins: bool = False) -> None:
        """Whether what holds it still has material to hold, and whether a piece has come loose: neither jaws nor clamps have it, nor
        anything they have. In the vacuum all of it rests on the board, and the plan says what may come loose. What is loose when a setup
        begins does not go into it, unless it is the part."""
        s, x, y = f.setup, f.xs[None, :], f.ys[:, None]
        jaws = s.grip_mm > 0 and len(s.keepout) >= 2
        f.apart = np.zeros(f.h.shape, dtype=bool) if f.apart is None else f.apart
        if s.holding == "vacuum" or not s.keepout or (not jaws and s.holding not in ON_BOARD):
            return
        name, n = pieces(f.h, f.under)
        if jaws:
            k = 0 if s.keepout[1][0] >= s.keepout[0][3] else 1                      # the axis they close along
            sides = [np.zeros(n + 1), np.zeros(n + 1)]                          # mm² of each piece that is held from one side and the other
            for i, b in enumerate(s.keepout):                                   # beyond the two jaws, blocks: they hold with either side
                high = np.maximum(np.minimum(f.h, b[5]) - np.maximum(f.under, b[2]), 0.0)
                across = (y > b[1]) & (y < b[4]) if k == 0 else (x > b[0]) & (x < b[3])
                for side in (0, 1) if i > 1 else (i,):
                    gap = (x, y)[k] - b[k + 3] if side == 0 else b[k] - (x, y)[k]
                    wide = REACHES + self.cell_mm
                    near = across & (gap > -self.cell_mm / 2) & (gap <= wide - self.cell_mm / 2)
                    sides[side] += np.bincount(name[near], high[near], n + 1) * self.cell_mm ** 2 / wide
            held = np.minimum(*sides) > HOLDS
            held[0] = False
            i = int(sides[1][1:].sum() < sides[0][1:].sum())
            gone = [s.keepout[i]] if not held.any() else []
        else:
            held, gone = np.zeros(n + 1, dtype=bool), []
            for b in s.keepout:
                foot = (x > b[0]) & (x < b[3]) & (y > b[1]) & (y < b[4])
                under = foot & (name > 0) & (f.h > b[2] - REACHES)
                if under.sum() <= UNDER_CLAMP * foot.sum():
                    gone.append(b)
                held[np.unique(name[under])] = True
        if gone and not f.let_go:
            f.let_go, b, (sx, sy, _) = True, gone[0], s.stock_mm
            found.other.append(Check("grip_gone", "error", text(
                "Here the jaw or the clamp has no material left to hold: the block comes loose." if not begins else
                "Here the jaw or the clamp has no material to hold: the setup cannot begin like this.",
                "Aquí la mordaza o la brida ya no tiene material que sujetar: el bloque se suelta." if not begins else
                "Aquí la mordaza o la brida no tiene material que sujetar: así no se puede empezar el montaje."), op.id, s.id,
                tuple(round(float(c), 2) for c in (np.clip((b[0] + b[3]) / 2, 0, sx), np.clip((b[1] + b[4]) / 2, 0, sy), b[5]))))
        if gone:
            return                                                              # and with it everything is loose
        size = np.bincount(name.ravel(), np.maximum(f.h - f.under, 0.0).ravel(), n + 1) * self.cell_mm ** 2
        mine = np.bincount(name.ravel(), f.length.ravel(), n + 1) * self.cell_mm ** 2 > PART * self.part.volume()
        told = np.zeros(n + 1, dtype=bool)
        told[np.unique(name[f.apart])] = True
        said = any(c.code == "tabs_do_not_hold" and c.level == "error" for c in found.other)               # and what to do about it
        for piece in sorted(np.flatnonzero(~held & ~told & (size > CRUMB)), key=lambda p: -size[p]):
            if piece and (mine[piece] or not begins) and not (mine[piece] and said):
                found.other.append(self._loose(f, op, name == piece, mine[piece]))
        f.apart |= ~held[name] & (name > 0)

    def _hangs(self, f: Field, op, found) -> None:
        """What the cut around the part has left in its way (`f.tabs`: 1 its tabs, 2 what is joined to the part and is no tab, or is too high
        for one, 3 the rest), and whether the tabs hold it. One does if it is joined, at the same height, to the part and to what the clamps
        have; and the part has to be held from more than one side."""
        high, cell, there = self._cut_out[f.setup.id], self.cell_mm, f.h - f.under > FOIL
        part, corners = f.length > 1e-6, np.ones((3, 3))
        name, n = ndimage.label(f.kerf & there & ~part, corners)
        beside = np.where((name == 0) & there & ~part, ndimage.maximum_filter(name, 3), 0)          # a point of the grid more: the cut
        most = ndimage.maximum(f.h, name, np.arange(n + 1)) if n else np.zeros(1)                   # goes a hair off the part
        name = np.where((beside > 0) & (f.h < most[beside] + FOIL), beside, name)
        frame, m = pieces(np.where(part | (name > 0), f.under, f.h), f.under)
        held = np.append(False, np.ones(m, dtype=bool))
        if f.setup.keepout:
            held[:] = False
            for b in f.setup.keepout:
                held[np.unique(frame[(f.xs[None, :] > b[0]) & (f.xs[None, :] < b[3]) & (f.ys[:, None] > b[1]) & (f.ys[:, None] < b[4])])] = True
            held[0] = False
        mine, theirs, base, at = np.zeros(n + 1), np.zeros(n + 1), np.full(n + 1, GONE), [[] for _ in range(n + 1)]
        whole = slice(None)
        for one, two in (((whole, slice(1, None)), (whole, slice(None, -1))), ((slice(1, None), whole), (slice(None, -1), whole))):
            for a, b in ((one, two), (two, one)):                               # each point of a tab, against the ones beside it
                low = np.maximum(np.maximum(f.under[a], f.under[b]), np.where(part[b], f.bottom[b], GONE))
                joined = np.where(name[a] > 0, np.minimum(f.h[a], f.h[b]) - low, 0.0)
                for other, area in ((part[b] & there[b], mine), (held[frame[b]], theirs)):
                    j, i = np.nonzero((joined > FOIL) & other)
                    np.add.at(area, name[a][j, i], joined[j, i] * cell)
                    if area is mine:
                        np.maximum.at(base, name[a][j, i], low[j, i])
                        for k, x, y in zip(name[a][j, i], f.xs[a[1]][i], f.ys[a[0]][j]):
                            at[k].append((x, y))
        tab = (mine > 0) & (theirs > 0) & (most <= base + high + FOIL) & (np.arange(n + 1) > 0)
        f.tabs = np.where(tab, 1, np.where(mine > 0, 2, 3))[name] * (name > 0)
        f.filed = np.maximum(f.bottom[part].min() + high + FOIL,
                             ndimage.maximum_filter(np.where(f.tabs == 1, f.h + FOIL, GONE), 2 * math.ceil(OUTSIDE[-1] / cell) + 3))
        holds = [k for k in range(1, n + 1) if min(mine[k], theirs[k]) >= TAB * high]
        middle = np.array([(f.length * v).sum() / f.length.sum() for v in (f.xs[None, :], f.ys[:, None])])
        off = shapely.distance(shapely.convex_hull(shapely.multipoints([p for k in holds for p in at[k]])), shapely.points(middle)) \
            if holds else math.inf
        size = math.sqrt(part.sum()) * cell
        place = tuple(round(float(c), 2) for c in (*middle, f.h[tuple(v[0] for v in f.index(middle[None])[::-1])]))
        if len(holds) < 2 or off > AROUND * size:
            what = text("no tab gets hold of the part", "ningún puente coge la pieza") if not holds else \
                text("the part hangs from a single tab", "la pieza cuelga de un solo puente") if len(holds) == 1 else \
                text("the {n} tabs that hold the part are all on one side of it", "los {n} puentes que sujetan la pieza están todos a un lado",
                     n=len(holds))
            found.other.append(Check("tabs_do_not_hold", "error", text(
                "When it is cut out, {what}: it may turn, come off and be thrown while the rest is still being cut. Do not cut it like this. "
                "Hold it in the vise instead of in a sheet; or, in the design, leave it a straight edge of {w} mm or more on two opposite sides "
                "for the tabs to hold.",
                "Al recortarla, {what}: puede girar, soltarse y salir despedida mientras se corta lo que falta. No la cortes así. Sujétala en "
                "la mordaza en vez de en una plancha; o, en el diseño, déjale en dos lados opuestos un borde recto de {w} mm o más del que "
                "puedan cogerla los puentes.", what=what, w=op.tabs.get("width_mm", 6.0)), op.id, f.setup.id, place, float(len(holds))))
        elif len(holds) < tab.sum():
            found.other.append(Check("tabs_do_not_hold", "warning", text(
                "Of the {m} tabs that this step leaves, only {n} get hold of the part: it is held worse than it seems. If it goes in the vise, "
                "it is safer there.",
                "De los {m} puentes que deja este paso, solo {n} cogen la pieza: está peor sujeta de lo que parece. Si cabe en la mordaza, ahí "
                "va más segura.", m=int(tab.sum()), n=len(holds)), op.id, f.setup.id, place, float(len(holds))))

    def _loose(self, f: Field, op, there: np.ndarray, part: bool) -> Check:
        j, i = np.nonzero(there)
        k = int(np.argmin(np.hypot(i - i.mean(), j - j.mean())))
        at = tuple(round(float(c), 2) for c in (f.xs[i[k]], f.ys[j[k]], f.h[j[k], i[k]]))
        a, b = ((np.ptp(v) + 1) * self.cell_mm for v in (i, j))
        return Check("loose_piece", "error" if part else "warning", text(
            "The part is loose after this step: neither jaws, nor clamps, nor tabs hold it.",
            "Después de este paso la pieza queda suelta: no la sujetan ni mordazas, ni bridas, ni puentes.") if part else text(
            "After this step a piece of waste is loose here, {a} × {b} × {c} mm: the tool may throw it. Stop and take it out.",
            "Después de este paso queda suelto aquí un trozo de desecho de {a} × {b} × {c} mm: la herramienta lo puede lanzar. Para y "
            "quítalo.", a=round(a, 1), b=round(b, 1), c=round(float(f.h[there].max() - f.under[there].min()), 1)), op.id, f.setup.id, at)

    def _limits(self, f: Field, shape: Shape, a, b, found) -> None:
        """Whether it goes lower than it may, and whether the machine gets that far."""
        sx, sy, sz = f.setup.stock_mm
        low = np.minimum(a[:, 2], b[:, 2])
        if f.setup.grip_mm > 0:
            ways = shapely.linestrings(np.stack([a[:, :2], b[:, :2]], axis=1))
            over = shapely.dwithin(ways, shapely.box(0, 0, sx, sy), shape.r - GRAZE)
            floor = np.where(over, -sz + f.setup.grip_mm, -sz)
            if found.op.kind in OWN:                                            # between the jaws a hole may go on down
                low_ones = np.flatnonzero(over & (low < floor - 0.01))
                spots, which = np.unique(np.round(np.concatenate([a[low_ones, :2], b[low_ones, :2]]), 3), axis=0, return_inverse=True)
                limit = np.array([lowest(f.setup, *xy, shape.r) for xy in spots])[which.ravel()] if len(spots) else np.zeros(0)
                floor[low_ones] = np.maximum(limit[:len(low_ones)], limit[len(low_ones):])
            deep = floor - low
        else:
            deep = -sz - BOARD - (low + shape.full) if f.setup.holding in ON_BOARD else -sz - low
        i = int(np.argmax(deep))
        if deep[i] > 0.01:
            found.note("too_deep", float(deep[i]), tuple((a if a[i, 2] < b[i, 2] else b)[i]))
        points = np.concatenate([a, b])
        lo, hi = points.min(axis=0), points.max(axis=0)
        f.reach = (np.minimum(f.reach[0], lo), np.maximum(f.reach[1], hi)) if f.reach else (lo, hi)
        if self.machine:
            over = f.reach[1] - f.reach[0] - np.asarray(self.machine.travel_mm, dtype=float)
            k = int(np.argmax(over))
            if over[k] > 0:
                p = points[int(np.argmax(points[:, k]))]
                found.note("out_of_travel", float(over[k]), tuple(p), "XYZ"[k], float(f.reach[1][k] - f.reach[0][k]))

    # ------------------------------------------------------------------------------------------------ what is left
    def _run(self, upto=None) -> list:
        return [g for g in self.fields.values() if g.begun and (upto is None or g.setup.n <= upto.setup.n)]

    def _field(self, setup) -> Field:
        f = self.fields[getattr(setup, "id", setup)]
        if not f.begun:
            self._begin(f)
        return f

    def seen(self, setup) -> Seen:
        """What is left now, for `toolpath.generate` (its `stock`): quick, and only as the tool sees it from this setup."""
        return Seen(self._field(setup))

    def touch(self, setup, tool) -> dict | None:
        """Where to touch off Z with this tool as the material is now: the highest flat place where all of it rests, with TOUCH_ROOM mm more
        around (of a pointed one, only its tip), that it gets to straight down; of those as high, the widest. {"x", "y", "z_mm", "flat_mm"}
        or None.

        `z_mm` is the height the moves left, not one of the grid. Not good: what is over a hole of the part (it ends up loose), and the
        frame once the part has been cut out, or if only the part is held (vacuum); nor the part, if it was cut out and nothing holds it."""
        f = self._field(setup)
        h, (sx, sy, sz), r = f.h, f.setup.stock_mm, tool.d_mm / 2 + TOUCH_ROOM
        rest = TOUCH_ROOM if tool.kind in POINTED else r
        x, y = f.xs[None, :], f.ys[:, None]
        there = self.columns(f, self._run(f))[2].reshape(h.shape) > 0
        part = f.length > 1e-6
        good = there & ~(ndimage.binary_fill_holes(part) & ~part)
        cut_out = f.setup.id in self._cut_out
        if cut_out and not self._cut_out[f.setup.id] and f.setup.holding not in ("vacuum", "fixture_plate"):
            return None
        if cut_out or f.setup.holding == "vacuum":
            good &= part
        name, _ = ndimage.label(there)
        good &= np.isin(name, np.unique(name[part & there]))         # and not a piece that is already apart
        edge = np.minimum(np.minimum(x, sx - x), np.minimum(y, sy - y))
        level, many = np.unique(np.round(h[good], 3), return_counts=True)
        for z in level[many * self.cell_mm ** 2 > 3 * rest * rest][::-1]:
            free = np.minimum(edge, away(~(good & (np.abs(h - z) < FLAT)), self.cell_mm) - self.cell_mm)
            fits = free >= rest
            for body, up in ((r, FLAT), (tool.shank_d_mm / 2, tool.flute_length_mm), (holder_d(tool) / 2, tool.stickout_mm)):
                if up and body >= tool.d_mm / 2 and h.max() > z + up:
                    fits &= away(h > z + up, self.cell_mm) - self.cell_mm > body
            for x0, y0, _, x1, y1, top in f.setup.keepout:
                gap = np.hypot(np.maximum(np.maximum(x0 - x, x - x1), 0), np.maximum(np.maximum(y0 - y, y - y1), 0))
                fits &= gap >= max(r if top > z - TOUCH_ROOM else 0,
                                   holder_d(tool) / 2 + TOUCH_ROOM if tool.stickout_mm and top > z + tool.stickout_mm else 0,
                                   tool.shank_d_mm / 2 + TOUCH_ROOM if tool.flute_length_mm and top > z + tool.flute_length_mm else 0)
            if fits.any():
                widest = fits & (free > free[fits].max() - self.cell_mm)  # among those alike, the nearest to the middle
                j, i = np.unravel_index(np.argmin(np.where(widest, np.hypot(x - sx / 2, y - sy / 2), np.inf)), h.shape)
                under = np.hypot(x - f.xs[i], y - f.ys[j]) <= rest
                height = float(h[under].max())
                if f.sideways:                               # what the grid says of a wall cut from another side is half a point off
                    height = self._height(f, f.xs[i] + rest * np.array([0, 0.9, -0.9, 0, 0]),
                                          f.ys[j] + rest * np.array([0, 0, 0, 0.9, -0.9]), height)
                return {"x": round(float(f.xs[i]), 2), "y": round(float(f.ys[j]), 2), "z_mm": round(height, 4) + 0.0,
                        "flat_mm": math.floor(20 * free[j, i]) / 10}
        return None

    def _height(self, f: Field, x: np.ndarray, y: np.ndarray, about: float) -> float:
        """Of the material at some points, from the moves themselves: `about` says where to look, give or take a point of the grid."""
        steps = about + np.linspace(-1.5, 1.5, 1201) * self.cell_mm
        points = np.column_stack([np.repeat(x, len(steps)), np.repeat(y, len(steps)), np.tile(steps, len(x))])
        return float(points[self._left_at(f, points), 2].max(initial=steps[0]))

    def _left_at(self, f: Field, points: np.ndarray) -> np.ndarray:
        """Whether there is material at some points (in the frame of `f`, near one another), without the grid: from all the moves there."""
        in_part = np.column_stack([points, np.ones(len(points))]) @ np.linalg.inv(f.matrix).T
        left = ((in_part[:, :3] >= self.block[0] - 1e-6) & (in_part[:, :3] <= self.block[1] + 1e-6)).all(axis=1)
        for g in self._run():
            q = in_part @ g.matrix.T
            if g.setup.id in self._free:                     # the tabs are filed
                i, j = g.index(q[:, :2])
                tab = g.bottom[g.length > 0].min() + 0.05 if g.filed is None else g.filed[j, i]
                left &= (q[:, 2] > tab) | (g.surface.at(q[:, :2]) > GONE)
            lo, hi = q[:, :2].min(axis=0), q[:, :2].max(axis=0)
            for shape, a, b in g.done:
                near = ((np.maximum(a, b)[:, :2] > lo - shape.r) & (np.minimum(a, b)[:, :2] < hi + shape.r)).all(axis=1)
                near = np.flatnonzero(near & (np.minimum(a, b)[:, 2] < q[:, 2].max()))
                for some in np.array_split(near, len(near) // 200 + 1):
                    still = np.flatnonzero(left)             # what is already cut stays cut: it is not looked at again
                    if len(some) and len(still):
                        low = shape.lowest(q[still, None, 0], q[still, None, 1], a[None, some], b[None, some]).min(axis=1)
                        left[still] = low > q[still, 2] - 1e-9
        return left

    def state(self, setup) -> Manifold:
        """The solid that is left after this setup and those before it, in the frame of this one: the block of the next begins as this."""
        f = self._field(setup)
        sx, sy, sz = f.setup.stock_mm
        lo, hi = self.block
        out = moved(Manifold.cube(tuple(hi - lo)).translate(tuple(lo)), f.matrix)
        for g in self._run(f):
            now = len(g.done), g.setup.id in self._free
            if g.solid[0] != now:                            # the setups before this one do not change any more
                g.solid = now, solid_under(g)
            out = out ^ moved(g.solid[1], f.matrix @ np.linalg.inv(g.matrix))
        return out

    def result_mesh(self, setup) -> bytes:
        """`state`, as a binary STL."""
        mesh = self.state(setup).to_mesh64()
        t = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
        rows = np.zeros(len(t), dtype=np.dtype([("v", "<f4", (4, 3)), ("a", "<u2")]))
        rows["v"] = np.concatenate([n[:, None, :], t], axis=1)
        return b"TALOS machining".ljust(80, b" ") + np.uint32(len(t)).tobytes() + rows.tobytes()

    def remaining_volume(self) -> float:
        """mm³ of all that is left, the frame around a part that was cut out included. Only what differs from the part is measured on the
        grid, so that the error is that of what is left over, not that of the whole solid."""
        f = self._axes()[0][0]
        length = self.columns(f, self._run())[2].reshape(f.length.shape)
        return float(self.part.volume() + (length - f.length).sum() * self.cell_mm ** 2)

    def leftover(self) -> list:
        """What is left over with respect to the part, at the end: each wall or place once, the thickest first. How thick is how far its
        surface is from the part, sideways or in height. Less than SMALL is not said: it is in `leftover_max_mm`, with the rest. The frame
        around a part that was cut out does not count; its tabs are said apart."""
        run, out = self._run(), []
        self.leftover_max_mm = 0.0
        for group in self._axes():
            begun = [f for f in group if f.begun]
            if begun:
                out += self._leftover(begun[0], group, run)
        out.sort(key=lambda c: -(c.value_mm or 0))
        places = []
        for c in out:                    # the same place seen along two axes is one
            p = np.linalg.inv(self.fields[c.setup].matrix) @ [*c.at, 1]
            if all(c.code != q.code or np.linalg.norm(p - r) > 1.0 for q, r in places):
                places.append((c, p))
        out = [c for c, _ in places]
        self.leftover_max_mm = max([c.value_mm for c in out if c.code == "leftover"], default=0.0)
        out = [c for c in out if c.code != "leftover" or c.value_mm >= SMALL]
        if len(out) > 10:
            more = text("And material is left in {n} more places, less than that.", "Y queda material en {n} sitios más, menos que eso.",
                        n=len(out) - 10)
            out = out[:10] + [Check("leftover", "warning", more, None, out[10].setup)]
        return out

    def holes(self, every=(), told=()) -> list:
        """At the end, of each hole: whether it is open, if it goes right through the part, with its own steps or because the roughing opens it;
        and, if it has a fit, whether it is within its limits. From the moves, not from the grid. `every`: the `Hole`s of the part; `told`:
        the names of those that the plan already says that it does not make."""
        out, own = [], {h["id"] for _, h, _, _ in self._made.values()}
        found = [(f, h, op) for f, h, op, _ in self._made.values()] + [
            (f, h, None) for f, h in map(self._seen_along, (h for h in every if h.bottom == "open" and h.id not in own | set(told))) if f]
        for f, h, op in found:
            sz, r = f.setup.stock_mm[2], h["d_mm"] / 2
            turn = np.arange(8) * math.pi / 4
            xy = np.array([(h["x"], h["y"]), *np.column_stack([h["x"] + OPEN * r * np.cos(turn), h["y"] + OPEN * r * np.sin(turn)])])
            if f.surface.at(xy).max() > GONE:                # there is some of the part there: it does not go right through
                continue
            steps = np.arange(-sz + 0.01, 0.0, 0.05)
            left = self._left_at(f, np.column_stack([np.repeat(xy, len(steps), axis=0), np.tile(steps, len(xy))])).reshape(len(xy), -1)
            much = float(np.median(left.sum(axis=1)) * 0.05)            # crumbs that hold on to nothing do not close it
            if not much:
                continue
            k = int(np.argmax(left.sum(axis=1)))
            at = tuple(round(float(c), 2) for c in (*xy[k], steps[np.flatnonzero(left[k])[-1]]))
            within = (steps > h["z_bottom"] - 0.03) & (steps < h["z_top"] + 0.03)
            values = {"name": h["id"], "d": round(h["d_mm"], 2), "much": round(much, 1)}
            if op and np.median(left[:, within].sum(axis=1)):
                said = text(
                    "Hole {name} (Ø{d}) goes right through the part, and is left closed: {much} mm of material stay in it. Take back what "
                    "you have changed by hand in its steps, or in those that leave the faces flat; if you have changed nothing, it does "
                    "not come out from this side: it takes another way of holding the part.",
                    "El agujero {name} (Ø{d}) atraviesa la pieza y se queda tapado: dentro quedan {much} mm de material. Deshaz lo que "
                    "hayas cambiado a mano en sus pasos o en los que dejan planas las caras; si no has cambiado nada, desde este lado no "
                    "sale: hace falta otra forma de sujetar la pieza.", **values)
            else:                                            # its own steps are right
                op, said = None, text(
                    "Hole {name} (Ø{d}) goes right through the part, and is left covered by {much} mm of material that no step gets to take "
                    "off. What it takes to get there is in the warnings of this plan about floors that are left unfinished: an end mill that "
                    "sticks out more, or another block. If you have changed by hand the steps that rough or leave the faces flat, take it "
                    "back.",
                    "El agujero {name} (Ø{d}) atraviesa la pieza y se queda tapado por {much} mm de material que ningún paso llega a quitar. "
                    "Lo que hace falta para llegar está en los avisos de este plan sobre suelos que se quedan sin acabar: una fresa que "
                    "salga más, u otro bloque. Si has cambiado a mano los pasos de desbaste o los que dejan planas las caras, deshazlo.",
                    **values)
            out.append(Check("hole_closed", "error", said, op, f.setup.id, at, round(much, 3)))
        for f, h, op, fit in self._made.values():
            if fit is None:
                continue
            narrow, wide = self._across_hole(f, h, max(fit))
            tight = narrow < fit[0] - ROUND
            if tight or wide > fit[1] + ROUND:
                size = narrow if tight else wide
                values = {"name": h["id"], "d": round(size, 3), "low": fit[0], "high": fit[1]}
                out.append(Check("fit_missed", "warning" if tight else "error", text(
                    "Hole {name} is left at {d} mm, and its fit goes from {low} to {high}: what goes in it will not go in. Take back what "
                    "you have changed by hand in the steps of this hole.",
                    "El agujero {name} se queda en {d} mm, y su ajuste va de {low} a {high}: lo que va dentro no entra. Deshaz lo que hayas "
                    "cambiado a mano en los pasos de este agujero.", **values) if tight else text(
                    "Hole {name} is left at {d} mm, and its fit goes from {low} to {high}: what goes in it will be loose, and there is no "
                    "way back. Take back what you have changed by hand in the steps of this hole.",
                    "El agujero {name} se queda en {d} mm, y su ajuste va de {low} a {high}: lo que va dentro queda suelto, y eso ya no "
                    "tiene arreglo. Deshaz lo que hayas cambiado a mano en los pasos de este agujero.", **values), op, f.setup.id,
                    (round(h["x"], 2), round(h["y"], 2), round(h["z_top"], 2)), round(abs(size - fit[0 if tight else 1]), 4)))
        return out

    def _seen_along(self, hole) -> tuple:
        """(the last setup that looks along a `Hole` of the part, the hole as its steps have it); (None, None) if none does."""
        for f in reversed(self.fields.values()):
            along = float(f.matrix[2, :3] @ np.asarray(hole.axis))
            if abs(along) > 1 - 1e-6:
                x, y, z = (f.matrix @ [*hole.position, 1])[:3]
                low, high = sorted((float(z), float(z - along * hole.depth_mm)))
                return f, {"id": hole.id, "x": float(x), "y": float(y), "z_top": high, "z_bottom": low, "d_mm": hole.d_mm}
        return None, None

    def _across_hole(self, f: Field, h: dict, most: float) -> tuple:
        """(narrowest, widest) diameter that is left of a hole, at three heights and in eight directions, from the moves themselves."""
        sizes, turn = [], np.arange(16) * math.pi / 8
        for part in (0.1, 0.5, 0.9):
            z = h["z_bottom"] + part * (h["z_top"] - h["z_bottom"])
            walls_at, step = np.zeros(16), 0.02
            tries = np.tile(np.arange(0.0, most / 2 + 0.3, step), (16, 1))
            for finer in (0.02, 0.0005):
                x, y = h["x"] + tries * np.cos(turn)[:, None], h["y"] + tries * np.sin(turn)[:, None]
                left = self._left_at(f, np.column_stack([x.ravel(), y.ravel(), np.full(x.size, z)])).reshape(tries.shape)
                first = np.where(left.any(axis=1), np.argmax(left, axis=1), tries.shape[1] - 1)
                walls_at = tries[np.arange(16), first]
                if finer == 0.02:
                    tries = np.maximum(walls_at[:, None] - step + np.arange(41) * 0.0005, 0.0)
            sizes.append(walls_at[:8] + walls_at[8:])
        return float(np.min(sizes)), float(np.max(sizes))

    def _leftover(self, f: Field, group: list, run: list) -> list:
        shape, cell = f.length.shape, self.cell_mm
        top, bottom, length = (v.reshape(shape) for v in self.columns(f, run))
        there, part = length > 0, f.length > 1e-6
        self._true_ends(f, run, there, part, top, bottom)
        solid, tabs = there.copy(), np.zeros(shape, dtype=bool)
        for g in group:
            if g.setup.id in self._cut_out:
                left = np.where(there & ~part, self._tabs(f, g), 0)
                tabs |= left == 1
                name, _ = ndimage.label(there & (left == 0))
                solid &= np.isin(name, np.unique(name[part & there])) & (name > 0) | (left == 2)
        above = np.where(solid, np.where(part, top - f.top, length), 0.0)
        below = np.where(solid & part, f.bottom - bottom, 0.0)
        told = self._told_by_steps(f, group, f.xs[None, :], f.ys[:, None], top, bottom)
        above[told] = below[told] = 0.0
        out, seen, skins, on_walls = [], np.zeros(shape, dtype=bool), set(), self._on_walls(f, group, run)
        near, walls_n = f.off == OUTSIDE[0], int(f.wall.max(initial=0)) + 1
        covered = np.bincount(f.wall[near], on_walls[0][near] > OUTSIDE[0], walls_n) > 0.5 * np.bincount(f.wall[near], None, walls_n)
        opposite = next((g for g in group if g.matrix[2, :3] @ f.matrix[2, :3] < 0), None)
        for much, face, wall, sign in ((above, top, f.top, 1), (below, bottom, f.bottom, -1)):
            thick = self._thickness(much, face, wall, sign)
            name, n = ndimage.label(thick > OUTSIDE[0])
            parts, _ = ndimage.label(much > OUTSIDE[0], np.ones((3, 3)))
            if not n:
                continue
            worst, known = ndimage.maximum_position(thick, name, np.arange(1, n + 1)), set()
            for j, i in sorted(worst, key=lambda at: -thick[at]):
                value, piece = float(thick[j, i]), ("piece", parts[j, i])
                if value < 0.8 and part[j, i]:               # little enough for the grid, or for a steep wall, to have made it up
                    value, j, i = self._measured(f, name == name[j, i], thick, sign)
                if value <= OUTSIDE[0]:
                    name[name == name[j, i]] = 0             # and what the witnesses say there does count
                    continue
                if value < 3 * cell and covered.any():       # the grid sees a skin in bits, and it is all of one wall
                    far = np.hypot(f.w[:, 0] - f.xs[i], f.w[:, 1] - f.ys[j])
                    wall = f.wall[int(np.argmin(far))]
                    piece = ("wall", wall) if covered[wall] and far.min() < value + 2 * cell else piece
                if piece not in known:
                    known.add(piece)
                    out.append(self._left(f, opposite if sign < 0 and opposite else f, value, (f.xs[i], f.ys[j], face[j, i])))
            skins |= {k for what, k in known if what == "wall"}
            if name.any():
                beside = ndimage.distance_transform_edt(name == 0) * cell < NEAR
                seen |= (name > 0) | beside & np.isin(parts, np.unique(parts[name > 0])) & (parts > 0)
        if tabs.any():
            j, i = np.unravel_index(np.argmax(np.where(tabs, length, 0)), shape)
            out.append(Check("tabs_left", "info", Text("The tabs that hold the part are left: they are cut and filed by hand.",
                                                       "Quedan los puentes que sujetan la pieza: se cortan y se liman a mano."),
                             None, f.setup.id, tuple(round(float(c), 2) for c in (f.xs[i], f.ys[j], top[j, i])),
                             round(float(length[j, i]), 3)))
        told = ndimage.binary_dilation(tabs | seen, iterations=3)
        if tabs.any():                                       # beside the wall a tab ends as round as the tool, thinner than the grid sees
            foot = math.sqrt(2 * max(g.done[-1][0].r for g in group if g.tabs is not None) * cell)
            told |= ndimage.binary_dilation(tabs, iterations=math.ceil(foot / cell) + 1)
        return out + self._leftover_walls(f, on_walls, told, skins)

    def _true_ends(self, f: Field, run: list, there, part, top, bottom) -> None:
        """Where a setup that looks sideways cut a column, its end is only known to half a point of the grid of that one. Beside a face of
        the part, that decides whether what is left is thick or a skin on a wall: there the end is looked for in the moves."""
        cell = self.cell_mm
        if all(abs(abs(g.matrix[2, :3] @ f.matrix[2, :3]) - 1) < 1e-9 for g in run):
            return
        for face, wall, sign in ((top, f.top, 1), (bottom, f.bottom, -1)):
            high = ndimage.maximum_filter(np.where(part, wall * sign, GONE), 5)         # the face of the part beside it
            some = there & ~(part & (np.abs(face - wall) < cell)) & (np.abs(face * sign - high) < cell)
            name, n = ndimage.label(some, np.ones((3, 3)))
            for k, box in enumerate(ndimage.find_objects(name), 1):
                j, i = np.nonzero(name[box] == k)
                j, i = j + box[0].start, i + box[1].start
                full, free = face[j, i] - sign * cell, face[j, i] + sign * cell
                for _ in range(8):
                    middle = (full + free) / 2
                    left = self._left_at(f, np.column_stack([f.xs[i], f.ys[j], middle]))
                    full, free = np.where(left, middle, full), np.where(left, free, middle)
                face[j, i] = full

    def _tabs(self, f: Field, g: Field) -> np.ndarray:
        """On the grid of `f`, the `tabs` that `g` left."""
        if g.tabs is None:
            return np.zeros(f.length.shape, dtype=int)
        xy = f.grid()
        there = np.column_stack([xy, np.zeros(len(xy)), np.ones(len(xy))]) @ (g.matrix @ np.linalg.inv(f.matrix)).T
        i, j = g.index(there[:, :2])
        return g.tabs[j, i].reshape(f.length.shape)

    def _alone(self, g: Field) -> None:
        """The part, once it was cut out and taken off the board: without the frame, and the tabs already cut and filed by hand."""
        there, part = self.columns(g, self._run(g))[2].reshape(g.length.shape) > 0, g.length > 1e-6
        tabs = (self._tabs(g, g) % 2 > 0) & ~part
        name, _ = ndimage.label(there & ~tabs)
        gone = ~part & (tabs | ~np.isin(name, np.unique(name[part & there])) | (name == 0))
        g.h[gone] = GONE
        i, j = g.index(g.w)
        g.wh[(g.off > 0) & (g.wtop <= GONE) & (tabs[j, i] | gone[j, i] | (g.wh < g.h[j, i] - 1))] = GONE

    def _thickness(self, much, face, wall, sign: int) -> np.ndarray:
        """Of what is left over: its height, or how far the wall next to it is, if that is less. Right by a wall the grid does not know
        (that is for the witnesses): 0."""
        out, cell = np.zeros(much.shape), self.cell_mm
        some = much > OUTSIDE[0]
        if not some.any():
            return out
        level = np.where(some, np.round(face * sign / 0.25) * 0.25, 0)
        values = np.unique(level[some])
        if len(values) > 24:
            step = (values[-1] - values[0]) / 23
            level = np.where(some, np.round(face * sign / step) * step, 0)
            values = np.unique(level[some])
        for v in values:
            mine = some & (level == v)
            beside = wall * sign >= (face[mine] * sign).min() - DEPTH
            far = ndimage.distance_transform_edt(~beside) * cell if beside.any() else np.full(much.shape, np.inf)
            out[mine] = np.where(far[mine] > 1.5 * cell, np.minimum(much[mine], far[mine] - cell / 2), 0)
        return out

    def _on_walls(self, f: Field, group: list, run: list) -> tuple:
        """(how much is left over, its upper and lower ends) at the witnesses."""
        top, bottom, length = self.columns(f, run, witnesses=True)
        lower = f.surface.at(f.w, -1)
        much = np.where(length > 0, np.where(f.wtop > GONE, np.maximum(top - f.wtop, lower - bottom), length), 0.0)
        much[f.off < 0] = 0.0
        much[self._told_by_steps(f, group, f.w[:, 0], f.w[:, 1], top, bottom)] = 0.0
        return much, top, bottom

    def _told_by_steps(self, f: Field, group: list, x, y, top, bottom) -> np.ndarray:
        """Where what is left is what a step says that it leaves: a thread, or, in a bottom that is drawn flat, what the point of the drill
        does not take, which gets no higher than where its full diameter gets to."""
        out = np.zeros(top.shape, dtype=bool)
        for t, x0, y0, r, z in self._told:
            if t in group:
                to = f.matrix @ np.linalg.inv(t.matrix)
                q = to @ [x0, y0, z or 0.0, 1]
                here = (x - q[0]) ** 2 + (y - q[1]) ** 2 < r ** 2
                out |= here if z is None else here & (top < q[2] + DEPTH if to[2, 2] > 0 else bottom > q[2] - DEPTH)
        return out

    def _leftover_walls(self, f: Field, seen: tuple, told, skins: set) -> list:
        """What only the witnesses see: not where it is `told` already nor on the walls of `skins`, and of each wall its worst place."""
        much, top, bottom = seen
        i, j = f.index(f.w)
        much[told[j, i] | np.isin(f.wall, list(skins))] = 0.0
        thick = np.minimum(much, f.off)
        out, on_part = [], f.wtop > GONE
        while thick.max(initial=0.0) > OUTSIDE[0] - 1e-9:
            k = int(np.argmax(thick))
            z = max(top[k] - 0.05, bottom[k] + 0.001)
            if on_part[k]:                                   # over or under the part: the height at the witnesses is that of the grid
                real, z = max(self._over_face(f, *f.w[k], sign) for sign in (1, -1))
                much[k] = min(much[k], real)
                if real < OUTSIDE[0]:
                    thick[k] = 0.0
                    continue
            steps = np.linspace(0.005, 0.4, 80)              # the witnesses only say that it is more than 0.05, or than 0.15
            at = f.w[k] + f.out[k] * (steps - f.off[k])[:, None]
            there = self._left_at(f, np.column_stack([at, np.full(len(at), z)]))
            sideways = float(steps[there & (steps >= f.off[k])].max(initial=f.off[k]))
            out.append(self._left(f, f, min(float(much[k]), sideways), (*f.w[k], top[k])))
            thick[(f.wall == f.wall[k]) | (np.hypot(*(f.w - f.w[k]).T) < 3.0)] = 0.0
        return out

    def _measured(self, f: Field, there: np.ndarray, thick: np.ndarray, sign: int) -> tuple:
        """The worst of one patch and where it is (value, row, column), looked at in some of its points from the moves."""
        at = np.argwhere(there)
        at = at[np.argsort(-thick[there], kind="stable")][np.unique(np.linspace(0, len(at) - 1, 8).astype(int))]
        return max((min(float(thick[j, i]), self._over_face(f, f.xs[i], f.ys[j], sign)[0]), int(j), int(i)) for j, i in at)

    def _over_face(self, f: Field, x: float, y: float, sign: int) -> tuple:
        """What is left over (`sign` 1) or under (-1) the part, from the moves: (thickness square to its face, a height in it)."""
        d = 0.02
        around = f.surface.at(np.array([[x, y], [x - d, y], [x + d, y], [x, y - d], [x, y + d]]), sign)
        steps = np.linspace(0.005, 1.0, 200)
        left = self._left_at(f, np.column_stack([np.full(200, x), np.full(200, y), around[0] + sign * steps]))
        high = float(steps[int(np.argmin(left)) - 1]) if not left.all() else math.inf
        if not left[0]:
            return 0.0, around[0]
        slope = [min(abs(around[0] - around[k]), abs(around[0] - around[k + 1])) / d for k in (1, 3)]        # not over an edge
        return high / math.sqrt(1 + slope[0] ** 2 + slope[1] ** 2), around[0] + sign * 0.9 * min(high, 1.0)

    def _left(self, f: Field, told: Field, much: float, at: tuple) -> Check:
        p = told.matrix @ np.linalg.inv(f.matrix) @ [*at, 1]
        said = text("Material is left over here: {much} mm.", "Aquí sobra material: {much} mm.", much=round(much, 2))
        return Check("leftover", "warning", said, None, told.setup.id, tuple(round(float(c), 2) for c in p[:3]), round(much, 3))


class Found:
    """What goes wrong in an operation: of each thing, the worst place."""
    def __init__(self, op, setup):
        self.op, self.setup, self.worst, self.other = op, setup, {}, []

    def note(self, code: str, much: float, at: tuple, *more) -> None:
        if code not in self.worst or much > self.worst[code][0]:
            self.worst[code] = (much, tuple(round(float(c), 2) for c in at), more)

    def worse(self, code: str, much: float, f: Field, over: np.ndarray, j: slice, i: slice, z: float) -> None:
        if code not in self.worst or much > self.worst[code][0]:
            row, col = np.unravel_index(np.argmax(over), over.shape)
            self.note(code, much, (f.xs[i][col], f.ys[j][row], z))

    def checks(self) -> list:
        out = list(self.other)
        for code, (much, at, more) in self.worst.items():
            level, en, es = SAID[code]
            axis, needs, said = (*more, *(None,) * 3)[:3]
            values = {"much": round(much, 2), "axis": axis or "", "needs": round(needs) if needs else "", "ap": self.op.ap_mm, "said": said or ""}
            out.append(Check(SAME.get(code, code), level, text(en, es, **values), self.op.id, self.setup.id, at, round(much, 3)))
        return out


SAME = {"holder_hit": "shank_hit", "shank_rubs": "shank_hit", "no_hole": "plunge", "deeper": "deeper_than_ap",
        "much_deeper": "deeper_than_ap", "wider": "wider_than_ae", "much_wider": "wider_than_ae"}
SAID = {
    "rapid_in_material": ("error", "A rapid move goes through material: {much} mm deep.",
                          "Un movimiento rápido atraviesa material: {much} mm."),
    "plunge": ("warning", "The mill goes down into material straight, or more steeply than the ramp of the plan: {much} mm. Not all of "
               "them can cut like that.",
               "La fresa baja en el material a plomo, o con más pendiente que la rampa del plan: {much} mm. No todas saben cortar así."),
    "no_hole": ("error", "There is no hole here for the tap or the reamer, or it is not deep enough: it goes {much} mm into solid material "
                "and breaks.",
                "Aquí no hay agujero para el macho o el escariador, o es poco hondo: entra {much} mm en material macizo y se rompe."),
    "deeper": ("warning", "This step cuts up to {much} mm deep at once, and the plan says {ap} mm: watch the tool there.",
               "Este paso corta hasta {much} mm de hondo de una vez, y el plan dice {ap} mm: vigila ahí la herramienta."),
    "much_deeper": ("error", "This step cuts {much} mm deep at once, and the plan says {ap} mm: the tool may break or pull the part out.",
                    "Este paso corta {much} mm de hondo de una vez, y el plan dice {ap} mm: la herramienta se puede romper o arrancar la "
                    "pieza."),
    "wider": ("warning", "This step takes off at once up to {said} times what it should: a chip of {much} mm². Watch the tool there, and slow "
              "it down if it complains.",
              "Este paso arranca de una vez hasta {said} veces lo que le toca: una viruta de {much} mm². Vigila ahí la herramienta, y baja "
              "el avance si se queja."),
    "much_wider": ("error", "This step takes off at once {said} times what it should: a chip of {much} mm². It finds something that no step "
                   "before it has roughed, and the tool may break or pull the part out. Undo what you have changed by hand; and if you have "
                   "changed nothing, try another way of holding the part, or another tool.",
                   "Este paso arranca de una vez {said} veces lo que le toca: una viruta de {much} mm². Encuentra algo que ningún paso "
                   "anterior ha desbastado, y la herramienta se puede romper o arrancar la pieza. Deshaz lo que hayas cambiado a mano; y si "
                   "no has cambiado nada, prueba otra forma de sujetar la pieza u otra fresa."),
    "long_peck": ("error", "The drill goes {much} mm into material without coming out, and the step says {said} mm each time: it may break.",
                  "La broca entra {much} mm en el material sin salir, y el paso dice {said} mm cada vez: se puede partir."),
    "gouge": ("error", "The tool cuts into the part: {much} mm.", "La herramienta se mete en la pieza: {much} mm."),
    "shank_hit": ("error", "The shank of the tool hits material: its cutting length is {much} mm short.",
                  "El mango de la herramienta choca con el material: le faltan {much} mm de longitud de corte."),
    "holder_hit": ("error", "The tool holder hits material: the tool should stick out {much} mm more.",
                   "El portaherramientas choca con el material: la herramienta tendría que sobresalir {much} mm más."),
    "shank_rubs": ("warning", "The shank rubs on a wall {much} mm higher than the cutting length of the tool.",
                   "El mango roza con una pared {much} mm más alta que la longitud de corte de la herramienta."),
    "fixture_hit": ("error", "The tool hits a jaw or a clamp: it goes {much} mm into it.",
                    "La herramienta choca con una mordaza o una brida: se mete {much} mm."),
    "too_deep": ("error", "The tool goes {much} mm too low: into what holds the block, or into the table.",
                 "La herramienta baja {much} mm de más: llega a lo que sujeta el bloque o a la mesa."),
    "out_of_travel": ("error", "This setup needs {needs} mm in {axis}: {much} mm more than the machine has.",
                      "Este montaje necesita {needs} mm en {axis}: {much} mm más de los que tiene la máquina."),
}


# ---------------------------------------------------------------------------------------------------- small things
def shape_at(shape: Shape, xy: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return shape.lowest(xy[:, 0], xy[:, 1], a, b)


def near_way(x, y, a, b) -> np.ndarray:
    """How far some points are from the way of a move, seen from above."""
    d = b[:2] - a[:2]
    s = np.clip(((x - a[0]) * d[0] + (y - a[1]) * d[1]) / max(float(d @ d), 1e-12), 0, 1)
    return np.hypot(x - a[0] - s * d[0], y - a[1] - s * d[1])


def pieces(top: np.ndarray, bottom: np.ndarray) -> tuple:
    """(number of the piece each column belongs to, 0 if there is nothing, how many). Two columns side by side are of one piece if there is
    material in both at the same height."""
    there = top - bottom > FOIL
    beside = there[:, :-1] & there[:, 1:], there[:-1] & there[1:]
    joined = (beside[0] & (np.minimum(top[:, :-1], top[:, 1:]) - np.maximum(bottom[:, :-1], bottom[:, 1:]) > FOIL),
              beside[1] & (np.minimum(top[:-1], top[1:]) - np.maximum(bottom[:-1], bottom[1:]) > FOIL))
    if all((a == b).all() for a, b in zip(beside, joined)):
        return ndimage.label(there)
    at = np.arange(top.size).reshape(top.shape)
    a, b = np.concatenate([at[:, :-1][joined[0]], at[:-1][joined[1]]]), np.concatenate([at[:, 1:][joined[0]], at[1:][joined[1]]])
    label = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(top.size,) * 2), directed=False)[1].reshape(top.shape)
    used, name = np.unique(label[there], return_inverse=True)
    out = np.zeros(top.shape, dtype=int)
    out[there] = name + 1
    return out, len(used)


def holder_d(tool) -> float:
    return tool.holder_d_mm or HOLDER_D


def away(what: np.ndarray, cell: float) -> np.ndarray:
    """How far each point of the grid is from the nearest one of `what`."""
    return ndimage.distance_transform_edt(~what) * cell if what.any() else np.full(what.shape, np.inf)


def moved(solid: Manifold, matrix: np.ndarray) -> Manifold:
    return solid.transform(np.asarray(matrix, dtype=float)[:3])


def solid_under(f: Field) -> Manifold:
    """What is under the heights of a setup, as a closed mesh that goes past the block on all sides."""
    sx, sy, sz = f.setup.stock_mm
    xs, ys = np.concatenate([[min(-1.0, f.xs[0] - 1)], f.xs, [sx + 1]]), np.concatenate([[min(-1.0, f.ys[0] - 1)], f.ys, [sy + 1]])
    low = -sz - 60.0
    x, y = np.meshgrid(xs, ys)
    n, at = x.size, np.arange(x.size).reshape(x.shape)
    top = np.column_stack([x.ravel(), y.ravel(), np.maximum(np.pad(f.h, 1, mode="edge"), low + 1).ravel()])
    a, b, c, d = at[:-1, :-1].ravel(), at[:-1, 1:].ravel(), at[1:, 1:].ravel(), at[1:, :-1].ravel()
    rim = np.concatenate([at[0, :-1], at[:-1, -1], at[-1, :0:-1], at[:0:-1, 0]])
    after, base, middle = np.roll(rim, -1), n + np.arange(len(rim)), n + len(rim)
    last = np.roll(base, -1)
    points = np.concatenate([top, np.column_stack([top[rim, :2], np.full(len(rim), low)]),
                             [[(xs[0] + xs[-1]) / 2, (ys[0] + ys[-1]) / 2, low]]])
    faces = np.concatenate([np.column_stack(t) for t in ((a, b, c), (a, c, d), (rim, base, last), (rim, last, after),
                                                         (np.full(len(rim), middle), last, base))])
    solid = Manifold(Mesh64(vert_properties=points, tri_verts=faces.astype(np.uint64)))
    return solid.simplify(0.01)


def times(toolpath, op, machine) -> dict:
    """Minutes, at the feed of each move and at the rapid of the machine. The machine is taken as instantaneous: how it speeds up is not
    in its data, so with many short moves the real time is longer."""
    cut = fast = 0.0
    last = None
    for m in toolpath.moves:
        if last is not None:
            flat = math.hypot(m.x - last.x, m.y - last.y)
            if m.kind in ("cw", "ccw"):
                r = math.hypot(m.i, m.j)
                turn = (math.atan2(m.y - last.y - m.j, m.x - last.x - m.i) - math.atan2(-m.j, -m.i)) % (2 * math.pi)
                turn = turn if m.kind == "ccw" else 2 * math.pi - turn
                flat = r * (turn if flat > 1e-9 else 2 * math.pi)
            way = math.hypot(flat, m.z - last.z)
            if m.kind == "rapid":
                fast += way / machine.rapid_mm_min
            elif way:
                cut += way / min(m.f or op.feed_mm_min, machine.feed_max_mm_min)
        last = m
    return {"cut": cut, "rapid": fast}
