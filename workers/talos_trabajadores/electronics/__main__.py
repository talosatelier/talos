"""`python -m talos_trabajadores.electronics`: `options` and `make` (contracts/electronics). One JSON line per thing said; exit code 0
done, 1 could not be done, 2 bad request, 128 + signal stopped.

The mechanics of an example are made with CadQuery, which takes long to load: only when one is opened."""

from __future__ import annotations

import json
import os
import shutil
import sys
import traceback
from pathlib import Path

from ..comun import demostracion as D
from . import RULES, VERSION, library, reading
from .reading import Text, fail

FOLDER = "electronics"
SAID = {k: Text(*v) for k, v in {                                   # those of `comun`, which only speak English
    "no_permission": ("The folder of the preview cannot be written.", "No se puede escribir en la carpeta de la vista previa."),
    "no_space": ("The disk is full.", "No queda sitio en el disco."),
    "internal": ("TALOS has failed. The detail is in the log.", "TALOS ha fallado. El detalle está en el registro."),
}.items()}


def what_there_is() -> dict:
    from . import examples
    return {"version": VERSION, "rules": RULES, "examples": examples.entries(),
            "parts": [{k: p[k] for k in ("id", "name", "maker", "kind")} for p in library.parts().values()]}


def _of_project(project: Path, ident: str) -> dict:
    folder, file = project / FOLDER, project / FOLDER / f"{ident}.json"
    if folder.exists() and project.resolve() not in folder.resolve().parents:
        raise fail("bad_folder", "The folder «electronics» is not a folder of this project: nothing is read from it.",
                   "«electronics» no es una carpeta de este proyecto: no se lee nada de ella.")
    if not file.is_file() or folder.resolve() not in file.resolve().parents:
        raise fail("no_design", f"The project has no design «{ident}».", f"El proyecto no tiene ningún diseño «{ident}».")
    try:
        with file.open("rb") as f:
            data = f.read(reading.MOST_BYTES + 1)
    except PermissionError:
        raise fail("no_permission", "The design cannot be read: TALOS has no permission.", "No se puede leer el diseño: TALOS no tiene permiso.") from None
    return reading.design(reading.parsed(data), library.parts(), ident)


def do(project: str, text: str, preview: str | None) -> dict:
    source, ident = reading.request(text)
    if not Path(project).is_dir():
        raise fail("bad_request", "The folder of the project is not there.", "La carpeta del proyecto no está.", asked=True)
    if not preview:
        raise fail("bad_request", "--preview is missing: the folder to leave it in.", "Falta --preview: la carpeta donde dejarlo.", asked=True)
    from . import examples, rules
    D.decir({"phase": "reading"})
    folder, mechanics = Path(preview), []
    if source == "example" and ident not in examples.ALL:
        raise fail("no_design", f"There is no example «{ident}».", f"No hay ningún ejemplo «{ident}».")
    design = examples.design(ident) if source == "example" else _of_project(Path(project), ident)
    parts = {p: library.parts()[p] for p in sorted({c["part"] for c in design["components"]})}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if source == "example":
            D.decir({"phase": "mechanics"})
            with D.sin_parar():                                     # in the middle of an import a stop would be swallowed
                import cadquery  # noqa: F401
            mechanics = examples.mechanics(ident, folder)
        D.decir({"phase": "checking"})
        check = rules.check(design, parts)
        D.decir({"phase": "saving"})
        models = {}
        for ident_, p in parts.items():
            if p["model"]:
                models[ident_] = f"{ident_}.glb"
                shutil.copyfile(library.HERE / p["model"], folder / models[ident_])
        opened = {"format": "talos-electronics-opened/1", "design": design, "parts": parts, "check": check, "mechanics": mechanics, "models": models}
        (folder / "design.json").write_text(json.dumps(opened, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    except OSError as e:
        raise D.Fallo(*_disk(e)) from None
    return {"id": "preview"}


def _disk(e: OSError) -> tuple[str, str]:
    import errno
    code = "no_space" if e.errno in (errno.ENOSPC, errno.EDQUOT) else "no_permission" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else None
    if code is None:
        raise e
    return code, SAID[code]["en"]


def _order(argv):
    a = D.Argumentos(prog="python -m talos_trabajadores.electronics", description="Opens the electronics of a robot and checks it.")
    orders = a.add_subparsers(dest="order", required=True, parser_class=D.Argumentos)
    orders.add_parser("options", help="examples and parts there are")
    h = orders.add_parser("make", help="opens a design, and leaves in a folder all that is needed to draw it")
    h.add_argument("--project", required=True)
    h.add_argument("--request", required=True)
    h.add_argument("--preview")
    x = a.parse_args(argv)
    D.decir({"electronics": what_there_is()} if x.order == "options" else {"done": do(x.project, x.request, x.preview)})


def main(argv=None) -> int:
    code = 0

    def attend():
        nonlocal code
        try:
            _order(argv)
        except D.Fallo as e:
            text = getattr(e, "text", None) or SAID.get(e.codigo)
            line = {"code": e.codigo, "text": text["en"] if text else e.texto}
            D.decir({"failure": {**line, "texts": text} if text else line})
            code = e.salida
        except Exception:  # noqa: BLE001 — ours: the trace to the log, and to whoever called, its line
            traceback.print_exc()
            D.decir({"failure": {"code": "internal", "text": SAID["internal"]["en"], "texts": SAID["internal"]}})
            code = 1
    return D.correr("electronics", attend) or code


if __name__ == "__main__":
    # The CAD libraries write on output 1: the JSON lines go through a copy of it, and the rest to the one of errors
    sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.exit(main())
