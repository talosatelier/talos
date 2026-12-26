"""The designs of the blind review of the rules, of 26-12-2026, in short: 33 right ones and 74 with one fault each, as somebody who knows electronics and had
not seen the rules drew them. `blind_designs.txt` says how they are written, and `blind_parts.txt`, the parts that are not of the library."""
import copy
import functools
import re
import shlex
from pathlib import Path

from talos_trabajadores.electronics import library

from .kit import Kit, figure, part, text

HERE = Path(__file__).parent


def number(x):
    return None if x in ("", "-") else float(x) if "." in x else int(x)


def said(x):
    """`3.6`, `3.6?`, which is assumed, or `-`, which nobody says."""
    return figure(number(x.rstrip("?")), "assumed" if x.endswith("?") else "sheet") if x and x != "-" else None


def lines(name):
    return [x for x in (HERE / name).read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]


def _part(head, rows):
    ident, kind, *rest = shlex.split(head)
    more, volts = dict(x.split("=", 1) for x in rest if "=" in x), next((x[:-1].split("..") for x in rest if ".." in x), ("-", "-"))
    pins, links = [], []
    for row in rows:
        first, *words = shlex.split(row)
        if first == "=":
            links.append((tuple(w for w in words if "=" not in w), next((number(w[6:]) for w in words if w.startswith("level=")), None)))
            continue
        name, function, kind_of_pin, *words = words
        level, most, amps = ([number(x) for x in words.pop(0).split("/")] + [None, None])[:3] if words and re.match(r"[-\d]", words[0]) else (None, None, None)
        p = {"id": first, "name": name, "function": function, "type": kind_of_pin, "alternates": [], "level_v": level, "max_v": most, "max_a": amps, "role": None,
             "needed": "needed" in words, "origin": "assumed" if "assumed" in words else "source", "source": "sheet"}
        for key, x in (w.split("=", 1) for w in words if "=" in w):
            field, read = {"abs": ("abs_max_v", number), "peak": ("peak_a", number), "role": ("role", str), "uses": ("alternates", lambda x: x.split(","))}[key]
            p[field] = read(x)
        pins.append(p)
    i2c = None
    if "i2c" in more:
        addresses, _, pull_up = more["i2c"].partition("/")
        first, *others = map(int, addresses.split(","))
        i2c = {"default_address": first, "addresses": others, "pullup_ohm": number(pull_up)}
    p = part(ident, kind, pins, *(x for x, _ in links), termination=more.get("termination"), i2c=i2c, **({"linear": True} if "linear" in rest else {}))
    for link, (_, level) in zip(p["links"], links):
        link["level_v"] = level
    for field, x in (("supply_min_v", volts[0]), ("supply_max_v", volts[1]), ("supply_abs_max_v", more.get("abs")), ("max_a", more.get("max")), ("typical_a", more.get("typical")), ("efficiency", more.get("efficiency"))):
        if said(x):
            p["electrical"][field] = said(x)
    for plugs, family in (x.split(":") for x in more.get("plugs", "").split(",") if x):
        for k in p["connectors"]:
            if k["id"] in plugs.split("+"):
                k["family"] = family
    if "hot" in more:
        p["electrical"]["max_a_at"] = [{"temp_c": number(t), "value": number(a), "source": "sheet"} for t, a in (x.split(":") for x in more["hot"].split(","))]
    if "cuts" in more:                                              # `cuts=yes` or `cuts=no`, as its sheet says
        p["electrical"].update(cuts_itself=more["cuts"] == "yes", cuts_itself_from={"origin": "source", "source": "sheet"})
    if "says" in more:
        p["conditions"] = [{"text": text(more["says"]), "source": "sheet"}]
    return p


@functools.cache
def parts():
    out = []
    for x in lines("blind_parts.txt"):
        out[-1][1].append(x) if x.startswith(" ") else out.append((x, []))
    return {(p := _part(*x))["id"]: p for x in out}


class Written:
    """A design as it is in the file: what it is, what it has to say, its components and its lines."""
    def __init__(self, head, rows, before):
        self.id, _, title = head[3:].partition(" ")
        base = re.match(r"< ([\w-]+) ", title + " ")
        self.title = title[base.end():] if base else title
        here = before[base[1]] if base else None
        self.parts, self.nets, self.says, self.fixes = dict(here.parts) if base else {}, dict(here.nets) if base else {}, [], []
        for row in rows:
            if row.startswith("> "):
                if row == "> or" or not self.fixes:
                    self.fixes.append([])
                if row != "> or":
                    self.fixes[-1].append(row[2:])
            elif row[0] in "!?~":
                self.says.append((row[0], row[2:]))
            elif row.startswith(("move ", "swap ")):
                verb, a, b = row.split()
                go = {a: b, b: a} if verb == "swap" else {a: b}
                for n, there in self.nets.items():
                    head, _, pins = there.partition(" |")
                    self.nets[n] = head + " |" + re.sub(r"[\w-]+:[\w+-]+\.\d+", lambda m: go.get(m[0], m[0]), pins)
            elif row.startswith("without "):
                for x in row.split()[1:]:                           # `@bat` is the line, if there is a component called so too
                    del (self.parts if x in self.parts else self.nets)[x.lstrip("@")]
            elif " | " in row or row.endswith(" |"):
                self.nets[row.split()[0]] = row
            else:
                for x in row.split():
                    ident, _, what = x.partition("=")
                    self.parts[ident] = what

    def mended(self):
        """The design with what it is told to do done to the letter: one for each of the ways it is given."""
        return [Written(f"== {self.id}-{i} < {self.id} {self.title}", rows, {self.id: self}) for i, rows in enumerate(self.fixes, 1)]

    def kit(self):
        kit = Kit()
        for ident, what in self.parts.items():
            name, _, settings = what.rstrip("}").partition("{")
            if name in library.parts():
                kit.put(ident, name)
            else:
                kit.parts[name] = copy.deepcopy(parts()[name])
                kit.put(ident, name)
            kit.set(ident, **{k: {"true": True, "false": False}.get(v, None) if v in ("true", "false") else number(v) for k, v in (x.split("=") for x in settings.split(",") if x)})
        for row in self.nets.values():
            head, _, there = row.partition(" |")
            ident, function, *volts = head.split()
            pins, off = {}, []
            for x in there.split():
                way, _, awg = x.partition("/")
                way = way.split(">")
                pins |= dict.fromkeys(p.lstrip("!") for p in way)
                off += [p[1:] for p in way if p.startswith("!")]     # the wire gets to it, and the line does not say so
                for a, b in zip(way, way[1:]):
                    kit.wire(ident, a.lstrip("!"), b.lstrip("!"), int(awg))
            kit.net(ident, function, *(p for p in pins if p not in off), volts=number(volts[0]) if volts else None)
        return kit


@functools.cache
def designs():
    out, read = {}, []
    for x in lines("blind_designs.txt"):
        read.append((x, [])) if x.startswith("== ") else read[-1][1].append(x)
    for x in read:
        d = Written(*x, out)
        out[d.id] = d
    return out
