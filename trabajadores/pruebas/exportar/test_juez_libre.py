"""El juez del USD con la base suelta: uno bueno, roto de una en una por lo que solo tiene él (el árbol, el sentido de cada junta, los
orígenes y las envolventes reducidas). Lo demás lo mira igual que con la base fija (test_juez_usd)."""

from __future__ import annotations

import math
import unittest

import numpy as np
from pxr import Gf, UsdGeom, Vt
from pxr import UsdPhysics as P
from scipy.spatial import ConvexHull

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.exportar import juez_usd

from ._comun import R, bipedo, declaracion
from ._comun import proyecto as ficheros
from .test_juez_usd import ConUnoBueno, cuerpo, forma, fuera, mas, pon


def j(s, nombre):
    return forma(s, f"juntas/{nombre}")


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
    for carpeta in ("visual", "choque"):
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
    f = P.FixedJoint.Define(s, s.GetDefaultPrim().GetPath().AppendPath("juntas/base_fija"))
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


# cadera_i y tobillo_i van del revés (en el conjunto, el robot cuelga de pie_i); cadera_d y tobillo_d, no
DEL_ARBOL = {
    "sujeta por una junta fija": (sujeta, "las juntas del USD no son"),
    "la raíz de la articulación, en el robot": (lambda s: raiz_en(s, cuerpo(s, "torso"), s.GetDefaultPrim()), "le sobra PhysicsArticulationRootAPI"),
    "la raíz de la articulación, en un pie": (lambda s: raiz_en(s, cuerpo(s, "torso"), cuerpo(s, "pie_i")), "PhysicsArticulationRootAPI"),
    "sin raíz": (lambda s: cuerpo(s, "torso").RemoveAPI(P.ArticulationRootAPI), "torso le falta PhysicsArticulationRootAPI"),
    "una junta del revés con el eje sin dar la vuelta": (lambda s: eje_del_reves(s, "cadera_i"), "cadera_i no gira en su eje"),
    "una que no va del revés, con el eje dado la vuelta": (lambda s: eje_del_reves(s, "cadera_d"), "cadera_d no gira en su eje"),
    "una junta como en el conjunto, que deja la base colgando": (lambda s: bien_del_reves(s, "cadera_i"), "no cuelgan de torso"),
    "una junta con los cuerpos cambiados": (lambda s: lados(s, "tobillo_d"), "no cuelgan de torso"),
    "dos juntas al mismo cuerpo": (lambda s: P.Joint(j(s, "tobillo_d")).GetBody1Rel().SetTargets([cuerpo(s, "pata_d").GetPath()]),
                                   "no cuelgan de torso"),
    "los límites de una del revés, con el signo cambiado": (lambda s: espejo(s, "tobillo_i"), "los límites de tobillo_i"),
    "un cuerpo corrido, y nada más": (lambda s: mas(cuerpo(s, "pata_d"), "xformOp:translate", Gf.Vec3d(1e-4, 0, 0)), "el centro de masas de pata_d"),
    "el origen de un cuerpo, en otro sitio": (lambda s: otro_origen(s, "pata_i"), "el origen de pata_i"),
    "el origen de la base, en otro sitio": (lambda s: otro_origen(s, "torso", (0, 0, -0.143)), "el origen de torso"),
    "la base, aparte del robot": (lambda s: robot_aparte(s, (0, 0, -0.01)), "el robot no está puesto en torso"),
    "el robot sin su sitio": (lambda s: fuera(s.GetDefaultPrim(), "xformOp:translate", "xformOpOrder"), "le falta xformOp"),
    "el robot girado": (lambda s: UsdGeom.Xformable(s.GetDefaultPrim()).AddOrientOp().Set(Gf.Quatf(1)), "le sobra xformOp:orient"),
    "un robot que no sigue a quien lo mueva": (lambda s: UsdGeom.Xformable(s.GetDefaultPrim()).SetResetXformStack(True),
                                               "bípedo no se coloca como toca"),
    "un cuerpo girado": (lambda s: UsdGeom.Xformable(cuerpo(s, "pata_i")).AddOrientOp().Set(Gf.Quatf(1)), "pata_i le sobra xformOp:orient"),
    "un cuerpo sin su sitio": (lambda s: fuera(cuerpo(s, "pata_i"), "xformOp:translate", "xformOpOrder"), "pata_i le falta xformOp"),
    "un cuerpo que no sigue a quien mueva el robot": (lambda s: UsdGeom.Xformable(cuerpo(s, "pata_i")).SetResetXformStack(True),
                                                      "pata_i no se coloca como toca"),
}


class Arbol(ConUnoBueno):
    OPCIONES = {"entrenable": "para.json"}

    @staticmethod
    def ficheros() -> dict:
        """Los ejes, torcidos: que ninguno caiga sobre los de coordenadas."""
        def torcer(c):
            for k, (x, servo) in enumerate(zip(c["juntas"], c["componentes"], strict=True)):
                eje = np.array([v + 0.1 * (k + i + 1) for i, v in enumerate(x["eje"]["direccion"])])
                x["eje"]["direccion"] = eje.tolist()
                servo["colocacion"]["giro"] = {"eje": np.cross([0, 0, 1], eje).tolist(),
                                               "grados": math.degrees(math.acos(eje[2] / np.linalg.norm(eje)))}
        return {**bipedo(torcer), "para.json": R.texto_json(declaracion())}

    def test_el_bueno_pasa(self):
        self.assertEqual({"pie_i", "pata_i", "torso", "pata_d", "pie_d"}, set(juez_usd.juzgar(self.bueno, *self.resto)))

    def test_caza_cada_rotura(self):
        self.cazarlas(DEL_ARBOL)

    def test_no_vale_como_uno_de_base_fija_ni_colgado_de_otro(self):
        for que, base, dice in (("fija", (), "le falta PhysicsArticulationRootAPI"), ("de un pie", ("pie_i",), "PhysicsArticulationRootAPI")):
            with self.subTest(que), self.assertRaises(Fallo) as e:
                juez_usd.juzgar(self.bueno, *self.resto[:3], *base)
            self.assertIn(dice, e.exception.texto)


# ---- lo que choca ----------------------------------------------------------------------------------------------------
PIEZA = "tibia"


def poner(s, vertices, caras):
    m = UsdGeom.Mesh(forma(s, f"{PIEZA}/choque/{PIEZA}"))
    usados, caras = np.unique(caras, return_inverse=True)
    v, caras = np.asarray(vertices, dtype="f4")[usados], caras.reshape(-1, 3)
    m.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(v))
    m.GetFaceVertexCountsAttr().Set(Vt.IntArray(len(caras), 3))
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(caras.astype("i4")))
    m.GetNormalsAttr().Set(Vt.Vec3fArray(len(caras), Gf.Vec3f(0, 0, 1)))
    m.GetExtentAttr().Set(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))


def leer(s, carpeta="choque"):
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


DE_LO_QUE_CHOCA = {
    "la malla entera": (lambda s: poner(s, *leer(s, "visual")), "y caben 64"),
    "un vértice menos": (lambda s: envolver(s, np.delete(leer(s)[0], 5, axis=0)), "le faltan vértices que sí caben"),
    "solo 16 vértices": (lambda s: envolver(s, leer(s)[0][:16]), "le faltan vértices que sí caben"),
    "corrida 1 µm": (lambda s: correr(forma(s, f"{PIEZA}/choque/{PIEZA}"), [1e-6, 0, 0]), "vértices que no son de su malla"),
    "un poco más grande": (lambda s: envolver(s, leer(s)[0] * np.float32(1.01)), "vértices que no son de su malla"),
    "con las caras del revés": (lambda s: poner(s, leer(s)[0], leer(s)[1][:, ::-1]), "no es una envolvente"),
    "hundida": (hundir, "no es una envolvente"),
    "abierta": (lambda s: poner(s, leer(s)[0], leer(s)[1][1:]), "no cierra"),
    "sin decir que es por su envolvente": (lambda s: pon(forma(s, f"{PIEZA}/choque/{PIEZA}"), "physics:approximation", "none"),
                                           "no es por su envolvente"),
    "sin decir a Newton que no busque contactos de lejos": (lambda s: fuera(forma(s, f"{PIEZA}/choque/{PIEZA}"), "newton:contactGap"),
                                                            "le falta newton:contactGap"),
    "contactos a 10 mm": (lambda s: pon(forma(s, f"{PIEZA}/choque/{PIEZA}"), "newton:contactGap", 0.01), "contactos de lejos"),
    "los vértices, todos de una punta": (apinados, "mm de su pieza|le faltan vértices que sí caben"),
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
                self.assertEqual("no_cuadra", e.exception.codigo)


if __name__ == "__main__":
    unittest.main()
