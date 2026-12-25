"""`surface_finish`: rows over the sloped and curved faces, each point as low as the tool can go without cutting the part.

That height is exact over the mesh: the tool (a ball, or a flat end) is dropped on every face and edge under it. Where there is more over
the face than `ap_mm`, the same rows go first higher up, as many times as it takes."""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely import LineString, Point
from shapely.ops import unary_union

from .clear import limits, pieces
from .ground import polygons

CHORD = 0.001           # mm between two points of a row and the true height
STEP = 0.005            # two points this close with a jump between them are a wall
LIFT = 0.004            # all of it goes this much higher: more than what CHORD and FLAT may lower it
FLAT = 0.003            # of the simplified row
LINK = 3.0              # diameters: rows nearer than this are joined over the surface
RESTS = 0.003           # it still rests on a face with another one this much higher: a curve is drawn with triangles
STEEP = 1.0             # a face that goes up more than this from one row to the next needs rows the other way too
FINER = 3.0             # times as many rows, at most, where both ways are steep
RECENT = 40             # rows back that are looked at for a place where it is already cut
FALL = 0.3              # mm it may go straight down into what may be material
NARROW = 2.0            # mm: a level strip narrower than this, beside a curve, is a facet of it
GRID = 0.2              # mm between the points where it is known how much is left over the faces
STAYS = 0.1             # mm: less than this left on a face, because of the jaws, is not worth a word: the simulator does not say it either
SPARE = 1.1             # times `ap_mm`: with no more than that over the face, one pass
STRING = 20.0           # mm of short rows, one after another, that it goes down along
AROUND = 1.5            # mm a pass higher up begins before what it has to take, and ends after it: it comes in from the air
POINTS = 200            # that the tool is dropped on at a time: on a finely drawn face there are thousands of edges under each one
MANY = 5000             # points of an outline that are grown all together: 5000 may take 250 MB, and 10,000, 1 GB (executed)
JOINED = 200            # triangles at a time


class Dropper:
    """How low the tip of the tool can be at (x, y). `inner`: resting on faces and on edges between two of them, not on their border."""
    def __init__(self, triangles: np.ndarray, r: float, ball: bool, inner: bool = False):
        self.r, self.ball, self.inner = r, ball, inner
        n = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        size = np.linalg.norm(n, axis=1)
        triangles, n = triangles[size > 1e-12], n[size > 1e-12] / size[size > 1e-12, None]
        self._edges(triangles, n)
        up = n[:, 2] > 1e-6
        t, n = triangles[up], n[up]
        flat = np.hypot(n[:, 0], n[:, 1])
        lean = n[:, :2] if ball else np.divide(n[:, :2], flat[:, None], out=np.zeros_like(n[:, :2]), where=flat[:, None] > 1e-9)
        # The contact is at −r·lean from the axis: moving the face instead of the point, it is a question of being inside.
        self.faces = shapely.STRtree(shapely.polygons(t[:, :, :2] + r * lean[:, None, :]))
        self.plane = np.column_stack([-n[:, 0] / n[:, 2], -n[:, 1] / n[:, 2], (n * t[:, 0]).sum(axis=1) / n[:, 2]])
        self.touch = -r * lean
        self.over = r * n[:, 2] - r if ball else np.zeros(len(n))

    def _edges(self, t: np.ndarray, n: np.ndarray) -> None:
        """Only the ones the tool can rest on: not between faces that are one plane, make a valley or look down."""
        points, index = np.unique(np.round(t.reshape(-1, 3), 6), axis=0, return_inverse=True)
        index = index.reshape(-1, 3)
        ends = np.sort(np.concatenate([index[:, [0, 1]], index[:, [1, 2]], index[:, [2, 0]]]), axis=1)
        face = np.tile(np.arange(len(t)), 3)
        order = np.lexsort((ends[:, 1], ends[:, 0]))
        ends, face = ends[order], face[order]
        first = np.concatenate([[True], (np.diff(ends, axis=0) != 0).any(axis=1)])
        start = np.flatnonzero(first)
        count = np.diff(np.append(start, len(ends)))
        other = np.minimum(start + 1, len(ends) - 1)
        one, two = face[start], face[other]
        same = (count == 2) & ((n[one] * n[two]).sum(axis=1) > 1 - 1e-10)
        same |= (count == 2) & (n[one, 2] < 1e-9) & (n[two, 2] < 1e-9)
        beyond = ((t[two] - t[one, :1]) * n[one, None]).sum(axis=2)
        same |= (count == 2) & (beyond.max(axis=1) > 1e-7)
        if self.inner:
            same |= count == 1
        self.a, self.b = points[ends[start][~same][:, 0]], points[ends[start][~same][:, 1]]
        self.lines = shapely.STRtree(shapely.linestrings(np.stack([self.a[:, :2], self.b[:, :2]], axis=1)))

    def __call__(self, xy: np.ndarray, low: float) -> np.ndarray:
        out = np.full(len(xy), float(low))
        for k in range(0, len(xy), POINTS):
            out[k:k + POINTS] = self._some(xy[k:k + POINTS], low)
        return out

    def _some(self, xy: np.ndarray, low: float) -> np.ndarray:
        out, points = np.full(len(xy), float(low)), shapely.points(xy)
        p, f = self.faces.query(points, predicate="intersects")
        q = xy[p] + self.touch[f]
        np.maximum.at(out, p, self.plane[f, 0] * q[:, 0] + self.plane[f, 1] * q[:, 1] + self.plane[f, 2] + self.over[f])
        p, e = self.lines.query(points, predicate="dwithin", distance=self.r)
        a, d = self.a[e], self.b[e] - self.a[e]
        length = np.hypot(d[:, 0], d[:, 1])
        up = length < 1e-9                           # a vertical edge: its upper end
        unit = np.divide(d[:, :2], length[:, None], out=np.zeros_like(d[:, :2]), where=~up[:, None])
        rel = xy[p] - a[:, :2]
        s = (rel * unit).sum(axis=1)
        half = np.sqrt(np.maximum(self.r ** 2 - np.maximum((rel ** 2).sum(axis=1) - s ** 2, 0), 0))
        slope = np.divide(d[:, 2], length, out=np.zeros(len(d)), where=~up)
        shift = half * (slope / np.sqrt(1 + slope ** 2) if self.ball else np.sign(slope))
        at = np.clip(s + shift, 0, length)
        inside = np.abs(at - s) <= half + 1e-12
        z = np.where(up, np.maximum(a[:, 2], self.b[e][:, 2]), a[:, 2] + slope * at)
        if self.ball:
            z = z + np.sqrt(np.maximum(half ** 2 - (at - s) ** 2, 0)) - self.r
        np.maximum.at(out, p[inside], z[inside])
        return out


class Left:
    """What is left of the material, as the rows take it off: to know how deep the next one is going to cut."""
    def __init__(self, g):
        if hasattr(g.stock, "h"):
            k = max(1, round(GRID / g.stock.cell))
            self.xs, self.ys, self.h = g.stock.xs[::k], g.stock.ys[::k], g.stock.h[::k, ::k].copy()
        else:
            x0, y0, (x1, y1, _) = 0.0, 0.0, g.setup.stock_mm
            self.xs, self.ys = np.arange(x0 + GRID / 2, x1, GRID), np.arange(y0 + GRID / 2, y1, GRID)
            mesh, low = g.stock.to_mesh64(), -g.setup.stock_mm[2]
            top = Dropper(np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)], 1e-6, False)
            self.h = top(np.array([(x, y) for y in self.ys for x in self.xs]), low).reshape(len(self.ys), len(self.xs))
        self.cell, self.r, self.nose, self.flat = self.xs[1] - self.xs[0], g.r, g.nose, g.flat
        n = math.ceil(self.r / self.cell) + 1
        i, j = np.meshgrid(np.arange(-n, n + 1), np.arange(-n, n + 1))
        near = np.hypot(i, j) * self.cell < self.r + self.cell
        self.i, self.j = i[near], j[near]

    def _under(self, path: np.ndarray):
        """For some points of the path at a time: (which, rows and columns under the tool, how high its edge is there)."""
        for k in range(0, len(path), 1000):
            p = path[k:k + 1000]
            i, j = np.rint((p[:, 0] - self.xs[0]) / self.cell).astype(int), np.rint((p[:, 1] - self.ys[0]) / self.cell).astype(int)
            i, j = i[:, None] + self.i, j[:, None] + self.j
            d = np.hypot(self.xs[0] + i * self.cell - p[:, :1], self.ys[0] + j * self.cell - p[:, 1:2])
            there = (d <= self.r) & (i >= 0) & (j >= 0) & (i < len(self.xs)) & (j < len(self.ys))
            up = self.nose - np.sqrt(np.maximum(self.nose ** 2 - np.maximum(d - self.flat, 0) ** 2, 0))
            yield slice(k, k + 1000), np.where(there, j, 0), np.where(there, i, 0), np.where(there, p[:, 2:] + up, np.inf)

    def over(self, path: np.ndarray) -> np.ndarray:
        """How deep the tool is in the material at each point of a path."""
        out = np.zeros(len(path))
        for some, j, i, edge in self._under(path):
            out[some] = (self.h[j, i] - edge).max(axis=1)
        return out

    def cut(self, path: np.ndarray) -> None:
        for _, j, i, edge in self._under(path):
            np.minimum.at(self.h, (j, i), edge)


def over_surface(drop: Dropper, lines: list, low: float, step: float, mine: Dropper | None = None) -> list:
    """Each line, lifted onto the surface: [(line, array of (x, y, z))], with points only where they are needed. With `mine`, only the
    stretches where the tool rests on those faces: beyond them there may be a wall, or a hole that is not drilled yet, to fall down."""
    along = [np.linspace(0, line.length, max(2, math.ceil(line.length / step) + 1)) for line in lines]
    which = np.concatenate([np.full(len(s), i) for i, s in enumerate(along)])
    s = np.concatenate(along)
    shapes = np.asarray(lines, dtype=object)

    def heights(which, s, drop=drop):
        return drop(shapely.get_coordinates(shapely.line_interpolate_point(shapes[which], s)), low)

    z = heights(which, s)
    while True:                          # a point more in the middle of what is still long
        gap = np.diff(s)
        long = (np.diff(which) == 0) & (np.hypot(gap, np.diff(z)) > step * 1.01) & (gap > STEP)
        if not long.any():
            break
        i = np.flatnonzero(long)
        new = (s[i] + s[i + 1]) / 2
        z = np.insert(z, i + 1, heights(which[i], new))
        s, which = np.insert(s, i + 1, new), np.insert(which, i + 1, which[i])
    rests = np.ones(len(s), dtype=bool)
    if mine is not None:
        rests = heights(which, s, mine) > np.maximum(z - RESTS, low + 1e-6)
        near = (np.diff(which) == 0) & (np.abs(np.diff(z)) < 2 * np.diff(s) + 1e-9)          # and one point more to each side
        rests = rests | np.append(False, rests[:-1] & near) | np.append(rests[1:] & near, False)
    out = []
    for i, line in enumerate(lines):
        for run in np.split(np.flatnonzero(which == i), np.flatnonzero(np.diff(rests[which == i])) + 1):
            if not rests[run[0]] or len(run) < 2:
                continue
            d, h, profile = s[run], z[run], []
            for k in range(len(d)):
                if k and abs(h[k] - h[k - 1]) > 1.5 * (d[k] - d[k - 1]) and d[k] - d[k - 1] <= STEP:      # a wall: straight up or down
                    profile.append((d[k - 1], h[k]) if h[k] > h[k - 1] else (d[k], h[k - 1]))
                profile.append((d[k], h[k]))
            profile = np.asarray(LineString(profile).simplify(FLAT).coords)
            xy = shapely.get_coordinates(shapely.line_interpolate_point(line, profile[:, 0]))
            out.append((i, np.column_stack([xy, profile[:, 1] + LIFT])))
    return out


def with_narrow_flats(g, sloped: np.ndarray) -> np.ndarray:
    """The sloped faces, and the level ones that are only a facet of a curve: the strip at the bottom of a groove drawn with triangles."""
    flat = np.flatnonzero((g.nz > 0.99999) & (g.area > 0))
    if not len(flat):
        return sloped
    shapes = shapely.polygons(g.tri[flat][:, :, :2])
    around, out = unary_union(shapely.polygons(g.tri[sloped][:, :, :2]).tolist()).buffer(1e-3), sloped.copy()
    heights = np.round(g.tri[flat][:, :, 2].mean(axis=1), 3)
    for z in np.unique(heights):
        for p in polygons(unary_union(shapes[heights == z].tolist()).buffer(1e-4)):
            if p.buffer(-NARROW / 2).is_empty and p.intersects(around):
                out[flat[(heights == z) & shapely.contains(p, shapely.centroid(shapes))]] = True
    return out


def surface_finish(g, w) -> None:
    op, (top, low) = g.op, limits(g)
    r, step = g.r, g.op.ae_mm or 0.1 * g.tool.d_mm
    ball = g.tool.kind == "ball"
    mine = (g.nz > 0.02) & (g.nz < 0.99999) & (g.tri[:, :, 2].max(axis=1) > low + 0.01) & (g.tri[:, :, 2].min(axis=1) < top - 0.01)
    if not mine.any():
        g.say("no_surface", "warning", "The part has no sloped or curved face here.",
              "La pieza no tiene aquí ninguna cara inclinada ni curva.")
        return
    mine = with_narrow_flats(g, mine)
    faces = g.tri[mine]
    n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    n /= np.linalg.norm(n, axis=1)[:, None]
    low = max(low, float((faces[:, :, 2].min(axis=1) - r * (1 - n[:, 2])).min()) - 1e-3)
    lean = np.abs(n[:, :2]) / n[:, 2:]                           # how much each face goes up along x and along y
    drops, left = (Dropper(g.tri, r, ball), Dropper(faces, r, ball, inner=True)), Left(g)

    def region(some: np.ndarray):
        """Where the axis is while the tool touches those faces: not over them, if it is a ball. On a curve drawn with many triangles they come
        apart in thousands of slivers, and to grow them together takes gigabytes: then each is grown on its own, and joined later."""
        t, moved = faces[some][:, :, :2], faces[some][:, :, :2] + r * n[some][:, None, :2]
        shapes = shapely.polygons(np.concatenate([t, moved]) if ball else t)
        whole = unary_union(shapes.tolist())
        if shapely.get_num_coordinates(whole) <= MANY:
            return whole.buffer(step / 2)
        grown = (shapely.buffer(shapes[k:k + JOINED], step / 2, quad_segs=16) for k in range(0, len(shapes), JOINED))
        return unary_union([shapely.union_all(few) for few in grown])

    middle, area, missed = faces[:, :, :2].mean(axis=1), g.area[mine], []
    axis = middle + r * n[:, :2] if ball else middle
    tip = faces[:, :, 2].mean(axis=1) - (r * (1 - n[:, 2]) if ball else 0)
    held = np.flatnonzero(g.held_off(np.column_stack([axis, tip])) * n[:, 2] > STAYS)          # what stays on the face, not over it
    if area[held].sum() > 0.5:
        at = faces[held[np.argmax(area[held])]].mean(axis=0)
        g.say("clamp_in_the_way", "warning", "A clamp or a jaw keeps the tool away from this sloped or curved face, and something is left there. "
              "Move the clamp; in a vise, a higher block is held lower down.",
              "Una brida o una mordaza no deja llegar a esta cara inclinada o curva, y ahí queda material. Mueve la brida; en la mordaza, un "
              "bloque más alto se coge más abajo.", at)
    for patch in polygons(region(np.arange(len(faces)))):
        inside = shapely.contains_xy(patch, middle[:, 0], middle[:, 1])
        size = np.abs(n[inside] * g.area[mine][inside, None]).sum(axis=0)
        lying = bool(size[0] >= size[1])                         # rows up and down the slope: the scallops are lower
        if not over_patch(g, w, patch, drops, left, low, step, lying) and inside.any():
            missed.append(faces[np.flatnonzero(inside)[np.argmax(area[inside])]].mean(axis=0))
        aside = np.flatnonzero(inside & (lean[:, 1 if lying else 0] > STEEP))       # they go down from one row to the next: across too
        for bit in polygons(region(aside)) if len(aside) else []:
            here = aside[shapely.contains_xy(bit, middle[aside, 0], middle[aside, 1])]
            still = float(np.percentile(lean[here, 0 if lying else 1], 90)) if len(here) else 0.0
            over_patch(g, w, bit, drops, left, low, step / min(FINER, math.hypot(1, still)), not lying)
    for at in missed:
        g.say("not_reached", "info" if w.moves else "warning",
              "The {d} mm tool does not get down to this sloped or curved face.",
              "La herramienta de {d} mm no baja hasta esta cara inclinada o curva.", at, d=g.tool.d_mm)


def over_patch(g, w, region, drops: tuple, left: Left, low: float, step: float, lying: bool) -> bool:
    """Row by row, and as many times as it takes. False if the tool does not touch those faces anywhere: something higher is in its way."""
    x0, y0, x1, y1 = region.bounds
    a0, a1, b0, b1 = (x0, x1, y0, y1) if lying else (y0, y1, x0, x1)
    count, lines = max(1, math.ceil((b1 - b0) / step)), []
    for i in range(count + 1):
        b = b0 + (b1 - b0) * min(max(i / count, 1e-4), 1 - 1e-4)
        row = LineString([(a0 - 1, b), (a1 + 1, b)] if lying else [(b, a0 - 1), (b, a1 + 1)])
        row = row if i % 2 == 0 else row.reverse()
        cut = [p for p in pieces(row.intersection(region)) if p.length > 0.02]
        lines += sorted(cut, key=lambda p, row=row: row.project(Point(p.coords[0])))
    if not lines:
        return False
    fine, (drop, mine), ap = math.sqrt(8 * g.r * CHORD), drops, g.op.ap_mm or math.inf
    whole = [dense(path, 0.5) for _, path in over_surface(drop, lines, low, fine, mine)]
    runs = [path[some[0]:some[-1] + 1] for path in whole for some in together(g.held_off(path) == 0) if len(some) > 1]     # not the jaws
    deep = [left.over(path) for path in runs]
    most = max((d.max() for d in deep), default=0.0)
    for k in range(0 if most <= SPARE * ap else math.ceil(most / ap) - 1, 0, -1):                   # each time what is left over k passes
        some = [path[a:b] + (0, 0, k * ap) for path, d in zip(runs, deep) for a, b in stretches(path, d > k * ap)]
        go_over(g, w, some, k * ap, drop, left, low, fine, step)
        deep = [left.over(path) for path in runs]
    go_over(g, w, runs, 0.0, drop, left, low, fine, step)
    return bool(whole)


def together(some: np.ndarray) -> list:
    """The indexes of what is marked, in runs without a gap."""
    at = np.flatnonzero(some)
    return np.split(at, np.flatnonzero(np.diff(at) > 1) + 1) if len(at) else []


def stretches(path: np.ndarray, some: np.ndarray) -> list:
    """[(from, to)] of the points marked in a path, and those up to AROUND mm before and after."""
    along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(path[:, :2], axis=0).T))])
    out = []
    for run in together(some):
        a, b = np.searchsorted(along, along[run[0]] - AROUND), np.searchsorted(along, along[run[-1]] + AROUND, side="right")
        if out and a <= out[-1][1]:
            a = out.pop()[0]
        out.append((int(a), int(b)))
    return [(a, b) for a, b in out if b - a > 1]


def go_over(g, w, runs: list, lift: float, drop: Dropper, left: Left, low: float, fine: float, step: float) -> None:
    """The rows one after another, `lift` over the face. None goes down into more than `ap_mm`: what cannot be begun is left as it is."""
    done, last, short, most, beside = [], None, [], SPARE * (g.op.ap_mm or math.inf), max(2.1 * step, g.r)

    def free(a, way, b) -> bool:
        return not g.held_off(dense(np.array([a, *way, b]), 0.5)).any()

    def links(pairs: list, longest: float) -> list:
        ways = joined(drop, [(a - (0, 0, lift), b - (0, 0, lift)) for a, b in pairs], low, fine, longest)
        ways = [None if way is None or not free(a, way + (0, 0, lift), b) else way + (0, 0, lift) for way, (a, b) in zip(ways, pairs)]
        return [None if way is None or (len(way) and left.over(way).max() > most) else way for way in ways]

    def strung(k: int) -> tuple:
        """The short row k and those that follow it, each time the nearest, as a single one: (it, which). In the bottom of a groove, or in
        the round foot of a wall, as wide as the tool, each row is too short to go down along it, but not all of them together."""
        path, some, starts = short[k], [k], np.array([q[0, :2] for q in short])
        while np.hypot(*np.diff(path[:, :2], axis=0).T).sum() < STRING:
            far = np.hypot(*(starts - path[-1, :2]).T)
            far[[*made, *some]] = math.inf
            n = int(np.argmin(far))
            way = links([(path[-1], short[n][0])], beside)[0] if far[n] <= beside else None
            if way is None:
                break
            path, some = np.concatenate([path, way, short[n]]), [*some, n]
        return path, some

    ways, made = links([(p[-1], q[0]) for p, q in zip(runs, runs[1:])], LINK * g.tool.d_mm), set()
    for again in (False, True):                              # the short ones that have to wait for those beside them go at the end
        for k, path in enumerate(short if again else runs):
            if again and k in made:
                continue
            start, gap = path[0], math.inf
            link = ways[k - 1] if last is not None and not again and last is runs[k - 1] else None
            if link is None and done:                        # down beside it, where a row has already been, and from there
                been = np.concatenate(done if again else done[-RECENT:])
                gaps = np.hypot(*(been[:, :2] - start[:2]).T)
                near, gap = been[int(np.argmin(gaps))], float(gaps.min())
                link = links([(near, start)], beside if again else 2.1 * step)[0]
                if link is not None:
                    w.approach(*near)
                    w.feed(*near, w.f_down)
            if link is None:
                path, some = strung(k) if again else (path, [])
                if not come_down(g, w, path, left, again and gap > 1.5 * step, len(some) > 1):
                    short += [] if again else [path]
                    continue
                made.update(some)
            for x, y, z in path if link is None else [*link, *path]:
                w.feed(x, y, z)
            left.cut(path)
            done.append(path)
            last = path


def dense(path: np.ndarray, step: float) -> np.ndarray:
    """The points of a path, no further apart than `step`."""
    parts = [np.linspace(p, q, max(1, math.ceil(math.dist(p, q) / step)), endpoint=False) for p, q in zip(path, path[1:])]
    return np.concatenate([*parts, path[-1:]])


def joined(drop: Dropper, pairs: list, low: float, fine: float, longest: float) -> list:
    """Of each (a, b), the way from one to the other over the surface; or None: too long, or it would fall down a wall or into a hole."""
    out, lines = [None] * len(pairs), {}
    for k, (a, b) in enumerate(pairs):
        line = LineString([a[:2], b[:2]])
        if line.length < 1e-6:
            out[k] = np.asarray([b]) if a[2] - b[2] < FALL else None
        elif line.length <= longest:
            lines[k] = line
    for (_, way), k in zip(over_surface(drop, list(lines.values()), low, fine) if lines else [], lines):
        a, b = pairs[k]
        way = np.concatenate([[a], way, [b]])
        falls = -np.diff(way[:, 2])
        steep = falls > 3 * np.hypot(*np.diff(way[:, :2], axis=0).T)
        if falls[steep].sum() <= FALL and way[:, 2].min() >= min(a[2], b[2]) - FALL:
            out[k] = way[1:-1]
    return out


def come_down(g, w, path: np.ndarray, left: Left, tell: bool, bent: bool = False) -> bool:
    """To the beginning of a row; if there is much material over it, there and back along the row itself (`bent`: which is not straight).
    False if it is too short."""
    x, y, z = path[0]
    travel = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(path[:, :2], axis=0).T))])
    near = GRID / 2                                          # between two points of the grid there may be more, on a slope
    top = z + max(float(left.over(path[0] + np.array([(0, 0, 0), (near, 0, 0), (-near, 0, 0), (0, near, 0), (0, -near, 0)])).max()), 0.0)
    straight = top - z < FALL or g.op.entry == "plunge"
    if not straight and travel[-1] < 1.0:
        if tell:
            g.say("no_way_in", "info", "There is no room here for the tool to go down little by little: it is left.",
                  "Aquí no hay sitio para que la herramienta baje poco a poco: se deja.", (x, y, z))
        return False
    w.approach(x, y, z)
    if straight:
        w.feed(x, y, z, w.f_down)
        return True
    top += 0.2
    if top < w.z:
        w.feed(x, y, top, w.f_down)
    part = path[travel <= max(20.0, travel[1])]
    way, lowest, highest = 0.0, float(part[:, 2].min()), float(part[:, 2].max())
    whole = float(np.hypot(*(part[-1] - part[0])[:2]))
    while top - way * w.slope > lowest:
        for line in (part, part[::-1]):
            if not bent and top - (way + whole) * w.slope > highest:         # still over all of it: a row is straight
                line = line[[0, -1]]
            for p, q in zip(line, line[1:]):
                way += float(np.hypot(*(q - p)[:2]))
                w.feed(q[0], q[1], max(q[2], top - way * w.slope), w.f_ramp)
    return True
