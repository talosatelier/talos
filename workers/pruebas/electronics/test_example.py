"""The biped, looked at as something somebody would build: no error and each wire from its contact to the other. No wire goes through another one, a
board, a motor or a shell; no part goes through another one or a shell, and no shell through another one. It is not looked at whether a wire goes through
what is neither a board nor a motor: the battery, the switches, the fuses or what is soldered on a board."""
import collections
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator
from scipy.spatial import ConvexHull, cKDTree

from talos_trabajadores.electronics import examples, library, rules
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


def solids(part):
    """The boxes and cylinders a part is drawn with, in its frame: (what it is, middle, turn, half of its size or (radius, half of its length))."""
    out = []
    for i, s in enumerate(part["shapes"]):
        if s["kind"] == "box":
            out.append((f"shape {i}", np.array(s["at"], float), np.eye(3), np.array(s["size_mm"]) / 2))
        else:
            z = np.array(s["axis"], float)
            x = np.cross(z, [0.31, 0.47, 0.83])
            x /= np.linalg.norm(x)
            out.append((f"shape {i}", np.array(s["at"], float), np.array([x, np.cross(z, x), z]).T, (s["d_mm"] / 2, s["length_mm"] / 2)))
    if board := part["board"]:
        thick, low, high = board["thickness_mm"], np.min(board["outline"], 0), np.max(board["outline"], 0)
        out.append(("board", np.array([*(low + high) / 2, -thick / 2]), np.eye(3), np.array([*(high - low) / 2, thick / 2])))
        for q in board["placed"]:
            c, n, half = np.cos(np.radians(q["rotation"])), np.sin(np.radians(q["rotation"])), np.array(q["size_mm"]) / 2
            z = half[2] if q["side"] == "top" else -thick - half[2]
            out.append((q["ref"], np.array([*q["at"], z]), np.array([[c, -n, 0], [n, c, 0], [0, 0, 1]]), half))
    return out


def outside(p, solid):
    """How far each point is from a box or a cylinder; under zero, how deep inside."""
    _, middle, turn, half = solid
    q = (p - middle) @ turn
    d = np.abs(q) - half if len(half) == 3 else np.stack([np.hypot(q[:, 0], q[:, 1]) - half[0], np.abs(q[:, 2]) - half[1]], 1)
    return np.linalg.norm(np.maximum(d, 0), axis=1) + np.minimum(d.max(1), 0)


def surface(solid, step=1.0):
    """Points over a box or a cylinder, one or more each `step`, and the one in its middle."""
    _, middle, turn, half = solid
    if len(half) == 3:
        rows = [np.linspace(-h, h, max(2, int(np.ceil(2 * h / step)) + 1)) for h in half]
        p = np.stack(np.meshgrid(*rows, indexing="ij"), -1).reshape(-1, 3)
        p = p[(np.abs(np.abs(p) - half) < 1e-9).any(1)]
    else:
        r, long = half
        turns = np.linspace(0, 2 * np.pi, max(12, int(2 * np.pi * r / step)), endpoint=False)
        side = [(r, z) for z in np.linspace(-long, long, max(2, int(np.ceil(2 * long / step)) + 1))]
        ends = [(q, z) for q in np.linspace(0, r, max(2, int(np.ceil(r / step)) + 1))[:-1] for z in (-long, long)]
        p = np.concatenate([np.stack([q * np.cos(turns), q * np.sin(turns), np.full(len(turns), z)], 1) for q, z in side + ends])
    return np.concatenate([p, [[0, 0, 0]]]) @ turn.T + middle


def within(p, triangles):
    """Whether each point is in the stuff of a closed surface: a line up from it crosses it an odd number of times."""
    a, b, c = (triangles[:, i] for i in range(3))
    (ux, uy), (vx, vy) = (b - a)[:, :2].T, (c - a)[:, :2].T
    area, out = ux * vy - uy * vx, np.zeros(len(p), bool)
    flat = np.abs(area) > 1e-12
    a, ux, uy, vx, vy, area, b, c = a[flat], ux[flat], uy[flat], vx[flat], vy[flat], area[flat], b[flat], c[flat]
    for i, (x, y, z) in enumerate(p + [1.3e-5, 2.7e-5, 0]):         # not over an edge
        dx, dy = x - a[:, 0], y - a[:, 1]
        u, v = (dx * vy - dy * vx) / area, (ux * dy - uy * dx) / area
        over = (u >= 0) & (v >= 0) & (u + v <= 1)
        out[i] = np.count_nonzero((a[over, 2] + u[over] * (b - a)[over, 2] + v[over] * (c - a)[over, 2]) > z) % 2
    return out


TOUCH = 0.15                                                        # mm that two things may share: the STL has chords of 0.12
BELL = "shape 1"                                                    # of `bldc-60`: what turns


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
        """Over what a cautious table gives, in a cable with others: those of the phases, and that of the 5 V with that of its minus, which takes back the same."""
        found = self.bench.check()["findings"]
        self.assertEqual([f["text"]["en"] for f in found if f["level"] == "error"], [])
        self.assertEqual({f["code"] for f in found if f["level"] == "warning"}, {"too_much_current"})
        self.assertEqual({a["id"] for f in found if f["level"] == "warning" for a in f["at"]},
                         {"five_volts_1", "five_volts_2", *(w["id"] for w in self.design["wires"] if "_phases_" in w["id"])})

    def test_the_wires_fit_in_the_contacts_they_go_to(self):
        """What each family takes, from the sheets of JST (PH, SH, GH and ZH), and the terminals of the emergency stop, from that of Schneider."""
        takes = {"JST-PH": (24, 32, 0.5, 1.5), "JST-SH": (28, 32, 0.4, 0.8)}
        seen = collections.Counter()
        for w in self.design["wires"]:
            for pin in (w["from"], w["to"]):
                who, contact = pin.split(":")
                part = self.parts[next(c["part"] for c in self.design["components"] if c["id"] == who)]
                family = next(k["family"] for k in part["connectors"] if k["id"] == contact.rsplit(".", 1)[0])
                if family in takes:
                    thick, thin, low, high = takes[family]
                    self.assertTrue(thick <= w["awg"] <= thin and low <= w["d_mm"] <= high, f"{w['id']} in {pin}")
                    seen[family] += 1
                if part["kind"] == "estop":
                    self.assertLessEqual(w["awg"], 24)
                    seen["estop"] += 1
        self.assertEqual(set(seen), {*takes, "estop"})

    def test_the_fuse_carries_what_the_motors_ask_for_also_when_it_is_hot(self):
        """Littelfuse 287 of 15 A, page 3: 14 A with 20 degrees around it, and 12 with 65. The battery, at its lowest."""
        watts = sum(c["settings"].get("max_power_w", 0) for c in self.design["components"])
        lowest = self.parts["tattu-funfly-6s-1300"]["electrical"]["supply_min_v"]["value"]
        self.assertLessEqual(watts / lowest, 12)

    def test_the_fuses_let_through_less_than_what_the_wires_after_them_take(self):
        """What an example draws, somebody copies: with a fuse over its wires, a fault that it lets through burns them. None is told, and neither is it that nobody could look at it."""
        part = {c["id"]: c["part"] for c in self.design["components"]}
        fuses = {x: self.parts[p]["electrical"]["max_a"]["value"] for x, p in part.items() if self.parts[p]["kind"] == "fuse"}
        self.assertEqual(sorted(fuses.values()), [5, 15])
        after = {x: [w["awg"] for w in self.design["wires"] if w["net"].startswith(net)] for x, net in (("main_fuse", "motors_"), ("logic_fuse", "bat_logic"))}
        for x, gauges in after.items():
            self.assertTrue(gauges)
            for awg in gauges:
                self.assertLessEqual(fuses[x], rules.AMPACITY[awg], (x, awg))
        said = [f["text"]["en"] for f in rules.check(self.design, self.parts)["findings"]]
        self.assertFalse([t for t in said if "lets through" in t or "in the open" in t], said)

    def test_the_ground_goes_by_a_single_path(self):
        """As the maker of the drivers asks: with two, the current of the motors goes back also by the thin wires of a signal."""
        up = {}

        def root(x):
            while up.setdefault(x, x) != x:
                x = up[x]
            return x
        for w in self.design["wires"]:
            if w["net"] == "gnd":
                a, b = root(w["from"].split(":")[0]), root(w["to"].split(":")[0])
                self.assertNotEqual(a, b, f"{w['id']} closes a ring")
                up[a] = b
        self.assertEqual(len({root(x) for x in up}), 1)

    def test_it_says_what_whoever_copies_it_has_to_know(self):
        for lang, words in (("en", ("nobody has built it", "of 15 A, cuts a short circuit, but not a fault of 14 A", "18 AWG wires 5 A", "a limit of 20 W", "5 A without it and 14 A with it", "single path", "small connectors do not take that of silicone", "small switch")),
                            ("es", ("nadie lo ha construido", "de 15 A, corta un cortocircuito, pero no una avería de 14 A", "AWG 18 una tabla prudente les da 5 A", "un límite de 20 W", "5 A sin ella y 14 A con ella", "un solo camino", "no cabe la de silicona", "interruptor pequeño"))):
            for w in words:
                self.assertIn(w, " ".join(self.design["description"][lang].split()))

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

    def placed(self):
        """component → (it, its solids, and the points over each one, in the assembly)."""
        for c in self.design["components"]:
            made = solids(self.parts[c["part"]])
            yield c, made, [surface(s) @ np.array(c["rotation"]).T + c["position_mm"] for s in made]

    def into_shells(self, c, made, over):
        """(what of a component, which shell, mm) where a shell goes into it, or where it is wholly in the stuff of one."""
        out = []
        for ident, (points, triangles) in self.shells.items():
            low, high = points.min(0), points.max(0)
            for s, p in zip(made, over):
                if (p.max(0) < low).any() or (p.min(0) > high).any():
                    continue
                near = points[((points > p.min(0)) & (points < p.max(0))).all(1)]
                deep = outside((near - c["position_mm"]) @ np.array(c["rotation"]), s).min() if len(near) else 0.0
                if deep < -TOUCH:
                    out.append((c["id"], s[0], ident, round(float(deep), 2)))
                elif within(p[-1:], triangles)[0]:
                    out.append((c["id"], s[0], ident, "in its stuff"))
        return out

    def test_no_part_goes_into_a_shell(self):
        self.assertEqual([x for c, made, over in self.placed() for x in self.into_shells(c, made, over)], [], "component, what of it, shell, mm")

    def test_the_measure_sees_a_part_in_a_shell(self):
        """The one that was: a hip roll motor 5.5 mm forward, with its front in the wall."""
        c, made, over = next(x for x in self.placed() if x[0]["id"] == "hip_roll_l_motor")
        moved = {**c, "position_mm": [c["position_mm"][0] + 5.5, *c["position_mm"][1:]]}
        self.assertIn("hip_yaw_l", {x[2] for x in self.into_shells(moved, made, [p + [5.5, 0, 0] for p in over])})
        wall = self.shells["torso"][1]                              # and something small that is all in a wall
        self.assertEqual(within(np.array([[5, 86.8, wall[:, :, 2].min() + 60], [5, 80, wall[:, :, 2].min() + 60]]), wall).tolist(), [True, False])

    def test_what_turns_of_a_motor_has_room(self):
        """1 mm all around to any shell. The fixed face it is held by touches its wall."""
        tight, motors = [], [(c, made) for c, made, _ in self.placed() if self.parts[c["part"]]["kind"] == "motor"]
        self.assertEqual(len(motors), 10)
        for c, made in motors:
            bell, = (s for s in made if s[0] == BELL)
            for ident, (points, _) in self.shells.items():
                near = points[np.linalg.norm(points - c["position_mm"], axis=1) < 60]
                if len(near) and (room := outside((near - c["position_mm"]) @ np.array(c["rotation"]), bell).min()) < 1 - TOUCH:
                    tight.append((c["id"], ident, round(float(room), 2)))
        self.assertEqual(tight, [], "of which motor, to which shell, and mm")

    def test_no_part_goes_through_another(self):
        each = [(c, s, p, p.min(0), p.max(0)) for c, made, over in self.placed() for s, p in zip(made, over)]
        low, high, through = np.array([x[3] for x in each]), np.array([x[4] for x in each]), []
        for c, s, _, mine, most in each:
            for i in np.flatnonzero((low < most).all(1) & (high > mine).all(1)):
                other, what, p, *_ = each[i]
                if other is not c and (deep := outside((p - c["position_mm"]) @ np.array(c["rotation"]), s).min()) < -TOUCH:
                    through.append((c["id"], s[0], other["id"], what[0], round(float(deep), 2)))
        self.assertEqual(through, [], "what goes into what, and mm")

    def test_no_shell_goes_through_another(self):
        """What moves against another has 1 mm between, as it is drawn."""
        near, names = [], list(self.shells)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                p, q = self.shells[a][0], self.shells[b][0]
                low, high = np.maximum(p.min(0), q.min(0)) - 2, np.minimum(p.max(0), q.max(0)) + 2
                p, q = (x[((x > low) & (x < high)).all(1)] for x in (p, q))
                if len(p) and len(q) and (gap := cKDTree(q).query(p)[0].min()) < 1 - TOUCH:
                    near.append((a, b, round(float(gap), 2)))
        self.assertEqual(near, [])


if __name__ == "__main__":
    unittest.main()
