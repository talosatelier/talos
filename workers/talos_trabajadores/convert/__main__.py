"""Makes a copy of a project made with TALOS 0.1.0-beta or earlier with today's names. `talos convert` runs this.

    python -m talos_trabajadores.convert PROJECT NEW_FOLDER [--check] [--json] [--undo]

It reads PROJECT and never writes in it. Everything goes to NEW_FOLDER, which must not exist: it appears whole or not at all. In plain words,
it says before starting and again at the end what does not go over: receipts, sign-offs and the state folder. `--check` says it and writes
nothing. `--undo` goes back to the names of before, for whoever stays with a TALOS from then; `talos convert` does not offer it.

With `--json`, a single line when it ends (`talos-convert/1`):

    {"format", "done", "code", "text", "project", "new_folder", "converted", "copied", "receipts", "sign_offs",
     "left_out": [{"code", "path", "text"}], "warnings": [the same; `loads` and `names_old`, also "new_path"], "problems": [the same]}

`code` is null when all is well: with `--check`, `done` is false all the same. Exit codes: 0 done (or it can be done), 2 it cannot, and why,
3 badly called or a failure, and the signal itself if it is stopped. Never 1: that is Python not finding this program."""

from __future__ import annotations

import argparse
import errno
import json
import os
import re
import shlex
import shutil
import signal
import sys
import tempfile
import traceback
from pathlib import Path

from ..comun.demostracion import quitar
from .project import GATE, RECEIPTS, SCHEMA_OF, Names, Project, formats_at_root, is_project

FORMAT = "talos-convert/1"
MARK = "talos-convert"
LEFTOVER = re.compile(rf"\.{MARK}-(\d+)-[a-z0-9_]{{8}}")
SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
FAILED = ("incorrect_usage", "disk", "not_whole", "stopped", "internal")         # the others are a «it cannot be done»: 2, and not 3
# What could move the terminal, paint it, start a line or show a text in another order.
DISTURBS = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")


class Cannot(Exception):
    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code, self.text = code, text


class Stopped(BaseException):
    def __init__(self, number: int):
        super().__init__(number)
        self.number = number


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise Cannot("incorrect_usage", f"The request cannot be understood: {shown(message)}.")


def no_more_stops():
    for s in SIGNALS:
        signal.signal(s, signal.SIG_IGN)


def _stop(number, _frame):
    no_more_stops()                                                 # a second one does not cut the cleaning
    raise Stopped(number)


def out(text: str, to=None):
    """If whoever was reading has gone, the work goes on and ends with its code."""
    to = to or sys.stdout
    try:
        to.write(text + "\n")
        to.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), to.fileno())


def plain(text: str) -> str:
    return "\n".join(DISTURBS.sub(" ", x) for x in text.split("\n"))


def shown(name) -> str:
    """A name inside a sentence, always on its line: what came after a line break of its own would look like something TALOS says."""
    return DISTURBS.sub(" ", str(name))


def one_line(x: dict) -> str:
    return DISTURBS.sub(lambda m: f"\\u{ord(m[0]):04x}", json.dumps(x, ensure_ascii=False))


# ---- whether it can be done ------------------------------------------------------------------------------------------

def look(project: Path, new_folder: Path, names: Names):
    """Why it cannot be converted, seen from outside: before reading the whole project."""
    it, there = shown(project), shown(new_folder)
    if not project.is_dir():
        raise Cannot("not_a_folder", f"{it} does not exist or is not a folder.")
    if is_project(project, Names(not names.undo)):
        text = f"{it} already has the names of {names.of('today', 'before')}: there is nothing to convert."
        if old := [n for n, f in formats_at_root(project, names.of("formato", "format")).items() if names.spanish_format(f)]:
            text += (f" But {shown(', '.join(old))} {'is' if len(old) == 1 else 'are'} from {names.of('before', 'now')}: put "
                     f"{'it' if len(old) == 1 else 'them'} in a folder of {'its' if len(old) == 1 else 'their'} own and convert that folder.")
        raise Cannot("already_new", text)
    known = {*SCHEMA_OF, *RECEIPTS, *GATE}
    if not is_project(project, names) and \
            not known & {names.spanish_format(f) for f in formats_at_root(project, names.of("formato", "format")).values()}:
        raise Cannot("not_a_project", f"{it} does not look like a TALOS project of {names.of('before', 'now')}: it has neither an assembly, "
                                      f"nor {names.of('PROYECTO.md with etapas/', 'PROJECT.md with stages/')}, nor any other file of TALOS at its root.")
    if os.path.lexists(new_folder):
        raise Cannot("folder_exists", f"{there} already exists: give a new one.")
    if not new_folder.parent.is_dir():
        raise Cannot("not_a_folder", f"{shown(new_folder.parent)}, where the copy would go, does not exist or is not a folder.")
    source, target = project.resolve(), new_folder.parent.resolve() / new_folder.name
    if source in target.parents or target in source.parents:
        raise Cannot("folder_inside", "The new folder cannot be inside the project, nor the other way round.")


def understood(p: Project) -> Cannot | None:
    if not p.problems:
        return None
    n = len(p.problems)
    some = "\n".join(f"  {shown(x['path'])}: {shown(x['text'])}" if x["path"] else f"  {shown(x['text'])}" for x in p.problems)
    return Cannot("not_understood", f"{'1 thing is' if n == 1 else f'{n} things are'} not understood, and nothing has been written:\n{some}")


def leftovers(where: Path, project: Path) -> list:
    """What conversions that were killed left in `where`. It is only told: `where` is a folder of the person, and there nothing is deleted
    because of its name. A conversion in another container looks dead from here."""
    try:
        with os.scandir(where) as there:
            names = sorted(x.name for x in there if x.is_dir(follow_symlinks=False))
    except OSError:
        return []
    return [where / n for n in names if (m := LEFTOVER.fullmatch(n)) and where / n != project and not os.path.exists(f"/proc/{m[1]}")]


def one_on_this_disk(p: Project, hidden: Path) -> list:
    """[(name, another one)] of the project that only differ in capitals and that in `hidden`, still empty, are one."""
    out = []
    for a, b, new_a, new_b in p.only_capitals():
        here = Path(tempfile.mkdtemp(dir=hidden))                   # each in its own: a disk may remember the names it has just been asked for
        (here / new_a).touch()
        if os.path.lexists(here / new_b):
            out.append((a, b))
        (here / new_a).unlink()
        here.rmdir()
    return sorted(out)


def write(p: Project, new_folder: Path):
    where = new_folder.parent
    needed, free = p.bytes_to_write(), shutil.disk_usage(where).free
    if needed > free:
        raise Cannot("no_space", f"There is no room for the copy in {shown(where)}: it takes {needed / 1e6:.0f} MB and {free / 1e6:.0f} are free.")
    for x in leftovers(where.resolve(), p.source):
        p.warn("leftover", str(x), "left by a conversion that was killed: nothing uses it, and it can be deleted")
    hidden = Path(tempfile.mkdtemp(prefix=f".{MARK}-{os.getpid()}-", dir=where))
    try:
        if same := one_on_this_disk(p, hidden):
            for name in dict.fromkeys(name for names in same for name in names):
                p.problem("same_name", name, "on that disk it would be one with another name that only differs in capital letters")
            more = f", and {len(same) - 6} more" if len(same) > 6 else ""
            raise Cannot("same_name", f"The disk of {shown(where)} does not tell capital letters apart, and there these would be one: "
                                      f"{shown(', '.join(f'{a} and {b}' for a, b in same[:6]))}{more}. Leave the copy on another disk, or change one of the names.")
        p.write(hidden)
        if wrong := p.wrong(hidden):
            more = f" and {len(wrong) - 6} more" if len(wrong) > 6 else ""
            raise Cannot("not_whole", f"The copy is not the same as the project: {shown(', '.join(wrong[:6]))}{more}. Something has changed while it was "
                                      "being made. Nothing has been left half done: try again.")
        os.chmod(hidden, p.source.stat().st_mode & 0o777 | 0o700)
        no_more_stops()                                             # from here, a change of name: it is done
        if os.path.lexists(new_folder):
            raise Cannot("folder_exists", f"{shown(new_folder)} has just appeared: give a new one.")
        os.rename(hidden, new_folder)
    except BaseException:
        no_more_stops()
        quitar(hidden)
        raise


# ---- what is said ----------------------------------------------------------------------------------------------------

def not_going_over(p: Project) -> str:
    n, s = len(p.receipts), len(p.unsigned)
    return ("What does not go over, and has to be done again:\n"
            f"  - Receipts ({n}): they carry the fingerprints of the files of before. The checks are run again.\n"
            f"  - Sign-offs ({s}): they no longer count. The person looks and signs again.\n"
            "  - The state folder, with its jobs: it is not converted, a new one is started.")


def report(p: Project) -> str:
    said = []

    def section(title: str, rows: list):
        if rows:
            said.extend(["", f"{title} ({len(rows)}):", *(f"  {shown(r)}" for r in rows)])
    repeat = p.to_repeat()
    section("Checks to run again, in this order and from the new folder", [f"{rel}: {how}" for rel, how in repeat])
    n, folders = p.put_aside()
    if n:
        said.append(f"  {n} more {'is' if n == 1 else 'are'} in {shown(', '.join(folders))}: old ones, put aside?")
    section("Sign-offs that no longer count", p.unsigned)
    section("Neither converted nor copied", [f"{x['path']}: {x['text']}" for x in p.left_out])
    section("To look at", [f"{x['path']}: {x['text']}" for x in p.warnings])
    return "\n".join(said)


def answer(p: Project | None, project, new_folder, done: bool, why: Cannot | None) -> dict:
    return {"format": FORMAT, "done": done, "code": why and why.code, "text": why and why.text,
            "project": project and str(project), "new_folder": new_folder and str(new_folder),
            "converted": len(p.converted) if p else 0, "copied": len(p.new) - len(p.converted) if p else 0,
            "receipts": len(p.receipts) if p else 0, "sign_offs": len(p.unsigned) if p else 0,
            "left_out": p.left_out if p else [], "warnings": p.warnings if p else [], "problems": p.problems if p else []}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    as_json, p, project, new_folder, done, why, number = "--json" in argv, None, None, None, False, None, None
    for s in SIGNALS:
        if signal.getsignal(s) != signal.SIG_IGN:                   # with `nohup`, it stays ignored
            signal.signal(s, _stop)
    try:
        a = Arguments(prog="talos convert", description="Makes a copy of a project made with TALOS 0.1.0-beta or earlier with today's names.")
        a.add_argument("project")
        a.add_argument("new_folder")
        a.add_argument("--check", action="store_true", help="say what would be done and write nothing")
        a.add_argument("--json", action="store_true", help="a single JSON line, when it ends")
        a.add_argument("--undo", action="store_true", help="from today's names to those of before")
        x = a.parse_args(argv)
        project, new_folder = Path(os.path.abspath(x.project)), Path(os.path.abspath(x.new_folder))
        names = Names(x.undo)
        look(project, new_folder, names)
        p = Project(project.resolve(), names)
        p.read()
        why = understood(p)
        if why is None:
            if not as_json and not x.check:
                out(plain(f"A copy of {shown(project)} is made in {shown(new_folder)}, with the names of {names.of('today', 'before')}. Yours is not touched.\n"
                          f"{not_going_over(p)}\n"))
            if not x.check:
                write(p, new_folder)
                done = True
    except Cannot as e:
        why = e
    except OSError as e:
        full = e.errno in (errno.ENOSPC, errno.EDQUOT)
        where = f" ({shown(os.fsdecode(e.filename))})" if e.filename is not None else ""
        why = Cannot("no_space", "There is no room left on the disk: nothing has been left half done.") if full else \
            Cannot("disk", f"It cannot be read or written: {e.strerror or e}{where}. Nothing has been left half done.")
    except Stopped as e:
        why, number = Cannot("stopped", "Stopped: nothing has been left half done."), e.number
    except Exception:  # noqa: BLE001 — a fault of ours: the trace to the log, and its line to whoever called
        traceback.print_exc()
        why = Cannot("internal", "TALOS failed while converting: nothing has been left half done. The details are above.")
    if as_json:
        out(one_line(answer(p, project, new_folder, done, why)))
    elif why is not None:
        out(plain(f"Not converted. {why.text}"), sys.stderr)
    else:
        first = f"Done: {shown(new_folder)}" if done else "It can be converted. Nothing has been written."
        out(plain(f"{first}\n{len(p.converted)} files converted, {len(p.new) - len(p.converted)} copied as they are.\n"
                  f"{not_going_over(p)}\n{report(p)}".rstrip("\n")))
    if number is not None:                                          # it dies of that signal: in a shell, the loop it was in stops too
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)
    return 0 if why is None else 3 if why.code in FAILED else 2


if __name__ == "__main__":
    for f in (sys.stdout, sys.stderr):
        f.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
