"""The electrical rules. Each one says what is wrong, what to do about it and what to light up. Nothing here is measured, and a rule that
lacks a figure says so (`not_checkable`): it never takes it for good."""

from __future__ import annotations

import re
from collections import defaultdict

from . import RULES
from .circuit import PASSES, Circuit, Joined, listed
from .harness import TIGHTEST
from .reading import Text

# What a wire takes by its gauge, in amperes (contracts/electronics/README.md says from where): alone and in the open, and what a cautious
# table gives it.
AMPACITY = {8: 73, 10: 55, 12: 41, 14: 32, 16: 22, 18: 16, 20: 11, 22: 7, 24: 3.5, 26: 2.2, 28: 1.4, 30: 0.86}
CAUTIOUS = {8: 44, 10: 33, 12: 25, 14: 19, 16: 13, 18: 9.2, 20: 6.5, 22: 4.5, 24: 3.3}
SHORT_BUS_MM = 500                                                  # up to here a CAN bus works with one end terminated (docs of moteus)
CONTACTS = ("switch", "estop")                                      # their `max_a` is what they break
HANDS_ON = ("fuse", "switch", "estop", "connector")                 # they have nothing inside that needs a ground
SOURCES = ("battery", "regulator", *PASSES)                          # their `max_a` is what they give or let through, not what they take
BUSES = {"CAN": ("canh", "canl"), "I2C": ("sda", "scl"), "USB": ("dp", "dm"), "SPI": ("sck", "mosi", "miso", "cs")}     # the lines of each one
CALLED = {"canh": "CAN_H", "canl": "CAN_L", "dp": "D+", "dm": "D-"}  # the others, in capitals
LONGEST, LONGEST_NAME = 2000, 60                                    # characters of what is said (that of the contract), and of a name in it
MOST_ALIKE, MOST_LIT = 200, 5000                                    # findings of a rule, and things that one lights up: the page does not take more than 10,000
ALL = []


def rule(level: str):
    def keep(look):
        ALL.append((look.__name__, level, look))
        return look
    return keep


def found(en: str, es: str, *at: tuple, level: str | None = None) -> dict:
    """What a rule says. It always fits in the contract, however long and many the names are: this is the only place where it is cut."""
    en, es = (re.sub("«([^»]{%d,})»" % (LONGEST_NAME + 1), lambda m: f"«{m[1][:LONGEST_NAME - 1]}…»", x) for x in (en, es))
    said = re.split("(«[^»]*»)", es)                                # what is between « » is a name: its points stay
    es = "".join(t if t.startswith("«") else re.sub(r"(?<![\w.])(\d+)\.(\d)", r"\1,\2", t) for t in said)
    return {"level": level, "text": Text(*(x if len(x.encode("utf-16-le")) <= 2 * LONGEST else f"{x[:LONGEST // 2 - 1]}…" for x in (en, es))),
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


def gauge_en(awg: int, used: int) -> str:
    return f"{awg} AWG" + ("" if awg == used else f" (not in the table: that of {used})")


def gauge_es(awg: int, used: int) -> str:
    return f"AWG {awg}" + ("" if awg == used else f" (no está en la tabla: el dato del {used})")


def owner(pin: str) -> str:
    return pin.split(":")[0]


def role(c: Circuit, wanted: str):
    """Each bus with pins of this role, and those pins."""
    for nets in c.buses.values():
        pins = [p for p, x in c.pins_of(nets) if x["role"] == wanted]
        if pins:
            yield nets, pins


@rule("error")
def no_common_ground(c: Circuit):
    """The ground goes on through a plug, and so do the lines: two parts share one though it has another name past the plug."""
    def at(pin: str) -> str:                                        # a plug only hands on what it joins; the ground of any other part is all of it one
        return c.rail[pin] if c.kind(pin) in HANDS_ON else owner(pin)
    has = {owner(p) for p, x in c.pin.items() if x["function"] == "ground" and c.kind(p) not in HANDS_ON}
    ground, line, nets = Joined(), Joined(), [n for n in c.whole.values() if n["function"] not in ("ground", "phase")]
    for n in c.whole.values():
        if n["function"] == "ground":
            ground.join(at(p) for p in n["pins"] if c.pin[p]["function"] == "ground" or c.kind(p) in HANDS_ON)
    for n in nets:
        line.join([n["id"], *(c.rail[p] for p in n["pins"])])
    size, near, mixed, on = defaultdict(int), Joined(), defaultdict(set), defaultdict(lambda: defaultdict(list))
    for x in has:
        size[ground.of(x)] += 1
    for n in nets:
        who = {owner(p) for p in n["pins"]} & has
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
            (en, es), (names, names_es) = both([c.name(x) for x in who]), c.called(shared)
            light = (*(("component", x) for x in who), *(("net", n) for n in shared))
            beside = (x for k in {line.of(n): 0 for n in shared} for g in sorted(mixed[k] - set(lone)) for x in members[g] if k in on[x])
            others = []
            for x in beside:
                if x not in others:
                    others.append(x)
                if len(others) == 4:                                # they are not named
                    break
            if not others:
                yield found(f"{en} share {names} and not the ground: without it, neither knows what voltage the other means. Join their GND pins.",
                            f"{es} comparten {names_es} y no la masa: sin ella, ninguno sabe qué voltaje quiere decir el otro. Une sus patillas GND.", *light)
                continue
            rest, rest_es = both([c.name(x) for x in sorted(others)]) if len(others) < 4 else ("the others", "los demás")
            one = len(who) == 1
            yield found(f"{en} {'does' if one else 'do'} not share the ground with {rest}, and they are together on {names}: without it, neither side knows "
                        f"what voltage the other means. Join {'its GND pin' if one else 'their GND pins'} to the ground.",
                        f"{es} no {'comparte' if one else 'comparten'} la masa con {rest_es}, y van juntos en {names_es}: sin ella, ninguno de los dos lados sabe "
                        f"qué voltaje quiere decir el otro. Une {'su patilla' if one else 'sus patillas'} GND a la masa.", *light)


@rule("error")
def output_against_output(c: Circuit):
    for nets in c.buses.values():
        if all(c.nets[n]["function"] in ("phase", "power") for n in nets):
            continue
        outs = [p for p, x in c.pins_of(nets) if x["type"] == "out"]
        if len({owner(p) for p in outs}) > 1:
            en, es = both([c.name(owner(p)) for p in outs])
            tx = all(c.pin[p]["role"] == "tx" for p in outs)
            yield found(f"The outputs of {en} are joined on «{c.nets[nets[0]]['name']}»: when one says 1 and the other 0, they fight and may burn. "
                        + ("The TX of each one goes to the RX of the other." if tx else "Leave only one output on this line."),
                        f"Las salidas de {es} están unidas en «{c.nets[nets[0]]['name']}»: cuando una dice 1 y la otra 0, se pelean y se pueden quemar. "
                        + ("La TX de cada una va a la RX de la otra." if tx else "Deja una sola salida en esta línea."), *(("pin", p) for p in outs))


@rule("error")
def bus_lines_crossed(c: Circuit):
    line = Joined()                                                 # a line goes on through the pins that do not say what they are, those of a plug
    for pins in c.with_rail.values():
        nets = [n for p in pins if c.pin[p]["role"] is None for n in c.on.get(p, ()) if c.nets[n]["function"] not in ("power", "ground")]
        if nets:
            line.join(nets)
    one, crossed = defaultdict(list), defaultdict(list)
    for n in c.nets:
        one[line.of(n)].append(n)
    for nets in one.values():
        for bus, roles in BUSES.items():
            pins = {r: [p for p, x in c.pins_of(nets) if x["role"] == r] for r in roles}
            who = {r: {owner(p) for p in ps} for r, ps in pins.items() if ps}
            if len(who) > 1:
                most = max(len(xs) for xs in who.values())
                kept = [r for r, xs in who.items() if len(xs) == most]
                odd = [r for r in who if r not in kept] or kept     # one against one: nobody knows which of the two is wrong
                crossed[bus, frozenset(x for r in odd for x in who[r])].append((nets, list(who), [p for r in odd for p in pins[r]]))
    for (bus, who), lines in crossed.items():
        en, es = both([c.name(x) for x in sorted(who)])
        joined = [(c.nets[nets[0]]["name"], *([CALLED.get(r, r.upper()) for r in roles])) for nets, roles, _ in lines]
        said, said_es = some([(f"on «{name}», {' with '.join(roles)}", f"en «{name}», {' con '.join(roles)}") for name, *roles in joined])
        yield found(f"The {bus} lines are crossed at {en}: {said}. Each one goes only to its own.",
                    f"Las líneas {bus} están cruzadas en {es}: {said_es}. Cada una va solo con la suya.",
                    *(("pin", p) for _, _, pins in lines for p in pins), *(("net", n) for nets, _, _ in lines for n in nets))


@rule("error")
def uart_not_crossed(c: Circuit):
    for nets, listen in role(c, "rx"):
        if c.nets[nets[0]]["function"] == "uart" and len({owner(p) for p in listen}) > 1 and not any(x["role"] == "tx" for _, x in c.pins_of(nets)):
            en, es = both([c.name(owner(p)) for p in listen])
            yield found(f"On «{c.nets[nets[0]]['name']}» {en} only listen: nobody talks. The TX of each one goes to the RX of the other.",
                        f"En «{c.nets[nets[0]]['name']}» {es} solo escuchan: no habla nadie. La TX de cada una va a la RX de la otra.",
                        *(("pin", p) for p in listen))


def _on_i2c(c: Circuit):
    for nets, pins in role(c, "sda"):
        yield nets, sorted({owner(p) for p in pins})


@rule("error")
def i2c_address_twice(c: Circuit):
    for nets, who in _on_i2c(c):
        at = defaultdict(list)
        for x in who:
            i2c = c.part[x]["electrical"]["i2c"]
            if i2c and i2c["addresses"]:
                at[c.components[x]["settings"].get("i2c_address", i2c["default_address"])].append(x)
        for address, same in at.items():
            if len(same) > 1:
                en, es = both([c.name(x) for x in same])
                yield found(f"{en} have the same address, 0x{address:02X}, on the same I2C bus: they answer at once. Change it in one, or use another bus.",
                            f"{es} tienen la misma dirección, 0x{address:02X}, en el mismo bus I2C: contestan a la vez. Cámbiala en uno, o usa otro bus.",
                            *(("component", x) for x in same), *(("net", n) for n in nets))


@rule("error")
def i2c_no_pullup(c: Circuit):
    for nets, who in _on_i2c(c):
        if not any((c.part[x]["electrical"]["i2c"] or {}).get("pullup_ohm") for x in who):
            yield found(f"«{c.nets[nets[0]]['name']}» has no pull-up resistor that TALOS knows of: an I2C line only gets to 1 through one. "
                        "Put one from SDA and another from SCL to the supply of the bus, 2.2 to 10 kilohms.",
                        f"«{c.nets[nets[0]]['name']}» no tiene ninguna resistencia de pull-up que TALOS conozca: una línea I2C solo llega a 1 por ella. "
                        "Pon una de SDA y otra de SCL a la alimentación del bus, de 2,2 a 10 kiloohmios.", *(("net", n) for n in nets))


@rule("error")
def spi_cs_shared(c: Circuit):
    for nets, pins in role(c, "cs"):
        chosen = [p for p in pins if c.pin[p]["type"] == "in"]
        if len({owner(p) for p in chosen}) > 1:
            en, es = both([c.name(owner(p)) for p in chosen])
            yield found(f"{en} share the chip select «{c.nets[nets[0]]['name']}»: both answer at once. Give each one its own CS line.",
                        f"{es} comparten el chip select «{c.nets[nets[0]]['name']}»: contestan los dos a la vez. Dale a cada uno su línea CS.",
                        *(("pin", p) for p in chosen))


@rule("error")
def spi_no_cs(c: Circuit):
    joined = {c.rail[p] for p, nets in c.on.items() if nets}
    for _, clocks in role(c, "sck"):
        for x in sorted({owner(p) for p in clocks}):
            for p in (f"{x}:{q['id']}" for q in c.part[x]["pins"] if q["role"] == "cs" and q["type"] == "in"):
                if c.rail[p] not in joined:
                    en, es = both([c.name(x)])
                    yield found(f"{en} is on an SPI bus and its CS pin is not joined to anything: nobody can choose it.",
                                f"{es} está en un bus SPI y su patilla CS no va a ningún sitio: nadie puede elegirlo.", ("pin", p))


@rule("error")
def can_termination(c: Circuit):
    for nets, pins in role(c, "canh"):
        who, name = sorted({owner(p) for p in pins}), c.nets[nets[0]]["name"]
        if len(who) < 2:
            continue
        kinds = {x: c.part[x]["electrical"]["can_termination"] for x in who}
        on = [x for x in who if kinds[x] == "fixed" or (kinds[x] == "selectable" and c.components[x]["settings"].get("can_termination") is True)]
        wires = c.wires_of(nets)
        long = sum(c.measured[w["id"]]["length_mm"] for w in wires)
        light = [("net", n) for n in nets] + [("component", x) for x in on]
        if len(on) != 2:
            short = len(on) == 1 and wires and long < SHORT_BUS_MM
            yield found(f"«{name}» has {len(on)} terminations of 120 ohms and it needs two, one at each end"
                        + (f". At {long:.0f} mm it may work with one." if short else ": the signal bounces and messages are lost."),
                        f"«{name}» tiene {len(on)} terminaciones de 120 ohmios y necesita dos, una en cada punta"
                        + (f". Con {long:.0f} mm puede que funcione con una." if short else ": la señal rebota y se pierden mensajes."),
                        *light, level="warning" if short else None)
        near = defaultdict(set)
        for w in wires:
            near[owner(w["from"])].add(owner(w["to"]))
            near[owner(w["to"])].add(owner(w["from"]))
        forks = [x for x, others in near.items() if len(others - {x}) > 2]
        if forks:
            en, es = both([c.name(x) for x in forks])
            yield found(f"«{name}» branches at {en}: a CAN bus goes from one to the next, and long branches make it bounce.",
                        f"«{name}» se ramifica en {es}: un bus CAN va de uno al siguiente, y las ramas largas lo hacen rebotar.",
                        *(("component", x) for x in forks), level="warning")
        for x in on if len(on) == 2 and near and not forks else ():
            if len(near[x] - {x}) != 1:
                en, es = both([c.name(x)])
                yield found(f"The termination of {en} is halfway along «{name}»: the two go at its two ends.",
                            f"La terminación de {es} está a mitad de «{name}»: las dos van en sus dos puntas.", ("component", x), *(("net", n) for n in nets))


@rule("error")
def can_id_twice(c: Circuit):
    for nets, pins in role(c, "canh"):
        at = defaultdict(list)
        for x in sorted({owner(p) for p in pins}):
            if "can_id" in c.components[x]["settings"]:
                at[c.components[x]["settings"]["can_id"]].append(x)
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
        for x in who:
            if "servo_id" in c.components[x]["settings"]:
                at[c.components[x]["settings"]["servo_id"]].append(x)
        for number, same in at.items():
            if len(same) > 1:
                en, es = both([c.name(x) for x in same])
                yield found(f"{en} have the same servo identifier, {number}, on the same bus: both move and both answer at once. Give each one its own.",
                            f"{es} tienen el mismo identificador de servo, {number}, en el mismo bus: se mueven los dos y contestan a la vez. Dale a cada uno el suyo.",
                            *(("component", x) for x in same), *(("net", n) for n in nets))


@rule("error")
def level_too_high(c: Circuit):
    for nets in c.buses.values():
        pins = [(p, x) for p, x in c.pins_of(nets) if x["function"] not in ("ground", "phase")]
        drive = [(x["level_v"], p) for p, x in pins if x["type"] in ("out", "bidir", "open_drain", "power_out") and x["level_v"] is not None]
        for n in nets:                                              # what gets there past a plug or a fuse, or by a pin that is a supply inside its part
            gives, by = c.behind(n) if c.nets[n]["function"] != "power" else c.given(n)
            if gives:
                drive += [(gives[1], p) for p in by]
        said = max(((c.nets[n]["voltage_v"], n) for n in nets if c.nets[n]["voltage_v"] is not None and c.nets[n]["function"] != "ground"), default=None)
        drive.sort(key=lambda a: -a[0])                             # the two that give the most, and are not of the same part
        drive = drive[:1] + [a for a in drive if owner(a[1]) != owner(drive[0][1])][:1]
        for p, x in pins:
            if x["type"] not in ("in", "bidir", "open_drain", "passive") or x["function"] == "power" or x["max_v"] is None:
                continue
            (en2, es2), most = both([c.name(owner(p))]), x["max_v"]
            cure = ("Put a divider, or a level shifter, in between.", "Pon un divisor o un adaptador de niveles.") if x["function"] == "analog" else \
                ("Put a level shifter in between.", "Pon un adaptador de niveles.")
            above = [(v, q) for v, q in drive if owner(q) != owner(p) and v > most + 0.05]
            if above:
                v, q = max(above, key=lambda a: a[0])
                en, es = both([c.name(owner(q))])
                yield found(f"{en} puts {v:g} V on «{x['name']}» of {en2}, which takes up to {most:g} V: it may be damaged. {cure[0]}",
                            f"{es} pone {v:g} V en «{x['name']}» de {es2}, que aguanta hasta {most:g} V: se puede estropear. {cure[1]}", ("pin", p), ("pin", q))
            elif said and said[0] > most + 0.05:
                name = c.nets[said[1]]["name"]
                yield found(f"«{name}» says {said[0]:g} V and gets to «{x['name']}» of {en2}, which takes up to {most:g} V: it may be damaged. {cure[0]}",
                            f"«{name}» dice {said[0]:g} V y llega a «{x['name']}» de {es2}, que aguanta hasta {most:g} V: se puede estropear. {cure[1]}",
                            ("pin", p), ("net", said[1]))


@rule("error")
def supply_out_of_range(c: Circuit):
    for n in c.nets.values():
        volts = c.volts(n["id"])
        if n["function"] != "power" or not volts:
            continue
        for p in n["pins"]:
            x, part = c.pin[p], c.part[owner(p)]
            if c.type[p] != "power_in" or x["function"] == "ground":
                continue
            low, high = part["electrical"]["supply_min_v"]["value"], part["electrical"]["supply_max_v"]["value"]
            if part["kind"] in PASSES or x["max_v"] is not None:
                high = x["max_v"] if high is None or (x["max_v"] is not None and x["max_v"] < high) else high
            gets = f"{volts[0]:g} V" if volts[0] == volts[1] else f"{volts[0]:g} to {volts[1]:g} V"
            gets_es = gets.replace(" to ", " a ")
            (en, es) = both([c.name(owner(p))])
            if high is not None and volts[1] > high + 0.05:
                then, then_es = {"fuse": ("when it blows, the arc may not go out", "al fundirse, el arco puede no apagarse"),
                                 "switch": ("when it opens, the arc may not go out", "al abrirse, el arco puede no apagarse")}.get(
                                     "switch" if part["kind"] in CONTACTS else part["kind"], ("it would burn", "se quemaría"))
                yield found(f"{en} gets {gets} and takes up to {high:g} V: {then}.", f"A {es} le llegan {gets_es} y aguanta hasta {high:g} V: {then_es}.",
                            ("pin", p), ("net", n["id"]))
            elif low is not None and volts[0] < low - 0.05:
                yield found(f"{en} gets {gets} and needs at least {low:g} V: it would go off or not start.",
                            f"A {es} le llegan {gets_es} y necesita al menos {low:g} V: se apagaría o no arrancaría.", ("pin", p), ("net", n["id"]))


@rule("error")
def voltage_differs(c: Circuit):
    for n in c.nets.values():
        said, (gives, by) = n["voltage_v"], c.given(n["id"])
        if said is None or gives is None:
            continue
        low, high = gives
        loose = 0.05 * high if low == high else 0.05                # one figure is taken with 5 % (ours); the range of a battery, as it is
        if low - loose - 1e-9 <= said <= high + loose + 1e-9:
            continue
        gives_en = f"{low:g} V" if low == high else f"{low:g} to {high:g} V"
        light = (("net", n["id"]), *(("pin", p) for p in by))
        if n["function"] == "ground":
            yield found(f"«{n['name']}» is a ground and says {said:g} V: a ground is 0 V.", f"«{n['name']}» es una masa y dice {said:g} V: una masa es 0 V.", *light)
            continue
        en, es = both([c.name(x) for x in dict.fromkeys(owner(p) for p in by)])
        yield found(f"«{n['name']}» says {said:g} V, and what {en} gives is {gives_en}. Write what it gives, or change what feeds it.",
                    f"«{n['name']}» dice {said:g} V, y lo que da {es} es {gives_en.replace(' to ', ' a ')}. Escribe lo que da, o cambia lo que la alimenta.", *light)


@rule("error")
def no_supply(c: Circuit):
    dead, fed = {}, {c.rail[p] for n in c.nets if c.fed(n) for p in c.nets[n]["pins"] if c.type[p] == "power_in"}
    for n in c.nets.values():
        for p in n["pins"]:
            if c.type[p] == "power_in" and c.pin[p]["function"] != "ground" and c.rail[p] not in dead and c.rail[p] not in fed:
                dead[c.rail[p]] = (p, n)
    first = [(p, n) for p, n in dead.values() if not c.feeders(n["id"])]    # what hangs from these is off because of them
    for p, n in first or dead.values():
        en, es = both([c.name(owner(p))])
        yield found(f"{en} is joined to «{n['name']}», which nothing gives voltage to.", f"{es} va a «{n['name']}», a la que nada le da voltaje.",
                    ("pin", p), ("net", n["id"]))


@rule("error")
def supplies_in_parallel(c: Circuit):

    def fed(apart: tuple, passing) -> list:
        """What feeds each line, with those that a part joins as one, unless it is of these kinds, and without the pins that only hand on."""
        one, feed = Joined(), defaultdict(list)
        for pins in c.with_rail.values():
            nets = [n for p in pins for n in c.on.get(p, ()) if c.nets[n]["function"] == "power"]
            if nets and c.kind(pins[0]) not in apart:
                one.join(nets)
        for n in c.nets.values():
            if n["function"] == "power":
                feed[one.of(n["id"])] += [(n["id"], p) for p in c.feeders(n["id"]) if not passing(p)]
        return [givers for givers in feed.values() if len({owner(p) for _, p in givers}) > 1]
    said = set()
    # Past a fuse or a plug it is still the same line; past a switch, not always. And the way out of a distribution is not a way in
    for givers in fed(CONTACTS, c.passes) + fed(PASSES, c.handed.__contains__):
        if said & {n for n, _ in givers}:
            continue
        said |= {n for n, _ in givers}
        en, es = both([c.name(x) for x in sorted({owner(p) for _, p in givers})])
        yield found(f"{en} feed the same line: the one with more voltage pushes current into the other. Leave one, or put a diode in each.",
                    f"{es} alimentan la misma línea: la que tiene más voltaje mete corriente en la otra. Deja una, o pon un diodo en cada una.",
                    *(("pin", p) for _, p in givers), *(("net", n) for n in {n: 0 for n, _ in givers}))


@rule("error")
def too_much_current(c: Circuit):
    for x in c.components:
        if c.part[x]["kind"] in CONTACTS:
            continue                                                # `breaks_too_much` looks at them
        lines, limits, together = c.given_by(x), [], defaultdict(dict)
        for n, pins in lines.items():
            together[c.rail[pins[0]]][n] = pins                     # what is one line inside the part has one limit, though it goes out by several
        for nets in together.values():
            most = [c.pin[p]["max_a"] for pins in nets.values() for p in pins if c.pin[p]["max_a"] is not None]
            if most:
                limits.append((list(nets), max(most)))
        whole = c.part[x]["electrical"]["max_a"]["value"]
        if whole is not None and lines and c.part[x]["kind"] in SOURCES:
            limits.append((list(lines), whole))
        for nets, most in limits:
            amps = sum(c.asked(n) for n in nets)
            if amps > most * 1.001:
                (en, es), (names, names_es) = both([c.name(x)]), c.called(nets)
                yield found(f"What is on {names} may ask for {amps:.1f} A at once and {en} gives {most:g} A. Lower the limits, or change it.",
                            f"Lo que hay en {names_es} puede pedir {amps:.1f} A a la vez y {es} da {most:g} A. Baja los límites, o cámbialo.",
                            ("component", x), *(("net", n) for n in nets))
                break
    over, warm, place = [], [], {w["id"]: i for i, w in enumerate(c.design["wires"])}
    for n in c.nets.values():
        carried = c.carried(n["id"]) if n["function"] == "power" else {}
        for w in c.wires_of([n["id"]]) if carried else ():
            amps, most, careful = carried.get(w["id"], 0), takes(AMPACITY, w["awg"]), takes(CAUTIOUS, w["awg"])
            if most and amps > most[0]:
                over.append((amps / most[0], w, amps, *most))
            elif careful and amps > careful[0]:
                warm.append((amps / careful[0], w, amps, *careful))
    for wires, level, (en, es), (table, table_es), (cure, cure_es) in (
            (over, None, ("may carry more than what they take in the open", "pueden llevar más de lo que aguantan al aire"),
             ("about {} A is what it takes in the open", "al aire aguanta unos {} A"), ("Use a thicker one.", "Pon uno más grueso.")),
            (warm, "warning", ("may get hot: they may carry more than what a cautious table gives", "pueden calentarse: pueden llevar más de lo que da una tabla prudente"),
             ("a cautious table gives it {} A", "una tabla prudente le da {} A"), ("It may get hot. Use a thicker one, or measure it.", "Puede calentarse. Pon uno más grueso, o mídelo."))):
        if not wires:
            continue
        wires.sort(key=lambda a: (-round(a[0], 6), place[a[1]["id"]]))
        lines = [(f"«{w['id']}» may carry {amps:.1f} A and, with {gauge_en(w['awg'], used)}, {table.format(f'{most:g}')}",
                  f"«{w['id']}» puede llevar {amps:.1f} A y, con {gauge_es(w['awg'], used)}, {table_es.format(f'{most:g}')}") for _, w, amps, most, used in wires]
        if len(wires) == 1:
            yield found(f"The wire {lines[0][0]}. {cure}", f"El hilo {lines[0][1]}. {cure_es}", ("wire", wires[0][1]["id"]), level=level)
        else:
            said, said_es = some(lines)
            yield found(f"{len(wires)} wires {en}. The worst first: {said}.", f"{len(wires)} hilos {es}. El peor, primero: {said_es}.",
                        *(("wire", w["id"]) for _, w, *_ in wires), level=level)


@rule("error")
def breaks_too_much(c: Circuit):
    for x, part in c.part.items():
        most = part["electrical"]["max_a"]["value"]
        if part["kind"] not in CONTACTS or most is None:
            continue
        for n in sorted({n for p in part["pins"] if c.type[f"{x}:{p['id']}"] == "power_in" for n in c.on.get(f"{x}:{p['id']}", ())}):
            amps = c.asks(x, n)
            if amps > most * 1.001:
                en, es = both([c.name(x)])
                yield found(f"{en} opens a line that may carry {amps:.1f} A, and its contact breaks up to {most:g} A of direct current: it may weld and not cut. "
                            "Make it open the coil of a contactor, or the input that turns the power board off.",
                            f"{es} abre una línea que puede llevar {amps:.1f} A, y su contacto corta hasta {most:g} A en continua: se puede soldar y no cortar. "
                            "Haz que abra la bobina de un contactor, o la entrada que apaga la placa de potencia.", ("component", x), ("net", n))


@rule("error")
def needed_pin_free(c: Circuit):
    joined = {c.rail[p] for p, nets in c.on.items() if nets}
    taking = {c.rail[p] for p, nets in c.on.items() if nets and c.type[p] == "power_in"}
    for p, x in c.pin.items():
        fed = x["function"] == "power" and x["type"] == "power_in"  # then a pin of the same line that gives does not count
        if x["needed"] and c.rail[p] not in (taking if fed else joined):
            en, es = both([c.name(owner(p))])
            yield found(f"{en} needs its pin «{x['name']}» and it is not joined to anything.", f"{es} necesita su patilla «{x['name']}» y no va a ningún sitio.", ("pin", p))


@rule("error")
def pin_in_two_nets(c: Circuit):
    for p, nets in c.on.items():
        if len(nets) > 1:
            names = [c.nets[n]["name"] for n in nets]
            yield found(f"The pin {p} is on {listed(names, 'and')}: that joins them. If they are one line, make them one.",
                        f"La patilla {p} está en {listed(names, 'y')}: eso las une. Si son una sola línea, déjalas en una.",
                        ("pin", p), *(("net", n) for n in nets))


@rule("error")
def wire_off_its_net(c: Circuit):
    on = {(p, n["id"]) for n in c.whole.values() for p in n["pins"]}
    off = [(w, [p for p in (w["from"], w["to"]) if (p, w["net"]) not in on]) for w in c.design["wires"]]
    off = [(w, pins) for w, pins in off if pins]
    light = [("wire", w["id"]) for w, _ in off] + [("pin", p) for _, pins in off for p in pins]
    if len(off) == 1:
        (w, pins), = off
        name, pins = c.whole[w["net"]]["name"], ", ".join(pins)
        yield found(f"The wire «{w['id']}» says that it is of «{name}» and goes to {pins}, which is not on that line.",
                    f"El hilo «{w['id']}» dice que es de «{name}» y va a {pins}, que no está en esa línea.", *light)
    elif off:
        en, es = some([(f"«{w['id']}», of «{c.whole[w['net']]['name']}», to {', '.join(pins)}", f"«{w['id']}», de «{c.whole[w['net']]['name']}», a {', '.join(pins)}")
                       for w, pins in off])
        yield found(f"{len(off)} wires go to pins that are not on their line: {en}.", f"{len(off)} hilos van a patillas que no están en su línea: {es}.", *light)


@rule("error")
def net_not_wired(c: Circuit):
    if not c.design["wires"]:
        return                                                      # a scheme without wires yet: `not_checkable` says so
    wires = defaultdict(list)
    for w in c.design["wires"]:
        wires[w["net"]].append(w)
    missing = []
    for n in c.whole.values():
        joined = Joined()
        for w in wires[n["id"]]:
            joined.join((c.rail[w["from"]], c.rail[w["to"]]))
        pieces = defaultdict(list)
        for p in n["pins"]:
            pieces[joined.of(c.rail[p])].append(p)
        if len(pieces) > 1:
            lone = [p for ps in sorted(pieces.values(), key=len)[:-1] for p in ps]
            missing.append((n, lone))
    light = [("net", n["id"]) for n, _ in missing] + [("pin", p) for _, lone in missing for p in lone]
    if len(missing) == 1:
        (n, lone), = missing
        pins = few(lone, 6)
        yield found(f"«{n['name']}» is missing wires: none gets to {pins}.", f"A «{n['name']}» le faltan hilos: ninguno llega a {pins}.", *light)
    elif missing:
        en, es = some([(f"«{n['name']}», to {few(lone, 2)}", f"«{n['name']}», a {few(lone, 2)}") for n, lone in missing])
        yield found(f"{len(missing)} lines are missing wires, that would get: {en}.", f"A {len(missing)} líneas les faltan hilos, que llegarían: {es}.", *light)


@rule("warning")
def bend_too_tight(c: Circuit):
    tight = [(radius / (TIGHTEST * w["d_mm"]), radius, w) for w in c.design["wires"] if (radius := c.measured[w["id"]]["min_radius_mm"]) is not None
             and radius < TIGHTEST * w["d_mm"]]
    if not tight:
        return
    _, radius, w = min(tight, key=lambda a: a[0])
    en = f"«{w['id']}» bends to {radius:g} mm, and with {w['d_mm']:g} mm of outside it should not go under {TIGHTEST * w['d_mm']:g} mm."
    es = f"«{w['id']}» se dobla a {radius:g} mm, y con {w['d_mm']:g} mm de grueso no debería bajar de {TIGHTEST * w['d_mm']:g} mm."
    several = len(tight) > 1
    yield found(f"{len(tight)} wires bend too tight. The worst: {en}" if several else f"The wire {en}",
                f"{len(tight)} hilos se doblan demasiado. El peor: {es}" if several else f"El hilo {es}", *(("wire", w["id"]) for _, _, w in tight))


@rule("info")
def not_checkable(c: Circuit):
    if not c.design["wires"] and any(len(n["pins"]) > 1 for n in c.nets.values()):
        yield found("The design has no wires yet: neither their length, their thickness nor where they go has been looked at.",
                    "El diseño aún no tiene hilos: no se ha mirado ni su largo, ni su grueso, ni por dónde van.")
    power, unknown = [n["id"] for n in c.nets.values() if n["function"] == "power"], defaultdict(list)
    for x in c.unknown(n for n in power if c.takers(n) and c.fed(n)):
        unknown[c.components[x]["part"]].append(x)
    for who in unknown.values():
        who = sorted(who)
        name = f"«{c.part[who[0]]['name']}»" if len(who) == 1 else f"{len(who)} «{c.part[who[0]]['name']}»"
        yield found(f"It is not known how much current {name} may take: whether the supply is enough has not been checked. "
                    "Say it in its settings (`max_power_w` or `max_a`).",
                    f"No se sabe cuánta corriente {'puede' if len(who) == 1 else 'pueden'} pedir {name}: no se ha comprobado si la alimentación da para tanto. "
                    "Dilo en sus ajustes (`max_power_w` o `max_a`).", *(("component", x) for x in who))
    blind = {x: [n for n, pins in c.given_by(x).items() if c.takers(n) and c.part[x]["kind"] not in SOURCES
                 and all(c.pin[p]["max_a"] is None for p in pins)] for x in c.components}
    blind = {x: nets for x, nets in blind.items() if nets}
    if blind:
        en, es = some([(f"{en} on {on}", f"{es} en {on_es}") for x, nets in blind.items() for (en, es), (on, on_es) in [(both([c.name(x)]), c.called(nets))]])
        yield found(f"How much current is given by {en} is not published: whether it is enough has not been checked.",
                    f"No está publicado cuánta corriente da {es}: no se ha comprobado si basta.",
                    *(("component", x) for x in blind), *(("net", n) for nets in blind.values() for n in nets))
    for x, part in c.part.items():
        if part["kind"] in CONTACTS and part["electrical"]["max_a"]["value"] is None and any(c.on.get(f"{x}:{p['id']}") for p in part["pins"]):
            en, es = both([c.name(x)])
            yield found(f"How much current {en} breaks is not known: whether it can cut its line has not been checked.",
                        f"No se sabe cuánta corriente corta {es}: no se ha comprobado si puede cortar su línea.", ("component", x))
    unfed = [n for n in power if c.takers(n) and c.volts(n) is None]
    only_said = [n["id"] for n in c.nets.values() if n["voltage_v"] is not None and c.given(n["id"])[0] is None and (n["function"] != "power" or c.fed(n["id"]))]
    tangled = [n for n in power if c.wires_of([n]) and c.fed(n) and not c.carried(n)]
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
    for net, parts in c.blind.items():
        if parts:
            en, es = both([c.name(x) for x in parts])
            yield found(f"How much current goes through {en} is not known: «{c.nets[net]['name']}» is on both sides, and it lacks the wires that say what hangs from each one.",
                        f"No se sabe cuánta corriente pasa por {es}: «{c.nets[net]['name']}» está a los dos lados, y le faltan los hilos que dicen qué cuelga de cada uno.",
                        *(("component", x) for x in parts), ("net", net))
    for _, pins in role(c, "canh"):
        who = sorted({owner(p) for p in pins})
        blind = [x for x in who if c.part[x]["kind"] == "foc_driver" and "can_id" not in c.components[x]["settings"]]
        blind += [x for x in who if c.part[x]["electrical"]["can_termination"] == "selectable" and "can_termination" not in c.components[x]["settings"]]
        if blind:
            en, es = both([c.name(x) for x in blind])
            yield found(f"{en}: its CAN identifier, or whether its termination is on, is not said.", f"{es}: no se dice su identificador CAN, o si su terminación está puesta.",
                        *(("component", x) for x in blind))
    for _, who in _on_a_servo_bus(c):
        servos = [x for x in who if c.part[x]["kind"] == "servo_bus" or "servo_id" in c.components[x]["settings"]]
        blind = [x for x in servos if "servo_id" not in c.components[x]["settings"]]
        if blind and len(servos) > 1:
            en, es = both([c.name(x) for x in blind])
            yield found(f"The identifier of {en} on its bus is not said: whether two have the same one has not been checked. Say it in the settings (`servo_id`).",
                        f"No se dice el identificador de {es} en su bus: no se ha comprobado si hay dos con el mismo. Dilo en los ajustes (`servo_id`).",
                        *(("component", x) for x in blind))
    gauges = [w["id"] for w in c.design["wires"] if w["awg"] is None or (not takes(AMPACITY, w["awg"]) and c.whole[w["net"]]["function"] == "power")]
    if gauges:
        yield found(f"The gauge of {len(gauges)} wires is not known, or not how much it takes: neither their resistance nor whether they are thick enough has been checked.",
                    f"De {len(gauges)} hilos no se sabe el calibre, o cuánto aguanta: no se ha mirado su resistencia ni si son bastante gruesos.",
                    *(("wire", w) for w in gauges))
    between = {}
    for w in c.design["wires"]:
        most = takes(AMPACITY, w["awg"]) if c.whole[w["net"]]["function"] == "power" else None
        if most and most[1] != w["awg"]:
            between.setdefault((w["awg"], most[1]), []).append(w["id"])
    for (awg, used), wires in between.items():
        yield found(f"What {awg} AWG takes is not in the table: for the {len(wires)} supply wires of that gauge, what {used} AWG takes has been used, which is thinner.",
                    f"Lo que aguanta el AWG {awg} no está en la tabla: para los {len(wires)} hilos de alimentación de ese calibre se ha usado lo del AWG {used}, que es más fino.",
                    *(("wire", w) for w in wires))


NOT_CHECKED = [
    Text("Whether the wires go through the parts, or through each other: nobody has looked at it.",
         "Si los hilos atraviesan las piezas, o se atraviesan entre ellos: no lo ha mirado nadie."),
    Text("With the joints moved, a knee or a hip, nothing is checked: neither whether the wires have enough length, nor whether they rub, nor whether "
         "they bend too much, and a wire that moves needs a wider bend. All of this is looked at in the posture that is drawn.",
         "Con las articulaciones movidas, una rodilla o una cadera, no se comprueba nada: ni si a los hilos les llega el largo, ni si rozan, ni si se "
         "doblan de más, y un hilo que se mueve pide una curva más ancha. Todo esto se mira en la postura dibujada."),
    Text("Whether each connector can be plugged in with the fingers, and in what order.", "Si cada conector se puede enchufar con los dedos, y en qué orden."),
    Text("Whether each connector takes the current that goes through it.", "Si cada conector aguanta la corriente que pasa por él."),
    Text("That the emergency stop is a safe one: no standard has been checked, nor what happens if the board it turns off fails.",
         "Que la parada de emergencia sea segura: no se ha comprobado ninguna norma, ni qué pasa si falla la placa que apaga."),
    Text("How hot the wires, the connectors and the boards get.", "Cuánto se calientan los hilos, los conectores y las placas."),
    Text("Whether each fuse blows before the wires after it are damaged, and how much current there is in a short circuit.",
         "Si cada fusible salta antes de que se estropeen los hilos que tiene detrás, y cuánta corriente hay en un cortocircuito."),
    Text("Electrical noise, and whether the signals get there clean at their speed.", "El ruido eléctrico, y si las señales llegan limpias a su velocidad."),
    Text("The voltage that is lost along the wires, and what the motors give back when they brake.",
         "El voltaje que se pierde por los hilos, y lo que devuelven los motores al frenar."),
    Text("The current of the ground wires: only that of the supply ones is added up.", "La corriente de los hilos de masa: solo se suma la de los de alimentación."),
    Text("The software: that each device is set up as the design says.", "El software: que cada aparato esté configurado como dice el diseño."),
]


def check(design: dict, parts: dict) -> dict:
    c, findings = Circuit(design, parts), []
    for code, level, look in ALL:
        said = defaultdict(dict)
        for f in look(c):                                           # the same thing of two stretches of a line is said once
            at = tuple(dict.fromkeys((a["kind"], c.line(a["id"]) if a["kind"] == "net" else a["id"]) for a in f["at"]))
            said[f["level"] or level].setdefault((f["text"]["en"], at), f["text"])
        for level, ones in said.items():
            each = [(text, at) for (_, at), text in ones.items()]
            if len(each) > MOST_ALIKE:
                rest = each[MOST_ALIKE:]
                each[MOST_ALIKE:] = [(Text(f"And {len(rest)} more like the ones before. Put those right and look again.",
                                           f"Y {len(rest)} más como los de antes. Arregla esos y vuelve a mirar."), dict.fromkeys(a for _, at in rest for a in at))]
            findings += [{"code": code, "level": level, "text": text, "at": [{"kind": k, "id": i} for k, i in list(at)[:MOST_LIT]]} for text, at in each]
    findings.sort(key=lambda f: ("error", "warning", "info").index(f["level"]))
    return {"format": "talos-electronics-check/1", "rules": RULES, "findings": findings, "checked": [code for code, _, _ in ALL],
            "not_checked": NOT_CHECKED, "wires": c.measured}
