# Review A20 — two-step stop, unmounting, D-040 (commits 8b8c026, 091a748, 4700b91)

> **State as of 29-11-2026 15:30 (window A): APPROVED on the second pass (at the end of this file), after the second batch
> (D-041, `fa08e64` to `144b75b`). Checked by Claude: `check.sh` 0 with 202 tests with and without the factor; the probe
> `s4_veredicto.py a` gives `cancelado` and `reintentar` puts it back in the queue; with real Bambu Studio 02.08.02.61, cancelling
> halfway through slicing leaves no mount (`trabajadores/probar.sh`, 585 tests, code 0). Two low ones remain
> (N1, N2), noted in the plan.**
>
> Earlier state (14:25): BLOCKED, nothing fixed yet. H1 repeated by Claude with the probe
> `s4_veredicto.py a` (a `cancelar` returns «pasa» and `reintentar` gives `reintentar_no_permitido`); the rest, measured by
> the reviewer (reviewer, Opus 5.5). How it is fixed: D-041 (H1 to H6) and D-040 refined (H7, H8). The probes are not in the
> repo: a copy is in window A's backup folder.

Binaries from `bcaa7b0` (copy in `rev-a20/bin/`; HEAD `b887e95` only changes contracts). Probes in `rev-a20/sondas/`
(bench `rev-a20/h.py` + `sondas/comun.py`; our own worker `sondas/trab_sonda.py`, which delegates to
`operacion_falsa.py` whatever is not its own; declaration with the fields of the new modes in `rev-a20/ordenes/`). Each
probe uses its own `TALOS_ESTADO` in `rev-a20/trabajo/<sonda>/estado`. At the end: no probe process, no `talos-*` scope
and no `rev-a20` mount alive.

## Verdict: BLOCKED (H1, high, confirmed)

## Summary

| id | severity | title | state |
|---|---|---|---|
| H1 | high | Cancelling a worker that, on SIGTERM, writes its receipt and exits with 0 publishes the operation's receipt (`pasa`), not `cancelado`; it stays stored and `reintentar` refuses it | CONFIRMED |
| H2 | medium | `cancelar` goes over 30 s (D-025) and over its own 10 s: the 30 s limit is computed in each `estado()` that `cancelar` calls | CONFIRMED |
| H3 | medium | With no cap and a hung supervisor: SIGTERM kills the leader and SIGKILL depends on the leader still being alive → its child in the same process group survives (before, it died) | CONFIRMED |
| H4 | medium | If the supervisor dies, the guard does `cgroup.kill` at once: no SIGTERM or grace period, contrary to what D-036 says about the close with no supervisor | CONFIRMED |
| H5 | low | D-040 sets aside an attempt whose scope still has live processes without stopping them: they keep running with no maximum time and nobody looks at them any more | CONFIRMED |
| H6 | low | `TALOS_GRACIA_S` with no cap: a huge value makes `cancelar`, `estado` and the supervisor crash with a *panic* (no JSON) | CONFIRMED |
| H7 | low | `intentos` as a symbolic link: setting aside and deleting follow it (it creates `fuera/6`, deletes `fuera/1` whole) | CONFIRMED |
| H8 | low | D-040 lets a job with a published operation receipt (`pasa`) run again if its format is «older»; and it accepts `/0`, `/01`, `/+1` as older | CONFIRMED |
| M1–M5 | — | Mutants that would leave the battery green | PLAUSIBLE (reasoned, no `cargo`) |

## Findings

### H1 — high — a `cancelar` ends up published as `pasa` (or as the operation's receipt, which cannot be retried)
- Files: `talos-nucleo/src/consulta.rs:558` (`cancelar` sends SIGTERM itself, before the supervisor sees the
  mark), `talos-nucleo/src/supervisor.rs:352-366` (on each turn of the loop it checks `try_wait` first and then the mark) and
  `supervisor.rs:467-480` (with `motivo == None` and exit 0, if the receipt in `salida/` is valid, it is published; the new
  fix only covers «0 **without** a receipt»).
- Input: a worker that traps SIGTERM, dumps what it has as a receipt and exits with 0 (6 lines: mode
  `recibo_en_term` of `sondas/trab_sonda.py`). Launched over MCP and `cancelar` over MCP. Script: `sondas/s4_veredicto.py a`.
- Observed: `cancelar` returns in 0.05 s with `veredicto: pasa`, `codigo: hecho`, `datos: {parcial: true}`. The same
  call again serves that `pasa`. With `reintentar: true`: `reintentar_no_permitido` («The stored receipt is the operation's
  «hecho»»). The same happens with an honest worker that, on receiving SIGTERM, writes `no_evaluable`
  «interrupted»: it stays as the operation's receipt and the job can never be run again.
- Should: once `cancelar` is requested (mark set before SIGTERM), the job closes as `cancelado` (a core code,
  retryable, D-021) even if the worker writes something during the grace period. It is exactly what D-036 invites you to do (trap
  SIGTERM to clean up). The `se_imprime` worker exits with 128+15 without a receipt, so today it does not trigger it; a new one
  that follows «0 with a receipt, whatever the verdict» (trabajadores/README.md) would.
- Suggestion: in `supervisor.rs`, after the worker exits, if `self.rt.cancelar.exists()` → `Motivo::Cancelado` before
  looking at the receipt (the one in `salida/` stays for whoever wants to look at it). Or have `cancelar` only set the mark and have the
  supervisor send the SIGTERM (setting `motivo` first); `cancelar` sends its own only if the supervisor does not do it
  within ~1 s. Test: the mode above, require `cancelado` and that `reintentar` runs it again.

### H2 — medium — `cancelar` goes over 30 s
- Files: `consulta.rs:141` (`limite = inicio + ESPERA_MAX`, start of **that** call to `estado()`),
  `consulta.rs:561` (the `cancelar` loop calls `estado(n, id, 0)` every 20 ms), `consulta.rs:451` and
  `parar_ambito` (`fin_gracia = min(ahora + gracia, limite)`).
- Input: MCP with `TALOS_GRACIA_S=60` and `TALOS_LATIDO_MAX_S=3`, worker `ignora_term` with a grandchild, supervisor
  stopped with SIGSTOP, `cancelar` over MCP. Script: `sondas/s1_tiempos.py parado 60 3` (and `parado 20 3`).
- Observed: `cancelar` takes **32.78 s** (grace 60) and 22.78 s (grace 20, against the 10 s of `ESPERA_CANCELAR`), and
  after waiting all that it returns `estado: corriendo` even though the job is already dead and its supervisor killed; the
  next `estado` (0.04 s) gives the `cancelado` receipt. At 3 s the heartbeat is old, and `matar_si_colgado` starts a
  grace period with a 30 s limit counted from that turn of the loop, not from when `cancelar` started.
- Should: no call goes over 30 s (D-025) and `cancelar` does not go over its 10 s.
- Severity: today a large grace period only comes through `TALOS_GRACIA_S` (which the MCP server reads from its environment); with the
  default, 5 s, 10.01 s was measured. It becomes real when per-command `gracia_s` comes in (D-036, pending).
- Suggestion: pass to `estado`/`revisar_supervisor` the deadline of the outer call (the `fin` of `cancelar`) and
  limit the grace period with it; and, if the job was closed within the turn, look at `publicado` again before
  returning «in progress». Cap the grace period when reading it (see H6).

### H3 — medium — with no cap, the child of the worker that ignores SIGTERM survives the stop
- Files: `consulta.rs:451-470` (`matar_restos`, branch with no group: `while sigue_vivo(líder)… if sigue_vivo(líder)
  kill(-pid, SIGKILL)`), and the same in `senal(SIGKILL)` of `cancelar` (`consulta.rs` ~540-552). `arranque_de`
  (`grupo.rs:232`) takes the zombie as dead.
- Input: `permitir_sin_tope: true`, PATH without `systemd-run` (`rev-a20/fakebin`), a worker that launches a child in its
  **same** process group that ignores SIGTERM, while the worker itself dies with SIGTERM (`trab_sonda.py`, mode `hijo_ignora`);
  supervisor stopped (SIGSTOP), `TALOS_GRACIA_S=2`, `TALOS_LATIDO_MAX_S=3`. Script: `sondas/s3_sin_tope.py
  parado_cancelar` and `parado_estado`.
- Observed: `cancelar` → `cancelado` in 2.82 s and `estado` → `caida` in 2.84 s; in both, after the receipt, **the child
  is still alive** (outside any cap, with no turn). SIGTERM killed the leader (a zombie of the stopped supervisor), and the
  SIGKILL to the group is not sent because the leader «is no longer alive». Before `8b8c026` the SIGKILL went to the group at once and
  the child died. With the supervisor alive (`vivo`, `tiempo`) it does die (the supervisor kills the group without looking at the leader).
  With the supervisor dead (`muerto_*`) it also survives, but that already happened before (the leader dies through
  `PR_SET_PDEATHSIG`): same cause.
- Should: after the grace period, SIGKILL to the process group while it has members, whether or not the leader is alive.
- Suggestion: after SIGTERM, wait while `kill(-pid, 0) == 0` (the pgid is not reused while a
  member remains) and finish with `kill(-pid, SIGKILL)` if anyone is left; the same in `cancelar`.

### H4 — medium — the most common close with no supervisor (it dies) has no SIGTERM or grace period
- File: `supervisor.rs:823` (`guardia`: when the pipe closes, `matar_y_esperar(trabajo)` = direct `cgroup.kill`).
- Input: worker `atrapa_term` with a mark; `kill -9` to the supervisor. Script: `sondas/s5_guardia.py`.
- Observed: the worker dies in 0.010 s **without** writing the SIGTERM mark; the receipt is `caida`.
- Should (D-036): «it holds for `cancelar`, `tiempo_agotado` and the close with no supervisor». The test
  `el_cierre_sin_supervisor_tambien_para_en_dos_tiempos` uses SIGSTOP, which does not wake the guard, and does not see this
  path. The FUSE mount it leaves is unmounted later by the close (091a748), but the worker cleans up nothing else
  (`.bambu_*` folders, its group mark).
- Suggestion: have the guard use `parar_grupo(trabajo, ahora + gracia, 5 s)` (it stays in `sup/`, outside what it
  kills), passing it the grace period; or write the exception into D-036.

### H5 — low — D-040 does not stop what is left alive of the attempt it sets aside
- File: `lanzar.rs:582` onwards (`formato_anterior` → set aside «without interpreting»; the scope is not checked).
- Input: a capped job whose worker launched a child that ignores SIGTERM; `kill -9` to the guard and to the supervisor
  (free lock, populated scope), `formato` set to `talos-estado-interno/1`, same job with `--reintentar`. Script:
  `sondas/s9b.py`.
- Observed: the retry runs and closes (`tiempo_agotado`, cap 4 s); at 17 s the child of the old attempt is still
  alive in its scope `talos-<id16>-….scope/trabajo`, and its `estado.json` is in `intentos/1/`: no `estado` is ever going to
  look at it again. With the current format, the close with no supervisor would have killed it (`parar_ambito`).
- Low severity: it requires the supervisor and the guard to die with the job alive. The leader worker cannot
  remain (it dies through `PR_SET_PDEATHSIG`), only its children.
- Suggestion: before setting aside, kill and wait for any user scope with the name `talos-<id[..16]>-*.scope`
  (the pattern of `es_ambito_del_trabajo`), without reading the old state; or refuse if there is a populated one.

### H6 — low — `TALOS_GRACIA_S` with no cap brings the calls down
- File: `lib.rs:40` (`gracia_del_entorno`, `u64` with no cap) and the sums `Instant::now() + n.gracia`.
- Input: `TALOS_GRACIA_S=18446744073709551615`. Script: `sondas/s2_gracia_enorme.py`.
- Observed: `talos cancelar` exits with 101 and a *panic* «overflow when adding duration to instant» (no JSON on
  standard output); the supervisor also crashes and the guard kills the job; every later `estado` crashes the same way
  (the job is not closed while the variable stays). Over MCP: error -32603 «task panicked», the server carries on.
- Suggestion: bound it when reading it (e.g. ≤ 60 s, and anything outside, a usage error) and `checked_add`.

### H7 — low — `intentos` that is a link
- File: `lanzar.rs:620-660` (`create_dir_all`, `read_dir`, `create_dir`, `rename` and `remove_dir_all` on
  `intentos/…` by text).
- Input: `trabajos/<id>/intentos` → link to an outside folder with `1/`…`5/`; `--reintentar` of a `cancelado`.
  Script: `sondas/s8_d040.py b`.
- Observed: the outside folder is left as `['2','3','4','5','6']`: the attempt was moved to `fuera/6` and `fuera/1` was deleted
  whole. (An `intentos/1` that is a link is deleted only as a link.)
- Low severity: it requires writing to the state folder, which D-037 keeps outside the roots.
- Suggestion: `symlink_metadata` of `intentos` (and require it to be a real folder) before using it, or open it with
  `O_NOFOLLOW|O_DIRECTORY` and work with `*at`.

### H8 — low — D-040 overrides D-021 with an operation receipt
- File: `lib.rs` `formato_anterior` (`parse::<u32>()`) and `lanzar.rs:582` (checked before the receipt).
- Input: a job finished `pasa` (operation receipt published) with the format changed to `/0`, `/01` or `/+1`, and
  `--hasta-acabar --reintentar`. Script: `sondas/s8_d040.py c`.
- Observed: all three run again (`intentos/1`); `/1.5`, `/-1`, `/ 1` → `estado_de_otra_version`; `/2` →
  `reintentar_no_permitido`. D-021 says that the result of an operation cannot be overwritten; D-040 says «without
  interpreting». It is consistent with D-040 as written, but the contradiction with D-021 is not noted, and
  `/0`, `/01`, `/+1` never existed.
- Suggestion: accept only the older formats that existed (list `["talos-estado-interno/1"]`) and note in
  D-040 that it beats D-021 (or serve the old receipt if it exists and only set aside when there is no receipt).

### M — Mutants that would leave the battery green (PLAUSIBLE, reasoned; `cargo` was not run)
- M1 `grupo.rs:151` `procesos`: remove the descent into subgroups. No test creates a subgroup inside `trabajo/`
  (the `setsid` grandchild stays in `trabajo/`).
- M2 `consulta.rs:451`/`parar_ambito`: remove `.min(limite)`. No test uses a grace period > 30 s with no supervisor.
- M3 `supervisor.rs:390-395` (what is left of the grace period for the grandchildren after the worker exits): delete the loop.
  No test has a worker that exits on SIGTERM and a grandchild that needs time to clean up.
- M4 `consulta.rs` `cancelar`: remove the final `senal(libc::SIGKILL)`. With the supervisor alive, the supervisor finishes it off
  at the same time (`cancelar_a_un_trabajador_que_ignora…` still takes ~1 s); the test with a stopped supervisor uses `atrapa_term`,
  which does not need finishing off.
- M5 `consulta.rs:460-469` (the no-cap branch of `matar_restos`): replace it with the earlier direct SIGKILL, or
  delete the SIGTERM. There is no no-cap test for D-036. And `lib.rs:170` `canonicalize(&rt.dir)` → `rt.dir`: no
  test uses a state folder through a link.

## Attacked and held up (measured)
- Supervisor alive, `ignora_term` + `setsid` grandchild, grace 5 s, `cancelar` over MCP: 5.07 s → `cancelado`, worker,
  grandchild and supervisor dead (`s1_tiempos.py vivo 5`).
- Supervisor stopped, grace 5 s (default heartbeat): `cancelar` 10.01 s → `corriendo` (job already dead by the final kill
  of `cancelar`); `estado` 30.01 s «in progress» and then `cancelado` once the heartbeat is old; nothing alive.
- With a cap: re-execution (`execv`) on receiving SIGTERM → dead at 2.07 s (grace 2); 39 `setsid` children launched
  during the grace period → all 39 dead; worker stopped with SIGSTOP → dead at 2.07 s (`s6_procesos.py`).
- Two `cancelar` and one `estado --esperar 30` at once: all three 3.05 s (grace 3), a single «receipt published» in the
  log, worker and grandchild dead.
- No cap with the supervisor alive: `cancelar` (0.10 s) and `tiempo_agotado` (3.07 s) also kill the child in the same group.
- `tiempo_agotado` with the valid receipt already written and the worker slow to exit → `tiempo_agotado`; `cancelar`
  in that same case → `cancelado`. The receipt is lost, but it stays retryable (same as before D-036).
- Unmounting with the state folder on a path with a space, a literal `\040`, a line break and `\134`: the mount
  disappears in all four (`s10_desmontar.py`; the line break splits the line in `registro.log`, with no other effect).
  A FUSE from another process mounted under `trabajos/<id>/salida/` is unmounted (it belongs to the job folder, as
  D-036 says). A link in `salida/` to an outside FUSE: the outside one is **not** touched.
- `fusermount3 -u -z` (3.10.5) on a FUSE with its daemon alive and silent: 4 ms, it does not hang. A FUSE inside another
  FUSE cannot be mounted without privileges (the setuid does not enter a foreign FUSE), so there is no hung `chdir`.
- `fusermount` over MCP: it comes from the start-up, which already requires it to be outside the roots; if there is none at start, the
  supervisor looks for it in its PATH when closing, and D-039 already requires that no PATH folder (not even those that do not
  exist yet) is inside a root. Through the terminal it comes from the PATH of whoever launches or queries (not a boundary).
- `intentos/1` as a link to another folder: `remove_dir_all` deletes only the link (seen in the code; the
  dangerous case is H7).

## Not covered
- The real Bambu Studio AppImage (cancel halfway through slicing), or a real TALOS binary with format `/1`
  (D-040 was tested by changing `formato` by hand).
- `estado` over MCP with grace ≥ 30 s and a dead supervisor (it would fit in ~30 s + `cgroup.kill`; not measured).
- Mutants M1–M5 not run (no `cargo` in this review).
- A worker that moves itself to another control group (to `sup/` or outside the scope; the scope belongs to the user):
  older than these commits.
- Kernels < 5.14 (no `cgroup.kill`).

## Second pass (144b75b)

Binaries from `144b75b` copied to `rev-a20/pasada2/bin/`; probes repeated from `rev-a20/pasada2/sondas/` (the same
as the first pass plus `n1_carrera.py`, `n2_guardia.py`, `n3_ambito.py`). At the end: no probe process, no
`talos-*` or `rev-a20-*` scope and no mount alive; disk 9.5 GB free.

### H1–H8: before → now

| id | before (bcaa7b0) | now (144b75b) | probe |
|---|---|---|---|
| H1 | `cancelar` → `pasa` «interrupted», cached, `reintentar_no_permitido` | `cancelado` (0.05 s), the same call repeats `cancelado`, `reintentar` runs it again | `s4_veredicto.py a` |
| H2 | `cancelar` 32.78 s (grace 60) and 22.78 s (grace 20), it returned «corriendo» | 9.55 s (grace 60→cap 8), 9.55 s (20), 9.54 s (8), and it returns the `cancelado` receipt | `s1_tiempos.py parado 60/20/8 3` |
| H3 | no cap, supervisor stopped: the child in the same group survived | child dead in all 6 cases (alive, time, dead×2, stopped×2) | `s3_sin_tope.py` |
| H4 | kill -9 to the supervisor: worker dead in 10 ms without SIGTERM | it receives SIGTERM (mark written) | `s5_guardia.py` |
| H5 | the child of the old attempt alive at 17 s | stopped before setting aside; dead at 22 s, scope deleted | `s9b.py` |
| H6 | panic with 2⁶⁴−1 | cap 8 s: `cancelar` 8.05 s → `cancelado`, `estado` serves the receipt | `s2_gracia_enorme.py` |
| H7 | it followed the link: `fuera/6` created, `fuera/1` deleted | error, outside folder intact (`1`…`5`) | `s8_d040.py b` |
| H8 | `/0`, `/01`, `/+1` ran again | all three → `estado_de_otra_version`; `/2` → `reintentar_no_permitido` | `s8_d040.py c` |

Unchanged (still fine): `s1 vivo 5` 5.07 s; `s6` (re-execution 2.05 s, 40 children in the grace period dead, SIGSTOP 2.06
s, two `cancelar` + `estado` 3.04–3.05 s with a single receipt); `s10` (escapes, foreign FUSE, outside link intact).

### New findings

| id | severity | title | state |
|---|---|---|---|
| N1 | low | With the supervisor **and** the guard dead, the worker that ignores SIGTERM keeps running with no maximum time and another job takes its turn (before, `PR_SET_PDEATHSIG`=SIGKILL killed it) | CONFIRMED |
| N2 | low | D-040: a forged `ambito` that points to the scope of the SAME id in another state folder makes the retry stop that foreign job | CONFIRMED |

**N1 — low.** `supervisor.rs` (`muerte_del_padre = SIGTERM` when there is a guard). Input: `turnos: 1`, `tiempo_max_s:
3`, grace 3, worker `ignora_term`; kill -9 to the guard and then to the supervisor (`n2_guardia.py g3`). Observed:
at 6 s it is still alive; a second job with `turnos: 1` finishes `hecho` in the meantime; only the next `estado` of the
first one stops it (3.05 s, `caida`). Should: something finishes it off after the grace period even if the guard is missing. Before, the leader died
by SIGKILL (its children survived just the same). It requires the two processes in `sup/` to die separately: rare.
Suggestion: the cheap thing is to note it in D-041 as a limit. To close it: have whoever takes a free turn (the
next `lanzar`) first review the jobs in the «running» phase with a free close lock, and close them as
`estado` would.

**N2 — low.** `lanzar.rs` (`parado`: `leer_acotado(rt.ambito)` + `es_ambito_del_trabajo(g, id)`). Input: in
state folder A, a closed job with `formato` `/1` and `ambito` = the path of the scope of the same job (same request
and same base folder, hence same id) running in state folder B; `--reintentar` in A (`n3_ambito.py`).
Observed: the victim in B dies (retry 1.08 s = its grace period). A scope of another id and one unrelated to TALOS
(`systemd-run --scope`) are **not** touched. Real severity low: it requires writing to the state folder (D-037 keeps it
outside the roots) and it only reaches a job with the same id. Suggestion: besides the name, require that the scope does not
have a live supervisor in `sup/` (or compare the pid in the name with the recorded `pid_supervisor`), or do not read `ambito` and
look up the scope by the recorded pid.

### Attacked and held up
- H1 the other way round, 200 attempts (`n1_carrera.py`: a worker that finishes with a valid receipt at 0.25 s and `cancelar` between
  0.15 and 0.40 s): 91 `hecho` (its receipt, `completo: true`) and 109 `cancelado`; **0** inconsistent: never `caida` nor a
  half-written receipt, and `cancelar` + two `estado` in a row always give the same receipt.
- `tiempo_agotado` with a receipt written during the grace period → `tiempo_agotado`; the receipt stays in `salida/` unpublished.
- New guard with kill -9 to the supervisor: a worker that ignores SIGTERM + a `setsid` grandchild → dead at 3.02 s
  (grace 3), scope deleted, receipt `caida`; a worker that launches `setsid` children during the grace period → 56 children, none
  alive, at 2.91 s.
- 0.5 s margin and 8 s cap: `cancelar` over MCP with a stopped supervisor returns in 9.54–9.55 s with the receipt; `estado`
  over MCP (`esperar_s` 30) with a stopped supervisor and grace 8 → 10.81 s, `caida`. No call went over 10 s.
- D-040's `lanzar --reintentar` waits for the old scope's grace period inside the call (1.08 s with grace 1; at most
  8 s + kill): within D-025.

### Verdict of the second pass: **APPROVED**
No confirmed high or critical. N1 and N2 remain (low). Nothing from the first pass is left open.
