# What we reuse from each project

Block B1 (window B), 28-11-2026. Ale's request: «check what we're going to reuse from Nous Research, from Hermes Agent and
the rest». In this block **no third-party code is copied into the repo**: it is only decided (D-004).

Marks, those of `DECISIONES.md`: **[C]** read, run or measured by Claude (window B) on 28-11-2026 ·
**[A]** measured by an agent in an earlier session, not repeated · **[SV]** unverified, with what is missing.

`RN/` = the folder of the earlier research (outside the repo; the clones and the test programs are there).

Criterion for something to go in (note `19` §8): (1) it covers a weak link, (2) the licence allows it, (3) it beats what
we have on a measurement made on this machine, (4) it leaves a receipt. If one fails, the idea is noted and not integrated.

## 1. What goes into v1 (D-002: core + shell commands + MCP server, no desktop app)

| Piece | Way in | Licence read [C] | What is missing to accept it |
|---|---|---|---|
| `rmcp` 3.12.0 (MCP SDK in Rust) | Dependency of the MCP adapter, exact version pinned | Apache-2.0, with a part still MIT (see §3.2) | Compile it and test tasks against real clients: block B3. Nothing run today |
| CadQuery 2.7.0 + `cadquery-ocp` 7.8.1.1 (OCCT) | Python dependency of the workers | Apache-2.0 (CadQuery and OCP); OCCT LGPL-2.1 with exception | Pin versions in the `trabajadores/` package (B4). Legal reading of the LGPL when distributing: [SV] |
| Manifold (`manifold3d` 3.5.5) | Python dependency (assembly: Manifold sweeps, OCCT judges) | Apache-2.0 | Comes in with the assembly slice, not with the first one («does it print?») |
| Bambu Studio 02.08.02.61 | **Separate executable** provided by the user (D-006). Nothing of it in the repo | AGPL-3.0 | Path of the executable as configuration data, not written by hand (B2/B4) |
| Pascal Editor patterns | **Pattern rewritten**, without copying text: contract → operation → executor, shared case table, rejections with a stable code, «what really changed» receipt, deterministic identifiers | MIT | They belong to window A's paths (`contratos/`, `nucleo/`). See §2.5 |
| vcad receipts pattern | **Pattern rewritten**: claim, limit, measured value, fingerprint, current / expired / breached state | Apache-2.0 in the repo (see §3.1) | Already covered in D-012 |

Candidate for v1, **undecided** because there is no measurement: sandboxing the code the agent writes with `bwrap` directly
(installed, 0.6.1 [C]) or with Anthropic's `sandbox-runtime` (Apache-2.0, not installed). See §2.8 and proposal P3.

**No code from Hermes Agent goes into v1.** The reusable code exists and works as a library (repeated today,
§2.1), but it covers agent memory, skills and approval of console commands, which v1 does not have. What is useful
from day one is **Hermes as a whole as one more client of our MCP server**: it needs no work of its own.

## 2. Project by project

Columns: what it is · where it is · licence read by me in the file · way in · v1? · what it needs on our side ·
who verified it.

### 2.1 Hermes Agent (Nous Research)

Source: `RN/pruebas/hermes-escritorio/src/` (clone of `https://github.com/NousResearch/hermes-agent`, tag `v0.23.4`,
commit `8fc0374` [C]). Licence: `LICENSE` at the root, **MIT, «Copyright (c) 2025 Nous Research»** [C]; `pyproject.toml`
declares `license = "MIT"` [C]; none of the files below carries its own header or SPDX [C, grep].
Requires Python `>=3.11,<3.15` [C]; the CadQuery environment the variants use today is Python 3.10.12 [C]: **it does not fit
as a library in the same interpreter** without upgrading that environment.

Test of use as a library, with no agent or gateway: `RN/pruebas/hermes-escritorio/guiones/reutilizar.py` repeated by
me with throwaway `HOME` and `HERMES_HOME`: **rc 0, 7 of 7 tests fine** [C]. What each module pulls in when imported
(modules and lines) is the agent's measurement [A], not repeated.

| Piece | File (lines [C]) | Way in | v1? | What it needs on our side | Verified |
|---|---|---|---|---|---|
| File memory with a hard cap and an injection filter | `tools/memory_tool_store.py` (746) | Pattern rewritten, or code copied with the MIT notice. Pulls in 8 modules [A] | No. Later, if TALOS keeps project notes | Decide whether TALOS has memory; if it is copied, carry the `LICENSE` text | Works on its own: cap → error, injection text → blocked [C] |
| History search: SQLite FTS5 + trigram index | `persistence_assembly.py` (348), `persistence/conversation/search.py` (115), `persistence/sqlite/conversation/_store/search.py` (898) | **Pattern rewritten** (FTS5 and the trigram tokenizer are SQLite's). Copying is not worth it: it pulls in 64 modules and 25 634 lines [A] | No. Later, to search receipts and jobs | Our own schema in the core | Finds word and substring [C] |
| Skills change log with sha256 and rollback | `tools/skill_ledger.py` (633) | Pattern rewritten (the receipt already carries a fingerprint) | No | — | Two entries and rollback [C]. Stores `actor` as «agent» even if another is passed [C] |
| Skills format checker | `tools/skill_linter.py` (227) | Pattern | No. Later, if a skill is shipped with TALOS (`25` §4) | — | Five warnings about an incomplete skill [C] |
| Dangerous commands detector | `tools/approval_detection.py` (1 926) | Does not go in | No | TALOS exposes closed commands, not a console (D-007, D-010) | Detects `rm -rf`, `curl \| sh`, `git push --force` [C] |
| Approval decided by a model | `tools/approval.py` (1 549) | **Never goes in** | — | — | Deleted a test folder without asking [A] |
| Message queue, gateway, cron, code RPC | `gateway/run_busy.py` (1 729), `cron/jobs.py` (3 423), `cron/scheduler.py` (4 369), `tools/code_execution_tool.py` (953) | Does not go in | — | The queue belongs to the core (D-008) | `cron.jobs` creates the job [C]; the scheduler needs the gateway [A]; «every minute» ran every two [A] |
| Desktop app and TUI | `apps/desktop/`, `ui-tui/` | Does not go in (v1 without a desktop app). Ideas for later: visible queue, steer, fork, one line per call with duration | No | — | [A] |
| **Hermes as a whole as an MCP client** | — | **Separate executable**, client of our server | Yes, with no work of our own | One row in the case table with a real client, when the server exists | Called one of our tools over MCP stdio [A]. With a local model it got 3 of 7 report values wrong [A]: the text must come from the receipt (D-012) |
| Idea: one owning process and several faces | — | Pattern | Yes | Already D-007 and D-008 | — |

### 2.2 Herdr / `herdr-core`

Source: `RN/pruebas/herdr-core/` (official binary `hc` 0.1.22 [C], `descargas/tar/LICENSE`, `descargas/status.rs`).
Licence: **Apache-2.0** read in the official package's `LICENSE` [C]; the GitHub API gives `Apache-2.0` and branch `master`
[C]. The `LICENSE` of the installed desktop app is also Apache-2.0 [C].

| Piece | Where | Way in | v1? | What it needs on our side | Verified |
|---|---|---|---|---|---|
| State declared by the program (OSC 7501: `idle`, `working`, `done`, `blocked`, `error`, with `progress`) | `descargas/status.rs` | Pattern: the same state names in the job receipt; emitting the OSC line is optional | Names yes; emission later | Job `estado` field in `contratos/` (A's path) | Fields read in `status.rs` [C]. It shows in the Herdr app [A]; its TUI ignores it [A] |
| `herdr-core` as a job queue | binary `hc` | **Does not go in as a dependency.** Optional as a separate executable for whoever already uses it | No | — | Does not tell a memory cut from a `kill -9` [A]; loses output beyond ~1 000 lines [A] |
| Memory cap per job with `systemd-run --wait` in service mode | — (not Herdr's) | Pattern for the core's queue | Yes, A decides | Test it inside `nucleo/` | Gives an explicit `oom-kill` [A] |
| Window and «mods» | — | Does not go in | — | — | A mod cannot draw 3D [A] |

### 2.3 SolidCraft

Source: `RN/pruebas/apps-cad/sc/solidcraft-0.49.1-linux-x86_64/share/doc/solidcraft/` (`LICENSE-MIT`, `LICENSE-APACHE`,
`NOTICE`) and `RN/pruebas/apps-cad/ref/solidcraft/LICENSE-BRAND`. Declared repo: `https://github.com/bherbruck/solidcraft`.
Licence [C]: **MIT or Apache-2.0** at your choice, «Copyright (c) 2026 SolidCraft contributors». **Exception read in full**:
`crates/ui-kit`, `crates/look`, `crates/theme`, name, logo and icon go under the «SolidCraft Brand and Interface
Licence», which requires written permission to use them in another program. Its geometric core (`solidcore`) is Apache-2.0,
derived from NVIDIA's USD BRep, according to its `NOTICE` [C].

| Piece | Way in | v1? | What it needs | Verified |
|---|---|---|---|---|
| Viewer techniques (section cap, hidden edges), history in a grid | Pattern rewritten; **never** the three brand crates nor their look | No (no desktop app) | — | Licences [C]; techniques [A] |
| As a Rust dependency | Does not go in: 1.35 M lines and 9.95 GB of RAM to compile [A] | — | — | [A] |
| As a second interference judge through its MCP or its command | Separate executable | No. Later | Compare its result with ours on a test specimen | [SV]: the measurement is missing |

### 2.4 vcad

Source: `RN/pruebas/apps-cad/vcad/pkg/package/` (npm package `@vcad/mcp` 0.11.0-main.171) and
`https://github.com/muni-works/vcad`. Licence: see the discrepancy in §3.1. Only the **receipts pattern** is taken
(it worked: current → expired → breached [A]); the core is not (it deforms the STEP on import [A]). No code goes in.

### 2.5 Pascal Editor

Source: `RN/27-datos/repos/editor/` (clone of `https://github.com/pascalorg/editor`, commit `d1a23f1` from 28-11 [C]).
Licence: `LICENSE` **MIT, «Copyright (c) 2026 Pascal Group Inc.»** [C]. The `LICENSE` files of `packages/core` and
`packages/nodes` add a second holder for the rocks code [C]: it does not affect any piece in the table.
It is all TypeScript about buildings: **nothing goes in as a dependency or as code; the pattern is rewritten**.

| Piece | File under `repos/editor/` (lines [C]) | v1? | What it needs on our side | Verified |
|---|---|---|---|---|
| Contract → operation → executor («written once and registered twice») | `wiki/architecture/agent-surfaces.md` (165), `packages/core/src/agent-tools/contract.ts` (88), `packages/mcp/src/tools/shared-tools.ts` (941) | Yes (D-007) | A `Contrato` type in `contratos/` from which the command and the MCP tool come | Sentence read on line 36 [C] |
| Shared case table run by each layer | `packages/core/src/agent-operations/__fixtures__/cases.ts` (1 003) | Yes (D-007) | Table in JSON run by worker, command and MCP with a real client | Exists [C]; that three executors run it [A] |
| Rejections as an answer, with a stable code | `agent-surfaces.md` line 28, `packages/mcp/src/tools/errors.ts` (44) | Yes | Closed list of codes per command, with «what would work instead» | Text read [C] |
| «What really changed» receipt and `unchanged` | `packages/core/src/agent-operations/achieved.ts` (62) | Yes | Compare before and after in every command that modifies | `unchanged: true` read on lines 44 and 60 [C] |
| Deterministic identifiers per effect (SHA-256 of `efecto:n`) | `packages/core/src/runtime/ids.ts` (84) | Yes, for parts and jobs; not for faces | Define what «effect» is (fingerprint of code + parameters + order) | `effectIds` read on line 76 [C]. Only stable if the creation order does not change [A] |
| Decisions format | `DECISIONS.md` (87) | Already used in `DECISIONES.md` | — | [C] |
| Retiring a tool without breaking the agents (`tool_retired`) | `packages/core/src/agent-tools/retired.ts` (44) | Later | Map old name → replacement | Read [C] |
| Saving with expected version + fingerprint + emptying guard | `packages/mcp/src/storage/types.ts` (198) | Later | With the persistent document | Exists [C]; behaviour [A] |
| Decoupled scene with patch and dependencies; «point and ask»; capture with pose; verified installer | several | Later (desktop app, distribution) | — | [A] |
| Web viewer, building model, IFC, 60 MCP tools, assets | — | **Does not go in** | — | Assets without documented licence [A] |

### 2.6 text-to-cad

Source: `RN/pruebas/text-to-cad/src/whl/` (wheel `cad` 0.11.17, `https://github.com/earthtojake/text-to-cad`).
Licence: `LICENSE` inside the wheel, **MIT, «Copyright (c) 2026 Thompson Labs LLC»** [C].
Way in: **separate executable**, later, for manufacturing rules before slicing (it caught two real thin walls
[A]). It does not go into v1, nor as the core. It ships with telemetry on by default, and the environment is not inherited by its child
processes [A]: it has to be turned off in the environment **and** in its `settings.json`. Criterion (3) not met: it remains to measure whether its
rules beat the gate on synthetic test specimens.

### 2.7 three-cad-viewer

Source: `RN/pruebas/visor-web/src/node_modules/three-cad-viewer/` (5.2.1,
`https://github.com/bernhard-42/three-cad-viewer`). Licence: **MIT, «Copyright 2021 Bernhard Walter»** [C].
Declared dependencies: `three` 0.187.0, `postprocessing`, `n8ao` [C] (their licences: [SV]).
Way in: dependency of an optional web viewer. **It does not go into v1** (no desktop app). It accepted our meshes in ~25 min [A].

### 2.8 Anthropic's sandbox (`sandbox-runtime`, command `srt`)

Source: `https://github.com/anthropics/sandbox-runtime` (the `anthropic-experimental/…` address cited by note `08`
redirects there [C]). No local clone. Licence: `LICENSE` **Apache-2.0, «Copyright 2025 Anthropic»** [C];
`package.json`: `@anthropic-ai/sandbox-runtime` 0.0.83, Node ≥ 22.12 [C]. Its README presents itself as «Beta Research
Preview» [C]. On Linux it uses `bubblewrap`, `socat` and `ripgrep`: all three are installed here, and Node 22.22.1 [C].

Way in: **separate executable** that wraps the worker that runs agent code. **Nothing run**: [SV] whether it
sandboxes our CadQuery worker and how long it takes. Alternative: `bwrap` directly from the core, without Node.

### 2.9 `rmcp` (official MCP SDK in Rust)

Source: `https://github.com/modelcontextprotocol/rust-sdk`; crates.io: 3.12.0 from 26-11-2026, needs Rust 1.88 [C]
(1.94.1 here [C]). Licence: see §3.2. Way in: **dependency** of the MCP adapter, exact version. Goes into v1.
Whether it implements tasks and how clients behave: [A], tested by B3. It is not in the local cargo registry [C].

### 2.10 Manifold

Source: `RN/copia-trabajo/variantes/montaje-manifold/libs/manifold3d-3.5.5.dist-info/`
(`https://github.com/elalish/manifold`). Licence: **Apache-2.0** in `licenses/LICENSE` [C].
Way in: Python dependency. Comes in with the assembly slice. The variants carry it copied in `libs/`: in the repo
it goes in as a declared dependency, not as a copied folder (B2 inventories it).

### 2.11 CadQuery and OCCT

Source: Python 3.10 environment used by the variants (`cadquery` 2.7.0, `cadquery-ocp` 7.8.1.1.post1 [C]).
- CadQuery: `licenses/LICENSE`, **Apache-2.0** [C]. Pulls in `trame`, `trame-vtk`, `casadi`, `nlopt`, `ezdxf` [C].
- `cadquery-ocp`: **the wheel carries no licence file** [C]. Read in the official source: OCP Apache-2.0
  (`CadQuery/OCP`, branch `master`) and OCCT **LGPL-2.1 with the Open CASCADE exception** (`Open-Cascade-SAS/OCCT`,
  branch `master`: `LICENSE_LGPL_21.txt` and `OCCT_LGPL_EXCEPTION.txt`) [C]. Read on the main branch, not on the tag
  of version 7.8.1: [SV] that they match.
Way in: Python dependency of the workers (D-005). Goes into v1. When distributing, the LGPL requires being able to replace the
library; going as a separate wheel it should be met: legal reading [SV].

### 2.12 Slicers

| Slicer | Where | Licence [C] | Way in | v1? | Verified |
|---|---|---|---|---|---|
| Bambu Studio 02.08.02.61 | `~/Applications/BambuStudio.AppImage`; source `https://github.com/bambulab/BambuStudio` | **AGPL-3.0** (`LICENSE`, branch `master`) | Separate executable (D-006) | Yes | Slices from the command line [A]; version [A] |
| OrcaSlicer | **Not installed** [C]; `https://github.com/OrcaSlicer/OrcaSlicer` (`SoftFever/OrcaSlicer` redirects there [C]) | **AGPL-3.0** (`LICENSE.txt`, branch `main`) | Separate executable (D-006) | No. Second slicer, later | Nothing sliced [A]. Same G-code marks with a Bambu printer: [SV] |

The licences were read on the main branch, not inside the AppImage: [SV] that the installed binary carries the same text.

### 2.13 Others, from notes `19` §8 and `25` §4

Libraries and programs (none goes into v1):

| What | Licence | Planned way in | Verified |
|---|---|---|---|
| CoACD (convex decomposition) | MIT [C, `SarahWeiii/CoACD`] | Dependency, when exporting to simulation | Licence only |
| MuJoCo (judge of mass and inertia of what is exported) | Apache-2.0 [C, `google-deepmind/mujoco`] | Dependency, when exporting to simulation | Licence only |
| `bd_warehouse`, `cq_warehouse` (parametric parts) | Apache-2.0 [C, `gumyr/…`] | Dependency, with the library of bought parts | Licence only |
| build123d | Apache-2.0 [C] | Not planned (we stay with CadQuery) | Licence only |
| trimesh | MIT [C] | Whatever the B2 inventory says | Licence only |
| FreeCAD, KiCad (`kicad-cli`), Blender | [SV]: not read | Separate executables, later | — |

Ideas without code, which are only rewritten (none read by me in its source; all [A] except where stated):

| From whom | Idea | v1? |
|---|---|---|
| MCP specification and guides | Job identifier = fingerprint of input + command + version; fixed surface of ≤ 10 tools; `estado(id, esperar ≤ 30 s)` | Yes: D-007 and D-008 |
| A commercial AI CAD assistant | Planning and executing kept separate; health gates that knock down the result; closed vocabulary of «why I don't know» | Yes as the shape of the receipt (A decides), rewritten; nothing of theirs goes into the repo |
| implicit.build | Publish your own error against a case with a known solution | Yes as a rule for the test batteries |
| PTC / Onshape, Braid | The command is written once and can only produce manufacturable geometry | Later |
| SolidWorks 2027, Agrawala 2003 | Assembly manual: new part in colour, visibility thresholds | Later |
| Cutaway, nTop, Yaji, Ansys SimAI, Ushijima, MotionGen, AI Repertoires | See `19` §8 | Later |
| McMaster-Carr | The catalogue as a reference for dimensions, **not** as a source of files (its terms forbid it [A]) | Later |
| Patok Lab; KISSsoft · Gleason | Ruled out; pending | — |

## 3. Findings that change something

1. **vcad declares two different licences.** The `package.json` of the npm package `@vcad/mcp` says `MIT`; the repo's `LICENSE` and
   README say Apache-2.0, «Copyright 2026 Municipal Robotics Corporation», and there is no `LICENSE-MIT` nor
   `LICENSE-APACHE` [C]. Note `10` §4 gave no licence. Since only the pattern is taken, it blocks nothing.
2. **`rmcp` is not clean Apache-2.0.** crates.io says `Apache-2.0`, but the repo's `LICENSE` opens with a transition
   from MIT to Apache-2.0: contributions without relicensing permission stay under MIT, and the file carries both texts
   [C]. In the SPDX inventory (D-006) it goes as «Apache-2.0 and MIT», with both notices.
3. **Hermes does not fit in the workers' interpreter today** (it needs Python ≥ 3.11; the CadQuery environment is 3.10).
4. **The `cadquery-ocp` wheel carries no licence inside**; OCCT's (LGPL-2.1 with exception) has to be cited separately.
5. **Two repos moved**: `sandbox-runtime` is in `anthropics/`, OrcaSlicer in `OrcaSlicer/`.
6. SolidCraft's brand licence, which note `10` took as checked, **is confirmed** by reading it in full.

## 4. Proposals for `DECISIONES.md` (window A numbers them)

- **P1.** In the dependency inventory, the licence is copied from the licence file, not from the registry field
  (cases vcad and `rmcp`). Checkable rule: `cargo deny` or `cargo about` for Rust and reading `licenses/` for Python.
- **P2.** No code from Hermes goes into v1; the patterns are rewritten when needed. Hermes is one more client.
- **P3.** The sandbox for the agent's code is decided with a measurement: `bwrap` directly versus `srt`, on the
  real worker (added time, what it blocks, what it breaks in CadQuery). Until then nothing is chosen.
- **P4.** The state names of a job are those of OSC 7501 (`idle`, `working`, `done`, `blocked`, `error`).

## 5. What this review does NOT cover

- The licence of each project was read, **not those of their transitive dependencies** (those of `rmcp`, of CadQuery,
  of `three-cad-viewer`). The SPDX inventory of D-006 is missing.
- Nothing was compiled or run except the Hermes library test. `rmcp`, `srt`, OrcaSlicer and the MCP tasks
  remain unrun on this machine.
- The measurements marked [A] (sizes, times, failures of other programs) were not repeated.
- The licences read on GitHub are those of the main branch as of 28-11-2026, not of the tag of the version used.
- No legal reading: what the AGPL requires when launching a slicer as a separate process and what OCCT's LGPL requires
  when distributing remain [SV] until before publishing (D-006).
- The pages of the commercial assistants, McMaster-Carr, implicit.build and the other sources of ideas were not reread.
