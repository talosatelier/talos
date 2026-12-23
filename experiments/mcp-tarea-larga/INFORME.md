# A 5-minute MCP tool against real clients

Block B3 (window B), 28-11-2026. It upholds D-008. Everything in the tables comes from runs made that day on this
machine; each one left the server's log (what the client asked for, with which protocol version, whether it carried
`progressToken`, whether it declared the tasks extension, what signal it received at the end). What is only a reading of
documentation is marked **[doc]**; what was not tested, **[SV]**.

- Client: Claude Code 2.1.332, Opus model. Server: `servidor/` in this folder, `rmcp` 3.12.0, over stdio.
- Face A: `tarea_falsa`, the job lives inside the server process (an MCP task if the call declares the
  extension; if not, it blocks and reports progress).
- Face B: `lanzar` + `estado(id, esperar_s ≤ 30)`, the job runs in a separate process, in its own session, with the
  state on disk.

## 1. What happened in each client

| Client | Face | Job | What happened | Result |
|---|---|---|---|---|
| `claude -p` | A | 300 s | The call **does not declare tasks**: it blocks for 300 s. 60 progress notifications sent. Answer delivered at 300.0 s; 313 s in total, 3 model turns | **Arrives** |
| `claude -p`, 60 s cap per tool (`MCP_TOOL_TIMEOUT=60000`) | A | 300 s | At 60.0 s the client cancels the call («timed out after 60s»), with 12 progress notifications already sent. The server receives the cancellation at step 12 of 60 | **Lost** |
| `claude -p` | B | 300 s | `lanzar` answers in 0.02 s; 10 calls to `estado` (9 of 30.0 s and one of 4 s); 315 s in total, 13 model turns | **Arrives** |
| `claude -p`, 60 s cap | B | 300 s | The same: `lanzar` + 10 `estado`; 313 s | **Arrives** |
| `claude -p` that **exits before it finishes** | B | 90 s | `lanzar` and end of the command at 12 s. The server receives SIGINT; the job stays alive (child of `systemd --user`, its own session) and finishes at 90 s. A new `claude -p` command asks for `estado` and receives `hecho` with the result | **Arrives, in another session** |
| Interactive session | A | 300 s | The call **does declare tasks**: the server creates an MCP task. The client moves it to the background at once («1 MCP task»), the model's turn ends at 10 s, it polls `tasks/get` once per second (300 requests) and at the end notifies the model, which gives the result | **Arrives** |
| Interactive session that **is closed halfway** | A | 120 s | When asked to exit, the client warns: «Background work is running. The following will stop when you exit: MCP task», with three options. With «Exit and stop tasks» the server receives SIGINT, **without** a `tasks/cancel` first, and the task dies with it | **Lost** |
| Interactive session | B | — | **[SV]**: not run. They are the same normal tools as in `claude -p` | — |
| Codex | A and B | — | **[SV]**: not installed on this machine. Its per-tool cap is 60 s by default **[doc]** | — |

Control test (no agent at all, raw Python client): 25 of 25 tests and 5 Rust unit tests, repeated by
window B. It includes killing the server in three ways (closing the input, SIGTERM, SIGKILL) with a face B job
in progress: it survives all three. With face A neither process nor result is left.

## 2. What we learn

1. **Claude Code kills the stdio server with SIGINT when it finishes**: in all seven `claude -p` commands, between 2.8 and 5.3 s
   after the last answer, and when exiting the interactive session. Whatever lives inside the server process
   dies there.
2. **The MCP task only arrived in the interactive session.** In `claude -p` the discovery and the tool list
   declare the extension, but the tool calls do not. It matches its documentation **[doc]**. A server that
   only offers tasks leaves `claude -p` out.
3. **Progress notifications do not extend the client's cap.** With the cap at 60 s, twelve delivered notifications did not prevent
   the cut. The client sends `progressToken` in every call.
4. **Without touching anything, `claude -p` held a 5-minute blocking call.** It depends on the client's
   configuration: with a 60 s cap (Codex's default **[doc]**) the result is lost and the model does not know whether the
   job is still going.
5. **`estado(esperar_s = 30)` fits in every cap tested** and does not depend on the client staying alive. It costs one
   model turn per query: 13 turns for 5 minutes, against 3 with the MCP task or the blocking call.
6. **`rmcp`'s MCP task lives in memory.** Its default expiry is 300 000 ms: a 5-minute task
   would die on its own. Here it is set to the duration plus 10 minutes.
7. All the connections used protocol version `2026-07-28`, without the old handshake. The server also accepts
   the old handshake (`2025-11-25`), tested with the raw client.
8. When the input closes, `rmcp` gives the call in progress 5 s before cutting it (measured in the control).

## 3. Recommendation for D-008

**D-008 holds as it is**, with four refinements:

1. The long job lives outside the MCP server process. Tested: it is the only thing that survived the client closing.
2. The reference face is `lanzar` + `estado(esperar ≤ 30 s)`: it was the only one that worked in every case, also
   with a 60 s cap and with the client leaving. The case table against the MCP must run through this face.
3. The MCP task is an improvement for the client that declares it (it saves model turns), **not a substitute**: it has
   to rest on the same job on disk, not on `rmcp`'s in-memory task manager. Otherwise, closing the session
   loses the job. How to link `tasks/get` with the state on disk: **[SV]**, it is the adapter's work.
4. A long tool called by a client without tasks (`se_imprime` directly) must not block for more than 30 s: after
   that time it returns «in progress» with the identifier and points to `estado`. Blocking for 5 minutes worked in one client
   and was lost in the same test with the cap lowered.

Do not rely on progress notifications to keep a call alive.

## 4. What was not tested

- Codex (not installed) or any other client.
- Claude Code's default caps (about 28 h per tool, 30 min of inactivity, moving to the background after
  2 min): documentation only. Here the task moved to the background at once, not after 2 minutes.
- Face B in an interactive session, and the «Move to background and exit» option of the exit warning.
- MCP tasks with the old handshake; `tasks/cancel` sent by a real client (only with the raw client).
- That the detached process survives **inside a sandbox** (`bwrap`, Claude Code's): that is block B5.
- Jobs longer than 5 minutes, several at once, or with the machine loaded.
- How many tokens each `estado` query costs: only turns were counted.

## 5. How to repeat it

`./probar.sh` compiles and runs the control. `clientes/claude_p.sh [--tope-herramienta-ms N] A|B SEGUNDOS CARPETA`
runs a client and leaves in `CARPETA` Claude's output, its exit code, the times and `registro.jsonl`. The interactive
session was set up by hand with `tmux` and the same `mcp.json`. Details in `LEEME.md`.

## 6. Where does the MCP server run? (B10)

28-11-2026, Claude Code 2.1.332, `--model opus`. Tool `diagnostico`: what the server process itself sees
(`/proc/self/status`, `/proc/self/ns/*`, `/proc/self/cgroup`, the user bus), the result of
`systemd-run --user --scope --quiet -- true` and a detached `setsid sleep 30` that is looked up from outside by a mark in its
environment. «Machine» = the `ns` of an unsandboxed terminal on the same machine. The sandbox in (b) was enabled only for that
command with `--settings '{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false}}'`;
`failIfUnavailable` makes `claude` refuse to start if the sandbox cannot be set up, and it started.

| Run | `ns` against the machine | `Seccomp` / `NoNewPrivs` | `systemd-run` rc | Writes to state | The `sleep` survives |
|---|---|---|---|---|---|
| Raw control, no sandbox | all 7 equal | 0 / 0 | 0 | yes | yes (alive after SIGKILL to the server) |
| Raw control, `bwrap … --unshare-pid --die-with-parent` | `pid`, `mnt`, `net`, `user` different; `ipc`, `uts`, `cgroup` equal | 0 / 1 | 1, «Failed to connect to bus: No data available» | yes (mounted folder) | no: it dies with the `bwrap` |
| (a) normal `claude -p` | all 7 equal | 0 / 0 | 0 (40 ms) | yes | yes: alive 6 s after `claude` ends, child of `systemd --user`, its own session; it finished on its own at 30 s |
| (b) `claude -p` with `sandbox.enabled`, MCP server | all 7 equal | 0 / 0 | 0 (20 ms) | yes | yes: alive 3 s after `claude` ends, child of `systemd --user`, its own session; killed by PID |
| (b) same command, Bash tool | `pid` different (`pid:[4026533643]` against `pid:[4026531836]`) | 2 / 1 (`Seccomp_filters` 2) | 1, «Failed to connect to bus: Operation not permitted (…)» | not measured | not measured |

The Bash output in (b) was checked in the session transcript (the tool result), not only in what the
model answered. In both commands the server received SIGINT at the end, as in §2. It matches Claude Code's sandbox
documentation: local MCP servers run outside it **[doc]**.

**Conclusion.** Yes: with Claude Code 2.1.332 on Linux the stdio MCP server runs outside the sandbox even when it is
enabled, opens `systemd-run --user --scope`, and what it detaches survives the command; Bash, in the same command, cannot.
The MCP adapter can act as D-024's serving process in this client, as long as `claude` itself does not run inside a
container or `sandbox-runtime` (then the server inherits that sandbox, like the control's `bwrap`).

**Unverified:** that a long process inside the scope (not `true`) survives the end of `claude`; the interactive
session and `/sandbox`; managed settings; macOS; Codex and other clients; `claude` launched inside `srt` or a
container.
