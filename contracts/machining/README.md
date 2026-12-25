# Contract of `machining`

Between the app (`app/electron/machining.ts`, `app/src/machining/`) and the program
`python -m talos_trabajadores.machining` (`workers/talos_trabajadores/machining/`). The shapes and their meaning:
`model.py`; here, their schemas: `request.schema.json` and `plan.schema.json`.

Same treatment as `talos_trabajadores.generar` and `talos_trabajadores.exportar` (`contracts/app` §9.10): one JSON line per
thing said, exit code 0 done, 1 could not be done, 2 bad request, 128 + signal stopped. The names of the two orders and of the lines (`options`, `make`,
`phase`, `done`, `total`, `failure`, `code`, `text`) are those the app's runner (`programa-aparte.ts`) already speaks.

## `options`

One line, under 200 000 characters, without loading CadQuery (< 1 s):

```json
{"machining": {
  "version": "0.1.0",
  "rules": 1,
  "materials":   [{"id": "al6061", "name": {"en": "", "es": ""}, "coolant": {"preferred": [], "allowed": [], "forbidden": []}, "hazards": [{"en": "", "es": ""}]}],
  "controllers": [{"id": "grbl", "name": "grbl 1.1", "atc": false, "canned_cycles": false}],
  "machines":    [{"id": "", "name": "", "machine": {}, "source": "https://…", "supposed": {"spindle_w": {"en": "", "es": ""}}}],
  "tools":       [],
  "tools_supposed": {"stickout_mm": {"en": "", "es": ""}},
  "threads":     ["M2", "M2.5", "M3"],
  "library":     [{"id": "servo_bracket", "name": {"en": "", "es": ""}, "subsystem": "servo_mounts", "description": {"en": "", "es": ""},
                   "params": [{"id": "thickness", "name": {"en": "", "es": ""}, "unit": "mm", "default": 4, "min": 3, "max": 12, "step": 0.5}],
                   "material": "al6061", "holding": null, "difficulty": 1, "needs": "router3", "minutes": 12.5,
                   "critical": [{"en": "", "es": ""}], "thumb": {}}],
  "programs":    {"camotics": {"available": false, "version": null, "why": {"en": "", "es": ""}},
                  "freecad":  {"available": false, "version": null, "why": {"en": "", "es": ""}}}
}}
```

- `rules`: a whole number from 1, that goes up each time what stops a plan or how it is cut changes; each plan carries the one it was
  made with (`plan.rules`). `version` is only to be read by a person.
- `supposed`: which fields of that `machine` do not come from its maker, each with the reason in one line; `tools_supposed`, the same of all the
  reference `tools`, which are common ones with no data sheet. `source`: empty if there is no data sheet.
- `machine`, `tools`: as `Machine` and `Tool`. `subsystem`: `structure`, `servo_mounts`, `motor_mounts`, `bearing_housings`,
  `plates`, `gears`, `pulleys`, `covers`. `unit` of a parameter: `"mm"`, or null if it is a count (teeth).
  `difficulty`: 1 to 3. `needs`: `router3`, `mill3` or `axis4`. `minutes`: with the reference machine and tools, or null. `holding`: how the part
  has to be held if flat jaws do not do (`tabs`), or null, as the person likes. `thumb`: a
  drawing (below) of at most 6 KB, without texts.

## `make --project FOLDER --request JSON [--preview FOLDER]`

`{"do": "inspect", "part": {…}}`: looks at a part before asking anything. Leaves in the `--preview` folder (the app's own,
outside the project) `part.stl` and `inspect.json`:
`{"format": "talos-machining-inspect/1", "name": Text, "sha256", "features": Features, "mass_g": {material id: g},
"drawing": {…}, "holes": {hole id: [x, y]}}` (`holes`: where each one is on the drawing, to point at it;
a slanted hole has no place there and is left out).
Answers `{"done": {"id": "preview"}}`.

`{"do": "plan", …Request}`: leaves `<project>/machining/<id>/` in one go. Answers `{"done": {"id": "<id>", "set_aside": null}}`;
`set_aside`: the name the previous one now has, if the person had changed something in it.

`import --project FOLDER --file PATH`: copies a STEP or DXF chosen with the system dialog to
`<project>/machining/imported/`. Answers `{"done": {"id": "<file name>"}}`.

Phases (`phase`): `reading`, `features`, `planning`, `toolpaths`, `simulating`, `second_opinion`, `writing`, `saving`.
Codes of `failure`: `bad_request`, `part_unreadable`, `part_changed` (it is not the one that was looked at: `part.sha256`),
`not_machinable`, `no_tool`, `too_big`, `no_memory` (the plan takes more than half the memory of the computer, or 4 GB), `no_permission`,
`no_space`, `bad_folder`, `busy`, `internal`.
Besides `text`, in English, a `failure` may carry `texts` (Text, both languages): the window shows that one in its language, and
`text` if it is missing.

Codes of `simulation.checks`, from the simulator: `rapid_in_material`, `gouge`, `leftover`, `shank_hit` (or its holder),
`fixture_hit`, `too_deep`, `out_of_travel`, `plunge` (also more steeply than the ramp of the plan, and a tap or a reamer without its hole),
`falls_fast`, `over_feed` (faster than its step says), `deeper_than_ap` (a pass cuts deeper than the `ap_mm` of its step), `wider_than_ae`
(it takes off many times what `ap_mm` by `ae_mm` is, or more than the tool takes in a slot), `tabs_do_not_hold` (once cut out of its sheet, fewer than
two tabs get hold of the part, or all are on one side: `error`; some of them do not: `warning`), `long_peck` (the drill goes in further than `peck_mm` without coming out), `no_pecks`
(it goes deep in one go), `hole_closed` (what goes right through is left closed, by its own steps or because nothing gets to what covers it), `fit_missed` (a hole is left outside the limits of its fit), `grip_gone` (a jaw or a clamp has nothing left to hold),
`loose_piece`, `stock_differs`, `tabs_left`, `shank_unknown`, `holder_unknown`; from the toolpaths, what they leave undone and why: `not_reached`, `not_cut`, `no_way_in`, `held_below`, `not_through`, `not_spotted`, `cone_left`, `clamp_in_the_way`,
`something_in_the_way`, `nothing_to_cut` (a `warning` if it comes of a value set by hand), `fewer_tabs`, `bevel_short`, `no_floor`, `no_edge`, `no_surface`, `tool_too_big`; from the files:
`gcode_differs` and those of the linter; and, of the part itself, `mesh_differs` (the mesh it works with is not the part). The window shows their text and never decides by a code it does not know: it goes by `level`.

A plan whose simulation finds errors **is done** (`done`): it is shown, with `gcode.blocked` saying why and no G-code file. So is one
with a notice of level `error`, of the plan or of a step: what the simulation of the material does not see, such as being held by a thin
wall or asking for more power than the spindle has. `simulation.ok` is only about the simulation: whoever gives files looks at `blocked`.
`failure` is for when there is no plan to show.

Codes of `notices` about how the part is held: `thin_grip`, `round_outline`, `short_grip`, `low_grip` (the four may be `error`),
`hollow_grip`, `no_rest`; and `no_spare_height` (`info`: the block is as thick as the part, and those two faces are not planed). They come from the shape of what is held, not from a force. In a setup held by jaws (`grip_mm` over 0) the first two boxes of
`keepout` are the jaws, and those after them, if any, the blocks that go beside a thin wall and that the person has to have ready: `clamping`
says their size. `outline_too_narrow`: the tool that cuts the part out does not get into some places of the outline.
Of what is left undone: `cannot_reach` (no setup gets to it, or it is only seen from a side and is not made there), `floor_too_deep` (for the
tools), `floor_in_the_jaws` (it is lower than what the jaws hold), `hole_not_whole` (the jaws are in the way of a hole),
`side_floor_not_flat` (a pocket cut from a side whose floor is not flat: its walls get no finishing pass). And of a fit:
`little_to_finish` (its last pass has less to cut than is published).
In a vise the steps of a hole (`spot`, `drill`, `bore`, `ream`, `tap`) may go lower than the jaws, between them, and even come out under the
block: `clamping` says which ones, so that no parallel is under them. Nothing else goes lower than the jaws.

`spindle_w` of a machine is what its spindle gives at its top speed without stopping, not what it takes from the wall. 0, or nothing, is
that it is not known.

Codes of the `notices` of a step: `over_power` (a `warning` if it asks for more than the spindle gives at that speed without stopping, an
`error` if for more than it gives for a moment), `spindle_unknown` (no power was given: nobody has checked it), `slow_for_its_feed` (the
machine cannot feed as fast as the published speed asks for, and so it turns slower), `small_dimple` (a narrower spot than usual, for lack of power), `tap_runs_on` (the tap goes on past its Z until the
spindle turns back), `dangerous_value` (a value set by hand, outside what is published; an `error` if it would break the tool), `leave_not_used` (a value set by
hand that no later step could take off), `mill_instead` (how much wider a hole that the spindle cannot drill has to be for a mill there is to open
it; the mill that would open it as it is, if with it there are files, is in the text of `over_power`), `pointed_bottom` (a bottom drawn flat that a
drill leaves as a cone, not lower than drawn: `info` under a thread, a `warning` if not), `thread_short` (how far the thread gets).

The second opinion runs the `camsim` of CAMotics: that of the variable `TALOS_CAMSIM` or, without it, the one in the `PATH`.

A **drawing** is data, not SVG: the page's security policy lets no foreign image in, and so the window paints it with its own
colours. `{"size": [w, h], "paths": [{"d": "M…", "kind": "visible|hidden|centre|dimension|section|stock|jaw|tool"}],
"texts": [{"x", "y", "text": Text, "anchor": "start|middle|end", "size": 3.5, "angle": 0}]}`, in mm of paper, Y downwards. `d` only
with `M L A Z` and numbers.

## The folder of a plan

| File | What |
|---|---|
| `plan.json` | `plan.schema.json` |
| `part.stl` | the part, binary STL, **part frame** |
| `result-<setup>.stl` | the material left after that setup, binary STL, frame of **that setup** |
| `paths/<operation>.f32` | the moves, little-endian float32, rows of 4: `kind` (0 rapid, 1 feed), `x`, `y`, `z` where it gets to, frame of its setup. The first row is where it starts (kind 0). Arcs already in chords (≤ 0.01 mm off) |
| `gcode/<nn>_<setup>_<tool>.nc` (`.ngc` for LinuxCNC) | what is run, in order (`kind: run`) |
| `gcode/by_operation/<operation>.nc` | each step on its own (`kind: operation`) |
| `sheet.en.html`, `sheet.es.html` | process sheet: self-contained, without scripts or network |
| `tools.csv`, `machining.json` | tool list; fingerprints of what was written, to know if the person touched it |

### When the app gives nothing of a plan

Before it shows the G-code folder, or prints the sheet, the main process of the app looks at the folder again, and refuses:

- if `rules` of the plan is missing, or is not the one of `options`; or if `options` does not answer;
- if `machining.json` (`{"format": "talos-machining-files/1", "files": [{"file", "bytes", "sha256"}]}`) is missing, or `plan.json`, any
  file of `gcode.files` or the sheet to print is not there or is not, byte by byte, the one it lists. A file that nobody lists is not looked at;
- if the solid of the part is another one, is gone, or the project does not answer which one it is now.

And the G-code, also with an error said anywhere in the plan or without the safety list confirmed.
