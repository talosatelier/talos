"""Each rule is broken on purpose, starting from the example, which breaks none."""
import unittest

from talos_trabajadores.electronics import rules

from .bench import Bench
from .test_servos import chain


class TheExample(unittest.TestCase):
    def test_it_breaks_no_rule(self):
        findings = Bench().check()["findings"]
        self.assertEqual([f for f in findings if f["level"] == "error"], [])
        self.assertEqual({f["code"] for f in findings if f["level"] == "warning"}, {"too_much_current"})  # the two thick wires, by the cautious table

    def test_it_says_what_it_does_not_know(self):
        self.assertIn("computer", Bench().lit("not_checkable"))

    def test_every_rule_runs_and_has_its_test(self):
        codes = [code for code, _, _ in rules.ALL]
        self.assertEqual(Bench().check()["checked"], codes)
        self.assertEqual([c for c in codes if not hasattr(EachRule, f"test_{c}")], [])


class EachRule(unittest.TestCase):
    def setUp(self):
        self.b = Bench()

    def breaks(self, code, *lit, level="error"):
        found = self.b.of(code)
        self.assertTrue(found, f"{code} does not see it")
        self.assertEqual({f["level"] for f in found}, {level})
        for f in found:
            self.assertNotEqual(f["text"]["en"], f["text"]["es"])
        self.assertLessEqual(set(lit), self.b.lit(code))
        return found

    def test_no_common_ground(self):
        self.b.off("can_l:J2.4", "can_l:J1.3")
        found = self.breaks("no_common_ground", "can_l", "can_h_l")
        self.assertEqual(len(found), 1)
        self.assertEqual({a["id"] for a in found[0]["at"] if a["kind"] == "component"}, {"can_l"})

    def without_ground(self, *who):
        self.b.off(*(p for p in self.b.nets["gnd"]["pins"] if p.split(":")[0] in who))

    def test_no_common_ground_names_the_one_that_is_missing(self):
        """And not the seven that are on its lines."""
        self.without_ground("knee_l")
        found, = self.breaks("no_common_ground")
        self.assertIn("«Driver de rodilla izquierda» no comparte la masa con los demás", found["text"]["es"])
        self.assertEqual({(a["kind"], a["id"]) for a in found["at"]}, {("component", "knee_l"), ("net", "can_h_l"), ("net", "can_l_l"), ("net", "motors_l_b")})

    def test_no_common_ground_of_two_that_are_missing(self):
        self.without_ground("knee_l", "imu")
        found = self.breaks("no_common_ground")
        self.assertEqual([{a["id"] for a in f["at"] if a["kind"] == "component"} for f in found], [{"imu"}, {"knee_l"}])
        self.assertIn("«Sensor inercial» no comparte la masa con «Ordenador»", found[0]["text"]["es"])

    def test_no_common_ground_of_two_alike_names_both(self):
        self.b = Bench(empty=True)
        self.b.put("computer", "raspberry-pi-5")
        self.b.put("imu", "adafruit-4754-bno085")
        self.b.net("sda", "i2c", "computer:J8.3", "imu:CONN3.3")
        found, = self.breaks("no_common_ground", "computer", "imu", "sda")
        self.assertIn("comparten", found["text"]["es"])
        self.b.net("gnd", "ground", "computer:J8.9", "imu:CONN3.1")
        self.assertFalse(self.b.of("no_common_ground"))

    def cross(self, a, b, who):
        """The pins of a component go on each other's line, with their wires."""
        lines = [self.b.nets[x]["pins"] for x in (a, b)]
        mine = [[p for p in pins if p.startswith(f"{who}:")] for pins in lines]
        other = dict(zip(mine[0] + mine[1], mine[1] + mine[0]))
        for pins in lines:
            pins[:] = [other.get(p, p) for p in pins]
        for w in self.b.design["wires"]:
            if w["net"] in (a, b):
                w["from"], w["to"] = other.get(w["from"], w["from"]), other.get(w["to"], w["to"])

    def test_bus_lines_crossed(self):
        self.cross("can_h_l", "can_l_l", "knee_l")
        found, = self.breaks("bus_lines_crossed", "can_h_l", "can_l_l", "knee_l:CAN1.1", "knee_l:CAN_DBG1.2")
        self.assertEqual({a["id"].split(":")[0] for a in found["at"] if a["kind"] == "pin"}, {"knee_l"})
        self.assertIn("en «Driver de rodilla izquierda»: en «CAN_H», CAN_", found["text"]["es"])

    def test_bus_lines_crossed_of_two_names_both(self):
        for a, b, who, other in (("sda", "scl", "imu", "computer"), ("usb_m_l", "usb_p_l", "can_l", "computer")):
            with self.subTest(a):
                self.b = Bench()
                self.cross(a, b, who)
                found, = self.breaks("bus_lines_crossed", a, b)
                self.assertEqual({x["id"].split(":")[0] for x in found["at"] if x["kind"] == "pin"}, {who, other})

    def test_bus_lines_crossed_on_spi(self):
        self.on_spi(24)
        self.assertFalse(self.b.of("bus_lines_crossed"))
        self.b.nets["sck"]["pins"][0] = "computer:J8.19"            # MOSI
        self.breaks("bus_lines_crossed", "sck", "computer:J8.19", "spi_0:JP1.4")

    def test_bus_lines_crossed_past_a_plug(self):
        """Its pins do not say what they are: the line goes on through it."""
        end = self.b.parts["can-terminator-ph3"]
        self.b.parts["plug"] = {**end, "id": "plug", "pins": [{**p, "role": None} for p in end["pins"]],
                                "links": [{"id": "A", "function": "i2c", "level_v": None, "pins": ["P1.1", "P1.2"]}]}
        self.b.put("plug", "plug")
        self.b.off("imu:CONN3.3", "imu:CONN3.4")
        self.b.nets["sda"]["pins"].append("plug:P1.1")
        self.b.net("after", "i2c", "plug:P1.2", "imu:CONN3.3")
        self.assertFalse(self.b.of("bus_lines_crossed"))
        self.b.nets["after"]["pins"][1] = "imu:CONN3.4"
        self.breaks("bus_lines_crossed", "sda", "after")

    def test_a_uart_that_is_crossed_is_right(self):
        self.b.put("second", "raspberry-pi-zero-2-w")
        self.b.net("line", "uart", "computer:J8.8", "second:J8.10")
        self.assertFalse(self.b.of("bus_lines_crossed"))

    def test_output_against_output(self):
        self.b.put("second", "raspberry-pi-zero-2-w")
        self.b.net("line", "uart", "computer:J8.8", "second:J8.10")
        self.assertFalse(self.b.of("output_against_output"))
        self.b.nets["line"]["pins"] = ["computer:J8.8", "second:J8.8"]
        self.breaks("output_against_output", "computer:J8.8", "second:J8.8")

    def test_uart_not_crossed(self):
        self.b.put("second", "raspberry-pi-zero-2-w")
        self.b.net("line", "uart", "computer:J8.10", "second:J8.8")
        self.assertFalse(self.b.of("uart_not_crossed"))
        self.b.nets["line"]["pins"] = ["computer:J8.10", "second:J8.10"]
        self.breaks("uart_not_crossed", "computer:J8.10")

    def second_imu(self, address):
        self.b.put("imu_2", "adafruit-4754-bno085", i2c_address=address)
        for net, pin in (("sda", "CONN4.3"), ("scl", "CONN4.4")):
            self.b.nets[net]["pins"].append(f"imu_2:{pin}")

    def test_i2c_address_twice(self):
        self.second_imu(0x4B)
        self.assertFalse(self.b.of("i2c_address_twice"))
        self.b.components["imu_2"]["settings"]["i2c_address"] = 0x4A
        self.breaks("i2c_address_twice", "imu", "imu_2")

    def test_i2c_address_twice_when_nobody_says_it(self):
        self.second_imu(0x4A)
        for x in ("imu", "imu_2"):
            del self.b.components[x]["settings"]["i2c_address"]
        self.breaks("i2c_address_twice", "imu", "imu_2")

    def test_i2c_no_pullup(self):
        self.b.parts["raspberry-pi-5"]["electrical"]["i2c"]["pullup_ohm"] = None
        self.assertFalse(self.b.of("i2c_no_pullup"))                # those of the sensor are enough
        self.b.parts["adafruit-4754-bno085"]["electrical"]["i2c"]["pullup_ohm"] = None
        self.breaks("i2c_no_pullup", "sda")

    def on_spi(self, *chosen_by):
        """Two sensors on the SPI of the computer; `chosen_by`: the pin of the computer that chooses each one, or None."""
        roles = {"JP1.4": "sck", "JP2.6": "cs"}
        for p in self.b.parts["adafruit-4754-bno085"]["pins"]:
            if p["id"] in roles:
                p.update(role=roles[p["id"]], type="in", function="spi")
        self.b.nets["sda"]["pins"] = self.b.nets["scl"]["pins"] = []
        lines = {}
        for i, cs in enumerate(chosen_by):
            self.b.put(f"spi_{i}", "adafruit-4754-bno085")
            lines.setdefault(cs, []).append(f"spi_{i}:JP2.6")
        self.b.net("sck", "spi", "computer:J8.23", *(f"spi_{i}:JP1.4" for i in range(len(chosen_by))))
        for cs, pins in lines.items():
            if cs:
                self.b.net(f"cs_{cs}", "spi", f"computer:J8.{cs}", *pins)

    def test_spi_cs_shared(self):
        self.on_spi(24, 26)
        self.assertFalse(self.b.of("spi_cs_shared"))
        self.b = Bench()
        self.on_spi(24, 24)
        self.breaks("spi_cs_shared", "spi_0:JP2.6", "spi_1:JP2.6")

    def test_spi_no_cs(self):
        self.on_spi(24, 26)
        self.assertFalse(self.b.of("spi_no_cs"))
        self.b = Bench()
        self.on_spi(24, None)
        self.breaks("spi_no_cs", "spi_1:JP2.6")

    def test_can_termination(self):
        self.b.drop("end_l")
        self.breaks("can_termination", "can_h_l", "can_l")

    def test_can_termination_three(self):
        self.b.put("extra", "can-terminator-ph3")
        self.b.nets["can_h_l"]["pins"].append("extra:P1.1")
        self.b.nets["can_l_l"]["pins"].append("extra:P1.2")
        self.breaks("can_termination", "extra", "end_l", "can_l")

    def test_can_termination_halfway(self):
        for w in self.b.design["wires"]:                            # that of the end goes where the knee is, and the ankle keeps being the last one
            if w["cable"] == "end_l":
                w["from"] = w["from"].replace("ankle_l:CAN1", "knee_l:CAN1")
        for x in ("can_ankle_l_1", "can_ankle_l_2"):
            self.b.wire(x)["from"] = self.b.wire(x)["from"].replace("knee_l:CAN_DBG1", "end_l:P1")
        self.breaks("can_termination", "end_l")

    def test_can_id_twice(self):
        self.b.components["knee_l"]["settings"]["can_id"] = self.b.components["ankle_l"]["settings"]["can_id"]
        self.breaks("can_id_twice", "knee_l", "ankle_l")

    def test_can_id_may_be_the_same_on_two_buses(self):
        same = {self.b.components[f"knee_{leg}"]["settings"]["can_id"] for leg in "lr"}
        self.assertEqual(len(same), 1)
        self.assertFalse(self.b.of("can_id_twice"))

    def test_servo_id_twice(self):
        """Two servos of a chain, whose data goes through the first one."""
        self.b = chain(3)
        for i in (1, 2, 3):
            self.b.components[f"s{i}"]["settings"]["servo_id"] = i
        self.assertFalse(self.b.of("servo_id_twice"))
        self.b.components["s3"]["settings"]["servo_id"] = 1
        found = self.breaks("servo_id_twice", "s1", "s3")
        self.assertEqual(len(found), 1)
        self.assertNotIn("s2", self.b.lit("servo_id_twice"))

    def test_servo_id_twice_on_the_two_lines_of_an_rs485(self):
        """It is one bus: it is said once. And a line that is not of servos does not matter."""
        self.b = chain(2)
        for i in (1, 2):
            self.b.components[f"s{i}"]["settings"]["servo_id"] = 7
        a, b = ({**p, "function": "rs485", "id": f"RS.{i}"} for i, p in enumerate([self.b.parts["xl330-m288-t"]["pins"][2]] * 2, 1))
        self.b.parts["xl330-m288-t"]["pins"] += [a, b]
        self.b.nets["d1"]["pins"] = self.b.nets["d2"]["pins"] = []
        self.b.net("a", "rs485", "s1:RS.1", "s2:RS.1")
        self.b.net("b", "rs485", "s1:RS.2", "s2:RS.2")
        self.assertEqual(len(self.breaks("servo_id_twice", "s1", "s2", "a", "b")), 1)
        self.b.nets["b"]["pins"] = []
        self.b.nets["a"].update(function="gpio", pins=[])
        self.assertFalse(self.b.of("servo_id_twice"))

    def test_not_checkable_of_servos_that_do_not_say_who_they_are(self):
        self.b = chain(2)
        self.b.components["s1"]["settings"]["servo_id"] = 1
        self.assertTrue(any("servo_id" in f["text"]["en"] for f in self.breaks("not_checkable", "s2", level="info")))
        self.b.components["s2"]["settings"]["servo_id"] = 2
        self.assertFalse(any("servo_id" in f["text"]["en"] for f in self.b.of("not_checkable")))

    def test_level_too_high(self):
        self.b.net("pull", "gpio", "computer:J8.11", "computer:J8.1")
        self.assertFalse(self.b.of("level_too_high"))
        self.b.nets["pull"]["pins"] = ["computer:J8.11", "regulator:J2.1"]
        self.breaks("level_too_high", "computer:J8.11")

    def test_supply_out_of_range(self):
        self.b.off("computer:USBC.1")
        self.b.nets["logic_on"]["pins"].append("computer:USBC.1")
        self.breaks("supply_out_of_range", "computer:USBC.1")

    def test_supply_out_of_range_too_low(self):
        self.b.off("hip_yaw_l:J1.1")
        self.b.nets["5v"]["pins"].append("hip_yaw_l:J1.1")
        self.breaks("supply_out_of_range", "hip_yaw_l:J1.1")

    def test_supply_out_of_range_of_a_fuse_and_a_switch(self):
        """A blade fuse is of 32 V and this switch of 30 V: with eight cells the drivers go on being fine, and they do not."""
        self.b.parts["tattu-funfly-6s-1300"]["electrical"]["supply_max_v"]["value"] = 33.6
        found = self.breaks("supply_out_of_range")
        self.assertEqual(sorted(a["id"].split(":")[0] for f in found for a in f["at"] if a["kind"] == "pin"), ["logic_fuse", "main_fuse", "switch"])

    def test_voltage_differs(self):
        self.b.nets["5v"]["voltage_v"] = 12
        found, = self.breaks("voltage_differs", "5v", "regulator:J1.1")
        self.assertIn("«5V» dice 12 V, y lo que da «Regulador de 5 V» es 5 V", found["text"]["es"])

    def test_voltage_differs_of_a_battery_also_after_its_fuse(self):
        low, high = (self.b.parts["tattu-funfly-6s-1300"]["electrical"][k]["value"] for k in ("supply_min_v", "supply_max_v"))
        for net in ("bat", "bat_motors", "logic_on", "motors_l_b"):
            for volts, right in ((low, True), (high, True), (24, True), (60, False), (low - 0.2, False), (high + 0.2, False)):
                with self.subTest(net, volts=volts):
                    self.b.nets[net]["voltage_v"] = volts
                    self.assertEqual(self.b.lit("voltage_differs"), set() if right else {net, "battery:XT60.1"})
            self.b.nets[net]["voltage_v"] = None
            self.assertFalse(self.b.of("voltage_differs"))

    def test_voltage_differs_of_one_figure_is_within_5_percent(self):
        for volts, right in ((4.75, True), (5.25, True), (4.7, False), (5.3, False)):
            with self.subTest(volts):
                self.b.nets["5v"]["voltage_v"] = volts
                self.assertEqual(not self.b.of("voltage_differs"), right)

    def test_voltage_differs_of_a_signal_and_a_ground(self):
        self.b.put("second", "raspberry-pi-zero-2-w")
        self.b.net("line", "uart", "computer:J8.8", "second:J8.10", volts=3.3)
        self.assertFalse(self.b.of("voltage_differs"))
        self.b.nets["line"]["voltage_v"] = 5
        self.breaks("voltage_differs", "line", "computer:J8.8")
        self.b.nets["line"]["voltage_v"], self.b.nets["gnd"]["voltage_v"] = 3.3, 5
        self.breaks("voltage_differs", "gnd")

    def test_not_checkable_when_what_feeds_does_not_say_its_voltage(self):
        next(p for p in self.b.parts["pololu-4091-d36v50f5"]["pins"] if p["id"] == "J1.1")["level_v"] = None
        self.b.nets["5v"]["voltage_v"] = 12
        self.assertFalse(self.b.of("voltage_differs"))
        self.assertTrue(any("only what the design says" in f["text"]["en"] for f in self.breaks("not_checkable", "5v", "sda", level="info")))

    def test_no_supply(self):
        self.b.off("logic_fuse:IN.1")
        self.breaks("no_supply", "regulator:J1.4")
        self.assertNotIn("power:P7.1", self.b.lit("no_supply"))     # the motors go through the other fuse

    def test_supplies_in_parallel(self):
        self.b.put("second", "pololu-4091-d36v50f5")
        self.b.nets["logic_on"]["pins"].append("second:J1.4")
        self.assertFalse(self.b.of("supplies_in_parallel"))
        self.b.nets["5v"]["pins"].append("second:J1.1")
        self.breaks("supplies_in_parallel", "regulator:J1.1", "second:J1.1")

    def test_too_much_current(self):
        for c in self.b.components.values():
            if "max_power_w" in c["settings"]:
                c["settings"]["max_power_w"] = 250                  # what the driver gives, at most
        lit = self.b.lit("too_much_current")
        self.assertLessEqual({"main_fuse", "power", "battery"}, lit)
        self.assertIn("motors_plus", lit)

    def test_too_much_current_in_a_thin_wire(self):
        self.b.wire("power_yaw_l_1")["awg"] = 28
        self.assertIn("power_yaw_l_1", {a["id"] for f in self.b.of("too_much_current") if f["level"] == "error" for a in f["at"]})

    def test_breaks_too_much(self):
        """The mushroom, in the line of the motors."""
        self.b.off("power:P7.1")
        self.b.off("estop:T11.1", "estop:T12.1")
        self.b.nets["bat_motors"]["pins"].append("estop:T11.1")
        self.b.net("motors_on", "power", "estop:T12.1", "power:P7.1")
        found = self.breaks("breaks_too_much", "estop", "bat_motors")
        self.assertIn("27.8 A", found[0]["text"]["en"])
        self.assertIn("0,55 A", found[0]["text"]["es"])

    def test_breaks_too_much_leaves_alone_what_it_can_cut(self):
        self.assertFalse(self.b.of("breaks_too_much"))              # the main switch, in the line of the computer

    def test_needed_pin_free(self):
        self.b.off("knee_l:J1.1")
        self.breaks("needed_pin_free", "knee_l:J1.1")

    def test_pin_in_two_nets(self):
        self.b.nets["sda"]["pins"].append("computer:J8.5")
        self.breaks("pin_in_two_nets", "computer:J8.5", "sda", "scl")

    def test_wire_off_its_net(self):
        self.b.wire("imu_3")["to"] = "imu:CONN3.4"
        self.breaks("wire_off_its_net", "imu_3", "imu:CONN3.4")

    def test_net_not_wired(self):
        self.b.design["wires"].remove(self.b.wire("imu_4"))
        self.breaks("net_not_wired", "scl")

    def test_bend_too_tight(self):
        w = self.b.wire("stop_a")
        w["path_mm"] = [w["path_mm"][0], [0, 0, 0], w["path_mm"][-1]]
        w["path_mm"][1] = [w["path_mm"][0][0] + 0.5, w["path_mm"][0][1] + 3, w["path_mm"][0][2]]
        self.breaks("bend_too_tight", "stop_a", level="warning")

    def test_not_checkable(self):
        del self.b.components["knee_l"]["settings"]["max_power_w"]
        self.breaks("not_checkable", "knee_l", level="info")

    def test_not_checkable_without_wires(self):
        self.b.design["wires"], self.b.design["cables"] = [], []
        said = " ".join(f["text"]["en"] for f in self.breaks("not_checkable", level="info"))
        self.assertIn("no wires yet", said)
        self.assertFalse(self.b.of("net_not_wired"))

    def test_not_checkable_of_a_contact_without_figure(self):
        self.b.parts["nkk-s821"]["electrical"]["max_a"]["value"] = None
        self.breaks("not_checkable", "switch", level="info")


class ThroughFusesAndContacts(unittest.TestCase):
    """The voltage and the current get to the other side of a fuse, a switch, an emergency stop and a connector in between."""
    def chain(self):
        b = Bench()
        b.off("regulator:J1.4", "estop:T11.1", "estop:T12.1")
        b.nets["logic_on"]["pins"].append("estop:T11.1")
        plug = {**b.parts["can-terminator-ph3"], "id": "plug", "pins": [], "banks": [], "links": [{"id": "V", "function": "power", "level_v": None, "pins": ["A.1", "B.1"]}]}
        plug["pins"] = [{**b.parts["fuse-ato-5a"]["pins"][0], "id": p, "max_v": None, "max_a": None} for p in ("A.1", "B.1")]
        plug["electrical"] = {**plug["electrical"], "can_termination": None}
        b.parts["plug"] = plug
        b.put("plug", "plug")
        b.net("after_stop", "power", "estop:T12.1", "plug:B.1")     # the plug goes in the other way round: it makes no difference
        b.net("after_plug", "power", "plug:A.1", "regulator:J1.4")
        b.design["wires"], b.design["cables"] = [], []
        return b

    def test_nothing_is_without_supply(self):
        b = self.chain()
        self.assertFalse(b.of("no_supply"))
        self.assertFalse(b.of("supply_out_of_range"))

    def test_without_the_battery_the_two_that_come_first_are(self):
        """And not the ten drivers after them: they are off because of those."""
        b = self.chain()
        b.off("battery:XT60.1")
        self.assertEqual({p for p in b.lit("no_supply") if ":" in p}, {"regulator:J1.4", "power:P7.1"})

    def test_two_fuses_that_feed_each_other_do_not_give_voltage(self):
        b = Bench()
        b.off("main_fuse:IN.1", "main_fuse:OUT.1", "power:P7.1")
        b.nets["bat_motors"]["pins"] += ["power:P7.1", "power:P1.1"]
        self.assertIn("power:P7.1", b.lit("no_supply"))

    def test_its_voltage_is_that_of_the_battery(self):
        b = self.chain()
        b.parts["tattu-funfly-6s-1300"]["electrical"]["supply_max_v"]["value"] = 60
        self.assertLessEqual({"regulator:J1.4", "knee_l:J1.1"}, b.lit("supply_out_of_range"))

    def test_its_current_is_counted(self):
        b = self.chain()
        b.components["computer"]["settings"]["max_a"] = 60
        self.assertLessEqual({"logic_fuse", "regulator"}, b.lit("too_much_current"))
        self.assertLessEqual({"estop"}, b.lit("breaks_too_much"))


class WhatItSays(unittest.TestCase):
    def test_what_is_lit_up_exists(self):
        b = Bench()
        for x in ("end_l", "main_fuse", "regulator"):
            b.drop(x)
        there = {"component": set(b.components), "net": set(b.nets), "wire": {w["id"] for w in b.design["wires"]},
                 "pin": {f"{c['id']}:{p['id']}" for c in b.design["components"] for p in b.parts[c["part"]]["pins"]}}
        findings = b.check()["findings"]
        self.assertGreater(len(findings), 5)
        for f in findings:
            for a in f["at"]:
                self.assertIn(a["id"], there[a["kind"]], f)

    def test_the_figures_in_spanish_have_a_comma_and_the_names_keep_their_points(self):
        f = rules.found("«a 1.5» 2.5 A J1.1", "«a 1.5» 2.5 A J1.1")
        self.assertEqual(f["text"]["es"], "«a 1.5» 2,5 A J1.1")

    def test_errors_go_first(self):
        b = Bench()
        b.drop("end_l")
        levels = [f["level"] for f in b.check()["findings"]]
        self.assertEqual(levels, sorted(levels, key=("error", "warning", "info").index))


if __name__ == "__main__":
    unittest.main()
