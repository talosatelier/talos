# Contracts — v0.23 (draft, 26-12-2026)

| File | What it fixes |
|---|---|
| `receipt.schema.json` | The common envelope of every receipt |
| `command.schema.json` | How a command is declared: input, `data`, codes, marks |
| `commands/prints.json` | The «does it print?» command (0.7.1): arguments, `data` and 27 codes, one retired |
| `cases/prints.json` | Its 45 cases |
| `assembly.schema.json` | The **assembly** (`talos-assembly/1`): printed parts, bought components, connections, joints (v0.10: `actuator_body_on`), clearances, assembly steps and loads |
| `examples/assembly_knee.json` | An example assembly: the knee of slice 2, with the real fixings from the servo's datasheet (thigh and tibia, not designed) |
| `datasheet.schema.json` | The **datasheet** of a bought component (`talos-datasheet/1`, D-051): each value with its provenance (a document of the manufacturer or a measurement published by a third party, with its fingerprint: D-365), the envelope as simple shapes, fixings, actuator (with an optional `dynamics`: how the servo moves; only the export to simulators uses it) and (v0.9) the `zones` it needs kept free. The datasheets live in `datasheets/` (today, `xl330-m288-t.json`) |
| `commands/{measure,fits,simulate,holds}.json` | The four commands of slice 2 (0.1.0; `fits` 0.2.0 since C3-A, 0.3.0 since D1, 0.4.0 since D2, 0.4.1 since D5b, 0.5.0 since F2b, 0.5.1 since brief 4 and 0.5.2 since brief 6; `simulate` and `holds` 0.2.0 since D2; `simulate` 0.2.1 since F2b and 0.2.2 since brief 4; `holds` 0.2.1 since D5b, 0.3.0 since C11, 0.4.0 since C12, 0.5.0 since C13, 0.6.0 since C14 and 0.7.0 since brief 5; with the English names, `measure` 0.3.0, `fits` 0.6.0, `simulate` 0.3.0 and `holds` 0.8.0; `measure` 0.3.1, `fits` 0.6.1 and `simulate` 0.3.1 since brief 26), all four implemented (`holds` in C6) |
| `cases/{measure,fits,simulate,holds}.json` | Their tables: 22, 28, 15 and 26 cases, against the operation, from the terminal and over MCP. 4, 0, 5 and 1 really slice: the ones that, without Bambu Studio, stay «NOT RUN» from the terminal and over MCP |
| `loads.schema.json` | The **loads file** (`talos-loads/1`): what `simulate` leaves in `output/loads.json` for `holds` |
| `examples/loads_knee.json` | The loads file of the knee from `test_parts/_rodilla.py` through the whole chain with Bambu Studio (30-11-2026) |
| `materials.schema.json` | The **materials table** (`talos-materials/1`) of `holds`: per filament type, XY and Z tensile strength and Z elongation at break, each with its value, its state (`source` or `test_part`) and its source, and whether it is confirmed with a test part. The default one ships with the command (`workers/talos_trabajadores/aguanta/materials.json`: PLA and PETG from the Bambu Lab datasheets) |
| `core/` | Formats of the core (request, job, state, executors, explanation, stages, machine check) and their codes (`codes.json`) |

## Where v0.2 comes from

Window B read 89 saved receipts from G-code gate 2.5.0 and 21 from slicing (block B2). Changes it brought:

- **The paths in `inputs` are relative** to the request's base folder. Absolute paths (base folder, detail folder) go
  in `context`, which `compare` does not look at. Today receipts carry absolute paths and two machines give different
  receipts.
- **Every file that can change the verdict is an input**, with its fingerprint: the rules and the accepted ones too.
- **`thresholds.origin`** gains `gcode_header`, `derived` and `tool_decision`, and there are `origin_detail`
  (text) and `rule`. Today the origin is free text.
- **«A mirar» becomes a verdict.** Today it is `passes` with a sentence «PASSES WITH n TO REVIEW»; of 24 saved `passes` receipts, none
  is clean.
- **`rejected` is split from `not_evaluable`.** Today everything that could not be handled comes out the same, with free
  text. `rejected` = the request is wrong (unreadable project, a part that does not exist, inconsistent rules);
  `not_evaluable` = the request is right but it could not be measured.
- **Stable codes.** Today `code` is 0, 1 or 2. The list in `prints.json` is new; the rule names of each finding,
  which are already stable, stay inside `data.gate`.
- **A part that does not fit on the bed is `fails`**, not an error: the question «does it print?» has an answer.

## What v0.3 adds (migration inventory of the prototypes, B2; internal document that is not published)

- **The part is one or more STL files** (`parts`). Slicing and checking run today without CadQuery; accepting STEP would
  force joining two interpreters and is not tested. A STEP is rejected with `unsupported_format`.
- **New code `relaxed_rule_not_accepted`**: today the gate fails on this even with zero failing zones (7 saved receipts
  like that).
- **«Idempotent» means «returns the saved job»**, not «re-slicing gives the same numbers»: the same test part
  re-sliced gave 9 457.0 s and 56.73 g once and 9 466.0 s and 56.74 g another time (measured by an agent).
- ~~A clean «passes» needs a three-perimeter project~~ **Corrected in v0.4:** with the default profiles `bloque_sano` passes
  clean; the «to_review» for two perimeters only fires on thin walls (measured by window B).

## What v0.4 changes (review of the command + MCP stretch, D-027 and D-029 to D-035)

- **`part_not_found` is retired from `prints`** (marked `retired`, not deleted): an input that does not exist is the
  core error `unreadable_input`, with no job and exit code 3 (D-027).
- **New code `part_not_on_bed`** (fails): a part whose lowest point was off z = 0 came out «passes» with half the part sliced
  (critical H1 of the B4 review, repeated by window B).
- **New codes `no_layers`** (fails: the slicer produces no layer; it does not tell a part thinner than a layer from a
  broken mesh, and in both cases it does not print) **and `slicer_warning`** (no evaluable: the slicer warns about
  something the command does not check, like an overhang in mid-air; it used to come out «passes»). From the second B4
  review.
- **New code `invalid_layers`** (rejected): `layers` with from > to meets the schema and only the operation can know it
  is not valid; without a code it ended in a crashed job.
- **`data.slicing`** can be an object with `error`, `reason` and `log` when the slicer fails.
- **The `input` of a declaration is a closed object** (without `patternProperties`) and `x-role` is only valid in a
  top-level field (D-032).
- **New core codes:** `input_not_allowed`, `base_folder_not_allowed`, `state_of_another_version`.
  `invalid_receipt` becomes retryable (D-035). The «what would work» hints hold for the terminal and for MCP.
- **A case table can expect an error with no job** (`expected.error`).

## What v0.5 adds (slice 2, block C0, D-047 to D-049)

The chain is `prints(STEP)` → `measure(STEP, print_receipt)` → `fits` → `simulate` → `holds`, and each step relies on the
receipts of the one before, matched by fingerprint. `prints` 0.5.0 accepts the part as STEP (one closed solid): it
slices the mesh it takes from it with the same code and the same tolerance as `measure`, and `measure` matches its receipt to
the solid by the STEP's fingerprint (the receipt's `part` input). The old chain, `measure(STEP)` → `prints(STL)` →
`measure(STEP, mesh, print_receipt)`, still works if the mesh is given:

- **The assembly names files by their path** relative to the base folder, and each one must also arrive as an input of
  the command (`solids`, `datasheets`, `measure_receipts`, `print_receipts`, `loads`): that way the core copies it and fingerprints it,
  and no file changes the verdict without a fingerprint. What the assembly names and does not arrive:
  `reference_without_input`.
- **The own coordinate system of a part's solid is the print one** (+Z up, resting on z = 0). It is the orientation
  `prints` slices and the one `holds` uses for the layers: there are not two places to declare it. The assembly's
  `placement` takes it to its assembled place.
- **The mass of a printed part comes from the grams of its slicing** (D-047). `measure` without slicing gives the geometry
  and the mesh, and answers «to_review» (`measured_without_mass`); with `print_receipt` (and `mesh` if an STL was sliced) it gives
  the mass. `simulate` rejects a part without mass from slicing: it does not estimate it with the density.
- **The centre of mass and the inertia from `measure` are those of the solid with uniform density.** A part with perimeters
  and infill does not distribute its mass like that: it goes in the receipt's `scope.does_not_cover`.
- **`holds` does not answer «passes»** while the material properties do not come from printed and broken test
  parts: the most it gives is «to_review» (`holds_unverified`). And `fits` with a datasheet not confirmed with
  the component in hand does not pass clean either (`fits_with_items_to_review`) (D-048).
- **Without a declared `assembly_steps`, `fits` is «no evaluable»:** not clashing in the assembled position is not being able
  to assemble.
- **What a schema cannot check** (repeated identifiers, references to bodies that do not exist, the `print_receipt` receipt
  of a mesh without `mesh`) is rejected by the operation with its code, not by the core: that way each case in the table
  meets the input schema and can be run through the three faces.
- **MCP tools (D-007, D-049):** three fixed ones (`status`, `cancel`, `explain`) + `prints` + these four = 8.
  Two remain, for `compare` and `view`.
- **Left for its block:** the loads file (`talos-loads/1`, C4), the materials table and the failure modes of `holds`
  (C5, C6). The `data` of the four commands are open inside: they are closed when each one is implemented.

Checked [C, 29-11-2026]: the example meets the schema, is consistent inside (each identifier named exists, the actuator is
a component, every body and every connection appears in some assembly step) and fifteen changes it must not accept are
rejected at the changed field (class `ContratoDelConjunto` in `pruebas/test_contratos.py`); the four declarations meet
`command.schema.json` and go into the binary; `talos explain` lists them in `without_executor` and calling them gives
`command_without_executor`. **Not checked:** that the contract is enough to implement the commands (to be known in C2 to C6),
and all the dimensions of the example.

## What v0.6 adds (slice 2, block C7: `prints` for robot parts)

`holds` has to calculate with what was really sliced; a robot part often carries supports; its strength depends on
tops and infill. `prints` 0.6.0:

- **`data.print_settings`**: the settings that govern mass and strength (material, layer heights, widths, perimeters, infill,
  solid layers, supports, brim, raft, temperatures, orientation), as they were applied to the part (header of the sliced
  G-code with what its object and its plate override), not from the project; `keys` says which key each field comes
  from and `missing` what it does not carry. Density and diameter are also still in `data.slicing` (`measure` reads them):
  they are the same.
- **Supports and raft do not give false failures (B14)**: the raft and the support-only layers are not compared with the
  CAD, and the part on a raft is lowered to its floor. What is thin in the part next to a support still fails and,
  without supports, the slicer's warning still comes out.
- **Tops and infill (B13), checked in the G-code**: new code `missing_skin` (fails) and `empty_infill` (to_review), with what
  was measured in `data.skins` (also `perimeters` counted in the G-code and `no_solid_layers`).
- **After review C7-R (C7-A)**: `data.print_settings` says what was applied to the part (the 3MF's object and plate override
  the header) with `sources`, `unresolved` and `derived`; new code `body_only_on_support` (to_review: a whole part in
  mid-air held up only by support), with its case `parte-entera-sobre-soporte` and the test part
  `parte_en_el_aire`.
- **Detail paths**: every path of a file the command leaves (in `data.slicing`, `data.gate` —also `input.3mf`,
  the commands of `next_commands` and the `changed_rules` file— and `data.meshes`) is relative to `context.detail_path`
  and starts with `output/`. The inputs do not carry the prefix: they go as the request names them
  (`data.slicing.project` and `.piezas`, `data.meshes[].part`, and the bare name of the part or of the project
  inside a sentence), and neither does what the slicer says verbatim (`data.slicing.warnings`). The test goes through all
  the strings of the receipt that look like a file path.

## What v0.7 adds (slice 2, block C4: `simulate` 0.1.0)

- **`simulate` implemented.** New inputs: `min_margin` (default 2, «proposal, no source»: ROBOTIS does not say what
  fraction of the stall torque to use) and `temperature_c`, `holding_hours`, `cycles`, which are only carried over to
  the loads file (`usage`). New `data.to_review`. New codes: `enough_torque_unverified` (to_review: the motors hold the pose with margin, but
  with unmeasured datasheet values or assumed masses of what moves; with the real XL330 datasheet, the knee gives this)
  and `invalid_measure_receipt` (rejected: what arrives in `measure_receipts` is not a `measure` receipt as the core publishes it, or there
  are two for the same solid; without it, a broken JSON had no code).
- **`talos-loads/1`** (`loads.schema.json`): gravity, voltage, margin, `usage` (with `undeclared`), per joint its torque
  at each angle of the sweep, and per case (`hold_<joint>`, sustained; `stall_<joint>`, brief) what goes through
  each cut: force and moment received by the body on the hanging side, about the centre of its connections, split by the
  part of the component where they grip, and the moment along the joint axis at the cut with its output.
- **Assembly:** optional `screw.mass_g` (if missing, `simulate` assumes it is steel). **Datasheet:** optional
  `center_of_mass_mm` (if missing, `simulate` takes the volume centre of its shapes and marks it as assumed).
- Checked [C, 30-11-2026]: the `simulate` table through the three faces with the real worker; with Bambu Studio
  02.08.02.61, 11 of 11 from the terminal and over MCP (103 s); without it, 6 and 5 «NOT RUN» (the ones that need the
  mass of a real slicing); against the operation, all 11 (the five with the synthetic slicing). The loads example comes
  from the chain `prints(STEP)` → `measure(STEP, print_receipt)` → `simulate` of the knee from the `talos` terminal, and
  validates against its schema; the `axis_moment_nm` of its output cut is the torque of its joint. **Not checked:** that
  `holds` can read it as it is (to be known in C6).

### C4-A fixes (after the adversarial review of `simulate`; still 0.1.0 and `talos-loads/1`: not published)

- **The real worst pose.** Each joint is checked with the joints that influence it (upstream and downstream): with only
  one, an exact maximum (`search.method` `closed_form`); with several, a grid and ascent (`grid_and_climb`) and a safe
  bound `torque_bound_nm`; if what was found passes the margin and the bound does not, `worst_pose_not_proven` in
  `to_review` and there is no «passes». `data.joints[]` adds `pose`, `torque_bound_nm`, `margin_bound` and `search`.
  `step_deg` ≤ 30. `hold_<joint>` and `stall_<joint>` are in the full pose; `torque_by_angle` is the sweep of
  the joint with the others in it.
- **`stall_<joint>`:** `axis_moment_nm` = ± stall torque (before, weight torque + stall); it lacks the reaction of the
  end stop, and the note and `does_not_cover` say so.
- **Cuts:** a bracket or an adapter between the actuator and its parent or its child no longer gives false statically
  indeterminate cuts; an actuator without connections on one side, `actuator_without_connections` in `to_review`.
- **Datasheet:** two `stall_torque` rows with the same voltage → `invalid_datasheet`; a voltage between two rows uses the
  lower torque of the two.
- **Order of the rejections:** without a base goes before without joints; a broken datasheet before one without an
  actuator.
- **Servo the other way round:** the actuator's body goes with the `parent` of its joint; a servo with its body on the
  part that rotates cannot be declared today (the `invalid_assembly` message says so). Since v0.10 it is declared with
  `actuator_body_on`.
- New case `pata-en-cadena` (12 cases).

## What v0.8 adds (slice 2, block C6: `holds` 0.1.0)

- **`holds` implemented.** Inputs: those of `simulate` plus `print_receipts` (`prints` receipts of each part, matched
  by the fingerprint of its STEP), `loads` (the `simulate` file), `materials` (optional), `min_safety_factor` (default 1
  on the already reduced allowable) and `section_step_mm` (new, default 1; > 0 and ≤ 5). It reads the assembly, the
  datasheets, the solids and the measurements along the `simulate` path, with the same codes (new in the declaration:
  `no_joints`, `datasheet_without_actuator`, `invalid_measure_receipt`, `measure_receipt_of_another_solid`, `part_without_mass`) and one of its own,
  `invalid_print_receipt`. 20 codes.
- **Loads:** they validate against `talos-loads/1` (without jsonschema in the worker: a validator of the subset the
  schemas use, compared with jsonschema in the tests), their assembly fingerprint is that of the one that arrives, and
  its own kinematics (without MuJoCo) puts the centre of the connections of each cut at its `point_mm` (≤ 0.001 mm).
- **Connections** by formula, each screw and case a row: shear and tension of the screw (4.8 steel assumed, against its
  yield strength; NASA RP-1228), crushing under the screw and edge distance in each printed part (1.5·d rule; to_review below 3·d) and
  pull-out of the thread formed in plastic (DuPont). A thread in a component is not calculated (`thread_without_data`).
- **Sections** of each printed part as a beam between its two furthest load points, with the shell of its print
  settings, the allowable reduced by the load factor (Ticona, table 7.01) and by the layer orientation
  (Z* = min(Z, 0.5·XY)). Each station in `output/sections.json`.
- **After its review (C6-A, same 0.1.0, not published):** the loads file carries `hold_<joint>` and
  `stall_<joint>` for each joint and, in the stall case, the output torque = `stall_torque_nm` (if not,
  `invalid_loads`); the part with a single load point carrying more than its weight goes to `part_not_held_anywhere`;
  the shell by directions (walls along the layer plane, tops along the normal; without skin, area 0); stations also where
  the section changes (mesh vertices) and the edge at every height of the screw's stretch; several branches as a
  composite section (the joint torque and Δ whole to its branch; branches without a path between loads discarded,
  `branch_without_path`; torsion as a couple of forces, `torsion_in_branches`); stations more than 15° off the material, not
  calculated (`path_off_axis`); oblique allowable by Tsai-Hill, σ–τ safety factor with adm_τ = Z*·factor/√3,
  torsion with the inscribed circle or Bredt, 3·V/A in the shell and the screw against Re = 320 MPa. Each section row
  carries `zone_not_calculated_mm` and `discarded_branches`.
- **`stall_<joint>`:** the added torque Δ goes through the output cut, through the cuts whose `hanging` contains its
  own, and through those of the actuator's body (path through the end stop), and constant through the sections of its
  parts.
- **Nothing passes** with the default table (D-048): `holds_unverified` at most. «holds» is only given with all
  materials confirmed and nothing in `to_review` (proven in a verdict test: with the XL330 there is always something to
  review, its thread).
- Checked [C, 30-11-2026]: the table against the operation, 13 of 13 (the healthy one with synthetic prints, without
  Bambu Studio). The terminal, MCP and Bambu Studio parts, in the block report.

## What v0.9 adds (brief D1: `fits` 0.3.0, the connection with a gap and the datasheet zones)

An outside agent designed a knee with TALOS alone (1-12-2026) and `fits` gave it «to_review» only for the unmeasured
datasheet: it did not see that its twelve screws closed 0.25 mm of clearance by bending the parts, or that an arm of the tibia
covered the exit of the servo's cables.

- **`data.connections[].gap_mm`** (and `gaps`): what the screw closes when tightened, along its axis and in the disc of
  its head, between the part where the head bears and where it threads, adding up the gaps with the parts in between; 0
  in contact, null if the material of one is missing. `length.goes_through_mm` does not change (it still counts the gap
  inside). Above **`max_connection_gap_mm` = 0.05 mm** (`tool_decision`: below it is modelling tolerance), «to_review»
  `connection_with_gap`; `clamped` does not change. `scope.does_not_cover` says that the stress of closing the gap is not
  calculated. (The threshold cannot be changed by request: `fits` does not accept `thresholds`, like its others.)
- **`zones` in the datasheet** (`talos-datasheet/1`, optional field): places the component needs kept free (`connector`,
  `cable`, `access`, `ventilation`), with their `component_part` (they move with it), a box or a cylinder (`shape`), `purpose` and a
  single `status` (`source`, `measured` or `assumed`; if any dimension is assumed, the whole zone goes as `assumed` and
  the note says what comes from the source). **They are not material**: no clashes, no masses, no `simulate` and no
  `holds` (a test checks that those commands do not read them). They can overlap their own component.
- **`fits` checks each zone** against every body that is not of its component (of a screw that goes through it or
  threads into it, only the head), assembled and in the sweep of each joint (the zone rotates with its part and counts
  for the step's arc, with the same guarantees as the clashes); in the assembly steps, no. Invaded = common volume
  > 0.01 mm³. A `source` or `measured` zone: **fails `zone_invaded`** (precedence: behind `collision_when_turning` and ahead of
  `not_enough_clearance`: a clash prevents assembly; an occupied zone prevents using the component). An `assumed` zone:
  «to_review» `assumed_zone_invaded`, one per zone, with the note of the assumption. `data.zones`: each zone with its
  invasions (assembled, all of them; when rotating, those of the first angle on each side), the free range per joint
  and `min_air_gap_mm` (with its body, joint and angle). The datasheet values used (`datasheet_not_measured`) also count the zones.
- **`tight_step` with `tightens_later`**: if what passes and what it passes against are joined by a screw from a later
  step and the step slides normal to that screw's axis, the text says that it is the face a screw clamps later and that
  rubbing there is expected (so as not to open a gap to remove the warning). If the step goes along the axis, no (that
  face separates when pulled out: the rubbing is on another one, like a tab in its slot).
- **The XL330 datasheet** carries `cable_1` and `cable_2`: x ±(6.1…9.9), y −14…−4 and the rear face z = −19.5 measured
  on the official STEP (the strips of its two connectors, mouth towards −Z); the 4 mm depth behind (down to z = −23.5)
  is assumed. That is why the default knee (`test_parts/_rodilla.py`) stays «to_review» but with two more
  `assumed_zone_invaded`: the rear disc of its tibia (Ø18, z −25.5…−22.5) goes 1 mm into each zone, 2.895 mm³.
- `fits` table: 19 cases, two new ones: `rodilla-con-hueco` (the agent's knee, `test_parts/_rodilla_horquilla.py`:
  «to_review» with twelve `connection_with_gap` of 0.25 mm and the two invaded zones, 7.41 mm³ each) and
  `rodilla-zona-invadida` (the default one with a test datasheet of source zones: `zone_invaded`). 16 codes.

## What v0.10 adds (brief D2: the servo with its body on the rotating part; `fits` 0.4.0, `simulate` and `holds` 0.2.0)

Two servos go in the MicroDuck thigh: the knee one with its body in the thigh (the parent) and the hip pitch one with
its output towards the hip (the body in the child). And to calculate the leg standing up, the base is the foot: the same
servos end up with their body in the child. Up to v0.9 that could not be declared (D-059).

- **`joints[].actuator_body_on`** (`parent` | `child`, default `parent`; `format` stays `talos-assembly/1`): which side
  of the joint the actuator's body goes with (its shapes, its `on: body` fixings, its zones of that part and its mass);
  the output and the support go with the other. The axis, the zero and the sign of the joint do not change (the angle is
  that of the child relative to the parent about `axis.direction`). An assembly without the field gives the same as
  before (checked with the default knee: the same `data` in the three commands; only the version changes and, in
  `simulate`, the assembly fingerprint if the field is written).
- **Consistency** (`invalid_assembly`, in the three commands along the `fits` path): a connection that grips the
  actuator's body (`on: body` fixing, or no fixing) must join a part on that side; one that grips its output or its
  support, a part on the other. The message gives the joint, the connection, the part and the side, and says that with
  the body screwed to the other side it is `actuator_body_on: <the other>`. A part's side is the joint body it reaches
  through the connections that do not grip that actuator; if it reaches none, it is not checked (the old rule holds:
  «it moves nothing»). A component moves one joint at most (it already was so).
- **`fits`**: the groups each joint rotates come from there (sweep, clearances, zones, assembly, connections).
  **`simulate`**: the component's whole mass goes with its body, to the MuJoCo body on its side; torque, worst pose, bound
  and cuts the same on the new model. The D-059 message disappears. **`holds`**: no code changes; its cuts already say
  the part of each interface, so the torque enters through the output connections (whether in the parent or in the
  child) and leaves through those of the body. `talos-loads/1` does not change: `holds` reads the assembly.
- **A component that moves no joint** (without an `actuator` naming it) stays the same: it goes whole (body, output and
  support together) with what joins it.
- New test parts `assembly_`, `simula_` and `aguanta_pata_dos_servos` (`test_parts/_pata_dos_servos.py`): case
  `pata-dos-servos` in the three tables (`fits` «passes», `simulate` «enough_torque» with 5.64×, `holds`
  `connection_does_not_hold`: with D-062 the knee's stall torque reaches the hip plate).

## What v0.11 changes (brief D5b: fixes from adversarial review D5a and from the D3 leg; `fits` 0.4.1, `holds` 0.2.1)

No new or retired code; the case tables do not change (same verdicts and codes).

- **`fits` 0.4.1.** `data.connections[].gap_mm` is measured differently (H2, H3, H13): what it joins, trimmed by the
  cylinder of the head radius around the screw's axis, is ordered by the geometry from the head (not by the order of
  `joins`) and the gap between two consecutive ones is the **minimum distance** between them; the sum is `gap_mm`. With
  the screw tilted 3° and 5° between plates 0.25 mm apart it gives 0.25 (before, 0.041 and 0), and `joins` out of order
  gives the same as in order. Something in `joins` without material in that cylinder (a spacer with a hole larger than
  the head): `gap_mm: null`, `gap_without_material` with the list and a new «to_review» **`gap_not_measured`** (D-052). The
  text of `thresholds.max_connection_gap_mm` says what is measured. A joint with a limit at zero (`[-90, 0]`) and zones no
  longer crashes (H1). `actuator_body_on` on a joint without `actuator` is `invalid_assembly` (H11; the assembly
  schema requires it with `dependentRequired`), and the consistency message for a connection to the actuator without
  `mounting_hole` says it is taken as the body and that the fixing should be declared, without proposing the field's other
  value if that does not fit either (H12).
- **`holds` 0.2.1.** A part with a single load point through which the stall torque passes (path from the base through
  the end stop, or the end one that pushes while locked) no longer «only carries its weight»: `part_not_held_anywhere` with
  the force and torque that pass and in which case (H4). The base with two or more load points: `part_not_held_anywhere`
  (it is the base, with the resultant that reaches it, in the stall case with the torque) and state `not_held` in
  `sections`, not `part_not_in_equilibrium`; and `scope.does_not_cover` says so (H5). A load declared outside the part (the
  straight stretch to it leaves the material) no longer makes the command crash: «to_review»
  **`stretch_outside_material`**, state `outside_the_material`, and a station with less section than one extrusion line is
  not calculated (`thresholds.min_section_area_mm2` = 0.08 mm², H14). In the cut of a joint with output and support, the
  moment along that joint's axis goes entirely through the output **in all cases** (also the stall torque of another
  joint on its way to the base); with non-parallel axes, only its component along that axis (H15).
  **`data.sections_by_part`** (`calculated` and `not_calculated` with its reason) and the message of the four verdicts
  with «sections calculated in N of M parts; not calculated: …» (H16).
- Changes in the receipts of the default test parts (with numbers in `test_parts/README.md`): `fits`, only the text of
  the gap threshold; `holds`, the thigh of the default knee becomes `part_not_held_anywhere` (0.478 N·m in
  `stall_rodilla`), the hip of the two-servo leg says it is the base and the torque that passes (0.547 N·m), and the
  message and `sections_by_part`.

## What v0.12 adds (brief F2b: the mesh part; `measure` 0.2.0, `fits` 0.5.0, `simulate` 0.2.1, `holds` 0.2.2)

A part born as a mesh (the T-rex skin made in Blender) goes in **as an STL**, not as a faceted STEP (D-074).
New dependency: `manifold3d` 3.5.5, Apache-2.0 (D-075).

- **Reading** (`talos_trabajadores/comun/malla.py`, the same for both commands): binary or ASCII STL (the latter, with or
  without the UTF-8 BOM mark in front: review F2b-R2, R5), by the `.stl` extension (3MF, OBJ and the rest stay in
  `unsupported_format`). It is valid if it is a closed mesh (each edge in two triangles), consistently oriented and
  facing outwards (positive volume), a single body, with finite numbers and without degenerate triangles that break it;
  since review F2b-R (H1 and H2), also with positive total volume, each cavity entirely inside the outer shell without
  touching it, the cavities neither overlapping nor one inside another, and **not cutting itself**: crossings are looked
  for between all pairs of triangles with no vertex in common whose boxes touch and, since review F2b-R2 (R1), between
  those with a single vertex in common if the triangles of that vertex, seen from its normal, do not make a turn without
  overlapping (the bipyramid over a pentagram passed with 31 % extra volume); a crossing spanning less than 0.001 mm is
  tolerated (two surfaces brushing at float32 precision). Measured cost and decision, in D-074. If not, today's codes
  (`solid_not_closed`, `several_solids`, `unreadable_solid`; in `fits`, `unreadable_solid` with the reason), saying what
  and where; nothing is repaired. A truncated file, a header that lies about the number of triangles, a STEP named
  `.stl` or arbitrary bytes: rejection with a code, never a crash.
- **`measure` 0.2.0.** `solid` can be an STL: exact volume, box, centre and inertia of the polyhedron (without OCCT); the
  fingerprinted mesh is the part itself (`data.mesh.is_the_part`; with a `mesh` from another file,
  `mesh_of_another_solid`; `mesh_tolerance_mm` is not valid); the mass, from a `prints` receipt that sliced **that
  same STL** (`print_receipt_of_another_mesh` if not). `data.solid` says `geometry: mesh`, `format` and `triangles`. A
  STEP gives the same as with 0.1.x except the version and the text of `unsupported_format` («is neither a STEP
  nor an STL»); an STL with a STEP extension is no longer `unsupported_format` but `unreadable_solid` («it is an STL with a
  STEP extension», like the STEP with an STL extension), and the «what would work» of `unreadable_solid` and `several_solids`
  holds for both (review F2b-R, M4; case `stl-como-solido`). Four new cases: `malla-stl-sin-laminar`,
  `malla-stl-con-laminado`, `malla-stl-abierta`, `malla-stl-dos-cuerpos`.
- **`fits` 0.5.0.** A part of the assembly can be an STL. Every pair that includes a mesh is measured on meshes with
  manifold3d: exact common volume between polyhedra (clashes assembled, when rotating and at each assembly step, zones)
  and minimum distance between triangles (clearances, assembly clearance, heads); the OCCT body that makes the pair (another
  part in STEP, a screw, the shape of a datasheet) is tessellated once with `measure`'s default tolerance (0.01 mm,
  0.1 rad). Screws that go through a mesh: cuts by planes normal to the axis and rays around the axis (the same questions
  and thresholds as in STEP; the Ø and the offset of a hole that clashes, by a circle fitted to the cut). Same codes and
  thresholds, plus one; nothing new gives «passes» for not knowing. **`mesh_not_evaluable`** (no evaluable, review F2b-R,
  H3): if the mesh engine cannot measure (manifold3d does not accept a mesh, OCCT does not tessellate a body, any other
  exception inside a measurement with a mesh), the command stops at that step with a receipt that names the bodies and
  the step, what was measured before in `data` and the cut in `scope.does_not_cover`; never a crash without a receipt. The
  nodes of the OCCT tessellation are merged below 1e-7 mm (OCCT's Precision::Confusion): merged by exact equality, a
  rotated body (not parallel to z) left the mesh open and brought the command down. `data.mesh_engine` (only if
  there is a mesh) gives engine and version, the rule, each mesh part with its triangles, the tessellation tolerance and
  what was tessellated; `thresholds` carries `tessellation_tolerance_mm` and `tessellation_angle_rad`, and `scope` what it does
  not cover (the self-crossings of a mesh that are tolerated or not compared, the tessellation error of the STEP files
  that make the pair). **Tessellation uncertainty** (review F2b-R, H5; D-076): the mesh of an OCCT body with curved faces
  departs from it up to the tessellation tolerance (flat faces come out exact; if OCCT measures a face further off, as in
  spheres and cones, it is tessellated finer until it is within; since review F2b-R2 (R2), if that OCCT measurement does
  not drop by at least 25 % between two consecutive tessellations, as in a B-spline with poles, refinement stops: the
  mesh is measured by sampling, points of its triangles projected onto the curved faces, and it is only valid if what
  was measured stays within half the tolerance or less; if not, `mesh_not_evaluable` saying what was measured; what was
  sampled goes in `data.mesh_engine.sampled_deviation` and in `scope.does_not_cover`, «sampling, not a bound»), so a
  distance between that body and a mesh carries ± that tolerance, and a common volume, some bounds (the body's mesh
  without and with the band of its curved triangles widened by the tolerance, built only next to the common part and the
  other part). Only what is decided with them is decided: a clearance meets if measured − uncertainty reaches the minimum
  and fails if measured + uncertainty does not reach it (`clearances[].uncertainty_mm`, `met` null in between); a
  clash (assembled, when rotating, at a step, a shank through its hole, a zone) if the lower bound exceeds 0.01 mm³
  (`volume_between_mm3`); the head bears or not, the gap of a connection, a close pair or a tight step, with their
  uncertainty. What stays in between goes to «to_review» (`clearance_undecided`, `volume_undecided`,
  `seating_undecided`; `connection_with_gap`, `close_pair_without_clearance` and `tight_step` with «may be»), the free range
  of a joint ends before an undecided angle and a step with an undecided stretch stays `free` null. A rub (less than
  0.01 mm³) that the tessellation does not let you see is not noted. Two meshes, or two OCCT bodies, are measured exactly
  (uncertainty 0): **a part in STL is the part** (what is manufactured); its error against the design it came from is
  not known, and `scope.does_not_cover` says so (review F2b-R, H6). If a screw lands on an opening of a mesh that is not a
  circle (a slot), `holes[].opening_not_round` and the message say so instead of «there is no hole» (same code as in
  STEP; H4), also with a round hole next to it: the opening the screw's line passes through is checked first, and only
  if it passes through none, the nearest circle (review F2b-R2, R4). **An assembly of STEP only does not go through the
  mesh engine:** same receipt, value by value, except the version and the uncertainty fields (always present: 0, or the
  volume twice in `volume_between_mm3`) (checked on the case tables, below). Three new cases: `dos-piezas-en-stl`
  («passes», as in STEP), `rodilla-muslo-en-stl` («to_review», as in STEP) and `stl-abierto` (`unreadable_solid`).
- **`simulate` 0.2.1 and `holds` 0.2.2** do not read meshes: with a part in STL, `unreadable_solid` saying they need the
  STEP (before, the same code with «the file ends before “END-ISO-10303-21;” (it is cut short)», which was not true).
  Nothing else changes: their receipts with STEP are the same as before except the version.
- `assembly.schema.json`: `parts[].solid` says STEP or STL.
- **Out of scope:** `holds` on meshes, press fits, 3MF (today `unsupported_format` in `measure`; in `fits` a `.3mf` is
  read as STEP and gives `unreadable_solid` with «it is cut short», which is not the cause: checked on the operation on
  2-12-2026).

## What is checked and what is not

- The schemas are well formed; `prints.json` meets `command.schema.json`; each case uses a declared code, with its
  verdict and its exit code; a receipt with the real shape of the fields validates, and each mutated receipt (an absolute
  path or one that leaves the base folder, a free origin, an undeclared key, «passes» with a partial analysis…) is rejected
  for its reason. It is checked by `pruebas/test_contratos.py`, which the CI runs and which holds for every command in
  `commands/` and every table in `cases/`: `python3 -m pip install -r contracts/pruebas/requisitos.txt` and
  `python3 -m unittest discover -s contracts/pruebas -v` (`TALOS_CONTRACTS=<folder>` points it at another copy of the
  contracts).
- **`prints`: the table runs through the three faces with the real worker** [C, 29-11-2026]: against the operation in
  Python, from the terminal and over MCP (`core/talos-mcp/tests/casos_se_imprime.rs`). With Bambu Studio 02.08.02.61 and
  the neutral project, 45 of 45 (v0.6, repeated on 30-11-2026 through the three faces). Without it (the CI), only the
  ones that do not slice run and the rest stay «NOT RUN», stated and counted.
- **`measure`: the table runs through the three faces with the real worker** [C, 29-11-2026]. The base of each case is
  made by its test part (`test_parts/solido_*.py`, one per case; `test_parts/README.md`), the same for all three:
  - against the operation in Python (`workers/pruebas/medir/test_contrato.py`): all 19 (18 until review F2b-R,
    which added `ni-step-ni-stl`; 31 s without Bambu Studio, on 2-12-2026, with 18); without Bambu Studio, the four
    «measured» ones with the synthetic receipt in place of the real one;
  - from the terminal (`talos measure … --until-done`) and over MCP (`core/talos-mcp/tests/casos_medir.rs`, the same
    runner as the `prints` table): with Bambu Studio 02.08.02.61, the 18 through both faces, same verdict, code,
    exit code and job identifier (114 s, measured on 2-12-2026; with the 19 of review F2b-R, 19 of 19 in 75 s on two
    cores, the same day; the 14 of v0.11, 68 s on 29-11-2026); without it (as it runs in the CI), 14 (80 s on two
    cores, on 2-12-2026; 15 since review F2b-R, not measured), and the four «measured» ones (`cubo-con-laminado`,
    `cubo-con-laminado-de-stl`, `cubo-macizo-masa-cuadra`, `malla-stl-con-laminado`) stay «NOT RUN»: their print
    receipt comes from a real slicing.
  - The print rejections and `inconsistent_mass` use a synthetic `prints` receipt (the real operation with a fake
    slicer; that it carries the real one's keys is checked by `measure`'s `test_bambu_real`), not one from a slicing.
  - **Not checked by the table:** `cubo-macizo-masa-cuadra` only requires `measured` (the grams do not exceed the solid
    × 1.05); that they do not fall short (±5 % of volume × density) is checked by `measure`'s `test_bambu_real`, not the
    table. The receipt's numbers (volume, centre, inertia) are not checked by the runner, only verdict and code; the
    operation's tests check them.
- **`fits`: the table runs through the three faces with the real worker** [C, 30-11-2026]. The base of each case is
  made by its test part (`test_parts/conjunto_*.py`, one per case, on the parametric knee `test_parts/_rodilla.py`): the
  assembly, its STEP files and the XL330 datasheet; the base request is the knee's and each case changes its own part:
  - against the operation in Python (`workers/pruebas/encaja/test_contrato.py`): all 23 (160 s, on 2-12-2026), and
    the message of each broken variant names the part, the screw, the joint or the angle concerned;
  - from the terminal (`talos fits … --until-done`) and over MCP (`core/talos-mcp/tests/casos_encaja.rs`, the same
    runner): the 23 through both faces, same verdict, code and exit code (377 s with eight cores, measured on
    2-12-2026; the 16 from before, 224 s on 30-11-2026). None needs Bambu Studio: they run the same in the CI.
  **Not checked:** that the knee really assembles (nothing printed or assembled), the dimensions of the servo's
  datasheet not confirmed with one in hand (that is why the healthy knee gives «to_review»), the shape of the screw heads
  (assumed) and what happens between two angles of the sweep or off the straight path of each assembly step.
- **The part in STL (v0.12)** [C, 2-12-2026]. Through the tables, the seven new cases (four of `measure`, three of
  `fits`) through the three faces, in the counts above. Against the operation, 58 tests (`malla/test_lectura.py` 22,
  `medir/test_malla.py` 13, `encaja/test_malla.py` 21, `simula/test_malla.py` 2): hostile reading, each rejection, exact
  measurements, the F2a control (30 × 20 × 10 box with a Ø6 hole: 5 717.3738 mm³ in fine STL against 5 717.2567 exact;
  clearance of the Ø5 pin, 0.499844 against 0.5; with Ø6.2, 19.1558 mm³ in common against 19.1637 by calculation),
  analytical answers and screws in a mesh with their STEP twin. An assembly of STEP only gives the same receipt as v0.11
  value by value in the 61 cases of the four tables against the operation, except `command_version`, the text of
  `unsupported_format` and the fingerprint of the synthetic print receipt (made on each pass). Mutants of the new
  checks: 27, 25 die, and the other 2 do not change any output.
  **Not checked:** a mesh that cuts itself, a mesh that `comun/mesh` accepts and manifold3d does not (tested with a
  double), screws on the real meshes of the foot (its assembly has none) and the tessellation error of the OCCT bodies
  that pair with a mesh beyond the control and the test parts.
  **Not solved (review F2b-R2, R3):** a valid mesh with thousands of long thin triangles touching in the same area (fan
  tops) puts `measure` above its 300 s cap and it comes out `timed_out`, honest but with a good part: a R20 × 10
  cylinder with 50 000 sides and fan tops (200 000 triangles) takes 510 s for the reading alone (3-12-2026, one core;
  425–627 s in the review). All the slivers of a top share the centre vertex, so their boxes touch two by two and the
  crossing search compares them all (D-074).
- `data.slicing` and `data.gate` are open: they are closed with the B2 migration inventory.
- The sentences of the codes and the «what would work» hints are a proposal; they are adjusted when the operation is
  migrated.
- It moves to v1 when the case table runs against the operation, the command and MCP.

## Format of a case table

`cases/<command>.json`: list of cases with `id`, `what_it_tests`, `test_part` (script that generates the part, or `null`),
`request` (what changes relative to the base request) and `expected` (`verdict`, `code`, `output` and, if needed,
`complete`, `data_contains`, `id_other_than` —another case whose job identifier must be different— and `on_repeat`
—what happens when the same request is launched a second time: `same_id`, `relaunched`—). A case can also carry
`edits`: `{path of a receipt: {"key.inside": value}}`, what is changed in it by hand after publishing it. Each case is
run three times: against the operation in Python, against the `talos` command and against MCP with a real client. The
three must give the same.

A case that ends in an error with no job (D-027) carries `expected` with `error` (a code from `core/codes.json` with
verdict «error») and `output: 3`, and nothing else: there is no receipt or identifier. That case is only run against the
command and MCP (over MCP, `isError` true and the same code): the core gives the error before starting the operation.
The receipts the test part leaves (synthetic, or from the operation run in the process) were not published by the
core: the runner passes them through it before using them (`core/talos-mcp/tests/corredor/publicar.rs`, D-144).
`expected.code` can be a code of the command or one from `core/codes.json` with a verdict (a core receipt).

The files a case needs and that `.gitignore` forbids (a truncated 3MF, for example) are generated by the case itself
when it runs; they are not kept in the repo.

## From the declaration to the job request

The caller (terminal or MCP) gives the arguments that `input` describes. With them the core builds the job request
(`contracts/core/request.schema.json`), the same through both faces:

- An `input` field marked with `"x-role": "<role>"` is a file path (or a list of paths), relative to the base
  folder. It goes into `inputs` with that role: the core copies it, fingerprints it and the worker reads the copy. It
  is only valid in a top-level field, and the `input` is a closed object (D-032).
- The base folder is, from the terminal, the folder the call is made from; over MCP, the `base_folder` argument, which
  must lie inside an allowed root of the server (D-029). An input is a regular file inside it (D-023, D-030); at most 64
  per request and `max_input_mb` among all of them (D-034).
- Everything else reaches the worker as it is, in `parameters`.
- The thresholds a command applies are written in the receipt by its operation; if they come from a rules file, that
  file is one more input.

## What v0.13 adds (brief ICM-2: projects by stages)

- **`core/stages.schema.json` (`talos-stages/1`, D-096):** what `talos stages <project>` answers: the five stages, why
  each one is pending, which one is next and what it does not check. It is terminal output, made so that the desktop app
  can draw it later. `stages` becomes a reserved name: no command can be called that.
- **`short` in a command's declaration (D-098):** what comes out of `data` when its receipt is shown short.
  `to_detail`, the fields that never say whether something is wrong; `rows`, the lists from which the passing rows
  come out, with the condition in a JSON schema or against a threshold of the same receipt; `thresholds`, which ones
  decided each code or each kind of «to_review». It says what **comes out**: a new field, or a command without `short`,
  goes whole. Optional, and it does not change the command's version: neither what it measures nor its receipt are
  different.
- **`short.yardstick` (D-120):** the optional arguments that move the verdict, each with its value if nobody asks for it
  (`default`) and, if needed to understand it, the part of `data` that says what was asked for (`at`). From there come
  the short receipt's `non_default` —only when there is one— and the `talos stages` warning; the `at` part of what was
  asked for does not go to the detail (one's own materials table goes whole; the default one, no). A new optional
  argument goes in `yardstick` or, with its reason, in `SIN_VARA` of `pruebas/test_contratos.py`: if it is in neither, the
  test fails. With it, a case that asks for it.
- **`rows.tightest`:** of the rows that come out because they pass, the one with the lowest number, with the fields
  stated. The connections of `holds` carry it.
- **New cases**, the ones that ask for what is not default: `tolerancia-de-quien-pide` (`measure`), `paso-de-quien-pide`
  (`fits`), `margen-de-quien-pide` (`simulate`), `materiales-de-quien-pide` and `coeficiente-de-quien-pide` (`holds`).
- **`core/short-receipt.schema.json` (`talos-short-receipt/1`) and `core/receipt-detail.schema.json`
  (`talos-receipt-detail/1`):** what MCP answers. They are not receipts: no command accepts them as input.
- **`core/explanation.schema.json` moves to `talos-explanation/2` (D-099):** of a command, its fields and the names of
  its codes by verdict; `detail` gives a whole part (`codes`, `data`, `core_codes` and, for a command that reads
  an assembly, `assembly`: the fields of the file, taken from `assembly.schema.json`, D-123). Nothing saved carries
  version 1: it was a response, not a file.

## What v0.14 adds (brief C11: a receipt changed by hand does not pass from one command to another; `holds` 0.3.0)

- **`x-receipt-of` in the declaration (D-140):** next to `x-role`, it says that file is the receipt of another command.
  The core cross-checks it with the one it published (by `job_id`, in its state folder) before launching anything,
  the same from the terminal, over MCP and with `talos submit`. It checks the copy the worker is going to read, not the
  project's file. `measure.print_receipt`, `simulate.measure_receipts`, `holds.measure_receipts`, `holds.print_receipts` and `holds.simulate_receipt`
  carry it. That the receipt is from the right command is still said by the worker (`invalid_print_receipt`,
  `invalid_measure_receipt`, `invalid_simulate_receipt`).
- **Valid:** the same file or the same content in another form (keys in another order, spaces, `1.0` for `1`): the
  desktop app's comparison (`talos-contrato/src/cotejo.rs`), which is a single one. The short receipt is not valid: it is
  another format.
- **In a chain (D-143):** if the published receipt was made with another, that other one must also be the published
  one. One made before C11 with a retouched receipt does not pass.
- **Four errors with no job in `core/codes.json`** (exit code 3; over MCP, `isError`), and none says what it does
  not know: `edited_receipt` (its job is there and what it published is something else), `receipt_without_job` (it is not
  from this state folder: another machine, another folder, or it is not a receipt), `receipt_not_checked` (its job is
  there and cannot be read) and `receipt_too_large` (more than 32 MiB). The message says which command to repeat, and with
  which chain.
- **`holds` 0.3.0 (D-142):** `simulate_receipt`, required: the receipt of the `simulate` that produced the loads. The
  fingerprint of `loads` must be that of `data.loads.sha256` in that receipt; if not, `loads_of_another_simulation`. A
  receipt that is not from `simulate` or that did not produce loads, `invalid_simulate_receipt`. Without the field there is no
  verdict: `invalid_arguments`, which names it. Nothing it calculates changes. The 0.2.2 receipts remain valid as
  documents; they are not from today's version.
- **New cases:** `impresion-retocada` and `impresion-de-otro-equipo` (`measure`), `medida-retocada` (`simulate`),
  `impresion-retocada`, `cargas-retocadas` and `simulacion-de-otra-orden` (`holds`); and `edits` in the table format.
- **What it does not protect against:** whoever can write to the state folder can change both at once. There is no
  signature.

## What v0.15 adds (brief C12: stress next to holes, screws and section changes; `holds` 0.4.0)

- **The sections carry the concentration of their shape (D-170):** holes, steps, slots and sharp corners, taken from the
  mesh. `data.sections[].stress_concentration` (null if none governs) gives `type`, `k`, `radius_mm` and the beam stress
  without it. With the same files, a 0.3.0 safety factor can drop: the healthy knee goes from 1.33 to 1.15.
- **It calculates where it did not before:** between the screws of a connection the load enters screw by screw
  (`zone_not_calculated_mm` empty where it said «from 0 to 8 mm»), and where the material goes sideways the section is the
  one perpendicular to it (D-172).
- **`zone_not_calculated` (to_review, exit code 0, D-173):** nothing calculated fails, but a zone that may govern cannot be
  calculated. `data.min_safety_factor` is null, not that of what was calculated.
- **Two new fields, always present:** `data.zones_not_calculated` (part, from where to where, reason, how low it could go
  and in which case) and `data.calculated_only` (the lowest safety factor of what was calculated, and where).
- **New cases:** `brazos-estrechos`, `lengueta-entre-tornillos`, `placa-con-agujero` and `hueco-de-lados-torcidos`.
  `pata-dos-servos` stays at «fails» and changes code: `section_does_not_hold` (the tibia, 0.116) for `connection_does_not_hold` (the
  hip, 0.266).
- **What it still does not answer:** D-174. The 0.3.0 receipts remain valid as documents; they are not from today's
  version.

## What v0.16 adds (brief C13: the path of each load and holes that are not round; `holds` 0.5.0)

- **Each declared load, with its path to the support (D-183).** Up to 0.4.0 the straight line between the two furthest
  loads was checked, and an arm off to one side was not checked. Now it is followed inside the material and cut across;
  the piece that cannot be cut is a zone in `data.zones_not_calculated`, and then there is no safety factor for the part.
- **The stall torque goes out through the furthest load (D-184).** If with another of the declared ones locked the part
  does not reach the minimum, it is a zone not calculated: the assembly does not say what is locked.
- **An arm that joins the part right in front of a hole** is a zone not calculated if it could govern (D-200).
- **A 0.4.0 safety factor can drop:** elongated holes, windows, holes next to an edge or next to another, sloping walls
  (D-196, D-197). And rise: an eye with the load at its centre, a light arm, screws almost in line, the torsion of a
  rectangle (D-184, D-198, D-199). Rotating or mirroring the part with its loads does not change it.
- **Fields:** in `stress_concentration`, `round` (null if it is not a hole) and `k` null if the beam alone has almost no stress
  at that point; in the stations file, `u`, the direction each section faces. None changes name or place.
- **New cases:** `rodilla-puente-fino` (the healthy knee of 0.4.0: the bridge between its two arms does not withstand the
  stall torque and was not checked), `brazo-de-lado` and `ranura-atravesada`. The healthy knee now has the 6 mm bridge,
  not the 4 mm one.
- **What it still does not answer:** D-174, with what changes in D-183 and D-196.

## What v0.17 adds (brief C14: what goes from layer to layer next to a corner; `holds` 0.6.0)

- **One more row per plate corner (D-202).** In an L or an arm loaded face-on to the plate, what breaks is the wall next
  to the corner, at mid-depth, from layer to layer: the bending across the thin side of the strip passes to the wide
  side by twisting it and presses against the corner. No section sees it (0.5.0 gave 1.02 where a finite-element
  calculation gives 0.63 to 0.8). Each step, slot or sharp corner of a plate now carries, besides its usual row, another
  with only that τ; the worse one governs. It goes in `sections` with `stress_concentration.between_layers` true and `sigma_mpa` 0.
  A sharp corner without any cross-section across its two strips is a zone not calculated (D-292), with its reason.
- **A 0.5.0 safety factor can drop** in parts loaded face-on to the plate with an arm, an L, a shoulder or a slot; loaded in
  their plane, it hardly changes. A boss on the thickness (a hub) does not carry that row.
- **Fields:** `between_layers` in `stress_concentration`, only in those rows; in them, `height_mm` is how far the wide side touching
  the corner rises. None changes name or place.
- **What it still does not answer:** D-174 (1) changes with D-202; what remains, in D-203.

## What v0.18 fixes (brief 4: a whole robot; `fits` 0.5.1, `simulate` 0.2.2)

- **A screw with its head on a bought component gives a receipt.** 0.5.0 crashed (`crashed`, no receipt from the command)
  if the first of `joins` was a component. The shapes of a datasheet are solid, without holes. If the datasheet does not
  declare the hole the screw goes through, `data.connections[].clamped` is null, with the reason in `not_clamped`, and
  `hole_not_checked` goes to `data.to_review`. What can be measured against those shapes does fail
  (`screw_does_not_clamp`): the axis does not go through the component, nothing of it is left under the head, the head does
  not rest or the screw does not reach it.
- **The datasheet can declare that hole, and then the warning goes away for a reason:** a fixing with `thread.type`
  `through`, its `hole_diameter_mm` and, as useful depth, what it measures from face to face. It counts if it is in line
  with the screw (0.1 mm, like a fixing; it does not matter from which side). Smaller than the screw, it does not go
  through; not smaller than the head, the head slips through: both, `screw_does_not_clamp`. In between, with the head
  resting, `clamped` is true. The hole used is in `data.connections[].datasheet_holes`, and its figures, if not «measured»,
  in `datasheet_not_measured`.
- **Two measurements of the head, not one.** `inserted_mm`: how far the component's material that reaches the underside of
  the head rises above it (a recess the datasheet does not draw, a connector next to the hole, or a clash). `overlaps_mm`:
  how far another part of the component comes into the head from above. Both 0 if the head has its room, and null with a
  countersunk head, which is not modelled: with it, what is measured is said, and nothing about its seat fails.
- **The same for a component in the middle of `joins`:** 0.5.0 gave `clamped` true, and even «passes», without having looked at
  its hole and without saying so. A 0.5.0 «passes» of such an assembly is «to_review» today, unless its datasheet declares the
  hole. **For the last one, without `mounting_hole`,** `clamped` is null for the reason `length_not_checked` already gave.
- **A fixing in a part its datasheet does not draw** (a servo's output without a shape) also crashed `fits`:
  `gap_mm` is null and `gap_not_measured` says which part is missing.
- **The head is also checked against the components of its own `joins`** (0.5.0 left out the whole screw, because the
  datasheet does not draw its hole): when rotating, against each part that is in another rigid group (`collision_when_turning`,
  and the clearance, like with the rest); along its assembly step (`cannot_be_assembled`); and assembled, where a head
  that is inside the shapes is left to review, and its step gets `free` null. **The shank against that component is
  still not checked** (`scope.does_not_cover`). A 0.5.0 «fits» with a servo that hits its own screws is `collision_when_turning`
  today.
- An assembly without any of this gets the same 0.5.0 receipt, with the new version and that line in `does_not_cover`.
- **`simulate` 0.2.2 no longer runs out of memory with 15 joints or more in a chain.** It listed the 3¹⁵ combinations of
  limits and zero before choosing 20 000; now it chooses them without the list. They are the same 20 000: postures,
  torques and loads file do not change by a single digit. **What is left is time:** with a single very long chain `simulate`
  can run into its time limit (30 s in `ejecutores.ejemplo.json`), and then there is only `timed_out`, without any
  number: 20 joints took 8 s of CPU; 40, 59 s. Several short chains are not affected (six legs of four joints, 2 s).
- **`simulate` says what «enough_torque» does not:** the base is fixed to the world, so whether the assembly tips over or falls is
  not checked (`scope.does_not_cover`). The verdict does not change.
- **New cases:** `cabeza-sobre-un-componente`, `agujero-de-paso-declarado` and
  `salida-del-servo-contra-sus-tornillos`.

## What v0.19 fixes (brief 6: the head against the printed part it threads into; `fits` 0.5.2)

- **The head of a screw is also checked against the printed part it threads into** (the last of `joins`, without a nut).
  Until 0.5.1 the whole screw was left out of that pair, because its shank goes into the material on purpose: a rim of that
  part inside the head gave «fits», and the assembly step came out free. Now a common volume above the tolerance, the same
  as with any other printed part, is `collision_when_assembled`; along its assembly step, `cannot_be_assembled`, and also if at the
  end of the path the box of the head is still inside the part. It is a failure and not «to review»: the STEP (or the STL)
  of a printed part is its real shape, unlike the shapes of a datasheet.
- **When rotating there is nothing new to check:** a connection puts the screw and the part it threads into in the same
  rigid group, so no joint moves one with respect to the other.
- **The shank against that part is still not checked,** and `scope.does_not_cover` now says so: neither whether it clashes nor
  whether it has left the part at the end of its step. How much thread and which pilot hole it needs is for `holds`.
- A countersunk head is still not modelled (`head_not_modelled`), and a head that touches the part at 0 mm, on its face or
  in a recess of its own diameter, does not clash. With the part in STL, a recess with 0.01 mm of clearance or less cannot be
  decided (`volume_undecided`), as with the other parts.
- An assembly without any of this gets the same 0.5.1 receipt, with the new version and that line in `does_not_cover`.
- **New case:** `cabeza-contra-la-pieza-donde-rosca`.

## What v0.20 adds (brief 5: the receipt of a whole robot fits; `holds` 0.7.0)

- **One row per connection.** `data.connections` carried one row per screw, case and mode: 600 with 3 servos, 1,600 with 5
  (92 % of the 1 MiB a worker's receipt may take) and 7.6 MB with 15, which ended in `crashed` with the calculation lost. Now
  each connection brings its worst row (the lowest `safety_factor`; if equal, the first) and `rows`, how many it has. The
  verdict, the code and the message come from all of them, as before.
- **What has no number is said too.** A screw that threads into a component has no `safety_factor` in `pull_out`, so the
  worst row of its connection is usually another one. If any row has something to withstand and no number, the connection
  says how many in `not_calculated`, and over MCP it is not among the ones that are only counted. `thread_without_data` (to review)
  gives the pull that thread has to take, the largest of all the cases, and in which one: `axial_n`, `case` and its text.
- **All the rows, in a file.** `data.all_rows`: path (`output/rows.json`) and fingerprint of a file with the
  receipt's lists whole: `connections`, `sections`, `cases`, `to_review` and `zones_not_calculated`.
- **If it still does not fit,** `sections` brings only the worst of each part (with `rows`) and `cases` goes without
  `cuts`; a receipt that fits does not change in that. And if not even so, `result_too_large` (`not_evaluable`) says so,
  with what came out and where it is: the lists go empty in the receipt and the file has them.
- **Old receipts** (up to 0.6.0) have no `rows` or `all_rows`: all their rows are in `data.connections`.
- **No new case in the table:** `result_too_large` needs a robot of some 60 servos (64, with the lists of a measured
  one of 15 and every joint in the posture of every case). It is tested with the limit lowered
  (`workers/pruebas/aguanta/test_recibo_grande.py`). That receipt, without lists, is not measured again: with
  thousands of parts it would not fit either, and it would end in `crashed`.

## What v0.21 changes (the names in English; `prints` 0.7.0, `measure` 0.3.0, `fits` 0.6.0, `simulate` 0.3.0, `holds` 0.8.0)

- **Every name that others read or write is in English** (D-371): commands, fields, values, codes, formats and files. The formats start again
  at `/1` with their new name, and those of before are not read: `talos convert` makes a copy of the project (D-373, D-375, D-378).
- **A kind of thread that is not in the list is an `invalid_datasheet`** (`fits`, `simulate` and `holds`, D-379). It used to be read as a
  thread that holds, and could end in `passes`.
- **What each check calculates does not change:** the receipts of before and of now give the same numbers.

## What v0.22 fixes (brief 26: the volume of a part with free-form faces or edges; `measure` 0.3.1, `fits` 0.6.1, `simulate` 0.3.1)

- **The volume, the centre, the inertia and the area of a part with free-form faces (NURBS) or edges are right** (D-387). They
  came from OCCT, which gets them wrong without saying so: a NURBS cylinder of Ø24 × 20 mm measured 9125.74 mm³ and it has
  9047.79. A torus cut by a tilted plane, whose faces are not free-form but whose edge is, was 0.24 % off. The common volumes of
  `fits` come from the same place, and so do the centre and the inertia that `simulate` gives a component by its shapes.
- **A part with only planes, cylinders, cones, spheres and tori, and only lines, circles and ellipses for edges, gets the same
  numbers as before,** to the last decimal. If two cylinders cross, the last decimals can change (2e-5 %).
- A receipt of these three from before can carry the wrong number, so `talos stages` asks for it to be run again. `holds` and
  `prints` do not change: they compute nothing with it.

## What v0.23 fixes (the skin of a narrow face; `prints` 0.7.1)

- **A bead covers a face with its whole width, also when its centerline runs outside the face** (D-476). Those were not counted, so a
  narrow face with its skin complete came out with less than it has, and below 80 % the receipt said `missing_skin`: with beads of
  0.42 mm, a face of 0.6 mm fully covered gave 70 %. Wide faces hardly change (thousandths).
- What is counted as infill does not change, nor do the thresholds, the fields or the codes. A `prints` receipt from before can say
  that a skin is missing when it is there, so `talos stages` asks for it to be run again.

## Rules

- Adding an optional field does not change the format number. Removing, renaming or changing the meaning does.
- A schema change brings, in the same change, its case in the table and, if there are saved receipts, how the old ones
  are read.
- No adapter adds or removes fields of the receipt. MCP shows the short receipt (D-098), which is another format, says
  what it is missing and is not valid as a receipt; the full one does not change.
- A code is not reused with another meaning; one that is retired is marked `retired`, not deleted.
