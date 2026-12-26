# Contract v3 of the desktop app — «the app is in charge»: live agents (DRAFT)

> Copy in the repo since 19-12-2026 (before, it was only on Ale's machine). The code cites it as
> `ventana-agentes-v3`. The overall picture is in `docs/esquema.md`.
>
> **What changes from v2 to v3 [U7, 20-12-2026]** (only additions; a v2 history is still read): each photo in `fotos[]` carries
> `comentario`; `persona.mensaje` carries `adjuntas`; new message `foto.leer`. A message's photos are saved in the project
> (§4, D-190).

4-12-2026, night. Written by the session (Fable). Source of each item: **Ale** (asked for it) or **Claude** (session
decision, to be confirmed). It rests on test C0 (note `57` of the earlier research and its test folder, outside the
repo): what is marked [tested] ran there; the rest is design not executed. **It does not replace the v1 contract**
(`README.md` in this folder): the `talos-ventana` server stays read only and does not change.

**Up to date with the launcher (5-12, morning):** the session read the 17 questions of the U5a agent (`DUDAS-agentes.md`)
and brought here what the launcher implemented, marked [U5a]. What the session decides differently from what was
implemented is marked **[cambia]** and goes into the launcher's round of fixes.

## 0. What it covers

What Ale asked for (4-12): that «New agent», «New brief», the «+» and the input box work; several agents at once, each
with its account and its task, watching them work; and **customising each agent**: its role (from a list or its own), a
panel of how it has to act, and choosing its hooks, its fixed instructions («steerings») and its skills. Photos with the
message. (Voice: outside this contract, §9.)

## 1. Who does what (Claude)

- **The launcher always launches the TALOS engine** (`talos-motor/1`, MOTOR.md §3; D-230 corrected by Ale on 20-12-2026,
  D-243): a separate process that talks to the chosen account's model and runs sandboxed in `bwrap`. It gives it
  everything in `empezar` (project, state folder, provider and key, profile instructions with the whole skills,
  `talos-mcp` with `--root`, caps, permissions and `bwrap`), translates its events into those of §5, passes it the
  permissions through the same card (with the same rules: outside the project and writing to the state folder are denied
  on their own; what is remembered the launcher remembers) and stops it with the same ladder (first `salir` through its
  input). If the launcher dies or freezes, a separate watchdog (`vigia.cjs`) stops the engine.
  **What follows in this point is the Claude Code path**, which is still in the code but off the page's path (D-243):
  Claude Code is used with TALOS from Settings → «Use TALOS from your agent» (MOTOR.md §5).
- **The launcher (Claude Code path, off the page)**: a module of the Electron main process (`app/electron/lanzador/`),
  the only one that starts agents. **It does not use the Claude Agent SDK** (its licence is «all rights reserved» and it
  does not enter the repo: D-006, D-084; corrected on 5-12): it talks to the `claude` program **installed on the machine,
  unmodified**, as a separate executable, through its JSON input and output stream [tested in note 57, launch 7; the
  permissions through the documented route, in brief U5a]. The page (what is painted) never starts anything: it only
  sends and receives the messages of §4 and §5 through a channel of the Electron bridge.
- The contract is written as **messages**, as if the launcher were another process: that way it can leave Electron later
  (agents that outlive the window) without touching the page.
- **TALOS reaches the agent as an MCP server per launch** (`talos-mcp`, the repo's), with the project folder and the
  state folder the desktop app has open. The desktop app keeps reading the results through the v1 server: what the agent
  does appears in the columns through the usual events.

## 2. Security (what the agent reads may try to give orders; the page is not to be trusted)

1. The page is isolated (no Node, with `contextIsolation` and `sandbox`); the bridge exposes only the messages of §4.
   The launcher **validates each message** (shape, sizes, identifiers) and rejects the rest with `mensaje_no_valido`.
2. **The page does not freely choose** any of this; the launcher sets it:
   - the working folder: the open project's (or a working subfolder the launcher creates inside);
   - the executable, the environment, the MCP servers (only those in the §6 catalogue) and the hooks (only those in the
     catalogue);
   - the permission mode: **never** the one that skips permissions. There is no message to ask for it.
3. **The agent's permissions** (Claude; adjustable per profile within these limits):
   - without asking: reading inside the project and the state folder, and the TALOS commands over MCP;
   - **the state folder is read and not written** [U5d, D-161]: the jobs and the receipts it is cross-checked with are
     there. The write tools are denied without asking, also through a link. Limit: a shell command the person approves
     runs with whatever Claude Code's sandbox allows it, and `talos` needs to write there;
   - asking (the desktop app shows what it wants to do and with what): writing or deleting inside the project, and
     **every** shell command; «remember in this session» holds only for that tool and that session;
   - always denied: reading or writing outside the project and the state folder, network, touching Claude Code's
     configuration, and launching another `claude`, subagents, scheduled tasks and `Monitor` (they would spend outside
     the account).
   - «Remember in this session» [U5a]: holds for that tool while that agent lives in this opening of the app (also after
     stopping and continuing); when the session is resumed in another opening it asks again. The agent's questions are
     never remembered. Nor does it hold for a command that names `claude` or for a trimmed input (§5).
   - **The defence against «another `claude`» is isolation, not filtering by name** [measured]. With «remember», a
     command that does not write the word (base64, a wildcard, a link, a script) launches another `claude` without
     asking. It does not spend from the account because it does not see it: the agent always starts with
     `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` (requires `bubblewrap` and `socat`), which removes the key from the environment
     and hides the session from what runs in its shell. The filter only serves so that the person sees it when it is
     written. Removing that variable means being able to spend outside the account again (D-130).
   - **Known limit of «network denied»** [U5a, measured]: `WebFetch` and `WebSearch` are denied, but a shell command the
     person says «yes» to (a `curl`) reaches the network. Really closing it needs Claude Code's sandbox, not tested. Until
     then the desktop app says so when asking for the shell permission.
   - An unanswered request **waits** (it never expires into «yes») [tested: the agent waits]; the desktop app shows it at
     the top until it is answered. The answer carries the request's identifier.
4. What the agent says is painted as **text** (simple sanitised formatting; no HTML or links that open on their own).
   Tool results, trimmed and as text.
5. **Caps** in the launcher: agents at once (**two per project at most** [U5d, D-160]; `ajustes.json` can lower it, not
   raise it; those waiting for a message also count, and the third does not start: the text says which ones are running
   and what to do), estimated spend and turns per agent, message size (200 KiB of text, counting the photos' comments;
   8 photos of up to 5 MiB, PNG/JPEG/WebP checked by their first bytes, each with a comment of up to 2000 characters),
   output of 32 000 tokens per response. Past a cap: error `tope`, it is not launched.
   With a cap T, what is charged does not exceed **T plus the call in flight**: measured with T = 1 USD against a fake
   API, 2.56 USD with a 200 KiB message; with the 1 M window almost full, 9.48 with the default (opus, subscription) and
   18.09 with fable. For a response that ends without stating its spend it is not known what it cost: all that was left of
   the cap plus a call like the most expensive seen in the session is recorded, and the session stays read only. **It is
   not a bound** [measured]: if it was the most expensive call of all, what is charged is more (16.84 with the account at
   1.30), and the desktop app says so. Two cases where it does not hold, in `DECISIONS.md` D-100.
6. **Isolated from the personal configuration** (Claude): each agent starts **without** reading the user's or the
   project's settings on its own (`settingSources: []`); all it loads is what its profile chose (§6). Reason [tested]:
   otherwise, under `~`, `~/.claude/CLAUDE.md` and its rules (7 483 tokens) slip in even if not asked for.

7. **What the sandbox leaves behind is removed** [U5a, measured]. Claude Code, sandboxed, puts empty files
   (`package.json`, `.npmrc`, `.env`…) where they are missing in the project, in its `.git` and in the home folder, adds a
   block to `.git/info/exclude` and does not remove them. The launcher records on disk, **before** starting, what was
   there; when the last agent of that place leaves (or on reopening, if the app crashed), it removes only what is new, is
   on the measured list, measures 0 bytes and nobody has touched. Never something that was already there nor what is on
   the other side of a link. With content, only two: `.git/commondir` (1 byte) and `~/.config/git/ignore` (23), if they
   were not there, carry byte for byte what Claude Code writes and nobody has touched them; a `worktree`'s `commondir` is
   not checked. `~/.config/git` and `~/.config`, if they were not there either and are left empty. Whatever is doubtful is
   left and said (`agente.error` `aviso`). If the person already had their `ignore`, Claude Code adds a line to it, and
   there it stays.
   What is born between when it is about to be launched and its first line belongs to an agent; an empty folder or file
   from afterwards belongs to the person (except the read-only holes of a command), also if another agent arrives later or
   if recording it failed. If it is cut before that line, what was born within 10 s counts: there an empty file of the
   list made by the person cannot be told apart, and it is removed.
   From `info/exclude` exactly the block the agent wrote is removed: a line of the person after it stays, even if it is a
   name on the list, and is not joined with another. The new file is written whole next to it, with its own name, and put
   on top with the same permissions; if the person's changes meanwhile, it starts again, and if it does not stop, it is left
   and said. If it is a link, a pipe or has another name on the disk (hard link), or if someone has changed the block, it
   is not touched; and it is said if it may have Claude Code lines.
   Each agent has its temporary folder, in the app's data folder (`t/`; in the system's only if the path gets very long),
   which is deleted when it leaves; if something with content is left, it stays and is said.
   **While it works they are still there**: in a project without `package.json`, `node fichero.js` and `npm` fail
   (`node fichero.mjs` and `git` do not), and a new `package.json` is ignored by `git` until the agent leaves. They are not
   removed earlier because the protection drops [measured]: with two agents at once, one's command could write to
   `package.json`, `.npmrc`, `.env` or `.git/config.worktree` when the other's finished.

## 3. Life of an agent

- States: `arrancando` → `trabajando` ⇄ `espera_permiso` / `espera_mensaje` → `terminado` | `parado` | `muerto`.
  Final ones [U5a]: `terminado` = the person closed it or the process ended on its own with 0; `parado` = the app's
  closing stopped it; `muerto` = it stopped on its own with an error, or it was an orphan killed at start. All three can
  be resumed, unless they reached their cap (also because of what was not known: §2.5).
- **Only one window launches** [U5a]: a lock in the data folder (pid and start time); a second TALOS window does not
  launch (`ocupado`) nor kill the first one's agents.
- **The agent belongs to a project.** It is listed, written to and resumed only with that project open. With an agent
  working, the project or the state folder cannot be changed: the reason is given. Those at rest are closed on changing,
  and their session is resumed on returning. If the project changes while launching, none starts (`ocupado` or
  `no_existe`).
- **If the launcher dies or freezes for more than 5 s, the relay stops the agent and its group**; on returning it is left
  in `espera_mensaje` or `muerto`, with the reason. Also:
  - the launcher records each agent (pid, process start time, session, folder) in a log in the app's data folder, before
    using it;
  - on closing the app: `interrumpir` → 3 s → SIGTERM → 2 s → SIGKILL, to all of them. **On closing the window with
    agents halfway it asks first** [U5d, D-163]: which ones, that they stop, and that their session is saved. If what stops
    the app is a system signal (shutting down the machine), it does not ask: they stop all the same;
  - on start: it reads the log, kills those still alive (checking pid **and** start time, so as not to kill another
    process) and shows them as `muerto`, with «resume».
- **Resume** [tested]: a cut session is continued with its identifier; the history is read from the disk without
  launching anything.
- **Message while it works** [measured]: during a tool it enters the same response, with a single `fin_respuesta`; while
  it writes, in the next one; on stopping, what was not read is warned with `agente.error` `aviso`. With background
  commands there may be a `fin_respuesta` without a message from the person; that is how the «without stopping it» notes
  Ale asked for go. **Stop** cuts the response in progress [tested]. Measured in U5a: the interruption ends the response
  **and the process** (it exits with 0); the agent is left in `espera_mensaje` with the same identifier and the next
  message restarts it resuming its session. For the page nothing changes: the session is still alive.
- The launcher saves each session's stream on disk (one line per event, numbered): if the page reloads, it asks for
  `sesion.historial` and continues from its number.

## 4. From the page to the launcher

All requests carry a request `id` and receive `ok` with their data or `error {codigo, texto}`.

| Message | Carries | Returns |
|---|---|---|
| `agente.lanzar` | `cuenta`, `perfil` (or the §6 fields loose), `encargo` (text), `fotos[]`, `modelo`, `esfuerzo`, `topes`, `preparar` [U5d] | `agente`, `sesion` |
| `agente.mensaje` | `agente`, `texto`, `fotos[]` (a Claude Code command, `/clear`…, → `mensaje_no_valido`; a path goes through) | `ok` |
| `agente.parar` · `agente.cerrar` | `agente` | `ok` |
| `agente.retomar` | `sesion`, `cuenta` | `agente` |
| `agentes.listar` | — | live ones and saved sessions of the project; each pending one with `entrada` and `recortada`, as in `permiso.pedido` |
| `sesion.historial` | `sesion`, `desde` | numbered events |
| `foto.leer` [U7] | `sesion`, `n` (the number of the `persona.mensaje`), `foto` (from 1) | `tipo` and `datos`, or `falta` (`no_esta` \| `cambiada`) |
| `permiso.responder` | `peticion`, `decision` (`si` \| `no`) [U5a], `motivo`, `recordar_en_sesion` | `ok`; a `si` to a trimmed one → `mensaje_no_valido` |
| `pregunta.responder` | `peticion`, `respuesta` | `ok` |
| `cuentas.listar` · `cuenta.estado` · `cuenta.uso` | `cuenta` | plan, whether there is a session, how much is left. With the engine: `cuentas.listar` does not give the Claude Code session; `cuenta.estado` gives `tipo: 'proveedor'`, `proveedor`, `modelo`, `sesion: true`, `gasto` {`de`: `precio_de_la_lista` \| `proveedor` \| `desconocido`, `texto`}, `contexto` {`tokens`, `de`: `lista` \| `equipo` \| `servidor` (a `compatible` server says it, D-462) \| `supuesto`, `texto` (only if assumed, or if it is known when launching)} (D-260) and `falta` if it cannot launch (D-245) |
| `talos.conexion` [M3] | — | how another program starts `talos-mcp` for the open project: `orden`, `args` (with `--root`), `env` (`TALOS_STATE`), `proyecto`; `no_existe` without a project, `sin_talos` without talos-mcp. **It does not go to the launcher**: the main process answers it (D-247) |
| `cuenta.guardar` [U5a] | `nombre`, `clave_api` | `cuenta`, or `error` if the machine has no secure store (§7). With `proveedor`, the form of `MOTOR.md` §1 [M2] |
| `proveedores.listar` · `cuenta.comprobar` · `modelos.locales` [M2] | see `MOTOR.md` §1 | the fixed list, the check without spending and the local models |
| `equipo.memoria` | — | `{ram_bytes, graficas}`: the main memory and each graphics card with `nombre` and `memoria_bytes`, from `nvidia-smi` and the AMD driver's files; null is «unknown», and `graficas: []` is «looked at, there is none». Read once per session of the app; nothing goes out |
| `cuenta.borrar` [U5a] | `cuenta` (all but the subscription) [M2] | `ok` |
| `catalogo.listar` | — | roles, fixed instructions, skills, hooks and MCP that can be chosen (§6) |
| `perfiles.listar` · `perfil.guardar` · `perfil.borrar` | profile | `ok` |

**The photos [U7, D-190].** Each element of `fotos[]` is `tipo`, `datos` (bytes) and `comentario` (may be missing). Before
sending anything, the launcher saves them in the project: those of a brief (`preparar`) in `brief/photos-<fecha>-<hora>/`,
which is where the skill expects the references and what its sign-off covers; the others in `photos/<fecha>-<hora>/`, so as
not to touch a sign-off already given. Inside, `foto-1.jpg`… and `comments.txt`. The folder is always new (it does not
overwrite anything), appears whole or does not appear, and is not written through a link. If they cannot be saved, nothing
is sent (`interno`, with the reason); if the message does not go out, they are removed. The agent receives, **before each
image**, a text with its number in the message, where it is saved and, in quotes, what the person says about it; at the
end, the message's text. Claude Code (2.1.353) respects that order if it is at rest; if it is working it joins the texts
and puts the images after them, in their order: hence the number. The page does not give paths: it asks for a photo by its
event (`foto.leer`), and if the file is not the one that was sent (SHA-256 fingerprint), that is said and it is not shown.

The `topes` of `agente.lanzar` **[U5c]** — `gasto_usd`: more than 0 and up to 50 (default 5); `vueltas`: an integer from 1 to 200 (default 40).
The person chooses them before sending; above the maximum, error `tope`, and malformed, `mensaje_no_valido`: it is not
launched. An agent already launched **keeps its own**: no message changes them and
`agentes.listar` does not state them; to carry on with more, another one is launched.

`preparar: true` **[U5d, D-162]** (sent by «New brief»): before starting, what the agent needs and is missing is put in
the project: the skill in `.claude/skills/talos/` and its template's contents at the root. **It does not overwrite
anything**: what is already there is left and said (`agente.error` `aviso`). If it cannot, it is not launched. Every agent,
with or without `preparar`, finds `talos` in its PATH and uses the same state folder as its `talos-mcp`. `agentes.listar`
says of each live one whether it has `proceso`: those are the ones that count for the cap.
`cuenta.estado` carries `falta` {codigo, texto} if something on this machine would prevent launching (the sandbox, TALOS
not prepared): the box says so before the brief is written.

Errors: `mensaje_no_valido`, `no_existe`, `tope`, `sin_sesion` (the account has no session started; with the engine, also
the Claude Code one, which is not offered, and an account without a key), `sin_claude`
(Claude Code is not installed, is older than 2.1.353 or lacks `bubblewrap`: the text says what to install; only on the
Claude Code path), `sin_motor` (the TALOS engine is missing from the installation or `bwrap` from the machine: the text
says what to install) [M3], `sin_talos` (§6) **[cambia]**, `ocupado`, `interno`;
and only from `cuenta.guardar` with a provider [M2]: `clave_no_vale` (the provider rejects it or it could not be checked)
and `sin_almacen`.

With the engine, `agentes.listar` says `sin_precio: true` of the agents and sessions whose model has no price on the list;
their `coste_estimado_usd` is null (not a 0) and their spend cap does not work: only the turn one (D-245). A session made
with Claude Code is not resumed with the engine (`mensaje_no_valido`, with the reason); it can be read.

The project's disk is checked outside the main process and with a timeout (5 s) to open it, list, launch and clean: if it
does not answer, the request that needs it gives `interno` and says so. Still inside, **to do**: checking the path of each
permission and copying the project's skills.

## 5. From the launcher to the page (events; all with `agente`, `sesion` and number `n`)

`agente.inicio` {modelo, herramientas, mcp with its state, loaded skills} · `agente.texto_parcial` · `agente.texto` ·
`agente.usa_herramienta` {id, nombre, entrada} · `agente.resultado` {id, error?, contenido trimmed} ·
`permiso.pedido` {peticion, herramienta, entrada, recortada} [`entrada`: the whole JSON of what it asks for, up to 256 KiB,
with what cannot be seen written as its code (`\u009b`); `recortada: true`: the end is missing and it can only be denied] ·
`permiso.retirado` {peticion, motivo} [U5a: it was already answered or the agent stopped waiting for it; the desktop app
removes it from the top] · `persona.mensaje` {texto, fotos, adjuntas} [U5a: what the person sent, so that the history has
both voices on reloading; U7: `adjuntas`, one per photo: `ruta` in the project, `tipo`, `comentario`, `huella`; missing in
what was sent before v3] · `pregunta.pedida` · `agente.fin_respuesta` {how it ended, **estimated** cost of the whole
session, tokens; with the engine, `coste_de` and cost null if it is `desconocido` [M3]; with the engine, `como` is `fin`,
`parado`, `tope_vueltas`, `tope_gasto`, `contexto`, `salida_max`, `error` or `desconocido`, and only `parado` is an
interrupted response [H11]} · `agente.contexto` {usado, maximo} · `agente.estado` · `agente.error` (code `subagente`: one
came out and the launcher stopped the agent) · `cuenta.limite`
{how much it has spent, when it resets} [tested: it arrives on its own in the stream].

The cost is the program's estimate, not the bill: the desktop app says it that way.

## 6. Custom agent: the profile (Ale; the form is Claude's)

A profile is saved in the app's data folder and reused:

| Field | What it is | How it reaches the agent |
|---|---|---|
| `nombre`, `funcion` | from a list (design, review, test, plan, research) **or its own text** | header of its instructions |
| `como_actua` | the free-text panel | added to Claude Code's instructions [tested] |
| `instrucciones_fijas[]` («steerings») | rules it always reads, chosen from the catalogue | added after `como_actua`, each with its name |
| `skills[]` | chosen from the catalogue | the launcher mounts a local plugin folder with only those [tested: seeing and using; limiting with the option, unverified] |
| `hooks[]` | chosen from the catalogue | command hooks per launch [tested] |
| `mcp[]` | `talos` always; others from the catalogue | servers per launch, and no others [tested] |
| `permisos` | `normal` (§2.3 as it is: it is the loosest there is) or `estricto` (also without writing or shell) [U5a] | allowed list and permission relay [tested] |
| `modelo`, `esfuerzo` | | launch options [tested] |

**Without TALOS it is not launched [cambia]** (Claude, to be confirmed by Ale): if the app does not have the TALOS program
to give to the agent, `agente.lanzar` answers `sin_talos` with plain text and starts nothing. U5a implemented it as «it is
launched without TALOS and a warning is given»; an agent of this app that cannot ask for receipts designs with sentences,
which is exactly what TALOS does not want (D-082: when in doubt, less). There is no «loose» permission level: if Ale wants
one (writing inside the project without asking), it is a new rule of §2.3.

**Hooks [U5d, D-160].** They are the person's programs: they run with their permissions and **without the agent's
sandbox**; the desktop app says so where they are chosen, and by default none goes. The agent cannot edit `.claude/`
without a shell, but a hook whose script lives in another project folder could be changed by it, with the write
permission: better to keep it outside the project. With the TALOS engine, which is what the app launches,
`catalogo.listar` carries no hooks (D-248), and the desktop app shows «hooks» greyed out with «Coming soon» (D-295).

**The catalogue** is assembled by the launcher, not the page: the TALOS skill (`skill/SKILL.md`, always offered); the
skills, rules and hooks it finds in `~/.claude/` (the person's) and in the project's `.claude/`, **only listed**: none is
loaded if the profile does not tick it. Not offered, and giving `no_existe` with the reason for their `id`: skills with
`context` other than `inline`, with `hooks:` or with a header that cannot be understood, and `prompt`, `agent` or
`asyncRewake` hooks. For each one it shows name, where it comes from and one line.

## 7. Accounts (Ale decides; see §10)

**With the TALOS engine (D-230, D-245)**: an account is the key of a provider on the list (MOTOR.md §1; the list and the
form are done by M2) or a local model (Ollama, LM Studio, a local one or «compatible»), with its model. The old
`clave_api` counts as Anthropic. The subscription one **is not offered for launching**: it says that Claude Code is used
from «Use TALOS from your agent». The spend is what the engine says; without a price, only a turn cap, and the box says so
instead of the USD field. The launcher reads them through `lanzador/cuenta-motor.ts`. What follows is the Claude Code path.

- `suscripcion`: a Claude Code configuration folder with the session **already started by the user with Anthropic's
  program**. The app does not see, save or pass any credential; if there is no session, it says how to start it outside
  (`claude` in a terminal) and does not offer any login screen of its own. Several accounts = several folders
  (documented, not tested).
- `clave_api`: saved encrypted with the system's store; the launcher passes it only in that agent's environment. It
  comes in with `cuenta.guardar` [U5a]. **If the machine has no secure store, the key is not saved** and that is said
  (nothing in clear on disk) [U5a, seen without a desktop; with a real desktop's keyring, not checked]. Subscription
  accounts with another configuration folder are not registered by the page (§2.2): they are added by hand.
- How much is left: from the stream (`cuenta.limite`) and on request (`cuenta.uso`) [tested]. With an API key there is
  no plan meter: the estimated spend is shown.

## 8. Which of today's buttons lights up with what

| Button | Messages |
|---|---|
| New agent | `cuentas.listar`, `catalogo.listar`, `perfiles.listar` → `agente.lanzar` |
| New brief | the same, with the design profile, the brief's text and `preparar`. Without an open project, its folder is chosen first (an empty one is fine; the home folder, not) |
| Input box and send | `agente.mensaje` to the chosen agent (or it launches one with the default profile) |
| «+» and message photos | `fotos[]`, each with its `comentario`, in `agente.lanzar` / `agente.mensaje`; `foto.leer` to see them again. The page straightens them, shrinks them and strips what the camera recorded before sending them |
| «Agents» and «Accounts» list | `agentes.listar`, §5 events, `cuenta.uso` |
| Written notes (Ctrl N) | `agente.mensaje` stacked |

## 9. What v2 does not do

Voice (transcribed separately and locally; it is another block). ~~Agents other than Claude Code~~ (done with the TALOS
engine, D-230). Agents on another machine. Editing code from the desktop app (block U6). Launching TALOS checks directly
from a button without an agent (U4).

## 10. Which account the agent works with (decided, D-230)

See `MOTOR.md` §1: **the Claude subscription is not offered to launch with**; Claude Code connects to TALOS through
«bring your own agent» (`MOTOR.md` §5). The app launches the TALOS engine with a provider key or a local model (§7).

## 11. Unverified

Done in U5a inside Electron: launching, permissions, TALOS over MCP, stopping, isolation (see its report). Still
unverified: the real API and prices (what was measured of the spend is against a fake API); two accounts at once; which
account `claude` uses if there is an API key and a subscription session at once; saving the key with the desktop's
keyring; network isolation; the packaged app; that the plugin folder really limits the skills; `talos-mcp` launched by the
`claude` program with this project; the behaviour with the mode that `claude -p` announces as the future default (no
longer loading things on its own): that is why everything is passed explicitly.
