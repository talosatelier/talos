"""What a solid has that matters to a milling machine: its holes and what a vertical tool sees from each of the six directions of the
part frame. Circles, planes and radii come from the solid (OCCT); what covers what, from its closed mesh (0.01 mm, `part.mesh`) with
rays of zero thickness: whether a tool of a given diameter fits is for the planner, with `min_corner_radius_mm` and `min_gap_mm`.

- `Hole.through` is true only if it can be made from either end. One that comes out into a gap where no tool gets in (the arm of a
  fork) has `through` false and `bottom` "open": it is drilled from `axis` and the drill comes out at the other end.
- `depth_mm` is that of the full diameter: the point of a "cone" bottom goes deeper.
- `hidden_mm2` counts what faces down too, the base included. The floors are exact; walls and slopes, by samples.
- `min_wall_mm` and `min_gap_mm` are the least of what is measured from samples, along the normal, between walls that face each other.
- `freeform_mm2` leaves out the points the drills leave. In `chamfers`, `width_mm` is measured in plan and `angle_deg` from the tool's
  axis (45 for a 90° tool)."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
from OCP.gp import gp_Cone, gp_Cylinder, gp_Pln
from OCP.ShapeAnalysis import ShapeAnalysis_CanonicalRecognition
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from ..comun import solido as S
from ..encaja.malla import unir_nodos
from .model import DirectionView, Features, Hole, Notice, Text
from .part import ANGLE, TOLERANCE, manifold

UPS = ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, -1.0))
SAME = 5e-3                        # mm: two axes, radii or heights closer than this are the same
OFF = 2 * TOLERANCE                # mm a ray starts away from its wall: more than the mesh can stick out of it
FLAT = 1e-4                        # |normal · up| under it is vertical, and over 1 − it horizontal
FACING = 0.94                      # two walls face each other if they are less than 20° from parallel
CORNER = 0.15                      # rad: less than this between two faces is not a corner (the mesh turns up to ANGLE)
CHAMFER_MAX = 5.0                  # mm in plan: a wider slope is a slope
NEAR = 0.5                         # mm from where the part says it has a thread or a fit to its hole
SAMPLES = 25                       # the longest side of a sampled triangle is the diagonal of the part between this, but for slivers
PER_FACE, RAYS = (40, 200), 6000   # least and most rays along the normal of each face, spread by area, and how many in all: of two
#                                    walls that face each other both send theirs, so the small one is looked at closely
# Coarse pitches of ISO 261, for when the table of cutting data is not there: tap drill = nominal − pitch
PITCH = {"M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "M5": 0.8, "M6": 1.0}


# ------------------------------------------------------------------------------------------------------------------ the mesh, by faces
class _Face:
    """A face and what it is: some CADs write everything as NURBS, and a cylinder written so is still a cylinder."""

    def __init__(self, face):
        self.face = face
        self.surface = BRepAdaptor_Surface(face)
        self.type = self.surface.GetType()
        self.reversed = face.Orientation() == TopAbs_REVERSED
        self.exact, self.recognised = None, False                           # gp_Cylinder or gp_Cone, if it is one
        if self.type == GeomAbs_Cylinder:
            self.exact = self.surface.Cylinder()
        elif self.type == GeomAbs_Cone:
            self.exact = self.surface.Cone()
        elif self.type not in (GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus):
            self._recognise()

    def _recognise(self):
        look, best = ShapeAnalysis_CanonicalRecognition(self.face), SAME
        for kind, asks, made in ((GeomAbs_Plane, look.IsPlane, gp_Pln()), (GeomAbs_Cylinder, look.IsCylinder, gp_Cylinder()),
                                 (GeomAbs_Cone, look.IsCone, gp_Cone())):
            look.ClearStatus()
            if asks(SAME, made) and look.GetGap() < best - 1e-9:                                 # a narrow strip of cylinder is almost flat
                self.type, self.exact, self.recognised, best = kind, made, True, look.GetGap()

    def normals(self, points: np.ndarray, n: np.ndarray) -> np.ndarray:
        """Those of the surface where its triangles, of normals n, have their middle: the mesh of a NURBS has slivers that lean."""
        axis = np.array(self.exact.Axis().Direction().Coord())
        if self.type == GeomAbs_Plane:
            out = np.broadcast_to(axis, n.shape)
        else:
            out = points - np.array(self.exact.Axis().Location().Coord())
            out = out - np.outer(out @ axis, axis)
            out /= np.linalg.norm(out, axis=1)[:, None]
            if self.type == GeomAbs_Cone:
                half = self.exact.SemiAngle()
                out = out * math.cos(half) - axis * math.sin(half)
        return np.where((np.einsum("ij,ij->i", out, n) < 0)[:, None], -out, out)


    def upright(self) -> list:
        """The axes of the part this free surface goes along everywhere, as the wall of a pocket drawn with an ellipse or a spline. It is
        asked of the surface itself, on a grid of its own coordinates: the triangles of its mesh lean ten times FLAT."""
        if self.exact is not None or self.type in (GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus):
            return []
        u0, u1, v0, v1 = BRepTools.UVBounds_s(self.face)
        look = [BRepLProp_SLProps(self.surface, float(u), float(v), 1, 1e-7) for u in np.linspace(u0, u1, 41) for v in np.linspace(v0, v1, 9)]
        n = np.array([p.Normal().Coord() for p in look if p.IsNormalDefined()])
        return [k for k in range(3) if len(n) and np.abs(n[:, k]).max() < FLAT]


class _Body:
    """The solid with its mesh; each triangle knows its face."""

    def __init__(self, shape):
        copy = BRepBuilderAPI_Copy(shape, True, False).Shape()
        BRepMesh_IncrementalMesh(copy, TOLERANCE, False, ANGLE, False)
        self.faces, nodes, tris, owner, n = [], [], [], [], 0
        for f in S._todas(copy, TopAbs_FACE):
            face, loc = TopoDS.Face_s(f), TopLoc_Location()
            mesh = BRep_Tool.Triangulation_s(face, loc)
            if mesh is None:
                continue
            info, t = _Face(face), loc.Transformation()
            nodes.append(np.array([mesh.Node(i).Transformed(t).Coord() for i in range(1, mesh.NbNodes() + 1)]))
            tri = np.array([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)], dtype=np.int64) - 1 + n
            tris.append(tri[:, ::-1] if info.reversed else tri)
            owner.append(np.full(len(tri), len(self.faces)))
            self.faces.append(info)
            n += len(nodes[-1])
        v, group = unir_nodos(np.concatenate(nodes))
        self.v, tri, self.owner = v, group[np.concatenate(tris)], np.concatenate(owner)
        cross = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
        size = np.linalg.norm(cross, axis=1)
        good = size > 1e-12
        self.tri, self.owner, self.area, self.n = tri[good], self.owner[good], size[good] / 2, cross[good] / size[good, None]
        for k, f in enumerate(self.faces):
            if f.recognised:
                mine = self.owner == k
                self.n[mine] = f.normals(v[self.tri[mine]].mean(axis=1), self.n[mine])
            for along in f.upright():
                mine = np.flatnonzero(self.owner == k)
                self.n[mine, along] = 0.0
                self.n[mine] /= np.linalg.norm(self.n[mine], axis=1)[:, None]
        self.plane = np.array([f.type == GeomAbs_Plane for f in self.faces])[self.owner]
        self.solid = manifold(shape)
        self.lo, self.hi = v.min(axis=0), v.max(axis=0)
        self.far = float(np.linalg.norm(self.hi - self.lo)) + 1.0

    @functools.cached_property
    def samples(self) -> tuple:
        """(points, normals, areas, triangle of each): the triangles cut by their longest side until none is long and large."""
        longest = (self.far - 1.0) / SAMPLES
        t, of, done = self.v[self.tri], np.arange(len(self.tri)), []
        while len(t):
            sides = np.linalg.norm(t - np.roll(t, -1, axis=1), axis=2)
            size = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2
            k, small = sides.argmax(axis=1), (sides.max(axis=1) <= longest) | (size <= longest ** 2 / 8)
            done.append((t[small], of[small]))
            t, of, k = t[~small], of[~small], k[~small]
            i = np.arange(len(t))
            a, b, c = t[i, k], t[i, (k + 1) % 3], t[i, (k + 2) % 3]
            mid = (a + b) / 2
            t, of = np.concatenate([np.stack([a, mid, c], 1), np.stack([mid, b, c], 1)]), np.concatenate([of, of])
        t, of = np.concatenate([x for x, _ in done]), np.concatenate([x for _, x in done])
        area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2
        return t.mean(axis=1), self.n[of], area, of

    @functools.cached_property
    def edges(self) -> tuple:
        """(n × 2 vertices, a triangle, the other) of the edges between two faces."""
        e = np.sort(self.tri[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
        of = np.repeat(np.arange(len(self.tri)), 3)
        order = np.lexsort((e[:, 1], e[:, 0]))
        e, of = e[order], of[order]
        pair = np.flatnonzero(np.all(e[1:] == e[:-1], axis=1))
        pair = pair[self.owner[of[pair]] != self.owner[of[pair + 1]]]
        return e[pair], of[pair], of[pair + 1]

    def apart(self, edges: np.ndarray, triangles: np.ndarray) -> np.ndarray:
        """The vertex of each triangle that is not on its edge."""
        return self.tri[triangles].sum(axis=1) - edges.sum(axis=1)

    def free(self, points, up) -> np.ndarray:
        """Which of the points have nothing over them."""
        far = np.asarray(up) * 2 * self.far
        return np.array([not self.solid.ray_cast(p, p + far) for p in points], dtype=bool)

    @functools.cached_property
    def few(self) -> np.ndarray:
        """Some samples of each face, spread by area."""
        _, _, area, of = self.samples
        most = min(max(RAYS // len(self.faces), PER_FACE[0]), PER_FACE[1])
        face = self.owner[of]
        out = []
        for i in np.split(np.argsort(face, kind="stable"), np.cumsum(np.bincount(face, minlength=len(self.faces)))[:-1]):
            if len(i) > most:
                so_far = np.cumsum(area[i])
                i = i[np.unique(np.searchsorted(so_far, (np.arange(most) + 0.5) / most * so_far[-1]))]
            out.append(i)
        return np.concatenate(out)

    def thickness(self, side: int) -> np.ndarray:
        """From each sample to the wall that faces it, through the air (1) or the part (−1); inf if none does or it was not looked at.
        Less than OFF is not seen: `manifold` may have a finer mesh than this one."""
        p, n, _, _ = self.samples
        out = np.full(len(p), np.inf)
        for i in self.few:
            d = side * n[i]
            for reach in (self.far / 16, self.far / 4, self.far):                                # a slanted long ray costs six short ones
                hits = self.solid.ray_cast(p[i] + OFF * d, p[i] + (OFF + reach) * d)
                if hits:
                    if -side * float(np.dot(hits[0].normal, d)) > FACING:
                        out[i] = hits[0].distance * reach + OFF
                    break
        return out

    @functools.cached_property
    def across(self) -> np.ndarray:
        return self.thickness(1)

    def visible(self, up) -> np.ndarray:
        """Which samples a vertical tool can touch."""
        p, n, _, _ = self.samples
        out = n @ np.asarray(up) > -FLAT
        out[out] = self.free(p[out] + OFF * n[out], up)
        return out


# ------------------------------------------------------------------------------------------------------------------ holes
def _canonical(axis) -> np.ndarray:
    a = np.asarray(axis, dtype=float)
    return a if a[np.abs(a).argmax()] > 0 else -a


def _frame(axis) -> np.ndarray:
    """Rows x, y, axis."""
    x = np.eye(3)[np.abs(axis).argmin()]
    x = x - axis * (x @ axis)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(axis, x), axis])


class _Round:
    """Concave cylinder faces of the same axis and radius that touch along it."""

    def __init__(self, body: _Body, axis, centre, r: float, tris: np.ndarray):
        self.body, self.axis, self.centre, self.r, self.tris = body, axis, centre, r, tris
        h = (body.v[body.tri[tris]] - centre) @ axis
        self.lo, self.hi = float(h.min()), float(h.max())
        self.stack = None

    def at(self, h: float) -> np.ndarray:
        return self.centre + self.axis * h

    def turn(self) -> float:
        """Degrees of the circle it has at some height."""
        x, y, _ = _frame(self.axis)
        p = self.body.v[self.body.tri[self.tris]] - self.centre
        angle = np.degrees(np.arctan2(p @ y, p @ x))
        middle = angle[:, :1]
        rel = (angle - middle + 180) % 360 - 180
        seen = np.zeros(720, dtype=bool)
        for start, end in zip(middle[:, 0] + rel.min(axis=1), middle[:, 0] + rel.max(axis=1)):
            seen[np.arange(math.ceil(start * 2 - 1e-6), math.floor(end * 2 + 1e-6) + 1) % 720] = True
        return float(seen.sum()) / 2

    def material(self, lo: float, hi: float, r: float) -> float:
        """How much material (mm³) there is in the coaxial cylinder of radius r between two heights."""
        import manifold3d
        x, y, z = _frame(self.axis)
        c = manifold3d.Manifold.cylinder(hi - lo, r, r, 48)
        m = np.column_stack([np.stack([x, y, z], axis=1), self.at(lo)])
        return float((c.transform(m) ^ self.body.solid).volume())

    def empty(self) -> bool:
        r = max(self.r - OFF, 0.9 * self.r)
        return self.material(self.lo, self.hi, r) < 1e-3 * math.pi * r * r * (self.hi - self.lo)

    def clear(self, side: int) -> bool:
        """Nothing in the way of a tool of its diameter coming from that side."""
        a, b = (self.hi, self.hi + self.body.far) if side > 0 else (self.lo - self.body.far, self.lo)
        r = 0.97 * self.r - OFF if self.r > 4 * OFF else 0.9 * self.r
        return self.material(a, b, r) < 1e-3 * math.pi * r * r

    def ends(self) -> dict:
        """{±1: "open" | "flat" | "cone" | "round"}: where the surface goes at each end, outwards or towards the axis."""
        body, (e, i, j) = self.body, self.body.edges
        mine = np.zeros(len(body.tri), dtype=bool)
        mine[self.tris] = True
        rim = mine[i] != mine[j]
        e, other = e[rim], np.where(mine[i[rim]], j[rim], i[rim])
        middle = body.v[e].mean(axis=1) - self.centre
        h = middle @ self.axis
        radial = middle - np.outer(h, self.axis)
        away = np.einsum("ij,ij->i", body.v[body.apart(e, other)] - self.centre - middle, radial) / np.linalg.norm(radial, axis=1)
        inwards = away < -1e-4
        out = {}
        for side in (1, -1):
            types = {body.faces[k].type for k in body.owner[other[inwards & ((self.hi - h < h - self.lo) == (side > 0))]]}
            out[side] = "open" if not types else "cone" if GeomAbs_Cone in types else "flat" if types == {GeomAbs_Plane} else "round"
        return out


def _cylinders(body: _Body) -> tuple:
    """([_Round] of a whole turn and empty inside, [_Round] that are not) from the concave cylinder faces."""
    found: list = []
    for k, f in enumerate(body.faces):
        if f.type != GeomAbs_Cylinder:
            continue
        c = f.exact
        axis = _canonical(c.Axis().Direction().Coord())
        p = np.array(c.Axis().Location().Coord())
        tris = np.flatnonzero(body.owner == k)
        if not len(tris):
            continue
        t = body.v[body.tri[tris[0]]].mean(axis=0) - p
        if (t - axis * (t @ axis)) @ body.n[tris[0]] > 0:
            continue                                                                             # convex: a boss
        found.append((axis, p - axis * (p @ axis), c.Radius(), tris))
    groups: list = []
    for axis, centre, r, tris in found:
        for g in groups:
            if g[0] @ axis > 1 - 1e-8 and np.linalg.norm(g[1] - centre) < SAME and abs(g[2] - r) < SAME:
                g[3].append(tris)
                break
        else:
            groups.append((axis, centre, r, [tris]))
    whole, partial = [], []
    for axis, centre, r, pieces in groups:
        runs = sorted((_Round(body, axis, centre, r, t) for t in pieces), key=lambda x: x.lo)
        joined = [runs[0]]
        for x in runs[1:]:
            if x.lo <= joined[-1].hi + SAME:
                joined[-1] = _Round(body, axis, centre, r, np.concatenate([joined[-1].tris, x.tris]))
            else:
                joined.append(x)
        for x in joined:
            (whole if x.turn() >= 359.5 and x.empty() else partial).append(x)
    return whole, partial


def _stacks(body: _Body, rounds: list) -> list:
    """The lists of coaxial ones that touch, straight or through a cone."""
    cones = []
    for k, f in enumerate(body.faces):
        if f.type == GeomAbs_Cone:
            c = f.exact
            axis, p = _canonical(c.Axis().Direction().Coord()), np.array(c.Axis().Location().Coord())
            h = body.v[body.tri[body.owner == k]] @ axis
            if h.size:
                cones.append((axis, p - axis * (p @ axis), float(h.min()), float(h.max())))
    out: list = []
    for x in sorted(rounds, key=lambda x: x.lo):
        for s in out:
            y = s[-1]
            same = y.axis @ x.axis > 1 - 1e-8 and np.linalg.norm(y.centre - x.centre) < SAME
            if same and (abs(x.lo - y.hi) < SAME or any(a @ x.axis > 1 - 1e-8 and np.linalg.norm(c - x.centre) < SAME
                                                        and abs(lo - y.hi) < SAME and abs(hi - x.lo) < SAME for a, c, lo, hi in cones)):
                s.append(x)
                break
        else:
            out.append([x])
    return out


def _es(x: float) -> str:
    return f"{x:.4g}".replace(".", ",")


def _r(v, n: int = 4):
    return tuple(round(float(x), n) + 0.0 for x in v)


def _holes(body: _Body, rounds: list, warnings: list) -> list:
    out = []
    for stack in _stacks(body, rounds):
        ends = [x.ends() for x in stack]
        reach = [{s: e[s] == "open" and x.clear(s) for s in (1, -1)} for x, e in zip(stack, ends)]
        forced = [s for r in reach for s in (1, -1) if r[s] and not r[-s]]
        for x, e, r in zip(stack, ends, reach):
            side = 1 if r[1] and not r[-1] else -1 if r[-1] and not r[1] else forced[0] if forced else 1
            if not r[1] and not r[-1]:
                side = 1 if e[1] == "open" else -1 if e[-1] == "open" else 1
            bottom = e[-side]
            h = Hole(id="", position=_r(x.at(x.hi if side > 0 else x.lo)), axis=_r(x.axis * side, 6), d_mm=round(2 * x.r, 4),
                     depth_mm=round(x.hi - x.lo, 4), through=r[1] and r[-1], bottom="flat" if bottom == "round" else bottom,
                     stack=str(id(stack)) if len(stack) > 1 else None)
            if not (r[1] or r[-1]):
                h.note = Text("No tool gets to it in a straight line.", "Ninguna herramienta llega a él en línea recta.")
                warnings.append(Notice("hole_out_of_reach", "warning", Text(
                    f"No tool gets to the Ø{h.d_mm:g} hole in a straight line.", f"Ninguna herramienta llega en línea recta al agujero "
                                                                                 f"de Ø{_es(h.d_mm)}."),
                    h.position))
            elif e[1] == e[-1] == "open" and not h.through:
                h.note = Text("Open at both ends, but it can only be made from one: the part itself is in the way of the other.",
                              "Abierto por los dos lados, pero solo se puede hacer por uno: por el otro estorba la propia pieza.")
            if bottom == "round":
                warnings.append(Notice("hole_bottom_round", "info", Text(
                    f"The bottom of the Ø{h.d_mm:g} hole is rounded: a flat tool leaves it square.",
                    f"El fondo del agujero de Ø{_es(h.d_mm)} es redondeado: una fresa plana lo deja recto."), h.position))
            if np.abs(x.axis).max() < 1 - 1e-6:
                warnings.append(Notice("hole_slanted", "warning", Text(
                    f"The Ø{h.d_mm:g} hole is slanted: the part has to be tilted to make it.",
                    f"El agujero de Ø{_es(h.d_mm)} está inclinado: para hacerlo hay que inclinar la pieza."), h.position))
            out.append(h)
    out.sort(key=lambda h: (tuple(-round(a, 3) for a in h.axis[::-1]), tuple(round(p, 2) for p in h.position[::-1]), -h.d_mm))
    names: dict = {}
    for i, h in enumerate(out, 1):
        h.id = f"h{i}"
        if h.stack is not None:
            h.stack = names.setdefault(h.stack, f"k{len(names) + 1}")
    return out


# ------------------------------------------------------------------------------------------------------------------ threads and fits
@functools.lru_cache(maxsize=1)
def tap_drills() -> dict:
    """{"M3": 2.5}: from cutting_data.json; without it, nominal − pitch."""
    try:
        data = json.loads((Path(__file__).parent / "data" / "cutting_data.json").read_text(encoding="utf-8"))
        return {r["id"]: float(r["tap_drill_mm"]) for r in data["threads"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {t: round(float(t[1:]) - p, 2) for t, p in PITCH.items()}


def _nominal(thread) -> float | None:
    try:
        return float(str(thread)[1:].split("x")[0]) if str(thread)[:1] == "M" else None
    except ValueError:
        return None


def _put(h: Hole, what: dict, warnings: list):
    if what.get("plain"):
        h.thread = h.fit = h.suggests = None
        return
    if what.get("fit"):
        h.fit, h.thread, h.suggests = str(what["fit"]), None, None
    if not what.get("thread"):
        return
    h.thread, h.fit, h.suggests = str(what["thread"]), None, None
    nominal, drill = _nominal(h.thread), tap_drills().get(h.thread)
    if nominal is None or drill is None:
        warnings.append(Notice("thread_unknown", "warning", Text(
            f"{h.thread} is not in the table of threads: its drill cannot be checked.",
            f"{h.thread} no está en la tabla de roscas: no se puede comprobar su broca."), h.position))
    # from what the drill of cut threads leaves (less a tenth of a pitch) to what leaves the thread with half its depth
    elif not drill - 0.1 * (nominal - drill) - 0.01 <= h.d_mm <= nominal - 0.45 * (nominal - drill):
        warnings.append(Notice("thread_does_not_fit", "warning", Text(
            f"{h.thread} needs a hole of about Ø{drill:g} and this one is Ø{h.d_mm:g}.",
            f"{h.thread} pide un agujero de unos Ø{_es(drill)} y este es de Ø{_es(h.d_mm)}."), h.position))


def _annotate(holes: list, declared: dict, annotations: dict, warnings: list):
    for h in holes:
        near = [(abs(d - h.d_mm), t) for t, d in tap_drills().items() if abs(d - h.d_mm) <= 0.06]
        h.suggests = min(near)[1] if near else None
    for at, what in declared.items():
        at, best = np.asarray(at, dtype=float), None
        for h in holes:
            start = np.asarray(h.position)
            d = min(np.linalg.norm(start - at), np.linalg.norm(start - h.depth_mm * np.asarray(h.axis) - at))
            if d <= NEAR and (best is None or d < best[0] - 1e-6):
                best = (d, h)
        if best is None:
            what_en = what.get("thread") or what.get("fit") or "?"
            warnings.append(Notice("declared_not_found", "warning", Text(
                f"The part says it has {what_en} at a place where there is no hole.",
                f"La pieza dice que lleva {what_en} en un sitio donde no hay agujero."), _r(at)))
        else:
            _put(best[1], what, warnings)
    by_id = {h.id: h for h in holes}
    for ident, what in annotations.items():
        if ident in by_id:
            _put(by_id[ident], what, warnings)
        else:
            warnings.append(Notice("annotation_without_hole", "warning", Text(
                f"What you noted for the hole {str(ident)[:40]} is not used: this part has no such hole.",
                f"Lo que apuntaste del agujero {str(ident)[:40]} no se usa: esta pieza no lo tiene.")))


# ------------------------------------------------------------------------------------------------------------------ the six directions
def _section(points: np.ndarray):
    """The union of triangles given in plan (n × 3 × 2)."""
    import manifold3d
    x = points[:, 1] - points[:, 0]
    y = points[:, 2] - points[:, 0]
    turned = x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0] < 0
    points = points.copy()
    points[turned] = points[turned][:, ::-1]
    return manifold3d.CrossSection([p for p in points], manifold3d.FillRule.Positive)


def _floors(body: _Body, up) -> tuple:
    """([{"z", "area_mm2"}] of what is seen, mm² of floor that something covers)."""
    import manifold3d
    m = _frame(np.asarray(up))
    flat = body.plane & (body.n @ m[2] > 1 - 1e-8)
    if not flat.any():
        return [], 0.0
    pts = body.v[body.tri[flat]] @ m.T
    z = pts[:, :, 2].mean(axis=1)
    turned = body.solid.transform(np.column_stack([m, np.zeros(3)]))
    out, covered = [], 0.0
    for top in _levels(z):
        mine = np.abs(z - top) < SAME
        region = _section(pts[mine][:, :, :2])
        above = turned.trim_by_plane((0, 0, 1), top + SAME)
        if not above.is_empty():
            shadow = manifold3d.CrossSection(above.project().to_polygons(), manifold3d.FillRule.Positive)
            seen = (region - shadow).area()
        else:
            seen = region.area()
        whole = float(region.area())
        covered += max(whole - seen, 0.0)
        if seen > max(1e-3 * whole, 1e-2):
            out.append({"z": round(float(top), 4) + 0.0, "area_mm2": round(float(seen), 3)})
    return out, covered


def _levels(z: np.ndarray) -> list:
    out: list = []
    for h in sorted(z.tolist(), reverse=True):
        if not out or out[-1] - h > SAME:
            out.append(h)
    return out


def _free_curve_radius(f: _Face, up) -> float | None:
    """The smallest internal radius of a vertical wall that is neither plane nor cylinder, on a grid of its own coordinates."""
    u0, u1, v0, v1 = BRepTools.UVBounds_s(f.face)
    best = None
    for u in np.linspace(u0, u1, 41):
        for v in (0.25 * v0 + 0.75 * v1, 0.5 * (v0 + v1)):
            p = BRepLProp_SLProps(f.surface, float(u), float(v), 2, 1e-7)
            if not p.IsNormalDefined() or not p.IsCurvatureDefined():
                continue
            for k in (p.MaxCurvature(), p.MinCurvature()):
                k = -k if f.reversed else k
                if k > 1e-6 and (best is None or 1 / k < best):
                    best = 1 / k
    return best


def _corners(body: _Body, up, seen: np.ndarray, in_holes: np.ndarray) -> float | None:
    """The smallest vertical internal corner that can be seen from there, leaving the holes out."""
    of = body.samples[3]
    radii = []
    walls = np.abs(body.n @ up) < FLAT
    for k, f in enumerate(body.faces):
        mine = body.owner == k
        if f.type == GeomAbs_Plane or not mine.any() or not walls[mine].all() or in_holes[mine].any() or not seen[mine[of]].any():
            continue
        if f.type == GeomAbs_Cylinder:
            c = f.exact
            t = np.flatnonzero(mine)[0]
            if (body.v[body.tri[t]].mean(axis=0) - np.array(c.Axis().Location().Coord())) @ body.n[t] < 0:
                radii.append(c.Radius())
        else:
            r = _free_curve_radius(f, up)
            if r is not None:
                radii.append(r)
    e, i, j = body.edges
    n1, n2, along = body.n[i], body.n[j], body.v[e[:, 1]] - body.v[e[:, 0]]
    sharp = walls[i] & walls[j] & ~in_holes[i] & ~in_holes[j] & (np.einsum("ij,ij->i", n1, n2) < math.cos(CORNER))
    sharp &= np.abs(along @ up) > 0.999 * np.linalg.norm(along, axis=1)
    sharp &= np.einsum("ij,ij->i", body.v[body.apart(e, i)] - body.v[e[:, 0]], n2) > 1e-9              # it bends towards the outside
    if sharp.any():
        out = n1[sharp] + n2[sharp]
        out /= np.maximum(np.linalg.norm(out, axis=1), 0.1)[:, None]
        if body.free(body.v[e[sharp]].mean(axis=1) + OFF * out, up).any():
            return 0.0
    return round(float(min(radii)), 4) if radii else None


def _chamfers(body: _Body, up, seen: np.ndarray, drilled: np.ndarray) -> list:
    """Narrow slopes between two heights, all the same width: planes and cones."""
    of, found = body.samples[3], {}
    for k, f in enumerate(body.faces):
        if f.type not in (GeomAbs_Plane, GeomAbs_Cone):
            continue
        mine = body.owner == k
        if not mine.any() or drilled[mine].any() or not seen[mine[of]].any():
            continue
        h, slope = body.v[body.tri[mine]] @ up, float(np.average(body.n[mine] @ up, weights=body.area[mine]))
        tilt = math.acos(min(max(slope, -1.0), 1.0))                                              # from the horizontal
        if f.type == GeomAbs_Cone:
            if slope < 0 or abs(np.asarray(f.exact.Axis().Direction().Coord()) @ up) < 1 - 1e-6:
                continue
            tilt = math.pi / 2 - abs(f.exact.SemiAngle())
        if not 0.08 <= math.cos(tilt) <= 0.997:
            continue
        e, i, j = body.edges
        rim = body.v[e[(body.owner[i] == k) | (body.owner[j] == k)]] @ up
        if np.minimum(rim - h.min(), h.max() - rim).max() > SAME:                                 # its edges are not level
            continue
        width = float(np.ptp(h)) / math.tan(tilt)
        length = float(body.area[mine].sum()) / (float(np.ptp(h)) / math.sin(tilt))
        if width > CHAMFER_MAX or (f.type == GeomAbs_Plane and length < width):
            continue
        key = (round(width, 2), round(90 - math.degrees(tilt), 1))
        found[key] = found.get(key, 0.0) + length
    return [{"width_mm": w, "angle_deg": a, "length_mm": round(n, 2)} for (w, a), n in sorted(found.items())]


def _view(body: _Body, up, seen: np.ndarray, in_holes: np.ndarray, drilled: np.ndarray) -> DirectionView:
    u = np.asarray(up)
    _, n, area, of = body.samples
    slope = n @ u
    floors, covered = _floors(body, up)
    level = body.plane[of] & (slope > 1 - 1e-8)
    hidden = covered + float(area[~seen & ~level].sum())
    freeform = float(area[seen & (slope > FLAT) & ~level & ~drilled[of]].sum())
    walls = seen & (np.abs(slope) < FLAT) & ~in_holes[of]
    gap = float(body.across[walls].min(initial=math.inf))
    return DirectionView(up=tuple(up), floors=floors, hidden_mm2=round(hidden, 3), freeform_mm2=round(freeform, 3),
                         min_corner_radius_mm=_corners(body, u, seen, in_holes), min_gap_mm=round(gap, 3) if gap < math.inf else None,
                         chamfers=_chamfers(body, u, seen, drilled))


# ------------------------------------------------------------------------------------------------------------------ all of it
def _nobody(body: _Body, seen: list) -> tuple:
    """(mm², the point nearest to their middle) of the samples none of those sees; (0.0, None) if they are all seen."""
    p, _, area, _ = body.samples
    hidden = ~np.any(seen, axis=0)
    total = float(area[hidden].sum())
    if total < 1e-2:
        return 0.0, None
    q = p[hidden]
    middle = np.average(q, axis=0, weights=area[hidden])
    return round(total, 3), _r(q[np.linalg.norm(q - middle, axis=1).argmin()])


def hidden_from(shape, ups: list) -> tuple:
    """(mm² of the surface that no tool coming from any of those directions touches, a point of it): (0.0, None) if they reach it all."""
    body = _Body(shape)
    return _nobody(body, [body.visible(u) for u in ups])


def find(shape, declared: dict | None = None, annotations: dict | None = None) -> Features:
    """`declared`: {position: {"thread" | "fit"}} of the library part. `annotations`: {hole id: …} of the person, who has the last word."""
    body, warnings = _Body(shape), []
    whole, partial = _cylinders(body)
    holes = _holes(body, whole, warnings)
    _annotate(holes, declared or {}, annotations or {}, warnings)
    for x in partial:
        if x.turn() > 200 and x.empty():
            warnings.append(Notice("round_with_gap", "info", Text(
                f"The Ø{2 * x.r:.4g} circle is not whole: it is cut as a contour, not as a hole.",
                f"El círculo de Ø{_es(2 * x.r)} no está entero: se corta como contorno, no como agujero."), _r(x.at(x.hi))))
    in_holes = np.zeros(len(body.tri), dtype=bool)
    for x in whole:
        in_holes[x.tris] = True
    drilled = _points(body, whole)
    seen = [body.visible(u) for u in UPS]
    views = [_view(body, u, s, in_holes, drilled) for u, s in zip(UPS, seen)]
    area, at = _nobody(body, seen)
    if at is not None:
        warnings.append(Notice("unreachable", "warning", Text(
            f"{area:.1f} mm² of the part cannot be seen from any side: a three axis machine cannot make it as it is.",
            f"Hay {str(round(area, 1)).replace('.', ',')} mm² de la pieza que no se ven desde ningún lado: una máquina de tres ejes no "
            f"puede hacerla así."), at))
    wall = float(body.thickness(-1).min())
    m = S.medidas(shape)
    return Features(box_min=tuple(m["box_mm"]["min"]), box_max=tuple(m["box_mm"]["max"]), volume_mm3=m["volume_mm3"],
                    area_mm2=m["area_mm2"], holes=holes, views=views,
                    min_wall_mm=round(wall, 3) if wall < math.inf else None, warnings=warnings)


def _points(body: _Body, rounds: list) -> np.ndarray:
    """The triangles of the cones that close a hole: the drill makes them."""
    out = np.zeros(len(body.tri), dtype=bool)
    for k, f in enumerate(body.faces):
        if f.type != GeomAbs_Cone:
            continue
        c, mine = f.exact, body.owner == k
        if not mine.any():
            continue
        axis, apex, h = _canonical(c.Axis().Direction().Coord()), np.array(c.Apex().Coord()), body.v[body.tri[mine]]
        if np.linalg.norm(h - apex, axis=2).min() > SAME:
            continue
        for x in rounds:
            off = apex - x.centre
            if x.axis @ axis > 1 - 1e-8 and np.linalg.norm(off - axis * (off @ axis)) < SAME:
                heights = (h - x.centre) @ x.axis
                if abs(heights.max() - x.lo) < SAME or abs(heights.min() - x.hi) < SAME:
                    out |= mine
    return out
