"""Speeds, feeds and depths of one operation: `parameters(kind, tool, material, machine, mode, geometry, overrides) -> dict | None`.

Every cutting figure comes from data/cutting_data.json (docs/machining/cutting-data.md). What the stiffness of the machine and the overhang
of the tool take off never leaves the speed nor the chip under the least that is published: an edge that takes less rubs, heats and welds
the metal to itself. The rest of it is taken off the depth and the width. Only the machine (its spindle, its feeds) puts a proposed value
out of what is published, and then `limited_by` says which limit. The dict has the names of `Operation`, and each step of the sum in
`formulas`: kL is what the overhang takes off, kr the stiffness, kp the depth, kh what a thin chip gives back, kf what the feed could not
give and the depth does; a ₀ is what the table says and a ₁ the least that is published.
None: nobody publishes figures for that (drilling MDF), or the machine cannot do it (reaming at 10 000 rpm).

What is ours and not of a source: `SHAFT`, `SCALLOP`, `NEAR`, `DEEP`, `RUBS`, and where to begin inside a published range (`start`)."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path

from ..comun.demostracion import Fallo, PeticionMala
from .model import Machine, Notice, Text, Tool

SHAFT = 0.7             # of the power on the label that is counted on at the tool
SCALLOP = {"final": 0.01, "fast": 0.05}     # mm of ridge a ball nose leaves between two rows
NEAR = 0.10             # a diameter this much out of a published range is taken as its end
DEEP = 1.0              # x D: no finishing pass goes deeper, whatever the makers say of theirs
RUBS = 1.1              # from this many times the published cutting speed on, it is said
MILLS = ("face", "rough", "floor_finish", "contour_finish", "surface_finish", "bore", "cutout")
OPENS = ("face", "rough", "cutout", "bore")             # they open their way at full width: the figures are those of a slot
NAMES = {"flat": ("end_mill", "any"), "o_flute": ("single_flute", "any"), "ball": ("ball_nose",),
         "face_mill": ("face_mill_insert", "surfacing_bit")}
STEP = {"rpm": 100, "feed_mm_min": 10, "plunge_mm_min": 10, "ap_mm": 0.05, "ae_mm": 0.1, "peck_mm": 0.5}
LEAST = {"feed_mm_min": 5, "plunge_mm_min": 5, "ap_mm": 0.02, "ae_mm": 0.05, "peck_mm": 0.2}
NAME = {"rpm": ("Spindle speed", "Giro del husillo"), "feed_mm_min": ("Feed", "Avance"),
        "plunge_mm_min": ("Plunge feed", "Avance de bajada"), "ap_mm": ("Depth of cut", "Profundidad de pasada"),
        "ae_mm": ("Width of cut", "Ancho de pasada"), "peck_mm": ("Peck", "Picada"),
        "leave_side_mm": ("Left on the walls", "Material que se deja en las paredes"),
        "leave_floor_mm": ("Left on the floor", "Material que se deja en el suelo")}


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


def notice(code: str, level: str, en: str, es: str, at=None, **v) -> Notice:
    return Notice(code, level, text(en, es, **v), at)


def fail(code: str, en: str, es: str, **v) -> Fallo:
    """With both languages, as `part.fail`, but without loading CadQuery."""
    t = text(en, es, **v)
    e = (PeticionMala if code == "peticion_mala" else Fallo)(code, t.es)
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
    return bool(row["fz_mm"]) and row["fz_mm"][0]["range"][0] > 0 and bool(row["vc_m_min"] or row.get("rpm"))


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
    if not own or row["tool"] not in NAMES[tool.kind] or not _flutes(row, tool):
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
        for v in (math.floor(value / step + 1e-6) * step, math.ceil(value / step - 1e-6) * step):
            v = round(v, 3)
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
    "ae_mm" that are given (what the pass before left), "pitch_mm" of a thread. `overrides`: {name of `editable`: value}; one that cannot be
    is a PeticionMala."""
    of = _mill if kind in MILLS else {"spot": _axial, "drill": _axial, "ream": _ream, "tap": _tap, "chamfer": _bevel}[kind]
    own = of(kind, tool, material, machine, mode, geometry or {}, {})
    if own is None or not overrides:
        return own
    fixed = checked(overrides, own["editable"])
    out = of(kind, tool, material, machine, mode, geometry or {}, fixed)
    return {**out, "editable": own["editable"], "limited_by": ["override"], "notices": out["notices"] + dangers(fixed, own["editable"])}


def checked(overrides: dict, editable: dict) -> dict:
    for name, v in overrides.items():
        if name not in editable:
            raise fail("peticion_mala", "One of the values changed is not of this step.",
                       "Uno de los valores cambiados no es de este paso.")
        e, (en, es) = editable[name], NAME[name]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise fail("peticion_mala", en + ": a number is needed.", es + ": hace falta un número.")
        if not e["min"] - 1e-9 <= v <= e["max"] + 1e-9:
            raise fail("peticion_mala", en + ": from {lo} to {hi}.", es + ": de {lo} a {hi}.", lo=e["min"], hi=e["max"])
    return dict(overrides)


def dangers(fixed: dict, editable: dict) -> list:
    out = []
    for name, v in fixed.items():
        e, (en, es) = editable[name], NAME[name]
        if e["danger_above"] is not None and v > e["danger_above"] + 1e-9:
            out.append(notice("dangerous_value", "warning", en + ": {v} is over what is published ({lim}). The tool may break.",
                              es + ": {v} pasa de lo publicado ({lim}). La herramienta puede romperse.", v=v, lim=e["danger_above"]))
        elif e["danger_below"] is not None and v < e["danger_below"] - 1e-9:
            out.append(notice("dangerous_value", "warning",
                              en + ": {v} is under what is published ({lim}). The edge rubs and heats instead of cutting.",
                              es + ": {v} no llega a lo publicado ({lim}). El filo roza y calienta en vez de cortar.",
                              v=v, lim=e["danger_below"]))
    return out


def limits(name: str, value: float, high: float, above: float | None = None, below: float | None = None,
           low: float | None = None) -> dict:
    """An entry of `editable`. A danger mark never falls on the value we give, nor out of what can be chosen."""
    low, high = min(LEAST.get(name, 0.0) if low is None else low, value), max(high, value)
    above, below = None if above is None else max(above, value), None if below is None else min(below, value)
    return {"min": round(low, 4), "max": round(high, 4), "step": STEP.get(name, 0.05), "calculated": round(value, 4),
            "danger_above": math.ceil(above * 1e4 - 1e-6) / 1e4 if above is not None and above < high else None,
            "danger_below": math.floor(below * 1e4 + 1e-6) / 1e4 if below is not None and below > low else None}


def _depth(s: Sum, kind, tool, material, mode, row, geometry, fixed) -> tuple:
    """(ap, the deepest that is published for this case)."""
    d, machine, chart = tool.d_mm, s.machine, hobby(material)
    if kind in ("surface_finish", "floor_finish"):                                  # what the roughing left: not a choice
        ap = geometry.get("ap_mm", data()["rules"]["finishing_allowance_mm"]["range"][1])
        return ap, ap
    pair = [x * d for x in row["ap_xd"]] if row["ap_xd"] else row.get("ap_mm") or [0.5 * d, 0.5 * d]
    ap, deepest, source = start(pair, machine, mode), pair[1], row["source"]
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
    row, said = pick(material, tool, machine.kind, "face" if tool.kind == "face_mill" else "slot" if kind in OPENS else "finish")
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
    stiff = 1.0 if mine else rules["rigidity"]["stability_factor_feed"][machine.rigidity]
    parts = [("fz₀", start((lo, hi), machine)), ("kr", stiff), ("kL", long["fz"]), ("kp", _deep(row, ap / d))]
    if machine.rigidity != "low" and row["use"] != "finish" and ae < d / 2:
        parts.append(("kh", max(1.0, thinning(d, ae) / thinning(d, max((row["ae_xd"] or [0.5])[0] * d, 1e-3)))))
        s.cite(rules["chip_thinning"]["source"])
    asked, used = min(math.prod(p[1] for p in parts), hi), [p for p in parts if p[0] == "fz₀" or abs(p[1] - 1) > 1e-9]
    least = lo * parts[3][1]                                                          # deeper, the makers themselves publish less
    formula, numbers, fz = " · ".join(p[0] for p in used), " × ".join(f"{p[1]:.4g}" for p in used), max(asked, least)
    if fz > asked + 1e-9:
        formula, numbers = f"max({formula}, fz₁)", f"max({numbers}, {least:.4g})"
    s.add("fz", formula, numbers, fz, "mm")
    if fz > asked + 1e-9 and kind not in ("floor_finish", "surface_finish") and "ap_mm" not in fixed:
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
    if material == "steel" and machine.kind == "router":
        s.notices.append(notice(
            "not_recommended", "warning",
            "Steel is not recommended on this router: the spindle is too fast for it and the frame gives way. If you try it: very shallow, "
            "with coolant and with spare tools.",
            "El acero no es recomendable en este router: el husillo gira demasiado para él y la estructura cede. Si lo intentas: muy poca "
            "profundidad, con refrigerante y con fresas de repuesto."))
    ap, power = _power(s, material, d, ap, ae, f, fz, vc, fixed, kind in OPENS)
    editable = {"rpm": limits("rpm", n, machine.rpm_max, 1000 * vc_all[1] / (math.pi * wide), low=machine.rpm_min),
                "feed_mm_min": limits("feed_mm_min", f, top, n * fz_all[1] * z * inner, n * fz_all[0] * z * inner),
                "plunge_mm_min": limits("plunge_mm_min", down, machine.plunge_max_mm_min, f)}
    if kind not in ("floor_finish", "surface_finish"):
        editable["ap_mm"] = limits("ap_mm", ap, tool.flute_length_mm or 3 * d, deepest)
    if kind in ("face", "rough", "floor_finish", "surface_finish"):
        editable["ae_mm"] = limits("ae_mm", ae, 0.95 * d, rules["pocket_stepover_xd"]["range"][1] * d)
    s.cite(*ends)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": down, "vc_m_min": round(vc, 1), "fz_mm": round(fz, 5), "ap_mm": ap,
            "ae_mm": ae, "strategy": "climb", "ramp_deg": rules["ramp"]["angle_deg"][machine.rigidity == "high"], "peck_mm": 0.0,
            "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(x, 5) for x in fz_all]},
            "formulas": s.formulas, "sources": s.sources, "power_w": power, "editable": editable, "notices": s.notices}


def _power(s: Sum, material, d, ap, ae, f, fz, vc, fixed, opens: bool) -> tuple:
    """(ap, W). The depth goes down until the widest cut of the operation fits in the spindle; one the person has fixed does not."""
    m, machine = data()["materials"][material], s.machine
    if m["kc11_n_mm2"] is None:
        s.notices.append(notice("no_power_data", "info",
                                "No cutting force is published for this material: the power it takes is not calculated.",
                                "No hay fuerza de corte publicada para este material: no se calcula la potencia que pide."))
        return ap, None

    def chip(width: float) -> tuple:
        width = min(max(width, 1e-3), d)
        h = 2 * width / d * fz / math.acos(1 - 2 * width / d)                          # mean thickness over the arc that cuts
        return h, m["kc11_n_mm2"] * h ** -m["mc"]
    widest, limit = d if opens else ae, SHAFT * machine.spindle_w
    most = ap * widest * f * chip(widest)[1] / 60000
    if most > limit and "ap_mm" in fixed:
        s.notices.append(notice("over_power", "warning", "This cut asks for {p} W and about {l} W reach the tool: the spindle may stall.",
                                "Este corte pide {p} W y a la herramienta llegan unos {l} W: el husillo se puede parar.",
                                p=round(most), l=round(limit)))
    elif most > limit:
        ap = max(LEAST["ap_mm"], math.floor(ap * limit / most * 100) / 100)
        s.limit("power")
        s.add("ap", "ap·Pmax/P", f"{SHAFT:g} × {machine.spindle_w:g} W / {most:.0f} W", ap, "mm")
    h, kc = chip(ae)
    s.add("kc", "kc1.1·hm^−mc", f"{m['kc11_n_mm2']} × {h:.4f}^−{m['mc']:g}", kc, "N/mm²", m["kc_source"])
    p = s.add("P", "ap·ae·F·kc/60000", f"{ap:g} × {ae:g} × {f:g} × {kc:.0f} / 60000", ap * ae * f * kc / 60000, "W")
    s.add("Fc", "60·P/Vc", f"60 × {p:.1f} / {vc:.0f}", 60 * p / vc, "N")
    return ap, round(p, 1)


# ---------------------------------------------------------------------------------------------------- along the axis
def _table(material: str, kind: str, tool: Tool) -> tuple:
    """(row, whether it is of what the tool is made of) for drilling or spotting: the main one or, if the diameter is not in it, an
    alternative that has it."""
    m = data()["materials"][material]
    of = m["drilling"] if kind == "drill" else m["chamfering"]["spot_drill"] or {}
    mine = "carbide" if tool.material == "carbide" else "hss"
    for name in dict.fromkeys((mine, "hss", "carbide")):
        row = of.get(name)
        if row and row["f_mm_rev"]:
            every = (row, *row.get("alternatives", []))
            return next((r for r in every if at_diameter(r["f_mm_rev"], tool.d_mm)[2]), row), name == mine
    return None, False


def _axial(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    rules, d, z = data()["rules"], tool.d_mm, max(tool.flutes, 1)
    row, own = _table(material, kind, tool)
    if row is None:
        return None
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
    f = fixed.get("feed_mm_min") or _feed(n * turn, top, n * z, lo / z, hi / z)
    turn = f / n
    s.add("F", "n·f", f"{n:g} × {turn:.4g}", f, "mm/min")
    vc = s.surface_speed(d, n, vc_all)
    power, m = None, data()["materials"][material]
    if kind == "drill" and m["kc11_n_mm2"]:
        h = turn / 2 * math.sin(math.radians((tool.tip_angle_deg or 118) / 2))
        kc = m["kc11_n_mm2"] * h ** -m["mc"]
        s.add("kc", "kc1.1·h^−mc", f"{m['kc11_n_mm2']} × {h:.4f}^−{m['mc']:g}", kc, "N/mm²", m["kc_source"])
        power = round(s.add("P", "f·Vc·D·kc/240", f"{turn:.4g} × {vc:.0f} × {d:g} × {kc:.0f} / 240", turn * vc * d * kc / 240, "W"), 1)
    editable = {"rpm": limits("rpm", n, machine.rpm_max, 1000 * vc_all[1] / (math.pi * d), low=machine.rpm_min),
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


def _slow(tool: Tool, material: str, machine: Machine) -> tuple | None:
    """(rpm wanted, row) at the cutting speed of a tap. None if there is none or the spindle does not turn that slowly."""
    row = data()["materials"][material]["tapping"]["cutting"]
    n = row and 1000 * row["vc_m_min"][0] / (math.pi * tool.d_mm)
    return (n, row) if row and n >= machine.rpm_min else None


def _tap(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    found = _slow(tool, material, machine)
    if found is None:
        return None
    (wanted, row), s, pitch, vc_all = found, Sum(machine), geometry["pitch_mm"], found[1]["vc_m_min"]
    n = s.spindle(wanted, f"1000 × {vc_all[0]:g} / (π × {tool.d_mm:g})", row["source"], d=tool.d_mm, published=vc_all)
    top = min(machine.rpm_max, machine.plunge_max_mm_min / pitch)
    if n > top:
        s.limit("plunge_max")
        n = max(machine.rpm_min, _whole(top))
    editable = {"rpm": limits("rpm", n, top, 1000 * vc_all[1] / (math.pi * tool.d_mm), low=machine.rpm_min)}
    n = fixed.get("rpm", n)
    f = round(s.add("F", "n·p", f"{n:g} × {pitch:g}", n * pitch, "mm/min"), 3)
    vc = s.surface_speed(tool.d_mm, n, vc_all)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": f, "vc_m_min": round(vc, 1), "fz_mm": 0.0, "ap_mm": 0.0, "ae_mm": 0.0,
            "strategy": "none", "ramp_deg": 0.0, "peck_mm": 0.0, "limited_by": s.limited, "ranges": {"vc_m_min": list(vc_all)},
            "formulas": s.formulas,
            "sources": s.sources, "power_w": None, "editable": editable, "notices": s.notices}


def _ream(kind, tool, material, machine, mode, geometry, fixed) -> dict | None:
    """No source we have read gives figures for reaming: the most careful ones there are for a tool that goes in along its axis."""
    found, (table, _) = _slow(tool, material, machine), _table(material, "drill", tool)
    if found is None or table is None:
        return None
    wanted, row = found
    s = Sum(machine, [notice(
        "no_reaming_data", "warning",
        "No published figures for reaming were found: these are the speed of a tap and the lowest feed of a drill. Look up those of the "
        "maker of your reamer.",
        "No se han encontrado cifras publicadas para escariar: estas son la velocidad de un macho y el avance más bajo de una broca. Busca "
        "las del fabricante de tu escariador.")])
    n = fixed.get("rpm") or s.spindle(wanted, f"1000 × {row['vc_m_min'][0]:g} / (π × {tool.d_mm:g})", row["source"])
    turn, most, _ = at_diameter(table["f_mm_rev"], tool.d_mm)
    f = fixed.get("feed_mm_min", max(1.0, math.floor(min(n * turn, machine.plunge_max_mm_min))))
    s.add("F", "n·f", f"{n:g} × {turn:.4g}", f, "mm/min", table["source"])
    vc = s.surface_speed(tool.d_mm, n, None)
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": f, "vc_m_min": round(vc, 1), "fz_mm": round(f / n / max(tool.flutes, 1), 5),
            "ap_mm": 0.0, "ae_mm": 0.0, "strategy": "none", "ramp_deg": 0.0, "peck_mm": 0.0, "limited_by": s.limited, "ranges": {},
            "formulas": s.formulas,
            "sources": s.sources, "power_w": None, "notices": s.notices,
            "editable": {"rpm": limits("rpm", n, machine.rpm_max, n, low=machine.rpm_min),
                         "feed_mm_min": limits("feed_mm_min", f, machine.plunge_max_mm_min, n * most)}}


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
    return {"rpm": n, "feed_mm_min": f, "plunge_mm_min": down, "vc_m_min": round(vc, 1), "fz_mm": round(fz, 5),
            "ap_mm": geometry.get("ap_mm", 0.0), "ae_mm": geometry.get("ae_mm", 0.0), "strategy": "climb",
            "ramp_deg": rules["ramp"]["angle_deg"][0], "peck_mm": 0.0, "limited_by": s.limited,
            "ranges": {"vc_m_min": [round(x, 1) for x in vc_all], "fz_mm": [round(lo, 5), round(hi, 5)]},
            "formulas": s.formulas, "sources": s.sources, "power_w": None, "notices": s.notices,
            "editable": {"rpm": limits("rpm", n, machine.rpm_max, 1000 * vc_all[1] / (math.pi * d), low=machine.rpm_min),
                         "feed_mm_min": limits("feed_mm_min", f, machine.feed_max_mm_min, n * hi * z, n * lo * z),
                         "plunge_mm_min": limits("plunge_mm_min", down, machine.plunge_max_mm_min, f)}}
