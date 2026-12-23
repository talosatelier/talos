# TALOS overview — modules, flow and what changes with what is coming (19-12-2026)

> **Last updated on 19-12-2026, before the agent engine.** Since then the app runs its own agent engine instead of
> Claude Code (D-230), with its terminal sandboxed without network; for the engine and its sandbox see
> [`contratos/ventana/MOTOR.md`](../contratos/ventana/MOTOR.md). The launcher, the agents page and the installer,
> marked below as «on a branch», are done and in `main`; the component picker is still to do. Branch names and pull
> request numbers below are from the development history and do not exist in this repository; the limit of CI minutes
> a month was that of the earlier private repo.

The whole picture on one page. The detail of each layer is in `arquitectura.md` (v0, from 28-11: it still holds for the
core; the «no desktop app» part was replaced by D-079). Marks: **done** (in `main`) · **on a branch** (done, not integrated) ·
**to do**. What carries **[C]** was measured on 19-12 on `main` = `9d24bb0`.

## 1. Goal

Type «design this part for me» in the application, see it appear in 3D and see its checks, each one with its receipt.

## 2. Modules

```mermaid
flowchart TB
  persona([Person]) --> pagina
  pagina["<b>Page</b> · ventana/src<br/>viewer, columns, settings"]
  selector["<b>Component picker</b>"] -.-> pagina
  pagina -->|validated messages| lanzador["<b>Agent launcher</b> · ventana/electron/lanzador<br/>permissions, spend, stop"]
  lanzador -->|starts and watches| agente["<b>Agent</b> · separate program<br/>Claude Code + habilidad/"]
  agente -->|asks for checks over MCP| nucleo["<b>Core</b> · nucleo/<br/>talos-mcp, job queue, caps"]
  terminal["<b>talos command</b> · terminal"] --> nucleo
  nucleo --> pruebas["<b>Checks</b> · trabajadores/<br/>se_imprime · medir · encaja · simula · aguanta"]
  fichas[("<b>fichas/</b><br/>bought components")] --> pruebas
  pruebas -->|receipts| disco[("<b>Project folder</b><br/>parts, assembly, receipts")]
  agente -->|writes parts| disco
  disco --> servidor["<b>Read-only server</b> · nucleo/talos-ventana"]
  servidor -->|reports each change| pagina

  classDef hecho fill:#e3f4e8,stroke:#2f7d4a,color:#12351f
  classDef rama fill:#fdf0d5,stroke:#b07112,color:#4a2f06
  classDef falta fill:#f1f1f4,stroke:#8a8a96,color:#33333b,stroke-dasharray:5 4
  class pagina,nucleo,terminal,pruebas,fichas,disco,servidor hecho
  class lanzador rama
  class selector falta
```

Green: in `main`. Amber: done, on a branch. Grey: to do. The installer (on a branch) packages the page, the launcher and the server.

| Module | Does | Never does |
|---|---|---|
| Page (`ventana/src`) | Shows and sends messages | Compute a verdict; choose folder, permissions or programs |
| Launcher (`ventana/electron/lanzador`) | Starts, watches and stops agents; keeps track of the spend | Show anything; touch credentials |
| Server (`talos-ventana`) | Reads the project and reports changes | Write in the project |
| Core (`talos-nucleo`) | Queue, caps, receipts on disk | Interpret the `datos` of a receipt |
| Checks (`trabajadores`) | The rules and the thresholds | Know who called them |
| Contracts (`contratos/`) | Single definition of what passes between modules | Run anything |

## 3. Flow of a brief

```mermaid
sequenceDiagram
  actor P as Person
  participant V as Page
  participant L as Launcher
  participant A as Agent
  participant T as TALOS (MCP)
  participant D as Project on disk
  participant S as Server

  P->>V: «Bracket for this servo» + chosen components
  V->>L: agente.lanzar
  L->>L: validates, checks caps and copies the datasheets into the project
  L->>A: brief + skill + TALOS
  loop until there is no «falla» or the cap is reached
    A->>D: writes the part
    A->>T: se_imprime, medir, encaja, simula, aguanta
    T->>D: receipt
    D-->>S: change
    S-->>V: part and checks up to date
  end
  A-->>L: finished + spend
  L-->>V: summary
  P->>V: looks, corrects or accepts
```

The screen does not wait for the agent: part and receipts arrive through the disk and the server, as today. If the launcher fails, what
has already been checked stays in view.

## 4. What was measured today [C]

| What | Measurement | Consequence |
|---|---|---|
| Adding a check to the chain | The list of the five is written by hand in **4 product files**: `recibos.rs` (twice), `veredictos.ts`, `informe_proyecto.py`, `recibos.schema.json` | D-090 |
| Dependencies between checks | `simula` and `aguanta` use `encaja` internally; `aguanta`, also `simula`; `comun` depends on `laminado` | D-091 |
| Tools for the agent | 8 of 10 taken (D-049) | D-092 |
| CI of a PR | Up to #53, ~37 min when opening it and another ~37 when integrating it, also if it only touched documents. Since #53 it runs only what it touches: #52 (documents) took 32 s | D-094 (done) |
| Application tests in the CI | Only types and unit. The browser and Electron ones **do not run there**: only on the machine of whoever is programming | D-094 |
| Branches not integrated | `u9-instalador` goes in clean. `u5a-lanzador` clashes in 3 files (`electron/main.ts`, `preload.ts`, `pruebas/electron/ayuda.ts`). `f1-fuerza` clashes in another 3 (`PanelVisor.tsx`, `Simulaciones.tsx`, `controles.spec.ts`) | D-089 |

## 5. How the coming checks affect it

| New check | Question it answers | Where it goes | What it needs first |
|---|---|---|---|
| **Stresses** (finite elements) | The same as `aguanta`, with another method | Inside `aguanta`, as a method to choose. No new command or tool | Comparing against formulas on known cases. Today it is a «demo» (D-083) |
| **Power** (voltage, current, pins) | «Can this be plugged into this?», which nobody answers today | New command, `alimenta`. Takes slot 9 | Electrical data in the datasheet; defined by the picker sketch |
| **Compare** two versions | «What has changed?» | Terminal and desktop app. It measures nothing: it reads two receipts | Nothing |
| **View** a zone | «Show me where it fails» | Slot 10 | Nothing |
| **Receipt cross-check** (C11) | «Is this receipt really the one that came out?» | Done (D-140): in the core, before giving a receipt as input to another command. A new command that receives receipts only marks them in its declaration (`x-recibo-de`) | Nothing. It does not protect against whoever writes in the state folder |

Cost in time: each new check lengthens the CI's `motor` job (~37 min on 19-12; its cap is now 75 min), and the month's
minutes are limited. That is why D-094 goes **before** the first one, and each new command says in its PR how many minutes it adds.

## 6. Order

1. `u9-instalador` → `main`. Then `u5a-lanzador` adapted on top → `main`. `f1-fuerza`, with Ale's sign-off.
2. Typing box switched on: the agent page (conversation, permissions, spend). The launcher brings no screen.
3. CI that runs only what the change touches: done (PR #53).
4. First real brief, with Ale watching: a simple part with the XL330-M288-T.
5. C11, cross-checked receipts: done (D-140 to D-144). Single chain list and the shared code into `comun/`.
6. Picker sketch → electrical data in the datasheet → picker → `alimenta`.

## 7. Unverified

- The launcher against the real API: on 19-12 it had only been tested with a simulated API. Since then the engine has
  done one real task with an Anthropic key and has been tried with a local model through Ollama (D-274, D-280).
- Network: the engine runs every shell command in bubblewrap with `--unshare-all`, which includes `--unshare-net`, so
  an approved command has no network (`ventana/electron/motor/encierro.ts`). With your own agent over MCP, its own
  sandbox applies, not TALOS's.
- That the GitHub plan is the free one (2 000 min a month): the account does not allow seeing it with today's permissions.
- The screen is not tested in the CI: a GitHub «green» says nothing about it.
