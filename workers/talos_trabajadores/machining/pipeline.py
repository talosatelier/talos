"""From the request to the whole plan: reads the part, chooses setups and steps, moves the tool, simulates what is left after each step and
only then writes the G-code. Writes nothing on disk: `store.py` leaves the folder.

What makes it safe is the order. Each step starts from the material the simulation says there is, not from the one there should be; where
to touch off after a tool change comes from there too. If the simulation, or reading the G-code back, finds an error, or the plan itself
says that something is dangerous (a notice of level «error»), the plan is shown without a single file for the machine."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from manifold3d import Manifold
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GeomLib import GeomLib_IsPlanarSurface
from OCP.GProp import GProp_GProps

from . import VERSION, camotics, cutting, drawing, features, part, planner, post, setups, sheet, simulate, toolpath
from .model import Check, PartRef, Request, Text, to_json

FORMAT, INSPECT_FORMAT = "talos-machining-plan/1", "talos-machining-inspect/1"
BOX, EXACT = 0.02, 1e-5          # mm the box of the mesh may stray, which is twice what its points may; and, of the volume, what is rounding
PRECISE = 1e-6           # of the volume: without asking for it, OCCT is out by 0.9 % on a round part drawn with free-form faces
CHANGE_MIN = {"manual": 4.0, "atc": 0.2, "none": 0.0}      # ours, not measured: the plan says so
NOT_COVERED = (
    ("What the machine is really like: how stiff it is, its play, how much the tool runs out. The figures are a start, not a promise.",
     "Cómo es la máquina de verdad: su rigidez, sus holguras, lo que descentra la herramienta. Las cifras son un punto de partida."),
    ("Whether the block is held firmly enough. The simulation looks at whether the jaws or the clamps still have material to hold, and "
     "whether the tool hits them, not at how hard they hold nor whether the part slips.",
     "Si el bloque está bien agarrado. La simulación mira si a las mordazas o las bridas les queda material que sujetar, y si la "
     "herramienta choca con ellas, no con cuánta fuerza agarran ni si la pieza se mueve."),
    ("Vibration, how much the part or the tool bends, and heat.", "Vibraciones, cuánto se doblan la pieza o la herramienta, y calor."),
    ("Whether the zero is where the plan says: if X, Y or Z is set wrong, everything is cut in the wrong place.",
     "Si el cero está donde dice el plan: con X, Y o Z mal puestos, todo se corta fuera de su sitio."),
    ("Cables, hoses, table screws and anything else of the machine that is not in the plan.",
     "Cables, mangueras, tornillos de la mesa y cualquier otra cosa de la máquina que no está en el plan."),
    ("Whether the finished part is strong enough for the robot.", "Si la pieza acabada aguanta lo que le pide el robot."),
)
BLOCKED = Text("The simulation has found errors, and so there is no G-code: {n}. They are in the list of checks.",
               "La simulación ha encontrado errores y por eso no hay G-code: {n}. Están en la lista de comprobaciones.")


def inspect(ref: PartRef, project: Path) -> tuple:
    """(inspect.json, part.stl): what is seen of a part before asking for anything."""
    loaded = part.load(ref, project)
    found = features.find(loaded.shape, loaded.declared, {})
    found.warnings += loaded.notices
    drawn, holes = drawing.part_drawing_and_holes(loaded.shape, found)
    out = {"format": INSPECT_FORMAT, "name": loaded.name, "sha256": loaded.sha256, "features": found, "drawing": drawn, "holes": holes,
           "mass_g": {k: _mass(found.volume_mm3, m) for k, m in cutting.data()["materials"].items()}}
    return to_json(out), stl(part.manifold(loaded.shape))


def run(request: Request, project: Path, say=lambda phase, done=None, total=None: None) -> tuple:
    """(plan.json without `id` nor `made_at`, {path in its folder: bytes})."""
    how = post.mode(request.machine, request.tool_change)
    say("reading")
    loaded = part.load(request.part, project)
    if request.part.sha256 not in (None, loaded.sha256):            # «h2» would now be another hole
        raise part.fail("part_changed", "The part has changed since you looked at it: look at it again before planning.",
                        "La pieza ha cambiado desde que la miraste: vuelve a mirarla antes de hacer el plan.")
    say("features")
    found = features.find(loaded.shape, loaded.declared, request.annotations)
    say("planning")
    places = setups.choose(found, request.stock, request.machine, request.holding, loaded.shape, material=request.material, tools=request.tools)
    operations, tools, notices = planner.plan(found, request, places)
    notices = [*loaded.notices, *notices, *setups.notices(found, places, loaded.shape, material=request.material)]
    solid = part.manifold(loaded.shape)
    files, other = {"part.stl": stl(solid)}, _another(solid, loaded.shape, found)

    operations, paths, alone, checks, sim = _cut(request, places, operations, tools, solid, how, files, say)
    say("simulating")
    told = {h.id for h in found.holes if any(re.search(rf"\b{h.id}\b", n.text.en) for n in notices if n.level != "info")}
    checks += other + sim.leftover() + sim.holes(found.holes, told)
    if sim.leftover_max_mm <= simulate.SMALL:                       # what a jaw did not let one setup do, another did
        checks = [c for c in checks if (c.code, c.level) != ("clamp_in_the_way", "warning")]
    checks.sort(key=lambda c: ("error", "warning", "info").index(c.level))

    danger, written = _danger(notices, operations), []
    if not danger and not _errors(checks):
        say("writing")
        written = post.write(places, operations, paths, tools, request.machine, request.tool_change, loaded.name.en, alone)
        checks = [*_reread(written, request.machine, operations, paths), *checks]
    errors = _errors(checks)
    if errors:
        written = []
    say("second_opinion")
    last = places[-1]
    second = camotics.second_opinion(written, places, tools, sim.remaining_volume(),
                                     simulate.moved(sim.state(last), np.linalg.inv(np.array(last.matrix)))) if written else {
        "program": "camotics", "state": "failed", "volume_mm3": None, "expected_mm3": None,
        "text": Text("CAMotics has not been asked: there is no G-code to give it.", "No se ha preguntado a CAMotics: no hay G-code que darle.")}

    for f in written:
        files[f.file] = f.text.encode("ascii")
        for o in operations:
            if o.id in f.operations:
                o.files.append(f.file)
    materials = cutting.data()["materials"][request.material]
    plan = to_json({
        "format": FORMAT, "version": VERSION, "rules": post.RULES,
        "part": {"ref": request.part, "name": loaded.name, "solid": loaded.solid, "sha256": loaded.sha256, "volume_mm3": found.volume_mm3,
                 "box_mm": [b - a for a, b in zip(found.box_min, found.box_max)], "mass_g": _mass(found.volume_mm3, materials)},
        "request": request, "tools": tools, "features": found, "setups": places, "operations": operations, "notices": notices,
        "material": {"id": request.material, "name": materials["name"], "hazards": hazards(request.material)},
        "simulation": {"ok": not errors, "resolution_mm": sim.cell_mm, "checks": checks, "leftover_max_mm": sim.leftover_max_mm,
                       "gouge_max_mm": sim.gouge_max_mm, "results": [{"setup": s.id, "file": f"result-{s.id}.stl"} for s in places]},
        "second_opinion": second,
        "gcode": {"blocked": [*([Text(BLOCKED.en.format(n=errors), BLOCKED.es.format(n=errors))] if errors else []), *danger], "mode": how,
                  "files": [f.entry() for f in written]},
        "times": {k: sum(o.time[k] for o in operations) for k in ("cut", "rapid", "change", "total")},
        "not_covered": [Text(*t) for t in NOT_COVERED], "sources": sources(operations), "safety": [], "cost": None})
    plan["safety"], plan["cost"] = to_json(sheet.safety(plan)), to_json(sheet.cost(plan, request))
    tools_csv = sheet.tools_csv(plan)
    files["tools.csv"] = tools_csv.encode("utf-8") if isinstance(tools_csv, str) else tools_csv
    return plan, files


def _another(solid: Manifold, shape, found) -> list:
    """What is wrong with the mesh, if it is not the part: the moves and the simulation both come from it, so neither would notice. Its box
    and its volume against the exact ones of the solid. A chord leaves out, or puts in, two thirds of how far it strays, and only on what is
    curved."""
    import cadquery as cq
    shape, props = getattr(shape, "wrapped", shape), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props, PRECISE)
    low, high = np.reshape(solid.bounding_box(), (2, 3))
    box = float(max(np.abs(low - found.box_min).max(), np.abs(high - found.box_max).max()))
    faces = cq.Shape.cast(shape).Faces()
    curved = sum(f.Area() for f in faces if not GeomLib_IsPlanarSurface(BRep_Tool.Surface_s(f.wrapped), 1e-4).IsPlanar())
    volume = abs(solid.volume() - props.Mass())
    if box <= BOX and volume <= part.TOLERANCE * curved * 2 / 3 + EXACT * props.Mass():
        return []
    return [Check("mesh_differs", "error", cutting.text(
        "TALOS has not read this part well: the mesh it works with differs from it by {v} mm³, and by {b} mm in its size, so the simulation "
        "proves nothing. It is not something of the plan: export the part as STEP again from your CAD program and repeat the plan.",
        "TALOS no ha leído bien esta pieza: la malla con la que trabaja se aparta de ella {v} mm³, y {b} mm en su medida, así que la "
        "simulación no demuestra nada. No es cosa del plan: vuelve a exportar la pieza en STEP desde tu programa de CAD y repite el plan.",
        v=round(volume, 1), b=round(box, 2)), value_mm=round(box, 4))]


def _cut(request: Request, places: list, planned: list, tools: list, solid: Manifold, how: str, files: dict, say) -> tuple:
    """Each step in its order: its moves, from the material that is left, and what it leaves. A step with nothing to cut is taken out, and
    its tool change with it: who changes the tool, and where Z is touched off, is worked out on those that stay.
    ([Operation], {id: Toolpath}, {id: where to touch off if it is run on its own}, [Check], Simulator)"""
    low, high = setups.block(places)
    block = Manifold.cube([float(x) for x in high - low]).translate([float(x) for x in low])
    slots = {t.id: t.d_mm * cutting.parameters("rough", t, request.material, request.machine, request.mode)["ap_mm"]
             for t in tools if t.kind in cutting.NAMES}
    sim = simulate.Simulator(places, solid, block, tools, request.machine, slots=slots)
    by_id, setup_of = {t.id: t for t in tools}, {s.id: s for s in places}
    seen_from = {s.id: simulate.moved(solid, np.array(s.matrix)) for s in places}
    kept, paths, alone, checks, before = [], {}, {}, [], None       # `before`: the last step the machine has done
    for k, o in enumerate(planned):
        say("toolpaths", k, len(planned))
        s, tool = setup_of[o.setup], by_id[o.tool]
        path = toolpath.generate(o, s, tool, seen_from[s.id], sim.seen(s), planner.inside(o, planned))
        stays = bool(path.moves) or o.manual
        by_hand = {} if stays else {k: v for k, v in request.overrides.get(o.id, {}).items() if k.startswith(("ap_", "ae_", "leave_"))}
        checks += [_gone(o, by_hand)] if by_hand else []
        checks += [Check(n.code, n.level, n.text, o.id if stays else None, o.setup, n.at) for n in path.notices
                   if not (by_hand and n.code == "nothing_to_cut")]
        if stays:
            if path.moves:
                before = _change(o, before, s, tool, request.machine, how, sim, alone)
                o.path = f"paths/{o.id}.f32"
                files[o.path] = moves(path)
            checks += sim.run(o, path)
            o.time.update({"cut": 0.0, "rapid": 0.0, **(simulate.times(path, o, request.machine) if path.moves else {})})
            o.time["change"] = CHANGE_MIN[o.change]
            o.time["total"] = o.time["cut"] + o.time["rapid"] + o.time["change"] + o.time.get("manual", 0.0)
            kept.append(o)
            o.n, paths[o.id] = len(kept), path
        if k + 1 == len(planned) or planned[k + 1].setup != o.setup:
            files[f"result-{s.id}.stl"] = sim.result_mesh(s)
    return kept, paths, alone, checks, sim


def _gone(o, by_hand: dict) -> Check:
    """A step the person has changed, and that has nothing to cut with what they wrote: it is out of the plan, and its warnings with it."""
    names = [cutting.NAME.get(k, (k, k)) for k in by_hand]
    values = [cutting.text("{n} {v}", "{n} {v}", n=Text(*n), v=v) for n, v in zip(names, by_hand.values())]
    return Check("nothing_to_cut", "warning", cutting.text(
        "The step «{step}» is no longer in the plan: with what you wrote in it ({what}) it finds nothing to cut, and what it had to take off is "
        "left for the next ones. Go back to the calculated value, and make the plan again.",
        "El paso «{step}» ya no está en el plan: con lo que escribiste en él ({what}) no encuentra nada que cortar, y lo que tenía que quitar "
        "queda para los siguientes. Vuelve al valor calculado y genera el plan otra vez.", step=o.title,
        what=Text(", ".join(v.en for v in values), ", ".join(v.es for v in values))), None, o.setup)


def _change(o, before, s, tool, machine, how: str, sim, alone: dict):
    """What is done at the machine before this step: the tool, and the zero if it opens a setup. Returns the step."""
    begins = before is None or before.setup != o.setup
    o.change = "none" if before is not None and before.tool == o.tool else "atc" if how == "m6" and machine.atc else "manual"
    o.change_steps = []
    if how == "split":
        alone[o.id] = _measured(sim.touch(s, tool), s)
        o.touch = alone[o.id] if begins or o.change != "none" else None
    if begins:
        s.zero = planner.zero_steps(s, tool, machine, o.touch, how)
    if o.change != "none":
        o.change_steps = planner.change_steps(o, before, s, tool, machine, o.touch, how)
    return o


def _measured(touch: dict | None, s) -> dict | None:
    """With a raw face on top after a flip (`by_height`), that face is as high as the block really is, not as the plan supposes:
    `measure_mm` is the height supposed, and the Z to write is `z_mm` plus what the block measures over it."""
    if touch is None:
        return None
    z = round(touch["z_mm"], 2)                                     # a sheet of paper does not tell microns
    touch = {**touch, "z_mm": 0.0 if abs(z) <= 0.02 else z}         # and what the simulation is out by is not a height
    return {**touch, "measure_mm": s.stock_mm[2]} if s.by_height and touch["z_mm"] == 0 else touch


def _reread(written: list, machine, operations: list, paths: dict) -> list:
    """What the controller would not take, and what is not the same as was simulated, of the files as they are."""
    out = []
    for f in written:
        out += post.compare(f, machine.controller, operations, paths)
        out += [Check(n.code, n.level, Text(f"{f.file}: {n.text.en}", f"{f.file}: {n.text.es}"), None, f.setup)
                for n in post.lint(f.text, machine.controller, machine)]
    return out


def _errors(checks: list) -> int:
    return sum(c.level == "error" for c in checks)


def _danger(notices: list, operations: list) -> list:
    """What the plan says that cannot be done like this, which no simulation of the material sees: how it is held, the power it takes."""
    return [*(n.text for n in notices if n.level == "error"),
            *(Text(f"Step {o.n}: {n.text.en}", f"Paso {o.n}: {n.text.es}") for o in operations for n in o.notices if n.level == "error")]


def moves(path) -> bytes:
    """The rows of `paths/<operation>.f32`."""
    _, to, rapid, _ = simulate.straight(path.moves)
    rows = np.column_stack([~rapid, to])
    rows[0, 0] = 0.0
    return rows.astype("<f4").tobytes()


def stl(solid: Manifold) -> bytes:
    mesh = solid.to_mesh64()
    corners = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
    n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    rows = np.zeros(len(corners), dtype=np.dtype([("v", "<f4", (4, 3)), ("a", "<u2")]))
    rows["v"] = np.concatenate([n[:, None, :], corners], axis=1)
    return b"TALOS part".ljust(80, b" ") + np.uint32(len(corners)).tobytes() + rows.tobytes()


def _mass(volume_mm3: float, material: dict) -> float:
    return round(volume_mm3 / 1000 * material["density_g_cm3"], 2)


def hazards(material: str) -> list:
    return [Text(h["en"], h["es"]) for h in cutting.data()["materials"][material].get("hazards", [])]


def sources(operations: list) -> dict:
    known = cutting.data()["sources"]
    return {k: {"title": known[k]["title"], "url": known[k]["url"]} for k in sorted({s for o in operations for s in o.sources}) if k in known}
