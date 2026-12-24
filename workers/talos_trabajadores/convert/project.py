"""A project of before, read and written again with today's names. It never writes in the project it reads.

If something is not understood (an unknown field, a value that is not in its list, a name that is already one of today's) nothing is
converted and all of it is said at once. Converted: assemblies, datasheets, loads, materials, simulations, what is declared for training,
the arguments of each command, PROJECT.md, REPORT.md and the pages of the stages, and the names of the files and folders TALOS reads by name.

Never converted: receipts and exports (they carry fingerprints: they are made again), what was accepted in the G-code and its rules, and any
name or sentence the person wrote. A sign-off keeps its words and its fingerprint, which no longer matches: the person signs again.

`Names(undo=True)` goes the other way, from today's names to those of before."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
from pathlib import Path, PurePosixPath

from . import servo_ids

DATA = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
SCHEMA_OF = {"talos-conjunto/1": "conjunto", "talos-ficha/1": "ficha", "talos-cargas/1": "cargas", "talos-materiales/1": "materiales",
             "talos-simulacion/1": "ventana/simulacion", "talos-para-entrenar/1": "training"}
RECEIPTS = ("talos-recibo/1", "talos-recibo-corto/1", "talos-recibo-detalle/1", "talos-estado/1")
EXPORT = "talos-exportado/1"
GATE = ("gcode_fino.aceptados 1", "gcode_fino.proceso 1")
CHAIN = ("se_imprime", "medir", "encaja", "simula", "aguanta")
PATH_FIELDS = {"conjunto#pieza.solido", "conjunto#componente.ficha", "cargas#conjunto.ruta", "ventana/simulacion#entradas.ruta"}
# Free text in the contract, but the app only draws these: any other is shown as it is, and here it stays.
KNOWN = {"ventana/simulacion#tipo": {"elementos_finitos": "finite_elements", "fluidos": "fluids", "calor": "heat", "movimiento": "motion",
                                     "vibracion": "vibration"},
         "ventana/simulacion#cargas.tipo": {"fuerza": "force"}, "ventana/simulacion#apoyos.tipo": {"empotrado": "fixed", "gira": "turns"}}
CASE_IDS = (("sostener_", "hold_"), ("bloqueo_", "stall_"))
FEM = ("_elementos_finitos", "_finite_elements")
SKILL_COPY = ".claude/skills/talos"
FOLDERS = ("piezas/", "fichas/", "recibos/", "encargo/", "etapas/", "simulaciones/", "exportado/", "fotos/")
ROOT_FILES = ("PROYECTO.md", "INFORME.md", "AVANCE.md", "conjunto.json", "cargas.json", "proyecto.3mf", "materiales.json")
TEXTS = {".py", ".sh", ".md", ".txt", ".toml", ".yml", ".yaml", ".json"}
# How much of a file of the root is read to know when it is from: `format` goes at the beginning.
LOOK = 256 * 1024


def quoted(path: str) -> str:
    """An argument, to copy it and paste it in the terminal. With `$'…'`, what cannot be shown in a line goes by its bytes."""
    if path.isprintable():
        return shlex.quote(path)
    return "$'" + "".join("\\" + x if x in "\\'" else x if x.isprintable() else "".join(f"\\{b:03o}" for b in x.encode("utf-8", "surrogateescape"))
                          for x in path) + "'"


class Stop(Exception):
    """The table does not have what it should: it is a fault of TALOS."""


class Names:
    """The table, in one direction. `es` and `en` below are always Spanish and English; `undo` only changes who asks."""

    def __init__(self, undo: bool = False):
        self.undo = undo

        def one(kind, some=None):
            return {es: pairs[0][0] for es, pairs in DATA["names"][kind].items() if some is None or es in some}
        self.commands, self.subcommands, self.options = one("command"), one("subcommand"), one("option")
        self.folders = {es[:-1]: en[:-1] for es, en in one("folder", FOLDERS).items()}
        self.root_files = one("file", ROOT_FILES)
        self.stage_files = {es: en for es, en in one("file").items() if re.fullmatch(r"[1-5]-\w+\.md", es)}
        self.formats = one("format")

    def way(self, table: dict) -> dict:
        return {en: es for es, en in table.items()} if self.undo else table

    def of(self, es: str, en: str) -> str:
        """How a name is written in what is being read."""
        return en if self.undo else es

    def word(self, kind: str, es: str, where: str) -> str | None:
        """The English of `es` at `where`, or None."""
        pairs = DATA["names"][kind].get(es, [])
        for en, places in pairs:
            if where in places:
                return en
        words = {en for en, _ in pairs}
        return words.pop() if len(words) == 1 else None

    def spanish_format(self, text: str) -> str | None:
        """The format of before for one that is being read, or None if it is not one of the table."""
        if not self.undo:
            return text if text in GATE or text.rpartition("/")[0] in self.formats else None
        return next((es + text[len(en):] for es, en in self.formats.items() if text in (en, f"{en}/{text.rpartition('/')[2]}")), None)

    def path(self, path: str) -> str:
        """The new name of a file or folder of the project, as it is written (relative, with `/`)."""
        if not path or path.startswith(("/", "~")) or "\\" in path or ".." in path.split("/"):
            return path
        lead = re.match(r"(?:\./)*", path)[0]
        parts = path[len(lead):].split("/")
        top, last = parts[0], len(parts) - 1
        if last == 0:
            parts[0] = self.way(self.root_files).get(top, self.way(self.folders).get(top, top))
        else:
            parts[0] = self.way(self.folders).get(top, top)
            brief, photos, sims = self.of("encargo", "brief"), self.of("fotos", "photos"), self.of("simulaciones", "simulations")
            if top == self.of("etapas", "stages") and last == 1:
                parts[1] = self.way(self.stage_files).get(parts[1], parts[1])
            if top == brief and last >= 2 and parts[1].startswith(f"{photos}-"):
                parts[1] = self.way({"fotos": "photos"})[photos] + parts[1][len(photos):]
            if last == 2 and (top == photos or (top == brief and parts[1].startswith(("fotos-", "photos-")))):
                parts[2] = self.way({"comentarios.txt": "comments.txt"}).get(parts[2], parts[2])
            if top == sims:
                parts[1] = self.simulation(parts[1])
                if last == 2:
                    parts[2] = self.way({"simulacion.json": "simulation.json"}).get(parts[2], parts[2])
        m = re.fullmatch(r"(.+)\.([a-z_]+)\.json", parts[-1])
        if m and m[2] in self.way(self.commands):
            parts[-1] = f"{m[1]}.{self.way(self.commands)[m[2]]}.json"
        return lead + "/".join(parts)

    def simulation(self, ident: str) -> str:
        old, new = FEM[::-1] if self.undo else FEM
        return ident[:-len(old)] + new if ident.endswith(old) else ident


class Converter:
    """One JSON document along its schema. The schema is always the Spanish one."""

    def __init__(self, names: Names, contract: str, schema: dict, problem, file: str, paths: list):
        self.names, self.contract, self.root, self.file, self.paths = names, contract, schema, file, paths
        self._problem = problem

    def problem(self, code: str, where: str, text: str):
        self._problem(code, self.file, f"{where or '(root)'}: {text}")

    def flat(self, node, path: str, isfile: bool = False, seen: tuple = ()):
        """The node with every schema that can apply to it: (schema, path in the table, is a file of the project)."""
        if not isinstance(node, dict):
            return
        isfile = isfile or "x-papel" in node or f"{self.contract}#{path}" in PATH_FIELDS
        yield node, path, isfile
        ref = node.get("$ref")
        if ref and ref not in seen:
            name = ref.rsplit("/", 1)[1]
            yield from self.flat(self.root["$defs"][name], name, isfile, (*seen, ref))
        for k in ("oneOf", "anyOf", "allOf"):
            for x in node.get(k, []):
                yield from self.flat(x, path, isfile, seen)
        for k in ("then", "else"):
            if k in node:
                yield from self.flat(node[k], path, isfile, seen)

    def value(self, x, nodes: list, at: str, parent=None):
        flat = [y for n, p, f in nodes for y in self.flat(n, p, f)]
        if isinstance(x, dict):
            return self.object(x, flat, at)
        if isinstance(x, list):
            items = [(n["items"], p, f) for n, p, f in flat if isinstance(n.get("items"), dict)]
            return [self.value(y, items, f"{at}[{i}]") for i, y in enumerate(x)]
        return self.string(x, flat, at, parent) if isinstance(x, str) else x

    def object(self, x: dict, flat: list, at: str) -> dict:
        fields, maps = {}, []
        for n, p, f in flat:
            for es, sub in n.get("properties", {}).items():
                fields.setdefault(es, []).append((sub, f"{p}.{es}" if p else es, f))
            if isinstance(n.get("additionalProperties"), dict):
                maps.append((n["additionalProperties"], p, f))
        if not fields and not maps:
            return x                                                # free in the contract: settings of the slicer
        table = {}
        for es, subs in fields.items():
            words = {self.names.word("field", es, f"{self.contract}#{p}") for _, p, _ in subs}
            if len(words) != 1 or None in words:
                raise Stop(f"the table has no single word for “{es}” in {self.contract}: {words}")
            en = words.pop()
            table[self.names.of(es, en)] = es, self.names.of(en, es)
        if len(table) != len(fields):
            raise Stop(f"two fields of {self.contract} at {at} end in the same name")
        out = {}
        for k, v in x.items():
            here = f"{at}.{k}" if at else k
            if k in table:
                es, new = table[k]
                out[new] = self.value(v, fields[es], here, x)
            elif maps:
                out[k] = self.value(v, maps, here, x)               # the key is a name the person gives: a joint, a material
            else:
                self.problem("unknown_field", at, f"unknown field “{k}”")
        return out

    def string(self, x: str, flat: list, at: str, parent):
        closed, free = {}, False
        for n, p, f in flat:
            if f:
                self.paths.append((self.file, at, x))
                return self.names.path(x)
            options = n["enum"] if "enum" in n else [n["const"]] if "const" in n else None
            for es in options or []:
                if isinstance(es, str):
                    closed[es] = p
            free = free or (options is None and ("string" in n.get("type", "") or "pattern" in n))
        if closed:
            for es, p in closed.items():
                en = self.names.formats[es[:-2]] + "/1" if es.startswith("talos-") else \
                    self.names.word("value", es, f"{self.contract}#{p}")
                if en is None:
                    raise Stop(f"the table has no word for the value “{es}” in {self.contract}#{p}")
                if x == self.names.of(es, en):
                    return self.names.of(en, es)
            if not free:
                self.problem("unknown_value", at, f"unknown value “{x}”")
            return x
        where = {p for _, p, _ in flat}
        for p in where:
            if known := KNOWN.get(f"{self.contract}#{p}"):
                return self.names.way(known).get(x, x)
        if self.contract == "cargas" and "caso.id" in where:
            return self.case_id(x, parent, at)
        if self.contract == "ventana/simulacion" and "id" in where:
            return self.names.simulation(x)
        if self.contract == "ventana/simulacion" and "conjunto" in where:
            return self.names.path(f"{x}.json")[:-5]                # it is the name of the file of the assembly, without `.json`
        return x

    def case_id(self, x: str, parent: dict, at: str) -> str:
        """`sostener_<joint>` and `bloqueo_<joint>` are names TALOS builds; any other id is of whoever wrote the file."""
        joint = parent.get(self.names.of("junta", "joint"))
        for es, en in CASE_IDS:
            old, new = self.names.of(es, en), self.names.of(en, es)
            if x == f"{old}{joint}":
                return f"{new}{joint}"
            if x == f"{new}{joint}":
                self.problem("already_new", at, f"the id “{x}” is already the converted one")
        return x


def _no_duplicates(pairs: list) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a field appears twice")
    return out


def _no_constant(name: str):
    raise ValueError(f"it has {name}, which is not a number of JSON")


def _indent_of(text: str):
    m = re.match(r"\s*[\[{]\r?\n([ \t]+)", text)
    return None if not m else "\t" if "\t" in m[1] else len(m[1])


def _unreadable(e: OSError):
    raise e


def formats_at_root(folder: Path, key: str) -> dict:
    """{name: format} of the `.json` of the root that say one in the field `key`, by their first bytes."""
    out = {}
    for f in sorted(folder.iterdir()):
        if f.name.endswith(".json") and f.is_file():
            with open(f, "rb") as r:
                m = re.search(rb'"' + key.encode() + rb'"\s*:\s*"([^"\\]{1,60})"', r.read(LOOK))
            if m:
                out[f.name] = m[1].decode("utf-8", "replace")
    return out


def is_project(folder: Path, names: Names) -> bool:
    """Whether it is a project with the names `names` reads: an assembly at its root, or its page and its stages. The same the app looks at
    (app/electron/proyectos.ts) and the core (core/talos-nucleo/src/old_project.rs)."""
    if (folder / names.of("PROYECTO.md", "PROJECT.md")).is_file() and (folder / names.of("etapas", "stages")).is_dir():
        return True
    assembly = names.of("talos-conjunto/1", "talos-assembly/1")
    return assembly in formats_at_root(folder, names.of("formato", "format")).values()


class Project:
    def __init__(self, source: Path, names: Names):
        self.source, self.names, self.problems = source, names, []
        self.new = {}                       # path in the source -> (new path, bytes, or None if it is copied as it is)
        self.empty = []                     # folders with nothing in them
        self.folders = {}                   # path in the source -> who can read it
        self.was = {}                       # path in the source -> its size and its date when it was read
        self.receipts, self.left_out, self.warnings, self.unsigned = [], [], [], []
        self.paths, self.converted, self.exports = [], set(), []
        self.strange = {}                   # path in the source -> its format, one of TALOS that is not converted

    def problem(self, code: str, path: str | None, text: str):
        self.problems.append({"code": code, "path": path, "text": text})

    def leave(self, code: str, path: str, text: str):
        self.left_out.append({"code": code, "path": path, "text": text})

    def warn(self, code: str, path: str, text: str, **more):
        self.warnings.append({"code": code, "path": path, "text": text, **more})

    # -------------------------------------------------------------------------------------------- files
    def read(self):
        files = []
        for folder, subfolders, inside in os.walk(self.source, onerror=_unreadable):
            if Path(folder) != self.source:
                self.folders[Path(folder).relative_to(self.source).as_posix()] = os.stat(folder).st_mode & 0o777
            for n in sorted(subfolders):
                p = Path(folder, n)
                rel = p.relative_to(self.source).as_posix()
                if rel == SKILL_COPY:
                    self.leave("skill", rel, "the TALOS skill of before: the app puts today's when an agent starts; from the terminal, link it as "
                                             "`talos setup` says")
                elif p.is_symlink():
                    self.leave("link", rel, "a link to a folder")
                else:
                    continue
                subfolders.remove(n)
            subfolders.sort()
            if not subfolders and not inside and Path(folder) != self.source:
                self.empty.append(Path(folder).relative_to(self.source).as_posix())
            files += [Path(folder, n) for n in inside]
        for f in sorted(files):
            rel = f.relative_to(self.source).as_posix()
            if f.is_symlink() or not f.is_file():
                self.leave("link" if f.is_symlink() else "not_a_file", rel, "a link" if f.is_symlink() else "it is not a file")
                continue
            self.was[rel] = self.now(rel)
            open(f, "rb").close()                                   # one that is only copied is not read until later, and `--check` ends before
            if f.suffix.lower() == ".json":
                self.json(rel, f)
            elif f.suffix.lower() == ".md":
                self.page(rel, f)
            else:
                self.new[rel] = (self.names.path(rel), None)
                if f.name == ".git":
                    self.git(rel, f)
        for rel, x in self.exports:
            self.export(rel, x)
        self.check_names()
        self.find_mentions()

    def git(self, rel: str, f: Path):
        """In a worktree or a submodule, `.git` is a file that says where its git is. It goes over as it is: only the person knows what they want."""
        leads = f.read_bytes().decode("utf-8", "replace").partition("gitdir:")[2].strip()
        if leads and (os.path.isabs(leads) or not Path(os.path.normpath(f.parent / leads)).is_relative_to(self.source)):
            self.warn("git", rel, "the copy is still tied to the git of the original (it is a worktree or a submodule): what is staged or committed in "
                                  "the copy changes the original's. Before using git in the copy, delete this file there; with `git init` it starts its own")

    def now(self, rel: str) -> tuple:
        s = (self.source / rel).stat()
        return s.st_size, s.st_mtime_ns

    def export(self, page: str, x: dict):
        """What TALOS exported stays behind, and only that: the files that `page` lists and that are still as it left them. Whatever the person
        has put or changed there is not made again by exporting. What stays does not have to be understood, and an answer of TALOS that was saved
        there does not stop the conversion of the project. A page in the folder of the project itself takes nothing with it: what it lists is the
        project."""
        folder = page.rpartition("/")[0]
        inside = f"{folder}/" if folder else ""
        rows = x.get(self.names.of("ficheros", "files"))
        listed = {f"{inside}{r.get(self.names.of('ruta', 'path'))}": r.get("sha256") for r in rows if isinstance(r, dict)} if folder and isinstance(rows, list) else {}
        own = {r for r, sha in listed.items() if r in self.was and hashlib.sha256((self.source / r).read_bytes()).hexdigest() == sha}
        for r in own:
            self.new.pop(r, None)
            self.converted.discard(r)
        saved = {r: kind for r, kind in self.strange.items() if folder and r.startswith(inside) and r not in own} if own or not listed else {}
        for r, kind in saved.items():
            self.new[r] = (self.names.path(r), None)
            self.warn("unknown_format", r, f"copied as it is: format “{kind}”, which this converter does not know")
        self.problems = [x for x in self.problems if x["path"] not in own and x["path"] not in saved]
        self.paths = [x for x in self.paths if x[0] not in own]
        self.leave("export", folder if own and folder else page, "exported by TALOS: export it again")
        theirs = sorted(r[len(inside):] for r in self.new if r.startswith(inside)) if folder else []
        if theirs and (own or not listed):
            n = len(theirs)
            more = f" and {n - 6} more" if n > 6 else ""
            self.warn("export", folder, f"{'1 file' if n == 1 else f'{n} files'} here {'is' if n == 1 else 'are'} not as TALOS exported "
                                        f"{'it' if n == 1 else 'them'}, or not of the export, and {'goes' if n == 1 else 'go'} over: "
                                        f"{', '.join(theirs[:6])}{more}. Before exporting to a folder with this name, move "
                                        f"{'it' if n == 1 else 'them'}")

    def json(self, rel: str, f: Path):
        raw = f.read_bytes()
        try:
            text = raw.decode("utf-8")
            x = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
            json.dumps(x, ensure_ascii=False, allow_nan=False).encode("utf-8")                  # 1e999, or half a character
        except (ValueError, RecursionError) as e:
            if b'"talos-' in raw[:LOOK] or rel == self.names.of("conjunto.json", "assembly.json"):
                self.problem("other", rel, f"it is of TALOS and cannot be read as JSON ({e})")
                return
            self.new[rel] = (self.names.path(rel), None)
            self.warn("not_read", rel, f"copied without looking inside: it cannot be read as JSON ({e})")
            return
        kind = x.get(self.names.of("formato", "format")) if isinstance(x, dict) else None
        other = x.get(self.names.of("format", "formato")) if isinstance(x, dict) else None
        if isinstance(other, str) and other.startswith("talos-"):
            self.problem("already_new", rel, f"it already has the {self.names.of('new', 'old')} names ({other})")
            return
        spanish = self.names.spanish_format(kind) if isinstance(kind, str) else None
        if spanish in RECEIPTS:
            self.receipts.append((rel, x))
        elif spanish == EXPORT:
            self.exports.append((rel, x))
        elif spanish in GATE:
            self.leave("gcode_gate", rel, "of the check of the G-code: accept it or write it again after repeating `prints`")
        elif spanish in SCHEMA_OF:
            name = SCHEMA_OF[spanish]
            if name == "ficha":
                servo_ids.in_datasheet(x, self.names, DATA["servo_ids"])
            if name == "conjunto":
                servo_ids.in_assembly(x, self.source, self.names, DATA["servo_ids"])
            self.put(rel, text, self.document(rel, x, name, DATA["schemas"][name]))
            if name == "cargas":
                there = self.names.path(rel)
                # The commands of the TALOS that will open the copy: going back, those of before.
                simulate, holds = ("simula", "aguanta") if self.names.undo else ("simulate", "holds")
                self.warn("loads", rel, f"converted, but its fingerprint changes: repeat `{simulate}` and copy its new one into {there} before "
                                        f"`{holds}`", new_path=there)
            if name == "ventana/simulacion":
                self.warn("simulation", rel, "converted, but if it names an assembly or a loads file it is no longer up to date: generate it again")
        elif isinstance(kind, str) and kind.startswith("talos-"):
            self.strange[rel] = kind
            self.problem("unknown_value", rel, f"format “{kind}”: this converter does not know it")
        elif (new := self.arguments(rel, x)) is not None:
            self.put(rel, text, new)
        else:
            self.new[rel] = (self.names.path(rel), None)
            self.warn("not_read", rel, "copied without looking inside: it is not a JSON of TALOS")

    def put(self, rel: str, text: str, new: dict):
        self.converted.add(rel)
        end = "\n" if text.endswith("\n") else ""
        self.new[rel] = (self.names.path(rel), (json.dumps(new, ensure_ascii=False, indent=_indent_of(text)) + end).encode("utf-8"))

    def document(self, rel: str, x: dict, name: str, schema: dict, start: str = "") -> dict:
        return Converter(self.names, name, schema, self.problem, rel, self.paths).value(x, [(schema, start, False)], "")

    def arguments(self, rel: str, x) -> dict | None:
        """Arguments of a command: by the name of the file (`knee.simula.json`) or, without it, by their fields."""
        if not isinstance(x, dict) or not x:
            return None
        commands = {self.names.of(es, en): es for es, en in self.names.commands.items()}
        m = re.fullmatch(r".+\.([a-z_]+)\.json", rel.rsplit("/", 1)[-1])
        if m and m[1] in commands:
            es = commands[m[1]]
            if unknown := sorted(set(x) - self.fields(es)):
                self.problem("unknown_field", rel, f"(root): unknown field “{'”, “'.join(unknown)}” in the arguments of {m[1]}")
                return {}
            return self.document(rel, x, es, DATA["commands"][es], "entrada")
        results = []
        for es in CHAIN:
            if self.fields(es, only_required=True) <= set(x) <= self.fields(es):
                new = self.document(rel, x, es, DATA["commands"][es], "entrada")
                if new not in results:
                    results.append(new)
        if len(results) > 1:
            self.problem("other", rel, "arguments of a command, but it is not clear which: call it <name>.<command>.json")
        return results[0] if results else None

    def fields(self, es: str, only_required: bool = False) -> set:
        schema = DATA["commands"][es]
        some = schema.get("required", []) if only_required else schema["properties"]
        return {self.names.of(f, self.names.word("field", f, f"{es}#entrada.{f}")) for f in some}

    # -------------------------------------------------------------------------------------------- pages
    def page(self, rel: str, f: Path):
        new = self.names.path(rel)
        page, report, progress = (self.names.of(es, en) for es, en in (("PROYECTO.md", "PROJECT.md"), ("INFORME.md", "REPORT.md"),
                                                                       ("AVANCE.md", "PROGRESS.md")))
        text = None
        if rel in (page, report, progress) or PurePosixPath(rel).parent.as_posix() == self.names.of("etapas", "stages"):
            try:
                text = f.read_bytes().decode("utf-8")
            except UnicodeDecodeError as e:
                self.problem("other", rel, f"it is not UTF-8 text ({e})")
                return
        if text is None:
            self.new[rel] = (new, None)
            return
        inside, out = False, []
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n")
            end = line[len(body):]
            if rel == page:
                body, inside = self.sign_off(rel, body, inside)
            if rel == report:
                body = self.not_checked(body)
            out.append(self.quoted(body) + end)
        self.new[rel] = (new, "".join(out).encode("utf-8"))
        self.converted.add(rel)

    HEAD = ("## Vales", "## Sign-offs")
    STAGES = (("Encargo", "Brief"), ("Forma", "Shape"), ("Piezas", "Parts"), ("Conjunto", "Assembly"), ("Informe", "Report"))
    SIGNED = (("sin vale", "no sign-off"), ("vale de ", "sign-off by "), (", huella ", ", fingerprint "))

    def sign_off(self, rel: str, line: str, inside: bool) -> tuple:
        old, new = self.names.of(*self.HEAD), self.names.of(*self.HEAD[::-1])
        if line.rstrip() == new:
            self.problem("already_new", rel, f"it already has “{new}”")
        if line.rstrip() == old:
            return line.replace(old, new), True
        if line.startswith("## "):
            return line, False
        m = re.fullmatch(r"(- )([1-5])( )([^:]*)(:\s*)(.*)", line) if inside else None
        if not m:
            return line, inside
        stage = self.STAGES[int(m[2]) - 1]
        name = self.names.of(*stage[::-1]) if m[4] == self.names.of(*stage) else m[4]
        said = m[6]
        none, by, mark = (self.names.of(*x) for x in self.SIGNED)
        new_none, new_by, new_mark = (self.names.of(*x[::-1]) for x in self.SIGNED)
        s = re.fullmatch(re.escape(by) + r"(.+, \d{4}-\d\d-\d\d)" + re.escape(mark) + r"(`?[0-9a-f]{12}`?\s*)", said)
        if s:
            said = f"{new_by}{s[1]}{new_mark}{s[2]}"
            self.unsigned.append(f"{m[2]} {name}: {s[1]}")
        elif said.startswith(none):
            said = new_none + said[len(none):]
        elif said.strip():
            self.problem("other", rel, f"a sign-off that cannot be read: “{line}”")
        return "".join((*m.groups()[:3], name, m[5], said)), inside

    def not_checked(self, line: str) -> str:
        """The lines of the report that name what was not checked, which TALOS looks for."""
        old, new = self.names.of("- Sin comprobar: ", "- Not checked: "), self.names.of("- Not checked: ", "- Sin comprobar: ")
        on, new_on = self.names.of(" sobre ", " on "), self.names.of(" on ", " sobre ")
        m = re.fullmatch(re.escape(old) + r"([a-z_]+)" + re.escape(on) + r"(\S+)(.*)", line)
        if m and m[1] in self.names.way(self.names.commands):
            return f"{new}{self.names.way(self.names.commands)[m[1]]}{new_on}{self.names.path(m[2])}{m[3]}"
        return line

    def quoted(self, line: str) -> str:
        """Between `…`: names of files of the project and commands of the terminal. `<rellenar` is what TALOS looks for."""
        subcommands = self.names.way({**self.names.subcommands, **self.names.commands})
        options = self.names.way(self.names.options)

        def one(m):
            t = m[1]
            c = re.fullmatch(r"(talos )([a-z_-]+)(.*)", t)
            if c and c[2] in subcommands:
                rest = " ".join(options.get(x) or self.names.path(x) for x in c[3].split(" "))
                return f"`{c[1]}{subcommands[c[2]]}{rest}`"
            return f"`{self.names.path(t.rstrip('/'))}{'/' if t.endswith('/') else ''}`" if re.fullmatch(r"[\w./<>: -]+", t) else m[0]
        return re.sub(r"`([^`]+)`", one, line).replace(self.names.of("<rellenar", "<fill in"), self.names.of("<fill in", "<rellenar"))

    # -------------------------------------------------------------------------------------------- checks
    def check_names(self):
        back, taken = Names(not self.names.undo), {}
        for rel, new in [*((r, n) for r, (n, _) in self.new.items()), *((r, self.names.path(r)) for r in self.empty)]:
            if back.path(new) != rel:
                self.problem("already_new", rel, f"its name is already one of the {self.names.of('new', 'old')} ones (it would be of {back.path(new)})")
            if new in taken:
                self.problem("clash", rel, f"it and {taken[new]} would both be called {new}")
            taken[new] = rel
        for file, at, path in self.paths:
            if self.names.path(path) != path and back.path(self.names.path(path)) != path:
                self.problem("already_new", file, f"{at}: the path “{path}” is already one of the new ones")

    def find_mentions(self):
        """Files of the person that name something whose name changes. They are not touched: they are told."""
        commands, subcommands = self.names.way(self.names.commands), self.names.way(self.names.subcommands)
        words = [*(f"{x}/" for x in self.names.way(self.names.folders)), *self.names.way(self.names.root_files), *(f".{c}.json" for c in commands),
                 *(f"talos {c} " for c in (*commands, *subcommands)), *(f"mcp__talos__{c}" for c in commands), self.names.of("--raiz", "--root")]
        for rel in self.new:
            if rel in self.converted or rel.startswith(".git/") or PurePosixPath(rel).suffix.lower() not in TEXTS:
                continue
            text = (self.source / rel).read_bytes().decode("utf-8", "replace")
            if hits := [w for w in words if w in text]:
                more = f" and {len(hits) - 6} more" if len(hits) > 6 else ""
                self.warn("names_old", rel, f"copied as it is, and it names something that has changed its name: {', '.join(hits[:6])}{more}",
                          new_path=self.new[rel][0])
        if self.receipts and (report := self.names.of("INFORME.md", "REPORT.md")) in self.converted:
            self.warn("report", report, "converted, but it speaks of the receipts of before: write it again when they are repeated")
        receipts = {r for r, _ in self.receipts}
        for p in sorted({p for _, _, p in self.paths if p not in self.new and p not in receipts and not (self.source / p).exists()}):
            self.warn("missing", p, "it is named and it was not there before either")
        behind = [x["path"] for x in self.left_out]
        for p in sorted({p for _, _, p in self.paths if p not in self.new and any(p == b or p.startswith(f"{b}/") for b in behind)}):
            self.warn("missing", p, "it is named and it stays behind: put it in the copy, or change what names it")

    def only_capitals(self) -> list:
        """[(name, another one, what each one is called in the copy)] of the files and folders that only differ in capitals: on some disks, one."""
        spelled = {}                                                # without capitals -> {name in the copy: name in the project}
        for rel, new in [*((r, n) for r, (n, _) in self.new.items()), *((r, self.names.path(r)) for r in self.empty)]:
            was, now = rel.split("/"), new.split("/")               # a new name has as many folders as the one of before
            for i in range(1, len(now) + 1):
                key = "/".join(now[:i - 1]), now[i - 1].casefold()  # inside the same folder: if the folders differ, that is told
                spelled.setdefault(key, {}).setdefault(now[i - 1], "/".join(was[:i]))
        return [(a, b, x, y) for names in spelled.values() for (x, a), (y, b) in zip(names.items(), list(names.items())[1:])]

    # -------------------------------------------------------------------------------------------- output
    def bytes_to_write(self) -> int:
        return sum(len(content) if content is not None else (self.source / rel).stat().st_size for rel, (_, content) in self.new.items())

    def write(self, to: Path):
        """Everything, in the folder `to`, which exists and is empty."""
        def folder(path: PurePosixPath):
            # One by one, and never `to`: with `parents=True`, if somebody takes it away halfway it would start again with what is left.
            for x in [*reversed(path.parents), path]:
                if x.parts:
                    (to / x).mkdir(exist_ok=True)
        if self.receipts:
            folder(PurePosixPath(self.names.path(self.names.of("recibos", "receipts"))))       # where today's have to go
        for rel in self.empty:
            folder(PurePosixPath(self.names.path(rel)))
        for rel, (new, content) in self.new.items():
            folder(PurePosixPath(new).parent)
            if content is None:
                shutil.copy2(self.source / rel, to / new)
            else:
                (to / new).write_bytes(content)
                shutil.copystat(self.source / rel, to / new)
        for rel, mode in self.folders.items():
            if (there := to / self.names.path(rel)).is_dir():
                there.chmod(mode | 0o700)

    def wrong(self, to: Path) -> list:
        """What is in the copy and should not be, what is missing or cut, and what has changed in the project since it was read."""
        there = {f.relative_to(to).as_posix(): f.lstat().st_size for f in to.rglob("*") if not f.is_dir() or f.is_symlink()}
        should = {new: (rel, len(content) if content is not None else self.was[rel][0]) for rel, (new, content) in self.new.items()}
        out = sorted(set(there) - set(should)) + [rel for new, (rel, size) in should.items() if there.get(new) != size]
        for rel in self.new:
            try:
                if self.now(rel) != self.was[rel]:
                    out.append(rel)
            except FileNotFoundError:
                out.append(rel)
        return list(dict.fromkeys(out))

    def to_repeat(self) -> list:
        """[(receipt of before, the order that makes it again, or why there is none)], in the order they are run; without the ones put aside."""
        order = {self.names.of(es, en): i for i, (es, en) in enumerate((c, self.names.commands[c]) for c in CHAIN)}
        field, commands = self.names.of("orden", "command"), self.names.way(self.names.commands)
        out = []
        for rel, x in sorted((r for r in self.receipts if r[0].count("/") < 2), key=lambda r: (order.get(r[1].get(field), 9), r[0])):
            command = commands.get(x.get(field))
            name = rel.rsplit("/", 1)[-1]
            args = next((n for r, (n, _) in self.new.items() if r in self.converted and r.rsplit("/", 1)[-1] == name), None)
            if command is None:
                out.append((rel, "it is not a receipt of a command"))
            elif args is None:
                out.append((rel, f"`{command}`: there is no arguments file with its name"))
            else:
                out.append((rel, f"talos {command} {quoted(args)} {self.names.of('--until-done', '--hasta-acabar')} > {quoted(self.names.path(rel))}"))
        return out

    def put_aside(self) -> tuple:
        """(how many receipts are deeper inside, in which folders): old ones, kept on purpose."""
        deep = [r.rsplit("/", 1)[0] for r, _ in self.receipts if r.count("/") > 1]
        return len(deep), sorted(set(deep))
