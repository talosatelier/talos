"""Where the solid to machine comes from: a part of the assembly, one of the library with its parameters, or a STEP or DXF of the person.
Whatever it is, it comes out as one valid OCCT solid, and as the closed mesh everything else measures on."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import re
import struct
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..comun import solido as S
from ..comun.codigos import Parada
from ..comun.demostracion import Fallo, PeticionMala
from ..comun.peticion import sha256
from ..generar.proyecto import Carpeta, leer_conjunto
from . import library
from .model import Notice, PartRef, Text

TOLERANCE, ANGLE = 0.01, 0.1       # mm and rad the mesh may stray from the solid
FINER = (1, 2, 4)                  # times: when it does not come out at TOLERANCE, it is tried finer
TO_SPARE = 0.4                     # of TOLERANCE, that a finer mesh may move to lose triangles: with its own half, 0.9 of it
IMPORTED = "machining/imported"
TYPES = {".step": ".step", ".stp": ".step", ".dxf": ".dxf"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}\.(step|dxf)")
PART_ID = re.compile(r"[a-z][a-z0-9_]*")             # as the schema of the assemblies: it ends up in the comments of the G-code
CENTRE_LINE = re.compile(r"cent(er|re)|dashdot|iso(04|10)w", re.IGNORECASE)                      # names of line types
CENTRE_LAYER = re.compile(r"(?<![a-z])(ax[ei]s|ejes?|cent(er|re)[-_ ]?(lines?)?|mittellinien?)(?![a-z])", re.IGNORECASE)
MAX_BYTES = 100 << 20
JOIN = 1e-3                        # mm: ends of DXF lines closer than this are the same point
SOLID_CODES = {
    "unreadable_solid": Text("It cannot be read as a STEP file: it may be cut or damaged.",
                            "No se puede leer como STEP: puede estar cortado o dañado."),
    "several_solids": Text("The file has {n} separate solids and only one part is machined at a time: export it on its own.",
                           "El fichero trae {n} sólidos sueltos y se mecaniza una sola pieza cada vez: expórtala sola."),
    "solid_not_closed": Text("The file has no closed solid, only surfaces or a damaged one: repair it in your CAD and export it again.",
                              "El fichero no trae un sólido cerrado, solo superficies o uno dañado: arréglalo en tu CAD y vuelve a "
                              "exportarlo."),
}


@dataclass
class Loaded:
    shape: object                  # TopoDS_Solid
    name: Text
    solid: str | None              # its file, from the project's root; None if it is of the library
    sha256: str                    # of its file as it is: the app compares it with the one there. Of the library: of id, parameters and version
    declared: dict = field(default_factory=dict)     # {(x, y, z): {"thread": "M3"} | {"fit": "H7"}}
    notices: list = field(default_factory=list)      # [Notice] what had to be decided to read it


def fail(code: str, en: str, es: str) -> Fallo:
    """A Fallo with both languages: `texto`, in English, as always; `text`, for whoever can choose."""
    e = (PeticionMala if code == "bad_request" else Fallo)(code, en)
    e.text = Text(en, es)
    return e


def load(ref: PartRef, project: Path) -> Loaded:
    if ref.source == "assembly":
        return _of_assembly(ref, project)
    if ref.source == "library":
        return _of_library(ref)
    if ref.source == "imported":
        return _imported(ref, project)
    raise fail("bad_request", "The part has to come from the project, the library or a file.",
               "La pieza tiene que salir del proyecto, del catálogo o de un fichero.")


# ------------------------------------------------------------------------------------------------------------------ the three sources
def _of_assembly(ref: PartRef, project: Path) -> Loaded:
    if not isinstance(ref.id, str) or not PART_ID.fullmatch(ref.id):
        raise fail("bad_request", "That is not the name of a part of an assembly.", "Ese no es el nombre de una pieza de un conjunto.")
    folder = Carpeta(project)
    try:
        _, assembly = leer_conjunto(folder, ref.assembly)
    except PeticionMala:
        raise fail("bad_request", "That assembly is not in the project.", "Ese conjunto no está en el proyecto.") from None
    parts = assembly.get("parts")
    parts = [p for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []
    path = next((p.get("solid") for p in parts if p.get("id") == ref.id), None)
    if not isinstance(path, str):
        raise fail("bad_request", "That part is not in the assembly.", "Esa pieza no está en el conjunto.")
    if path.lower().endswith(".stl"):
        raise fail("part_unreadable", "This part is an STL, a mesh of triangles without exact holes or radii: export it as STEP to "
                                      "machine it.",
                   "Esta pieza es un STL, una malla de triángulos sin agujeros ni radios exactos: para mecanizarla, expórtala en STEP.")
    return Loaded(**_read(folder, path, _step), solid=path, name=Text(ref.id, ref.id))


def _of_library(ref: PartRef) -> Loaded:
    entry = library.entry(ref.id)
    params = library.checked(ref.id, ref.params)
    shape, declared = library.make(ref.id, params)
    return Loaded(shape=shape, sha256=_print({"id": ref.id, "params": params, "version": library.VERSION}), name=entry["name"], solid=None,
                  declared=declared, notices=library.notices(ref.id, params))


def _print(what: dict) -> str:
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


def _imported(ref: PartRef, project: Path) -> Loaded:
    if not isinstance(ref.id, str) or not NAME.fullmatch(ref.id):
        raise fail("bad_request", "That is not the name of an imported file.", "Ese no es el nombre de un fichero importado.")
    path = f"{IMPORTED}/{ref.id}"
    notices: list = []
    if ref.id.endswith(".dxf") and not (ref.thickness_mm and 0 < ref.thickness_mm <= 1000):
        raise fail("bad_request", "A DXF is flat: say how thick the part is.", "Un DXF es plano: di qué grosor tiene la pieza.")
    stem, kind = ref.id.rsplit(".", 1)
    read = _read(Carpeta(project), path, (lambda f: _dxf(f, ref.thickness_mm, notices)) if kind == "dxf" else _step)
    return Loaded(**read, solid=path, name=Text(stem, stem), notices=notices)


def _read(folder: Carpeta, path: str, reader) -> dict:
    where = folder.camino(path)
    if where is None or not where.is_file():
        raise fail("part_unreadable", f"The file is not in the project: {path[:200]}.", f"El fichero no está en el proyecto: {path[:200]}.")
    if where.stat().st_size > MAX_BYTES:
        raise fail("part_unreadable", "The file is over 100 MB.", "El fichero pasa de 100 MB.")
    return {"shape": reader(where), "sha256": sha256(where)[0]}


def _solid(shape):
    try:
        return S.un_solido(shape)
    except Parada as e:
        raise _why(e) from None


def _why(e: Parada) -> Fallo:
    t = SOLID_CODES[e.codigo]
    return fail("part_unreadable", t.en.format(**e.valores), t.es.format(**e.valores))


def _step(path: Path):
    try:
        return _solid(S.leer_step(path))
    except Parada as e:
        raise _why(e) from None


# ------------------------------------------------------------------------------------------------------------------ DXF
class _Drawing:
    """What a DXF has that can be a contour, and how much is left out because it is not or because nobody sees it."""

    def __init__(self, doc):
        self.doc, self.others, self.hidden = doc, 0, 0
        self.edges: list = []      # [(cadquery edge, its layer, whether it is drawn as a centre line)]
        self._add(doc.modelspace())

    def _state(self, layer: str) -> str:
        """"frozen" hides a whole block that is put on it; "off" (or not printed), only what is drawn on it."""
        if not self.doc.layers.has_entry(layer):
            return ""
        x = self.doc.layers.get(layer)
        return "frozen" if x.is_frozen() else "off" if x.is_off() or not x.dxf.plot or layer.lower() == "defpoints" else ""

    def _line_type(self, entity, layer: str, block: str) -> str:
        own = entity.dxf.linetype
        if own.lower() == "byblock":
            return block
        if own.lower() != "bylayer":
            return own
        return self.doc.layers.get(layer).dxf.linetype if self.doc.layers.has_entry(layer) else ""

    def _add(self, entities, block: tuple | None = None):
        """`block`: layer and line type of the block they are in, for what takes them from it."""
        for e in entities:
            kind = e.dxftype()
            layer = block[0] if block and e.dxf.layer == "0" else e.dxf.layer
            state, style = self._state(layer), self._line_type(e, layer, block[1] if block else "")
            if e.dxf.invisible or state == "frozen" or state and kind != "INSERT":
                self.hidden += 1
            elif kind == "INSERT":
                self.others += len(e.attribs)
                for one in e.multi_insert() if e.mcount > 1 else (e,):
                    self._add(one.virtual_entities(), (layer, style))
            elif kind in ("LWPOLYLINE", "POLYLINE", "MLINE"):
                self._draw(e.virtual_entities(), layer, style)
            else:
                self._draw((e,), layer, style)

    def _draw(self, entities, layer: str, style: str):
        centre = bool(CENTRE_LINE.search(style) or CENTRE_LAYER.search(layer))
        for e in entities:
            try:
                made = _curve(e)
            except Exception:  # noqa: BLE001 — each curve fails in OCCT in its own way
                raise fail("part_unreadable", f"The drawing has a curve that cannot be read, on the layer “{layer[:60]}”: export it with "
                                              "arcs and lines.",
                           f"El dibujo lleva una curva que no se puede leer, en la capa «{layer[:60]}»: expórtalo con arcos y "
                           "líneas.") from None
            if made is None:
                self.others += 1
            else:
                self.edges += [(x, layer, centre) for x in made]


def _curve(e) -> list | None:
    """The edges of a drawn thing; None if it is no line (texts, dimensions, hatches…).
    Arcs stay arcs: a hole has to be round afterwards."""
    from cadquery.occ_impl.importers.dxf import DXF_CONVERTERS
    cq, kind = S.cq, e.dxftype()
    if kind == "LINE":
        a, b = cq.Vector(e.dxf.start.xyz), cq.Vector(e.dxf.end.xyz)
        return [cq.Edge.makeLine(a, b)] if (b - a).Length > 1e-6 else []
    if kind in ("CIRCLE", "ARC") and e.dxf.radius <= 1e-6:
        return []
    turn = 0.0 if kind != "ARC" else (e.dxf.end_angle - e.dxf.start_angle) % 360
    if kind == "CIRCLE" or kind == "ARC" and min(turn, 360 - turn) < 1e-6:
        return [cq.Edge.makeCircle(e.dxf.radius, cq.Vector(e.ocs().to_wcs(e.dxf.center).xyz))]
    if kind == "ARC":
        middle = next(iter(e.vertices([e.dxf.start_angle + turn / 2])))
        return [cq.Edge.makeThreePointArc(*(cq.Vector(p.xyz) for p in (e.start_point, middle, e.end_point)))]
    if kind in ("SPLINE", "ELLIPSE"):
        made = list(DXF_CONVERTERS[kind](e))
        if not made:
            raise ValueError(kind)
        return made
    return None


def _wires(edges: list, join: float) -> list:
    """The edges joined by their ends."""
    from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCP.TopTools import TopTools_HSequenceOfShape
    given, joined = TopTools_HSequenceOfShape(), TopTools_HSequenceOfShape()
    for e in edges:
        given.Append(e.wrapped)
    if edges:
        ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(given, join, False, joined)
    return [S.cq.Shape.cast(w) for w in joined]


def _dxf(path: Path, thickness: float, notices: list):
    from ezdxf import recover, units
    try:
        doc, _ = recover.readfile(str(path))
        drawing, unit = _Drawing(doc), int(doc.units)
        scale = units.conversion_factor(unit, units.MM) if unit else 1.0
    except Fallo:
        raise
    except Exception:  # noqa: BLE001 — a damaged drawing fails anywhere in the reader
        raise fail("part_unreadable", "It cannot be read as a DXF drawing.", "No se puede leer como dibujo DXF.") from None
    try:
        solid = _extruded(drawing, scale, thickness)
    except Fallo:
        raise
    except Exception:  # noqa: BLE001 — whatever OCCT raises here is a contour that crosses itself or another
        raise fail("part_unreadable", "The contours cross each other.", "Los contornos se cruzan.") from None
    if not unit:
        notices.append(Notice("dxf_without_units", "warning", Text("The drawing does not say its units: it has been read in millimetres.",
                                                                   "El dibujo no dice en qué unidades está: se ha leído en milímetros.")))
    out = [t for n, t in (
        (drawing.others, Text(f"{drawing.others} texts, dimensions, centre lines and the like",
                              f"{drawing.others} entre textos, cotas, líneas de eje y demás")),
        (drawing.hidden, Text(f"{drawing.hidden} hidden or on layers that are off, frozen or not printed",
                              f"{drawing.hidden} ocultos o en capas apagadas, congeladas o que no se imprimen"))) if n]
    if out:
        notices.append(Notice("dxf_ignored", "info", Text(f"Left out of the drawing: {'; '.join(t.en for t in out)}.",
                                                          f"Se deja fuera del dibujo: {'; '.join(t.es for t in out)}.")))
    return solid


def _extruded(drawing: _Drawing, scale: float, thickness: float):
    from cadquery.occ_impl.shapes import sortWiresByBuildOrder
    cq, join = S.cq, JOIN / scale
    centre = _wires([e for e, _, c in drawing.edges if c], join)
    drawing.others += sum(not w.IsClosed() for w in centre)                 # on their own, so that none is taken for a piece of contour
    edges = [(e, layer) for e, layer, c in drawing.edges if not c]
    wires = [w for w in centre if w.IsClosed()] + _wires([e for e, _ in edges], join)
    if not wires:
        if drawing.hidden:
            raise fail("part_unreadable", "The drawing has no contours that can be seen: its layers are off, frozen or not printed.",
                       "El dibujo no tiene contornos a la vista: sus capas están apagadas, congeladas o no se imprimen.")
        raise fail("part_unreadable", "The drawing has no contours.", "El dibujo no tiene contornos.")
    if any(abs(b.zmin) > JOIN or abs(b.zmax) > JOIN for b in (w.BoundingBox() for w in wires)):
        raise fail("part_unreadable", "The drawing is not flat: it has lines at other heights.",
                   "El dibujo no es plano: tiene líneas a otras alturas.")
    for w in wires:
        if not w.IsClosed():
            p = w.startPoint()
            layer = min(edges, key=lambda x: min((x[0].startPoint() - p).Length, (x[0].endPoint() - p).Length))[1][:60]
            p = p * scale
            raise fail("part_unreadable",
                       f"There is a contour that does not close, on the layer “{layer}”, at x = {p.x:.1f}, y = {p.y:.1f} mm.",
                       f"Hay un contorno que no cierra, en la capa «{layer}», en x = {p.x:.1f}, y = {p.y:.1f} mm.")
    sets = sortWiresByBuildOrder([w.scale(scale) for w in wires] if scale != 1 else wires)
    if len(sets) != 1:
        raise fail("part_unreadable", f"The drawing has {len(sets)} separate parts: leave only one.",
                   f"El dibujo tiene {len(sets)} piezas sueltas: deja solo una.")
    try:
        return _solid(cq.Solid.extrudeLinear(sets[0][0], sets[0][1:], cq.Vector(0, 0, thickness)).wrapped)
    except Fallo:                                                           # what it says is of a solid, and the person has a drawing
        raise fail("part_unreadable", "The contours of the drawing cross each other, or one is inside a hole: leave one outline and its holes.",
                   "Los contornos del dibujo se cruzan, o hay uno dentro de un agujero: deja un contorno y sus agujeros.") from None


# ------------------------------------------------------------------------------------------------------------------ importing
def import_file(project: Path, path: Path) -> str:
    """Copies a STEP or DXF into the project and says its name there: the same one if it was already in; never over another."""
    path = Path(path)
    kind = TYPES.get(path.suffix.lower())
    if kind is None:
        raise fail("part_unreadable", "Only STEP and DXF files can be machined.", "Solo se pueden mecanizar ficheros STEP y DXF.")
    try:
        if path.stat().st_size > MAX_BYTES:
            raise fail("part_unreadable", "The file is over 100 MB.", "El fichero pasa de 100 MB.")
        data = path.read_bytes()
    except OSError:
        raise fail("part_unreadable", "The file cannot be read.", "No se puede leer el fichero.") from None
    plain = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9-]+", "_", plain).strip("_-")[:80] or "part"
    folder = Carpeta(project).camino(IMPORTED)
    if folder is None:
        raise fail("bad_folder", "The folder of imported files leaves the project.", "La carpeta de lo importado se sale del proyecto.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        n = 1
        while True:
            name = f"{stem}{'' if n == 1 else f'_{n}'}{kind}"
            try:
                os.close(os.open(folder / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))        # the name is ours, or it was there
                break
            except FileExistsError:
                if (folder / name).is_file() and (folder / name).read_bytes() == data:
                    return name
                n += 1
        fd, temporary = tempfile.mkstemp(prefix=".import-", dir=folder)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(temporary, 0o644)
            os.replace(temporary, folder / name)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            (folder / name).unlink(missing_ok=True)
            raise
        return name
    except OSError as e:
        if e.errno in (errno.ENOSPC, errno.EDQUOT):
            raise fail("no_space", "There is no room left on the disk.", "No queda sitio en el disco.") from None
        raise fail("no_permission", "The project's folder cannot be written to.",
                   "No se puede escribir en la carpeta del proyecto.") from None


# ------------------------------------------------------------------------------------------------------------------ the mesh
def _closed(shape):
    """At TOLERANCE, or finer: OCCT meshes some faces (from a rectangle to a circle) worse with a step than with half of it. The finer one
    has ten times the triangles, too many for a plan: those that can go without moving the rest more than what is still allowed, do."""
    from ..encaja.malla import Base, MallaRota, Mixto
    for finer in FINER:
        try:
            base = Mixto(TOLERANCE / finer, ANGLE).malla(shape).base
            if finer > 1:
                base = Base(manifold=base.manifold.simplify(TO_SPARE * TOLERANCE))
            return base, base.manifold
        except MallaRota:
            continue
    raise fail("part_unreadable",
               f"TALOS cannot make a closed mesh of this part that stays within {TOLERANCE} mm of it, and it needs one to make the plan. The "
               "part may well be right: it happens with curved faces that change shape a lot, as from a long rectangle to a circle. Draw that "
               "transition with less change of shape and export it again.",
               f"TALOS no consigue una malla cerrada de esta pieza que no se aparte de ella más de {str(TOLERANCE).replace('.', ',')} mm, y la "
               "necesita para hacer el plan. Puede que la pieza esté bien: pasa con caras curvas que cambian mucho de forma, como de un "
               "rectángulo alargado a un círculo. Dibuja ese paso con menos cambio de forma y vuelve a exportarla.")


def mesh(shape) -> tuple:
    """(vertices n × 3, triangles m × 3) at most TOLERANCE from the solid, closed."""
    base, _ = _closed(shape)
    return base.vertices, base.caras


def manifold(shape):
    """The same mesh as a manifold3d.Manifold."""
    return _closed(shape)[1]


def write_stl(shape, path: Path):
    v, t = mesh(shape)
    corners = v[t]
    n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    rows = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rows["n"], rows["v"] = n, corners
    out = io.BytesIO()
    out.write(b"TALOS part".ljust(80, b" ") + struct.pack("<I", len(t)))
    out.write(rows.tobytes())
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(out.getvalue())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
