import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { Ajv2020 } from 'ajv/dist/2020.js'
import { hasErrors, machiningBridge, readInspect, readLeft, readList, readMoves, readPart, readPlan, readPlanIn, readRequest, readState, readWhatCan, sizeLimit, summaryOf, Unreadable } from '../../src/machining/read.ts'
import { aRequest, drawing, inspectOf, planOf, RULES, whatCan } from '../machining-plan.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
const schema = (name: string) => new Ajv2020({ strict: false }).compile(JSON.parse(readFileSync(new URL(`../../../contracts/machining/${name}.schema.json`, import.meta.url), 'utf8')) as object)
const planSchema = schema('plan')
const requestSchema = schema('request')
const unreadable = (f: () => unknown, where: string | RegExp) => assert.throws(f, (e: unknown) => e instanceof Unreadable && (typeof where === 'string' ? e.message === where : where.test(e.message)), String(where))
const copy = <T>(x: T): T => structuredClone(x)
/** Another plan, with one thing changed. */
const plan = (change: (p: any) => void = () => undefined) => {
  const { plan: p } = planOf(aRequest())
  const c = copy(p)
  change(c)
  return c
}

test('the made-up plans of the tests hold to the schema of the contract, and so do the requests', () => {
  for (const how of ['clean', 'blocked'] as const) {
    assert.ok(planSchema(planOf(aRequest({ cost: { machine_eur_h: 20 } }), how).plan), JSON.stringify(planSchema.errors))
  }
  assert.ok(requestSchema({ do: 'plan', ...aRequest() }), JSON.stringify(requestSchema.errors))
  assert.ok(requestSchema({ do: 'inspect', part: aRequest().part }), JSON.stringify(requestSchema.errors))
})

test('what the page asks with, read and sent again, still holds to the schema', () => {
  const r = readRequest({ ...aRequest({ annotations: { h1: { thread: 'M3' }, h2: { plain: true } }, cost: { machine_eur_h: 20 } }), do: 'plan', extra: 1 })
  assert.ok(requestSchema({ do: 'plan', ...r }), JSON.stringify(requestSchema.errors))
  assert.deepEqual(r.annotations, { h1: { thread: 'M3' }, h2: { plain: true } })
  assert.deepEqual(r.cost, { machine_eur_h: 20 }, 'what is not costed does not travel')
  assert.ok(!('extra' in r))
})

test('a plan is read whole, with the defaults of the contract where it says nothing', () => {
  const p = readPlan(plan())
  const whole = plan((x) => { for (const o of x.operations) if (o.touch) o.touch.measure_mm ??= null })
  assert.deepEqual(p, (({ format: _, ...rest }) => ({ ...rest, features: p.features }))(whole))
  const bare = readPlan(plan((x) => {
    x.operations = [{ ...Object.fromEntries(['id', 'n', 'setup', 'kind', 'title', 'goal', 'why_here', 'tool', 'z_top', 'z_bottom'].map((k) => [k, x.operations[0][k]])) }]
    x.simulation.checks = []
    delete x.cost
    x.request = { part: x.request.part, material: 'al6061', machine: { controller: 'grbl' }, tools: [{ id: 'a', number: 1, kind: 'flat', d_mm: 6 }] }
  }))
  const o = bare.operations[0]!
  assert.deepEqual([o.strategy, o.entry, o.coolant, o.change, o.tabs, o.path, o.editable, o.time], ['climb', 'none', 'dry', 'none', null, null, {}, { cut: 0, rapid: 0, change: 0, total: 0 }])
  assert.equal(bare.cost, null)
  assert.deepEqual([bare.request.machine.rpm_max, bare.request.tools[0]!.flutes, bare.request.stock.allowance_side_mm, bare.request.holding], [24000, 2, 3, 'vise'])
})

test('a plan with something odd is not shown by halves: it says where', () => {
  unreadable(() => readPlan(null), '')
  unreadable(() => readPlan(plan((p) => { p.format = 'talos-machining-plan/2' })), 'format')
  unreadable(() => readPlan(plan((p) => { p.operations[3].rpm = '12000' })), 'operations[3].rpm')
  unreadable(() => readPlan(plan((p) => { p.operations[0].rpm = NaN })), 'operations[0].rpm')
  unreadable(() => readPlan(plan((p) => { p.setups[1].matrix[2] = [1, 2, 3] })), 'setups[1].matrix[2]')
  unreadable(() => readPlan(plan((p) => { p.operations[1].title = { en: 'Only one' } })), 'operations[1].title.es')
  unreadable(() => readPlan(plan((p) => { delete p.gcode.blocked })), 'gcode.blocked')
})

test('where to touch off Z: what is not said is not known, and what is said badly is never read as 0', () => {
  const touch = (x: unknown) => () => readPlan(plan((p) => { p.operations[2].touch = x })).operations[2]!.touch
  assert.deepEqual(touch({ x: 5, y: 6, z_mm: -1, flat_mm: 12 })(), { x: 5, y: 6, z_mm: -1, flat_mm: 12, measure_mm: null })
  assert.equal(touch(null)(), null)
  assert.equal(touch(undefined)(), null)
  const good = { x: 5, y: 6, z_mm: -1, flat_mm: 12 }
  for (const k of ['x', 'y', 'z_mm', 'flat_mm']) for (const v of [undefined, null, '-1', NaN, Infinity]) unreadable(touch({ ...good, [k]: v }), `operations[2].touch.${k}`)
  unreadable(touch({ ...good, flat_mm: -1 }), 'operations[2].touch.flat_mm')
  for (const x of [0, '', false, [], 'top']) unreadable(touch(x), /^operations\[2\]\.touch/)
})

test('what is left on the wall may be a little less than nothing: an H7 is cut to the middle of its tolerance', () => {
  const left = (x: unknown) => () => readPlan(plan((p) => { p.operations[2].leave_side_mm = x })).operations[2]!.leave_side_mm
  assert.equal(left(-0.005)(), -0.005)
  assert.equal(left(-0.1)(), -0.1)
  unreadable(left(-0.2), 'operations[2].leave_side_mm')
  assert.ok(planSchema(plan((p) => { p.operations[2].leave_side_mm = -0.005 })), JSON.stringify(planSchema.errors))
})

test('after a flip the Z to write depends on the block: the height it is supposed to have comes with it', () => {
  const touch = (x: object) => () => readPlan(plan((p) => { p.operations[2].touch = { x: 5, y: 6, z_mm: 0, flat_mm: 12, ...x } })).operations[2]!.touch!.measure_mm
  assert.equal(touch({ measure_mm: 26 })(), 26)
  assert.equal(touch({})(), null)
  for (const v of [0, -1, '26', NaN]) unreadable(touch({ measure_mm: v }), 'operations[2].touch.measure_mm')
})

test('the fingerprint of what was looked at goes in the request; the spindle is always waited for; a parameter says its unit', () => {
  const part = { ...aRequest().part, sha256: 'a'.repeat(64) }
  assert.equal(readRequest(aRequest({ part })).part.sha256, part.sha256)
  assert.ok(requestSchema({ do: 'plan', ...readRequest(aRequest({ part })) }), JSON.stringify(requestSchema.errors))
  assert.ok(!('sha256' in readRequest(aRequest({ part: { ...part, sha256: null } })).part))
  unreadable(() => readRequest(aRequest({ part: { ...part, sha256: 'A' } })), /part\.sha256$/)
  unreadable(() => readRequest(aRequest({ machine: { ...aRequest().machine, spinup_s: 0 } })), /machine\.spinup_s$/)
  const unit = (x: object) => { const c = whatCan(); Object.assign(c.library[0].params[0], x); return readWhatCan(c).library[0]!.params[0]!.unit }
  assert.deepEqual([unit({}), unit({ unit: null }), unit({ unit: undefined })], ['mm', null, 'mm'])
})

test('the calculated value comes beside the one put by hand; if the plan does not say it, it is not known', () => {
  const calculated = (x: unknown) => () => readPlan(plan((p) => { p.operations[0].editable.rpm.calculated = x })).operations[0]!.editable.rpm!.calculated
  assert.equal(calculated(18000)(), 18000)
  assert.equal(calculated(undefined)(), null)
  unreadable(calculated('18000'), 'operations[0].editable.rpm.calculated')
  const changed = readPlan(JSON.parse(JSON.stringify(planOf({ ...aRequest(), overrides: { 's1-face-1': { rpm: 15000 } } }).plan))).operations[0]!
  assert.deepEqual([changed.rpm, changed.editable.rpm!.calculated], [15000, 18000])
})

test('without a safety list there is no plan; nor with two of its lines under one name, which would be ticked at once', () => {
  unreadable(() => readPlan(plan((p) => { p.safety = [] })), 'safety')
  unreadable(() => readPlan(plan((p) => { p.safety[1].id = p.safety[0].id })), 'safety')
})

test('one error said anywhere in the plan is enough for it to have errors; a warning is not', () => {
  const has = (change: (p: any) => void) => hasErrors(readPlan(plan(change)))
  const said = (level: string) => ({ code: 'over_power', level, text: { en: 'x', es: 'x' }, at: null })
  assert.equal(has(() => undefined), false)
  assert.equal(has((p) => { p.notices.push(said('warning')); p.operations[1].notices.push(said('warning')) }), false)
  for (const change of [(p: any) => { p.simulation.ok = false }, (p: any) => { p.simulation.checks[0].level = 'error' }, (p: any) => { p.notices.push(said('error')) }, (p: any) => { p.operations[1].notices.push(said('error')) }]) assert.equal(has(change), true)
})

test('a plan goes by the name of its folder, if that is its own or the one it was set aside with', () => {
  const at = (folder: string) => { const { plan: p, aside } = readPlanIn(folder, plan()); return [p.id, aside] }
  assert.deepEqual([at('servo_bracket'), at('servo_bracket_1'), at('servo_bracket_12')], [['servo_bracket', null], ['servo_bracket_1', 'servo_bracket'], ['servo_bracket_12', 'servo_bracket']])
  for (const x of ['other', 'servo_bracket_', 'servo_bracket_0', 'servo_bracket-1', 'servo_bracket_1_1', '']) unreadable(() => readPlanIn(x, plan()), 'id')
})

test('what points to something that is not in the plan is not believed', () => {
  unreadable(() => readPlan(plan((p) => { p.operations[2].setup = 's9' })), 'operations[2].setup')
  unreadable(() => readPlan(plan((p) => { p.operations[2].tool = 'none' })), 'operations[2].tool')
  unreadable(() => readPlan(plan((p) => { p.operations[2].id = p.operations[1].id })), 'id')
  unreadable(() => readPlan(plan((p) => { p.simulation.checks[0].op = 'other' })), 'simulation.checks[0].op')
  for (const path of ['../../secret.f32', 'paths/../plan.json', 'plan.json', '/etc/passwd']) unreadable(() => readPlan(plan((p) => { p.operations[0].path = path })), 'operations[0].path')
  unreadable(() => readPlan(plan((p) => { p.simulation.results[0].file = 'part.stl' })), 'simulation.results[0]')
})

test('the part looked at and its drawing: only the path letters of the contract', () => {
  const part = aRequest().part
  assert.equal(readInspect(inspectOf(part)).features.holes.length, 5)
  unreadable(() => readInspect({ ...inspectOf(part), format: 'other/1' }), 'format')
  for (const d of ['M 0 0 C 1 1 2 2 3 3', 'M 0 0 url(x)', '<script>']) {
    unreadable(() => readInspect({ ...inspectOf(part), drawing: { ...drawing(), paths: [{ d, kind: 'visible' }] } }), 'drawing.paths[0].d')
  }
})

test('a part is a name, never a path', () => {
  const ref = { source: 'imported', assembly: null, id: 'leg.step', params: {}, thickness_mm: null }
  assert.deepEqual(readPart(ref), ref)
  for (const id of ['../leg.step', 'a/b.step', 'a\\b.step', '.hidden', '..', '', 'a\0b']) unreadable(() => readPart({ ...ref, id }), /^part/)
  unreadable(() => readPart({ ...ref, source: 'assembly' }), 'part')
  unreadable(() => readPart({ ...ref, assembly: 'bank' }), 'part')
})

test('what it can do: the library, the machines and the tools; an odd thumbnail does not take the library away', () => {
  const c = readWhatCan(whatCan())
  assert.equal(c.library.length, 9)
  assert.ok(JSON.stringify(whatCan()).length < 200_000)
  const odd = whatCan()
  odd.library[0].thumb = { size: 'x' }
  assert.equal(readWhatCan(odd).library[0]!.thumb, null)
  unreadable(() => readWhatCan({ ...whatCan(), tools: [{ id: 'a' }] }), 'tools[0].number')
})

test('the files the page may read: those of the contract by name, and not the G-code', () => {
  for (const f of ['plan.json', 'inspect.json', 'part.stl', 'result-s1.stl', 'paths/s1-rough-1.f32']) assert.ok(sizeLimit(f), f)
  for (const f of ['gcode/01_s1_a.nc', 'sheet.es.html', 'paths/../plan.json', '../plan.json', 'plan.json\n', 'result-.stl', 'paths/A.f32', '', null, 3]) assert.equal(sizeLimit(f), null, String(f))
})

test('the moves: whole rows of finite numbers', () => {
  const b = new Uint8Array(planOf(aRequest()).files.get('paths/s1-face-1.f32')!)
  const m = readMoves(b)
  assert.equal(m.length, b.length / 4)
  assert.deepEqual([...m.slice(0, 4)], [0, -5, 0, 5])
  assert.deepEqual([...readMoves(new Uint8Array([9, ...b]).subarray(1))], [...m], 'also from bytes that are not aligned')
  unreadable(() => readMoves(b.subarray(0, 15)), 'length')
  unreadable(() => readMoves(new Uint8Array(0)), 'length')
  const rows = (...x: number[]) => new Uint8Array(new Float32Array(x).buffer)
  unreadable(() => readMoves(rows(0, 0, 0, 0, 1, NaN, 0, 0)), 'row 1')
  unreadable(() => readMoves(rows(2, 0, 0, 0)), 'row 0')
})

test('the state the app tells, and what is not understood as if it were not there', () => {
  const part = aRequest().part
  assert.deepEqual(readState({ estado: { do: 'plan', part, fase: 'planning', hecho: 2, total: 8 }, fallo: null }), { running: { do: 'plan', part, phase: 'planning', done: 2, total: 8 }, failure: null, done: null })
  assert.deepEqual(readState({ estado: null, fallo: { do: 'inspect', part, texto: 'No.', codigo: 'not_machinable' } }).failure, { do: 'inspect', part, text: 'No.', code: 'not_machinable' })
  assert.deepEqual(readState({ estado: null, fallo: null, hecho: { do: 'plan', part, id: 'a', setAside: 'a_1' } }).done, { do: 'plan', part, id: 'a', setAside: 'a_1' })
  for (const x of [null, 3, {}, { estado: { do: 'other' }, fallo: [], hecho: { do: 'plan', part } }]) assert.deepEqual(readState(x), { running: null, failure: null, done: null })
})

test('the list of plans, out of each plan', () => {
  const s = { ...summaryOf(readPlan(plan())), aside: null, sha256: 'a'.repeat(64), design: 'changed' as const, files: 'same' as const }
  assert.deepEqual([s.id, s.machine, s.operations, s.blocked, s.rules], ['servo_bracket', 'Test router', 8, false, RULES])
  assert.deepEqual(readList({ plans: [s], unreadable: 1, more: 0, imported: ['a.step'] }).plans, [s])
  assert.equal(summaryOf(readPlan(planOf(aRequest(), 'blocked').plan)).blocked, true)
})

test('the number of the rules: without it, it is not known, and something odd is never taken for one', () => {
  assert.equal(readPlan(plan()).rules, RULES)
  assert.equal(readPlan(plan((p) => { delete p.rules })).rules, null)
  assert.equal(readWhatCan(whatCan()).rules, RULES)
  assert.equal(readWhatCan(whatCan({ rules: undefined })).rules, null)
  for (const v of [0, 1.5, '3', -1]) unreadable(() => readPlan(plan((p) => { p.rules = v })), 'rules')
})

test('what the program left: each file with its size and its fingerprint, or it is not understood', () => {
  const { files } = planOf(aRequest())
  const said = JSON.parse(files.get('machining.json')!.toString('utf8')) as { format: string; files: { file: string; bytes: number; sha256: string }[] }
  const left = readLeft(said)
  assert.deepEqual([left.size, left.get('plan.json')?.bytes], [files.size - 1, files.get('plan.json')!.length])
  unreadable(() => readLeft({ ...said, format: 'other' }), 'format')
  unreadable(() => readLeft({ ...said, files: [{ ...said.files[0]!, sha256: 'x' }] }), 'files[0].sha256')
})

test('the power of the spindle may not be known: 0, and also if it is missing; never a figure nobody gave', () => {
  const read = (change: (m: any) => void) => readPlan(plan((p) => change(p.request.machine))).request.machine.spindle_w
  assert.deepEqual([read(() => undefined), read((m) => { m.spindle_w = 0 }), read((m) => { delete m.spindle_w })], [800, 0, 0])
  unreadable(() => read((m) => { m.spindle_w = -1 }), 'request.machine.spindle_w')
})

test('without the bridge, or with half of it, there is no machining', () => {
  for (const x of [undefined, null, {}, { quePuede: () => 1 }]) assert.equal(machiningBridge(x), null)
})
