// Reads what arrives of the electronics contract (contracts/electronics): every field is checked, and what points at something has to find
// it there, so whoever draws it does not look again. A design with something that is not understood is not shown at all.
// Without DOM or Node: the page and the main process read with the same rules.

import type { About, DesignEntry, DesignList, DesignRef, Done, ElectronicsBridge, Example, Failure, LibraryEntry, Running, WhatCan } from './bridge.ts'
import type { AtTemperature, Check, Component, Connector, Design, Device, Figure, Finding, Function, Link, Net, Opened, Part, Pin, Placed, Selection, Shape as PartShape, Source, Text, Unseen, Vec2, Vec3, Wire } from './types.ts'

/** `message`: where in the data («design.nets[3].pins[1]»); what is said to the person is put by whoever catches it. */
export class Unreadable extends Error {}

type Read<T> = (x: unknown, at: string) => T
type Fields<T> = { [K in keyof T]-?: Read<T[K]> }

const bad = (at: string): never => { throw new Unreadable(at) }
const isObject = (x: unknown): x is Record<string, unknown> => x !== null && typeof x === 'object' && !Array.isArray(x)
const str = (max = 4000): Read<string> => (x, at) => (typeof x === 'string' && x.length <= max ? x : bad(at))
const matching = (re: RegExp): Read<string> => (x, at) => (typeof x === 'string' && re.test(x) ? x : bad(at))
const num = (min = -1e9, max = 1e9): Read<number> => (x, at) => (typeof x === 'number' && x >= min && x <= max ? x : bad(at))
const above0: Read<number> = (x, at) => (typeof x === 'number' && x > 0 && x <= 1e9 ? x : bad(at))
const int = (min: number, max = 1e9): Read<number> => (x, at) => (Number.isSafeInteger(x) ? num(min, max)(x, at) : bad(at))
const bool: Read<boolean> = (x, at) => (typeof x === 'boolean' ? x : bad(at))
const oneOf = <const T extends string | number>(all: readonly T[]): Read<T> => (x, at) => ((all as readonly unknown[]).includes(x) ? (x as T) : bad(at))
const list = <T>(r: Read<T>, max = 10_000): Read<T[]> => (x, at) => (Array.isArray(x) && x.length <= max ? x.map((y, i) => r(y, `${at}[${i}]`)) : bad(at))
const some = <T>(r: Read<T>, n: number): Read<T[]> => (x, at) => (Array.isArray(x) && x.length === n ? list(r)(x, at) : bad(at))
const map = <T>(r: Read<T>): Read<Record<string, T>> => (x, at) => {
  if (!isObject(x)) return bad(at)
  // `fromEntries` defines the keys: one called `__proto__` stays a key.
  return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, r(v, `${at}.${k}`)]))
}
const maybe = <T>(r: Read<T>): Read<T | null> => (x, at) => (x === null ? null : r(x, at))
/** Keys that stay out if they do not come. */
const missing = <T>(r: Read<T>): Read<T | undefined> => (x, at) => (x === undefined ? undefined : r(x, at))
/** What it knows of an object; other keys are of a later version and are left out. */
const obj = <T extends object>(fields: Fields<T>): Read<T> => (x, at) => {
  if (!isObject(x)) return bad(at)
  const o = {} as T
  for (const k of Object.keys(fields) as (keyof T & string)[]) {
    const v = fields[k](Object.hasOwn(x, k) ? x[k] : undefined, at === '' ? k : `${at}.${k}`)
    if (v !== undefined) o[k] = v
  }
  return o
}

/** Of a file: a design, or a part of the library. */
const FILE_ID = /^[a-z0-9][a-z0-9_-]{0,63}$/
const ID = /^[A-Za-z0-9][A-Za-z0-9_+.-]{0,63}$/
const PIN = /^[^\s:]{1,60}$/
const COLOUR = /^#[0-9a-fA-F]{6}$/
const fileId = matching(FILE_ID)
const id = matching(ID)
const vec2 = some(num(), 2) as Read<Vec2>
const vec3 = some(num(), 3) as Read<Vec3>
const text: Read<Text> = obj<Text>({ en: str(), es: str() })
const name = str(200)
const FUNCTIONS = ['power', 'ground', 'gpio', 'analog', 'pwm', 'i2c', 'spi', 'uart', 'usb', 'can', 'rs485', 'servo', 'phase', 'control'] as const satisfies readonly Function[]
const ORIGINS = ['source', 'measured', 'assumed', 'not_published', 'not_read'] as const
const fn = oneOf(FUNCTIONS)

export const isDesignId = (x: unknown): x is string => typeof x === 'string' && FILE_ID.test(x)

/** The files of the preview the page may read, and up to what size. */
const FILES: readonly (readonly [RegExp, number])[] = [[/^design\.json$/, 64 << 20], [/^[a-z0-9][a-z0-9_-]{0,63}\.stl$/, 128 << 20], [/^[a-z0-9][a-z0-9_-]{0,63}\.glb$/, 32 << 20]]
/** Up to how many bytes that file of the contract may have, or null if it is not one the page reads. */
export const sizeLimit = (file: unknown): number | null => (typeof file === 'string' ? FILES.find(([re]) => re.test(file))?.[1] ?? null : null)

// ------------------------------------------------------------------------------------------------ a part
const from = { origin: oneOf(ORIGINS), source: missing(name), at: missing(name), note: missing(str()), condition: missing(text) }
const figure: Read<Figure> = obj<Figure>({ value: maybe(num()), ...from } as Fields<Figure>)
/** Where something comes from, without its value. */
const stated: Read<Omit<Figure, 'value'>> = obj<Omit<Figure, 'value'>>(from as Fields<Omit<Figure, 'value'>>)
const ofPin = missing(stated)
const fieldsOfPin: Read<Pin> = obj<Pin>({
  id: matching(PIN), name, function: fn, type: oneOf(['in', 'out', 'bidir', 'open_drain', 'passive', 'power_in', 'power_out', 'not_connected']), alternates: list(name, 200),
  level_v: maybe(num()), max_v: maybe(num()), abs_max_v: missing(maybe(num(-1000, 1000))), max_a: maybe(num()), role: maybe(str(40)), peak_a: missing(maybe(num())), needed: bool, origin: oneOf(ORIGINS), source: missing(name), at: missing(name), condition: missing(text),
  figures_from: missing(obj<NonNullable<Pin['figures_from']>>({ level_v: ofPin, max_v: ofPin, abs_max_v: ofPin, max_a: ofPin, peak_a: ofPin, alternates: ofPin } as Fields<NonNullable<Pin['figures_from']>>)),
} as Fields<Pin>)
/** What breaks it is never under what may be put on it. */
const pin: Read<Pin> = (x, at) => {
  const p = fieldsOfPin(x, at)
  return typeof p.abs_max_v === 'number' && p.max_v !== null && p.abs_max_v < p.max_v ? bad(`${at}.abs_max_v`) : p
}
const points = list(obj<AtTemperature>({ temp_c: num(-273, 1000), value: num(0, 1e4), source: missing(name), at: missing(name) } as Fields<AtTemperature>), 50)
/** From the coldest to the hottest, and each temperature once. */
const heat: Read<AtTemperature[]> = (x, at) => {
  const all = points(x, at)
  return all.length > 0 && all.every((p, i) => i === 0 || p.temp_c > all[i - 1]!.temp_c) ? all : bad(at)
}
const shape: Read<PartShape> = (x, at) => {
  const looks = { colour: matching(COLOUR), metal: bool }
  return isObject(x) && x.kind === 'cylinder' ? obj<Extract<PartShape, { kind: 'cylinder' }>>({ kind: oneOf(['cylinder']), at: vec3, axis: vec3, d_mm: above0, length_mm: above0, ...looks })(x, at)
    : obj<Extract<PartShape, { kind: 'box' }>>({ kind: oneOf(['box']), at: vec3, size_mm: vec3, radius_mm: num(0), ...looks })(x, at)
}
const part: Read<Part> = obj<Part>({
  format: oneOf(['talos-electronic-part/1']), id: fileId, name, maker: name,
  kind: oneOf(['foc_driver', 'mcu_board', 'sbc', 'imu', 'encoder', 'servo_bus', 'motor', 'regulator', 'battery', 'connector', 'distribution', 'fuse', 'switch', 'estop', 'can_transceiver', 'charger']),
  summary: text, summary_from: missing(list(obj<{ source: string; at?: string }>({ source: name, at: missing(name) } as Fields<{ source: string; at?: string }>))),
  conditions: missing(list(obj<NonNullable<Part['conditions']>[number]>({ text, source: missing(name), at: missing(name) } as Fields<NonNullable<Part['conditions']>[number]>))), drawn: obj<Part['drawn']>({ by: name, from: maybe(str()), licence: maybe(name), note: maybe(text) }), model: maybe(name),
  board: maybe(obj<NonNullable<Part['board']>>({
    outline: list(vec2), thickness_mm: above0, colour: matching(COLOUR), holes: list(obj<{ at: Vec2; d_mm: number }>({ at: vec2, d_mm: above0 })),
    placed: list(obj<Placed>({ ref: name, package: name, value: name, at: vec2, rotation: num(), side: oneOf(['top', 'bottom']), size_mm: vec3 })),
  })),
  shapes: list(shape),
  connectors: list(obj<Connector>({ id: name, family: name, ways: int(1, 1000), rows: oneOf([1, 2]), at: vec3, out: vec3, along: vec3, pitch_mm: num(0), pad_mm: missing(above0), hole_mm: missing(above0) } as Fields<Connector>)),
  pins: list(pin), banks: list(obj<Part['banks'][number]>({ name: text, left: list(name), right: list(name), verified: bool })),
  devices: list(obj<Device>({ id: name, name, kind: name, pins: list(pin) })), links: list(obj<Link>({ id: name, function: fn, level_v: maybe(num()), pins: list(name), one_way: missing(bool), position: missing(str(40)) } as Fields<Link>)),
  own_switches: missing(list(obj<{ id: string; pins: string[] }>({ id: name, pins: list(name) }))),
  shared_limits: missing(list(obj<NonNullable<Part['shared_limits']>[number]>({ id: name, name: text, pins: list(name), max_a: figure, raised: missing(obj<{ setting: string; max_a: Figure }>({ setting: name, max_a: figure })) } as Fields<NonNullable<Part['shared_limits']>[number]>))),
  electrical: obj<Part['electrical']>({
    supply_min_v: figure, supply_max_v: figure, supply_abs_max_v: figure, typical_a: figure, max_a: figure, max_a_at: missing(heat), efficiency: missing(figure), linear: missing(bool), can_termination: maybe(oneOf(['fixed', 'selectable', 'none'])),
    can_termination_from: ofPin, max_charge_a: missing(figure), cuts_itself: missing(bool), cuts_itself_from: ofPin,
    i2c: maybe(obj<NonNullable<Part['electrical']['i2c']>>({ default_address: int(0, 127), addresses: list(int(0, 127)), pullup_ohm: maybe(above0) })),
  } as Fields<Part['electrical']>),
  sources: list(obj<Source>({ id: name, title: str(), url: str(), read: name, revision: missing(name), kind: missing(oneOf(['maker', 'other'])) } as Fields<Source>)),
} as Fields<Part>)

// ------------------------------------------------------------------------------------------------ a design
const setting: Read<number | boolean | string> = (x, at) => (typeof x === 'boolean' ? x : typeof x === 'string' ? str(200)(x, at) : num()(x, at))
const design: Read<Design> = obj<Design>({
  format: oneOf(['talos-electronics/1']), id: fileId, name: text, description: text, built: bool, assembly: maybe(str(255)),
  components: list(obj<Component>({ id, part: fileId, label: text, position_mm: vec3, rotation: some(vec3, 3) as Read<Component['rotation']>, body: maybe(name), settings: map(setting) }), 500),
  nets: list(obj<Net>({ id, name, function: fn, voltage_v: maybe(num()), pins: list(name) }), 2000),
  cables: list(obj<Design['cables'][number]>({ id, name: text, function: fn, twisted: bool }), 1000),
  wires: list(obj<Wire>({ id, net: id, from: name, to: name, cable: maybe(id), awg: maybe(num(0, 50)), colour: maybe(matching(COLOUR)), d_mm: above0, path_mm: list(vec3) }), 2000),
})
/** What the program says of a design, however long: what is wrong in it is not hidden because it takes many words to say it. */
const SAID = 4000
const cutAt = (s: string): string => (s.length > SAID ? `${s.slice(0, SAID - 1)}…` : s)
const said: Read<Text> = (x, at) => { const { en, es } = obj<Text>({ en: str(Infinity), es: str(Infinity) })(x, at); return { en: cutAt(en), es: cutAt(es) } }
const unseen: Read<Unseen> = (x, at) => ({ ...said(x, at), ...obj<Pick<Unseen, 'danger'>>({ danger: missing(said) })(x, at) })
const finding: Read<Finding> = obj<Finding>({
  // Any code: one that this page does not know goes by its level and its text.
  code: matching(/^[a-z][a-z0-9_]{0,63}$/), level: oneOf(['error', 'warning', 'info']), text: said, at: list(obj<{ kind: Selection['kind']; id: string }>({ kind: oneOf(['component', 'pin', 'net', 'wire']), id: name }) as Read<Selection>),
})
const check: Read<Check> = obj<Check>({
  format: oneOf(['talos-electronics-check/1']), rules: int(0), findings: list(finding), checked: list(name), not_checked: list(unseen),
  wires: map(obj<Check['wires'][string]>({ length_mm: num(0), min_radius_mm: maybe(num(0)), resistance_ohm: maybe(num(0)) })),
})
const opened: Read<Opened> = obj<Opened>({
  format: oneOf(['talos-electronics-opened/1']), design, parts: map(part), check, mechanics: list(obj<Opened['mechanics'][number]>({ id: name, name: text, file: name })), models: map(name),
})

const unique = (ids: string[], at: string): Set<string> => {
  const all = new Set(ids)
  return all.size === ids.length ? all : bad(at)
}
/** All the pins of a part: those of its connectors and those of its chips. */
export const pinsOf = (p: Part): Pin[] => [...p.pins, ...p.devices.flatMap((d) => d.pins)]

/** What points at something finds it there. */
function joined(o: Opened): Opened {
  const { design: d } = o
  const pins = new Map<string, Set<string>>()
  for (const [k, p] of Object.entries(o.parts)) {
    const at = `parts.${k}`
    if (p.id !== k) bad(`${at}.id`)
    const its = unique(pinsOf(p).map((x) => x.id), `${at}.pins`)
    pins.set(k, its)
    unique(p.links.map((l) => l.id), `${at}.links`)
    p.banks.forEach((b, i) => { if ([...b.left, ...b.right].some((x) => !its.has(x))) bad(`${at}.banks[${i}]`) })
    p.links.forEach((l, i) => { if (l.pins.some((x) => !its.has(x))) bad(`${at}.links[${i}]`) })
  }
  const parts = new Map(d.components.map((c, i) => [c.id, pins.get(c.part) ?? bad(`design.components[${i}].part`)]))
  unique(d.components.map((c) => c.id), 'design.components')
  const nets = unique(d.nets.map((n) => n.id), 'design.nets')
  const cables = unique(d.cables.map((c) => c.id), 'design.cables')
  const wires = unique(d.wires.map((w) => w.id), 'design.wires')
  const there = (x: string): boolean => {
    const { component, pin: its } = splitPin(x)
    return parts.get(component)?.has(its) === true
  }
  d.nets.forEach((n, i) => n.pins.forEach((x, j) => { if (!there(x)) bad(`design.nets[${i}].pins[${j}]`) }))
  d.wires.forEach((w, i) => {
    if (!nets.has(w.net)) bad(`design.wires[${i}].net`)
    if (w.cable !== null && !cables.has(w.cable)) bad(`design.wires[${i}].cable`)
    if (!there(w.from)) bad(`design.wires[${i}].from`)
    if (!there(w.to)) bad(`design.wires[${i}].to`)
  })
  o.check.findings.forEach((f, i) => f.at.forEach((s, j) => {
    if (!(s.kind === 'pin' ? there(s.id) : s.kind === 'net' ? nets.has(s.id) : s.kind === 'wire' ? wires.has(s.id) : parts.has(s.id))) bad(`check.findings[${i}].at[${j}]`)
  }))
  o.mechanics.forEach((m, i) => { if (!m.file.endsWith('.stl') || sizeLimit(m.file) === null) bad(`mechanics[${i}].file`) })
  for (const [k, file] of Object.entries(o.models)) if (!Object.hasOwn(o.parts, k) || !file.endsWith('.glb') || sizeLimit(file) === null) bad(`models.${k}`)
  return o
}

/** `knee_l:J2.1` → `knee_l` and `J2.1`. */
export function splitPin(x: string): { component: string; pin: string } {
  const i = x.indexOf(':')
  return { component: x.slice(0, i), pin: x.slice(i + 1) }
}

/** All the bridge gives is of another process: each of these throws `Unreadable` with where it stopped understanding. */
/** `rules`: whether what they say is going to be shown. If not, it is not looked at either: what is wrong in it does not keep the design from being seen. */
export const readOpened = (x: unknown, rules = true): Opened => joined(opened(rules || !isObject(x) || !isObject(x.check) ? x : { ...x, check: { ...x.check, findings: [], not_checked: [], checked: [] } }, ''))
export const readDesignRef = (x: unknown): DesignRef => obj<DesignRef>({ source: oneOf(['example', 'project']), id: fileId })(x, 'design')
export const readWhatCan = (x: unknown): WhatCan => obj<WhatCan>({
  version: str(100), rules: int(0), examples: list(obj<Example>({ id: fileId, name: text, description: text }), 100),
  parts: list(obj<LibraryEntry>({ id: fileId, name, maker: name, kind: name }), 5000),
})(x, '')
export const readList = (x: unknown): DesignList => obj<DesignList>({
  designs: list(obj<DesignEntry>({ id: fileId, name: maybe(text), sha256: maybe(matching(/^[0-9a-f]{64}$/)) }), 500), misnamed: list(str(1000), 500), more: int(0), project: bool, trouble: maybe(str()),
})(x, '')
/** The name a file of the project gives its design, or null if it is not one. It is read whole when it is opened. */
export function nameIn(x: unknown): Text | null {
  try {
    return isObject(x) && x.format === 'talos-electronics/1' ? text(x.name, 'name') : null
  } catch {
    return null
  }
}

// ------------------------------------------------------------------------------------------------ the bridge
export function electronicsBridge(x: unknown): ElectronicsBridge | null {
  return isObject(x) && ['quePuede', 'hacer', 'cancelar', 'alCambiar', 'leer', 'lista'].every((k) => typeof x[k] === 'function') ? (x as unknown as ElectronicsBridge) : null
}

const words = (x: unknown, max = 4000): string | null => (typeof x === 'string' && x.trim() !== '' ? x.slice(0, max) : null)
function about(x: unknown): About | null {
  try {
    return isObject(x) && x.do === 'open' ? { do: 'open', design: readDesignRef(x.design) } : null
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
    running: running && { ...running, phase: words(e!.fase, 40) ?? '' },
    failure: failure && { ...failure, text: words(f!.texto) ?? '', code: words(f!.codigo, 40) },
    done: done && Number.isSafeInteger(h!.turn) ? { ...done, sha256: words(h!.sha256, 64), turn: h!.turn as number } : null,
  }
}
