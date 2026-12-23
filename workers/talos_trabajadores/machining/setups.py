"""How the part is held and from where it is cut: `choose(features, stock, machine, holding, shape) -> [Setup]`.

Two ways. **In the jaws** (`vise`, `fixture_plate`) the block is some millimetres higher than the part: those are what is held first; the
first setup leaves the whole outline done and the second one holds the part by it, faces those millimetres off and does what is left. **On a
sheet** (`tabs`, `clamps`, `vacuum`) the frame around the part is what is held, on a board that may be cut into, and the part comes out in
the last setup. What needs to be seen from a side goes after, in the vise, one setup per side; but if the finished part leaves little to
hold it by, the holes of the sides go first, through the raw face, with the block still whole. Then everything is measured from three faces
of the block, marked A, B and C.

`shape` (the solid) is needed to know for certain that no face is left without a direction and that the jaws get hold of something;
without it, the features decide. `Setup.zero` comes with X and Y: `planner.zero_steps` puts Z after them, with what the block measures if
`by_height`. `block(setups)`: the block, in the frame of the part. `around(setup, low)`: what there is around the holes. `notices(…)`: what
should be known before cutting.

Ours, and not of a source: the constants below, and the vise and the clamps being of these sizes."""

from __future__ import annotations

import functools
import math

import numpy as np

from .cutting import fail, notice, text
from .model import Features, Machine, Setup, Stock, Text

SHEET = ("tabs", "clamps", "vacuum")
GRIP = (5.0, 10.0)          # mm held of the block that is not part: least and most (a fifth of the height in between)
GOOD_GRIP = 3.0             # mm: with less it is not held by there if there is another way
TOP_GRIP = 15.0             # mm: a vise does not get hold of more
OVER_JAW = 0.6              # mm between the jaws and the lowest thing that is cut
TALL = (25.0, 1.5)          # a part higher than this, and than this many times its lowest side, is standing on end: tools do not reach
UNDER = 0.5                 # mm under the part the outline goes, so that no skin is left
MARGIN = {"tabs": 18.0, "clamps": 22.0, "vacuum": 18.0}      # mm of sheet around the part: the cut, a wall and what holds
CUT_AROUND = 8.0            # mm that the cut around the part takes
JAW, FOOT, SCREW = 15.0, (20.0, 12.0, 12.0), (8.0, 8.0, 4.0)       # thickness of a jaw; clamp and screw: along, into the sheet, over it
OUT, NUT = 18.0, 17.0       # mm a short tool sticks out, less 2 to spare; radius of the nut that holds it (ER20)
PIN = {"d_mm": 6.0, "depth_mm": 8.0}
DEEP = (12.0,
        5.0)          # mm, and times its diameter: a hole that ends deeper than both is made from its nearer end, though it adds a side
RAW_DEEP = 15.0             # the same, for a hole that is made through the raw face
FACES = {"en": ("on top", "at the bottom", "on the left", "on the right", "at the front", "at the back"),
         "es": ("arriba", "abajo", "a la izquierda", "a la derecha", "hacia ti", "al fondo")}


class Held(Setup):
    """A setup, and what the planner needs to know of it and the contract does not say."""
    solid = None            # the part, in its frame
    raw = False             # it holds the block by its raw sides
    side = False            # only holes are made in it
    by_height = False       # its top is a raw face: where it is depends on what the block of each one measures
    marks = None            # {letter: direction it looks, in the frame of the part}: the raw faces everything is measured from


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


def worked(f: Features, up) -> float:
    """How high over the bottom is the lowest thing that is only cut from `up`, besides the top face; the height of the part if nothing."""
    low, top = _span(f, up)
    heights = [v["z"] - low for v in view(f, up).floors if v["z"] < top - 0.01]
    heights += [np.dot(h.position, up) - h.depth_mm - low for h in f.holes if not h.through and np.dot(h.axis, up) > 0.999]
    return min([top - low, *heights])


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


def _unseen(f: Features, shape, ups: list) -> tuple:
    return (sum(view(f, u).hidden_mm2 for u in ups[:2]) / 1e3, None) if shape is None else _hidden(shape, tuple(sorted(ups)))


@functools.lru_cache(maxsize=32)
def _hidden(shape, ups: tuple) -> tuple:
    from .features import hidden_from
    return hidden_from(shape, list(ups))


def directions(f: Features, shape=None) -> tuple:
    """(up, [side, …]): it is done from `up` and its opposite, and from each side. As few setups as possible, without standing the part on
    end; then, that nothing is left unseen; then, the lower it lies the better."""
    axes = [tuple(float(i == k) for i in range(3)) for k in (2, 1, 0)]
    highs = {a: _span(f, a)[1] - _span(f, a)[0] for a in axes}
    cost = {a: len(_sides(f, a)) + 2 * (highs[a] > max(TALL[0], TALL[1] * min(highs.values()))) for a in axes}
    ways = []
    for a in axes:
        sides = _sides(f, a)
        if cost[a] == min(cost.values()):
            low, top = _span(f, a)
            ways.append((round(_unseen(f, shape, [a, _minus(a), *sides])[0], -1), round(top - low, 3), len(ways), a, sides))
    unseen, _, _, up, sides = min(ways)
    while shape is not None and unseen > 2 and len(sides) < 4:
        others = [s for a in axes for s in (a, _minus(a)) if not np.dot(s, up) and s not in sides]
        more = [(_unseen(f, shape, [up, _minus(up), *sides, s])[0], s) for s in others]
        best = min(more, default=(unseen, None))
        if best[0] > unseen - 5:
            break
        unseen, sides = best[0], [*sides, best[1]]
    return up, sides


def _much(f: Features, up) -> tuple:
    """How much there is to do from `up`; between two the same, the positive side."""
    top = _span(f, up)[1]
    floors = sum(v["z"] < top - 0.01 for v in view(f, up).floors)
    return floors + len(view(f, up).chamfers) + sum(not h.through and np.dot(h.axis, up) > 0.999 for h in f.holes), up


def _hold(f: Features, up, done: float | None = None) -> float:
    """How many mm of the part the jaws can hold when it is cut from `up`. `done`: how high its outline is already finished."""
    low, top = _span(f, up)
    high = top - low
    return min(min(worked(f, up), high if done is None else done) - OVER_JAW, max(0.6 * high, GOOD_GRIP), TOP_GRIP)


def _order(f: Features, up) -> tuple:
    """(first, second) in the jaws. What the first one leaves done has to be enough to hold the part by in the second, and what was on top,
    enough to rest on; and then, first the side with more to do, so that the second one only has to face it."""
    ways = ((up, _minus(up)), (_minus(up), up))
    return max(ways, key=lambda w: (_hold(f, w[1]) >= GOOD_GRIP, _rests(f, w[0]) >= 0.75, _much(f, w[0])))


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


def _contact(solid, low: float, high: float) -> dict:
    """What two jaws would touch between two heights: {0 or 1 (X or Y of the setup): (mm² of the worse side, from, to)}."""
    zone = solid.trim_by_plane((0.0, 0.0, 1.0), low).trim_by_plane((0.0, 0.0, -1.0), -high)
    mesh = zone.to_mesh64()
    if not zone.num_tri():
        return {}
    tri = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
    out = {}
    size = np.linalg.norm(n, axis=1)
    for k in (0, 1):
        a, b = float(tri[:, :, k].min()), float(tri[:, :, k].max())
        sides = [size[(np.abs(tri[:, :, k] - end).max(axis=1) < 0.02) & (n[:, k] * way > 0.999 * size)].sum()
                 for end, way in ((a, -1), (b, 1))]
        out[k] = (float(min(sides)), a, b)
    return out


def _jaws(setup: Setup, solid, box) -> tuple:
    """([keepout, keepout], 0 or 1: the axis they close along, mm² they touch)."""
    (sx, sy, sz), grip = setup.stock_mm, setup.grip_mm
    size = (sx, sy)
    found = _contact(solid, -sz, -sz + grip) if solid is not None else {}
    found = found or {k: (size[1 - k] * grip, float(box[0][k]), float(box[1][k])) for k in (0, 1)}
    k = 1 if found[1][0] >= 0.8 * found[0][0] else 0                      # along the X of the machine, unless the other way is much better
    touch, a, b = found[k]
    out = []
    for lo, hi in ((a - JAW, a), (b, b + JAW)):
        jaw = [-10.0, -10.0, -sz, sx + 10.0, sy + 10.0, -sz + grip]
        jaw[k], jaw[k + 3] = lo, hi
        out.append([round(v, 3) for v in jaw])
    return out, k, touch


def _on_the_sheet(holding: str, sx: float, sy: float) -> list:
    if holding == "vacuum":
        return []
    along_, into, over = FOOT if holding == "clamps" else SCREW
    return [[x, y, 0.0, x + along_, y + into, over] for y in (0.0, sy - into) for x in (0.0, sx - along_)]


# ---------------------------------------------------------------------------------------------------- the setups
def choose(features: Features, stock: Stock, machine: Machine, holding: str, shape=None) -> list:
    """The setups, in order. `too_big` if the part does not fit in the block, or the block in the machine."""
    up, sides = directions(features, shape)
    solid = _solid(shape) if shape is not None else None
    out = _sheet(features, stock, machine, holding, up, shape) if holding in SHEET else _held(features, stock, machine, holding, up, solid)
    after = [_from_the_side(features, machine, side, sides, solid, "vise" if holding in SHEET else holding) for side in sides]
    before = []
    if holding not in SHEET and any(_badly(s) for s in after):
        before = [_before(features, machine, side, sides, *block(out), holding) for side in sides]
    out = [*before, *out] if before and all(before) else [*out, *after]
    for s in out:
        s.solid = solid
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


def _held(f: Features, stock: Stock, machine: Machine, holding: str, up, solid) -> list:
    first, second = _order(f, up)
    low, top = _span(f, first)
    high, k = top - low, _k(first)
    clear = math.ceil(2 * max(UNDER + 0.5, _tips(f, first))) / 2
    grip = float(np.clip(round(0.2 * high), *GRIP))
    if stock.auto:
        lo, hi = np.array(f.box_min, float), np.array(f.box_max, float)
        for e in _across(first):
            lo[_k(e)] -= stock.allowance_side_mm
            hi[_k(e)] += stock.allowance_side_mm
        over, under = stock.allowance_top_mm, grip + clear
        lo[k], hi[k] = (lo[k] - under, hi[k] + over) if first[k] > 0 else (lo[k] - over, hi[k] + under)
    else:
        lo, hi = _given(f, stock)
        over = under = (hi[k] - lo[k] - high) / 2
        if under - clear >= GOOD_GRIP:
            grip = min(under - clear, TOP_GRIP)
        else:                                                                   # nothing to spare under it: by the part, and the rest after
            grip = max(min(under + max(4.0, 0.25 * high), under + 0.45 * high), 1.0)
    size = hi - lo
    x = _longer(first, size, machine, CUT_AROUND)
    y = np.cross(first, x)
    a = _setup(1, first, _matrix(first, x, lo, hi), (abs(size @ x), abs(size @ y), size[k]), holding, grip_mm=round(grip, 2))
    raw = np.array([0, 0]), np.array(a.stock_mm[:2])
    a.keepout, a.raw = _jaws(a, None, raw)[0], True
    # the second one finds the block without what was faced off
    lo2, hi2 = lo.copy(), hi.copy()
    lo2[k], hi2[k] = (lo[k], f.box_max[k]) if first[k] > 0 else (f.box_min[k], hi[k])
    done = high if under >= grip else high - (grip - under)                      # of the outline, from the face that is now down
    b = _setup(2, second, _matrix(second, x, lo2, hi2), (*a.stock_mm[:2], high + under), holding,
               grip_mm=round(max(_hold(f, second, done), 0.5), 2))
    b.keepout = _jaws(b, _there(solid, b), placed(f, b))[0]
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


def _from_the_side(f: Features, machine: Machine, up, sides: list, solid, holding: str) -> Held:
    """The finished part, held by what is under the holes that are made from there."""
    lo, hi = np.array(f.box_min, float), np.array(f.box_max, float)
    low, top = _span(f, up)
    size, x = hi - lo, _longer(up, hi - lo, machine, 0.0)
    limit = min(worked(f, up), _comes_out(f, [h for h in _made_from(f, up, sides) if h.through], up) - low)
    hold = min(limit - OVER_JAW, 0.6 * (top - low), TOP_GRIP)
    s = _setup(0, up, _matrix(up, x, lo, hi), (abs(size @ x), abs(size @ np.cross(up, x)), top - low), holding,
               grip_mm=round(max(hold, 0.5), 2))
    s.keepout, _, s.touched = _jaws(s, _there(solid, s), placed(f, s))
    s.side = True
    return s


def _badly(s: Held) -> bool:
    return s.grip_mm < GOOD_GRIP or s.touched < 10 * min(s.grip_mm, GOOD_GRIP)


def _before(f: Features, machine: Machine, up, sides: list, lo, hi, holding: str) -> Held | None:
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
    s.keepout = _jaws(s, None, (np.array([0, 0]), np.array(s.stock_mm[:2])))[0]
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


def _block_words(s: Setup) -> None:
    (sx, sy, sz), k = s.stock_mm, _closes(s)
    out = sz - s.grip_mm
    s.clamping = [
        text("Measure your block: it has to be at least {x} × {y} × {z} mm. If it is more than 1 mm larger, write its size in the step "
             "«Material» and make the plan again: the tool comes in from outside, and would run into what it does not know about.",
             "Mide tu bloque: tiene que ser de {x} × {y} × {z} mm como poco. Si es más de 1 mm mayor, escribe su medida en el paso "
             "«Material» y vuelve a hacer el plan: la herramienta entra desde fuera, y chocaría con lo que no conoce.", x=sx, y=sy, z=sz),
        *_plate(s),
        text("Clean the jaws. Put the block on two equal parallels, with its {a} mm side along the jaws, so that {g} mm are held and {o} "
             "mm stick out.",
             "Limpia las mordazas. Apoya el bloque en dos paralelas iguales, con su lado de {a} mm a lo largo de las mordazas, de modo que "
             "se agarren {g} mm y sobresalgan {o} mm.", a=sx if k == 1 else sy, g=s.grip_mm, o=out),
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
             "Vuelve a ponerlo en las paralelas, de modo que se agarren {g} mm y sobresalgan {o} mm, cerrando las mordazas {como}. "
             "Aprieta, asiéntalo y tira de él con la mano: no tiene que ceder.", g=s.grip_mm, o=s.stock_mm[2] - s.grip_mm,
             how="front to back" if _closes(s) == 1 else "from left to right",
             como="de delante atrás" if _closes(s) == 1 else "de izquierda a derecha")]
    s.zero, s.reference = _by_marks(s), _faces()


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


def _turned_words(s: Setup, before: Setup) -> None:
    sx, sy, sz = s.stock_mm
    s.clamping = [
        text("Take it out, clean off the chips and break the sharp edges with a fine file: a burr under the part lifts it.",
             "Sácala, límpiala de viruta y mata los cantos vivos con una lima fina: una rebaba debajo de la pieza la levanta."),
        text("Turn it over away from you, like a page that is turned upwards: what was on top goes down, the left stays on the left and "
             "the side that looked at you is now at the back.",
             "Dale la vuelta hacia el fondo, como una hoja que se pasa hacia arriba: lo que estaba arriba queda abajo, la izquierda sigue "
             "a la izquierda y la cara que te miraba queda al fondo."),
        text("Hold it by the part that is already cut, not by the leftover: {g} mm high, closing the jaws {how}. Put parallels under it "
             "that do not touch any drill, and protect the finished faces with a strip of paper or soft jaws.",
             "Sujétala por la pieza ya cortada, no por el material que sobra: {g} mm de alto, cerrando las mordazas {como}. Pon debajo "
             "paralelas que no estorben a ninguna broca, y protege las caras acabadas con una tira de papel o mordazas blandas.",
             g=s.grip_mm, how="front to back" if _closes(s) == 1 else "from left to right",
             como="de delante atrás" if _closes(s) == 1 else "de izquierda a derecha"),
        text("Tighten just enough, tap it down and check that the parallels do not move.",
             "Aprieta lo justo, asiéntala y comprueba que las paralelas no se mueven.")]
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


def _side_words(s: Setup, before: Setup) -> None:
    s.clamping = [
        text("Take the part out and break its sharp edges with a fine file.", "Saca la pieza y mata sus cantos vivos con una lima fina."),
        _turn(s, before),
        text("Hold {g} mm of it in a vise, closing the jaws {how}, with soft jaws or paper: these faces are finished.",
             "Sujeta {g} mm en una mordaza, cerrándola {como}, con mordazas blandas o papel: estas caras ya están acabadas.",
             g=s.grip_mm, how="front to back" if _closes(s) == 1 else "from left to right",
             como="de delante atrás" if _closes(s) == 1 else "de izquierda a derecha"),
        text("Check with a square that the face on top is level: the holes come out as straight as it is.",
             "Comprueba con una escuadra que la cara de arriba está nivelada: los agujeros saldrán tan rectos como ella.")]
    s.zero = [
        text("X: touch the leftmost side of the part: X = -3.1 with a 6 mm tool.",
             "X: toca el lado de la pieza que queda más a la izquierda: X = -3.1 con una herramienta de 6 mm."),
        text("Y: touch the side that is nearest to you: Y = -3.1.", "Y: toca el lado que queda más cerca de ti: Y = -3.1.")]
    s.reference = text("Finished faces of the part: the left, the front and the top ones as it is held now.",
                       "Caras acabadas de la pieza: la izquierda, la de delante y la de arriba, tal como está sujeta ahora.")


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
            text("Measure the sheet: at least {x} × {y} mm, and {z} mm thick.",
                 "Mide la plancha: {x} × {y} mm como poco, y {z} mm de grueso.",
                 x=sx, y=sy, z=sz),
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


def notices(features: Features, setups: list, shape=None) -> list:
    """Of the whole plan: what no setup sees, with where (part frame), and what is held badly."""
    out = []
    if shape is not None:
        much, where = _unseen(features, shape, [s.up for s in setups])
        if much > 2:
            out.append(notice("cannot_reach", "warning",
                              "{a} mm² of the part cannot be touched by a straight tool from any of these setups: that will not come out "
                              "as designed.",
                              "Hay {a} mm² de la pieza que una herramienta recta no toca desde ninguno de estos montajes: eso no saldrá "
                              "como en el diseño.",
                              at=tuple(round(float(x), 2) for x in where) if where is not None else None, a=round(much)))
    solid = _solid(shape) if shape is not None else None
    for s in setups:
        if s.holding in SHEET:
            continue
        if s.grip_mm < GOOD_GRIP:
            out.append(notice("low_grip", "warning",
                              "In setup {n} there are only {g} mm to hold it by: it may come loose. Better on a sheet with tabs, or glued "
                              "to a plate.",
                              "En el montaje {n} solo hay {g} mm por donde sujetarla: se puede soltar. Mejor en plancha con puentes, o "
                              "pegada a una placa.",
                              n=s.n, g=s.grip_mm))
        elif s.grip_mm < 5 and s.n > 1:
            high = s.stock_mm[2] - s.grip_mm
            out.append(notice("low_grip", "warning" if high > 4 * s.grip_mm else "info",
                              "In setup {n} it is held by {g} mm only, with {h} mm above the jaws: tighten well and stop at the first "
                              "chatter.",
                              "En el montaje {n} se sujeta solo por {g} mm, con {h} mm por encima de las mordazas: aprieta bien y para a "
                              "la primera vibración.", n=s.n, g=s.grip_mm, h=high))
        if solid is not None and s.n > 1 and not s.raw:
            _, _, touch = _jaws(s, _there(solid, s), placed(features, s))
            if touch < 10 * min(s.grip_mm, GOOD_GRIP):
                out.append(notice("round_outline", "warning",
                                  "In setup {n} the jaws hardly touch flat sides of the part ({a} mm²): bore soft jaws to its shape, or "
                                  "use a V-block.",
                                  "En el montaje {n} las mordazas casi no tocan caras planas de la pieza ({a} mm²): haz mordazas blandas "
                                  "con su forma, o usa un prisma en V.", n=s.n, a=round(touch, 1)))
    if setups[0].holding in SHEET and len([s for s in setups if s.holding in SHEET]) == 2:
        _, other = setups[0], setups[0].up
        low, top = _span(features, other)
        v = view(features, other)
        if worked(features, other) >= top - low - 0.01 and not v.chamfers and v.freeform_mm2 <= 1:
            out.append(notice("one_setup_would_do", "info",
                              "With a sheet of exactly {h} mm and no allowance on its faces, this part is made in one setup less.",
                              "Con una plancha de {h} mm justos y sin sobrante en sus caras, esta pieza se hace en un montaje menos.",
                              h=top - low))
    return out
