"""cutting_data.json: every figure has a source that exists, ranges are in order and units are plausible."""
import json
import math
import unittest
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "talos_trabajadores" / "machining" / "data" / "cutting_data.json"
MATERIALS = {"al6061", "al7075", "pom", "brass", "steel", "mdf", "cfrp"}
COOLANTS = {"flood", "mist", "air", "vacuum", "dry"}
DATA = json.loads(FILE.read_text(encoding="utf-8"))


def ids(value):
    return [value] if isinstance(value, str) else list(value or [])


def nodes(value, path="$"):
    """Every dict of the file, with where it is."""
    if isinstance(value, dict):
        yield path, value
        for key, inner in value.items():
            yield from nodes(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from nodes(inner, f"{path}[{i}]")


class CuttingData(unittest.TestCase):
    def test_format_and_materials(self):
        self.assertEqual(DATA["format"], "talos-cutting-data/1")
        self.assertEqual(set(DATA["materials"]), MATERIALS)

    def test_every_source_named_exists_and_has_a_link(self):
        for path, node in nodes({k: v for k, v in DATA.items() if k != "sources"}):
            for key in ("source", "density_source", "kc_source", "table_source"):
                for i in ids(node.get(key)):
                    self.assertIn(i, DATA["sources"], f"{path}.{key}")
        for i, source in DATA["sources"].items():
            self.assertTrue(source["url"].startswith("https://"), i)
            self.assertTrue(source["title"] and source["publisher"] and source["where"] and source["accessed"], i)

    def test_every_block_with_figures_has_a_source_and_an_empty_one_says_why(self):
        figures = ("vc_m_min", "fz_mm", "f_mm_rev", "tap_drill_mm", "upper_um", "od_mm", "medium_mm")
        for path, node in nodes(DATA["materials"]):
            if not any(k in node for k in figures) or ("d_mm" in node and "range" in node):
                continue                                # rows of a table: the source is in their block
            if any(node.get(k) for k in figures):
                self.assertTrue(ids(node.get("source")), path)
            else:
                self.assertTrue(node.get("note"), path)
        for name in ("threads", "clearance_holes_iso273", "iso286_h7", "bearings"):
            self.assertTrue(DATA[name], name)
            for row in DATA[name]:
                self.assertTrue(ids(row["source"]), (name, row))

    def test_ranges_are_in_order(self):
        for path, node in nodes(DATA["materials"]):
            for key in ("vc_m_min", "ap_xd", "ae_xd", "ap_mm", "ae_mm", "range"):
                pair = node.get(key)
                if pair is not None:
                    self.assertEqual(len(pair), 2, f"{path}.{key}")
                    self.assertLessEqual(pair[0], pair[1], f"{path}.{key}")
                    self.assertGreaterEqual(pair[0], 0, f"{path}.{key}")

    def test_units_are_plausible(self):
        for name, material in DATA["materials"].items():
            blocks = [b for rows in material["milling"].values() for b in rows]
            for block in blocks:
                with self.subTest(material=name, use=block["use"], source=block["source"]):
                    if block["vc_m_min"]:
                        self.assertGreaterEqual(block["vc_m_min"][0], 20)
                        self.assertLessEqual(block["vc_m_min"][1], 1200)
                    for row in block["fz_mm"]:
                        self.assertLessEqual(row["range"][1], 0.55)     # the largest published: POM, 1/2 in, 0.533 mm
                        if row["d_mm"]:
                            self.assertGreater(row["range"][0], 0)
                            self.assertLessEqual(row["range"][1], 0.09 * row["d_mm"])
                    diameters = [row["d_mm"] for row in block["fz_mm"] if row["d_mm"]]
                    self.assertEqual(diameters, sorted(set(diameters)))
            for tool in ("hss", "carbide"):
                drill = material["drilling"][tool]
                for row in drill["f_mm_rev"]:
                    if row["d_mm"]:
                        self.assertLessEqual(row["range"][1], 0.15 * row["d_mm"], (name, tool))
            self.assertTrue(0.5 < material["density_g_cm3"] < 9)
            if material["kc11_n_mm2"] is None:
                self.assertTrue(material["kc_note"])
            else:
                self.assertTrue(400 <= material["kc11_n_mm2"] <= 3000 and 0.1 <= material["mc"] <= 0.4)

    def test_each_material_can_be_milled_on_a_router(self):
        for name, material in DATA["materials"].items():
            rows = [b for b in material["milling"]["carbide"] if b["machine_class"] in ("router", "any") and b["fz_mm"]]
            self.assertTrue(rows, name)

    def test_coolant_words_and_the_two_dusty_materials(self):
        for name, material in DATA["materials"].items():
            coolant = material["coolant"]
            words = [w for k in ("preferred", "allowed", "discouraged", "forbidden") for w in coolant[k]]
            self.assertLessEqual(set(words), COOLANTS, name)
            self.assertEqual(len(words), len(set(words)), name)
            self.assertTrue(coolant["why"]["en"] and coolant["why"]["es"] and coolant["source"], name)
        self.assertEqual(set(DATA["materials"]["mdf"]["coolant"]["forbidden"]), {"flood", "mist"})
        self.assertEqual(DATA["materials"]["cfrp"]["coolant"]["preferred"], ["vacuum"])

    def test_threads_agree_with_their_pitch(self):
        clearance = {row["id"]: row for row in DATA["clearance_holes_iso273"]}
        for row in DATA["threads"]:
            self.assertAlmostEqual(row["tap_drill_mm"], row["nominal_mm"] - row["pitch_mm"], delta=0.051)
            self.assertTrue(row["tap_drill_mm"] < row["forming_drill_mm"] < row["nominal_mm"])
            hole = clearance[row["id"]]
            self.assertTrue(row["nominal_mm"] < hole["fine_mm"] < hole["medium_mm"] < hole["coarse_mm"])

    def test_h7_has_no_gaps_and_covers_the_bearings(self):
        rows = DATA["iso286_h7"]
        self.assertEqual((rows[0]["over_mm"], rows[-1]["to_mm"]), (0, 50))
        for before, after in zip(rows, rows[1:]):
            self.assertEqual(before["to_mm"], after["over_mm"])
            self.assertLess(before["upper_um"], after["upper_um"])
        for bearing in DATA["bearings"]:
            self.assertLess(bearing["bore_mm"], bearing["od_mm"])
            self.assertLessEqual(bearing["od_mm"], 50)

    def test_chip_thinning_formula_agrees_with_the_published_table(self):
        for row in DATA["rules"]["chip_thinning"]["table"]:
            ae = row["ae_xd"]
            self.assertAlmostEqual(1 / (2 * math.sqrt(ae - ae * ae)), row["fz"], delta=0.015)

    def test_nobody_is_told_to_wear_gloves_while_the_spindle_turns(self):
        """The same screen asked for gloves against the dust of carbon and forbade them near the spindle."""
        said = [(n["en"], n["es"]) for _, n in nodes(DATA) if isinstance(n.get("en"), str) and "glove" in n["en"].lower()]
        self.assertTrue(said)
        for en, es in said:
            self.assertIn("gloves only to clean, with the spindle stopped", en)
            self.assertIn("guantes solo para limpiar, con el husillo parado", es)

    def test_the_wall_and_the_reaming_allowance_say_what_their_source_does_not(self):
        wall, ream = DATA["rules"]["min_wall_mm"], DATA["rules"]["reaming_allowance_mm"]
        for kind in ("metal", "plastic"):
            self.assertLess(wall["feasible"][kind], wall[kind])
        self.assertEqual([(r["to_mm"], r["mm"]) for r in ream["table"]], [(5, 0.1), (8, 0.15), (16, 0.2), (50, 0.3)])
        self.assertEqual((ream["on"], ream["unverified"]), ("diameter", ["on"]))        # the catalogue does not say on what it is

    def test_the_reaming_chart_is_that_of_the_source(self):
        """Pages 401 and 405: speed, and feed of each range of diameters. Nothing for MDF nor carbon."""
        aluminium, wide, steel = [.15, .20, .20, .25, .30, .40], [.15, .20, .25, .30, .40, .50], [.10, .15, .20, .25, .30, .40]
        want = {"al6061": ((15, aluminium), (40, wide)), "al7075": ((15, aluminium), (40, wide)), "brass": ((20, aluminium), (30, wide)),
                "pom": ((25, aluminium), (40, wide)), "steel": ((12, steel), (20, steel)), "mdf": None, "cfrp": None}
        for name, both in want.items():
            rows = [DATA["materials"][name]["reaming"][k] for k in ("hss_e", "carbide")]
            self.assertEqual([r and (r["vc_m_min"], [x["f"] for x in r["f_mm_rev"]]) for r in rows],
                             [([vc, vc], f) for vc, f in both] if both else [None, None], name)
            for r in filter(None, rows):
                self.assertEqual([x["to_mm"] for x in r["f_mm_rev"]], [5, 8, 12, 16, 30, 50])

    def test_stickout_factors_only_go_down(self):
        rows = DATA["rules"]["stickout"]["table"]
        for before, after in zip(rows, rows[1:]):
            self.assertLess(before["l_d"], after["l_d"])
            for key in ("vc", "fz", "ae"):
                self.assertGreaterEqual(before[key], after[key])


if __name__ == "__main__":
    unittest.main()
