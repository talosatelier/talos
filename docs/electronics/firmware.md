# Firmware on an emulated chip: what each emulator really covers

Research of 2026-12-25, for a board with an STM32G474RET6. The links cited as sources were opened that day; the two that did not
answer are listed at the end.

Marks: **[run]** executed here on Ubuntu 22.04 x86_64, without root · **[src]** read in the project's source code ·
**[doc]** read in its official documentation or release page · **unverified** not confirmed.

Versions: [Renode 1.17.1](https://github.com/renode/renode/releases/tag/v1.17.1) (2026-11-23) and its source package; Arm GCC 15.2.1 from
[xPack](https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/tag/v15.2.1-1.1); ST header
[cmsis-device-g4](https://github.com/STMicroelectronics/cmsis-device-g4) 1.2.6. Checksums of the Renode and GCC downloads match GitHub's [run].
Model links go to Renode's `master`; the timer and ADC models were compared with 1.17.1 and every limit below is still there [src].

## Short answer

- **No emulator ships an STM32G4.** Renode has no `.repl` for it and its [`STM32Series`](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/STM32Series.cs)
  list has no `G4` [src]; QEMU 11.2 has no G4 machine [src].
- A G474 can be **assembled** in Renode from models written for other STM32 families. We did it (one text file of 90 lines) and ran our own
  register-level firmware [run]. What runs is "a Cortex-M4F with peripherals borrowed from the L5, F7 and other families", not "an emulated STM32G474".

| Question | Result with our firmware [run] |
|---|---|
| (a) UART prints the CSV line | **Works.** But it is instantaneous: 1000 characters took 0 ms (87 ms on a real wire at 115200) |
| (b) A GPIO changes and is read from outside | **Works**, in both directions, with the time of each change |
| (c) TIM1 PWM seen from outside | **Half.** The duty is right. Centre-aligned frequency is **double** the real one, there are no complementary outputs or dead time, and it switches even when the real chip would keep the outputs off |
| (d) ADC reads a voltage given from outside | **Works** when the program starts the conversion. **Half** when a timer starts it: the timer is ignored. **No** for injected conversions: they read 0 |
| (e) FDCAN between two boards | **Works**: FD frames of 8 and 64 bytes, both ways. But nothing electrical: two nodes at different bit rates also "talk" |

**Consequence:** a program that prints, blinks, reads slow voltages and speaks CAN can be shown. **A real motor-control loop cannot**: it depends on
exactly what is missing (centre-aligned PWM, dead time, injected ADC started by the timer, CORDIC).

## 1. Renode, peripheral by peripheral

The model is the one we could use on a G474; none was written for it. "Partial" says what is missing.

| Peripheral | Coverage | Model | What we saw |
|---|---|---|---|
| Core, NVIC, SysTick | Complete for our program | `cortex-m4f` | Interrupts and FPU code run [run]. Time is counted in **instructions, not cycles**: 1000 float divisions gave 5015 "cycles" [run] |
| GPIO | Partial | [STM32_GPIOPort](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/GPIOPort/STM32_GPIOPort.cs) | Input, output and alternate functions [run]. Open drain is ignored; alternate-function *inputs* are a TODO [src]. No voltages, no shorts |
| USART, LPUART | Partial | [STM32F7_USART](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/UART/STM32F7_USART.cs) | Transmits, with no transmission time [run]. Receiving: in the model [src], not tried. No parity/framing errors, no CTS/RTS, no RS-485 driver enable [src] |
| TIM1, TIM8, TIM20 | Partial | [STM32_Timer](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/Timers/STM32_Timer.cs) | See (c). No CHxN, dead time, `MOE`, break, trigger output (`MMS`), DMA requests or up/down counting [run][src]. TIM8 and TIM20 use the same class: not run |
| ADC1–5 | Partial | [STM32L5_ADC](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/Analog/STM32L5_ADC.cs) over [STM32_ADC_Common](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/Analog/STM32_ADC_Common.cs) | See (d). We placed only ADC1. Dual mode, offsets, differential and sampling time have no effect [src] |
| DMA + DMAMUX | Partial | [STM32LDMA](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/DMA/STM32LDMA.cs), [STM32_DMAMUX](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/Miscellaneous/STM32_DMAMUX.cs) | ADC → memory works [run]. Sizes are lost if the program writes them in the same store that sets `EN` [run]. No synchronisation or request generator [src] |
| FDCAN1–3 | Partial | [STM32_FDCAN](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/CAN/STM32_FDCAN.cs) | See (e). It only accepts `series: L5`; it worked at G4 addresses. No bit timing, arbitration or bus errors. We placed only FDCAN1 |
| SPI | Partial | [STM32SPI](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/SPI/STM32SPI.cs) | Loads on the platform [run], no traffic tried. No hardware CRC or slave mode [src] |
| I2C | Partial | [STM32F7_I2C](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/I2C/STM32F7_I2C.cs) | Loads on the platform [run], no traffic tried. No timing, SMBus or bus errors [src] |
| USB | Partial, not tried | [STM32_USB](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/USB/STM32_USB.cs) | Exists for the L5 [src]; whether it fits the G4: unverified |
| RCC | Registers only | [STM32L5_RCC](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/Miscellaneous/STM32L5_RCC.cs) | "Ready" flags answer, so start-up code passes [run]. No frequency is computed: timer clocks are typed by hand in the platform file. A peripheral with its clock off works anyway |
| CORDIC, FMAC | **Nothing** | none | Every read gives 0: the cosine of 22.5° came back as 0 and "ready" never rose [run] |
| OPAMP, COMP | **Nothing** | none | Reads give 0 [run]. Over-current protection through a comparator does not exist here |
| DAC, HRTIM | **Nothing** | none for any STM32 | Not tried |
| Flash controller | Nothing in our platform | only for other families | The latency register reads 0 [run]. Programs that write to flash: not tried |

Reading a missing peripheral does not stop the program: it gets 0 and Renode logs `ReadDoubleWord from non existing peripheral` [run].
**That log is the honest signal** that the program has left the covered zone.

## 2. QEMU

[QEMU 11.2.0](https://www.qemu.org/docs/master/system/arm/stm32.html) (2026-12-16). Read, not run.

| Machine | Chip |
|---|---|
| `stm32vldiscovery` | STM32F100 |
| `netduino2` | STM32F205 |
| `netduinoplus2`, `olimex-stm32-h405` | STM32F405 |
| `b-l475e-iot01a` | STM32L475 |

- **No G4** [src]. The documentation lists CAN, DMA, I2C, DAC and GPIO as missing [doc]; the L475 does have a
  [GPIO model](https://gitlab.com/qemu-project/qemu/-/blob/v11.2.0/hw/gpio/stm32l4x5_gpio.c) [src].
- **Its ADC invents values.** [`stm32f2xx_adc.c`](https://gitlab.com/qemu-project/qemu/-/blob/v11.2.0/hw/adc/stm32f2xx_adc.c) says
  "Attempts to fake some ADC values" and adds 7 on each read [src]. That is exactly what TALOS forbids: **QEMU is ruled out for this view.**

## 3. What our firmware did

A program in C over registers, without libraries (170 MHz, LPUART1 on PA2, LED on PA5, TIM1 on PA8–PA10, five ADC1 inputs, FDCAN1).
Addresses come from ST's header and alternate functions from ST's [open pin data](https://github.com/STMicroelectronics/STM32_open_pin_data) (BSD-3-Clause).

**(a) UART.** We put 0.75, 1.5, 1.0, 1.5 and 0.751 V on the ADC pins; the program applied its own scaling (16:1 divider and 10 mV/°C, both assumed by us) and printed [run]:

```
ms,ph_u_V,ph_v_V,ph_w_V,vbus_V,temp_C
10,12.000,23.984,16.000,23.984,25.100
```

**(b) GPIO.** The LED toggled at 500.002, 1000.000, 1499.997 and 1999.995 ms of virtual time, reported to our Python by callback. Raising PC13 from outside
made the program print `#button=1` [run].

**(c) PWM.** Asked for 20 kHz and 25/50/75 %; edges recorded on the pins with a small C# recorder loaded at run time [run]:

| Case | Frequency seen | Duty seen | Real chip |
|---|---|---|---|
| Edge-aligned | 20.0 kHz | 25.0 / 50.0 / 75.0 % | The same |
| Centre-aligned (the usual one in FOC) | **40.0 kHz** | 25.2 / 50.0 / 75.2 % | 20 kHz, pulses centred. Here they all rise together |
| `MOE` = 0 | 40.0 kHz, **outputs switching** | the same | **Outputs off** |
| CCR = 0 and CCR > ARR | — | pin at 0 and pin at 1, no edges | The same. Renode's own tester answers `NaN`: read the level |

Some Renode platforms imitate CHxN by inverting CHx ([`invertedAFPins`](https://github.com/renode/renode/blob/v1.17.1/platforms/cpus/stm32l552.repl)): no dead time, and
driven by the wrong enable bit [src]. Do not use it to show a half bridge.

**(d) ADC**, 1.0 V on the pin, 1241 expected [run]:

| How the conversion starts | Result |
|---|---|
| By software | Correct |
| By TIM1, regular, with DMA | Value right, **rate wrong**: 64 samples took 63 ms (1 kHz) instead of about 3 ms (20 kHz). The model uses a fixed `externalEventFrequency` and ignores the timer |
| The same, trigger `EXTSEL` = 9 (TIM1_TRGO) | **Reads 19856, 16 times too much, without a warning about the value.** Bit 5 is "left alignment" on the L5 and part of `EXTSEL` on the G4 |
| By TIM1, injected (the usual one in FOC) | **One conversion instead of 2000, and it reads 0.** The trigger is ignored, and the data register is 32 bits wide in the model, which breaks its own clamp (`1 << 32`). It looks like a Renode bug, still in `master` [src] |

**(e) FDCAN.** Two emulated boards with the same program on a `CANHub`: 4 of 4 frames each way in 0.45 s, FD with bit-rate switch, 8 and 64 bytes.
With one node set five times slower, **the frames still arrived** [run]. "Frames pass" says that the program is right, not that the bus is.

### Would a published motor firmware run?

Not tried. From its source it would not work as it is: SimpleFOC on G4 uses
[injected conversions started by the timer](https://github.com/simplefoc/Arduino-FOC/blob/master/src/current_sense/hardware_specific/stm32/stm32g4/stm32g4_hal.cpp) and centre-aligned
PWM with dead time; moteus uses [centre-aligned PWM and CORDIC](https://github.com/mjbots/moteus/blob/main/fw/bldc_servo.cc) [src].
To get there, TALOS would have to write its own timer, ADC and CORDIC models for the G4 (Renode compiles C# files at run time [run]). Effort not estimated.

## 4. How TALOS would drive it

| Way | Tried | Verdict |
|---|---|---|
| Console through stdin/stdout (`--console --disable-gui`) | [run] | **Recommended to start.** No network port. Commands such as `emulation RunFor "0.02"`, `adc1 SetVoltage 1500000 7` (µV). It wraps at 80 columns: read values, not echoes |
| [External Control API](https://github.com/renode/renode/blob/v1.17.1/tools/external_control_client/README.md) (C library over TCP, called from Python with `ctypes`) | [run] | **The best one**: run N ms, set ADC and pins, callback on each pin change with its time. One connection per server, and the library aborts the process if it cannot connect |
| Monitor by telnet (`-P port`), `--server-mode` (WebSocket) | Opened, not driven [run] | Works on the network: see the warning |
| [pyrenode3](https://github.com/antmicro/pyrenode3) (Apache-2.0) | [run] | Works with the portable package (49 MB more). Installed from GitHub: not on PyPI, version 0.0.1 |
| Robot Framework (`renode-test`) | No | Meant for tests |

> **Security.** The Monitor, `--server-mode`, the external control server and the UART terminals listen on **0.0.0.0**, not only on this computer [run], and
> [the address is fixed in the code](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Main/Utilities/SocketServerProvider.cs) [src].
> The control server and the UART let us in without a password [run]. The Monitor can load and compile files, so someone on the same network could probably run code (deduced, not tried). Use the console, or start Renode in a private network namespace (`unshare -Urn`), where it also ran here [run].

**Speed.** One virtual second of our program, on two busy cores (machine load 30–35, so these are pessimistic) [run]:

| Program | Host time |
|---|---|
| Sleeps between ticks (`WFI`), no PWM | 1.0–2.3 s |
| The same with three PWM channels | 4.5–5.7 s |
| Never sleeps: polls registers all the time | 20–21 s |

It does not keep up with real time here, so the view must show **virtual time**. By default Renode slows down when it goes faster than real time
([doc](https://renode.readthedocs.io/en/latest/advanced/time_framework.html)). Start plus platform: about 4 s. Memory: 485 MB [run].

**Size and licence.** Portable package: 73 MB to download, 204 MB unpacked, with its .NET runtime inside; it needs no root [run].
Renode is MIT ([LICENSE](https://github.com/renode/renode/blob/v1.17.1/LICENSE)), but the package carries other parts: the CPU translator
[tlib](https://github.com/antmicro/tlib/blob/master/LICENSE), NetMQ and Gtk# are LGPL, AsyncIO is MPL-2.0 [run, read in its `licenses/` folder]. It can be redistributed if those
licences are met (legal reading: unverified). **Simplest: do not bundle it**; the person downloads it, and it runs as a separate program, like the slicers.
Compiling firmware needs the Arm compiler too: 307 MB to download, 1.1 GB unpacked.

**First run writes in the user's home**: just `renode --version` created `~/.config/renode` [run]. Pass `--config` and a private `HOME`.

## 5. Reference firmware for actuators

| Project | Firmware licence | MCU | Bus | Open schematic |
|---|---|---|---|---|
| [moteus](https://github.com/mjbots/moteus) | Apache-2.0 ([LICENSE](https://github.com/mjbots/moteus/blob/main/LICENSE)) | **STM32G474** ([`stm32g474.ld`](https://github.com/mjbots/moteus/blob/main/fw/BUILD)) | CAN-FD, 5 Mbps | **Yes, same licence**: [hw/](https://github.com/mjbots/moteus/tree/main/hw), r4.11 and n1 in Eagle, c1, r5 and x1 in KiCad |
| [SimpleFOC](https://github.com/simplefoc/Arduino-FOC) 2.4.0 | MIT ([LICENSE](https://github.com/simplefoc/Arduino-FOC/blob/master/LICENSE)) | Many; has its own G4 code | Serial, I2C. No CAN found in the library or its drivers repo | Yes: [Shield v4](https://github.com/simplefoc/Arduino-SimpleFOCShield), MIT, PDF and EasyEDA. It is a shield, without MCU |
| [ODrive v3.x](https://github.com/odriverobotics/ODrive) | MIT ([LICENSE](https://github.com/odriverobotics/ODrive/blob/master/LICENSE.md)) | STM32F405 | USB, UART, CAN | [Up to v3.3](https://github.com/odriverobotics/ODriveHardware), MIT, Altium and PDF, last commit 2018 |
| ODrive S1, Pro, Micro | **Closed**: "its source code is currently not publicly available" ([README](https://github.com/odriverobotics/ODrive#readme)) | Not found in the [S1 datasheet](https://docs.odriverobotics.com/v/latest/hardware/s1-datasheet.html) | USB, UART, CAN | Not found |
| [VESC `bldc`](https://github.com/vedderb/bldc) | GPL-3.0-or-later ([header of `main.c`](https://github.com/vedderb/bldc/blob/master/main.c); no LICENSE file at the root) | STM32F4 | CAN ([`comm_can.c`](https://github.com/vedderb/bldc/blob/master/comm/comm_can.c)), UART and USB unverified | [Version 4](https://github.com/vedderb/bldc-hardware), CC-BY-SA-4.0, KiCad, 2016 |

**For TALOS: moteus.** Same chip as our example, permissive licence, and firmware and board in one repository.

**CAN on the PC.** [python-can](https://github.com/hardbyte/python-can) 4.6.1, LGPL-3.0 ([LICENSE](https://github.com/hardbyte/python-can/blob/main/LICENSE.txt)).

| Bus without root | Result [run] |
|---|---|
| [`virtual`](https://python-can.readthedocs.io/en/stable/interfaces/virtual.html) | Works, only inside one process |
| `udp_multicast` | Opens (needs `msgpack`), but our two processes did not receive anything with `hop_limit=0`. Not investigated |
| `vcan` directly | "Operation not permitted" |
| `vcan` inside `unshare -Urn` | **Works.** python-can received the 64-byte frames of the emulated board through Renode's [SocketCANBridge](https://github.com/renode/renode-infrastructure/blob/master/src/Emulator/Peripherals/Peripherals/CAN/SocketCANBridge.cs) and the program received ours |

The last one depends on user namespaces, which Ubuntu 24.04 [restricts by default](https://documentation.ubuntu.com/release-notes/24.04/) [doc]: do not count on it there.

## What the Firmware view can honestly show

**Emulated** (the program decides it, instruction by instruction):

- The serial console, as the program prints it, with virtual time.
- Pins going high and low, and buttons or straps that the person presses.
- The values the program computes from voltages that **the person or TALOS** put on the ADC pins, with conversions started by software.
- CAN frames sent and received between emulated boards or with the PC.
- PWM **duty**. The frequency only if edge-aligned.
- "The program touched something that is not emulated", from Renode's log. Always visible.

**Computed by us** (label it so, next to the number):

- The voltages on the ADC pins: phases, bus, temperature. **Renode has no circuit, motor or battery.** `ph_u_V` is "emulated program, input set by you".
- PWM frequency in centre-aligned mode, complementary outputs and dead time, worked out from the registers the program wrote. Dead time and `MOE` read back as 0: catch them when written, not later.
- How long a UART line or a CAN frame would take on the wire.

**Not available** (say so; no number):

- Currents, torque, speed, heating, back-EMF.
- Current loop of a real FOC firmware; injected ADC; CORDIC, FMAC, OPAMP, COMP; hardware over-current protection.
- CPU load and execution time: instructions are counted, not cycles.
- Whether the CAN bus is healthy: termination, bit rate, noise.
- Whether the real board would start: clocks, power, pins configured as open drain.

Suggested label: **"Emulated Cortex-M4F with G474 addresses. Peripherals approximated"**. Not "Emulated STM32G474".

## What we did not check

- **Nothing was compared with a real G474.** The "real chip" column comes from the registers' meaning and arithmetic, not from a board.
- Zephyr or ST HAL binaries; SimpleFOC, moteus, ODrive or VESC firmware running. Only our own program.
- SPI, I2C and USB with traffic; TIM8, TIM20, ADC2–5, FDCAN2–3; low-power modes; watchdogs.
- Antmicro's Zephyr board dashboard for `nucleo_g474re`: `renodepedia.renode.io` had an expired certificate that day.
- Whether the injected-ADC fault is already reported to Renode. We did not report it.
- Windows and macOS (there are packages). Speed on an idle machine.
- ST's reference manual RM0440 and product page: the page did not answer. We used ST's header, pin data and HAL.
