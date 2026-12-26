"""Draws a board of the library out of its open hardware files, KiCad 7:

    python build_board.py ID FOLDER [--firmware FILE] [--mcu FILE] [--limits FILE]

`FOLDER` has the `.kicad_pcb` and its `.kicad_sch`, which do not go into the repository; what comes out, `ID.json`, does, with the notice of
its licence. `--firmware`: the `moteus_hw.cc` of the same commit: every pin it names is looked up on the board, and one that does not match
stops this. `--mcu`: `STM32G474C(B-C-E)Ux.xml` of ST (STM32_open_pin_data), with what else each pin can be; each pin has to be where the
board has it. `--limits`: a JSON with the pins that take 5 V, read in the datasheet (DS12288, tables 12 and 17), with the page of each one; without it, null.

Out of the files: outline, holes, where each part is, its value and its package, the pins of the connectors and the lines between the chips.
By hand, below: what the files do not say (what each line is for, and the figures of the maker, each with its source)."""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).parent
TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')

# footprint → (package, height). Length and width are those of its drawing (F.Fab); the height is the usual one of the package.
PACKAGES = {
    "R_0402_1005Metric": ("R0402", 0.35), "R_0603_1608Metric": ("R0603", 0.45), "R_0805_2012Metric": ("R0805", 0.5),
    "R_1206_3216Metric": ("R1206", 0.6), "C_0402_1005Metric": ("C0402", 0.5), "C_0603_1608Metric": ("C0603", 0.8),
    "C_0805_2012Metric": ("C0805", 1.25), "C_1206_3216Metric": ("C1206", 1.6), "LED_0603_1608Metric": ("LED0603", 0.6),
    "LED_1210_3225Metric": ("LED1210", 1.8), "TSON Advance_TOS": ("TSON-8", 0.85), "RTA0040B": ("QFN-40", 0.75),
    "UFQFPN-48_7X7X0P55MM": ("QFN-48", 0.55), "SOD-523_STM": ("SOD-523", 0.6), "SOT-23-5": ("SOT-23-5", 1.1),
    "SOT23-6L_STM": ("SOT-23-6", 1.1), "D_SMB": ("SMB", 2.3), "D_SMC": ("SMC", 2.3), "TO-277A": ("TO-277A", 1.1),
    "IND_4018-WE-LQS_WRE": ("L4018", 1.8), "21-0487A_MXM": ("DFN-8", 0.75), "TSSOP14_OSM": ("TSSOP-14", 1.1),
    "SOIC-8_3.9x4.9mm_P1.27mm": ("SOIC-8", 1.6), "DSE0006A": ("DFN-6", 0.75), "TLP3317": ("SMD-4", 1.4),
    "WSL2512_SHUNT": ("R2512", 0.65), "TRANS_PSMN3R7-100BSEJ": ("D2PAK", 4.5), "SOP50P490X110-10N": ("MSOP-10", 1.1),
    "SOT-89-3": ("SOT-89", 1.5), "SW_G-107-0513": ("SLIDE-SWITCH", 10.0)}
# The body of those whose drawing says nothing, or takes in more than the body: along X and along Y of its footprint.
BODY = {"DSE0006A": (1.5, 1.5), "TLP3317": (2.0, 1.45), "WSL2512_SHUNT": (6.35, 3.2), "TRANS_PSMN3R7-100BSEJ": (15.3, 10.0),
        "TO-277A": (4.6, 6.5), "SOP50P490X110-10N": (3.0, 3.0), "SW_G-107-0513": (12.8, 7.7)}
NO_PART = ("NetTie", "TestPoint", "MOUNT", "PinHeader", "POWER_", "JST_", "AMASS", "XT30", "USB4110", "B6B-ZR")
TYPES = {"input": "in", "output": "out", "bidirectional": "bidir", "tri_state": "bidir", "passive": "passive", "free": "passive",
         "unspecified": "passive", "power_in": "power_in", "power_out": "power_out", "open_collector": "open_drain",
         "open_emitter": "open_drain", "no_connect": "not_connected"}
# family → how far its mouth is from the origin of its footprint, along its own Y, and how high the contacts are over the board. `up`: the plug goes in
# from above, what is high is the mouth, and the last figure, how far the contacts are from the middle of the pads. From the sheets of JST (PH, ZH and GH),
# Amass (XT90PW-M 2026V0E and XT30UPB30-F) and GCT (USB4110 rev. B4); what they do not give (how high the contacts are in those that lie down, but for
# the USB, and where they are in the two of JST that stand up), measured on their drawings.
MOUTHS = {
    "S3B-PH-SM4": ("JST-PH", -7.25, 3.2), "S6B-ZR-SM4A": ("JST-ZH", 5.55, 2.45), "SM07B-GHS": ("JST-GH", 2.45, 1.3),
    "XT30PW-M": ("XT30", -2.95, 2.55), "XT90PW-M": ("XT90", 15.2, 5.2), "USB4110": ("usb-c", 3.99, 1.6),
    "XT30UPB-F": ("XT30", "up", 9.4), "B4B-PH-SM4": ("JST-PH", "up", 6.6, -2.85), "B6B-ZR-SM4": ("JST-ZH", "up", 5.0, -2.4),
    "PinHeader": ("pads", "up", 0.0), "POWER_M2.5": ("pads", "up", 0.0)}


def parse(text: str) -> list:
    stack: list = [[]]
    for m in TOKEN.finditer(text):
        t = m.group()
        if t == "(":
            stack.append([])
        elif t == ")":
            last = stack.pop()
            stack[-1].append(last)
        else:
            stack[-1].append(t[1:-1] if t[0] == '"' else t)
    return stack[0][0]


def every(x: list, key: str) -> list:
    return [y for y in x if isinstance(y, list) and y and y[0] == key]


def first(x: list, key: str, default=None):
    found = every(x, key)
    return found[0] if found else default


def xy(x: list) -> tuple:
    return float(x[1]), float(x[2])


class Board:
    def __init__(self, folder: Path):
        file, = folder.glob("*.kicad_pcb")
        self.pcb = parse(file.read_text(encoding="utf-8"))
        self.not_fitted = set()
        for sheet in folder.glob("*.kicad_sch"):
            for s in every(parse(sheet.read_text(encoding="utf-8")), "symbol"):
                if first(s, "dnp", ["", "no"])[1] == "yes":
                    self.not_fitted |= {p[2] for p in every(s, "property") if p[1] == "Reference"}
        edges = [x for k in ("gr_line", "gr_arc") for x in every(self.pcb, k) if first(x, "layer")[1] == "Edge.Cuts"]
        ends = [xy(first(e, k)) for e in edges for k in ("start", "end")]
        self.centre = tuple((min(p[i] for p in ends) + max(p[i] for p in ends)) / 2 for i in (0, 1))
        self.outline = self._outline(edges)
        self.parts = {}
        for f in every(self.pcb, "footprint"):
            texts = {t[1]: t[2] for t in every(f, "fp_text")}
            ref = texts.get("reference", "?")
            self.parts[ref if ref not in self.parts else f"{ref}#{len(self.parts)}"] = (f, texts.get("value", ""))

    def to_board(self, p) -> tuple:
        return p[0] - self.centre[0], self.centre[1] - p[1]

    def _outline(self, edges: list) -> list:
        """The edges, one after another, with their arcs in chords of 15 degrees."""
        def chords(e):
            a, b = xy(first(e, "start")), xy(first(e, "end"))
            if e[0] == "gr_line":
                return [a, b]
            m = xy(first(e, "mid"))
            d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
            sq = [p[0] ** 2 + p[1] ** 2 for p in (a, m, b)]
            c = ((sq[0] * (m[1] - b[1]) + sq[1] * (b[1] - a[1]) + sq[2] * (a[1] - m[1])) / d,
                 (sq[0] * (b[0] - m[0]) + sq[1] * (a[0] - b[0]) + sq[2] * (m[0] - a[0])) / d)
            at = [math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, m, b)]
            turn = (at[2] - at[0]) % math.tau
            if (at[1] - at[0]) % math.tau > turn:
                turn -= math.tau
            n, r = max(2, math.ceil(abs(turn) / math.radians(15))), math.dist(a, c)
            return [a] + [(c[0] + r * math.cos(at[0] + turn * i / n), c[1] + r * math.sin(at[0] + turn * i / n)) for i in range(1, n)] + [b]
        left = [chords(e) for e in edges]
        path = left.pop(0)
        while left:
            near = min(left, key=lambda c: min(math.dist(path[-1], c[0]), math.dist(path[-1], c[-1])))
            left.remove(near)
            path += (near if math.dist(path[-1], near[0]) <= math.dist(path[-1], near[-1]) else near[::-1])[1:]
        points = [self.to_board(p) for p in path[:-1]]
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
        return points if area > 0 else points[::-1]                 # seen from the top, against the clock

    def place(self, ref: str) -> tuple:
        """(x, y, turn against the clock seen from the top) of its footprint."""
        at = first(self.parts[ref][0], "at")
        return (*self.to_board(xy(at)), float(at[3]) % 360 if len(at) > 3 else 0.0)

    def turned(self, ref: str, local) -> tuple:
        """A point of its footprint, on the board. KiCad has already mirrored those of the bottom."""
        x, y, turn = self.place(ref)
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        lx, ly = local[0], -local[1]
        return x + lx * c - ly * s, y + lx * s + ly * c

    def pads(self, ref: str) -> dict:
        out = {}
        for p in every(self.parts[ref][0], "pad"):
            net, drill = first(p, "net", ["", "", ""])[2], next((float(d) for d in first(p, "drill", ["", "0"])[1:] if d != "oval"), 0.0)
            if p[1] in out and out[p[1]]["drill"] >= drill:         # of a pad with its ring of small holes, the big one
                continue
            out[p[1]] = {"at": xy(first(p, "at")), "net": "" if net.startswith("unconnected-") else net, "drill": drill,
                         "name": first(p, "pinfunction", ["", ""])[1], "type": first(p, "pintype", ["", "passive"])[1]}
        return out


def rounded(x):
    """To a thousandth of a millimetre: only of what is drawn, since a current of 0.2 mA would come out as 0."""
    if isinstance(x, float):
        x = round(x, 3)
        return int(x) if x == int(x) else x
    if isinstance(x, (list, tuple)):
        return [rounded(v) for v in x]
    return {k: rounded(v) for k, v in x.items()} if isinstance(x, dict) else x


def placed(board: Board) -> list:
    out = []
    for ref, (f, value) in board.parts.items():
        name = f[1].split(":")[-1]
        if any(k in name for k in NO_PART) or ref in board.not_fitted or value == "DNP":
            continue
        package, height = PACKAGES[name]
        drawn = [xy(first(x, k)) for x in every(f, "fp_line") if first(x, "layer")[1].endswith(".Fab") for k in ("start", "end")]
        size = BODY.get(name) or tuple(max(p[i] for p in drawn) - min(p[i] for p in drawn) for i in (0, 1))
        x, y, turn = board.place(ref)
        out.append({"ref": ref, "package": package, "value": value.replace("_LQ", ""), "at": (x, y), "rotation": turn,
                    "side": "top" if first(f, "layer")[1] == "F.Cu" else "bottom", "size_mm": (*size, height)})
    return sorted(out, key=lambda p: (p["side"] != "top", re.sub(r"\d", "", p["ref"]), int(re.sub(r"\D", "", p["ref"]) or 0)))


def connector(board: Board, ref: str, ways: list) -> dict:
    name = board.parts[ref][0][1]
    family, mouth, high, *more = next(v for k, v in MOUTHS.items() if k in name)
    pads = board.pads(ref)
    ends = [board.turned(ref, (pads[w]["at"][0], pads[w]["at"][1] + sum(more))) for w in (ways[0], ways[-1])]
    middle = [(a + b) / 2 for a, b in zip(*ends)]
    long = math.dist(*ends)
    along = [(b - a) / long for a, b in zip(*ends)] if long else [1.0, 0.0]
    if mouth == "up":
        out, at = (0.0, 0.0, 1.0), (*middle, high)
    else:
        here = board.turned(ref, (sum(pads[w]["at"][0] for w in (ways[0], ways[-1])) / 2, mouth))
        x, y, _ = board.place(ref)
        origin = board.turned(ref, (0.0, 0.0))
        front = board.turned(ref, (0.0, math.copysign(1.0, mouth)))
        out, at = (front[0] - origin[0], front[1] - origin[1], 0.0), (*here, high)
    n = len(ways)
    if family == "usb-c":                                           # its 24 contacts, as the four lines they are
        long, at = n - 1.0, (*board.turned(ref, (0.0, mouth)), high)
    return {"id": ref, "family": family, "ways": n, "rows": 1, "at": at, "out": out, "along": (*along, 0.0), "pitch_mm": long / (n - 1) if n > 1 else 0.0}


def alternates(file: Path) -> dict:
    """pin → (its number, what else it can be)."""
    ns = {"m": "http://dummy.com"}
    return {p.get("Name").split("-")[0]: (p.get("Position"), [s.get("Name") for s in p.findall("m:Signal", ns) if s.get("Name") != "GPIO"])
            for p in ElementTree.parse(file).getroot().findall("m:Pin", ns)}


def build(ident: str, folder: Path, firmware: Path | None, mcu: Path | None, limits: Path | None) -> dict:
    from boards import ASLEEP, AWAKE, BOARDS, BREAKS, FT_C, FT_C_BREAKS, PULLED, STARTS_PULLED, of
    say = BOARDS[ident]
    board, lines, merged = Board(folder), say["lines"], say["merged"]
    can_be = alternates(mcu) if mcu else {}
    takes = {}
    for p in json.loads(limits.read_text(encoding="utf-8"))["pins"] if limits else ():
        if p["tolerant_5v"]["status"] == "source":
            takes[p["name"].split("-")[0]] = 5 if p["tolerant_5v"]["value"] else 3.6, p["page"], p.get("note")

    def line(net: str) -> dict:
        net = merged.get(net, net)
        return {"net": net, **lines.get(net, {})}

    pins, connectors = [], []
    for ref, ways in say["connectors"].items():
        pads = board.pads(ref)
        connectors.append(connector(board, ref, ways))
        for i, way in enumerate(ways, 1):
            ln = line(pads[way]["net"])
            pins.append({"id": f"{ref}.{i}", "name": ln.get("name") or ln["net"] or "NC", "function": ln.get("function", "gpio"),
                         "type": "not_connected" if not ln["net"] else "passive", "alternates": [], "level_v": ln.get("level_v"),
                         "max_v": None, "max_a": None, "role": ln.get("role"), "needed": False, "origin": "source", "source": "pcb",
                         "at": f"{ref}, pad {way}", **ln.get("pin", {}), **say["pins"].get(f"{ref}.{i}", {})})
            pin = pins[-1]
            came = {**ln.get("pin", {}).get("figures_from", {}), **say["pins"].get(pin["id"], {}).get("figures_from", {})}
            pin.pop("figures_from", None)
            if came := {k: v for k, v in came.items() if v["origin"] == "not_published" or pin[k] not in (None, [])}:
                pin["figures_from"] = came

    devices, by_name = [], {}
    for ref, (name, kind) in say["devices"].items():
        chip = []
        for number, p in board.pads(ref).items():
            ln = line(p["net"])
            plain = say["names"].get(f"{ref}.{p['name']}") or p["name"].split("-OSC")[0].split("-NRST")[0].split("-BOOT")[0] or number
            if any(q["name"] == plain for q in chip):
                plain = f"{plain}_{number}"
            ident_ = f"{ref}.{plain}"
            by_name[ident_] = p["net"]
            kindly = "not_connected" if not p["net"] else TYPES[p["type"]]
            if ln.get("function") == "ground":
                kindly = "power_in"
            pin = {"id": ident_, "name": plain, "function": ln.get("function", "gpio"), "type": kindly, "alternates": [],
                   "level_v": ln.get("level_v"), "max_v": None, "max_a": None, "role": ln.get("role"), "needed": False, "origin": "source",
                   "source": "pcb", "at": f"{ref}, pad {number}"}
            if kind == "mcu" and re.fullmatch(r"P[A-G]\d+", plain):
                pin["type"] = ln.get("mcu", "bidir") if p["net"] else "not_connected"
                pin["max_v"], page, note = takes.get(plain, (None, None, None))
                came = {}
                if page:
                    came["max_v"] = of("mcu", f"p. {page}, table 12; p. 84, table 17", note, AWAKE if pin["max_v"] == 5 else ASLEEP, "assumed" if note else "source")
                    pin["abs_max_v"], when = (FT_C_BREAKS, None) if plain in FT_C else BREAKS[pin["max_v"]]
                    came["abs_max_v"] = of("mcu", "p. 82, table 14", condition=when)
                    if plain in STARTS_PULLED:
                        for k, (volts, where, when) in PULLED.items():
                            pin[k], came[k] = volts, of("mcu", f"p. {page}, {where}" if k == "max_v" else where, note, when, "assumed" if note else "source")
                if can_be:
                    where, pin["alternates"] = can_be[plain]
                    if where != number:
                        raise SystemExit(f"{ident_}: pin {where} for ST and pad {number} on the board")
                    if pin["alternates"]:
                        came["alternates"] = of("mcu_pins", f"pin {number}")
                if came:
                    pin["figures_from"] = came
            pin.update(say["pins"].get(ident_, {}))
            chip.append(pin)
        devices.append({"id": ref, "name": name, "kind": kind, "pins": chip})

    joined: dict = {}
    for ref, ways in say["connectors"].items():
        pads = board.pads(ref)
        for i, way in enumerate(ways, 1):
            joined.setdefault(line(pads[way]["net"])["net"], []).append(f"{ref}.{i}")
    for d in devices:
        for p in d["pins"]:
            joined.setdefault(line(by_name[p["id"]])["net"], []).append(p["id"])
    for net, more in say["also"].items():
        joined[net] += more
    links = [{"id": lines[net]["id"], "function": lines[net]["function"], "level_v": lines[net].get("level_v"), "pins": ids}
             for net, ids in joined.items() if net in lines and len(ids) > 1 and "id" in lines[net]]
    links.sort(key=lambda k: list(x.get("id") for x in lines.values()).index(k["id"]))

    if firmware:
        cross(firmware, say["firmware"], by_name)
    holes = [{"at": board.place(r)[:2], "d_mm": board.pads(r)["1"]["drill"]} for r in board.parts if "MOUNT" in board.parts[r][0][1]]
    holes += [{"at": board.place(r)[:2], "d_mm": board.pads(r)["1"]["drill"]} for r in say["connectors"] if "POWER_M2.5" in board.parts[r][0][1]]
    return {
        "format": "talos-electronic-part/1", "id": ident, "name": say["name"], "maker": say["maker"], "kind": say["kind"],
        "summary": say["summary"], **{k: say[k] for k in ("summary_from", "conditions") if k in say}, "drawn": say["drawn"], "model": None,
        "board": rounded({"outline": board.outline, "thickness_mm": float(first(first(board.pcb, "general"), "thickness")[1]), "colour": say["colour"],
                  "holes": holes, "placed": placed(board)}),
        "shapes": [], "connectors": rounded(connectors), "pins": pins, "banks": say["banks"], "devices": devices, "links": links,
        **({"own_switches": say["own_switches"]} if "own_switches" in say else {}),
        "electrical": say["electrical"], "sources": say["sources"]}


def cross(file: Path, named: dict, nets: dict):
    """Each pin the firmware names, `result.drv8323_cs = PB_0`, has to be on the line of the board that is said to be its own."""
    text = re.sub(r"//.*", "", file.read_text(encoding="utf-8"))
    text = text[text.index("fv.family == 1 ||"):]                   # the pins of the c1 are those of this branch
    for name, net in named.items():
        pin = re.search(rf"result\.{name} = P([A-G])_(\d+)", text)
        found = nets.get(f"U3.P{pin[1]}{pin[2]}")
        if found != net:
            raise SystemExit(f"the firmware has {name} on P{pin[1]}{pin[2]}, which on the board is «{found}» and not «{net}»")
    print(f"{len(named)} pins of the firmware are where the board has them")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("id")
    a.add_argument("folder", type=Path)
    a.add_argument("--firmware", type=Path)
    a.add_argument("--mcu", type=Path)
    a.add_argument("--limits", type=Path)
    x = a.parse_args()
    made = build(x.id, x.folder, x.firmware, x.mcu, x.limits)
    (HERE / f"{x.id}.json").write_text(json.dumps(made, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{x.id}: {len(made['board']['placed'])} parts, {len(made['pins'])} pins, {len(made['links'])} lines")
