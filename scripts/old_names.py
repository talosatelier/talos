#!/usr/bin/env python3
"""Fails if a Spanish name of the ones TALOS had until 23-12-2026 (D-371) comes back to a place that others read.

It looks at the files of HEAD or, with --index, at those of the next commit. The names come from the only table there
is, the converter's (`workers/talos_trabajadores/convert/data.json`).

What counts:
- Anywhere in a text or a document: a name that can be nothing else. A `TALOS_…` variable, an `--option`, a
  `talos-…` format, a file, a folder with its `/`, a name with `_`, and a command after `talos`.
- A plain word (the old names of «type», «part», «passes»…) is also everyday Spanish, and the identifiers and the data
  of many tests are still in Spanish. It only counts as the key of an object, as the value of a field that had that
  value, as the argument of a command, or alone between backticks in a document.
- In the desktop app plain words do not count: the names inside it are for another version, and what it reads from
  outside has its types. In the comments, and in the text that documents a function, nothing counts.
- A text file of a kind that has no rules of its own (`.sh`, `.yml`, `.css`, `.lock`…) is looked at by whole lines: every
  file that is counted has been looked at.

The exceptions are in `old_names_allowed.txt`, each with its reason; one that is no longer needed also fails.
Exit codes: 0 none · 1 an old name, or an exception to remove · 2 it could not be checked.
Standard library only (Python 3.10).
"""

import argparse
import ast
import collections
import fnmatch
import itertools
import json
import os
import re
import sys
import warnings

import prohibidos as P

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, "..", "workers", "talos_trabajadores", "convert", "data.json")
ALLOWED = "scripts/old_names_allowed.txt"

COMMENT_AND_STRINGS = {
    "py": r"""(?P<skip>\#[^\n]*)
        |[rbfuRBFU]{0,2}(?:\"\"\"(?P<a>(?:[^\\]|\\.)*?)\"\"\"|'''(?P<b>(?:[^\\]|\\.)*?)'''|"(?P<c>(?:[^"\\\n]|\\.)*)"|'(?P<d>(?:[^'\\\n]|\\.)*)')""",
    "rs": r"""(?P<skip>//[^\n]*|/\*.*?\*/|'(?:[^'\\\n]|\\[^\n]{1,8}?)')
        |b?r(?P<h>\#*)"(?P<a>.*?)"(?P=h)|b?"(?P<b>(?:[^"\\]|\\.)*)\"""",
    "ts": r"""(?P<skip>(?<![:\w])//[^\n]*|/\*.*?\*/|(?<=[(,=:\[!&|?;\n])[ ]*/(?![/*])(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*)
        |"(?P<a>(?:[^"\\\n]|\\.)*)"|'(?P<b>(?:[^'\\\n]|\\.)*)'|`(?P<c>(?:[^`\\]|\\.)*)`""",
    "json": r'''(?P<skip>(?!))|"(?P<a>(?:[^"\\]|\\.)*)"''',
}
COMMENT_AND_STRINGS = {k: re.compile(v, re.S | re.X) for k, v in COMMENT_AND_STRINGS.items()}
LANGUAGE = {"py": "py", "rs": "rs", "ts": "ts", "tsx": "ts", "mts": "ts", "mjs": "ts", "cjs": "ts", "js": "ts",
            "json": "json", "jsonl": "json"}

# A name that can be nothing else, inside any text.
SURE = re.compile(r"(?<![\w-])(?:TALOS_[A-Z0-9_]+|--[a-z][a-z0-9-]*|[A-Za-z0-9_][\w-]*(?:\.\w+)*/?)")
AFTER_TALOS = re.compile(r"(?<![\w/.-])(?:talos|TALOS|\$TALOS\"?) ([a-z][a-z_-]*)(?![\w/.=-])")
VARIABLE = re.compile(r"\benv\??\.(TALOS_[A-Z0-9_]+)|[{,]\s*(TALOS_[A-Z0-9_]+)\s*:")
# The service of the app: `/api/v1/receipts?assembly=…`.
ROUTE = re.compile(r"/api/v1/(\w+)|[?&](\w+)=")
# A field inside others: `data.printing`, `/data/printing`, `#/$defs/path`.
DOTTED = re.compile(r"(?<![\w./$-])[a-z]\w*(?:\.[a-z]\w*)+(?![\w/(-])")
POINTER = re.compile(r"#?(?:/[\w$]+)+")
A_FILE = re.compile(r"\.(?:json|step|stl|obj|3mf|md|txt|py|rs|ts|xml|log)$")
# Shorter plain words (`en`, `de`, `t`…) are everything at once.
SHORT = 3
WORD = re.compile(r"[A-Za-z][\w-]*")
# A plain word is a name by its place: what comes before and after the string that holds it.
KEY_BEFORE = re.compile(r"(?:\.(?:get|get_mut|pop|setdefault|contains_key|remove)\(\s*&?|\w\]?\[\s*|rename\s*=\s*|\?\.\[)$")
FOLDER_BEFORE = re.compile(r"(?:\.join\(\s*&?|[\w)\]] / )$")
# Plain words inside a longer text: between backticks, as the key of a piece of JSON, or read in the code of an f"{…}".
IN_BACKTICKS = re.compile(r"(?<!`)`([a-z][a-z-]*)`(?!`)")
KEY_INSIDE = re.compile(r"""\\?"([a-z]\w*)\\?"\s*:""")
KEY_READ = re.compile(r"""[\w\])]\['([a-z]\w*)'\]|\.get\('([a-z]\w*)'""")
KEY_AFTER = re.compile(r"\s*:(?!:)|\s+(?:not\s+)?in\s+[a-z]")
VALUE_BEFORE = re.compile(r"""["'](\w+)["']\)?\]?\)?\s*(?::|==|!=|=|,)\s*\[?\s*$""")
COMPARED_BEFORE = re.compile(r"[=!]=\s*(?:Some\()?\s*$")
COMPARED_AFTER = re.compile(r"\)?\s*(?:=>|[=!]=)")
IN_A_LIST = re.compile(r"""["'](?:enum|const)["']\s*:\s*(?:\[[^\]]*)?$""")
REQUIRED = re.compile(r"""["']required["']\s*:\s*\[[^\]]*$""")
ARGUMENT_BEFORE = re.compile(r"""(?:\.arg\(\s*|(?:args|talos|run|correr|lanzar)\w*\(\s*&?\[\s*|(?:\btalos\b|TALOS|BIN)\w*["')]*\s*,\s*)$""")

# What names a piece of the code, which has its own names: `dest="…"`, `getattr(a, "…")`, `__all__ = ["…"]`.
OF_THE_CODE = re.compile(r"(?:\bdest\s*=\s*|\b(?:patch\.object|[gs]etattr|hasattr)\([^()]*,\s*|__(?:all|slots)__\s*=\s*[\[(][^\])]*)$")
# The code inside a text: f"{…}", format!("{…}"), `${…}`. A piece of JSON starts with a quote, so it is not one.
HOLE = re.compile(r"\$?\{[A-Za-z_][^{}\"]*\}")
# The desktop app and the contracts between its own programs.
APP = re.compile(r"app/|contracts/app/(?:AGENTES|MOTOR)\.md$")
# A struct of Rust that is read from a file or written to it: a field without `rename` goes with its own name.
STRUCT = re.compile(r"#\[derive\([^)]*\b(?:Des|S)erialize\b[^)]*\)\]\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?struct\s+\w+[^;{]*\{(?P<body>.*?)\n\s*\}", re.S)
FIELD = re.compile(r"(?P<marks>(?:#\[(?:[^\]\"]|\"[^\"]*\")*\]\s*)*)(?:pub(?:\([^)]*\))?\s+)?(?P<name>[a-z]\w*)\s*:(?!:)[^\n]*")


# What the kinds of the table are here.
KINDS = {
    **dict.fromkeys(("env", "option", "format", "keyword"), "sure"),
    **dict.fromkeys(("field", "receipt_field", "make_field", "worker_key", "case_table", "mcp_argument", "placeholder", "state_file"), "field"),
    **dict.fromkeys(("value", "receipt_value", "make_value", "to_review_type", "role", "option_value", "option_word", "code",
                     "make_failure", "reason", "setup"), "value"),
    **dict.fromkeys(("command", "subcommand", "subcommand_worker"), "command"),
    "file": "file", "folder": "folder", "route": "route", "text": "text",
}
# The fields of today that have a value of a closed list, for the values whose field is not in the contracts of the table.
HAVE_VALUES = {"code", "type", "verdict", "status", "state", "command", "reason", "origin", "comparison", "how", "who", "x-role"}


# Where a text of the table has something of each project, not of TALOS.
A_ROUTE = r"(?:/api/v1/|\?)(\w+)"
HOLE_OF_A_TEXT = r"<(?=\w+>)|\{|…|\b(?:ORDEN|QUIÉN|NOMBRE|n)\b"


def values_of(node, field, places):
    """Notes in `places` the fields that have each value of a contract."""
    if isinstance(node, list):
        for one in node:
            values_of(one, field, places)
    elif isinstance(node, dict):
        for value in [node.get("const"), *node.get("enum", [])]:
            if isinstance(value, str) and field:
                places[value].add(field)
        for key, inside in node.items():
            if key in ("properties", "$defs"):
                for name, schema in inside.items():
                    values_of(schema, name, places)
            elif key not in ("const", "enum", "required"):
                values_of(inside, field, places)


def fixed_part(text):
    """What a text of the table always says, as an expression: `regla:NAME` is `regla:`; None if it is too little."""
    fixed = re.split(HOLE_OF_A_TEXT, text)[0]
    if len(fixed) < 6 or fixed.isalpha():
        return None
    # `regla::before` is a class of a style sheet.
    return r"(?<!\w)" + re.escape(fixed) + (r"\b" if fixed[0] == "_" else r"(?!:)" if fixed[-1] == ":" else "")


class Table:
    """The old names, by how each one is recognised."""

    def __init__(self, data):
        if unknown := set(data["names"]) - set(KINDS):
            raise P.NoSePudoComprobar(f"the table of names has kinds that this script does not know: {', '.join(sorted(unknown))}")
        rows = [(KINDS[kind], old.rstrip("/"), new.rstrip("/")) for kind, names in data["names"].items()
                for old, options in names.items() for new, _ in options]
        fields = {old: new for kind, old, new in rows if kind == "field"}
        places = collections.defaultdict(set)                       # the value -> the fields that could have it
        values_of(list(data["schemas"].values()) + list(data["commands"].values()), None, places)
        self.english = {new for _, _, new in rows}
        self.new = collections.defaultdict(set)
        self.sure, self.files, self.folders = set(), set(), set()
        self.keys, self.values, self.commands = set(), {}, set()
        texts, self.routes = set(), set()
        for kind, old, new in rows:
            # The same in both languages, or also an English name of the table: it says nothing.
            if old == new or old in self.english:
                continue
            if kind == "text" or " " in old:
                texts.add(old)
            elif kind == "route":
                for was, now in zip(re.findall(A_ROUTE, old), re.findall(A_ROUTE, new)):
                    self.routes.add(was)
                    self.new[was].add(now)
            elif kind == "file" and "." in old:
                self.files.add(old)
            elif kind == "folder":
                self.folders.add(old)
            elif kind == "sure" or "_" in old.strip("_"):
                self.sure.add(old)
            elif kind == "field":
                self.keys.add(old)
            elif kind == "command":
                self.commands.add(old)
            self.new[old].add(new)
            if kind == "text" and fixed_part(old):
                self.new[re.split(HOLE_OF_A_TEXT, old)[0]].add(new)
            if kind in ("value", "command") and old not in self.sure:
                self.values.setdefault(old, set()).update({fields.get(f, f) for f in places.get(old, ())} or HAVE_VALUES)
        self.texts = re.compile("|".join(sorted(filter(None, map(fixed_part, texts)), key=len, reverse=True)))
        self.known = (self.keys | self.sure | self.english) - {"tmp"}
        self.plain = self.keys | self.commands | {v for v in self.values if "_" not in v}

    def sure_in(self, text, ours, dotted=True):
        """[(position, old name)] of the names of a text that can be nothing else. `dotted`: also inside `data.to_review`."""
        if WORD.fullmatch(text):                                    # most of them, and the rest of this is slow
            if text in self.sure:
                yield 0, text
            return
        for m in SURE.finditer(text):
            word = m[0].rstrip("/")
            folder = m[0] != word and text[max(0, m.start() - 3):m.start()] != "://"
            known = self.sure | (self.folders if folder else self.files)
            old = [word] if word in known else []
            if not old and dotted and "." in word and not A_FILE.search(word) and not word.startswith("talos_trabajadores."):
                old = [part for part in word.split(".") if part in self.sure]
            if old and not in_the_repo(text, m, ours):
                yield from ((m.start(), one) for one in old)
        for m in AFTER_TALOS.finditer(text):
            if m[1] in self.commands:
                yield m.start(1), m[1]
        for m in ROUTE.finditer(text):
            if (m[1] or m[2]) in self.routes:
                yield m.start(), m[1] or m[2]
        yield from ((m.start(), m[0]) for m in self.texts.finditer(text))

    def inside(self, path):
        """The old names of a path of fields, if everything in it is a name of the table: `piece.stl` or `/no/such` are not."""
        parts = [p for p in re.split(r"[./]", path.lstrip("#")) if p and not p.isdigit() and p != "$defs"]
        return [p for p in parts if p in self.keys and len(p) >= SHORT] if all(p in self.known for p in parts) else []

    def by_place(self, word, before, after, short=False):
        """Whether a plain word, alone in its string, is a name there."""
        if len(word) < SHORT and not short:
            return False
        if word in self.keys and (KEY_AFTER.match(after) or REQUIRED.search(before) or
                                  KEY_BEFORE.search(before) and after[:1] in ")],"):
            return True
        if word in self.folders and FOLDER_BEFORE.search(before):
            return True
        if word in self.values:
            m = VALUE_BEFORE.search(before)
            if m and m[1] in self.values[word] or IN_A_LIST.search(before) or COMPARED_BEFORE.search(before) or COMPARED_AFTER.match(after):
                return True
        return word in self.commands and bool(ARGUMENT_BEFORE.search(before))


def in_the_repo(text, m, ours):
    """A path of the repo itself (some of its folders and files still have a Spanish name)."""
    start, end = m.start(), m.end()
    while start and re.match(r"[\w./-]", text[start - 1]):
        start -= 1
    while end < len(text) and re.match(r"[\w./-]", text[end]):
        end += 1
    path = text[start:end].strip("./")
    return "/" in path and path in ours


def plain_inside(text, table):
    """[(position, old name)] of the plain words that are names inside a longer text."""
    if WORD.fullmatch(text):
        return
    yield from ((m.start(), name) for m in DOTTED.finditer(text) if not A_FILE.search(m[0]) for name in table.inside(m[0]))
    yield from ((m.start(), m[1]) for m in IN_BACKTICKS.finditer(text) if m[1] in table.plain and len(m[1]) >= SHORT)
    yield from ((m.start(), m[1]) for m in KEY_INSIDE.finditer(text) if m[1] in table.keys and len(m[1]) >= SHORT)


def in_holes(text, table, ours):
    """What the code of an f"{…}" reads: `f"of {r['command']}"`."""
    for hole in HOLE.finditer(text):
        yield from ((hole.start(), m[1] or m[2]) for m in KEY_READ.finditer(hole[0]) if (m[1] or m[2]) in table.keys)
        yield from ((hole.start(), name) for m in re.finditer(r"'([^']*)'", hole[0]) for _, name in table.sure_in(m[1], ours))


def without_comment(text, mark="#"):
    """The same text with the comments blank, so that every position is still the same."""
    return re.sub(rf"(?m)(?:^|(?<=\s)){mark}[^\n]*", lambda m: " " * len(m[0]), text)


def documentation(text):
    """Where the texts that document a module, a class or a function start. If it is not Python of today, none: they count."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set()
    lines = re.split(r"(?<=\n)|(?<=\r)(?!\n)", text)               # as Python counts them: a lone carriage return ends a line too
    starts = [0, *itertools.accumulate(map(len, lines))]
    alone = [n.value for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)]
    return {starts[s.lineno - 1] + len(lines[s.lineno - 1].encode()[:s.col_offset].decode()) for s in alone}


def find(path, text, table, ours=frozenset()):
    """[(line, old name)] of a file."""
    extension = path.rsplit(".", 1)[-1].lower()
    out = []
    documents = documentation(text) if extension == "py" else ()
    if extension in LANGUAGE:
        language = LANGUAGE[extension]
        for m in COMMENT_AND_STRINGS[language].finditer(text):
            if m["skip"] is not None or m.start() in documents:
                continue
            name, value = next((k, v) for k, v in m.groupdict().items() if v is not None and k not in ("skip", "h"))
            at, before = m.start(name), text[max(0, m.start() - 300):m.start()]
            if language == "py" and OF_THE_CODE.search(before):
                continue
            if language != "json":
                value = HOLE.sub(lambda hole: " " * len(hole[0]), value)
            out += [(at + p, w) for p, w in table.sure_in(value, ours, language != "ts")]        # there, the ids of its texts
            if APP.match(path):
                continue
            if WORD.fullmatch(value) and table.by_place(value, before, text[m.end():m.end() + 20], language == "json"):
                out.append((at, value))
            elif POINTER.fullmatch(value):
                out += [(at, part) for part in table.inside(value)]
            out += [(at + p, w) for p, w in plain_inside(value, table)]
            out += [(at + p, w) for p, w in in_holes(m[name], table, ours)]
        if language == "ts":
            out += [(m.start(), m[1] or m[2]) for m in VARIABLE.finditer(without_comment(text, "//")) if (m[1] or m[2]) in table.sure]
        if extension == "rs":
            code = without_comment(text, "//")
            out += [(s.start("body") + f.start("name"), f["name"]) for s in STRUCT.finditer(code) for f in FIELD.finditer(s["body"])
                    if f["name"] in table.sure | table.keys and not re.search(r"\b(?:rename\s*=|skip\b|flatten\b)", f["marks"])]
    elif extension == "md":
        out += table.sure_in(text, ours)
        if not APP.match(path):
            out += plain_inside(text, table)
    elif extension == "css":
        out += table.sure_in(re.sub(r"(?s)/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), text), ours)
    else:
        # The variables and functions of a script are its own.
        own = {a or b for a, b in re.findall(r"(?m)(?:^|[\s;(])(\w+)=|^\s*(\w+)\(\)", text)} if extension == "sh" else ()
        out += [(p, w) for p, w in table.sure_in(without_comment(text), ours) if w not in own or w.startswith("TALOS_")]
    return sorted({(text.count("\n", 0, p) + 1, w) for p, w in out})


def read_allowed(text):
    """[[line, patterns of the path, names or *, reason, used]]"""
    rows = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            raise P.NoSePudoComprobar(f"{ALLOWED}:{n}: the format is «paths | names | reason»")
        rows.append([n, parts[0].split(), parts[1].split(), parts[2], set()])
    return rows


def check(folder, index):
    try:
        with open(TABLE, encoding="utf-8") as f:
            table = Table(json.load(f))
    except (OSError, ValueError, KeyError) as e:
        raise P.NoSePudoComprobar(f"cannot read the table of names ({type(e).__name__}: {e})") from e
    repo = P.raiz_del_repo(folder)
    files = [(path, obj) for mode, obj, path in P.entradas(repo, index) if mode != P.MODO_ENLACE_GIT]
    if not files:
        raise P.NoSePudoComprobar("git returned no files: there is nothing to check")
    contents = P.contenidos(repo, [obj for _, obj in files])
    ours = {path for path, _ in files}
    ours |= {"/".join(p.split("/")[i:j]) for p in ours for i in range(p.count("/") + 1) for j in range(i + 1, p.count("/") + 2)}
    allowed = read_allowed(next((contents[o].decode("utf-8") for p, o in files if p == ALLOWED), ""))
    found, looked = [], 0
    for path, obj in files:
        if path == ALLOWED or P.es_binario(contents[obj]):
            continue
        looked += 1
        for line, name in find(path, contents[obj].decode("utf-8"), table, ours):
            rows = [(r, glob) for r in allowed for glob in r[1] if fnmatch.fnmatchcase(path, glob) and ("*" in r[2] or name in r[2])]
            for r, glob in rows:
                r[4] |= {glob, "*" if "*" in r[2] else name}
            if not rows:
                found.append({"file": path, "line": line, "old": name, "new": sorted(table.new[name])})
    unused = [f"{ALLOWED}:{r[0]}: «{word}» is no longer needed there: remove it" for r in allowed for word in r[1] + r[2] if word not in r[4]]
    return {"files": looked, "found": found, "unused": unused, "exceptions": len(allowed),
            "code": 1 if found or unused else 0}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--index", action="store_true", help="look at what would go in the next commit instead of HEAD")
    p.add_argument("--json", action="store_true", help="output as JSON")
    p.add_argument("--repo", default=".", help="folder inside the repo (by default, the current one)")
    args = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        report = check(args.repo, args.index)
    except Exception as e:  # any failure is «not checked», never «clean»
        said = str(e) if isinstance(e, P.NoSePudoComprobar) else f"unexpected failure: {type(e).__name__}: {e}"
        if args.json:
            print(json.dumps({"code": 2, "error": said}, ensure_ascii=False))
        print(f"NOT CHECKED: {said}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return report["code"]
    for f in report["found"]:
        print(f"{f['file']}:{f['line']}: old name «{f['old']}»; now it is {' or '.join(f['new'])}")
    for line in report["unused"]:
        print(line)
    if report["code"]:
        print(f"{len(report['found'])} old name(s) and {len(report['unused'])} exception(s) to remove. If a name has to "
              f"stay, it goes in {ALLOWED} with its reason.")
    else:
        print(f"No old names: {report['files']} files checked, {report['exceptions']} exception(s).")
    return report["code"]


if __name__ == "__main__":
    sys.exit(main())
