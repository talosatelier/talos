"""The biped, looked at as something somebody would build: no error, each wire from its contact to the other, and nothing through anything."""
import collections
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator
from scipy.spatial import ConvexHull, cKDTree

from talos_trabajadores.electronics import examples, library
from talos_trabajadores.electronics.harness import TIGHTEST, measure

from .bench import Bench

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts" / "electronics"


def dense(path, step=0.5):
    """The points of a wire, one each half a millimetre."""
    p = np.array(path, float)
    out = [a + (b - a) * np.linspace(0, 1, max(1, int(np.ceil(np.linalg.norm(b - a) / step))), endpoint=False)[:, None] for a, b in zip(p, p[1:])]
    return np.concatenate([*out, p[-1:]])


def spread(t):
    """Points over some triangles, one or more each square millimetre, and which triangle each one is of."""
    area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) / 2
    i = np.repeat(np.arange(len(t)), np.ceil(area).astype(int))
    u, v = np.random.default_rng(1).random((2, len(i)))
    over = u + v > 1
    u[over], v[over] = 1 - u[over], 1 - v[over]
    return t[i, 0] + (t[i, 1] - t[i, 0]) * u[:, None] + (t[i, 2] - t[i, 0]) * v[:, None], i


def skin(file):
    """Points spread over the surface of a binary STL, and its triangles."""
    data = file.read_bytes()
    n = struct.unpack("<I", data[80:84])[0]
    t = np.frombuffer(data, np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), n, 84)["v"].reshape(-1, 3, 3).astype(float)
    return np.concatenate([t.reshape(-1, 3), spread(t)[0]]), t


def past(planes, p):
    """How far each point is out of a convex solid; under zero, how deep inside."""
    return (p @ planes[:, :3].T + planes[:, 3]).max(1)


class Wrapped:
    """A shell with its openings closed: the convex solid that wraps it."""
    def __init__(self, corners):
        hull = ConvexHull(corners)
        points, i = spread(hull.points[hull.simplices])
        self.planes = hull.equations                                # what is just under its surface counts too: two flat faces would enclose nothing
        self.near = cKDTree(np.concatenate([hull.points[hull.vertices], points, points - 6 * hull.equations[i, :3]]))


def showing(p, thick, shells):
    """Where a wire is out of every shell: the two bodies on each side, and how far it goes past the straight lines that join their edges.
    The lines are those between what each of the two has less than 20 mm away."""
    away = np.array([past(s.planes, p) for s in shells.values()]) + thick / 2
    out = []
    for k in np.flatnonzero(away.min(0) > 0):
        a, b = sorted(np.array(list(shells))[np.argsort(away[:, k])[:2]])
        edges = [shells[m].near.data[shells[m].near.query_ball_point(p[k], 20)] for m in (a, b)]
        far = past(ConvexHull(np.concatenate(edges), qhull_options="QJ").equations, p[k:k + 1])[0] + thick / 2 if all(map(len, edges)) else np.inf
        out.append((a, b, far))
    return out


class Biped(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = Bench()
        cls.design, cls.parts = cls.bench.design, cls.bench.parts
        cls.wires = {w["id"]: (w, dense(w["path_mm"])) for w in cls.design["wires"]}
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        cls.made = examples.mechanics("foc_biped", cls.folder)
        cls.shells = {m["id"]: skin(cls.folder / m["file"]) for m in cls.made}

    def test_it_is_what_the_contract_says_and_nobody_has_built_it(self):
        schema = json.loads((CONTRACTS / "design.schema.json").read_text(encoding="utf-8"))
        self.assertEqual([e.message for e in Draft202012Validator(schema).iter_errors(json.loads(json.dumps(self.design)))], [])
        self.assertFalse(self.design["built"])
        self.assertIn("nobody has built it", self.design["description"]["en"])

    def test_it_is_a_biped_of_ten_joints(self):
        kinds = collections.Counter(self.parts[c["part"]]["kind"] for c in self.design["components"])
        self.assertEqual([kinds[k] for k in ("foc_driver", "motor", "battery", "estop", "imu", "sbc")], [10, 10, 1, 1, 1, 1])
        self.assertGreaterEqual(kinds["fuse"], 1)

    def test_no_error_and_the_warnings_that_are_true(self):
        found = self.bench.check()["findings"]
        self.assertEqual([f["text"]["en"] for f in found if f["level"] == "error"], [])
        self.assertEqual({f["code"] for f in found if f["level"] == "warning"}, {"too_much_current"})
        self.assertEqual({a["id"] for f in found if f["level"] == "warning" for a in f["at"]}, {"battery_plus", "motors_plus"})

    def test_the_emergency_stop_does_not_take_the_supply_from_the_computer(self):
        """Without the lines that hang from the power board, the computer goes on having its own."""
        self.bench = Bench()
        self.bench.drop("power")
        dead = {i.split(":")[0] for i in self.bench.lit("no_supply")}
        kind = {c["id"]: self.parts[c["part"]]["kind"] for c in self.design["components"]}
        self.assertTrue(dead)
        self.assertNotIn("sbc", {kind[x] for x in dead if x in kind})

    def test_each_wire_goes_from_its_contact_to_the_other(self):
        at = {}
        for c in self.design["components"]:
            for k in self.parts[c["part"]]["connectors"]:
                for way in range(1, k["ways"] + 1):
                    at[f"{c['id']}:{k['id']}.{way}"] = np.array(c["rotation"]) @ library.way_at(k, way) + c["position_mm"]
        for w, _ in self.wires.values():
            for pin, end in ((w["from"], w["path_mm"][0]), (w["to"], w["path_mm"][-1])):
                self.assertLess(np.linalg.norm(at[pin] - end), 0.05, f"{w['id']} at {pin}")

    def test_none_bends_too_much(self):
        for w, _ in self.wires.values():
            radius = measure(w)["min_radius_mm"]
            self.assertTrue(radius is None or radius >= TIGHTEST * w["d_mm"], f"{w['id']}: {radius}")

    def test_no_wire_goes_through_another(self):
        """In the 14 mm next to a shared contact they do touch: they are crimped together."""
        wires, through = list(self.wires.values()), []
        for i, (a, p) in enumerate(wires):
            for b, q in wires[i + 1:]:
                need = (a["d_mm"] + b["d_mm"]) / 2
                if (p.min(0) - q.max(0)).max() > need or (q.min(0) - p.max(0)).max() > need:
                    continue
                far = np.ones(len(p), bool)
                for pin in {a["from"], a["to"]} & {b["from"], b["to"]}:
                    far &= np.linalg.norm(p - (p[0] if a["from"] == pin else p[-1]), axis=1) > 14
                if far.any() and (gap := cKDTree(q).query(p[far])[0].min()) < need - 0.15:
                    through.append((a["id"], b["id"], round(gap, 2), need))
        self.assertEqual(through, [])

    def test_no_wire_goes_through_a_board(self):
        for c in self.design["components"]:
            board = self.parts[c["part"]]["board"]
            if not board:
                continue
            low, high = np.min(board["outline"], 0), np.max(board["outline"], 0)
            for w, p in self.wires.values():
                q = (p[8:-8] - c["position_mm"]) @ np.array(c["rotation"])      # not its ends, which are in the connectors
                inside = (q[:, :2] > low).all(1) & (q[:, :2] < high).all(1) & (q[:, 2] < 0) & (q[:, 2] > -board["thickness_mm"])
                self.assertFalse(inside.any(), f"{w['id']} through {c['id']}")

    def test_the_wires_go_inside_the_robot(self):
        """As it is drawn, standing. They only show between two bodies, at a joint, and there they do not stick out."""
        wrapped, joints, out = {i: Wrapped(t.reshape(-1, 3)) for i, (_, t) in self.shells.items()}, set(), []
        for w, p in self.wires.values():
            seen = showing(p, w["d_mm"], wrapped)
            joints |= {(a, b) for a, b, _ in seen}
            if seen and (worst := max(seen, key=lambda x: x[2]))[2] > 0:
                out.append((w["id"], *map(str, worst[:2]), round(float(worst[2]), 1)))
        self.assertEqual(out, [], "wire, between which bodies, and mm past their edges")
        legs = {tuple(sorted((a.format(s), b.format(s)))) for s in "lr" for a, b in (("pelvis", "hip_yaw_{}"), ("pelvis", "hip_roll_{}"), ("hip_yaw_{}", "hip_roll_{}"))}
        self.assertLessEqual(joints, {("pelvis", "torso")} | legs, "where they show")

    def test_the_measure_sees_a_wire_that_sticks_out(self):
        """Two boxes with a gap of 10 mm: a wire that crosses it straight, and one that goes round by the outside."""
        box = np.array([[x, y, z] for x in (0, 40) for y in (0, 40) for z in (0, 40)], float)
        two = {"a": Wrapped(box), "b": Wrapped(box + [0, 0, 50])}
        straight = showing(dense([[20, 20, 20], [20, 20, 70]]), 2, two)
        self.assertEqual({(a, b) for a, b, _ in straight}, {("a", "b")})
        self.assertLess(max(far for *_, far in straight), 0)
        round_it = showing(dense([[20, 20, 20], [43, 20, 45], [20, 20, 70]]), 2, two)
        self.assertAlmostEqual(max(far for *_, far in round_it), 4, delta=0.3)          # 3 mm past the edge, and half of the wire
        self.assertEqual(max(far for *_, far in showing(dense([[20, 20, 20], [90, 20, 20]]), 2, two)), np.inf)

    def test_its_mechanics(self):
        self.assertLessEqual({c["body"] for c in self.design["components"]}, {m["id"] for m in self.made})
        self.assertEqual({m["file"] for m in self.made}, {f.name for f in self.folder.iterdir()})
        touch, box = [], {}
        for ident, (points, triangles) in self.shells.items():
            edges = collections.Counter(tuple(sorted(map(tuple, e))) for t in triangles.round(3).tolist() for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))
            self.assertFalse([e for e, n in edges.items() if n % 2 and e[0] != e[1]], f"{ident} is not closed")
            volume = np.einsum("ij,ij->i", triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum() / 6
            self.assertGreater(volume, 10_000, f"{ident} is inside out")
            tree, box[ident] = cKDTree(points), (points.min(0), points.max(0))
            for w, p in self.wires.values():
                if tree.query(p)[0].min() < w["d_mm"] / 2:
                    touch.append((w["id"], ident))
        self.assertEqual(touch, [], "wires through the walls")
        for name in ("hip_yaw", "hip_roll", "thigh", "shin", "foot"):                   # the right leg is the left one in a mirror
            (low, high), (low2, high2) = box[f"{name}_l"], box[f"{name}_r"]
            np.testing.assert_allclose([low[0], low[2], high[0], high[2], low[1], high[1]], [low2[0], low2[2], high2[0], high2[2], -high2[1], -low2[1]], atol=0.01)

    def test_no_wire_goes_through_a_motor(self):
        """Nor touches one, but for the phases, which end in its connector."""
        motors = [c for c in self.design["components"] if self.parts[c["part"]]["kind"] == "motor"]
        self.assertEqual(len(motors), 10)
        for c in motors:
            for s in (s for s in self.parts[c["part"]]["shapes"] if s["kind"] == "cylinder"):
                self.assertEqual([abs(x) for x in s["axis"]], [0, 0, 1])
                for w, p in self.wires.values():
                    if c["id"] in (w["from"].split(":")[0], w["to"].split(":")[0]):
                        p = p[16:-16]
                    q = (p - c["position_mm"]) @ np.array(c["rotation"]) - s["at"]
                    out = np.maximum(np.hypot(q[:, 0], q[:, 1]) - s["d_mm"] / 2, np.abs(q[:, 2]) - s["length_mm"] / 2)
                    self.assertGreater(out.min(), w["d_mm"] / 2, f"{w['id']} through {c['id']}")


if __name__ == "__main__":
    unittest.main()
