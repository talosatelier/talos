"""How far the contacts of a part are from what is drawn of it: a wire that ends on one with nothing around it ends in the air."""

from __future__ import annotations

import math
import re

from .library import way_at

# On a board, the page draws the body of these connectors (contracts/electronics/README.md, «Frames and places») from their mouth back to the
# board. How far back one goes, in mm: assumed, ours, from what the page draws: 27.1 of an XT90, 18.2 of an XT60 and up to 9.6 of the others. And
# HALF_MM, how far its contacts are from the board if it lies on it: half of the thickest one, an XT90 of 10.3.
PLUGS = re.compile(r"(JST-(SH|GH|ZH|PH|EH|XH)|XT30|XT60|XT90|usb-c|screw|header.*?)(-\d+x\d+)?")
BODY_MM, LONG_MM, HALF_MM = 10.0, {"XT60": 18.5, "XT90": 27.5}, 5.2


def _body(family: str) -> float:
    known = PLUGS.fullmatch(family)
    return LONG_MM.get(known[1], BODY_MM) if known else 0.0


def _to_lines(p, a, b):
    """From each point to each stretch from `a` to `b`, in the plane: points × stretches."""
    import numpy as np

    along = b - a
    from_a = p[:, None] - a
    t = np.clip((from_a * along).sum(-1) / np.maximum((along**2).sum(-1), 1e-12), 0, 1)
    return np.linalg.norm(from_a - t[..., None] * along, axis=-1)


def _to_outline(p, q, line):
    """From each stretch from `p` to `q`, seen from above, to what is inside this line: 0 if they touch."""
    import numpy as np

    a, b = line, np.roll(line, -1, axis=0)
    x, y = p[:, None, 0], p[:, None, 1]
    goes = (a[:, 1] > y) != (b[:, 1] > y)
    inside = (goes & (x < a[:, 0] + (y - a[:, 1]) * (b - a)[:, 0] / np.where(goes, (b - a)[:, 1], 1))).sum(1) % 2 == 1

    def side(o, u, v):
        return (u - o)[..., 0] * (v - o)[..., 1] - (u - o)[..., 1] * (v - o)[..., 0]
    p1, q1 = p[:, None], q[:, None]
    crosses = ((side(a, b, p1) * side(a, b, q1) < 0) & (side(p1, q1, a[None]) * side(p1, q1, b[None]) < 0)).any(1)
    return np.where(inside | crosses, 0, np.minimum.reduce([_to_lines(p, a, b).min(1), _to_lines(q, a, b).min(1), _to_lines(a, p, q).min(0)]))


def away(part: dict, ways: list) -> list | None:
    """How far each one of these contacts, (connector, way), is from the nearest thing that is drawn of its part, in mm; 0 inside it. None if
    nothing is drawn, or if it is a solid (`model`) with no board: what a solid takes up is not read."""
    import numpy as np

    board, plugs = part["board"], {k["id"]: k for k in part["connectors"]}
    solid = part["model"] is not None
    shapes, placed = [] if solid else part["shapes"], [] if solid or board is None else board["placed"]
    if not ways or not (board or shapes):
        return None if ways else []
    at = np.array([way_at(plugs[k], way) for k, way in ways], float)
    far = np.full(len(at), np.inf)
    # Blocks: those of the part, and what is soldered on its board, that may be turned.
    blocks = [(s["at"], s["size_mm"], 0.0) for s in shapes if s["kind"] == "box"]
    for q in placed:
        high, (x, y) = q["size_mm"][2], q["at"]
        blocks.append(([x, y, high / 2 if q["side"] == "top" else -board["thickness_mm"] - high / 2], q["size_mm"], math.radians(q["rotation"])))
    if blocks:
        c, size, turn = (np.array(v, float) for v in zip(*blocks))
        x, y, z = np.moveaxis(at[:, None] - c, -1, 0)
        local = np.stack([x * np.cos(turn) + y * np.sin(turn), y * np.cos(turn) - x * np.sin(turn), z], -1)
        far = np.minimum(far, np.linalg.norm(np.maximum(np.abs(local) - size / 2, 0), axis=-1).min(1))
    if bars := [s for s in shapes if s["kind"] == "cylinder"]:
        c, axis = (np.array([s[k] for s in bars], float) for k in ("at", "axis"))
        axis /= np.linalg.norm(axis, axis=1, keepdims=True)
        d, long = (np.array([s[k] for s in bars], float) for k in ("d_mm", "length_mm"))
        off = at[:, None] - c
        up = (off * axis).sum(-1)
        round_it = np.linalg.norm(off - up[..., None] * axis, axis=-1)
        far = np.minimum(far, np.hypot(np.maximum(np.abs(up) - long / 2, 0), np.maximum(round_it - d / 2, 0)).min(1))
    if board:
        out, body = np.array([plugs[k]["out"] for k, _ in ways], float), np.array([_body(plugs[k]["family"]) for k, _ in ways])
        back = at - out * body[:, None]
        low, high = np.minimum(at[:, 2], back[:, 2]), np.maximum(at[:, 2], back[:, 2])
        over = np.maximum(np.maximum(low, -board["thickness_mm"] - high) - np.where((body > 0) & (np.abs(out[:, 2]) < 0.5), HALF_MM, 0), 0)
        far = np.minimum(far, np.hypot(over, _to_outline(at[:, :2], back[:, :2], np.array(board["outline"], float))))
    return far.tolist()
