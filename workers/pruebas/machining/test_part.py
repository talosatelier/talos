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
from talos_trabajadores.machining.model import Notice, PartRef

cq = S.cq
REPO = Path(__file__).resolve().parents[3]


def plate():
    return cq.Workplane("XY").box(40, 30, 6, centered=False).faces(">Z").workplane(origin=(10, 12, 6)).hole(5)


class Project(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.outside = self.dir / "elsewhere"
        self.project = self.dir / "robot"
        for d in (self.outside, self.project / "parts"):
            d.mkdir(parents=True)

    def step(self, w, path: Path) -> Path:
        cq.exporters.export(w, str(path), "STEP")
        return path

    def fails(self, code, f, *args):
        with self.assertRaises(Fallo) as e:
            f(*args)
        self.assertEqual(e.exception.codigo, code)
        self.assertTrue(e.exception.text.en and e.exception.text.es)
        self.assertEqual(e.exception.texto, e.exception.text.en)
        return e.exception

    def assembly(self, solid: str, name="pierna", part="femur"):
        (self.project / f"{name}.json").write_text(json.dumps(
            {"format": "talos-assembly/1", "name": name,
             "parts": [{"id": part, "solid": solid, "placement": {"position_mm": [0, 0, 0]}}]}))
        return PartRef("assembly", assembly=name, id=part)


class FromAssembly(Project):
    def test_step(self):
        file = self.step(plate(), self.project / "parts/femur.step")
        x = P.load(self.assembly("parts/femur.step"), self.project)
        self.assertEqual((x.name.en, x.name.es, x.solid, x.declared), ("femur", "femur", "parts/femur.step", {}))
        self.assertEqual(x.sha256, hashlib.sha256(file.read_bytes()).hexdigest())
        self.assertAlmostEqual(S.medidas(x.shape)["volume_mm3"], 7200 - np.pi * 6.25 * 6, places=2)

    def test_the_assembly_of_the_contract(self):
        """The example that the contract gives, as it is: if a field had another name, there would be no part."""
        (self.project / "knee.json").write_bytes((REPO / "contracts/examples/assembly_knee.json").read_bytes())
        self.step(plate(), self.project / "parts/muslo.step")
        x = P.load(PartRef("assembly", assembly="knee", id="muslo"), self.project)
        self.assertEqual((x.name.en, x.solid), ("muslo", "parts/muslo.step"))
        self.fails("bad_request", P.load, PartRef("assembly", assembly="knee", id="servo_rodilla"), self.project)

    def test_a_project_of_before_is_refused(self):
        """One whose files still have their names in Spanish, as the converter gets it: a failure, not an assembly without parts."""
        before = REPO / "workers/pruebas/convert/before/conjunto.json"
        (self.project / "knee.json").write_bytes(before.read_bytes())
        self.fails("bad_request", P.load, PartRef("assembly", assembly="knee", id="muslo"), self.project)

    def test_a_mesh_is_not_a_solid(self):
        (self.project / "parts/femur.stl").write_bytes(b"solid x\nendsolid x\n")
        self.assertIn("STL", self.fails("part_unreadable", P.load, self.assembly("parts/femur.stl"), self.project).text.en)

    def test_cut_file_and_several_solids(self):
        file = self.step(plate(), self.project / "parts/femur.step")
        ref = self.assembly("parts/femur.step")
        file.write_bytes(file.read_bytes()[:-400])
        self.fails("part_unreadable", P.load, ref, self.project)
        two = cq.Compound.makeCompound([plate().val(), plate().val().moved(cq.Location(cq.Vector(0, 0, 50)))])
        self.step(cq.Workplane(two), file)
        self.assertIn("2", self.fails("part_unreadable", P.load, ref, self.project).text.en)

    def test_what_is_not_there(self):
        self.fails("part_unreadable", P.load, self.assembly("parts/no.step"), self.project)
        self.step(plate(), self.outside / "x.step")
        self.fails("part_unreadable", P.load, self.assembly("../elsewhere/x.step"), self.project)
        self.assembly("parts/femur.step")
        self.fails("bad_request", P.load, PartRef("assembly", assembly="pierna", id="tibia"), self.project)
        self.fails("bad_request", P.load, PartRef("assembly", assembly="brazo", id="tibia"), self.project)
        self.fails("bad_request", P.load, PartRef("assembly", id="tibia"), self.project)
        self.fails("bad_request", P.load, PartRef("other", id="tibia"), self.project)

    def test_a_name_the_schema_does_not_let_through(self):
        """The names of an assembly of someone else end up in the comments of the G-code."""
        self.step(plate(), self.project / "parts/femur.step")
        for bad in ("femur) M3 (", "Femur", "femur\n", "1femur", "", "fémur"):
            with self.subTest(bad):
                self.fails("bad_request", P.load, self.assembly("parts/femur.step", part=bad), self.project)
        self.assertEqual(P.load(self.assembly("parts/femur.step", part="femur_2"), self.project).name.en, "femur_2")

    def test_hash_changes_only_with_the_part(self):
        self.step(plate(), self.project / "parts/femur.step")
        ref = self.assembly("parts/femur.step")
        looked = P.load(ref, self.project).sha256
        self.assertEqual(P.load(ref, self.project).sha256, looked)
        self.step(plate().edges("|Z").chamfer(1), self.project / "parts/femur.step")
        self.assertNotEqual(P.load(ref, self.project).sha256, looked)


class Imported(Project):
    def dxf(self, draw, name="placa.dxf", units=4) -> str:
        doc = ezdxf.new(units=units)
        draw(doc.modelspace(), doc)
        doc.saveas(self.outside / name)
        return P.import_file(self.project, self.outside / name)

    def volume(self, name, thickness=5.0) -> float:
        x = P.load(PartRef("imported", id=name, thickness_mm=thickness), self.project)
        self.assertEqual(x.solid, f"machining/imported/{name}")
        return S.medidas(x.shape)["volume_mm3"]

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
        self.fails("no_permission", P.import_file, self.project, a)

    def test_names_that_are_not_names(self):
        self.step(plate(), self.outside / "x.step")
        for bad in ("../../elsewhere/x.step", "/etc/passwd", "", ".x.step", "x.stl", "no.step"):
            with self.subTest(bad):
                self.fails("part_unreadable" if bad == "no.step" else "bad_request", P.load, PartRef("imported", id=bad), self.project)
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
        self.assertAlmostEqual(S.medidas(x.shape)["volume_mm3"], 7200 - np.pi * 6.25 * 6, places=2)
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

    def rectangle(self, m, **attribs):
        m.add_lwpolyline([(0, 0), (40, 0), (40, 30), (0, 30)], close=True, dxfattribs=attribs)

    def left_out(self, draw, name="placa.dxf") -> Notice:
        """Reads it, checks that it is the rectangle with its Ø5 and gives back what it says of the rest."""
        x = P.load(PartRef("imported", id=self.dxf(draw, name), thickness_mm=6), self.project)
        self.assertAlmostEqual(S.medidas(x.shape)["volume_mm3"], 7200 - np.pi * 6.25 * 6, places=2)
        self.assertEqual([n.code for n in x.notices], ["dxf_ignored"])
        return x.notices[0]

    def test_dxf_layers_that_are_not_seen(self):
        def draw(m, doc):
            self.rectangle(m)
            m.add_circle((10, 12), 2.5)
            doc.layers.add("FROZEN").freeze()
            doc.layers.add("OFF").off()
            doc.layers.add("NOT_PRINTED").dxf.plot = 0
            for k, layer in enumerate(("FROZEN", "off", "NOT_PRINTED", "Defpoints")):                   # their names have no case
                m.add_circle((20 + 5 * k, 20), 2, dxfattribs={"layer": layer})
            m.add_circle((30, 5), 2, dxfattribs={"invisible": 1})
            block = doc.blocks.new("H")
            block.add_circle((0, 0), 1)                                     # on "0": it is where the block is put
            m.add_blockref("H", (20, 5), dxfattribs={"layer": "FROZEN"})
            m.add_blockref("H", (25, 5), dxfattribs={"layer": "OFF"})
            doc.blocks.new("G").add_circle((0, 0), 1, dxfattribs={"layer": "OFF"})
            m.add_blockref("G", (35, 5))
        text = self.left_out(draw).text
        self.assertIn("8", text.en)
        self.assertIn("8", text.es)

    def test_dxf_with_everything_hidden_says_so(self):
        def draw(m, doc):
            doc.layers.add("CUT").off()
            self.rectangle(m, layer="CUT")
        e = self.fails("part_unreadable", P.load, PartRef("imported", id=self.dxf(draw), thickness_mm=6), self.project)
        self.assertIn("layers", e.text.en)

    def test_dxf_dimensions_and_leaders(self):
        def draw(m, doc):
            self.rectangle(m)
            m.add_circle((10, 12), 2.5)
            m.add_linear_dim(base=(0, -8), p1=(0, 0), p2=(40, 0)).render()
            m.add_diameter_dim(center=(10, 12), radius=2.5, angle=45).render()
            m.add_leader([(10, 14.5), (20, 40), (25, 40)])
        self.assertIn("3", self.left_out(draw).text.en)

    def test_dxf_centre_lines(self):
        def draw(m, doc):
            doc.linetypes.add("CENTER", [2.0, 1.25, -0.25, 0.25, -0.25])
            doc.layers.add("FINE", linetype="CENTER")
            m.add_circle((10, 12), 2.5, dxfattribs={"layer": "FINE"})                                    # closed: it is a contour
            self.rectangle(m)
            m.add_line((5, 12), (15, 12), dxfattribs={"linetype": "center"})
            m.add_line((10, 7), (10, 17), dxfattribs={"layer": "FINE"})
            m.add_line((0, 15), (40, 15), dxfattribs={"layer": "Ejes"})                                  # touches the contour
            m.add_line((0, 0), (40, 30), dxfattribs={"layer": "01-CENTRELINES"})                         # and this one, at its corners
        self.assertIn("4", self.left_out(draw).text.en)

    def test_dxf_open_contour_says_its_layer(self):
        def draw(m, doc):
            self.rectangle(m)
            m.add_lwpolyline([(10, 10), (20, 10), (20, 20)], dxfattribs={"layer": "GRABADO"})
        e = self.fails("part_unreadable", P.load, PartRef("imported", id=self.dxf(draw), thickness_mm=6), self.project)
        self.assertIn("GRABADO", e.text.en)
        self.assertIn("GRABADO", e.text.es)

    def test_dxf_arc_of_a_whole_turn(self):
        for name, start, end in (("a", 0, 360), ("b", 90, 90), ("c", 30, 390)):
            def draw(m, _):
                self.rectangle(m)
                m.add_arc((10, 12), 2.5, start, end)
            with self.subTest(name):
                self.assertAlmostEqual(self.volume(self.dxf(draw, f"{name}.dxf"), 6), 7200 - np.pi * 6.25 * 6, places=2)

    def test_dxf_points_drawn_as_curves_are_nothing(self):
        def draw(m, _):
            self.rectangle(m)
            m.add_circle((10, 12), 0), m.add_arc((10, 12), 0, 0, 90), m.add_line((5, 5), (5, 5))
        self.assertAlmostEqual(self.volume(self.dxf(draw), 6), 7200, places=2)

    def test_dxf_that_makes_occt_fail(self):
        """Whatever it raises has to say that it is the drawing, not the program."""
        for name, odd in (("not_a_number", lambda m: m.add_circle((float("nan"), 12), 2)),
                          ("huge", lambda m: m.add_circle((1e300, 12), 1e300)),
                          ("flat_spline", lambda m: m.add_spline([(5, 5), (5, 5), (5, 5)])),
                          ("crossed", lambda m: m.add_lwpolyline([(2, 2), (30, 24), (30, 2), (2, 24)], close=True))):
            def draw(m, _):
                self.rectangle(m)
                odd(m)
            with self.subTest(name):
                e = self.fails("part_unreadable", P.load, PartRef("imported", id=self.dxf(draw, f"{name}.dxf"), thickness_mm=6), self.project)
                self.assertNotIn("CAD", e.text.en)

    def test_hash_of_a_drawing_is_that_of_its_file(self):
        """The app looks at the file to say whether the part of a plan has changed; the thickness goes apart, in the request."""
        name = self.dxf(lambda m, _: self.rectangle(m))
        whole = hashlib.sha256((self.project / P.IMPORTED / name).read_bytes()).hexdigest()
        for thickness in (6, 6.0, 8):
            x = P.load(PartRef("imported", id=name, thickness_mm=thickness), self.project)
            self.assertEqual((x.solid, x.sha256), (f"{P.IMPORTED}/{name}", whole))

    def test_dxf_that_cannot_be(self):
        def square(m, _):
            m.add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)], close=True)

        def opened(m, _):
            m.add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)])

        def two(m, _):
            square(m, _)
            m.add_circle((50, 0), 5)
        name = self.dxf(square)
        self.assertIn("thick", self.fails("bad_request", P.load, PartRef("imported", id=name), self.project).text.en)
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
        self.fails("bad_request", P.load, PartRef("library", id="nothing"), self.project)


class Meshes(unittest.TestCase):
    def test_closed_and_close_to_the_solid(self):
        shape = plate().val().wrapped
        v, t = P.mesh(shape)
        m = P.manifold(shape)
        self.assertEqual(m.num_tri(), len(t))
        volume = S.medidas(shape)["volume_mm3"]
        self.assertAlmostEqual(m.volume(), volume, delta=np.pi * 5 * 6 * 0.01)
        r = np.hypot(v[:, 0] - 10, v[:, 1] - 12)
        self.assertAlmostEqual(float(r.min()), 2.5, places=6)

    def test_from_a_rectangle_to_a_circle(self):
        """A sound solid whose mesh at the first step strays more than it may, and at half of it does not."""
        for name, w in (("up", cq.Workplane("XY").rect(40, 20).workplane(offset=15).circle(8).loft()),
                        ("down", cq.Workplane("XY").circle(8).workplane(offset=15).rect(40, 20).loft())):
            with self.subTest(name=name):
                self.assertTrue(w.val().isValid())
                m = P.manifold(w.val().wrapped)
                self.assertAlmostEqual(m.volume(), w.val().Volume(), delta=0.01 * w.val().Area())
                self.assertLess(m.num_tri(), 40000)                             # with 194 000 a plan takes more than 4 GB
                v, t = P.mesh(w.val().wrapped)
                self.assertEqual(len(t), m.num_tri())
                some = np.concatenate([v[::97], v[t[::97]].mean(axis=1)])
                off = max(w.val().distance(cq.Vertex.makeVertex(*map(float, p))) for p in some)
                self.assertLess(off, P.TOLERANCE)

    def test_if_there_is_no_mesh_the_part_is_not_to_blame(self):
        from unittest import mock

        from talos_trabajadores.encaja import malla
        with mock.patch.object(malla.Mixto, "malla", side_effect=malla.MallaRota("no")) as tried, self.assertRaises(Fallo) as e:
            P.manifold(plate().val().wrapped)
        self.assertEqual((e.exception.codigo, tried.call_count), ("part_unreadable", len(P.FINER)))
        self.assertIn("may well be right", e.exception.text.en)
        self.assertIn("Puede que la pieza esté bien", e.exception.text.es)

    def test_stl(self):
        shape = plate().val().wrapped
        with tempfile.TemporaryDirectory() as t:
            P.write_stl(shape, Path(t) / "part.stl")
            m = S.leer_stl(Path(t) / "part.stl", "part.stl")
            self.assertTrue(S.resumen_malla(m)["closed"])
            self.assertAlmostEqual(m.volume, P.manifold(shape).volume(), places=1)
            self.assertEqual([p.name for p in Path(t).iterdir()], ["part.stl"])


if __name__ == "__main__":
    unittest.main()
