"""Speeds, feeds and depths of one operation: `parameters(kind, tool, material, machine, mode, geometry, overrides) -> dict | None`.

Every cutting figure comes from data/cutting_data.json (docs/machining/cutting-data.md). What the stiffness of the machine and the overhang
of the tool take off never leaves the speed nor the chip under the least that is published: an edge that takes less rubs, heats and welds
the metal to itself. The rest of it is taken off the depth and the width. Only the machine (its spindle, its feeds) puts a proposed value
out of what is published, and then `limited_by` says which limit. The dict has the names of `Operation`, and each step of the sum in
`formulas`: kL is what the overhang takes off, kr the stiffness, kp the depth, kh what a thin chip gives back, kf what the feed could not
give and the depth does; a ₀ is what the table says and a ₁ the least that is published.
No step asks for more power than the spindle gives at that speed (`gives`): a mill goes less deep, and a drill feeds less, among what is
published. It only turns slower where its maker shows that there it has more torque: turning slower lowers the watts of a drill and not its
torque. What does not fit even so is said (`over_power`): a warning if the spindle cannot keep it up, an error if it cannot even for a
moment.
None: nobody publishes figures for that (drilling MDF), or the machine cannot do it (reaming at 10 000 rpm).

What is ours and not of a source: `SHAFT`, `MOMENT`, `TIE`, `DIMPLE`, `SCALLOP`, `NEAR`, `DEEP`, `BREAKS`, `RUBS`, and where to begin inside
a published range (`start`). Ours too, that a spindle whose maker publishes no curve gives the same torque at any speed: it is said where it
counts."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path

from ..comun.demostracion import Fallo, PeticionMala
from .model import Machine, Notice, Text, Tool

# From what the spindle gives without stopping on, a warning; from what it gives for a moment on, an error (`gives`, `Sum.stalls`)
MOMENT = 2.0            # x what it gives without stopping: that moment, where nobody publishes it. A rule of ours: no hand router proves it
SHAFT = 0.7             # x the same: what we aim at when we choose the feed or the depth. The notices do not count on it
DIMPLE = 0.4                # of the diameter of the drill, the narrowest dimple that guides it: wider than its chisel edge. Ours
SCALLOP = {"final": 0.01, "fast": 0.05}     # mm of ridge a ball nose leaves between two rows
TIE = 1.05              # two rows whose torque is this close ask for the same
NEAR = 0.10             # a diameter this much out of a published range is taken as its end
DEEP = 1.0              # x D: no finishing pass goes deeper, whatever the makers say of theirs
# With what is on the label of a hand router the sum would come out twice as good as it is, or more: it is said wherever a power is asked for
WHICH_POWER = Text(" It is what it gives at the tool: neither what it takes from the wall nor the maximum on its box. If you only know "
                   "what a hand router takes, write half.",
                   " Es la que da en la herramienta: ni la que gasta ni el máximo de la caja. Si de una fresadora de mano solo sabes lo que "
                   "gasta, pon la mitad.")
BREAKS = 2.0            # x the thickest chip that is published: over it, a value set by hand is an error and not a warning
RUBS = 1.1              # from this many times the published cutting speed on, it is said
MILLS = ("face", "rough", "floor_finish", "contour_finish", "surface_finish", "bore", "cutout")
# they open their way at full width: the figures are those of a slot. The first row of a ball does too, where the roughing left more
OPENS = ("face", "rough", "cutout", "bore", "surface_finish")
NAMES = {"flat": ("end_mill", "any"), "o_flute": ("single_flute", "any"), "ball": ("ball_nose",),
         "face_mill": ("face_mill_insert", "surfacing_bit")}
STEP = {"rpm": 100, "feed_mm_min": 10, "plunge_mm_min": 10, "ap_mm": 0.05, "ae_mm": 0.1, "peck_mm": 0.5}
LEAST = {"feed_mm_min": 5, "plunge_mm_min": 5, "ap_mm": 0.02, "ae_mm": 0.05, "peck_mm": 0.2}
PASSES = 60             # one on top of another, at most, with a depth of cut set by hand: with many more the plan runs out of memory
NAME = {"rpm": ("Spindle speed", "Giro del husillo"), "feed_mm_min": ("Feed", "Avance"),
        "plunge_mm_min": ("Plunge feed", "Avance de bajada"), "ap_mm": ("Depth of cut", "Profundidad de pasada"),
        "ae_mm": ("Width of cut", "Ancho de pasada"), "peck_mm": ("Peck", "Picada"),
        "leave_side_mm": ("Left on the walls", "Material que se deja en las paredes"),
        "leave_floor_mm": ("Left on the floor", "Material que se deja en el suelo")}
NO_POWER = ("No published figures were found for the power this step takes: it is not calculated.",
            "No se han encontrado cifras publicadas de la potencia que pide este paso: no se calcula.")


@functools.lru_cache(maxsize=1)
def data() -> dict:
    return json.loads((Path(__file__).parent / "data" / "cutting_data.json").read_text(encoding="utf-8"))


def ids(value) -> list:
    return [value] if isinstance(value, str) else list(value or [])


# ---------------------------------------------------------------------------------------------------- what is said
def text(en: str, es: str, **v) -> Text:
    """Numbers go with their decimal point or comma, a Text in its language, and what is already a string as it is."""
    def put(comma: bool) -> dict:
        numbers = {k: f"{round(x, 3) + 0.0:.7g}" for k, x in v.items() if not isinstance(x, (str, Text))}
        said = {k: x.es if comma else x.en for k, x in v.items() if isinstance(x, Text)}
        return {**v, **said, **{k: x.replace(".", ",") if comma else x for k, x in numbers.items()}}
    return Text(en.format(**put(False)), es.format(**put(True)))


# what is said of a drill that cannot be driven; `planner.name_mills` puts in its place the one that does open the hole
ANY_MILL = Text("Add to your magazine an end mill that is thinner than the hole and reaches its bottom, and it will be opened going round; "
                "or lower the feed.",
                "Añade a tu almacén una fresa más fina que el agujero y que llegue al fondo, y se abrirá dando vueltas; o baja el avance.")


def notice(code: str, level: str, en: str, es: str, at=None, **v) -> Notice:
    return Notice(code, level, text(en, es, **v), at)


def fail(code: str, en: str, es: str, **v) -> Fallo:
    """With both languages, as `part.fail`, but without loading CadQuery."""
    t = text(en, es, **v)
    e = (PeticionMala if code == "bad_request" else Fallo)(code, t.en)
    e.text = t
    return e


# ---------------------------------------------------------------------------------------------------- which row
def at_diameter(table: list, d: float) -> tuple:
    """(lo, hi, whether d is among the published ones). Between two diameters, a straight line; below the smallest, in proportion to the
    diameter; above the largest, the same as it: never more than what is published."""
    rows = [(r["d_mm"], *r["range"]) for r in table]
    if rows[0][0] is None:
        return rows[0][1], rows[0][2], True
    if d <= rows[0][0]:
        k = d / rows[0][0]
        return rows[0][1] * k, rows[0][2] * k, k >= 1 - NEAR
    for (d0, lo0, hi0), (d1, lo1, hi1) in zip(rows, rows[1:]):
        if d <= d1:
            k = (d - d0) / (d1 - d0)
            return lo0 + (lo1 - lo0) * k, hi0 + (hi1 - hi0) * k, True
    return rows[-1][1], rows[-1][2], d <= rows[-1][0] * (1 + NEAR)


def _usable(row: dict) -> bool:
    """Those of a diamond cut router are out: its ten small teeth take a tenth of what an edge of our end mills does, which would rub."""
    return (row["tool"] != "diamond_cut" and bool(row["fz_mm"]) and row["fz_mm"][0]["range"][0] > 0
            and bool(row["vc_m_min"] or row.get("rpm")))


def _rows(material: str, tool: Tool) -> tuple:
    """(rows, whether they are those of what the tool is made of)."""
    tables = data()["materials"][material]["milling"]
    mine = [r for r in tables["carbide" if tool.material == "carbide" else "hss"] if _usable(r)]
    return (mine, True) if mine else ([r for r in tables["carbide"] if _usable(r)], False)


def _flutes(row: dict, tool: Tool) -> bool:
    return row["flutes"] in (None, tool.flutes)


def pick(material: str, tool: Tool, machine_kind: str, use: str) -> tuple:
    """(row, [Notice]). First the class of the machine and then "any"; in it, its use or "general"; that the flutes and the diameter are
    those of the tool; and then the order of the file (`prefer`). If no row has it all, the one that lacks least, and that is said."""
    rows, own = _rows(material, tool)

    def lacks(r: dict) -> tuple:
        named = tool.kind == "face_mill" or r["fz_mm"][0]["d_mm"] is not None           # without a diameter, it is of a mill with inserts
        return (32 * (not (named and at_diameter(r["fz_mm"], tool.d_mm)[2])) + 16 * (r["machine_class"] not in (machine_kind, "any"))
                + 8 * (r["tool"] not in NAMES[tool.kind]) + 4 * (not _flutes(r, tool)) + 2 * (r["use"] not in (use, "general"))
                + (r["machine_class"] == "any") + 0.5 * (r["use"] != use), r["prefer"])
    row, said = min(rows, key=lacks), []
    if row["tool"] not in NAMES[tool.kind] and not _flutes(row, tool):
        said.append(notice(
            "row_other_tool", "warning",
            "Nobody publishes figures for a tool like this one here: they are those of another kind, with {n} flutes. Look up those of its "
            "maker and write its speed and its feed.",
            "Nadie publica cifras para una herramienta como esta aquí: son las de otra clase, con {n} filos. Busca las de su fabricante y "
            "escribe su giro y su avance.", n=row["flutes"]))
    elif not own or row["tool"] not in NAMES[tool.kind] or not _flutes(row, tool):
        said.append(notice("row_other_tool", "info", "No figures were found for exactly this tool: those of a similar one are used.",
                           "No se han encontrado cifras para esta herramienta exacta: se usan las de una parecida."))
    if row["machine_class"] not in (machine_kind, "any"):
        said.append(notice("row_other_machine", "warning",
                           "The figures found are for another kind of machine: begin with less and listen to it.",
                           "Las cifras encontradas son para otra clase de máquina: empieza con menos y escúchala."))
    if not at_diameter(row["fz_mm"], tool.d_mm)[2]:
        said.append(_not_that_wide(tool.d_mm))
    return row, said


def _not_that_wide(d: float) -> Notice:
    return notice("row_other_diameter", "warning",
                  "Nobody publishes figures for a {d} mm tool here: they are taken from the nearest one.",
                  "Nadie publica cifras para una herramienta de {d} mm aquí: se toman de la más cercana.", d=d)


def hobby(material: str) -> dict:
    """The row of the only chart published for a hobby router."""
    return next(r for r in data()["materials"][material]["milling"]["carbide"] if "c3d_shapeoko" in ids(r["source"]))


def _routers(material: str, tool: Tool, kind: str) -> list | None:
    """The speeds published for a hobby router, [final, stiff], in rpm and for any diameter; None if this is another case."""
    return data()["rules"]["router_rpm"]["carbide_rpm"].get(material) if kind == "router" and tool.material == "carbide" else None


def _with_routers(vc: list, material: str, tool: Tool, kind: str, d: float) -> tuple:
    """(Vc, sources): on a router, what is published for one is part of the range."""
    table = _routers(material, tool, kind)
    least = math.pi * d * table[0] / 1000 if table else math.inf
    return ([least, vc[1]], ids(data()["rules"]["router_rpm"]["source"])) if least < vc[0] else (list(vc), [])


def _span(material: str, tool: Tool, kind: str, chosen: dict, wide: float) -> tuple:
    """(Vc, fz) from the lowest to the highest that is published for a tool like this one, and the sources of the ends. `wide`: the
    diameter that cuts."""
    like = [chosen] + [r for r in _rows(material, tool)[0] if r is not chosen and r["tool"] in NAMES[tool.kind] and _flutes(r, tool)
                       and r["machine_class"] in (kind, "any") and r["vc_m_min"] and at_diameter(r["fz_mm"], tool.d_mm)[2]]
    vc = [(r["vc_m_min"] or [math.pi * wide * x / 1000 for x in _turns(r)], r) for r in like]
    fz = [(at_diameter(r["fz_mm"], tool.d_mm)[:2], r) for r in like]
    ends = [r for pairs in (vc, fz) for r in (min(pairs, key=lambda p: p[0][0])[1], max(pairs, key=lambda p: p[0][1])[1])]
    speeds, more = _with_routers([min(p[0][0] for p in vc), max(p[0][1] for p in vc)], material, tool, kind, wide)
    return speeds, [min(p[0][0] for p in fz), max(p[0][1] for p in fz)], [i for r in ends for i in ids(r["source"])] + more


def _turns(row: dict) -> list:
    return row["rpm"] if isinstance(row["rpm"], list) else [row["rpm"]] * 2


# ---------------------------------------------------------------------------------------------------- what the spindle gives
def spindle_row(machine: Machine) -> dict | None:
    """What is known of a spindle like the one of this machine, by its figures."""
    return next((r for r in data()["rules"]["spindles"]["table"] if all(getattr(machine, k) == v for k, v in r["machine"].items())), None)


def gives(machine: Machine, n: float) -> tuple:
    """(W without stopping, W for a moment, whether they are of its maker) at `n` rpm. Under the first speed that is published, the same
    torque as there. Of a spindle nobody publishes, the same torque at any speed, and `MOMENT` times that for a moment. But a mill may have
    pulleys that give all its power at few turns: of one, for a moment, never less than that power. If the power is not known, no limit."""
    row, whole = spindle_row(machine), machine.spindle_w
    if whole <= 0:
        return math.inf, math.inf, False
    if row is None:
        always = whole * min(1.0, n / machine.rpm_max)
        return always, max(MOMENT * always, whole if machine.kind == "mill" else 0.0), False
    points, known = [(x, a, MOMENT * a if m is None else m) for x, a, m in row["watts"]], not row.get("supposed")
    if n <= points[0][0]:
        return points[0][1] * n / points[0][0], points[0][2] * n / points[0][0], known
    for (n0, a0, m0), (n1, a1, m1) in zip(points, points[1:]):
        if n <= n1:
            k = (n - n0) / (n1 - n0)
            return a0 + (a1 - a0) * k, m0 + (m1 - m0) * k, known
    return points[-1][1], points[-1][2], known


# ---------------------------------------------------------------------------------------------------- the sums
def start(pair, machine: Machine, mode: str = "final") -> float:
    """Where to begin inside a published range: the low end on a machine that is not stiff, the middle on one that is. From 0, half way."""
    lo, hi = pair
    if lo <= 0:
        return hi / 2
    if mode == "fast" and machine.rigidity != "low":
        return hi
    return (lo + hi) / 2 if machine.rigidity == "high" else lo


def overhang(tool: Tool) -> dict:
    """Factors for speed, feed and width by overhang / diameter."""
    rows = data()["rules"]["stickout"]["table"]
    l_d = min(max(tool.stickout_mm / tool.d_mm, rows[0]["l_d"]), rows[-1]["l_d"])
    a, b = next((a, b) for a, b in zip(rows, rows[1:]) if l_d <= b["l_d"])
    k = (l_d - a["l_d"]) / (b["l_d"] - a["l_d"])
    return {n: a[n] + (b[n] - a[n]) * k for n in ("vc", "fz", "ae")}


def thinning(d: float, ae: float) -> float:
    """How much more feed gives the same chip when the cut is narrower than half the tool."""
    return d / (2 * math.sqrt(d * ae - ae * ae)) if ae < d / 2 else 1.0


def _deep(row: dict, xd: float) -> float:
    """Factor of the feed for a depth over the one the row is given at."""
    for rule in ("depth_factor", "slot_depth_factor"):
        rule = data()["rules"][rule]
        if set(ids(row["source"])) & set(ids(rule["source"])):
            table = [(r["ap_xd"], min(r["fz"], 1.0)) for r in rule["table"]]
            if xd >= table[-1][0]:
                return table[-1][1]
            for (a, fa), (b, fb) in zip(table, table[1:]):
                if a <= xd <= b:
                    return fa + (fb - fa) * (xd - a) / (b - a)
    return 1.0


def _near(value: float, steps, fits) -> float:
    """The roundest number beside it that is still among what is published; if none is, the one under it."""
    for step in steps:
        k = math.floor(value / step + 1e-6)
        for v in (round(k * step, 3), round((k + 1) * step, 3)):
            if v > 0 and fits(v):
                return v
    return max(1.0, math.floor(value / steps[0] + 1e-6) * steps[0])


def _feed(wanted: float, top: float, turn: float, least: float, most: float) -> float:
    """`wanted`, round, with its chip (F / turn) from `least` to `most` as they are shown."""
    return _near(min(wanted, top), (1, 0.1, 0.01),
                 lambda f: f <= top + 1e-9 and round(least, 5) <= round(f / turn, 5) <= round(most, 5))


def _whole(n: float) -> float:
    step = 50 if n >= 5000 else 10
    return float(math.floor(n / step + 1e-6) * step) if n >= step else round(n, 1)


class Sum:
    """The formulas with their numbers, the sources, the limits met and what has to be said."""
    def __init__(self, machine: Machine, notices=()):
        self.machine, self.formulas, self.sources, self.limited, self.notices = machine, [], [], [], list(notices)

    def add(self, name: str, formula: str, numbers: str, value: float, unit: str, *sources) -> float:
        """Symbols and numbers only: they are shown as they are, in any language."""
        self.formulas.append({"name": name, "formula": formula, "with": numbers, "value": round(float(value), 5), "unit": unit})
        self.cite(*sources)
        return value

    def cite(self, *sources) -> None:
        for s in sources:
            self.sources += [i for i in ids(s) if i not in self.sources]

    def limit(self, name: str) -> None:
        if name not in self.limited:
            self.limited.append(name)

    def spindle(self, wanted: float, why: str, *sources, formula: str = "1000·Vc/(π·D)", d: float = 0.0, published=None) -> float:
        """What the spindle can do of what is asked, never under what is `published` (Vc of the diameter `d`)."""
        lo, hi, turns = self.machine.rpm_min, self.machine.rpm_max, _whole
        if published:
            least = 1000 * published[0] / (math.pi * d)
            if wanted < least - 1:
                wanted, why, formula = least, f"max({why}, {least:.0f})", f"max({formula}, n₁)"

            def turns(n: float) -> float:
                ends = [round(v, 1) for v in published]
                return _near(n, (50 if n >= 5000 else 10, 10, 1), lambda v: ends[0] <= round(math.pi * d * v / 1000, 1) <= ends[1])
        if not lo - 1e-6 <= wanted <= hi + 1e-6:
            self.limit("rpm_min" if wanted < lo else "rpm_max")
            why += f" = {wanted:.0f} → [{lo:g}, {hi:g}]"
        return self.add("n", formula, why, min(max(turns(min(wanted, hi)), lo), hi), "rpm", *sources)

    def slower(self, wanted: float, formula: str, why: str) -> float:
        """The spindle that the feed of the machine lets."""
        lo, hi = self.machine.rpm_min, self.machine.rpm_max
        if wanted < lo:
            self.limit("rpm_min")
            why += f" = {wanted:.0f} → [{lo:g}, {hi:g}]"
        return self.add("n", formula, why, max(lo, _whole(wanted)), "rpm")

    def usual(self, material: str, tool: Tool, wanted: float, why: str, high: bool = False) -> tuple:
        """On a router no more than the speeds published for one: its charts say less than those of the tool makers."""
        table = _routers(material, tool, self.machine.kind)
        if not table or wanted <= table[high]:
            return wanted, why
        self.cite(data()["rules"]["router_rpm"]["source"])
        return table[high], f"min({wanted:.0f}, {table[high]})"

    def no_power(self, en: str = "No cutting force is published for this material: the power it takes is not calculated.",
                 es: str = "No hay fuerza de corte publicada para este material: no se calcula la potencia que pide.") -> None:
        self.notices.append(notice("no_power_data", "info", en, es))

    def motor(self, n: float) -> float:
        """What the spindle gives without stopping at that speed, with its sum. It is not worked out if its power is not known."""
        always, row = gives(self.machine, n)[0], spindle_row(self.machine)
        n0, whole = (row["watts"][0][:2] if row else (self.machine.rpm_max, self.machine.spindle_w))
        if self.machine.spindle_w > 0:
            same = n <= n0
            self.add("Pmax", "P₀·n/n₀" if same else "P₀(n)", f"{whole:g} × {n:g} / {n0:g}" if same else f"n = {n:g}", always, "W",
                     (row or {}).get("source", []))
        return always

    def stalls(self, p: float, n: float, advice: Text, cut: Text = Text("This cut", "Este corte"), beyond: Text | None = None) -> None:
        """What is said of a cut of `p` watts at `n` rpm, whoever has chosen it. `beyond`: what to do if it cannot be done at all."""
        always, most, known = gives(self.machine, n)
        if math.isinf(always):
            self.notices.append(notice(
                "spindle_unknown", "warning",
                "{cut} asks for {p} W, and the power of your spindle is not known: nobody has checked that it can. Write the power of your "
                "spindle in «Machine».{which}",
                "{cut} pide {p} W y no se sabe la potencia de tu husillo: nadie ha comprobado que pueda. Escribe la potencia de tu husillo "
                "en «Máquina».{which}", p=round(p), cut=cut, which=WHICH_POWER))
            return
        row = spindle_row(self.machine) or {}
        rest = Text(", and up to {} W {}".format(round(most), row["moment"]["en"]),
                    ", y hasta {} W {}".format(round(most), row["moment"]["es"])) if "moment" in row else Text("", "")
        said = row.get("said") or (None if known else {
            "en": f"What it gives is a sum of ours from the {self.machine.spindle_w:g} W of your machine: if your spindle gives another "
                  "power, write it in «Machine».",
            "es": f"Lo que da es una cuenta nuestra a partir de los {self.machine.spindle_w:g} W de tu máquina: si tu husillo da otra "
                  "potencia, escríbela en «Máquina»."})
        ours = Text(" " + said["en"], " " + said["es"]) if said else Text("", "")
        if not known:
            ours = Text(ours.en + WHICH_POWER.en, ours.es + WHICH_POWER.es)
        if not row and MOMENT * always + 0.1 < p <= most + 0.1:                          # let through only as a mill may have pulleys
            ours = Text(f" It is more than {MOMENT:g} times that: it can only be done if your machine has a low gear or a pulley for that "
                        "speed. If it has not, it stalls." + ours.en,
                        f" Es más de {MOMENT:g} veces eso: solo puede hacerse si tu máquina tiene una marcha lenta o una polea para ese "
                        "giro. Si no la tiene, se para." + ours.es)
        if p > most + 0.1 and not known:
            self.notices.append(notice(
                "over_power", "error",
                "{cut} asks for {p} W, and at {n} rpm your spindle gives about {w} without stopping. Over {m} we take it that it stalls: "
                "how much it holds for a moment is not published. {advice}{ours}",
                "{cut} pide {p} W y, a {n} rpm, tu husillo da unos {w} sin parar. A partir de {m} damos por hecho que se para: lo que "
                "aguanta un rato no se publica. {advice}{ours}",
                p=round(p), n=round(n), w=f"{always:.0f} W", m=f"{most:.0f} W", advice=beyond or advice, cut=cut, ours=ours))
        elif p > most + 0.1:
            self.notices.append(notice(
                "over_power", "error",
                "{cut} asks for {p} W, and at {n} rpm your spindle gives {w} at the most{when}: this machine cannot do it. {advice}{ours}",
                "{cut} pide {p} W y, a {n} rpm, tu husillo da {w} como mucho{when}: esta máquina no puede hacerlo. {advice}{ours}",
                p=round(p), n=round(n), w=f"{most:.0f} W", advice=beyond or advice, cut=cut, ours=ours,
                when=Text(f", {row['moment']['en']}", f", {row['moment']['es']}") if "moment" in row else Text("", "")))
        elif p > always + 0.1:
            self.notices.append(notice(
                "over_power", "warning",
                "{cut} asks for {p} W, and at {n} rpm your spindle gives about {w} without stopping{rest}: it may stall or overheat. "
                "{advice}{ours}",
                "{cut} pide {p} W y, a {n} rpm, tu husillo da unos {w} sin parar{rest}: se puede atascar o calentar. {advice}{ours}",
                p=round(p), n=round(n), w=f"{always:.0f} W", advice=advice, cut=cut, ours=ours, rest=rest))

    def surface_speed(self, d: float, n: float, published) -> float:
        vc = self.add("Vc", "π·D·n/1000", f"π × {d:.3g} × {n:g} / 1000", math.pi * d * n / 1000, "m/min")
        if published and vc > RUBS * published[1] and "rpm_min" in self.limited:
            self.notices.append(notice(
                "too_fast", "warning",
                "Your spindle does not go under {n} rpm: here that is {vc} m/min, and the makers stop at {hi}. The edge will not last.",
                "Tu husillo no baja de {n} rpm: aquí eso son {vc} m/min, y los fabricantes se paran en {hi}. El filo durará poco.",
                n=self.machine.rpm_min, vc=round(vc), hi=round(published[1])))
        return vc


def parameters(kind: str, tool: Tool, material: str, machine: Machine, mode: str = "final", geometry: dict | None = None,
               overrides: dict | None = None) -> dict | None:
    """`geometry`, what is known of the cut: "depth_mm" of a hole, "alone" if nothing guides the drill, "d_mm" of a bore, "ap_mm" and
    "ae_mm" that are given (what the pass before left), "pitch_mm" of a thread, "down_mm" from the top to the bottom of
    what is milled. `overrides`: {name of `editable`: value}; one that cannot be is a PeticionMala."""
    of = _mill if kind in MILLS else {"spot": _axial, "drill": _axial, "ream": _ream, "tap": _tap, "chamfer": _bevel}[kind]
    own = of(kind, tool, material, machine, mode, geometry or {}, {})
    if own is None or not overrides:
        return own
    fixed = checked(overrides, own["editable"])
    out = of(kind, tool, material, machine, mode, geometry or {}, fixed)
    said, bad = dangers(fixed, own["editable"]) + too_thick(out), beyond(kind, tool, out, fixed)
    if bad:                                                                           # the same, said once and louder
        said = [n for n in said if n.code != "dangerous_value"]
    elif {"rpm", "feed_mm_min"} & set(fixed) and not any(n.code == "dangerous_value" for n in said):
        rest = {n: v for n, v in fixed.items() if n not in ("rpm", "feed_mm_min")}
        said += too_thin(out, of(kind, tool, material, machine, mode, geometry or {}, rest))
    if "peck_mm" in fixed:
        said += no_peck(out, own, tool, geometry or {})
    return {**out, "editable": own["editable"], "limited_by": ["override"], "notices": out["notices"] + bad + said}


def checked(overrides: dict, editable: dict) -> dict:
    for name, v in overrides.items():
        if name not in editable:
            raise fail("bad_request", "One of the values changed is not of this step.",
                       "Uno de los valores cambiados no es de este paso.")
        e, (en, es) = editable[name], NAME[name]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise fail("bad_request", en + ": a number is needed.", es + ": hace falta un número.")
        if not e["min"] - 1e-9 <= v <= e["max"] + 1e-9:
            raise fail("bad_request", en + ": from {lo} to {hi}.", es + ": de {lo} a {hi}.", lo=e["min"], hi=e["max"])
    return dict(overrides)


def dangers(fixed: dict, editable: dict) -> list:
    out = []
    for name, v in fixed.items():
        e, (en, es) = editable[name], NAME[name]
        if e["danger_above"] is not None and v > e["danger_above"] + 1e-9:
            out.append(notice("dangerous_value", "warning",
                              en + ": {v} is over what is published for a machine like yours ({lim}). The tool may break.",
                              es + ": {v} pasa de lo publicado para una máquina como la tuya ({lim}). La herramienta puede romperse.",
                              v=v, lim=math.floor(e["danger_above"]) if e["danger_above"] >= 100 else e["danger_above"]))
        elif e["danger_below"] is not None and v < e["danger_below"] - 1e-9 and name == "rpm":
            out.append(notice("dangerous_value", "warning",
                              en + ": {v} is under the least for this cut ({lim}). Turning that slowly, the edge pushes instead of "
                              "cutting.",
                              es + ": {v} no llega al mínimo para este corte ({lim}). Con tan pocas vueltas, el filo empuja en vez de "
                              "cortar.",
                              v=v, lim=e["danger_below"]))
        elif e["danger_below"] is not None and v < e["danger_below"] - 1e-9:
            out.append(notice("dangerous_value", "warning",
                              en + ": {v} is under what is published ({lim}). The edge rubs and heats instead of cutting.",
                              es + ": {v} no llega a lo publicado ({lim}). El filo roza y calienta en vez de cortar.",
                              v=v, lim=e["danger_below"]))
    return out


def too_thick(p: dict) -> list:
    """Two values that are good each on its own may not be together: what counts is what each edge takes."""
    most = p["ranges"].get("fz_mm", [0, math.inf])[1]
    if p["fz_mm"] <= most + 1e-5:
        return []
    return [notice("dangerous_value", "warning",
                   "At {n} rpm and {f} mm/min each edge takes {v} mm, and the most that is published is {hi}. The tool may break: raise "
                   "the speed or lower the feed.",
                   "Con {n} rpm y {f} mm/min, cada filo arranca {v} mm, y lo más que se publica son {hi}. La herramienta puede romperse: "
                   "sube el giro o baja el avance.", n=p["rpm"], f=p["feed_mm_min"], v=p["fz_mm"], hi=most)]


def too_thin(p: dict, own: dict) -> list:
    """More turns than the feed of the machine can follow: each edge takes less than what is published, and less than what we had chosen."""
    least = min(p["ranges"].get("fz_mm", [0.0])[0], own["fz_mm"])
    if p["fz_mm"] >= 0.97 * least:
        return []
    return [notice("dangerous_value", "warning",
                   "At {n} rpm and {f} mm/min each edge takes only {v} mm, and the least that is published is {lo}. It rubs and heats "
                   "instead of cutting: lower the speed or raise the feed.",
                   "Con {n} rpm y {f} mm/min, cada filo arranca solo {v} mm, y lo menos que se publica son {lo}. Roza y calienta en vez de "
                   "cortar: baja el giro o sube el avance.", n=p["rpm"], f=p["feed_mm_min"], v=p["fz_mm"], lo=least)]


def beyond(kind: str, tool: Tool, p: dict, fixed: dict) -> list:
    """The errors of what is set by hand: what nobody publishes for any tool, with or without figures of power. Up to there, a warning."""
    out, d, deepest = [], tool.d_mm, data()["rules"]["depth_factor"]["table"][-1]
    if kind in OPENS and fixed.get("ap_mm", 0.0) > deepest["ap_xd"] * d + 1e-6:
        out.append(notice(
            "dangerous_value", "error",
            "Depth of cut: {v} mm is {x} times the diameter of the tool. At its whole width nobody publishes more than {k} times, and with "
            "half the feed: lower it.",
            "Profundidad de pasada: {v} mm son {x} veces el diámetro de la herramienta. A todo su ancho nadie publica más de {k} veces, y "
            "con la mitad de avance: bájala.", v=fixed["ap_mm"], x=round(fixed["ap_mm"] / d, 1), k=deepest["ap_xd"]))
    if not p["fz_mm"] or "fz_mm" not in p["ranges"]:
        return out
    thin = thinning(d, p["ae_mm"]) if kind not in OPENS and p["ae_mm"] > 0 else 1.0
    most = BREAKS * p["ranges"]["fz_mm"][1] * thin
    for name, chip in (("feed_mm_min", p["fz_mm"]), ("plunge_mm_min", p["fz_mm"] * p["plunge_mm_min"] / p["feed_mm_min"])):
        if chip > most * (1 + 1e-6) and {name, "rpm"} & set(fixed):
            en, es = NAME[name]
            out.append(notice(
                "dangerous_value", "error",
                en + ": {f} mm/min at {n} rpm is {v} mm for each edge, {x} times the most that is published for this tool. Lower the feed "
                "or raise the speed.",
                es + ": {f} mm/min con {n} rpm son {v} mm por filo, {x} veces lo más que se publica para esta herramienta. Baja el avance "
                "o sube el giro.", f=p[name], n=p["rpm"], v=chip, x=round(BREAKS * chip / most, 1)))
            break
    return out


def no_peck(p: dict, own: dict, tool: Tool, geometry: dict) -> list:
    """0 is all of the hole in one go, and not no danger at all."""
    deep, first = geometry.get("depth_mm", 0.0) / tool.d_mm, data()["rules"]["peck"]["start_peck_depth_xd"]
    if p["peck_mm"] > 0 or not own["peck_mm"]:
        return []
    return [notice("dangerous_value", "warning",
                   "Peck: in one go, and the hole is {x} times as deep as its drill is wide. From {k} times on, the makers pull it out to "
                   "clear the chips: the drill may break.",
                   "Picada: de una vez, y el agujero es {x} veces más hondo que ancha su broca. A partir de {k} veces, los fabricantes la "
                   "sacan para limpiar la viruta: la broca puede romperse.", x=round(deep, 1), k=first)]


def limits(name: str, value: float, high: float, above: float | None = None, below: float | None = None,
           low: float | None = None) -> dict:
    """An entry of `editable`. A danger mark never falls on the value we give, nor out of what can be chosen."""
    low, high = min(LEAST.get(name, 0.0) if low is None else low, value), max(high, value)
    above, below = None if above is None else max(above, value), None if below is None else min(below, value)
    return {"min": round(low, 4), "max": round(high, 4), "step": STEP.get(name, 0.05), "calculated": round(value, 4),
            "danger_above": math.ceil(above * 1e4 - 1e-6) / 1e4 if above is not None and above < high else None,
            "danger_below": math.floor(below * 1e4 + 1e-6) / 1e4 if below is not None and below > low else None}


def turns(n: float, machine: Machine, published, d: float) -> dict:
    """The entry of `rpm`. Without `danger_below`, the spindle does not go under what is published."""
    lo, hi = (1000 * v / (math.pi * d) for v in published)
    return limits("rpm", n, machine.rpm_max, hi, lo, machine.rpm_min)


def _depth(s: Sum, kind, tool, material, mode, row, geometry, fixed) -> tuple:
    """(ap, the deepest that is published for this case)."""
    d, machine, chart = tool.d_mm, s.machine, hobby(material)
    if kind == "floor_finish":                                                      # what the roughing left: not a choice
        ap = geometry.get("ap_mm", data()["rules"]["finishing_allowance_mm"]["range"][1])
        return ap, ap
    pair = [x * d for x in row["ap_xd"]] if row["ap_xd"] else row.get("ap_mm") or [0.5 * d, 0.5 * d]
    ap, deepest, source = start(pair, machine, mode), pair[1], row["source"]
    if kind == "surface_finish" and pair[0] > 0:                                    # those of a ball are not for its full width
        ap = pair[0]
    shallow = chart["ap_xd"][0] * d
    yields = machine.rigidity == "low" or (machine.kind == "router" and machine.rigidity != "high")
    if kind in OPENS and yields and deepest >= shallow:                            # it bends: the depth of the chart made for one that does
        ap = deepest = shallow
        source = chart["source"]
    if kind not in OPENS:
        ap = min(ap, DEEP * d)
    formula, numbers = "ap/D · D", f"{ap / d:.2g} × {d:g}"
    if material == "al7075" and row is not chart:
        ap, formula, numbers = 0.8 * ap, formula + " · 0.8", numbers + " × 0.8"
        s.cite("datron_hsc")
    if tool.flute_length_mm:
        ap = min(ap, tool.flute_length_mm)
    if "ap_mm" in fixed:
        return fixed["ap_mm"], deepest
    return s.add("ap", formula, numbers, max(LEAST["ap_mm"], math.floor(ap * 100 + 1e-6) / 100), "mm", source), deepest


def _width(s: Sum, kind, tool, mode, long, geometry, fixed) -> float:
    rules, d = data()["rules"], tool.d_mm
    if "ae_mm" in fixed:
        return fixed["ae_mm"]
    if kind == "surface_finish":
        ridge = SCALLOP[mode]
        ae = 2 * math.sqrt(d * ridge - ridge ** 2)
        return round(s.add("ae", "2·√(2·R·h − h²)", f"R = {d / 2:g}, h = {ridge:g}", ae, "mm"), 3)
    if kind == "contour_finish":
        return geometry.get("ae_mm", rules["finishing_allowance_mm"]["range"][1])
    if kind == "cutout":
        return d
    if kind == "bore":
        return round(min(0.5 * d, geometry.get("ae_mm", d)), 3)
    rule = rules["pocket_stepover_xd"]
    share = rule["range"][mode == "fast"]
    ae = share * d * long["ae"]
    return round(s.add("ae", "ae/D · D · kL", f"{share:g} × {d:g} × {long['ae']:.2g}", ae, "mm", rule["source"]), 3)


def _mill(kind, tool, material, machine, mode, geometry, fixed) -> dict:
    rules, d, z = data()["rules"], tool.d_mm, max(tool.flutes, 1)
    use = "face" if tool.kind == "face_mill" else "rough" if kind == "surface_finish" else "slot" if kind in OPENS else "finish"
    row, said = pick(material, tool, machine.kind, use)
    if {"rpm", "feed_mm_min"} <= set(fixed):                                        # they are no longer those of the row
        said = [n for n in said if n.code != "row_other_tool"]
    s, chart, long = Sum(machine, said), hobby(material), overhang(tool)
    mine = row is chart
    ap, deepest = _depth(s, kind, tool, material, mode, row, geometry, fixed)
    ae = _width(s, kind, tool, mode, long, geometry, fixed)
    # speed
    wide = d
    if tool.kind == "ball" and ap < d / 2:                                            # a ball nose cuts near its tip
        rule = rules["ball_effective_diameter"]
        wide = s.add("De", "2·√(ap·(D − ap))", f"ap = {ap:g}, D = {d:g}", 2 * math.sqrt(ap * (d - ap)), "mm", rule["source"])
    vc_all, fz_all, ends = _span(material, tool, machine.kind, row, wide)
    s.cite(row["source"])
    if row["vc_m_min"]:
        vc = start(row["vc_m_min"], machine)
        wanted = 1000 * vc * long["vc"] / (math.pi * wide)
        why = f"1000 × {vc:g}" + (f" × {long['vc']:.2g}" if long["vc"] < 1 else "") + f" / (π × {wide:.3g})"
    else:
        wanted, why = _turns(row)[0] * long["vc"], f"{_turns(row)[0]:g} × {long['vc']:.2g}"
    if not mine:
        wanted, why = s.usual(material, tool, wanted, why, machine.rigidity == "high")
    formula = "1000·Vc·kL/(π·D)" if row["vc_m_min"] and long["vc"] < 1 else "1000·Vc/(π·D)" if row["vc_m_min"] else "n₀·kL"
    n = fixed.get("rpm") or s.spindle(wanted, why, formula=formula, d=wide, published=vc_all)
    # feed
    lo, hi, _ = at_diameter(row["fz_mm"], d)
    # the chart of the hobby router already counts on a machine that bends
    gives_way = rules["rigidity"]["stability_factor_feed"][machine.rigidity]
    stiff = 1.0 if mine else gives_way
    parts = [("fz₀", start((lo, hi), machine)), ("kr", stiff), ("kL", long["fz"]), ("kp", _deep(row, ap / d))]
    if machine.rigidity != "low" and row["use"] != "finish" and kind != "surface_finish" and ae < d / 2:
        parts.append(("kh", max(1.0, thinning(d, ae) / thinning(d, max((row["ae_xd"] or [0.5])[0] * d, 1e-3)))))
        s.cite(rules["chip_thinning"]["source"])
    asked, used = min(math.prod(p[1] for p in parts), hi), [p for p in parts if p[0] == "fz₀" or abs(p[1] - 1) > 1e-9]
    least = lo * parts[3][1]                                                          # deeper, the makers themselves publish less
    formula, numbers, fz = " · ".join(p[0] for p in used), " × ".join(f"{p[1]:.4g}" for p in used), max(asked, least)
    if fz > asked + 1e-9:
        formula, numbers = f"max({formula}, fz₁)", f"max({numbers}, {least:.4g})"
    s.add("fz", formula, numbers, fz, "mm")
    if fz > asked + 1e-9 and kind != "floor_finish" and "ap_mm" not in fixed:
        ap = s.add("ap", "ap·kf", f"{ap:g} × {asked / fz:.2g}", max(LEAST["ap_mm"], math.floor(ap * asked / fz * 100 + 1e-6) / 100), "mm")
    s.cite(rules["rigidity"]["source"] if stiff < 1 else [], rules["stickout"]["source"] if min(long.values()) < 1 else [])
    if tool.stickout_mm > 4 * d:
        s.notices.append(notice(
            "long_tool", "warning",
            "This tool sticks out {l} mm, {x} times its diameter: it bends and vibrates. Pull it in as far as the part allows.",
            "Esta herramienta sale {l} mm, {x} veces su diámetro: se dobla y vibra. Métela todo lo que deje la pieza.",
            l=tool.stickout_mm, x=round(tool.stickout_mm / d, 1)))
    # inside a hole the edge goes further than the centre, and the feed is that of the centre
    inner = (geometry["d_mm"] - d) / geometry["d_mm"] if kind == "bore" and geometry.get("d_mm", 0) > d else 1.0
    top = machine.feed_max_mm_min
    if n * fz * z * inner > top + 1e-6:
        s.limit("feed_max")
        if "rpm" not in fixed:                                                        # less spindle, and not a thinner chip
            n = s.slower(top / (fz * z * inner), "Fmax/(fz·z)", f"{top:g} / ({fz * inner:.4g} × {z})")
    f = fixed.get("feed_mm_min") or _feed(n * fz * z * inner, top, n * z * inner, least, fz_all[1])
    fz = f / (n * z * inner)
    s.add("F", "n·fz·z" + ("·(d − D)/d" if inner < 1 else ""), f"{n:g} × {fz:.4g} × {z}" + (f" × {inner:.3g}" if inner < 1 else ""), f,
          "mm/min")
    down = f * chart["plunge_mm_min"] / chart["feed_mm_min"]
    if down > machine.plunge_max_mm_min:
        s.limit("plunge_max")
    down = fixed.get("plunge_mm_min", max(1.0, math.floor(min(down, machine.plunge_max_mm_min))))
    s.add("Fz", "F·Fz₀/F₀", f"{f:g} × {chart['plunge_mm_min']:g}/{chart['feed_mm_min']:g}", down, "mm/min", chart["source"])
    vc = s.surface_speed(wide, n, vc_all)
    if vc * RUBS < vc_all[0] and "feed_max" in s.limited and "rpm" not in fixed and z > 1:
        s.notices.append(notice(
            "slow_for_its_feed", "info",
            "Your machine feeds up to {f} mm/min: so that each edge keeps the chip that is published, the spindle goes down to {n} rpm. "
            "That is {vc} m/min, and the makers begin at {lo}. With fewer flutes it would turn faster.",
            "Tu máquina avanza hasta {f} mm/min: para que cada filo siga arrancando lo que se publica, el husillo baja a {n} rpm. Eso son "
            "{vc} m/min, y los fabricantes empiezan en {lo}. Con menos filos giraría más deprisa.",
            f=top, n=n, vc=round(vc), lo=round(vc_all[0])))
    if material == "steel" and machine.kind == "router":
        s.notices.append(notice(
            "not_recommended", "warning",
            "Steel is not recommended on this router: the spindle is too fast for it and the frame gives way. If you try it: very shallow, "
            "with coolant and with spare tools.",
            "El acero no es recomendable en este router: el husillo gira demasiado para él y la estructura cede. Si lo intentas: muy poca "
            "profundidad, con refrigerante y con fresas de repuesto."))
    ap, power = _power(s, material, d, ap, ae, n, f, fz, vc, fixed, kind in OPENS)
    editable = {"rpm": turns(n, machine, vc_all, wide),
                "feed_mm_min": limits("feed_mm_min", f, top, n * fz_all[1] * gives_way * z * inner, n * fz_all[0] * z * inner),
                "plunge_mm_min": limits("plunge_mm_min", down, machine.plunge_max_mm_min, f)}
    if kind != "floor_finish":
        least = max(LEAST["ap_mm"], math.ceil(geometry.get("down_mm", 0.0) / PASSES * 100 - 1e-6) / 100)
        editable["ap_mm"] = limits("ap_mm", ap, tool.flute_length_mm or 3 * d, deepest, low=least)
    if kind in ("face", "rough", "floor_finish", "surface_finish"):
        editable["ae_mm"] = limits("ae_mm", ae, 0.95 * d, rules["pocket_stepover_xd"]["range"][1] * d)
    s.cite(*ends)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": down, "vc_m_min": round(vc, 1), "fz_mm": round(fz, 5), "ap_mm": ap,
            "ae_mm": ae, "strategy": "climb", "ramp_deg": rules["ramp"]["angle_deg"][machine.rigidity == "high"], "peck_mm": 0.0,
            "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(x, 5) for x in fz_all]},
            "formulas": s.formulas, "sources": s.sources, "power_w": power, "editable": editable, "notices": s.notices}


def _power(s: Sum, material, d, ap, ae, n, f, fz, vc, fixed, opens: bool) -> tuple:
    """(ap, W). The depth goes down until the widest cut of the operation fits in the spindle; one the person has fixed does not."""
    m = data()["materials"][material]
    if m["kc11_n_mm2"] is None:
        s.no_power()
        return ap, None

    def chip(width: float) -> tuple:
        width = min(max(width, 1e-3), d)
        h = 2 * width / d * fz / math.acos(1 - 2 * width / d)                          # mean thickness over the arc that cuts
        return h, m["kc11_n_mm2"] * h ** -m["mc"]
    widest, there = d if opens else ae, s.motor(n)
    limit = SHAFT * there
    most = ap * widest * f * chip(widest)[1] / 60000
    if most > limit and "ap_mm" not in fixed:
        less = max(LEAST["ap_mm"], math.floor(ap * limit / most * 100) / 100)
        s.limit("power")
        s.add("ap", "k·ap·Pmax/P", f"{SHAFT:g} × {ap:g} × {there:.0f} W / {most:.0f} W", less, "mm")
        ap, most = less, most * less / ap
    s.stalls(most, n, Text("Lower the depth of cut or the feed.", "Baja la profundidad de pasada o el avance."),
             Text(*(("At the full width of the tool, this cut", "A todo el ancho de la herramienta, este corte") if widest > ae + 1e-6
                    else ("This cut", "Este corte"))))
    h, kc = chip(ae)
    s.add("kc", "kc1.1·hm^−mc", f"{m['kc11_n_mm2']} × {h:.4f}^−{m['mc']:g}", kc, "N/mm²", m["kc_source"])
    p = s.add("P", "ap·ae·F·kc/60000", f"{ap:g} × {ae:g} × {f:g} × {kc:.0f} / 60000", ap * ae * f * kc / 60000, "W")
    s.add("Fc", "60·P/Vc", f"60 × {p:.1f} / {vc:.0f}", 60 * p / vc, "N")
    return ap, round(p, 1)


# ---------------------------------------------------------------------------------------------------- along the axis
def _tables(material: str, kind: str, tool: Tool) -> tuple:
    """(rows, whether they are of what the tool is made of) for drilling or spotting: the main one and its alternatives, those that have
    its diameter; if none has, the main one."""
    m = data()["materials"][material]
    of = m["drilling"] if kind == "drill" else m["chamfering"]["spot_drill"] or {}
    mine = "carbide" if tool.material == "carbide" else "hss"
    for name in dict.fromkeys((mine, "hss", "carbide")):
        row = of.get(name)
        if row and row["f_mm_rev"]:
            every = [r for r in (row, *row.get("alternatives", [])) if not r.get("high_performance")]     # no tool of ours is marked so
            return [r for r in every if at_diameter(r["f_mm_rev"], tool.d_mm)[2]] or [row], name == mine
    return [], False


def _axial(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    """With the first row that the spindle can keep up; if there is none, with the one that asks for least of what it gives: where the
    torque is the same at any speed, that of least torque, and not that of fewest watts. If several ask for about the same, the slowest.
    What the person changes does not change the row."""
    rows, own = _tables(material, kind, tool)
    if not rows:
        return None
    top = max(r["vc_m_min"][1] for r in rows)
    tried = [(_along(row, own, top, kind, tool, material, machine, geometry, {}), row) for row in rows]
    fits = [x for x in tried if all(n.code != "over_power" for n in x[0]["notices"])]
    if not fits:
        shares = [p["power_w"] / gives(machine, p["rpm"])[0] for p, _ in tried]
        fits = sorted((x for x, share in zip(tried, shares) if share <= TIE * min(shares)), key=lambda x: x[0]["rpm"])
    p, row = fits[0]
    return _along(row, own, top, kind, tool, material, machine, geometry, fixed) if fixed else p


def _along(row: dict, own: bool, fastest: float, kind, tool, material, machine, geometry, fixed) -> dict:
    """`fastest`: the highest cutting speed that anybody publishes for it, in this row or in another."""
    rules, d, z = data()["rules"], tool.d_mm, max(tool.flutes, 1)
    s, (lo, hi, inside), (vc_all, more) = Sum(machine), at_diameter(row["f_mm_rev"], d), _with_routers(
        row["vc_m_min"], material, tool, machine.kind, d)
    if not own:
        s.notices.append(notice("row_other_tool", "info", "No figures were found for exactly this tool: those of a similar one are used.",
                                "No se han encontrado cifras para esta herramienta exacta: se usan las de una parecida."))
    if not inside:
        s.notices.append(_not_that_wide(d))
    vc = start(row["vc_m_min"], machine)
    wanted, why = s.usual(material, tool, 1000 * vc / (math.pi * d), f"1000 × {vc:g} / (π × {d:g})")
    n = fixed.get("rpm") or s.spindle(wanted, why, d=d, published=vc_all)
    s.cite(row["source"], more)
    middle, stiff = (lo + hi) / 2, rules["rigidity"]["stability_factor_feed"][machine.rigidity]
    if geometry.get("alone") or hi <= lo:                                             # nothing guides it, or there is only one figure
        turn = s.add("f", "f₁", f"{lo:.4g}", lo, "mm/rev")
    else:
        turn = s.add("f", "max(f₀·kr, f₁)", f"max({middle:.4g} × {stiff:g}, {lo:.4g})", max(middle * stiff, lo), "mm/rev",
                     rules["rigidity"]["source"] if stiff < 1 else [])
    top = min(machine.plunge_max_mm_min, machine.feed_max_mm_min)
    if n * turn > top + 1e-6:
        s.limit("plunge_max")
        if "rpm" not in fixed:
            n = s.slower(top / turn, "Fmax/f", f"{top:g} / {turn:.4g}")
    m = data()["materials"][material]
    across = min(geometry.get("d_mm", d), d) if kind == "spot" else d                 # a dimple may be narrower than its tool
    cut = _Drilling(m, across, tool.tip_angle_deg or 118) if m["kc11_n_mm2"] else None
    if cut and "feed_mm_min" not in fixed:
        n, turn, top = _that_fits(s, cut, n, turn, top, lo, vc_all, d, "rpm" in fixed)
    f = fixed.get("feed_mm_min") or _feed(n * turn, top, n * z, lo / z, hi / z)
    turn = f / n
    if cut and geometry.get("whole_mm", across) > across:
        whole, least, most = geometry["whole_mm"], DIMPLE * geometry["drill_mm"], geometry["guide_mm"]
        asked = _Drilling(m, whole, tool.tip_angle_deg or 118).watts(n, turn)
        s.limit("power")
        s.add("d₁", "min(max(d₀·√(Pmax/P), k₁·D), k₂·D)",
              f"min(max({whole:.4g} × √({SHAFT * gives(machine, n)[0]:.4g} W / {asked:.0f} W), {least:.4g}), {most:.4g})", across, "mm")
    s.add("F", "n·f", f"{n:g} × {turn:.4g}", f, "mm/min")
    vc = s.surface_speed(d, n, [vc_all[0], max(vc_all[1], fastest)])
    power = None
    if cut:
        h, kc, there = cut.thickness(turn), cut.force(turn), vc * across / d
        s.motor(n)
        s.add("kc", "kc1.1·h^−mc", f"{m['kc11_n_mm2']} × {h:.4f}^−{m['mc']:g}", kc, "N/mm²", m["kc_source"])
        power = round(s.add("P", "f·Vc·D·kc/240", f"{turn:.4g} × {there:.0f} × {across:g} × {kc:.0f} / 240", cut.watts(n, turn), "W"), 1)
        s.stalls(power, n, *((Text("Lower the feed, or drill it first with a thinner drill.",
                                   "Baja el avance, o taládralo antes con una broca más fina."), Text("This cut", "Este corte"),
                              ANY_MILL) if kind == "drill" else (Text("Lower the feed.", "Baja el avance."),)))
    else:
        s.no_power()
    editable = {"rpm": turns(n, machine, vc_all, d),
                "feed_mm_min": limits("feed_mm_min", f, top, n * hi, n * lo)}
    peck = 0.0
    if kind == "drill":
        deep = geometry.get("depth_mm", 0.0)
        peck = _peck(s, material, d, deep)
        editable["peck_mm"] = {**limits("peck_mm", peck, max(deep, 5 * d), rules["peck"]["start_peck_depth_xd"] * d), "min": 0.0}
        peck = fixed.get("peck_mm", peck)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": f, "vc_m_min": round(vc, 1), "fz_mm": round(turn / z, 5), "ap_mm": 0.0,
            "ae_mm": 0.0, "strategy": "none", "ramp_deg": 0.0, "peck_mm": peck, "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(lo / z, 5), round(hi / z, 5)]}, "formulas": s.formulas,
            "sources": s.sources, "power_w": power, "editable": editable, "notices": s.notices}


def dimple(tool: Tool, material: str, machine: Machine, wide: float, drill: float) -> float:
    """The widest dimple, up to `wide`, that the spindle drives at the speed and the feed that are published: what it asks for goes with the
    square of the width. Never under what guides the `drill` that comes behind."""
    p = parameters("spot", tool, material, machine, geometry={"d_mm": wide})
    reaches = SHAFT * gives(machine, p["rpm"])[0] if p else 0.0
    if not p or not p["power_w"] or p["power_w"] <= reaches:
        return wide
    return min(wide, max(math.floor(20 * wide * math.sqrt(reaches / p["power_w"])) / 20, round(DIMPLE * drill, 3)))


class _Drilling:
    """What a drill asks for, by how fast it turns and how far it goes in each turn."""
    def __init__(self, material: dict, d: float, tip: float):
        self.kc11, self.mc, self.d, self.sine = material["kc11_n_mm2"], material["mc"], d, math.sin(math.radians(tip / 2))

    def thickness(self, turn: float) -> float:
        return turn / 2 * self.sine

    def force(self, turn: float) -> float:
        return self.kc11 * self.thickness(turn) ** -self.mc

    def watts(self, n: float, turn: float) -> float:
        return turn * (math.pi * self.d * n / 1000) * self.d * self.force(turn) / 240


def _that_fits(s: Sum, cut: _Drilling, n: float, turn: float, top: float, least: float, vc_all, d: float, turning: bool) -> tuple:
    """(n, mm/rev, feed it may not pass) that the spindle can drive: less feed, and never under what is published. Then, unless the speed is
    fixed (`turning`), slower, but only if its curve gives more torque there: among the speeds that are published and, if the spindle could
    not keep it up even so, under them. A thin chip rubs; a slow edge only takes longer."""
    there, asked = gives(s.machine, n)[0], cut.watts(n, turn)
    if asked <= SHAFT * there:
        return n, turn, top
    if turn > least or asked > there:
        s.limit("power")
    if turn > least:
        k = 1 / (1 - cut.mc)
        turn = s.add("f", "max(f·(k·Pmax/P)^x, f₁)", f"max({turn:.4g} × ({SHAFT:g} × {there:.0f} W / {asked:.0f} W)^{k:.3g}, {least:.4g})",
                     max(turn * (SHAFT * there / asked) ** k, least), "mm/rev")
        if turn > least:
            return n, turn, min(top, n * turn)

    def share(x: float) -> float:
        return cut.watts(x, turn) / gives(s.machine, x)[0]
    row = spindle_row(s.machine)
    if turning or row is None:                                                         # the same torque at any speed: nothing to gain
        return n, turn, top
    for low, enough, published in ((1000 * vc_all[0] / (math.pi * d), SHAFT, vc_all), (row["watts"][0][0], 1.0, None)):
        low = max(low, s.machine.rpm_min)                                              # under what is published, only if it must
        if share(n) <= enough or n <= low + 1:
            continue
        tries = [n - (n - low) * i / 50 for i in range(51)]
        x = next((x for x in tries if share(x) <= SHAFT), min(tries, key=share))
        if share(x) < 0.98 * share(n):
            s.limit("power")
            n = s.spindle(x, f"{n:g} → {x:.0f} (P/Pmax: {share(n):.2f} → {share(x):.2f})", formula="n₀ → n₁", d=d, published=published)
    return n, turn, top


def _peck(s: Sum, material: str, d: float, depth: float) -> float:
    """How deep each time before pulling the drill out; 0, in one go."""
    rule = data()["rules"]["peck"]
    if depth <= rule["start_peck_depth_xd"] * d + 1e-6:
        return 0.0
    group = {"al6061": "non_ferrous", "al7075": "non_ferrous", "brass": "non_ferrous", "cfrp": "composites"}.get(material, "mild_steel")
    if material != "steel" and group == "mild_steel":
        s.notices.append(notice(
            "peck_from_steel", "info",
            "How often to pull the drill out of this material was not found published: the most careful figure, that of steel, is used.",
            "No se ha encontrado publicado cada cuánto sacar la broca de este material: se usa la cifra más prudente, la del acero."))
    x = rule[group]["next_xd"][0]
    return round(s.add("peck", "x·D", f"{x:g} × {d:g}", x * d, "mm", rule[group]["source"]), 2)


def _tap(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    """None if nobody publishes a speed for it, or the spindle does not turn that slowly."""
    row = data()["materials"][material]["tapping"]["cutting"]
    wanted = row and 1000 * row["vc_m_min"][0] / (math.pi * tool.d_mm)
    if not row or wanted < machine.rpm_min:
        return None
    s, pitch, vc_all = Sum(machine), geometry["pitch_mm"], row["vc_m_min"]
    n = s.spindle(wanted, f"1000 × {vc_all[0]:g} / (π × {tool.d_mm:g})", row["source"], d=tool.d_mm, published=vc_all)
    top = min(machine.rpm_max, machine.plunge_max_mm_min / pitch)
    if n > top:
        s.limit("plunge_max")
        n = max(machine.rpm_min, _whole(top))
    editable = {"rpm": limits("rpm", n, top, 1000 * vc_all[1] / (math.pi * tool.d_mm), low=machine.rpm_min)}
    n = fixed.get("rpm", n)
    f = round(s.add("F", "n·p", f"{n:g} × {pitch:g}", n * pitch, "mm/min"), 3)
    vc = s.surface_speed(tool.d_mm, n, vc_all)
    s.no_power(*NO_POWER)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": f, "vc_m_min": round(vc, 1), "fz_mm": 0.0, "ap_mm": 0.0, "ae_mm": 0.0,
            "strategy": "none", "ramp_deg": 0.0, "peck_mm": 0.0, "limited_by": s.limited, "ranges": {"vc_m_min": list(vc_all)},
            "formulas": s.formulas,
            "sources": s.sources, "power_w": None, "editable": editable, "notices": s.notices}


def _ream(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    """One speed and one feed for each range of diameters. None if nobody publishes it, or the spindle does not turn that slowly."""
    d, z = tool.d_mm, max(tool.flutes, 1)
    row = data()["materials"][material]["reaming"]["carbide" if tool.material == "carbide" else "hss_e"]
    if not row or 1000 * row["vc_m_min"][0] / (math.pi * d) < machine.rpm_min:
        return None
    s, vc_all, table = Sum(machine), row["vc_m_min"], row["f_mm_rev"]
    turn = next((x["f"] for x in table if d <= x["to_mm"]), table[-1]["f"])
    if d > table[-1]["to_mm"]:
        s.notices.append(_not_that_wide(d))
    n = fixed.get("rpm") or s.spindle(1000 * vc_all[0] / (math.pi * d), f"1000 × {vc_all[0]:g} / (π × {d:g})", row["source"], d=d,
                                      published=vc_all)
    top = min(machine.plunge_max_mm_min, machine.feed_max_mm_min)
    if n * turn > top + 1e-6:
        s.limit("plunge_max")
        if "rpm" not in fixed:
            n = s.slower(top / turn, "Fmax/f", f"{top:g} / {turn:g}")
    f = fixed.get("feed_mm_min") or _feed(n * turn, top, n * z, turn / z, turn / z)
    s.add("F", "n·f", f"{n:g} × {turn:g}", f, "mm/min", row["source"])
    vc = s.surface_speed(d, n, vc_all)
    s.no_power(*NO_POWER)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": f, "vc_m_min": round(vc, 1), "fz_mm": round(f / n / z, 5),
            "ap_mm": 0.0, "ae_mm": 0.0, "strategy": "none", "ramp_deg": 0.0, "peck_mm": 0.0, "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(turn / z, 5)] * 2}, "formulas": s.formulas,
            "sources": s.sources, "power_w": None, "notices": s.notices,
            "editable": {"rpm": turns(n, machine, vc_all, d), "feed_mm_min": limits("feed_mm_min", f, top, n * turn, n * turn)}}


def _bevel(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    rules, d, z = data()["rules"], tool.d_mm, max(tool.flutes, 1)
    rows = [r for r in data()["materials"][material]["chamfering"]["mill"] if r["fz_mm"] and (r["vc_m_min"] or r.get("rpm"))]
    if not rows:
        return None
    row = min(rows, key=lambda r: (not at_diameter(r["fz_mm"], d)[2], r["tool"] == "v_bit"))
    s, (lo, hi, inside), chart = Sum(machine), at_diameter(row["fz_mm"], d), hobby(material)
    if not inside:
        s.notices.append(_not_that_wide(d))
    own = row["vc_m_min"] or [math.pi * d * x / 1000 for x in _turns(row)]
    vc, (vc_all, more) = start(own, machine), _with_routers(own, material, tool, machine.kind, d)
    wanted, why = s.usual(material, tool, 1000 * vc / (math.pi * d), f"1000 × {vc:.4g} / (π × {d:g})")
    n = fixed.get("rpm") or s.spindle(wanted, why, d=d, published=vc_all)
    s.cite(row["source"], more)
    fz = s.add("fz", "fz₁", f"{lo:.4g}", lo, "mm")
    if n * fz * z > machine.feed_max_mm_min:
        s.limit("feed_max")
    f = fixed.get("feed_mm_min") or _feed(n * fz * z, machine.feed_max_mm_min, n * z, lo, hi)
    fz = f / n / z
    s.add("F", "n·fz·z", f"{n:g} × {fz:.4g} × {z}", f, "mm/min")
    vc = s.surface_speed(d, n, vc_all)
    down = max(1.0, math.floor(min(f * chart["plunge_mm_min"] / chart["feed_mm_min"], machine.plunge_max_mm_min)))
    down = fixed.get("plunge_mm_min", down)
    s.cite(chart["source"])
    s.no_power(*NO_POWER)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": down, "vc_m_min": round(vc, 1), "fz_mm": round(fz, 5),
            "ap_mm": geometry.get("ap_mm", 0.0), "ae_mm": geometry.get("ae_mm", 0.0), "strategy": "climb",
            "ramp_deg": rules["ramp"]["angle_deg"][0], "peck_mm": 0.0, "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(lo, 5), round(hi, 5)]},
            "formulas": s.formulas, "sources": s.sources, "power_w": None, "notices": s.notices,
            "editable": {"rpm": turns(n, machine, vc_all, d),
                         "feed_mm_min": limits("feed_mm_min", f, machine.feed_max_mm_min, n * hi * z, n * lo * z),
                         "plunge_mm_min": limits("plunge_mm_min", down, machine.plunge_max_mm_min, f)}}
