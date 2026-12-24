"""The judge of what is published (judge_exported.py): each number of `export.json`, and the origin of `trainable.json`, broken."""

from __future__ import annotations

import copy
import json
import shutil
from unittest import mock

from pxr import Sdf

from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.exportar import exportado, judge_exported

from ._comun import ConProyecto, declaracion, proyecto
from .test_dinamica import measured_biped, plain_biped


class JudgeExported(ConProyecto):
    def judged(self, files: dict, fmt: str, options: dict | None = None) -> tuple:
        """What the judge gets when `files` are exported: (a copy of the folder, the rest, its export.json, its trainable.json)."""
        got, judge = {}, judge_exported.judge

        def note(folder, *rest):
            # the copy of the project does not outlive the export
            got.update(folder=shutil.copytree(folder, self.t / "good"), rest=[*rest[:-1], copy.copy(rest[-1])])
            if rest[-1] is not None:
                got["rest"][-1].raiz = shutil.copytree(rest[-1].raiz, self.t / "project")
            return judge(folder, *rest)
        with mock.patch.object(judge_exported, "judge", note):
            self.hacer(files, False, fmt, options)
        return got["folder"], got["rest"], *(json.loads(p.read_bytes()) if p.exists() else None
                                             for p in (got["folder"] / "export.json", got["folder"] / "trainable.json"))

    def falls(self, folder, rest, name: str, x: dict, breaks: dict):
        """`breaks`: what → (how to break `x`, what is said)."""
        good = (folder / name).read_bytes()
        judge_exported.judge(folder, *rest)
        for what, (change, says) in breaks.items():
            y = copy.deepcopy(x)
            change(y)
            self.assertNotEqual(x, y)
            (folder / name).write_text(json.dumps(y), encoding="utf-8")
            with self.subTest(what), self.assertRaises(Fallo) as e:
                judge_exported.judge(folder, *rest)
            self.assertEqual("mismatch", e.exception.codigo)
            self.assertIn(says, e.exception.texto)
        (folder / name).write_bytes(good)

    def test_every_number_of_a_trainable_robot_with_some_motors_measured(self):
        folder, rest, x, y = self.judged(measured_biped(("s_cadera_i", "s_tobillo_d")), "usd", {"entrenable": "para_entrenar.json"})

        def motor(field, change):
            return lambda x: x["motors"]["list"][1].update({field: change(x["motors"]["list"][1][field])})
        self.falls(folder, rest, "export.json", x, {
            "the step": (lambda x: x["step"].update(s=x["step"]["s"] * 2), "`step.s`"),
            **{field: (motor(field, lambda v: v * (1 + 1e-6)), f"`{field}` of") for field in judge_exported.OF_A_MOTOR},
            "the error at full torque": (motor("error_at_max_torque_deg", lambda v: 5), "`error_at_max_torque_deg` of"),
            "whose it is": (motor("component", lambda v: "s_cadera_d"), "`component` of"),
            "the datasheet": (motor("datasheet", lambda v: "XL430"), "`datasheet` of"),
            "measured by whom": (motor("sources", lambda v: []), "`sources` of"),
            "how sure it is": (motor("statuses", lambda v: ["measured"]), "`statuses` of"),
            "one motor less": (lambda x: x["motors"]["list"].pop(), "does not list the motors"),
            "no motors": (lambda x: x.pop("motors"), "does not list the motors"),
            "a millimetre in the base": (lambda x: x["base"]["origin_m"].__setitem__(0, x["base"]["origin_m"][0] + 0.001), "`base.origin_m`"),
            "a base without height": (lambda x: x["base"]["origin_m"].pop(), "`base.origin_m`"),
            "another base": (lambda x: x["base"].update(body="pata_i"), "is not the free base"),
            "another prim": (lambda x: x["base"].update(prim="pata_i"), "is not the free base"),
            "another file": (lambda x: x.update(file="robot.xml"), "`file` is robot.xml"),
            "no base": (lambda x: x.pop("base"), "only for a robot whose base is free"),
            "the hull, 0.1 µm": (lambda x: x["parts"][0].update(hull_shortfall_mm=x["parts"][0]["hull_shortfall_mm"] + 1e-4),
                                 "`hull_shortfall_mm` of"),
            "the hull of a part, unsaid": (lambda x: x["parts"][0].pop("hull_shortfall_mm"), "does not go in the parts"),
            "another declaration": (lambda x: x["trainable"].update(sha256="0" * 64), "is not the declaration")})

        def without(word):
            return lambda y: y["origin"].update(assumptions=[t for t in y["origin"]["assumptions"] if word not in t])
        self.falls(folder, rest, "trainable.json", y, {
            "another version": (lambda y: y["origin"].update(version="0"), "in its version"),
            "another tool": (lambda y: y["origin"].update(tool="by hand"), "is not this tool"),
            "no assumptions": (lambda y: y["origin"].update(assumptions=[]), "does not say the declaration"),
            "who declared it": (without("sha256"), "does not say the declaration"),
            "the loads": (without("pila"), "does not say the load pila")})
        self.header(folder, rest, "does not ask for RK4")

    def header(self, folder, rest, says: str):
        """The header of the USD, the other way round: it asks for RK4 only when some motor has no damping."""
        usd = folder / "robot.usdc"
        layer = Sdf.Layer.OpenAsAnonymous(str(usd))
        layer.comment = "" if "rk4" in layer.comment.lower() else 'SolverMuJoCo(model, integrator="rk4")'
        usd.unlink()
        layer.Export(str(usd))
        with self.assertRaises(Fallo) as e:
            judge_exported.judge(folder, *rest)
        self.assertIn(says, e.exception.texto)

    def test_what_push_each_other_when_it_stands_is_said(self):
        d = declaracion()
        for j in d["joints"]:
            j["pose_deg"] = 12 if j["id"].startswith("cadera") else 0                  # legs inwards: the feet run into each other
        folder, rest, _, y = self.judged({**plain_biped(), "declared.json": json.dumps(d).encode()}, "usd", {"entrenable": "declared.json"})
        self.assertTrue([t for t in y["origin"]["assumptions"] if "pie_d" in t])
        self.falls(folder, rest, "trainable.json", y, {
            "unsaid": (lambda y: y["origin"]["assumptions"].pop(), "push each other when it stands"),
            "another amount": (lambda y: y["origin"]["assumptions"].append(y["origin"]["assumptions"].pop().replace("(", "(1")), "push each other")})

    def test_with_the_base_fixed_too(self):
        for fmt, name, says in (("mjcf", "pata", None), ("usd", "rodilla", "asks for RK4")):
            with self.subTest(fmt):
                folder, rest, x, _ = self.judged(proyecto(name), fmt)
                self.falls(folder, rest, "export.json", x, {
                    "the step": (lambda x: x["step"].update(s=0.01), "`step.s`"),
                    "a hull": (lambda x: x["parts"][0].update(hull_shortfall_mm=0), "does not go in the parts"),
                    **({} if says else {"motors nobody measured": (lambda x: x.update(motors={"list": []}), "does not list the motors")})})
                if says:
                    self.header(folder, rest, says)
                for d in (self.p, self.t / "good", self.t / "project"):
                    shutil.rmtree(d, ignore_errors=True)

    def test_what_the_judge_does_not_pass_is_not_left(self):
        save = exportado.guardar
        with mock.patch.object(exportado, "guardar", lambda folder, x: save(folder, {**x, "step": {**x["step"], "s": 0.004}})), \
                self.assertRaises(Fallo) as e:
            self.hacer(proyecto("rodilla"), False, "mjcf")
        self.assertIn("`step.s` is 0.004 s and the step that was tested is 0.002 s", e.exception.texto)
        self.assertFalse(any((self.p / "exported").glob("assembly*")))
