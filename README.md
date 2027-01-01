<div align="center">

<img src="brand/talos-ilustracion.jpeg" alt="TALOS illustration: an automaton in profile, drawn in purple engraving style, with a small bird perched on its fingertip" width="520">

# TALOS

### From a sketch to a walking robot. With proof.

An AI agent designs the parts of your robot. TALOS checks that they print, fit and hold.

[![CI](https://github.com/talosatelier/talos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/talosatelier/talos/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-555)](LICENSE)
[![Status: beta](https://img.shields.io/badge/status-beta-4B0BA0)](#beta-what-is-not-built-or-tested-yet)
![Platform: Linux x86_64](https://img.shields.io/badge/platform-Linux%20x86__64-555)

**[Download for Ubuntu](https://github.com/talosatelier/talos/releases/download/v0.3.0-beta/TALOS-0.3.0-amd64.deb)** · **[Get started](#getting-started)** · **[What it does](#what-it-does)** · **[What is not ready](#beta-what-is-not-built-or-tested-yet)** · **[Docs](#documentation)**

</div>

<!-- DEMO VIDEO: the GitHub player goes on the line below (the uploaded video's URL, alone in its paragraph). -->

https://github.com/user-attachments/assets/35d33023-94fe-4cf6-ac37-08710d00cc99

<p align="center"><sub><b>Product in development: some of what you see is not built yet.</b> <a href="docs/status.md#what-the-video-shows-and-what-is-real">What is real in the video</a></sub></p>

## Getting started

You need a PC (x86_64) with Ubuntu 22.04 or 24.04.

**1. Install it.** Download
[`TALOS-0.3.0-amd64.deb`](https://github.com/talosatelier/talos/releases/download/v0.3.0-beta/TALOS-0.3.0-amd64.deb) and, in
the folder where you saved it:

```sh
sudo apt update
sudo apt install ./TALOS-0.3.0-amd64.deb
talos setup    # downloads 416 MB
talos          # opens the app
```

**2. Give it an agent.** In *Settings → Accounts*, add your key, or a model on your own computer with Ollama or
other services.

**3. Ask for something.** Press *New task*, choose a folder and write what you want to make. You can add photos.

To check how a part prints, TALOS also needs [Bambu Studio](https://github.com/bambulab/BambuStudio/releases):
`talos setup --bambu <path to its AppImage>`.

- The AppImage, how to remove TALOS, or a project from `v0.1.0-beta`: [installing TALOS](docs/install.md).
- Do you already use another agent program? [Run TALOS's checks from it](docs/trae-tu-agente.md), with no account in the app.

## What it does

### Checks every part

Each check leaves a **receipt**: the verdict, what was measured and what was *not* checked.

https://github.com/user-attachments/assets/a5e00daf-30ca-4057-bdeb-49e77f3b3eb8

| Check | The question it answers |
|---|---|
| **Prints** | Does it print as it is? |
| **Measure** | How heavy is it, and where is its centre of mass? |
| **Fits** | Does everything go together, step by step, without hitting anything? |
| **Simulate** | Can the motors hold the robot up? |
| **Holds** | Is it strong enough? |

### Shows the wiring of your robot

*Electronics* puts every board, motor and wire inside the robot, in 3D, and draws the same design as a schematic. Choose a
wire and it lights up in both. **TALOS only draws it: it does not check that the wiring is right or safe.**

https://github.com/user-attachments/assets/66f46a7f-7f1a-4952-8dd5-e2b229f22d84

### Plans how to machine it

Choose the part, your machine and your tools. TALOS works out how to hold it, every cut and the G-code, and simulates it.
**Nothing it writes has been cut on a real machine yet.**

https://github.com/user-attachments/assets/f79a0854-713d-44f1-909e-c26058a0c6ee

### Takes your robot to a simulator

*Export* gives you the robot for NVIDIA Isaac Sim and Isaac Lab, Newton or MuJoCo. The T-rex, our first robot, walks
**in simulation**: it is not printed yet, and it was trained outside TALOS.

https://github.com/user-attachments/assets/2a958711-88cb-4a64-b48c-4b6bb4219f70

### Our first robot: a T-rex, in beta

**[talosatelier/t-rex](https://github.com/talosatelier/t-rex)** has its CAD (STEP and STL), the robot for MuJoCo, what we trained
its walk with, and recordings of it walking, roaring and picking up a ball, all in simulation. **Do not print it yet:** by our own
calculation, its legs would crack within hours. **V1, with new feet and stronger legs, is coming soon.**

## Beta: what is not built or tested yet

- **Linux only,** and tried on a clean Ubuntu only in virtual machines.
- **NVIDIA:** one small Nemotron model (3.5 Bolt E2B) has been tried in the app, with Ollama. It reads files and runs
  commands, but it did not manage to check or design a part. The bigger ones are untested. To export for Isaac or Newton you
  have to add `usd-core`, which the packages do not include.
- **Agents** have worked for real only with Anthropic and Ollama. The other providers in the list are untested.
- **Strength is calculated.** Nobody has broken a part to confirm it.
- **Machining is only simulated,** and the simulation does not see forces or vibration.
- **Electronics shows your wiring in 3D and as a schematic.** Electrical checks are in progress. Until they're ready, have
  someone who knows electronics review it before you connect a battery. The example is a design; it hasn't been built.
- **Coming soon:** voice, hooks, and simulations of heat, fluids and vibration.
- **In the video on top,** the reference drawings, the shopping list and the catalog are design sketches.

[The whole list](docs/status.md), with what each thing covers and what it does not.

## Documentation

| Page | What is in it |
|---|---|
| [Installing](docs/install.md) | Packages, removing it, building it yourself |
| [What it does](docs/features.md) | Every check and every part of the app |
| [What is new](docs/changelog.md) | Version by version |
| [How it works](docs/how-it-works.md) | The pieces inside, and what each folder has |
| [Local models](docs/local-models.md) | NVIDIA Nemotron, Ollama, LM Studio, vLLM, llama.cpp |
| [Security](SECURITY.md) | What the sandbox of the agents covers, and how to report a problem |
| [Decisions](DECISIONS.md) | Why everything is the way it is |
| [Use TALOS from another agent](docs/trae-tu-agente.md) | Claude Code (the only one tried), Claude Desktop, Codex, Grok Build, Hermes |

### From source

What you need, and the commands to build and run it: [from source](docs/install.md#build-it-yourself).

## Contributing

Code, checks, datasheets, tests on your machine, bug reports: everything helps. Start with
[`CONTRIBUTING.md`](CONTRIBUTING.md), pick a
[good first issue](https://github.com/talosatelier/talos/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) or
look at the [roadmap](ROADMAP.md). We follow a [code of conduct](CODE_OF_CONDUCT.md). Security problems never go in a public
issue: see [`SECURITY.md`](SECURITY.md).

**Contact:** talosteam.dev@gmail.com · **Maintained by** [Ale M.](https://www.linkedin.com/in/alexmiguelez) ·
[@AAlexmc](https://github.com/AAlexmc)

## License

**[MIT License](LICENSE)** © 2026 AAlexmc and the TALOS contributors. You can use it, change it and share it, also in
commercial products, as long as you keep the notice.

<sub>The illustration and the icon in [`brand/`](brand/) were generated with AI, and their files say so (C2PA). NVIDIA, Isaac and
Nemotron are trademarks of NVIDIA Corporation; TALOS is not affiliated with or endorsed by NVIDIA.</sub>
