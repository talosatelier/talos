"""What `build_board.py` cannot read in the files of a board: what each line is for, how its pinout is shared out, and the figures of its maker.

`lines`: net of the board → `id` (the line that is shown inside the board; without it, none), `function`, `level_v`, `name` and `role` of its
pins, `mcu` (which way it goes, seen from the microcontroller) and `pin` (what else its connector pins have). `merged`: nets that are one line
with a small resistor, a filter or a closed switch in between. `also`: pins that a line gets to through a divider. `own_switches`: as the contract says."""

MOTEUS = "https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307"
FDCANUSB = "https://github.com/mjbots/fdcanusb/blob/eb2c3697f1ebfebf2bb77201de753830bfd7f941"
POWER_DIST = "https://github.com/mjbots/power_dist/blob/5936cba4d5ece42328b94f7169f05d28672f154c"
READ = "2026-12-25"
HEIGHTS = {"en": "Where each part goes, its value and the lines come from the files of the board. How high each part is, from its package.",
           "es": "Dónde va cada componente, su valor y las líneas salen de los ficheros de la placa. La altura de cada uno, de su encapsulado."}


MCU = [
    {"id": "mcu_pins", "title": "STM32_open_pin_data, STM32G474C(B-C-E)Ux (BSD-3-Clause)",
     "url": "https://github.com/STMicroelectronics/STM32_open_pin_data/blob/45c04599e2e0a788c5ed9b6218dc5a28a36041f7/mcu/STM32G474C(B-C-E)Ux.xml", "read": READ},
    {"id": "mcu", "title": "STM32G474xB/xC/xE datasheet, DS12288 Rev 6, tables 12 and 17: which pins take 5 V",
     "url": "https://www.st.com/resource/en/datasheet/stm32g474re.pdf", "read": READ}]


def said(value, source, note=None):
    return {"value": value, "origin": "source", "source": source, **({"note": note} if note else {})}


def no_figure(note, origin="not_published"):
    return {"value": None, "origin": origin, "note": note}


def bank(en, es, left, right=()):
    return {"name": {"en": en, "es": es}, "left": list(left), "right": list(right), "verified": True}


def ways(ref, *numbers):
    return [f"{ref}.{n}" for n in numbers]


GROUND = {"function": "ground", "level_v": 0, "name": "GND"}
SUPPLY = {"type": "power_in", "needed": True}
SPI, OUT, IN = {"function": "spi", "level_v": 3.3}, {"mcu": "out"}, {"mcu": "in"}
FIVE_V_TOLERANT = {"type": "bidir", "max_v": 5, "source": "encoders"}

_C1_LINES = {
    "V+": {"id": "VBAT", "function": "power", "name": "V+", "pin": {"type": "power_in", "max_v": 51, "source": "hardware"}},
    "+5V": {"id": "5V", "function": "power", "level_v": 5, "name": "5V", "pin": {"type": "power_out", "max_a": 0.1, "source": "encoders"}},
    "+3V": {"id": "3V3", "function": "power", "level_v": 3.3, "name": "3V3", "pin": {"type": "power_out", "max_a": 0.05, "source": "encoders"}},
    "GND": {"id": "GND", **GROUND},
    "/Gate Driver/DRV8323_CS": {"id": "DRV_CS", **SPI, **OUT, "role": "cs"},
    "/Gate Driver/DRV8323_SCLK": {"id": "DRV_SCK", **SPI, **OUT, "role": "sck"},
    "/Gate Driver/DRV8323_MOSI": {"id": "DRV_MOSI", **SPI, **OUT, "role": "mosi"},
    "/Gate Driver/DRV8323_MISO": {"id": "DRV_MISO", **SPI, **IN, "role": "miso"},
    "/Gate Driver/MOTOR_ENABLE": {"id": "DRV_ENABLE", "function": "control", "level_v": 3.3, **OUT},
    "/Gate Driver/MOTOR_HIZ": {"id": "DRV_HIZ", "function": "control", "level_v": 3.3, **OUT},
    "/Gate Driver/DRV8323_FAULT": {"id": "DRV_FAULT", "function": "control", "level_v": 3.3, **IN},
    "/Gate Driver/MOTOR1": {"id": "PWM_A", "function": "pwm", "level_v": 3.3, **OUT},
    "/Gate Driver/MOTOR2": {"id": "PWM_B", "function": "pwm", "level_v": 3.3, **OUT},
    "/Gate Driver/MOTOR3": {"id": "PWM_C", "function": "pwm", "level_v": 3.3, **OUT},
    "/Current Sense/CUR1": {"id": "CUR1", "function": "analog", "level_v": 3.3, **IN},
    "/Current Sense/CUR2": {"id": "CUR2", "function": "analog", "level_v": 3.3, **IN},
    "/Current Sense/CUR3": {"id": "CUR3", "function": "analog", "level_v": 3.3, **IN},
    "/VT Sense/VBAT_SENSE": {"id": "VBAT_SENSE", "function": "analog", "level_v": 3.3, **IN},
    "/CAN/CAN_TX": {"id": "CAN_TX", "function": "can", "level_v": 3.3, **OUT, "role": "tx"},
    "/CAN/CAN_RX": {"id": "CAN_RX", "function": "can", "level_v": 3.3, **IN, "role": "rx"},
    "/CAN/CAN_P": {"id": "CAN_H", "function": "can", "name": "CAN_H", "role": "canh", "pin": {"type": "bidir"}},
    "/CAN/CAN_N": {"id": "CAN_L", "function": "can", "name": "CAN_L", "role": "canl", "pin": {"type": "bidir"}},
    "/aux1/AS5047_CS": {"id": "ENC_CS", **SPI, **OUT, "role": "cs"},
    "/aux1/AUX1_A": {"id": "ENC_SCK", **SPI, **OUT, "role": "sck"},
    "/aux1/AUX1_C": {"id": "ENC_MOSI", **SPI, **OUT, "role": "mosi"},
    "/aux1/AUX1_B": {"id": "ENC_MISO", **SPI, **IN, "role": "miso"},
    "/H Bridge A/OUTX": {"id": "PHASE_A", "function": "phase", "name": "A", "pin": {"type": "out", "max_a": 20, "source": "hardware"}},
    "/H Bridge B/OUTX": {"id": "PHASE_B", "function": "phase", "name": "B", "pin": {"type": "out", "max_a": 20, "source": "hardware"}},
    "/H Bridge C/OUTX": {"id": "PHASE_C", "function": "phase", "name": "C", "pin": {"type": "out", "max_a": 20, "source": "hardware"}},
    "/aux1/AUX1P_D": {"id": "AUX1_D", "function": "gpio", "level_v": 3.3, "name": "D",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["I2C SCL", "UART RX", "QUAD/PWM 2.1"]}},
    "/aux1/AUX1P_E": {"id": "AUX1_E", "function": "gpio", "level_v": 3.3, "name": "E",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["I2C SDA", "UART TX", "QUAD/PWM 2.2"]}},
    "/aux2/AUX2P_A": {"id": "AUX2_A", "function": "gpio", "level_v": 3.3, "name": "A",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["SPI CLK", "ADC"]}},
    "/aux2/AUX2P_B": {"id": "AUX2_B", "function": "gpio", "level_v": 3.3, "name": "B",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["SPI MISO", "ADC", "I2C SDA", "UART RX"]}},
    "/aux2/AUX2P_C": {"id": "AUX2_C", "function": "gpio", "level_v": 3.3, "name": "C",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["SPI MOSI", "ADC", "I2C SCL", "QUAD/PWM 4.1", "UART TX"]}},
    "/aux2/AUX2P_D": {"id": "AUX2_D", "function": "gpio", "level_v": 3.3, "name": "D",
                      "pin": {**FIVE_V_TOLERANT, "alternates": ["QUAD/PWM 4.2", "UART RX"]}},
    "/VT Sense/VTEMP_MOT": {"id": "TEMP_MOTOR", "function": "analog", "level_v": 3.3, "name": "TEMP", **IN, "pin": {"type": "in"}},
    "/VT Sense/VTEMP_FET": {"function": "analog", "level_v": 3.3, **IN},
    "/stm32g4/SWDIO": {"id": "SWDIO", "function": "control", "level_v": 3.3, "name": "SWDIO", "pin": {"type": "bidir"}},
    "/stm32g4/SWCLK": {"id": "SWCLK", "function": "control", "level_v": 3.3, "name": "SWCLK", **IN, "pin": {"type": "in"}},
    "/stm32g4/NRST": {"id": "NRST", "function": "control", "level_v": 3.3, "name": "NRST", **IN, "pin": {"type": "in"}},
    "/LED Sense/LED1": {"function": "gpio", "level_v": 3.3, **OUT}, "/LED Sense/LED2": {"function": "gpio", "level_v": 3.3, **OUT},
    "/Gate Driver/GHA": {"function": "pwm"}, "/Gate Driver/GHB": {"function": "pwm"}, "/Gate Driver/GHC": {"function": "pwm"},
    "/Gate Driver/GLA": {"function": "pwm"}, "/Gate Driver/GLB": {"function": "pwm"}, "/Gate Driver/GLC": {"function": "pwm"},
}

_CAN_TRANSCEIVER = "TCAN1057AEV-Q1"

BOARDS = {
    "moteus-c1": {
        "name": "moteus-c1 r1.2", "maker": "mjbots", "kind": "foc_driver", "colour": "#17181b",
        "summary": {"en": "Drives one brushless motor (FOC), with its encoder on the back and CAN-FD. Up to 250 W and 20 A peak per phase.",
                    "es": "Mueve un motor sin escobillas (FOC), con su encoder detrás y CAN-FD. Hasta 250 W y 20 A de pico por fase."},
        "drawn": {"by": "TALOS", "from": f"{MOTEUS}/hw/c1/r1.2/moteus_c1.kicad_pcb", "licence": "Apache-2.0", "note": HEIGHTS},
        "connectors": {"J1": ["P", "N"], "CAN1": ["1", "2", "3"], "CAN_DBG1": ["1", "2", "3"], "AUX1": ["1", "2", "3", "4"],
                       "AUX2": ["1", "2", "3", "4", "5", "6", "7"], "SWD1": ["1", "2", "3", "4", "5", "6"], "TEMP1": ["1", "2"],
                       "X1": ["1"], "X2": ["1"], "X3": ["1"], "VP1": ["1"], "VN1": ["1"]},
        "merged": {"GNDPWR": "GND", "/Current Sense/FCUR1": "/Current Sense/CUR1", "/Current Sense/FCUR2": "/Current Sense/CUR2",
                   "/Current Sense/FCUR3": "/Current Sense/CUR3", "/aux1/AUX1_D": "/aux1/AUX1P_D", "/aux1/AUX1_E": "/aux1/AUX1P_E",
                   "/aux2/AUX2_A": "/aux2/AUX2P_A", "/aux2/AUX2_B": "/aux2/AUX2P_B", "/aux2/AUX2_C": "/aux2/AUX2P_C",
                   "/aux2/AUX2_D": "/aux2/AUX2P_D", "Net-(U6-VDD)": "+3V"},
        "also": {"/VT Sense/VBAT_SENSE": ["J1.1"]},
        "lines": _C1_LINES,
        "pins": {"J1.1": SUPPLY, "J1.2": {**SUPPLY, "max_v": None}, "SWD1.6": {"type": "passive", "max_a": None},
                 "U4.SDO": {"type": "open_drain"}, "U4.PAD": {"function": "ground"}},
        "names": {"U4.VDS_SCLK": "SCLK", "U4.GAIN_SCS_N": "nSCS", "U4.MODE_SDO": "SDO", "U4.IDRIVE_SDI": "SDI", "U4.FAULT_N": "nFAULT"},
        "devices": {"U3": ("STM32G474CEU6", "mcu"), "U4": ("DRV8323SRTAR", "gate_driver"), "U5": (_CAN_TRANSCEIVER, "can_transceiver"),
                    "U6": ("AS5047P-ATSM", "encoder"), "U1": ("MAX15062BATA+T", "regulator"), "U2": ("TLV70233PDBVR", "regulator")},
        "firmware": {
            "drv8323_enable": "/Gate Driver/MOTOR_ENABLE", "drv8323_hiz": "/Gate Driver/MOTOR_HIZ", "drv8323_cs": "/Gate Driver/DRV8323_CS",
            "drv8323_mosi": "/Gate Driver/DRV8323_MOSI", "drv8323_miso": "/Gate Driver/DRV8323_MISO", "drv8323_sck": "/Gate Driver/DRV8323_SCLK",
            "drv8323_fault": "/Gate Driver/DRV8323_FAULT", "current1": "/Current Sense/FCUR1", "current2": "/Current Sense/FCUR2",
            "current3": "/Current Sense/FCUR3", "vsense": "/VT Sense/VBAT_SENSE", "tsense": "/VT Sense/VTEMP_FET",
            "msense": "/VT Sense/VTEMP_MOT", "as5047_cs": "/aux1/AS5047_CS", "can_td": "/CAN/CAN_TX", "can_rd": "/CAN/CAN_RX"},
        "banks": [bank("Power", "Alimentación", ["J1.1", "J1.2"], ["VP1.1", "VN1.1"]),
                  bank("Motor", "Motor", ["X1.1", "X2.1", "X3.1"], ["TEMP1.1", "TEMP1.2"]),
                  bank("CAN-FD", "CAN-FD", ways("CAN1", 1, 2, 3), ways("CAN_DBG1", 1, 2, 3)),
                  bank("AUX2 · second encoder", "AUX2 · segundo encoder", ways("AUX2", 1, 2, 3, 4), ways("AUX2", 5, 6, 7)),
                  bank("AUX1 · debug", "AUX1 · depuración", ways("AUX1", 1, 2, 3, 4), ways("SWD1", 1, 2, 3, 4, 5, 6))],
        "electrical": {
            "supply_min_v": said(10, "hardware"), "supply_max_v": said(51, "hardware", "One figure is published, the absolute maximum, and it is used for both"),
            "supply_abs_max_v": said(51, "hardware", "Its firmware, as it comes, only stops at 54 V, which is over it: lower `servo.max_voltage`"),
            "typical_a": no_figure("The input current is not published"),
            "max_a": no_figure("The input current is not published: 250 W up to 28 V, 150 W from 41 V. `servo.max_power_W` lowers it"),
            "can_termination": "none", "i2c": None},
        "sources": [
            {"id": "pcb", "title": "moteus-c1 r1.2, KiCad board and schematic", "url": f"{MOTEUS}/hw/c1/r1.2/moteus_c1.kicad_pcb", "read": READ},
            {"id": "firmware", "title": "moteus firmware, pins of each board", "url": f"{MOTEUS}/fw/moteus_hw.cc", "read": READ},
            {"id": "hardware", "title": "moteus, Hardware Specifications", "url": f"{MOTEUS}/docs/reference/hardware.md", "read": READ},
            {"id": "encoders", "title": "moteus, I/O pin capabilities and auxiliary supplies", "url": f"{MOTEUS}/docs/reference/encoders.md", "read": READ},
            {"id": "termination", "title": "moteus, Pinouts: CAN termination", "url": f"{MOTEUS}/docs/reference/pinouts.md", "read": READ},
            *MCU,
            {"id": "licence", "title": "Apache License 2.0 of mjbots/moteus", "url": f"{MOTEUS}/LICENSE", "read": READ}]},

    "mjcanfd-usb-1x": {
        "name": "mjcanfd-usb-1x r4.2", "maker": "mjbots", "kind": "can_transceiver", "colour": "#17181b",
        "summary": {"en": "USB to CAN-FD. Its 120 ohm termination is put on and off by software, and comes on.",
                    "es": "De USB a CAN-FD. Su terminación de 120 ohmios se pone y se quita por software, y viene puesta."},
        "drawn": {"by": "TALOS", "from": f"{FDCANUSB}/hw/fdcanusb.kicad_pcb", "licence": "Apache-2.0", "note": HEIGHTS},
        "connectors": {"J2": ["A4-B9", "A7", "A6", "A1-B12"], "J1": ["1", "2", "3"], "SWD1": ["1", "2", "3", "4", "5", "6"]},
        "merged": {"/Power Input/USB_F_P": "/Power Input/USB_P", "/Power Input/USB_F_N": "/Power Input/USB_N"},
        "also": {},
        "lines": {
            "+5V": {"id": "VBUS", "function": "power", "level_v": 5, "name": "VBUS", "pin": {"type": "power_in", "needed": True}},
            "+3V": {"id": "3V3", "function": "power", "level_v": 3.3, "name": "3V3"},
            "GND": {"id": "GND", **GROUND},
            "/Power Input/USB_P": {"id": "USB_DP", "function": "usb", "level_v": 3.3, "name": "D+", "role": "dp", "pin": {"type": "bidir", "needed": True}},
            "/Power Input/USB_N": {"id": "USB_DM", "function": "usb", "level_v": 3.3, "name": "D-", "role": "dm", "pin": {"type": "bidir", "needed": True}},
            "/CAN/CAN_TX": {"id": "CAN_TX", "function": "can", "level_v": 3.3, **OUT, "role": "tx"},
            "/CAN/CAN_RX": {"id": "CAN_RX", "function": "can", "level_v": 3.3, **IN, "role": "rx"},
            "/CAN/CAN_STB": {"id": "CAN_STB", "function": "control", "level_v": 3.3, **OUT},
            "/CAN/CAN_P": {"id": "CAN_H", "function": "can", "name": "CAN_H", "role": "canh", "pin": {"type": "bidir"}},
            "/CAN/CAN_N": {"id": "CAN_L", "function": "can", "name": "CAN_L", "role": "canl", "pin": {"type": "bidir"}},
            "/CAN/CAN_TERM": {"function": "control", "level_v": 3.3, **OUT},
            "/stm32g4/SWDIO": {"id": "SWDIO", "function": "control", "level_v": 3.3, "name": "SWDIO", "pin": {"type": "bidir"}},
            "/stm32g4/SWCLK": {"id": "SWCLK", "function": "control", "level_v": 3.3, "name": "SWCLK", **IN, "pin": {"type": "in"}},
            "/stm32g4/NRST": {"id": "NRST", "function": "control", "level_v": 3.3, "name": "NRST", **IN, "pin": {"type": "in"}}},
        "pins": {"J2.4": SUPPLY},
        "names": {},
        "devices": {"U1": ("STM32G474CEU6", "mcu"), "U2": (_CAN_TRANSCEIVER, "can_transceiver"), "U5": ("TLV70233DSER", "regulator")},
        "firmware": {},
        "banks": [bank("USB", "USB", ways("J2", 1, 2, 3, 4)), bank("CAN-FD", "CAN-FD", ways("J1", 1, 2, 3)),
                  bank("Debug", "Depuración", ways("SWD1", 1, 2, 3), ways("SWD1", 4, 5, 6))],
        "electrical": {
            "supply_min_v": no_figure("It is fed from USB"), "supply_max_v": no_figure("It is fed from USB"),
            "supply_abs_max_v": no_figure("It is fed from USB"), "typical_a": no_figure("Not published"), "max_a": no_figure("Not published"),
            "can_termination": "selectable", "i2c": None},
        "sources": [
            {"id": "pcb", "title": "mjcanfd-usb-1x r4.2, KiCad board and schematic", "url": f"{FDCANUSB}/hw/fdcanusb.kicad_pcb", "read": READ},
            {"id": "readme", "title": "mjcanfd-usb-1x / fdcanusb, README", "url": f"{FDCANUSB}/README.md", "read": READ},
            {"id": "termination", "title": "moteus, Pinouts: CAN termination", "url": f"{MOTEUS}/docs/reference/pinouts.md", "read": READ},
            *MCU,
            {"id": "licence", "title": "Apache License 2.0 of mjbots/fdcanusb", "url": f"{FDCANUSB}/LICENSE", "read": READ}]},

    "mjpower-ss": {
        "name": "mjpower-ss r2", "maker": "mjbots", "kind": "distribution", "colour": "#17181b",
        "summary": {"en": "Shares the battery out to six XT30, charges the drivers slowly when it is switched on, and an emergency stop on its switch input cuts all six, "
                          "but only while the small switch of the board itself is off.",
                    "es": "Reparte la batería a seis XT30, carga despacio los drivers al encender, y una seta de emergencia en su entrada de interruptor corta los seis, "
                          "pero solo si el interruptor pequeño de la propia placa está apagado."},
        "drawn": {"by": "TALOS", "from": f"{POWER_DIST}/hw/mjpower-ss/r2/mjpower_ss.kicad_pcb", "licence": "Apache-2.0", "note": HEIGHTS},
        "connectors": {"P7": ["P", "N"], **{f"P{i}": ["2", "1"] for i in range(1, 7)}, "J2": ["1", "2", "3", "4"]},
        "merged": {"/VSWITCHED": "/VIN", "/VCC": "/VIN", "/SENSE": "/VIN"},
        "also": {},
        "lines": {
            "/VIN": {"id": "VBAT", "function": "power", "name": "V+", "pin": {"type": "power_out", "max_v": 54, "source": "readme"}},
            "GND": {"id": "GND", **GROUND},
            "/GATE_DRIVE": {"function": "control"},
            "/SWITCH_LOW": {"id": "SWITCH_G", "function": "control", "name": "SWG", "pin": {"type": "in"}},
            "/SWITCH_HIGH": {"id": "SWITCH_P", "function": "control", "name": "SWP", "pin": {"type": "out"}},
            "Net-(J2-Pin_1)": {"function": "control", "name": "LED+", "pin": {"type": "out"}}},
        "pins": {"P7.1": {**SUPPLY, "max_a": 45}, "P7.2": SUPPLY, "J2.2": {"name": "LED-"}},
        "names": {},
        "devices": {"U1": ("TPS2490DGSR", "hot_swap")},
        "own_switches": [{"id": "SW1", "pins": ["J2.3", "J2.4"]}],  # in parallel with what is joined to them (`reference`, «Onboard Switch»)
        "firmware": {},
        "banks": [bank("Battery · XT90", "Batería · XT90", ways("P7", 1, 2)),
                  bank("Outputs · XT30", "Salidas · XT30", [f"P{i}.{w}" for i in (1, 3, 5) for w in (1, 2)], [f"P{i}.{w}" for i in (2, 4, 6) for w in (1, 2)]),
                  bank("External switch", "Interruptor de fuera", ways("J2", 1, 2), ways("J2", 3, 4))],
        "electrical": {
            "supply_min_v": said(10, "readme"), "supply_max_v": said(54, "readme"), "supply_abs_max_v": no_figure("Only the range is published"),
            "typical_a": said(0.0002, "readme", "What it takes for itself"), "max_a": said(45, "readme", "What goes through it without stopping; 90 A for a moment"),
            "can_termination": None, "i2c": None},
        "sources": [
            {"id": "pcb", "title": "mjpower-ss r2, KiCad board and schematic", "url": f"{POWER_DIST}/hw/mjpower-ss/r2/mjpower_ss.kicad_pcb", "read": READ},
            {"id": "readme", "title": "power_dist and mjpower-ss, Specifications", "url": f"{POWER_DIST}/README.md", "read": READ},
            {"id": "reference", "title": "power_dist and mjpower-ss, pinout and external switch", "url": f"{POWER_DIST}/docs/reference.md", "read": READ},
            {"id": "licence", "title": "Apache License 2.0 of mjbots/power_dist", "url": f"{POWER_DIST}/LICENSE", "read": READ}]},
}
