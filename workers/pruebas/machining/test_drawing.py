"""The dimensioned drawing: what it says is right, and it can be read."""
import json
import re
import unittest

from talos_trabajadores.comun.solido import cq
from talos_trabajadores.machining import drawing as D
from talos_trabajadores.machining import features, library
from talos_trabajadores.machining.library import catalog

KINDS = {"visible", "hidden", "centre", "dimension", "section", "stock", "jaw", "tool"}


def drawn(shape, declared=None):
    f = features.find(shape, declared or {})
    d, holes = D.part_drawing_and_holes(shape, f)
    return f, d, holes


def texts(d, lang="en") -> list:
    return [getattr(t["text"], lang) for t in d["texts"]]


def boxes(d, lang) -> list:
    """Where each text is, with letters 0.6 as wide as they are tall."""
    out = []
    for t in d["texts"]:
        s, w = t["size"], 0.6 * t["size"] * len(getattr(t["text"], lang))
        x0 = {"start": 0, "middle": -w / 2, "end": -w}[t["anchor"]]
        x, y = t["x"], t["y"]
        if t["angle"] == -90:                                     # reads upwards
            out.append((getattr(t["text"], lang), x - 0.75 * s, y - x0 - w, x + 0.05 * s, y - x0))
        else:
            out.append((getattr(t["text"], lang), x + x0, y - 0.75 * s, x + x0 + w, y + 0.05 * s))
    return out


def numbers(d) -> list:
    """Every point of every path."""
    out = []
    for p in d["paths"]:
        for cmd, args in re.findall(r"([MLAZ])([^MLAZ]*)", p["d"]):
            v = [float(x) for x in args.split()]
            out += [(v[-2], v[-1])] if v else []
    return out


class Drawing(unittest.TestCase):
    def well_formed(self, d):
        self.assertEqual(set(d), {"size", "paths", "texts"})
        for p in d["paths"]:
            self.assertEqual(set(p), {"d", "kind"})
            self.assertIn(p["kind"], KINDS)
            self.assertRegex(p["d"], r"^M[MLAZ0-9 .-]+$")
        for t in d["texts"]:
            self.assertEqual(set(t), {"x", "y", "text", "anchor", "size", "angle"})
        w, h = d["size"]
        for x, y in numbers(d):
            self.assertTrue(-0.01 <= x <= w + 0.01 and -0.01 <= y <= h + 0.01, (x, y, d["size"]))
        for lang in ("en", "es"):
            b = boxes(d, lang)
            for i, (a, x0, y0, x1, y1) in enumerate(b):
                self.assertTrue(x0 >= -0.01 and y0 >= -0.01 and x1 <= w + 0.01 and y1 <= h + 0.01, (a, d["size"]))
                for c, u0, v0, u1, v1 in b[i + 1:]:
                    self.assertFalse(x0 < u1 and u0 < x1 and y0 < v1 and v0 < y1, f"«{a}» is on top of «{c}»")

    def test_plate(self):
        w = cq.Workplane("XY").box(40, 30, 6, centered=False)
        for x, y in ((5, 5), (35, 5), (35, 25), (5, 25)):
            w = w.cut(cq.Workplane("XY").center(x, y).circle(1.25).extrude(6))
        w = w.cut(cq.Workplane("XY").workplane(offset=2).center(20, 15).circle(11).extrude(4))
        declared = {(x, y, 6): {"thread": "M3"} for x in (5, 35) for y in (5, 25)}
        f, d, holes = drawn(w.val().wrapped, {**declared, (20, 15, 6): {"fit": "H7"}})
        self.well_formed(d)
        for t in ("40", "30", "6", "4× M3", "Ø22 H7, 4 deep", "5", "35", "20", "15", "25"):
            self.assertIn(t, texts(d))
        self.assertIn("Ø22 H7, 4 de hondo", texts(d, "es"))
        self.assertEqual(set(holes), {h.id for h in f.holes})
        xs = sorted({round(holes[h.id][0], 1) for h in f.holes if h.d_mm < 3})
        self.assertAlmostEqual(xs[1] - xs[0], 60, delta=0.2)              # 30 mm at 2:1
        self.assertIn("Scale 2:1", " ".join(texts(d)))

    def test_first_angle(self):
        """An L: the plan goes under the front view and the left side to its right, with the back next to the front view."""
        w = cq.Workplane("XY").box(40, 30, 5, centered=False).union(cq.Workplane("XY").box(8, 30, 20, centered=False))
        w = w.cut(cq.Workplane("YZ").center(6, 12).circle(2).extrude(8)).cut(cq.Workplane("XY").center(30, 22).circle(2).extrude(5))
        f, d, holes = drawn(w.val().wrapped)
        self.well_formed(d)
        side = holes[next(h.id for h in f.holes if abs(h.axis[0]) == 1)]
        top = holes[next(h.id for h in f.holes if h.axis[2] == 1)]
        self.assertGreater(side[0], top[0])
        self.assertLess(side[1], top[1])
        titles = {t["text"].en: (t["x"], t["y"]) for t in d["texts"]}
        self.assertGreater(titles["Top"][1], titles["Front"][1])
        self.assertGreater(titles["Left side"][0], titles["Front"][0])

    def test_hidden_line_under_a_visible_one_is_not_drawn(self):
        _, d, _ = drawn(cq.Workplane("XY").box(40, 30, 6).val().wrapped)
        self.assertEqual([p for p in d["paths"] if p["kind"] == "hidden"], [])
        self.assertEqual(sum(p["d"].count("M") for p in d["paths"] if p["kind"] == "visible"), 3)        # three closed rectangles

    def test_from_the_other_side_is_said(self):
        w = cq.Workplane("XY").box(40, 30, 6, centered=False).cut(cq.Workplane("XY").center(10, 10).circle(3).extrude(2))
        _, d, _ = drawn(w.val().wrapped)
        self.assertIn("Ø6, 2 deep (other side)", texts(d))

    def test_library_can_be_read(self):
        for part in catalog.PARTS:
            for measure in ("default", "max"):
                with self.subTest(part["id"], measure=measure):
                    shape, declared = library.make(part["id"], {p["id"]: p[measure] for p in part["params"]})
                    f, d, holes = drawn(shape, declared)
                    self.well_formed(d)
                    self.assertEqual(set(holes), {h.id for h in f.holes})
                    self.assertLess(len(json.dumps([p["d"] for p in d["paths"]])), 150_000)

    def test_thumb(self):
        for ident in ("hip_plate", "spur_gear"):
            t = D.thumb(library.make(ident, {})[0])
            self.assertEqual(t["texts"], [])
            self.assertEqual({p["kind"] for p in t["paths"]}, {"visible"})
            self.assertLessEqual(len(json.dumps(t)), 6144)
            self.assertGreater(len(json.dumps(t)), 300)


if __name__ == "__main__":
    unittest.main()
