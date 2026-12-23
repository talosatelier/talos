# TALOS core (minimal)

Long jobs on disk, without a daemon (D-008, D-013). Rust, five crates (and `talos-ventana`, the desktop app's
service):

| Crate | What |
|---|---|
| `talos-contrato` | Receipt types (`talos-receipt/1`, schema v0.2), request, progress, `job_id` and validation against `contracts/receipt.schema.json` (the repo's file, embedded at compile time). The declarations of `contracts/commands/` (embedded at compile time) and the passing of the arguments into the request (`declaracion.rs`) |
| `talos-nucleo` | Jobs on disk, turns, supervisor, memory cap, `status`, `cancel`; the generic command and `explain` (`ordenes.rs`), common to both faces |
| `talos` | The terminal command; thin adapter, without rules (`stages` uses the domain of `talos-ventana`, D-096; `export` launches a separate program, below) |
| `talos-mcp` | The MCP adapter over stdio (`rmcp` 3.12.0); thin adapter, without rules |
| `talos-instalacion` | `talos setup`, `doctor`, `uninstall` and `example`, and the package's executors file (D-145 to D-149; `install/README.md`). They speak in plain words and, with `--json`, in JSON (`doctor`: `contracts/core/doctor.schema.json`) |

`pruebas/operacion_falsa.py` is the test worker (standard library only); its declaration is in `pruebas/commands/` and
its case table in `pruebas/cases/`. `pruebas/exportador_falso/` stands in for the program that `talos export` launches.
The tests: `scripts/check.sh`.
`TALOS_TESTS_TIME_FACTOR` (a number ≥ 1; without it, 1) multiplies the «has to be fast» thresholds of the integration
tests (not the waiting caps or the D-025 timeouts); the CI sets it to 5. Any other value makes the test fail.

## The generic command and `explain` (D-007)

Each command declared in `contracts/commands/<command>.json` is called the same way through the terminal and through MCP.
The caller gives the arguments its `input` describes; the core validates them against it, passes the fields with
`"x-role"` to `inputs` (paths relative to the base folder, copied and weighed) and the rest to `parameters`, and
launches the job (`contracts/README.md`, «From the declaration to the job request»).

```sh
talos prints arguments.json                       # `-` reads the arguments from standard input
talos prints arguments.json --wait 30             # waits for the receipt at most S seconds (0–30; default 0)
talos prints arguments.json --until-done          # waits until the receipt (for people and tests)
talos prints arguments.json --retry               # like `submit --retry` (D-021)
talos explain                                     # the commands that can be called here
talos explain prints                              # what is needed to call it: fields (which are files) and codes
talos explain prints --detail codes               # a whole part: codes, data (those of its receipt) or core_codes
talos stages .                                    # which stage of the project is next (D-096); it only reads
```

(a name with `_` can be written with `-`; `-` alone reads the arguments from standard input. `--wait S` waits for the receipt at most
S seconds (0–30; default 0); `--until-done` waits until the receipt (for people and tests); `--retry` is like
`submit --retry` (D-021). `talos explain` lists the commands that can be called here; `talos explain <command>`
gives what is needed to call it: fields (which are files) and codes; `--detail` gives a whole part: `codes`, `data`
(those of its receipt) or `core_codes`. `talos stages .` says which stage of the project is next (D-096); it only
reads.)

- The base folder is the current folder. The arguments are read as strict JSON (no repeated keys or numbers with loss,
  like the request). Output always JSON; exit code from D-022: with a receipt, that of its verdict; with no receipt yet,
  0 (accepted). `--wait` and `--until-done` do not go together. With `--until-done` and the state folder's disk
  full, it returns with the state `no_space` and exits with 75 (B4: it used to wait forever).
- Arguments that do not meet the `input` (extra field, type, value out of range, path with `..` or absolute): error
  `invalid_arguments` (3), with the field and the reason in `message`, without launching anything. A file that does
  not exist is reported by the core on launching (`unreadable_input`); one that is not a regular file inside the base
  folder, or exceeding the request's caps, `input_not_allowed` (D-030, D-034).
- A declared command that the executors file does not have, or has with a `version` other than its declaration's:
  `command_without_executor`, with both versions. `explain` without a command also fails with another version (invalid
  configuration = do not carry on).
- `TALOS_EXTRA_COMMANDS=<folder>` adds the declarations of that folder (meant for tests: that way `operacion_falsa` is
  not in `contracts/`). A declaration that does not meet `contracts/command.schema.json`, whose file is not named like it,
  that repeats a name, uses a reserved name (`submit`, `status`, `cancel`, `explain`, `stages`, `supervise`,
  `guard`, `serve`, `setup`, `doctor`, `uninstall`, `example`, `export`, `convert`) or an adapter field (`base_folder`,
  `wait_s`, `retry`), whose `input` is not a closed object (`additionalProperties: false`), or that puts
  `x-role` outside `properties.<field>` (`$defs`, `patternProperties`, `items`, combinators…), on something that is not
  a path or a list of paths, or next to a `$ref` (D-032): `invalid_declarations`, and nothing is called.
- `explain <command>` of a command that does not exist: `invalid_arguments`, with the list of those there are (the
  same over MCP).
- `explain` (`talos-explanation/2`, `contracts/core/explanation.schema.json`, D-099) comes from the contract files,
  nothing written by hand (except `more`): description, marks, each field with its schema and whether it is a file, and
  the names of its codes by verdict. With `detail` (terminal: `--detail`), a whole part: `codes` (sentence and what
  would work), `data` (the schema of those of its receipt), `core_codes` (those of `contracts/core/codes.json`;
  no command needed) or, in those that read an assembly, `assembly` (the fields of that file, D-123:
  `talos-contrato/src/forma.rs`). `more` always says how to ask for them. The same through both faces. A test changes a
  test declaration and checks that the output changes with it.

## Exporting to a simulator (`talos export`)

```sh
talos export <project> <assembly> [--format mjcf|usd] [--without-payloads] [--json]
```

Not a core command: no job, no receipt, no verdict (D-083, D-309), and it is not over MCP. It launches
`python -m talos_trabajadores.exportar make`, the same program as the button of the desktop app, and says what it answers;
what can be exported, and why not, is up to that program (`workers/README.md`, *Export*). `<assembly>` is the name of
its file, without `.json` (only plain letters, digits, `_` and `-`); one named like an option goes after `--`.

- **What it says:** the phases, on standard error; on standard output, where it is, how to open it, the loads, the warnings
  and that it is not a check. The line that opens it can be pasted in the project's folder and runs nothing from it.
  With `--json`, the program's lines as they are, on standard output; if it leaves without saying how it ended, or was
  never launched, the last line is one with the same shape: `{"failure": {"code", "text"}}`. Characters that could move or
  paint the terminal, or turn a text around, come out as spaces; with `--json`, as `\uXXXX`.
- **It exits with** 0 done · 2 it cannot be done, and why (no `simulate` receipt or an old one, no `usd-core`, no such
  assembly) · 3 wrong use, or something failed. Never 1, which is a test's `fails`. If it is stopped, it dies of the signal:
  a shell shows 128 + the signal (130 with Ctrl+C), and Ctrl+C also stops the loop or the script it was in.
- **Stopping it** (Ctrl+C, SIGTERM, or closing the terminal): SIGTERM to the program and everything it launched, and SIGKILL
  if after 5 s it is still there. What was already being saved is finished, and it says so. A signal that was already ignored
  when it started (`nohup`) is still ignored. Ctrl+Z only suspends this command, not the program it launched: the export goes
  on and finishes, and `fg` says how it ended.
- **Which Python:** the one the executors file gives for `simulate` (`TALOS_EXECUTORS`, or the one `talos setup` wrote),
  without `PYTHONPATH`, and never from the current folder: `python -m` would run what the project had there. In the shell of
  the app's agent, where the data folder is not seen, the package's own Python is in the PATH and is known by its folder.
  From source it does not work in that shell: `workers/` is not mounted there.

The tests: `talos/tests/exportar.rs` (with the stand-in) and `workers/pruebas/exportar/test_terminal.py`.

## Projects of before (`talos convert`)

```sh
talos convert <project> <new folder> [--check] [--json]
```

TALOS 0.1.0-beta and earlier gave files, fields and formats Spanish names, and this one only reads today's. `convert` makes
a copy of a project of then with the names of now. It never writes in the project it reads; the new folder must not exist, and it
appears whole or not at all. It becomes `python -m talos_trabajadores.convert` (`workers/README.md`, *Convert*), with the same
Python as `talos export`; if there is none, it says that `talos setup` is missing. It exits with 0 done (or it can be done, with
`--check`, which writes nothing) · 2 it cannot, and why · 3 wrong use, or something failed · the signal, if it is stopped.

**A project of before is told as such**, with the exact order that converts it: `old_project`, with nothing launched. It is one if
at its root there is an assembly of then, or its page with its folder of stages, and nothing of today; the desktop app asks the
same. It is recognised in a single place (`talos-nucleo/src/old_project.rs`):

- `talos stages` and `talos export` do not go on, and `talos-ventana --project` does not start (exit code 2).
- A command, from the terminal or over MCP, and `submit`: when an input is a file of then, wherever it is, or when the call is made
  from such a project and is not understood or asks for a file that is not there. If the file is not inside a project of then, the
  message says how to convert it on its own.

The tests: `talos/tests/old_project.rs` and `workers/pruebas/convert/`.

## The stages of a project (`talos stages <project>`, D-096)

It says in a JSON (`talos-stages/1`, `contracts/core/stages.schema.json`) the state of the five stages and which one
is `next`. It calculates it every time with today's files (`talos-ventana/src/etapas.rs`), writes nothing and
exits with 0 even if stages are left pending; 3 if the folder cannot be read.

- **3 Parts and 4 Assembly**: for each part, `prints` and `measure`; for each assembly at the root, `fits`, `simulate`
  and `holds`. Each check is done with a receipt from `receipts/` that is published, up to date and of today's version,
  at «passes» or «to_review», complete, and without another published and up-to-date one that says something else. If not,
  `reason`: `no_receipt`, `out_of_date` (which file has changed), `not_checked`, `too_large`, `do_not_match`,
  `older_version`, `incomplete`, `no_mass` (a measurement without the slicing) or the verdict. The parts are the
  solids the assemblies name; without any, those in `parts/`.
- **A receipt made with another one** only counts if that other one counts: the measurements, the prints and the
  simulation it used have to be among the published and up-to-date receipts of their check (`receipt_that_does_not_count`) and
  the loads of `holds` have to be those published by the `simulate` that counts
  (`loads_of_another_simulation`, by fingerprint).
- **What cannot be read is not taken as done:** a `.json` at the root that cannot be read, or an assembly with an invalid
  name, holds back stage 4 (`assembly_not_read`); a brief or shape file that is missing or does not open, its sign-off
  (`missing_file`, `unreadable`, `no_3mf`); a `PROJECT.md` that is there and cannot be read, the person's three
  (`page_not_read`). An assembly in a subfolder, in `.JSON` or without `format` is warned about
  (`assembly_that_does_not_count`).
- **What TALOS cannot check** (D-122: a mesh in `simulate`, an assembly without joints) leaves stage 4 pending and is
  nobody's turn: stage 5 can be closed if `REPORT.md` says so with the line that gives its reason (`not_stated`).
- **`warnings`** holds back nothing: what is not counted and, one per receipt, what was not asked for with the defaults
  (`non_default`, D-120).
- **1 Brief, 2 Shape and 5 Report**: the person's sign-off, a line under «Sign-offs» in `PROJECT.md` with the fingerprint of
  what it covers (`- 1 Brief: sign-off by Ale, 2026-12-19, fingerprint 3f2a9c0d1b7e`; the core reads that line as it
  is). `talos stages` itself gives the line in `line_to_add`, only when the sign-off is the only thing missing. It covers:
  stage 1, the text of `PROJECT.md` up to «Sign-offs», the files it names, `datasheets/` and `brief/` with their subfolders
  (up to 256 MiB and 1000 files), the `.3mf` files at the root and the datasheets the assemblies name; stage 2, the
  solids; stage 5, all of that, `REPORT.md`, the assemblies and the receipts.
- The state folder is the usual one (`TALOS_STATE`…); if it does not exist it is not created, and no receipt counts.
- **It does not check** (each response carries it in `not_checked`): who wrote a sign-off; what is left «to review» or
  outside each receipt.

## The MCP adapter (`talos-mcp`, D-025)

```sh
cd core && cargo build              # target/debug/talos-mcp
claude mcp add --scope user talos -e TALOS_EXECUTORS=/path/executors.json -- /path/core/target/debug/talos-mcp \
    --root /path/to/project          # repeatable; without --root, the folder the server starts in
```

(`--root` can be repeated; without it, the folder the server starts in. `-e TALOS_STATE=/absolute/path` if the default
does not suit; the same one the terminal uses, so that `talos status` sees the jobs launched over MCP, but only without
isolation: an isolated agent speaks only over MCP and the server's state folder stays outside what its isolation lets it
write, D-037.) The binary, the state folder and what the executors run go outside the roots: with the example,
`/path/core` cannot be inside `/path/to/project`. With real Claude Code (2.1.332) a single short call was tested
with `claude -p` (`core/PROGRESS.md`): the model receives the JSON of `structuredContent`, not the text block. The long
cases (more than 30 s, `status`, SIGINT halfway) are only tested with the tests' MCP client.

- Tools, fixed for the server's lifetime (D-007): one per declared command **and** with an executor of its same version
  (name, description and `input` of the declaration, plus `base_folder` —absolute, required and inside an allowed
  root—,
  `wait_s` —0 to 30, default 25— and `retry`), and `status(job_id, wait_s, detail)`,
  `cancel(job_id)` and `explain(command?, detail?)`. A declared command without an executor is not offered. With
  more than 10 tools, a command with another version, executors or declarations that are not valid or a relative state
  folder, **it does not start**: it writes the error (`talos-status/1`) on stderr and exits with 3. The executors file
  and the declarations are read **once, on start** (D-033), also for `explain`: changing them with the server running
  changes nothing until it is restarted. Their paths (that of the executors and that of `TALOS_EXTRA_COMMANDS`) have to
  be absolute and stay outside the allowed roots (resolved: neither the file nor the folder it is in): if not, it does
  not start (`invalid_executors` / `invalid_declarations`). The terminal keeps reading them on every command.
- **Allowed roots** (D-029, D-038): those of `--root` (or the folder it starts in), resolved and **opened on start**;
  their descriptor is not resolved again. For each call, first the text of `base_folder`: absolute, without `..` and
  under the text of a root (as given or resolved); if not, `base_folder_not_allowed` without touching the disk. Then
  it is opened going down from that root's descriptor with `openat2(RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS)` (without
  `openat2`, component by component and without links): if it leaves the root, `base_folder_not_allowed`; if it does
  not exist inside, `invalid_arguments`. The messages say the roots and nothing about what the outside resolves to. A
  root that does not exist, that is `/` or that sits inside `/proc`, `/sys` or `/dev` does not let it start
  (`incorrect_usage`). The description of `base_folder` of each tool states the roots. The inputs are opened from the
  base folder's descriptor (D-030). The MCP client's `roots` are not used.
- **What does not let it start** (D-037), besides the above: that there is inside a root (resolved path, or the folder
  it is in) the state folder —or, if it does not exist yet, its first ancestor— (`invalid_state_folder`), the
  server's binary (`incorrect_usage`), each executor's program (with its path, or searched on the server's PATH; also the
  PATH folders that are looked at before finding it) or an argument of its `argv` that is a path (relative: to the job's
  output folder; if it does not exist yet, its first ancestor) (`invalid_executors`); a program that is not on the
  PATH (it cannot be checked); and a root that contains the server's `HOME` (`incorrect_usage`). D-039 adds: **every**
  folder of the server's PATH outside the roots and no empty or relative entry (`incorrect_usage`); no root inside the
  state folder (`invalid_state_folder`); a relative `argv[0]` with «/», an `argv` argument or a variable of an
  executor's `env` that names a root as text (`invalid_executors`); and the server's `LD_PRELOAD`,
  `LD_LIBRARY_PATH`, `LD_AUDIT` or `PYTHONPATH` naming something inside (`incorrect_usage`). The values of an executor's
  `env` are checked as text and, also, with each absolute path resolved (T2: an outside alias that points to a
  root). Every path on this list is checked **hop by hop** (T1): no link in the chain that leads to its target may live
  inside a root, even if the target is outside. `systemd-run`, `fusermount3` (or `fusermount`, D-036) and each
  executor's program searched by name are resolved on start and run through that path (that of `fusermount` is passed to
  each supervisor). Each message says which path, which root and what to do.
- **The supervisor comes from the running binary** (D-037): `/proc/self/fd/<n>` of a descriptor of `/proc/self/exe`
  (with `systemd-run --scope`, the same process does `execve`), and the guard of `/proc/self/exe`. If the file at the
  path changes with the server alive (a `cargo build`), the jobs keep coming from the binary that was started.
- **`status` and `cancel` over MCP** only see jobs whose base folder (that of `status.json`) is inside the server's
  roots; the others, `unknown_job`, with the same message as an id that does not exist (D-038). Through the
  terminal, all of them.
- A call to a command launches the job (or returns the saved one) and waits at most `wait_s`, counted from when the
  call starts. If there is a receipt, it returns it; if not, the «in progress» state with `job_id`, the last progress
  and `what_to_do` (call `status`). No call waits more than 30 s.
- **The receipt goes short** (`talos-short-receipt/1`, D-098; `talos-contrato/src/corto.rs`), whether a command,
  `status` or `cancel` returns it: verdict, code, message, complete, scope and changes as in the full one; of `data`,
  everything except what the declaration's `short` says to take out; of the thresholds, those that decided and those the
  requester changed. A single trimming for all the commands:
  - Everything missing is in `to_detail`, with how many elements are missing out of how many. A trimmed list is an
    object: `rows` (those that do not pass, whole), `to_detail`, `total`, `because` and, if the command asks for it,
    `condensed` and `tightest`.
  - `non_default`, only if there is any: each argument the requester changed that moves the verdict, with its value and
    the default (D-120). The part of `data` that explains it (the own materials table, the `overrides`) goes whole.
  - Whatever carries `to_review`, `fails`, `not_evaluable` or `rejected` inside does not come out even if the declaration
    says so. A row comes out only if it is known to pass: without a number, or without the field, it stays.
  - If the command's version is not the receipt's (a saved one), `data` and `inputs` go whole.
  - `receipt` says where the full one is, with its fingerprint and its bytes. The file does not change, and the terminal
    gives it whole.
- **The detail, without reading the state folder:** `status(job_id, detail)` with one or several names from
  `to_detail` (`data.connections`), a stretch of a list (`data.connections.0-39`) or `all`, the whole receipt. A part that is
  not there is `invalid_arguments` and says what is there. Jobs of other roots are still not seen (D-038).
- `structuredContent` is that JSON, the state or the explanation (they validate against `contracts/`); the text is the
  receipt's `message`, a line built with the state's fields, the explanation's JSON or `message` + `what_would_work`
  of the error. A `fails`, `not_evaluable` or `rejected` receipt is **not** an MCP error (`isError` false); an error
  without a job (`talos-status/1` with `status: "error"`, the terminal's 3) does carry `isError`. A tool that does not
  exist is a protocol error (-32602).
- The job does not live in the server: the supervisor goes in its own scope and session (`talos-mcp supervise` releases
  it, the same code as `talos supervise`). If the client kills the server (SIGINT, what Claude Code does on finishing),
  the job carries on and a new server returns it with `status`. Tested with SIGINT in the tests.
- `submit` reaps the supervisors it releases (one thread per job in progress): on a long-lived server no zombies are
  left.

**Case table through both faces.** `talos-mcp/tests/corredor/` runs a `talos-cases/1` table through `talos <command>
--until-done` and through `talos-mcp` (each face with its own state folder; with `slots` < 2 in the executors, one
after the other) and requires the same type of response, verdict, code, `complete` and `job_id`, and what `expected`
asks for (`output`, `data_contains`, `on_repeat`, `id_other_than`; with `error`, an error without a job with that
code: exit 3 through the terminal, `isError` over MCP; without `error`, a receipt). The server starts with
`--root <folder of the cases>` (the cases' folder). It receives the table, the declarations, the executors, the
`setup` hook, an optional `template` that is copied into each base folder, the folder where those of both faces go,
extra variables (`PATH`) and a total cap. Hook: every script is run as `<python> <guion> --output <folder>` and outputs a JSON (the contract of
`test_parts/README.md`, also the `operacion_falsa` test specimens): the `auxiliares` once for the whole table, copied into
each base, and each case's `test_part` in its base (its `files` go to the request's `campo_probeta`). A case that names
in an `x-role` field a file from `not_generated` (what the auxiliaries could not make) is left «NO CORRIDO» (not run),
except those with `expected.error`; it is counted separately, never as passed. The receipts a test specimen leaves were
published by nobody: before running the case, `corredor/publicar.rs` passes them through the core with a test worker
(`pruebas/sintetico.py`) and leaves its job in the state folders of both faces (D-144), copied once the supervisor has
released `close.lock` (D-181). It runs `pruebas/cases/operacion_falsa.json` (`casos.rs`) and
`contracts/cases/prints.json` (`casos_se_imprime.rs`).

**The `prints` table** (`talos-mcp/tests/casos_se_imprime.rs`, inside `scripts/check.sh`):

- With the real worker and a copy of `workers/ejecutores.ejemplo.json`. The cases go in temporary folders outside
  the repo (the folder of the base folders is the server's root); the PATH of both faces has `<repo>/.venv/bin` in
  front. Each case's base: what `test_parts/ficheros_de_casos.py` makes (neutral project in `project.3mf` and
  auxiliaries) and the case's test specimen, which gives the `parts`.
- `BAMBU_APPIMAGE`: with it the 32 cases run through both faces and none may be left NO CORRIDO. Without it, only those
  that do not name `project.3mf`, `accepted/uno.json` or `projects/dos_filamentos.3mf` (today 4: `pieza-no-existe`,
  `proyecto-truncado`, `proyecto-de-dos-objetos`, `proyecto-escalado`); the rest come out «NO CORRIDO: … falta Bambu
  Studio». None run = failure.
- `TALOS_PYTHON_TEST_PARTS`: the test specimens' Python (default `<repo>/.venv/bin/python`). If it or the `.venv` one does
  not import `talos_trabajadores`, the test fails saying how to set it up (`bash workers/probar.sh --setup-only`;
  the CI does it before `check.sh`), except with `TALOS_TESTS_WITHOUT_WORKERS=1`, which skips it saying so (any other
  value makes the test fail).
- The summary (each case run or NO CORRIDO, with verdict, code and seconds per face, and the final count) goes to stderr
  without `cargo test`'s capture: it is seen even if it passes.
- Measured on 29-11-2026: 48 s with Bambu Studio 02.08.02.61, 5 s without it. Caps: 300 s per case and face, 20 min the
  table.
- Smoke test for people: `BAMBU_APPIMAGE=<path> scripts/humo_se_imprime.sh` (bloque_sano with the neutral project,
  through the terminal with `--until-done`; it prints the receipt and exits with its code, or 64 if something is
  missing to prepare it).

## How it is used

```sh
cd core && cargo build              # binary in core/target/debug/talos
export TALOS_EXECUTORS=/path/executors.json    # or --executors <path> in `submit`
talos submit request.json           # or `-` to read it from standard input
talos submit --retry request.json         # runs it again if the core closed it with a retryable code
talos status <id> --wait 30         # S from 0 to 30; without --wait it returns at once
talos cancel <id>
```

(`cargo build` leaves the binary in `core/target/debug/talos`; the executors can also be given with `--executors
<path>` on `submit`; `-` reads the request from standard input; `--retry` runs it again if the core closed it with
a retryable code; `--wait S` from 0 to 30, without it it returns at once.)

State folder: `$TALOS_STATE` (absolute path), or `$XDG_STATE_HOME/talos`, or `~/.local/state/talos`. A relative
`TALOS_STATE` gives `invalid_state_folder` (each folder would have its own queue and its own turns); so does a
folder that is a file, a broken link or without write permission: the message says which and what to do.

Contracts of what the core reads and writes: `contracts/core/` (`request`, `trabajo`, `status` and `ejecutores`
`.schema.json`, and `codes.json`, the closed list of codes with their sentence, their `what_would_work` and whether
they accept `--retry`). The tests validate everything the binary prints against them.

**Executors file** (`talos-executors/1`). How the core runs each command. If it does not meet this, `submit` starts
nothing:

```json
{ "format": "talos-executors/1", "slots": 2, "allow_without_limit": false,
  "commands": { "operacion_falsa": { "version": "0.1.0", "argv": ["python3", "/path/operacion_falsa.py"],
                                    "max_memory_mb": 512, "max_time_s": 600 } } }
```

At most 1 MiB is read and only from a regular file. `slots` 1–64 (default 1). `allow_without_limit` (default `false`):
only with `true` does a job run if the memory cap cannot be set. `version` x.y.z, and it cannot be `0.0.0`.
`max_input_mb` (default 512): cap on the sum of a request's inputs (D-034). `max_log_mb` (default 64): cap on the
worker's output in `log.txt`. Per command,
`env` (default `[]`): variables the worker receives in addition to PATH, HOME, LANG, TZ and LC_*; the rest of the
launcher's environment (tokens, `DBUS_SESSION_BUS_ADDRESS`, `XDG_RUNTIME_DIR`…) does not reach it. `TMPDIR` is always
`jobs/<id>/tmp/`, which is deleted when the job closes. The D-036 grace is 5 s for all commands, with a cap of 8 s
(D-041): a per-command `gracia_s` is decided but the `executors.schema.json` schema does not have it yet, so it is not
read.

**What a worker does on receiving SIGTERM** (D-036, D-041): clean up its own things (unmount, delete temporary files,
stop its children) and exit. It has the grace period (5 s by default) before the core kills its whole group. What it
writes then in `output/` (also a receipt, with any verdict) **is not published**: the job closes with the core's code
(`canceled` or `timed_out`, which can be retried) and what was written stays in `output/` for whoever wants to look
at it.

**Request** (`talos-request/1`):

```json
{ "format": "talos-request/1", "command": "operacion_falsa",
  "inputs": [ { "role": "part", "path": "probetas/pieza.stl" } ],
  "thresholds": { "min_gap": { "value": 0.4, "unit": "mm", "origin": "house_rule" } },
  "parameters": { "mode": "tarda", "seconds": 5 } }
```

The paths in `inputs` are **relative** to the folder it is launched from (that is the `base_folder`) and cannot
leave it (D-023): the request rejects `..`, a leading slash, `~`, `C:`/`file:` and `\` (`invalid_request`). Each input
is opened **going down from the base folder's descriptor** with `openat2(RESOLVE_BENEATH |
RESOLVE_NO_MAGICLINKS)` (D-030): a link that leaves the base, an absolute one (even if it points inside) or one in
`/proc` is not followed, and the path is not resolved again afterwards (what is copied and weighed is what was opened).
Without `openat2` (kernel < 5.6, or a filter that blocks it), component by component with `O_NOFOLLOW`: then no link is
valid. Only regular files (no FIFOs, devices or folders: `fstat` of the descriptor). What is not valid is
`input_not_allowed`; what does not exist or cannot be read, `unreadable_input`. At most 64 inputs and
`max_input_mb` among all of them (D-034); the same path named several times is copied and weighed once.
On accepting the request, `submit` **copies** each input to `jobs/<id>/inputs/<path>` and computes its fingerprint
in the same pass: the worker reads those copies (read only), not the launcher's folder, and the receipt's fingerprint is
that of the copy (C1).

**Incoming receipts (D-140).** What the declaration marks with `x-receipt-of` is cross-checked right there, on that copy
and before launching anything or serving an already-done job (`talos-nucleo/src/cotejar.rs`): it has to be the receipt
the job of its `job_id` published in this state folder, and the receipts that one was made with, too (in a chain,
D-143). If not, `edited_receipt`, `receipt_without_job`, `receipt_not_checked` or `receipt_too_large`, and the copy is
deleted. Over MCP, a job from outside the roots is not said to be changed or damaged: `receipt_without_job` (D-038). The
commands through the terminal and over MCP, and `talos submit`, go through here. There is no option or variable to turn
it off. **It does not protect** against whoever writes in the state folder or whoever launches `talos` with another
`TALOS_EXECUTORS`.

Extra fields, unknown format, garbage bytes, a threshold that starts with `core_`, a
repeated key at any level or a number that cannot be represented without loss in double precision (absolute value of
more than 2^53, or a decimal whose value changes when passed through f64, like `0.30000000000000000001`): error
`invalid_request`. `1`, `1.0` and `1e0` are the same job and the worker receives `1` (integer). The text is not
normalised: a key or a value in NFC and in NFD give different ids, on purpose (the byte is what counts). The request is
read up to 8 MiB, and only from a regular file or from standard input.

**Output.** On standard output always a JSON: a receipt (`talos-receipt/1`) or a state (`talos-status/1`).

| Exit code | When |
|---|---|
| 0 / 1 / 2 | Receipt with verdict `passes` or `to_review` / `fails` / `not_evaluable` or `rejected` (`docs/arquitectura.md` §4) |
| 0 | `submit` that accepts the job and has no receipt yet (D-022) |
| 75 | `status` with no receipt yet (`starting`, `queued`, `running`, `no_space`): ask again |
| 3 | Error without a job (`status: "error"`, list in `contracts/core/codes.json`): `incorrect_usage`, `invalid_request`, `unreadable_input`, `input_not_allowed`, `edited_receipt`, `receipt_without_job`, `receipt_not_checked`, `receipt_too_large`, `base_folder_not_allowed` (only `talos-mcp`), `invalid_executors`, `invalid_id`, `unknown_job`, `unreadable_state`, `state_of_another_version`, `unreadable_receipt`, `invalid_state_folder`, `no_space` (when copying the inputs), `retry_not_allowed`, `invalid_arguments`, `old_project`, `command_without_executor`, `invalid_declarations`, `too_many_commands` (only `talos-mcp`), `internal_failure`. Each one carries the `what_would_work` of its code in `codes.json` |

The state carries `job_id`, `status`, `submitted_at`, `heartbeat_at`, `slot`, `without_limit`, `progress` (the last line, with its
time `time`), `cancel_requested` and `folder`.

## Design on one page

```
jobs/<id>/  request.json  what the worker reads (talos-job/1: inputs with fingerprint, base_folder)
                status.json    talos-internal-status/2: phase (starting · queued · running · finished), pids, heartbeat, scope, executor
                close.lock    lock the supervisor holds while it lives
                cancel       mark left by `talos cancel`
                progress.jsonl validated and timestamped progress, copied from output/progress.jsonl
                log.txt   detail of everything (core, supervisor and the worker's stdout/stderr)
                receipt.json    either whole or absent; only valid if its fingerprint is the one recorded in status.json
                space.lock   lock the supervisor takes while it waits for disk space
                cierre.reserva 4 KiB reserved when the supervisor starts: there it records how it ended without asking for space
                ambito         path of the supervisor's scope, apart from status.json (in case that gets damaged)
                tmp/           the worker's TMPDIR; deleted on closing
                inputs/      read-only copies of the inputs: the worker's base folder
                output/        the worker's folder: its receipt.json and progress.jsonl
                attempts/<n>/  earlier attempts, when using --retry (the last 5, D-040)
slots/turno-<k>.lock          N turns with a file lock
```

- **id** = SHA-256 of the canonical form (sorted keys, no spaces, `1.0` = `1e0` = `1`) of {command, command version
  (the executors file's), role and fingerprint of each input, thresholds, parameters}. An input's path does not enter:
  the same content at another path is the same job. The order of the lists does count.
- **submit** validates request and executors, computes the fingerprints, writes the job in a temporary folder with
  `close.lock` held and publishes it with a rename (if it already existed, it returns that job without relaunching it).
  It releases the supervisor with `systemd-run --user --scope -p Delegate=yes` in a new session (`setsid`), without a
  terminal, passing it the lock's descriptor, and waits for it to write `queued` (measured: median 14 ms; if it does not
  within 10 s, it kills it and closes the job). Unknown command: receipt `unknown_command` without releasing anything.
- **supervisor** (`talos supervise`, internal): it moves itself to `<scope>/sup`, creates `<scope>/trabajo` with
  `memory.max`, `memory.swap.max = 0`, `memory.oom.group = 1`; waits for its turn; starts the worker
  (`argv + [request.json, output/]`) already inside `trabajo/` (the child writes itself into `cgroup.procs` before
  `exec`) and in its own process group; every 50 ms it checks whether it finished, copies the progress, beats every 1 s
  and watches for cancel and the maximum time. On finishing it kills whatever is left in `trabajo/` (`cgroup.kill`:
  grandchildren with `setsid` included), classifies and publishes the receipt (temporary + `link`: the first one wins,
  it is never replaced).
- **Worker's receipt**: the core adds `job_id` and `context` (`generated_at` with time zone, `seconds`,
  `base_folder`, `detail_path` = the job's folder) and validates it against the schema; it also requires that `command`
  and `command_version` be the executor's and that the worker has not written `job_id` or `context`. Only valid with
  exit 0. The core does not look at `data`.
- **Core codes** (common to every command, `complete: false`, with `what_would_work`; the retryable ones, all except
  `unknown_command`): `out_of_memory`, `crashed`,
  `timed_out`, `canceled`, `invalid_receipt` (not_evaluable); `unknown_command`, `limit_not_available`,
  `damaged_job` (rejected; until this change it was called `invalid_request`, which remains only as an error on
  launching). They carry in `thresholds` the caps applied (`core_max_memory`,
  `core_max_time`, source `tool_decision`). Plain message in the receipt; the detail, in `log.txt`.
- **Receipt times**: `context.seconds` runs from when the worker starts until the receipt is published (if whoever
  arrives without a supervisor closes it, until the last recorded heartbeat or the `seconds` the supervisor recorded,
  B3), and `context.seconds_queued` is what it waited for its turn; both with `CLOCK_MONOTONIC` recorded in
  `status.json` on launching and when the worker starts. A job that never got to run has `seconds` 0.
- **status** only reads. If there is no receipt and it tries to take `close.lock` and succeeds, the supervisor died (or
  never started): it kills the whole scope and closes the job as `crashed` (or `canceled` if that was asked for). With the
  lock held nobody else closes at the same time. If the supervisor lives but its monotonic heartbeat (`CLOCK_MONOTONIC`:
  it does not jump with NTP or a suspend) is more than 60 s old (`TALOS_MAX_HEARTBEAT_S`), it kills it and closes it on the
  next round.
- **cancel** leaves the mark, sends SIGTERM to what is running and waits for the receipt for up to 10 s. In the queue,
  the supervisor closes it without running it.
- **Stopping in two steps** (D-036, D-041): on cancelling, on exceeding `max_time_s` and on closing without a
  supervisor (supervisor dead or hung), first SIGTERM to each process of `<scope>/trabajo` (also the grandchildren in
  another session; without a cap, to the worker's process group), then a grace of 5 s (cap 8 s; `TALOS_GRACE_S` for
  tests: more than 8 stays at 8, anything that is not an unsigned integer gives 5) and, once it passes, the whole group
  is **always** killed (`cgroup.kill`; without a cap, SIGKILL to the process group, whether its leader is alive or not).
  If everything dies earlier, it waits no longer. The supervisor is the one who waits out the grace; `cancel` sends the
  SIGTERM and finishes it off itself if the supervisor does not. The timeouts of `cancel` (10 s) and `status` (30 s at
  most) are set when the call starts; the grace of a close without a supervisor does not exceed that timeout (minus
  0.5 s for closing), and if a hung supervisor is killed in that round, the job is closed in it: what is returned is the
  receipt. With a worker that catches SIGTERM `cancel` returns in ~50 ms; with one that ignores it, after 5 s. If the
  supervisor dies, the worker receives SIGTERM (`PR_SET_PDEATHSIG`) and the guard gives it the grace before killing
  `trabajo/`; without a guard (without a cap) the PDEATHSIG is still SIGKILL.
  `out_of_memory` does not change (the system kills). If when the worker exits the cancel mark is there (it is left before the
  SIGTERM) or the supervisor has already called time out, the close is `canceled` / `timed_out`, whatever it has
  written (H1). A job that already published its receipt before `cancel` keeps serving it.
- **Mounts** (D-036): before publishing the receipt, whatever is left mounted under `jobs/<id>/` (from
  `/proc/self/mountinfo`; e.g. the dead FUSE of an AppImage) is unmounted with `fusermount3 -u -z`. If there is nothing to
  do it with or it fails, a line in `log.txt` with the path and the command that fixes it; the close does not fail
  because of this.
- **After the receipt** (D-181): with `receipt.json` already published, whoever closes still deletes `tmp/` and writes in
  `log.txt`. What the receipt names (`inputs/`, `output/`) no longer changes. Whoever needs the whole folder
  still (to copy it) waits for `close.lock` to be released.
- **Clock**: `reloj::Reloj` (injectable) gives «now» with time zone (`2026-11-28T20:15:03.123+01:00`) and the monotonic
  clock. No network and no telemetry.

## Changes from review 1 (`docs/revisiones/2026-11-28-nucleo-1.md`)

- **Only the receipt the core publishes is valid** (A1): whoever holds `close.lock` records the fingerprint in
  `status.json` and then links `receipt.json`; one that was already there and is not that one is set aside as
  `receipt.foreign-*.json`. `status` reads `receipt.json` without following links, with a cap, and checks fingerprint, schema
  and `job_id`. The worker runs as the same user: this protects against mistakes (a path bug), **not** against a
  malicious worker, which can rewrite `status.json` just as well. The code an agent writes will go isolated (D-018).
- **The core sets the receipt's inputs**; if the worker writes them, `invalid_receipt`. Every threshold of the request
  has to come back in its receipt with the same value, unit and source (M4).
- **Disk full** (A2): the supervisor records how it ended (`pending_close`) and, if it cannot write, takes
  `space.lock` and retries every 200 ms until there is space; meanwhile, `status` says `no_space` (75) and does not
  take it as hung. If the supervisor is no longer there, whoever closes publishes what was recorded. New code
  `no_space` (not_evaluable) if the worker failed with the disk full.
- **Nothing the worker writes is read without a cap** (A3, M5): receipt ≤ 1 MiB, progress in blocks with lines ≤ 64
  KiB, without following links, without blocking and only regular files; standard output and error go through a pipe
  and `log.txt` keeps at most `max_log_mb` (beginning and end, with how many bytes were cut).
- **No orphans** (M1): the worker carries `PR_SET_PDEATHSIG`; a guard (`talos guard`, internal) also holds the turn
  and, if the supervisor dies, kills `trabajo/` and waits for it to empty before releasing it. **Without killing what is
  not ours** (M2): `status` and `cancel` only kill that job's scope `talos-<id[..16]>-*.scope` under
  `user@<uid>.service`; another path in `status.json` is ignored and recorded.
- **Retrying is explicit** (D-021): see `what_would_work` of each code; each one has its test (M3).

## Changes from part 2 (`a/nucleo-parte-2`)

- **Mutants** (M7): the reviewer's five and seven of our own, all caught (`docs/revisiones/2026-11-28-nucleo-1.md`).
- **Identifier** (B6), **state folder** (B8, B9) and **reads with a cap** (B2): see above.
- **Waiting for space with a cap** (`TALOS_MAX_SPACE_WAIT_S`, default 600 s, counted from the first failure): when it
  expires, the supervisor exits and the next `status` publishes what was recorded as soon as there is space. What was
  recorded goes first to `cierre.reserva`, which does not ask for new space; that way it is not lost with a SIGKILL while
  it waits either. The turn is released as soon as the job stops running.
- **Damaged `status.json` without a supervisor** (B1): the scope recorded in `ambito` is stopped (if it is this job's)
  and, if `request.json` can be read, the job is closed as `crashed` (it can be `--retry`). If not, `unreadable_state`
  says which folder to delete. The scope is not searched for by name: two state folders can have a job with the same id
  (it happened in the tests).

## Changes from the review of the command + MCP stretch (`docs/revisiones/2026-11-29-orden-y-mcp.md`, A18)

- **A2 / D-029**: allowed roots of the MCP server (`--root`), compared with the opened and resolved folder.
- **A1 / D-030**: the inputs are opened from the base's descriptor (`openat2` or component by component); the race of
  probe s10b (link and folder swapped with `renameat2`) no longer lets anything through (test with 20 000 attempts per
  path and 300 through the binary).
- **A3 / D-031**: `status.json` moves to `talos-internal-status/2`; one of another format, or with fields this binary
  does not know, gives `state_of_another_version` and nothing is touched along any path (`status`, `cancel`, the same
  call, retrying). Damaged with `receipt.json` present: `unreadable_state` without setting aside or publishing; without
  `receipt.json`, `crashed` as before. A `receipt.json` is only set aside if the state was read and the recorded fingerprint
  does not match.
- **M3, M4 / D-032**: closed input and `x-role` only on a first-level field, without `$ref`.
- **M5 / D-033**: the MCP server reads executors and declarations once, on start, from absolute paths outside the roots.
- **M1 / D-034**: 64 inputs at most, `max_input_mb` among all of them, the same path is copied and weighed once (probe
  s04's recipe, 64 MiB × 45 with `wait_s: 0`, went from 40.3 s to 0.8 s).
- **M2 / D-035**: `invalid_receipt` is retried.
- **B2**: `explain` of a command that does not exist is `invalid_arguments` through both faces; the messages say how
  to ask for a retry through each face.

Second batch (`docs/revisiones/2026-11-29-arreglos-a18.md`):

- **R1, R2 / D-037**: the server does not start with its state folder, its binary, what its executors run or its `HOME`
  inside a root; the supervisor and the guard come from the running binary (probe r13, recompiling with the server
  alive, went from a saved `limit_not_available` to `passes`).
- **R3, R7, R8 / D-038**: over MCP the base folder is opened under its root's descriptor, first by its text; a race test
  on the base folder itself, which catches the mutant that reopened it by its text.
- **R9 / D-038**: `status` and `cancel` over MCP only see jobs of the server's roots.
- **R4 / D-032**: `patternProperties` in the input, also rejected by the core.

Third batch (second pass of the review, D-039): the whole server PATH outside the roots and without empty or relative
entries, `systemd-run` and the programs by name resolved on start (S1); no root inside the state folder (S4); a relative
`argv[0]` with «/», and `argv`, `env`, `LD_PRELOAD`, `LD_LIBRARY_PATH` and `PYTHONPATH` that name a root (S5, S2).
- **R5, R12 / D-031**: unknown fields at any level of the state belong to another version; `cancel` looks at the state
  before leaving its mark.

## Changes from A20 and A19 (`a/parada-y-bajos`)

- **D-036**: stopping in two steps (SIGTERM, grace, `cgroup.kill`) and unmounting what a job leaves mounted (see
  «Design on one page»). FUSE really tested, without privileges.
- **D-040 (R6, R11)**: with `retry` and the close lock free, a state of an **earlier** format (family
  `talos-internal-status/` with a lower number) is set aside whole to `attempts/<n>/` without interpreting it (only
  `format` is read) and the request is run again; without `retry`, with a later format or with the supervisor
  alive, `state_of_another_version` without touching anything. The last 5 attempts are kept (numbered from the highest
  + 1). «Earlier» is an unsigned integer without leading zeros, from 1 to the binary's − 1 (`/0`, `/01`, `/+1`, `/1.5`
  are not). Before setting it aside, whatever is still alive in the scope its supervisor recorded (file `ambito`) is
  stopped in two steps. An `attempts` that is not a real folder (link, file) gives `unreadable_state` without moving or
  deleting anything.
- **D-041 (review `docs/revisiones/2026-11-29-parada-en-dos-tiempos.md`)**: H1 (the receipt written during the grace is
  not published), H2 (timeouts once), H3 (without a cap, the whole group), H4 (the guard in two steps), H5 (scope of the
  set-aside attempt), H6 (cap on the grace), H7, H8.
- **T1, T2**: the chain of links hop by hop; `LD_AUDIT`; resolved paths in an executor's `env`.
- **S6**: a `status.json` whose `format` is not of the `talos-internal-status/` family (other text, other type,
  without it) is a damaged state, not a good one.
- **B3**: `seconds` of a job closed without a supervisor, up to its last heartbeat. **B4**: `--until-done` and the
  full disk. **P1**: the timeout test with a 5 s copy catches the «end after launching» mutant; upper bounds via
  `threshold`.

## What it does NOT cover (today)

- `--retry` does not work for `unknown_command` (it is fixed by declaring the command in the executors file: with
  the version the id changes). `invalid_receipt` is retried (D-035). Raising `max_memory_mb` or `max_time_s` still
  does not change the id: a retry is needed.
- If the disk was already full when the supervisor started, there is no `cierre.reserva`: then, if it cannot record in
  `status.json` either and the wait expires (or it is killed), the result is lost and the job is closed as `crashed`.
- When the supervisor gives up for lack of space, nobody publishes until someone asks with `status`.
- B10: `seconds` and `seconds_queued` already use a monotonic clock; what is left is that the `heartbeat_at` is shown with
  the current time offset. If the system restarted between launching and closing, both times come out 0 (the monotonic
  clock starts again). B11 (the queue is not FIFO: the supervisor that reaches a turn first wins) and
  B12 (a supervisor that takes more than 10 s to start is saved as `limit_not_available`): **not done**. B12 changes with
  D-024 (the job would be left pending instead of closed).
- No cleanup: `jobs/` grows without end. A `.nuevo-*` folder may be left if `submit` dies halfway through creating
  it.
- Linux only with cgroup v2 and user systemd. Without them, `limit_not_available` (or, with `allow_without_limit`, without
  a cap: then cancelling and closing only reach the process group and a grandchild with `setsid` escapes).
- **Not tested inside a sandbox** (`bwrap`, Claude Code's; `docs/arquitectura.md` §8.2): the tests run in an
  unsandboxed terminal. Inside, `systemd-run --user` may not reach the bus and would give `limit_not_available`.
- If `submit` dies with SIGKILL in the ≤ 10 s in which it waits for a hung `systemd-run`, the job may stay in
  `starting` with that `systemd-run` alive.
- The cap counts the memory of the worker and its children from its start (it is born inside the group); the supervisor
  stays outside the cap (in `sup/`, without a limit of its own), although it no longer reads anything from the worker
  without a cap.
- A `request.json` damaged on disk before the supervisor reads it gives `damaged_job` without the inputs or the
  requested thresholds (the receipt comes out with its own empty); `--retry` writes it again.
- The internal `status.json` (`talos-internal-status/2`) has no schema in `contracts/`: it belongs to the core, it is not
  a contract.
- **Generic command and MCP.** MCP tasks (the tasks extension) are not there: the only face is «command + `status`
  ≤ 30 s». There is no `outputSchema` in the tools: a result can be a receipt, a state or an error, and declaring the
  receipt's schema would make the client's validation fail with «in progress». Over MCP, repeated keys or numbers with
  loss in the arguments cannot be seen (JSON-RPC removes them first) and the terminal rejects them: the two faces do not
  give the same with that input. Copying large inputs (up to `max_input_mb` among all of them, 512 MiB by default:
  about 6 s with the debug binary, not measured) or a hung `systemd-run` (up to 10 s) lengthen an MCP call: the copy
  runs in the call's thread (copying in the supervisor is left for when a command needs it, D-034). Not tested with real
  Claude Code, nor with Codex, nor inside
  a sandbox. The reasons of `invalid_arguments` are in Spanish for the common schema failures (extra field, missing
  field, type, value out of range or not in the list, length, pattern); the others come out in English (those of
  `jsonschema`).
- **Case runner.** Without Bambu Studio (the CI) only 4 of the 32 `prints` cases run: the rejections before slicing
  that use `project.3mf` (rules, layers, changes, part that does not fit or does not rest, STEP) are left NO CORRIDOS
  even though they do not slice, because Bambu Studio makes the neutral project. With it, what is expected is measured
  with Bambu Studio 02.08.02.61 and its default profiles: another version may change several cases (the table's note
  says which). The runner does not compare `data` or `message` between the faces, only type, verdict, code,
  `complete`, id and what `expected` asks. The MCP goes with the tests' client, not with Claude Code or Codex. With
  `slots: 1` the faces run in series: the table does not test two jobs at once. The `prints` table in the CI:
  unverified (it has not been run there). A temporary folder with spaces in its path (`TMPDIR`) would prevent the
  AppImage from starting (see «Bambu Studio AppImage and spaces»).
- **Paths and roots (D-029, D-030, D-038).** An absolute link that points inside the base is no longer valid
  (`RESOLVE_BENEATH`), nor is a relative link that climbs above the base and comes back in (`../<base>/sub/x.stl`):
  `RESOLVE_BENEATH` rejects every `..` that goes above it (R10). Over MCP, the same for the base folder with respect to
  its root, and a link from one root to another is not valid either (it has to be asked for by the second one's text).
  The fallback path without `openat2` is only tested by calling it directly (the tests do not set a `seccomp` filter).
  Without `/proc` mounted, the terminal's base folder cannot be opened nor a supervisor launched. If the base folder is
  moved outside the root between opening it and opening the inputs, what is under the descriptor is read.
  `context.base_folder` over MCP is «root + requested text», without resolving the internal links. Over MCP, a job
  with an unreadable `status.json` is not seen with `status` (`unknown_job`); two projects with the same content
  give the same id and the same call returns the receipt of whoever launched it first.
- **Limit of D-039: TALOS does not interpret what an executor's `argv` tells it to do.** The executors file is written by
  whoever installs; what its `argv` tells it to do (`sh -c` with assembled paths, the interpreter of a script's `#!`, the
  code the worker imports or the programs it launches by name) is not checked: whoever installs answers for it not
  pointing to where the agent writes. What is checked is oversights: paths and texts that name a root in the `argv`, in
  the `env` and in the server's PATH and loader variables (D-039 (3)).
- **The same request from another root (S3).** The same request with the same content returns the saved job even if it
  was launched from another root, with its `context.base_folder`: the id is the content's fingerprint (D-021), and the
  command's call does not go through the root check of `status` and `cancel` (D-038).
- **Executors and what the server runs (D-033, D-037).** The write permissions of the executors file, of its folder or
  of the state folder are not checked: outside the roots does not mean out of the agent's reach.
  **What TALOS cannot check** (D-037): that the agent's sandbox lets it write to the server's state folder (or something
  else on this list) by another route —if it can, TALOS gives no guarantee of receipts or isolation—, and the code a
  worker imports. Usage rule: a sandboxed agent speaks only over MCP, and terminal and MCP share a state folder only
  without a sandbox. Also not checked: paths embedded inside an argument (`--config=/x`), relative PATH folders, or the
  programs the worker later launches by name.
- **State of another version (D-031, D-040).** It protects from this version onwards: an earlier binary does not look at
  `format` (the one from `18afcdf` reads a /2 state fine; one from `eac9eda` would take it as damaged). With the state
  damaged and `receipt.json` present, the scope recorded in `ambito` is not stopped. On setting aside an attempt of an
  earlier format only the scope of its `ambito` file is stopped (a binary that did not write it leaves nothing to stop;
  scopes are not searched for by name); with a repeated `format` key the last one wins (S6, without a real path: no
  TALOS binary writes it).
- **Stopping in two steps (D-036, D-041).** A per-command `gracia_s` is not read yet (missing from the schema). The
  SIGTERM goes to each process of `trabajo/`, not only to the worker's process group as D-036 says: a grandchild in
  another session (a FUSE daemon) can also clean up, and one that does not catch it dies at once instead of making
  everyone wait out the whole grace. If supervisor and guard die at the same time, nobody stops the job until someone
  asks with `status` (which stops it in two steps). Without a cap and with the supervisor stopped, the leader is left a
  zombie and counts as a member of the group: the whole grace is waited out before the SIGKILL. Without a cap, if the
  whole group disappeared and its number was given to another process between checking and sending the signal, the
  signal would reach that one (a window of microseconds, not measured).
- **Mounts (D-036).** Only those in the closer's mount namespace are seen. A mount that is not FUSE is only recorded
  (`umount -l`, as root). Not tested: setting aside to `attempts/` an attempt with a live mount inside.
- **Times (B3).** `seconds_queued` of a job that never ran keeps counting until it is closed; the `boot_id` (restart
  between launching and closing) is still not recorded.
- **Unreadable JSON-RPC (B1).** A line that is not JSON (`{basura`, invalid UTF-8, `1e400`, a lone surrogate) gets no
  answer: `rmcp` 3.12.0 ignores it on purpose (`transport/async_rw.rs`, `receive`: syntax errors are discarded «so as
  not to cause a storm of errors» and as the other official SDKs do, rust-sdk #938); a well-formed JSON with another
  shape gets -32600 with a null id, and a line of more than 16 MiB is discarded. Answering -32700 would require replacing
  `AsyncRwTransport` with a transport of our own (reading the lines and writing through the same channel as `rmcp`): it
  is not done. `arguments` that is not an object gives -32601 «tools/call» (`rmcp` decides it when deserialising).
- **Bambu Studio AppImage and spaces.** A state folder with spaces in its path prevents the Bambu Studio AppImage from
  starting (measured by window B with its own function, not with the core): the state folder of a machine that uses it
  must not have spaces.
