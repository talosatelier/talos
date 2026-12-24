# <rellenar: project name>

> Project entry page, 60 lines at most. A newcomer reads it, runs `talos etapas .` to see which stage is next
> and opens only that stage's file (`etapas/`). Attempts, one per line, go to `AVANCE.md`.

## Goal
<rellenar: what it is, what it is for and when it is done, in 2-3 sentences>

## Components and slicing
| What | File | Source |
|---|---|---|
| <rellenar: bought component> | `fichas/<rellenar: ficha>.json` | <rellenar: who gave it> |
| Printer, material and settings | `proyecto.3mf` | <rellenar: who gave it> |

## Measurements and decisions by the person
Only what the person said, dated. What the agent adds starts with «assumed» until they confirm it.
- <rellenar: which parts are printed and what each one holds>
- <rellenar: fixed measurements, with units: distances, rotation limits, named clearances>
- <rellenar: loads: how much, where and in which pose>
- Command rules, thresholds and safety factors: the defaults.

## Vales
Sign-offs: the person writes them with the line `talos etapas .` gives. If a file of that stage changes, the sign-off
stops counting. TALOS reads them as written, in Spanish.
- 1 Encargo: sin vale
- 2 Forma: sin vale
- 5 Informe: sin vale

## Where it stands
The agent updates it after each session. If it disagrees with `talos etapas .`, the command wins.
- Current stage: 1 Brief (Encargo)
- Done: nothing yet
- What is missing: fill in the brief and ask for the sign-off
- Tried and ruled out, and why: nothing yet
