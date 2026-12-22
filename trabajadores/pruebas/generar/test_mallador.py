"""gmsh como programa aparte: dónde se busca, qué se le escribe, qué se lee y qué se contesta si no puede."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cadquery as cq
import numpy as np
from generar._comun import RAIZ, requiere_gmsh

from talos_trabajadores.generar import mallador
from talos_trabajadores.generar.fallos import Fallo

CUBO = """$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
5
1 0 0 0
2 1 0 0
5 0 1 0
6 0 0 1
9 7 7 7
$EndNodes
$Elements
1
1 4 2 1 1 1 2 5 6
$EndElements
"""


class Mallador(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="mallador_")
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)

    def programa(self, texto: str) -> str:
        p = self.t / "gmsh"
        p.write_text("#!/bin/sh\n" + texto)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return str(p)

    def test_ningun_fichero_de_talos_importa_gmsh(self):
        for carpeta in ("trabajadores/talos_trabajadores", "scripts", "probetas", "contratos"):
            for f in (RAIZ / carpeta).rglob("*.py"):
                for linea in f.read_text(encoding="utf-8").splitlines():
                    self.assertFalse(linea.strip().startswith(("import gmsh", "from gmsh")), f"{f}: {linea}")

    def test_con_talos_gmsh_puesta_no_se_busca_otro(self):
        with mock.patch.dict(os.environ, {mallador.VARIABLE: str(self.t / "no_esta")}):
            self.assertIsNone(mallador.localizar())
        p = self.programa("echo 4.15.2")
        with mock.patch.dict(os.environ, {mallador.VARIABLE: p}):
            self.assertEqual(p, mallador.localizar())
            self.assertEqual("4.15.2", mallador.version(p))

    def test_un_gmsh_que_no_arranca_se_dice(self):
        for texto in ("echo 'ModuleNotFoundError: no module named gmsh'; exit 0", "exit 3"):
            with self.assertRaises(Fallo) as e:
                mallador.version(self.programa(texto))
            self.assertEqual("sin_gmsh", e.exception.codigo)

    def test_lee_solo_los_nodos_de_los_tetraedros(self):
        p, t = mallador.leer_msh(CUBO)
        self.assertEqual([[0, 1, 2, 3]], t.tolist())
        self.assertEqual([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], p.tolist())

    def test_una_malla_rota_o_sin_tetraedros_no_se_lee(self):
        for malo in ("", CUBO.replace("$EndNodes", ""), CUBO.replace("$Elements\n1\n1 4 2 1 1 1 2 5 6", "$Elements\n0"),
                     CUBO.replace("1 4 2 1 1 1 2 5 6", "1 2 2 1 1 1 2 5 6"), CUBO.replace("9 7 7 7\n", "")):
            with self.assertRaises(Fallo) as e:
                mallador.leer_msh(malo)
            self.assertEqual("sin_malla", e.exception.codigo)

    def test_si_gmsh_no_puede_se_dice_en_llano(self):
        (self.t / "pieza.step").write_text("nada")
        with self.assertRaises(Fallo) as e:
            mallador.mallar(self.programa("echo mal >&2; exit 1"), self.t, 1.0, [], "m")
        self.assertEqual(("sin_malla", 1), (e.exception.codigo, e.exception.salida))

    def test_una_malla_enorme_se_rehace_mas_gruesa_y_al_final_se_deja(self):
        (self.t / "pieza.step").write_text("nada")
        (self.t / "malla.txt").write_text(CUBO)
        p = self.programa('cp malla.txt "$4"')
        with mock.patch.object(mallador, "TETRAEDROS_MAX", 0.5), self.assertRaises(Fallo) as e, \
                mock.patch.object(mallador, "_una", wraps=mallador._una) as una:
            mallador.mallar(p, self.t, 1.0, [], "m")
        self.assertEqual("demasiado_detalle", e.exception.codigo)
        tamanos = [c.args[2] for c in una.call_args_list]
        self.assertEqual(sorted(tamanos), tamanos)
        self.assertEqual(4, len(tamanos))

    @requiere_gmsh
    def test_malla_un_step_de_verdad_y_mas_fina_donde_se_pide(self):
        cq.exporters.export(cq.Workplane("XY").box(20, 20, 5, centered=False), str(self.t / "pieza.step"))
        fina = mallador.Fina(np.array([10.0, 10, 2.5]), np.array([0.0, 0, 1]), 3.0, 3.0, 0.8)
        x, t, h = mallador.mallar(mallador.localizar(), self.t, 4.0, [fina], "m")
        self.assertEqual(4.0, h)
        a = x[t]
        v = np.abs(np.linalg.det(a[:, 1:] - a[:, :1])) / 6
        self.assertAlmostEqual(2000, v.sum(), places=6)
        r = np.linalg.norm(a.mean(axis=1)[:, :2] - 10, axis=1)
        self.assertLess(np.median(v[r < 2]), np.median(v[r > 6]) / 10)
        self.assertEqual([], [f for f in os.listdir(self.t) if f.endswith(".msh")])


if __name__ == "__main__":
    unittest.main()
