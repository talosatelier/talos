"""`python -m talos_trabajadores.machining`: `options`, `make` and `import` (contracts/machining). One JSON line per thing said;
exit code 0 done, 1 could not be done, 2 bad request, 128 + signal stopped.

The request is looked at by hand and whole before anything is done: it comes from another process, and a number out of its place ends
up in what a machine executes. What takes long to load (CadQuery) is loaded only for `make` and `import`."""

from __future__ import annotations

import faulthandler
import json
import os
import re
import signal
import sys
import traceback
from pathlib import Path

from ..comun import demostracion as D
from . import VERSION, memory
from . import model as M

DATA = Path(__file__).with_name("data")
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
SHA256 = re.compile(r"[0-9a-f]{64}")
SAID = {k: M.Text(*v) for k, v in {                                 # those of `comun`, which only speak English
    "no_permission": ("The folder of the project cannot be written.", "No se puede escribir en la carpeta del proyecto."),
    "no_space": ("The disk is full.", "No queda sitio en el disco."),
    "bad_folder": ("The folder «machining» is not a folder of this project: nothing is written in it.",
                     "«machining» no es una carpeta de este proyecto: no se escribe en ella."),
    "busy": ("Another plan of this project is being saved and does not end: try again.",
                "Otro plan de este proyecto se está guardando y no acaba: prueba otra vez."),
    "no_memory": ("This part needs more memory than TALOS uses, and it has stopped: nothing has been saved. It is usually the curved "
                  "faces, which are worked out as thousands of small triangles: simplify them in your CAD program, or leave out those you "
                  "do not need, and try again.",
                  "Esta pieza pide más memoria de la que TALOS usa, y se ha parado: no se ha guardado nada. Suelen ser las caras curvas, "
                  "que se calculan como miles de triángulos pequeños: simplifícalas en tu programa de CAD, o quita las que no necesites, "
                  "y prueba otra vez."),
    # What it prints is not seen from the app: it says what whoever reads it can do.
    "internal": ("Something has broken inside TALOS: the fault is ours, not yours. Your project is as it was. Try again; if it happens "
                 "again, tell us at github.com/talosatelier/talos/issues which part it was and what you had chosen.",
                 "Se ha roto algo dentro de TALOS: el fallo es nuestro, no tuyo. Tu proyecto está como estaba. Prueba otra vez; si vuelve a "
                 "pasar, cuéntanos en github.com/talosatelier/talos/issues qué pieza era y qué habías elegido."),
}.items()}


def _bad(en: str, es: str) -> D.PeticionMala:
    e = D.PeticionMala("bad_request", en)
    e.text = M.Text(en, es)
    return e


# ---------------------------------------------------------------------------------------------------- what is asked for
def _wrong(at: str, en: str, es: str) -> D.PeticionMala:
    return _bad(f"The request is wrong in «{at}»: {en}.", f"La petición está mal en «{at}»: {es}.")


def _number(low=-1e6, high=1e6, above=False, whole=False):
    def read(x, at):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or (whole and x % 1):
            raise _wrong(at, "a whole number is needed" if whole else "a number is needed",
                         "hace falta un número entero" if whole else "hace falta un número")
        if x > high or x < low or (above and x <= low):
            raise _wrong(at, f"it has to be {'over' if above else 'at least'} {low:g} and at most {high:g}",
                         f"tiene que ser {'más de' if above else 'como poco'} {low:g} y como mucho {high:g}")
        return int(x) if whole else float(x)
    return read


def _one_of(*known):
    def read(x, at):
        if not isinstance(x, str) or x not in known:
            raise _wrong(at, "it has to be one of " + ", ".join(known), "tiene que ser uno de " + ", ".join(known))
        return x
    return read


def _words(longest=200, pattern=None, empty=False):
    def read(x, at):
        if not isinstance(x, str) or len(x) > longest or (not x and not empty) or any(ord(c) < 32 or 0xD800 <= ord(c) < 0xE000 for c in x):
            raise _wrong(at, f"a text of up to {longest} characters is needed", f"hace falta un texto de hasta {longest} caracteres")
        if pattern and not pattern.fullmatch(x):
            raise _wrong(at, "only small letters, numbers, - and _", "solo minúsculas, números, - y _")
        return x
    return read


def _yes_no(x, at):
    if not isinstance(x, bool):
        raise _wrong(at, "it has to be true or false", "tiene que ser true o false")
    return x


def _maybe(read):
    return lambda x, at: None if x is None else read(x, at)


def _list(read, least=0, most=100):
    def all_of(x, at):
        if not isinstance(x, list) or not least <= len(x) <= most:
            raise _wrong(at, f"a list of {least} to {most} is needed", f"hace falta una lista de {least} a {most}")
        return [read(v, f"{at}[{i}]") for i, v in enumerate(x)]
    return all_of


def _by_name(name, read, most=1000):
    def all_of(x, at):
        if not isinstance(x, dict) or len(x) > most:
            raise _wrong(at, "an object is needed", "hace falta un objeto")
        return {name(k, at): read(v, f"{at}.{k}") for k, v in x.items()}
    return all_of


def _object(make, needed, **known):
    def read(x, at):
        if not isinstance(x, dict):
            raise _wrong(at or "request", "an object is needed", "hace falta un objeto")
        inside = f"{at}." if at else ""
        for k in x:
            if k not in known:
                raise _wrong(f"{inside}{k[:60]}", "that field does not exist", "ese campo no existe")
        for k in needed:
            if k not in x:
                raise _wrong(f"{inside}{k}", "it is missing", "falta")
        return make(**{k: known[k](v, f"{inside}{k}") for k, v in x.items()})
    return read


_LENGTH, _SIZE = _number(0, 10_000, above=True), _number(0, 10_000)
_VEC = _list(_LENGTH, 3, 3)
_MONEY = _number(0, 1e6)
_FAST = _number(0, 200_000, above=True)


def _thread(x, at):
    from .post import pitches
    return _one_of(*pitches())(x, at)


_part = _object(
    M.PartRef, ("source", "id"), source=_one_of("assembly", "library", "imported"), assembly=_maybe(_words(255)), id=_words(200),
    params=_by_name(_words(100), _number(), 100), thickness_mm=_maybe(_number(0, 1000, above=True)),
    sha256=_maybe(_words(64, SHA256)))
_machine = _object(
    M.Machine, ("controller",), controller=_one_of(*M.CONTROLLERS), kind=_one_of("router", "mill"), travel_mm=_VEC,
    rpm_min=_number(0, 500_000), rpm_max=_number(0, 500_000, above=True), feed_max_mm_min=_FAST, plunge_max_mm_min=_FAST,
    rapid_mm_min=_FAST, spindle_w=_number(0, 200_000), rigidity=_one_of("low", "medium", "high"),
    atc=_yes_no, homing=_yes_no, probe=_yes_no, coolant=_list(_one_of("air", "mist", "flood", "vacuum"), 0, 4), spinup_s=_number(1, 60),
    rigid_tapping=_yes_no, name=_words(200, empty=True))
_tool = _object(
    M.Tool, ("id", "number", "kind", "d_mm"), id=_words(64, ID), number=_number(1, 999, whole=True), kind=_one_of(*M.TOOL_KINDS),
    d_mm=_number(0, 500, above=True), flutes=_number(1, 12, whole=True), flute_length_mm=_number(0, 1000), stickout_mm=_number(0, 1000),
    shank_d_mm=_number(0, 500), holder_d_mm=_number(0, 500), material=_one_of("carbide", "hss", "hss_e"),
    coating=_one_of("none", "dlc", "zrn", "tin", "tialn"), tip_angle_deg=_maybe(_number(0, 180, above=True)),
    corner_radius_mm=_number(0, 250), thread=_maybe(_thread))
_stock = _object(M.Stock, (), auto=_yes_no, size_mm=_maybe(_VEC), allowance_side_mm=_number(0, 500), allowance_top_mm=_number(0, 500))
_request = _object(
    M.Request, ("part", "material", "machine", "tools"), part=_part, material=_one_of(*M.MATERIALS), machine=_machine,
    tools=_list(_tool, 1, 100), stock=_stock, holding=_one_of("vise", "clamps", "fixture_plate", "vacuum", "tabs"),
    mode=_one_of("fast", "final"), tool_change=_one_of("auto", "split", "m6"),
    annotations=_by_name(_words(64, ID), _object(dict, (), thread=_thread, fit=_words(40), plain=_yes_no)),
    overrides=_by_name(_words(64, ID), _by_name(_words(64), _number(), 50)),
    cost=_object(dict, (), machine_eur_h=_MONEY, material_eur_kg=_MONEY, tool_eur=_by_name(_words(64), _MONEY)))


def request(text: str):
    """("inspect", PartRef) or ("plan", Request), out of what comes in `--request`. PeticionMala, saying where, if it is not one."""
    try:
        x = json.loads(text)
    except (ValueError, RecursionError):
        raise _bad("The request is not JSON.", "La petición no es JSON.") from None
    if not isinstance(x, dict) or x.get("do") not in ("inspect", "plan"):
        raise _wrong("do", "it has to be inspect or plan", "tiene que ser inspect o plan")
    do, x = x["do"], {k: v for k, v in x.items() if k != "do"}
    if do == "inspect":
        part = _object(lambda part: part, ("part",), part=_part)(x, "")
        _one_part(part)
        return do, part
    r = _request(x, "")
    _one_part(r.part)
    if r.machine.rpm_min > r.machine.rpm_max:
        raise _wrong("machine.rpm_min", "it is over the top speed", "es más que el giro máximo")
    for what, key in (("id", "id"), ("number", "number")):
        seen = set()
        for i, t in enumerate(r.tools):
            if getattr(t, key) in seen:
                raise _wrong(f"tools[{i}].{what}", "another tool has it already", "ya lo tiene otra herramienta")
            seen.add(getattr(t, key))
    for i, t in enumerate(r.tools):
        if t.corner_radius_mm > t.d_mm / 2:
            raise _wrong(f"tools[{i}].corner_radius_mm", "it is over half the diameter", "es más que medio diámetro")
        if t.stickout_mm and t.flute_length_mm > t.stickout_mm:     # 0: not known
            raise _wrong(f"tools[{i}].flute_length_mm", "it is longer than what sticks out", "es más largo que lo que sobresale")
    if not r.stock.auto and r.stock.size_mm is None:
        raise _wrong("stock.size_mm", "it is missing: the block is not automatic", "falta: el bloque no es automático")
    return do, r


def _one_part(part):
    if (part.source == "assembly") != bool(part.assembly):
        raise _wrong("part.assembly", "it goes with the parts of an assembly, and only with them",
                     "va con las piezas de un conjunto, y solo con ellas")
    if part.source == "imported" and (part.id != Path(part.id).name or part.id.startswith(".") or "\\" in part.id):
        raise _wrong("part.id", "it has to be the name of a file, without folders", "tiene que ser el nombre de un fichero, sin carpetas")


# ---------------------------------------------------------------------------------------------------- the three orders
def what_can_be_done() -> dict:
    from . import camotics, freecad, library, post
    known = {k: json.loads((DATA / f"{k}.json").read_text(encoding="utf-8")) for k in ("cutting_data", "dialects", "machines", "tools")}
    fields = M.Tool.__dataclass_fields__
    return {
        "version": VERSION, "rules": post.RULES,
        "materials": [{"id": k, "name": m["name"], "coolant": {x: m["coolant"][x] for x in ("preferred", "allowed", "forbidden")},
                       "hazards": [{x: h[x] for x in ("en", "es")} for h in m["hazards"]]}
                      for k, m in known["cutting_data"]["materials"].items()],
        "controllers": [{"id": k, "name": d["name"], "atc": k == "linuxcnc", "canned_cycles": bool(d["canned_cycles"])}
                        for k, d in known["dialects"]["dialects"].items()],
        "machines": [{"id": m["id"], "name": m["name"], "machine": m["machine"], "source": m["source"] or "",
                      "supposed": {k: m["why"].get(k) or m["why"].get("*") or known["machines"]["why"] for k in m["assumed"]}}
                     for m in known["machines"]["machines"]],
        "tools": [{k: v for k, v in t.items() if k in fields} for t in known["tools"]["tools"]],
        "tools_supposed": {k: known["tools"]["why"] for k in known["tools"]["assumed"]},
        "threads": [t["id"] for t in known["cutting_data"]["threads"]],
        "library": library.entries(),
        "programs": {"camotics": camotics.available(), "freecad": freecad.available()}}


def _pipeline():
    """What loads CadQuery. In the middle of an import a stop would be swallowed or taken for something missing."""
    with D.sin_parar():
        from . import pipeline, store
    return pipeline, store


def _say(phase: str, done: int | None = None, total: int | None = None):
    D.decir({"phase": phase} if total is None else {"phase": phase, "done": done, "total": total})


def _project(path: str) -> Path:
    if not Path(path).is_dir():
        raise _bad("The folder of the project is not there.", "La carpeta del proyecto no está.")
    return Path(path)


def _failed(code: str):
    D.decir({"failure": {"code": code, "text": SAID[code].en, "texts": M.to_json(SAID[code])}})


def _too_much(used: int, most: int):
    """From the thread that looks at the memory: the main one may be inside a library and not hear. While this is looked at nothing has been
    written in the project, so there is nothing to clean there; what it had started goes too."""
    print(f"machining: stopped with {used >> 20} MB in memory; it may take {most >> 20}. It was here:", file=sys.stderr, flush=True)
    faulthandler.dump_traceback()
    for pid in memory.children():
        try:
            os.kill(int(pid), signal.SIGKILL)
        except OSError:
            pass
    _failed("no_memory")
    os._exit(1)


def do(project: str, text: str, preview: str | None) -> dict:
    what, asked = request(text)
    where = _project(project)
    if what == "inspect" and not preview:
        raise _bad("--preview is missing: the folder to leave it in.", "Falta --preview: la carpeta donde dejarlo.")
    pipeline, store = _pipeline()
    if what == "inspect":
        _say("reading")
        with memory.watched(_too_much):
            seen = pipeline.inspect(asked, where)
        return store.preview(*seen, preview)
    with memory.watched(_too_much):
        plan, files = pipeline.run(asked, where, _say)
    _say("saving")
    return store.save(plan, files, where)


def bring(project: str, file: str) -> dict:
    where = _project(project)
    _say("reading")
    with D.sin_parar():
        from . import part
    return {"id": part.import_file(where, Path(file))}


def _order(argv):
    a = D.Argumentos(prog="python -m talos_trabajadores.machining", description="Plans how to machine a part.")
    orders = a.add_subparsers(dest="order", required=True, parser_class=D.Argumentos)
    orders.add_parser("options", help="materials, machines, tools and parts there are")
    h = orders.add_parser("make", help="looks at a part, or leaves its plan in the project")
    h.add_argument("--project", required=True)
    h.add_argument("--request", required=True)
    h.add_argument("--preview")
    i = orders.add_parser("import", help="copies a STEP or DXF into the project")
    i.add_argument("--project", required=True)
    i.add_argument("--file", required=True)
    x = a.parse_args(argv)
    if x.order == "options":
        D.decir({"machining": M.to_json(what_can_be_done())})
    else:
        D.decir({"done": do(x.project, x.request, x.preview) if x.order == "make" else bring(x.project, x.file)})


def main(argv=None) -> int:
    code = 0

    def attend():
        nonlocal code
        try:
            _order(argv)
        except D.Fallo as e:
            text = getattr(e, "text", None) or SAID.get(e.codigo)
            line = {"code": e.codigo, "text": text.en if text else e.texto}
            D.decir({"failure": {**line, "texts": M.to_json(text)} if text else line})
            code = e.salida
        except Exception as e:  # noqa: BLE001 — ours: the trace to the log, and to whoever called, its line
            traceback.print_exc()
            _failed("no_memory" if isinstance(e, MemoryError) else "internal")
            code = 1
    return D.correr("machining", attend) or code


if __name__ == "__main__":
    # The CAD libraries write on output 1: the JSON lines go through a copy of it, and the rest to the one of errors
    sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.exit(main())
