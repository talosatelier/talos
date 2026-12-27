"""Designs that are right, drawn by whoever tried to break the rules: none of them may get an error nor a warning. What each one says besides, with its
reason, is in `SAYS`: a line more here is a line that somebody reads for nothing."""
import copy

from .kit import I2C, POWER, UART, Kit, battery, board, driver, figure, motor, part, pin, regulator, two_ways

RIGHT = {}
CELL = dict(volts=(9, 12.6), amps=30, level=11.1)                   # a LiPo of three cells
PSU = dict(volts=(5.1, 5.1), amps=5)                                # the official supply of a Raspberry Pi


def right(make):
    RIGHT[make.__name__] = make
    return make


def diode(amps=5):
    return part("diode", "connector", [pin("A.1", "power", "passive", None, 50), pin("K.1", "power", "passive", None, 50)], ("power", "A.1", "K.1", "one_way"), volts=(None, 50), amps=amps)


def talker():
    """A small board with a serial port."""
    return board("talker", *UART, volts=(4.5, 5.5), amps=0.2)


def phases(kit, by="d", to="m"):
    for n in (1, 2, 3):
        kit.net(f"a{n}", "phase", f"{by}:X{n}.1", f"{to}:PH.{n}")
    return kit


# ------------------------------------------------------------------------------------------------ supplies
@right
def distribution_with_a_limit_in_each_branch():
    """45 A in all, 5 by each branch at most, and 4 on each one."""
    ways = [p for k in range(3) for p in (pin(f"O{k}.1", "power", "power_out", None, 60, 5), pin(f"O{k}.2", "ground", "passive", 0))]
    hub = part("hub", "distribution", [pin("I.1", "power", "power_in", None, 60, 45), pin("I.2", "ground", "power_in", 0), *ways],
               ("power", "I.1", *(f"O{k}.1" for k in range(3))), ("ground", "I.2", *(f"O{k}.2" for k in range(3))), volts=(5, 60), amps=45)
    kit = Kit(b=battery(), p=hub, a=board("load", amps=4), c="load", d="load").net("v", "power", "b:X.1", "p:I.1").net("g", "ground", "b:X.2", "p:I.2")
    for k, x in enumerate("acd"):
        kit.net(f"o{k}", "power", f"p:O{k}.1", f"{x}:J.1").net(f"og{k}", "ground", f"p:O{k}.2", f"{x}:J.2")
    return kit.wired(12)


@right
def box_of_fuses():
    """Four of 5 A, each one with its link, and 4 A by each one."""
    box = part("box", "distribution", [pin("I.1", "power", "passive", None, 60, 40), *(pin(f"O{k}.1", "power", "passive", None, 60, 5) for k in range(4))],
               *(("power", "I.1", f"O{k}.1") for k in range(4)), volts=(None, 60), amps=40)
    kit = Kit(b=battery(), p=box, a=board("load", amps=4), c="load", d="load", e="load").net("v", "power", "b:X.1", "p:I.1").net("g", "ground", "b:X.2", *(f"{x}:J.2" for x in "acde"))
    for k, x in enumerate("acde"):
        kit.net(f"o{k}", "power", f"p:O{k}.1", f"{x}:J.1")
    return kit.wired(12, only=[f"o{k}" for k in range(4)]).wired(8, only=("v", "g"))


@right
def terminal_strip():
    """Six ways of 15 A for the plus and six for the minus, fed by two of them, and three loads of 8 A."""
    strip = part("strip", "distribution", [pin(f"{s}{k}.1", f, "passive", *a) for s, f, a in (("P", "power", (None, 60, 15)), ("N", "ground", (0,))) for k in range(6)],
                 ("power", *(f"P{k}.1" for k in range(6))), ("ground", *(f"N{k}.1" for k in range(6))), volts=(None, 60), amps=60)
    kit = Kit(b=battery(), p=strip, a=board("load", amps=8), c="load", d="load").net("v", "power", "b:X.1", "p:P0.1", "p:P1.1").net("g", "ground", "b:X.2", "p:N0.1", "p:N1.1")
    for k, x in enumerate("acd", 2):
        kit.net(f"o{k}", "power", f"p:P{k}.1", f"{x}:J.1").net(f"n{k}", "ground", f"p:N{k}.1", f"{x}:J.2")
    return kit.wired(12)


@right
def two_ways_in_and_one_of_them_used():
    two = board("two", pin("K.1", "power", "power_in"), pin("K.2", "ground", "power_in", 0), links=[("ground", "J.2", "K.2")])
    two["pins"][0]["needed"] = False
    return Kit(b=battery(), l=two).net("v", "power", "b:X.1", "l:K.1").net("g", "ground", "b:X.2", "l:K.2").wired()


@right
def two_regulators_with_a_diode_each():
    kit = Kit(b=battery(), r1=regulator(efficiency=figure(0.9)), r2="reg", d1=diode(), d2="diode", l=board(volts=(4, 6), amps=2))
    kit.net("v", "power", "b:X.1", "r1:I.1", "r2:I.1").net("g", "ground", "b:X.2", "r1:I.2", "r2:I.2", "l:J.2")
    return kit.net("a", "power", "r1:O.1", "d1:A.1").net("c", "power", "r2:O.1", "d2:A.1").net("o", "power", "d1:K.1", "d2:K.1", "l:J.1").wired(16)


@right
def board_with_two_diodes_of_its_own():
    """Fed at once by its USB and by a battery."""
    either = part("either", "mcu_board", [pin("J.1", "power", "power_in", 5, 30), pin("J.2", "ground", "power_in", 0, needed=True), pin("U.1", "power", "power_in", 5, 5.5), pin("U.2", "ground", "passive", 0),
                                          pin("N.1", "power", "passive")], ("power", "J.1", "N.1", "one_way"), ("power", "U.1", "N.1", "one_way"), ("ground", "J.2", "U.2"), volts=(4.5, 30), amps=0.5)
    return Kit(b=battery(volts=(9, 12)), u=battery("usb", volts=(5, 5)), l=either).net("v", "power", "b:X.1", "l:J.1").net("us", "power", "u:X.1", "l:U.1") \
        .net("g", "ground", "b:X.2", "l:J.2").net("ug", "ground", "u:X.2", "l:U.2").wired()


@right
def two_batteries_in_series():
    """At 18 to 25.2 V, behind a fuse and a plug."""
    plug = part("plug", "connector", [pin(f"{s}.{n}", f, "passive", *a) for s in "AB" for n, f, a in ((1, "power", (None, 60, 30)), (2, "ground", (0,)))], ("power", "A.1", "B.1"), ("ground", "A.2", "B.2"),
                volts=(None, 60), amps=30)
    kit = Kit(b1=battery("cell", **CELL), b2="cell", f=two_ways("fuse", "fuse", amps=20), p=plug, l=board(volts=(16, 30), amps=5)).net("v", "power", "b1:X.1", "f:A.1").net("m", "power", "b1:X.2", "b2:X.1")
    return kit.net("w", "power", "f:B.1", "p:A.1").net("x", "power", "p:B.1", "l:J.1").net("g", "ground", "b2:X.2", "p:A.2").net("g2", "ground", "p:B.2", "l:J.2").wired(12)


@right
def fan_on_the_upper_battery_of_two():
    kit = Kit(b1=battery("cell", **CELL), b2="cell", fan=board("fan", volts=(8, 16), amps=1), l=board(volts=(16, 30), amps=1))
    return kit.net("v", "power", "b1:X.1", "fan:J.1", "l:J.1").net("m", "power", "b1:X.2", "b2:X.1", "fan:J.2").net("g", "ground", "b2:X.2", "l:J.2").wired(12)


@right
def split_supply():
    """+12 and -12 V, for a board that says that it takes them."""
    kit = Kit(b=battery("cell", (12, 12), 5), b2="cell", l=board("l", pin("J.3", "power", "power_in", -12), volts=(10, 14)))
    return kit.net("v", "power", "b:X.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2", "b2:X.1").net("n", "power", "b2:X.2", "l:J.3").wired()


@right
def isolated_converter():
    apart = part("apart", "regulator", [pin("I.1", "power", "power_in", needed=True), pin("I.2", "ground", "power_in", 0, needed=True), pin("O.1", "power", "power_out", 5, None, 2), pin("O.2", "ground", "passive", 0)],
                 volts=(9, 36), amps=2, efficiency=figure(0.85))
    kit = Kit(b=battery(), r=apart, l=board(volts=(4, 6))).net("v", "power", "b:X.1", "r:I.1").net("g", "ground", "b:X.2", "r:I.2")
    return kit.net("five", "power", "r:O.1", "l:J.1").net("g2", "ground", "r:O.2", "l:J.2").wired()


@right
def two_wires_for_each_pole():
    kit = Kit(b=battery(), l=board(amps=40)).fed("l")
    for net, a, b in (("v", "b:X.1", "l:J.1"), ("g", "b:X.2", "l:J.2")) * 2:
        kit.wire(net, a, b, 12)
    return kit


@right
def switch_and_fuse():
    kit = Kit(b=battery(), e=two_ways("sw", "switch", amps=30), f=two_ways("fuse", "fuse", amps=25), l=board(amps=20))
    return kit.net("v", "power", "b:X.1", "e:A.1").net("u", "power", "e:B.1", "f:A.1").net("w", "power", "f:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(10)


# ------------------------------------------------------------------------------------------------ grounds
@right
def ground_of_power_and_of_logic():
    """Joined at one point, the regulator."""
    kit = Kit(b=battery(amps=30), r=regulator(efficiency=figure(0.9)), d=driver(), m=motor(), l=board(volts=(4, 6))).set("d", max_phase_a=5, max_a=5)
    kit.net("v", "power", "b:X.1", "r:I.1", "d:J.1").net("five", "power", "r:O.1", "l:J.1").net("gp", "ground", "b:X.2", "d:J.2", "r:I.2").net("gs", "ground", "r:O.2", "l:J.2")
    return phases(kit).wired(14)


@right
def two_batteries_with_one_ground():
    """That of the motors and that of the logic."""
    kit = Kit(b=battery(), b2=battery("logic", volts=(5, 5), amps=10), d=driver(), l=board("lg", pin("S.1", "control", "out", 3.3, 3.6), volts=(4, 6)))
    return kit.net("v", "power", "b:X.1", "d:J.1").net("v5", "power", "b2:X.1", "l:J.1").net("g", "ground", "b:X.2", "b2:X.2", "d:J.2", "l:J.2").wired(14)


@right
def digital_isolator():
    """Two boards with nothing in common, that talk through it."""
    apart = part("iso", "can_transceiver", [pin(f"{s}.{n}", f, t, v, m, role=r, needed=n < 3) for s, talk in (("A", ("in", "rx")), ("B", ("out", "tx")))
                                            for n, f, t, v, m, r in ((1, "power", "power_in", 3.3, 5.5, None), (2, "ground", "power_in", 0, None, None), (3, "uart", talk[0], 3.3, 5.5, talk[1]))], volts=(3, 5.5), amps=0.01)
    kit = Kit(b=battery("one", (5, 5)), b2=battery("two", (5, 5)), a=talker(), c="talker", i=apart).net("v", "power", "b:X.1", "a:J.1", "i:A.1").net("g", "ground", "b:X.2", "a:J.2", "i:A.2")
    return kit.net("v2", "power", "b2:X.1", "c:J.1", "i:B.1").net("g2", "ground", "b2:X.2", "c:J.2", "i:B.2").net("s", "uart", "a:J.3", "i:A.3").net("t", "uart", "i:B.3", "c:J.4").wired()


def two_grounds(*pins):
    """A board of one's own with two GND pins, of which it is not written that they are joined."""
    return board("own", pin("K.1", "power", "power_out", 5, None, 1), pin("K.2", "ground", "passive", 0), *pins, volts=(6, 30), amps=0.5)


def feeds_a_sensor(host, sensor):
    return Kit(b=battery(), h=host, s=sensor).net("v", "power", "b:X.1", "h:J.1").net("g", "ground", "b:X.2", "h:J.2").net("v5", "power", "h:K.1", "s:J.1").net("g5", "ground", "h:K.2", "s:J.2")


@right
def two_grounds_not_said_to_be_joined():
    return feeds_a_sensor(two_grounds(), board("sn", volts=(4, 6), amps=0.1)).wired()


@right
def two_grounds_and_a_signal():
    return feeds_a_sensor(two_grounds(pin("K.3", "gpio", "in", 3.3, 3.6)), board("sn", pin("S.1", "gpio", "out", 3.3, 3.6), volts=(4, 6), amps=0.1)).net("s", "gpio", "s:S.1", "h:K.3").wired()


# ------------------------------------------------------------------------------------------------ contacts
@right
def stop_in_the_plus():
    kit = Kit(b=battery(), e=two_ways("es", "estop", amps=40), l=board(amps=20))
    return kit.net("v", "power", "b:X.1", "e:A.1").net("w", "power", "e:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(10)


@right
def stop_of_two_poles():
    """It cuts the plus and the minus."""
    two = part("e2", "estop", [pin(f"{s}{k}.1", "control", "passive", None, 60, 40) for k in (1, 2) for s in "AB"], ("control", "A1.1", "B1.1"), ("control", "A2.1", "B2.1"), volts=(None, 60), amps=40)
    kit = Kit(b=battery(), e=two, l=board(amps=20)).net("v", "power", "b:X.1", "e:A1.1").net("w", "power", "e:B1.1", "l:J.1")
    return kit.net("gb", "ground", "b:X.2", "e:A2.1").net("g", "ground", "e:B2.1", "l:J.2").wired(10)


def pwm_servo():
    return part("servo", "servo_bus", [*({**p} for p in POWER), pin("J.3", "pwm", "in", None, 6)], volts=(4.8, 6), amps=0.6)


def two_throws():
    """Its middle goes to one side or to the other, and never to both."""
    return part("two", "switch", [pin(p, "power", "passive", None, 60, 30) for p in ("A.1", "C.1", "B.1")], ("power", "A.1", "C.1"), ("power", "B.1", "C.1"), volts=(None, 60), amps=30)


@right
def one_battery_or_the_other():
    """A switch of two throws chooses which one feeds it all: they are never joined."""
    kit = Kit(b=battery(), z=battery("small", volts=(18, 25.2), amps=30), s=two_throws(), l=board(amps=20))
    return kit.net("v", "power", "b:X.1", "s:A.1").net("u", "power", "z:X.1", "s:B.1").net("w", "power", "s:C.1", "l:J.1").net("g", "ground", "b:X.2", "z:X.2", "l:J.2").wired(10)


@right
def two_batteries_with_a_switch_for_what_each_one_feeds():
    kit = Kit(b=battery(), z=battery("small", volts=(18, 25.2), amps=30), s=two_ways("sw", "switch", amps=30), t="sw", l=board(amps=20), m="board")
    kit.net("v", "power", "b:X.1", "s:A.1").net("u", "power", "z:X.1", "t:A.1").net("w", "power", "s:B.1", "l:J.1").net("x", "power", "t:B.1", "m:J.1")
    return kit.net("g", "ground", "b:X.2", "z:X.2", "l:J.2", "m:J.2").wired(10)


@right
def stop_after_the_main_switch():
    kit = Kit(b=battery(), s=two_ways("sw", "switch", amps=40), e=two_ways("es", "estop", amps=40), l=board(amps=20))
    return kit.net("v", "power", "b:X.1", "s:A.1").net("u", "power", "s:B.1", "e:A.1").net("w", "power", "e:B.1", "l:J.1").net("g", "ground", "b:X.2", "l:J.2").wired(10)


@right
def two_buttons_on_one_pin():
    """Either of them says the same: beside each other, they are right."""
    kit = Kit(b=battery(volts=(5, 5)), c=board("c", pin("K.1", "gpio", "in", 3.3, 3.6), volts=(4, 6)), s=two_ways("button", "switch", "gpio", 30, 1), t="button")
    return kit.net("v", "power", "b:X.1", "c:J.1").net("g", "ground", "b:X.2", "c:J.2", "s:B.1", "t:B.1").net("k", "gpio", "c:K.1", "s:A.1", "t:A.1").wired(18)


@right
def stop_of_both_poles_with_the_ground_of_the_signals():
    """The minus goes back by the signals too, and it does not matter: its other pole cuts the plus."""
    two = part("e2", "estop", [pin(f"{s}{k}.1", "control", "passive", None, 60, 40) for k in (1, 2) for s in "AB"], ("control", "A1.1", "B1.1"), ("control", "A2.1", "B2.1"), volts=(None, 60), amps=40)
    drv = part("drv", "foc_driver", [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True), pin("K.1", "ground", "passive", 0), pin("K.2", "control", "in", 3.3, 5.5)],
               ("ground", "J.2", "K.1"), volts=(10, 51), amps=10)
    kit = Kit(b=battery(), e=two, d=drv, c=board("c", pin("K.1", "control", "out", 3.3), volts=(5, 30))).net("v", "power", "b:X.1", "e:A1.1", "c:J.1").net("w", "power", "e:B1.1", "d:J.1")
    return kit.net("gb", "ground", "b:X.2", "e:A2.1", "c:J.2", "d:K.1").net("g", "ground", "e:B2.1", "d:J.2").net("s", "control", "c:K.1", "d:K.2").wired(10)


def relay(*more):
    """Of 40 A, its coil at 12 V and to an open-drain pin of a board, and 20 A by its contact."""
    coil = part("relay", "switch", [pin("C.1", "power", "power_in", 12, 14), pin("C.2", "control", "in", 12, 14), pin("A.1", "power", "passive", None, 60, 40), pin("B.1", "power", "passive", None, 60, 40)],
                ("power", "A.1", "B.1"), volts=(None, 60), amps=40)
    kit = Kit(b=battery(volts=(12, 12)), o=board("od", pin("D.1", "control", "open_drain", None, 30), volts=(4.5, 30), amps=0.1), r=coil, l=board(amps=20))
    if more:
        kit.put("d", diode())
    kit.net("v", "power", "b:X.1", "o:J.1", "r:C.1", "r:A.1", *(["d:K.1"] if more else [])).net("w", "power", "r:B.1", "l:J.1")
    return kit.net("c", "control", "o:D.1", "r:C.2", *(["d:A.1"] if more else [])).net("g", "ground", "b:X.2", "o:J.2", "l:J.2").wired(10)


@right
def relay_on_an_open_drain():
    return relay()


@right
def relay_with_its_flyback_diode():
    return relay("diode")


@right
def button_to_the_ground():
    """On a pin of a Raspberry Pi that could also be of its I2C."""
    kit = Kit(b=battery("psu", **PSU), pi="raspberry-pi-5", s=two_ways("button", "switch", "gpio", 30, 1)).set("pi", max_a=3)
    return kit.net("v", "power", "b:X.1", "pi:USBC.1").net("g", "ground", "b:X.2", "pi:USBC.4").net("h", "ground", "pi:J8.6", "s:B.1").net("k", "gpio", "pi:J8.5", "s:A.1").wired(18)


# ------------------------------------------------------------------------------------------------ signals
@right
def crossed_serial_port():
    return Kit(b=battery(volts=(5, 5)), a=talker(), c="talker").fed("a", "c").net("s", "uart", "a:J.3", "c:J.4").net("t", "uart", "a:J.4", "c:J.3").wired()


@right
def one_that_talks_and_two_that_listen():
    return Kit(b=battery(volts=(5, 5)), a=talker(), c="talker", d="talker").fed("a", "c", "d").net("s", "uart", "a:J.3", "c:J.4", "d:J.4").wired()


@right
def servos_by_pwm():
    kit = Kit(b=battery(volts=(5, 5)), c=board("c", *(pin(f"K.{i}", "pwm", "out", 3.3, 3.6) for i in (1, 2)), volts=(4, 6), amps=0.2), s=pwm_servo(), t="servo")
    return kit.net("v", "power", "b:X.1", "c:J.1", "s:J.1", "t:J.1").net("g", "ground", "b:X.2", "c:J.2", "s:J.2", "t:J.2").net("a", "pwm", "c:K.1", "s:J.3").net("z", "pwm", "c:K.2", "t:J.3").wired(18)


@right
def a_sensor_on_pins_that_can_be_of_an_i2c():
    """The sheet of the small computer gives it in their other uses."""
    pico = board("pico", *({**pin(f"K.{i}", "gpio", "bidir", 3.3, 3.6), "alternates": uses} for i, uses in ((1, ["SPI0 SCK", "I2C1 SDA"]), (2, ["SPI0 TX", "I2C1 SCL"]))), volts=(1.8, 5.5), amps=0.1)
    s = board("s", pin("J.3", "i2c", "open_drain", 3.3, 5.5, role="sda"), pin("J.4", "i2c", "open_drain", 3.3, 5.5, role="scl"), kind="imu", volts=(3, 5.5), amps=0.01,
              i2c={"default_address": 0x4A, "addresses": [0x4A], "pullup_ohm": 10000})
    kit = Kit(b=battery(volts=(3.3, 3.3)), c=pico, s=s).net("v", "power", "b:X.1", "c:J.1", "s:J.1").net("g", "ground", "b:X.2", "c:J.2", "s:J.2")
    return kit.net("sda", "i2c", "c:K.1", "s:J.3").net("scl", "i2c", "c:K.2", "s:J.4").wired(24)


@right
def a_driver_turned_on_with_its_enable_on_the_ground():
    """Many of those of a stepper turn on with 0 V, and their plate only says EN."""
    d = part("d", "foc_driver", [pin("J.1", "power", "power_in", needed=True), pin("J.2", "ground", "power_in", 0, needed=True), {**pin("K.1", "control", "in", None, 5.5), "name": "EN"}], volts=(8, 35), amps=2)
    return Kit(b=battery(), d=d).net("v", "power", "b:X.1", "d:J.1").net("g", "ground", "b:X.2", "d:J.2", "d:K.1").wired(16)


@right
def pins_tied_high_and_low():
    straps = board("st", pin("V.1", "power", "power_out", 3.3, None, 0.3), pin("C.1", "control", "in", 3.3, 3.6), pin("C.2", "control", "in", 3.3, 3.6), volts=(4.5, 5.5), amps=0.2)
    return Kit(b=battery(volts=(5, 5)), a=straps).net("v", "power", "b:X.1", "a:J.1").net("g", "ground", "b:X.2", "a:J.2", "a:C.2").net("h", "power", "a:V.1", "a:C.1").wired(24)


@right
def the_address_of_a_sensor_chosen_with_a_wire():
    """`DI`, which its part calls of the SPI, to the 3.3 V of its own board, or to its ground: that wire is one of `control` for whoever draws it."""
    s = board("s", pin("V.1", "power", "power_out", 3.3, None, 0.1), pin("C.1", "spi", "in", 3.3, 3.6), pin("C.2", "spi", "in", 3.3, 3.6), kind="imu", volts=(3, 5.5), amps=0.01)
    return Kit(b=battery(volts=(5, 5)), s=s).net("v", "power", "b:X.1", "s:J.1").net("g", "ground", "b:X.2", "s:J.2").net("high", "control", "s:V.1", "s:C.1").wired(24)


@right
def battery_measured_by_a_pin_that_takes_it():
    return Kit(b=battery(volts=(20, 25)), a=board("adc", pin("S.1", "analog", "in", 3.3, 30), volts=(4.5, 30), amps=0.1)).net("v", "power", "b:X.1", "a:J.1", "a:S.1").net("g", "ground", "b:X.2", "a:J.2").wired(20)


@right
def level_shifter():
    """Between a computer of 3.3 V and a sensor of 5: what the finding asks for."""
    shifter = part("lvl", "connector", [pin(f"{s}.{n}", f, t, *v) for s, most, volts in (("L", 3.6, 3.3), ("H", 5.5, 5)) for n, f, t, v in ((1, "power", "power_in", (volts, most)), (2, "gpio", "bidir", (volts, most)),
                                                                                                                                          (3, "ground", "passive", (0,)))], ("ground", "L.3", "H.3"))
    host = board("m3", pin("V.1", "power", "power_out", 3.3, None, 0.3), pin("C.1", "gpio", "out", 3.3, 3.6), volts=(4.5, 5.5), amps=0.1)
    kit = Kit(b=battery(volts=(5, 5)), m=host, s=board("s5", pin("C.1", "gpio", "in", 5, 5.5), volts=(4.5, 5.5), amps=0.1), l=shifter)
    kit.net("v", "power", "b:X.1", "m:J.1", "s:J.1", "l:H.1").net("g", "ground", "b:X.2", "m:J.2", "s:J.2", "l:L.3").net("v3", "power", "m:V.1", "l:L.1")
    return kit.net("a", "gpio", "m:C.1", "l:L.2").net("c", "gpio", "l:H.2", "s:C.1").wired()


@right
def i2c_with_its_pull_ups():
    kit = Kit(b=battery(volts=(5, 5)), h=board("host", *I2C, volts=(3, 6), i2c={"default_address": 0, "addresses": [], "pullup_ohm": 4700}),
              s=board("sensor", *I2C, kind="imu", volts=(3, 6), amps=0.05, i2c={"default_address": 0x40, "addresses": [0x40], "pullup_ohm": None}))
    return kit.fed("h", "s").net("sda", "i2c", "h:J.3", "s:J.3").net("scl", "i2c", "h:J.4", "s:J.4").wired()


@right
def i2c_with_the_address_chosen_by_a_line_of_the_bus():
    """As the sheet of an ADS1115 asks for: its ADDR on GND, VDD, SDA or SCL. Two of them, one on each line."""
    host = board("host", *I2C, volts=(3, 6), i2c={"default_address": 0, "addresses": [], "pullup_ohm": 4700})
    adc = board("adc", *I2C, pin("J.5", "control", "in", 3.3, 5.5), kind="imu", volts=(2, 5.5), amps=0.001, i2c={"default_address": 0x48, "addresses": [0x48, 0x49, 0x4A, 0x4B], "pullup_ohm": None})
    kit = Kit(b=battery(volts=(5, 5)), h=host, s=adc, t="adc").set("s", i2c_address=0x4A).set("t", i2c_address=0x4B).fed("h", "s", "t")
    return kit.net("sda", "i2c", "h:J.3", "s:J.3", "t:J.3", "s:J.5").net("scl", "i2c", "h:J.4", "s:J.4", "t:J.4", "t:J.5").wired()


@right
def three_hobby_servos():
    """Fed by the battery, and told what to do by the 3.3 V of a board."""
    hobby = board("hobby", pin("S.1", "pwm", "in", 5, 6), volts=(4.8, 6), amps=2, kind="servo_bus")
    kit = Kit(b=battery(volts=(5, 5), amps=10), h=board("hp", *(pin(f"P.{k}", "pwm", "out", 3.3, 3.6) for k in (1, 2, 3)), volts=(4, 6), amps=0.2), s1=hobby, s2="hobby", s3="hobby").fed("h", "s1", "s2", "s3")
    for k in (1, 2, 3):
        kit.net(f"p{k}", "pwm", f"h:P.{k}", f"s{k}:S.1")
    return kit.wired(18)


def half_duplex(tx, *between):
    host = board("hd", pin("U.1", "uart", tx, 3.3, 5.5, role="tx"), pin("U.2", "uart", "in", 3.3, 5.5, role="rx"), volts=(4.5, 6), amps=0.1)
    kit = Kit(b=battery(volts=(5, 5), amps=10), h=host, s="xl330-m288-t").set("s", servo_id=1).net("v", "power", "b:X.1", "h:J.1", "s:TTL-A.2").net("g", "ground", "b:X.2", "h:J.2", "s:TTL-A.1")
    if not between:
        return kit.net("d", "servo", "h:U.1", "h:U.2", "s:TTL-A.3").wired(18)
    resistor = part("r1k", "connector", [pin("A.1", "uart", "passive"), pin("B.1", "uart", "passive")])
    return kit.put("r", resistor).net("t", "uart", "h:U.1", "r:A.1").net("d", "servo", "r:B.1", "h:U.2", "s:TTL-A.3").wired(18)


@right
def servo_on_an_open_drain_port():
    return half_duplex("open_drain")


@right
def servo_through_a_resistor():
    return half_duplex("out", "resistor")


@right
def can_of_three_with_one_connector_each():
    def node(ident, end):
        return board(ident, pin("C.1", "can", "bidir", role="canh"), pin("C.2", "can", "bidir", role="canl"), kind="foc_driver", volts=(10, 50), termination=end)
    kit = Kit(b=battery(), a=node("end", "fixed"), c=node("mid", "none"), d="end").set("a", can_id=1).set("c", can_id=2).set("d", can_id=3).fed("a", "c", "d")
    kit.net("ch", "can", "a:C.1", "c:C.1", "d:C.1").net("cl", "can", "a:C.2", "c:C.2", "d:C.2").wired(18, only=("v", "g"))
    for n, net in ((1, "ch"), (2, "cl")):
        kit.wire(net, f"a:C.{n}", f"c:C.{n}", 26).wire(net, f"c:C.{n}", f"d:C.{n}", 26)
    return kit


# ------------------------------------------------------------------------------------------------ with parts of the library
@right
def library_motor_with_its_driver():
    kit = Kit(b="tattu-funfly-6s-1300", f="fuse-ato-5a", d="moteus-c1", m="bldc-60").set("d", max_phase_a=5, max_power_w=60, can_id=1)
    kit.net("v", "power", "b:XT60.1", "f:IN.1").net("w", "power", "f:OUT.1", "d:J1.1").net("g", "ground", "b:XT60.2", "d:J1.2")
    return phases(kit).wired(16)


@right
def library_two_servos_in_a_chain():
    kit = Kit(b=battery(volts=(5, 5), amps=10), s1="xl330-m288-t", s2="xl330-m288-t").set("s1", servo_id=1, max_a=1).set("s2", servo_id=2, max_a=1)
    kit.net("v", "power", "b:X.1", "s1:TTL-A.2").net("v2", "power", "s1:TTL-B.2", "s2:TTL-A.2").net("g", "ground", "b:X.2", "s1:TTL-A.1").net("g2", "ground", "s1:TTL-B.1", "s2:TTL-A.1")
    return kit.net("d", "servo", "s1:TTL-B.3", "s2:TTL-A.3").wired(18)


@right
def library_two_servos_on_two_ports():
    """At what an OpenRB-150 gives by all of them, as its manual may mean."""
    kit = Kit(b=battery(volts=(5, 5), amps=20), o="openrb-150").set("o", max_a=0.2).net("v", "power", "b:X.1", "o:J4.2").net("g", "ground", "b:X.2", "o:J4.1")
    for i, port in ((1, "J8"), (2, "J9")):
        kit.put(f"s{i}", "xl330-m288-t", servo_id=i, max_a=1.4).net(f"v{i}", "power", f"o:{port}.2", f"s{i}:TTL-A.2").net(f"g{i}", "ground", f"o:{port}.1", f"s{i}:TTL-A.1").net(f"d{i}", "servo", f"o:{port}.3", f"s{i}:TTL-A.3")
    return kit.wired(16)


def usb(kit):
    """From a Raspberry Pi 5 with its supply to an OpenRB-150."""
    kit.set("pi", max_a=3).set("o", max_a=0.3).net("v", "power", "p:X.1", "pi:USBC.1").net("g", "ground", "p:X.2", "pi:USBC.4")
    return kit.net("ub", "power", "pi:USB1.1", "o:J1.1").net("ug", "ground", "pi:USB1.4", "o:J1.4").net("dm", "usb", "pi:USB1.2", "o:J1.2").net("dp", "usb", "pi:USB1.3", "o:J1.3")


@right
def library_openrb_fed_by_its_usb_alone():
    """«OpenRB-150 can be powered with three sources», says its manual."""
    return usb(Kit(p=battery("psu", **PSU), pi="raspberry-pi-5", o="openrb-150")).wired(18)


@right
def library_openrb_by_usb_and_with_its_battery():
    kit = usb(Kit(p=battery("psu", **PSU), b=battery("cel", volts=(5, 5), amps=10), pi="raspberry-pi-5", o="openrb-150", s="xl330-m288-t")).set("s", servo_id=1)
    kit.net("vb", "power", "b:X.1", "o:J4.2").net("gb", "ground", "b:X.2", "o:J4.1").net("vs", "power", "o:J8.2", "s:TTL-A.2").net("gs", "ground", "o:J8.1", "s:TTL-A.1")
    return kit.net("ds", "servo", "o:J8.3", "s:TTL-A.3").wired(18)


@right
def library_sensor_by_i2c():
    kit = Kit(p=battery("psu", **PSU), pi="raspberry-pi-5", i="adafruit-4754-bno085").set("pi", max_a=3).set("i", max_a=0.05).net("v", "power", "p:X.1", "pi:USBC.1")
    kit.net("g", "ground", "p:X.2", "pi:USBC.4", "pi:J8.9", "i:CONN3.1").net("v3", "power", "pi:J8.1", "i:CONN3.2")
    return kit.net("sda", "i2c", "pi:J8.3", "i:CONN3.3").net("scl", "i2c", "pi:J8.5", "i:CONN3.4").wired(24, only=("v3", "sda", "scl")).wired(16, only=("v", "g"))


@right
def library_two_computers():
    """Each one with its supply, a serial port and a ground between them."""
    kit = Kit(p=battery("psu", **PSU), q="psu", pi="raspberry-pi-5", z="raspberry-pi-zero-2-w").set("pi", max_a=3).set("z", max_a=1).net("v", "power", "p:X.1", "pi:USBC.1").net("v2", "power", "q:X.1", "z:PWR.1")
    kit.net("g", "ground", "p:X.2", "pi:USBC.4").net("g2", "ground", "q:X.2", "z:PWR.4").net("gg", "ground", "pi:J8.6", "z:J8.6")
    return kit.net("a", "uart", "pi:J8.8", "z:J8.10").net("c", "uart", "pi:J8.10", "z:J8.8").wired(18)


@right
def library_encoder_fed_by_a_driver():
    encoder = board("enc", pin("S.1", "gpio", "out", 3.3), kind="encoder", volts=(4.5, 5.5), amps=0.02)
    kit = Kit(b=battery(volts=(24, 24)), d="moteus-c1", e=encoder).set("d", max_power_w=60, can_id=1).net("v", "power", "b:X.1", "d:J1.1").net("g", "ground", "b:X.2", "d:J1.2")
    return kit.net("v5", "power", "d:AUX2.1", "e:J.1").net("g5", "ground", "d:AUX2.7", "e:J.2").net("s", "gpio", "e:S.1", "d:AUX2.3").wired(16)


@right
def library_stop_in_the_input_of_the_board():
    kit = Kit(b="tattu-funfly-6s-1300", f="fuse-ato-30a", p="mjpower-ss", e="schneider-xb5as8442", d="moteus-c1").set("p", SW1=False).set("d", can_id=1, max_power_w=100)
    kit.net("u", "power", "b:XT60.1", "f:IN.1").net("v", "power", "f:OUT.1", "p:P7.1").net("g", "ground", "b:XT60.2", "p:P7.2").net("w", "power", "p:P1.1", "d:J1.1").net("gw", "ground", "p:P1.2", "d:J1.2")
    return kit.net("sg", "control", "p:J2.3", "e:T11.1").net("sp", "control", "p:J2.4", "e:T12.1").wired(14)


@right
def library_can_bus():
    """A Raspberry Pi 5, its CAN adapter, two moteus in a chain and a terminator: the two terminations, at the two ends."""
    kit = Kit(b=battery("cel", volts=(20, 25)), pi="raspberry-pi-5", u="mjcanfd-usb-1x", d1="moteus-c1", d2="moteus-c1", t="can-terminator-ph3", r="pololu-4091-d36v50f5")
    kit.set("pi", max_a=3).set("u", can_termination=True, max_a=0.1).set("d1", can_id=1, max_power_w=60).set("d2", can_id=2, max_power_w=60)
    kit.net("v", "power", "b:X.1", "d1:J1.1", "d2:J1.1", "r:J1.4").net("g", "ground", "b:X.2", "d1:J1.2", "d2:J1.2", "r:J1.3").net("five", "power", "r:J1.1", "pi:USBC.1").net("g5", "ground", "r:J1.2", "pi:USBC.4")
    kit.net("ub", "power", "pi:USB1.1", "u:J2.1").net("ug", "ground", "pi:USB1.4", "u:J2.4").net("um", "usb", "pi:USB1.2", "u:J2.2").net("up", "usb", "pi:USB1.3", "u:J2.3").wired(16)
    for net, n in (("ch", 1), ("cl", 2)):
        kit.net(net, "can", f"u:J1.{n}", f"d1:CAN1.{n}", f"d1:CAN_DBG1.{n}", f"d2:CAN1.{n}", f"d2:CAN_DBG1.{n}", f"t:P1.{n}")
        kit.wire(net, f"u:J1.{n}", f"d1:CAN1.{n}", 24).wire(net, f"d1:CAN_DBG1.{n}", f"d2:CAN1.{n}", 24).wire(net, f"d2:CAN_DBG1.{n}", f"t:P1.{n}", 24)
    return kit


@right
def library_can_bus_with_the_ground_of_its_cable():
    kit = copy.deepcopy(library_can_bus())
    return kit.net("cg", "ground", "u:J1.3", "d1:CAN1.3").wire("cg", "u:J1.3", "d1:CAN1.3", 24)


LIBRARY = "its library does not have that figure, or it is assumed"
# What the right ones say besides, and why. All of it is `info`; what is of the library, as many lines as there are
SAYS = {
    "a_driver_turned_on_with_its_enable_on_the_ground": "whether 0 V turns it on or off is only in its sheet",
    "two_regulators_with_a_diode_each": "two feed one line, and what each wire of it carries cannot be told",
    "stop_of_both_poles_with_the_ground_of_the_signals": "the ground goes back by two ways",
    "library_two_servos_in_a_chain": "nothing in it commands them",
    "terminal_strip": "two wires feed it side by side, and how they share the current cannot be told",
    "library_can_bus_with_the_ground_of_its_cable": "the ground goes back by two ways; and " + LIBRARY,
    **dict.fromkeys(("library_motor_with_its_driver", "library_openrb_fed_by_its_usb_alone", "library_openrb_by_usb_and_with_its_battery", "library_sensor_by_i2c", "library_two_computers",
                     "library_stop_in_the_input_of_the_board", "library_can_bus", "button_to_the_ground"), LIBRARY),
}
