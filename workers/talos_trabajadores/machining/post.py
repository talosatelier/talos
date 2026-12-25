"""G-code for each controller, and the two that watch over it: `lint`, which refuses any word the controller does not take or that we never
write, and `read` + `compare`, which read the file back and look for the moves it was made from. The reader shares nothing with the writer.

What each controller takes is in data/dialects.json, read in its code and run (docs/machining/gcode-dialects.md). What follows from there:

- Never G53, G28, G30, G92, G10 or M0. M6 only in LinuxCNC: the rest get one file per tool.
- Drilling cycles are always written out: grbl has none, and the simulators do not read them the same.
- Before the first M6 of LinuxCNC nothing moves: without the length of the tool in the spindle, a height means nothing.
- After each M6 it goes up to the safe height if it is lower, and never down: only the machine knows where a change of tool leaves Z. It is
  the one place with an O word and a parameter, #5422: where Z is, with the zero and the length of the tool in it."""

from __future__ import annotations

import functools
import json
import math
import re
import textwrap
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from ..comun.demostracion import PeticionMala
from .model import Check, Machine, Move, Notice, Setup, Text

# The number of the rules a plan is made by. The app does not give the files of a plan of any other number: it asks to make it again.
# One more each time that a change of this engine, or of its data, would block a plan that went through, or would cut another way what was
# dangerous or spoiled the part. Not for words, for what is seen or for speed: each time, everybody has to make all their plans again.
RULES = 3

DATA = Path(__file__).with_name("data")
SAME = 0.002                       # mm between what was asked for and what is read
TURN = 2 * math.pi
WET = {"flood", "mist", "air"}     # what M7 and M8 can switch
KIND_NAMES = {"flat": ("flat end mill", "fresa plana"), "o_flute": ("single flute end mill", "fresa de un labio"),
              "ball": ("ball end mill", "fresa de bola"), "drill": ("drill", "broca"), "spot": ("spot drill", "broca de puntear"),
              "tap": ("tap", "macho"), "chamfer": ("chamfer mill", "fresa de chaflán"), "face_mill": ("face mill", "plato de planear"),
              "reamer": ("reamer", "escariador")}
ORDERS = re.compile(r"(?i)^(msg|debug|print|log,|logopen|logappend|logclose|probeopen|probeclose|py,|abort|active_)")  # for LinuxCNC


@dataclass
class MadeFrom:
    """What a file has to say besides its moves: what `compare` holds it against."""
    setup: Setup
    tools: dict                    # {tool id: Tool}
    machine: Machine
    how: str                       # "split" | "m6"
    touch: dict | None             # where Z is set with its first tool; None: nowhere, or it stays


@dataclass
class GcodeFile:
    file: str                      # relative to the folder of the plan
    kind: str                      # "run" | "operation"
    setup: str
    tool: str | None               # None if it changes tools
    operations: list
    lines: int
    minutes: float
    text: str
    made_from: MadeFrom | None = None

    def entry(self) -> dict:
        """As it goes in plan.json."""
        return {k: getattr(self, k) for k in ("file", "kind", "setup", "tool", "operations", "lines", "minutes")}


class Unreadable(ValueError):
    """The reader does not know what a line does: it does not guess."""


@functools.lru_cache(maxsize=1)
def dialects() -> dict:
    return json.loads((DATA / "dialects.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def pitches() -> dict:
    return {t["id"]: t["pitch_mm"] for t in json.loads((DATA / "cutting_data.json").read_text(encoding="utf-8"))["threads"]}


def _bad(en: str, es: str) -> PeticionMala:
    e = PeticionMala("bad_request", en)
    e.text = Text(en, es)
    return e


def tool_name(tool) -> Text:
    """«Flat end mill 6 mm, 3 flutes»."""
    en, es = KIND_NAMES[tool.kind]
    if tool.kind == "tap":
        return Text(f"{en} {tool.thread or f'{tool.d_mm:g} mm'}", f"{es} {tool.thread or f'{tool.d_mm:g} mm'}")
    many = tool.kind in ("flat", "ball", "face_mill")
    return Text(f"{en} {tool.d_mm:g} mm" + (f", {tool.flutes} flute{'s' * (tool.flutes != 1)}" if many else ""),
                f"{es} {tool.d_mm:g} mm".replace(".", ",") + (f", {tool.flutes} labio{'s' * (tool.flutes != 1)}" if many else ""))


def mode(machine, wanted: str = "auto") -> str:
    """"split" or "m6". Only LinuxCNC stops at an M6 whatever its settings say."""
    if wanted == "m6" and machine.controller != "linuxcnc":
        raise _bad("Only LinuxCNC changes tools inside a file: with this controller, one file per tool.",
                   "Solo LinuxCNC cambia de herramienta dentro de un fichero: con este control, un fichero por herramienta.")
    if wanted == "auto":
        return "m6" if machine.controller == "linuxcnc" and machine.atc else "split"
    return wanted


# ---------------------------------------------------------------------------------------------------- the writer
def _n(v: float, digits: int = 3) -> str:
    s = f"{v:.{digits}f}"
    return s[1:] if s.startswith("-") and not s.strip("-0.") else s


def _plain(text: str, lang: str = "en") -> str:
    """What fits in a comment: ASCII without what a controller or a sender acts on, not even inside a comment."""
    for a, b in (("Ø", "D"), ("ø", "D"), ("·", "x"), ("×", "x"), ("°", " deg"),
                 ("µ", "u"), ("–", "-"), ("—", "-"),
                 ("−", "-"), ("…", "..."), ("→", "to"), ("±", "+/-"), (" (", " - "), ("[", ""), ("]", ""), ("(", " "),
                 (")", ""), (";", ","), ("#", ""), (" %", "%"),
                 ("%", " percent" if lang == "en" else " por ciento"), ("!", ""), ("?", ""), ("~", "")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = "".join(c if c.isprintable() else " " for c in text)
    text = re.sub(r"(?i)(?<![a-z])m(?=0*6)", "metric " if lang == "en" else "metrica ", text)
    text = re.sub(r"(?i)m(?=0*6)", lambda m: m[0] + " ", text)
    return re.sub(r" +", " ", text).strip()


def _turn(x0, y0, x1, y1, cx, cy, ccw: bool) -> float:
    """How far an arc turns, as the controllers read it: with its ends on the same point, a whole turn."""
    a = math.atan2(y1 - cy, x1 - cx) - math.atan2(y0 - cy, x0 - cx)
    a = (a if ccw else -a) % TURN
    return a if a > 5e-7 else TURN


class _Writer:
    def __init__(self, machine, tap_pitch: float | None = None):
        self.machine, self.width = machine, dialects()["emit"]["max_line_length"]
        self.lines = []
        self.lost()
        self.s = self.f = None
        self.wet = []

    def lost(self):
        """Nobody knows where the tool is: after beginning, and after changing it."""
        self.x = self.y = self.z = None

    def put(self, *lines):
        self.lines += lines

    def say(self, text: str, lang: str = "en"):
        """What goes on in the next line begins with «- »: LinuxCNC acts on a comment that begins with one of its words."""
        text = _plain(text, lang)
        self.lines += [f"({x})" for x in textwrap.wrap(text, self.width - 2, subsequent_indent="- ",
                                                       initial_indent="- " if ORDERS.match(text.replace(" ", "")) else "")]

    def both(self, text: Text, en: str = "", es: str = ""):
        self.say(en + text.en, "en")
        if en + text.en != es + text.es:
            self.say(es + text.es, "es")

    # ------------------------------------------------------------------------------------------------ moves
    def _words(self, x, y, z) -> str:
        out = ""
        for letter, new, old in (("X", x, self.x), ("Y", y, self.y), ("Z", z, self.z)):
            if new is not None and _n(new) != old:
                out += f" {letter}{_n(new)}"
                setattr(self, letter.lower(), _n(new))
        return out

    def _feed(self, f: float) -> str:
        f = _n(math.floor(f * 10 + 1e-6) / 10, 1)
        if f == self.f:
            return ""
        self.f = f
        return f" F{f}"

    def rapid(self, x=None, y=None, z=None):
        w = self._words(x, y, z)
        if w:
            self.put("G0" + w)

    def feed(self, x, y, z, f):
        w = self._words(x, y, z)
        if w:
            self.put("G1" + w + self._feed(f))

    def arc(self, at: Move, m: Move):
        """`at`: where it starts, as it was asked for. What rounding would turn into another arc goes as a line, and a whole turn in two
        halves: with both ends on one point, grbl may turn nothing."""
        cx, cy, ccw = at.x + m.i, at.y + m.j, m.kind == "ccw"
        if (_n(m.x), _n(m.y)) == (self.x, self.y) and _turn(at.x, at.y, m.x, m.y, cx, cy, ccw) > math.pi:
            half = Move(m.kind, cx + m.i, cy + m.j, (at.z + m.z) / 2, m.f, m.i, m.j)
            self.arc(at, half)
            return self.arc(half, Move(m.kind, m.x, m.y, m.z, m.f, cx - half.x, cy - half.y))
        x0, y0, x1, y1 = float(self.x), float(self.y), float(_n(m.x)), float(_n(m.y))
        i, j = float(_n(cx - x0)), float(_n(cy - y0))
        r = math.hypot(m.i, m.j)
        asked = _turn(at.x, at.y, m.x, m.y, cx, cy, ccw)
        read = _turn(x0, y0, x1, y1, x0 + i, y0 + j, ccw) if (i or j) else -1.0
        off = abs(math.hypot(x1 - x0 - i, y1 - y0 - j) - math.hypot(i, j))
        if abs(read - asked) * r > 4 * SAME or off > dialects()["emit"]["arc_max_dr_mm"]:
            if r * (1 - math.cos(min(asked, math.pi) / 2)) > SAME / 2:
                raise ValueError(f"an arc that cannot be written with three decimals: {at} {m}")
            return self.feed(m.x, m.y, m.z, m.f)
        z = "" if _n(m.z) == self.z else f" Z{_n(m.z)}"
        self.x, self.y, self.z = _n(m.x), _n(m.y), _n(m.z)
        self.put(f"G{3 if ccw else 2} X{self.x} Y{self.y}{z} I{_n(i)} J{_n(j)}{self._feed(m.f)}")

    # ------------------------------------------------------------------------------------------------ around the cut
    def spindle(self, rpm: float):
        if _n(rpm, 0) != self.s:
            self.s = _n(rpm, 0)
            self.put(f"S{self.s} M3")
            if self.machine.spinup_s > 0:
                self.put(f"G4 P{_n(self.machine.spinup_s, 1)}")

    def coolant(self, codes: list):
        if codes == self.wet:
            return
        self.wet = list(codes)
        for c in codes:
            if _takes(c, self.machine.controller, self.machine):
                self.put(c)
            else:
                self.both(Text("Turn the coolant on by hand: this controller has no word for it.",
                               "Abre tu el refrigerante a mano: este control no tiene palabra para el."))

    def up(self, n: int, safe: float):
        """Up to `safe` if it is lower, and nowhere if it is not. `n`: another one for each time in the file."""
        self.put(f"o{n} if [#5422 LT {_n(safe)}]", f"G0 Z{_n(safe)}", f"o{n} endif")

    def stop(self, safe: float):
        self.rapid(z=safe)
        self.put("M5", "M9")
        self.s, self.wet = None, []

    def cut(self, op, path, safe: float, tool):
        self.both(op.title, f"Step {op.n}: ", f"Paso {op.n}: ")
        if self.wet and self.wet != op.coolant_codes:
            self.put("M9")
            self.wet = []
        self.spindle(op.rpm)
        self.coolant(op.coolant_codes)
        first, *rest = path.moves
        if first.kind != "rapid":
            raise ValueError(f"{op.id}: its first move is not a rapid")
        self.rapid(first.x, first.y)
        self.rapid(z=first.z)
        at, k = first, 0
        while k < len(rest):
            m = rest[k]
            k += 1
            if op.kind == "tap" and m.kind == "feed":
                back = rest[k] if k < len(rest) else None
                if back is None or back.kind != "feed" or (m.x, m.y, back.x, back.y, back.z) != (at.x, at.y, at.x, at.y, at.z):
                    raise ValueError(f"{op.id}: a tap has to go straight in and out")
                self.put(f"G33.1 Z{_n(m.z)} K{_n(pitches()[tool.thread])}")
                m, k = back, k + 1
            elif m.kind == "rapid":
                self.rapid(m.x, m.y, m.z)
            elif m.kind == "feed":
                self.feed(m.x, m.y, m.z, m.f)
            else:
                self.arc(at, m)
            at = m
        self.rapid(z=safe)


def _touch(w: _Writer, setup, touch: dict | None, stays: bool, steps: list):
    """The Z to write with the tool that has just been put in: the number that does most harm if it is wrong, so it goes on its own line.
    `steps`: how to do it where there is nowhere to touch."""
    if touch is None and stays:
        w.both(Text("Z stays as it is: the tool is the one of the file before.",
                    "Z se queda como esta: la herramienta es la del fichero anterior."))
        return
    if touch is None:
        for t in steps:
            w.both(t)
        high = setup.stock_mm[2]
        if not steps:
            w.both(Text(f"Z with this tool, {setup.wcs}: nothing flat is left on top to touch. Put a gauge block beside the part, on what "
                        f"the part rests on: its top is its height - {_n(high)}. With one of 50 mm, write {_n(50 - high)}.",
                        f"Z con esta herramienta, {setup.wcs}: arriba ya no queda donde tocar. Pon un taco de altura conocida junto a la "
                        f"pieza, sobre lo mismo en que ella apoya: su cara es su altura - {_n(high)}. Con uno de 50 mm, "
                        f"escribe {_n(50 - high)}."))
        w.both(Text("Before starting, raise the tool well over it.", "Antes de lanzar, sube la herramienta bien por encima."))
        w.both(Text("Then take away what it touched.", "Luego quita lo que ha tocado."))
        return
    at, z, high = f"X{_n(touch['x'])} Y{_n(touch['y'])}", touch["z_mm"], touch.get("measure_mm")
    w.both(Text(f"Z with this tool, {setup.wcs}: touch at {at} and write there:",
                f"Z con esta herramienta, {setup.wcs}: toca en {at} y escribe ahi:"))
    if high is None:
        w.say(f"Z = {_n(z)}")
        return
    w.both(Text(f"Z = {_n(z)} + what the block measures - {_n(high)}", f"Z = {_n(z)} + lo que mide el bloque - {_n(high)}"))
    w.both(Text(f"For example: if it measures {_n(high + 0.4)}, write {_n(z + 0.4)}.",
                f"Por ejemplo: si mide {_n(high + 0.4)}, escribe {_n(z + 0.4)}."))


def _state(controller: str, wcs: str) -> list:
    if controller == "linuxcnc":
        return ["G21", "G90", "G91.1", "G17", "G94", "G97", "G40", "G49", "G80", wcs, "G64 P0.010"]
    return ["G21", "G90", "G17", "G94", "G40", "G49", wcs]


def _program(setup, ops: list, toolpaths: dict, tools: dict, machine, how: str, safe: float, about: list, xy: Text, steps: list = (),
             touch: dict | None = None, stays: bool = False, high: list = ()) -> str:
    """`ops`: consecutive ones; with "split", all of the same tool. `about`, `steps`, `xy`: what is said above, to put the tool in, and of
    the zero of X and Y. `touch`, `stays`, `high`: of the zero of Z, as in `_touch`."""
    w = _Writer(machine)
    for t in about:
        w.both(t)
    mine = list(dict.fromkeys(o.tool for o in ops))
    for t in mine:
        w.both(tool_name(tools[t]), f"Tool {tools[t].number}: ", f"Herramienta {tools[t].number}: ")
    if how == "m6":
        w.both(Text("These tools have to be in the tool table with their length.",
                    "Estas herramientas tienen que estar en la tabla, con su longitud."))
        w.both(Text("The machine has to raise Z by itself at each change: in LinuxCNC, with TOOL_CHANGE_QUILL_UP = 1 or "
                    "TOOL_CHANGE_POSITION in its INI file. If it does not, make the plan with one file per tool.",
                    "La maquina tiene que subir la Z sola en cada cambio: en LinuxCNC, con TOOL_CHANGE_QUILL_UP = 1 o "
                    "TOOL_CHANGE_POSITION en su fichero INI. Si no, haz el plan con un fichero por herramienta."))
    else:
        for n, step in enumerate(steps, 1):
            w.both(step, f"{n}. ", f"{n}. ")
    w.both(xy)
    if how == "split":
        _touch(w, setup, touch, stays, high)
    w.both(Text("Starting values: adjust them on your machine.", "Valores de partida: ajustalos en tu maquina."))
    w.put(*_state(machine.controller, setup.wcs))
    if how == "m6":
        w.put("M5", "M9")
    else:
        if machine.controller != "linuxcnc":                        # there, a T that is not in its table is an error
            w.put(f"T{tools[mine[0]].number}")
        w.put("M5")
        w.rapid(z=safe)
    held, changes = None, 0
    for o in ops:
        t = tools[o.tool]
        if how == "m6" and o.tool != held:
            if held is not None:
                w.stop(safe)
            w.put(f"T{t.number} M6", f"G43 H{t.number}")
            w.lost()
            changes += 1
            w.up(changes, safe)
            held = o.tool
        w.cut(o, toolpaths[o.id], safe, t)
    w.stop(safe)
    if how == "m6":
        w.put("G49")                                                # M30 leaves the length of the tool on
    w.put("M30")
    return "\n".join(w.lines) + "\n"


def write(setups: list, operations: list, toolpaths: dict, tools: list, machine, tool_change: str = "auto", name: str = "",
          alone: dict | None = None) -> list:
    """[GcodeFile]: first what is run, in order; then each step on its own. `toolpaths`: {operation id: Toolpath}. A step done by hand
    ends the file before it, and one with nothing to cut has none. `alone`: {operation id: where to touch off if it is run on its own}."""
    how, by_id = mode(machine, tool_change), {t.id: t for t in tools}
    for o in operations:
        if o.kind == "tap" and not o.manual and not (machine.controller == "linuxcnc" and machine.rigid_tapping):
            raise _bad("Tapping with the machine needs LinuxCNC and a spindle with an encoder: here, by hand.",
                       "Roscar con la máquina pide LinuxCNC y un husillo con codificador: aquí, a mano.")
        if o.kind == "tap" and not o.manual and by_id[o.tool].thread not in pitches():
            raise _bad(f"The pitch of the tap {by_id[o.tool].id} is not known.", f"No se sabe el paso del macho {by_id[o.tool].id}.")
    order = {s.id: s for s in sorted(setups, key=lambda s: s.n)}
    runs, broken = [], True
    for s in order.values():
        broken = True
        for o in sorted((o for o in operations if o.setup == s.id), key=lambda o: o.n):
            if o.manual:
                broken = True
            elif toolpaths[o.id].moves:
                if broken or (how == "split" and runs[-1][-1].tool != o.tool):
                    runs.append([])
                runs[-1].append(o)
                broken = False
    end = ".ngc" if machine.controller == "linuxcnc" else ".nc"
    out, axes = [], Text("X, Y and Z", "X, Y y Z") if how == "m6" else Text("X and Y", "X e Y")

    def add(file: str, kind: str, ops: list, about: list, xy: Text, steps: list, touch: dict | None, stays: bool = False,
            high: list = ()):
        s = order[ops[0].setup]
        safe = _highest(s, operations, toolpaths)
        used = list(dict.fromkeys(o.tool for o in ops))
        text = _program(s, ops, toolpaths, by_id, machine, how, safe, [Text(f"TALOS: {name}", f"TALOS: {name}"), *about], xy,
                        steps, touch, stays, high)
        speeds = len(re.findall(r"^G4 ", text, re.M))
        minutes = sum(o.time.get("cut", 0.0) + o.time.get("rapid", 0.0) for o in ops) + speeds * machine.spinup_s / 60
        out.append(GcodeFile(file, kind, s.id, used[0] if len(used) == 1 else None, [o.id for o in ops], text.count("\n"), minutes, text,
                             MadeFrom(s, by_id, machine, how, touch if how == "split" else None)))

    for k, ops in enumerate(runs, 1):
        s = order[ops[0].setup]
        begins = k == 1 or runs[k - 2][0].setup != s.id
        first = Text(f"Zero of {axes.en} of this setup, {s.wcs}, as the process sheet says.",
                     f"Cero de {axes.es} de este montaje, {s.wcs}, como dice la hoja de proceso.")
        add(f"gcode/{k:02d}_{s.id}{f'_{ops[0].tool}' if how == 'split' else ''}{end}", "run", ops,
            [Text(f"Setup {s.n} of {len(order)}, file {k} of {len(runs)}", f"Montaje {s.n} de {len(order)}, fichero {k} de {len(runs)}")],
            first if begins or how == "m6" else Text("X and Y stay as they are.", "X e Y se quedan como estan."),
            ops[0].change_steps, ops[0].touch, not begins and runs[k - 2][-1].tool == ops[0].tool,
            [t for t in s.zero if t.en.startswith("Z:")] if begins else [])
    for o in (o for ops in runs for o in ops):
        wcs, about = order[o.setup].wcs, [Text(f"Only step {o.n}, on its own", f"Solo el paso {o.n}, suelto")]
        if o.n == 2:
            about.append(Text("Step 1 of the plan has to be done before.", "Antes tiene que estar hecho el paso 1 del plan."))
        elif o.n > 2:
            about.append(Text(f"Steps 1 to {o.n - 1} of the plan have to be done before.",
                              f"Antes tienen que estar hechos los pasos 1 a {o.n - 1} del plan."))
        add(f"gcode/by_operation/{o.id}{end}", "operation", [o], about,
            Text(f"Zero of {axes.en} of its setup, {wcs}, as the process sheet says.",
                 f"Cero de {axes.es} de su montaje, {wcs}, como dice la hoja de proceso."),
            [Text("With the spindle stopped, put this tool in.", "Con el husillo parado, pon esta herramienta.")],
            o.touch if alone is None else alone.get(o.id))
    return out


def _highest(setup, operations: list, toolpaths: dict) -> float:
    """Over everything that is asked for in this setup, and over what holds the part."""
    return max([0.0, *(box[5] + 1.0 for box in setup.keepout),
                *(m.z for o in operations if o.setup == setup.id and o.id in toolpaths for m in toolpaths[o.id].moves)])


# ---------------------------------------------------------------------------------------------------- the linter
GROUPS = [{"G0", "G1", "G2", "G3", "G33.1"}, {"G17", "G18", "G19"}, {"G90", "G91"}, {"G90.1", "G91.1"}, {"G93", "G94", "G95"},
          {"G20", "G21"}, {"G40", "G41", "G42"}, {"G43", "G43.1", "G49"}, {f"G{n}" for n in range(54, 60)}, {"G61", "G61.1", "G64"},
          {"G96", "G97"}, {"G4"}, {"G80"}]
OURS = {"G0", "G1", "G2", "G3", "G4", "G17", "G21", "G40", "G49", "G90", "G94", "M3", "M5", "M7", "M8", "M9", "M30",
        *(f"G{n}" for n in range(54, 60))}
OURS_LINUXCNC = {"G33.1", "G43", "G64", "G80", "G91.1", "G97", "M6"}
NEEDS = {"I": {"G2", "G3"}, "J": {"G2", "G3"}, "P": {"G4", "G64"}, "K": {"G33.1"}, "H": {"G43"},
         **dict.fromkeys("XYZ", {"G0", "G1", "G2", "G3", "G33.1"}), "F": {"G1", "G2", "G3"}}
WORD = re.compile(r"([A-Z])(-?\d+(?:\.\d+)?)")
UP = re.compile(r"o([1-9]\d{0,3}) if \[#5422 LT (\d{1,4}\.\d{3})\]")          # the only line with an O word, and only after a change of tool
ZEROS = {f"G{n}" for n in range(54, 60)}
STATE = (("G21", {"G21"}), ("G90", {"G90"}), ("G17", {"G17"}), ("G94", {"G94"}), ("G54", ZEROS), ("G40", {"G40"}), ("G49", {"G49", "G43"}),
         ("M5", {"M5"}))
STATE_LINUXCNC = tuple((g, {g}) for g in ("G91.1", "G97", "G80", "G64"))


def _takes(word: str, dialect: str, machine=None) -> bool:
    """Whether the controller accepts it: as it comes or, where it depends on the machine, because the person says it has it."""
    d = dialects()["dialects"][dialect]
    if word in d["allowed_g"] or word in d["allowed_m"]:
        return True
    if machine is None or word not in d["conditional"]:
        return False
    if word in ("M7", "M8"):
        return dialect != "grbl" and bool(WET & set(machine.coolant))
    return word == "G33.1" and dialect == "linuxcnc" and machine.rigid_tapping


class _Lint:
    def __init__(self, dialect: str, machine):
        self.dialect, self.machine, self.emit = dialect, machine, dialects()["emit"]
        self.said = {}
        self.known = set()                                          # words already found, for the state
        self.at = {"X": None, "Y": None, "Z": None}
        self.s = self.f = 0.0
        self.on = self.ended = self.length = False
        self.moves = 0                                              # since it began, or since the last change of tool
        self.cut_since = {"M5": True, "M9": True}                   # has it cut, or been switched on, since that word?
        self.low = False                                            # the last thing it did was to cut
        self.tool = None
        self.up = False                                             # since the last change of tool, has it gone up if it was low?
        self.ups, self.due = set(), []                              # the numbers of those; and the lines that have to come now

    def no(self, code: str, line: int, en: str, es: str):
        first = self.said.setdefault(code, [line, en, es, 0])
        first[3] += 1

    def notices(self) -> list:
        return [Notice(code, "error", Text(f"Line {line}: {en}" + f" ({n} times)" * (n > 1),
                                           f"Línea {line}: {es}" + f" ({n} veces)" * (n > 1)))
                for code, (line, en, es, n) in self.said.items()]

    def comment(self, k: int, line: str):
        whole, inside = line.startswith("(") and line.endswith(")"), line[1:-1]
        if not whole or re.search(r"[!~?%\[\]();#]", inside) or re.search(self.emit["comment_forbidden_regex"], inside) or \
                ORDERS.match(inside.replace(" ", "")):
            self.no("bad_comment", k, f"a comment that a controller or a sender may act on: {line[:40]}",
                    f"un comentario que un control o un emisor puede tomar por una orden: {line[:40]}")

    def line(self, k: int, line: str):
        if not all(" " <= c <= "~" for c in line):
            self.no("bad_character", k, "a character that is not plain ASCII.", "un carácter que no es ASCII corriente.")
            return
        if len(line) > min(self.emit["max_line_length"], dialects()["dialects"][self.dialect]["max_line_length"]):
            self.no("line_too_long", k, f"{len(line)} characters.", f"{len(line)} caracteres.")
        if "(" in line or ")" in line or ";" in line:
            self.comment(k, line)
            return
        if self.due:
            if line == self.due[0]:
                self.due.pop(0)
                self.up = not self.due
                return
            self.due = []                                           # and `up` stays as it was: the first move says so
        up = UP.fullmatch(line)
        fresh = "M6" in self.known and self.length and not (self.up or self.moves)
        if up and self.dialect == "linuxcnc" and fresh and up[1] not in self.ups:
            self.ups.add(up[1])
            self.due = [f"G0 Z{up[2]}", f"o{up[1]} endif"]
            return
        words = []
        for w in line.split(" "):
            m = WORD.fullmatch(w)
            if m is None or not self.number(m[1], m[2]):
                self.no("bad_number", k, f"«{w[:20]}» is not a word as we write them.",
                        f"«{w[:20]}» no es una palabra como las que escribimos.")
                return
            words.append((m[1], m[2]))
        self.block(k, words)

    def number(self, letter: str, n: str) -> bool:
        whole, _, part = n.lstrip("-").partition(".")
        if letter in "GMTSHN":
            return "-" not in n and len(part) <= 1 and (letter == "G" or not part) and len(whole) <= 6
        digits = dialects()["dialects"][self.dialect]["max_digits"] or 9
        return len(part) <= self.emit["max_decimals_mm"] and len(whole + part) <= digits and not (n.startswith("-") and float(n) == 0)

    def block(self, k: int, words: list):
        if self.ended:
            self.no("after_end", k, "there is something after M30.", "hay algo después del M30.")
        codes = [a + b for a, b in words if a in "GM"]
        values = {a: float(b) for a, b in words if a not in "GM"}
        letters = [a for a, _ in words if a not in "GM"]
        ours = OURS | (OURS_LINUXCNC if self.dialect == "linuxcnc" else set())
        for c in codes:
            if not _takes(c, self.dialect, self.machine):
                self.no("word_not_accepted", k, f"this controller does not take {c}.", f"este control no acepta {c}.")
            elif c not in ours:
                self.no("word_not_ours", k, f"{c} is never written by TALOS.", f"TALOS no escribe nunca {c}.")
        for a in letters:
            if a not in dialects()["dialects"][self.dialect]["allowed_letters"]:
                self.no("word_not_accepted", k, f"this controller does not take {a}.", f"este control no acepta {a}.")
            elif a == "N":
                self.no("word_not_ours", k, "TALOS does not number its lines.", "TALOS no numera las líneas.")
            elif a == "R" and {"G2", "G3"} & set(codes):
                self.no("arc_form", k, "an arc by its radius.", "un arco por su radio.")
            elif a in NEEDS and not NEEDS[a] & set(codes) or a in "ABCDELQRUVW":
                self.no("unused_word", k, f"nothing in the line uses {a}.", f"nada en la línea usa {a}.")
        if len(set(letters)) < len(letters):
            self.no("repeated_letter", k, "the same letter twice.", "la misma letra dos veces.")
        if any(len(g & set(codes)) > 1 or sum(c in g for c in codes) > 1 for g in GROUPS):
            self.no("same_group", k, "two words that contradict each other.", "dos palabras que se contradicen.")
        if sum(c[0] == "M" for c in codes) > 1:
            self.no("one_m_per_line", k, "two M words.", "dos palabras M.")
        if {"M7", "M8", "M9"} & set(codes) and len(words) > 1:
            self.no("coolant_alone", k, "the coolant word goes alone in its line.", "la palabra del refrigerante va sola en su línea.")
        if "G4" in codes and len(codes) > 1 or "G4" in codes and "P" not in values:
            self.no("unused_word", k, "a wait goes alone and with its time.", "una espera va sola y con su tiempo.")
        if ZEROS & set(codes) and ZEROS & self.known:
            self.no("second_wcs", k, "a second work zero: a file has only one.", "un segundo cero de pieza: un fichero tiene solo uno.")
        if "G64" in codes and not 0 < values.get("P", 0) <= 0.01:
            self.no("path_tolerance", k, "G64 without a P of 0.01 mm or less rounds the corners.",
                    "un G64 sin una P de 0,01 mm o menos redondea las esquinas.")
        self.known |= set(codes)
        self.act(k, codes, values)

    def act(self, k: int, codes: list, v: dict):
        m = self.machine
        if "S" in v:
            self.s = v["S"]
            if m is not None and not m.rpm_min - 0.5 <= self.s <= m.rpm_max + 0.5:
                self.no("speed_out_of_range", k, f"S{self.s:g} is not a speed of this spindle.",
                        f"S{self.s:g} no es una velocidad de este husillo.")
        if "F" in v:
            self.f = v["F"]
            if m is not None and self.f > m.feed_max_mm_min + 1e-6:
                self.no("feed_out_of_range", k, f"F{self.f:g} is over what this machine does.",
                        f"F{self.f:g} pasa de lo que da esta máquina.")
        if "T" in v:
            self.tool = v["T"]
        if "M3" in codes:
            self.on, self.cut_since["M5"] = True, True
        if {"M7", "M8"} & set(codes):
            self.cut_since["M9"] = True
        for c in ("M5", "M9"):
            if c in codes:
                self.cut_since[c] = False
                self.on = self.on and c != "M5"
        breaks = bool({"M6", "M30"} & set(codes))
        if breaks and any(self.cut_since.values()):
            self.no("not_stopped", k, "the spindle and the coolant have to be stopped before.",
                    "antes hay que parar el husillo y el refrigerante.")
        if breaks and self.low:
            self.no("no_retract", k, "the tool is still down.", "la herramienta sigue abajo.")
        if "M6" in codes:
            self.length, self.at = False, dict.fromkeys("XYZ")
            self.moves, self.low, self.up = 0, False, False
        if "G43" in codes:
            self.length = v.get("H") == self.tool
        elif "G49" in codes:
            self.length = False
        if "M30" in codes:
            self.ended = True
            if self.length:
                self.no("length_left_on", k, "the length of the tool stays on (G49).",
                        "se queda puesta la longitud de la herramienta (G49).")
        motion = {"G0", "G1", "G2", "G3", "G33.1"} & set(codes)
        if len(motion) == 1:
            self.move(k, motion.pop(), v)

    def move(self, k: int, g: str, v: dict):
        axes = {a: v[a] for a in "XYZ" if a in v}
        if not axes:
            self.no("unused_word", k, f"{g} goes nowhere.", f"{g} no va a ninguna parte.")
            return
        for name, any_of in STATE + (STATE_LINUXCNC if self.dialect == "linuxcnc" else ()):
            if not any_of & self.known:
                self.no("state_not_set", k, f"it moves before {name}.", f"se mueve antes de {name}.")
        changed = "M6" in self.known
        begin = ({"X", "Y"}, {"Z"}) if changed else ({"Z"},)
        if self.moves < len(begin) and (g != "G0" or set(axes) != begin[self.moves] or changed and not self.up):
            if changed:
                self.no("first_move", k, "after a change of tool, first up if it is low, then X and Y, and then Z, in rapid.",
                        "tras cambiar de herramienta, primero subir si está baja, luego X e Y, y luego Z, en rápido.")
            else:
                self.no("first_move", k, "the first move has to be to go up, only in Z.",
                        "el primer movimiento tiene que ser subir, solo en Z.")
        if "M6" in self.known and not self.length:
            self.no("no_length", k, "it moves without the length of its tool (G43).", "se mueve sin la longitud de su herramienta (G43).")
        self.moves += 1
        if g != "G0":
            if not self.on or self.s <= 0:
                self.no("spindle_stopped", k, "it cuts with the spindle stopped.", "corta con el husillo parado.")
            if g != "G33.1" and self.f <= 0:
                self.no("no_feed", k, "it cuts without a feed.", "corta sin avance.")
            down = set(axes) == {"Z"} and self.at["Z"] is not None and axes["Z"] < self.at["Z"]
            if g == "G1" and down and self.machine is not None and self.f > self.machine.plunge_max_mm_min + 1e-6:
                self.no("feed_out_of_range", k, f"it goes down at F{self.f:g}, faster than this machine should.",
                        f"baja a F{self.f:g}, más deprisa de lo que debe esta máquina.")
            self.cut_since.update(M5=True)
        self.low = g not in ("G0", "G33.1")
        if g in ("G2", "G3"):
            self.arc(k, axes, v)
        if g != "G33.1":
            self.at.update(axes)

    def arc(self, k: int, axes: dict, v: dict):
        if not {"X", "Y"} <= set(axes) or "I" not in v or "J" not in v or None in (self.at["X"], self.at["Y"]):
            self.no("arc_form", k, "an arc needs X, Y, I and J.", "un arco necesita X, Y, I y J.")
            return
        if (axes["X"], axes["Y"]) == (self.at["X"], self.at["Y"]):
            self.no("arc_whole_turn", k, "an arc that ends where it begins: grbl may turn nothing.",
                    "un arco que acaba donde empieza: grbl puede no girar nada.")
        r0 = math.hypot(v["I"], v["J"])
        r1 = math.hypot(axes["X"] - self.at["X"] - v["I"], axes["Y"] - self.at["Y"] - v["J"])
        if abs(r1 - r0) > self.emit["arc_max_dr_mm"] + 1e-9 or r0 == 0:
            self.no("arc_radius", k, f"the ends of the arc are {abs(r1 - r0):.4f} mm apart in radius.",
                    f"los extremos del arco difieren {abs(r1 - r0):.4f} mm en el radio.")


def lint(text: str, dialect: str, machine=None) -> list:
    """[Notice], all errors: the file does not go out with any. The same fault is said once, with its first line. Without `machine`, what
    depends on it (its limits, a coolant it may not have) is taken as not there."""
    x = _Lint(dialect, machine)
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    for k, line in enumerate(lines, 1):
        x.line(k, line)
    if not x.ended:
        x.no("no_end", len(lines), "the program has no end (M30).", "el programa no tiene final (M30).")
    return x.notices()


# ---------------------------------------------------------------------------------------------------- the reader
@dataclass
class Read(Move):
    """A move read from a file, with the state the machine is in. X or Y are nan while nobody has said them."""
    line: int = 0
    rpm: float = 0.0               # 0: stopped
    tool: int | None = None
    wcs: str | None = None
    waited: float = 0.0            # seconds, since the spindle was last told to turn or how fast
    coolant: frozenset = frozenset()
    up: bool = False               # only if it was lower: from here on, Z is this or higher


STILL = {"G17", "G21", "G40", "G49", "G64", "G80", "G90", "G91.1", "G94", "G97"}


def read(text: str, dialect: str) -> list:
    """The moves a file orders, one by one: [Read]. Fails with anything whose effect it does not know."""
    out, line = [], 0
    x = y = z = math.nan
    speed = f = waited = 0.0
    turning, tool, called, wcs, wet, ended = False, None, None, None, frozenset(), False
    due = []                                                        # what is left to read of an «up if it is low»

    def go(kind, nx, ny, nz, i=0.0, j=0.0, feed=None):
        pace = 0.0 if kind == "rapid" else f if feed is None else feed
        out.append(Read(kind, nx, ny, nz, pace, i, j, line, speed if turning else 0.0, tool, wcs, waited, wet))

    for line, raw in enumerate(text.splitlines(), 1):
        code = re.sub(r"\([^()]*\)", "", raw).replace(" ", "")
        if not code:
            continue
        low = re.fullmatch(r"o(\d+)if\[#5422LT(\d+\.\d+)\]", code) if dialect == "linuxcnc" and not due else None
        if low:
            due = [f"G0Z{low[2]}", f"o{low[1]}endif"]
            continue
        if due:
            if code != due.pop(0):
                raise Unreadable(f"line {line}: {raw[:40]}")
            if due:
                go("rapid", x, y, float(code[3:]))
                out[-1].up, z = True, math.nan
            continue
        found = re.findall(r"([A-Za-z])([-+]?(?:\d+\.?\d*|\.\d+))", code)
        if ended or "".join(a + b for a, b in found) != code:
            raise Unreadable(f"line {line}: {raw[:40]}")
        words = [(a.upper(), float(b)) for a, b in found]
        orders = [f"{a}{b:g}" for a, b in words if a in "GM"]
        v = {a: b for a, b in words if a not in "GM"}
        if len(v) + len(orders) != len(words) or set(v) - set("XYZIJKFSTPH"):
            raise Unreadable(f"line {line}: {raw[:40]}")
        speed, f, called = v.get("S", speed), v.get("F", f), int(v["T"]) if "T" in v else called
        if "S" in v or "M3" in orders:
            waited = 0.0
        if dialect != "linuxcnc" or "M6" in orders:                 # there, a T only gets the tool ready
            tool = called
        moves = 0
        for o in orders:
            if o == "M3":
                turning = True
            elif o == "M5":
                turning = False
            elif o == "M30":
                ended, turning = True, False
            elif o in ("M7", "M8"):
                wet |= {o}
            elif o == "M9":
                wet = frozenset()
            elif re.fullmatch("G5[4-9]", o):
                wcs = o
            elif o == "G4" and "P" in v:
                waited += v["P"]
            elif o == "M6" and dialect == "linuxcnc":
                x = y = z = math.nan
                turning = False
            elif o in ("G0", "G1", "G2", "G3", "G33.1"):
                moves += 1
                nx, ny, nz = v.get("X", x), v.get("Y", y), v.get("Z", z)
                if o in ("G2", "G3"):
                    if "I" not in v or "J" not in v:
                        raise Unreadable(f"line {line}: {raw[:40]}")
                    go("cw" if o == "G2" else "ccw", nx, ny, nz, v["I"], v["J"])
                elif o == "G33.1":                                  # in and out again, in step with the spindle
                    if dialect != "linuxcnc" or "K" not in v or "X" in v or "Y" in v:
                        raise Unreadable(f"line {line}: {raw[:40]}")
                    go("feed", x, y, nz, feed=v["K"] * speed)
                    go("feed", x, y, z, feed=v["K"] * speed)
                    nz = z
                else:
                    go("rapid" if o == "G0" else "feed", nx, ny, nz)
                x, y, z = nx, ny, nz
            elif not (o == "G43" and "H" in v and dialect == "linuxcnc" or o in STILL):
                raise Unreadable(f"line {line}: {raw[:40]}")
        if moves > 1 or not moves and set(v) & set("XYZIJK"):
            raise Unreadable(f"line {line}: {raw[:40]}")
    if not ended:
        raise Unreadable("it has no M30")
    return out


class _Differs(Exception):
    def __init__(self, en: str, es: str, at=None, much: float | None = None, op: str | None = None):
        super().__init__(en)
        self.text, self.at, self.much, self.op = Text(en, es), at, much, op


def _far(a, b) -> float:
    d = [abs(a.x - b.x), abs(a.y - b.y), abs(a.z - b.z)]
    return math.inf if any(map(math.isnan, d)) else max(d)


def _swept(at, m, by_controller: bool = False) -> float:
    """How far the arc from `at` turns, in a sum of its own. Two ends that are not the same but lie on one radius: for whoever asked, no
    turn at all; for a controller, a whole one."""
    a, b = math.atan2(-m.j, -m.i), math.atan2(m.y - at.y - m.j, m.x - at.x - m.i)
    a = (b - a if m.kind == "ccw" else a - b) % TURN
    return a if a > 5e-7 or not by_controller and math.hypot(m.x - at.x, m.y - at.y) > 1e-9 else TURN


def _same_arc(at, m, was, got) -> bool:
    """`at` → `m`: what was asked for. `was` → `got`: what is read."""
    if got.kind == "feed":                                          # a line in its place: only if nobody could tell
        return math.hypot(m.i, m.j) * (1 - math.cos(min(_swept(at, m), math.pi) / 2)) <= SAME
    if got.kind != m.kind or math.hypot(at.x + m.i - was.x - got.i, at.y + m.j - was.y - got.j) > SAME:
        return False
    return abs(_swept(at, m) - _swept(was, got, True)) * math.hypot(m.i, m.j) <= 5 * SAME


def compare(file: GcodeFile, dialect: str, operations: list, toolpaths: dict) -> list:
    """[Check] with `gcode_differs` if what the file orders is not, move by move, what it was made from; or if it does it with another tool,
    from another zero, without waiting for the spindle or without its coolant. Between steps only rapids are allowed: across, over
    everything that was asked for in rapid at the ends of those steps; and never out of what lies between them."""
    by_id, made = {o.id: o for o in operations}, file.made_from
    try:
        try:
            got = read(file.text, dialect)
        except Unreadable as e:
            raise _Differs(f"The file cannot be read back: {e}.", f"El fichero no se puede volver a leer: {e}.") from None
        _header(file.text, [by_id[i] for i in file.operations], made)
        for m in got:
            if m.wcs != made.setup.wcs:
                raise _Differs(f"Line {m.line} moves with the zero {m.wcs} and not {made.setup.wcs}.",
                               f"La línea {m.line} se mueve con el cero {m.wcs} y no {made.setup.wcs}.", m)
        safe = _highest(made.setup, operations, toolpaths)
        k, was, top = 0, None, safe + SAME
        for before, m in zip([None, *got], got):
            if m.up and abs(m.z - safe) > SAME or math.isnan(m.z) and not (before and before.up):
                raise _Differs(f"Line {m.line} does not make sure of going over the part and what holds it.",
                               f"La línea {m.line} no se asegura de ir por encima de la pieza y de lo que la sujeta.", m)
        for ident in file.operations:
            k, was = _follow(got, k, was, by_id[ident], toolpaths[ident].moves, made, top)
        for m in got[k:]:
            if m.kind != "rapid" or max(abs(m.x - was.x), abs(m.y - was.y)) > SAME or not was.z - SAME <= m.z <= top:
                raise _Differs(f"Line {m.line} moves after the last step.", f"La línea {m.line} se mueve después del último paso.", m)
    except _Differs as e:
        at = None if e.at is None or math.isnan(e.at.x + e.at.y + e.at.z) else (e.at.x, e.at.y, e.at.z)
        lead = Text(f"{file.file} is not what was simulated. ", f"{file.file} no es lo que se ha simulado. ")
        return [Check("gcode_differs", "error", Text(lead.en + e.text.en, lead.es + e.text.es), e.op, file.setup, at, e.much)]
    return []


def _halves(asked: list):
    """The moves after the first one, with each whole turn in two."""
    for at, m in zip(asked, asked[1:]):
        if m.kind in ("cw", "ccw") and max(abs(m.x - at.x), abs(m.y - at.y)) < 0.001 and _swept(at, m) > math.pi:
            yield Move(m.kind, at.x + 2 * m.i, at.y + 2 * m.j, (at.z + m.z) / 2, m.f, m.i, m.j)
            yield Move(m.kind, m.x, m.y, m.z, m.f, -m.i, -m.j)
        else:
            yield m


def _header(text: str, ops: list, made: MadeFrom):
    """What the person does by hand because the file says so: which tool goes in, and the Z that is written with it."""
    numbers = {made.tools[o.tool].number for o in ops}
    if made.how == "split" and len({o.tool for o in ops}) > 1:
        raise _Differs("It needs more than one tool, and nobody changes it.", "Necesita más de una herramienta, y nadie la cambia.")
    for word in ("Tool", "Herramienta"):
        said = {int(n) for n in re.findall(rf"^\({word} (\d+): ", text, re.M)}
        if said != numbers:
            raise _Differs(f"It names the tools {sorted(said)} and not {sorted(numbers)}.",
                           f"Nombra las herramientas {sorted(said)} y no {sorted(numbers)}.")
    touch, lines = made.touch, re.findall(r"^\(Z = (.*)\)$", text, re.M)
    if touch is None:
        good = not lines
    elif touch.get("measure_mm") is None:
        good = len(lines) == 1 and _sum(lines[0]) == (round(touch["z_mm"], 3), None)
    else:
        good = len(lines) == 2 and {_sum(x) for x in lines} == {(round(touch["z_mm"], 3), round(touch["measure_mm"], 3))}
    if not good:
        raise _Differs("The Z it says to write is not the one of the step.", "La Z que manda escribir no es la del paso.")


def _sum(said: str) -> tuple | None:
    m = re.fullmatch(r"(-?\d+\.\d+)(?: \+ (?:what the block measures|lo que mide el bloque) - (\d+\.\d+))?", said)
    return m and (float(m[1]), m[2] and float(m[2]))


def _ready(g: Read, op, made: MadeFrom):
    """The state in which it cuts: the tool, the speed, the wait and the coolant of the step."""
    tool = made.tools[op.tool].number
    if g.tool != tool and not (made.how == "split" and made.machine.controller == "linuxcnc" and g.tool is None):
        raise _Differs(f"Line {g.line} cuts with the tool {g.tool} and not with {tool}.",
                       f"La línea {g.line} corta con la herramienta {g.tool} y no con la {tool}.", g, op=op.id)
    if abs(g.rpm - op.rpm) > 0.51:
        raise _Differs(f"Line {g.line} cuts at {g.rpm:g} rpm and not at {op.rpm:g}.",
                       f"La línea {g.line} corta a {g.rpm:g} rpm y no a {op.rpm:g}.", g, op=op.id)
    if g.waited < made.machine.spinup_s - 0.051:                    # it is written with one decimal
        raise _Differs(f"Line {g.line} cuts {g.waited:g} s after starting the spindle, which needs {made.machine.spinup_s:g}.",
                       f"La línea {g.line} corta {g.waited:g} s después de arrancar el husillo, que necesita {made.machine.spinup_s:g}.",
                       g, op=op.id)
    if g.coolant != {c for c in op.coolant_codes if _takes(c, made.machine.controller, made.machine)}:
        raise _Differs(f"Line {g.line} does not cut with the coolant of its step.",
                       f"La línea {g.line} no corta con el refrigerante de su paso.", g, op=op.id)


def _between(v: float, a: float, b: float) -> bool:
    """`v` may not be known yet; `a`, where it comes from, neither."""
    a = b if math.isnan(a) else a
    return math.isnan(v) or min(a, b) - SAME <= v <= max(a, b) + SAME


def _follow(got: list, k: int, was, op, asked: list, made: MadeFrom, top: float) -> tuple:
    """Goes through a step from got[k] on. `top`: no rapid between steps goes higher. Returns (the next one, the last one read)."""
    first, left = asked[0], was
    x, y, before = (math.nan, math.nan, first.z) if left is None else (left.x, left.y, left.z)
    while True:                                                     # how it gets to where the step begins
        if k == len(got):
            raise _Differs("A step is missing.", "Falta un paso.", op=op.id)
        m = got[k]
        there = _far(m, first) <= SAME
        across = was is not None and max(abs(m.x - was.x), abs(m.y - was.y)) > SAME
        low = m.z < (max if across else min)(first.z, before) - SAME
        if m.kind != "rapid" or low or m.z > top or not _between(m.x, x, first.x) or not _between(m.y, y, first.y):
            raise _Differs(f"Line {m.line} does not go in rapid, up high and without straying, to where the step begins.",
                           f"La línea {m.line} no va en rápido, por arriba y sin desviarse a donde empieza el paso.", m, op=op.id)
        k, was = k + 1, m
        if there:
            break
    at = first
    for m in _halves(asked):
        g = got[k] if k < len(got) else None
        turns = m.kind in ("cw", "ccw") and _swept(at, m) * math.hypot(m.i, m.j) > 5 * SAME
        if not turns and (round(m.x, 3), round(m.y, 3), round(m.z, 3)) == (was.x, was.y, was.z):
            at = m                                                  # with three decimals it goes nowhere: it has no line, the next one has
            continue
        near = g is not None and _far(m, g) <= SAME
        if near and (m.kind == g.kind or m.kind in ("cw", "ccw")) and (m.kind in ("rapid", "feed") or _same_arc(at, m, was, g)):
            if m.kind != "rapid":
                if abs(g.f - m.f) > (0.01 * m.f if op.kind == "tap" else 0.11):
                    raise _Differs(f"Line {g.line} goes at F{g.f:g} and not at F{m.f:g}.",
                                   f"La línea {g.line} va a F{g.f:g} y no a F{m.f:g}.", g, op=op.id)
                _ready(g, op, made)
            k, was = k + 1, g
        elif _far(m, was) > SAME or turns:
            line = f"{g.line}" if g is not None else "?"
            much = None if g is None or math.isinf(_far(m, g)) else round(_far(m, g), 4)
            raise _Differs(f"Line {line} does not do the move that was asked for.",
                           f"La línea {line} no hace el movimiento que se pidió.", m, much, op.id)
        at = m
    return k, was
