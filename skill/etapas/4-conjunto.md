# Stage 4 — Assembly

**In:** the solids, `fichas/` and the stage 3 receipts. **Out:** `conjunto.json` and its three
receipts. **Closed by:** the receipts (`talos etapas .`).

First, `talos explicar` for `encaja`, `simula` and `aguanta` when you reach each, and `recibos.md` if you come from
another session.

## The assembly (`talos-conjunto/1`)

A `.json` at the root, in mm, g and degrees; every point, in the assembly frame with the joints at zero. Its
fields: `talos explicar encaja --detalle conjunto`. It carries parts and components with their `colocacion` (**rotation
about the solid's origin first, then translation**), each screw in `uniones`, the joints
(`actuador_cuerpo_en: hijo` if the servo body is screwed to the child), the clearances, the step-by-step `montaje`, the
`cargas` (what it lifts), `base` and `gravedad`.

## The chain

| # | Command | You give | Keep |
|---|---|---|---|
| 3 | `encaja` | `conjunto`, `solidos` (every STEP), `fichas` | its receipt |
| 4 | `simula` | `conjunto`, `solidos`, `fichas`, `medidas` (step 2 receipts) | its receipt **and** the loads file |
| 5 | `aguanta` | `conjunto`, `solidos`, `fichas`, `medidas`, `impresiones` (step 1 receipts), `cargas` and `simulacion` (file and receipt of the same step 4) | its receipt |

```sh
echo '{"conjunto": "conjunto.json", "solidos": ["piezas/muslo.step", "piezas/tibia.step"], "fichas": ["fichas/servo.json"]}' > args/conjunto.encaja.json
talos encaja args/conjunto.encaja.json --hasta-acabar > recibos/conjunto.encaja.json; echo "exit: $?"
```

- `simula` leaves **the loads file** in its job; copy it to the base before `aguanta`:
  `cp "<its receipt folder>/salida/cargas.json" cargas.json` (the folder of `recibo.ruta`; from the shell,
  `contexto.ruta_detalle`).

## Where the failures are

- `encaja`: `datos.choques`, `datos.holguras`, `datos.uniones` (with `hueco_mm`), `datos.zonas` and `datos.montaje`.
- `aguanta`: rows with `coeficiente` < minimum (connection, `modo`, part, `caso`) in `datos.secciones` and
  `datos.uniones` (each one's worst; all: `salida/filas.json`). «Borde»: edge, also a hole's. Cases per joint:
  `sostener_<junta>` (weight) and `bloqueo_<junta>` (full locking torque; usually rules).
- **Removing a fillet to raise the safety factor does not fix the part**: the sharp corner is checked at 1 mm or more and
  the fillet at its edge. More radius or more material.
- **`aguanta` does not compute every part**: which it skips, in `datos.secciones_por_pieza`. To the report. It only
  follows the assembly's loads: put them all in.

## What stays `a_mirar`

- **Today `aguanta` never gives `pasa`**: without printed, broken test specimens, `a_mirar` at best
  (`aguanta_sin_contrastar`). `encaja` and `simula`, until the real component is measured.
- `agujero_sin_comprobar`: declare the hole in the datasheet (`paso` thread, `diametro_agujero_mm`), from its drawing or
  measured, never invented.
- **The face a screw clamps sits flush:** `union_con_hueco` is always removed (`hueco_mm` at 0). If it then rubs
  (`paso_justo` with `aprieta_luego`), leave it, say so.
- Moving the part away, or a window, clears a datasheet zone (`zona_invadida`, `zona_supuesta_invadida`: connector,
  cable); `datos.zonas[].aire_min_mm`: room left.
- `zona_sin_calcular`: a zone that may govern, not computed (`datos.zonas_sin_calcular`); `datos.lo_calculado` **is not
  the part's safety factor**. Change the shape or say so.
- `hueco_sin_medir`: put material of each part under the head.

## With a mesh part

`encaja` with the `.stl` in the assembly and in `solidos` (pairs with a mesh, on meshes: `datos.motor_de_malla`). If it
cannot measure, it gives `malla_no_evaluable` with the bodies and the step: pass them through `medir`; if it accepts
them, a TALOS bug: to the report. Mesh against curved STEP is measured to ± 0.01 mm: right at a threshold, to
review (`…_sin_decidir`); leave that margin. **`simula` and `aguanta` do not read meshes** (`solido_ilegible`).

**What TALOS cannot check** (`no_se_puede_comprobar` in `talos etapas`: that mesh, an assembly without joints) is not
fixed by redesigning: the stage stays pending and the report says so.
