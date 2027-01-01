"""What `build_board.py` cannot read in the files of a board: what each line is for, how its pinout is shared out, and the figures of its maker.

`lines`: net of the board → `id` (the line that is shown inside the board; without it, none), `function`, `level_v`, `name` and `role` of its
pins, `mcu` (which way it goes, seen from the microcontroller) and `pin` (what else its connector pins have). `merged`: nets that are one line
with a small resistor, a filter or a closed switch in between. `also`: pins that a line gets to through a divider. `own_switches`: as the contract says."""

MOTEUS = "https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307"
FDCANUSB = "https://github.com/mjbots/fdcanusb/blob/eb2c3697f1ebfebf2bb77201de753830bfd7f941"
POWER_DIST = "https://github.com/mjbots/power_dist/blob/5936cba4d5ece42328b94f7169f05d28672f154c"
XT30PW = "https://store.comet.bg/download-file.php?id=30571"
XT30UPB = "https://datasheet.lcsc.com/datasheet/pdf/1062cb8d320432b7b9c1544228df14c9.pdf"
READ = "2026-12-25"
HEIGHTS = {"en": "Where each part goes, its value and the lines come from the files of the board. How high each part is, is assumed, from what its package usually "
                 "measures. The mouths of the connectors, from the sheets of their makers, and what these do not give, measured on their drawings.",
           "es": "Dónde va cada componente, su valor y las líneas salen de los ficheros de la placa. La altura de cada uno es supuesta, la que suele tener su "
                 "encapsulado. Las bocas de los conectores, de las hojas de sus fabricantes, y lo que no dan, medido en sus planos."}


MCU = [
    {"id": "mcu_pins", "title": "STM32_open_pin_data, STM32G474C(B-C-E)Ux (BSD-3-Clause)",
     "url": "https://github.com/STMicroelectronics/STM32_open_pin_data/blob/45c04599e2e0a788c5ed9b6218dc5a28a36041f7/mcu/STM32G474C(B-C-E)Ux.xml", "read": READ,
     "revision": "commit 45c0459, DB V3.0", "kind": "maker"},
    {"id": "mcu", "title": "STM32G474xB/xC/xE datasheet, what its pins take",
     "url": "https://www.st.com/resource/en/datasheet/stm32g474re.pdf", "read": READ, "revision": "DS12288 Rev 6", "kind": "maker"}]


def of(source, at, note=None, condition=None, origin="source"):
    """Where a figure of a pin comes from: `condition`, what has to be so for it to hold, in both languages."""
    return {"origin": origin, **({"source": source, "at": at} if source else {}), **({"note": note} if note else {}),
            **({"condition": dict(zip(("en", "es"), condition))} if condition else {})}


def said(value, source, at, note=None, condition=None):
    return {"value": value, **of(source, at, note, condition)}


def such(en, es, source=None, at=None):
    """Something of the whole part that has to be known to use it."""
    return {"text": {"en": en, "es": es}, **({"source": source, "at": at} if source else {})}


def file(ident, title, url, revision):
    return {"id": ident, "title": title, "url": url, "read": READ, "revision": revision, "kind": "maker"}


def no_figure(note, origin="not_published"):
    return {"value": None, "origin": origin, "note": note}


def bank(en, es, left, right=()):
    return {"name": {"en": en, "es": es}, "left": list(left), "right": list(right), "verified": True}


def ways(ref, *numbers):
    return [f"{ref}.{n}" for n in numbers]


GROUND = {"function": "ground", "level_v": 0, "name": "GND"}
SUPPLY = {"type": "power_in", "needed": True}
SPI, OUT, IN = {"function": "spi", "level_v": 3.3}, {"mcu": "out"}, {"mcu": "in"}
C1_PINS, AUX_POWER = "c1/r5 Pins; c1/r5/n1/x1 Pins (AUX2)", "Auxiliary Port, supplies of each board"
WIRED = "«Do not connect or disconnect while the connector and wiring are energized»"
AWAKE = ("With the board on and the resistors inside the chip off. With the board off, 3.6 V.", "Con la placa encendida y sin las resistencias internas del chip. Apagada, 3,6 V.")
# The other pins of the chip, and what breaks each kind of them (DS12288, tables 12, 14 and 17). Those of 5 V go over the supply of the chip; only two, `FT_c`, do not.
ASLEEP = ("With the board on. With the board off, 0.3 V.", "Con la placa encendida. Apagada, 0,3 V.")
BREAKS = {3.6: (4, None), 5: (7.3, ("With the board on and the resistors inside the chip off: 4 V over its 3.3. With the board off, 4 V.",
                                    "Con la placa encendida y sin las resistencias internas del chip: 4 V por encima de sus 3,3. Apagada, 4 V."))}
FT_C, FT_C_BREAKS = ("PB4", "PB6"), 5.5
# These start with a resistor inside the chip on (table 12, note 5), and with it on they take less (table 14, note 4; table 17, note 3).
STARTS_PULLED = ("PA13", "PA14", "PA15")
PULLED = {"max_v": (3.6, "table 12, note 5; p. 84, table 17, note 3", (
              "As the chip starts, with a resistor inside it on; and with the board off. Once its program takes the resistor off, with the board on, 5 V.",
              "Tal como arranca el chip, con una resistencia interna puesta; y con la placa apagada. Cuando su programa quita la resistencia, con la placa encendida, 5 V.")),
          "abs_max_v": (4, "p. 82, table 14, note 4", (
              "As the chip starts, with a resistor inside it on; and with the board off. Once its program takes the resistor off, with the board on, 7.3 V.",
              "Tal como arranca el chip, con una resistencia interna puesta; y con la placa apagada. Cuando su programa quita la resistencia, con la placa encendida, 7,3 V."))}
WAITS = ("It is for a moment: its maker does not say how long. The same table gives each phase 5 A uncooled and 14 A cooled, without saying how much cooling that is.",
         "Es de un momento: su fabricante no dice cuánto. La misma tabla da a cada fase 5 A sin refrigerar y 14 A refrigerado, sin decir cuánta refrigeración es esa.")
# `max_a` is left with no figure: it is one or the other according to how it is mounted, and there is nowhere to say it. With 14, nothing would be said of one that is not cooled.
PHASE = {"type": "out", "peak_a": 20, "figures_from": {
    "peak_a": of("readme", "Specifications, c1: Uncooled, Cooled and Peak phase current", condition=WAITS)}}


def aux(*others, pulled=False):
    """A way of AUX1 or AUX2, that goes straight to the chip. `pulled`: to one of `STARTS_PULLED`. What the contact takes is what mjbots, who made the board and its program,
    says of it; the sheet of the chip gives two figures of what breaks it, so there is no one to put."""
    on = ("Only with the board on and its program running. With the board off, 3.6 V.", "Solo con la placa encendida y su programa en marcha. Apagada, 3,6 V.") if pulled else AWAKE
    breaks = of(None, None, "The sheet of the chip gives two figures: DS12288 Rev 6, p. 72, table 12, note 5; p. 82, table 14, note 4", (
        "By the sheet of the chip, 4 V while the resistor it starts with is on, and 7.3 V after, with the board on: there is no one figure.",
        "Según la hoja del chip, 4 V mientras tiene puesta la resistencia con la que arranca, y 7,3 V después, con la placa encendida: no hay una sola cifra."),
        "not_published") if pulled else of("mcu", "p. 82, table 14", condition=BREAKS[5][1])
    return {"type": "bidir", "max_v": 5, "abs_max_v": None if pulled else BREAKS[5][0], "alternates": list(others),
            "figures_from": {"max_v": of("encoders", C1_PINS + ", column 5VT", condition=on), "abs_max_v": breaks, "alternates": of("encoders", C1_PINS)}}


TWELVE, CELLS = "Electrical Limits, Abs Max Voltage, «<= 12S»", "Twelve cells of 4.2 V, as its «Electrical Setup» counts them (10S, 42 V; 8S, 33.6 V)"

_C1_LINES = {
    "V+": {"id": "VBAT", "function": "power", "name": "V+", "pin": {"type": "power_in", "max_v": 50.4, "abs_max_v": 51,
           "figures_from": {"max_v": of("hardware", TWELVE, CELLS), "abs_max_v": of("hardware", "Electrical Limits, Abs Max Voltage")}}},
    "+5V": {"id": "5V", "function": "power", "level_v": 5, "name": "5V", "pin": {"type": "power_out", "max_a": 0.1,
            "figures_from": {"max_a": of("encoders", AUX_POWER)}}},
    "+3V": {"id": "3V3", "function": "power", "level_v": 3.3, "name": "3V3", "pin": {"type": "power_out", "max_a": 0.05, "figures_from": {"max_a": of(
        "encoders", AUX_POWER, condition=("They are of the whole board: AUX1, AUX2 and TEMP1 share them.", "Son de la placa entera: se los reparten AUX1, AUX2 y TEMP1."))}}},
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
    "/H Bridge A/OUTX": {"id": "PHASE_A", "function": "phase", "name": "A", "pin": PHASE},
    "/H Bridge B/OUTX": {"id": "PHASE_B", "function": "phase", "name": "B", "pin": PHASE},
    "/H Bridge C/OUTX": {"id": "PHASE_C", "function": "phase", "name": "C", "pin": PHASE},
    "/aux1/AUX1P_D": {"id": "AUX1_D", "function": "gpio", "level_v": 3.3, "name": "D", "pin": aux("I2C SCL", "UART RX", "QUAD/PWM 2.1", pulled=True)},
    "/aux1/AUX1P_E": {"id": "AUX1_E", "function": "gpio", "level_v": 3.3, "name": "E", "pin": aux("I2C SDA", "UART TX", "QUAD/PWM 2.2")},
    "/aux2/AUX2P_A": {"id": "AUX2_A", "function": "gpio", "level_v": 3.3, "name": "A", "pin": aux("SPI CLK", "ADC")},
    "/aux2/AUX2P_B": {"id": "AUX2_B", "function": "gpio", "level_v": 3.3, "name": "B", "pin": aux("SPI MISO", "ADC", "I2C SDA", "UART RX")},
    "/aux2/AUX2P_C": {"id": "AUX2_C", "function": "gpio", "level_v": 3.3, "name": "C", "pin": aux("SPI MOSI", "ADC", "I2C SCL", "QUAD/PWM 4.1", "UART TX")},
    "/aux2/AUX2P_D": {"id": "AUX2_D", "function": "gpio", "level_v": 3.3, "name": "D", "pin": aux("QUAD/PWM 4.2", "UART RX")},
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
        "summary": {"en": "Drives one brushless motor (FOC), with its encoder on the back and CAN-FD. Up to 250 W, with no more than 28 V in, and 20 A by each phase: both, for a moment.",
                    "es": "Mueve un motor sin escobillas (FOC), con su encoder detrás y CAN-FD. Hasta 250 W, con 28 V de entrada como mucho, y 20 A por fase: las dos, solo un momento."},
        "summary_from": [{"source": "hardware", "at": "Electrical Limits, Peak Output; Power Limits"}],
        "conditions": [
            such("Turn the power off before joining or taking apart its power plug (XT30). If it sparks, it was joined in the wrong order.",
                 "Corta la corriente antes de unir o separar su enchufe de potencia (XT30). Si salta una chispa, se ha unido en mal orden.",
                 "setup", "Power, Hot plugging: «It is important to never hot plug an XT30 connector»"),
            such("If its power plug sparks, turn everything off, and do not turn it on again until you have changed the plugs and what made it spark.",
                 "Si su enchufe de potencia echa chispas, apágalo todo, y no lo enciendas hasta haber cambiado los enchufes y arreglado lo que las causó.",
                 "setup", "Power Connectorization: «the system should be powered off until the connectors can be replaced and mitigations made for what led to that event»"),
            such("The plus and the minus of its power plug are marked on it with «+» and «−». Check them with a multimeter before joining the battery: backwards, nothing protects it.",
                 "El positivo y el negativo de su enchufe de potencia van marcados en él con «+» y «−». Compruébalos con un polímetro antes de unir la batería: al revés, nada la protege.",
                 "setup", "Power: «Polarity should be triple checked before applying power, or irreversible damage may result»"),
            such("When it brakes, the motor gives current back and the voltage goes up: it can break this board and what else is on its line. "
                 "Limit how hard it brakes, and charge the battery up to 75 or 80 %, no more, so that it can take that current.",
                 "Al frenar, el motor devuelve corriente y el voltaje sube: puede romper esta placa y lo demás que haya en su línea. "
                 "Limita lo fuerte que frena, y carga la batería hasta el 75 u 80 %, no más, para que pueda tragarse esa corriente.",
                 "setup", "Regenerative braking safety: «The voltage can increase without bound»"),
            such("Never set `servo.max_voltage` over 51 V, which is what breaks the board: it comes at 54. Its maker asks for 5 V or more over your supply, and that only fits up to 46 V of supply; with more, leave it at 51.",
                 "No pongas nunca `servo.max_voltage` por encima de 51 V, que es lo que rompe la placa: viene a 54. Su fabricante pide 5 V o más por encima de tu alimentación, y eso solo cabe "
                 "hasta 46 V de alimentación; con más, déjalo en 51.",
                 "setup", "Hardware design considerations: «It is recommended to set this to no less than 5V above the maximum expected supply voltage»"),
            such("If it brakes hard and there is not always a battery joined to it that can take charge, do not go over 8 cells in series, 33.6 V.",
                 "Si frena fuerte y no hay siempre unida una batería que pueda cargarse, no pases de 8 celdas en serie, 33,6 V.",
                 "setup", "Hardware design considerations: «it is recommended not to exceed 8S (33.6V peak)»"),
            such("With more than three in a row, share the power out in branches and do not take it from one to the next, and twist the CAN wires.",
                 "Con más de tres seguidas, reparte la potencia en ramales en vez de pasarla de una a otra, y trenza los hilos del CAN.",
                 "setup", "Long daisy chains: «It is recommended to use T-spliced power instead of using the daisy chained power connectors»"),
            such("Over 28 V it gives less, down to 150 W from 41 V, with its PWM at 30 kHz.", "Por encima de 28 V da menos, hasta 150 W desde 41 V, con su PWM a 30 kHz.", "hardware", "Power Limits")],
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
        "pins": {"J1.1": {**SUPPLY, "max_a": 15, "peak_a": 30, "figures_from": {
                     "max_a": of("xt30", "p. 1, rated current (RC)", condition=(
                         "Of its plug. The board may ask for more: 250 W at 10 V are 25 A. A later sheet, 2025V0, gives 20 A with 16 AWG wire, and the plug 85 degrees over the air.",
                         "De su enchufe. La placa puede pedir más: 250 W a 10 V son 25 A. Una hoja posterior, la 2025V0, da 20 A con hilo del 16, con el enchufe 85 grados por encima del aire.")),
                     "peak_a": of("xt30", "p. 1, momentary current (MC)", condition=("It does not say for how long.", "No dice cuánto rato."))}},
                 "J1.2": {**SUPPLY, "max_v": None}, "SWD1.6": {"type": "passive", "max_a": None},
                 "U4.SDO": {"type": "open_drain"}, "U4.PAD": {"function": "ground"}, "U4.DVDD": {"type": "power_out"}, "U4.VCP": {"type": "power_out"},
                 "U1.VCC": {"type": "power_out"}},
        "names": {"U5.STB": "S", "U4.VDS_SCLK": "SCLK", "U4.GAIN_SCS_N": "nSCS", "U4.MODE_SDO": "SDO", "U4.IDRIVE_SDI": "SDI", "U4.FAULT_N": "nFAULT"},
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
            "supply_min_v": said(10, "hardware", "Electrical Limits, Min Voltage"),
            "supply_max_v": said(50.4, "hardware", TWELVE, CELLS),
            "supply_abs_max_v": said(51, "hardware", "Electrical Limits, Abs Max Voltage",
                                     "Its firmware, as it comes, only stops at 54 V, which is over it (`fw/bldc_servo_structs.h`, lines 518 to 526): lower `servo.max_voltage`"),
            "typical_a": no_figure("The input current is not published"),
            "max_a": no_figure("The input current is not published: 250 W up to 28 V, 150 W from 41 V. `servo.max_power_W` lowers it"),
            "can_termination": "none", "can_termination_from": of("termination", "CAN Termination"), "i2c": None},
        "sources": [
            file("pcb", "moteus-c1 r1.2, KiCad board and schematic", f"{MOTEUS}/hw/c1/r1.2/moteus_c1.kicad_pcb", "commit 5d9c669"),
            file("firmware", "moteus firmware, pins of each board", f"{MOTEUS}/fw/moteus_hw.cc", "commit 5d9c669"),
            file("hardware", "moteus, Hardware Specifications", f"{MOTEUS}/docs/reference/hardware.md", "commit 5d9c669"),
            {**file("readme", "moteus, README: Specifications", f"{MOTEUS}/README.md", "commit 5d9c669"), "read": "2027-01-01"},
            file("encoders", "moteus, I/O pin capabilities and auxiliary supplies", f"{MOTEUS}/docs/reference/encoders.md", "commit 5d9c669"),
            file("termination", "moteus, Pinouts: CAN termination", f"{MOTEUS}/docs/reference/pinouts.md", "commit 5d9c669"),
            file("setup", "moteus, Electrical Setup", f"{MOTEUS}/docs/guides/electrical-setup.md", "commit 5d9c669"),
            file("xt30", "Amass, XT30PW-M, copy in a shop", XT30PW, "V1.2"),
            *MCU,
            file("licence", "Apache License 2.0 of mjbots/moteus", f"{MOTEUS}/LICENSE", "commit 5d9c669")]},

    "mjcanfd-usb-1x": {
        "name": "mjcanfd-usb-1x r4.2", "maker": "mjbots", "kind": "can_transceiver", "colour": "#17181b",
        "summary": {"en": "USB to CAN-FD. Its 120 ohm termination is put on and off by software, and comes on.",
                    "es": "De USB a CAN-FD. Su terminación de 120 ohmios se pone y se quita por software, y viene puesta."},
        "summary_from": [{"source": "termination", "at": "CAN Termination"}, {"source": "readme", "at": "Configurable Values"}],
        "conditions": [such("Its termination is a resistor of 110 ohm (R2) and a relay (U3), which adds from 7 to 12: from 117 to 122 ohm between the two.",
                            "Su terminación es una resistencia de 110 ohmios (R2) y un relé (U3), que añade de 7 a 12: entre los dos, de 117 a 122.",
                            "relay", "p. 3, ON-state resistance, typical and maximum")],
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
            "/CAN/CAN_STB": {"id": "CAN_SILENT", "function": "control", "level_v": 3.3, **OUT},
            "/CAN/CAN_P": {"id": "CAN_H", "function": "can", "name": "CAN_H", "role": "canh", "pin": {"type": "bidir"}},
            "/CAN/CAN_N": {"id": "CAN_L", "function": "can", "name": "CAN_L", "role": "canl", "pin": {"type": "bidir"}},
            "/CAN/CAN_TERM": {"function": "control", "level_v": 3.3, **OUT},
            "/stm32g4/SWDIO": {"id": "SWDIO", "function": "control", "level_v": 3.3, "name": "SWDIO", "pin": {"type": "bidir"}},
            "/stm32g4/SWCLK": {"id": "SWCLK", "function": "control", "level_v": 3.3, "name": "SWCLK", **IN, "pin": {"type": "in"}},
            "/stm32g4/NRST": {"id": "NRST", "function": "control", "level_v": 3.3, "name": "NRST", **IN, "pin": {"type": "in"}}},
        "pins": {"J2.4": SUPPLY, "U5.OUT": {"type": "power_out"}},
        "names": {"U2.STB": "S"},
        "devices": {"U1": ("STM32G474CEU6", "mcu"), "U2": (_CAN_TRANSCEIVER, "can_transceiver"), "U5": ("TLV70233DSER", "regulator")},
        "firmware": {},
        "banks": [bank("USB", "USB", ways("J2", 1, 2, 3, 4)), bank("CAN-FD", "CAN-FD", ways("J1", 1, 2, 3)),
                  bank("Debug", "Depuración", ways("SWD1", 1, 2, 3), ways("SWD1", 4, 5, 6))],
        "electrical": {
            "supply_min_v": no_figure("It is fed from USB"), "supply_max_v": no_figure("It is fed from USB"),
            "supply_abs_max_v": no_figure("It is fed from USB"), "typical_a": no_figure("Not published"), "max_a": no_figure("Not published"),
            "can_termination": "selectable", "can_termination_from": of("termination", "CAN Termination"), "i2c": None},
        "sources": [
            file("pcb", "mjcanfd-usb-1x r4.2, KiCad board and schematic", f"{FDCANUSB}/hw/fdcanusb.kicad_pcb", "commit eb2c369"),
            file("readme", "mjcanfd-usb-1x / fdcanusb, README", f"{FDCANUSB}/README.md", "commit eb2c369"),
            file("termination", "moteus, Pinouts: CAN termination", f"{MOTEUS}/docs/reference/pinouts.md", "commit 5d9c669"),
            file("relay", "Toshiba, TLP3317, copy in mjbots/fdcanusb", f"{FDCANUSB}/hw/ref/TLP3317.pdf", "Rev. 3.0, 2018-09-21"),
            *MCU,
            file("licence", "Apache License 2.0 of mjbots/fdcanusb", f"{FDCANUSB}/LICENSE", "commit eb2c369")]},

    "mjpower-ss": {
        "name": "mjpower-ss r2", "maker": "mjbots", "kind": "distribution", "colour": "#17181b",
        "summary": {"en": "Shares the battery out to six XT30, charges the drivers slowly when it is switched on, and an emergency stop on its switch input cuts all six, "
                          "but only while the small switch of the board itself is off.",
                    "es": "Reparte la batería a seis XT30, carga despacio los drivers al encender, y una seta de emergencia en su entrada de interruptor corta los seis, "
                          "pero solo si el interruptor pequeño de la propia placa está apagado."},
        "summary_from": [{"source": "readme", "at": "introduction; Specifications"}, {"source": "reference", "at": "C, Onboard Switch"}],
        "conditions": [
            such("Turn it off before joining or taking apart what goes on its six outputs (XT30).", "Apágala antes de unir o separar lo que va en sus seis salidas (XT30).", "xt30", f"p. 3, Precautions: {WIRED}"),
            such("The two wires of its external switch, and those of an emergency stop on them, are at the voltage of the battery, through 3.3 kΩ, though little current goes by them with the switch closed: under 0.1 mA. "
                 "If the one of J2.4 touches the minus, 7.6 mA go by with a battery at 25.2 V. Do not join them to a pin of a computer.",
                 "Los dos hilos de su interruptor de fuera, y los de una seta de emergencia puesta en ellos, están al voltaje de la batería, a través de 3,3 kΩ, aunque con el interruptor cerrado pasa poca corriente: menos de 0,1 mA. "
                 "Si el de J2.4 toca el negativo, pasan 7,6 mA con una batería a 25,2 V. No los unas a una patilla de un ordenador.", "pcb", "J2, pads 3 and 4; R8, R6 and R7"),
            such("The capacitors of what is joined to its six outputs may add up to 4000 µF, and no more.",
                 "Los condensadores de lo que se une a sus seis salidas pueden sumar 4000 µF, y no más.",
                 "readme", "Specifications, Max load capacitance")],
        "drawn": {"by": "TALOS", "from": f"{POWER_DIST}/hw/mjpower-ss/r2/mjpower_ss.kicad_pcb", "licence": "Apache-2.0", "note": HEIGHTS},
        "connectors": {"P7": ["P", "N"], **{f"P{i}": ["2", "1"] for i in range(1, 7)}, "J2": ["1", "2", "3", "4"]},
        "merged": {"/VSWITCHED": "/VIN", "/VCC": "/VIN", "/SENSE": "/VIN"},
        "also": {},
        "lines": {
            "/VIN": {"id": "VBAT", "function": "power", "name": "V+", "pin": {"type": "power_out", "max_v": 54, "max_a": 15, "peak_a": 30, "figures_from": {
                "max_v": of("readme", "Specifications, Voltage Input"),
                "max_a": of("xt30", "p. 2, tables 5 and 6", condition=(
                    "Of its plug, with 18 AWG wire and the plug 60 degrees over the air; with 20 AWG, 10 A. How much each output of the board gives is not published.",
                    "De su enchufe, con hilo del 18 y el enchufe 60 grados por encima del aire; con hilo del 20, 10 A. Cuánto da cada salida de la placa no está publicado.")),
                "peak_a": of("xt30", "p. 2, table 5", condition=("One minute.", "Un minuto."))}}},
            "GND": {"id": "GND", **GROUND},
            "/GATE_DRIVE": {"function": "control"},
            "/SWITCH_LOW": {"id": "SWITCH_G", "function": "control", "name": "SWG", "pin": {"type": "in"}},
            "/SWITCH_HIGH": {"id": "SWITCH_P", "function": "control", "name": "SWP", "pin": {"type": "out"}},
            "Net-(J2-Pin_1)": {"function": "control", "name": "LED+", "pin": {"type": "out"}}},
        "pins": {"P7.1": {**SUPPLY, "max_a": 45, "peak_a": 90, "figures_from": {
                     "max_a": of("readme", "Specifications, Current"), "peak_a": of("readme", "Specifications, Current", condition=(
                         "For a moment: its maker does not say how long.", "Un momento: su fabricante no dice cuánto."))}},
                 "P7.2": SUPPLY, "J2.2": {"name": "LED-"},
                 "J2.4": {"at": "J2, pad 4; R8, 3.3 kΩ", "condition": {"en": "It is at the voltage of the battery, through 3.3 kΩ: there is no one figure.",
                                                                       "es": "Está al voltaje de la batería, a través de 3,3 kΩ: no hay una sola cifra."}}},
        "names": {},
        "devices": {"U1": ("TPS2490DGSR", "hot_swap")},
        "own_switches": [{"id": "SW1", "pins": ["J2.3", "J2.4"]}],  # in parallel with what is joined to them (`reference`, «Onboard Switch»)
        "firmware": {},
        "banks": [bank("Battery · XT90", "Batería · XT90", ways("P7", 1, 2)),
                  bank("Outputs · XT30", "Salidas · XT30", [f"P{i}.{w}" for i in (1, 3, 5) for w in (1, 2)], [f"P{i}.{w}" for i in (2, 4, 6) for w in (1, 2)]),
                  bank("External switch", "Interruptor de fuera", ways("J2", 1, 2), ways("J2", 3, 4))],
        "electrical": {
            "supply_min_v": said(10, "readme", "Specifications, Voltage Input"), "supply_max_v": said(54, "readme", "Specifications, Voltage Input"),
            "supply_abs_max_v": no_figure("Only the range is published"),
            "typical_a": said(0.0002, "readme", "Specifications, Quiescent current", "What it takes for itself"), 
            "max_a": said(45, "readme", "Specifications, Current", "What goes through it without stopping; 90 A for a moment"),
            "can_termination": None, "i2c": None},
        "sources": [
            file("pcb", "mjpower-ss r2, KiCad board and schematic", f"{POWER_DIST}/hw/mjpower-ss/r2/mjpower_ss.kicad_pcb", "commit 5936cba"),
            file("readme", "power_dist and mjpower-ss, Specifications", f"{POWER_DIST}/README.md", "commit 5936cba"),
            file("reference", "power_dist and mjpower-ss, pinout and external switch", f"{POWER_DIST}/docs/reference.md", "commit 5936cba"),
            file("xt30", "Amass, XT30UPB30-F", XT30UPB, "No revision number"),
            file("licence", "Apache License 2.0 of mjbots/power_dist", f"{POWER_DIST}/LICENSE", "commit 5936cba")]},
}
