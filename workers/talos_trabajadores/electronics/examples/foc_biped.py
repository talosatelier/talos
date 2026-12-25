"""A biped of ten joints with a FOC driver on the back of each motor. The robot, its measures and its cables are ours, made up for the
example. X forward, Y to its left, Z up; the ground is at Z = 0.

Each leg: hip yaw, hip roll, hip pitch, knee and ankle. The driver of a motor goes on its back, turned so that what comes from the hip
gets in at its upper edge, where its connectors are, and what goes on leaves at its lower edge."""

from __future__ import annotations

import math
from pathlib import Path

from .. import library
from ..harness import TIGHTEST
from .routing import Frame, bundle, ends

LINK = 170.0                                                        # from hip to knee and from knee to ankle
CROUCH = math.radians(25)
ANKLE = 48.0                                                        # over the ground
HIP = ANKLE + 2 * LINK * math.cos(CROUCH)
SIDE = 80.0                                                         # from the middle to each leg
PITCH_X, ROLL_X, YAW_Z = 19.0, -46.0, 68.0                          # hip pitch axis, back of the roll motor, back of the yaw motor
OUTER = 95.0                                                        # back of the motors of hip pitch, knee and ankle
BOARD = 6.6                                                         # from the back of a motor to the top face of its driver
WATTS = 50                                                          # the limit set on each driver
OUTSIDE = {12: 4.5, 18: 2.3, 20: 1.8, 24: 1.5, 26: 1.3, 28: 1.0}    # mm of a silicone wire of each gauge; taken as usual, not measured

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

    def cable(self, ident, en, es, function, wires, via=(), pitch=None, open_mm=22.0, gap=1.25):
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
        paths = bundle([t[0] for t in tips], [t[1] for t in tips], [list(p) for p in via], thick, TIGHTEST * thick * 1.15, pitch, gap, open_mm)
        for i, ((net, start, finish, awg, colour), path) in enumerate(zip(wires, paths), 1):
            self.wires.append({"id": ident if len(wires) == 1 else f"{ident}_{i}", "net": net, "from": start, "to": finish,
                               "cable": ident if en else None, "awg": awg, "colour": colour, "d_mm": OUTSIDE[awg], "path_mm": path})


def torso(h: Harness):
    up, back, right, front = (0, 0, 1), (-1, 0, 0), (0, -1, 0), (1, 0, 0)
    left, down = (0, 1, 0), (0, 0, -1)
    h.put("battery", "tattu-funfly-6s-1300", "Battery", "Batería", Frame(at(5, 0, 125), left, back), "torso")
    h.put("main_fuse", "fuse-ato-30a", "Main fuse", "Fusible principal", Frame(at(12, 64, 175), up, front), "torso")
    h.put("logic_fuse", "fuse-ato-5a", "Fuse of the computer", "Fusible del ordenador", Frame(at(31, 64, 175), up, front), "torso")
    h.put("power", "mjpower-ss", "Power distribution", "Reparto de potencia", Frame(at(-46, 0, 190), down, left), "torso")
    h.put("switch", "nkk-s821", "Main switch", "Interruptor general", Frame(at(10, -84, 233), back, down), "torso")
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

    h.cable("battery_plus", "Battery +", "Batería +", "power", [("bat", "battery:XT60.1", "main_fuse:IN.1", 12, RED)], [at(11, 63, 134)])
    h.cable("battery_minus", "Battery -", "Batería -", "ground", [("gnd", "battery:XT60.2", "power:P7.2", 12, BLACK)],
            [at(-4, 66, 142), at(-6, 68, 175), at(-10, 60, 218), at(-24, 34, 250), at(-38, 12, 250)])
    h.cable("motors_plus", "Battery + after its fuse", "Batería + tras su fusible", "power", [("bat_motors", "main_fuse:OUT.1", "power:P7.1", 12, RED)],
            [at(10, 62, 214), at(-6, 44, 250), at(-32, 18, 257)])
    h.cable("logic_plus", "Battery + of the computer", "Batería + del ordenador", "power", [("bat", "battery:XT60.1", "logic_fuse:IN.1", 20, RED)],
            [at(26, 62, 136)])
    h.cable("logic_run", "To the main switch", "Al interruptor general", "power", [("bat_logic", "logic_fuse:OUT.1", "switch:T2.1", 20, RED)],
            [at(30, 50, 218), at(28, 10, 232), at(22, -24, 235)])
    h.cable("logic_on", "From the switch to the regulator", "Del interruptor al regulador", "power", [("logic_on", "switch:T3.1", "regulator:J1.4", 20, ORANGE)],
            [at(20, -34, 238), at(26, -38, 215), at(20, -52, 192)])
    h.cable("logic_minus", "Ground of the computer", "Masa del ordenador", "ground", [("gnd", "battery:XT60.2", "regulator:J1.3", 20, BLACK)],
            [at(4, 62, 148), at(20, 46, 163), at(25, 10, 172), at(21, -30, 180), at(14, -54, 187)])
    h.cable("five_volts", "5 V of the computer", "5 V del ordenador", "power",
            [("5v", "regulator:J1.1", "computer:USBC.1", 20, RED), ("gnd", "regulator:J1.2", "computer:USBC.4", 20, BLACK)],
            [at(8, -56, 176), at(28, -48, 146), at(43, -35, 137)])
    h.cable("stop_a", None, None, "control", [("stop_a", "power:J2.4", "switch:T5.1", 24, TEAL)], [at(-22, -20, 214), at(-6, -28, 230)])
    h.cable("stop_b", None, None, "control", [("stop_b", "switch:T6.1", "estop:T11.1", 24, TEAL)], [at(-2, -36, 248), at(-10, -32, 257)])
    h.cable("stop_c", None, None, "control", [("stop_c", "estop:T12.1", "power:J2.3", 24, TEAL)], [at(0, -30, 254), at(-10, -26, 236), at(-26, -18, 212)])
    h.cable("imu", "Inertial sensor", "Sensor inercial", "i2c",
            [("gnd", "computer:J8.9", "imu:CONN3.1", 28, BLACK), ("3v3", "computer:J8.1", "imu:CONN3.2", 28, RED),
             ("sda", "computer:J8.3", "imu:CONN3.3", 28, BLUE), ("scl", "computer:J8.5", "imu:CONN3.4", 28, YELLOW)],
            [at(59, -29, 217), at(46, -29, 224), at(34, -28, 212), at(24, -27, 178), at(14, -20, 163)], open_mm=16)
    for leg, port, via in (("l", "USB1", [at(50, 60, 180), at(51, 66, 160)]), ("r", "USB2", [at(52, 62, 197), at(60, 68, 170), at(60, 50, 145), at(60, 0, 141), at(58, -46, 143)])):
        h.net(f"usb_v_{leg}", "VBUS", "power", 5)
        h.net(f"usb_m_{leg}", "D-", "usb")
        h.net(f"usb_p_{leg}", "D+", "usb")
        h.cable(f"usb_{leg}", f"USB of the {LEGS[leg][1].lower()} leg", f"USB de la pierna {LEGS[leg][2]}", "usb",
                [(f"usb_v_{leg}", f"computer:{port}.1", f"can_{leg}:J2.1", 28, RED), (f"usb_m_{leg}", f"computer:{port}.2", f"can_{leg}:J2.2", 28, WHITE),
                 (f"usb_p_{leg}", f"computer:{port}.3", f"can_{leg}:J2.3", 28, GREEN), ("gnd", f"computer:{port}.4", f"can_{leg}:J2.4", 28, BLACK)], via, open_mm=12)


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
        h.put(name[joint], "moteus-c1", f"{en} {j_en} driver", f"Driver de {j_es} {es}", boards[joint], bodies[joint], can_id=i, max_power_w=WATTS)
        for k, (phase, colour) in enumerate((("c", VIOLET), ("b", ORANGE), ("a", BLUE)), 1):
            h.net(f"{name[joint]}_{phase}", f"Phase {phase.upper()}", "phase")
        h.cable(f"{name[joint]}_phases", f"Phases of the {en.lower()} {j_en}", f"Fases de {j_es} {es}", "phase",
                [(f"{name[joint]}_{p}", f"{name[joint]}_motor:PH.{k}", f"{name[joint]}:X{4 - k}.1", 18, c)
                 for k, (p, c) in enumerate((("c", VIOLET), ("b", ORANGE), ("a", BLUE)), 1)], [boards[joint](0, 40, -0.5), boards[joint](0, 30, 9.6)], gap=10.16 / 2.3)
    yaw, roll, pitch, knee, ankle = (boards[j] for j in JOINTS)
    outputs = {"l": ("P2", "P1", "P3"), "r": ("P6", "P5", "P4")}[which]
    for i, out in enumerate("abc"):
        h.net(f"motors_{which}_{out}", f"Motors {en.lower()} {i + 1}", "power", 22.2)
    h.net(f"can_h_{which}", "CAN_H", "can")
    h.net(f"can_l_{which}", "CAN_L", "can")

    def power(ident, out, start, finish, via, en_, es_):
        plus, minus = ("VP1.1", "VN1.1") if "hip" in start else (f"{start.split(':')[1]}.1", f"{start.split(':')[1]}.2")
        start = start.split(":")[0]
        h.cable(f"{ident}_{which}", en_, es_, "power", [(f"motors_{which}_{out}", f"{start}:{plus}", f"{finish}:J1.1", 18, RED),
                                                       ("gnd", f"{start}:{minus}", f"{finish}:J1.2", 18, BLACK)], via)

    def can(ident, start, finish, via, en_, es_):
        first = "J1" if start.startswith("can_") else "CAN_DBG1"
        last = "CAN_DBG1" if ident == "can_ankle" else "CAN1"
        h.cable(f"{ident}_{which}", en_, es_, "can",
                [(f"can_h_{which}", f"{start}:{first}.1", f"{finish}:{last}.1", 26, YELLOW), (f"can_l_{which}", f"{start}:{first}.2", f"{finish}:{last}.2", 26, GREEN),
                 ("gnd", f"{start}:{first}.3", f"{finish}:{last}.3", 26, BLACK)], via, pitch=24.0, open_mm=14, gap=1.12)

    lane = s * 25                                                   # of the cable of the ankle, in the boards of its leg: always in front
    behind = {"a": -20, "b": -25, "c": -30}
    power("power_yaw", "a", f"power:{outputs[0]}", name["hip_yaw"], [at(behind["a"], s * 15, 130), at(-14, s * 22, 92), at(18, s * 38, 84), at(37, s * 58, 78)],
          f"Power of the {en.lower()} hip", f"Alimentación de la cadera {es}")
    power("power_pitch", "b", f"power:{outputs[1]}", name["hip_pitch"],
          [at(behind["b"], s * 18, 135), at(-22, s * 40, 112), at(-4, s * 82, 101), at(20, s * 110, 88), at(24 - s * 2, s * 114, 55)], f"Power of the {en.lower()} thigh", f"Alimentación del muslo {es[:-1]}o")
    power("power_ankle", "c", f"power:{outputs[2]}", name["ankle"],
          [at(behind["c"], s * 16, 132), at(-30, s * 40, 118), at(-4, s * 88, 108), at(30, s * 112, 92), at(43, s * 115, 55), pitch(lane, 0, 3),
           knee(s * 34, -125, 3), knee(s * 20, -95, 3), knee(lane, -50, 3), knee(lane, 0, 3), ankle(s * 34, -125, 2), ankle(s * 20, -98, 2), ankle(s * 8, -65, 2)],
          f"Power of the {en.lower()} ankle", f"Alimentación del tobillo {es[:-1]}o")
    power("power_roll", "a", name["hip_yaw"], name["hip_roll"], [yaw(0, 32, 13), yaw(-4, 58, 0), roll(-6, -50, 8)], f"Power of the {en.lower()} hip roll", f"Alimentación de la apertura {es}")
    power("power_knee", "b", name["hip_pitch"], name["knee"], [pitch(0, 38, 13), knee(4, -112, 9), knee(-14, -80, 4), knee(-6, -50, 3)],
          f"Power of the {en.lower()} knee", f"Alimentación de la rodilla {es}")

    can("can_yaw", f"can_{which}", name["hip_yaw"], [at(47, s * 70, 90)], f"CAN of the {en.lower()} leg", f"CAN de la pierna {es}")
    can("can_roll", name["hip_yaw"], name["hip_roll"], [yaw(-15, 20, 8), yaw(-13, 50, 5), roll(4, -48, 13)], f"CAN of the {en.lower()} hip roll", f"CAN de la apertura {es}")
    if s > 0:
        hook = [roll(-8, 20, 9), roll(14, 36, 4), at(-40, 119, -26), at(-8, 124, 12), at(14, 121, 44), at(26, 111, 47)]
    else:
        hook = [roll(-18, 8, 7), at(-48, -118, -16), at(-22, -124, 14), at(2, -122, 42), at(11, -112, 47)]
    can("can_pitch", name["hip_roll"], name["hip_pitch"], hook, f"CAN of the {en.lower()} hip", f"CAN de la cadera {es}")
    can("can_knee", name["hip_pitch"], name["knee"], [pitch(-15, 12, 9), pitch(-13, 40, 12), knee(-10, -112, 14), knee(3, -85, 13), knee(7, -50, 7)],
        f"CAN of the {en.lower()} knee", f"CAN de la rodilla {es}")
    can("can_ankle", name["knee"], name["ankle"], [knee(-15, 12, 9), knee(-14, 42, 11), ankle(-4, -112, 12), ankle(-20, -80, 12), ankle(-16, -40, 11)],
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
    return []
