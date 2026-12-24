"""Lo medido de un motor (`actuador.dinamica` de su ficha) en lo que se exporta, y lo que no cambia cuando la ficha no lo trae."""

from __future__ import annotations

import copy
import functools
import hashlib
import json
import math
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mujoco as mj
import numpy as np
from pxr import Sdf, Usd, UsdPhysics

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.exportar import juez, juez_usd, mjcf, robot, usd

from ._comun import CONJUNTO, G, P2, PA, PETICIONES, SIMULA, ConProyecto, R, bipedo, declaracion
from ._comun import proyecto as ficheros

# Las de la ficha del XL330 (BAM m1) a mano, sin pasar por el código: par de 0,52 N·m a 49,8° y kt²/R + viscoso
KP = 0.52 / 0.8691739675
AMORTIGUA = 0.3706 * 0.3706 / 3.452 + 0.003924
A_MANO = {"armature": 0.001609, "frictionloss": 0.01909, "damping": AMORTIGUA}
USD = {"newton:armature": 0.001609, "newton:friction": 0.01909, "newton:damping": AMORTIGUA / 57.29577951,
       "mjc:damping": AMORTIGUA, "physxJointAxis:angular:armature": 0.001609,
       "physxJointAxis:angular:staticFrictionEffort": 0.01909, "physxJointAxis:angular:dynamicFrictionEffort": 0.01909,
       "physxJointAxis:angular:viscousFrictionCoefficient": AMORTIGUA / 57.29577951}

# Lo que decía de un robot sin ningún motor medido el código de 4575d67, y ya no es verdad: TALOS usa esa medida desde que la trae la
# ficha del XL330, e Isaac Lab 3.0.0 también integra con Newton
AMORTIGUACION_ANTES = {
    "mjcf": "damping: there is none, because the datasheet of the motor does not give it; for the Dynamixel XL330 there is a published "
            "measurement (BAM, by Rhoban) that TALOS does not use yet. Without it the motor oscillates around the target (in a knee lying "
            "flat, 0.84° peak to peak, the same in MuJoCo as in Newton, measured on 22-12-2026). Whoever simulates has to add their own, "
            "with `damping` in each `<joint>`, in a copy of this folder",
    "usd": "damping: there is none, because the datasheet of the motor does not give it; for the Dynamixel XL330 there is a published "
           "measurement (BAM, by Rhoban) that TALOS does not use yet. Without it the motor oscillates around the target; in Isaac Sim and "
           "Isaac Lab that oscillation dies out little by little, and in MuJoCo and in Newton it does not (measured on 22-12-2026). Whoever "
           "simulates has to add their own in the joint, with whatever their simulator has, and not in the `damping` of the motor: there it "
           "counts inside the maximum torque, and with the motor flat out it brakes nothing (measured in MuJoCo on 23-12-2026)"}
PHYSX_ANTES = "Isaac Sim and Isaac Lab integrate with PhysX, which is a different one: there the energy has not been measured."


def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def dinamica(**cambios) -> dict:
    """El bloque de la ficha del XL330, con esos valores en vez de los suyos."""
    d = copy.deepcopy(json.loads(R.texto_ficha())["actuator"]["dynamics"])
    for campo, valor in cambios.items():
        d[campo]["value"] = valor
    return d


def con_ficha(nombre: str, cambiar) -> dict:
    """El proyecto con su ficha pasada por `cambiar` (la cambia en su sitio) y su `simula` otra vez."""
    f = {k: v for k, v in ficheros(nombre).items() if k not in (SIMULA, PA.CARGAS)}
    [ruta] = PETICIONES[nombre]["datasheets"]
    x = json.loads(f[ruta])
    cambiar(x)
    f[ruta] = R.texto_json(x)
    return {**f, **PA.simulacion(f, PETICIONES[nombre])}


def poner(bloque):
    return lambda x: x["actuator"].update(dynamics=bloque)


def mezcla() -> dict:
    """La pata con el servo de la rodilla medido y el de la cadera, no."""
    f = {k: v for k, v in ficheros("pata").items() if k not in (SIMULA, PA.CARGAS)}
    medido = json.loads(f[P2.FICHA_SERVO])
    medido["actuator"]["dynamics"] = dinamica()
    medido["sources"].append(next(x for x in json.loads(R.texto_ficha())["sources"] if x["id"] == "bam"))
    f["datasheets/medido.json"] = R.texto_json(medido)
    c = json.loads(f[CONJUNTO])
    [suyo] = [x for x in c["components"] if x["id"] == "servo_rodilla"]
    suyo["datasheet"] = "datasheets/medido.json"
    f[CONJUNTO] = R.texto_json(c)
    return {**f, **PA.simulacion(f, {**PETICIONES["pata"], "datasheets": [P2.FICHA_SERVO, "datasheets/medido.json"]})}


@functools.lru_cache
def plain_biped() -> dict:
    return bipedo()


def measured_biped(measured: tuple) -> dict:
    """The biped of the tests, with those servos measured."""
    if not measured:
        return {**plain_biped(), "para_entrenar.json": R.texto_json(declaracion())}
    f = {k: v for k, v in plain_biped().items() if k not in (SIMULA, PA.CARGAS)}
    c = json.loads(f[CONJUNTO])
    datasheet = json.loads(f[c["components"][0]["datasheet"]])
    datasheet["actuator"]["dynamics"] = dinamica()
    datasheet["sources"].append(next(x for x in json.loads(R.texto_ficha())["sources"] if x["id"] == "bam"))
    f["datasheets/measured.json"] = R.texto_json(datasheet)
    for x in c["components"]:
        if x["id"] in measured:
            x["datasheet"] = "datasheets/measured.json"
    f[CONJUNTO] = R.texto_json(c)
    ask = {**PETICIONES["cadena"], "solids": [p["solid"] for p in c["parts"]], "datasheets": sorted({x["datasheet"] for x in c["components"]}),
           "measure_receipts": [k for k in f if k.startswith("medidas/")]}
    return {**f, **PA.simulacion(f, ask), "para_entrenar.json": R.texto_json(declaracion())}


def juntas_de(camino: Path) -> tuple:
    """(la etapa, que tiene que seguir viva, {junta: prim})."""
    s = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(camino)))
    return s, {p.GetDisplayName(): p for p in s.Traverse() if p.IsA(UsdPhysics.RevoluteJoint)}


def a_mano(**de_la_junta) -> robot.Robot:
    """Un robot de números redondos, sin nada calculado: los bytes que da no dependen del procesador."""
    def forma(nombre, tipo, de, choca, medidas):
        return robot.Forma(nombre, tipo, de, choca, np.array([0.01, 0.0, -0.02]), (1.0, 0.0, 0.0, 0.0), medidas)
    inercia = (0.018, np.array([0.0, 0.001, -0.002]), np.diag([1e-6, 2e-6, 3e-6]))
    junta = robot.Junta("rodilla", np.array([0.0, 0.0, -0.04]), np.array([0.0, 0.0, 1.0]), (-1.5, 0.75), 0.52, **de_la_junta)
    cuerpos = [robot.Cuerpo("base", None, None, inercia, [forma("servo.body.0", "box", "component", True, (0.01, 0.017, 0.0115)),
                                                          forma("t.shank", "cylinder", "screw", False, (0.001, 0.003))]),
               robot.Cuerpo("tibia", "base", junta, inercia, [forma("servo.output.1", "cylinder", "component", True, (0.008, 0.0015)),
                                                              forma("payload.pie", "sphere", "payload", False, (0.003,))])]
    return robot.Robot("de prueba", np.array([0.0, 0.0, -G]), {c.nombre: c for c in cuerpos}, {}, None, [("base", "tibia")], 0.0005)


class SinDatos(ConProyecto):
    """Una ficha sin `dinamica` se exporta como antes de que existiera. Las huellas, sacadas con el código de 4575d67."""

    # Their sentences are in English since then: with the Spanish comments put back, robot.xml and robot.usdc still gave the bytes of 4575d67
    # And the names of the contracts, later: compared word by word with what the code gave before, only names differ (`servo.body.0`)
    def test_el_mjcf_y_el_usd_son_los_de_antes_byte_a_byte(self):
        with tempfile.TemporaryDirectory() as t:
            usd.escribir(a_mano(), Path(t), Path(t) / "robot.usdc")
            self.assertEqual(("cb6b6727c1eb763e406578513f988d6b6c6e6902c592e6c4bcad3a8b6e83c8cb",
                              "222437c515c7691f6f7200e4ef62b7aaeb16fa6e7eec9f027957c2404f997078"), (huella(mjcf.escribir(a_mano()).encode()),
                                               huella((Path(t) / "robot.usdc").read_bytes())))

    SAID: dict = {}                                                    # format → its export.json: exported once for the whole class

    def textos(self, formato: str) -> list:
        if formato not in self.SAID:
            self.SAID[formato] = (self.hacer(ficheros("pata"), False, formato) / "export.json").read_bytes()
        x = json.loads(self.SAID[formato])
        return [list(x), x["step"]["what_it_is"], x["verified"], x["assumptions"], x["does_not_cover"], x["warnings"]]

    # The two fingerprints are those of the same sentences, in the same order, in English and with the English names
    def test_lo_que_dice_exportado_json_es_lo_de_antes_menos_lo_que_dejo_de_ser_verdad(self):
        """La huella es la de entonces en cuanto se ponen otra vez las frases de entonces: no cambia nada más."""
        for formato, es in (("mjcf", "85d64d8201087061ea2101274fc22c4055afc2227a155127a69a0a1e850eb0c4"),
                            ("usd", "cd97a0af555a9956562af2509d2e48e331bcff4bc1523fc83f0902613dd2e531")):
            with self.subTest(formato):
                claves, paso, comprobado, supuestos, no_cubre, avisos = self.textos(formato)
                [i] = [i for i, t in enumerate(no_cubre) if t.startswith("damping:")]
                no_cubre[i] = AMORTIGUACION_ANTES[formato]
                if formato == "usd":
                    paso, veces = re.subn(r"PhysX \(.*has not been measured\.", PHYSX_ANTES, paso)
                    self.assertEqual(1, veces)
                textos = [claves, paso, comprobado, supuestos, no_cubre, avisos]
                # The folder of that README had another name then (D-370).
                dicho = json.dumps(textos, ensure_ascii=False).replace("workers/README.md", "trabajadores/README.md")
                self.assertEqual(es, huella(dicho.encode()))

    def test_sin_datos_no_dice_que_talos_no_use_la_medida_del_xl330_ni_que_isaac_lab_sea_siempre_physx(self):
        """La ficha del XL330 que viene con TALOS la trae y se usa: a este robot le falta porque la de SU motor no la trae."""
        self.assertIn("dynamics", json.loads(R.texto_ficha())["actuator"])
        for formato in ("mjcf", "usd"):
            with self.subTest(formato):
                _, paso, _, _, no_cubre, _ = self.textos(formato)
                [dice] = [t for t in no_cubre if t.startswith("damping:")]
                self.assertNotIn("does not use yet", dice)
                self.assertRegex(dice, "no motor of this robot has in its datasheet.*`actuator.dynamics`.*XL330 that comes with TALOS does")
                self.assertNotRegex(f"{paso} {dice}", "Isaac Sim and Isaac Lab( integrate|,? which integrate| that)")

    def test_la_rodilla_sin_el_bloque_no_lleva_nada_de_el(self):
        e = self.exportar(con_ficha("rodilla", lambda x: x["actuator"].pop("dynamics")))
        self.assertNotRegex(e.xml, "armature|frictionloss|damping")
        self.assertNotIn("motors", e.json)
        self.assertAlmostEqual(0.52 / math.radians(5), e.modelo.actuator_gainprm[0, 0], delta=1e-12)


class ConDatos(ConProyecto):
    def test_el_mjcf_lleva_lo_de_la_ficha_en_la_junta(self):
        e = self.exportar(ficheros("rodilla"))
        m = e.modelo
        for campo, es in (("dof_armature", 0.001609), ("dof_frictionloss", 0.01909), ("dof_damping", AMORTIGUA)):
            np.testing.assert_allclose(getattr(m, campo), [es], rtol=1e-9, err_msg=campo)
        np.testing.assert_allclose([m.actuator_gainprm[0, 0], -m.actuator_biasprm[0, 1]], KP, rtol=1e-9)
        self.assertEqual(0, m.actuator_biasprm[0, 2])                  # nada en el motor: allí cuenta dentro de su par máximo
        np.testing.assert_array_equal([[-0.52, 0.52]], m.actuator_forcerange)
        self.assertEqual(0.002, e.json["step"]["s"])
        self.assertNotIn("assumed", re.search("Position actuators[^-]*", e.xml)[0])

    def test_el_usd_lleva_lo_mismo_para_newton_y_para_physx(self):
        _etapa, juntas = juntas_de(self.hacer(ficheros("rodilla"), False, "usd") / "robot.usdc")
        [j] = juntas.values()
        self.assertEqual(["PhysicsDriveAPI:angular", "NewtonJointAPI", "PhysxJointAxisAPI:angular"], j.GetMetadata("apiSchemas").GetAppliedItems())
        self.assertEqual(set(USD), {a.GetName() for a in j.GetAuthoredAttributes()
                                    if a.GetName().split(":")[0] in ("newton", "mjc", "physxJointAxis")})
        for nombre, es in USD.items():
            self.assertAlmostEqual(1, j.GetAttribute(nombre).Get() / es, delta=1e-6, msg=nombre)
        motor = UsdPhysics.DriveAPI(j, "angular")
        self.assertAlmostEqual(1, motor.GetStiffnessAttr().Get() / (0.52 / 49.8), delta=1e-6)
        self.assertEqual(0, motor.GetDampingAttr().Get())

    def test_solo_los_motores_con_datos_los_llevan(self):
        f = mezcla()
        e = self.exportar(f)
        m, con, sin = e.modelo, e.modelo.joint("rodilla"), e.modelo.joint("cadera_cabeceo")
        self.assertEqual([0, 0, 0], [m.dof_armature[sin.dofadr[0]], m.dof_frictionloss[sin.dofadr[0]], m.dof_damping[sin.dofadr[0]]])
        np.testing.assert_allclose([m.dof_armature[con.dofadr[0]], m.dof_frictionloss[con.dofadr[0]], m.dof_damping[con.dofadr[0]]],
                                   list(A_MANO.values()), rtol=1e-9)
        for junta, grados in (("cadera_cabeceo", 5), ("rodilla", 49.8)):
            i = m.actuator(junta).id
            self.assertAlmostEqual(1, m.actuator_gainprm[i, 0] * math.radians(grados) / m.actuator_forcerange[i, 1], delta=1e-9)
        _etapa, juntas = juntas_de(self.hacer(None, False, "usd") / "robot.usdc")
        self.assertEqual(["PhysicsDriveAPI:angular"], juntas["cadera_cabeceo"].GetMetadata("apiSchemas").GetAppliedItems())
        self.assertAlmostEqual(1, juntas["rodilla"].GetAttribute("mjc:damping").Get() / AMORTIGUA, delta=1e-6)

    def test_soltado_se_para_y_no_gana_energia(self):
        """Con lo medido, la rodilla se queda quieta; sin ello, sigue oscilando (y así se sabe que la prueba lo ve)."""
        def tras_4s(f):
            shutil.rmtree(self.p, ignore_errors=True)
            m = self.exportar(f).modelo
            m.opt.enableflags |= int(mj.mjtEnableBit.mjENBL_ENERGY)
            m.opt.disableflags |= int(mj.mjtDisableBit.mjDSBL_CONTACT)
            d = mj.MjData(m)
            d.qpos[0] = math.radians(20)
            va = []                                                    # rad/s, a cada paso
            for _ in range(int(4 / m.opt.timestep)):
                mj.mj_step(m, d)
                va.append(abs(d.qvel[0]))
            return max(va[-500:])
        self.assertLess(tras_4s(ficheros("rodilla")), 1e-3)
        self.assertGreater(tras_4s(con_ficha("rodilla", lambda x: x["actuator"].pop("dynamics"))), 0.1)

    def test_el_paso_cuenta_la_amortiguacion(self):
        # 0,0437 → 11 N·m·s/rad sobre un rotor de 0,0016: se frena en menos de 0,2 ms, y RK4 a 2 ms revienta
        e = self.exportar(con_ficha("rodilla", poner(dinamica(viscous_friction_nms_rad=11.0))))
        self.assertLess(e.json["step"]["s"], 0.0003)

    def test_un_bloque_que_no_vale_se_dice_y_no_se_exporta(self):
        roto = dinamica()
        del roto["kt_nm_a"]
        nulo = dinamica()
        nulo["kt_nm_a"].update(value=None, status="not_published")
        for que, bloque in (("sin un campo", roto), ("sin un valor", nulo), ("negativo", dinamica(kt_nm_a=-1)),
                            ("infinito", dinamica(kt_nm_a=float("inf"))), ("no es un objeto", [1])):
            with self.subTest(que):
                shutil.rmtree(self.p, ignore_errors=True)
                with self.assertRaises(Fallo) as f:
                    self.exportar(con_ficha("rodilla", poner(bloque)))
                self.assertEqual("invalid_datasheet", f.exception.codigo)
                self.assertRegex(f.exception.texto, "servo_rodilla.*dynamics")
                self.assertFalse((self.p / "exported").exists() and any((self.p / "exported").glob("assembly*")))


class Dice(ConProyecto):
    """Lo que cuenta `export.json`: con qué números va cada motor, de quién son, y solo lo que es verdad de ese robot."""

    def los_dos(self, f: dict) -> list:
        return [json.loads((self.hacer(f, False, formato) / "export.json").read_bytes()) for formato in ("mjcf", "usd")]

    def test_con_todos_los_motores_medidos(self):
        for x in self.los_dos(ficheros("rodilla")):
            [m] = x["motors"]["list"]
            self.assertEqual(("rodilla", "servo_rodilla", "XL330-M288-T"), (m["joint"], m["component"], m["datasheet"]))
            for campo, es in (("rotor_inertia_kgm2", 0.001609), ("dry_friction_nm", 0.01909), ("damping_nms_rad", AMORTIGUA),
                              ("gain_nm_rad", KP), ("error_at_max_torque_deg", 49.8)):
                self.assertAlmostEqual(1, m[campo] / es, delta=1e-9)
            [fuente] = m["sources"]
            self.assertRegex(fuente["url"], "github.com/Rhoban/bam/blob/[0-9a-f]{40}/")
            self.assertRegex(fuente["sha256"], "^[0-9a-f]{64}$")
            self.assertRegex(fuente["note"], r"7\.5 V.*50 and 300")
            todo = json.dumps(x, ensure_ascii=False)
            self.assertNotRegex(todo, "does not use yet|at 5° of error|about ten times|does not give it|is not damping")
            self.assertRegex(" ".join(x["assumptions"]), "from the factory.*change it here")
            self.assertRegex(" ".join(x["does_not_cover"]), "grows with the load.*TALOS has not checked it")
            self.assertRegex(x["step"]["what_it_is"], "RK4.*not needed")
            self.assertNotIn("Isaac Sim and Isaac Lab, which integrate with PhysX", x["step"]["what_it_is"])       # el 3.0.0, también con Newton

    def test_con_unos_si_y_otros_no(self):
        for x in self.los_dos(mezcla()):
            self.assertEqual(["rodilla"], [m["joint"] for m in x["motors"]["list"]])
            self.assertRegex(" ".join(x["assumptions"]), "gain of rodilla.*from the factory.*gain of cadera_cabeceo: .*at 5° of error")
            self.assertRegex(" ".join(x["does_not_cover"]), "damping of cadera_cabeceo: there is none")
            self.assertRegex(x["step"]["what_it_is"], "RK4")
            self.assertNotRegex(x["step"]["what_it_is"], "not needed")

    def test_el_comentario_del_usd_pide_rk4_solo_si_hace_falta(self):
        for f, pide in ((ficheros("rodilla"), False), (mezcla(), True)):
            s = Sdf.Layer.OpenAsAnonymous(str(self.hacer(f, False, "usd") / "robot.usdc"))
            self.assertEqual(pide, "gained energy by itself" in s.comment)
            self.assertIn("a demonstration, not a check", s.comment)
            # with some motors measured and others not, whoever adds their own numbers has to know that some joints carry theirs
            self.assertEqual(pide, "Only some joints carry the numbers of their motor" in s.comment)
            shutil.rmtree(self.p)


class MotorsAndBase(ConProyecto):
    """What is said about the motors and what is said about the base, together: three kinds of robot by three ways of exporting it."""
    WAYS = {"fixed": None, "free": {"base_libre": True}, "trainable": {"entrenable": "para_entrenar.json"}}

    def test_both_things_are_said_whatever_the_motors_and_the_base(self):
        servos = ("s_cadera_i", "s_cadera_d", "s_tobillo_i", "s_tobillo_d")
        for motors, measured in (("all", servos), ("some", servos[:1]), ("none", ())):
            shutil.rmtree(self.p, ignore_errors=True)
            self.poner(measured_biped(measured))
            for base, options in self.WAYS.items():
                with self.subTest(motors=motors, base=base):
                    x = json.loads((self.hacer(None, False, "usd", options) / "export.json").read_bytes())
                    step, free = x["step"]["what_it_is"], base != "fixed"
                    self.assertEqual(motors == "all", "with the numbers of the XL330" in step)
                    self.assertEqual(motors != "all", "was chosen for RK4" in step)
                    self.assertEqual(motors == "all", "RK4 is not needed" in step)
                    self.assertEqual(free, "With the base free, that step already takes into account" in step)
                    self.assertEqual(free, "`use_mujoco_contacts=False`" in step)
                    # without damping and with the base free it can gain energy; with every motor measured, it did not
                    self.assertEqual(free and motors != "all", "from 134 to 691 mJ" in step)
                    self.assertEqual(free and motors == "all", "With the base free it does not gain energy either" in step)
                    self.assertEqual(motors != "none", "motors" in x)
                    limits = " ".join(x["does_not_cover"])
                    self.assertEqual({"all": 0, "some": 3, "none": 0}[motors], len(re.findall(
                        "cadera_d|tobillo_i|tobillo_d", next((t for t in x["does_not_cover"] if t.startswith("damping")), ""))))
                    self.assertEqual(motors != "none", "TALOS has not checked it" in limits)
                    self.assertEqual(free, "the base, free" in " ".join(x["assumptions"]))
                    self.assertEqual(free, "the ground: it is not included" in limits)


class LosJueces(ConProyecto):
    """Cada número se exige desde la ficha: roto en lo escrito, o roto en el robot de donde sale lo escrito."""

    def falla(self, formato: str, motivo: str):
        with self.assertRaises(Fallo) as f:
            self.hacer(ficheros("rodilla"), False, formato)
        self.assertEqual("mismatch", f.exception.codigo)
        self.assertIn(motivo, f.exception.texto)

    def test_el_del_mjcf_caza_cada_campo(self):
        escribir = mjcf.escribir
        for atributo, motivo in (("armature", "dof_armature"), ("frictionloss", "dof_frictionloss"), ("damping", "dof_damping"),
                                 ("kp", "actuator_gainprm")):
            for que, cambio in (("un poco más", lambda t: f'{t[1]}="{float(t[2]) * (1 + 1e-7)!r}"'), ("sin él", lambda t: "")):
                if atributo == "kp" and que == "sin él":
                    continue                                           # sin kp, MuJoCo pone 1: lo mismo que otro kp
                with self.subTest(atributo, que=que):
                    antes = []

                    def roto(r):
                        xml = escribir(r)
                        malo = re.sub(rf'\b({atributo})="([^"]*)"', cambio, xml)
                        antes.append(malo != xml)
                        return malo
                    with mock.patch.object(mjcf, "escribir", roto):
                        self.falla("mjcf", motivo)
                    self.assertTrue(all(antes) and antes)

    def test_los_dos_leen_la_ficha_y_no_el_robot(self):
        """El robot, mal, y lo escrito, igual de mal: solo lo dice la ficha."""
        describir = robot.describir
        for campo, del_mjcf, del_usd in (("inercia", "dof_armature", "newton:armature"), ("seco", "dof_frictionloss", "newton:friction"),
                                         ("amortigua", "dof_damping", "newton:damping"), ("grados", "actuator_gainprm", "stiffness of")):
            def otro(*a):
                r = describir(*a)
                j = r.cuerpos["tibia"].junta
                j.dinamica = j.dinamica._replace(**{campo: getattr(j.dinamica, campo) * 1.001})
                return r
            with self.subTest(campo), mock.patch.object(robot, "describir", otro):
                self.falla("mjcf", del_mjcf)
                with mock.patch.object(juez, "juzgar", lambda xml, *_: juez.choques.cargar(xml)):          # que llegue al del USD
                    self.falla("usd", del_usd)

    def test_el_del_usd_caza_cada_campo(self):
        escribir = usd.escribir

        def con(romper):
            def roto(r, carpeta, destino):
                rutas = escribir(r, carpeta, destino)
                s = Usd.Stage.Open(Sdf.Layer.OpenAsAnonymous(str(destino)))
                [j] = [p for p in s.Traverse() if p.IsA(UsdPhysics.RevoluteJoint)]
                antes = s.GetRootLayer().ExportToString()
                romper(j)
                self.assertNotEqual(antes, s.GetRootLayer().ExportToString())
                destino.unlink()
                s.GetRootLayer().Export(str(destino))
                return rutas
            return mock.patch.object(usd, "escribir", roto)

        def por(nombre, k):
            return lambda j: j.GetAttribute(nombre).Set(j.GetAttribute(nombre).Get() * k)
        casos = {}
        for n in USD:
            casos[f"{n}, un poco más"] = (por(n, 1 + 1e-6), n)
            casos[f"sin {n}"] = (lambda j, n=n: j.RemoveProperty(n), f"is missing {n}")
        casos["newton:damping en radianes"] = (por("newton:damping", 180 / math.pi), "newton:damping")
        casos["mjc:damping en grados"] = (por("mjc:damping", math.pi / 180), "mjc:damping")
        casos["la rigidez de 5°"] = (por("drive:angular:physics:stiffness", 49.8 / 5), "stiffness of")
        casos["la amortiguación, en el motor"] = (lambda j: j.GetAttribute("drive:angular:physics:damping").Set(0.0008), "the motor of")
        for esquema in ("NewtonJointAPI", "PhysxJointAxisAPI:angular"):
            casos[f"sin {esquema}"] = (lambda j, x=esquema: j.RemoveAppliedSchema(x), f"is missing {esquema}")
        casos["otro esquema que usd-core no conoce"] = (lambda j: j.AddAppliedSchema("PhysxJointAPI"), "has PhysxJointAPI")
        for que, (romper, motivo) in casos.items():
            with self.subTest(que), con(romper):
                self.falla("usd", motivo)

    def test_a_un_motor_sin_datos_le_sobran(self):
        escribir = usd.escribir

        def roto(r, carpeta, destino):
            r.cuerpos["tibia"].junta.dinamica = robot.Dinamica(1e-3, 1e-2, 1e-2, 5.0)
            rutas = escribir(r, carpeta, destino)
            r.cuerpos["tibia"].junta.dinamica = None
            return rutas
        with mock.patch.object(usd, "escribir", roto), self.assertRaises(Fallo) as f:
            self.hacer(ficheros("pata"), False, "usd")
        self.assertIn("has NewtonJointAPI", f.exception.texto)
        del_xml = mjcf.escribir
        for atributo, campo in (("armature", "dof_armature"), ("frictionloss", "dof_frictionloss"), ("damping", "dof_damping")):
            with self.subTest(atributo), self.assertRaises(Fallo) as f, mock.patch.object(
                    mjcf, "escribir", lambda r, a=atributo: del_xml(r).replace("<joint ", f'<joint {a}="1e-9" ')):
                self.hacer(None, False, "mjcf")
            self.assertIn(campo, f.exception.texto)


if __name__ == "__main__":
    unittest.main()
