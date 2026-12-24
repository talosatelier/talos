import assert from 'node:assert/strict'
import test from 'node:test'
import { readPlan } from '../../src/machining/read.ts'
import { axisNumber, beforeFile, begins, changeInto, checksInOrder, dryRunLift, fieldOf, inRuns, judge, limitsBehind, dangers, neighbour, runOrder, runs, saidApart, toneOf, toolChanges, toolsIn, touchOff, whyNoFiles, zToWrite } from '../../src/machining/plan-rules.ts'
import { limitsShown } from '../../src/machining/wizard.ts'
import type { Overrides, Plan } from '../../src/machining/types.ts'
import { aRequest, planOf } from '../machining-plan.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
const plan = (how: 'clean' | 'blocked' = 'clean', overrides: Overrides = {}, change: (p: any) => void = () => undefined): Plan => {
  const p = structuredClone(planOf(aRequest({ overrides }), how).plan)
  change(p)
  return readPlan(p)
}
const op = (p: Plan, id: string) => p.operations.find((o) => o.id === id)!

test('operations go by setup, in the order they are done', () => {
  assert.deepEqual(runs(plan()).map((r) => [r.setup.id, r.operations.length]), [['s1', 7], ['s2', 1]])
})

test('the tool change is seen before the step that needs another tool, and before the first one', () => {
  const p = plan()
  assert.deepEqual(p.operations.map((_, i) => changeInto(p, i)?.tool.id ?? null), ['o-flute-6-1f', null, 'flat-3-2f', 'spot-90', 'drill-2-5', 'flat-3-2f', 'tap-m3', 'o-flute-6-1f'])
  assert.deepEqual([changeInto(p, 0)!.how, changeInto(p, 0)!.first, changeInto(p, 2)!.first], ['manual', true, false])
  // Even if the program forgets to say it: another tool is another tool.
  const odd = plan('clean', {}, (x) => { x.operations[2].change = 'none' })
  assert.equal(changeInto(odd, 2)!.tool.id, 'flat-3-2f')
})

test('the arrows go from one operation to the next and stop at the ends', () => {
  const p = plan()
  const [first, second, last] = [p.operations[0]!.id, p.operations[1]!.id, p.operations.at(-1)!.id]
  assert.deepEqual([neighbour(p, first, 'ArrowDown'), neighbour(p, first, 'ArrowUp'), neighbour(p, last, 'ArrowDown'), neighbour(p, second, 'End'), neighbour(p, second, 'Home'), neighbour(p, null, 'ArrowDown'), neighbour(p, first, 'a')],
    [second, first, last, last, first, first, null])
})

test('a value outside what is published is warned of, a dangerous one more so, and an impossible one is not taken', () => {
  const o = op(plan(), 's1-face-1')
  assert.equal(judge(o, 'fz_mm', 0.05, {}).verdict, 'ok')
  assert.deepEqual([judge(o, 'fz_mm', 0.1, {}).verdict, judge(o, 'fz_mm', 0.1, {}).outside], ['outside', [{ name: 'fz_mm', value: 0.1, range: [0.02, 0.08] }]])
  assert.equal(judge(o, 'fz_mm', 0.15, {}).verdict, 'danger')
  assert.equal(judge(o, 'fz_mm', 0.006, {}).verdict, 'danger', 'below what rubs instead of cutting')
  assert.equal(judge(o, 'fz_mm', 0.12, {}).verdict, 'outside', 'the limit itself is not yet dangerous')
  assert.deepEqual([judge(o, 'fz_mm', 0.3, {}).verdict, judge(o, 'rpm', 24001, {}).verdict, judge(o, 'rpm', 9999, {}).verdict], ['impossible', 'impossible', 'impossible'])
  assert.equal(judge(o, 'nothing', 3, {}).verdict, 'impossible', 'what the step does not let edit')
})

test('the spindle speed is judged by the cutting speed it gives, with what else has been changed', () => {
  const o = op(plan('clean', {}, (p) => { p.operations[0].ranges.vc_m_min = [150, 350] }), 's1-face-1') // 339.3 m/min at 18 000
  assert.equal(judge(o, 'rpm', 18000, {}).verdict, 'ok')
  const j = judge(o, 'rpm', 20000, {})
  assert.equal(j.verdict, 'outside')
  assert.equal(j.outside[0]!.name, 'vc_m_min')
  assert.ok(Math.abs(j.outside[0]!.value - 377) < 0.1)
  // The feed on its own changes what each flute takes: 900 mm/min at 18 000 is 0.05; at 10 000, 0.09.
  const feed = op(plan('clean', {}, (p) => { p.operations[0].editable.feed_mm_min = { min: 10, max: 3000, step: 10 } }), 's1-face-1')
  assert.equal(judge(feed, 'feed_mm_min', 900, {}).verdict, 'ok')
  assert.ok(Math.abs(judge(feed, 'feed_mm_min', 900, { rpm: 10000 }).outside[0]!.value - 0.09) < 1e-9)
})

test('each value says whether it is the calculated one, one of the person or one still to be generated', () => {
  const calculated = plan()
  assert.deepEqual(fieldOf(calculated, op(calculated, 's1-face-1'), 'rpm', {}), { value: 18000, state: 'calculated', calculated: 18000 })
  assert.deepEqual(fieldOf(calculated, op(calculated, 's1-face-1'), 'rpm', { 's1-face-1': { rpm: 15000 } }), { value: 15000, state: 'changed', calculated: 18000 })
  const mine = plan('clean', { 's1-face-1': { rpm: 15000 } })
  const o = op(mine, 's1-face-1')
  assert.deepEqual(fieldOf(mine, o, 'rpm', { 's1-face-1': { rpm: 15000 } }), { value: 15000, state: 'mine', calculated: 18000 })
  assert.deepEqual(fieldOf(mine, o, 'rpm', { 's1-face-1': { rpm: 16000 } }), { value: 16000, state: 'changed', calculated: 18000 })
  assert.deepEqual(fieldOf(mine, o, 'rpm', {}), { value: 18000, state: 'back', calculated: 18000 })
  // A plan that does not say the calculated one: it is not made up.
  const silent = plan('clean', { 's1-face-1': { rpm: 15000 } }, (p) => { delete p.operations[0].editable.rpm.calculated })
  assert.deepEqual(fieldOf(silent, op(silent, 's1-face-1'), 'rpm', {}), { value: null, state: 'back', calculated: null })
  assert.deepEqual(fieldOf(mine, o, 'constructor', {}), { value: null, state: 'calculated', calculated: null })
})

test('what the simulation found: first what stops the G-code', () => {
  const p = plan('blocked')
  assert.deepEqual(checksInOrder(p).map((c) => c.level), ['error', 'error', 'warning'])
  assert.deepEqual(checksInOrder(p).map((c) => c.code), ['gouge', 'fixture_hit', 'leftover'])
})

test('the dry run goes up more than the deepest cut of each setup', () => {
  const p = plan()
  assert.equal(dryRunLift(p, 's1'), 19)
  assert.equal(dryRunLift(p, 's2'), 6)
  assert.equal(dryRunLift(plan('clean', {}, (x) => { x.setups[1].keepout[0][5] = 12 }), 's2'), 18, 'and over the clamps on top of the block')
})

test('what is run and what is done by hand, in order', () => {
  const said = (p: Plan) => runOrder(p).map((x) => (x.file ? x.file.file.slice(6, 11) : `hand ${x.byHand.n}`))
  assert.deepEqual(said(plan()), ['01_s1', '02_s1', '03_s1', '04_s1', '05_s1', 'hand 7', '06_s2'])
  // One file for the whole setup, with the step by hand in the middle: it can only be done when the file ends.
  const one = plan('clean', {}, (p) => {
    p.operations[2].manual = true
    p.gcode.files = [{ ...p.gcode.files[0], operations: ['s1-face-1', 's1-rough-1', 's1-spot-1', 's1-drill-1'] }]
  })
  assert.deepEqual(said(one), ['01_s1', 'hand 3', 'hand 7'])
})

test('where a new tool is touched off: with its Z, or that there is nowhere; never a 0 that nobody has given', () => {
  const said = (q: Plan) => q.operations.map((o) => { const x = touchOff(q, o); return x === null || x === 'nowhere' ? x : x.z_mm })
  // The tap is held by hand, not in the spindle: it has no Z.
  assert.deepEqual(said(plan()), [0, null, -1, -1, -1, -1, null, 0])
  const none = plan('clean', {}, (q) => { q.operations[2].touch = null })
  assert.equal(touchOff(none, none.operations[2]!), 'nowhere')
  // A changer has the length of each tool in its table.
  const atc = plan('clean', {}, (q) => { Object.assign(q.operations[2], { touch: null, change: 'atc' }); q.gcode.mode = 'm6' })
  assert.equal(touchOff(atc, atc.operations[2]!), null)
  // LinuxCNC that stops and asks for the tool: also by its table.
  const stops = plan('clean', {}, (q) => { q.operations[2].touch = null; q.gcode.mode = 'm6' })
  assert.equal(touchOff(stops, stops.operations[2]!), null)
})

test('a setup that begins with the tool that was in asks for its zero just the same', () => {
  const same = (touch: unknown) => plan('clean', {}, (q) => { q.operations.splice(6, 1); Object.assign(q.operations.at(-1), { change: 'none', tool: 'flat-3-2f', touch }) })
  const p = same(null)
  const last = p.operations.at(-1)!
  assert.equal(changeInto(p, 6), null)
  assert.deepEqual(p.operations.map((o) => begins(p, o)), [true, false, false, false, false, false, true])
  assert.equal(touchOff(p, last), 'nowhere', 'never silence: it is the reference of the sheet')
  const at = { x: 43, y: 33, z_mm: 0, flat_mm: 66 }
  const found = same(at)
  assert.deepEqual(touchOff(found, found.operations.at(-1)!), { ...at, measure_mm: null })
  // What is done by hand does not begin a setup: the spindle has not been there yet.
  const byHand = plan('clean', {}, (q) => { q.operations[0].manual = true })
  assert.deepEqual(byHand.operations.slice(0, 2).map((o) => begins(byHand, o)), [false, true])
})

test('a tap held by hand in between does not take the tool out of the spindle', () => {
  const p = plan('clean', {}, (q) => { Object.assign(q.operations.at(-1), { change: 'none', tool: 'flat-3-2f' }) })
  assert.equal(changeInto(p, 7), null)
  assert.equal(changeInto(p, 6)!.tool.id, 'tap-m3')
})

test('outside what is published: quiet if TALOS had to stay below it, and why; warned if it is over it or the person put it', () => {
  const p = plan()
  const o = op(p, 's1-contour_finish-1')
  o.limited_by = ['rpm_max', 'feed_max']
  const below = { verdict: 'outside', outside: [{ name: 'vc_m_min', value: 100, range: [150, 400] }] } as const
  const above = { verdict: 'outside', outside: [{ name: 'vc_m_min', value: 500, range: [150, 400] }] } as const
  assert.equal(toneOf(below as any, false), 'quiet')
  assert.equal(toneOf(below as any, true), 'warn')
  assert.equal(toneOf(above as any, false), 'warn')
  assert.equal(toneOf({ verdict: 'danger', outside: [...below.outside] } as any, false), 'fault')
  // Only the limits that explain that value.
  assert.deepEqual(limitsBehind(o, [...below.outside] as any), ['rpm_max'])
  assert.deepEqual(limitsBehind(o, [{ name: 'fz_mm', value: 0.001, range: [0.02, 0.08] }]), ['feed_max'])
  assert.deepEqual(limitsBehind(o, [...above.outside] as any), [])
})

test('turned over, the Z to write is what the block measures over what was counted on; without the measure there is no number', () => {
  const at = { x: 1, y: 2, z_mm: 0, flat_mm: 10, measure_mm: 26 }
  assert.deepEqual([26.4, 26, 25.7, 27].map((x) => zToWrite(at, x)), [0.4, 0, -0.3, 1])
  assert.equal(zToWrite(at, null), null)
  // A slip of the keyboard (2.6 for 26) would send the tool through the vise; and a block that much higher is not the one of the plan.
  for (const x of [2.6, 24.9, 27.01, 264]) assert.equal(zToWrite(at, x), 'far', String(x))
  assert.equal(zToWrite({ ...at, z_mm: 0.5 }, 26.4), 0.9)
  assert.equal(zToWrite({ ...at, measure_mm: null, z_mm: -1 }, null), -1)
})

test('the Z to write goes as the machine reads it, the same in both languages', () => {
  assert.deepEqual([-1, 0, -0.0002, 2.5, -12.3456].map(axisNumber), ['-1.000', '0.000', '0.000', '2.500', '-12.346'])
})

test('one file per tool: before each file, what changes since the one before', () => {
  const p = plan()
  const files = p.gcode.files.filter((f) => f.kind === 'run')
  const said = files.map((f) => { const b = beforeFile(p, f); return b && [b.tool?.number ?? null, b.setup?.n ?? null] })
  // The first one opens the work: its tool and its zero. Same setup: only the tool. The last file is of the other setup: the part is held again, and T1 is back.
  assert.deepEqual(said, [[1, 1], [2, null], [3, null], [4, null], [2, null], [1, 2]])
  // The other setup with the tool that is already in.
  const same = plan('clean', {}, (q) => { q.gcode.files.filter((f: { kind: string }) => f.kind === 'run').at(-1)!.tool = files[4]!.tool })
  const last = same.gcode.files.filter((f) => f.kind === 'run').at(-1)!
  assert.deepEqual([beforeFile(same, last)!.tool, beforeFile(same, last)!.setup?.n], [null, 2])
  // One file for everything with a changer: the machine changes the tool, only the setup is left to the person.
  const m6 = plan('clean', {}, (q) => { q.gcode.mode = 'm6' })
  assert.deepEqual(m6.gcode.files.filter((f) => f.kind === 'run').map((f) => beforeFile(m6, f)?.setup?.n ?? null), [1, null, null, null, null, 2])
  assert.equal(beforeFile(m6, m6.gcode.files.filter((f) => f.kind === 'run')[1]!), null)
})

test('without a clean simulation there are no files, whatever the plan carries', () => {
  assert.equal(whyNoFiles(plan()), null)
  assert.equal(whyNoFiles(plan('blocked')), 'simulation')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.simulation.ok = false })), 'simulation')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.simulation.checks[0].level = 'error' })), 'simulation')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.gcode.blocked = [{ en: 'x', es: 'x' }] })), 'blocked')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.gcode.files = [] })), 'none')
})

test('who changes the tool is what each step says, not how the files are split', () => {
  const as = (mode: string, change: string, tool: string | null = null) => plan('clean', {}, (p) => {
    p.gcode.mode = mode
    for (const o of p.operations) if (o.change !== 'none') o.change = change
    if (mode === 'm6') {
      const mine = (s: string) => p.operations.filter((o: any) => o.setup === s && !o.manual).map((o: any) => o.id)
      p.gcode.files = ['s1', 's2'].map((s, i) => ({ file: `gcode/0${i + 1}_${s}.ngc`, kind: 'run', setup: s, tool, operations: mine(s), lines: 9, minutes: 3 }))
    }
  })
  assert.equal(toolChanges(as('split', 'manual')), 'split')
  assert.equal(toolChanges(as('m6', 'atc')), 'atc')
  // A mill without a changer, with everything in one file: it stops and asks. That it changes by itself would leave nobody at the machine.
  assert.equal(toolChanges(as('m6', 'manual')), 'manual')
  const odd = as('m6', 'atc')
  odd.operations[2]!.change = 'manual'
  assert.equal(toolChanges(odd), 'manual', 'one by hand is enough')
})

test('the tools a file asks for, in the order it asks for them', () => {
  const p = plan('clean', {}, (q) => {
    q.gcode.mode = 'm6'
    q.gcode.files = [{ file: 'gcode/01_s1.ngc', kind: 'run', setup: 's1', tool: null, operations: q.operations.filter((o: any) => o.setup === 's1' && !o.manual).map((o: any) => o.id), lines: 9, minutes: 3 }]
  })
  // T2 goes in twice: it is asked for twice.
  assert.deepEqual(toolsIn(p, p.gcode.files[0]!).map((x) => x.number), [1, 2, 3, 4, 2])
  assert.deepEqual(toolsIn(plan(), plan().gcode.files[0]!).map((x) => x.number), [1])
})

const said = (code: string, level: string, es: string) => ({ code, level, text: { en: es, es }, at: null })
test('what is dangerous in a plan is gathered from the plan and from its steps, each with its step', () => {
  assert.deepEqual(dangers(plan()), [], 'an ordinary warning is not one of them')
  const p = plan('clean', {}, (q) => {
    q.notices.push(said('thin_grip', 'error', 'Pared fina.'))
    q.operations[1].notices.push(said('dangerous_value', 'warning', 'Pasa de lo publicado.'), said('over_power', 'error', 'No puede.'), said('over_power', 'warning', 'Va justo.'))
  })
  assert.deepEqual(dangers(p).map((x) => [x.op?.id ?? null, x.notice.code, x.notice.level]), [[null, 'thin_grip', 'error'], ['s1-rough-1', 'dangerous_value', 'warning'], ['s1-rough-1', 'over_power', 'error']])
  // The program says why there are no files with those same words: they are not said twice.
  p.gcode.blocked = [{ en: 'x', es: 'La simulación ha encontrado 2 errores.' }, { en: 'Pared fina.', es: 'Pared fina.' }, { en: 'Step 2: No puede.', es: 'Paso 2: No puede.' }]
  assert.deepEqual(saidApart(p).map((x) => x.es), ['La simulación ha encontrado 2 errores.'])
})

test('with an error in what the plan says there are no files, even if the program forgot to hold them back', () => {
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.notices.push(said('thin_grip', 'error', 'x')) })), 'blocked')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.operations[3].notices.push(said('over_power', 'error', 'x')) })), 'blocked')
  assert.equal(whyNoFiles(plan('clean', {}, (p) => { p.operations[3].notices.push(said('dangerous_value', 'warning', 'x')) })), null)
})

test('the limits that are told are numbers that are taken: rounded inwards, never outwards', () => {
  assert.deepEqual(limitsShown(0.0512, 3.0163, 2), [0.06, 3.01])
  assert.deepEqual(limitsShown(0.05, 0.29, 2), [0.05, 0.29])
  assert.deepEqual(limitsShown(-0.1, 1, 3), [-0.1, 1])
  assert.deepEqual(limitsShown(70, 2800, 0), [70, 2800])
  assert.deepEqual(limitsShown(1.231, 1.239, 2), [1.231, 1.239], 'there is none with so few decimals: they are told whole')
})

test('the steps of a file: three or more in a row are told by the first and the last', () => {
  assert.deepEqual(inRuns([]), [])
  assert.deepEqual(inRuns([1, 2]), [1, 2])
  assert.deepEqual(inRuns([1, 3, 4, 5, 7]), [1, [3, 5], 7])
  assert.deepEqual(inRuns([4, 5, 1, 2, 3]), [4, 5, [1, 3]], 'in the order they are done')
  assert.deepEqual(inRuns(Array.from({ length: 80 }, (_, i) => i + 1)), [[1, 80]])
})
