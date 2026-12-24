// What the pages of the plan decide, without a screen: how the steps are gone through, what a value changed by hand is worth, and when
// the files can be shown.

import { hasErrors } from './read.ts'
import type { Check, Editable, GcodeFile, Notice, Operation, Overrides, Plan, Setup, Text, Tool, Touch } from './types.ts'

/** The operations of each setup, in the order they are done. */
export function runs(plan: Plan): { setup: Setup; operations: Operation[] }[] {
  const out: { setup: Setup; operations: Operation[] }[] = []
  for (const o of plan.operations) {
    const last = out.at(-1)
    if (last?.setup.id === o.setup) last.operations.push(o)
    else out.push({ setup: plan.setups.find((s) => s.id === o.setup)!, operations: [o] })
  }
  return out
}

export const toolOf = (plan: Plan, o: Operation): Tool => plan.tools.find((x) => x.id === o.tool)!

/** The tool that has to be put in before operation `i`, or null if the one that is in stays. */
export function changeInto(plan: Plan, i: number): { tool: Tool; how: 'atc' | 'manual'; first: boolean } | null {
  const o = plan.operations[i]!
  // What is held by hand in between does not take out the one in the spindle.
  const before = plan.operations.slice(0, i).findLast((x) => !x.manual)
  if (o.change === 'none' && before?.tool === o.tool) return null
  return { tool: toolOf(plan, o), how: o.change === 'atc' ? 'atc' : 'manual', first: i === 0 }
}

/** How that change is told, the same in the list and in the detail. */
export const changeKey = (c: { how: 'atc' | 'manual'; first: boolean }) => (c.first ? 'machining.plan.change.first' : c.how === 'atc' ? 'machining.plan.change.atc' : 'machining.plan.change.manual')

/** The operation a key goes to from `id`, or null if the key is for something else. */
export function neighbour({ operations }: Plan, id: string | null, key: string): string | null {
  const i = operations.findIndex((o) => o.id === id)
  const to = key === 'ArrowDown' ? i + 1 : key === 'ArrowUp' ? i - 1 : key === 'Home' ? 0 : key === 'End' ? operations.length - 1 : null
  return to === null ? null : (operations[Math.min(operations.length - 1, Math.max(0, to))]?.id ?? null)
}

const own = <T>(x: Record<string, T>, k: string): T | undefined => (Object.hasOwn(x, k) ? x[k] : undefined)
export const numberOf = (o: Operation, name: string): number | null => {
  const v = own(o as unknown as Record<string, unknown>, name)
  return typeof v === 'number' ? v : null
}

export type Verdict = 'ok' | 'outside' | 'danger' | 'impossible'
export interface Judged {
  verdict: Verdict
  /** What leaves the published range because of it (the value itself, or the one it gives), with its range. */
  outside: { name: string; value: number; range: [number, number] }[]
}

/** What a value is worth in an operation, with the others that have been changed in it. The limits themselves are still inside. */
export function judge(o: Operation, name: string, value: number, changed: Record<string, number>): Judged {
  const e: Editable | undefined = own(o.editable, name)
  if (!e || !(value >= e.min && value <= e.max)) return { verdict: 'impossible', outside: [] }
  const now = (n: string): number => (n === name ? value : (own(changed, n) ?? numberOf(o, n) ?? 0))
  const gives: Record<string, number> = { [name]: value }
  // By proportion, not by formula: a ball nose or a drill has its own, and the plan already applied it.
  if (name === 'rpm' && o.rpm > 0) gives.vc_m_min = o.vc_m_min * (value / o.rpm)
  if (name === 'feed_mm_min' && o.feed_mm_min > 0 && now('rpm') > 0) gives.fz_mm = o.fz_mm * (value / o.feed_mm_min) * (o.rpm / now('rpm'))
  const outside = Object.entries(gives).flatMap(([n, v]) => {
    const range = own(o.ranges, n)
    // The plan writes its numbers rounded: what is over by the rounding is not outside.
    return range && (v < range[0] * 0.999 || v > range[1] * 1.001) ? [{ name: n, value: v, range }] : []
  })
  const danger = (e.danger_above !== null && value > e.danger_above) || (e.danger_below !== null && value < e.danger_below)
  return { verdict: danger ? 'danger' : outside.length > 0 ? 'outside' : 'ok', outside }
}

/** How a value is told. `quiet`: TALOS stayed below what is published. Over it, or put by the person (`mine`), it is warned of. */
export function toneOf({ verdict, outside }: Judged, mine: boolean): 'quiet' | 'warn' | 'fault' {
  if (verdict === 'danger' || verdict === 'impossible') return 'fault'
  return mine || outside.some((x) => x.value > x.range[1]) ? 'warn' : 'quiet'
}

type Limit = Exclude<Operation['limited_by'][number], 'override'>
/** What each limit of the machine does to the cut. */
const EFFECT: Readonly<Record<Limit, readonly string[]>> = {
  rpm_max: ['vc_m_min below'], rpm_min: ['vc_m_min above', 'fz_mm below'], feed_max: ['fz_mm below'], plunge_max: ['fz_mm below'], power: ['vc_m_min below', 'fz_mm below'],
}
/** The limits of the machine that explain that those values are outside what is published. */
export const limitsBehind = (o: Operation, outside: Judged['outside']): Limit[] => o.limited_by.filter((x): x is Limit =>
  x !== 'override' && outside.some((v) => EFFECT[x].includes(`${v.name} ${v.value < v.range[0] ? 'below' : 'above'}`)))

/**
 * The value to show and where it comes from: `calculated` by TALOS, `mine` (put by the person, and the plan already has it), `changed`
 * (still to be generated) or `back` (to the calculated one). `calculated`: what TALOS would put, null if the plan does not say it.
 */
export function fieldOf(plan: Plan, o: Operation, name: string, overrides: Overrides): { value: number | null; state: 'calculated' | 'mine' | 'changed' | 'back'; calculated: number | null } {
  const [mine, made] = [overrides, plan.request.overrides].map((x) => own(own(x, o.id) ?? {}, name))
  const calculated = own(o.editable, name)?.calculated ?? (made === undefined ? numberOf(o, name) : null)
  if (mine !== undefined) return { value: mine, state: mine === made ? 'mine' : 'changed', calculated }
  return made !== undefined ? { value: calculated, state: 'back', calculated } : { value: numberOf(o, name), state: 'calculated', calculated }
}

const LEVEL = { error: 0, warning: 1, info: 2 }
export const checksInOrder = (plan: Plan): Check[] => plan.simulation.checks.toSorted((a, b) => LEVEL[a.level] - LEVEL[b.level])

/** How far up the Z zero is put to run a setup without touching anything: its deepest cut, what the clamps stick out over the block and 5 mm more. */
export function dryRunLift(plan: Plan, setup: string): number {
  const deepest = Math.max(0, ...plan.operations.filter((o) => o.setup === setup && !o.manual).map((o) => -o.z_bottom))
  const clamps = Math.max(0, ...plan.setups.find((s) => s.id === setup)!.keepout.map((b) => b[5]!))
  return Math.ceil(deepest + clamps + 5)
}

/** What the person does, in order: each file that is run and, in its place, each step done by hand. */
export function runOrder(plan: Plan): ({ file: GcodeFile; byHand: null } | { file: null; byHand: Operation })[] {
  const n = (id: string) => plan.operations.find((o) => o.id === id)?.n ?? 0
  const hands = plan.operations.filter((o) => o.manual)
  const out: ReturnType<typeof runOrder> = []
  for (const file of plan.gcode.files.filter((f) => f.kind === 'run')) {
    const first = Math.min(...file.operations.map(n))
    while (hands[0] && hands[0].n < first) out.push({ file: null, byHand: hands.shift()! })
    out.push({ file, byHand: null })
  }
  return [...out, ...hands.map((byHand) => ({ file: null, byHand }))]
}

/** Whether the spindle begins its setup with this step: X, Y and Z are set, whatever the tool. */
export const begins = (plan: Plan, o: Operation): boolean => plan.operations.find((x) => x.setup === o.setup && !x.manual) === o

/**
 * Where Z is touched off before this step: 'nowhere' if the plan has not found a place, null if it is not touched off (the setup and the
 * tool go on, the length is in the table of the machine, or it is held by hand). It is never taken for 0.
 */
export function touchOff(plan: Plan, o: Operation): Touch | 'nowhere' | null {
  if (o.manual) return null
  return o.touch ?? (plan.gcode.mode === 'split' && (o.change !== 'none' || begins(plan, o)) ? 'nowhere' : null)
}

/** More than this off what the plan counts on is another block, or a slip when measuring or typing: `setup.clamping` says the same. */
const FAR_MM = 1
/** The Z to write. With `measure_mm`, it takes what the block measures (`measured`): null until it is known, 'far' if it cannot be. */
export function zToWrite(at: Touch, measured: number | null): number | 'far' | null {
  if (at.measure_mm === null) return at.z_mm
  if (measured === null) return null
  const over = Number((measured - at.measure_mm).toFixed(3))
  return Math.abs(over) > FAR_MM ? 'far' : Number((at.z_mm + over).toFixed(3))
}

/** A coordinate as it is typed into the machine: with a point and a plain minus sign, in any language. */
export function axisNumber(x: number): string {
  const s = x.toFixed(3)
  return s === '-0.000' ? '0.000' : s
}

/** What the person changes before this file: the tool (unless the machine does it), the setup, both, or nothing (null). */
export function beforeFile(plan: Plan, file: GcodeFile): { tool: Tool | null; setup: Setup | null } | null {
  const run = plan.gcode.files.filter((f) => f.kind === 'run')
  const before = run[run.indexOf(file) - 1]
  const tool = plan.gcode.mode === 'split' && file.tool !== before?.tool ? (plan.tools.find((x) => x.id === file.tool) ?? null) : null
  const setup = file.setup !== before?.setup ? (plan.setups.find((x) => x.id === file.setup) ?? null) : null
  return tool || setup ? { tool, setup } : null
}

/**
 * Who changes the tool while the files run: nobody (`split`: a file per tool), the machine (`atc`), or the person, at each stop of the
 * file (`manual`). Each step says it: one file for everything does not mean that the machine has a changer.
 */
export function toolChanges(plan: Plan): 'split' | 'atc' | 'manual' {
  if (plan.gcode.mode === 'split') return 'split'
  return plan.operations.some((o) => !o.manual && o.change === 'manual') ? 'manual' : 'atc'
}

/** Numbers in a row, from three on, as where they begin and end: the eighty steps of a file are read as «1 to 80». */
export function inRuns(numbers: number[]): (number | [number, number])[] {
  const out: (number | [number, number])[] = []
  for (let i = 0, k; i < numbers.length; i = k) {
    for (k = i + 1; numbers[k] === numbers[k - 1]! + 1;) k++
    if (k - i > 2) out.push([numbers[i]!, numbers[k - 1]!])
    else out.push(...numbers.slice(i, k))
  }
  return out
}

/** The tools a file asks for, in the order it asks for them: one that goes in twice is there twice. */
export function toolsIn(plan: Plan, file: GcodeFile): Tool[] {
  const each = file.operations.flatMap((id) => plan.operations.find((o) => o.id === id) ?? []).map((o) => toolOf(plan, o))
  return each.filter((x, i) => x !== each[i - 1])
}

export interface Danger { op: Operation | null; notice: Notice }
/** What the person has to see beside the button that gives the files: what cannot be done like this, and the dangerous values put by hand. */
export const dangers = (plan: Plan): Danger[] => [
  ...plan.notices.filter((n) => n.level === 'error').map((notice) => ({ op: null, notice })),
  ...plan.operations.flatMap((op) => op.notices.filter((n) => n.level === 'error' || n.code === 'dangerous_value').map((notice) => ({ op, notice }))),
]
/** Why there is no G-code, without what `dangers` already tells: the program says it with those same words. */
export const saidApart = (plan: Plan): Text[] => plan.gcode.blocked.filter((x) => !dangers(plan).some(({ notice }) => x.en.endsWith(notice.text.en)))

/** Why the files cannot be shown, or null. It does not trust a single field: a plan with an error in it has no files for the person. */
export function whyNoFiles(plan: Plan): 'simulation' | 'blocked' | 'none' | null {
  const { simulation, gcode } = plan
  if (!simulation.ok || simulation.checks.some((c) => c.level === 'error')) return 'simulation'
  if (gcode.blocked.length > 0 || hasErrors(plan)) return 'blocked'
  return gcode.files.some((f) => f.kind === 'run') ? null : 'none'
}
