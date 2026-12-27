# How TALOS works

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
| Core ([`core/`](../core/)) | Rust | Job queue on disk, limits, receipts, the `talos` CLI and the `talos-mcp` server (stdio) | Interpret what a receipt measured |
| Checks ([`workers/`](../workers/)) | Python 3.10, CadQuery/OCCT, trimesh, manifold3d, MuJoCo, scikit-fem | The rules and the thresholds | Know who called them |
| Contracts ([`contracts/`](../contracts/)) | JSON Schema | The single definition of what passes between modules | Run anything |
| App ([`app/`](../app/)) | Electron, TypeScript | Show the project, send messages, launch and stop agents | Compute a verdict |
| Agent engine ([`app/electron/motor/`](../app/electron/motor/)) | TypeScript (Node), bubblewrap | Call the model, run tools in the sandbox, ask for permission | Choose the folder, the provider or the permissions: it gets them from the launcher |

Bambu Studio and gmsh are separate programs that TALOS calls; they are never linked in.
More in [`docs/esquema.md`](esquema.md) and [`docs/arquitectura.md`](arquitectura.md).

## Repository layout

| Folder | What |
|---|---|
| [`core/`](../core/) | Rust core: `talos` CLI, `talos-mcp`, job queue, installer, read-only server for the app |
| [`workers/`](../workers/) | The checks, in Python (`talos_trabajadores`) |
| [`contracts/`](../contracts/) | JSON Schemas: receipt, command declarations, assembly, datasheet, loads, materials; contracts between the app, the launcher and the engine |
| [`app/`](../app/) | Desktop app (Electron), agent launcher and engine, packaging |
| [`skill/`](../skill/) | Agent skill: the five-stage workflow and how to read receipts |
| [`datasheets/`](../datasheets/) | Datasheets of bought components |
| [`test_parts/`](../test_parts/) | Synthetic parts and assemblies used by the tests |
| [`install/`](../install/) | `talos setup`, the pinned Python environment, the example project |
| [`docs/`](./) | Architecture and design notes |
| [`DECISIONS.md`](../DECISIONS.md) | Every design decision, with its reason |

Everything is in English: the documentation, the commands, the names in the files and the messages. Only the identifiers
and the comments of the older code are still in Spanish, and they change little by little. Some names you will still meet
inside the folders: `talos-nucleo` = core, `talos-contrato` = contracts, `talos-ventana` = server of the desktop app,
`talos_trabajadores` = the checks, `pruebas` = tests.

**A project from before 23-12-2026**, as those of `v0.1.0-beta`, has its files and fields in Spanish and
[has to be converted](install.md#coming-from-v010-beta).
