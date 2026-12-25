"""Leaves a plan in the project: `<project>/machining/<id>/`, whole and in one go, or nothing.

A plan made again takes the place of the one before if it is of the same part, material and controller. If the person has touched
something in that one, it is set aside with another name: what somebody wrote on a G-code is never lost. What is not ours, or is of
another part, is never written over."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import stat
import unicodedata
from pathlib import Path, PurePosixPath

from ..comun import demostracion as D
from . import sheet
from .part import fail

FOLDER, NAME, FORMAT = "machining", "machining.json", "talos-machining-files/1"
MARK = "talos-machining"
TURN_S = 20.0
PRINTED = ("sheet.en.pdf", "sheet.es.pdf")                          # the app makes them afterwards, from the sheets…
PRINTS = "printed.json"                                            # …and says here how each one was: {"sheet.es.pdf": sha256}
LONGEST = 48                                                        # of the 64 an id may have: room for «-12» and «_3»


def save(plan: dict, files: dict, project) -> dict:
    """Puts the id, the date and the sheets, and leaves the folder. {"id", "set_aside": name the one before has now, or None}"""
    project = Path(project).resolve()
    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != name or name in (NAME, "plan.json"):
            raise ValueError(f"not a file of a plan: {name}")
    who = _who(plan)
    made = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with D.nueva(project, FOLDER, MARK) as (everything, hidden):
        for name, data in files.items():
            _write(hidden / name, data)
        with D.turno(everything, TURN_S, "Another plan of this project is being saved and does not end: try again."):
            ident = _free(everything, _base(plan), who)
            whole = {**plan, "id": ident, "made_at": made}
            _write(hidden / "plan.json", _text(whole))
            for lang in ("en", "es"):
                _write(hidden / f"sheet.{lang}.html", sheet.html(whole, lang, files.get("part.stl")).encode("utf-8"))
            _sign(hidden, {"format": FORMAT, "id": ident, "made_at": made, "of": who})
            D.ya_no_se_para()                                       # from here on only names change
            aside = _put(hidden, everything / ident)
    return {"id": ident, "set_aside": aside}


def _put(hidden: Path, place: Path) -> str | None:
    """`hidden` becomes `place`. The name that what was there has now, or None if it was as we left it: then it goes. It is looked at again
    once it is out of the way, because a person may save something in between."""
    if not os.path.lexists(place):
        os.rename(hidden, place)
        return None
    if untouched(place) and D.cambiar(hidden, place):
        if untouched(hidden):
            return None                                             # `nueva` throws it away
        n = 1
        while os.path.lexists(aside := place.with_name(f"{place.name}_{n}")):
            n += 1
        os.rename(hidden, aside)
        return aside.name
    aside = D.apartar(hidden, place)
    if untouched(place.with_name(aside)):
        D.quitar(place.with_name(aside))
        return None
    return aside


def _who(plan: dict) -> dict:
    """What makes two plans the same one made again."""
    ref = plan["request"]["part"]
    return {"part": {k: ref.get(k) for k in ("source", "assembly", "id", "params", "thickness_mm")}, "material": plan["material"]["id"],
            "controller": plan["request"]["machine"]["controller"]}


def _base(plan: dict) -> str:
    ident = plan["request"]["part"]["id"]
    if plan["request"]["part"]["source"] == "imported":
        ident = PurePosixPath(ident).stem
    plain = unicodedata.normalize("NFKD", ident).encode("ascii", "ignore").decode().lower()
    material = plan["material"]["id"]
    return (re.sub(r"[^a-z0-9_]+", "-", plain).strip("-_")[:LONGEST - 1 - len(material)].rstrip("-_") or "part") + f"-{material}"


def _free(everything: Path, base: str, who: dict) -> str:
    """The first name that is free or is of this same plan."""
    n = 1
    while True:
        ident = base if n == 1 else f"{base}-{n}"
        place = everything / ident
        if not os.path.lexists(place) or _said(place).get("of") == who:
            return ident
        n += 1


def _said(folder: Path) -> dict:
    """Its machining.json, or nothing if it is not there or is not understood."""
    try:
        if folder.is_symlink() or (folder / NAME).is_symlink():
            return {}
        x = json.loads((folder / NAME).read_bytes())
        return x if isinstance(x, dict) and x.get("format") == FORMAT else {}
    except (OSError, ValueError, RecursionError):
        return {}


def untouched(folder: Path) -> bool:
    """Whether what is in it is what `save` left, byte by byte, and nothing else but the sheets as the app printed them."""
    x = _said(folder)
    try:
        signed = x.pop("fingerprint")
        return signed == hashlib.sha256(_text(x)).hexdigest() and x["files"] == _files(folder) and _as_printed(folder)
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        return False


def _as_printed(folder: Path) -> bool:
    """A PDF that is not the one the app made has something of the person in it: a measure, a signature."""
    there = [f for f in PRINTED if (folder / f).exists()]
    made = json.loads((folder / PRINTS).read_bytes()) if there else {}
    return all(made[f] == hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in there)


def _sign(folder: Path, x: dict):
    x = {**x, "files": _files(folder)}
    _write(folder / NAME, _text({**x, "fingerprint": hashlib.sha256(_text(x)).hexdigest()}))


def _files(folder: Path) -> list:
    def unread(e):
        raise e
    out = []
    for where, folders, names in os.walk(folder, onerror=unread):
        for f in (Path(where, n) for n in (*names, *folders)):
            mode, name = f.lstat().st_mode, f.relative_to(folder).as_posix()
            if stat.S_ISREG(mode):
                if name not in (NAME, PRINTS, *PRINTED):
                    data = f.read_bytes()
                    out.append({"file": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            elif not stat.S_ISDIR(mode) or not any(f.iterdir()):    # a link or an empty folder: we leave none
                out.append({"file": name})
    return sorted(out, key=lambda f: f["file"])


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _text(x: dict) -> bytes:
    return (json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")


def preview(inspected: dict, solid: bytes, folder) -> dict:
    """What is seen of a part before asking for anything, in a folder of the app outside the project."""
    folder = Path(folder)
    try:
        _write(folder / "part.stl", solid)
        _write(folder / "inspect.json", _text(inspected))
    except OSError:
        raise fail("no_permission", "The folder of the preview cannot be written.",
                   "No se puede escribir en la carpeta de la vista previa.") from None
    return {"id": "preview"}
