"""Volume, centre of mass, inertia and area of an OCCT shape. It is the only place where they are computed: `measure`, `fits`,
`simulate` and `export` all come here.

OCCT computes them (`BRepGProp`), and it is right, if every face is a plane, a cylinder, a cone, a sphere or a torus and every
edge a line, a circle or an ellipse. With any other face or edge it can be wrong, it does not say so, and asking it for a
precision does not fix it. Measured on 24-12-2026: a NURBS cylinder comes out with 0.86 % too much volume, and a torus cut by a
tilted plane, 0.24 %; with a precision of 1e-6, an extruded B-spline profile loses 2.9 % and OCCT says that its error is 1e-16
(D-387).

The faces that OCCT can get wrong are integrated here, and the others of the same shape are still OCCT's. The divergence
theorem takes the volume to the faces, and Green's theorem takes each face to its edges in the (u, v) plane:
∫∫ f du dv = ∮ (∫ f du) dv. Both integrals are cut where the surface or the edge changes from one polynomial to another (its
knots) and go with Gauss points of two orders; where the two do not agree, the piece is halved."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepGProp import BRepGProp, BRepGProp_Domain, BRepGProp_Face, BRepGProp_Vinert
from OCP.BRepTools import BRepTools
from OCP.Geom import Geom_BSplineSurface
from OCP.GeomAbs import (GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_CN, GeomAbs_Cone, GeomAbs_Cylinder,
                         GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus)
from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d
from OCP.GProp import GProp_GProps
from OCP.TColStd import TColStd_Array1OfReal
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

EXACT_SURFACES = {GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus}
EXACT_EDGES = {GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse}
ORDERS = 8, 12                          # Gauss points of the two integrals of each piece
TOLERANCE = 1e-10                       # how much they may differ, over the shape's diagonal to the power of each integral
HALVINGS = 8                            # at most; with the last one, what comes out is taken
BLOCK = 20_000                          # points computed at once: about 10 MB with a bicubic surface
GAUSS = {n: np.polynomial.legendre.leggauss(n) for n in ORDERS}
SIGN = {TopAbs_FORWARD: 1, TopAbs_REVERSED: -1}


@dataclass(frozen=True)
class MassProperties:
    volume: float                       # mm³
    center: np.ndarray                  # mm
    inertia: np.ndarray                 # 3 × 3, mm⁵: about the centre, with density 1 and the products with their sign
    area: float | None = None           # mm², if it was asked for


def mass_properties(shape, area: bool = False) -> MassProperties:
    if not all(_is_exact_in_occt(f) for f in _each(shape, TopAbs_FACE, TopoDS.Face_s)):
        return _by_faces(shape)
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    c, m = g.CentreOfMass(), g.MatrixOfInertia()
    s = GProp_GProps()
    if area:
        BRepGProp.SurfaceProperties_s(shape, s)
    return MassProperties(g.Mass(), np.array([c.X(), c.Y(), c.Z()]),
                          np.array([[m.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)]), s.Mass() if area else None)


def _each(shape, kind, cast):
    e = TopExp_Explorer(shape, kind)
    while e.More():
        yield cast(e.Current())
        e.Next()


def _is_exact_in_occt(face) -> bool:
    return (BRepAdaptor_Surface(face, False).GetType() in EXACT_SURFACES
            and all(BRepAdaptor_Curve(e).GetType() in EXACT_EDGES for e in _each(face, TopAbs_EDGE, TopoDS.Edge_s)
                    if not BRep_Tool.Degenerated_s(e)))


# ------------------------------------------------------------------------------------------------------------------
# The integral over the faces
# ------------------------------------------------------------------------------------------------------------------
def _by_faces(shape) -> MassProperties:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    corners = np.array(box.Get()).reshape(2, 3)
    middle, size = corners.mean(axis=0), float(np.linalg.norm(corners[1] - corners[0]))
    allowed = TOLERANCE * np.array([size ** 2] + [size ** 3] + [size ** 4] * 3 + [size ** 5] * 6)
    total = np.zeros(len(allowed))
    for face in _each(shape, TopAbs_FACE, TopoDS.Face_s):
        if (sign := SIGN.get(face.Orientation())) is not None:
            if _is_exact_in_occt(face):
                total += _face_of_occt(face, middle)
            else:
                of_face = _face(TopoDS.Face_s(face.Oriented(TopAbs_FORWARD)), middle, allowed)
                total += np.r_[abs(of_face[0]), sign * of_face[1:]]
    area, volume, first, (xx, yy, zz, xy, xz, yz) = total[0], total[1], total[2:5], total[5:]
    center = first / volume if volume else np.zeros(3)
    second = np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]]) - volume * np.outer(center, center)
    return MassProperties(float(volume), center + middle, np.trace(second) * np.eye(3) - second, float(area))


def _face_of_occt(face, middle) -> np.ndarray:
    """The same as `_face`, computed by OCCT (which already looks at the orientation of the face)."""
    point, surface, g = gp_Pnt(*middle.tolist()), BRepGProp_Face(face), GProp_GProps()
    v = BRepGProp_Vinert(surface, BRepGProp_Domain(face), point, point)
    BRepGProp.SurfaceProperties_s(face, g)
    volume, c, m = v.Mass(), v.CentreOfMass(), v.MatrixOfInertia()
    c = _xyz(c) - middle
    about = np.array([[m.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])
    second = np.trace(about) / 2 * np.eye(3) - about + volume * np.outer(c, c)
    return np.r_[g.Mass(), volume, volume * c, second[[0, 1, 2, 0, 0, 1], [0, 1, 2, 1, 2, 2]]]


def _face(face, middle, allowed) -> np.ndarray:
    """Area, and what the face adds to the integrals of 1, x, y, z, x², y², z², xy, xz and yz over the body, from `middle`."""
    surface = BRepAdaptor_Surface(face)
    evaluate = _evaluator(surface)
    edges = [(SIGN[e.Orientation()], BRepAdaptor_Curve2d(e, face)) for e in _each(face, TopAbs_EDGE, TopoDS.Edge_s)
             if e.Orientation() in SIGN]
    if not edges:                                                    # a whole closed surface can come without edges
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        whole = BRepBuilderAPI_MakeFace(BRep_Tool.Surface_s(face), u0, u1, v0, v1, 1e-7).Face()
        return _face(whole, middle, allowed)
    around = np.array([_at(c, t) for _, c in edges for t in np.linspace(c.FirstParameter(), c.LastParameter(), 33)])
    low, high = around.min(axis=0), around.max(axis=0)
    margin = high - low                                               # an edge can go a little beyond those points
    knots = [_knots(surface, axis, low[axis] - margin[axis], high[axis] + margin[axis]) for axis in (0, 1)]
    total = np.zeros(len(allowed))
    for sign, curve in edges:
        cuts = _cuts(curve, knots)
        pieces, halved = list(zip(cuts, cuts[1:])), 0
        while pieces:
            rough, fine = (_pieces(evaluate, curve, pieces, low[0], knots[0], middle, n, halved) for n in ORDERS)
            good = np.all(np.abs(fine - rough) <= allowed, axis=1) | (halved == HALVINGS)
            total += sign * fine[good].sum(axis=0)
            pieces = [half for (a, b), ok in zip(pieces, good) if not ok for half in ((a, (a + b) / 2), ((a + b) / 2, b))]
            halved += 1
    return total


def _pieces(evaluate, curve, pieces, u0, u_knots, middle, order, halved) -> np.ndarray:
    """Of each piece (a, b) of the edge, ∫ (∫ f du, from u0 to the edge) dv, for the eleven f."""
    nodes, weights = GAUSS[order]
    p, d = gp_Pnt2d(), gp_Vec2d()
    parts = np.arange(2 ** halved) / 2 ** halved
    us, vs, ws, sizes = [], [], [], np.zeros(len(pieces), dtype=int)
    for i, (a, b) in enumerate(pieces):
        for x, w in zip(nodes, weights):
            curve.D1((a + b) / 2 + x * (b - a) / 2, p, d)
            u, dv = p.X(), w * (b - a) / 2 * d.Y()
            if dv == 0 or u == u0:
                continue
            low, high = min(u0, u), max(u0, u)
            cuts = np.array([low, *u_knots[(u_knots > low) & (u_knots < high)], high])
            wide = (cuts[1:] - cuts[:-1])[:, None] / len(parts)
            starts = (cuts[:-1, None] + wide * len(parts) * parts).reshape(-1, 1)
            wide = np.repeat(wide, len(parts), axis=0)
            us.append((starts + wide * (1 + nodes) / 2).ravel())
            vs.append(np.full(len(us[-1]), p.Y()))
            ws.append((wide / 2 * weights).ravel() * (dv if u > u0 else -dv))
            sizes[i] += len(us[-1])
    out = np.zeros((len(pieces), 11))
    if not us:
        return out
    u, v, w, piece = np.concatenate(us), np.concatenate(vs), np.concatenate(ws), np.repeat(np.arange(len(pieces)), sizes)
    for i in range(0, len(u), BLOCK):
        block = slice(i, i + BLOCK)
        values = _integrands(*evaluate(u[block], v[block]), middle) * w[block]
        for k, row in enumerate(values):
            out[:, k] += np.bincount(piece[block], row, len(pieces))
    return out


def _integrands(points, du, dv, middle) -> np.ndarray:
    x, y, z = (points - middle).T
    (ax, ay, az), (bx, by, bz) = du.T, dv.T
    nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    out = x * nx + y * ny + z * nz
    return np.array([np.sqrt(nx * nx + ny * ny + nz * nz), out / 3, x * out / 4, y * out / 4, z * out / 4, x * x * out / 5,
                     y * y * out / 5, z * z * out / 5, x * y * out / 5, x * z * out / 5, y * z * out / 5])


# ------------------------------------------------------------------------------------------------------------------
# Where the pieces are cut
# ------------------------------------------------------------------------------------------------------------------
def _at(curve, t) -> tuple:
    p = gp_Pnt2d()
    curve.D0(t, p)
    return p.X(), p.Y()


def _intervals(count, fill) -> list:
    out = TColStd_Array1OfReal(1, count(GeomAbs_CN) + 1)
    fill(out, GeomAbs_CN)
    return list(out)


def _knots(surface, axis: int, low: float, high: float) -> np.ndarray:
    """The knots of the surface in u (0) or v (1), between low and high: those of a periodic one repeat."""
    if axis == 0:
        knots, period = _intervals(surface.NbUIntervals, surface.UIntervals), surface.IsUPeriodic() and surface.UPeriod()
    else:
        knots, period = _intervals(surface.NbVIntervals, surface.VIntervals), surface.IsVPeriodic() and surface.VPeriod()
    if period:
        turns = range(int(np.floor((low - knots[-1]) / period)), int(np.ceil((high - knots[0]) / period)) + 1)
        knots = [k + n * period for n in turns for k in knots]
    return np.unique([k for k in knots if low < k < high])


def _cuts(curve, knots) -> list:
    """The parameters of the edge where it, or the surface under it, goes from one polynomial to the next."""
    own = _intervals(curve.NbIntervals, curve.Intervals)
    ts = np.unique(np.concatenate([np.linspace(a, b, 17) for a, b in zip(own, own[1:])]))
    along = np.array([_at(curve, t) for t in ts])
    cuts = set(own)
    for axis in (0, 1):
        x = along[:, axis]
        for k in knots[axis][(knots[axis] >= x.min()) & (knots[axis] <= x.max())]:
            if np.ptp(x) == 0:
                continue                                              # the edge runs along the knot
            cuts.update(ts[x == k])
            for i in np.nonzero((x[:-1] - k) * (x[1:] - k) < 0)[0]:
                a, b, side = ts[i], ts[i + 1], x[i] > k
                for _ in range(50):
                    m = (a + b) / 2
                    a, b = (m, b) if (_at(curve, m)[axis] > k) == side else (a, m)
                cuts.add((a + b) / 2)
    out = [own[0]]
    for t in sorted(cuts):
        if t - out[-1] > 1e-12 * (own[-1] - own[0]):
            out.append(t)
    return out


# ------------------------------------------------------------------------------------------------------------------
# Many points of a surface at once: (points, ∂/∂u, ∂/∂v)
# ------------------------------------------------------------------------------------------------------------------
def _xyz(p) -> np.ndarray:
    return np.array([p.X(), p.Y(), p.Z()])


def _evaluator(surface):
    kind = surface.GetType()
    if kind == GeomAbs_Plane:
        at = surface.Plane().Position()
        o, x, y = _xyz(at.Location()), _xyz(at.XDirection()), _xyz(at.YDirection())
        return lambda u, v: (o + np.outer(u, x) + np.outer(v, y), np.tile(x, (len(u), 1)), np.tile(y, (len(u), 1)))
    if kind == GeomAbs_BSplineSurface:
        return _bspline(surface.BSpline())
    if kind == GeomAbs_Cylinder:
        s = surface.Cylinder()
        return _turned(s.Position(), lambda v, r=s.Radius(): (np.full(len(v), r), v, 0 * v, 1 + 0 * v))
    if kind == GeomAbs_Cone:
        s = surface.Cone()
        sin, cos = np.sin(s.SemiAngle()), np.cos(s.SemiAngle())
        return _turned(s.Position(), lambda v, r=s.RefRadius(): (r + v * sin, v * cos, sin + 0 * v, cos + 0 * v))
    if kind == GeomAbs_Sphere:
        s = surface.Sphere()
        return _turned(s.Position(), lambda v, r=s.Radius(): (r * np.cos(v), r * np.sin(v), -r * np.sin(v), r * np.cos(v)))
    if kind == GeomAbs_Torus:
        s = surface.Torus()
        big = s.MajorRadius()
        return _turned(s.Position(),
                       lambda v, r=s.MinorRadius(): (big + r * np.cos(v), r * np.sin(v), -r * np.sin(v), r * np.cos(v)))
    return lambda u, v: _one_by_one(surface, u, v)


def _one_by_one(surface, u, v) -> tuple:
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    out = np.empty((len(u), 9))
    for row, a, b in zip(out, u.tolist(), v.tolist()):
        surface.D1(a, b, p, du, dv)
        row[:] = p.X(), p.Y(), p.Z(), du.X(), du.Y(), du.Z(), dv.X(), dv.Y(), dv.Z()
    return out[:, :3], out[:, 3:6], out[:, 6:]


def _turned(at, profile):
    """A profile (radius, height and their derivatives, by v) turned around the axis of `at`."""
    o, x, y, z = _xyz(at.Location()), _xyz(at.XDirection()), _xyz(at.YDirection()), _xyz(at.Direction())

    def evaluate(u, v):
        r, h, dr, dh = (w[:, None] for w in profile(v))
        out = np.outer(np.cos(u), x) + np.outer(np.sin(u), y)
        side = np.outer(np.cos(u), y) - np.outer(np.sin(u), x)
        return o + r * out + h * z, r * side, dr * out + dh * z
    return evaluate


def _bspline(surface: Geom_BSplineSurface):
    u_period, v_period = (surface.IsUPeriodic() and surface.UPeriod()), (surface.IsVPeriodic() and surface.VPeriod())
    if u_period or v_period:
        surface = surface.Copy()
        if u_period:
            surface.SetUNotPeriodic()
        if v_period:
            surface.SetVNotPeriodic()
    p, q, nu, nv = surface.UDegree(), surface.VDegree(), surface.NbUPoles(), surface.NbVPoles()
    knots_u = np.repeat([surface.UKnot(i + 1) for i in range(surface.NbUKnots())],
                        [surface.UMultiplicity(i + 1) for i in range(surface.NbUKnots())])
    knots_v = np.repeat([surface.VKnot(i + 1) for i in range(surface.NbVKnots())],
                        [surface.VMultiplicity(i + 1) for i in range(surface.NbVKnots())])
    poles = np.ones((nu, nv, 4))
    rational = surface.IsURational() or surface.IsVRational()
    for i in range(nu):
        for j in range(nv):
            poles[i, j, :3] = _xyz(surface.Pole(i + 1, j + 1))
            if rational:
                poles[i, j, 3] = surface.Weight(i + 1, j + 1)
    poles[:, :, :3] *= poles[:, :, 3:]

    def evaluate(u, v):
        iu, bu, dbu = _basis(knots_u, p, nu, u, u_period)
        iv, bv, dbv = _basis(knots_v, q, nv, v, v_period)
        near = poles[iu[:, :, None], iv[:, None, :]]
        along_u, along_du = (np.einsum("nijk,ni->njk", near, b) for b in (bu, dbu))
        s, su, sv = (np.einsum("njk,nj->nk", x, b) for x, b in ((along_u, bv), (along_du, bv), (along_u, dbv)))
        w = s[:, 3:]
        point = s[:, :3] / w
        return point, (su[:, :3] - point * su[:, 3:]) / w, (sv[:, :3] - point * sv[:, 3:]) / w
    return evaluate


def _basis(knots, degree, poles, x, period) -> tuple:
    """Of each x: which poles count, with how much, and with how much in the derivative (Cox-de Boor)."""
    if period:
        x = knots[degree] + np.mod(x - knots[degree], period)
    span = np.clip(np.searchsorted(knots, x, side="right") - 1, degree, poles - 1)
    basis = np.ones((len(x), 1))
    derivative = np.zeros((len(x), 1))
    for d in range(1, degree + 1):
        i = span[:, None] - d + 1 + np.arange(d)                      # each function of degree d − 1 goes over [i, i + d]
        share = basis / (knots[i + d] - knots[i])
        rise, fall = share * (x[:, None] - knots[i]), share * (knots[i + d] - x[:, None])
        basis, derivative = np.zeros((len(x), d + 1)), np.zeros((len(x), d + 1))
        basis[:, 1:] += rise
        basis[:, :-1] += fall
        derivative[:, 1:] += d * share
        derivative[:, :-1] -= d * share
    return span[:, None] - degree + np.arange(degree + 1), basis, derivative
