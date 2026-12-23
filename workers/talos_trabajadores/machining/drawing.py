"""The dimensioned drawing of a part and its thumbnail, as data (contracts/machining/README.md, «A drawing»): front, plan and left side in
first angle, hidden lines dashed, overall sizes, each hole placed from the corner of the part and named once per group.

OCCT says which edges are seen. Its answer comes in many pieces, some on top of others: here they are joined on the line or the circle they
belong to, and a hidden piece under a visible one is not drawn."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepLib import BRepLib
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Line
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS

from ..comun import solido as S
from .model import Features, Hole, Text

SCALES = (10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05)        # ISO 5455
ROOM = (200.0, 130.0)              # mm of paper for the three views together, without their dimensions
GAP = 8.0                          # between views
SIZE, SMALL = 3.5, 2.8             # height of the texts
WIDE = 0.62                        # a letter is at most this wide by its height
SAME = 0.02                        # mm of the part
TURN = 2 * math.pi
THUMB, THUMB_BYTES = 60.0, 6000


@dataclass(frozen=True)
class _Sight:
    """From where a view is looked at."""
    towards: tuple                 # to whoever looks
    right: tuple
    title: Text

    def flat(self, p) -> tuple:
        up = np.cross(self.towards, self.right)
        return float(np.dot(p, self.right)), float(np.dot(p, up))


FRONT = _Sight((0, -1, 0), (1, 0, 0), Text("Front", "Alzado"))
TOP = _Sight((0, 0, 1), (1, 0, 0), Text("Top", "Planta"))
LEFT = _Sight((-1, 0, 0), (0, -1, 0), Text("Left side", "Perfil izquierdo"))
CORNER = _Sight((1 / math.sqrt(3), -1 / math.sqrt(3), 1 / math.sqrt(3)), (1 / math.sqrt(2), 1 / math.sqrt(2), 0), Text("", ""))


# ------------------------------------------------------------------------------------------------------------------ what is seen
class _Line:
    """A straight line of the paper: point = foot + t · direction."""

    def __init__(self, a, b):
        d = np.subtract(b, a) / math.dist(a, b)
        self.d = d if (d[0], d[1]) > (1e-9, 0) or (abs(d[0]) <= 1e-9 and d[1] > 0) else -d
        self.off = float(self.d[0] * a[1] - self.d[1] * a[0])
        self.pieces: list = []

    def same(self, o) -> bool:
        return isinstance(o, _Line) and abs(self.d[0] * o.d[1] - self.d[1] * o.d[0]) < 1e-4 and abs(self.off - o.off) < SAME

    def add(self, a, b):
        self.pieces.append(tuple(sorted((float(self.d @ a), float(self.d @ b)))))

    def at(self, t) -> tuple:
        return (self.d[0] * t - self.d[1] * self.off, self.d[1] * t + self.d[0] * self.off)

    def runs(self, less=()) -> list:
        return _minus(_union(self.pieces), less)

    def draw(self, a, b) -> list:
        return [("M", self.at(a)), ("L", self.at(b))]


class _Oval:
    """A circle or an ellipse of the paper; the pieces, in its own angle from the long axis."""

    def __init__(self, centre, a, b, turn):
        self.c, self.a, self.b, self.turn = centre, a, b, turn % math.pi if a - b > SAME else 0.0
        self.pieces: list = []

    def same(self, o) -> bool:
        return (isinstance(o, _Oval) and math.dist(self.c, o.c) < SAME and abs(self.a - o.a) < SAME and abs(self.b - o.b) < SAME
                and abs(math.sin(self.turn - o.turn)) < 1e-3)

    def angle(self, p) -> float:
        x, y = p[0] - self.c[0], p[1] - self.c[1]
        c, s = math.cos(self.turn), math.sin(self.turn)
        return math.atan2((y * c - x * s) / self.b, (x * c + y * s) / self.a) % TURN

    def add(self, first, middle, last, span):
        """The arc that goes from first to last through middle, `span` radians."""
        if span > TURN - 1e-6:
            self.pieces.append((0.0, TURN))
            return
        a = self.angle(first if abs((self.angle(middle) - self.angle(first)) % TURN - span / 2) < 0.1 else last)
        self.pieces += [(a, a + span)] if a + span <= TURN else [(a, TURN), (0.0, a + span - TURN)]

    def at(self, t) -> tuple:
        x, y = self.a * math.cos(t), self.b * math.sin(t)
        c, s = math.cos(self.turn), math.sin(self.turn)
        return self.c[0] + x * c - y * s, self.c[1] + x * s + y * c

    def runs(self, less=()) -> list:
        out = _minus(_union(self.pieces, 1e-3), less)
        if len(out) > 1 and out[0][0] < 1e-3 and out[-1][1] > TURN - 1e-3:            # it goes through the start of the angles
            out = out[1:-1] + [(out[-1][0], TURN + out[0][1])]
        return out

    def draw(self, a, b) -> list:
        if b - a > TURN - 1e-3:
            return [("M", self.at(a)), *(("A", self.at(t), self, False) for t in (a + math.pi, a + TURN)), ("Z",)]
        n = math.ceil((b - a) / 1.8)                 # near half a turn, rounding the ends would move the centre
        return [("M", self.at(a)), *(("A", self.at(a + (b - a) * k / n), self, False) for k in range(1, n + 1))]


class _Free:
    """Any other curve, as chords."""

    def __init__(self, points):
        self.points, self.pieces = points, [(0.0, 1.0)]

    def same(self, o) -> bool:
        if not isinstance(o, _Free):
            return False
        ends = [(self.points[0], self.points[-1]), (o.points[0], o.points[-1])]
        near = any(math.dist(ends[0][0], e[0]) < SAME and math.dist(ends[0][1], e[1]) < SAME for e in (ends[1], ends[1][::-1]))
        return near and math.dist(self.points[len(self.points) // 2], o.points[len(o.points) // 2]) < 10 * SAME

    def runs(self, less=()) -> list:
        return [] if less else [(0.0, 1.0)]

    def draw(self, a, b) -> list:
        return [("M", self.points[0])] + [("L", p) for p in self.points[1:]]


def _union(pieces, tolerance=SAME) -> list:
    out: list = []
    for a, b in sorted(pieces):
        if out and a <= out[-1][1] + tolerance:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _minus(pieces, less) -> list:
    for u, v in less:
        pieces = [q for a, b in pieces for q in ((a, min(b, u)), (max(a, v), b)) if q[1] - q[0] > SAME]
    return pieces


def _edges(compounds, chord) -> list:
    """The carriers of those edges, each with its pieces."""
    out: list = []

    def carrier(new):
        for c in out:
            if c.same(new):
                return c
        out.append(new)
        return new
    for comp in compounds:
        if comp is None or comp.IsNull():
            continue
        BRepLib.BuildCurves3d_s(comp)
        for e in S._todas(comp, TopAbs_EDGE):
            c = BRepAdaptor_Curve(TopoDS.Edge_s(e))
            t0, t1, kind = c.FirstParameter(), c.LastParameter(), c.GetType()
            ends = [(c.Value(t).X(), c.Value(t).Y()) for t in (t0, (t0 + t1) / 2, t1)]
            if kind in (GeomAbs_Circle, GeomAbs_Ellipse):
                g = c.Circle() if kind == GeomAbs_Circle else c.Ellipse()
                a, b = (g.Radius(), g.Radius()) if kind == GeomAbs_Circle else (g.MajorRadius(), g.MinorRadius())
                if b > SAME:
                    x = g.XAxis().Direction()
                    carrier(_Oval((g.Location().X(), g.Location().Y()), a, b, math.atan2(x.Y(), x.X()))).add(*ends, abs(t1 - t0))
                    continue
            points = [ends[0], ends[2]]
            if kind != GeomAbs_Line:
                q = GCPnts_QuasiUniformDeflection(c, chord)
                points = [(q.Value(i).X(), q.Value(i).Y()) for i in range(1, q.NbPoints() + 1)]
            p = np.array(points)
            box = np.ptp(p, axis=0)
            if math.hypot(*box) < SAME:
                continue
            far = p[[np.lexsort((p[:, 1], p[:, 0]))[0], np.lexsort((p[:, 1], p[:, 0]))[-1]]] if box[0] >= box[1] \
                else p[[p[:, 1].argmin(), p[:, 1].argmax()]]
            d = far[1] - far[0]
            if np.abs(d[0] * (p[:, 1] - far[0][1]) - d[1] * (p[:, 0] - far[0][0])).max() < SAME * np.linalg.norm(d):
                carrier(_Line(*far)).add(*far)                                        # a circle seen edgewise is a line
            else:
                carrier(_Free(points))
    return out


def _seen(shape, sight: _Sight, chord: float) -> tuple:
    """([visible strokes], [hidden strokes]) in mm of the part, Y upwards; each stroke, a list of ("M" | "L", point), ("Z",) and
    ("A", point, its oval, clockwise): arcs of less than half a turn, or exactly half."""
    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*sight.towards), gp_Dir(*sight.right))))
    algo.Update()
    algo.Hide()
    h = HLRBRep_HLRToShape(algo)
    visible = _edges((h.VCompound(), h.OutLineVCompound()), chord)
    strokes, dashed = [s for c in visible for s in (c.draw(*r) for r in c.runs())], []
    for c in _edges((h.HCompound(), h.OutLineHCompound()), chord):
        over = [r for v in visible if v.same(c) for r in v.runs()]
        if isinstance(c, _Oval):
            over = [q for a, b in over for q in ([(a, b)] if b <= TURN + 1e-9 else [(a, TURN), (0.0, b - TURN)])]
        dashed += [c.draw(*r) for r in c.runs(over)]
    return _chained(strokes), _chained(dashed)


def _back(stroke) -> list:
    """The same stroke the other way round."""
    points = [s[1] for s in stroke]
    out = [("M", points[-1])]
    for i in range(len(stroke) - 1, 0, -1):
        s = stroke[i]
        out.append(("A", points[i - 1], s[2], not s[3]) if s[0] == "A" else ("L", points[i - 1]))
    return out


def _chained(strokes) -> list:
    """The strokes that follow one another, in one."""
    def key(p):
        return round(p[0] / SAME / 2), round(p[1] / SAME / 2)
    closed = [s for s in strokes if s[-1][0] == "Z"]
    left = {i: s for i, s in enumerate(strokes) if s[-1][0] != "Z"}
    at: dict = {}
    for i, s in left.items():
        for p in (s[0][1], s[-1][1]):
            at.setdefault(key(p), []).append(i)
    out = []
    while left:
        i, s = next(iter(left.items()))
        del left[i]
        for _ in range(2):
            while True:
                more = [j for j in at.get(key(s[-1][1]), []) if j in left]
                if not more:
                    break
                n = left.pop(more[0])
                s = s + (n if key(n[0][1]) == key(s[-1][1]) else _back(n))[1:]
            s = _back(s)
        if len(s) > 2 and key(s[0][1]) == key(s[-1][1]):
            s = s + [("Z",)]
        out.append(s)
    return closed + out


def _n(x: float, digits: int) -> str:
    t = f"{x:.{digits}f}"
    t = t.rstrip("0").rstrip(".") if "." in t else t
    return "0" if t in ("-0", "") else t


def _path(strokes, scale, dx, dy, straight=0.0) -> str:
    """SVG `d` on paper: Y downwards. An arc that leaves its chord less than `straight` goes as a line."""
    out = []

    def put(p):
        return f"{_n(dx + scale * p[0], 2)} {_n(dy - scale * p[1], 2)}"
    for stroke in strokes:
        last = before = None
        for s in stroke:
            if s[0] == "Z":
                if out[-1][0] == "L" and out[-1][1:] == out_start:
                    out.pop()
                out.append("Z")
                continue
            p = put(s[1])
            if s[0] == "M":
                out_start = p
                out.append("M" + p)
            elif s[0] == "L" or scale * math.dist(before, s[1]) ** 2 * s[2].a < 8 * straight * s[2].b ** 2:
                if p != last:
                    out.append("L" + p)
            elif p != last:
                oval, back = s[2:]
                out.append(f"A{_n(scale * oval.a, 2)} {_n(scale * oval.b, 2)} {_n(-math.degrees(oval.turn), 1)} 0 {int(back)} {p}")
            last, before = p, s[1]
    return "".join(out)


# ------------------------------------------------------------------------------------------------------------------ what is written
def _es(x: float) -> str:
    return _n(x, 2).replace(".", ",")


def _number(x: float) -> Text:
    return Text(_n(x, 2), _es(x))


def _name(h: Hole) -> tuple:
    """(English, Spanish) of a hole: «M3», «Ø22 H7, 7 deep»."""
    en = h.thread or f"Ø{_n(h.d_mm, 2)}" + (f" {h.fit}" if h.fit else "")
    es = h.thread or f"Ø{_es(h.d_mm)}" + (f" {h.fit}" if h.fit else "")
    if h.bottom != "open":
        en, es = f"{en}, {_n(h.depth_mm, 2)} deep", f"{es}, {_es(h.depth_mm)} de hondo"
    return en, es


@dataclass
class _View:
    """A view with its dimensions, in mm of paper from the corner of the part it shows (Y downwards, so the view is in y ≤ 0)."""
    sight: _Sight
    strokes: tuple
    lo: tuple                      # corner of the part in this view, mm of the part
    size: tuple                    # mm of paper
    scale: float
    lines: list = field(default_factory=list)        # [(kind, [(x, y), …])]
    texts: list = field(default_factory=list)
    holes: dict = field(default_factory=dict)
    box: list = field(default_factory=list)          # [x0, y0, x1, y1] with everything

    def paper(self, p) -> tuple:
        x, y = self.sight.flat(p)
        return (x - self.lo[0]) * self.scale, -(y - self.lo[1]) * self.scale

    def line(self, *points, kind="dimension"):
        self.lines.append((kind, points))
        for x, y in points:
            self.grow(x, y, x, y)

    def grow(self, x0, y0, x1, y1):
        b = self.box
        self.box = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)] if b else [x0, y0, x1, y1]

    def text(self, x, y, text: Text, anchor="middle", size=SIZE, angle=0):
        self.texts.append((x, y, text, anchor, size, angle))
        w = WIDE * size * max(len(text.en), len(text.es))
        a = {"start": 0.0, "middle": -w / 2, "end": -w}[anchor]
        if angle:
            self.grow(x - 0.8 * size, y - a - w, x + 0.2 * size, y - a)
        else:
            self.grow(x + a, y - 0.8 * size, x + a + w, y + 0.2 * size)

    def across(self, y, value: Text):
        """The dimension of the whole width, at that height."""
        w = self.size[0]
        self.line((0, -self.size[1] - 1), (0, y - 1.5))
        self.line((w, -self.size[1] - 1), (w, y - 1.5))
        self._arrow((0, y), (w, y))
        self.text(w / 2, y - (1 if w > 6 else 2.2), value)

    def upright(self, x, value: Text):
        h = self.size[1]
        self.line((-1, 0), (x - 1.5, 0))
        self.line((-1, -h), (x - 1.5, -h))
        self._arrow((x, 0), (x, -h))
        self.text(x - (1 if h > 6 else 2.2), -h / 2, value, angle=-90)

    def _arrow(self, a, b):
        d = np.subtract(b, a) / math.dist(a, b)
        side = np.array([-d[1], d[0]]) * 0.6
        out = 0.0 if math.dist(a, b) > 6 else 4.0                            # too short for both arrows: they come from outside
        self.line(tuple(a - d * out), tuple(b + d * out))
        for p, s in ((np.array(a), -1 if out else 1), (np.array(b), 1 if out else -1)):
            back = p + d * 2.2 * s
            self.line(tuple(back + side), tuple(p), tuple(back - side))


def _spread(at: list, room: float) -> list:
    """Those heights moved apart as little as needed so that there is `room` between them (`at` in order)."""
    blocks: list = []                                                        # [sum of wished starts, how many, start]
    for i, x in enumerate(at):
        blocks.append([x, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] + blocks[-2][1] * room > blocks[-1][0] / blocks[-1][1]:
            s, n = blocks.pop()
            blocks[-1] = [blocks[-1][0] + s - n * blocks[-1][1] * room, blocks[-1][1] + n]
    return [s / n + k * room for s, n in blocks for k in range(n)]


def _steps(values: list) -> list:
    """Without repeating those that are the same."""
    out: list = []
    for v in sorted(values):
        if not out or v - out[-1] > 0.05:
            out.append(v)
    return out


def _place(view: _View, holes: list):
    """Centre marks, coordinates from the corner and names of the holes that look at this view."""
    at = {h.id: view.paper(h.position) for h in holes}
    view.holes = {i: [round(x, 2), round(y, 2)] for i, (x, y) in at.items()}
    done: list = []
    for h in sorted(holes, key=lambda h: -h.d_mm):
        x, y = at[h.id]
        if all(math.dist((x, y), q) > 0.05 for q in done):
            done.append((x, y))
            r = h.d_mm / 2 * view.scale + 1.2
            view.line((x - r, y), (x + r, y), kind="centre")
            view.line((x, y - r), (x, y + r), kind="centre")
    room = SMALL + 0.9
    xs, ys = _steps([x for x, _ in at.values()]), _steps([-y for _, y in at.values()])
    for x, to in zip(xs, _spread(xs, room)):
        view.line((x, 1), (x, 2.5), (to, 5), (to, 6))
        view.text(to + 0.35 * SMALL, 6.8, _number(x / view.scale), "end", SMALL, -90)
    for y, to in zip(ys, _spread(ys, room)):
        view.line((-1, -y), (-2.5, -y), (-5, -to), (-6, -to))
        view.text(-6.8, -to + 0.35 * SMALL, _number(y / view.scale), "end", SMALL)
    names: dict = {}
    for h in holes:
        if h.stack is None:
            names.setdefault((*_name(h), _behind(view, h)), []).append(h)
    for stack in sorted({h.stack for h in holes if h.stack is not None}):
        them = sorted((h for h in holes if h.stack == stack), key=lambda h: h.d_mm)
        en, es = (" + ".join(_name(h)[k] for h in them) for k in (0, 1))
        names.setdefault((en, es, any(_behind(view, h) for h in them)), []).append(them[-1])
    labels = []
    for (en, es, behind), group in names.items():
        n = f"{len(group)}× " if len(group) > 1 else ""
        t = Text(f"{n}{en}{' (other side)' if behind else ''}", f"{n}{es}{' (por el otro lado)' if behind else ''}")
        h = max(group, key=lambda h: (round(at[h.id][0], 2), -at[h.id][1]))
        labels.append((at[h.id][1], at[h.id][0], h.d_mm / 2 * view.scale, t))
    labels.sort(key=lambda q: q[:2])
    column = view.size[0] + 6
    for (y, x, r, t), to in zip(labels, _spread([q[0] for q in labels], SIZE + 1.8)):
        d = math.dist((x, y), (column, to))
        view.line((x + (column - x) * r / d, y + (to - y) * r / d), (column, to), (column + 2, to))
        view.text(column + 3, to + 0.35 * SIZE, t, "start")


def _behind(view: _View, h: Hole) -> bool:
    """It can only be made from the side that is not seen."""
    return not h.through and float(np.dot(h.axis, view.sight.towards)) < 0


def part_drawing_and_holes(shape, features: Features) -> tuple:
    """(the drawing, {hole id: [x, y] on it}). A slanted hole has no place: no view shows it round."""
    lo, hi = np.array(features.box_min), np.array(features.box_max)
    w, d, h = hi - lo
    scale = next((s for s in SCALES if (w + d) * s <= ROOM[0] and (h + d) * s <= ROOM[1]), SCALES[-1])
    views = []
    for sight in (FRONT, TOP, LEFT):
        a, b = sorted((sight.flat(lo)[0], sight.flat(hi)[0])), sorted((sight.flat(lo)[1], sight.flat(hi)[1]))
        size = ((a[1] - a[0]) * scale, (b[1] - b[0]) * scale)
        v = _View(sight, _seen(shape, sight, 0.05 / scale), (a[0], b[0]), size, scale, box=[0.0, -size[1], size[0], 0.0])
        _place(v, [x for x in features.holes if abs(np.dot(x.axis, sight.towards)) > 1 - 1e-6])
        views.append(v)
    front, top, left = views
    front.across(front.box[1] - 5, _number(w))
    front.upright(front.box[0] - 4, _number(h))
    top.upright(top.box[0] - 4, _number(d))
    for v in views:
        v.text(0, v.box[1] - 3, v.sight.title, "start", SMALL)
    x0, y0 = 2 - min(front.box[0], top.box[0]), 2 - min(front.box[1], left.box[1])
    x1 = x0 + front.box[2] + GAP - left.box[0]
    under = max(front.box[3], left.box[3]) if x0 + top.box[2] > x1 + left.box[0] else front.box[3]        # the plan may go under the side
    places = ((x0, y0), (x0, y0 + under + GAP - top.box[1]), (x1, y0))
    out: dict = {"visible": [], "hidden": [], "centre": [], "dimension": []}
    texts, holes = [], {}
    for v, (x, y) in zip(views, places):
        dx, dy = x - v.lo[0] * scale, y + v.lo[1] * scale
        out["visible"].append(_path(v.strokes[0], scale, dx, dy))
        out["hidden"].append(_path(v.strokes[1], scale, dx, dy))
        for kind, points in v.lines:
            out[kind].append("M" + "L".join(f"{_n(x + a, 2)} {_n(y + b, 2)}" for a, b in points))
        texts += [{"x": round(x + a, 2), "y": round(y + b, 2), "text": t, "anchor": anchor, "size": size, "angle": angle}
                  for a, b, t, anchor, size, angle in v.texts]
        holes.update({i: [round(x + a, 2), round(y + b, 2)] for i, (a, b) in v.holes.items()})
    ratio = f"{_n(scale, 0)}:1" if scale >= 1 else f"1:{_n(1 / scale, 0)}"
    foot = Text(f"Scale {ratio}, in mm, first angle", f"Escala {ratio}, en mm, primer diedro")
    bottom = max(y + v.box[3] for v, (_, y) in zip(views, places)) + SMALL + 4
    texts.append({"x": round(x0, 2), "y": round(bottom, 2), "text": foot, "anchor": "start", "size": SMALL, "angle": 0})
    width = max([x + v.box[2] for v, (x, _) in zip(views, places)] + [x0 + WIDE * SMALL * len(foot.es)]) + 2
    paths = [{"d": "".join(out[kind]), "kind": kind} for kind in ("hidden", "centre", "dimension", "visible") if any(out[kind])]
    return {"size": [round(width, 2), round(bottom + 2, 2)], "paths": paths, "texts": texts}, holes


def part_drawing(shape, features: Features) -> dict:
    return part_drawing_and_holes(shape, features)[0]


def thumb(shape) -> dict:
    """Seen from a corner, only what is visible, in at most THUMB_BYTES."""
    m = S.medidas(shape)["caja_mm"]
    strokes = _seen(shape, CORNER, 0.001 * math.dist(m["min"], m["max"]))[0]
    points = np.array([s[1] for stroke in strokes for s in stroke if len(s) > 1] + _bulges(strokes))
    lo, hi = points.min(axis=0), points.max(axis=0)
    scale = THUMB / float((hi - lo).max())
    for straight in (0.02, 0.05, 0.1, 0.2, 0.4):
        out = {"size": [round(float(v) * scale + 2, 1) for v in hi - lo], "texts": [],
               "paths": [{"d": _path(strokes, scale, 1 - lo[0] * scale, 1 + hi[1] * scale, straight), "kind": "visible"}]}
        if len(json.dumps(out)) <= THUMB_BYTES:
            break
    return out


def _bulges(strokes) -> list:
    """The furthest points of the arcs, for the box."""
    out = []
    for stroke in strokes:
        for before, s in zip(stroke, stroke[1:]):
            if s[0] == "A":
                oval, a, b = s[2], s[2].angle(before[1]), s[2].angle(s[1])
                if s[3]:
                    a, b = b, a
                out += [oval.at(a + (b - a) % TURN * k / 8) for k in range(1, 8)]
    return out
