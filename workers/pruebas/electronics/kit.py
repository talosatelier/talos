"""Small designs with made-up parts, read as those of a project are: a bad one beside the right one, for each rule."""
import functools

from talos_trabajadores.electronics import library, reading, rules

SAME = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
SOURCES = [{"id": "sheet", "title": "Datasheet", "url": "https://example.com/a.pdf", "read": "2026-12-25", "revision": "Rev. 1", "kind": "maker"},
           {"id": "shop", "title": "A shop", "url": "https://example.com/shop", "read": "2026-12-25", "kind": "other"},
           {"id": "somebody", "title": "Nobody says whose", "url": "https://example.com/x", "read": "2026-12-25"}]


def text(x):
    return {"en": x, "es": x}


def figure(value, source="sheet"):
    """`source`: that of a document, or `measured` or `assumed`."""
    if value is None:
        return {"value": None, "origin": "not_published", "note": "Nobody says it"}
    return {"value": value, "origin": source, "note": "By eye"} if source in ("measured", "assumed") else {"value": value, "origin": "source", "source": source}


def pin(ident, function, kind, level=None, max_v=None, max_a=None, role=None, needed=False):
    return {"id": ident, "name": ident, "function": function, "type": kind, "alternates": [], "level_v": level, "max_v": max_v, "max_a": max_a, "role": role,
            "needed": needed, "origin": "source", "source": "sheet"}


def part(ident, kind, pins, *links, volts=(None, None), amps=None, typical=None, termination=None, i2c=None, **more):
    """`links`: (function, pin, pin…), or (function, pin, pin, "one_way"). `more`: other fields, of `electrical` or of the part."""
    pins, ways = [{**p} for p in pins], {}                          # its own: whoever changes one does not change that of the others
    for p in pins:
        plug, way = p["id"].split(".")
        ways[plug] = max(ways.get(plug, 0), int(way))
    inside = [{"id": f"L{i}", "function": f, "level_v": None, "pins": [p for p in ps if p != "one_way"], **({"one_way": True} if "one_way" in ps else {})}
              for i, (f, *ps) in enumerate(links)]
    electrical = {"supply_min_v": figure(volts[0]), "supply_max_v": figure(volts[1]), "supply_abs_max_v": figure(None), "typical_a": figure(typical), "max_a": figure(amps),
                  "can_termination": termination, **({"can_termination_from": {"origin": "source", "source": "sheet"}} if termination else {}), "i2c": i2c, **{k: more.pop(k) for k in ("linear", "efficiency", "cuts_itself", "cuts_itself_from", "max_charge_a") if k in more}}
    return {"format": "talos-electronic-part/1", "id": ident, "name": ident, "maker": "Me", "kind": kind, "summary": text("Made up"),
            "drawn": {"by": "Me", "from": None, "licence": None, "note": None}, "model": None, "board": None,
            "shapes": [{"kind": "box", "at": [-5, 5 * (len(ways) - 1), 0], "size_mm": [10, 10 * len(ways) + 50, 4], "radius_mm": 0, "colour": "#222222", "metal": False}],
            "connectors": [{"id": c, "family": "leads", "ways": n, "rows": 1, "at": [0, 10 * i, 0], "out": [1, 0, 0], "along": [0, 1, 0], "pitch_mm": 2.5}
                           for i, (c, n) in enumerate(ways.items())],
            "pins": pins, "banks": [{"name": text("All"), "left": [p["id"] for p in pins], "right": [], "verified": True}], "devices": [], "links": inside,
            "electrical": electrical, "sources": SOURCES, **more}


# ------------------------------------------------------------------------------------------------ parts
POWER = [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True)]


def battery(ident="cell", volts=(24, 24), amps=100, level=None, says=None, cuts=True):
    """`cuts`: whether it cuts by itself in a short circuit, or None if its part does not say it. If it does, it is right without a fuse. `says`: what goes in its conditions."""
    return part(ident, "battery", [pin("X.1", "power", "power_out", level or volts[1]), pin("X.2", "ground", "passive", 0)], volts=volts, amps=amps,
                **({"conditions": [{"text": text(says)}]} if says else {}), **({} if cuts is None else {"cuts_itself": cuts, "cuts_itself_from": {"origin": "source", "source": "sheet"}}))


def board(ident="board", *pins, kind="mcu_board", volts=(3, 50), amps=1, links=(), **more):
    """What takes from J.1 and J.2, and has these pins too."""
    return part(ident, kind, [*POWER, *pins], *links, volts=volts, amps=amps, **more)


def two_ways(ident, kind, function="power", max_v=60, amps=10, **more):
    """A fuse, a switch, a plug: A.1 and B.1 are one line."""
    return part(ident, kind, [pin("A.1", function, "passive", None, max_v, amps), pin("B.1", function, "passive", None, max_v, amps)], (function, "A.1", "B.1"),
                volts=(None, max_v), amps=amps, **more)


def regulator(ident="reg", level=5, amps=3, volts=(6, 36), **more):
    return part(ident, "regulator", [pin("I.1", "power", "power_in", needed=True), pin("I.2", "ground", "power_in", 0, needed=True),
                                     pin("O.1", "power", "power_out", level, None, amps), pin("O.2", "ground", "passive", 0)], ("ground", "I.2", "O.2"),
                volts=volts, amps=amps, **more)


UART = (pin("J.3", "uart", "out", 3.3, 3.6, role="tx"), pin("J.4", "uart", "in", 3.3, 3.6, role="rx"))
I2C = (pin("J.3", "i2c", "open_drain", 3.3, 3.6, role="sda"), pin("J.4", "i2c", "open_drain", 3.3, 3.6, role="scl"))
SPI = (pin("J.3", "spi", "in", 3.3, 5.5, role="sck"), pin("J.4", "spi", "in", 3.3, 5.5, role="mosi"), pin("J.5", "spi", "out", 3.3, 5.5, role="miso"),
       pin("J.6", "spi", "in", 3.3, 5.5, role="cs"))
CAN = tuple(pin(f"C{k}.{n}", "can", "bidir", 3.3, 58, role=r) for k in (1, 2) for n, r in ((1, "canh"), (2, "canl")))
CAN_LINKS = (("can", "C1.1", "C2.1"), ("can", "C1.2", "C2.2"))


def driver(ident="drv", amps=20, **more):
    """`more`: what each phase has besides, such as its `peak_a`."""
    return board(ident, *({**pin(f"X{i}.1", "phase", "out", None, None, amps), **more} for i in (1, 2, 3)), kind="foc_driver", volts=(10, 51))


def motor(ident="mot", amps=30, **more):
    return part(ident, "motor", [{**pin(f"PH.{i}", "phase", "passive", max_a=amps, needed=True), **more} for i in (1, 2, 3)], amps=amps)


class Kit:
    """`Kit(b=battery(), l=board()).net("v", "power", "b:X.1", "l:J.1")…`. The parts of the library go by their id. Each component is `apart`
    millimetres from the one before, and a wire goes straight from one contact to the other."""
    def __init__(self, apart=100, **components):
        self.apart = apart
        self.design = {"format": "talos-electronics/1", "id": "mine", "name": text("Mine"), "description": text("Mine"), "built": False, "assembly": None,
                       "components": [], "nets": [], "cables": [], "wires": []}
        self.parts = {}
        for ident, p in components.items():
            self.put(ident, p)

    def put(self, ident, p, **settings):
        if isinstance(p, dict):
            self.parts[p["id"]] = p
            p = p["id"]
        self.design["components"].append({"id": ident, "part": p, "label": text(ident),
                                          "position_mm": [self.apart * len(self.design["components"]), 0, 0], "rotation": SAME, "body": None, "settings": settings})
        return self

    def at(self, pin):
        """Where this contact is."""
        c, way = pin.split(":")
        c = next(x for x in self.design["components"] if x["id"] == c)
        p = self.parts.get(c["part"]) or library.parts()[c["part"]]
        plug, i = way.rsplit(".", 1)
        return [a + b for a, b in zip(library.way_at(next(k for k in p["connectors"] if k["id"] == plug), int(i)), c["position_mm"])]

    def set(self, ident, **settings):
        next(c for c in self.design["components"] if c["id"] == ident)["settings"].update(settings)
        return self

    def net(self, ident, function, *pins, volts=None):
        self.design["nets"].append({"id": ident, "name": ident, "function": function, "voltage_v": volts, "pins": list(pins)})
        return self

    def fed(self, *who, by="b"):
        """These, joined to the battery `b`."""
        return self.net("v", "power", f"{by}:X.1", *(f"{x}:J.1" for x in who)).net("g", "ground", f"{by}:X.2", *(f"{x}:J.2" for x in who))

    def wire(self, net, a, b, awg=20, cable=None, path=None):
        if cable and cable not in {c["id"] for c in self.design["cables"]}:
            self.design["cables"].append({"id": cable, "name": text(cable), "function": "power", "twisted": False})
        self.design["wires"].append({"id": f"w{len(self.design['wires'])}", "net": net, "from": a, "to": b, "cable": cable, "awg": awg, "colour": None, "d_mm": 1.5,
                                     "path_mm": path or [self.at(a), self.at(b)]})
        return self

    def wired(self, awg=20, cable=None, only=None):
        """A wire from the first pin of each line to each one of the others."""
        for n in self.design["nets"]:
            for p in n["pins"][1:] if only is None or n["id"] in only else ():
                self.wire(n["id"], n["pins"][0], p, awg, cable)
        return self

    def check(self):
        parts = {ident: reading.part(p, ident) for ident, p in self.parts.items()}
        design = reading.design(self.design, lambda ident: parts.get(ident) or library.parts().get(ident), "mine")
        return rules.check(design, {c["part"]: parts.get(c["part"]) or library.parts()[c["part"]] for c in design["components"]})

    @functools.cached_property
    def findings(self):
        return self.check()["findings"]

    def codes(self, *levels):
        return {f["code"] for f in self.findings if f["level"] in (levels or ("error", "warning"))}

    def of(self, code, level=None):
        return [f for f in self.findings if f["code"] == code and level in (None, f["level"])]

    def lit(self, code, level=None):
        return {a["id"] for f in self.of(code, level) for a in f["at"]}

    def said(self, code, level=None, tongue="en"):
        return " | ".join(f["text"][tongue] for f in self.of(code, level))
