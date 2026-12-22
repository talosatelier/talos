# The detached supervisor inside a sandbox

Block B5 (window B), 28-11-2026. It upholds or knocks down D-013 and D-018. An experiment by an Opus agent done outside the repo
(working folder «b5»; its logs, `logs/…`, and the binary are there, not in the repo). Window B repeated the
`bwrap-tipico` row: `talos lanzar` exits with 2 and receipt `tope_no_disponible`. The rest, from the agent, not repeated.


Binary: `origin/main` = `3e234202d310a8fa6b860b5f2331b7647d3e25d4` (`git archive … nucleo contratos`, `cargo build --locked
--offline`). Machine: Ubuntu 22.04.5, kernel 6.8, **systemd 249**, bwrap 0.6.1 (not setuid, creates userns), cgroup v2 with
`memory pids` delegated, `apparmor_restrict_unprivileged_userns=0`, `ptrace_scope=1`. srt = `@anthropic-ai/sandbox-runtime`
**0.0.83** (installed in `srt/`). The shell I measure from is not sandboxed (root namespaces): «outside» = baseline.
Executors for all rows: `turnos 4`, `memoria_max_mb 256`, `tiempo_max_s 120`. Logs: `logs/<fila>/`.

## 1. Short answer

1. **No, not as is.** In srt (what a real agent uses: always `--unshare-pid --die-with-parent` + seccomp without `AF_UNIX`)
   `lanzar` gives `tope_no_disponible` (exit 2), and with `permitir_sin_tope` the supervisor dies when the command ends (`caida`).
   In hand-made bwrap it only holds **without `--unshare-pid` and with a writable `/sys/fs/cgroup`**, and that lets the sandbox kill
   any process of the user.
2. Separately: with the user bus visible and `AF_UNIX` allowed («typical» bwrap through `--ro-bind / /`; srt with
   `allowAllUnixSockets`), `systemd-run --user --wait` from inside runs OUTSIDE: it is a full escape, not a way to detach.
3. **I recommend plan B**: the disk is still the queue, but a process outside detaches the supervisor (new command
   `talos atender`, or the MCP adapter if it runs outside); inside only `encolar` + `estado`. Prototype with the current binary +
   a shell server loop: it works in typical bwrap and in default srt (it survives, `memoria` cap). Three security conditions (§3, §5).

## 2. Table: sandbox × question

Command for each row: `bash guiones/fila.sh <b5> <fila>` (literal sandbox prefix in `logs/<fila>/orden.txt`).
`+permitir` = the same row with `"permitir_sin_tope": true`, only `tarda` (with no cap, `come_memoria` would eat the machine: it is not run).
Survival test: `tarda` 20 s launched inside; the inside command ends in < 0.4 s; outside `talos estado <id> --esperar 30`.
P4: `come_memoria` with a 256 MiB cap, (a) launched inside and waited for outside, (b) launched and waited for inside.

bwrap base = `bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net` + mounts. Literal of `bwrap-tipico`
(followed by `--chdir <b5>/run/<fila>/trabajo <b5>/bin/talos lanzar <peticion>`):

```
bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --unshare-pid --die-with-parent \
  --ro-bind <b5>/bin <b5>/bin --ro-bind <b5>/guiones <b5>/guiones --bind <b5>/run/bwrap-tipico <b5>/run/bwrap-tipico
```

srt: `srt --settings <b5>/run/<fila>/srt-ajustes.json -c '<talos> lanzar <peticion>'` with
`{"network":{"allowedDomains":[],"deniedDomains":[]},"filesystem":{"denyRead":[],"allowWrite":["<b5>/run/srt-defecto"],"denyWrite":[]},"ripgrep":{"command":"<claude>","argv0":"rg"}}`.

| Row | Flags on top of the base | P1 `lanzar` inside | P2 does it survive? | P3 write / see | P4 cap |
|---|---|---|---|---|---|
| `base` (no sandbox) | — | Yes. Exit **75**, `corriendo`, scope `talos-….scope/sup` | **Yes**: supervisor alive at 0 s and 3 s; outside exit 0, `pasa`/`hecho` «Done in 20.03 s.» | Yes / yes | **Yes** (a and b): exit 2, `no_evaluable`/`memoria` «The job went over the 256 MiB memory cap and the system stopped it.» |
| `bwrap-tipico` | `--unshare-pid --die-with-parent` | **No.** Exit **2**, receipt `rechazado`/`tope_no_disponible` «The 256 MiB memory cap could not be set: a user systemd scope was not opened.» `registro.log`: `Failed to connect to bus: No data available` | **No** (`+permitir`): exit 75 `sin_tope: true`, supervisor already dead at 0 s; outside exit 2 `no_evaluable`/`caida` «The job's supervisor died without writing the receipt.» | Yes (folder mounted rw) / outside sees the inside job (and in `+permitir` closes it as `caida`); inside sees what is outside (exit 0 `pasa`) | No: `tope_no_disponible` |
| `bwrap-sin-pid-ni-die` | — | Halfway. Exit 75 `en_cola`; the scope **is** created; the supervisor: «could not create …/talos-….scope/sup: Read-only file system (os error 30)» ⇒ `rechazado`/`tope_no_disponible` «The 256 MiB memory cap could not be set on this machine.» | **Yes** (`+permitir`): alive 0/3 s, `pasa`. Supervisor and worker: the machine's pid ns, the sandbox's mnt/net ns, cgroup `talos-….scope` | Yes / yes | No: `tope_no_disponible` |
| `bwrap-solo-die` | `--die-with-parent` | Same as the previous one | **Yes** (`+permitir`), the same | Yes / yes | No |
| `bwrap-solo-pid` | `--unshare-pid` | **No**, like `bwrap-tipico` (`No data available`, exit 2) | **Yes** (`+permitir`): alive, `pasa`; bwrap's init (parent of the supervisor, pid 543260) stays alive and everything stays in the sandbox's pid/mnt/net | Yes / yes | No |
| `bwrap-tipico-run-user` | typical + `--bind /run/user/1000` | **No**, identical to `bwrap-tipico`: mounting the bus changes nothing (it was already visible through `--ro-bind / /`; what breaks it is the pid ns) | — | Yes / yes | No |
| `bwrap-sin-pid-cgroup` | `--die-with-parent --bind /sys/fs/cgroup` | **Yes.** Exit 75 `corriendo` | **Yes**: alive 0/3 s, `pasa` 20.03 s; supervisor in `…scope/sup`, worker in `…scope/trabajo`; the machine's pid ns, **the sandbox's mnt/net ns** (they stay sandboxed after bwrap exits) | Yes / yes | **Yes** (a and b): `memoria` |
| `bwrap-estado-ro` | typical, `run/<fila>` ro and only `trabajo/` rw | **No.** Exit **3** `error`/`fallo_interno` «The job could not be written to disk: Read-only file system (os error 30)» | — | `estado` inside with no receipt yet: exit 3 `fallo_interno` «The job could not be checked: Read-only file system (os error 30)». With the receipt already written: exit 0 (plan B `ro`) | — |
| `srt-defecto` | settings: empty network, `allowWrite: [run/<fila>]` | **No.** Exit 2 `tope_no_disponible`; log: `Failed to connect to bus: Operation not permitted (consider using --machine=<user>@.host --user to connect to bus of other user)` (seccomp) | **No** (`+permitir`): `caida`, «The job's supervisor died without writing the receipt.» | Yes (it passes `TALOS_*`) / yes | No |
| `srt-unix` | + `network.allowAllUnixSockets: true` | **No.** Exit 2; log: `No data available` (now it is the pid ns) | **No** (`+permitir`): `caida` | Yes / yes | No |
| Plan B `bwrap-tipico` `rw`/`ro` | typical; `run` ro, `cola/` and `trabajo/` rw (+ `estado/` rw in `rw`) | Inside `encolar`: exit 75 (answer from the outside `lanzar`: `corriendo`/`en_cola`) | **Yes**: alive 0/3 s, `pasa`. Supervisor and worker run **outside** (the machine's pid/mnt/net) | `estado` inside while it runs: `rw` exit 75 `corriendo`; `ro` exit 3 `fallo_interno` (RO). With a receipt: 0 in both | **Yes**: `memoria` |
| Plan B `srt-defecto` `rw`/`ro` | `allowWrite: [cola, trabajo(, estado)]`, `denyRead: [b5/secreto]` | The same: exit 75 | **Yes**, the same | Same as above | **Yes**: `memoria` |

Why (read and measured):
- **pid ns ⇒ no scope.** Measured: `No data available` appears in every row with `--unshare-pid` and in none without it; without a pid ns
  the scope is created. Explanation (from memory of systemd's code, **unverified** in its source): systemd-run 249 goes through
  `$XDG_RUNTIME_DIR/systemd/private`, checks the peer with `SO_PEERCRED`, and from another pid ns the peer's pid arrives as 0 ⇒
  `ENODATA`. Also measured: with `--wait` (which goes through the user bus) it **does work** inside the pid ns (§3: escape).
- **A scope takes nobody out of the sandbox.** `--scope` puts the same process in another cgroup: it stays in the inside pid/mnt/net ns.
  That is why, even with the scope, whether it survives is decided by bwrap.
- **Who kills:** measured, only `--unshare-pid` **and** `--die-with-parent` together. Each one on its own does not kill a grandchild with
  `setsid` (rows `solo-pid`, `solo-die`, `sin-pid-ni-die` with `+permitir`). Mechanism deduced, unverified: bwrap's init
  dies with its parent and the pid ns falls with it.
  srt always sets them: `dist/sandbox/linux-sandbox-utils.js:2891` (`['--new-session', '--die-with-parent']`) and `:3039`
  (`--unshare-pid`, comment: «If we don't have --unshare-pid, it is possible to escape the sandbox»). There is no setting to remove them.
- **Stuck receipt (D-021):** after `tope_no_disponible` inside, `talos lanzar` of the same request OUTSIDE returned the same receipt
  (exit 2, same id). A sandboxed agent leaves that request poisoned for the person. Also, `que_si_funcionaria` suggests
  `permitir_sin_tope: true`, which inside srt ends in `caida`.
- An accepted `lanzar` exits with **75**, not with 0 (D-022 is still to do). No path failed because of length (base of 88 characters; the
  longest ~250).

## 3. What has to be mounted or allowed, and what door it opens

| What | What for | Door it opens (measured) |
|---|---|---|
| User bus visible (`/run/user/<uid>/bus`) + `AF_UNIX` allowed | `systemd-run --user` (scope or service) | **Full escape.** `escape.sh`: `systemd-run --user --wait …` from inside runs with the machine's pid/mnt/net and writes to a folder that does not even exist inside. It happened in `bwrap-tipico`, `bwrap-sin-pid-cgroup` and `srt-unix`; `srt-defecto` blocks it («Operation not permitted»). **«Typical» bwrap leaves it open by accident** (`--ro-bind / /` exposes `/run/user`; `connect()` does not need a writable mount): with hand-made bwrap `/run/user/<uid>` has to be covered (e.g. `--tmpfs /run/user/<uid>`; unverified) |
| Removing `--unshare-pid` | So that the scope is created (and does not die with `--die-with-parent`) | It sees the machine's ~570 processes and their commands (`cmdline`); **it can kill any process of the user** (`proc_sin_pid.sh`: `kill` of an outside `sleep`, exit 0, it died). Outside `environ`: `Permission denied` (the userns stops it). Not possible in srt |
| Writable `--bind /sys/fs/cgroup` | So that the supervisor creates `sup/` and `trabajo/` and sets the cap | `cgroup.kill` and `cgroup.subtree_control` of `app.slice` and `cgroup.procs` of `user@1000.service` writable from inside (`test -w`, **not executed**): kill all the user's apps in one go (the agent's terminal too) or escape its scope and its cap |
| State folder with write access | `lanzar` (creates `trabajos/<id>`) and `estado` with no receipt (opens `cierre.lock` with O_RDWR\|O_CREAT) | Inside, `estado.json` can be forged, and a `talos estado` from OUTSIDE trusts its `grupo`: `victima.sh` forged inside a «running» job with `grupo` = the scope of a `sleep` of mine; the outside `estado` wrote its `cgroup.kill` and the `sleep` died (alive before, not after; receipt `caida`). The same would happen with `pid`/`arranque` and `kill(-pid)` (not tested). And the supervisor takes the `argv` from `estado.json` (`supervisor.rs:170`) |
| Plan B: only `cola/` with write access, `estado/` read-only | Leave the request; read the receipt | What goes into the queue is run by the outside process: (1) only commands from the executors file **outside**, which must not be writable from inside; (2) a fixed base folder of the serving process, never the request's; (3) **D-023 not done**: the input `../../../secreto/clave.txt`, invisible inside («No such file or directory», also with `denyRead` in srt), was read by the outside `lanzar` and its sha256 came out in the receipt, equal to the real one (`recibo_invalido`, but with `entradas[0].sha256` = the secret's). A real worker would open `carpeta_base/ruta` and read the content (deduced) |

Plan B with today's binary: **mounting the queue with write access is enough** if there is a serving process outside (the prototype is a shell loop
that does `talos lanzar` for each request, `guiones/planb.sh`). Without one, no: the binary has no «queue without
detaching» command (see §5). With `estado/` read-only, `estado` inside only answers once there is a receipt.

## 4. Times (median of 10, ms; the 10 values in `logs/<fila>/resumen.tsv`)

| Row | Empty command (`true`) | `lanzar` | `estado` (finished job) |
|---|---|---|---|
| base | 2 | 23.5 | 3 |
| bwrap-tipico | 13 | 40.5 ⚠ | 17 |
| bwrap-sin-pid-ni-die | 7.5 | 40.5 ⚠ | 9 |
| bwrap-solo-die | 14 | 40.5 ⚠ | 8.5 |
| bwrap-solo-pid | 10.5 | 40 ⚠ | 15 |
| bwrap-tipico-run-user | 14 | 39 ⚠ | 16.5 |
| **bwrap-sin-pid-cgroup** (works) | 18 | **35.5** | 9 |
| bwrap-estado-ro | 12.5 | 9.5 ⚠ | 9 ⚠ |
| srt-defecto | 256 | 269.5 ⚠ | 259 |
| srt-unix | 271.5 | 288 ⚠ | 275 |
| Plan B bwrap `rw` / `ro` | — | queue 56.5 / 76.5 | 14.5 / 9 |
| Plan B srt `rw` / `ro` | — | queue 309.5 / 313 | 259 / 267.5 |

⚠ = failure path (`tope_no_disponible` or `fallo_interno`), not a `lanzar` that detaches. Reading: bwrap adds ~6–15 ms per
command; **srt adds ~250 ms per command** (cause not measured: it starts proxies and a second namespace), to both `lanzar` and `estado`. In plan B,
queueing = writing + the serving process polling every 20 ms + the outside `lanzar` (~23 ms). Machine with another window running tests:
high variance (e.g. base `lanzar` 11–52 ms).

## 5. What it asks of the core

If D-013 is kept as is, nothing fixes it inside srt: a process detached inside dies with the command, whatever
`lanzar.rs::soltar_supervisor` (l. 357) does. The only way out through systemd is a **service** (`systemd-run --user` without `--scope`, through
the bus), which is the escape of §3: ruled out. For plan B:

1. `talos/src/main.rs::intentar` (l. 65): new commands `encolar` (inside) and `atender` (outside; one pass or in a loop).
2. `talos-nucleo/src/lanzar.rs::lanzar` (l. 37): split «accept» (validate, fingerprints, id, `crear_trabajo` l. 121, `orden_desconocida`)
   from «detach» (`soltar_y_esperar`, l. 163 and 177). `encolar` = accept and exit with the job in a new phase.
3. `talos-nucleo/src/trabajo.rs::Fase` (l. 23): `Pendiente` (visible as `en_cola`, exit 75).
4. `talos-nucleo/src/consulta.rs::revisar_supervisor` (l. 109): today «free lock + no receipt» ⇒ `caida` («it never got to
   start» if `Lanzando`). With `Pendiente` it must stay queued (at most, expire if there is no serving process within N s).
5. `atender`: walks `trabajos/*/estado.json` in `Pendiente`, takes `cierre.lock`, **rereads its own executors file**
   (not the `ejecutor` stored in `estado.json`, which someone inside wrote), recomputes the id from `peticion.json` with that
   version and rejects if it does not match, applies D-023 (`..` and links) against a base folder of its own, and calls `soltar_y_esperar`
   (private today, l. 299).
6. `talos-nucleo/src/supervisor.rs::Supervisor::correr` (l. 170): the `argv` comes from `self.estado.ejecutor` (from disk). Have it come
   from the executors file of whoever detaches.
7. `talos-nucleo/src/consulta.rs::matar_restos` (l. 173), `matar_si_colgado` (l. 184) and `cancelar` (l. 216): before writing
   `<grupo>/cgroup.kill` or doing `kill(-pid)`, check that `grupo` is a `talos-*.scope` of the user's delegated tree (the
   rule of `grupo.rs::Grupo::preparar`, l. 49). It also holds without plan B: today anyone who writes to the state folder
   gets an `estado` to kill whatever of the user's they want (§3).
8. `talos-nucleo/src/disco.rs::abrir_para_cerrojo` (l. 81): opens O_RDWR|O_CREAT. For `estado` O_RDONLY would be enough (`flock` does not
   need write access) and then `estado` inside would work with a read-only folder (unable to close, which is right).
   **Unverified** with the binary: I have not changed the core.
9. `talos-nucleo/src/recibos.rs::CodigoNucleo::que_si_funcionaria` (l. 83): for `tope_no_disponible` say «launch outside the
   sandbox» before `permitir_sin_tope`. And `lanzar.rs` l. 85 + D-021: decide whether a `tope_no_disponible` due to the
   environment is stored (today it stays stuck).

## 6. What I have not checked

- **Claude Code's sandbox** (Bash sandbox mode) and Codex's: not measured. Claude Code uses sandbox-runtime, but its
  version and flags may not be those of srt 0.0.83.
- That the TALOS MCP adapter runs outside the sandbox in Claude Code (MCP servers do not go through the Bash sandbox):
  unverified. If so, the MCP itself would be plan B's natural serving process.
- systemd ≥ 25x (it may pass the scope through a pidfd and change the `ENODATA`), Ubuntu 24.04 (`apparmor_restrict_unprivileged_userns=1`),
  other distributions, setuid bwrap or ≥ 0.8, containers (Docker, `enableWeakerNestedSandbox`), macOS.
- `cancelar` and `tiempo_agotado` launched inside; the `nieto` mode; `come_memoria` with no cap (deliberately not run).
- The writable cgroup doors: only `test -w`, not executed. `kill(-pid)` with a forged `pid`: not tested (it was with `grupo`).
- `--tmpfs /run/user/<uid>` as a cover for the bus in bwrap: not tested.
- Plan B only as a shell prototype (20 ms polling, one serving process): no races between two serving processes, no crashed serving process, and no
  systemd `.path` unit as a daemonless serving process (it would touch the user's systemd configuration).
- That the parent of the surviving supervisor in `bwrap-solo-pid` (pid 543260) was bwrap's init: deduced, not checked.

## Files

- `guiones/comun.sh` (tests), `fila.sh` (rows), `planb.sh` + `dentro_encolar.sh` (plan B), `dentro_lanzar_y_esperar.sh`,
  `escape.sh`, `victima.sh`, `proc_sin_pid.sh`. All of them receive the b5 folder as an argument; srt needs `SRT_RG=<binario de rg>`
  (on this machine `rg` is a shell function over the Claude Code binary, invoked with argv0 `rg`).
- `logs/<fila>/resumen.tsv` (one line per test), `*.registro.log`, `*.ns-*.txt` (namespaces), `logs/0*-*.log`
  (diagnostics by hand), `logs/99-restos.log` (close: no process or scope of mine alive, 185 jobs, all with a receipt).
