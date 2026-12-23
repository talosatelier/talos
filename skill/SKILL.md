---
name: talos
description: Use when designing printed parts assembled with bought components (a joint with its servo and screws) and you must prove with TALOS receipts that it prints, fits, holds itself up and takes the loads; also to read a TALOS receipt, follow a PROYECTO.md project or decide what to change after a «falla».
---

# TALOS: from brief to report, stage by stage

TALOS does not design: it **checks**. You bring the files, call its commands and each one answers with a **receipt**
(`talos-recibo/1`): a verdict, a code, what it measured and what it did not. The job is done when the five commands answer
`pasa` (pass) or `a_mirar` (to review) on **the same files**, and you show it with the receipts, not your words.

## Which stage is next

1. Read `PROYECTO.md` in the project folder: goal, components, the person's measurements and decisions, what is missing.
2. Run `talos etapas .`: it computes the state of the five stages from today's files. `toca` says which one and who
   moves it (`agente` or `persona`); `motivos` and `comprobaciones`, what it lacks; and **always** read `avisos`: what was
   not counted and what was run with non-default settings. If the page disagrees, the command wins. Without a shell
   (no `talos etapas`), see which receipts are in `recibos/` and follow the table.
3. Read **only** that stage's file (in this folder) and work. The next one's, when you reach it.

| Stage | File | Commands | Closed by |
|---|---|---|---|
| 1 Brief | `etapas/1-encargo.md` | — | the person |
| 2 Shape | `etapas/2-forma.md` | — | the person |
| 3 Parts | `etapas/3-piezas.md` and `recibos.md` | `se_imprime`, `medir` | the receipts |
| 4 Assembly | `etapas/4-conjunto.md` and `recibos.md` | `encaja`, `simula`, `aguanta` | the receipts |
| 5 Report | `etapas/5-informe.md` | — | the person |

- **New project:** copy `plantilla/` into the project folder (`PROYECTO.md` and `etapas/`) and start with stage 1.
- **Project without `PROYECTO.md`:** commands and receipts work the same; read the stage 3, 4 and 5 files.
- **When the session ends** or the stage changes, update «Where it stands» in `PROYECTO.md` (60 lines at most):
  another agent must be able to carry on from that page alone. Each attempt, one line in `AVANCE.md`: what you
  changed, which command, what it answered. A decision of the person goes to «Measurements and decisions» as soon as
  they state it, dated.
- A changed file sends the stages that depend on it back to `pendiente`; no need to note it.

## The TALOS commands

- `talos explicar` (over MCP, the `explicar` tool) must list `se_imprime`, `medir`, `encaja`, `simula` and
  `aguanta` in `ordenes`: check it once, at the start. If any is in `sin_ejecutor` or the command fails, **stop and
  say so**: something is not installed; not yours to fix.
- `talos explicar <command>` gives its fields (`orden.campos`: which are files, which are required) and **all its
  codes** (`orden.codigos`): read it before the first call, only for your stage's commands. With
  `--detalle codigos`, their sentence and what would work instead; with `datos`, the receipt fields (over MCP, `detalle`).
- Everything you pass is inside the base folder, with paths relative to it: from the shell, the folder you call from;
  over MCP, the `carpeta_base` argument (absolute).

## What is never done

- **Only the person gives a stage's sign-off («vale»).** Do not write it in `PROYECTO.md` yourself, or claim they
  gave it if they have not said so.
- Receipts and loads files are never edited or written by hand: copy them as they come out.
- Never say `pasa`, "verified" or "ready to print" about anything a receipt does not say. `a_mirar` means to review.
- What is in `alcance.no_cubre` is never taken as checked. Today TALOS does not check, among other things: that the real
  component measures what its datasheet says, screw tightness, overhangs and bridges when printing, impacts or
  motion (only holding still and pushing while locked), or the real strength of the printed material.
