"""The electrical rules. Each one says what is wrong, what to do about it and what to light up. Nothing here is measured, and a rule that
lacks a figure says so (`not_checkable`): it never takes it for good."""

from __future__ import annotations

import re
from collections import defaultdict

from . import RULES
from .circuit import PASSES, Circuit
from .harness import TIGHTEST, measure
from .reading import Text

# What a wire takes by its gauge, in amperes (contracts/electronics/README.md says from where): alone and in the open, and what a cautious
# table gives it.
AMPACITY = {8: 73, 10: 55, 12: 41, 14: 32, 16: 22, 18: 16, 20: 11, 22: 7, 24: 3.5, 26: 2.2, 28: 1.4, 30: 0.86}
CAUTIOUS = {8: 44, 10: 33, 12: 25, 14: 19, 16: 13, 18: 9.2, 20: 6.5, 22: 4.5, 24: 3.3}
SHORT_BUS_MM = 500                                                  # up to here a CAN bus works with one end terminated (docs of moteus)
CONTACTS = ("switch", "estop")                                      # their `max_a` is what they break
SOURCES = ("battery", "regulator", *PASSES)                          # their `max_a` is what they give or let through, not what they take
BUSES = {"CAN": ("canh", "canl"), "I2C": ("sda", "scl"), "USB": ("dp", "dm"), "SPI": ("sck", "mosi", "miso", "cs")}     # the lines of each one
CALLED = {"canh": "CAN_H", "canl": "CAN_L", "dp": "D+", "dm": "D-"}  # the others, in capitals
ALL = []


def rule(level: str):
    def keep(look):
        ALL.append((look.__name__, level, look))
        return look
    return keep


def found(en: str, es: str, *at: tuple, level: str | None = None) -> dict:
    said = re.split("(«[^»]*»)", es)                                # what is between « » is a name: its points stay
    es = "".join(t if t.startswith("«") else re.sub(r"(?<![\w.])(\d+)\.(\d)", r"\1,\2", t) for t in said)
    return {"level": level, "text": Text(en, es), "at": [{"kind": k, "id": i} for k, i in at]}


def both(names: list) -> tuple[str, str]:
    """The names of some components, in the two languages: «a», «b» and «c»."""
    def listed(k, last):
        quoted = [f"«{n[k]}»" for n in names]
        return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + f" {last} {quoted[-1]}"
    return listed("en", "and"), listed("es", "y")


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
    from .circuit import Joined
    ground, has = Joined(), {owner(p) for p, x in c.pin.items() if x["function"] == "ground"}
    for n in c.nets.values():
        joined = {owner(p) for p in n["pins"] if c.pin[p]["function"] == "ground"}
        if joined:
            ground.join(sorted(joined))
    size, near, mixed = defaultdict(int), Joined(), []
    for x in has:
        size[ground.of(x)] += 1
    for n in c.nets.values():
        groups = {ground.of(x) for x in {owner(p) for p in n["pins"]} & has} if n["function"] not in ("ground", "phase") else ()
        if len(groups) > 1:
            near.join(sorted(groups))
            mixed.append((n, groups))
    for some in {near.of(g): 0 for _, groups in mixed for g in sorted(groups)}:
        lines = [(n, groups) for n, groups in mixed if near.of(min(groups)) == some]
        there = {g for _, groups in lines for g in groups}
        most = max(size[g] for g in there)
        main = [g for g in there if size[g] == most]                # the one that is missing is not in the biggest ground; if none is, all are said
        for lone in [there] if len(main) > 1 else [{g} for g in sorted(there - set(main))]:
            shared = [n for n, groups in lines if groups & lone]
            on = sorted({owner(p) for n in shared for p in n["pins"]} & has)
            who, others = [x for x in on if ground.of(x) in lone], [x for x in on if ground.of(x) not in lone]
            (en, es), names = both([c.name(x) for x in who]), ", ".join(f"«{n['name']}»" for n in shared)
            light = (*(("component", x) for x in who), *(("net", n["id"]) for n in shared))
            if not others:
                yield found(f"{en} share {names} and not the ground: without it, neither knows what voltage the other means. Join their GND pins.",
                            f"{es} comparten {names} y no la masa: sin ella, ninguno sabe qué voltaje quiere decir el otro. Une sus patillas GND.", *light)
                continue
            rest, rest_es = both([c.name(x) for x in others]) if len(others) < 4 else ("the others", "los demás")
            one = len(who) == 1
            yield found(f"{en} {'does' if one else 'do'} not share the ground with {rest}, and they are together on {names}: without it, neither side knows "
                        f"what voltage the other means. Join {'its GND pin' if one else 'their GND pins'} to the ground.",
                        f"{es} no {'comparte' if one else 'comparten'} la masa con {rest_es}, y van juntos en {names}: sin ella, ninguno de los dos lados sabe "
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
    from .circuit import Joined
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
        said = ", ".join(f"on «{name}», {' with '.join(roles)}" for name, *roles in joined)
        said_es = ", ".join(f"en «{name}», {' con '.join(roles)}" for name, *roles in joined)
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
    for _, clocks in role(c, "sck"):
        for x in sorted({owner(p) for p in clocks}):
            for p in (f"{x}:{q['id']}" for q in c.part[x]["pins"] if q["role"] == "cs" and q["type"] == "in"):
                if not any(c.on.get(q) for q in c.with_rail[c.rail[p]]):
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
        long = sum(measure(w)["length_mm"] for w in wires)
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
        drive = [(p, x["level_v"]) for p, x in pins if x["type"] in ("out", "bidir", "open_drain", "power_out") and x["level_v"] is not None]
        for p, x in pins:
            above = [(q, v) for q, v in drive if owner(q) != owner(p) and x["max_v"] is not None and v > x["max_v"] + 0.05]
            if above and x["type"] in ("in", "bidir", "open_drain", "passive") and x["function"] != "power":
                q, v = max(above, key=lambda a: a[1])
                (en, es), (en2, es2) = both([c.name(owner(q))]), both([c.name(owner(p))])
                yield found(f"{en} puts {v:g} V on «{x['name']}» of {en2}, which takes up to {x['max_v']:g} V: it may be damaged. Put a level shifter in between.",
                            f"{es} pone {v:g} V en «{x['name']}» de {es2}, que aguanta hasta {x['max_v']:g} V: se puede estropear. Pon un adaptador de niveles.",
                            ("pin", p), ("pin", q))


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
    dead = {}
    for n in c.nets.values():
        for p in n["pins"]:
            if c.type[p] == "power_in" and c.pin[p]["function"] != "ground" and c.rail[p] not in dead \
                    and not any(c.fed(m) for q in c.with_rail[c.rail[p]] if c.type[q] == "power_in" for m in c.on.get(q, ())):
                dead[c.rail[p]] = (p, n)
    first = [(p, n) for p, n in dead.values() if not c.feeders(n["id"])]    # what hangs from these is off because of them
    for p, n in first or dead.values():
        en, es = both([c.name(owner(p))])
        yield found(f"{en} is joined to «{n['name']}», which nothing gives voltage to.", f"{es} va a «{n['name']}», a la que nada le da voltaje.",
                    ("pin", p), ("net", n["id"]))


@rule("error")
def supplies_in_parallel(c: Circuit):
    from .circuit import Joined
    one = Joined()                                                  # lines that are the same one through a part that is not a fuse or a switch
    for pins in c.with_rail.values():
        nets = [n for p in pins for n in c.on.get(p, ()) if c.nets[n]["function"] == "power"]
        if nets and c.kind(pins[0]) not in PASSES:
            one.join(nets)
    feed = defaultdict(list)
    for n in c.nets.values():
        if n["function"] == "power":
            feed[one.of(n["id"])] += [(n["id"], p) for p in c.feeders(n["id"]) if p not in c.handed]
    for givers in feed.values():
        if len({owner(p) for _, p in givers}) > 1:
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
            amps = sum(c.asked(n)[0] for n in nets)
            if amps > most * 1.001:
                (en, es), names = both([c.name(x)]), ", ".join(f"«{c.nets[n]['name']}»" for n in nets)
                yield found(f"What is on {names} may ask for {amps:.1f} A at once and {en} gives {most:g} A. Lower the limits, or change it.",
                            f"Lo que hay en {names} puede pedir {amps:.1f} A a la vez y {es} da {most:g} A. Baja los límites, o cámbialo.",
                            ("component", x), *(("net", n) for n in nets))
                break
    for n in c.nets.values():
        if n["function"] != "power":
            continue
        carried = c.carried(n["id"])
        for w in c.wires_of([n["id"]]):
            most, careful, amps = AMPACITY.get(w["awg"]), CAUTIOUS.get(w["awg"]), carried.get(w["id"], 0)
            if careful is not None and careful < amps <= most:
                yield found(f"The wire «{w['id']}» may carry {amps:.1f} A, and a cautious table gives {careful:g} A to {w['awg']} AWG: it may get hot. Use a thicker one, or measure it.",
                            f"El hilo «{w['id']}» puede llevar {amps:.1f} A, y una tabla prudente le da {careful:g} A al AWG {w['awg']}: puede calentarse. Pon uno más grueso, o mídelo.",
                            ("wire", w["id"]), level="warning")
            if most is not None and amps > most:
                yield found(f"The wire «{w['id']}» may carry {carried[w['id']]:.1f} A and, with {w['awg']} AWG, about {most:g} A is what it takes in the open. Use a thicker one.",
                            f"El hilo «{w['id']}» puede llevar {carried[w['id']]:.1f} A y, con AWG {w['awg']}, al aire aguanta unos {most:g} A. Pon uno más grueso.",
                            ("wire", w["id"]))


@rule("error")
def breaks_too_much(c: Circuit):
    for x, part in c.part.items():
        most = part["electrical"]["max_a"]["value"]
        if part["kind"] not in CONTACTS or most is None:
            continue
        for n in sorted({n for p in part["pins"] if c.type[f"{x}:{p['id']}"] == "power_in" for n in c.on.get(f"{x}:{p['id']}", ())}):
            amps = c.asks(x, n)[0]
            if amps > most * 1.001:
                en, es = both([c.name(x)])
                yield found(f"{en} opens a line that may carry {amps:.1f} A, and its contact breaks up to {most:g} A of direct current: it may weld and not cut. "
                            "Make it open the coil of a contactor, or the input that turns the power board off.",
                            f"{es} abre una línea que puede llevar {amps:.1f} A, y su contacto corta hasta {most:g} A en continua: se puede soldar y no cortar. "
                            "Haz que abra la bobina de un contactor, o la entrada que apaga la placa de potencia.", ("component", x), ("net", n))


@rule("error")
def needed_pin_free(c: Circuit):
    for p, x in c.pin.items():
        fed = x["function"] == "power" and x["type"] == "power_in"  # then a pin of the same line that gives does not count
        if x["needed"] and not any(c.on.get(q) and (not fed or c.type[q] == "power_in") for q in c.with_rail[c.rail[p]]):
            en, es = both([c.name(owner(p))])
            yield found(f"{en} needs its pin «{x['name']}» and it is not joined to anything.", f"{es} necesita su patilla «{x['name']}» y no va a ningún sitio.", ("pin", p))


@rule("error")
def pin_in_two_nets(c: Circuit):
    for p, nets in c.on.items():
        if len(nets) > 1:
            names = " and ".join(f"«{c.nets[n]['name']}»" for n in nets)
            yield found(f"The pin {p} is on {names}: that joins them. If they are one line, make them one.",
                        f"La patilla {p} está en {names.replace(' and ', ' y ')}: eso las une. Si son una sola línea, déjalas en una.",
                        ("pin", p), *(("net", n) for n in nets))


@rule("error")
def wire_off_its_net(c: Circuit):
    for w in c.design["wires"]:
        off = [p for p in (w["from"], w["to"]) if p not in c.nets[w["net"]]["pins"]]
        if off:
            name, pins = c.nets[w["net"]]["name"], ", ".join(off)
            yield found(f"The wire «{w['id']}» says that it is of «{name}» and goes to {pins}, which is not on that line.",
                        f"El hilo «{w['id']}» dice que es de «{name}» y va a {pins}, que no está en esa línea.", ("wire", w["id"]), *(("pin", p) for p in off))


@rule("error")
def net_not_wired(c: Circuit):
    from .circuit import Joined
    if not c.design["wires"]:
        return                                                      # a scheme without wires yet: `not_checkable` says so
    for n in c.nets.values():
        joined = Joined()
        for w in c.wires_of([n["id"]]):
            joined.join((c.rail[w["from"]], c.rail[w["to"]]))
        pieces = defaultdict(list)
        for p in n["pins"]:
            pieces[joined.of(c.rail[p])].append(p)
        if len(pieces) > 1:
            lone = [p for ps in sorted(pieces.values(), key=len)[:-1] for p in ps]
            pins = ", ".join(lone[:6]) + ("…" if len(lone) > 6 else "")
            yield found(f"«{n['name']}» is missing wires: none gets to {pins}.", f"A «{n['name']}» le faltan hilos: ninguno llega a {pins}.",
                        ("net", n["id"]), *(("pin", p) for p in lone))


@rule("warning")
def bend_too_tight(c: Circuit):
    for w in c.design["wires"]:
        radius = measure(w)["min_radius_mm"]
        if radius is not None and radius < TIGHTEST * w["d_mm"]:
            yield found(f"The wire «{w['id']}» bends to {radius:g} mm, and with {w['d_mm']:g} mm of outside it should not go under {TIGHTEST * w['d_mm']:g} mm.",
                        f"El hilo «{w['id']}» se dobla a {radius:g} mm, y con {w['d_mm']:g} mm de grueso no debería bajar de {TIGHTEST * w['d_mm']:g} mm.",
                        ("wire", w["id"]))


@rule("info")
def not_checkable(c: Circuit):
    if not c.design["wires"] and any(len(n["pins"]) > 1 for n in c.nets.values()):
        yield found("The design has no wires yet: neither their length, their thickness nor where they go has been looked at.",
                    "El diseño aún no tiene hilos: no se ha mirado ni su largo, ni su grueso, ni por dónde van.")
    unknown, unfed = defaultdict(set), []
    for n in c.nets.values():
        if n["function"] == "power":
            if c.takers(n["id"]) and c.fed(n["id"]):
                for x in c.asked(n["id"])[1]:
                    unknown[c.components[x]["part"]].add(x)
            if c.takers(n["id"]) and c.volts(n["id"]) is None:
                unfed.append(n)
    for who in unknown.values():
        who = sorted(who)
        name = f"«{c.part[who[0]]['name']}»" if len(who) == 1 else f"{len(who)} «{c.part[who[0]]['name']}»"
        yield found(f"It is not known how much current {name} may take: whether the supply is enough has not been checked. "
                    "Say it in its settings (`max_power_w` or `max_a`).",
                    f"No se sabe cuánta corriente {'puede' if len(who) == 1 else 'pueden'} pedir {name}: no se ha comprobado si la alimentación da para tanto. "
                    "Dilo en sus ajustes (`max_power_w` o `max_a`).", *(("component", x) for x in who))
    blind = {x: [n for n, pins in c.given_by(x).items() if c.takers(n) and c.part[x]["kind"] not in SOURCES
                 and all(c.pin[p]["max_a"] is None for p in pins)] for x in c.components}
    for x, nets in blind.items():
        if nets:
            (en, es), names = both([c.name(x)]), ", ".join(f"«{c.nets[n]['name']}»" for n in nets)
            yield found(f"How much current {en} gives on {names} is not published: whether it is enough has not been checked.",
                        f"No está publicado cuánta corriente da {es} en {names}: no se ha comprobado si basta.", ("component", x), *(("net", n) for n in nets))
    for x, part in c.part.items():
        if part["kind"] in CONTACTS and part["electrical"]["max_a"]["value"] is None and any(c.on.get(f"{x}:{p['id']}") for p in part["pins"]):
            en, es = both([c.name(x)])
            yield found(f"How much current {en} breaks is not known: whether it can cut its line has not been checked.",
                        f"No se sabe cuánta corriente corta {es}: no se ha comprobado si puede cortar su línea.", ("component", x))
    if unfed:
        yield found("The voltage of " + ", ".join(f"«{n['name']}»" for n in unfed) + " is not known: it has not been checked against what each one takes.",
                    "No se sabe el voltaje de " + ", ".join(f"«{n['name']}»" for n in unfed) + ": no se ha comprobado con lo que aguanta cada uno.",
                    *(("net", n["id"]) for n in unfed))
    only_said = [n for n in c.nets.values() if n["voltage_v"] is not None and c.given(n["id"])[0] is None
                 and (n["function"] != "power" or c.fed(n["id"]))]
    if only_said:
        yield found("The voltage of " + ", ".join(f"«{n['name']}»" for n in only_said) + " is only what the design says: that of what gives it is not known.",
                    "El voltaje de " + ", ".join(f"«{n['name']}»" for n in only_said) + " es solo lo que dice el diseño: no se sabe el de lo que lo da.",
                    *(("net", n["id"]) for n in only_said))
    tangled = [n for n in c.nets.values() if n["function"] == "power" and c.wires_of([n["id"]]) and c.fed(n["id"]) and not c.carried(n["id"])]
    if tangled:
        yield found("How much current each wire of " + ", ".join(f"«{n['name']}»" for n in tangled) + " carries has not been worked out: they close a ring, or more than one thing feeds it.",
                    "No se ha calculado cuánta corriente lleva cada hilo de " + ", ".join(f"«{n['name']}»" for n in tangled) + ": cierran un anillo, o lo alimenta más de una cosa.",
                    *(("net", n["id"]) for n in tangled))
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
    gauges = [w["id"] for w in c.design["wires"] if w["awg"] is None or (w["awg"] not in AMPACITY and c.nets[w["net"]]["function"] == "power")]
    if gauges:
        yield found(f"The gauge of {len(gauges)} wires is not known, or not how much it takes: neither their resistance nor whether they are thick enough has been checked.",
                    f"De {len(gauges)} hilos no se sabe el calibre, o cuánto aguanta: no se ha mirado su resistencia ni si son bastante gruesos.",
                    *(("wire", w) for w in gauges))


NOT_CHECKED = [
    Text("Whether the wires go through the parts, or through each other: nobody has looked at it.",
         "Si los hilos atraviesan las piezas, o se atraviesan entre ellos: no lo ha mirado nadie."),
    Text("Whether the wires have enough length when the joints move, and whether they bend too much then: a wire that moves needs a wider bend.",
         "Si a los hilos les llega el largo cuando se mueven las articulaciones, y si entonces se doblan de más: un hilo que se mueve pide una curva más ancha."),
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
        for f in look(c):
            findings.append({"code": code, "level": f["level"] or level, "text": f["text"], "at": f["at"]})
    findings.sort(key=lambda f: ("error", "warning", "info").index(f["level"]))
    return {"format": "talos-electronics-check/1", "rules": RULES, "findings": findings, "checked": [code for code, _, _ in ALL],
            "not_checked": NOT_CHECKED, "wires": {w["id"]: measure(w) for w in design["wires"]}}
