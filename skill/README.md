# Skill for agents

What an agent reads to use TALOS, stage by stage (D-097): at each step, only what that step needs.

| File | What it is | When it is read |
|---|---|---|
| `SKILL.md` | What TALOS is, which stage is next and what is never done | Always |
| `stages/1-brief.md` … `stages/5-report.md` | What goes in, what comes out, how each stage is done and how it is checked | On reaching it |
| `receipts.md` | Reading a receipt, calling a command and what to do when it fails | With the first receipt (stages 3 and 4) |
| `electronics.md` | How a design of the electronics is written (`talos-electronics/1`): its fields, the parts there are and their pins | When the person asks for the boards, the wiring or the cables |
| `template/` | `PROJECT.md` (the page someone else can carry on from) and one file per stage, to copy into the project | When a project starts |

The fields and codes of each command are not copied here: `talos explain <command>` gives them, and it comes from
`contracts/`. The state of the stages is worked out by `talos stages <project>` (`core/README.md`): nobody writes it.

A few lines of `PROJECT.md` and `REPORT.md` are read by TALOS as they are, so they are not to be reworded: the `## Sign-offs`
heading, the sign-off lines (`- 1 Brief: no sign-off`, `sign-off by <who>, <YYYY-MM-DD>, fingerprint …`), the `<fill in: …>`
placeholders and the `- Not checked: … on …` lines of the report.

## Installing it

- Claude Code: link or copy **this whole folder** as `<project>/.claude/skills/talos/` (or
  `~/.claude/skills/talos/`). With only `SKILL.md`, the agent is left without the stages.
  With TALOS installed, it is in `~/.local/share/talos/habilidad` (`talos setup` gives the line).
- Another agent: give it `SKILL.md` at the start and the folder so it reads the rest when the time comes.

## What the agent also needs

- TALOS installed and set up (`talos setup`; `talos doctor` says what is missing). From the repo, `talos` on the PATH
  with `TALOS_EXECUTORS` set (shell), or the `talos-mcp` server with the project folder as its
  root (`core/README.md`). It has to be able to read the state folder: it copies the loads file from it and, over MCP,
  the receipts.
- In the project folder: the slicer's 3MF project, the datasheet of each bought component and, to write the
  assembly, `contracts/assembly.schema.json` with its example.
- `talos stages` belongs to the shell: an agent that only has MCP cannot call it and follows the table in `SKILL.md`.
- Something to generate the STEP files with (CadQuery or another CAD): TALOS does not run the agent's code.

## Status

Checked on 1-12-2026 with the one-page skill (before it was split into stages), with the knee from
`test_parts/_rodilla.py` and Bambu Studio 02.08.02.61:

- The whole chain from the shell with the commands as it wrote them, and over MCP with a probe client that copies
  each receipt from `context.detail_path` (today, `receipt.path`): the same verdicts from both faces.
- Test: an agent with no context (Opus), with only the skill and from the shell, took the default knee from two `fails`
  to seven receipts at `passes` or `to_review` in five attempts; each receipt, compared with the one published in the state
  folder. Its criticism is built into the text (D-064). And over MCP, with a real agent, block C9.

Checked on 19-12-2026, without a model: the five stages of a real project (the C9 knee) rebuilt with the
template and `talos stages`. **Not tried:** the stage-by-stage skill with a real agent, nor this English version of it
(translated from Spanish on 21-12-2026).

What these files name (commands, fields, codes, paths, verdicts) is tied to `contracts/` by
`scripts/pruebas/test_habilidad.py`. The example and the commands of `electronics.md`, by
`workers/pruebas/electronics/test_guide.py`: a change of the format or of the library that breaks them stops there.

Each command checks that the receipts it receives are the ones the core published (D-140), and `holds`, that the loads
are those of its `simulate` (D-142). That they are also up to date is checked by `talos stages` (D-121). Limits: whoever
can write to the state folder can change both at once, and for a sign-off («sign_off») in `PROJECT.md` there is no way to
know whether the person or an agent wrote it (D-096).
