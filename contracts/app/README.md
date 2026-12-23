# Server ↔ page contract of the TALOS desktop app — v1 (read only)

4-12-2026. Copy of the v1 contract between the `talos-ventana` server (`core/talos-ventana/`) and the page of the
desktop app, without the paragraphs that split up the work. The schemas of each response are in this folder (at the end).

Marks: **[C]** checked today by the session with the real files · **[A]** said by an agent's inventory (outside the
repo), not repeated: check it before relying on it.

## 0. Principles

1. **The server does not interpret the `data` of a receipt or add checks** (D-012, core rule). It serves the project's
   files as they are, says whether each one is still up to date and where the mesh of each part is. Drawing is the
   page's job. Every figure on screen comes from a receipt, from the assembly or from a datasheet, never from a
   calculation of the page's own (except placing geometry).
2. **Without data, empty and said so** (never example data). Each «there is none» carries a reason with a stable code.
3. **v1 only reads.** No route writes, launches jobs or deletes. Everything that is not `GET` or `OPTIONS` → 405.
4. Plain Spanish in `text`; the technical detail of an error goes to the log (stderr), not to the response.
5. Units: millimetres and degrees. Assembly axes: right-handed. **«Up» is the opposite of the `gravity` the assembly
   declares** (in the real leg it is `[0, 1, 0]`: +Y down); if it does not declare it, +Z up. It only serves to place
   the camera: the data are not rotated. *(Corrected on 4-12: the first version said «+Z up» and nothing more.)*

## 1. Start and life of the server

```
talos-ventana --project <folder> [--state <folder>] [--origin <origen>]… [--port <n>]
```

- `--project`: base folder of the design (the paths of the receipts' inputs hang from it).
- `--state`: state folder of the core (the one with `jobs/`). Without it there is no cross-check and no `measure`
  meshes.
- `--origin`: allowed page origin (repeatable), e.g. `talos://ventana` or `http://127.0.0.1:5173`.
  With none, only requests without an `Origin` header are accepted.
- `--port`: default 0 (whatever the system gives). It listens **only on 127.0.0.1**.
- When ready it writes **one line** on standard output and nothing else there:
  `{"format":"talos-app-start/1","url":"http://127.0.0.1:<port>","key":"<64 hex>","version":"<semver>","pid":<n>}`
  The key is generated at each start with the system generator. It is not written to disk or to the log.
- **It dies with whoever launched it**: when its standard input closes, it exits with 0. (Lesson from Hermes: when the
  app was closed, its service was still alive.) With SIGTERM/SIGINT, also cleanly.
- Invalid config (a folder that does not exist, `--state` inside `--project` or the other way round, port in use) → it
  does not start: plain message on stderr and exit code 2.

## 2. Security (a local server cannot be within reach of any open website)

Every request to `/api/` goes through, in this order:

1. `Host` must be `127.0.0.1:<port>` or `localhost:<port>` → if not, 403 `host_not_allowed`.
2. If it carries `Origin`: it must be in the `--origin` list → if not, 403 `origin_not_allowed`.
3. `OPTIONS` (the browser's preflight): answered 204 with `Access-Control-Allow-Origin: <ese origen>`,
   `Access-Control-Allow-Headers: authorization`, `Access-Control-Allow-Methods: GET`, `Vary: Origin`. No key.
4. `Authorization: Bearer <key>`, compared in constant time → if missing or not matching, 401 `no_key`.
   **The key is not accepted in the address** (nor `?key=`): addresses end up in logs.
5. Responses to an allowed origin carry `Access-Control-Allow-Origin: <ese origen>` and `Vary: Origin`; never `*`.

Files: the client **never sends a path**. It asks by identifier (of assembly, of receipt, of mesh) and the server only
serves identifiers it has given itself. What it reads from disk it opens beneath `--project` or `--state`; a path
written inside a project file (`solid`, `datasheet`, `data.mesh.path`, `context.detail_path`) is untrusted data: it is
rejected if it is absolute, if it carries `..` or if, resolved with its links, it falls outside. **`context.detail_path`
is not used to open anything**: a job's folder is always `<state>/jobs/<job_id>/` with a `job_id` of 64
hexadecimal digits.

## 3. Responses

- JSON in UTF-8, `Content-Type: application/json`, with a `format` field (`talos-ventana-<thing>/1`).
- Error: HTTP status + `{"format":"talos-app-error/1","code":"…","text":"…"}`. Codes: `host_not_allowed`
  403 · `origin_not_allowed` 403 · `no_key` 401 · `not_found` 404 · `method_not_allowed` 405 ·
  `unreadable_project` 500 (the folder can no longer be read) · `internal` 500.
- `Cache-Control: no-store` on everything except the meshes.
- A fingerprint is always the sha256, in lowercase hexadecimal, of the file's bytes.

## 4. Routes

### 4.1 `GET /api/v1/health`
```json
{"format":"talos-app-health/1","version":"0.1.0",
 "project":{"name":"project","folder":"/home/…/proyecto"},
 "status":{"folder":"/home/…/estado"} ,
 "commands":[{"command":"fits","version":"0.5.2"}]}
```
`state` is `null` without `--state`. `commands`: the commands this TALOS has declared and their version today, by the
same path through which the core knows them (declarations in `contracts/commands/`); if they cannot be read, an empty
list and a warning in the log. `name` = name of the folder.

### 4.2 `GET /api/v1/project`
```json
{"format":"talos-app-project/1","name":"project","folder":"…",
 "assemblies":[{"id":"pata_colgando","path":"pata_colgando.json","name":"…","sha256":"…",
               "parts":4,"components":3,"joints":3,"connections":24}],
 "warnings":[{"code":"unreadable_json","path":"roto.json","text":"…"}]}
```
Assemblies = each `*.json` **at the root** of the project whose `format` field is `talos-assembly/1` [C: that is how it
is in `<pata>/proyecto/pata_colgando.json` (§6); at the root there are also `talos-loads/1` files, which are not
assemblies]. `id` = file name without `.json`; only `[A-Za-z0-9_-]+` is accepted (another name → warning
`invalid_name`, not listed). `name` = the assembly's `name` field. Sorted by `id`.

### 4.3 `GET /api/v1/assemblies/{id}`
```json
{"format":"talos-app-assembly/1","id":"pata_colgando","path":"pata_colgando.json","sha256":"…",
 "assembly":{ "…el JSON del fichero, tal cual…" },
 "parts":[
   {"id":"muslo",
    "solid":{"path":"parts/muslo.step","type":"step","exists":true,"sha256":"…","bytes":113756},
    "mesh":{"available":true,"id":"<sha256 de la malla>","origin":"measure","frame":"part",
             "triangles":4448,"bytes":222484,"tolerance_mm":0.01,"receipt":"<id of the measure receipt>"}},
   {"id":"otra",
    "solid":{"path":"parts/otra.step","type":"step","exists":true,"sha256":"…","bytes":1},
    "mesh":{"available":false,"reason":"not_measured","text":"This part has no up-to-date `measure` result yet: without it there is no mesh to show."}}],
 "datasheets":{"datasheets/xl330-m288-t.json":{"sha256":"…","datasheet":{ "…tal cual…" }}},
 "warnings":[]}
```
- `parts` follows the order of `assembly.parts[]`. `solid.type`: `step` | `stl` by the extension (case-insensitive);
  another → `unknown`.
- **Where a part's mesh comes from:**
  - `.stl` solid → the mesh is the file itself: `origin:"stl_solid"`, `id` = its fingerprint, `tolerance_mm:null`,
    `receipt:null`, `triangles` = the number in the binary STL header (bytes 80–83; if `84 + 50·n` is not the file
    size → `available:false`, reason `stl_not_binary`).
  - `.step` solid → the mesh `measure` wrote: among the project's receipts (§4.4), one is looked for with
    `command:"measure"` and **cross-check `published`**, with a `role:"solid"` input whose `path` is the part's and whose
    `sha256` is today's fingerprint of the solid, and with `data.mesh.generated == true`; it opens
    `<state>/jobs/<job_id>/<data.mesh.path>` [C: shape of `data.mesh` in
    `<pata>/proyecto/receipts/pata_colgando/muslo.measure.json`: `{cerrada, generated, path:"output/mesh/muslo.stl",
    sha256, tolerance_mm, triangulos}`] and serves it **only if its fingerprint is `data.mesh.sha256`**. If there are
    several, the one with the most recent `context.generated_at`. It is the only reading of `data` the server does, and it
    is to locate a file, not to judge anything.
  - Reasons for `available:false`: `solid_not_found` · `no_state_folder` (`--state` was not given) · `not_measured` (no
    up-to-date, published measure receipt) · `mesh_deleted` (the file is no longer in the state folder) ·
    `mesh_changed` (its fingerprint is not the receipt's) · `stl_not_binary` · `unknown_type` · `invalid_path`
    (the assembly's `solid` or the mesh path in the receipt is absolute, carries `..` or leaves its folder through a
    link: nothing from outside is read; added on 4-12, server question A1).
  - `frame` always `"part"`: the mesh is in the part's own coordinate system; the page places it with
    `assembly.parts[].placement`.
- `datasheets`: one entry for each distinct `datasheet` in `assembly.components[]`, by its path as written in the assembly. If
  it cannot be read: `{"error":{"code":"not_found"|"unreadable_json"|"invalid_path","text":"…"}}`.
- An assembly that does not exist or whose file is no longer a `talos-assembly/1` → 404 `not_found`.

**Placement (for the page)** [A, inventory §3; `workers/talos_trabajadores/comun/ficha.py`, function
`transformacion`: read it]: `placement = {position_mm:[x,y,z], rotation:{axis:[x,y,z], degrees}}` → **first the rotation
about the part's origin (right-handed), then the translation**. The same for `components[].placement`.
A datasheet's `shapes` (`box` with `min`/`max`; `cylinder` with `center`, `axis`, `radius`, `length`; each with its
`component_part`) are in the component's coordinate system [C: `<pata>/proyecto/datasheets/xl330-m288-t.json`]. Screws:
`connections[]` with `position_mm` (point under the head), `axis` (from the head to the tip) and `screw.designation`
(«M2x6» = metric 2, length 6) [C]. Exploded view: `assembly.assembly_steps[]` = steps `{step, moves:[ids], direction, travel_mm}` [C].

### 4.4 `GET /api/v1/receipts?assembly={id}`
```json
{"format":"talos-app-receipts/1","assembly":"pata_colgando",
 "receipts":[
   {"id":"<sha256 del fichero del recibo>","path":"receipts/pata_colgando/fits.json",
    "command":"fits","command_version":"0.4.0","version_now":"0.5.2",
    "verdict":"to_review","code":"fits_with_items_to_review","message":"…","complete":true,
    "generated_at":"2026-12-01T21:08:47.838+01:00","seconds":128.237,"job_id":"<64 hex>",
    "target":{"type":"assembly"},
    "inputs":[{"role":"assembly","path":"pata_colgando.json","sha256_in_receipt":"…","sha256_now":"…","up_to_date":true}],
    "up_to_date":true,
    "cross_check":"published",
    "does_not_cover":["…"]}],
 "missing":[{"command":"holds","target":{"type":"assembly"}},{"command":"measure","target":{"type":"part","part":"pie"}}]}
```
- **Which receipts belong to an assembly:** all the `*.json` under `<project>/receipts/` (with subfolders) whose
  `format` is `talos-receipt/1` and that, **by their inputs and not by their name or their folder**:
  - have a `role:"assembly"` input with the assembly's `path` → `target:{"type":"assembly"}`; or
  - have no `role:"assembly"` input and have a `role` `solid` or `part` input whose `path` is the `solid` of a part
    of the assembly → `target:{"type":"part","part":"<id>"}` [C: `measure` uses `role:"solid"` and `prints` uses
    `role:"part"`]. If it matches several parts, one row per part.
- `inputs[].sha256_now`: today's fingerprint of `<project>/<path>`; `null` if it does not exist or the path is not
  valid. The input's `up_to_date` = the two fingerprints equal. **The receipt's `up_to_date` = all its inputs up to date.** A
  receipt not up to date is an expired receipt: it is listed anyway (the page shows it as such).
- `version_now`: the one from §4.1 for that command, or `null`. That the version has changed does **not** touch `up_to_date`.
- `cross_check` (the project's receipts are not signed, D-065): `published` if the JSON of
  `<state>/jobs/<job_id>/receipt.json` is equal **by content** (values, not bytes: the project saves the keys
  sorted) · `different` if it exists and is not equal · `no_job` if it does not exist · `no_state_folder` without
  `--state`. It is the same rule as `scripts/informe_proyecto.py` (read it).
- `does_not_cover` = the receipt's `scope.does_not_cover`, as it is. `seconds` = `context.seconds`. `generated_at` =
  `context.generated_at`.
- Order of the list: by `command` in this fixed order `prints, measure, fits, simulate, holds, <rest alphabetically>`;
  within that, assembly before parts; parts in the assembly's order; when equal, most recent `generated_at` first.
- `missing`: of an assembly's chain (`prints` and `measure` of each part; `fits`, `simulate` and `holds` of the
  assembly), what has **no** receipt **up to date and with cross-check `published`** (§8.4). Same order.
- A `*.json` in `receipts/` that cannot be read or is not a receipt does not break the list: it is skipped (and goes to
  the log).
- An assembly that does not exist → 404.

### 4.5 `GET /api/v1/receipts/{id}`
`{"format":"talos-app-receipt/1","id":"…","path":"…","up_to_date":true,"cross_check":"published","receipt":{…el JSON entero, tal cual…}}`
`id` = fingerprint of the file, as it came out in §4.4. If that file has changed since then → 404 `not_found` (the page
asks for the list again).

### 4.6 `GET /api/v1/meshes/{id}`
The bytes of the mesh (binary STL), `Content-Type: model/stl`, `Content-Length`, `ETag: "<id>"`,
`Cache-Control: private, max-age=31536000, immutable` (the identifier is the fingerprint: it never changes).
Only identifiers given in a §4.3 response since the start. Before serving, it checks that the file still has that
fingerprint (size + date are enough if they have not changed since it was calculated); if not → 404.
It must serve without loading the whole file into memory: there are 68 MB meshes.

### 4.7 `GET /api/v1/events`
`Content-Type: text/event-stream`. The page reads it with `fetch` (not with `EventSource`, which does not send the key).
- `event: change` · `data: {"paths":["parts/muslo.step","receipts/pata_colgando/fits.json"]}`: project files
  created, changed or deleted (paths relative to the project), grouped: a single event per burst, at most 300 ms after
  the burst's last change and never more than 2 s after the first.
- `event: heartbeat` · `data: {}` every 15 s.
- The whole project is watched except hidden folders and `__pycache__`. On receiving `change`, the page asks again for
  whatever it has open. (The state folder's jobs are not watched in v1.)

## 5. What v1 does not do (do not build it)

Launching or cancelling jobs, writing properties, code, notes or photos, agents and accounts, a job's progress,
lightened meshes, poses (joints away from 0). They come in v2+ contracts with their blocks (U3–U8 of the plan).

## 6. Real data to test with (read only; they do not enter the repo: D-003, D-004)

- The D3 leg, outside the repo (here `<pata>`): project `<pata>/proyecto/`, state `<pata>/estado/`. Assembly with the
  whole chain: `pata_colgando` (11 receipts in `receipts/pata_colgando/`) [C: the 11 files exist; that their fingerprints
  are still up to date, [A]]. `receipts/historial/I1/` carries expired receipts [A].
- Heavy foot (STL meshes from Blender, without assembly or receipts), from F1, outside the repo: `output/f1b/`
  (`pie_carcasa.stl` 68 MB, 1 358 940 triangles [A]).

## 7. Clarifications of 4-12-2026 (after `DUDAS-servidor.md` and `DUDAS-pagina.md`; decided by the session, source Claude)

They count as part of the v1 contract. They do not change any route.

1. **Fields that are missing or of another type** (A2): whatever is «from the file, as it is» goes `null` if missing
   and with whatever type it has if odd. **The page cannot break because of that**: each field it uses is checked before
   using it, and a response that does not have the contract's shape is shown as «a response that cannot be understood»
   in its place (the list, the row, the viewer), never with the window blank.
2. **`.stp`** (A3): it stays literal (`unknown`, `unknown_type`) until `measure` accepts it.
3. **Receipts that can be requested** (A4): those given by §4.4 and the `mesh.receipt` given by §4.3.
4. **Cross-check** (A5): a `job_id` that is not 64 hexadecimal digits → `no_job`; a job that exists but cannot
   be read → `different`.
5. **Events** (A6): the server sends a comment on opening; **the page, every time it connects or reconnects, asks again
   for what it has open** (a change in the first ~100 ms may not be notified).
6. **Start** (A7): `--state` without `jobs/` does not start (exit code 2); a system failure on start, exit code 1.
7. **Order of the checks** (B1): `Host` → `Origin` → `OPTIONS` → key → method. A `POST` without a key gives 401.
8. **`measure` mesh** (B3): it is enough that the receipt's `solid` input is up to date and the mesh's fingerprint
   matches; the whole receipt does not need to be up to date.
9. **Results from other times** (C1, C2): §4.4 still gives all the receipts that name the assembly or its parts (also
   those in `historial/` and `pruebas/`). **It is the page that folds them**: per check and part it shows the most recent
   up-to-date result; the others, behind a single label per section, not under each row.
10. **Server log** (C3): a file in `receipts/` that is not a receipt is noted once per start, not on every request.

## 8. Clarifications after the adversarial review of the server (4-12-2026 night; decided by the session, source Claude)

They count as part of the v1 contract. They come from review U2s, outside the repo (B1, B2, I1, I2, m1–m10).

1. **Life** (B1): the server exits when its standard input closes or it receives SIGTERM or SIGINT **even if it cannot
   write to its log** (standard error closed or broken). Nothing it does depends on being able to write the log: neither
   exiting nor answering.
2. **Fingerprints** (B2): `sha256_now`, `up_to_date` and a solid's fingerprint come from the file's content. A saved
   fingerprint is only reused if, when it was calculated, the file had **gone at least 60 s untouched** (modification and
   status change dates) and since then its size, its dates and its inode have not changed; a file touched more recently
   is read again on every request. The same rule holds for §4.6. A content change that does not move the dates in a file
   touched in the last 60 s must give its §4.7 event within 2 s at most if the file weighs up to 8 MiB. **Known limit**
   (stated, not fixed): a write that changes the content without moving size or dates after that minute is not seen
   until the next date change or a restart.
3. **Meshes** (m3): the bytes that arrive are those of the requested fingerprint or the response **is cut before it
   ends** (the server checks the fingerprint of what it sends and does not send the end if it does not match). Never a
   complete response with bytes that are not those of the identifier.
4. **`missing`** (m2; changes §4.4): something in the chain stops being missing only if it has a receipt **up to date and
   with cross-check `published`**. A receipt written by hand does not fill a gap.
5. **Number cross-check** (m1, m10): the reference rule is `scripts/informe_proyecto.py`. The server never says
   `published` where that script says the receipt does not match (`0.0` and `-0.0` are different; integers of more than
   64 bits are compared exactly). It can be stricter, never laxer. The numbers in «the JSON, as it is» come out with
   their digits (a 30-digit integer is not converted to a decimal).
6. **Order of §4.2** (m7): by `id`, byte by byte (`a` before `a-b`).
7. **Events with large projects** (m4; corrected on 5-12 at 03:20 with what was measured after the second round of
   fixes): with the window open and no changes, the goal is that the server does not spend more than 5 % of a core with a
   project of up to 10 000 files (it is paid for the whole session). **What costs is the folders.** Measured with 10 000
   files: in 10 folders, 3.8–4.2 %; in 2 500 folders, 4.7–5.7 % (the 5.7 with the machine loaded); in 10 000 folders (one
   per file), **10.5–11.8 %: known limit**, it exceeds the goal. Up to 10 000 files, a file created, deleted or renamed
   (that is how the core writes) and a change in one of the 256 most recently touched give their event within **1 s**
   (measured: 0.15–0.23 s with 10 folders; 0.22–0.67 s with 2 500; 0.35–0.74 s with 10 000); an **in-place** change of a
   file that had been still for more than a minute, with the next full sweep. Between two full sweeps no more than
   1.5 s pass, whatever it costs: above 10 000 files the delay and the spend grow (measured at rest: 4 % with 10 000, 9 %
   with 50 000, 18 % with 100 000). With more than 200 000 files, or folders more than 64 deep, the excess is not watched
   and it is said once in the log. Pending, not done: system notifications (`inotify`), which do not see writes through
   `mmap`, and looking at fewer folders per cycle.
8. **Connections** (I2): a request's header has **10 s in total** from when the connection is accepted. If there is no
   slot left, the server answers **503** with the §3 error
   (`{"format":"talos-app-error/1","code":"busy","text":"…"}`) and closes (the page retries); it does not stop
   accepting. Event listeners have their own cap (8) and do not use slots of the other routes. A client that does not
   read does not hold a slot for more than 30 s.
9. **Memory** (I1): a file is read once per request even if it is named in several ways (it is recognised by device and
   inode), and what is read in a request has a total cap; what does not fit comes out as a `too_large` warning in
   its place. The server does not abort for memory with files that fit within the per-file caps.
10. **Hard links** (m8): **known limit**. A hard link inside the project to a file outside is served as a project file:
    it cannot be told apart, and only someone who can already see that file can create it.
11. **The key and the log** (m6): the log never records the key: nor encoded with `%xx`, split into two segments or as
    a method. `?key=` is detected after decoding the address.
12. **What does not fit improves nothing** (A1 of the 2nd review, 4-12 23:10; refines point 9): the cap on what is read
    per request is spent **first on what belongs to the requested assembly, from newest to oldest**; other assemblies'
    receipts do not take its room. A receipt that could not be read or cross-checked because of the cap comes out with
    cross-check **`too_large`** (never `different` or `published`), the response carries the `too_large` warning, and
    **no check whose newest receipt could not be read leaves `missing`** or is accepted with an older one. A part whose
    `measure` receipt does not fit says `no_disponible` because of `too_large`, not `not_measured`.
    There is also a **global** cap on what the server reads at once across all requests; past it, 503 `busy`.
13. **Slots** (M1 and B1 of the 2nd review; refines point 8): the slot is returned when the answer is finished; whatever
    the client keeps sending afterwards does not hold it (at most 1 s and 64 KiB of courtesy). **Known limit:** a local
    process that keeps opening all the slots leaves the page with 503 while it lasts; when it stops, it recovers on its
    own.
14. **Dates in the future** (B3): a file with a date later than the machine's time is treated as just touched only for
    60 s from when the server sees it so; after that its fingerprint is saved like any other.

## 9. Simulations (added on 4-12-2026; requested by the owner, form decided by the session, source Claude)

It is still read only: the server **shows** simulations already done (finite elements, fluids…); it does not launch
them.

### 9.1 What a simulation is for the desktop app (and what it is not)

- A folder `<project>/simulations/<id>/` with a `simulation.json` and its data files next to it. `<id>`:
  `[a-z0-9_-]{1,64}`. It is written by whoever simulates (today, a demonstration script outside the repo; tomorrow, a
  TALOS command).
- **It is not a receipt.** It carries no cross-check, does not enter `missing` or the chain of checks, and **is never green**:
  its state in the desktop app is «demonstration» (or «the part has changed» if `up_to_date` is false). Its assumptions and
  its «does not cover» are always shown next to the result. When the TALOS command with its receipt exists, the receipt
  will go through §4.4 like the others and this section will keep serving the fields.

### 9.2 `simulation.json` (format `talos-simulation/1`, schema `simulation.schema.json`)

```json
{"format":"talos-simulation/1","id":"garra_central_tensiones","type":"finite_elements",
 "title":"Stresses in the central claw","assembly":"pie_garras","part":"garra_central",
 "part_sha256":"…","generated_at":"2026-12-04T22:26:49+01:00",
 "programs":[{"name":"gmsh","version":"4.15.2","license":"GPL-2.0-or-later"}],
 "assumptions":["10 N upwards at the tip (assumption)","root fixed (assumption)","Solid, isotropic PLA, E = 3500 MPa (assumption)"],
 "does_not_cover":["A part printed in layers is neither solid nor isotropic.","…"],
 "check":{"text":"Cantilever against its formula","error_pct":0.26},
 "numbers":[{"name":"maximum von Mises","value":9.84,"unit":"MPa","note":"in the load zone; depends on the mesh"}],
 "mesh":{"frame":"part","unit":"mm","n_vertices":4280,"n_triangles":8556,
          "vertices":"vertices.f32","triangles":"triangles.u32"},
 "fields":[{"id":"von_mises","name":"von Mises stress","unit":"MPa","components":1,
            "file":"von_mises.f32","min":0.0098,"max":9.843,"scale_cap":3.5},
           {"id":"displacement","name":"Displacement","unit":"mm","components":3,
            "file":"displacement_xyz.f32","min":0.0,"max":0.0105}],
 "images":[{"file":"vista.png","title":"…"}]}
```

- `type`: `finite_elements` | `fluids` | `heat` | another text (the desktop app shows it as it is).
- `assembly` and `part`: ids from §4.2 and §4.3. `part` and `part_sha256` can be missing (a simulation of the
  assembly, or of the air around it); then `up_to_date` is `null`.
- `mesh` (optional): a surface with one value per vertex. `vertices`: `n_vertices × 3` float32; `triangles`:
  `n_triangles × 3` uint32, indices from 0; all *little-endian*. `frame: "part"` = the coordinate system of the
  part's solid (the desktop app applies the part's placement in the assembly); `"assembly"` = already placed.
- `fields` (optional, requires `mesh`): each one a float32 file with `n_vertices × components` values (`components`
  1 or 3). `min`/`max`: of the magnitude. `scale_cap` (optional): where whoever simulated proposes to cut the colour
  scale; the desktop app says so on the scale («cap 3.5; real maximum 9.8»). **Corrected in §9.8:** `min`, `max` and
  `scale_cap` are what whoever simulated **declares**; the desktop app cross-checks them with the data it downloads.
- `presentation`, `loads` and `support_points` (optional, require `mesh`): how the simulation is shown (§9.8).
- `inputs` (optional): which files it was made from, to know whether it is still up to date (§9.9).
- `images` (optional): ready-made PNGs (a simulation without a mesh to show, e.g. a fluid cut).
- The `file` values are names without `/`, inside the same folder; the project's reading rules apply (§2: nothing
  outside, not following links outwards). Caps: `n_vertices` and `n_triangles` ≤ 4 000 000; each file with the exact
  size its numbers say; PNG ≤ 16 MiB.

### 9.3 `GET /api/v1/simulations?assembly={id}` (schema `simulations.schema.json`)

```json
{"format":"talos-app-simulations/1","assembly":"pie_garras",
 "simulations":[{"id":"…","type":"…","title":"…","part":"garra_central","generated_at":"…","up_to_date":true,
   "programs":[…],"assumptions":[…],"does_not_cover":[…],"check":{…},"numbers":[…],
   "mesh":{"frame":"part","unit":"mm","n_vertices":4280,"n_triangles":8556,
            "vertices":{"id":"<sha256>","bytes":51360},"triangles":{"id":"<sha256>","bytes":102672}},
   "fields":[{"id":"von_mises","name":"…","unit":"MPa","components":1,"min":0.0098,"max":9.843,
              "scale_cap":3.5,"data":{"id":"<sha256>","bytes":17120}}],
   "images":[{"title":"…","data":{"id":"<sha256>","bytes":123456}}]}],
 "warnings":[{"code":"unreadable_simulation","path":"simulations/x/simulation.json","text":"…"}]}
```

- The simulations whose `assembly` is the requested one come out, by `id` byte by byte. What is «the JSON, as it is»
  (texts and numbers of whoever simulated) comes out untouched; the server adds `up_to_date` and the fingerprints.
- `up_to_date`: `true` if `part_sha256` is today's fingerprint of that part's solid (same fingerprint rule as §8.2);
  `false` if not; `null` if the simulation names no part.
- A simulation that does not meet §9.2 (broken JSON, a missing file, a size that does not match, a part that does not
  exist in the assembly) **does not come out** in the list and gives a `unreadable_simulation` warning with the reason in
  plain words. Never half a simulation.
- Without a `simulations/` folder: empty list, no warning. An assembly that does not exist: 404 `not_found`.

### 9.4 `GET /api/v1/data/{id}`

The bytes of a simulation's data file, by its fingerprint. Same rules as the meshes (§4.6 and §8.3):
`application/octet-stream` (or `image/png`), cacheable forever, the bytes are those of the fingerprint or the response is
cut. Only fingerprints of files named by a valid simulation of the project are served; any other: 404.

### 9.5 Events and compatibility

- `simulations/` is inside the project: its changes give the §4.7 `change` like any other file.
- A desktop app that talks to a server without these routes gets 404: **the section stays in its place, with its rows
  greyed out and the reason** (no error) **[U5c]**.

### 9.6 What the desktop app does with this

- Right column, **Simulations** section, fixed between the checks (which scroll above it) and Notes **[U5c, D-110]**: it
  is always there, with one row per type and in this order: Stresses (`finite_elements`), Fluids, Heat, Motion
  (`motion`), Vibration (`vibration`); a type the desktop app does not know goes after them. On the right, its action:
  the date if it is done, «Regenerate» in amber if `up_to_date` is `false`, «Generate», the phase with «Stop», «Retry» with
  its reason, or «cannot be done» with the reason, or «Coming soon» if TALOS does not yet know how to do it on any machine
  **[U7, D-195]**. With several parts and the row folded, the action applies to those that need it, one after another.
  The «demonstration» label does not go in the column: it goes in the open simulation (never green).
- Generating is done by a separate program that the desktop app's main process starts (D-111): the server stays read
  only and the desktop app learns of the result through the §9.5 `change`.
- On clicking a row with `mesh`: the viewer shows **that part with the field on top** (colour map per vertex), in its
  place inside the assembly, with the rest dimmed; a **scale** with name, unit, minimum, maximum and cap; choosing the
  field if there are several; with a 3-component field **whose unit is a length** (corrected in §9.8), «deformed ×N» with
  its N in view. The viewer's controls (views, section, rotate) still work. Another click, or «back», leaves the viewer as
  it was. **What is seen on opening is corrected by §9.8.**
- With only `images`: the image in the viewer's place.
- The row's drawer shows assumptions, «does not cover», numbers, check and programs with their licence.

### 9.7 Readings of this server version (detail in `DUDAS-servidor.md`, section E)

- **Limit: the triangle indices are not checked.** An out-of-range index (≥ `n_vertices`) does not stop the simulation
  from coming out: **the desktop app has to reject it** before drawing.
- What is required beyond what the example says (everything that fails gives `unreadable_simulation`): the JSON's `id` is
  the name of its folder; `type` and `title`, texts; `assumptions`, a list of texts; `does_not_cover`, a list of texts with at
  least one; `generated_at` (text), `programs` (list), `check` (object) and `numbers` (list), if present, with that
  type (if missing, they come out `null`); `part` and `part_sha256` together or neither (an explicit `null` does not
  count as «missing»); `mesh.frame` `part` requires `part` (if not, it cannot be placed); `mesh.unit` is `mm`;
  `n_vertices` and `n_triangles` from 1 to 4 000 000; in each field, `name` and `unit` texts, `min`/`max` (and
  `scale_cap` if present) numbers, distinct field ids; each image with `title` and the PNG signature; no object with a
  repeated key. Extra fields in the JSON: accepted and not served.
- The `file` values are opened under the simulation's folder: a link to another folder of the project is not valid
  either. The `simulations/<id>` folder can be a link that stays inside the project.
- The texts and numbers of whoever simulated come out with their bytes, as in the file (`1e-05`, `-0.0`, a 30-digit
  integer); `fields` and `images` with nothing to show come out `[]`, `mesh` without a mesh comes out `null`; the file
  names do not come out.
- An unreadable simulation that does not say which assembly it belongs to (broken JSON, another `format`, without
  `assembly`, a folder with an invalid name, a link that leaves) warns in the list of **all** the assemblies; one that
  says it belongs to another assembly does not warn in this one, even if it is wrong.
- §9.4: a data file is served only if a list gave it since the start, the `simulation.json` that named it still has the
  same fingerprint and so does the file. If the `simulation.json` changes, its data give 404 until the new list. Data
  fingerprints and mesh fingerprints do not cross: `/meshes/` does not serve data and `/data/` does not serve meshes.
- Cap on what is read (§8.9 and §8.12): first the requested assembly; then each `simulation.json`, by `id` byte by byte.
  Those of other assemblies are read to know whose they are, but they do not count. One of the assembly that does not
  fit in what the request has left does not come out and gives a `too_large` warning (not
  `unreadable_simulation`); the ones that fit are always the first by `id`. Past the global cap of §8.12, the whole list
  answers 503 `busy`, never halfway.
- The rest of §8 holds for the two routes the same as for their sisters (`/recibos` and `/meshes/{id}`): slots and 503
  `busy` (§8.8), the slot comes back when finished or cut (§8.13), whoever does not read the list or the data does not
  hold its slot more than 30 s (§8.8), the data are sent in chunks without loading them into memory and are cut if they
  change while being sent (§8.3), a broken log stops nothing (§8.1), its warnings go to the log once per start (§7.10)
  and the key never goes to the log (§8.11). `/datos/{id}` does not read JSON: it does not spend from the reading cap.

### 9.8 The simulation is seen «as it is» (added on 5-12-2026; requested by the owner, form by the session, source Claude)

The owner's request (5-12, with the image of the ×140 deformed shape from the finite-element demonstration in front of
them): «the simulation must be visible as it is in the viewer, on clicking its box, which will be on the right. The viewer
must show the simulation as it is, and the user must be able to interact with it». It corrects §9.6: what the viewer
shows on opening a simulation **is what whoever simulated showed**, not a version by the desktop app; the differences
with the simulation's image are defects, not options.

**What must be seen on opening** (taken from the four images of the finite-element demonstration):

1. The part **alone** on the viewer's background (without the rest of the assembly behind); a button shows it in its
   place inside the assembly, with the rest dimmed (the §9.6 behaviour).
2. **With lighting** (the shape can be read), as in the image. A «exact colour» button removes the lighting (then the
   pixel's colour is the scale's). The value under the mouse always comes from the data, not from the colour.
3. The **view** the image was made with (on the claw: from the side, from −Y), and the field and the deformation factor
   of the image (×140), with the **undeformed outline** in grey.
4. The **load** drawn: an arrow at its point, with its direction and its value («10 N»). The **support** drawn: the
   clamped zone marked (in the image, black dots).
5. The **mesh edges** (they can be removed).
6. The **scale** like the image's: name, unit, cap, real maximum.
7. At the top, the simulation's title; at the bottom, the line of **assumptions** (always in view, not only in the
   drawer).
8. And it can be **touched**: rotate, zoom, views, change field, move the deformation factor, section, value under the
   mouse. «Back» leaves the viewer as it was.

**New data in `simulation.json`** (optional; without them the desktop app opens as in §9.6 and says so: «this simulation
does not say how to show it»):

```json
"presentation": {"field":"von_mises",
                 "deformed":{"field":"displacement","factor":140,"undeformed_outline":true},
                 "view":{"from":[0,-1,0],"up":[0,0,1]},
                 "edges":true,"lights":true},
"loads": [{"type":"force","point":[97.8,0.0,0.0],"vector":[0,0,10],"unit":"N",
            "text":"10 N upwards at the tip (assumption)"}],
"support_points": [{"type":"fixed","vertices":"fixed.u8","text":"root fixed (assumption)"}]
```

- `view.from`: where it is viewed from, in the mesh's coordinate system; `up`: which axis points up.
- `loads[].point` and `vector`: in the mesh's coordinate system and unit; the desktop app sets the arrow's length.
- `support_points[].vertices`: a file of `n_vertices` bytes (0 or 1), served by fingerprint like the others (§9.4); caps and
  rules of §9.2.
- All of this is written by whoever simulates: the desktop app does not deduce loads or supports.

**How they come out in `GET /api/v1/simulations`:** `presentation` and `loads` as they are, with their bytes (also what
the server does not know); `support_points[]` as `{"type":…,"text":…,"vertices":{"id":"<sha256>","bytes":<n_vertices>}}`
(`text` `null` if it has none; other keys of a support are not served). A simulation **without** these fields comes out
as before, without these keys. Rules (if they are not met, the simulation does not come out and gives its
`unreadable_simulation` warning; never half a presentation):

- All three require `mesh` (they are drawn on it).
- `presentation`, an object. `presentation.field` (if present) and `presentation.deformed.field` name fields in
  `fields`; the deformation one has 3 components and a **length unit** (`mm`, `m`, `um` or `µm`); `factor` finite, > 0
  and ≤ 1e6. `undeformed_outline`, `edges` and `lights`, if present, true or false.
- `view`, if present, with `from` and `up`: three finite numbers each, not null and not parallel.
- `loads`, a list of at most 64; each with `type` and `unit` (texts), `point` and `vector` of three finite numbers,
  `vector` not null; `text`, if present, of at most 200 characters.
- `support_points`, a list of at most 16; each with `type` (text) and `vertices` (a §9.2 file that measures exactly
  `n_vertices` bytes and only carries 0 or 1); `text`, if present, of at most 200 characters.
- **Corrects §9.6:** «deformed» is only offered with a 3-component field whose unit is a length; the desktop app
  converts to the mesh's unit. With another unit it is not offered and the reason is given.
- **Corrects §9.2:** `min`, `max` and `scale_cap` are what whoever simulated **declares**; the desktop app cross-checks
  them with the data it downloads. If they do not match, the scale uses what was measured and says so («declared 1; in the
  data 9.8»).

Readings of this server version (detail in `DUDAS-servidor.md`, section E ter):
- «Parallel»: the sine of the angle between `from` and `up` does not exceed 1e-9 (also in opposite directions).
- A number that is not finite (`1e400`) never gets checked: the whole JSON cannot be read and the simulation gives its
  warning for that.
- The 200 characters are counted as in JSON Schema (`maxLength`: code points, not bytes).
- The length units are valid written like that, exactly (`µm` with the micro sign, U+00B5).
- The supports file is checked whole on each list, in chunks and at the same time as its fingerprint is taken: the
  fingerprint that comes out is that of the bytes checked. Through `/datos/{id}` it downloads with all the rules of the
  other data files (§9.4 and §9.7).

### 9.9 What a simulation was made from, and the ones TALOS generates (added on 19-12-2026; contract `generar-simulacion-v1`)

- `inputs` (optional) in `simulation.json`: `[{"path":"assembly.json","sha256":"…"}]`, with the path from the
  project's root and the fingerprint it was made with. **All** those that would change the result go in: the solid, the
  assembly, the loads, the datasheets, the receipts the mass and the material come from. At most 256.
- **Corrects §9.3:** with `inputs`, `up_to_date` is `true` only if the part (if it names one) **and all** the inputs are
  today's, and `false` if any changed, is missing or has an invalid path (one that leaves the project). Without
  `inputs`, as before: it only checks the part, and `null` if it names none.
- `inputs` without its shape (not a list, missing `path` or `sha256`, more than 256): `unreadable_simulation`. They are
  not served.
- A folder in `simulations/` whose name starts with a dot is one someone is writing: it neither comes out nor warns.
  Whoever simulates writes it there whole and then renames it: the desktop app never sees half a simulation.
- `loads[].type`: today only `force`. The server lets any text through, but the desktop app sets aside the whole
  simulation that carries another. A torque (N·m) is not drawn: it goes in `numbers`, with its note, and in `assumptions`.
- They are generated by `python -m talos_trabajadores.generar` (`workers/README.md`), a separate program the
  desktop app starts: the server stays read only (D-082) and what is generated is still a demonstration (D-083).

### 9.10 Exporting an assembly for the simulators (added on 22-12-2026)

It does not go through the server, which stays read only (D-082): the desktop app starts
`python -m talos_trabajadores.exportar` (`workers/README.md`, *Export*), as it does to generate. It leaves
`<project>/exported/<id>/`. It is to look at and simulate, not a check (D-083, D-309): it never comes out in green or in
the checks column.

- **What can be done** is said by the program, not by the page: `export options` →
  `{"formats": [{"format": "mjcf", "possible": true}, {"format": "usd", "possible": false, "reason": "…"}]}`. It is
  asked when the panel opens, and again the next time if something could not be done. If the program answers
  `bad_request`, it is from before that order: only MJCF is offered, and it is called without `--format`.
- **Exporting:** `export make --project … --assembly … --format mjcf|usd [--without-payloads]` → lines
  `{"phase", "done", "total"}` and, at the end, `{"done": {"id": "…"}}` or `{"failure": {"code", "text"}}`. `text` is
  shown as is, except for two codes that are solved by asking the agent for a check, `missing_loads` and `outdated_loads`:
  the page says those in its own words and language. Lines that are not JSON are ignored; a line that passes 1 MiB stops
  the program and is a failure; a program that dies without its last line is a failure, with its exit code. An id that
  starts with `-` goes attached (`--assembly=-x`), so that it is not taken for another option.
- `done.set_aside` (optional) is the name of the folder where the previous export was kept, because it was not
  as the program had left it. Like `id`, it is a folder name (letters, digits, `_` and `-`, at most 255), never a path. With another
  shape, `id` is a failure; `set_aside`, a notice without the name.
- **The page sends no paths**, only the assembly, the format and whether the loads go. The main process checks them
  against the open project and what the program can do, and adds the path. It returns the folder from the project's root.
  The page names the loads (`payloads` in the assembly's file, §4.3: `id` and `mass_g`); without any, it does not offer to
  leave them out.
- **Showing the folder** takes nothing from the page: it is always that of the last export. Its real path must still be
  inside `exported/`, and the system's file manager is asked to point at `export.json`; nothing is opened.
- From `export.json` (`talos-export/1`, at most 4 MiB) `warnings` and `does_not_cover` are read: of each one, 20 at most,
  of 600 characters, and how many more there are. `does_not_cover` is shown folded, with its count (as in D-088 and D-185). If
  either cannot be read, that is said and the export still counts.
- One at a time, and apart from generating: they can run together. It stops with «Stop», when another project is opened
  and when the app closes; it is given 5 s to clean up before it is killed. If it was already saving when «Stop» was
  pressed, it finishes and exits with 0 after its `done`: that is an export done, and it is shown as such; after changing
  project or closing, it is forgotten. Reloading the page does not stop it.

## Schemas in this folder

One per response, JSON Schema 2020-12. The `talos-ventana` tests validate each real response against them.

| Schema | Response |
|---|---|
| `start.schema.json` | The start line (§1). |
| `error.schema.json` | Any error (§3), with `busy` (503, §8.8 and §8.12). |
| `health.schema.json` | `GET /api/v1/health` (§4.1). |
| `project.schema.json` | `GET /api/v1/project` (§4.2), with the `too_large` warning (§8.9). |
| `assembly.schema.json` | `GET /api/v1/assemblies/{id}` (§4.3), with `too_large` in warnings, datasheets and the mesh's reason (§8.9, §8.12). |
| `receipts.schema.json` | `GET /api/v1/receipts?assembly={id}` (§4.4), with optional `warnings` and cross-check `too_large` (§8.12). |
| `receipt.schema.json` | `GET /api/v1/receipts/{id}` (§4.5), with cross-check `too_large` (§8.12). |
| `simulations.schema.json` | `GET /api/v1/simulations?assembly={id}` (§9.3), with `presentation`, `loads` and `support_points` (§9.8). |
| `simulation.schema.json` | Not a response: the `simulation.json` file that whoever simulates writes (§9.2, §9.8 and §9.9). |

The meshes (§4.6) are binary STL bytes, the simulations' data (§9.4), raw bytes or PNG, and the events (§4.7), a
`text/event-stream` flow: they carry no schema.

Readings of this server version that the page must know (detail in `DUDAS-servidor.md`):
- §8.9 and §8.12: the cap on what is read in a request is 64 MiB and counts each use of a file (also one already read
  under another name); other assemblies' receipts are read to know whose they are, but they do not count. What does not
  fit comes out with cross-check `too_large`, `up_to_date` false and `inputs` empty, with its warning. Across all requests,
  what is read and still in memory has a cap of 256 MiB (four requests with their whole cap); the request that does not
  fit answers 503 `busy` whole, never a partial 200.
- §8.7: without changes, the full snapshot of the project is spaced so as not to exceed 4 % of a core (never more than
  1.5 s between two), and between snapshots the folders and the 256 most recently touched files (in the last minute) are
  checked: after checking them it waits 99 times what it cost, between 100 ms and 1 s, and never beyond the next
  snapshot. Measured with 10 000 files (new file → event; CPU at rest with one listener): in 10 folders 0.16–0.22 s and
  3.8 %; in 2 500, 0.22–0.52 s and 4.8 %; in 10 000 folders, 0.45–0.72 s and **11.3 %** (it exceeds 5 %: checking 10 000
  folders costs). Any other file that changes in place (without renaming) warns with the next snapshot. With more than
  200 000 files or folders more than 64 deep, the excess is not watched and it is said once in the log.
- §8.8 and §8.13: a response has 30 s for the system to accept each write whole; a client that does not read is cut at
  ~31 s even if the system accepts a little from time to time. After answering, the slot comes back and whatever the
  client keeps sending is read without a slot, at most 1 s and 64 KiB (64 connections like that at once; more are closed
  without reading).
- §8.14: the one-minute rule with dates in the future holds for the fingerprints, the unique form of each receipt (which
  is saved with the same rule so as not to recompute it on every request) and what the watcher rereads.
