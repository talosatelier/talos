"""A biped of ten joints with a FOC driver on the back of each motor. The robot, its measures and its cables are ours, made up for the
example. X forward, Y to its left, Z up; the ground is at Z = 0.

Each leg: hip yaw, hip roll, hip pitch, knee and ankle. The driver of a motor goes on its back, turned so that what comes from the hip
gets in at its upper edge, where its connectors are, and what goes on leaves at its lower edge."""

from __future__ import annotations

import math
from pathlib import Path

from .. import library
from ..harness import TIGHTEST
from .routing import Frame, TooTight, bundle, ends

LINK = 170.0                                                        # from hip to knee and from knee to ankle
CROUCH = math.radians(25)
ANKLE = 66.0                                                        # over the ground
HIP = ANKLE + 2 * LINK * math.cos(CROUCH)
SIDE = 80.0                                                         # from the middle to each leg
PITCH_X, ROLL_X, YAW_Z = 19.0, -51.5, 74.0                          # hip pitch axis, back of the roll motor, back of the yaw motor
OUTER = 95.0                                                        # back of the motors of hip pitch, knee and ankle
BOARD = 6.6                                                         # from the back of a motor to the top face of its driver
WATTS, PHASE = 20, 9                                                # the limits set on each driver, and the amperes of one of its phases. With the
#                                                                     battery at its lowest, ten of 20 W ask for 11.1 A: the maker of the 15 A fuse
#                                                                     lets it carry 14 with 20 °C around it, and 12 with 65. A bigger one would let
#                                                                     through more than the 16 that a table gives in the open to the 18 AWG after it
# mm of a wire of each gauge. From 12 to 20, silicone, of the HELUKABEL SiFF sheet of 17-03-2025. The thin ones, of the sheets of Alpha Wire 6712, 6711 and
# 2842/7, read on 25-12-2026, since their contacts do not take a thicker insulation: up to 1.5 mm that of a JST PH, and up to 0.8 that of the SH of the
# sensor. That of 24 has 7 strands of 32 AWG, 0.224 mm²: the terminals of the emergency stop take no less than 0.22.
OUTSIDE = {12: 4.4, 18: 2.6, 20: 2.2, 24: 1.09, 26: 0.97, 28: 0.69}
BEND = {28: 10}                                                     # times its diameter, the tightest its sheet lets it: the others, `TIGHTEST`

RED, BLACK, YELLOW, GREEN, WHITE, BLUE = "#e5383b", "#24272c", "#ffc83d", "#21b573", "#e9edf2", "#3a86ff"
ORANGE, VIOLET, TEAL = "#ff7f2a", "#9b5de5", "#16b8c4"
JOINTS = {"hip_yaw": ("hip yaw", "giro de cadera"), "hip_roll": ("hip roll", "apertura de cadera"), "hip_pitch": ("hip pitch", "cadera"),
          "knee": ("knee", "rodilla"), "ankle": ("ankle", "tobillo")}
LEGS = {"l": (1, "Left", "izquierda"), "r": (-1, "Right", "derecha")}


def at(x, y, z):
    """A point of the torso: its height is over the hip pitch axis."""
    return [x, y, HIP + z]


def motor_frames(s: int) -> dict:
    """The back of each motor of a leg: Z out of it, and Y towards the foot."""
    down = {a: (-math.sin(a), 0, -math.cos(a)) for a in (0, -CROUCH, CROUCH)}
    front = {a: (s * math.cos(a), 0, -s * math.sin(a)) for a in down}
    y = s * OUTER
    knee = [PITCH_X + LINK * math.sin(CROUCH), y, HIP - LINK * math.cos(CROUCH)]
    return {"hip_yaw": Frame(at(0, s * SIDE, YAW_Z), (0, 1, 0), (-1, 0, 0)), "hip_roll": Frame(at(ROLL_X, s * SIDE, 0), (0, 1, 0), (0, 0, -1)),
            "hip_pitch": Frame(at(PITCH_X, y, 0), front[0], down[0]), "knee": Frame(knee, front[-CROUCH], down[-CROUCH]),
            "ankle": Frame([PITCH_X, y, ANKLE], front[CROUCH], down[CROUCH])}


class Harness:
    def __init__(self):
        self.parts = library.parts()
        self.components, self.nets, self.cables, self.wires = {}, {}, [], []

    def put(self, ident, part, en, es, frame, body, **settings):
        self.components[ident] = {"id": ident, "part": part, "label": {"en": en, "es": es}, "position_mm": [round(c, 3) for c in frame.at],
                                  "rotation": [[round(c, 6) for c in r] for r in frame.rows], "body": body, "settings": settings}

    def net(self, ident, name, function, volts=None):
        self.nets[ident] = {"id": ident, "name": name, "function": function, "voltage_v": volts, "pins": []}

    def cable(self, ident, en, es, function, wires, via=(), pitch=None, gap=1.25, keep=0.0):
        """`wires`: (net, from, to, gauge, colour) of each one."""
        if en:
            self.cables.append({"id": ident, "name": {"en": en, "es": es}, "function": function, "twisted": pitch is not None})
        tips = []
        for net, start, finish, *_ in wires:
            for pin in (start, finish):
                if pin not in self.nets[net]["pins"]:
                    self.nets[net]["pins"].append(pin)
            tips.append([ends(self.components[c], self.parts[self.components[c]["part"]], p) for c, p in (t.split(":") for t in (start, finish))])
        thick = max(OUTSIDE[w[3]] for w in wires)
        bend = max(BEND.get(w[3], TIGHTEST) * OUTSIDE[w[3]] for w in wires)
        try:
            paths = bundle([t[0] for t in tips], [t[1] for t in tips], [list(p) for p in via], thick, bend, pitch, gap, keep)
        except TooTight as e:
            raise TooTight(f"{ident}: {e}") from None
        for i, ((net, start, finish, awg, colour), path) in enumerate(zip(wires, paths), 1):
            self.wires.append({"id": ident if len(wires) == 1 else f"{ident}_{i}", "net": net, "from": start, "to": finish,
                               "cable": ident if en else None, "awg": awg, "colour": colour, "d_mm": OUTSIDE[awg], "path_mm": path})


def torso(h: Harness):
    up, back, right, front = (0, 0, 1), (-1, 0, 0), (0, -1, 0), (1, 0, 0)
    left, down = (0, 1, 0), (0, 0, -1)
    h.put("battery", "tattu-funfly-6s-1300", "Battery", "Batería", Frame(at(9, 0, 131.5), left, back), "torso")
    h.put("main_fuse", "fuse-ato-15a", "Main fuse", "Fusible principal", Frame(at(12, 71.5, 184), up, front), "torso")
    h.put("logic_fuse", "fuse-ato-5a", "Fuse of the computer", "Fusible del ordenador", Frame(at(31, 71.5, 184), up, front), "torso")
    h.put("power", "mjpower-ss", "Power distribution", "Reparto de potencia", Frame(at(-47, 0, 190), down, left), "torso", SW1=False)
    h.put("switch", "nkk-s821", "Main switch", "Interruptor general", Frame(at(10, -85.5, 233), back, down), "torso")
    h.put("estop", "schneider-xb5as8442", "Emergency stop", "Seta de emergencia", Frame(at(-5, 0, 301), front, left), "torso")
    h.put("regulator", "pololu-4091-d36v50f5", "5 V regulator", "Regulador de 5 V", Frame(at(10, -76, 176), front, down), "torso")
    h.put("computer", "raspberry-pi-5", "Computer", "Ordenador", Frame(at(45, 0, 183), left, up), "torso")
    h.put("imu", "adafruit-4754-bno085", "Inertial sensor", "Sensor inercial", Frame(at(8, 6, 160), right, front), "torso", i2c_address=0x4A)
    for leg, (s, en, es) in LEGS.items():
        h.put(f"can_{leg}", "mjcanfd-usb-1x", f"{en} CAN adapter", f"Adaptador CAN {es[:-1]}o", Frame(at(48, s * 62, 118), down, left), "torso",
              can_termination=True)

    h.net("bat", "Battery +", "power", 22.2)
    h.net("bat_motors", "Battery + after its fuse", "power", 22.2)
    h.net("bat_logic", "Battery + of the computer", "power", 22.2)
    h.net("logic_on", "Battery + after the switch", "power", 22.2)
    h.net("5v", "5V", "power", 5)
    h.net("3v3", "3V3", "power", 3.3)
    h.net("gnd", "GND", "ground", 0)
    h.net("stop_a", "Motors on, from the board", "control")
    h.net("stop_b", "Motors on, after the switch", "control")
    h.net("stop_c", "Motors on, back to the board", "control")
    h.net("sda", "SDA", "i2c", 3.3)
    h.net("scl", "SCL", "i2c", 3.3)

    h.cable("battery_plus", "Battery +", "Batería +", "power", [("bat", "battery:XT60.1", "main_fuse:IN.1", 12, RED)], [at(12, 57, 132.8), at(12, 65, 138.2), at(12, 70, 146)])
    h.cable("battery_minus", "Battery -", "Batería -", "ground", [("gnd", "battery:XT60.2", "power:P7.2", 12, BLACK)],
            [at(3, 68, 149.5), at(-4, 70, 174), at(-11, 62, 225), at(-26, 42, 254), at(-37, 23, 262), at(-41, 6, 251), at(-43, 0, 237)])
    h.cable("motors_plus", "Battery + after its fuse", "Batería + tras su fusible", "power", [("bat_motors", "main_fuse:OUT.1", "power:P7.1", 12, RED)],
            [at(9, 67, 222), at(-4, 54, 243), at(-26, 26, 250), at(-38.5, 15, 244)])
    h.cable("logic_plus", "Battery + of the computer", "Batería + del ordenador", "power", [("bat", "battery:XT60.1", "logic_fuse:IN.1", 20, RED)],
            [at(20, 63, 139), at(29, 68, 150)])
    h.cable("logic_run", "To the main switch", "Al interruptor general", "power", [("bat_logic", "logic_fuse:OUT.1", "switch:T5.1", 20, RED)],
            [at(30, 50, 218), at(28, 10, 232), at(22, -24, 235)])
    h.cable("logic_on", "From the switch to the regulator", "Del interruptor al regulador", "power", [("logic_on", "switch:T6.1", "regulator:J1.4", 20, ORANGE)],
            [at(20, -34, 239), at(26, -38, 215), at(20, -52, 192)])
    h.cable("logic_minus", "Ground of the computer", "Masa del ordenador", "ground", [("gnd", "battery:XT60.2", "regulator:J1.3", 20, BLACK)],
            [at(4, 62, 152), at(20, 46, 165), at(25, 10, 172), at(21, -30, 180), at(14, -54, 187)])
    h.cable("five_volts", "5 V of the computer", "5 V del ordenador", "power",
            [("5v", "regulator:J1.1", "computer:USBC.1", 20, RED), ("gnd", "regulator:J1.2", "computer:USBC.4", 20, BLACK)],
            [at(8, -59.6, 182.7), at(18, -48, 160), at(33.5, -39.3, 139.5)])
    h.cable("stop_a", None, None, "control", [("stop_a", "power:J2.4", "switch:T2.1", 24, TEAL)], [at(-22, -20, 214), at(-6, -28, 230)])
    h.cable("stop_b", None, None, "control", [("stop_b", "switch:T3.1", "estop:T11.1", 24, TEAL)], [at(-2, -36, 248), at(-10, -32, 257)])
    h.cable("stop_c", None, None, "control", [("stop_c", "estop:T12.1", "power:J2.3", 24, TEAL)], [at(0, -30, 254), at(-10, -26, 236), at(-26.5, -17.3, 212)])
    h.cable("imu", "Inertial sensor", "Sensor inercial", "i2c",
            [("gnd", "computer:J8.9", "imu:CONN3.1", 28, BLACK), ("3v3", "computer:J8.1", "imu:CONN3.2", 28, RED),
             ("sda", "computer:J8.3", "imu:CONN3.3", 28, BLUE), ("scl", "computer:J8.5", "imu:CONN3.4", 28, YELLOW)],
            [at(62.3, -29, 211.5), at(47.7, -32.2, 231.6), at(41.3, -25.3, 221), at(33.2, -32.7, 201.4), at(29.3, -27.8, 179.4), at(13.9, -21.2, 167.7)], gap=2.6)
    for leg, port, via in (("l", "USB1", [at(50, 60, 180), at(51, 66, 160)]), ("r", "USB2", [at(52, 62, 197), at(60, 68, 170), at(60, 50, 145), at(60, 0, 141), at(58, -46, 143)])):
        h.net(f"usb_v_{leg}", "VBUS", "power", 5)
        h.net(f"usb_m_{leg}", "D-", "usb")
        h.net(f"usb_p_{leg}", "D+", "usb")
        h.cable(f"usb_{leg}", f"USB of the {LEGS[leg][1].lower()} leg", f"USB de la pierna {LEGS[leg][2]}", "usb",
                [(f"usb_v_{leg}", f"computer:{port}.1", f"can_{leg}:J2.1", 28, RED), (f"usb_m_{leg}", f"computer:{port}.2", f"can_{leg}:J2.2", 28, WHITE),
                 (f"usb_p_{leg}", f"computer:{port}.3", f"can_{leg}:J2.3", 28, GREEN), ("gnd", f"computer:{port}.4", f"can_{leg}:J2.4", 28, BLACK)], via)


def leg(h: Harness, which: str):
    s, en, es = LEGS[which]
    motors = motor_frames(s)
    bodies = {"hip_yaw": "pelvis", "hip_roll": f"hip_yaw_{which}", "hip_pitch": f"hip_roll_{which}", "knee": f"thigh_{which}", "ankle": f"shin_{which}"}
    boards, name = {}, {}
    for i, (joint, frame) in enumerate(motors.items(), 1):
        j_en, j_es = JOINTS[joint]
        name[joint] = f"{joint}_{which}"
        boards[joint] = Frame(frame(0, 0, BOARD), frame.turn((1, 0, 0)), frame.turn((0, 1, 0)))
        h.put(f"{name[joint]}_motor", "bldc-60", f"{en} {j_en} motor", f"Motor de {j_es} {es}", frame, bodies[joint])
        h.put(name[joint], "moteus-c1", f"{en} {j_en} driver", f"Driver de {j_es} {es}", boards[joint], bodies[joint], can_id=i, max_power_w=WATTS, max_phase_a=PHASE)
        for k, (phase, colour) in enumerate((("c", VIOLET), ("b", ORANGE), ("a", BLUE)), 1):
            h.net(f"{name[joint]}_{phase}", f"Phase {phase.upper()}", "phase")
        h.cable(f"{name[joint]}_phases", f"Phases of the {en.lower()} {j_en}", f"Fases de {j_es} {es}", "phase",
                [(f"{name[joint]}_{p}", f"{name[joint]}_motor:PH.{k}", f"{name[joint]}:X{4 - k}.1", 18, c)
                 for k, (p, c) in enumerate((("c", VIOLET), ("b", ORANGE), ("a", BLUE)), 1)], [boards[joint](0, y, z) for y, z in ((40.4, -7.5), (44.5, 2.4), (40.4, 12.3), (30.5, 16.4), (20.4, 11.6))], gap=10.16 / OUTSIDE[18])
    yaw, roll, pitch, knee, ankle = (boards[j] for j in JOINTS)
    outputs = {"l": ("P2", "P1", "P3"), "r": ("P6", "P4", "P5")}[which]
    for i, out in enumerate("abc"):
        h.net(f"motors_{which}_{out}", f"Motors {en.lower()} {i + 1}", "power", 22.2)
    h.net(f"can_h_{which}", "CAN_H", "can")
    h.net(f"can_l_{which}", "CAN_L", "can")

    def power(ident, out, start, finish, via, en_, es_, keep=0.0):
        plus, minus = ("VP1.1", "VN1.1") if "hip" in start else (f"{start.split(':')[1]}.1", f"{start.split(':')[1]}.2")
        start = start.split(":")[0]
        h.cable(f"{ident}_{which}", en_, es_, "power", [(f"motors_{which}_{out}", f"{start}:{plus}", f"{finish}:J1.1", 18, RED),
                                                       ("gnd", f"{start}:{minus}", f"{finish}:J1.2", 18, BLACK)], via, keep=keep)

    def can(ident, start, finish, via, en_, es_):                   # without its ground: the only path is that of the supply, as mjbots asks
        first = "J1" if start.startswith("can_") else "CAN_DBG1"
        last = "CAN_DBG1" if ident == "can_ankle" else "CAN1"
        h.cable(f"{ident}_{which}", en_, es_, "can",
                [(f"can_h_{which}", f"{start}:{first}.1", f"{finish}:{last}.1", 26, YELLOW), (f"can_l_{which}", f"{start}:{first}.2", f"{finish}:{last}.2", 26, GREEN)], via, pitch=24.0, gap=1.2)

    lane = s * 25                                                   # of the cable of the ankle, in the boards of its leg: always in front
    hip = -6 * s                                                    # of the power that gets to the drivers of its leg, in the assembly
    turn = {"l": 74, "r": -86}[which]
    power("power_yaw", "a", f"power:{outputs[0]}", name["hip_yaw"],
          [at(-19.8, s * 13.4, 132.2), at(-20.6, s * 12, 120), at(-20.4, s * 13, 106), at(-12, s * 21, 90), at(8, s * 38, 84), at(27.3, s * 43, 80), at(45, s * 47, 77.5), at(54, (turn + s * 47.8) / 2, 77.6), *((at(49, 72.3, 78.8), at(41.6, 74.3, 82)) if s > 0 else (at(44, -84.9, 78.7), at(39.4, -86, 79)))],
          f"Power of the {en.lower()} hip", f"Alimentación de la cadera {es}")
    # Those of the thigh and the ankle go over the yaw motor, side by side: the second one in front
    if s > 0:
        behind = [at(-15.5, 12, 142), at(-15.5, 13, 128), at(-14, 18, 113), at(-9, 32, 100), at(-5, 50, 97), at(-4, 80, 97), at(9, 107, 92), at(20, 114, 70), at(22, 113, 52)]
        front = [at(-15.5, 0, 142), at(-14.8, 1, 118), at(-11, 7, 104), at(1, 24, 97)]
    else:
        behind = [at(-20.5, 0, 136), at(-22, -2, 124), at(-27, -10, 111), at(-22, -30, 99), at(-8, -50, 97), at(-4, -80, 97), at(12, -107, 92), at(24, -114, 70), at(24, -113, 52)]
        front = [at(-15.5, -12, 142), at(-15, -13, 126), at(-11, -18, 107), at(1, -30, 97)]
    power("power_pitch", "b", f"power:{outputs[1]}", name["hip_pitch"], behind, f"Power of the {en.lower()} thigh", f"Alimentación del muslo {es[:-1]}o")
    power("power_ankle", "c", f"power:{outputs[2]}", name["ankle"],
          [*front, at(6, s * 50, 97), at(14, s * 80, 97), at(30, s * 101, 93), at(42, s * 111, 79), at(44, s * 113, 55), pitch(lane, -5, 4), pitch(lane, 22, 4),
           knee(s * 26, -122, 4), knee(s * 19, -98, 4), knee(lane, -70, 4), knee(lane, -30, 4), knee(lane, 0, 4), knee(s * 23, 30, 4), knee(s * 10, 52.5, 4),
           ankle(s * 30, -112, 3), ankle(s * 22, -92, 1), ankle(s * 6, -75, 1), ankle(-6, -50, 2)],
          f"Power of the {en.lower()} ankle", f"Alimentación del tobillo {es[:-1]}o")
    power("power_roll", "a", name["hip_yaw"], name["hip_roll"], [yaw(0, 20.3, 8.9), yaw(-0.2, 29.5, 13.3), yaw(0, 41, 11), yaw(-3, 56.3, -3), yaw(-5.9, 60.3, -25)],
          f"Power of the {en.lower()} hip roll", f"Alimentación de la apertura {es}", keep=34)
    power("power_knee", "b", name["hip_pitch"], name["knee"], [pitch(0, 20.5, 8.8), pitch(0, 28.3, 14.1), pitch(0, 44, 12), pitch(-2, 73.7, 8.8), knee(-6, -60, 2)],
          f"Power of the {en.lower()} knee", f"Alimentación de la rodilla {es}", keep=34)

    can("can_yaw", f"can_{which}", name["hip_yaw"], [at(47, s * 66, 94), at(37, {"l": 82, "r": -71}[which], 86)], f"CAN of the {en.lower()} leg", f"CAN de la pierna {es}")
    can("can_roll", name["hip_yaw"], name["hip_roll"], [yaw(-15.8, -4, 8.5), yaw(-17, 8, 11), yaw(-17, 30, 9), yaw(-15, 50, 4), yaw(-8, 63.8, -9), yaw(4, 62.5, -28)],
        f"CAN of the {en.lower()} hip roll", f"CAN de la apertura {es}")
    if s > 0:
        around = [at(-68.5, 68, 10), at(-72.5, 80, 8), at(-68.5, 96, 5), at(-57, 111, 6), at(-32, 117.5, 10), at(-4, 119, 20), at(18, 118, 30), at(26, 110, 32)]
    else:
        around = [at(-67.5, -97.5, 9.5), at(-71, -104, 9), at(-67.5, -112, 9), at(-41, -118, 12), at(-14, -117.5, 23), at(3, -111, 32)]
    can("can_pitch", name["hip_roll"], name["hip_pitch"], around, f"CAN of the {en.lower()} hip", f"CAN de la cadera {es}")
    can("can_knee", name["hip_pitch"], name["knee"], [pitch(-17, 1, 10), pitch(-17.5, 36, 10), pitch(-12, 52, 13), knee(-14, -108, 16), knee(2, -85, 16), knee(8, -52, 8)],
        f"CAN of the {en.lower()} knee", f"CAN de la rodilla {es}")
    can("can_ankle", name["knee"], name["ankle"], [knee(-17, 1, 10), knee(-17.5, 38, 10), *([knee(-19, 54, 11)] if s > 0 else [knee(-9, 55, 12), ankle(-30, -110, 13)]), ankle(-20, -85, 12), ankle(-16, -42, 11)],
        f"CAN of the {en.lower()} ankle", f"CAN del tobillo {es[:-1]}o")
    h.put(f"end_{which}", "can-terminator-ph3", f"{en} CAN terminator", f"Terminador CAN {es[:-1]}o",
          Frame(ankle(7.3, -36, 2.75), ankle.turn((0, -1, 0)), ankle.turn((1, 0, 0))), bodies["ankle"])
    h.cable(f"end_{which}", f"End of the {en.lower()} CAN", f"Final del CAN {es[:-1]}o", "can",
            [(f"can_h_{which}", f"{name['ankle']}:CAN1.1", f"end_{which}:P1.1", 26, YELLOW), (f"can_l_{which}", f"{name['ankle']}:CAN1.2", f"end_{which}:P1.2", 26, GREEN)])


def design() -> dict:
    h = Harness()
    torso(h)
    for which in LEGS:
        leg(h, which)
    return {"components": list(h.components.values()), "nets": list(h.nets.values()), "cables": h.cables, "wires": h.wires}


def mechanics(folder: Path) -> list:
    from .foc_biped_body import save
    return save(folder)
