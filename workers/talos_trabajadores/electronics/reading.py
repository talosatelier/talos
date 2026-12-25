"""Reads a design, or a request, looking at all of it before anything is used: it comes from an agent or from a person. What is wrong is
said with its place: `wires[3].awg`."""

from __future__ import annotations

import json
import math
import re

from ..comun import demostracion as D

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_+.-]{0,63}")
FILE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
FUNCTIONS = ("power", "ground", "gpio", "analog", "pwm", "i2c", "spi", "uart", "usb", "can", "rs485", "servo", "phase", "control")
MOST_BYTES = 16 * 1024 * 1024


class Text(dict):
    def __init__(self, en: str, es: str):
        super().__init__(en=en, es=es)


def fail(code: str, en: str, es: str, asked: bool = False) -> D.Fallo:
    e = (D.PeticionMala if asked else D.Fallo)(code, en)
    e.text = Text(en, es)
    return e


def wrong(at: str, en: str, es: str) -> D.Fallo:
    return fail("design_unreadable", f"The design is wrong in «{at}»: {en}.", f"El diseño está mal en «{at}»: {es}.")


def number(low=-1e5, high=1e5, whole=False, above=False):
    def read(x, at):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or (whole and x % 1):
            raise wrong(at, "a whole number is needed" if whole else "a number is needed",
                        "hace falta un número entero" if whole else "hace falta un número")
        if not low <= x <= high or (above and x <= low):
            raise wrong(at, f"it has to be {'over' if above else 'at least'} {low:g} and at most {high:g}",
                        f"tiene que ser {'más de' if above else 'como poco'} {low:g} y como mucho {high:g}")
        return int(x) if whole else x
    return read


def words(longest=200, pattern=None, empty=False):
    def read(x, at):
        if not isinstance(x, str) or len(x) > longest or not (x or empty) or any(ord(c) < 32 or 0xD800 <= ord(c) < 0xE000 for c in x):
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


def shaped(**known):
    """An object with these fields, all of them, and no other."""
    def read(x, at):
        if not isinstance(x, dict):
            raise wrong(at or "design", "an object is needed", "hace falta un objeto")
        inside = f"{at}." if at else ""
        for k in x:
            if k not in known:
                raise wrong(f"{inside}{k[:60]}", "that field does not exist", "ese campo no existe")
        for k in known:
            if k not in x:
                raise wrong(f"{inside}{k}", "it is missing", "falta")
        return {k: r(x[k], f"{inside}{k}") for k, r in known.items()}
    return read


def settings(x, at):
    if not isinstance(x, dict) or len(x) > 50:
        raise wrong(at, "an object is needed", "hace falta un objeto")
    known = {"can_id": number(0, 2**29 - 1, whole=True), "servo_id": number(0, 253, whole=True), "i2c_address": number(3, 119, whole=True), "can_termination": yes_no,
             "baud": number(1, 1e8, whole=True), "max_power_w": number(0, 1e5, above=True), "max_a": number(0, 1e4, above=True)}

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
PIN = words(130, re.compile(rf"{ID.pattern}:[^\s:]{{1,60}}"))
DESIGN = shaped(
    format=one_of("talos-electronics/1"), id=words(64, FILE_ID), name=TEXT, description=TEXT, built=yes_no, assembly=maybe(words(255)),
    components=many(shaped(id=words(64, ID), part=words(64, FILE_ID), label=TEXT, position_mm=VEC3, rotation=rotation, body=maybe(words(200)),
                           settings=settings), 0, 500, key=lambda c: c["id"]),
    nets=many(shaped(id=words(64, ID), name=words(100), function=one_of(*FUNCTIONS), voltage_v=maybe(number(-1000, 1000)),
                     pins=many(PIN, 0, 1000, key=str)), 0, 2000, key=lambda n: n["id"]),
    cables=many(shaped(id=words(64, ID), name=TEXT, function=one_of(*FUNCTIONS), twisted=yes_no), 0, 1000, key=lambda c: c["id"]),
    wires=many(shaped(id=words(64, ID), net=words(64), **{"from": PIN}, to=PIN, cable=maybe(words(64)), awg=maybe(number(0, 50, whole=True)),
                      colour=maybe(words(7, COLOUR)), d_mm=number(0, 100, above=True), path_mm=many(VEC3, 2, 5000)), 0, 2000, key=lambda w: w["id"]))


def _once(pairs: list) -> dict:
    out = {}
    for k, v in pairs:
        if k in out:
            raise wrong(k[:60], "that field is there twice", "ese campo está dos veces")
        out[k] = v
    return out


def parsed(data: bytes) -> object:
    if len(data) > MOST_BYTES:
        raise fail("too_big", "The design is over 16 MB.", "El diseño pasa de 16 MB.")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_once)
    except (ValueError, RecursionError):
        raise fail("design_unreadable", "The design is not JSON.", "El diseño no es JSON.") from None


def design(x: object, parts: dict, ident: str) -> dict:
    """The design, whole and with everything it names. `parts`: those of the library, by id."""
    d = DESIGN(x, "")
    if d["id"] != ident:
        raise wrong("id", f"it has to be that of its file, «{ident}»", f"tiene que ser el de su fichero, «{ident}»")
    has = {}
    for i, c in enumerate(d["components"]):
        part = parts.get(c["part"])
        if part is None:
            raise fail("unknown_part", f"TALOS does not have the part «{c['part']}», of components[{i}].",
                       f"TALOS no tiene la pieza «{c['part']}», de components[{i}].")
        has[c["id"]] = {p["id"] for p in part["pins"]}
        i2c = part["electrical"]["i2c"]
        if i2c and i2c["addresses"] and c["settings"].get("i2c_address", i2c["default_address"]) not in i2c["addresses"]:
            can = ", ".join(map(hex, i2c["addresses"]))
            raise wrong(f"components[{i}].settings.i2c_address", f"«{c['part']}» can only have {can}", f"«{c['part']}» solo puede tener {can}")

    def there(pin, at):
        component, name = pin.split(":", 1)
        if component not in has:
            raise wrong(at, f"there is no component «{component}»", f"no hay ningún componente «{component}»")
        if name not in has[component]:
            raise wrong(at, f"«{component}» has no pin «{name}»", f"«{component}» no tiene la patilla «{name}»")
    for i, n in enumerate(d["nets"]):
        for j, p in enumerate(n["pins"]):
            there(p, f"nets[{i}].pins[{j}]")
    nets, cables = {n["id"] for n in d["nets"]}, {c["id"] for c in d["cables"]}
    for i, w in enumerate(d["wires"]):
        there(w["from"], f"wires[{i}].from")
        there(w["to"], f"wires[{i}].to")
        if w["net"] not in nets:
            raise wrong(f"wires[{i}].net", f"there is no line «{w['net']}»", f"no hay ninguna línea «{w['net']}»")
        if w["cable"] is not None and w["cable"] not in cables:
            raise wrong(f"wires[{i}].cable", f"there is no cable «{w['cable']}»", f"no hay ningún cable «{w['cable']}»")
    return d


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
