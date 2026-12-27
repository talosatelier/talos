"""Each finding says what to do. Here it is done, word by word, and the rules look again: nothing may be left, neither what it said nor anything new. Each
case is a design that is wrong and, after the `yield`, what the finding asks for. That none is missing is told from the program itself: each `found(…)` of `rules.py`
has its case here, or its reason in `NOT_A_CHANGE`."""
import ast
import collections
import copy
import inspect
import sys
import unittest
from unittest import mock

from talos_trabajadores.electronics import library, rules

from . import right
from .kit import CAN, CAN_LINKS, I2C, SPI, UART, POWER, Kit, battery, board, driver, figure, motor, part, pin, regulator, text, two_ways

CASES = []


def case(code, words, awg=14):
    """`words`: some of those of the finding, to tell it from the others of its rule. `awg`: that of its wires, or None if the case draws its own."""
    def keep(make):
        CASES.append((make.__name__, code, words, awg, make))
        return make
    return keep


# ------------------------------------------------------------------------------------------------ what a person does
def on(kit, net, *pins):
    next(n for n in kit.design["nets"] if n["id"] == net)["pins"].extend(pins)


def off(kit, *pins):
    for n in kit.design["nets"]:
        n["pins"] = [p for p in n["pins"] if p not in pins]
    kit.design["nets"] = [n for n in kit.design["nets"] if n["pins"]]


def move(kit, pin_, net):
    off(kit, pin_)
    on(kit, net, pin_)


def swap(kit, a, b):
    for n in kit.design["nets"]:
        n["pins"] = [{a: b, b: a}.get(p, p) for p in n["pins"]]


def write(kit, net, **what):
    next(n for n in kit.design["nets"] if n["id"] == net).update(what)


def without(kit, *who):
    """These components, and what is joined to them, out."""
    off(kit, *(p for n in kit.design["nets"] for p in n["pins"] if p.split(":")[0] in who))
    kit.design["components"] = [c for c in kit.design["components"] if c["id"] not in who]


def of(kit, ident, way):
    return next(p for p in kit.parts[ident]["pins"] if p["id"] == way)


def fed(*boards, volts=(5, 5), amps=100, **more):
    """A battery and these boards on it."""
    named = {f"l{i}": x for i, x in enumerate(boards, 1)}
    return Kit(b=battery(volts=volts, amps=amps), **named, **more).fed(*named)


DIODE = dict(volts=(None, 50), amps=30)


def one_way(ident="diode"):
    return part(ident, "connector", [pin("A.1", "power", "passive", None, 50), pin("K.1", "power", "passive", None, 50)], ("power", "A.1", "K.1", "one_way"), **DIODE)


# ------------------------------------------------------------------------------------------------ grounds
@case("no_common_ground", "Join its ground, l3:J.2, to «g»")
def one_without_the_ground_of_the_others():
    kit = fed(board("a", *UART), board("c")).put("z", battery("other", (5, 5))).put("l3", "a").net("v3", "power", "z:X.1", "l3:J.1").net("g3", "ground", "z:X.2", "l3:J.2").net("s", "uart", "l1:J.3", "l3:J.4")
    yield kit
    off(kit, "z:X.2", "l3:J.2")
    on(kit, "g", "z:X.2", "l3:J.2")
    yield kit


@case("no_common_ground", "Join their grounds to each other")
def two_that_talk_and_share_no_ground():
    kit = fed(board("a", *UART)).put("z", battery("other", (5, 5))).put("l3", "a").net("v3", "power", "z:X.1", "l3:J.1").net("g3", "ground", "z:X.2", "l3:J.2").net("s", "uart", "l1:J.3", "l3:J.4")
    yield kit
    off(kit, "z:X.2", "l3:J.2")
    on(kit, "g", "z:X.2", "l3:J.2")
    yield kit


@case("no_common_ground", "say in its part that they are joined")
def a_regulator_that_does_not_say_whether_it_is_isolated():
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), h=board("h", *UART, volts=(9, 20)), s=board("s", *UART, volts=(4, 6)))
    kit.parts["reg"]["links"] = []
    kit.net("v", "power", "b:X.1", "r:I.1", "h:J.1").net("g", "ground", "b:X.2", "r:I.2", "h:J.2").net("o", "power", "r:O.1", "s:J.1").net("og", "ground", "r:O.2", "s:J.2").net("t", "uart", "h:J.3", "s:J.4")
    yield kit
    kit.parts["reg"]["links"] = [{"id": "GND", "function": "ground", "level_v": None, "pins": ["I.2", "O.2"]}]
    yield kit


def behind_a_switch(*cut):
    switch = part("sw", "switch", [pin(p, "control", "passive", None, 60, 10) for p in ("A.1", "B.1", "C.1", "D.1")], ("control", "A.1", "B.1"), ("control", "C.1", "D.1"), volts=(None, 60), amps=10)
    kit = Kit(b=battery(volts=(5, 5)), sw=switch, m1=board("m", *UART, volts=(4.5, 5.5), amps=0.2), m2="m").net("s", "uart", "m1:J.3", "m2:J.4")
    for net, function, x, way, (a, z) in (("v", "power", "X.1", "J.1", ("A.1", "B.1")), ("g", "ground", "X.2", "J.2", ("C.1", "D.1"))):
        if net in cut:
            kit.net(net, function, f"b:{x}", f"m1:{way}", f"sw:{a}").net(f"{net}2", function, f"sw:{z}", f"m2:{way}")
        else:
            kit.net(net, function, f"b:{x}", f"m1:{way}", f"m2:{way}")
    return kit


@case("no_common_ground", "Cut the plus instead of the ground, or both at once")
def a_ground_behind_a_switch():
    yield behind_a_switch("g")
    yield behind_a_switch("v")


@case("no_common_ground", "or both at once")
def a_ground_behind_a_switch_that_cuts_both():
    yield behind_a_switch("g")
    yield behind_a_switch("v", "g")


# ------------------------------------------------------------------------------------------------ short circuits
@case("short_circuit", "in a ring")
def batteries_in_a_ring():
    kit = Kit(b=battery("cell", (4, 4)), b2="cell", l=board(volts=(6, 10))).net("m", "power", "b:X.1", "b2:X.2").net("n", "power", "b2:X.1", "b:X.2")
    yield kit
    off(kit, "b:X.2")
    on(kit, "n", "l:J.1")
    kit.net("g", "ground", "b:X.2", "l:J.2")
    yield kit


@case("short_circuit", "«s» is the other way round beside «r»")
def a_battery_turned_on_the_line_of_a_regulator():
    """It ends on the line of the regulator all the same: that is another thing, and it is said once it is right."""
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), s=battery("small", volts=(5, 5)), d=one_way(), l=board("l", volts=(3, 6))).net("v", "power", "b:X.1", "r:I.1")
    kit.net("o", "power", "r:O.1", "l:J.1", "s:X.2").net("g", "ground", "b:X.2", "r:I.2", "l:J.2", "s:X.1")
    yield kit
    off(kit, "s:X.1", "s:X.2", "r:O.1")
    on(kit, "g", "s:X.2")
    kit.put("e", "diode").net("from_r", "power", "r:O.1", "d:A.1").net("from_s", "power", "s:X.1", "e:A.1")
    on(kit, "o", "d:K.1", "e:K.1")
    yield kit


@case("short_circuit", "the other way round")
def a_board_the_other_way_round():
    kit = fed(board("a"), board("c"))
    swap(kit, "l2:J.1", "l2:J.2")
    yield kit
    swap(kit, "l2:J.1", "l2:J.2")
    yield kit


@case("short_circuit", "Swap the two wires that feed «l1», and no other ones")
def a_board_that_hands_it_on_the_other_way_round():
    """The wires of what hangs from it are right: with those swapped too, that one would burn."""
    kit = fed(board("a", pin("K.1", "power", "passive"), pin("K.2", "ground", "passive", 0), links=[("power", "J.1", "K.1"), ("ground", "J.2", "K.2")])).put("s", board("s", volts=(3, 6)))
    kit.net("w", "power", "l1:K.1", "s:J.1").net("wg", "ground", "l1:K.2", "s:J.2")
    swap(kit, "l1:J.1", "l1:J.2")
    yield kit
    swap(kit, "l1:J.1", "l1:J.2")
    yield kit


@case("short_circuit", "Swap the two wires of «b», and no other ones")
def a_battery_the_other_way_round():
    kit = fed(board("a"), board("c"))
    swap(kit, "b:X.1", "b:X.2")
    yield kit
    swap(kit, "b:X.1", "b:X.2")
    yield kit


@case("short_circuit", "Swap the two wires of «b», and no other ones")
def a_battery_the_other_way_round_with_a_regulator():
    """What hangs from the regulator goes with the ground of this one, and is right: it would not be, with the wires of the others swapped."""
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), c=board("c"), l=board("l", volts=(4, 6))).net("v", "power", "b:X.2", "r:I.1", "c:J.1").net("g", "ground", "b:X.1", "r:I.2", "c:J.2", "l:J.2")
    yield kit.net("o", "power", "r:O.1", "l:J.1")
    swap(kit, "b:X.1", "b:X.2")
    yield kit


@case("short_circuit", "Swap the two wires of «b», and no other ones")
def a_battery_the_other_way_round_with_a_regulator_alone():
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), l=board("l", volts=(4, 6))).net("v", "power", "b:X.2", "r:I.1").net("g", "ground", "b:X.1", "r:I.2", "l:J.2").net("o", "power", "r:O.1", "l:J.1")
    yield kit
    swap(kit, "b:X.1", "b:X.2")
    yield kit


@case("no_common_ground", "Join its ground, l2:J.2, to «g»")
def a_ground_on_a_signal():
    """That line is not to be written as a ground, though there is one on it."""
    kit = fed(board("a", *UART), board("c", *UART)).net("s", "uart", "l1:J.3", "l2:J.4")
    move(kit, "l2:J.2", "s")
    assert "supply_on_another_line" not in kit.codes()
    kit.__dict__.pop("findings", None)
    yield kit
    move(kit, "l2:J.2", "g")
    yield kit


@case("short_circuit", "What hangs from it may be damaged")
def a_strip_the_other_way_round():
    strip = part("strip", "distribution", [pin(f"{s}{k}.1", f, "passive", *a) for s, f, a in (("P", "power", (None, 60)), ("N", "ground", (0,))) for k in (1, 2)], ("power", "P1.1", "P2.1"), ("ground", "N1.1", "N2.1"), volts=(None, 60))
    kit = Kit(b=battery(volts=(5, 5)), p=strip, l=board("a")).net("v", "power", "b:X.1", "p:N1.1").net("g", "ground", "b:X.2", "p:P1.1").net("w", "power", "p:P2.1", "l:J.1").net("wg", "ground", "p:N2.1", "l:J.2")
    yield kit
    swap(kit, "p:N1.1", "p:P1.1")
    yield kit


@case("short_circuit", "Take b:X.2 off that line")
def the_plus_of_a_battery_on_its_minus():
    kit = fed(board("a"))
    move(kit, "b:X.2", "v")
    yield kit
    move(kit, "b:X.2", "g")
    yield kit


@case("short_circuit", "Take sw:B.1 off «g», and to what «sw» has to feed")
def a_switch_beside_the_battery():
    """Drawn beside what it had to cut, and not in the way of it."""
    kit = fed(board("a"), sw=two_ways("sw", "switch"))
    on(kit, "v", "sw:A.1")
    on(kit, "g", "sw:B.1")
    yield kit
    off(kit, "sw:B.1", "l1:J.1")
    kit.net("w", "power", "sw:B.1", "l1:J.1")
    yield kit


@case("short_circuit", "by which «l1» gives a voltage, is joined to the ground")
def an_output_on_the_ground():
    kit = fed(board("a", pin("K.1", "control", "out", 3.3)))
    on(kit, "g", "l1:K.1")
    yield kit
    off(kit, "l1:K.1")
    yield kit


@case("short_circuit", "«r» has its output the other way round")
def the_way_out_of_a_regulator_changed_over():
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(efficiency=figure(0.9)), l=board("l", volts=(4, 6)), m="l").net("v", "power", "b:X.1", "r:I.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "l:J.2", "m:J.2")
    kit.net("o", "power", "r:O.1", "l:J.1", "m:J.1")
    swap(kit, "r:O.1", "r:O.2")
    yield kit
    swap(kit, "r:O.1", "r:O.2")
    yield kit


def in_a_row(ident, kind, *functions, volts=(4, 6), **more):
    """What has all its wires on one plug, in this order."""
    what = {"+": ("power", "power_in"), "-": ("ground", "power_in", 0), "out": ("power", "power_out", 5), "~": ("servo", "bidir", 3.3, 5.5), "en": ("control", "in", None, 36)}
    return part(ident, kind, [pin(f"J.{i}", *what[f]) for i, f in enumerate(functions, 1)], volts=volts, amps=more.pop("amps", 1), **more)


def by_a_cable(cable=None):
    """A board and a servo, each one with a plug of three ways, joined by a cable or straight."""
    kit = fed(board("a", pin("K.1", "ground", "passive", 0), pin("K.2", "power", "power_out", 5, max_a=3), pin("K.3", "servo", "bidir", 3.3, 5.5, role="data"), links=[("ground", "J.2", "K.1")]))
    kit.put("s", in_a_row("s", "servo_bus", "-", "+", "~"), servo_id=1)
    for i, (name, function) in enumerate((("sg", "ground"), ("sv", "power"), ("sd", "servo")), 1):
        if cable is None:
            kit.net(name, function, f"l1:K.{i}", f"s:J.{i}")
        else:
            kit.net(name, function, f"l1:K.{i}", f"c:A.{i}").net(f"{name}2", function, f"c:B.{cable[i - 1]}", f"s:J.{i}")
    if cable:
        ways = [pin(f"{x}.{i}", "control", "passive", None, 60, 3) for x in "AB" for i in (1, 2, 3)]
        kit.put("c", part("c", "connector", ways, *(("control", f"A.{i}", f"B.{k}") for i, k in enumerate(cable, 1)), volts=(None, 60), amps=3))
    return kit


@case("short_circuit", "Put the wires of one of its ends in the order of the other, or use a straight one")
def a_cable_that_changes_its_wires_over():
    """The first way of one end is the last one of the other, as in half of the cables that are sold."""
    kit = by_a_cable((3, 2, 1))
    swap(kit, "c:B.1", "c:B.3")
    yield kit
    yield by_a_cable((1, 2, 3))


@case("short_circuit", "Change them over at one end, and only at one")
def two_plugs_face_to_face():
    """With the data in one end and the ground in the other one, no voltage is the other way round."""
    kit = by_a_cable()
    swap(kit, "s:J.1", "s:J.3")
    yield kit
    swap(kit, "s:J.1", "s:J.3")
    yield kit


@case("short_circuit", "The plug r:J of «r» is turned round")
def a_plug_the_other_way_round():
    """Its wires go to the way at the other end of the row: with only two of them changed over, what hangs from it would go on being off."""
    kit = Kit(b=battery(volts=(12, 12)), r=in_a_row("r", "regulator", "en", "+", "-", "out", volts=(6, 36), amps=3, efficiency=figure(0.9)), l=board("l", volts=(4, 6)))
    kit.net("v", "power", "b:X.1", "r:J.2").net("g", "ground", "b:X.2", "r:J.3", "l:J.2").net("o", "power", "r:J.4", "l:J.1")
    swap(kit, "r:J.1", "r:J.4")
    swap(kit, "r:J.2", "r:J.3")
    yield kit
    swap(kit, "r:J.1", "r:J.4")
    swap(kit, "r:J.2", "r:J.3")
    yield kit


@case("short_circuit", "Take it to the ground")
def a_board_with_its_ground_on_its_supply():
    kit = fed(board("a"), board("c"))
    move(kit, "l1:J.2", "v")
    yield kit
    move(kit, "l1:J.2", "g")
    yield kit


@case("short_circuit", "Take it to its supply")
def a_way_in_on_its_own_ground():
    kit = fed(board("a"), board("c"))
    move(kit, "l2:J.1", "g")
    yield kit
    move(kit, "l2:J.1", "v")
    yield kit


@case("short_circuit", "Take it off that line")
def an_output_on_a_supply():
    kit = fed(board("a", pin("J.3", "gpio", "out", 5, 5.5)))
    on(kit, "v", "l1:J.3")
    yield kit
    off(kit, "l1:J.3")
    yield kit


@case("short_circuit", "to an output of its driver")
def a_motor_on_the_supply():
    kit = Kit(b=battery(), d=driver(), m=motor()).set("d", max_phase_a=5, max_a=5).fed("d")
    on(kit, "v", "m:PH.1")
    on(kit, "g", "m:PH.2", "m:PH.3")
    yield kit
    off(kit, "m:PH.1", "m:PH.2", "m:PH.3")
    yield right.phases(kit)


@case("short_circuit", "Take it to the line of its bus")
def the_data_of_a_servo_on_the_ground():
    host = board("host", pin("S.1", "servo", "bidir", 3.3, 5.5), volts=(4, 6), amps=0.1)
    kit = Kit(b=battery(volts=(5, 5)), h=host, s="xl330-m288-t").set("s", servo_id=1).net("v", "power", "b:X.1", "h:J.1", "s:TTL-A.2").net("g", "ground", "b:X.2", "h:J.2", "s:TTL-A.1", "s:TTL-A.3")
    yield kit
    off(kit, "s:TTL-A.3")
    yield kit.net("d", "servo", "h:S.1", "s:TTL-A.3")


@case("short_circuit", "Turn it round")
def a_diode_to_the_ground():
    kit = fed(board("a")).put("d", one_way())
    on(kit, "v", "d:A.1")
    on(kit, "g", "d:K.1")
    yield kit
    swap(kit, "d:A.1", "d:K.1")
    yield kit


@case("short_circuit", "Take l1:V.1 off the ground")
def the_way_out_of_a_board_by_its_diode_on_the_ground():
    kit = fed(board("a", pin("V.1", "power", "passive", 5), links=[("power", "J.1", "V.1", "one_way")]))
    on(kit, "g", "l1:V.1")
    yield kit
    off(kit, "l1:V.1")
    yield kit


# ------------------------------------------------------------------------------------------------ lines written as another thing, and what is fed by a signal
@case("supply_on_another_line", "by its pins it is a phase of a motor. It has been looked at as what it is: write it so")
def a_phase_written_as_control():
    kit = right.phases(Kit(b=battery(), d=driver(), m=motor()).set("d", max_phase_a=5, max_a=5).fed("d"))
    write(kit, "a1", function="control")
    yield kit
    write(kit, "a1", function="phase")
    yield kit


@case("supply_on_another_line", "by its pins it is a line of CAN. Write it as what it is")
def a_bus_written_as_another_one():
    kit = can_bus()
    write(kit, "h", function="i2c")
    yield kit
    write(kit, "h", function="can")
    yield kit


@case("supply_on_another_line", "write it as a supply")
def a_supply_written_as_control():
    kit = fed(board("a"))
    write(kit, "v", function="control")
    yield kit
    write(kit, "v", function="power")
    yield kit


def by_a_pin(*gives, level=3.3, takes=0.005, volts=(3, 5.5)):
    """A sensor fed by the signal pins of a board."""
    kit = fed(board("h", *(pin(f"K.{i}", "gpio", "out", level, 5.5, a) for i, a in enumerate(gives, 1)))).put("s", board("sensor", kind="imu", volts=volts, amps=takes))
    on(kit, "g", "s:J.2")
    return kit.net("k", "gpio", *(f"l1:K.{i}" for i in range(1, len(gives) + 1)), "s:J.1")


@case("supply_on_another_line", "How much they give between them is not known. Feed it from a supply")
def fed_by_two_signal_pins():
    kit = by_a_pin(0.02, 0.02)
    yield kit
    off(kit, "l1:K.1", "l1:K.2", "s:J.1")
    on(kit, "v", "s:J.1")
    yield kit


@case("supply_on_another_line", "gives 20 mA. Feed it from a supply")
def fed_by_a_signal_pin_that_gives_less():
    kit = by_a_pin(0.02, takes=0.5)
    yield kit
    move(kit, "s:J.1", "v")
    off(kit, "l1:K.1")
    yield kit


@case("supply_on_another_line", "and it needs at least 4.5 V")
def fed_by_a_signal_pin_of_another_voltage():
    kit = by_a_pin(0.02, volts=(4.5, 5.5))
    yield kit
    move(kit, "s:J.1", "v")
    off(kit, "l1:K.1")
    yield kit


@case("supply_on_another_line", "Feed it from a supply, or write those figures")
def fed_by_a_signal_pin_that_does_not_say_what_it_gives():
    kit = by_a_pin(None)
    yield kit
    of(kit, "h", "K.1")["max_a"] = 0.02
    yield kit


# ------------------------------------------------------------------------------------------------ signals
@case("output_against_output", "Take each phase of a motor to one output of one driver")
def two_drivers_on_one_motor():
    kit = Kit(b=battery(), d=driver(), e="drv", m=motor()).set("d", max_phase_a=5, max_a=5).set("e", max_phase_a=5, max_a=5).fed("d", "e")
    right.phases(kit)
    for n in (1, 2, 3):
        on(kit, f"a{n}", f"e:X{n}.1")
    yield kit
    off(kit, *(f"e:X{n}.1" for n in (1, 2, 3)))
    yield kit


@case("output_against_output", "Take each phase to an output of its own")
def two_phases_on_one_line():
    kit = Kit(b=battery(), d=driver(), m=motor()).set("d", max_phase_a=5, max_a=5).fed("d").net("a1", "phase", "d:X1.1", "m:PH.1", "m:PH.2").net("a2", "phase", "d:X2.1", "m:PH.3")
    yield kit
    off(kit, "m:PH.3")
    move(kit, "m:PH.2", "a2")
    yield kit.net("a3", "phase", "d:X3.1", "m:PH.3")


@case("output_against_output", "Take the three to the outputs of one")
def a_motor_between_two_drivers():
    kit = Kit(b=battery(), d=driver(), e="drv", m=motor()).set("d", max_phase_a=5, max_a=5).set("e", max_phase_a=5, max_a=5).fed("d", "e")
    kit.net("a1", "phase", "d:X1.1", "m:PH.1").net("a2", "phase", "d:X2.1", "m:PH.2").net("a3", "phase", "e:X3.1", "m:PH.3")
    yield kit
    off(kit, "e:X3.1")
    on(kit, "a3", "d:X3.1")
    yield kit


@case("output_against_output", "The TX of each one goes to the RX of the other")
def two_that_talk_on_one_line():
    kit = fed(board("a", *UART), board("c", *UART)).net("s", "uart", "l1:J.3", "l2:J.3")
    yield kit
    off(kit, "l2:J.3")
    on(kit, "s", "l2:J.4")
    yield kit


@case("output_against_output", "Leave only one output on this line")
def two_outputs_on_one_line():
    out, ear = pin("J.3", "gpio", "out", 3.3, 3.6), pin("J.3", "gpio", "in", 3.3, 3.6)
    kit = fed(board("a", out), board("c", out), board("d", ear)).net("s", "gpio", "l1:J.3", "l2:J.3", "l3:J.3")
    yield kit
    off(kit, "l2:J.3")
    yield kit


def can_bus(*ends, ids=(1, 2), rates=(None, None), chain=True):
    ends = ends or ("fixed",) * len(ids)
    kit = Kit(apart=300, b=battery(), **{f"n{i}": board(f"p{i}", *CAN, links=CAN_LINKS, kind="imu", termination=end) for i, end in enumerate(ends)}).fed(*(f"n{i}" for i in range(len(ends))))
    for i, (ident, rate) in enumerate(zip(ids, rates + (None,) * len(ids))):
        kit.set(f"n{i}", can_id=ident, **({} if rate is None else {"baud": rate}))
    for net, way in (("h", 1), ("l", 2)):
        kit.net(net, "can", *(f"n{i}:C{k}.{way}" for i in range(len(ends)) for k in (1, 2)))
    kit.wired(only=("v", "g"))
    for i in range(len(ends) - 1):
        for net, way in (("h", 1), ("l", 2)):
            kit.wire(net, f"n{i if chain else 0}:C{2 if chain or not i else 1}.{way}", f"n{i + 1}:C1.{way}", 26)
    return kit


@case("bus_lines_crossed", "Each one goes only to its own")
def crossed_lines():
    kit = fed(board("a", *I2C, i2c={"default_address": 0, "addresses": [], "pullup_ohm": 4700}), board("c", *I2C, kind="imu", i2c={"default_address": 64, "addresses": [64], "pullup_ohm": None}))
    kit.net("sda", "i2c", "l1:J.3", "l2:J.4").net("scl", "i2c", "l1:J.4", "l2:J.3")
    yield kit
    swap(kit, "l2:J.3", "l2:J.4")
    yield kit


@case("bus_lines_crossed", "Take them to the line of their bus")
def can_on_the_lines_of_i2c():
    """Each one is written as one of them, and none of the pins can be the other."""
    kit = i2c_bus().put("n", board("n", *CAN, links=CAN_LINKS, kind="imu", termination="fixed"), can_id=1).put("m", "n", can_id=2)
    on(kit, "v", "n:J.1", "m:J.1")
    on(kit, "g", "n:J.2", "m:J.2")
    on(kit, "sda", "n:C1.1", "n:C1.2")
    kit.net("h", "can", "m:C1.1").net("l", "can", "m:C1.2")
    yield kit
    move(kit, "n:C1.1", "h")
    move(kit, "n:C1.2", "l")
    yield kit


@case("bus_lines_crossed", "a phase of a motor: it gets all the voltage of the motor")
def a_bus_on_a_phase():
    kit = right.phases(Kit(b=battery(volts=(24, 24)), d=driver(), m=motor(), n=board("n", *CAN, links=CAN_LINKS, kind="imu", termination="fixed"), k="n").set("d", max_phase_a=5, max_a=5).set("n", can_id=1).set("k", can_id=2).fed("d", "n", "k"))
    kit.net("h", "can", "n:C1.1", "k:C1.1").net("l", "can", "n:C1.2")
    on(kit, "a1", "k:C1.2")
    yield kit
    move(kit, "k:C1.2", "l")
    yield kit


@case("bus_lines_crossed", "of control: they do not understand each other")
def a_bus_on_the_line_of_a_stop():
    kit = turned_on_by_a_stop(SW1=False).put("n", board("n", *CAN, links=CAN_LINKS, kind="imu", termination="fixed"), can_id=1).put("m", "n", can_id=2)
    on(kit, "v", "n:J.1", "m:J.1")
    on(kit, "g", "n:J.2", "m:J.2")
    on(kit, "k", "m:C1.2")
    kit.net("h", "can", "n:C1.1", "m:C1.1").net("l", "can", "n:C1.2")
    yield kit
    move(kit, "m:C1.2", "l")
    yield kit


@case("needed_pin_free", "or take that line out")
def a_line_that_goes_nowhere():
    kit = fed(board("a", pin("J.3", "gpio", "out", 3.3, 3.6))).net("s", "gpio", "l1:J.3")
    yield kit
    off(kit, "l1:J.3")
    yield kit


@case("uart_not_crossed", "nobody talks. The TX of each one goes to the RX of the other")
def two_that_listen():
    kit = fed(board("a", *UART), board("c", *UART)).net("s", "uart", "l1:J.4", "l2:J.4")
    yield kit
    off(kit, "l2:J.4")
    on(kit, "s", "l2:J.3")
    yield kit


@case("uart_not_crossed", "if it is a serial port")
def two_that_may_listen():
    either = (pin("J.3", "gpio", "bidir", 3.3, 3.6, role="tx"), pin("J.4", "gpio", "bidir", 3.3, 3.6, role="rx"))
    kit = fed(board("a", *either), board("c", *either)).net("s", "gpio", "l1:J.4", "l2:J.4")
    yield kit
    off(kit, "l2:J.4")
    on(kit, "s", "l2:J.3")
    yield kit


def i2c_bus(pullup=4700, level=3.3, who=1):
    host = board("host", *I2C, i2c={"default_address": 0, "addresses": [], "pullup_ohm": pullup})
    sensor = board("sensor", *I2C, kind="imu", amps=0.05, i2c={"default_address": 64, "addresses": [64, 65], "pullup_ohm": None})
    kit = fed(host, sensor, *["sensor"] * (who - 1))
    return kit.net("sda", "i2c", *(f"l{i}:J.3" for i in range(1, who + 2))).net("scl", "i2c", *(f"l{i}:J.4" for i in range(1, who + 2)))


@case("i2c_address_twice", "Change it in one")
def the_same_address():
    kit = i2c_bus(who=2)
    yield kit
    yield kit.set("l3", i2c_address=65)


@case("i2c_no_pullup", "write it there, with its ohms")
def no_pull_ups():
    kit = i2c_bus(None)
    yield kit
    kit.parts["host"]["electrical"]["i2c"]["pullup_ohm"] = 4700
    yield kit


@case("i2c_no_pullup", "Put one from SDA and another from SCL to 3.3 V")
def two_resistors_to_the_supply_of_the_pins():
    """Drawn as a part of the bus, that says what they are."""
    kit = i2c_bus(None)
    yield kit
    pair = part("pair", "connector", [pin("R.1", "power", "power_in", 3.3), pin("R.2", "i2c", "passive"), pin("R.3", "i2c", "passive")], i2c={"default_address": 0, "addresses": [], "pullup_ohm": 4700}, volts=(1, 6), amps=0.002)
    for p, r in zip(pair["pins"][1:], ("sda", "scl")):
        p.update(role=r, max_v=6)
    kit.parts["host"]["pins"].append(pin("V.1", "power", "power_out", 3.3, None, 0.1))
    kit.parts["host"]["connectors"].append({**copy.deepcopy(kit.parts["host"]["connectors"][0]), "id": "V", "ways": 1})
    kit.parts["host"]["banks"][0]["left"].append("V.1")
    kit.put("r", pair).net("v3", "power", "l1:V.1", "r:R.1")
    on(kit, "sda", "r:R.2")
    on(kit, "scl", "r:R.3")
    yield kit


def spi_bus(*chosen):
    """Two sensors on the bus of a computer, and to which of its pins goes the chip select of each one."""
    host = board("host", *(pin(f"J.{i}", "spi", "in" if r == "miso" else "out", 3.3, 5.5, role=r) for i, r in enumerate(("sck", "mosi", "miso"), 3)), *(pin(f"K.{i}", "gpio", "bidir", 3.3, 5.5) for i in (1, 2)))
    kit = fed(host, board("s", *SPI, kind="imu"), "s")
    for way in (3, 4, 5):
        kit.net(f"d{way}", "spi", *(f"l{i}:J.{way}" for i in (1, 2, 3)))
    for i, to in enumerate(chosen, 2):
        if to in {n["id"] for n in kit.design["nets"]}:
            on(kit, to, f"l{i}:J.6")
        elif to:
            kit.net(to, "spi", f"l1:K.{to[-1]}", f"l{i}:J.6")
    return kit


@case("spi_cs_shared", "both answer at once. Give each one its own CS line")
def one_chip_select_for_two():
    yield spi_bus("cs1", "cs1")
    yield spi_bus("cs1", "cs2")


@case("spi_cs_shared", "always chosen. Give each one its own CS line")
def two_chip_selects_on_the_ground():
    yield spi_bus("g", "g")
    yield spi_bus("cs1", "cs2")


@case("spi_no_cs", "nobody can choose it")
def a_chip_select_that_goes_nowhere():
    yield spi_bus("cs1", None)
    yield spi_bus("cs1", "cs2")


@case("spi_no_cs", "Take it to a pin of the one that asks")
def a_chip_select_on_the_supply():
    yield spi_bus("cs1", "v")
    yield spi_bus("cs1", "cs2")


@case("can_termination", "Say it in its settings", None)
def a_termination_nobody_speaks_of():
    kit = can_bus("fixed", None)
    yield kit
    yield kit.set("n1", can_termination=True)


@case("can_termination", "has 1 termination of 120 ohms and it needs two, one at each end", None)
def a_termination_that_is_missing():
    kit = can_bus("fixed", "none", "none", ids=(1, 2, 3))
    yield kit
    yield kit.set("n2", can_termination=True)


@case("can_termination", "has 3 terminations of 120 ohms and it needs two, one at each end", None)
def a_termination_too_many():
    yield can_bus("fixed", "fixed", "fixed", ids=(1, 2, 3))
    yield can_bus("fixed", "none", "fixed", ids=(1, 2, 3))


@case("can_termination", "the two go at its two ends", None)
def a_termination_halfway():
    yield can_bus("fixed", "fixed", "none", ids=(1, 2, 3))
    yield can_bus("fixed", "none", "fixed", ids=(1, 2, 3))


@case("can_termination", "goes from one to the next", None)
def a_bus_with_branches():
    yield can_bus("none", "fixed", "fixed", "none", ids=(1, 2, 3, 4), chain=False)
    yield can_bus("fixed", "none", "none", "fixed", ids=(1, 2, 3, 4))


@case("can_id_twice", "Give each one its own", None)
def the_same_can_identifier():
    kit = can_bus(ids=(7, 7))
    yield kit
    yield kit.set("n1", can_id=8)


@case("baud_differs", "Set them all to the same one", None)
def two_speeds():
    kit = can_bus(rates=(1000000, 500000))
    yield kit
    yield kit.set("n1", baud=1000000)


@case("servo_id_twice", "Give each one its own")
def the_same_servo_identifier():
    kit = right.library_two_servos_in_a_chain()
    yield kit.set("s2", servo_id=1)
    yield kit.set("s2", servo_id=2)


# ------------------------------------------------------------------------------------------------ voltages
def one_to_another(gives, function="gpio", **takes):
    """A pin that gives this and another one that listens, on a board fed as it asks for."""
    kit = fed(board("a", pin("J.3", function, "out", gives, 30)), board("z", {**pin("J.3", function, "in", takes.get("level"), takes.get("max_v")), **({"abs_max_v": takes["breaks"]} if "breaks" in takes else {})}))
    return kit.net("s", function, "l1:J.3", "l2:J.3")


def with_a_shifter(kit, low=3.3, high=5):
    """The level shifter of `right.py` in the middle of that line, each side with its supply."""
    shifter = copy.deepcopy(right.level_shifter().parts["lvl"])
    kit.put("x", shifter).put("low", battery("low", (low, low)))
    off(kit, "l2:J.3")
    on(kit, "s", "x:H.2")
    on(kit, "v", "x:H.1")
    on(kit, "g", "x:H.3", "low:X.2")
    return kit.net("t", "gpio", "x:L.2", "l2:J.3").net("vl", "power", "low:X.1", "x:L.1")


@case("level_too_high", "Put a level shifter in between")
def five_volts_on_a_pin_of_3():
    kit = one_to_another(5, level=3.3, max_v=3.6)
    yield kit
    yield with_a_shifter(kit)


@case("level_too_high", "or put a level shifter in between")
def five_volts_on_a_pin_that_does_not_say_what_it_takes():
    kit = one_to_another(5, level=3.3)
    yield kit
    yield with_a_shifter(kit)


@case("level_too_high", "Look for it in its sheet")
def and_its_sheet_said_it():
    kit = one_to_another(5, level=3.3)
    yield kit
    of(kit, "z", "J.3")["max_v"] = 5.5
    yield kit


@case("level_too_high", "Take it off that line, or give it less")
def over_what_breaks_it():
    kit = one_to_another(5, breaks=4)
    yield kit
    of(kit, "a", "J.3")["level_v"] = 3.3
    yield kit


@case("level_too_high", "Take it off that line, or feed that line with less")
def a_signal_on_the_line_of_the_battery():
    kit = fed(board("a", pin("J.3", "gpio", "in", 3.3, 3.6)), volts=(24, 24))
    on(kit, "v", "l1:J.3")
    yield kit
    off(kit, "l1:J.3")
    yield kit


@case("level_too_high", "Put a divider, or a level shifter, in between")
def a_battery_on_an_analog_pin():
    kit = fed(board("a", pin("J.3", "analog", "in", 3.3, 3.6)), volts=(12, 12))
    on(kit, "v", "l1:J.3")
    yield kit
    off(kit, "l1:J.3")
    divider = part("divider", "imu", [pin("R.1", "power", "power_in", 12, 15), pin("R.2", "ground", "power_in", 0), pin("R.3", "analog", "out", 3, 15)], volts=(1, 15), amps=0.001)
    kit.put("r", divider).net("m", "analog", "r:R.3", "l1:J.3")
    on(kit, "v", "r:R.1")
    on(kit, "g", "r:R.2")
    yield kit


@case("level_too_high", "says 5 V and gets to")
def a_line_that_says_more_than_what_its_pins_take():
    kit = i2c_bus()
    write(kit, "sda", voltage_v=5)
    yield kit
    write(kit, "sda", voltage_v=3.3)
    yield kit


@case("supply_out_of_range", "Feed it with more, or use one that raises it")
def a_linear_regulator_that_raises():
    kit = Kit(b=battery(volts=(6, 6)), r=regulator(level=12, volts=(5, 40), linear=True), l=board(volts=(10, 14))).net("v", "power", "b:X.1", "r:I.1").net("o", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "l:J.2")
    yield kit
    kit.parts["cell"] = battery(volts=(15, 15))
    yield kit


@case("supply_out_of_range", "write in its part the voltage of that pin, with its minus sign")
def a_negative_supply_that_the_part_does_not_speak_of():
    kit = right.split_supply()
    of(kit, "l", "J.3")["level_v"] = None
    yield kit
    of(kit, "l", "J.3")["level_v"] = -12
    yield kit


@case("supply_out_of_range", "Take its ground to the minus of what feeds it")
def a_ground_on_another_plus():
    """Between two batteries that do not give the same it gets a little, one way or the other: the other way round it is not, and there is nothing to swap."""
    kit = Kit(b=battery("one", (2, 5)), z=battery("two", (3, 4)), l=board("a", volts=(1, 6))).net("v", "power", "b:X.1", "l:J.1").net("w", "power", "z:X.1", "l:J.2").net("g", "ground", "b:X.2", "z:X.2")
    yield kit
    move(kit, "l:J.2", "g")
    without(kit, "z")                                               # nothing hangs from it now, and that is said too
    yield kit


@case("supply_out_of_range", "takes up to 5.5 V")
def too_much_voltage():
    kit = fed(board("a", volts=(3, 5.5)), volts=(24, 24))
    yield kit
    kit.parts["cell"] = battery(volts=(5, 5))
    yield kit


@case("supply_out_of_range", "needs at least 9 V")
def too_little_voltage():
    kit = fed(board("a", volts=(9, 15)))
    yield kit
    kit.parts["cell"] = battery(volts=(12, 12))
    yield kit


def of_five_volts(gets):
    return fed(part("l", "mcu_board", [pin("J.1", "power", "power_in", 5), pin("J.2", "ground", "power_in", 0)], amps=1), volts=(gets, gets))


@case("supply_out_of_range", "it may not start. Look for it in its sheet, or give it its voltage")
def a_pin_of_5_v_that_gets_3():
    kit = of_five_volts(3.3)
    yield kit
    kit.parts["cell"] = battery(volts=(5, 5))
    yield kit


@case("supply_out_of_range", "it will most likely be damaged. Give it its voltage")
def a_pin_of_5_v_that_gets_12():
    kit = of_five_volts(12)
    yield kit
    kit.parts["cell"] = battery(volts=(5, 5))
    yield kit


@case("supply_out_of_range", "it may be damaged. Look for it in its sheet")
def a_pin_of_5_v_that_gets_6():
    kit = of_five_volts(6)
    yield kit
    kit.parts["l"]["electrical"].update(supply_min_v=figure(4), supply_max_v=figure(7))
    yield kit


@case("voltage_differs", "Write what it gives")
def a_line_that_says_another_voltage():
    kit = fed(board("a"))
    write(kit, "v", voltage_v=12)
    yield kit
    write(kit, "v", voltage_v=5)
    yield kit


@case("voltage_differs", "a ground is 0 V")
def a_ground_that_is_not_0():
    kit = fed(board("a"))
    write(kit, "g", voltage_v=5)
    yield kit
    write(kit, "g", voltage_v=0)
    yield kit


# ------------------------------------------------------------------------------------------------ what feeds what
@case("no_supply", "it gets there the other way round")
def a_battery_the_other_way_round_on_a_line_that_gives_too():
    kit = Kit(b=battery(volts=(12, 12)), r=regulator(), l=board()).net("a", "power", "b:X.2", "r:I.1", "r:O.1", "l:J.1").net("z", "ground", "b:X.1", "r:I.2").net("g", "ground", "r:O.2", "l:J.2")
    yield kit
    swap(kit, "b:X.1", "b:X.2")
    off(kit, "r:O.1", "l:J.1")
    yield kit.net("five", "power", "r:O.1", "l:J.1")


@case("no_supply", "which nothing gives voltage to")
def a_line_without_its_battery():
    kit = fed(board("a"), board("c"))
    off(kit, "b:X.1")
    yield kit
    on(kit, "v", "b:X.1")
    yield kit


@case("no_supply", "and nothing that is fed, gets there")
def two_that_feed_each_other():
    either = board("e", pin("V.1", "power", "bidir", 5, 5.5), links=[("power", "J.1", "V.1")], volts=(4, 6))
    either["pins"][0]["needed"] = False
    kit = Kit(a=either, z="e", b=battery(volts=(5, 5))).net("w", "power", "a:V.1", "z:V.1").net("g", "ground", "a:J.2", "z:J.2", "b:X.2")
    yield kit
    yield kit.net("v", "power", "b:X.1", "a:J.1")


def with_two_ways_in(*pins, **more):
    return part("m", "mcu_board", [pin("U.1", "power", "power_in", 5), pin("J.1", "power", "power_in", 5), pin("J.2", "ground", "power_in", 0, needed=True), *pins], volts=(4.5, 5.5), amps=0.5, **more)


@case("no_supply", "does not turn on either. Join the supply to one of its ways in")
def one_that_feeds_another_and_is_not_fed():
    kit = Kit(b=battery(volts=(5, 5)), m=with_two_ways_in(pin("O.1", "power", "power_out", 3.3, None, 0.5)), s=board("s", volts=(3, 3.6), amps=0.01), l=board("l"))
    kit.net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "m:J.2", "s:J.2", "l:J.2").net("o", "power", "m:O.1", "s:J.1")
    yield kit
    on(kit, "v", "m:U.1")
    yield kit


@case("no_supply", "If it is fed from outside, draw what feeds it")
def one_that_is_fed_by_nothing_that_is_drawn():
    kit = fed(board("a", *UART)).put("m", with_two_ways_in(pin("S.1", "uart", "in", 3.3, 3.6, role="rx"))).net("s", "uart", "l1:J.3", "m:S.1")
    on(kit, "g", "m:J.2")
    yield kit
    kit.put("u", battery("usb", (5, 5))).net("u", "power", "u:X.1", "m:U.1")
    on(kit, "g", "u:X.2")
    yield kit


def two_supplies(high, low):
    kit = Kit(b=battery("one", high, 30), z=battery("two", low, 30), l=board(volts=(3, 20), amps=2)).net("g", "ground", "b:X.2", "z:X.2", "l:J.2")
    return kit


@case("bus_lines_crossed", "Take that wire to its pin")
def the_wire_of_a_bus_on_the_pin_beside():
    m = board("m", pin("K.1", "uart", "in", 3.3, 3.6, role="rx"), pin("K.2", "control", "in", 3.3, 3.6), volts=(4, 6))
    kit = Kit(b=battery(volts=(5, 5)), m=m, o=board("o", pin("K.1", "uart", "out", 3.3, 3.6, role="tx"), volts=(4, 6))).fed("m", "o").net("one", "uart", "o:K.1", "m:K.2")
    yield kit
    move(kit, "m:K.2", "one")
    off(kit, "m:K.2")
    on(kit, "one", "m:K.1")
    yield kit


@case("needed_pin_free", "Join z:X.1 to what it has to feed, or take «z» out")
def a_battery_that_feeds_nobody():
    kit = two_supplies((13, 17), (13, 17)).put("d", one_way()).net("a", "power", "b:X.1", "d:A.1").net("o", "power", "d:K.1", "l:J.1")
    yield kit
    without(kit, "z")
    yield kit


@case("supplies_in_parallel", "Put a diode in «z» too")
def one_diode_alone():
    kit = two_supplies((13, 17), (10, 13)).put("d", one_way()).net("a", "power", "b:X.1", "d:A.1").net("o", "power", "d:K.1", "z:X.1", "l:J.1")
    yield kit
    off(kit, "z:X.1")
    kit.put("e", "diode").net("c", "power", "z:X.1", "e:A.1")
    on(kit, "o", "e:K.1")
    yield kit


@case("supplies_in_parallel", "or take one of the two off")
def one_diode_alone_and_one_of_them_off():
    kit = two_supplies((13, 17), (10, 13)).put("d", one_way()).net("a", "power", "b:X.1", "d:A.1").net("o", "power", "d:K.1", "z:X.1", "l:J.1")
    yield kit
    without(kit, "z")
    yield kit


@case("supplies_in_parallel", "Leave one, or put a diode in each")
def two_batteries_on_one_line():
    kit = two_supplies((13, 17), (10, 13)).net("o", "power", "b:X.1", "z:X.1", "l:J.1")
    yield kit
    off(kit, "b:X.1", "z:X.1")
    kit.put("d", one_way()).put("e", "diode").net("a", "power", "b:X.1", "d:A.1").net("c", "power", "z:X.1", "e:A.1")
    on(kit, "o", "d:K.1", "e:K.1")
    yield kit


@case("supplies_in_parallel", "Leave one")
def two_batteries_on_one_line_and_one_left():
    kit = two_supplies((13, 17), (10, 13)).net("o", "power", "b:X.1", "z:X.1", "l:J.1")
    yield kit
    without(kit, "z")
    yield kit


@case("supplies_in_parallel", "Leave one: with a diode in each, all that hangs from there would get the most of them")
def two_batteries_on_a_line_that_does_not_take_both():
    kit = two_supplies((18, 25.2), (12, 16.8)).net("o", "power", "b:X.1", "z:X.1", "l:J.1")
    yield kit
    without(kit, "b")
    yield kit


@case("supplies_in_parallel", "take «b» off it, and to l:J.1, by which «l» takes its supply, with its minus on the ground of that same plug")
def a_supply_on_what_a_board_makes():
    """The 5 V of a regulator on the 3.3 V that a small computer gives to its sensors."""
    pico = board("pico", pin("K.1", "power", "power_out", 3.3, 3.6, 0.3), volts=(1.8, 5.5), amps=0.1)
    kit = Kit(b=battery(volts=(5, 5)), l=pico, s=board("s", volts=(3, 3.6), amps=0.01)).net("o", "power", "b:X.1", "l:K.1", "s:J.1").net("g", "ground", "b:X.2", "l:J.2", "s:J.2")
    kit.net("u", "power", "l:J.1", volts=None)
    off(kit, "l:J.1")
    yield kit
    off(kit, "b:X.1")
    kit.net("u", "power", "b:X.1", "l:J.1")
    yield kit


@case("supplies_in_parallel", "take «b» off it: «l» already has its supply by another way in")
def a_supply_on_what_a_board_makes_when_it_is_fed():
    pico = board("pico", pin("K.1", "power", "power_out", 3.3, 3.6, 0.3), volts=(1.8, 5.5), amps=0.1)
    kit = Kit(b=battery(volts=(5, 5)), z=battery("two", (5, 5)), l=pico, s=board("s", volts=(3, 3.6), amps=0.01)).net("o", "power", "b:X.1", "l:K.1", "s:J.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2", "s:J.2")
    kit.net("u", "power", "z:X.1", "l:J.1")
    yield kit
    without(kit, "b")
    yield kit


@case("supplies_in_parallel", "take l:K.1, which gives a voltage and is no way in, off it")
def what_a_board_makes_on_its_own_supply():
    kit = Kit(b=battery(volts=(5, 5)), l=board("pico", pin("K.1", "power", "power_out", 3.3, 3.6, 0.3), volts=(1.8, 5.5), amps=0.1)).net("v", "power", "b:X.1", "l:J.1", "l:K.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    off(kit, "l:K.1")
    yield kit


@case("supplies_in_parallel", "take «b» off it, and to the pin by which «l» takes its supply")
def a_supply_on_what_a_board_makes_that_does_not_say_that_it_needs_one():
    pico = board("pico", pin("K.1", "power", "power_out", 3.3, 3.6, 0.3), volts=(1.8, 5.5), amps=0.1)
    pico["pins"][0]["needed"] = False
    kit = Kit(b=battery(volts=(5, 5)), l=pico, s=board("s", volts=(3, 3.6), amps=0.01)).net("o", "power", "b:X.1", "l:K.1", "s:J.1").net("g", "ground", "b:X.2", "l:J.2", "s:J.2")
    yield kit
    off(kit, "b:X.1")
    yield kit.net("u", "power", "b:X.1", "l:J.1")


@case("supplies_in_parallel", "As soon as «s» is closed, «b» and «z» feed the same line")
def two_batteries_on_the_two_sides_of_a_switch():
    kit = two_supplies((18, 25.2), (12, 16.8)).put("s", two_ways("s", "switch", amps=30)).put("k", board("k", volts=(9, 30))).net("a", "power", "b:X.1", "s:A.1", "k:J.1").net("o", "power", "s:B.1", "z:X.1", "l:J.1")
    on(kit, "g", "k:J.2")
    yield kit
    off(kit, "s:A.1", "z:X.1", "s:B.1")
    without(kit, "b", "k")
    kit.net("c", "power", "z:X.1", "s:A.1")
    on(kit, "o", "s:B.1")
    yield kit


# ------------------------------------------------------------------------------------------------ currents
@case("too_much_current", "gives 2 A. Lower the limits, or change it", 10)
def more_than_what_the_battery_gives():
    kit = fed(board("a", amps=5), amps=2)
    yield kit
    yield kit.set("l1", max_a=1.5)


def two_ports(amps):
    """A board of 5 A by each of two pins that are one line inside, and what hangs from each one."""
    ports = board("p", *(pin(f"{x}.1", "power", "power_out", 5, None, 5) for x in "PQ"), links=[("power", "P.1", "Q.1")], volts=(10, 50), amps=5)
    return Kit(b=battery(), p=ports, l=board("l", volts=(3, 6), amps=amps), k="l").net("v", "power", "b:X.1", "p:J.1").net("x", "power", "p:P.1", "l:J.1").net("y", "power", "p:Q.1", "k:J.1").net("g", "ground", "b:X.2", "p:J.2", "l:J.2", "k:J.2")


@case("too_much_current", "say in its part what goes in by each pin", 14)
def a_driver_that_does_not_say_by_which_pin():
    d = part("d", "foc_driver", [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("L.1", "power", "power_in")], volts=(3, 35), amps=2)
    kit = Kit(b=battery(volts=(12, 12)), d=d, c=board("c", pin("K.1", "power", "power_out", 3.3, None, 0.3), volts=(7, 30), amps=0.5)).net("v", "power", "b:X.1", "d:J.1", "c:J.1")
    yield kit.net("l", "power", "c:K.1", "d:L.1").net("g", "ground", "b:X.2", "d:J.2", "c:J.2")
    kit.parts["d"]["pins"][0]["max_a"], kit.parts["d"]["pins"][2]["max_a"] = 2, 0.01
    yield kit


@case("too_much_current", "write in its part what they give together", 10)
def what_two_ports_give_together():
    kit = two_ports(4)
    yield kit
    kit.parts["p"]["shared_limits"] = [{"id": "both", "name": text("Its ports"), "pins": ["P.1", "Q.1"], "max_a": figure(10)}]
    yield kit


@case("too_much_current", "Count on 5 A between them all", 10)
def what_two_ports_give_between_them():
    yield two_ports(4)
    yield two_ports(2)


@case("too_much_current", "Lower the limits, or put a bigger one", 8)
def a_fuse_at_the_edge():
    kit = Kit(b=battery(), f="fuse-ato-30a", l=board(amps=28)).net("v", "power", "b:X.1", "f:IN.1").net("w", "power", "f:OUT.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    yield kit.set("l", max_a=20)


@case("too_much_current", "Share it out, or feed what goes after it by another way", 10)
def a_board_that_hands_on_more_than_what_gets_in():
    chain = part("c", "servo_bus", [pin("J.1", "power", "power_in", max_a=3), pin("J.2", "ground", "power_in", 0), pin("K.1", "power", "power_in", max_a=3)], ("power", "J.1", "K.1"), volts=(4, 6), amps=2)
    kit = Kit(b=battery(volts=(5, 5)), a=chain, z="c").net("v", "power", "b:X.1", "a:J.1").net("w", "power", "a:K.1", "z:J.1").net("g", "ground", "b:X.2", "a:J.2", "z:J.2")
    yield kit
    off(kit, "a:K.1", "z:J.1")
    on(kit, "v", "z:J.1")
    yield kit


@case("too_much_current", "feed the end of the row by another way", 10)
def a_row_of_servos_that_hand_on_more_than_they_let_through():
    who = [f"s{i}" for i in range(5)]
    kit = Kit(b=battery(volts=(5, 5)), c=board("c", pin("K.1", "servo", "bidir", 3.3, 5.5), volts=(4, 6), amps=0.1), **{x: "xl330-m288-t" for x in who}).net("v", "power", "b:X.1", "c:J.1", "s0:TTL-A.2").net("g", "ground", "b:X.2", "c:J.2", "s0:TTL-A.1").net("d", "servo", "c:K.1", "s0:TTL-A.3")
    for i, x in enumerate(who):
        kit.set(x, servo_id=i + 1, max_a=1)
    for a, b in zip(who, who[1:]):
        for n, (net, function) in enumerate((("g", "ground"), ("v", "power"), ("d", "servo")), 1):
            kit.net(f"{net}_{b}", function, f"{a}:TTL-B.{n}", f"{b}:TTL-A.{n}")
    yield kit
    off(kit, "s1:TTL-B.2", "s2:TTL-A.2")
    on(kit, "v", "s2:TTL-A.2")
    yield kit


@case("too_much_current", "Leave out the one that takes less", 12)
def two_pins_that_do_not_take_the_same():
    wide = part("l", "mcu_board", [pin("J.1", "power", "power_in", max_a=1), pin("J.2", "ground", "power_in", 0), pin("J.3", "power", "power_in", max_a=20)], ("power", "J.1", "J.3"), volts=(3, 50), amps=8)
    kit = Kit(b=battery(), l=wide).net("v", "power", "b:X.1", "l:J.1", "l:J.3").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    off(kit, "l:J.1")
    yield kit


def robot(told=None, gives=20, takes=30):
    kit = right.phases(Kit(b=battery(), d=driver(amps=gives), m=motor(amps=takes)).set("d", max_a=5).fed("d"))
    return kit if told is None else kit.set("d", max_phase_a=told)


@case("too_much_current", "Tell it less.", 10)
def a_driver_told_more_than_it_gives():
    yield robot(told=25)
    yield robot(told=20)


@case("too_much_current", "Tell the driver to give less, in its firmware and here", 10)
def a_driver_that_gives_more_than_what_the_motor_takes():
    yield robot(told=15, takes=5)
    yield robot(told=5, takes=5)


@case("too_much_current", "tell the driver how much to give, in its firmware and here", 10)
def a_driver_that_nobody_has_told():
    yield robot(takes=5)
    yield robot(told=5, takes=5)


@case("too_much_current", "it is taken to stand 2.2 A in the open (PowerStream, assumed). Use a thicker one", None)
def a_wire_too_thin():
    def drawn(awg):
        return fed(board("a", amps=8)).wire("v", "b:X.1", "l1:J.1", awg).wire("g", "b:X.2", "l1:J.2", 14)
    yield drawn(26)
    yield drawn(14)


@case("too_much_current", "wires may carry more than what they take", None)
def two_wires_too_thin():
    def drawn(awg):
        return fed(board("a", amps=8), "a", amps=20).wired(awg)
    yield drawn(26)
    yield drawn(14)


@case("too_much_current", "Use a thicker one, or tell the driver how much", None)
def phases_too_thin():
    def drawn(**told):
        return robot(gives=20).set("d", **told).wired(14, only=("v", "g")).wired(24, only=("a1", "a2", "a3"))
    yield drawn()
    yield drawn(max_phase_a=1.5)


@case("breaks_too_much", "Make it open the coil of a contactor", 10)
def a_stop_that_breaks_too_much():
    """A contactor of 40 A in its place, and the stop on its coil."""
    kit = Kit(b=battery(volts=(12, 12)), s=two_ways("stop", "estop", "control", 125, 0.55), l=board(amps=20)).net("v", "power", "b:X.1", "s:A.1").net("w", "power", "s:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    coil = part("contactor", "switch", [pin("C.1", "power", "power_in", 12, 14), pin("C.2", "ground", "power_in", 0), pin("A.1", "power", "passive", None, 60, 40), pin("B.1", "power", "passive", None, 60, 40)],
                ("power", "A.1", "B.1"), volts=(None, 60), amps=40)
    off(kit, "s:B.1")
    kit.put("k", coil).net("c", "power", "s:B.1", "k:C.1")
    on(kit, "v", "k:A.1")
    on(kit, "w", "k:B.1")
    on(kit, "g", "k:C.2")
    yield kit


# ------------------------------------------------------------------------------------------------ contacts, and what is left loose
def two_contacts(*beside):
    kit = Kit(b=battery(), e=two_ways("es", "estop", amps=40), s=two_ways("sw", "switch", amps=40), l=board(amps=20)).net("g", "ground", "b:X.2", "l:J.2")
    if beside:
        return kit.net("v", "power", "b:X.1", "e:A.1", "s:A.1").net("w", "power", "e:B.1", "s:B.1", "l:J.1")
    return kit.net("v", "power", "b:X.1", "s:A.1").net("u", "power", "s:B.1", "e:A.1").net("w", "power", "e:B.1", "l:J.1")


@case("own_switch_in_parallel", "Put «e» after «s», one behind the other, and not beside", 10)
def a_stop_beside_the_main_switch():
    yield two_contacts("beside")
    yield two_contacts()


@case("own_switch_in_parallel", "Take that wire to one side of it alone", None)
def a_wire_that_goes_round_a_stop():
    """The line has one name on both sides, and only its wires say what is on each one."""
    for ways in ((("b:X.1", "e:A.1"), ("e:B.1", "l:J.1"), ("b:X.1", "e:B.1")), (("b:X.1", "e:A.1"), ("e:B.1", "l:J.1"))):
        kit = Kit(b=battery(), e=two_ways("es", "estop", amps=40), l=board(amps=20)).net("v", "power", "b:X.1", "e:A.1", "e:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wire("g", "b:X.2", "l:J.2", 10)
        for one, other in ways:
            kit.wire("v", one, other, 10)
        yield kit


@case("too_much_current", "go back by 2 wires", None)
def two_thin_wires_in_the_minus():
    kit = Kit(b=battery(), l=board(amps=20)).fed("l").wire("v", "b:X.1", "l:J.1", 10).wire("g", "b:X.2", "l:J.2", 22).wire("g", "b:X.2", "l:J.2", 22)
    yield kit
    for w in kit.design["wires"][1:]:
        w["awg"] = 14
    yield kit


@case("own_switch_in_parallel", "«f» protects nothing", None)
def a_fuse_with_a_wire_beside_it():
    kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=30), l=board()).net("v", "power", "b:X.1", "f:A.1", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    kit.wire("v", "b:X.1", "f:A.1", 12).wire("v", "f:B.1", "l:J.1", 12).wire("v", "f:A.1", "l:J.1", 12).wire("g", "b:X.2", "l:J.2", 12)
    yield kit
    kit.design["wires"][2].update({"from": "f:B.1", "path_mm": [kit.at("f:B.1"), kit.at("l:J.1")]})      # to one side of it alone
    yield kit


@case("own_switch_in_parallel", "cut the plus instead of the ground", 10)
def a_stop_in_the_minus_of_what_talks():
    """The driver has a ground for its signals, and it is the same one inside."""
    drv = part("drv", "foc_driver", [*[dict(p) for p in POWER], pin("K.1", "ground", "passive", 0), pin("K.2", "control", "in", 3.3, 5.5)], volts=(10, 51), amps=10)
    for cut in ("minus", "plus"):
        kit = Kit(b=battery(volts=(24, 24)), e=two_ways("es", "estop", amps=40), d=drv, c=board("c", pin("K.1", "control", "out", 3.3), volts=(5, 30)))
        if cut == "minus":
            kit.net("v", "power", "b:X.1", "d:J.1", "c:J.1").net("g", "ground", "b:X.2", "e:A.1", "c:J.2", "d:K.1").net("m", "ground", "e:B.1", "d:J.2")
        else:
            kit.net("v", "power", "b:X.1", "e:A.1", "c:J.1").net("w", "power", "e:B.1", "d:J.1").net("g", "ground", "b:X.2", "c:J.2", "d:J.2", "d:K.1")
        yield kit.net("s", "control", "c:K.1", "d:K.2")


@case("needed_pin_free", "Join d:J.2 to the ground, with a wire as thick as that of its plus")
def a_driver_whose_minus_comes_back_by_its_signals():
    drv = part("drv", "foc_driver", [*[dict(p) for p in POWER], pin("K.1", "ground", "passive", 0), pin("K.2", "control", "in", 3.3, 5.5)], volts=(10, 51), amps=10)
    drv["connectors"][0]["family"] = "XT30"
    drv["pins"][1]["needed"] = False
    kit = Kit(b=battery(volts=(24, 24)), d=drv, c=board("c", pin("K.1", "control", "out", 3.3), volts=(5, 30))).net("v", "power", "b:X.1", "d:J.1", "c:J.1").net("g", "ground", "b:X.2", "c:J.2", "d:K.1").net("s", "control", "c:K.1", "d:K.2")
    yield kit
    on(kit, "g", "d:J.2")
    yield kit


@case("no_supply", "Join it to the voltage that its sheet says")
def an_encoder_that_nobody_feeds():
    m = part("m", "motor", [pin("M.1", "phase", "passive", max_a=5), pin("M.2", "phase", "passive", max_a=5), pin("E.1", "power", "power_in", None, 20), pin("E.2", "ground", "passive", 0), pin("E.3", "gpio", "out", None, 20)], amps=5)
    d = board("d", pin("M.1", "phase", "out", None, None, 5), pin("M.2", "phase", "out", None, None, 5), kind="foc_driver", volts=(3, 30), amps=5)
    kit = Kit(b=battery(volts=(5, 5)), d=d, m=m, c=board("c", pin("K.1", "gpio", "in", 5, 5.5), volts=(4, 6), amps=0.1)).net("v", "power", "b:X.1", "d:J.1", "c:J.1").net("g", "ground", "b:X.2", "d:J.2", "c:J.2", "m:E.2")
    yield kit.net("p", "phase", "d:M.1", "m:M.1").net("q", "phase", "d:M.2", "m:M.2").net("e", "gpio", "m:E.3", "c:K.1")
    on(kit, "v", "m:E.1")
    yield kit


@case("needed_pin_free", "Join z:X.2 too")
def a_battery_of_two_with_its_minus_loose():
    kit = Kit(b=battery("one", (9, 12.6), 30, 11.1), z="one", l=board("l", volts=(16, 30), amps=5)).net("v", "power", "b:X.1", "l:J.1").net("m", "power", "b:X.2", "z:X.1")
    yield kit.net("g", "ground", "l:J.2")
    on(kit, "g", "z:X.2")
    yield kit


@case("needed_pin_free", "Take it from s:J.3 (J.3) to the pin of the board that commands it")
def a_servo_that_nobody_commands():
    servo = part("servo", "servo_bus", [*({**p} for p in POWER), pin("J.3", "pwm", "in", None, 6)], volts=(4.8, 6), amps=0.6)
    kit = Kit(b=battery(volts=(5, 5)), c=board("c", pin("K.1", "pwm", "out", 3.3, 3.6), volts=(4, 6), amps=0.2), s=servo).net("v", "power", "b:X.1", "c:J.1", "s:J.1").net("g", "ground", "b:X.2", "c:J.2", "s:J.2")
    yield kit
    yield kit.net("p", "pwm", "c:K.1", "s:J.3")


@case("supply_on_another_line", "look at whether another wire of that plug is changed over too")
def a_supply_pin_on_a_line_of_data():
    kit = Kit(b=battery(volts=(5, 5)), a=board("a", pin("J.3", "uart", "out", 5, 5.5, role="tx"), volts=(4, 6)), z=board("z", pin("J.3", "uart", "in", None, 5.5, role="rx"), volts=(4, 6), amps=0.001))
    yield kit.net("v", "power", "b:X.1", "a:J.1").net("g", "ground", "b:X.2", "a:J.2", "z:J.2").net("d", "uart", "a:J.3", "z:J.1")
    off(kit, "z:J.1")
    on(kit, "v", "z:J.1")
    on(kit, "d", "z:J.3")
    yield kit


@case("no_supply", "the supply goes into the anode")
def a_diode_the_other_way_round():
    kit = Kit(b=battery(), d=one_way(), l=board()).net("v", "power", "b:X.1", "d:K.1").net("w", "power", "d:A.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    off(kit, "b:X.1", "l:J.1", "d:K.1", "d:A.1")
    yield kit.net("v", "power", "b:X.1", "d:A.1").net("w", "power", "d:K.1", "l:J.1")


@case("no_supply", "goes to the minus of the battery")
def a_diode_of_the_minus_the_other_way_round():
    kit = Kit(b=battery(), d=one_way(), l=board()).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "d:A.1").net("h", "ground", "d:K.1", "l:J.2")
    yield kit
    off(kit, "d:K.1", "d:A.1", "b:X.2", "l:J.2")
    yield kit.net("g", "ground", "b:X.2", "d:K.1").net("h", "ground", "d:A.1", "l:J.2")


def pulled(sensors: int, ohm: float, volts: float):
    """A computer of 3.3 V, with its own pull-ups, and sensors with theirs, that say no level."""
    kit = Kit(b=battery(volts=(5, 5)), q=battery("other", (volts, volts)), h=board("host", *({**p, "max_v": 3.3} for p in I2C), volts=(3, 5.5), i2c={"default_address": 0, "addresses": [], "pullup_ohm": 1800}))
    who = [f"s{i}" for i in range(sensors)]
    for i, x in enumerate(who):
        kit.put(x, board(f"sensor{i}", *({**p, "level_v": None, "max_v": 5.5} for p in I2C), kind="imu", volts=(3, 5.5), amps=0.01, i2c={"default_address": 0x40 + i, "addresses": [0x40 + i], "pullup_ohm": ohm}))
    kit.net("v", "power", "b:X.1", "h:J.1").net("w", "power", "q:X.1", *(f"{x}:J.1" for x in who)).net("g", "ground", "b:X.2", "q:X.2", "h:J.2", *(f"{x}:J.2" for x in who))
    return kit.net("sda", "i2c", "h:J.3", *(f"{x}:J.3" for x in who)).net("scl", "i2c", "h:J.4", *(f"{x}:J.4" for x in who))


@case("level_too_high", "with 3.3 V or less, if its sheet allows it")
def a_sensor_at_5_v_that_pulls_the_bus_of_a_computer_of_3v3():
    yield pulled(1, 4700, 5)
    yield pulled(1, 4700, 3.3)


@case("i2c_no_pullup", "until there are at least 0.97")
def too_many_pull_ups():
    yield pulled(4, 4700, 3.3)
    kit = pulled(4, 4700, 3.3)
    for i in (1, 2, 3):
        kit.parts[f"sensor{i}"]["electrical"]["i2c"]["pullup_ohm"] = None
    yield kit


@case("no_supply", "Take it off the ground")
def a_regulator_with_its_enable_on_the_ground():
    r = part("r", "regulator", [*({**p} for p in regulator()["pins"]), {**pin("K.1", "control", "in", None, 40), "name": "EN"}], ("ground", "I.2", "O.2"), volts=(6, 36), amps=3, efficiency=figure(0.9))
    kit = Kit(b=battery(), r=r, l=board("l", volts=(4, 6), amps=0.1)).net("v", "power", "b:X.1", "r:I.1").net("o", "power", "r:O.1", "l:J.1").net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "l:J.2", "r:K.1")
    yield kit
    off(kit, "r:K.1")
    yield kit


def by_the_usb(gauge, minus=None):
    """A computer and the board of the servos, each one with its regulator, the ground of a signal between the two, of this gauge, and the minus of the second regulator by a wire of that one."""
    kit = Kit(b=battery(volts=(11, 12)), r=regulator("small", efficiency=figure(0.9)), big=regulator("big", amps=8, efficiency=figure(0.9)), pc=board("pc", pin("U.1", "ground", "passive", 0), volts=(4, 6), links=(("ground", "J.2", "U.1"),)),
              s=board("s", pin("U.1", "ground", "passive", 0), volts=(4, 6), amps=6, links=(("ground", "J.2", "U.1"),))).net("v", "power", "b:X.1", "r:I.1", "big:I.1").net("five", "power", "r:O.1", "pc:J.1").net("servos", "power", "big:O.1", "s:J.1")
    kit.net("g", "ground", "b:X.2", "r:I.2", "r:O.2", "pc:J.2", "pc:U.1", "s:U.1", "s:J.2", "big:O.2", *(["big:I.2"] if minus else []))
    for net, a, b in (("v", "b:X.1", "r:I.1"), ("v", "b:X.1", "big:I.1"), ("five", "r:O.1", "pc:J.1"), ("servos", "big:O.1", "s:J.1"), ("g", "b:X.2", "r:I.2"), ("g", "r:O.2", "pc:J.2"), ("g", "s:J.2", "big:O.2")):
        kit.wire(net, a, b, 12)
    kit.wire("g", "pc:U.1", "s:U.1", gauge)
    return kit.wire("g", "b:X.2", "big:I.2", minus) if minus else kit


@case("own_switch_in_parallel", "Put it in the plus that feeds it, after the fuse")
def a_stop_that_only_turns_the_computer_off():
    for of_the_motors in (False, True):
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=60), e=two_ways("e", "estop", amps=60), m=board("mover", kind="foc_driver"), c=board()).net("bat", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "m:J.2", "c:J.2")
        yield kit.net("v", "power", "f:B.1", "e:A.1", "c:J.1" if of_the_motors else "m:J.1").net("w", "power", "e:B.1", "m:J.1" if of_the_motors else "c:J.1")


@case("bus_lines_crossed", "Change the two wires over at one end", None)
def a_transceiver_with_its_two_wires_changed_over():
    for one, two in (("t:S.2", "t:S.1"), ("t:S.1", "t:S.2")):
        kit = Kit(b=battery(volts=(5, 5)), m=board("m", pin("S.1", "can", "out", 3.3, 3.6, role="tx"), pin("S.2", "can", "in", 3.3, 3.6, role="rx"), volts=(3, 5.5)),
                  t=board("t", pin("S.1", "can", "in", 3.3, 3.6, role="tx"), pin("S.2", "can", "out", 3.3, 3.6, role="rx"), kind="can_transceiver", volts=(3, 5.5)))
        yield kit.net("v", "power", "b:X.1", "m:J.1", "t:J.1").net("g", "ground", "b:X.2", "m:J.2", "t:J.2").net("tx", "can", "m:S.1", one).net("rx", "can", "m:S.2", two)


@case("supply_out_of_range", "Swap the two wires of what gives it")
def the_battery_of_under_the_ground_the_other_way_round():
    for plus, minus in (("low:X.2", "low:X.1"), ("low:X.1", "low:X.2")):
        kit = Kit(b=battery(volts=(9, 12.6)), low=battery("low", volts=(9, 12.6)), f=two_ways("f", "fuse"), h=two_ways("h", "fuse"), a=board("amp", pin("V.1", "power", "power_in", -12, None, 1), volts=(8, 15)))
        yield kit.net("p", "power", "b:X.1", "f:A.1").net("q", "power", "f:B.1", "a:J.1").net("n", "power", minus, "h:A.1").net("m", "power", "h:B.1", "a:V.1").net("g", "ground", "b:X.2", plus, "a:J.2")


@case("own_switch_in_parallel", "or use the way in that has the diode alone")
def a_module_that_goes_round_its_own_diode():
    d = part("d", "connector", [pin(p, "power", "passive", None, 45, 30) for p in ("D.1", "D.2", "D.3")], ("power", "D.1", "D.3"), ("power", "D.1", "D.2", "one_way"), volts=(None, 45), amps=30)
    for more in (["d:D.3"], []):
        yield Kit(b=battery(), d=d, f=two_ways("f", "fuse"), l=board()).net("a", "power", "b:X.1", "f:A.1").net("v", "power", "f:B.1", "d:D.1").net("r", "power", "d:D.2", *more, "l:J.1").net("g", "ground", "b:X.2", "l:J.2")


@case("too_much_current", "Put one of 7 A or less where that wire begins, or use a wire that takes 30 A", None)
def a_thin_wire_after_a_big_fuse():
    for awg, second in ((22, None), (22, 7), (12, None)):
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=30), l=board(amps=1), h=two_ways("h", "fuse", amps=second or 30)).net("a", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "l:J.2").wire("a", "b:X.1", "f:A.1", 10).wire("g", "b:X.2", "l:J.2", 10)
        yield kit.net("v", "power", "f:B.1", "h:A.1").net("w", "power", "h:B.1", "l:J.1").wire("v", "f:B.1", "h:A.1", 10).wire("w", "h:B.1", "l:J.1", awg)


@case("short_circuit", "Swap the two wires of «low», and no other ones")
def a_stack_with_one_the_other_way_round():
    for plus, minus in (("low:X.2", "low:X.1"), ("low:X.1", "low:X.2")):
        kit = Kit(low=battery("low", volts=(9, 12.6)), top=battery("top", volts=(9, 12.6)), f=two_ways("f", "fuse"), l=board(volts=(15, 30)))
        yield kit.net("t", "power", "top:X.1", "f:A.1").net("v", "power", "f:B.1", "l:J.1").net("mid", "power", "top:X.2", plus).net("g", "ground", minus, "l:J.2")


@case("short_circuit", "Turn it, or put its wires in the opposite order")
def a_plug_of_four_ways_the_other_way_round():
    ways = (("ground", "power_in", 0), ("power", "power_in", None), ("rs485", "bidir", None), ("rs485", "bidir", None))
    for turned in (True, False):
        talker, servo = (part(x, k, [pin(f"P.{i}", f, t, v, 14 if f == "power" else None, role=[None, None, "dp", "dm"][i - 1]) for i, (f, t, v) in enumerate(ways, 1)], volts=(10, 14), amps=1) for x, k in (("u", "can_transceiver"), ("s", "servo_bus")))
        kit = Kit(b=battery(volts=(12, 12)), f=two_ways("f", "fuse"), u=talker, s=servo, t="s").net("a", "power", "b:X.1", "f:A.1")
        for (net, f, *pins), way in zip((("g", "ground", "b:X.2"), ("v", "power", "f:B.1"), ("dp", "rs485"), ("dm", "rs485")), (4, 3, 2, 1) if turned else (1, 2, 3, 4)):
            i = ("g", "v", "dp", "dm").index(net) + 1
            kit.net(net, f, *pins, f"u:P.{i}", f"t:P.{i}", f"s:P.{way}")
        yield kit


@case("no_common_ground", "and its way in to the plus of «top», with its fuse")
def a_regulator_on_the_one_of_below():
    for ground, way in (("n", "g"), ("g", "tf")):
        kit = Kit(low=battery("low", volts=(9, 12.6)), top=battery("top", volts=(9, 12.6)), r=regulator(), l=board(volts=(4, 6)), f=two_ways("f", "fuse"), h=two_ways("h", "fuse"), fan=board("fan", volts=(8, 14)), m=two_ways("m", "fuse"),
                  low_fan=board("low_fan", volts=(8, 14)))
        lines = {"tf": ["f:B.1", "fan:J.1"], "g": ["low:X.1", "top:X.2", "l:J.2", "fan:J.2", "m:A.1"], "n": ["low:X.2", "low_fan:J.2"]}
        lines[ground].append("r:I.2")
        lines[way].append("h:A.1")
        for net, f in (("tf", "power"), ("g", "ground"), ("n", "ground")):
            kit.net(net, f, *lines[net])
        yield kit.net("t", "power", "top:X.1", "f:A.1").net("i", "power", "h:B.1", "r:I.1").net("five", "power", "r:O.1", "l:J.1").net("lf", "power", "m:B.1", "low_fan:J.1")


@case("too_much_current", "side by side, may come back 20.0 A", None)
def two_thin_wires_side_by_side_in_the_ground():
    for awg in (22, 14):
        hub = part("hub", "distribution", [pin(f"P.{i}", "ground", "passive", 0) for i in (1, 2, 3)], ("ground", "P.1", "P.2", "P.3"), amps=50)
        kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=30), l=board(amps=20), h=hub, i="hub").net("a", "power", "b:X.1", "f:A.1").wire("a", "b:X.1", "f:A.1", 8).net("v", "power", "f:B.1", "l:J.1").wire("v", "f:B.1", "l:J.1", 8)
        kit.net("g", "ground", "b:X.2", "l:J.2", *(f"{x}:P.{i}" for x in "hi" for i in (1, 2, 3))).wire("g", "b:X.2", "h:P.1", 8).wire("g", "l:J.2", "i:P.1", 8)
        yield kit.wire("g", "h:P.2", "i:P.2", awg).wire("g", "h:P.3", "i:P.3", awg)


def charging(full=16.8, amps=2, switch=True, fuse=30, before=True):
    """A battery and its charger, by a switch and a fuse; `before`: on the side of the battery of the diode there is before what it feeds, or on the other."""
    b = battery(volts=(12, 16.8))
    b["electrical"]["max_charge_a"] = figure(5)
    ch = part("ch", "charger", [pin("O.1", "power", "power_out", full, None, amps), pin("O.2", "ground", "passive", 0)], amps=amps)
    d = part("d", "connector", [pin("A.1", "power", "passive", None, 50, 30), pin("K.1", "power", "passive", None, 50, 30)], ("power", "A.1", "K.1", "one_way"), volts=(None, 50), amps=30)
    kit = Kit(b=b, f=two_ways("f", "fuse", amps=30), x=two_ways("x", "fuse", amps=fuse), ch=ch, d=d, l=board(volts=(10, 40))).net("bat", "power", "b:X.1", "f:A.1").net("g", "ground", "b:X.2", "l:J.2", "ch:O.2")
    if switch:
        kit.put("s", two_ways("s", "switch", amps=60)).net("c", "power", "ch:O.1", "s:A.1").net("e", "power", "s:B.1", "x:A.1")
    else:
        kit.net("c", "power", "ch:O.1", "x:A.1")
    return kit.net("v", "power", "f:B.1", "d:A.1", *(["x:B.1"] if before else [])).net("w", "power", "d:K.1", "l:J.1", *([] if before else ["x:B.1"]))


@case("supply_out_of_range", "Use the charger of that battery: of its chemistry and of its number of cells")
def the_charger_of_another_battery():
    yield charging(25.2)
    yield charging()


@case("too_much_current", "Set the charger to that, or use one that gives less")
def a_charger_of_too_much_current():
    yield charging(amps=10)
    yield charging(amps=5)


@case("too_much_current", "Put one that takes them, or use a charger that gives less")
def a_charger_through_a_small_fuse():
    yield charging(amps=4, fuse=3)
    yield charging(amps=4, fuse=5)


@case("supplies_in_parallel", "Put a switch or a plug between them")
def a_charger_that_nothing_takes_off():
    yield charging(switch=False)
    yield charging()


@case("needed_pin_free", "Join it to the line of «b», before any diode")
def a_charger_after_the_diode():
    yield charging(before=False)
    yield charging()


def stopping(latch="s:A.1", drivers=("K.2",)):
    """A stop, a button and a contactor that holds itself with a contact of its own, that goes from this pin; and a driver on each of these sides of its contact, or on the line before it."""
    k = part("k", "switch", [*(pin(f"K.{i}", "power", "passive", None, 60, 40) for i in (1, 2, 3)), pin("X.1", "control", "passive", None, 60, 5), pin("X.2", "control", "passive", None, 60, 5), pin("C.1", "power", "power_in", None, 60),
                             pin("C.2", "ground", "power_in", 0)], ("power", "K.1", "K.2"), ("power", "K.1", "K.3"), ("control", "X.1", "X.2"), volts=(None, 60), amps=40)
    for link, at in zip(k["links"], ("on", "rest", "on")):
        link["position"] = at
    kit = Kit(b=battery(), f=two_ways("f", "fuse", amps=60), e=two_ways("e", "estop", "control"), s=two_ways("s", "switch", "control"), k=k).net("bat", "power", "b:X.1", "f:A.1")
    lines = {"v": ["f:B.1", "e:A.1", "k:K.1"], "t": ["e:B.1", "s:A.1"], "coil": ["s:B.1", "k:C.1", "k:X.2"], "g": ["b:X.2", "k:C.2"]}
    next(pins for pins in lines.values() if latch in pins).append("k:X.1")
    for i, side in enumerate(drivers):
        kit.put(f"m{i}", board("mover", kind="foc_driver"))
        lines["g"].append(f"m{i}:J.2")
        lines.setdefault("v" if side == "K.1" else side, [] if side == "K.1" else [f"k:{side}"]).append(f"m{i}:J.1")
    for net, pins in lines.items():
        kit.net(net.replace(".", ""), "ground" if net == "g" else "power", *pins)
    return kit


@case("too_much_current", "Use one that takes that, or take some of what comes back by there to another way", 10)
def a_small_plug_in_the_minus():
    for amps in (2, 10):
        yield Kit(b=battery(volts=(11, 12)), f=two_ways("fuse", "fuse"), t=two_ways("t", "connector", "ground", amps=amps), l=board(volts=(6, 30), amps=8)).net("a", "power", "b:X.1", "f:A.1").net(
            "v", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "t:A.1").net("h", "ground", "t:B.1", "l:J.2")


@case("own_switch_in_parallel", "Leave only the one of the fuse")
def a_holder_with_two_ways_between_two_lines():
    holder = part("holder", "fuse", [pin(f"D.{i}", "power", "passive", None, 60, 30) for i in (1, 2, 3)], ("power", "D.1", "D.3"), ("power", "D.1", "D.2"), volts=(None, 32), amps=10)
    kit = Kit(b=battery(volts=(11, 12)), x=holder, l=board(volts=(6, 30), amps=2)).net("a", "power", "b:X.1", "x:D.1").net("r", "power", "x:D.2", "x:D.3", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    off(kit, "x:D.3")
    yield kit


@case("own_switch_in_parallel", "beside the button that turns it on, and not round what turns it off")
def a_contactor_that_holds_itself_round_the_stop():
    yield stopping("e:A.1")
    yield stopping()


@case("own_switch_in_parallel", "Take it to k:K.2")
def a_driver_that_the_stop_turns_on():
    yield stopping(drivers=("K.3",))
    yield stopping()


@case("own_switch_in_parallel", "If it has to stop too, take it to the line that feeds «m0»")
def a_driver_that_the_stop_does_not_cut():
    yield stopping(drivers=("K.2", "K.1"))
    yield stopping(drivers=("K.2", "K.2"))


@case("needed_pin_free", "Join big:I.2 to the minus of what feeds it, with a wire as thick as that of its plus", None)
def the_minus_of_a_regulator_by_the_usb():
    yield by_the_usb(26)
    yield by_the_usb(26, 12)


@case("too_much_current", "Put a fuse in the plus, beside the battery")
def a_battery_with_no_fuse():
    kit = Kit(b=battery(cuts=None), l=board()).net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2")
    yield kit
    off(kit, "b:X.1")
    kit.put("f", two_ways("fuse", "fuse")).net("u", "power", "b:X.1", "f:A.1")
    on(kit, "v", "f:B.1")
    yield kit


def turned_on_by_a_stop(**settings):
    power = board("power", pin("K.1", "control", "in", 3.3, 5), pin("K.2", "control", "out", 3.3), own_switches=[{"id": "SW1", "pins": ["K.1", "K.2"]}])
    return Kit(b=battery(), p=power, s=two_ways("stop", "estop", "control", 125, 0.55)).set("p", **settings).fed("p").net("k", "control", "p:K.2", "s:A.1").net("z", "control", "s:B.1", "p:K.1")


@case("own_switch_in_parallel", "and leave it so")
def its_own_switch_closed():
    yield turned_on_by_a_stop(SW1=True)
    yield turned_on_by_a_stop(SW1=False)


@case("own_switch_in_parallel", "say in its settings that it is")
def its_own_switch_that_nobody_speaks_of():
    yield turned_on_by_a_stop()
    yield turned_on_by_a_stop(SW1=False)


@case("ground_rings", "leave one: that of the supply", None)
def a_ground_that_goes_back_by_two_ways():
    kit = fed(board("a"), board("c")).wired().wire("g", "l1:J.2", "l2:J.2", 24)
    yield kit
    kit.design["wires"].pop()
    yield kit


@case("needed_pin_free", "Put it between the two ends of what it has to cut")
def a_stop_joined_to_nothing():
    kit = turned_on_by_a_stop(SW1=False)
    off(kit, "s:A.1", "s:B.1")
    kit.design["nets"] = kit.design["nets"][:2]
    yield kit
    yield kit.net("k", "control", "p:K.2", "s:A.1").net("z", "control", "s:B.1", "p:K.1")


@case("needed_pin_free", "Join it to the other end of what it has to cut")
def a_stop_with_one_wire():
    kit = turned_on_by_a_stop(SW1=False)
    off(kit, "s:B.1", "p:K.1")
    yield kit
    yield kit.net("z", "control", "s:B.1", "p:K.1")


@case("needed_pin_free", "bus does not work without it. Join it as well")
def half_a_bus():
    kit = i2c_bus()
    off(kit, "l2:J.4", "l1:J.4")
    yield kit
    yield kit.net("scl", "i2c", "l1:J.4", "l2:J.4")


@case("needed_pin_free", "needs its pin «J.2» and it is not joined to anything")
def a_ground_that_is_not_joined():
    kit = fed(board("a"), board("c"))
    off(kit, "l2:J.2")
    yield kit
    on(kit, "g", "l2:J.2")
    yield kit


# ------------------------------------------------------------------------------------------------ lines and wires
@case("pin_in_two_nets", "If they are one line, make them one")
def a_pin_on_two_lines():
    kit = fed(board("a"), board("c"))
    off(kit, "l2:J.1")
    kit.net("w", "power", "b:X.1", "l2:J.1")
    yield kit
    off(kit, "l2:J.1")
    kit.design["nets"] = [n for n in kit.design["nets"] if n["id"] != "w"]
    on(kit, "v", "l2:J.1")
    yield kit


@case("wire_off_its_net", "which is not on that line", None)
def a_wire_to_another_line():
    kit = fed(board("a", pin("J.3", "gpio", "in", 3.3, 3.6))).wired().wire("v", "b:X.1", "l1:J.3")
    yield kit
    kit.design["wires"].pop()
    yield kit


@case("wire_off_its_net", "wires go to pins that are not on their line", None)
def two_wires_to_another_line():
    kit = fed(board("a", pin("J.3", "gpio", "in", 3.3, 3.6))).wired().wire("v", "b:X.1", "l1:J.3").wire("g", "b:X.2", "l1:J.3")
    yield kit
    del kit.design["wires"][-2:]
    yield kit


@case("net_not_wired", "Draw the ones that are missing", None)
def a_line_with_a_wire_missing():
    kit = fed(board("a")).wired(only=("g",))
    yield kit
    yield kit.wired(only=("v",))


@case("net_not_wired", "2 lines are missing wires", None)
def two_lines_with_wires_missing():
    kit = fed(board("a"), board("c")).wire("v", "b:X.1", "l1:J.1").wire("g", "b:X.2", "l1:J.2")
    yield kit
    yield kit.wire("v", "b:X.1", "l2:J.1").wire("g", "b:X.2", "l2:J.2")


@case("wire_off_its_contact", "A wire does not get to its contacts", None)
def a_wire_that_does_not_get_there():
    kit = fed(board("a")).wired()
    path = kit.design["wires"][0]["path_mm"]
    kit.design["wires"][0]["path_mm"] = [path[0], [x - 20 for x in path[1]]]
    yield kit
    kit.design["wires"][0]["path_mm"] = path
    yield kit


@case("wire_off_its_contact", "The wire «w0» is drawn nearer to l1:J.2, of another line,", None)
def a_wire_drawn_in_the_hole_of_another_line():
    kit = fed(board("a")).wired()
    wire = kit.design["wires"][0]
    path, wire["path_mm"] = wire["path_mm"], [wire["path_mm"][0], kit.at("l1:J.2")]
    yield kit
    wire["path_mm"] = path
    yield kit


@case("wire_off_its_contact", "2 ends of wires are drawn nearer to a contact of another line", None)
def two_wires_drawn_each_in_the_hole_of_the_other():
    kit = fed(board("a")).wired()
    one, other = kit.design["wires"][:2]
    ends = [[a, d] for (a, _), (_, d) in ((one["path_mm"], other["path_mm"]), (other["path_mm"], one["path_mm"]))]
    was = [w["path_mm"] for w in (one, other)]
    one["path_mm"], other["path_mm"] = ends
    yield kit
    one["path_mm"], other["path_mm"] = was
    yield kit


@case("contact_in_the_air", "Correct where the connector is")
def a_connector_away_from_its_part():
    kit = fed(board("a"))
    at = kit.parts["a"]["connectors"][0]["at"]
    kit.parts["a"]["connectors"][0]["at"] = [at[0] + 60, at[1], at[2]]
    yield kit
    kit.parts["a"]["connectors"][0]["at"] = at
    yield kit


@case("bend_too_tight", "The wire «w0» bends to 2.1 mm", None)
def a_bend_too_tight():
    kit = fed(board("a")).wired()
    (a, b), wire = kit.design["wires"][0]["path_mm"], kit.design["wires"][0]
    up = [a[0], a[1], a[2] + 60]
    wire["path_mm"] = [a, up, [b[0], b[1], b[2] + 60], b]
    yield kit
    wire["path_mm"] = [a, b]
    yield kit


NOT_A_CHANGE = {
    "not_checkable": "it says what is not known, and there is nothing to change in the design: that each figure that is missing is said, `test_sweeps.py` looks at it",
}


class Advice(unittest.TestCase):
    maxDiff = None

    def looked(self, kit, awg):
        kit.__dict__.pop("findings", None)
        if awg is not None:
            kit.design["wires"] = []
            kit.wired(awg)
        return kit

    def test_done_what_it_says_nothing_is_left(self):
        sites, real, tried, with_names = {}, rules.found, set(), rules.named

        def found(*a, **k):
            f = real(*a, **k)
            sites[f["text"]["en"]] = sys._getframe(1).f_lineno
            return f

        def named(c, text, *more):
            """The same, with the name of each pin."""
            new = with_names(c, text, *more)
            sites[new["en"]] = sites["Do this first: " + new["en"]] = sites.get(text["en"])
            return new
        with mock.patch.object(rules, "found", found), mock.patch.object(rules, "named", named):
            for name, code, words, awg, make in CASES:
                with self.subTest(name):
                    states = make()
                    before = [f for f in self.looked(next(states), awg).findings if f["code"] == code and words in f["text"]["en"]]
                    self.assertTrue(before, f"nothing of {code} says «{words}»")
                    for f in before:                                # two names with nothing in between read as one
                        self.assertNotRegex(f["text"]["en"] + f["text"]["es"], "» «")
                    tried.update(sites[f["text"]["en"]] for f in before)
                    after = self.looked(next(states), awg)
                    self.assertEqual([(f["code"], f["text"]["en"]) for f in after.findings if f["level"] != "info" or f["code"] == code], [])
        with self.subTest("no finding without its case"):
            missing = collections.defaultdict(list)
            for function in ast.parse(inspect.getsource(rules)).body:
                if isinstance(function, ast.FunctionDef) and function.name not in NOT_A_CHANGE:
                    for call in ast.walk(function):
                        if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "found" and not any(call.lineno <= line <= call.end_lineno for line in tried):
                            missing[function.name].append(ast.unparse(call.args[0])[:140])
            self.assertEqual(dict(missing), {})

    def test_nobody_is_told_to_join_a_minus_to_a_plus(self):
        """Of each right design, each ground taken off: if it is asked to join it, the ones it names are joined to the ground of the others, and nothing is in a short circuit."""
        asked = 0
        for name, make in {**right.RIGHT, "stack": lambda: stack()}.items():
            whole = make()
            grounds = [(n["id"], p) for n in whole.design["nets"] for p in n["pins"] if any(p.split(":")[1] == q["id"] and q["function"] == "ground" for q in part_of(whole, p)["pins"])]
            for net, p in grounds:
                kit = make()
                kit.design["wires"] = []
                off(kit, p)
                for f in [f for f in self.looked(kit, 14).findings if f["code"] == "no_common_ground" and f["level"] == "error"]:
                    who = {a["id"] for a in f["at"] if a["kind"] == "component"}
                    free = {f"{x}:{q['id']}" for x in who for q in part_of(kit, f"{x}:")["pins"] if q["function"] == "ground"} - {p for n in kit.design["nets"] for p in n["pins"]}
                    if p not in free or net not in {n["id"] for n in kit.design["nets"]}:
                        continue
                    asked += 1
                    on(kit, net, p)
                    with self.subTest(name, pin=p):
                        self.assertNotIn("short_circuit", self.looked(kit, 14).codes())
                    off(kit, p)
        self.assertGreater(asked, 5)

    def test_only_the_one_that_is_turned_is_told_to_be_turned(self):
        """Of each right design, each part with its plus and its minus the other way round: it is an error, and the wires of no other one are to be changed."""
        turned = 0
        for name, make in {**right.RIGHT, "stack": lambda: stack()}.items():
            for x in [c["id"] for c in make().design["components"]]:
                kit = make()
                joined = {p for n in kit.design["nets"] for p in n["pins"]}
                ways = {f: [p for q in part_of(kit, f"{x}:")["pins"] if q["function"] == f and q["type"] == "power_in" and (p := f"{x}:{q['id']}") in joined] for f in ("power", "ground")}
                if len(ways["power"]) != 1 or len(ways["ground"]) != 1:
                    continue
                swap(kit, ways["power"][0], ways["ground"][0])
                turned += 1
                with self.subTest(name, part=x):
                    findings = self.looked(kit, 14).findings
                    self.assertTrue([f for f in findings if f["level"] == "error"])
                    self.assertNotIn("supply_on_another_line", {f["code"] for f in findings})
                    self.assertNotIn("level_too_high", {f["code"] for f in findings}, "what it gives over a ground that is on a plus is of no level shifter")
                    for f in findings:
                        if any(words in f["text"]["en"] for words in ("Swap the two wires", "Take its ground to the minus", "Take it to its supply")):
                            self.assertEqual({a["id"].split(":")[0] for a in f["at"] if a["kind"] in ("component", "pin")}, {x}, f["text"]["en"])
        self.assertGreater(turned, 20)


def part_of(kit, pin_):
    ident = next(c["part"] for c in kit.design["components"] if c["id"] == pin_.split(":")[0])
    return kit.parts.get(ident) or library.parts()[ident]


def stack():
    """Three batteries in series, with something on each one, on the two of above and on them all."""
    kit = Kit(b1=battery("cell", (9, 12.6), 30, 11.1), b2="cell", b3="cell", f1=board("fan", volts=(8, 16)), f2="fan", f3="fan", h=board("half", volts=(16, 30)), l=board("all", volts=(26, 40)))
    kit.net("v", "power", "b1:X.1", "f1:J.1", "h:J.1", "l:J.1").net("m", "power", "b1:X.2", "b2:X.1", "f1:J.2", "f2:J.1").net("n", "power", "b2:X.2", "b3:X.1", "f2:J.2", "f3:J.1", "h:J.2")
    return kit.net("g", "ground", "b3:X.2", "f3:J.2", "l:J.2")
