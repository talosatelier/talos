# Open source CNC ecosystem: what TALOS can use

Research of 2026-12-23. Every link answered that day.

Marks: **[run]** executed here on Ubuntu 22.04 x86_64, without root · **[src]** read in the project's source code ·
**[doc]** read in its official documentation or release page · **unverified** not confirmed.

## Roles (do not mix them)

- **CAM** generates toolpaths from geometry. It never talks to a machine.
- **Control / firmware** interprets the G-code and moves the motors.
- **Sender** loads a G-code file and streams it to the firmware.
- **Simulator** removes virtual material and shows the resulting stock. It is not a collision checker unless it says so.

## Comparison

### What each one is

| Project | Role | Licence (SPDX, file) | Latest release | Alive? |
|---|---|---|---|---|
| [LinuxCNC](https://github.com/LinuxCNC/linuxcnc) | Control | Mixed, mostly GPL-2.0, with GPL-3.0-or-later and LGPL parts ([COPYING](https://github.com/LinuxCNC/linuxcnc/blob/master/COPYING), [debian/copyright](https://github.com/LinuxCNC/linuxcnc/blob/master/debian/copyright)) | 2.9.10, 2026-07-03 | Yes |
| [gSender](https://github.com/Sienci-Labs/gsender) | Sender (plus small wizards such as surfacing) | GPL-3.0-only ([LICENSE](https://github.com/Sienci-Labs/gsender/blob/master/LICENSE)); its `package.json` says MIT, which contradicts it | 1.6.6, 2026-12-02 | Yes |
| [OpenBuilds CONTROL](https://github.com/OpenBuilds/OpenBuilds-CONTROL) | Sender | GPL-3.0 ([LICENSE](https://github.com/OpenBuilds/OpenBuilds-CONTROL/blob/master/LICENSE)); its `package.json` says AGPL-3.0 | 1.0.390, 2025-06-02 | **No**: company winding down since 2025, see section 3 |
| [OpenBuilds CAM](https://github.com/OpenBuilds/OpenBuilds-CAM) | CAM, 2D only | AGPL-3.0 ([LICENSE](https://github.com/OpenBuilds/OpenBuilds-CAM/blob/master/LICENSE)) | No releases; last commit 2025-03-04 | **No**: its domain no longer resolves |
| [CAMotics](https://github.com/CauldronDevelopmentLLC/CAMotics) | Simulator (plus TPL, a language to program toolpaths) | GPL-2.0-or-later ([LICENSE](https://github.com/CauldronDevelopmentLLC/CAMotics/blob/master/LICENSE)) | Binaries: 1.2.0, 2019-02-09. Tag v1.3.0, 2023-03-09, without binaries | Slowly: last commit 2026-03-23 |
| [FreeCAD CAM](https://github.com/FreeCAD/FreeCAD) (formerly Path) | CAM **and** simulator | LGPL-2.1-or-later ([LICENSE](https://github.com/FreeCAD/FreeCAD/blob/26.3/LICENSE)) | 26.3, 2026-12-03 | Yes |
| [Kiri:Moto](https://github.com/GridSpace/grid-apps) | CAM **and** visual simulation | MIT ([license.md](https://github.com/GridSpace/grid-apps/blob/master/license.md)) | 4.7.3, 2026-08-16 | Yes |
| [FluidNC](https://github.com/bdring/FluidNC) | Firmware (ESP32) | GPL-3.0-or-later ([LICENSE](https://github.com/bdring/FluidNC/blob/main/LICENSE)) | 4.1.1, 2026-09-25 | Yes |
| [grbl 1.1](https://github.com/gnea/grbl) | Firmware (ATmega328p) | GPL-3.0-or-later ([COPYING](https://github.com/gnea/grbl/blob/master/COPYING)) | 1.1h, 2019-08-26 | Frozen: last commit 2021-01-23 |
| [grblHAL](https://github.com/grblHAL/core) | Firmware (32-bit boards) | GPL-3.0-or-later ([COPYING](https://github.com/grblHAL/core/blob/master/COPYING)) | Rolling, build 20261212 | Yes |
| [bCNC](https://github.com/vlachoudis/bCNC) | Sender **and** basic CAM | GPL-2.0-only ([LICENSE.md](https://github.com/vlachoudis/bCNC/blob/master/LICENSE.md)) | 1.0.4 on PyPI, 2026-12-22 | Yes |
| [Universal Gcode Sender](https://github.com/winder/Universal-G-Code-Sender) | Sender **and** 2D designer that makes toolpaths | GPL-3.0-or-later ([COPYING](https://github.com/winder/Universal-G-Code-Sender/blob/master/COPYING)) | 2.1.30, 2026-11-09 | Yes |
| [CNCjs](https://github.com/cncjs/cncjs) | Sender | MIT ([LICENSE](https://github.com/cncjs/cncjs/blob/master/LICENSE)) | 1.14.2, 2026-11-30 | Yes |
| [opencamlib](https://github.com/aewallin/opencamlib) | CAM **library** (drop-cutter and waterline for 3D surfaces) | LGPL-2.1-or-later ([COPYING](https://github.com/aewallin/opencamlib/blob/master/COPYING)) | 2023.01.11 | Repo yes (2026-10-17); no release since 2023 |
| [PyCAM](https://github.com/SebKuzminsky/pycam) | CAM | GPL-3.0-or-later ([LICENSE.TXT](https://github.com/SebKuzminsky/pycam/blob/master/LICENSE.TXT)) | 0.6.4, 2019-07-28 | No: last commit 2021-11-25 |

None of them is MPL.

### How each one could be used

| Project | OS | G-code | API / CLI | Ubuntu 22.04 / 24.04 without root | For TALOS |
|---|---|---|---|---|---|
| LinuxCNC | Linux; real-time kernel to move hardware, stock kernel only to simulate [doc] | Reads RS274/NGC: cutter compensation, canned cycles, M6 [doc] | [Python interface](https://linuxcnc.org/docs/stable/html/config/python-interface.html), [`axis-remote`](https://linuxcnc.org/docs/stable/html/man/man1/axis-remote.1.html), headless interpreter [`rs274`](https://linuxcnc.org/docs/stable/html/man/man1/rs274.1.html) | Not in the 22.04 or 24.04 archive (first LTS: 26.04). Source build "run in place" [doc], not tried | **Export to it** |
| gSender | Windows, macOS, Linux x64/ARM | Reads grbl and grblHAL | File argument, HTTP (section 2). Not headless | AppImage | **Export to it**, optional "open in" |
| OpenBuilds CONTROL | Windows, macOS, Linux | Reads grbl | HTTP (section 2) | AppImage | **Reference only** |
| OpenBuilds CAM | Browser | Writes G-code (dialect not checked) | None found | Would have to be self-hosted | **Reference only**: takes SVG, DXF, bitmap and Gerber. No STL, no STEP [src] |
| CAMotics | Linux, macOS, Windows | Reads LinuxCNC-style, canned cycles included [src] | `camsim`, `gcodetool`, `planner`, `tplang`, Python module | Official 1.2.0 package does **not** run as it comes (missing `libv8.so.3.14.5`, `libssl.so.1.1`) [run]; it does with those two libraries, from older Ubuntu releases, in a private folder next to it and a wrapper that sets `LD_LIBRARY_PATH` only for it [run]. `camsim` also builds from source in under 5 min [run], with the compiler and the `-dev` packages already installed | **Integrate as external program** |
| FreeCAD CAM | Linux, macOS, Windows | Writes more than 20 dialects, among them grbl, linuxcnc, fanuc, haas, mach3/4 and masso [src] | Python, headless with `freecadcmd` [run] | AppImage of 732 MB, also unpackable without FUSE [run]; [Flathub](https://flathub.org/apps/org.freecad.FreeCAD). `apt`: 0.19 on 22.04, **absent on 24.04** | **Integrate as external program** |
| Kiri:Moto | Browser; desktop for the three systems | Writes G-code from editable templates | Browser [engine API](https://docs.grid.space/kiri-moto/engine-apis). The [CLI](https://docs.grid.space/kiri-moto/apis) is broken [run] | AppImage | **Reference only** for now: no STEP input |
| FluidNC | ESP32 | Reads grbl plus M6 and some expressions; no canned cycles in [its list](http://wiki.fluidnc.com/en/features/supported_gcodes) | Web UI on the board | Does not apply | **Export to it** |
| grbl 1.1 | ATmega328p | [List](https://github.com/gnea/grbl#readme): **no M6, no G81/G83, no G41/G42, no G43 H** | Serial | Does not apply | **Export to it** |
| grblHAL | More than 15 processor families | [List](https://github.com/grblHAL/core#readme): grbl plus G73/G81–G89; M6 depends on driver and settings | Serial. A [simulator and validator](https://github.com/grblHAL/Simulator) for PC | Does not apply | **Export to it**; validator useful in our tests |
| bCNC | Python 3.8+ | Reads and writes grbl-style | `--convert IN OUT` without GUI, web pendant | `pipx install bCNC` | **Export to it** |
| UGS | Windows, macOS, Linux, Raspberry Pi | Reads grbl, FluidNC, TinyG, g2core, Smoothieware | `--open`, REST pendant, [`ugs-cli`](https://github.com/winder/Universal-G-Code-Sender/blob/master/ugs-cli/README.md) | `tar.gz` | **Export to it**, optional "open in" |
| CNCjs | Windows, macOS, Linux, Raspberry Pi | Reads grbl, Marlin, Smoothieware, TinyG, g2core | Server with HTTP API, watch folder | AppImage or `npm install -g cncjs` (Node 24+) | **Export to it** |
| opencamlib | Linux, macOS, Windows, browser | None: returns points | Python, C++, Node | PyPI wheels only for Python 3.7–3.11; conda-forge has newer | **Not now**: only useful for 3D surfaces |
| PyCAM | Python, GTK | Writes G-code | `run_cli.py` | Not checked | **Reference only**: abandoned |

### Licence consequence for our MIT code

- **GPL / AGPL** (LinuxCNC, gSender, OpenBuilds, CAMotics, firmwares, bCNC, UGS, PyCAM): separate process only, never imported.
  CAMotics also has a Python module: importing it in a worker would be linking, so only its executables are allowed.
- **LGPL** (FreeCAD, opencamlib) is the doubt. FreeCAD as a separate executable with files in and out has no linking on our side,
  but our script runs inside its interpreter with `import FreeCAD`. opencamlib would be imported by a worker; its file is plain
  LGPL-2.1, **without** the exception that OCCT has. Legal reading of both: unverified.
- **MIT** (Kiri:Moto, CNCjs): no copyleft.
- If TALOS **distributes** a `camsim` built by us, it must meet the GPL for that binary (source included). If the user provides it, it does not.

### Reference routers (Sienci Labs)

Read from the firmware defaults shipped in the gSender source
([Altmill.js](https://github.com/Sienci-Labs/gsender/blob/master/src/app/src/features/Config/assets/MachineDefaults/grblHAL/Altmill.js),
[longmill.js](https://github.com/Sienci-Labs/gsender/blob/master/src/app/src/features/Config/assets/MachineDefaults/grblHAL/longmill.js)).
They are axis travel, not guaranteed cutting area. Sienci's product pages answer 403 to automated readers.

| Machine | Travel X × Y × Z (mm) | Spindle min–max (rpm) | Max rate XY / Z (mm/min) | Firmware |
|---|---|---|---|---|
| LongMill MK2 30×30 | 810 × 855 × 120 | 10000–30000 (grbl) or 7500–24000 (grblHAL) | 4000 / 3000–4000 | grbl or grblHAL |
| LongMill MK3 30×30 | 805 × 830 × 129 | 10000–30000 | 7000 / 4000 | grblHAL |
| LongMill MK3 48×30 | 1296 × 830 × 129 | 10000–30000 | 7000 / 4000 | grblHAL |
| AltMill 4×4 | 1260 × 1248 × 170 | 7500–24000 | 15000 / 6000 | grblHAL |
| AltMill 2×4 | 1260 × 648 × 170 | 7500–24000 | 15000 / 6000 | grblHAL |

These rpm are settings, not a spindle datasheet. The minimum counts as much as the maximum when computing speeds: the spindle cannot go slower.

## 1. What can be driven headless

### (a) Toolpaths from STEP: only FreeCAD

FreeCAD 26.3 did it here, with no display, in about 1 s [run]: a 60 × 40 × 10 mm STEP with one pocket and four holes became a job,
a profile, a pocket and a drilling, posted for grbl and for LinuxCNC.

```
./FreeCAD_26.3-Linux-x86_64.AppImage --appimage-extract
cd squashfs-root && ./AppRun freecadcmd script.py
```

```python
import FreeCAD, Part, Path.Main.Job as Job, Path.Op.Profile as Profile
from Path.Post.Processor import PostProcessorFactory
shape = Part.Shape(); shape.read("part.step")
doc = FreeCAD.newDocument(); obj = doc.addObject("Part::Feature", "Part"); obj.Shape = shape; doc.recompute()
job = Job.Create("Job", [obj]); Profile.Create("Profile"); doc.recompute()
files = PostProcessorFactory.get_post_processor(job, "grbl").export()   # [(name, gcode), ...]
```

The documentation covers [headless use](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Headless_FreeCAD.md) and
[CAM scripting](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/CAM_scripting.md), but this exact sequence comes from the
source and its tests. It is not a promised stable interface: pin the version.

Traps found [run]:

- With grbl, the tool change is written as a **comment**, `(M6 T2)`, followed by `M3 S12000`. No `M0`: in a combined file **the machine
  goes on with the wrong tool**. `job.SplitOutput = True` with `job.OrderOutputBy = "Tool"` gives one file per tool, as we need.
- With grbl, drilling comes out as `G81`, which is not in the grbl 1.1 list. It needs `job.PostProcessorArgs = "--translate_drill"`.
- A tool without a feed is posted without a warning.
- Limits [doc](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/CAM_Workbench.md): most operations are 2.5D, and they
  "are not aware of clamping mechanisms".

The others: Kiri:Moto reads STL, OBJ, 3MF, SVG and PNG; STEP import is still
[an open request](https://github.com/GridSpace/grid-apps/issues/243), and the `step.js` in its source only writes STEP. Its CLI fails at
start: [the list of files it loads](https://github.com/GridSpace/grid-apps/blob/master/src/cli/kiri-source.json) names 59 and 29 no longer
exist [run]. bCNC `--convert` starts from drawings, meshes and Gerber, not STEP.

### (b) Material removal yes; collision report: **none of them**

**CAMotics.** The programs are `camsim`, `gcodetool`, `planner` and `tplang`. There is no `camprobe`, neither in the 1.2.0 package nor in the source.

```
camsim --resolution 0.5 --threads 1 project.camotics result.stl      # G-code in, STL of the cut stock out
gcodetool --linearize --json-out --out - program.nc                  # parsed moves as JSON, with "rapid": true
```

**Always `--threads 1`.** With the official 1.2.0 and the same program (exact volume 51299.3 mm³, grid 0.5 mm), one thread gives a closed mesh and +0.05 %;
with 2, 4 and 8 the mesh is not closed and the volume is off by −10.2, −8.3 and −8.8 % [run].

What it does: cut stock as STL, simulated time, unsupported codes and missing tools as text in the log.
What it does **not** do, tried with programs that crash on purpose [run]:

| Program | Exit code | Message |
|---|---|---|
| `G0` straight through the stock | 0 | none |
| Tool 39 mm below the bottom of the stock | 0 | none |
| Invalid code `G99999` | 0 | one `WARNING` line |
| No tool selected (the grbl file from FreeCAD) | 0 | one `ERROR` line, and it goes on with tool 1 |

In the second case the resulting stock is also misleading: only the tool length given is modelled (20 mm here), so where the shank or the holder would
have crashed **the material appears intact**. Requests open for years confirm it: [shank and rapids](https://github.com/CauldronDevelopmentLLC/CAMotics/issues/358),
[rapids in material](https://github.com/CauldronDevelopmentLLC/CAMotics/issues/275), [fixtures](https://github.com/CauldronDevelopmentLLC/CAMotics/issues/410).
It does not compare with the target part either, so it reports no gouges. The stock can only be a box.

**FreeCAD.** `PathSimulator.PathSim` ([interface](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/CAM/PathSimulator/App/PathSim.pyi)) works
without a display and returns a mesh. The newer OpenGL simulator was not tried headless. The project's own
[roadmap](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/CAM/Roadmap/Functionality/Simulation%20and%20Verification.md) says
"Collision Detection: NO" and "Error Detection (gouging, overcutting, missed areas): NO".

Accuracy on the same program (exact volume 25232 mm³) [run]; these `camsim` figures are from our own build with 2 threads, so part of the error may be the above:

| Simulator | Grid | Volume (mm³) | Time | Memory |
|---|---|---|---|---|
| camsim | 0.4 mm | 25667 | 0.5 s | 77 MB |
| camsim | 0.2 mm | 25172 | 2.7 s | 455 MB |
| camsim | 0.1 mm | 25241 | 16.6 s | **3.3 GB** |
| FreeCAD PathSim | 0.1 mm | 25231 | 0.01 s | not measured |

PathSim is a height map: fast for 3 axes, but it cannot represent undercuts, and it gave a volume larger than the stock when the tool went below it.

**Dialect check.** `grblHAL_validator file.nc` parses with the real firmware code and returns an error code: it caught a missing feed, an
impossible arc and `G41` [run]. It **crashes** (segmentation fault) on `T1`, `M6` and `M0` at commit `e95f5c0`, with
[a similar bug open](https://github.com/grblHAL/Simulator/issues/27), and does not link on 22.04 without adding `strlcpy`. For LinuxCNC, the documented equivalent is `rs274 -g file.ngc`, not run here.

## 2. Handing a file to a sender without sending it to the machine

| Sender | Open with a file argument | HTTP | Watch folder | Never use |
|---|---|---|---|---|
| gSender | **Yes**: `.gcode .gc .nc .tap .cnc`, first launch or already open [[src](https://github.com/Sienci-Labs/gsender/blob/master/src/main.js)] | `POST /api/gcode`, only with a machine connected. `POST /api/file` does not check that [src], not tried | Option inherited from CNCjs; in the desktop app, unverified | |
| UGS Platform | **Yes**: `ugsplatform --open FILE` [[src](https://github.com/winder/Universal-G-Code-Sender/blob/master/ugs-platform/ugs-platform-ugscore/src/main/java/com/willwinder/ugs/nbp/core/lifecycle/StartupOptionProcessor.java)] | `POST /api/v1/files/uploadAndOpen`, port 8080, pendant off by default [[src](https://github.com/winder/Universal-G-Code-Sender/blob/master/ugs-pendant/src/main/java/com/willwinder/universalgcodesender/pendantui/v1/resources/FilesResource.java)] | Workspace folder, listed in the pendant | `ugs-cli --file` and `/files/send`: they start the job |
| CNCjs | Not in its options | `POST /api/gcode`, only with a machine connected | **Yes**: `--watch-directory` [[doc](https://github.com/cncjs/cncjs#usage)] | |
| OpenBuilds CONTROL | On Linux only if it is **already open** [[src](https://github.com/OpenBuilds/OpenBuilds-CONTROL/blob/master/index.js)] | `POST /upload`, port 3000, 3020, 3200 or 3220 | No | `POST /runjob`: **starts cutting at once**. It listens on the whole network |
| bCNC | Yes: `bCNC FILE` [src] | A POST to the pendant loads the file [src] | Not checked | `/send?gcode=`: executes |
| Candle | Yes: last argument [src] | Not checked | Not checked | |
| LinuxCNC (AXIS) | `axis-remote FILE`, with AXIS open [doc] | Not checked | Not checked | `axis-remote --mdi`: executes |

All of this was read in the code or the documentation; no sender was run. The common denominator is **a file on disk plus "open with"**:
it needs no port, no credentials and no connected machine.

## 3. Recommended stack on Ubuntu

1. **Plan in TALOS** (setups, order, tools, speeds, checks, process sheet). None of the projects read here claims to choose setups, tools and order by itself.
2. **Toolpaths: FreeCAD 26.3 as an optional external program**, behind an interface of ours. It is the only one that goes from STEP to
   G-code headless. Our script should take the neutral commands (`op.Path.Commands`) and **TALOS should write the dialect**: the two grbl
   traps above are in FreeCAD's post, not in its toolpaths. Without FreeCAD, the plan must still work.
3. **Stock simulation: `camsim`**, built from the official source without GUI or TPL (`scons with_gui=0 with_tpl=0 camsim gcodetool`).
   FreeCAD's PathSim is a fast second opinion.
4. **Collisions and gouges: ours.** Rapids in material, shank, holder, clamps, table and travel limits, from the moves
   (`gcodetool --json-out` gives an independent reading), and gouges by comparing the resulting STL with the part. The criterion "clean
   simulation in CAMotics" proves almost nothing: it should read "our checks pass on the simulated stock".
5. **Dialects, in this order:** grbl 1.1 (the strictest: no M6, no cycles, one file per tool), grblHAL / FluidNC, LinuxCNC.
6. **Output: files.** Optional "Open in…" button for gSender and UGS, which load without starting. No HTTP and no serial port.

**Do not depend on:**

- **OpenBuilds.** The company was winding down in June 2025 ([notice in another maker's forum](https://forum.onefinitycnc.com/t/last-call-for-openbuilds/33703)) and
  `openbuilds.com`, `cam.` and `software.` no longer resolve. Its documentation survives [on GitHub](https://github.com/OpenBuilds/docs-migrated).
- **CAMotics binaries** as something TALOS installs. The official ones are from 2019 and need libraries that Ubuntu no longer ships. The only recent ones, for 22.04 and 24.04, are
  [from a contributor](https://github.com/CauldronDevelopmentLLC/CAMotics/pull/441), whose change was not accepted.
- **CAMotics as a safety check**, nor its exit code.
- **FreeCAD from `apt`**, nor its default grbl post.
- **Kiri:Moto CLI**, **PyCAM**, and **opencamlib** in the first version (3D surfaces only, no wheels for Python 3.12+, LGPL doubt).
- **LinuxCNC installed** on the user's computer: it is a destination, not a tool.

## Not verified

- Legal reading of the LGPL and of distributing GPL executables next to TALOS.
- Ubuntu 24.04: everything marked [run] was run on 22.04. The CAMotics failure on 24.04 comes from [a user report](https://github.com/CauldronDevelopmentLLC/CAMotics/issues/438).
- No sender was started, and no G-code was run on a machine or on LinuxCNC. `rs274` was not run.
- FreeCAD: one simple part only. Not tried: adaptive, 3D surfaces, two sides, threads, parts with thin walls. The wiki blocks automated
  readers, so its text was read in the project's GitHub copy, whose last change is from January 2025, before 26.3.
- FreeCAD's grbl post against a real grbl 1.1: that `G81` is rejected follows from grbl's list, not from a test.
- Why FreeCAD's PathSim returns too much volume when the tool goes below the stock.
- Sienci machines: real cutting area, controller of each model, spindle included, price. Product pages not readable (403). gSender's file also
  has a size block for the MK3 that contradicts its own travel values; the travel values are used here.
- OpenBuilds: official statement and closing date (their own pages are gone), and whether the domain will come back.
- Building `camsim` on a clean computer: here the development packages were already installed, and installing them needs root.
- Kiri:Moto: whether its engine could run in a hidden window of our Electron app. Its documentation says that its preview "helps detect"
  collisions; it was not tried, and it is visual.
- UGS: whether `--open` reaches a window that is already open, and whether the Linux package includes Java.
- FluidNC has code to run on a PC (`FluidNC/posix`); not tried.
- LTS support: that LinuxCNC is in the 26.04 archive was read in Launchpad, not installed.

## Official links (accessed 2026-12-23)

- LinuxCNC: [downloads](https://linuxcnc.org/downloads/) · [G-codes](https://linuxcnc.org/docs/stable/html/gcode/g-code.html) · [build](https://linuxcnc.org/docs/stable/html/code/building-linuxcnc.html)
- FreeCAD: [downloads](https://www.freecad.org/downloads.php) · [release 26.3](https://github.com/FreeCAD/FreeCAD/releases/tag/26.3) · [grbl post](https://github.com/FreeCAD/FreeCAD/blob/26.3/src/Mod/CAM/Path/Post/scripts/grbl_post.py)
- CAMotics: [downloads](https://camotics.org/download.html) · [manual](https://camotics.org/manual.html) · [camsim source](https://github.com/CauldronDevelopmentLLC/CAMotics/blob/master/src/camsim.cpp)
- Kiri:Moto: [API and CLI](https://docs.grid.space/kiri-moto/apis) · [operations](https://docs.grid.space/kiri-moto/CAM/ops) · [CLI source](https://github.com/GridSpace/grid-apps/blob/master/src/kiri/run/cli.js)
- gSender: [releases](https://github.com/Sienci-Labs/gsender/releases) · UGS: [site](https://universalgcodesender.com/) · CNCjs: [docs](https://cnc.js.org/docs/) · bCNC: [PyPI](https://pypi.org/project/bCNC/) · Candle: [repository](https://github.com/Denvi/Candle)
- grblHAL: [tool change](https://github.com/grblHAL/core/wiki/Manual,-semi-automatic-and-automatic-tool-change) · [Simulator](https://github.com/grblHAL/Simulator)
- opencamlib: [docs](https://opencamlib.readthedocs.io/en/latest/) · [PyPI](https://pypi.org/project/opencamlib/)
