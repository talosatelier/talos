"""The shells of the biped, in CadQuery: ours, made up for the example. Only the left leg is modelled; the right one is its mirror.

Each link has a housing around the motor and the driver of its lower joint, open towards the joint above, where the cables come in, and a
disc on the inner side that the shaft of the motor above holds. The heights of the torso and the hip are over the hip pitch axis."""

from __future__ import annotations

import math
from pathlib import Path

import cadquery as cq

from .foc_biped import ANKLE, CROUCH, HIP, LINK, PITCH_X, SIDE, at

WALL = 2.5
INSIDE, OUTSIDE = 62.0, 124.0                                       # of the housings of a leg, from the middle of the robot
DISC = (52.0, 60.0)                                                 # of the discs on the shafts
ROUND = 50.0                                                        # of the housings, around their joint
UP = (PITCH_X, HIP)
KNEE = (PITCH_X + LINK * math.sin(CROUCH), HIP - LINK * math.cos(CROUCH))
DOWN = (PITCH_X, ANKLE)


def side(y: float) -> cq.Workplane:
    """The plane of a leg at this distance from the middle: X forward and Z up, and it grows outwards."""
    return cq.Workplane(cq.Plane((0, y, 0), (-1, 0, 0), (0, 1, 0)))


def disc(centre, r, y0, y1) -> cq.Workplane:
    """A cylinder across, from y0 to y1."""
    return side(y0).center(-centre[0], centre[1]).circle(r).extrude(y1 - y0)


def capsule(a, ra, b, rb, y0, y1) -> cq.Workplane:
    """What two circles and their tangents enclose."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    far, way = math.hypot(dx, dz), math.atan2(dz, dx)
    lean = math.acos((ra - rb) / far)
    pts = [(c[0] + r * math.cos(way + s * lean), c[1] + r * math.sin(way + s * lean)) for c, r, s in ((a, ra, -1), (b, rb, -1), (b, rb, 1), (a, ra, 1))]
    flat = side(y0).polyline([(-x, z) for x, z in pts]).close().extrude(y1 - y0)
    return flat.union(disc(a, ra, y0, y1)).union(disc(b, rb, y0, y1)).clean()


def towards(a, b, far):
    """The point at this distance from `a` on the way to `b`."""
    long = math.dist(a, b)
    return a[0] + (b[0] - a[0]) * far / long, a[1] + (b[1] - a[1]) * far / long


def way_out(joint, *others) -> cq.Workplane:
    """What is taken off the rim of a housing for the cables that leave it towards these points."""
    each = [capsule(towards(joint, p, 34), 27, towards(joint, p, 60), 27, 97, OUTSIDE - WALL - 1) for p in others]
    return each[0].union(each[1])


def link(upper, lower, after) -> cq.Workplane:
    """A thigh or a shin. `after`: where the next joint is, or None: the cables go on towards it. The shin goes up around the housing of the
    knee, and is wider there: its cables come out of the thigh leaning forward, and turn towards it inside."""
    neck, wide = (towards(lower, upper, 112), 44) if after else (towards(lower, upper, 130), 58)
    shell = capsule(lower, ROUND, neck, wide, INSIDE, OUTSIDE).faces(">Y").edges().fillet(9)
    shell = shell.cut(capsule(lower, ROUND - WALL, neck, wide - WALL, INSIDE + 3, OUTSIDE - WALL).faces(">Y").edges().fillet(6.5))
    shell = shell.cut(disc(lower, 14, INSIDE - 1, INSIDE + 4))      # the shaft of its motor comes out here
    for a in range(4):                                              # its screws
        t = math.radians(45 + 90 * a)
        shell = shell.cut(disc((lower[0] + 21 * math.cos(t), lower[1] + 21 * math.sin(t)), 1.7, INSIDE - 1, INSIDE + 4))
    if not after:                                                   # and clear of the thigh, which comes in there
        shell = shell.cut(capsule(upper, ROUND + 2, towards(upper, UP, 112), 46, INSIDE - 1.5, OUTSIDE + 1))
    if after:
        shell = shell.cut(way_out(lower, after, (2 * lower[0] - upper[0], 2 * lower[1] - upper[1])))
    # On the inner side: from the shaft of the joint above to the wall of the housing, clear of the disc of the link below
    arm = capsule(upper, 31, towards(lower, upper, 78), 30, *DISC).union(capsule(towards(lower, upper, 104), 24, towards(lower, upper, 72), 26, DISC[0], INSIDE + 3))
    arm = arm.cut(disc(lower, 40, 0, INSIDE)).faces("<Y").edges().fillet(2.4)
    arm = arm.cut(capsule(towards(upper, lower, 52), 11, towards(lower, upper, 74), 11, DISC[0] - 1, DISC[1] - 3))    # it weighs less
    arm = arm.cut(disc(upper, 4, 0, DISC[1] + 1))
    for a in range(6):
        t = math.radians(60 * a)
        arm = arm.cut(disc((upper[0] + 13 * math.cos(t), upper[1] + 13 * math.sin(t)), 1.7, 0, DISC[1] + 1))
    return shell.union(arm).cut(disc(upper, ROUND + 2, INSIDE - 1.5, OUTSIDE + 1)).cut(disc(upper, ROUND + (14 if after else 2), 97, OUTSIDE - WALL - 1))


def box(x0, x1, y0, y1, z0, z1) -> cq.Workplane:
    """With its heights over the hip."""
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0 + HIP))


def upright(x, y, r, z0, z1) -> cq.Workplane:
    return cq.Workplane("XY").center(x, y).circle(r).extrude(z1 - z0).translate((0, 0, z0 + HIP))


def screws(x, y, r, d, many, z0, z1) -> cq.Workplane:
    return cq.Workplane("XY").center(x, y).polarArray(r, 0, 360, many).circle(d / 2).extrude(z1 - z0).translate((0, 0, z0 + HIP))


def hip_roll() -> cq.Workplane:
    """Between the shaft of the roll motor and the pitch motor: a cup round this one, flat on top and behind, where it would hit the others."""
    def cup(less, y0, y1):
        d = disc(UP, ROUND - less, y0, y1)
        return d.intersect(box(-15 + less, 100, 0, 200, -100, 34 - less))
    shell = cup(0, INSIDE, OUTSIDE).edges("|Y").fillet(5).faces(">Y").edges().fillet(7)
    shell = shell.cut(cup(WALL, INSIDE + 3, OUTSIDE - WALL).edges("|Y").fillet(3))
    shell = shell.cut(disc(UP, 14, INSIDE - 1, INSIDE + 4))
    shell = shell.cut(way_out(UP, KNEE, (UP[0], 0)))
    shell = shell.cut(box(-20, 55, 97, OUTSIDE - WALL - 1, 20, 40)).cut(box(-20, 0, 108, OUTSIDE - WALL - 1, 6, 40))    # for the cables from the hip
    flange = cq.Workplane("YZ").center(SIDE, HIP).circle(18.5).extrude(3.5).translate((-17, 0, 0))
    return shell.union(flange).cut(cq.Workplane("YZ").center(SIDE, HIP).polarArray(14, 0, 360, 6).circle(1.7).extrude(10).translate((-22, 0, 0)))


def hip_yaw() -> cq.Workplane:
    """From the shaft of the yaw motor down to the housing of the roll motor, behind."""
    def tube(less, x0, x1):
        r = 37 - less
        low = cq.Workplane("YZ").center(SIDE, HIP - 26).rect(2 * (24 - less), 2 * (24 - less)).extrude(x1 - x0).edges("|X").fillet(12 - less).translate((x0, 0, 0))
        return cq.Workplane("YZ").center(SIDE, HIP).circle(r).extrude(x1 - x0).translate((x0, 0, 0)).union(low)
    shell = tube(0, -79.5, -18.5).faces("<X").edges().fillet(8)
    # And the CAN bus goes on to the pitch motor, on the outer side, under a cover that ends where the next housing starts
    shell = shell.union(box(-78, -18.5, SIDE + 15, OUTSIDE, -6.5, 29.5).edges("|X and >Y").fillet(9).faces("<X").edges(">Y").fillet(6))
    shell = shell.cut(box(-75.5, -21.5, SIDE - 21, OUTSIDE - WALL, -4, 27).edges("|X and >Y").fillet(6.5))
    shell = shell.cut(box(-31, -17, 112, OUTSIDE - WALL, -4, 27).edges("|X and >Y").fillet(6.5))
    plate = upright(0, SIDE, 28, 35.5, 40).union(box(-40, 0, SIDE - 22, SIDE + 22, 35.5, 40)).edges("|Z").fillet(6).faces(">Z").edges().fillet(1.5)
    shell = shell.union(plate).union(box(-38, -18.5, SIDE - 20, SIDE + 20, 28, 38))             # what joins the plate to the housing
    # Its inside goes last: whatever was put over it does not stay in the place of the motor
    shell = shell.cut(tube(WALL, -79.5 + WALL, -21.5).faces("<X").edges().fillet(5.5))
    shell = shell.cut(cq.Workplane("YZ").center(SIDE, HIP).circle(14).extrude(10).translate((-24, 0, 0)))
    return shell.cut(screws(0, SIDE, 13, 3.4, 6, 30, 45)).cut(box(-74.5, -54.5, SIDE - 21, SIDE + 13, 20, 60))        # the cables come in from above


def foot() -> cq.Workplane:
    sole = cq.Workplane("XY").center(28, 86).sketch().rect(142, 66).vertices().fillet(26).finalize().extrude(13).faces(">Z").edges().fillet(5)
    sole = sole.faces("<Z").edges().fillet(2)
    sole = sole.cut(cq.Workplane("XY").center(28, 86).sketch().rect(118, 42).vertices().fillet(16).finalize().extrude(3))
    ankle = disc(DOWN, 31, *DISC).union(capsule((DOWN[0] - 12, 14), 14, (DOWN[0], ANKLE - 14), 20, *DISC)).union(capsule((DOWN[0] + 16, 14), 14, (DOWN[0], ANKLE - 14), 20, *DISC))
    ankle = ankle.intersect(cq.Workplane("XY").box(400, 400, 400, centered=(True, True, False)).translate((0, 0, 3))).faces("<Y").edges("not(<Z)").fillet(2.2)
    heel = cq.Workplane("XY").center(-20, 86).sketch().rect(30, 40).vertices().fillet(9).finalize().extrude(22).faces(">Z").edges().fillet(4)
    out = sole.union(ankle).union(heel)
    for x in (62, 74, 86):                                          # grooves of the toe
        out = out.cut(cq.Workplane("XY").box(2.4, 80, 2, centered=(True, True, False)).translate((x, 86, 11.6)))
    out = out.cut(disc(DOWN, 4, 0, DISC[1] + 1))
    for a in range(6):
        t = math.radians(60 * a)
        out = out.cut(disc((DOWN[0] + 13 * math.cos(t), DOWN[1] + 13 * math.sin(t)), 1.7, 0, DISC[1] + 1))
    return out


def mirrored(solid: cq.Workplane) -> cq.Workplane:
    return solid.union(solid.mirror("XZ"))


def pelvis() -> cq.Workplane:
    """It holds the two yaw motors, and the cables of the legs go through it: open below, behind and at its sides."""
    def shape(less):
        half = [(56, 0), (62, 34), (62, 94), (44, 128), (-38, 128), (-69, 98), (-69, 34), (-52, 0)]
        pts = half + [(x, -y) for x, y in reversed(half) if y]
        c = cq.Workplane("XY").polyline(pts).close().offset2D(-less or 1e-3).extrude(63.5 - less).edges("|Z").fillet(18)
        return (c.faces(">Z").edges().fillet(12) if not less else c.faces(">Z").edges().fillet(9)).translate((0, 0, HIP + 41.5))
    outer = shape(0)
    inner = shape(WALL).translate((0, 0, WALL)).intersect(box(-100, 100, -200, 200, 44, 105 - WALL))
    out = outer.cut(inner).cut(mirrored(upright(0, SIDE, 14, 40, 50)))
    out = out.cut(mirrored(screws(0, SIDE, 21, 3.4, 4, 40, 50)))
    out = out.cut(mirrored(box(-66, -40, SIDE - 21, SIDE + 13, 40, 50).edges("|Z").fillet(6)))                 # to the roll motors
    out = out.cut(mirrored(box(8, 54, 100, 128 - WALL, 40, 50).edges("|Z").fillet(6)))                         # to the thighs
    return out.cut(box(-34, 58, -37, 37, 95, 110).edges("|Z").fillet(10)).cut(mirrored(box(40, 58, 52, 82, 95, 110).edges("|Z").fillet(6)))


def torso() -> cq.Workplane:
    """The box of the electronics: the mushroom on top, the switch on its right side, and what gets hot, next to the slots of its back."""
    def shape(less):
        low = cq.Workplane("XY").rect(136 - 2 * less, 176 - 2 * less).extrude(157.5).edges("|Z").fillet(26 - less)
        top = cq.Workplane("XY").workplane(offset=157).placeSketch(
            cq.Sketch().rect(136 - 2 * less, 176 - 2 * less).vertices().fillet(26 - less),
            cq.Sketch().rect(88 - 2 * less, 128 - 2 * less).vertices().fillet(24 - less).moved(cq.Location(cq.Vector(0, 0, 38 - less)))).loft()
        return low.union(top).translate((5, 0, HIP + 106))
    out = shape(0).cut(shape(WALL).intersect(box(-200, 200, -200, 200, 106 + WALL, 400)))
    out = out.cut(upright(-5, 0, 11.3, 280, 320))                   # the mushroom
    out = out.cut(cq.Workplane("XZ").center(10, HIP + 233).circle(6.3).extrude(20).translate((0, -74, 0)))       # the lever of the switch
    out = out.cut(box(-34, 58, -37, 37, 100, 112).edges("|Z").fillet(10)).cut(mirrored(box(38, 60, 48, 76, 100, 112).edges("|Z").fillet(6)))
    for k in range(7):                                              # air
        out = out.cut(box(-70, -55, -34, 34, 150 + 11 * k, 155 + 11 * k).edges("|X").fillet(2.4))
        if k < 5:
            out = out.cut(mirrored(box(30, 62, 80, 92, 120 + 9 * k, 124 + 9 * k).edges("|Y").fillet(1.9)))
    face = cq.Workplane("YZ").sketch().rect(116, 74).vertices().fillet(16).finalize().extrude(1.2).translate((71.8, 0, HIP + 214))
    band = cq.Workplane("YZ").sketch().rect(92, 26).vertices().fillet(12.9).finalize().extrude(4).translate((71.9, 0, HIP + 226))
    return out.cut(face).cut(band.intersect(box(72.3, 80, -60, 60, 190, 260)))


NAMES = {"torso": ("Torso", "Torso"), "pelvis": ("Pelvis", "Pelvis"), "hip_yaw": ("hip, below the yaw", "cadera, bajo el giro"), "hip_roll": ("hip, below the roll", "cadera, bajo la apertura"),
         "thigh": ("thigh", "muslo"), "shin": ("shin", "espinilla"), "foot": ("foot", "pie")}


def save(folder: Path) -> list:
    out = []

    def keep(ident, en, es, solid):
        cq.exporters.export(solid, str(folder / f"{ident}.stl"), tolerance=0.12, angularTolerance=0.25)
        out.append({"id": ident, "name": {"en": en, "es": es}, "file": f"{ident}.stl"})
    keep("torso", *NAMES["torso"], torso())
    keep("pelvis", *NAMES["pelvis"], pelvis())
    for ident, make in (("hip_yaw", hip_yaw), ("hip_roll", hip_roll), ("thigh", lambda: link(UP, KNEE, DOWN)), ("shin", lambda: link(KNEE, DOWN, None)), ("foot", foot)):
        solid, (en, es) = make(), NAMES[ident]
        keep(f"{ident}_l", f"Left {en}", f"{es.capitalize()} (izquierda)", solid)
        keep(f"{ident}_r", f"Right {en}", f"{es.capitalize()} (derecha)", solid.mirror("XZ"))
    return out
