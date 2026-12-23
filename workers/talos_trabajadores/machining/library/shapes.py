"""The shape of each library part. The part lies on z = 0 with its largest face up, centred on the axis that matters. Internal vertical
corners have CORNER, so that a 3 mm end mill goes round them."""

from __future__ import annotations

import math

from ...comun import solido as S
from .gear import fillet, root_radius, space

cq = S.cq

CORNER = 2.0
# Clearance (ISO 273, medium) and tap drill (nominal − coarse pitch) of each screw
CLEAR = {"M2": 2.4, "M3": 3.4, "M4": 4.5}
TAP = {"M2.5": 2.05, "M3": 2.5, "M4": 3.3}
# Bearings: outer diameter, width and hole behind, between the inner ring's shoulder and the largest the maker allows
B608, B6800 = (22.0, 7.0, 17.0), (19.0, 5.0, 15.0)


class Part:
    """A solid and what is cut from it, all at once at the end (one by one takes half as long again), with its threads and fits."""

    def __init__(self, solid):
        self.solid, self.tools, self.declared = solid, [], {}

    def cut(self, tool):
        self.tools += tool.vals()

    def made(self):
        return self.solid.val().cut(*self.tools).clean()

    def bore(self, at, d, depth, up=(0, 0, 1), **what):
        """A cylinder that goes in at `at`, against `up`."""
        start = cq.Vector(*at) + cq.Vector(*up)
        self.cut(cq.Workplane(cq.Solid.makeCylinder(d / 2, depth + 1, start, cq.Vector(*up) * -1)))
        if what:
            self.declared[tuple(float(v) for v in at)] = what

    def bearing(self, at, sizes, through, up=(0, 0, 1)):
        d, width, behind = sizes
        self.bore(at, d, width, up, fit="H7")
        self.bore(at, behind, through + 1, up)

    def thread(self, at, name, depth, up=(0, 0, 1)):
        self.bore(at, TAP[name], depth, up, thread=name)

    def window(self, x, y, length, width, r, z0, z1):
        self.cut(block(length, width, z1 - z0, r).translate((x, y, z0)))


def block(length, width, height, r=0.0):
    w = cq.Workplane("XY").box(length, width, height, centered=(True, True, False))
    return w.edges("|Z").fillet(r) if r else w


def corners(x, y) -> list:
    return [(sx * x, sy * y) for sx in (1, -1) for sy in (1, -1)]


def around(r, n, start=45.0) -> list:
    return [(r * math.cos(math.radians(start + 360 * i / n)), r * math.sin(math.radians(start + 360 * i / n))) for i in range(n)]


def taper(x1, r1, x2, r2, height):
    """Two circles on the X axis and the straight lines that wrap them."""
    a = math.acos((r1 - r2) / (x2 - x1))
    p1, p2 = (x1 + r1 * math.cos(a), r1 * math.sin(a)), (x2 + r2 * math.cos(a), r2 * math.sin(a))
    return (cq.Workplane("XY").moveTo(p1[0], -p1[1]).lineTo(p2[0], -p2[1]).threePointArc((x2 + r2, 0), p2).lineTo(*p1)
            .threePointArc((x1 - r1, 0), (p1[0], -p1[1])).close().extrude(height))


def hip_plate(length, width, thickness):
    p = Part(block(length, width, thickness, 8))
    p.bearing((0, 0, thickness), B608, thickness)
    for x, y in around(18, 4):
        p.thread((x, y, thickness), "M3", thickness + 1)
    for x, y in corners(length / 2 - 8, width / 2 - 8):
        p.bore((x, y, thickness), CLEAR["M4"], thickness + 1)
        p.bore((x, y, thickness), 8, 4.5)
    x0, x1 = 24, length / 2 - 6
    for s in (1, -1):
        p.window(s * (x0 + x1) / 2, 0, x1 - x0, width - 28, 3, -1, thickness + 1)
    return p


def femur(length, thickness):
    p = Part(taper(0, 14, length, 15, thickness))
    p.bore((0, 0, thickness), 6.4, thickness + 1)
    for x, y in around(6, 4, 0):
        p.bore((x, y, thickness), CLEAR["M2"], thickness + 1)
    p.bearing((length, 0, thickness), B6800, thickness)
    p.window(length / 2, 0, length - 40, 12, 5, -1, thickness + 1)
    return p


def tibia(length, thickness, ankle_pin):
    p = Part(taper(0, 16, length, 11, thickness))
    p.bore((0, 0, thickness), 8.4, thickness + 1)
    for x, y in around(10, 4):
        p.thread((x, y, thickness), "M3", thickness + 1)
    p.bore((length, 0, thickness), ankle_pin, thickness + 1, fit="H7")

    def inside(x):
        return 16 - 5 * x / length - 4
    x1, x2 = 18 + inside(26), length - 12 - inside(length - 18)
    p.cut(taper(x1, inside(26), x2, inside(length - 18), thickness).translate((0, 0, 3)))
    return p


def ankle_bracket(width, axis, foot, thickness):
    """Lying on its outer face, where the bearing goes in, so that no inner wall is deeper than `foot`: the short end mill reaches it all.
    The foot is at y = −axis; its two screws are as far apart as two of the threads of `foot_sole`."""
    plate = block(width, axis + 18, thickness).edges("|Z and >Y").fillet(8).translate((0, (18 - axis) / 2, 0))
    base = cq.Workplane("XY").box(width, 6, thickness + foot, centered=(True, False, False)).translate((0, -axis, 0))
    p = Part(plate.union(base))
    p.bearing((0, 0, 0), B6800, thickness, up=(0, 0, -1))
    for x, y in around(13, 4):
        p.thread((x, y, 0), "M3", thickness + 1, up=(0, 0, -1))
    for s in (1, -1):
        p.bore((s * 12, -axis, thickness + foot - 5.5), CLEAR["M4"], 7, up=(0, -1, 0))
    return p


def foot_sole(length, width, thickness):
    p = Part(block(length, width, thickness, 12))
    for x, y in corners(12, 14):
        p.thread((x, y, thickness), "M4", thickness + 1)
    x0, x1 = 18, length / 2 - 16
    for s in (1, -1):
        p.window(s * (x0 + x1) / 2, 0, x1 - x0, width - 12, 3, 2.5, thickness + 1)
    for x, y in corners(length / 2 - 9, width / 2 - 9):
        p.bore((x, y, 0), 6, 2, up=(0, 0, -1))
    return p


def servo_bracket(width, flange, thickness):
    """The servo's own frame (datasheets/xl330-m288-t.json): axis at the origin, its body from y = −24.5 to 9.5 above the plate."""
    plate = cq.Workplane("XY").box(width, 42, thickness, centered=(True, False, False)).translate((0, -30, 0)).edges("|Z and >Y").fillet(3)
    p = Part(plate.union(cq.Workplane("XY").box(width, 5, flange, centered=(True, False, False)).translate((0, -30, 0))))
    p.bore((0, 0, thickness), 17, thickness + 1)
    for x, y in ((8, 7.5), (-8, 7.5), (-8, -22.5), (8, -22.5)):
        p.bore((x, y, thickness), CLEAR["M2"], thickness + 1)
    for s in (1, -1):
        p.thread((s * (width / 2 - 6), -30, flange - 6), "M3", 6, up=(0, -1, 0))
    return p


def servo_bracket_std(body_length, body_width, holes, thickness):
    p = Part(block(holes + 26, 38, thickness, 5))
    a, b = body_length / 2 + 0.3, body_width / 2 + 0.3
    p.window(0, 0, 2 * a, 2 * b, 0, -1, thickness + 1)
    r = 1.75                                                                 # the body has square corners: the mill goes past them
    for x, y in corners(a - r / math.sqrt(2), b - r / math.sqrt(2)):
        p.bore((x, y, thickness), 2 * r, thickness + 1)
    for x, y in corners(holes / 2, 5):
        p.thread((x, y, thickness), "M3", thickness + 1)
    for x, y in corners(holes / 2 + 6, 13):
        p.bore((x, y, thickness), CLEAR["M3"], thickness + 1)
    return p


def motor_mount(bolt_circle, shaft_hole, thickness):
    side = bolt_circle + 26
    p = Part(block(side, side, thickness, 6))
    p.bore((0, 0, thickness), shaft_hole, thickness + 1)
    for x, y in around(bolt_circle / 2, 4, 0):
        p.bore((x, y, thickness), CLEAR["M3"], thickness + 1)
        p.bore((x, y, thickness), 6.5, 3.4)
    for x, y in corners(side / 2 - 6, side / 2 - 6):
        p.thread((x, y, thickness), "M4", thickness + 1)
    return p


def bearing_608(length, width, thickness):
    p = Part(block(length, width, thickness, 5))
    p.bearing((0, 0, thickness), B608, thickness)
    for x, y in corners(length / 2 - 5.5, width / 2 - 5.5):
        p.bore((x, y, thickness), CLEAR["M4"], thickness + 1)
    return p


def bearing_6800(length, centre, thickness):
    """Lying down: the bearing's axis is Z and the feet rest on y = −centre."""
    c = centre
    outline = (cq.Workplane("XY").moveTo(-length / 2, -c).lineTo(length / 2, -c).lineTo(length / 2, 7 - c).lineTo(15, 7 - c).lineTo(15, 0)
               .threePointArc((0, 15), (-15, 0)).lineTo(-15, 7 - c).lineTo(-length / 2, 7 - c).close().extrude(thickness))
    p = Part(outline.edges(cq.selectors.BoxSelector((-15.1, 6.9 - c, -1), (15.1, 7.1 - c, thickness + 1))).edges("|Z").fillet(3))
    p.bearing((0, 0, thickness), B6800, thickness)
    for s in (1, -1):
        p.bore((s * (length / 2 - 5.5), 7 - c, thickness / 2), CLEAR["M4"], 8, up=(0, 1, 0))
    return p


def chassis_plate(length, width, thickness):
    p = Part(block(length, width, thickness, 6))
    for x, y in corners(29, 24.5):
        p.thread((x, y, thickness), "M2.5", thickness + 1)
    for x, y in corners(length / 2 - 6, width / 2 - 6):
        p.bore((x, y, thickness), CLEAR["M3"], thickness + 1)
    p.window(0, 0, 44, 34, 4, -1, thickness + 1)
    for s in (1, -1):
        p.window(s * (length / 2 - 10), 0, 6, width - 40, 2.9, -1, thickness + 1)
    return p


def spur_gear(module, teeth, width, bore):
    r, _ = root_radius(module, teeth)
    p = Part(cq.Workplane("XY").newObject([_gear_outline(module, int(teeth), r)]).toPending().extrude(width))
    p.bore((0, 0, width), bore, width + 1, fit="H7")
    return p


def pulley(drum, belt, bore):
    p = Part(cq.Workplane("XY").circle(drum / 2 + 3).extrude(2).union(cq.Workplane("XY").circle(drum / 2).extrude(2 + belt)))
    top = 2 + belt
    p.bore((0, 0, top), bore, top + 1, fit="H7")
    for x, y in around((bore + drum) / 4, 3, 90):
        p.thread((x, y, top), "M3", top + 1)
    return p


def cover(length, width, thickness):
    """Inside up: the screws come from below."""
    p = Part(block(length, width, thickness, 6))
    p.window(0, 0, length - 24, width - 24, 4, 2, thickness + 1)
    for x, y in corners(length / 2 - 6, width / 2 - 6):
        p.bore((x, y, thickness), CLEAR["M3"], thickness + 1)
        p.cut(cq.Workplane(cq.Solid.makeCone(3.3, 1.7, 1.6, cq.Vector(x, y, 0), cq.Vector(0, 0, 1))))
    return p


def _gear_outline(module, teeth, r):
    """The flanks, in two arcs each: they stray from the involute less than 0.01 mm (test_library.py measures it)."""
    rb, rf, half = space(module, teeth)
    tip = module * teeth / 2 + module
    start, (cx, cy) = fillet(module, teeth, r)

    def involute(t):
        a = half + t
        return rb * (math.cos(a) + t * math.sin(a)), rb * (math.sin(a) - t * math.cos(a))
    end = math.sqrt((tip / rb) ** 2 - 1)
    first = 0.0 if start is None else start
    flank = [involute(first + (end - first) * k / 4) for k in range(5)]
    if start is None:                                                        # foot of the radius on the straight part
        d = math.sqrt((rf + r) ** 2 - r * r)
        foot = (d * math.cos(half), d * math.sin(half))
    else:
        foot = flank[0]
    a = math.atan2(cy, cx)
    bottom = (rf * math.cos(a), rf * math.sin(a))
    to_foot, to_bottom = (math.atan2(p[1] - cy, p[0] - cx) % (2 * math.pi) for p in (foot, bottom))
    m = (to_foot + to_bottom) / 2
    side = [("arc", (cx + r * math.cos(m), cy + r * math.sin(m)), foot)]
    if start is None and math.dist(foot, flank[0]) > 1e-6:
        side.append(("line", flank[0]))
    side += [("arc", flank[1], flank[2]), ("arc", flank[3], flank[4])]
    step = 2 * math.pi / teeth
    tip_angle = math.atan2(flank[4][1], flank[4][0])

    def turn(p, k):
        c, s = math.cos(k * step), math.sin(k * step)
        return cq.Vector(p[0] * c - p[1] * s, p[0] * s + p[1] * c)

    edges = []
    for k in range(teeth):
        last = turn(bottom, k)
        lower = [bottom] + [x[-1] for x in side]
        for i, piece in enumerate(side):                                     # the lower flank of this space, mirrored
            a_, b_ = ((lower[i + 1][0], -lower[i + 1][1]), (lower[i][0], -lower[i][1]))
            if piece[0] == "line":
                edges.append(cq.Edge.makeLine(turn(a_, k), turn(b_, k)))
            else:
                edges.append(cq.Edge.makeThreePointArc(turn(a_, k), turn((piece[1][0], -piece[1][1]), k), turn(b_, k)))
        edges.append(cq.Edge.makeThreePointArc(turn((bottom[0], -bottom[1]), k), turn((rf, 0), k), last))
        for piece in side:
            to = turn(piece[-1], k)
            edges.append(cq.Edge.makeLine(last, to) if piece[0] == "line" else cq.Edge.makeThreePointArc(last, turn(piece[1], k), to))
            last = to
        middle = (tip * math.cos(step / 2), tip * math.sin(step / 2))
        edges.append(cq.Edge.makeThreePointArc(last, turn(middle, k), turn((tip * math.cos(tip_angle), -tip * math.sin(tip_angle)), k + 1)))
    return cq.Wire.assembleEdges(edges)


MAKERS = {f.__name__: f for f in (hip_plate, femur, tibia, ankle_bracket, foot_sole, servo_bracket, servo_bracket_std, motor_mount,
                                  bearing_608, bearing_6800, chassis_plate, spur_gear, pulley, cover)}
