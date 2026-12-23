# Contracts — v0.17 (draft, 20-12-2026)

| File | What it fixes |
|---|---|
| `recibo.schema.json` | The common envelope of every receipt |
| `orden.schema.json` | How a command is declared: input, `datos`, codes, marks |
| `ordenes/se_imprime.json` | The «does it print?» command (0.6.0): arguments, `datos` and 27 codes, one retired |
| `casos/se_imprime.json` | Its 45 cases |
| `conjunto.schema.json` | The **assembly** (`talos-conjunto/1`): printed parts, bought components, connections, joints (v0.10: `actuador_cuerpo_en`), clearances, assembly steps and loads |
| `ejemplos/conjunto_rodilla.json` | An example assembly: the knee of slice 2, with the real fixings from the servo's datasheet (thigh and tibia, not designed) |
| `ficha.schema.json` | The **datasheet** of a bought component (`talos-ficha/1`, D-051): each value with its provenance (a document of the manufacturer or a measurement published by a third party, with its fingerprint: D-365), the envelope as simple shapes, fixings, actuator (with an optional `dinamica`: how the servo moves; only the export to simulators uses it) and (v0.9) the `zonas` it needs kept free. The datasheets live in `fichas/` (today, `xl330-m288-t.json`) |
| `ordenes/{medir,encaja,simula,aguanta}.json` | The four commands of slice 2 (0.1.0; `encaja` 0.2.0 since C3-A, 0.3.0 since D1, 0.4.0 since D2, 0.4.1 since D5b, 0.5.0 since F2b, 0.5.1 since brief 4 and 0.5.2 since brief 6; `simula` and `aguanta` 0.2.0 since D2; `simula` 0.2.1 since F2b and 0.2.2 since brief 4; `aguanta` 0.2.1 since D5b, 0.3.0 since C11, 0.4.0 since C12, 0.5.0 since C13, 0.6.0 since C14 and 0.7.0 since brief 5), all four implemented (`aguanta` in C6) |
| `casos/{medir,encaja,simula,aguanta}.json` | Their tables: 22, 28, 15 and 26 cases, against the operation, from the terminal and over MCP. 4, 0, 5 and 1 really slice: the ones that, without Bambu Studio, stay «NOT RUN» from the terminal and over MCP |
| `cargas.schema.json` | The **loads file** (`talos-cargas/1`): what `simula` leaves in `salida/cargas.json` for `aguanta` |
| `ejemplos/cargas_rodilla.json` | The loads file of the knee from `probetas/_rodilla.py` through the whole chain with Bambu Studio (30-11-2026) |
| `materiales.schema.json` | The **materials table** (`talos-materiales/1`) of `aguanta`: per filament type, XY and Z tensile strength and Z elongation at break, each with its value, its state (`fuente` or `probeta`) and its source, and whether it is confirmed with a test part. The default one ships with the command (`trabajadores/talos_trabajadores/aguanta/materiales.json`: PLA and PETG from the Bambu Lab datasheets) |
| `nucleo/` | Formats of the core (request, job, state, executors, explanation, stages, machine check) and their codes (`codigos.json`) |

## Where v0.2 comes from

Window B read 89 saved receipts from G-code gate 2.5.0 and 21 from slicing (block B2). Changes it brought:

- **The paths in `entradas` are relative** to the request's base folder. Absolute paths (base folder, detail folder) go
  in `contexto`, which `comparar` does not look at. Today receipts carry absolute paths and two machines give different
  receipts.
- **Every file that can change the verdict is an input**, with its fingerprint: the rules and the accepted ones too.
- **`umbrales.origen`** gains `cabecera_gcode`, `derivado` and `decision_herramienta`, and there are `detalle_origen`
  (text) and `regla`. Today the origin is free text.
- **«A mirar» becomes a verdict.** Today it is `pasa` with a sentence «PASSES WITH n TO REVIEW»; of 24 saved `pasa` receipts, none
  is clean.
- **`rechazado` is split from `no_evaluable`.** Today everything that could not be handled comes out the same, with free
  text. `rechazado` = the request is wrong (unreadable project, a part that does not exist, inconsistent rules);
  `no_evaluable` = the request is right but it could not be measured.
- **Stable codes.** Today `codigo` is 0, 1 or 2. The list in `se_imprime.json` is new; the rule names of each finding,
  which are already stable, stay inside `datos.puerta`.
- **A part that does not fit on the bed is `falla`**, not an error: the question «does it print?» has an answer.

## What v0.3 adds (migration inventory of the prototypes, B2; internal document that is not published)

- **The part is one or more STL files** (`piezas`). Slicing and checking run today without CadQuery; accepting STEP would
  force joining two interpreters and is not tested. A STEP is rejected with `formato_no_admitido`.
- **New code `regla_relajada_sin_aceptar`**: today the gate fails on this even with zero failing zones (7 saved receipts
  like that).
- **«Idempotent» means «returns the saved job»**, not «re-slicing gives the same numbers»: the same test part
  re-sliced gave 9 457.0 s and 56.73 g once and 9 466.0 s and 56.74 g another time (measured by an agent).
- ~~A clean «pasa» needs a three-perimeter project~~ **Corrected in v0.4:** with the default profiles `bloque_sano` passes
  clean; the «a mirar» for two perimeters only fires on thin walls (measured by window B).

## What v0.4 changes (review of the command + MCP stretch, D-027 and D-029 to D-035)

- **`pieza_no_existe` is retired from `se_imprime`** (marked `retirado`, not deleted): an input that does not exist is the
  core error `entrada_ilegible`, with no job and exit code 3 (D-027).
- **New code `pieza_no_apoya`** (falla): a part whose lowest point was off z = 0 came out «pasa» with half the part sliced
  (critical H1 of the B4 review, repeated by window B).
- **New codes `sin_capas`** (falla: the slicer produces no layer; it does not tell a part thinner than a layer from a
  broken mesh, and in both cases it does not print) **and `aviso_del_laminador`** (no evaluable: the slicer warns about
  something the command does not check, like an overhang in mid-air; it used to come out «pasa»). From the second B4
  review.
- **New code `capas_invalidas`** (rechazado): `capas` with from > to meets the schema and only the operation can know it
  is not valid; without a code it ended in a crashed job.
- **`datos.laminado`** can be an object with `error`, `motivo` and `log` when the slicer fails.
- **The `entrada` of a declaration is a closed object** (without `patternProperties`) and `x-papel` is only valid in a
  top-level field (D-032).
- **New core codes:** `entrada_no_admitida`, `carpeta_base_no_permitida`, `estado_de_otra_version`.
  `recibo_invalido` becomes retryable (D-035). The «what would work» hints hold for the terminal and for MCP.
- **A case table can expect an error with no job** (`espera.error`).

## What v0.5 adds (slice 2, block C0, D-047 to D-049)

The chain is `se_imprime(STEP)` → `medir(STEP, impresion)` → `encaja` → `simula` → `aguanta`, and each step relies on the
receipts of the one before, matched by fingerprint. `se_imprime` 0.5.0 accepts the part as STEP (one closed solid): it
slices the mesh it takes from it with the same code and the same tolerance as `medir`, and `medir` matches its receipt to
the solid by the STEP's fingerprint (the receipt's `pieza` input). The old chain, `medir(STEP)` → `se_imprime(STL)` →
`medir(STEP, malla, impresion)`, still works if the mesh is given:

- **The assembly names files by their path** relative to the base folder, and each one must also arrive as an input of
  the command (`solidos`, `fichas`, `medidas`, `impresiones`, `cargas`): that way the core copies it and fingerprints it,
  and no file changes the verdict without a fingerprint. What the assembly names and does not arrive:
  `referencia_sin_entrada`.
- **The own coordinate system of a part's solid is the print one** (+Z up, resting on z = 0). It is the orientation
  `se_imprime` slices and the one `aguanta` uses for the layers: there are not two places to declare it. The assembly's
  `colocacion` takes it to its assembled place.
- **The mass of a printed part comes from the grams of its slicing** (D-047). `medir` without slicing gives the geometry
  and the mesh, and answers «a mirar» (`medido_sin_masa`); with `impresion` (and `malla` if an STL was sliced) it gives
  the mass. `simula` rejects a part without mass from slicing: it does not estimate it with the density.
- **The centre of mass and the inertia from `medir` are those of the solid with uniform density.** A part with perimeters
  and infill does not distribute its mass like that: it goes in the receipt's `alcance.no_cubre`.
- **`aguanta` does not answer «pasa»** while the material properties do not come from printed and broken test
  parts: the most it gives is «a mirar» (`aguanta_sin_contrastar`). And `encaja` with a datasheet not confirmed with
  the component in hand does not pass clean either (`encaja_con_a_mirar`) (D-048).
- **Without a declared `montaje`, `encaja` is «no evaluable»:** not clashing in the assembled position is not being able
  to assemble.
- **What a schema cannot check** (repeated identifiers, references to bodies that do not exist, the `impresion` receipt
  of a mesh without `malla`) is rejected by the operation with its code, not by the core: that way each case in the table
  meets the input schema and can be run through the three faces.
- **MCP tools (D-007, D-049):** three fixed ones (`estado`, `cancelar`, `explicar`) + `se_imprime` + these four = 8.
  Two remain, for `comparar` and `ver`.
- **Left for its block:** the loads file (`talos-cargas/1`, C4), the materials table and the failure modes of `aguanta`
  (C5, C6). The `datos` of the four commands are open inside: they are closed when each one is implemented.

Checked [C, 29-11-2026]: the example meets the schema, is consistent inside (each identifier named exists, the actuator is
a component, every body and every connection appears in some assembly step) and fifteen changes it must not accept are
rejected at the changed field (class `ContratoDelConjunto` in `pruebas/test_contratos.py`); the four declarations meet
`orden.schema.json` and go into the binary; `talos explicar` lists them in `sin_ejecutor` and calling them gives
`orden_sin_ejecutor`. **Not checked:** that the contract is enough to implement the commands (to be known in C2 to C6),
and all the dimensions of the example.

## What v0.6 adds (slice 2, block C7: `se_imprime` for robot parts)

`aguanta` has to calculate with what was really sliced; a robot part often carries supports; its strength depends on
tops and infill. `se_imprime` 0.6.0:

- **`datos.impresion`**: the settings that govern mass and strength (material, layer heights, widths, perimeters, infill,
  solid layers, supports, brim, raft, temperatures, orientation), as they were applied to the part (header of the sliced
  G-code with what its object and its plate override), not from the project; `claves` says which key each field comes
  from and `faltan` what it does not carry. Density and diameter are also still in `datos.laminado` (`medir` reads them):
  they are the same.
- **Supports and raft do not give false failures (B14)**: the raft and the support-only layers are not compared with the
  CAD, and the part on a raft is lowered to its floor. What is thin in the part next to a support still fails and,
  without supports, the slicer's warning still comes out.
- **Tops and infill (B13), checked in the G-code**: new code `falta_tapa` (falla) and `relleno_vacio` (a mirar), with what
  was measured in `datos.tapas` (also `perimetros` counted in the G-code and `sin_capas_macizas`).
- **After review C7-R (C7-A)**: `datos.impresion` says what was applied to the part (the 3MF's object and plate override
  the header) with `fuentes`, `sin_resolver` and `derivados`; new code `parte_sobre_soporte` (a mirar: a whole part in
  mid-air held up only by support), with its case `parte-entera-sobre-soporte` and the test part
  `parte_en_el_aire`.
- **Detail paths**: every path of a file the command leaves (in `datos.laminado`, `datos.puerta` —also `entrada.3mf`,
  the commands of `seguir` and the `reglas_cambiadas` file— and `datos.mallas`) is relative to `contexto.ruta_detalle`
  and starts with `salida/`. The inputs do not carry the prefix: they go as the request names them
  (`datos.laminado.proyecto` and `.piezas`, `datos.mallas[].pieza`, and the bare name of the part or of the project
  inside a sentence), and neither does what the slicer says verbatim (`datos.laminado.avisos`). The test goes through all
  the strings of the receipt that look like a file path.

## What v0.7 adds (slice 2, block C4: `simula` 0.1.0)

- **`simula` implemented.** New inputs: `margen_minimo` (default 2, «proposal, no source»: ROBOTIS does not say what
  fraction of the stall torque to use) and `temperatura_c`, `horas_sosteniendo`, `ciclos`, which are only carried over to
  the loads file (`uso`). New `datos.a_mirar`. New codes: `sostiene_sin_contrastar` (a mirar: the motors hold the pose with margin, but
  with unmeasured datasheet values or assumed masses of what moves; with the real XL330 datasheet, the knee gives this)
  and `medida_invalida` (rechazado: what arrives in `medidas` is not a `medir` receipt as the core publishes it, or there
  are two for the same solid; without it, a broken JSON had no code).
- **`talos-cargas/1`** (`cargas.schema.json`): gravity, voltage, margin, `uso` (with `sin_declarar`), per joint its torque
  at each angle of the sweep, and per case (`sostener_<junta>`, sustained; `bloqueo_<junta>`, brief) what goes through
  each cut: force and moment received by the body on the hanging side, about the centre of its connections, split by the
  part of the component where they grip, and the moment along the joint axis at the cut with its output.
- **Assembly:** optional `tornillo.masa_g` (if missing, `simula` assumes it is steel). **Datasheet:** optional
  `centro_de_masas_mm` (if missing, `simula` takes the volume centre of its shapes and marks it as assumed).
- Checked [C, 30-11-2026]: the `simula` table through the three faces with the real worker; with Bambu Studio
  02.08.02.61, 11 of 11 from the terminal and over MCP (103 s); without it, 6 and 5 «NOT RUN» (the ones that need the
  mass of a real slicing); against the operation, all 11 (the five with the synthetic slicing). The loads example comes
  from the chain `se_imprime(STEP)` → `medir(STEP, impresion)` → `simula` of the knee from the `talos` terminal, and
  validates against its schema; the `momento_eje_nm` of its output cut is the torque of its joint. **Not checked:** that
  `aguanta` can read it as it is (to be known in C6).

### C4-A fixes (after the adversarial review of `simula`; still 0.1.0 and `talos-cargas/1`: not published)

- **The real worst pose.** Each joint is checked with the joints that influence it (upstream and downstream): with only
  one, an exact maximum (`busqueda.metodo` `cerrado`); with several, a grid and ascent (`rejilla_y_ascenso`) and a safe
  bound `par_cota_nm`; if what was found passes the margin and the bound does not, `peor_postura_sin_demostrar` in
  `a_mirar` and there is no «pasa». `datos.juntas[]` adds `postura`, `par_cota_nm`, `margen_cota` and `busqueda`.
  `paso_grados` ≤ 30. `sostener_<junta>` and `bloqueo_<junta>` are in the full pose; `par_por_angulo` is the sweep of
  the joint with the others in it.
- **`bloqueo_<junta>`:** `momento_eje_nm` = ± stall torque (before, weight torque + stall); it lacks the reaction of the
  end stop, and the note and `no_cubre` say so.
- **Cuts:** a bracket or an adapter between the actuator and its parent or its child no longer gives false statically
  indeterminate cuts; an actuator without connections on one side, `actuador_sin_uniones` in `a_mirar`.
- **Datasheet:** two `par_bloqueo` rows with the same voltage → `ficha_invalida`; a voltage between two rows uses the
  lower torque of the two.
- **Order of the rejections:** without a base goes before without joints; a broken datasheet before one without an
  actuator.
- **Servo the other way round:** the actuator's body goes with the `padre` of its joint; a servo with its body on the
  part that rotates cannot be declared today (the `conjunto_invalido` message says so). Since v0.10 it is declared with
  `actuador_cuerpo_en`.
- New case `pata-en-cadena` (12 cases).

## What v0.8 adds (slice 2, block C6: `aguanta` 0.1.0)

- **`aguanta` implemented.** Inputs: those of `simula` plus `impresiones` (`se_imprime` receipts of each part, matched
  by the fingerprint of its STEP), `cargas` (the `simula` file), `materiales` (optional), `coeficiente_min` (default 1
  on the already reduced allowable) and `paso_seccion_mm` (new, default 1; > 0 and ≤ 5). It reads the assembly, the
  datasheets, the solids and the measurements along the `simula` path, with the same codes (new in the declaration:
  `sin_juntas`, `ficha_sin_actuador`, `medida_invalida`, `medida_de_otro_solido`, `pieza_sin_masa`) and one of its own,
  `impresion_invalida`. 20 codes.
- **Loads:** they validate against `talos-cargas/1` (without jsonschema in the worker: a validator of the subset the
  schemas use, compared with jsonschema in the tests), their assembly fingerprint is that of the one that arrives, and
  its own kinematics (without MuJoCo) puts the centre of the connections of each cut at its `punto_mm` (≤ 0.001 mm).
- **Connections** by formula, each screw and case a row: shear and tension of the screw (4.8 steel assumed, against its
  yield strength; NASA RP-1228), crushing under the screw and edge distance in each printed part (1.5·d rule; a mirar below 3·d) and
  pull-out of the thread formed in plastic (DuPont). A thread in a component is not calculated (`rosca_sin_dato`).
- **Sections** of each printed part as a beam between its two furthest load points, with the shell of its print
  settings, the allowable reduced by the load factor (Ticona, table 7.01) and by the layer orientation
  (Z* = min(Z, 0.5·XY)). Each station in `salida/secciones.json`.
- **After its review (C6-A, same 0.1.0, not published):** the loads file carries `sostener_<junta>` and
  `bloqueo_<junta>` for each joint and, in the stall case, the output torque = `par_bloqueo_nm` (if not,
  `cargas_invalidas`); the part with a single load point carrying more than its weight goes to `pieza_sin_sujecion`;
  the shell by directions (walls along the layer plane, tops along the normal; without skin, area 0); stations also where
  the section changes (mesh vertices) and the edge at every height of the screw's stretch; several branches as a
  composite section (the joint torque and Δ whole to its branch; branches without a path between loads discarded,
  `rama_sin_camino`; torsion as a couple of forces, `torsion_en_ramas`); stations more than 15° off the material, not
  calculated (`camino_fuera_del_eje`); oblique allowable by Tsai-Hill, σ–τ safety factor with adm_τ = Z*·factor/√3,
  torsion with the inscribed circle or Bredt, 3·V/A in the shell and the screw against Re = 320 MPa. Each section row
  carries `zona_sin_calcular_mm` and `ramas_descartadas`.
- **`bloqueo_<junta>`:** the added torque Δ goes through the output cut, through the cuts whose `cuelgan` contains its
  own, and through those of the actuator's body (path through the end stop), and constant through the sections of its
  parts.
- **Nothing passes** with the default table (D-048): `aguanta_sin_contrastar` at most. «aguanta» is only given with all
  materials confirmed and nothing in `a_mirar` (proven in a verdict test: with the XL330 there is always something to
  review, its thread).
- Checked [C, 30-11-2026]: the table against the operation, 13 of 13 (the healthy one with synthetic prints, without
  Bambu Studio). The terminal, MCP and Bambu Studio parts, in the block report.

## What v0.9 adds (brief D1: `encaja` 0.3.0, the connection with a gap and the datasheet zones)

An outside agent designed a knee with TALOS alone (1-12-2026) and `encaja` gave it «a mirar» only for the unmeasured
datasheet: it did not see that its twelve screws closed 0.25 mm of clearance by bending the parts, or that an arm of the tibia
covered the exit of the servo's cables.

- **`datos.uniones[].hueco_mm`** (and `huecos`): what the screw closes when tightened, along its axis and in the disc of
  its head, between the part where the head bears and where it threads, adding up the gaps with the parts in between; 0
  in contact, null if the material of one is missing. `largo.atraviesa_mm` does not change (it still counts the gap
  inside). Above **`hueco_union_max_mm` = 0.05 mm** (`decision_herramienta`: below it is modelling tolerance), «a mirar»
  `union_con_hueco`; `sujeta` does not change. `alcance.no_cubre` says that the stress of closing the gap is not
  calculated. (The threshold cannot be changed by request: `encaja` does not accept `umbrales`, like its others.)
- **`zonas` in the datasheet** (`talos-ficha/1`, optional field): places the component needs kept free (`conector`,
  `cable`, `acceso`, `ventilacion`), with their `parte` (they move with it), a box or a cylinder (`forma`), `para` and a
  single `estado` (`fuente`, `medido` or `supuesto`; if any dimension is assumed, the whole zone goes as `supuesto` and
  the note says what comes from the source). **They are not material**: no clashes, no masses, no `simula` and no
  `aguanta` (a test checks that those commands do not read them). They can overlap their own component.
- **`encaja` checks each zone** against every body that is not of its component (of a screw that goes through it or
  threads into it, only the head), assembled and in the sweep of each joint (the zone rotates with its part and counts
  for the step's arc, with the same guarantees as the clashes); in the assembly steps, no. Invaded = common volume
  > 0.01 mm³. A `fuente` or `medido` zone: **falla `zona_invadida`** (precedence: behind `choque_al_girar` and ahead of
  `holgura_insuficiente`: a clash prevents assembly; an occupied zone prevents using the component). A `supuesto` zone:
  «a mirar» `zona_supuesta_invadida`, one per zone, with the note of the assumption. `datos.zonas`: each zone with its
  invasions (assembled, all of them; when rotating, those of the first angle on each side), the free range per joint
  and `aire_min_mm` (with its body, joint and angle). The datasheet values used (`ficha_sin_medir`) also count the zones.
- **`paso_justo` with `aprieta_luego`**: if what passes and what it passes against are joined by a screw from a later
  step and the step slides normal to that screw's axis, the text says that it is the face a screw clamps later and that
  rubbing there is expected (so as not to open a gap to remove the warning). If the step goes along the axis, no (that
  face separates when pulled out: the rubbing is on another one, like a tab in its slot).
- **The XL330 datasheet** carries `cable_1` and `cable_2`: x ±(6.1…9.9), y −14…−4 and the rear face z = −19.5 measured
  on the official STEP (the strips of its two connectors, mouth towards −Z); the 4 mm depth behind (down to z = −23.5)
  is assumed. That is why the default knee (`probetas/_rodilla.py`) stays «a mirar» but with two more
  `zona_supuesta_invadida`: the rear disc of its tibia (Ø18, z −25.5…−22.5) goes 1 mm into each zone, 2.895 mm³.
- `encaja` table: 19 cases, two new ones: `rodilla-con-hueco` (the agent's knee, `probetas/_rodilla_horquilla.py`:
  «a mirar» with twelve `union_con_hueco` of 0.25 mm and the two invaded zones, 7.41 mm³ each) and
  `rodilla-zona-invadida` (the default one with a test datasheet of source zones: `zona_invadida`). 16 codes.

## What v0.10 adds (brief D2: the servo with its body on the rotating part; `encaja` 0.4.0, `simula` and `aguanta` 0.2.0)

Two servos go in the MicroDuck thigh: the knee one with its body in the thigh (the parent) and the hip pitch one with
its output towards the hip (the body in the child). And to calculate the leg standing up, the base is the foot: the same
servos end up with their body in the child. Up to v0.9 that could not be declared (D-059).

- **`juntas[].actuador_cuerpo_en`** (`padre` | `hijo`, default `padre`; `formato` stays `talos-conjunto/1`): which side
  of the joint the actuator's body goes with (its shapes, its `en: cuerpo` fixings, its zones of that part and its mass);
  the output and the support go with the other. The axis, the zero and the sign of the joint do not change (the angle is
  that of the child relative to the parent about `eje.direccion`). An assembly without the field gives the same as
  before (checked with the default knee: the same `datos` in the three commands; only the version changes and, in
  `simula`, the assembly fingerprint if the field is written).
- **Consistency** (`conjunto_invalido`, in the three commands along the `encaja` path): a connection that grips the
  actuator's body (`en: cuerpo` fixing, or no fixing) must join a part on that side; one that grips its output or its
  support, a part on the other. The message gives the joint, the connection, the part and the side, and says that with
  the body screwed to the other side it is `actuador_cuerpo_en: <the other>`. A part's side is the joint body it reaches
  through the connections that do not grip that actuator; if it reaches none, it is not checked (the old rule holds:
  «it moves nothing»). A component moves one joint at most (it already was so).
- **`encaja`**: the groups each joint rotates come from there (sweep, clearances, zones, assembly, connections).
  **`simula`**: the component's whole mass goes with its body, to the MuJoCo body on its side; torque, worst pose, bound
  and cuts the same on the new model. The D-059 message disappears. **`aguanta`**: no code changes; its cuts already say
  the part of each interface, so the torque enters through the output connections (whether in the parent or in the
  child) and leaves through those of the body. `talos-cargas/1` does not change: `aguanta` reads the assembly.
- **A component that moves no joint** (without an `actuador` naming it) stays the same: it goes whole (body, output and
  support together) with what joins it.
- New test parts `conjunto_`, `simula_` and `aguanta_pata_dos_servos` (`probetas/_pata_dos_servos.py`): case
  `pata-dos-servos` in the three tables (`encaja` «pasa», `simula` «sostiene» with 5.64×, `aguanta`
  `union_no_aguanta`: with D-062 the knee's stall torque reaches the hip plate).

## What v0.11 changes (brief D5b: fixes from adversarial review D5a and from the D3 leg; `encaja` 0.4.1, `aguanta` 0.2.1)

No new or retired code; the case tables do not change (same verdicts and codes).

- **`encaja` 0.4.1.** `datos.uniones[].hueco_mm` is measured differently (H2, H3, H13): what it joins, trimmed by the
  cylinder of the head radius around the screw's axis, is ordered by the geometry from the head (not by the order of
  `une`) and the gap between two consecutive ones is the **minimum distance** between them; the sum is `hueco_mm`. With
  the screw tilted 3° and 5° between plates 0.25 mm apart it gives 0.25 (before, 0.041 and 0), and `une` out of order
  gives the same as in order. Something in `une` without material in that cylinder (a spacer with a hole larger than
  the head): `hueco_mm: null`, `hueco_sin_material` with the list and a new «a mirar» **`hueco_sin_medir`** (D-052). The
  text of `umbrales.hueco_union_max_mm` says what is measured. A joint with a limit at zero (`[-90, 0]`) and zones no
  longer crashes (H1). `actuador_cuerpo_en` on a joint without `actuador` is `conjunto_invalido` (H11; the assembly
  schema requires it with `dependentRequired`), and the consistency message for a connection to the actuator without
  `fijacion` says it is taken as the body and that the fixing should be declared, without proposing the field's other
  value if that does not fit either (H12).
- **`aguanta` 0.2.1.** A part with a single load point through which the stall torque passes (path from the base through
  the end stop, or the end one that pushes while locked) no longer «only carries its weight»: `pieza_sin_sujecion` with
  the force and torque that pass and in which case (H4). The base with two or more load points: `pieza_sin_sujecion`
  (it is the base, with the resultant that reaches it, in the stall case with the torque) and state `sin_sujecion` in
  `secciones`, not `pieza_sin_equilibrio`; and `alcance.no_cubre` says so (H5). A load declared outside the part (the
  straight stretch to it leaves the material) no longer makes the command crash: «a mirar»
  **`tramo_fuera_del_material`**, state `fuera_del_material`, and a station with less section than one extrusion line is
  not calculated (`umbrales.area_min_seccion_mm2` = 0.08 mm², H14). In the cut of a joint with output and support, the
  moment along that joint's axis goes entirely through the output **in all cases** (also the stall torque of another
  joint on its way to the base); with non-parallel axes, only its component along that axis (H15).
  **`datos.secciones_por_pieza`** (`calculadas` and `sin_calcular` with its reason) and the message of the four verdicts
  with «sections calculated in N of M parts; not calculated: …» (H16).
- Changes in the receipts of the default test parts (with numbers in `probetas/README.md`): `encaja`, only the text of
  the gap threshold; `aguanta`, the thigh of the default knee becomes `pieza_sin_sujecion` (0.478 N·m in
  `bloqueo_rodilla`), the hip of the two-servo leg says it is the base and the torque that passes (0.547 N·m), and the
  message and `secciones_por_pieza`.

## What v0.12 adds (brief F2b: the mesh part; `medir` 0.2.0, `encaja` 0.5.0, `simula` 0.2.1, `aguanta` 0.2.2)

A part born as a mesh (the T-rex skin made in Blender) goes in **as an STL**, not as a faceted STEP (D-074).
New dependency: `manifold3d` 3.5.5, Apache-2.0 (D-075).

- **Reading** (`talos_trabajadores/comun/malla.py`, the same for both commands): binary or ASCII STL (the latter, with or
  without the UTF-8 BOM mark in front: review F2b-R2, R5), by the `.stl` extension (3MF, OBJ and the rest stay in
  `formato_no_admitido`). It is valid if it is a closed mesh (each edge in two triangles), consistently oriented and
  facing outwards (positive volume), a single body, with finite numbers and without degenerate triangles that break it;
  since review F2b-R (H1 and H2), also with positive total volume, each cavity entirely inside the outer shell without
  touching it, the cavities neither overlapping nor one inside another, and **not cutting itself**: crossings are looked
  for between all pairs of triangles with no vertex in common whose boxes touch and, since review F2b-R2 (R1), between
  those with a single vertex in common if the triangles of that vertex, seen from its normal, do not make a turn without
  overlapping (the bipyramid over a pentagram passed with 31 % extra volume); a crossing spanning less than 0.001 mm is
  tolerated (two surfaces brushing at float32 precision). Measured cost and decision, in D-074. If not, today's codes
  (`solido_no_cerrado`, `varios_solidos`, `solido_ilegible`; in `encaja`, `solido_ilegible` with the reason), saying what
  and where; nothing is repaired. A truncated file, a header that lies about the number of triangles, a STEP named
  `.stl` or arbitrary bytes: rejection with a code, never a crash.
- **`medir` 0.2.0.** `solido` can be an STL: exact volume, box, centre and inertia of the polyhedron (without OCCT); the
  fingerprinted mesh is the part itself (`datos.malla.es_la_pieza`; with a `malla` from another file,
  `malla_de_otro_solido`; `tolerancia_malla_mm` is not valid); the mass, from a `se_imprime` receipt that sliced **that
  same STL** (`impresion_de_otra_malla` if not). `datos.solido` says `geometria: malla`, `formato` and `triangulos`. A
  STEP gives the same as with 0.1.x except the version and the text of `formato_no_admitido` («is neither a STEP
  nor an STL»); an STL with a STEP extension is no longer `formato_no_admitido` but `solido_ilegible` («it is an STL with a
  STEP extension», like the STEP with an STL extension), and the «what would work» of `solido_ilegible` and `varios_solidos`
  holds for both (review F2b-R, M4; case `stl-como-solido`). Four new cases: `malla-stl-sin-laminar`,
  `malla-stl-con-laminado`, `malla-stl-abierta`, `malla-stl-dos-cuerpos`.
- **`encaja` 0.5.0.** A part of the assembly can be an STL. Every pair that includes a mesh is measured on meshes with
  manifold3d: exact common volume between polyhedra (clashes assembled, when rotating and at each assembly step, zones)
  and minimum distance between triangles (clearances, assembly clearance, heads); the OCCT body that makes the pair (another
  part in STEP, a screw, the shape of a datasheet) is tessellated once with `medir`'s default tolerance (0.01 mm,
  0.1 rad). Screws that go through a mesh: cuts by planes normal to the axis and rays around the axis (the same questions
  and thresholds as in STEP; the Ø and the offset of a hole that clashes, by a circle fitted to the cut). Same codes and
  thresholds, plus one; nothing new gives «pasa» for not knowing. **`malla_no_evaluable`** (no evaluable, review F2b-R,
  H3): if the mesh engine cannot measure (manifold3d does not accept a mesh, OCCT does not tessellate a body, any other
  exception inside a measurement with a mesh), the command stops at that step with a receipt that names the bodies and
  the step, what was measured before in `datos` and the cut in `alcance.no_cubre`; never a crash without a receipt. The
  nodes of the OCCT tessellation are merged below 1e-7 mm (OCCT's Precision::Confusion): merged by exact equality, a
  rotated body (not parallel to z) left the mesh open and brought the command down. `datos.motor_de_malla` (only if
  there is a mesh) gives engine and version, the rule, each mesh part with its triangles, the tessellation tolerance and
  what was tessellated; `umbrales` carries `tolerancia_teselado_mm` and `angular_teselado_rad`, and `alcance` what it does
  not cover (the self-crossings of a mesh that are tolerated or not compared, the tessellation error of the STEP files
  that make the pair). **Tessellation uncertainty** (review F2b-R, H5; D-076): the mesh of an OCCT body with curved faces
  departs from it up to the tessellation tolerance (flat faces come out exact; if OCCT measures a face further off, as in
  spheres and cones, it is tessellated finer until it is within; since review F2b-R2 (R2), if that OCCT measurement does
  not drop by at least 25 % between two consecutive tessellations, as in a B-spline with poles, refinement stops: the
  mesh is measured by sampling, points of its triangles projected onto the curved faces, and it is only valid if what
  was measured stays within half the tolerance or less; if not, `malla_no_evaluable` saying what was measured; what was
  sampled goes in `datos.motor_de_malla.desvio_por_muestreo` and in `alcance.no_cubre`, «sampling, not a bound»), so a
  distance between that body and a mesh carries ± that tolerance, and a common volume, some bounds (the body's mesh
  without and with the band of its curved triangles widened by the tolerance, built only next to the common part and the
  other part). Only what is decided with them is decided: a clearance meets if measured − uncertainty reaches the minimum
  and fails if measured + uncertainty does not reach it (`holguras[].incertidumbre_mm`, `cumple` null in between); a
  clash (assembled, when rotating, at a step, a shank through its hole, a zone) if the lower bound exceeds 0.01 mm³
  (`volumen_entre_mm3`); the head bears or not, the gap of a connection, a close pair or a tight step, with their
  uncertainty. What stays in between goes to «a mirar» (`holgura_sin_decidir`, `volumen_sin_decidir`,
  `asiento_sin_decidir`; `union_con_hueco`, `par_cercano_sin_holgura` and `paso_justo` with «may be»), the free range
  of a joint ends before an undecided angle and a step with an undecided stretch stays `libre` null. A rub (less than
  0.01 mm³) that the tessellation does not let you see is not noted. Two meshes, or two OCCT bodies, are measured exactly
  (uncertainty 0): **a part in STL is the part** (what is manufactured); its error against the design it came from is
  not known, and `alcance.no_cubre` says so (review F2b-R, H6). If a screw lands on an opening of a mesh that is not a
  circle (a slot), `agujeros[].abertura_no_redonda` and the message say so instead of «there is no hole» (same code as in
  STEP; H4), also with a round hole next to it: the opening the screw's line passes through is checked first, and only
  if it passes through none, the nearest circle (review F2b-R2, R4). **An assembly of STEP only does not go through the
  mesh engine:** same receipt, value by value, except the version and the uncertainty fields (always present: 0, or the
  volume twice in `volumen_entre_mm3`) (checked on the case tables, below). Three new cases: `dos-piezas-en-stl`
  («pasa», as in STEP), `rodilla-muslo-en-stl` («a mirar», as in STEP) and `stl-abierto` (`solido_ilegible`).
- **`simula` 0.2.1 and `aguanta` 0.2.2** do not read meshes: with a part in STL, `solido_ilegible` saying they need the
  STEP (before, the same code with «the file ends before “END-ISO-10303-21;” (it is cut short)», which was not true).
  Nothing else changes: their receipts with STEP are the same as before except the version.
- `conjunto.schema.json`: `piezas[].solido` says STEP or STL.
- **Out of scope:** `aguanta` on meshes, press fits, 3MF (today `formato_no_admitido` in `medir`; in `encaja` a `.3mf` is
  read as STEP and gives `solido_ilegible` with «it is cut short», which is not the cause: checked on the operation on
  2-12-2026).

## What is checked and what is not

- The schemas are well formed; `se_imprime.json` meets `orden.schema.json`; each case uses a declared code, with its
  verdict and its exit code; a receipt with the real shape of the fields validates, and each mutated receipt (an absolute
  path or one that leaves the base folder, a free origin, an undeclared key, «pasa» with a partial analysis…) is rejected
  for its reason. It is checked by `pruebas/test_contratos.py`, which the CI runs and which holds for every command in
  `ordenes/` and every table in `casos/`: `python3 -m pip install -r contratos/pruebas/requisitos.txt` and
  `python3 -m unittest discover -s contratos/pruebas -v` (`TALOS_CONTRATOS=<folder>` points it at another copy of the
  contracts).
- **`se_imprime`: the table runs through the three faces with the real worker** [C, 29-11-2026]: against the operation in
  Python, from the terminal and over MCP (`nucleo/talos-mcp/tests/casos_se_imprime.rs`). With Bambu Studio 02.08.02.61 and
  the neutral project, 45 of 45 (v0.6, repeated on 30-11-2026 through the three faces). Without it (the CI), only the
  ones that do not slice run and the rest stay «NOT RUN», stated and counted.
- **`medir`: the table runs through the three faces with the real worker** [C, 29-11-2026]. The base of each case is
  made by its test part (`probetas/solido_*.py`, one per case; `probetas/README.md`), the same for all three:
  - against the operation in Python (`trabajadores/pruebas/medir/test_contrato.py`): all 19 (18 until review F2b-R,
    which added `ni-step-ni-stl`; 31 s without Bambu Studio, on 2-12-2026, with 18); without Bambu Studio, the four
    «medido» ones with the synthetic receipt in place of the real one;
  - from the terminal (`talos medir … --hasta-acabar`) and over MCP (`nucleo/talos-mcp/tests/casos_medir.rs`, the same
    runner as the `se_imprime` table): with Bambu Studio 02.08.02.61, the 18 through both faces, same verdict, code,
    exit code and job identifier (114 s, measured on 2-12-2026; with the 19 of review F2b-R, 19 of 19 in 75 s on two
    cores, the same day; the 14 of v0.11, 68 s on 29-11-2026); without it (as it runs in the CI), 14 (80 s on two
    cores, on 2-12-2026; 15 since review F2b-R, not measured), and the four «medido» ones (`cubo-con-laminado`,
    `cubo-con-laminado-de-stl`, `cubo-macizo-masa-cuadra`, `malla-stl-con-laminado`) stay «NOT RUN»: their print
    receipt comes from a real slicing.
  - The print rejections and `masa_incoherente` use a synthetic `se_imprime` receipt (the real operation with a fake
    slicer; that it carries the real one's keys is checked by `medir`'s `test_bambu_real`), not one from a slicing.
  - **Not checked by the table:** `cubo-macizo-masa-cuadra` only requires `medido` (the grams do not exceed the solid
    × 1.05); that they do not fall short (±5 % of volume × density) is checked by `medir`'s `test_bambu_real`, not the
    table. The receipt's numbers (volume, centre, inertia) are not checked by the runner, only verdict and code; the
    operation's tests check them.
- **`encaja`: the table runs through the three faces with the real worker** [C, 30-11-2026]. The base of each case is
  made by its test part (`probetas/conjunto_*.py`, one per case, on the parametric knee `probetas/_rodilla.py`): the
  assembly, its STEP files and the XL330 datasheet; the base request is the knee's and each case changes its own part:
  - against the operation in Python (`trabajadores/pruebas/encaja/test_contrato.py`): all 23 (160 s, on 2-12-2026), and
    the message of each broken variant names the part, the screw, the joint or the angle concerned;
  - from the terminal (`talos encaja … --hasta-acabar`) and over MCP (`nucleo/talos-mcp/tests/casos_encaja.rs`, the same
    runner): the 23 through both faces, same verdict, code and exit code (377 s with eight cores, measured on
    2-12-2026; the 16 from before, 224 s on 30-11-2026). None needs Bambu Studio: they run the same in the CI.
  **Not checked:** that the knee really assembles (nothing printed or assembled), the dimensions of the servo's
  datasheet not confirmed with one in hand (that is why the healthy knee gives «a mirar»), the shape of the screw heads
  (assumed) and what happens between two angles of the sweep or off the straight path of each assembly step.
- **The part in STL (v0.12)** [C, 2-12-2026]. Through the tables, the seven new cases (four of `medir`, three of
  `encaja`) through the three faces, in the counts above. Against the operation, 58 tests (`malla/test_lectura.py` 22,
  `medir/test_malla.py` 13, `encaja/test_malla.py` 21, `simula/test_malla.py` 2): hostile reading, each rejection, exact
  measurements, the F2a control (30 × 20 × 10 box with a Ø6 hole: 5 717.3738 mm³ in fine STL against 5 717.2567 exact;
  clearance of the Ø5 pin, 0.499844 against 0.5; with Ø6.2, 19.1558 mm³ in common against 19.1637 by calculation),
  analytical answers and screws in a mesh with their STEP twin. An assembly of STEP only gives the same receipt as v0.11
  value by value in the 61 cases of the four tables against the operation, except `version_orden`, the text of
  `formato_no_admitido` and the fingerprint of the synthetic print receipt (made on each pass). Mutants of the new
  checks: 27, 25 die, and the other 2 do not change any output.
  **Not checked:** a mesh that cuts itself, a mesh that `comun/malla` accepts and manifold3d does not (tested with a
  double), screws on the real meshes of the foot (its assembly has none) and the tessellation error of the OCCT bodies
  that pair with a mesh beyond the control and the test parts.
  **Not solved (review F2b-R2, R3):** a valid mesh with thousands of long thin triangles touching in the same area (fan
  tops) puts `medir` above its 300 s cap and it comes out `tiempo_agotado`, honest but with a good part: a R20 × 10
  cylinder with 50 000 sides and fan tops (200 000 triangles) takes 510 s for the reading alone (3-12-2026, one core;
  425–627 s in the review). All the slivers of a top share the centre vertex, so their boxes touch two by two and the
  crossing search compares them all (D-074).
- `datos.laminado` and `datos.puerta` are open: they are closed with the B2 migration inventory.
- The sentences of the codes and the «what would work» hints are a proposal; they are adjusted when the operation is
  migrated.
- It moves to v1 when the case table runs against the operation, the command and MCP.

## Format of a case table

`casos/<orden>.json`: list of cases with `id`, `que_prueba`, `probeta` (script that generates the part, or `null`),
`peticion` (what changes relative to the base request) and `espera` (`veredicto`, `codigo`, `salida` and, if needed,
`completo`, `datos_contiene`, `id_distinto_de` —another case whose job identifier must be different— and `al_repetir`
—what happens when the same request is launched a second time: `mismo_id`, `relanzado`—). A case can also carry
`retoca`: `{path of a receipt: {"key.inside": value}}`, what is changed in it by hand after publishing it. Each case is
run three times: against the operation in Python, against the `talos` command and against MCP with a real client. The
three must give the same.

A case that ends in an error with no job (D-027) carries `espera` with `error` (a code from `nucleo/codigos.json` with
verdict «error») and `salida: 3`, and nothing else: there is no receipt or identifier. That case is only run against the
command and MCP (over MCP, `isError` true and the same code): the core gives the error before starting the operation.
The receipts the test part leaves (synthetic, or from the operation run in the process) were not published by the
core: the runner passes them through it before using them (`nucleo/talos-mcp/tests/corredor/publicar.rs`, D-144).
`espera.codigo` can be a code of the command or one from `nucleo/codigos.json` with a verdict (a core receipt).

The files a case needs and that `.gitignore` forbids (a truncated 3MF, for example) are generated by the case itself
when it runs; they are not kept in the repo.

## From the declaration to the job request

The caller (terminal or MCP) gives the arguments that `entrada` describes. With them the core builds the job request
(`contratos/nucleo/peticion.schema.json`), the same through both faces:

- An `entrada` field marked with `"x-papel": "<papel>"` is a file path (or a list of paths), relative to the base
  folder. It goes into `entradas` with that role: the core copies it, fingerprints it and the worker reads the copy. It
  is only valid in a top-level field, and the `entrada` is a closed object (D-032).
- The base folder is, from the terminal, the folder the call is made from; over MCP, the `carpeta_base` argument, which
  must lie inside an allowed root of the server (D-029). An input is a regular file inside it (D-023, D-030); at most 64
  per request and `entrada_max_mb` among all of them (D-034).
- Everything else reaches the worker as it is, in `parametros`.
- The thresholds a command applies are written in the receipt by its operation; if they come from a rules file, that
  file is one more input.

## What v0.13 adds (brief ICM-2: projects by stages)

- **`nucleo/etapas.schema.json` (`talos-etapas/1`, D-096):** what `talos etapas <proyecto>` answers: the five stages, why
  each one is pending, which one is next and what it does not check. It is terminal output, made so that the desktop app
  can draw it later. `etapas` becomes a reserved name: no command can be called that.
- **`corto` in a command's declaration (D-098):** what comes out of `datos` when its receipt is shown short.
  `al_detalle`, the fields that never say whether something is wrong; `filas`, the lists from which the passing rows
  come out, with the condition in a JSON schema or against a threshold of the same receipt; `umbrales`, which ones
  decided each code or each kind of «a mirar». It says what **comes out**: a new field, or a command without `corto`,
  goes whole. Optional, and it does not change the command's version: neither what it measures nor its receipt are
  different.
- **`corto.vara` (D-120):** the optional arguments that move the verdict, each with its value if nobody asks for it
  (`de_serie`) and, if needed to understand it, the part of `datos` that says what was asked for (`en`). From there come
  the short receipt's `no_de_serie` —only when there is one— and the `talos etapas` warning; the `en` part of what was
  asked for does not go to the detail (one's own materials table goes whole; the default one, no). A new optional
  argument goes in `vara` or, with its reason, in `SIN_VARA` of `pruebas/test_contratos.py`: if it is in neither, the
  test fails. With it, a case that asks for it.
- **`filas.mas_justa`:** of the rows that come out because they pass, the one with the lowest number, with the fields
  stated. The connections of `aguanta` carry it.
- **New cases**, the ones that ask for what is not default: `tolerancia-de-quien-pide` (`medir`), `paso-de-quien-pide`
  (`encaja`), `margen-de-quien-pide` (`simula`), `materiales-de-quien-pide` and `coeficiente-de-quien-pide` (`aguanta`).
- **`nucleo/recibo-corto.schema.json` (`talos-recibo-corto/1`) and `nucleo/recibo-detalle.schema.json`
  (`talos-recibo-detalle/1`):** what MCP answers. They are not receipts: no command accepts them as input.
- **`nucleo/explicacion.schema.json` moves to `talos-explicacion/2` (D-099):** of a command, its fields and the names of
  its codes by verdict; `detalle` gives a whole part (`codigos`, `datos`, `codigos_nucleo` and, for a command that reads
  an assembly, `conjunto`: the fields of the file, taken from `conjunto.schema.json`, D-123). Nothing saved carries
  version 1: it was a response, not a file.

## What v0.14 adds (brief C11: a receipt changed by hand does not pass from one command to another; `aguanta` 0.3.0)

- **`x-recibo-de` in the declaration (D-140):** next to `x-papel`, it says that file is the receipt of another command.
  The core cross-checks it with the one it published (by `id_trabajo`, in its state folder) before launching anything,
  the same from the terminal, over MCP and with `talos lanzar`. It checks the copy the worker is going to read, not the
  project's file. `medir.impresion`, `simula.medidas`, `aguanta.medidas`, `aguanta.impresiones` and `aguanta.simulacion`
  carry it. That the receipt is from the right command is still said by the worker (`impresion_invalida`,
  `medida_invalida`, `simulacion_invalida`).
- **Valid:** the same file or the same content in another form (keys in another order, spaces, `1.0` for `1`): the
  desktop app's comparison (`talos-contrato/src/cotejo.rs`), which is a single one. The short receipt is not valid: it is
  another format.
- **In a chain (D-143):** if the published receipt was made with another, that other one must also be the published
  one. One made before C11 with a retouched receipt does not pass.
- **Four errors with no job in `nucleo/codigos.json`** (exit code 3; over MCP, `isError`), and none says what it does
  not know: `recibo_retocado` (its job is there and what it published is something else), `recibo_sin_trabajo` (it is not
  from this state folder: another machine, another folder, or it is not a receipt), `recibo_sin_contrastar` (its job is
  there and cannot be read) and `recibo_no_cabe` (more than 32 MiB). The message says which command to repeat, and with
  which chain.
- **`aguanta` 0.3.0 (D-142):** `simulacion`, required: the receipt of the `simula` that produced the loads. The
  fingerprint of `cargas` must be that of `datos.cargas.sha256` in that receipt; if not, `cargas_de_otra_simula`. A
  receipt that is not from `simula` or that did not produce loads, `simulacion_invalida`. Without the field there is no
  verdict: `argumentos_invalidos`, which names it. Nothing it calculates changes. The 0.2.2 receipts remain valid as
  documents; they are not from today's version.
- **New cases:** `impresion-retocada` and `impresion-de-otro-equipo` (`medir`), `medida-retocada` (`simula`),
  `impresion-retocada`, `cargas-retocadas` and `simulacion-de-otra-orden` (`aguanta`); and `retoca` in the table format.
- **What it does not protect against:** whoever can write to the state folder can change both at once. There is no
  signature.

## What v0.15 adds (brief C12: stress next to holes, screws and section changes; `aguanta` 0.4.0)

- **The sections carry the concentration of their shape (D-170):** holes, steps, slots and sharp corners, taken from the
  mesh. `datos.secciones[].concentracion` (null if none governs) gives `tipo`, `k`, `radio_mm` and the beam stress
  without it. With the same files, a 0.3.0 safety factor can drop: the healthy knee goes from 1.33 to 1.15.
- **It calculates where it did not before:** between the screws of a connection the load enters screw by screw
  (`zona_sin_calcular_mm` empty where it said «from 0 to 8 mm»), and where the material goes sideways the section is the
  one perpendicular to it (D-172).
- **`zona_sin_calcular` (a mirar, exit code 0, D-173):** nothing calculated fails, but a zone that may govern cannot be
  calculated. `datos.coeficiente_min` is null, not that of what was calculated.
- **Two new fields, always present:** `datos.zonas_sin_calcular` (part, from where to where, reason, how low it could go
  and in which case) and `datos.lo_calculado` (the lowest safety factor of what was calculated, and where).
- **New cases:** `brazos-estrechos`, `lengueta-entre-tornillos`, `placa-con-agujero` and `hueco-de-lados-torcidos`.
  `pata-dos-servos` stays at «falla» and changes code: `seccion_no_aguanta` (the tibia, 0.116) for `union_no_aguanta` (the
  hip, 0.266).
- **What it still does not answer:** D-174. The 0.3.0 receipts remain valid as documents; they are not from today's
  version.

## What v0.16 adds (brief C13: the path of each load and holes that are not round; `aguanta` 0.5.0)

- **Each declared load, with its path to the support (D-183).** Up to 0.4.0 the straight line between the two furthest
  loads was checked, and an arm off to one side was not checked. Now it is followed inside the material and cut across;
  the piece that cannot be cut is a zone in `datos.zonas_sin_calcular`, and then there is no safety factor for the part.
- **The stall torque goes out through the furthest load (D-184).** If with another of the declared ones locked the part
  does not reach the minimum, it is a zone not calculated: the assembly does not say what is locked.
- **An arm that joins the part right in front of a hole** is a zone not calculated if it could govern (D-200).
- **A 0.4.0 safety factor can drop:** elongated holes, windows, holes next to an edge or next to another, sloping walls
  (D-196, D-197). And rise: an eye with the load at its centre, a light arm, screws almost in line, the torsion of a
  rectangle (D-184, D-198, D-199). Rotating or mirroring the part with its loads does not change it.
- **Fields:** in `concentracion`, `redondo` (null if it is not a hole) and `k` null if the beam alone has almost no stress
  at that point; in the stations file, `u`, the direction each section faces. None changes name or place.
- **New cases:** `rodilla-puente-fino` (the healthy knee of 0.4.0: the bridge between its two arms does not withstand the
  stall torque and was not checked), `brazo-de-lado` and `ranura-atravesada`. The healthy knee now has the 6 mm bridge,
  not the 4 mm one.
- **What it still does not answer:** D-174, with what changes in D-183 and D-196.

## What v0.17 adds (brief C14: what goes from layer to layer next to a corner; `aguanta` 0.6.0)

- **One more row per plate corner (D-202).** In an L or an arm loaded face-on to the plate, what breaks is the wall next
  to the corner, at mid-depth, from layer to layer: the bending across the thin side of the strip passes to the wide
  side by twisting it and presses against the corner. No section sees it (0.5.0 gave 1.02 where a finite-element
  calculation gives 0.63 to 0.8). Each step, slot or sharp corner of a plate now carries, besides its usual row, another
  with only that τ; the worse one governs. It goes in `secciones` with `concentracion.entre_capas` true and `sigma_mpa` 0.
  A sharp corner without any cross-section across its two strips is a zone not calculated (D-292), with its reason.
- **A 0.5.0 safety factor can drop** in parts loaded face-on to the plate with an arm, an L, a shoulder or a slot; loaded in
  their plane, it hardly changes. A boss on the thickness (a hub) does not carry that row.
- **Fields:** `entre_capas` in `concentracion`, only in those rows; in them, `alto_mm` is how far the wide side touching
  the corner rises. None changes name or place.
- **What it still does not answer:** D-174 (1) changes with D-202; what remains, in D-203.

## What v0.18 fixes (brief 4: a whole robot; `encaja` 0.5.1, `simula` 0.2.2)

- **A screw with its head on a bought component gives a receipt.** 0.5.0 crashed (`caida`, no receipt from the command)
  if the first of `une` was a component. The shapes of a datasheet are solid, without holes. If the datasheet does not
  declare the hole the screw goes through, `datos.uniones[].sujeta` is null, with the reason in `no_sujeta`, and
  `agujero_sin_comprobar` goes to `datos.a_mirar`. What can be measured against those shapes does fail
  (`tornillo_no_sujeta`): the axis does not go through the component, nothing of it is left under the head, the head does
  not rest or the screw does not reach it.
- **The datasheet can declare that hole, and then the warning goes away for a reason:** a fixing with `rosca.tipo`
  `paso`, its `diametro_agujero_mm` and, as useful depth, what it measures from face to face. It counts if it is in line
  with the screw (0.1 mm, like a fixing; it does not matter from which side). Smaller than the screw, it does not go
  through; not smaller than the head, the head slips through: both, `tornillo_no_sujeta`. In between, with the head
  resting, `sujeta` is true. The hole used is in `datos.uniones[].agujeros_de_ficha`, and its figures, if not «medido»,
  in `ficha_sin_medir`.
- **Two measurements of the head, not one.** `metida_mm`: how far the component's material that reaches the underside of
  the head rises above it (a recess the datasheet does not draw, a connector next to the hole, or a clash). `pisa_mm`:
  how far another part of the component comes into the head from above. Both 0 if the head has its room, and null with a
  countersunk head, which is not modelled: with it, what is measured is said, and nothing about its seat fails.
- **The same for a component in the middle of `une`:** 0.5.0 gave `sujeta` true, and even «pasa», without having looked at
  its hole and without saying so. A 0.5.0 «pasa» of such an assembly is «a mirar» today, unless its datasheet declares the
  hole. **For the last one, without `fijacion`,** `sujeta` is null for the reason `largo_sin_comprobar` already gave.
- **A fixing in a part its datasheet does not draw** (a servo's output without a shape) also crashed `encaja`:
  `hueco_mm` is null and `hueco_sin_medir` says which part is missing.
- **The head is also checked against the components of its own `une`** (0.5.0 left out the whole screw, because the
  datasheet does not draw its hole): when rotating, against each part that is in another rigid group (`choque_al_girar`,
  and the clearance, like with the rest); along its assembly step (`no_se_puede_montar`); and assembled, where a head
  that is inside the shapes is left to review, and its step gets `libre` null. **The shank against that component is
  still not checked** (`alcance.no_cubre`). A 0.5.0 «encaja» with a servo that hits its own screws is `choque_al_girar`
  today.
- An assembly without any of this gets the same 0.5.0 receipt, with the new version and that line in `no_cubre`.
- **`simula` 0.2.2 no longer runs out of memory with 15 joints or more in a chain.** It listed the 3¹⁵ combinations of
  limits and zero before choosing 20 000; now it chooses them without the list. They are the same 20 000: postures,
  torques and loads file do not change by a single digit. **What is left is time:** with a single very long chain `simula`
  can run into its time limit (30 s in `ejecutores.ejemplo.json`), and then there is only `tiempo_agotado`, without any
  number: 20 joints took 8 s of CPU; 40, 59 s. Several short chains are not affected (six legs of four joints, 2 s).
- **`simula` says what «sostiene» does not:** the base is fixed to the world, so whether the assembly tips over or falls is
  not checked (`alcance.no_cubre`). The verdict does not change.
- **New cases:** `cabeza-sobre-un-componente`, `agujero-de-paso-declarado` and
  `salida-del-servo-contra-sus-tornillos`.

## What v0.19 fixes (brief 6: the head against the printed part it threads into; `encaja` 0.5.2)

- **The head of a screw is also checked against the printed part it threads into** (the last of `une`, without a nut).
  Until 0.5.1 the whole screw was left out of that pair, because its shank goes into the material on purpose: a rim of that
  part inside the head gave «encaja», and the assembly step came out free. Now a common volume above the tolerance, the same
  as with any other printed part, is `choque_montado`; along its assembly step, `no_se_puede_montar`, and also if at the
  end of the path the box of the head is still inside the part. It is a failure and not «to review»: the STEP (or the STL)
  of a printed part is its real shape, unlike the shapes of a datasheet.
- **When rotating there is nothing new to check:** a connection puts the screw and the part it threads into in the same
  rigid group, so no joint moves one with respect to the other.
- **The shank against that part is still not checked,** and `alcance.no_cubre` now says so: neither whether it clashes nor
  whether it has left the part at the end of its step. How much thread and which pilot hole it needs is for `aguanta`.
- A countersunk head is still not modelled (`cabeza_sin_modelar`), and a head that touches the part at 0 mm, on its face or
  in a recess of its own diameter, does not clash. With the part in STL, a recess with 0.01 mm of clearance or less cannot be
  decided (`volumen_sin_decidir`), as with the other parts.
- An assembly without any of this gets the same 0.5.1 receipt, with the new version and that line in `no_cubre`.
- **New case:** `cabeza-contra-la-pieza-donde-rosca`.

## What v0.20 adds (brief 5: the receipt of a whole robot fits; `aguanta` 0.7.0)

- **One row per connection.** `datos.uniones` carried one row per screw, case and mode: 600 with 3 servos, 1,600 with 5
  (92 % of the 1 MiB a worker's receipt may take) and 7.6 MB with 15, which ended in `caida` with the calculation lost. Now
  each connection brings its worst row (the lowest `coeficiente`; if equal, the first) and `filas`, how many it has. The
  verdict, the code and the message come from all of them, as before.
- **What has no number is said too.** A screw that threads into a component has no `coeficiente` in `arrancamiento`, so the
  worst row of its connection is usually another one. If any row has something to withstand and no number, the connection
  says how many in `sin_calcular`, and over MCP it is not among the ones that are only counted. `rosca_sin_dato` (to review)
  gives the pull that thread has to take, the largest of all the cases, and in which one: `axil_n`, `caso` and its text.
- **All the rows, in a file.** `datos.todas_las_filas`: path (`salida/filas.json`) and fingerprint of a file with the
  receipt's lists whole: `uniones`, `secciones`, `casos`, `a_mirar` and `zonas_sin_calcular`.
- **If it still does not fit,** `secciones` brings only the worst of each part (with `filas`) and `casos` goes without
  `cortes`; a receipt that fits does not change in that. And if not even so, `recibo_demasiado_grande` (`no_evaluable`) says so,
  with what came out and where it is: the lists go empty in the receipt and the file has them.
- **Old receipts** (up to 0.6.0) have no `filas` or `todas_las_filas`: all their rows are in `datos.uniones`.
- **No new case in the table:** `recibo_demasiado_grande` needs a robot of some 60 servos (64, with the lists of a measured
  one of 15 and every joint in the posture of every case). It is tested with the limit lowered
  (`trabajadores/pruebas/aguanta/test_recibo_grande.py`). That receipt, without lists, is not measured again: with
  thousands of parts it would not fit either, and it would end in `caida`.

## Rules

- Adding an optional field does not change the format number. Removing, renaming or changing the meaning does.
- A schema change brings, in the same change, its case in the table and, if there are saved receipts, how the old ones
  are read.
- No adapter adds or removes fields of the receipt. MCP shows the short receipt (D-098), which is another format, says
  what it is missing and is not valid as a receipt; the full one does not change.
- A code is not reused with another meaning; one that is retired is marked `retirado`, not deleted.
