# Reading receipts and handling failures (stages 3 and 4)

## Reading a receipt

Always read, in this order: `verdict`, `code`, `message`, `complete`, `scope.does_not_cover`.

| Verdict | What it means | What you do |
|---|---|---|
| `passes` | It meets what the command checks | Carry on. What it does not check: `scope.does_not_cover` |
| `to_review` | No failure, but something needs a person's eye or is unconfirmed | Carry on, and take **each** item to the report (`data.to_review` or the findings in `data`) |
| `fails` | The design does not work as is | Change the design. `message` says where, by how much and, if it knows, what would work; details in `data` |
| `not_evaluable` | The request is fine, but it could not be measured | Read `what_would_work`. It is not a `passes` |
| `rejected` | The request is wrong (a mismatched file, an invalid assembly) | Fix the request as `message` and `what_would_work` say |

- `thresholds`: each rule applied, its value and its source. `inputs`: each file used, with its fingerprint.
- **Over MCP it comes short**: what does not pass, in full; `to_detail` counts the rest. In a cut list, `rows` are
  the failing ones (in a `holds` row, how many) and `tightest`, the narrowest pass. `non_default`: what the
  requester changed from the defaults. Ask for the rest by name: `status` with its `job_id` and
  `detail: "data.connections"`, several or a range (`"data.connections.0-39"`); `"all"`, all of it.
- **`message` names only the worst.** Before changing anything, take every failure (its stage's file says where) and fix
  them together.

## Calling

- **From the shell**, arguments go in a JSON file and the output is the receipt. Exit code: 0 = `passes` or `to_review`;
  1 = `fails`; 2 = `not_evaluable` or `rejected`; 3 = error, no job, no receipt (invalid arguments, missing file:
  `message`). It comes in full: save it to its file.
- **Over MCP** the short receipt **is not valid input** for another command, and the full one is not in your folder:
  copy it untouched, **before the command that uses it**, with `cp "<receipt.path>" receipts/<name>.json`. If
  the call returns "in progress", poll `status(job_id)` until a receipt comes.
- **The same request returns the saved job** instead of rerunning it. A receipt with `crashed`,
  `timed_out` or `out_of_memory` is rerun with `--retry` (over MCP, `retry: true`) once the cause is gone.
- **A receipt goes into another command as it came out**: TALOS checks it, and the ones used to make it, against
  what it published. If it gives `edited_receipt` or `receipt_without_job` (not made here), rerun the command
  `message` names.
- TALOS matches receipts to each part **by the fingerprint of its files**, not by name.
- **Run every command even if one fails** (`measure` gives the mass even if `prints` fails).
- If you rerun a command on the same files with other arguments, the earlier receipt stays current and disagrees
  (`do_not_match` in `talos stages`): take it out of `receipts/` and report it.

## When something fails

1. Change **the design** (geometry, print orientation, a screw, assembly order), not the yardstick. The
   arguments that move a verdict (`rules`, `accepted`, `materials`, `min_safety_factor`, `min_margin`, `voltage_v`,
   `step_deg`, `section_step_mm`, `mesh_tolerance_mm`) are only touched if the person asks, and go in the report.
2. **A changed file invalidates what came out of it.** If you change a STEP: rerun `prints` and `measure` for that part
   and the three assembly commands, with new loads. Only the assembly changed: those three. An old receipt with a
   new file is rejected (`measure_receipt_of_another_solid`, `loads_of_another_assembly`…). **Re-exporting a STEP without changing
   its geometry also changes its fingerprint** (the header carries the date): do not regenerate untouched parts.
3. Fixing one command can break another (more wall for `holds` can clash in `fits`). Not done until the five
   answer on the same files.

## Which `to_review` can be removed

- **Two kinds of `to_review`** (`data.to_review[].type`). Those the design cannot remove today go to the report without
  spending attempts: `datasheet_not_measured`, `hole_not_checked`, `assumed_mass`, `thread_without_data`,
  `unverified_material`, `part_not_held_anywhere`. The others are the design's (a screw near an edge, a slicing
  finding): remove them if you can; if not, to the report.
- **Removing a `to_review` by making the design worse is not allowed.**
