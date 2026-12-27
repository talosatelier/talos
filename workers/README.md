# Workers

Python package `talos_trabajadores`: the calculation the core launches as a separate process (D-005). Python 3.10, the
CI's (`ubuntu-22.04`). Dependencies: numpy, shapely, scipy, trimesh, and networkx and rtree (trimesh uses them when
cutting the mesh into layers), cadquery (with OCP, the Python OCCT: ≈ 1.1 GB) which only `measure`, `fits`, `simulate` and
`prints` import when a part arrives in STEP, mujoco 3.17.0 (≈ 71 MB, since C4) which only `simulate` and `export`
import, and scikit-fem 12.0.2 (≈ 1 MB, since G1) which only `generate` imports; matplotlib only with the `figuras` extra,
and usd-core only with the `usd` one (*Export*, below).

## Environment

```
workers/probar.sh
```

It sets it up on its own the first time (and every time `requirements.lock` or `requirements-pruebas.lock` changes) in
`.venv/` at the repo root; if it is already up to date, it does not use the network. By hand, the same:

```
uv venv --python 3.10 .venv
uv venv --allow-existing --python "$(.venv/bin/python -c 'import platform; print(platform.python_version())')" .venv
uv pip sync --python .venv/bin/python workers/requirements.lock workers/requirements-pruebas.lock
uv pip install --python .venv/bin/python --no-deps -e workers
```

The second line asks for the whole version (3.10.x): with `3.10`, a Python downloaded by uv comes through a linked
folder that the agent's sandbox does not mount (D-279). Without `uv`, `probar.sh` uses `python3.10 -m venv` and `pip`
(it is the CI's path). `requirements-pruebas.lock` is what the tests need and the package does not: `jsonschema` (and
its dependencies, with the versions in `contracts/pruebas/requisitos.txt`), to validate each `prints` receipt
against `contracts/`, and `usd-core`, so that the tests write and read real USD.

`requirements.lock` are the exact versions for Python 3.10. It is rebuilt with
`uv pip compile workers/pyproject.toml --python-version 3.10 -o workers/requirements.lock`.

`manifold3d` (since brief F2b, D-075; Apache-2.0) gives the common volume, the minimum distance and the cuts between
meshes for `fits` when a part arrives in STL (`talos_trabajadores/encaja/malla.py`). Only that command imports it, and
only if there is a mesh: an assembly of STEPs only does not load it. `measure` reads and measures an STL without it
(numpy).

`generate` also needs gmsh, which is GPL and goes as a separate program (D-006), in its own environment:

```
workers/montar_gmsh.sh
```

It leaves in `.gmsh/` (105 MB; ignored by git) the version in `requirements-gmsh.lock` and checks that it starts.
`generate` uses that one, or the one `TALOS_GMSH=<path>` says, or the one on the PATH. Without it, `options` says so
and the rest of TALOS does not change.

`correr.py` starts a worker from the installed copy (named by the `executors.json` that `talos setup` generates) and
answers `talos doctor` about which commands load. When `requirements.lock` changes, `install/fijar_entorno.py` has
to be run.

## Tests

`workers/probar.sh` runs `workers/pruebas/` and `test_parts/pruebas/` with that environment and exits with 0 if
everything passes. The tests of machining go by files, up to four at once, if there are cores and free memory for them;
`--only-machining` runs only those, `--only-electronics` those of electronics, which go the same way, and `--without-apart` all the others (the CI has a job for each).

Those in `test_parts/pruebas/test_proyecto_neutro.py` and the `test_bambu_real.py` files in `workers/pruebas/`
(laminado, gcode_fino, puerta and prints) launch Bambu Studio and only run with the AppImage's path in the variable:

```
BAMBU_APPIMAGE=<path of the AppImage> workers/probar.sh
```

Without it they are skipped with the reason «falta la variable BAMBU_APPIMAGE…» (the BAMBU_APPIMAGE variable is
missing), and the script ends with a summary (total tests, how many ran, how many were skipped) and, if any did not run
for that reason, the line
`WARNING: N tests did not run: BAMBU_APPIMAGE is missing`; the exit code does not change because of it. The same with
those that launch the worker through the core without the `talos` binary («falta el binario talos…»), with those that
need gmsh without it (`montar_gmsh.sh`) and with the expected failures. Bambu Studio is launched
isolated (HOME, XDG_*, TMPDIR and `--datadir` in a temporary folder, without DISPLAY): it does not read or write the
user's configuration.

The `gcode_fino` tests that cut the mesh into layers also need `networkx` and `rtree` (trimesh uses them in
`Path2D.polygons_full`); they are in `pyproject.toml` and in `requirements.lock`, and if they are missing they are
skipped with the reason «faltan networkx, rtree…».

The rest of `workers/pruebas/laminado/` does not need Bambu Studio: it uses a minimal 3MF project made in the test
itself and fake slicers (bash scripts that imitate Bambu Studio: one that leaves a 3MF with G-code, one that fails, one
that leaves no G-code, one that is slow and ignores SIGTERM).

## Slicing (`talos_trabajadores.laminado`)

Slices a Bambu Studio 3MF project with ITS settings (printer, process, filament, plate), with `key=value` changes and
with STL parts put in as parts of its only object, where that object was; and compares the requested settings with the
G-code's `; key = value` header. Bambu Studio is a separate executable (D-006): its path arrives by argument or through
`BAMBU_APPIMAGE`; with neither, `LaminadorNoDisponible`. It runs with an environment made from scratch (of the caller's,
only PATH, LANG, LC_* and TZ: no DISPLAY, session bus, SSH agent or keys) and with HOME, XDG_* (also XDG_RUNTIME_DIR),
TMPDIR and `--datadir` in new folders for each call inside the working folder, which are deleted at the end; if it runs
over time or SIGINT/SIGTERM arrives, its process group is killed. Killed by a signal (code < 0) or out of disk space:
`LaminadorCaido` (a transient `LaminadoFallido`). The parts are put where the project's object is, only translated: if
any transformation of the project (the `transform` of the `<item>` and `<component>` of `3D/*.model`, the `matrix` of
the objects and parts of `model_settings.config`; that of `<assemble>` is not sliced) is not a pure translation (object
scaled, rotated or mirrored), `ProyectoNoAdmitido` before slicing; if they are not 12 (or 16) numbers,
`ProyectoInvalido`.

| Module | What it does |
|---|---|
| `laminar.py` | `laminar_proyecto(proyecto, destino, trabajo, cambios, piezas, *, appimage, tiempo_max, sin_perfil_capas)` |
| `bambu.py` | Program path, isolated folders per call, running with a group mark, `limpiar_restos`, warnings |
| `proyecto.py` | Settings of the project and of its object, changes, placement of the parts, copy with the parts |
| `ajustes.py` | `gcode_header`, `comparar_ajustes` and their tables of reasons |
| `resultado.py` | Time, grams, layers and slicer version from the sliced 3MF; grams by category (part, support, brim, tower and `custom`, the start purge) that add up to the header's weight (`grams_match`), and filament density and diameter |
| `errores.py` | `ProyectoInvalido` (`ProyectoNoAdmitido`, `PiezaNoExiste`, `FormatoNoAdmitido`), `CambioInvalido` (`AjusteDesconocido`), `PiezaNoCabe`, `LaminadorNoDisponible`, `LaminadoFallido`; all inherit from `ErrorLaminado` |
| `orden.py` | The terminal command |

Command:

```
python -m talos_trabajadores.laminado --project X.3mf [--part a.stl …] [--set key=valor …] --output DIR
    [--json] [--appimage PATH] [--max-time S] [--without-layer-profile]
```

It leaves in `DIR` the sliced 3MF, `result.json` (written to a temporary file and renamed), `logs/` with Bambu
Studio's output, `slice.log` and the `result.json` Bambu Studio itself writes; whatever was already in `DIR` is not
touched. The result's paths are relative to `DIR` if they fall inside and, if not, just the file name. Code: 0 = sliced
and settings kept (a key «sin causa», without a cause, is reported on stderr without changing the code); 1 = some
setting of the project did not reach the G-code; 2 = not evaluable (bad input, no slicer, the slicer failed or ran over
time, interrupted). `error` in the result carries the name of the exception (or `Interrumpido`).

## G-code analysis (`talos_trabajadores.gcode_fino`)

RAW analysis of the G-code of a sliced 3MF, layer by layer, against the CAD (it comes from gcode_fino 2.5.0: same checks,
thresholds and methods). Six checks, each `passes | fails | not_evaluated`: `walls` (complete perimeters in the thin
zones), `gaps` (CAD gaps < min_gap and how much the beads cover them), `detail` (CAD contour without plastic),
`detail_z` (CAD thinner than the layer without plastic), `excess` (plastic outside the CAD) and `widths` (lines < half a
nozzle). All the normal parts of the 3MF are checked: those that match an STL, against it; the others, against their own
mesh. A part that matches an STL and on the bed measures something other than it (its transformation scales or rotates
it): not evaluable. The levels (fails / to review), the accepted findings and the bounded summary belong to the gate,
which will go on top.

| Module | What it does |
|---|---|
| `analisis.py` | `analizar(ruta_3mf, stls, umbrales_op, capas, procesos, solo_colocar, solo_stl, relleno_cuenta, proceso, base)` → receipt |
| `lectura.py` | Sliced 3MF, `; key = value` header, layers, `; FEATURE:` labels, segments with extrusion, plate objects |
| `mallas.py` | Parts of the 3MF on the bed and placement of each STL on them (identical copies, another tessellation, another version) |
| `geometria.py`, `capa.py` | Cuts per layer, medial axis, beads of the layer and receipt of a finding |
| `paredes.py`, `huecos.py`, `detalle.py`, `sobra.py`, `anchos.py` | The checks (`detalle.py` also carries `detail_z` and the coverage) |
| `tapas.py` | Top/bottom skins and infill in the G-code against the mesh (C7): top and bottom faces without a solid layer, empty layers inside (`res["skins"]`; it is not one of the six: the gate does not grade it, `prints` uses it) |
| `umbrales.py`, `proceso.py` | Thresholds with their source and named rules (`process.json`: load, validate, command options) |
| `huella.py` | Fingerprint in three parts: geometry, deciding rules and slicing settings |
| `texto.py`, `orden.py` | Text output and the terminal command |
| `mutaciones.py` | Changing the G-code of a sliced 3MF (delete, weld, narrow), for the tests |

Command:

```
python -m talos_trabajadores.gcode_fino --3mf LAMINADO.3mf [--stl PIEZA.stl …] [--only-stl] [--json] [--output DIR]
    [--base DIR] [--layers A-B] [--processes N] [--infill-counts] [--min-lines N] [--min-gap MM] …
python -m talos_trabajadores.gcode_fino --3mf LAMINADO.3mf --extract-stl DIR
```

Receipt on stdout (text, or JSON with `--json`); with `--output`, also `DIR/fine_gcode.json` and `DIR/fine_gcode.txt`.
`version` is the package's and `comes_from` says which version of the prototype it comes from. No machine path in the
receipt: paths are relative to `--base` (by default `--output`; with neither, the current folder) if they fall inside
and, if not, just the file name; tracebacks, only with each file's name. Code: 0 = all checks looked at, no findings;
1 = there are findings; 2 = not evaluable (bad input or some check not looked at; the reason, also on stderr).

Extruder offset: Bambu Studio writes the G-code in bed coordinates minus `extruder_offset` (with the default X1 Carbon
and P1S, `0x2`: 2 mm in y). The analysis reads the key from the header, adds it to the segments before comparing them
with the CAD and leaves the value in the receipt (`thresholds.extruder_offset`, with its source). Without the key
in the header it uses zero and warns. Extruders with different offsets: not evaluable (not supported yet).

CAD outside the G-code: the CAD heights above the last layer or below the first are checked as layers without any bead
(numbered consecutively, at the height of the neighbouring layer; `layers.without_gcode`); what sticks out less than half a
layer is not seen and that is said (`layers.outside_below_resolution`). A part that no G-code layer cuts is not evaluable.
Tool caps (`umbrales.py`): the header can make the checks stricter than with the default profiles, never laxer
(resolution, elephant foot, xy compensations, min_bead_width); the capped threshold carries what the header asked for
(`requested`) and a warning. A header whose `nozzle_diameter` is not its printer's `printer_variant` (G-code sliced for
another nozzle): not evaluable.

## Gate (`talos_trabajadores.puerta`)

The «ready to print» gate on top of the raw analysis (it comes from the gate 2.5.0): it gives each finding its level
(`fails` or `to_review`) with the rule that decides it, gathers them into groups (`G-xx-…`, a feature in its place and
its layers), families (`F-xx-…`, identical groups) and zones (`Z-…`, a place on the part) with a stable identifier,
applies the accepted findings (findings accepted with a reason, which expire if the fingerprint changes: geometry,
process or slicing settings) and gives the verdict. The full receipt goes to a file (`fine_gcode.json` and
`process.json`) and on screen comes a summary of less than 8000 characters (in JSON, always valid JSON): it is the small
receipt `prints` carries.

| Module | What it does |
|---|---|
| `niveles.py` | Level of each finding and group, coverage of the beads, views with one field per magnitude |
| `grupos.py` | `enriquecer`: groups, families and zones with an identifier by position |
| `evaluacion.py` | `inspect` (analysis + levels + accepted), `evaluar` (verdict, expiry, relaxed rules), `accept` |
| `aceptados.py`, `recibo.py` | The accepted-findings file (lock + atomic write) and the full receipt on disk |
| `resumen.py` | `resumen_json` (the small receipt) and `resumen_texto`, bounded to 8000 characters |
| `consulta.py` | `query` and `salida_consulta`: findings, groups, families or zones filtered and paginated |
| `explicar.py`, `orden.py` | `explain` (checks, rules, codes, fields) and the terminal command |

```
python -m talos_trabajadores.puerta inspect --3mf LAMINADO.3mf --stl PIEZA.stl … [--output DIR] [--accepted F]
    [--process REGLAS.json] [--layers A-B] [--base DIR] [--json]
python -m talos_trabajadores.puerta summary|query RECEIPT … ; accept ID --receipt RECEIPT --reason "…" ; explain
```

Code of `inspect` and `summary`: 0 = everything was looked at and no `fails` or unaccepted relaxed rule is left (with
`to_review` findings, “PASSES WITH n TO REVIEW”); 1 = one is left; 2 = not evaluable. Looked at in part (`--layers`): 1 if there
are already failures, 2 if not; never 0. The other commands: 0 done, 2 error. A `query` page never exceeds 8000
characters: a zone that does not fit on its own (on the 12 × 10 cell plate, one of 567 groups) comes out trimmed, with
its counters and how to ask for its groups and families (`--zone Z-… --what groups`), and the page moves on.

## Does it print? (`talos_trabajadores.se_imprime`)

The command of the contract `contracts/commands/prints.json`: it slices the part with the project it is given and
checks the G-code with the gate. It joins `slicing` and `gate`; the rules stay in them.

- `se_imprime(trabajo, carpeta_base, salida, *, appimage=None, reloj=None, progreso=None)` → the `talos-receipt/1`
  receipt without `job_id`, `context` or `inputs` (the core sets them). `trabajo` is what the worker receives
  (`contracts/core/job.schema.json`): inputs with role `part` (one or several STL or STEP, parts of the same
  object), `project`, `rules` and `accepted` (optional), and parameters `overrides` (key → value) and `layers`
  ([from, to]). It does not write outside `output`: `mesh/` (the mesh of each part in STEP), `slicing/` (sliced 3MF,
  `logs/`, whole `result.json`) and `gate/` (`fine_gcode.json`, `process.json`). No machine path in the receipt.
  Every path of a file the command leaves (`data.slicing`, `data.gate` with `input.3mf`, `next_commands` and
  `changed_rules`, `data.meshes`) is relative to `context.detail_path` and starts with `output/` (0.6.0); those of
  the inputs go as the request names them (contracts/README.md says which).
- What is not part is not compared with the CAD (0.6.0, B14): `gcode_fino.lectura.capas_de_pieza` removes the raft (its
  floor = z of the raft's top layer + `raft_contact_distance`; the top layer comes from the chains of support-only layers
  whose bead height is the distance to the previous one; the floor has to match the first part layer or, if the top is a
  single one, sit a whole number of `layer_height` below it; if not, not evaluable) and the support-only layers (those
  normal support puts between the part's layers and those of a gap of the part in z), and measures the part layers in
  the CAD's coordinate system. A part layer that comes after layers that are not measures the height with which the
  G-code extrudes its part (`altos_por_capa`: the «; LAYER_HEIGHT:» inside the layer), not the distance to the previous
  part layer (C7-A: after a gap it came out with height 3.2). A gap between part layers where the CAD continues is checked
  as layers without any bead (`layers.without_gcode` with side `in_between`). Which ones it removed goes in `layers.not_part` of
  the gate's receipt. Support never counts as the part's plastic (it was already so).
- What was applied to the part (C7-A): `gcode_fino.lectura.ajustes_de_la_pieza` puts on top of the G-code header (the
  global ones) what the sliced 3MF's plate and object override; the rules, the top/bottom skins and `data.print_settings`
  (with `sources`) use it. A per-part setting or one that differs between objects is left unresolved:
  `check_not_done`, never «passes».
- Parts in mid-air (C7-A): a body that rests neither on the bed nor on another body is printed entirely on support (with
  support, Bambu Studio does not warn): `body_only_on_support`, to review, with the part.
- Top/bottom skins and infill (0.6.0, B13): `gcode_fino.tapas` checks in the G-code that each top and bottom face wider
  than the walls carries a layer with plastic over ≥ 80 % of its interior (`missing_skin`, fails), counting each bead
  with its whole width even if its centerline is outside (0.7.1, D-476), and that the interior of each layer is not
  empty (< 2 %: `empty_infill`, to review; here only the beads whose centerline enters it, because the walls overlap its
  edge), counting the sparse infill of another layer less than a nozzle diameter away (combined infill); thresholds
  measured with Bambu Studio (skin ≈ 1, no skin 0; 15 % infill ≥ 0.12, 0 % gives 0). The walls are counted in the G-code
  (`perimeters`) and take precedence over wall_loops. With 0 solid layers on top or bottom and mesh faces towards that
  side: without any surface line, `missing_skin`; with some, not checked (`no_solid_layers`). It goes in `data.skins`.
  With `layers` it is not checked.
- `data.print_settings` (0.6.0): the settings that govern mass and strength, as they were applied to the part (G-code header
  with what the object and the plate override; `se_imprime/impresion.py`): material, layer heights, widths, perimeters,
  infill, solid layers (those the slicer puts: thickness governs; how, in `derived`), supports, brim, raft,
  temperatures, orientation; `keys` says which key each field comes from, `sources` from where (header, object or
  plate), `unresolved` what is not known and `missing` what is not there.
- A part in STEP (`.step`/`.stp`) is read and turned into a mesh with the same code and the same constants as `measure`
  (`comun.solido`, tolerance 0.01 mm and 0.1 rad; cadquery is imported only then): that mesh, in
  `output/mesh/<su path>.stl` (same bytes as the one `measure` extracts from the same STEP), is the one that is sliced and
  checked, and everything that is checked of an STL (fits, rests) is checked on it. It goes in `data.meshes` (`part`,
  `path` relative to `context.detail_path`, `sha256`, `triangles`, `tolerance_mm`), with the tolerance in `thresholds`
  and in `scope`. A STEP without the ISO-10303-21 header, unreadable, without a closed solid or with several:
  `invalid_solid`. Without cadquery, no receipt (code 2).
- Codes: the contract's closed list (0.6.0), copied in `codigos.py` without the retired ones (`part_not_found`); a test
  compares it sentence by sentence. When several apply, the worst verdict wins, `rejected > fails > not_evaluable >
  to_review > passes` (a measured «does not print» decides even if something is left to check) and, within each verdict, the
  first in `codigos.PRECEDENCIA`:
  - rejected: `unsupported_format`, `invalid_solid`, `invalid_rules`, `invalid_accepted`, `invalid_project`,
    `unsupported_project`, `unknown_setting`, `invalid_override`, `invalid_layers` (they are checked in order and
    the first one stops: two never concur);
  - fails: `part_larger_than_bed`, `part_not_on_bed`, `no_layers` (they stop before checking), `failures_in_gcode`,
    `partial_with_failures`, `relaxed_rule_not_accepted`, `setting_not_applied`, `missing_skin` (after `setting_not_applied`: a
    setting that did not arrive, like vase mode, is the cause of the missing skin);
  - not_evaluable: `slicing_failed`, `slicer_warning` (before what the command could not read: it is the only one
    that talks about the part and is fixed in it or in the project), `unknown_line_type`,
    `check_not_done`, `partial_without_failures`;
  - to_review: `empty_infill`, `body_only_on_support`, `ready_with_items_to_review`, `unexplained_settings`; passes: `ready`.

  The rest is seen in `data`. All the rejections, `part_larger_than_bed` and `part_not_on_bed` (the lowest point of the parts
  is not at z = 0, with the reason in plain words: “the lowest point is at z = −2.00 mm…”) come out before launching Bambu
  Studio. `invalid_layers`: `layers` with from > to. `no_layers`: Bambu Studio says «No layers were detected» (a sheet
  thinner than a layer and a broken mesh give the same); `slicing_failed` is left for anything else that does not
  finish. With `layers` the receipt is always partial, even if the range covers the whole G-code.
- `overrides` does not touch the project's printer: the keys in `slicing.project.CLAVES_DE_MAQUINA` (`nozzle_diameter`,
  `printable_area`, `printable_height`, `extruder_offset`, `bed_exclude_area`, `extruder_printable_area`,
  `extruder_printable_height`, `printer_model`, `printer_variant`, `printer_settings_id`, `nozzle_type`,
  `nozzle_volume_type`) give `invalid_override` before slicing. (The slicing command, `--set`, does change them.)
- A Bambu Studio slicing warning («found … slicing warnings»: overhang or part in mid-air without support, from the
  closed list `slicing.bambu.AVISOS_VOLADIZO`, or one the command does not know) gives `slicer_warning`, with the
  text of each warning; never passes or to_review: the command does not check overhangs.
- In `data.slicing`, `differences`, `unexplained` and `warnings` carry at most 50 elements and how many there are
  (`n_differences`…); whole in `slicing/result.json`.
- `data` = `{slicing, gate}`: from the slicing, its result with `settings.differences` and `unexplained` whole (the
  explained ones, counted by reason) or, if it did not slice, `{error, reason, log}` or null; from the gate, its small
  receipt (`resumen_json`), with the full receipt's paths relative to `output`.
- `thresholds`: those of the analysis and the process rules that are not already one of them, with their source translated
  to the schema's enumeration (`recibo.py`; the source text, in `origin_detail`), plus the project's bed. The command
  does not accept thresholds in the request (the rules go in their `rules` file): if they arrive, `invalid_rules`,
  and they come back as they are in the receipt.
- Without a contract code and without a receipt: a request that does not have the command's shape (unknown role or
  parameter, `layers` that are not two integers ≥ 0, a copy whose fingerprint is not the recorded one), an input the
  request names and that is not in the inputs folder (internal failure: through the core it does not happen, it cuts it
  earlier with `unreadable_input`, D-027), without a slicer (`BAMBU_APPIMAGE` missing) or with the slicer killed by a
  signal or out of disk space (transient).

Worker (started by the core, `core/README.md`):

```
python -m talos_trabajadores.se_imprime <request.json> <output/>
```

It writes `output/progress.jsonl` (stages validar, laminar, inspect, receipt) and `output/receipt.json` (temporary file and
rename). Code: 0 with a receipt, whatever the verdict; 2 without a receipt if the request is not valid, the copy of an
input is missing, there is no slicer or Bambu Studio died by a signal or out of disk space (one line on stderr, which is
what stays in the core's `log.txt`; the core closes the transient ones as
`crashed` and they can be retried: `slicing_failed` is left for what Bambu Studio rejects with its own code); 1 without a
receipt with a failure of ours (the traceback on stderr); with SIGTERM or SIGINT, 128 + the signal, Bambu Studio
stopped, its folders deleted and nothing halfway.

Who cleans what: each slicing deletes its folders (`.bambu_home_*`, `.bambu_tmp_*`, `.bambu_datadir_*`) and its
`.bambu_grupo_<pid>` mark when it finishes, also with SIGTERM/SIGINT, and the operation deletes the copy
`sliced__input.3mf`. If the worker is killed with SIGKILL (out of memory, or the core's `cgroup.kill`), that stays in
`output/slicing/` and the next operation on that same output removes it when it starts (`slicing.limpiar_restos`: it
kills the mark's group only if it is still that process and deletes the folders). Through the core each job has its own
output: the whole folder belongs to whoever deletes the job.

Example executors file: `workers/ejecutores.ejemplo.json`, with `prints` and `measure` (`version` = that of its
declaration in `contracts/commands/`, D-028; a test compares it). Its `argv` is `python -m …`, without paths: the core
starts the worker with cwd = `output/` and a clean environment, so `python` comes from the launcher's PATH, which has
`<repo>/.venv/bin` in front. From the request's base folder:

```
export PATH=<repo>/.venv/bin:$PATH TALOS_EXECUTORS=<repo>/workers/ejecutores.ejemplo.json
export BAMBU_APPIMAGE=<path of the AppImage>           # reaches the worker through "env"
talos submit request.json                           # → state queued and its job_id
talos status <id> --wait 30                         # → the receipt (exit 0/1/2), or 75 if there is none yet
talos prints arguments.json --until-done            # the same with the arguments of the declaration (an agent's side)
```

(`BAMBU_APPIMAGE` reaches the worker through `env`; `talos submit` gives state `queued` and the `job_id`;
`talos status … --wait 30` gives the receipt (exit 0/1/2), or 75 if there is none yet; `talos prints … --until-done`
does the same with the declaration's arguments, the agent's face.)

Over MCP (`talos-mcp`, `core/README.md`), **neither the `.venv`, nor the `talos_trabajadores` package, nor Bambu Studio
may sit inside an allowed root of the server** (D-037, D-039): the server does not start if the PATH, the executor's
program or a variable of its `env` (`BAMBU_APPIMAGE`) name something inside, and TALOS cannot look at the code the
worker imports. With this example (`python` from the repo's `.venv`) the whole repo has to stay outside the roots: the
test specimens and the case files (`test_parts/<test_part>.py --output` and `test_parts/ficheros_de_casos.py --output`) are
generated in a folder outside the repo, and `--root` points to it.

It is tested by `pruebas/se_imprime/test_ejecutor.py` with the real core (`TALOS_BIN` or `core/target/debug/talos`;
without a binary it is skipped and `probar.sh` counts it separately). On cancelling halfway through slicing, a dead FUSE
mount of the AppImage is no longer left in `jobs/<id>/output/slicing/`: the core stops in two steps (SIGTERM, 5 s
of grace and `cgroup.kill`, D-036) and unmounts whatever is left on closing. On receiving SIGTERM the worker cleans up
and exits; what it writes then is not published (D-041).

Measured on 29-11-2026 with Bambu Studio 02.08.02.61 and the neutral X1C project, the worker as a process: `hueco_0_20`
0.9 s; the 12 × 10 cell plate 16 s, with peaks of 137 MB for Bambu Studio and 171 MB for the worker (the memory cap
counts both, which coincide while slicing). `max_memory_mb` 1024 and `max_time_s` 1800 (the slicing cap) leave
margin; with a large real part they are not measured.

## Measure (`talos_trabajadores.medir`)

The command of the contract `contracts/commands/measure.json`: it measures the solid of a STEP with OCCT (CadQuery),
extracts or checks its mesh and, with the `prints` receipt of that STEP (or of a mesh of it, giving it), gives the
mass. What is common with `prints` (reading the request by roles, the stop with its code, the worker's process) is
in `talos_trabajadores.comun`.

- `medir(trabajo, carpeta_base, salida, *, progreso=None)` → the receipt without `job_id`, `context` or
  `inputs`. Inputs by role: `solid` (one), `mesh` and `print_receipt` (zero or one); parameter `mesh_tolerance_mm`
  (default 0.01 mm). It does not write outside `output`: the mesh it extracts goes to `mesh/<nombre del STEP>.stl`
  (binary, same bytes on every run); in the receipt, `output/mesh/…`, relative to `context.detail_path`.
- Checks, in order, and the first one that stops, stops: `unsupported_format` (extension `.step`/`.stp` and header
  `ISO-10303-21`), `unreadable_solid` (no `END-ISO-10303-21;` at the end, or OCCT does not read it), `several_solids`,
  `solid_not_closed` (no solid, free edges, not valid or without volume),
  `mesh_of_another_solid` (box within ± tolerance, volume within ± area × tolerance and a sample of 2000 vertices within
  ≤ tolerance of the surface), `invalid_print_receipt` (it is not a `prints` receipt published by the core, with
  slicing finished, `part_g` that add up to the total —`grams_match` not false—, the density of a single
  filament —since `prints` 0.4.1— and a single part), `print_receipt_without_mesh` (without `mesh`, the receipt's part is
  not this same STEP: it sliced another file), `print_receipt_of_another_mesh` (with `mesh`, the fingerprint of its part is
  not the mesh's), `inconsistent_mass` (`part_g` > volume
  × density × 1.05: the tolerance, ~3× what was measured with Bambu Studio on the 20 cube at 100 %, goes in
  `thresholds`). If not: `measured` (mass = the slicing's `part_g`) or, without `print_receipt`, `measured_without_mass`.
- Centre of mass and inertia (`inertia_per_mass_mm2`: tensor about the centre / volume) with uniform density. They, the volume
  and the area come from `comun/mass_properties.py`, the only place that computes them, also for `fits`, `simulate` and
  `export`. OCCT gives them if every face is a plane, a cylinder, a cone, a sphere or a torus and every edge a line, a circle or
  an ellipse. With any other face or edge it can be wrong (0.9 % seen; 2.9 % when asked for a precision of 1e-6), so those faces
  are integrated there (D-387). It is slower: from 0.02 to 0.2 s in simple shapes, 1 to 3 s in
  real parts of 200 to 700 faces and 2 s on a surface of 40 × 40 spans [A].
- Without a code and without a receipt: a request that does not have the command's shape (also thresholds in the
  request) and missing cadquery (code 2 and one line on stderr). cadquery is imported with a temporary font cache
  (ezdxf's): the worker does not write in HOME.

```
python -m talos_trabajadores.medir <request.json> <output/>
```

Measured on 29-11-2026, the 20 cube as a process: 1.35 s (almost all of it importing OCP and cadquery) and 550 MB of
peak memory.

## Fits (`talos_trabajadores.encaja`)

The command of the contract `contracts/commands/fits.json`: it checks with OCCT that an assembly (`talos-assembly/1`)
fits. What is common (the request by roles, the stop with its code, the process, reading a STEP, the datasheet) is in
`talos_trabajadores.comun`.

- `encaja(trabajo, carpeta_base, salida, *, progreso=None)` → the receipt without `job_id`, `context` or
  `inputs`. Inputs by role: `assembly` (one), `solid` (one or more: the parts' STEPs) and `datasheet` (zero or more);
  parameter `step_deg` (default, each joint's own: the largest, in tenths of a degree between 0.5° and 5°, with which
  the tip of what rotates travels ≤ 1 mm between two checked angles). It writes nothing in `output`: everything goes in
  the receipt.
- They stop before measuring, in this order: `invalid_assembly` (the shape, validated by hand like the schema, and what
  the schema does not check: unique identifiers, references that exist, the actuator is a component, parent ≠ child,
  non-null vectors, limits that contain zero and do not exceed ±360°, designation «M2x8», head `socket_head`, `button_head`
  or `countersunk`, the fixing is in the datasheet where it threads, each
  joint separates a moving group from a fixed one, the joint's axis is its actuator's), `reference_without_input`,
  `invalid_datasheet`, `unreadable_solid` (a part's STEP is not a closed solid) and `incomplete_datasheet` (position, useful
  depth, free length or thread designation of a used fixing, or the point of the actuator's axis, without a value).
- Then everything is measured and one code wins (`codigos.PRECEDENCIA`: clash assembled > misaligned screw > screw that
  does not hold > screw that does not fit > clash on rotating > short clearance > cannot be assembled > undeclared
  assembly > to review), with everything measured in `data`: clashes in the assembled position; each screw (shank of
  nominal Ø, assumed head of Ø 2·d and height 0.8·d, 1·d for the cylindrical one; the countersunk one is not modelled)
  through a hole of each part it
  crosses (16 rays around the axis: the axis surrounded by the part's material, or an open slot with material on the two
  opposite sides, which is left to review), with the head that does not slip through the
  hole and rests on the first part (≤ 0.05 mm), within ≤ 0.1 mm of its fixing's line (a bought component it presses or
  crosses counts as held only if its datasheet declares the hole, a fixing with a `through` thread in line with the screw,
  larger than it and smaller than the head; without it, to review; and a failure if it is measured that the head does not
  rest, nothing of the component is left under it, the axis does not go through it or the screw does not reach it); its
  length: with a fixing, what
  goes into the component between its free length and free length + useful depth; with a nut, the thickness crossed plus
  the assumed nut (0.8·d); in plastic, metal or insert, the tip past the entry face of the part where it threads (if it
  sticks out the other
  side, it is left to review); and the metric size
  the datasheet's thread names («M2 self-tapping» → M2; «M2/M2.5», either; a `through` thread requires a nut);
  each joint swept from one limit to the other (the child's group, with the actuator's output and bearing) with the
  clearance to what does not rotate; a screw's head is also checked against the components of its own `joins` (its shank is
  not: the datasheet does not draw the hole) and, assembled and along its step, against the printed part it threads into
  (its shank is not: it goes into the material on purpose); each declared clearance, assembled and in the sweep; the assembly travelled
  backwards in 0.5 mm segments with the clearance of what is moved in each segment and, at the end of each path, the box
  of what is moved against the shape of what stays in place (what does not go into any step, except the base, goes in
  `data.not_in_assembly_steps`). A common volume > 0.01 mm³ is a clash (faces that touch give 0). To review: datasheet values
  used unmeasured (one per component), datasheet thread without a metric size, length not checked, countersunk head, the
  hole of a bought component its datasheet does not declare, open slot, tip that sticks out, bodies without a connection, pairs of different groups less than 0.2 mm apart without
  a declared clearance
  (assembled or on rotating), common volume between 1e-6 and 0.01 mm³, assembly steps less than 0.2 mm apart and a sweep
  with more than 1 mm of arc between angles.
- Without a code and without a receipt: a request that does not have the command's shape (also thresholds in the
  request) and missing cadquery (code 2 and one line on stderr).

```
python -m talos_trabajadores.encaja <request.json> <output/>
```

Measured on 29-11-2026, the minimal knee of the tests (`pruebas/encaja/`: the example assembly with the XL330
datasheet, 37 angles and 4 steps) as a process: 5.4 s and 552 MB of peak memory. Of the operation's 5.3 s, 3.2 s are the
clearance distance at each angle of the sweep and 1.2 s importing OCP and cadquery. `max_memory_mb` 2560 and
`max_time_s` 30 in `ejecutores.ejemplo.json` (~5× what was measured) until C3b. Measured on 30-11-2026 with the knee
of `test_parts/_rodilla.py` (two real parts, 12 screws, 37 angles and 5 steps): up to 10.3 s per case as a process
(`context.seconds` of the table through the terminal and MCP) and 557 MB of peak memory (with the specimen generated
in the same process); `max_time_s` goes to 60 (~5×). Measured on 30-11-2026 with `fits` 0.2.0 (C3-A: clearance at
each step and at each angle, 151 angles of 1.2°): the default knee, 21.1 s through the terminal (19.5 s in the
process); with 140 lightening holes (184 faces), 65.4 s. OCCT's distances go with the minimum only and in several
threads (without that, 63 s the default one). `max_time_s` goes to 300 (~5× the default one is 105; the minimum the
brief asks for, 300). Measured on 30-11-2026 with C3-A3 (the same receipts, faster): the default knee, 5.0 s through the
terminal (3.5 s in the process) and 6.1 s pinned to two cores (`taskset -c 2,3`; before 37 s); with 140 holes, 10.5 s
(14.2 s on two cores). What does not need measuring is skipped with a proven bound, never with an approximation: in the
sweep, for each pair (what rotates, what is fixed), the distance does not drop between two angles by more than the
radius times the angle, and a body without material in the coaxial tube that wraps the other (its z and r measured with
OCCT, plus CERCA + 0.01 mm) does not get closer to it at any angle; the common volume is only computed if the bound or
the measured distance do not exceed 0.001 mm; in the clearance on rotating, the slabs of what rotates that lie along the
axis at the assembled measurement or more do not count, and the angle at which the middle slab is at the measurement +
1e-6 mm or more is not measured whole. The assembly is measured as before.

## Simulate (`talos_trabajadores.simula`)

The command of the contract `contracts/commands/simulate.json` (0.1.0): from the assembly to MuJoCo's MJCF, the torque each
joint asks for to hold still and the loads file (`talos-loads/1`, `contracts/loads.schema.json`) for `holds`. It
reads the assembly, the datasheets and the rigid groups along the same path as `fits` (its functions, without changing
them).

- `simula(trabajo, carpeta_base, salida, *, progreso=None)` → the receipt. Inputs by role: `assembly` (one), `solid`
  (one or more), `datasheet` (zero or more) and `measure_receipt` (one or more: `measure` receipts as the core publishes them);
  parameters `voltage_v`, `step_deg` (default 5°), `min_margin` (default 2, a proposal without a source) and, only
  for the loads file, `temperature_c`, `holding_hours` and `cycles`.
- They stop, in this order: `invalid_assembly` (also without `base` or a joint without `actuator`), `no_joints`,
  `reference_without_input`, `invalid_datasheet`, `datasheet_without_actuator` (the datasheet of a joint's actuator without an
  `actuator` block, axis or locking torque), `invalid_assembly` (the datasheet and group checks, as in `fits`, and
  joints that do not form a tree from the base), `unreadable_solid`, `invalid_measure_receipt` (it is not a `measure` receipt with
  its solid's fingerprint, or there are two of the same), `measure_receipt_of_another_solid`, `part_without_mass` (without the
  slicing's mass: nothing is estimated), `incomplete_datasheet` (mass, recommended voltage or locking torque at that voltage
  or a lower one), `model_does_not_load` and `mass_mismatch` (the model's mass against the sum, 1e-6 relative).
- Masses (`data.masses`, with `mass_status`, `center_status`, `inertia_status` and `origin`): part, from the `measure`
  receipt (grams from the slicing; centre and inertia of the solid with uniform density) brought into the assembly with
  its `placement`; component, the datasheet's `mass_g`, `center_of_mass_mm` or the volume centre of its shapes
  (assumed), inertia of its shapes (assumed), whole in the component's body; screw, `screw.mass_g` or steel
  7.85 g/cm³ over `fits`'s assumed shank and head (assumed), in the group of its connection and, for the sections, in
  the last part of its `joins`; load, point load.
- `output/model.xml`: one body per rigid group (the base fixed to the world; each joint's child with its rotation), m,
  kg, N·m and rad, position actuators with `forcerange` = ± locking torque. In each posture `mj_inverse` with zero
  velocity and acceleration gives the holding torque. The worst posture of each joint (`simula/postura.py`) is searched
  over the joints that influence it (itself, the upstream ones and the downstream ones): as a function of the angle of a
  single one, the torque is exactly a·cos θ + b·sin θ + c, so three evaluations give its exact maximum within the limits
  (with a single joint, the result; `search.method` = `closed_form`); with several, a grid of `step_deg` (limits and
  zero included; if it exceeds 20 000 postures the step is doubled, and if limits and zero alone do not fit, 20 000 of
  them with a fixed seed: `search.sample`) and coordinate ascent from the best 8
  (`grid_and_climb`). Safe bound `torque_bound_nm` = g·Σ m·(longest distance to the axis each mass can reach): if what was
  found passes the margin and the bound does not, `worst_pose_not_proven` to `data.to_review`. Locking torque: the
  row of the requested voltage (or the recommended one); between two rows, the lower of the two; above the
  highest, that one (stated in `stall_origin`); two rows with the same voltage, `invalid_datasheet`.
- Verdict with the joint with the least margin (locking / maximum torque): < 1 `not_enough_torque`, with what would fix it
  (the mass or the distance to the axis of a load, the largest factor that holds in the worst posture and the joint's
  sweep in it, rounded down to 0.1 and checked by searching the worst posture again with the load changed: if it does
  not hold, that posture goes in and it is extracted again, up to 6 times; the distance, only if the load is on the
  joint's body); < `min_margin` `low_torque_margin`; with something in `data.to_review` (worst posture not proven;
  actuator without connections to its parent or its child; datasheet value used unmeasured: locking torque, mass,
  centre; assumed mass of what moves; voltage above the maximum; MuJoCo warnings) `enough_torque_unverified`; if not,
  `enough_torque`.
- `output/loads.json`: per joint, `hold_<joint>` (sustained, the worst posture found, with the angle of all the
  joints) with all the sections and `stall_<joint>` (brief) with the section of the actuator's output: along the axis
  only the locking torque passes, in the direction in which it holds (the stop takes the weight's); it lacks the stop's
  reaction, which the assembly does not declare, and it says so. The actuator goes with its parent and its child without
  a section only if that part does not already arrive through connections (a bracket or an adapter count); if it has no
  connections on one side, `actuator_without_connections`. Each section (the connections between two bodies, through the part of
  the component where they grip) carries what the hanging side receives: the weight of what hangs, by statics. The
  `axis_moment_nm` of the child's section in `sostener` is `mj_inverse`'s torque (the tests check it, 1e-6 N·m).

```
python -m talos_trabajadores.simula <request.json> <output/>
```

Measured on 30-11-2026, the knee of `test_parts/_rodilla.py` with the synthetic slicing as a process: 1.5 s (almost all of
it importing OCP and cadquery) and 573 MB of peak memory, the same pinned to two cores (`taskset -c 2,3`: 1.46 s).
`max_memory_mb` 1536 (~2.7×: the memory is that of importing OCP, as in `measure`) and `max_time_s` 30 (~20×: it leaves
room for the CI runner, about 3 times slower).

## Withstands (`talos_trabajadores.aguanta`)

The command of the contract `contracts/commands/holds.json` (0.8.0): with the loads from `simulate`, each connection by
formula and each printed part as a beam, cut across wherever each load goes on its way to the support. The underlying
method, in D-060 to D-063; here, what C12 (D-170 to D-174), C13 (D-183, D-184 and D-196 to D-201) and C14 (D-202, D-203
and D-292 to D-294) add. It uses no network or gmsh.

- **The path of each load** (`camino.py`, `ramales.py`, D-183): a grid of points inside the solid says who is joined to
  whom. From each load point a path goes to the support; the straight segment between the support and the farthest load
  is cut as always, and what does not run along it (an arm, an elbow, the bridge of a fork) is cut perpendicular to the
  material or, at an elbow, through the smallest section that splits the part. What a section carries is what is left
  loose on splitting the part through it, not what falls to one side of its plane.
- **A single place decides what is unchecked** (`cobertura.py`): every millimetre of every path has to have a cross
  section, every change of shape one beside it and within its formula, and every bound has to reach the minimum. What
  does not, an uncalculated zone.
- **The locking torque** (`operacion._salidas_del_par`, `apoyo.py`, D-184): it goes out through the farthest load;
  through another, it is a doubt. The idler's shaft pushes whatever it takes not to move (a bent beam, by energy).

- **Between the screws** (`sections.en_tornillos`): the force and the torque of a section are shared among its screws
  (the force in equal parts; the torque, by their distance to the centre), and a station carries what belongs to those
  it has left behind. It does not look under the head: from its edge.
- **Changes of shape** (`concentracion.py`, `hueco.py`, `junto.py`): the inward edges of the mesh say where there is a
  hole, a step, a slot or a sharp corner; its radius and its height are measured by cutting the part through the
  profile's plane. The formulas, in the module's header; their range, in each one. A sharp corner is given at half a wall
  from it, 1 mm at least (D-171). A hole is measured by its whole ring (`hueco.py`, D-196): elongated or a window, by its
  equivalent ellipse; and the edge it has nearby, the holes beside it and what hangs from it raise it.
- **Layer to layer next to a corner** (`stress_concentration.between_layers`, `junto._entre_capas`, D-202): at each step, slot or
  sharp corner of a plate, the τ at half the wall's depth, with a law taken from a finite-element calculation of our own
  (L plates, shoulders and slots): the bending in the thin direction of the strip, which the wide part carries by
  twisting if the strip turns at the corner, its shear and its torsion. A separate row, with τ only; the worst governs.
  Not on a boss in the thickness. A sharp corner is checked from each of its two strips, with the cross sections to it
  (`junto._tiras`, D-292); without any, it is an uncalculated zone. If the strip carries on on the other side of the wide
  part, the wide part's torsion turns (`junto._gira`, D-294).
- **Material that runs sideways** more than 15°: the section is the one perpendicular to it (D-172,
  `ramales.trozos_rectos`).
- **Holes that are not round** (`marco.py`): the two sides each bend on their own, and the composite section falls up to
  20 times short. They are calculated as a two-sided frame and that counts as a bound: if the bound does not reach the
  minimum, no safety factor is given.
- **A hole behind an arm** (`detras.py`, D-200): where an arm joins the part with a hole right behind it, the wall
  between the two bends and no flat section sees it. A table from a plane calculation of our own gives the bound; if it
  does not reach, a zone.
- **What the receipt carries** (`operacion._que_quepa`, 0.7.0): of each connection, its worst row, how many it has and how
  many of them have something to withstand and no number (`not_calculated`); all of them, in `output/rows.json`. If it still
  goes over 1 MiB, of each part its worst section and the cases without their cuts; and if not even so,
  `result_too_large`, with the calculation published in that file.
- **The rule** (`operacion._codigo`, D-173): if something calculated does not withstand, «fails»; if not, with an
  uncalculated zone that may govern, `zone_not_calculated` (to review) and `min_safety_factor` null.

```
python -m talos_trabajadores.aguanta <request.json> <output/>
```

The parts against a finite-element calculation, in `pruebas/aguanta/test_formas.py` and `test_caminos.py`; the formulas
against their tables and against a plane calculation (and the layer-to-layer one, against a 3D one), in
`test_concentracion.py` and `test_huecos.py`.

Measured on 20-12-2026 pinned to two slow cores (`taskset -c 12,13`, the lowest of six, without counting importing OCP),
0.3.0 → 0.4.0: the sound knee, 4.5 → 4.1 s; the default one, with shell, 4.6 → 9.1 s; the two-servo leg, 1.3 → 2.4 s;
the tongue, which was not calculated before, 0.5 → 3.9 s. Peak memory, 0.6 GB. And pinned to `taskset -c 2,3` (the
lowest of three), 0.4.0 → 0.5.0: the sound knee, 1.7 → 2.3 s; the default one, 4.0 → 4.1 s; the tongue, 1.9 → 1.4 s;
with the same memory.

Measured on 22-12-2026 on robot parts that are not in the repo, also pinned to `taskset -c 2,3`, with the machine loaded
(so, CPU time), 0.6.0 → 0.7.0, one after the other and with the same numbers to the last bit: a thigh, 105 → 61 s; a leg
with 3 servos, 188 → 91 s; with 5, 217 → 89 s, and its receipt, 962 → 139 KB. A robot with 15, both at the same time,
1433 → 769 s (0.7.0 on its own, 662 s): it fits in the worker's memory (4.9 → 1.4 GB, of the 1.5) and its receipt in the
1 MiB (7.6 → 0.9 MB), but it is far from fitting in the time limit.

**The time limit is not CPU time.** The 120 s of `ejecutores.ejemplo.json` are on the clock, and with the machine busy the
same calculation takes longer. That 5-servo leg took 91 s on the clock (89 of CPU) with a load of 44, and 183 s (109 of
CPU) with a load of 62: there the core would have stopped it with `timed_out`.

## Generate (`talos_trabajadores.generar`)

Generates the simulations the desktop app shows (`simulations/`, `contracts/app/README.md` §9) with what is in the
project and without AI. Today, one: the **stresses of a part** by finite elements. It is not a core command: the desktop
app starts it, it gives no receipt or verdict and what it leaves is a «demonstration» (D-083, D-115).

```
python -I -m talos_trabajadores.generar options
python -I -m talos_trabajadores.generar make --type finite_elements --project FOLDER --assembly ID --part ID
```

`options` answers, per type, `possible` and, if not, `reason`; with `not_yet` if TALOS does not yet have anything to
calculate it with on any machine (the desktop app then says «Coming soon», and if not, the reason). `make` answers with
JSON lines: one per phase (`{"phase","done","total"}`) and at the end `{"done":{"id"}}` or
`{"failure":{"code","text"}}`. It exits with 0 done, 1 could not calculate, 2 bad request, 128 + signal if it is
stopped. It leaves `simulations/<part>_<type>/` in one go (hidden folder next to it and rename); stopped or crashed,
what was there stays the same. The calculation runs in a child process: stopping it also kills gmsh, and if it runs out
of memory that is said.

| Module | What it does |
|---|---|
| `proyecto.py` | Gathers by their fingerprints what is needed: the assembly's `simulate` receipt with everything as today, its loads and the `measure` and `prints` receipts. What is missing or stale is said, with the test that has to be run |
| `caso.py` | Sets up the part in the worst case of those `holds` checks (with its same functions): where it is held, what reaches it and what is assumed |
| `esquinas.py` | The inward sharp corners, where the stress has no fixed number, and the wall there is at each one |
| `mallador.py` | gmsh as a process: `.geo` script, tetrahedral mesh, timeouts |
| `elasticidad.py` | Quadratic tetrahedra (scikit-fem), rigid zones, solution and stresses; against a cantilever's formulas in its tests |
| `calculo.py` | Two meshes, balance of the supports, separate zones and the section that is compared with `holds` |
| `simulacion.py`, `stiffness.json` | `simulation.json` and its data; the E moduli of PLA and PETG, from the manufacturer's datasheets |
| `__main__.py`, `hijo.py` | The command and the process that calculates |

**Which number is shown large (D-118, D-151).** The maximum outside what is next to screws (the radius of their head),
loads and sharp corners (half a wall **from there**, 1 mm at least, not exceeding half the part's wall). If what was set
aside exceeds 3 times that number, it goes on top: in the title and as the first of the numbers.

**When it refuses (D-150).** The assembly's base, because the assembly has nowhere to say where it is held
(`part_not_held_anywhere`); and the part whose worst case cannot be set up: a milder one is not shown instead. Both are fixed
by adding to the assembly what the part is screwed to, with its screws (if it was the base, making that the base).

**Against `holds`.** Up to its 0.3.0, on the c9 tibia, at the section 11 mm from the axis, the worst point came out
×1.72 its formula. It was not because the arm twists: with the torsion almost removed (from 166 to 18 N·mm) the worst
point stayed at ×2.1 what the formula gives with that arm's forces (×2.0 with it), and on a single arm that twists, far
from the screws, `holds` gets it right (×0.94 to ×1.03). It was the closeness to the screws, the holes and the root of
the arm, which its beam formula did not see and the 0.4.0 one does (D-170): on the sound knee's tibia it gives 8.50 MPa
and here the maximum is 8.28. The c9 one, not repeated. `holds`'s number says how many times the beam's goes up and
why; this section's is the beam alone.

**What `holds` has not been able to calculate (D-180).** If it leaves in the part a zone that may govern
(`zones_not_calculated`, D-173), the case shown is the worst of those calculated and it says there may be a worse one,
also next to the safety factor. On the crooked-sided hole specimen, `holds` calculates 6.3 MPa in the arm and here 16
come out on the sides of the hole.

What it does not cover: a printed part is not solid or isotropic (that is declared, and how much the worst section goes
up is said); contact, bearing and threads (`holds` checks them); materials other than PLA or PETG; parts in STL
(`simulate` and `holds` ask for STEP); a part held by two paths at once (statically indeterminate: it is said and not
calculated); solid round ones (bars, balls: the mesh gives them flat sides and takes up more than 1 % less; it is said
and not calculated). With an idler, the result assumes it has no play: on the c9 tibia, without it the maximum
goes from 3.9 to 4.8 MPa and what moves, from 0.20 to 0.30 mm. The project's receipts are not cross-checked with
TALOS's (D-065).

Times on Ale's machine [A]: the tibia of the c9 knee, 27 s (57 000 tetrahedra, 2 GB); the thigh, 13 s.

## Export (`talos_trabajadores.exportar`)

Writes an assembly as a robot for a simulator, with the shapes of its parts: as MJCF (MuJoCo's format), or as USD with
physics (`--format usd`, below). Like `generate`, it is not a core command and what it leaves is a «demonstration»: no
receipt and no verdict (D-083, D-309).

From the terminal, `talos export <project> <assembly>` launches it and says in plain words what it answers
([`core/README.md`](../core/README.md), *Exporting to a simulator*). By hand:

```
python -I -m talos_trabajadores.exportar options
python -I -m talos_trabajadores.exportar make --project FOLDER --assembly ID [--format mjcf|usd] [--without-payloads]
                                               [--free-base | --trainable FILE]
env -C ~ python -I -m mujoco.viewer --mjcf=FOLDER/exported/ID_mjcf/robot.xml       # FOLDER: here, its full path
```

With `-I`, the first two run nothing of the folder they are launched from: without it, `python -m` would run what is in it. The
last one starts from the home folder because `python -m` runs what is in the current one, and so does the second Python
that the viewer's window library launches, whatever the options of the first: from the project, that would be the project's
code. The viewer saves its screenshots there, and closes if it cannot (from `/`, for example).

`options` answers in one line, per format, `possible` and, if not, `reason`; it only looks whether `usd-core` is
there, without loading it: if it is there and broken, it is `make` that says so. `make` answers and exits like
`generate`'s (what they share is in `comun/demostracion.py`) and leaves in one go `exported/<assembly>_mjcf/`, which can
be moved anywhere: `robot.xml` (m, kg, rad), `meshes/` with one STL per part, and `export.json` (`talos-export/1`),
with where it comes from, what is assumed and what it does not cover. If the path of the project has a backslash or bytes that are
not UTF-8, it is exported all the same, but MuJoCo does not open a file there: move the folder first.

**Work on a copy of the folder.** The next export takes its place. `export.json` carries the fingerprint of every file
(`files`, and `fingerprint` for its own text without that key), so if anything in the folder was changed, added or removed
the old one is not deleted: it becomes `<assembly>_mjcf_1` (or `_2`…), and the answer says so
(`{"done": {"id", "set_aside"}}`). A folder with that name that did not come from here is not touched, and nothing is
exported.

It starts from the assembly's last `simulate` receipt with everything as today. The receipt and its inputs are copied once,
each with the fingerprint in the receipt, and everything comes from that copy; just before the folder is put in place they
are looked at again, and if one has changed nothing is left. It builds the model again with `simulate`'s own functions, and
if its bytes are not the ones the receipt weighed, it stops and asks to run it again. A joint whose two limits are equal
is not exported: MuJoCo reads `range="0 0"` as «no limits».

| Module | What it does |
|---|---|
| `proyecto.py` | Which receipt, and the model built again |
| `robot.py` | The robot without any format: bodies, joints, actuators, inertias, shapes. Whoever writes a format reads only this |
| `mallas.py` | The STL of each part: OCCT, 0.05 mm and 0.2 rad. MuJoCo does not read more than 200 000 triangles: a part above that gets a coarser mesh, and it is said |
| `mjcf.py` | `robot.xml` |
| `choques.py` | What touches what in MuJoCo, assembled and while each joint turns |
| `paso.py` | The time step the robot can be simulated with |
| `juez.py` | Reads `robot.xml` back from disk and compares it, before it is put in place |
| `usd.py`, `juez_usd.py` | `robot.usdc`, and who reads it back and compares it |
| `libre.py` | The same robot with nothing holding its base, for `--free-base` and `--trainable` |
| `entrenable.py`, `juez_entrenable.py` | `trainable.json`, and who reads it back and compares it |
| `exportado.py`, `__main__.py` | `export.json` and the command |
| `judge_exported.py` | Reads `export.json` back from disk, the last thing before it is put in place, and compares the numbers a simulation takes from it |

**Down is −Z.** Simulators expect it, and the assembly may have its gravity in any direction. The turn that takes one to
the other is already done in every number and every mesh, not as the base's `quat`: Isaac Sim 5.1 loses the turn of a body
fixed to the world. `export.json` says which one it was (`frame.rotation`), to go back to the assembly's axes.

**What is seen and what collides.** Each shape goes in class `visual` and, if it collides, again in class `collision`:
parts and the boxes and cylinders of the datasheets collide; screws and loads are only seen. None adds mass. MuJoCo
collides a mesh by its convex hull, which fills holes and forks: two parts that fit together would push each other. So the
pairs that touch with the joints at zero are excluded (the base and what hangs from it too: MuJoCo does not skip that
pair when the base is fixed to the world), each with its reason in `excluded`. `when_turning` lists what touches while one
joint turns, one entry per run of angles: with `excluded: false` they push each other; with `excluded: true` they were
already touching with the joints at zero, so in the simulator they go through each other. Two bodies held by a joint are
not looked at: MuJoCo does not collide them, except with the base.

**Who reads `export.json` back.** `judge_exported.py` compares, with the datasheets, the robot and what the other judges measured,
`step.s`, every number and source in `motors` and, with the base free, `base` and `hull_shortfall_mm`; in `trainable.json`, `origin`:
the version, and that its assumptions carry the fingerprint of the declaration, each load and each pair that pushes each other when it
stands. It also looks at whether the header of the USD asks for RK4 when some motor has no damping. Nobody reads back the rest: masses,
volumes, loads, `when_turning`, `warnings` and whether each sentence is true.

**What each motor does.** If its datasheet carries `actuator.dynamics` (today, the XL330-M288-T's: numbers measured and published
by Rhoban, [BAM](https://github.com/Rhoban/bam), not by TALOS), its joint gets them, and `export.json` lists them in `motors`
with their source:

| From the datasheet | In the MJCF | In the USD |
|---|---|---|
| `rotor_inertia_kgm2` | `armature` | `newton:armature`, `physxJointAxis:angular:armature` |
| `dry_friction_nm` | `frictionloss` | `newton:friction`, `physxJointAxis:angular:staticFrictionEffort` and `dynamicFrictionEffort` |
| `viscous_friction_nms_rad` + `kt_nm_a`²/`resistance_ohm` (the electric brake) | `damping` | `newton:damping` and `physxJointAxis:angular:viscousFrictionCoefficient`, per degree; `mjc:damping`, per radian |
| `error_at_max_torque_deg` | `kp` = stall torque / that angle | the drive's stiffness |

- The damping goes in the joint, never in the motor: there it counts inside the maximum torque, and with the motor flat out it
  brakes nothing (measured in MuJoCo on 23-12-2026).
- The gain is the servo's factory one (P = 400): with 0.52 N·m, 0.598 N·m/rad, ten times softer than the 5° assumed without data.
  Whoever changes P in the servo has to change it here too.
- Those numbers were measured at 7.5 V and with P from 50 to 300. At 5 V and P = 400 it is the same electrical law outside what was
  measured. They do not carry the friction that grows with the load, and with the servo switched off there is no electric brake.
- A simulator with its own motor model must not add its numbers to these.
- `simulate` uses none of them: its verdict does not depend on them.

A motor whose datasheet does not carry it goes in `robot.xml` and in `robot.usdc` as before, byte by byte: no inertia, no friction, no
damping, and all its torque at 5° of error, which is assumed. It swings around where it is told to stay: 0.84° peak to peak on a knee
lying flat, the same in MuJoCo and in Newton. Whoever simulates has to add their own `damping` in that `<joint>` of their copy. A block
with a number missing is not exported (`invalid_datasheet`).

**The time step and the integrator.** Without those data, a servo that gives all its torque at 5° of error is a very stiff spring
for links of a few grams, and nothing damps it. With MuJoCo's default 2 ms, a three-servo leg spun out of control. So `<option timestep>` is
the longest of 2, 1, 0.5, 0.2, 0.1 ms… for which the robot's highest natural frequency times the step is not above 1 (it is
in `export.json`, `step`), and `<option integrator>` is RK4, which diverges from 2.8; MuJoCo's default diverges from 2.

Measured on 22-12-2026 on five robots (the three of the tests and two real legs), let go from 2, 10, 20 and 40° away from where
the servo is told to stay, for 10 s and without contacts:

- With that step, `Euler` and `implicitfast` make some of them gain energy once the servo gives all its torque (the worst, from
  0.165 to 1.21 J), and `implicit` blows up. With RK4 the energy was never more than 4 % above what it had when let go, and
  after the 10 s, 1.1 % at most.
- It does not mean that it stops: there is no damping, and it keeps swinging.
- With the XL330's data in every motor it is no longer needed: measured the day after, five robots (one with 15 servos) gained no
  energy with RK4, `implicitfast` or `Euler`, not even at 10 ms, and at 2 ms `implicitfast` strayed 0.4° at most. RK4 is still
  written, in case one motor has data and another does not. The step also counts the damping: a large one on a light rotor would
  make RK4 diverge too.
- RK4 costs about four times more per step.
- In another program the step has to be set by hand. Newton 1.0.0 (`SolverMuJoCo`) does read the integrator from the file;
  Isaac Sim has its own (PhysX).

**The loads** (what the robot carries) go in by default, because they were in what `simulate` weighed; `export.json` says
which and how many grams. Each one is seen as a small ball, `payload.<id>` (with a number behind if that name is taken: the
assembly may repeat a load's id). `--without-payloads` leaves them out.

**The judge.** Nothing is left in the project unless MuJoCo loads it from disk and it matches `simulate`'s `model.xml` with
the turn applied (masses, centres, inertias, joints, limits, actuators, and the torque each joint asks for in 7 poses), the
datasheet of each motor (inertia, friction, damping and gain, which `model.xml` does not have) and
the CAD (each shape in its body; each mesh closed, with the box, volume and surface of its placed solid). The only thing
added to a joint, besides that, is its actuator's maximum torque. On a knee and a leg, the largest difference with `model.xml` was
9·10⁻¹⁵; 10⁻⁹ is allowed. It reads and places each STEP again by itself: that solid has to be the one `measure` weighed, and
the mesh, the one OCCT gives for it with the published tolerance and angle. The boxes and cylinders are compared by their
corners and edges, and the pairs that do not push each other, with `excluded`.

**Warnings** (`warnings`): `simulate` said «fails» (it is exported all the same), a mesh coarser than usual, a time step under
0.1 ms, and whatever MuJoCo warns about.

**In other simulators.** Measured on 22-12-2026 with a knee and a leg, not with any robot. Masses, centres, inertias, axes
and limits arrive well in all of them. In MuJoCo the file is used as it is; the others put their own gravity, −9.81 in Z.

| Simulator | What changes | What to do |
|---|---|---|
| Newton 1.0.0 (`SolverMuJoCo`) | Its collision detector uses the triangles of each mesh, not its convex hull. It drops the actuator's `forcerange` | Nothing for the torque: it obeys the joint's `actuatorfrcrange`, which the file has for that |
| Newton 1.0.0, on the CPU | `model.collide()` crashes (segmentation fault) with two meshes that can collide | Do not call it there; on the GPU it was not looked at |
| Isaac Sim 5.1 (its MJCF importer) | Stiffness and damping come in multiplied by 57.3 | Multiply both by π/180 after importing. It is not made up for in the file: it would be wrong in MuJoCo |
| Isaac Sim 5.1 (its MJCF importer) | The base comes in floating, held to the world by a separate joint: `fixed_base` is false, and it drifted up to 0.06 mm in 2 s | Take it into account when asking for a fixed base |
| Isaac Lab (package 0.47.2) | The same, and the importer leaves two articulation roots, which it refuses | Give the gains in its actuator configuration, and turn off the empty root |

What it does not cover: the friction that grows with the load, play and flexing; in a motor without `dynamics`, also its friction,
its damping, the inertia of its rotor and gears (`armature` is 0, and with a high reduction it may weigh more than the link) and its
gain, which is assumed; real contact between parts; a base that is not fixed to the world, and the ground.

### USD (`--format usd`)

It leaves `exported/<assembly>_usd/`: `robot.usdc`, with the meshes inside, and `export.json`. It is written from
`robot.py`, not converted from the MJCF; everything above holds for it too, except what is said here. If somebody changed
that folder, it is set aside as `<assembly>_usd_1`; the MJCF one is not touched.

It needs `usd-core` 26.8 (218 MB; the last one for Python 3.10), which TALOS neither bundles nor downloads
([licence](../docs/licencias-python.md)). Without it the command stops with `no_usd` and says how to put it in TALOS's
Python, or how to put it again if it is there but does not load; the MJCF does not need it. From the source code,
`probar.sh` already puts it in `.venv`; elsewhere:

```
~/.local/share/talos/…/bin/python -m pip install usd-core==26.8      # the exact path, in the message of `no_usd`
```

| In the file | How |
|---|---|
| Units | Metres, kilograms, Z up. Angles and motor stiffness in degrees (N·m per degree), as USD asks |
| Robot | One `Xform`, the default prim, with the articulation root; the base, fixed to it by a joint: move the `Xform` and the whole robot moves |
| Bodies | Siblings, without pose or scale. Mass, centre, principal inertias and their axes, always the four: what is missing, each simulator makes up |
| Joints and motors | Both limits; position motor of type `force`, without damping. What the motor does, in the joint: `NewtonJointAPI` and `PhysxJointAxisAPI:angular` (table above). `usd-core` does not know those two schemas: they are written by name |
| Shapes | `visual/` is what is seen; `choque/` what collides, not drawn (`purpose = guide`), each mesh by its convex hull |
| Pairs that do not push each other | `FilteredPairsAPI`, the same pairs as in the MJCF, twice: from body to body, and from each shape in `choque/` of one to each of the other's, the only ones Newton 1.0.0 reads |
| Gravity | In a scene next to the robot: brought into another scene by reference, the robot does not bring its own |
| Names | Only `A-Z a-z 0-9 _`; the real one, in `displayName`, is the one `export.json` uses. A shape that collides has the same name as the one that is seen, without the MJCF's `.choque` |

**USD carries neither the time step nor the integrator.** Both have to be set by hand. The step is in `export.json`
(`step`). With the XL330's data in every motor the integrator does not matter: Newton's default works. If any motor goes without data
(`export.json` says which), the step was chosen for RK4. In Newton:

```python
solver = newton.solvers.SolverMuJoCo(model, integrator="rk4")      # and step it with export.json's paso.s
```

Then it is not optional: with its default, `implicitfast`, and that same step, a leg without data let go gains energy by itself, until it blows
up. Measured on 22-12-2026 with the three-servo leg that hangs, 8 s, without contacts: the most energy it had, over what it
had when let go. «In C» is the model Newton 1.0.0 makes from the USD, integrated by MuJoCo.

| Let go from | `implicitfast`, Newton | `implicitfast`, in C | RK4, Newton | RK4, in C |
|---|---|---|---|---|
| 10° | not measured | ×4.5 | not measured | ×1.00 |
| 20° | ×21 | ×25; a joint reaches 242° | not measured | ×1.00 |
| 40° | ×17 | ×229, and NaN after 6 s | ×1.03 | ×1.03 |

The motion is chaotic: from one program to another the figure changes, not that it grows. With contacts, `implicitfast` in
Newton gives ×4.9 from 20° and ×2.0 from 40°.

PhysX (Isaac Sim's, and Isaac Lab's unless it is given Newton) has its own integrator: there the energy was not measured, and
nothing is promised.

**With the XL330's data**, on 23-12-2026, on the CPU, the two-servo leg let go from 40° for 2 s at 2 ms (nothing touches on the
way). In all of them the four numbers arrive once and as in the datasheet; in Newton, changing PhysX's names does nothing:

| Against MuJoCo with the MJCF | Mean difference | Largest |
|---|---|---|
| Newton 1.0.0, 1.6.1 and 1.9.0, their default integrator | 0.06° | 0.16° |
| Isaac Lab 3.0.0 with Newton 1.6.1, for 1 s, its gains left at `None` | 0.07° | 0.16° |
| Isaac Sim 5.1 (PhysX) | 0.40° | 1.5° |
| Isaac Sim 5.1, without the `physxJointAxis` numbers (control) | 20° | 54° |

Not run in Isaac Lab with PhysX, nor with more than two servos.

**A joint that cannot turn** (both limits equal) is not exported, as in the MJCF. Each simulator reads `[0, 0]` its own way:
Newton 1.0.0 does not start, Isaac Sim 5.1 holds the joint still, and MuJoCo lets it spin.

**Its judge.** The same robot is first written as MJCF, apart, and goes through the judge above. Then `robot.usdc` is
read back from disk with `usd-core` and compared with that robot: units, bodies, inertias rebuilt from their principal
axes, joints seen from both sides, motors with the degrees undone, shapes, pairs and gravity; and each shape also with
its placed OCCT solid (the corners of a box and the rims of a cylinder have to be on its surface: a tilted box has the
same bounding box and volume as its mirror image). The solids are the ones the judge above reads and places by itself, not
the ones whoever made the meshes says. Every vertex of every mesh has to be one that OCCT gives for that solid, and the
other way round. Each thing has a closed list of what may be written in it, so nothing may be missing, extra, switched off,
undefined, instanced, in a variant, with another value at another time, or brought from another file. Of 27 files broken
on purpose, OpenUSD's own validators notice 1; this judge, the 27.

What it does not see: the value of the colours and of the normals, and the comment at the top (tests look at them); how the
triangles of a mesh join its vertices, as long as they close, are as many as OCCT's and hold its volume within tolerance;
differences below its margins (one part in ten million in a number, 0.1 µm in a place, a millionth of a radian in a turn;
in a shape of several metres, what rounding its turn to 32 bits moves its ends, 0.5 µm at 4 m); and whether a simulator
reads a correct file in its own way: that was tried by hand.

**In the simulators.** On 22-12-2026, what the command leaves for a knee and for a three-servo leg, hanging and
standing, was opened as it is. Masses, centres, inertias, axes, limits, motors, pairs, gravity and the fixed base arrive
the same as in MuJoCo with the MJCF, and told to hold a pose the joints rest in the same place. Unlike with the MJCF,
there is nothing to correct after opening it, except the time step and, in Newton and with a motor without data, the integrator.

In those three robots every excluded pair is held by a joint, which already keeps the two apart. Pairs that only touch when
assembled were tried on that same day in Newton, on the CPU, with a 15-servo robot and with a small chain: with the filter
only from body to body they pushed each other (3 and 6.7 mm in the robot, whose jaw moved 1.1° by itself); with the one from
shape to shape too, as it is written now, nothing touches with the joints at zero. **In Isaac Sim and Isaac Lab neither those
pairs nor the filters from shape to shape have been tried**: what they opened had only the ones from body to body.

| Simulator | What to know |
|---|---|
| Newton 1.0.0 (`SolverMuJoCo`) | `integrator="rk4"`, as above, if a motor goes without data. It reads the damping only from `mjc:damping`, and only if `SolverMuJoCo.register_custom_attributes(builder)` is called before `add_usd`. It keeps 64 vertices of each convex hull: a foot whose hull has 172 lost up to 1.5 mm |
| Newton 1.0.0, its contacts | Use those of `SolverMuJoCo`, its default. `model.collide()` makes up contacts between two hulls: in the hanging leg, 17 mm deep between two parts that are 20 mm apart, and simulating with them (`use_mujoco_contacts=False`) the leg told to stay at 0 swung to 162° in half a second. With MuJoCo's, 0.7° |
| Newton 1.9.0, tried on 23-12-2026, on the CPU | It also reads the pairs from body to body. In the hanging leg its `CollisionPipeline` made up no contact: every distance within 0.02 mm of the real one. Its default integrator still gains energy (×2.4 in 4 s, let go from 20°, without contacts; with RK4, ×1.00). Nothing else was tried in it |
| Isaac Sim 5.1 (PhysX, on the CPU) | It simplifies the hulls more, to 28 vertices in that foot, but loses less: up to 0.7 mm. The swing around the target dies out little by little; in MuJoCo and Newton it does not |
| Isaac Lab (package 0.47.2) | The same as Isaac Sim. It needs no gains in its actuator configuration: it takes those of the file. Since 3.1.0 (not in 3.0.0) it brings a model of the XL330 made from BAM (`BamActuatorCfg`, in `isaaclab_assets/robots/microduck.py`), for Newton's solver. It replaces the friction, damping and gain of this file, and does not add to them: with the values as they are, without them and ten times larger, the same motion (run on 23-12-2026 in 3.0.0, on the CPU, with the copy of it that NVIDIA's Microduck tutorial carries). The rotor inertia it takes from the file, unless its `armature` is given |

**Known limit: with the base fixed, the hull of a detailed part arrives trimmed.** The USD carries the whole mesh and each
simulator simplifies its hull, as the table says, so a contact there may come up to that much late. With the base free it is
written already reduced (below).

Let go from 10° or 20° with nothing to damp them, the legs move differently in each simulator. Of newer versions,
only Newton 1.9.0 was tried, for what the table says. PhysX on the GPU was not tried. **For
MuJoCo, use the MJCF**: MuJoCo opening this USD was not tried. And like the MJCF, it is not a proof (D-309): what is seen in a simulator does not say that the part is good.

### A robot that walks or falls (`--free-base`, `--trainable`)

Both only with `--format usd`, and neither changes what comes out without them.

`--free-base` leaves `exported/<assembly>_usd_free/`: the same robot with nothing holding it. It brings no ground and no
friction: whoever simulates puts them. What is different in `robot.usdc`:

| | Base fixed | Base free |
|---|---|---|
| Base | Held to the robot's `Xform` by a fixed joint | No joint. The articulation root is the base body itself: Isaac Lab can only hold a robot still (`fix_root_link`) if its root is a body |
| Origin of each body | The assembly's, the same for all | In the joint that moves it; the base's, in its centre of mass. Isaac Lab reads «the height of the foot» or «the speed of the trunk» at the body's origin: with a shared one, that would be a point outside it |
| Place | Each body at the origin | The robot's `Xform` is put at the base's origin, and the bodies hang from there. Isaac Lab moves the robot, not its base: with the base apart, it started at 306 mm instead of 163 until the task placed it |
| What collides of each mesh | The whole mesh | The hull of up to 64 of its own vertices: the ones that reach farthest in 26 directions (the faces, edges and corners of a cube) and then, one by one, the one that sticks out most |
| `newton:contactGap` | Not written | 0 in every shape that collides, as in NVIDIA's MicroDuck |
| How soft each joint's stops are (`mjc:solreflimit`) | Not written: Newton puts its own, and nobody has measured what they do there | `[0.02, 1.0]`, MuJoCo's own. With the ones Newton puts, the joint bounces on its limit until the robot blows up |
| Time step (`step`) | For the base fixed | Also for the base free, which swings faster: up to 25 times shorter in the test leg |

`export.json` adds `base` (which body, its prim, its origin) and, per part, `hull_shortfall_mm`: how far the reduced hull falls
short of the mesh (the distance from the hull to the vertex left farthest out). In those 26 directions, which are
the assembly's (−Z among them), it falls short of nothing.

**`--trainable FILE`** is for teaching the robot to walk. It leaves `exported/<assembly>_trainable/`, with that same free
robot and `trainable.json` (`trainable_robot/1`) next to it, which is what a training task reads. TALOS does not know which body is
the trunk, which way the robot faces, which ones are the feet, or how it stands, and it does not guess: the person says so in a
JSON of the project (its path, relative to it), with the assembly's names, axes and degrees.

```json
{"format": "talos-for-training/1", "base": "torso", "forward": [1, 0, 0],
 "feet": {"left": "pie_i", "right": "pie_d"},
 "joints": [{"id": "cadera_i", "group": "left_leg", "pose_deg": 0}, {"id": "tobillo_i", "group": "left_leg", "pose_deg": 0}]}
```

Every joint of the assembly has to be in `joints`, in the order the network will move them; `group` is `left_leg`, `right_leg`, `neck`
or `other`. What is missing, extra, repeated or unknown is said, all at once, and nothing is exported (`bad_declaration`, exit code 2);
if it is not JSON, on which line. `forward` is only a direction: its length does not matter. The file is read once, and if it changes or
is deleted while the robot is being exported, nothing is left (`outdated_loads`), as with the assembly. The same as with something missing
if the left foot ends up on the right: the feet are swapped, or `forward` points backwards. Each foot is where what collides of it is, in
that pose; the point its axis is declared with does not say it, because it can be any point of that line.
And the same if, in that pose and with the trunk upright, the feet are more than 0.5 mm apart in height or something is below them.

- The robot is turned so that `forward` goes to +X; its left is +Y.
- It hangs from the declared trunk. In an assembly that stands, the base is a foot (`simulate` needs something still), so some joints end
  up the other way round: their axis is reversed, and every angle and limit means the same as in the assembly.
- `trainable.json`, in metres, kilograms and radians: mass, base (with the height of its origin when it stands), joints (prim, `actuator`: the
  name of its datasheet, limits, pose, group), feet, the voltage `simulate` took the stall torque at, and, in `origin.assumptions`, what was declared and which bodies
  would push each other in that pose. The paths are relative to the robot.

**Its judges.** `juez_usd.py` gets the robot from before it was freed, and works out by itself from the file which joints go the
other way round, that they make a tree that hangs from the base, and where each origin has to be. What collides has to be vertices
of the mesh that is seen (already compared with OCCT), closed, convex, 64 at most and no fewer if something is missing, and reach
as far as the part in those 26 directions; and every joint's stops have to be those two numbers. It makes the hull again and looks
at how deep the written faces lie in it: measured on 36 parts, it always sees a surface that sinks 0.5 µm or more, and never one
that sinks less than 0.1 µm.

`juez_entrenable.py` reads `trainable.json` and the USD from disk, and puts the robot in its pose with the frames of the USD's
joints: the left foot has to be on the left, and the lowest point of each foot on the ground, both of what collides and of what is
seen of it (a stud missing from what collides would sink). What is seen may stick out up to 0.5 mm, or 5 % of the diagonal of the
part's two short sides if that is more: a good hull of 64 vertices leaves out up to 3.7 % of a very long and round part.

What they do not see: whether what the person declared is true, whether the robot keeps its balance, or a pad lost from what
collides that is both small and picked out by none of the 26 directions. One of Ø8 × 2 mm under a leg was seen by the first judge in
40 random turns of 40, and one of Ø8 × 1 mm in 22; under a foot, the second one sees it from 1.4 mm on in a Ø20 leg.

**In Newton.** Measured on 23-12-2026, on the CPU, with Newton 1.6.1 (the one in Isaac Lab 3.0.0) and 1.9.0, a 15-servo robot
and a three-servo leg, standing and hanging:

- In 20 random poses, every body is where MuJoCo puts it with the MJCF, within 0.002 mm. Standing at `initial_height_m`, the soles
  are 0.0001 mm off the ground.
- With no ground, the centre of mass falls as in theory. Let go from 20 mm, the feet are the first thing to touch, and it sinks as much as in
  MuJoCo (5.3 mm: the default contact is that soft) and comes back up.
- Of the hull of a foot with 172 vertices, Newton loses 1.53 mm if it gets the whole mesh, and 0.12 mm if it gets the reduced one.

**In Isaac Lab 3.0.0** (its Newton, on the CPU, two robots at a time, same day), the 15-servo robot is loaded the usual way (`UsdFileCfg`), with its
joints, limits and mass; `fix_root_link` holds it still, and with the base fixed Isaac Lab refuses («Cannot fix non-rigid articulation root»).
Let go from 20 mm with the servo's published numbers (gain, damping, rotor and dry friction, which the file carries if the motor's
datasheet has them), it lands on its feet and is still standing at 5 s, with all of its weight on them; without the dry friction, it
had tipped over by 2 s. Two things to know:

- It takes for a contact whatever is within 10 mm: standing, 166; with `contactGap` 0, 16.
- **MicroDuck's task reserves 16 contacts per robot (`nconmax`), and here they are not enough**: it lands with 24, Isaac Lab drops the ones that do
  not fit, and the robot sinks to the ground. With 48 none is lost standing.

**The stops, in Isaac Lab 3.0.0** (its Newton 1.6.1, on the CPU, steps of 5 ms), with the 15-servo robot and random actions, as at the
start of a training. A joint counts as blown up when it goes over 60 rad/s:

| | 128 robots × 60 steps | 256 robots × 100 steps |
|---|---|---|
| Without `mjc:solreflimit` (Newton puts 7–8 ms and a damping of 0.25) | 40 times | 121 times |
| With it, as it is exported | 0; the fastest joint, 8.9 rad/s | 0; 9.5 rad/s |

Newton's MuJoCo solver is what reads it. What OpenUSD itself reads of the robot (`UsdPhysics`) is the same with it and without it.

**Which contacts with which integrator.** If the file's motors carry no damping, either `integrator="rk4"` with the solver's own
contacts (its default), or a robot with damping and `implicitfast`. **RK4 with Newton's contacts (`use_mujoco_contacts=False`) gains
energy when it lands**: let go from 20 mm, the 15-servo robot, without damping, bounced more than 80 mm, with 2.6 times the energy it had.

**Free and without damping, RK4 is not enough either.** That RK4 gains no energy was measured with the base fixed. In MuJoCo, on
23-12-2026, with the USD read back, at its own step, let go 20 mm above the ground, with the joints turned all the same way or
alternately (the worse of the two):

| Robot | Joints away from the setpoint | Energy, at the start → the most in 3 s |
|---|---|---|
| Four servos, none with damping | 0° and 2° | does not gain |
| the same | 5° | 95 → 99 mJ |
| the same | 10° | 134 → 691 mJ; with a step 16 times shorter, 134 → 291 mJ in 1.5 s |
| Four servos, two with damping | 5° | does not gain |
| the same | 10° | 106 → 147 mJ; floating, with no gravity or contacts, 7.5 % |
| Four servos, all with the XL330's numbers | 10° | does not gain (0.3 %); floating, nothing, with any integrator up to 10 ms |

With `implicitfast` and some motor without damping, floating, the simulation blows up. So a robot that is going to be let go needs damping
in every motor: from its datasheet, or put there by whoever simulates it. `export.json` says which of the two cases it is.

Not tried: PhysX, the GPU, a robot trained with them.

## Convert (`talos_trabajadores.convert`)

Makes a copy, with today's names, of a project made with TALOS 0.1.0-beta or earlier, whose files, fields and formats were in
Spanish. From the terminal, `talos convert <project> <new folder>` ([`core/README.md`](../core/README.md), *Projects of
before*). By hand, and also the way back:

```
python -m talos_trabajadores.convert PROJECT NEW_FOLDER [--check] [--json] [--undo]
```

It needs nothing but Python. `data.json` is the table of names, the only one there is: `names` (`{kind: {before: [[today,
[where]]]}}`, with `where` only when a name of before has several of today) and the contracts of before (`schemas`, `commands`),
which say, field by field, what is a name of TALOS and what is a word of the person. An unknown field or value stops the whole
conversion, and all of them are said at once. Not inside an export: what stays behind does not have to be understood, and an answer of
TALOS that was saved there goes over as it is, and it is said (`unknown_format`).

- **What changes:** the assembly, the datasheets, the loads, the materials, what is declared for training, the simulations, the
  arguments files (`args/`), the pages (`PROJECT.md`, `stages/`, `REPORT.md`) and the names of files and folders, with the paths
  that lead to them. The rest is copied byte by byte: whatever mentions a name of before is said, and not touched.
- **The names inside the servo's datasheet** (`servo_ids.py`: `plato_1` is now `output_1`) change in a datasheet called
  `XL330-M288-T` and in the screws of the assembly that go into a component with it. Those of any other datasheet are the person's.
- **What does not go over**, said before starting and at the end: receipts and sign-offs, because they carry the fingerprints of the
  files of before; the state folder; what was exported; the G-code gate's accepted findings; links. Of an export, only the files its
  page lists and that are still as TALOS left them: what the person put or changed there goes over, and it is said.
- **It is written** in a hidden folder next to the new one (`.talos-convert-…`), which takes its name when it is whole. If it
  fails, is stopped or the disk fills up, nothing is left. Before that change of name, every file of the copy is counted and its size
  compared, and the project has to be as it was when it was read (`not_whole`).
- **It deletes nothing that it has not just made.** After a SIGKILL its hidden folder stays; the next conversion there says so
  (`leftover`) and the person deletes it: where the copy goes is a folder of theirs (D-383).

With `--json`, one line at the end (`talos-convert/1`): `done`, `code` and `text` (null when all is well), `project`, `new_folder`, how
many `converted`, `copied`, `receipts` and `sign_offs`, and three lists of `{code, path, text}`: `left_out`, `warnings`, `problems`.
`path` is the one in the project; the warnings about a loads file (`loads`) and about a file that mentions names of before
(`names_old`) also have the one in the copy, `new_path`. If the disk of the copy does not tell capital letters apart and two names
would be one, it stops with `same_name`, with one problem for each name; `--check` does not write, so it does not see it.

## Datasheet of a component (`talos_trabajadores.comun.ficha`)

The solid of a bought component from its datasheet (`talos-datasheet/1`, `contracts/datasheet.schema.json`; the datasheets, in
`datasheets/`). `fits`, `simulate` and `holds` use it.

- `leer_ficha(camino, ruta=None)` → the datasheet, or `Parada("invalid_datasheet", path=…, reason=…)` (the code of the
  three commands) if it does not exist, is not JSON in UTF-8, is not a `talos-datasheet/1` or its shapes cannot be built
  (type and part from the list, three finite numbers per point, box with min < max, cylinder with a non-null axis and
  radius and length > 0). The package does not read the repo: it does not validate against the schema, only what this
  module uses; the tests in `contracts/` validate the whole datasheet. `path` is how it is named in the sentence;
  without it, the file name (never a machine path). It does not import OCCT.
- `solidos_de_ficha(ficha)` → `{component_part: OCCT solid}` of the parts its shapes name (`body`, `output`, `idler`), each one
  the union of its shapes, in the component's coordinate system.
- `colocar(forma, colocacion)` → a copy placed as an assembly's `placement` says: first the rotation (`axis`, `degrees`,
  right hand) about the body's origin, then the translation `position_mm`.

`pruebas/ficha/test_step_oficial.py` cross-checks the XL330 datasheet with ROBOTIS's official STEP, which does not go
into the repo (D-004): it only runs with `TALOS_REF_XL330_STEP=<path of XL,XC-330.stp>`; without it, it is skipped,
saying so. It checks the box, that no solid of the STEP sticks out of the shapes by more than 0.05 mm and that at each
fixing there is a hole of the datasheet's radius with its axis. `TALOS_DATASHEETS=<folder>` makes these tests (and those
of `contracts/`) read the datasheets from another folder.
