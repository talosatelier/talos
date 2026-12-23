"""El juez del USD: un `robot.usdc` bueno, roto de una en una, y lo que dice de cada rotura. Están las 27 con que se probaron los
simuladores (que, sin este juez, cargan casi todas sin decir nada) y las que se le ocurren a uno mirando el formato.

El conjunto es la pata de dos servos con la gravedad torcida: ningún eje cae sobre los de coordenadas, y un cuaternión escrito en
otro orden o del revés se nota."""

from __future__ import annotations

import json
import math
import shutil
import tempfile
import unittest
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest import mock

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, Vt
from pxr import UsdPhysics as P
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.comun.ficha import _solido_de_forma, colocar
from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import juez, juez_usd
from talos_trabajadores.exportar.juez import MUESTRA, _matriz, matriz_del_giro

from ._comun import CONJUNTO, ConProyecto, cambiado


# ---- para romper ---------------------------------------------------------------------------------------------------
def de(s, tipo) -> list:
    return [p for p in s.Traverse() if p.IsA(tipo)]


def con(s, api) -> list:
    return [p for p in s.Traverse() if p.HasAPI(api)]


def junta(s):
    return next(p for p in de(s, P.RevoluteJoint) if p.GetName() == "rodilla")


def cuerpo(s, nombre="tibia"):
    return s.GetDefaultPrim().GetChild(nombre)


def forma(s, ruta):
    return s.GetPrimAtPath(s.GetDefaultPrim().GetPath().AppendPath(ruta))


def pon(p, atributo, v):
    a = p.GetAttribute(atributo)
    assert a.HasAuthoredValue(), atributo
    assert a.Set(v)


def por(p, atributo, k):
    pon(p, atributo, p.GetAttribute(atributo).Get() * k)


def mas(p, atributo, v):
    pon(p, atributo, p.GetAttribute(atributo).Get() + v)


def fuera(p, *atributos):
    for a in atributos:
        assert p.RemoveProperty(a), a


def motor(atributo) -> str:
    return "drive:angular:physics:" + atributo


def cuaternion(s, como):
    p = cuerpo(s)
    q = p.GetAttribute("physics:principalAxes").Get()
    pon(p, "physics:principalAxes", Gf.Quatf(*como(q.GetReal(), *q.GetImaginary())))


def cambiar_lados(s):
    j = P.Joint(junta(s))
    a, b = j.GetBody0Rel().GetTargets(), j.GetBody1Rel().GetTargets()
    j.GetBody0Rel().SetTargets(b)
    j.GetBody1Rel().SetTargets(a)


def longitudes(s, k):
    """Todas las longitudes por `k`, como quien escribe en centímetros."""
    for p in s.Traverse():
        for a in p.GetAttributes():
            n = a.GetName()
            if a.HasAuthoredValue() and (n in ("points", "radius", "height", "xformOp:translate", "xformOp:scale",
                                               "physics:centerOfMass", "physics:localPos0", "physics:localPos1")
                                         or n == "extent" and not p.IsA(UsdGeom.Cube)):
                v = a.Get()
                a.Set(type(v)([x * k for x in v]) if hasattr(v, "__len__") else v * k)


def llevar(s, origen, destino):
    """Copia `origen` a `destino` y lo quita de donde estaba, con lo que apuntaba a él."""
    capa = s.GetRootLayer()
    assert Sdf.CopySpec(capa, origen, capa, destino)
    s.RemovePrim(origen)
    for p in s.Traverse():
        for r in p.GetAuthoredRelationships():
            r.SetTargets([t.ReplacePrefix(origen, destino) for t in r.GetTargets()])


def otro_cuerpo(s, nombre="otro"):
    p = UsdGeom.Xform.Define(s, "/pata_dos_servos/otro").GetPrim()
    p.SetDisplayName(nombre)
    P.RigidBodyAPI.Apply(p)


def anidar(s):
    tibia, muslo = cuerpo(s).GetPath(), cuerpo(s, "muslo").GetPath()
    llevar(s, tibia, muslo.AppendChild("tibia"))


def raiz_en(s, p):
    s.GetDefaultPrim().RemoveAPI(P.ArticulationRootAPI)
    P.ArticulationRootAPI.Apply(p)


def sin_motor(s):
    j = junta(s)
    j.RemoveAPI(P.DriveAPI, "angular")
    fuera(j, *(a for a in j.GetAuthoredPropertyNames() if a.startswith("drive:")))


def girar_marco(s, lado, grados):
    """Gira el marco de la junta alrededor de su propio eje: el eje no cambia, el cero sí."""
    a = f"physics:localRot{lado}"
    q = Gf.Rotation(Gf.Vec3d(0, 0, 1), grados).GetQuat()
    pon(junta(s), a, junta(s).GetAttribute(a).Get() * Gf.Quatf(q))


def sin_caras(s, n):
    """La malla visual de la tibia, sin sus `n` últimas caras."""
    m = UsdGeom.Mesh(forma(s, "tibia/visual/tibia"))
    c, i, nn = (np.array(a.Get()) for a in (m.GetFaceVertexCountsAttr(), m.GetFaceVertexIndicesAttr(), m.GetNormalsAttr()))
    m.GetFaceVertexCountsAttr().Set(Vt.IntArray.FromNumpy(c[:-n]))
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(i[:-3 * n]))
    m.GetNormalsAttr().Set(Vt.Vec3fArray.FromNumpy(nn[:-n]))


def caras(s, de_cuantos=None, indice=None):
    """La malla visual de la tibia, con otros recuentos en sus dos primeras caras o con su último vértice llamado de otra manera."""
    m = UsdGeom.Mesh(forma(s, "tibia/visual/tibia"))
    c, i = np.array(m.GetFaceVertexCountsAttr().Get()), np.array(m.GetFaceVertexIndicesAttr().Get())
    if de_cuantos:
        c[:2] = de_cuantos
    if indice is not None:
        i[i == i.max()] = indice(i.max())
    m.GetFaceVertexCountsAttr().Set(Vt.IntArray.FromNumpy(c))
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(i))


def esconder(s, ruta):
    UsdGeom.Imageable(forma(s, ruta)).CreateVisibilityAttr("invisible")


def mover_malla(s, ruta, d):
    m = UsdGeom.Mesh(forma(s, ruta))
    m.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(np.array(m.GetPointsAttr().Get()) + np.array(d, dtype="f4")))
    m.GetExtentAttr().Set(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))


def del_reves(s):
    m = UsdGeom.Mesh(forma(s, "tibia/choque/tibia"))
    i = np.array(m.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)[:, ::-1]
    m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(i.reshape(-1).copy()))


def las_dos_mallas(s, cambiar):
    """La malla de la tibia que se ve y la que choca, cambiadas igual por `cambiar(puntos, caras)` → (puntos, caras)."""
    for donde in ("visual", "choque"):
        m = UsdGeom.Mesh(forma(s, f"tibia/{donde}/tibia"))
        p, i = np.array(m.GetPointsAttr().Get()), np.array(m.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)
        q, j = cambiar(p.copy(), i.copy())
        m.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(np.asarray(q, dtype="f4")))
        m.GetFaceVertexIndicesAttr().Set(Vt.IntArray.FromNumpy(np.asarray(j, dtype="i4").reshape(-1)))
        m.GetFaceVertexCountsAttr().Set(Vt.IntArray(len(j), 3))
        m.GetExtentAttr().Set(UsdGeom.PointBased.ComputeExtent(m.GetPointsAttr().Get()))


def un_vertice(d):
    """Mete `d` (m) hacia dentro un vértice que no está entre los que se miden contra la superficie ni en ningún pico: ni la caja
    ni la envolvente cambian."""
    def cambiar(p, i):
        fuera = {*np.linspace(0, len(p) - 1, MUESTRA).astype(int), *ConvexHull(p * 1000).vertices}
        k = next(k for k in range(len(p)) if k not in fuera)
        hacia = p.mean(axis=0) - p[k]
        p[k] += d * hacia / np.linalg.norm(hacia)
        return p, i
    return cambiar


def fundir(p, i):
    """Un vértice, llevado al más cercano de los que comparten cara con él: los que quedan están todos en su sitio."""
    lados = i[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    a, b = lados[np.argmin(np.linalg.norm(p[lados[:, 0]] - p[lados[:, 1]], axis=1))]
    i = np.where(i == a, b, i)
    return np.delete(p, a, axis=0), i - (i > a)


def cara_repetida(p, i):
    """La cara más pequeña, cambiada por otra repetida: las mismas caras y casi el mismo volumen, con un agujero."""
    lados = p[i].astype(float)
    a, b = np.argsort(np.linalg.norm(np.cross(lados[:, 1] - lados[:, 0], lados[:, 2] - lados[:, 0]), axis=1))[:2]
    i[a] = i[b]
    return p, i


def cosa(s, ruta):
    """La de esa ruta dentro del robot; sin ninguna, el robot; y si empieza por «/», desde la raíz."""
    return s.GetPrimAtPath(ruta) if ruta.startswith("/") else forma(s, ruta) if ruta else s.GetDefaultPrim()


def ladear(s, grados):
    """Ladea el eje de la rodilla, por sus dos lados."""
    for k in "01":
        a = f"physics:localRot{k}"
        q = Gf.Quatd(junta(s).GetAttribute(a).Get()) * Gf.Rotation(Gf.Vec3d(1, 0, 0), grados).GetQuat()
        pon(junta(s), a, Gf.Quatf(q.GetNormalized()))


def variante(s):
    v = cuerpo(s).GetVariantSets().AddVariantSet("peso")
    v.AddVariant("otro")
    v.SetVariantSelection("otro")


def filtrar(s, ruta, otra):
    """Un filtro de más, de `ruta` a `otra`."""
    P.FilteredPairsAPI.Apply(forma(s, ruta)).CreateFilteredPairsRel().AddTarget(forma(s, otra).GetPath())


def un_filtro_menos(s):
    r = P.FilteredPairsAPI(forma(s, "cadera/choque/cadera")).GetFilteredPairsRel()
    assert len(r.GetTargets()) > 1
    r.SetTargets(r.GetTargets()[1:])


def quitar_unidades(s, *cuales):
    for k in cuales:
        assert s.GetRootLayer().pseudoRoot.HasInfo(k)
        s.GetRootLayer().pseudoRoot.ClearInfo(k)


NAN = float("nan")
CUBO, CILINDRO = "muslo/visual/servo_rodilla_cuerpo_0", "tibia/choque/servo_rodilla_salida_1"

# qué se rompe: (cómo, lo que tiene que decir el juez)
DE_LOS_SIMULADORES = {
    "masa ×1000": (lambda s: por(cuerpo(s), "physics:mass", 1000), "tibia pesa"),
    "inercia en g·mm²": (lambda s: por(cuerpo(s), "physics:diagonalInertia", 1e9), "la inercia de tibia"),
    "sin inercia": (lambda s: fuera(cuerpo(s), "physics:diagonalInertia", "physics:principalAxes"),
                    "tibia le falta physics:diagonalInertia"),
    "ejes principales escritos (x, y, z, w)": (lambda s: cuaternion(s, lambda w, x, y, z: (x, y, z, w)), "la inercia de tibia"),
    "ejes principales del revés": (lambda s: cuaternion(s, lambda w, x, y, z: (w, -x, -y, -z)), "la inercia de tibia"),
    "límites en radianes": (lambda s: [por(junta(s), f"physics:{a}Limit", math.pi / 180) for a in ("lower", "upper")],
                            "los límites de rodilla"),
    "límites cambiados": (lambda s: [pon(junta(s), "physics:lowerLimit", 90.0), pon(junta(s), "physics:upperLimit", -90.0)],
                          "los límites de rodilla"),
    "un solo límite": (lambda s: fuera(junta(s), "physics:upperLimit"), "rodilla le falta physics:upperLimit"),
    "rigidez en N·m/rad": (lambda s: por(junta(s), motor("stiffness"), 180 / math.pi), "la rigidez de rodilla"),
    "sin motor": (sin_motor, "rodilla le falta PhysicsDriveAPI:angular"),
    "sin par máximo": (lambda s: fuera(junta(s), motor("maxForce")), "rodilla le falta drive:angular:physics:maxForce"),
    "motor de aceleración": (lambda s: pon(junta(s), motor("type"), "acceleration"), "el motor de rodilla"),
    "junta con los cuerpos cambiados": (cambiar_lados, "rodilla no une muslo con tibia"),
    "un marco corrido 1 cm": (lambda s: mas(junta(s), "physics:localPos1", Gf.Vec3f(.01, 0, 0)), "rodilla no pasa por su punto"),
    "eje X sin tocar el marco": (lambda s: pon(junta(s), "physics:axis", "X"), "rodilla no gira en su eje"),
    "centímetros diciendo metros": (lambda s: longitudes(s, 100), "centro de masas"),
    "centímetros, y dicho": (lambda s: (longitudes(s, 100), UsdGeom.SetStageMetersPerUnit(s, .01)), "no va en metros"),
    "sin unidades ni eje vertical": (lambda s: quitar_unidades(s, "metersPerUnit", "upAxis"), "no va en metros"),
    "sin escena": (lambda s: s.RemovePrim(de(s, P.Scene)[0].GetPath()), "falta escena"),
    "base suelta": (lambda s: s.RemovePrim(de(s, P.FixedJoint)[0].GetPath()), "las juntas"),
    "articulación en el cuerpo de la base": (lambda s: raiz_en(s, cuerpo(s, "cadera")), "le falta PhysicsArticulationRootAPI"),
    "sin articulación": (lambda s: s.GetDefaultPrim().RemoveAPI(P.ArticulationRootAPI), "le falta PhysicsArticulationRootAPI"),
    "un cuerpo dentro de otro": (anidar, "falta tibia"),
    "lo que se ve, chocando": (lambda s: P.CollisionAPI.Apply(forma(s, CUBO)), "servo_rodilla.cuerpo.0 le sobra PhysicsCollisionAPI"),
    "malla de choque sin decir cómo": (lambda s: fuera(forma(s, "tibia/choque/tibia"), "physics:approximation"),
                                       "tibia le falta physics:approximation"),
    "escala 1000 en un cuerpo": (lambda s: UsdGeom.Xformable(cuerpo(s)).AddScaleOp().Set(Gf.Vec3f(1000)),
                                 "tibia le sobra xformOp"),
    "sin pares filtrados": (lambda s: [(p.RemoveAPI(P.FilteredPairsAPI), fuera(p, "physics:filteredPairs"))
                                       for p in con(s, P.FilteredPairsAPI)], "le falta PhysicsFilteredPairsAPI"),
}
DE_OTRAS_CAUSAS = {
    # unidades y raíz
    "sin eje vertical": (lambda s: quitar_unidades(s, "upAxis"), "su vertical no es Z"),
    "kilos que son gramos": (lambda s: P.SetStageKilogramsPerUnit(s, 0.001), "no va en kilos"),
    "sin robot de serie": (lambda s: s.ClearDefaultPrim(), "no dice cuál es el robot"),
    "el robot movido": (lambda s: UsdGeom.Xformable(s.GetDefaultPrim()).AddTranslateOp().Set(Gf.Vec3d(0, 0, 1)), "le sobra xformOp"),
    # cuerpos
    "una masa que no es un número": (lambda s: pon(cuerpo(s), "physics:mass", NAN), "tibia pesa nan"),
    "una millonésima de más": (lambda s: por(cuerpo(s), "physics:mass", 1.000001), "tibia pesa"),
    "un centro a una milésima de milímetro": (lambda s: mas(cuerpo(s), "physics:centerOfMass", Gf.Vec3f(1e-6, 0, 0)),
                                              "centro de masas de tibia"),
    "un cuerpo apagado": (lambda s: P.RigidBodyAPI(cuerpo(s)).CreateRigidBodyEnabledAttr(False),
                          "tibia le sobra physics:rigidBodyEnabled"),
    "un cuerpo de más": (otro_cuerpo, "sobra otro"),
    "dos cuerpos con el mismo nombre": (lambda s: otro_cuerpo(s, "tibia"), "dos cosas con el mismo nombre"),
    "unos ejes que no son un giro": (lambda s: cuaternion(s, lambda *q: [2 * x for x in q]), "un cuaternión que no es un giro"),
    "un cuerpo con otro nombre": (lambda s: cuerpo(s).SetDisplayName("otra"), "falta tibia"),
    "un cuerpo que ya no es rígido": (lambda s: cuerpo(s).RemoveAPI(P.RigidBodyAPI), "tibia le falta PhysicsRigidBodyAPI"),
    # juntas
    "un marco girado sobre su eje": (lambda s: girar_marco(s, 1, 5), "el cero de rodilla"),
    "los dos marcos corridos a la vez": (lambda s: [mas(junta(s), f"physics:localPos{k}", Gf.Vec3f(0, .001, 0)) for k in "01"],
                                         "rodilla no pasa por su punto"),
    "un marco escrito (x, y, z, w)": (lambda s: [pon(junta(s), f"physics:localRot{k}", Gf.Quatf(*(lambda q: (
        *q.GetImaginary(), q.GetReal()))(junta(s).GetAttribute(f"physics:localRot{k}").Get()))) for k in "01"],
        "rodilla no gira en su eje"),
    "la base unida a otro cuerpo": (lambda s: P.Joint(de(s, P.FixedJoint)[0]).GetBody1Rel().SetTargets([cuerpo(s).GetPath()]),
                                    "la junta fija no sujeta cadera"),
    "la base corrida": (lambda s: mas(de(s, P.FixedJoint)[0], "physics:localPos0", Gf.Vec3f(0, 0, .01)), "la junta fija"),
    "una junta apagada": (lambda s: P.Joint(junta(s)).CreateJointEnabledAttr(False), "rodilla le sobra physics:jointEnabled"),
    "una junta fuera de la articulación": (lambda s: P.Joint(junta(s)).CreateExcludeFromArticulationAttr(True), "le sobra"),
    "una junta de más": (lambda s: P.FixedJoint.Define(s, "/pata_dos_servos/juntas/otra"), "las juntas"),
    "la base fuera de la articulación": (lambda s: P.Joint(de(s, P.FixedJoint)[0]).CreateExcludeFromArticulationAttr(True),
                                         "le sobra physics:excludeFromArticulation"),
    "las juntas en otra carpeta": (lambda s: llevar(s, Sdf.Path("/pata_dos_servos/juntas"), Sdf.Path("/pata_dos_servos/otra")),
                                   "sobra /pata_dos_servos/otra"),
    "la carpeta de las juntas escondida": (lambda s: esconder(s, "juntas"), "juntas le sobra visibility"),
    "una consigna": (lambda s: pon(junta(s), motor("targetPosition"), 10.0), "el motor de rodilla"),
    "amortiguación inventada": (lambda s: pon(junta(s), motor("damping"), 0.01), "el motor de rodilla"),
    "la mitad de par": (lambda s: por(junta(s), motor("maxForce"), 0.5), "el par máximo de rodilla"),
    # formas
    "una caja movida": (lambda s: mas(forma(s, CUBO), "xformOp:translate", Gf.Vec3d(1e-6, 0, 0)), "servo_rodilla.cuerpo.0"),
    "una caja más grande": (lambda s: por(forma(s, CUBO), "xformOp:scale", 1.0001), "servo_rodilla.cuerpo.0"),
    "una caja del doble": (lambda s: pon(forma(s, CUBO), "size", 4.0), "servo_rodilla.cuerpo.0"),
    "una caja sin girar": (lambda s: pon(forma(s, CUBO), "xformOp:orient", Gf.Quatf(1)), "servo_rodilla.cuerpo.0"),
    "un cilindro con el diámetro por radio": (lambda s: por(forma(s, CILINDRO), "radius", 2), "servo_rodilla.salida.1"),
    "un cilindro tumbado": (lambda s: pon(forma(s, CILINDRO), "axis", "X"), "servo_rodilla.salida.1"),
    "un cilindro que era una caja": (lambda s: s.DefinePrim(forma(s, CILINDRO).GetPath(), "Cube"), "servo_rodilla.salida.1"),
    "la carga movida": (lambda s: mas(forma(s, "tibia/visual/carga_pie"), "xformOp:translate", Gf.Vec3d(0, 1e-6, 0)), "carga.pie"),
    "la carga chocando": (lambda s: llevar(s, forma(s, "tibia/visual/carga_pie").GetPath(), Sdf.Path(
        "/pata_dos_servos/tibia/choque/carga_pie")), "falta carga.pie"),
    "una forma de menos": (lambda s: s.RemovePrim(forma(s, CILINDRO).GetPath()), "falta servo_rodilla.salida.1"),
    "una forma en otro cuerpo": (lambda s: llevar(s, forma(s, CILINDRO).GetPath(), Sdf.Path(
        "/pata_dos_servos/muslo/choque/servo_rodilla_salida_1")), "sobra servo_rodilla.salida.1"),
    "una forma que choca apagada": (lambda s: P.CollisionAPI(forma(s, CILINDRO)).CreateCollisionEnabledAttr(False),
                                    "servo_rodilla.salida.1 le sobra physics:collisionEnabled"),
    "lo de chocar, a la vista": (lambda s: pon(forma(s, CILINDRO), "purpose", "default"), "servo_rodilla.salida.1"),
    "los huecos de la caja escondidos": (lambda s: pon(forma(s, CUBO), "extent", [Gf.Vec3f(0), Gf.Vec3f(1)]), "la caja escrita"),
    "lo que se ve, escondido": (lambda s: esconder(s, "tibia/visual"), "visual le sobra visibility"),
    "una malla que se suaviza": (lambda s: pon(forma(s, "tibia/visual/tibia"), "subdivisionScheme", "catmullClark"), "tal cual"),
    "una malla a izquierdas": (lambda s: pon(forma(s, "tibia/visual/tibia"), "orientation", "leftHanded"), "tal cual"),
    "una malla con una cara de cuatro lados": (lambda s: caras(s, de_cuantos=(2, 4)), "no es de triángulos"),
    "un vértice contado desde el final": (lambda s: caras(s, indice=lambda n: -1), "no es de triángulos"),
    "un vértice que no está": (lambda s: caras(s, indice=lambda n: n + 1), "no es de triángulos"),
    "la caja de una malla, mal": (lambda s: pon(forma(s, "tibia/visual/tibia"), "extent", [Gf.Vec3f(0), Gf.Vec3f(1)]),
                                  "la caja escrita de tibia"),
    "una malla con descomposición": (lambda s: pon(forma(s, "tibia/choque/tibia"), "physics:approximation", "convexDecomposition"),
                                     "cómo choca tibia"),
    "una malla en milímetros": (lambda s: [pon(forma(s, "tibia/visual/tibia"), a, type(v)([x * 1000 for x in v])) for a in (
        "points", "extent") for v in [forma(s, "tibia/visual/tibia").GetAttribute(a).Get()]], "la malla de tibia no es"),
    "la malla de choque movida": (lambda s: mover_malla(s, "tibia/choque/tibia", (0, 1e-4, 0)), "la malla de tibia no es"),
    "una malla sin una cara": (lambda s: sin_caras(s, 1), "la malla de tibia no cierra"),
    "una malla del revés": (del_reves, "la malla de tibia no es"),
    "un vértice corrido una milésima de milímetro": (lambda s: las_dos_mallas(s, un_vertice(1e-6)),
                                                     "la malla de tibia no es la que da OCCT"),
    "un vértice corrido 2 mm": (lambda s: las_dos_mallas(s, un_vertice(2e-3)), "la malla de tibia no es la que da OCCT"),
    "un vértice de menos": (lambda s: las_dos_mallas(s, fundir), "la malla de tibia no es la que da OCCT"),
    "un punto suelto, lejos": (lambda s: las_dos_mallas(s, lambda p, i: (np.vstack([p, [[1, 1, 1]]]), i)),
                               "puntos que no usa ninguna cara"),
    "un punto suelto, encima de otro": (lambda s: las_dos_mallas(s, lambda p, i: (np.vstack([p, p[:1]]), i)),
                                        "puntos que no usa ninguna cara"),
    "una cara cambiada por otra repetida": (lambda s: las_dos_mallas(s, cara_repetida), "la malla de tibia no cierra"),
    "una cara de más, por los dos lados": (lambda s: las_dos_mallas(s, lambda p, i: (p, np.vstack([i, i[:1], i[:1, ::-1]]))),
                                           "la malla de tibia no cierra"),
    # pares que no chocan
    "un par filtrado de más": (lambda s: P.FilteredPairsAPI(cuerpo(s, "cadera")).GetFilteredPairsRel().AddTarget(
        cuerpo(s).GetPath()), "los pares que no chocan"),
    "un par sin filtrar en sus formas": (lambda s: [(p.RemoveAPI(P.FilteredPairsAPI), fuera(p, "physics:filteredPairs"))
                                                    for p in con(s, P.FilteredPairsAPI) if p.HasAPI(P.CollisionAPI)],
                                         "le falta PhysicsFilteredPairsAPI"),
    "una forma sin filtrar con una del otro cuerpo": (un_filtro_menos, "los pares que no chocan"),
    "una forma filtrada con una de un cuerpo que sí choca": (lambda s: filtrar(s, "cadera/choque/cadera", "tibia/choque/tibia"),
                                                             "los pares que no chocan"),
    "una forma filtrada con el cuerpo entero": (lambda s: filtrar(s, "cadera/choque/cadera", "tibia"), "los pares que no chocan"),
    "un filtro en una forma que no lo lleva": (lambda s: filtrar(s, "tibia/choque/tibia", "cadera/choque/cadera"),
                                               "tibia le sobra PhysicsFilteredPairsAPI"),
    # gravedad
    "otra gravedad": (lambda s: pon(de(s, P.Scene)[0], "physics:gravityMagnitude", 9.81), "la gravedad"),
    "la gravedad en Y": (lambda s: pon(de(s, P.Scene)[0], "physics:gravityDirection", Gf.Vec3f(0, -1, 0)), "la gravedad"),
    "la gravedad de serie": (lambda s: fuera(de(s, P.Scene)[0], "physics:gravityMagnitude"), "le falta physics:gravityMagnitude"),
    "dos escenas": (lambda s: P.Scene.Define(s, "/otra"), "sobra otra"),
}
# lo que está escrito y OpenUSD no lee, o lee de otra manera, sin que falte ni sobre ningún atributo
COSAS = {"el robot": "", "la escena": "/escena", "la rodilla": "juntas/rodilla", "la junta fija": "juntas/base_fija",
         "la tibia": "tibia", "una forma que choca": "tibia/choque/tibia", "una que se ve": "tibia/visual/tibia"}
SIN_QUE_SE_VEA = {
    **{f"{que}: apagado": (lambda s, x=x: cosa(s, x).SetActive(False), "le sobra active") for que, x in COSAS.items()},
    **{f"{que}: {como.displayName}": (lambda s, x=x, como=como: cosa(s, x).SetSpecifier(como), "no está definido")
       for que, x in COSAS.items() for como in (Sdf.SpecifierOver, Sdf.SpecifierClass)},
    "una capa de debajo que no está": (lambda s: s.GetRootLayer().subLayerPaths.append("./no_esta.usda"), "a / le sobra subLayer"),
    "una referencia que no está": (lambda s: cuerpo(s).GetReferences().AddReference("./no_esta.usda", "/x"),
                                   "tibia le sobra references"),
    "una carga aplazada": (lambda s: cuerpo(s).GetPayloads().AddPayload("./no_esta.usda", "/x"), "tibia le sobra payload"),
    "algo heredado": (lambda s: cuerpo(s).GetInherits().AddInherit("/x"), "tibia le sobra inheritPaths"),
    "una variante": (variante, "sobra /pata_dos_servos/tibia{peso="),
    "una variante sin elegir": (lambda s: Sdf.CreatePrimInLayer(
        s.GetRootLayer(), cuerpo(s).GetPath().AppendVariantSelection("peso", "otro")), "sobra /pata_dos_servos/tibia{peso="),
    "la tibia instanciable": (lambda s: cuerpo(s).SetInstanceable(True), "tibia le sobra instanceable"),
    "otra masa en el tiempo 0": (lambda s: cuerpo(s).GetAttribute("physics:mass").Set(7.0, 0.0),
                                 "physics:mass le sobra timeSamples"),
    "un límite tomado de otro": (lambda s: junta(s).GetAttribute("physics:upperLimit").AddConnection(
        junta(s).GetAttribute("physics:lowerLimit").GetPath()), "physics:upperLimit le sobra connectionPaths"),
    "una caja que no se mueve con el robot": (lambda s: UsdGeom.Xformable(forma(s, CUBO)).SetResetXformStack(True),
                                              "servo_rodilla.cuerpo.0 no se coloca"),
    "una nota": (lambda s: cuerpo(s).SetCustomDataByKey("nota", "x"), "tibia le sobra customData"),
    "sin decir que es un componente": (lambda s: s.GetDefaultPrim().ClearMetadata("kind"), "no es un componente"),
}


# cada margen del juez, pasado por poco: con uno cuatro o cinco veces mayor, pasarían
POR_POCO = {
    # REDONDEO es dos redondeos; esta, a cinco
    "una masa, un poco más": (lambda s, r: pon(cuerpo(s), "physics:mass", float(np.float32(r.cuerpos["tibia"].inercia[0] * (
        1 + 5 * 2.0 ** -24)))), "tibia pesa"),
    "un centro a dos cienmilésimas de milímetro": (lambda s, r: mas(cuerpo(s), "physics:centerOfMass", Gf.Vec3f(2e-8, 2e-8, 2e-8)),
                                                   "centro de masas de tibia"),
    "una inercia, a una cienmilésima": (lambda s, r: por(cuerpo(s), "physics:diagonalInertia", 1 + 1e-5), "la inercia de tibia"),
    "un eje ladeado 5 millonésimas de radián": (lambda s, r: ladear(s, math.degrees(5e-6)), "rodilla no gira en su eje"),
    "un cero girado 5 millonésimas de radián": (lambda s, r: girar_marco(s, 1, math.degrees(5e-6)), "el cero de rodilla"),
    "una junta corrida 0,3 µm": (lambda s, r: [mas(junta(s), f"physics:localPos{k}", Gf.Vec3f(3e-7, 0, 0)) for k in "01"],
                                 "rodilla no pasa por su punto"),
    "una caja corrida 0,15 µm": (lambda s, r: mas(forma(s, CUBO), "xformOp:translate", Gf.Vec3d(1.5e-7, 0, 0)),
                                 "servo_rodilla.cuerpo.0 no está donde"),
}


class ConUnoBueno(ConProyecto):
    OPCIONES: dict = {}                                            # las de `hacer`, además del formato

    @staticmethod
    def ficheros() -> dict:
        raise NotImplementedError

    @classmethod
    def setUpClass(cls):
        cls.donde = Path(tempfile.mkdtemp(prefix="juez_usd_"))
        cls.addClassCleanup(shutil.rmtree, cls.donde, True)
        cls.bueno = cls.donde / "bueno.usdc"
        juzgar = juez_usd.juzgar

        def apuntar(camino, r, o, hechas, *suelta):
            shutil.copyfile(camino, cls.bueno)
            # la orden borra su copia del proyecto al acabar, y el juez lee otra vez los STEP
            suyos = {ruta: replace(e, camino=shutil.copyfile(e.camino, cls.donde / f"{n}.step"))
                     for n, (ruta, e) in enumerate(o.solidos.items())}
            cls.resto = r, replace(o, solidos=suyos), hechas, *suelta
            return juzgar(camino, r, o, hechas, *suelta)
        p = cls.donde / "proyecto"
        cls("poner").poner(cls.ficheros(), p)
        with mock.patch.object(juez_usd, "juzgar", apuntar), mock.patch.object(X, "decir", lambda x: None), \
                mock.patch.object(X.D, "ya_no_se_para", lambda: None):
            X.hacer(str(p), "conjunto", False, "usd", **cls.OPCIONES)

    def juzgar(self, camino: Path):
        juez_usd.juzgar(camino, *self.resto)

    def roto(self, romper) -> Path:
        s = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(self.bueno)))
        antes = s.GetRootLayer().ExportToString()
        romper(s)
        self.assertNotEqual(antes, s.GetRootLayer().ExportToString(), "no se ha roto nada")
        camino = self.donde / "roto.usdc"
        self.assertTrue(s.GetRootLayer().Export(str(camino)))
        return camino

    def cazarlas(self, roturas: dict):
        for que, (romper, dice) in roturas.items():
            with self.subTest(que):
                camino = self.roto(romper)
                with self.assertRaises(Fallo) as e:
                    self.juzgar(camino)
                self.assertEqual("no_cuadra", e.exception.codigo)
                self.assertIn(dice, e.exception.texto)


class Juez(ConUnoBueno):
    @staticmethod
    def ficheros() -> dict:
        return cambiado("pata", lambda c: c.update(gravedad=[1, -2, 0.5]))

    def test_el_bueno_pasa_aunque_se_vuelva_a_escribir(self):
        self.juzgar(self.bueno)
        s = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(self.bueno)))
        otra = self.donde / "otra.usdc"
        s.GetRootLayer().Export(str(otra))
        self.juzgar(otra)

    def test_los_vertices_de_una_malla_se_miran_en_los_dos_sentidos(self):
        """Uno de más no llega aquí desde un USD, porque antes se ve que no lo usa ninguna cara; pero quien compara no lo sabe."""
        r, o, hechas = self.resto
        m = juez.piezas(o, hechas)["tibia"]
        suyos = juez._nodos(o.S, colocar(m.solido, {"posicion_mm": [0, 0, 0], "giro": r.giro}), m.tolerancia_mm, m.angulo_rad)
        caras = np.zeros((m.triangulos, 3), int)
        juez.es_la_de_occt(o.S, m, r.giro, suyos, caras)
        sin_uno = suyos[np.linalg.norm(suyos - suyos[0], axis=1) > 1e-6]                         # cada cara tiene el suyo
        for que, hay in (("de más", np.vstack([suyos, suyos.mean(axis=0)])), ("de menos", sin_uno)):
            with self.subTest(que), self.assertRaisesRegex(Fallo, "la malla de tibia no es la que da OCCT"):
                juez.es_la_de_occt(o.S, m, r.giro, hay, caras)

    def test_caza_las_27_roturas_de_los_simuladores(self):
        self.assertEqual(27, len(DE_LOS_SIMULADORES))
        self.cazarlas(DE_LOS_SIMULADORES)

    def test_caza_las_demas(self):
        self.cazarlas(DE_OTRAS_CAUSAS)

    def test_caza_lo_que_openusd_no_lee_o_lee_de_otra_manera(self):
        self.cazarlas(SIN_QUE_SE_VEA)

    def test_cada_margen_es_el_que_hace_falta_y_no_mas(self):
        r = self.resto[0]
        self.cazarlas({que: (lambda s, romper=romper: romper(s, r), dice) for que, (romper, dice) in POR_POCO.items()})

    def test_unos_limites_que_no_dejan_girar_aunque_sean_los_del_robot(self):
        # con [0, 0] Newton 1.0.0 no arranca, Isaac Sim 5.1 la deja fija y MuJoCo la deja dar vueltas
        r, *resto = self.resto
        for limites in ((0, 0), (0.5, 0.5), (1, -1), (NAN, NAN)):
            with self.subTest(limites):
                de_la_junta = replace(r.cuerpos["tibia"].junta, limites=limites)
                malo = replace(r, cuerpos={**r.cuerpos, "tibia": replace(r.cuerpos["tibia"], junta=de_la_junta)})
                camino = self.roto(lambda s: [pon(junta(s), f"physics:{a}Limit", math.degrees(x))
                                              for a, x in zip(("lower", "upper"), limites)])
                with self.assertRaisesRegex(Fallo, "los límites de rodilla no la dejan girar"):
                    juez_usd.juzgar(camino, malo, *resto)

    def test_una_pieza_corrida_en_su_malla_y_en_lo_que_dice_quien_malla(self):
        r, o, hechas = self.resto
        corrida = {**hechas, "tibia": replace(hechas["tibia"], solido=colocar(
            hechas["tibia"].solido, {"posicion_mm": [5, 0, 0], "giro": {"eje": [0, 0, 1], "grados": 0}}))}
        d = matriz_del_giro(r.giro) @ [0.005, 0, 0]
        camino = self.roto(lambda s: [mover_malla(s, f"tibia/{donde}/tibia", d) for donde in ("visual", "choque")])
        with self.assertRaisesRegex(Fallo, "la malla de tibia no es la de su pieza"):
            juez_usd.juzgar(camino, r, o, corrida)

    def test_lee_el_disco_y_no_lo_que_usd_tenga_abierto(self):
        camino = self.donde / "mismo.usdc"
        shutil.copyfile(self.bueno, camino)
        abierta = Usd.Stage.Open(str(camino))                        # USD guarda por su ruta lo que abre
        self.juzgar(camino)
        shutil.copyfile(self.roto(DE_LOS_SIMULADORES["masa ×1000"][0]), camino.with_suffix(".nueva"))
        camino.with_suffix(".nueva").replace(camino)
        self.assertLess(cuerpo(abierta).GetAttribute("physics:mass").Get(), 1)
        with self.assertRaisesRegex(Fallo, "tibia pesa"):
            self.juzgar(camino)

    def test_un_fichero_que_no_se_abre(self):
        for datos in (b"", b"PXR-USDC", self.bueno.read_bytes()[:-2000]):
            with self.subTest(len(datos)):
                (self.donde / "malo.usdc").write_bytes(datos)
                with self.assertRaises(Fallo) as e:
                    self.juzgar(self.donde / "malo.usdc")
                self.assertEqual("modelo_no_carga", e.exception.codigo)


def girar_componentes(c, grados=30):
    """Gira los componentes de la rodilla alrededor del eje de su junta: siguen alineados con ella."""
    j = c["juntas"][0]["eje"]
    eje, punto = np.array(j["direccion"], float) / np.linalg.norm(j["direccion"]), np.array(j["punto_mm"], float)
    q = Rotation.from_rotvec(np.radians(grados) * eje)
    for k in (comp["colocacion"] for comp in c["componentes"]):
        g = k.get("giro") or {"eje": [0, 0, 1], "grados": 0}
        r = (q * Rotation.from_rotvec(np.radians(g["grados"]) * np.array(g["eje"], float) / np.linalg.norm(g["eje"]))).as_rotvec()
        k["posicion_mm"] = (q.apply(np.array(k["posicion_mm"], float) - punto) + punto).tolist()
        k["giro"] = {"eje": (r / np.linalg.norm(r)).tolist(), "grados": float(np.degrees(np.linalg.norm(r)))}


class ConElServoLadeado(ConUnoBueno):
    """El USD y el robot del que sale, mal los dos y de la misma manera: solo lo dice el sólido de la ficha."""

    @staticmethod
    def ficheros() -> dict:
        return cambiado("rodilla", girar_componentes)

    def mal_en_los_dos(self, nombre: str, cambiar) -> tuple:
        """`cambiar(forma)` en el robot, y lo mismo escrito en el USD. → (camino, robot)"""
        r = self.resto[0]
        r = replace(r, cuerpos={n: replace(cu, formas=[replace(f) for f in cu.formas]) for n, cu in r.cuerpos.items()})
        [(cuerpo, f)] = [(cu.nombre, f) for cu in r.cuerpos.values() for f in cu.formas if f.nombre == nombre]
        cambiar(f)

        def romper(s):
            for donde in ("visual", "choque"):
                p = forma(s, f"{cuerpo}/{donde}/{nombre.replace('.', '_')}")
                pon(p, "xformOp:translate", Gf.Vec3d(*map(float, f.centro)))
                pon(p, "xformOp:orient", Gf.Quatf(*map(float, f.giro)))
        return self.roto(romper), r

    def test_una_caja_cambiada_por_su_espejo(self):
        nombre, (bueno, *resto) = "servo_rodilla.cuerpo.0", self.resto
        [f] = [f for cu in bueno.cuerpos.values() for f in cu.formas if f.nombre == nombre]
        del_conjunto = matriz_del_giro(bueno.giro).T
        eje = np.array(json.loads(self.ficheros()[CONJUNTO])["juntas"][0]["eje"]["direccion"], float)
        eje = matriz_del_giro(bueno.giro) @ eje / np.linalg.norm(eje)

        def al_reves(f):
            f.giro = tuple(np.roll((Rotation.from_rotvec(np.radians(-60) * eje) * Rotation.from_quat(np.roll(f.giro, -1))).as_quat(), 1))

        def esquinas(f):
            return (f.centro + juez_usd.ESQUINAS * f.medidas @ _matriz(f.giro).T) @ del_conjunto.T * 1000
        camino, malo = self.mal_en_los_dos(nombre, al_reves)
        [g] = [g for cu in malo.cuerpos.values() for g in cu.formas if g.nombre == nombre]
        a, b = esquinas(f), esquinas(g)
        np.testing.assert_allclose([a.min(axis=0), a.max(axis=0)], [b.min(axis=0), b.max(axis=0)], atol=1e-6)      # la misma caja
        self.assertGreater(max(np.linalg.norm(a - p, axis=1).min() for p in b), 10)                                # y está a 1 cm
        with self.assertRaisesRegex(Fallo, "servo_rodilla.cuerpo.0 no es el sólido"):
            juez_usd.juzgar(camino, malo, *resto)

    def test_un_cilindro_ladeado(self):
        def ladear(f):
            f.giro = tuple(np.roll((Rotation.from_quat(np.roll(f.giro, -1)) * Rotation.from_rotvec([0.01, 0, 0])).as_quat(), 1))
        camino, malo = self.mal_en_los_dos("servo_rodilla.salida.1", ladear)
        with self.assertRaisesRegex(Fallo, "servo_rodilla.salida.1 no es el sólido"):
            juez_usd.juzgar(camino, malo, *self.resto[1:])

    def test_un_cilindro_cambiado_por_su_espejo_o_por_otro_del_mismo_volumen(self):
        S, eje = self.resto[1].S, np.array([0, math.sin(math.radians(30)), math.cos(math.radians(30))])
        solido = _solido_de_forma({"tipo": "cilindro", "centro": [1, 2, 3], "eje": eje.tolist(), "radio": 4, "largo": 20})

        def ver(eje, radio, largo, centro=(1, 2, 3)):
            m = np.eye(4)
            m[:3, :3] = Rotation.align_vectors([eje], [[0, 0, 1]])[0].as_matrix().T                                # por filas, como USD
            m[3, :3] = (np.array(centro) + np.array([0, *eje[1:]]) * 10) / 1000
            juez_usd._en_su_solido(S, "x", "cilindro", [radio / 1000, radio / 1000, largo / 2000], m, np.eye(3), solido)
        ver(eje, 4, 20)
        for que, mal in {"el espejo": (eje * [1, -1, 1], 4, 20, np.array([1, 2, 3]) + [0, 10, 0]),
                         "más corto y más ancho": (eje, 5, 12.8), "más ancho": (eje, 4.001, 20),
                         "más estrecho, con los bordes en las tapas del otro": (eje, 3, 20),
                         "corrido una milésima de milímetro": (eje, 4, 20, (1.001, 2, 3))}.items():
            with self.subTest(que), self.assertRaisesRegex(Fallo, "x no es el sólido"):
                ver(*mal)
        caja = _solido_de_forma({"tipo": "caja", "min": [-10, -20, -30], "max": [10, 20, 30]})
        for mm, vale in ((5e-5, True), (2e-4, False)):              # el margen es el de su tamaño, no el de una de metros
            m = np.diag([0.01, 0.02, 0.03, 1])                      # la de un Cube: el lado, 2, y sus semilados en la escala
            m[3, 0] = mm / 1000
            with self.subTest(caja_corrida_mm=mm), nullcontext() if vale else self.assertRaisesRegex(Fallo, "x no es el sólido"):
                juez_usd._en_su_solido(S, "x", "caja", [1, 1, 1], m, np.eye(3), caja)
        en_el_eje, en_la_tapa = np.array([1, 2, 3]) + eje * 10, [1, 2, 3]                       # dentro no es en la superficie
        self.assertAlmostEqual(4, juez_usd._a_la_superficie(S, solido, [en_el_eje, en_la_tapa]))


if __name__ == "__main__":
    unittest.main()
