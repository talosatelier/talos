# Stage 3 — Parts (closed by the receipts)

| In | Out | Check |
|---|---|---|
| One solid per part in `parts/`; the slicer's 3MF | `receipts/<part>.prints.json` and `receipts/<part>.measure.json` for each part | `talos stages .`: the two receipts of each part, published, up to date and from today's version, at `passes` or `to_review` |

- Nobody writes `passes` here: TALOS computes it from the receipts.
- If the solid of a part changes, its two receipts expire, and so do the assembly's.
- How it is done: `stages/3-parts.md` of the `talos` skill. Commands: `prints`, `measure`.

## Notes for this project
(what to know about this stage that does not fit in `PROJECT.md`)
