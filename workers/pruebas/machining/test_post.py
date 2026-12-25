"""G-code: what is written, what the linter refuses, and that what is read back is what was asked for."""
import dataclasses
import math
import re
import unittest

from talos_trabajadores.comun.demostracion import PeticionMala
from talos_trabajadores.machining import post as P
from talos_trabajadores.machining.model import CONTROLLERS, Machine, Move, Operation, Setup, Text, Tool, Toolpath

NONE = Text("", "")
IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
FLAT = Tool("flat-6-3f", 1, "flat", 6.0, flutes=3, flute_length_mm=20, stickout_mm=25, shank_d_mm=6)
DRILL = Tool("drill-2-5", 2, "drill", 2.5, flute_length_mm=25, stickout_mm=30, shank_d_mm=2.5, tip_angle_deg=118)
TAP = Tool("tap-m3", 3, "tap", 3.0, thread="M3")
SAFE = 5.0


def machine(controller="grbl", **more):
    return Machine(controller, **{"coolant": ["flood", "mist"], "spinup_s": 4.0, **more})


def setup(id="s1", n=1, **more):
    return Setup(id, n, Text("Top", "Arriba"), (0, 0, 1), IDENTITY, (80, 60, 12), **more)


def op(id, tool, n=1, kind="rough", setup="s1", title=None, **more):
    more = {"rpm": 18000.0, "feed_mm_min": 900.0, "plunge_mm_min": 300.0, "coolant_codes": ["M8"], **more}
    return Operation(id, n, setup, kind, title or Text(f"Step {n}", f"Paso {n}"), NONE, NONE, tool.id, 0.0, -5.0, **more)


def r(x, y, z):
    return Move("rapid", x, y, z)


def f(x, y, z, feed=900.0):
    return Move("feed", x, y, z, feed)


def pocket():
    """Down in a helix, one full circle, a line of 0.0001 mm, a fillet and out: what `toolpath/` really gives, with 4 decimals."""
    a = math.radians(40)
    return [r(33.0, 20.0, SAFE), r(33.0, 20.0, 1.0), f(33.0, 20.0, 0.2, 300.0),
            Move("ccw", 27.0, 20.0, -0.9, 455.5, -3.0, 0.0), Move("ccw", 33.0, 20.0, -2.0, 455.5, 3.0, 0.0),
            Move("ccw", 33.0, 20.0, -2.0, 900.0, -3.0, 0.0), f(33.0001, 20.0, -2.0), f(40.0, 20.0, -2.0),
            Move("cw", round(40 + 4 * math.sin(a), 4), round(16 + 4 * math.cos(a), 4), -2.0, 900.0, 0.0, -4.0),
            f(50.1234, 10.5678, -2.0), r(50.1234, 10.5678, SAFE)]


def holes(z=-8.0):
    out = [r(10.0, 10.0, SAFE)]
    for x in (10.0, 70.0):
        out += [r(x, 10.0, SAFE), r(x, 10.0, 1.0), f(x, 10.0, -3.0, 120.0), r(x, 10.0, 1.0), r(x, 10.0, -2.5), f(x, 10.0, z, 120.0),
                r(x, 10.0, 1.0), r(x, 10.0, SAFE)]
    return out


def job():
    """Two setups; in the first, the mill does two steps in a row and then the drill."""
    fit = Text("Fit the 6 mm mill (M6 collet nut).", "Pon la fresa de 6 mm (tuerca M6).")
    ops = [op("s1-rough-1", FLAT, 1, change="manual", change_steps=[fit]),
           op("s1-finish-1", FLAT, 2, "contour_finish", rpm=20000.0, title=Text("Finish: walls; 100%!", "Acabado: paredes; ¡100 %!")),
           op("s1-drill-1", DRILL, 3, "drill", rpm=12000.0, feed_mm_min=120.0, change="manual"),
           op("s2-rough-1", FLAT, 4, setup="s2")]
    paths = {o.id: Toolpath(o.id, holes() if o.kind == "drill" else pocket()) for o in ops}
    return [setup(), setup("s2", 2)], ops, paths, [FLAT, DRILL, TAP]


def write(controller="grbl", tool_change="auto", what=None, **more):
    setups, ops, paths, tools = what or job()
    return P.write(setups, ops, paths, tools, machine(controller, **more), tool_change, "Soporte de servo «Ñandú»")


def runs(files):
    return [x for x in files if x.kind == "run"]


def blocks(text):
    return [x for x in text.splitlines() if not x.startswith("(")]


def codes(notices):
    return {n.code for n in notices}


GOOD = """(TALOS)
G21
G90
G17
G94
G40
G49
G54
T1
M5
G0 Z15.000
S12000 M3
G4 P4.0
M8
G0 X10.000 Y10.000
G0 Z2.000
G1 Z-1.000 F120.0
G1 X20.000 F600.0
G2 X30.000 Y10.000 I5.000 J0.000
G0 Z15.000
M5
M9
M30
"""


class Mode(unittest.TestCase):
    def test_only_linuxcnc_with_a_changer_keeps_everything_in_one_file(self):
        self.assertEqual(P.mode(machine("linuxcnc", atc=True)), "m6")
        self.assertEqual(P.mode(machine("linuxcnc")), "split")
        self.assertEqual(P.mode(machine("grblhal", atc=True)), "split")
        self.assertEqual(P.mode(machine("linuxcnc"), "m6"), "m6")
        self.assertEqual(P.mode(machine("linuxcnc", atc=True), "split"), "split")

    def test_asking_the_others_for_m6_is_a_bad_request(self):
        for c in ("grbl", "grblhal", "fluidnc"):
            with self.subTest(c), self.assertRaises(PeticionMala) as e:
                P.mode(machine(c), "m6")
            self.assertEqual(e.exception.codigo, "bad_request")
            self.assertTrue(e.exception.text.en)


class Files(unittest.TestCase):
    def test_one_file_per_stretch_of_a_tool_and_one_per_step(self):
        files = write()
        self.assertEqual([x.file for x in runs(files)], ["gcode/01_s1_flat-6-3f.nc",
                                                         "gcode/02_s1_drill-2-5.nc", "gcode/03_s2_flat-6-3f.nc"])
        self.assertEqual([x.operations for x in runs(files)], [["s1-rough-1", "s1-finish-1"], ["s1-drill-1"], ["s2-rough-1"]])
        self.assertEqual([x.file for x in files if x.kind == "operation"],
                         [f"gcode/by_operation/{i}.nc" for i in ("s1-rough-1", "s1-finish-1", "s1-drill-1", "s2-rough-1")])
        for x in files:
            self.assertEqual(x.lines, len(x.text.splitlines()))
            self.assertEqual(set(x.entry()), {"file", "kind", "setup", "tool", "operations", "lines", "minutes"})

    def test_linuxcnc_with_changer_one_file_per_setup(self):
        files = runs(write("linuxcnc", atc=True))
        self.assertEqual([(x.file, x.tool) for x in files], [("gcode/01_s1.ngc", None), ("gcode/02_s2.ngc", "flat-6-3f")])
        words = blocks(files[0].text)
        for t in ("T1 M6", "T2 M6"):
            i = words.index(t)
            self.assertEqual(words[i + 1], f"G43 H{t[1]}")
            self.assertEqual(words[i - 2:i], ["M5", "M9"])
        self.assertNotIn("G0", " ".join(words[:words.index("T1 M6")]), "the length of the tool in the spindle is not known yet")

    def test_a_step_by_hand_cuts_the_file_in_two(self):
        """Nobody can tap by hand in the middle of a program: there is no stop in it."""
        setups, ops, paths, tools = job()
        ops[1].n, ops[2].n, ops[3].n = 3, 4, 5
        ops.append(op("s1-tap-1", TAP, 2, "tap", manual=True))
        paths["s1-tap-1"] = Toolpath("s1-tap-1", [])
        for controller, more in (("grbl", {}), ("linuxcnc", {"atc": True})):
            files = write(controller, what=(setups, ops, paths, tools), **more)
            self.assertEqual(runs(files)[0].operations, ["s1-rough-1"])
            self.assertNotIn("s1-tap-1", [i for x in files for i in x.operations])

    def test_a_step_with_nothing_to_cut_has_no_file(self):
        setups, ops, paths, tools = job()
        paths["s1-drill-1"] = Toolpath("s1-drill-1", [])
        self.assertNotIn("s1-drill-1", [i for x in write(what=(setups, ops, paths, tools)) for i in x.operations])

    def test_the_minutes_are_those_of_its_steps_and_the_wait_of_the_spindle(self):
        setups, ops, paths, tools = job()
        for o in ops:
            o.time = {"cut": 2.0, "rapid": 0.5, "change": 3.0, "total": 5.5}
        files = write(what=(setups, ops, paths, tools))
        self.assertAlmostEqual(files[0].minutes, 5.0 + 2 * 4 / 60)              # two speeds: it waits twice
        self.assertAlmostEqual(files[1].minutes, 2.5 + 4 / 60)


class Text_(unittest.TestCase):
    def test_every_file_of_every_controller_passes_the_linter_and_reads_back_the_same(self):
        setups, ops, paths, tools = job()
        for c in CONTROLLERS:
            for more in ({}, {"atc": True}):
                m = machine(c, **more)
                for x in write(c, **more):
                    with self.subTest(c, file=x.file, **more):
                        self.assertEqual(P.lint(x.text, c, m), [])
                        self.assertEqual(P.compare(x, c, ops, paths), [])

    def test_the_rules_of_our_own_files(self):
        for c in CONTROLLERS:
            for x in write(c, atc=True):
                with self.subTest(c, file=x.file):
                    self.assertTrue(x.text.isascii() and x.text.endswith("M30\n"))
                    self.assertLessEqual(max(map(len, x.text.splitlines())), 70)
                    self.assertNotRegex(x.text, r"G53|G28|G30|G92|G10|M0\b|M1\b|G8[1-9]|-0\.000|e-")
                    for line in x.text.splitlines():
                        if line.startswith("("):
                            self.assertNotRegex(line[1:-1], r"[!~?%\[\]();#]")
                            self.assertNotRegex(line, r"(?i)M0*6")
                        else:
                            self.assertNotIn("(", line)
                            self.assertLessEqual(len(re.findall("M", line)), 1)
                    if c != "linuxcnc":
                        self.assertNotIn("M6", x.text)

    def test_the_first_move_goes_up_alone_and_the_spindle_has_its_wait(self):
        words = blocks(write()[0].text)
        first = next(i for i, w in enumerate(words) if w.startswith("G0"))
        self.assertEqual(words[first:first + 6], ["G0 Z5.000", "S18000 M3", "G4 P4.0", "M8", "G0 X33.000 Y20.000", "G0 Z1.000"])
        self.assertEqual(words[:first], ["G21", "G90", "G17", "G94", "G40", "G49", "G54", "T1", "M5"])
        self.assertEqual(words[-4:], ["G0 Z5.000", "M5", "M9", "M30"])

    def test_over_the_clamps_of_its_setup(self):
        setups, ops, paths, tools = job()
        setups[0].keepout = [[-10, 0, -8, 0, 60, 12.0]]
        words = blocks(write(what=(setups, ops, paths, tools))[0].text)
        self.assertGreater(float(next(w for w in words if w.startswith("G0 Z"))[4:]), 12.0)

    def test_between_steps_it_goes_up_before_going_across(self):
        words = blocks(write()[0].text)
        i = words.index("S20000 M3")
        self.assertEqual(words[i - 1], "G0 Z5.000")
        self.assertEqual(words[i + 1:i + 3], ["G4 P4.0", "G0 X33.000 Y20.000"])

    def test_the_comments_say_what_to_do_in_both_languages(self):
        text, second = (x.text for x in write()[:2])
        for x in ("Fit the 6 mm mill - metric 6 collet nut", "Pon la fresa de 6 mm - tuerca metrica 6",
                  "Finish: walls, 100 percent", "Soporte de servo Nandu", "G54"):
            self.assertIn(x, text)
        self.assertIn("Zero of X and Y of this setup, G54", text)
        self.assertIn("X and Y stay", second)

    def test_each_file_says_the_z_to_write_where_the_new_tool_touches(self):
        """After facing 1 mm, the top is no longer 0: whoever writes 0 there cuts everything 1 mm too deep."""
        setups, ops, paths, tools = job()
        ops[0].kind = "face"
        ops[0].touch = {"x": 40.0, "y": 30.0, "z_mm": 0.0, "flat_mm": 60.0}
        ops[1].touch = {"x": 41.0, "y": 31.0, "z_mm": -1.0, "flat_mm": 60.0}
        ops[2].touch = {"x": 12.5, "y": 30.0, "z_mm": -1.0, "flat_mm": 12.0}
        files = {x.file: x.text for x in write(what=(setups, ops, paths, tools))}
        for file, at, z in (("01_s1_flat-6-3f", "X40.000 Y30.000", "Z = 0.000"), ("02_s1_drill-2-5", "X12.500 Y30.000", "Z = -1.000"),
                            ("by_operation/s1-finish-1", "X41.000 Y31.000", "Z = -1.000")):
            with self.subTest(file):
                text = files[f"gcode/{file}.nc"]
                self.assertEqual(text.count(f"({z})\n"), 1, "the number, alone in its line")
                self.assertIn(at, text[:text.index(f"({z})")])
                self.assertEqual(P.lint(text, "grbl", machine()), [])

    def test_with_nowhere_to_touch_it_does_not_make_up_a_number(self):
        text = write()[1].text
        self.assertNotIn("Z = ", text)
        self.assertIn("nothing flat is left on top", text)
        self.assertIn("arriba ya no queda donde tocar", text)

    def test_with_the_lengths_in_the_table_z_is_still_to_be_set_in_each_setup(self):
        for x in write("linuxcnc", atc=True):
            self.assertIn("(Zero of X, Y and Z of ", x.text)
            self.assertIn("(Cero de X, Y y Z de ", x.text)
        self.assertNotIn("X, Y and Z of ", "".join(x.text for x in write()))

    def test_z_stays_only_after_a_file_with_the_same_tool_in_the_same_setup(self):
        """A new setup may begin with the tool the one before ended with: the part has been turned over, and nothing stays."""
        setups, ops, paths, tools = job()
        for o in ops:
            o.change = "none"
        self.assertNotIn("Z stays as it is", "".join(x.text for x in write(what=(setups, ops, paths, tools))))
        ops[1:1] = [op("s1-tap-1", TAP, 2, "tap", manual=True)]
        for n, o in enumerate(ops, 1):
            o.n = n
        paths["s1-tap-1"] = Toolpath("s1-tap-1", [])
        files = runs(write(what=(setups, ops, paths, tools)))
        self.assertEqual(["Z stays as it is" in x.text for x in files], [False, True, False, False], [x.file for x in files])

    def test_the_first_file_of_a_setup_says_how_its_z_is_set_and_to_clear_the_way(self):
        """After touching on a gauge block, going to the safe height is a rapid down into it."""
        setups, ops, paths, tools = job()
        setups[1].zero = [Text("X: the left side.", "X: el lado izquierdo."),
                          Text("Z: put a gauge block beside it.", "Z: pon un taco al lado."),
                          Text("Z: raise the tool over the block.", "Z: sube la herramienta por encima del taco.")]
        x = next(x for x in runs(write(what=(setups, ops, paths, tools))) if x.setup == "s2")
        for said in ("Z: put a gauge block beside it.", "Z: raise the tool over the block.", "Z: pon un taco al lado."):
            self.assertIn(said, x.text)
        for x in write():                                           # no place to touch in any of them
            self.assertRegex(x.text, r"take away what it touched")
            self.assertRegex(x.text, r"quita lo que ha tocado")

    def test_a_step_on_its_own_says_its_own_z_and_what_comes_before(self):
        setups, ops, paths, tools = job()
        spot = {"x": 40.0, "y": 30.0, "flat_mm": 60.0}
        alone = {"s1-rough-1": {**spot, "z_mm": 0.0}, "s1-finish-1": {**spot, "z_mm": -1.0}, "s1-drill-1": None,
                 "s2-rough-1": {**spot, "z_mm": 0.0}}
        files = {x.operations[0]: x for x in P.write(setups, ops, paths, tools, machine(), "auto", "x", alone) if x.kind == "operation"}
        self.assertIn("(Z = -1.000)\n", files["s1-finish-1"].text)
        for ident, x in files.items():
            self.assertNotIn("Z stays as it is", x.text)
            self.assertNotIn("The file before", x.text)
            self.assertEqual(P.compare(x, "grbl", ops, paths), [])
        self.assertNotIn("have to be done", files["s1-rough-1"].text)
        self.assertIn("(Step 1 of the plan has to be done before.)", files["s1-finish-1"].text)
        self.assertIn("(Steps 1 to 3 of the plan have to be done before.)", files["s2-rough-1"].text)
        self.assertIn("(Antes tienen que estar hechos los pasos 1 a 3 del plan.)", files["s2-rough-1"].text)
        self.assertIn("38.000", files["s1-drill-1"].text, "a 50 mm gauge block beside a block of 12")

    def test_over_a_raw_face_the_z_is_a_sum_and_not_a_number(self):
        setups, ops, paths, tools = job()
        ops[3].touch = {"x": 40.0, "y": 30.0, "z_mm": 0.0, "flat_mm": 60.0, "measure_mm": 26.0}
        alone = {o.id: o.touch for o in ops}
        for x in P.write(setups, ops, paths, tools, machine(), "auto", "x", alone):
            if x.setup == "s2":
                self.assertNotIn("(Z = 0.000)", x.text)
                self.assertIn("(Z = 0.000 + what the block measures - 26.000)\n", x.text)
                self.assertIn("(Z = 0.000 + lo que mide el bloque - 26.000)\n", x.text)
                self.assertIn("26.400, write 0.400", x.text)
                self.assertIn("26.400, escribe 0.400", x.text)
                self.assertEqual(P.lint(x.text, "grbl", machine()), [])
                self.assertEqual(P.compare(x, "grbl", ops, paths), [])
                x.text = x.text.replace("- 26.000)", "- 25.000)")
                self.assertEqual(codes(P.compare(x, "grbl", ops, paths)), {"gcode_differs"})

    def test_after_a_change_of_tool_it_goes_up_if_it_is_low_and_never_down(self):
        """The file does not know where M6 leaves Z: a longer tool may be inside the part, and one in the changer must not go down there."""
        for how, more in (("auto", {"atc": True}), ("m6", {})):
            words = blocks(write("linuxcnc", how, **more)[0].text)
            for n, t in enumerate(("T1 M6", "T2 M6"), 1):
                with self.subTest(how, tool=t):
                    i = words.index(t)
                    self.assertEqual(words[i + 1:i + 5], [f"G43 H{n}", f"o{n} if [#5422 LT 5.000]", "G0 Z5.000", f"o{n} endif"])
                    first = [w for w in words[i + 5:] if w.startswith("G0")][:2]
                    self.assertRegex(first[0], r"^G0 X\S+ Y\S+$")
                    self.assertRegex(first[1], r"^G0 Z\S+$")
        for x in write("linuxcnc") + write("grblhal", atc=True):
            self.assertNotRegex("\n".join(blocks(x.text)), r"[\[#o]")

    def test_it_goes_up_over_the_clamps(self):
        setups, ops, paths, tools = job()
        setups[0].keepout = [[-10, 0, -8, 0, 60, 12.0]]
        x = write("linuxcnc", atc=True, what=(setups, ops, paths, tools))[0]
        self.assertIn("o2 if [#5422 LT 13.000]\nG0 Z13.000\no2 endif\n", x.text)
        self.assertEqual(P.compare(x, "linuxcnc", ops, paths), [])
        x.text = x.text.replace("o2 if [#5422 LT 13.000]\nG0 Z13.000", "o2 if [#5422 LT 5.000]\nG0 Z5.000")
        self.assertEqual(P.lint(x.text, "linuxcnc", machine("linuxcnc", atc=True)), [], "the linter does not know of the clamps")
        self.assertEqual(codes(P.compare(x, "linuxcnc", ops, paths)), {"gcode_differs"})

    def test_a_file_with_changes_says_that_the_machine_has_to_go_up_for_them(self):
        for how, more in (("auto", {"atc": True}), ("m6", {})):
            for x in write("linuxcnc", how, **more):
                said = re.sub(r"\)\n\((- )?", " ", x.text)
                for w in ("has to raise Z by itself", "tiene que subir la Z sola", "TOOL_CHANGE_QUILL_UP = 1", "TOOL_CHANGE_POSITION",
                          "one file per tool", "un fichero por herramienta"):
                    self.assertIn(w, said)
        self.assertNotIn("QUILL", "".join(x.text for x in write("linuxcnc") + write()))

    def test_no_part_of_a_comment_is_an_order_of_linuxcnc(self):
        for word in ("logopen,/tmp/x", "py,import os", "abort,x", "MSG,x", "print,x", "debug,x", "l og,x", "probeopen x", "logclose"):
            for k in range(0, 70, 3):
                text = P.write(*job(), machine("linuxcnc"), "auto", "x" * k + " " + word)[0].text
                for line in text.splitlines():
                    if line.startswith("("):
                        self.assertNotRegex(line.lower().replace(" ", ""), 
                                            r"^\((logopen|py,|abort|msg|print|debug|log,|probeopen|logclose)")
                self.assertEqual(P.lint(text, "linuxcnc", machine("linuxcnc")), [])

    def test_linuxcnc_split_has_no_tool_word(self):
        """A T that is not in its tool table is an error there."""
        self.assertNotRegex("\n".join(blocks(write("linuxcnc")[0].text)), r"T\d")

    def test_the_coolant_goes_alone_and_stops_when_the_next_step_has_none(self):
        setups, ops, paths, tools = job()
        ops[1].coolant_codes = []
        words = blocks(write("fluidnc", what=(setups, ops, paths, tools))[0].text)
        self.assertIn("M8", words)
        self.assertLess(words.index("M8"), words.index("M9"))
        self.assertLess(words.index("M9"), words.index("S20000 M3"))

    def test_grbl_has_no_m7_so_it_says_to_do_it_by_hand(self):
        setups, ops, paths, tools = job()
        ops[0].coolant_codes = ["M7"]
        text = write(what=(setups, ops, paths, tools))[0].text
        self.assertNotIn("M7", blocks(text))
        self.assertRegex(text, r"by hand")
        self.assertIn("M7", blocks(write("grblhal", what=(setups, ops, paths, tools))[0].text))

    def test_an_arc_whose_ends_round_to_the_same_point_is_not_a_full_turn(self):
        a = 0.0002 / 3
        end = (30 + 3 * math.cos(a), 20 + 3 * math.sin(a))
        moves = [r(33, 20, SAFE), f(33, 20, -1), Move("ccw", *end, -1.0, 900.0, -3.0, 0.0), f(40, 20, -1), r(40, 20, SAFE)]
        self.check_no_turn(moves)

    def test_nor_one_that_rounding_turns_the_other_way(self):
        """Its start and its end go to points of the grid a hair behind each other: read as it is written, almost a whole turn."""
        c, rr = (10.0, 10.0), 200.0
        a0, a1 = math.radians(90.0), math.radians(90.0) + 0.0004 / rr
        p = [(c[0] + rr * math.cos(a), c[1] + 0.00049 + rr * math.sin(a)) for a in (a0, a1)]
        moves = [r(*p[0], SAFE), f(*p[0], -1), Move("ccw", *p[1], -1.0, 900.0, c[0] - p[0][0], c[1] + 0.00049 - p[0][1]),
                 f(0, 0, -1), r(0, 0, SAFE)]
        self.check_no_turn(moves)

    def check_no_turn(self, moves):
        o = op("s1-rough-1", FLAT)
        x = P.write([setup()], [o], {o.id: Toolpath(o.id, moves)}, [FLAT], machine())[0]
        self.assertNotRegex(x.text, r"G[23] ")
        self.assertEqual(P.compare(x, "grbl", [o], {o.id: Toolpath(o.id, moves)}), [])

    def test_a_whole_turn_goes_in_two_halves(self):
        """grbl works in single precision and with the coordinates of the machine: an arc that ends where it begins may turn nothing."""
        words = blocks(write()[0].text)
        i = words.index("G3 X27.000 Y20.000 I-3.000 J0.000 F900.0")
        self.assertEqual(words[i + 1], "G3 X33.000 Y20.000 I3.000 J0.000")
        moves = [r(33, 20, SAFE), f(33, 20, 0), Move("cw", 33.0, 20.0, -1.0, 900.0, -3.0, 0.0), f(40, 20, -1), r(40, 20, SAFE)]
        o = op("s1-rough-1", FLAT)
        x = P.write([setup()], [o], {o.id: Toolpath(o.id, moves)}, [FLAT], machine())[0]
        self.assertIn("G2 X27.000 Y20.000 Z-0.500 I-3.000 J0.000", x.text)
        self.assertEqual(P.compare(x, "grbl", [o], {o.id: Toolpath(o.id, moves)}), [])
        x.text = x.text.replace("G2 X33.000 Y20.000 Z-1.000 I3.000 J0.000\n", "G1 X33.000 Y20.000 Z-1.000\n")
        self.assertEqual(codes(P.compare(x, "grbl", [o], {o.id: Toolpath(o.id, moves)})), {"gcode_differs"})

    def test_many_random_arcs_stay_under_the_error_the_controllers_allow(self):
        import random
        rnd = random.Random(7)
        for _ in range(3000):
            cx, cy, rad = rnd.uniform(-90, 90), rnd.uniform(-90, 90), 10 ** rnd.uniform(-1.3, 2.5)
            a, b = rnd.uniform(0, 7), 10 ** rnd.uniform(-5, 0.79)
            ends = [(round(cx + rad * math.cos(t), 4), round(cy + rad * math.sin(t), 4)) for t in (a, a + b)]
            kind = "ccw"
            if rnd.random() < 0.5:
                ends.reverse()
                kind = "cw"
            (x0, y0), (x1, y1) = ends
            if ends[0] == ends[1]:
                continue
            o = op("s1-rough-1", FLAT)
            arc = Move(kind, x1, y1, -1.0, 900.0, round(cx - x0, 4), round(cy - y0, 4))
            path = {o.id: Toolpath(o.id, [r(x0, y0, SAFE), f(x0, y0, -1), arc, r(x1, y1, SAFE)])}
            x = P.write([setup()], [o], path, [FLAT], machine())[0]
            self.assertEqual(P.lint(x.text, "grbl", machine()), [], x.text)
            self.assertEqual(P.compare(x, "grbl", [o], path), [], (path, x.text))


class Tapping(unittest.TestCase):
    def what(self, feed=400.0):
        o = op("s1-tap-1", TAP, kind="tap", rpm=800.0, feed_mm_min=feed)
        moves = [r(10, 10, SAFE), r(10, 10, 1), f(10, 10, -8, feed), f(10, 10, 1, feed), r(10, 10, SAFE)]
        return [setup()], [o], {o.id: Toolpath(o.id, moves)}, [TAP]

    def test_with_the_encoder_of_linuxcnc_in_step_with_the_spindle(self):
        w = self.what()
        m = machine("linuxcnc", atc=True, rigid_tapping=True, rpm_min=100)
        x = P.write(*w, m)[0]
        self.assertIn("G33.1 Z-8.000 K0.500", blocks(x.text))
        self.assertEqual(P.lint(x.text, "linuxcnc", m), [])
        self.assertEqual(P.compare(x, "linuxcnc", w[1], w[2]), [])

    def test_a_feed_that_is_not_the_pitch_is_noticed(self):
        w = self.what(500.0)
        m = machine("linuxcnc", rigid_tapping=True, rpm_min=100)
        self.assertEqual(codes(P.compare(P.write(*w, m)[0], "linuxcnc", w[1], w[2])), {"gcode_differs"})

    def test_no_other_controller_taps_with_a_g1(self):
        for m in (machine("grbl", rigid_tapping=True), machine("grblhal", rigid_tapping=True), machine("linuxcnc")):
            with self.subTest(m.controller), self.assertRaises(PeticionMala):
                P.write(*self.what(), m)


class Lint(unittest.TestCase):
    def wrong(self, code, old, new, dialect="grbl", text=GOOD, m=None):
        self.assertIn(old, text)
        found = P.lint(text.replace(old, new, 1), dialect, m)
        self.assertIn(code, codes(found), [n.text.en for n in found])
        self.assertTrue(all(n.level == "error" and n.text.en and n.text.es for n in found))

    def test_a_good_file_has_nothing(self):
        for c in ("grbl", "grblhal"):
            self.assertEqual(P.lint(GOOD, c), [])
        self.assertEqual(P.lint(GOOD, "fluidnc", machine("fluidnc")), [])

    def test_words_the_controller_does_not_take(self):
        self.wrong("word_not_accepted", "T1\n", "T1 M6\n")
        self.wrong("word_not_accepted", "M8", "M7")
        self.wrong("word_not_accepted", "G40", "G64 P0.010")
        self.wrong("word_not_accepted", "G40", "G80")
        self.wrong("word_not_accepted", "G40", "G17.1")
        self.wrong("word_not_accepted", "G40", "G95")
        self.wrong("word_not_accepted", "M8", "M8", "fluidnc")                  # silent if its pin is not in the configuration
        self.wrong("word_not_accepted", "T1\n", "T1 M6\n", "fluidnc", m=machine("fluidnc", atc=True))

    def test_words_we_never_write_though_it_takes_them(self):
        for w in ("G53 G0 Z0.000", "G28", "G30", "G92 X0.000", "G10 L20 P1 Z0.000", "M0", "M1", "G20", "G91",
                  "G18", "M2", "N10 G40", "G83 X1.000 Y1.000 Z-1.000 R1.000 Q1.000"):
            with self.subTest(w):
                self.assertTrue(codes(P.lint(GOOD.replace("G40", w, 1), "grblhal")) & {"word_not_accepted", "word_not_ours"})

    def test_two_of_a_group_and_a_repeated_letter(self):
        self.wrong("same_group", "G0 X10.000 Y10.000", "G0 G1 X10.000 Y10.000 F100.0")
        self.wrong("same_group", "G17", "G17 G90 G54 G55")
        self.wrong("repeated_letter", "G0 X10.000 Y10.000", "G0 X10.000 X11.000")
        self.wrong("one_m_per_line", "M5\nM9\n", "M5 M9\n")
        self.wrong("coolant_alone", "M8\nG0 X10.000 Y10.000", "M8 G0 X10.000 Y10.000")

    def test_words_nobody_uses(self):
        self.wrong("unused_word", "G0 X10.000 Y10.000", "G0 X10.000 Y10.000 I1.000")
        self.wrong("unused_word", "G17", "G17 P1.000")
        self.wrong("unused_word", "G0 Z2.000", "Z2.000")

    def test_arcs(self):
        bad = GOOD.replace("G2 X30.000 Y10.000 I5.000 J0.000", "G2 X30.004 Y10.000 I5.000 J0.000")
        self.assertIn("arc_radius", codes(P.lint(bad, "grbl")))
        good = GOOD.replace("G2 X30.000 Y10.000 I5.000 J0.000", "G2 X30.002 Y10.000 I5.000 J0.000")
        self.assertEqual(P.lint(good, "grbl"), [])
        self.wrong("arc_whole_turn", "G2 X30.000 Y10.000 I5.000 J0.000", "G2 X20.000 Y10.000 I5.000 J0.000")
        self.wrong("arc_form", "I5.000 J0.000", "R5.000")
        self.wrong("arc_form", "I5.000 J0.000", "I5.000")
        self.wrong("arc_form", "G2 X30.000 Y10.000 I5.000 J0.000", "G2 X20.000 I5.000 J0.000")

    def test_how_it_is_written(self):
        self.wrong("line_too_long", "(TALOS)", "(" + "a" * 70 + ")")
        self.wrong("bad_comment", "(TALOS)", "(TALOS (nested))")
        self.wrong("bad_comment", "(TALOS)", "(for metric thread M06)")
        self.wrong("bad_comment", "(TALOS)", "(stop!)")
        for word in ("logopen,/tmp/x", "  PY,import os", "abort,x", "L o g,x", "MSG,x", "logclose"):
            self.wrong("bad_comment", "(TALOS)", f"({word})")
        self.wrong("bad_comment", "G17", "G17 (plane)")
        self.wrong("bad_comment", "G17", "G17 ; plane")
        self.wrong("bad_character", "(TALOS)", "(está)")
        self.wrong("bad_character", "G17", "G17\t")
        for n in ("1e2", "1,5", "-0.000", "1.2345", "123456.789", ".5", "+1.000", ""):
            with self.subTest(n):
                self.wrong("bad_number", "X20.000 F600.0", f"X{n} F600.0")
        self.wrong("bad_number", "G17", "%")
        self.wrong("bad_number", "G17", "g17")

    def test_the_state_of_the_machine(self):
        self.wrong("no_feed", " F120.0", "")
        self.wrong("spindle_stopped", "S12000 M3\n", "S12000\n")
        self.wrong("spindle_stopped", "S12000 M3\n", "M3\n")
        self.wrong("spindle_stopped", "G1 X20.000 F600.0", "M5\nG1 X20.000 F600.0")
        self.wrong("first_move", "G0 Z15.000\nS12000", "G0 X0.000 Y0.000 Z15.000\nS12000")
        self.wrong("first_move", "G0 Z15.000\nS12000", "S12000")
        self.wrong("state_not_set", "G21\n", "")
        self.wrong("state_not_set", "G54\n", "")
        self.wrong("state_not_set", "T1\nM5\n", "T1\n")
        self.wrong("state_not_set", "G40\n", "")
        self.wrong("state_not_set", "G49\n", "")
        self.wrong("second_wcs", "M8\n", "M8\nG55\n")
        self.wrong("second_wcs", "M8\n", "M8\nG54\n")
        self.wrong("no_end", "M30\n", "")
        self.wrong("after_end", "M30\n", "M30\nG0 Z15.000\n")
        self.wrong("not_stopped", "M5\nM9\nM30", "M9\nM30")
        self.wrong("not_stopped", "M5\nM9\nM30", "M5\nM30")
        self.wrong("no_retract", "G0 Z15.000\nM5\nM9\nM30", "M5\nM9\nM30")

    def test_the_limits_of_the_machine(self):
        m = machine(rpm_min=10000, rpm_max=24000, feed_max_mm_min=3000, plunge_max_mm_min=200)
        self.assertEqual(P.lint(GOOD, "grbl", m), [])
        self.wrong("speed_out_of_range", "S12000", "S8000", m=m)
        self.wrong("speed_out_of_range", "S12000", "S25000", m=m)
        self.wrong("feed_out_of_range", "F600.0", "F3000.1", m=m)
        self.wrong("feed_out_of_range", "F120.0", "F200.1", m=m)

    def test_linuxcnc_the_length_of_the_tool_before_moving(self):
        text = runs(write("linuxcnc", atc=True))[0].text
        m = machine("linuxcnc", atc=True)
        self.wrong("no_length", "G43 H1\n", "", "linuxcnc", text, m)
        self.wrong("no_length", "G43 H2\n", "G43 H1\n", "linuxcnc", text, m)
        self.wrong("not_stopped", "M5\nM9\nT2 M6", "M9\nT2 M6", "linuxcnc", text, m)
        self.wrong("length_left_on", "G49\nM30", "M30", "linuxcnc", text, m)
        self.wrong("path_tolerance", "G64 P0.010", "G64 P0.100", "linuxcnc", text, m)
        self.wrong("first_move", "G0 X33.000 Y20.000\nG0 Z5.000", "G0 Z5.000\nG0 X33.000 Y20.000", "linuxcnc", text, m)
        self.wrong("first_move", "G0 X33.000 Y20.000\nG0 Z5.000", "G0 X33.000 Y20.000\nG1 Z1.000 F100.0", "linuxcnc", text, m)
        by_hand = runs(write("linuxcnc", "m6"))[0].text
        self.wrong("first_move", self.UP, "", "linuxcnc", by_hand, machine("linuxcnc"))

    UP = "o1 if [#5422 LT 5.000]\nG0 Z5.000\no1 endif\n"

    def test_linuxcnc_goes_up_after_each_change_in_these_words_and_no_others(self):
        m = machine("linuxcnc", atc=True)
        text = runs(write("linuxcnc", atc=True))[0].text
        self.assertEqual(P.lint(text, "linuxcnc", m), [])
        for new in ("", "G0 Z5.000\n", "G0 Z[[#5422 + 5.000 + ABS[#5422 - 5.000]] / 2]\n"):          # as before, down, and in one line
            with self.subTest(new):
                self.wrong("first_move", self.UP, new, "linuxcnc", text, m)
        for old, new in (("LT", "GT"), ("LT", "LE"), ("#5422", "#5421"), ("#5422", "#<_z>"), ("[#5422 LT 5.000]", "[1]"), ("o1 if", "O1 IF"),
                         ("LT 5.000", "LT 5"), ("LT 5.000", "LT -5.000"), ("LT 5.000", "LT 1.000"), ("G0 Z5.000", "G0 Z1.000"),
                         ("G0 Z5.000", "G1 Z5.000"), ("G0 Z5.000", "G0 X1.000 Z5.000"), ("G0 Z5.000\n", ""), ("o1 endif\n", ""),
                         ("o1 endif", "o2 endif"), ("o1 endif", "o1 else"), ("G0 Z5.000\n", "G0 Z5.000\nG0 X0.000 Y0.000\n")):
            with self.subTest(old, new=new):
                self.assertIn(old, self.UP)
                self.assertTrue(P.lint(text.replace(self.UP, self.UP.replace(old, new, 1), 1), "linuxcnc", m))
        self.wrong("bad_number", "o2 if", "o1 if", "linuxcnc", text.replace("o2 endif", "o1 endif"), m)
        self.wrong("bad_number", self.UP, self.UP + self.UP.replace("o1", "o9"), "linuxcnc", text, m)
        self.wrong("bad_number", "G43 H1\n" + self.UP, self.UP + "G43 H1\n", "linuxcnc", text, m)
        self.wrong("bad_number", "S20000 M3\n", "S20000 M3\n" + self.UP.replace("o1", "o9"), "linuxcnc", text, m)
        self.wrong("bad_number", "S20000 M3\n", "#1 = 2\nS20000 M3\n", "linuxcnc", text, m)
        self.wrong("bad_number", "G0 X10.000 Y10.000", self.UP + "G0 X10.000 Y10.000")
        split = write("linuxcnc")[0].text
        self.wrong("bad_number", "M5\nG0 Z5.000\n", "M5\n" + self.UP, "linuxcnc", split, machine("linuxcnc"))

    def test_the_same_fault_a_thousand_times_is_said_once(self):
        found = P.lint(GOOD.replace("G1 X20.000 F600.0", "\n".join(["G1 X20.000 F9999.0"] * 1000)), "grbl", machine())
        self.assertEqual(len(found), 1)
        self.assertIn("1000", found[0].text.en)


class ReadBack(unittest.TestCase):
    def test_what_is_read(self):
        moves = P.read(GOOD, "grbl")
        self.assertEqual([(m.kind, m.z) for m in moves], [("rapid", 15.0), ("rapid", 15.0), ("rapid", 2.0), ("feed", -1.0), ("feed", -1.0),
                                                          ("cw", -1.0), ("rapid", 15.0)])
        self.assertTrue(math.isnan(moves[0].x))
        self.assertEqual((moves[4].x, moves[4].y, moves[4].f, moves[4].rpm, moves[4].line), (20.0, 10.0, 600.0, 12000.0, 18))
        self.assertEqual((moves[5].i, moves[5].j), (5.0, 0.0))

    def test_what_it_does_not_know_it_does_not_guess(self):
        for w in ("G91", "G20", "G18", "G81 X1.000 Y1.000 Z-1.000 R1.000", "G53 G0 Z0.000", "G92 X0.000", "hello",
                  "G2 X1.000 Y1.000 R3.000"):
            with self.subTest(w), self.assertRaises(P.Unreadable):
                P.read(GOOD.replace("G40", w, 1), "linuxcnc")

    def test_going_up_if_it_is_low_leaves_the_height_unknown(self):
        text = runs(write("linuxcnc", atc=True))[0].text
        up, across, down = P.read(text, "linuxcnc")[:3]
        self.assertEqual((up.kind, up.z, up.up, across.up), ("rapid", 5.0, True, False))
        self.assertTrue(math.isnan(up.x) and math.isnan(across.z))
        self.assertEqual((down.x, down.y, down.z), (33.0, 20.0, 5.0))
        for old, new in (("G0 Z5.000\no1", "G0 Z4.000\no1"), ("LT", "GT"), ("#5422", "#5421"), ("o1 endif", "o2 endif"), ("o1 endif\n", "")):
            with self.subTest(old, new=new), self.assertRaises(P.Unreadable):
                P.read(text.replace(old, new, 1), "linuxcnc")
        with self.assertRaises(P.Unreadable):
            P.read(text, "grblhal")

    def differs(self, old, new):
        setups, ops, paths, tools = job()
        x = write()[0]
        self.assertIn(old, x.text)
        x.text = x.text.replace(old, new, 1)
        found = P.compare(x, "grbl", ops, paths)
        self.assertEqual(codes(found), {"gcode_differs"}, new)
        self.assertEqual((found[0].level, found[0].setup), ("error", "s1"))

    def test_anything_changed_in_the_file_is_noticed(self):
        self.differs("X40.000", "X40.003")
        self.differs("G0 Z1.000", "G0 Z0.990")
        self.differs("G0 Z1.000", "G1 Z1.000 F900.0")
        self.differs("G1 X40.000", "G0 X40.000")
        self.differs("G3 X27.000 Y20.000 I-3.000 J0.000 F900.0\nG3 X33.000 Y20.000 I3.000 J0.000\n", "")
        self.differs("G3 X27.000 Y20.000 I-3.000 J0.000", "G2 X27.000 Y20.000 I-3.000 J0.000")
        self.differs("G2 X42.571", "G3 X42.571")
        self.differs("F900.0", "F950.0")
        self.differs("S18000", "S17000")
        self.differs("G0 X33.000 Y20.000", "G0 X33.000 Y20.000\nG0 Z-4.000")
        self.differs("M5\nM9\nM30", "G0 X0.000\nM5\nM9\nM30")
        self.differs("X50.123", "X50.123 Z-2.100")

    def test_a_move_too_short_to_be_written_does_not_take_the_line_of_the_next(self):
        """The end of a ramp there and back, as it came out for a gear: 0.0001 mm down, slowly, and then back at the feed of the cut, to a
        point 0.002 mm away. The first has no line; the file is right, and what is wrong in the second still counts."""
        o = op("s1-rough-1", FLAT, feed_mm_min=3461.0)
        for short in (f(65.4975, 74.896, -1.7438, 300.0), Move("cw", 65.4975, 74.8962, -1.7438, 300.0, 3.0, 0.0001)):
            with self.subTest(short.kind):
                moves = [r(65.5164, 74.3631, SAFE), f(65.5164, 74.3631, -1.7158, 300.0), f(65.4978, 74.8936, -1.7436, 3461.0),
                         f(65.4975, 74.896, -1.7437, 3461.0), short, f(65.4978, 74.8936, -1.7438, 3461.0),
                         f(65.514, 73.8971, -1.7438, 3461.0), r(65.514, 73.8971, SAFE)]
                path = {o.id: Toolpath(o.id, moves)}
                x = P.write([setup()], [o], path, [FLAT], machine())[0]
                self.assertEqual(blocks(x.text).count("G1 Y74.894"), 1)
                self.assertEqual([c.text.en for c in P.compare(x, "grbl", [o], path)], [])
                for old, new in (("G1 Y74.894", "G1 Y74.894 F300.0"), ("G1 Y74.894\n", ""), ("G1 Y74.894", "G1 Y74.899")):
                    wrong = dataclasses.replace(x, text=x.text.replace(old, new))
                    self.assertEqual(codes(P.compare(wrong, "grbl", [o], path)), {"gcode_differs"}, new)

    def test_two_ends_on_one_radius_are_a_whole_turn_for_the_controller(self):
        moves = [r(10, 210, SAFE), f(10, 210, -1), Move("ccw", 9.9996, 210.0, -1.0, 900.0, 0.0, -200.0), f(0, 0, -1), r(0, 0, SAFE)]
        o = op("s1-rough-1", FLAT)
        path = {o.id: Toolpath(o.id, moves)}
        x = P.write([setup()], [o], path, [FLAT], machine())[0]
        self.assertEqual(P.compare(x, "grbl", [o], path), [])
        x.text = x.text.replace("G1 X0.000", "G3 X10.000 Y210.001 I0.000 J-200.000\nG1 X0.000")
        self.assertEqual(codes(P.compare(x, "grbl", [o], path)), {"gcode_differs"})

    def test_a_file_is_only_as_good_as_its_tools(self):
        """The mill drilling, because nobody split the file: the coordinates are all right."""
        setups, ops, paths, tools = job()
        x = write()[0]
        x.text = P._program(setups[0], ops[:3], paths, {t.id: t for t in tools}, machine(), "split", SAFE, [], NONE)
        x.operations = [o.id for o in ops[:3]]
        self.assertEqual(codes(P.compare(x, "grbl", ops, paths)), {"gcode_differs"})

    def test_the_z_of_the_header_is_the_one_of_the_step(self):
        setups, ops, paths, tools = job()
        ops[0].touch = {"x": 40.0, "y": 30.0, "z_mm": -1.0, "flat_mm": 60.0}
        for old, new in (("(Z = -1.000)", "(Z = 1.000)"), ("(Z = -1.000)\n", "")):
            x = write(what=(setups, ops, paths, tools))[0]
            self.assertEqual(P.compare(x, "grbl", ops, paths), [])
            self.assertIn(old, x.text)
            x.text = x.text.replace(old, new)
            self.assertEqual(codes(P.compare(x, "grbl", ops, paths)), {"gcode_differs"}, new)
        x = write()[0]
        x.text = "(Z = 3.000)\n" + x.text
        self.assertEqual(codes(P.compare(x, *("grbl", *job()[1:3]))), {"gcode_differs"}, "a number where there was none")

    def test_a_dropped_step_is_noticed(self):
        setups, ops, paths, tools = job()
        x = write()[0]
        x.operations = x.operations + ["s1-drill-1"]
        self.assertEqual(codes(P.compare(x, "grbl", ops, paths)), {"gcode_differs"})


def _sub(old, new, count=0):
    return lambda t: re.sub(old, new, t, count=count, flags=re.M)


def _once(old, new):
    return lambda t: t.replace(old, new, 1)


class Mutants(unittest.TestCase):
    """What a fault of the writer would put on the machine. Each one, on the files as they come out: `lint` or `compare` has to see it."""
    ALL = {
        "another zero": _sub("^G54$", "G55"),
        "another zero half way": _sub(r"^(S\d+ M3)$", r"\1\nG55", 1),
        "no wait": _sub(r"^G4 P.*\n", ""),
        "a wait of nothing": _sub(r"^G4 P.*$", "G4 P0.0"),
        "it waits, and then starts": _sub(r"^(S\d+ M3)\n(G4 P.*)$", r"\2\n\1"),
        "a short wait after a new speed": _sub(r"(?<=^S20000 M3\n)G4 P4\.0$", "G4 P1.0"),
        "no coolant": _sub(r"^M8\n", ""),
        "coolant when it is over": _sub(r"^M8\n((?:.*\n)*?)(M5\nM9)", r"\1M8\n\2"),
        "no first M5": _sub(r"^M5\n", "", 1),
        "no G49": _sub(r"^G49$\n", ""),
        "no G40": _sub(r"^G40$\n", ""),
        "off the table": _once("S20000 M3\n", "S20000 M3\nG0 X-900.000 Y-900.000\n"),
        "off the table before starting": _once("S18000 M3\n", "G0 X-900.000 Y-900.000\nS18000 M3\n"),
        "up to 500 between steps": _once("S20000 M3\n", "S20000 M3\nG0 Z500.000\n"),
        "up to 500 at the end": _sub(r"^G0 Z5\.000\nM5\nM9\n(?=(G49\n)?M30)", "G0 Z500.000\nM5\nM9\n"),
        "another tool named": _sub(r"^\(Tool 1:", "(Tool 2:"),
        "another tool named in Spanish": _sub(r"^\(Herramienta 1:", "(Herramienta 2:"),
        "Z + 1": _sub(r"Z(-?\d+\.\d+)", lambda m: f"Z{float(m[1]) + 1:.3f}"),
        "I the other way": _sub(r" I(-?)(\d)", lambda m: f" I{'' if m[1] else '-'}{m[2]}"),
        "J the other way": _sub(r" J(-?)(\d)", lambda m: f" J{'' if m[1] else '-'}{m[2]}"),
        "G2 for G3": _sub(r"^G([23]) ", lambda m: f"G{5 - int(m[1])} "),
        "X for Y": lambda t: "\n".join(x if x.startswith("(") else x.translate(str.maketrans("XYIJ", "YXJI")) for x in t.split("\n")),
        "two decimals": _sub(r"([XYZIJ]-?\d+\.\d\d)[3-9]", r"\1"),
        "no feed": _sub(r" F[\d.]+$", ""),
        "ten times the feed": _sub(r"F(\d+)\.", r"F\g<1>0."),
        "another speed": _sub(r"^S\d+", "S10001"),
        "no retract at the end": _sub(r"^G0 Z5\.000\n(?=M5\nM9\n(G49\n)?M30)", ""),
        "low between steps": _sub(r"^G0 Z5\.000$", "G0 Z1.000"),
    }
    UP = r"^o\d+ if \[#5422 LT (.*)\]\nG0 Z.*\no\d+ endif\n"
    SPLIT = {"another T": _sub("^T1$", "T2"), "no T": _sub(r"^T\d+$\n", "")}
    LINUXCNC = {
        "the tool of before": _sub(r"^T2 M6\nG43 H2$", "T1 M6\nG43 H1"),
        "the second change, forgotten": _sub(r"^T2 M6\nG43 H2$\n", ""),
        **{f"no {w}": _sub(rf"^{re.escape(w)}.*\n", "") for w in ("G91.1", "G97", "G80", "G64")},
        "corners 5 mm round": _sub(r"^G64 .*$", "G64 P5.000"),
        "corners as round as it likes": _sub(r"^G64 .*$", "G64"),
        "the length left on": _sub(r"^G49\nM30", "M30"),
        "not up after a change": _sub(UP, ""),
        "down after a change": _sub(UP, r"G0 Z\1\n"),
        "up only to 1 after a change": _sub(UP, "o9 if [#5422 LT 1.000]\nG0 Z1.000\no9 endif\n"),
    }

    def test_every_one_is_caught(self):
        setups, ops, paths, tools = job()
        state = {k: self.LINUXCNC[k] for k in ("no G91.1", "no G97", "no G80", "no G64")}
        for controller, more, extra in (("grbl", {}, self.SPLIT), ("grblhal", {}, self.SPLIT), ("fluidnc", {}, self.SPLIT),
                                        ("linuxcnc", {}, state), ("linuxcnc", {"atc": True}, self.LINUXCNC)):
            m = machine(controller, **more)
            for name, change in {**self.ALL, **extra}.items():
                with self.subTest(name, controller=controller, **more):
                    changed = caught = 0
                    for x in write(controller, **more):
                        was, x.text = x.text, change(x.text)
                        if x.text != was:
                            changed += 1
                            caught += bool(P.lint(x.text, controller, m) or P.compare(x, controller, ops, paths))
                    self.assertGreater(changed, 0, "it changes nothing: this proves nothing")
                    self.assertEqual(caught, changed)


if __name__ == "__main__":
    unittest.main()
