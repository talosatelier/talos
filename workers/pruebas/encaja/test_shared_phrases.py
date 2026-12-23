"""Phrases of the receipt that the code itself looks for: if one side is reworded and the other is not, this fails."""

from __future__ import annotations

import unittest

from talos_trabajadores.encaja import recibo

MEASURED = {"parts": 2, "components": 0, "screws": 1}


class MeasuredOnAMesh(unittest.TestCase):
    def test_with_an_stl_part_the_receipt_says_that_the_meshes_are_measured_too_and_nothing_else_changes(self):
        step = recibo.alcance(MEASURED)["does_not_cover"]
        mesh = recibo.alcance(MEASURED, en_malla=1)["does_not_cover"]
        [on_step] = [x for x in recibo.NO_CUBRE if x.startswith("nothing is printed or assembled for real")]
        on_mesh = on_step.replace("on the STEP files and the datasheets", "on the STEP files, the STL meshes and the datasheets")
        self.assertNotEqual(on_step, on_mesh)
        self.assertEqual((step.count(on_step), step.count(on_mesh)), (1, 0))
        self.assertEqual((mesh.count(on_step), mesh.count(on_mesh)), (0, 1))
        self.assertEqual(mesh[-len(recibo.NO_CUBRE):], [on_mesh if x == on_step else x for x in recibo.NO_CUBRE])


if __name__ == "__main__":
    unittest.main()
