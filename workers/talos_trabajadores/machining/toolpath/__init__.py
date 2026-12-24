"""The moves of each operation: `generate(op, setup, tool, part, stock) -> Toolpath`, all in the setup frame.

What each kind reads from the `Operation` (all of them: `z_top`, `z_bottom`, the feeds, `entry`, `ramp_deg`, `strategy`):

- `face`: rows over the block, from `z_top` to `z_bottom`, `ap_mm` deep and `ae_mm` apart.
- `rough`: everything between the block and the part, by levels of `ap_mm` at most, leaving `leave_side_mm` and `leave_floor_mm`; the
  floors of the part are found, not asked for; over a slope no step higher than a quarter of the tool is left, whatever `ap_mm` says. With
  `inside`, only what is over the part itself (the frame around it is for `cutout`), or also the gaps of its outline too narrow for the
  tool that cuts it out; and, where a step gets to the outline, a groove outside it, for the finishing pass of its wall to go through.
- `floor_finish`: the flat floors at the heights of `levels` (none: all between `z_top` and `z_bottom`).
- `contour_finish`: all the walls between `z_top` and `z_bottom`, each to where it ends. `inside`: not the outline.
- `surface_finish`: the sloped and curved faces, in rows `ae_mm` apart.
- `spot`, `drill`, `ream`, `bore`, `tap`: `holes`, the only ones that in a vise go lower than its jaws, between them (`setups.lowest`).
  `z_bottom` of a hole is where the **full diameter** has to get to: the point of the drill, and what it takes to come out of a through
  hole, are added here. `spot` with `chamfer_mm` leaves the bevel done.
- `chamfer`: the sloped faces the part has, with a tool of the same angle; if it has none, `chamfer_mm` off its upper edges. A wide one, in
  several passes.
- `cutout`: around the whole part down to `z_bottom`, over the `tabs`; after each one it goes down by the ramp again. The tabs go where
  the part gets to its outline and there is sheet up to the frame, each as high as it takes there: over a step, higher.

No pass of the ones that mill cuts deeper than `ap_mm`, if the operation says it: where there is more, others go first, higher up.

What does not come out is said in `notices`: `not_reached`, `not_cut`, `no_way_in`, `held_below`, `not_through`, `not_spotted`,
`cone_left`, `clamp_in_the_way`, `fewer_tabs`, `bevel_short`, `no_floor`, `no_edge`, `no_surface`, `nothing_to_cut` and, as errors that
leave a hole undone, `tool_too_big` and `something_in_the_way`. An operation without moves always has one. The simulator (`simulate.py`)
shares nothing with this package: it is there to catch its mistakes."""

from __future__ import annotations

from ..model import Operation, Setup, Tool, Toolpath
from . import clear, contour, holes, surface
from .ground import Ground
from .path import Writer

__all__ = ["generate"]


def generate(op: Operation, setup: Setup, tool: Tool, part, stock=None, inside: bool | float | None = None) -> Toolpath:
    """`part`: Manifold in the frame of the setup. `stock`: what there is when the operation begins (a Manifold, `Simulator.seen(setup)`,
    or None for the whole block). `inside`: for `rough` and `contour_finish`; by itself, when the part is held by tabs. For `rough` it may
    be a radius: that of the tool that is going to cut the part out."""
    if op.manual:
        return Toolpath(op.id, [])
    g = Ground(op, setup, tool, part, stock)
    w = Writer(g)
    inside = setup.holding == "tabs" if inside is None else inside
    cycles = []
    if op.kind == "face":
        clear.face(g, w)
    elif op.kind == "rough":
        clear.rough(g, w, inside)
    elif op.kind == "floor_finish":
        clear.floor_finish(g, w)
    elif op.kind == "contour_finish":
        contour.contour_finish(g, w, inside)
    elif op.kind == "surface_finish":
        surface.surface_finish(g, w)
    elif op.kind == "spot":
        holes.spot(g, w)
    elif op.kind == "drill":
        cycles = holes.drill(g, w)
    elif op.kind in ("ream", "tap"):
        holes.straight(g, w)
    elif op.kind == "bore":
        holes.bore(g, w)
    elif op.kind == "chamfer":
        contour.chamfer(g, w)
    elif op.kind == "cutout":
        contour.cutout(g, w)
    else:
        raise ValueError(f"unknown operation: {op.kind}")
    moves = w.finish()
    g.tell_not_reached()
    if not moves and not g.notices:
        g.say("nothing_to_cut", "info", "There is nothing left here for this step to cut.",
              "Aquí ya no queda nada que cortar en este paso.")
    return Toolpath(op.id, moves, cycles, g.notices)
