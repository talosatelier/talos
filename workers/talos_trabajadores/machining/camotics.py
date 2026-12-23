"""A second opinion from CAMotics, if it is installed: it runs the same files that are exported, and what it leaves is compared with what
TALOS leaves.

It is a program of its own (GPL): it is only executed. It says nothing of rapids through material, cuts under the block, a stopped spindle,
clamps or the tool holder, and it ends with code 0 even when it has understood nothing (docs/machining/ecosystem.md). So it only
agrees if there is a closed solid, its log complains of nothing and the material is the same. It never stops a plan.

The volume alone would not do: four 2.5 mm holes nobody drilled are 0.2 % of a small plate, less than what the cells of its solid round
off (executed). So both solids are cut in slices, and a difference as wide as two cells counts wherever it is."""

from __future__ import annotations

import json
import math
import os
import re
import resource
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from ..comun import demostracion as D
from .model import Text
from .post import Unreadable, read

VARIABLE, NAME = "TALOS_CAMSIM", "camsim"
WHERE = "https://camotics.org"
MARK = "talos-camotics"
CELLS = 1.5e6                      # about 3 s and 250 MB
SIZES = (0.25, 0.5, 1.0, 2.0)      # mm of a cell. Only halves: with 0.374, 0.4 or 0.642 it draws some triangles twice (executed)
MEMORY = 4 << 30
SHARE = 0.05                       # of the size of a cell: how far from its place the surface it draws may be, on average
SLICES = 40
SPECK = 0.05                       # mm² of a slice
NOTHING = 84                       # bytes of an STL without faces
SHAPES = {"ball": "ballnose", "spot": "conical", "chamfer": "conical"}
KNOWN = {"Tool Length Offset not supported": None,                  # each tool is simulated at its tip: right for us
         "Not implemented: G33.1 (Rigid Tapping)": None}            # it takes no notice of the thread: the hole is already there


def find() -> str | None:
    given = os.environ.get(VARIABLE)
    return shutil.which(given) if given else shutil.which(NAME)


def available() -> dict:
    """As `programs.camotics` of `que-se-puede`."""
    exe = find()
    if exe is None:
        return {"available": False, "version": None, "why": _missing()}
    try:
        said = subprocess.run([exe, "--version"], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
                              timeout=5)
    except (OSError, subprocess.SubprocessError):
        said = None
    version = re.search(r"\d+(\.\d+)+", said.stdout + said.stderr) if said is not None and said.returncode == 0 else None
    if version is None:
        return {"available": False, "version": None, "why": Text("CAMotics is on this computer but it does not start.",
                                                                 "CAMotics está en este equipo, pero no arranca.")}
    return {"available": True, "version": version[0], "why": None}


def _missing() -> Text:
    return Text(f"CAMotics is not on this computer. It is optional: install it from {WHERE}, or say where its «camsim» is in {VARIABLE}.",
                f"CAMotics no está en este equipo. Es opcional: instálalo desde {WHERE} o di dónde está su «camsim» en {VARIABLE}.")


def second_opinion(files: list, setups: list, tools: list, expected_mm3: float, left=None, timeout_s: float = 90.0) -> dict:
    """`second_opinion` of plan.json. `files`: those that are run, in order (post.GcodeFile). `expected_mm3`: what TALOS leaves after the
    last setup, the frame around the part included. `left`: that same, as a Manifold in the frame of the part; without it only the volume
    can be compared, and the answer says so."""
    if find() is None:
        return _answer("not_installed", _missing())
    try:
        with tempfile.TemporaryDirectory(prefix=f"{MARK}-{os.getpid()}-") as folder:
            D.restos(Path(tempfile.gettempdir()), MARK)
            theirs, points, cell = None, [], 0.0
            for s in sorted(setups, key=lambda s: s.n):
                mine = [f for f in files if f.setup == s.id and f.kind == "run"]
                if mine:
                    size = next((x for x in SIZES if math.prod(s.stock_mm) / x ** 3 <= CELLS), SIZES[-1])
                    solid = _run(Path(folder) / s.id, mine, s, tools, size, timeout_s)
                    theirs = solid if theirs is None else theirs ^ solid
                    points += _points(mine, s, tools)
                    cell = max(cell, size)
    except _Failed as e:
        return _answer("failed", e.text)
    except OSError as e:
        return _answer("failed", Text(f"CAMotics could not be run: {e.strerror}.", f"No se ha podido usar CAMotics: {e.strerror}."))
    if theirs is None:
        return _answer("failed", Text("There is no file for CAMotics to run.", "No hay ningún fichero que CAMotics pueda correr."))
    if points and left is not None:                                 # what the point of a drill leaves, which it does not know of
        theirs = theirs + (left ^ type(left).batch_boolean(points, _op().Add))
    volume, expected = float(theirs.volume()), float(expected_mm3)
    margin, where = float(theirs.surface_area()) * cell * SHARE, None if left is None else _apart(theirs, left, cell)
    if left is None and abs(volume - expected) <= margin:
        return _answer("agrees", Text(
            "CAMotics leaves the same volume as TALOS. Only the volume has been compared: a small hole nobody drilled would not show.",
            "CAMotics deja el mismo volumen que TALOS. Solo se ha comparado el volumen: un agujero pequeño sin taladrar no se notaría."),
            volume, expected)
    if where is None and abs(volume - expected) <= margin:
        return _answer("agrees", Text(
            f"CAMotics leaves the same material as TALOS; what is narrower than {2 * cell:g} mm it cannot tell. It only looks at that: not "
            "at clamps, holder or rapids.",
            f"CAMotics deja el mismo material que TALOS; lo que mide menos de {2 * cell:g} mm de ancho no lo distingue. Solo mira eso: "
            "ni bridas, ni portaherramientas, ni rápidos."), volume, expected)
    at = "" if where is None else "X{} Y{} Z{}".format(*map(round, where))
    en, es = at and f" First difference near {at} of the part.", at and f" Primera diferencia cerca de {at} de la pieza."
    return _answer("differs", Text(
        f"CAMotics does not leave the same material as TALOS: {volume / 1000:.2f} cm³ and not {expected / 1000:.2f}.{en} Look at it before "
        "cutting.",
        f"CAMotics no deja el mismo material que TALOS: {_es(volume / 1000)} cm³ y no {_es(expected / 1000)}.{es} Míralo antes de cortar."),
        volume, expected)


def _es(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def _op():
    from manifold3d import OpType
    return OpType


def _apart(a, b, cell: float) -> tuple | None:
    """Where one has material and the other has not, in a patch wider than two cells: the first one from below. None if nowhere. The patch
    has to be there half a cell higher or lower too: a floor that is a hundredth off is no difference, even if a slice falls on it."""
    boxes = np.array([a.bounding_box(), b.bounding_box()])
    low, high = boxes[:, 2].min(), boxes[:, 5].max()

    def patches(z: float) -> tuple:
        one, other = a.slice(z), b.slice(z)
        return (one - other).offset(-cell), (other - one).offset(-cell)
    for k in range(SLICES):
        z = low + (high - low) * (k + 0.5) / SLICES
        here = patches(z)
        if all(p.area() <= SPECK for p in here):
            continue
        beside = [patches(z + d) for d in (-cell / 2, cell / 2)]
        for i, patch in enumerate(here):
            thick = [x for x in (patch ^ other[i] for other in beside) if x.area() > SPECK]
            if thick:
                widest = max(thick[0].decompose(), key=lambda p: p.area()).bounds()
                return (widest[0] + widest[2]) / 2, (widest[1] + widest[3]) / 2, z
    return None


def _points(files: list, setup, tools: list) -> list:
    """The ring around the point of each drill, where it got to: CAMotics takes a drill as a cylinder."""
    from manifold3d import Manifold
    by_number, out = {t.number: t for t in tools if t.kind == "drill"}, {}
    for f in files:
        try:
            moves = read(f.text, "linuxcnc")                        # the one that knows every word we write
        except Unreadable:
            continue
        for m in moves:
            number = m.tool if m.tool is not None else next(t.number for t in tools if t.id == f.tool)
            if m.kind == "feed" and number in by_number:
                key = (number, round(m.x, 3), round(m.y, 3))
                out[key] = min(m.z, out.get(key, math.inf))
    to_part, rings = np.linalg.inv(np.asarray(setup.matrix, dtype=float))[:3], []
    for (number, x, y), z in out.items():
        r = by_number[number].d_mm / 2
        h = r / math.tan(math.radians((by_number[number].tip_angle_deg or 118.0) / 2))
        ring = Manifold.cylinder(h, r * 1.05, r * 1.05, 48) - Manifold.cylinder(h, 0.0, r, 48)
        rings.append(ring.translate((x, y, z)).transform(to_part))
    return rings


def _answer(state: str, text: Text, volume: float | None = None, expected: float | None = None) -> dict:
    return {"program": "camotics", "state": state, "text": text, "volume_mm3": volume, "expected_mm3": expected}


class _Failed(Exception):
    def __init__(self, en: str, es: str):
        super().__init__(en)
        self.text = Text(en, es)


def _tool(t, deep: float) -> dict:
    """`length` is what cuts: over it, CAMotics leaves the material."""
    shape, length = SHAPES.get(t.kind, "cylindrical"), t.flute_length_mm or deep + 10
    if shape == "conical":
        length = t.d_mm / 2 / math.tan(math.radians((t.tip_angle_deg or 90.0) / 2))
    return {"number": t.number, "units": "metric", "shape": shape, "diameter": t.d_mm, "length": length, "description": ""}


def _run(folder: Path, files: list, setup, tools: list, cell: float, timeout_s: float):
    """What is left of the block of a setup, in the frame of the part."""
    from manifold3d import Manifold, Mesh64
    folder.mkdir()
    names, by_id = [], {t.id: t for t in tools}
    for k, f in enumerate(files, 1):
        if not re.search(r"^T\d+ M6$", f.text, re.M):               # a file without a change of tool: ours before it says which one is in
            names.append(f"{k:02d}_tool.nc")
            (folder / names[-1]).write_text(f"T{by_id[f.tool].number} M6\n", encoding="ascii")
        names.append(f"{k:02d}_{Path(f.file).name}")
        (folder / names[-1]).write_text(f.text, encoding="ascii")
    sx, sy, sz = setup.stock_mm
    project = {"units": "metric", "resolution-mode": "manual", "resolution": cell, "files": names,
               "tools": {str(t.number): _tool(t, sz) for t in tools},
               "workpiece": {"automatic": False, "margin": 0, "bounds": {"min": [0, 0, -sz], "max": [sx, sy, 0]}}}
    (folder / "project.camotics").write_text(json.dumps(project), encoding="utf-8")
    code, log = _launch(folder, cell, timeout_s)
    complaints = [x for x in map(_said, log.splitlines()) if x is not None and x not in KNOWN]
    if complaints:
        raise _Failed(f"CAMotics did not understand a file: {complaints[0]}", f"CAMotics no ha entendido un fichero: {complaints[0]}")
    stl = folder / "left.stl"
    if code != 0 or not stl.is_file() or stl.stat().st_size <= NOTHING:
        raise _Failed("CAMotics has not left a solid.", "CAMotics no ha dejado ningún sólido.")
    data = stl.read_bytes()
    rows = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=NOTHING,
                         count=min((len(data) - NOTHING) // 50, int.from_bytes(data[80:84], "little")))
    points, index = np.unique(np.round(rows["v"].reshape(-1, 3).astype(float), 4), axis=0, return_inverse=True)
    faces = index.reshape(-1, 3)
    faces = faces[np.sort(np.unique(np.sort(faces, axis=1), axis=0, return_index=True)[1])]          # the ones it draws twice, once
    solid = Manifold(Mesh64(vert_properties=points, tri_verts=faces.astype(np.uint64)))
    if solid.is_empty() or solid.volume() <= 0:
        raise _Failed("The solid CAMotics has left is not closed.", "El sólido que ha dejado CAMotics no está cerrado.")
    return solid.transform(np.linalg.inv(np.asarray(setup.matrix, dtype=float))[:3])


def _said(line: str) -> str | None:
    """What a line of its log complains of, without colours or where it was; None if it complains of nothing."""
    line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
    m = re.match(r"(?:ERROR|WARNING|CRITICAL)\b:?\s*(.*)", line)
    if m is None:
        return None
    return re.sub(r"^\S*?[^\s:]*:\d+:(?:\d+:)?", "", m[1]).strip()[:200] or line


def _launch(folder: Path, cell: float, timeout_s: float) -> tuple:
    """(exit code, log). In its folder, because it looks for its settings in the one it is started from; with one thread, because with
    more it writes a wrong solid; with a limit of time, because a loop in a file would never end."""
    def alone():
        os.nice(10)
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_CPU, (int(timeout_s) + 5,) * 2)
        for s in D.SENALES:
            signal.signal(s, signal.SIG_DFL)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    p = None
    with open(folder / "log.txt", "w+b") as log:
        try:
            p = subprocess.Popen([find(), "--resolution", f"{cell:g}", "--threads", "1", "project.camotics", "left.stl"],
                                 cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                 start_new_session=True, preexec_fn=alone)
            code = p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            raise _Failed("CAMotics was taking too long and has been stopped.", "CAMotics tardaba demasiado y se ha parado.") from None
        finally:
            if p is not None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)                # also if it is us who are being stopped
                except (ProcessLookupError, PermissionError):
                    pass
                p.wait()
        log.seek(0)
        return code, log.read().decode("utf-8", "replace")
