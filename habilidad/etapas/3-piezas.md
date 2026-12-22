# Stage 3 — Parts

**In:** one solid per part in `piezas/` and the slicer's 3MF. **Out:** the `se_imprime` and `medir` receipts of
each part, in `recibos/`. **Closed by:** the receipts (`talos etapas .`).

Before the first call: `talos explicar se_imprime` and `talos explicar medir`, and `recibos.md` in this folder. The
manuals of the other commands are not needed until stage 4.

## The chain

| # | Command | You give | Keep |
|---|---|---|---|
| 1 | `se_imprime`, once per part | `piezas: [the STEP]`, `proyecto` | its receipt |
| 2 | `medir`, once per part | `solido` (the STEP) and `impresion` (the receipt of step 1) | its receipt: it carries the sliced mass |

```sh
mkdir -p args recibos
echo '{"piezas": ["piezas/tibia.step"], "proyecto": "proyecto.3mf"}' > args/tibia.se_imprime.json
talos se_imprime args/tibia.se_imprime.json --hasta-acabar > recibos/tibia.se_imprime.json; echo "exit: $?"
echo '{"solido": "piezas/tibia.step", "impresion": "recibos/tibia.se_imprime.json"}' > args/tibia.medir.json
talos medir args/tibia.medir.json --hasta-acabar > recibos/tibia.medir.json; echo "exit: $?"
```

Over MCP, the same with the `se_imprime` and `medir` tools, copying each one's receipt to `recibos/` before going on.

## What to look at and what to touch

- `se_imprime`: what fails is in `datos.puerta.zonas`, each with its `caja` in millimetres in the STEP's coordinate system
  (`marco: CAD`); the eight worst are there, and `n_zonas_falla` says how many there are. **What has to be reviewed is not
  there**: it is in `datos.puerta.peores` (where and how much, the worst of each family) and counted in `datos.puerta.tabla`.
  What is not a finding from the G-code (a missing top, an empty infill, a part on support) is said by `mensaje`.
- The `cambios` of `se_imprime` (infill, supports, perimeters…) are yours: they are slicing settings with the slicer's
  keys (the ones applied are in `datos.impresion.claves`; over MCP, with `detalle`), they stay in the receipt and the
  person will have to print with them. Say them in the report.
- Changing a part's print orientation means writing its STEP again in the new system **and** changing its
  `colocacion` in the assembly so that, assembled, it stays where it was.

## A mesh part

The skin made in Blender goes in **as an STL as it is**, not as a faceted STEP (D-074): closed, facing outwards, one
body, not cutting itself, in mm and oriented for printing; if not, a rejection saying what fails and where (TALOS does not
repair it). `se_imprime` with `piezas: [the STL]` → `medir` with `solido` (the STL) and `impresion` (sliced mass of that STL).
In stage 4, `encaja` accepts it; **`simula` and `aguanta` do not read meshes** (`solido_ilegible`): it is said in the report.
