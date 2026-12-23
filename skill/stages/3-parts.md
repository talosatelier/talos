# Stage 3 — Parts

**In:** one solid per part in `parts/` and the slicer's 3MF. **Out:** the `prints` and `measure` receipts of
each part, in `receipts/`. **Closed by:** the receipts (`talos stages .`).

Before the first call: `talos explain prints` and `talos explain measure`, and `receipts.md` in this folder. The
manuals of the other commands are not needed until stage 4.

## The chain

| # | Command | You give | Keep |
|---|---|---|---|
| 1 | `prints`, once per part | `parts: [the STEP]`, `project` | its receipt |
| 2 | `measure`, once per part | `solid` (the STEP) and `print_receipt` (the receipt of step 1) | its receipt: it carries the sliced mass |

```sh
mkdir -p args receipts
echo '{"parts": ["parts/tibia.step"], "project": "project.3mf"}' > args/tibia.prints.json
talos prints args/tibia.prints.json --until-done > receipts/tibia.prints.json; echo "exit: $?"
echo '{"solid": "parts/tibia.step", "print_receipt": "receipts/tibia.prints.json"}' > args/tibia.measure.json
talos measure args/tibia.measure.json --until-done > receipts/tibia.measure.json; echo "exit: $?"
```

Over MCP, the same with the `prints` and `measure` tools, copying each one's receipt to `receipts/` before going on.

## What to look at and what to touch

- `prints`: what fails is in `data.gate.zones`, each with its `box` in millimetres in the STEP's coordinate system
  (`frame: CAD`); the eight worst are there, and `n_failing_zones` says how many there are. **What has to be reviewed is not
  there**: it is in `data.gate.worst` (where and how much, the worst of each family) and counted in `data.gate.table`.
  What is not a finding from the G-code (a missing top, an empty infill, a part on support) is said by `message`.
- The `overrides` of `prints` (infill, supports, perimeters…) are yours: they are slicing settings with the slicer's
  keys (the ones applied are in `data.print_settings.keys`; over MCP, with `detail`), they stay in the receipt and the
  person will have to print with them. Say them in the report.
- Changing a part's print orientation means writing its STEP again in the new system **and** changing its
  `placement` in the assembly so that, assembled, it stays where it was.

## A mesh part

The skin made in Blender goes in **as an STL as it is**, not as a faceted STEP (D-074): closed, facing outwards, one
body, not cutting itself, in mm and oriented for printing; if not, a rejection saying what fails and where (TALOS does not
repair it). `prints` with `parts: [the STL]` → `measure` with `solid` (the STL) and `print_receipt` (sliced mass of that STL).
In stage 4, `fits` accepts it; **`simulate` and `holds` do not read meshes** (`unreadable_solid`): it is said in the report.
