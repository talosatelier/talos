# Machining: from a robot part to a complete CNC process

Design and work plan of the **Machining** section. Decisions: `DECISIONS.md`, D-390 onwards.

## What the person gets

They press **Machining**, choose a part of the robot (from the open project, from the library, or their own STEP/DXF), say
what stock, machine, tools and work holding they have, and TALOS writes the whole process: setups, ordered operations, the
tool for each step, spindle and feeds, coolant, tool changes, work zero, G-code, simulation and process sheet. Every value
can be edited and the plan is generated again.

It is an aid, not a receipt. Like the simulations (D-083), nothing here is painted green, says "pass" or counts as a test:
cutting values are **indicative starting values to adjust on your machine**, and TALOS never talks to a machine.

## Approaches considered

| Approach | For | Against |
|---|---|---|
| **A. Own planner and 2.5D engine in the Python workers; CAMotics and FreeCAD as optional external programs** (chosen) | Works after installing TALOS, with nothing else; the same geometry kernel (OCCT) and mesh library (manifold3d) that are already in; every step can be explained, because we decide it; MIT | We write and test the toolpaths ourselves; free-form surfaces only with ball-nose raster passes |
| B. FreeCAD CAM does everything | Mature toolpaths | ~1 GB more to install, API that changes between versions, minutes instead of seconds, and FreeCAD does not choose operations or tools: the planner is still ours |
| C. FastAPI + a web page of its own, as in the first proposal | Common stack | TALOS already has an Electron app, a Rust service and Python programs launched per request (`talos_trabajadores.generar`, `talos_trabajadores.exportar`); a second server would duplicate keys, lifecycle and packaging |

## Pieces

```
app/src/machining/…            pages, viewer, texts
app/electron/machining*.ts     launches the program, validates what the page asks, serves files, PDF
        │  python -m talos_trabajadores.machining  (one JSON line per phase, like the exporter)
workers/talos_trabajadores/machining/
  model.py        the shapes that pass between modules (this is the contract; schemas in contracts/)
  part.py         where the solid comes from: assembly part, library part with its parameters, imported STEP/DXF
  library/        parametric robot parts (CadQuery) and their data
  features.py     holes, bores, floors, corner radii, what cannot be reached from each direction
  drawing.py      dimensioned views in SVG
  cutting.py      speeds, feeds, power; formulas and ranges from data/cutting_data.json
  setups.py       orientations, flips, work holding, work zero
  planner.py      ordered operations with their reason
  toolpath/       moves of each operation (Z-level clearing, contours, helical bores, drilling, raster, tabs)
  simulate.py     removes material on a height grid; rapids through material, gouges, leftovers, shank and clamps
  post.py         G-code per controller and the linter that rejects any word the controller does not accept
  camotics.py     optional second opinion with an external simulator
  freecad.py      optional toolpaths by an external CAM
  sheet.py        process sheet (HTML, one per language), tool list, cost
  pipeline.py     joins all of the above; store.py leaves the folder in one go
  data/           cutting data, dialects, machines and tools of reference, each number with its source
```

Output, inside the project: `machining/<plan id>/` with `plan.json`, `part.stl`, `paths/*.f32`, `result-<setup>.stl`,
`gcode/`, `sheet.en.html`, `sheet.es.html`, `tools.csv`.

## Rules

1. **The file that is simulated is the file that is exported.** The simulator reads the final moves, and the G-code is
   parsed back and compared with them.
2. **If the simulation finds an error, no G-code is written.** The plan is still shown, with what is wrong and where.
3. **No invented cutting values.** Each comes from `cutting_data.json` with its source, or the operation says it has none.
4. **Limited by the machine:** rpm, feed, travel and power are clamped, and the step says by what.
5. **No machine-coordinate moves.** G28 and G53 are never written: without homing they are a rapid to nobody knows where, with it the
   safe height is a number only the person can measure, and the simulator would not read the same as the machine.
6. **A tool change is a new file** (grbl, grblHAL, FluidNC). M6 is an error in grbl, FluidNC may answer `ok` and go on cutting, and gSender
   ignores it by default (`gcode-dialects.md`). Only LinuxCNC gets `T M6`.
7. **What cannot be machined is said**, with where: internal corners smaller than the tool, faces no setup can see.
8. The page never sends or receives paths of the computer; the main process sets them.
9. Texts for people are born in English and Spanish at once (`Text`).

## Phases

| Phase | What | Who |
|---|---|---|
| 0 | Research with sources: ecosystem, cutting data, dialects; CAMotics and FreeCAD tried here | 4 agents |
| 1 | Modules, each against `model.py` and the schemas, with their tests | 6 agents, one folder each |
| 2 | `pipeline.py`, whole path with real parts, thumbnails and times of the library | session + 1–2 agents |
| 3 | Adversarial review (gouges, dialects, first use of the screen), fixes | 2–3 agents |
| 4 | App tests in Chromium and Electron, screenshots, documents, draft PR | session |

**Not in this branch:** 4th axis toolpaths (parts that need it are marked), turning, streaming to a machine, adaptive
(trochoidal) clearing of our own, tool wear measured on real tools.

## Acceptance

*Servo bracket* in 6061 for a grbl machine **without** tool changer gives a full plan with manual tool changes, one file per
tool, a clean simulation by TALOS and, where CAMotics is installed, a clean run there with the volume that remains matching the
part.
