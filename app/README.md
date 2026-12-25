# The TALOS desktop app

A **read-only** desktop app (Electron) (except for the agents, below): it opens a TALOS project, shows an assembly in 3D
(parts in place, bought parts with the shape of their datasheet, screws) and its checks (the commands' receipts), with
what each result **does not cover**. It writes nothing in the project or in the state folder.

It also shows the assembly's **simulations** already done (contract §9: `simulations/<id>/simulation.json`): the part
painted with its field in the viewer («turbo» scale, like the demonstration images, with the cap proposed by whoever
simulated), the deformed shape and the value under the mouse; those that only carry an image, the image. They are
demonstrations: they are never green and never count as a check. A service without that route (404) does not show the
section.

The data are given by the `talos-ventana` service (Rust, `core/`), which the app starts and stops. What they say to
each other is in the `ventana-api-v1` contract (responses validated with the schemas in `contracts/`).

## Starting with a project

```bash
cd app
npm ci                      # once (Node ≥ 22.18)
npm run construir           # page in dist/pagina, main process in dist/electron
npx electron . --project <project folder> [--state <state folder>] --server <path of talos-ventana>
```

(`npm ci` once, with Node ≥ 22.18; `construir` builds the page into `dist/pagina` and the main process into
`dist/electron`.)

- The service can also be given with `TALOS_APP_BIN=<path>` instead of `--server`.
- Without `--state` everything is seen, but nothing is checked against the original («no state folder»).
- `--size 1920x1080` sets the size of the window's content (for screenshots and measurements).
- If the service is not there, does not start or crashes, the window says so with what the service wrote; if it crashes
  with the app open, the app starts it again (up to 3 times per minute) and the page recovers assembly, part and camera.

## Live agents

If the app provides `window.talosAgentes` (contract `ventana-agentes-v3`, types in `src/api/agentes.ts`), the page stops
being read only: you write in the box and an agent works on the project, asking for permission.

- `src/agentes.ts` keeps agents, conversations, permissions, spend and accounts; `src/dominio/agentes.ts`, the rules
  without a screen (order of the events by `sesion` and `n`, how a permission is shown). They are painted in
  `ColumnaAgentes.tsx`, `TarjetaPendiente.tsx` and `MuelleAgentes.tsx`.
- A missing event is asked for with `sesion.historial`; if it is not there either, it says how many are missing and
  carries on.
- **New brief** opens the box with the design profile; without an open project, it first asks for a folder (an empty one
  is fine) and leaves the TALOS skill and its template in it, without overwriting anything. **New agent**, the same on
  the open project, without touching it.
- **Two agents at once per project, at most** (D-160). With one running it warns that the other may change files it
  uses; with two, it does not let you write the third and says what to do.
- **The TALOS engine** (`talos-motor/1`, `contracts/app/MOTOR.md`; D-230, D-243): the app always launches its
  engine, with the chosen account (a provider's key or a local model). The launcher gives it everything in `empezar`
  (`electron/lanzador/motor-flujo.ts`), passes it the permissions through the same card and stops it with the same
  ladder; if the app dies or freezes, `vigia.cjs` stops it (D-246). The engine comes from the app's `motor.cjs` (in
  tests, `TALOS_ENGINE_BIN`) and `bwrap` from the PATH (in tests, `TALOS_BWRAP_BIN`). The accounts that can launch it
  come from `electron/lanzador/cuenta-motor.ts`. The Claude Code path is still in `lanzador.ts`, off the page's path
  (D-243).
- **Spend**: what the engine says. If the model has no price on the list, there is no spend cap or USD figure, only
  turns, and the box says so instead of the field (D-245).
- **Hooks**: with the engine they are not offered (they are Claude Code's: D-248). On the Claude Code path they are
  ticked at the foot of the box; they are the person's programs, with their permissions and without the agent's sandbox.
- **Use TALOS from your agent** (Settings; D-247): the `talos-mcp` command for the open project and the configuration
  block for Claude Code, Claude Desktop, Codex, Hermes, Grok Build and generic, with the URL of each one's documentation.
  Guide: `docs/trae-tu-agente.md`.
- On closing the window with agents halfway it asks first (`electron/cierre.ts`).
- Whatever is missing to launch (an account, the engine, `bubblewrap`, TALOS not prepared) is said by the box, with how
  to fix it.
- Where `talos`, `talos-mcp`, the skill, the Python and the workers come from: a single place, `electron/programas.ts`.
  In development, from the repo (or `TALOS_BIN`, `TALOS_MCP_BIN`, `TALOS_SKILL`, `TALOS_PYTHON`,
  `TALOS_WORKERS`, `TALOS_EXECUTORS`); packaged, from its resources and from what `talos setup` left, and the
  variables do not count.
- A permission is always answered by hand: the command is seen whole before you can say yes, and one that has not
  arrived whole cannot be approved. A click does not count if the card has just moved.
- The spend is what the engine says and what the launcher keeps; what is not known says «not known».
- The tests call nothing: they use the fake launcher `pruebas/puente-agentes-pega.ts`.

## The TALOS engine (`electron/motor/`, D-230 to D-236)

The agent without Claude Code: a separate process (`dist/electron/motor.cjs`, built by `construir`; in development,
`node electron/motor/motor.ts`) that speaks `talos-motor/1` with the launcher over stdin/stdout, one JSON line per message
(contract `contracts/app/MOTOR.md` §3 and §4; stderr is a log). It calls the model with `fetch`, without an SDK,
through Anthropic's Messages API or through chat completions (OpenAI and compatible), streaming. It does not read
`cuentas.json` or choose folder, provider or permissions: everything arrives in `empezar`, and the key only there (never
in its environment, in its arguments or in those of what it launches).

- **Files**: `protocolo.ts` (shape and check of each message), `motor.ts` (the loop), `cliente-anthropic.ts` and
  `cliente-openai.ts`, `http.ts` (failures and server-sent events), `conversacion.ts` (the conversation in its own form,
  which is passed to each API; that way it resumes even if the protocol changes), `herramientas.ts`, `permisos.ts`,
  `encierro.ts`, `mcp.ts` (`talos-mcp` client), `sesion.ts`, `gasto.ts`.
- **Tools**: `leer`, `listar`, `buscar`, `escribir`, `editar`, `terminal`, `ver_imagen` (if the model sees images) and
  the TALOS ones as `mcp__talos__<orden>` (the engine starts `talos-mcp` outside the sandbox and adds
  `--root <project>`). In «strict» it is not given `escribir`, `editar` or `terminal`.
- **Permissions** (AGENTES.md §2.3): reading inside the project and the state folder and TALOS over MCP, without asking;
  writing, changing and every shell command, with `permiso.pedido` and waiting without a timeout; outside the project,
  writing to the state folder or to what other programs later run (`.git`, `.claude`, `.vscode`, `.github`…, at any
  level: `NOMBRES_PROTEGIDOS` in `permisos.ts`, and what TALOS recognises in the git configuration, D-301), denied
  without asking, also through a link. «Remember» holds for that tool while the engine lives; not for a command that
  names `claude` or the state folder, nor for a trimmed input.
- **Sandbox**: each `terminal` command (and each `buscar`, with the project read only) runs in `bwrap --unshare-all
  --clearenv --die-with-parent --new-session`: without network (not even to a server on this machine), without the home
  folder (only the project's path and TALOS's own programs, read only, exist: D-276), `HOME=/tmp`, system and state
  folder read only. The command does not write in the project but in a working copy of it, and only what it changed
  comes back, without what is on the list above (D-301); a project too big to copy goes read only. Without a working
  `bwrap`, it does not start (exits with 3). It lowers the risk, it does not remove it: [`SECURITY.md`](../SECURITY.md).
- **Caps**: turns (calls to the model) and spend, per process. Before each call the worst it can cost is checked (input
  estimated on the high side + 32 000 of output, or a quarter of the context if it is small); without a price on the
  list, only the turn cap counts and that is said (`sin_precio`, `inicio.tope_gasto: false`). At 85 % of the context it
  stops and is left `terminado`.
- **Failures**: 401/403 → it stops and is left `terminado`; 429, 5xx and cuts → up to 3 retries (or what `retry-after`
  asks for, up to 60 s); if the cut call had already started, what was charged is counted and said
  (`cobrado_sin_respuesta`); stopped halfway, it is counted too. No redirects; the key never over http to another
  machine.
- **Session**: `datos/sesion.jsonl` (`talos-motor-sesion/1`), one line per message of the person, of the model and of the
  tools (whole file in `.parcial` and rename). `retomar` reads it; a tool that was left halfway comes back with an error
  that says so.
- **Frozen launcher**: with more than 1 MiB written and not read, it does not call the model until the launcher reads.
- **Events** (those of §5 without `agente.`): also, `inicio.protocolo` and `inicio.tope_gasto`, and
  `fin_respuesta.{coste_usd, coste_de, negados, vueltas}`. `como`: `fin`, `parado`, `tope_vueltas`, `tope_gasto`,
  `contexto`, `salida_max` or `error`. `error` codes:
  `mensaje_no_valido`, `no_existe`, `sin_encierro`, `sin_sesion`, `sin_talos`, `sin_precio`, `aviso`, `reintento`,
  `cobrado_sin_respuesta`, `tope`, `contexto`, `clave`, `proveedor`, `interno`.
- **Tests** (without network): `pruebas/unidad/motor-clientes.test.ts` (fake providers of the two protocols,
  `pruebas/motor-pega.ts`), `motor-herramientas.test.ts` (permissions and sandbox with real `bwrap`) and
  `motor-recorrido.test.ts` (the whole process with a fake `talos-mcp`, `pruebas/motor-talos-mcp-pega.mjs`). Separately,
  with a real Ollama model: `node --test pruebas/motor-real/ollama.test.ts` (skips itself without Ollama or without the
  model).
- **Unverified**: any provider with a key other than Anthropic (with a real model, only Anthropic and Ollama); gmsh or
  Bambu Studio inside the sandbox. CadQuery and `talos` do work in it, also from the package (D-276, D-305).

### Provider accounts (M2, `contracts/app/MOTOR.md` §1 and §2)

- The fixed list of providers is in `electron/lanzador/proveedores.json` (14, each value with its source; `comprobado:
  true` only in Anthropic and Ollama, the ones tried with a real model) and is read and checked in `proveedores.ts`. The
  URL always comes from the list; only `compatible` and the Ollama or LM Studio port are given by the person, and they
  are validated (D-240).
- `cuenta.comprobar` makes each provider's call that does not spend (listing models or asking for the balance), with a
  timeout and without following redirects; `cuenta.guardar` with `proveedor` repeats it and only saves if it is valid, or
  if the provider has no such call (it is left «not checked»; D-238). `modelos.locales` checks Ollama and LM Studio
  through their local API; Ollama's «cloud» ones come out with `en_equipo: false` (D-242).
- An address the page gives (D-265): over http, only 127.0.0.1, localhost or ::1; off the machine, only https. If it does
  not answer as expected, the page always gets the same text, without a code, after the whole timeout, and two at a
  time: it is useless for seeing what is on the home network. **Remaining risk:** over https it reaches any server. A
  compromised page could save a `compatible` account against a server of its own that answers like an API, and on
  launching with it the engine would send it the instructions and what it reads from the project. Closing it requires
  the person to confirm that address in a dialog of the main process (pending).
- The key does not come back in any text or log and is not in clear in any file (D-239): tested by
  `pruebas/unidad/proveedores.test.ts` against a fake HTTP server that returns it on purpose.
- The Claude Code session comes out in `cuentas.listar` with `para_lanzar: false`: it does not work for the TALOS engine
  (D-230).
- For the engine: `Cuentas.paraElMotor(id)` gives protocol, URL, model, context, price and the key; the launcher turns it
  into the engine's form in `cuenta-motor.ts` (`cabecera: anthropic` → `x-api-key`; the old `clave_api`, with the first
  Anthropic model on the list).

## Generating simulations

«Generate», in the right column, starts `python -m talos_trabajadores.generar` (one at a time; it stops when the window
closes). The Python and the workers are given by `electron/programas.ts`; without them, the rows say «cannot be done» and
why.

Before the stresses, the checks they come from are looked at and **only those that have gone stale are repeated** (D-164):
«Prints» and «Measurements and mass» of the part that changed, «Holds together» of the assembly and, if it carried its own
materials table, «Withstands». It is done by `electron/cadena.ts`, in its process, with the `talos` command and the same
request as last time; the new receipts stay where the old ones were. If one gives no result it stops there and says
which. A check that was never run is not made up: the generator asks for it. To slice, «Prints» needs the same as when the
agent runs it (`BAMBU_APPIMAGE`).

## Exporting for the simulators

«Export», in the title bar, starts `python -m talos_trabajadores.exportar` with the open assembly and leaves
`exported/<id>/` in the project: MJCF for MuJoCo, or USD for Isaac Sim, Isaac Lab and Newton if the program says it can
(contract §9.10). TALOS does not open the simulators: it shows the folder.

Starting a separate program, following its lines and stopping it with everything it launched is the same for generating
and for exporting: `electron/programa-aparte.ts`, and its channel with the page in `electron/programa-aparte-canal.ts`.
Each one adds what is its own (`simulador.ts`, `exportador.ts`).

## Machining

«Machining», in the left column, takes the place of the viewer: seven steps, from the part to the files. The page
(`src/machining/`) asks and shows; everything is worked out by `python -m talos_trabajadores.machining`, started and stopped
by `electron/machining.ts` like the programs above. Contract: `contracts/machining/README.md`; where the cutting figures come
from: `docs/machining/cutting-data.md`.

- The person's machine, tools and work holding are kept in the data of the app; each plan, in `machining/<id>/` of the
  project, with its G-code, its process sheet and its simulation.
- The files are shown when the safety list is ticked, and only if the plan in sight is still the one on the disk, its files
  are as they were left (`machining.json`), it was made with the rules of now (`rules`) and its part has not changed since
  (`filesHeld` in `store.ts`; `refusal` in `electron/machining.ts` checks it again before giving them, and before the PDF).
- With an error, of the simulation or of the plan, there is no G-code: it says why, with the way to the step.
- CAMotics, if it is installed, gives a second opinion on the material that is left. It is a separate program (GPL): TALOS
  runs it and does not include it.
- Nothing here is green nor says «passes» (D-391), and TALOS sends nothing to the machine.

## Packaging and installing

```bash
cd app
npm ci                                       # once
bash empaquetar.sh                           # AppImage and .deb in salidas/paquete/
bash empaquetar.sh --test                    # and then the tests on the package (pruebas/paquete/)
bash empaquetar.sh --install-local [--prefix <folder>]       # without administrator, under ~/.local (or <folder>)
bash empaquetar.sh --uninstall-local [--prefix <folder>]     # removes it; settings and recent projects stay
```

(`npm ci` once; `empaquetar.sh` makes the AppImage and the .deb in `salidas/paquete/`; `--test` then runs the tests on
the package (`pruebas/paquete/`); `--install-local` installs without administrator rights under `~/.local` (or
`<carpeta>`); `--uninstall-local` removes it, keeping settings and recent projects.)

- `salidas/paquete/TALOS-<versión>-x86_64.AppImage`: a double click opens TALOS, without a terminal, without Node and
  without the repo. `TALOS-….AppImage --project <folder> [--state <folder>]` opens that project, like
  `npx electron .`. It is mounted with FUSE with the static AppImage launcher (type2-runtime): it does not need libfuse2,
  only `fusermount3` or `fusermount` (package `fuse3`, standard on Ubuntu 24.04); without FUSE,
  `--appimage-extract-and-run` (also sandboxed).
- `salidas/paquete/TALOS-<versión>-amd64.deb`: goes to `/opt/TALOS`, with its menu entry (`talos.desktop`, category
  Graphics) and its AppArmor profile (`/etc/apparmor.d/talos`). Installing it needs administrator rights
  (`sudo apt install ./TALOS-….deb`); `apt purge` removes everything except settings and recent projects
  (`~/.config/TALOS`). Its Depends are what its executables really link (`DEPENDENCIAS_DEB` in
  `paquete/configuracion.mjs`), with the 24.04 name and the 22.04 one (`libasound2t64 | libasound2`). Tested by hand on
  Ubuntu 24.04.5 (virtual machine, `paquete/probar-en-ubuntu.sh`) and on minimal 24.04 and 22.04, not in `probar.sh`.
  Maintainer `AAlexmc <162327180+AAlexmc@users.noreply.github.com>`; MIT licence (D-291; License field and
  `/usr/share/doc/talos/copyright`). Its Homepage points to this repo.
- On Ubuntu 24.04 (AppArmor does not let a loose program create user namespaces) the AppImage cannot use Chromium's
  sandbox and does not open: a warning comes up in a window with two ways out and a button that copies each command. The
  recommended one is to install the .deb. The other gives the AppImage an AppArmor profile for its path:
  `printf '%s\n' '<line 1 of the profile>' … | sudo sh -c '…'` (the warning gives the whole command). It carries the
  profile's text inside (`talos-appimage-<10 hex>`): what the administrator loads is what is pasted, without running the
  AppImage. `TALOS….AppImage --apparmor-profile` writes that same profile, only for reading. Drawback: the file is in a
  user folder, so any program of theirs could put itself in its place and use the permission; if the AppImage is moved,
  it has to be repeated. Each way out appears only if it works on that machine (the .deb if there is `apt`; the profile
  if what restricts is AppArmor). To remove it:
  `sudo apparmor_parser -R /etc/apparmor.d/talos-appimage-… && sudo rm /etc/apparmor.d/talos-appimage-…`.
- `--install-local` copies the already-built AppImage to `<prefijo>/bin/TALOS.AppImage`, its icons to
  `<prefijo>/share/icons/hicolor/` and the menu entry to `<prefijo>/share/applications/talos.desktop` (if there is
  already one this script did not put there, it exits with 1 without touching anything; the AppImage is copied to a
  temporary file and renamed); `--uninstall-local` removes only that (and only if this script put the entry there).
- They carry inside the `talos-ventana` service compiled from the same commit.
  Packaged and without `--server` or `TALOS_APP_BIN`, the app uses that one (`resources/talos-ventana`); if it is
  missing or cannot be run, the window says so. `--server` and the variable still take precedence.
- And the `talos` and `talos-mcp` commands, the workers, the skill with its template, the datasheets, the contracts and
  the example, from the same commit, with the paths they have in the repo, in `resources/` (`talos-package.json` carries each
  file's fingerprint; `install/montar_programa.py`). With a loose word in front (`TALOS….AppImage preparar`,
  `talos doctor` with the .deb), the app opens no window: it is a terminal command (D-149). What is missing to run the
  tests (a Python with its libraries, a 416 MB download) is set up by `setup`, with permission:
  `install/README.md`.
- Linux x86_64 only; no signing or automatic updates. With no accounts in it, the app only talks to 127.0.0.1 (a test
  looks at its start; 8 minutes with a project open were measured by hand on 2026-12-24). With an account, it talks to its
  provider: to check it, and while an agent works. What is downloaded is at build time, the first time (electron-builder:
  its tools from GitHub; see `LICENCIAS.md`). Without network and without that cache, `empaquetar.sh` exits with 3 and says
  so.
- It does not open without Chromium's sandbox: launched with `--no-sandbox` (the AppImage launcher adds it if
  `unshare -Ur true` fails, as on Ubuntu 24.04 with AppArmor) or with another flag that removes or weakens it
  (`BANDERAS_SIN_AISLAMIENTO` in `electron/arranque.ts`), it exits with 1 and the warning (in a window if there is a
  display; always on standard error). Also, before loading anything from the project or starting the service, it checks
  positively that an empty page comes out with `Seccomp: 2` and `NoNewPrivs: 1` and that there is a separate rendering
  process with `NoNewPrivs: 1`; if not, the same warning. The warning does not take the single-instance lock or touch
  `~/.config/TALOS`: it uses a temporary folder (`/tmp/talos-aviso-*`) that is deleted when it is closed. Unpackaged
  (`npx electron .`) none of this is checked.
- Electron fuses (`electronFuses` in `paquete/configuracion.mjs`): in the package `--inspect`, SIGUSR1 and `NODE_OPTIONS`
  do nothing in the main process (SIGUSR1 closes it, as with any program). `ELECTRON_RUN_AS_NODE` stays on on purpose:
  the agents' permission relay needs it. Since Playwright enters through `--inspect`, its package tests run on a twin of
  the AppImage with that single byte changed (`paquete/gemelo-de-pruebas.mjs`, in `salidas/paquete/obra/`; it is not
  published), and the rest on the real AppImage.
- `empaquetar.sh` builds with a `.parcial` name, starts both packages without a display and only gives them the final
  name if the app's version, the service's (`/api/v1/health`) and the sha256 of the running service match what was just
  built and the fuses are as required (`paquete/autocomprobacion.mjs`). It does not depend on the system's language: the
  AppImage is started as on an English system and the .deb as on a Spanish one. If anything fails, the `.parcial` files are
  deleted and it says so. The electron-builder configuration, with where each option comes from, in
  `paquete/configuracion.mjs`.

For a real Ubuntu, inside a test machine: `paquete/probar-en-ubuntu.sh` (by hand; it exits with 0 only if all its marks
are there, and if not it says which are missing). It opens the app in English; with `TALOS_APP_LANGUAGE=es` in front, in
Spanish.

Known limits of the package:

- With Wayland only (without XWayland) it does not open: Electron goes to X11 and dies («Missing X server»), without a
  warning. With `--ozone-platform=wayland` it does (tested with weston on Ubuntu 24.04).
- `apt purge` deletes `/opt` if it is left empty: no package declares it and dpkg records it as belonging to `talos`.
- `--appimage-extract-and-run` leaves what was extracted in `/tmp/appimage_extracted_*` (about 290 MB) on exit.
- With a read-only home folder (without `~/.config`) it does not open: Electron's error «Failed to get 'userData' path»
  comes up. With `TALOS_APP_DATA` or `XDG_CONFIG_HOME` in another folder, it does.
- `ELECTRON_RUN_AS_NODE=1` turns the executable into a Node (see fuses), and `--remote-debugging-port` lets the page be
  driven (not the main process): both require being able to run programs as the user.
- If the «no sandbox» warning is killed instead of closed, its temporary folder stays in `/tmp` until the next warning,
  which deletes it.

## Settings and another project

`Ctrl ,` or the title bar button opens the settings sheet: theme (light, dark or like the system), accent colour, font
size, the open project with «Open another…» and its recent projects, the shortcuts and the versions and licences.

- Settings and recent projects are saved in the app's data folder (on Linux `~/.config/TALOS/`: `ajustes.json`,
  `recientes.json`); another folder with `TALOS_APP_DATA=<folder>` (the tests use a temporary one). A broken
  `ajustes.json` or one from another version does not prevent starting: the factory ones are used, that is said, and on
  saving the old one is kept in `ajustes.json.anterior`.
- «Open another…» uses the system dialog; without choosing a state folder, the `state` folder next to the project is
  used (if it has `jobs/`), and the sheet says so. The app stops the service, starts a new one and reloads the
  window; if the new one does not start, it goes back to the previous one and says so. The page cannot send a path: only
  the dialog or the id of a recent project from the list the app keeps.
- Without a project, the empty screen shows the same recent projects as the sheet, in the same order, and each one opens
  with a click or with the keyboard; one whose folder is no longer there is shown with «no longer on the disk» and cannot
  be opened. Whether the folder is still there is checked separately (`test -d` in another process, 3 s timeout),
  without waiting for the disks: meanwhile, no mark; a disk that does not answer is shown with «not known whether it is
  still on the disk» and clicking it says so, without hanging.
- A project from an earlier TALOS (Spanish names in its files) is not opened: the notice says so and offers «Convert a copy…».
  The system dialog asks where to leave it, and it proposes a free name next to the project; the app launches `talos convert`
  (`electron/converter.ts`), one at a time, and opens the copy. The project is not touched, and the results of the checks, the
  sign-offs and what was exported do not go to the copy: the notice says it before starting. When the copy opens it says what is left to
  do by hand (links, loads, what was accepted in the G-code, files with old names inside, and any other warning). It can be stopped, and closing the
  app stops it too and waits for it to tidy up. The page only sends the id its notice came with, never a path.
- The folder about to be opened (recent, «Open another…», state, or another instance with `--project`) is checked whole
  by another process (`electron/comprobacion.ts`) with a 5 s timeout: if the disk does not answer it says which and
  carries on with the previous one. The main process does not touch the project's disk: if it hung, the window would not
  respond and another instance of the app would kill it after 20 s (Chromium).

Without the real service, the fake server (Node) does the same on any project:
`--server pruebas/servidor-pega.mjs`.

## Testing

```bash
bash probar.sh               # npm ci, types, unit tests, build, Chromium and Electron without a screen
bash probar.sh --no-install
```

(`probar.sh` runs `npm ci`, types, unit tests, build, and Chromium and Electron without a display; `--no-install` skips
`npm ci`.)

It exits with the code of the first step that fails. Nothing opens windows on the screen (`DISPLAY` empty).

- `pruebas/unidad/` — domain without a screen (`node --test`): placement, binary STL, matching tests with parts, verdict
  and expired words, exploded view, datasheet shapes, Electron start and security.
- `pruebas/navegador/` — the page in Chromium (Playwright) against the fake server on a synthetic project
  (`pruebas/proyecto-sintetico.mjs`): picking each part 20 out of 20, column per part, result drawer, expired, live
  changes, service down, section and exploded view, and first use (no project, empty, no parts, no mesh, no state
  folder). Zero console errors and zero requests outside 127.0.0.1.
- `pruebas/electron/` — the built app, without a display: CSP, network cut in the session, what the page sees, closing and
  crashing of the service, failed starts, and a disk that really does not answer (FUSE without administrator rights,
  `pruebas/herramientas/disco-parado.py`; without FUSE they are skipped). `servidor-real.spec.ts` runs only with
  `TALOS_REAL_SERVER=<talos-ventana> TALOS_REAL_PROJECT=<folder> [TALOS_REAL_STATE=<folder>]`. Note: Playwright
  launches Electron with `--no-sandbox` on Linux; these tests do not see Chromium's sandbox (the package ones do).
- To generate simulations without the real generator, `pruebas/generador-pega.mjs` (process) and
  `pruebas/puente-simulaciones-pega.ts` (page); the `talos` command for the earlier checks, `pruebas/talos-pega.mjs`.
- To export without the real exporter, `pruebas/exportador-pega.mjs` (process) and `pruebas/puente-exportar-pega.ts`
  (page). The last test of `pruebas/electron/exportar.spec.ts` uses the real one, on the example's knee, if TALOS's
  Python is there (`bash workers/probar.sh --setup-only`).
- To convert without the real converter, `pruebas/convert-fake.mjs`. The last test of `pruebas/electron/convert.spec.ts` uses
  the real one, if it is given a `talos` and a project from before the English names (`TALOS_REAL_TALOS`,
  `TALOS_EARLIER_PROJECT`).
- `pruebas/electron/recorrido.spec.ts` is the whole first use with the fake engine (`pruebas/motor-pega.mjs`, speaks
  `talos-motor/1`): empty folder, brief, permissions, part with its tests, close and resume; and what is said without an
  account and without `bubblewrap`. The launcher with the engine, without a display:
  `pruebas/unidad/lanzador-motor.test.ts` (also the watchdog, with `pruebas/lanzador-motor-aparte.ts`).
  `pruebas/claude-pega.mjs` stays for the tests of the Claude Code path.
- `pruebas/paquete/` — the already-built package (not in `probar.sh`: `empaquetar.sh --test`): first use, the service
  inside, the sandbox, paths with ñ, installing and uninstalling with a temporary prefix, and
  `pruebas/electron/app.spec.ts` against the package.
  `real.spec.ts` runs only with `TALOS_REAL_PROJECT=<carpeta> [TALOS_REAL_STATE=…] TALOS_REAL_ASSEMBLY=<id>
  [TALOS_REAL_SIMULATION=<assembly>/<id>] [TALOS_SCREENSHOTS=<folder>]`.

Tools (their outputs do **not** go into the repo):

- `node pruebas/instantanea.mjs --project <p> [--state <e>] --output <folder>` — saves the contract responses of a
  real project, read with `pruebas/contrato/lector.mjs` (independent of the Rust service), to compare them with the
  service or serve them with `servidor-pega.mjs --instantanea <folder>`.
- `node pruebas/medidas/sesion.mjs …` — screenshots by state and size, and with `--pantalla --medir` fps while rotating,
  time to first image, memory (PSS) and CPU at rest of all the processes.

## Security

Page served from `talos://ventana` with a CSP without `unsafe-*`; context isolation, sandbox, no Node; the preload only
gives `{url, key, version}`, the settings (validated on saving) and the open project with its recent ones (opening
another, or converting a copy of an earlier one, carries no path: system dialog or an id the app gave); the session cuts every request that does not go to the
package or the service (127.0.0.1 on its port); no new windows or navigation outside; no spellchecker or permissions.

## What it does not do yet

- Without the agents bridge (`window.talosAgentes`) there are no agents: the left column and the input box are greyed
  out and say what is wrong. Choosing an agent's role, instructions and skills is not possible with it either.
- Except for generating simulations (and first repeating their stale checks), exporting, making machining plans and converting a copy
  of a project from an earlier TALOS, the desktop app changes nothing on its own: it does not edit parts. A message's photos are saved by the launcher in the project when it is
  sent (D-190); the notes, in the app's data (D-194).
- More than two agents at once: still to do (D-160 says what is missing).
- The cap of an agent already launched cannot be changed (contract `AGENTES.md` §4): it is chosen before sending.
- It does not draw STEP: a part is only seen if the service gives its STL mesh (if not, it comes out under «No mesh» with
  the reason).
- Bought parts and screws are their simplified shape (boxes and cylinders from the datasheet, the screw's cylinder).
- It does not mark in 3D where each finding of a check is (the v1 contract gives no points).
- What does not exist yet is in its place, greyed out and with «Coming soon» in view (D-195,
  `src/componentes/Apagado.tsx`): Extended, Code, dictation, choosing hooks for TALOS's agents (the engine does not run
  them, D-248), the style of the checks column and the simulations the generator marks with `not_yet`.
- iPhone HEIC photos do not open: they are rejected, saying so (D-192).

## Known limits of the simulations

- Large meshes (within the contract's cap, 4 000 000): opening 1 M triangles takes ~2.7 s and 4 M ~11 s, and with 4 M
  each reading of the value under the mouse costs 200–400 ms on the page's thread (measured in review E1p, probe
  `s4_grande`). The «undeformed» outline (wireframe) is only built when shown: with 4 M it is tens of seconds and
  ~2.7 GB more (in node, 56 s with the machine loaded).
- The value under the mouse with a section discards the back-facing face: a mesh with its triangles flipped (normals
  inwards) would give no value with a section. Not checked with such a mesh (the claw faces outwards).
- The page does not check that the bytes of `/api/v1/data/{id}` are those of their fingerprint: only their size. The
  server checks it (§9.4).
- A simulation image of more than 16 384 pixels on a side or 64 Mpx in total is not shown (it says so with its size),
  because of memory (256 MiB per image). Chromium leaves a canvas of more than 16 384² pixels blank, without warning.
- The scale is cross-checked with the data: if the declared minimum or maximum do not match what was downloaded, it is
  painted with what was measured and that is said.

## The simulation «as it is» (contract §9.8)

If `simulation.json` carries `presentation` (and, optionally, `loads` and `support_points`), on opening it the viewer shows what
whoever simulated showed, not a version by the desktop app:

- The part **alone**, in its mesh's coordinate system, without the assembly or the floor; «view in the assembly» puts it
  in its place with the rest dimmed (§9.6) and «simulation view» shows it alone again from its view.
- **Lighting** like that of the pyvista/VTK images (the default «light kit», five lights that follow the camera, read from
  vtk 9.7.2; material without shine, light on both faces). «exact colour» removes it: then the pixel is the scale's
  colour. The value under the mouse always comes from the data.
- Its **view** (`view.from`, `view.up`), framed like pyvista's `reset_camera()` + `zoom(1.15)` on what is drawn;
  if the viewer is narrower than the E0 image (1400 × 1000), it is framed by width.
- Its **field**, its **deformed shape** with its factor and, if it asks for it, the **undeformed outline** in grey (at
  0.15, like E0).
- Each **load**, a magenta arrow at its point (undeformed) towards its vector, 0.3 × the mesh's longest side and ending
  1/9 of its length from the point (the measurements of the E0 arrow on the claw), with its value beside it («10 N»).
  Each **support**, its vertices as half-tone black dots of 4 px.
- The mesh's **edges** if `edges` is true (they are removed with their button).
- At the top, the title. What each drawing is, the assumptions and what it does not cover are closed on opening: a bar
  button that says how many there are («Assumptions 4 · Does not cover 7») opens them (and closes them, also with Esc).
  The choice stays while the window lasts. In the right column, each number, assumption and limit is a line with the
  words of whoever simulated, which opens whole when clicked (below), and the «demonstration» mark stays in the viewer's
  title.
- Without `presentation`, it opens as in §9.6 (in its place, without lighting) and says so: «this simulation does not say
  how to show it».

What is not matched with the E0 images (comparison sheet of E1, outside
the repo): the part is framed in what the title and the bottom tools leave free (and the assumptions, if they are open),
so it comes out smaller than in the image; the scale starts at the measured minimum (E0 starts at 0); the title is the
simulation's, not the E0 text; the colouring is interpolated per vertex (VTK interpolates the value and then colours it);
the colour bar and the axes have the desktop app's form.

## What is read from a simulation in the right column (F1b)

- **Each item, one line.** A number, its name and its value; an assumption or a limit, the beginning of its text. On
  clicking it (mouse, Enter or space; `aria-expanded`) the rest comes out: the number's note or the whole text. «See all»
  opens them and «Fold all» closes them. What already fits on its line carries a dot, not an arrow, and is not clickable.
- **The words are always those of whoever simulated.** The desktop app trims on screen, it does not summarise; the whole
  text is in the page even if it is not seen.
- **Without clicking anything, and also when scrolling the drawer:** that it is a demonstration, that it is rescaled (if
  the force has been changed) and how many assumptions and limits there are. The check goes whole: it is where whoever
  simulated says whether their numbers are not to be trusted.
- **A number that is not valid says so without clicking:** if its note carries “not reliable”, “does NOT converge”, “changes with
  the mesh” or “not the safety factor of the part”, that comes out below, in amber and in the language of the app
  (`src/dominio/avisos-numero.ts`, with its phrases in the dictionary); the whole note, on clicking. A name that starts with
  “WARNING:” is not trimmed. They are the words of «Generate» (in English, as it writes them):
  `pruebas/unidad/avisos-numero.test.ts` reads them from `simulacion.py` and fails if they change there and not here.
- What is open stays when the force changes; on closing the simulation it is forgotten.

It is in `CajonSimulacion` (`src/componentes/Simulaciones.tsx`) and `src/componentes/LineasPlegables.tsx`.

## Changing the force without recomputing (F1)

If whoever simulated allows it with `"rescale_load": {"linear": true, "min": 1, "max": 50}` inside `presentation` (in
the load's unit), the bar carries «Force» next to the deformed shape: a slider from `min` to `max`, a box (comma or
point; what is not a number or is out of range is not accepted and that is said) and «as simulated». With linear
elasticity, the force × k (k = F′/F; same direction, place and supports) gives stresses and displacements × k, and that
is what is shown:

- the field with each value × k **on the same colour scale** (what exceeds the cap, in the cap's colour); the texts of
  the scale's real minimum and maximum and the value under the mouse, × k;
- the deformed shape moves k times more with the same exaggeration, and the title's «real max. displacement», × k;
- the arrow's value says the new force («25 N»); the arrow does not change size;
- the numbers, assumptions and what does not cover of whoever simulated are not touched: above them (drawer and
  assumptions block), «What follows is from the original calculation, at 10 N.»; in the drawer, with «Rescaled to 25 N.»
  in front.

With k ≠ 1, always in view and in amber: «rescaled from 10 N · not a new calculation» in the viewer's header and
«rescaled from 10 N to 25 N» on the scale. What it does not cover (valid while it is linear; neither another direction,
nor another place, nor other supports) comes out in a tooltip on hovering the control or entering it with the keyboard.
The choice lasts while the simulation is open. Without the key, malformed, with more than one load or with the simulated
force outside `min`…`max`: there is no control and everything is as before; the reason goes to the console
(`[talos] the simulation “…” does not allow changing the force: …`).
The calculations, in `src/dominio/reescalado.ts`.
