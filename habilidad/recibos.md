# Reading receipts and handling failures (stages 3 and 4)

## Reading a receipt

Always read, in this order: `veredicto`, `codigo`, `mensaje`, `completo`, `alcance.no_cubre`.

| Verdict | What it means | What you do |
|---|---|---|
| `pasa` | It meets what the command checks | Carry on. What it does not check: `alcance.no_cubre` |
| `a_mirar` | No failure, but something needs a person's eye or is unconfirmed | Carry on, and take **each** item to the report (`datos.a_mirar` or the findings in `datos`) |
| `falla` | The design does not work as is | Change the design. `mensaje` says where, by how much and, if it knows, what would work; details in `datos` |
| `no_evaluable` | The request is fine, but it could not be measured | Read `que_si_funcionaria`. It is not a `pasa` |
| `rechazado` | The request is wrong (a mismatched file, an invalid assembly) | Fix the request as `mensaje` and `que_si_funcionaria` say |

- `umbrales`: each rule applied, its value and its source. `entradas`: each file used, with its fingerprint.
- **Over MCP it comes short**: what does not pass, in full; `al_detalle` counts the rest. In a cut list, `filas` are
  the failing ones and `mas_justa`, the narrowest pass. `no_de_serie`, if present: what the requester changed from the
  defaults. Ask for the rest by name: `estado` with its `id_trabajo` and
  `detalle: "datos.uniones"`, several or a range (`"datos.uniones.0-39"`); `"todo"`, all of it.
- **`mensaje` names only the worst.** Before changing anything, take every failure from `datos` and fix them together
  (where to look: its stage's file).

## Calling

- **From the shell**, arguments go in a JSON file and the output is the receipt. Exit code: 0 = `pasa` or `a_mirar`;
  1 = `falla`; 2 = `no_evaluable` or `rechazado`; 3 = error, no job, no receipt (invalid arguments, missing file:
  `mensaje`). It comes in full: save it to its file.
- **Over MCP** the short receipt **is not valid input** for another command, and the full one is not in your folder:
  copy it untouched, **before launching the command that uses it**, with `cp "<recibo.ruta>" recibos/<name>.json`. If
  the call returns "in progress", poll `estado(id_trabajo)` until a receipt comes.
- **The same request returns the saved job** instead of rerunning it. A receipt with `caida`,
  `tiempo_agotado` or `memoria` is rerun with `--reintentar` (over MCP, `reintentar: true`) once the cause is gone.
- **A receipt goes into another command as it came out**: TALOS checks it, and the ones used to make it, against
  what it published. If it gives `recibo_retocado` or `recibo_sin_trabajo` (not made here), rerun the command
  `mensaje` names; do not edit it.
- TALOS matches receipts to each part **by the fingerprint of its files**, not by name.
- **Run every command even if one fails** (`medir` gives the mass even if `se_imprime` fails).
- If you rerun a command on the same files with other arguments, the earlier receipt stays current and disagrees
  (`no_coinciden` in `talos etapas`): take it out of `recibos/` and report it.

## When something fails

1. Change **the design** (geometry, print orientation, a screw, assembly order), not the yardstick. The
   arguments that move a verdict (`reglas`, `aceptados`, `materiales`, `coeficiente_min`, `margen_minimo`, `tension_v`,
   `paso_grados`, `paso_seccion_mm`, `tolerancia_malla_mm`) are only touched if the person asks, and go in the report.
2. **A changed file invalidates what came out of it.** If you change a STEP: rerun `se_imprime` and `medir` for that part
   and the three assembly commands, with new loads. Only the assembly changed: those three. An old receipt with a
   new file is rejected (`medida_de_otro_solido`, `cargas_de_otro_conjunto`…). **Re-exporting a STEP without changing
   its geometry also changes its fingerprint** (the header carries the date): do not regenerate untouched parts.
3. Fixing one command can break another (more wall for `aguanta` can clash in `encaja`; laying a part down changes what
   `se_imprime` says). Not done until the five answer on the same files.

## Which `a_mirar` can be removed

- **Two kinds of `a_mirar`** (`datos.a_mirar[].tipo`). Those the design cannot remove today go to the report without
  spending attempts: `ficha_sin_medir`, `masa_supuesta`, `rosca_sin_dato`, `material_sin_contrastar`,
  `pieza_sin_sujecion`. The others (a screw near an edge, a slicing finding) are the design's: remove them if you can;
  if not, to the report.
- **Removing an `a_mirar` by making the design worse is not allowed.**
