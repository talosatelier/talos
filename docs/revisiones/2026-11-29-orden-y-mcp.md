# Adversarial review: generic command, `explicar` and `talos-mcp` (`eac9eda..51dafc1`, branch `a/orden-y-mcp`)

> **State as of 29-11-2026 11:09 (window A): the three high, the five medium and the code part of B2 fixed in
> block A18** (branch `a/orden-y-mcp`, commits `377a2b3` to `05e1680`; decisions D-029 to D-035). B1, B3, B4 and the
> rest of P1 remain (block A19). The probes (`sNN_*.py`, bench `h.py`) are not in the repo: a copy is in window A's backup
> folder; the ones that were valid became tests with their fix.
>
> | Finding | Fix | Checked by Claude | Agent only |
> |---|---|---|---|
> | A2 | D-029: allowed roots (`talos-mcp --raiz`) | Probe `s15` repeated: `/`, the home folder and `/proc/self` give `carpeta_base_no_permitida`, with no copy. Test `carpeta_base_solo_vale_dentro_de_las_raices_del_servidor` read and green | — |
> | A1 | D-030: inputs opened under the base's descriptor (`openat2`) | Probes `s10b` (1 500 attempts, no copy from outside) and `s10c` (300 over MCP, none) repeated; code of `disco.rs` read | Fallback path without `openat2`: only called directly, with no real filter |
> | A3 | D-031: `talos-estado-interno/2`; state from another version → `estado_de_otra_version` without touching anything | Probe `s17` repeated: the receipt stays in place | Damaged state with and without a receipt. **Does not cover** a binary older than this fix: that one still sets the receipt aside |
> | M1 | D-034: 64 inputs, cap on the sum, the same path once | — | `s04`: 40.3 s → 0.8 s |
> | M2 | D-035: `recibo_invalido` retryable; new texts | Texts in `codigos.json` written by Claude | `s08` |
> | M3, M4 | D-032: `entrada` closed, `x-papel` only at the top level | `contratos/orden.schema.json` written by Claude | `s09`, 12 + 11 mutated declarations |
> | M5 | D-033: executors and declarations read at start, outside the roots | Code of `servidor.rs` read | `s19`, `s07` |
> | B2 | Texts in `codigos.json`; `explicar` of a command that does not exist → `argumentos_invalidos` | Texts written by Claude | Tests through both faces |
> | B1, B3, B4, P1 | Pending (A19) | — | — |
>
> The four CI commands, run by Claude on `05e1680`: `scripts/check.sh` 0 (157 tests, none ignored),
> `prohibidos.py` 0, `scripts/` tests 0, `contratos/` tests 0 (37). The fixes get their own adversarial
> review before integrating.
>
> From the «Not covered» section: GitHub's CI did run on this branch (PR #20, `e94403e`): 147 tests, none
> ignored, 3 min 53 s against the cap of 10. With real Claude Code a 40 s job and a «falla» were tested (not A1 or A2).

Reviewer: reviewer (Opus 5.5), 28/29-11-2026. Binaries: `rev-a67/bin/talos` and `rev-a67/bin/talos-mcp` (51dafc1, 23:42).
Code read in `rev-a67/fuente` (untouched). Probes in `rev-a67/trabajo/` (shared bench `h.py`; each probe with its own
`TALOS_ESTADO` folder inside `trabajo/<sonda>/`). Each script is run with `cd rev-a67/trabajo && python3 <guion>`.

State: finished. Verdict: **BLOCKED** (3 high: A1, A2, A3). No `talos-*` processes or scopes of mine alive at the end.

## Summary

| Id | Severity | Title | Evidence |
|---|---|---|---|
| A2 | high | Over MCP, `carpeta_base` is chosen by the caller and any absolute folder is valid (`/`, `$HOME`, `/proc/self`): D-023 protects nothing through that face | CONFIRMED |
| A1 | high | D-023 broken: symbolic link race between `canonicalize` and `open` when copying inputs; TALOS copies and passes to the worker a file from outside the base (through terminal and over MCP) | CONFIRMED |
| A3 | high | An `estado.json` with a field the binary does not know (that of a `talos` from `eac9eda` facing a job from `51dafc1`) makes `estado` set aside the already published `pasa` receipt and publish `caida` in its place, forever | CONFIRMED (mechanism; the old binary, reasoned) |
| M1 | medium | D-025 broken with 64 MiB: copying inputs blocks `tools/call` for 35.5 s with `esperar_s: 0`; the repeated path rereads the whole copy into memory | CONFIRMED |
| M2 | medium | `que_si_funcionaria` of `recibo_invalido` and `reintentar_no_permitido` («bump its version in the executors file») now leads to `orden_sin_ejecutor`; no way out except recompiling or deleting the folder | CONFIRMED |
| M3 | medium | `x-papel` behind `$ref`/`$defs`, in `additionalProperties` or in `patternProperties` is accepted and the field goes to `parametros`: no copy, no fingerprint, no D-023; same id with other content | CONFIRMED |
| M4 | medium | With `additionalProperties: true`, the same arguments object gives a different id and a different meaning on each face (`esperar_s`, `reintentar` reach the worker through the terminal; `_meta` over MCP) | CONFIRMED |
| M5 | medium | The MCP server rereads the executors file on every call and does not check where it is or who can write it (relative is valid, and inside `carpeta_base`): whoever edits it changes what the server runs, outside the sandbox, on the next call | CONFIRMED (mechanism); PLAUSIBLE (whether the agent can write it depends on where it is put) |
| P1 | low | Tests that would pass with the implementation broken: deadline counted after `lanzar`; 8–15 s window tied to the worker's start; the runner does not see failures in the shared path (A1–A3, M3, M4 pass the table) | PLAUSIBLE |
| B1 | low | JSON-RPC requests that cannot be read (number `1e400`, lone surrogate, invalid UTF-8, 64 MiB line, garbage) are swallowed with no answer: the client waits until its own deadline. `arguments` not an object → -32601 «tools/call»; `ping` → -32601 | CONFIRMED |
| B3 | low | `contexto.segundos` of a crashed job counts until someone asks: 17 s for a worker that ran 2 s | CONFIRMED |
| B4 | low | `--hasta-acabar` never returns (nor says anything) while the state folder's disk stays full | CONFIRMED |
| B2 | low | Texts that, over MCP or with the generic command, send you to something impossible or unrelated (exact list) | CONFIRMED |

---

## Findings

### A2 [high] [CONFIRMED] Over MCP, `carpeta_base` can be `/`: D-023 has no effect
`talos-contrato/src/declaracion.rs:359-377` (`comprobar_carpeta_base`: only «absolute and existing») · `talos-mcp/src/servidor.rs:288`.
Through the terminal the base is the current folder; over MCP it is one more argument the agent writes, and the server runs outside
the agent's sandbox (commit `ad81191`, `experimentos/mcp-tarea-larga/INFORME.md`: «the MCP server outside … opens the scope»).

Input and observed (`s15_carpeta_base_raiz.py`):
```
carpeta_base='/'          ruta='etc/hostname' → hecho entradas=[('etc/hostname', 7)]   copia en el trabajo: b'<nombre del equipo>\n'
carpeta_base='$HOME'     ruta='.bashrc'      → hecho entradas=[('.bashrc', 5065)]    copia en el trabajo: b'# ~/.bashrc: executed by bash(1) …'
carpeta_base='/proc/self' ruta='status'       → hecho entradas=[('status', 1563)]     copia en el trabajo: b'Name:\ttalos-mcp\n…'
```
(`/proc/self/environ` would give the server's environment; it was not tried so as not to copy secrets.)
Should: D-023 «A request must not be able to make TALOS read (and pass to a worker) any file on the machine».
Without the A1 race and without links: asking for it is enough.
Suggestion: limit `carpeta_base` to the roots the client declares (MCP `roots`) or to a list in the server's
configuration (e.g. `raices` in the executors file, or the folder where `talos-mcp` starts), and reject `/proc`,
`/sys` and `/dev`; with its test over MCP.

### A1 [high] [CONFIRMED] D-023 broken: symbolic link race when copying the inputs
`nucleo/talos-nucleo/src/lanzar.rs:335` (`canonicalize(cwd.join(ruta))` and `starts_with(&base)`) · `lanzar.rs:354`
(`abrir_regular(&real, false)`: `O_NOFOLLOW` only applies to the last component; the intermediate ones are resolved again).
Code older than this stretch, but now it arrives through the MCP tool: the one copying is `talos-mcp`, which runs outside the
agent's sandbox (the client starts it).

Input: in the base folder, `sub/` (folder with `x.stl`) and `lnk → <fuera>` (folder with another `x.stl`); a thread
swaps `sub` and `lnk` non-stop with `renameat2(RENAME_EXCHANGE)`; `{"modo":"tarda","extras":["sub/x.stl"]}` is requested.

Observed (`s10b_carrera_enlace.py`, terminal): `1500 intentos en 12s: {'LEYÓ EL FICHERO DE FUERA': 579, 'peticion_invalida': 699, 'hecho': 220, …}`.
Already on attempt 1: `entradas: [{'ruta': 'sub/x.stl', 'sha256': '454fe93d…', 'bytes': 43}]` and the job's copy
`entradas/sub/x.stl` = `solid FUERA: esto no debería entrar nunca`.
Over MCP (`s10c_carrera_mcp.py`): on attempt 1, a `pasa` receipt with the fingerprint of `fuera/secreto.txt`, and
`trabajos/<id>/entradas/sub/secreto.txt` = `solid clave-privada-de-mentira`.

Should: reject «before reading anything» every input whose resolution leaves the base (D-023; `nucleo/README.md` «symbolic
links that resolve outside … are rejected»). An agent with a sandboxed `bash` that can write to its project but cannot
read `~/.ssh` gets the MCP server (not sandboxed) to copy that file to the job and pass it to the worker; the receipt
publishes its fingerprint and its size.

Suggestion (not applied): open from a descriptor of the base with `openat2(…, RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS)` (or
`RESOLVE_IN_ROOT`), or component by component with `openat(O_NOFOLLOW|O_DIRECTORY)`; or, at the very least, after opening, check
`readlink(/proc/self/fd/N)` against the base. The test: the same race with `RENAME_EXCHANGE`, which today wins on the first attempt.

### A3 [high] [CONFIRMED] With binaries of two versions on the same state folder, a published receipt is replaced by `caida`
`talos-nucleo/src/trabajo.rs:82` (`#[serde(deny_unknown_fields)]` on `EstadoInterno`) + this stretch adds `lanzado_monotono_ms`
and `corriendo_monotono_ms` (`trabajo.rs:96-99`), which are always written · `consulta.rs:128-131` (estado.json that cannot be read and
free lock → `cerrar_sin_estado`) · `consulta.rs:279-286` + `lib.rs` `cerrar` (the `recibo.json` that was already there is set aside
as `recibo.ajeno-*` and `caida` is published).

Input (`s17_version_cruzada.py`): finished job with a `pasa` receipt; a field this binary does not know
(`"campo_de_una_version_nueva": 1`) is added to its `estado.json`, which is exactly what the `talos` from `eac9eda` sees facing a job written by
`51dafc1` (its `EstadoInterno` has `deny_unknown_fields` and does not have the two new fields: `git show eac9eda:nucleo/talos-nucleo/src/trabajo.rs`).
Observed:
```
(1) acabado 'pasa' + campo nuevo → talos estado: 2 no_evaluable caida | El estado del trabajo (estado.json) se dañó y su supervisor ya no estaba: se paró lo que quedaba.
    ficheros: ['recibo.ajeno-1795907435558-892694.json', 'recibo.json']
    segunda vez: 2 no_evaluable caida
```
With the job still running, the same field gives `estado_ilegible` until the supervisor rewrites `estado.json`.
Should: a published receipt is not overwritten (D-021, «that the result of an operation cannot be overwritten»; `nucleo/README.md`
«the first one wins, it is never replaced»); and a binary that does not understand the state must not «fix» it (Ale's rule for
their apps: «do not start if the database has unknown migrations»).
Why it is likely: `nucleo/README.md` asks to use the same `TALOS_ESTADO` in the terminal and in the MCP, the default folder is
the same for everyone (`~/.local/state/talos`), and today two trees live side by side (the repo and a worktree) with binaries from different
commits; the MCP registered in Claude Code is the debug binary, which is recompiled often.
Suggestion: version `estado.json` (`formato` with a number) and, facing an unknown format or field, answer an error
«state from a newer version» **without closing anything**; and in `cerrar_sin_estado`, if there is a `recibo.json` that validates against the
schema with the folder's `id_trabajo`, serve it instead of setting it aside.

### M1 [medium] [CONFIRMED] D-025: copying inputs blocks an MCP call for more than 30 s with a 64 MiB file
`lanzar.rs:311-444` (copy and fingerprint in the call's thread, before launching; no cap on the number of inputs or on total
bytes) · `lanzar.rs:429-433` (the same path repeated: `std::fs::read(&copia)` rereads the **whole** copy into memory and
weighs it again) · `ordenes.rs:155,196-199` (the deadline counts from the start, but the copy is not interrupted).

Input: `grande.bin` of 64 MiB in the base; `{"modo":"tarda","segundos":0,"extras":["grande.bin"] ×45,"carpeta_base":…,"esperar_s":0}`.
Observed (`s04_copia_lenta.py 64 45`): `64 MiB × 45 (misma ruta): llamada MCP con esperar_s 0 tardó 35.5 s → … 'estado': 'corriendo'`.
With 1 input of 64 MiB, 0.8 s (≈ 80 MB/s: the binary registered in the client is the debug one, `nucleo/README.md`, and
`sha2` runs unoptimised); with the default per-input cap (512 MiB), 5 inputs are enough to go over 30 s, and each
repetition reserves 512 MiB in the server.

Should: D-025 «No tool blocks for more than 30 s»; with `esperar_s: 0` the call should return right away.
`nucleo/README.md` («What it does NOT cover») admits it for «very large inputs»; here a 64 MiB file named 45 times is enough
(or a 512 MiB one five times) and there is no cap that prevents it.
Suggestion: a cap on total bytes per request and on the number of inputs; weigh once per copy path (store the fingerprint
instead of rereading); in the medium term, copy inside the supervisor (the state would say `copiando`).

### M2 [medium] [CONFIRMED] Following `que_si_funcionaria` of `recibo_invalido` leads to `orden_sin_ejecutor`, and there is no way out
`contratos/nucleo/codigos.json` (`recibo_invalido`, `reintentar_no_permitido`: «bump its version in the executors
file») against `talos-nucleo/src/ordenes.rs:45-64` (new: the executor's version has to be **the declaration's**)
and `talos-mcp/src/servidor.rs:73` (with another version the server does not start).

Steps (`s08_consejo_version.py`, worker `s08w/malo.py` that writes one field too many):
1. `talos operacion_falsa - --hasta-acabar` → exit 2, `recibo_invalido`, «… bump its version in the executors file: the version goes into the id, so the same request runs again».
2. It is bumped to `0.1.1` in the executors file → exit 3, `orden_sin_ejecutor` «declared with version 0.1.0 … and the executors file has it with 0.1.1»; `talos-mcp` does not even start (exit 3).
3. It goes back to `0.1.0` and the worker is fixed → `recibo_invalido` (stored).
4. `--reintentar` → `reintentar_no_permitido`, and its `que_si_funcionaria` again says «bump its version in the executors file».

Should: advice that works (D-012; `docs/arquitectura.md` §4 «what would work»). For `se_imprime`, whose
declaration is embedded in the binary (`build.rs`), the only way out is to change `contratos/ordenes/se_imprime.json` and
recompile TALOS, or to delete `trabajos/<id>/`, and no message says either of them.
Suggestion: have the version that goes into the id be the declaration's + the executor's (or a `revision` field of the
executor that does not have to match), or allow `--reintentar` for `recibo_invalido`; and rewrite the two texts.

### M3 [medium] [CONFIRMED] An `x-papel` outside `properties.<campo>` is accepted and the file goes through as a parameter
`talos-contrato/src/declaracion.rs:194-234` (it only checks `properties.<campo>` and what hangs from it; `tiene_x_papel` does not
follow `$ref`) and `campos()`/`armar_peticion` (`:254-354`).

Inputs (`s09_declaraciones.py`, declarations in `TALOS_ORDENES_EXTRA`):
- `entrada.$defs.fichero = {"type":"string","x-papel":"probeta"}` and `properties.probeta = {"$ref":"#/$defs/fichero"}`:
  `explicar` gives `probeta: fichero false`; `{"probeta":"../../../fuera.stl"}` → `pasa`, `entradas: []`; the same path with
  other content → **same id** (`parametros: {'modo': 'tarda', 'probeta': 'pieza.stl'}`).
- `entrada.additionalProperties = {"type":"string","x-papel":"extra2"}`: `{"otra":"/etc/hostname"}` → `pasa`, `entradas: []`.
- `entrada.patternProperties = {"^f_": {"type":"string","x-papel":"pf"}}`: the declaration loads with no error.
(`type: ["string","null"]` and `oneOf` with `x-papel` do give `declaraciones_invalidas`.)

Should: `nucleo/README.md` «puts `x-papel` on something that is not a path or a list of top-level paths:
`declaraciones_invalidas`». Today the declaration passes, and the command receives a path that is not copied, has no fingerprint (C1 of
review 1 comes back: a receipt stored forever with other content) and skips the D-023 check.
Suggestion: look for `x-papel` in the whole `entrada` (also `$defs`, `definitions`, `additionalProperties`,
`patternProperties`, `items`, combinators) and reject any that is not in `properties.<campo>`; and forbid `$ref`
on a file field.

### M4 [medium] [CONFIRMED] `additionalProperties: true`: the same object gives a different id and a different meaning on each face
`talos-mcp/src/servidor.rs:299-301` (removes `carpeta_base`, `esperar_s` and `reintentar` before assembling the request) against
`talos/src/main.rs:160-183` (the terminal removes nothing) and `declaracion.rs:196` (it only forbids those names in `properties`).

Input (`s09_declaraciones.py`, declaration `op_abierta` = `operacion_falsa` with `additionalProperties: true`):
`{"modo":"tarda","esperar_s":5,"reintentar":true}` through both faces.
Observed: terminal id `a71c12ee8269`, `parametros: {'esperar_s': 5, 'modo': 'tarda', 'reintentar': True}` (the
worker receives the adapter's fields and there is no retry); MCP id `ce86de101dd7`, `parametros: {'modo': 'tarda'}`.
Also `{"_meta":{"x":1},"id_trabajo":"x"}` inside `arguments` reaches the worker.
Should: D-007 «it is served the same in terminal and in MCP»; `contratos/orden.schema.json` does not require `additionalProperties: false`.
Suggestion: require `additionalProperties: false` in `entrada` (or reject on both faces the adapter's three fields
as arguments of the command).

### M5 [medium] [mechanism CONFIRMED, abuse PLAUSIBLE] Rereading the executors on every call without checking where they are
`talos-mcp/src/servidor.rs:56-61,101-105,285,309` (path as is, relative included; reread on every call) ·
`nucleo/README.md` («The executors file is read again on every call»).

Input (`s19_ejecutores_en_vivo.py`): `TALOS_EJECUTORES` = `<carpeta_base>/ejecutores.json`; server started; in the file only
`argv` is changed (same version) to another script, plus `permitir_sin_tope: true`.
Observed: the next call runs the new script (`MARCA-ejecutado-fuera: pid 897317 cwd …/trabajos/2566…/salida`),
without restarting the server. Also `TALOS_EJECUTORES=base/ejecutores.json` (relative) is accepted: it is resolved against the
folder in which the client starts the server, which in Claude Code is the project's. A relative `TALOS_ESTADO`, on the other hand,
is rejected.
Why it matters: the MCP server runs outside the agent's sandbox (commit `ad81191`). If the executors file (or
`TALOS_ORDENES_EXTRA`, which is read at start) sits where the agent writes, changing `argv` means running whatever it wants outside
the sandbox, and also removing the memory cap. Whether the agent can write it depends on where Ale puts it: I could not
test it with the real sandbox.
Suggestion: require an absolute path; refuse to start (and to reread) if the file or its folder is writable by
others or is inside a `carpeta_base` of the call; or reread only the version and keep `argv`, caps and
`permitir_sin_tope` fixed for the server's lifetime. Say so in «What it does NOT cover».

### P1 [low] [PLAUSIBLE] Tests that would pass with the implementation broken
- **Deadline counted from the start** (`ordenes.rs:155`, «counted from when the call starts»): a mutant that computes
  `fin` after `lanzar` stays green in `sin_esperar_s_la_orden_y_estado_esperan_25_s` and in
  `una_orden_de_40_s_vuelve_antes_de_31_s…` (`talos-mcp/tests/mcp.rs:76-142`), because there `lanzar` takes milliseconds. It
  would be caught by the same test with an input that takes time to copy (M1 gives the recipe: 64 MiB × 10). Missing: apply the mutant in
  a copy and run those two tests (it could not be done: no `cargo` in this review).
- **8–15 s window** (`mcp.rs:109`): it measures how long `estado` takes to see the end of a job of 40 steps of 1 s; it depends
  on when the worker started, not on TALOS. With `cargo test` in parallel on a 2-core runner, a start 5 s
  late breaks it. Missing: run it under load (`stress -c 4`) or in the CI.
- **The runner compares the two faces, and the two faces share `ordenes::llamar` and `armar_peticion`**: every failure on that
  path gives the same through both and only `espera` sees it. A1, A2, A3, M3 and M4 pass the `operacion_falsa` table, which has
  no case for `carpeta_base`, for links, for `extras`, for a declaration with `additionalProperties` or for errors (the errors
  go separately, in `argumentos_malos_se_rechazan_igual…`). A case without `espera` (like `otra-etiqueta-otro-id`, which only carries
  `id_distinto_de`) passes with any verdict as long as the two faces match.
- I found no tests that are silently skipped: the disk-full ones fail if mounting is not possible, unless
  `TALOS_PRUEBAS_SIN_UNSHARE=1` (the CI does not set it); without `systemd --user` the jobs come out `tope_no_disponible` and the
  tests fail red, not green (reasoned by reading; see «Not covered»).

### B1 [low] [CONFIRMED] Requests that cannot be read are left with no answer
`talos-mcp/src/servidor.rs:426-442` (`rmcp` does it; the adapter does not see it). Scripts `s02_equivalencia.py`, `s03_protocolo.py`,
`s03b_protocolo_meta.py`.
- `tools/call` with `id` and `"segundos":1e400`, `"etiqueta":"\ud800"` or a `0xFF` byte: no line back in 4–40 s
  (`{"_sin_respuesta": true}`); `{basura` and an empty line, the same. A 64 MiB line: no answer in 60 s (VmHWM 34 MB: it is dropped).
  JSON-RPC asks for -32700 (null id) or -32600; the client waits until its deadline (60 s in Claude Code according to D-025).
- `"arguments":[1]` or `"x"`, or `"name":5` → `-32601 "tools/call"` (method not found) instead of -32602.
- `ping` with the 2026-07-28 handshake → `-32601 "ping"`; with `initialize` (2025-06-18, 2025-11-25) it answers `{}` (`s03c_ping.py`).
  It may be what version 2026-07-28 asks for: not verified against the specification.
The server stays alive and serves what comes next. Suggestion: if `rmcp` does not do it, wrap the transport to answer -32700.

### B3 [low] [CONFIRMED] `contexto.segundos` of a crashed job is the time until someone asked
`talos-nucleo/src/lib.rs:77-88` (`segundos = ahora − corriendo_monotono_ms`, at the moment of publishing) · `consulta.rs:171-201`.
Input (`s11_tiempos.py`, case a): a 30 s job, SIGKILL to its supervisor at 2 s (the worker dies through PDEATHSIG),
`talos estado` 15 s later. Observed: `{'segundos': 17.0, 'en_cola': 0.022, 'codigo': 'caida'}`.
The schema defines it that way («until the receipt is published»), but the number does not say how long it ran: a job that crashed on a
Friday and was looked at on Monday comes out with 3 days. The same with `cierre_pendiente` (disk full): the `segundos` recorded by the supervisor
(`trabajo.rs:136`) is no longer used and the one at publishing wins. `nucleo/README.md` also says that after restarting the machine
«both times come out 0»: with `max(0)` it only comes out 0 if the new monotonic clock is lower than the recorded one; if the machine has been
on for longer than before, a meaningless subtraction comes out (PLAUSIBLE, nothing was restarted).
Suggestion: for closes with no supervisor, take the last recorded heartbeat as the end (or the `segundos` of `cierre_pendiente`);
record the `boot_id` (`/proc/sys/kernel/random/boot_id`) with the monotonic marks.
Cases (b), (c), (d) of the same probe held up: cancelled in the queue `segundos 0, en_cola 3.08`; really queued `1.09 / 4.46`;
`--reintentar` with new marks `30.11 / 0.046`. All the receipts comply with `recibo.schema.json`.

### B4 [low] [CONFIRMED] `--hasta-acabar` waits forever, without saying anything, with the disk full
`talos-nucleo/src/ordenes.rs:188-195` (it repeats `estado` while it is `Respuesta::Estado`, and `sin_espacio` is one).
Input (`s13_hasta_acabar.py`, inside `unshare -m` with a 4 MiB tmpfs as the state folder and
`TALOS_ESPERA_SITIO_MAX_S=3`): a 3 s job; the tmpfs is filled; `talos operacion_falsa args.json --hasta-acabar`.
Observed: «still not back after 75 s, without writing anything»; `talos estado` → 75 `sin_espacio`; it only returns when the
filler is deleted. A first failed attempt of the probe left a `talos … --hasta-acabar` alive in its namespace with the tmpfs
full: it would never have finished (I killed it after 1 min 36 s).
Should: `--hasta-acabar` is «for people and tests» (`nucleo/README.md`); a person does not see the reason and a test hangs
until its deadline. Suggestion: with `sin_espacio`, return the state (or write the warning to stderr) instead of carrying on.

### B2 [low] [CONFIRMED] Texts that send you to something impossible over MCP or with the generic command
`contratos/nucleo/codigos.json` and `ordenes.rs:118-133`.
- All the core's retryable codes (`memoria`, `caida`, `tiempo_agotado`, `cancelado`, `tope_no_disponible`,
  `trabajo_danado`, `sin_espacio`): «run it again with «talos lanzar --reintentar» and the same request». With the generic
  command it does not work in the terminal either: `talos lanzar --reintentar args.json` → `peticion_invalida` «unknown field `modo`»
  (`s08_consejo_version.py`, step 5). What works is `talos <orden> args.json --reintentar` or `reintentar: true` over MCP.
- `explicar` over MCP with a command that does not exist → `uso_incorrecto` with «Usage: talos <orden> <argumentos.json | -> [--esperar S] …»
  and `que_si_funcionaria` «Follow the usage the message gives (talos <orden> | explicar | lanzar | estado | cancelar)» (`s03b`).
- Paths of file fields that are a folder, FIFO, device or a link that leaves the base → `peticion_invalida` with
  «Fix the request according to … contratos/nucleo/peticion.schema.json» (`s10_rutas.py`: `"."`, `"sub"`, `"fifo.stl"`, `"cero"`):
  the caller did not write any request; the right code is `argumentos_invalidos`.
- `entrada_ilegible`: «inside the folder it is launched from» (over MCP it is `carpeta_base`).
- `id_invalido`: «the id_trabajo that «talos lanzar» returned».
- `estado` over MCP with `id_trabajo: 5` → «Fix that field according to «talos explicar <orden>» (in MCP, the explicar tool)»:
  `explicar` does not describe `estado`.
- M2 (above): `recibo_invalido` and `reintentar_no_permitido`.
No «Read the message.» appears (all the error codes in the code are in `codigos.json`; list taken with `grep`).

---

## Attacked and held up

| Path | What was measured | Script |
|---|---|---|
| Numbers through both faces | `1`, `1.0`, `1e0`, `10E-1` → same id; `0`, `-0`, `-0.0` → same id; `pasos` `1.0`/`1e0` = `1`; `2.5`, `2^64`, `2^53+1` → `argumentos_invalidos` on both | `s02_equivalencia.py` |
| Text through both faces | NFC ≠ NFD (on purpose), `\u00e9` = `é`, NUL inside, `null` rejected, key order, key written with escapes: same result and id | `s02` |
| Differences already admitted in the README | lossy decimal, `1e-400` and repeated key: the terminal rejects and MCP accepts (stated in «What it does NOT cover») | `s02` |
| Paths of file fields (23 cases) | `""`, `.`, `a//b`, `./a`, `a/`, folder, `sub/`, FIFO, no permission, link inside, link to a folder inside, `/dev/zero`, NUL, 300 characters, `file:`, `a:b`, `~a`, `C:a`, repeated, `a`+`./a`, empty list: same code and id through both faces, with no hang (FIFO rejected in 0.0 s) | `s10_rutas.py` |
| `x-papel` with `type: ["string","null"]`, `oneOf`, two fields with the same role | `declaraciones_invalidas` | `s09`, `s18_reservados.py` |
| Reserved names and adapter fields | `estado`, `cancelar`, `explicar`, `lanzar`, `supervisar`, `guardia`, `atender`, `carpeta_base`, `esperar_s`, `reintentar`: neither the terminal nor the MCP starts. The list covers everything `talos` handles separately (`main.rs:36,209-323`, `orden_interna`) | `s18` |
| More than 10 tools | 7 commands + 3 fixed starts; 8 → `demasiadas_ordenes`, exit 3, nothing on stdout | `s09` |
| Executors changed live | version changed or command removed → `orden_sin_ejecutor` (isError); no permission or broken → `ejecutores_invalidos`; symbolic link → followed and valid; `estado` keeps working; the tool list does not change; adding a command does not offer it (-32602) | `s07_ejecutores_vivos.py` |
| Inherited descriptors | supervisor: 0,1 = `/dev/null`, 2 = `registro.log`, locks and its own pipe; worker: 0 = `/dev/null`, 1-2 = the supervisor's pipe. No pipe from the server; its own session (`sid` = its pid) | `s05_vida.py` |
| Long life | 250 calls (150 `explicar` + 100 command calls): descriptors 8 → 8, threads 22 → 22, 0 zombies | `s05` |
| `notifications/cancelled` halfway | no answer (what the specification asks for) and the job ends `pasa` | `s05` |
| SIGINT, SIGTERM, SIGKILL to the server halfway through a call | the client sees end of stdout in ≤ 0.01 s; the job finishes and another server returns `pasa`. Closing stdin with a pending call: it answers (4.7 s) and exits with 0 | `s06_senales.py` |
| Concurrency in one server | `estado(20 s)` does not delay `explicar` or `tools/list` (0.0 s); 20 `estado` of 20 s + 20 `explicar` at once: 0.0 s and 20.0 s | `s01_humo_concurrencia.py`, `s16_supervisor_parado.py` |
| D-025 with the supervisor stopped (SIGSTOP) | `cancelar` returns in 2.1 s; `estado(30)` in 0.0 s | `s16` |
| Handshakes | `initialize` 2024-11-05 and 2025-06-18 → the version is respected; 2026-07-28 and 1999-01-01 → 2025-11-25; `server/discover` lists up to 2026-07-28; `tools/call` before the handshake works (no session) | `s03_protocolo.py` |
| Terminal exit codes (20 rows) | `pasa`/`a_mirar` 0, `falla` 1, `no_evaluable`/`rechazado` 2, command or `lanzar` without a receipt 0, `estado` without a receipt 75, `cancelar` → receipt 2, errors 3: all according to D-022 and `arquitectura.md` §4 | `s12_salidas.py` |
| Odd terminal use | `talos <orden>` alone, file `--x.json`, `explicar --ejecutores` with no value, `--esperar` with no value, `nan`, `inf` → `uso_incorrecto` 3; `-x.json` is read as a file | `s10` |
| D-009 (network) | `strace -f -e trace=socket,connect,bind,sendto` of a session with one job: only `AF_UNIX` (the systemd bus and `socketpair`); no `AF_INET`. `jsonschema` goes without default features (no `$ref` over the network). `mio`/`socket2` come in with `tokio` and are not used | `s14_red.py` |
| Licences of the 47 new dependencies | MIT, Apache-2.0, Zlib, Unicode-3.0 or dual with MIT (`jiff`: Unlicense OR MIT). None outside the list. Read from `~/.cargo/registry/src/*/<crate>/Cargo.toml` and from which licence files each one carries | — |
| D-020 in the binaries | `strings`: no path from `build.rs` (`include_str!` leaves no path); there remain `$HOME/.cargo/registry/src/…` (362 in `talos`, 680 in `talos-mcp`: panic locations of dependencies) and one `<carpeta del repo>/nucleo` (build directory of the line tables). None of that reaches a receipt | — |
| `build.rs` (reasoned, not compiled) | `cargo:rerun-if-changed=<carpeta>` makes Cargo watch the whole folder: adding, removing or changing a `.json` reruns the script; each absolute-path `include_str!` goes into rustc's dep-info. `codigos.json` and `orden.schema.json` go with relative `include_str!`, also tracked | — |
| Regular expressions in a declaration | `jsonschema` uses `fancy-regex` with a backtracking cap: a pathological `pattern` does not hang the call (reasoned) | — |

## Not covered

- **Real CI (`ubuntu-22.04`)**: I do not know whether GitHub's runner has `systemd --user` and delegated cgroups v2; without them, every
  job gives `tope_no_disponible` and the battery would come out red. Nor how long the whole battery takes against
  `timeout-minutes: 10`. The CI needs to be run.
- **Mutants**: without `cargo` none could be compiled (P1 stays PLAUSIBLE).
- **A real old binary** in A3: the mechanism was reproduced with the `51dafc1` binary; it remains to repeat it with a `talos`
  compiled at `eac9eda` (or in the worktree) on a job from `51dafc1`.
- **Real clients** (Claude Code, Codex) and Claude Code's real sandbox: everything MCP was tested with the
  Python client in `h.py`. A1 and A2 assume, as `ad81191` says, that the MCP server runs outside the agent's sandbox.
- **A really slow file** (FUSE, NFS) and a file that grows while it is copied: there is no FUSE without `sudo`; the copy weighs what it
  writes (read in `lanzar.rs:405-423`), so the fingerprint and the copy match.
- **Exhausting tokio's `spawn_blocking`** (512 threads): it got up to 40 calls at once.
- **Restarting the machine** between launching and closing (B3, last part).
- `/proc/self/environ` as an input (A2): deliberately not copied.
