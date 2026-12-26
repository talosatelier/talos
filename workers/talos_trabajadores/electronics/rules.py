"""The electrical rules. Each one says what is wrong, what to do about it and what to light up. Nothing here is measured, and a rule that
lacks a figure says so (`not_checkable`): it never takes it for good."""

from __future__ import annotations

import itertools
import math
import re
from collections import Counter, defaultdict

from . import RULES
from .circuit import CATEGORIES, COMPUTERS, CONTACTS, EFFICIENCY, MOST_NAMED, PASSES, PLAIN, ROLES, SERIAL, Circuit, Joined, by_name, in_rings, listed, over, poles, positions, tidy, tidy_part
from .drawn import away
from .flow import Flow
from .harness import OVER, TIGHTEST, contact, ends_at, length, misplaced
from .reading import Text
from .volts import widest

# What a wire takes by its gauge, in amperes. Each table with its document, its revision and its page; what has none of them, or is ours, is
# said to be assumed also in what the person reads.
# AMPACITY, alone and in the open. PowerStream, «American Wire Gauge Chart and AWG Electrical Current Load Limits», column «Maximum amps for
# chassis wiring» (https://www.powerstream.com/Wire_Size.htm, read on 2026-12-25). A web page, with neither revision nor standard: assumed.
AMPACITY = {8: 73, 10: 55, 12: 41, 14: 32, 16: 22, 18: 16, 20: 11, 22: 7, 24: 3.5, 26: 2.2, 28: 1.4, 30: 0.86}
# CAUTIOUS, alone, and BUNDLED, in a cable with others. NASA EEE-INST-002 (NASA/TP-2003-212242) with its addendum 1, of April 2008: section W1,
# page 30 of 32, table 4A, «Single Wire» and «Bundled Wire or Multi-conductor Cable». Of 200 °C wire in vacuum, with up to 70 °C around it; of
# 150 °C wire, 80 % of it (note 2a). Its notes give a factor for 135, 150 and 260 °C, and none under 135. Alone, from 26 AWG on it gives more than the other table: those rows are left out.
CAUTIOUS = {8: 44, 10: 33, 12: 25, 14: 19, 16: 13, 18: 9.2, 20: 6.5, 22: 4.5, 24: 3.3}
BUNDLED = {8: 23, 10: 16.5, 12: 11.5, 14: 8.5, 16: 6.5, 18: 5, 20: 3.7, 22: 2.5, 24: 2, 26: 1.4, 28: 1, 30: 0.7}
# What that table leaves out goes with it wherever it is said (its notes 1 and 2, on the same page).
OF_THE_TABLE = ("That table is of 200 °C wire in vacuum, with up to 70 °C around it: a 150 °C wire takes 80 % of it, and the common PVC one is not in it.",
                "Esa tabla es de hilo de 200 °C en vacío, con hasta 70 °C alrededor: uno de 150 °C aguanta el 80 %, y el corriente, de PVC, no está en ella.")
# Up to here a CAN bus works with one end terminated, and it needs 120 ohms at both: documentation of moteus, docs/reference/pinouts.md, «CAN
# Termination», commit 5d9c6693123a68a71894b2b1acdaa12868313307.
SHORT_BUS_MM = 500
CLOSE = 0.05                                                        # how near the voltage a line says and the one it gets have to be: assumed, ours
FAR = 2                                                             # times its own voltage: over it, a pin that does not say what it takes is taken to be damaged. Assumed, ours
SLACK = 2                                                           # times what a wire stands in the open: a fuse before it that lets through more is a danger; and less, that it has not been checked. Assumed, ours: one fuse for a robot and a thinner wire to each motor is ordinary
NEAR_MM = 5.0                                                       # how far from its contact a wire may end, and a contact from its part: assumed, ours
HANDS_ON = ("fuse", "switch", "estop", "connector")                 # they have nothing inside that needs a ground
SOURCES = ("battery", "regulator", "charger", *PASSES)                        # their `max_a` is what they give or let through, not what they take
BUSES = {**{name: ROLES[name.lower()] for name in ("CAN", "I2C", "USB", "SPI")}, "RS485": ("a", "b")}     # the lines of each one
WITH_ROLE = ("can", "i2c", "uart", "spi", "usb", "rs485")                    # functions whose pins have to say which line of the bus they are
TOGETHER = [*BUSES.items(), ("RS485", ("d+", "d-"))]                 # and an RS485 by its other names: which one of A and B is D+ depends on who makes it
ONE_OF_TWO = {"canh": "canl", "canl": "canh", "sda": "scl", "scl": "sda", "dp": "dm", "dm": "dp", "a": "b", "b": "a", "d+": "d-", "d-": "d+"}    # a bus of two lines: the other one of each
CALLED = {"canh": "CAN_H", "canl": "CAN_L", "dp": "D+", "dm": "D-"}  # the others, in capitals
ANSWER = ("foc_driver", "servo_bus", "imu", "encoder", "motor", "regulator", "distribution")   # on a CAN bus, those that have an identifier of their own
MOTORS = ("motor",)
LOOSE = ("pads", "leads")                                           # and every `header-…`: each of their pins has a wire of its own, and any ground of the board will do
BUS_NAMES = {"can": "CAN", "i2c": "I2C", "usb": "USB", "spi": "SPI", "uart": "UART", "servo": "SERVO", "rs485": "RS485"}
OTHER_BUS = ("power", "ground", "spi", "uart")                      # lines where a pin that could be of I2C is not
WHY = {"assumed": (" (assumed)", " (supuesto)"), "other": (" (not of its maker)", " (no es de su fabricante)")}    # beside a figure
LONGEST, LONGEST_NAME = 2000, 60                                    # characters of what is said (that of the contract), and of a name in it
MOST_ALIKE, MOST_LIT = 200, 5000                                    # findings of a rule, and things that one lights up: the page does not take more than 10,000
ALL = []


def rule(level: str):
    def keep(look):
        ALL.append((look.__name__, level, look))
        return look
    return keep


def found(en: str, es: str, *at: tuple, level: str | None = None, always: bool = False) -> dict:
    """What a rule says. `always`: of something that is missing, which is only so if it is in all the positions of the contacts that choose: what one of them does not feed, another one may.
    It always fits in the contract, however long and many the names are: this is the only place where it is cut."""
    en, es = (re.sub("«([^»]{%d,})»" % (LONGEST_NAME + 1), lambda m: f"«{m[1][:LONGEST_NAME - 1]}…»", x) for x in (en, es))
    said = re.split("(«[^»]*»)", es)                                # what is between « » is a name: its points stay
    es = "".join(t if t.startswith("«") else re.sub(r"(?<![\w.])(\d+)\.(\d)", r"\1,\2", t) for t in said)
    return {"level": level, "always": always, "text": Text(*(x if len(x.encode("utf-16-le")) <= 2 * LONGEST else f"{x[:LONGEST // 2 - 1]}…" for x in (en, es))),
            "at": [{"kind": k, "id": i} for k, i in at]}


def both(names: list) -> tuple[str, str]:
    """The names of some components, in the two languages: «a», «b» and «c»."""
    return listed([n["en"] for n in names], "and"), listed([n["es"] for n in names], "y")


def some(lines: list, most: int = 4) -> tuple[str, str]:
    """The first of some things that are said in the two languages, and how many more there are."""
    more = len(lines) - most
    return ("; ".join(en for en, _ in lines[:most]) + (f"; and {more} more" if more > 0 else ""),
            "; ".join(es for _, es in lines[:most]) + (f"; y {more} más" if more > 0 else ""))


def few(pins: list, most: int) -> str:
    return ", ".join(pins[:most]) + ("…" if len(pins) > most else "")


def takes(table: dict, awg: int | None) -> tuple[float, int] | None:
    """(what a table gives a gauge, the gauge it is of): of one that falls between two of the table, that of the thinner one."""
    if awg is None or awg < min(table):
        return None
    used = min((a for a in table if a >= awg), default=None)
    return None if used is None else (table[used], used)


def _stands(w: dict) -> float | None:
    """What a wire takes in the open."""
    most = takes(AMPACITY, w["awg"])
    return most and most[0]


def ampere(amps: float, whole: bool = False) -> str:
    """So many amperes, as they are read: with a figure after the point, or as they are (`whole`); and under 0.1 A, in mA, for 0.0 A says nothing."""
    if abs(amps) < 0.0999:
        return f"{amps * 1000:.3g} mA" if amps else "0 A"
    return f"{float(f'{amps:.3g}'):g} A" if whole else f"{amps:.1f} A"


def gauge_en(awg: int, used: int) -> str:
    return f"{awg} AWG" + ("" if awg == used else f" (not in the table: that of {used})")


def gauge_es(awg: int, used: int) -> str:
    return f"AWG {awg}" + ("" if awg == used else f" (no está en la tabla: el dato del {used})")


def owner(pin: str) -> str:
    return pin.split(":")[0]


def doubt(c: Circuit, component: str, what: str, figure: dict) -> tuple[str, str]:
    """What goes beside a figure that its maker does not say, in the two languages."""
    return WHY.get(c.lean(component, what, figure), ("", ""))


def doubt_of(c: Circuit, component: str, key: str) -> tuple[str, str]:
    return doubt(c, component, key, c.part[component]["electrical"][key])


def doubt_pin(c: Circuit, pin: str, key: str) -> tuple[str, str]:
    """That of a figure of a pin, which may have a document of its own and not that of the pin."""
    x = c.pin[pin]
    return doubt(c, owner(pin), pin.split(":")[1], x.get("figures_from", {}).get(key, x))


def doubt_volts(c: Circuit, net: str) -> tuple[str, str]:
    """That of the voltage a line has, which is as good as that of what gives it."""
    for p in c.given(net)[1]:
        x = owner(p)
        for said in (doubt_of(c, x, "supply_min_v"), doubt_of(c, x, "supply_max_v")) if c.kind(p) == "battery" else (doubt_pin(c, p, "level_v"),):
            if said != ("", ""):
                return said
    return "", ""


def _past(gets: float, most: float | None, breaks: float | None) -> str | None:
    """How far a voltage goes over what is known of what gets it: `breaks`, over what its sheet says that it takes without harm; `over`, over what it
    says, by 5 % or more; `little`, by less, which may be a figure of use with room over it."""
    if breaks is not None and over(gets, breaks):
        return "breaks"
    if most is None or not over(gets, most):
        return None
    return "over" if not over(most * (1 + CLOSE), gets) else "little"


def spread(volts: tuple) -> tuple[str, str]:
    en = f"{volts[0]:g} V" if volts[0] == volts[1] else f"{volts[0]:g} to {volts[1]:g} V"
    return en, en.replace(" to ", " a ")


def joined_to_something(c: Circuit) -> set:
    """The rails that share a line with another one: alone on a line, a pin is joined to nothing."""
    out = set()
    for n in c.whole.values():
        rails = {c.rail[p] for p in n["pins"]}
        if len(rails) > 1:
            out |= rails
    return out


def role(c: Circuit, wanted: str):
    """Each bus with pins of this role, and those pins."""
    for nets in c.buses.values():
        pins = [p for p, _ in c.pins_of(nets) if c.role[p] == wanted]
        if pins:
            yield nets, pins


def _on_its_way(c: Circuit, pin: str) -> bool:
    """Whether this pin is one of a sensor of current, or of another thing that lets the current through, and it is on a line of ground, whatever its part calls it."""
    return c.part[owner(pin)]["kind"] == "distribution" and c.pin[pin]["function"] != "ground" and pin in c.goes_through and any(c.nets[n]["function"] == "ground" for n in c.on.get(pin, ()))


def _ground(c: Circuit, pin: str, strict: bool = False, broken: frozenset = frozenset()) -> str | None:
    """What this pin is joined to as a ground: a plug only hands on what it joins; the ground of any other part is all of it one, unless its part
    says which of its pins are joined and leaves some apart. `strict`: also if it does not say it. `broken`: the rails of the contacts that are
    open. None of a signal pin of which it is not known."""
    rail, x = c.rail[pin], owner(pin)
    if c.kind(pin) in HANDS_ON:
        return pin if rail in broken else rail
    if _on_its_way(c, pin):
        return rail                                                 # the one of its own logic is another one
    if len(c.grounds.get(x, ())) < 2 or not (strict or any(k["function"] == "ground" for k in c.part[x]["links"])):
        return x
    return rail if c.pin[pin]["function"] == "ground" else c.ground_of(pin)


def _no_ground(c: Circuit, strict: bool = False, broken: frozenset = frozenset()):
    """(the parts that do not share the ground, the first ones of those they are with, on what lines) of each case. The ground goes on through a
    plug, and so do the lines: two parts share one though it has another name past the plug."""
    def at(pin: str) -> str | None:
        return _ground(c, pin, strict, broken)

    def side(pin: str) -> str:
        return pin if c.rail[pin] in broken else c.rail[pin]
    has = {at(p) for p, x in c.pin.items() if x["function"] == "ground" and c.kind(p) not in HANDS_ON}
    ground, line, nets = Joined(), Joined(), [n for n in c.whole.values() if n["function"] not in ("ground", "phase")]
    grounds = [n for n in c.nets.values() if n["function"] == "ground"]     # by stretches: an open contact leaves them in two
    held = {}                                                       # what is one line → a ground there is on it, whatever it is drawn as
    for n in (*grounds, *nets):
        pins = [p for p in n["pins"] if c.pin[p]["function"] == "ground" or c.kind(p) in HANDS_ON or _on_its_way(c, p)]
        if n["function"] == "ground" or any(c.pin[p]["function"] == "ground" for p in pins):
            ground.join(map(at, pins))
        held.update((c.node.of(p), at(p)) for p in pins if c.pin[p]["function"] == "ground" and c.kind(p) not in HANDS_ON)
    for pair in c.back:
        ground.join(map(at, pair))
    for p, minus in c.supplies.items():                             # with a supply in between, how far one is over the other is known: it is as good as one ground
        if minus and (there := held.get(c.node.of(p))):
            ground.join((there, at(minus)))
    for n in nets:
        line.join([n["id"], *map(side, n["pins"])])
    for a, ahead in c.leads.items():
        line.join((a, *ahead))
    size, near, mixed, on = defaultdict(int), Joined(), defaultdict(set), defaultdict(lambda: defaultdict(list))
    for x in has:
        size[ground.of(x)] += 1
    for n in nets:
        who = {at(p) for p in n["pins"]} & has
        mixed[line.of(n["id"])].update(ground.of(x) for x in who)
        for x in who:
            on[x][line.of(n["id"])].append(n["id"])
    mixed = {k: groups for k, groups in mixed.items() if len(groups) > 1}
    for groups in mixed.values():
        near.join(sorted(groups))
    apart = defaultdict(set)
    for groups in mixed.values():
        apart[near.of(min(groups))] |= groups
    members, order = defaultdict(list), {n["id"]: i for i, n in enumerate(nets)}
    for x in sorted(has):
        members[ground.of(x)].append(x)
    for there in apart.values():
        most = max(size[g] for g in there)
        main = [g for g in there if size[g] == most]                # the one that is missing is not in the biggest ground; if none is, all are said
        for lone in [sorted(there)] if len(main) > 1 else [[g] for g in sorted(there - set(main))]:
            who = sorted(x for g in lone for x in members[g] if on[x].keys() & mixed.keys())
            shared = sorted({n for x in who for k in on[x].keys() & mixed.keys() for n in on[x][k]}, key=order.get)
            beside, others = (x for k in {line.of(n): 0 for n in shared} for g in sorted(mixed[k] - set(lone)) for x in members[g] if k in on[x]), []
            for x in beside:
                if x not in others:
                    others.append(x)
                if len(others) == 4:                                # they are not named
                    break
            yield sorted({owner(x) for x in who}), sorted({owner(x) for x in others}), shared


def _live(c: Circuit, broken: frozenset) -> Joined:
    """What is one supply line with these contacts open; and of those, `live` are the ones that go on having voltage."""
    line, left = Joined(), dict(c.supplies)
    for n in c.whole.values():
        if n["function"] == "power":
            line.join([n["id"], *(p if c.rail[p] in broken else c.rail[p] for p in n["pins"])])
    for a, ahead in c.leads.items():
        line.join((a, *ahead))
    into = defaultdict(set)
    for p, kind in c.type.items():
        if kind == "power_in" and c.pin[p]["function"] == "power" and c.kind(p) not in PASSES:
            into[owner(p)].add(line.of(c.rail[p]))
    line.live, more = set(), True
    while more:                                                     # a battery gives always; a regulator, if something gets to it
        gives = [p for p in left if c.kind(p) == "battery" or into[owner(p)] & line.live]
        for p in gives:
            del left[p]
            line.live.add(line.of(c.rail[p]))
        more = bool(gives)
    return line


def _grounds_of(c: Circuit, who: list, shared: list) -> list:
    """The ground pin of each of these that goes with these lines: one that is joined before a loose one, and one that its part needs before another one. Of a part with several grounds, such as an isolated one, that of the plug by
    which the lines get in: to join the one of the other side would undo it."""
    out = []
    for x in who:
        ones, plugs = [p for p in c.pin_of[x] if c.pin[p]["function"] == "ground" and p in c.outer], {p.rpartition(".")[0] for n in shared for p in c.whole[c.line(n)]["pins"] if owner(p) == x}
        if len({c.one_ground(p) for p in ones}) > 1:
            ones = [p for p in ones if p.rpartition(".")[0] in plugs]
        if ones:
            out.append(min(ones, key=lambda p: (p not in c.on, not c.pin[p]["needed"], by_name(p))))
    return out


def _join_the_ground(c: Circuit, who: list, others: list, shared: list) -> tuple[str, str]:
    """What to do for these to share the ground with those: which pin of each one, and to what line."""
    pins = _grounds_of(c, who, shared)
    there = Counter(n for x in others for p in c.pin_of[x] if c.pin[p]["function"] == "ground" for n in c.on.get(p, ()) if c.nets[n]["function"] == "ground")
    where = f"«{c.nets[there.most_common(1)[0][0]]['name']}»" if there else ""
    one = len(pins) < 2
    return f"Join {'its ground' if one else 'their grounds'}{f', {few(pins, 4)},' if pins else ''} to {where or 'theirs'}.", f"Une {'su masa' if one else 'sus masas'}{f', {few(pins, 4)},' if pins else ''} a {where or 'la suya'}."


@rule("error")
def no_common_ground(c: Circuit):
    yield from c.put_right["no_common_ground"]                      # a regulator on the minus of the battery of below, and what it feeds on its plus
    missing, shorted = set(), {owner(p) for p, minus in c.supplies.items() if minus and c.node.of(minus) == c.node.of(p)}
    for who, others, shared in _no_ground(c):
        missing.update(who)
        if shorted & {*who, *others}:
            continue                                                # `short_circuit` says it, and joining more grounds to it would not put it right
        (en, es), (names, names_es) = both([c.name(x) for x in who]), c.called(shared)
        light = (*(("component", x) for x in who), *(("net", n) for n in shared))
        if not others:
            yield found(f"{en} share {names} and not the ground: without it, neither knows what voltage the other means. Join their grounds to each other: {few(_grounds_of(c, who, shared), 4)}.",
                        f"{es} comparten {names_es} y no la masa: sin ella, ninguno sabe qué voltaje quiere decir el otro. Une sus masas entre sí: {few(_grounds_of(c, who, shared), 4)}.", *light)
            continue
        rest, rest_es = both([c.name(x) for x in others]) if len(others) < 4 else ("the others", "los demás")
        one, (do, do_es) = len(who) == 1, _join_the_ground(c, who, others, shared)
        yield found(f"{en} {'does' if one else 'do'} not share the ground with {rest}, and they are together on {names}: without it, neither side knows "
                    f"what voltage the other means. {do}",
                    f"{es} no {'comparte' if one else 'comparten'} la masa con {rest_es}, y van juntos en {names_es}: sin ella, ninguno de los dos lados sabe "
                    f"qué voltaje quiere decir el otro. {do_es}", *light)
    apart = [x for x, rails in c.grounds.items() if len(rails) > 1 and _ground(c, rails[0]) == x and len({c.node.of(r) for r in rails}) > 1]
    for who, _, shared in _no_ground(c, strict=True) if apart else ():
        who = [x for x in who if x not in missing]
        if not who:
            continue
        missing.update(who)
        (en, es), (names, names_es), (by, by_es) = both([c.name(x) for x in who]), c.called(shared), both([c.name(x) for x in apart])
        yield found(f"The ground of {en} only gets to the others, with which it is on {names}, through {by}, whose part has several grounds and does not say that they are "
                    "joined. If it is isolated, they are not: join them outside. If it is not, say in its part that they are joined.",
                    f"La masa de {es} solo llega a los demás, con los que va en {names_es}, por {by_es}, cuya pieza tiene varias masas y no dice que estén unidas. "
                    "Si está aislada, no lo están: únelas por fuera. Si no lo está, di en su pieza que están unidas.",
                    *(("component", x) for x in (*who, *apart)), *(("net", n) for n in shared), level="warning")
    grounds = {p for n in c.whole.values() if n["function"] == "ground" for p in n["pins"]}
    opens = sorted({owner(p) for p in grounds if c.kind(p) in CONTACTS})
    if not opens:
        return
    broken = frozenset(c.rail[f"{x}:{p['id']}"] for x in opens for p in c.part[x]["pins"])
    power = _live(c, broken)
    for who, _, shared in _no_ground(c, broken=broken):
        talk = [n for n in shared if c.whole[n]["function"] != "power"]     # with nothing that talks, a contact in the minus is as good as in the plus
        who = [x for x in who if x not in missing and any(c.type[p] == "power_in" and c.pin[p]["function"] == "power" and power.of(c.rail[p]) in power.live
                                                          for p in (f"{x}:{q['id']}" for q in c.part[x]["pins"]))]
        if not talk or not who:
            continue
        (en, es), (names, names_es), (by, by_es) = both([c.name(x) for x in who]), c.called(talk), both([c.name(x) for x in opens])
        yield found(f"With {by} open, {en} {'has' if len(who) == 1 else 'have'} no ground and {'goes' if len(who) == 1 else 'go'} on getting voltage: the current comes back by {names}, "
                    "and it may burn the pins. Cut the plus instead of the ground, or both at once.",
                    f"Con {by_es} abierto, {es} se {'queda' if len(who) == 1 else 'quedan'} sin masa y {'sigue' if len(who) == 1 else 'siguen'} recibiendo voltaje: la corriente vuelve por {names_es}, "
                    "y puede quemar las patillas. Corta el positivo en vez de la masa, o los dos a la vez.",
                    *(("component", x) for x in (*who, *opens)), *(("net", n) for n in talk), level="warning")


def _got_to(c: Circuit, but: str = "") -> dict:
    """The rails that are got to from the batteries and from all that gives of itself, by the lines and through the parts but this one, the nearest first: rail → the
    line it is got to by."""
    rails, nets = {c.rail[p]: None for p in c.on if owner(p) != but and (p in c.supplies or c.kind(p) == "battery")}, set()
    left = list(rails)
    for r in left:                                                  # it grows as it is gone through
        ahead = dict.fromkeys((*c.leads.get(r, ()), *c.comes.get(r, ())))
        for n in [n for p in c.with_rail[r] for n in c.on.get(p, ()) if n not in nets]:
            nets.add(n)
            for p in c.nets[n]["pins"]:
                if owner(p) != but:
                    ahead.setdefault(c.rail[p], n)
        left += [a for a in ahead if a not in rails]
        rails.update((a, n) for a, n in ahead.items() if a not in rails)
    return rails


def _swap(plus: list, minus: list) -> dict:
    """Each pin → the one it changes places with: that of its own plug, if there is one."""
    def beside(p: str, others: list) -> str:
        return next((q for q in others if q.rpartition(".")[0] == p.rpartition(".")[0]), others[0])
    return {**{p: beside(p, minus) for p in plus}, **{p: beside(p, plus) for p in minus}} if plus and minus else {}


def put_right(design: dict, swaps: dict) -> dict:
    """The design as it is once these pins have changed places, or have been taken off their line (None): what its wires go to, and what its lines name. What
    was joined by way of one that is taken off goes on being joined."""
    near, wires = {}, []
    for w in design["wires"]:
        for p, q in ((w["from"], w["to"]), (w["to"], w["from"])):
            if p in swaps and swaps[p] is None and swaps.get(q, q) is not None:
                near.setdefault(p, q)
    for w in design["wires"]:
        a, b = (swaps.get(q, q) for q in (near.get(p, p) for p in (w["from"], w["to"])))
        if a != b and None not in (a, b):
            wires.append({**w, "from": a, "to": b})
    return {**design, "wires": wires, "nets": [{**n, "pins": list(dict.fromkeys(q for p in n["pins"] if (q := swaps.get(p, p)) is not None))} for n in design["nets"]]}


def _is_a(c: Circuit, line: dict, but: str) -> str | None:
    """What a line is for the others than this part: by the pins on it or, if they are only those of plugs, by those past them. If there are none, by what is written. All
    the serial ones are one. A signal on a line of a supply says nothing of it: what measures the battery is there on purpose, and an enable too."""
    left, seen = [line], {line["id"]}
    for n in left:                                                  # it grows as it is gone through
        votes, written = c.votes(n["id"], but), c.written[n["id"]]
        if written in CATEGORIES and (poles := {f: k for f, k in votes.items() if f in CATEGORIES}) != votes:
            if poles or any(q in c.supplies if written == "power" else c.pin[q]["function"] == "ground" for q in c.on_node(n["id"]) if owner(q) != but):
                votes = poles or {written: 1}
        if votes:
            sure = [f for f, k in votes.items() if k == max(votes.values())]
            return sure[0] if len(sure) == 1 else c.written[n["id"]] if c.written[n["id"]] in sure else None
        for q in [q for p in n["pins"] if owner(p) != but and c.kind(p) in ("connector", "fuse") for q in c.with_rail[c.rail[p]]]:
            for m in c.line_of(q):
                if m["id"] not in seen and len(left) < 20:
                    seen.add(m["id"])
                    left.append(m)
    return c.written[line["id"]]


def _in_place(wants: dict, gets: dict) -> dict:
    """Of the pins of a plug whose line is not what they want, the one each has to change places with. Empty if it is not only that."""
    wrong, swap = [p for p in wants if gets[p] != wants[p]], {}
    left = list(wrong)
    for p in wrong:
        swap[p] = next((q for q in left if wants[q] == gets[p]), None)
        if swap[p] is None:
            return {}
        left.remove(swap[p])
    return swap


def _crossed_cables(c: Circuit) -> list:
    """The same as `_turned`, of a cable or a plug that takes each line to the place of another one: what goes in by one end does not come out where it should."""
    out, line = [], {p: n for n in c.whole.values() for p in n["pins"]}
    for x, part in c.part.items():
        if part["kind"] != "connector" or len({c.rail[p] for p in c.pin_of[x]}) < 2:
            continue
        straight = all(len({p.rpartition(".")[2] for p in pins}) == 1 for _, pins in c.rails_of(x))     # each way comes out by that of its number: the wires on it may be changed over, and it is not
        what = (lambda n: c.written[n["id"]]) if straight else (lambda n, x=x: _is_a(c, n, x))
        ends = defaultdict(dict)                                    # plug → its pins → what the line that each one goes on to is
        for r, pins in c.rails_of(x):
            on = [p for p in pins if p in line]
            for p in on:
                if far := {what(line[q]) for q in on if q.rpartition(".")[0] != p.rpartition(".")[0] and line[q] is not line[p]}:
                    ends[p.rpartition(".")[0]][p] = next(iter(far)) if len(far) == 1 else None
        for plug, far in ends.items():
            here = {p: what(line[p]) for p in far}
            if None in (*here.values(), *far.values()) or not {"power", "ground"} & set(here.values()) or not (swap := _in_place(far, here)):
                continue
            (en, es), ways = both([c.name(x)]), [(p, next(q for q in c.with_rail[c.rail[p]] if q in line and q.rpartition(".")[0] != plug)) for p in sorted(swap)]
            said, said_es = some([(f"{q}, on «{line[q]['name']}», comes out by {p}, on «{line[p]['name']}»", f"{q}, en «{line[q]['name']}», sale por {p}, en «{line[p]['name']}»") for p, q in ways])
            out.append((x, [p for pair in ways for p in pair], swap, found(
                f"{en} changes its lines over: {said}. It may damage what hangs from it. Put the wires of one of its ends in the order of the other{'' if straight else ', or use a straight one'}.",
                f"{es} cruza sus líneas: {said_es}. Puede estropear lo que cuelga de ahí. Pon los hilos de uno de sus extremos en el orden del otro{'' if straight else ', o usa uno recto'}.",
                ("component", x), *(("pin", p) for pair in ways for p in pair))))
            break
    return out


def _pole(c: Circuit, line: dict) -> str | None:
    """Whether a line is a supply or a ground, by most of the pins on it. With the minus of a battery and the plus of another supply it is the middle of the two, if no more
    parts than that have their ground there."""
    pins = [p for p in line["pins"] if p not in c.goes_through and c.type[p] != "not_connected"]
    minus, grounds = {owner(p) for p in pins if c.pin[p]["function"] == "ground" and c.kind(p) == "battery"}, {owner(p) for p in pins if c.pin[p]["function"] == "ground"}
    votes = Counter(c.pin[p]["function"] for p in pins)
    if minus and any(p in c.supplies and owner(p) not in grounds for p in pins) and votes["ground"] - len(minus) <= votes["power"]:
        return "power"
    return "power" if votes["power"] > votes["ground"] else "ground" if votes["ground"] > votes["power"] else c.written[line["id"]]


def _way(c: Circuit, start: str, minus: str | None) -> list:
    """From the plus of a supply to its own minus, by the lines and through the parts, as short as it is: [(pin, the line by which it is got to, or None if it is through its part)]."""
    back, left = {start: None}, [start]                             # pin → (the one before it, the line)
    for p in left:                                                  # it grows as it is gone through
        if owner(p) == owner(start) and (c.rail[p] == minus if minus else c.pin[p]["function"] == "ground"):
            way = [p]
            while back[way[-1]]:
                way.append(back[way[-1]][0])
            return [(q, back[q] and back[q][1]) for q in reversed(way)]
        for q, by in (*((q, n) for n in c.line_of(p) for q in n["pins"]), *((q, None) for q in c.with_rail[c.rail[p]] if c.line_of(q))):
            if q not in back:
                back[q] = (p, by)
                left.append(q)
    return []


def _shorts(c: Circuit) -> list:
    """The same, of what takes the plus of a supply to its own minus: which pin is out of its place, that is taken off."""
    out, done = [], set()
    for start, minus in sorted(c.supplies.items(), key=lambda a: (c.kind(a[0]) != "battery", a[0])):
        at = c.node.of(start)
        if at in done or at not in {c.node.of(r) for r in ((minus,) if minus else c.grounds.get(owner(start), ()))}:
            continue
        done.add(at)
        way = _way(c, start, minus)
        by_lines = [step for step in way if step[1]]
        if not by_lines:                                            # its part says that its plus and its minus are one line
            continue
        last, wrong, through = way[-1][0], by_lines[-1], None       # with nothing that says which, its minus
        for (p, _), (q, n) in zip(way, way[1:]):                    # the first one that is on a line of the other pole
            if n and (odd := next((x for x in (p, q) if x not in c.goes_through and {c.pin[x]["function"], _pole(c, n)} == {"power", "ground"} and (c.kind(x) != "battery" or x in (start, last))), None)):
                wrong = odd, n
                break
        else:
            for (a, before), (b, by) in reversed(list(zip(way, way[1:]))):     # a plug, a fuse or a contact with an end on each pole
                if by is None and a in c.goes_through:
                    after = next(n for q, n in way[way.index((b, by)) + 1:])
                    wrong, through = (b, after), a
                    if _pole(c, after) == "ground" and _pole(c, before) != "ground":
                        break
        p, n = wrong
        (en, es), (x, x_es), y = both([c.name(owner(start))]), both([c.name(owner(p))]), owner(p)
        parts = [z for z in dict.fromkeys(owner(q) for q, _ in way) if z not in (owner(start), y)]
        by, by_es = (f", by way of {both([c.name(z) for z in parts])[0]}", f", pasando por {both([c.name(z) for z in parts])[1]}") if parts else ("", "")
        light = (*(("pin", q) for q in dict.fromkeys((start, last, p, *([through] if through else ())))), ("net", n["id"]))
        if through:
            closed, closed_es = (" as soon as it is closed", " en cuanto se cierra") if c.kind(p) in CONTACTS else ("", "")
            said = found(f"Short circuit: {x} has one end on the plus of {en}, {through}, and the other one on its minus, {p}{by}. It may burn {en} and the wires{closed}. Take {p} off «{n['name']}», and to what {x} has to feed.",
                         f"Cortocircuito: {x_es} tiene un extremo en el positivo de {es}, {through}, y el otro en su negativo, {p}{by_es}. Puede quemar {es} y los hilos{closed_es}. Saca {p} de «{n['name']}», y llévala a lo que {x_es} tiene que alimentar.",
                         *light)
        else:
            minus_there = c.pin[p]["function"] == "ground"
            there = minus_there and c.kind(p) != "battery" and any(_pole(c, c.whole[c.line(k)]) == "ground" for k in c.on.get(last, ()))
            to, to_es = (f", and to that of {last}, with the other grounds", f", y llévala a la de {last}, con las demás masas") if there else ("", "")
            (what, what_es), (other, other_es) = (("a ground", "una masa"), ("a supply", "una alimentación"))[::1 if minus_there else -1]
            said = found(f"Short circuit: {p}, «{c.pin[p]['name']}» of {x}, is {what} and is on «{n['name']}», which is {other}: it joins the plus of {en} to its own minus{by}. It may burn {en} and the wires. Take {p} off that line{to}.",
                         f"Cortocircuito: {p}, «{c.pin[p]['name']}» de {x_es}, es {what_es} y está en «{n['name']}», que es {other_es}: une el positivo de {es} con su propio negativo{by_es}. Puede quemar {es} y los hilos. Saca {p} de esa línea{to_es}.",
                         *light)
        out.append((y, [p], {p: None}, said))
    return out


def _plugs(c: Circuit) -> dict:
    """plug → its pins that are on a line of the design, with this one."""
    out = defaultdict(list)
    for n in c.whole.values():
        for p in n["pins"]:
            if c.pin[p]["function"] in ("power", "ground") and c.type[p] != "not_connected":
                out[p.rpartition(".")[0]].append((p, n))
    return out


def _places(c: Circuit, ones: list):
    """Where else what is the other way round may be put right, as `_turned` gives it: at a plug whose wires go to lines with the names of each other, or by turning
    a whole plug round, if its other wires are the other way round too."""
    near = {p.rpartition(".")[0] for _, _, swap, _ in ones for p in swap}
    for plug, pins in _plugs(c).items():
        wrong = {f: [p for p, n in pins if c.pin[p]["function"] == f and c.written[n["id"]] == other and (c.pin[p]["level_v"] or 0) >= 0] for f, other in (("power", "ground"), ("ground", "power"))}
        if wrong["power"] and wrong["ground"]:
            near.add(plug)
            yield _says_turned(c, wrong["power"], wrong["ground"])
    for plug in sorted(near):
        x, ways = plug.split(":")[0], [p for p in c.pin_of[plug.split(":")[0]] if p.rpartition(".")[0] == plug]
        if len(ways) > 2:
            (en, es), swap = both([c.name(x)]), {a: b for a, b in zip(ways, reversed(ways)) if a != b}
            yield x, ways, swap, found(
                f"The plug {plug} of {en} is turned round: its first wire goes to its last way, and its supply gets there the other way round. It may be damaged. Turn it, or put its wires in the opposite order.",
                f"El enchufe {plug} de {es} está girado: su primer hilo va a su última vía, y la alimentación le llega al revés. Se puede estropear. Gíralo, o pon sus hilos en el orden contrario.",
                ("component", x), *(("pin", p) for p in ways if p in c.on))


def _says_turned(c: Circuit, plus: list, minus: list) -> tuple:
    """What `_turned` gives of these pins of a part, that change places."""
    x, at, there = owner(plus[0]), {c.node.of(p) for p in minus}, {c.node.of(p) for p in plus}
    (en, es), a, b = both([c.name(x)]), few(plus, 2), few(minus, 2)
    rest = [y for y in dict.fromkeys(owner(p) for n in c.whole.values() if c.node.of(n["id"]) in at | there for p in n["pins"] if c.pin[p]["function"] == "power" and p not in c.goes_through
                                     and p not in c.supplies and (at if n["function"] != "ground" else there)) if y != x]
    goes_on = all(c.pin[p]["type"] == "power_out" or p in c.goes_through for p in plus)
    burns, burns_es = both([c.name(y) for y in rest]) if rest and goes_on else ("", "")
    what, what_es = ("two wires changed over", "dos hilos cambiados") if plus[0] in c.goes_through else ("its output the other way round", "su salida al revés") if goes_on else ("its supply the other way round", "la alimentación al revés")
    return x, [*plus, *minus], _swap(plus, minus), found(
        f"{en} has {what}: its plus, {a}, is on the ground, and its ground, {b}, on the supply. " + (f"It may damage what hangs from it: {burns}" if burns else "It may be damaged") + ". Swap the two wires.",
        f"{es} tiene {what_es}: su positivo, {a}, va a la masa, y su masa, {b}, a la alimentación. " + (f"Puede estropear lo que cuelga de ahí: {burns_es}" if burns else "Se puede estropear") + ". Cambia los dos hilos.",
        ("component", x), *(("pin", p) for p in (*plus, *minus)))


def _turned(c: Circuit) -> list:
    """[(the part, its pins and those of what hangs from it, the pins that change places, what is said)] of what has its plus on the minus and its minus on the plus, by its voltages. If
    there is none, by what it is joined to: of two that are joined only to each other, one of them is enough."""
    return list(_under_its_ground(c)) or list(_among_others(c))


def _beside_another(c: Circuit) -> list:
    """The same as `_turned`, of a battery, or any other supply, that is in a ring with another one: the plus of each one on the minus of the other. Which one is turned, say those that hang from
    there: it has its plus where they have their ground. If nobody hangs from there, the names of the lines; and if these do not either, of a battery and something else, the battery. Of two batteries alone, `short_circuit` says how to open the ring."""
    out = []
    for ring in c.loops:
        its = {c.rail[p] for p in ring if c._floats(p)} | {c.supplies[p] for p in ring if c._floats(p)}

        def side(at) -> int:
            """Over 0, what is one line is a supply; under it, a ground."""
            who = {f: {owner(q) for q in c.on_node(at) if q not in c.goes_through and c.rail[q] not in its and c.pin[q]["function"] == f and c.type[q] != "not_connected"} for f in ("power", "ground")}
            if votes := len(who["power"]) - len(who["ground"]):
                return votes
            return sum({"power": 1, "ground": -1}.get(c.written[n["id"]], 0) for n in c.whole.values() if c.node.of(n["id"]) == c.node.of(at))
        ends = {p: (side(p), side(c.supplies[p])) for p in ring}
        wrong = [p for p, (plus, minus) in ends.items() if plus < 0 <= minus or plus <= 0 < minus]
        if not wrong or len({owner(p) for p in ring} - {owner(p) for p in wrong}) == 0:
            wrong = [p for p in ring if c.kind(p) == "battery"][:1] if len({owner(p) for p in ring}) == 2 and not all(map(c._floats, ring)) else []
        for x in dict.fromkeys(map(owner, wrong)):
            plus, rails = [p for p in wrong if owner(p) == x], {c.supplies[p] for p in wrong if owner(p) == x}
            minus = [q for r in rails for q in c.with_rail[r] if q in c.on]
            others = dict.fromkeys(owner(p) for p in ring if owner(p) != x)
            (en, es), (rest, rest_es), a, b = both([c.name(x)]), both([c.name(y) for y in others]), few(plus, 2), few(minus, 2)
            out.append((x, [*plus, *minus], _swap(plus, minus), found(
                f"Short circuit: {en} is the other way round beside {rest}. Its plus, {a}, is on the minus of {rest}, and its minus, {b}, on the plus: as soon as they are joined, all the current they can give goes round by there. "
                f"{en} and the wires may burn. Swap the two wires of {en}, and no other ones.",
                f"Cortocircuito: {es} está al revés al lado de {rest_es}. Su positivo, {a}, va al negativo de {rest_es}, y su negativo, {b}, al positivo: en cuanto se unen, toda la corriente que pueden dar da vueltas por ahí. "
                f"{es} y los hilos pueden arder. Cambia los dos hilos de {es}, y ningún otro.",
                ("component", x), *(("pin", p) for p in (*plus, *minus)), *(("component", y) for y in others))))
    return out


def _against_the_next(c: Circuit) -> list:
    """The same, of one of two batteries in series: the plus of both on one line, or the minus of both, and nobody else there. The two take away from each other. Which one is turned, say those that hang from there: it
    has its plus where they have their ground, or its minus where they have their supply. If one of them does not take what the two give together, there is nothing to swap: it is between two pluses."""
    cells, out = [x for x, part in c.part.items() if part["kind"] == "battery"], []
    ends = {x: {f: [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == f] for f in ("power", "ground")} for x in cells}
    ends = {x: poles for x, poles in ends.items() if poles["power"] and poles["ground"]}

    def is_there(pins: list, function: str) -> int:
        return sum(c.pin[q]["function"] == function and c.kind(q) not in ("battery", *PASSES) and c.type[q] != "not_connected" for q in c.on_node(pins[0]))
    for x, poles in ends.items():
        for same, far, theirs in (("ground", "power", "ground"), ("power", "ground", "power")):      # the pole that is with the same one of another one; the other pole; and what the others have there, if it is turned
            beside = [y for y in ends if y != x and c.node.of(ends[y][same][0]) == c.node.of(poles[same][0])]
            if len(beside) != 1 or any(is_there(poles[same], f) for f in ("power", "ground")) or c.node.of(ends[beside[0]][far][0]) == c.node.of(poles[far][0]) or not is_there(poles[far], theirs) or is_there(poles[far], far):
                continue
            both_give = [c.own_volts(p) for p in (poles["power"][0], ends[beside[0]]["power"][0])]
            if None not in both_give and any((most := c.figure(owner(q), "supply_max_v")) is not None and over(sum(v[1] for v in both_give), most)
                                             for q in c.on_node(poles[far][0]) if c.pin[q]["function"] == theirs and c.kind(q) not in ("battery", *PASSES)):
                continue
            (en, es), (rest, rest_es) = both([c.name(x)]), both([c.name(beside[0])])
            pole, pole_es = ("minus", "negativos") if same == "ground" else ("plus", "positivos")
            out.append((x, [*poles["power"], *poles["ground"]], _swap(poles["power"], poles["ground"]), found(
                f"{en} is the other way round in the series it makes with {rest}: the {pole} of the two, {poles[same][0]} and {ends[beside[0]][same][0]}, are joined, so the voltage of the one is taken away from that of the other instead of added. What hangs from "
                f"there gets too little, or its supply the other way round, and may be damaged. Swap the two wires of {en}, and no other ones.",
                f"{es} está al revés en la serie que hace con {rest_es}: los {pole_es} de las dos, {poles[same][0]} y {ends[beside[0]][same][0]}, están unidos, y el voltaje de una se resta del de la otra en vez de sumarse. A lo que cuelga de ahí "
                f"le llega poco, o la alimentación al revés, y se puede estropear. Cambia los dos hilos de {es}, y ningún otro.",
                ("component", x), *(("pin", p) for p in (*poles["power"], *poles["ground"])), ("component", beside[0]))))
            break
    return out[:1]


def _among_others(c: Circuit):
    """By what each line is for the others that are on it, though no voltage is known: a plug whose ground is on a line of supplies and its plus on one of grounds, or on one of data."""
    on, done = defaultdict(dict), set()
    for n in c.whole.values():
        for p in n["pins"]:
            if p not in c.goes_through and c.type[p] != "not_connected" and c.kind(p) != "battery":
                on[p.rpartition(".")[0]][p] = n
    for plug, lines in on.items():
        x = owner(plug)
        if len({n["id"] for n in lines.values()}) < 2 or done & {n["id"] for n in lines.values()}:
            continue
        wants = {p: "uart" if (f := c.pin[p]["function"]) in SERIAL else f for p in lines}
        if not {"power", "ground"} & set(wants.values()):
            continue
        gets = {p: _is_a(c, n, x) if any(owner(q) != x for q in n["pins"]) else wants[p] for p, n in lines.items()}
        wrong = [p for p in wants if gets[p] != wants[p]]
        if len(wants) > 3 and wants.keys() == set(wrong) and (back := _last_first(plug, lines, wants, gets)):
            done.update(n["id"] for n in lines.values())
            (en, es) = both([c.name(x)])
            yield x, wrong, back, found(
                f"The plug {plug} of {en} is turned round: its first wire goes to its last way, and so on with the others, so that its supply and its signals are changed over. It may be damaged. Turn it, or put its wires in the opposite order.",
                f"El enchufe {plug} de {es} está girado: su primer hilo va a su última vía, y así con los demás, y su alimentación y sus señales están cambiadas. Se puede estropear. Gíralo, o pon sus hilos en el orden contrario.",
                ("component", x), *(("pin", p) for p in wrong))
            continue
        poles = {f: sorted(p for p in wrong if wants[p] == f and gets[p] == other and (c.pin[p]["level_v"] or 0) >= 0) for f, other in (("power", "ground"), ("ground", "power"))}
        if poles["power"] and poles["ground"]:
            a, b = c.node.of(poles["power"][0]), c.node.of(poles["ground"][0])
            volts = c.leans(a, b) if a != b else None
            if any(c.pin[p]["type"] == "power_out" and c._floats(p) for p in poles["power"]) or (volts and volts[1] > 0 and not all(p in c.gives for p in poles["power"])):
                continue                                            # the plus of an isolated one may well be on the ground: it gives a voltage under it. And another one gets its voltage as it is
            done.update(lines[p]["id"] for p in wrong)
            yield _says_turned(c, poles["power"], poles["ground"])
        elif "ground" in {wants[p] for p in wrong} and set(wants) - set(wrong) and (swap := _in_place(wants, gets)) and not any(gets[p] in PLAIN for p in wrong):
            done.update(lines[p]["id"] for p in wrong)
            (en, es), said = both([c.name(x)]), [(p, next((q for q in lines[p]["pins"] if owner(q) != x and q not in c.goes_through), None)) for p in wrong]
            ways, ways_es = some([(f"{p}, «{c.pin[p]['name']}», is on «{lines[p]['name']}»" + (f", with {q}, «{c.pin[q]['name']}»" if q else ""),
                                   f"{p}, «{c.pin[p]['name']}», está en «{lines[p]['name']}»" + (f", con {q}, «{c.pin[q]['name']}»" if q else "")) for p, q in said])
            yield x, wrong, swap, found(
                f"The wires of the plug {plug} of {en} are changed over: {ways}. It may be damaged. Change them over at one end, and only at one.",
                f"Los hilos del enchufe {plug} de {es} están cambiados de sitio: {ways_es}. Se puede estropear. Cámbialos en un extremo, y solo en uno.",
                ("component", x), *(("pin", p) for p in dict.fromkeys(p for pair in said for p in pair if p)))


def _last_first(plug: str, lines: dict, wants: dict, gets: dict) -> dict:
    """Of a plug whose ways are all on the line of the one that is as far from the other end: each pin → that one. {} if it is not only that."""
    ways = sorted((p for p in lines), key=by_name)
    back = dict(zip(ways, reversed(ways)))
    return back if all(p != q and gets[p] == wants[q] for p, q in back.items()) else {}


DRIVEN = ("foc_driver", "servo_bus", "motor")                       # what drives a motor takes no supply under its ground: of any other thing, it may be that of an amplifier
UNDER = re.compile(r"^V?-|V-|VEE|VSS|NEG|-\d")                      # how a pin for a voltage under the ground is called


def _on_the_one_of_below(c: Circuit) -> dict:
    """(what makes a voltage, the battery with whose minus it has its ground) → the pins of what it feeds, if these have their ground on the plus of that battery: what it gives gets to them under their ground, and nobody
    has its two wires changed over."""
    out, cells = defaultdict(list), {c.ground_at(p): p for p in c.gives if c.kind(p) == "battery"}
    for p in c.gives:
        own = c.ground_at(p) if c.kind(p) != "battery" and p in c.on and not c._floats(p) else None
        for q in c.on_node(p) if own in cells else ():
            its = c.ground_at(q) if c.pin[q]["function"] == "power" and q not in c.goes_through and q not in c.gives and c.type[q] != "not_connected" else None
            if its in (None, own) or (c.pin[q]["level_v"] or 0) < 0 or UNDER.search(c.pin[q]["name"].upper()):
                continue
            battery, gets = c.leans(own, its), c.leans(c.node.of(p), its)
            if battery and over(0, battery[1]) and (gets is None or not over(gets[1], 0)):
                out[owner(p), owner(cells[own])].append(q)
    return out


def _hung(c: Circuit) -> list:
    """The same as `_turned`, of what `_on_the_one_of_below` finds: no wire changes places, and what it gives is looked at no more."""
    out = []
    for (x, b), takes in _on_the_one_of_below(c).items():
        its, own = c.ground_at(takes[0]), c.ground_at(next(p for p in c.gives if owner(p) == x and p in c.on))
        lines = {at: next((n for n in c.whole.values() if c.node.of(n["id"]) == at and any(owner(p) == y for p in n["pins"])), None) for at, y in ((own, x), (its, owner(takes[0])))}
        if None in lines.values():
            continue
        above = next((owner(p) for p in c.gives if c.kind(p) == "battery" and c.ground_at(p) == its), None)
        (en, es), (low, low_es), (rest, rest_es) = both([c.name(x)]), both([c.name(b)]), both([c.name(y) for y in dict.fromkeys(map(owner, takes))])
        many, (over_it, over_es) = len(set(map(owner, takes))) > 1, both([c.name(above)]) if above else ("", "")
        out.append((x, [*takes, *(p for p in c.gives if owner(p) == x)], {}, found(
            f"The ground of {en} is on «{lines[own]['name']}», the minus of {low}, and that of {rest}, which it feeds, on «{lines[its]['name']}», its plus: what {en} gives gets to {rest} under {'their' if many else 'its'} ground, and may damage {'them' if many else 'it'}. "
            f"Take the ground of {en} to «{lines[its]['name']}», and its way in to " + (f"the plus of {over_it}, with its fuse." if above else f"a supply that has its minus there."),
            f"La masa de {es} está en «{lines[own]['name']}», el negativo de {low_es}, y la de {rest_es}, a {'los' if many else 'lo'} que alimenta, en «{lines[its]['name']}», su positivo: lo que da {es} llega a {rest_es} por debajo de su masa, y lo puede estropear. "
            f"Lleva la masa de {es} a «{lines[its]['name']}», y su entrada " + (f"al positivo de {over_es}, con su fusible." if above else "a una alimentación que tenga ahí su negativo."),
            ("component", x), ("component", b), *(("pin", p) for p in takes), ("net", lines[own]["id"]), ("net", lines[its]["id"]))))
    return out


def _under_its_ground(c: Circuit):
    """What has its plus on the minus and its minus on the plus. What hangs from one that has it so gets it so as well, and its own wires are right:
    it is said of the first one, which is whose wires have to be changed; and of the battery, if nothing that hangs from it is right."""
    hung = {q for takes in _on_the_one_of_below(c).values() for q in takes}
    ways, under, minus = {}, {}, {}                                 # x → the pins of its supply whose voltage is known; those under its own ground; and the pins of this one
    for x, part in c.part.items():
        minus[x] = [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "ground"]
        through = part["kind"] in PASSES and len({c.node.of(p) for p in minus[x]}) == 1     # of a plug or a strip with its plus and its minus
        pins = [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power" and p not in c.gives and c.type[p] != "not_connected"] if part["kind"] != "battery" else []
        ground = {p: c.node.of(minus[x][0]) if through else c.ground_at(p) for p in pins}
        ways[x] = {p: volts for p in pins if ground[p] is not None and (volts := c.leans(c.node.of(p), ground[p]))}
        if low := [p for p, volts in ways[x].items() if p not in hung and over(0, volts[1]) and (c.pin[p]["level_v"] or 0) >= 0 and ground[p] in c.live]:
            under[x] = low
    hang, behind = {x: [] for x in under}, set()                    # x → those that get it by this one alone; and all of them
    for y in dict.fromkeys(owner(r) for r in _got_to(c)) if len(under) > 1 else ():
        if y in under and y not in behind and any(len({n for p in pins for n in c.on.get(p, ())}) > 1 or r in c.leads for r, pins in c.rails_of(y)):    # it goes on from there
            there = _got_to(c, y)
            hang[y] = [x for x in under if x != y and x not in behind and not any(c.rail[p] in there for p in under[x])]
            behind.update(hang[y])
    # with another way in that is right, it is one of a voltage under its ground, unless something that is not made for it hangs from there; and a strip of terminals takes it either way
    first = [x for x in under if x not in behind and (hang[x] or (len(under[x]) == len(ways[x]) and not all(p in c.goes_through and c.pin[p]["type"] == "passive" for p in under[x])))]
    batteries = [x for x, part in c.part.items() if part["kind"] == "battery" and any(p in c.on for p in c.pin_of[x])]
    # what a regulator feeds goes with the ground of this one, and says nothing of the battery
    straight = [x for x in ways if any(owner(q) in batteries for p in ways[x] for n in c.on[p] for q in c.sources(n))]
    if len(batteries) == 1 and first and all(x in under and len(under[x]) == len(ways[x]) for x in straight):
        there = _got_to(c, first[0]) if len(first) == 1 else {}     # one alone, and with its wires swapped the ground of what it feeds would be on the plus
        if len(first) > 1 or any(ways[x] and any(c.rail[p] in there for p in minus[x]) for x in ways if x not in under):
            first, hang = batteries, {batteries[0]: list(under)}
    for b in batteries if not first else ():                        # that of the motors, though the logic of their driver is fed by something else and is right: all that it feeds gets it under its ground
        fed = [(x, p) for x in ways for p in ways[x] if any(owner(q) == b for n in c.on[p] for q in c.sources(n))]
        if fed and _under_the_ground(c, b) and all(c.part[x]["kind"] in DRIVEN for x, _ in fed) and all(p in under.get(x, ()) and not UNDER.search(c.pin[p]["name"].upper()) for x, p in fed):
            first.append(b)
            hang[b] = list(dict.fromkeys(x for x, _ in fed))
    by = _got_to(c) if first else {}
    for x in first:
        through = c.part[x]["kind"] in PASSES
        pins = [p for y in (x, *hang[x]) for p in (*under.get(y, ()), *(minus[y] if c.part[y]["kind"] in PASSES else ()))]
        (en, es), (rest, rest_es) = both([c.name(x)]), both([c.name(y) for y in hang[x]] or [c.name(x)])
        ground = [p for p in minus[x] if through or x not in under or c.rail[p] in {c.ground_of(q) for q in under[x]}]
        feed, feed_es = ("of", "de") if x in batteries else ("that feed", "que alimentan a")
        burns = x in under and any(c.pin[p]["type"] != "passive" or p not in c.goes_through for p in under[x])
        plus = [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power" and (x not in under or p in under[x])]
        came = [[p for p in ps if x in batteries or by.get(c.rail[p]) in c.on[p]] or ps for ps in (plus, ground)]     # those by which it gets in, and not those by which it goes on
        yield x, [*pins, *(p for y in (x, *hang[x]) for p in minus[y])], _swap(*came), found(f"{en} has its supply the other way round: its plus is on the ground, and its ground on the plus. " + ("It may be damaged" + (f", and so may what hangs from it: {rest}" if hang[x] else "") if burns
                                                                                                                         else f"What hangs from it may be damaged: {rest}") + ". Swap the two wires" + (f" {feed} {en}, and no other ones." if hang[x] else "."),
                    f"{es} tiene la alimentación al revés: su positivo va a la masa, y su masa al positivo. " + ("Se puede estropear" + (f", y también lo que cuelga de ahí: {rest_es}" if hang[x] else "") if burns
                                                                                                             else f"Se puede estropear lo que cuelga de ahí: {rest_es}") + ". Cambia los dos hilos" + (f" {feed_es} {es}, y ningún otro." if hang[x] else "."),
                    ("component", x), *(("pin", p) for p in dict.fromkeys((*(under.get(x) or [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power"]), *ground))))


@rule("error")
def short_circuit(c: Circuit):
    """What gives voltage and its own ground on one line, with every fuse and contact closed. On the ground of another part, it is one supply on
    top of another, or one under the ground."""
    gives, takes, grounds, outs, there = (defaultdict(list) for _ in range(5))
    for p in c.supplies:
        gives[c.node.of(p)].append(p)
    for p, x in c.pin.items():
        if p in c.on and p not in c.goes_through:
            at = c.node.of(p)
            if x["function"] == "ground":
                grounds[at].append(p)
            elif x["type"] == "out":
                outs[at].append(p)
            elif x["function"] == "power" and p not in c.gives and c.type[p] != "not_connected":
                takes[at].append(p)
    for n in c.nets:
        there[c.node.of(n)].append(n)
    yield from c.put_right["short_circuit"]                         # what is the other way round: the rest is looked at as if it were not

    def own(p: str) -> list:
        """The grounds of its own part that this pin is one line with."""
        minus = c.ground_of(p)
        return [g for g in grounds.get(c.node.of(p), ()) if owner(g) == owner(p) and (minus is None or c.rail[g] == minus)]
    for at in list(dict.fromkeys((*gives, *takes, *outs))):
        (names, names_es), light = c.called(there[at]), [("net", n) for n in there[at]]
        if at in outs and at in grounds:
            en, es = both([c.name(x) for x in dict.fromkeys(map(owner, outs[at]))])
            its, its_es = ("it", "Sácala") if len(outs[at]) == 1 else ("them", "Sácalas")
            yield found(f"Short circuit: {few(outs[at], 4)}, by which {en} gives a voltage, is joined to the ground on {names}. It may burn {en}. Take {its} off that line.",
                        f"Cortocircuito: {few(outs[at], 4)}, por la que da voltaje {es}, está unida a la masa en {names_es}. Puede quemar {es}. {its_es} de esa línea.",
                        *(("pin", p) for p in (*outs[at], *grounds[at])), *light)
            c.shorted.add(at)
            c.seen("volts", *(p for n in there[at] for p in c.nets[n]["pins"]))
            c.seen("amps", *(w["id"] for w in c.wires_of(there[at])))
            continue
        low = [p for p in takes[at] if (c.pin[p]["level_v"] is None or c.pin[p]["level_v"] > 0) and own(p)]
        if low:
            of = dict.fromkeys(map(owner, low))
            en, es = both([c.name(x) for x in of])
            on = [n for n in c.whole.values() if c.node.of(n["id"]) == at and any(owner(p) in of and c.pin[p]["function"] == "ground" for p in n["pins"])]
            if on and all(_pole(c, n) == "power" for n in on):      # its ground is the one that is out of its place
                minus = [p for n in on for p in n["pins"] if owner(p) in of and c.pin[p]["function"] == "ground"]
                yield found(f"{few(minus, 4)}, the ground of {en}, is on its own supply, {names}: it gets no voltage, and what goes back by there is a short circuit. Take it to the ground.",
                            f"{few(minus, 4)}, la masa de {es}, está en su propia alimentación, {names_es}: no le llega voltaje, y lo que vuelva por ahí es un cortocircuito. Llévala a la masa.",
                            *(("pin", p) for p in (*low, *minus)), *light)
            else:
                yield found(f"{few(low, 4)}, by which {en} takes its supply, is on its own ground, {names}: it gets no voltage, and as soon as something feeds it, it is a short circuit. Take it to its supply.",
                            f"{few(low, 4)}, por la que se alimenta {es}, está en su propia masa, {names_es}: no le llega voltaje, y en cuanto algo la alimente será un cortocircuito. Llévala a su alimentación.",
                            *(("pin", p) for p in low), *light)
            c.seen("volts", *low)
        fed = [q for q in gives[at] for p in outs[at] if c.rail[q] != c.rail[p]]
        if fed:
            c.shorted.add(at)
            en, es = both([c.name(x) for x in dict.fromkeys(map(owner, outs[at]))])
            yield found(f"{few(outs[at], 4)}, an output of {en}, is joined to a supply on {names}: each time it says 0 it is a short circuit, and it may be damaged. Take it off that line.",
                        f"{few(outs[at], 4)}, una salida de {es}, está unida a una alimentación en {names_es}: cada vez que dice 0 hay un cortocircuito, y se puede estropear. Sácala de esa línea.",
                        *(("pin", p) for p in dict.fromkeys((*outs[at], *fed))), *light)
    for together in c.round:
        who = sorted({owner(m) for m in together})
        en, es = both([c.name(x) for x in who])
        yield found(f"Short circuit: {en} are one on top of the other in a ring, the plus of each one on the minus of the next. Open it: the first plus and the last minus are the two ways out.",
                    f"Cortocircuito: {es} están una encima de otra en anillo, el positivo de cada una en el negativo de la siguiente. Ábrelo: el primer positivo y el último negativo son las dos salidas.",
                    *(("component", x) for x in who))
    yield from _by_diodes(c, gives, grounds)
    yield from _out_of_place(c)


def _out_of_place(c: Circuit):
    """The phases of a motor, and the lines of a bus, that are on a supply or on a ground, past its plugs and its fuses. A button that takes one to
    the ground is right, and so is a pin of another kind: it is tied to say 0 or 1."""
    motors, buses = defaultdict(list), defaultdict(list)
    for n in c.whole.values():
        for p in n["pins"] if n["function"] in ("power", "ground") else ():
            x = c.pin[p]
            if x["type"] == "not_connected" or p in c.goes_through:
                continue
            if x["function"] == "phase" and c.kind(p) in MOTORS:
                motors[owner(p)].append((p, n))
            elif x["type"] != "out" and (x["role"] in ONE_OF_TWO or x["function"] in ("servo", "rs485")):
                buses[owner(p), n["function"]].append((p, n))
    for x, there in motors.items():
        if len({c.rail[p] for p in c.pin_of[x] if c.pin[p]["function"] == "phase"}) < 3:
            continue                                                # one with two wires goes on a supply
        (en, es), pins, nets = both([c.name(x)]), [p for p, _ in there], list(dict.fromkeys(n["id"] for _, n in there))
        c.seen("volts", *pins)
        c.seen("phase", x)
        c.seen("amps", *(w["id"] for w in c.wires_of(m for m in c.nets if c.line(m) in nets)))
        through = {n["function"] for _, n in there} == {"power", "ground"}
        yield found(f"{en} has {few(pins, 4)}, of its phases, on {c.called(nets)[0]}: " + ("the current goes from the plus to the ground by its windings, which are a short circuit, and it may burn. " if through else
                    "it does not turn, and with another phase on the other pole it is a short circuit. ") + "Take each phase of the motor to an output of its driver, and nowhere else.",
                    f"{es} tiene {few(pins, 4)}, de sus fases, en {c.called(nets)[1]}: " + ("la corriente va del positivo a la masa por su bobinado, que es un cortocircuito, y se puede quemar. " if through else
                    "no gira, y con otra fase en el otro polo es un cortocircuito. ") + "Lleva cada fase del motor a una salida de su driver, y a ningún otro sitio.",
                    ("component", x), *(("pin", p) for p in pins), *(("net", n) for n in nets))
    for (x, function), there in buses.items():
        there = [(p, n) for p, n in there if not ((volts := c.gets(p)) and c.pin[p]["max_v"] is not None and over(volts[1], c.pin[p]["max_v"]))]    # that, `level_too_high` says
        if not there:
            continue
        (en, es), pins, nets = both([c.name(x)]), [p for p, _ in there], list(dict.fromkeys(n["id"] for _, n in there))
        what, what_es = ("a ground", "una masa") if function == "ground" else ("a supply", "una alimentación")
        yield found(f"{few(pins, 4)} of {en}, of a bus, {'is' if len(pins) == 1 else 'are'} on {c.called(nets)[0]}, which is {what}: that bus always says the same, and nobody can talk on it. Take it to the line of its bus.",
                    f"{few(pins, 4)} de {es}, de un bus, {'está' if len(pins) == 1 else 'están'} en {c.called(nets)[1]}, que es {what_es}: ese bus dice siempre lo mismo, y no puede hablar nadie. Llévala a la línea de su bus.",
                    *(("pin", p) for p in pins), *(("net", n) for n in nets))


def _by_diodes(c: Circuit, gives: dict, grounds: dict):
    """A diode, or several one after another, by which a supply goes back to its minus with nothing in between."""
    ahead, said = defaultdict(list), set()
    for a, after in c.leads.items():
        for b in after:
            ahead[c.node.of(a)].append((c.node.of(b), a, b))
    for start in [at for at, pins in gives.items() if pins and at in ahead]:
        left, way = [start], {start: ()}
        for at in left:                                             # it grows as it is gone through
            for to, a, b in ahead.get(at, ()):
                if to in way:
                    continue
                way[to] = (*way[at], (a, b))
                volts = c.volts_between(start, to) if to in grounds else None
                if volts and over(volts[0], 0):
                    who = dict.fromkeys(owner(a) for a, _ in way[to])
                    if (who := tuple(who)) in said:
                        continue
                    said.add(who)
                    (en, es), plus, alone = both([c.name(x) for x in who]), few(gives[start], 2), all(c.part[x]["kind"] in PASSES for x in who)
                    do, do_es = ("Turn it round: then it only takes away what a coil gives back.", "Dale la vuelta: entonces solo se lleva lo que devuelve una bobina.") if alone else \
                        (f"Take {b} off the ground.", f"Saca {b} de la masa.")
                    yield found(f"Short circuit through {en}: it lets the current through from {plus} to the ground. {do}", f"Cortocircuito por {es}: deja pasar la corriente de {plus} a la masa. {do_es}",
                                *(("component", x) for x in who), *(("pin", p) for pair in way[to] for p in pair))
                elif to not in gives:
                    left.append(to)


NAMED = {"power": ("a supply", "una alimentación"), "ground": ("a ground", "una masa"), "phase": ("a phase of a motor", "una fase de un motor"), "control": ("a control line", "una línea de control"),
         "analog": ("an analog line", "una línea analógica"), "gpio": ("a GPIO line", "una línea de GPIO"), "pwm": ("a PWM line", "una línea de PWM"), "servo": ("a servo line", "una línea de servo")}


def kind_of_line(function: str) -> tuple[str, str]:
    """What a line is written as, as the page calls it, and not by the word of the file."""
    return NAMED.get(function) or (f"a line of {BUS_NAMES[function]}", f"una línea de {BUS_NAMES[function]}")


def _written_as_another(c: Circuit):
    """A line that is written as one thing and is another by its pins. The rules go by the pins; who reads the drawing, by what is written."""
    wrong = {c.node.of(p) for p in c.turned} | c.shorted            # what is on them is not what should be there, and it is said
    wrong |= {c.node.of(n) for n in c.nets if _mixed(c, [n])[0]}
    for n in c.whole.values():
        written, is_a = c.written[n["id"]], c.misread.get(n["id"])
        if is_a is None or c.node.of(n["id"]) in wrong or any(c.pin[p]["function"] == written for p in n["pins"] if p not in c.goes_through) or (is_a == "power" and any(c.pin[p]["function"] == "power" and p not in c.supplies and p not in c.goes_through for p in n["pins"])):
            continue                                                # of what takes a supply from it, below; and one that takes a pin to the plus or to the ground, or that is on it by mistake, is of whoever drew it
        if written in PLAIN and (rest := [p for p in n["pins"] if p not in c.gives and c.pin[p]["function"] != is_a]) and all(c.type[p] == "in" and c.pin[p]["function"] not in CATEGORIES for p in rest):
            continue                                                # it only tells some pins 1 or 0, like the one that chooses an address
        (en, es), signal = kind_of_line(is_a), {written, is_a}.isdisjoint(CATEGORIES)
        was, was_es = kind_of_line(written)
        yield found(f"«{n['name']}» is written as {was}, and by its pins it is {en}. " + ("Write it as what it is." if signal else "It has been looked at as what it is: write it so."),
                    f"«{n['name']}» está escrita como {was_es}, y por sus patillas es {es}. " + ("Escríbela como lo que es." if signal else "Se ha mirado como lo que es: escríbela así."),
                    ("net", n["id"]), level="info" if signal else "warning")


@rule("error")
def supply_on_another_line(c: Circuit):
    """What takes its supply from a line that is not written as one. By its pins it is a supply, and it is looked at as one; if what feeds it is a pin
    of a signal, here. And any other line that is written as what it is not."""
    yield from _written_as_another(c)
    for n in c.whole.values():
        takes = [p for p in n["pins"] if c.pin[p]["function"] == "power" and p not in c.goes_through and p not in c.gives and c.type[p] != "not_connected"]
        written = c.written[n["id"]]
        if not takes or written == "power" and n["function"] == "power" or n["function"] == "ground" or c.turned.intersection(takes):
            continue                                                # if it is the other way round, it is said there
        if written not in (*PLAIN, "power", "ground") and any(c.pin[p]["function"] == written for p in n["pins"] if p not in c.goes_through):
            if any(p in c.supplies for p in c.on_node(n["id"])):
                continue                                            # it is of a bus or of a motor, and there is a supply on it: `short_circuit` says it, and it is not to be written so
            (en, es), one = both([c.name(x) for x in dict.fromkeys(map(owner, takes))]), len(takes) == 1
            what, what_es = ("a phase of a motor, which goes to the plus and to the minus thousands of times a second", "una fase de un motor, que va al positivo y al negativo miles de veces por segundo") if written == "phase" else \
                ("a line of data, which goes to 0 with each message", "una línea de datos, que se va a 0 con cada mensaje")
            c.seen("volts", *takes)
            c.seen("amps", *(w["id"] for w in c.wires_of([n["id"]])))
            yield found(f"{few(takes, 4)}, by which {en} {'takes its' if one else 'take their'} supply, {'is' if one else 'are'} on «{n['name']}», {what}: it does not feed anything. Take {'it' if one else 'them'} to a supply, and look at whether another wire of that plug is changed over too.",
                        f"{few(takes, 4)}, por {'la' if one else 'las'} que se alimenta{'' if one else 'n'} {es}, {'está' if one else 'están'} en «{n['name']}», {what_es}: no alimenta a nadie. {'Llévala' if one else 'Llévalas'} a una alimentación, y mira si hay otro hilo de ese enchufe cambiado.",
                        *(("pin", p) for p in takes), ("net", n["id"]))
            continue
        who = dict.fromkeys(map(owner, takes))
        (en, es), light = both([c.name(x) for x in who]), (*(("pin", p) for p in takes), ("net", n["id"]))
        if n["function"] == "power":
            yield found(f"{en} {'takes its' if len(who) == 1 else 'take their'} supply from «{n['name']}», which is written as {kind_of_line(written)[0]}. By its pins it is a supply, and it has been looked at as one: "
                        "write it as a supply, for whoever reads it not to take it for another thing.",
                        f"{es} {'toma su' if len(who) == 1 else 'toman su'} alimentación de «{n['name']}», escrita como {kind_of_line(written)[1]}. Por sus patillas es una alimentación, y como tal se ha mirado: "
                        "escríbela como alimentación, para que quien la lea no la tome por otra cosa.", *light, level="warning")
            continue
        c.seen("volts", *takes)
        by = [p for p in n["pins"] if c.pin[p]["type"] in ("out", "bidir") and c.pin[p]["function"] not in CATEGORIES and owner(p) not in who]
        if len(by) != 1:
            yield found(f"{en} {'takes its' if len(who) == 1 else 'take their'} supply from «{n['name']}», which no supply feeds, but signal pins: {few(by, 4) or 'its own'}. How much they give between them is not known. "
                        "Feed it from a supply.",
                        f"{es} {'toma su' if len(who) == 1 else 'toman su'} alimentación de «{n['name']}», a la que no da voltaje ninguna alimentación, sino patillas de señal: {few(by, 4) or 'las suyas'}. No se sabe "
                        "cuánto dan entre todas. Aliméntalo de una alimentación.", *light, always=True)
            continue
        pin, (giver, giver_es) = c.pin[by[0]], both([c.name(owner(by[0]))])     # fed by a signal pin: it can be, if it takes very little
        asks = [c.own(x, n["id"]) for x in who]
        amps, sure, most = sum(a for a, _ in asks), all(k for _, k in asks), pin["max_a"]
        if sure:
            for w in c.wires_of([n["id"]]):
                c.holds("amps", w["id"], amps, _stands(w))
        short = most is not None and over(amps, most)
        told = short and len(who) == 1                              # of the voltage and of the current what to do is the same: it is said once
        alone = True
        for x in who if pin["level_v"] is not None else ():
            low, high = c.figure(x, "supply_min_v"), c.figure(x, "supply_max_v")
            if (low is not None and over(low, pin["level_v"])) or (high is not None and over(pin["level_v"], high)):
                (en1, es1), needs = both([c.name(x)]), (f"at least {low:g} V", f"al menos {low:g} V") if low is not None and over(low, pin["level_v"]) else \
                    (f"up to {high:g} V", f"como mucho {high:g} V")
                yield found(f"{en1} takes its supply from «{pin['name']}» of {giver}, which gives {pin['level_v']:g} V, and it needs {needs[0]}." +
                            (f" Nor would it be enough: it may ask for {ampere(amps, True)}, and a signal pin gives {ampere(most, True)}." if told else "") + " Feed it from a supply of that voltage.",
                            f"{es1} toma su alimentación de «{pin['name']}» de {giver_es}, que da {pin['level_v']:g} V, y necesita {needs[1]}." +
                            (f" Tampoco bastaría: puede pedir {ampere(amps, True)}, y una patilla de señal da {ampere(most, True)}." if told else "") + " Aliméntalo de una alimentación de ese voltaje.", *light, ("pin", by[0]))
                alone = False
        if short and (alone or not told):
            yield found(f"{en} may ask for {ampere(amps, True)} and «{pin['name']}» of {giver}, a signal pin, gives {ampere(most, True)}. Feed it from a supply.",
                        f"{es} puede pedir {ampere(amps, True)} y «{pin['name']}» de {giver_es}, una patilla de señal, da {ampere(most, True)}. Aliméntalo de una alimentación.", *light, ("pin", by[0]))
        elif not short and (most is None or not sure or pin["level_v"] is None):
            yield found(f"{en} takes its supply from «{pin['name']}» of {giver}, a signal pin, which gives very little, and it is not known whether it is enough: what the one gives, or what the "
                        "other takes, is missing. Feed it from a supply, or write those figures.",
                        f"{es} toma su alimentación de «{pin['name']}» de {giver_es}, una patilla de señal, que da muy poco, y no se sabe si basta: falta lo que da la una, o lo que pide "
                        "el otro. Aliméntalo de una alimentación, o escribe esas cifras.", *light, ("pin", by[0]), level="warning")


def _only_listen(c: Circuit) -> list:
    """[(a line of a serial port where there are only RX, those)]."""
    return [(nets[0], pins) for nets, pins in role(c, "rx") if len({owner(p) for p in pins}) > 1 and any(c.nets[n]["function"] == "uart" for n in nets)
            and not any(c.role[p] == "tx" or x["type"] == "out" for p, x in c.pins_of(nets))]


@rule("error")
def output_against_output(c: Circuit):
    chosen = {x for x, part in c.part.items() if any(p["role"] == "cs" for p in part["pins"])}
    crossed = _crossed_to_its_transceiver(c)
    for nets in c.buses.values():
        if all(c.nets[n]["function"] == "power" for n in nets) or nets[0] in crossed:
            continue                                                # `short_circuit` looks at them, and `bus_lines_crossed`
        phases = any(c.nets[n]["function"] == "phase" for n in nets)
        # The MISO of a chip that is not chosen lets the line go: `spi_cs_shared` says when two are chosen at once
        outs = [p for p, x in c.pins_of(nets) if x["type"] == "out" and not (x["role"] == "miso" and owner(p) in chosen)]
        if phases and len({c.rail[p] for p in outs}) > 1:
            en, es = both([c.name(x) for x in dict.fromkeys(map(owner, outs))])
            yield found(f"{few(outs, 4)}, outputs of {en}, are joined on «{c.nets[nets[0]]['name']}»: as soon as they turn the motor, one is on the plus and the other on the minus, and they "
                        "may be damaged. Take each phase of a motor to one output of one driver.",
                        f"{few(outs, 4)}, salidas de {es}, están unidas en «{c.nets[nets[0]]['name']}»: en cuanto mueven el motor, una está en el positivo y la otra en el negativo, y se "
                        "pueden estropear. Lleva cada fase de un motor a una salida de un driver.", *(("pin", p) for p in outs))
        elif not phases and len({owner(p) for p in outs}) > 1:
            en, es = both([c.name(owner(p)) for p in outs])
            tx = all(c.role[p] == "tx" for p in outs)
            deaf = [(n, pins) for n, pins in _only_listen(c) if {owner(p) for p in pins} <= set(map(owner, outs))] if tx else []
            also, also_es = (f" On {c.called([n for n, _ in deaf])[0]} they only listen, because of the same.", f" En {c.called([n for n, _ in deaf])[1]} solo escuchan, por lo mismo.") if deaf else ("", "")
            yield found(f"The outputs of {en} are joined on «{c.nets[nets[0]]['name']}»: when one says 1 and the other 0, they fight and may be damaged. "
                        + ("The TX of each one goes to the RX of the other: change the two wires over at one end." + also if tx else "Leave only one output on this line."),
                        f"Las salidas de {es} están unidas en «{c.nets[nets[0]]['name']}»: cuando una dice 1 y la otra 0, se pelean y se pueden estropear. "
                        + ("La TX de cada una va a la RX de la otra: cambia los dos hilos en un extremo." + also_es if tx else "Deja una sola salida en esta línea."),
                        *(("pin", p) for p in (*outs, *(p for _, pins in deaf for p in pins))))
    yield from _motors(c)


def _motors(c: Circuit):
    """A motor with several phases on one line, or with each one from another driver. That one is on a supply is said by `short_circuit`."""
    for x, part in c.part.items():
        at, by = defaultdict(dict), {}                              # what is one line → the phases of this motor on it, one for each rail; the drivers they come from
        for p in c.pin_of[x] if part["kind"] in MOTORS else ():
            for n in c.on.get(p, ()) if c.pin[p]["function"] == "phase" else ():
                if c.nets[n]["function"] not in ("power", "ground"):
                    at[c.bus_of.of(n)].setdefault(c.rail[p], p)
        if len({c.rail[p] for p in c.pin_of[x] if c.pin[p]["function"] == "phase"}) < 3:
            continue
        for line, there in at.items():
            by.update((owner(p), p) for p, y in c.pins_of(c.buses[line]) if y["type"] == "out")
            if len(there) > 1:
                pins, (en, es) = list(there.values()), both([c.name(x)])
                (name, name_es) = c.called(c.buses[line][:1])
                yield found(f"{few(pins, 4)}, phases of {en}, are on one line, {name}: it does not turn, and the output of its driver gives what several of them take. Take each phase to an output of its own.",
                            f"{few(pins, 4)}, fases de {es}, están en una sola línea, {name_es}: no gira, y la salida de su driver da lo que toman varias. Lleva cada fase a una salida para ella sola.",
                            ("component", x), *(("pin", p) for p in pins), ("net", c.buses[line][0]))
        if len(by) > 1 and all(len({owner(p) for p, y in c.pins_of(c.buses[line]) if y["type"] == "out"}) < 2 for line in at):
            (en, es), (who, who_es) = both([c.name(x)]), both([c.name(y) for y in by])
            yield found(f"The phases of {en} come from several drivers, {who}: each one only knows of its own, so the motor does not turn, and nobody measures all that goes through it. Take the three to the outputs of one.",
                        f"Las fases de {es} vienen de varios drivers, {who_es}: cada uno solo sabe de las suyas, así que el motor no gira, y nadie mide todo lo que pasa por él. Lleva las tres a las salidas de uno solo.",
                        ("component", x), *(("component", y) for y in by), *(("pin", p) for p in by.values()))


@rule("error")
def bus_lines_crossed(c: Circuit):
    yield from c.put_right["bus_lines_crossed"]
    one = _one_line(c)
    yield from (said for *_, said in _crossings(c, one))
    yield from _two_buses(c, one)
    yield from _beside_its_bus(c)
    crossed = _crossed_to_its_transceiver(c)
    if crossed:
        pins = [p for ps in crossed.values() for p in ps]
        (en, es), (names, names_es) = both([c.name(x) for x in dict.fromkeys(map(owner, pins))]), c.called(crossed)
        yield found(f"On {names}, the TX of {en} is joined to an RX: the TX of a CAN controller goes to the TX of its transceiver, and its RX to its RX, and not as in a serial port. As it is, two outputs push against each other. Change the two wires over at one end.",
                    f"En {names_es}, la TX de {es} está unida a una RX: la TX de un controlador CAN va a la TX de su transceptor, y su RX a su RX, y no como en un puerto serie. Tal como está, dos salidas se pelean. Cambia los dos hilos en un extremo.",
                    *(("pin", p) for p in pins), *(("net", n) for n in crossed))


def _to_a_transceiver(c: Circuit, nets: list) -> bool:
    """Whether this line is one of the two between a CAN controller and its transceiver, by what its pins say that they are: it is no serial port, and it goes TX with TX."""
    return any(c.role[p] in ("tx", "rx") and x["function"] == "can" for p, x in c.pins_of(nets))


def _one_talks_to_the_rest(c: Circuit, nets: list) -> bool:
    """Whether one part gives on this line and the others take, by the type of their pins: the TXD of a transceiver of RS485, or of a module that is called by what goes to it, is an input, and a TX goes to it."""
    ends = [(owner(p), x["type"]) for p, x in c.pins_of(nets) if c.role[p] in ("tx", "rx")]
    return len(ends) > 1 and len({who for who, _ in ends}) == len(ends) and sorted(way for _, way in ends) == [*["in"] * (len(ends) - 1), "out"]


def _crossed_to_its_transceiver(c: Circuit) -> dict:
    """line → its TX and RX pins, of those of a CAN controller and its transceiver that are changed over."""
    out = {}
    for nets in c.buses.values():
        ends = [p for p, _ in c.pins_of(nets) if c.role[p] in ("tx", "rx")]
        if len({c.role[p] for p in ends}) == 2 and len({owner(p) for p in ends}) > 1 and _to_a_transceiver(c, nets):
            out[nets[0]] = ends
    return out


def _beside_its_bus(c: Circuit):
    """A pin that only says 1 or 0, such as a reset, on the line of a serial port, when its part has another one for that which is on none of its lines: the wire is on the pin beside.
    Of the other buses, `_two_buses` says it: of a serial port, any pin that a program moves may be."""
    on = defaultdict(set)                                           # a part → its pins that are on a line of a serial port
    for n in c.nets.values():
        for p in n["pins"] if n["function"] == "uart" else ():
            on[owner(p)].add(p)
    for x, pins in on.items():
        for p in [p for p in pins if c.pin[p]["function"] == "control" and c.pin[p]["type"] in ("in", "out") and c.role[p] is None]:
            rails = {c.rail[q] for q in pins}
            free = [q for q in c.pin_of[x] if c.pin[q]["function"] == "uart" and c.rail[q] not in rails]
            if not free:
                continue
            (en, es), n = both([c.name(x)]), next(c.nets[k] for k in c.on[p] if c.nets[k]["function"] == "uart")
            yield found(f"The wire of «{n['name']}», of a serial port, gets to {en} by {p}, which is no pin of one, and {few(free, 2)} of {en}, which {'is' if len(free) == 1 else 'are'}, on no line of it. Take that wire to its pin.",
                        f"El hilo de «{n['name']}», de un puerto serie, llega a {es} por {p}, que no es una patilla de eso, y {few(free, 2)} de {es}, que sí {'lo es' if len(free) == 1 else 'lo son'}, no {'está' if len(free) == 1 else 'están'} en ninguna de sus líneas. Lleva ese hilo a su patilla.",
                        ("component", x), ("pin", p), ("net", n["id"]), level="warning")


def _crossed_buses(c: Circuit) -> list:
    """The same as `_turned`, of the lines of a bus that are crossed at one part alone, by two pins of each of its plugs."""
    for who, lines, said in _crossings(c, _one_line(c)) if any(n["function"] in BUS_NAMES for n in c.nets.values()) else ():
        ways = [{p.rpartition(".")[0]: p for p in pins} for _, _, pins in lines]
        if len(who) == 1 and len(lines) == 2 and ways[0].keys() == ways[1].keys() and all(len(w) == len(pins) for w, (*_, pins) in zip(ways, lines)):
            return [(next(iter(who)), [p for w in ways for p in w.values()], {a: b for one, other in (ways, ways[::-1]) for plug, a in one.items() for b in [other[plug]]}, said)]
    return []


def _one_line(c: Circuit) -> dict:
    """What is one line of a signal → its nets."""
    line = Joined()                                                 # a line goes on through the pins that do not say what they are, those of a plug
    for pins in c.with_rail.values():
        nets = [n for p in pins if c.pin[p]["role"] is None for n in c.on.get(p, ()) if c.nets[n]["function"] not in ("power", "ground")]
        if nets:
            line.join(nets)
    one = defaultdict(list)
    for n in c.nets:
        one[line.of(n)].append(n)
    return one


def _crossings(c: Circuit, one: dict):
    """(at what parts, on what lines, what is said) of the lines of a bus that are joined to another one of it."""
    crossed = defaultdict(list)
    for nets in one.values():
        for bus, roles in TOGETHER:
            pins = {r: [p for p, _ in c.pins_of(nets) if c.role[p] == r] for r in roles}
            who = {r: {owner(p) for p in ps} for r, ps in pins.items() if ps}
            if len(who) > 1:
                most = max(len(xs) for xs in who.values())
                kept = [r for r, xs in who.items() if len(xs) == most]
                odd = [r for r in who if r not in kept] or kept     # one against one: nobody knows which of the two is wrong
                crossed[bus, frozenset(x for r in odd for x in who[r])].append((nets, list(who), [p for r in odd for p in pins[r]]))
    for (bus, who), lines in crossed.items():
        en, es = both([c.name(x) for x in sorted(who)])
        names = Counter(c.nets[nets[0]]["name"] for nets, *_ in lines)      # two stretches of one name are told apart by their pins
        joined = [(name, "" if names[name] == 1 else f" ({few(pins, 2)})", *([CALLED.get(r, r.upper()) for r in roles])) for nets, roles, pins in lines for name in [c.nets[nets[0]]["name"]]]
        said, said_es = some([(f"on «{name}»{at}, {' with '.join(roles)}", f"en «{name}»{at}, {' con '.join(roles)}") for name, at, *roles in joined])
        pins = [p for _, _, pins in lines for p in pins]
        uses = [p for p in dict.fromkeys(pins) if c.role[p] != c.pin[p]["role"] and bus != "RS485"]      # who reads it does not find it in the name of the pin
        by, by_es = some([(f"{p} («{c.pin[p]['name']}») is {c.role[p].upper()}", f"{p} («{c.pin[p]['name']}») es {c.role[p].upper()}") for p in uses]) if uses else ("", "")
        by, by_es = (f" By the other uses that its sheet gives it, {by}.", f" Por los otros usos que le da su hoja, {by_es}.") if uses else ("", "")
        do, do_es = (f" Change its two wires over at {en}.", f" Cambia sus dos hilos en {es}.") if len(who) == 1 else (" Change the two wires over at one end, and only at one.", " Cambia los dos hilos en un extremo, y solo en uno.")
        named = bus == "RS485" and len({c.components[owner(p)]["part"] for nets, _, _ in lines for p, _ in c.pins_of(nets) if c.role[p]}) > 1
        if named:                                                   # of two makers, A may be B
            by, by_es = " Not all the makers call them the same: look in the two sheets which one is over the other when nobody talks.", " No todos los fabricantes las llaman igual: mira en las dos hojas cuál queda por encima cuando no habla nadie."
            do, do_es = " If they are the other way round, change the two wires over at one end.", " Si están al revés, cambia los dos hilos en un extremo."
        yield who, lines, found(f"The {bus} lines are crossed at {en}: {said}. Each one goes only to its own.{by}{do}",
                    f"Las líneas {bus} están cruzadas en {es}: {said_es}. Cada una va solo con la suya.{by_es}{do_es}",
                    *(("pin", p) for p in pins), *(("net", n) for nets, _, _ in lines for n in nets), level="warning" if named else None)


def _mixed(c: Circuit, nets: list) -> tuple[list, str, list]:
    """(the pins of a bus that are on a line of another one, or on a phase; what this is; those that are right there). One whose sheet gives it the other use is right,
    and so is one of I2C on a line of SPI: many sensors speak both, and what their pins say is one of them."""
    of = defaultdict(list)
    for p, x in c.pins_of(nets):
        if x["type"] != "not_connected" and p not in c.goes_through and (x["function"] in BUS_NAMES or x["function"] == "phase"):
            of["uart" if x["function"] in SERIAL else x["function"]].append(p)
    if len(of) == 1 and next(iter(of)) in ("can", "usb", "i2c"):    # it does not say 0 or 1, as an input that turns something off asks for
        there = [p for p, x in c.pins_of(nets) if x["function"] == "control" and p not in c.goes_through and x["type"] != "not_connected"]
        odd = [p for ps in of.values() for p in ps if not c.can_be(p, "control")]
        if "i2c" in of and (len({owner(p) for p in of["i2c"]}) > 1 or {owner(p) for p in odd} & {owner(p) for p in there}):
            return [], "", []                                       # the address of many sensors is chosen by joining a pin of theirs to a line of the bus
        return (odd, "control", there) if there and odd else ([], "", [])
    if len(of) < 2 or of.keys() == {"i2c", "spi"}:
        return [], "", []
    most = "phase" if "phase" in of else max(sorted(of), key=lambda f: len({owner(p) for p in of[f]}))
    return [p for f, ps in of.items() if f != most and not any(c.can_be(q, f) for q in of[most]) for p in ps if most == "phase" or not c.can_be(p, most)], most, of[most]


def _two_buses(c: Circuit, one: dict):
    for nets in one.values():
        odd, most, there = _mixed(c, nets)
        if not odd:
            continue
        (en, es), (name, name_es) = both([c.name(x) for x in dict.fromkeys(map(owner, odd))]), c.called(nets)
        what, where = "/".join(dict.fromkeys(BUS_NAMES[c.pin[p]["function"]] for p in odd)), BUS_NAMES.get(c.pin[there[0]]["function"], "control")
        its, its_es, alone = "its" if len(odd) == 1 else "their", "su" if len(odd) == 1 else "sus", len(odd) == 1
        yield found(f"{few(odd, 4)} of {en}, of {what}, {'is' if alone else 'are'} on {name}, " + ("a phase of a motor: it gets all the voltage of the motor, thousands of times a second, and nobody can talk there."
                                                                                                  if most == "phase" else f"with {few(there, 2)}, of {where}: they do not understand each other, and nobody can talk there.")
                    + f" Take {'it' if alone else 'them'} to the line of {its} bus.",
                    f"{few(odd, 4)} de {es}, de {what}, {'está' if alone else 'están'} en {name_es}, " + ("una fase de un motor: le llega todo el voltaje del motor, miles de veces por segundo, y ahí no puede hablar nadie."
                                                                                                         if most == "phase" else f"con {few(there, 2)}, de {where}: no se entienden, y ahí no puede hablar nadie.")
                    + f" {'Llévala' if alone else 'Llévalas'} a la línea de {its_es} bus.",
                    *(("pin", p) for p in odd), *(("net", n) for n in nets))


@rule("error")
def uart_not_crossed(c: Circuit):
    fight = [{owner(p) for p in pins} for nets, pins in role(c, "tx") if sum(x["type"] == "out" for _, x in c.pins_of(nets)) > 1]     # `output_against_output` has said it of these
    for wanted, other in (("rx", "tx"), ("tx", "rx")):
        for nets, same in role(c, wanted):
            pins, name = c.pins_of(nets), c.nets[nets[0]]["name"]
            if _to_a_transceiver(c, nets) or _one_talks_to_the_rest(c, nets) or len({owner(p) for p in same}) < 2 or any(c.role[p] == other for p, _ in pins) or sum(x["type"] == "out" for _, x in pins) > 1:
                continue                                            # two that push are of `output_against_output`
            if wanted == "rx" and any({owner(p) for p in same} <= who for who in fight) and nets[0] in {n for n, _ in _only_listen(c)}:
                continue
            uart = any(c.nets[n]["function"] == "uart" for n in nets)
            if not uart and any(c.role[p] != wanted for p, _ in pins):
                continue                                            # pins that can be of a port, used for another thing
            en, es = both([c.name(owner(p)) for p in same])
            sure = uart or all(x["type"] == "in" for _, x in pins)
            what, what_es = ("only listen: nobody talks", "solo escuchan: no habla nadie") if wanted == "rx" else ("only talk: nobody listens", "solo hablan: no escucha nadie")
            if sure:
                yield found(f"On «{name}», {en} {what}. The TX of each one goes to the RX of the other: change the two wires over at one end.",
                            f"En «{name}», {es} {what_es}. La TX de cada una va a la RX de la otra: cambia los dos hilos en un extremo.", *(("pin", p) for p in same), always=True)
            else:
                yield found(f"«{name}» joins the {wanted.upper()} of {en}: if it is a serial port, they {what}, and the TX of each one goes to the RX of the other: change the two wires over at one end.",
                            f"«{name}» une las {wanted.upper()} de {es}: si es un puerto serie, {what_es}, y la TX de cada una va a la RX de la otra: cambia los dos hilos en un extremo.",
                            *(("pin", p) for p in same), level="warning", always=True)


def _on_i2c(c: Circuit):
    """Each I2C bus. A pin that is SDA on I2C may be MISO on SPI: what its line is written as goes first."""
    for nets, pins in role(c, "sda"):
        if not any(c.nets[n]["function"] in OTHER_BUS for n in nets) and not any(c.role[p] in BUSES["SPI"] for p, _ in c.pins_of(nets)):
            yield nets, sorted({owner(p) for p in pins})


@rule("error")
def i2c_address_twice(c: Circuit):
    for nets, who in _on_i2c(c):
        at, blind = defaultdict(list), []
        for x in who:
            i2c = c.part[x]["electrical"]["i2c"]
            if i2c and i2c["addresses"]:
                at[c.components[x]["settings"].get("i2c_address", i2c["default_address"])].append(x)
            elif not i2c and c.part[x]["kind"] not in (*HANDS_ON, *COMPUTERS):       # a computer asks the others, and has no address
                blind.append(x)
        if blind and len(blind) + sum(map(len, at.values())) > 1:
            c.lack("i2c_address", *blind)
        for address, same in at.items():
            if len(same) > 1:
                en, es = both([c.name(x) for x in same])
                yield found(f"{en} have the same address, 0x{address:02X}, on the same I2C bus: they answer at once. Change it in one, or use another bus.",
                            f"{es} tienen la misma dirección, 0x{address:02X}, en el mismo bus I2C: contestan a la vez. Cámbiala en uno, o usa otro bus.",
                            *(("component", x) for x in same), *(("net", n) for n in nets))


@rule("error")
def i2c_no_pullup(c: Circuit):
    yield from _too_strong(c)
    for nets, _ in _on_i2c(c):
        pins = c.pins_of(nets)
        if not _pull_ups(c, nets):
            level = min((x["level_v"] for _, x in pins if x["level_v"]), default=None)
            to, to_es = (f"to {level:g} V, the lowest of those its pins work at", f"a {level:g} V, el más bajo de los que usan sus patillas") if level else \
                ("to the supply of the pins of that bus, and not to a higher one", "a la alimentación de las patillas de ese bus, y no a una más alta")
            yield found(f"«{c.nets[nets[0]]['name']}» has no pull-up resistor that TALOS knows of: an I2C line only gets to 1 through one. Put one from SDA and another from SCL {to}; of 2.2 to 10 kilohms, as a rule (assumed: it "
                        "depends on its speed and its length). If a part of that bus already has them, or you solder them on it, write it there, with its ohms.",
                        f"«{c.nets[nets[0]]['name']}» no tiene ninguna resistencia de pull-up que TALOS conozca: una línea I2C solo llega a 1 por ella. Pon una de SDA y otra de SCL {to_es}; de 2,2 a 10 kiloohmios, por norma general (supuesto: "
                        "depende de su velocidad y su largo). Si una pieza de ese bus ya las tiene, o se las sueldas, escríbelo en ella, con sus ohmios.",
                        *(("net", n) for n in nets), always=True)


def _too_strong(c: Circuit):
    """All the pull-ups of a line at once: each part adds its own, and whoever talks has to pull down against them all."""
    strong = defaultdict(list)
    for nets, _ in _on_i2c(c):
        for line in (nets, *(other for other, _ in role(c, "scl") if {c.nets[n]["function"] for n in other} & {"i2c"})):
            ups, (volts, _) = _pull_ups(c, line), _pulled(c, line)
            if volts and len(ups) > 1 and over(volts - LOW_V, SINK_A * (ohm := 1 / sum(1 / o for _, o, *_ in ups.values()))) and not any(line in lines for lines in strong.values()):
                strong[round(ohm), round(volts, 2), tuple(sorted((y, o) for y, (_, o, *_) in ups.items()))].append(line)
    for (ohm, volts, who), lines in strong.items():
        nets = [n for line in lines for n in line]
        (names, names_es), (each, each_es) = c.called(nets), some([(f"{both([c.name(y)])[0]}, {o / 1000:g} kΩ", f"{both([c.name(y)])[1]}, {o / 1000:g} kΩ") for y, o in who], 6)
        yield found(f"Between them all, the pull-ups of {names} are of {ohm / 1000:.2f} kΩ: {each}. Whoever talks has to take {1000 * (volts - LOW_V) / ohm:.1f} mA to get the line down, and an I2C part only has to take {SINK_A * 1000:g} (UM10204, its specification): "
                    f"some may not be understood. Take off those of one or more boards, as their sheets say, until there are at least {(volts - LOW_V) / SINK_A / 1000:.2f} kΩ, or take some of the sensors to another bus.",
                    f"Entre todas, las resistencias de pull-up de {names_es} son de {ohm / 1000:.2f} kΩ: {each_es}. Quien habla tiene que tragar {1000 * (volts - LOW_V) / ohm:.1f} mA para bajar la línea, y a una pieza I2C solo se le piden {SINK_A * 1000:g} (UM10204, su especificación): "
                    f"puede que a alguna no se la entienda. Quita las de una o más placas, como digan sus hojas, hasta que queden al menos {(volts - LOW_V) / SINK_A / 1000:.2f} kΩ, o lleva algún sensor a otro bus.",
                    *(("component", y) for y, _ in who), *(("net", n) for n in nets), level="warning")


def _chosen(c: Circuit, pin: str) -> bool:
    """Whether by this pin somebody chooses its part on an SPI bus."""
    x = c.pin[pin]
    return x["role"] == "cs" and (x["type"] == "in" or (x["type"] == "bidir" and c.kind(pin) not in COMPUTERS))


@rule("error")
def spi_cs_shared(c: Circuit):
    answers = defaultdict(set)                                      # component → the MISO lines it is on, whatever its own pin is called
    for nets, _ in role(c, "miso"):
        for p, _ in c.pins_of(nets):
            answers[owner(p)].add(nets[0])
    ground = [p for n in c.nets.values() if n["function"] == "ground" for p in n["pins"] if _chosen(c, p)]
    lines = [(nets, [p for p in pins if _chosen(c, p)]) for nets, pins in role(c, "cs")
             if not any(c.nets[n]["function"] in ("power", "ground") for n in nets)]
    for nets, pins in [*lines, *([(None, ground)] if ground else [])]:
        on = defaultdict(set)
        for p in pins:
            for miso in answers[owner(p)]:
                on[miso].add(p)
        clash = {p for ps in on.values() if len({owner(p) for p in ps}) > 1 for p in ps}
        if nets and any(not answers[owner(p)] for p in pins):       # of one of them it is not known where it answers
            clash = set(pins)
        clash = [p for p in pins if p in clash]
        if len({owner(p) for p in clash}) < 2:
            continue
        en, es = both([c.name(x) for x in dict.fromkeys(map(owner, clash))])
        if nets:
            yield found(f"{en} share the chip select «{c.nets[nets[0]]['name']}»: both answer at once. Give each one its own CS line.",
                        f"{es} comparten el chip select «{c.nets[nets[0]]['name']}»: contestan los dos a la vez. Dale a cada uno su línea CS.",
                        *(("pin", p) for p in clash))
        else:
            yield found(f"{en} have their chip select on the ground, and answer on the same line: the two are always chosen. Give each one its own CS line.",
                        f"{es} tienen su chip select en la masa, y contestan por la misma línea: están los dos elegidos siempre. Dale a cada uno su línea CS.",
                        *(("pin", p) for p in clash))


@rule("error")
def spi_no_cs(c: Circuit):
    joined, said = joined_to_something(c), set()
    for nets, _ in role(c, "sck"):
        for x in sorted({owner(p) for p, _ in c.pins_of(nets)} - said):
            for p in (f"{x}:{q['id']}" for q in c.part[x]["pins"] if q["role"] == "cs"):
                if not _chosen(c, p):
                    continue
                said.add(x)
                en, es = both([c.name(x)])
                if c.rail[p] not in joined:
                    yield found(f"{en} is on an SPI bus and its CS pin is not joined to anything: nobody can choose it. Join it to a pin of the one that asks.",
                                f"{es} está en un bus SPI y su patilla CS no va a ningún sitio: nadie puede elegirlo. Únela a una patilla del que pregunta.", ("pin", p), always=True)
                elif up := [n for n in c.on.get(p, ()) if c.nets[n]["function"] == "power"]:
                    yield found(f"{en} is on an SPI bus and its CS pin is on the supply: it is never chosen. Take it to a pin of the one that asks.",
                                f"{es} está en un bus SPI y su patilla CS está en la alimentación: no se elige nunca. Llévala a una patilla del que pregunta.",
                                ("pin", p), *(("net", n) for n in up))


@rule("error")
def can_termination(c: Circuit):
    for nets, pins in role(c, "canh"):
        who, name = sorted({owner(p) for p in pins}), c.nets[nets[0]]["name"]
        if len(who) < 2:
            continue
        kinds = {x: c.part[x]["electrical"]["can_termination"] for x in who}
        said = {x: c.components[x]["settings"].get("can_termination") for x in who}
        on = [x for x in who if kinds[x] == "fixed" or said[x] is True]    # what its author says that is put there counts, whatever its part says
        blind = [x for x in who if said[x] is None and (kinds[x] == "selectable" or (kinds[x] is None and c.part[x]["kind"] not in HANDS_ON))]
        wires = c.wires_of(nets)
        long = sum(max(c.measured[w["id"]]["length_mm"], c.apart[w["id"]]) for w in wires)     # no shorter than from one contact to the other
        light = [("net", n) for n in nets] + [("component", x) for x in on]
        # Of one that does not say where it comes from, nobody says whose word it is.
        sure = next((d for d in [doubt(c, x, "can_termination", c.part[x]["electrical"].get("can_termination_from", {"origin": "source"})) for x in who if kinds[x]] if d[0]), ("", ""))
        if blind and len(on) <= 2 <= len(on) + len(blind):
            en, es = both([c.name(x) for x in blind])
            yield found(f"«{name}» needs two terminations of 120 ohms, one at each end: {len(on)} {'is' if len(on) == 1 else 'are'} known{sure[0]}, and of {en} it is not said whether there is one on. "
                        "Say it in its settings.",
                        f"«{name}» necesita dos terminaciones de 120 ohmios, una en cada punta: {'se conoce' if len(on) == 1 else 'se conocen'} {len(on)}{sure[1]}, y de {es} no se dice si tiene una puesta. "
                        "Dilo en sus ajustes.", *light, *(("component", x) for x in blind), level="info", always=True)
        elif len(on) != 2:
            short = len(on) == 1 and wires and long < SHORT_BUS_MM
            do, do_es = ("Put one at each end.", "Pon una en cada punta.") if not on else ("Put the one that is missing at the other end.", "Pon la que falta en la otra punta.") if len(on) == 1 else \
                ("Take off those that are over, and leave the ones of the two ends.", "Quita las que sobran, y deja las de las dos puntas.")
            yield found(f"«{name}» has {len(on)} termination{'' if len(on) == 1 else 's'} of 120 ohms{sure[0]} and it needs two, one at each end"
                        + (f". At {long:.0f} mm it may work with one (mjbots says up to {SHORT_BUS_MM}); if messages are lost, put the other one." if short else f": the signal bounces and messages are lost. {do}"),
                        f"«{name}» tiene {len(on)} {'terminación' if len(on) == 1 else 'terminaciones'} de 120 ohmios{sure[1]} y necesita dos, una en cada punta"
                        + (f". Con {long:.0f} mm puede que funcione con una (mjbots dice que hasta {SHORT_BUS_MM}); si se pierden mensajes, pon la otra." if short else f": la señal rebota y se pierden mensajes. {do_es}"),
                        *light, level="warning" if short else None, always=True)
        near = defaultdict(set)
        for w in wires:
            near[owner(w["from"])].add(owner(w["to"]))
            near[owner(w["to"])].add(owner(w["from"]))
        forks = [x for x, others in near.items() if len(others - {x}) > 2]
        if forks:
            en, es = both([c.name(x) for x in forks])
            yield found(f"«{name}» branches at {en}: a CAN bus goes from one to the next, and long branches make it bounce. Join them one after another, or keep the branches as short as you can.",
                        f"«{name}» se ramifica en {es}: un bus CAN va de uno al siguiente, y las ramas largas lo hacen rebotar. Une las piezas una detrás de otra, o deja las ramas lo más cortas que puedas.",
                        *(("component", x) for x in forks), level="warning")
        for x in on if len(on) == 2 and near and not forks else ():
            if len(near[x] - {x}) != 1:
                en, es = both([c.name(x)])
                yield found(f"The termination of {en} is halfway along «{name}»: the two go at its two ends. Take it off, and put one at the end that has none.",
                            f"La terminación de {es} está a mitad de «{name}»: las dos van en sus dos puntas. Quítala, y pon una en la punta que no la tiene.", ("component", x), *(("net", n) for n in nets))


@rule("error")
def can_id_twice(c: Circuit):
    for nets, pins in role(c, "canh"):
        at = defaultdict(list)
        who = sorted({owner(p) for p in pins})
        for x in who:
            if "can_id" in c.components[x]["settings"]:
                at[c.components[x]["settings"]["can_id"]].append(x)
        blind = [x for x in who if c.part[x]["kind"] in ANSWER and "can_id" not in c.components[x]["settings"]]
        if len(blind) + sum(map(len, at.values())) > 1:
            c.lack("can_id", *blind)
        for number, same in at.items():
            if len(same) > 1:
                en, es = both([c.name(x) for x in same])
                yield found(f"{en} have the same CAN identifier, {number}, on the same bus: both obey and both answer. Give each one its own.",
                            f"{es} tienen el mismo identificador CAN, {number}, en el mismo bus: obedecen los dos y contestan los dos. Dale a cada uno el suyo.",
                            *(("component", x) for x in same), *(("net", n) for n in nets))


def _on_a_servo_bus(c: Circuit) -> list:
    """(its lines, the components on it) of each bus of servos, whatever way its lines are written. The two lines of an RS485 are one bus."""
    buses = {}
    for nets in c.buses.values():
        pins = c.pins_of(nets)
        if {"servo", "rs485"} & {c.nets[n]["function"] for n in nets} | {"servo", "rs485"} & {x["function"] for _, x in pins}:
            who = tuple(sorted({owner(p) for p, _ in pins}))
            buses.setdefault(who, []).extend(nets)
    return [(nets, who) for who, nets in buses.items()]


@rule("error")
def servo_id_twice(c: Circuit):
    for nets, who in _on_a_servo_bus(c):
        at = defaultdict(list)
        servos = [x for x in who if c.part[x]["kind"] == "servo_bus" or "servo_id" in c.components[x]["settings"]]
        for x in who:
            if "servo_id" in c.components[x]["settings"]:
                at[c.components[x]["settings"]["servo_id"]].append(x)
        if len(servos) > 1:
            c.lack("servo_id", *(x for x in servos if "servo_id" not in c.components[x]["settings"]))
        for number, same in at.items():
            if len(same) > 1:
                en, es = both([c.name(x) for x in same])
                yield found(f"{en} have the same servo identifier, {number}, on the same bus: both move and both answer at once. Give each one its own.",
                            f"{es} tienen el mismo identificador de servo, {number}, en el mismo bus: se mueven los dos y contestan a la vez. Dale a cada uno el suyo.",
                            *(("component", x) for x in same), *(("net", n) for n in nets))


@rule("error")
def baud_differs(c: Circuit):
    """Only of the parts that are on one bus alone: of one that is on several, it is not known of which one its `baud` is."""
    buses = [(nets, sorted({owner(p) for p in pins})) for nets, pins in role(c, "canh")] + _on_a_servo_bus(c)
    of = Counter(x for _, who in buses for x in who)
    port = {owner(p) for wanted in ("tx", "rx") for _, pins in role(c, wanted) for p in pins}
    for nets, who in buses:
        at = defaultdict(list)
        for x in who:
            if "baud" in c.components[x]["settings"] and of[x] == 1 and x not in port:
                at[c.components[x]["settings"]["baud"]].append(x)
        if len(at) > 1:
            said, said_es = some([(f"{en} at {speed}", f"{es} a {speed}") for speed, xs in at.items() for en, es in [both([c.name(x) for x in xs])]])
            yield found(f"On «{c.nets[nets[0]]['name']}» they do not all talk at the same speed: {said} baud. They do not understand each other. Set them all to the same one, here and in each of them.",
                        f"En «{c.nets[nets[0]]['name']}» no hablan todos a la misma velocidad: {said_es} baudios. No se entienden. Ponles a todos la misma, aquí y en cada uno.",
                        *(("component", x) for xs in at.values() for x in xs), *(("net", n) for n in nets))


def _pull_ups(c: Circuit, nets: list) -> dict:
    """The parts that have pull-ups on this line → (a pin of theirs there, their ohms, the volts they go to or None, whether that is known). They go to the level its pin says or, if it
    says none, to the supply of its part; and that is only a rule, but for a part whose conditions say it (`up to VIN`)."""
    out = {}
    for p, x in c.pins_of(nets):
        y, i2c = owner(p), c.part[owner(p)]["electrical"].get("i2c") or {}
        if y in out or not i2c.get("pullup_ohm") or x["function"] in CATEGORIES or x["type"] == "not_connected":
            continue
        if x["role"] not in BUSES["I2C"] and any(q["role"] in BUSES["I2C"] for q in c.part[y]["pins"]):
            continue                                                # another pin of a computer that has them on its first I2C
        if x["level_v"] is not None:
            out[y] = p, i2c["pullup_ohm"], x["level_v"], True
            continue
        ways = [q for q in c.ways_in(y) if c.type[q] == "power_in"]
        volts = c.gets(ways[0]) if len({c.rail[q] for q in ways}) == 1 else None
        said = any(re.search(rf"(pull|ohm|Ω).*\bup to {re.escape(c.pin[q]['name'])}(?!\w)", t["text"]["en"], re.I) for t in c.part[y].get("conditions", ()) for q in ways)
        out[y] = p, i2c["pullup_ohm"], volts and volts[1], said
    return out


def _pulled(c: Circuit, nets: list) -> tuple[float | None, bool]:
    """(the volts at which the pull-ups of a line leave it; whether there are some of which it is not known). A pin that only pulls down gives no voltage."""
    if not any(x["type"] == "open_drain" for _, x in c.pins_of(nets)):
        return None, False
    if ups := _pull_ups(c, nets).values():
        if any(volts is None for *_, volts, _ in ups):
            return None, True
        return sum(volts / ohm for _, ohm, volts, _ in ups) / sum(1 / ohm for _, ohm, *_ in ups), False
    most = max((x["level_v"] for _, x in c.pins_of(nets) if x["level_v"] is not None and x["function"] != "ground"), default=None)
    return most, most is None


def _pulled_too_high(c: Circuit, told: set):
    """What the pull-ups of a part put on a pin of another one that takes less: a sensor fed with 5 V on the bus of a computer of 3.3 V. `told`: the pins of which too much is already said."""
    high = defaultdict(list)
    for nets in c.buses.values():
        ups, (volts, _) = _pull_ups(c, nets), _pulled(c, nets)
        for p, x in c.pins_of(nets) if ups and volts else ():
            if x["function"] in CATEGORIES or x["type"] == "not_connected" or x["max_v"] is None or p in told or not (past := _past(volts, x["max_v"], x.get("abs_max_v"))):
                continue
            who = [y for y, (*_, to, _) in ups.items() if y != owner(p) and to and over(to, x["max_v"])]
            if who:
                high[tuple(who), owner(p), round(volts, 3), x["max_v"], past].append((p, [ups[y] for y in who]))
    for (who, y, volts, most, past), pins in high.items():
        (en, es), (en2, es2), ups = both([c.name(x) for x in who]), both([c.name(y)]), pins[0][1]
        sure, one = all(said for *_, said in ups), len(who) == 1
        to, to_es = spread((min(v for *_, v, _ in ups), max(v for *_, v, _ in ups)))
        names = list(dict.fromkeys(c.pin[p]["name"] for p, _ in pins))
        there, there_es = both([{"en": n, "es": n} for n in names])
        (harm, harm_es), level = _harm(past, volts, most, c.pin[pins[0][0]].get("abs_max_v"))
        rule, rule_es = ("", "") if sure else (f" (as a rule: {'its part does' if one else 'their parts do'} not say it)", f" (es lo habitual: {'su pieza no lo dice' if one else 'sus piezas no lo dicen'})")
        yield found(f"The pull-ups of {en} go to {'its' if one else 'their'} supply, of {to}{rule}, and with nobody talking they leave {there} of {en2} at {volts:.3g} V. {'It takes' if len(names) == 1 else 'They take'} up to {most:g} V: {harm} "
                    f"Feed {en} with {most:g} V or less, if its sheet allows it, or put a level shifter in between.",
                    f"Las resistencias de pull-up de {es} van a su alimentación, de {to_es}{rule_es}, y cuando no habla nadie dejan {there_es} de {es2} a {volts:.3g} V. {'Aguanta' if len(names) == 1 else 'Aguantan'} hasta {most:g} V: {harm_es} "
                    f"Alimenta {es} con {most:g} V o menos, si su hoja lo permite, o pon un adaptador de niveles.",
                    *(("pin", p) for p, _ in pins), *(("pin", up[0]) for _, there in pins for up in there), level=level if sure else "warning")


def _drives(c: Circuit, nets: list) -> tuple[dict, list]:
    """(what is one line with a ground → the signal pins that give a voltage over it, the greatest first; those of which it is not known how much)."""
    by, dark = defaultdict(list), []
    for p, x in c.pins_of(nets):
        if x["function"] not in CATEGORIES and x["type"] in ("out", "bidir", "open_drain", "power_out"):
            volts = c.own_volts(p)
            if volts:
                by[c.ground_at(p)].append((volts[1], p))
            elif x["type"] != "open_drain":
                dark.append(p)
    for pins in by.values():
        pins.sort(key=lambda a: -a[0])
    return by, dark


@rule("error")
def level_too_high(c: Circuit):
    told = set()
    yield from _too_high(c, told)
    yield from _pulled_too_high(c, told)


CAN_BUS_V = 5                                                       # what the two lines of a CAN bus never go over of themselves: 4.5 V, says ISO 11898-2, and that of a transceiver of 5 V


def _made_for(c: Circuit, net: str) -> tuple | None:
    """The volts, (the least, the most), for which all that is on this line is made, with every contact closed, though nobody says the figures: only the pins of a CAN bus, which work
    with each other whoever makes them; or only two of one board, of those that turn it on and off, and what joins them, such as its stop. None if it is not that."""
    pins = [p for p in c.on_node(net) if c.kind(p) not in HANDS_ON and c.type[p] != "not_connected"]
    if not pins or any(p in c.gives or c.pin[p]["function"] in CATEGORIES for p in pins):
        return None
    said = [c.nets[n]["voltage_v"] for n in {n for p in c.on_node(net) for n in c.on[p]} if c.nets[n]["voltage_v"] is not None]
    if all(c.pin[p]["function"] == "can" and c.role[p] in BUSES["CAN"] for p in pins):
        return None if any(over(v, CAN_BUS_V) or v < 0 for v in said) else (0, CAN_BUS_V)
    return (-math.inf, math.inf) if not said and len({owner(p) for p in pins}) == 1 and all(c.pin[p]["function"] == "control" for p in pins) else None


def _too_high(c: Circuit, too_much: set):
    """What a pin puts on another one that takes less. `too_much`: it leaves there those of which it says it."""
    unsure = []                                                     # (volts, who gives them, pin whose level is under them and that does not say what it takes)
    upside = {owner(p) for p in c.turned}                           # what these get and give goes with their ground, which is on a plus: once turned, it is another one
    for nets in c.buses.values():
        at, (by, dark), pins = c.node.of(nets[0]), _drives(c, nets), c.pins_of(nets)
        supplied = at in c.live and c.nets[nets[0]]["function"] != "ground"
        said = max(((c.nets[n]["voltage_v"], n) for n in nets if c.nets[n]["voltage_v"] is not None and c.nets[n]["function"] != "ground"), default=None)
        inside = [q for q, x in pins if x["function"] == "power"] if supplied and c.written[c.line(nets[0])] != "power" else []
        pulled, up = _pulled(c, nets)
        rails, told, made = {c.rail[q] for q in dark}, None, ()                 # of those, which ones have been said: all but those of one rail, or all; and what `_made_for` says, looked at once
        for p, x in pins:
            if owner(p) in upside:
                c.seen("volts", p)
                continue
            if x["function"] in CATEGORIES and x["type"] != "not_connected" and not (p in c.goes_through and x["function"] == "power" and not supplied):
                continue
            reach = []                                              # what puts a voltage there: (volts, pin)
            if supplied and (volts := c.gets(p)) and c.given(nets[0])[0]:
                reach = [(max(volts, key=abs), q) for q in c.sources(nets[0])[:1]]
            for ground, ones in by.items():
                measured = x["function"] == "analog" and x["type"] == "out"     # what it is joined to is what measures it, though that pin may give as well
                if (first := next((a for a in ones if c.rail[a[1]] != c.rail[p] and owner(a[1]) not in upside and not (measured and c.pin[a[1]]["type"] == "bidir")), None)) and (offset := c.volts_between(ground, c.ground_at(p))):
                    reach.append((first[0] + offset[1], first[1]))
            gets, by_whom = max(reach, key=lambda a: a[0], default=(None, None))
            most, breaks, unknown = x["max_v"], x.get("abs_max_v"), bool(rails - {c.rail[p]} if len(rails) == 1 else rails)
            if p in c.goes_through or (c.kind(p) in PASSES and c.kind(p) not in CONTACTS and x["type"] == "passive"):     # a plug or a contact in a signal: of one that does not say it, `NOT_CHECKED` does
                most = widest_of((most, c.figure(owner(p), "supply_max_v")))
                if most is None:
                    c.seen("volts", p)
                    continue
            if supplied and not reach and not said:
                continue                                            # `not_checkable` says that the voltage of that supply is not known
            if most is None and breaks is not None and reach and over(gets, breaks):
                c.seen("volts", p)
                (en, es), (en2, es2) = both([c.name(owner(by_whom))]), both([c.name(owner(p))])
                yield found(f"{en} puts {gets:g} V on «{x['name']}» of {en2}: over {breaks:g} V, says its sheet, it is damaged. Take it off that line, or give it less.",
                            f"{es} pone {gets:g} V en «{x['name']}» de {es2}: por encima de {breaks:g} V, dice su hoja, se estropea. Sácala de esa línea, o dale menos voltaje.", ("pin", p), ("pin", by_whom))
                continue
            if (most is None and x["level_v"] is None or unknown) and made is not None:
                made = made or _made_for(c, nets[0])
                if made and made[0] <= (gets or 0) and not over(gets or 0, made[1]):
                    c.seen("volts", p)
                    continue
                made = None
            if most is None and x["level_v"] is None:
                if reach or unknown or said:
                    c.lack("max_v", p, of=("volts", p))
                else:
                    c.lack("pullup", *(nets if up else []), of=("volts", p))
                continue
            if unknown:
                c.lack("level_v", *(() if told is True or told == c.rail[p] else [q for q in dark if c.rail[q] != c.rail[p]]), of=("volts", p))
                told = c.rail[p] if told is None else told if told == c.rail[p] else True
            if not reach and not said:                              # nothing puts a voltage there of itself: it is that of its pull-ups, or none
                if up:
                    c.lack("pullup", *nets, of=("volts", p))
                gets = pulled
            if not c.holds("volts", p, gets if gets is not None else said and said[0], x["level_v"] if most is None else most) and most is None:
                if reach:
                    unsure.append((gets, by_whom, p))
                continue
            c.seen("volts", p)
            if most is None:
                continue
            (en2, es2), (sure, sure_es) = both([c.name(owner(p))]), doubt_pin(c, p, "max_v")
            if supplied and x["function"] != "analog":
                cure = "Take it off that line, or feed that line with less.", "Sácala de esa línea, o dale menos voltaje a esa línea."
            else:
                cure = ("Put a divider, or a level shifter, in between.", "Pon un divisor o un adaptador de niveles.") if x["function"] == "analog" else \
                    ("Put a level shifter in between.", "Pon un adaptador de niveles.")
            if reach and _past(gets, most, breaks) or said and _past(said[0], most, breaks):
                too_much.add(p)
            if past := reach and _past(gets, most, breaks):
                en, es = both([c.name(owner(by_whom))])
                (harm, harm_es), level = _harm(past, gets, most, breaks)
                yield found(f"{en} puts {gets:g} V on «{x['name']}» of {en2}, which takes up to {most:g} V{sure}: {harm} {cure[0]}",
                            f"{es} pone {gets:g} V en «{x['name']}» de {es2}, que aguanta hasta {most:g} V{sure_es}: {harm_es} {cure[1]}", *(("pin", q) for q in dict.fromkeys((p, by_whom, *(q for q in inside if q != p)))), level=level)
            elif said and (past := _past(said[0], most, breaks)):
                name, ((harm, harm_es), level) = c.nets[said[1]]["name"], _harm(past, said[0], most, breaks)
                yield found(f"«{name}» says {said[0]:g} V and gets to «{x['name']}» of {en2}, which takes up to {most:g} V{sure}: {harm} {cure[0]}",
                            f"«{name}» dice {said[0]:g} V y llega a «{x['name']}» de {es2}, que aguanta hasta {most:g} V{sure_es}: {harm_es} {cure[1]}", ("pin", p), ("net", said[1]), level=level)
    for (v, x, level), pins in _alike(unsure, lambda a: (a[0], owner(a[1]), c.pin[a[2]]["level_v"])).items():
        (en, es), (en2, es2) = both([c.name(x)]), both([c.name(y) for y in dict.fromkeys(owner(p) for *_, p in pins)])
        far = over(v, abs(level) * FAR)                             # nobody makes one of 3.3 V that takes 24 without saying it
        yield found(f"{en} puts {v:g} V on {few([p for *_, p in pins], 4)} of {en2}, which works at {level:g} V and does not say what it takes: it {'will most likely be damaged' if far else 'may be damaged'}. Look for it in its sheet, "
                    "or put a level shifter in between.",
                    f"{es} pone {v:g} V en {few([p for *_, p in pins], 4)} de {es2}, que funciona a {level:g} V y no dice cuánto aguanta: {'lo más seguro es que se estropee' if far else 'se puede estropear'}. Búscalo en su hoja, "
                    "o pon un adaptador de niveles.", *(("pin", p) for *_, p in pins), *(("pin", q) for q in dict.fromkeys(q for _, q, _ in pins)), level=None if far else "warning")


def widest_of(limits) -> float | None:
    """The least of some limits, leaving out those that are not known."""
    return min((x for x in limits if x is not None), default=None)


def _harm(past: str, gets: float, most: float, breaks: float | None) -> tuple[tuple[str, str], str | None]:
    """(what may happen, in the two languages; the level) of what gets more than what its sheet says."""
    if past == "breaks":
        return (f"over {breaks:g} V, says its sheet, it is damaged.", f"por encima de {breaks:g} V, dice su hoja, se estropea."), None
    more = 100 * (gets / most - 1) if most else 0
    if past == "over":                                              # `breaks` is said with the best of conditions: that it is under it does not say that it holds
        return ("it may be damaged.", "se puede estropear."), None
    if breaks is not None:
        return (f"it is {more:.1f} % over what its maker allows in use, and nobody says that it holds.", f"se pasa un {more:.1f} % de lo que su fabricante permite en uso, y nadie dice que lo aguante."), "warning"
    return (f"it is {more:.1f} % over. Look in its sheet at whether that figure is what it may be used at or what damages it.",
            f"se pasa un {more:.1f} %. Mira en su hoja si esa cifra es la de uso o la que lo estropea."), "warning"


def _alike(things: list, key) -> dict:
    out = defaultdict(list)
    for x in things:
        out[key(x)].append(x)
    return out


def _range(c: Circuit, pin: str) -> tuple:
    """What this supply pin takes, over the ground of its part: (least, most, what damages it, what goes beside the least and the most). Those of a part
    are those of the way in that has no voltage of its own: a USB is not fed at the 12 V its board may take by another one."""
    x, z = c.pin[pin], owner(pin)
    low, high, breaks = (c.figure(z, k) for k in ("supply_min_v", "supply_max_v", "supply_abs_max_v"))
    beside, sure = (doubt_of(c, z, k) for k in ("supply_min_v", "supply_max_v"))
    level, through = x["level_v"], pin in c.goes_through
    each = [c.pin[p]["max_v"] for p in c.with_rail[c.rail[pin]] if c.pin[p]["max_v"] is not None]
    most, of_its_own = min(each) if x["max_v"] is None and each else x["max_v"], c.kind(pin) in MOTORS and any(p["function"] == "phase" for p in c.part[z]["pins"])
    another = most is not None and high is not None and over(most, high) and any(p["function"] == "power" and p["type"] in ("power_in", "bidir", "passive") and c.rail[f"{z}:{p['id']}"] != c.rail[pin]
                                                                                  for p in c.part[z]["pins"])
    if of_its_own or another:                                       # the encoder of a motor, or a pin that takes more than what its part says: those figures are of another of its pins
        low, high, breaks, beside, sure = None, None, None, ("", ""), ("", "")
    elif c.kind(pin) in PASSES and not through:                     # the coil of a relay: the figures of its part are those of what goes through it
        low, high, breaks, beside, sure = None, None, None, ("", ""), ("", "")
    elif not through and ((level or 0) < 0 or (level is not None or x["type"] == "power_in") and not c.main(pin)):
        low, high, breaks, beside, sure = low and min(low, level * (1 - CLOSE)) if (level or 0) > 0 else None, None, None, ("", ""), ("", "")
    elif low is not None and not through and (here := c.gets(pin)) and over(low, here[0]) and any(c.rail[p] != c.rail[pin] and (v := c.gets(p)) and not over(low, v[0]) for p in c.ways_in(z)):
        low, beside = None, ("", "")                                # another way in gets what it needs, and it is not known which one this figure is of
    if most is not None and (high is None or most < high):
        high, sure = most, doubt_pin(c, pin, "max_v")
    return low, high, widest_of((breaks, x.get("abs_max_v"))), beside, sure


@rule("error")
def supply_out_of_range(c: Circuit):
    yield from _not_of_that_battery(c)
    said = set()                                                    # of a line that goes through a part it is said once
    for n in c.nets.values():
        for p in n["pins"]:
            x, z, at = c.pin[p], owner(p), c.node.of(p)
            kind, opens = c.part[z]["kind"], p in c.goes_through
            if at not in c.live and not c.fed(n["id"]) and c.volts(n["id"]) is None:
                continue
            if (x["function"] != "power" and not (opens and n["function"] == "power")) or p in c.gives or c.type[p] == "not_connected":
                continue
            volts, nobody_says = c.across(p) if opens else c.gets(p), False
            if volts is None and not opens and (lean := c.leans(at, c.ground_at(p)) if c.ground_at(p) else None) and (over(0, lean[1]) if (x["level_v"] or 0) >= 0 else over(lean[0], 0)):
                volts, nobody_says = ((-0.1, -0.1) if over(0, lean[1]) else (0.1, 0.1)), True      # nobody says how much, and on the wrong side of its ground it is all the same
            if volts is None or p in c.turned or (at == c.ground_at(p) and not opens):
                continue                                            # its line says no voltage, or `short_circuit` has said where it is
            low, high, breaks, beside, sure = _range(c, p)
            level = (x["level_v"] or None) if high is None or (x["level_v"] or 0) < 0 else None      # 0 V says that it is a minus, and not what it takes
            turned = over(0, volts[0]) and (x["level_v"] is None or x["level_v"] >= 0)
            if not nobody_says:
                c.holds("volts", p, volts[1], high if level is None else abs(level))
            works = kind not in PASSES or (kind == "distribution" and x["type"] == "power_in")     # a strip or a fuse works with any voltage, and a board that turns its outputs on does not
            if level is None and (high is None or (low is None and works and x["level_v"] is None)):
                c.lack("supply", z, of=("volts", p))
            if c.rail[p] in said:
                continue
            wrong, light = None, (("pin", p), ("net", n["id"]))
            (gets, gets_es), (as_said, as_said_es), (en, es) = spread(volts), doubt_volts(c, n["id"]), both([c.name(z)])
            if nobody_says:
                gets, gets_es, as_said, as_said_es = "a voltage that nobody says", "unos voltios que nadie dice", "", ""
            if turned and (low is None or over(low, volts[0])):
                c.seen("volts", p)
                if len({c.node.of(q) for q in c.ways_in(z)}) > 1:   # it has another supply: this one may be of a voltage under its ground
                    wrong = found(f"«{x['name']}» of {en} gets {gets}{as_said}, under its own ground, and its part does not say that it is made for it. If it is, write in its part the voltage of that pin, with its minus sign; "
                                  "if it is not, it may be damaged: take it off that line.",
                                  f"A «{x['name']}» de {es} le llegan {gets_es}{as_said_es}, por debajo de su masa, y su pieza no dice que sea para eso. Si lo es, escribe en su pieza el voltaje de esa patilla, con su signo menos; "
                                  "si no lo es, se puede estropear: sácala de esa línea.", *light)
                else:
                    wrong = found(f"{en} gets {gets}{as_said}, under its own ground, and nothing says that it takes it: it may be damaged. Take its ground to the minus of what feeds it.",
                                  f"A {es} le llegan {gets_es}{as_said_es}, por debajo de su masa, y nada dice que lo aguante: se puede estropear. Lleva su masa al negativo de lo que la alimenta.", *light)
            elif past := _past(volts[1], high, breaks):
                (harm, harm_es), how = _harm(past, volts[1], high if high is not None else breaks, breaks)
                if opens and past != "little":
                    harm, harm_es = {"fuse": ("when it blows, the arc may not go out.", "al fundirse, el arco puede no apagarse."), "connector": (harm, harm_es), "distribution": (harm, harm_es)}.get(
                        kind, ("when it opens, the arc may not go out.", "al abrirse, el arco puede no apagarse."))
                do, do_es = ("", "") if how and not opens else (f" Use one made for at least {volts[1]:g} V.", f" Usa uno hecho para al menos {volts[1]:g} V.") if opens else \
                    (" Give it less, or use one that takes that.", " Dale menos, o usa uno que lo aguante.")
                wrong = found(f"{en} gets {gets}{as_said} and takes up to {high if high is not None else breaks:g} V{sure[0]}: {harm}{do}",
                              f"A {es} le llegan {gets_es}{as_said_es} y aguanta hasta {high if high is not None else breaks:g} V{sure[1]}: {harm_es}{do_es}", *light, level=how)
            elif low is not None and over(low, volts[0]):
                wrong = found(f"{en} gets {gets}{as_said} and needs at least {low:g} V{beside[0]}: it would go off or not start. Give it more, or use one that works with what it gets.",
                              f"A {es} le llegan {gets_es}{as_said_es} y necesita al menos {low:g} V{beside[1]}: se apagaría o no arrancaría. Dale más, o usa uno que funcione con lo que le llega.", *light)
            elif low is None and (x["level_v"] or 0) > 0 and not opens and over(x["level_v"] * (1 - CLOSE), volts[0]) and not over(x["level_v"] * (1 - CLOSE), volts[1]):
                c.lack("least", z)                                  # with the battery full it gets what it is made for, and with it empty, somewhat less
            elif low is None and (x["level_v"] or 0) > 0 and not opens and over(x["level_v"] * (1 - CLOSE), volts[0]):
                wrong = found(f"{en} gets {gets}{as_said} by «{x['name']}», which is of {x['level_v']:g} V, and it does not say the least it needs: it may not start. Look for it in its sheet, or give it its voltage.",
                              f"A {es} le llegan {gets_es}{as_said_es} por «{x['name']}», que es de {x['level_v']:g} V, y no dice cuánto necesita como mínimo: puede no arrancar. Búscalo en su hoja, o dale su voltaje.",
                              *light, level="warning")
            elif level is not None and level < 0 < volts[0]:
                wrong = found(f"{en} gets {gets}{as_said} by «{x['name']}», which is for {level:g} V, under its ground: it may be damaged. Swap the two wires of what gives it, or take that pin off that line.",
                              f"A {es} le llegan {gets_es}{as_said_es} por «{x['name']}», que es para {level:g} V, por debajo de su masa: se puede estropear. Cambia los dos hilos de lo que se los da, o saca esa patilla de ahí.", *light)
            elif level is not None and over(max(map(abs, volts)), abs(level) * FAR):
                wrong = found(f"{en} gets {gets}{as_said} by «{x['name']}», which is of {level:g} V. It does not say what it takes, and that is over {FAR:g} times its voltage: it will most likely be damaged. Give it its voltage, or look in its sheet for what it takes.",
                              f"A {es} le llegan {gets_es}{as_said_es} por «{x['name']}», que es de {level:g} V. No dice cuánto aguanta, y eso es más de {FAR:g} veces su voltaje: lo más seguro es que se estropee. Dale su voltaje, o busca en su hoja lo que aguanta.", *light)
            elif level is not None and over(max(map(abs, volts)), abs(level) * (1 + CLOSE)):
                wrong = found(f"{en} gets {gets}{as_said} by «{x['name']}», which is of {level:g} V, and it does not say what it takes: it may be damaged. Look for it in its sheet, or give it its voltage.",
                              f"A {es} le llegan {gets_es}{as_said_es} por «{x['name']}», que es de {level:g} V, y no dice cuánto aguanta: se puede estropear. Búscalo en su hoja, o dale su voltaje.",
                              *light, level="warning")
            if wrong:
                said.add(c.rail[p])
                yield wrong
    for x, part in c.part.items():
        if not part["electrical"].get("linear"):
            continue
        gives = max(((v[1], p) for pins in c.given_by(x).values() for p in pins if not c.passes(p) and (v := c.own_volts(p))), default=None)
        gets = max(((v[0], p) for p in c.ways_in(x) if c.type[p] == "power_in" and (v := c.gets(p))), default=None)
        if gives and gets and over(gives[0], gets[0]):
            en, es = both([c.name(x)])
            yield found(f"{en} is linear, and says that it gives {gives[0]:g} V from {gets[0]:g} V: one of these only takes voltage away, and never gives more than what gets in. Feed it with more, or use one that raises it.",
                        f"{es} es lineal, y dice que da {gives[0]:g} V con {gets[0]:g} V: uno de estos solo quita voltaje, y nunca da más de lo que le entra. Aliméntalo con más, o usa uno que lo suba.",
                        ("component", x), ("pin", gives[1]), ("pin", gets[1]))


@rule("error")
def voltage_differs(c: Circuit):
    fight = None
    for n in c.nets.values():
        said, (gives, by) = n["voltage_v"], c.given(n["id"])
        if said is None or gives is None:
            continue
        low, high = gives
        loose = CLOSE * abs(high) if low == high else 0             # the range of a battery is taken as it is
        if not over(low - loose, said) and not over(said, high + loose):
            continue
        if fight is None:
            fight = {a["id"] for said, *_ in _together(c) for a in said["at"] if a["kind"] == "net"}
        if n["id"] in fight:
            continue                                                # to write another figure would not put it right
        (gives_en, gives_es), (sure, sure_es) = spread(gives), doubt_volts(c, n["id"])
        if loose:                                                   # this margin is of nobody's sheet
            sure, sure_es = f"{sure}, and up to {CLOSE * 100:g} % away is taken as good (assumed)", f"{sure_es}, y se da por bueno hasta un {CLOSE * 100:g} % de diferencia (supuesto)"
        light = (("net", n["id"]), *(("pin", p) for p in by))
        if n["function"] == "ground":
            here = c.node.of(n["id"])
            if any((v := c.volts_between(here, at)) and not over(v[0] - CLOSE * abs(v[0]), said) and not over(said, v[1] + CLOSE * abs(v[1])) for at in dict.fromkeys(c.node.of(m["id"]) for m in c.nets.values() if m["function"] == "ground") if at != here):
                continue                                            # the minus of the lower one of two batteries, whose other pole is the ground of the rest: it says what it has over that one
            yield found(f"«{n['name']}» is a ground and says {said:g} V: a ground is 0 V. Write 0, or that it is a supply, if it is one.", f"«{n['name']}» es una masa y dice {said:g} V: una masa es 0 V. Escribe 0, o que es una alimentación, si lo es.", *light)
            continue
        who = dict.fromkeys(owner(p) for p in by)
        en, es = both([c.name(x) for x in who])
        yield found(f"«{n['name']}» says {said:g} V, and what {en} give{'s' * (len(who) == 1)} is {gives_en}{sure}. Write what it gives, or change what feeds it.",
                    f"«{n['name']}» dice {said:g} V, y lo que da{'n' * (len(who) > 1)} {es} es {gives_es}{sure_es}. Escribe lo que da, o cambia lo que la alimenta.", *light)


@rule("error")
def no_supply(c: Circuit):
    yield from c.put_right["no_supply"]                             # a diode the other way round: what hangs from it is looked at as if it were not
    yield from _asleep(c)
    _bare_coils(c)
    dead, fed = {}, {c.rail[p] for n in c.nets if c.fed(n) for p in c.nets[n]["pins"] if c.type[p] == "power_in"}
    for n in c.nets.values():
        for p in n["pins"] if n["function"] in ("power", "ground") else ():     # of the others, `supply_on_another_line`
            if c.type[p] == "power_in" and c.pin[p]["function"] != "ground" and c.rail[p] not in dead and c.rail[p] not in fed and p not in c.turned:
                dead[c.rail[p]] = (p, n)
                c.seen("volts", *(q for q in c.with_rail[c.rail[p]] if q in c.on))
                c.seen("amps", *(w["id"] for w in c.wires_of([n["id"]])))
    first = [(p, n) for p, n in dead.values() if not c.feeders(n["id"])]    # what hangs from these is off because of them
    for p, n in first or dead.values():
        en, es = both([c.name(owner(p))])
        yield found(f"{en} is joined to «{n['name']}», which nothing gives voltage to. Join to that line what has to feed it, or take {en} to one that is fed.",
                    f"{es} va a «{n['name']}», a la que nada le da voltaje. Une a esa línea lo que la tiene que alimentar, o lleva {es} a una que lo esté.",
                    ("pin", p), ("net", n["id"]), always=True)
    told, off = {owner(p) for p in (*(p for p, _ in dead.values()), *c.turned, *(p for p in _free(c) if c.pin[p]["function"] == "power"))}, set()
    for group in c.unpowered():                                     # they feed each other, and nothing feeds the first one
        off.update(group)
        if told & set(group):
            continue                                                # it is said of the first one, here or in `needed_pin_free`
        if first := [x for x in group if not any(p in c.on for p in c.could_take(x))]:
            (en, es), (rest, rest_es) = both([c.name(x) for x in first]), both([c.name(x) for x in group if x not in first] or [c.name(first[0])])
            c.seen("volts", *(p for x in group for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power"))
            yield found(f"Nothing feeds {en}: no pin by which it could take its supply is joined to anything, and what hangs from it, {rest}, does not turn on either. Join the supply to one of its ways in.",
                        f"Nada alimenta a {es}: ninguna patilla por la que podría tomar su alimentación va a ningún sitio, y lo que cuelga de él, {rest_es}, tampoco se enciende. Lleva la alimentación a una de sus entradas.",
                        *(("component", x) for x in first), always=True)
            continue
        (en, es), one = both([c.name(x) for x in group]), len(group) == 1
        pins = [p for x in group for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power"]
        nets = list(dict.fromkeys(c.line(n) for p in pins for n in c.on[p]))
        c.seen("volts", *pins)
        there, minus = {c.node.of(p) for p in pins}, [p for x in group for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "ground"]
        poles = [{f: p for p in c.pin_of[x] if p in c.on for f in (c.pin[p]["function"],) if f in ("power", "ground") and c.node.of(p) in (there if f == "ground" else map(c.node.of, minus))} for x, part in c.part.items() if part["kind"] == "battery"]
        if cell := next((x for x in poles if len(x) == 2), None):   # one does get there, by its minus: what voltage there is is not known, for what it feeds gives on that line too
            (by, by_es), gives = both([c.name(owner(cell["power"]))]), [p for p in pins if p in c.supplies and c.node.of(p) == c.node.of(cell["ground"])]
            more, more_es = (f", and take {few(gives, 2)}, by which {both([c.name(x) for x in dict.fromkeys(map(owner, gives))])[0]} gives a voltage, off that line and to what it has to feed",
                             f", y saca de esa línea {few(gives, 2)}, por la que da voltaje {both([c.name(x) for x in dict.fromkeys(map(owner, gives))])[1]}, y llévala a lo que tiene que alimentar") if gives else ("", "")
            yield found(f"The minus of {by} is on the supply of {en}, and its plus on {'its' if one else 'their'} ground: it gets there the other way round, and {'it' if one else 'they'} may be damaged. Swap the two wires of {by}{more}.",
                        f"El negativo de {by_es} está en la alimentación de {es}, y su positivo en la masa: {'le' if one else 'les'} llega al revés, y se {'puede' if one else 'pueden'} estropear. Cambia los dos hilos de {by_es}{more_es}.",
                        *(("component", x) for x in group), *(("pin", p) for p in dict.fromkeys((*cell.values(), *pins, *(p for p in minus if c.node.of(p) == c.node.of(cell["power"]))))), *(("net", n) for n in nets))
            continue
        yield found(f"Nothing feeds {en}: {'it is' if one else 'they are'} joined to {c.called(nets)[0]}, and no battery, and nothing that is fed, gets there. {'It does' if one else 'They do'} not turn on. Join the supply to one of its ways in.",
                    f"Nada alimenta a {es}: {'va' if one else 'van'} a {c.called(nets)[1]}, y ahí no llega ninguna batería, ni nada que esté alimentado. No se {'enciende' if one else 'encienden'}. Lleva la alimentación a una de sus entradas.",
                    *(("component", x) for x in group), *(("pin", p) for p in pins), *(("net", n) for n in nets), always=True)
    alone = []                                                      # with several ways in, none is `needed`, and `needed_pin_free` says nothing
    for x, part in c.part.items():
        ways = [p for p in part["pins"] if p["function"] == "power" and p["type"] in ("power_in", "bidir")] if part["kind"] not in (*PASSES, "battery") else []
        if ways and x not in off and not any(p["needed"] for p in ways) and not c.ways_in(x) and any(p in c.on for p in c.pin_of[x]):
            if part["kind"] not in MOTORS or not any(p["function"] == "phase" for p in part["pins"]):
                alone.append(x)
            elif out := [p for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] not in CATEGORIES]:      # its encoder, that somebody reads
                (en, es), names = both([c.name(x)]), few([p["name"] for p in ways], 2)
                yield found(f"{en} gives its position by {few(out, 3)}, and nothing feeds what measures it: «{names}» is not joined to anything. Join it to the voltage that its sheet says.",
                            f"{es} da su posición por {few(out, 3)}, y nada alimenta a lo que la mide: «{names}» no va a ningún sitio. Únelo al voltaje que diga su hoja.",
                            ("component", x), *(("pin", p) for p in out), level="warning", always=True)
    if alone:
        en, es = both([c.name(x) for x in alone])
        yield found(f"Nothing in the design feeds {en}: no pin by which it could take its supply is joined to anything. If it is fed from outside, draw what feeds it.",
                    f"Nada del diseño alimenta a {es}: ninguna patilla por la que podría tomar su alimentación va a ningún sitio. Si se alimenta desde fuera, dibuja lo que lo alimenta.",
                    *(("component", x) for x in alone), level="warning", always=True)


def _asleep(c: Circuit):
    """What is off for good: its enable, or its reset, is on the ground. Of a regulator, any that turns it on; of the others, only those that turn it off with 0 V whoever makes it:
    the `EN` of a motor driver on the ground is often what turns it on."""
    for x, part in c.part.items():
        for p in c.pin_of[x] if part["kind"] not in (*HANDS_ON, "battery") else ():
            name = re.sub(r"[ _~/!-]|\(.*", "", c.pin[p]["name"].upper())
            sure = SLEEPS.fullmatch(name) or part["kind"] == "regulator" and TURNS_ON.fullmatch(name)
            if c.pin[p]["function"] in ("power", "ground", "phase") or p not in c.on or not (sure or TURNS_ON.fullmatch(name)):
                continue
            ground = [n for n in c.nets if c.nets[n]["function"] == "ground" and c.node.of(n) == c.node.of(p)]
            if not ground or c.node.of(p) != c.ground_at(p):
                continue
            if not sure:                                            # `nEN`, `~EN` or `EN#` is on with 0 V; of an `EN` alone, only its sheet knows
                if not re.match(r"N(?=EN)|[/~!]", c.pin[p]["name"].strip().upper()) and not re.search(r"[#*]$|_[NB]$", c.pin[p]["name"].strip().upper()):
                    c.lack("enable", x)
                continue
            (en, es), its = both([c.name(x)]), c.pin[p]["name"]
            if not any(c.drawn.of(n) == c.drawn.of(m) for n in ground for m in c.on[p]):
                c.lack("asleep", x)                                 # by a contact: it is how one turns it off
                continue
            gives, gives_es = (" and what hangs from it gets nothing", " y a lo que cuelga de ahí no le llega nada") if c.given_by(x) else ("", "")
            yield found(f"The pin «{its}» of {en}, {p}, is on the ground: by its name it is what turns it on, so it stays off{gives}. Take it off the ground, or leave it as its sheet says for a part that is always on.",
                        f"La patilla «{its}» de {es}, {p}, está en la masa: por su nombre es la que lo enciende, así que se queda apagado{gives_es}. Quítala de la masa, o déjala como diga su hoja para una pieza que está siempre encendida.",
                        ("component", x), ("pin", p), *(("net", n) for n in c.on[p]), level="warning")


def _coil(c: Circuit, x: str) -> list:
    """The pins of a contact that are not of what it joins, and that move it: those of the coil of a relay, or those by which a board with a relay is fed and told. [] if it is moved by hand."""
    part = c.made[x]
    if part["kind"] not in CONTACTS:
        return []
    of_its_contact = {p for k in part["links"] for p in k["pins"]}
    left = [p for p in part["pins"] if p["id"] not in of_its_contact and p["type"] != "not_connected"]
    names = [p["name"].upper() for p in left]
    if not of_its_contact:                                          # which pins are of its contact it does not say
        return [f"{x}:{p['id']}" for p, name in zip(left, names) if COIL.search(name)]
    moves = any(map(COIL.search, names)) or any(p["type"] in ("power_in", "in") for p in left) or len(left) == 2 and not any(map(LIGHT.search, names))
    return [f"{x}:{p['id']}" for p, name in zip(left, names) if not LIGHT.search(name)] if moves and part["kind"] == "switch" else []


def _board_of_a_relay(c: Circuit, x: str) -> tuple[list, list, list]:
    """Of a contact that is moved by a board with its supply, its ground and its command: (the pins of its supply that are on a line, those of its ground, those of its command). Three empty lists if it is not one, or if its command is on no line."""
    its = [p for p in _coil(c, x) if p in c.on]
    feeds, minus = ([p for p in its if c.pin[p]["function"] == f] for f in ("power", "ground"))
    told = [p for p in its if c.pin[p]["function"] not in CATEGORIES and c.pin[p]["type"] not in ("out", "power_out")]
    return (feeds, minus, told) if feeds and minus and told else ([], [], [])


def _coil_or_lamp(c: Circuit, x: str) -> list:
    """The two pins of a contact that are called as those of a lamp, `+` and `-` or `X1` and `X2`, if it has no other ones: many relays call those of their coil so. [] if it is not like that."""
    part = c.made[x]
    left = [p for p in part["pins"] if p["id"] not in {q for k in part["links"] for q in k["pins"]} and p["type"] != "not_connected"]
    two = [p["name"].upper().strip() for p in left] if part["kind"] == "switch" and part["links"] and len(left) == 2 else []
    return [f"{x}:{p['id']}" for p in left] if sorted(two) in (["+", "-"], ["X1", "X2"]) else []


def _bare_coils(c: Circuit):
    """The relays whose coil has no diode across it, by the names of their pins: what it gives back when it is switched off has nowhere to go."""
    across = {frozenset((c.node.of(a), c.node.of(b))) for a, ahead in c.leads.items() for b in ahead}
    for x, part in c.part.items():
        coil = [p for p in _coil(c, x) if p in c.on and COIL.search(c.pin[p]["name"].upper())]      # a solid state one has none
        if len(coil) == 2 and frozenset(map(c.node.of, coil)) not in across:
            c.lack("coil", x)


def _backwards(c: Circuit) -> list:
    """The same as `_turned`, of a diode the other way round: the supply is on its cathode, and what takes it on its anode."""
    out, dead = [], None
    for x, part in c.part.items():
        links = [k for k in part["links"] if k.get("one_way")] if part["kind"] in PASSES else ()
        for a, b in [(f"{x}:{k['pins'][0]}", f"{x}:{k['pins'][1]}") for k in links if len(k["pins"]) == 2]:
            if a not in c.on or b not in c.on or len(c.leads[c.rail[a]]) + len(c.comes[c.rail[b]]) != 2:      # of two with one end in common, which one it is cannot be told by this
                continue
            before, after = ([p for n in c.on[q] for p in c.on_node(n) if owner(p) != x] for q in (b, a))
            if (a, b) in c.back:
                sides = {c.drawn.of(n): side for side, q in enumerate((b, a)) for n in c.on[q]}
                before, after = ([p for p in before if any(sides.get(c.drawn.of(n)) == side for n in c.on[p])] for side in (0, 1))
                cell, load = ([p for p in ps if c.pin[p]["function"] == "ground" and c.kind(p) not in PASSES] for ps in (after, before))
                if not cell or not load or any(c.kind(p) != "battery" for p in cell) or any(c.kind(p) == "battery" for p in load):
                    continue
                (en, es), (rest, rest_es) = both([c.name(y) for y in dict.fromkeys(map(owner, cell))]), both([c.name(y) for y in dict.fromkeys(map(owner, load))])
                why, why_es = f"the minus of {en} is on its anode, {a}, and the ground of {rest} on its cathode, {b}", f"el negativo de {es} está en su ánodo, {a}, y la masa de {rest_es} en su cátodo, {b}"
                what, what_es = "No current goes back by it.", "La corriente no puede volver por él."
            else:
                if c.node.of(a) == c.node.of(b) or "ground" in {c.nets[n]["function"] for q in (a, b) for n in c.on[q]}:
                    continue
                if dead is None:
                    dead = {y for group in c.unpowered() for y in group}
                kinds = PASSES if before and all(c.kind(p) == "charger" for p in before if p in c.supplies) else (*PASSES, "battery")      # what a charger feeds is the battery
                takes = [p for p in after if c.pin[p]["function"] == "power" and c.kind(p) not in kinds and c.type[p] != "not_connected" and (p not in c.gives or owner(p) in dead or c.kind(p) == "battery")]
                gives = [p for p in before if p in c.supplies]
                fed = any(c.fed(n) for n in c.on[a]) and any(owner(q) not in dead for n in c.on[a] for q in c.sources(n))
                gives = [p for p in gives if owner(p) not in dead]
                if not takes or not gives or fed and any(p not in gives and c.pin[p]["function"] == "power" and p not in c.goes_through for p in before):
                    continue                                        # what is before it feeds something else too: it may be there on purpose, as that of a charger
                (en, es), (rest, rest_es) = both([c.name(y) for y in dict.fromkeys(map(owner, gives))]), both([c.name(y) for y in dict.fromkeys(map(owner, takes))])
                why, why_es = f"{en} feeds its cathode, {b}, and {rest} hangs from its anode, {a}", f"{es} alimenta su cátodo, {b}, y de su ánodo, {a}, cuelga {rest_es}"
                what, what_es = "It lets nothing through that way.", "Hacia ahí no deja pasar nada."
            name, name_es = both([c.name(x)])
            out.append((x, [a, b], {a: b, b: a}, found(
                f"The diode of {name} is the other way round: {why}. {what} Swap its two wires: the supply goes into the anode, and comes out by the cathode, the end with the stripe."
                if (a, b) not in c.back else f"The diode of {name} is the other way round: {why}. {what} Swap its two wires: the cathode, the end with the stripe, goes to the minus of the battery.",
                f"El diodo de {name_es} está al revés: {why_es}. {what_es} Cambia sus dos hilos: la alimentación entra por el ánodo y sale por el cátodo, el extremo de la raya."
                if (a, b) not in c.back else f"El diodo de {name_es} está al revés: {why_es}. {what_es} Cambia sus dos hilos: el cátodo, el extremo de la raya, va al negativo de la batería.",
                ("component", x), ("pin", a), ("pin", b))))
    return out


def _past_a_diode(c: Circuit):
    """What gets by a diode to the line of a supply that has none: while it has more voltage, it pushes current into it, and nothing limits it."""
    said, dead = set(), {x for group in c.unpowered() for x in group}
    for rail in c.comes:
        at = c.node.of(rail)
        bare = [p for p in c.supplies if c.node.of(p) == at and c.rail[p] not in c.comes]
        for a in c.comes[rail] if bare else ():
            before = c.sources(a) if c.node.of(a) != at else []
            for p in bare:
                who = [q for q in before if q != p and owner(q) not in dead]
                if not who or (at, p, *who) in said:
                    continue
                said.add((at, p, *who))
                most, least = c.volts_between(c.node.of(a), c.ground_at(p)), c.own_volts(p)
                if most is None or least is None:
                    c.lack("beside", *dict.fromkeys(map(owner, (*who, p))))
                elif over(most[1], least[0] * (1 + CLOSE)):
                    (en, es), (one, one_es) = both([c.name(x) for x in dict.fromkeys(map(owner, who))]), both([c.name(owner(p))])
                    yield found(f"{en} may give up to {most[1]:g} V, by a diode, to the line of {one}, which gives from {least[0]:g} V and has none: while it gives less, current goes into it, and a battery may catch fire. "
                                f"Put a diode in {one} too, or take one of the two off.",
                                f"{es} puede dar hasta {most[1]:g} V, por un diodo, a la línea de {one_es}, que da desde {least[0]:g} V y no lo tiene: mientras da menos, le entra corriente, y una batería puede arder. "
                                f"Pon también un diodo en {one_es}, o quita una de las dos.",
                                *(("pin", q) for q in (*who, p)), *(("net", n) for n in c.on[p]))


def _throws(c: Circuit) -> list:
    """[(the part of a contact, the pins it joins when it is closed)], one for each link: of one that joins its middle to one side or to the other, each side is a throw."""
    return [(x, pins) for x, part in c.part.items() if part["kind"] in CONTACTS for k in part["links"] if not k.get("one_way") and len(pins := [p for q in k["pins"] if (p := f"{x}:{q}") in c.on]) > 1]


def _put_together(c: Circuit, feed: dict, one: Joined):
    """(supplies, supplies, the contacts that join them when they are closed) of two groups of lines, each one with its own. By one contact, or by several one after another;
    never by the two throws of one, which are not closed at once. `feed`: group → what feeds it."""
    ways = defaultdict(list)                                        # group → (the one past a contact, that contact, its pins)
    for x, pins in _throws(c):
        at = list(dict.fromkeys(one.of(n) for p in pins for n in c.on[p] if c.nets[n]["function"] == "power"))
        for a in at:
            ways[a] += [(b, x, frozenset(pins)) for b in at if b != a]
    done = set()
    for start in sorted((g for g in feed if g in ways), key=lambda g: min(p for _, p in feed[g])):
        left, seen = [(start, ())], {start}
        for at, by in left:                                         # it grows as it is gone through
            for to, x, pins in ways[at]:
                if to in seen or any(x == y and pins & others for y, others in by):
                    continue
                seen.add(to)
                closed = (*by, (x, pins))
                if feed.get(to):
                    if frozenset((start, to)) not in done:
                        done.add(frozenset((start, to)))
                        yield feed[start], feed[to], sorted({y for y, _ in closed})
                else:
                    left.append((to, closed))


def _which_one(c: Circuit, pins: list) -> tuple[str, str, list]:
    """What there is to say of several supplies that end on one line, in the two languages: how much each one gives, if they are not alike, what does not take the most of them, and what to do;
    and the pins by which a board that gives there takes its own supply, if nothing gets to them."""
    who = dict.fromkeys(map(owner, pins))
    gives = {x: widest(c.own_volts(p) for p in pins if owner(p) == x) for x in who}
    made = [p for p in pins if c.kind(p) not in ("battery", "regulator", *PASSES)]     # what a board makes for others: it is no way in
    alike, volts, volts_es, hurt = None not in gives.values() and not over(max(v[1] for v in gives.values()), min(v[1] for v in gives.values()) * (1 + CLOSE)), "", "", {}
    if not alike and any(gives.values()):
        volts, volts_es = some([(f"{both([c.name(x)])[0]} gives {spread(v)[0]}", f"{both([c.name(x)])[1]} da {spread(v)[1]}") for x, v in gives.items() if v])
        volts, volts_es = f" {volts}.", f" {volts_es}."
    for p in c.on_node(pins[0]):
        gets = c.gets(p) if c.pin[p]["function"] == "power" and p not in c.gives and p not in c.goes_through and c.type[p] != "not_connected" else None
        if gets and (most := _range(c, p)[1]) is not None and over(gets[1], most):
            hurt.setdefault(owner(p), (gets[1], most))
    if hurt:
        en, es = some([(f"{both([c.name(x)])[0]} would get {v:g} V and takes up to {most:g} V", f"a {both([c.name(x)])[1]} le llegarían {v:g} V y aguanta hasta {most:g} V") for x, (v, most) in hurt.items()], 3)
        volts, volts_es = f"{volts} Besides, {en}.", f"{volts_es} Además, {es}."
    if made and len(who) > len(set(map(owner, made))):
        (en, es), (rest, rest_es) = both([c.name(x) for x in dict.fromkeys(map(owner, made))]), both([c.name(x) for x in who if x not in set(map(owner, made))])
        boards, lines = set(map(owner, made)), {n for p in made for n in c.on[p]}
        free = [p for p in _free(c) if owner(p) in boards and c.pin[p]["function"] == "power"]
        way_in = [p for x in boards for p in c.pin_of[x] if p in c.on and c.type[p] == "power_in" and c.pin[p]["function"] == "power" and p not in pins and any(owner(q) != x for n in c.on[p] for q in c.sources(n))]
        if {owner(p) for p in way_in if lines.intersection(c.on[p])} == boards:
            return f"{volts} {en} takes its supply from that line, by {few(way_in, 2)}: take {few(made, 2)}, which gives a voltage and is no way in, off it.", \
                f"{volts_es} {es} toma su alimentación de esa línea, por {few(way_in, 2)}: quita de ahí {few(made, 2)}, que da voltaje y no es una entrada.", []
        fed = set(map(owner, way_in))
        to, to_es = (f"to {few(free, 2)}, by which", f"a {few(free, 2)}, por donde") if free else ("to the pin by which", "a la patilla por la que")
        do, do_es = (f": {en} already {'has its' if len(boards) == 1 else 'have their'} supply by another way in.", f": {es} ya {'tiene' if len(boards) == 1 else 'tienen'} su alimentación por otra entrada.") if fed == boards else \
            (f", and {to} {en} takes its supply, with its minus on the ground of that same plug.", f", y llévalo {to_es} {es} toma su alimentación, con su negativo en la masa de ese mismo enchufe.")
        return f"{volts} {few(made, 2)} of {en} gives a voltage, and is no way in: take {rest} off it{do}", f"{volts_es} {few(made, 2)} de {es} da voltaje, y no es una entrada: quita de ahí {rest_es}{do_es}", free
    if hurt:
        return f"{volts} Leave one: with a diode in each, all that hangs from there would get the most of them.", f"{volts_es} Deja una: con un diodo en cada una, a todo lo que cuelga de ahí le llegaría lo de la que más da.", []
    plugged = [x for x in who if c.kind(f"{x}:{c.part[x]['pins'][0]['id']}") == "regulator" and not any(p in c.on for p in c.could_take(x))]     # of what takes its supply from outside the design
    if plugged and len(cells := [x for x in who if c.part[x]["kind"] == "battery"]) == len(who) - len(plugged) and cells:
        (en, es), (one, one_es) = both([c.name(x) for x in plugged]), both([c.name(x) for x in cells])
        return f"{volts} Leave one, or put a diode in each. If {en} is the charger of {one}, its part has to say that it is a charger. With a diode in the battery it does not charge.", \
            f"{volts_es} Deja una, o pon un diodo en cada una. Si {es} es el cargador de {one_es}, su pieza tiene que decir que es un cargador. Con un diodo en la batería, no carga.", []
    return f"{volts} Leave one, or put a diode in each.", \
        f"{volts_es} Deja una, o pon un diodo en cada una.", []


@rule("error")
def supplies_in_parallel(c: Circuit):
    """What gives a voltage beside another one that does too: on one line, past a diode, or on the two sides of a contact, as soon as it is closed. And a charger that nothing takes off its battery."""
    yield from _past_a_diode(c)
    for p, cells, way, back in _charging(c):
        if not any(c.kind(q) in (*CONTACTS, "connector") for q in (*(q for q, _ in way), *(q for q, _ in back))):
            (en, es), (rest, rest_es) = both([c.name(owner(p))]), both([c.name(owner(q)) for q in cells])
            yield found(f"{en} is always joined to {rest}: there is no switch and no plug between them. If it does not cut off by itself, it goes on with the battery full; and off, the battery may empty into it. "
                        "Put a switch or a plug between them, unless its sheet says that it may be left joined.",
                        f"{es} está siempre unido a {rest_es}: entre los dos no hay interruptor ni enchufe. Si no corta solo, sigue con la batería llena; y apagado, la batería se puede vaciar en él. "
                        "Pon entre los dos un interruptor o un enchufe, salvo que su hoja diga que se puede dejar unido.", ("component", owner(p)), *(("component", owner(q)) for q in cells), level="warning")
    for said in (*c.put_right["supplies_in_parallel"], *(said for said, *_ in _together(c))):
        c.told.update(a["id"] for a in said["at"] if a["kind"] == "pin")
        yield said
    c.seen("volts", *c.supplies)                                    # what gives: with nothing else that gives beside it, nothing gets to it; and otherwise, it has just been said


def _apart(c: Circuit) -> list:
    """The same as `_turned`, of supplies that end on one line, if it is seen which one has to go: the one of another voltage than what the line says, or the contact that joins them."""
    return [(owner(cut[0]), cut, dict.fromkeys(cut), said) for said, cut, _ in _together(c) if cut][:1]


def _each_alone(c: Circuit, parts: dict) -> list:
    """[(the same design with one of the supplies that are on one line alone there, the names of those that are left)], of each of them but a charger: what is told is to leave one, and nobody knows which."""
    groups = [(list(dict.fromkeys(owner(p) for p in pins if c.kind(p) != "charger")) or [owner(pins[0])], pins) for *_, pins in _together(c)]
    out = []
    for i in range(min(MOST_TURNED, max((len(who) for who, _ in groups), default=0))):
        left = [who[min(i, len(who) - 1)] for who, _ in groups]
        out.append((Circuit(tidy(put_right(c.design, {p: None for (_, pins), x in zip(groups, left) for p in pins if owner(p) != x})), parts, at=c.at), both([c.name(x) for x in dict.fromkeys(left)])))
    return out


CHARGED = 0.01                                                      # how much over the voltage at which a battery is full its charger may end: assumed, ours


def _charging(c: Circuit) -> list:
    """[(the pin by which a charger gives, the batteries it charges, from its plus to its minus, the way from the one to the others, [(pin, the line by which it is got to)], and the way back)]. Of several
    batteries side by side, one for each."""
    out, ground = [], lambda q: c.pin[q]["function"] == "ground" and c.kind(q) not in PASSES
    if not c.charges:
        return out
    beside, rails = defaultdict(list), defaultdict(list)
    for n in c.nets.values():
        pins = [(w["from"], w["to"]) for w in c.wires.get(n["id"], ()) if w["from"] in c.pin and w["to"] in c.pin] or [(n["pins"][0], q) for q in n["pins"][1:]]
        for a, b in pins:
            beside[a].append((b, n))
            beside[b].append((a, n))
    for q in c.on:
        rails[c.one_ground(q) if ground(q) else c.rail[q]].append(q)

    def ahead(q: str) -> list:
        near = rails[c.one_ground(q) if ground(q) else c.rail[q]]
        return beside.get(q, []) + [(r, None) for r in (*near, *(r for rail in (*c.leads.get(c.rail[q], ()), *c.comes.get(c.rail[q], ())) for r in c.with_rail[rail])) if r != q and r in c.on]
    for p, ways in c.charges.items():
        for cells in ways:
            minus, last = c.ground_of(p), c.ground_of(cells[-1])
            low, end = next((q for q in c.with_rail.get(minus, ()) if q in c.on), None), next((q for q in c.with_rail.get(last, ()) if q in c.on), None)
            out.append((p, cells, _path(p, cells[0], ahead), _path(low, end, ahead) if low and end else []))
    return out


def _not_of_that_battery(c: Circuit):
    """A charger that ends at another voltage than that of its battery when it is full. More, and it goes on putting current into it once it is full."""
    for p, cells, *_ in _charging(c):
        full, ends, bare = [c.figure(owner(q), "supply_max_v") for q in cells], c.own_volts(p), [owner(q) for q in cells]
        c.seen("volts", p)
        if ends is None:
            c.lack("charger_v", owner(p))
        if None in full:
            c.lack("full_v", *(x for x, v in zip(bare, full) if v is None))
        if ends is None or None in full or not (more := over(ends[1], sum(full) * (1 + CHARGED))) and not over(sum(full) * (1 - CLOSE), ends[1]):
            continue
        (en, es), (rest, rest_es), one = both([c.name(owner(p))]), both([c.name(x) for x in bare]), len(cells) == 1
        what, what_es = ("it goes on putting current into it once it is full, and it may burn", "le sigue metiendo corriente cuando ya está llena, y puede arder") if more else \
            ("it does not fill it, and while the battery has more than that, current goes from it into the charger", "no la llena, y mientras la batería tiene más que eso, entra corriente de ella en el cargador")
        yield found(f"{en} ends the charge at {ends[1]:g} V, and {rest} {'is' if one else 'are'} full at {sum(full):g} V: {what}. Use the charger of that battery: of its chemistry and of its number of cells.",
                    f"{es} acaba la carga en {ends[1]:g} V, y {rest_es} {'está llena' if one else 'están llenas'} con {sum(full):g} V: {what_es}. Usa el cargador de esa batería: de su química y de su número de celdas.",
                    ("pin", p), *(("pin", q) for q in cells))


def _charges_too_fast(c: Circuit):
    """What a charger puts into its battery, against what this one takes while it charges and what there is on the way lets through."""
    for p, cells, way, back in _charging(c):
        x, (en, es) = owner(p), both([c.name(owner(p))])
        amps = min((a for a in (c.figure(x, "max_a"), c.pin[p]["max_a"]) if a is not None), default=None)
        if amps is None:
            c.lack("charger_a", x)
            continue
        for y in dict.fromkeys(map(owner, cells)):
            most = c.figure(y, "max_charge_a")
            if most is None:
                c.lack("charge_a", y)
            elif over(amps, most):
                one, one_es = both([c.name(y)])
                yield found(f"{en} puts up to {ampere(amps, True)} into {one}, which takes {ampere(most, True)} while it charges{doubt_of(c, y, 'max_charge_a')[0]}: it gets hot, and it may burn. Set the charger to that, or use one that gives less.",
                            f"{es} mete hasta {ampere(amps, True)} en {one_es}, que admite {ampere(most, True)} al cargar{doubt_of(c, y, 'max_charge_a')[1]}: se calienta, y puede arder. Ajusta el cargador a eso, o usa uno que dé menos.",
                            ("component", x), ("component", y))
        thin = {}
        for q, _ in (*way, *back):
            y = owner(q)
            if c.kind(q) in PASSES and y not in thin and (most := min((a for a in (c.figure(y, "max_a"), c.pin[q]["max_a"]) if a is not None), default=None)) is not None and over(amps, most):
                thin[y] = most
        for most in dict.fromkeys(thin.values()):
            ones = [y for y, a in thin.items() if a == most]
            (one, one_es), more = both([c.name(y) for y in ones]), len(ones) > 1
            yield found(f"{en} puts up to {ampere(amps, True)} through {one}, which let{'s' * (not more)} {ampere(most, True)} through. Put {'some' if more else 'one'} that take{'s' * (not more)} them, or use a charger that gives less.",
                        f"{es} mete hasta {ampere(amps, True)} por {one_es}, que deja{'n' * more} pasar {ampere(most, True)}. Pon {'otros' if more else 'uno'} que los aguante{'n' * more}, o usa un cargador que dé menos.", ("component", x), *(("component", y) for y in ones))


def _charged_by(c: Circuit) -> list:
    """[(amperes, the wires)] by which all that a charger gives goes, for there is no other way."""
    out = []
    for p, _, way, back in _charging(c):
        amps = min((a for a in (c.figure(owner(p), "max_a"), c.pin[p]["max_a"]) if a is not None), default=None)
        for (a, _), (b, n) in zip((*way, *back), (*way, *back)[1:]):
            if amps and n and n["id"] not in c.ringed and (wires := [w for w in c.wires.get(n["id"], ()) if {w["from"], w["to"]} == {a, b}]) and len(wires) == 1:
                out.append((amps, wires))
    return out


def _together(c: Circuit):
    """(what is said of several supplies that end on one line, the pins that have to come off it, if it is seen which ones, those by which they all get there)."""

    def fed(apart: tuple, passing) -> tuple[Joined, dict]:
        """What feeds each line, with those that a part joins as one, unless it is of these kinds, and without the pins that only hand on. What
        comes through a diode does not let another one in."""
        one, feed = Joined(), defaultdict(list)
        for pins in c.with_rail.values():
            nets = [n for p in pins for n in c.on.get(p, ()) if c.nets[n]["function"] == "power"]
            if nets and c.kind(pins[0]) not in apart:
                one.join(nets)
        for n in c.nets.values():
            for p in c.feeders(n["id"]) if n["function"] == "power" else ():
                if not passing(p) and c.rail[p] not in c.comes:
                    feed[one.of(n["id"])].append((n["id"], p))
        return one, feed
    said = set()
    # Past a fuse or a plug it is still the same line; past a switch, as soon as it is closed. And the way out of a distribution is not a way in
    one, feed = fed(CONTACTS, c.passes)
    for givers in [g for f in (feed, fed(PASSES, c.handed.__contains__)[1]) for g in f.values() if len({owner(p) for _, p in g}) > 1]:
        if said & {n for n, _ in givers}:
            continue
        said |= {n for n, _ in givers}
        en, es = both([c.name(x) for x in sorted({owner(p) for _, p in givers})])
        pins = [p for _, p in givers]
        more, more_es, free = _which_one(c, pins)
        says = {v for n, _ in givers if (v := c.nets[n]["voltage_v"]) is not None}
        fits = [p for p in pins if (v := c.own_volts(p)) and all(not over(v[0] * (1 - CLOSE), x) and not over(x, v[1] * (1 + CLOSE)) for x in says)] if says else []
        cut = [p for p in pins if p not in fits] if len({owner(p) for p in fits}) == 1 and len({c.ground_at(p) for p in pins}) == 1 else []
        yield found(f"{en} feed the same line: the one with more voltage pushes current into the other.{more}",
                    f"{es} alimentan la misma línea: la que tiene más voltaje mete corriente en la otra.{more_es}",
                    *(("pin", p) for p in (*pins, *free)), *(("net", n) for n in {n: 0 for n, _ in givers})), cut, pins
    for ours, theirs, contacts in _put_together(c, feed, one):
        givers = [*ours, *theirs]
        if len({owner(p) for _, p in givers}) < 2 or said & {n for n, _ in ours} and said & {n for n, _ in theirs}:
            continue
        opens = [x for x in contacts if x not in c.at]              # of one that chooses, where it is is said before
        (en, es), (by, by_es) = both([c.name(x) for x in dict.fromkeys(owner(p) for _, p in givers)]), both([c.name(x) for x in opens or contacts])
        more, more_es, free = _which_one(c, [p for _, p in givers])
        there = {n for n in c.nets if one.of(n) == one.of(theirs[0][0])}
        when, when_es = ("", "") if not opens else (f"As soon as {by} is closed, ", f"Al cerrar {by_es}, ") if len(opens) == 1 else (f"With {by} closed at once, ", f"Con {by_es} cerrados a la vez, ")
        yield found(f"{when}{en} feed the same line: the one with more voltage pushes current into the other.{more}",
                    f"{when_es}{es} alimentan la misma línea: la que tiene más voltaje mete corriente en la otra.{more_es}",
                    *(("component", x) for x in contacts), *(("pin", p) for p in (*(p for _, p in givers), *free)), *(("net", n) for n in {n: 0 for n, _ in givers}), level=None if len(contacts) == 1 else "warning"), \
            [p for p in c.pin_of[contacts[0]] if p in c.goes_through and there.intersection(c.on.get(p, ()))] if len(contacts) == 1 else [], [p for _, p in givers]


def _gives_too_much(c: Circuit, said: set):
    """What each component may be asked for, against what it gives: by each pin, by what is one line inside it, by a group of pins, and whole.
    `said`: the parts of which it says something."""
    row = defaultdict(list)                                         # those alike that only hand on what gets in → (how much, the part, its lines)
    for x, part in c.part.items():
        if part["kind"] in CONTACTS:
            continue                                                # `breaks_too_much` looks at them
        lines, limits, together, groups, doubts = c.given_by(x), [], defaultdict(dict), part.get("shared_limits", ()), []
        for n, pins in lines.items():
            together[c.rail[pins[0]]][n] = pins                     # what is one line inside the part has one limit, though it goes out by several
        each = part["kind"] in PASSES and c.figure(x, "max_a") is not None      # that of a pin is of its plug, and the whole has its own, below
        for nets in together.values():
            most = {p: c.pin[p]["max_a"] for pins in nets.values() for p in pins}
            for n, pins in nets.items():
                own = [most[p] for p in pins]
                if None not in own:                                 # a small one is not saved by a big one beside it
                    limits.append(([n], sum(own), doubt_pin(c, pins[0], "max_a"), pins if each or len(set(most.values())) > 1 else [], ("", "")))
            known = [p for p in most if most[p] is not None]
            if known and len(most) > 1 and not each and not any({p.split(":")[1] for p in most} <= set(g["pins"]) for g in groups):
                p = max(known, key=most.get)                        # several ways out of one line inside the part, that does not say what they give between them all
                doubts.append((list(nets), most[p], doubt_pin(c, p, "max_a"), known))
        for g in groups:
            pins = {f"{x}:{p}" for p in g["pins"]}
            nets = [n for n, by in lines.items() if pins & set(by)]
            more = g.get("raised")
            raised = more and c.components[x]["settings"].get(more["setting"]) is True
            f = more["max_a"] if raised else g["max_a"]
            if f["value"] is None:
                continue
            known = more and not raised and more["max_a"]["value"] is not None
            limits.append((nets, f["value"], doubt(c, x, f"{g['id']}: max_a", f), [],
                           (f" by «{g['name']['en']}», all of them" + (f" ({ampere(more['max_a']['value'], True)} with «{more['setting']}» on, in its settings)" if known else ""),
                            f" por «{g['name']['es']}», entre todas" + (f" ({ampere(more['max_a']['value'], True)} con «{more['setting']}» puesto, en sus ajustes)" if known else ""))))
        if lines and part["kind"] in SOURCES:
            whole = c.figure(x, "max_a")
            if whole is not None:                                   # of a regulator, of what it makes, and not of what gets in and goes on past a diode it has inside
                limits.append(([n for n, by in lines.items() if part["kind"] != "regulator" or not all(p in c.handed for p in by)], whole, doubt_of(c, x, "max_a"), [], ("", "")))
        if any(c.takers(n) for n in lines.keys() - {n for nets, *_ in (*limits, *doubts) for n in nets}):
            c.lack("gives", x)
        c.seen("gives", x)                                          # each line it feeds has a limit to be compared with, or it has just been said
        for nets, most, sure, pins, (of, of_es) in limits:
            amps = sum(c.asked(n) for n in nets)
            if over(amps, most):
                said.add(x)
                if not pins and part["kind"] not in PASSES and all(p in c.handed for n in nets for p in lines[n]):
                    row[c.components[x]["part"], most, sure].append((amps, x, nets))
                    break
                (en, es), (names, names_es) = both([c.name(x)]), c.called(nets)
                by, by_es = (f" by {few(pins, 4)}", f" por {few(pins, 4)}") if pins else (of, of_es)
                yield found(f"What is on {names} may ask for {ampere(amps)} at once and {en} gives {ampere(most, True)}{sure[0]}{by}. Lower the limits, or change it.",
                            f"Lo que hay en {names_es} puede pedir {ampere(amps)} a la vez y {es} da {ampere(most, True)}{sure[1]}{by_es}. Baja los límites, o cámbialo.",
                            ("component", x), *(("net", n) for n in nets), *(("pin", p) for p in pins))
                break
        else:
            for nets, most, sure, pins in doubts:
                amps = sum(c.asked(n) for n in nets)
                if over(amps, most):
                    (en, es), (names, names_es) = both([c.name(x)]), c.called(nets)
                    yield found(f"What is on {names} may ask for {ampere(amps)} at once, and {en} gives {ampere(most, True)}{sure[0]} by {few(pins, 4)}: its part does not say whether that is of each one or of them all together. Count on "
                                f"{ampere(most, True)} between them all, or, if its sheet says that it is of each one, write in its part what they give together.",
                                f"Lo que hay en {names_es} puede pedir {ampere(amps)} a la vez, y {es} da {ampere(most, True)}{sure[1]} por {few(pins, 4)}: su pieza no dice si es por cada una o entre todas. Cuenta con "
                                f"{ampere(most, True)} entre todas o, si su hoja dice que es por cada una, escribe en su pieza lo que dan juntas.",
                                ("component", x), *(("net", n) for n in nets), *(("pin", p) for p in pins), level="warning")
    for (_, most, sure), ones in row.items():
        ones.sort(key=lambda a: -a[0])
        (amps, x, nets), more = ones[0], [y for _, y, _ in ones[1:]]
        (en, es), (names, names_es) = both([c.name(x)]), c.called(nets)
        rest, rest_es = _behind(c, more)
        yield found(f"What is on {names} may ask for {ampere(amps)} at once and {en} lets {ampere(most, True)}{sure[0]} go on through it.{rest} Lower the limits, or feed the end of the row by another way.",
                    f"Lo que hay en {names_es} puede pedir {ampere(amps)} a la vez y {es} deja seguir {ampere(most, True)}{sure[1]}.{rest_es} Baja los límites, o alimenta el final de la fila por otro lado.",
                    *(("component", y) for _, y, _ in ones), *(("net", n) for n in dict.fromkeys(n for *_, nets in ones for n in nets)))


COIL = re.compile(r"COIL|BOBINA|^A[12]\b|^8[56]\b")                # the pins of a relay that are not of its contact, as they are called: those of IEC 60947 and those of a car, DIN 72552
LIGHT = re.compile(r"LED|LAMP|LUZ|^X[12]\b|^[+-]$")                 # and those of the lamp of a button
MAKES, BREAKS = re.compile(r"N\.?O\.?\d*|87"), re.compile(r"N\.?C\.?\d*|87A")      # the side that is closed with voltage on the coil, and the one that is closed at rest
LOW_V, SINK_A = 0.4, 0.003                                          # what an I2C line has to get down to, and what a part of its standard and fast modes has to take: UM10204, rev. 7, 7.1
SMALL_A = 5                                                         # a battery or a plug-in supply that gives up to this, and does not say whether it cuts by itself, is asked, and not told to have a fuse: assumed, ours
SLEEPS = re.compile(r"N?(SLEEP|SLP|STBY|STANDBY|RESET|RST)N?|RUN|CHIPPU|3V3EN")      # what a part has to have high to work, whoever makes it
TURNS_ON = re.compile(r"N?(EN|ENA|ENABLE|SHDN|SHUTDOWN|ONOFF|SD)")             # and of a regulator, that either way needs it high
ROOM_C, HOT_C = 20, 65                                              # around a fuse, in the open and in a closed box beside what gets hot: assumed, ours


def _when_hot(c: Circuit, said: set):
    """What gives less with heat around it, such as a fuse: its rating is not what it lets through without stopping."""
    for x, part in c.part.items():
        at, lines = part["electrical"].get("max_a_at"), c.given_by(x)
        if not at or not lines or x in said:
            continue                                                # over its rating, `_gives_too_much` says it
        amps, whole = sum(c.asked(n) for n in lines), c.figure(x, "max_a")
        first = next((a for a in at if a["temp_c"] >= ROOM_C and over(amps, a["value"])), None)
        if not first or first["temp_c"] > HOT_C:
            continue
        cold, (en, es), (names, names_es) = first["temp_c"] <= ROOM_C, both([c.name(x)]), c.called(lines)
        sure = doubt(c, x, "max_a_at", {"origin": "source" if first.get("source") else "assumed", "source": first.get("source")})
        rated, rated_es = ("", "") if whole is None else (f", though it is called one of {ampere(whole, True)}", f", aunque se llame de {ampere(whole, True)}")
        yield found(f"What is on {names} may ask for {ampere(amps)} at once, and with {first['temp_c']:g} °C around it {en} lets {ampere(first['value'], True)}{sure[0]} through without stopping{rated}: it may open with nothing wrong. "
                    + ("Lower the limits, or put a bigger one, if its wires take it." if cold else "Keep it away from what gets hot, lower the limits, or put a bigger one, if its wires take it."),
                    f"Lo que hay en {names_es} puede pedir {ampere(amps)} a la vez, y con {first['temp_c']:g} °C alrededor {es} deja pasar {ampere(first['value'], True)}{sure[1]} sin parar{rated_es}: puede saltar sin que falle nada. "
                    + ("Baja los límites, o pon uno mayor, si sus hilos lo aguantan." if cold else "Ponlo lejos de lo que se calienta, baja los límites, o pon uno mayor, si sus hilos lo aguantan."),
                    ("component", x), *(("net", n) for n in lines), level="warning")


def _behind(c: Circuit, more: list) -> tuple[str, str]:
    """What is said of the others of a row that are over their limit too: it is one fault, and it is said of the first one."""
    if not more:
        return "", ""
    en, es = both([c.name(y) for y in more])
    return f" It is the same with {en}, behind, with less.", f" A {es}, detrás, le{'s' if len(more) > 1 else ''} pasa lo mismo, con menos."


def _takes_too_much(c: Circuit, said: set):
    """What gets into a component by its pins, with what goes on through it, against what these take. Several on one line share it alike, as do two wires of one length."""
    into, row = defaultdict(list), defaultdict(list)                # and of those alike, one after another in a row → (how much, its pins, its line)
    for n in c.nets.values():
        for p in n["pins"] if n["function"] == "power" else ():
            if c.type[p] == "power_in" and c.pin[p]["function"] != "ground":
                into[owner(p), n["id"]].append(p)
    for (x, n), pins in into.items():
        most, amps = {p: c.pin[p]["max_a"] for p in pins if c.pin[p]["max_a"] is not None}, c.asks(x, n)
        if x in said or (c.part[x]["kind"] in CONTACTS and (whole := c.figure(x, "max_a")) is not None and over(amps, whole)):
            continue                                                # it is said of what it lets through, there or in `breaks_too_much`
        small = [p for p in most if over(amps / len(pins), most[p])]
        if not small:
            continue
        (en, es), (names, names_es), sure = both([c.name(x)]), c.called([n]), doubt_pin(c, small[0], "max_a")
        light = (("component", x), *(("pin", p) for p in pins), ("net", n))
        if len(most) == len(pins) and over(amps, sum(most.values())):
            row[c.components[x]["part"], tuple(p.partition(":")[2] for p in pins), sum(most.values()), sure].append((amps, pins, n))
        else:
            yield found(f"By the {len(pins)} pins of {en} on {names} may get in {ampere(amps)}, with what goes on through it: shared alike, {ampere(amps / len(pins))} by each one, and {few(small, 4)} takes {ampere(most[small[0]], True)}{sure[0]}. "
                        "Leave out the one that takes less, or feed what goes after it by another way.",
                        f"Por las {len(pins)} patillas de {es} en {names_es} pueden entrar {ampere(amps)}, con lo que sigue por él: a partes iguales, {ampere(amps / len(pins))} por cada una, y {few(small, 4)} aguanta {ampere(most[small[0]], True)}{sure[1]}. "
                        "Deja fuera la que aguanta menos, o alimenta lo que va detrás por otro lado.", *light, level="warning")
    for (*_, most, sure), ones in row.items():
        ones.sort(key=lambda a: -a[0])
        (amps, pins, n), more = ones[0], [owner(ps[0]) for _, ps, _ in ones[1:]]
        (en, es), (names, names_es), (rest, rest_es) = both([c.name(owner(pins[0]))]), c.called([n]), _behind(c, more)
        yield found(f"By {few(pins, 4)} of {en} may get in {ampere(amps)} from {names}, with what goes on through it, and it takes {ampere(most, True)}{sure[0]}.{rest} Share it out, or feed what goes after it by another way.",
                    f"Por {few(pins, 4)} de {es} pueden entrar {ampere(amps)} de {names_es}, con lo que sigue por él, y aguanta {ampere(most, True)}{sure[1]}.{rest_es} Repártelo, o alimenta lo que va detrás por otro lado.",
                    *(("component", owner(ps[0])) for _, ps, _ in ones), *(("pin", p) for _, ps, _ in ones for p in ps), *(("net", n) for n in dict.fromkeys(n for *_, n in ones)))


def _limit(c: Circuit, pin: str) -> tuple[float | None, bool, tuple[str, str]]:
    """(the most this pin gives or takes, whether that is only for a moment, what goes beside the figure)."""
    x = c.pin[pin]
    brief = x["max_a"] is None and x.get("peak_a") is not None
    most = x["peak_a"] if brief else x["max_a"]
    return most, brief, ("", "") if most is None else doubt_pin(c, pin, "peak_a" if brief else "max_a")


def _takes_by_phase(c: Circuit, pin: str) -> tuple[float | None, bool, tuple[str, str]]:
    """The same of a motor, or of a plug on its way: if its pin does not say what it takes without stopping, that of the whole part goes before a peak."""
    x = owner(pin)
    if c.pin[pin]["max_a"] is None and (whole := c.figure(x, "max_a")) is not None:
        return whole, False, doubt_of(c, x, "max_a")
    return _limit(c, pin)


def _phases(c: Circuit) -> tuple[list, dict]:
    """(what there is to say of the current of the phases, line → (amperes it may carry, whether it is what its driver has been told)). What is
    only for a moment is looked at against what takes it, and not against the wires, whose tables are of a current that does not stop."""
    said, carried = [], {}
    for nets in c.buses.values():
        if not any(c.nets[n]["function"] == "phase" for n in nets):
            continue
        pins, wires = [p for p, _ in c.pins_of(nets)], [w["id"] for w in c.wires_of(nets)]
        outs = [p for p in pins if c.pin[p]["type"] == "out"]
        if len({c.rail[p] for p in outs}) != 1:
            if outs:                                                # `output_against_output` says it
                c.seen("phase", *map(owner, pins))
                c.seen("amps", *wires)
            continue
        p, x = outs[0], owner(outs[0])
        told, (most, brief, sure) = c.components[x]["settings"].get("max_phase_a"), _limit(c, p)
        if told is None and most is None:
            c.lack("phase", x, of=("amps", *wires))
            c.seen("phase", *map(owner, pins))
            continue
        if told is None and brief:
            c.lack("phase_peak", x, of=("amps", *wires))
        else:
            carried.update(dict.fromkeys(nets, (told or most, told is not None)))
        if most is None:
            c.lack("phase_gives", x, of=("phase", x))
        c.holds("phase", x, told if told is not None else most, most)
        if told is not None and most is not None and over(told, most):
            said.append(("driver", x, None, told, most, brief, sure, [p]))
        for q in pins:
            if c.kind(q) not in MOTORS and c.kind(q) not in PASSES:
                continue
            takes, for_a_moment, unsure = _takes_by_phase(c, q)
            if takes is None and c.kind(q) in MOTORS:
                c.lack("phase_takes", owner(q), of=("phase", owner(q)))
            elif not c.holds("phase", owner(q), told or most, takes):
                said.append(("told" if told is not None else "brief" if brief else "peak", owner(q), x, told or most, takes, for_a_moment, unsure, [q]))
    out = []
    for (what, x, by, amps, most, brief, sure), same in _alike(said, lambda a: a[:7]).items():
        (en, es), pins = both([c.name(x)]), [p for a in same for p in a[7]]
        of, of_es = ("peaks of ", "picos de ") if brief else ("", "")
        light = (("component", x), *(("pin", p) for p in pins))
        if what == "driver":
            out.append(found(f"{en} has been told to give {ampere(amps, True)} by each phase, and it gives {of}{ampere(most, True)}{sure[0]}. Tell it less.",
                             f"A {es} se le ha dicho que dé {ampere(amps, True)} por fase, y da {of_es}{ampere(most, True)}{sure[1]}. Pídele menos.", *light))
            continue
        who, who_es = both([c.name(by)])
        if what == "told":
            out.append(found(f"{who} may give {ampere(amps, True)} by each phase to {en}, which takes {of}{ampere(most, True)}{sure[0]}. Tell the driver to give less, in its firmware and here.",
                             f"{who_es} puede dar {ampere(amps, True)} por fase a {es}, que aguanta {of_es}{ampere(most, True)}{sure[1]}. Dile al driver que dé menos, en su firmware y aquí.", *light, ("component", by)))
        else:
            up, up_es = ("peaks of up to", "picos de hasta") if what == "brief" else ("up to", "hasta")
            out.append(found(f"{who} gives {up} {ampere(amps, True)} by each phase and {en} takes {of}{ampere(most, True)}{sure[0]}: tell the driver how much to give, in its firmware and here.",
                             f"{who_es} da {up_es} {ampere(amps, True)} por fase y {es} aguanta {of_es}{ampere(most, True)}{sure[1]}: dile al driver cuánto dar, en su firmware y aquí.",
                             *light, ("component", by), level="warning"))
    return out, carried


def _by_either(c: Circuit, look):
    """What this rule says; and, of what takes its supply by several ways and does not say by which one, what it would say if it all went by each of them: a doubt."""
    said, lit = [], set()
    for f in look(c):
        said.append(f)
        lit.update((a["kind"], a["id"]) for a in f["at"])
    yield from said
    if not c.doubtful:
        return
    ways = {x: [c.pin[p]["name"] for p in c.pin_of[x] if p in c.on and c.rail[p] in c.by_which(x)[1]] for x in c.doubtful}
    en, es = some([(f"{a} by {listed(dict.fromkeys(ways[x]), 'or')}", f"{b} por {listed(dict.fromkeys(ways[x]), 'o')}") for x in ways for a, b in [both([c.name(x)])]], 3)
    for f in look(Circuit(c.design, c.parts, whole=True, at=c.at)):
        new = [a for a in f["at"] if (a["kind"], a["id"]) not in lit]
        if new and f["level"] != "info":
            yield found(f"It is not known by which of its ways in the current goes: {en}. If it all went by one of them: {f['text']['en']} If it does not, say in its part what goes in by each pin.",
                        f"No se sabe por cuál de sus entradas va la corriente: {es}. Si fuera toda por una de ellas: {f['text']['es']} Si no es así, di en su pieza cuánta entra por cada patilla.",
                        *((a["kind"], a["id"]) for a in f["at"]), level="warning")


@rule("error")
def too_much_current(c: Circuit):
    yield from _by_either(c, _too_much_current)
    yield from _charges_too_fast(c)
    yield from _no_fuse(c)


def _under_the_ground(c: Circuit, battery: str) -> bool:
    """Whether the plus of this battery is the ground of the others, and what it gives is a voltage under it: the pole on which there has to be a fuse is its minus."""
    def grounds(pole: str) -> bool:
        return any(c.pin[q]["function"] == "ground" and c.kind(q) not in ("battery", *PASSES) for p in c.pin_of[battery] if p in c.on and c.pin[p]["function"] == pole for q in c.on_node(p))
    return grounds("power") and not grounds("ground")


def _before_a_fuse(c: Circuit, battery: str) -> dict:
    """The parts that the plus of a battery gets to without going through a fuse → the pin by which it does; or its minus, of one that is under the ground. A diode lets it go on as a wire does."""
    pole = "ground" if _under_the_ground(c, battery) else "power"
    left, who = [p for p in c.pin_of[battery] if c.pin[p]["function"] == pole and p in c.on], {}
    seen = set(left)
    for p in left:                                                  # it grows as it is gone through
        for q in (q for n in c.on.get(p, ()) for q in c.nets[n]["pins"]):
            if q in seen:
                continue
            fuse = c.kind(q) == "fuse"
            ahead = [r for rail in (c.rail[q], *c.leads.get(c.rail[q], ())) for r in c.with_rail[rail]] if q in c.goes_through and not fuse else ()
            left += [r for r in ahead if r not in seen and r != q] + [q] * (len(c.on[q]) > 1)     # a pin on two lines makes them one, also that of a fuse
            seen.update((q, *ahead))
            if not ahead and not fuse:
                who.setdefault(owner(q), q)
    return who


def _no_fuse(c: Circuit):
    """The batteries that feed something with no fuse on the way: nothing cuts a short circuit in their wires. Of some in series, once: one fuse is enough for them all."""
    cells = [x for x, part in c.part.items() if part["kind"] == "battery"]
    bare, plus, series, fused = {x: _before_a_fuse(c, x) for x in cells}, {}, Joined(), set()
    for x in cells:
        plus.update((c.node.of(p), x) for p in c.pin_of[x] if c.pin[p]["function"] == "power" and p in c.on)
    for x in cells:
        for p in c.pin_of[x]:
            if c.pin[p]["function"] == "ground" and p in c.on and (under := plus.get(c.node.of(p), x)) != x and not _under_the_ground(c, under):      # with the ground in the middle, each one has its own
                series.join((x, under))
                if x not in bare[under]:                            # there is one between the two
                    fused.update((x, under))
    strings = defaultdict(list)
    for x in cells:
        strings[series.of(x)].append(x)
    for whole in strings.values():
        who = {y: p for b in whole for y, p in bare[b].items() if c.part[y]["kind"] != "battery"}
        who = {y: p for y, p in who.items() if p not in c.supplies} or who      # it gets to another supply too, and does not feed it
        if not who or fused & set(whole) or all(c.part[b]["electrical"].get("cuts_itself") for b in whole):
            continue
        if any(what == "fuse" and plus.get(c.node.of(way[0][0])) in whole for _, what, way in _gone_round(c)):
            continue                                                # it has one, and `own_switch_in_parallel` says that something goes round it, and what is fed so
        most = [c.figure(b, "max_a") for b in whole]
        unknown = all(c.part[b]["electrical"].get("cuts_itself") is not False for b in whole)
        if unknown and None not in most and max(most) <= SMALL_A:
            c.lack("cuts", *whole)
            continue
        (en, es), (rest, rest_es) = both([c.name(b) for b in whole]), both([c.name(y) for y in who])
        one = len(whole) == 1
        why, why_es = ((f", and {'its part does not say whether it cuts' if one else 'their parts do not say whether they cut'} by {'itself' if one else 'themselves'} in a short circuit: if not, {'its' if one else 'their'} wires may burn",
                        f", y {'su pieza no dice si corta' if one else 'sus piezas no dicen si cortan'} por su cuenta en un cortocircuito: si no lo hace{'' if one else 'n'}, sus hilos pueden arder") if unknown else
                       (f": nothing cuts a short circuit in {'its' if one else 'their'} wires, and they may burn", ": nada corta un cortocircuito en sus hilos, y pueden arder"))
        where, where_es = ("its minus, for its plus is on the ground", "su negativo, porque su positivo está en la masa") if all(_under_the_ground(c, b) for b in whole) else ("the plus", "el positivo")
        yield found(f"{en} feed{'s' if one else ''} {rest} with no fuse on the way{why}. Put a fuse in {where}, beside the battery, of fewer amperes than what its wires take."
                    + (" If its sheet says that it cuts, say so in its part." if unknown else ""),
                    f"{es} alimenta{'' if one else 'n'} a {rest_es} sin ningún fusible en medio{why_es}. Pon un fusible en {where_es}, al lado de la batería, de menos amperios de los que aguantan sus hilos."
                    + (" Si su hoja dice que corta, dilo en su pieza." if unknown else ""),
                    *(("component", b) for b in whole), *(("pin", p) for p in who.values()), level="warning")


def _goes_back(c: Circuit) -> list:
    """[(amperes, the part, the wires of ground by which all of them go back)]: what a battery gives, by those of its minus, and what a part that feeds nobody takes, by those of its ground. How
    much goes by each one is only known if there is one. Of what has a pin there with no wire, or shares its line with another supply, nothing is said; nor of what has the ground of its plug loose: it is told to
    join that one, and not to make thicker the one by which it goes back now."""
    out, loose = [], {owner(p) for p in _free(c) if c.pin[p]["function"] == "ground"} | {x for x, *_ in _lone_grounds(c)}
    for x, part in c.part.items():
        minus = [p for p in c.pin_of[x] if c.pin[p]["function"] == "ground" and p in c.on]
        if part["kind"] in PASSES or not minus or {c.nets[n]["function"] for p in minus for n in c.on[p]} != {"ground"}:
            continue
        if part["kind"] == "battery":
            lines = list(c.given_by(x))
            amps = sum(c.asked(n) for n in lines) if all(set(map(owner, c.sources(n))) == {x} for n in lines) else 0
        else:
            ways = [n for n in dict.fromkeys(n for p in c.ways_in(x) for n in c.on[p]) if x in c.takers(n)]
            amps = sum(c.takes(x, n) for n in ways) if not any(c.given_by(x).values()) and all((v := c.volts_in(x, n)) and v[0] >= 0 for n in ways) else 0
        wires = {w["id"]: w for p in minus for w in c.wires_of(c.on[p]) if (w["from"] in minus) != (w["to"] in minus)}
        if amps and wires and not loose & {owner(q) for w in wires.values() for q in (w["from"], w["to"])} and all(any(p in (w["from"], w["to"]) for w in wires.values()) or c.rail[p] in {c.rail[q] for w in wires.values() for q in (w["from"], w["to"])} for p in minus):
            out.append((amps, x, list(wires.values())))
    return out


MOST_WAYS = 32                                                      # by which what a part takes may get to it: with more, it is not known, and it is said


def _goes_back_by(c: Circuit, joined: list) -> tuple[list, list]:
    """([(amperes, the wires of ground by which all of them go back, for there is no other way)], [(amperes, the two pins)] the same, of what is on the way of the ground and lets it through: a plug, a fuse, a diode, a sensor of current). Each part gives what it takes back to the minus of what feeds it, by whatever wires of ground there
    are, also those of a signal or of a USB. Of what goes by several ways, nobody knows how much goes by each one. `joined`: [(two pins)] that are looked at as if they were joined.

    It is the most that each wire may carry, and not what is left once all of it is added up: what goes one way and what goes the other are of two parts, and one of them may be off. Of a part that several supplies may feed, by diodes, it
    is that of the worst one. What a regulator takes because of a part goes with what that part takes: the one is never there without the other."""
    grounds = [n for n in c.whole.values() if n["function"] == "ground"]
    blank = {n["id"] for n, _ in _without_wires(c)} if c.design["wires"] else {n["id"] for n in grounds}
    beside = {frozenset((w["from"], w["to"])) for w in c.design["wires"]}
    through = [pins for x, part in c.part.items() if part["kind"] in IN_THE_WAY for r in dict.fromkeys(c.rail[p] for p in c.pin_of[x])
               if len(pins := [p for p in c.with_rail[r] if p in c.goes_through]) == 2 and all(any(c.nets[n]["function"] == "ground" for n in c.on.get(p, ())) for p in pins)
               and frozenset(pins) not in beside and not set(c.on[pins[0]]) & set(c.on[pins[1]])]
    diodes = {pair: [p for r in pair for p in c.with_rail[c.rail[r]] if p in c.on] for pair in c.back if c.part[owner(pair[0])]["kind"] in IN_THE_WAY}
    diodes = {pair: pins for pair, pins in diodes.items() if len(pins) == 2 and frozenset(pins) not in beside}      # one in the minus
    through += diodes.values()
    if not c.design["wires"] and not through:
        return [], []
    one, ends_of = Joined(), {p for pins in through for p in pins}  # what is one ground, with no wire in between, nor any of these

    def at(p: str) -> str:
        return p if p in ends_of else _inside(c, p)
    for pins in (*(n["pins"] for n in grounds if n["id"] in blank), *(pair for pair in c.back if pair not in diodes), *joined):
        one.join(map(at, pins))
    ids, between = {n["id"] for n in grounds}, defaultdict(list)
    for w in c.design["wires"]:
        if w["net"] in ids and w["from"] in c.pin and w["to"] in c.pin and (a := one.of(at(w["from"]))) != (b := one.of(at(w["to"]))):
            between[frozenset((a, b))].append(w)
    links = defaultdict(list)
    for a, b in through:
        if (one_end := one.of(a)) != (other := one.of(b)):
            links[frozenset((one_end, other))].append((a, b))
    for pair in links:
        between.setdefault(pair, [])
    rings, near, whole = in_rings([tuple(pair) for pair in between]), defaultdict(list), Joined()
    for pair in between:
        if pair in rings:
            whole.join(pair)
    for pair in between:
        if pair not in rings:
            a, b = map(whole.of, pair)
            near[a].append((b, pair))
            near[b].append((a, pair))
    back, tree, deep = {}, {}, {}
    for start in near:
        if start not in tree:
            tree[start], deep[start], left = start, 0, [start]
            for here in left:                                       # it grows as it is gone through
                for there, pair in near[here]:
                    if there not in tree:
                        tree[there], deep[there], back[there] = start, deep[here] + 1, (here, pair)
                        left.append(there)

    def way(a: str, b: str) -> dict | None:
        """pair → 1 if from `a` to `b` it is gone through away from the root, and -1 if towards it. None if there is no way by the wires."""
        if a == b:
            return {}
        if tree.get(a, a) != tree.get(b, b):
            return None
        out = {}
        while a != b:
            if deep[a] >= deep[b]:
                a, pair = back[a]
                out[pair] = -1
            else:
                b, pair = back[b]
                out[pair] = 1
        return out

    def ends(q: str, start: str) -> list:
        """The rails at which what this pin gives comes back to it, or to the lowest one of those it stands on, from a part with its ground at `start`. [] if it is not known."""
        here = c.node.of(start)
        if c.node.of(q) == here:                                    # its plus is on the ground: it feeds by its minus
            return [q]
        its = c.minus_of(q)
        beside = [r for r in c.grounds.get(owner(q), ()) if its and c.node.of(r) == here and c.one_ground(r) == c.one_ground(its)]     # of a part with several that says nothing of them, any one is as good
        left, out = beside[:1] or [m for m in [its] if m], []
        for m in left:                                              # it grows as it is gone through
            if c.node.of(m) == here:
                out.append(m)
            else:
                left += [k for p in c.under.get(m, ()) if (k := c.minus_of(p)) and k not in left]
        return out
    asks = {x: {m: amps for m, pins in c.given_by(x).items() if any(not c.passes(p) for p in pins) and (amps := c.asked(m))} for x, part in c.part.items() if part["kind"] not in ("battery", *PASSES)}

    def because(x: str, m: str, n: str) -> float:
        """Amperes that a part that feeds others takes from the line `n` for each one that it gives by the line `m`."""
        gives, gets = (max(map(abs, v)) if (v := c.volts(k)) else None for k in (m, n))
        of_all = sum(amps * (max(map(abs, v)) if (v := c.volts(k)) else 1) for k, amps in asks[x].items())
        if c.part[x]["kind"] == "regulator":
            return c.takes(x, n) * (gives or 1) / of_all if of_all else 0.0
        each = gives / gets if gives and gets else 1.0
        total = sum(asks[x].values()) * each
        return each * min(1.0, c.takes(x, n) / total) if total else 0.0
    known, doing = {}, set()

    def ways(x: str, n: str) -> list | None:
        """Each of the ways there are for 1 A that this part takes from the line `n` to come back, with what the regulators before it take because of it: [{pair: amperes, over 0 away from the root}]. None if it is not known."""
        if (x, n) in known:
            return known[x, n]
        starts = list({whole.of(one.of(at(r))): r for p in c.pins_in(x, n) if (r := c.minus_of(p))}.values())
        out = None if len(starts) != 1 else []
        sources = {q: {whole.of(one.of(at(e))) for e in ends(q, starts[0])} for q in c.sources(n)} if out is not None else {}
        if len(sources) >= MOST_NAMED or any(c.node.of(q) == c.node.of(r) and there != sources[r] for q, there in sources.items() for r in sources):
            out = None                                              # two on one line give at once, and nobody knows how much each one: `supplies_in_parallel` says it
        for q in c.sources(n) if out is not None else ():
            y, found_ = owner(q), ends(q, starts[0])
            under = found_ == [q]                                   # what is fed by a voltage under its ground gives by its ground, and does not take
            if (volts := c.volts(n)) and volts[1] < 0:
                under = True
            before = [[]] if not asks.get(y) else None
            if before is None and (y, n) not in doing:
                doing.add((y, n))
                before = [[]]
                for m in [m for m in c.nets if y in c.takers(m)]:
                    more, share = ways(y, m), because(y, n, m)     # also of a line that it feeds through another part
                    if share and more is None:
                        before = None
                        break
                    if share:
                        before = [[*lot, (share, each)] for lot in before for each in more][:MOST_WAYS + 1]
                doing.discard((y, n))
            elif before is None:
                before = [[]]                                       # it feeds itself
            each = [w for e in found_ if (w := way(whole.of(one.of(at(starts[0]))), whole.of(one.of(at(e))))) is not None]
            if not each or before is None:
                out = None
                break
            for w in each:
                for lot in before:
                    adds = defaultdict(float, {pair: -d if under else d for pair, d in w.items()})
                    for share, more in lot:
                        for pair, amps in more.items():
                            adds[pair] += share * amps
                    if adds not in out:
                        out.append(adds)
        if out is not None and len(out) > MOST_WAYS:
            out = None
        known[x, n] = out
        return out
    most = defaultdict(lambda: [0.0, 0.0])                          # pair → the most there may be one way, and the other way
    for n in c.nets:
        for x in c.takers(n) if c.nets[n]["function"] == "power" else ():
            if c.part[x]["kind"] in ("battery", *PASSES):
                continue
            amps = c.takes(x, n) - (sum(a * because(x, m, n) for m, a in asks[x].items()) if asks.get(x) else 0.0)
            if amps < 1e-6:                                         # all of it is of what it feeds, and it is counted there
                continue
            there = ways(x, n)
            if there is None:
                if c.sources(n) and any(whole.of(one.of(at(r))) in tree for p in c.pins_in(x, n) if (r := c.minus_of(p))):
                    c.lack("back", x)
                continue
            for pair in {pair for each in there for pair in each}:
                goes = [each.get(pair, 0.0) * amps for each in there]
                most[pair][0] += max(0.0, *goes)
                most[pair][1] += max(0.0, *(-a for a in goes))
    alone = [(max(two), pair) for pair, two in most.items() if max(two) > 1e-6]
    return [(amps, between[pair]) for amps, pair in alone if pair not in links], [(amps, links[pair][0]) for amps, pair in alone if pair in links and not between[pair] and len(links[pair]) == 1]


def _minus_by_others(c: Circuit) -> tuple[list, list, list]:
    """([(part, the pin of its plus, that of its ground, amperes, the wires)] of what takes its plus as it should, and has the ground that goes with it joined to nothing: what it takes goes back by other parts
    and by thin wires, that are not made for it; and what goes by each wire of ground once those, and the ones of `_lone_grounds`, are joined where they are told to), as `_goes_back_by` gives it."""
    if c.returns is None:
        def thin(ways: list) -> dict:
            """Those that take less than what goes by them, by the cautious table, or in the open if they are too thin to be in it: their names → (amperes, the wires)."""
            return {tuple(w["id"] for w in wires): (amps, wires) for amps, wires in ways
                    if any((most := takes(CAUTIOUS, w["awg"]) or takes(AMPACITY, w["awg"])) and over(amps, most[0] * len(wires)) for w in wires)}

        def minus(p: str) -> list:
            return [m for n in c.on[p] for q in c.sources(n) if (m := c.minus_of(q))]
        wired, joined = {p for w in c.design["wires"] for p in (w["from"], w["to"])}, [(its[0], *minus(p)) for _, p, its in _lone_grounds(c)]
        (now, through), said = _goes_back_by(c, joined), []
        for x in c.part if (left := thin(now)) else ():
            for p in c.ways_in(x) if c.part[x]["kind"] not in HANDS_ON else ():
                plug, g = p.rpartition(".")[0], c.minus_of(p)
                free = [q for q in c.with_rail[g] if q in c.outer and c.pin[q]["function"] == "ground" and q not in wired and (q.rpartition(".")[0] == plug or c.pin[q]["needed"])] if g and c.type[p] == "power_in" and p in wired else []
                if not free or not minus(p):
                    continue
                pin = min(free, key=lambda q: (not c.pin[q]["needed"], q.rpartition(".")[0] != plug))
                ways, by = _goes_back_by(c, [*joined, (pin, *minus(p))])
                if gone := left.keys() - thin(ways).keys():
                    amps, wires = max((left[k] for k in sorted(gone)), key=lambda a: max(-1 if w["awg"] is None else w["awg"] for w in a[1]))
                    said.append((x, p, pin, amps, wires))
                    joined, left, now, through = [*joined, (pin, *minus(p))], thin(ways), ways, by
        c.returns = said, now, through
    return c.returns


def _by_the_ground(c: Circuit, said: set):
    """What is on the way of the ground, such as a plug, a fuse, a diode or a sensor of current, against what comes back by it. Of a contact, `breaks_too_much` says it; and of what is already over by its plus, it is said there."""
    for amps, pins in _minus_by_others(c)[2]:
        x, known = owner(pins[0]), [(c.pin[p]["max_a"], doubt_pin(c, p, "max_a")) for p in pins if c.pin[p]["max_a"] is not None]
        if (whole := c.figure(x, "max_a")) is not None:
            known.append((whole, doubt_of(c, x, "max_a")))
        if not known:
            c.lack("gives", x)
            continue
        most, sure = min(known, key=lambda a: a[0])
        c.holds("amps", x, amps, most)
        if x in said or not over(amps, most):
            continue
        (en, es), blows = both([c.name(x)]), c.part[x]["kind"] == "fuse"
        yield found(f"By {en}, which is on the way of the ground, may come back {ampere(amps)}, and it takes {ampere(most, True)}{sure[0]}: {'it blows' if blows else 'it may burn'}. Use one that takes that, or take some of what comes back by there to another way.",
                    f"Por {es}, que está en el camino de la masa, pueden volver {ampere(amps)}, y aguanta {ampere(most, True)}{sure[1]}: {'salta' if blows else 'puede quemarse'}. Pon uno que los aguante, o lleva por otro camino parte de lo que vuelve por ahí.",
                    ("component", x), *(("pin", p) for p in pins))


def _too_much_current(c: Circuit):
    of = set()
    yield from _gives_too_much(c, of)
    yield from _takes_too_much(c, of)
    yield from _when_hot(c, of)
    yield from _by_the_ground(c, of)
    said, phases = _phases(c)
    yield from said
    live, place = Counter(), {w["id"]: i for i, w in enumerate(c.design["wires"])}
    for w in c.design["wires"]:                                     # how many wires of each cable carry the current of a supply or of a motor
        if w["cable"] is not None and c.whole[w["net"]]["function"] in ("power", "ground", "phase"):
            live[w["cable"]] += 1
    lots, back, told = {"over": [], "peak": [], "warm": []}, {}, set()
    for amps, x, wires in _goes_back(c):
        most = [takes(AMPACITY, w["awg"]) for w in wires]
        if len(wires) == 1:
            back[wires[0]["id"]] = max(amps, back.get(wires[0]["id"], (0,))[0]), wires[0]
        elif None not in most and over(amps, whole := sum(a for a, _ in most)) and (ids := tuple(sorted(w["id"] for w in wires))) not in told:
            told.add(ids)                                           # those of a battery and those of the only thing it feeds are the same
            (en, es), (names, names_es) = both([c.name(x)]), (listed(ids, "and"), listed(ids, "y"))
            yield found(f"The {ampere(amps)} of {en} go back by {len(wires)} wires, {names}, that take {ampere(whole, True)} between them all in the open (PowerStream, assumed): one of them, at least, carries more than what it takes. Use thicker ones.",
                        f"Los {ampere(amps)} de {es} vuelven por {len(wires)} hilos, {names_es}, que entre todos aguantan {ampere(whole, True)} al aire (PowerStream, supuesto): por alguno pasa más de lo que aguanta. Ponlos más gruesos.",
                        ("component", x), *(("wire", w) for w in ids))
    for amps, wires in (*_minus_by_others(c)[1], *_charged_by(c)):
        most = [takes(AMPACITY, w["awg"]) for w in wires]
        if len(wires) == 1:
            back[wires[0]["id"]] = max(amps, back.get(wires[0]["id"], (0,))[0]), wires[0]
        elif None not in most and over(amps, whole := sum(a for a, _ in most)) and (ids := tuple(sorted(w["id"] for w in wires))) not in told:
            told.add(ids)
            names, names_es = listed(ids, "and"), listed(ids, "y")
            yield found(f"By the wires {names}, side by side, may come back {ampere(amps)}, and in the open they take {ampere(whole, True)} between them all (PowerStream, assumed): one of them, at least, carries more than what it takes. Use thicker ones.",
                        f"Por los hilos {names_es}, uno al lado del otro, pueden volver {ampere(amps)}, y al aire aguantan {ampere(whole, True)} entre todos (PowerStream, supuesto): por alguno pasa más de lo que aguanta. Ponlos más gruesos.",
                        *(("wire", w) for w in ids))
    for amps, w in back.values():
        most, careful = takes(AMPACITY, w["awg"]), takes(BUNDLED if live[w["cable"]] > 1 else CAUTIOUS, w["awg"])
        if most and over(amps, most[0]):
            lots["over"].append((amps / most[0], w, amps, *most, False))
        elif careful and over(amps, careful[0]):
            lots["warm"].append((amps / careful[0], w, amps, *careful, True))
    for n in c.nets.values():
        amps, sure = phases.get(n["id"], (0, True))
        carried = c.carried(n["id"]) if n["function"] == "power" else dict.fromkeys((w["id"] for w in c.wires_of([n["id"]])), amps) if amps else {}
        for w in c.wires_of([n["id"]]) if carried else ():
            amps, most, beside = carried.get(w["id"], 0), takes(AMPACITY, w["awg"]), live[w["cable"]] > 1
            careful = takes(BUNDLED if beside else CAUTIOUS, w["awg"])
            c.holds("amps", w["id"], amps, most and most[0])
            if most and over(amps, most[0]):
                lots["over" if sure else "peak"].append((amps / most[0], w, amps, *most, False))
            elif careful and over(amps, careful[0]):
                lots["warm" if sure else "peak"].append((amps / careful[0], w, amps, *careful, True))
    for lot, level, (en, es), (do, do_es) in (
            ("over", None, ("may carry more than what they take in the open", "pueden llevar más de lo que aguantan al aire"), ("Use a thicker one.", "Pon uno más grueso.")),
            ("peak", "warning", ("of a motor are thin for the most that its driver gives", "de motor son finos para lo máximo que da su driver"),
             ("Use a thicker one, or tell the driver how much to give, in its firmware and here.", "Pon uno más grueso, o dile al driver cuánto dar, en su firmware y aquí.")),
            ("warm", "warning", ("may get hot: they may carry more than what a cautious table gives", "pueden calentarse: pueden llevar más de lo que da una tabla prudente"),
             (f"Use a thicker one, or measure how hot it gets. {OF_THE_TABLE[0]}", f"Pon uno más grueso, o mide cuánto se calienta. {OF_THE_TABLE[1]}"))):
        wires = sorted(lots[lot], key=lambda a: (-round(a[0], 6), place[a[1]["id"]]))
        lines = []
        for (amps, awg, used, most, nasa, beside), same in _alike(wires, lambda a: (f"{a[2]:.1f}", a[1]["awg"], a[4], a[3], a[5], live[a[1]["cable"]] > 1)).items():
            w, more = same[0][1]["id"], len(same) - 1
            table = (f"a cautious table, that of NASA, gives {'them' if more else 'it'} {ampere(most, True)}{' in a cable with others' if beside else ''}",
                     f"una tabla prudente, la de la NASA, {'les' if more else 'le'} da {ampere(most, True)}{' en un cable con otros' if beside else ''}") if nasa else \
                (f"{'they are' if more else 'it is'} taken to stand {ampere(most, True)} in the open (PowerStream, assumed)", f"al aire se {'les' if more else 'le'} suponen {ampere(most, True)} (PowerStream, supuesto)")
            lines.append((f"«{w}»{f' and {more} more' if more else ''} may carry {amps} A{' each' if more else ''} and, with {gauge_en(awg, used)}, {table[0]}",
                          f"«{w}»{f' y {more} más' if more else ''} {'pueden' if more else 'puede'} llevar {amps} A{' cada uno' if more else ''} y, con {gauge_es(awg, used)}, {table[1]}"))
        if len(wires) == 1:
            yield found(f"The wire {lines[0][0]}. {do}", f"El hilo {lines[0][1]}. {do_es}", ("wire", wires[0][1]["id"]), level=level)
        elif wires:
            some_en, some_es = some(lines)
            yield found(f"{len(wires)} wires {en}. The worst first: {some_en}. {do}", f"{len(wires)} hilos {es}. El peor, primero: {some_es}. {do_es}",
                        *(("wire", w["id"]) for _, w, *_ in wires), level=level)
    yield from _fuse_too_big(c, {w["id"] for _, w, *_ in lots["over"]})


def _fuse_too_big(c: Circuit, told: set):
    """What the fuses let through to a wire, against what it stands: what goes by there in a short circuit, or in a part that breaks, may burn the wire before anything cuts. `told`:
    the wires that already carry too much as they are."""
    lots, place = defaultdict(list), {w["id"]: i for i, w in enumerate(c.design["wires"])}
    for wires, amps, who, unknown, before in _let_through(c):
        known = [takes(AMPACITY, w["awg"]) for w in wires]
        if None in known or told & {w["id"] for w in wires}:
            continue
        most, (thin, (_, used)) = sum(a for a, _ in known), max(zip(wires, known), key=lambda a: a[0]["awg"])
        named = any(x != OTHER for x in who)                        # what a regulator gives alone, nobody says that it burns
        if named and over(amps, SLACK * most):
            lots[tuple(who)].append((before, most, place[thin["id"]], thin, used, amps, wires))
        elif unknown:
            c.lack("lets", *unknown)
        elif named and over(amps, most):
            c.lack("fuse", *(x for x in who if x != OTHER))
    for who, there in lots.items():
        there.sort(key=lambda a: a[:3])                             # one of those after it is said, if there is any: the same fuse puts right the wire up to it
        before, most, _, w, used, amps, beside = there[0]
        behind, up_to = (sum(len(a[-1]) for a in there[1:] if a[0] == where) for where in (False, True))
        fuses = [x for x in who if x != OTHER]
        (en, es), one = both([c.name(x) for x in fuses]), len(who) == 1
        if OTHER in who:
            en, es = f"{en} and the other supply of that line", f"{es} y la otra alimentación de esa línea"
        lets, lets_es = ("lets", "deja") if one else ("let", "dejan")
        it, it_es, its_es = ("it", "él", "tiene") if one else ("them", "ellos", "tienen")
        sure = doubt_of(c, who[0], "max_a") if one else (" between them", " entre todos")
        side, side_es = ("", "") if len(beside) == 1 else (f" and with the {'one' if len(beside) == 2 else len(beside) - 1} beside it,", f" y con {'el que va' if len(beside) == 2 else f'los {len(beside) - 1} que van'} a su lado,")
        where, where_es = ("before", "delante") if before else ("after", "detrás")
        more = [(f"{n} more wire{'s' if n > 1 else ''} {en_} {it}", f"{n} hilo{'s' if n > 1 else ''} más {es_} de {it_es}") for n, en_, es_ in ((behind, "after", "detrás"), (up_to, "before", "delante")) if n]
        rest, rest_es = (f" So it is with {' and '.join(a for a, _ in more)}.", f" Lo mismo con {' y '.join(b for _, b in more)}.") if more else ("", "")
        there_, there_es = ("in a short circuit after it", "en un cortocircuito detrás de él") if before else ("in a short circuit there", "en un cortocircuito ahí")
        cuts, cuts_es = ("the fuse blows", "salte el fusible") if one else ("anything cuts", "corte nada")
        put, put_es = (f"Put one of {ampere(most, True)} or less, or use a wire that takes {ampere(amps, True)}.", f"Pon uno de {ampere(most, True)} o menos, o usa un hilo que aguante {ampere(amps, True)}.") if before else \
            (f"Put one of {ampere(most, True)} or less where that wire begins, or use a wire that takes {ampere(amps, True)}.",
             f"Pon uno de {ampere(most, True)} o menos donde empieza ese hilo, o usa un hilo que aguante {ampere(amps, True)}.")
        yield found(f"{en} {lets} {ampere(amps, True)} through{sure[0]}, and the wire «{w['id']}» {where} {it}, with {gauge_en(w['awg'], used)},{side} is taken to stand {ampere(most, True)} in the open (PowerStream, assumed): {there_}, or if what it feeds breaks, the wire may burn before "
                    f"{cuts}.{rest} {put}",
                    f"{es} {lets_es} pasar {ampere(amps, True)}{sure[1]}, y al hilo «{w['id']}» que {its_es} {where_es}, con {gauge_es(w['awg'], used)},{side_es} se le suponen {ampere(most, True)} al aire (PowerStream, supuesto): {there_es}, o si se rompe lo que alimenta, el hilo puede arder antes "
                    f"de que {cuts_es}.{rest_es} {put_es}",
                    *(("component", x) for x in fuses), *(("wire", v["id"]) for lot in there for v in lot[-1]), level="warning")


OTHER = "the other supply"                                          # in the place of the name of a fuse, what a regulator gives
NOT_SAID = 1e9                                                      # amperes: what a fuse that does not say it lets through, to know where it is the one that would cut


def _let_through(c: Circuit) -> list:
    """[(the wires of a supply that go side by side, the most amperes that may go by them all in a short circuit before anything cuts, who limits them, who does not say how much it lets through, whether they are before the fuse and not
    after it)]. What gets to a place by several fuses is what they let through between them all, and by one after another, what the smallest does; by a diode, only one way. A battery lets it all through: `_no_fuse` says it. Up to a fuse,
    a wire carries what that one lets through. What a regulator gives has no name here: it is the regulator that gives it. Of wires that close a ring nobody knows how much goes by each one."""
    lines = {n["id"]: n for n in c.whole.values() if n["function"] == "power"}
    on = {p for n in lines.values() for p in n["pins"]}
    wires = [w for w in c.design["wires"] if w["net"] in lines and w["from"] in on and w["to"] in on]
    if not wires or not any(part["kind"] == "fuse" for part in c.part.values()):
        return []

    def at(p: str) -> str:
        return p if c.kind(p) == "fuse" else c.rail[p]
    between, together, one = defaultdict(list), Joined(), Joined()  # wires side by side; what is joined by something; and what closes a ring of wires, that is one place
    for w in wires:
        if (a := at(w["from"])) != (b := at(w["to"])):
            between[frozenset((a, b))].append(w)
            together.join((a, b))
    for pair in in_rings([tuple(sorted(pair)) for pair in between]):
        one.join(pair)
    fuses, diodes, ways, gives, regulated = [], [], [], [], []
    for x, part in c.part.items():
        its = [p for p in c.pin_of[x] if p in on]
        for k in part["links"] if part["kind"] == "fuse" else ():
            ends = [p for q in k["pins"] if (p := f"{x}:{q}") in on]
            rated = min((a for a in (c.figure(x, "max_a"), *(c.pin[p]["max_a"] for p in ends)) if a is not None), default=None)
            fuses += [(a, b, rated, x) for i, a in enumerate(ends) for b in ends[i + 1:]]
        for p in its if part["kind"] == "battery" else ():
            under = _under_the_ground(c, x)
            if c.pin[p]["function"] == ("ground" if under else "power"):
                minus = None if under else next((q for q in its if c.pin[q]["function"] == "ground"), None)
                if minus:                                           # it is on top of another one
                    diodes.append((minus, p))
                else:
                    gives.append((p, math.inf, []))
    for a, ahead in c.leads.items():
        diodes += [(p, q) for p in c.with_rail[a] if p in on for b in ahead for q in c.with_rail[b] if q in on][:1]
    regulated = [(p, c.figure(owner(p), "max_a") or 0.0, [OTHER]) for p in c.supplies if p in on and c.kind(p) != "battery"]
    for a, b, *_ in (*fuses, *diodes):
        together.join((at(a), at(b)))
    for n in lines.values():                                        # what has no wire yet is as if it had it: `net_not_wired` says it
        apart = list({together.of(at(p)): p for p in n["pins"]}.values())
        ways += [(a, b, math.inf, []) for pair in zip(apart, apart[1:]) for a, b in (pair, pair[::-1])]
        together.join([at(p) for p in n["pins"]])
    ways += [(a, b, math.inf, []) for pair in between for a, b in (tuple(pair), tuple(pair)[::-1])]
    ways += [(a, b, math.inf, []) for a, b in diodes]

    def place(x: str) -> str:
        return one.of(at(x) if x in c.pin else x)

    def flow(unknown: bool, limited: bool) -> Flow:
        """`unknown`: with the fuses that do not say it letting through more than any other thing; `limited`: with what each regulator says that it gives."""
        let = [(a, b, NOT_SAID if rated is None else rated, [x]) for a, b, rated, x in fuses if rated is not None or unknown]
        return Flow([(place(a), place(b), most, who) for a, b, most, who in (*ways, *let, *((b, a, most, who) for a, b, most, who in let))],
                    [(place(p), most if limited else math.inf, who) for p, most, who in (*gives, *regulated)])
    not_said = {x for _, _, rated, x in fuses if rated is None}
    free, given, all_ = flow(False, False), flow(False, True), flow(True, True) if not_said else None
    eats = {place(p) for p in on if p not in c.goes_through and c.kind(p) != "battery" and p not in c.supplies}
    onward, after, out = defaultdict(list), defaultdict(list), []
    for a, b, most, _ in ways:
        onward[place(a)].append(place(b))
    for a, b, rated, x in fuses:
        after[place(a)].append((rated, x))
        after[place(b)].append((rated, x))

    def there(x: str, but: str) -> tuple[bool, list]:
        """(whether what comes to this place from the other one feeds somebody without going through another fuse, the fuses it gets to)."""
        left, seen = [x], {x, but}
        for y in left:                                              # it grows as it is gone through
            if y in eats:
                return True, []
            left += (ahead := [z for z in dict.fromkeys(onward[y]) if z not in seen])
            seen.update(ahead)
        return False, [one for y in left for one in after[y]]
    for pair, side in between.items():
        a, b = map(place, sorted(pair))
        said = []
        for x, y in ((a, b), (b, a)) if a != b else ():             # what gets to the first end goes by the wire to the other one
            amps, who = free.into(x, y)
            if amps == math.inf:                                    # a supply with no fuse: what it is said to give, with what the others let through
                amps, who = given.into(x, y)
            unknown = [z for z in all_.into(x, y)[1] if z in not_said] if all_ and amps < math.inf else []
            feeds, ahead = there(y, x)
            most = max((rated or 0.0 for rated, _ in ahead), default=0.0)
            if not feeds and amps > most:                           # there is a fuse at its other end, and it is the one that says how much goes by
                said.append((most, [z for z in dict.fromkeys(z for _, z in ahead) if most and (most, z) in ahead], [z for rated, z in ahead if rated is None], True))
            elif amps < math.inf:
                said.append((amps, who, unknown, False))
        if said and any((worst := max(said, key=lambda one: (one[0], len(one[2]))))[1:3]):
            out.append((side, *worst))
    return out


def _back_through(c: Circuit, rail: str) -> tuple[float, list] | None:
    """(amperes that come back to the supplies through this contact, the lines of ground it opens), or None if it opens none."""
    nets = [n for p in c.with_rail[rail] for n in c.on.get(p, ()) if c.nets[n]["function"] == "ground"]
    if not nets:
        return None
    side = Joined()
    for n in c.nets.values():
        if n["function"] == "ground":
            side.join([n["id"], *(g for p in n["pins"] if c.rail[p] != rail and (c.pin[p]["function"] == "ground" or c.kind(p) in HANDS_ON) and (g := _ground(c, p)))])
    sides = {side.of(n) for n in nets}
    if len(sides) < 2:                                              # it goes round it, or only one of its ends is joined
        return None
    on = {x: side.of(_ground(c, rails[0])) for x, rails in c.grounds.items()}
    most = 0.0
    for here in sides:                                              # what the parts of this side take from supplies of the other one
        amps = 0.0
        for n, x in c.nets.items():
            if x["function"] == "power" and any(on.get(owner(p)) != here for p in c.given(n)[1]):
                amps += sum(c.takes(z, n) for z in c.takers(n) if on.get(z) == here)
        most = max(most, amps)
    return most, list(dict.fromkeys(nets))


@rule("error")
def breaks_too_much(c: Circuit):
    yield from _by_either(c, _breaks_too_much)


def _breaks_too_much(c: Circuit):
    for x, part in c.part.items():
        if part["kind"] not in CONTACTS or not any(f"{x}:{p['id']}" in c.on for p in part["pins"]):
            continue
        most, sure = c.figure(x, "max_a"), doubt_of(c, x, "max_a")
        c.seen("gives", x)
        if most is None:
            c.lack("breaks", x)
            continue
        cuts = [(c.asks(x, n), [n]) for n in sorted({n for p in part["pins"] if c.type[f"{x}:{p['id']}"] == "power_in" for n in c.on.get(f"{x}:{p['id']}", ())})]
        cuts += [back for r in dict.fromkeys(c.rail[f"{x}:{p['id']}"] for p in part["pins"]) if (back := _back_through(c, r))]
        for amps, nets in cuts:
            if over(amps, most):
                en, es = both([c.name(x)])
                yield found(f"{en} opens a line that may carry {ampere(amps)}, and its contact breaks up to {ampere(most, True)}{sure[0]} of direct current: it may weld and not cut. "
                            "Make it open the coil of a contactor, or the input that turns the power board off.",
                            f"{es} abre una línea que puede llevar {ampere(amps)}, y su contacto corta hasta {ampere(most, True)}{sure[1]} en continua: se puede soldar y no cortar. "
                            "Haz que abra la bobina de un contactor, o la entrada que apaga la placa de potencia.", ("component", x), *(("net", n) for n in nets))


def _around(c: Circuit, apart: tuple = CONTACTS) -> tuple[dict, dict, Joined]:
    """(pin → those it is joined to by a wire, or by its line if nobody has drawn its wires, with the line; pin → those it is joined to by its part, but for a contact; what is one
    with every contact open). The grounds of a part are one, unless it says otherwise. `apart`: the parts of which what goes through them is left out, that are the contacts or others;
    and then a contact is closed, but for one that chooses, which is never closed to both sides."""
    lines, parts, one = defaultdict(list), defaultdict(list), Joined()
    for n in c.nets.values():
        wires = [(w["from"], w["to"]) for w in c.wires.get(n["id"], ()) if w["from"] in c.pin and w["to"] in c.pin]
        for a, b in wires or [(n["pins"][0], p) for p in n["pins"][1:]]:
            lines[a].append((b, n))
            lines[b].append((a, n))
            one.join((a, b))
    within, throws = defaultdict(list), Counter(c.rail[pins[0]] for _, pins in _throws(c)) if apart != CONTACTS else {}
    for p in c.on:
        if (c.kind(p) not in apart or p not in c.goes_through) and throws.get(c.rail[p], 0) < 2:
            within[c.one_ground(p) if c.pin[p]["function"] == "ground" and c.kind(p) not in PASSES else c.rail[p]].append(p)
    for pins in within.values():
        for a, b in zip(pins, pins[1:]):
            parts[a].append(b)
            parts[b].append(a)
        one.join(pins)
    return lines, parts, one


def _path(a: str, b: str, ahead) -> list:
    """The shortest way from a pin to another one: [(pin, the line by which it is got to, or None if it is through a part)]. `ahead`: pin → [(one beside it, that line)]."""
    back, left = {a: None}, [a]
    for p in left:                                                  # it grows as it is gone through
        if p == b:
            out = [p]
            while back[out[-1]]:
                out.append(back[out[-1]][0])
            return [(q, back[q] and back[q][1]) for q in reversed(out)]
        for q, n in ahead(p):
            if q not in back:
                back[q] = (p, n)
                left.append(q)
    return []


IN_THE_WAY = ("fuse", "connector", "distribution")                  # what is put on the way of a supply and never opens of itself


def _gone_round(c: Circuit) -> list:
    """[(part, what it is, the way there is between its two ends without it)] of each fuse, each diode and each other thing with two ends on the way of a supply, such as a sensor of
    current, that something goes round: a wire, a plug, a board, a contact that is closed; and a fuse, also a diode that takes on what gets to it when it blows. Another fuse does not: each one cuts its own.
    What is on one line with no wires is not known."""
    if c.gone_round is not None:
        return c.gone_round
    ones, c.gone_round = {}, []
    for x, part in c.part.items():
        for k in part["links"] if part["kind"] in IN_THE_WAY else ():
            pins, what = [p for q in k["pins"] if (p := f"{x}:{q}") in c.on], "diode" if k.get("one_way") else "fuse" if part["kind"] == "fuse" else "other"
            if len(k["pins"]) == len(pins) == 2 and (what != "other" or len(c.with_rail[c.rail[pins[0]]]) == 2) and {c.nets[n]["function"] for p in pins for n in c.on[p]} <= {"power", *(["ground"] if what != "other" else [])}:
                n = next((n for n in c.on[pins[0]] if n in c.on[pins[1]]), None)
                if n is None or c.wires.get(n):
                    ones[(x, what, *pins)] = None                     # once, though its part says the same link twice
    if not ones:
        return c.gone_round
    lines, parts, one = _around(c, IN_THE_WAY)
    without, others = {what: Joined() for what in ("fuse", "diode", "other")}, {c.rail[a] for _, what, a, _ in ones if what == "other"}     # what is one without any of these
    for out in without.values():
        out.up = dict(one.up)
    for r, pins in c.with_rail.items():
        if c.kind(r) in IN_THE_WAY and len(there := [p for p in pins if p in c.on and p in c.goes_through]) > 1:
            for what, leaves in (("fuse", c.kind(r) == "fuse"), ("diode", False), ("other", r in others)):      # a diode joins none of its pins in one line
                if not leaves:
                    without[what].join(there)
    pairs = Counter(frozenset(map(without["other"].of, (a, b))) for _, what, a, b in ones if what == "other")
    closed = in_rings([tuple(pair) for pair in pairs if len(pair) == 2])

    def beside(x: str, what: str):
        def ahead(p: str) -> list:
            through = [q for q in c.with_rail[c.rail[p]] if q in c.on] if (owner(p) != x or what == "diode") and c.kind(p) in IN_THE_WAY and p in c.goes_through and (what != "fuse" or c.kind(p) != "fuse") else ()
            onward = [q for s in c.leads.get(c.rail[p], ()) for q in c.with_rail[s] if q in c.on] if what == "fuse" else ()
            return [*lines.get(p, ()), *((q, None) for q in (*parts.get(p, ()), *through, *onward))]
        return ahead
    after, one, fed = defaultdict(set), without["fuse"], {without["fuse"].of(p) for p in c.supplies}        # what is one without the fuses → where a diode takes it
    for r, there in c.leads.items():
        after[one.of(r)].update(map(one.of, there))

    def gets(start, end) -> bool:
        left = [start]
        for at in left:                                             # it grows as it is gone through
            left += [y for y in sorted(after.get(at, ())) if y not in left]
        return end in left
    for x, what, a, b in ones:
        pair = frozenset(map(without[what].of, (a, b)))
        if len(pair) == 1 or what == "other" and (pair in closed or pairs[pair] > 1):
            c.gone_round.append((x, what, _path(a, b, beside(x, what))))
        elif what == "fuse" and (way := next((way for p, q in ((a, b), (b, a)) if (c.type[p] == "power_in" or one.of(p) in fed) and gets(one.of(p), one.of(q)) and (way := _path(p, q, beside(x, what)))), None)):
            c.gone_round.append((x, what, way))
    return c.gone_round


def _still_joined(c: Circuit):
    """(contact, its two ends, the way there is between them with it open: [(pin, the line by which it is got to, or None)]) of each one that something goes round."""
    lines, parts, one = _around(c)
    between, of = defaultdict(set), defaultdict(list)               # the two sides of a contact → the parts that join them; and of each part, its ends
    for x, pins in _throws(c):
        for a, b in zip(pins, pins[1:]):
            between[frozenset((one.of(a), one.of(b)))].add(x)
            of[x].append((a, b))
    closed = in_rings([tuple(pair) for pair in between if len(pair) == 2])
    ahead = defaultdict(list)                                       # through a diode, one way alone
    for r, after in c.leads.items():
        for p in c.with_rail[r]:
            ahead[p] += [q for s in after for q in c.with_rail[s] if q in c.on]

    def way(x: str, a: str, b: str, diodes: bool) -> list:
        def beside(p: str) -> list:
            throws = [q for q in c.beside.get(p, ()) if q in c.on] if owner(p) != x else []
            return [*lines.get(p, ()), *((q, None) for q in (*parts.get(p, ()), *throws, *(ahead.get(p, ()) if diodes else ())))]
        return _path(a, b, beside)
    held = {one.of(p) for p in c.supplies}
    for x, ends in of.items():
        found_ = []
        for a, b in ends:
            pair = frozenset((one.of(a), one.of(b)))
            if len(pair) == 1 or pair in closed or len(between[pair]) > 1:
                found_.append((a, b, way(x, a, b, False)))
            elif ahead and (one.of(a) in held) != (one.of(b) in held):     # from the side that has a supply, by a diode, to the other one
                found_.append((a, b, way(x, a, b, True) if one.of(a) in held else way(x, b, a, True)))
            else:
                found_.append((a, b, []))
        grounds = [all(c.nets[n]["function"] == "ground" for p in (a, b) for n in c.on[p]) for a, b, _ in found_]
        if not all(by for (*_, by), g in zip(found_, grounds) if not g) or (any(grounds) and not all(grounds)):
            found_ = [f for f, g in zip(found_, grounds) if not g and f[2]]     # it cuts the plus as well: how the ground goes back does not matter
        yield from ((x, a, b, by) for a, b, by in found_ if by)


def _when_moved(part: dict) -> tuple[frozenset, frozenset, bool] | None:
    """(the links of a contact that are closed at rest, those that are closed once it is moved, by hand or by its coil, by their number; whether its part says it, or it is by what its pins are called). Of
    one that does not say it, an emergency stop opens, and what a coil moves closes. None if it is not known: of one that chooses, which side it is."""
    links, names = [(i, k) for i, k in enumerate(part["links"]) if not k.get("one_way")], {p["id"]: p["name"].upper() for p in part["pins"]}
    if any("position" in k for _, k in links):
        always = {i for i, k in links if "position" not in k}
        rest = {i for i, k in links if k.get("position") == REST}
        return (frozenset(rest | always), frozenset({i for i, _ in links} - rest), True) if rest or len({k.get("position") for _, k in links} - {None}) == 1 else None
    rest, moved, sure = set(), set(), True
    for lot in poles(part):
        ones = [i for i, k in links if any(k is other for other in lot)]
        common = set.intersection(*(set(part["links"][i]["pins"]) for i in ones)) if len(ones) > 1 else set()
        for i in ones:
            called = [names[p] for p in part["links"][i]["pins"] if p in names and p not in common]     # one of a chip of it has no name of its own
            digits = {n for n in called if re.fullmatch(r"\d\d", n)} if len(ones) == 1 and len(called) == 2 else set()     # IEC 60947-5-1: 11 and 12, 21 and 22 open; 13 and 14 close
            says = {n[1] for n in digits} if len(digits) == 2 and len({n[0] for n in digits}) == 1 else set()
            if any(map(BREAKS.fullmatch, called)) or says == {"1", "2"}:
                rest.add(i)
            elif any(map(MAKES.fullmatch, called)) or says == {"3", "4"}:
                moved.add(i)
            elif len(ones) > 1:
                return None
            else:
                (rest if part["kind"] == "estop" else moved).add(i)
            sure = sure and len(ones) == 1
    return frozenset(rest), frozenset(moved), sure


MOVES = ("foc_driver", "servo_bus", "motor")                        # what the emergency stop is there for


class _Off:
    """The design with this emergency stop pressed, or with none (`stop`): each relay is where its coil leaves it, and a power board that is turned on by two of its pins (`own_switches`) lets nothing through if the stop was what
    joined them."""
    def __init__(self, c: Circuit, stop: str | None, relays: dict, on: set):
        self.stop, self.on, self.off = stop, on, set()
        gates = {x: pairs for x, part in c.made.items() if part["kind"] == "distribution"
                 and (pairs := [[f"{x}:{p}" for p in s["pins"]] for s in part.get("own_switches", ()) if not c.components[x]["settings"].get(s["id"]) and len({c.node.of(f"{x}:{p}") for p in s["pins"]}) == 1])}
        for _ in range(len(relays) + len(gates) + 2):
            at = {**c.at, **{x: moved if x in self.on else rest for x, (rest, moved, _) in relays.items()}}
            for x, part in c.made.items():
                if part["kind"] == "estop" and (ways := _when_moved(part)):
                    at[x] = ways[1 if x == stop else 0]
            self.c = Circuit(*self._without(c), at=at)
            self._look()
            on, off = {x for x in relays if self.moved(x)}, {x for x, pairs in gates.items() if any(self.c.node.of(a) != self.c.node.of(b) for a, b in pairs)}
            if on == self.on and off == self.off:
                return
            self.on, self.off = on, off

    def _without(self, c: Circuit) -> tuple[dict, dict]:
        """The design and its parts, with the power boards that are off joining nothing but their grounds."""
        parts = dict(c.parts)
        for k in c.design["components"]:
            if k["id"] in self.off:
                part = c.made[k["id"]]
                parts[f"{k['part']} off"] = {**part, "links": [x for x in part["links"] if x["function"] != "power"], "pins": [{**p, "type": "passive"} if p["function"] == "power" and p["type"] == "power_out" else p for p in part["pins"]]}
        return {**c.design, "components": [{**k, "part": f"{k['part']} off"} if k["id"] in self.off else k for k in c.design["components"]]}, parts

    def _look(self):
        c, self.dead = self.c, {x for group in self.c.unpowered() for x in group}
        self.lit, self.tied, self.ends = set(), Joined(), set()     # the points that something puts a voltage on; those that are of one circuit; and the minus of each supply, where what goes round ends
        for p, minus in c.supplies.items():
            if owner(p) not in self.dead:
                self.lit.add(c.node.of(p))
                self.tied.join([c.node.of(p), *([c.node.of(minus)] if minus else [])])
                self.ends.update([c.node.of(minus)] if minus else [])
        ways = [(c.node.of(a), c.node.of(b)) for a, ahead in c.leads.items() for b in ahead]
        for _ in ways:
            more = {b for a, b in ways if a in self.lit} - self.lit
            self.lit |= more
            if not more:
                break
        self.onward = defaultdict(list)                             # through a diode, one way alone
        for a, b in ways:
            self.tied.join((a, b))
            self.onward[a].append(b)
        self.told = {c.node.of(p) for p in c.on if c.pin[p]["type"] in ("out", "bidir") and c.pin[p]["function"] not in ("power", "ground", "phase") and c.kind(p) not in PASSES and owner(p) not in self.dead}

    def between(self, pins: list) -> bool:
        """Whether something goes by between two of these pins: one has voltage, and by the other one it goes back, also by a pin that a program moves."""
        at = {self.c.node.of(p) for p in pins if any(q in self.c.on for q in self.c.with_rail.get(self.c.rail[p], ()))}
        return any(a != b and (a in self.lit and (b in self.told or b not in self.lit and self.tied.of(a) == self.tied.of(b) and self.goes_back(b, a)) or a in self.told and any(self.tied.of(b) == self.tied.of(x) for x in self.lit))
                   for a in at for b in at)

    def goes_back(self, b: str, a: str) -> bool:
        """Whether what gets to `b` from `a` gets to the minus of a supply. By the diode across a coil it only goes round, back to where it came from."""
        left = [b]
        for x in left:                                              # it grows as it is gone through
            if x in self.ends:
                return True
            left += [y for y in self.onward[x] if y not in left and y != a]
        return False

    def moved(self, x: str) -> bool:
        """Whether this relay is where its coil takes it. A board with a relay is, if it has its supply and something tells it: with its wire of command in the air it is as if it had none."""
        its = _coil(self.c, x) or _coil_or_lamp(self.c, x)
        feeds, minus, told = _board_of_a_relay(self.c, x)
        if not told:
            return self.between(its)
        return all(self.between([p, *minus]) for p in feeds) and any(map(self.governed, told))

    def governed(self, p: str) -> bool:
        """Whether something says to this pin what to do: a voltage, the ground, or what a program moves."""
        at = self.c.node.of(p)
        return at in self.lit or at in self.told or any(self.c.pin[q]["function"] == "ground" or self.c.pin[q]["type"] == "open_drain" for q in self.c.on_node(p) if owner(q) != owner(p))

    def half_told(self, x: str) -> bool:
        """Whether some of the pins of command of this relay say something, and others do not: which of its contacts each one moves is not known."""
        return len({self.governed(p) for p in _board_of_a_relay(self.c, x)[2]}) > 1

    def fed(self, x: str) -> bool:
        """Whether what moves has the supply of its motor."""
        c = self.c
        if c.part[x]["kind"] == "motor" or not (rails := set().union(*c.by_which(x))):
            return self.between(c.pin_of[x])
        return any(self.between([p, g]) for r in rails for p in c.with_rail[r] if p in c.on and (g := c.ground_of(p) or c.minus_of(p)))


def _loses_one(c: Circuit, run: _Off, hit: _Off, x: str) -> bool:
    """Whether the stop takes from this part one of the supplies by which its motor may be fed, and not the others, and its part does not say which one it is."""
    may = [p for r in c.by_which(x)[1] for p in c.with_rail[r] if p in c.on]
    return any(run.c.node.of(p) in run.lit and hit.c.node.of(p) not in hit.lit for p in may)


def _stops(c: Circuit):
    """What the emergency stop does: with its contact open, the relays whose coil it cuts let go, and what hangs from them is off. What it turns on, and what goes on with its supply when others do not."""
    stops, relays = [x for x, part in c.made.items() if part["kind"] == "estop" and any(p in c.on for p in c.pin_of[x])], {}
    movers = [x for x, part in c.part.items() if part["kind"] in MOVES and any(p in c.on for p in c.pin_of[x])]
    if not stops or not movers:
        return
    unknown, named = [], []                                         # those that do not say which side is closed at rest; and those whose coil may be a lamp
    for x in c.part:
        if any(p in c.on for p in _coil_or_lamp(c, x)):
            named.append(x)
        if any(p in c.on for p in _coil(c, x) or _coil_or_lamp(c, x)):
            if ways := _when_moved(c.made[x]):
                relays[x] = ways
            else:
                unknown.append(x)
    run = _Off(c, None, relays, set(relays))
    if by_hand := [x for x in named if x in relays and x not in run.on]:      # with nothing that feeds them with all in its place, it is a lamp, and the contact is moved by hand
        relays = {x: ways for x, ways in relays.items() if x not in by_hand}
        run = _Off(c, None, relays, set(relays))
    gone = {x for x, *_ in _still_joined(c)}     # and those that something goes round, that `_cuts_nothing` says
    before = {x for x in movers if run.fed(x)}
    for stop in stops:
        hit, (en, es) = _Off(c, stop, relays, set(run.on)), both([c.name(stop)])
        after = {x for x in movers if hit.fed(x)}
        let_go = [x for x in relays if x in run.on and x not in hit.on]
        if lamps := [x for x in let_go if x in named]:
            c.lack("lamp", *lamps)
        if doubt := [x for x in unknown if run.moved(x) and not hit.moved(x)]:
            c.lack("rest", *doubt)
        if several := [x for x in relays if x in hit.on and hit.half_told(x) and not run.half_told(x)]:
            c.lack("channels", *several)
            doubt = [*doubt, *several]
        for x in sorted(after - before, key=movers.index):
            (what, what_es), at = both([c.name(x)]), {hit.c.node.of(p) for p in c.pin_of[x] if p in c.on}
            by = next(((y, k, p) for y in let_go for i, k in enumerate(c.made[y]["links"]) if i in relays[y][0] - relays[y][1] for q in reversed(k["pins"]) if (p := f"{y}:{q}") in c.on and run.c.node.of(p) in {run.c.node.of(q) for q in c.pin_of[x] if q in c.on}), None)
            why, why_es, more = "", "", ()
            if by:
                y, k, p = by
                one, one_es = both([c.name(y)])
                to = next((f"{y}:{q}" for i, other in enumerate(c.made[y]["links"]) if i in relays[y][1] - relays[y][0] and set(other["pins"]) & set(k["pins"]) for q in other["pins"] if q not in k["pins"]), None)
                why, why_es = f": it hangs from {p}, that {one} joins when its coil has no voltage", f": cuelga de {p}, que {one_es} une cuando su bobina no tiene voltaje"
                why, why_es, more = f"{why}. Take it to {to}, the side that opens" if to else why, f"{why_es}. Llévalo a {to}, el lado que se abre" if to else why_es, (("component", y), ("pin", p))
            yield found(f"Opening {en} turns {what} on{why}.", f"Abrir {es} enciende {what_es}{why_es}.", ("component", stop), ("component", x), *more, level="error" if not by or relays[by[0]][2] else "warning")
        if both_ways := [x for x in before & after if _loses_one(c, run, hit, x)]:
            c.lack("which_way", *sorted(both_ways, key=movers.index))
            after -= {*both_ways}                                   # it may be off: what goes on besides is said
        cut = [x for x in movers if x in before and x not in after]
        kinds = {c.part[x]["kind"] for x in cut}
        left = [x for x in movers if x in before & after and (c.part[x]["kind"] != "motor" or not cut or "motor" in kinds)]
        told = dict.fromkeys(owner(q) for p in c.pin_of[stop] if p in c.on for q in c.on_node(p) if c.pin[q]["function"] not in ("power", "ground", "phase") and c.kind(q) not in HANDS_ON)      # who is told to stop
        by_itself = any(c.part[x]["kind"] in ("distribution", "regulator", "battery") and x not in hit.off for x in told)      # a power board that opens what goes through it, and what it opens its part does not say
        if doubt:
            continue                                                # what hangs from one of these is on or off, and it is not known which
        if by_itself and not cut:
            c.lack("stops", stop)
        if left and not cut and not by_itself and not gone.intersection((stop, *let_go)) and not any(a["id"] == stop for f in _loose_contacts(c) for a in f["at"]):      # if it is only half joined, `needed_pin_free` says it
            may = [x for x in told if c.part[x]["kind"] in ("sbc", "mcu_board", *MOVES)]      # of those it tells, who can stop what moves
            half = [x for x in left if any(run.c.node.of(p) in run.lit and hit.c.node.of(p) not in hit.lit for p in c.pin_of[x] if p in c.on and c.pin[p]["function"] == "power")]
            (rest, rest_es), (who, who_es), one = both([c.name(x) for x in left]), both([c.name(x) for x in may or half or left]), len(may or half) == 1
            only, only_es = "", ""
            if may:
                what, what_es = (("its program answers", "su programa responde") if one else ("their programs answer", "sus programas responden")) if any(c.part[x]["kind"] in ("sbc", "mcu_board") for x in may) else \
                    ("it answers" if one else "they answer", "responde" if one else "responden")
                only, only_es = f" It only tells {who}, and it stops if {what}.", f" Solo avisa a {who_es}, y para si {what_es}."
            elif half:
                only, only_es = f" It only takes from {who} another supply, such as that of its logic, and whether it stops with that is in its sheet.", f" Solo le quita a {who_es} otra alimentación, como la de su lógica, y si con eso para lo dice su hoja."
            yield found(f"Opening {en} cuts nothing of what moves: {rest} go{'es' * (len(left) == 1)} on with {'its' if len(left) == 1 else 'their'} supply.{only} Put it in the plus that feeds {'it' if len(left) == 1 else 'them'}, after the fuse, or in the coil of a contactor that feeds {'it' if len(left) == 1 else 'them'}.",
                        f"Abrir {es} no corta nada de lo que se mueve: {rest_es} sigue{'n' * (len(left) > 1)} con alimentación.{only_es} Ponla en el positivo que {'lo' if len(left) == 1 else 'los'} alimenta, detrás del fusible, o en la bobina de un contactor que {'lo' if len(left) == 1 else 'los'} alimente.",
                        ("component", stop), *(("component", x) for x in left), level="warning" if may or half else "error")     # with nobody told that may stop it, it is as if there were no stop
        if cut and left:
            (some_, some_es), (rest, rest_es), one = both([c.name(x) for x in cut]), both([c.name(x) for x in left]), len(left) == 1
            yield found(f"Opening {en} cuts {some_}, and {rest} go{'es' * one} on with {'its' if one else 'their'} supply. If {'it has' if one else 'they have'} to stop too, take {'it' if one else 'them'} to the line that feeds {some_}; if {'it is' if one else 'they are'} left on on purpose, it is right.",
                        f"Abrir {es} corta {some_es}, y {rest_es} sigue{'n' * (not one)} con alimentación. Si también tiene{'n' * (not one)} que parar, llévalo{'s' * (not one)} a la línea que alimenta {some_es}; si se deja{'n' * (not one)} así a propósito, está bien.",
                        ("component", stop), *(("component", x) for x in (*left, *cut)))


def _cuts_nothing(c: Circuit):
    """A contact that something goes round: a wire, another contact, a part, or the grounds of the signals. With this one open, all goes on. Of a relay that holds itself, by a contact of its own beside the
    button that turns it on, it is right; and if that contact goes round the stop as well, nothing turns it off."""
    said, (*_, one) = set(), _around(c)

    def holds(way: list) -> tuple | None:
        """(the relay, the two pins of its contact) of one that is on this way and feeds its own coil."""
        for (p, _), (q, m) in zip(way, way[1:]):
            if m is None and owner(p) == owner(q) and {one.of(p), one.of(q)} & {one.of(r) for r in _coil(c, owner(p)) if r in c.on}:
                return owner(p), p, q
        return None
    for x, a, b, way in _still_joined(c):
        n = next((n for p, q in ((a, b),) if (n := next((n for n in c.on[p] if n in c.on[q]), None))), None)
        if n is not None and not c.wires.get(n):
            c.blind.setdefault(n, []).append(x) if x not in c.blind.get(n, ()) else None     # its two ends are on one line and nobody has drawn its wires: it is not known
            continue
        stop, cuts = c.part[x]["kind"] == "estop", {c.nets[n]["function"] for p in (a, b) for n in c.on[p]}
        coil = [q for p in c.pin_of[x] if p in c.on and p not in c.goes_through for q in c.on_node(p)]
        held = any(c.kind(q) == "estop" for q in coil)              # the stop opens the coil of this one, and it is this one that cuts
        by = list(dict.fromkeys(owner(p) for p, m in way[1:] if m is None))     # what it goes through, and not what it goes past
        others = [y for y in by if c.part[y]["kind"] in CONTACTS]
        if others and {one.of(a), one.of(b)} & {one.of(r) for r in _coil(c, x) if r in c.on}:
            continue                                                # the contact by which it holds itself
        if its := holds(way):
            y, p, q = its
            others = [z for z in others if z != y]
            if not others and not stop or not stop and any(c.part[z]["kind"] == "estop" for z in others) or frozenset((x, *others)) in said:
                continue                                            # beside the button that turns it on; or it is said of the stop
            said.add(frozenset((x, *others)))
            (en, es), (who, who_es) = both([c.name(x), *([] if stop else map(c.name, others))]), both([c.name(y)])
            coil_side = next(r for r in (p, q) if one.of(r) in {one.of(z) for z in _coil(c, y) if z in c.on})
            free, ends = q if coil_side == p else p, [e for e in (a, b) if one.of(e) != one.of(coil_side)]
            to = next((e for e in ends if one.of(e) != one.of(q if coil_side == p else p)), None)
            do, do_es = (f"Take {free} to the other side of {en}, {to}: beside the button that turns it on, and not round what turns it off.",
                         f"Lleva {free} al otro lado de {es}, {to}: al lado del pulsador que lo enciende, y sin rodear lo que lo apaga.") if stop and to else \
                ("Put that contact beside the button that turns it on alone, and not round the one that turns it off.", "Pon ese contacto solo al lado del pulsador que lo enciende, y sin rodear el que lo apaga.")
            yield found(f"Opening {en} does not turn {who} off: a contact of {who} itself, {p} with {q}, goes round {en}, and it goes on holding. {do}",
                        f"Abrir {es} no apaga {who_es}: un contacto del propio {who_es}, {p} con {q}, rodea {es}, y se sigue sujetando. {do_es}",
                        ("component", x), ("component", y), *(("component", z) for z in others), *(("pin", r) for r, _ in way), *(("net", m["id"]) for m in dict((m["id"], m) for _, m in way if m).values()), level="error" if stop else "warning")
            continue
        if not (stop or held) and others and not cuts <= {"power", "ground"}:
            continue                                                # two buttons that say the same to a pin are right
        if not (stop or held) and any(frozenset((x, y)) in said for y in others):
            continue                                                # one beside the other: it is said once
        said.update(frozenset((x, y)) for y in others)
        nets = list(dict.fromkeys(m["id"] for _, m in way if m))
        (en, es), (names, names_es) = both([c.name(x)]), c.called(nets)
        if others:
            (who, who_es), closed = both([c.name(y) for y in others]), f"{'is' if len(others) == 1 else 'are'} closed"
            why, why_es = f"while {who} {closed}, its two ends go on being joined by there", f"mientras {who_es} {'esté cerrado' if len(others) == 1 else 'estén cerrados'}, sus dos extremos siguen unidos por ahí"
            do, do_es = f"Put {en} after {who}, one behind the other, and not beside.", f"Pon {es} detrás de {who_es}, uno a continuación del otro, y no al lado."
        elif by:
            grounds = all(c.nets[m]["function"] == "ground" for m in nets)
            who, who_es = both([c.name(y) for y in by if not grounds or c.part[y]["kind"] not in PASSES] or [c.name(y) for y in by])
            why, why_es = f"its two ends go on being joined by way of {'the grounds of ' if grounds else ''}{who}, on {names}", f"sus dos extremos siguen unidos por {'las masas de ' if grounds else ''}{who_es}, en {names_es}"
            do, do_es = ("The current goes back by there, also by the wires of the signals: cut the plus instead of the ground.", "La corriente vuelve por ahí, también por los hilos de las señales: corta el positivo en vez de la masa.") if grounds else \
                ("Take that way out, or put it on the other side.", "Quita ese camino, o ponlo al otro lado.")
        else:
            why, why_es = f"a wire of {names} goes from one of its ends to the other", f"un hilo de {names_es} va de uno de sus extremos al otro"
            do, do_es = "Take that wire to one side of it alone.", "Lleva ese hilo solo a un lado de él."
        yield found(f"Opening {en} cuts nothing: {why}. {do}", f"Abrir {es} no corta nada: {why_es}. {do_es}",
                    ("component", x), *(("component", y) for y in others), *(("pin", p) for p, _ in way), *(("net", m) for m in nets), level="error" if stop or held else "warning")


def _left_out(c: Circuit):
    """What is on the way of a supply and is as if it were not, for something goes round it: a fuse then cuts nothing, and what was looked at of it is no longer asked."""
    for x, what, way in _gone_round(c):
        by, nets = list(dict.fromkeys(owner(p) for p, m in way[1:] if m is None)), list(dict.fromkeys(m["id"] for _, m in way if m))
        if what == "other" and by:                                  # two ways for the same current may be on purpose
            c.lack("aside", x)
            continue
        if what == "diode" and any(c.part[y]["kind"] in (*CONTACTS, "fuse") for y in by):
            continue                                                # beside a contact it is for when that is open, as the one that takes back what the motors give; and beside a fuse it is said of that one, if it takes the current on
        if not way or not nets:
            c.lack("aside", x)
            continue
        (en, es), (names, names_es), closed = both([c.name(x)]), c.called(nets), [y for y in by if c.part[y]["kind"] in CONTACTS]
        if by == [x]:                                               # of a module with a diode and a way without it
            (p, _), (q, _) = next(pair for pair in zip(way, way[1:]) if pair[1][1] is None)
            own, end = (p, q) if q != way[-1][0] else (q, p)
            yield found(f"{en} stops nothing: {own} and {end} are one line inside it, and {names} joins them to its other end, {way[-1][0]}. Take {end} off {names}, or use the way in that has the diode alone.",
                        f"{es} no frena nada: {own} y {end} son una línea por dentro, y {names_es} las une a su otro extremo, {way[-1][0]}. Quita {end} de {names_es}, o usa solo la entrada que tiene el diodo.",
                        ("component", x), *(("pin", p) for p in dict.fromkeys(p for p, _ in way)), *(("net", m) for m in nets))
            continue
        begins, begins_es = {"fuse": (f"{en} protects nothing", f"{es} no protege nada"), "diode": (f"{en} stops nothing", f"{es} no frena nada")}.get(
            what, (f"Only a part of the current goes through {en}", f"Por {es} solo pasa una parte de la corriente"))
        if closed:
            who, who_es = both([c.name(y) for y in closed])
            why, why_es = f"while {who} {'is' if len(closed) == 1 else 'are'} closed, its two ends are joined by there", f"mientras {who_es} {'esté cerrado' if len(closed) == 1 else 'estén cerrados'}, sus dos extremos están unidos por ahí"
        elif by:
            who, who_es = both([c.name(y) for y in by])
            why, why_es = f"its two ends are joined by way of {who}, on {names}", f"sus dos extremos están unidos por {who_es}, en {names_es}"
        else:
            why, why_es = f"a wire of {names} goes from one of its ends to the other", f"un hilo de {names_es} va de uno de sus extremos al otro"
        do, do_es = ("Take that way out, or put it on the other side.", "Quita ese camino, o ponlo al otro lado.") if by else ("Take that wire to one side of it alone.", "Lleva ese hilo solo a un lado de él.")
        bare, bare_es, fed = "", "", {}
        for b in [y for y, part in c.part.items() if part["kind"] == "battery" and not part["electrical"].get("cuts_itself")] if what == "fuse" else ():
            if any(c.node.of(p) == c.node.of(way[0][0]) and p in c.supplies for p in c.pin_of[b]):
                fed |= (hangs := {y: p for y, p in _before_a_fuse(c, b).items() if c.part[y]["kind"] != "battery"})
                if hangs:
                    (cell, cell_es), (rest, rest_es) = both([c.name(b)]), both([c.name(y) for y in hangs])
                    bare, bare_es = f"{bare}, and {cell} feeds {rest} with no fuse on the way", f"{bare_es}, y {cell_es} alimenta a {rest_es} sin ningún fusible en medio"
        yield found(f"{begins}: {why}{bare}. {do}", f"{begins_es}: {why_es}{bare_es}. {do_es}",
                    ("component", x), *(("component", y) for y in closed), *(("pin", p) for p in dict.fromkeys((*(p for p, _ in way), *fed.values()))), *(("net", m) for m in nets))


def _side_by_side(c: Circuit):
    """A holder of fuses with two of its ways between the same two lines: two fuses let through what the two do, and if one of the two is only one more screw, there is no fuse."""
    for x, part in c.part.items():
        between = defaultdict(list)
        for k in part["links"] if part["kind"] == "fuse" else ():
            pins = [p for q in k["pins"] if (p := f"{x}:{q}") in c.on]
            if len(pins) == len(k["pins"]) == 2 and len(pair := frozenset(map(c.line, (n for p in pins for n in c.on[p])))) == 2:
                between[pair].append(pins)
        for ways in between.values():
            if len(ways) > 1:
                (en, es), (names, names_es) = both([c.name(x)]), (listed([" to ".join(w) for w in ways], "and"), listed([" a ".join(w) for w in ways], "y"))
                yield found(f"{en} has {len(ways)} of its ways between the same two lines: {names}. If each one is a fuse, all of them let through together; if one of them is only a screw, joined inside, the current goes by there and the fuse protects nothing. Leave only the one of the fuse.",
                            f"{es} tiene {len(ways)} de sus vías entre las mismas dos líneas: {names_es}. Si cada una es un fusible, dejan pasar lo de todos juntos; si una es solo un tornillo, unido por dentro, la corriente va por ahí y el fusible no protege nada. Deja solo la del fusible.",
                            ("component", x), *(("pin", p) for p in dict.fromkeys(p for w in ways for p in w)))


@rule("warning")
def own_switch_in_parallel(c: Circuit):
    """What goes on having voltage with a contact open: because something goes round it, or because the board it is joined to has a switch of its own between
    those same pins, and it is closed. And what is put on the way of a supply, such as a fuse, that something goes round."""
    yield from _cuts_nothing(c)
    yield from _stops(c)
    yield from _left_out(c)
    yield from _side_by_side(c)
    for x, part in c.part.items():
        for s in part.get("own_switches", ()):
            pins = [f"{x}:{p}" for p in s["pins"]]
            there = sorted({owner(q) for p in pins for q in c.on_node(p) if owner(q) != x})
            off = c.components[x]["settings"].get(s["id"])
            if off is False or not there:
                continue
            there = [y for y in there if c.part[y]["kind"] in CONTACTS] or there
            (en, es), (who, who_es), light = both([c.name(x)]), both([c.name(y) for y in there]), (("component", x), *(("component", y) for y in there), *(("pin", p) for p in pins))
            if off:
                yield found(f"{en} has its own switch «{s['id']}» closed, beside {who}: opening {who} cuts nothing. Open «{s['id']}» and leave it so.",
                            f"{es} tiene su propio interruptor «{s['id']}» cerrado, al lado de {who_es}: abrir {who_es} no corta nada. Abre «{s['id']}» y déjalo así.", *light, level="error")
            else:
                yield found(f"{en} has a switch of its own, «{s['id']}», beside {who}: if somebody leaves it closed, opening {who} cuts nothing. Leave it open, and say in its settings that it is.",
                            f"{es} tiene un interruptor propio, «{s['id']}», al lado de {who_es}: si alguien lo deja cerrado, abrir {who_es} no corta nada. Déjalo abierto, y di en sus ajustes que lo está.",
                            *light)


@rule("info")
def ground_rings(c: Circuit):
    """More than one way for the ground: what the motors take comes back also by the thin wires. Two wires of one cable, or loose ones between
    the same two parts, are one way."""
    between = defaultdict(lambda: defaultdict(list))
    for w in c.design["wires"]:
        if c.whole[w["net"]]["function"] == "ground" and (a := _ground(c, w["from"])) != (b := _ground(c, w["to"])) and a and b:
            between[frozenset((a, b))][w["cable"]].append(w)
    rings = in_rings(between) | {pair for pair, cables in between.items() if len(cables) > 1}
    wires = [w for pair in between if pair in rings for ws in between[pair].values() for w in ws]
    if not wires:
        return
    near = Joined()
    for pair in between:
        near.join(sorted(pair))
    ways = sum(len(cables) for cables in between.values()) - len({x for pair in between for x in pair}) + len({near.of(min(pair)) for pair in between})
    thin = max((w for w in wires if w["awg"] is not None), key=lambda w: w["awg"], default=None)
    en, es = (f" The thinnest of those wires is «{thin['id']}», of {thin['awg']} AWG.", f" El más fino de esos hilos es «{thin['id']}», AWG {thin['awg']}.") if thin else ("", "")
    yield found(f"The ground closes {ways} ring{'s' if ways > 1 else ''}: what the parts take comes back by several ways at once, also by the thin wires, and how much goes by each one has not been worked out."
                f"{en} If they are not all needed, leave one: that of the supply.",
                f"La masa cierra {ways} anillo{'s' if ways > 1 else ''}: lo que piden las piezas vuelve por varios caminos a la vez, también por los hilos finos, y no se ha calculado cuánto va por cada uno."
                f"{es} Si no hacen falta todos, deja uno: el de la alimentación.", *(("wire", w["id"]) for w in wires))


def _loose_contacts(c: Circuit):
    """An emergency stop or a switch with an end that goes nowhere, past its plugs, its fuses and its diodes: nothing is cut when it opens. A second pole that is not used is right."""
    there, past = defaultdict(set), Joined()                        # what is one line, also past a diode → the rails of what is on it, but for those of a plug, a fuse or a diode
    for a, ahead in c.leads.items():
        for b in ahead:
            past.join([c.drawn.of(n["id"]) for r in (a, b) for p in c.with_rail[r] for n in c.line_of(p)])
    for n in c.whole.values():
        there[past.of(c.drawn.of(n["id"]))].update(c.rail[p] for p in n["pins"] if c.kind(p) not in ("connector", "fuse"))
    ends = {p for n in c.whole.values() for p in n["pins"] if there[past.of(c.drawn.of(n["id"]))] - {c.rail[p]}}
    for x, part in c.part.items():
        lots = [list(dict.fromkeys(p for k in lot for q in k["pins"] if (p := f"{x}:{q}") in c.goes_through)) for lot in poles(c.made[x])]
        lots = [lot for lot in lots if len(lot) > 1]               # with one end that a wire can get to, it is no contact
        on = {i: [p for p in lot if p in ends] for i, lot in enumerate(lots)}
        (en, es) = both([c.name(x)])
        if part["kind"] in CONTACTS and any(p in c.on and p not in c.goes_through and c.pin[p]["type"] == "passive" and not (lots and COIL.search(c.pin[p]["name"].upper())) for p in c.pin_of[x]):
            c.lack("contact", x)
        if lots and not any(on.values()):
            yield found(f"{en} is not joined to anything: opening it cuts nothing. Put it between the two ends of what it has to cut.",
                        f"{es} no va a ningún sitio: abrirlo no corta nada. Ponlo entre los dos extremos de lo que tiene que cortar.", ("component", x), always=True)
        for r, pins in on.items():
            if len(pins) == 1:
                loose = [p for p in lots[r] if p not in pins]
                yield found(f"{en} has an end of its contact loose, {few(loose, 4)}: opening it or closing it changes nothing. Join it to the other end of what it has to cut.",
                            f"{es} tiene suelto un extremo de su contacto, {few(loose, 4)}: abrirlo o cerrarlo no cambia nada. Únelo al otro extremo de lo que tiene que cortar.",
                            ("component", x), *(("pin", p) for p in loose), always=True)


def _loose_poles(c: Circuit):
    """A battery with its plus joined to something and its minus to nothing: no current gets out of it. With the plus loose, `no_supply` says who is not fed."""
    joined = joined_to_something(c)
    for x, part in c.part.items():
        poles = {f: [p for p in c.pin_of[x] if c.pin[p]["function"] == f] for f in ("power", "ground")} if part["kind"] == "battery" else {}
        on = {f: [p for p in pins if c.rail[p] in joined] for f, pins in poles.items() if pins}
        if len(on) == 2 and on["power"] and not on["ground"]:
            loose, (en, es) = poles["ground"], both([c.name(x)])
            yield found(f"{en} has its plus joined and its minus loose, {few(loose, 2)} ({c.pin[loose[0]]['name']}): no current gets out of it, and what it should feed does not turn on. Join {loose[0]} too.",
                        f"{es} tiene el positivo unido y el negativo suelto, {few(loose, 2)} ({c.pin[loose[0]]['name']}): de ahí no sale corriente, y lo que tendría que alimentar no se enciende. Une también {loose[0]}.",
                        ("component", x), *(("pin", p) for p in loose), always=True)


def _feeds_nobody(c: Circuit):
    """A battery or a regulator that no part takes anything from. If somebody is not fed, it is said of that one, with what to join it to: this is of a design where another supply hides it."""
    for x, part in c.part.items():
        gives = [p for p in c.pin_of[x] if c.pin[p]["function"] == "power" and (c.type[p] == "power_out" or part["kind"] == "battery")] if part["kind"] in ("battery", "regulator") else []
        left, seen = list(gives), set()
        for start in left:                                          # it grows as it is gone through, by the diodes
            if start not in c.on or (at := c.node.of(start)) in seen:
                continue
            there = c.on_node(start)
            if any(owner(p) != x and (c.kind(p) not in HANDS_ON or c.pin[p]["type"] == "power_in") for p in there):
                break
            seen.add(at)
            left += [q for p in there for r in c.leads.get(c.rail[p], ()) for q in c.with_rail[r]]
        else:
            if gives and not c.turned.intersection(c.pin_of[x]):
                if any(c.pin[p]["function"] == "power" for p in _free(c)) or c.unpowered():
                    return
                en, es = both([c.name(x)])
                yield found(f"{en} feeds nobody: nothing that takes a voltage hangs from {few(gives, 2)}. Join {gives[0]} to what it has to feed, or take {en} out.",
                            f"{es} no alimenta a nadie: de {few(gives, 2)} no cuelga nada que tome un voltaje. Une {gives[0]} a lo que tiene que alimentar, o quita {es}.", ("component", x), *(("pin", p) for p in gives), level="warning", always=True)


def _charges_nothing(c: Circuit):
    """A charger that is joined to something, and to no battery."""
    for x, part in c.part.items():
        gives = [p for p in c.pin_of[x] if c.pin[p]["function"] == "power" and c.pin[p]["type"] in ("power_out", "bidir")] if part["kind"] == "charger" else []
        if gives and not c.charges.keys() & set(gives) and not c.turned.intersection(c.pin_of[x]):
            (en, es), cells = both([c.name(x)]), [y for y, other in c.part.items() if other["kind"] == "battery"]
            who, who_es = both([c.name(cells[0])]) if len(cells) == 1 else ("the battery it is of", "la batería de la que es")
            yield found(f"{en} charges nothing: what it gives, by {few(gives, 2)}, gets to no battery. Join it to the line of {who}, before any diode, or, if it is there to feed the rest, say in its part that it is a regulator.",
                        f"{es} no carga nada: lo que da, por {few(gives, 2)}, no llega a ninguna batería. Únelo a la línea de {who_es}, antes de cualquier diodo, o, si está para alimentar lo demás, di en su pieza que es un regulador.",
                        ("component", x), *(("pin", p) for p in gives), level="warning", always=True)


def _nobody_talks(c: Circuit):
    """Servos whose signal gets to nobody that could tell them what to do."""
    alone, free = {}, set(_free(c))
    for x, part in c.part.items():
        pins = [p for p in c.pin_of[x] if c.pin[p]["function"] not in CATEGORIES and c.pin[p]["type"] != "not_connected"] if part["kind"] == "servo_bus" else []
        if not pins or free & set(pins) or not any(p in c.on for p in c.pin_of[x]):
            continue
        there = {owner(p) for q in pins for n in c.on.get(q, ()) for p, _ in c.pins_of(c.buses[c.bus_of.of(n)])}
        if not any(c.part[y]["kind"] != "servo_bus" for y in there):
            alone[x] = pins
    if alone and not any(part["kind"] in COMPUTERS for part in c.part.values()):
        c.lack("commands", *alone)                                  # a design of a chain and nothing else
    elif alone:
        (en, es), one, first = both([c.name(x) for x in alone]), len(alone) == 1, next(iter(alone.values()))[0]
        yield found(f"Nobody tells {en} what to do: the wire of {'its' if one else 'their'} signal gets to no board that could. Take it from {first} ({c.pin[first]['name']}) to the pin of the board that commands {'it' if one else 'them'}.",
                    f"Nadie le dice a {es} qué hacer: el hilo de su señal no llega a ninguna placa que pueda. Llévalo de {first} ({c.pin[first]['name']}) a la patilla de la placa que {'lo' if one else 'los'} manda.",
                    *(("component", x) for x in alone), *(("pin", p) for pins in alone.values() for p in pins), always=True)


def _loose(family: str) -> bool:
    return family in LOOSE or family.startswith("header")


def _lone_grounds(c: Circuit) -> list:
    """[(part, the pin of its plus, the grounds that go with it)] of what takes its plus by a plug and has the ground of that plug joined to nothing that gets to what feeds it: what it takes
    comes back by the wires of the signals. That it has another ground does not put it right. Of a board with loose pins, any of its loose grounds is as good as the one beside its plus."""
    if c.lone is not None:
        return c.lone
    plug = {x: {k["id"]: k["family"] for k in part["connectors"]} for x, part in c.part.items()}
    grounds, plus, at = defaultdict(lambda: defaultdict(list)), defaultdict(set), lambda p: p.partition(":")[2].rpartition(".")[0]
    for p, x in c.pin.items():
        if x["function"] == "ground" and c.kind(p) not in HANDS_ON:
            grounds[owner(p)][at(p)].append(p)
        elif x["function"] == "power" and p in c.on:
            plus[owner(p)].add(at(p))
    back = Joined()                                                 # what is one ground without going by the plugs of the signals, that is, by those with no plus on them
    for n in c.nets.values():
        if n["function"] == "ground" or any(c.pin[p]["function"] == "ground" for p in n["pins"]):
            back.join([p if c.kind(p) not in HANDS_ON and not _on_its_way(c, p) else c.rail[p] for p in n["pins"]])
    thick = {x: [p for k, pins in plugs.items() for p in pins if _loose(plug[x][k]) or k in plus[x] or c.type[p] == "power_in"] for x, plugs in grounds.items()}
    for x, pins in thick.items():
        of = defaultdict(list)
        for p in pins:
            of[c.one_ground(p)].append(p)
        for one in of.values():
            back.join(one)
    any_way = Joined()                                              # and what is one by whatever way
    for n in c.nets.values():
        if n["function"] == "ground":
            any_way.join([c.one_ground(p) for p in n["pins"]])
    below, free = defaultdict(list), set(_free(c))                  # of these it is said there
    for p in c.supplies:
        below[c.node.of(p)].append(p)
    out = {p for n in c.whole.values() if len({owner(p) for p in n["pins"]}) > 1 for p in n["pins"]}     # what is joined to another part
    c.lone = []
    for x, part in c.part.items():
        ways = defaultdict(list)                                    # its line inside → the pins by which it takes, and does not hand on
        for p in c.pin_of[x] if x in grounds and part["kind"] not in HANDS_ON else ():
            if c.pin[p]["function"] == "power" and p in c.on and c.type[p] == "power_in" and p not in c.supplies:
                ways[c.rail[p]].append(p)
        for pins in ways.values():
            minus = list(dict.fromkeys(m for p in pins for n in c.on[p] for q in c.sources(n) if owner(q) != x and (m := c.supplies.get(q))))
            for m in minus:                                         # of what stands on another supply, the minus of that one too
                minus += [k for k in dict.fromkeys(c.supplies[q] for q in below.get(c.node.of(m), ())) if k and k not in minus]
            feeds = [q for m in minus for q in c.with_rail[m] if q in thick.get(owner(q), ()) and any(c.nets[n]["function"] == "ground" for n in c.on.get(q, ()))]
            its = list(dict.fromkeys(q for p in pins for q in (grounds[x][at(p)] if at(p) in grounds[x] and not _loose(plug[x][at(p)]) else thick[x])))
            if feeds and its and not {back.of(q) for q in its if q in out} & set(map(back.of, feeds)) \
                    and not free & set(its) and {any_way.of(c.one_ground(q)) for ones in grounds[x].values() for q in ones} & {any_way.of(c.one_ground(q)) for q in feeds}:
                c.lone.append((x, pins[0], its))
    return c.lone


def _its_own_ground(c: Circuit):
    grounds = {x: [p for p in c.pin_of[x] if c.pin[p]["function"] == "ground"] for x, *_ in _lone_grounds(c)}
    for x, p, its in _lone_grounds(c):
        by = [q for q in grounds[x] if q in c.on and q not in its]
        wires = {w["id"]: w for q in by for n in c.on[q] for w in c.wires_of([n]) if q in (w["from"], w["to"])}
        thin = max((w for w in wires.values() if w["awg"] is not None), key=lambda w: w["awg"], default=None)
        (en, es), one = both([c.name(x)]), next((q for q in its if q not in c.on), its[0])
        how, how_es = (f", by «{thin['id']}», of {gauge_en(thin['awg'], thin['awg'])}", f", por «{thin['id']}», de {gauge_es(thin['awg'], thin['awg'])}") if thin else ("", "")
        gets, gets_es = (f"does not get to the ground: all that it takes comes back by {few(by, 3)}{how}, which {'is' if len(by) == 1 else 'are'} not made for it",
                         f"no llega a la masa: todo lo que consume vuelve por {few(by, 3)}{how_es}, que no {'es' if len(by) == 1 else 'son'} para eso") if by else ("gets to the ground by other parts alone, and by the wires of their signals", "solo llega a la masa por otras piezas, y por los hilos de sus señales")
        yield found(f"{en} takes its plus by {p}, and the minus that goes with it, {one} ({c.pin[one]['name']}), {gets}. Join {one} to the ground, with a wire as thick as that of its plus.",
                    f"{es} toma su positivo por {p}, y el negativo que va con él, {one} ({c.pin[one]['name']}), {gets_es}. Une {one} a la masa, con un hilo tan grueso como el de su positivo.",
                    ("component", x), ("pin", one), ("pin", p), *(("pin", q) for q in by), *(("wire", w) for w in wires), always=True)


def _back_by_others(c: Circuit):
    """What takes its plus by a wire as it should, and has the ground that goes with it free: what it takes goes back by other parts, and by a wire that is thin for it."""
    for x, plus, pin, amps, wires in _minus_by_others(c)[0]:
        thin = max(wires, key=lambda w: -1 if w["awg"] is None else w["awg"])
        most, careful, (en, es) = takes(AMPACITY, thin["awg"]), takes(CAUTIOUS, thin["awg"]), both([c.name(x)])
        too_much = most and over(amps, most[0] * len(wires))
        table, table_es = (f"{ampere(most[0], True)} in the open (PowerStream, assumed)", f"{ampere(most[0], True)} al aire (PowerStream, supuesto)") if too_much else (f"{ampere(careful[0], True)} in a cautious table, that of NASA", f"{ampere(careful[0], True)} en una tabla prudente, la de la NASA")
        yield found(f"{en} takes its plus by {plus}, and no wire gets to the minus that goes with it, {pin}: {ampere(amps)} go back by other parts, by «{thin['id']}», of {gauge_en(thin['awg'], thin['awg'])}, which takes {table}. "
                    f"Join {pin} to the minus of what feeds it, with a wire as thick as that of its plus.",
                    f"{es} toma su positivo por {plus}, y ningún hilo llega al negativo que va con él, {pin}: {ampere(amps)} vuelven por otras piezas, por «{thin['id']}», de {gauge_es(thin['awg'], thin['awg'])}, que aguanta {table_es}. "
                    f"Une {pin} al negativo de lo que la alimenta, con un hilo tan grueso como el de su positivo.",
                    ("component", x), ("pin", pin), ("pin", plus), *(("wire", w["id"]) for w in wires), level=None if too_much else "warning")


def _half_a_bus(c: Circuit):
    """Two parts that are joined by one line of a bus that has two, or by the data of an SPI without its clock."""
    joined = joined_to_something(c)
    for bus, roles in TOGETHER:
        on, seen_by = defaultdict(lambda: defaultdict(dict)), defaultdict(list)    # component → role → its rails on that bus
        for wanted in roles:
            for nets, pins in role(c, wanted):
                if len({owner(p) for p, _ in c.pins_of(nets) if c.role[p] in roles}) > 1 and not (bus == "I2C" and any(c.nets[n]["function"] in OTHER_BUS for n in nets)):
                    for p in pins:
                        on[owner(p)][wanted][c.rail[p]] = nets[0]
        for x, there in on.items():
            used = {r: {c.rail[p] for p in c.pin_of[x] if c.role[p] == r} & joined for r in roles}      # joined to a pin that is called otherwise, too
            if bus == "SPI":
                lacks = ["sck"] if there.keys() & {"mosi", "miso"} and not used["sck"] and any(p["role"] == "sck" for p in c.part[x]["pins"]) else []
            else:
                lacks = [r for r in roles if len(used[r]) < len(there[ONE_OF_TWO[r]])]
            for r in lacks:
                seen_by[r, tuple(sorted({n for k, rails in there.items() if k != r for n in rails.values()}))].append(x)
        for (r, nets), who in seen_by.items():
            (en, es), (names, names_es), called = both([c.name(x) for x in who]), c.called(nets), CALLED.get(r, r.upper())
            free, calls = [p for x in who for p in c.pin_of[x] if c.pin[p]["role"] == r and c.rail[p] not in joined], Counter(c.nets[n]["function"] for n in nets)
            bus = BUS_NAMES.get(calls.most_common(1)[0][0], bus) if set(calls) <= set(BUS_NAMES) else bus     # the two lines of an RS485 may be called as those of a USB
            yield found(f"{en} {'is' if len(who) == 1 else 'are'} joined to {names} and not by {called}: {'an' if bus in ('I2C', 'SPI', 'RS485') else 'a'} {bus} bus does not work without it. Join it as well.",
                        f"{es} {'va' if len(who) == 1 else 'van'} a {names_es} y no tiene{'' if len(who) == 1 else 'n'} puesta {called}: un bus {bus} no funciona sin ella. Únela también.",
                        *(("component", x) for x in who), *(("pin", p) for p in free), *(("net", n) for n in nets), always=True)


def _free(c: Circuit) -> list:
    """The pins that their parts need, and that are joined to nothing. Of a way in, a pin of the same line that gives does not count."""
    joined, taking = joined_to_something(c), {c.rail[p]: None for p, nets in c.on.items() if nets and c.type[p] == "power_in"}
    left = list(taking)
    for r in left:                                                  # and what is fed inside the part, by a diode
        left += [x for x in c.leads.get(r, ()) if x not in taking]
        taking.update(dict.fromkeys(c.leads.get(r, ())))
    joined |= {c.one_ground(p) for p, x in c.pin.items() if x["function"] == "ground" and c.rail[p] in joined and c.kind(p) not in PASSES}
    return [p for p, x in c.pin.items() if x["needed"] and c.rail[p] not in (taking if x["function"] == "power" and x["type"] == "power_in" else joined) and not (x["function"] == "ground" and _inside(c, p) in joined)]


@rule("error")
def needed_pin_free(c: Circuit):
    yield from _loose_contacts(c)
    yield from _loose_poles(c)
    yield from _feeds_nobody(c)
    yield from _charges_nothing(c)
    yield from _its_own_ground(c)
    yield from _back_by_others(c)
    yield from _nobody_talks(c)
    yield from _half_a_bus(c)
    yield from _goes_nowhere(c)


def _goes_nowhere(c: Circuit):
    """A line with one contact alone: whoever drew it meant to join it to something. That of a supply, or of a contact, is said by the others."""
    for n in c.whole.values():
        pins = [p for p in n["pins"] if c.pin[p]["function"] not in CATEGORIES and p not in c.goes_through]
        if pins and len({c.rail[p] for p in n["pins"]}) == 1:
            yield found(f"«{n['name']}» has {pins[0]} alone: it joins it to nothing. Join it to what it goes to, or take that line out.",
                        f"«{n['name']}» solo tiene {pins[0]}: no la une a nada. Únela a lo que va, o quita esa línea.", ("net", n["id"]), ("pin", pins[0]), level="warning", always=True)
    free = defaultdict(list)                                        # one name on several plugs is one thing to join: any of them will do
    for p in _free(c):
        if p not in c.told:
            free[owner(p), c.pin[p]["name"], c.pin[p]["function"]].append(p)
    for (x, name, function), pins in free.items():
        en, es = both([c.name(x)])
        to, to_es = {"ground": ("the ground", "la masa"), "power": ("a supply of the voltage that its sheet says", "una alimentación del voltaje que diga su hoja")}.get(function, ("what its sheet says", "lo que diga su hoja"))
        yield found(f"{en} needs its pin «{name}» and it is not joined to anything. Join it to {to}.", f"{es} necesita su patilla «{name}» y no va a ningún sitio. Únela a {to_es}.", *(("pin", p) for p in pins), always=True)


@rule("error")
def pin_in_two_nets(c: Circuit):
    for p, nets in c.on.items():
        if len(nets) > 1:
            names = [c.nets[n]["name"] for n in nets]
            yield found(f"The pin {p} is on {listed(names, 'and')}: that joins them. If they are one line, make them one.",
                        f"La patilla {p} está en {listed(names, 'y')}: eso las une. Si son una sola línea, déjalas en una.",
                        ("pin", p), *(("net", n) for n in nets))


def _inside(c: Circuit, pin: str) -> str:
    """What is one with this pin inside its part: its rail; and of a ground, all those of the part, unless it says which ones it leaves apart."""
    return c.one_ground(pin) if c.pin[pin]["function"] == "ground" and c.kind(pin) not in PASSES else c.rail[pin]


def _without_wires(c: Circuit) -> list:
    """[(a line, the lots of its pins that no wire joins to each other, the greatest at the end)]. In a scheme without wires, none: `not_checkable` says so."""
    if not c.design["wires"]:
        return []
    wires = defaultdict(list)
    for w in c.design["wires"]:
        wires[w["net"]].append(w)
    missing, others = [], Joined()                                  # what any wire joins, also those of other lines, past plugs and strips, and not past a contact
    for w in c.design["wires"]:
        others.join(q if c.kind(q) in CONTACTS else _inside(c, q) for q in (w["from"], w["to"]) if q in c.pin)
    for n in c.whole.values():
        joined = Joined()
        for w in wires[n["id"]]:
            joined.join((_inside(c, w["from"]), _inside(c, w["to"])))
        pieces = defaultdict(list)
        for p in n["pins"]:
            pieces[joined.of(_inside(c, p))].append(p)
        if len(pieces) > 1 and len({others.of(p if c.kind(p) in CONTACTS else _inside(c, p)) for p in n["pins"]}) > 1:
            missing.append((n, sorted(pieces.values(), key=len)))
    return missing


@rule("error")
def wire_off_its_net(c: Circuit):
    on = {(p, n["id"]) for n in c.whole.values() for p in n["pins"]}
    off = [(w, sorted(p for p in (w["from"], w["to"]) if (p, w["net"]) not in on)) for w in c.design["wires"]]
    off = [(w, pins) for w, pins in off if pins]
    light = [("wire", w["id"]) for w, _ in off] + [("pin", p) for _, pins in off for p in pins]
    lots = {n["id"]: ps for n, ps in _without_wires(c)}
    c.seen("amps", *(w["id"] for w, _ in off))
    if len(off) == 1:
        (w, pins), = off
        others = [ps for ps in lots.get(w["net"], ()) if not {w["from"], w["to"]} & set(ps)]
        name, pins, there = c.whole[w["net"]]["name"], ", ".join(pins), others[0] if len(others) == 1 else ()      # where it had to go, if there is only one place
        light += [("pin", p) for p in there]
        to, to_es = (f"to {few(list(there), 2)}, which no wire gets to", f"a {few(list(there), 2)}, a la que no llega ningún hilo") if there else ("to the pin of its line where it had to go", "a la patilla de su línea a la que tenía que ir")
        yield found(f"The wire «{w['id']}» says that it is of «{name}» and goes to {pins}, which is not on that line. Take that end {to}.",
                    f"El hilo «{w['id']}» dice que es de «{name}» y va a {pins}, que no está en esa línea. Lleva ese extremo {to_es}.", *light)
    elif off:
        en, es = some([(f"«{w['id']}», of «{c.whole[w['net']]['name']}», to {', '.join(pins)}", f"«{w['id']}», de «{c.whole[w['net']]['name']}», a {', '.join(pins)}")
                       for w, pins in off])
        yield found(f"{len(off)} wires go to pins that are not on their line: {en}. Take those ends to the pins of their lines where they had to go.", f"{len(off)} hilos van a patillas que no están en su línea: {es}. Lleva esos extremos a las patillas de sus líneas a las que tenían que ir.", *light)


@rule("error")
def net_not_wired(c: Circuit):
    on = {(p, n["id"]) for n in c.whole.values() for p in n["pins"]}
    off = Counter(w["net"] for w in c.design["wires"] if not {(w["from"], w["net"]), (w["to"], w["net"])} <= on)
    missing = [(n, lots[:-1]) for n, lots in _without_wires(c) if len(lots) != 2 or off[n["id"]] != 1]     # of a wire that goes to the pin beside, `wire_off_its_net` says it
    light = [("net", n["id"]) for n, _ in missing] + [("pin", p) for _, lone in missing for ps in lone for p in ps]

    def left_out(lone: list, most: int) -> tuple[str, str]:
        """The pins that no wire joins to the rest; and those that are joined between them, as such."""
        by_one, together = [p for ps in lone if len(ps) == 1 for p in ps], [ps for ps in lone if len(ps) > 1]
        told = [(few(by_one, most),) * 2] * bool(by_one) + [(f"{few(ps, most)}, joined only to each other", f"{few(ps, most)}, unidas solo entre sí") for ps in together]
        return some(told, most)
    if len(missing) == 1:
        (n, lone), = missing
        pins, pins_es = left_out(lone, 6)
        yield found(f"«{n['name']}» is missing wires: none gets from the rest of it to {pins}. Draw the ones that are missing, or take those pins off that line.",
                    f"A «{n['name']}» le faltan hilos: ninguno llega desde los demás a {pins_es}. Dibuja los que faltan, o saca esas patillas de la línea.", *light)
    elif missing:
        en, es = some([(f"of «{n['name']}», to {en}", f"de «{n['name']}», a {es}") for n, lone in missing for en, es in [left_out(lone, 2)]])
        yield found(f"{len(missing)} lines are missing wires. No wire gets from the rest of its line: {en}. Draw the ones that are missing, or take those pins off their lines.",
                    f"A {len(missing)} líneas les faltan hilos. Ninguno llega desde el resto de su línea: {es}. Dibuja los que faltan, o saca esas patillas de sus líneas.", *light)


def _in_another_hole(c: Circuit, traced: list) -> list:
    """`misplaced`, with the contacts that have one of these ends near enough to be taken for theirs, and their own."""
    def cell(at: list) -> tuple:
        return tuple(int(v // NEAR_MM) for v in at)
    round_it = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    reached = {tuple(a + b for a, b in zip(at, step)) for at in {cell(at) for _, at, _ in traced} for step in round_it}
    near = sorted(p for p in (c.pin if traced else ()) if (at := c.place(p)) is not None and cell(at) in reached)      # of two that are as near, the first by its name
    line, own = Joined(), {p for *_, p in traced}                   # the two sides of a fuse or of a contact are two places: a wire on the wrong one goes round it
    for p, rail in c.rail.items() if near else ():
        if c.kind(p) not in (*CONTACTS, "fuse"):
            line.join((rail, p))
    for n in c.whole.values() if near else ():
        line.join(n["pins"])
    return misplaced(traced, {p: c.place(p) for p in {*near, *own}}, {p: line.of(p) for p in {*near, *own}}, near) if near else []


@rule("warning")
def wire_off_its_contact(c: Circuit):
    """What is worked out of a wire is that of its path: if it does not get to its contacts, neither its length nor its resistance is right. And one that
    is drawn on a contact of another line is an error, however near that is of its own: the page draws it there, and who solders by it joins it there."""
    ends = {}
    for w in c.design["wires"]:
        if None not in c.ends[w["id"]]:
            pins, places = zip(*sorted(zip((w["from"], w["to"]), c.ends[w["id"]]), key=lambda x: x[0]))      # the same whichever end it is written from
            ends[w["id"]] = list(zip(ends_at(w["path_mm"], *places), pins, places))
    traced = [(w["id"], at, p) for w in c.design["wires"] if length(w["path_mm"]) for at, p, _ in ends.get(w["id"], ())]
    # Farther than that from every contact it gets to none, and nobody would join it to the least far of them: it is what is said below
    wrong = [x for x in _in_another_hole(c, traced) if x[-1] <= NEAR_MM]
    light = [x for w, p, _, q, _ in wrong for x in (("wire", w), ("pin", p), ("pin", q))]
    if len(wrong) == 1:
        (w, p, own, q, mm), = wrong
        yield found(f"The wire «{w}» is drawn nearer to {q}, of another line, than to its own contact, {p}: {mm:.1f} mm and {own:.1f} mm. Who solders by the drawing joins it there. Take its path to {p}.",
                    f"El hilo «{w}» está dibujado más cerca de {q}, de otra línea, que de su contacto, {p}: a {mm:.1f} mm y a {own:.1f} mm. Quien suelde por el dibujo lo unirá ahí. Lleva su camino a {p}.",
                    *light, level="error")
    elif wrong:
        en, es = some([(f"«{w}», at {q} and not at {p}", f"«{w}», en {q} y no en {p}") for w, p, _, q, _ in wrong])
        yield found(f"{len(wrong)} ends of wires are drawn nearer to a contact of another line than to their own: {en}. Who solders by the drawing joins them there. Take their paths to their contacts.",
                    f"{len(wrong)} extremos de hilos están dibujados más cerca de un contacto de otra línea que del suyo: {es}. Quien suelde por el dibujo los unirá ahí. Lleva sus caminos a sus contactos.",
                    *light, level="error")
    off = [(*max((math.dist(at, there), p) for at, p, there in its), w) for w, its in ends.items() if w not in {x[0] for x in wrong}]
    off = [x for x in off if x[0] > NEAR_MM]
    if not off:
        return
    off.sort(key=lambda a: -a[0])
    en, es = some([(f"«{w}» ends {mm:.0f} mm from {p}", f"«{w}» acaba a {mm:.0f} mm de {p}") for mm, p, w in off])
    several = f"{len(off)} wires do" if len(off) > 1 else "A wire does", f"{len(off)} hilos no llegan" if len(off) > 1 else "Un hilo no llega"
    yield found(f"{several[0]} not get to {'their' if len(off) > 1 else 'its'} contacts: {en}. Its length and its resistance are those of its path, and they are not the real ones. Take {'their paths' if len(off) > 1 else 'its path'} to there. Up to {NEAR_MM:g} mm is taken "
                "as good (assumed).",
                f"{several[1]} a sus contactos: {es}. Su largo y su resistencia son los de su camino, y no son los de verdad. Lleva {'sus caminos' if len(off) > 1 else 'su camino'} hasta ahí. Hasta {NEAR_MM:g} mm se da por bueno (supuesto).",
                *(("wire", w) for *_, w in off))


@rule("warning")
def contact_in_the_air(c: Circuit):
    """The page draws each wire up to its contact: if nothing of its part is there, it ends cut in the air. Only of the contacts that are used."""
    used = defaultdict(lambda: defaultdict(list))                   # part → (connector, way) → its pins in the design
    for p in dict.fromkeys((*(p for n in c.nets.values() for p in n["pins"]), *(w[e] for w in c.design["wires"] for e in ("from", "to")))):
        if c.place(p) is not None:                                  # in its part, it is of a connector
            x, way = p.split(":")
            plug, i = way.rsplit(".", 1)
            used[c.components[x]["part"]][plug, int(i)].append(p)
    off = defaultdict(lambda: (0.0, []))                            # (part, connector) → (how far the farthest one is, their pins)
    for ident, ways in used.items():
        part = c.part[owner(next(iter(ways.values()))[0])]
        far = away(part, list(ways))
        for ((plug, _), pins), mm in zip(ways.items(), far or [math.inf] * len(ways)):
            if mm <= NEAR_MM:
                continue
            if far is None or part["model"] is not None:            # its solid may be there
                c.lack("drawn", *map(owner, pins))
            else:
                most, before = off[ident, plug]
                off[ident, plug] = max(most, mm), before + pins
    if not off:
        return
    en, es = some([(f"{a} ({plug}), {mm:.1f} mm", f"{b} ({plug}), {mm:.1f} mm") for (_, plug), (mm, pins) in sorted(off.items(), key=lambda a: -a[1][0])
                   for a, b in [both([c.name(x) for x in dict.fromkeys(map(owner, pins))])]])
    one = len(off) == 1
    yield found(f"{'A connector is' if one else f'{len(off)} connectors are'} in the air, away from everything that is drawn of {'its part' if one else 'their parts'}: {en}. What is joined there ends "
                f"where there is nothing, and the length of its wires is not the real one. Correct where the connector is, or draw what holds it. Up to {NEAR_MM:g} mm is taken as good (assumed).",
                f"{'Un conector está' if one else f'{len(off)} conectores están'} en el aire, lejos de todo lo que hay dibujado de su pieza: {es}. Lo que va ahí acaba donde no hay nada, y el "
                f"largo de sus hilos no es el de verdad. Corrige dónde está el conector, o dibuja lo que lo sujeta. Hasta {NEAR_MM:g} mm se da por bueno (supuesto).",
                *(("component", x) for _, pins in off.values() for x in dict.fromkeys(map(owner, pins))), *(("pin", p) for _, pins in off.values() for p in pins))


@rule("warning")
def bend_too_tight(c: Circuit):
    tight = [(radius / (TIGHTEST * w["d_mm"]), radius, w) for w in c.design["wires"] if (radius := c.measured[w["id"]]["min_radius_mm"]) is not None
             and over(TIGHTEST * w["d_mm"], radius)]
    if not tight:
        return
    _, radius, w = min(tight, key=lambda a: a[0])
    en = f"«{w['id']}» bends to {radius:g} mm, and with {w['d_mm']:g} mm of outside it should not go under {TIGHTEST * w['d_mm']:g} mm."
    es = f"«{w['id']}» se dobla a {radius:g} mm, y con {w['d_mm']:g} mm de grueso no debería bajar de {TIGHTEST * w['d_mm']:g} mm."
    why = f" It is {TIGHTEST:g} times its outside, what HELUKABEL asks for its SiFF wire when it stays still; that it is measured {OVER:g} outsides to each side is assumed."
    why_es = f" Son {TIGHTEST:g} veces su grueso, lo que HELUKABEL pide para su hilo SiFF cuando no se mueve; que se mida {OVER:g} gruesos a cada lado es supuesto."
    several = len(tight) > 1
    yield found((f"{len(tight)} wires bend too tight. The worst: {en}" if several else f"The wire {en}") + why,
                (f"{len(tight)} hilos se doblan demasiado. El peor: {es}" if several else f"El hilo {es}") + why_es, *(("wire", w["id"]) for _, _, w in tight))


# What a rule has lacked (`Circuit.lack`), by the datum: one line for each one, whatever the parts or the pins it is missing of. {who}, their names; {n}, how many.
LACKS = {
    "supply": ("The voltage that {who} can take is not known, or only in part: whether that of the line is too much, or too little, has not been checked.",
               "No se sabe, o solo en parte, el voltaje que se le puede dar a {who}: no se ha comprobado si el de la línea es demasiado, o se queda corto."),
    "battery_volts": ("The least or the most voltage of {who} is not known, and the one it is called by has been used: full, it gives more.",
                      "No se sabe el voltaje mínimo o el máximo de {who}, y se ha usado el nominal: llena, da más."),
    "max_v": ("Signal pins of which it is not known what voltage they take: {n}, of {who}. Whether what gets to them is too much has not been checked.",
              "Patillas de señal de las que no se sabe cuánto voltaje aguantan: {n}, de {who}. No se ha comprobado si lo que les llega es demasiado."),
    "level_v": ("Outputs of which it is not known what voltage they give: {n}, of {who}. Whether it is too much for what listens to them has not been checked.",
                "Salidas de las que no se sabe qué voltaje dan: {n}, de {who}. No se ha comprobado si es demasiado para lo que las escucha."),
    "neither": ("Signal pins of which it is known neither what voltage they give nor what they take: {n}, of {who}. Whether it is too much, for them or for what listens to them, has not been checked.",
                "Patillas de señal de las que no se sabe ni qué voltaje dan ni cuánto aguantan: {n}, de {who}. No se ha comprobado si es demasiado, para ellas o para lo que las escucha."),
    "gives": ("How much current can be taken from {who}, or through there, is not known: whether it is enough has not been checked.",
              "No se sabe cuánta corriente se puede sacar de {who}, o pasar por ahí: no se ha comprobado si basta."),
    "breaks": ("How much current can be cut with {who} is not known: whether it is enough for that line has not been checked.",
               "No se sabe cuánta corriente se puede cortar con {who}: no se ha comprobado si basta para esa línea."),
    "contact": ("Which of the pins of {who} are joined by its contact is not said, in its part: whether it cuts anything, and what goes through it, has not been checked.",
                "No se dice qué patillas de {who} une su contacto, en su pieza: no se ha comprobado si corta algo, ni lo que pasa por él."),
    "takes": ("The most current of {who} is not known: whether the supply is enough has not been checked. Say it in its settings: the most power, or the most current.",
              "No se sabe la corriente máxima de {who}: no se ha comprobado si la alimentación da para tanto. Dilo en sus ajustes: la potencia máxima, o la corriente máxima."),
    "stops": ("What {who} cuts when it is opened is decided by the power board it goes to, and its part does not say what that is: whether what moves is left with no supply has not been checked. Open it with the wheels off the ground, and look.",
              "Lo que corta {who} al abrirse lo decide la placa de potencia a la que va, y su pieza no dice qué es: no se ha comprobado si lo que se mueve se queda sin alimentación. Ábrela con las ruedas al aire, y mira."),
    "fuse": ("{who} lets through up to twice what some wire after it stands in the open: whether it blows before that wire gets too hot has not been checked. Compare its curve, in its sheet, with that wire, or put a smaller one where that wire begins.",
             "{who} deja pasar hasta el doble de lo que aguanta al aire algún hilo que tiene detrás: no se ha comprobado si salta antes de que ese hilo se caliente demasiado. Compara su curva, la de su hoja, con ese hilo, o pon uno menor donde empieza ese hilo."),
    "lets": ("How much current {who} lets through before cutting is not known: whether the wires that hang from there stand it in a short circuit has not been checked. Look at it in its sheet, and say it in its part.",
             "No se sabe cuánta corriente deja pasar {who} antes de cortar: no se ha podido comprobar si la aguantan en un cortocircuito los hilos que cuelgan de ahí. Míralo en su hoja, y dilo en su pieza."),
    "by_pin": ("What {who} takes by a pin that is not that of its figure, such as that of an encoder or of the logic of a driver, is not known: it has been counted as nothing. Say it in that pin of its part.",
               "No se sabe lo que toma {who} por una patilla que no es la de su cifra, como la de un encoder o la de la lógica de un driver: se ha contado como nada. Dilo en esa patilla de su pieza."),
    "phase": ("The most current by each phase of {who} is not known: neither the wires of the motor nor the motor have been looked at. Say it in its settings: the most current by each phase.",
              "No se sabe la corriente máxima por fase de {who}: no se han mirado ni los hilos del motor ni el motor. Dilo en sus ajustes: la corriente máxima por fase."),
    "phase_peak": ("What {who} gives by each phase is known only for a moment, and the tables of the wires are of a current that does not stop: the wires of the motor have "
                   "not been looked at. Say in its settings what it is told to give by each phase.",
                   "Lo que da {who} por fase se sabe solo para un momento, y las tablas de los hilos son de una corriente que no para: no se han mirado los hilos "
                   "del motor. Di en sus ajustes cuánta se le manda dar por fase."),
    "phase_takes": ("What current {who} takes by each phase is not known: whether its driver may give it too much has not been checked. Look for it in its sheet.",
                    "No se sabe cuánta corriente aguanta {who} por cada fase: no se ha comprobado si su driver le puede dar demasiada. Búscalo en su hoja."),
    "phase_gives": ("What current {who} gives by each phase is not known: whether it can give what it has been told has not been checked.",
                    "No se sabe cuánta corriente da {who} por cada fase: no se ha comprobado si puede dar la que se le ha dicho."),
    "beside": ("What voltage {who} give is not known, or only in part, and one gets by a diode to the line of another one that has none: whether it pushes current into it has not been checked.",
               "No se sabe, o solo en parte, el voltaje que dan {who}, y una llega por un diodo a la línea de otra que no lo tiene: no se ha comprobado si le mete corriente."),
    "role": ("Pins of a bus that do not say which of its lines they are: {n}, of {who}. Whether its lines are crossed or missing, whether two have the same address, and its terminations or its pull-ups, "
             "have not been checked. Write it in their parts.",
             "Patillas de un bus que no dicen cuál de sus líneas son: {n}, de {who}. No se ha comprobado si sus líneas están cruzadas o falta alguna, si hay dos con la misma dirección, ni sus terminaciones o "
             "sus pull-ups. Escríbelo en sus piezas."),
    "pullup": ("The voltage of {who} is that of its pull-ups, and it is not known: whether it is too much for what is on it has not been checked. Look at what supply they go to.",
               "El voltaje de {who} es el de sus resistencias de pull-up, y no se sabe: no se ha comprobado si es demasiado para lo que hay en ella. Mira a qué alimentación van."),
    "cuts": ("With no fuse: {who}. Its part does not say whether it cuts by itself in a short circuit, and it has not been checked. Look for it in its sheet and say so there; if it does not, put a fuse in the plus, beside it.",
             "Sin fusible: {who}. Su pieza no dice si corta por sí sola en un cortocircuito, y no se ha comprobado. Búscalo en su hoja y dilo ahí; si no lo hace, pon un fusible en el positivo, a su lado."),
    "aside": ("What part of the current goes through {who} has not been worked out, for its two ends are joined by another way too: whether it takes it has not been checked.",
              "No se ha averiguado qué parte de la corriente pasa por {who}, porque sus dos extremos están unidos también por otro camino: no se ha comprobado si la aguanta."),
    "asleep": ("What is off while a contact that takes its enable, or its reset, to the ground is closed: {who}. Whether that is what is wanted has not been checked.",
               "Lo que está apagado mientras esté cerrado un contacto que lleva a la masa la patilla que lo enciende: {who}. No se ha comprobado si es lo que se quiere."),
    "enable": ("Whether {who} works with its enable on the ground is not known: with some 0 V turns it on, and with others it turns it off. Look at it in its sheet.",
               "No se sabe si {who} funciona con su patilla de encendido en la masa: en unos, 0 V lo enciende, y en otros lo apaga. Míralo en su hoja."),
    "coil": ("No diode is drawn across the coil of {who}: when it is switched off, a coil gives back a voltage that may damage what drives it, and it has not been checked. Put one, with its stripe to the plus, unless it has it inside.",
             "No hay ningún diodo dibujado entre los dos extremos de la bobina de {who}: al apagarla, una bobina devuelve un voltaje que puede estropear lo que la mueve, y no se ha comprobado. Pon uno, con la raya hacia el positivo, si no lo lleva dentro."),
    "commands": ("Nothing in the design tells {who} what to do: neither the wire of its signal, nor its identifier, nor its speed has been checked against those of the board that does.",
                 "Nada del diseño le dice a {who} qué hacer: no se han comprobado ni el hilo de su señal, ni su identificador, ni su velocidad con los de la placa que lo haga."),
    "i2c_address": ("The address of {who} on the I2C bus is not known: whether two have the same one has not been checked.",
                    "No se sabe la dirección de {who} en el bus I2C: no se ha comprobado si hay dos con la misma."),
    "can_id": ("The CAN identifier of {who} is not said: whether two have the same one has not been checked. Say it in its settings.",
               "No se dice el identificador CAN de {who}: no se ha comprobado si hay dos con el mismo. Dilo en sus ajustes."),
    "drawn": ("Of {who}, nothing is drawn, or only a solid that is not read: whether what is joined there ends in the air has not been looked at. Draw it in its part: its board, or its shapes.",
              "De {who} no hay nada dibujado, o solo un sólido que no se lee: no se ha mirado si lo que va ahí acaba en el aire. Dibújalo en su pieza: su placa, o sus formas."),
    "servo_id": ("The identifier of {who} on the bus is not said: whether two have the same one has not been checked. Say it in its settings.",
                 "No se dice el identificador de {who} en el bus: no se ha comprobado si hay dos con el mismo. Dilo en sus ajustes."),
    "states": ("So many contacts choose between two or more lines, {who}, that not all their positions have been looked at with those of the others: only each one of each, with the others as they are written first.",
               "Hay tantos contactos que eligen entre dos o más líneas, {who}, que no se han mirado todas sus posiciones con las de los demás: solo cada una de cada uno, con los demás como están escritos primero."),
    "together": ("Which of its contacts close together {who}, its part does not say: the first side of each pole has been taken to go with the first side of the others, and so on. If it is not so, what is said of them is not right. Look at it in its sheet, and say it there.",
                 "La pieza de {who} no dice cuáles de sus contactos se cierran juntos: se ha tomado que el primer lado de cada polo va con el primero de los demás, y así con el resto. Si no es así, lo que se dice de ellos no vale. Míralo en su hoja, y dilo ahí."),
    "back": ("By which wires of ground what {who} takes goes back is not known: whether they take it has not been checked. Draw the wires of its minus up to the minus of what feeds it, and say in its part which of its grounds are joined.",
             "Por qué hilos de masa vuelve lo que consume {who} no se sabe: no se ha podido comprobar si lo aguantan. Dibuja los hilos de su negativo hasta el negativo de lo que la alimenta, y di en su pieza cuáles de sus masas están unidas."),
    "rest": ("Which side of {who} is closed with no voltage on its coil its part does not say: whether the emergency stop turns on what hangs from there has not been checked. Look at it in its sheet, and say it in its part.",
             "La pieza de {who} no dice qué lado está cerrado sin voltaje en su bobina: no se ha podido comprobar si la parada de emergencia enciende lo que cuelga de ahí. Míralo en su hoja, y dilo en su pieza."),
    "which_way": ("The emergency stop takes from {who} one of its supplies, and not the others, and its part does not say which one is that of the motor: whether it stops has not been checked. Say in its part what each pin takes.",
                  "La parada de emergencia le quita a {who} una de sus alimentaciones, y no las demás, y su pieza no dice cuál es la del motor: no se ha podido comprobar si para. Di en su pieza cuánto toma cada patilla."),
    "least": ("The least voltage that {who} needs its part does not say, and with the battery low it gets less than the one it is made for: whether it still works then has not been checked. Look for it in its sheet, and say it in its part.",
              "La pieza de {who} no dice el mínimo voltaje que necesita, y con la batería baja le llega menos que el suyo: no se ha podido comprobar si entonces sigue funcionando. Búscalo en su hoja, y dilo en su pieza."),
    "lamp": ("The two pins of {who} that are not of its contact, by what they are called, may be those of its coil or those of a lamp: they have been taken for its coil. If they are of a lamp, the emergency stop does not open that contact, "
             "and what hangs from there goes on. Look at it in its sheet, and call them A1 and A2 in its part if they are of its coil.",
             "Las dos patillas de {who} que no son de su contacto, por cómo se llaman, pueden ser las de su bobina o las de una lámpara: se han tomado por su bobina. Si son de una lámpara, la parada de emergencia no abre ese contacto, "
             "y lo que cuelga de ahí sigue. Míralo en su hoja, y llámalas A1 y A2 en su pieza si son de su bobina."),
    "channels": ("Which contact of {who} each of its pins of command moves its part does not say, and the emergency stop leaves some of them in the air: what it cuts and what it turns on has not been checked. Look at it in its sheet, and write in the design a relay for each one.",
                 "La pieza de {who} no dice qué contacto mueve cada una de sus patillas de mando, y la parada de emergencia deja alguna en el aire: no se ha podido comprobar qué corta ni qué enciende. Míralo en su hoja, y pon en el diseño un relé por cada una."),
    "poles": ("Which pole of {who} is its minus its part does not say: neither its voltage nor whether it is the other way round has been checked. Say it in its part: that pin is a ground.",
              "La pieza de {who} no dice cuál de sus polos es el negativo: no se ha podido comprobar ni su voltaje ni si está al revés. Dilo en su pieza: esa patilla es una masa."),
    "charger_v": ("At what voltage {who} ends the charge is not known: whether it is that of its battery has not been checked, and one of more burns it. Look at it on its label, and say it in its part.",
                  "No se sabe con qué voltaje acaba la carga {who}: no se ha podido comprobar si es el de su batería, y uno de más la quema. Míralo en su etiqueta, y dilo en su pieza."),
    "full_v": ("With what voltage {who} is full is not known: whether its charger is of that battery has not been checked, and one of more burns it. Say it in its part.",
               "No se sabe con qué voltaje está llena {who}: no se ha podido comprobar si su cargador es de esa batería, y uno de más la quema. Dilo en su pieza."),
    "charger_a": ("How much current {who} gives is not known: whether its battery and its wires take it has not been checked. Look at it on its label, and say it in its part.",
                  "No se sabe cuánta corriente da {who}: no se ha podido comprobar si la aguantan su batería y sus hilos. Míralo en su etiqueta, y dilo en su pieza."),
    "charge_a": ("With how much current {who} may be charged is not known: whether its charger gives it too much has not been checked. Look at it in its sheet, and say it in its part.",
                 "No se sabe con cuánta corriente se puede cargar {who}: no se ha podido comprobar si su cargador le mete demasiada. Míralo en su hoja, y dilo en su pieza."),
    # What no rule has compared (`Circuit.unanswered`): a design that is right and has its figures does not get here
    "no_volts": ("Contacts of which it has not been worked out what voltage gets to them, or what they take: {n}, of {who}. Whether it is too much has not been checked: look at whether each one is on its line.",
                 "Contactos de los que no se ha averiguado qué voltaje les llega, o cuánto aguantan: {n}, de {who}. No se ha comprobado si es demasiado: mira si cada uno está en su línea."),
    "no_amps": ("Wires of which it has not been worked out what current goes through them: {n}, of {who}. Whether they are thick enough has not been checked.",
                "Hilos de los que no se ha averiguado qué corriente pasa por ellos: {n}, de {who}. No se ha comprobado si son bastante gruesos."),
    "no_gives": ("What is asked of {who}, or what they give, has not been worked out: whether it is enough has not been checked.",
                 "No se ha averiguado cuánta corriente se le pide a {who}, o cuánta da: no se ha comprobado si basta."),
    "no_phase": ("What current goes by the phases of {who}, or how much they take, has not been worked out: neither the motor nor its driver has been checked.",
                 "No se ha averiguado qué corriente pasa por las fases de {who}, o cuánta aguantan: no se ha comprobado ni el motor ni su driver."),
}
FIGURES = {"supply_min_v": ("its least voltage", "su voltaje mínimo"), "supply_max_v": ("its most voltage", "su voltaje máximo"), "max_a": ("its current", "su corriente"),
           "typical_a": ("what it takes as a rule", "lo que pide normalmente"), "can_termination": ("its CAN termination", "su terminación CAN"), "efficiency": ("its efficiency", "su rendimiento")}
LEANT_ON = {
    "assumed": ("Figures the rules have used that are assumed, and that nobody has published or measured: {n}. What they say, or do not say, is worth as much as those are: {what}.",
                "Cifras supuestas que han usado las reglas, y que nadie ha publicado ni medido: {n}. Lo que dicen, o callan, vale lo que valgan ellas: {what}."),
    "other": ("Figures the rules have used whose document is not of the maker, and that are taken as assumed: {n}. {what}.",
              "Cifras que han usado las reglas cuyo documento no es del fabricante, y que se toman como supuestas: {n}. {what}."),
    "unsaid": ("Figures the rules have used whose source does not say whether it is of the maker: {n}. {what}.",
               "Cifras que han usado las reglas cuya fuente no dice si es del fabricante: {n}. {what}."),
}


def _left_open(c: Circuit) -> dict:
    """What nobody has looked at, when all the rules have: lines with no voltage, lines whose wires close a ring, wires of which it is not known what they take, lines that get lost in a converter."""
    power = [n["id"] for n in c.nets.values() if n["function"] == "power"]
    c.lack("takes", *c.unknown(n for n in power if c.takers(n) and c.fed(n)))
    unfed = [n for n in power if c.takers(n) and c.volts(n) is None]
    c.seen("volts", *(p for n in unfed for p in c.nets[n]["pins"]))
    tangled = [n for n in power if c.wires_of([n]) and c.fed(n) and not c.carried(n)]
    c.seen("amps", *(w["id"] for n in tangled for w in c.wires_of([n])))
    gauges = [w["id"] for w in c.design["wires"] if w["awg"] is None or (not takes(AMPACITY, w["awg"]) and c.whole[w["net"]]["function"] in ("power", "phase"))]
    c.seen("amps", *gauges)
    for nets in c.buses.values():
        pins = [p for p, _ in c.pins_of(nets) if c.kind(p) not in PASSES]
        if len(set(map(owner, pins))) > 1:
            bus = any(c.nets[n]["function"] in ROLES.keys() - {"uart"} for n in nets)     # of a serial port, a pin that says 0 or 1 is either end, by program
            blind = [p for p in pins if c.role[p] is None and c.pin[p]["type"] != "not_connected" and (c.pin[p]["function"] in WITH_ROLE or bus and c.pin[p]["function"] in PLAIN and c.kind(p) in COMPUTERS)]
            named = {c.role[p] for p in pins} & {"a", "b", "d+", "d-"}
            c.lack("role", *blind, *(p for p in pins if c.role[p] in named and named & {"a", "b"} and named & {"d+", "d-"}))
    past = {}                                                       # line → the pin where it gets lost
    for nets in c.buses.values():                                   # a level converter: what gets in by a pin goes out by another, and its part does not say by which one
        ends = {p for p, x in c.pins_of(nets) if c.kind(p) in PASSES and x["function"] in PLAIN and len(c.with_rail[c.rail[p]]) == 1 and p not in c.chosen}
        if any(sum(q in c.on and c.pin[q]["function"] not in CATEGORIES for q in c.pin_of[owner(p)]) > 1 for p in ends) and any(c.nets[n]["function"] in ROLES or c.nets[n]["function"] == "servo" for n in nets):
            past.update({n: sorted(ends)[0] for n in nets})
    pulled = {n for nets in c.buses.values() if _pulled(c, nets)[0] is not None and _pull_ups(c, nets) for n in nets}
    only_said = [n["id"] for n in c.nets.values() if n["voltage_v"] is not None and n["id"] not in pulled and c.given(n["id"])[0] is None and (n["function"] != "power" or c.fed(n["id"]))]
    return {"unfed": unfed, "tangled": tangled, "gauges": gauges, "past": past, "only_said": only_said}


@rule("info")
def not_checkable(c: Circuit, others: tuple = ()):
    """The last one: it says what the others have lacked. `others`: the same design with its contacts that choose in other positions. What is answered in one of them is answered; and a figure that one of
    them lacks is said."""
    here = [_left_open(x) for x in (c, *others)]
    for x in others:
        for datum, who in x.lacking.items():
            c.lacking[datum].update(who)
        for why, used in x.used.items():
            for ident, keys in used.items():
                c.used.setdefault(why, {}).setdefault(ident, {}).update({k: v for k, v in keys.items() if k not in c.used[why][ident]})
        for net, parts in x.blind.items():
            c.blind[net] = list(dict.fromkeys((*c.blind.get(net, ()), *parts)))
        c.guessed = {**x.guessed, **c.guessed}
        for asked, still in x.open.items():
            c.open[asked] = still and c.open.get(asked, True)
    unfed = [n for n in here[0]["unfed"] if all(c.line(n) in set(map(c.line, x["unfed"])) for x in here[1:])]
    tangled, gauges, only_said = (list(dict.fromkeys((*here[0][k], *(c.line(n) for x in here[1:] for n in x[k] if c.line(n) not in set(map(c.line, here[0][k])))))) for k in ("tangled", "gauges", "only_said"))
    past = {n: p for x in reversed(here) for n, p in x["past"].items()}
    if not c.design["wires"] and any(len(n["pins"]) > 1 for n in c.nets.values()):
        yield found("The design has no wires yet: neither their length, their thickness nor where they go has been looked at.",
                    "El diseño aún no tiene hilos: no se ha mirado ni su largo, ni su grueso, ni por dónde van.")
    for question in ("volts", "amps", "gives", "phase"):            # what no rule has answered, for whatever reason: the last word is of the count, and not of the rules
        c.lack(f"no_{question}", *c.unanswered(question))
    twice = [p for p in c.lacking.get("level_v", ()) if p in c.lacking.get("max_v", ())]
    c.lack("neither", *twice)                                       # the two things of one pin, once
    for p in twice:
        del c.lacking["level_v"][p], c.lacking["max_v"][p]
    net_of = {w["id"]: w["net"] for x in (*others, c) for w in x.design["wires"]}      # in one position a wire may have been taken off with what is on it, and not in another one
    for datum, (en, es) in LACKS.items():
        if who := list(c.lacking.get(datum, ())):
            if datum == "pullup":
                (names, names_es), kind = c.called(who), "net"
            else:
                kind = "pin" if datum in ("max_v", "level_v", "neither", "role", "no_volts") else "wire" if datum == "no_amps" else "component"
                names, names_es = c.called(net_of[w] for w in net_of if w in who) if kind == "wire" else both([c.name(x) for x in dict.fromkeys(owner(p) for p in who)])
            yield found(en.format(who=names, n=len(who)), es.format(who=names_es, n=len(who)), *((kind, x) for x in who))
    if past:
        (en, es), (names, names_es) = both([c.name(x) for x in dict.fromkeys(map(owner, past.values()))]), c.called(past)
        yield found(f"{names} go into {en}, whose part does not say by which pin each one comes out: whether they are crossed past it, as a TX with another TX, has not been checked.",
                    f"{names_es} entran en {es}, cuya pieza no dice por qué patilla sale cada una: no se ha comprobado si pasado ese punto están cruzadas, como una TX con otra TX.",
                    *(("net", n) for n in past), *(("component", x) for x in dict.fromkeys(map(owner, past.values()))))
    if c.guessed:
        said, said_es = some([(f"{en}, {ampere(amps)}, or {ampere(whole)} if it is linear", f"{es}, {ampere(amps)}, o {ampere(whole)} si es lineal")
                              for x, (amps, whole) in c.guessed.items() for en, es in [both([c.name(x)])]])
        yield found(f"What these parts take for the voltage they give has been worked out with an efficiency of {EFFICIENCY * 100:g} %, which is assumed: they do not say it, nor whether they are linear, and then as much "
                    f"gets in as goes out. {said}. Say in its part its efficiency, or that it is linear.",
                    f"Lo que piden estas piezas por el voltaje que dan se ha calculado con un rendimiento del {EFFICIENCY * 100:g} %, que es supuesto: su ficha no lo dice, ni si son lineales, y entonces entra tanto "
                    f"como sale. {said_es}. Di en su pieza su rendimiento, o que es lineal.", *(("component", x) for x in c.guessed))
    for why, (en, es) in LEANT_ON.items():
        if used := c.used.get(why):
            what = []
            for keys in used.values():
                (name, name_es), its = both([c.name(x := next(iter(keys.values())))]), {p.partition(":")[2]: c.pin[p]["name"] for p in c.pin_of[x]}
                ones, ones_es = (list(dict.fromkeys(FIGURES[k][i] if k in FIGURES else f"«{its.get(k, k)}»" for k in keys)) for i in (0, 1))
                what.append(tuple(f"{who}, {', '.join(each[:4])}{'…' if len(each) > 4 else ''}" for who, each in ((name, ones), (name_es, ones_es))))
            (said, said_es), parts = some(what), used.keys()
            yield found(en.format(n=sum(map(len, used.values())), what=said), es.format(n=sum(map(len, used.values())), what=said_es),
                        *(("component", x) for x, component in c.components.items() if component["part"] in parts))
    for nets, (en, en2), (es, es2) in (
            (unfed, ("The voltage of", "is not known: it has not been checked against what each one takes."),
             ("No se sabe el voltaje de", ": no se ha comprobado con lo que aguanta cada uno.")),
            (only_said, ("The voltage of", "is only what the design says: that of what gives it is not known."),
             ("El voltaje de", " es solo lo que dice el diseño: no se sabe el de lo que lo da.")),
            (tangled, ("How much current each wire of", "carries has not been worked out: they close a ring, or more than one thing feeds it."),
             ("No se ha calculado cuánta corriente lleva cada hilo de", ": cierran un anillo, o lo alimenta más de una cosa."))):
        if nets:
            names, names_es = c.called(nets)
            yield found(f"{en} {names} {en2}", f"{es} {names_es}{es2}", *(("net", n) for n in nets))
    both_sides = {net: parts for net, parts in c.blind.items() if parts}
    if both_sides:
        who = dict.fromkeys(x for parts in both_sides.values() for x in parts)
        (en, es), (names, names_es) = both([c.name(x) for x in who]), c.called(both_sides)
        yield found(f"How much current goes through {en} is not known: {names} {'is' if len(both_sides) == 1 else 'are'} on both sides, and it lacks the wires that say what hangs from each one.",
                    f"No se sabe cuánta corriente pasa por {es}: {names_es} {'está' if len(both_sides) == 1 else 'están'} a los dos lados, y faltan los hilos que dicen qué cuelga de cada uno.",
                    *(("component", x) for x in who), *(("net", n) for n in both_sides))
    if gauges:
        yield found(f"The gauge of {'one wire' if len(gauges) == 1 else f'{len(gauges)} wires'} is not known, or not how much it takes: neither {'its' if len(gauges) == 1 else 'their'} resistance nor whether {'it is' if len(gauges) == 1 else 'they are'} thick enough has been checked.",
                    f"De {'un hilo' if len(gauges) == 1 else f'{len(gauges)} hilos'} no se sabe el calibre, o cuánto aguanta: no se ha mirado su resistencia ni si {'es bastante grueso' if len(gauges) == 1 else 'son bastante gruesos'}.",
                    *(("wire", w) for w in gauges))
    between = {}
    for w in c.design["wires"]:
        most = takes(AMPACITY, w["awg"]) if c.whole[w["net"]]["function"] in ("power", "phase") else None
        if most and most[1] != w["awg"]:
            between.setdefault((w["awg"], most[1]), []).append(w["id"])
    for (awg, used), wires in between.items():
        yield found(f"What {awg} AWG takes is not in the table: for the {len(wires)} wires of that gauge that carry a supply or a phase, what {used} AWG takes has been used, which is thinner.",
                    f"Lo que aguanta el AWG {awg} no está en la tabla: para los {len(wires)} hilos de ese calibre que llevan alimentación o una fase se ha usado lo del AWG {used}, que es más fino.",
                    *(("wire", w) for w in wires))


# What nobody looks at. First, what may burn, break or not stop: its `danger` says it in one line, and the page has it in sight beside what has been found.
NOT_CHECKED = [
    Text("That the emergency stop is a safe one: what is looked at is which drivers, servos and motors are left with a supply when it is pressed. Not any standard, nor what happens if the contact of a relay sticks or a wire of the stop breaks, nor how long "
         "what moves takes to stop, nor whether it falls when it is left with no supply, nor what a program does when the stop tells it.",
         "Que la parada de emergencia sea segura: lo que se mira es qué drivers, servos y motores se quedan con alimentación al pulsarla. No se mira ninguna norma, ni qué pasa si se queda pegado el contacto de un relé o se rompe un hilo de la parada, ni cuánto "
         "tarda en parar lo que se mueve, ni si se cae al quedarse sin alimentación, ni qué hace un programa cuando la parada le avisa.",
         danger=("The emergency stop: a relay that sticks, a wire of the stop that breaks, or a robot that falls when it is left with no supply.",
                 "La parada de emergencia: un relé que se queda pegado, un hilo de la parada que se rompe, o un robot que se cae al quedarse sin alimentación.")),
    Text("How a battery is charged: of its charger, only the voltage it ends at and its current are compared with those of the battery. Not whether it follows the steps of that chemistry, nor whether each cell gets the same, nor whether it stops by itself; "
         "nor whether anything turns the design off before the battery is empty, which ruins it and may make it burn when it is charged again.",
         "Cómo se carga una batería: de su cargador solo se comparan el voltaje en que acaba y su corriente con los de la batería. No si sigue los pasos de esa química, ni si a cada celda le llega lo mismo, ni si para solo; "
         "ni si algo apaga el diseño antes de que la batería se vacíe, que la estropea y puede hacer que arda al volver a cargarla.",
         danger=("The battery: whether something turns the robot off before it is empty, and whether its charger evens out the cells and stops by itself.",
                 "La batería: si algo apaga el robot antes de que se vacíe, y si su cargador iguala las celdas y para solo.")),
    Text("Whether each fuse blows in time: only what they let through is compared with what the wires of the plus stand in the open, those after each one and that up to it. Not how long it takes, nor the wires of the minus, nor how much current there is in a short circuit.",
         "Si cada fusible salta a tiempo: solo se compara lo que dejan pasar con lo que aguantan al aire los hilos del positivo, los de detrás de cada uno y el que llega hasta él. No cuánto tarda, ni los hilos del negativo, ni cuánta corriente hay en un cortocircuito.",
         danger=("The fuses: how long each one takes to blow, and whether the wires of the minus stand it.",
                 "Los fusibles: cuánto tarda en saltar cada uno, y si los hilos del negativo lo aguantan.")),
    Text(f"How hot the wires, the connectors and the boards get, nor what heat the insulation of each wire takes: the design does not say it. A cautious table is used. {OF_THE_TABLE[0]}",
         f"Cuánto se calientan los hilos, los conectores y las placas, ni cuánto calor aguanta la funda de cada hilo: el diseño no lo dice. Se usa una tabla prudente. {OF_THE_TABLE[1]}",
         danger=("The heat: how hot the wires, the connectors and the boards get.",
                 "El calor: cuánto se calientan los hilos, los conectores y las placas.")),
    Text("How the current is shared out among the ground wires when it has more than one way back, that is, in a ring, and what goes by the plugs and the fuses in them. What has a single way back is looked at, wire by wire, to each of the supplies "
         "that may feed it; and what a battery gives, and what a part takes, against all the wires of its minus together, and what goes by a contact that cuts the ground.",
         "Cómo se reparte la corriente entre los hilos de masa cuando puede volver por más de un camino, o sea, en un anillo, y la que pasa por los enchufes y fusibles que haya en ellos. La que solo tiene un camino de vuelta sí se mira, hilo a "
         "hilo, hasta cada una de las alimentaciones que se la pueden dar; y lo que da una batería, y lo que consume una pieza, contra todos los hilos de su negativo juntos, y lo que pasa por un contacto que corte la masa.",
         danger=("The ground wires that close a ring: how much current goes by each one.",
                 "Los hilos de masa que cierran un anillo: cuánta corriente pasa por cada uno.")),
    Text("Whether each connector takes the current that goes through it, if its part does not say how much; and of one on a signal line, neither its voltage nor its current.",
         "Si cada conector aguanta la corriente que pasa por él, cuando su pieza no dice cuánta; y de uno en una línea de señal, ni su voltaje ni su corriente.",
         danger=("The connectors: whether each one stands its current, if its part does not say how much.",
                 "Los conectores: si cada uno aguanta su corriente, cuando su pieza no dice cuánta.")),
    Text("How much current the signal pins give or take: a relay, a lamp or several inputs on one of them may ask for more than what it gives.",
         "Cuánta corriente dan o aguantan las patillas de señal: un relé, una lámpara o varias entradas en una de ellas pueden pedir más de lo que da.",
         danger=("The signal pins: how much current is asked of each one: a relay or a lamp may break it.",
                 "Las patillas de señal: cuánta corriente se le pide a cada una: un relé o una lámpara la pueden romper.")),
    Text("What the coil of a relay, or any other one, gives back when it is switched off: with no diode across it, it may damage what drives it.",
         "Lo que devuelve la bobina de un relé, o cualquier otra, al apagarla: sin un diodo entre sus dos extremos, puede estropear lo que la mueve.",
         danger=("The coils: what that of a relay gives back when it is switched off: with no diode across it, it may break what drives it.",
                 "Las bobinas: lo que devuelve la de un relé al apagarla: sin un diodo entre sus extremos, puede romper lo que la mueve.")),
    Text("The motors: whether the voltage of their driver suits them, whether each phase is in its place, how much current they take for how long, and what a driver gives beyond what it has been told.",
         "Los motores: si les va bien el voltaje de su driver, si cada fase está en su sitio, cuánta corriente aguantan y cuánto rato, y lo que dé un driver por encima de lo que se le ha dicho.",
         danger=("The motors: how much current they stand, and for how long.",
                 "Los motores: cuánta corriente aguantan, y cuánto rato.")),
    Text("The voltage that is lost along the wires and in the diodes, and what the motors give back when they brake.",
         "El voltaje que se pierde por los hilos y en los diodos, y lo que devuelven los motores al frenar.",
         danger=("Braking: what the motors give back raises the voltage, and may break the boards.",
                 "Al frenar: lo que devuelven los motores sube el voltaje, y puede romper las placas.")),
    Text("With the joints moved, a knee or a hip, nothing is checked: neither whether the wires have enough length, nor whether they rub, nor whether "
         "they bend too much, and a wire that moves needs a wider bend: 12.5 times its thickness, and not 5, says the sheet of a silicone one. All of this is looked at in the posture that is drawn.",
         "Con las articulaciones movidas, una rodilla o una cadera, no se comprueba nada: ni si a los hilos les llega el largo, ni si rozan, ni si se "
         "doblan de más, y un hilo que se mueve pide una curva más ancha: 12,5 veces su grueso, y no 5, dice la hoja de uno de silicona. Todo esto se mira en la postura dibujada.",
         danger=("With the joints moved: whether a wire is pulled, rubs or breaks.",
                 "Con las articulaciones movidas: si un hilo se estira, roza o se rompe.")),
    Text("Whether the wires go through the parts, or through each other: nobody has looked at it.",
         "Si los hilos atraviesan las piezas, o se atraviesan entre ellos: no lo ha mirado nadie."),
    Text("Whether the parts fit in their shells, and whether they run into each other: nobody has looked at it.",
         "Si las piezas caben en sus carcasas, y si chocan entre sí: no lo ha mirado nadie."),
    Text("Whether each connector can be plugged in with the fingers, and in what order.", "Si cada conector se puede enchufar con los dedos, y en qué orden."),
    Text("Whether each wire goes into the contact or the terminal it ends in: each one takes some gauges, and an insulation of some thickness.",
         "Si cada hilo entra en el contacto o en el borne en que acaba: cada uno coge unos calibres, y una funda de cierto grueso."),
    Text("Electrical noise, and whether the signals get there clean at their speed.", "El ruido eléctrico, y si las señales llegan limpias a su velocidad."),
    Text("Whether a driver or a sensor with its enable (EN) on the ground is on: with some 0 V turns it on, and with others it turns it off. Its sheet says it.",
         "Si un driver o un sensor con su patilla de encendido (EN) en la masa está encendido: en unos, 0 V lo enciende, y en otros lo apaga. Lo dice su hoja."),
    Text("Whether a signal is high enough for what listens to it, and what a diode does to it.",
         "Si una señal es bastante alta para lo que la escucha, y lo que le hace un diodo."),
    Text("The terminations of an RS485 bus.", "Las terminaciones de un bus RS485."),
    Text("I2C multiplexers: two devices with the same address, one before it and another one behind an open channel, answer at once.",
         "Los multiplexores I2C: dos aparatos con la misma dirección, uno antes y otro detrás de un canal abierto, contestan a la vez."),
    Text("The software: that each device is set up as the design says.", "El software: que cada aparato esté configurado como dice el diseño."),
]


AS_DRAWN = ("pin_in_two_nets", "wire_off_its_net", "net_not_wired", "wire_off_its_contact", "contact_in_the_air", "bend_too_tight")    # what goes by the drawing, and not by the voltages
REST, MOST_STATES = "rest", 16                                     # the position of a contact that nobody touches; and the states of the contacts that choose that are looked at, one by one
MOST_TURNED, MOST_PLACES = 12, 6                                    # times that what is the other way round is put right, to look at the rest, and places that are tried each time


def _put_right(c: Circuit, parts: dict) -> tuple[Circuit, set, Circuit, dict]:
    """(the design with what is the other way round, in a short circuit or beside another supply put right, and what has been said of it; the parts with a wire taken off, and the lines it was on; the same design with no
    supply taken off the line of another one; the lines that each of those faults is on → what is said of it)."""
    turned, before, off, right, times, whole, faults = defaultdict(list), set(), set(), c, 0, c.design, {}

    def once(places: list) -> tuple:
        """(how much is left wrong with these put right, the design with them so, them)."""
        there = Circuit(tidy(put_right(right.design, {a: b for _, _, swap, _ in places for a, b in swap.items()})), parts, at=c.at)
        return (sum(len(pins) for _, pins, *_ in _turned(there)), sum(map(len, there.unpowered())) + len(there.misread) + sum(1 for _ in bus_lines_crossed(there))), there, places
    while times <= MOST_TURNED:
        code, ones = next(((code, ones) for code, look in FIRST if (ones := look(right))), (None, []))
        if not ones:
            break
        elsewhere = [] if code != "short_circuit" or None in ones[0][2].values() else zip(range(MOST_PLACES), _places(right, ones))
        ways = [places for places in (ones, *([place] for _, place in elsewhere)) if not any(x in before for x, *_ in places) and any(swap for *_, swap, _ in places)]
        if not ways:                                                # what is left is said, and nothing is said of its voltages
            turned[code] += [said for *_, said in ones]
            right.turned = {p for _, pins, *_ in ones for p in pins}
            right.seen("volts", *right.turned)
            break
        was = right
        _, right, ones = min(map(once, ways), key=lambda a: a[0]) if len(ways) > 1 else once(ways[0])
        turned[code] += [said for *_, said in ones]
        for _, pins, swap, said in ones:
            faults.update((n["id"], said) for p in (*pins, *swap) for q in was.on_node(p) for n in was.line_of(q) if n["id"] not in faults)
        before.update(x for x, _, swap, _ in ones if None not in swap.values())
        if code != "supplies_in_parallel":
            whole = tidy(put_right(whole, {a: b for _, _, swap, _ in ones for a, b in swap.items()}))
        for x, _, swap, _ in ones if None in ones[0][2].values() else ():
            off.update((x, *(n["id"] for p in (was.pin_of[x] if was.part[x]["kind"] in CONTACTS else swap) for n in was.line_of(p))))
        times += 1
    right.put_right = turned
    return right, off, c if whole is c.design else right if "supplies_in_parallel" not in turned else Circuit(whole, parts, at=c.at), faults


PIN_SAID = re.compile(r"(?<![\w:])[\w-]+:[^\s:]+")
ONCE_RIGHT = "With that put right:"
# What is put right before the rest is looked at, in this order: (the rule that says it, what looks for it)
FIRST = (("short_circuit", _crossed_cables), ("short_circuit", _beside_another), ("short_circuit", _against_the_next), ("short_circuit", _turned), ("short_circuit", _shorts), ("no_supply", _backwards), ("supplies_in_parallel", _apart), ("bus_lines_crossed", _crossed_buses), ("no_common_ground", _hung))


# Of the errors, those that may burn or break something, or hurt somebody, go before those by which it does not work.
HURTS = tuple(f.__name__ for f in (short_circuit, supplies_in_parallel, supply_out_of_range, breaks_too_much, own_switch_in_parallel, output_against_output, level_too_high, too_much_current))


def first(text: dict) -> Text:
    """What is said of what is out of its place, when there is more: with that put right the rest may well be another thing."""
    return Text(("Do this first: " + text["en"])[:LONGEST], ("Haz esto primero: " + text["es"])[:LONGEST])


def named(c: Circuit, text: dict, left: bool = False, where: tuple | None = None) -> Text:
    """What is said, with the name of each pin beside its code, unless it is there already: `J1.4` says nothing to who has the board in front. Before it, if it is what is left once the rest is
    right (`left`), and where the contacts that choose have to be for it to be so (`where`, in the two languages)."""
    if left or where:
        en, es = (f"With {where[0]}{', and that put right' * left}:", f"Con {where[1]}{', y eso arreglado' * left}:") if where else (ONCE_RIGHT, "Con eso arreglado:")
        text = Text((f"{en} " + text["en"])[:LONGEST], (f"{es} " + text["es"])[:LONGEST])
    def one(said: str):
        def name(m) -> str:
            p = m[0]
            while p and p not in c.pin:                         # and what comes after it: a comma, a point, an ellipsis
                p = p[:-1] if not p[-1].isalnum() else ""
            after = said[m.start() + len(p):]
            if not p or after.startswith((" (", ", «")) or said[:m.start()].endswith("«"):
                return m[0]
            its = c.pin[p]["name"]
            return m[0] if its in (p, p.partition(":")[2], p.rpartition(".")[2]) or f"«{its}»" in said or len(its) > LONGEST_NAME else f"{p} («{its}»){m[0][len(p):]}"
        return PIN_SAID.sub(name, said)
    en, es = one(text["en"]), one(text["es"])
    return Text(en, es) if all(len(x.encode("utf-16-le")) <= 2 * LONGEST for x in (en, es)) else text


def _states(c: Circuit) -> tuple[list, bool]:
    """(where the contacts that choose are in each of the states that are looked at, the first one being that of `c`; whether they are all there are). All of them with each other, if they are not
    too many; and if they are, each position of each one with the others as they are in the first."""
    ways = {x: list(positions(c.made[x])) for x in c.at}
    if math.prod(map(len, ways.values())) <= MOST_STATES:
        return [dict(zip(ways, at)) for at in itertools.product(*ways.values())], True
    return [c.at, *({**c.at, x: at} for x, there in ways.items() for at in there if at != c.at[x])][:MOST_STATES], False


def _minus(c: Circuit, f: dict) -> list:
    """The pins of ground that a finding points at."""
    return [a["id"] for a in f["at"] if a["kind"] == "pin" and c.pin[a["id"]]["function"] == "ground"]


def _looked(design: dict, parts: dict, at: dict | None = None) -> tuple[Circuit, Circuit, list]:
    """(the design, the same with what is the other way round put right, [(the rule, its level, what it says, what it lights up, whether it is what is left once that is right, whether it is of what is
    missing)]) with the contacts that choose where `at` says. All but `not_checkable`."""
    c = Circuit(design, parts, at=at)
    right, off, drawn, faults = _put_right(c, parts)
    first = [id(f) for ones in right.put_right.values() for f in ones]
    rules = [x for x in ALL if x[0] != not_checkable.__name__]
    first_looked = [(code, level, f) for code, level, look in rules if right is not c and code not in AS_DRAWN for f in look(c)]
    already = {f["text"]["en"] for *_, f in first_looked}
    out, renamed, moved = [], right.misread.keys() - c.misread.keys(), {c.node.of(p) for n in off if n in c.nets for p in c.nets[n]["pins"] if p in c.on}
    for code, level, look in rules:
        for f in look(c if code in AS_DRAWN else right):
            level_, lit = f["level"] or level, tuple(dict.fromkeys((a["kind"], c.line(a["id"]) if a["kind"] == "net" else a["id"]) for a in f["at"]))
            left = right is not c and code not in AS_DRAWN and id(f) not in first and level_ != "info" and f["text"]["en"] not in already
            if left and off and code == too_much_current.__name__ and all(kind == "wire" for kind, _ in lit) and all(right.whole[w["net"]]["function"] == "ground" for w in right.design["wires"] if ("wire", w["id"]) in lit):
                continue                                            # by which wires of ground the current goes back is another thing once what has been taken off is where it goes
            if left and code == needed_pin_free.__name__ and any(c.node.of(i) in moved for kind, i in lit if kind == "pin" and i in c.on) and not any(i not in c.on or c.node.of(i) not in moved for i in _minus(c, f)):
                continue                                            # what is left with nobody to feed, or with nobody that feeds it, only because of what has been taken off its line
            if left and ((code in ("supply_on_another_line", "voltage_differs") and (renamed | off) & {right.line(i) for kind, i in lit if kind == "net"}) or off & {owner(i) for kind, i in lit if kind in ("pin", "component")}):
                continue                                            # which name is right goes by the end that is changed; and what has been taken off goes somewhere else
            out.append((code, level_, f["text"], lit, left, f["always"] or code in AS_DRAWN))
    alone = _each_alone(drawn, parts)
    if right is not c or alone:
        drawn_so = {(code, *_whose(f)) for code, _, look in rules if alone and code in NEVER_CAUSED for f in look(drawn)}
        also = [(code, level, f, left) for it, left in alone for code, level, look in rules if code in NEVER_CAUSED for f in look(it)]
        always = Counter(key for key, _ in {((code, *_whose(f)), left) for code, _, f, left in also})
        also = [one for one in also if one[0] not in (needed_pin_free.__name__, no_common_ground.__name__) or (key := (one[0], *_whose(one[2]))) in drawn_so
                or always[key] == len(alone) > 1 and _minus(c, one[2])]      # what hung from the one that is not there is loose only for that; and a minus is loose of itself, whichever of them is there
        right.silent = _as_it_is(c, first_looked, also, len(alone), faults, out)
    return c, right, out


def _skeleton(text: str) -> str:
    """What a text says, whoever it is of and however much: with no names, no figures, and nothing of what comes after."""
    return re.sub(r"\d[\d.]*", "0", re.sub(r"«[^»]*»((, | and )«[^»]*»)*", "«»", text))[:60]


def _whose(f: dict) -> tuple:
    """(what is said, the first thing that it is said of)."""
    return _skeleton(f["text"]["en"]), next((a["id"] for a in f["at"] if a["kind"] != "net"), None)


def _as_it_is(c: Circuit, looked: list, also: list, every: int, faults: dict, out: list) -> list:
    """What is wrong in the design as it is, and is not seen once what comes first is put right: with a supply taken off its line, nobody says that it has no fuse, nor that what opens that line does not stand it. It is added to what there is
    to say (`out`), unless it comes from what has already been said: what goes by the voltage, or by which way round it is, of what is on the lines of that fault or hangs from them; and the rest (`NEVER_CAUSED`), if it is not so with that
    put right, whichever of the supplies is left. `looked`: what the rules say of the design as it is written, and `also`, of the same with each of those supplies alone, and which one it is, with how many of those there are (`every`); `faults`: line → what has been said of it.

    [(the rule, what is not said, that from which it comes)]."""
    said, silent, near, already = defaultdict(list), [], {}, {f["text"]["en"] for *_, f in looked}
    for code, _, text, lit, *_ in out:
        said[code, _skeleton(text["en"])].append([a for a in lit if a[0] != "net"])
    faults, lines = dict(faults), [n for n in c.nets if c.line(n) in faults]
    for n in lines:                                                 # it grows as it is gone through
        for x in dict.fromkeys(owner(p) for p in c.on_node(n)):
            near.setdefault(x, faults[c.line(n)])
            for m in c.given_by(x):
                if c.line(m) not in faults:
                    faults[c.line(m)] = faults[c.line(n)]
                    lines.append(m)
    on = {w["id"]: c.line(w["net"]) for w in c.design["wires"]}
    always = Counter((code, *_whose(f)) for code, _, f, _ in {(code, *_whose(f), left): (code, level, f, left) for code, level, f, left in also}.values())
    for code, level, f, left in (*also, *((*one, None) for one in looked)):
        level, key = f["level"] or level, (code, _skeleton(f["text"]["en"]))
        lit = tuple(dict.fromkeys((a["kind"], c.line(a["id"]) if a["kind"] == "net" else a["id"]) for a in f["at"]))
        who = [a for a in lit if a[0] != "net"]
        if level == "info" or any(not who or other and who[0] in other and other[0] in who for other in said.get(key, ())):
            continue
        cause = next((why for kind, i in lit if (why := near.get(owner(i)) if kind in ("pin", "component") else faults.get(on.get(i, i)))), None)
        if cause and not left:
            silent.append((code, f["text"], cause["text"]))
            continue
        said[key].append(who)
        text, new = f["text"], f["text"]["en"] not in already
        if new and left and always[(code, *_whose(f))] < every:
            level, text, new = "warning", Text(f"If {left[0]} is the one that is left: " + text["en"], f"Si la que queda es {left[1]}: " + text["es"]), False      # it goes by which one is chosen
        out.append((code, level, text, lit, new, f["always"]))
    return silent


# What does not come from two supplies being together
NEVER_CAUSED = ("too_much_current", "breaks_too_much", "no_common_ground", "needed_pin_free")


def _where(c: Circuit, at: dict) -> tuple[str, str]:
    """Where these contacts are, in the two languages: as their parts call it, or by the pins they join."""
    said = []
    for x, here in at.items():
        (en, es), links = both([c.name(x)]), positions(c.made[x])[here]
        if here == REST:
            said.append((f"{en} at rest", f"{es} en reposo"))
        elif isinstance(here, str):
            said.append((f"{en} in «{here}»", f"{es} en «{here}»"))
        else:
            pins = [f"{x}:{p}" for p in next((k for k in links if any(f"{x}:{p}" in c.on for p in k["pins"])), links[0])["pins"]]
            said.append((f"{en} joining {' and '.join(pins[:2])}", f"{es} uniendo {' y '.join(pins[:2])}"))
    return tuple((f"{', '.join(ones[:-1])}{last}" if len(ones) > 1 else "") + ones[-1] for ones, last in (([a for a, _ in said], " and "), ([b for _, b in said], " y ")))


def _in_which(states: list, there: set) -> dict:
    """Of what is so in these states (by their number), and not in all of them: where the contacts it depends on are in the first one of them. It depends on one if, with no other one moved, it changes."""
    number, at = {tuple(s.values()): i for i, s in enumerate(states)}, states[min(there)]
    turns = {x: {s[x] for s in states} for x in at}
    return {x: here for k, (x, here) in enumerate(at.items())
            if any((n := number.get((*key[:k], way, *key[k + 1:]))) is not None and (n in there) != (i in there) for key, i in number.items() for way in turns[x])} or at


def _all_of_them(looked: list, states: list) -> list:
    """What there is to say of all the states: [(the rule, its level, what it says, what it lights up, whether it is what is left once the rest is right, where the contacts have to be for it to be so)]. What is
    so in some of them is said once, and what is missing, only if it is in them all: it is that of the state in which least is."""
    def whom(lit: tuple) -> set:
        return {owner(i) for kind, i in lit if kind in ("pin", "component")} or set(lit)
    out, some_, missing, much = [], {}, defaultdict(dict), ("info", "warning", "error").index
    for i, ones in enumerate(looked):
        for code, level, text, lit, left, always in ones:
            if always:
                missing[code].setdefault(i, []).append((level, text, lit, left, whom(lit)))
                continue
            some_.setdefault((code, lit, text["en"]), {})[i] = level, text, left      # of one thing, what one state says of it and what another one does may be two faults: too much and too little
    for (code, lit, _), there in some_.items():
        level = max((level for level, *_ in there.values()), key=much)
        its = {i for i, (one, *_) in there.items() if one == level}
        _, text, left = there[min(its)]
        if code == short_circuit.__name__ and any(other == code and set(lit) < set(more) and not there.keys() & where.keys() for (other, more, _), where in some_.items()):
            continue                                                # it is the same one, of which another state shows more
        out.append((code, level, text, lit, left, _in_which(states, its) if len(its) < len(states) else {}))
    for code, there in missing.items():
        if len(there) == len(states):
            least = min(there, key=lambda i: (sum(len(who) for *_, who in there[i]), i))
            out += [(code, level, text, lit, left, {}) for level, text, lit, left, who in there[least] if all(any(who & other for *_, other in ones) for ones in there.values())]
    return out


def check(design: dict, parts: dict) -> dict:
    """What is the other way round is said, and the rest is looked at as if it had been put right: what comes only of that is not another fault, with an advice of its own, and what is wrong
    besides is seen. And with each contact that chooses in each of its positions: what is so in one of them is said with which one it is, and what is missing, only if it is in none."""
    parts, design = {ident: tidy_part(p) for ident, p in parts.items()}, tidy(design)
    looked = [_looked(design, parts)]
    c, right, _ = looked[0]
    states, whole = _states(c)
    looked += [_looked(design, parts, at) for at in states[1:]]
    if not whole:
        c.lack("states", *c.at)
    if blind := [x for x, part in c.part.items() if part["kind"] == "battery" and not any(p["function"] == "ground" for p in part["pins"]) and any(p in c.on for p in c.pin_of[x])]:
        right.lack("poles", *blind)
    if several := [x for x in c.at if sum(len(lot) > 1 and any(f"{x}:{p}" in c.on for k in lot for p in k["pins"]) for lot in poles(c.made[x])) > 1 and not any("position" in k for k in c.made[x]["links"])]:
        right.lack("together", *several)
    said, by = defaultdict(lambda: defaultdict(dict)), {code: i for i, code in enumerate(dict.fromkeys((*HURTS, *(code for code, *_ in ALL))))}
    fixes = {f["text"]["en"] for _, there, _ in looked for ones in there.put_right.values() for f in ones}      # what comes out of its place, and the rest is looked at as if it were not
    ones = _all_of_them([out for *_, out in looked], states) if len(looked) > 1 else [(*one[:5], {}) for one in looked[0][2]]
    ones += [(not_checkable.__name__, f["level"] or "info", f["text"], tuple(dict.fromkeys((a["kind"], c.line(a["id"]) if a["kind"] == "net" else a["id"]) for a in f["at"])), False, {})
             for f in not_checkable(right, tuple(r for _, r, _ in looked[1:]))]
    for code, level, text, lit, left, at in sorted(ones, key=lambda one: by[one[0]]):      # the same thing of two stretches of a line is said once
        fix = text["en"] in fixes
        text = text if level == "info" and not at else named(c, text, left, _where(c, at) if at else None)
        said[code][level].setdefault((text["en"], lit), (text, left, fix))
    findings = []
    for code, levels in said.items():
        for level, there in levels.items():
            each = [(text, lit, left, fix) for (_, lit), (text, left, fix) in there.items()]
            if len(each) > MOST_ALIKE:
                rest = each[MOST_ALIKE:]
                each[MOST_ALIKE:] = [(Text(f"And {len(rest)} more like the ones before. Put those right and look again.",
                                           f"Y {len(rest)} más como los de antes. Arregla esos y vuelve a mirar."), dict.fromkeys(a for _, lit, *_ in rest for a in lit), False, False)]
            findings += [({"code": code, "level": level, "text": text, "at": [{"kind": k, "id": i} for k, i in list(lit)[:MOST_LIT]]}, left, fix) for text, lit, left, fix in each]
    findings.sort(key=lambda f: (("error", "warning", "info").index(f[0]["level"]), f[1], not f[2], f[0]["level"] == "warning" and f[0]["code"] == supply_on_another_line.__name__))     # what is wrong first, before what is left once it is right; and the name of a line after any danger
    more = any(f["level"] == "error" and not fix for f, _, fix in findings)
    return {"format": "talos-electronics-check/1", "rules": RULES, "findings": [{**f, "text": first(f["text"])} if fix and f["level"] == "error" and more else f for f, _, fix in findings], "checked": [code for code, _, _ in ALL],
            "not_checked": NOT_CHECKED, "wires": c.measured}
