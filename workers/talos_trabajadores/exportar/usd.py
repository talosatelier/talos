"""El USD con física (UsdPhysics) de un `robot.Robot`: `robot.usdc`, con las mallas dentro. m, kg, N·m; Z arriba; los ángulos
de las juntas, en grados, y la rigidez de los motores, en N·m por grado, que es como los quiere USD.

    /<robot>            defaultPrim y raíz de la articulación
    /<robot>/<cuerpo>   los cuerpos rígidos, todos hermanos y sin pose ni escala: con las juntas a cero, el sistema de todos
        /visual/*       lo que se ve
        /choque/*       lo que choca, que no se dibuja (`purpose = guide`); de cada malla, su envolvente convexa
    /<robot>/juntas/*   la fija de la base y las de giro, con su motor
    /escena             la gravedad, fuera del robot: quien lo mete por referencia en su escena no se trae otra

Con la base suelta (`Robot.suelto`, de libre.py) no hay junta fija, la raíz de la articulación es el cuerpo base (Isaac Lab solo sabe
sujetarlo si es un cuerpo) y las mallas que chocan van ya reducidas. El robot va puesto en el origen de su base y cada cuerpo lleva el
suyo visto desde ella: al meterlo en una escena, Isaac Lab le cambia el sitio al robot y no a la base, y si no coincidieran quedaría a
doble altura hasta que la tarea lo colocara (medido el 23-12-2026: a 306 mm en vez de a 163). Y a cada forma que choca se le escribe
`newton:contactGap` 0. Las dos cosas, como en el MicroDuck de NVIDIA: Isaac Lab da por contacto lo que está a menos de 10 mm, y al
entrenar se reserva sitio para pocos.

Cada punto está probado en Newton 1.0.0, Isaac Sim 5.1 e Isaac Lab 0.47.2 (22-12-2026). Pide usd-core, que no va con TALOS: este
módulo solo se importa para escribir USD."""

from __future__ import annotations

import errno
import math
import re
import shutil
import unicodedata
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Tf, Usd, UsdGeom, UsdPhysics, Vt
from scipy.spatial.transform import Rotation

from ..simula import modelo as MO
from . import mallas
from .mjcf import COLORES
from .robot import Cuerpo, Forma, Robot, giro_entre

COMENTARIO = ("Exported by TALOS: a demonstration, not a check (exportado.json says what it assumes and what it does "
              "not cover). The assembly, turned so that gravity points to -Z. It carries neither the time step nor the "
              "integrator: the step is in exportado.json (`paso`); in Newton, SolverMuJoCo(model, integrator=\"rk4\"): "
              "with the default one, a leg that was let go gained energy by itself, up to 21 times what it had.")
# con todos los motores medidos (`actuador.dinamica` en su ficha), el integrador da igual
COMENTARIO_MEDIDO = ("Exported by TALOS: a demonstration, not a check (exportado.json says what it assumes and what it does not "
                     "cover). The assembly, turned so that gravity points to -Z. It does not carry the time step: it is in "
                     "exportado.json (`paso`). Each joint carries the inertia, the friction and the damping of its motor "
                     "(exportado.json, `motores`), for Newton and for PhysX: a simulator that puts its own on top must not add them.")
# with only some of them measured, the first comment and this
SOME_MEASURED = (" Only some joints carry the numbers of their motor (inertia, friction and damping; "
                 "exportado.json, `motores`): a simulator that puts its own on those must not add them.")


HUECO = "newton:contactGap"        # m: a qué distancia da Newton dos formas por tocándose, sin que se empujen aún
# How soft a joint's stops are: MuJoCo's own (s, damping ratio). If the file does not say, Newton 1.6.1 puts 7-8 ms and 0.25, and in steps of
# 5 ms the joint bounces on its limit until the robot blows up (measured in Isaac Lab 3.0.0 on 2026-12-23)
STOPS, SOFTNESS = "mjc:solreflimit", (0.02, 1.0)


def version() -> str:
    return ".".join(map(str, Usd.GetVersion()[1:]))


def _nombre(usados: set, texto: str) -> str:
    """El nombre en USD de `texto` ([A-Za-z0-9_], sin cifra delante), que no esté entre los `usados` de sus hermanos: lo
    apunta. El de verdad va en displayName."""
    plano = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    base = re.sub(r"[^A-Za-z0-9_]", "_", plano) or "_"
    base = f"_{base}" if base[0].isdigit() else base
    nombre, n = base, 2
    while nombre in usados:
        nombre, n = f"{base}_{n}", n + 1
    usados.add(nombre)
    return nombre


def _cuaternion(q) -> Gf.Quatf:
    """(w, x, y, z), que es el orden de Gf."""
    return Gf.Quatf(*(float(v) for v in q))


def escribir(r: Robot, carpeta: Path, destino: Path) -> dict:
    """Deja `destino` (.usdc). `carpeta`: donde está el STL de cada pieza. → {pieza: la ruta de su malla en el USD}."""
    etapa = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(etapa, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(etapa, 1.0)
    UsdPhysics.SetStageKilogramsPerUnit(etapa, 1.0)
    medidos = [cu.junta.dinamica is not None for cu in r.cuerpos.values() if cu.junta is not None]
    etapa.GetRootLayer().comment = COMENTARIO_MEDIDO if medidos and all(medidos) else COMENTARIO + SOME_MEASURED * any(medidos)
    raiz = f"/{_nombre({'escena'}, r.nombre)}"
    robot = UsdGeom.Xform.Define(etapa, raiz).GetPrim()
    robot.SetDisplayName(r.nombre)
    etapa.SetDefaultPrim(robot)
    Usd.ModelAPI(robot).SetKind("component")
    base = None
    if not r.suelto:
        UsdPhysics.ArticulationRootAPI.Apply(robot)
    else:                                                          # el sitio de la base, en el robot: es lo que Isaac Lab cambia
        base = next(cu.origen for cu in r.cuerpos.values() if cu.junta is None)
        UsdGeom.Xform(robot).AddTranslateOp().Set(Gf.Vec3d(*base.tolist()))
    usados = {"juntas"}
    rutas = {n: f"{raiz}/{_nombre(usados, n)}" for n in r.cuerpos}
    piezas: dict = {}
    chocan: dict = {n: [] for n in r.cuerpos}
    for cu in r.cuerpos.values():
        _cuerpo(etapa, rutas[cu.nombre], cu, base)
        if r.suelto and cu.junta is None:
            UsdPhysics.ArticulationRootAPI.Apply(etapa.GetPrimAtPath(rutas[cu.nombre]))
        for scope, formas in (("visual", cu.formas), ("choque", [f for f in cu.formas if f.choca])):
            if formas:
                UsdGeom.Scope.Define(etapa, f"{rutas[cu.nombre]}/{scope}")
            suyos: set = set()
            for f in formas:
                ruta = f"{rutas[cu.nombre]}/{scope}/{_nombre(suyos, f.nombre)}"
                _forma(etapa, ruta, f, carpeta, scope == "choque", cu.origen)
                if scope == "choque":
                    chocan[cu.nombre].append(ruta)
                if f.malla is not None:
                    piezas.setdefault(f.malla, ruta)
    for a, b in r.excluidos:
        # y otra vez de forma a forma: Newton 1.0.0 solo mira ahí, y lo del cuerpo se lo salta sin decirlo
        for unas, otras in (([rutas[a]], [rutas[b]]), (chocan[a], chocan[b])):
            for una in unas if otras else ():
                rel = UsdPhysics.FilteredPairsAPI.Apply(etapa.GetPrimAtPath(una)).CreateFilteredPairsRel()
                for otra in otras:
                    rel.AddTarget(otra)
    _juntas(etapa, raiz, rutas, r)
    g = float(np.linalg.norm(r.gravedad))
    escena = UsdPhysics.Scene.Define(etapa, "/escena")
    escena.CreateGravityDirectionAttr(Gf.Vec3f(*(r.gravedad / g).tolist()))
    escena.CreateGravityMagnitudeAttr(g)
    try:
        etapa.GetRootLayer().Export(str(destino))
    except Tf.ErrorException as e:                                 # no es un OSError, ni siquiera con el disco lleno
        if shutil.disk_usage(destino.parent).free < mallas.SITIO_BYTES:
            raise OSError(errno.ENOSPC, " ".join(str(e).split())) from None
        raise
    return piezas


def prims(camino: Path) -> dict:
    """{"cuerpos": …, "juntas": …} de un USD de aquí: el nombre de verdad de cada cosa → su ruta, desde el robot."""
    etapa = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(camino)))      # con nombre: sin él, se cierra y sus cosas caducan
    robot = etapa.GetDefaultPrim()
    return {que: {p.GetDisplayName(): str(p.GetPath().MakeRelativePath(robot.GetPath())) for p in de.GetChildren()
                  if p.GetDisplayName()} for que, de in (("cuerpos", robot), ("juntas", robot.GetChild("juntas")))}


def _cuerpo(etapa, ruta: str, cu: Cuerpo, base):
    p = UsdGeom.Xform.Define(etapa, ruta).GetPrim()
    if cu.origen is not None:
        UsdGeom.Xform(p).AddTranslateOp().Set(Gf.Vec3d(*_desde(cu.origen, base).tolist()))
    p.SetDisplayName(cu.nombre)
    UsdPhysics.RigidBodyAPI.Apply(p)
    kg, centro, tensor = cu.inercia
    centro = _desde(centro, cu.origen)
    momentos, ejes = np.linalg.eigh(tensor)
    if np.linalg.det(ejes) < 0:                                    # los tres ejes, a derechas: si no, no son un giro
        ejes[:, 0] *= -1
    x, y, z, w = Rotation.from_matrix(ejes).as_quat()
    masa = UsdPhysics.MassAPI.Apply(p)
    masa.CreateMassAttr(float(kg))
    masa.CreateCenterOfMassAttr(Gf.Vec3f(*centro.tolist()))
    masa.CreateDiagonalInertiaAttr(Gf.Vec3f(*momentos.tolist()))
    masa.CreatePrincipalAxesAttr(_cuaternion((w, x, y, z)))


def _juntas(etapa, raiz: str, rutas: dict, r: Robot):
    UsdGeom.Scope.Define(etapa, f"{raiz}/juntas")
    usados: set = set()

    def unir(j, de: str, a: str, punto, giro, origenes=(None, None)):
        """El marco de la junta es el mismo visto desde los dos: los cuerpos comparten sistema, salvo su origen si lo tienen."""
        j.CreateBody0Rel().SetTargets([de])
        j.CreateBody1Rel().SetTargets([a])
        for p, q, o in ((j.CreateLocalPos0Attr, j.CreateLocalRot0Attr, origenes[0]),
                        (j.CreateLocalPos1Attr, j.CreateLocalRot1Attr, origenes[1])):
            p(Gf.Vec3f(*(float(v) for v in _desde(punto, o))))
            q(_cuaternion(giro))
    for cu in r.cuerpos.values():
        j = cu.junta
        if j is None and r.suelto:
            continue
        if j is None:
            # del robot y no del mundo: si alguien lo mueve en su escena, la base va con él
            fija = UsdPhysics.FixedJoint.Define(etapa, f"{raiz}/juntas/{_nombre(usados, 'base_fija')}")
            unir(fija, raiz, rutas[cu.nombre], (0, 0, 0), (1, 0, 0, 0))
            continue
        giro = UsdPhysics.RevoluteJoint.Define(etapa, f"{raiz}/juntas/{_nombre(usados, j.nombre)}")
        giro.GetPrim().SetDisplayName(j.nombre)
        unir(giro, rutas[cu.padre], rutas[cu.nombre], j.punto, giro_entre((0, 0, 1), j.eje),
             (r.cuerpos[cu.padre].origen, cu.origen))
        giro.CreateAxisAttr("Z")
        giro.CreateLowerLimitAttr(math.degrees(j.limites[0]))
        giro.CreateUpperLimitAttr(math.degrees(j.limites[1]))
        motor = UsdPhysics.DriveAPI.Apply(giro.GetPrim(), "angular")
        motor.CreateTypeAttr("force")
        motor.CreateTargetPositionAttr(0.0)
        motor.CreateStiffnessAttr(j.par / (j.dinamica.grados if j.dinamica else MO.KP_GRADOS))
        motor.CreateDampingAttr(0.0)
        motor.CreateMaxForceAttr(j.par)
        if r.suelto:
            giro.GetPrim().CreateAttribute(STOPS, Sdf.ValueTypeNames.DoubleArray, custom=False).Set(Vt.DoubleArray(SOFTNESS))
        if j.dinamica is not None:
            _dinamica(giro.GetPrim(), j.dinamica)


def _dinamica(prim, d):
    """Cómo se mueve el motor, en la junta y no en su DriveAPI: ahí la amortiguación cuenta dentro del par máximo, y con el motor a
    tope no frena nada. Cada simulador lee lo suyo, y ninguno lo de otro: Newton, `newton:*`; Newton 1.0.0, la amortiguación solo de
    `mjc:damping`; Isaac Sim, `physxJointAxis:angular:*`. usd-core no trae esos esquemas: se escriben por su nombre."""
    por_grado = math.radians(d.amortigua)                          # N·m·s por grado; solo MuJoCo la quiere por radián
    for esquema, valores in (
            ("NewtonJointAPI", {"newton:armature": d.inercia, "newton:friction": d.seco, "newton:damping": por_grado,
                                "mjc:damping": d.amortigua}),
            ("PhysxJointAxisAPI:angular", {"physxJointAxis:angular:armature": d.inercia,
                                           "physxJointAxis:angular:staticFrictionEffort": d.seco,
                                           "physxJointAxis:angular:dynamicFrictionEffort": d.seco,
                                           "physxJointAxis:angular:viscousFrictionCoefficient": por_grado})):
        prim.AddAppliedSchema(esquema)
        for nombre, valor in valores.items():
            prim.CreateAttribute(nombre, Sdf.ValueTypeNames.Float, False).Set(float(valor))


def _desde(punto, origen):
    """Un punto del sistema de todos, visto desde el `origen` de su cuerpo; sin él, ni un bit distinto."""
    return punto if origen is None else np.asarray(punto, dtype=float) - origen


def _forma(etapa, ruta: str, f: Forma, carpeta: Path, choca: bool, origen=None):
    if f.malla is not None:
        g = _malla(etapa, ruta, f.ligera if choca and f.ligera is not None else mallas.leer(carpeta / f"{f.malla}.stl")["vertices"],
                   origen)
    else:
        if f.tipo == "caja":
            g = UsdGeom.Cube.Define(etapa, ruta)
            g.CreateSizeAttr(2.0)
        elif f.tipo == "cilindro":
            g = UsdGeom.Cylinder.Define(etapa, ruta)
            g.CreateAxisAttr("Z")
            g.CreateRadiusAttr(float(f.medidas[0]))
            g.CreateHeightAttr(float(2 * f.medidas[1]))
        else:
            g = UsdGeom.Sphere.Define(etapa, ruta)
            g.CreateRadiusAttr(float(f.medidas[0]))
        g.AddTranslateOp().Set(Gf.Vec3d(*_desde(f.centro, origen).tolist()))
        g.AddOrientOp().Set(_cuaternion(f.giro))
        if f.tipo == "caja":                                       # Cube solo tiene una arista: los tres semilados, en su escala
            g.AddScaleOp().Set(Gf.Vec3f(*(float(m) for m in f.medidas)))
    g.CreateExtentAttr(UsdGeom.Boundable.ComputeExtentFromPlugins(g, Usd.TimeCode.Default()))
    g.CreateDisplayColorAttr([Gf.Vec3f(*(float(c) for c in COLORES[f.de].split()[:3]))])
    g.GetPrim().SetDisplayName(f.nombre)
    if choca:
        g.CreatePurposeAttr(UsdGeom.Tokens.guide)
        UsdPhysics.CollisionAPI.Apply(g.GetPrim())
        if origen is not None:
            g.GetPrim().CreateAttribute(HUECO, Sdf.ValueTypeNames.Float, custom=False).Set(0.0)
        if f.malla is not None:
            UsdPhysics.MeshCollisionAPI.Apply(g.GetPrim()).CreateApproximationAttr("convexHull")


def _malla(etapa, ruta: str, triangulos: np.ndarray, origen=None) -> UsdGeom.Mesh:
    """La de un STL ((n, 3, 3), en m): cada vértice una vez, y una normal por cara para que se vean sus aristas.

    Los vértices, en el orden del STL, que es como se probó: Newton 1.0.0 deja cada envolvente en 64, y lo que le queda fuera
    cambia con el orden (en una de 119, de 0,5 a 3 mm)."""
    puntos, primera, cual = np.unique(triangulos.reshape(-1, 3), axis=0, return_index=True, return_inverse=True)
    orden = np.argsort(primera)
    puntos, caras = _desde(puntos[orden], origen).astype(np.float32), np.argsort(orden)[cual.reshape(-1)]
    a, b, c = triangulos.astype(float).transpose(1, 0, 2)
    normales = np.cross(b - a, c - a)
    largo = np.linalg.norm(normales, axis=1, keepdims=True)
    normales = normales / np.where(largo > 0, largo, 1)
    g = UsdGeom.Mesh.Define(etapa, ruta)
    g.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(puntos))
    g.CreateFaceVertexCountsAttr(Vt.IntArray(len(triangulos), 3))
    g.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(caras.astype(np.int32)))
    g.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    g.CreateOrientationAttr(UsdGeom.Tokens.rightHanded)
    g.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(normales.astype(np.float32)))
    g.SetNormalsInterpolation(UsdGeom.Tokens.uniform)
    return g
