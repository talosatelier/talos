# <fill in: project name>

> Project entry page, 60 lines at most. A newcomer reads it, runs `talos stages .` to see which stage is next
> and opens only that stage's file (`stages/`). Attempts, one per line, go to `PROGRESS.md`.

## Goal
<fill in: what it is, what it is for and when it is done, in 2-3 sentences>

## Components and slicing
| What | File | Source |
|---|---|---|
| <fill in: bought component> | `datasheets/<fill in: datasheet>.json` | <fill in: who gave it> |
| Printer, material and settings | `project.3mf` | <fill in: who gave it> |

## Measurements and decisions by the person
Only what the person said, dated. What the agent adds starts with «assumed» until they confirm it.
- <fill in: which parts are printed and what each one holds>
- <fill in: fixed measurements, with units: distances, rotation limits, named clearances>
- <fill in: loads: how much, where and in which pose>
- Command rules, thresholds and safety factors: the defaults.

## Sign-offs
Sign-offs: the person writes them with the line `talos stages .` gives. If a file of that stage changes, the sign-off
stops counting. TALOS reads them as written.
- 1 Brief: no sign-off
- 2 Shape: no sign-off
- 5 Report: no sign-off

## Where it stands
The agent updates it after each session. If it disagrees with `talos stages .`, the command wins.
- Current stage: 1 Brief
- Done: nothing yet
- What is missing: fill in the brief and ask for the sign-off
- Tried and ruled out, and why: nothing yet
