# Stage 4 — Assembly (closed by the receipts)

| In | Out | Check |
|---|---|---|
| The solids; `fichas/`; the stage 3 receipts | `conjunto.json`; `recibos/conjunto.encaja.json`, `recibos/conjunto.simula.json` (and its `cargas.json`) and `recibos/conjunto.aguanta.json` | `talos etapas .`: the three receipts of each assembly, published, current and from today's version, at `pasa` or `a_mirar` |

- Nobody writes `pasa` here: TALOS computes it from the receipts.
- With more than one assembly of the same design (hanging and standing): for each, one file at the root, its three
  receipts and its loads.
- How it is done: `etapas/4-conjunto.md` of the `talos` skill. Commands: `encaja`, `simula`, `aguanta`.

## Notes for this project
(what to know about this stage that does not fit in `PROYECTO.md`)
