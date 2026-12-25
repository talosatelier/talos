"""How the part is held and from where it is cut: `choose(features, stock, machine, holding, shape, material) -> [Setup]`.

Two ways. **In the jaws** (`vise`, `fixture_plate`) the block is some millimetres higher than the part: those are what is held first; the
first setup leaves the whole outline done and the second one holds the part by it, faces those millimetres off and does what is left. **On a
sheet** (`tabs`, `clamps`, `vacuum`) the frame around the part is what is held, on a board that may be cut into, and the part comes out in
the last setup. What needs to be seen from a side goes after, in the vise, one setup per side; but if the finished part leaves little to
hold it by, the holes of the sides go first, through the raw face, with the block still whole. Then everything is measured from three faces
of the block, marked A, B and C.

**What the jaws get hold of** is measured on the solid (`Grip`): how thin it is and how much of the jaws it touches, against how far from it
the tool cuts. If in the second setup it is a wall too thin for that, another way is looked for that takes no more setups: closing the
other way, the other face first, or flat blocks in the gaps beside the wall, that the jaws hold with it and the part rests on (they go in
`keepout`, after the two jaws). If there is none, the notice is an error. It is only geometry: no force and no bending is worked out here.
They hold under everything that is cut in that setup, but a hole with its own steps may go down between them, away from both (`lowest`):
that is counted on where little would be held otherwise.

`shape` (the solid) is needed to know for certain that no face is left without a direction and that the jaws get hold of something;
without it, the features decide. `Setup.zero` comes with X and Y: `planner.zero_steps` puts Z after them, with what the block measures if
`by_height`. `block(setups)`: the block, in the frame of the part. `around(setup, low)`: what there is around the holes. `comes_out(setups,
operations)`: where not to put the parallels. `notices(…)`: what should be known before cutting.

Ours, and not of a source: the constants below, and the vise and the clamps being of these sizes."""

from __future__ import annotations

import functools
import math
from typing import NamedTuple

import numpy as np

from ..comun.demostracion import Fallo
from .cutting import fail, notice, text
from .model import Features, Machine, Setup, Stock, Text

SHEET = ("tabs", "clamps", "vacuum")
GRIP = (5.0, 10.0)          # mm held of the block that is not part: least and most (a quarter of the height in between)
GOOD_GRIP = 3.0             # mm: with less it is not held by there if there is another way
LEAST_GRIP = 1.5            # mm: with less it is not held at all
TOP_GRIP = 15.0             # mm: a vise does not get hold of more
STOCK_OVER = 0.3            # mm that the block may be longer, wider and higher than what is written, each in all: the plan says so to the
                            # person, and the toolpaths have to stand it. Of X and Y it is all at the right and at the back, as the left and
                            # the front are touched; of Z, underneath in the first setup and on top once it is turned over
SHEET_THROUGH = STOCK_OVER + 0.2       # mm under a sheet that goes what cuts it through: with the thickest one there is no skin left
LOOSE = 5.0                 # times what is held: with this much over the jaws, or more, it is said even if much is held. Ours, not published
OVER_JAW = 0.6              # mm between the jaws and the lowest thing that is cut
BESIDE_JAW = 2.0            # mm of material left between a hole and the jaw that presses there. Ours, not published
UNDER_BLOCK = 5.0           # mm that the tip of a drill may come out under the block, between the parallels: the setup says it
BALL = 6.0                  # mm across: the ball nose that is taken to finish the curved faces, if it is not said which there is
STAYS = 0.05                # mm that may be left on a curved face beside the jaws: half of what the simulation says
TALL = (25.0, 1.5)          # a part higher than this, and than this many times its lowest side, is standing on end: tools do not reach
STANDS = 22.0               # mm: a round body no higher than this goes on its end, where its side is a plain outline
UNDER = 0.5                 # mm under the part the outline goes, so that no skin is left
MARGIN = {"tabs": 18.0, "clamps": 22.0, "vacuum": 18.0}      # mm of sheet around the part: the cut, a wall and what holds
CUT_AROUND = 8.0            # mm that the cut around the part takes
JAW, FOOT, SCREW = 15.0, (20.0, 12.0, 12.0), (8.0, 8.0, 4.0)       # thickness of a jaw; clamp and screw: along, into the sheet, over it
OUT, NUT = 18.0, 17.0       # mm a short tool sticks out, less 2 to spare; radius of the nut that holds it (ER20)
FAR = {"hard": (4.0, 8.0),                                             # times the thickness of what is held that the tool may cut away from
       "soft": (2.5, 5.0)}                                             # it: more than the first is said, more than the second is not done
EMPTY = {"hard": 6.0, "soft": 5.0}                                     # the same, of a wall they squeeze with nothing behind it: it is said
SOFT = ("pom", "mdf", "cfrp")       # they bend more than a metal (POM, some 25 times). Their two figures are ours too, not published
SHORT = (4.0, 0.25)         # the jaws touch too little: cut farther than this many times it, or it is less than this part of its side
TURNS = 8.0                 # and cut farther than this many times it, it is as good as round: it is not done
FLAT_SIDE = (30.0, 0.45)    # mm² that a jaw has to touch at least, or, in a small part, this share of the side it closes on
RESTS = 0.25                # part of its side along the jaws that has to be flat underneath for it not to rock
FLAT = 50.0                 # mm²: a flat face smaller than this is nothing to rest on
GAP = 5.0                   # mm: a gap narrower or lower than this is not filled with a block
ROUNDED = 2.0               # mm: a round or a bevel in the corner where the block goes that is let be, breaking that edge of the block
PIN = {"d_mm": 6.0, "depth_mm": 8.0}
DEEP = (12.0,
        5.0)          # mm, and times its diameter: a hole that ends deeper than both is made from its nearer end, though it adds a side
RAW_DEEP = 15.0             # the same, for a hole that is made through the raw face
FACES = {"en": ("on top", "at the bottom", "on the left", "on the right", "at the front", "at the back"),
         "es": ("arriba", "abajo", "a la izquierda", "a la derecha", "hacia ti", "al fondo")}


class Mills(NamedTuple):
    """What there is to cut with, or what is supposed if it is not said."""
    ball: float = BALL      # mm across, of the widest ball nose
    wide: float = 6.0       # mm across, of the widest end mill
    wall: float = math.inf  # how deep the end mill that gets deepest leaves a wall finished
    floor: float = math.inf # and how deep it gets to a floor

    @classmethod
    def of(cls, tools) -> Mills:
        from .planner import MILLS, deep, reach
        own, flat = cls(), [t for t in tools if t.kind in MILLS]
        return cls(max((t.d_mm for t in tools if t.kind == "ball"), default=own.ball), max((t.d_mm for t in flat), default=own.wide),
                   max(map(reach, flat), default=own.wall), max(map(deep, flat), default=own.floor))


class Grip(NamedTuple):
    """How two jaws that close along X or Y (`k`: 0 or 1) get hold of what is between them."""
    k: int
    low: float              # where one of them touches, and where the other
    high: float
    touched: float          # mm², of the one that touches less
    along: tuple            # (from, to): the stretch of the jaws where both touch, one in front of the other
    held: tuple             # (from, to), along the jaws too, of what is between them
    arm: float = 0.0        # how far from what they hold the tool cuts: over the jaws or out of it, the farther
    turn: float = 0.0       # the same from where they touch
    wall: float = math.inf  # how thick the plain wall is that is as slender as the thinnest section of what they hold
    tall: float = math.inf  # how high the flat face is that they touch, on the side where it is lower

    @property
    def length(self) -> float:
        return self.along[1] - self.along[0]

    @property
    def thin(self) -> float:
        """A wall is as thin if it is held by its edges, or if something at its ends makes it look thicker."""
        return min(self.high - self.low, self.side, self.wall)

    @property
    def side(self) -> float:
        return self.held[1] - self.held[0]

    def bad(self, limits: tuple) -> int:
        """Whether it is cut too far away for how thin it is: 0 no, 1 to be said, 2 not to be done."""
        return sum(self.arm > most * self.thin for most in limits)

    @property
    def short(self) -> bool:
        return self.turn > SHORT[0] * self.length or self.length < SHORT[1] * self.side

    @property
    def turns(self) -> bool:
        """The jaws do not face each other, or in so short a stretch that it turns between them."""
        return self.turn > TURNS * self.length


class Held(Setup):
    """A setup, and what the planner needs to know of it and the contract does not say."""
    solid = None            # the part, in its frame
    raw = False             # it holds the block by its raw sides
    side = False            # it is one of the sides, after or before the two faces: only holes are made in it, unless
    milled = False          # something is milled in it too (the planner says so)
    gone = ()               # in the first setup, the sides (Held) the planner has taken out, as nothing can be done from them
    pockets = None          # of a side, even one that is gone: [(top, bottom, region)] in its frame, of what the planner mills from
                            # there or says by name that it does not; the rest that is only seen from there is said by `notices`. None: not
                            # known
    by_height = False       # its top is a raw face: where it is depends on what the block of each one measures
    marks = None            # {letter: direction it looks, in the frame of the part}: the raw faces everything is measured from
    hold = None             # Grip, in the jaws
    blocks = ()             # (along the jaws, across them, high) of each block that goes in a gap beside a wall
    rounded = False         # there is a round or a bevel where one of those blocks goes: its edge has to be broken
    not_held = ()           # (up, mm) of the sides nothing is made from, as there is nothing to hold the finished part by


# ---------------------------------------------------------------------------------------------------- the part along a direction
def _vec(up) -> tuple:
    return tuple(float(round(x)) + 0.0 for x in up)


def _minus(up) -> tuple:
    return tuple(-x + 0.0 for x in up)


def _k(up) -> int:
    return int(np.argmax(np.abs(up)))


def _span(f: Features, up) -> tuple:
    """(bottom, top) of the part along `up`."""
    ends = sorted((float(np.dot(f.box_min, up)), float(np.dot(f.box_max, up))))
    return ends[0], ends[1]


def view(f: Features, up):
    return next(v for v in f.views if np.dot(v.up, up) > 0.999)


def along(hole, up) -> bool:
    return abs(np.dot(hole.axis, up)) > 0.999


def _bottom(h, up) -> float:
    """Height, along `up`, of the lower end of a hole."""
    return min(np.dot(h.position, up), np.dot(np.subtract(h.position, np.multiply(h.axis, h.depth_mm)), up))


def worked(f: Features, up, free=(), floors=None) -> float:
    """How high over the bottom is the lowest thing that is only cut from `up`, besides the top face; the height of the part if nothing.
    `free`: ids of the blind holes that are not to be counted, nor their bottoms. `floors`: those of its view that are, if not all."""
    low, top = _span(f, up)
    blind = [h for h in f.holes if not h.through and np.dot(h.axis, up) > 0.999]
    out = [h for h in blind if h.id in free]
    heights = [np.dot(h.position, up) - h.depth_mm - low for h in blind if h.id not in free]
    for v in view(f, up).floors if floors is None else floors:
        inner = ((h, max((o.d_mm for o in f.holes if o.stack and o.stack == h.stack and o.d_mm < h.d_mm), default=0.0))
                 for h in out if h.bottom == "flat" and abs(_bottom(h, up) - v["z"]) < 0.02)
        if v["z"] < top - 0.01 and v["area_mm2"] - sum(math.pi / 4 * (h.d_mm ** 2 - d ** 2) for h, d in inner) > (1.0 if out else -1.0):
            heights.append(v["z"] - low)
    return min([top - low, *heights])


@functools.lru_cache(maxsize=32)
def _slopes(shape, up: tuple) -> tuple:
    """(n × 3 × 3) small triangles of the slanted and curved faces that a tool coming from `up` touches, and how much each looks up."""
    solid, up = _solid(shape), np.asarray(up)
    tri, n, size = _triangles(solid)
    slope = n @ up / np.maximum(size, 1e-12)
    some = (slope > 0.02) & (slope < 0.9999) & (size > 1e-6)
    tri, n, box = tri[some], n[some] / size[some, None], np.reshape(solid.bounding_box(), (2, 3))
    far, longest = float(np.linalg.norm(box[1] - box[0])) + 1.0, max(float(np.ptp(box, axis=0).max()) / 40, 1.0)
    done, looks = [np.zeros((0, 3, 3))], []
    while len(tri):
        sides = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2)
        k, small = sides.argmax(axis=1), sides.max(axis=1) <= longest
        for t, look in zip(tri[small], n[small]):
            p = t.mean(axis=0) + 0.02 * look
            if not solid.ray_cast(p, p + far * up):
                done.append(t[None])
                looks.append(float(look @ up))
        tri, n, k, i = tri[~small], n[~small], k[~small], np.arange(int((~small).sum()))
        a, b, c = tri[i, k], tri[i, (k + 1) % 3], tri[i, (k + 2) % 3]
        tri, n = np.concatenate([np.stack([a, (a + b) / 2, c], 1), np.stack([(a + b) / 2, b, c], 1)]), np.concatenate([n, n])
    return np.concatenate(done), np.array(looks)


def _curved(f: Features, up, shape, ball: float = 0.0) -> float:
    """How high over the bottom is the lowest point of the slanted and curved faces cut from `up`, without the tips of the drills. With
    `ball`, the diameter of the one that finishes them, how low its tip has to go: it touches a slope with its side, r · (1 − n) higher
    than its tip. Held up by the jaws, it leaves n times that on the face, and up to STAYS of it is let be."""
    low, top = _span(f, up)
    tri, n = _slopes(shape, _vec(up)) if shape is not None else (np.zeros((0, 3, 3)), np.zeros(0))
    for h in f.holes:
        off = tri - np.asarray(h.position)
        away = np.linalg.norm(off - (off @ h.axis)[..., None] * np.asarray(h.axis), axis=2).max(axis=1)
        tri, n = tri[away > h.d_mm / 2 + 0.05], n[away > h.d_mm / 2 + 0.05]
    under = ball / 2 * (1 - n) - STAYS / n if ball else 0.0
    return float(((tri @ np.asarray(up)).min(axis=1) - under).min()) - low if len(tri) else top - low


def _rests(f: Features, up) -> float:
    """What part of what is seen from `up` is its top face: what it will rest on when it is turned over."""
    v, top = view(f, up), _span(f, up)[1]
    seen = sum(x["area_mm2"] for x in v.floors) + v.freeform_mm2
    return sum(x["area_mm2"] for x in v.floors if x["z"] > top - 0.01) / seen if seen else 0.0


# ---------------------------------------------------------------------------------------------------- from where
def _deep(f: Features, h, up) -> float:
    """How far under the outside of the part the other end of a hole is, seen from `up`."""
    return _span(f, up)[1] - min(np.dot(h.position, up), np.dot(np.subtract(h.position, np.multiply(h.axis, h.depth_mm)), up))


def _from(f: Features, h, ups: list) -> tuple | None:
    """From which of those directions a hole is made: a blind one, from its mouth; one that goes through, from its end nearer to the
    outside."""
    able = [u for u in ups if np.dot(h.axis, u) > 0.999 or (h.through and along(h, u))]
    return min(able, key=lambda u: (round(_deep(f, h, u), 2), u), default=None)


def _sides(f: Features, up) -> list:
    """The directions the holes ask for that are not `up` nor its opposite. Two that look at each other only if from one of them there are
    holes too deep to get to."""
    out = [_vec(h.axis) for h in f.holes if not h.through and not along(h, up)]
    across = [(h, _from(f, h, [_vec(h.axis), _minus(_vec(h.axis))])) for h in f.holes if h.through and not along(h, up)]
    for h, best in sorted(across, key=lambda x: _deep(f, *x)):
        have = _from(f, h, out)
        if have is None or (_deep(f, h, have) > max(DEEP[0], DEEP[1] * h.d_mm) and _deep(f, h, best) < _deep(f, h, have) - 2):
            out.append(best)
    return sorted(set(out))


def _axes() -> list:
    return [tuple(float(i == k) for i in range(3)) for k in (2, 1, 0)]


def _unseen(f: Features, shape, ups: list) -> tuple:
    return (sum(view(f, u).hidden_mm2 for u in ups[:2]) / 1e3, None) if shape is None else _hidden(shape, tuple(sorted(ups)))


@functools.lru_cache(maxsize=4)
def _body(shape):
    from .features import _Body
    return _Body(shape)


@functools.lru_cache(maxsize=32)
def _seen(shape, up: tuple) -> np.ndarray:
    """Which samples of the surface a tool coming from `up` touches."""
    return _body(shape).visible(up)


def _hidden(shape, ups: tuple, f: Features | None = None) -> tuple:
    """(mm² that no tool coming from any of those directions touches, a point of it). With `f`, without the holes along them: each one has
    its own step, or a notice with its name."""
    from .features import _nobody
    body = _body(shape)
    return _nobody(body, [*(_seen(shape, _vec(u)) for u in ups), *(_in_holes(f, u, body.samples[0]) for u in ups if f)])


def _round(f: Features, shape, up) -> bool:
    """Whether it looks round from there, as a body of revolution does along its axis."""
    if shape is None:
        return False
    a, b = (float(np.ptp([_span(f, e)])) for e in _across(up))
    turn = np.eye(4)[:3]
    turn[:, :3] = [*_across(up), up]
    return abs(a - b) < 0.02 * a and abs(_solid(shape).transform(turn).project().area() / (math.pi / 4 * a * b) - 1) < 0.03


def directions(f: Features, shape=None, up=None) -> tuple:
    """(up, [side, …]): it is done from `up` and its opposite, and from each side. As few setups as possible, without standing the part on
    end; then, that nothing is left unseen; then, a round body on its end; then, the lower it lies the better. `up`: this one, whatever it
    costs."""
    axes = _axes()
    highs = {a: _span(f, a)[1] - _span(f, a)[0] for a in axes}
    cost = {a: len(_sides(f, a)) + 2 * (highs[a] > max(TALL[0], TALL[1] * min(highs.values()))) for a in axes}
    ways = []
    for a in axes:
        sides = _sides(f, a)
        if cost[a] == min(cost.values()) if up is None else a == up:
            low, top = _span(f, a)
            ways.append((round(_unseen(f, shape, [a, _minus(a), *sides])[0], -1), top - low > STANDS or not _round(f, shape, a),
                         round(top - low, 3), len(ways), a, sides))
    unseen, _, _, _, up, sides = min(ways)
    while shape is not None and unseen > 2 and len(sides) < 4:
        others = [s for a in axes for s in (a, _minus(a)) if not np.dot(s, up) and s not in sides]
        more = [(_unseen(f, shape, [up, _minus(up), *sides, s])[0], s) for s in others]
        least = min((x for x, _ in more), default=unseen)            # a slot along a side is seen the same from its end, too deep there
        best = min(((x, s) for x, s in more if x < least + 5), key=lambda x: (-len(view(f, x[1]).floors), x), default=(unseen, None))
        if best[0] > unseen - 5:
            break
        unseen, sides = best[0], [*sides, best[1]]
    return up, sides


def _too_deep(f: Features, shape, ups: list, mills: Mills) -> float:
    """mm² of the part, besides its holes, that no end mill gets down to from any of those directions."""
    p, n, area, _ = _body(shape).samples
    got = np.zeros(len(p), dtype=bool)
    for up in {_vec(h.axis) for h in f.holes if max(map(abs, h.axis)) > 0.999}:
        got |= _in_holes(f, up, p)
    for up in ups:
        under = _span(f, up)[1] - p @ np.asarray(up)
        got |= _seen(shape, _vec(up)) & (under < np.where(n @ np.asarray(up) > 0.02, mills.floor, mills.wall) + 0.05)
    return float(area[~got].sum())


def _much(f: Features, up) -> tuple:
    """How much there is to do from `up`; between two the same, the positive side."""
    top = _span(f, up)[1]
    floors = sum(v["z"] < top - 0.01 for v in view(f, up).floors)
    return floors + len(view(f, up).chamfers) + sum(not h.through and np.dot(h.axis, up) > 0.999 for h in f.holes), up


def _hold(f: Features, up, done: float | None = None, shape=None, ball: float = BALL, free=()) -> float:
    """How many mm of the part the jaws can hold when it is cut from `up`. `done`: how high its outline is already finished. `free`: ids of
    the holes that may go down between them. They stay under the slanted and curved faces too, and under the tip of the ball nose that
    finishes them unless that leaves less than the least a block is held by; but if there is nothing to hold it by under them, what the
    jaws cover is left uncut, and the simulation says it."""
    low, top = _span(f, up)
    high = top - low
    most = min(min(worked(f, up, free), high if done is None else done) - OVER_JAW, max(0.6 * high, GOOD_GRIP), TOP_GRIP)
    under = min(most, _curved(f, up, shape) - OVER_JAW)
    return max(min(under, _curved(f, up, shape, ball) - OVER_JAW), min(under, GRIP[0])) if under >= GOOD_GRIP else most


def _order(f: Features, up, shape=None) -> tuple:
    """(first, second) in the jaws. What the first one leaves done has to be enough to hold the part by in the second, and what was on top,
    enough to rest on; and then, first the side with more to do, so that the second one only has to face it."""
    ways = ((up, _minus(up)), (_minus(up), up))
    return max(ways, key=lambda w: (_hold(f, w[1], None, shape) >= GOOD_GRIP, _rests(f, w[0]) >= 0.75, _much(f, w[0])))


# ---------------------------------------------------------------------------------------------------- the frame of a setup
def _matrix(up, x, lo, hi) -> np.ndarray:
    """Part frame → setup frame: `up` upwards, `x` to the right, and the front left corner of the top of the block (lo, hi) at zero."""
    turn = np.array([x, np.cross(up, x), up], float)
    a, b = turn @ lo, turn @ hi
    m = np.eye(4)
    m[:3, :3] = turn
    m[:3, 3] = -np.array([min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2])])
    return m + 0.0


def placed(f: Features, setup: Setup) -> tuple:
    """(lowest corner, highest corner) of the part in the frame of the setup."""
    m = np.array(setup.matrix)
    ends = np.array([(m @ [*p, 1.0])[:3] for p in (f.box_min, f.box_max)])
    return ends.min(axis=0), ends.max(axis=0)


def block(setups: list) -> tuple:
    """(lowest corner, highest corner) of the block in the frame of the part: what the first setup finds."""
    back, (sx, sy, sz) = np.linalg.inv(np.array(setups[0].matrix)), setups[0].stock_mm
    ends = np.array([(back @ [*p, 1.0])[:3] for p in ((0, 0, -sz), (sx, sy, 0))])
    return np.round(ends.min(axis=0), 6) + 0.0, np.round(ends.max(axis=0), 6) + 0.0


def lowest(s: Setup, x: float, y: float, r: float) -> float:
    """How low the tool of a hole of radius `r` may go there. In a vise, what is between the jaws can be drilled lower than their top, as the
    jaws press from the sides: down to the bottom of the block, and its tip `UNDER_BLOCK` more; but not at less than `BESIDE_JAW` from what
    presses. It is only for the steps of the holes: the rest stays over the jaws."""
    bottom = -s.stock_mm[2]
    if s.grip_mm <= 0:
        return bottom
    near = [b[5] for b in s.keepout if np.hypot(max(b[0] - x, x - b[3], 0.0), max(b[1] - y, y - b[4], 0.0)) < r + BESIDE_JAW - 1e-6]
    return max(near) if near else bottom - UNDER_BLOCK


def _across(up) -> list:
    return [tuple(float(i == k) for i in range(3)) for k in range(3) if k != _k(up)]


def _longer(up, size, machine: Machine, extra: float, over: float = 5.0) -> tuple:
    """The axis of the part that goes along the X of the machine: the longer one, unless it only fits the other way. `over`: mm that the
    tool goes up over the block, and down under it."""
    a, b = sorted(_across(up), key=lambda e: (-round(size[_k(e)], 3), _k(e)))
    need = [size[_k(a)] + extra, size[_k(b)] + extra]
    high, (tx, ty, tz) = size[_k(up)], machine.travel_mm
    if high + over <= tz + 1e-6:
        if need[0] <= tx + 1e-6 and need[1] <= ty + 1e-6:
            return a
        if need[1] <= tx + 1e-6 and need[0] <= ty + 1e-6:
            return b
    raise fail("too_big",
               "It does not fit in this machine: the block is {a} × {b} × {c} mm, the tool needs {e} mm more around it and {h} mm over it, "
               "and the machine moves {x} × {y} × {z} mm.",
               "No cabe en esta máquina: el bloque es de {a} × {b} × {c} mm, la herramienta necesita {e} mm más alrededor y {h} mm por "
               "encima, y la máquina se mueve {x} × {y} × {z} mm.", a=need[0] - extra, b=need[1] - extra, c=high, e=extra, x=tx, y=ty,
               z=tz, h=over)


def _given(f: Features, stock: Stock) -> tuple:
    """The block the person has, centred on the part."""
    size, part = np.array(stock.size_mm or (0, 0, 0), float), np.subtract(f.box_max, f.box_min)
    if np.any(size < part - 1e-6):
        raise fail("too_big", "The part does not fit in that block: it measures {a} × {b} × {c} mm and the block {x} × {y} × {z}.",
                   "La pieza no cabe en ese bloque: mide {a} × {b} × {c} mm y el bloque {x} × {y} × {z}.",
                   **dict(zip("abcxyz", (*map(float, part), *map(float, size)))))
    middle = np.add(f.box_min, f.box_max) / 2
    return middle - size / 2, middle + size / 2


# ---------------------------------------------------------------------------------------------------- what holds
@functools.lru_cache(maxsize=8)
def _solid(shape):
    from .part import manifold
    return manifold(shape)


def _limits(material: str | None) -> tuple:
    return FAR["soft" if material in SOFT else "hard"]


def _empty(material: str | None) -> float:
    return EMPTY["soft" if material in SOFT else "hard"]


def _triangles(solid) -> tuple:
    """(corners of each triangle, its area along X, Y and Z, its area)"""
    mesh = solid.to_mesh64()
    tri = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
    return tri, n, np.linalg.norm(n, axis=1)


def _wall(zone, low: float, high: float, k: int, a: float, b: float) -> float:
    """How thick the plain wall is that is as slender as the thinnest section of what is held between two heights: from its second moment of
    area across the way in which all of it is thinnest, so that neither its box nor ribs at its ends make it look thicker, and a hole through
    it does not make it thinner. Only where it gets from jaw to jaw (`a` to `b` along `k`)."""
    found = []
    for z in np.linspace(low, high, max(int(math.ceil(high - low)), 3) * 2 + 1)[1::2]:
        rings = [np.asarray(r, float) for r in zone.slice(float(z)).to_polygons()]
        if not rings or min(r[:, k].min() for r in rings) > a + 0.05 or max(r[:, k].max() for r in rings) < b - 0.05:
            continue
        area, first, second = 0.0, np.zeros(2), np.zeros((2, 2))
        for p in (r - rings[0][0] for r in rings):                              # the holes go the other way round, and take away
            q = np.roll(p, -1, axis=0)
            c = p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]
            area, first, mixed = area + c.sum() / 2, first + c @ (p + q) / 6, (c * p.T) @ q
            second += ((c * p.T) @ p + (c * q.T) @ q + (mixed + mixed.T) / 2) / 12
        if area > 1e-3:
            found.append((area, second - np.outer(first, first) / area))
    if not found:
        return math.inf
    across = np.linalg.eigh(sum(m for _, m in found))[1][:, 0]
    return min(math.sqrt(12 * max(float(across @ m @ across), 0.0) / area) for area, m in found)


def _contact(solid, low: float, high: float) -> dict:
    """What two jaws would touch between two heights: {0 or 1 (X or Y of the setup): Grip}."""
    zone = solid.trim_by_plane((0.0, 0.0, 1.0), low).trim_by_plane((0.0, 0.0, -1.0), -high)
    if not zone.num_tri():
        return {}
    (tri, n, size), out = _triangles(zone), {}
    for k in (0, 1):
        a, b, side = float(tri[:, :, k].min()), float(tri[:, :, k].max()), tri[:, :, 1 - k]
        faces = [(np.abs(tri[:, :, k] - end).max(axis=1) < 0.02) & (n[:, k] * way > 0.999 * size) for end, way in ((a, -1), (b, 1))]
        ends = [(float(side[q].min()), float(side[q].max())) for q in faces if q.any()]
        lo, hi = (max(e[0] for e in ends), min(e[1] for e in ends)) if len(ends) == 2 else (math.inf, 0.0)
        if lo > hi:                                                             # they do not face each other: held by nothing
            lo = hi = float(side.min() + side.max()) / 2
        out[k] = Grip(k, a, b, float(min(size[q].sum() for q in faces)), (lo, hi), (float(side.min()), float(side.max())),
                      wall=_wall(zone, low, high, k, a, b), tall=min(float(np.ptp(tri[q][:, :, 2])) if q.any() else 0.0 for q in faces))
    return out


def _cut(s: Setup, holes=()) -> np.ndarray:
    """The farthest places where it cuts: the edges of those holes, or else the corners of the block."""
    (sx, sy, _), m, out = s.stock_mm, np.array(s.matrix), []
    for h in holes:
        ends = ((m @ [*p, 1.0])[:3] for p in (h.position, np.subtract(h.position, np.multiply(h.axis, h.depth_mm))))
        x, y, z = max(ends, key=lambda p: p[2])
        out += [(x + dx * h.d_mm / 2, y + dy * h.d_mm / 2, z) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    return np.array(out or [(x, y, 0.0) for x in (0, sx) for y in (0, sy)])


def _with_arm(g: Grip, jaw: float, cut: np.ndarray) -> Grip:
    """`jaw`: height of the top of the jaws."""
    over, x, y = float(cut[:, 2].max()) - jaw, cut[:, g.k], cut[:, 1 - g.k]

    def far(lo: float, hi: float) -> float:
        return float(np.hypot(np.maximum(np.maximum(g.low - x, x - g.high), 0), np.maximum(np.maximum(lo - y, y - hi), 0)).max())
    return g._replace(arm=max(over, far(*g.held)), turn=max(over, far(*g.along)))


def _jaws(s: Held, solid, box, cut: np.ndarray, limits: tuple, near=None) -> None:
    """Puts the jaws on it. `box`: what they hold, if the solid is not known. `near(s)`: what there is too near to them; if there is
    something, the other way round if there is nothing then and it is held as well."""
    grip, floor = s.grip_mm, -s.stock_mm[2]
    ways = _contact(solid, floor, floor + grip) if solid is not None else {}
    if not ways:
        ends = [(float(box[0][k]), float(box[1][k])) for k in (0, 1)]
        ways = {k: Grip(k, *ends[k], (ends[1 - k][1] - ends[1 - k][0]) * grip, ends[1 - k], ends[1 - k]) for k in (0, 1)}
    ways = {k: _with_arm(g, floor + grip, cut) for k, g in ways.items()}

    def well(g: Grip) -> bool:
        return not g.bad(limits) and not g.short
    k = 1 if ways[1].touched >= 0.8 * ways[0].touched else 0              # along the X of the machine, unless the other way is much better
    if ways[k].turns and not ways[1 - k].turns:
        k = 1 - k
    first, other = (ways[1 - k], ways[k]) if well(ways[1 - k]) and not well(ways[k]) else (ways[k], ways[1 - k])
    _close(s, first)
    if near and near(s) and well(other):
        _close(s, other)
        if near(s):
            _close(s, first)


def _beside(f: Features, s: Held, holes) -> set:
    """The ids of those holes whose tool would come nearer to a jaw than it may: `lowest`."""
    m, out = np.array(s.matrix), set()
    for h in holes:
        ends = (h.position, np.subtract(h.position, np.multiply(h.axis, h.depth_mm)))
        x, y, z = min(((m @ [*p, 1.0])[:3] for p in ends), key=lambda p: p[2])
        if lowest(s, x, y, h.d_mm / 2) > z - (0.3 * h.d_mm + 0.4 if h.bottom != "flat" else 0.0) + 1e-6:
            out.add(h.id)
    return out


def _past_holes(f: Features, s: Held, holes: list, hold, close) -> None:
    """Little is left to hold it by under those holes. What the jaws do not press on may go down between them: it is held by
    `hold(ids of the holes that need not be counted)`, closing with `close(what is too near)`; those beside a jaw do count."""
    free = {h.id for h in holes}
    while True:
        def near(t: Held, free=free) -> set:
            return _beside(f, t, [h for h in holes if h.id in free])
        s.grip_mm = round(hold(free), 2)
        close(near)
        found = near(s)
        if not found:
            return
        free = free - found


def _best(f: Features, s: Held, holes: list, hold, close, limits: tuple) -> None:
    """Holds it under all that is cut there. If that is little, and it is because of those holes, past them; but not if it is held worse."""
    def ill() -> tuple:
        return 2 if s.hold.turns else s.hold.bad(limits), _hardly(s)
    s.grip_mm = round(hold(), 2)
    close()
    if s.grip_mm >= GRIP[0] or not holes:
        return
    was, before = s.grip_mm, ill()
    _past_holes(f, s, holes, hold, close)
    if s.grip_mm < was + 0.01 or any(now > then for now, then in zip(ill(), before)):
        s.grip_mm = was
        close()


def _blind(f: Features, up, wide: float) -> list:
    """The blind holes that are made from `up` with steps of their own."""
    return [h for h in f.holes if not h.through and np.dot(h.axis, up) > 0.999 and _own(h, wide)]


def _own(h, wide: float) -> bool:
    """Whether a hole has its own steps, and not those of a pocket: only they go down between the jaws. `wide`: of the widest end mill."""
    from .planner import WIDE
    return bool(h.thread) or h.d_mm < WIDE * wide or bool(h.fit) and h.bottom == "open"


def _close(s: Held, g: Grip, blocks=()) -> None:
    (sx, sy, sz), k = s.stock_mm, g.k
    s.hold, s.keepout = g, []
    for lo, hi in ((g.low - JAW, g.low), (g.high, g.high + JAW)):
        jaw = [-10.0, -10.0, -sz, sx + 10.0, sy + 10.0, -sz + s.grip_mm]
        jaw[k], jaw[k + 3] = lo, hi
        s.keepout.append(jaw)
    s.keepout = [[round(float(v), 3) for v in b] for b in (*s.keepout, *blocks)]


def _gets_into(box: list, solid, k: int, wall: Grip) -> float:
    """How far from the corner between the wall and what rests on it the part gets into a block (mm): 0 if it does not."""
    from manifold3d import Manifold
    skin = 0.05
    into = Manifold.cube([b - a - 2 * skin for a, b in zip(box, box[3:])]).translate([v + skin for v in box[:3]]) ^ solid
    if into.volume() < 1e-3:
        return 0.0
    low, high = np.reshape(into.bounding_box(), (2, 3))
    return float(max(high[k] - wall.high if box[k] >= wall.high - 1e-6 else wall.low - low[k], box[5] - low[2]))


def _fill(f: Features, s: Held, solid, cut: np.ndarray, limits: tuple) -> None:
    """All there is under the part is a thin wall: puts flat blocks in the gaps beside it, as high as the gaps, that the jaws hold with it
    and that the part rests on. If they do not fit, or it would still be badly held, it leaves it as it was."""
    from manifold3d import Manifold, OpType
    floor, (lo, hi) = -s.stock_mm[2], placed(f, s)
    found = _contact(solid, floor, floor + s.grip_mm)
    for k in (s.hold.k, 1 - s.hold.k) if found else ():
        boxes, ahead = [], (1.0 - k, float(k), 0.0)
        for a, b in ((float(lo[k]), found[k].low), (found[k].high, float(hi[k]))):
            over = solid.trim_by_plane(ahead, a).trim_by_plane(_minus(ahead), -b) if b - a >= GAP else None
            tri, n, size = _triangles(over) if over else (np.zeros((0, 3, 3)), np.zeros((0, 3)), np.zeros(0))
            down = n[:, 2] < -0.999 * size
            if not down.any():
                continue
            heights, which = np.unique(np.round(tri[down][:, 0, 2], 2), return_inverse=True)
            areas = np.bincount(which.ravel(), size[down])
            box = [0.0, 0.0, floor, 0.0, 0.0, float(heights[np.argmax(areas)])]
            box[k], box[k + 3], box[1 - k], box[4 - k] = a, b, float(lo[1 - k]), float(hi[1 - k])
            if box[5] - floor >= GAP and areas.max() > 0.5 * (b - a) * (box[4 - k] - box[1 - k]):
                boxes.append(box)
        there = [Manifold.cube([b - a for a, b in zip(box, box[3:])]).translate(box[:3]) for box in boxes]
        inside = [_gets_into(box, solid, k, found[k]) for box in boxes]
        if not boxes or max(inside) > ROUNDED:
            continue
        grip = min([s.grip_mm, *(box[5] - floor for box in boxes)])
        g = _with_arm(_contact(Manifold.batch_boolean([solid, *there], OpType.Add), floor, floor + grip)[k], floor + grip, cut)
        if not g.bad(limits) and not g.short:
            s.rounded = max(inside) > 0
            s.grip_mm, s.blocks = round(grip, 2), [(b[4 - k] - b[1 - k], b[k + 3] - b[k], b[5] - floor) for b in boxes]
            tip = max([UNDER, *(0.3 * h.d_mm + 0.4 for h in f.holes if h.through and along(h, s.up) and h.d_mm <= 13)]) + 0.1
            _close(s, g, [[*b[:5], b[5] - tip] for b in boxes])                  # what a drill that comes out marks of them is let be
            return


def _on_the_sheet(holding: str, sx: float, sy: float) -> list:
    if holding == "vacuum":
        return []
    along_, into, over = FOOT if holding == "clamps" else SCREW
    return [[x, y, 0.0, x + along_, y + into, over] for y in (0.0, sy - into) for x in (0.0, sx - along_)]


# ---------------------------------------------------------------------------------------------------- the setups
def choose(features: Features, stock: Stock, machine: Machine, holding: str, shape=None, material: str | None = None,
           tools: list | tuple = ()) -> list:
    """The setups, in order. `too_big` if the part does not fit in the block, or the block in the machine. `material`: None is a metal.
    `tools`: those there are, for how low the ball nose has to go and how deep the end mills get. If from the way it lies best there is
    something too deep for them, and lying another way they get to all of it and it is held well, that other way."""
    up, sides = directions(features, shape)
    mills = Mills.of(tools)
    out = _lying(features, stock, machine, holding, shape, material, up, sides, mills)
    left = _too_deep(features, shape, [up, _minus(up), *sides], mills) if shape is not None and tools and holding not in SHEET else 0.0
    if left > 2:
        for other in (a for a in _axes() if a != up):
            if _too_deep(features, shape, [other, _minus(other)], mills) > max(2.0, left / 10):
                continue
            try:
                tried = _lying(features, stock, machine, holding, shape, material, *directions(features, shape, other), mills)
            except Fallo:                                                       # the block does not fit in the machine like that
                continue
            if not any(s.not_held for s in tried) and not any(n.level == "error" for n in notices(features, tried, shape, material)):
                return tried
    return out


def _lying(features: Features, stock: Stock, machine: Machine, holding: str, shape, material: str | None, up, sides: list,
           mills: Mills) -> list:
    """The setups of a part that is cut from `up` and its opposite, and from those sides."""
    solid, limits = _solid(shape) if shape is not None else None, _limits(material)
    out = _sheet(features, stock, machine, holding, up, shape) if holding in SHEET else \
        _held(features, stock, machine, holding, up, solid, limits, shape, mills)

    def side_of(side, past=None) -> Held:
        return _from_the_side(features, machine, side, sides, solid, "vise" if holding in SHEET else holding, limits, past, shape,
                              [up, _minus(up)])
    after, before = [side_of(side) for side in sides], []
    if holding not in SHEET and any(_badly(s, limits) for s in after):
        before = [_before(features, machine, side, sides, *block(out), holding, limits) for side in sides]
    if not before or not all(before):
        after = [side_of(s.up, mills.wide) if s.grip_mm < GRIP[0] else s for s in after]
    out = [*before, *out] if before and all(before) else [*out, *(s for s in after if s.grip_mm >= LEAST_GRIP)]
    for s in out:
        s.solid = solid
        s.not_held = tuple((t.up, t.grip_mm) for t in after if t.grip_mm < LEAST_GRIP and not any(t.up == o.up for o in out))
    number(features, out, machine)
    return out


def number(f: Features, setups: list, machine: Machine) -> None:
    """Their names, in order, and what is said of each."""
    marks = _marks(setups[0]) if setups[0].side else None
    for i, s in enumerate(setups):
        s.id, s.n, s.marks = f"s{i + 1}", i + 1, marks
        _words(f, s, setups[i - 1] if i else None, machine)


def _setup(n: int, up, matrix, size, holding: str, **more) -> Held:
    return Held(f"s{n}", n, text("", ""), tuple(up), [[round(float(v), 6) + 0.0 for v in row] for row in matrix],
                 tuple(round(float(v), 3) for v in size), holding=holding, **more)


def _tips(f: Features, up) -> float:
    """How far under the part the drills come out, seen from `up`."""
    low = _span(f, up)[0]
    deep = [0.3 * h.d_mm + 0.4 - (min(np.dot(h.position, up), np.dot(np.subtract(h.position, np.multiply(h.axis, h.depth_mm)), up)) - low)
            for h in f.holes if h.through and along(h, up) and h.d_mm <= 13]
    return max([0.0, *deep])


def _held(f: Features, stock: Stock, machine: Machine, holding: str, up, solid, limits: tuple, shape=None, mills: Mills = Mills()) -> list:
    """In the jaws, from the two sides. If what is left to hold it by in the second one is too thin, the other way round; and if not even
    so, with blocks beside it."""
    def wrong(g: Grip) -> int:
        return 2 if g.turns else g.bad(limits)
    order = _order(f, up, shape)
    out = _both(f, stock, machine, holding, *order, solid, limits, shape, mills)
    b, bad = out[1], wrong(out[1].hold)
    if bad:
        other = _both(f, stock, machine, holding, *order[::-1], solid, limits, shape, mills)
        if other[1].grip_mm >= GOOD_GRIP and wrong(other[1].hold) < bad and not other[1].hold.short:
            return other
    if bad == 2 and solid is not None:
        _fill(f, b, _there(solid, b), _cut(b), limits)
    return out


def _both(f: Features, stock: Stock, machine: Machine, holding: str, first, second, solid, limits: tuple, shape=None,
          mills: Mills = Mills()) -> list:
    from .toolpath.ground import FIXTURE_GAP
    low, top = _span(f, first)
    high, k = top - low, _k(first)
    clear = math.ceil(2 * max(UNDER + 0.5, _tips(f, first))) / 2
    grip = float(np.clip(math.ceil(high / 4), *GRIP))
    if stock.auto:
        lo, hi = np.array(f.box_min, float), np.array(f.box_max, float)
        for e in _across(first):
            lo[_k(e)] -= stock.allowance_side_mm
            hi[_k(e)] += stock.allowance_side_mm
        over, under = stock.allowance_top_mm, grip + clear
        lo[k], hi[k] = (lo[k] - under, hi[k] + over) if first[k] > 0 else (lo[k] - over, hi[k] + under)
    else:
        lo, hi = _given(f, stock)
        spare = hi[k] - lo[k] - high
        by_part = spare / 2 - clear < GOOD_GRIP                                 # nothing to spare under it: by the part, and the rest after
        under = spare / 2 if by_part else max(spare / 2, min(grip + clear, spare - 1.0))     # where it is held by; 1 mm is left to face off
        over = spare - under
        lo[k], hi[k] = (lo[k] + spare / 2 - under, hi[k] + spare / 2 - under) if first[k] > 0 else \
            (lo[k] + under - spare / 2, hi[k] + under - spare / 2)
        lost = OVER_JAW + FIXTURE_GAP / 2                                       # of the part, between the two grips: nothing holds it there
        grip = max(under + min(max(4.0, 0.25 * high), 0.45 * (high - lost)), 1.0) if by_part else min(under - clear, TOP_GRIP)
    size = hi - lo
    x = _longer(first, size, machine, CUT_AROUND)
    y = np.cross(first, x)
    a = _setup(1, first, _matrix(first, x, lo, hi), (abs(size @ x), abs(size @ y), size[k]), holding, grip_mm=round(grip, 2))
    raw = np.array([0, 0]), np.array(a.stock_mm[:2])
    a.raw = True
    if not stock.auto and by_part:
        def under_floors(free) -> float:
            """Under the lowest thing this setup cuts, unless that is to hold it badly: then the planner says what is left uncut."""
            lowest_ = min(worked(f, first, free), _curved(f, first, shape, mills.ball))
            most = under + max(lowest_, high - mills.floor) - OVER_JAW                      # what no tool gets to is not a reason
            return most if GOOD_GRIP <= most < grip and size[k] - most < LOOSE * most else grip
        _past_holes(f, a, _blind(f, first, mills.wide), under_floors, lambda near: _jaws(a, None, raw, _cut(a), limits, near))
        grip = a.grip_mm
    else:
        _jaws(a, None, raw, _cut(a), limits)
    # the second one finds the block without what was faced off
    lo2, hi2 = lo.copy(), hi.copy()
    lo2[k], hi2[k] = (lo[k], f.box_max[k]) if first[k] > 0 else (f.box_min[k], hi[k])
    done = high - max(grip + FIXTURE_GAP / 2 - under, 0.0)                       # of the outline, from the face that is now down: the tools
                                                                                 # stay that far over the jaws (`toolpath`)
    b = _setup(2, second, _matrix(second, x, lo2, hi2), (*a.stock_mm[:2], high + under), holding)
    there = _there(solid, b)

    def hold(free=()) -> float:
        return max(_hold(f, second, done, shape, mills.ball, free), 0.5)
    _best(f, b, _blind(f, second, mills.wide), hold, lambda near=None: _jaws(b, there, placed(f, b), _cut(b), limits, near), limits)
    return [a, b]


def _there(solid, setup: Setup):
    return solid.transform(np.array(setup.matrix)[:3]) if solid is not None else None


def _sheet(f: Features, stock: Stock, machine: Machine, holding: str, up, shape) -> list:
    full, plain = sorted((up, _minus(up)), key=lambda u: _much(f, u), reverse=True)
    k, margin, (_, into, over) = _k(up), MARGIN[holding], FOOT if holding == "clamps" else SCREW
    by_nut = into + NUT + 5
    if stock.auto:
        lo, hi = np.array(f.box_min, float), np.array(f.box_max, float)
        if holding != "vacuum" and hi[k] - lo[k] + 2 * stock.allowance_top_mm > OUT - over:      # the nut comes down beside them
            margin = by_nut
        for e in range(3):
            more = stock.allowance_top_mm if e == k else max(margin, stock.allowance_side_mm)
            lo[e], hi[e] = lo[e] - more, hi[e] + more
    else:
        lo, hi = _given(f, stock)
        room = min(f.box_min[e] - lo[e] for e in range(3) if e != k)
        least = CUT_AROUND if holding == "vacuum" else by_nut if hi[k] - lo[k] > OUT - over else CUT_AROUND + into
        if room < least - 1e-6:
            raise fail("too_big", "That sheet leaves {r} mm around the part, and at least {m} are needed to cut it out and hold the rest.",
                       "Esa plancha deja {r} mm alrededor de la pieza, y hacen falta {m} como poco para recortarla y sujetar el resto.",
                       r=float(room), m=least)
        margin = room
    spare = f.box_min[k] - lo[k]
    low, top = _span(f, plain)
    below = worked(f, plain) < top - low - 0.01 or bool(view(f, plain).chamfers) or view(f, plain).freeform_mm2 > 1
    ups = [plain, full] if spare > 0.01 or below else [full]
    size = hi - lo
    x = _longer(full, size, machine, 0.0, 6.0 + (0.0 if holding == "vacuum" else over))              # over the clamps, and into the board
    out = []
    for n, u in enumerate(ups, 1):
        s = _setup(n, u, _matrix(u, x, lo, hi), (abs(size @ x), abs(size @ np.cross(u, x)), size[k]), holding)
        s.keepout = _on_the_sheet(holding, *s.stock_mm[:2])
        if len(ups) == 2:
            at = max((margin - CUT_AROUND + 1) / 2, PIN["d_mm"] / 2 + 1)
            s.pins = [{"x": round(px, 3), "y": round(s.stock_mm[1] / 2, 3), **PIN} for px in (at, s.stock_mm[0] - at)]
        out.append(s)
    return out


def _made_from(f: Features, up, sides: list) -> list:
    return [h for h in f.holes if _from(f, h, sides) == up]


def _comes_out(f: Features, holes: list, up) -> float:
    """Height, along `up`, of the lowest thing the tools that make those holes get to."""
    return min((_span(f, up)[1] - _deep(f, h, up) - (0.3 * h.d_mm + 0.4 if h.bottom != "flat" else 0.0) for h in holes), default=math.inf)


def _from_the_side(f: Features, machine: Machine, up, sides: list, solid, holding: str, limits: tuple, past=None, shape=None,
                   mains=()) -> Held:
    """The finished part, held by what is under the holes that are made from there. `past`: how wide the widest end mill is, to let those
    holes go down between the jaws if it is held by little otherwise. `mains`: the ways it is already cut from."""
    lo, hi = np.array(f.box_min, float), np.array(f.box_max, float)
    low, top = _span(f, up)
    size, x = hi - lo, _longer(up, hi - lo, machine, 0.0)
    made, floors = _made_from(f, up, sides), _floors_only_from(f, up, shape, mains)

    def hold(free=()) -> float:
        limit = min(worked(f, up, free, floors), _comes_out(f, [h for h in made if h.through and h.id not in free], up) - low)
        return max(min(limit - OVER_JAW, 0.6 * (top - low), TOP_GRIP), 0.5)
    s = _setup(0, up, _matrix(up, x, lo, hi), (abs(size @ x), abs(size @ np.cross(up, x)), top - low), holding)
    there, holes = _there(solid, s), [h for h in made if past and _own(h, past)]
    _best(f, s, holes, hold, lambda near=None: _jaws(s, there, placed(f, s), _cut(s, made), limits, near), limits)
    s.side = True
    return s


def _floors_only_from(f: Features, up, shape, mains) -> list:
    """The flat faces seen from a side, but for those that another setup cuts as a wall: what is seen through a window."""
    floors = view(f, up).floors
    if shape is None or not mains:
        return floors
    p, n, area, _ = _body(shape).samples
    mine = _seen(shape, _vec(up)) & (n @ np.asarray(up) > 0.9999) & ~np.any([_seen(shape, _vec(u)) for u in mains], axis=0)
    height, area = p[mine] @ np.asarray(up), area[mine]
    return [v for v in floors if area[np.abs(height - v["z"]) < 0.02].sum() > 1.0]


def _hardly(s: Held) -> bool:
    """Whether the jaws touch next to nothing flat, for the size of what they hold."""
    least, share = FLAT_SIDE
    return s.hold.touched < min(least * min(s.grip_mm / GOOD_GRIP, 1.0), share * s.grip_mm * s.hold.side)


def _badly(s: Held, limits: tuple) -> bool:
    return s.grip_mm < GOOD_GRIP or _hardly(s) or s.hold.turns or s.hold.bad(limits) == 2


def _before(f: Features, machine: Machine, up, sides: list, lo, hi, holding: str, limits: tuple) -> Held | None:
    """The holes of a side with the block still whole: they go in through its raw face, and the outline is cut afterwards. None if there are
    none, if they end too deep to be made like that, or if nothing is left under them to hold it by."""
    holes, size = _made_from(f, up, sides), hi - lo
    bottom, top = sorted((float(lo @ up), float(hi @ up)))
    if not holes or any(top - _span(f, up)[1] + _deep(f, h, up) > max(RAW_DEEP, DEEP[1] * h.d_mm) for h in holes):
        return None
    grip = min(_comes_out(f, holes, up) - bottom - OVER_JAW, 0.5 * (top - bottom), TOP_GRIP)
    if grip < GRIP[0]:
        return None
    x = _longer(up, size, machine, 0.0)
    s = _setup(0, up, _matrix(up, x, lo, hi), (abs(size @ x), abs(size @ np.cross(up, x)), top - bottom), holding, grip_mm=round(grip, 2))
    _jaws(s, None, (np.array([0, 0]), np.array(s.stock_mm[:2])), _cut(s, holes) * (1, 1, 0), limits)       # through the raw face
    s.raw = s.side = True
    return s


def _marks(s: Setup) -> dict:
    """The left, front and top faces of the block in its first setup."""
    back = np.linalg.inv(np.array(s.matrix)[:3, :3])
    return {name: tuple(np.round(back @ look) + 0.0) for name, look in (("A", (-1, 0, 0)), ("B", (0, -1, 0)), ("C", (0, 0, 1)))}


def around(setup: Held, low: float | None = None):
    """What there is in a setup when its holes are made: the part, what holds it and, around the part, what has not been cut: the frame of a
    sheet, or the block under the height `low`. None if the solid is not known."""
    from manifold3d import CrossSection, FillRule, Manifold, OpType
    if setup.solid is None:
        return None
    sx, sy, sz = setup.stock_mm
    pieces = [Manifold.cube(tuple(b - a for a, b in zip(k[:3], k[3:]))).translate(tuple(k[:3])) for k in setup.keepout]
    if not (setup.raw and setup.side):
        part = _there(setup.solid, setup)
        pieces.append(part)
        top = 0.0 if setup.holding in SHEET else low
        if top is not None:
            outer = [p for p in part.project().to_polygons() if _area(p) > 0]
            inside = Manifold.extrude(CrossSection(outer, FillRule.Positive), sz + 2).translate((0, 0, -sz - 1))
            pieces.append(Manifold.cube((sx, sy, top + sz)).translate((0, 0, -sz)) - inside)
    return Manifold.batch_boolean(pieces, OpType.Add)


def _area(p) -> float:
    x, y = np.asarray(p, float).T
    return float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2


# ---------------------------------------------------------------------------------------------------- what is said
def _axis(up) -> str:
    return ("+" if up[_k(up)] > 0 else "−") + "XYZ"[_k(up)]


def _was(v, setup: Setup, lang: str) -> str:
    """Where the side of the part that looks towards `v` was looking in that setup."""
    w = np.array(setup.matrix)[:3, :3] @ v
    k = _k(w)
    return FACES[lang][{2: (1, 0), 0: (2, 3), 1: (4, 5)}[k][int(w[k] > 0)]]


def _words(f: Features, s: Setup, before: Setup | None, machine: Machine) -> None:
    s.title = text("The {a} side of the part up", "La cara {a} de la pieza hacia arriba", a=_axis(s.up))
    if s.pins or s.holding in SHEET:
        _sheet_words(f, s, before)
    elif before is None:
        _block_words(s)
    elif s.raw:
        _again_words(s, before)
    elif s.side:
        _side_words(s, before)
    else:
        _turned_words(s, before)
    if not machine.homing and before is None:
        s.zero.insert(0, text(
            "This machine has no limit switches: before starting, move it by hand over the four corners and up, and see that it does not "
            "run into its ends.",
            "Esta máquina no tiene finales de carrera: antes de empezar, llévala a mano por las cuatro esquinas y arriba, y mira que no "
            "llega a sus topes."))
    elif machine.homing and before is None:
        s.zero.insert(0, text("Home the machine: its limits only protect after that.",
                              "Haz el «home» de la máquina: sus límites solo protegen después."))


def _touch_xy(s: Setup) -> list:
    return [text("Spindle stopped. Bring the tool to the left side of the block with a sheet of paper in between. When the paper is "
                 "pinched, the centre is half the diameter of the tool plus the paper (0.1 mm) away: with a 6 mm tool, set X = -3.1.",
                 "Husillo parado. Acerca la herramienta a la cara izquierda del bloque con un papel en medio. Cuando el papel queda "
                 "pillado, el centro está a medio diámetro más el papel (0,1 mm): con una herramienta de 6 mm, pon X = -3.1."),
            text("The same on the front side (the one that looks at you): set Y = -3.1.",
                 "Lo mismo en la cara de delante (la que te mira): pon Y = -3.1.")]


def _named(s: Setup) -> list:
    """Which axis of the part goes along each one of the setup: the step «Material» asks for the block by them."""
    return ["XYZ"[_k(row)] for row in np.array(s.matrix)[:3, :3]]


def _check_xy() -> Text:
    return text("Check X and Y before cutting. For each 0.1 mm they are off, all that is cut from here moves 0.1 mm from what is already "
                "cut, and one side of the part is cut into. Touch the opposite face too, in X and in Y: from one reading to the other "
                "there has to be what the block measures there plus 6.2 mm (a 6 mm tool and two papers). If it differs by more than 0.1 mm, "
                "touch again.",
                "Comprueba X e Y antes de cortar. Por cada 0,1 mm de error, todo lo que se corta desde aquí se corre 0,1 mm respecto a "
                "lo ya cortado, y la pieza queda comida por un lado. Toca también la cara contraria, en X y en Y: de una lectura a la otra "
                "tiene que haber lo que mide ahí el bloque más 6,2 mm (una herramienta de 6 mm y dos papeles). Si difiere en más de 0,1 "
                "mm, vuelve a tocar.")


def _block_words(s: Setup) -> None:
    (sx, sy, sz), k = s.stock_mm, _closes(s)
    out = sz - s.grip_mm
    s.clamping = [
        text("This plan is made for a block of {x} × {y} × {z} mm ({a}, {b} and {c} of the part). Measure yours: no side may be smaller, "
             "nor more than {m} mm larger. If one is, write its size in the step «Material» and make the plan again: the tool would cut "
             "deeper than it can stand, or run into what it does not know about.",
             "Este plan está hecho para un bloque de {x} × {y} × {z} mm ({a}, {b} y {c} de la pieza). Mide el tuyo: ningún lado puede ser "
             "menor, ni más de {m} mm mayor. Si alguno lo es, escribe su medida en el paso «Material» y vuelve a hacer el plan: "
             "la herramienta cortaría más hondo de lo que aguanta, o chocaría con lo que no conoce.", x=sx, y=sy, z=sz, m=STOCK_OVER,
             **dict(zip("abc", _named(s)))),
        text("Check with a square that its sides are at right angles to each other and to its faces: once it is turned over, X and Y are "
             "taken from the same sides at another height. If you see light under the square, true up the block first.",
             "Comprueba con una escuadra que sus lados son perpendiculares entre sí y a sus caras: al darle la vuelta, X e Y se toman de "
             "los mismos lados a otra altura. Si ves luz por debajo de la escuadra, escuadra antes el bloque."),
        *_plate(s),
        text("Clean the jaws. Put the block on two equal parallels, with its {a} mm side along the jaws, which end up {w} mm apart, so "
             "that {g} mm are held and {o} mm stick out.",
             "Limpia las mordazas. Apoya el bloque en dos paralelas iguales, con su lado de {a} mm a lo largo de las mordazas, que quedan "
             "a {w} mm una de otra, de modo que se agarren {g} mm y sobresalgan {o} mm.", a=sx if k == 1 else sy, g=s.grip_mm, o=out,
             w=_apart(s)),
        text("Tighten, tap it down with a soft hammer and check that the parallels do not move. Pull at the block by hand: it must not "
             "give.",
             "Aprieta, asiéntalo con una maza blanda y comprueba que las paralelas no se mueven. Tira del bloque con la mano: no tiene que "
             "ceder.")]
    s.zero = _touch_xy(s)
    s.reference = text("The left, front and top faces of the raw block. Mark the left and the front ones with a pen: they are touched "
                       "again after turning it.",
                       "Las caras izquierda, de delante y de arriba del bloque en bruto. Marca con rotulador la izquierda y la de delante: "
                       "se vuelven a tocar al darle la vuelta.")
    if s.marks:
        s.clamping.append(text("With a pen, write A on its left face, B on the front one and C on the top one, as it is now: in every "
                               "setup it is measured from them.",
                               "Con un rotulador, escribe A en su cara izquierda, B en la de delante y C en la de arriba, tal como está "
                               "ahora: en todos los montajes se mide desde ellas."))
        s.zero = [text("Spindle stopped. To touch a face, bring the tool to it with a sheet of paper in between: when the paper is "
                       "pinched, the centre is half the diameter of the tool plus the paper (0.1 mm) away. With a 6 mm tool, 3.1 mm.",
                       "Husillo parado. Para tocar una cara, acerca la herramienta a ella con un papel en medio: cuando el papel queda "
                       "pillado, el centro está a medio diámetro más el papel (0,1 mm). Con una herramienta de 6 mm, a 3,1 mm."),
                  *_by_marks(s)]
        s.reference = _faces()


def comes_out(setups: list, operations: list) -> None:
    """Says in each setup in the jaws which holes come out under the block, so that the parallels are not under them. Once the steps are
    known: `planner`. Past the bottom of a hole go the point of a drill and, if it is through, 0.3 mm (`toolpath`) and 0.1 to spare."""
    for s in (s for s in setups if s.grip_mm > 0 and not s.blocks):
        found = {}                                                  # {hole: (mm under the block, how far its edge is from a jaw)}
        k, a, b = _closes(s), *s.keepout[:2]
        for o in (o for o in operations if o.setup == s.id and o.kind in ("drill", "bore", "ream", "tap")):
            for h in o.holes:
                deep = -s.stock_mm[2] - h["z_bottom"] + 0.4 * bool(h["through"]) + 0.3 * h["d_mm"] * (o.kind == "drill")
                at = h["xy"[k]]
                if deep > 0.05 and deep > found.get(h["id"], (0.0,))[0]:
                    found[h["id"]] = deep, min(at - a[k + 3], b[k] - at) - h["d_mm"] / 2
        if not found:
            continue
        deep, room = max(d for d, _ in found.values()), math.floor(min(r for _, r in found.values()) - 1)
        names = ", ".join(sorted(found, key=lambda n: (len(n), n))) if len(found) <= 6 else text("{n} holes", "{n} agujeros", n=len(found))
        how = text("against the jaws, and {w} mm thick at most", "pegadas a las mordazas, y de {w} mm de grueso como mucho", w=room) \
            if room >= 3 else text("put them between one and the next", "ponlas entre uno y otro")
        said = text("Some tools come out under it: {names}, up to {d} mm. No parallel may be under those holes: {how}. And leave {g} mm of "
                    "nothing under it, at least, down to the vise.",
                    "Por debajo asoman herramientas: {names}, hasta {d} mm. Que no quede ninguna paralela debajo de esos agujeros: {how}. "
                    "Y deja debajo {g} mm de hueco como poco, hasta la mordaza.", names=names, how=how, d=math.ceil(deep * 10) / 10,
                    g=math.ceil(deep) + 1)
        at = next((i for i, t in enumerate(s.clamping) if " parallels" in t.en), len(s.clamping) - 2)
        s.clamping.insert(at + 1, said)


def _faces() -> Text:
    return text("Faces A, B and C of the raw block: all the setups are measured from them.",
                "Las caras A, B y C del bloque en bruto: todos los montajes se miden desde ellas.")


def _by_marks(s: Held) -> list:
    """X and Y from the marked faces, wherever they are now. If the third one is below, Z depends on how high the block is."""
    out, turn = [], np.array(s.matrix)[:3, :3]
    look = {int(np.argmax(np.abs(turn @ v))): (name, (turn @ v).round()) for name, v in s.marks.items()}
    where = (("on the left", "a la izquierda", "on the right", "a la derecha"), ("at the front", "delante", "at the back", "al fondo"))
    for k, axis in enumerate("XY"):
        (name, w), (near, cerca, far, lejos) = look[k], where[k]
        if w[k] < 0:
            out.append(text("{x}: touch face {m}, which is {a}: {x} = -3.1 with a 6 mm tool.",
                            "{x}: toca la cara {m}, que está {b}: {x} = -3.1 con una herramienta de 6 mm.", x=axis, m=name, a=near,
                            b=cerca))
        else:
            out.append(text("{x}: face {m} is {a}. Touch it from there: it is {x} = {v}, so with a 6 mm tool set {x} = {z}. Do not use the "
                            "opposite one: your block may not measure exactly what is written here.",
                            "{x}: la cara {m} está {b}. Tócala por ese lado: es {x} = {v}, así que con una herramienta de 6 mm pon {x} = "
                            "{z}. No uses la contraria: puede que tu bloque no mida justo lo que pone aquí.", x=axis, m=name, a=far,
                            b=lejos, v=f"{s.stock_mm[k]:g}", z=f"{round(s.stock_mm[k] + 3.1, 3):g}"))
    s.by_height = look[2][1][2] < 0 or not s.raw
    return out


def _again_words(s: Held, before: Setup) -> None:
    """The same raw block, held another way."""
    s.clamping = [
        text("Take the block out and clean off the chips and the burrs.", "Saca el bloque y límpialo de viruta y de rebabas."),
        _turn(s, before),
        *_plate(s),
        text("Put it back on the parallels, so that {g} mm are held and {o} mm stick out, closing the jaws {how}. Tighten, tap it down and "
             "pull at it by hand: it must not give.",
             "Vuelve a ponerlo en las paralelas, de modo que se agarren {g} mm y sobresalgan {o} mm, cerrando las mordazas {how}. "
             "Aprieta, asiéntalo y tira de él con la mano: no tiene que ceder.", g=s.grip_mm, o=s.stock_mm[2] - s.grip_mm, how=_how(s))]
    s.zero, s.reference = [*_by_marks(s), _check_xy()], _faces()


def _turn(s: Setup, before: Setup) -> Text:
    turn = np.linalg.inv(np.array(s.matrix)[:3, :3])
    up, front = turn @ (0, 0, 1), turn @ (0, -1, 0)
    return text("Turn it: what in setup {n} was {a} goes up, and what was {b} looks at you.",
                "Gírala: lo que en el montaje {n} estaba {c} va arriba, y lo que estaba {d} te mira." if not s.raw else
                "Gíralo: lo que en el montaje {n} estaba {c} va arriba, y lo que estaba {d} te mira.", n=before.n,
                a=_was(up, before, "en"), b=_was(front, before, "en"), c=_was(up, before, "es"), d=_was(front, before, "es"))


def _plate(s: Setup) -> list:
    if s.holding != "fixture_plate":
        return []
    return [text("On a fixture plate, «jaws» are its low side clamps and stops: screw the stops first, and tighten the clamps against "
                 "them.",
                 "En una placa de fijación, las «mordazas» son sus bridas laterales bajas y sus topes: atornilla antes los topes y aprieta "
                 "las bridas contra ellos.")]


def _closes(s: Setup) -> int:
    """Along which axis the jaws close: that in which the two keepouts are apart."""
    a, b = s.keepout[:2]
    return 0 if a[3] <= b[0] + 1e-6 else 1


def _apart(s: Setup) -> float:
    k = _closes(s)
    return round(s.keepout[1][k] - s.keepout[0][k + 3], 1)


def _how(s: Setup) -> Text:
    """Which way the jaws close, and how far: whoever reads how much it is knows what they hold, and whether the vise opens that much."""
    return text("front to back until they are {w} mm apart", "de delante atrás hasta que queden a {w} mm una de otra", w=_apart(s)) \
        if _closes(s) == 1 else \
        text("from left to right until they are {w} mm apart", "de izquierda a derecha hasta que queden a {w} mm una de otra", w=_apart(s))


def _sizes(s: Held) -> Text:
    """The blocks that go beside the wall."""
    each = [text("{a} × {b} × {h} mm", "{a} × {b} × {h} mm", a=round(a, 1), b=round(b, 1), h=round(h, 2)) for a, b, h in s.blocks]
    if len(each) == 1:
        return text("a block of {a}", "un taco de {a}", a=each[0])
    return text("two blocks, one of {a} and another of {b}", "dos tacos, uno de {a} y otro de {b}", a=each[0], b=each[1])


def _with_blocks(s: Held) -> list:
    one = len(s.blocks) == 1
    return [
        text("Under the part there is only a thin wall now: do not hold it by that alone. You need {what}, with flat and parallel faces, "
             "of aluminium, brass or hard plastic (a drill may leave a mark). The last measure is the height: never lower than that.",
             "Debajo de la pieza ahora solo hay una pared fina: no la sujetes solo por ella. Necesitas {what}, de caras planas y "
             "paralelas, de aluminio, latón o plástico duro (alguna broca puede dejar marca). La última medida es el alto: nunca más "
             "bajo.", what=_sizes(s)),
        text("{it} goes in the gap beside the wall, on the same flat surface as it, and the part rests on top. If the part rocks, add "
             "paper between the two until it does not.{r}",
             "{it} va en el hueco que queda junto a la pared, sobre la misma superficie plana que ella, y la pieza apoya encima. Si la "
             "pieza cabecea, mete papel entre los dos hasta que no lo haga.{r}",
             r=text(" The corner of the part is not sharp there: break that edge of the block, {m} mm, so that it goes right in.",
                    " El rincón de la pieza no es vivo ahí: mata ese canto del taco, {m} mm, para que entre hasta el fondo.", m=ROUNDED)
             if s.rounded else "",
             it=text("The block", "El taco") if one else text("Each block", "Cada taco")),
        text("Hold the wall and {it} together, {g} mm high, closing the jaws {how}. Protect the finished faces with a strip of paper.",
             "Sujeta a la vez la pared y {it}, {g} mm de alto, cerrando las mordazas {how}. Protege las caras acabadas con una tira de "
             "papel.", g=s.grip_mm, how=_how(s), it=text("the block", "el taco") if one else text("the blocks", "los tacos")),
        text("Tighten just enough, tap the part down and pull at it by hand: nothing may move.",
             "Aprieta lo justo, asienta la pieza y tira de ella con la mano: nada se tiene que mover.")]


def _turned_words(s: Setup, before: Setup) -> None:
    sx, sy, sz = s.stock_mm
    s.clamping = [
        text("Take it out, clean off the chips and break the sharp edges with a fine file: a burr under the part lifts it.",
             "Sácala, límpiala de viruta y mata los cantos vivos con una lima fina: una rebaba debajo de la pieza la levanta."),
        text("Turn it over away from you, like a page that is turned upwards: what was on top goes down, the left stays on the left and "
             "the side that looked at you is now at the back.",
             "Dale la vuelta hacia el fondo, como una hoja que se pasa hacia arriba: lo que estaba arriba queda abajo, la izquierda sigue "
             "a la izquierda y la cara que te miraba queda al fondo."),
        *(_with_blocks(s) if s.blocks else [
            text("Hold it by the part that is already cut, not by the leftover: {g} mm high, closing the jaws {how}. Put parallels under "
                 "it that do not touch any drill, and protect the finished faces with a strip of paper or soft jaws.",
                 "Sujétala por la pieza ya cortada, no por el material que sobra: {g} mm de alto, cerrando las mordazas {how}. Pon debajo "
                 "paralelas que no estorben a ninguna broca, y protege las caras acabadas con una tira de papel o mordazas blandas.",
                 g=s.grip_mm, how=_how(s)),
            text("Tighten just enough, tap it down and check that the parallels do not move.",
                 "Aprieta lo justo, asiéntala y comprueba que las paralelas no se mueven.")])]
    s.zero = [
        text("X: touch the same left side as before, the one with the mark: X = -3.1 with a 6 mm tool.",
             "X: toca la misma cara izquierda de antes, la de la marca: X = -3.1 con una herramienta de 6 mm."),
        text("Y: the side with the other mark is now at the back. Touch it from behind: the face is Y = {y}, so with a 6 mm tool set Y = "
             "{z}. Do not use the front side: your block may not measure exactly what is written here.",
             "Y: la cara de la otra marca está ahora al fondo. Tócala por detrás: la cara es Y = {y}, así que con una herramienta de 6 mm "
             "pon Y = {z}. No uses la de delante: puede que tu bloque no mida justo lo que pone aquí.", y=f"{sy:g}",
             z=f"{round(sy + 3.1, 3):g}")]
    s.by_height = True
    s.reference = text("The faces made in setup {n}: the part rests on one and is held by its outline. The two marked sides of the block "
                       "give X and Y.",
                       "Las caras hechas en el montaje {n}: la pieza apoya en una y se sujeta por su contorno. Las dos caras marcadas del "
                       "bloque dan X e Y.",
                       n=before.n)
    if s.marks:
        s.zero = _by_marks(s)
        s.reference = text("The faces made in setup {n}: the part rests on one and is held by its outline. The marked faces of the block "
                           "that are left give X and Y.",
                           "Las caras hechas en el montaje {n}: la pieza apoya en una y se sujeta por su contorno. Las caras marcadas que "
                           "quedan del bloque dan X e Y.", n=before.n)
    s.zero.append(_check_xy())


def _touchable(s: Held, k: int) -> tuple:
    """(how far under the top the tip of the tool may go, [(where the part ends along `k`, whether there is a flat face there)] on the low
    and on the high side) of what the side of a tool can touch: over the jaws, and no deeper than a short tool sticks out."""
    part, free = _there(s.solid, s), s.stock_mm[2] - s.grip_mm
    tip = min(free - min(1.0, free / 4), OUT)
    tri, n, size = _triangles(part.trim_by_plane((0.0, 0.0, 1.0), -tip))
    ends = []
    for end, way in ((float(tri[:, :, k].min()), -1), (float(tri[:, :, k].max()), 1)):
        flat = (np.abs(tri[:, :, k] - end).max(axis=1) < 0.02) & (n[:, k] * way > 0.999 * size)
        ends.append((round(end, 3) + 0.0, bool(size[flat].sum() > 2.0 and np.ptp(tri[flat][:, :, 2]) > min(1.0, tip / 2))))
    return tip, ends


def _by_side(s: Held, k: int) -> Text:
    """X or Y from a face of the finished part that the tool gets to; if both ends are round, from the middle of the two."""
    axis, whole = "XY"[k], s.stock_mm[k]
    tip, ((low, flat), (high, other)) = _touchable(s, k) if s.solid is not None else (0.0, ((0.0, True), (whole, True)))
    under = math.floor(tip * 10) / 10
    if flat and abs(low) < 0.02:
        deep = text(", with the tip {t} mm under the top at most", ", con la punta a {t} mm como mucho por debajo de la cara de arriba",
                    t=under) if tip else ""
        return text("X: touch the leftmost side of the part{d}: X = -3.1 with a 6 mm tool.",
                    "X: toca el lado de la pieza que queda más a la izquierda{d}: X = -3.1 con una herramienta de 6 mm.",
                    d=deep) if k == 0 else \
            text("Y: touch the side that is nearest to you{d}: Y = -3.1.", "Y: toca el lado que queda más cerca de ti{d}: Y = -3.1.", d=deep)
    if flat or other:
        at = low if flat else high
        side, lado = ((("on the left", "a la izquierda"), ("on the right", "a la derecha")),
                      (("at the front", "por delante"), ("at the back", "por detrás")))[k][0 if flat else 1]
        return text("{x}: with the tip {t} mm under the top at most, touch the flat face {a}: it is {x} = {v}, so with a 6 mm tool set "
                    "{x} = {z}. Use that face and no other: the number is only good for it.",
                    "{x}: con la punta a {t} mm como mucho por debajo de la cara de arriba, toca la cara plana que hay {b}: es {x} = {v}, "
                    "así que con una herramienta de 6 mm pon {x} = {z}. Usa esa cara y no otra: el número solo vale para ella.",
                    x=axis, t=under, a=side, b=lado, v=f"{at:g}", z=f"{round(at + (-3.1 if flat else 3.1), 3):g}")
    (a, b), (c, d) = (("on the left", "on the right"), ("por la izquierda", "por la derecha")) if k == 0 else \
        (("at the front", "at the back"), ("por delante", "por detrás"))
    return text("{x}: there is no flat face to touch here. With the tip {t} mm under the top, touch the part {a}, where it sticks out "
                "most, and then {b} without changing the height. Take the tool to the middle of the two readings: there, set {x} = {v}.",
                "{x}: aquí no hay una cara plana que tocar. Con la punta a {t} mm por debajo de la cara de arriba, toca la pieza {c}, "
                "donde más sobresalga, y luego {d} sin cambiar de altura. Lleva la herramienta a la mitad entre las dos lecturas: ahí, "
                "pon {x} = {v}.", x=axis, t=under, a=a, b=b, c=c, d=d, v=f"{round((low + high) / 2, 3):g}")


def _side_words(s: Setup, before: Setup) -> None:
    s.clamping = [
        text("Take the part out and break its sharp edges with a fine file.", "Saca la pieza y mata sus cantos vivos con una lima fina."),
        _turn(s, before),
        text("Hold {g} mm of it in a vise, closing the jaws {how}, with soft jaws or paper: these faces are finished.",
             "Sujeta {g} mm en una mordaza, cerrando las mordazas {how}, con mordazas blandas o papel: estas caras ya están acabadas.",
             g=s.grip_mm, how=_how(s)),
        text("Check with a square that the face on top is level: the holes come out as straight as it is.",
             "Comprueba con una escuadra que la cara de arriba está nivelada: los agujeros saldrán tan rectos como ella.")]
    s.zero = [_by_side(s, k) for k in (0, 1)]
    s.reference = text("Finished faces of the part, as it is held now: those of the zero and the top one.",
                       "Caras acabadas de la pieza, tal como está sujeta ahora: las del cero y la de arriba.")


def _sheet_words(f: Features, s: Setup, before: Setup | None) -> None:
    sx, sy, sz = s.stock_mm
    hold = {
        "tabs": text("Screw the sheet down by its four corners, inside the first {a} × {b} mm of each: the tool does not go there.",
                     "Atornilla la plancha por sus cuatro esquinas, dentro de los primeros {a} × {b} mm de cada una: la herramienta no "
                     "pasa por ahí.",
                     a=SCREW[0], b=SCREW[1]),
        "clamps": text("Clamp the sheet by its four corners: each clamp may take up to {a} mm along the sheet, {b} mm into it and {c} mm "
                       "over it.",
                       "Embrida la plancha por sus cuatro esquinas: cada brida puede ocupar hasta {a} mm a lo largo, {b} mm hacia dentro y "
                       "{c} mm por encima.",
                       a=FOOT[0], b=FOOT[1], c=FOOT[2]),
        "vacuum": text("Close the holes of the vacuum table that the sheet does not cover, switch it on and pull at the sheet: it must not "
                       "slide.",
                       "Tapa los agujeros de la mesa de vacío que la plancha no cubre, enciéndela y tira de la plancha: no tiene que "
                       "deslizar.")}[s.holding]
    if before is None:
        s.clamping = [
            text("Fix to the table a flat sacrificial board (MDF) larger than the sheet: the tool goes up to 1 mm into it.",
                 "Fija a la mesa un tablero de sacrificio plano (DM), mayor que la plancha: la herramienta entra en él hasta 1 mm."),
            text("Measure the sheet: at least {x} × {y} mm, and {z} mm thick, {m} mm more at most. If yours is another one, write its size in "
                 "the step «Material» and make the plan again.",
                 "Mide la plancha: {x} × {y} mm como poco, y {z} mm de grueso, {m} mm más como mucho. Si la tuya es otra, escribe su medida "
                 "en el paso «Material» y vuelve a hacer el plan.",
                 x=sx, y=sy, z=sz, m=STOCK_OVER),
            hold]
        s.zero = _touch_xy(s)
        s.reference = text("The left and front edges of the sheet, and its top face, which is not cut at the frame.",
                           "Los cantos izquierdo y de delante de la plancha, y su cara de arriba, que en el marco no se corta.")
        return
    s.clamping = [
        text("Without moving the sheet, go through the two {d} mm holes with a drill of that size and make them {p} mm deep in the board.",
             "Sin mover la plancha, pasa una broca de {d} mm por los dos agujeros de ese diámetro y hazlos de {p} mm de hondo en el "
             "tablero.",
             d=PIN["d_mm"], p=PIN["depth_mm"]),
        text("Take the sheet off, clean everything and put two {d} mm pins in the board.",
             "Quita la plancha, límpialo todo y mete dos pasadores de {d} mm en el tablero.", d=PIN["d_mm"]),
        text("Turn the sheet over away from you, like a page that is turned upwards: the left stays on the left. Put it back on the two "
             "pins.",
             "Dale la vuelta a la plancha hacia el fondo, como una hoja que se pasa hacia arriba: la izquierda sigue a la izquierda. "
             "Vuelve a meterla en los dos pasadores."),
        hold]
    up = placed(f, s)[0][2] + sz
    if up > 0.05:
        s.clamping.insert(-1, text("The face of the part that is now below was lowered, and does not touch the board: put something {h} mm "
                                   "thick and flat under it, so that it does not bend nor tremble.",
                                   "La cara de la pieza que ahora queda abajo se rebajó y no toca el tablero: pon debajo algo plano de {h} "
                                   "mm de grueso, para que no se doble ni tiemble.", h=up))
    s.zero = [
        text("Do not touch X nor Y: the pins leave the sheet in the same place. If the machine was switched off, first find again the zero "
             "of setup {n} on the pins: they are at Y = {y}, X = {a} and X = {b}.",
             "No toques X ni Y: los pasadores dejan la plancha en el mismo sitio. Si se apagó la máquina, busca antes el cero del montaje "
             "{n} en los pasadores: están en Y = {y}, X = {a} y X = {b}.", n=before.n, y=f"{s.pins[0]['y']:g}", a=f"{s.pins[0]['x']:g}",
             b=f"{s.pins[1]['x']:g}")]
    s.by_height = True
    s.reference = text("The two pins give X and Y; the face that was on top rests on the board.",
                       "Los dos pasadores dan X e Y; la cara que estaba arriba apoya en el tablero.")


# ---------------------------------------------------------------------------------------------------- what is held badly
def _hollow(solid, s: Held, most: float) -> tuple | None:
    """(times its thickness that a wall the jaws press goes without anything behind it, its thickness, how much of it, the gap behind it) of
    the worst one: there is a gap from jaw to jaw, and what joins the two sides, over it or beside it, is more than `most` times its
    thickness away. A wall that ends in the air counts double."""
    import shapely
    k, a, b, floor = s.hold.k, s.hold.low, s.hold.high, -s.stock_mm[2]
    box = solid.bounding_box()
    at = np.arange(box[1 - k] + 0.5, box[4 - k], 1.0)
    ends = np.array([[(a - 1, v), (b + 1, v)] if k == 0 else [(v, a - 1), (v, b + 1)] for v in at])
    lines, gap = shapely.linestrings(ends), np.zeros(len(at))
    web, wall = np.full(len(at), math.inf), np.full(len(at), math.inf)        # how high what joins them is, and how thick they are
    for z in np.arange(floor + 0.5, box[5], 1.0):
        rings = [shapely.Polygon(p) for p in solid.slice(z).to_polygons() if len(p) > 2]
        section = functools.reduce(shapely.symmetric_difference, rings, shapely.Polygon())
        for i, cut in enumerate(shapely.intersection(lines, section)):
            parts = sorted((p.bounds[k], p.bounds[k + 2]) for p in getattr(cut, "geoms", [cut]) if p.length > 0.01)
            if len(parts) == 1:
                web[i] = min(web[i], z - floor)
            elif parts and z < floor + s.grip_mm and parts[0][0] < a + 0.05 and parts[-1][1] > b - 0.05:
                wall[i] = min(wall[i], parts[0][1] - parts[0][0], parts[-1][1] - parts[-1][0])
                gap[i] = max(gap[i], *(q[0] - p[1] for p, q in zip(parts, parts[1:])))
    firm = web <= np.where(wall < math.inf, most * np.where(wall < math.inf, wall, 0.0), s.grip_mm)
    free, out = (wall < math.inf) & ~firm, []
    for run in np.split(np.arange(len(at)), np.flatnonzero(np.diff(free)) + 1):
        if len(run) and free[run[0]]:
            thick, both = float(wall[run].min()), run[0] > 0 and run[-1] < len(at) - 1 and firm[run[0] - 1] and firm[run[-1] + 1]
            out.append((float(min(len(run) / (2 if both else 1), web[run].max()) / thick), thick, len(run), float(gap[run].max())))
    return max((x for x in out if x[0] > most), default=None)


def _stands(solid, s: Held) -> float:
    """mm along the jaws that the flat face it rests on measures."""
    tri, n, size = _triangles(solid)
    under = tri[(np.abs(tri[:, :, 2] + s.stock_mm[2]).max(axis=1) < 0.02) & (n[:, 2] < -0.999 * size)]
    return float(np.ptp(under[:, :, 1 - s.hold.k])) if len(under) else 0.0


def _badly_held(f: Features, s: Held, solid, limits: tuple, empty: float) -> list:
    """How the jaws hold what they hold: too thin, too short, hollow, or with nothing under it."""
    out, g, bad, wall, drills = [], s.hold, s.hold.bad(limits), round(s.hold.thin, 1), s.side and not s.milled

    def say(code: str, level: str, en: str, es: str, **v) -> None:
        out.append(notice(code, level, en, es, n=s.n, **v))
    if s.blocks:
        say("thin_grip", "warning",
            "In setup {n} all there is under the part is a thin wall, and held by it alone it would be torn out. It takes {what} beside "
            "it, as the setup says: have it ready before you start.",
            "En el montaje {n} debajo de la pieza solo hay una pared fina, y cogida solo por ella se soltaría. Hace falta {what} a su "
            "lado, como dice el montaje: tenlo preparado antes de empezar.", what=_sizes(s))
    elif drills and bad:
        say("thin_grip", "warning",
            "In setup {n} the part is held by a wall only {w} mm thick, and it is drilled up to {a} mm away from the jaws: put something "
            "flat under what sticks out, and stop if it gives way.",
            "En el montaje {n} la pieza se sujeta por una pared de solo {w} mm, y se taladra hasta a {a} mm de las mordazas: apoya por "
            "debajo lo que sobresale, y para si cede.", w=wall, a=round(g.arm))
    elif bad == 2:
        low, top = _span(f, s.up)
        say("thin_grip", "error",
            "In setup {n} the jaws only get hold of a wall {w} mm thick, and it is cut up to {a} mm away from it: it bends, it shakes "
            "and it may be torn out of the vise. Do not hold it like that. Make soft jaws with its shape, that support it underneath "
            "too; or cut it from a sheet with tabs, if your tools get {h} mm deep; or print it.",
            "En el montaje {n} las mordazas solo cogen una pared de {w} mm, y se corta hasta a {a} mm de ella: se dobla, vibra y puede "
            "salir despedida. No la sujetes así. Haz mordazas blandas con su forma, que la apoyen también por debajo; o sácala de una "
            "plancha con puentes, si tus fresas llegan a {h} mm de hondo; o imprímela.", w=wall, a=round(g.arm), h=round(top - low, 1))
    elif bad:
        say("thin_grip", "warning",
            "In setup {n} the jaws get hold of a wall only {w} mm thick, and it is cut up to {a} mm away from it: it may bend and shake. "
            "Support what sticks out from below, and stop at the first chatter.",
            "En el montaje {n} las mordazas cogen una pared de solo {w} mm, y se corta hasta a {a} mm de ella: se puede doblar y vibrar. "
            "Apoya por debajo lo que sobresale, y para a la primera vibración.", w=wall, a=round(g.arm))
    if s.raw or solid is None:
        return out
    if _hardly(s) and drills:
        say("round_outline", "warning",
            "In setup {n} the jaws hardly touch flat sides of the part ({a} mm²): bore soft jaws to its shape, or use a V-block.",
            "En el montaje {n} las mordazas casi no tocan caras planas de la pieza ({a} mm²): haz mordazas blandas con su forma, o usa un "
            "prisma en V.", a=round(g.touched, 1))
    elif _hardly(s):
        say("round_outline", "error",
            "In setup {n} the jaws hardly touch flat sides of the part ({a} mm²): it would turn between them or be torn out while it is cut. "
            "Do not hold it like that. Cut it from a sheet with tabs: it stays joined to the sheet until you cut them.",
            "En el montaje {n} las mordazas casi no tocan caras planas de la pieza ({a} mm²): giraría entre ellas o saldría despedida al "
            "cortarla. No la sujetes así. Sácala de una plancha con puentes: sigue unida a ella hasta que los cortas.", a=round(g.touched, 1))
    elif g.turns and not drills:
        say("short_grip", "error",
            "In setup {n} the jaws only touch {l} mm of the length of the part one in front of the other, and it is cut up to {a} mm away: "
            "it would turn between them. Do not hold it like that. Cut it from a sheet with tabs: it stays joined to the sheet until you cut them.",
            "En el montaje {n} las mordazas solo tocan, una frente a la otra, {l} mm del largo de la pieza, y se corta hasta a {a} mm: "
            "giraría entre ellas. No la sujetes así. Sácala de una plancha con puentes: sigue unida a ella hasta que los cortas.",
            l=round(g.length, 1), a=round(g.turn))
    elif g.short:
        say("short_grip", "warning",
            "In setup {n} the jaws only touch {l} mm of the length of the part, and it is cut up to {a} mm away: it may turn between them. "
            "Use soft jaws with its shape, or put stops against its sides.",
            "En el montaje {n} las mordazas solo tocan {l} mm del largo de la pieza, y se corta hasta a {a} mm: puede girar entre ellas. "
            "Usa mordazas blandas con su forma, o ponle topes a los lados.", l=round(g.length, 1), a=round(g.turn))
    if s.blocks:
        return out
    hollow = _hollow(solid, s, empty)
    if hollow:
        say("hollow_grip", "warning",
            "In setup {n} the jaws press on a wall {w} mm thick with nothing behind it for {r} mm: it bends inwards. Before tightening, "
            "fill the gap with a block {g} mm wide that just goes in, no higher than {h} mm.",
            "En el montaje {n} las mordazas aprietan una pared de {w} mm que no tiene nada detrás en {r} mm: se dobla hacia dentro. "
            "Antes de apretar, rellena el hueco con un taco de {g} mm de ancho que entre justo, de {h} mm de alto como mucho.",
            w=round(hollow[1], 1), r=hollow[2], g=round(hollow[3], 1), h=s.grip_mm)
    if _stands(solid, s) < RESTS * g.side:
        down = _minus(s.up)
        over = min((_span(f, down)[1] - v["z"] for v in view(f, down).floors if v["area_mm2"] > FLAT), default=0.0)
        say("no_rest", "warning",
            "In setup {n} the part has nothing flat underneath to stand on, and it rocks. {what} Then check with a square that it is "
            "straight before tightening.",
            "En el montaje {n} la pieza no tiene debajo nada plano en que apoyar, y cabecea. {what} Luego comprueba con una escuadra que "
            "está recta antes de apretar.",
            what=text("Its first flat face is {h} mm higher: put equal pieces of that thickness under it.",
                      "Su primera cara plana queda {h} mm más arriba: pon debajo de ella calzos iguales de ese grueso.", h=round(over, 2))
            if over > 0.05 else text("Hold it up by hand.", "Aguántala con la mano."))
    return out


def _in_holes(f: Features, up, points: np.ndarray) -> np.ndarray:
    """Which of those points are of the holes along `up`."""
    out = np.zeros(len(points), dtype=bool)
    for h in (h for h in f.holes if along(h, up)):
        off = points - np.asarray(h.position)
        deep = off @ h.axis
        away = np.linalg.norm(off - np.outer(deep, h.axis), axis=1)
        out |= (away < h.d_mm / 2 + 0.05) & (deep < 0.05) & (deep > -h.depth_mm - 0.35 * h.d_mm - 0.05)              # and its tip
    return out


def _told(f: Features, s: Held, points: np.ndarray) -> np.ndarray:
    """Which of those points are of something that is made from a side or that has a notice with its name: the holes along it, and
    `pockets`. All of them if it is not known what the planner does there."""
    if s.pockets is None:
        return np.ones(len(points), dtype=bool)
    out = _in_holes(f, s.up, points)
    x, y, z = (np.column_stack([points, np.ones(len(points))]) @ np.array(s.matrix).T)[:, :3].T
    for top, bottom, region in s.pockets:
        import shapely
        out |= (z < top + 0.05) & (z > bottom - 0.05) & shapely.contains_xy(region.buffer(0.3), x, y)
    return out


def _untold(f: Features, setups: list, shape, below: list, not_held=()) -> list:
    """[(side, mm², a point of it)] of what is only seen from a side, and there nobody makes it nor says that it does not. `below`: another
    way that is seen from; `not_held`: sides nothing is made from, and only their holes are said by name."""
    p, _, area, _ = _body(shape).samples
    sides = {_vec(s.up): functools.partial(_told, f, s) for s in (*setups[0].gone, *(s for s in setups if s.side))}
    sides.update({_vec(up): functools.partial(_in_holes, f, up) for up in not_held})
    left = ~np.any([_seen(shape, _vec(u)) for u in (*(s.up for s in setups if not s.side), *below)], axis=0)
    seen = {up: left & _seen(shape, up) for up in sides}
    for up, told in sides.items():
        left[seen[up]] &= ~told(p[seen[up]])
    out = []
    for up in sides:
        mine = left & seen[up]
        left &= ~mine
        if area[mine].sum() > 2:
            middle = np.average(p[mine], axis=0, weights=area[mine])
            out.append((up, float(area[mine].sum()), p[mine][np.linalg.norm(p[mine] - middle, axis=1).argmin()]))
    return out


def _no_spare(f: Features, setups: list) -> list:
    """With a block as high as the part none of its two faces is cut: they are those of the block."""
    main = next(s for s in setups if not s.side)
    (lo, hi), k, (low, top) = block(setups), _k(main.up), _span(f, main.up)
    if hi[k] - lo[k] - (top - low) > 0.1:
        return []
    what = text("sheet", "plancha") if main.holding in SHEET else text("block", "bloque")
    return [notice("no_spare_height", "info",
                   "Your {b} is as thick as the part along {x}, {h} mm: neither of those two faces is planed, so the part comes out as "
                   "thick as your {b} is, with its faces as they are. If it has to measure {h} mm, start from one at least 1 mm thicker.",
                   "Tu {b} mide lo mismo que la pieza en {x}, {h} mm: ninguna de esas dos caras se planea, así que la pieza saldrá tan "
                   "gruesa como sea tu {b}, y con esas caras como vengan. Si tiene que medir {h} mm, parte de una medida 1 mm mayor como "
                   "poco.", b=what, x="XYZ"[k], h=round(top - low, 2))]


def notices(features: Features, setups: list, shape=None, material: str | None = None) -> list:
    """Of the whole plan: what no setup sees, with where (part frame), and what is held badly."""
    out, sheets = [], [s for s in setups if s.holding in SHEET]
    not_held, more = {up: grip for s in setups for up, grip in s.not_held if not any(t.up == up for t in setups)}, {}
    if shape is not None:
        below = [_minus(sheets[0].up)] if len(sheets) == 1 else []                       # that of the sheet itself
        said = [*not_held, *(s.up for s in setups[0].gone)]                              # what is missing there is said apart
        for up, much, where in _untold(features, setups, shape, below, not_held):
            if up in map(_vec, not_held):
                more[up] = round(much)
                continue
            out.append(notice("cannot_reach", "warning",
                              "{a} mm² on the {f} side of the part are not made, besides its holes and what has its own notice: from a "
                              "side only holes, closed pockets with straight walls and their bevels are cut. Draw it like that, or "
                              "finish it by hand afterwards.",
                              "En la cara {f} de la pieza quedan {a} mm² sin hacer, aparte de sus agujeros y de lo que ya tiene su aviso: "
                              "desde un costado solo se hacen agujeros, cajeras cerradas de paredes rectas y sus biseles. Dibújalo así, "
                              "o acábalo a mano después.",
                              at=tuple(round(float(x), 2) for x in where), a=round(much), f=_axis(up)))
        much, where = _hidden(shape, tuple({_vec(up) for up in (*(s.up for s in setups), *below, *said)}), features)
        if much > 2:
            out.append(notice("cannot_reach", "warning",
                              "{a} mm² of the part cannot be touched by a straight tool from any of these setups: that will not come out "
                              "as designed.",
                              "Hay {a} mm² de la pieza que una herramienta recta no toca desde ninguno de estos montajes: eso no saldrá "
                              "como en el diseño.",
                              at=tuple(round(float(x), 2) for x in where) if where is not None else None, a=round(much)))
    for up, grip in not_held.items():
        lost = [h for h in features.holes if _from(features, h, [up]) and not _from(features, h, [s.up for s in setups])]
        names, across = ", ".join(h.id for h in lost), bool(lost) and all(h.through for h in lost)
        rest = text(" and {a} mm² more", " y {a} mm² más", a=more[_vec(up)]) if more.get(_vec(up)) else ""
        out.append(notice("low_grip", "warning",
                          "What goes in from the {a} side of the part{h} is not made: it gets so far down that only {g} mm would be left to "
                          "hold the part by. Make it afterwards by hand, on a drill press{o}",
                          "Lo que entra por la cara {a} de la pieza{h} no se hace: baja tanto que solo quedarían {g} mm por donde sujetarla. "
                          "Hazlo después a mano, en un taladro de columna{o}", a=_axis(up), g=grip,
                          o=text(", half of it from each end; or on a lathe, if it goes along the axis of a round part.",
                                 ", la mitad por cada lado; o en un torno, si va por el eje de una pieza redonda.") if across else
                          text(", or draw it shallower.", ", o dibújalo menos hondo."),
                          h=text(" ({n}{r})", " ({n}{r})", n=names, r=rest) if names else ""))
    solid = _solid(shape) if shape is not None else None
    for s in setups:
        if s.holding in SHEET:
            continue
        firm = round(s.grip_mm if s.raw or s.blocks or _hardly(s) else min(s.grip_mm, s.hold.tall), 2)       # over that, they do not touch
        high = s.stock_mm[2] - firm
        if firm < LEAST_GRIP:
            out.append(notice("low_grip", "error",
                              "In setup {n} there are only {g} mm to hold it by: it would come loose while it is cut. Do not hold it like "
                              "that: cut it from a sheet with tabs{m}.",
                              "En el montaje {n} solo hay {g} mm por donde sujetarla: se soltaría al cortarla. No la sujetes así: sácala de "
                              "una plancha con puentes{m}.", n=s.n, g=firm,
                              m=text(", or start from a higher block", ", o parte de un bloque más alto") if s.raw else ""))
        elif firm < GOOD_GRIP:
            out.append(notice("low_grip", "warning",
                              "In setup {n} there are only {g} mm to hold it by: it may come loose. Better on a sheet with tabs, or glued "
                              "to a plate.",
                              "En el montaje {n} solo hay {g} mm por donde sujetarla: se puede soltar. Mejor en plancha con puentes, o "
                              "pegada a una placa.",
                              n=s.n, g=firm))
        elif firm < GRIP[0] or high >= LOOSE * firm:
            out.append(notice("low_grip", "warning" if high > 4 * firm else "info",
                              "In setup {n} it is held by {g} mm only, with {h} mm above the jaws: tighten well and stop at the first "
                              "chatter.",
                              "En el montaje {n} se sujeta solo por {g} mm, con {h} mm por encima de las mordazas: aprieta bien y para a "
                              "la primera vibración.", n=s.n, g=firm, h=high))
        out += _badly_held(features, s, _there(solid, s), _limits(material), _empty(material))
    out += _no_spare(features, setups)
    if len(sheets) == 2:
        other = sheets[0].up
        low, top = _span(features, other)
        v = view(features, other)
        if worked(features, other) >= top - low - 0.01 and not v.chamfers and v.freeform_mm2 <= 1:
            out.append(notice("one_setup_would_do", "info",
                              "With a sheet of exactly {h} mm and no allowance on its faces, this part is made in one setup less.",
                              "Con una plancha de {h} mm justos y sin sobrante en sus caras, esta pieza se hace en un montaje menos.",
                              h=top - low))
    return out
