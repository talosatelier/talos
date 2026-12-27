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
from . import RULES, VERSION, WITH_RULES, library, reading
from .reading import Text, fail

FOLDER, PARTS = "electronics", "electronics/parts"
SAID = {k: Text(*v) for k, v in {                                   # those of `comun`, which only speak English
    "no_permission": ("The folder of the preview cannot be written.", "No se puede escribir en la carpeta de la vista previa."),
    "no_space": ("The disk is full.", "No queda sitio en el disco."),
    "bad_folder": ("The folder of the preview is not a folder.", "La carpeta de la vista previa no es una carpeta."),
    "internal": ("TALOS has failed. The detail is in the log.", "TALOS ha fallado. El detalle está en el registro."),
}.items()}
FAILED = Text("The check itself has failed on this design: nothing has been checked, neither its voltages, nor its currents, nor its wires. That nothing else is said here does not mean that it is right: do not build it or connect it "
              "trusting this screen. It is a fault of TALOS: report it, with the file of the design. The detail is in the log.",
              "La propia comprobación ha fallado con este diseño: no se ha comprobado nada, ni sus voltajes, ni sus corrientes, ni sus hilos. Que aquí no salga nada más no quiere decir que esté bien: no lo montes ni lo conectes "
              "fiándote de esta pantalla. Es un fallo de TALOS: cuéntalo, y manda el fichero del diseño. El detalle está en el registro.")


def what_there_is() -> dict:
    from . import examples
    return {"version": VERSION, "rules": RULES if WITH_RULES else 0, "examples": examples.entries(),
            "parts": [{k: p[k] for k in ("id", "name", "maker", "kind")} for p in library.parts().values()]}


def _written(project: Path, name: str, ident: str, most: int) -> bytes | None:
    """What there is in a file of this folder of the project, up to a byte over `most`, or None if it is not there. A link takes it nowhere else."""
    folder = project / name
    file = folder / f"{ident}.json"
    try:
        if folder.exists() and project.resolve() not in folder.resolve().parents:
            raise fail("bad_folder", f"The folder «{name}» is not a folder of this project: nothing is read from it.",
                       f"«{name}» no es una carpeta de este proyecto: no se lee nada de ella.")
        if not file.is_file() or folder.resolve() not in file.resolve().parents:
            return None
        with file.open("rb") as f:
            return f.read(most + 1)
    except PermissionError:
        raise fail("no_permission", f"«{name}/{ident}.json» cannot be read: TALOS has no permission.",
                   f"No se puede leer «{name}/{ident}.json»: TALOS no tiene permiso.") from None


def _of_project(project: Path, ident: str) -> tuple[dict, dict]:
    """(a design of the project, the parts it names, by their id): those of the library and those written beside it."""
    data = _written(project, FOLDER, ident, reading.MOST_BYTES)
    if data is None:
        raise fail("no_design", f"The project has no design «{ident}».", f"El proyecto no tiene ningún diseño «{ident}».")
    found, taken = {}, 0

    def find(part: str) -> dict | None:
        nonlocal taken
        if part not in found:
            written, ours = _written(project, PARTS, part, reading.MOST_PART_BYTES), library.parts().get(part)
            if written is not None and ours is not None:
                raise fail("part_twice", f"The part «{part}» is already in the library of TALOS: give another id to the one of the project.",
                           f"La pieza «{part}» ya está en la biblioteca de TALOS: ponle otro id a la del proyecto.")
            taken += len(written or b"")
            if taken > reading.MOST_BYTES:
                raise fail("too_big", "The parts of the project that this design names are over 16 MB.",
                           "Las piezas del proyecto que nombra este diseño pasan de 16 MB.")
            found[part] = ours if written is None else reading.part(reading.parsed(written, part), part)
        return found[part]
    design = reading.design(reading.parsed(data), find, ident)
    return design, dict(sorted(found.items()))


def _wires(design: dict) -> dict:
    """The length, the bend and the resistance of each wire: figures of its drawing."""
    from . import harness
    wires = {}
    for w in design["wires"]:
        try:
            wires[w["id"]] = harness.measure(w)
        except Exception:  # noqa: BLE001 — with the rules, it may be this that made them fall: of that wire nothing is worked out
            continue
    return wires


def _unchecked(design: dict) -> dict:
    """With the rules off: that none has looked at it, in the only field that says it, and what is worked out of its wires."""
    return {"format": "talos-electronics-check/1", "rules": 0, "findings": [], "checked": [], "not_checked": [], "wires": _wires(design)}


def _checked(design: dict, parts: dict) -> dict:
    """What the rules say. If they fall, the design is opened all the same, since what draws it does not need them, and what is said of it is that nothing has been checked: with no
    rule in `checked`, for nobody to read that they found nothing."""
    from . import rules
    try:
        return rules.check(design, parts)
    except (OSError, D.Fallo):                                      # of the disk, or said already: it is not of the rules
        raise
    except Exception:  # noqa: BLE001 — ours: the trace to the log
        traceback.print_exc()
    return {"format": "talos-electronics-check/1", "rules": RULES, "findings": [{"code": "rules_failed", "level": "error", "text": FAILED, "at": []}], "checked": [],
            "not_checked": rules.NOT_CHECKED, "wires": _wires(design)}


def do(project: str, text: str, preview: str | None) -> dict:
    source, ident = reading.request(text)
    if not Path(project).is_dir():
        raise fail("bad_request", "The folder of the project is not there.", "La carpeta del proyecto no está.", asked=True)
    if not preview:
        raise fail("bad_request", "--preview is missing: the folder to leave it in.", "Falta --preview: la carpeta donde dejarlo.", asked=True)
    from . import examples
    D.decir({"phase": "reading"})
    folder, mechanics = Path(preview), []
    if source == "example" and ident not in examples.ALL:
        raise fail("no_design", f"There is no example «{ident}».", f"No hay ningún ejemplo «{ident}».")
    if source == "example":
        design = examples.design(ident)
        parts = {p: library.parts()[p] for p in sorted({c["part"] for c in design["components"]})}
    else:
        design, parts = _of_project(Path(project), ident)
    if not WITH_RULES:                                              # with them, it is opened, and they say it
        with D.sin_parar():
            import numpy  # noqa: F401
        reading.agrees(design, parts)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if source == "example":
            D.decir({"phase": "mechanics"})
            with D.sin_parar():                                     # in the middle of an import a stop would be swallowed
                import cadquery  # noqa: F401
            mechanics = examples.mechanics(ident, folder)
        if WITH_RULES:
            D.decir({"phase": "checking"})
        with D.sin_parar():                                         # the same with what measures the wires
            import numpy  # noqa: F401
        check = _checked(design, parts) if WITH_RULES else _unchecked(design)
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
    code = "no_space" if e.errno in (errno.ENOSPC, errno.EDQUOT) else "no_permission" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else \
        "bad_folder" if e.errno in (errno.EEXIST, errno.ENOTDIR) else None
    if code is None:
        raise e
    return code, SAID[code]["en"]


def _order(argv):
    a = D.Argumentos(prog="python -m talos_trabajadores.electronics", description="Opens the electronics of a robot, to draw it.")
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
