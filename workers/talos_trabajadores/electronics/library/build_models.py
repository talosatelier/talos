"""Turns the solid of a part, a coloured STEP, into the `.glb` that the page draws:

    python build_models.py ID FILE.step [--thickness MM]

Millimetres, in the frame of the part: origin at the centre of the board, on its top face. The board is the biggest plate of that thickness.
Only models whose licence lets them be handed out, with its notice in `models/README.md`; the STEP does not go into the repository."""

from __future__ import annotations

import argparse
import json
import struct
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
MOST_BYTES = 1_000_000                                              # what the repository takes in one file


def faces(file: Path):
    """(face, colour) of the whole file, each where it goes."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Quantity import Quantity_Color
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDF import TDF_Label, TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

    doc = TDocStd_Document(TCollection_ExtendedString("xcaf"))
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    if reader.ReadFile(str(file)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise SystemExit("the STEP cannot be read")
    shapes, colours = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    def colour(of, inherited):
        c = Quantity_Color()
        for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
            if colours.GetColor(of, kind, c):
                return (c.Red(), c.Green(), c.Blue())               # linear, as glTF wants it
        return inherited

    def walk(label, where, inherited):
        inherited = colour(XCAFDoc_ShapeTool.GetShape_s(label), inherited)
        if XCAFDoc_ShapeTool.IsReference_s(label):
            real = TDF_Label()
            XCAFDoc_ShapeTool.GetReferredShape_s(label, real)
            yield from walk(real, where.Multiplied(XCAFDoc_ShapeTool.GetLocation_s(label)), inherited)
        elif XCAFDoc_ShapeTool.IsAssembly_s(label):
            inside = TDF_LabelSequence()
            XCAFDoc_ShapeTool.GetComponents_s(label, inside)
            for i in range(1, inside.Length() + 1):
                yield from walk(inside.Value(i), where, inherited)
        else:
            shape = XCAFDoc_ShapeTool.GetShape_s(label)
            solids = TopExp_Explorer(shape, TopAbs_SOLID)
            groups = []
            while solids.More():
                groups.append(solids.Current())
                solids.Next()
            for solid in groups or [shape]:
                own = colour(solid, inherited)
                each = TopExp_Explorer(solid, TopAbs_FACE)
                while each.More():
                    yield TopoDS.Face_s(each.Current().Moved(where)), colour(each.Current(), own)
                    each.Next()

    roots = TDF_LabelSequence()
    shapes.GetFreeShapes(roots)
    for i in range(1, roots.Length() + 1):
        yield from walk(roots.Value(i), TopLoc_Location(), (0.6, 0.6, 0.6))


def board_of(found: list, thickness: float) -> tuple:
    """Centre and top of the board: its two biggest flat faces that look up or down and are that far apart."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    flat = []
    for face, _ in found:
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(face, box, False, False)
        a, b, c, d, e, f = box.Get()
        if f - c < 1e-3:
            flat.append(((d - a) * (e - b), (a + d) / 2, (b + e) / 2, (c + f) / 2))
    flat.sort(reverse=True)
    _, x, y, z = flat[0]
    levels = sorted({round(z, 3)} | {round(g[3], 3) for g in flat[1:12] if g[0] > 0.8 * flat[0][0] and abs(abs(g[3] - z) - thickness) < 0.15})
    if len(levels) != 2:
        raise SystemExit(f"no board of {thickness} mm found: flat faces at {levels}")
    return x, y, levels[1]


def triangles(found: list, middle: tuple, deflection: float) -> dict:
    """colour → [positions, normals, indices]."""
    import cadquery as cq
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location
    out = defaultdict(lambda: ([], [], []))
    for face, colour in found:
        BRepMesh_IncrementalMesh(face, deflection, False, 0.5, False)
        where = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, where)
        if mesh is None:
            continue
        points = []
        for i in range(1, mesh.NbNodes() + 1):
            p = mesh.Node(i).Transformed(where.Transformation())
            points.append(cq.Vector(p.X() - middle[0], p.Y() - middle[1], p.Z() - middle[2]))
        normals = [cq.Vector() for _ in points]
        at, nor, idx = out[tuple(round(c, 3) for c in colour)]
        first = len(at)
        for i in range(1, mesh.NbTriangles() + 1):
            a, b, c = (n - 1 for n in mesh.Triangle(i).Get())
            if face.Orientation() == TopAbs_REVERSED:
                b, c = c, b
            across = (points[b] - points[a]).cross(points[c] - points[a])
            for n in (a, b, c):
                normals[n] += across
            idx += [first + a, first + b, first + c]
        at += [p.toTuple() for p in points]
        nor += [(n.normalized() if n.Length > 1e-12 else cq.Vector(0, 0, 1)).toTuple() for n in normals]
    return out


def glb(meshes: dict, name: str) -> bytes:
    data, views, accessors, primitives, materials = bytearray(), [], [], [], []

    def put(raw: bytes, target: int, count: int, kind: str, component: int, **more) -> int:
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw), "target": target})
        data.extend(raw + b"\0" * (-len(raw) % 4))
        accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": count, "type": kind, **more})
        return len(accessors) - 1

    for (r, g, b), (at, normals, idx) in sorted(meshes.items()):
        small = len(at) < 65536
        # Normals in one byte per axis (KHR_mesh_quantization): a third of the file
        packed = b"".join(struct.pack("<3bx", *(round(c * 127) for c in n)) for n in normals)
        views_n = {"buffer": 0, "byteOffset": len(data), "byteLength": len(packed), "byteStride": 4, "target": 34962}
        views.append(views_n)
        data.extend(packed)
        accessors.append({"bufferView": len(views) - 1, "componentType": 5120, "normalized": True, "count": len(normals), "type": "VEC3"})
        n = len(accessors) - 1
        p = put(struct.pack(f"<{3 * len(at)}f", *(c for q in at for c in q)), 34962, len(at), "VEC3", 5126,
                min=[struct.unpack("<f", struct.pack("<f", min(q[k] for q in at)))[0] for k in range(3)],
                max=[struct.unpack("<f", struct.pack("<f", max(q[k] for q in at)))[0] for k in range(3)])
        i = put(struct.pack(f"<{len(idx)}{'H' if small else 'I'}", *idx), 34963, len(idx), "SCALAR", 5123 if small else 5125)
        grey = max(r, g, b) - min(r, g, b) < 0.03 and 0.3 < r < 0.95
        gold = r > 0.5 and r > g > b * 1.5
        materials.append({"pbrMetallicRoughness": {"baseColorFactor": [r, g, b, 1], "metallicFactor": 0.8 if grey or gold else 0.0,
                                                   "roughnessFactor": 0.35 if grey or gold else 0.6}})
        primitives.append({"attributes": {"POSITION": p, "NORMAL": n}, "indices": i, "material": len(materials) - 1})
    head = json.dumps({"asset": {"version": "2.0", "generator": "TALOS build_models.py"}, "extensionsUsed": ["KHR_mesh_quantization"],
                       "extensionsRequired": ["KHR_mesh_quantization"], "scene": 0, "scenes": [{"nodes": [0]}],
                       "nodes": [{"mesh": 0, "name": name}], "meshes": [{"primitives": primitives}], "materials": materials,
                       "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(head) + 8 + len(data)) + struct.pack("<I4s", len(head), b"JSON") + head
            + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("id")
    a.add_argument("file", type=Path)
    a.add_argument("--thickness", type=float, default=1.6)
    x = a.parse_args()
    found = list(faces(x.file))
    middle = board_of(found, x.thickness)
    for deflection in (0.03, 0.06, 0.1, 0.2):                       # as fine as fits
        meshes = triangles(found, middle, deflection)
        made = glb(meshes, x.id)
        if len(made) <= MOST_BYTES:
            break
    else:
        raise SystemExit(f"{len(made)} bytes: it does not fit")
    (HERE / "models").mkdir(exist_ok=True)
    (HERE / "models" / f"{x.id}.glb").write_bytes(made)
    print(f"{x.id}.glb: {len(made)} bytes, {len(meshes)} colours, {sum(len(m[2]) for m in meshes.values()) // 3} triangles, {deflection} mm")
