"""Volume, centre, inertia and area of solids with free-form faces (NURBS) or edges, against the formula of each shape and
not against what OCCT returns. OCCT's own integration, without a precision, gives a NURBS cylinder 0.86 % too much volume; with
a precision of 1e-6, an extruded B-spline profile 2.9 % too little, and it reports an error of 1e-16 (D-387)."""

from __future__ import annotations

import math
import unittest

import cadquery as cq
import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_NurbsConvert, BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.Geom import Geom_BSplineSurface
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
from OCP.TopoDS import TopoDS_Face, TopoDS_Shell, TopoDS_Solid

from talos_trabajadores.comun import mass_properties as MP
from talos_trabajadores.comun import solido as S
from talos_trabajadores.encaja import geometria as G

V = cq.Vector
RELATIVE = 1e-9
PROFILE = [(40, 0), (32, 9), (23, 14), (10, 8), (4, -3), (14, -11), (28, -12)]


def nurbs(shape):
    return BRepBuilderAPI_NurbsConvert(getattr(shape, "wrapped", shape), True).Shape()


def spline(points) -> tuple:
    """The closed B-spline through the points and (area, ∫x, ∫y, ∫x², ∫y², ∫xy) of what it encloses: Green's theorem with
    20 Gauss points on each of its polynomial spans, which is exact."""
    e = cq.Edge.makeSpline([V(x, y, 0) for x, y in points], periodic=True)
    b = BRepAdaptor_Curve(e.wrapped).BSpline()
    knots = [b.Knot(i) for i in range(1, b.NbKnots() + 1)]
    m = np.zeros(6)
    for a, c in zip(knots, knots[1:]):
        for g, w in zip(*np.polynomial.legendre.leggauss(20)):
            p, d = gp_Pnt(), gp_Vec()
            b.D1((a + c) / 2 + g * (c - a) / 2, p, d)
            x, y = p.X(), p.Y()
            m += w * (c - a) / 2 * d.Y() * np.array([x, x * x / 2, x * y, x ** 3 / 3, x * y * y, x * x * y / 2])
    return cq.Wire.assembleEdges([e]), m * np.sign(m[0])


def wavy_slab(n: int, side: float = 40.0, thick: float = 30.0) -> tuple:
    """A slab whose top and bottom are the same bicubic surface of n × n spans, `thick` apart: shape, volume and centre."""
    p, m = 3, n + 3
    knots = np.linspace(0, side, n + 1)
    flat = np.r_[[0.0] * p, knots, [side] * p]
    at = [flat[i + 1:i + 1 + p].mean() for i in range(m)]             # with these poles, x = u and y = v
    poles, k, mult = TColgp_Array2OfPnt(1, m, 1, m), TColStd_Array1OfReal(1, n + 1), TColStd_Array1OfInteger(1, n + 1)
    z = np.array([[3 * math.sin(x / 5) * math.cos(y / 7) for y in at] for x in at])
    for i in range(m):
        for j in range(m):
            poles.SetValue(i + 1, j + 1, gp_Pnt(at[i], at[j], z[i, j]))
    for i, x in enumerate(knots):
        k.SetValue(i + 1, x)
        mult.SetValue(i + 1, p + 1 if i in (0, n) else 1)
    face = BRepBuilderAPI_MakeFace(Geom_BSplineSurface(poles, k, k, mult, mult, p, p, False, False), 1e-7).Face()
    each = np.array([(flat[i + p + 1] - flat[i]) / (p + 1) for i in range(m)])              # ∫ of each basis function
    mean = each @ z @ each / side ** 2
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, -thick)).Shape(), side * side * thick, [side / 2, side / 2, mean - thick / 2]


def half_a_torus(big: float, small: float):
    """What is left of a torus under a plane through its centre, tilted 20°: by symmetry, half."""
    above = cq.Solid.makeBox(100, 100, 100, V(-50, -50, 0)).moved(cq.Location(V(), V(1, 0, 0), 20))
    return cq.Solid.makeTorus(big, small).cut(above)


def known() -> dict:
    """name → (shape, volume, centre, inertia / volume, area), None where there is no formula at hand"""
    r, h = 12.0, 20.0
    cylinder = (math.pi * r * r * h, [0, 0, h / 2], np.diag([(3 * r * r + h * h) / 12] * 2 + [r * r / 2]),
                2 * math.pi * r * (r + h))
    big, small = 20.0, 6.0
    wire, m = spline(PROFILE)
    cx, cy = m[1] / m[0], m[2] / m[0]
    xx, yy, xy, zz = m[3] / m[0] - cx * cx, m[4] / m[0] - cy * cy, m[5] / m[0] - cx * cy, h * h / 12
    box, drill = cq.Solid.makeBox(40, 40, 10, V(-20, -20, 0)), cq.Solid.makeCylinder(8, 30, V(0, 0, -10))
    drilled = math.pi * 640
    slab, slab_volume, slab_centre = wavy_slab(6)
    return {
        "NURBS cylinder": (nurbs(cq.Solid.makeCylinder(r, h)), *cylinder),
        "NURBS sphere": (nurbs(cq.Solid.makeSphere(r, V(), V(0, 0, 1), -90, 90, 360)), 4 / 3 * math.pi * r ** 3, [0, 0, 0],
                         np.eye(3) * 2 / 5 * r * r, 4 * math.pi * r * r),
        "NURBS cone": (nurbs(cq.Solid.makeCone(r, 0, h)), math.pi * r * r * h / 3, [0, 0, h / 4],
                       np.diag([3 / 80 * (4 * r * r + h * h)] * 2 + [3 / 10 * r * r]),
                       math.pi * r * (r + math.hypot(r, h))),
        "NURBS torus (periodic)": (nurbs(cq.Solid.makeTorus(big, small)), 2 * math.pi ** 2 * big * small ** 2, [0, 0, 0],
                                   np.diag([(4 * big ** 2 + 5 * small ** 2) / 8] * 2 + [(4 * big ** 2 + 3 * small ** 2) / 4]),
                                   4 * math.pi ** 2 * big * small),
        "extruded spline": (cq.Solid.extrudeLinear(wire, [], V(0, 0, h)).wrapped, m[0] * h, [cx, cy, h / 2],
                            np.array([[yy + zz, -xy, 0], [-xy, xx + zz, 0], [0, 0, xx + yy]]), None),
        "revolved spline": (cq.Solid.revolve(wire, [], 360, V(), V(0, 1, 0)).wrapped, 2 * math.pi * m[1],
                            [0, m[5] / m[1], 0], None, None),
        "box with a NURBS hole": (box.cut(cq.Shape.cast(nurbs(drill))).wrapped, 16000 - drilled, [0, 0, 5],
                                 (np.diag([1700, 1700, 3200]) * 16000 - np.diag([292, 292, 384]) * drilled)
                                 / 12 / (16000 - drilled),
                                  2 * (1600 - math.pi * 64) + 1600 + math.pi * 160),
        "torus cut by a tilted plane": (half_a_torus(big, small).wrapped, math.pi ** 2 * big * small ** 2, None, None, None),
        "wavy slab": (slab, slab_volume, slab_centre, None, None),
    }


class KnownSolids(unittest.TestCase):
    def test_volume_centre_inertia_and_area_are_those_of_the_formula(self):
        for name, (shape, volume, centre, inertia, area) in known().items():
            with self.subTest(name):
                got = MP.mass_properties(shape, area=True)
                self.assertAlmostEqual(got.volume / volume, 1, delta=10 * RELATIVE if "cut" in name else RELATIVE)
                if centre is not None:
                    np.testing.assert_allclose(got.center, centre, atol=1e-7)
                if inertia is not None:
                    np.testing.assert_allclose(got.inertia / got.volume, inertia, atol=RELATIVE * np.abs(inertia).max())
                if area is not None:
                    self.assertAlmostEqual(got.area / area, 1, delta=RELATIVE)

    def test_the_three_commands_measure_with_it(self):
        shape, volume, centre, inertia, area = known()["NURBS cylinder"]
        got = S.medidas(shape)
        self.assertAlmostEqual(got["volume_mm3"], volume, places=5)
        self.assertAlmostEqual(got["area_mm2"], area, places=5)
        np.testing.assert_allclose(got["center_mm"], centre, atol=1e-6)
        np.testing.assert_allclose(got["inertia_per_mass_mm2"], inertia, atol=1e-6)
        self.assertAlmostEqual(G.volumen(shape), volume, places=5)
        np.testing.assert_allclose(G.centro(shape), centre, atol=1e-6)

    def test_turned_and_far_away_it_measures_the_same(self):
        shape, volume, centre, inertia, _ = known()["NURBS cylinder"]
        turn, move = gp_Trsf(), gp_Trsf()
        turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 2, 3)), math.radians(30))
        move.SetTranslation(gp_Vec(100, -200, 300))
        t = move.Multiplied(turn)
        m = np.array([[t.Value(i, j) for j in range(1, 5)] for i in range(1, 4)])
        for copy in (True, False):                              # with its geometry moved, and with only its location
            got = MP.mass_properties(BRepBuilderAPI_Transform(shape, t, copy).Shape())
            self.assertAlmostEqual(got.volume / volume, 1, delta=RELATIVE)
            np.testing.assert_allclose(got.center, m[:, :3] @ centre + m[:, 3], atol=1e-7)
            np.testing.assert_allclose(got.inertia / got.volume, m[:, :3] @ inertia @ m[:, :3].T, atol=1e-6)

    def test_mirrored_it_measures_the_same(self):
        shape, volume, *_ = known()["extruded spline"]
        t = gp_Trsf()
        t.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))
        for copy in (True, False):
            self.assertAlmostEqual(MP.mass_properties(BRepBuilderAPI_Transform(shape, t, copy).Shape()).volume / volume, 1,
                                   delta=RELATIVE)

    def test_a_whole_surface_without_edges(self):
        shape, volume, *_ = known()["NURBS torus (periodic)"]
        surface = BRep_Tool.Surface_s(cq.Shape.cast(shape).Faces()[0].wrapped)
        build, face, shell, solid = BRep_Builder(), TopoDS_Face(), TopoDS_Shell(), TopoDS_Solid()
        build.MakeFace(face, surface, 1e-7)
        build.MakeShell(shell)
        build.Add(shell, face)
        build.MakeSolid(solid)
        build.Add(solid, shell)
        self.assertEqual(cq.Shape.cast(solid).Edges(), [])
        self.assertAlmostEqual(abs(MP.mass_properties(solid).volume) / volume, 1, delta=RELATIVE)

    def test_a_face_that_crosses_the_seam_of_a_periodic_surface(self):
        """In each direction, one face from before the seam to after it measures the same as its two halves."""
        shape = known()["NURBS torus (periodic)"][0]
        surface = BRep_Tool.Surface_s(cq.Shape.cast(shape).Faces()[0].wrapped)
        turn = 2 * math.pi

        def area(u0, u1, v0, v1) -> float:
            return MP.mass_properties(BRepBuilderAPI_MakeFace(surface, u0, u1, v0, v1, 1e-7).Face(), area=True).area
        for whole, halves in (((5, 8, 1, 3), ((5, turn, 1, 3), (0, 8 - turn, 1, 3))),
                              ((1, 3, 4, 7), ((1, 3, 4, turn), (1, 3, 0, 7 - turn)))):
            self.assertAlmostEqual(area(*whole) / sum(area(*h) for h in halves), 1, delta=RELATIVE)

    def test_two_solids_in_a_compound_add_up(self):
        shape, volume, *_ = known()["NURBS cylinder"]
        other = cq.Shape.cast(shape).moved(cq.Location(V(50, 0, 0)))
        got = MP.mass_properties(cq.Compound.makeCompound([cq.Shape.cast(shape), other]).wrapped)
        self.assertAlmostEqual(got.volume / volume, 2, delta=RELATIVE)
        np.testing.assert_allclose(got.center, [25, 0, 10], atol=1e-7)


class WithNothingToApproximate(unittest.TestCase):
    """What has only planes, cylinders, cones, spheres and tori, with lines, circles and ellipses between them, was right: it
    does not change by one bit."""

    def test_the_numbers_are_the_ones_from_before(self):
        tilted = cq.Solid.makeBox(50, 50, 50, V(-25, -25, 0)).moved(cq.Location(V(0, 0, 20), V(1, 0, 0), 35))
        oblique = cq.Solid.makeCylinder(10, 40).cut(tilted)
        rounded = cq.Workplane().box(30, 20, 10).edges("|Z").fillet(3).faces(">Z").workplane().hole(5).val()
        empty = cq.Compound.makeCompound([])
        for shape in (oblique, rounded, cq.Solid.makeTorus(20, 6), cq.Solid.makeCone(12, 3, 20), empty):
            g, s = GProp_GProps(), GProp_GProps()
            BRepGProp.VolumeProperties_s(shape.wrapped, g)
            BRepGProp.SurfaceProperties_s(shape.wrapped, s)
            c, m = g.CentreOfMass(), g.MatrixOfInertia()
            got = MP.mass_properties(shape.wrapped, area=True)
            self.assertEqual((got.volume, got.area, *got.center), (g.Mass(), s.Mass(), c.X(), c.Y(), c.Z()))
            self.assertEqual(got.inertia.tolist(), [[m.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])

    def test_a_plane_with_a_nurbs_circle_around_it_is_not_one_of_them(self):
        face = cq.Face.makeFromWires(cq.Wire(cq.Shape.cast(nurbs(cq.Wire.makeCircle(12, V(), V(0, 0, 1)))).wrapped))
        self.assertEqual(face.geomType(), "PLANE")
        self.assertAlmostEqual(MP.mass_properties(face.wrapped, area=True).area / (math.pi * 144), 1, delta=RELATIVE)


class Points(unittest.TestCase):
    def test_the_points_computed_in_one_go_are_the_ones_of_occt(self):
        bodies = [cq.Solid.makeBox(1, 2, 3), cq.Solid.makeCylinder(3, 5), cq.Solid.makeCone(4, 1, 5), cq.Solid.makeSphere(3),
                  cq.Solid.makeTorus(9, 2), cq.Shape.cast(nurbs(cq.Solid.makeTorus(9, 2))), cq.Shape.cast(wavy_slab(5)[0]),
                  cq.Shape.cast(nurbs(cq.Solid.makeCylinder(3, 5)))]
        rng = np.random.default_rng(1)
        seen = set()
        for body in bodies:
            for face in body.moved(cq.Location(V(7, -3, 2), V(1, 2, 3), 40)).Faces():
                a = BRepAdaptor_Surface(face.wrapped)
                seen.add(a.GetType().name)
                u = rng.uniform(a.FirstUParameter(), a.LastUParameter(), 50)
                v = rng.uniform(a.FirstVParameter(), a.LastVParameter(), 50)
                for got, want in zip(MP._evaluator(a)(u, v), MP._one_by_one(a, u, v)):
                    np.testing.assert_allclose(got, want, atol=1e-11)
        self.assertEqual({f"GeomAbs_{t}" for t in ("Plane", "Cylinder", "Cone", "Sphere", "Torus", "BSplineSurface",
                                                   "SurfaceOfExtrusion")}, seen)


if __name__ == "__main__":
    unittest.main()
