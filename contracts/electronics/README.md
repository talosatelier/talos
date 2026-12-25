# Contract of `electronics`

Between the app (`app/electron/electronics.ts`, `app/src/electronics/`), whoever writes a design (an agent, a person) and the program
`python -m talos_trabajadores.electronics` (`workers/talos_trabajadores/electronics/`). The shapes and their meaning:
`app/src/electronics/types.ts`; here, their schemas, which say the same (`contracts/pruebas/test_electronics.py`):

| File | What |
|---|---|
| `design.schema.json` | a design: components, lines, cables and wires. What is written in `<project>/electronics/<id>.json` |
| `part.schema.json` | a part of the library: how it is drawn, its pins, what is inside and its figures |
| `opened.schema.json` | `design.json` of the preview: a design, its parts and its check |

One JSON line per thing said, exit code 0 done, 1 could not be done, 2 bad request, 128 + signal stopped: as in
`contracts/machining`, and as the app's runner (`programa-aparte.ts`) already speaks.

## `options`

One line, without loading CadQuery (< 1 s):

```json
{"electronics": {"version": "0.1.0", "rules": 2,
  "examples": [{"id": "foc_biped", "name": {"en": "", "es": ""}, "description": {"en": "", "es": ""}}],
  "parts":    [{"id": "moteus-c1", "name": "moteus-c1", "maker": "mjbots", "kind": "foc_driver"}]}}
```

`rules`: a whole number from 1, that goes up when what is found in a design changes. `version` is only to be read by a person.

## `make --project FOLDER --request JSON --preview FOLDER`

`{"do": "open", "design": {"source": "example" | "project", "id": "…"}}`. Leaves in the `--preview` folder (the app's own, outside the project):

| File | What |
|---|---|
| `design.json` | `opened.schema.json` |
| `<id>.stl` | of an example, its mechanics: binary STL, frame of the assembly |
| `<part id>.glb` | the model of each part that has one: **millimetres** (glTF says metres), in the frame of the part |

Answers `{"done": {"id": "preview"}}`. It writes nothing in the project. A design with errors **is opened**: they are in `check.findings`.

Phases (`phase`): `reading`, `mechanics` (only of an example), `checking`, `saving`.
Codes of `failure`: `bad_request`, `no_design` (there is none with that id), `design_unreadable` (with the place: `wires[3].awg`),
`unknown_part`, `too_big` (over 16 MB), `no_permission`, `no_space`, `bad_folder`, `internal`. A `failure` carries `text`, in English, and
`texts`, in both languages.

A design is read whole before anything is used: every field has to be there, and none that is not in its schema. Besides what the schema says, it stops:

- two things with the same `id` in one list; an `id` that is not that of its file; a field written twice;
- a pin, a component, a line or a cable that is not there, and a part that is not in the library;
- a `rotation` that is not a rotation, and an `i2c_address` that its part cannot have.

## Frames and places

- Millimetres. A design: the frame of the assembly, Z up. A part: its own frame; that of a board is the centre of its top face, with X to the
  right and Z out of the side of the components. A part that is not a board says where its origin is in `drawn.note`.
- `placed.at`: the centre of the package, seen **from above, also those of the bottom side**; `rotation`, in degrees, counter-clockwise from above.
  With `rotation` 0, `size_mm[0]` goes along X. Pin 1 is where IPC-7351 puts it (level A): upper left.
- **Where way `i` of a connector is**: `at + along · (i − (ways + 1) / 2) · pitch_mm`. `at` is the middle of the contacts at the mouth, `out` where the
  wires come out. With `rows` 2, `ways` is even and there are `ways / 2` columns: way `i` is in the column `c = ⌊(i − 1) / 2⌋`, at
  `at + along · (c − (ways / 2 − 1) / 2) · pitch_mm`, and its row half a `pitch_mm` to one side or the other along `out × along`: the odd ones to the
  side of minus, the even ones to that of plus.
- `path_mm` of a wire goes from one contact to the other, both included.

Families in use: `JST-GH`, `JST-PH`, `JST-EH`, `JST-SH`, `JST-ZH`, `XT30`, `XT60`, `XT90`, `header-2.54`, `pads`,
`screw`, `usb-c`, `usb-a`, `micro-usb`, `leads`. The page draws the body of those of JST, the XT, the headers, `usb-c` and `screw`
of a board; the body of the others, and that of a part that is not a board, is in its `shapes`. The XT60 of a battery is on the end of its
cable. A USB connector counts as four ways: VBUS, D−, D+ and GND.

Packages in use: `R0402`…`R2512`, `C0402`…`C1206`, `LED0603`, `LED1210`, `SOT-23-3`, `SOT-23-5`, `SOT-23-6`, `SOT-353`, `SOT-89`, `SOD-123`, `SOD-523`, `SMB`, `SMC`,
`TO-277A`, `D2PAK`, `TSON-8`, `DFN-6`, `DFN-8`, `POWERPAK-1212`, `QFN-40`, `QFN-48`, `SOIC-8`, `MSOP-10`, `TSSOP-14`, `LGA-28`, `BGA`, `SMD-4`, `MODULE`, `INDUCTOR`,
`L4018` (an inductor), `CAP-CAN`, `CAP-TANT`, `CRYSTAL`, `FUSE-1812`, `SLIDE-SWITCH`. Another one is drawn as a block of its size.

## What the rules understand

- **Pins** are `component:pin`; the pin, `connector.way` (`J2.1`) or `chip.name` (`U1.PA15`).
- **`links`**: what is one line inside the part. Of a fuse, a switch, an emergency stop, a distribution board or a connector, what is joined **when it is closed**.
  A supply that a board measures is also on a second line, `analog`, that goes to its chip through a divider; that one joins no two pins of the part.
- **A chain**, in which the supply or a bus gets into a part by one connector and goes on by another one, can be written as one line or as one for each
  stretch: the current, the voltage and the bus are followed through the part.
- **`power_in` / `power_out`**: takes, or gives. A supply pin that does both (`bidir`), such as the 5 V of a Raspberry Pi, takes if something else gives. Those of a fuse
  and of a contact are `passive`: the current gets in from the side where there is voltage.
- **`electrical.max_a`**: of a battery, a regulator, a fuse, a connector or a distribution board, what it gives or lets through; of a `switch` or an `estop`, what
  it **breaks**, in direct current; of the others, what it takes. `max_power_w` and `max_a` in the `settings` of a component go first: what it has been told to take.
- **`needed`**: the part does not work without that pin; any other one joined to it inside will do.
- **I2C**: `pullup_ohm`, those the board has. A part with `addresses: []` is the one that asks (a computer), and has none.
- **`servo_id`** in the `settings` of a component: its identifier on a `servo` or `rs485` bus, from 0 to 253. That of a DYNAMIXEL goes up to 252 and leaves the
  factory as 1 ([ROBOTIS](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/)): of servos that share a bus and do not say it, `not_checkable` does.
- **`voltage_v`** of a line is what its author says. It is only used if what feeds the line does not say it; if it does, the two have to agree
  (`voltage_differs`): within its range, that of a battery; within 5 % (ours), that of one figure. That of a signal is that of its 1, and that of a ground, 0. Where it is not known what gives it, such as an I2C
  line, whose voltage is that of its pull-ups, `not_checkable` says that it is only the word of its author.

| Rule | What it finds |
|---|---|
| `no_common_ground` | a part that shares a line with others and not their ground: the one, or ones, out of the biggest ground there is on its lines. If there is no biggest one, all |
| `output_against_output` | two outputs on one line |
| `bus_lines_crossed` | on one line, pins with a different `role` of the same bus: `canh` and `canl`, `sda` and `scl`, `dp` and `dm`, or two of `sck`, `mosi`, `miso` and `cs`. Pins without a `role`, such as those of an RS485, are not looked at |
| `uart_not_crossed` | a line where all listen and nobody talks |
| `i2c_address_twice`, `i2c_no_pullup` | two with the same address; a bus with no pull-up |
| `spi_cs_shared`, `spi_no_cs` | two with the same chip select; one that nobody can choose |
| `can_termination` | not two terminations of 120 Ω, not at the two ends, or a bus with branches (`warning`). Up to 500 mm, with one, a `warning` |
| `can_id_twice` | two with the same identifier |
| `servo_id_twice` | two servos with the same `servo_id` on one `servo` or `rs485` bus |
| `level_too_high` | a signal with more voltage than a pin takes |
| `supply_out_of_range` | a supply under or over what a part takes; also over what a fuse or a contact can cut |
| `voltage_differs` | a line whose `voltage_v` is not what feeds it gives |
| `no_supply` | a supply line that nothing gives voltage to. Only the first of those that hang from it |
| `supplies_in_parallel` | two that feed the same line |
| `too_much_current` | a branch that may ask for more than what feeds it gives, or than a wire takes; a `warning` if it is over a cautious table |
| `breaks_too_much` | a switch or an emergency stop that opens a line with more current than its contact breaks |
| `needed_pin_free` | a pin its part does not work without, joined to nothing |
| `pin_in_two_nets`, `wire_off_its_net`, `net_not_wired` | what the lines say and what the wires do are not the same |
| `bend_too_tight` | a wire that bends to less than 5 times its outside (`warning`) |
| `not_checkable` | a figure is missing: what has not been checked for lack of it (`info`) |

They are errors where it says nothing else. **A rule without its figure never says that it is right**, and `not_checked` lists what no rule looks at: the page shows it
always. The window never decides by a code it does not know: it goes by `level`.

### Where its figures come from

- The current of a wire, in the open and on its own: the «chassis wiring» column of the table of
  [PowerStream](https://www.powerstream.com/Wire_Size.htm), over which it is an error. The cautious one, over which it is a warning: NASA
  [EEE-INST-002](https://nepp.nasa.gov/docuploads/FFB52B88-36AE-4378-A05B2C084B5EE2CC/EEE-INST-002_add1.pdf), table 4A, a single wire in vacuum. In a bundle, less.
- The bend: 5 times the outside for a wire that does not move, of the [HELUKABEL SiFF](https://docs.rs-online.com/2dd7/A700000013423595.pdf), a silicone wire. The same sheet
  asks for 12.5 for one that moves, and which ones move is in `not_checked`.
- 500 mm of CAN with a single termination: what the
  [documentation of moteus](https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307/docs/reference/pinouts.md) says.
- The resistance: 1.7241·10⁻⁸ Ω·m (IACS copper at 20 °C) and the section of its gauge (ASTM B258). A stranded wire has a little more.
- The efficiency of a regulator that says none, 85 %: ours.

## The library

One JSON for each part in `workers/talos_trabajadores/electronics/library/`; where each one comes from, and its licences, in its `README.md`. A figure has an
`origin`: `source` (with which one), `measured`, `assumed` (with why), `not_published` or `not_read`. The last two have no value.
