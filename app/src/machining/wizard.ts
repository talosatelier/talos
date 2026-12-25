// The rules of the wizard that need no screen: what is written in a number box, the filters of the library, what can be said of a
// hole, and the tool magazine.

import type { Annotation, Controller, Hole, LibraryPart, Machine, Material, Needs, Text, Tool, Vec3, WhatCan } from './types.ts'

/** «24.000», «1,500,000»: groups of three after a mark, always the same one. */
const THOUSANDS = /^-?[1-9]\d{0,2}(?:(?:\.\d{3})+|(?:,\d{3})+)$/

/**
 * What the person has written in any box of «Machining», or null if it is not a number between `min` and `max`. Both decimal marks count,
 * and a space before three digits always separates thousands. With no decimals (rpm, feeds, W), so does a mark: «24.000» rpm is not 24,
 * and any other mark is not guessed. With decimals a mark never does: «3.175» mm is 1/8 in (`otherReading` tells when it could be both).
 */
export function readNumber(text: string, decimals: number, min = -Infinity, max = Infinity): number | null {
  const s = text.trim().replace(/(?<=\d)\s(?=\d{3}(?:\D|$))/g, '').replace('\u2212', '-')
  const plain = decimals > 0 ? s.replace(',', '.') : THOUSANDS.test(s) ? s.replace(/[.,]/g, '') : s
  if (!(decimals > 0 ? /^-?(\d+\.?\d*|\.\d+)$/ : /^-?\d+$/).test(plain)) return null
  const x = Number(Number(plain).toFixed(decimals))
  return x >= min && x <= max ? x : null
}

/** What «1.200» would be with its mark as a thousands one, if it has been read as a decimal one and both would do; if not, null. */
export function otherReading(text: string, decimals: number, min: number, max: number): number | null {
  const s = text.trim()
  if (decimals === 0 || !THOUSANDS.test(s) || readNumber(s, decimals, min, max) === null) return null
  return readNumber(s, 0, min, max)
}

/** The limits as they are told with those decimals, rounded inwards: a limit that is told is a number that is taken. */
export function limitsShown(min: number, max: number, decimals: number): [number, number] {
  const step = 10 ** -decimals
  const near = (x: number) => Number(x.toFixed(decimals))
  const lo = near(min) < min ? near(min + step) : near(min)
  const hi = near(max) > max ? near(max - step) : near(max)
  return lo <= hi ? [lo, hi] : [min, max]
}

// ------------------------------------------------------------------------------------------------ the library
export interface LibraryFilter {
  material: Material | null
  /** The machine the person has: with one that can do more, what a simpler one does also fits. */
  machine: Needs | null
  /** At most these minutes. */
  minutes: number | null
  /** At most this difficulty. */
  difficulty: 1 | 2 | 3 | null
}
export const NO_FILTER: LibraryFilter = { material: null, machine: null, minutes: null, difficulty: null }
const CAN_DO: Readonly<Record<Needs, number>> = { router3: 0, mill3: 1, axis4: 2 }

/** One whose time is not known does not fit in any limit of time: it is not known if it fits. */
export function filterLibrary(all: readonly LibraryPart[], f: LibraryFilter): LibraryPart[] {
  return all.filter((p) => (f.material === null || p.material === f.material) && (f.machine === null || CAN_DO[p.needs] <= CAN_DO[f.machine])
    && (f.minutes === null || (p.minutes !== null && p.minutes <= f.minutes)) && (f.difficulty === null || p.difficulty <= f.difficulty))
}

/** The measures a part of the library starts with. */
export const defaultsOf = (p: LibraryPart): Record<string, number> => Object.fromEntries(p.params.map((x) => [x.id, x.default]))

// ------------------------------------------------------------------------------------------------ the holes
/** 3 of «M3», 2.5 of «M2.5»; null if it is not a metric one. */
export function nominalOf(thread: string): number | null {
  const m = /^M(\d+(?:\.\d+)?)/.exec(thread)
  return m ? Number(m[1]) : null
}

/** The threads that hole could take: its tap drill is somewhat smaller than the thread. What the program proposes goes first. */
export function threadsFor(h: Hole, threads: readonly string[]): string[] {
  const fit = threads.filter((x) => {
    const d = nominalOf(x)
    return d !== null && d > h.d_mm && d <= h.d_mm * 1.35
  })
  return [...new Set([h.thread, h.suggests, ...fit].filter((x): x is string => x !== null))]
}

/** The value of its choice on the list: `thread:M3`, `fit:H7`, `plain`, or empty if nothing has been said of it. */
export function saidOf(a: Annotation | undefined): string {
  if (!a) return ''
  return a.thread ? `thread:${a.thread}` : a.fit ? `fit:${a.fit}` : a.plain ? 'plain' : ''
}
export function annotationOf(value: string): Annotation | null {
  const [kind, what] = value.split(':')
  return kind === 'thread' && what ? { thread: what } : kind === 'fit' && what ? { fit: what } : kind === 'plain' ? { plain: true } : null
}

/** The holes that look like a thread and nobody has said if they are: a question, never taken for granted. */
export const undecided = (holes: readonly Hole[], said: Readonly<Record<string, Annotation>>): Hole[] =>
  holes.filter((h) => h.suggests !== null && h.thread === null && h.fit === null && saidOf(said[h.id]) === '')

/** Closer than this, two holes are in the same place (mm). */
const SAME_PLACE = 0.01

/**
 * What was said of the holes of a part, put on those it has now: the names are given in order, and one hole more makes «h2» another one. The
 * same hole is the one of that diameter on the same axis. `lost`: of how many there is no longer any; it is never put on another.
 */
export function carryOver(said: Readonly<Record<string, Annotation>>, before: readonly Hole[], now: readonly Hole[]): { said: Record<string, Annotation>; lost: number } {
  const out: Record<string, Annotation> = {}
  let lost = 0
  for (const [id, a] of Object.entries(said)) {
    const old = before.find((h) => h.id === id)
    const there = old ? now.filter((h) => !Object.hasOwn(out, h.id) && sameAxis(old, h) && Math.abs(old.d_mm - h.d_mm) <= SAME_PLACE) : []
    // Two on the same axis (one on each side of a fork): the nearest.
    const [mine] = there.sort((x, y) => Math.hypot(...apart(old!, x)) - Math.hypot(...apart(old!, y)))
    if (mine) out[mine.id] = a
    else lost++
  }
  return { said: out, lost }
}
const apart = (a: Hole, b: Hole): Vec3 => [b.position[0] - a.position[0], b.position[1] - a.position[1], b.position[2] - a.position[2]]
function sameAxis(a: Hole, b: Hole): boolean {
  const cross = ([x, y, z]: Vec3, [u, v, w]: Vec3): number => Math.hypot(y * w - z * v, z * u - x * w, x * v - y * u)
  return cross(a.axis, b.axis) < 1e-3 && cross(a.axis, apart(a, b)) <= SAME_PLACE
}

// ------------------------------------------------------------------------------------------------ the tools
/** Tool changes inside one file (T M6): only LinuxCNC waits for them. grbl gives an error, and FluidNC and gSender may go on cutting. */
export const takesM6 = (controller: Controller): boolean => controller === 'linuxcnc'

export function newTool(all: readonly Tool[]): Tool {
  const free = (taken: Set<number>) => { let n = 1; while (taken.has(n)) n++; return n }
  const number = free(new Set(all.map((x) => x.number)))
  const ids = new Set(all.map((x) => x.id))
  let n = number
  while (ids.has(`tool-${n}`)) n++
  return {
    id: `tool-${n}`, number, kind: 'flat', d_mm: 6, flutes: 2, flute_length_mm: 18, stickout_mm: 25, shank_d_mm: 6, holder_d_mm: 0, material: 'carbide', coating: 'none', tip_angle_deg: null, corner_radius_mm: 0,
    thread: null,
  }
}

const still = (x: object, reference: object, supposed: Record<string, Text>): Record<string, Text> => {
  const of = (o: object, k: string): string | undefined => JSON.stringify((o as Record<string, unknown>)[k])
  return Object.fromEntries(Object.entries(supposed).filter(([k]) => of(x, k) !== undefined && of(x, k) === of(reference, k)))
}
/**
 * Which figures of the machine are still those supposed of the reference one it was taken from, and why: what the person changes is
 * theirs. Which one it was is not kept: it is the one with its name or, with another name, the one with its travel and its top speed.
 */
export function supposedOfMachine(x: Machine, all: WhatCan['machines']): Record<string, Text> {
  const from = all.find((m) => m.machine.name === x.name) ?? all.find((m) => m.machine.rpm_max === x.rpm_max && String(m.machine.travel_mm) === String(x.travel_mm))
  return from ? still(x, from.machine, from.supposed) : {}
}
/** The same of a tool. One that the person adds begins with figures of ours, supposed too. What is empty (no holder, no angle) is not a figure. */
export function supposedOfTool(x: Tool, can: Pick<WhatCan, 'tools' | 'tools_supposed'>): Record<string, Text> {
  const all = still(x, can.tools.find((y) => y.id === x.id) ?? newTool([]), can.tools_supposed)
  return Object.fromEntries(Object.entries(all).filter(([k]) => (x as unknown as Record<string, unknown>)[k]))
}

/** With what only the other kind has left out. A tap has the diameter of its thread. */
export function withKind(x: Tool, kind: Tool['kind'], threads: readonly string[]): Tool {
  const thread = kind === 'tap' ? (x.thread ?? threads[0] ?? 'M3') : null
  return {
    ...x, kind, thread, d_mm: thread === null ? x.d_mm : (nominalOf(thread) ?? x.d_mm), tip_angle_deg: pointed(kind) ? x.tip_angle_deg : null, corner_radius_mm: cornered(kind) ? x.corner_radius_mm : 0,
  }
}
export const pointed = (k: Tool['kind']): boolean => k === 'drill' || k === 'spot' || k === 'chamfer'
export const cornered = (k: Tool['kind']): boolean => k === 'flat' || k === 'face_mill'
