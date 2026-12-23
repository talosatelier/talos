# scripts/

| File | What it does |
|---|---|
| `prohibidos.py` | Fails if the repo holds anything of what «never goes in» (D-003, D-004, D-020, D-298). Standard library only, Python 3.10 |
| `prohibidos-permitidos.txt` | Exceptions to `prohibidos.py`, each with its decision |
| `pruebas/test_prohibidos.py` | Tests of `prohibidos.py`: each one sets up a temporary git repo and runs the script as a process |
| `check.sh` | Format, lint and tests of the Rust core; the CI runs it |
| `ci_que_correr.py` | Which long CI jobs are needed according to the files that change (D-094). When in doubt, all of them |
| `humo_se_imprime.sh` | Smoke test of `se_imprime` for people, from the terminal with Bambu Studio (`nucleo/README.md`, «The `se_imprime` table») |
| `informe_proyecto.py` | A design's dossier in a single HTML: receipts cross-checked with the state folder, numbers, «to review» items and reference sheets |
| `pruebas/test_informe_proyecto.py` | Its tests, with synthetic projects and state folders (standard library only) |

The CI (`.github/workflows/ci.yml`) has three jobs:

- `basico` (shown as «Basic checks»), always: `prohibidos.py`, the tests of `scripts/` and those of `contratos/`; at
  the end it decides whether the others are needed.
- `motor` («Core and checks»): Python environment, assembly drawing, `check.sh` and `trabajadores/probar.sh`.
- `ventana` («Desktop app»): types and unit tests. The browser and Electron ones do not run there:
  `ventana/probar.sh`, locally.

A PR that only touches documents runs `basico`. The `push` to `main` does not repeat `motor` or `ventana` if the PR
already passed with that same exact content. A new folder at the root makes `test_ci_que_correr.py` fail until it is
classified.

The contract tests are not here: `contratos/pruebas/test_contratos.py` (needs `jsonschema`, pinned in
`contratos/pruebas/requisitos.txt`; how to run it, in `contratos/README.md`). The CI runs them too.

## prohibidos.py

```
python3 scripts/prohibidos.py            # lo registrado en HEAD
python3 scripts/prohibidos.py --indice   # lo que hay en el índice: lo que iría en el próximo commit
python3 scripts/prohibidos.py --json     # la misma lista en JSON (hallazgos, avisos, errores, lista_privada, codigo)
TALOS_TERMINOS_PRIVADOS=/ruta/fuera/del/repo/terminos.txt python3 scripts/prohibidos.py --exigir-privados
```

(Without options it checks what is committed in HEAD; `--indice`, what is in the index, that is, what would go in the
next commit; `--json`, the same list in JSON.)

Exit code: **0** clean · **1** something forbidden · **2** could not check (not a repo, no git, git fails, a repo
without commits without `--indice`, a badly written exception, a private list that is unreadable, empty or with a badly
written expression, or `--exigir-privados` without the list). A 2 is never «clean».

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
| In any text file (`.md`, `.ts`, `.tsx`, `.rs`, `.py`, `.yml`…): a user's home folder, `/home/<usuario>` or `/Users/<usuario>`, except the example names (`ana`, `quien`, `user`, `usuario`, `persona`, `x`, `a`…: `USUARIOS_DE_EJEMPLO`) | D-020 |
| In any text file: `~/`, `$HOME/` or `${HOME}/` followed by a personal folder: `talos-…` or `talos_…` (copies and working folders outside the repo), `backup(s)`, `obsidian`, `Documents`/`Documentos`, `Desktop`/`Escritorio`, or `.claude/projects`, `.claude/rules` and `.claude/memory…` (what Claude Code keeps about whoever uses it). `~/.config`, `~/.local`, `~/Downloads`, `~/.claude/skills`… are standard places and do not count | D-020 |
| Git submodule | D-004 (cloned third-party repos) |

Each text rule gives the first line where it triggers.

## The private list (D-298)

The names that must not come out (the private reference product, companies and people from the earlier research) are
not written in this script or in any file of the repo: the repo is public and a list of forbidden terms would publish
them. Fingerprints (sha256 of each word) were ruled out: they are short or common words, and with a dictionary they come
out in seconds.

- The list lives **outside the repo**: a text file, one Python regular expression per line (`#` and empty lines do not
  count), case insensitive. Its path goes in the `TALOS_TERMINOS_PRIVADOS` variable.
- It is searched in the path and in the content of each text file (not in the binaries of the allowed list).
- **Nothing from the list is printed**: a finding says «the term on line N of the private list» and the first line of
  the file where it appears; if the term is in the path, the path is shown with that part masked (`***`).
- Without the variable, only the public rules run, it exits with 0 if there is nothing else and says so on the last line
  («Lista privada: sin configurar»). With `--exigir-privados`, without the variable it exits with 2: that is what is used
  before publishing.
- In the CI (`.github/workflows/ci.yml`, job `basico`) the list arrives through the repo secret
  `TALOS_TERMINOS_PRIVADOS` (the file's content), which the step writes to a temporary file. PRs that come from a fork
  do not receive secrets: there only the public rules run.

## Adding an exception

A line in `prohibidos-permitidos.txt` with the exact path from the repo root and the decision that covers it:

```
marca/talos-icono.jpeg  # D-014
```

- Without a decision, or with one that is not in the table of `DECISIONES.md`, the script exits with 2. If no decision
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
- **Uncommitted files**: what is on the disk and not in git is not checked. To stop before committing, `--indice` has to
  be run by hand or from a `pre-commit` hook (not installed).
- `.gitignore` avoids committing some formats, but `git add -f` skips it; this check is what stops it in the CI.

# dibujar_conjunto.py

Draws an assembly (`talos-conjunto/1`) as PNG for a person to see: for each angle of a joint, a sheet with four views
(isometric from the front, isometric from behind —the exact opposite direction—, front from +Z and side from +X), each
body in a colour, CAD edges on top, legend, and measurements in mm (axes in the front and side views; ruler and triad in
the isometric ones). «Up» is the opposite of the assembly's `gravedad`. It reuses the geometry of `encaja` (the same
placed bodies and the same groups each joint rotates), so what is seen is what the command measures. With the `.venv`
Python (cadquery and matplotlib):

```
.venv/bin/python scripts/dibujar_conjunto.py CONJUNTO BASE SALIDA [--angulos 0 60 -60] [--junta ID] [--corte z=8]
```

It leaves `<nombre>_<ángulo>.png` in SALIDA (`rodilla_mas60.png`…; with a section, `rodilla_menos60_corte_z8.png`) and
exits with 0; if `encaja` would reject the assembly (a missing STEP, a broken datasheet…) or the section is badly
written, it exits with 2 and its reason, leaving nothing. Same input, same bytes. The images do not go into the repo.

- **Real depth** (`rasterizar.py`, numpy only, no GPU or display): orthographic projection of the OCCT triangles, z per
  pixel (what is in front hides), flat shading with a light fixed to the camera. `mplot3d` was used before; it sorts by
  collection and painted parts from behind in front.
- **Edges**: the OCCT ones (without the cylinders' seams), sampled at half a pixel; a sample is painted if in its 3×3
  pixel neighbourhood there is something no more than 0.15 mm in front of it.
- **`--corte eje=valor`**: removes whatever has that coordinate greater than the value, in the four views. Where the
  plane passes inside a body (parity of the ray's crossings behind the plane) that body is seen light and hatched, on the
  plane; if two bodies overlap there (a screw's shank inside the datasheet's solid plate), the one with less volume. The
  views where the plane is edge-on (side view with a z section) carry no hatching.

What it does not do: it does not smooth (flat shading: cylinders seen from the side come out in bands), edges are 1–2 px,
the scale is the same across the sheets of one run (those of the angles together), not across different runs.

Test: `scripts/pruebas/test_dibujar_conjunto.py`. With the system Python and numpy (without numpy they are skipped,
saying so), the rasteriser with boxes: the front one hides from both isometric views, a box inside a U, a hidden edge, the
section of a hollow box, of a solid block and of a screw in a solid plate. With `.venv`, the knee: which body is seen at
specific pixels (axis, tibia, thigh, heads under the bar at ±60° with and without `--corte z=8`), nothing of the idler
wheel inside the thigh's silhouette in the isometric view, equal bytes in two runs and one sheet in under 20 s pinned to
two cores. In the CI these tests run before `.venv` is set up, so there the knee ones are skipped.

# informe_proyecto.py

A design's dossier to show to someone outside: **a single** self-contained **HTML** (no network or JavaScript, sheets in
base64, A4 when printed) made only from what the receipts say, plus the cross-check D-065 asks for.

```
python3 scripts/informe_proyecto.py PROYECTO --salida expediente.html [--estado CARPETA_DE_ESTADO]
    [--conjunto conjunto.json] [--recibos recibos] [--titulo "…"] [--angulos 0 60 -60] [--junta ID]
    [--sin-laminas] [--fecha 2026-12-01T12:00+01:00] [--rutas-completas] [--parcial]
```

The quoted verdict phrases below are the script's literal output, in Spanish.

- `PROYECTO` is the base folder (the paths of `entradas` hang from it); `--conjunto` and `--recibos` are relative to it.
  Receipts: the `*.json` of the folder, without subfolders (`historial/` does not count); a file that is not a
  `talos-recibo/1` is named («no es un recibo») and does not count. If they exist, it reads `cargas.json` and `AVANCE.md`
  (at the end, escaped and folded).
- **Cross-check** (at the very top; the only thing the script checks on its own): with `--estado` (the folder that has
  `trabajos/`), each receipt against `trabajos/<id_trabajo>/recibo.json` **by content** (the JSON read, written one
  single way: the terminal sorts the keys and ends with a newline, and that is not a failure; 1, 1.0 and `true` are
  different); each `entradas[].sha256` against the current file; `cargas.json` against `datos.cargas.sha256` of the
  `simula` receipt and against its `salida/cargas.json`; that all receipts give the same fingerprint for each file; the
  non-empty `umbrales`/`parametros` of each `peticion.json` («arguments that are not the defaults»). An `id_trabajo`
  that is not hexadecimal or an input that leaves the project is not followed: it counts as a failure. Without
  `--estado`, «sin cotejar con el estado» (not cross-checked with the state folder), stated at the top as a caveat, with
  «no se ha podido comprobar que los recibos que unas órdenes pasan a otras sean los publicados» (it could not be checked
  that the receipts some commands pass to others are the published ones).
- **What passes from one command to another** (D-065), recognised by the file's content, not by its name, its folder or
  its role: an input that is a `talos-recibo/1` must be, with `--estado`, equal to the one published with its
  `id_trabajo` («<orden> usó como <papel> un recibo que no es el publicado (<ruta>)») and, with or without state, the one
  the dossier shows for that command and part: the same file or one with the same content (decision: an exact copy in
  another folder is fine and the detail says so); if the dossier shows none for that command and part, «ojo» (covered by
  «INCOMPLETO»). An input that is a `talos-cargas/1` (whatever it is called) must have the fingerprint
  `datos.cargas.sha256` of a `simula` receipt of the dossier and, with `--estado`, be equal to its `salida/cargas.json`.
  Whatever does not comply: «EXPEDIENTE NO FIABLE» (dossier not reliable).
- **Chain**: `se_imprime` and `medir` of each part of the assembly (by its `pieza`/`solido` input), and `encaja`,
  `simula` and `aguanta` of THAT assembly (its `conjunto` input is `--conjunto`). If any is missing, «INCOMPLETO: faltan
  …» (incomplete: missing …) and it exits with 1; `--parcial` deliberately asks for a dossier with fewer commands: it
  says so as a caveat and exits with 0 if the rest is fine. A receipt of `encaja`, `simula` or `aguanta` of another
  assembly in the folder is a cross-check failure. Two or more receipts of the same command and part come out at the top
  as a caveat with their verdicts (the worst wins).
- **Order of the page**, for someone who does not know the project: title and what a receipt is; verdict in one sentence
  («NO vale como está» (not valid as it is) if any `falla`, `no_evaluable` or `rechazado`; «Sin ningún falla; quedan N
  cosas a mirar» (no failures; N things left to review); «Todo pasa» (all pass); before it, «INCOMPLETO: faltan …» and,
  even before that, with the cross-check wrong, «EXPEDIENTE NO FIABLE: …», in red);
  the cross-check, and a line with how many things the receipts declare they do not cover and a link to the end; the
  first sheet; table of receipts (in chain order); numbers (mass from `medir`; torque, locking, margin and posture from
  `simula`; minimum coefficient and the ten lowest from `aguanta` —since 0.7.0, of each connection only its worst and, with
  a whole robot, of each part too; if the lists do not fit in the receipt, it says what is missing; both point to
  `salida/filas.json`—; clearances, sweep, clearance at each step, maximum `hueco_mm` and `zonas` from `encaja` —«—» if the
  receipt does not carry them, like `encaja` 0.2.0—; slicing findings from `se_imprime`); the «to review» items in the skill's two blocks; «Más láminas» (more sheets: those of the other
  angles, if there is more than one); what TALOS does not check (the de-duplicated union of `alcance.no_cubre`,
  complete, folded in `<details>` and open when printed with `::details-content`); design files with their fingerprint
  and the receipt-by-receipt cross-check; the log; the footer (date, versions, folders and the command it was generated
  with). It never writes «ready to print» or «verified». Everything that comes from a file is escaped. «N cosas a mirar»
  counts each `datos.a_mirar` and each slicing finding of the gate table.
- **Paths**: the dossier is shown outside. By default, only the name comes out of the project and state folders, and the
  home folder (`~`, the one in `HOME`) is written `~` in everything shown (the command, receipt texts, the sheets'
  reason). `--rutas-completas` leaves everything as it is.
- **Sheets**: it imports `dibujar_conjunto.py` (by default, the first joint at 0° and at its two limits). With the system
  `python3` there is no CadQuery: the dossier comes out anyway with «láminas no generadas: <motivo>» (sheets not
  generated). To have them, the `.venv` Python.

It exits with **0** if nothing gives «falla», «no evaluable» or «rechazado», the cross-check is fine (or was not asked
for) and the chain is whole (or `--parcial` was asked for), **1** if not, **2**
if the project cannot be read (no assembly, no receipts folder, no receipt at all, `--estado` without `trabajos/`), and
it writes a summary line. Same files and same `--fecha`, same bytes.

**It does not:** validate the receipts against their schema (it only reads what it finds, «—» if missing or of another
type: `"datos": 5` does not bring the script down), authenticate anything beyond
comparing with the state folder (whoever can write in it can change both), look at receipts in `historial/` or at the
`se_imprime` findings that the receipt does not carry (it says so: «solo en el detalle del trabajo», only in the job's
detail).

Test: `scripts/pruebas/test_informe_proyecto.py` (system python3): all fine → 0 with the cross-check sentences; a receipt
with a changed number, an input changed or missing, `cargas.json` changed or different from the published one, a receipt
not in the state folder, `id_trabajo` with `..`, an input outside the project and two fingerprints of the same solid → 1
and «EXPEDIENTE NO FIABLE» at the top; `falla`, `no_evaluable`, `rechazado` → 1 and «NO vale como está»; without
`--estado` → the caveat (with the sentence about what passes between commands); receipts written by the terminal (sorted
keys) → «igual al publicado» and 0, and `true` → `1` → «DISTINTO»; a measurement forged in another folder used by
`simula` and `aguanta`, with and without state, a published measurement that is not the one shown and a receipt-input
with another role → 1; an exact copy → 0; loads with another name or in any role that are not those of `simula`, or with
their fingerprint but different from the published one → 1, and a copy with another name → 0; incomplete chain →
«INCOMPLETO» and 1, with `--parcial` → caveat and 0, NO FIABLE before INCOMPLETO, a receipt of another assembly; two
receipts of the same command and part; non-default arguments; escaped `<script>`; a file that is not a receipt; absent
field → «—»; `datos` and receipt fields of another type (number, text, list, null, boolean) in each command → never an
exception; two runs → same bytes; without CadQuery → without sheets; unreadable project → 2; through the terminal; the
order of the sections; and that by default the home folder does not come out (with `HOME` pointed at the temporary
folder).

# pruebas/test_habilidad.py

Ties `habilidad/` (SKILL.md and the files it points to, D-097) to `contratos/` (standard library only; it runs in the CI
with the rest of `scripts/pruebas`): the header, the five commands, the arguments of each example and of the «The chain»
tables against the `entrada` of their command (those that do not exist, the required ones that are missing, and that
between them all they carry each command once), each identifier in backticks (command, field, code of a declaration or
of the core, or a name from a short list), the «to review» types searched for in the workers' code, the receipt's fields
and verdicts against its schema, and each path of a receipt (`datos.puerta.zonas`) against that of the commands that
carry it: a list says which they are and, where the schema is open, the name is searched for in the workers. That it does
not point to `contratos/`, which is not installed with it. That what is not default (D-120) is complete where it says it
is not touched and in the report. Of the stages: that SKILL.md points to each file there is and
to none that is not, that each stage has a manual and a template and asks only for the manual of its commands, the shape
of the `PROYECTO.md` template and the caps on lines per file and characters per stage. `TALOS_HABILIDAD` (the path of a
SKILL.md, with the rest in its folder) and `TALOS_CONTRATOS` point it at other copies. **It does not check** the text
outside the backticks (that a path that exists holds what the sentence says), words without an underscore or the terminal
options.
