# Components: pins, limits, heat, and five wiring sentences

Read on 25 December 2026, and what is in the parts of the library, checked again against the sheets on the 26th. Marks: **[run]** computed or checked here · **[src]** read in the source files of the project (schematic, board, firmware) · **[doc]** read in the maker's document or official page · **unverified**.

30 records, one for each component, which are not in the repository: the parts of the library (`workers/talos_trabajadores/electronics/library`) are made from them and carry their sources. In a record every datum has its own mark: `source` (link + page or table), `assumed`, `not_published` (looked for, the maker does not give it), `not_read` (not opened: never filled in), `not_applicable`. Totals [run]: 2265 `source`, 573 `not_published`, 342 `not_applicable`, 160 `not_read`, 52 `assumed`. No record has been checked on a real board: nothing here was measured.

## 1. Eight things that can burn a board

1. **A battery of two lithium cells straight into OpenRB-150 burns XL330 servos.** The DYNAMIXEL port of the OpenRB-150 gives the voltage of its input terminal, unregulated; two cells reach 8.4 V and the XL330 accepts 3.7 to 6.0 V (5.0 recommended). It needs a 5 V converter in between. [doc] [OpenRB-150](https://docs.robotis.com/docs/parts/controller/openrb-150), [XL330](https://docs.robotis.com/docs/dxl/model_reference/x_series/xl_series/xl330-m288)
2. **Raspberry Pi GPIOs do not take 5 V** (sentence e). A BNO085 board (Adafruit 4754) fed at 5 V holds SDA and SCL at 5 V through its own 10 k resistors: feed it at 3.3 V when it goes to a Pi. [doc] [src] [Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html), [board file](https://github.com/adafruit/Adafruit-BNO085-PCB/blob/master/Adafruit_BNO08x.brd)
3. **Not every pin of the STM32G474 takes 5 V**, and none does with the chip off (sentence d).
4. **moteus-c1: 51 V is the absolute maximum, its maker asks for no more than 12 cells (50.4 V), and its firmware trips later, at 54 V by default** (n1: 54 V and 56 V). Braking a motor sends energy back and raises this voltage. The board has two helps, flux braking in the firmware (by default it starts 3 V below the trip: at 51 V on the c1, that is, only when the limit has been reached; it can be set lower) and a 48 V surge suppressor at the input (SMBJ48D, in the schematic); whether they are enough depends on the battery and the motor: **unverified**. It has no reverse-polarity protection. [src] [doc] [firmware](https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307/fw/bldc_servo_structs.h#L518-L526), [hardware](https://mjbots.github.io/moteus/reference/hardware/)
5. **ATO/ATC and MINI blade fuses are 32 V parts.** Good for 6S (25.2 V full); not for 8S (33.6 V) or for the 44–51 V range of these FOC drivers. [doc] [ATC](https://assets.rs-online.com/v1698853776/Datasheets/43b945512fbe04bbdc1d7bb6cc2122ef.pdf)
6. **An emergency-stop mushroom does not cut motor current.** The Schneider XB4BS8442 is rated 0.55 A at 125 V DC with an inductive load (DC-13). It has to open the coil of a contactor or a safety input. Its "10 A" is what it carries closed, not what it can break. [doc] [data sheet, p. 2](https://assets.cef.co.uk/downloads/pdg/schneider_xb4bs8442_datasheet/schneider_xb4bs8442_datasheet.pdf)
7. **DRV8353RS is not a drop-in for DRV8323RS**: different pin order, and its DVDD is 5 V instead of 3.3 V. [doc] [DRV8323](https://www.ti.com/lit/ds/symlink/drv8323.pdf), [DRV8353](https://www.ti.com/lit/ds/symlink/drv8353.pdf)
8. **Plugs joined with the power on.** mjbots: "never hot plug an XT30 connector"; Amass, on the sheet of its own: "Do not connect or disconnect while the connector and wiring are energized"; ROBOTIS: "Do not connect or disconnect DYNAMIXEL cables while power is being supplied". And the polarity, looked at first: the XT30 has its "+" and its "−" marked on it. [doc] [Electrical Setup of moteus](https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307/docs/guides/electrical-setup.md), [XT30UPB30-F, p. 3](https://datasheet.lcsc.com/datasheet/pdf/1062cb8d320432b7b9c1544228df14c9.pdf), [XL330](https://docs.robotis.com/docs/dxl/model_reference/x_series/xl_series/xl330-m288)

## 2. Components

"Complete" = supply, limits, connectors, every pin and (where it exists) heat were read. Mass, price or package drawings may still be missing; see the last column.

### FOC drivers, their chips, a sensor and a computer

| Record | Key figures | State and gaps |
|---|---|---|
| `moteus-c1` (r1.2, main driver) | 10–51 V; 20 A peak, 5 A bare, 14 A cooled; 38 × 38 mm; 8.9 g; 34 MCU pins crossed with the firmware, 0 mismatches [run] | Complete. Price not read (shop 403/429) |
| `moteus-n1` | 10–54 V; 100 A peak, 9 A bare, 26 A cooled; 46 × 46 mm; 14.6 g | Complete. Price not read |
| `mjbots-pi3hat` | 5 CAN-FD ports, fixed 120 Ω on each | Complete. **Not compatible with Raspberry Pi 5** |
| `mjbots-fdcanusb` | USB to CAN-FD, the route for a Pi 5; termination by software | Limits and mass not published |
| `odrive-s1` | 12–50.5 V; 20 A free air, 40 A with spreader, 80 A peak; 66 × 50 mm; 35 g | Complete. Licence of the 3D model not stated |
| `stm32g474ret6` | 64 pins with their alternate functions; 1.71–3.6 V; RθJA 47.9, RθJC 8.0 °C/W | Complete |
| `drv8323rs` | 6–60 V (65 absolute); buck 600 mA; RθJA 26.6 °C/W | Complete |
| `drv8353rs` | Bridge 9–75 V (80 absolute), high side to 100 V; buck 350 mA; RθJA 24.7 °C/W | Complete, as a comparison |
| `tcan334g` | One 3.0–3.6 V supply; 5 Mbps; logic inputs 5 V absolute maximum | Complete |
| `as5047p` | 3.0–3.6 V or 4.5–5.5 V; SPI, ABI, UVW, PWM | Complete. Thermal resistance not published |
| `adafruit-4754-bno085` | 3–5 V board; I2C, UART, SPI; 10 k pull-ups | Complete |
| `icm-42688-p` | 1.71–3.6 V (4 V absolute): no 5 V anywhere | Complete |
| `raspberry-pi-5` | 40-pin header with all alternates; no CAN | Mass, maximum input voltage and Tj not published |

**The chips above are not exactly the ones inside moteus-c1 r1.2** [src]. Its board carries the STM32G474**CEU6** (48 pins, other numbers), the DRV8323**S** (40 pins, no buck), a TCAN1057A transceiver, and the AS5047P. `stm32g474ret6`, `drv8323rs` and `tcan334g` are for a board of one's own: do not use their pin numbers on a moteus. The moteus-c1 record has its own internal pin map.

**Transceiver:** TCAN334G rather than MCP2562FD. The Microchip part is often listed as "3.3 V", but only its logic pin is: its supply needs 4.5–5.5 V. [doc] [TCAN334G](https://www.ti.com/lit/ds/symlink/tcan334g.pdf), [MCP2562FD](https://ww1.microchip.com/downloads/en/DeviceDoc/20005284A.pdf)

**Pi 5 to CAN:** pi3hat is out; use an mjbots USB adapter, or a SocketCAN one set to 1 Mbps / 5 Mbps with sample point 0.666. `slcan`-type adapters do not work with moteus. [doc] [SocketCAN](https://mjbots.github.io/moteus/platforms/socketcan/). No page was found that says it was tried on a Pi 5.

### Boards and servos on a bus

| Record | Key figures | State and gaps |
|---|---|---|
| `raspberry-pi-zero-2-w` | 65 × 30 mm | Maker gives no mass, no hole diameter, no voltage limits |
| `robotis-openrb-150` | 3.7–12.6 V; I/O 3.3 V maximum; 13 g | Complete. **No I2C pull-ups fitted** (R17, R18 empty) |
| `robotis-xl330-m288-t` | 3.7–6.0 V; stall 1.47 A at 5 V; 20 × 34 × 26 mm; 18 g | Complete. No thermal resistance |
| `pololu-d24v50f5` | 6–38 V to 5 V, 5 A; 3 g | Complete |
| `pololu-d36v50f5` (also the 6S → 5 V buck) | 5.5–50 V to 5 V, about 7.3 A at 24 V in; 7 g | Complete |

D24V50F5 with a battery of two lithium cells: it may need up to 6.5 V at its input, so it loses the 5 V before the pack is empty. [doc] [Pololu](https://www.pololu.com/product/2851)

### Power

| Record | Current the maker gives | Wire | Voltage |
|---|---|---|---|
| `amass-xt30` | 15 A (V1.2 sheet, board version) or 20 A (web, rise up to 85 K). The upright one of the board (XT30UPB30-F), with a rise of 60 °C: 20 A, 15 A and 10 A | AWG 16, 18 and 20 | 80 V (older sheet: 500 V) |
| `amass-xt60` | 30 A (V1.2) or 35 A (2025, rise up to 85 K) | AWG 12 | 80 V (older sheet: 500 V) |
| `amass-xt90s` | 30 A rated; wiring table up to 45 / 50 / 55 A | AWG 12 / 10 / 8 | 500 V; 5.6 Ω anti-spark |
| `jst-gh` 1.25 mm | 1.0 A per contact | AWG 30–26 | 50 V |
| `jst-ph` 2.0 mm | 2 A per contact | AWG 32–24 | 100 V |
| `jst-eh` 2.5 mm (DYNAMIXEL) | 3 A per contact | AWG 32–22 | 250 V |

**In the XT family the number is not the amperes.** The current with the 85 K rise puts the connector near 110 °C in a 25 °C room [run]; use the older, lower figure for normal running. Links are in each record.

- **`bussmann-atc`** (ATO size), 1–40 A, breaks 1000 A at 32 V DC. Average melting curve digitised from the vector lines of the PDF [run]. Current that melts it in:

| Rating | 0.1 s | 1 s | 100 s |
|---|---|---|---|
| 5 A | 15.3 A | 6.8 A | 6.5 A |
| 10 A | 45.0 A | 17.0 A | 13.2 A |
| 20 A | 107.5 A | 40.1 A | 26.2 A |
| 30 A | 228.4 A | 82.1 A | 44.2 A |

  A 20 A fuse lets 26 A through for 100 s: it protects the wire, not the electronics. It is an average curve, not a guaranteed limit.
- **MOSFETs for the thermal view** (typical / maximum at 25 °C, 10 V gate):

| Record | Used in | RDS(on) mΩ | Hot, typical (100 / 175 °C) | Qg | RθJC | RθJA good / poor board |
|---|---|---|---|---|---|---|
| `toshiba-tpn19008qm` 80 V | moteus-c1 | 14.7 / 19 | 20.5 / 28 | 16 nC | 2.6 | 56 / 235 °C/W |
| `toshiba-tph2r408qm` 80 V | moteus-n1 | 1.9 / 2.43 | 2.8 / 4.15 | 87 nC | 0.71 | 50 / 156 °C/W |

  The "hot" figures were read by eye on Fig. 8.9 (about ±5 %). The same chip goes from 56 to 235 °C/W depending on the copper under it: the thermal view must not take RθJA as a property of the part. moteus ships a fitted thermal model of each board in its firmware, Apache-2.0 ([`fet_thermal_model.h`](https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307/fw/fet_thermal_model.h)); it is a better start than the data sheet. [src]
- **`schneider-xb4bs8442`**: 22.5 mm hole, 40 mm head, 82 mm deep in total, 118 g, 1 NC with positive opening, ISO 13850.

## 3. Wire (`wire-silicone-awg`)

| AWG | mm² | mΩ/m at 20 °C | Silicone Ø mm | A, single wire | A, in a bundle |
|---|---|---|---|---|---|
| 8 | 8.367 | 2.061 | 6.8 | 44 | 23 |
| 10 | 5.261 | 3.277 | 5.2 | 33 | 16.5 |
| 12 | 3.31 | 5.21 | 4.4 | 25 | 11.5 |
| 14 | 2.08 | 8.28 | 3.5 | 19 | 8.5 |
| 16 | 1.31 | 13.2 | 2.9 | 13 | 6.5 |
| 18 | 0.823 | 21.0 | 2.6 | 9.2 | 5.0 |
| 20 | 0.519 | 33.2 | 2.2 | 6.5 | 3.7 |
| 22 | 0.324 | 53.2 | not in the sheet | 4.5 | 2.5 |
| 24 | 0.205 | 84.2 | 1.8 | 3.3 | 2.0 |
| 26 | 0.128 | 135 | not in the sheet | 2.5 | 1.4 |
| 28 | 0.0804 | 214 | not in the sheet | 1.8 | 1.0 |
| 30 | 0.0507 | 340 | not in the sheet | 1.3 | 0.7 |

- **Section and resistance:** [NBS Handbook 100](https://nvlpubs.nist.gov/nistpubs/Legacy/hb/nbshandbook100.pdf), Table 10. Solid annealed copper; stranded wire has 2 % more, in every gauge used here (Table 17, p. 13; 3 to 5 % only over 2,000,000 circular mils). Checked: section × resistance gives the resistivity of copper within 1.2 % in every row [run]. Resistance rises 0.393 % per °C (p. 3).
- **Diameter and bend radius:** [HELUKABEL SiFF](https://docs.rs-online.com/2dd7/A700000013423595.pdf). Minimum radius **12.5 × Ø when it moves, 5 × Ø when fixed**. It is a metric wire: the AWG is the maker's "approx.", and its "AWG 12" is 4 mm², not 3.31. Hobby silicone wire has other diameters.
- **Thin wires for small connectors:** silicone of 24 AWG (Ø 1.8) does not go into a JST PH contact (Ø 0.5 to 1.5, AWG 32–24), nor one of Ø 1.0 into a JST SH (Ø 0.4 to 0.8, AWG 32–28). These do, by their sheets, read on 25 December 2026; the example uses them. Nothing was crimped here: **unverified** on a real contact.

| AWG | Alpha Wire | Strands and section, mm² | Ø, mm | Radius of the bend |
|---|---|---|---|---|
| 24 | [6712](https://www.alphawire.com/disteAPI/SpecPDF/DownloadProductSpecPdf?productPartNumber=6712) | 7/32, 0.224 | 1.09 ± 0.05 | 5 × Ø |
| 26 | [6711](https://www.alphawire.com/disteAPI/SpecPDF/DownloadProductSpecPdf?productPartNumber=6711) | 7/34, 0.141 | 0.97 ± 0.05 | 5 × Ø |
| 28 | [2842/7](https://www.alphawire.com/disteAPI/SpecPDF/DownloadProductSpecPdf?productPartNumber=2842%2F7) | 7/36, 0.089 | 0.69 ± 0.05 | 10 × Ø |

  The section is computed [run]: seven strands of that gauge. The terminals of the Schneider mushroom ask for 0.22 mm² or more without an end sleeve: solid 24 AWG (0.205) does not reach it, and that of 7/32 does.
- **Current:** [NASA EEE-INST-002](https://nepp.nasa.gov/docuploads/FFB52B88-36AE-4378-A05B2C084B5EE2CC/EEE-INST-002_add1.pdf), Table 4A. 200 °C wire in vacuum, up to 70 °C around it; for 150 °C wire, 80 % of it. It is a cautious figure for air, not the limit of the wire. The connector is often the real limit.

## 4. The five sentences

**(a) "CAN: two 120 Ω terminations, only at the ends." TRUE.** [doc]
- TI, [TCAN334G](https://www.ti.com/lit/ds/symlink/tcan334g.pdf) §7.2.1.1–7.2.2, p. 27: resistors equal to the 120 Ω of the cable at both ends, short stubs.
- [moteus](https://mjbots.github.io/moteus/reference/pinouts/): 120 Ω at both ends; **moteus boards have none** (on the c1 the resistor is in the schematic, not fitted [src]). With less than 0.5 m it works with one end only.
- [ODrive](https://docs.odriverobotics.com/v/latest/guides/can-guide.html): 120 Ω at each end; the S1 has one, set by a DIP switch, only for the last board.
- pi3hat has it fixed on every port: it must be at an end of the bus.
- Check with everything off: 60 Ω between CANH and CANL. 120 Ω means one is missing; 40 Ω, one too many [run].

**(b) "I2C: pull-ups are mandatory." TRUE**, with one shade: the standard accepts a resistor or a current source. [doc] NXP UM10204 Rev. 7.0 §3.1.1 (p. 8), Tables 10–11 (p. 43–44), §7.1 (p. 50): NXP's link to it no longer opens (404 on 25 December 2026).
- Minimum = (VDD − 0.4 V) / 3 mA: **967 Ω at 3.3 V**, 1.53 kΩ at 5 V [run].
- Maximum = rise time / (0.8473 × bus capacitance) [run]:

| Bus | 50 pF | 100 pF | 200 pF | 400 pF |
|---|---|---|---|---|
| 100 kHz (1000 ns) | 23.6 kΩ | 11.8 kΩ | 5.9 kΩ | 2.95 kΩ |
| 400 kHz (300 ns) | 7.1 kΩ | 3.5 kΩ | 1.8 kΩ | 885 Ω |

- At 400 kHz and 400 pF at 3.3 V the maximum falls below the minimum: a plain resistor sized for 3 mA is not enough.
- **Resistors already on the boards add up in parallel.** Raspberry Pi has 1.8 kΩ on GPIO2/3; Adafruit 4754, 10 kΩ; moteus AUX, 2 kΩ when switched on; OpenRB-150, none. Pi + Adafruit = 1.53 kΩ, fine. Pi + moteus AUX = 0.95 kΩ, just under the minimum [run].

**(c) "UART goes crossed." TRUE for UART; FALSE for the DYNAMIXEL bus and for CAN.** [doc]
- Pi: GPIO14 is TX and GPIO15 is RX; each goes to the opposite pin of the other device. On the BNO085 board in UART mode, the pin marked SCL is the sensor's RX and SDA its TX ([Adafruit](https://learn.adafruit.com/adafruit-9-dof-orientation-imu-fusion-breakout-bno085/pinouts)).
- **DYNAMIXEL TTL is one data wire, half duplex**: DATA to DATA on every servo, nothing crossed. A normal UART cannot be joined directly: "the main controller needs to convert its UART signals to the half duplex type" ([ROBOTIS](https://docs.robotis.com/docs/dxl/model_reference/x_series/xl_series/xl330-m288)). The OpenRB-150 already has that circuit [src]. The XL330 bus is 3.3 V and accepts 5 V.
- Between a microcontroller and a CAN transceiver, TXD goes to TXD and RXD to RXD.

**(d) "The STM32G474 tolerates 5 V." ONLY SOME PINS, ONLY POWERED.** [doc] [DS12288 Rev 6](https://www.st.com/resource/en/datasheet/stm32g474re.pdf)
- Pins marked FT take up to the lower of supply + 3.6 V and 5.5 V, **with the chip powered and the internal pull-ups and pull-downs off**. PB4 and PB6: 5.0 V maximum.
- **Never 5 V on:** PA0, PA1, PA3–PA7, PB0–PB2, PB10–PB15, PC1, PC3, PC5, nor on reset (NRST). They stop at supply + 0.3 V.
- **PA13, PA14 and PA15 start with a resistor inside the chip on** (table 12, note 5): until the program takes it off, 3.6 V, and 4 V breaks them (table 17, note 3; table 14, note 4). PA15 comes out at AUX1 D of the moteus-c1.
- With the chip off, the limit of those of 5 V is 3.6 V (4 V breaks them), and that of the others, 0.3 V. With it on, 4 V breaks the others (tables 14 and 17, p. 82 and 84).

**(e) "Raspberry Pi 5 and Zero 2 W GPIOs do not tolerate 5 V." TRUE.** [doc] "Raspberry Pi GPIO pins operate at 3.3 V and aren't 5 V tolerant … this can cause permanent damage" ([Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)). On the Pi 5, the [RP1](https://datasheets.raspberrypi.com/rp1/rp1-peripherals.pdf) (§3.1.3) admits faults only below 3.63 V.

## 5. Contradictions between sources

| Subject | One says | The other says | What the record uses |
|---|---|---|---|
| moteus n1 transistor | firmware: TPH2R408QM | r1.3 schematic: TPH1R204PL | both, noted |
| moteus n1 continuous current | page: 9 / 26 A | 2023 log: 10 / 20 A | the page |
| moteus c1 height | drawing: 8.85 mm | table: 9 mm | the drawing |
| moteus c1 AUX pull-ups | schematic: 2.0 kΩ | docs: 2.2 kΩ | the schematic |
| Pi 5 current per GPIO | general page: 16 mA per pin, 50 mA total | RP1: 4 mA as it starts, 12 mA at most | both; design for the lower |
| moteus c1, AUX1 D | mjbots: it takes 5 V | STM32G474: not until its program has started | 5 V, what the maker of the board says of its contact; its condition says the rest |
| Pi Zero 2 W supply | brief: 2.5 A | docs: 2 A | the brief |
| OpenRB-150 mounting holes | drawing: 2.5 mm | schematic: 2.25 mm | the drawing: measure |
| OpenRB-150 pin A1 | schematic label: PB03 | core variant: PB02 | the variant (it is what runs) |
| OpenRB-150 bus speed | 1 Mbps maximum | XL330: 4 Mbps | 1 Mbps for the pair |
| DYNAMIXEL cable | ROBOTIS: AWG 21 | JST EH takes AWG 32–22 | both. Two stalled XL330 on one contact: 2.94 A of its 3 A |
| BNO085 lowest I/O voltage | 1.65 V (p. 10) | 1.7 V (p. 45) | 1.7 V |
| BNO085 board size | shop: 25.6 × 22.7 mm | board file: 25.4 × 22.86 mm | the board file |
| Pololu D36V50F5 minimum input | page text (family): 4.5 V | this model: 5.5 V | 5.5 V |
| AMASS connectors | old sheets: 15 / 30 A, 500 V, 1000 cycles | new: 20 / 35 A, 80 V, 100 cycles | both; the lower of each |

The ams page of the AS5047P now leads to a press release: the part has belonged to Infineon since 1 July 2026, and the data sheet used is Infineon's.

## 6. Rights on the 3D models

- **Can be redistributed with attribution:** moteus c1 and n1 (STEP, Apache-2.0), fdcanusb (board files, Apache-2.0), Adafruit 4754 (STEP, MIT, folder `4754 BNO085 STEMMA QT`).
- **Published, but licence not found or not read → treat as NO:** Raspberry Pi 5, OpenRB-150, XL330, both Pololu, ODrive S1.
- [Adafruit_CAD_Parts](https://github.com/adafruit/Adafruit_CAD_Parts) (MIT), commit `0be074c`: its 483 folders were listed [run]. None is named after XT, JST, fuse, emergency stop, AS5047P, ICM-42688-P, DYNAMIXEL or any Raspberry Pi. File names inside the folders were not searched.

## What we did not check

- **Nothing was measured or powered.** No board, connector, fuse or wire was in hand.
- **Prices:** left out. None was found for moteus, ODrive, chips, connectors, fuse, e-stop or wire. Stores of mjbots and ODrive answered 403/429.
- **Sites that refused us:** Littelfuse, Eaton, Toshiba, Sony. For fuse and MOSFETs we read copies of the maker's sheet at distributors; the fuse sheets are from the Cooper period (2008 or so) and may have a newer revision. The XT90-S sheet is a scan, read as an image.
- **ATC tolerance:** only the average curve. The minimum and maximum table found belongs to another series (ATM-LP, low-profile MINI). A fuse above 32 V for the FOC drivers was not looked for.
- **XT30 and XT60 outlines, MOSFET packages and JST widths:** they are in drawings not transcribed (`not_read`). XT90-S "60 / 85 °C" columns are taken as temperature rise; the sheet does not say it.
- **Contactor** for the emergency stop: not chosen. How much of the mushroom stays behind the panel: not read.
- **Current of silicone wire in air:** no maker's table found; the NASA figures are for vacuum. Diameter for AWG 22, 26, 28 and 30: not found.
- **Moteus or an mjbots USB adapter on a Raspberry Pi 5:** nobody was found saying it was tried.
- **moteus r4.11:** no record of its own. The `fw/emulator` folder of moteus exists and was not opened.
- **RθJA of complete boards:** no maker publishes it. Any temperature drawn from these records is an estimate.
