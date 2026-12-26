"""The process sheet: what is on it, in both languages, and that nothing of the plan can get out of its place."""
import copy
import csv
import io
import re
import unittest
from html.parser import HTMLParser

import numpy as np
from manifold3d import Manifold

from talos_trabajadores import __version__
from talos_trabajadores.machining import cutting, pipeline, sheet as S
from talos_trabajadores.machining.model import Features, Hole, Machine, Notice, Operation, PartRef, Request, Setup, Text, Tool, to_json

T = Text


def plan(controller="grbl", mode="split", material="al6061", prices=None, **machine) -> dict:
    """A 40 × 30 × 10 plate with a tapped hole: faced 1 mm, spotted with another tool, tapped by hand; then turned over."""
    tools = [Tool("flat-6", 1, "flat", 6.0, 3, 20, 26, 6, coating="dlc"), Tool("spot", 2, "spot", 6.0, tip_angle_deg=90),
             Tool("tap-m3", 3, "tap", 3.0, material="hss_e", thread="M3")]
    m = Machine(controller, name="Fresadora <del> taller", **machine)
    ask = Request(PartRef("library", id="servo_plate"), material, m, tools, cost=prices or {})
    up, down = [[1, 0, 0, 3], [0, 1, 0, 3], [0, 0, 1, -11], [0, 0, 0, 1]], [[1, 0, 0, 3], [0, -1, 0, 33], [0, 0, -1, -1], [0, 0, 0, 1]]
    setups = [Setup("s1", 1, T("Top", "Cara de arriba"), (0, 0, 1), up, (46, 36, 12),
                    grip_mm=4.0, keepout=[[-30, -15, -40, 76, 0, -8], [-30, 36, -40, 76, 51, -8]],
                    clamping=[T("Tighten the vise.", "Aprieta la mordaza.")], zero=[T("X: left side.", "X: el lado izquierdo.")]),
              Setup("s2", 2, T("Bottom", "La otra cara"), (0, 0, -1), down, (46, 36, 11))]
    cut = dict(rpm=12000.0, feed_mm_min=900.0, plunge_mm_min=250.0, vc_m_min=226.2, fz_mm=0.025, ap_mm=1.0, ae_mm=4.0, coolant="air",
               coolant_why=T("The chips are blown out.", "El aire saca la viruta."), limited_by=["power"], sources=["src"],
               formulas=[{"name": "n", "formula": "1000·Vc/(π·D)", "with": "1000·226.2/(π·6)", "value": 12000, "unit": "rpm"}])
    at = {"x": 23.0, "y": 18.0, "flat_mm": 20.0}

    def op(i, n, s, kind, en, es, tool, z0, z1, **more):
        minutes = {"cut": 1.0, "rapid": 0.25, "change": 4.0, "total": 5.25}
        return Operation(i, n, s, kind, T(en, es), T(f"Goal {n}.", f"Objetivo {n}."), T("Because.", "Porque sí."), tool, z0, z1,
                         **{**cut, "change": "manual", "time": minutes, "change_steps": [T("Loosen the nut.", "Afloja la tuerca.")],
                            **more})
    hole = {"what": T("Thread M3", "Rosca M3"), "nominal_mm": 22.0, "plus_mm": 0.021, "minus_mm": 0.0, "with": T("a gauge", "un calibre")}
    ops = [op("s1-face-1", 1, "s1", "face", "Face", "Planear", "flat-6", 0.0, -1.0, touch={**at, "z_mm": 0.0}),
           op("s1-spot-1", 2, "s1", "spot", "Spot", "Puntear", "spot", -1.0, -2.0, touch={**at, "z_mm": -1.0}),
           op("s1-tap-1", 3, "s1", "tap", "Tap", "Roscar", "tap-m3", -1.0, -9.0, manual=True, quality=[hole]),
           op("s2-face-1", 4, "s2", "face", "Face the other side", "Planear la otra cara", "flat-6", 0.0, -1.0, touch=None,
              notices=[Notice("dull", "warning", T("Careful.", "Cuidado."))])]
    box = Features((0, 0, 0), (40, 30, 10), 11900.0, 3800.0, [Hole("h1", (20, 15, 10), (0, 0, 1), 2.5, 10.0, True, thread="M3")], [])
    files = [{"file": f"gcode/0{o.n}_{o.setup}_{o.tool}.nc", "kind": "run", "setup": o.setup, "tool": o.tool, "operations": [o.id],
              "lines": 100, "minutes": 1.25} for o in ops if not o.manual]
    out = to_json({
        "format": pipeline.FORMAT, "id": "servo_plate-al6061", "made_at": "2026-12-23T21:00:00Z", "version": "0.1.0",
        "part": {"ref": ask.part, "name": T("Servo plate", "Placa del servo"), "solid": "", "sha256": "0" * 64, "volume_mm3": 11900.0,
                 "box_mm": [40, 30, 10], "mass_g": 32.13}, "request": ask,
        "material": {"id": material, "name": T("Aluminium 6061", "Aluminio 6061"), "hazards": [T("Hot chips.", "Viruta caliente.")]},
        "tools": tools, "features": box, "setups": setups, "operations": ops, "notices": [],
        "simulation": {"ok": True, "resolution_mm": 0.1, "checks": [], "leftover_max_mm": 0.0, "gouge_max_mm": 0.0, "results": []},
        "second_opinion": {"program": "camotics", "state": "not_installed", "volume_mm3": None, "expected_mm3": None,
                           "text": T("It is not here.", "No está aquí.")},
        "gcode": {"mode": mode, "blocked": [], "files": files}, "times": {"cut": 3.0, "rapid": 1.0, "change": 16.0, "total": 30.0},
        "not_covered": [T("How stiff the machine is.", "La rigidez de la máquina.")],
        "sources": {"src": {"title": "Data & tables", "url": "https://example.org/a?b=1&c=2"}}, "safety": [], "cost": None})
    out["safety"], out["cost"] = S.safety(out), S.cost(out, ask)
    return out


class Reader(HTMLParser):
    """The text and the tags, and that they close in order."""
    VOID = {"meta", "path", "br"}

    def __init__(self, page: str):
        super().__init__()
        self.open, self.tags, self.said, self.wrong = [], [], [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.wrong.append(tag)

    def handle_data(self, data):
        if self.open[-1:] != ["style"]:
            self.said.append(data)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.said).split())


class Page(unittest.TestCase):
    def both(self, p):
        return {lang: Reader(S.html(p, lang)) for lang in ("en", "es")}

    def test_it_is_whole_in_both_languages_and_does_not_mix_them(self):
        for lang, r in self.both(plan()).items():
            with self.subTest(lang):
                self.assertEqual((r.open, r.wrong), ([], []))
                mine, other = ("Process sheet", "Hoja de proceso") if lang == "en" else ("Hoja de proceso", "Process sheet")
                self.assertIn(mine, r.text)
                self.assertNotIn(other, r.text)
                for word in {"en": ("Goal 1.", "Because.", "Tighten the vise.", "Hot chips.", "How stiff", "Starting values",
                                    "It is not here."),
                             "es": ("Objetivo 1.", "Porque sí.", "Aprieta la mordaza.", "Viruta caliente.", "La rigidez", "orientativos",
                                    "No está aquí.")}[lang]:
                    self.assertIn(word, r.text)
                self.assertIn("servo_plate-al6061", r.text)

    def test_it_says_which_talos_made_it_and_not_the_version_of_this_program(self):
        for lang in ("en", "es"):
            out = S.html({**plan(), "version": "9.9.9"}, lang)
            self.assertIn(f"UTC · TALOS {__version__}<", out)
            self.assertNotIn("9.9.9", out)

    def test_it_opens_nothing_from_outside(self):
        page = S.html(plan(), "es")
        r = Reader(page)
        self.assertFalse({"script", "img", "link", "iframe", "object", "form", "base"} & {t for t, _ in r.tags})
        self.assertNotRegex(page, r"url\(|@import|\bon\w+=")
        self.assertEqual({a for t, x in r.tags for a in x if a in ("src", "href")}, {"href"})
        self.assertTrue(all(x.get("href", "https://").startswith("https://") for t, x in r.tags))

    def test_every_text_of_the_plan_is_escaped(self):
        """Each string of the plan is replaced by one that would open a tag; none may."""
        evil = "<script>alert('x')</script>\"&"
        keep = {"id", "setup", "tool", "op", "kind", "level", "coolant", "holding", "controller", "material", "coating", "limited_by",
                "change", "mode", "tools", "operations", "source", "thread"}

        def spoil(v, key=""):
            if isinstance(v, dict):
                return {k: spoil(x, k) if k not in keep or not isinstance(x, str) else x for k, x in v.items()}
            if isinstance(v, list):
                return v if key in ("limited_by", "operations") and all(isinstance(x, str) for x in v) else [spoil(x, key) for x in v]
            return evil if isinstance(v, str) else v
        p = spoil(plan())
        p["id"] = p["tools"][2]["thread"] = evil
        p["sources"]["src"]["url"] = "javascript:alert(1)"
        for lang, r in self.both(p).items():
            self.assertNotIn("script", {t for t, _ in r.tags}, lang)
            self.assertEqual((r.open, r.wrong), ([], []))
            self.assertNotIn("a", {t for t, _ in r.tags}, "a link that is not of the web is not a link")

    def test_the_z_of_each_change_is_on_its_own_and_as_it_is_typed(self):
        page = S.html(plan(), "es")
        self.assertEqual(re.findall(r"<div class=z>.*?<b>(.*?)</b>", page), ["0.000", "-1.000", "?"], "the tap goes by hand: no Z for it")
        self.assertEqual(page.count("No es 0"), 1)
        self.assertIn("X23.00 Y18.00", page)
        self.assertIn("usa la referencia del montaje", page)
        self.assertIn("02_s1_spot.nc", page)

    def test_what_repeats_is_said_once(self):
        r = self.both(plan())["es"]
        self.assertEqual(r.text.count("El aire saca la viruta."), 1)
        self.assertEqual(r.text.count("(como en el paso 1)"), 2)              # step 3 is by hand
        self.assertEqual(r.text.count("1000·Vc/(π·D)"), 1)
        self.assertIn("Pasos 1, 2, 3, 4: n = ", r.text)
        self.assertEqual(r.text.count("Montaje 1 de 2 · Cara de arriba"), 1)

    def test_a_step_by_hand_is_not_said_to_be_dry(self):
        """Its own steps may ask for a drop of oil."""
        for lang, word in (("en", "Coolant:"), ("es", "Refrigerante:")):
            self.assertEqual(self.both(plan())[lang].text.count(word), 3)             # of 4 steps, one of them by hand

    def test_a_setup_begins_with_its_zero_even_with_the_same_tool(self):
        p = plan()
        p["operations"][3].update(change="none", touch=None, change_steps=[])
        page = S.html(p, "es")
        self.assertEqual(re.findall(r"<div class=z>.*?<b>(.*?)</b>", page), ["0.000", "-1.000", "?"])
        self.assertIn("04_s2_flat-6.nc", page[page.rindex("<div class=change>"):])

    def test_every_file_is_asked_for_somewhere(self):
        """After a step by hand, the next file goes on with the tool that was in."""
        p = plan()
        p["operations"][3].update(change="none", touch=None, setup="s1", tool="spot", change_steps=[])
        p["gcode"]["files"][2].update(file="gcode/03_s1_spot.nc", setup="s1", tool="spot")
        page = S.html(p, "es")
        self.assertEqual(len(re.findall("Después lanza <code>", page)), 3)
        self.assertEqual(re.findall(r"<div class=z>.*?<b>(.*?)</b>", page), ["0.000", "-1.000"], "that Z stays")

    def test_over_a_raw_face_it_gives_the_sum_and_an_example(self):
        p = plan()
        p["operations"][3]["touch"] = {"x": 20.0, "y": 15.0, "z_mm": 0.0, "flat_mm": 30.0, "measure_mm": 26.0}
        r = self.both(p)
        self.assertIn("Z que se escribe 0.000 + (lo que mide el bloque − 26.000)", r["es"].text)
        self.assertIn("si mide 26.40, escribe 0.400", r["es"].text)
        self.assertIn("0.000 + (what the block measures − 26.000)", r["en"].text)
        self.assertEqual(re.findall(r"<div class=z>.*?<b>(.*?)</b>", S.html(p, "es"))[:2], ["0.000", "-1.000"])

    def test_only_a_face_that_is_lower_is_said_to_be_cut(self):
        p = plan()
        p["operations"][1]["touch"]["z_mm"] = 0.01
        self.assertNotIn("ya está cortada", S.html(p, "es"))
        self.assertIn("ya está cortada", S.html(plan(), "es"))

    def test_with_the_lengths_in_the_table_there_is_no_z_to_write(self):
        """LinuxCNC with M6 and the tool put in by hand."""
        p = plan("linuxcnc", "m6")
        for o in p["operations"]:
            o["touch"] = None
        page = S.html(p, "es")
        self.assertNotIn("<div class=z>", page)
        self.assertIn("tabla de herramientas", page)

    def test_the_machine_that_changes_by_itself_has_no_z_to_write(self):
        p = plan("linuxcnc", "m6", atc=True)
        for o in p["operations"]:
            o.update(change="atc", touch=None)
        page = S.html(p, "es")
        self.assertNotIn("<div class=z>", page)
        self.assertIn("tabla de herramientas", page)

    def test_the_same_tool_as_before_asks_for_nothing(self):
        p = plan()
        p["operations"][1].update(change="none", touch=None, tool="flat-6")
        p["gcode"]["files"] = [f for f in p["gcode"]["files"] if f["operations"] != ["s1-spot-1"]]
        self.assertEqual(S.html(p, "es").count("<div class=change>"), 3)

    def test_a_plan_without_gcode_says_so_first_and_lists_no_file(self):
        p = plan()
        p["gcode"].update(files=[], blocked=[{"en": "Two errors.", "es": "Dos errores."}])
        p["simulation"].update(ok=False, checks=[{
            "code": "gouge", "level": "error", "text": {"en": "It cuts in.", "es": "Se mete en la pieza."}, "op": "s1-spot-1",
            "setup": "s1", "at": [1, 2, -3.5], "value_mm": 0.4}])
        r = self.both(p)["es"]
        self.assertLess(r.text.index("Dos errores."), r.text.index("Antes de darle a empezar"))
        self.assertIn("Se mete en la pieza. (paso 2, X1.0 Y2.0 Z-3.5)", r.text)
        self.assertNotIn(".nc", r.text)

    def test_the_first_box_says_that_nothing_has_been_cut_yet(self):
        """The tabs, only when the plan leaves them; the same with any controller."""
        said = {"en": ("Nothing TALOS writes has been cut on a real machine yet. The simulation does not see forces: bending, vibration, or a "
                       "part that slips.", "How much force the tabs hold is not worked out."),
                "es": ("Nada de lo que escribe TALOS se ha cortado todavía en una máquina real. La simulación no ve las fuerzas: ni la "
                       "flexión, ni la vibración, ni si la pieza resbala.", "No está calculado cuánta fuerza aguantan los puentes.")}
        for controller in ("grbl", "linuxcnc"):
            for tabs in (None, {"count": 4, "width_mm": 5.0, "height_mm": 1.5}):
                p = plan(controller)
                p["operations"][0]["tabs"] = tabs
                for lang, r in self.both(p).items():
                    with self.subTest(lang, controller=controller, tabs=bool(tabs)):
                        box = r.text[:r.text.index({"en": "Part", "es": "Pieza"}[lang])]
                        self.assertEqual([x in box for x in said[lang]], [True, tabs is not None])
                        self.assertNotIn({"en": "LinuxCNC's own program", "es": "programa de LinuxCNC"}[lang], r.text)

    def test_what_it_is_cut_from_is_a_sheet_only_when_tabs_hold_it(self):
        """At the top and in each setup: one held from the side in the vise, once cut out, is no longer a sheet."""
        size = "46 × 36 × 12 mm"
        names = {"en": ("Sheet of material", "Block"), "es": ("Plancha", "Bloque")}
        for holding, sheet in (("tabs", True), ("vise", False), ("clamps", False)):
            p = plan()
            p["request"]["holding"] = p["setups"][0]["holding"] = holding
            for lang, (a, b) in names.items():
                with self.subTest(holding, lang=lang):
                    page = S.html(p, lang)
                    yes, no = (a, b) if sheet else (b, a)
                    self.assertIn(f"<dt>{yes}</dt><dd>{size}</dd>", page)
                    self.assertIn(f"<b>{yes}:</b> {size}.", page)
                    self.assertNotIn(f"{no}</dt>", page)
                    self.assertNotIn(f"<b>{no}:</b> {size}.", page)
                    self.assertIn(f"<b>{b}:</b> 46 × 36 × 11 mm.", page)

    def test_numbers_in_spanish_have_a_comma_and_tolerances_their_sign(self):
        page = {lang: r.text for lang, r in self.both(plan()).items()}
        self.assertIn("22 +0,021 / 0 mm", page["es"])
        self.assertIn("22 +0.021 / 0 mm", page["en"])

    def test_a_step_says_its_time_without_the_tool_change_and_a_place_is_written_as_the_machine_does(self):
        """The change has its own line in the times: added to the step, the step did not agree with its file."""
        p = plan()
        p["simulation"]["checks"] = [{"code": "tabs_left", "level": "info", "op": "s1-face-1", "setup": "s1", "at": [142.41, -0.04, -7],
                                      "value_mm": None, "text": {"en": "Bridges are left.", "es": "Quedan puentes."}}]
        for lang, (step, change) in {"en": ("Face", "Changes 16 min"), "es": ("Planear", "Cambios 16 min")}.items():
            with self.subTest(lang):
                text = Reader(S.html(p, lang)).text
                row = text[text.index("fz mm"):]
                self.assertRegex(row, rf"1 {step} T\d+ .*? 1 min 15 s")
                self.assertNotIn("5 min 15 s", text)
                self.assertIn(change, text)
                self.assertIn("X142.4 Y0.0 Z-7.0", text)

    def test_the_least_a_plan_has(self):
        """No setups, no steps, no mass: it does not break."""
        p = plan()
        p.update(setups=[], operations=[], sources={}, cost=None, tools=[])
        p["gcode"]["files"], p["part"]["mass_g"] = [], None
        for r in self.both(p).values():
            self.assertEqual((r.open, r.wrong), ([], []))


class Sketch(unittest.TestCase):
    def test_all_of_it_is_on_the_paper(self):
        p = plan()
        solid = Manifold.cube((40, 30, 10)) - Manifold.cylinder(12, 1.25, 1.25, 24).translate((20, 15, -1))
        for size in ((46, 36, 12), (400, 40, 12), (30, 300, 12), (20, 20, 90), (600, 400, 3)):
            for s in copy.deepcopy(p["setups"]):
                s["stock_mm"] = list(size)
                with self.subTest(size, setup=s["id"]):
                    d = S.sketch(p, s, solid)
                    w, h = d["size"]
                    self.assertLessEqual(w, 182.0, "the width of the page")
                    self.assertLessEqual(h, 120.0)
                    if size == (46, 36, 12):                        # the part is only inside the block it was made for
                        for x in d["paths"]:
                            self.assertRegex(x["d"], r"^[MLAZ0-9 .-]+$")
                            if "A" not in x["d"]:
                                n = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", x["d"])]
                                self.assertTrue(all(0 <= v <= w for v in n[::2]) and all(0 <= v <= h for v in n[1::2]), x)
                    self.assertTrue(all(0 <= t["x"] <= w and 0 <= t["y"] <= h for t in d["texts"]), d["texts"])

    def test_a_block_beside_a_thin_wall_is_not_taken_for_a_jaw(self):
        """The person has to put it there: another tone, and its name."""
        p = plan()
        s = p["setups"][0]
        self.assertNotIn("taco", [t["text"]["es"] for t in S.sketch(p, s)["texts"]])
        jaws = sum(x["kind"] == "jaw" for x in S.sketch(p, s)["paths"])
        s["keepout"].append([10, 8, -12, 34, 28, -8])
        d = S.sketch(p, s)
        self.assertEqual(sum(x["kind"] == "jaw" for x in d["paths"]), jaws)
        self.assertEqual(sum(x["kind"] == "section" for x in d["paths"]), 2)                 # from above and from the front
        self.assertEqual([t["text"]["en"] for t in d["texts"] if t["text"]["es"] == "taco"], ["block"])
        fills = set(re.findall(r"<path [^>]*fill='(#\w+)'", S.svg(d, "es")))
        self.assertEqual(len(fills), 2)
        s["grip_mm"] = 0.0                                                                    # on a board, they are all clamps
        self.assertFalse([x for x in S.sketch(p, s)["paths"] if x["kind"] == "section"])

    def test_the_part_is_drawn_from_its_solid_when_there_is_one(self):
        p, solid = plan(), Manifold.cylinder(10, 15, 15, 40).translate((20, 15, 0))
        page = S.html(p, "es", pipeline.stl(solid))
        self.assertGreater(len(page), len(S.html(p, "es")) + 200, "a round outline has more corners than its box")

    def test_the_view_from_the_front_is_not_upside_down(self):
        """An L: wide below, narrow above."""
        solid = Manifold.cube((40, 30, 4)) + Manifold.cube((10, 30, 10))
        _, front = S._outlines(plan(), np.eye(4), solid)
        points = [q for line in front for q in line]
        self.assertAlmostEqual(max(x for x, z in points if z > 9), 10, places=4)
        self.assertAlmostEqual(max(x for x, z in points if z < 1), 40, places=4)


class Lists(unittest.TestCase):
    def test_cost_counts_only_what_has_a_price(self):
        self.assertIsNone(plan()["cost"])
        c = plan(prices={"machine_eur_h": 30.0})["cost"]
        self.assertEqual((c["total_eur"], len(c["lines"])), (15.0, 1))
        c = plan(prices={"machine_eur_h": 30.0, "material_eur_kg": 10.0, "tool_eur": {"flat-6": 12.5, "not-here": 99.0}})["cost"]
        kg = 46 * 36 * 12 * 32.13 / 11900 / 1000
        self.assertAlmostEqual(c["total_eur"], 15 + 12.5 + round(kg * 10, 2), places=2)
        self.assertEqual(len(c["lines"]), 3)
        self.assertEqual(plan(prices={"machine_eur_h": 0.0})["cost"]["total_eur"], 0.0, "free is a price")

    def test_what_is_asked_before_starting(self):
        def ids(**k):
            return {x["id"] for x in plan(**k)["safety"]}
        always = {"estop", "held", "limits", "zero", "tool", "ppe"}
        for material in ("al6061", "al7075", "pom", "brass", "steel", "mdf", "cfrp"):
            self.assertLessEqual(always, ids(material=material))
        self.assertIn("chips", ids())
        self.assertLessEqual({"dust", "fire"}, ids(material="mdf"))
        self.assertLessEqual({"dust", "electronics"}, ids(material="cfrp"))
        self.assertIn("z_each_tool", ids())
        self.assertIn("tool_table", ids(controller="linuxcnc", mode="m6"))
        self.assertNotIn("z_each_tool", ids(controller="linuxcnc", mode="m6"))
        self.assertIn("change_height", ids(controller="linuxcnc", mode="m6"))
        self.assertNotIn("change_height", ids(controller="linuxcnc") | ids())
        self.assertNotIn("laser", ids(controller="linuxcnc"))

    def test_what_was_set_by_hand_over_what_is_published_is_ticked_with_its_steps(self):
        p = plan()
        self.assertNotIn("by_hand_values", {x["id"] for x in S.safety(p)})
        for i in (0, 3):
            p["operations"][i]["notices"].append({"code": "dangerous_value", "level": "warning", "text": {"en": "", "es": ""}, "at": None})
        line = next(x for x in S.safety(p) if x["id"] == "by_hand_values")
        self.assertIn("1 and 4", line["text"]["en"])
        self.assertIn("1 y 4", line["text"]["es"])

    def test_when_the_other_simulator_does_not_agree_it_has_to_be_ticked(self):
        p = plan()
        for state in ("not_installed", "failed", "agrees", "differs"):
            p["second_opinion"]["state"] = state
            line = [x["text"] for x in S.safety(p) if x["id"] == "second_opinion"]
            self.assertEqual(len(line), state == "differs")
        self.assertIn("I do not cut", line[0]["en"])
        self.assertIn("no corto", line[0]["es"])

    def test_no_file_is_run_in_the_air_after_another(self):
        """Touching off for the next one writes its Z again, and what the zero had been raised is lost: it would cut."""
        for k in ({}, {"controller": "linuxcnc", "mode": "m6"}):
            said = next(x["text"] for x in plan(**k)["safety"] if x["id"] == "dry_run")
            self.assertIn("before going on to the next", said["en"])
            self.assertIn("Never all of them in the air first", said["en"])
            self.assertIn("antes de pasar al siguiente", said["es"])
            self.assertIn("Nunca todos seguidos en el aire", said["es"])

    def test_gloves_are_only_for_cleaning(self):
        """Fine dust asks for gloves, and the spindle catches them."""
        for material in ("cfrp", "al6061"):
            said = next(x["text"] for x in plan(material=material)["safety"] if x["id"] == "ppe")
            self.assertIn("only to clean, with it stopped", said["en"])
            self.assertIn("solo para limpiar, con él parado", said["es"])

    def test_a_grip_with_a_warning_is_ticked_with_its_setup(self):
        p = plan()
        self.assertNotIn("grip", {x["id"] for x in S.safety(p)})
        for code in ("thin_grip", "short_grip", "low_grip", "round_outline", "hollow_grip", "no_rest"):
            for n in (1, 2):
                words = {"en": f"In setup {n} the 5 mm.", "es": f"En el montaje {n} los 5 mm."}
                p["notices"] = [{"code": code, "level": "warning", "text": words, "at": None}]
                line = next(x for x in S.safety(p) if x["id"] == "grip")
                self.assertIn(f"setup {n}", line["text"]["en"])
                self.assertIn(f"montaje {n}", line["text"]["es"])
        p["notices"] *= 2
        p["operations"][0]["notices"].append({"code": "dangerous_value", "level": "warning", "text": {"en": "", "es": ""}, "at": None})
        every = [x["id"] for x in S.safety(p)]
        self.assertEqual(len(every), len(set(every)), "the app refuses a list with an id twice")

    def test_where_the_belt_goes_is_ticked_in_the_mills_that_have_two_places_for_it(self):
        """The plan counts on the force of one of them; the machine does not know which one it has."""
        belts = [r["machine"] for r in cutting.data()["rules"]["spindles"]["table"] if "belt" in r]
        self.assertEqual(sorted(x["rpm_max"] for x in belts), [2800, 10000])
        for machine in belts:
            line = next(x for x in S.safety(plan(**machine)) if x["id"] == "belt")
            self.assertIn("rápida", line["text"]["es"])
        self.assertNotIn("belt", {x["id"] for x in S.safety(plan())})

    def test_the_csv_is_read_back_and_no_cell_is_a_formula(self):
        p = plan()
        p["tools"][2]["thread"] = '=HYPERLINK("x")'
        rows = list(csv.DictReader(io.StringIO(S.tools_csv(p))))
        self.assertEqual([r["id"] for r in rows], ["flat-6", "spot", "tap-m3"])
        self.assertEqual((rows[0]["d_mm"], rows[0]["steps"]), ("6.0", "1 4"))
        self.assertFalse(any((v or "")[:1] in ("=", "+", "@") for r in rows for v in r.values()))

    def test_minutes_as_they_are_said(self):
        self.assertEqual([S.duration(x) for x in (0, 0.5, 3.5, 59.999, 65.0, 120)],
                         ["0 s", "30 s", "3 min 30 s", "1 h", "1 h 5 min", "2 h"])


if __name__ == "__main__":
    unittest.main()
