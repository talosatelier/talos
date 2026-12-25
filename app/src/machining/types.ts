// The shapes of the machining contract (contracts/machining, workers/…/machining/model.py) as the page uses them, with the same
// names and units (mm, degrees, minutes, mm/min, rpm). `read.ts` is the only way in: it checks what arrives and fills in what
// the contract lets out, so here nothing is optional.

export const MATERIALS = ['al6061', 'al7075', 'pom', 'brass', 'steel', 'mdf', 'cfrp'] as const
export const CONTROLLERS = ['linuxcnc', 'grbl', 'grblhal', 'fluidnc'] as const
export const HOLDINGS = ['vise', 'clamps', 'fixture_plate', 'vacuum', 'tabs'] as const
export const MODES = ['fast', 'final'] as const
export const TOOL_CHANGES = ['auto', 'split', 'm6'] as const
export const TOOL_KINDS = ['flat', 'o_flute', 'ball', 'drill', 'spot', 'tap', 'chamfer', 'face_mill', 'reamer'] as const
export const TOOL_MATERIALS = ['carbide', 'hss', 'hss_e'] as const
export const COATINGS = ['none', 'dlc', 'zrn', 'tin', 'tialn'] as const
export const OP_KINDS = ['face', 'rough', 'floor_finish', 'contour_finish', 'surface_finish', 'spot', 'drill', 'bore', 'ream', 'tap', 'chamfer', 'cutout'] as const
export const MACHINE_KINDS = ['router', 'mill'] as const
export const RIGIDITIES = ['low', 'medium', 'high'] as const
export const MACHINE_COOLANTS = ['air', 'mist', 'flood', 'vacuum'] as const
export const COOLANTS = ['flood', 'mist', 'air', 'vacuum', 'dry'] as const
export const SOURCES = ['assembly', 'library', 'imported'] as const
export const LEVELS = ['error', 'warning', 'info'] as const
export const SUBSYSTEMS = ['structure', 'servo_mounts', 'motor_mounts', 'bearing_housings', 'plates', 'gears', 'pulleys', 'covers'] as const
export const NEEDS = ['router3', 'mill3', 'axis4'] as const
export const PATH_KINDS = ['visible', 'hidden', 'centre', 'dimension', 'section', 'stock', 'jaw', 'tool'] as const

type Of<T extends readonly unknown[]> = T[number]
export type Material = Of<typeof MATERIALS>
export type Controller = Of<typeof CONTROLLERS>
export type Holding = Of<typeof HOLDINGS>
export type Mode = Of<typeof MODES>
export type ToolChange = Of<typeof TOOL_CHANGES>
export type ToolKind = Of<typeof TOOL_KINDS>
export type OpKind = Of<typeof OP_KINDS>
export type Level = Of<typeof LEVELS>
export type Subsystem = Of<typeof SUBSYSTEMS>
export type Needs = Of<typeof NEEDS>

export type Vec3 = [number, number, number]
/** What a person reads, in both languages: `say(text)` picks the one of the window. */
export interface Text { en: string; es: string }

// ------------------------------------------------------------------------------------------------ what is asked for
export interface PartRef {
  source: Of<typeof SOURCES>
  assembly: string | null
  id: string
  params: Record<string, number>
  /** Only of an imported DXF. */
  thickness_mm: number | null
  /** Of what was looked at; only in what is asked: if the part is another by now, there is no plan. */
  sha256?: string
}
export interface Machine {
  controller: Controller
  kind: Of<typeof MACHINE_KINDS>
  travel_mm: Vec3
  rpm_min: number
  rpm_max: number
  feed_max_mm_min: number
  plunge_max_mm_min: number
  rapid_mm_min: number
  /** What it gives at the tool at its top speed without stopping, not what it takes from the wall. 0: not known. */
  spindle_w: number
  rigidity: Of<typeof RIGIDITIES>
  atc: boolean
  /** It has limit switches. Nothing in the G-code depends on it. */
  homing: boolean
  probe: boolean
  coolant: Of<typeof MACHINE_COOLANTS>[]
  spinup_s: number
  rigid_tapping: boolean
  name: string
}
export interface Tool {
  id: string
  number: number
  kind: ToolKind
  d_mm: number
  flutes: number
  flute_length_mm: number
  stickout_mm: number
  shank_d_mm: number
  /** The nut or the holder; 0: not known, and an ER20 nut (34) is supposed. */
  holder_d_mm: number
  material: Of<typeof TOOL_MATERIALS>
  coating: Of<typeof COATINGS>
  tip_angle_deg: number | null
  corner_radius_mm: number
  thread: string | null
}
export interface Stock {
  auto: boolean
  size_mm: Vec3 | null
  allowance_side_mm: number
  allowance_top_mm: number
}
export interface Annotation { thread?: string; fit?: string; plain?: boolean }
export interface Cost { machine_eur_h?: number; material_eur_kg?: number; tool_eur?: Record<string, number> }
/** `{operation id: {editable name: value}}` */
export type Overrides = Record<string, Record<string, number>>
export interface MachiningRequest {
  part: PartRef
  material: Material
  machine: Machine
  tools: Tool[]
  stock: Stock
  holding: Holding
  mode: Mode
  tool_change: ToolChange
  annotations: Record<string, Annotation>
  overrides: Overrides
  cost: Cost
}

// ------------------------------------------------------------------------------------------------ the solid
export interface Notice {
  code: string
  level: Level
  text: Text
  /** Frame of its setup inside an operation; of the part in `Features`. */
  at: Vec3 | null
}
export interface Hole {
  id: string
  position: Vec3
  axis: Vec3
  d_mm: number
  depth_mm: number
  through: boolean
  bottom: 'open' | 'flat' | 'cone'
  stack: string | null
  thread: string | null
  fit: string | null
  /** A question for the person, never a fact. */
  suggests: string | null
  note: Text | null
}
export interface DirectionView {
  up: Vec3
  floors: { z: number; area_mm2: number }[]
  hidden_mm2: number
  freeform_mm2: number
  min_corner_radius_mm: number | null
  min_gap_mm: number | null
}
export interface Features {
  box_min: Vec3
  box_max: Vec3
  volume_mm3: number
  area_mm2: number
  holes: Hole[]
  views: DirectionView[]
  min_wall_mm: number | null
  warnings: Notice[]
}
/** Data, not SVG: `<Drawing>` paints it with the colours of the theme. mm of paper, Y downwards. */
export interface DrawingData {
  size: [number, number]
  /** `d`: only `M L A Z` and numbers (checked). */
  paths: { d: string; kind: Of<typeof PATH_KINDS> }[]
  texts: { x: number; y: number; text: Text; anchor: 'start' | 'middle' | 'end'; size: number; angle: number }[]
}
export interface Inspect {
  name: Text
  sha256: string
  features: Features
  mass_g: Partial<Record<Material, number>>
  drawing: DrawingData
  /** Where each hole is on the drawing. */
  holes: Record<string, [number, number]>
}

// ------------------------------------------------------------------------------------------------ the plan
export interface Setup {
  id: string
  n: number
  title: Text
  up: Vec3
  /** 4×4 by rows: part frame → frame of this setup. */
  matrix: number[][]
  /** The block is in x ∈ [0, sx], y ∈ [0, sy], z ∈ [−sz, 0]. */
  stock_mm: Vec3
  wcs: string
  holding: Holding
  grip_mm: number
  /** `[xmin, ymin, zmin, xmax, ymax, zmax]` */
  keepout: number[][]
  pins: { x: number; y: number; d_mm: number; depth_mm: number }[]
  clamping: Text[]
  zero: Text[]
  reference: Text | null
}
export interface Editable {
  min: number
  max: number
  danger_above: number | null
  danger_below: number | null
  step: number | null
  /** What TALOS works out, also when the plan carries a value put by hand; null if the plan does not say. */
  calculated: number | null
}
export interface Operation {
  id: string
  n: number
  setup: string
  kind: OpKind
  title: Text
  goal: Text
  why_here: Text
  tool: string
  z_top: number
  z_bottom: number
  holes: { id: string; x: number; y: number; z_top: number; z_bottom: number; d_mm: number; through: boolean }[]
  levels: number[]
  rpm: number
  feed_mm_min: number
  plunge_mm_min: number
  vc_m_min: number
  fz_mm: number
  ap_mm: number
  ae_mm: number
  strategy: 'climb' | 'conventional' | 'none'
  entry: 'helix' | 'ramp' | 'plunge' | 'outside' | 'none'
  ramp_deg: number
  peck_mm: number
  /** Below 0 it cuts beyond the drawn wall: an H7 is made to the middle of its tolerance. */
  leave_side_mm: number
  leave_floor_mm: number
  tabs: { count: number; width_mm: number; height_mm: number } | null
  chamfer_mm: number
  limited_by: ('rpm_max' | 'rpm_min' | 'feed_max' | 'plunge_max' | 'power' | 'override')[]
  /** As published: `{vc_m_min: [lo, hi]}`. */
  ranges: Record<string, [number, number]>
  formulas: { name: string; formula: string; with: string; value: number; unit: string }[]
  /** Keys of `Plan.sources`. */
  sources: string[]
  power_w: number | null
  coolant: Of<typeof COOLANTS>
  coolant_codes: ('M7' | 'M8')[]
  coolant_why: Text | null
  change: 'atc' | 'manual' | 'none'
  change_steps: Text[]
  /** Where to touch off Z with the new tool, and the Z to write there: it is not 0 once the top has been faced. Null: not known, never 0. */
  touch: Touch | null
  quality: { what: Text; nominal_mm: number | null; plus_mm: number | null; minus_mm: number | null; with: Text }[]
  notices: Notice[]
  /** Only the names listed here can go in `Overrides`. */
  editable: Record<string, Editable>
  /** Done by hand: no G-code and no path. */
  manual: boolean
  time: { cut: number; rapid: number; change: number; total: number }
  files: string[]
  /** `paths/<id>.f32`: bytes with `store.file`, moves with `readMoves`. */
  path: string | null
}
export interface Check {
  code: string
  level: Level
  text: Text
  op: string | null
  setup: string | null
  /** Frame of its setup. */
  at: Vec3 | null
  value_mm: number | null
}
export interface GcodeFile {
  file: string
  kind: 'run' | 'operation'
  setup: string
  tool: string | null
  operations: string[]
  lines: number
  minutes: number
}
export interface Plan {
  id: string
  made_at: string
  version: string
  /** The number of the rules it was made with; null, one from before there was a number: of other rules than those of now. */
  rules: number | null
  part: { ref: PartRef; name: Text; solid: string | null; sha256: string; box_mm: Vec3; volume_mm3: number; mass_g: number | null }
  request: MachiningRequest
  material: { id: Material; name: Text; hazards: Text[] }
  tools: Tool[]
  features: Features
  setups: Setup[]
  /** In the order they are done. */
  operations: Operation[]
  simulation: {
    ok: boolean
    resolution_mm: number
    checks: Check[]
    leftover_max_mm: number | null
    gouge_max_mm: number | null
    /** `result-<setup>.stl`: bytes with `store.file`. */
    results: { setup: string; file: string }[]
  }
  second_opinion: { program: string; state: 'agrees' | 'differs' | 'failed' | 'not_installed'; text: Text; volume_mm3: number | null; expected_mm3: number | null }
  /** `blocked`: why there is no G-code; empty if there is. */
  gcode: { blocked: Text[]; mode: 'split' | 'm6'; files: GcodeFile[] }
  times: { cut: number; rapid: number; change: number; total: number }
  cost: { total_eur: number; lines: { what: Text; eur: number }[] } | null
  /** All of them have to be ticked before the G-code is shown. */
  safety: { id: string; text: Text }[]
  notices: Notice[]
  not_covered: Text[]
  sources: Record<string, { title: string; url: string }>
}

// ------------------------------------------------------------------------------------------------ what the program can do
export interface Touch {
  x: number
  y: number
  z_mm: number
  flat_mm: number
  /** Not null: the face on top is still raw, and what is written is `z_mm` + (height of the block, measured, − `measure_mm`), never `z_mm` as it is. */
  measure_mm: number | null
}
export interface LibraryParam { id: string; name: Text; default: number; min: number; max: number; step: number; /** Null: it is counted, not measured. */ unit: 'mm' | null }
export interface LibraryPart {
  id: string
  name: Text
  subsystem: Subsystem
  description: Text
  params: LibraryParam[]
  material: Material
  /** How it is best held. Null: it is not said, and it is held as the person does. */
  holding: Holding | null
  difficulty: 1 | 2 | 3
  needs: Needs
  /** With the reference machine and tools. */
  minutes: number | null
  critical: Text[]
  thumb: DrawingData | null
}
export interface MaterialInfo {
  id: Material
  name: Text
  coolant: { preferred: string[]; allowed: string[]; forbidden: string[] }
  hazards: Text[]
}
export interface ControllerInfo { id: Controller; name: string; atc: boolean; canned_cycles: boolean }
export interface ProgramInfo { available: boolean; version: string | null; why: Text | null }
export interface WhatCan {
  version: string
  /** The number of the rules it makes plans with now: a plan with another one gives no files. */
  rules: number | null
  materials: MaterialInfo[]
  controllers: ControllerInfo[]
  /** `supposed`: which of its figures do not come from its maker, and why. */
  machines: { id: string; name: string; machine: Machine; source: string; supposed: Record<string, Text> }[]
  tools: Tool[]
  /** The same, of the reference tools: they are common ones, with no data sheet. */
  tools_supposed: Record<string, Text>
  threads: string[]
  library: LibraryPart[]
  programs: { camotics: ProgramInfo; freecad: ProgramInfo }
}

// ------------------------------------------------------------------------------------------------ the plans of the project
export interface PlanSummary {
  /** The name of its folder. */
  id: string
  /** Not null: it is the one that was there before of that plan, set aside because the person had changed something in it. */
  aside: string | null
  /** Of its `plan.json`: two plans made in the same second have the same `made_at`, never this. */
  sha256: string
  made_at: string
  rules: number | null
  name: Text
  part: PartRef
  material: Material
  machine: string
  minutes: number
  operations: number
  /** There is some error in it: it gives no G-code. */
  blocked: boolean
  /** The solid it was made from: the same, another one now, no longer there, or not known (the project does not answer). */
  design: 'same' | 'changed' | 'gone' | 'unknown'
  /** Its `plan.json` and its G-code: as the program left them, or not. */
  files: 'same' | 'changed'
}
/** `more`: how many older ones are left out, because they do not fit. */
export interface PlanList { plans: PlanSummary[]; unreadable: number; more: number; imported: string[] }

// ------------------------------------------------------------------------------------------------ the bridge (electron/machining.ts)
export type Doing = 'inspect' | 'plan' | 'import'
/** What travels with a running, failed or finished order: never paths of the computer. */
export interface About { do: Doing; part: PartRef | null }
export interface Running extends About { phase: string; done: number | null; total: number | null }
/** `code`: the program's, if it was the program that failed. */
export interface Failure extends About { text: string; code: string | null }
/** `setAside`: name the previous plan has now, if the person had changed something in it. */
export interface Done extends About { id: string; setAside: string | null }

export interface MachiningBridge {
  quePuede: () => Promise<unknown>
  hacer: (request: unknown) => Promise<unknown>
  cancelar: () => Promise<unknown>
  /** Gives the state of now on subscribing and each change: `{ estado, fallo, hecho? }`. */
  alCambiar: (f: (x: unknown) => void) => void
  /** `{ ok, bytes }`; with `plan.json`, its `sha256` too, which is how `ensenar` and `pdf` know they are of the plan on screen. */
  leer: (x: { id: string; file: string }) => Promise<unknown>
  lista: () => Promise<unknown>
  importar: () => Promise<unknown>
  ensenar: (x: { id: string; sha256: string; confirmed: boolean }) => Promise<unknown>
  pdf: (x: { id: string; sha256: string; lang: 'en' | 'es' }) => Promise<unknown>
}
