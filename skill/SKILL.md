---
name: talos
description: Use when designing printed parts assembled with bought components (a joint with its servo and screws) and you must prove with TALOS receipts that it prints, fits, holds itself up and takes the loads; also to read a TALOS receipt, follow a PROJECT.md project or decide what to change after a «fails».
---

# TALOS: from brief to report, stage by stage

TALOS does not design: it **checks**. You bring the files, call its commands and each one answers with a **receipt**
(`talos-receipt/1`): a verdict, a code, what it measured and what it did not. The job is done when the five commands answer
`passes` (pass) or `to_review` (to review) on **the same files**, and you show it with the receipts, not your words.

## Which stage is next

1. Read `PROJECT.md` in the project folder: goal, components, the person's measurements and decisions, what is missing.
2. Run `talos stages .`: it computes the state of the five stages from today's files. `next` says which one and who
   moves it (`agent` or `person`); `reasons` and `checks`, what it lacks; and **always** read `warnings`: what was
   not counted and what was run with non-default settings. If the page disagrees, the command wins. Without a shell
   (no `talos stages`), see which receipts are in `receipts/` and follow the table.
3. Read **only** that stage's file (in this folder) and work. The next one's, when you reach it.

| Stage | File | Commands | Closed by |
|---|---|---|---|
| 1 Brief | `stages/1-brief.md` | — | the person |
| 2 Shape | `stages/2-shape.md` | — | the person |
| 3 Parts | `stages/3-parts.md` and `receipts.md` | `prints`, `measure` | the receipts |
| 4 Assembly | `stages/4-assembly.md` and `receipts.md` | `fits`, `simulate`, `holds` | the receipts |
| 5 Report | `stages/5-report.md` | — | the person |

- **New project:** copy `template/` into the project folder (`PROJECT.md` and `stages/`) and start with stage 1.
- **Project without `PROJECT.md`:** commands and receipts work the same; read the stage 3, 4 and 5 files.
- **When the session ends** or the stage changes, update «Where it stands» in `PROJECT.md` (60 lines at most):
  another agent must be able to carry on from that page alone. Each attempt, one line in `PROGRESS.md`: what you
  changed, which command, what it answered. A decision of the person goes to «Measurements and decisions» as soon as
  they state it, dated.
- A changed file sends the stages that depend on it back to `pending`; no need to note it.

## The TALOS commands

- `talos explain` (over MCP, the `explain` tool) must list `prints`, `measure`, `fits`, `simulate` and
  `holds` in `commands`: check it once, at the start. If any is in `without_executor` or the command fails, **stop and
  say so**: something is not installed; not yours to fix.
- `talos explain <command>` gives its fields (`command.fields`: which are files, which are required) and **all its
  codes** (`command.codes`): read it before the first call, only for your stage's commands. With
  `--detail codes`, their sentence and what would work instead; with `data`, the receipt fields (over MCP, `detail`).
- Everything you pass is inside the base folder, with paths relative to it: from the shell, the folder you call from;
  over MCP, the `base_folder` argument (absolute).

## What is never done

- **Only the person gives a stage's sign-off («sign_off»).** Do not write it in `PROJECT.md` yourself, or claim they
  gave it if they have not said so.
- Receipts and loads files are never edited or written by hand: copy them as they come out.
- Never say `passes`, "verified" or "ready to print" about anything a receipt does not say. `to_review` means to review.
- What is in `scope.does_not_cover` is never taken as checked. Today TALOS does not check, among other things: that the real
  component measures what its datasheet says, screw tightness, overhangs and bridges when printing, impacts or
  motion (only holding still and pushing while locked), or the real strength of the printed material.
