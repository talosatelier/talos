"""Writes the moves of an operation: how it goes from one cut to the next, how it goes down and how it follows a line."""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import LineString

from ..model import Move
from .ground import AIR, SIDE_AIR, TOUCH, disc

RAMP_DEG = 3.0          # if the operation does not say
SKIN = 0.3              # mm on a wall that may be cut at any depth: what a wider tool, or roughing, leaves on it
FAR = 30.0              # a link longer than this is quicker by going up


class Writer:
    def __init__(self, ground):
        self.g, self.op = ground, ground.op
        self.moves = []
        self.x = self.y = self.z = None
        self.ramp_deg = self.op.ramp_deg or RAMP_DEG
        self.slope = math.tan(math.radians(self.ramp_deg))
        self.f = self.op.feed_mm_min
        self.f_down = self.op.plunge_mm_min or self.op.feed_mm_min
        self.f_ramp = min(self.f, self.f_down / math.sin(math.radians(self.ramp_deg)))      # its vertical part is the plunge feed

    # ------------------------------------------------------------------------------------------------ single moves
    def _to(self, kind: str, x: float, y: float, z: float, f: float = 0.0, i: float = 0.0, j: float = 0.0) -> None:
        x, y, z = round(float(x), 4) + 0.0, round(float(y), 4) + 0.0, round(float(z), 4) + 0.0
        if kind in ("rapid", "feed") and (x, y, z) == (self.x, self.y, self.z):
            return
        if kind != "rapid" and self.z is not None and z < self.z:            # its vertical part: the plunge feed at most
            way = math.hypot(x - self.x, y - self.y)
            if kind != "feed":
                turn = math.atan2(y - self.y - j, x - self.x - i) - math.atan2(-j, -i)
                way = math.hypot(i, j) * ((turn if kind == "ccw" else -turn) % math.tau or math.tau)
            f = min(f, math.floor(10 * self.f_down * math.hypot(way, self.z - z) / (self.z - z) + 1e-6) / 10)
        self.moves.append(Move(kind, x, y, z, round(f, 1), round(i, 4) + 0.0, round(j, 4) + 0.0))
        self.x, self.y, self.z = x, y, z

    def rapid(self, x: float, y: float, z: float) -> None:
        self._to("rapid", x, y, z)

    def feed(self, x: float, y: float, z: float, f: float | None = None) -> None:
        self._to("feed", x, y, z, self.f if f is None else f)

    def arc(self, ccw: bool, x: float, y: float, z: float, cx: float, cy: float, f: float | None = None) -> None:
        self._to("ccw" if ccw else "cw", x, y, z, self.f if f is None else f, cx - self.x, cy - self.y)

    def circle(self, cx: float, cy: float, turns: float, z: float, ccw: bool = True, f: float | None = None) -> None:
        """Around (cx, cy) from where it is, going down evenly to z, in arcs of half a turn or less."""
        r, a = math.hypot(self.x - cx, self.y - cy), math.atan2(self.y - cy, self.x - cx)
        n, z0 = max(1, math.ceil(turns * 2 - 1e-9)), self.z
        step = (1 if ccw else -1) * turns * 2 * math.pi / n
        for k in range(1, n + 1):
            b = a + step * k
            self.arc(ccw, cx + r * math.cos(b), cy + r * math.sin(b), z0 + (z - z0) * k / n, cx, cy, f)

    # ------------------------------------------------------------------------------------------------ without cutting
    def finish(self) -> list:
        if self.moves:
            self.rapid(self.x, self.y, self.g.safe)
        return self.moves

    def approach(self, x: float, y: float, z: float) -> float:
        """In rapid to over (x, y), as low as the material lets it before cutting at z. Returns the height of the material there."""
        r = max(self.g.r, self.g.tool.shank_d_mm / 2) + SIDE_AIR
        if not self.moves:
            self.rapid(x, y, self.g.safe)
        elif (round(x, 4), round(y, 4)) != (self.x, self.y):
            over = self.g.height(LineString([(self.x, self.y), (x, y)]).buffer(r)) + AIR
            over = min(max(over, self.z), max(self.g.safe, self.z))
            self.rapid(self.x, self.y, over)
            self.rapid(x, y, over)
        top = self.g.height(disc(x, y, r))
        if max(top, z) + AIR < self.z:
            self.rapid(x, y, max(top, z) + AIR)
        return top

    def touches(self, x: float, y: float, z: float) -> bool:
        return not self.g.free(disc(x, y, self.g.probe), z)

    def height_under(self, x: float, y: float) -> float:
        """Of the material right under the tool."""
        return self.g.height(disc(x, y, self.g.probe))

    def layers(self, line, z: float) -> list:
        """The heights to go along a line at, down to z, so that no pass is deeper than `ap_mm`: only z, if there is no more than that over
        it. The skin of a wall does not count."""
        ap, under = self.op.ap_mm, line.buffer(max(self.g.r - SKIN, self.g.r / 2))
        if not ap or self.g.free(under, z + 1.1 * ap):
            return [z]
        top = self.g.height(under)
        n = max(1, math.ceil((top - z) / ap - 1e-6))
        return [top - (top - z) * k / n for k in range(1, n + 1)]

    def clear_to(self, x: float, y: float, z: float, forbidden, step: float = 0.0) -> bool:
        """Can it go straight at z from where it is, without coming near the part and with nothing to cut but a step of `step`?"""
        if self.z is None or abs(self.z - z) > 1e-6:
            return False
        way = LineString([(self.x, self.y), (x, y)])
        if way.length < 1e-6:
            return True
        if way.length > max(FAR, step) or way.intersects(forbidden):
            return False
        return way.length <= step or self.g.free(way.buffer(self.g.r - TOUCH), z)

    # ------------------------------------------------------------------------------------------------ along a line
    def follow(self, line, z: float, f: float | None = None) -> None:
        for x, y in np.asarray(line.coords)[:, :2]:
            self.feed(x, y, z, f)

    def ramp(self, line, top: float, z: float):
        """Down along `line` (closed: round and round; open: there and back) from `top` to z. Returns the line that is left to cut:
        a closed one, from where it touched down; an open one, whole."""
        drop = top - z
        if line.is_ring:
            at, left = 0.0, drop / self.slope
            xy = np.asarray(line.coords)[:, :2]
            along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
            while left > 1e-9:
                for k in range(1, len(xy)):
                    piece = along[k] - along[k - 1]
                    if piece <= 0:
                        continue
                    go = min(piece, left)
                    left -= go
                    x, y = xy[k - 1] + (xy[k] - xy[k - 1]) * go / piece
                    self.feed(x, y, z + max(left, 0) * self.slope, self.f_ramp)
                    if left <= 1e-9:
                        at = along[k - 1] + go
                        break
            return turned(line, at)
        reach = min(line.length, max(drop / self.slope / 2, 1e-3))
        there = shapely.ops.substring(line, 0, reach)
        ways = 2 * math.ceil(drop / self.slope / reach / 2 - 1e-9)
        total, done = ways * reach, 0.0
        for k in range(ways):
            xy = np.asarray((there if k % 2 == 0 else there.reverse()).coords)[:, :2]
            for a, b in zip(xy, xy[1:]):
                done += float(np.hypot(*(b - a)))
                self.feed(b[0], b[1], top - drop * min(1.0, done / total), self.f_ramp)
        return line

    def cut(self, line, z: float, extra: float = 0.0) -> None:
        """Follows the line at z and takes note of what it leaves free. `extra`: how much a closed line goes past where it began."""
        if extra and line.is_ring:
            line = LineString([*line.coords, *list(shapely.ops.substring(line, 0, min(extra, line.length / 2)).coords)[1:]])
        self.follow(line, z)
        self.g.cut(line, z)


def turned(ring, at: float):
    """The same closed line, starting `at` mm further on."""
    at %= ring.length
    if at < 1e-6 or ring.length - at < 1e-6:
        return ring
    a, b = shapely.ops.substring(ring, at, ring.length), shapely.ops.substring(ring, 0, at)
    return LineString([*a.coords, *list(b.coords)[1:]])
