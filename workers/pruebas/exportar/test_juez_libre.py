"""El juez del USD con la base suelta: uno bueno, roto de una en una por lo que solo tiene él (el árbol, el sentido de cada junta, los
orígenes y las envolventes reducidas). Lo demás lo mira igual que con la base fija (test_juez_usd)."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from pxr import UsdPhysics as P
from scipy.spatial import ConvexHull

from talos_trabajadores.comun import solido as S
from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.comun.solido import cq
from talos_trabajadores.exportar import juez_usd, libre, mallas, usd

from ._comun import R, bipedo, declaracion
from ._comun import proyecto as ficheros
from .test_juez_usd import ConUnoBueno, cuerpo, forma, fuera, mas, pon


def j(s, nombre):
    return forma(s, f"joints/{nombre}")


def lados(s, nombre):
    x = P.Joint(j(s, nombre))
    a, b = x.GetBody0Rel().GetTargets(), x.GetBody1Rel().GetTargets()
    x.GetBody0Rel().SetTargets(b)
    x.GetBody1Rel().SetTargets(a)


def bien_del_reves(s, nombre):
    """Cambia de lado la junta con sus marcos: sigue uniendo los dos cuerpos por el mismo sitio."""
    x = j(s, nombre)
    lados(s, nombre)
    for a in ("Pos", "Rot"):
        uno, otro = (x.GetAttribute(f"physics:local{a}{k}") for k in (0, 1))
        v = uno.Get(), otro.Get()
        uno.Set(v[1])
        otro.Set(v[0])


def eje_del_reves(s, nombre):
    """Media vuelta a los dos marcos: la junta gira al revés, y con las juntas a cero no se nota."""
    for k in (0, 1):
        pon(j(s, nombre), f"physics:localRot{k}", j(s, nombre).GetAttribute(f"physics:localRot{k}").Get() * Gf.Quatf(0, 1, 0, 0))


def otro_origen(s, nombre, d=(0.01, 0, 0)):
    """El origen del cuerpo corrido `d`, y todo lo suyo corrido al revés: el robot es el mismo, visto desde otro punto."""
    d, p = Gf.Vec3d(*d), cuerpo(s, nombre)
    mas(p, "xformOp:translate", d)
    mas(p, "physics:centerOfMass", Gf.Vec3f(-d))
    for x in s.Traverse():
        for k in (0, 1):
            r = x.GetRelationship(f"physics:body{k}")
            if r and r.GetTargets() == [p.GetPath()]:
                mas(x, f"physics:localPos{k}", Gf.Vec3f(-d))
    for carpeta in ("visual", "collision"):
        for f in p.GetChild(carpeta).GetChildren():
            if f.IsA(UsdGeom.Mesh):
                correr(f, -np.array(d))
            else:
                mas(f, "xformOp:translate", -d)


def robot_aparte(s, d):
    """El prim del robot corrido `d` y sus cuerpos corridos al revés: todo sigue donde estaba, pero la base ya no está en él."""
    robot, d = s.GetDefaultPrim(), Gf.Vec3d(*d)
    mas(robot, "xformOp:translate", d)
    for p in robot.GetChildren():
        if p.HasAPI(P.RigidBodyAPI):
            mas(p, "xformOp:translate", -d)


def correr(prim, d):
    m = UsdGeom.Mesh(prim)
    m.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy((np.array(m.GetPointsAttr().Get(), dtype=float) + d).astype("f4")))
    m.GetExtentAttr().Set(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))


def sujeta(s):
    f = P.FixedJoint.Define(s, s.GetDefaultPrim().GetPath().AppendPath("joints/fixed_base"))
    f.CreateBody0Rel().SetTargets([s.GetDefaultPrim().GetPath()])
    f.CreateBody1Rel().SetTargets([cuerpo(s, "torso").GetPath()])
    for a in (f.CreateLocalPos0Attr, f.CreateLocalPos1Attr):
        a(Gf.Vec3f(0))
    for a in (f.CreateLocalRot0Attr, f.CreateLocalRot1Attr):
        a(Gf.Quatf(1))


def raiz_en(s, de, a):
    de.RemoveAPI(P.ArticulationRootAPI)
    P.ArticulationRootAPI.Apply(a)


def espejo(s, nombre):
    x = j(s, nombre)
    a, b = (x.GetAttribute(f"physics:{k}Limit").Get() for k in ("lower", "upper"))
    pon(x, "physics:lowerLimit", -b)
    pon(x, "physics:upperLimit", -a)


STOPS = "mjc:solreflimit"


def stops_in_32_bits(s, name):
    """0.02 is no longer 0.02, and it is not the type that is asked for."""
    fuera(j(s, name), STOPS)
    j(s, name).CreateAttribute(STOPS, Sdf.ValueTypeNames.FloatArray, False).Set([0.02, 1.0])


# cadera_i y tobillo_i van del revés (en el conjunto, el robot cuelga de pie_i); cadera_d y tobillo_d, no
DEL_ARBOL = {
    "sujeta por una junta fija": (sujeta, "the joints of the USD are not"),
    "la raíz de la articulación, en el robot": (lambda s: raiz_en(s, cuerpo(s, "torso"), s.GetDefaultPrim()), "has PhysicsArticulationRootAPI"),
    "la raíz de la articulación, en un pie": (lambda s: raiz_en(s, cuerpo(s, "torso"), cuerpo(s, "pie_i")), "PhysicsArticulationRootAPI"),
    "sin raíz": (lambda s: cuerpo(s, "torso").RemoveAPI(P.ArticulationRootAPI), "torso is missing PhysicsArticulationRootAPI"),
    "una junta del revés con el eje sin dar la vuelta": (lambda s: eje_del_reves(s, "cadera_i"), "cadera_i does not turn about its axis"),
    "una que no va del revés, con el eje dado la vuelta": (lambda s: eje_del_reves(s, "cadera_d"), "cadera_d does not turn about its axis"),
    "una junta como en el conjunto, que deja la base colgando": (lambda s: bien_del_reves(s, "cadera_i"), "do not hang from torso"),
    "una junta con los cuerpos cambiados": (lambda s: lados(s, "tobillo_d"), "do not hang from torso"),
    "dos juntas al mismo cuerpo": (lambda s: P.Joint(j(s, "tobillo_d")).GetBody1Rel().SetTargets([cuerpo(s, "pata_d").GetPath()]),
                                   "do not hang from torso"),
    "los límites de una del revés, con el signo cambiado": (lambda s: espejo(s, "tobillo_i"), "the limits of tobillo_i"),
    "a joint that does not say how soft its stops are": (lambda s: fuera(j(s, "cadera_d"), STOPS), "cadera_d is missing mjc:solreflimit"),
    "the stops Newton puts by default": (lambda s: pon(j(s, "tobillo_i"), STOPS, [0.008, 0.253]), "tobillo_i: its stops"),
    "stops a little less damped": (lambda s: pon(j(s, "cadera_i"), STOPS, [0.02, 0.99]), "cadera_i: its stops"),
    "half of the stops' numbers": (lambda s: pon(j(s, "cadera_i"), STOPS, [0.02]), "cadera_i: its stops"),
    "the stops without their numbers": (lambda s: j(s, "cadera_d").GetAttribute(STOPS).Clear(), "cadera_d: its stops"),
    "the stops in 32 bits": (lambda s: stops_in_32_bits(s, "tobillo_d"), "tobillo_d: its stops"),
    "un cuerpo corrido, y nada más": (lambda s: mas(cuerpo(s, "pata_d"), "xformOp:translate", Gf.Vec3d(1e-4, 0, 0)), "the center of mass of pata_d"),
    "el origen de un cuerpo, en otro sitio": (lambda s: otro_origen(s, "pata_i"), "the origin of pata_i"),
    "el origen de la base, en otro sitio": (lambda s: otro_origen(s, "torso", (0, 0, -0.143)), "the origin of torso"),
    "la base, aparte del robot": (lambda s: robot_aparte(s, (0, 0, -0.01)), "the robot is not placed at torso"),
    "el robot sin su sitio": (lambda s: fuera(s.GetDefaultPrim(), "xformOp:translate", "xformOpOrder"), "is missing xformOp"),
    "el robot girado": (lambda s: UsdGeom.Xformable(s.GetDefaultPrim()).AddOrientOp().Set(Gf.Quatf(1)), "has xformOp:orient"),
    "un robot que no sigue a quien lo mueva": (lambda s: UsdGeom.Xformable(s.GetDefaultPrim()).SetResetXformStack(True),
                                               "bípedo is not placed the way it should be"),
    "un cuerpo girado": (lambda s: UsdGeom.Xformable(cuerpo(s, "pata_i")).AddOrientOp().Set(Gf.Quatf(1)), "pata_i has xformOp:orient"),
    "un cuerpo sin su sitio": (lambda s: fuera(cuerpo(s, "pata_i"), "xformOp:translate", "xformOpOrder"), "pata_i is missing xformOp"),
    "un cuerpo que no sigue a quien mueva el robot": (lambda s: UsdGeom.Xformable(cuerpo(s, "pata_i")).SetResetXformStack(True),
                                                      "pata_i is not placed the way it should be"),
}


class Arbol(ConUnoBueno):
    OPCIONES = {"entrenable": "para.json"}

    @staticmethod
    def ficheros() -> dict:
        """Los ejes, torcidos: que ninguno caiga sobre los de coordenadas."""
        def torcer(c):
            for k, (x, servo) in enumerate(zip(c["joints"], c["components"], strict=True)):
                eje = np.array([v + 0.1 * (k + i + 1) for i, v in enumerate(x["axis"]["direction"])])
                x["axis"]["direction"] = eje.tolist()
                servo["placement"]["rotation"] = {"axis": np.cross([0, 0, 1], eje).tolist(),
                                               "degrees": math.degrees(math.acos(eje[2] / np.linalg.norm(eje)))}
        return {**bipedo(torcer), "para.json": R.texto_json(declaracion())}

    def test_el_bueno_pasa(self):
        self.assertEqual({"pie_i", "pata_i", "torso", "pata_d", "pie_d"}, set(juez_usd.juzgar(self.bueno, *self.resto)))

    def test_caza_cada_rotura(self):
        self.cazarlas(DEL_ARBOL)

    def test_no_vale_como_uno_de_base_fija_ni_colgado_de_otro(self):
        for que, base, dice in (("fija", (), "is missing PhysicsArticulationRootAPI"), ("de un pie", ("pie_i",), "PhysicsArticulationRootAPI")):
            with self.subTest(que), self.assertRaises(Fallo) as e:
                juez_usd.juzgar(self.bueno, *self.resto[:3], *base)
            self.assertIn(dice, e.exception.texto)


# ---- lo que choca ----------------------------------------------------------------------------------------------------
PIEZA = "tibia"


def poner(s, vertices, caras):
    m = UsdGeom.Mesh(forma(s, f"{PIEZA}/collision/{PIEZA}"))
    usados, caras = np.unique(caras, return_inverse=True)
    v, caras = np.asarray(vertices, dtype="f4")[usados], caras.reshape(-1, 3)
    m.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(v))
    m.GetFaceVertexCountsAttr().Set(Vt.IntArray(len(caras), 3))
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(caras.astype("i4")))
    m.GetNormalsAttr().Set(Vt.Vec3fArray(len(caras), Gf.Vec3f(0, 0, 1)))
    m.GetExtentAttr().Set(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))


def leer(s, carpeta="collision"):
    m = UsdGeom.Mesh(forma(s, f"{PIEZA}/{carpeta}/{PIEZA}"))
    return np.array(m.GetPointsAttr().Get()), np.array(m.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)


def envolver(s, cuales):
    """Lo que choca, la envolvente de esos vértices de la malla que se ve."""
    v = np.asarray(cuales, dtype=float)
    h = ConvexHull(v)
    a, b, c = v[h.simplices].transpose(1, 0, 2)
    reves = np.einsum("ij,ij->i", np.cross(b - a, c - a), h.equations[:, :3]) < 0
    poner(s, cuales, np.where(reves[:, None], h.simplices[:, ::-1], h.simplices))


def hundir(s):
    """Cambia una arista entre dos caras por la otra del cuadrilátero: sigue cerrada y con los mismos vértices, y ya no es convexa."""
    v, caras = leer(s)
    for i, una in enumerate(caras):
        for k in range(3):
            a, b, c = np.roll(una, -k)
            [o] = [x for x in range(len(caras)) if {a, b} <= set(caras[x]) and x != i]
            [d] = set(caras[o]) - {a, b}
            n = np.cross(v[b] - v[a], v[c] - v[a]).astype(float)
            if abs((v[d] - v[a]) @ n) / np.linalg.norm(n) > 1e-4 and not any({c, d} <= set(x) for x in caras):
                caras[i], caras[o] = (a, d, c), (d, b, c)
                return poner(s, v, caras)
    raise AssertionError("no hay dónde")


def apinados(s):
    """64 vértices de verdad, todos de una punta de la pieza."""
    v = leer(s, "visual")[0]
    v = v[ConvexHull(v.astype(float)).vertices]
    eje = np.linalg.svd(v - v.mean(axis=0))[2][0]
    v = v[np.argsort(v @ eje)][:64]
    envolver(s, v[ConvexHull(v.astype(float)).vertices])


def nudge(s):
    """One vertex of what collides, moved to the next 32-bit number."""
    v, faces = leer(s)
    v[7, 1] = np.nextafter(v[7, 1], np.float32(1))
    poner(s, v, faces)


def flip(s):
    v, faces = leer(s)
    faces[3] = faces[3][::-1]
    poner(s, v, faces)


def cover_twice(s):
    """Its largest face once more, from the front and from behind: every edge still has its opposite one."""
    v, faces = leer(s)
    a, b, c = v[faces].astype(float).transpose(1, 0, 2)
    largest = faces[np.argmax(np.linalg.norm(np.cross(b - a, c - a), axis=1))]
    poner(s, v, np.vstack([faces, largest, largest[::-1]]))


DE_LO_QUE_CHOCA = {
    "a vertex moved as little as can be written": (nudge, "vertices that are not from its mesh"),
    "a face turned over": (flip, "is not closed"),
    "a face twice more, front and back": (cover_twice, "is not a convex hull"),
    "la malla entera": (lambda s: poner(s, *leer(s, "visual")), "and 64 fit"),
    "un vértice menos": (lambda s: envolver(s, np.delete(leer(s)[0], 5, axis=0)), "is missing vertices that do fit"),
    "solo 16 vértices": (lambda s: envolver(s, leer(s)[0][:16]), "is missing vertices that do fit"),
    "corrida 1 µm": (lambda s: correr(forma(s, f"{PIEZA}/collision/{PIEZA}"), [1e-6, 0, 0]), "vertices that are not from its mesh"),
    "un poco más grande": (lambda s: envolver(s, leer(s)[0] * np.float32(1.01)), "vertices that are not from its mesh"),
    "con las caras del revés": (lambda s: poner(s, leer(s)[0], leer(s)[1][:, ::-1]), "is not a convex hull"),
    "hundida": (hundir, "is not a convex hull"),
    "abierta": (lambda s: poner(s, leer(s)[0], leer(s)[1][1:]), "is not closed"),
    "sin decir que es por su envolvente": (lambda s: pon(forma(s, f"{PIEZA}/collision/{PIEZA}"), "physics:approximation", "none"),
                                           "does not collide by its convex hull"),
    "sin decir a Newton que no busque contactos de lejos": (lambda s: fuera(forma(s, f"{PIEZA}/collision/{PIEZA}"), "newton:contactGap"),
                                                            "is missing newton:contactGap"),
    "contactos a 10 mm": (lambda s: pon(forma(s, f"{PIEZA}/collision/{PIEZA}"), "newton:contactGap", 0.01), "contacts from a distance"),
    "los vértices, todos de una punta": (apinados, "mm short of its part|is missing vertices that do fit"),
}


class LoQueChoca(ConUnoBueno):
    OPCIONES = {"base_libre": True}

    @staticmethod
    def ficheros() -> dict:
        return ficheros("rodilla")

    def test_el_bueno_pasa_y_dice_cuanto_le_falta(self):
        cortas = juez_usd.juzgar(self.bueno, *self.resto)
        self.assertTrue(all(0 <= x < 0.3 for x in cortas.values()), cortas)
        self.assertGreater(cortas[PIEZA], 0, "la pieza que se rompe tiene que ser de las recortadas")

    def test_caza_cada_rotura(self):
        for que, (romper, dice) in DE_LO_QUE_CHOCA.items():
            with self.subTest(que):
                camino = self.roto(romper)
                with self.assertRaisesRegex(Fallo, dice) as e:
                    self.juzgar(camino)
                self.assertEqual("mismatch", e.exception.codigo)


# ---- what collides of one part, without the rest of the robot --------------------------------------------------------
def mesh(solid, placed: dict | None = None) -> np.ndarray:
    """The triangles (n, 3, 3), in metres, the command makes for that solid placed there."""
    with tempfile.TemporaryDirectory() as t:
        mallas.hacer(S, "p", solid.val().wrapped, placed or {"position_mm": [0, 0, 0]}, None, Path(t))
        return mallas.leer(Path(t) / "p.stl")["vertices"].copy()


def hull_of(triangles: np.ndarray) -> np.ndarray:
    return libre.ligera(triangles.reshape(-1, 3))


def judge(seen: np.ndarray, collides: np.ndarray, origin=(0, 0, 0)) -> float:
    """What the judge says of `collides`, written as the command writes it, with its body's origin at `origin`: the mm it falls short."""
    stage, prims = Usd.Stage.CreateInMemory(), []
    for name, triangles in (("visual", seen), ("collision", collides)):
        g = usd._malla(stage, f"/{name}", triangles, np.asarray(origin, dtype=float))
        g.CreateExtentAttr(UsdGeom.Boundable.ComputeExtentFromPlugins(g, Usd.TimeCode.Default()))
        prims.append(g.GetPrim())
    return juez_usd._reducida(prims[1], prims[0], "p")


def falls_short(seen: np.ndarray, collides: np.ndarray) -> float:
    """The mm from `collides` to the vertex of `seen` farthest from it, not the way the judge does it: the foot of the perpendicular on each
    corner, edge and face of its hull, by least squares, when it falls inside."""
    v, points = (np.unique(t.reshape(-1, 3), axis=0).astype(float) * 1000 for t in (collides, seen))
    points, faces = points[ConvexHull(points).vertices], ConvexHull(v).simplices
    near = np.full(len(points), np.inf)
    for start, others in ((v[faces[:, 0]], np.zeros((len(faces), 0, 3))),                     # a corner; every one starts some face
                          (v[faces].reshape(-1, 3), v[np.roll(faces, -1, axis=1)].reshape(-1, 1, 3)),
                          (v[faces[:, 0]], v[faces[:, 1:]])):
        sides, away = others - start[:, None], points[:, None] - start
        weights = np.einsum("ijk,jkl->ijl", away, np.linalg.pinv(sides))
        distance = np.linalg.norm(away - np.einsum("ijl,jlk->ijk", weights, sides), axis=2)
        inside = (weights >= 0).all(axis=2) & (weights.sum(axis=2) <= 1)
        near = np.minimum(near, np.where(inside, distance, np.inf).min(axis=1))
    return float(near.max())


W = cq.Workplane
ROUNDED = {"cylinder": W().circle(10).extrude(50), "disc": W().circle(20).extrude(3), "cone": W(obj=cq.Solid.makeCone(10, 5, 30)),
           "rounded box": W().box(40, 20, 8).edges("|Z").fillet(4), "oval foot": W().ellipse(25, 12).extrude(5)}
SMALL = {"6 × 6 × 3 pad": W().box(6, 6, 3).edges().fillet(1), "Ø4 ball": W().sphere(2),
         "Ø5 button": W().circle(2.5).extrude(2).edges(">Z").fillet(1),
         "pointed Ø2 pin": W().circle(1).extrude(10).faces(">Z").chamfer(0.5),
         "Ø2 hook": W("XZ").circle(1).revolve(180, (6, 0, 0), (6, 1, 0)),
         "40 × 20 × 8 box, edges of 1": W().box(40, 20, 8).edges().fillet(1)}
AT_AN_ANGLE = {"position_mm": [0, 15, 60], "rotation": {"axis": [1, 2, 3], "degrees": 35}}


class PartByPart(unittest.TestCase):
    def test_a_rounded_part_at_an_angle_is_good(self):
        """Its hull splits each flat end into triangles a few microns wide, and rounding to 32 bits tilts them: that is no fault."""
        for name, solid in ROUNDED.items():
            for degrees in (35, 50, 65):
                with self.subTest(name, degrees=degrees):
                    seen = mesh(solid, {**AT_AN_ANGLE, "rotation": {"axis": [1, 2, 3], "degrees": degrees}})
                    self.assertLess(judge(seen, hull_of(seen), [0, 0, 0.12]), 0.3)

    def test_what_is_missing_is_the_true_distance_also_in_parts_of_a_few_millimetres(self):
        for name, solid in SMALL.items():
            with self.subTest(name):
                seen = mesh(solid)
                collides = hull_of(seen)
                short = falls_short(seen, collides)
                self.assertGreater(short, 0.01, "if nothing is missing, this looks at nothing")
                self.assertAlmostEqual(short, judge(seen, collides), delta=1e-6)

    def test_without_the_pad_underneath_it_is_no_good_at_an_angle_either(self):
        """The pad sticks out 2 mm of a 120 mm leg: less than what a hull may fall short, and it is what steps on the ground."""
        leg = W().circle(10).extrude(120).edges().fillet(3)
        for turn in (None, {"axis": [1, 0, 0], "degrees": 25}, {"axis": [2, 1, 0], "degrees": 37}, {"axis": [1, 2, 3], "degrees": 100}):
            with self.subTest(turn=turn):
                seen = mesh(leg.union(W().circle(4).extrude(-2)), {"position_mm": [0, 0, 0], **({"rotation": turn} if turn else {})})
                self.assertLess(judge(seen, hull_of(seen), [0, 0, 0.05]), 1)
                v = seen.reshape(-1, 3)                            # the origin is where the pad meets the leg
                along = v[np.linalg.norm(v, axis=1) > 0.1].mean(axis=0)
                without = hull_of(v[v @ (along / np.linalg.norm(along)) > -1e-6])
                self.assertLess(falls_short(seen, without), juez_usd.CORTA * 120)
                with self.assertRaisesRegex(Fallo, "mm short of its part"):
                    judge(seen, without, [0, 0, 0.05])

    def test_a_vertex_pushed_inwards_is_seen(self):
        """Even if the mesh that is seen had it in the same place, which another check looks at. 2 µm are enough, at an angle too."""
        seen = mesh(ROUNDED["cylinder"], AT_AN_ANGLE)
        collides = hull_of(seen)
        which = collides[0, 0].copy()
        inwards = seen.reshape(-1, 3).mean(axis=0) - which
        for t in (seen, collides):
            t[(t == which).all(axis=2)] += (inwards / np.linalg.norm(inwards) * 2e-6).astype(np.float32)
        with self.assertRaisesRegex(Fallo, "is not a convex hull"):
            judge(seen, collides, [0, 0, 0.12])

    def test_all_in_one_plane_is_not_a_hull(self):
        seen = mesh(W().box(40, 20, 8))
        v = np.unique(seen.reshape(-1, 3), axis=0)
        a, b, c, d = v[v[:, 2] == v[:, 2].min()][[0, 1, 3, 2]]
        with self.assertRaisesRegex(Fallo, "is not a convex hull"):
            judge(seen, np.array([(a, b, c), (a, c, d), (a, c, b), (a, d, c)]))


if __name__ == "__main__":
    unittest.main()
