"""Each rule is broken on purpose, starting from the example, which breaks none."""
import sys
import time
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

    def past_a_plug(self, *grounds):
        """A computer that talks to another one past a plug, with other names there. `grounds`: the ways of the plug on the ground of each side."""
        b = Bench(empty=True)
        loose = b.parts["fuse-ato-5a"]["pins"][0]
        made = {**b.parts["can-terminator-ph3"], "id": "plug", "banks": [], "pins": [{**loose, "id": p, "function": f, "type": "passive", "needed": False}
                for p, f in (("A.1", "uart"), ("A.2", "ground"), ("B.1", "uart"), ("B.2", "ground"))],
                "links": [{"id": "S", "function": "uart", "level_v": None, "pins": ["A.1", "B.1"]}, {"id": "G", "function": "ground", "level_v": 0, "pins": ["A.2", "B.2"]}]}
        made["electrical"] = {**made["electrical"], "can_termination": None}
        b.parts["plug"] = made
        b.put("one", "raspberry-pi-zero-2-w")
        b.put("other", "raspberry-pi-zero-2-w")
        b.put("plug", "plug")
        b.net("here", "uart", "one:J8.8", "plug:A.1")
        b.net("there", "uart", "plug:B.1", "other:J8.10")
        b.net("gnd", "ground", "one:J8.6", *(["plug:A.2"] if "A" in grounds else []))
        b.net("gnd2", "ground", "other:J8.6", *(["plug:B.2"] if "B" in grounds else []))
        self.b = b

    def test_no_common_ground_past_a_plug(self):
        """The line and the ground have another name at the other side."""
        self.past_a_plug("A", "B")
        self.assertFalse(self.b.of("no_common_ground"))
        for grounds in (("A",), ("B",), ()):
            self.past_a_plug(*grounds)
            found, = self.breaks("no_common_ground", "one", "other", "here", "there")
            self.assertNotIn("plug", {a["id"] for a in found["at"]})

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
        self.assertTrue(any("The identifier of" in f["text"]["en"] for f in self.breaks("not_checkable", "s2", level="info")))
        self.b.components["s2"]["settings"]["servo_id"] = 2
        self.assertFalse(any("The identifier of" in f["text"]["en"] for f in self.b.of("not_checkable")))

    def test_level_too_high(self):
        self.b.net("pull", "gpio", "computer:J8.11", "computer:J8.1")
        self.assertFalse(self.b.of("level_too_high"))
        self.b.nets["pull"]["pins"] = ["computer:J8.11", "regulator:J2.1"]
        self.breaks("level_too_high", "computer:J8.11")

    def test_level_too_high_of_what_the_design_says(self):
        """The voltage of a battery, to be measured by a pin that takes 3.3 V: nobody knows what gives it, but the line says 7.2 V."""
        its = self.b.parts["pololu-4091-d36v50f5"]
        its["links"] = [k for k in its["links"] if not k.get("one_way")]     # as if its part did not say where what there is on its `VRP` comes from
        self.b.net("sense", "analog", "regulator:J1.5", "computer:J8.11", volts=7.2)
        found, = self.breaks("level_too_high", "computer:J8.11", "sense")
        self.assertIn("«SENSE» dice 7,2 V", found["text"]["es"])
        self.b.nets["sense"]["voltage_v"] = 3.3
        self.assertFalse(self.b.of("level_too_high"))
        self.b.nets["sense"]["voltage_v"] = None
        self.assertFalse(self.b.of("level_too_high"))

    def test_level_too_high_of_what_feeds_it_from_inside(self):
        """The same with a pin that is the supply inside its part: up to what the battery gives when full, whatever the line says."""
        self.b.parts["pololu-4091-d36v50f5"]["links"].append({"id": "SENSE", "function": "power", "level_v": None, "pins": ["J1.4", "J1.5"]})
        for volts in (None, 3.3):
            self.b.off("regulator:J1.5", "computer:J8.11")
            self.b.net(f"sense{volts}", "analog", "regulator:J1.5", "computer:J8.11", volts=volts)
            found, = self.breaks("level_too_high", "computer:J8.11", "regulator:J1.5")
            self.assertIn(f"pone {self.b.parts['tattu-funfly-6s-1300']['electrical']['supply_max_v']['value']:g} V".replace(".", ","), found["text"]["es"])

    def test_supply_out_of_range(self):
        self.b.off("computer:USBC.1")
        self.b.nets["logic_on"]["pins"].append("computer:USBC.1")
        self.breaks("supply_out_of_range", "computer:USBC.1")

    def test_supply_out_of_range_too_low(self):
        self.b.off("ankle_l:J1.1")
        self.b.nets["5v"]["pins"].append("ankle_l:J1.1")
        self.breaks("supply_out_of_range", "ankle_l:J1.1")
        self.assertNotIn("computer:USBC.1", self.b.lit("supply_out_of_range"))

    def test_supply_out_of_range_through_a_board(self):
        """That of a hip hands its supply on to the next one: joined to the 5 V, what gets to the computer by it are those of the battery."""
        self.b.off("hip_yaw_l:J1.1")
        self.b.nets["5v"]["pins"].append("hip_yaw_l:J1.1")
        self.breaks("supply_out_of_range", "computer:USBC.1")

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
        for p in self.b.parts["pololu-4091-d36v50f5"]["pins"]:      # any pin of its way out says it
            if p["name"] == "VOUT":
                p["level_v"] = None
        self.b.nets["5v"]["voltage_v"] = 12
        self.assertFalse(self.b.of("voltage_differs"))
        self.assertTrue(any("only what the design says" in f["text"]["en"] for f in self.breaks("not_checkable", "5v", level="info")))
        self.assertNotIn("sda", {a["id"] for f in self.b.of("not_checkable") if "only what the design says" in f["text"]["en"] for a in f["at"]})     # that of a bus is that of its pull-ups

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

    def test_supplies_in_parallel_past_a_fuse(self):
        self.b.put("second", "tattu-funfly-6s-1300")
        self.b.nets["bat_logic"]["pins"].append("second:XT60.1")
        self.breaks("supplies_in_parallel", "battery:XT60.1", "second:XT60.1")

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

    def test_too_much_current_of_several_wires_is_said_once(self):
        thin = {f"power_{x}_{s}_1" for x in ("yaw", "pitch", "ankle") for s in "lr"}
        for w in thin:
            self.b.wire(w)["awg"] = 30
        found, = [f for f in self.b.of("too_much_current") if f["level"] == "error"]
        self.assertEqual({a["id"] for a in found["at"]}, thin)
        self.assertIn("6 hilos pueden llevar más de lo que aguantan al aire", found["text"]["es"])
        for alike in ("«power_pitch_l_1» y 3 más pueden llevar 2,2 A cada uno", "«power_ankle_l_1» y 1 más pueden llevar 1,1 A cada uno"):
            self.assertIn(alike, found["text"]["es"])

    def test_a_gauge_between_two_of_the_table_is_that_of_the_thinner_one(self):
        for awg, used, table in ((21, 22, rules.AMPACITY), (20, 20, rules.AMPACITY), (19, 20, rules.CAUTIOUS)):
            self.assertEqual(rules.takes(table, awg), (table[used], used))
        for awg in (None, 7, 31):                                   # neither thicker nor thinner than all of them
            self.assertIsNone(rules.takes(rules.AMPACITY, awg))
        self.b.wire("power_yaw_l_1")["awg"] = 21
        said = next(f for f in self.b.of("not_checkable") if "AWG 21" in f["text"]["es"])
        self.assertIn("lo del AWG 22", said["text"]["es"])
        self.assertEqual([a["id"] for a in said["at"]], ["power_yaw_l_1"])
        self.b.components["hip_yaw_l"]["settings"]["max_power_w"] = 250
        self.assertTrue(any("AWG 21 (no está en la tabla: el dato del 22)" in f["text"]["es"] for f in self.b.of("too_much_current")))

    def test_breaks_too_much(self):
        """The mushroom, in the line of the motors."""
        self.b.off("power:P7.1")
        self.b.off("estop:T11.1", "estop:T12.1")
        self.b.nets["bat_motors"]["pins"].append("estop:T11.1")
        self.b.net("motors_on", "power", "estop:T12.1", "power:P7.1")
        found = self.breaks("breaks_too_much", "estop", "bat_motors")
        self.assertIn("11.1 A", found[0]["text"]["en"])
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

    def test_wire_off_its_net_of_two_is_said_once(self):
        self.b.wire("imu_3")["to"], self.b.wire("imu_4")["to"] = "imu:CONN3.4", "imu:CONN3.3"
        found, = self.breaks("wire_off_its_net", "imu_3", "imu_4", "imu:CONN3.4", "imu:CONN3.3")
        for w in ("«imu_3»", "«imu_4»"):
            self.assertIn(w, found["text"]["es"])

    def test_net_not_wired(self):
        self.b.design["wires"].remove(self.b.wire("imu_4"))
        self.breaks("net_not_wired", "scl")

    def test_net_not_wired_of_two_is_said_once(self):
        for w in ("imu_3", "imu_4"):
            self.b.design["wires"].remove(self.b.wire(w))
        found, = self.breaks("net_not_wired", "scl", "sda", "computer:J8.3", "computer:J8.5")
        self.assertIn("A 2 líneas les faltan hilos", found["text"]["es"])

    def test_bend_too_tight(self):
        w = self.b.wire("stop_a")
        w["path_mm"] = [w["path_mm"][0], [0, 0, 0], w["path_mm"][-1]]
        w["path_mm"][1] = [w["path_mm"][0][0] + 0.5, w["path_mm"][0][1] + 3, w["path_mm"][0][2]]
        self.breaks("bend_too_tight", "stop_a", level="warning")

    def test_bend_too_tight_of_many_is_said_once_with_the_worst(self):
        """The worst is the one farthest under its own limit, and not the one with the least radius."""
        for ident, side, d in (("stop_a", 6.0, 1.0), ("imu_1", 6.0, 3.0), ("imu_2", 6.0, 1.5)):
            self.b.wire(ident).update(d_mm=d, path_mm=[[0, 0, 0], [side, 0, 0], [side, side, 0]])
        found, = self.breaks("bend_too_tight", "stop_a", "imu_1", "imu_2", level="warning")
        self.assertEqual(len(found["at"]), 3)
        radii = self.b.check()["wires"]
        worst = min(("stop_a", 1.0), ("imu_1", 3.0), ("imu_2", 1.5), key=lambda a: radii[a[0]]["min_radius_mm"] / a[1])[0]
        self.assertIn(f"3 hilos se doblan demasiado. El peor: «{worst}» se dobla a", found["text"]["es"])

    def test_short_circuit(self):
        """The way out of the regulator, on the ground."""
        self.b.nets["gnd"]["pins"].append("regulator:J2.1")
        self.breaks("short_circuit", "regulator:J2.1", "gnd")

    def test_supply_on_another_line_of_what_is_none(self):
        """A phase, a ground or a signal that is written as another thing."""
        for net, function in (("hip_yaw_l_a", "control"), ("can_h_l", "power"), ("gnd", "gpio"), ("stop_a", "ground")):
            with self.subTest(net):
                self.b = Bench()
                self.b.nets[net]["function"] = function
                self.breaks("supply_on_another_line", net, level="warning")
        self.b.nets["sda"]["function"], self.b.nets["stop_a"]["function"] = "can", "gpio"  # one signal for another one: it hides less
        self.assertEqual({(f["level"], f["at"][0]["id"]) for f in self.b.of("supply_on_another_line")}, {("info", "sda")})

    def test_supply_on_another_line(self):
        self.b.nets["motors_l_b"]["function"] = "control"
        self.breaks("supply_on_another_line", "hip_pitch_l:J1.1", "motors_l_b", level="warning")      # nothing is wrong but the word

    def test_baud_differs(self):
        for x, speed in (("knee_l", 1_000_000), ("ankle_l", 1_000_000), ("knee_r", 500_000)):
            self.b.components[x]["settings"]["baud"] = speed
        self.assertFalse(self.b.of("baud_differs"))                 # that of the right leg is on another bus
        self.b.components["ankle_l"]["settings"]["baud"] = 500_000
        self.breaks("baud_differs", "knee_l", "ankle_l", "can_h_l")

    def test_own_switch_in_parallel(self):
        self.b.parts["mjpower-ss"]["own_switches"] = [{"id": "SW1", "pins": ["J2.3", "J2.4"]}]
        self.b.components["power"]["settings"]["SW1"] = False
        self.assertFalse(self.b.of("own_switch_in_parallel"))
        del self.b.components["power"]["settings"]["SW1"]
        self.breaks("own_switch_in_parallel", "power", "estop", "power:J2.3", level="warning")
        self.b.components["power"]["settings"]["SW1"] = True
        self.breaks("own_switch_in_parallel", "power", "estop", "power:J2.3")

    def test_ground_rings(self):
        """A ground in the CAN cable, beside that of the supply."""
        self.b.nets["gnd"]["pins"] += ["knee_l:CAN_DBG1.3", "ankle_l:CAN_DBG1.3"]
        before = len(self.b.lit("ground_rings"))
        self.b.design["wires"].append({**self.b.wire("can_ankle_l_1"), "id": "can_ankle_l_3", "net": "gnd", "from": "knee_l:CAN_DBG1.3", "to": "ankle_l:CAN_DBG1.3"})
        self.breaks("ground_rings", "can_ankle_l_3", "power_ankle_l_2", level="info")
        self.assertGreater(len(self.b.lit("ground_rings")), before)

    def test_wire_off_its_contact(self):
        self.assertFalse(self.b.of("wire_off_its_contact"))
        self.b.wire("imu_1")["path_mm"] = [[x, y, z - 9] for x, y, z in self.b.wire("imu_1")["path_mm"]]
        self.breaks("wire_off_its_contact", "imu_1", level="warning")

    def test_a_wire_in_the_hole_of_another_line(self):
        """However near they are: 1 mm in the sensor, 2.54 in the regulator."""
        for one, other, end in (("logic_plus", "logic_minus", -1), ("imu_1", "imu_2", -1)):
            with self.subTest(one):
                b = Bench()
                p, q = b.wire(one), b.wire(other)
                pins = [w["from" if end == 0 else "to"] for w in (p, q)]
                p["path_mm"][end], q["path_mm"][end] = q["path_mm"][end], p["path_mm"][end]
                self.b = b
                self.breaks("wire_off_its_contact", one, other, *pins)
                b.wire(one)["path_mm"].reverse()                   # written from its other end, it says the same
                self.breaks("wire_off_its_contact", one, other, *pins)

    def test_contact_in_the_air(self):
        self.assertFalse(self.b.of("contact_in_the_air"))
        plug, = self.b.parts["tattu-funfly-6s-1300"]["connectors"]
        plug["at"] = [0, 0, plug["at"][2] + 22.7 + 8.1]             # over the box of the battery
        self.breaks("contact_in_the_air", "battery", "battery:XT60.1", "battery:XT60.2", level="warning")

    def test_contact_in_the_air_of_a_solid_is_not_known(self):
        """It has a board, but what stands on it is in its solid, which the rules do not read."""
        imu = self.b.parts["adafruit-4754-bno085"]
        self.assertFalse([f for f in self.b.of("not_checkable") if "in the air" in f["text"]["en"]])
        for k in imu["connectors"]:
            k["at"][2] += 30
        self.assertFalse(self.b.of("contact_in_the_air"))
        found, = [f for f in self.b.of("not_checkable") if "in the air" in f["text"]["en"]]
        self.assertEqual([a["id"] for a in found["at"]], ["imu"])

    def test_not_checkable(self):
        del self.b.components["knee_l"]["settings"]["max_power_w"]
        self.breaks("not_checkable", "knee_l", level="info")

    def test_not_checkable_of_what_nobody_says_that_it_gives_is_said_once(self):
        found, = [f for f in self.b.of("not_checkable") if "can be taken from" in f["text"]["en"]]
        self.assertLessEqual({"computer", "hip_yaw_l"}, {a["id"] for a in found["at"]})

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


class OneNameOrSeveral(unittest.TestCase):
    """A line may go on being «5 V» past a plug or a box of splices, or be another one there. What goes through them is the same."""
    PARTS = {"plug": ("connector", 3, ["A.1", "B.1"]), "box": ("distribution", None, ["IN.1", "X.1", "Y.1", "Z.1"]), "fuse": ("fuse", 8, ["IN.1", "OUT.1"])}

    def robot(self, one_name, *, amps=1.0, third=2.0, rest=(), wires=True, ground=True):
        """A regulator, a plug, a box and, from it: a chain of three servos, and by another plug and a fuse, a computer."""
        b = Bench(empty=True)
        loose = b.parts["fuse-ato-5a"]["pins"][0]
        for ident, (kind, most, pins) in self.PARTS.items():
            made = {**b.parts["can-terminator-ph3"], "id": ident, "kind": kind, "banks": [],
                    "pins": [{**loose, "id": p, "type": "passive", "max_v": None, "max_a": most} for p in pins],
                    "links": [{"id": "V", "function": "power", "level_v": None, "pins": pins}]}
            made["electrical"] = {**made["electrical"], "can_termination": None}
            b.parts[ident] = made
        for ident, part in (("battery", "tattu-funfly-6s-1300"), ("reg", "pololu-4091-d36v50f5"), ("main", "plug"), ("box", "box"), ("branch", "plug"), ("fuse", "fuse")):
            b.put(ident, part)
        b.put("pc", "raspberry-pi-zero-2-w", max_a=third)
        for i in (1, 2, 3):
            b.put(f"s{i}", "xl330-m288-t", max_a=amps, servo_id=i)
        b.net("bat", "power", "battery:XT60.1", "reg:J1.4")
        if ground:
            b.net("gnd", "ground", "battery:XT60.2", "reg:J1.2", "pc:J8.6", *(f"s{i}:TTL-A.1" for i in (1, 2, 3)))
        pairs = [("reg:J1.1", "main:A.1"), ("main:B.1", "box:IN.1"), ("box:X.1", "s1:TTL-A.2"), ("s1:TTL-B.2", "s2:TTL-A.2"), ("s2:TTL-B.2", "s3:TTL-A.2"),
                 ("box:Y.1", "branch:B.1"), ("branch:A.1", "fuse:OUT.1"), ("fuse:IN.1", "pc:J8.2"), *rest]
        for i, pair in enumerate(pairs):
            if one_name and i:
                b.nets["v0"]["pins"] += [p for p in pair if p not in b.nets["v0"]["pins"]]
            else:
                b.net(f"v{i}", "power", *pair, volts=5)
                b.nets[f"v{i}"]["name"] = "5V"
        if wires:
            b.design["wires"] = [{"id": f"w{i}", "net": "v0" if one_name else f"v{i}", "from": p, "to": q, "awg": 24, "color": "red", "d_mm": 1.4,
                                  "path_mm": [[0, 0, 0], [50, 0, 0]], "label": None, "cable": None} for i, (p, q) in enumerate(pairs)]
        return b

    def said(self, b):
        """Without the lines, that are others."""
        return {(f["code"], f["level"], f["text"]["es"], frozenset(a["id"] for a in f["at"] if a["kind"] != "net")) for f in b.check()["findings"]}

    def test_the_two_say_the_same(self):
        self.maxDiff = None
        for amps, third in ((0.1, 0.1), (1.0, 2.0), (0.5, 3.5), (2.0, 9.0), (4.0, 0.1)):
            with self.subTest(amps, third=third):
                for ground in (True, False):
                    one, several = (self.robot(x, amps=amps, third=third, ground=ground) for x in (True, False))
                    self.assertEqual(self.said(one), self.said(several))

    def test_a_plug_carries_what_hangs_from_it(self):
        """The servos ask for 3 A and the computer for 2: the first plug, of 3 A, does not let the 5 through, and the one of the computer does."""
        b = self.robot(True)
        found = [f for f in b.of("too_much_current") if any(a["kind"] == "component" for a in f["at"]) and "no fuse" not in f["text"]["en"] and "before the fuse blows" not in f["text"]["en"]]     # its fuse, of 8 A, is too big for the wire after it, and that is another matter
        self.assertEqual([{a["id"] for a in f["at"]} for f in found], [{"main", "v0"}])
        self.assertIn("5.0 A at once", found[0]["text"]["en"])
        self.assertFalse(any("ring" in f["text"]["en"] for f in b.of("not_checkable")))

    def test_what_it_lights_up_is_of_the_design(self):
        b = self.robot(True, amps=4.0)
        nets = {a["id"] for f in b.check()["findings"] for a in f["at"] if a["kind"] == "net"}
        self.assertLessEqual(nets, set(b.nets))

    def test_a_ring_is_still_said(self):
        for one_name in (True, False):
            with self.subTest(one_name):
                b = self.robot(one_name, rest=[("box:Z.1", "s3:TTL-B.2")])
                self.assertTrue(any("close a ring" in f["text"]["en"] for f in b.of("not_checkable")))

    def test_a_wire_that_goes_round_a_fuse_closes_a_ring(self):
        b = self.robot(True, rest=[("fuse:IN.1", "branch:A.1")])
        self.assertTrue(any("close a ring" in f["text"]["en"] for f in b.of("not_checkable")))

    def test_without_its_wires_it_says_that_it_does_not_know(self):
        b = self.robot(True, wires=False)
        said = [f for f in b.of("not_checkable") if "How much current goes through" in f["text"]["en"]]
        self.assertEqual({a["id"] for f in said for a in f["at"]}, {"main", "box", "branch", "fuse", "v0"})
        self.assertFalse({"main", "box", "branch", "fuse"} & b.lit("too_much_current"))


class LongChains(unittest.TestCase):
    """One after another, as many as a design may have. On two busy cores of a laptop, 0.2 s the first one and 0.5 s the second. Before, one
    went out of the stack and the other took more than 100 s. And twice as many take twice as long, and not four times: what is worked out once
    for each point of the design, and goes through the whole of it, is seen here."""
    def test_twice_as_many_take_twice_as_long(self):
        """By what is called, and not by the clock, which goes as the machine is."""
        def calls(n):
            b, count = Bench(empty=True), 0
            b.put("battery", "tattu-funfly-6s-1300")
            back = "battery:XT60.1"
            for i in range(n):
                b.put(f"r{i}", "pololu-4091-d36v50f5")
                b.net(f"n{i}", "power", back, f"r{i}:J1.4")
                back = f"r{i}:J1.1"
                b.put(f"s{i}", "xl330-m288-t", servo_id=i)
            for net, function, way, first in (("v", "power", 2, back), ("d", "servo", 3, None), ("g", "ground", 1, "battery:XT60.2")):
                b.net(net, function, *filter(None, [first]), *(f"s{i}:TTL-A.{way}" for i in range(n)))

            def each(frame, event, arg):
                nonlocal count
                count += 1
            before = sys.getprofile()
            sys.setprofile(each)
            try:
                b.check()
            finally:
                sys.setprofile(before)
            return count
        few, many = calls(60), calls(240)
        self.assertLess(many, 5 * few, f"{few} and {many}")

    def test_so_do_those_on_one_bus(self):
        """What a line is made for is of the line: looked at again for each of its pins, 500 drivers on a CAN bus took two seconds more."""
        def calls(n):
            b, count = Bench(empty=True), 0
            b.put("battery", "tattu-funfly-6s-1300")
            for i in range(n):
                b.put(f"d{i}", "moteus-c1", can_id=i % 120 + 1, max_power_w=5)
            b.net("v", "power", "battery:XT60.1", *(f"d{i}:J1.1" for i in range(n)))
            b.net("g", "ground", "battery:XT60.2", *(f"d{i}:J1.2" for i in range(n)))
            for way in (1, 2):
                b.net(f"c{way}", "can", *(f"d{i}:{plug}.{way}" for i in range(n) for plug in ("CAN1", "CAN_DBG1")))

            def each(frame, event, arg):
                nonlocal count
                count += 1
            before = sys.getprofile()
            sys.setprofile(each)
            try:
                b.check()
            finally:
                sys.setprofile(before)
            return count
        few, many = calls(60), calls(240)
        self.assertLess(many, 5 * few, f"{few} and {many}")

    def test_regulators(self):
        b = Bench(empty=True)
        b.put("battery", "tattu-funfly-6s-1300")
        back = "battery:XT60.1"
        for i in range(498):
            b.put(f"r{i}", "pololu-4091-d36v50f5")
            b.net(f"n{i}", "power", back, f"r{i}:J1.4")
            back = f"r{i}:J1.1"
        b.put("pc", "raspberry-pi-zero-2-w", max_a=1e-30)
        b.net("end", "power", back, "pc:J8.2")
        started = time.process_time()
        findings = b.check()["findings"]
        self.assertLess(time.process_time() - started, 10)          # of the processor: the clock also counts what the machine does for others
        self.assertIn("r0", {a["id"] for f in findings if f["code"] == "too_much_current" for a in f["at"]})    # each one asks for a little more

    def test_fuses(self):
        b, ways = Bench(empty=True), 500
        fuse = b.parts["fuse-ato-5a"]
        pins = [{**fuse["pins"][0], "id": f"{x}.{i}", "max_a": 5} for i in range(ways) for x in ("IN", "OUT")]
        b.parts["fuses"] = {**fuse, "id": "fuses", "pins": pins, "banks": [], "links": [
            {"id": f"L{i}", "function": "power", "level_v": None, "pins": [f"IN.{i}", f"OUT.{i}"]} for i in range(ways)]}
        b.put("battery", "tattu-funfly-6s-1300")
        back, n = "battery:XT60.1", 0
        for c in range(4):
            b.put(f"f{c}", "fuses")
            for i in range(ways):
                b.net(f"n{n}", "power", back, f"f{c}:IN.{i}")
                b.design["wires"].append({"id": f"w{n}", "net": f"n{n}", "from": back, "to": f"f{c}:IN.{i}", "cable": None, "awg": 20, "colour": None,
                                          "d_mm": 1.8, "path_mm": [[0, 0, 0], [50, 0, 0]]})
                back, n = f"f{c}:OUT.{i}", n + 1
        b.put("pc", "raspberry-pi-zero-2-w", max_a=6)
        b.net("end", "power", back, "pc:J8.2")
        started = time.process_time()
        findings = b.check()["findings"]
        self.assertLess(time.process_time() - started, 10)          # of the processor: the clock also counts what the machine does for others
        lit = {a["id"] for f in findings if f["code"] == "too_much_current" for a in f["at"]}
        self.assertLessEqual({"f0", "f1", "f2", "f3"}, lit)         # the 6 A of the last one go through all of them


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

    def many(self, function="gpio", letters=100, without=("ground",)):
        """A hundred and fifty lines with the longest names there can be, that say a voltage nobody gives, and boards with names as long."""
        b = Bench(empty=True)
        for i in range(60):
            b.put(f"c{i}", "raspberry-pi-zero-2-w", servo_id=7, can_id=7)
            b.components[f"c{i}"]["label"] = {"en": f"{i} ".ljust(letters, "a"), "es": f"{i} ".ljust(letters, "ñ")}
        pins = [p["id"] for p in b.parts[b.components["c0"]["part"]]["pins"] if p["function"] not in without]
        for i in range(150):
            b.net(f"n{i}", function, *(f"c{(i + j) % 60}:{pins[(i // 60 + 3 * j) % len(pins)]}" for j in range(12)), volts=9)
            b.nets[f"n{i}"]["name"] = f"{i} ".ljust(letters, "»" if i % 2 else "x")
        return b

    def test_what_is_said_fits_however_many_and_long_the_names(self):
        for function in ("gpio", "power", "uart", "servo", "i2c", "analog"):
            for wired in (False, True):
                with self.subTest(function, wired=wired):
                    b = self.many(function)
                    if wired:                                       # half of them, and to where they should not go
                        b.design["wires"] = [{"id": f"w{i}", "net": f"n{i}", "from": b.nets[f"n{i}"]["pins"][0], "to": b.nets[f"n{i + 1}"]["pins"][1], "awg": 28,
                                              "cable": None, "colour": None, "d_mm": 9, "path_mm": [[0, 0, 0], [3, 0, 0], [3, 3, 0]]} for i in range(75)]
                    findings = b.check()["findings"]
                    self.assertTrue(findings)
                    for f in findings:
                        for text in f["text"].values():
                            self.assertLessEqual(len(text), rules.LONGEST)
                            self.assertFalse(text.endswith("…"), text)   # it is whole: what is left out are names
                        self.assertLessEqual(len(f["at"]), rules.MOST_LIT)

    def test_a_long_list_says_how_many_more(self):
        said = next(f for f in self.many("rs485", without=("ground", "power", "i2c")).check()["findings"] if f["code"] == "not_checkable" and "es solo lo que dice el diseño" in f["text"]["es"])
        self.assertIn("y 146 más es solo", said["text"]["es"])
        self.assertIn("and 146 more is only", said["text"]["en"])
        self.assertEqual(len(said["at"]), 150)

    def test_what_does_not_fit_is_cut(self):
        text = rules.found("word " * 1000, "🙂" * 1500)["text"]
        for x in text.values():
            self.assertLessEqual(len(x.encode("utf-16-le")) // 2, rules.LONGEST)
            self.assertTrue(x.endswith("…"))

    def test_the_same_fault_hundreds_of_times_is_not_said_one_by_one(self):
        b = Bench(empty=True)
        for i in range(rules.MOST_ALIKE + 50):
            b.put(f"i{i}", "pololu-4091-d36v50f5")
            b.net(f"n{i}", "power", f"i{i}:J1.4", volts=500)
        found = b.of("supply_out_of_range")
        self.assertEqual(len(found), rules.MOST_ALIKE + 1)
        self.assertIn("50 más", found[-1]["text"]["es"])
        self.assertEqual(len({a["id"] for f in found for a in f["at"] if a["kind"] == "pin"}), rules.MOST_ALIKE + 50)

    def test_errors_go_first(self):
        b = Bench()
        b.drop("end_l")
        levels = [f["level"] for f in b.check()["findings"]]
        self.assertEqual(levels, sorted(levels, key=("error", "warning", "info").index))


if __name__ == "__main__":
    unittest.main()
