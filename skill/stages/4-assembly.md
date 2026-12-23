# Stage 4 — Assembly

**In:** the solids, `datasheets/` and the stage 3 receipts. **Out:** `assembly.json` and its three
receipts. **Closed by:** the receipts (`talos stages .`).

First, `talos explain` for `fits`, `simulate` and `holds` when you reach each, and `receipts.md` if you come from
another session.

## The assembly (`talos-assembly/1`)

A `.json` at the root, in mm, g and degrees; every point, in the assembly frame with the joints at zero. Its
fields: `talos explain fits --detail assembly`. It carries parts and components with their `placement` (**rotation
about the solid's origin first, then translation**), each screw in `connections`, the joints
(`actuator_body_on: child` if the servo body is screwed to the child), the clearances, the `assembly_steps`, the
`payloads` (what it lifts), `base` and `gravity`.

## The chain

| # | Command | You give | Keep |
|---|---|---|---|
| 3 | `fits` | `assembly`, `solids` (every STEP), `datasheets` | its receipt |
| 4 | `simulate` | `assembly`, `solids`, `datasheets`, `measure_receipts` (step 2 receipts) | its receipt **and** the loads file |
| 5 | `holds` | `assembly`, `solids`, `datasheets`, `measure_receipts`, `print_receipts` (step 1 receipts), `loads` and `simulate_receipt` (file and receipt of the same step 4) | its receipt |

```sh
echo '{"assembly": "assembly.json", "solids": ["parts/muslo.step", "parts/tibia.step"], "datasheets": ["datasheets/servo.json"]}' > args/assembly.fits.json
talos fits args/assembly.fits.json --until-done > receipts/assembly.fits.json; echo "exit: $?"
```

- `simulate` leaves **the loads file** in its job; copy it to the base before `holds`:
  `cp "<its receipt folder>/output/loads.json" loads.json` (the folder of `receipt.path`; from the shell,
  `context.detail_path`).

## Where the failures are

- `fits`: `data.collisions`, `data.clearances`, `data.connections` (with `gap_mm`), `data.zones` and `data.assembly_steps`.
- `holds`: rows with `safety_factor` < minimum (connection, `mode`, part, `case`) in `data.sections` and
  `data.connections` (each one's worst; all: `output/rows.json`). «Borde»: edge, also a hole's. Cases per joint:
  `hold_<joint>` (weight) and `stall_<joint>` (full locking torque; usually rules).
- **Removing a fillet to raise the safety factor does not fix the part**: the sharp corner is checked at 1 mm or more and
  the fillet at its edge. More radius or more material.
- **`holds` does not compute every part**: which it skips, in `data.sections_by_part`. To the report. It only
  follows the assembly's loads: put them all in.

## What stays `to_review`

- **Today `holds` never gives `passes`**: without printed, broken test specimens, `to_review` at best
  (`holds_unverified`). `fits` and `simulate`, until the real component is measured.
- `hole_not_checked`: declare the hole in the datasheet (`through` thread, `hole_diameter_mm`), from its drawing or
  measured, never invented.
- **The face a screw clamps sits flush:** `connection_with_gap` is always removed (`gap_mm` at 0). If it then rubs
  (`tight_step` with `tightens_later`), leave it, say so.
- Moving the part away, or a window, clears a datasheet zone (`zone_invaded`, `assumed_zone_invaded`: connector,
  cable); `data.zones[].min_air_gap_mm`: room left.
- `zone_not_calculated`: a zone that may govern, not computed (`data.zones_not_calculated`); `data.calculated_only` **is not
  the part's safety factor**. Change the shape or say so.
- `gap_not_measured`: put material of each part under the head.

## With a mesh part

`fits` with the `.stl` in the assembly and in `solids` (pairs with a mesh, on meshes: `data.mesh_engine`). If it
cannot measure, it gives `mesh_not_evaluable` with the bodies and the step: pass them through `measure`; if it accepts
them, a TALOS bug: to the report. Mesh against curved STEP is measured to ± 0.01 mm: right at a threshold, to
review (`…_sin_decidir`); leave that margin. **`simulate` and `holds` do not read meshes** (`unreadable_solid`).

**What TALOS cannot check** (`cannot_be_checked` in `talos stages`: that mesh, an assembly without joints) is not
fixed by redesigning: the stage stays pending and the report says so.
