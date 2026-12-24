"""cutting.py: which row is taken, that the sums add up, and that no machine is asked for what it cannot do."""
import itertools
import json
import math
import re
import unittest
from dataclasses import replace
from pathlib import Path

from talos_trabajadores.comun.demostracion import PeticionMala
from talos_trabajadores.machining import cutting as C
from talos_trabajadores.machining.model import MATERIALS, Machine, Tool

DATA = Path(C.__file__).parent / "data"
MACHINES = {m["id"]: Machine(**m["machine"]) for m in json.loads((DATA / "machines.json").read_text(encoding="utf-8"))["machines"]}
ROUTER = Machine("grbl", travel_mm=(800, 800, 120), feed_max_mm_min=4000, plunge_max_mm_min=3000, spindle_w=800)
MILL = Machine("linuxcnc", kind="mill", rpm_min=100, rpm_max=8000, spindle_w=1500, rigidity="medium", rigid_tapping=True)


def flat(d=6.0, z=3, **k):
    return Tool(f"flat-{d:g}", 1, "flat", d, z, **{"flute_length_mm": 3 * d, "stickout_mm": 3 * d, "shank_d_mm": d, **k})


def drill(d, material="carbide", **k):
    return Tool(f"drill-{d:g}", 2, "drill", d, 2, **{"flute_length_mm": 30, "stickout_mm": 35, "shank_d_mm": d, "material": material, **k})


def spot(d=6.0):
    return Tool("spot", 6, "spot", d, 2, 3, 20, d, tip_angle_deg=90)


def ball(d=6.0, **k):
    return Tool("ball", 5, "ball", d, 2, **{"flute_length_mm": 12, "stickout_mm": 18, "shank_d_mm": d, **k})


def over(p) -> list:
    return [n.level for n in p["notices"] if n.code == "over_power"]


def value(p, name):
    return next(f["value"] for f in p["formulas"] if f["name"] == name)


def outside(p) -> list:
    """What is proposed out of what is published without the machine being the reason, as whoever shows it compares it."""
    out, why = [], set(p["limited_by"])
    slow, thin = {"rpm_max", "feed_max", "plunge_max", "power"}, {"feed_max", "plunge_max"}
    for name, under, over in (("vc_m_min", slow, {"rpm_min"}), ("fz_mm", thin, set())):
        lo, hi = p["ranges"].get(name) or (0, math.inf)
        if p[name] < lo and not under & why or p[name] > hi and not over & why:
            out.append((name, p[name], lo, hi))
    for name, e in p["editable"].items():
        for bad, end in ((e["danger_above"] is not None and p[name] > e["danger_above"], "above"),
                         (e["danger_below"] is not None and p[name] < e["danger_below"], "below")):
            if bad:
                out.append((name, p[name], end, e))
    return out


class Rows(unittest.TestCase):
    def test_the_class_of_the_machine_comes_first(self):
        row, _ = C.pick("al6061", flat(), "router", "slot")
        self.assertIn("c3d_shapeoko", C.ids(row["source"]))
        row, _ = C.pick("al6061", flat(), "mill", "slot")
        self.assertEqual(row["source"], "haas_hm42")
        row, _ = C.pick("al6061", flat(z=2), "mill", "slot")
        self.assertEqual(row["source"], "haas_2fl")

    def test_on_a_router_that_bends_the_depth_begins_at_that_of_the_hobby_chart(self):
        for tool in (flat(), flat(3), Tool("o", 1, "o_flute", 6, 1, flute_length_mm=18, stickout_mm=18)):
            with self.subTest(tool=tool.id):
                p = C.parameters("rough", tool, "al6061", ROUTER)
                self.assertAlmostEqual(next(f["value"] for f in p["formulas"] if f["name"] == "ap"), 0.12 * tool.d_mm, delta=0.011)
                self.assertLessEqual(p["ap_mm"], 0.12 * tool.d_mm)

    def test_flutes_and_diameter_have_to_match(self):
        row, said = C.pick("al6061", flat(3), "router", "slot")                  # the router row is only for 6.35 mm
        self.assertEqual((row["source"], said), ("harvey_50010", []))
        row, _ = C.pick("al6061", Tool("o", 1, "o_flute", 6, 1), "router", "general")
        self.assertEqual(row["source"], "amana_oflute")
        row, _ = C.pick("al6061", flat(z=1), "mill", "slot")
        self.assertNotEqual(row["flutes"], 3)

    def test_what_is_not_quite_the_same_is_said(self):
        _, said = C.pick("cfrp", flat(3, z=2), "mill", "slot")
        self.assertIn("row_other_tool", [n.code for n in said])
        _, said = C.pick("al6061", flat(40), "mill", "slot")
        self.assertIn("row_other_diameter", [n.code for n in said])

    def test_every_material_can_be_roughed_on_a_router_and_on_a_mill(self):
        for material in MATERIALS:
            for machine in (ROUTER, MILL):
                with self.subTest(material=material, machine=machine.kind):
                    p = C.parameters("rough", flat(), material, machine)
                    self.assertTrue(p["sources"])
                    self.assertGreater(p["feed_mm_min"], 0)

    def test_feed_per_tooth_is_interpolated_and_never_extrapolated_upwards(self):
        table = [{"d_mm": 4.0, "range": [0.02, 0.04]}, {"d_mm": 8.0, "range": [0.04, 0.08]}]
        self.assertEqual(C.at_diameter(table, 6.0), (0.03, 0.06, True))
        lo, hi, inside = C.at_diameter(table, 12.0)
        self.assertEqual((lo, hi, inside), (0.04, 0.08, False))
        lo, hi, inside = C.at_diameter(table, 2.0)
        self.assertEqual((lo, hi, inside), (0.01, 0.02, False))


class Milling(unittest.TestCase):
    def test_the_sums_of_the_shapeoko_row(self):
        """17500 rpm · 3 flutes · 0.0145 mm for a 1/4 in cutter; at 6 mm, the same cutting speed."""
        p = C.parameters("rough", flat(), "al6061", ROUTER)
        self.assertAlmostEqual(p["rpm"], 1000 * 349 / (math.pi * 6), delta=60)
        self.assertAlmostEqual(p["feed_mm_min"], p["rpm"] * 3 * p["fz_mm"], delta=1)
        self.assertLessEqual(p["fz_mm"], 0.0145)
        self.assertAlmostEqual(p["ap_mm"], 0.12 * 6, delta=0.011)
        self.assertAlmostEqual(p["vc_m_min"], math.pi * 6 * p["rpm"] / 1000, delta=0.5)
        self.assertIn("c3d_shapeoko", p["sources"])

    def test_a_weak_router_never_goes_as_deep_as_the_tool_maker_says(self):
        for tool in (flat(z=2), Tool("o", 1, "o_flute", 6, 1, 18, 18, 6)):
            p = C.parameters("rough", tool, "al6061", ROUTER)
            self.assertLessEqual(p["ap_mm"], 0.12 * 6 + 0.01)
            self.assertIn("c3d_shapeoko", p["sources"])

    def test_the_machine_has_the_last_word(self):
        slow = Machine("grbl", rpm_min=3000, rpm_max=9000, feed_max_mm_min=300, plunge_max_mm_min=60)
        p = C.parameters("rough", flat(3, z=2), "al6061", slow)
        self.assertLessEqual(p["rpm"], 9000)
        self.assertLessEqual(p["feed_mm_min"], 300)
        self.assertLessEqual(p["plunge_mm_min"], 60)
        self.assertLessEqual({"rpm_max", "feed_max", "plunge_max"}, set(p["limited_by"]))

    def test_a_feed_that_does_not_fit_lowers_the_spindle_and_not_the_chip(self):
        p = C.parameters("rough", flat(z=2), "pom", Machine("grbl", rpm_min=3000, rpm_max=24000, feed_max_mm_min=1500))
        q = C.parameters("rough", flat(z=2), "pom", Machine("grbl", rpm_min=5000, rpm_max=24000, feed_max_mm_min=9000))
        self.assertIn("feed_max", p["limited_by"])
        self.assertLess(p["rpm"], q["rpm"])
        self.assertAlmostEqual(p["fz_mm"], q["fz_mm"], delta=0.002)

    def test_steel_on_a_router_is_said_aloud(self):
        for tool in (flat(), flat(z=2)):
            p = C.parameters("rough", tool, "steel", ROUTER)
            self.assertIn("not_recommended", [n.code for n in p["notices"]])
        self.assertNotIn("not_recommended", [n.code for n in C.parameters("rough", flat(), "steel", MILL)["notices"]])

    def test_a_spindle_that_cannot_go_slow_enough_is_said(self):
        p = C.parameters("rough", flat(z=2), "steel", ROUTER)
        self.assertIn("rpm_min", p["limited_by"])
        self.assertIn("too_fast", [n.code for n in p["notices"]])

    def test_caution_is_taken_from_the_depth_and_the_width_and_never_from_the_chip(self):
        """An edge that takes less than what is published rubs, heats and welds the aluminium to itself."""
        short, long = (C.parameters("rough", flat(z=2, stickout_mm=s), "al6061", MILL) for s in (18, 36))
        lowest = C.at_diameter(C.pick("al6061", flat(z=2), "mill", "slot")[0]["fz_mm"], 6)[0]
        for p in (short, long):
            self.assertGreaterEqual(p["fz_mm"], round(lowest, 5))
        self.assertLess(long["ap_mm"], short["ap_mm"])
        self.assertLess(long["ae_mm"], 0.5 * short["ae_mm"])
        self.assertLessEqual(value(long, "Fc") * long["ap_mm"], value(short, "Fc") * short["ap_mm"])
        self.assertIn("mitsubishi_overhang", long["sources"])
        self.assertNotIn("mitsubishi_overhang", short["sources"])
        self.assertIn("long_tool", [n.code for n in long["notices"]])

    def test_chip_thinning_only_where_the_machine_is_stiff(self):
        """7 % of the diameter wide: the published formula gives ×1.96, and never over what is published."""
        self.assertAlmostEqual(C.thinning(6, 0.42), 1.96, delta=0.01)
        self.assertEqual(C.thinning(6, 3.0), 1.0)
        self.assertEqual(C.thinning(6, 5.0), 1.0)
        stiff = Machine("linuxcnc", kind="mill", rpm_min=100, rpm_max=10000, rigidity="high")
        p = C.parameters("contour_finish", flat(z=2), "steel", stiff, geometry={"ae_mm": 0.1})
        self.assertLessEqual(p["fz_mm"], p["ranges"]["fz_mm"][1] + 1e-9)
        self.assertNotIn("kh", " ".join(f["formula"] for f in C.parameters("contour_finish", flat(), "al6061", ROUTER,
                                                                                 geometry={"ae_mm": 0.1})["formulas"]))

    def test_power_and_its_limit(self):
        p = C.parameters("rough", flat(), "al6061", ROUTER)
        kc = value(p, "kc")
        self.assertGreater(kc, 800)                                                # a thin chip takes more than kc1.1
        self.assertAlmostEqual(p["power_w"], p["ap_mm"] * p["ae_mm"] * p["feed_mm_min"] * kc / 60000, delta=1)
        weak = Machine("grbl", rpm_min=1000, rpm_max=10000, spindle_w=20)
        q = C.parameters("rough", flat(z=2), "steel", weak)
        self.assertIn("power", q["limited_by"])
        self.assertLessEqual(q["power_w"], C.SHAFT * C.gives(weak, q["rpm"])[0] + 0.1)

    def test_without_kc_there_is_no_power_and_it_is_said(self):
        for material in ("pom", "mdf", "cfrp"):
            p = C.parameters("rough", flat(), material, ROUTER)
            self.assertIsNone(p["power_w"])
            self.assertIn("no_power_data", [n.code for n in p["notices"]])

    def test_7075_goes_shallower_than_6061(self):
        a, b = (C.parameters("rough", flat(z=2), m, MILL)["ap_mm"] for m in ("al6061", "al7075"))
        self.assertAlmostEqual(b, 0.8 * a, delta=0.02)

    def test_fast_and_final_are_not_the_same(self):
        for kind in ("rough", "contour_finish", "surface_finish"):
            tool = Tool("b", 1, "ball", 6, 2, 18, 18, 6) if kind == "surface_finish" else flat(z=2)
            fast, final = (C.parameters(kind, tool, "al6061", MILL, mode=m) for m in ("fast", "final"))
            self.assertNotEqual((fast["ap_mm"], fast["ae_mm"]), (final["ap_mm"], final["ae_mm"]), kind)

    def test_everything_said_has_a_source_that_exists(self):
        known = C.data()["sources"]
        for material in MATERIALS:
            for kind in ("face", "rough", "contour_finish", "floor_finish", "cutout", "bore", "chamfer"):
                tool = Tool("c", 1, "chamfer", 6, 2, 6, 15, 6, tip_angle_deg=90) if kind == "chamfer" else flat()
                p = C.parameters(kind, tool, material, ROUTER)
                self.assertTrue(p["sources"], (material, kind))
                self.assertLessEqual(set(p["sources"]), set(known), (material, kind))
                for f in p["formulas"]:
                    self.assertEqual(set(f), {"name", "formula", "with", "value", "unit"})
                    self.assertNotRegex(f["formula"] + f["with"], r"[a-z]{4}")                     # symbols: they are not translated


class Published(unittest.TestCase):
    def test_what_we_propose_is_among_what_is_published_unless_the_machine_forbids_it(self):
        """Every kind of step, tool, material, machine and mode."""
        machines = list(MACHINES.values())
        tools = [Tool(**{k: v for k, v in t.items() if k != "name"}) for t in
                 json.loads((DATA / "tools.json").read_text(encoding="utf-8"))["tools"]]
        tools += [flat(z=2, stickout_mm=30), drill(3.3, "hss"), flat(8, z=4, material="hss")]
        kinds = {"flat": [k for k in C.MILLS if k != "surface_finish"], "o_flute": [k for k in C.MILLS if k != "surface_finish"],
                 "ball": ["surface_finish"], "face_mill": ["face"], "drill": ["drill"], "spot": ["spot", "chamfer"], "chamfer": ["chamfer"]}
        tried = 0
        for machine, tool, material, mode in itertools.product([ROUTER, MILL, *machines], tools, MATERIALS, ("fast", "final")):
            for kind in kinds.get(tool.kind, []):
                p = C.parameters(kind, tool, material, machine, mode, {"depth_mm": 6.0, "d_mm": 3 * tool.d_mm})
                if p is not None:
                    tried += 1
                    with self.subTest(kind=kind, tool=tool.id, material=material, machine=machine, mode=mode):
                        self.assertEqual(outside(p), [])
        self.assertGreater(tried, 3000)

    def test_the_feed_of_a_router_of_ten_teeth_is_not_shared_out_among_those_of_an_end_mill(self):
        """Carbon, 3 mm and 2 flutes on a LongMill: 85 mm/min at 12 000 rpm, 0.0035 mm each edge. The one of 2 mm went at 0.023."""
        for name, machine in MACHINES.items():
            thin, small, wide = (C.parameters("rough", t, "cfrp", machine)["fz_mm"] for t in (flat(2, z=2), flat(3, z=2), flat(6, z=2)))
            with self.subTest(name):
                self.assertTrue(thin < small and 0.02 < small < 0.05, (thin, small, wide))
        p = C.parameters("rough", flat(3, z=2), "cfrp", MACHINES["longmill-mk2-30x30"])
        self.assertNotIn("amana_cfrp", p["sources"])
        self.assertEqual([n.level for n in p["notices"] if n.code == "row_other_tool"], ["warning"])
        q = C.parameters("rough", flat(3, z=2), "cfrp", MACHINES["longmill-mk2-30x30"], overrides={"rpm": 12000, "feed_mm_min": 700})
        self.assertNotIn("row_other_tool", [n.code for n in q["notices"]])            # its own figures, written by the person

    def test_a_small_carbide_drill_has_figures_of_its_own_in_steel(self):
        """2.05 mm: 0.067 mm/rev, stretched from the 3 mm of another maker, and "nobody publishes". Harvey: .00205 in/rev at .078 in."""
        for name in ("sherline-5410", "tormach-1100mx", "longmill-mk2-30x30"):
            p = C.parameters("drill", drill(2.05), "steel", MACHINES[name], geometry={"depth_mm": 6})
            with self.subTest(name):
                self.assertAlmostEqual(p["feed_mm_min"] / p["rpm"], 0.0539, delta=0.0005)
                self.assertIn("harvey_20020", p["sources"])
                self.assertNotIn("row_other_diameter", [n.code for n in p["notices"]])

    def test_a_spindle_slowed_down_by_the_feed_of_the_machine_is_said(self):
        """POM with 3 flutes on a Sherline: 860 rpm, 16 m/min, and only `limited_by` knew it."""
        small = MACHINES["sherline-5410"]
        told = {z: next((n for n in C.parameters("rough", flat(6, z=z), "pom", small)["notices"] if n.code == "slow_for_its_feed"), None)
                for z in (1, 3)}
        self.assertIsNone(told[1])                                                  # with one flute there is nothing the person can do
        self.assertRegex(told[3].text.en, r"500 mm/min.* rpm.* m/min.*fewer flutes")
        self.assertRegex(told[3].text.es, r"500 mm/min.* rpm.* m/min.*menos filos")
        self.assertEqual([n.code for n in C.parameters("rough", flat(6, z=3), "pom", MACHINES["tormach-1100mx"])["notices"]
                          if n.code == "slow_for_its_feed"], [])

    def test_the_speeds_published_for_a_hobby_router_are_part_of_the_range_there(self):
        """12 000 rpm in aluminium, for any end mill: under what the makers of a 3 mm one say."""
        p = C.parameters("rough", flat(3, z=2), "al6061", ROUTER)
        self.assertAlmostEqual(p["ranges"]["vc_m_min"][0], math.pi * 3 * 12, delta=0.1)
        self.assertIn("easel_longmill", p["sources"])
        self.assertGreater(C.parameters("rough", flat(3, z=2), "al6061", MILL)["ranges"]["vc_m_min"][0], 80)

    def test_nothing_that_goes_down_in_the_feed_makes_the_tool_bend_more(self):
        """The force of the cut, with the chip that is published, against the one with the chip that the factors asked for."""
        for tool, machine in itertools.product((flat(), flat(3, z=2), flat(z=2, stickout_mm=30)), (ROUTER, MILL)):
            p = C.parameters("rough", tool, "al6061", machine)
            f = next(f for f in p["formulas"] if f["name"] == "fz")
            asked = math.prod(float(x) for x in re.findall(r"[\d.]+", f["with"].split(",")[0]))
            again = C.pick("al6061", tool, machine.kind, "slot")[0]
            first = next(f["value"] for f in p["formulas"] if f["name"] == "ap")
            self.assertGreaterEqual(p["fz_mm"], round(C.at_diameter(again["fz_mm"], tool.d_mm)[0], 5))
            self.assertLessEqual(p["ap_mm"] * p["fz_mm"], first * max(asked, 1e-9) * 1.03, (tool.id, machine.kind))


class Power(unittest.TestCase):
    """A step never asks for more than the spindle gives at that speed without saying so; and if not even for a moment, it is an error."""
    OWN = Machine("linuxcnc", kind="mill", rpm_min=100, rpm_max=10000, plunge_max_mm_min=5000, spindle_w=1500, rigidity="medium")
    METALS = ("al6061", "al7075", "brass", "steel")

    def test_no_step_of_any_kind_asks_for_more_than_the_spindle_gives_there_without_saying_so(self):
        tools = [flat(), flat(3, z=2), flat(10), drill(2.5), drill(4.5), drill(10), drill(4.5, "hss"), drill(12, "hss"), spot(),
                 spot(10), ball()]
        kinds = {"flat": [k for k in C.MILLS if k != "surface_finish"], "ball": ["surface_finish"], "drill": ["drill"], "spot": ["spot"]}
        tried, lowered = 0, 0
        machines = [*MACHINES.items(), ("own", self.OWN), ("router", ROUTER)]
        for (name, machine), tool, material in itertools.product(machines, tools, self.METALS):
            for kind, alone in itertools.product(kinds[tool.kind], (False, True) if tool.kind == "drill" else (False,)):
                p = C.parameters(kind, tool, material, machine, geometry={"depth_mm": 6.0, "d_mm": 2 * tool.d_mm, "alone": alone})
                with self.subTest(kind=kind, tool=tool.id, of=tool.material, material=material, machine=name, alone=alone):
                    tried, lowered = tried + 1, lowered + ("power" in p["limited_by"])
                    self.assertIsNotNone(p["power_w"])
                    always, most, _ = C.gives(machine, p["rpm"])
                    if not over(p):
                        self.assertLessEqual(p["power_w"], always + 0.1)
                    elif kind in ("drill", "spot"):
                        self.assertEqual(over(p), ["error" if p["power_w"] > most + 0.1 else "warning"])
                    self.assertEqual(outside(p), [])
        self.assertGreater(tried, 500)
        self.assertGreater(lowered, 10)

    def test_the_torque_is_looked_at_and_not_only_the_watts(self):
        """554 W at 10 610 rpm fit in "700 W", and are 0.50 N·m: over four times what a hand router gives without stopping."""
        long = MACHINES["longmill-mk2-30x30"]
        p = C.parameters("drill", drill(4.5), "al6061", long, geometry={"depth_mm": 6})
        self.assertEqual(over(p), ["error"])
        self.assertEqual(over(C.parameters("drill", drill(3.3), "al6061", long, geometry={"depth_mm": 6})), ["warning"])
        self.assertEqual(over(C.parameters("drill", drill(2.5), "al6061", long, geometry={"depth_mm": 6})), [])
        p = C.parameters("drill", drill(12, "hss"), "steel", MACHINES["tormach-1100mx"], geometry={"depth_mm": 6})
        self.assertEqual(over(p), ["error"])

    def test_turning_slower_does_not_silence_a_drill_that_asks_for_too_much_torque(self):
        for name, machine in {**MACHINES, "router": ROUTER, "own": self.OWN}.items():
            for tool, material in itertools.product((drill(3.3), drill(4.5), drill(6), spot()), ("al6061", "steel")):
                kind, level = tool.kind, {(): 0, ("warning",): 1, ("error",): 2}
                p = C.parameters(kind, tool, material, machine, geometry={"depth_mm": 6})
                slow = max(machine.rpm_min, 0.5 * p["rpm"])
                turn = p["feed_mm_min"] / p["rpm"]
                if name == "tormach-1100mx" or turn * slow < 5:                    # its curve does give more torque at fewer turns
                    continue
                q = C.parameters(kind, tool, material, machine, geometry={"depth_mm": 6},
                                 overrides={"rpm": slow, "feed_mm_min": turn * slow})
                with self.subTest(machine=name, tool=tool.id, material=material):
                    self.assertGreaterEqual(level[tuple(over(q))], level[tuple(over(p))])

    def test_what_a_spindle_gives_at_each_speed(self):
        tormach, sherline, long = (MACHINES[x] for x in ("tormach-1100mx", "sherline-5410", "longmill-mk2-30x30"))
        self.assertEqual(C.gives(tormach, 10000), (552, 552, True))
        self.assertEqual(C.gives(tormach, 2500), (1490, 1850, True))
        self.assertAlmostEqual(C.gives(tormach, 9500)[0], (552 + 600) / 2, delta=1)
        self.assertAlmostEqual(C.gives(sherline, 2800)[0], 45, delta=1)
        for n in (300, 1400):                                                      # the same torque from there down
            self.assertAlmostEqual(C.gives(sherline, n)[0] / n, 40.7 / 2525, delta=1e-5)
        self.assertEqual(C.gives(long, 25000), (360, 720, False))
        self.assertAlmostEqual(C.gives(long, 12000)[0] / (12000 * math.pi / 30), 0.1375, delta=1e-4)      # N·m
        # of one that nobody publishes: the same torque at any speed
        self.assertEqual(C.gives(ROUTER, 24000), (800, 1600, False))
        self.assertEqual(C.gives(ROUTER, 6000), (200, 400, False))
        self.assertEqual(C.gives(self.OWN, 1000), (150, 1500, False))              # a mill may have pulleys
        # what the person writes is what counts: it is another spindle
        self.assertEqual(C.gives(replace(tormach, spindle_w=3000), 10000), (3000, 6000, False))

    def test_each_spindle_with_figures_of_its_own_is_one_of_the_catalogue(self):
        rows = C.data()["rules"]["spindles"]["table"]
        self.assertEqual([k for k, m in MACHINES.items() if C.spindle_row(m) is None], ["altmill-4x4"])
        for row in rows:
            self.assertTrue(any(all(getattr(m, k) == v for k, v in row["machine"].items()) for m in MACHINES.values()), row["machine"])
            turns = [w[0] for w in row["watts"]]
            self.assertEqual(turns, sorted(set(turns)))
            for n, always, moment in row["watts"]:
                self.assertTrue(0 < always <= (always if moment is None else moment), (n, always, moment))
            self.assertTrue(row.get("supposed") or all(w[2] for w in row["watts"]), row["machine"])       # what nobody publishes, as ours

    def test_a_drill_that_stalls_the_spindle_goes_in_slower_and_never_under_what_is_published(self):
        strong, weak = (C.parameters("drill", drill(6), "al6061", replace(self.OWN, spindle_w=w), geometry={"depth_mm": 6})
                        for w in (6000, 1800))
        self.assertGreater(strong["power_w"], C.SHAFT * C.gives(replace(self.OWN, spindle_w=1800), strong["rpm"])[0])
        self.assertLessEqual(weak["power_w"], C.SHAFT * C.gives(replace(self.OWN, spindle_w=1800), weak["rpm"])[0] + 0.1)
        self.assertIn("power", weak["limited_by"])
        self.assertEqual(weak["rpm"], strong["rpm"])                                # less feed, and not fewer turns
        self.assertLess(weak["fz_mm"], strong["fz_mm"])
        self.assertGreaterEqual(weak["fz_mm"], weak["ranges"]["fz_mm"][0])
        self.assertEqual(over(weak), [])

    def test_it_turns_slower_only_where_the_maker_says_that_there_it_has_more_torque(self):
        """In steel, 102 to 122 m/min are published for it. The Tormach gives 720 W at 7 900 rpm and 850 at 7 200."""
        p = C.parameters("drill", drill(4.5), "steel", MACHINES["tormach-1100mx"], geometry={"depth_mm": 6})
        self.assertEqual((over(p), p["limited_by"]), ([], ["power"]))
        self.assertAlmostEqual(p["fz_mm"], p["ranges"]["fz_mm"][0], delta=1e-4)
        self.assertTrue(p["ranges"]["vc_m_min"][0] <= p["vc_m_min"] < 110, p["vc_m_min"])
        # a 6 mm drill in aluminium: at the 7 960 rpm of the 150 m/min that are published it would ask for 894 W, and there are 720
        p = C.parameters("drill", drill(6), "al6061", MACHINES["tormach-1100mx"], geometry={"depth_mm": 6})
        self.assertEqual((over(p), p["limited_by"]), ([], ["power"]))
        self.assertTrue(100 < p["vc_m_min"] < 150)
        self.assertAlmostEqual(p["fz_mm"], p["ranges"]["fz_mm"][0], delta=1e-4)     # the chip, never under what is published
        for (name, machine), d, material in itertools.product(MACHINES.items(), (2.5, 3.3, 4.5, 6, 8), self.METALS):
            p = C.parameters("drill", drill(d), material, machine, geometry={"depth_mm": 6})
            if name != "tormach-1100mx" and not {"rpm_max", "plunge_max"} & set(p["limited_by"]):
                self.assertGreaterEqual(round(p["vc_m_min"], 1), p["ranges"]["vc_m_min"][0], (name, d, material))
        q = C.parameters("drill", drill(4.5), "steel", replace(self.OWN, spindle_w=1200, rigidity="high"), geometry={"depth_mm": 6})
        self.assertIn("power", q["limited_by"])
        self.assertGreater(q["vc_m_min"], 110)                                      # the same torque at any speed: nothing to gain

    def test_the_row_that_asks_for_least_torque_wins_and_not_the_one_with_fewest_watts(self):
        """The drills of the review: 0.174 mm/rev of a high performance row, in the weakest machines."""
        for name, d in (("sherline-5410", 3.3), ("sherline-5410", 4.5), ("generic-3018", 2.05), ("generic-3018", 2.5),
                        ("generic-3018", 4.5)):
            with self.subTest(machine=name, d=d):
                weak, strong = (C.parameters("drill", drill(d), "al6061", MACHINES[m], geometry={"depth_mm": 6})
                                for m in (name, "tormach-1100mx"))
                self.assertNotIn("harvey_ava0150", weak["sources"])
                self.assertLessEqual(weak["fz_mm"], 1.05 * strong["fz_mm"])
                rows = C._tables("al6061", "drill", drill(d))[0]
                self.assertLessEqual(weak["fz_mm"] * 2, 1.05 * min(C.at_diameter(r["f_mm_rev"], d)[0] for r in rows) + 1e-4)

    def test_of_two_rows_that_ask_for_the_same_torque_the_slowest_one(self):
        """Brass, 3.3 mm, on a LongMill: 28 740 rpm and 2 240 mm/min down, or 11 025 and 870, for 1 % of torque."""
        p = C.parameters("drill", drill(3.3), "brass", MACHINES["longmill-mk2-30x30"], geometry={"depth_mm": 6})
        self.assertLess(p["rpm"], 12000)

    def test_the_speed_where_the_makers_stop_is_that_of_the_fastest_of_them(self):
        """Steel, 3.3 mm: Harvey says 73 m/min, and Dormer 122. The 104 of a router at its slowest are among what is published."""
        p = C.parameters("drill", drill(3.3), "steel", MACHINES["longmill-mk2-30x30"], geometry={"depth_mm": 6})
        self.assertIn("harvey_20020", p["sources"])
        self.assertNotIn("too_fast", [n.code for n in p["notices"]])

    def test_the_figures_of_a_high_performance_drill_are_never_those_of_an_ordinary_one(self):
        high = [r for m in C.data()["materials"].values() for r in (m["drilling"]["carbide"] or {}).get("alternatives", [])
                if r.get("high_performance")]
        self.assertTrue(high)
        for material, d in itertools.product(MATERIALS, (1, 2.05, 3.3, 6)):
            self.assertFalse([r for r in C._tables(material, "drill", drill(d))[0] if r.get("high_performance")])

    def test_another_published_row_is_taken_if_the_first_one_does_not_fit(self):
        """For small carbide drills in aluminium, from 0.102 mm/rev and 0.099 are published."""
        small = replace(ROUTER, spindle_w=600)
        p = C.parameters("drill", drill(3.3), "al6061", small, geometry={"depth_mm": 6})
        self.assertIn("harvey_20020", p["sources"])
        q = C.parameters("drill", drill(3.3), "al6061", small, geometry={"depth_mm": 6}, overrides={"peck_mm": 2})
        self.assertEqual((q["rpm"], q["feed_mm_min"]), (p["rpm"], p["feed_mm_min"]))

    def test_a_drill_too_big_for_the_whole_motor_is_an_error_that_says_what_to_lower(self):
        """The one of the review: 204 W asked of a motor that gives 100 there, and only for five minutes."""
        small = MACHINES["sherline-5410"]
        p = C.parameters("drill", drill(4.5), "steel", small, geometry={"depth_mm": 10})
        told = next(n for n in p["notices"] if n.code == "over_power")
        self.assertEqual(told.level, "error")
        self.assertIn(f"{C.gives(small, p['rpm'])[1]:.0f} W", told.text.en)
        self.assertIn(f"{p['rpm']:.0f} rpm", told.text.es)
        self.assertRegex(told.text.en, r"(?i)an end mill that is thinner than the hole .* or lower the feed")
        self.assertRegex(told.text.es, r"(?i)una fresa más fina que el agujero .* o baja el avance")

    def test_whether_its_maker_says_it_or_it_is_a_sum_of_ours_is_told(self):
        own = replace(ROUTER, spindle_w=500)
        for machine, en, es in ((MACHINES["sherline-5410"], "high-torque groove", "ranura de par alto"),
                                (MACHINES["longmill-mk2-30x30"], "360 W of your machine are a sum of ours",
                                 "360 W de tu máquina son una cuenta nuestra"),
                                (MACHINES["generic-3018"], "60 W of a 3018 are supposed", "60 W de una 3018 son supuestos"),
                                (own, "from the 500 W", "de los 500 W")):
            told = next(n.text for n in C.parameters("drill", drill(6), "steel", machine, geometry={"depth_mm": 6})["notices"]
                        if n.code == "over_power")
            with self.subTest(machine.name):
                self.assertRegex(told.en, "(?i)" + en)
                self.assertRegex(told.es, "(?i)" + es)
                self.assertEqual(("we take it that it stalls" in told.en, "damos por hecho que se para" in told.es),
                                 (machine.name != MACHINES["sherline-5410"].name,) * 2)          # twice is ours, and not of its maker
                if machine.kind == "router":                                        # what the person does about it
                    self.assertIn("«Machine»", told.en)
                    self.assertIn("«Máquina»", told.es)

    def test_whoever_is_asked_for_a_power_is_told_which_one(self):
        """With the 932 W of the box of its router, a LongMill was let through with a drill that it cannot turn."""
        for machine in (MACHINES["longmill-mk2-30x30"], MACHINES["generic-3018"], replace(ROUTER, spindle_w=500), Machine("grbl")):
            for t in (n.text for n in C.parameters("drill", drill(6), "steel", machine, geometry={"depth_mm": 6})["notices"]
                      if n.code in ("over_power", "spindle_unknown")):
                with self.subTest(machine.name):
                    self.assertRegex(t.en, r"«Machine».* neither what it takes from the wall nor the maximum on its box")
                    self.assertRegex(t.es, r"«Máquina».* ni la que gasta ni el máximo de la caja")
        told = C.parameters("drill", drill(4.5), "steel", MACHINES["sherline-5410"], geometry={"depth_mm": 10})["notices"]
        self.assertNotIn("the wall", " ".join(n.text.en for n in told))                    # its maker says it: nothing is asked for

    def test_a_mill_typed_by_hand_is_told_that_it_needs_a_low_gear(self):
        """1067 W at 900 rpm, where without one it gives 225: it was only said that it may stall."""
        mill = Machine("linuxcnc", kind="mill", rpm_min=100, rpm_max=6000, plunge_max_mm_min=2000, spindle_w=1500, rigidity="medium")
        for d, gear in ((12, True), (4.5, False)):
            p = C.parameters("drill", drill(d, "hss"), "steel", mill, geometry={"depth_mm": 12})
            always, told = C.gives(mill, p["rpm"])[0], [n for n in p["notices"] if n.code == "over_power"]
            with self.subTest(d):
                self.assertEqual(p["power_w"] > C.MOMENT * always, gear)
                self.assertEqual(any("low gear" in n.text.en and "marcha lenta" in n.text.es for n in told), gear)

    def test_the_warning_begins_at_what_the_spindle_gives_and_the_error_at_twice(self):
        """LongMill: 360 W at 25 000 rpm. `SHAFT` is what we ask for if we can choose, and no other discount: nothing is said at 252."""
        long = MACHINES["longmill-mk2-30x30"]
        for n, there in ((30000, 360), (25000, 360), (12500, 180)):
            for watts, level in ((0.7 * there + 1, None), (there, None), (there + 1, "warning"), (2 * there, "warning"),
                                 (2 * there + 1, "error")):
                s = C.Sum(long)
                s.stalls(watts, n, C.Text("", ""))
                with self.subTest(n=n, watts=watts):
                    self.assertEqual([x.level for x in s.notices], [level] if level else [])

    def test_in_the_weakest_machines_the_dimple_is_as_narrow_as_the_spindle_can_drive(self):
        """With its whole width it would stop almost every plan: 669 W asked of a LongMill that gives 144 at 10 000 rpm."""
        weakest = ("longmill-mk2-30x30", "sherline-5410", "generic-3018")
        for name, material, d in itertools.product(weakest, self.METALS, (2.05, 2.5, 3.3, 4.5)):
            machine, whole = MACHINES[name], 1.1 * d
            wide = C.dimple(spot(), material, machine, whole, d)
            p = C.parameters("spot", spot(), material, machine,
                             geometry={"d_mm": wide, "whole_mm": whole, "drill_mm": d, "guide_mm": 0.8 * d})
            with self.subTest(machine=name, material=material, d=d):
                self.assertNotIn("error", over(p))
                self.assertGreaterEqual(wide, C.DIMPLE * d - 1e-3)                  # and never narrower than what guides the drill
                if wide > C.DIMPLE * d + 0.05:
                    self.assertEqual(over(p), [])

    def test_a_spindle_that_can_do_more_for_five_minutes_says_which_five_and_which_groove(self):
        small = MACHINES["sherline-5410"]
        for d, level in ((3.3, "warning"), (4.5, "error")):
            p = C.parameters("drill", drill(d), "al6061", small, geometry={"depth_mm": 6})
            told = next(n for n in p["notices"] if n.code == "over_power")
            self.assertEqual(told.level, level)
            self.assertIn("5 minutes of every 20", told.text.en)
            self.assertIn("5 minutos de cada 20", told.text.es)
            self.assertRegex(told.text.en, "high-torque groove")
            self.assertRegex(told.text.es, "ranura de par alto")

    def test_what_it_says_to_lower_is_the_feed_and_that_puts_it_right(self):
        """Turning slower does not lower the torque: at few turns the motor may stall just the same."""
        small = MACHINES["sherline-5410"]
        for kind, tool, material in (("drill", drill(4.5), "al6061"), ("drill", drill(3.3), "al6061"), ("spot", spot(), "brass")):
            with self.subTest(kind=kind, material=material, d=tool.d_mm):
                p = C.parameters(kind, tool, material, small, geometry={"depth_mm": 6})
                self.assertEqual(outside(p), [])
                told = next(n.text for n in p["notices"] if n.code == "over_power")
                self.assertRegex(told.en, r"(?i)lower the feed")
                self.assertRegex(told.es, r"(?i)baja el avance")
                self.assertNotRegex(told.en + told.es, r"(?i)spindle speed|lower the speed|baja el giro")
                self.assertEqual(("thinner" in told.en, "más fina" in told.es), (kind == "drill",) * 2)
                there = C.gives(small, p["rpm"])[0]
                by_hand = {"feed_mm_min": round(p["feed_mm_min"] * (0.9 * there / p["power_w"]) ** (4 / 3))}
                q = C.parameters(kind, tool, material, small, geometry={"depth_mm": 6}, overrides=by_hand)
                self.assertEqual((over(q), q["rpm"]), ([], p["rpm"]))
                self.assertIn("dangerous_value", [n.code for n in q["notices"]])

    def test_a_cut_set_by_hand_warns_up_to_what_it_gives_for_a_moment_and_is_an_error_over_it(self):
        """The one of the app: 20 mm deep at the top feed."""
        long, router = flat(flute_length_mm=22, stickout_mm=24), MACHINES["longmill-mk2-30x30"]
        p = C.parameters("rough", long, "al6061", router, overrides={"ap_mm": 20, "feed_mm_min": 4000})
        self.assertEqual(over(p), ["error"])
        self.assertIn(f"{C.gives(router, p['rpm'])[1]:.0f} W", next(n.text.es for n in p["notices"] if n.code == "over_power"))
        got = {tuple(over(C.parameters("rough", long, "al6061", router, overrides={"ap_mm": ap}))) for ap in (1, 2, 5)}
        self.assertEqual(got, {(), ("warning",), ("error",)})

    def test_a_machine_whose_power_nobody_has_written_is_not_given_one(self):
        """800 W were made up, and nothing was said."""
        blank = Machine("grbl")
        self.assertEqual(blank.spindle_w, 0)
        for kind, tool in (("rough", flat()), ("drill", drill(4.5)), ("spot", spot())):
            with self.subTest(kind):
                p = C.parameters(kind, tool, "al6061", blank, geometry={"depth_mm": 6})
                told = [n for n in p["notices"] if n.code == "spindle_unknown"]
                self.assertEqual([n.level for n in told], ["warning"])
                self.assertRegex(told[0].text.en, "(?i)write the power")
                self.assertRegex(told[0].text.es, "(?i)escribe la potencia")
                self.assertGreater(p["power_w"], 0)                                # what it asks for is known all the same
                self.assertEqual((over(p), "power" in p["limited_by"]), ([], False))
                q = C.parameters(kind, tool, "al6061", replace(blank, spindle_w=300), geometry={"depth_mm": 6})
                self.assertNotIn("spindle_unknown", [n.code for n in q["notices"]])
        p = C.parameters("rough", flat(), "pom", blank)
        self.assertNotIn("spindle_unknown", [n.code for n in p["notices"]])         # there is no sum there

    def test_where_the_power_is_not_worked_out_it_is_said(self):
        tap = Tool("t", 1, "tap", 3, 3, material="hss_e", thread="M3")
        reamer = Tool("r", 1, "reamer", 8, 6, 30, 40, 8, "hss")
        for kind, tool, material in (("drill", drill(3.3), "pom"), ("spot", spot(), "pom"), ("tap", tap, "al6061"),
                                     ("ream", reamer, "al6061"), ("chamfer", spot(), "al6061")):
            with self.subTest(kind=kind, material=material):
                p = C.parameters(kind, tool, material, MILL, geometry={"depth_mm": 5, "pitch_mm": 0.5})
                self.assertIsNone(p["power_w"])
                self.assertIn("no_power_data", [n.code for n in p["notices"]])

    def test_a_dimple_takes_the_power_of_the_width_it_has(self):
        wide, narrow = (C.parameters("spot", spot(), "steel", MILL, geometry=g) for g in ({}, {"d_mm": 3.0}))
        self.assertAlmostEqual(narrow["power_w"], wide["power_w"] / 4, delta=0.1)


class Layers(unittest.TestCase):
    def test_a_ball_goes_no_deeper_than_what_is_published_and_its_figures_are_those_of_that_depth(self):
        for material, machine in itertools.product(MATERIALS, (ROUTER, MILL)):
            with self.subTest(material=material, machine=machine.kind):
                p, tool = C.parameters("surface_finish", ball(), material, machine), ball()
                self.assertGreater(p["ap_mm"], 0.2)                                # the 0.1 that a roughing leaves is not all there is
                self.assertLessEqual(p["ap_mm"], C.DEEP * tool.d_mm)
                self.assertLessEqual(p["ap_mm"], p["editable"]["ap_mm"]["max"])
                if p["power_w"] is not None:
                    self.assertEqual(over(p), [])
                    self.assertLess(p["ap_mm"] * tool.d_mm * p["feed_mm_min"] * value(p, "kc") / 60000,
                                    C.SHAFT * C.gives(machine, p["rpm"])[0] * 1.3)

    def test_on_a_router_that_bends_it_goes_as_deep_as_its_roughing(self):
        p = C.parameters("surface_finish", ball(), "al6061", ROUTER)
        self.assertLessEqual(p["ap_mm"], 0.12 * 6)
        self.assertIn("c3d_shapeoko", p["sources"])


class Holes(unittest.TestCase):
    def test_a_drill_that_nothing_guides_goes_in_with_the_least_feed_that_is_published_and_no_less(self):
        for machine in (ROUTER, MILL):
            alone, led = (C.parameters("drill", drill(5), "al6061", machine, geometry={"depth_mm": 10, "alone": a}) for a in (True, False))
            self.assertLessEqual(alone["fz_mm"], led["fz_mm"])
            self.assertAlmostEqual(alone["fz_mm"], alone["ranges"]["fz_mm"][0], delta=1e-4)
            self.assertGreaterEqual(alone["fz_mm"], alone["ranges"]["fz_mm"][0])

    def test_a_small_carbide_drill_on_a_router(self):
        p = C.parameters("drill", drill(2.5), "al6061", ROUTER, geometry={"depth_mm": 10})
        self.assertIn("harvey_20020", p["sources"])                                # the main table begins at 3 mm
        self.assertTrue(12000 <= p["rpm"] <= 14000)                                # what is published for a LongMill
        self.assertAlmostEqual(p["feed_mm_min"], p["rpm"] * p["fz_mm"] * 2, delta=2)
        self.assertEqual(p["feed_mm_min"], p["plunge_mm_min"])
        self.assertEqual(p["peck_mm"], 5.0)                                        # 4×D deep: twice the diameter each time

    def test_a_sum_that_the_spindle_cuts_short_says_so(self):
        """800 mm/min over 0.115 mm a turn asks for 6 970 rpm, and this spindle begins at 10 000."""
        slow = Machine("grbl", rpm_min=10000, rpm_max=24000, plunge_max_mm_min=800)
        for kind, tool in (("spot", Tool("s", 1, "spot", 6, 2, 6, 20, 6, tip_angle_deg=90)), ("drill", drill(5))):
            p = C.parameters(kind, tool, "al6061", slow, geometry={"depth_mm": 5})
            self.assertIn("[10000, 24000]", [f["with"] for f in p["formulas"] if f["name"] == "n"][-1])

    def test_pecks_from_three_diameters(self):
        self.assertEqual(C.parameters("drill", drill(5), "al6061", MILL, geometry={"depth_mm": 14})["peck_mm"], 0)
        self.assertEqual(C.parameters("drill", drill(5), "steel", MILL, geometry={"depth_mm": 16})["peck_mm"], 5.0)

    def test_an_hss_drill_burns_at_the_speed_of_a_router(self):
        p = C.parameters("drill", drill(6, "hss"), "al6061", ROUTER, geometry={"depth_mm": 5})
        self.assertIn("rpm_min", p["limited_by"])
        self.assertIn("too_fast", [n.code for n in p["notices"]])
        q = C.parameters("drill", drill(6, "hss"), "al6061", MILL, geometry={"depth_mm": 5})
        self.assertTrue(24.5 <= q["vc_m_min"] <= 31)                               # published: 25 to 31

    def test_no_drilling_data_for_mdf(self):
        self.assertIsNone(C.parameters("drill", drill(5), "mdf", ROUTER))
        self.assertIsNone(C.parameters("spot", Tool("s", 1, "spot", 6, 2), "mdf", ROUTER))
        self.assertIsNone(C.parameters("tap", Tool("t", 1, "tap", 3, 3, thread="M3"), "mdf", MILL, geometry={"pitch_mm": 0.5}))

    def test_rigid_tapping_advances_one_pitch_per_turn(self):
        p = C.parameters("tap", Tool("t", 1, "tap", 3, 3, material="hss_e", thread="M3"), "al6061", MILL, geometry={"pitch_mm": 0.5})
        self.assertAlmostEqual(p["feed_mm_min"], p["rpm"] * 0.5, places=1)
        self.assertLessEqual(p["vc_m_min"], 10)

    def test_a_reamer_turns_and_goes_down_as_its_maker_publishes(self):
        """It was the speed of a tap and the lowest feed of a drill, with a notice that nobody could get rid of."""
        def reamer(d, of):
            return Tool("r", 1, "reamer", d, 6, 30, 40, 8, material=of)
        for material, of, d, vc, f in (
                ("al6061", "hss_e", 8, 15, 0.20), ("al6061", "hss", 8, 15, 0.20), ("al7075", "carbide", 8.01, 40, 0.25),
                ("pom", "hss_e", 5, 25, 0.15), ("brass", "carbide", 20, 30, 0.40), ("steel", "hss_e", 16, 12, 0.25),
                ("steel", "carbide", 3, 20, 0.10)):
            with self.subTest(material=material, of=of, d=d):
                p = C.parameters("ream", reamer(d, of), material, MACHINES["tormach-1100mx"])
                self.assertAlmostEqual(p["vc_m_min"], vc, delta=0.1)
                self.assertAlmostEqual(p["feed_mm_min"] / p["rpm"], f, places=4)
                self.assertEqual((outside(p), p["sources"][:1]), ([], ["beck_reamers"]))
                self.assertEqual([n.code for n in p["notices"]], ["no_power_data"])
        for material, machine in (("mdf", MILL), ("cfrp", MILL), ("al6061", ROUTER), ("al6061", MACHINES["longmill-mk2-30x30"])):
            self.assertIsNone(C.parameters("ream", reamer(8, "hss_e"), material, machine))      # nobody publishes it, or it turns too fast
        # a machine that goes down slowly turns slower: the feed of each turn is what makes the size
        p = C.parameters("ream", reamer(8, "carbide"), "al6061", MACHINES["sherline-5410"])
        self.assertEqual((p["rpm"], p["feed_mm_min"], p["limited_by"]), (1250, 250, ["plunge_max"]))
        for fixed, level in (({"feed_mm_min": 1200}, "error"), ({"feed_mm_min": 500}, "warning"), ({"feed_mm_min": 100}, "warning"),
                             ({"rpm": 3000}, "warning")):
            p = C.parameters("ream", reamer(8, "carbide"), "al6061", MACHINES["tormach-1100mx"], overrides=fixed)
            self.assertEqual({n.level for n in p["notices"] if n.code == "dangerous_value"}, {level}, fixed)


class Changes(unittest.TestCase):
    def test_a_changed_value_is_obeyed_and_said(self):
        p = C.parameters("rough", flat(), "al6061", ROUTER, overrides={"rpm": 12000})
        self.assertEqual((p["rpm"], p["limited_by"]), (12000, ["override"]))
        self.assertAlmostEqual(p["feed_mm_min"], 12000 * 3 * p["fz_mm"], delta=1)
        q = C.parameters("rough", flat(), "al6061", ROUTER, overrides={"feed_mm_min": 500})
        self.assertEqual(q["feed_mm_min"], 500)
        self.assertAlmostEqual(q["fz_mm"], 500 / q["rpm"] / 3, places=4)

    def test_dangerous_is_done_with_a_warning_and_impossible_is_not(self):
        p = C.parameters("rough", flat(), "al6061", ROUTER, overrides={"ap_mm": 4})
        self.assertIn("dangerous_value", [n.code for n in p["notices"]])
        for bad in ({"rpm": 30000}, {"rpm": 9000}, {"feed_mm_min": 5000}, {"ap_mm": 0}, {"ap_mm": 19}, {"colour": 3}, {"rpm": "fast"},
                    {"rpm": math.nan}, {"rpm": True}):
            with self.subTest(bad), self.assertRaises(PeticionMala) as e:
                C.parameters("rough", flat(), "al6061", ROUTER, overrides=bad)
            self.assertEqual(e.exception.codigo, "bad_request")
            self.assertTrue(e.exception.text.en and e.exception.text.es)

    def test_the_least_depth_of_cut_is_what_goes_down_in_a_bearable_number_of_passes(self):
        def least(down: float) -> float:
            return C.parameters("rough", flat(), "al6061", ROUTER, geometry={"down_mm": down})["editable"]["ap_mm"]["min"]
        self.assertEqual([least(v) for v in (0.0, 0.5, 9.0, 30.0)], [0.02, 0.02, 0.15, 0.5])
        with self.assertRaises(PeticionMala) as e:
            C.parameters("rough", flat(), "al6061", ROUTER, geometry={"down_mm": 9.0}, overrides={"ap_mm": 0.14})
        self.assertIn("0.15", e.exception.text.en)
        own = C.parameters("rough", flat(), "al6061", ROUTER, geometry={"down_mm": 500.0})                # never over the one worked out
        self.assertEqual(own["editable"]["ap_mm"]["min"], own["ap_mm"])

    def test_a_spindle_that_hardly_turns_is_dangerous_and_the_feed_comes_down_with_it(self):
        """8 rpm for 8000: the slip of «8.000»."""
        slow = replace(ROUTER, rpm_min=0)
        for kind, tool in (("rough", flat()), ("drill", drill(3.3)), ("spot", spot()), ("chamfer", spot()), ("surface_finish", ball())):
            with self.subTest(kind):
                own = C.parameters(kind, tool, "al6061", slow, geometry={"depth_mm": 6})
                least = own["ranges"]["vc_m_min"][0] / own["vc_m_min"] * own["rpm"]
                self.assertAlmostEqual(own["editable"]["rpm"]["danger_below"], min(least, own["rpm"]), delta=0.005 * own["rpm"])
                p = C.parameters(kind, tool, "al6061", slow, geometry={"depth_mm": 6}, overrides={"rpm": 8})
                self.assertIn("dangerous_value", [n.code for n in p["notices"]])
                self.assertLessEqual(p["feed_mm_min"], 5)

    def test_an_edge_that_takes_more_than_is_published_is_dangerous_whoever_set_the_feed(self):
        slow = replace(ROUTER, rpm_min=0)
        for kind, tool, rpm, feed in (("rough", flat(), 12000, 5000), ("drill", drill(3.3), 5000, 900)):
            with self.subTest(kind=kind, rpm=rpm):
                p = C.parameters(kind, tool, "al6061", replace(slow, feed_max_mm_min=9000), geometry={"depth_mm": 6},
                                 overrides={"rpm": rpm, "feed_mm_min": feed})
                self.assertGreater(p["fz_mm"], p["ranges"]["fz_mm"][1])
                said = [n.text for n in p["notices"] if n.code == "dangerous_value"]
                self.assertTrue([t for t in said if "edge takes" in t.en and "cada filo" in t.es.lower()], said)
        self.assertEqual([n.code for n in C.parameters("rough", flat(), "al6061", ROUTER, overrides={"rpm": 14000})["notices"]], [])

    def test_a_chip_of_twice_what_anybody_publishes_is_an_error_whoever_set_it(self):
        """8 rpm with the feed that was good at 14 800: each value is among its own limits, and each edge would take 25 mm. And 4 000 mm/min
        with the thinnest mills, in what has no figures of power."""
        slow = replace(ROUTER, rpm_min=0)
        for kind, tool, material, fixed in (
                ("rough", flat(), "al6061", {"rpm": 8, "feed_mm_min": 609}), ("cutout", flat(2, z=2), "cfrp", {"feed_mm_min": 4000}),
                ("rough", flat(2, z=2), "pom", {"plunge_mm_min": 3000, "rpm": 10000}),
                ("drill", drill(2.5), "cfrp", {"feed_mm_min": 3000})):
            with self.subTest(kind=kind, material=material):
                p = C.parameters(kind, tool, material, slow, geometry={"depth_mm": 6}, overrides=fixed)
                said = [n for n in p["notices"] if n.code == "dangerous_value"]
                self.assertEqual([n.level for n in said], ["error"])
                self.assertRegex(said[0].text.en, r"for each edge, \d+(\.\d)? times the most that is published")
                self.assertRegex(said[0].text.es, r"por filo, \d+(,\d)? veces lo más que se publica")
        # a finishing pass takes a thin chip off a wall: there the same feed is no such thing
        wall = {"ae_mm": 0.1}
        quick = replace(MILL, feed_max_mm_min=9000)
        p = C.parameters("contour_finish", flat(z=2), "al6061", quick, geometry=wall)
        q = C.parameters("contour_finish", flat(z=2), "al6061", quick, geometry=wall,
                         overrides={"feed_mm_min": 2.5 * p["ranges"]["fz_mm"][1] * 2 * p["rpm"]})
        self.assertEqual([n.level for n in q["notices"] if n.code == "dangerous_value"][:1], ["warning"])
        self.assertNotIn("error", [n.level for n in q["notices"]])

    def test_deeper_than_anybody_publishes_is_an_error_with_or_without_figures_of_power(self):
        """22 mm deep with a 6 mm mill in POM and MDF: it was a warning, and there were files."""
        long = flat(flute_length_mm=22, stickout_mm=24)
        for material, (name, machine) in itertools.product(MATERIALS, MACHINES.items()):
            for ap, level in ((17.9, "warning"), (18.1, "error"), (22, "error")):
                with self.subTest(material=material, machine=name, ap=ap):
                    p = C.parameters("rough", long, material, machine, overrides={"ap_mm": ap})
                    self.assertEqual({n.level for n in p["notices"] if n.code == "dangerous_value"}, {level})
        # a finishing pass goes as deep as its flutes, with the little that it takes off
        p = C.parameters("contour_finish", long, "pom", MILL, geometry={"ae_mm": 0.1}, overrides={"ap_mm": 22})
        self.assertNotIn("error", {n.level for n in p["notices"]})
        rows = [r for m in C.data()["materials"].values() for t in m["milling"].values() for r in t if r["ap_xd"] and r["use"] != "finish"]
        self.assertLessEqual(max(r["ap_xd"][1] for r in rows), C.data()["rules"]["depth_factor"]["table"][-1]["ap_xd"])

    def test_the_feed_of_a_stiff_machine_is_dangerous_in_one_that_gives_way(self):
        """Aluminium on a LongMill: 4 000 mm/min where 609 are worked out, and nothing was said."""
        for kind in ("rough", "cutout"):
            p = C.parameters(kind, flat(), "al6061", MACHINES["longmill-mk2-30x30"], overrides={"feed_mm_min": 4000})
            self.assertEqual([n.level for n in p["notices"] if n.code == "dangerous_value"], ["warning"], kind)
            self.assertRegex(next(n.text.en for n in p["notices"] if n.code == "dangerous_value"), r"a machine like yours \(\d+\)")

    def test_more_turns_than_the_feed_can_follow_rub_and_it_is_said(self):
        """A 4.5 mm drill on a 3018: 3 330 rpm by its feed; at 10 000, 0.04 mm/rev for the 0.12 that are published."""
        for name, kind, tool, material in (("generic-3018", "drill", drill(4.5), "al6061"), ("sherline-5410", "rough", flat(), "pom")):
            machine = MACHINES[name]
            p = C.parameters(kind, tool, material, machine, geometry={"depth_mm": 6}, overrides={"rpm": machine.rpm_max})
            told = [n for n in p["notices"] if n.code == "dangerous_value"]
            with self.subTest(name):
                self.assertEqual(len(told), 1)
                self.assertRegex(told[0].text.en, "takes only .* It rubs")
                self.assertRegex(told[0].text.es, "arranca solo .* Roza")
        # deeper, the makers themselves publish less feed: that is no slip of the person
        p = C.parameters("rough", flat(z=2), "mdf", MACHINES["longmill-mk2-30x30"], overrides={"ap_mm": 12, "rpm": 16000})
        self.assertFalse([n for n in p["notices"] if "takes only" in n.text.en])

    def test_a_deep_hole_in_one_go_is_said(self):
        """0 in the pecks is all of the hole at once."""
        for depth, codes in ((12, ["dangerous_value"]), (5, [])):
            own = C.parameters("drill", drill(2.5), "al6061", ROUTER, geometry={"depth_mm": depth})
            p = C.parameters("drill", drill(2.5), "al6061", ROUTER, geometry={"depth_mm": depth}, overrides={"peck_mm": 0})
            self.assertEqual((own["peck_mm"] > 0, [n.code for n in p["notices"] if n.code == "dangerous_value"]), (bool(codes), codes))

    def test_our_own_value_is_never_marked_as_dangerous(self):
        tools = {"rough": flat(), "contour_finish": flat(3, z=2), "drill": drill(3.3),
                 "spot": Tool("s", 1, "spot", 6, 2, 6, 20, 6, tip_angle_deg=90)}
        for material in MATERIALS:
            for machine in (ROUTER, MILL):
                for kind, tool in tools.items():
                    p = C.parameters(kind, tool, material, machine, geometry={"depth_mm": 6})
                    for name, limits in (p or {"editable": {}})["editable"].items():
                        with self.subTest(material=material, machine=machine.kind, kind=kind, name=name):
                            self.assertTrue(limits["min"] <= p[name] <= limits["max"], (p[name], limits))
                            self.assertAlmostEqual(limits["calculated"], p[name], places=3)
                            above, below = limits["danger_above"], limits["danger_below"]
                            self.assertFalse(above is not None and p[name] > above + 1e-6, (p[name], limits))
                            self.assertFalse(below is not None and p[name] < below - 1e-6, (p[name], limits))


if __name__ == "__main__":
    unittest.main()
