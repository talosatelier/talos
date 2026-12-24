"""Code of `aguanta` that used to decide by how a text starts («peso de …», «carga …», «corte …», «un solo …»). Now each
load carries the id of its mass (None: what a cut brings), each load point the id of its load, and the text of a part
that only carries its own weight is one constant. Here the real writers go through the real readers: if one side goes
back to a text of its own, or the two drift apart, this fails; without it, the receipt would just get other numbers."""

from __future__ import annotations

import types
import unittest
from unittest import mock

import numpy as np
from talos_trabajadores.aguanta import cinematica as CI
from talos_trabajadores.aguanta import operacion as O

G = np.array([0.0, 0.0, -9.80665])
ARM, FOOT = 40.0, 60.0             # g


def mass(ident: str, kind: str, grams: float, center) -> types.SimpleNamespace:
    return types.SimpleNamespace(id=ident, tipo=kind, nodo="arm", masa_g=grams, centro_mm=np.array(center, dtype=float))


class OneLoadPoint(unittest.TestCase):
    """The part `arm`, with a declared load `foot`, hanging from the cut `servo–arm`."""

    def setUp(self):
        link = types.SimpleNamespace(junta=None)
        L = types.SimpleNamespace(
            c={"base": "servo", "parts": [{"id": "arm"}],
               "payloads": [{"id": "foot", "on": "arm", "position_mm": [0, 50, 0]}]},
            cuerpos={"link": link}, cuerpo=lambda pid: "link")
        self.ctx = O.Contexto(None, L, None, [mass("arm", "part", ARM, (0, 20, 0)), mass("foot", "payload", FOOT, (0, 50, 0))],
                              {"cases": [], "joints": []}, {}, {}, {}, G, 1.0, 1.0)
        self.P = CI.Postura(L.cuerpos, {})
        for name, value in (("_cuerpo_del_corte", "link"), ("_en_tornillos", [])):
            p = mock.patch.object(O, name, lambda *a, value=value: value)
            p.start()
            self.addCleanup(p.stop)

    def cut(self, times: float) -> dict:
        """The cut that holds the part, `times` the force it takes to balance its weight."""
        kg = (ARM + FOOT) / 1000
        moment = -sum(np.cross(np.array([0, y, 0]) / 1000, g / 1000 * G) for g, y in ((ARM, 20), (FOOT, 50)))
        return {"between": ["servo", "arm"], "on_body": "arm", "from_body": "servo", "statically_indeterminate": False, "joint": None,
                "point_mm": [0, 0, 0], "force_n": list(-times * kg * G), "moment_nm": list(times * moment),
                "interfaces": [{"component_part": None, "connections": []}]}

    def loads(self, times: float = 1.0) -> list:
        return O._cargas_de_pieza(self.ctx, None, "arm", self.P, [self.cut(times)])

    def test_only_the_weight_of_the_part_itself_is_split_at_a_station(self):
        before = self.loads()
        loose = types.SimpleNamespace(centro=np.array([0.0, 30.0, 0.0]), fraccion=0.25)
        after = O._con_su_peso(before, "arm", loose)
        self.assertEqual([k.masa for k in after], [None, "arm", "foot"])
        cut, own, foot = after
        self.assertIs(cut, before[0])
        self.assertIs(foot, before[2])
        np.testing.assert_allclose(own.fuerza, 0.25 * ARM / 1000 * G)
        np.testing.assert_allclose(own.punto, loose.centro)
        # and what comes out can be split again
        again = O._con_su_peso(after, "arm", loose)[1]
        np.testing.assert_allclose(again.fuerza, 0.25 ** 2 * ARM / 1000 * G)

    def test_a_declared_load_that_enters_through_two_branches_is_shared_between_them(self):
        [point] = O._puntos_de_carga(self.ctx, "arm")
        point["goes_in"] = [np.array([-5.0, 50.0, 0.0]), np.array([5.0, 50.0, 0.0])]
        loads = self.loads()
        O._repartir_cargas(types.SimpleNamespace(puntos=[point]), loads)
        self.assertEqual([len(k.tornillos) for k in loads], [0, 0, 2])
        np.testing.assert_allclose(sum(x.fuerza for x in loads[2].tornillos), FOOT / 1000 * G)

    def test_a_part_that_only_carries_its_weight_is_told_apart_from_one_that_carries_more(self):
        for times, only_weight in ((1.0, True), (3.0, False)):
            with self.subTest(times=times), \
                    mock.patch.object(O, "_cortes_que_pasan", lambda case, times=times: [self.cut(times)]):
                self.ctx.a_mirar.clear()
                self.ctx.vistos.clear()
                row = O._sin_tramo(self.ctx, [types.SimpleNamespace(id="hold", postura={}, delta=None)], "arm")
                # the force is that of the cut, not that of a weight
                self.assertAlmostEqual(row["force_n"], times * (ARM + FOOT) / 1000 * 9.80665, places=5)
                self.assertEqual([x["type"] for x in self.ctx.a_mirar], [] if only_weight else ["part_not_held_anywhere"])
                [without] = O._por_pieza(self.ctx, [row])["not_calculated"]
                self.assertEqual("only carries its weight" in without["reason"], only_weight, without)
                self.assertEqual("(part_not_held_anywhere)" in without["reason"], not only_weight, without)


if __name__ == "__main__":
    unittest.main()
