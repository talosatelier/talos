# Experiment B3: a long MCP call against real clients (D-008)

Question: with a tool that takes minutes, what does each MCP client do? Does it cut the call, let it live, lose
the result? It is an experiment, not product.

| Path | What it is |
|---|---|
| `servidor/` | Crate `tarea-larga` (`rmcp = "=3.12.0"`): stdio MCP server with three tools and `diagnostico` (B10) |
| `pruebas/` | Control without an agent: raw JSON-RPC client in Python 3.10, standard library only |
| `clientes/` | Scripts to run real clients (`claude -p`); the interactive session is set up separately |
| `probar.sh` | `cargo build --locked` + `cargo test --locked` + the tests in `pruebas/` |

## The two faces

- **A, `tarea_falsa(segundos=300, paso_s=5)`**: the job lives inside the server. If the request declares the
  `io.modelcontextprotocol/tasks` extension, it returns an MCP task (TTL = duration + 10 min, `statusMessage`
  «paso N de M», result in `tasks/get`). If not, it blocks until done and, if a `progressToken` arrived, sends
  `notifications/progress` at each step.
- **B, `lanzar(segundos, paso_s)` + `estado(id, esperar_s=0)`**: `lanzar` answers at once with `{"id","estado"}` and
  detaches the job into another process (`tarea-larga soltar` → `tarea-larga trabajar`, in its own session and orphaned: it is not
  a child of the server). The job writes `DIR/trabajos/<id>/estado.json` at each step. `estado` waits at most
  30 s.

## Build and run the control

```
cd experimentos/mcp-tarea-larga
./probar.sh
```

Binary: `servidor/target/debug/tarea-larga [--estado DIR] [--registro FICHERO]`. Without `--estado`, `lanzar` and
`estado` answer `isError` with `sin_carpeta_de_estado`. The control tests both handshakes: the `2026-07-28` one
(`server/discover` and `_meta` in every request) and the old one (`initialize` with `2025-11-25`).

## Real clients

Each run in a new folder **outside the repo** (the script refuses inside it): `mcp.json` with the
absolute paths, `estado/` and `registro.jsonl` are left there.

```
clientes/claude_p.sh A 300 /tmp/b3/claude-p-a-300
clientes/claude_p.sh --negociacion auto B 300 /tmp/b3/claude-p-b-300
clientes/claude_p.sh --negociacion legacy --depurar A 300 /tmp/b3/claude-p-a-300-legacy
clientes/claude_p.sh --ajustes '{"sandbox":{"enabled":true}}' --bash-diagnostico D 1 /tmp/b10/con-aislamiento
```

Face D (B10) calls `diagnostico`: where the server runs (namespaces, seccomp, `systemd-run --user --scope`) and
a detached `setsid sleep 30` that is looked up from outside by `TALOS_DIAGNOSTICO_MARCA` in its environment. Result in
`INFORME.md` §6.

Options (no variable is set unless asked for): `--negociacion auto|legacy` (`MCP_PROTOCOL_NEGOTIATION`),
`--sdk v1|v2` (`MCP_SDK_GENERATION`), `--segundo-plano-ms N` (`CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS`),
`--inactividad-ms N` (`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT`), `--tope-herramienta-ms N` (`MCP_TOOL_TIMEOUT`),
`--env VAR=VALOR`, `--depurar` (`--debug=mcp` to `depuracion.log`). It leaves `orden.txt`, `entorno.txt`, `stdout.json`,
`stderr.txt`, `codigo.txt` and `tiempos.txt`. It runs `claude` from the output folder so that it does not load the repo's
`CLAUDE.md`; the user configuration (`~/.claude`) is loaded.

Only the `mcp.json`, for another session: `clientes/generar_mcp_json.sh SALIDA_DIR`.

## What to look at in `registro.jsonl`

One line per event, with `hora` (RFC 3339, UTC) and `pid`. `hecho` can be: `arranque`; `peticion` (`metodo`,
`version_declarada`, `version_sesion`, `con_progress_token`, `extension_tareas`, `herramienta`); `notificacion`;
`paso` (`via`: `progreso`, `estado_tarea` or `ninguna`); `tarea_creada`, `tarea_acabada`, `tarea_cancelada`,
`cancelacion_pedida`, `llamada_cancelada`; `respuesta` (`duracion_s`, `entregada`, `error_envio`); `trabajo_lanzado`;
`aviso_no_entregado`; `diagnostico` (`informe`: what the tool returned); `senal`; `fin_de_entrada`; `salida`.
A SIGKILL leaves no line: the last one there is the last one it wrote. The face B job also leaves `estado/trabajos/<id>/registro.log`.

## Measured in the control (28-11-2026, rmcp 3.12.0)

- When stdin closes with a blocking call in progress, `rmcp` lets it go on for 5 s and then cancels it without writing
  an answer (`fin_de_entrada` 20:12:50.258 → `llamada_cancelada` 20:12:55.259 → `salida`).
- SIGINT, SIGTERM and SIGHUP are logged and the process dies by that same signal.
