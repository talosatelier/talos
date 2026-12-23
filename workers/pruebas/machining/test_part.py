"""Where the part comes from: the project's assembly, the library or a file of the person."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import ezdxf
import numpy as np

from talos_trabajadores.comun import solido as S
from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.machining import part as P
from talos_trabajadores.machining.model import PartRef

cq = S.cq


def plate():
    return cq.Workplane("XY").box(40, 30, 6, centered=False).faces(">Z").workplane(origin=(10, 12, 6)).hole(5)


class Project(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.outside = self.dir / "elsewhere"
        self.project = self.dir / "robot"
        for d in (self.outside, self.project / "piezas"):
            d.mkdir(parents=True)

    def step(self, w, path: Path) -> Path:
        cq.exporters.export(w, str(path), "STEP")
        return path

    def fails(self, code, f, *args):
        with self.assertRaises(Fallo) as e:
            f(*args)
        self.assertEqual(e.exception.codigo, code)
        self.assertTrue(e.exception.text.en and e.exception.text.es)
        self.assertEqual(e.exception.texto, e.exception.text.es)
        return e.exception

    def assembly(self, solid: str, name="pierna", part="femur"):
        (self.project / f"{name}.json").write_text(json.dumps(
            {"formato": "talos-conjunto/1", "nombre": name,
             "piezas": [{"id": part, "solido": solid, "colocacion": {"posicion_mm": [0, 0, 0]}}]}))
        return PartRef("assembly", assembly=name, id=part)


class FromAssembly(Project):
    def test_step(self):
        file = self.step(plate(), self.project / "piezas/femur.step")
        x = P.load(self.assembly("piezas/femur.step"), self.project)
        self.assertEqual((x.name.en, x.name.es, x.solid, x.declared), ("femur", "femur", "piezas/femur.step", {}))
        self.assertEqual(x.sha256, hashlib.sha256(file.read_bytes()).hexdigest())
        self.assertAlmostEqual(S.medidas(x.shape)["volumen_mm3"], 7200 - np.pi * 6.25 * 6, places=2)

    def test_a_mesh_is_not_a_solid(self):
        (self.project / "piezas/femur.stl").write_bytes(b"solid x\nendsolid x\n")
        self.assertIn("STL", self.fails("part_unreadable", P.load, self.assembly("piezas/femur.stl"), self.project).text.en)

    def test_cut_file_and_several_solids(self):
        file = self.step(plate(), self.project / "piezas/femur.step")
        ref = self.assembly("piezas/femur.step")
        file.write_bytes(file.read_bytes()[:-400])
        self.fails("part_unreadable", P.load, ref, self.project)
        two = cq.Compound.makeCompound([plate().val(), plate().val().moved(cq.Location(cq.Vector(0, 0, 50)))])
        self.step(cq.Workplane(two), file)
        self.assertIn("2", self.fails("part_unreadable", P.load, ref, self.project).text.en)

    def test_what_is_not_there(self):
        self.fails("part_unreadable", P.load, self.assembly("piezas/no.step"), self.project)
        self.step(plate(), self.outside / "x.step")
        self.fails("part_unreadable", P.load, self.assembly("../elsewhere/x.step"), self.project)
        self.assembly("piezas/femur.step")
        self.fails("peticion_mala", P.load, PartRef("assembly", assembly="pierna", id="tibia"), self.project)
        self.fails("peticion_mala", P.load, PartRef("assembly", assembly="brazo", id="tibia"), self.project)
        self.fails("peticion_mala", P.load, PartRef("assembly", id="tibia"), self.project)
        self.fails("peticion_mala", P.load, PartRef("other", id="tibia"), self.project)


class Imported(Project):
    def dxf(self, draw, name="placa.dxf", units=4) -> str:
        doc = ezdxf.new(units=units)
        draw(doc.modelspace(), doc)
        doc.saveas(self.outside / name)
        return P.import_file(self.project, self.outside / name)

    def volume(self, name, thickness=5.0) -> float:
        x = P.load(PartRef("imported", id=name, thickness_mm=thickness), self.project)
        self.assertEqual(x.solid, f"machining/imported/{name}")
        return S.medidas(x.shape)["volumen_mm3"]

    def test_step(self):
        name = P.import_file(self.project, self.step(plate(), self.outside / "Mi pieza (v2).STEP"))
        self.assertEqual(name, "Mi_pieza_v2.step")
        self.assertAlmostEqual(self.volume(name, None), 7200 - np.pi * 6.25 * 6, places=2)

    def test_same_name(self):
        a = self.step(plate(), self.outside / "a.step")
        self.assertEqual([P.import_file(self.project, a) for _ in range(2)], ["a.step", "a.step"])
        self.step(cq.Workplane("XY").box(1, 2, 3), a)
        self.assertEqual([P.import_file(self.project, a) for _ in range(2)], ["a_2.step", "a_2.step"])
        self.assertEqual(sorted(p.name for p in (self.project / "machining/imported").iterdir()), ["a.step", "a_2.step"])

    def test_folder_that_cannot_be_written(self):
        a = self.step(plate(), self.outside / "a.step")
        folder = self.project / "machining/imported"
        folder.mkdir(parents=True)
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        self.fails("sin_permiso", P.import_file, self.project, a)

    def test_names_that_are_not_names(self):
        self.step(plate(), self.outside / "x.step")
        for bad in ("../../elsewhere/x.step", "/etc/passwd", "", ".x.step", "x.stl", "no.step"):
            with self.subTest(bad):
                self.fails("part_unreadable" if bad == "no.step" else "peticion_mala", P.load, PartRef("imported", id=bad), self.project)
        (self.outside / "x.stl").write_bytes(b"x")
        self.fails("part_unreadable", P.import_file, self.project, self.outside / "x.stl")
        self.fails("part_unreadable", P.import_file, self.project, self.outside / "nothing.step")
        odd = self.step(plate(), self.outside / "ñ¿?.step")
        self.assertEqual(P.import_file(self.project, odd), "n.step")

    def test_a_link_that_leaves_the_project(self):
        self.step(plate(), self.outside / "x.step")
        (self.project / "machining/imported").mkdir(parents=True)
        (self.project / "machining/imported/x.step").symlink_to(self.outside / "x.step")
        self.fails("part_unreadable", P.load, PartRef("imported", id="x.step"), self.project)

    def test_dxf_contours(self):
        def draw(m, _):
            m.add_lwpolyline([(0, 0), (40, 0), (40, 30), (0, 30)], close=True)
            m.add_circle((10, 12), 2.5)
            m.add_text("PLACA")
        x = P.load(PartRef("imported", id=self.dxf(draw), thickness_mm=6), self.project)
        self.assertAlmostEqual(S.medidas(x.shape)["volumen_mm3"], 7200 - np.pi * 6.25 * 6, places=2)
        self.assertEqual([n.code for n in x.notices], ["dxf_ignored"])

    def test_dxf_loose_lines_arcs_and_blocks(self):
        def draw(m, doc):
            m.add_line((5, 0), (40, 0)), m.add_line((40, 0), (40, 30)), m.add_line((40, 30), (0, 30.0004)), m.add_line((0, 30), (0, 5))
            m.add_arc((5, 5), 5, 180, 270)
            doc.blocks.new("H").add_circle((0, 0), 2.5)
            m.add_blockref("H", (10, 12))
        self.assertAlmostEqual(self.volume(self.dxf(draw), 6), (1200 - 25 * (1 - np.pi / 4) - np.pi * 6.25) * 6, delta=0.2)

    def test_dxf_seen_from_behind(self):
        def draw(m, _):
            m.add_lwpolyline([(0, 0), (40, 0), (40, 30), (0, 30)], close=True)
            m.add_circle((-10, 12), 2.5, dxfattribs={"extrusion": (0, 0, -1)})        # at x = 10 of the drawing
        self.assertAlmostEqual(self.volume(self.dxf(draw), 6), 7200 - np.pi * 6.25 * 6, places=2)

    def test_dxf_in_inches_and_without_units(self):
        def draw(m, _):
            m.add_lwpolyline([(0, 0), (1, 0), (1, 1), (0, 1)], close=True)
        self.assertAlmostEqual(self.volume(self.dxf(draw, "inch.dxf", units=1), 1), 25.4 ** 2, places=3)
        x = P.load(PartRef("imported", id=self.dxf(draw, "none.dxf", units=0), thickness_mm=1), self.project)
        self.assertEqual([n.code for n in x.notices], ["dxf_without_units"])

    def test_dxf_that_cannot_be(self):
        def square(m, _):
            m.add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)], close=True)

        def opened(m, _):
            m.add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)])

        def two(m, _):
            square(m, _)
            m.add_circle((50, 0), 5)
        name = self.dxf(square)
        self.assertIn("thick", self.fails("peticion_mala", P.load, PartRef("imported", id=name), self.project).text.en)
        for what, draw in (("open", opened), ("two", two), ("empty", lambda m, _: None)):
            with self.subTest(what):
                self.fails("part_unreadable", P.load, PartRef("imported", id=self.dxf(draw, f"{what}.dxf"), thickness_mm=2), self.project)
        (self.outside / "junk.dxf").write_bytes(b"\x00\xff not a drawing")
        junk = P.import_file(self.project, self.outside / "junk.dxf")
        self.fails("part_unreadable", P.load, PartRef("imported", id=junk, thickness_mm=2), self.project)


class FromLibrary(Project):
    def test_hash_is_of_what_was_asked(self):
        def sha(**params):
            return P.load(PartRef("library", id="spur_gear", params=params), self.project).sha256
        self.assertEqual(sha(), sha())
        self.assertNotEqual(sha(), sha(width=6))
        x = P.load(PartRef("library", id="spur_gear"), self.project)
        self.assertIsNone(x.solid)
        self.assertTrue(x.declared)

    def test_unknown(self):
        self.fails("peticion_mala", P.load, PartRef("library", id="nothing"), self.project)


class Meshes(unittest.TestCase):
    def test_closed_and_close_to_the_solid(self):
        shape = plate().val().wrapped
        v, t = P.mesh(shape)
        m = P.manifold(shape)
        self.assertEqual(m.num_tri(), len(t))
        volume = S.medidas(shape)["volumen_mm3"]
        self.assertAlmostEqual(m.volume(), volume, delta=np.pi * 5 * 6 * 0.01)
        r = np.hypot(v[:, 0] - 10, v[:, 1] - 12)
        self.assertAlmostEqual(float(r.min()), 2.5, places=6)

    def test_stl(self):
        shape = plate().val().wrapped
        with tempfile.TemporaryDirectory() as t:
            P.write_stl(shape, Path(t) / "part.stl")
            m = S.leer_stl(Path(t) / "part.stl", "part.stl")
            self.assertTrue(S.resumen_malla(m)["cerrada"])
            self.assertAlmostEqual(m.volume, P.manifold(shape).volume(), places=1)
            self.assertEqual([p.name for p in Path(t).iterdir()], ["part.stl"])


if __name__ == "__main__":
    unittest.main()
