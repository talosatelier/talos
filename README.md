<div align="center">

<img src="brand/talos-ilustracion.jpeg" alt="TALOS illustration: an automaton in profile, drawn in purple engraving style, with a small bird perched on its fingertip" width="860">

# TALOS

### From a sketch to a walking robot. With proof.

Design parts with an AI agent, and get receipts that they print, fit and hold.

[![CI](https://github.com/talosatelier/talos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/talosatelier/talos/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-555)](LICENSE)
[![Status: beta](https://img.shields.io/badge/status-beta-4B0BA0)](#beta-what-is-not-built-or-tested-yet)
![Platform: Linux x86_64](https://img.shields.io/badge/platform-Linux%20x86__64-555)

</div>

<!-- DEMO VIDEO: the GitHub player goes on the line below (the uploaded video's URL, alone in its paragraph). -->

https://github.com/user-attachments/assets/35d33023-94fe-4cf6-ac37-08710d00cc99

<p align="center"><sub><b>Product in development: some of what you see is not built yet.</b> <a href="#what-the-video-shows-and-what-is-real">What is real in the video</a></sub></p>

---

TALOS is a tool for **an AI agent (and a person) to design parts for manufacturing and _prove_ that they print, fit
and hold**. The agent writes the part; TALOS checks it. Every check returns a **receipt** (a verdict, a code, what was
measured and what was *not* covered) instead of a sentence. The job is done when the receipts say so, on the same
files.

> TALOS does not design. It **checks**. The design comes from the agent or the person; the proof comes from TALOS.

The line on top is where we are going: from a sketch to a robot that walks, with a receipt for every step. Today TALOS
checks parts and assemblies, exports the robot for simulators and plans how to machine its parts; the rest is not built
yet (see the [roadmap](ROADMAP.md)).

> **Download:** [`v0.3.0-beta`](https://github.com/talosatelier/talos/releases/tag/v0.3.0-beta), as an AppImage or a
> `.deb` for Linux x86_64. [How to install it](#install), and [what is new](#new-in-030).

## What works today

Five checks, each one a command you can call from the terminal or over MCP. Each returns a `talos-receipt/1` receipt
with one of five verdicts: **pass**, **to check**, **fail**, **couldn't evaluate** or **rejected**.

| Check | Question it answers | How |
|---|---|---|
| `prints` | *Does it print as it is?* | Slices the part with your slicer project (Bambu Studio) and inspects the G-code in detail: walls, gaps, fine features, line widths |
| `measure` | *How heavy is it, and where is its centre of mass?* | Volume, bounding box, centre of mass and inertia from a STEP or a closed STL; printed mass from the `prints` receipt |
| `fits` | *Does the assembly fit together?* | Collisions when assembled and while joints rotate, named clearances, every screw through its holes with a length that fits, and the assembly sequence walked step by step |
| `simulate` | *Can the motors hold it up?* | Builds the MJCF model with the measured masses, loads it in MuJoCo and finds each joint's worst pose with `mj_inverse` to check that its actuator holds it |
| `holds` | *Is it strong enough?* | With the loads from `simulate`: each joint by formula (shear, tension, bearing, edge, pull-out) and each printed part as a beam, with stress concentration near holes and corners and the material derated for print layers |

Around those checks:

- **Receipts you can trust.** Receipts are JSON, validated against the schemas in [`contracts/`](contracts/). Before a
  receipt is used as input to another check, the core verifies it is the one that was actually produced.
- **Desktop app.** Opens a project and shows the assembly in 3D (printed parts in place, bought components with the
  shape from their datasheet, screws, exploded view and section), every receipt together with what it does **not**
  cover, and simulations (stress fields painted on the part, always marked *demo* and never counted as proof; making
  them needs [gmsh](https://gmsh.info), which the packages do not include).
  Packaged as **AppImage** and **`.deb`**.
- **CNC machining plans.** *Machining*, in the left column: choose a part of your robot, one of a library of 14, or your own
  STEP or DXF; say the material, your machine and your tools, and TALOS works out the whole job: how to hold the part, each
  step with its tool, speeds and the source of every figure, where to set the zero, the tool changes, the G-code (grbl,
  grblHAL, FluidNC or LinuxCNC), a simulation of the material and a process sheet in PDF. It is a **help to start from, not a
  proof**: if the simulation finds a fault, or the plan warns of a danger, there is no G-code. Nothing it writes has been cut
  on a real machine yet.
- **Export for simulators.** *Export*, in the title bar, or `talos export`: the assembly as a robot, with the shapes of its
  parts, joints, masses and motors, as MJCF for MuJoCo or as USD with physics for Isaac Sim, Isaac Lab and Newton. To
  train it, [the exporter by hand](workers/README.md#export-talos_trabajadoresexportar) also leaves its base free and
  writes `trainable.json` with what **you** declare (trunk, feet, pose…): TALOS never guesses it. It is a demo, not a
  check, and TALOS does not open the simulator or train anything. USD needs `usd-core`, which the packages do not include.
- **Agents in the app.** Add an account in *Settings → Accounts* (a provider key, or a model on this computer through
  Ollama or LM Studio), type a task, attach photos with a note on each, and an agent works on the project. The app runs
  **its own agent engine** (no Claude Code needed): terminal commands run in a sandbox (bubblewrap: no network and, from
  your home folder, only a copy of the project and TALOS's own files), every write and every command is asked for on a
  card with the full command visible (you can choose to remember your yes for that tool until the session ends), and the
  app shows what the agent has spent when it knows the model's price. The sandbox lowers the risk, it does not remove
  it: see [what it covers and what it does not](SECURITY.md#what-the-sandbox-covers-and-what-it-does-not). At most two
  agents per project at a time.
- **Bring your own agent (MCP).** Prefer Claude Code, Claude Desktop, Codex, Grok Build or Hermes? *Settings → Use TALOS
  from your agent* gives you the config block for each one; parts and receipts still show up in the app. Guide:
  [`docs/trae-tu-agente.md`](docs/trae-tu-agente.md).
- **Agent skill.** [`skill/`](skill/) teaches an agent the workflow in five stages (brief → shape → parts →
  assembly → report) and how to read a receipt.
- **Component datasheets.** [`datasheets/`](datasheets/) holds bought components as data (today: the ROBOTIS XL330-M288-T
  servo).

### New in 0.3.0

What `v0.3.0-beta` has and `v0.2.0-beta` did not ([coming from it](#coming-from-v020-beta)):

- **Models on a server of your own.** An account can now use vLLM, SGLang, TensorRT-LLM, llama.cpp or NVIDIA NIM. TALOS
  works with the context window the server states (TensorRT-LLM states none: 32,768 tokens are assumed, and it says so),
  waits while llama.cpp or Ollama loads the model, and tells you when the server is not separating tool calls or thinking.
  *Settings → Accounts* lists 14 **NVIDIA Nemotron** models with what each one asks for and how to get it. All of it is
  prepared from their documentation and tested with stand-in servers: **no Nemotron model has been run with TALOS yet**.
  If you have one, the [guide to local models](docs/local-models.md) says how to set it up and how to tell us how it went.
- **Electronics.** *Electronics*, in the left column: the boards, motors, battery and wires of a robot, seen through its parts in
  3D, and the same design as a schematic with the pins of each board and chip. Choose a board, a pin or a wire in one view and
  it lights up in the others, with where each of its figures comes from: a document of its maker, or *assumed*. It opens an
  example, a biped with ten FOC motors, and the designs that an agent leaves in the `electronics` folder of your project
  ([format](contracts/electronics/README.md)), with a library of 17 parts or your own.
  **TALOS only draws the design: it does not say whether it is right or dangerous, and the page says so on top.** Before you
  connect a battery, test the wiring with a multimeter and have someone who knows electronics look at it. Nobody has built the
  example. The electrical checks, and the thermal and firmware views, are not ready yet.
- **Fixes.** What you write to an agent before it has started is no longer lost without a word if you stop it then: TALOS says
  it was not sent, or that it is not known whether the agent read it, if you stopped it just as it started. And `prints`
  (0.7.1) no longer says that a narrow face lacks its skin when it is whole.

### New in 0.2.0

What `v0.2.0-beta` has and `v0.1.0-beta` did not:

- **Machining** and **Export**, both described above. *Machining* says that nothing it writes has been cut on a real machine
  yet, and marks what is supposed of each reference machine and tool. It drills blind holes drawn with a flat bottom,
  finishes round floors, such as a bowl's, and offers to cut from a sheet, with tabs, a round part that a vise cannot hold.
  Its LinuxCNC files raise the tool after each change, and a plan that would take too much memory stops and says so.
- **Bigger robots.** `simulate` goes through a robot with 15 motors, and the receipt of `holds` for one stays within its
  size limit. That `holds` calculation still takes longer than a job is given: check it by parts, one assembly per leg.
- **Stricter checks.** `fits` now looks at the head of each screw against the bought components it holds and the printed
  part it threads into, and the volume of parts with free-form faces is right. A design that passed before can fail now.
- **Everything in English:** commands, fields, codes and files. In `v0.1.0-beta` they were in Spanish, and a project from
  then [needs converting](#coming-from-v010-beta).
- **Agents easier to read.** What an agent writes is shown with its format (bold, code, lists, tables), its permissions say
  in words what it wants to do, and the long explanations under the box are behind an ⓘ.
- **Fixes.** The packaged app no longer asks Google for the spellchecker's dictionary, and the 3D viewer comes back by
  itself when the graphics process restarts. Machining and export no longer fail when your
  computer has other versions of the Python 3.10 libraries they use, in `~/.local` or in `PYTHONPATH`, which ROS sets; the
  simulations start the same way now.

## Beta: what is not built or tested yet

TALOS is a **beta**. Before you try it:

- **Providers.** The engine has a list of 14: Anthropic, OpenAI, DeepSeek, OpenRouter, Z.ai (GLM), MiniMax, Qwen, Kimi,
  Mistral, Google Gemini, xAI, local models through **Ollama** or **LM Studio**, and any compatible server. Only
  **Anthropic** and **Ollama** have been tried with a real model. The others are set up from their public
  documentation (endpoints, models, prices) and are **untested**.
- **Accounts.** *Settings → Accounts* checks a key before saving it (with a call that costs nothing, where the provider
  has one) and stores it encrypted, never in plain text; it also lists the models Ollama and LM Studio have. Real
  accounts have been added and used only with Anthropic and Ollama; the other providers, only with stand-in servers.
  Only the Anthropic and DeepSeek models have a price in TALOS's list: with the others there is no spending
  limit, only a turn limit.
- **Hooks: Coming soon.** Agents in this version do not run hooks.
- **Voice: Coming soon.** Notes and messages are typed; dictation is not built.
- **Also Coming soon:** the *Extended* mode (choose material, manufacturing and checks before starting), viewing or
  editing the code of each part, the style of the checks column, and simulations other than stress (fluids, heat, motion
  and vibration).
- **Languages.** The app's interface is in English and Spanish: choose in *Settings → Appearance* (until you choose, it
  follows the system). The terminal, the receipts and the names in the files are in English only.
- **Packages.** Linux x86_64 only; not signed and no automatic updates. Tested on Ubuntu 22.04 and 24.04 (official
  images in virtual machines, with the Ubuntu Desktop packages and a virtual display: not a real desktop session, and no
  graphics card): they install, the app opens, `talos setup` sets up its Python and Bambu Studio, the five checks run on
  the example, the app makes a machining plan with its G-code, the example is exported as MJCF, and they uninstall. Agents
  have not been tried on those machines with this version; with `v0.1.0-beta`, the agent's sandbox reached TALOS's own
  commands and that Python there, without a real model.
- **Simulations are demos.** Stress fields are shown to help you look, never as proof. The proof is the receipt.
- **Machining plans have only been simulated.** The simulation sees the material, the tool and what holds the part, not
  forces: bending, vibration or a part that slips are not in it. Start slowly, over the block first, with a hand on the
  emergency stop. TALOS sends nothing to the machine. 3 axes only. Speeds and feeds are the starting values that
  makers publish, some of them read in the copy of a distributor. The power of the Sienci machines and the lengths of
  the starter tools come from no data sheet: they are supposed, and marked so in the app.
- **Electronics is only drawn.** TALOS does not check the design of the boards and wires: it says neither that it is right nor
  that it is dangerous. Nobody has built the example, and some of its figures are *assumed*, and marked so. *Thermal* and
  *Firmware*: *Coming soon*.
- **Strength is calculated, not confirmed by breaking parts.** With the material figures TALOS brings, `holds` says
  *to check* at best, not *pass*.

More detail in [`app/README.md`](app/README.md) and [`DECISIONS.md`](DECISIONS.md).

### What the video shows, and what is real

| In the video | In the app today |
|---|---|
| Photos with a note on each, sent with the task | **Yes** |
| Turning the idea into reference drawings | No |
| *The parts to buy, picked for you* (components sheet, shopping list) | No: a design sketch |
| One agent per part, five working at once | **Partly**: agents work on the project, two at a time |
| The whole robot in 3D, exploded view | **Yes** |
| *It assembles. Verified.* | **Yes**: the `fits` check |
| *It holds* (stress field on the part) | **Partly**: `holds` is a check; the painted stress field is a demo, never proof |
| *Ready to train*: Newton, Isaac Lab and MuJoCo scenes | **Partly**: TALOS exports the robot for them, but does not open them or train; the scenes were rendered for the video |
| Catalog with bill of materials and assembly steps | No: a design sketch |
| Accounts from several providers, local models | **Partly**: the accounts screen is in; agents have run for real only with Anthropic and Ollama |
| Voice notes | **Partly**: typed notes yes, voice *Coming soon* |

## How it works

```mermaid
flowchart LR
  person([Person]) --> app["Desktop app<br/>Electron · app/"]
  app -->|launches| agent["Agent<br/>TALOS engine, or your own via MCP"]
  agent -->|asks for checks over MCP| core["Core<br/>Rust · core/"]
  terminal["talos CLI"] --> core
  core --> workers["Checks · Python + CadQuery<br/>prints · measure · fits · simulate · holds"]
  workers -->|receipts| disk[("Project folder<br/>parts · assembly · receipts")]
  agent -->|writes parts| disk
  disk --> server["Read-only server<br/>talos-ventana"]
  server -->|live updates| app
```

| Layer | Stack | Does | Never does |
|---|---|---|---|
| Core ([`core/`](core/)) | Rust | Job queue on disk, limits, receipts, the `talos` CLI and the `talos-mcp` server (stdio) | Interpret what a receipt measured |
| Checks ([`workers/`](workers/)) | Python 3.10, CadQuery/OCCT, trimesh, manifold3d, MuJoCo, scikit-fem | The rules and the thresholds | Know who called them |
| Contracts ([`contracts/`](contracts/)) | JSON Schema | The single definition of what passes between modules | Run anything |
| App ([`app/`](app/)) | Electron, TypeScript | Show the project, send messages, launch and stop agents | Compute a verdict |
| Agent engine ([`app/electron/motor/`](app/electron/motor/)) | TypeScript (Node), bubblewrap | Call the model, run tools in the sandbox, ask for permission | Choose the folder, the provider or the permissions: it gets them from the launcher |

Bambu Studio and gmsh are separate programs that TALOS calls; they are never linked in.
More in [`docs/esquema.md`](docs/esquema.md) and [`docs/arquitectura.md`](docs/arquitectura.md).

## Getting started

### Install

From the [`v0.3.0-beta` release](https://github.com/talosatelier/talos/releases/tag/v0.3.0-beta), for Linux x86_64 with
systemd. Agents in the app also need `bubblewrap` (the `.deb` recommends it, and `apt` normally brings it), and `prints`
needs Bambu Studio (AppImage).

**`.deb`** (recommended on Ubuntu 24.04):

```sh
sudo apt update                                           # with an old list of packages, the next line can fail
sudo apt install ./TALOS-0.3.0-amd64.deb
talos setup --bambu <path to Bambu_Studio….AppImage>    # its own Python and libraries (asks first); --bambu can wait
talos doctor                                              # what is installed, what is missing
talos                                                     # opens the app
```

**AppImage:**

```sh
chmod +x TALOS-0.3.0-x86_64.AppImage
./TALOS-0.3.0-x86_64.AppImage setup --bambu <path to Bambu_Studio….AppImage>
./TALOS-0.3.0-x86_64.AppImage                             # opens the app
```

On Ubuntu 24.04 the AppImage does not open until it has an AppArmor profile: it says so, with the command to copy.

**To remove it:** `talos uninstall` (or `./TALOS-0.3.0-x86_64.AppImage uninstall`) takes away what `setup` put in. Then,
`sudo apt purge talos`, or delete the AppImage. Your settings stay in `~/.config/TALOS`, and the jobs in
`~/.local/state/talos`. If you gave the AppImage an AppArmor profile, [how to remove it](app/README.md#packaging-and-installing).

#### Coming from `v0.2.0-beta`

- **Run `setup` again, that of the new TALOS**: `/usr/bin/talos setup` with the `.deb`, or the new AppImage with `setup`. `talos` alone
  may still be that of 0.2.0, if you put its folder on your `PATH`. Until then the checks do not run and *Electronics* opens no
  design. It only downloads what has changed. Your projects and your accounts stay as they are; the receipts of `prints` are
  marked as of an earlier version, and that check has to be run again.
- **An AppImage with an AppArmor profile needs a new one**: the profile is for one path, and the file has another name.

#### Coming from `v0.1.0-beta`

- **Run `setup` again**, with `--bambu`: it downloads its Python whole and removes what the old version had set up.
- **An AppImage with an AppArmor profile needs a new one**: the profile is for one path, and the file has another name.
- **Your projects have to be converted.** Their files and fields are in Spanish, and this version does not read them.
  `talos convert <project> <new folder>` makes a copy with today's names and does not touch yours; the app offers it too when
  you open one. The receipts and the sign-offs do not pass: run the checks again and sign off again.
- **Scripts and agents of yours** have to use the names in English, of commands, fields and variables. The
  [release notes](https://github.com/talosatelier/talos/releases/tag/v0.2.0-beta) have the list of the commands.
- **The jobs of before are not read**, and stay where they were.

### Build it yourself

> **Requirements:** Linux x86_64. To build: `git`, a C compiler and linker (on Ubuntu, `sudo apt install git
> build-essential`: without it, Rust stops at «linker `cc` not found»), Rust 1.94.1 (with
> [rustup](https://rustup.rs), `cargo` downloads that version by itself:
> [`rust-toolchain.toml`](rust-toolchain.toml)), Python 3.10 (or [`uv`](https://docs.astral.sh/uv/), which can
> download it: Ubuntu 24.04 does not ship 3.10) and Node ≥ 22.18. For agents in the app: bubblewrap (`bwrap`).
> On Ubuntu 24.04, running from source needs [one more step](#ubuntu-2404-from-source).
> Bambu Studio (AppImage) is needed only for `prints`.

#### Build the app (AppImage and `.deb`)

```sh
cd app && npm ci && bash empaquetar.sh       # → AppImage and .deb in app/salidas/paquete/
```

Then, with `TALOS` being the path of the AppImage (or `talos` with the `.deb`):

```sh
TALOS setup --bambu <path to Bambu_Studio….AppImage>   # downloads its own Python and libraries (asks first)
TALOS doctor                                             # what is installed, what is missing
TALOS example ~/knee                                      # an example project for the five checks (needs Bambu Studio)
~/knee/probar.sh
```

`setup` needs no admin rights and does not touch the system Python. Details in
[`install/README.md`](install/README.md) and [`app/README.md`](app/README.md).

#### From source

From the repository root, in this order (the same as the CI):

```sh
bash workers/probar.sh --setup-only        # Python environment for the checks in .venv/ (first run: downloads CadQuery, MuJoCo…)
bash scripts/check.sh                       # core: cargo fmt, clippy and tests (uses .venv/)
bash workers/probar.sh                      # the checks' tests (uses the talos binary built above)
cd app && npm ci && npm run construir
npx --no install-electron                   # downloads Electron, about 120 MB, without showing progress
npx electron . --project <project folder> --server ../core/target/debug/talos-ventana     # built by check.sh
```

The last line opens a window. On an Ubuntu without a desktop, the checks also need `libgl1 libxrender1`, and Electron
`libgtk-3-0t64 libnss3 libasound2t64 libgbm1` (on 22.04, `libgtk-3-0` and `libasound2`) and a display.

##### Ubuntu 24.04, from source

Ubuntu 24.04 only lets programs with an AppArmor profile create user namespaces, and both Electron's sandbox and the
agent's need them: without a profile the window does not open («The SUID sandbox helper binary was found, but is not
configured correctly»). The `.deb` installs its own. From source, give one to this copy's Electron, once, from the
repository root:

```sh
electron="$(readlink -e app/node_modules/electron/dist/electron)" &&
  printf '%s\n' 'abi <abi/4.0>,' 'include <tunables/global>' \
    "profile talos-electron \"$electron\" flags=(unconfined) { userns, }" |
    sudo tee /etc/apparmor.d/talos-electron &&
  sudo apparmor_parser -r /etc/apparmor.d/talos-electron
```

If it writes nothing, you are in another folder or Electron is not downloaded yet. It also covers the agents the app
launches. The profile names a file in your folder: any program of yours could take its place and use that permission. It
serves one copy of the repository, whose path cannot have `"`, `\`, `*`, `?`, `@` or brackets. If you move it, run it
again; to remove it,
`sudo apparmor_parser -R /etc/apparmor.d/talos-electron && sudo rm /etc/apparmor.d/talos-electron`. Do not start the app
with `--no-sandbox`, and there is no need to turn the restriction off for the whole system.

Calling a check from the terminal, from the repository root after the build:

```sh
export PATH="$PWD/core/target/debug:$PWD/.venv/bin:$PATH"             # the talos you just built, and the checks' Python
export TALOS_EXECUTORS="$PWD/workers/ejecutores.ejemplo.json"        # which program runs each check
talos explain                                  # which checks can run here
talos explain prints                       # what it needs: fields, files, codes
talos measure args.json --until-done            # run a check and wait for its receipt (prints also needs BAMBU_APPIMAGE)
talos stages .                                  # which stage of the project comes next
talos export . assembly                       # assembly.json as a robot for MuJoCo (USD: --format usd); a demo, not a check
```

In the last two, `.` is the folder of a project: run them from there, not from the repository.

## Repository layout

| Folder | What |
|---|---|
| [`core/`](core/) | Rust core: `talos` CLI, `talos-mcp`, job queue, installer, read-only server for the app |
| [`workers/`](workers/) | The checks, in Python (`talos_trabajadores`) |
| [`contracts/`](contracts/) | JSON Schemas: receipt, command declarations, assembly, datasheet, loads, materials; contracts between the app, the launcher and the engine |
| [`app/`](app/) | Desktop app (Electron), agent launcher and engine, packaging |
| [`skill/`](skill/) | Agent skill: the five-stage workflow and how to read receipts |
| [`datasheets/`](datasheets/) | Datasheets of bought components |
| [`test_parts/`](test_parts/) | Synthetic parts and assemblies used by the tests |
| [`install/`](install/) | `talos setup`, the pinned Python environment, the example project |
| [`docs/`](docs/) | Architecture and design notes |
| [`DECISIONS.md`](DECISIONS.md) | Every design decision, with its reason |

Everything is in English: the documentation, the commands, the names in the files and the messages. Only the identifiers
and the comments of the older code are still in Spanish, and they change little by little. Some names you will still meet
inside the folders: `talos-nucleo` = core, `talos-contrato` = contracts, `talos-ventana` = server of the desktop app,
`talos_trabajadores` = the checks, `pruebas` = tests.

**A project from before 23-12-2026**, as those of `v0.1.0-beta`, has its files and fields in Spanish and
[has to be converted](#coming-from-v010-beta).

## Contributing

TALOS is open source and contributions are welcome: code, checks, datasheets of components, tests on your machine,
bug reports.

- Start with [`CONTRIBUTING.md`](CONTRIBUTING.md): how issues and pull requests work, and the rules for using AI
  tools.
- Looking for a first task? Issues labelled
  [`good first issue`](https://github.com/talosatelier/talos/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
  or [`help wanted`](https://github.com/talosatelier/talos/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22).
- [`ROADMAP.md`](ROADMAP.md): what comes next and you can take: voice notes, heat and vibration simulations, launching
  MuJoCo, Newton and Isaac from TALOS… Ideas that are on no list are welcome too.
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md): how we treat each other.
- **Security problems:** never in a public issue. See [`SECURITY.md`](SECURITY.md) (email talosteam.dev@gmail.com).

**Contact:** talosteam.dev@gmail.com

**Maintained by** [Ale M.](https://www.linkedin.com/in/alexmiguelez) · [@AAlexmc](https://github.com/AAlexmc)

## License

[MIT](LICENSE) © 2026 AAlexmc and the TALOS contributors.

The TALOS illustration and icon in [`brand/`](brand/) were generated with AI; their files keep their C2PA content
credentials, which say so.
