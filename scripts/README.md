# scripts/

| File | What it does |
|---|---|
| `prohibidos.py` | Fails if the repo holds anything of what «never goes in» (D-003, D-004, D-020, D-298). Standard library only, Python 3.10 |
| `prohibidos-permitidos.txt` | Exceptions to `prohibidos.py`, each with its decision |
| `pruebas/test_prohibidos.py` | Tests of `prohibidos.py`: each one sets up a temporary git repo and runs the script as a process |
| `old_names.py` | Fails if one of the Spanish names of before 23-12-2026 comes back to a place that others read (D-377). Standard library only, Python 3.10 |
| `old_names_allowed.txt` | Exceptions to `old_names.py`, each with its reason |
| `pruebas/test_old_names.py` | Tests of `old_names.py`: an old name put on purpose in a file of each kind |
| `check.sh` | Format, lint and tests of the Rust core; the CI runs it |
| `ci_que_correr.py` | Which long CI jobs are needed according to the files that change (D-094). When in doubt, all of them |
| `humo_se_imprime.sh` | Smoke test of `prints` for people, from the terminal with Bambu Studio (`core/README.md`, «The `prints` table») |
| `informe_proyecto.py` | A design's dossier in a single HTML: receipts cross-checked with the state folder, numbers, «to review» items and reference sheets |
| `pruebas/test_informe_proyecto.py` | Its tests, with synthetic projects and state folders (standard library only) |

The CI (`.github/workflows/ci.yml`) has three jobs:

- `basico` (shown as «Basic checks»), always: `prohibidos.py`, `old_names.py`, the tests of `scripts/` and those of
  `contracts/`; at the end it decides whether the others are needed.
- `motor` («Core and checks»): Python environment, assembly drawing, `check.sh` and `workers/probar.sh`.
- `ventana` («Desktop app»): types and unit tests. The browser and Electron ones do not run there:
  `app/probar.sh`, locally.

A PR that only touches documents runs `basico`. The `push` to `main` does not repeat `motor` or `ventana` if the PR
already passed with that same exact content. A new folder at the root makes `test_ci_que_correr.py` fail until it is
classified.

The contract tests are not here: `contracts/pruebas/test_contratos.py` (needs `jsonschema`, pinned in
`contracts/pruebas/requisitos.txt`; how to run it, in `contracts/README.md`). The CI runs them too.

## prohibidos.py

```
python3 scripts/prohibidos.py            # what is committed in HEAD
python3 scripts/prohibidos.py --index    # what is in the index: what would go in the next commit
python3 scripts/prohibidos.py --json     # the same list in JSON (findings, warnings, errors, private_list, code)
TALOS_PRIVATE_TERMS=/path/outside/the/repo/terms.txt python3 scripts/prohibidos.py --require-private
```

Exit code: **0** clean · **1** something forbidden · **2** could not check (not a repo, no git, git fails, a repo
without commits without `--index`, a badly written exception, a private list that is unreadable, empty or with a badly
written expression, or `--require-private` without the list). A 2 is never «clean».

It reads git's content, not the folder: a file deleted from the disk but still committed still counts, and one on the
disk but not committed does not.

Rules (each finding says file, rule and decision):

| Rule | Decision |
|---|---|
| Extension `.3mf`, `.gcode`, `.gcode.3mf`, `.step`, `.stp`, `.brep`, `.stl`, case insensitive | D-003, D-004 |
| The path contains `ref-visual` | D-004 |
| The path **or the text** matches a term of the private list (below) | D-003, D-004 |
| Bambu Studio configuration: name `BambuStudio`, `bambu_studio`, `Bambu Studio`… without extension or with `.conf`, `.ini`, `.cfg`, `.json` | D-004 |
| Image or binary outside the exceptions: by extension (`.png`, `.jpeg`, `.svg`, `.pdf`, `.zip`, `.mp4`…; the demo video is uploaded to GitHub and plays on the front page, never in git: D-297) or by content (a 0 byte in the first 8000 bytes, or text that is not UTF-8) | D-004 |
| More than 1 MiB (1 048 576 bytes) outside the exceptions | D-004 |
| In any text file (`.md`, `.ts`, `.tsx`, `.rs`, `.py`, `.yml`…): a user's home folder, `/home/<usuario>` or `/Users/<usuario>`, except the example names (`ana`, `who`, `user`, `usuario`, `person`, `x`, `a`…: `USUARIOS_DE_EJEMPLO`) | D-020 |
| In any text file: `~/`, `$HOME/` or `${HOME}/` followed by a personal folder: `talos-…` or `talos_…` (copies and working folders outside the repo), `backup(s)`, `obsidian`, `Documents`/`Documentos`, `Desktop`/`Escritorio`, or `.claude/projects`, `.claude/rules` and `.claude/memory…` (what Claude Code keeps about whoever uses it). `~/.config`, `~/.local`, `~/Downloads`, `~/.claude/skills`… are standard places and do not count | D-020 |
| Git submodule | D-004 (cloned third-party repos) |

Each text rule gives the first line where it triggers.

## The private list (D-298)

The names that must not come out (the private reference product, companies and people from the earlier research) are
not written in this script or in any file of the repo: the repo is public and a list of forbidden terms would publish
them. Fingerprints (sha256 of each word) were ruled out: they are short or common words, and with a dictionary they come
out in seconds.

- The list lives **outside the repo**: a text file, one Python regular expression per line (`#` and empty lines do not
  count), case insensitive. Its path goes in the `TALOS_PRIVATE_TERMS` variable.
- It is searched in the path and in the content of each text file (not in the binaries of the allowed list).
- **Nothing from the list is printed**: a finding says «the term on line N of the private list» and the first line of
  the file where it appears; if the term is in the path, the path is shown with that part masked (`***`).
- Without the variable, only the public rules run, it exits with 0 if there is nothing else and says so on the last line
  («Private list: not set up»). With `--require-private`, without the variable it exits with 2: that is what is used
  before publishing.
- With `TALOS_TERMINOS_PRIVADOS` set, its name until 23-12-2026, and not the new one, it exits with 2: the list would be
  left without looking at.
- In the CI (`.github/workflows/ci.yml`, job `basico`) the list arrives through the repo secret
  `TALOS_TERMINOS_PRIVADOS` (the file's content; the secret keeps its name of before), which the step writes to a
  temporary file. PRs that come from a fork do not receive secrets: there only the public rules run.

## Adding an exception

A line in `prohibidos-permitidos.txt` with the exact path from the repo root and the decision that covers it:

```
brand/talos-icono.jpeg  # D-014
```

- Without a decision, or with one that is not in the table of `DECISIONS.md`, the script exits with 2. If no decision
  covers it, the decision is written first (with Ale if it touches D-003 or D-004) and then the exception.
- The exception frees that path from **all** the rules, not just one.
- The version of the file being checked is read (HEAD or index), not the one on disk: it has to be committed.
- An exception that no longer matches any file gives a warning (exits with 0); it is removed.

## What it does NOT cover

- **The content** of text files, except personal paths and the private list. A `.py` or a `.md` with data of a private
  product pasted without its name, G-code renamed to `.txt` or a Bambu configuration copied into a `.json` with another
  name get through. A detail that identifies something without naming it (a measurement, a label) is not seen either.
- **Commit messages**: it does not look at them.
- **Git history**: it only looks at HEAD or the index. Something that went into an earlier commit and was deleted is
  still in the history and is not seen.
- **Third-party sources and repos copied as text** (D-004): a directory of someone else's code without a submodule gets
  through.
- **Licences** (D-006, D-016): it does not read them. The Python inventory is `docs/licencias-python.md`, and
  `pruebas/test_licencias_python.py` only checks that it has the pinned versions.
- **Other absolute paths**: `/tmp/…`, `C:\Users\…`, `~/` with a folder not in the rule, or the folder of a user with one
  of the example names.
- **Uncommitted files**: what is on the disk and not in git is not checked. To stop before committing, `--index` has to
  be run by hand or from a `pre-commit` hook (not installed).
- `.gitignore` avoids committing some formats, but `git add -f` skips it; this check is what stops it in the CI.

# old_names.py

```
python3 scripts/old_names.py            # looks at HEAD: after the commit
python3 scripts/old_names.py --index    # looks at what would go in the next commit
```

Until 23-12-2026 the commands, fields, codes, options and files of TALOS had Spanish names (D-371). A single one that
comes back is not seen by anyone: whoever reads it finds nothing and says so as if it were true. The script looks for
them in what crosses to a file, a contract, the terminal or another program, and says the new name of each one. The
names come from the table of the converter, `workers/talos_trabajadores/convert/data.json`. There is no other list.

- **A name that can be nothing else** counts anywhere outside comments: a variable, an option, a format, a file, a
  folder with its `/`, a name with `_`, a command after `talos`.
- **A plain word** is also everyday Spanish, and the code inside and the data of many tests are still in Spanish: it
  only counts by its place (the key of an object, the value of a field that had it, a comparison, a field of a Rust
  struct that is written without `rename`, alone between backticks). In the desktop app it does not count (D-376).
- **An exception** is a line in `old_names_allowed.txt`: paths, names and the reason. One that is no longer needed
  fails too.

- **Every text file** is looked at: one of a kind without rules of its own (`.css`, `.lock`, `.desktop`…), by whole lines.

What it does NOT cover: a new Spanish name that TALOS never had; comments and docstrings; words that are the same in both languages
(`error`, `material`, `base`…) or shorter than three letters outside JSON; plain words that travel in a variable or in a
list (`for name in ["…", "…"]`); and, in the app, a plain word read from outside, which only its types look at. Run on
the version from before the change, it marks 79 % of the lines that the change touched (comments and sentences
included) [A]: it catches one that comes back, it does not prove that there is none.

# dibujar_conjunto.py

Draws an assembly (`talos-assembly/1`) as PNG for a person to see: for each angle of a joint, a sheet with four views
(isometric from the front, isometric from behind —the exact opposite direction—, front from +Z and side from +X), each
body in a colour, CAD edges on top, legend, and measurements in mm (axes in the front and side views; ruler and triad in
the isometric ones). «Up» is the opposite of the assembly's `gravity`. It reuses the geometry of `fits` (the same
placed bodies and the same groups each joint rotates), so what is seen is what the command measures. With the `.venv`
Python (cadquery and matplotlib):

```
.venv/bin/python scripts/dibujar_conjunto.py ASSEMBLY BASE OUTPUT [--angles 0 60 -60] [--joint ID] [--cut z=8]
```

It leaves `<name>_<angle>.png` in OUTPUT (`rodilla_plus60.png`…; with a section, `rodilla_minus60_cut_z8.png`) and
exits with 0; if `fits` would reject the assembly (a missing STEP, a broken datasheet…) or the section is badly
written, it exits with 2 and its reason, leaving nothing. Same input, same bytes. The images do not go into the repo.

- **Real depth** (`rasterizar.py`, numpy only, no GPU or display): orthographic projection of the OCCT triangles, z per
  pixel (what is in front hides), flat shading with a light fixed to the camera. `mplot3d` was used before; it sorts by
  collection and painted parts from behind in front.
- **Edges**: the OCCT ones (without the cylinders' seams), sampled at half a pixel; a sample is painted if in its 3×3
  pixel neighbourhood there is something no more than 0.15 mm in front of it.
- **`--cut axis=value`**: removes whatever has that coordinate greater than the value, in the four views. Where the
  plane passes inside a body (parity of the ray's crossings behind the plane) that body is seen light and hatched, on the
  plane; if two bodies overlap there (a screw's shank inside the datasheet's solid plate), the one with less volume. The
  views where the plane is edge-on (side view with a z section) carry no hatching.

What it does not do: it does not smooth (flat shading: cylinders seen from the side come out in bands), edges are 1–2 px,
the scale is the same across the sheets of one run (those of the angles together), not across different runs.

Test: `scripts/pruebas/test_dibujar_conjunto.py`. With the system Python and numpy (without numpy they are skipped,
saying so), the rasteriser with boxes: the front one hides from both isometric views, a box inside a U, a hidden edge, the
section of a hollow box, of a solid block and of a screw in a solid plate. With `.venv`, the knee: which body is seen at
specific pixels (axis, tibia, thigh, heads under the bar at ±60° with and without `--cut z=8`), nothing of the idler
wheel inside the thigh's silhouette in the isometric view, equal bytes in two runs and one sheet in under 20 s pinned to
two cores. In the CI these tests run before `.venv` is set up, so there the knee ones are skipped.

# informe_proyecto.py

A design's dossier to show to someone outside: **a single** self-contained **HTML** (no network or JavaScript, sheets in
base64, A4 when printed) made only from what the receipts say, plus the cross-check D-065 asks for.

```
python3 scripts/informe_proyecto.py PROYECTO --output expediente.html [--state CARPETA_DE_ESTADO]
    [--assembly assembly.json] [--receipts receipts] [--title "…"] [--angles 0 60 -60] [--joint ID]
    [--without-drawings] [--date 2026-12-01T12:00+01:00] [--full-paths] [--partial]
```

The quoted phrases below are the script's literal output.

- `PROYECTO` is the base folder (the paths of `inputs` hang from it); `--assembly` and `--receipts` are relative to it.
  Receipts: the `*.json` of the folder, without subfolders (`historial/` does not count); a file that is not a
  `talos-receipt/1` is named («not a receipt») and does not count. If they exist, it reads `loads.json` and `PROGRESS.md`
  (at the end, escaped and folded).
- **Cross-check** (at the very top; the only thing the script checks on its own): with `--state` (the folder that has
  `jobs/`), each receipt against `jobs/<job_id>/receipt.json` **by content** (the JSON read, written one
  single way: the terminal sorts the keys and ends with a newline, and that is not a failure; 1, 1.0 and `true` are
  different); each `inputs[].sha256` against the current file; `loads.json` against `data.loads.sha256` of the
  `simulate` receipt and against its `output/loads.json`; that all receipts give the same fingerprint for each file; the
  non-empty `thresholds`/`parameters` of each `request.json` («arguments that are not the defaults»). A `job_id`
  that is not hexadecimal or an input that leaves the project is not followed: it counts as a failure. Without
  `--state`, «not cross-checked with the state folder», stated at the top as a caveat, with «it could not be checked that
  the receipts some commands pass to others are the published ones».
- **What passes from one command to another** (D-065), recognised by the file's content, not by its name, its folder or
  its role: an input that is a `talos-receipt/1` must be, with `--state`, equal to the one published with its
  `job_id` («<command> used as <role> a receipt that is not the published one (<path>)») and, with or without state, the one
  the dossier shows for that command and part: the same file or one with the same content (decision: an exact copy in
  another folder is fine and the detail says so); if the dossier shows none for that command and part, «to review» (covered by
  «INCOMPLETE»). An input that is a `talos-loads/1` (whatever it is called) must have the fingerprint
  `data.loads.sha256` of a `simulate` receipt of the dossier and, with `--state`, be equal to its `output/loads.json`.
  Whatever does not comply: «DOSSIER NOT RELIABLE».
- **Chain**: `prints` and `measure` of each part of the assembly (by its `part`/`solid` input), and `fits`,
  `simulate` and `holds` of THAT assembly (its `assembly` input is `--assembly`). If any is missing, «INCOMPLETE:
  missing …» and it exits with 1; `--partial` deliberately asks for a dossier with fewer commands: it
  says so as a caveat and exits with 0 if the rest is fine. A receipt of `fits`, `simulate` or `holds` of another
  assembly in the folder is a cross-check failure. Two or more receipts of the same command and part come out at the top
  as a caveat with their verdicts (the worst wins).
- **Order of the page**, for someone who does not know the project: title and what a receipt is; verdict in one sentence
  («NOT valid as it is» if any `fails`, `not_evaluable` or `rejected`; «Nothing fails; things left to review: N»;
  «Everything passes»; before it, «INCOMPLETE: missing …» and, even before that, with the cross-check wrong,
  «DOSSIER NOT RELIABLE: …», in red);
  the cross-check, and a line with how many things the receipts declare they do not cover and a link to the end; the
  first sheet; table of receipts (in chain order); numbers (mass from `measure`; torque, locking, margin and posture from
  `simulate`; lowest safety factor and the ten lowest from `holds` —since 0.7.0, of each connection only its worst and, with
  a whole robot, of each part too; if the lists do not fit in the receipt, it says what is missing; both point to
  `output/rows.json`—; clearances, sweep, clearance at each step, maximum `gap_mm` and `zones` from `fits` —«—» if the
  receipt does not carry them, like `fits` 0.2.0—; slicing findings from `prints`); the «to review» items in the skill's two blocks; «More sheets» (those of the other
  angles, if there is more than one); what TALOS does not check (the de-duplicated union of `scope.does_not_cover`,
  complete, folded in `<details>` and open when printed with `::details-content`); design files with their fingerprint
  and the receipt-by-receipt cross-check; the log; the footer (date, versions, folders and the command it was generated
  with). It never writes «ready to print» or «verified». Everything that comes from a file is escaped. «things left to
  review: N» counts each `data.to_review` and each slicing finding of the gate table.
- **Paths**: the dossier is shown outside. By default, only the name comes out of the project and state folders, and the
  home folder (`~`, the one in `HOME`) is written `~` in everything shown (the command, receipt texts, the sheets'
  reason). `--full-paths` leaves everything as it is.
- **Sheets**: it imports `dibujar_conjunto.py` (by default, the first joint at 0° and at its two limits). With the system
  `python3` there is no CadQuery: the dossier comes out anyway with «sheets not generated: <reason>».
  To have them, the `.venv` Python.

It exits with **0** if nothing gives «fails», «not evaluable» or «rejected», the cross-check is fine (or was not asked
for) and the chain is whole (or `--partial` was asked for), **1** if not, **2**
if the project cannot be read (no assembly, no receipts folder, no receipt at all, `--state` without `jobs/`), and
it writes a summary line. Same files and same `--date`, same bytes.

**It does not:** validate the receipts against their schema (it only reads what it finds, «—» if missing or of another
type: `"data": 5` does not bring the script down), authenticate anything beyond
comparing with the state folder (whoever can write in it can change both), look at receipts in `historial/` or at the
`prints` findings that the receipt does not carry (it says so: «only in the job's detail»).

Test: `scripts/pruebas/test_informe_proyecto.py` (system python3): all fine → 0 with the cross-check sentences; a receipt
with a changed number, an input changed or missing, `loads.json` changed or different from the published one, a receipt
not in the state folder, `job_id` with `..`, an input outside the project and two fingerprints of the same solid → 1
and «DOSSIER NOT RELIABLE» at the top; `fails`, `not_evaluable`, `rejected` → 1 and «NOT valid as it is»; without
`--state` → the caveat (with the sentence about what passes between commands); receipts written by the terminal (sorted
keys) → «same as the published one» and 0, and `true` → `1` → «DIFFERENT»; a measurement forged in another folder used by
`simulate` and `holds`, with and without state, a published measurement that is not the one shown and a receipt-input
with another role → 1; an exact copy → 0; loads with another name or in any role that are not those of `simulate`, or with
their fingerprint but different from the published one → 1, and a copy with another name → 0; incomplete chain →
«INCOMPLETE» and 1, with `--partial` → caveat and 0, NOT RELIABLE before INCOMPLETE, a receipt of another assembly; two
receipts of the same command and part; non-default arguments; escaped `<script>`; a file that is not a receipt; absent
field → «—»; `data` and receipt fields of another type (number, text, list, null, boolean) in each command → never an
exception; two runs → same bytes; without CadQuery → without sheets; unreadable project → 2; through the terminal; the
order of the sections; and that by default the home folder does not come out (with `HOME` pointed at the temporary
folder).

# pruebas/test_habilidad.py

Ties `skill/` (SKILL.md and the files it points to, D-097) to `contracts/` (standard library only; it runs in the CI
with the rest of `scripts/pruebas`): the header, the five commands, the arguments of each example and of the «The chain»
tables against the `input` of their command (those that do not exist, the required ones that are missing, and that
between them all they carry each command once), each identifier in backticks (command, field, code of a declaration or
of the core, or a name from a short list), the «to review» types searched for in the workers' code, the receipt's fields
and verdicts against its schema, and each path of a receipt (`data.gate.zones`) against that of the commands that
carry it: a list says which they are and, where the schema is open, the name is searched for in the workers. That it does
not point to `contracts/`, which is not installed with it. That what is not default (D-120) is complete where it says it
is not touched and in the report. Of the stages: that SKILL.md points to each file there is and
to none that is not, that each stage has a manual and a template and asks only for the manual of its commands, the shape
of the `PROJECT.md` template and the caps on lines per file and characters per stage. `TALOS_SKILL` (the path of a
SKILL.md, with the rest in its folder) and `TALOS_CONTRACTS` point it at other copies. **It does not check** the text
outside the backticks (that a path that exists holds what the sentence says), words without an underscore or the terminal
options.
