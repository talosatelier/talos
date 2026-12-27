# Contract of `electronics`

Between the app (`app/electron/electronics.ts`, `app/src/electronics/`), whoever writes a design (an agent, a person) and the program
`python -m talos_trabajadores.electronics` (`workers/talos_trabajadores/electronics/`). The shapes and their meaning:
`app/src/electronics/types.ts`; here, their schemas, which say the same (`contracts/pruebas/test_electronics.py`):

| File | What |
|---|---|
| `design.schema.json` | a design: components, lines, cables and wires. What is written in `<project>/electronics/<id>.json` |
| `part.schema.json` | a part: how it is drawn, its pins, what is inside and its figures. One of the library, or one of the project, in `<project>/electronics/parts/<id>.json` |
| `opened.schema.json` | `design.json` of the preview: a design, its parts and its check |

One JSON line per thing said, exit code 0 done, 1 could not be done, 2 bad request, 128 + signal stopped: as in
`contracts/machining`, and as the app's runner (`programa-aparte.ts`) already speaks.

## `options`

One line, without loading CadQuery (< 1 s):

```json
{"electronics": {"version": "0.1.0", "rules": 0,
  "examples": [{"id": "foc_biped", "name": {"en": "", "es": ""}, "description": {"en": "", "es": ""}}],
  "parts":    [{"id": "moteus-c1", "name": "moteus-c1", "maker": "mjbots", "kind": "foc_driver"}]}}
```

`rules`: a whole number, that goes up when what is found in a design changes; 0, no rule looks at it (`WITH_RULES`, in `electronics/__init__.py`), which is how it goes out today (D-508). `version` is only to be read by a person.

## `make --project FOLDER --request JSON --preview FOLDER`

`{"do": "open", "design": {"source": "example" | "project", "id": "…"}}`. Leaves in the `--preview` folder (the app's own, outside the project):

| File | What |
|---|---|
| `design.json` | `opened.schema.json` |
| `<id>.stl` | of an example, its mechanics: binary STL, frame of the assembly |
| `<part id>.glb` | the model of each part that has one: **millimetres** (glTF says metres), in the frame of the part |

Answers `{"done": {"id": "preview"}}`. It writes nothing in the project. With the rules on, a design with errors **is opened**: they are in `check.findings`.

Phases (`phase`): `reading`, `mechanics` (only of an example), `checking` (only with the rules on), `saving`.
Codes of `failure`: `bad_request`, `no_design` (there is none with that id), `design_unreadable` (with the place: `wires[3].awg`),
`unknown_part` (it is neither in the library nor in the project), `part_twice` (one of the project with the `id` of one of the library), `too_big` (a design, or
the parts of the project it names between them all, over 16 MB; one of those parts, over 1 MB; components with more than 5000 pins between them all; lines that name more than
10 000 between them all; wires with more than 200 000 points in their paths; its parts, with more than 20 000 legs, chips, shapes, holes, points of an outline
and ways between them all), `no_permission`, `no_space`, `bad_folder`, `internal`. A `failure` carries `text`, in English, and
`texts`, in both languages.

A design is read whole before anything is used: every field has to be there, and none that is not in its schema. Besides what the schema says, it stops:

- two things with the same `id` in one list; an `id` that is not that of its file; a field written twice;
- a pin, a component, a line or a cable that is not there, and a part that is neither in the library nor in the project;
- a `rotation` that is not a rotation, and an `i2c_address` that its part cannot have;
- a wire over a kilometre long.

With the rules off, nobody would say that a design contradicts itself, and whoever solders by the drawing would join what its lines keep apart. So it also stops, at the first of these:

- a pin that is on two lines, and a wire that goes to a pin that is not on its line;
- a wire whose path ends up to 5 mm from a contact of another line, and nearer to it than to its own.

A pin of a line that no wire gets to does not stop it: the schematic says it.

A text is measured as the page does, in UTF-16 units: an emoji counts as two.

## A part of the project

What the library does not have (a board of one's own, a battery, a plug) is written in `<project>/electronics/parts/<id>.json`, as `part.schema.json` says, and the
`part` of a component names it by its `id`. It is read when the design that is opened names it; the others in the folder are not looked at, and `options` does not
list them. It never takes the place of one of the library: with the same `id` it is a failure, `part_twice`. A link does not take it out of the project.

It is read as strictly as a design, and what is wrong is said with its file: `parts/my-board.json: pins[3].type`. What the rules and the page take for granted in the
library is looked at here. Besides what the schema says, it stops:

- a `model`: it is always null, and `shapes` and `board` are what is drawn. Files of others are not copied from a project;
- two connectors, pins, chips, links, sources or `placed` with the same name; a chip called as a connector;
- a pin that is not a way of a connector (`J2.1`), a way that has no pin, and a pin of a chip that does not begin with its name (`U1.PA15`);
- a pin of `links` or of `banks` that is not there. Each pin is in one bank, and only in one: without it, it would not be drawn;
- a `source` that is not in `sources`, an `at` without its `source`, and a `url` that is not `http://` or `https://`;
- a `position` in a link of what is neither a switch nor an emergency stop, or in a diode; `cuts_itself_from` that says that nobody publishes it, or that nobody has read it, beside a `cuts_itself`, or another origin without it;
- `efficiency` or `linear` in what is not a regulator, or both of them in one; a `raised` limit under the one it raises; a pin of `own_switches` or of `shared_limits`
  that is not there. In a design, the setting that says how one of those switches is, or that raises one of those limits, is `true` or `false`, and nothing else;
- `out`, `along` or `axis` that are not of length 1, or `along` that is not square to `out`; two `rows` with an odd number of `ways`; more than one way, and no pitch;
- `pad_mm` or `hole_mm` in what is not `pads`; a `hole_mm` without a `pad_mm` greater than it; a `pad_mm` over the `pitch_mm` of several ways: two pads would touch;
- a `max_charge_a` in what is not a battery;
- a size of 0 or less, and an `outline` that goes round nothing;
- a least supply over the greatest one, or that one over what it takes without harm, also in a pin; two of `max_a_at` that do not go from the coldest to the hottest; a negative current; a `default_address` that is not one of its `addresses`;
- what is out of measure: places and sizes over 1000 mm, or 200 mm in a board; over 1000 V or 10 000 A; 100 connectors, 200 ways in each one, 2000 pins, 100 chips, 1000 links,
  500 shapes, 300 `placed`, 500 holes, 400 points of an `outline`, or a package with more than 2000 legs in its name.

What may be missing, in a part and in a design, is for those that were written before it was there: they go on being good.

## Frames and places

- Millimetres. A design: the frame of the assembly, Z up. A part: its own frame; that of a board is the centre of its top face, with X to the
  right and Z out of the side of the components. A part that is not a board says where its origin is in `drawn.note`.
- `placed.at`: the centre of the package, seen **from above, also those of the bottom side**; `rotation`, in degrees, counter-clockwise from above.
  With `rotation` 0, `size_mm[0]` goes along X. Pin 1 is where IPC-7351 puts it (level A): upper left.
- **Where way `i` of a connector is**: `at + along · (i − (ways + 1) / 2) · pitch_mm`. `at` is the middle of the contacts at the mouth, `out` where the
  wires come out. With `rows` 2, `ways` is even and there are `ways / 2` columns: way `i` is in the column `c = ⌊(i − 1) / 2⌋`, at
  `at + along · (c − (ways / 2 − 1) / 2) · pitch_mm`, and its row half a `pitch_mm` to one side or the other along `out × along`: the odd ones to the
  side of minus, the even ones to that of plus.
- **`pad_mm` and `hole_mm`** of a connector of `pads`, optional: how wide the copper of each one is, on the two faces of the board, and the hole through it, that is plated. Without them, one of a row is drawn
  1.9 mm wide at most, and one that is alone, 4.6: say them when they have been measured. **The shape of a pad is not said**: it is drawn round, and one that is square, as the circle that fits in it.
- `path_mm` of a wire goes from one contact to the other, both included, and may be written from either one.

Families in use: `JST-GH`, `JST-PH`, `JST-EH`, `JST-SH`, `JST-ZH`, `XT30`, `XT60`, `XT90`, `header-2.54`, `pads`,
`screw`, `usb-c`, `usb-a`, `micro-usb`, `leads`. The page draws the body of those of JST, the XT, the headers, `usb-c` and `screw`
of a board; the body of the others, and that of a part that is not a board, is in its `shapes`. The XT60 of a battery is on the end of its
cable. A USB connector counts as four ways: VBUS, D−, D+ and GND.

Packages in use: `R0402`…`R2512`, `C0402`…`C1206`, `LED0603`, `LED1210`, `SOT-23-3`, `SOT-23-5`, `SOT-23-6`, `SOT-353`, `SOT-89`, `SOD-123`, `SOD-523`, `SMB`, `SMC`,
`TO-277A`, `D2PAK`, `TSON-8`, `DFN-6`, `DFN-8`, `POWERPAK-1212`, `QFN-40`, `QFN-48`, `SOIC-8`, `MSOP-10`, `TSSOP-14`, `LGA-28`, `BGA`, `SMD-4`, `MODULE`, `INDUCTOR`,
`L4018` (an inductor), `CAP-CAN`, `CAP-TANT`, `CRYSTAL`, `FUSE-1812`, `SLIDE-SWITCH`. Another one is drawn as a block of its size.

## What the rules understand

**This version goes out with the rules off (D-508):** they still miss dangers, and warn for no reason. Neither the program runs any of them nor the page says anything of theirs, and above every design it
says that nobody has checked it. What follows, down to «How to write what a finding asks for», is how they are when they are on (`WITH_RULES` and `RULES`, which go together), and is there to go on working on them.

- **Pins** are `component:pin`; the pin, `connector.way` (`J2.1`) or `chip.name` (`U1.PA15`).
- **`links`**: what is one line inside the part. Of a fuse, a switch, an emergency stop, a distribution board or a connector, what is joined **when it is closed**.
  With `one_way`, it is a diode: the current only goes from the first of its `pins` to the others, and it does not let another supply in. On a signal, what it does is not looked at.
- **`position`** of a link, of a switch or of an emergency stop, optional: the one in which that link is closed, by the name it has on the part (`1`, `NO`). Those that share it close together, such as the two poles of a switch or
  the two contacts that turn a motor the other way round, and those of another position of the same part are open then. **`rest`** is the one it has with nobody touching it and no voltage on its coil: the closed contact of a relay.
  Without it, a contact is closed by itself, and one that joins its middle to one side or to the other is closed to one of them at a time: the first side of each pole is taken to go with the first one of
  the others, and `not_checkable` says that its part does not say it.
- **Grounds of one part**: all those that its `links` do not leave apart are one. A part with several grounds and no `link` between any of them is taken as one, and
  `no_common_ground` says so if something hangs on it (`warning`): it may be isolated. A line that goes on through them is not missing a wire, nor is it if its pins are joined by way of another line. An input that is isolated may not call
  its way back a ground (`IN+` and `IN-`): the one of a plug with neither a supply nor a ground, on the ground of others, beside another pin that is not, is looked at as that ground.
- **Supplies in series**: a battery, or the way out of an isolated converter, whose minus is on the plus of another one and on no other ground, stands on it: their
  voltages add up, and what goes through one goes through the other. A supply under the ground, such as one of -12 V, has its plus on it, and says so in the `voltage_v` of the line of its minus; its fuse goes in its minus, which is the one that is not on the ground.
  The minus of a battery is its pin of `ground`, and if it has none, the one that gives nothing (`passive`), whatever it is called.
  A supply that a board measures is also on a second line, `analog`, that goes to its chip through a divider; that one joins no two pins of the part.
- **A chain**, in which the supply or a bus gets into a part by one connector and goes on by another one, can be written as one line or as one for each
  stretch: the current, the voltage and the bus are followed through the part.
- **`power_in` / `power_out`**: takes, or gives. A supply pin that does both (`bidir`), such as the 5 V of a Raspberry Pi, takes if something else gives. Those of a fuse
  and of a contact are `passive`: the current gets in from the side where there is voltage.
- **What each line is, its pins say**, going on through plugs and fuses, and not through contacts: a button to the ground does not make a ground of a signal. `function` is what whoever reads the drawing
  sees, and it only decides where the pins leave it open. If it says another thing, the line is looked at as what it is, and that is said.
- **A supply pin gives** if its part makes the voltage of its rail (another pin of the rail is `power_out`, and none takes it from outside); **it takes** if not, also when it is `passive` or `bidir`.
- **A voltage is that of one line over another one**, and what a pin gets is the one of its line over the ground of its own part. Batteries in series add up, one on the ground of another gives a voltage
  under it, and the middle of two batteries is as good a ground as any for what hangs from the upper one. A pin for a voltage under its ground says so with its `level_v` (−12).
- **What is wrong is put right before the rest is looked at.** In a copy of the design, in this order: a cable that takes each line to the place of another one; what has its plus
  on the minus and its minus on the plus, one of two batteries in series among them, and a plug whose first wire goes to its last way; a short circuit; a diode the other way round; a supply beside another one, if it is seen which
  one has to go; the two lines of a bus that are crossed at one part alone; and what makes a voltage from the lower of two batteries for what has its ground on the upper one. Each one is said once, with what to do. The voltages, the currents and the signals of the rest are looked at in that copy: what follows from
  the fault is not another one, with an advice of its own, and what is wrong besides is seen. What is only seen then begins with «With that put right:». And nothing that the rules say of the design **as it is drawn** is lost in silence: it is said too, unless it comes from that fault, by the voltage or by
  which way round something is, on its lines or on what hangs from them. That a fuse, a gauge or a wire is missing, what a contact breaks and what a supply gives do not come from two supplies being together: they are looked at with each one of them alone there, and what is so with only one of them begins
  with «If «B» is the one that is left:», and is a `warning`. What goes by the drawing
  (`pin_in_two_nets`, `wire_off_its_net`, `net_not_wired`, `wire_off_its_contact`, `contact_in_the_air`, `bend_too_tight`) is looked at in the design as it is.
- **A contact that chooses is looked at in each of its positions**, one by one, and never in two at once: a lever between two supplies, the one that turns a motor both ways, a relay with two sides. Those of
  several contacts, with each other, up to 16 states; past that, each position of each one with the others as they are written first, and `not_checkable` says it. What is so in some of them is said once,
  with where they have to be for it: «With «S» in «2»:», or by the pins it joins if its part does not call it anything. What is so in all of them is said as always. And what is missing, such as a supply that
  does not get there, only if it is in none.
- **A contact is looked at closed and open.** Closed, for what it joins: two supplies on its two sides end on one line. Open, for what it cuts: nothing, if there is another way between its two ends, by a wire, another contact, a part, a diode or the grounds of the
  signals. The same is asked of what is on the way of a supply: a fuse, a diode or a sensor of current.
- **`electrical.max_a`**: of a battery, a regulator, a fuse, a connector or a distribution board, what it gives or lets through; of a `switch` or an `estop`, what
  it **breaks**, in direct current; of the others, what it takes, with what it gives by its own outputs: if what hangs from these asks for more than that, it takes its own and that more, and that is what
  its battery, its fuse and its wires are looked at with. `max_power_w` and `max_a` in the `settings` of a component go first: what it has been told to take.
  If only `typical_a` is known, it takes at least that.
- **Whose a figure is.** What a part says of itself is of one of its ways in, and not of all: that of a motor, of its phases, and not of its encoder; that of a driver with a
  supply for the motor and another one for its logic, of the first one. What is taken by another way in is its `max_a` in the pin; without it, it counts as nothing, and
  `not_checkable` says so. If it is not known by which one, what comes out if it all goes by each of them is a doubt (`warning`). The voltage that a pin says goes before that of
  its part if it is less, and also if it is more and the part has another way in, for then that of the part is of the other one. A pin of 0 V says no most voltage.
- **`electrical.cuts_itself`**, optional, with `cuts_itself_from` for where that comes from, as `can_termination_from`: whether what gives a voltage (a battery, a charger, a supply) cuts by itself when there is a short circuit in its
  wires: `true` or `false`. Without it, it is not known, and with no fuse that is what the rules say. No word of its `summary` or of its `conditions` says it to them.
- **`kind`: `charger`**, what charges a battery: it gives a voltage as a supply does, and what is on its line while it charges is the battery. The `level_v` of the pin by which it gives is the voltage it ends the charge at, and its
  `electrical.max_a`, the most it gives. On the line of a battery, also past a diode, it is no second supply: it is the battery that holds that line. What the battery takes: its `supply_max_v`, full, and **`electrical.max_charge_a`**, optional and only of a battery, the most current that may be put into it.
- **`max_a` of a pin**: what it gives, or what gets in by it, **without stopping**. What its document gives for a moment is its `peak_a`, and no rule takes it for a current that goes
  on: of a driver with only that, the wires of its motor are not looked at, and `not_checkable` says so, until `max_phase_a`, in its `settings`, says what it has been told to give. That goes
  first, and it is an error over the peak. The peak is only looked at against what the motor takes (`warning`).
  Several pins that are one line inside the part each have their own, and what they all give between them is what its `shared_limits` say. If it does not say it, it is not known whether the figure is of
  each one or of them all: over the greatest of them it is a `warning`, told as a doubt. Several by which the current of one line gets in share it alike. Of a fuse, a connector or a
  distribution board with its own `electrical.max_a`, each pin has its own, that of its plug, and the whole part, that of the part.
- **`max_v` and `abs_max_v` of a pin**: the first is the most that may be put on it **in use**; the second, optional, the most it takes **without harm**, as the table of absolute maximum ratings of its
  document says. Over the first it is out of what its maker allows, and over the second it breaks. Without `abs_max_v`, or with a null, it is not known which of the two its `max_v` is. Of the supply of
  a whole part, the same with `supply_max_v` and `supply_abs_max_v`.
- **`electrical.max_a_at`**: optional, what a part lets through without stopping with each temperature around it, such as a fuse: a list of `temp_c`, `value` (amperes), `source` and `at`, from the
  coldest to the hottest. `max_a` does not change: it is its rating, and over it, it is an error. Over what it lets through at 20 °C, or at up to 65 °C, those of a closed box beside what gets hot, it is a `warning`
  (both temperatures, assumed). One without `source` is assumed.
- **`shared_limits`**: what several pins give between them all, such as the USB ports of a computer. With `raised`, the limit is another one when that setting is `true`.
- **`efficiency`** or **`linear`** of a regulator: what gets in is worked out with it. A linear one takes as many amperes as it gives.
- **`own_switches`**: those of the board itself, in parallel with two of its pins. In the `settings` of the component, by their `id`: `false`, open; `true`, closed. Of a power board (`distribution`), those two pins are the ones that turn on what it gives:
  with an emergency stop between them, opening it cuts what hangs from the board.
- **`needed`**: the part does not work without that pin; any other one joined to it inside will do.
- **I2C**: `pullup_ohm`, those the board has. A part with `addresses: []` is the one that asks (a computer), and has none. They go to the `level_v` of the pin or, if it says
  none, to the supply of its part, and that is assumed unless one of its `conditions` says «pull-ups … up to VIN», with the name of that pin. With those of all the parts of a
  line, the voltage it has when nobody talks is worked out.
- **Which line of a bus a pin is**: its `role`; without it, the other uses that its sheet gives it (`alternates`: «I2C1 SDA», «UART1 TX»); of an RS485, also its name (A, B, D+, D-).
- **What turns a part on** is told by the names of its pins: `EN`, `ENABLE`, `SHDN`, `ON/OFF` of a regulator; `nSLEEP`, `STBY`, `RESET`, `RUN` of any part. So is the coil of a
  relay: `COIL`, `A1` and `A2`. And a board with a relay, which has its supply, its ground and its pin of command, is where its coil takes it if it has its supply **and** something tells it: a voltage, a ground or a pin that a program moves. With its command in the air, it is at rest.
  Two pins of a contact that are called `+` and `-`, or `X1` and `X2`, are taken for those of its coil when an emergency stop is looked at, and `not_checkable` says that they may be those of a lamp. By the diode across a coil the current of that coil only goes round: it is no way back to the minus of a supply.
- **`servo_id`** in the `settings` of a component: its identifier on a `servo` or `rs485` bus, from 0 to 253. That of a DYNAMIXEL goes up to 252 and leaves the
  factory as 1 ([ROBOTIS](https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/)): of servos that share a bus and do not say it, `not_checkable` does.
- **`voltage_v`** of a line is what its author says. It is only used if what feeds the line does not say it; if it does, the two have to agree
  (`voltage_differs`): within its range, that of a battery; within 5 % (ours), that of one figure. That of a signal is that of its 1, and that of a ground, 0. Where it is not known what gives it, such as an I2C
  line of whose pull-ups it is not known where they go, `not_checkable` says that it is only the word of its author.

| Rule | What it finds |
|---|---|
| `no_common_ground` | a part that shares a line with others and not their ground: the one, or ones, out of the biggest ground there is on its lines. If there is no biggest one, all. The line and the ground go on through a plug, a fuse or a contact, though they have another name past it; these need no ground themselves. A `warning`: a ground that is lost when a contact opens, and one through a part that may be isolated. And a regulator with its ground on the minus of the lower of two batteries that feeds something with its ground on the plus of that one: what it gives gets there under the ground |
| `short_circuit` | what gives voltage and a ground on one line; an output on a supply; a board, a plug or a battery with its plus and its minus the other way round, also if no voltage is known, and if others hang from it, of that one alone, since the wires of the others are right; a cable that takes each line to the place of another one; batteries in a ring; a battery the other way round on the line of another supply, a charger or a regulator, or in the series it makes with another one, and which one it is; the battery of some motors, the other way round, though the logic of their drivers is fed by something else, and also if no voltage is known; a plug whose first wire goes to its last way, once and of the whole plug; a diode, or several one after another, from the plus to the ground; the phases of a motor on a supply or on a ground, also past a contact, a plug or a fuse and whatever that line is written as, and a line of a bus tied to one of them. Of what gives, any pin of its rail. With every fuse and contact closed, and also past a plug |
| `supply_on_another_line` | a part that takes its supply from a line not written as `power`: it is looked at as one all the same. One on a line of data or on a phase of a motor, which feed nothing. From a signal pin, only if this gives little, another voltage, or it is not known (`warning`). And any other line written as what its pins do not say: a ground or a phase, a `warning`; one signal for another, an `info`. What a line is written as, alone, is never more than a `warning`, and goes after any danger |
| `output_against_output` | two outputs on one line, also two phases of one driver; two phases of a motor on one line; and a motor with its phases from several drivers. The MISO of a chip with a chip select lets the line go |
| `bus_lines_crossed` | on one line, pins with a different `role` of the same bus: `canh` and `canl`, `sda` and `scl`, `dp` and `dm`, or two of `sck`, `mosi`, `miso` and `cs`; and `a` and `b` of an RS485, a `warning` if the parts are not alike, for not all their makers call them the same. A pin of which it is not known which line it is, `not_checkable` says. And pins of two buses on one line, a bus on a phase of a motor, or on a line of `control`, if the sheets of their parts give them no other use (`alternates`). I2C and SPI together are not said: many sensors speak both. And the wire of a serial port on the pin beside, such as `RESET`, with that of its part loose (`warning`). And the two wires between a CAN controller and its transceiver, if they are changed over: there, TX goes to TX and RX to RX |
| `uart_not_crossed` | a line where all listen and nobody talks, or all talk and nobody listens. On a line that is not written as `uart`, a `warning`. Who gives and who takes is told by the `type` of each pin, and not by what it is called: the `tx` of a transceiver or of a radio module may be an `in`, and what goes there is a `tx` that is an `out`. What is of CAN by its pins is no serial port |
| `i2c_address_twice`, `i2c_no_pullup` | two with the same address; a bus with no pull-up; and one with so many between all its parts that whoever talks has to take more than 3 mA to get the line down (`warning`) |
| `spi_cs_shared`, `spi_no_cs` | two that answer on one line with the same chip select, or with it on the ground; one that nobody can choose, or with it on the supply |
| `can_termination` | not two terminations of 120 Ω, counting those that the settings of a component put (`can_termination`: `true`) whatever its part says, not at the two ends, or a bus with branches (`warning`). Up to 500 mm, with one, a `warning`. With some of which it is not known whether they are on, an `info` |
| `can_id_twice` | two with the same identifier |
| `baud_differs` | two with another `baud` on one CAN bus or bus of servos. Not of the parts that are on several |
| `servo_id_twice` | two servos with the same `servo_id` on one `servo` or `rs485` bus |
| `level_too_high` | a signal with more voltage than a pin takes, by what drives it, by what feeds it from inside its part, by the pull-ups of the others, or by what its line says. The pull-ups of a part that does not say where they go, a `warning`. If it only says its own level and gets more, a `warning`, and over twice that level an error. Under 5 % over its `max_v`, too: it says how much, and which figure to look for in its sheet; over its `abs_max_v`, always an error. That figure is said with the best of conditions, so it never makes less of anything: under it, nothing says that the pin holds |
| `supply_out_of_range` | a supply under or over what a part takes, or under its ground, also if nobody says how much, by any of its pins and however the line is written, against the figure that is of that pin; a linear regulator that says that it gives more than what gets in; also over what a fuse or a contact can cut, which between two batteries is what the two add up to. By a pin that only says its own voltage and gets more, or less, a `warning`, and over twice that voltage an error; if it gets it with the battery full, and less with the battery low, what is missing is the least it needs, and `not_checkable` says it; and, as above, under 5 % over what its part says. And a charger that ends at another voltage than that of its battery when it is full: more than 1 % over, or 5 % under. Of several in series, that of them all |
| `voltage_differs` | a line whose `voltage_v` is not what feeds it gives |
| `no_supply` | a supply line that nothing gives voltage to, and parts that are only fed by each other: a part is fed if there is a way to it from a battery, or from another one that is fed; that two supply pins give and take is no supply. Only the first of those that hang from it. A diode the other way round, which lets nothing through, in the plus or in the minus. A battery that gets there by its minus: it is told to swap its wires, and not that no battery gets there. A `warning`: a part with several ways in, none of them joined to anything, that feeds nothing either; and what stays off because what turns it on is on the ground |
| `supplies_in_parallel` | two that feed the same line, also past a fuse or a plug, or on the two sides of a switch, as soon as it is closed; if it takes several closed at once, a `warning`. It says how much each one gives, what would get more than it takes, and, if one of them is what a board makes for others, by which pin that board is fed. Not when the two come by a diode; if only one does, when it may give more than the one that has none. A charger and its battery are not two supplies; with neither a contact nor a plug between them, a `warning` |
| `too_much_current` | a branch that may ask for more than what feeds it gives, by its pin, by a group of them or by all; what gets in by a pin that does not take it, also of a fuse; what comes back by a plug, a fuse, a diode or a sensor of current that is on the way of the ground, if there is no other way, against what it takes; a fuse that lets less through with heat around it (`warning`); a battery that feeds something with no fuse on the way, once for each one or for each series (`warning`), unless its part says that it cuts by itself (`cuts_itself`): a diode on the way is no fuse; a fuse that lets through over twice what a wire of the plus after it stands in the open, with no smaller one on the way, or the wire up to it (`warning`; up to twice, `not_checkable` says that it has not been checked): on a line that several supplies get to, what the fuses of them all let through at once, and what a regulator on it gives, each diode only one way, and wires side by side stand it between them; a wire, also of a phase, that carries more than it takes, or a motor, or a plug on the way to it; a `warning` if it is over a cautious table, or only over the most that a driver could give. What goes through a plug, a fuse or a servo of a chain is what hangs from it following the wires, though the line keeps its name past it; if wires are missing, `not_checkable` says so. What goes back by a wire of ground, also by one of a signal or of a USB, if that is its only way, back to each of the supplies that may feed it: the most that the wire may carry, with whatever else goes the other way turned off, and with what a regulator takes because of a part going with what that part takes. In series, it is that of the lowest battery that it does not hang over. If it is not known by which wires it goes back, `not_checkable` says so. What a battery gives, or a part that feeds nobody takes, against the wires of its minus: with several, only if they do not take it between them all. And what a charger gives, against what its battery takes while it charges and against the wires and what else there is on the way |
| `breaks_too_much` | a switch or an emergency stop that opens a line, also of ground, with more current than its contact breaks. If the line has the same name on both sides, its wires say what hangs from each one |
| `own_switch_in_parallel` | a contact that something goes round, so that opening it cuts nothing, and by where: of an emergency stop, or of a relay whose coil a stop opens, an error; of a switch, a `warning`. Two buttons on one signal are right, and so is the contact by which a relay holds itself, beside the button that turns it on; if it goes round what turns it off as well, that is what is said. With the stop open, each relay is where its coil leaves it: a driver, a servo or a motor that is on then, and was not, an error, or a `warning` if which side is closed at rest is only known by what its pins are called; and one that goes on when the stop cuts others, a `warning`; and a stop that cuts nothing of what moves, because it turns something else off, is an error, as if there were none; a `warning` if it gets to a signal pin of a computer, of a microcontroller or of the driver itself, such as its enable, which may stop if it answers, or if it takes from the driver another of its supplies, such as that of its logic: one whose pin does not stand what the part needs. If its part does not say which of them is that of the motor, `not_checkable` says it. Of one that goes to a power board that does not say which two pins turn it on, `not_checkable` says that what it cuts is not known. A switch of the board itself on those two pins: closed, an error; if it is not said how it is, a `warning`. And a fuse, a diode or a sensor of current that a wire goes round: it protects, stops or measures nothing, or only in part, and of a fuse, what the battery then feeds without one (`warning`); also by a diode that takes the current on when the fuse blows. A module of diodes whose own part has another way between its two pins stops nothing (`warning`). And a holder of fuses with two of its ways between the same two lines: they let through together, or one is only a screw and there is no fuse (`warning`) |
| `ground_rings` | more than one way for the ground (`info`) |
| `needed_pin_free` | a pin its part does not work without, joined to nothing, or alone on its line. The minus of the plug by which a part takes its plus, though it has another ground: all that it takes comes back by wires that are not for that. Of a board with loose pins, any of its grounds will do, unless what then goes back by other parts is too much for one of the wires on the way. A battery with its minus loose. A servo whose signal gets to no board. A battery or a regulator that feeds nobody, and a charger that gets to no battery, a `warning`. A contact with an end that goes nowhere, also past a plug or a diode, or with none joined. Half a bus: CAN, I2C or USB by one of their two lines, or SPI without its clock. And a line of a signal with one contact alone, a `warning` |
| `pin_in_two_nets`, `wire_off_its_net`, `net_not_wired` | what the lines say and what the wires do are not the same |
| `wire_off_its_contact` | a wire whose path ends over 5 mm from its contact (`warning`). And one that ends up to 5 mm from a contact of another line, and nearer to it than to its own, however near that is: it is drawn in the hole of another pole, and an error. What a part joins inside is one line, but the two sides of a fuse or of a contact are not: a wire on the wrong one goes round it. A contact that nothing is joined to is of no line, and it is said too |
| `contact_in_the_air` | a contact that is used, over 5 mm from everything that is drawn of its part: its board, what is on it and its `shapes` (`warning`). On a board, a connector whose body the page draws brings it with it. Of a part with nothing drawn, or whose `model` has no board, it is not known, and `not_checkable` says so |
| `bend_too_tight` | a wire that bends to less than 5 times its outside (`warning`) |
| `not_checkable` | what has not been checked for lack of a figure, one line for each datum whatever the parts it is missing of; and the figures used that are assumed, that are not of the maker, or that do not say whose they are (`info`) |

They are errors where it says nothing else. **A rule without its figure never says that it is right**, and `not_checked` lists what no rule looks at: the page shows it
always. What of it may burn, break or not stop comes first and has a `danger`, that says the harm in one line, in the two languages: the page has those lines in sight beside the findings, with nothing to unfold. **Nor can a rule leave something out in silence.** What has to be looked at is told from the pins, the wires and the parts, before any rule looks and whatever the
lines are written as: the voltage of each contact that is joined to something, the current of each wire of a supply or a phase, that of each part from which something hangs, and that
of each driver and each motor. A rule answers one of these by comparing two figures or by saying which one is missing, and what none has answered is in `not_checkable`. `test_sweeps.py` looks for the doors by itself: each supply pin of the library at 900 V and on its ground; one leg of the
example with each line taken out, each contact taken off, each signal taken to another line, each two contacts of one part changed over, each line written as each other thing and each figure taken away; and what comes out in silence is in a short list there, with its reason. The right designs of
`right.py` get neither an error nor a warning. `test_blind.py` has 107 designs of a review made without looking at the rules, 33 right and 74 with one fault each: each wrong one is told of its
fault, with the parts it has to name, and of nothing else; and once it is put right, of nothing. In the right ones, each plug is turned round, each wire taken to the pin beside, each wire and each ground of a
supply taken off, each contact and each thing on the way of a supply gone round by a wire, each battery changed for another one, and one more wire added: if a finding goes away, another one of that
wire has to say why. And `test_advice.py` does what each finding asks for, of all of them, and looks again: nothing may be left. A finding with new words fails there until it has its case. The window never decides by a code it does not know: it goes by `level`.

**If the rules themselves fail** on a design, by a fault of TALOS, it is opened all the same, for what draws it does not need them, and nothing looks as if it had been checked: `checked` is empty, and the only finding is
`rules_failed`, an error that says so and what to do. It is no rule, and is not in the table. The schema does not take an empty `checked` without it, and the page, with an empty `checked`, says that nothing has been checked and counts
neither errors nor warnings. `not_checked` is that of always, `wires` has those that can still be worked out, and the trace goes to the log. A stop, or a full disk, is not this: the design is not opened, as with any other step.

What is said has up to 2000 characters. A name in it is cut at 60, and of a long list the first four are said and how many more there are; `at` has them all, up to 5000.
Wires that bend too tight, that are too thin, that go to a pin off their line, and lines without all their wires come in one finding each, with the worst or the first
four. Of one rule and `level`, 200 findings at most, and one more with what the rest light up. A regulator that feeds itself does not count in what it asks for.

### How to write what a finding asks for

What a finding says is for a person, and names no field. This is where each thing goes:

| It asks to say | Of a part, or of the design | Field |
|---|---|---|
| that a diode lets the current through one way only | part | `one_way` in its `links`, with the pins from the anode to the cathode |
| which pins a contact, a fuse or a board joins, or that its grounds are joined | part | `links` |
| in which position each side of a contact is closed, and which one is so with nobody touching it | part | `position` in its `links`; `rest` is that one |
| that a pin is a ground, a supply or a way in; the voltage it gives, with its sign; the most it takes, in volts and in amperes | part | `function`, `type`, `level_v`, `max_v` and `abs_max_v`, `max_a` of that pin |
| that it cuts by itself in a short circuit, or that it does not | part | `cuts_itself`, in `electrical` |
| that it is a charger, or a regulator | part | `kind` |
| how much current a battery takes while it charges | part | `max_charge_a`, in `electrical` |
| its efficiency, or that it is linear | part | `efficiency` or `linear`, in `electrical` |
| what several plugs give between them all | part | `shared_limits` |
| the pull-ups that it has | part | `pullup_ohm`, in the `i2c` of its `electrical` |
| what this one takes, or is told to give by each phase; its number on its bus; a switch of its own, open or closed | design | `max_power_w` or `max_a`, `max_phase_a`; `can_id`, `servo_id` or `i2c_address`; the `id` of that switch: all of them in the `settings` of the component |
| that a line is a supply, a ground or a bus, and its voltage | design | `function` and `voltage_v` of the line |

### Where its figures come from

Each one with its document, its revision and its place in it. **What has none of them, or is ours, is assumed, and what is said to the person says so.**

| Figure | Where it comes from |
|---|---|
| What a wire takes in the open, over which it is an error | **Assumed**: [PowerStream](https://www.powerstream.com/Wire_Size.htm), column «Maximum amps for chassis wiring», read on 2026-12-25. A web page, with neither revision nor standard |
| What a cautious table gives it, over which it is a warning, alone or in a cable with others that carry current | NASA [EEE-INST-002](https://nepp.nasa.gov/docuploads/FFB52B88-36AE-4378-A05B2C084B5EE2CC/EEE-INST-002_add1.pdf) with its addendum 1 (April 2008), section W1, page 30 of 32, table 4A. Of 200 °C wire in vacuum with up to 70 °C around it; of 150 °C wire, 80 %; under 135 °C, such as the common one of PVC, it gives nothing. What is said to the person says it too, and so does `not_checked` |
| Up to twice what a wire stands in the open, what a fuse before it may let through without a `warning` | **Assumed**, ours: one fuse for a robot and a thinner wire to each motor is ordinary. Of 76 right designs, the one that gets nearest has 1.9 |
| How much over the voltage of its battery, full, a charger may end: 1 % | **Assumed**, ours |
| Which side of a relay is closed at rest, if its part does not say it (`rest`) | By what its pins are called: `NC` or `87a`; and of a contact with two numbers, those that end in 1 and 2, as 21 and 22, for those that end in 3 and 4, as 13 and 14, are open: [Schneider Electric, FAQ FA112430](https://www.se.com/us/en/faqs/FA112430/), 10 March 2005. That of `87a`, **assumed**. If none of these, it is not known, and `not_checkable` says so |
| A gauge between two of the table, such as 21 | That of the thinner one, and `not_checkable` says so |
| The bend, 5 times the outside | [HELUKABEL SiFF](https://docs.rs-online.com/2dd7/A700000013423595.pdf), file of 17 March 2025, page 1, «Minimum bending radius»: a silicone wire that does not move. For one that moves it asks for 12.5, and which ones move is in `not_checked` |
| How a bend is measured: `min_radius_mm` is that of the arc through a point of the path and those 2 outsides before and after it | **Assumed**, ours. It hardly depends on how many points the path is drawn with, and nothing reads tighter than one outside |
| Two terminations of 120 Ω, and 500 mm of CAN with a single one | [Documentation of moteus](https://github.com/mjbots/moteus/blob/5d9c6693123a68a71894b2b1acdaa12868313307/docs/reference/pinouts.md), commit `5d9c669`, «CAN Termination» |
| The resistance: 1.7241·10⁻⁸ Ω·m at 20 °C, and the section of its gauge | [NBS Handbook 100](https://nvlpubs.nist.gov/nistpubs/Legacy/hb/nbshandbook100.pdf), 21 February 1966, page 3, and section 2.2, page 6. A stranded wire has a little more |
| The efficiency of a regulator that says none, 85 % | **Assumed**, ours. `not_checkable` gives both figures, with it and as if it were linear |
| Up to 5 % between the voltage a line says and the one it gets; up to 5 mm between a wire and its contact, and between a contact and its part; pull-ups of 2.2 to 10 kΩ | **Assumed**, ours |
| Twice its own voltage, over which a pin that does not say what it takes is taken to be damaged | **Assumed**, ours |
| 20 °C and 65 °C around a fuse, in the open and in a closed box beside what gets hot | **Assumed**, ours |
| 3 mA and 0.4 V, what an I2C part has to be able to take, and to get the line down to: with less resistance than that between all the pull-ups, some may not be understood | NXP [UM10204](https://www.nxp.com/docs/en/user-guide/UM10204.pdf), rev. 7.0, 1 October 2021, page 43, table 10, and section 7.1, page 50. Those of the standard and fast modes |
| The pull-ups of a board go to the supply of its part | **Assumed**, ours, as it is the rule in the boards of sensors: what is said to the person says so, unless its part does |
| 5 V, which the two lines of a CAN bus never go over of themselves: CAN with CAN is not asked for its figures | **Assumed**, ours. A transceiver of 5 V gives up to 4.5 V: TI [TCAN1057A-Q1](https://www.ti.com/lit/ds/symlink/tcan1057a-q1.pdf), SLLSFM8C, October 2024, page 7, section 5.8 |
| 5 A, up to which a battery or a plug-in supply that does not say whether it cuts by itself is a question (`not_checkable`), and not told to have a fuse | **Assumed**, ours |
| How far the body of a connector on a board goes back from its mouth, 27.5 mm of an XT90, 18.5 of an XT60 and 10 of the others; and up to 5.2 mm from the board to the middle of one that lies on it | **Assumed**, ours: a little more than what the page draws |

## The library

One JSON for each part in `workers/talos_trabajadores/electronics/library/`; where each one comes from, and its licences, in its `README.md`. A figure has an
`origin`: `source` (with which one), `measured`, `assumed` (with why), `not_published` or `not_read`. The last two have no value.

**Where a figure is.** A source says its `revision` (or edition, or commit) and its `kind`: `maker`, a document of the maker of the part, or `other`, any other thing, such
as a shop. A figure, and a pin, say with `at` where in that document they are: page, table or figure. **A figure of a source that is not of the maker does not count as
published**: it can be written, and the rules use it as one that is assumed and say so. If a source does not say its `kind`, `not_checkable` says of how many figures.
In a part of a project the three may be missing; in those of the library, not.

**A source for each figure of a pin.** The `origin`, `source` and `at` of a pin are those of its name and its line, and of each of its figures that is not in its `figures_from`: there,
`level_v`, `max_v`, `abs_max_v`, `max_a`, `peak_a` and `alternates` can say where each one comes from, in the words of a figure. The rules and the page take each figure as what it says there.

**What has to be so for a figure to hold** goes in its `condition`, in the two languages: a temperature, a time, what it leaves out. Also in that of a pin, when it is not of a figure
(«kept for the memory of a HAT»), and in the `conditions` of the part, when it is of neither. The page shows it always, beside the figure. No rule reads it. `note` is another thing: how the
figure was arrived at, only in English.

**What is not a figure** says it too, in three fields that may be missing: `can_termination_from`, beside `can_termination`, with `origin`, `source`, `at` and `note` as in a
figure (`not_published` and `not_read` go with a null), and which the rules look at in the same way; `cuts_itself_from`, the same (`not_published` and `not_read` go without `cuts_itself`); and `summary_from`, the list of the `source` and `at` of what the
`summary` says, which no rule reads.

**Limits.** Each text, number and list of a part has the most it can be, the same in the schema and in the reader. Only the reader says that a direction is of length 1,
that a `source` exists, that a package has up to 2000 legs, and the rest of what one field says of another.
