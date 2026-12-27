"""Reads a design, a part of the project or a request, looking at all of it before anything is used: it comes from an agent or from a
person. What is wrong is said with its place: `wires[3].awg`, or `parts/my-board.json: pins[3].type`."""

from __future__ import annotations

import json
import math
import re

from ..comun import demostracion as D

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_+.-]{0,63}")
FILE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
FUNCTIONS = ("power", "ground", "gpio", "analog", "pwm", "i2c", "spi", "uart", "usb", "can", "rs485", "servo", "phase", "control")
ORIGINS = ("source", "measured", "assumed", "not_published", "not_read")
UNKNOWN = ORIGINS[3:]                                               # those of a figure that has no value
SOURCES = ("maker", "other")                                        # whose document it is. What is not of the maker is taken as assumed
PIN_TYPES = ("in", "out", "bidir", "open_drain", "passive", "power_in", "power_out", "not_connected")
ROLES = ("tx", "rx", "sda", "scl", "sck", "mosi", "miso", "cs", "canh", "canl", "dp", "dm", "data")
KINDS = ("foc_driver", "mcu_board", "sbc", "imu", "encoder", "servo_bus", "motor", "regulator", "battery", "connector", "distribution", "fuse",
         "switch", "estop", "can_transceiver", "charger")
MOST_BYTES = 16 * 1024 * 1024                                       # of a design, and of all its parts together
MOST_PART_BYTES = 1024 * 1024                                       # the biggest one of the library has 56 KB
MOST_PINS = 5000                                                    # of all the components of a design; and its lines name twice that, at most
MOST_POINTS = 200_000                                               # of the paths of all the wires: a hundred for each one of the most there can be
MOST_LONG = 1e6                                                     # mm of a wire. The page did not take one of 1700 km
MOST_LEGS = 2000                                                    # of a package
MOST_DRAWN = 20_000                                                 # of all the parts of a design: with 600,000 legs the page ran out of memory


class Text(dict):
    """`danger`: of what nobody looks at, the harm that it may do, in one line, in the two languages."""
    def __init__(self, en: str, es: str, danger: tuple | None = None):
        super().__init__(en=en, es=es, **({"danger": Text(*danger)} if danger else {}))


def fail(code: str, en: str, es: str, asked: bool = False) -> D.Fallo:
    en, es = ("".join(c if c.isprintable() else "\ufffd" for c in t) for t in (en, es))     # they quote what is written in the file
    e = (D.PeticionMala if asked else D.Fallo)(code, en)
    e.text = Text(en, es)
    return e


def wrong(at: str, en: str, es: str) -> D.Fallo:
    return fail("design_unreadable", f"The design is wrong in «{at}»: {en}.", f"El diseño está mal en «{at}»: {es}.")


def number(low=-1e5, high=1e5, whole=False, above=False):
    def read(x, at):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or (isinstance(x, float) and not math.isfinite(x)) or (whole and x % 1):
            raise wrong(at, "a whole number is needed" if whole else "a number is needed",
                        "hace falta un número entero" if whole else "hace falta un número")
        if not low <= x <= high or (above and x <= low):
            raise wrong(at, f"it has to be {'over' if above else 'at least'} {low:g} and at most {high:g}",
                        f"tiene que ser {'más de' if above else 'como poco'} {low:g} y como mucho {high:g}")
        return int(x) if whole else x
    return read


def words(longest=200, pattern=None, empty=False):
    def read(x, at):
        if isinstance(x, str) and any(ord(c) < 32 for c in x):
            raise wrong(at, "it has a line break or a tab: it has to be a text in one line", "tiene un salto de línea o un tabulador: hace falta un texto en una sola línea")
        if not isinstance(x, str) or not (x or empty) or any(0xD800 <= ord(c) < 0xE000 for c in x) \
                or len(x) + sum(ord(c) > 0xFFFF for c in x) > longest:  # as the page counts them: an emoji is two
            raise wrong(at, f"a text of up to {longest} characters is needed", f"hace falta un texto de hasta {longest} caracteres")
        if pattern and not pattern.fullmatch(x):
            raise wrong(at, f"«{x[:60]}» does not have the right form", f"«{x[:60]}» no tiene la forma que toca")
        return x
    return read


def one_of(*known):
    def read(x, at):
        if not isinstance(x, str) or x not in known:
            raise wrong(at, "it has to be one of " + ", ".join(known), "tiene que ser uno de " + ", ".join(known))
        return x
    return read


def yes_no(x, at):
    if not isinstance(x, bool):
        raise wrong(at, "it has to be true or false", "tiene que ser true o false")
    return x


def maybe(read):
    return lambda x, at: None if x is None else read(x, at)


def many(read, least=0, most=2000, key=None):
    """A list; with `key`, no two with the same one."""
    def all_of(x, at):
        if not isinstance(x, list) or not least <= len(x) <= most:
            raise wrong(at, f"a list of {least} to {most} is needed", f"hace falta una lista de {least} a {most}")
        out, seen = [], set()
        for i, v in enumerate(x):
            out.append(read(v, f"{at}[{i}]"))
            if key is not None:
                name = key(out[-1])
                if name in seen:
                    raise wrong(f"{at}[{i}]", f"«{name}» is there twice", f"«{name}» está dos veces")
                seen.add(name)
        return out
    return all_of


def shaped(loose: dict | None = None, /, **known):
    """An object with these fields, all of them but the `loose` ones, and no other."""
    every = {**known, **(loose or {})}

    def read(x, at):
        if not isinstance(x, dict):
            raise wrong(at.removesuffix(": ") or "design", "an object is needed", "hace falta un objeto")
        inside = at if not at or at.endswith(": ") else f"{at}."    # what comes after the name of a file is its first field
        for k in x:
            if k not in every:
                raise wrong(f"{inside}{k[:60]}", "that field does not exist", "ese campo no existe")
        for k in known:
            if k not in x:
                raise wrong(f"{inside}{k}", "it is missing", "falta")
        return {k: r(x[k], f"{inside}{k}") for k, r in every.items() if k in x}
    return read


def settings(x, at):
    if not isinstance(x, dict) or len(x) > 50:
        raise wrong(at, "an object is needed", "hace falta un objeto")
    known = {"can_id": number(0, 2**29 - 1, whole=True), "servo_id": number(0, 253, whole=True), "i2c_address": number(3, 119, whole=True), "can_termination": yes_no,
             "baud": number(1, 1e8, whole=True), "max_power_w": number(0, 1e5, above=True), "max_a": number(0, 1e4, above=True), "max_phase_a": number(0, 1e4, above=True)}

    def any_other(v, where):
        return v if isinstance(v, bool) else words(200, empty=True)(v, where) if isinstance(v, str) else number(-1e9, 1e9)(v, where)
    return {words(64, ID)(k, at): known.get(k, any_other)(v, f"{at}.{k}") for k, v in x.items()}


def rotation(x, at):
    m = many(VEC3, 3, 3)(x, at)
    square = all(abs(sum(a * b for a, b in zip(m[i], m[j])) - (i == j)) < 1e-3 for i in range(3) for j in range(3))
    (a, b, c), (d, e, f), (g, h, i) = m
    if not square or a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) < 0:
        raise wrong(at, "its rows are not those of a rotation", "sus filas no son las de un giro")
    return m


VEC3 = many(number(), 3, 3)
TEXT = shaped(en=words(2000), es=words(2000))
PIN = words(130, re.compile(rf"{ID.pattern}:[^\s:\ufeff]{{1,60}}"))  # \ufeff: a space for the page, and not for Python
DESIGN = shaped(
    format=one_of("talos-electronics/1"), id=words(64, FILE_ID), name=TEXT, description=TEXT, built=yes_no, assembly=maybe(words(255)),
    components=many(shaped(id=words(64, ID), part=words(64, FILE_ID), label=TEXT, position_mm=VEC3, rotation=rotation, body=maybe(words(200)),
                           settings=settings), 0, 500, key=lambda c: c["id"]),
    nets=many(shaped(id=words(64, ID), name=words(100), function=one_of(*FUNCTIONS), voltage_v=maybe(number(-1000, 1000)),
                     pins=many(PIN, 0, 1000, key=str)), 0, 2000, key=lambda n: n["id"]),
    cables=many(shaped(id=words(64, ID), name=TEXT, function=one_of(*FUNCTIONS), twisted=yes_no), 0, 1000, key=lambda c: c["id"]),
    wires=many(shaped(id=words(64, ID), net=words(64), **{"from": PIN}, to=PIN, cable=maybe(words(64)), awg=maybe(number(0, 50, whole=True)),
                      colour=maybe(words(7, COLOUR)), d_mm=number(0, 100, above=True), path_mm=many(VEC3, 2, 5000)), 0, 2000, key=lambda w: w["id"]))


# ---------------------------------------------------------------------------------------------------------------- a part of the project
PLACE = words(200)                                                  # page, table or figure of a document


def null(x, at):
    if x is not None:
        raise wrong(at, "a part of the project brings no model: it has to be null", "una pieza del proyecto no trae modelo: tiene que ser null")


def direction(x, at):
    v = VEC3(x, at)
    if abs(math.hypot(*v) - 1) > 1e-3:
        raise wrong(at, "it has to be a direction, of length 1", "tiene que ser una dirección, de largo 1")
    return v


def _placed(f: dict, at: str) -> dict:
    """A page, a table or a figure is of a document: which one."""
    if "at" in f and "source" not in f:
        raise wrong(f"{at}.at", "it says where in a document, and not in which one: «source» is missing", "dice dónde de un documento, y no de cuál: falta «source»")
    return f


FROM = {"source": words(100), "at": PLACE, "note": words(2000), "condition": TEXT}


def _why(f: dict, at: str) -> dict:
    """What an origin needs beside it: which source, or why."""
    origin = f["origin"]
    needs = "source" if origin == "source" else None if origin == "measured" else "note"
    if needs and needs not in f:
        raise wrong(f"{at}.{needs}", f"it is missing: its origin is «{origin}»", f"falta: su origen es «{origin}»")
    return _placed(f, at)


def figure(low, high, above=False):
    shape = shaped(FROM, value=maybe(number(low, high, above=above)), origin=one_of(*ORIGINS))

    def read(x, at):
        f = shape(x, at)
        origin = f["origin"]
        if (origin in UNKNOWN) != (f["value"] is None):
            raise wrong(f"{at}.value", *((f"with the origin «{origin}» it has to be null", f"con el origen «{origin}» tiene que ser null") if origin in UNKNOWN
                                         else (f"with the origin «{origin}» it cannot be null", f"con el origen «{origin}» no puede ser null")))
        return _why(f, at)
    return read


def _electrical(x, at):
    e = _ELECTRICAL(x, at)
    if said := e.get("can_termination_from"):
        if (said["origin"] in UNKNOWN) != (e["can_termination"] is None):
            raise wrong(f"{at}.can_termination_from.origin", *(("«can_termination» is null: it has to be not_published or not_read", "«can_termination» es null: tiene que ser not_published o not_read")
                        if e["can_termination"] is None else (f"with the origin «{said['origin']}» «can_termination» has to be null", f"con el origen «{said['origin']}» «can_termination» tiene que ser null")))
        _why(said, f"{at}.can_termination_from")
    if said := e.get("cuts_itself_from"):
        if (said["origin"] in UNKNOWN) == ("cuts_itself" in e):
            raise wrong(f"{at}.cuts_itself_from.origin", *((f"with the origin «{said['origin']}» «cuts_itself» has to be left out", f"con el origen «{said['origin']}» «cuts_itself» no tiene que estar")
                        if "cuts_itself" in e else ("«cuts_itself» is not there: it has to be not_published or not_read", "«cuts_itself» no está: tiene que ser not_published o not_read")))
        _why(said, f"{at}.cuts_itself_from")
    return e


def outline(x, at):
    line = many(SPOT2, 3, 400)(x, at)
    if abs(sum(a * d - b * c for (a, b), (c, d) in zip(line, line[1:] + line[:1]))) < 0.02:
        raise wrong(at, "it does not go round anything", "no encierra nada")
    return line


def legs(package: str) -> int:
    """Those its name says, which are the ones the page draws. In some names the number is another thing, such as the size."""
    found = re.search(r"-([0-9]+)$", package)
    return int(found[1]) if found and not package.upper().startswith(("SOT-", "SOD-", "FUSE-", "POWERPAK-")) else 0


def package(x, at):
    name = words(40)(x, at)
    if legs(name) > MOST_LEGS:
        raise wrong(at, f"a package has up to {MOST_LEGS} legs", f"un encapsulado tiene hasta {MOST_LEGS} patas")
    return name


def shape(x, at):
    kind = x.get("kind") if isinstance(x, dict) else None
    return SHAPES[kind if isinstance(kind, str) and kind in SHAPES else "box"](x, at)


# A part is of less than two metres, and a board, of 40 cm: the page goes over the whole of it to look for where to write its name.
SPOT = many(number(-1000, 1000), 3, 3)
SPOT2 = many(number(-200, 200), 2, 2)
SIZE = many(number(0, 1000, above=True), 3, 3)
LOOKS = {"colour": words(7, COLOUR), "metal": yes_no}
SHAPES = {"box": shaped(kind=one_of("box", "cylinder"), at=SPOT, size_mm=SIZE, radius_mm=number(0, 1000), **LOOKS),
          "cylinder": shaped(kind=one_of("cylinder"), at=SPOT, axis=direction, d_mm=number(0, 1000, above=True), length_mm=number(0, 1000, above=True), **LOOKS)}
VOLTS, AMPS = maybe(number(-1000, 1000)), maybe(number(0, 1e4))
PIN_ID = words(60, re.compile(r"[^\s:\ufeff]+"))
OF_A_PIN = ("level_v", "max_v", "abs_max_v", "max_a", "peak_a", "alternates")   # what of a pin may have a document of its own


def _figures_from(x, at):
    if x == {}:
        raise wrong(at, "it says nothing: leave it out", "no dice nada: quítalo")
    return {k: _why(v, f"{at}.{k}") for k, v in shaped({k: shaped(FROM, origin=one_of(*ORIGINS)) for k in OF_A_PIN})(x, at).items()}


def _holds(p: dict, at: str):
    """A pin whose figures say of each other what they can."""
    for k, said in p.get("figures_from", {}).items():
        if (said["origin"] in UNKNOWN) != (p.get(k) in (None, [])):
            raise wrong(f"{at}.figures_from.{k}.origin", *((f"«{k}» is empty: it has to be not_published or not_read", f"«{k}» está vacío: tiene que ser not_published o not_read")
                        if p.get(k) in (None, []) else (f"with the origin «{said['origin']}» «{k}» has to be empty", f"con el origen «{said['origin']}» «{k}» tiene que estar vacío")))
    if None not in (p["max_a"], p.get("peak_a")) and p["peak_a"] < p["max_a"]:
        raise wrong(f"{at}.peak_a", "for a moment it takes less than without stopping", "un momento aguanta menos que de continuo")
    if None not in (p["max_v"], p.get("abs_max_v")) and p["abs_max_v"] < p["max_v"]:
        raise wrong(f"{at}.abs_max_v", "it is under «max_v», what may be put on it in use", "es menos que «max_v», lo que se le puede poner en uso")


_PIN = shaped({"source": words(100), "at": PLACE, "abs_max_v": VOLTS, "peak_a": AMPS, "condition": TEXT, "figures_from": _figures_from}, id=PIN_ID, name=words(100), function=one_of(*FUNCTIONS), type=one_of(*PIN_TYPES), alternates=many(words(100), 0, 100),
                   level_v=VOLTS, max_v=VOLTS, max_a=AMPS, role=maybe(one_of(*ROLES)), needed=yes_no, origin=one_of(*ORIGINS))
PINS = many(lambda x, at: _placed(_PIN(x, at), at), 0, 2000, key=lambda p: p["id"])
_ELECTRICAL = shaped(
    {"linear": yes_no, "efficiency": figure(0, 1, above=True), "can_termination_from": shaped(FROM, origin=one_of(*ORIGINS)),
     "max_charge_a": figure(0, 1e4), "cuts_itself": yes_no, "cuts_itself_from": shaped(FROM, origin=one_of(*ORIGINS)),
     "max_a_at": many(lambda x, at: _placed(shaped({"source": words(100), "at": PLACE}, temp_c=number(-273, 1000), value=number(0, 1e4))(x, at), at), 1, 50, key=lambda f: f"{f['temp_c']:g} °C")},
    **{k: figure(-1000, 1000) for k in ("supply_min_v", "supply_max_v", "supply_abs_max_v")}, typical_a=figure(0, 1e4), max_a=figure(0, 1e4),
    can_termination=maybe(one_of("fixed", "selectable", "none")),
    i2c=maybe(shaped(default_address=number(0, 119, whole=True), addresses=many(number(3, 119, whole=True), 0, 117, key=int), pullup_ohm=maybe(number(0, 1e9, above=True)))))
PART = shaped(
    {"summary_from": many(shaped({"at": PLACE}, source=words(100)), 1, 50, key=lambda s: " ".join(s.values())),
     "conditions": many(lambda x, at: _placed(shaped({"source": words(100), "at": PLACE}, text=TEXT)(x, at), at), 1, 50),
     "own_switches": many(shaped(id=words(40, ID), pins=many(PIN_ID, 2, 2, key=str)), 0, 20, key=lambda s: s["id"]),
     "shared_limits": many(shaped({"raised": shaped(setting=words(64, ID), max_a=figure(0, 1e4))}, id=words(40, ID), name=TEXT, pins=many(PIN_ID, 1, 2000, key=str),
                                  max_a=figure(0, 1e4)), 0, 50, key=lambda s: s["id"])},
    format=one_of("talos-electronic-part/1"), id=words(64, FILE_ID), name=words(100), maker=words(100), kind=one_of(*KINDS), summary=TEXT,
    drawn=shaped(by=words(100), **{"from": maybe(words(500))}, licence=maybe(words(100)), note=maybe(TEXT)), model=null,
    board=maybe(shaped(outline=outline, thickness_mm=number(0, 50, above=True), colour=words(7, COLOUR),
                       holes=many(shaped(at=SPOT2, d_mm=number(0, 200, above=True)), 0, 500),
                       placed=many(shaped(ref=words(40), package=package, value=words(100, empty=True), at=SPOT2, rotation=number(-360, 360),
                                          side=one_of("top", "bottom"), size_mm=many(number(0, 200, above=True), 3, 3)), 0, 300, key=lambda p: p["ref"]))),
    shapes=many(shape, 0, 500),
    connectors=many(shaped({"pad_mm": number(0, 200, above=True), "hole_mm": number(0, 200, above=True)}, id=words(40, ID), family=words(40), ways=number(1, 200, whole=True), rows=number(1, 2, whole=True), at=SPOT, out=direction,
                           along=direction, pitch_mm=number(0, 300)), 0, 100, key=lambda c: c["id"]),
    pins=PINS,
    banks=many(shaped(name=TEXT, left=many(PIN_ID, 0, 2000), right=many(PIN_ID, 0, 2000), verified=yes_no), 0, 100),
    devices=many(shaped(id=words(40, ID), name=words(100), kind=words(100), pins=PINS), 0, 100, key=lambda d: d["id"]),
    links=many(shaped({"one_way": yes_no, "position": words(40)}, id=words(100), function=one_of(*FUNCTIONS), level_v=VOLTS, pins=many(PIN_ID, 2, 2000, key=str)), 0, 1000, key=lambda k: k["id"]),
    electrical=_electrical,
    sources=many(shaped({"revision": words(200), "kind": one_of(*SOURCES)}, id=words(100), title=words(500), url=words(1000, re.compile(r"https?://\S+")), read=words(10, re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}"))),
                 0, 200, key=lambda s: s["id"]))


def part(x: object, ident: str) -> dict:
    """A part of the project, whole and holding together as those of the library do: the rules and the page do not look again."""
    file = f"parts/{ident}.json: "
    p = PART(x, file)
    if p["id"] != ident:
        raise wrong(f"{file}id", f"it has to be that of its file, «{ident}»", f"tiene que ser el de su fichero, «{ident}»")
    sources, cited = {s["id"] for s in p["sources"]}, [(f"electrical.{k}", v) for k, v in p["electrical"].items() if isinstance(v, dict) and "origin" in v]
    cited += [(f"electrical.max_a_at[{i}]", f) for i, f in enumerate(p["electrical"].get("max_a_at", ()))]
    cited += [(f"pins[{i}]", q) for i, q in enumerate(p["pins"])]
    cited += [(f"devices[{i}].pins[{j}]", q) for i, d in enumerate(p["devices"]) for j, q in enumerate(d["pins"])]
    cited += [(f"shared_limits[{i}]{at}.max_a", q["max_a"]) for i, s in enumerate(p.get("shared_limits", ())) for at, q in (("", s), (".raised", s.get("raised"))) if q]
    cited += [(f"{at}.figures_from.{k}", v) for at, q in cited for k, v in q.get("figures_from", {}).items()]
    cited += [(f"{name}[{i}]", s) for name in ("summary_from", "conditions") for i, s in enumerate(p.get(name, ()))]
    for at, q in cited:
        if "source" in q and q["source"] not in sources:
            raise wrong(f"{file}{at}.source", f"there is no source «{q['source']}»", f"no hay ninguna fuente «{q['source']}»")

    for at, q in [(f"pins[{i}]", q) for i, q in enumerate(p["pins"])] + [(f"devices[{i}].pins[{j}]", q) for i, d in enumerate(p["devices"]) for j, q in enumerate(d["pins"])]:
        _holds(q, f"{file}{at}")

    ways = set()
    for i, c in enumerate(p["connectors"]):
        at = f"{file}connectors[{i}]"
        if abs(sum(a * b for a, b in zip(c["out"], c["along"]))) > 1e-3:
            raise wrong(f"{at}.along", "it has to be square to «out»", "tiene que ser perpendicular a «out»")
        if c["rows"] == 2 and c["ways"] % 2:
            raise wrong(f"{at}.ways", "with two rows it has to be even", "con dos filas tiene que ser par")
        if c["ways"] > 1 and not c["pitch_mm"]:
            raise wrong(f"{at}.pitch_mm", "with more than one way it has to be over 0", "con más de una vía tiene que ser más de 0")
        for field in ("pad_mm", "hole_mm"):
            if field in c and not c["family"].startswith("pads"):
                raise wrong(f"{at}.{field}", "only a connector of «pads» has it", "solo lo tiene un conector de «pads»")
        if "hole_mm" in c and c["hole_mm"] >= c.get("pad_mm", 0):
            raise wrong(f"{at}.hole_mm", "it goes with «pad_mm», and has to be smaller than it", "va con «pad_mm», y tiene que ser menor que él")
        if c["ways"] > 1 and c.get("pad_mm", 0) > c["pitch_mm"]:
            raise wrong(f"{at}.pad_mm", "it is over «pitch_mm»: two pads would touch", "es más que «pitch_mm»: dos pads se tocarían")
        ways |= {f"{c['id']}.{n}" for n in range(1, c["ways"] + 1)}
    own = {q["id"] for q in p["pins"]}
    for i, q in enumerate(p["pins"]):
        if q["id"] not in ways:
            raise wrong(f"{file}pins[{i}].id", f"«{q['id']}» is not a way of any connector, such as «J1.1»", f"«{q['id']}» no es la vía de ningún conector, como «J1.1»")
    for i, c in enumerate(p["connectors"]):
        for n in range(1, c["ways"] + 1):
            if f"{c['id']}.{n}" not in own:
                raise wrong(f"{file}connectors[{i}].ways", f"its way «{c['id']}.{n}» is not in «pins»", f"su vía «{c['id']}.{n}» no está en «pins»")
    connectors, every = {c["id"] for c in p["connectors"]}, set(own)
    for i, d in enumerate(p["devices"]):
        if d["id"] in connectors:
            raise wrong(f"{file}devices[{i}].id", f"«{d['id']}» is a connector already", f"«{d['id']}» ya es un conector")
        for j, q in enumerate(d["pins"]):
            at = f"{file}devices[{i}].pins[{j}].id"
            if not q["id"].startswith(f"{d['id']}."):
                raise wrong(at, f"it has to begin with «{d['id']}.»", f"tiene que empezar por «{d['id']}.»")
            if q["id"] in every:
                raise wrong(at, f"«{q['id']}» is there twice", f"«{q['id']}» está dos veces")
            every.add(q["id"])
    for i, k in enumerate(p["links"]):
        for j, q in enumerate(k["pins"]):
            if q not in every:
                raise wrong(f"{file}links[{i}].pins[{j}]", f"there is no pin «{q}»", f"no hay ninguna patilla «{q}»")
        if "position" in k and (p["kind"] not in ("switch", "estop") or k.get("one_way")):
            raise wrong(f"{file}links[{i}].position", *(("only what opens and closes has positions: a switch or an emergency stop", "solo tiene posiciones lo que se abre y se cierra: un interruptor o una parada de emergencia")
                        if p["kind"] not in ("switch", "estop") else ("a diode is always there, whatever the position", "un diodo está siempre, sea cual sea la posición")))

    for name in ("own_switches", "shared_limits"):
        for i, s in enumerate(p.get(name, ())):
            for j, q in enumerate(s["pins"]):
                if q not in own:
                    raise wrong(f"{file}{name}[{i}].pins[{j}]", f"there is no pin «{q}»", f"no hay ninguna patilla «{q}»")
    for i, s in enumerate(p.get("shared_limits", ())):
        less, more = s["max_a"]["value"], s["raised"]["max_a"]["value"] if "raised" in s else None
        if None not in (less, more) and more < less:
            raise wrong(f"{file}shared_limits[{i}].raised.max_a.value", "it is under the limit that it raises", "es menos que el límite que sube")

    banked = set()
    for i, b in enumerate(p["banks"]):
        for side in ("left", "right"):
            for j, q in enumerate(b[side]):
                at = f"{file}banks[{i}].{side}[{j}]"
                if q not in own:
                    raise wrong(at, f"there is no pin «{q}»", f"no hay ninguna patilla «{q}»")
                if q in banked:
                    raise wrong(at, f"«{q}» is there twice", f"«{q}» está dos veces")
                banked.add(q)
    for q in p["pins"]:
        if q["id"] not in banked:
            raise wrong(f"{file}banks", f"the pin «{q['id']}» is in none: it would not be drawn", f"la patilla «{q['id']}» no está en ninguno: no se dibujaría")

    figures, i2c = p["electrical"], p["electrical"]["i2c"]
    for k in ("linear", "efficiency"):
        if k in figures and p["kind"] != "regulator":
            raise wrong(f"{file}electrical.{k}", "only a regulator has it", "solo lo tiene un regulador")
    if "max_charge_a" in figures and p["kind"] != "battery":
        raise wrong(f"{file}electrical.max_charge_a", "only a battery has it: what a charger gives is its «max_a»", "solo lo tiene una batería: lo que da un cargador es su «max_a»")
    if figures.get("linear") and "efficiency" in figures:
        raise wrong(f"{file}electrical.efficiency", "a linear regulator has none of its own: it is what it gives over what it gets",
                    "un regulador lineal no tiene uno suyo: es lo que da entre lo que le llega")
    known = [(k, figures[k]["value"]) for k in ("supply_min_v", "supply_max_v", "supply_abs_max_v") if figures[k]["value"] is not None]
    for (less, a), (more, b) in zip(known, known[1:]):
        if a > b:
            raise wrong(f"{file}electrical.{more}.value", f"it is under «{less}»", f"es menos que «{less}»")
    hot = [f["temp_c"] for f in figures.get("max_a_at", ())]
    for i, (a, b) in enumerate(zip(hot, hot[1:]), 1):
        if a > b:
            raise wrong(f"{file}electrical.max_a_at[{i}].temp_c", "they go from the coldest to the hottest", "van de menos a más temperatura")
    if i2c and i2c["addresses"] and i2c["default_address"] not in i2c["addresses"]:
        raise wrong(f"{file}electrical.i2c.default_address", "it is not one of its «addresses»", "no es una de sus «addresses»")
    return p


def _drawn(p: dict) -> int:
    """How much there is to draw in a part, one for each thing of about the same cost."""
    board = p["board"] or {"outline": (), "holes": (), "placed": ()}
    return sum(map(len, (p["shapes"], board["outline"], board["holes"], board["placed"]))) + sum(c["ways"] for c in p["connectors"]) \
        + sum(legs(q["package"]) for q in board["placed"])


# ---------------------------------------------------------------------------------------------------------------- the files
def _once(at: str):
    def read(pairs: list) -> dict:
        out = {}
        for k, v in pairs:
            if k in out:
                raise wrong(f"{at}{k[:60]}", "that field is there twice", "ese campo está dos veces")
            out[k] = v
        return out
    return read


def parsed(data: bytes, part: str | None = None) -> object:
    """What is written in a design, or in the file of this part."""
    at, most = ("", MOST_BYTES) if part is None else (f"parts/{part}.json: ", MOST_PART_BYTES)
    en, es = ("The design", "El diseño") if part is None else (f"The part «{part}»", f"La pieza «{part}»")
    if len(data) > most:
        raise fail("too_big", f"{en} is over {most >> 20} MB.", f"{es} pasa de {most >> 20} MB.")
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_once(at))
    except (ValueError, RecursionError):
        raise fail("design_unreadable", f"{en} is not JSON.", f"{es} no es JSON.") from None


def design(x: object, find, ident: str) -> dict:
    """The design, whole and with everything it names. `find`: id of a part → the part, or None if there is none."""
    d = DESIGN(x, "")
    if d["id"] != ident:
        raise wrong("id", f"it has to be that of its file, «{ident}»", f"tiene que ser el de su fichero, «{ident}»")
    has, pins_of, total, drawn = {}, {}, 0, 0
    for i, c in enumerate(d["components"]):
        part = find(c["part"])
        if part is None:
            raise fail("unknown_part", f"There is no part «{c['part']}», of components[{i}]: neither in the library of TALOS nor in electronics/parts of the project.",
                       f"No hay ninguna pieza «{c['part']}», de components[{i}]: ni en la biblioteca de TALOS ni en electronics/parts del proyecto.")
        if c["part"] not in pins_of:
            pins_of[c["part"]] = {p["id"] for p in part["pins"]}
            drawn += _drawn(part)                                   # each part is drawn once
            if drawn > MOST_DRAWN:
                raise fail("too_big", f"The parts of the design have more than {MOST_DRAWN} things to draw between them all: legs, chips, shapes, holes and ways.",
                           f"Las piezas del diseño tienen más de {MOST_DRAWN} cosas que dibujar entre todas: patas, chips, formas, agujeros y vías.")
        has[c["id"]] = pins_of[c["part"]]
        total += len(part["pins"])
        if total > MOST_PINS:
            raise fail("too_big", f"The components of the design have more than {MOST_PINS} pins between them all.",
                       f"Los componentes del diseño tienen más de {MOST_PINS} patillas entre todos.")
        i2c = part["electrical"]["i2c"]
        if i2c and i2c["addresses"] and c["settings"].get("i2c_address", i2c["default_address"]) not in i2c["addresses"]:
            can = ", ".join(map(hex, i2c["addresses"]))
            raise wrong(f"components[{i}].settings.i2c_address", f"«{c['part']}» can only have {can}", f"«{c['part']}» solo puede tener {can}")
        for k in (*(s["id"] for s in part.get("own_switches", ())), *(s["raised"]["setting"] for s in part.get("shared_limits", ()) if "raised" in s)):
            if k in c["settings"]:                                  # of this part, they are not «any other one»
                yes_no(c["settings"][k], f"components[{i}].settings.{k}")

    def there(pin, at):
        component, name = pin.split(":", 1)
        if component not in has:
            raise wrong(at, f"there is no component «{component}»", f"no hay ningún componente «{component}»")
        if name not in has[component]:
            raise wrong(at, f"«{component}» has no pin «{name}»", f"«{component}» no tiene la patilla «{name}»")
    if sum(len(n["pins"]) for n in d["nets"]) > 2 * MOST_PINS:       # one in two lines is a fault that the rules find: not all of them in all
        raise fail("too_big", f"The lines of the design name more than {2 * MOST_PINS} pins between them all.",
                   f"Las líneas del diseño nombran más de {2 * MOST_PINS} patillas entre todas.")
    if sum(len(w["path_mm"]) for w in d["wires"]) > MOST_POINTS:
        raise fail("too_big", f"The wires of the design have more than {MOST_POINTS} points between them all.",
                   f"Los hilos del diseño tienen más de {MOST_POINTS} puntos entre todos.")
    for i, n in enumerate(d["nets"]):
        for j, p in enumerate(n["pins"]):
            there(p, f"nets[{i}].pins[{j}]")
    nets, cables = {n["id"] for n in d["nets"]}, {c["id"] for c in d["cables"]}
    for i, w in enumerate(d["wires"]):
        there(w["from"], f"wires[{i}].from")
        there(w["to"], f"wires[{i}].to")
        if sum(map(math.dist, w["path_mm"], w["path_mm"][1:])) > MOST_LONG:
            raise wrong(f"wires[{i}].path_mm", "the wire is over a kilometre long", "el hilo mide más de un kilómetro")
        if w["net"] not in nets:
            raise wrong(f"wires[{i}].net", f"there is no line «{w['net']}»", f"no hay ninguna línea «{w['net']}»")
        if w["cable"] is not None and w["cable"] not in cables:
            raise wrong(f"wires[{i}].cable", f"there is no cable «{w['cable']}»", f"no hay ningún cable «{w['cable']}»")
    return d


def agrees(d: dict, parts: dict) -> None:
    """Stops at the first place where a design that has been read says one thing and another: a pin on two lines, a wire that goes to a pin of another line than its
    own, or one that is drawn up to the hole of another pin. It is no rule of electricity: whoever solders by the drawing would join what the lines keep apart."""
    from . import harness
    from .circuit import CONTACTS
    of, kind = {c["id"]: c for c in d["components"]}, {c["id"]: parts[c["part"]]["kind"] for c in d["components"]}
    line, up = {}, {}

    def one(x):
        while up.get(x, x) != x:
            x = up[x]
        return x
    for i, n in enumerate(d["nets"]):
        for j, p in enumerate(n["pins"]):
            if line.setdefault(p, n["id"]) != n["id"]:
                raise wrong(f"nets[{i}].pins[{j}]", f"the pin «{p}» is already on the line «{line[p]}», and a pin is on one line", f"la patilla «{p}» ya está en la línea «{line[p]}», y una patilla está en una sola línea")
    for i, w in enumerate(d["wires"]):
        for end in ("from", "to"):
            if line.get(w[end]) != w["net"]:
                raise wrong(f"wires[{i}].{end}", f"the wire «{w['id']}» says that it is of the line «{w['net']}», and the pin «{w[end]}» is not on it",
                            f"el hilo «{w['id']}» dice que es de la línea «{w['net']}», y la patilla «{w[end]}» no está en ella")
    # What a part joins inside is one pole; not the two sides of a fuse or of a contact: a wire on the wrong one goes round it.
    for c in d["components"]:
        for l in parts[c["part"]]["links"] if kind[c["id"]] not in (*CONTACTS, "fuse") else ():
            poles = [one(line.get(p, p)) for p in (f"{c['id']}:{q}" for q in l["pins"])]
            for p in poles[1:]:
                up[one(p)] = one(poles[0])
    places = {f"{c['id']}:{p['id']}": harness.contact(c, parts[c["part"]], p["id"]) for c in d["components"] for p in parts[c["part"]]["pins"]}
    ends = [(i, at, p) for i, w in enumerate(d["wires"]) if harness.length(w["path_mm"]) and places[w["from"]] and places[w["to"]]
            for at, p in zip(harness.ends_at(w["path_mm"], places[w["from"]], places[w["to"]]), (w["from"], w["to"]))]
    for i, p, own, q, mm in harness.misplaced(ends, places, {p: one(line.get(p, p)) for p in places}):
        if mm <= harness.NEAR_MM:                                   # farther than that from every contact, it is seen to end in the air
            ident = d["wires"][i]["id"]
            raise wrong(f"wires[{i}].path_mm", f"the wire «{ident}» goes to «{p}», and it is drawn up to «{q}», of another line: {mm:.1f} mm from it and {own:.1f} mm from its own",
                        f"el hilo «{ident}» va a «{p}», y está dibujado hasta «{q}», de otra línea: a {mm:.1f} mm de ella y a {own:.1f} mm de la suya")


def request(text: str) -> tuple[str, str]:
    """(source, id) of the design to open."""
    def bad(en, es):
        return fail("bad_request", en, es, asked=True)
    try:
        x = json.loads(text)
    except (ValueError, RecursionError):
        raise bad("The request is not JSON.", "La petición no es JSON.") from None
    asked = x.get("design") if isinstance(x, dict) else None
    if not isinstance(asked, dict) or set(x) != {"do", "design"} or x["do"] != "open" or set(asked) != {"source", "id"}:
        raise bad('The request has to be {"do": "open", "design": {"source", "id"}}.', 'La petición tiene que ser {"do": "open", "design": {"source", "id"}}.')
    if asked["source"] not in ("example", "project"):
        raise bad("«source» has to be example or project.", "«source» tiene que ser example o project.")
    if not isinstance(asked["id"], str) or not FILE_ID.fullmatch(asked["id"]):
        raise bad("«id» only takes small letters, numbers, - and _.", "«id» solo admite minúsculas, números, - y _.")
    return asked["source"], asked["id"]
