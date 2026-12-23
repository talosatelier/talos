# Stage 4 — Assembly (closed by the receipts)

| In | Out | Check |
|---|---|---|
| The solids; `datasheets/`; the stage 3 receipts | `assembly.json`; `receipts/assembly.fits.json`, `receipts/assembly.simulate.json` (and its `loads.json`) and `receipts/assembly.holds.json` | `talos stages .`: the three receipts of each assembly, published, current and from today's version, at `passes` or `to_review` |

- Nobody writes `passes` here: TALOS computes it from the receipts.
- With more than one assembly of the same design (hanging and standing): for each, one file at the root, its three
  receipts and its loads.
- How it is done: `stages/4-assembly.md` of the `talos` skill. Commands: `fits`, `simulate`, `holds`.

## Notes for this project
(what to know about this stage that does not fit in `PROJECT.md`)
