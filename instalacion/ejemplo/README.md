# Example: a knee

Two printed parts (`piezas/muslo.step`, `piezas/tibia.step`) and a bought servo (`fichas/xl330-m288-t.json`), joined with
M2 screws (`conjunto.json`). `proyecto.3mf` comes from the default profiles of your Bambu Studio (Bambu Lab X1 Carbon,
0.4 nozzle): for your own work, use the 3MF with your settings.

## From the terminal

`./probar.sh` runs the five checks and leaves their receipts in `recibos/`. What has to come out:

| Check | On | Verdict |
|---|---|---|
| `se_imprime` | the thigh and the tibia (the tibia printed solid and with supports) | `a_mirar` |
| `medir` | the thigh and the tibia | `pasa` |
| `encaja` | the assembly | `a_mirar` |
| `simula` | the assembly | `a_mirar` |
| `aguanta` | the assembly | `a_mirar` |

`a_mirar` («to review») is not a failure: it says what a person has to look at or what is not confirmed yet. The `mensaje`
of each receipt explains it, and `alcance.no_cubre` says what that check does not cover.

## Through an agent (MCP)

With `talos-mcp` pointed at this folder (`talos preparar` gives the line), ask it to run the five checks with the
arguments in `args/`. It copies two files itself: each full receipt to `recibos/` (from `recibo.ruta`) and the loads from
`simula` to `cargas.json` (from `salida/cargas.json`, in the folder of that receipt).
