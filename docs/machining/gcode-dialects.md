# G-code dialects: what each controller accepts

Checked on 2026-12-23. This is the contract of our post-processors: one neutral list of moves in, one file per
controller out. The same facts, for the linter, are in `workers/talos_trabajadores/machining/data/dialects.json`.

**How it was checked.** `[src]` = read in the source at the linked line. `[run]` = executed: the line was sent to the
real parser. `[doc]` = official documentation. What has none of the three is in [Not verified](#not-verified).

| Dialect id | Read | Executed |
|---|---|---|
| `grbl` | gnea/grbl `bfb67f0c` (1.1h) | the same sources built for a PC, in check mode (`$C`) |
| `grblhal` | grblHAL/core `bf39ad25` (build 20261215) | grblHAL/Simulator `e95f5c09`, whose core has the same `gcode.c` |
| `fluidnc` | bdring/FluidNC `5ab6bc50` | its PC build, with `GCode.cpp` and `Protocol.cpp` unmodified |
| `linuxcnc` | LinuxCNC v2.9.10 | the stand-alone interpreter `rs274` of 2.9.9 (the parser files are the same; `interp_convert.cc` differs only in the parameters that report tool offsets) |
| CAMotics (reader) | tag v1.2.0 and master `e84665f2` | `camsim` and `gcodetool` 1.2.0 |

No real machine, spindle or probe was used.

## Twelve facts that decide the design

1. **grbl 1.1 rejects M6** with error 20, also in `T1 M6` [run]. T alone is accepted and only remembered ([gcode.c 936-939](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/gcode.c#L936-L939)).
2. **FluidNC without `atc` or `m6_macro` answers `ok` to M6 and keeps going**, with no stop [run] ([Spindle.cpp 134-154](https://github.com/bdring/FluidNC/blob/5ab6bc50d6c12f7bdd3d048c29f0f6331ff5e926/FluidNC/src/Spindles/Spindle.cpp#L134-L154)).
3. **grblHAL stops at M6 by default (`$341=0`) but leaves the spindle and the coolant on** [run]. `$341=1` and `2` give error 46 without homing [run]; `$341=4` ignores M6 with no stop [run].
4. **gSender's default is to ignore M6**: it comments the word out and the job goes on cutting with the old tool ([index.ts 87](https://github.com/Sienci-Labs/gsender/blob/cba05a910392866a3125549f1a50e0810bcadf20/src/app/src/store/defaultState/index.ts#L87), [GrblController.js 568-625](https://github.com/Sienci-Labs/gsender/blob/cba05a910392866a3125549f1a50e0810bcadf20/src/server/controllers/Grbl/GrblController.js#L568-L625)) [src]. It also **drops M0 in the first ten lines** ([GrblController.js 524-542](https://github.com/Sienci-Labs/gsender/blob/cba05a910392866a3125549f1a50e0810bcadf20/src/server/controllers/Grbl/GrblController.js#L524-L542)) [src].
5. **UGS and OpenBuilds CONTROL look for M6 inside comments too.** `(drill 5.0 for M6 thread)` is a tool change for both [src; their patterns were run on that text].
6. **UGS removes every M30** before sending ([grbl.json 22-24](https://github.com/winder/Universal-G-Code-Sender/blob/abb28a0a83f6a7401f29e9949ae4dce42a9c9553/ugs-core/src/resources/firmware_config/grbl.json#L22-L24)) [src]. M5 and M9 must be written out.
7. **CAMotics 1.2 skips G83, G73, G76 and G84 and still exits with code 0** [run]: the holes are missing and only a warning says so. We expand every cycle.
8. **After G80, `G10 L20` is error 31** in grbl and FluidNC [run]. We do not write G80 for them.
9. **In FluidNC, `M8 G0 X1.1` switches the coolant off** [run] ([GCode.cpp 1949-1955](https://github.com/bdring/FluidNC/blob/5ab6bc50d6c12f7bdd3d048c29f0f6331ff5e926/FluidNC/src/GCode.cpp#L1949-L1955)). M7 and M8 go alone in their block.
10. **`!` in a comment can stop the machine, and an accented letter can switch the coolant on** [run, FluidNC and grblHAL]. Comments are plain ASCII.
11. **LinuxCNC refuses G53 in G91**, an unknown tool number in M6, and a file with no M2, M30 or `%` pair [run].
12. **G4 P is in seconds in the four** [src, all four].

## Words accepted

Default builds. "Error 20" is grbl's "unsupported command"; in LinuxCNC an error means that the program does not load.

| | grbl 1.1h | grblHAL | FluidNC | LinuxCNC 2.9 |
|---|---|---|---|---|
| Source | [gcode.c 142-290](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/gcode.c#L142-L290) | [gcode.c 1591-1990](https://github.com/grblHAL/core/blob/bf39ad25b71159b59b8ad602e3c36f0767b57b48/gcode.c#L1591-L1990) | [GCode.cpp 538-930](https://github.com/bdring/FluidNC/blob/5ab6bc50d6c12f7bdd3d048c29f0f6331ff5e926/FluidNC/src/GCode.cpp#L538-L930) | [interp_array.cc 81-177](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/src/emc/rs274ngc/interp_array.cc#L81-L177) |
| G0 G1 G2 G3 G4 | yes | yes | yes | yes |
| G10 | L2, L20 | L2, L20 | L2, L20 | L0 L1 L2 L10 L11 L20 |
| G17 G18 G19, G20 G21, G90 G91 | yes | yes | yes | yes |
| G91.1 / G90.1 | yes / error | yes / error | yes / error | yes / yes |
| G38.2 to G38.5 | yes | yes | with a probe pin | yes |
| G40 / G41 G42 | yes / error | yes / compiled out | yes / error | yes / yes |
| G43 H / G43.1 / G49 | error / Z only / yes | with a tool table / yes / yes | error / Z only / yes | yes / yes / yes |
| G53 | with G0, G1 | with G0, G1 | with G0, G1 | with G0, G1 **in the same block or already active**, and only in G90 |
| G54 to G59 / G59.1 to G59.3 | yes / error 23 | yes / yes | yes / yes | yes / yes |
| G61 / G64 | yes / error | yes / compiled out | yes / error | yes / yes |
| G73 G81 G82 G83, G98 G99 | error | yes | error | yes |
| G33.1, G84, G76, G95 | error | with a synchronised spindle | error | with a spindle encoder |
| G93 / G94 | yes / yes | yes / yes | yes / yes | yes / yes |
| G96 G97 | error | lathe mode only | error | yes |
| M0 / M1 | pause / **ignored** | pause / optional stop | pause / **ignored** | pause / optional stop |
| M2 M30, M3 M5 | yes | yes | yes | yes |
| M4 | yes | yes | reversible spindle or laser, else error 20 | yes |
| M6 | **error 20** | pauses, see [M6 and T](#m6-and-t) | **no stop** unless configured | yes |
| M7 / M8 / M9 | error 20 (needs `ENABLE_M7`, [config.h 169](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/config.h#L169)) / yes / yes | yes / yes / yes | silent if the pin is not configured | yes |
| M48 M49 M50 M51 M53 | error 20 | yes | error 20 | yes |
| M52, M60 | error 20 | M52: error 20 | error 20 | yes |

### Syntax

| | grbl 1.1h | grblHAL | FluidNC | LinuxCNC 2.9 |
|---|---|---|---|---|
| Longest line | 79, spaces and comments not counted ([protocol.h 32](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/protocol.h#L32)) [run] | 255 raw [run] ([protocol.h 36](https://github.com/grblHAL/core/blob/bf39ad25b71159b59b8ad602e3c36f0767b57b48/protocol.h#L36)) | 127 raw [run: 126 passes, 129 fails] | 253 raw [run: 248 passes, 256 fails] |
| Error if longer | 11 | 11 | 14 | "Command too long" |
| `( )` | yes | yes | yes | yes |
| Nested `( ( ) )` | error 2 | error 93 | error 2; the text after the first `)` **is executed** | error |
| Unclosed `(` | accepted | error 93 | accepted | error |
| `;` | yes | yes | yes, **also inside `( )`**, where it cuts the rest of the line | yes |
| `%` line | error 1 | accepted | accepted | first and last line only |
| `/` block delete | the slash is dropped and **the block runs** | only if enabled | error 1 | only if enabled |
| N | up to 10000000 | yes | up to 10000000 | yes |
| Digits per number | 8 ([nuts_bolts.c 25-61](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/nuts_bolts.c#L25-L61)) | 9 | 8 ([Parameters.cpp 484](https://github.com/bdring/FluidNC/blob/5ab6bc50d6c12f7bdd3d048c29f0f6331ff5e926/FluidNC/src/Parameters.cpp#L484)) | no limit found |
| `X1e2`, `X1,5` | error | error | not run | error |
| Realtime bytes inside comments | `! ~ ?` and 0x80 to 0xFF act ([serial.c 143-198](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/serial.c#L143-L198)) [src] | `!` acts; `à` turned the coolant on, `Ä` opened the safety door [run] | `!` acts [run] | none: the file is read from disk |

Letters are not case-sensitive and spaces do not count. The order of the words in a block does not matter: each
controller has a fixed order of execution, dwell before motion and program end last. Two words of one modal group are
an error in all four (error 21 in the grbl family); a repeated letter is error 25, and an unused word error 36 [run].
In LinuxCNC `(MSG,text)` and `(DEBUG,text)` show text; FluidNC logs a comment with `MSG`.

### Arcs

| | grbl, grblHAL, FluidNC | LinuxCNC |
|---|---|---|
| Rule (Δr = end radius − start radius) | error 33 if Δr > 0.005 mm **and** (Δr > 0.5 mm **or** Δr > 0.001·r) ([gcode.c 798-806](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/gcode.c#L798-L806), [gcode.c 3864-3876](https://github.com/grblHAL/core/blob/bf39ad25b71159b59b8ad602e3c36f0767b57b48/gcode.c#L3864-L3876), [GCode.cpp 1716-1724](https://github.com/bdring/FluidNC/blob/5ab6bc50d6c12f7bdd3d048c29f0f6331ff5e926/FluidNC/src/GCode.cpp#L1716-L1724)) | error if Δr > 100·tol **or** (Δr > 0.001·r **and** Δr > tol) ([interp_arc.cc 292-300](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/src/emc/rs274ngc/interp_arc.cc#L292-L300)) |
| Executed | r = 5: 0.0048 passes, 0.006 fails. r = 500: 0.4 passes, 0.52 fails | r = 5: 0.0282 passes, 0.0284 fails |
| Tolerance | fixed | tol = 0.0283 mm in the code ([interp_internal.hh 82-83](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/src/emc/rs274ngc/interp_internal.hh#L82-L83)). **The manual says 0.00127 mm** ([ini-config.adoc 519-520](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/config/ini-config.adoc#L519-L520)). The INI file can lower it to 0.001 |
| R format | no tolerance: a radius of 4.9999 for a chord of 10 is error 34 | 4.9999 is accepted |
| Full circle | IJK only; with R, error 33 | IJK |
| No X or Y word | error 26 (grbl, FluidNC) | accepted |
| Helix | yes | yes |
| P turns | grbl: error 36. grblHAL, FluidNC: yes | yes |
| Centre | incremental only | G91.1 (default) or G90.1 |

What we write: I and J always, never R; both X and Y always; 3 decimals. Rounding exact arcs to 3 decimals gives
Δr ≤ 0.0028 mm (0.0025 in two million random arcs), under every default limit. The linter rejects Δr > 0.003 mm.
An arc whose ends round to the same point becomes a **full circle**
([motion_control.c 98-103](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/motion_control.c#L98-L103)): drop it or write a G1.

### Motion, offsets and the end of the program

- **G28 and G30.** They move through the given point and then to a stored *machine* position. The grbl family does not
  check that the machine was homed; the stored default is 0,0,0, so without homing it is a rapid to wherever the
  machine was switched on ([gcode.c 608-620](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/gcode.c#L608-L620)). We never write them.
- **G53 without homing** has the same problem. With homing, grbl's Z after homing is *minus the pull-off*, not 0
  ([limits.c 380-382](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/limits.c#L380-L382)). So the machine's safe Z is a number the user measures, not `G53 G0 Z0`.
- **G10 L2/L20, G28.1 and G30.1 write the EEPROM** in grbl and must not be streamed by character counting
  ([interface.md 65-71](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/doc/markdown/interface.md#L65-L71)). They do not go in cutting files.
- **Soft limits** need homing in the grbl family. LinuxCNC refuses to run a program before homing unless the INI
  file has `NO_FORCE_HOMING` ([ini-config.adoc 869-876](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/config/ini-config.adoc#L869-L876)).
- **Spindle delay.** grbl has none. grblHAL's `$394` and FluidNC's `spinup_ms` are 0 by default. LinuxCNC waits only if
  `spindle.N.at-speed` is wired. We always write `S… M3` and then `G4 P…`.
- **Laser mode.** `$32` must be 0 for milling: with 1, M3 and M4 do not wait ([laser_mode.md 19](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/doc/markdown/laser_mode.md#L19)).
- **M0** holds with the spindle and the coolant on ([gcode.c 1080-1090](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/gcode.c#L1080-L1090); run in grblHAL). grbl accepts jogging only
  in Idle or Jog ([system.c 130-134](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/system.c#L130-L134)), so nobody can re-zero Z inside an M0: **M0 is not a tool change in grbl.**
- **G61/G64.** The grbl family has no G64. In LinuxCNC we write `G64 P0.010`: without P it rounds corners as much as
  it needs to keep speed ([g-code.adoc 1722-1768](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gcode/g-code.adoc#L1722-L1768)).
- **M2 and M30** set G1, G17, G54, G90, G94, M5 and M9 in all four [run; LinuxCNC src and
  [m-code.adoc 59-88](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gcode/m-code.adoc#L59-L88)]. They do **not** reset G20/G21, nor the tool length offset. grbl does not
  clear G92 either. Every file starts by setting its own state.

## M6 and T

| | What happens |
|---|---|
| grbl 1.1h | Error 20. The sender must catch M6 before |
| grblHAL `$341=0` (default) | State `Tool`, waits for cycle start. Spindle and coolant stay on; no offset is applied. The same tool number does not stop [run]. The [project wiki](https://github.com/grblHAL/core/wiki/Manual,-semi-automatic-and-automatic-tool-change) calls it fully manual |
| grblHAL `$341=1, 2, 3` | Stops spindle and coolant, goes to Z home, probes with `$TPW`. Needs homing ([tool_change.c 426-546](https://github.com/grblHAL/core/blob/bf39ad25b71159b59b8ad602e3c36f0767b57b48/tool_change.c#L426-L546)) |
| grblHAL `$341=4` | M6 is ignored [run] |
| FluidNC | Runs the `atc` or the `m6_macro` of the spindle. With neither: `ok` and goes on [run] |
| LinuxCNC | Stops the spindle, **not the coolant**, and does not apply the length: `G43 H…` goes after ([m-code.adoc 150-196](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gcode/m-code.adoc#L150-L196)). T must be in the tool table [run]. Without a changer, the `hal_manualtoolchange` component shows a window and waits ([axis.adoc 703-728](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gui/axis.adoc#L703-L728)) |

### Senders [src]

| | M6 | M0 | Other effects |
|---|---|---|---|
| gSender | Options Ignore, Pause, Standard, Flexible, Fixed Tool Sensor, Code, and a pass-through ([SettingsMenu.ts 1900-1923](https://github.com/Sienci-Labs/gsender/blob/cba05a910392866a3125549f1a50e0810bcadf20/src/app/src/features/Config/assets/SettingsMenu.ts#L1900-L1923)). **Default: Ignore, no pause** | Commented out; pauses only if more than 10 lines were sent | With grbl, removes everything between the first `(` and the last `)` of a line. Reads `[ ]` as an expression |
| CNCjs | Default "ignore": comments M6 **and pauses** ([constants.js 30-34](https://github.com/cncjs/cncjs/blob/b2a1b800c4419cdd1e94367609ea2e68afd47fe1/src/server/controllers/constants.js#L30-L34)) | Pauses | `%` lines are its own commands |
| UGS | On by default: raises Z, M5, asks. Does not restart the spindle ([ToolChangeInterceptor.java 49-68](https://github.com/winder/Universal-G-Code-Sender/blob/abb28a0a83f6a7401f29e9949ae4dce42a9c9553/ugs-core/src/com/willwinder/universalgcodesender/services/interceptor/ToolChangeInterceptor.java#L49-L68)) | Sent | Removes M30. With grbl, refuses lines over 70 characters ([grbl.json 66-72](https://github.com/winder/Universal-G-Code-Sender/blob/abb28a0a83f6a7401f29e9949ae4dce42a9c9553/ugs-core/src/resources/firmware_config/grbl.json#L66-L72)) |
| OpenBuilds CONTROL | Splits the job at every `M6`, also in comments and in `M60` ([toolchange.js 198-214](https://github.com/OpenBuilds/OpenBuilds-CONTROL/blob/1adcc121ba9e54713164363f25ea8eda1e122a41/app/js/toolchange.js#L198-L214)) | grbl holds | Removes only the first match |

### Decision

- **grbl, FluidNC and grblHAL: one file per tool, with no M6, no M0 and no `M6` text in comments.** The operator
  changes the tool, sets Z zero again and opens the next file. It is the only way that works the same in the four senders.
- **grblHAL with M6 in one file** only if the machine profile states `$341`. Always `M5`, `M9` and safe Z before it.
- **LinuxCNC: one file with M6 and G43**, or split.
- `T2` alone may stay in a split file: every controller accepts it.

## Literal blocks

All were run through the parsers named, with no error. The cutting lines in the middle are only an example.

### Split file, machine not homed: grbl, grblHAL, FluidNC

Run in the three, and in `rs274`.

```gcode
(TALOS bracket - setup 1 - file 2 of 3)
(Tool 2: flat end mill D3.000 L=3 flutes)
(Before start: tool 2 fitted, Z zero set again on stock top, G54)
G21
G90
G17
G94
G40
G49
G54
T2
M5
G0 Z15.000
S12000 M3
G4 P4.0
G0 X10.000 Y10.000
G0 Z2.000
G1 Z-1.000 F120.0
G1 X20.000 F600.0
G2 X20.000 Y10.000 I5.000 J0.000
G0 Z15.000
M5
M9
M30
```

| Word | Reason |
|---|---|
| G21 | M30 does not reset the units: an earlier file in inches would scale this one by 25.4 |
| G90 G17 G94 | Known distance, plane and feed modes; a macro may have left G91 |
| G40 | Harmless in the grbl family, needed in LinuxCNC |
| G49 | Clears a G43.1 left by another job. **Only because Z is set again for each tool.** Leave it out if the controller manages the tool length (grblHAL `$341` 1 to 3, FluidNC `atc`): it would erase the offset |
| G54 | The work zero that the operator set |
| T2 | Shows the tool number on the controller. Optional |
| M5 | Spindle stopped before the first move |
| `G0 Z15.000` | **First motion, Z alone**, before any X or Y. Safe Z above clamps, in work coordinates: it needs no homing |
| `S12000 M3`, `G4 P4.0` | No controller waits for the spindle. The time comes from the machine profile |
| `G0 Z15.000`, M5, M9 | Retract, then stop, by hand: UGS removes the M30 |
| M30 | End and reset of the modal state |

No G80 (fact 8), no `%` (error 1 in grbl), no G92.1: it would move the zero under the operator. The checklist asks for
"no G92 active". `G0 Z15.000` is safe only if Z zero is right and nothing stands higher than 15 mm above it.

### Homed machine

Same preamble. `G53 G0 Z<machine_safe_z>` replaces the first and the last `G0 Z15.000`:

```gcode
G53 G0 Z-5.000
```

`-5.000` stands for the value that the user measured. The parking move is optional: `G53 G0 X-10.000 Y-10.000`, after the
retract. Run in the three grbl parsers and in `rs274`.

### grblHAL, one file with M6

```gcode
G21
G90
G17
G94
G40
G54
M5
M9
G0 Z15.000
T2 M6
S12000 M3
G4 P4.0
```

It ends as the split file. There is no G49, so that an offset managed by the controller survives. `M5`, `M9` and the retract go before **every** M6.

### LinuxCNC

```gcode
%
(TALOS bracket - setup 1)
G21
G90
G91.1
G17
G94
G97
G40
G49
G80
G54
G64 P0.010
M5
M9
G53 G0 Z0.000
T1 M6
G43 H1
S12000 M3
G4 P4.0
G0 X10.000 Y10.000
G0 Z15.000
G1 Z-1.000 F120.0
M5
M9
G53 G0 Z0.000
G49
M30
%
```

- `G97`: spindle in rpm, in case G96 was left on. `G91.1`: arc centres incremental. `G80`: no cycle active.
- `G53 G0 Z0.000` is right here only if machine Z0 is the top of the travel, which depends on the INI file. Use the profile's value.
- `G49` goes after the last retract and before M30, because M30 does not clear the offset.
- After `G43` the first motion is X and Y at the retracted height, and then Z.
- With `%` on the first line, the last line must be `%` too.

The block above is how it can be written with a machine zero that is known. Our files do not count on it, and have no G53.

### After M6, up if it is lower

M6 moves Z only if the INI file of the machine says so: `TOOL_CHANGE_QUILL_UP = 1` (to machine zero), `TOOL_CHANGE_POSITION`
or `TOOL_CHANGE_AT_G30` ([ini-config.adoc 1376-1389](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/docs/src/config/ini-config.adoc#L1376-L1389)). If it does not, the new tool
begins as high as the last one ended, and a longer one is inside the part [run: tools 20 mm longer each, a rapid in X and Y at Z −15].
And if the changer has left it high, going down there may hit the changer. So, after each `T M6` and `G43 H`:

```gcode
o1 if [#5422 LT 5.000]
G0 Z5.000
o1 endif
```

- `#5422` is where Z is now, with the work zero and the length of the tool in it ([overview.adoc 361-363](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/docs/src/gcode/overview.adoc#L361-L363)).
  It is right after an M6: the interpreter reads nothing more until the change is over, and then asks where the machine is
  ([interp_convert.cc 5651-5652](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_convert.cc#L5651-L5652), [emctaskmain.cc 556-563](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/task/emctaskmain.cc#L556-L563)) [src].
- Each `if` of a file has its own number ([o-code.adoc](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/docs/src/gcode/o-code.adoc)).
- `rs274` 2.9.10 and CAMotics 1.2.0 take it, and also `#<_z>`, and one line with the higher of the two [run]. We write this one because it is read
  at a glance, and because the manual of PathPilot has `#5420-5428` and `if`/`endif` (pages 220 and 222 of
  [UM10540, 1100M](https://tormach.com/media/asset/u/m/um10540_1100m_1223a_web.pdf)) but does not name `#<_z>` [doc].
- It is the only place where the linter lets an O word, a parameter or an expression through, and only in these three lines.

It does not make room for the change itself: for that the machine has to raise Z. The file and the process sheet say so.

## Peck drilling, expanded

We write the cycle out for every dialect, because grbl and FluidNC reject G83 and CAMotics 1.2 skips it.
Hole of 8 mm, R = 2, Q = 3, clearance c = 0.25:

```gcode
G0 X20.000 Y10.000
G0 Z2.000
G1 Z-1.000 F100.0
G0 Z2.000
G0 Z-0.750
G1 Z-4.000 F100.0
G0 Z2.000
G0 Z-3.750
G1 Z-7.000 F100.0
G0 Z2.000
G0 Z-6.750
G1 Z-8.000 F100.0
G0 Z15.000
```

Each peck: feed Q deeper, rapid to R to clear the chips, rapid to c above the last depth, feed again. The first Q counts from R.
LinuxCNC does the same with a fixed c of 0.254 mm ([interp_cycles.cc 140-171](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/src/emc/rs274ngc/interp_cycles.cc#L140-L171); its moves were printed with `rs274` [run]).
**grblHAL's G83 differs**: it goes back down from R at the *cutting feed*, and with G98 it retracts to the initial Z on every
peck ([motion_control.c 579-627](https://github.com/grblHAL/core/blob/bf39ad25b71159b59b8ad602e3c36f0767b57b48/motion_control.c#L579-L627)) [src]. In CAMotics the expanded hole removes the same volume as a G81 [run].

## Tapping

- **LinuxCNC**: G33.1 (or G84) needs a spindle encoder, a reversible spindle and the spindle already turning
  ([g-code.adoc 1160-1226](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gcode/g-code.adoc#L1160-L1226)); with it stopped the interpreter answers "Spindle not turning" [run].
- **grbl, FluidNC**: both codes are rejected. **grblHAL**: only with a synchronised spindle; the G84 we read reverses the spindle but does not follow its position.
- So our default is: drill the tap hole, tap **by hand** outside the program. Rigid tapping only if the profile is LinuxCNC and declares the encoder.

## Probing the work zero

Before: spindle stopped, clip on the tool, and touch the plate by hand to see the probe input change (`Pn:P` in the status
of the grbl family). In grbl, a probe already closed is alarm 4 and no contact is alarm 5: both stop the job
([motion_control.c 274-298](https://github.com/gnea/grbl/blob/bfb67f0c7963fe3ce4aaf8a97f9009ea5a8db36e/grbl/motion_control.c#L274-L298)). The scheme (fast touch, retract, slow touch, short dwell, G10 L20, retract) is the one of
gSender ([Probing.ts 199-285](https://github.com/Sienci-Labs/gsender/blob/cba05a910392866a3125549f1a50e0810bcadf20/src/app/src/lib/Probing.ts#L199-L285)).

### Z with a 10 mm plate, all four dialects

```gcode
G21
G90
G94
G54
G49
G91
G38.2 Z-25.000 F100.0
G0 Z2.000
G38.2 Z-4.000 F25.0
G4 P0.2
G10 L20 P1 Z10.000
G0 Z5.000
G90
```

`G10 L20 P1 Z10.000` says "here G54 reads Z 10", the plate thickness. The machine stops a little after the contact (v²/2a); at
25 mm/min and 10 mm/s² that is 0.009 mm. LinuxCNC can remove it, since the contact point is in #5063
([g-code.adoc 1228-1355](https://github.com/LinuxCNC/linuxcnc/blob/86cdca76fa2a36274c432caa21952b23c267989a/docs/src/gcode/g-code.adoc#L1228-L1355)):

```gcode
G10 L20 P1 Z[10.000 + #5422 - #5063]
```

### Corner, XYZ

Front left corner, plate top 10 mm, plate wall 10 mm, tool of 6 mm. After the Z block **and before its G90**, still in G91:

```gcode
G0 X-25.000
G0 Z-12.000
G38.2 X20.000 F100.0
G0 X-2.000
G38.2 X4.000 F25.0
G4 P0.2
G10 L20 P1 X-13.000
G0 X-5.000
G0 Y-25.000
G0 X20.000
G38.2 Y20.000 F100.0
G0 Y-2.000
G38.2 Y4.000 F25.0
G4 P0.2
G10 L20 P1 Y-13.000
G0 Y-5.000
G0 Z20.000
G90
G0 X0 Y0
```

−13 = −(wall 10 + tool radius 3). The side moves (25, 12, 20) depend on the plate: they must come from its measures, and nothing
may stand on the left or in front of the corner. Both sequences passed the four parsers; **no contact was simulated**.
Probing goes in its own file, never in a cutting file: `G10` writes the EEPROM and CAMotics would move the part.

## CAMotics as the reader of our files

The file we simulate must be the file we export. CAMotics 1.2.0, executed:

| Input | Result |
|---|---|
| Any error in the file | **Exit code 0.** The log must be read: fail on `ERROR` and on every `WARNING` not in the allowed list |
| G73 G76 G83 G84 | "Not implemented", no cut. G81 and G82 are simulated |
| T without M6 | Warning, and **cuts with tool 1** |
| G43 H | Warning, no shift: correct for us, since each tool is simulated at its tip |
| G43.1 | Causes a move by itself: do not simulate files with it |
| G53 G0 Z0 | Machine zero = work zero, so it draws a rapid down to the stock top |
| G10 L2 | Wrong sign: the offset goes the other way. G10 L20 is right |
| G28 | Goes to 0 in the named axes only |
| Rapid through stock, or cutting with the spindle stopped | Cut in silence, no warning. Our own checker must find them |
| Arc with a wrong radius | Warning and an extra line; an impossible R arc becomes a straight line |
| `%`, `;`, `( )`, M0, M1 | Accepted |

**Split files.** A project may list several files, run in order with the state kept. A small file of ours before the
exported one selects the tool, and the exported file goes in untouched:

```json
"files": ["select-tool-2.nc", "bracket-2-of-3.nc"]
```

`select-tool-2.nc` contains only `T2 M6`. The volume removed was the same as with M6 inside, and an M30 does not stop the next file [run].

**Files with G53.** A prelude with `G21` and `G10 L20 P1 X150 Y120 Z60`, and the workpiece bounds moved by (−150, −120, −60),
puts machine zero away from the part. A program that cuts nothing then removes nothing; without the prelude, its G53 marks the stock [run].

## Rules for our post-processors

1. Lines of 70 characters at most, comments included. One comment per line, alone.
2. Comments: printable ASCII without `! ~ ? % [ ] ( ) ; #`, and never the text M6 or M06. Write "metric 6 thread".
3. G21, 3 decimals, no exponent, no `-0.000`.
4. One M per block. One motion word per block. F in the first G1 after the preamble.
5. Every cycle expanded. Arcs with X, Y, I and J.
6. First motion: Z alone, up. Never G28, G30 or G92. After an M6, up only if it is lower: see [After M6](#after-m6-up-if-it-is-lower).
7. M5 and M9 before every M30 and every M6.
8. Any word outside the allowed list of the dialect stops the export.

## Not verified

- Nothing was run on a real machine: no steppers, spindle, coolant, probe contact or homing.
- The senders were read, not executed. Read: gSender `cba05a91`, CNCjs `b2a1b800`, UGS `abb28a0a`, OpenBuilds CONTROL `1adcc121`. Other versions may differ.
- PathPilot (Tormach) was not run, and what its M6 does with Z was not found in its manual. The one read is that of the 1100M.
- LinuxCNC: `rs274` runs without HAL. The window of `hal_manualtoolchange`, `at-speed`, homing and soft limits come from documentation.
- grblHAL drivers and plugins change the accepted list. We read the core with its default options. `$341=3` was read, not run.
- grblHAL's G83 motion was read; the cycle was run, but its moves were not recorded.
- FluidNC's `atc_manual` and `m6_macro` were read, not run. Its wiki could not be opened.
- grbl's realtime bytes in comments were read, not run.
- The spin-up time (4 s), the probing feeds and the plate measures are examples, not recommended values.
