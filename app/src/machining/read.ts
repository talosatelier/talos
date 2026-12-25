// Reads what arrives of the machining contract (contracts/machining): checks each field and fills in what may be left out, with
// the defaults of model.py. A plan with something that is not understood is not shown at all: half a plan is a dangerous plan.
// Without DOM or Node: the page and the main process read with the same rules.

import {
  COATINGS, CONTROLLERS, COOLANTS, HOLDINGS, LEVELS, MACHINE_COOLANTS, MACHINE_KINDS, MATERIALS, MODES, NEEDS, OP_KINDS, PATH_KINDS, RIGIDITIES, SOURCES,
  SUBSYSTEMS, TOOL_CHANGES, TOOL_KINDS, TOOL_MATERIALS,
  type About, type Annotation, type Cost, type Done, type DrawingData, type Failure, type Features, type Inspect, type LibraryPart, type Machine, type MachiningBridge,
  type MachiningRequest, type Notice, type Operation, type PartRef, type Plan, type PlanList, type PlanSummary, type ProgramInfo, type Running, type Setup, type Stock,
  type Text, type Tool, type Vec3, type WhatCan,
} from './types.ts'

/** `message`: where in the data («operations[3].rpm»); what is said to the person is put by whoever catches it. */
export class Unreadable extends Error {}

type Read<T> = (x: unknown, at: string) => T
type Shape<T> = { [K in keyof T]-?: Read<T[K]> }

const bad = (at: string): never => { throw new Unreadable(at) }
const isObject = (x: unknown): x is Record<string, unknown> => x !== null && typeof x === 'object' && !Array.isArray(x)

const str = (max = 4000): Read<string> => (x, at) => (typeof x === 'string' && x.length <= max ? x : bad(at))
const matching = (re: RegExp): Read<string> => (x, at) => (typeof x === 'string' && re.test(x) ? x : bad(at))
const num = (min = -1e9, max = 1e9): Read<number> => (x, at) => (typeof x === 'number' && x >= min && x <= max ? x : bad(at))
/** Greater than zero. */
const above0: Read<number> = (x, at) => (typeof x === 'number' && x > 0 && x <= 1e12 ? x : bad(at))
const int = (min: number, max = 1e9): Read<number> => (x, at) => (Number.isSafeInteger(x) ? num(min, max)(x, at) : bad(at))
const bool: Read<boolean> = (x, at) => (typeof x === 'boolean' ? x : bad(at))
const oneOf = <const T extends string>(all: readonly T[]): Read<T> => (x, at) => (typeof x === 'string' && (all as readonly string[]).includes(x) ? (x as T) : bad(at))
const list = <T>(r: Read<T>, max = 10_000): Read<T[]> => (x, at) => (Array.isArray(x) && x.length <= max ? x.map((y, i) => r(y, `${at}[${i}]`)) : bad(at))
const some = <T>(r: Read<T>, n: number): Read<T[]> => (x, at) => (Array.isArray(x) && x.length === n ? list(r)(x, at) : bad(at))
const map = <T>(r: Read<T>): Read<Record<string, T>> => (x, at) => {
  if (!isObject(x)) return bad(at)
  // `fromEntries` defines the keys: one called `__proto__` stays a key.
  return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, r(v, `${at}.${k}`)]))
}
/** What the contract lets out: absent, its default. */
const or = <T>(r: Read<T>, def: T): Read<T> => (x, at) => (x === undefined ? def : r(x, at))
/** Null, or absent. */
const maybe = <T>(r: Read<T>): Read<T | null> => (x, at) => (x === undefined || x === null ? null : r(x, at))
/** What it knows of an object; other keys are of a later version and are left out. */
const obj = <T extends object>(shape: Shape<T>): Read<T> => (x, at) => {
  if (!isObject(x)) return bad(at)
  const o = {} as T
  for (const k of Object.keys(shape) as (keyof T & string)[]) {
    const v = shape[k](Object.hasOwn(x, k) ? x[k] : undefined, at === '' ? k : `${at}.${k}`)
    if (v !== undefined) o[k] = v
  }
  return o
}
/** Keys that stay out if they do not come (`Annotation`, `Cost`). */
const missing = <T>(r: Read<T>): Read<T | undefined> => (x, at) => (x === undefined ? undefined : r(x, at))

const ID = /^[a-z0-9][a-z0-9_-]{0,63}$/
const CODE = /^[a-z][a-z0-9_]*$/
const id = matching(ID)
/** The number of the rules a plan was made with. Without it (a plan from before there was one), of other rules: never taken for the ones of now. */
const rules = maybe(int(1))
const sha256 = matching(/^[0-9a-f]{64}$/)
const vec3 = some(num(), 3) as Read<Vec3>
const text: Read<Text> = obj<Text>({ en: str(), es: str() })
const positive = num(0)

export const isPlanId = (x: unknown): x is string => typeof x === 'string' && ID.test(x)

/** The files of a plan (or of the preview) the page may read, and up to what size. The G-code is not here: it is shown in its folder, after the safety list. */
const FILES: readonly (readonly [RegExp, number])[] = [
  [/^plan\.json$/, 32 << 20], [/^inspect\.json$/, 8 << 20], [/^part\.stl$/, 128 << 20],
  [/^result-[a-z0-9][a-z0-9_-]{0,63}\.stl$/, 128 << 20], [/^paths\/[a-z0-9][a-z0-9_-]{0,63}\.f32$/, 128 << 20],
]
/** Up to how many bytes that file of the contract may have, or null if it is not one the page reads. */
export const sizeLimit = (file: unknown): number | null => (typeof file === 'string' ? FILES.find(([re]) => re.test(file))?.[1] ?? null : null)

// ------------------------------------------------------------------------------------------------ what is asked for
const partRef: Read<PartRef> = (x, at) => {
  const p = obj<PartRef>({
    source: oneOf(SOURCES), assembly: maybe(str(255)), id: str(200), params: or(map(num()), {}), thickness_mm: maybe(above0),
    sha256: (y, where) => (y === undefined || y === null ? undefined : sha256(y, where)),
  })(x, at)
  if (p.id === '' || (p.source === 'assembly') !== (p.assembly !== null)) return bad(at)
  // It is the name of a file inside `machining/imported/`, never a path.
  if (p.source === 'imported' && (/[/\\\0]/.test(p.id) || p.id.startsWith('.'))) return bad(`${at}.id`)
  return p
}
const machine: Read<Machine> = obj<Machine>({
  controller: oneOf(CONTROLLERS), kind: or(oneOf(MACHINE_KINDS), 'router'), travel_mm: or(vec3, [300, 300, 80]), rpm_min: or(positive, 10000), rpm_max: or(above0, 24000),
  feed_max_mm_min: or(above0, 3000), plunge_max_mm_min: or(above0, 1000), rapid_mm_min: or(above0, 3000), spindle_w: or(positive, 0), rigidity: or(oneOf(RIGIDITIES), 'low'),
  atc: or(bool, false), homing: or(bool, false), probe: or(bool, false), coolant: or(list(oneOf(MACHINE_COOLANTS), 4), []), spinup_s: or(num(1, 60), 5),
  rigid_tapping: or(bool, false), name: or(str(200), ''),
})
const tool: Read<Tool> = obj<Tool>({
  id, number: int(1, 999), kind: oneOf(TOOL_KINDS), d_mm: above0, flutes: or(int(1, 12), 2), flute_length_mm: or(positive, 0), stickout_mm: or(positive, 0),
  shank_d_mm: or(positive, 0), holder_d_mm: or(positive, 0), material: or(oneOf(TOOL_MATERIALS), 'carbide'), coating: or(oneOf(COATINGS), 'none'), tip_angle_deg: maybe(num()),
  corner_radius_mm: or(positive, 0), thread: maybe(str(40)),
})
const stock: Read<Stock> = obj<Stock>({ auto: or(bool, true), size_mm: maybe(vec3), allowance_side_mm: or(positive, 3), allowance_top_mm: or(positive, 1) })
const annotation = obj<Annotation>({ thread: missing(str(40)), fit: missing(str(40)), plain: missing(bool) } as Shape<Annotation>)
const cost = obj<Cost>({ machine_eur_h: missing(positive), material_eur_kg: missing(positive), tool_eur: missing(map(positive)) } as Shape<Cost>)
/** The block TALOS works out by itself. Everything read is shared as it is: it is replaced, never changed in place. */
export const AUTO_STOCK: Stock = { auto: true, size_mm: null, allowance_side_mm: 3, allowance_top_mm: 1 }
const request: Read<MachiningRequest> = obj<MachiningRequest>({
  part: partRef, material: oneOf(MATERIALS), machine, tools: (x, at) => (Array.isArray(x) && x.length > 0 ? list(tool, 100)(x, at) : bad(at)),
  stock: or(stock, AUTO_STOCK), holding: or(oneOf(HOLDINGS), 'vise'), mode: or(oneOf(MODES), 'final'), tool_change: or(oneOf(TOOL_CHANGES), 'auto'),
  annotations: or(map(annotation), {}), overrides: or(map(map(num())), {}), cost: or(cost, {}),
})

// ------------------------------------------------------------------------------------------------ the solid
const notice: Read<Notice> = obj<Notice>({ code: matching(CODE), level: oneOf(LEVELS), text, at: maybe(vec3) })
const features: Read<Features> = obj<Features>({
  box_min: vec3, box_max: vec3, volume_mm3: above0, area_mm2: above0, min_wall_mm: maybe(positive), warnings: or(list(notice), []),
  holes: list(obj<Features['holes'][number]>({
    id, position: vec3, axis: vec3, d_mm: above0, depth_mm: above0, through: bool, bottom: or(oneOf(['open', 'flat', 'cone']), 'open'), stack: maybe(str(200)),
    thread: maybe(str(40)), fit: maybe(str(40)), suggests: maybe(str(40)), note: maybe(text),
  })),
  views: list(obj<Features['views'][number]>({
    up: vec3, floors: list(obj<{ z: number; area_mm2: number }>({ z: num(), area_mm2: positive })), hidden_mm2: positive, freeform_mm2: positive,
    min_corner_radius_mm: maybe(positive), min_gap_mm: maybe(positive),
  })),
})
const drawing: Read<DrawingData> = obj<DrawingData>({
  size: some(above0, 2) as Read<[number, number]>,
  paths: list(obj<DrawingData['paths'][number]>({ d: matching(/^[MLAZ0-9eE+\-., \n]*$/), kind: oneOf(PATH_KINDS) }), 50_000),
  texts: list(obj<DrawingData['texts'][number]>({ x: num(), y: num(), text, anchor: or(oneOf(['start', 'middle', 'end']), 'start'), size: or(above0, 3.5), angle: or(num(), 0) }), 5000),
})
const inspect: Read<Inspect> = obj<Inspect>({
  name: text, sha256, features, drawing, mass_g: map(positive) as Read<Inspect['mass_g']>, holes: or(map(some(num(), 2) as Read<[number, number]>), {}),
})

// ------------------------------------------------------------------------------------------------ the plan
const setup: Read<Setup> = obj<Setup>({
  id, n: int(1), title: text, up: vec3, matrix: some(some(num(), 4), 4), stock_mm: vec3, wcs: or(matching(/^G5[4-9]$/), 'G54'), holding: or(oneOf(HOLDINGS), 'vise'),
  grip_mm: or(positive, 0), keepout: or(list(some(num(), 6)), []),
  pins: or(list(obj<Setup['pins'][number]>({ x: num(), y: num(), d_mm: above0, depth_mm: above0 })), []),
  clamping: or(list(text), []), zero: or(list(text), []), reference: maybe(text),
})
const pair = some(num(), 2) as Read<[number, number]>
const time = obj<Operation['time']>({ cut: or(positive, 0), rapid: or(positive, 0), change: or(positive, 0), total: or(positive, 0) })
const operation: Read<Operation> = obj<Operation>({
  id, n: int(1), setup: id, kind: oneOf(OP_KINDS), title: text, goal: text, why_here: text, tool: id, z_top: num(), z_bottom: num(),
  holes: or(list(obj<Operation['holes'][number]>({ id: str(200), x: num(), y: num(), z_top: num(), z_bottom: num(), d_mm: above0, through: bool })), []),
  levels: or(list(num()), []), rpm: or(positive, 0), feed_mm_min: or(positive, 0), plunge_mm_min: or(positive, 0), vc_m_min: or(positive, 0), fz_mm: or(positive, 0),
  ap_mm: or(positive, 0), ae_mm: or(positive, 0), strategy: or(oneOf(['climb', 'conventional', 'none']), 'climb'),
  entry: or(oneOf(['helix', 'ramp', 'plunge', 'outside', 'none']), 'none'), ramp_deg: or(positive, 0), peck_mm: or(positive, 0), leave_side_mm: or(num(-0.1), 0),
  leave_floor_mm: or(positive, 0), tabs: maybe(obj<NonNullable<Operation['tabs']>>({ count: int(0), width_mm: above0, height_mm: above0 })), chamfer_mm: or(positive, 0),
  limited_by: or(list(oneOf(['rpm_max', 'rpm_min', 'feed_max', 'plunge_max', 'power', 'override'])), []), ranges: or(map(pair), {}),
  formulas: or(list(obj<Operation['formulas'][number]>({ name: str(), formula: str(), with: str(), value: num(), unit: str() })), []),
  sources: or(list(str()), []), power_w: maybe(positive), coolant: or(oneOf(COOLANTS), 'dry'), coolant_codes: or(list(oneOf(['M7', 'M8'])), []), coolant_why: maybe(text),
  change: or(oneOf(['atc', 'manual', 'none']), 'none'), change_steps: or(list(text), []),
  touch: maybe(obj<NonNullable<Operation['touch']>>({ x: num(), y: num(), z_mm: num(), flat_mm: positive, measure_mm: maybe(above0) })),
  quality: or(list(obj<Operation['quality'][number]>({ what: text, nominal_mm: maybe(num()), plus_mm: maybe(num()), minus_mm: maybe(num()), with: text })), []),
  notices: or(list(notice), []),
  editable: or(map(obj<Operation['editable'][string]>({ min: num(), max: num(), danger_above: maybe(num()), danger_below: maybe(num()), step: maybe(num()), calculated: maybe(num()) })), {}),
  manual: or(bool, false), time: or(time, { cut: 0, rapid: 0, change: 0, total: 0 }), files: or(list(str()), []), path: maybe(str(200)),
})
const plan = obj<Plan & { format: string }>({
  format: oneOf(['talos-machining-plan/1']), id, made_at: str(100), version: str(100), rules,
  part: obj<Plan['part']>({ ref: partRef, name: text, solid: maybe(str()), sha256, box_mm: vec3, volume_mm3: above0, mass_g: maybe(above0) }),
  request, material: obj<Plan['material']>({ id: oneOf(MATERIALS), name: text, hazards: list(text) }), tools: list(tool, 100), features, setups: list(setup, 100),
  operations: list(operation, 2000),
  simulation: obj<Plan['simulation']>({
    ok: bool, resolution_mm: above0, leftover_max_mm: maybe(positive), gouge_max_mm: maybe(positive), results: list(obj<{ setup: string; file: string }>({ setup: id, file: str(200) })),
    checks: list(obj<Plan['simulation']['checks'][number]>({ code: matching(CODE), level: oneOf(LEVELS), text, op: maybe(str(64)), setup: maybe(str(64)), at: maybe(vec3), value_mm: maybe(num()) })),
  }),
  second_opinion: obj<Plan['second_opinion']>({
    program: str(100), state: oneOf(['agrees', 'differs', 'failed', 'not_installed']), text, volume_mm3: maybe(positive), expected_mm3: maybe(positive),
  }),
  gcode: obj<Plan['gcode']>({
    blocked: list(text), mode: oneOf(['split', 'm6']),
    files: list(obj<Plan['gcode']['files'][number]>({
      file: str(400), kind: oneOf(['run', 'operation']), setup: id, tool: maybe(str(64)), operations: list(id), lines: int(0), minutes: positive,
    })),
  }),
  times: obj<Plan['times']>({ cut: positive, rapid: positive, change: positive, total: positive }),
  cost: maybe(obj<NonNullable<Plan['cost']>>({ total_eur: positive, lines: list(obj<{ what: Text; eur: number }>({ what: text, eur: positive })) })),
  safety: list(obj<Plan['safety'][number]>({ id, text })), notices: list(notice), not_covered: list(text),
  sources: map(obj<{ title: string; url: string }>({ title: str(), url: str() })),
})

/** What points from one part of the plan to another has to be there: whoever draws it does not look again. */
function joined(p: Plan): Plan {
  const setups = new Set(p.setups.map((s) => s.id))
  const tools = new Set(p.tools.map((x) => x.id))
  const ops = new Set(p.operations.map((o) => o.id))
  if (setups.size !== p.setups.length || ops.size !== p.operations.length || tools.size !== p.tools.length) return bad('id')
  // It is what stands between the plan and its files. Two lines with one name would be ticked as one.
  if (p.safety.length === 0 || new Set(p.safety.map((x) => x.id)).size !== p.safety.length) return bad('safety')
  p.operations.forEach((o, i) => {
    if (!setups.has(o.setup)) bad(`operations[${i}].setup`)
    if (!tools.has(o.tool)) bad(`operations[${i}].tool`)
    if (o.path !== null && (!o.path.startsWith('paths/') || sizeLimit(o.path) === null)) bad(`operations[${i}].path`)
  })
  p.simulation.results.forEach((r, i) => { if (!setups.has(r.setup) || !r.file.startsWith('result-') || sizeLimit(r.file) === null) bad(`simulation.results[${i}]`) })
  p.simulation.checks.forEach((c, i) => {
    if (c.op !== null && !ops.has(c.op)) bad(`simulation.checks[${i}].op`)
    if (c.setup !== null && !setups.has(c.setup)) bad(`simulation.checks[${i}].setup`)
  })
  return p
}

/** All the bridge gives is of another process: each of these throws `Unreadable` with where it stopped understanding. */
export const readRequest = (x: unknown): MachiningRequest => request(x, '')
export const readPart = (x: unknown): PartRef => partRef(x, 'part')
export const readMachine = (x: unknown): Machine => machine(x, 'machine')
export const readTools = (x: unknown): Tool[] => list(tool, 100)(x, 'tools')
export const readHolding = oneOf(HOLDINGS)
export const readToolChange = oneOf(TOOL_CHANGES)
export const readCost = (x: unknown): Cost => cost(x, 'cost')
export const readPlan = (x: unknown): Plan => {
  const { format: _, ...p } = plan(x, '')
  return joined(p)
}
/** The plan of that folder. One set aside is called `<id>_<n>` and keeps inside the id it had: it goes by the name of its folder. */
export function readPlanIn(folder: string, x: unknown): { plan: Plan; aside: string | null } {
  const p = readPlan(x)
  if (p.id === folder) return { plan: p, aside: null }
  return /^(.+)_[1-9][0-9]*$/.exec(folder)?.[1] === p.id ? { plan: { ...p, id: folder }, aside: p.id } : bad('id')
}
/** The errors said anywhere in the plan: with one, it gives no files. */
export const errorsOf = (p: Plan): Text[] => [...p.simulation.checks, ...p.notices, ...p.operations.flatMap((o) => o.notices)].filter((x) => x.level === 'error').map((x) => x.text)
export const hasErrors = (p: Plan): boolean => !p.simulation.ok || errorsOf(p).length > 0
/** What the program leaves in `machining.json`: each file of the plan as it was written. */
export const readLeft = (x: unknown): Map<string, { bytes: number; sha256: string }> => {
  const { files } = obj<{ format: string; files: { file: string; bytes: number; sha256: string }[] }>({
    format: oneOf(['talos-machining-files/1']), files: list(obj<{ file: string; bytes: number; sha256: string }>({ file: str(400), bytes: int(0, 1e12), sha256 })),
  })(x, '')
  return new Map(files.map(({ file, ...is }) => [file, is]))
}
export const readInspect = (x: unknown): Inspect => {
  if (!isObject(x) || x.format !== 'talos-machining-inspect/1') bad('format')
  return inspect(x, '')
}

const program: Read<ProgramInfo> = obj<ProgramInfo>({ available: bool, version: maybe(str(200)), why: maybe(text) })
const whatCan: Read<WhatCan> = obj<WhatCan>({
  version: str(100), rules,
  materials: list(obj<WhatCan['materials'][number]>({
    id: oneOf(MATERIALS), name: text, hazards: list(text), coolant: obj<WhatCan['materials'][number]['coolant']>({ preferred: list(str(40)), allowed: list(str(40)), forbidden: list(str(40)) }),
  })),
  controllers: list(obj<WhatCan['controllers'][number]>({ id: oneOf(CONTROLLERS), name: str(200), atc: bool, canned_cycles: bool })),
  machines: list(obj<WhatCan['machines'][number]>({ id: str(200), name: str(200), machine, source: str(), supposed: or(map(text), {}) })),
  tools: list(tool, 100), tools_supposed: or(map(text), {}), threads: list(str(40)),
  library: list(obj<LibraryPart>({
    id: str(200), name: text, subsystem: oneOf(SUBSYSTEMS), description: text, material: oneOf(MATERIALS), holding: maybe(oneOf(HOLDINGS)), difficulty: int(1, 3) as Read<1 | 2 | 3>, needs: oneOf(NEEDS),
    params: list(obj<LibraryPart['params'][number]>({ id: str(100), name: text, default: num(), min: num(), max: num(), step: above0, unit: or(maybe(oneOf(['mm'])), 'mm') })), minutes: maybe(positive), critical: list(text),
    // A thumbnail that is not understood is not a reason to be left without the library.
    thumb: (x, at) => { try { return maybe(drawing)(x, at) } catch { return null } },
  })),
  programs: obj<WhatCan['programs']>({ camotics: program, freecad: program }),
})
export const readWhatCan = (x: unknown): WhatCan => whatCan(x, '')

/** What the list says of a plan, out of its `plan.json`. The rest is put by whoever looks at the disk. */
export function summaryOf(p: Plan): Omit<PlanSummary, 'design' | 'files' | 'aside' | 'sha256'> {
  return {
    id: p.id, made_at: p.made_at, rules: p.rules, name: p.part.name, part: p.part.ref, material: p.material.id, machine: p.request.machine.name, minutes: p.times.total, operations: p.operations.length,
    blocked: p.gcode.blocked.length > 0 || hasErrors(p),
  }
}
export const readList = (x: unknown): PlanList => obj<PlanList>({
  plans: list(obj<PlanSummary>({
    id, aside: maybe(id), sha256, made_at: str(100), rules, name: text, part: partRef, material: oneOf(MATERIALS), machine: str(200), minutes: positive, operations: int(0), blocked: bool,
    design: oneOf(['same', 'changed', 'gone', 'unknown']), files: oneOf(['same', 'changed']),
  })),
  unreadable: int(0), more: int(0), imported: list(str(200)),
})(x, '')

// ------------------------------------------------------------------------------------------------ the bridge
export function machiningBridge(x: unknown): MachiningBridge | null {
  return isObject(x) && ['quePuede', 'hacer', 'cancelar', 'alCambiar', 'leer', 'lista', 'importar', 'ensenar', 'pdf'].every((k) => typeof x[k] === 'function')
    ? (x as unknown as MachiningBridge) : null
}

const count = (x: unknown): number | null => (Number.isSafeInteger(x) && (x as number) >= 0 ? (x as number) : null)
const words = (x: unknown, max = 4000): string | null => (typeof x === 'string' && x.trim() !== '' ? x.slice(0, max) : null)
function about(x: unknown): About | null {
  if (!isObject(x) || (x.do !== 'inspect' && x.do !== 'plan' && x.do !== 'import')) return null
  try {
    return { do: x.do, part: x.part === null || x.part === undefined ? null : readPart(x.part) }
  } catch {
    return null
  }
}
/** What `alCambiar` gives, with the names of the app's runner (programa-aparte.ts). Whatever is not understood is as if it were not there. */
export function readState(x: unknown): { running: Running | null; failure: Failure | null; done: Done | null } {
  const o = isObject(x) ? x : {}
  const [e, f, h] = [o.estado, o.fallo, o.hecho].map((y) => (isObject(y) ? y : null))
  const [running, failure, done] = [about(e), about(f), about(h)]
  return {
    running: running && { ...running, phase: words(e!.fase, 40) ?? '', done: count(e!.hecho), total: count(e!.total) },
    failure: failure && { ...failure, text: words(f!.texto) ?? '', code: words(f!.codigo, 40) },
    done: done && typeof h!.id === 'string' ? { ...done, id: h!.id, setAside: typeof h!.setAside === 'string' ? h!.setAside.slice(0, 600) : null } : null,
  }
}

/**
 * The moves of an operation (`paths/<id>.f32`): rows of `kind` (0 rapid, 1 feed), `x`, `y`, `z` where it gets to; the first is where
 * it starts. Checked whole: one odd number would draw the tool anywhere.
 */
export function readMoves(bytes: Uint8Array): Float32Array {
  if (bytes.byteLength === 0 || bytes.byteLength % 16 !== 0) bad('length')
  // A copy, aligned to 4 bytes; every computer the app runs on is little-endian, like the file.
  const rows = new Float32Array(bytes.slice().buffer)
  for (let i = 0; i < rows.length; i++) {
    if (!Number.isFinite(rows[i]!) || (i % 4 === 0 && rows[i] !== 0 && rows[i] !== 1)) bad(`row ${Math.floor(i / 4)}`)
  }
  return rows
}
