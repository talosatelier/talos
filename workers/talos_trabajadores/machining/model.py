"""The shapes that pass between the modules of `machining`. This file is the contract: whoever needs a new field adds it here with
its comment (and to the schema in contracts/ if it reaches plan.json), never in passing.

Units: mm, degrees, minutes, mm/min, rpm, N, W. Two frames:

- **part frame**: the one of the solid (STEP) as it comes.
- **setup frame**: the machine's, with the part held. X to the right, Y away from the operator, Z up. Origin: front left corner of the
  top face of the stock as it is in that setup, so the material is in x ∈ [0, sx], y ∈ [0, sy], z ∈ [−sz, 0]. It is also the work zero (G54)
  the person sets. `Setup.matrix` takes a point from the part frame to this one.

Everything here is plain data (dataclasses of numbers, strings, lists): `to_json` writes it as it is."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass

Vec3 = tuple  # (x, y, z)

MATERIALS = ("al6061", "al7075", "pom", "brass", "steel", "mdf", "cfrp")
CONTROLLERS = ("linuxcnc", "grbl", "grblhal", "fluidnc")
HOLDINGS = ("vise", "clamps", "fixture_plate", "vacuum", "tabs")
MODES = ("fast", "final")
TOOL_KINDS = ("flat", "o_flute", "ball", "drill", "spot", "tap", "chamfer", "face_mill", "reamer")
OP_KINDS = ("face", "rough", "floor_finish", "contour_finish", "surface_finish", "spot", "drill", "bore", "ream", "tap", "chamfer", "cutout")


@dataclass(frozen=True)
class Text:
    """What a person reads. Always both; the program does not know which language the window is in."""
    en: str
    es: str


# ---------------------------------------------------------------------------------------------------- what is asked for
@dataclass
class PartRef:
    source: str                              # "assembly" | "library" | "imported"
    assembly: str | None = None              # id of the assembly, with source "assembly"
    id: str = ""                             # id of the part (assembly), of the library part, or file name inside machining/imported/
    params: dict = field(default_factory=dict)       # library: {parameter: mm}
    thickness_mm: float | None = None        # imported DXF: how much it is extruded
    sha256: str | None = None                # of what was looked at (`inspect.json`): if it is another by now, there is no plan


@dataclass
class Machine:
    controller: str                          # CONTROLLERS
    kind: str = "router"                     # "router" | "mill"
    travel_mm: Vec3 = (300.0, 300.0, 80.0)
    rpm_min: float = 10000.0
    rpm_max: float = 24000.0
    feed_max_mm_min: float = 3000.0
    plunge_max_mm_min: float = 1000.0
    rapid_mm_min: float = 3000.0
    spindle_w: float = 0.0                   # what the spindle gives, not what it takes from the wall. 0: not known, and then it is said
    rigidity: str = "low"                    # "low" (hobby router) | "medium" (heavy router, small mill) | "high" (knee mill, VMC)
    atc: bool = False
    homing: bool = False                     # has limit switches and is homed: only then its soft limits protect. G53 and G28 are never written
    probe: bool = False                      # Z touch plate or tool length sensor
    coolant: list = field(default_factory=list)      # of "air", "mist", "flood", "vacuum" (dust extraction)
    spinup_s: float = 5.0                    # at least 1: no controller waits for the spindle by itself
    rigid_tapping: bool = False              # spindle with encoder
    name: str = ""


@dataclass
class Tool:
    id: str                                  # stable, in the user's magazine: "flat-6-3f"
    number: int                              # T
    kind: str                                # TOOL_KINDS
    d_mm: float                              # cutting diameter (tap: nominal diameter of the thread)
    flutes: int = 2
    flute_length_mm: float = 0.0             # useful cutting length
    stickout_mm: float = 0.0                 # out of the collet
    shank_d_mm: float = 0.0
    holder_d_mm: float = 0.0                 # nut or holder; 0: not known, 34 (ER20 nut) is supposed and said
    material: str = "carbide"                # "carbide" | "hss" | "hss_e"
    coating: str = "none"                    # "none" | "dlc" | "zrn" | "tin" | "tialn"
    tip_angle_deg: float | None = None       # drill, spot, chamfer
    corner_radius_mm: float = 0.0
    thread: str | None = None                # tap: "M3"


@dataclass
class Stock:
    """A block with its faces along the axes of the part frame."""
    auto: bool = True                        # part box plus the allowances
    size_mm: Vec3 | None = None              # with auto False: X, Y, Z of the part frame, centred on the part's box
    allowance_side_mm: float = 3.0           # each side
    allowance_top_mm: float = 1.0            # each face along the axis of the first setup


@dataclass
class Request:
    part: PartRef
    material: str
    machine: Machine
    tools: list                              # [Tool]
    stock: Stock = field(default_factory=Stock)
    holding: str = "vise"
    mode: str = "final"
    tool_change: str = "auto"                # "auto" | "split" (one file per tool) | "m6" (one file, T M6: only LinuxCNC). No M0: in grbl nobody can touch off Z in it
    annotations: dict = field(default_factory=dict)  # {hole id: {"thread": "M3"} | {"fit": "H7"} | {"plain": true}}
    overrides: dict = field(default_factory=dict)    # {operation id: {editable name: value}} — see Operation.editable
    cost: dict = field(default_factory=dict)         # {"machine_eur_h", "material_eur_kg", "tool_eur": {tool id: €}}; what is missing is not costed


# ---------------------------------------------------------------------------------------------------- what the solid has
@dataclass
class Hole:
    """A concave full cylinder, or a stack of coaxial ones (counterbore: one Hole each, same `stack`)."""
    id: str                                  # "h1"… stable for the same solid: ordered by position
    position: Vec3                           # part frame: centre of the opening the tool enters by
    axis: Vec3                               # part frame, unit, from the bottom to the opening (against the tool)
    d_mm: float
    depth_mm: float
    through: bool                            # it can be made from either end. Open but covered at one: false, with bottom "open"
    bottom: str = "open"                     # "open" | "flat" | "cone"
    stack: str | None = None
    thread: str | None = None                # "M3": declared by the library part or by the person, never guessed
    fit: str | None = None                   # "H7"
    suggests: str | None = None              # "M3" if d matches a tap drill: a question for the person, not a fact
    note: Text | None = None


@dataclass
class DirectionView:
    """What a tool sees coming from one direction (one of ±X, ±Y, ±Z of the part frame)."""
    up: Vec3                                 # towards the spindle
    floors: list                             # [{"z": height along `up` in the part frame, "area_mm2"}], from top to bottom
    hidden_mm2: float                        # surface no vertical tool can touch from here (undercuts, what is under others, and the base)
    freeform_mm2: float                      # neither horizontal nor vertical seen from here: ball nose or chamfer
    min_corner_radius_mm: float | None       # smallest vertical internal corner; None if there is none
    min_gap_mm: float | None                 # narrowest slot or pocket; None if there is none
    chamfers: list = field(default_factory=list)     # [{"width_mm", "angle_deg", "length_mm"}]


@dataclass
class Features:
    box_min: Vec3
    box_max: Vec3
    volume_mm3: float
    area_mm2: float
    holes: list                              # [Hole]
    views: list                              # [DirectionView], six
    min_wall_mm: float | None = None
    warnings: list = field(default_factory=list)     # [Notice]


@dataclass
class Notice:
    code: str                                # "corner_too_tight"
    level: str                               # "error" | "warning" | "info"
    text: Text
    at: Vec3 | None = None                   # setup frame inside an operation or check; part frame in Features


# ---------------------------------------------------------------------------------------------------- the plan
@dataclass
class Setup:
    id: str                                  # "s1"
    n: int
    title: Text
    up: Vec3                                 # part frame
    matrix: list                             # 4×4, part frame → setup frame
    stock_mm: Vec3                           # size of the block in this setup (sx, sy, sz), what is already removed included
    wcs: str = "G54"
    holding: str = "vise"
    grip_mm: float = 0.0                     # height held from the bottom of the block: nothing is cut there
    keepout: list = field(default_factory=list)      # boxes [xmin, ymin, zmin, xmax, ymax, zmax] (setup frame) of jaws and clamps
    pins: list = field(default_factory=list)         # registration pins for the flip: [{"x", "y", "d_mm", "depth_mm"}]
    clamping: list = field(default_factory=list)     # [Text] steps to hold it
    zero: list = field(default_factory=list)         # [Text] steps to set X, Y and Z zero, with this machine's means
    reference: Text | None = None            # which faces are the reference


@dataclass
class Operation:
    id: str                                  # "s1-rough-1": same request → same ids (overrides hang from them)
    n: int                                   # order in the whole plan, from 1
    setup: str
    kind: str                                # OP_KINDS
    title: Text
    goal: Text
    why_here: Text                           # why in this place of the order
    tool: str                                # Tool.id
    # what is cut (for toolpath/); heights in the setup frame
    z_top: float
    z_bottom: float
    holes: list = field(default_factory=list)        # [{"id", "x", "y", "z_top", "z_bottom", "d_mm", "through"}]; in `rough` and
    #                                                  `contour_finish`, those that have their own steps: not touched there
    levels: list = field(default_factory=list)       # Z of the floors it finishes
    # spindle and feeds
    rpm: float = 0.0
    feed_mm_min: float = 0.0
    plunge_mm_min: float = 0.0
    vc_m_min: float = 0.0
    fz_mm: float = 0.0
    ap_mm: float = 0.0
    ae_mm: float = 0.0
    strategy: str = "climb"                  # "climb" | "conventional" | "none"
    entry: str = "none"                      # "helix" | "ramp" | "plunge" | "outside" | "none"
    ramp_deg: float = 0.0
    peck_mm: float = 0.0                     # 0: in one go
    leave_side_mm: float = 0.0               # left for finishing; negative, over the nominal: to the middle of an H7
    leave_floor_mm: float = 0.0
    tabs: dict | None = None                 # {"count", "width_mm", "height_mm"}
    chamfer_mm: float = 0.0
    limited_by: list = field(default_factory=list)   # "rpm_max", "rpm_min", "feed_max", "plunge_max", "power", "override"
    ranges: dict = field(default_factory=dict)       # {"vc_m_min": [lo, hi], "fz_mm": [lo, hi]} as published
    formulas: list = field(default_factory=list)     # [{"name": "n", "formula": "1000·Vc/(π·D)", "with": "…", "value": 15915, "unit": "rpm"}]
    sources: list = field(default_factory=list)      # ids of cutting_data.json
    power_w: float | None = None
    # around the cut
    coolant: str = "dry"                     # "flood" | "mist" | "air" | "vacuum" | "dry"
    coolant_codes: list = field(default_factory=list)        # ["M8"]: empty if the machine cannot switch it
    coolant_why: Text | None = None
    change: str = "none"                     # "atc" | "manual" | "none" (same tool as the previous step)
    change_steps: list = field(default_factory=list)         # [Text]
    # where to set Z again with the new tool, and the Z to write there: it is not 0 once the top has been faced. From the simulated
    # material when this step begins (pipeline), never supposed: {"x", "y", "z_mm", "flat_mm": diameter of flat surface around}.
    # With "measure_mm" (raw face on top after a flip): write z_mm + (height of the block, measured, - measure_mm)
    touch: dict | None = None
    quality: list = field(default_factory=list)      # [{"what": Text, "nominal_mm", "plus_mm", "minus_mm", "with": Text}]
    notices: list = field(default_factory=list)      # [Notice]
    editable: dict = field(default_factory=dict)     # {"rpm": {"min", "max", "danger_above", "danger_below", "step", "calculated"}}
    manual: bool = False                     # done by hand (hand tapping): no G-code, but with its step in the plan
    time: dict = field(default_factory=dict)         # {"cut", "rapid", "change", "total"}: filled in by the pipeline
    files: list = field(default_factory=list)        # G-code files where it is, relative to the plan's folder
    path: str | None = None                  # "paths/<id>.f32"


# ---------------------------------------------------------------------------------------------------- moves and checks
@dataclass
class Move:
    """Where it goes to (setup frame, tool tip). Arcs only in XY (G17), helical if z changes; `i`, `j`: centre relative to the start."""
    kind: str                                # "rapid" | "feed" | "cw" | "ccw"
    x: float
    y: float
    z: float
    f: float = 0.0
    i: float = 0.0
    j: float = 0.0


@dataclass
class Cycle:
    """A drilled hole, so that a controller with canned cycles may write G81/G83. Its expanded moves are also in Toolpath.moves[start:end]."""
    x: float
    y: float
    z_retract: float
    z_bottom: float
    peck_mm: float
    f: float
    start: int
    end: int


@dataclass
class Toolpath:
    op: str
    moves: list                              # [Move]: starts and ends at the safe height
    cycles: list = field(default_factory=list)
    notices: list = field(default_factory=list)      # what it could not reach…


@dataclass
class Check:
    """Of the simulation."""
    code: str                                # "rapid_in_material" | "gouge" | "leftover" | "shank_hit" | "fixture_hit" | "too_deep" | "out_of_travel" | "gcode_differs"…
    level: str                               # "error" | "warning" | "info"
    text: Text
    op: str | None = None
    setup: str | None = None
    at: Vec3 | None = None                   # setup frame
    value_mm: float | None = None


def to_json(x):
    """Dataclasses, tuples and numpy numbers → what `json.dumps` takes."""
    if is_dataclass(x):
        return to_json(asdict(x))
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):
        return x.item()
    return x
