# Stage 5 — Report

**In:** the receipts of stages 3 and 4, up to date, and `PROJECT.md`. **Out:** `REPORT.md`. **Closed by:** the person,
with their sign-off. No command manual is needed.

1. `talos stages .` before writing: if 3 or 4 are not done, go back to them. If you are not going to be able to close
   them, the report is written anyway, with the real state: a `fails` told well is worth more than a doubtful `passes`. For
   each `cannot_be_checked`, one line in this form (literal: TALOS looks for it), or the stage does not close:
   `- Not checked: <command> on <assembly>.json: <why>`
2. **One row per receipt:** command, part or assembly, `verdict`, `code`, `job_id` and the receipt's path.
3. Below:
   - each thing to review with its reason (`data.to_review` and the slicing findings), without merging or dropping any;
   - the slicing `overrides` asked for: the person will have to print with them;
   - what is not default, with its value, the default and who asked for it: each `non_default` warning from `talos stages`
     (`rules`, `accepted`, `materials`, `min_safety_factor`, `min_margin`, `voltage_v`, `step_deg`,
     `section_step_mm`, `mesh_tolerance_mm`);
   - the parts without worked-out sections (`data.sections_by_part`) and the zones not worked out (`data.zones_not_calculated`);
   - what TALOS does not cover (`scope.does_not_cover`) and what you have not been able to check;
   - what has changed in the shape since the sign-off of stage 2.
4. If any command stays at `fails`, `not_evaluable` or `rejected`, the design is **not** finished: say so in the first line.
5. Show it to the person. If they accept it, they write in «Sign-offs» the `line_to_add` line from `talos stages .` (stage 5). If
   the shape changed, stage 2 goes first.

If they want it in a simulator: `talos export . assembly` (without a shell, «Export» in the app). A demo, never a row.
