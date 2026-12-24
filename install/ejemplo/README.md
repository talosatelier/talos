# Example: a knee

Two printed parts (`parts/muslo.step`, `parts/tibia.step`) and a bought servo (`datasheets/xl330-m288-t.json`), joined with
M2 screws (`assembly.json`). `project.3mf` comes from the default profiles of your Bambu Studio (Bambu Lab X1 Carbon,
0.4 nozzle): for your own work, use the 3MF with your settings.

## From the terminal

`./probar.sh` runs the five checks and leaves their receipts in `receipts/`. What has to come out:

| Check | On | Verdict |
|---|---|---|
| `prints` | the thigh and the tibia (the tibia printed solid and with supports) | `to_review` |
| `measure` | the thigh and the tibia | `passes` |
| `fits` | the assembly | `to_review` |
| `simulate` | the assembly | `to_review` |
| `holds` | the assembly | `to_review` |

`to_review` («to review») is not a failure: it says what a person has to look at or what is not confirmed yet. The `message`
of each receipt explains it, and `scope.does_not_cover` says what that check does not cover.

## Through an agent (MCP)

With `talos-mcp` pointed at this folder (`talos setup` gives the line), ask it to run the five checks with the
arguments in `args/`. It copies two files itself: each full receipt to `receipts/` (from `receipt.path`) and the loads from
`simulate` to `loads.json` (from `output/loads.json`, in the folder of that receipt).
