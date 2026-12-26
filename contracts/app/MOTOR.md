# Contract of the TALOS engine — `talos-motor/1` (DRAFT, 20-12-2026)

> Written by the session. Source: **Ale** (decided it) or **Claude** (session decision, to be confirmed). It rests on
> research U8, outside the repo (official documentation read on 20-12; **nothing tested with a key**).
> It complements `AGENTES.md` (desktop app ↔ launcher): the page does not change language; what is new goes **beneath**
> the launcher.

## 0. What it covers and why

**Ale, 20-12-2026:** the app has to work without Claude Code: whoever does not have it enters their provider's key or a
model on their machine and designs all the same. It is done with (A) an **engine of our own**, (B) **«bring your own
agent»** over MCP and (C) **the app always launches the TALOS engine**: Claude Code is no longer an engine the app
launches; whoever uses it connects it through (B) (D-230, corrected by Ale on 20-12). Like Hermes, the engine is ours and
the model is chosen; **unlike default Hermes, everything it runs goes in a sandbox** (D-130).

Three pieces, each with an owner:

| Piece | Where | Does | Never does |
|---|---|---|---|
| **Engine** | `app/electron/motor/`, separate process (`motor.cjs`, `ELECTRON_RUN_AS_NODE`) | The loop: talks to the model, runs sandboxed tools, asks for permission, keeps turns, spend and session | Showing anything; reading `cuentas.json`; choosing folder, provider or permissions |
| **Providers and accounts** | `app/electron/lanzador/proveedores.ts` (+ `proveedores.json`), `cuentas.ts` | The fixed list of providers, saving the key encrypted, checking it without spending, saying what to launch with | Talking to the model during a brief |
| **Launcher** | `app/electron/lanzador/` | Starts and stops the TALOS engine, translates its events into those of `AGENTES.md` §5, caps | Running the agent's tools |

## 1. Accounts (extends `AGENTES.md` §7) — Claude

`cuentas.json` (`talos-cuentas/1`, what is not understood is kept) accepts one more type:

```json
{ "id": "cta_1a2b3c4d", "nombre": "Qwen del trabajo", "tipo": "proveedor", "proveedor": "qwen",
  "modelo": "qwen3.7-max", "opciones": { "acceso": "francfort", "espacio": "ws-8f2c41" }, "comprobada": false }
```

- `proveedor`: an `id` from the fixed list (§2). The URL is **not** saved in the account nor given by the page: it comes
  from the list. Only `compatible` (required, with `opciones.protocolo`) and the local ones, `ollama` and `lmstudio`
  (optional, another port) carry `opciones.url`, and it is validated: http/https, without user or password, without `?`
  or `#`; the local one, only `127.0.0.1`, `localhost` or `::1`; off the machine, only https, with or without a key
  (D-240, D-265). With an address given by the page, whatever does not answer as expected is reported with a single
  text, without a code, after the timeout and two at a time (D-265). In `compatible` the address works with `/v1` or
  without it, the one that answered is saved, and `modelo` can be a path or a name in any alphabet (D-464). Region or plan: `opciones.acceso`, one of the
  `accesos` of its entry; Qwen pay-as-you-go, also `opciones.espacio` (D-237).
- `comprobada`: the provider accepted the key when it was saved; `false` if it has no call to check it without spending.
  Before saving, the launcher checks it itself; if it rejects it, does not answer or answers oddly, it is not saved
  (D-238).
- The key, separately and encrypted as today (`claves/<id>.bin`, `safeStorage`); without a secure store it is not saved.
  `local` carries no key.
- **No `motor` field: the app always launches the TALOS engine** (Ale, 20-12-2026: «we are always going to use the TALOS
  engine, forget the Claude Code option»). `clave_api` (today's, Anthropic) is read as `proveedor: anthropic`. The
  `suscripcion` account (the Claude Code session) **does not work for the engine**: Anthropic's terms only allow using
  the subscription from its own programs. It is not offered as an account to launch with; whoever wants to use it
  connects Claude Code to TALOS through «bring your own agent» (§5). Today's code that launches Claude Code is not deleted
  until the engine has done a real brief; it is no longer on the page's path.

New or changed messages (page → launcher; validated like all of them):

| Message | Carries | Returns |
|---|---|---|
| `proveedores.listar` | — | the list from §2 without secrets: `id`, `nombre`, `grupo` (`nube`, `equipo`, `otro`), `campos` it asks for, suggested `modelos`, `datos` (where they are processed, whether they train), `sin_probar` |
| `cuenta.comprobar` | `proveedor`, `clave?`, `opciones?` | `{vale, texto, modelos?, saldo?, sin_saldo?}` (`sin_saldo`: the key works but there is no balance or limit left) without spending (the call from §2); with a 10 s timeout. It saves nothing |
| `cuenta.guardar` | `nombre`, `proveedor`, `clave?`, `modelo`, `opciones?` | `{cuenta, comprobacion}`; errors `clave_no_vale` (rejected or not checked) and `sin_almacen`. Without `proveedor`, the old form (`nombre`, `clave_api`), not checked |
| `cuentas.listar` | — | besides `id`, `nombre` and `tipo`: `proveedor`, `modelo`, `comprobada` and `para_lanzar` (false, with `nota`, for the subscription and for an account that cannot be used: its key is gone, its provider is no longer in the list; those can be deleted). `interno` if `cuentas.json` cannot be read: never an empty list |
| `modelos.locales` | `proveedor` (`ollama`, `lmstudio`), `clave?` (LM Studio with authentication), `opciones?` (`url`) | `{en_marcha, texto, modelos}`; each with `en_equipo` (false if it is from the cloud: `remote_host` or `:cloud` in Ollama), `contexto` (in Ollama, not loaded, the `serving_context_length` from `/api/show` if it knows it, D-275; in LM Studio, null), `contexto_cargado`, `contexto_maximo` (the most the model takes, which is not the window it is served with, D-463), `imagenes` (null if the program does not say), size and `aviso` (D-242), also if the program says that the model does not use tools |

## 2. The fixed list of providers (`proveedores.json`) — Claude

One entry per provider, with the source of each value and `comprobado: false` until a test with a key. Shape:

```json
{ "id": "deepseek", "nombre": "DeepSeek", "grupo": "nube",
  "protocolo": "anthropic", "url": "https://api.deepseek.com/anthropic",
  "cabecera": "bearer",
  "comprobar": { "metodo": "GET", "url": "https://api.deepseek.com/user/balance", "cabecera": "bearer", "lectura": "saldo_deepseek", "fuente": "…" },
  "modelos": [{ "id": "deepseek-flash", "contexto": 1000000, "imagenes": false,
                "precio_usd_mtok": { "entrada": null, "salida": null, "cache_leida": null }, "fuente": "…" }],
  "campos": ["clave"], "datos": "China; …", "fuente": "…", "comprobado": false }
```

- `protocolo`: `anthropic` (Messages API) or `openai` (chat completions). With that the engine knows how to talk to all
  of them.
- `cabecera` (how the key goes when talking to the model and when checking): `anthropic` (`x-api-key` +
  `anthropic-version`), `bearer`, `x-api-key` or `ninguna`; and `ambas`, which is not in the list: the launcher sets it in
  `compatible` with the Messages API (D-461). `comprobar`: the call that does not spend, or `null` if the
  provider has none (it is saved «not checked»); `lectura` says how its response is read (`modelos`, `saldo_deepseek`…).
  `campos`: `clave`, `clave_opcional`, `acceso`, `espacio`, `url`, `url_local`, `protocolo`. `accesos`: region or plan,
  each with its `url` and its `comprobar` (MiniMax, Qwen).
- The code that uses it: `proveedores.ts` (`listarParaPagina`, `resolver`, `comprobarCuenta`, `modelosLocales`); for the
  engine, `Cuentas.paraElMotor(id)` gives `empezar.proveedor` and the key (§3).
- To start with: anthropic, openai, deepseek, openrouter, zai, minimax, qwen (with region and workspace), kimi, mistral,
  gemini, xai, ollama (`grupo: equipo`), lmstudio (`equipo`), compatible (`otro`: URL and protocol by hand). ChatGPT by
  subscription does **not** go in now: only with Codex, another program (research §3).
- Unknown price = `null`, never made up: the USD cap cannot be promised and that is said (§4).

## 3. Engine ↔ launcher (`talos-motor/1`) — Claude

One JSON line per message, over stdin/stdout. What the engine writes on stderr is a log, not protocol.

**From the launcher to the engine**

| `tipo` | Carries |
|---|---|
| `empezar` | `sesion`, `retomar` (bool), `proyecto`, `status`, `datos` (folder of its session), `proveedor` {`protocolo`, `url`, `modelo`, `contexto`, `imagenes`, `precio_usd_mtok`, `cabecera`, `own?`, `window_assumed?`}, `clave` (or null), `instrucciones` (system text: the TALOS skill and the profile), `herramientas_talos` {`orden`, `args`, `env`} (to start `talos-mcp` as an MCP client), `topes` {`vueltas`, `gasto_usd`}, `permisos` (`normal` \| `estricto`), `encierro` {`programa`: path of `bwrap`, `programas?` {`montar`, `path`}: program folders for the shell, D-276} |
| `mensaje` | `texto`, `fotos` [{`ruta`, `tipo`, `comentario`}] (already saved in the project by the launcher, D-190) |
| `permiso` | `peticion`, `decision` (`si` \| `no`), `motivo?`, `recordar` |
| `parar` | — cuts the response in progress; the session goes on |
| `salir` | — saves and exits with 0 (before `inicio`: without starting anything, D-272) |

The key goes only in `empezar`, over stdin: never in arguments, nor in the environment of the engine or of what it
launches.

Types of `empezar` the engine requires (`electron/motor/protocolo.ts`, `leerEntrada`; D-260) and who sets what:
- `proveedor.modelo`: not empty (the old `clave_api` goes with the first Anthropic model on the list).
- `proveedor.contexto`: an integer of 1024 or more. If the list does not carry it, the launcher asks Ollama or LM Studio
  for the model's (the loaded one or, if not, the one Ollama will serve it with, D-275), or the `compatible` server
  (`max_model_len`, or llama.cpp's `meta.n_ctx`, D-462); if nobody knows it, **32 768, assumed**, and the box
  (`cuenta.estado` → `contexto`) and a warning on launch say so. When launching with a model that Ollama has not loaded, or
  that llama.cpp is still loading, the launcher starts the engine, waits for the model (up to 290 s and 30 min) and only
  then writes `empezar`, with the real window; the messages that were waiting go once the engine says `inicio`. Stopped
  before that, it says that they were not sent (D-465).
- `proveedor.window_assumed` (optional; without it, `false`): nobody has said the window, and `contexto` is the 32 768 the
  launcher assumes. The engine stops at the same point, but does not say it as a fact (D-471).
- `proveedor.imagenes`: boolean (what the server says, if it says it; without data, `false`). `proveedor.cabecera`:
  `x-api-key`, `bearer`, `ambas` (both, D-461) or null (`anthropic` from the list is `x-api-key`; `ninguna` or without a
  key, null).
- `proveedor.own` (optional; without it, `false`): a server of the person's own, and not a provider in the cloud. The
  launcher sets it with `ollama`, `lmstudio` and `compatible`. What D-466 to D-469 say is only for those.
- `topes.gasto_usd`: **always a number**, the box's cap minus what has been spent (0 or more). Without a price the
  engine cannot watch it and says so.
- `encierro.programas` (optional; without it, none): `montar`, folders that go into the shell **read only**, and
  `path`, those that go first in its PATH (D-276). Up to 8 of each. Each one in `montar`: a clean absolute path (without
  `..`, `//` or a trailing `/`) of a folder that exists; neither it nor its real path can be or contain the home folder,
  `/home`, `/root`, `/tmp`, `/var/tmp`, `/run/user`, `/media` or `/mnt` (so not `/` either), nor be in `/proc`, `/sys`,
  `/dev`, `/run` or in `~/.config`, `~/.ssh`, `~/.gnupg` or the keyring, nor be, be inside or contain the project, the
  state folder or the session's (D-277). Each one in `path` must be in one of `montar`, in the system (`/usr`…) or in the
  project. What does not fit: `mensaje_no_valido` with `encierro.programas.montar[i]: <por qué>`. The launcher gives the
  root folder of the TALOS Python (the venv's or the `python/` of `talos setup`, not just `bin/`), the real prefix of
  its interpreter if it is outside the system, and the folder of `talos` (D-279); what cannot be mounted it does not
  give, and it says so with a warning if it is the Python.

The launcher checks the line with that same check before starting the engine. If the engine does not say `inicio` within
45 s (it waits up to 30 s for `talos-mcp`), the launcher stops it and says so in plain words: an agent never stays
«working» without an engine.

The engine does not call the model before `inicio`. That is why, stopped or crashed before `inicio` (a `bwrap` that does
not work, `sin_encierro`, which the launcher reports as `sin_motor`), no spend is recorded; and to stop it before
`inicio` the launcher kills its group without `salir` (D-261). If `salir` arrives before `inicio` anyway, the engine does
not finish starting: it does not say `inicio`, does not call the model, closes `talos-mcp` and exits with 0; what was
waiting in the queue is not done and it says so with an `error` `aviso` («No se ha leído tu mensaje…»), with how many
in `unread` (D-272). The launcher counts what it writes before `inicio`: if the engine ends before that, it says that
those messages were not sent, less the ones in `unread`; if it reads `inicio` when it has already killed the engine, it
says so of what it still held, and of the rest that it is not known whether they were read (D-475).

If the engine says `status: terminado` (the key is not valid, the context is full or, with `small_window`, the window does
not hold TALOS's instructions, D-471), it is not going to wait for a message
again: the launcher asks it to `salir` and the agent ends on the page as `terminado`, with its reason in plain words
(D-263).

The engine does not read outside the project. With the TALOS skill in the profile, before launching, the launcher puts it
in the project's `.claude/skills/talos/` if it is not there (without overwriting anything, like «New brief», D-162, but
without the template at the root) and the instructions read it from there and name that folder: that way the agent reads
its stages and copies `template/` (D-268). The files of the other skills (outside the project) still cannot be read:
only their `SKILL.md` goes in the instructions (D-248).

**From the engine to the launcher** — the same names and fields as `AGENTES.md` §5, without `agente` or `n` (the launcher
sets them): `inicio` {modelo, herramientas, mcp}, `texto_parcial`, `texto`, `usa_herramienta` {id, nombre, entrada},
`resultado` {id, error, contenido, recortado}, `permiso.pedido` {peticion, herramienta, entrada, recortada},
`permiso.retirado`, `fin_respuesta` {como, coste_usd, coste_de, tokens}, `contexto` {usado, maximo}, `status`, `error`
{codigo, texto}. `coste_de`: `precio_de_la_lista` \| `proveedor` (if the response carries it) \| `desconocido`.

## 4. What the engine does the same as today, and what it does better — Claude

- **Tools:** `leer`, `listar`, `buscar`, `escribir`, `editar`, `terminal`, `ver_imagen` and the TALOS ones over MCP
  (`talos-mcp`). No network, no other agent, no subagents.
- **Permissions (§2.3 of `AGENTES.md`):** reading inside the project and the state folder, without asking; writing and
  every shell command, asking; outside the project, the state folder for writing and the network, always denied.
  «Remember» holds for that tool and that session.
- **Sandbox:** each `terminal` command runs in `bwrap` on a working copy of the project, from which only what the
  command changed comes back, leaving out what TALOS recognises as run by other programs (D-301), with the state folder
  and the system read only, **without network** (`--unshare-net`) and without the engine's environment (neither the key
  nor the real `HOME`). Without `bwrap` it is not launched (as D-130). Improvement over today: with Claude Code, an
  approved command could reach the network. The TALOS checks go over MCP (`talos-mcp` runs outside the sandbox, launched
  by the engine): a `talos` command in the sandboxed shell cannot write to the state folder and that is said
  (`invalid_state_folder`).
- **Programs in the shell (D-276):** the folders in `encierro.programas.montar` go read only and those in `path`, ahead of
  the system PATH: that way the shell has the TALOS `python3` (with CadQuery) to write the parts and the `talos` command
  (`talos stages .`). `TALOS_STATE` inside is the state folder (read only), so that `stages` checks the receipts like the
  desktop app. If `bwrap` does not start with them and does without them, the engine keeps the ones that start, one by
  one, says so with an `error` `aviso` and the agent's instructions explain it (D-278); if it does not start without them
  either, `sin_encierro` as always.
- **Caps:** turns (calls to the model) and spend. Spend, with the tokens the provider returns and the list price; it is
  checked **before** each call with the worst it can cost (current input + maximum output). Without a price, the spend
  cap does not work: it launches with only the turn cap and that is said in the box.
- **Context:** counted with what the provider returns. At 85 % of the declared window, the engine stops and says so;
  carrying on is another agent that reads `PROJECT.md` (the skill is already made for that). Summarising on its own,
  later. If the instructions of TALOS and the first message already reach that 85 %, another agent would do the same: it
  says how to raise the window instead (D-471). The output asked for never goes over what is left of the window, except in
  the cloud when the window is only assumed; if a server of one's own refuses it all the same and says its figures, those
  are counted on from then on, up to four times in one call, and `maximo` in `contexto` can go down (D-472).
- **Empty response:** if the model finishes without text and without calls (e.g. it only thinks), the engine says so with
  an `error` `aviso` and does not save that message; what was charged counts all the same. Thinking apart from the text
  is not shown (D-274). On a server of one's own, thinking that comes inside the text is taken out of the answer and kept
  in `sesion.jsonl` (`loose_thinking`), and a tool call that comes as text is said and not carried out (D-466, D-467).
- **Session:** each message of the model and of the tools, in `datos/sesion.jsonl` (`.parcial` + rename per line);
  `retomar` reads it.
- **Provider failures:** 401/403 → it stops and says the key is not valid; 429 and 5xx → up to 3 retries with a wait;
  network cuts → the same; all with their plain text, without the key or pieces of it of 12 characters or more (D-273).
  What has already been charged is never retried without saying so. On a server of one's own, «Loading model» is waited
  for, and 300 s without a reply is asked once more (D-468, D-469). Without a key, a 403 is a refusal of the server.

## 5. «Bring your own agent» (B) — Claude

TALOS already has `talos-mcp`. In Settings, a «Use TALOS from your agent» section gives, for the open project, the
command and the MCP configuration block ready to copy (Claude Code, Claude Desktop, Codex, Hermes, Grok Build and generic),
and says what it does **not** cover: the sandbox and the permissions are those of that program, not TALOS's. The desktop
app shows the parts and the receipts the same as today, through the disk.

## 6. Unverified

Everything about the providers (URL, models, prices, key checking) is what their documentation says on 20-12. That a
small local model follows the skill. That any Nemotron, or any vLLM, SGLang, TensorRT-LLM, llama.cpp or NIM, works with the
engine: only stand-in servers that answer as their documentation and code say, 25-12 (D-460). That `bwrap` without network lets gmsh or Bambu Studio run (not tested sandboxed).
CadQuery (`import cadquery`, 2.7.0) and `talos stages .` sandboxed were tested on 21-12 with the repo's `.venv` and
`talos` compiled (D-276), and with the AppImage and the `.deb` on Ubuntu 24.04 and 22.04, with the Python of `talos
preparar` (D-305); if `bwrap` does not mount one of those folders, the engine drops it and says so (D-278).
