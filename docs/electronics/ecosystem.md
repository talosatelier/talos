# Open source electronics ecosystem: what TALOS can use (EDA, harness, circuit, thermal)

Research of 2026-12-25. Links opened that day; the ones that refused automated readers are listed at the end.

Marks: **[run]** executed here on Ubuntu 22.04 x86_64, without root · **[src]** read in the project's source code ·
**[doc]** read in its official documentation or release page · **unverified** not confirmed.

The inputs, outputs and scripts of every [run] are not in the repository.

## Roles (do not mix them)

- **EDA / schematic** describes circuits: symbols, pins, nets, boards. It checks connections by pin type, not by voltage or current.
- **Pin data** says what each pin of a chip can do. It is data, not a program.
- **Harness documentation** draws and lists cables between connectors. It checks no electricity at all.
- **Circuit simulator** solves voltages and currents. A lumped thermal network is the same mathematics.
- **Thermal FEM** solves heat inside a solid shape. It does not know what a component is.
- None of them is a pinout viewer, and none routes a cable in 3D.

## Comparison

### What each one is

| Project | Role | Licence (SPDX, file) | Latest release | Alive? |
|---|---|---|---|---|
| [KiCad](https://gitlab.com/kicad/code/kicad) | EDA, with `kicad-cli` | GPL-3.0-or-later as a whole ([LICENSE.README](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/LICENSE.README)) | 10.0.9, 2026-12-11; 11.0.0-rc1 tagged 2026-12-15 | Yes |
| KiCad [symbols](https://gitlab.com/kicad/libraries/kicad-symbols/-/blob/master/LICENSE.md), [footprints](https://gitlab.com/kicad/libraries/kicad-footprints/-/blob/master/LICENSE.md), [3D models](https://gitlab.com/kicad/libraries/kicad-packages3D/-/blob/master/LICENSE.md) | Libraries, **not** the program | CC-BY-SA-4.0 with an exception for designs (section 5) | With KiCad | Yes |
| [kicad StepUp](https://github.com/easyw/kicadStepUpMod) | FreeCAD workbench, board ↔ mechanics | AGPL-3.0 per its README and [package.xml](https://github.com/easyw/kicadStepUpMod/blob/master/package.xml), which points to a `LICENSE` file that is **not** in the repository root | 11.09.6 in `package.xml`; no releases | Yes: 2026-09-04 |
| [WireViz](https://github.com/wireviz/WireViz) | Harness documentation | GPL-3.0; the metadata says `GPLv3`, "or later" not stated ([LICENSE](https://github.com/wireviz/WireViz/blob/master/LICENSE)) | [0.4.1](https://github.com/wireviz/WireViz/releases/tag/v0.4.1), 2024-07-13 | Slowly: last commit 2026-10-25, a CI change |
| [Fritzing](https://github.com/fritzing/fritzing-app) | Breadboard drawing, small EDA | Program GPL-3.0-or-later (metadata; [LICENSE.GPL3](https://github.com/fritzing/fritzing-app/blob/develop/LICENSE.GPL3)); parts and graphics [CC-BY-SA-3.0](https://github.com/fritzing/fritzing-parts/blob/develop/LICENSE.txt) | 1.0.8, 2026-06-06 (in the source) [src] | Yes: 2026-07-28 |
| [SKiDL](https://github.com/devbisme/skidl) | Netlists written as Python | MIT ([LICENSE](https://github.com/devbisme/skidl/blob/master/LICENSE)) | 3.1.0, 2026-12-20 | Yes |
| [ngspice](https://ngspice.sourceforge.io/) | Circuit simulator | Mostly BSD-3-Clause, with LGPL parts and one GPL-2.0-or-later table model (`COPYING`, read in the official git) | [47, 2026-08-11](https://ngspice.sourceforge.io/news.html) | Yes: 2026-12-23 |
| [CircuitJS1](https://github.com/pfalstad/circuitjs1) | Interactive simulator in the browser | GPL-2.0-or-later per its README ([COPYING.txt](https://github.com/pfalstad/circuitjs1/blob/master/COPYING.txt)); `ts/package.json` says ISC, which contradicts it | No releases; "5.0.6ts", 2026-11-22 | Yes, now in TypeScript. The [sharpie7 copy](https://github.com/sharpie7/circuitjs1) stopped in 2022 |
| [Elmer FEM](https://github.com/ElmerCSC/elmerfem) | FEM, heat included | Solver library LGPL-2.1-or-later, ElmerGrid, ElmerGUI and most modules GPL ([policy](https://github.com/ElmerCSC/elmerfem/blob/devel/license_texts/ElmerLicensePolicy.md)); the heat module's header says LGPL-2.1-or-later [src] | [26.2.1](https://github.com/ElmerCSC/elmerfem/releases/tag/release-26.2.1), 2026-04-29 | Yes |
| [CalculiX](https://github.com/Dhondtguido/CalculiX) | FEM, heat included | GPL-2.0-only by its source header ([LICENSE](https://github.com/Dhondtguido/CalculiX/blob/master/LICENSE)); conda-forge labels it "or later" | 2.24, 2026-11-25 | Yes |

**Not open source, reference only:**

- **Wokwi.** The [CLI](https://github.com/wokwi/wokwi-cli) is MIT, but it needs an account token and the simulation
  [runs in their cloud](https://docs.wokwi.com/wokwi-ci/getting-started). [Offline use needs the Pro plan](https://docs.wokwi.com/vscode/offline-mode).
- **Schematik.io.** Commercial web product of Schematik B.V., "all rights reserved"; no source licence found on its site
  ([terms](https://www.schematik.io/terms), 2026-12-17). Its visual language is a reference; its images and data are not ours to copy.

### How each one could be used

| Project | OS | API / CLI | Ubuntu 22.04 / 24.04 without root | For TALOS |
|---|---|---|---|---|
| KiCad | Linux, macOS, Windows | [`kicad-cli`](https://docs.kicad.org/10.0/en/cli/cli.html): netlist, ERC, BOM, STEP, GLB; Python module `pcbnew` | **Yes, on 22.04** [run]: [official AppImage](https://www.kicad.org/download/linux/), "lite" 310 MB, "full" 482 MB with 3D models. It carries its own glibc. 24.04 not tried. `apt` is old: 6.0.2 and 7.0.11. The PPA needs root; Flathub needs Flatpak | **Integrate as external program**, optional |
| kicad StepUp | Where FreeCAD runs | GUI workbench | Inside FreeCAD's AppImage, not tried | **Not now**: `kicad-cli pcb export` already does what we need |
| WireViz | Python | `wireviz -f ghpst file.yml` | `pip install wireviz` in a venv, 44 MB [run]. Not in the 22.04 archive; 24.04 not checked | **Integrate as external program** |
| Fritzing | Linux, macOS, Windows | A few conversion flags (`-svg`, `-gerber`, `-kicad`) [src] | `apt` 0.9.6 on 22.04. Official downloads page answers 403 | **Reference only** (look of the wires) |
| SKiDL | Python | Python; `netlist_to_skidl` | `pip install skidl`, 204 MB with numpy [run] | **Reference only**; useful as a second reader in our tests |
| ngspice | Linux, macOS, Windows | `ngspice -b file.cir`, shared library | micromamba + conda-forge, version 41 [run]; `apt` 36 and 42 | **Export to it**; oracle in our thermal tests |
| CircuitJS1 | Browser | URL parameters and a JavaScript interface inside an iframe [doc] | Would have to be built and served; not tried | **Not now** |
| Elmer FEM | Linux, macOS, Windows | `ElmerGrid`, `ElmerSolver case.sif` | Not in the archive nor in conda-forge. Official PPA packages **unpacked, not installed**, plus 8 library packages, work [run]; MPI and other libraries were already on this computer | **Not now**; export later |
| CalculiX | Linux, macOS, Windows | `ccx -i file` | micromamba + conda-forge, 2.24 [run]; `apt` 2.17 and 2.21 | **Export to it** (V2, optional FEM) |

### Licence consequence for our MIT code

- **GPL / AGPL** (KiCad, WireViz, Fritzing, CircuitJS1, Elmer's tools, CalculiX, StepUp): separate process only. That includes Python:
  `import wireviz` or `import pcbnew` in a worker would be linking, so only their command lines are allowed.
- **CircuitJS1 in our window** would mean distributing GPL code next to ours. Legal reading: unverified, and we do not need it.
- **MIT / BSD** (SKiDL, ST pin data, `@viz-js/viz`): can be used and shipped, keeping the notice.
- WireViz's HTML output contains its own GPL template. Whether that matters for the user's document: unverified. SVG and TSV avoid the question.

## 1. WireViz, executed

Sample [run]: XT60 battery → inline fuse → board, plus a bus of three CAN nodes with 4-pin JST-GH. 1.8 s, exit 0.

```
python3 -m venv venv && ./venv/bin/pip install wireviz
./venv/bin/wireviz -f ghpst -o out harness.yml    # .gv .html .png .svg .bom.tsv
```

**Graphviz.** `h`, `p` and `s` need the `dot` executable: without it, exit 1 and a leftover `.tmp` file [run]. `g` and `t` **do not** [run]. So there are two ways without root:

1. **Recommended:** `wireviz -f gt`, then draw the `.gv` in our window with `@viz-js/viz` 3.32.0 ([MIT](https://github.com/mdaines/viz-js/blob/v3/LICENSE))
   or `@hpcc-js/wasm-graphviz` 1.32.1 ([Apache-2.0](https://github.com/hpcc-systems/hpcc-js-wasm/blob/trunk/LICENSE)). Both contain Graphviz
   ([EPL-2.0](https://graphviz.org/license/)) as WebAssembly, so its notice must be kept. About 200 ms, same number of drawn paths as with `dot`, slightly different size [run in Node, not in Electron].
2. micromamba with `graphviz` from conda-forge [installed, `dot` present].

### The YAML our exporter must write

Read in [syntax.md](https://github.com/wireviz/WireViz/blob/v0.4.1/docs/syntax.md) and in the data classes of 0.4.1 [src]:

```yaml
connectors:
  CTRL_CAN:
    type: JST-GH
    subtype: female, 4 pin
    manufacturer: JST              # also: mpn, supplier, spn, pn
    pinlabels: ["5V", "CAN_H", "CAN_L", "GND"]   # or pincount / pins; one of them is required
    pincolors: [RD, YE, GN, BK]    # optional
    additional_components:         # type is required; qty defaults to 1
      - {type: Crimp contact, qty: 1, qty_multiplier: populated}   # pincount | populated | unpopulated
cables:
  W_CAN1:                          # one cable = one BOM line
    type: Twisted pair + power
    gauge: 26 AWG                  # number alone = mm2; show_equiv: true prints both
    length: 420 mm                 # number alone = METRES
    wirecount: 4                   # optional if colors is given
    colors: [RD, YE, GN, BK]       # or color_code: DIN | IEC | BW | TEL | TELALT | T568A | T568B
    wirelabels: ["5V", "CAN_H", "CAN_L", "GND"]
    shield: true                   # or a colour; connected as wire "s"
    notes: CAN_H and CAN_L twisted together
  W_BAT:
    category: bundle               # loose wires: one BOM line per wire, dashed outline
    gauge: 14 AWG
    length: 180 mm
    colors: [RD, BK]
connections:                       # alternate connector, cable, connector
  - [{CTRL_CAN: [1, 2, 3, 4]}, {W_CAN1: [1, 2, 3, 4]}, {NODE1_IN: [1, 2, 3, 4]}]
  - [{CTRL_CAN: ["GND"]}, {W_CAN1: [s]}]
```

Optional top-level sections: `metadata`, `options`, `additional_bom_items`, `tweak`. Colours are two capital letters
(`BK WH GY PK RD OG YE OL GN TQ LB BU VT BN BG IV SL CU SN SR GD`), joined for striped wires (`GNYE`), or `"#rrggbb"`.
For cables, `qty_multiplier` is `wirecount`, `terminations`, `length` or `total_length`.

### Traps found [run]

| What we write | What happens |
|---|---|
| Any key it does not know (`voltage: 24`) | `TypeError`, exit 1. Voltage and net names must go in `notes` or `wirelabels` |
| **The same wire connected twice** | **Exit 0, no warning.** WireViz checks nothing electrical: the check is ours |
| Unknown colour | Exit 0, a line of text, and the wire is drawn white |
| Connector in no connection | Exit 0, a warning, and it is not drawn |
| A dot in a name (`knee.left`) | Read as "template.instance", exit 1. Set `options: template_separator` or avoid dots |
| `[NO, ON]` without quotes | YAML turns them into booleans, exit 1. Always quote strings |
| `&` or `<GND>` in a label | Graphviz fails, exit 1. Escape as `&amp;`, `&lt;` |
| `420 mm` and `0.31 m` in the same harness | Two BOM lines, not added up. Use one unit |
| ROS or another `PYTHONPATH` in the user's shell | Foreign packages leak into the venv. Launch with `PYTHONPATH` removed |

**There is no field for a twisted pair** [src]: only text. Bend radius, cut allowance and cable weight do not exist either.

## 2. KiCad without root, executed

`kicad-cli` 10.0.9 works from the AppImage directly and also unpacked (`--appimage-extract`, then `AppDir/AppRun kicad-cli …`), which needs no FUSE but takes 1.7 GB [run].

```
kicad-cli sch export netlist -o out.net design.kicad_sch
kicad-cli sch erc --severity-all --format json --exit-code-violations -o erc.json design.kicad_sch
kicad-cli pcb export glb -o board.glb board.kicad_pcb        # also: step
```

- Three of KiCad's own demos gave netlist and ERC (netlist: 1 to 6 s and 240 MB of memory) [run].
- **The exit code is 0 even with violations** unless `--exit-code-violations` is given; then it is 5 [run].
- `pcb export glb` gives a file for three.js whose **nodes are named with the reference designators** (`J7`, `U2`…), so a component can be clicked.
  Models that are missing are left out, with a line in the output ("Could not add 3D model for D4"): with "lite", only the parts with their own model appeared [run].
- `kicad-cli` cannot read a netlist: it only writes them. ERC needs a `.kicad_sch`.
- Set `KICAD_CONFIG_HOME` to a folder of ours, or it writes into the user's KiCad settings.

### The netlist format

S-expression, `(export (version "E") (design …) (components …) (libparts …) (nets …))`. What KiCad writes is in
[netlist_exporter_xml.cpp](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/eeschema/netlist_exporters/netlist_exporter_xml.cpp), what it reads in
[kicad_netlist_reader.cpp](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/pcbnew/netlist_reader/kicad_netlist_reader.cpp). Minimal form, with one of each:

```lisp
(export (version "E")
  (design (source "talos-sample") (date "2026-12-25T00:00:00") (tool "TALOS"))
  (components
    (comp (ref "A1") (value "Controller")
      (footprint "Connector_JST:JST_GH_SM04B-GHS-TB_1x04-1MP_P1.25mm_Horizontal")
      (libsource (lib "talos") (part "controller") (description "Main board"))
      (tstamps "33333333-3333-4333-8333-333333333333")))
  (libparts
    (libpart (lib "talos") (part "controller")
      (pins (pin (num "1") (name "VIN") (type "power_in")))))
  (nets
    (net (code "1") (name "VBAT_F") (class "Power")
      (node (ref "A1") (pin "1") (pinfunction "VIN") (pintype "power_in")))))
```

Checked with KiCad's real importer (PCB editor on a private virtual display) and with SKiDL [run]:

- Our netlist (4 components, 5 nets) loads, and the saved board has the right net on the 8 pads of the 3 components that have a footprint.
- **A component without a footprint cannot be added** ("no footprint assigned"). A whole board (controller, driver) has none: map it to its connectors, or say so in the export.
- **`code` must be a number from 1 up.** With `N1`, `N2`… every net is lost and the importer gives no error about it: only "Disconnect A1 pin 3".
- `design` and `libraries` are skipped when reading, and `version` is read but not used [src].
- `netlist_to_skidl` read the same file without footprints, exit 0.
- KiCad 10 writes `pinfunction` as `CANH_3` (name plus number) and adds `+no_connect` to some `pintype`: strip both when importing.
- SKiDL's own netlist differs from KiCad's: `(version "D")`, no `libparts`, and types such as `BIDIRECTIONAL` and `POWER-IN`.

**A second way, better for checking:** a 60-line script of ours wrote a `.kicad_sch` with one box per board and one global label per pin. KiCad
opened it, ran ERC and gave back exactly our 7 nets [run]. That gives an independent ERC and a file the user can open.

## 3. KiCad's connection rules

These are facts about what KiCad does, to design our own table. No code is copied. Source:
[types](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/common/pin_type.h),
[pair table](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/eeschema/erc/erc_settings.cpp),
[driver rules](https://gitlab.com/kicad/code/kicad/-/blob/10.0.9/eeschema/erc/erc.cpp).

Twelve types, by their file names: `input`, `output`, `bidirectional`, `tri_state`, `passive`, `free` (not connected inside), `unspecified`,
`power_in`, `power_out`, `open_collector`, `open_emitter`, `no_connect`.

| Pair | Result |
|---|---|
| `output` with `output`, `power_out`, `open_collector` or `open_emitter` | **Error** |
| `power_out` with `power_out`, `tri_state`, `open_collector` or `open_emitter` | **Error** |
| `tri_state` with `output`, `power_in`, `open_collector` or `open_emitter` | Warning |
| `bidirectional` with `power_out` or `open_emitter` | Warning |
| `unspecified` with anything except `free` | Warning |
| `no_connect` with anything | Error in the table; in practice another rule answers, with a **warning** |
| Any other pair | Accepted |

And two rules per net, not per pair:

- A net with an `input` needs a driver: `output`, `power_out`, `passive`, `tri_state` or `bidirectional`. If not, `pin_not_driven`, error.
- A net with a `power_in` needs a `power_out`, **and nothing else counts**. If not, `power_pin_not_driven`, error.

All 78 pairs were generated and passed through `kicad-cli sch erc` [run]: 66 match the source table; the other 12 are the `no_connect` ones, reported as `no_connect_connected`.

### What it caught and what it did not [run]

| Sample | KiCad says |
|---|---|
| Correct robot: battery → fuse → controller and driver | **False error**: `power_pin_not_driven` after the fuse, because a fuse is `passive` and cuts the supply |
| TX wired to TX | Error `pin_to_pin` on the two TX, and `pin_not_driven` on the net left with two RX |
| Driver without GND | Error `pin_not_connected` |

So the pair table is a good base for ours, with two changes: **the supply must pass through fuses, switches, connectors and e-stops**, and everything the
project asks for beyond pin types is ours to write. KiCad's rule list has nothing on voltage levels, repeated I2C addresses, missing pull-ups,
CAN termination, repeated CS or current limits [src].

## 4. Pin data for the STM32G474RET6

| Source | Licence | Alternate functions with number | Verdict |
|---|---|---|---|
| [STM32_open_pin_data](https://github.com/STMicroelectronics/STM32_open_pin_data) (ST) | **BSD-3-Clause** ([LICENSE](https://github.com/STMicroelectronics/STM32_open_pin_data/blob/master/LICENSE)) | **Yes** (XML) | **Use this one** |
| [modm-devices](https://github.com/modm-io/modm-devices) | MPL-2.0 ([LICENSE](https://github.com/modm-io/modm-devices/blob/develop/LICENSE)) | Yes (XML) | Cross-check only |
| KiCad symbol `STM32G474RETx` | CC-BY-SA-4.0 with exception | Names, no number | Cross-check only: copying it into TALOS would be redistributing the library |

No open standard for pinouts in JSON or CSV was found among these. Ours can be produced from ST's two files, `mcu/STM32G474R(B-C-E)Tx.xml` and
`mcu/IP/GPIO-STM32G47x_gpio_v1_0_Modes.xml`.

Extracted here with a 50-line script [run], commit `45c0459`: **64 pins, 600 signals, 388 with their AF number**. The other 212 are analogue or system
functions, which have none. Names and numbers match KiCad's symbol in 64 of 64 pins; 379 of 388 AF match modm by name and number, and the other 9 (SWD, IR_OUT, CRS_SYNC, I2S_CKIN) are there with the same number under another name, read by eye.
Example: `PA8`, pin 42, `TIM1_CH1` = AF6. `PB6` = `FDCAN2_TX` AF9 and `PB9` = `FDCAN1_TX` AF9, so both can carry CAN.

Conditions: keep ST's copyright notice and the BSD text next to the derived file, and do not use ST's name to promote TALOS. modm's README forbids
publishing raw data taken from CubeMX: that is about CubeMX itself, not about this repository, which ST publishes under BSD.

**5 V tolerance is in none of the three** [run]. It is in the "I/O structure" column of the [datasheet](https://www.st.com/resource/en/datasheet/stm32g474re.pdf)
(DS12288 Rev 6): `FT` means 5 V tolerant, `TT` means 3.6 V. It must be entered by hand, with its source. Until then, mark it as not read, never as tolerant.

## 5. KiCad libraries and 3D models: a licence apart

[Its own explanation](https://www.kicad.org/libraries/license/) says two things:

- **Using them in a design** asks for nothing: the exception covers the design and the files generated from it.
- **Redistributing them as a collection**, even modified or in part, does not get the exception: CC-BY-SA-4.0 with attribution.

For TALOS: no KiCad symbol, footprint or 3D model goes into the repository. The user's own KiCad provides them, or we draw a plain shape. A GLB of
**the user's board** is a generated file and is covered. Whether TALOS shipping one single model counts as "a collection": unverified, so avoid it.

## 6. Circuit and thermal solvers, executed

Each one against a case with a known answer [run]:

| Program | Case | Result | Expected |
|---|---|---|---|
| ngspice 41 | Junction, case and box, 4.2 W, as a circuit (1 V = 1 K, 1 A = 1 W), after 600 s / 6000 s | 96.74 / 132.07 °C | 96.74 / 132.07 (own integrator); 132.10 steady, exact |
| CalculiX 2.24 | Bar 100 × 10 × 10 mm, k = 200, 10 W at one end, 25 °C at the other | 75.0 °C | 75, exact |
| Elmer (package of 2026-12-04, reports 26.2) | Same bar in 2D | 75.0 °C | 75, exact |

These cases show that the programs run and that the units are right. **They do not validate any temperature of a real board.**

- The RC model of the thermal view needs none of them: it is a few lines in our Python worker. ngspice is a good independent check in our tests.
- For the optional FEM, CalculiX is easier to install than Elmer, and Elmer has no package outside its PPA.
- KiCad's AppImage already carries `libngspice`.

## Recommended stack for Ubuntu

1. **Our own neutral model** (JSON) for components, pins, nets, cables and heat. Nothing below is needed to open the Electronics section.
2. **Pin data:** ST's open pin data, converted by a script, with its notice. 5 V tolerance by hand from the datasheet.
3. **ERC: ours**, starting from the pair table in section 3, with supply passing through fuses and switches, plus voltage, I2C, SPI, CAN and current rules.
4. **Harness:** we write the YAML and run `wireviz -f gt` in its own venv as a separate process. The drawing is made in the window with WebAssembly Graphviz. The user installs no Graphviz.
5. **KiCad export:** netlist (`version "E"`) always, without KiCad. If the user has KiCad 10, also a `.kicad_sch`, its ERC as a second opinion, and boards imported as GLB or STEP.
6. **Thermal:** RC network in our worker, compared with ngspice in the tests. FEM later, by writing a CalculiX file.
7. **Installing optional programs without root:** AppImage for KiCad; micromamba with conda-forge for ngspice, CalculiX and Graphviz (442 MB the three).

**Do not depend on:**

- **KiCad from `apt`**: 6.0.2 on 22.04 and 7.0.11 on 24.04. Pin the major version too: 11 is in release candidate.
- **WireViz as a check**: it accepts a wire connected twice.
- **`kicad-cli` exit code** without `--exit-code-violations`.
- **SKiDL to write the netlist**: it gives version D and other type names. Ours is about 40 lines.
- **Fritzing, CircuitJS1 or StepUp** in the first version.
- **Wokwi or Schematik.io** for anything but looking at them.

## What we did not check

- **Ubuntu 24.04:** everything marked [run] was run on 22.04 only.
- KiCad: the "full" AppImage, Flatpak, PPA, and 11.0.0-rc1. Our netlist was imported with 3 small components, not with a real robot.
- WebAssembly Graphviz inside Electron, and with a harness of 40 wires or more. WireViz with images and with autogenerated parts.
- WireViz: whether there is active work outside `master`. Part numbers in the sample are illustrative.
- kicad StepUp, Fritzing and CircuitJS1 were not run. Read only: README, licence and part of the source.
- `fritzing.org` answers 403 to automated readers, so its download price, packages and the date of 1.0.8 come from the source or are unknown.
- ngspice's news page was read once and later answered 403 to `curl`. Its Launchpad equivalent for Elmer answers 403; the package list was read from the PPA's own index.
- ngspice 47 (41 was run), its shared library, and any electronic circuit: only the thermal network was tried.
- Elmer and CalculiX: transient heat, convection, radiation, several materials, and meshing a real box.
- Correctness of ST's data against the datasheet: only compared with KiCad and modm, which may share the same origin.
- Legal reading of: GPL programs launched by TALOS or installed by it, WireViz's HTML output, EPL-2.0 WebAssembly inside the app, and one single KiCad model.
- Schematik.io: whether its terms limit imitating its look; they say nothing about it. Not a legal opinion.

## Official links (accessed 2026-12-25)

- KiCad: [AppImage](https://www.kicad.org/download/linux/) · [other Linux packages](https://www.kicad.org/download/linux-distros/) · [CLI manual](https://docs.kicad.org/10.0/en/cli/cli.html) · [ERC report schema](https://schemas.kicad.org/erc.v1.json)
- WireViz: [syntax](https://github.com/wireviz/WireViz/blob/v0.4.1/docs/syntax.md) · [PyPI](https://pypi.org/project/wireviz/)
- conda-forge: [ngspice](https://anaconda.org/conda-forge/ngspice) · [CalculiX](https://anaconda.org/conda-forge/calculix)
- Elmer: [PPA](https://launchpad.net/~elmer-csc-ubuntu/+archive/ubuntu/elmer-csc-ppa) (403 to automated readers)
