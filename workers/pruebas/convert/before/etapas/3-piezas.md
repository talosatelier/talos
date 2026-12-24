# Stage 3 — Parts (closed by the receipts)

| In | Out | Check |
|---|---|---|
| One solid per part in `piezas/`; the slicer's 3MF | `recibos/<part>.se_imprime.json` and `recibos/<part>.medir.json` for each part | `talos etapas .`: the two receipts of each part, published, up to date and from today's version, at `pasa` or `a_mirar` |

- Nobody writes `pasa` here: TALOS computes it from the receipts.
- If the solid of a part changes, its two receipts expire, and so do the assembly's.
- How it is done: `etapas/3-piezas.md` of the `talos` skill. Commands: `se_imprime`, `medir`.

## Notes for this project
(what to know about this stage that does not fit in `PROYECTO.md`)
