"""How far a contact is from what is drawn of its part, and what the rules say of one that is in the air."""
import math
import unittest

from talos_trabajadores.electronics import drawn, library, rules

from . import kit as K
from .kit import Kit

LOOKS = {"colour": "#222222", "metal": False}
BATTERY = {"kind": "box", "at": [0, 0, 0], "size_mm": [74, 35, 45], "radius_mm": 1, **LOOKS}


def block(at, size):
    return {"kind": "box", "at": at, "size_mm": size, "radius_mm": 0, **LOOKS}


def bar(at, axis, d, long):
    return {"kind": "cylinder", "at": at, "axis": axis, "d_mm": d, "length_mm": long, **LOOKS}


def plug(ident="X", at=(0, 0, 0), out=(0, 0, 1), along=(1, 0, 0), ways=2, family="XT60", pitch=7.2):
    return {"id": ident, "family": family, "ways": ways, "rows": 1, "at": list(at), "out": list(out), "along": list(along), "pitch_mm": pitch}


def plate(*placed, outline=((-20, -10), (20, -10), (20, 10), (-20, 10))):
    return {"outline": [list(p) for p in outline], "thickness_mm": 1.6, "colour": "#1f5fa8", "holes": [], "placed": list(placed)}


def soldered(at, size, rotation=0, side="top", ref="U1"):
    return {"ref": ref, "package": "MODULE", "value": "", "at": list(at), "rotation": rotation, "side": side, "size_mm": list(size)}


def cell(at=(0, 0, 22.5), shapes=(BATTERY,), **more):
    """A battery that is a box, with its plug there."""
    return {**K.battery(), "shapes": list(shapes), "connectors": [plug(at=at, **more)]}


class Away(unittest.TestCase):
    def far(self, connector, shapes=(), board=None, way=1, model=None):
        part = {"model": model, "shapes": list(shapes), "board": board, "connectors": [connector]}
        got = drawn.away(part, [(connector["id"], way)])
        return None if got is None else got[0]

    def one(self, at, **more):
        return self.far(plug(at=at, ways=1, pitch=0, family="leads"), **more)

    def test_a_box(self):
        for at, far in (((0, 0, 0), 0), ((37, 17.5, 22.5), 0), ((0, 0, 30.6), 8.1), ((40, 0, 0), 3), ((40, 21.5, 0), 5), ((-39, -19.5, -23.5), 3)):
            with self.subTest(at):
                self.assertAlmostEqual(self.one(at, shapes=[BATTERY]), far, 6)

    def test_a_cylinder_whichever_way_it_goes(self):
        lies = bar([10, 0, 0], [1, 0, 0], 4, 20)                    # from 0 to 20, 2 around
        for at, far in (((10, 1, 0), 0), ((-3, 0, 0), 3), ((25, 0, 1), 5), ((10, 0, 6), 4), ((-3, 6, 0), 5), ((10, 3, 4), 3)):
            with self.subTest(at):
                self.assertAlmostEqual(self.one(at, shapes=[lies]), far, 6)
        s = math.sqrt(0.5)
        self.assertAlmostEqual(self.one((6 * s, 6 * s, 0), shapes=[bar([0, 0, 0], [s, s, 0], 2, 4)]), 4, 6)

    def test_the_nearest_one_counts(self):
        self.assertAlmostEqual(self.one((0, 0, 30.6), shapes=[BATTERY, block([0, 0, 40], [2, 2, 2])]), 8.1, 6)
        self.assertAlmostEqual(self.one((0, 0, 30.6), shapes=[BATTERY, block([0, 0, 35], [2, 2, 2])]), 3.4, 6)

    def test_a_board_with_what_is_on_its_two_sides(self):
        for at, far in (((0, 0, 0), 0), ((0, 0, -1.6), 0), ((0, 0, 7), 7), ((0, 0, -7.6), 6), ((23, 14, 0), 5), ((23, 0, 4), 5)):
            with self.subTest(at):
                self.assertAlmostEqual(self.one(at, board=plate()), far, 6)
        tall = plate(soldered((10, 0), (8, 2, 6)), soldered((-10, 0), (8, 2, 6), 90, "bottom", "U2"))
        for at, far in (((13, 0, 7), 1), ((13, 4, 6), 3), ((-10, 3, -7.6), 0), ((-6, 0, -7.6), 3), ((-10, 0, 6), 6)):
            with self.subTest(at):
                self.assertAlmostEqual(self.one(at, board=tall), far, 6)

    def test_a_board_that_is_not_a_rectangle(self):
        ell = plate(outline=((0, 0), (40, 0), (40, 10), (10, 10), (10, 40), (0, 40)))
        for at, far in (((30, 30, 0), 20), ((5, 35, 0), 0), ((13, 14, 0), 3), ((-3, -4, 0), 5)):
            with self.subTest(at):
                self.assertAlmostEqual(self.one(at, board=ell), far, 6)
                self.assertAlmostEqual(self.one(at, board={**ell, "outline": ell["outline"][::-1]}), far, 6)

    def test_a_plug_of_a_board_brings_its_own_body(self):
        """The page draws it from its mouth back, so its contacts may stand over the board, or out of its edge, as much as that."""
        for family, height in (("header-2.54", 8.5), ("XT30", 9.6), ("JST-PH", 6.75), ("XT60", 18), ("XT90", 27)):
            with self.subTest(family):
                self.assertEqual(self.far(plug(at=(0, 0, height), family=family), board=plate()), 0)
        self.assertAlmostEqual(self.far(plug(at=(0, 0, 30), family="JST-PH"), board=plate()), 20, 6)
        self.assertAlmostEqual(self.far(plug(at=(0, 0, 9.6), family="usb-a"), board=plate()), 9.6, 6)       # of this one, its body is in its shapes
        out = {"out": (1, 0, 0), "along": (0, 1, 0)}
        self.assertEqual(self.far(plug(at=(40, 0, 2), family="XT90", **out), board=plate()), 0)
        self.assertEqual(self.far(plug(at=(20, 0, 5.15), family="XT90", **out), board=plate()), 0)          # lying on it, its contacts are in the middle of its body
        self.assertAlmostEqual(self.far(plug(at=(20, 0, 16), family="XT90", **out), board=plate()), 10.8, 6)
        self.assertAlmostEqual(self.far(plug(at=(20, 0, 16), family="usb-a", **out), board=plate()), 16, 6)
        self.assertAlmostEqual(self.far(plug(at=(50, 0, 0), family="JST-PH", **out), board=plate()), 20, 6)
        self.assertAlmostEqual(self.far(plug(at=(50, 0, 0), family="JST-PH", out=(-1, 0, 0), along=(0, 1, 0)), board=plate()), 30, 6)     # its body goes away from it
        self.assertAlmostEqual(self.far(plug(at=(0, 0, -20), family="JST-PH", out=(0, 0, -1)), board=plate()), 8.4, 6)
        thin = plate(outline=((-2, -10), (2, -10), (2, 10), (-2, 10)))
        self.assertEqual(self.far(plug(at=(8, 0, 0), family="XT60", **out), board=thin), 0)                 # it goes over the board from side to side

    def test_a_plug_of_what_is_not_a_board_does_not(self):
        self.assertAlmostEqual(self.far(plug(at=(0, 0, 30.6)), shapes=[BATTERY]), 8.1, 6)

    def test_each_way_by_itself(self):
        k = plug(at=(33.4, 0, 22.5), ways=4, pitch=7.2)
        part = {"model": None, "shapes": [BATTERY], "board": None, "connectors": [k]}
        for got, far in zip(drawn.away(part, [("X", i) for i in (1, 2, 3, 4)]), (0, 0, 0, 7.2)):
            self.assertAlmostEqual(got, far, 6)

    def test_nothing_drawn(self):
        self.assertIsNone(self.one((0, 0, 0)))
        self.assertIsNone(self.one((0, 0, 0), model="models/x.glb"))
        self.assertIsNone(self.one((0, 0, 0), shapes=[BATTERY], model="models/x.glb"))        # with a solid, they are not drawn


class InTheAir(unittest.TestCase):
    def robot(self, b):
        return Kit(b=b, l=K.board()).fed("l").wired()

    def test_a_plug_over_a_box(self):
        kit = self.robot(cell((0, 0, 30.6)))
        found, = kit.findings
        self.assertEqual((found["code"], found["level"]), ("contact_in_the_air", "warning"))
        self.assertEqual(kit.lit("contact_in_the_air"), {"b", "b:X.1", "b:X.2"})
        for tongue, words in (("en", ("«b»", "X", "8.1 mm", "assumed", "draw what holds it")), ("es", ("«b»", "X", "8,1 mm", "supuesto", "dibuja lo que lo sujeta"))):
            for word in words:
                self.assertIn(word, found["text"][tongue])

    def test_the_right_ones_beside_it(self):
        neck = block([0, 0, 27], [16, 8, 9])
        for name, b in (("on the box", cell()), ("out of the box, with its body", cell((0, 0, 30.6), (BATTERY, neck))), ("a little out", cell((0, 0, 27)))):
            with self.subTest(name):
                self.assertEqual(self.robot(b).findings, [])

    def test_a_board_whose_plugs_stand_out(self):
        for at, out, along, family in (((0, 0, 8.5), (0, 0, 1), (1, 0, 0), "header-2.54"), ((0, 0, 9.6), (0, 0, 1), (1, 0, 0), "XT30"), ((25, 0, 2.5), (1, 0, 0), (0, 1, 0), "JST-PH")):
            with self.subTest(family):
                self.assertEqual(self.robot({**K.battery(), "board": plate(), "shapes": [], "connectors": [plug(at=at, out=out, along=along, family=family, pitch=2)]}).findings, [])

    def test_of_what_has_nothing_drawn_it_is_not_known(self):
        kit = self.robot(cell(shapes=()))
        found, = kit.findings
        self.assertEqual((found["code"], found["level"]), ("not_checkable", "info"))
        self.assertIn("«b»", found["text"]["en"])
        self.assertIn("in the air", found["text"]["en"])
        self.assertEqual(kit.lit("not_checkable"), {"b"})

    def test_a_plug_that_nobody_uses_is_not_said(self):
        b = cell()
        b["connectors"].append(plug("Y", (0, 0, 90), ways=1, pitch=0))
        b["pins"].append(K.pin("Y.1", "gpio", "passive"))
        b["banks"][0]["left"].append("Y.1")
        self.assertEqual(self.robot(b).findings, [])

    def test_the_same_part_twice_is_said_of_both(self):
        l = {**K.board(), "shapes": [block([0, 0, -30], [10, 10, 10])]}
        kit = Kit(b=K.battery(), l1=l, l2="board").fed("l1", "l2").wired()
        found, = kit.of("contact_in_the_air", "warning")
        self.assertIn("«l1»", found["text"]["en"])
        self.assertEqual(kit.lit("contact_in_the_air"), {"l1", "l2", *(f"{x}:J.{i}" for x in ("l1", "l2") for i in (1, 2))})

    def test_none_of_the_library_is_in_the_air(self):
        for p in library.parts().values():
            ways = [tuple(q["id"].rsplit(".", 1)) for q in p["pins"]]
            far = drawn.away(p, [(plug, int(way)) for plug, way in ways])
            with self.subTest(p["id"]):
                self.assertIsNotNone(far)
                self.assertEqual({w: round(float(mm), 1) for w, mm in zip(ways, far) if mm > rules.NEAR_MM}, {})


class InAnotherHole(unittest.TestCase):
    """What a wire that is drawn on the wrong contact is said, whatever its line says."""
    def drawn(self, to, l=None, pins=("l:J.1",), more=(), **path):
        kit = Kit(b=K.battery(), f=K.two_ways("fuse", "fuse"), l=l or K.board()).net("a", "power", "b:X.1", "f:A.1").net("o", "power", "f:B.1", *pins).net("g", "ground", "b:X.2", "l:J.2", *more).wired(12)
        w = next(w for w in kit.design["wires"] if w["id"] == path.get("of", "w0"))
        w["path_mm"] = [w["path_mm"][0], kit.at(to) if isinstance(to, str) else to]
        return kit

    def test_a_wire_on_the_other_side_of_a_fuse_goes_round_it(self):
        self.assertFalse(self.drawn("f:A.1").of("wire_off_its_contact"))
        kit = self.drawn("f:B.1")
        found, = kit.of("wire_off_its_contact")
        self.assertEqual((found["level"], kit.lit("wire_off_its_contact")), ("error", {"w0", "f:A.1", "f:B.1"}))
        for tongue in ("en", "es"):
            for word in ("«w0»", "f:A.1", "f:B.1"):
                self.assertIn(word, found["text"][tongue])

    def test_two_contacts_that_are_one_line_are_one_place(self):
        l = K.board("l", K.pin("J.3", "ground", "passive", 0), links=[("ground", "J.2", "J.3")])
        kit = self.drawn("l:J.3", l, of="w2")                       # the ground of the board, on its other contact of ground, that nothing goes to
        self.assertEqual([w["to"] for w in kit.design["wires"] if w["id"] == "w2"], ["l:J.2"])
        self.assertFalse(kit.of("wire_off_its_contact"))

    def test_a_wire_that_gets_to_no_contact_is_in_no_hole(self):
        """Its end is 30 mm from everything, and the contact of another line happens to be the least far one."""
        kit = self.drawn("f:A.1")
        own, other = kit.at("f:A.1"), kit.at("f:B.1")
        away = [(b - a) / math.dist(own, other) for a, b in zip(own, other)]
        for mm, level in ((rules.NEAR_MM - 1, "error"), (rules.NEAR_MM + 1, "warning"), (30, "warning")):
            with self.subTest(mm):
                found, = self.drawn([b + mm * u for b, u in zip(other, away)]).of("wire_off_its_contact")
                self.assertEqual((found["level"], "f:B.1" in {a["id"] for a in found["at"]}), (level, level == "error"))

    def test_a_wire_that_has_no_path_yet_is_in_no_hole(self):
        kit = self.drawn("f:A.1")
        w = kit.design["wires"][0]
        w["path_mm"] = [kit.at("l:J.1")] * 2
        self.assertEqual({f["level"] for f in kit.of("wire_off_its_contact")}, {"warning"})


if __name__ == "__main__":
    unittest.main()
