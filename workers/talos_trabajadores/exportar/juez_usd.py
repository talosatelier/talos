"""El juez de cada `robot.usdc`: lo lee del disco con usd-core y lo compara con el `robot.Robot` del que salió, sin usar nada de
quien lo escribe (`usd.py`), y cada forma, además, con su sólido de OCCT, que lee y coloca `juez.py` y no quien malla. Que las
masas, las juntas y los motores de ese Robot son los de «Se sostiene» lo mira antes `juez.py`, con MuJoCo. Cómo se mueve cada motor
se mira contra su ficha, no contra ese Robot.

Primero, que lo escrito sea lo que se lee: nada apagado, sin definir, con variantes o con otro valor en otro instante, ni nada de
otro fichero. Luego va de arriba abajo y no deja nada sin nombrar: cada cosa tiene que ser del tipo que toca, con los esquemas y
los atributos que tocan, ni uno menos ni uno más. Muchos fallos de un USD son un atributo que falta (el simulador pone otro sin
decirlo) o uno de sobra (una escala, una junta apagada). Después, los números, puestos en el mundo como los pone USD.

Con la base suelta, `r` es el robot de antes de soltarlo: el árbol, el sentido de cada junta, el origen de cada cuerpo y lo que le
falta a cada envolvente se sacan aquí de lo leído, sin mirar cómo los pone libre.py.

No ve lo que valen los colores y las normales, ni lo que dice el comentario de cabecera, ni si un simulador entiende el fichero de
otra manera: eso se probó a mano (README)."""

from __future__ import annotations

import numpy as np
import trimesh
from pxr import Gf, Sdf, Tf, Usd, UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull, QhullError

from ..comun.codigos import Parada
from ..comun.demostracion import Fallo
from ..simula import modelo as MO
from .juez import (BORDES, ESQUINAS, FORMA_MM, MUESTRA, _a_la_superficie, _cierra, _mal, _matriz, es_la_de_occt, matriz_del_giro,
                   motores, piezas, solidos)

# USD guarda casi todo en números de 32 bits, que redondean como mucho a 6e-8 de su valor (2⁻²⁴)
REDONDEO = 2.0 ** -23
PUNTO_M = 1e-7                     # un punto llevado al mundo, además del redondeo de su propio tamaño y del largo de su forma
GIRO = 1e-6                        # un eje o un marco, por componente; y un tensor de inercia, sobre su traza

# Lo que puede llevar escrito cada cosa. Lo demás cambia lo que se lee sin que falte ni sobre ningún atributo: `active`,
# `instanceable`, las variantes, `references`, `payload`, `subLayers`, `timeSamples`…
CAMPOS = {Sdf.PseudoRootSpec: {"comment", "defaultPrim", "metersPerUnit", "kilogramsPerUnit", "upAxis"},
          Sdf.PrimSpec: {"specifier", "typeName", "displayName", "apiSchemas", "kind"},
          Sdf.AttributeSpec: {"typeName", "custom", "variability", "default", "interpolation"},
          Sdf.RelationshipSpec: {"custom", "variability", "targetPaths"}}

# Lo que choca con la base suelta: los vértices con que se quedan Newton 1.6.1 y MuJoCo Warp de cada envolvente, y lo que puede
# faltarle, sobre la diagonal de su pieza (lo más, medido el 23-12-2026 en 400 bolas y elipsoides: un 1,9 %)
VERTICES = 64
CORTA = 0.025
EN_EL_PLANO_M = 1e-7               # y, además, lo que mueve los vértices el redondeo a 32 bits
# In these it may not fall short at all: a pad under a foot is less than CORTA of a long leg
DIRECTIONS = np.array([d for d in np.ndindex(3, 3, 3) if d != (1, 1, 1)]) - 1.0
DIRECTIONS /= np.linalg.norm(DIRECTIONS, axis=1, keepdims=True)

# With the base free, how soft each joint's stops have to be: MuJoCo's time constant (s) and damping ratio
STOPS, SOFTNESS = "mjc:solreflimit", [0.02, 1.0]

FILTRO, FILTRADOS = "PhysicsFilteredPairsAPI", "physics:filteredPairs"
CUERPO = ("PhysicsRigidBodyAPI", "PhysicsMassAPI")
MASA = ("physics:mass", "physics:centerOfMass", "physics:diagonalInertia", "physics:principalAxes")
MARCOS = ("physics:body0", "physics:body1", "physics:localPos0", "physics:localPos1", "physics:localRot0", "physics:localRot1")
MOTOR = tuple(f"drive:angular:physics:{a}" for a in ("type", "targetPosition", "stiffness", "damping", "maxForce"))
# Lo de un motor que trae en su ficha cómo se mueve: atributo → (el campo de `juez.motores`, si va por grado y no por radián)
DINAMICA = {"newton:armature": ("dof_armature", False), "newton:friction": ("dof_frictionloss", False),
            "newton:damping": ("dof_damping", True), "mjc:damping": ("dof_damping", False),
            "physxJointAxis:angular:armature": ("dof_armature", False),
            "physxJointAxis:angular:staticFrictionEffort": ("dof_frictionloss", False),
            "physxJointAxis:angular:dynamicFrictionEffort": ("dof_frictionloss", False),
            "physxJointAxis:angular:viscousFrictionCoefficient": ("dof_damping", True)}
SITIO = ("xformOpOrder", "xformOp:translate", "xformOp:orient")
FORMA = ("extent", "primvars:displayColor")
TIPOS = {"mesh": ("Mesh", ("points", "faceVertexCounts", "faceVertexIndices", "subdivisionScheme", "orientation", "normals")),
         "box": ("Cube", ("size", *SITIO, "xformOp:scale")),
         "cylinder": ("Cylinder", ("axis", "radius", "height", *SITIO)),
         "sphere": ("Sphere", ("radius", *SITIO))}


def _cerca(a, b, margen: float = 0.0) -> bool:
    """Si `a`, lo leído, es `b` redondeado a 32 bits, con `margen` de más. Un NaN no está cerca de nada."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return a.shape == b.shape and bool((np.abs(a - b) <= margen + REDONDEO * np.abs(b)).all())


def _esquemas(prim) -> list:
    """Los que lleva aplicados, tal como están escritos: `GetAppliedSchemas` se calla los que usd-core no conoce, y los de Newton y
    PhysX no los conoce."""
    escritos = prim.GetMetadata("apiSchemas")
    return escritos.GetAppliedItems() if escritos else []


def _solo(prim, tipo: str, esquemas: tuple, atributos: tuple):
    """`prim` es de ese tipo y lleva esos esquemas y esos atributos, y ninguno más."""
    n = prim.GetDisplayName() or prim.GetName()
    if prim.GetTypeName() != tipo:
        raise _mal(f"{n} is {prim.GetTypeName() or 'nothing'} and not {tipo}")
    for tiene, toca in ((_esquemas(prim), esquemas), (prim.GetAuthoredPropertyNames(), atributos)):
        for x in toca:
            if x not in tiene:
                raise _mal(f"{n} is missing {x}")
        for x in tiene:
            if x not in toca:
                raise _mal(f"{n} has {x}, which should not be there")


def _hijos(prim, quiere, nombre=Usd.Prim.GetDisplayName) -> dict:
    """{nombre: prim} de lo que cuelga de `prim`, que tiene que ser justo lo que se `quiere`."""
    todos = prim.GetAllChildren()
    out = {nombre(p): p for p in todos}
    for x in quiere:
        if x not in out:
            raise _mal(f"in {prim.GetPath()}, {x} is missing")
    for x in out:
        if x not in quiere:
            raise _mal(f"in {prim.GetPath()}, {x or 'something without a name'} should not be there")
    if len(out) != len(todos):
        raise _mal(f"in {prim.GetPath()} there are two things with the same name")
    return out


def _ejes(q) -> np.ndarray:
    """La matriz de un cuaternión leído: por filas, adónde lleva cada eje. Sin pasar por Gf.Rotation, que guarda el ángulo por su
    coseno: con el redondeo a 32 bits, un giro pequeño se le va hasta 2e-4 rad."""
    q = Gf.Quatd(q)
    if not abs(q.GetLength() - 1) < GIRO:
        raise _mal(f"in the USD there is a quaternion that is not a rotation: {q}")
    return np.array(Gf.Matrix3d(q.GetNormalized()))


def _valor(prim, atributo: str):
    return prim.GetAttribute(atributo).Get()


def _tal_cual(capa):
    """Lo escrito en `capa` es lo que se lee de ella: todo definido, y sin nada que no esté en CAMPOS."""
    def mira(ruta):
        x = capa.GetObjectAtPath(ruta)
        if x is None and ruta.IsTargetPath():                      # adónde apunta una relación: no es una cosa
            return
        if type(x) not in CAMPOS:
            raise _mal(f"in the USD, {ruta} should not be there")
        for campo in x.ListInfoKeys():
            if campo not in CAMPOS[type(x)]:
                raise _mal(f"{ruta} has {campo}, which should not be there")
        if type(x) is Sdf.PrimSpec and x.specifier != Sdf.SpecifierDef:
            raise _mal(f"{ruta} is not defined: it would not be read")
    capa.Traverse(Sdf.Path.absoluteRootPath, mira)


def juzgar(camino, r, o, hechas: dict, suelta: str | None = None) -> dict:
    """Para con un Fallo si `camino` no es `r` (robot.Robot) o sus formas no son las del conjunto. `o`: proyecto.Origen;
    `hechas`: pieza → mallas.Malla; `suelta`: el cuerpo del que tiene que colgar, sin sujetar. → {pieza: mm que le faltan a su
    envolvente}, si va reducida."""
    try:
        # sin dejarlo en la memoria de USD, que guarda por su ruta lo que abre: tiene que ser el del disco
        etapa = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(camino)))
    except Tf.ErrorException as e:
        motivo = " ".join(str(e).split())
        raise Fallo("model_does_not_load", f"USD does not open what was exported: {motivo[-300:]}.") from None
    _tal_cual(etapa.GetRootLayer())
    _unidades(etapa)
    robot = etapa.GetDefaultPrim()
    if not robot:
        raise _mal("the USD does not say which one is the robot")
    escena = _hijos(etapa.GetPseudoRoot(), (robot.GetName(), "scene"), Usd.Prim.GetName)["scene"]
    _solo(robot, "Xform", () if suelta else ("PhysicsArticulationRootAPI",), ("xformOpOrder", "xformOp:translate") if suelta else ())
    if Usd.ModelAPI(robot).GetKind() != "component":
        raise _mal("the robot is not a component")
    _gravedad(escena, r)
    dentro = _hijos(robot, (*r.cuerpos, ""))                       # sin nombre de verdad, solo la carpeta de las juntas
    juntas = dentro.pop("")
    mundo = UsdGeom.XformCache()
    if suelta:
        _se_coloca(robot)
    for n, cu in r.cuerpos.items():
        _cuerpo(dentro[n], cu, any(n == a for a, _ in r.excluidos), mundo, suelta)
    _juntas(juntas, robot, dentro, r, mundo, suelta, motores(o.L))
    if suelta and np.any(np.array(mundo.GetLocalToWorldTransform(robot)) != np.array(mundo.GetLocalToWorldTransform(dentro[suelta]))):
        raise _mal(f"the robot is not placed at {suelta}: whoever placed it would leave the base somewhere else")
    suyas = piezas(o, hechas)
    cortas = _formas(dentro, r, o.S, suyas, solidos(o.G, o.L, suyas), mundo, suelta)
    _pares(dentro, r)
    return cortas


def _unidades(etapa):
    if UsdGeom.GetStageMetersPerUnit(etapa) != 1:
        raise _mal("the USD is not in meters")
    if UsdPhysics.GetStageKilogramsPerUnit(etapa) != 1:
        raise _mal("the USD is not in kilograms")
    if UsdGeom.GetStageUpAxis(etapa) != "Z":
        raise _mal("in the USD, up is not Z")


def _gravedad(escena, r):
    _solo(escena, "PhysicsScene", (), ("physics:gravityDirection", "physics:gravityMagnitude"))
    g = np.array(_valor(escena, "physics:gravityDirection")) * _valor(escena, "physics:gravityMagnitude")
    if not _cerca(g, r.gravedad):
        raise _mal("the gravity of the USD is not that of the robot")


def _cuerpo(prim, cu, filtra: bool, mundo, suelta: str | None):
    n = cu.nombre
    _solo(prim, "Xform", (*CUERPO, *("PhysicsArticulationRootAPI",) * (n == suelta), *(FILTRO,) * filtra),
          (*MASA, *("xformOpOrder", "xformOp:translate") * bool(suelta), *(FILTRADOS,) * filtra))
    if suelta:
        _se_coloca(prim)
    kg, centro, tensor = cu.inercia
    pesa, c, momentos, q = (_valor(prim, a) for a in MASA)
    c = np.array(c, dtype=float) + np.array(mundo.GetLocalToWorldTransform(prim))[3, :3]     # sin giro: lo dice su xformOpOrder
    if not _cerca(pesa, kg):
        raise _mal(f"{n} weighs {pesa * 1000:.6g} g and has to weigh {kg * 1000:.6g} g")
    if not _cerca(c, centro, 1e-9):
        raise _mal(f"the center of mass of {n} is off by {np.abs(np.array(c) - centro).max() * 1000:.3g} mm")
    ejes = _ejes(q)                                                # los principales, en los del cuerpo
    if not np.abs(ejes.T @ np.diag(momentos) @ ejes - tensor).max() <= GIRO * np.trace(tensor):
        raise _mal(f"the inertia of {n} is not its own")


def _marco(prim, lado: int, cuerpo, mundo) -> tuple:
    """(punto, ejes por filas) en el mundo del marco de la junta `prim` por ese lado, que va en el sistema de `cuerpo`."""
    m = np.array(mundo.GetLocalToWorldTransform(cuerpo))
    return (np.array(_valor(prim, f"physics:localPos{lado}"), dtype=float) @ m[:3, :3] + m[3, :3],
            _ejes(_valor(prim, f"physics:localRot{lado}")) @ m[:3, :3])


def _del_reves(carpeta, cuerpos: dict, r, base: str) -> set:
    """Las juntas en que el hijo del conjunto hace de padre, según lo leído. Entre todas tienen que hacer un árbol que cuelga de
    `base`: a ella no la mueve ninguna, y a cada uno de los demás, una."""
    rutas = {p.GetPath(): n for n, p in cuerpos.items()}
    lados = {p.GetDisplayName(): [rutas.get(x) for k in (0, 1) for x in p.GetRelationship(f"physics:body{k}").GetTargets()]
             for p in carpeta.GetAllChildren()}
    if sorted(str(x[-1]) for x in lados.values()) != sorted(n for n in cuerpos if n != base):
        raise _mal(f"the joints of the USD do not hang from {base}")
    return {cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None
            and lados.get(cu.junta.nombre) == [cu.nombre, cu.padre]}


def _juntas(carpeta, robot, cuerpos: dict, r, mundo, suelta: str | None, suyos: dict):
    if carpeta.GetName() != "joints":
        raise _mal(f"in the USD, {carpeta.GetPath()} should not be there")
    _solo(carpeta, "Scope", (), ())
    con = {cu.junta.nombre: cu for cu in r.cuerpos.values() if cu.junta is not None}
    [base] = [n for n, cu in r.cuerpos.items() if cu.junta is None]
    if sorted(p.GetDisplayName() for p in carpeta.GetAllChildren()) != sorted([*[""] * (not suelta), *con]):   # la fija va sin nombre
        raise _mal("the joints of the USD are not those of the robot")
    vueltas = _del_reves(carpeta, cuerpos, r, suelta) if suelta else set()
    if suelta:
        _en_su_origen(cuerpos[suelta], suelta, r.cuerpos[suelta].inercia[1], mundo)
    for prim in carpeta.GetAllChildren():
        nombre = prim.GetDisplayName()
        if nombre:
            cu = con[nombre]
            _giro(prim, cu.junta, suyos.get(nombre), bool(suelta))
            quien, lados = f"joint {nombre}", (cuerpos[cu.padre], cuerpos[cu.nombre])[::-1 if nombre in vueltas else 1]
            no_une = f"{quien} does not connect {cu.padre} to {cu.nombre}"
        else:
            _solo(prim, "PhysicsFixedJoint", (), MARCOS)
            quien, lados, no_une = "the fixed joint", (robot, cuerpos[base]), f"the fixed joint does not hold {base}"
        for k, cuerpo in enumerate(lados):
            if prim.GetRelationship(f"physics:body{k}").GetTargets() != [cuerpo.GetPath()]:
                raise _mal(no_une)
        marcos = [_marco(prim, k, cuerpo, mundo) for k, cuerpo in enumerate(lados)]
        if nombre:
            eje, sentido = "XYZ".index(_valor(prim, "physics:axis")), -1 if nombre in vueltas else 1
            if suelta:
                _en_su_origen(lados[1], lados[1].GetDisplayName(), cu.junta.punto, mundo)
            for p, ejes in marcos:
                if not _cerca(p, cu.junta.punto, PUNTO_M):
                    raise _mal(f"{quien} does not go through its point")
                if not _cerca(ejes[eje], sentido * cu.junta.eje, GIRO):
                    raise _mal(f"{quien} does not turn about its axis")
        (p0, ejes0), (p1, ejes1) = marcos
        if not (_cerca(p0, p1, PUNTO_M) and _cerca(ejes0, ejes1, GIRO)):
            raise _mal(f"the zero of {nombre} is not that of the assembly" if nombre else "the fixed joint moves the base")


def _se_coloca(prim):
    if list(_valor(prim, "xformOpOrder")) != ["xformOp:translate"]:
        raise _mal(f"{prim.GetDisplayName()} is not "
                   "placed the way it should be")          # con `!resetXformStack!` no seguiría a quien lo mueva


def _en_su_origen(prim, nombre: str, punto, mundo):
    if not _cerca(np.array(mundo.GetLocalToWorldTransform(prim))[3, :3], punto, 1e-9):
        raise _mal(f"the origin of {nombre} is not in its place")


def _giro(prim, j, motor: dict | None, suelta: bool):
    """`motor`: lo de `juez.motores` de esa junta, o None si su ficha no dice cómo se mueve."""
    _solo(prim, "PhysicsRevoluteJoint", ("PhysicsDriveAPI:angular", *(("NewtonJointAPI", "PhysxJointAxisAPI:angular") if motor else ())),
          (*MARCOS, "physics:axis", "physics:lowerLimit", "physics:upperLimit", *MOTOR, *(DINAMICA if motor else ()),
           *(STOPS,) * suelta))
    limites = [_valor(prim, "physics:lowerLimit"), _valor(prim, "physics:upperLimit")]
    if not limites[0] < limites[1]:
        raise _mal(f"the limits of {j.nombre} do not let it turn")
    if not _cerca(np.radians(limites), j.limites):
        raise _mal(f"the limits of {j.nombre} are not its own")
    if suelta and (prim.GetAttribute(STOPS).GetTypeName() != Sdf.ValueTypeNames.DoubleArray or list(_valor(prim, STOPS) or ()) != SOFTNESS):
        raise _mal(f"{j.nombre}: its stops are not MuJoCo's")
    tipo, consigna, rigidez, amortigua, par = (_valor(prim, a) for a in MOTOR)
    if (tipo, consigna, amortigua) != ("force", 0, 0):
        raise _mal(f"the motor of {j.nombre} is not a torque one, at zero and without damping")
    kp = motor["kp"] if motor else j.par / np.radians(MO.KP_GRADOS)
    if not _cerca(np.degrees(rigidez), kp):                          # de N·m/grado a N·m/rad
        raise _mal(f"the stiffness of {j.nombre} is not its own")
    if not _cerca(par, j.par):
        raise _mal(f"the maximum torque of {j.nombre} is not its own")
    for atributo, (campo, por_grado) in (DINAMICA if motor else {}).items():
        if not _cerca(_valor(prim, atributo), np.radians(motor[campo]) if por_grado else motor[campo]):
            raise _mal(f"in {j.nombre}, {atributo} is not what the datasheet of its motor says")


def _pares(cuerpos: dict, r):
    """Los filtros, de cuerpo a cuerpo y otra vez de cada forma que choca de uno a cada una del otro: Newton solo lee estos."""
    formas = {n: p.GetChild("collision").GetChildren() if _chocan(r.cuerpos[n]) else [] for n, p in cuerpos.items()}
    toca = {frozenset((x.GetPath(), y.GetPath())) for a, b in r.excluidos
            for unas, otras in (([cuerpos[a]], [cuerpos[b]]), (formas[a], formas[b])) for x in unas for y in otras}
    hay = {frozenset((x.GetPath(), y)) for x in (*cuerpos.values(), *(f for fs in formas.values() for f in fs))
           for y in x.GetRelationship(FILTRADOS).GetTargets()}
    if hay != toca:
        raise _mal("the pairs that do not collide are not those of the robot")


def _formas(cuerpos: dict, r, S, hechas: dict, suyos: dict, mundo, suelta: str | None) -> dict:
    """`suyos`: el sólido de cada forma, como los da `juez.solidos`. → lo de `juzgar`."""
    giro, vistas, cortas = matriz_del_giro(r.giro), {}, {}
    for cu in r.cuerpos.values():
        filtra = any(a == cu.nombre and _chocan(r.cuerpos[b]) for a, b in r.excluidos)
        vistas_de: dict = {}                                       # nombre → lo que se ve, que se mira antes que lo que choca
        for carpeta, formas in _hijos(cuerpos[cu.nombre], _carpetas(cu), Usd.Prim.GetName).items():
            _solo(formas, "Scope", (), ())
            choca = carpeta == "collision"
            suyas = {f.nombre: f for f in cu.formas if f.choca or not choca}
            for n, prim in _hijos(formas, suyas).items():
                f = suyas[n]
                tipo, atributos = TIPOS[f.tipo]
                esquemas = ("PhysicsCollisionAPI",) if choca else ()
                if choca:
                    atributos = (*atributos, "purpose", *("newton:contactGap",) * bool(suelta))
                    if f.tipo == "mesh":
                        esquemas, atributos = (*esquemas, "PhysicsMeshCollisionAPI"), (*atributos, "physics:approximation")
                    if filtra:
                        esquemas, atributos = (*esquemas, FILTRO), (*atributos, FILTRADOS)
                _solo(prim, tipo, esquemas, (*atributos, *FORMA))
                if choca and _valor(prim, "purpose") != "guide":
                    raise _mal(f"what collides of {n} is drawn")
                if choca and suelta and _valor(prim, "newton:contactGap") != 0:
                    raise _mal(f"{n} would give Newton contacts from a distance")
                if choca and f.tipo == "mesh" and _valor(prim, "physics:approximation") != "convexHull":
                    raise _mal(f"{n} does not collide by its convex hull")
                vistas_de.setdefault(n, prim)
                m = np.array(mundo.GetLocalToWorldTransform(prim))
                if f.tipo == "mesh" and choca and suelta:
                    cortas[f.malla] = _reducida(prim, vistas_de[n], f.malla)
                elif f.tipo == "mesh":
                    _malla(S, prim, m, hechas[f.malla], r.giro, giro, vistas)
                else:
                    lee = _primitiva(prim, m, f)
                    if f.tipo != "sphere":                         # una carga: un punto, sin sólido
                        _en_su_solido(S, n, f.tipo, lee, m, giro, suyos[n][1])
    return cortas


def _chocan(cu) -> bool:
    return any(f.choca for f in cu.formas)


def _carpetas(cu) -> tuple:
    return ("visual",) * bool(cu.formas) + ("collision",) * _chocan(cu)


def _del_giro(puntos) -> float:
    """Lo que puede mover uno de los `puntos` de una forma, los de sus puntas, el redondeo a 32 bits de su giro y de sus medidas:
    menos que `REDONDEO` por lo que va de una a la de enfrente. En una de 4 m, medio micrómetro."""
    return REDONDEO * 2 * float(np.linalg.norm(puntos - puntos.mean(axis=0), axis=1).max())


def _primitiva(prim, m, f) -> list:
    """Las ocho esquinas de la caja, o de la que envuelve al cilindro o a la esfera, una a una. → sus tres semilados (m)"""
    if f.tipo == "box":
        lee = [_valor(prim, "size") / 2] * 3
    else:
        radio = _valor(prim, "radius")
        lee = [radio, radio, _valor(prim, "height") / 2 if f.tipo == "cylinder" else radio]
    if list(_valor(prim, "xformOpOrder")) != [a for a in TIPOS[f.tipo][1] if a.startswith("xformOp:")]:
        raise _mal(f"{f.nombre} is not placed the way it should be")             # con `!resetXformStack!` no seguiría a quien lo mueva
    if f.tipo == "cylinder" and _valor(prim, "axis") != "Z":
        raise _mal(f"{f.nombre} does not run along its axis")
    es = f.medidas if len(f.medidas) == 3 else (f.medidas[0], *f.medidas) if len(f.medidas) == 2 else f.medidas * 3
    puntos = f.centro + (ESQUINAS * es) @ _matriz(f.giro).T
    if not _cerca((ESQUINAS * lee) @ m[:3, :3] + m[3, :3], puntos, PUNTO_M + _del_giro(puntos)):
        raise _mal(f"{f.nombre} is not where or how the robot says")
    if not _cerca(_valor(prim, "extent"), [-np.array(lee), lee]):
        raise _mal(f"the box written for {f.nombre} does not enclose it")
    return lee


def _en_su_solido(S, nombre: str, tipo: str, lee: list, m, giro, solido):
    """La caja o el cilindro de semilados `lee` puesto por `m`, deshecho el giro del conjunto, contra el sólido de OCCT de su ficha
    o su tornillo: las esquinas, o los bordes, en su superficie, y el mismo volumen. Dentro de él y con su volumen, es él. La caja
    que lo envuelve no basta: la de una forma inclinada es también la de su espejo."""
    puntos = (((ESQUINAS if tipo == "box" else BORDES) * lee) @ m[:3, :3] + m[3, :3]) @ giro * 1000
    volumen = (8 if tipo == "box" else 2 * np.pi) * np.prod(lee) * abs(np.linalg.det(m[:3, :3])) * 1e9
    lejos, med, margen = _a_la_superficie(S, solido, puntos), S.medidas(solido), FORMA_MM + _del_giro(puntos)
    if not (lejos <= margen and abs(volumen - med["volume_mm3"]) <= margen * med["area_mm2"]):
        raise _mal(f"{nombre} is not the solid of its datasheet or of its screw: it is off by {lejos:.3g} mm")


def _triangulos(prim, n: str) -> tuple:
    """(vértices en el sistema del cuerpo (m), caras) de una malla que se lee tal cual, de triángulos, que cierra y sin vértices
    sueltos."""
    puntos = np.array(_valor(prim, "points"), dtype=float)
    cuantos, caras = (np.array(_valor(prim, f"faceVertex{x}")) for x in ("Counts", "Indices"))
    if (_valor(prim, "subdivisionScheme"), _valor(prim, "orientation")) != ("none", "rightHanded"):
        raise _mal(f"the mesh of {n} is not read as it is")
    if (cuantos != 3).any() or len(caras) != cuantos.sum() or not (0 <= caras).all() or not (caras < len(puntos)).all():
        raise _mal(f"the mesh of {n} is not made of triangles")
    if len(np.unique(caras)) != len(puntos):                       # no se ven, y la envolvente se hace con todos
        raise _mal(f"in the mesh of {n} there are points that no face uses")
    caras = caras.reshape(-1, 3)
    if not _cierra(caras):
        raise _mal(f"the mesh of {n} is not closed")
    if not _cerca(_valor(prim, "extent"), [puntos.min(axis=0), puntos.max(axis=0)]):
        raise _mal(f"the box written for {n} does not enclose it")
    return puntos, caras


def _reducida(prim, entera, n: str) -> float:
    """Lo que choca de una pieza, contra la malla que se ve (`entera`, ya comparada con OCCT): vértices suyos, tantos como caben, y
    la envolvente de ellos. → los mm que le faltan para llegar al vértice más lejano de la entera."""
    puntos, caras = _triangulos(prim, f"{n} (the one that collides)")
    todos = np.array(_valor(entera, "points"), dtype=float)
    if len(puntos) > VERTICES:
        raise _mal(f"what collides of {n} has {len(puntos)} vertices, and {VERTICES} fit")
    if not {tuple(p) for p in puntos} <= {tuple(p) for p in todos}:
        raise _mal(f"what collides of {n} has vertices that are not from its mesh")
    margen = EN_EL_PLANO_M + 2 * REDONDEO * np.abs(todos).max()
    try:
        suya = ConvexHull(puntos)
    except QhullError:                                             # todos en un plano
        suya = None
    if suya is None or not _is_the_hull(puntos, caras, suya, margen):
        raise _mal(f"what collides of {n} is not a convex hull")
    todos = todos[ConvexHull(todos).vertices]                      # el que más lejos queda es uno de estos
    sobresale = todos @ suya.equations[:, :3].T + suya.equations[:, 3]
    if sobresale.max() > margen and len(puntos) < VERTICES:
        raise _mal(f"what collides of {n} is missing vertices that do fit")
    falta = _farthest(todos, suya, sobresale)
    llega = (todos @ DIRECTIONS.T).max(axis=0) - (puntos @ DIRECTIONS.T).max(axis=0) <= margen
    if falta > CORTA * np.linalg.norm(np.ptp(todos, axis=0)) or not llega.all():
        raise _mal(f"what collides of {n} falls {falta * 1000:.3g} mm short of its part")
    return falta * 1000


def _is_the_hull(points, faces, hull, margin: float) -> bool:
    """Whether `faces`, which close, are the surface of `hull`, the one made here from their `points`: every vertex and the centre of
    every face lie on it, and the volume and the area are the same, so they cover it once and look outwards. The plane of each written
    face is of no use: rounding to 32 bits tilts that of a face a few microns wide, and another vertex sticks out of it with nothing
    wrong. How deep a point lies in the hull, instead, changes no more than twice what the vertices move."""
    corners = points[faces]
    depth = -(np.vstack([points, corners.mean(axis=1)]) @ hull.equations[:, :3].T + hull.equations[:, 3]).max(axis=1)
    a, b, c = corners.transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    volume, area = np.einsum("ij,ij", a, normals) / 6, np.linalg.norm(normals, axis=1).sum() / 2
    outline = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).sum()
    return bool(np.abs(depth).max() <= margin and abs(volume - hull.volume) <= margin * hull.area
                and abs(area - hull.area) <= margin * outline)


def _farthest(points, hull, above) -> float:
    """Metres from `hull` to the farthest of `points`. `above`: how far each one is above the plane of each face; the nearest face is one of
    those it is above. No tolerances: in metres, `trimesh.triangles.closest_point` takes a triangle of 1 mm² for a point."""
    i, j = np.nonzero(above > 0)
    if not len(i):
        return 0.0
    p, corners = points[i], hull.points[hull.simplices[j]].transpose(1, 0, 2)
    normals = np.cross(corners[1] - corners[0], corners[2] - corners[0])
    near, over = np.full(len(i), np.inf), np.ones(len(i), dtype=bool)          # over: its foot falls inside the three edges
    for k in range(3):
        away, edge = p - corners[k], corners[(k + 1) % 3] - corners[k]
        along = np.clip((away * edge).sum(axis=1) / (edge * edge).sum(axis=1), 0, 1)
        near = np.minimum(near, np.linalg.norm(away - along[:, None] * edge, axis=1))
        over &= (np.cross(edge, away) * normals).sum(axis=1) >= 0
    near[over] = np.minimum(near, above[i, j])[over]
    return float(np.minimum.reduceat(near, np.flatnonzero(np.diff(i, prepend=-1))).max())


def _malla(S, prim, m, hecha, del_conjunto: dict | None, giro, vistas: dict):
    """La malla, deshecho el giro del conjunto (`giro`, la matriz de `del_conjunto`), contra el sólido de OCCT de su pieza; y todos
    sus vértices, contra los que da OCCT al mallarlo otra vez."""
    n = hecha.pieza
    puntos, caras = _triangulos(prim, n)
    if len(caras) != hecha.triangulos:
        raise _mal(f"the mesh of {n} is not closed")
    puestos = (puntos @ m[:3, :3] + m[3, :3]) * 1000
    en_mm = puestos @ giro
    igual = (en_mm.tobytes(), caras.tobytes())
    if vistas.get(n) == igual:                                     # la que choca es la misma que la que se ve
        return
    try:
        S.comparar_malla(hecha.solido, S.medidas(hecha.solido), trimesh.Trimesh(en_mm, caras, process=False),
                         hecha.tolerancia_mm, MUESTRA)
    except Parada as p:
        raise _mal(f"the mesh of {n} is not that of its part: {p.valores['reason']}") from None
    es_la_de_occt(S, hecha, del_conjunto, puestos, caras)
    vistas[n] = igual
