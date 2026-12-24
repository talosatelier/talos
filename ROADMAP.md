# Roadmap: where TALOS is and where you can help

TALOS is in **beta**. This page splits the project into areas so you can find something to work on. For each area:
what is **done**, what is **missing**, and **how to start**. Only work that has been decided is listed as missing;
anything else starts as an [idea issue](https://github.com/talosatelier/talos/issues/new/choose).

Before you start, read [`CONTRIBUTING.md`](CONTRIBUTING.md). Each area has a label: click it to see its open tasks.
Small, well-described tasks are labelled
[`good first issue`](https://github.com/talosatelier/talos/labels/good%20first%20issue); accepted work that nobody is
doing is labelled [`help wanted`](https://github.com/talosatelier/talos/labels/help%20wanted).

References like *D-090* point to the row of [`DECISIONS.md`](DECISIONS.md) where that decision and its
reason are written down.

## What is coming, and what you can take

None of this is finished. Most of it has an open issue that says what is missing and when it is done.

| What | Today | To start |
|---|---|---|
| **Voice notes**: talk instead of typing, in the message box and in the notes | The button is there, disabled | [`area/app`](https://github.com/talosatelier/talos/labels/area%2Fapp) |
| **More simulations of a part**: heat, vibration, fluids | Only stresses | [`area/simulators`](https://github.com/talosatelier/talos/labels/area%2Fsimulators) |
| **Motion of the assembly**: see it move, and how much each joint is loaded | `simula` checks the worst pose, without animation | same |
| **Robot simulators launched from TALOS**: MuJoCo, Newton, Isaac Sim and Isaac Lab | TALOS exports the assembly with its shapes, from the app or the terminal, as MJCF (MuJoCo's format) or as USD with physics (USD needs `usd-core`, which the packages do not carry yet: D-322). Launching them from the app is missing | same |
| **Parts list** of a project: what to print, what to buy, how many screws | Not designed | [`area/catalog`](https://github.com/talosatelier/talos/labels/area%2Fcatalog) |
| **More datasheets** of motors, bearings, screws and boards | One servo | same |
| **More providers and other agents tried for real** | Two providers and Claude Code | [`area/engine`](https://github.com/talosatelier/talos/labels/area%2Fengine), [`area/mcp`](https://github.com/talosatelier/talos/labels/area%2Fmcp) |

**Your own idea is welcome too**, even if it is on no list. Small fixes go straight to a pull request; for anything
bigger, open an [idea issue](https://github.com/talosatelier/talos/issues/new/choose) first, so nobody works in vain.

## Areas

| Area | Label | Where |
|---|---|---|
| [Core](#core-rust) | [`area/core`](https://github.com/talosatelier/talos/labels/area%2Fcore) | [`core/`](core/) |
| [MCP server](#mcp-server) | [`area/mcp`](https://github.com/talosatelier/talos/labels/area%2Fmcp) | [`core/talos-mcp/`](core/talos-mcp/) |
| [Checks](#checks-python-and-cad) | [`area/workers`](https://github.com/talosatelier/talos/labels/area%2Fworkers) | [`workers/`](workers/) |
| [Desktop app](#desktop-app) | [`area/app`](https://github.com/talosatelier/talos/labels/area%2Fapp) | [`app/`](app/) |
| [Agent engine and sandbox](#agent-engine-and-sandbox) | [`area/engine`](https://github.com/talosatelier/talos/labels/area%2Fengine) | [`app/electron/motor/`](app/electron/motor/), [`app/electron/lanzador/`](app/electron/lanzador/) |
| [Security](#security) | [`security`](https://github.com/talosatelier/talos/labels/security) | [`SECURITY.md`](SECURITY.md) |
| [Simulators](#simulators) | [`area/simulators`](https://github.com/talosatelier/talos/labels/area%2Fsimulators) | [`generar/`](workers/talos_trabajadores/generar/) and [`exportar/`](workers/talos_trabajadores/exportar/), in `workers/talos_trabajadores/` |
| [Docs and translations](#docs-and-translations) | [`area/docs`](https://github.com/talosatelier/talos/labels/area%2Fdocs) | [`docs/`](docs/) and the `README.md` of each folder |
| [Catalog and parts lists](#catalog-and-parts-lists) | [`area/catalog`](https://github.com/talosatelier/talos/labels/area%2Fcatalog) | [`datasheets/`](datasheets/), [`contracts/ficha.schema.json`](contracts/ficha.schema.json) |
| [Packaging](#packaging) | [`area/packaging`](https://github.com/talosatelier/talos/labels/area%2Fpackaging) | [`app/empaquetar.sh`](app/empaquetar.sh), [`install/`](install/) |
| [CI and tooling](#ci-and-tooling) | [`area/ci`](https://github.com/talosatelier/talos/labels/area%2Fci) | [`.github/workflows/`](.github/workflows/), [`scripts/`](scripts/) |

---

## Core (Rust)

**Done**
- A job queue that lives on disk, with limits; a job outlives the command that launched it, and is stopped in two
  steps (D-013, D-024, D-036).
- Every check returns a receipt (`talos-recibo/1`) validated against [`contracts/recibo.schema.json`](contracts/recibo.schema.json)
  (D-012). Before a receipt is used as input to another check, the core verifies it is the one it published (D-140, D-143).
- Inputs cannot leave the project folder: not through `..`, absolute paths or symbolic links (D-023, D-030).
- The `talos` CLI: `explicar`, `lanzar`, `estado`, `cancelar`, `etapas` (the five stages of a project, computed from
  its files, D-096) and, for people, `preparar`, `revisar`, `ejemplo` and `quitar`.
- `talos-ventana`, the read-only server the app reads projects through (D-082).

**Missing**
- One list of the checks (name, order, label) in [`contracts/`](contracts/); today it is written by hand in several
  files, and forgetting one leaves a check out without any test failing (D-090).
- `talos comparar`: compare two receipts, in the terminal and in the app. It measures nothing and adds no MCP tool (D-092).
- A `PROYECTO.md` saved with a byte-order mark (BOM) expires the approval of stage 1 without saying why (D-121).

**How to start:** [`core/README.md`](core/README.md), then `bash scripts/check.sh` (after
`bash workers/probar.sh --solo-montar`, which sets up the Python environment the core tests use).

## MCP server

**Done**
- `talos-mcp` (stdio) serves the same commands as the terminal, written once (D-007). At most 10 tools; 8 are used:
  `estado`, `cancelar`, `explicar`, `se_imprime`, `medir`, `encaja`, `simula`, `aguanta` (D-049, D-092).
- No tool blocks for more than 30 s: a long job answers "in progress" and is followed with `estado` (D-025).
- It only accepts project folders inside the roots it was started with (`--raiz`, D-029).
- Receipts go out in short form; the rest is given on request (D-098).
- Tried with Claude Code, including a real agent designing a part with only the MCP server and the skill (D-025, D-066).
- The app gives the configuration for Claude Code, Claude Desktop, Codex, Grok Build and Hermes (*Settings → Use TALOS from
  your agent*, D-247).

**Missing**
- Trying it with other clients: Codex has not been tried yet (D-025).
- The two free tool slots are kept for `alimenta` ("can this be plugged into that?": voltage, current, pins) and `ver`
  ("show me where it fails") (D-092). `alimenta` needs electrical data in the datasheets first (see the catalog).
  Not open for contributions yet.

**How to start:** [`docs/trae-tu-agente.md`](docs/trae-tu-agente.md) and [`core/README.md`](core/README.md).

## Checks (Python and CAD)

**Done**
- Five checks, each a command with its receipt: `se_imprime` (slices with your Bambu Studio project and inspects the
  G-code), `medir` (mass, centre of mass, inertia), `encaja` (collisions assembled and while joints turn, clearances,
  screws, assembly sequence), `simula` (MuJoCo: can each motor hold its joint in its worst pose), `aguanta` (joints by
  formula, printed parts as beams, stress concentration near holes and corners, material derated for print layers).
- A check never keeps quiet about what it does not measure: it warns, or it says so in `alcance.no_cubre` (D-052).
- Parts as STEP or closed STL (D-050, D-074). Synthetic test parts and assemblies in [`test_parts/`](test_parts/).

**Missing**
- A test that stops one check from importing another. Shared code belongs in `comun/`; today some checks import each
  other (for example `simula` imports `encaja`, and `comun` imports `laminado`) (D-091).
- What `aguanta` does not cover is written in its receipt (D-174, D-203). Help from people who know mechanics is
  welcome: start with an idea issue.

**How to start:** [`workers/README.md`](workers/README.md), then `bash workers/probar.sh`.

## Desktop app

**Done**
- Opens a project and shows the assembly in 3D: printed parts, bought components with the shape from their datasheet,
  screws. Every receipt is shown with what it does not cover; green only when it really is (D-081).
- Simulations in their own section, always marked *demo* and never counted as proof (D-083, D-110).
- Agents column: permission cards answered by hand, spend and turn limits chosen before launching (D-112), photos with
  comments in messages (D-190–D-192) and a queue of notes per project (D-194).
- *Settings → Accounts*: add, check and delete provider keys, and see the models on this computer (Ollama, LM Studio).
- The interface in English and Spanish, chosen in *Settings → Appearance*.
- *Machining*: from a part to its setups, tools, speeds, G-code, simulation and process sheet, for 3-axis machines with
  grbl, grblHAL, FluidNC or LinuxCNC (D-390–D-402).
- Packaged as AppImage and `.deb` (see packaging).

**Missing**
- The browser and Electron tests (Playwright) do not run in CI, so a green CI says nothing about the screens (D-094).
- Some controls are shown disabled with *Coming soon* (listed in
  [`app/src/componentes/Apagado.tsx`](app/src/componentes/Apagado.tsx)): for example the *Extended* mode (choose
  material, manufacturing and checks before starting), viewing and editing each part's code, and hooks. Each needs a
  design before code: start with an idea issue. Voice notes have their own issue.
- Other interface languages are not decided yet: start with an idea issue. The terminal output and the receipts'
  messages are still in Spanish.

- Machining: nothing has been cut on a real machine. The most useful help is to cut one of the 14 parts of the library on
  yours and say what happened: speeds, noise, measures. Also missing: soft jaws and other fixtures made for a part, a
  drill hole made in two goes when the spindle is weak, and a fourth axis.

**How to start:** [`app/README.md`](app/README.md), then `cd app && npm ci && bash probar.sh --sin-instalar`.

## Agent engine and sandbox

**Done**
- The app runs its own agent loop, so Claude Code is not needed (D-230). Contract:
  [`contracts/ventana/MOTOR.md`](contracts/ventana/MOTOR.md).
- 14 provider entries: Anthropic, OpenAI, DeepSeek, OpenRouter, Z.ai, MiniMax, Qwen, Kimi, Mistral, Gemini, xAI,
  Ollama, LM Studio and any compatible server (D-237). Keys are stored encrypted and removed from error texts
  (D-269, D-273).
- Every terminal command runs in `bubblewrap`: no network and, from your home folder, only the project and TALOS's own
  files (D-232, D-276). It works on a copy of the project, and what comes back leaves out what TALOS recognises that
  git, editors or other agents would run (D-301). What it does not cover: [`SECURITY.md`](SECURITY.md).
- Turns and spend are counted per session, with limits checked before each call; without a known price there is no
  spend limit, only the turn limit (D-231, D-245). A watchdog stops the engine if the app dies (D-246). At most two
  agents per project at a time (D-160).

**Missing**
- Trying each provider with a real key: only Anthropic and Ollama have been tried with a real model
  (`comprobado: true` in [`proveedores.json`](app/electron/lanzador/proveedores.json)); the other 12 have not.
- More than two agents per project: each agent working on its own copy, or reserving what it touches (D-160). Needs a
  design first.
- Hooks: the engine does not run them in the beta (D-248, D-295); they will need their own sandbox.

**How to start:** [`app/README.md`](app/README.md) (sections on the engine) and the tests in
[`app/pruebas/unidad/`](app/pruebas/unidad/).

## Security

**Done**
- The sandbox above, and permission cards for what an agent writes and runs.
- The agent can read TALOS's state folder but not write it (D-161), and receipts are cross-checked by the core (D-140).
- `talos-mcp` only works inside its roots (D-029); inputs cannot leave the project folder (D-023, D-030).
- CI runs with read-only permissions. The only secret it can use is a private list of names for
  `scripts/prohibidos.py` (D-298); without it, as in pull requests from forks, only the public rules run.

**Missing**
- An independent review of the sandbox and the permission model has not been done yet. Reviews are very welcome;
  findings go **privately** (see below).
- Known limit of the beta: the sandbox protects the project files that git would run by itself only when it recognises
  the git configuration, and it does not recognise all of them (D-306, [`SECURITY.md`](SECURITY.md)). After the beta,
  first the chains of symbolic links, then asking git itself for its configuration.
- Pinning the GitHub Actions of the CI to full commit SHAs.
- Known problems that could be exploited are tracked privately until they are fixed, never in public issues.

**How to start:** read [`SECURITY.md`](SECURITY.md): what is in scope and what is not a vulnerability. A vulnerability
is reported privately (GitHub private vulnerability reporting, or talosteam.dev@gmail.com); hardening without an
exploit is a normal issue with the `security` label.

## Simulators

**Done**
- Stresses of one part by finite elements (scikit-fem; gmsh as a separate program, which the packages do not
  include), in the worst case that `aguanta` finds, shown as *demo* and never counted as proof (D-083, D-115–D-118,
  D-150). Tested against the formulas of a cantilever beam.
- The force can be rescaled in the viewer when the calculation declares itself linear (D-186).
- Exporting the assembly as MJCF, or as USD with physics, with the shapes of its parts, its joints, masses and motors, and
  comparing it with what `simula` weighed before leaving it ([`workers/README.md`](workers/README.md), section
  *Export*).

**Missing**
- More cases with a known solution, before finite elements can become a method of `aguanta`
  ([`docs/esquema.md`](docs/esquema.md), section 5).
- Heat, vibration and motion: listed in the app as *Coming soon*; TALOS cannot compute them yet. Each has its issue.
  Fluids too, but which program would calculate them is not decided: start with an idea issue.
- Opening it from the app in MuJoCo, Newton, Isaac Sim and Isaac Lab. They are separate programs that each person
  installs; what comes out of them is a *demo*, never a check (D-309).

**How to start:** [`workers/README.md`](workers/README.md) (sections *Generate* and *Export*), then
`bash workers/montar_gmsh.sh` and `bash workers/probar.sh`.

## Docs and translations

**Done**
- All the documentation is in English (D-300): this page, the `README.md` of each folder, [`docs/`](docs/), the agent
  skill ([`skill/`](skill/)), `CONTRIBUTING.md`, `SECURITY.md` and the issue templates.
- Every design decision with its reason in [`DECISIONS.md`](DECISIONS.md).

**Missing**
- The code identifiers and comments are in Spanish, and so are the terminal output and the receipts' messages. Renaming
  identifiers that are part of the public contracts (field names, codes) is a contract change with new versions, so it
  is not done for the beta (D-300).
- [`docs/esquema.md`](docs/esquema.md) dates from before the agent engine (19-12-2026); for the engine, see
  [`contracts/ventana/MOTOR.md`](contracts/ventana/MOTOR.md).

**How to start:** look for `area/docs` issues. Translating the comments of one small module is a good first change:
open an issue first, so two people do not translate the same file.

## Catalog and parts lists

**Done**
- The datasheet format `talos-ficha/1` (D-051): every value says where it comes from (manufacturer document or published measurement, measured,
  assumed, not published or not read); the component's envelope as simple boxes and cylinders, its fixings, the zones
  that must stay free (D-068) and its actuator data.
- One datasheet: the ROBOTIS XL330-M288-T servo ([`datasheets/xl330-m288-t.json`](datasheets/xl330-m288-t.json)).

**Missing**
- More datasheets of common bought components.
- A component selector in the app: chosen components travel as catalog identifiers and their datasheets are copied
  into the project; figures read from a PDF stay a "proposal" until the person confirms them (D-093). Designed, not
  built. Not open for contributions yet.
- Electrical data in the datasheet (voltage, current, pins), needed by `alimenta`; it comes with the selector.
- A parts list (bill of materials) is not built or designed yet: start with an idea issue.

**How to start:** copy the structure of [`datasheets/xl330-m288-t.json`](datasheets/xl330-m288-t.json), check it against
[`contracts/ficha.schema.json`](contracts/ficha.schema.json) and run `python3 -m unittest discover -s contracts/pruebas`.
Manufacturer CAD files never go into the repository.

## Packaging

**Done**
- AppImage and `.deb` with the TALOS programs inside (D-145). `talos preparar` downloads its own Python 3.10 and the
  wheels pinned with their sha256 in [`install/entorno.json`](install/entorno.json), without admin rights;
  `talos revisar` says what is installed and what is missing; `talos ejemplo` creates a project for the five checks
  (`se_imprime` needs Bambu Studio).
- The packages carry the licence texts of what goes inside them, Rust crates included, and are not built if one is
  missing ([`app/LICENCIAS.md`](app/LICENCIAS.md)). An inventory of the Python that `talos preparar`
  downloads ([`docs/licencias-python.md`](docs/licencias-python.md)).

**Missing**
- Testing the packages in a real desktop session and on more distributions: so far, only Ubuntu 22.04 and 24.04 in
  virtual machines, with a pre-release build.
- A check of the licences of the Rust dependencies against an allowed list (D-016), and the open questions of
  [`docs/licencias-python.md`](docs/licencias-python.md).
- Linux x86_64 only; packages are not signed and do not update themselves. Other platforms are not decided.

**How to start:** [`install/README.md`](install/README.md) and [`app/README.md`](app/README.md).

## CI and tooling

**Done**
- CI runs only what a change touches (D-094): the short checks always, the core and the app only when needed.
- `scripts/prohibidos.py` keeps out what never goes into the repository.
- The Rust version is pinned in [`rust-toolchain.toml`](rust-toolchain.toml): the same one locally and in the CI.

**Missing**
- The browser and Electron tests of the app in CI (see the desktop app).
- Actions pinned to full commit SHAs (see security).

**How to start:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml), [`scripts/README.md`](scripts/README.md).
