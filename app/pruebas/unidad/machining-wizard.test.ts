import assert from 'node:assert/strict'
import test from 'node:test'
import { readWhatCan } from '../../src/machining/read.ts'
import type { Hole, Machine, Tool } from '../../src/machining/types.ts'
import { annotationOf, carryOver, defaultsOf, filterLibrary, newTool, NO_FILTER, otherReading, readNumber, saidOf, supposedOfMachine, supposedOfTool, threadsFor, undecided, withKind } from '../../src/machining/wizard.ts'
import { inspectOf, whatCan } from '../machining-plan.mjs'

const can = readWhatCan(whatCan())

test('a number box: both decimal marks; «24.000» rpm is twenty-four thousand and «3.175» mm is not three thousand', () => {
  for (const s of ['24000', '24.000', '24,000', '24 000', ' 24000 ']) assert.equal(readNumber(s, 0, 0, 60000), 24000, s)
  for (const s of ['3.175', '3,175']) assert.equal(readNumber(s, 3, 0, 5000), 3.175, s)
  assert.equal(readNumber('1.500.000', 0, 0, 1e7), 1500000)
  assert.equal(readNumber('0,12345', 3, 0, 1), 0.123)
  assert.equal(readNumber('-5', 0, -10, 10), -5)
  for (const s of ['', 'abc', '1e5', '1,2,3', '--1', '12 mm', '0x10', '.', 'Infinity']) assert.equal(readNumber(s, 3, -1e9, 1e9), null, s)
  assert.deepEqual([readNumber('5', 0, 6, 20), readNumber('21', 0, 6, 20), readNumber('6', 0, 6, 20)], [null, null, 6])
})

test('numbers as each one writes them, and nothing else', () => {
  assert.deepEqual(['0,05', '0.05', ' 12000 ', '12 000', '12\u2009000', '5.', '-0,005', '\u22120.005'].map((s) => readNumber(s, 4)), [0.05, 0.05, 12000, 12000, 12000, 5, -0.005, -0.005])
  for (const s of ['', 'abc', '1e4', '-', '--3', '3-', '1,2,3', '0x10', '1 2', 'NaN', 'Infinity']) assert.equal(readNumber(s, 4), null, s)
})

test('a spindle speed or a feed is never a thousandth of what was typed', () => {
  for (const s of ['8.000', '8,000', '8 000', '8\u202f000']) assert.equal(readNumber(s, 0), 8000, s)
  // Neither thousands nor a whole number: it is not guessed.
  for (const s of ['8.0000', '80.00', '0.800', '1.200,5', '1.000,000', '12345.678', '8.5']) assert.equal(readNumber(s, 0), null, s)
})

test('with decimals, «1.200» is 1.2; where 1200 would also do, that is told', () => {
  assert.equal(readNumber('1.200', 2, 0.05, 22), 1.2)
  assert.equal(otherReading('1.200', 2, 0.05, 22), null, 'nobody cuts 1200 mm deep: there is nothing to tell')
  assert.equal(readNumber('1.200', 1, 1, 20000), 1.2)
  assert.deepEqual([otherReading('1.200', 1, 1, 20000), otherReading('1,200', 1, 1, 20000)], [1200, 1200])
  for (const s of ['1.2', '1200', '1 200', '0.125', '12.3456']) assert.equal(otherReading(s, 3, 0, 20000), null, s)
  assert.equal(otherReading('8.000', 0, 0, 60000), null, 'without decimals it has been read as thousands')
})

test('the filters of the library: a better machine also does what a simpler one does; an unknown time fits in none', () => {
  const ids = (f: Partial<typeof NO_FILTER>) => filterLibrary(can.library, { ...NO_FILTER, ...f }).map((p) => p.id)
  assert.equal(ids({}).length, 9)
  assert.ok(!ids({ machine: 'router3' }).includes('motor_mount'))
  assert.ok(ids({ machine: 'mill3' }).includes('motor_mount') && ids({ machine: 'mill3' }).includes('servo_bracket') && !ids({ machine: 'mill3' }).includes('spur_gear'))
  assert.equal(ids({ machine: 'axis4' }).length, 9)
  assert.deepEqual(ids({ minutes: 15 }), ['bearing_608', 'chassis_plate'])
  assert.deepEqual(ids({ material: 'pom', difficulty: 1 }), ['bearing_608'])
  assert.deepEqual(defaultsOf(can.library[0]!), { thickness: 12, bore: 22 })
})

test('the holes: the threads that fit, with the proposed one first; and the question, until someone says', () => {
  const [h1, , , , h5] = inspectOf({ source: 'assembly', assembly: 'bank', id: 'cover' }).features.holes as Hole[]
  assert.deepEqual(threadsFor(h1!, can.threads), ['M3'])
  assert.deepEqual(threadsFor({ ...h1!, d_mm: 2.05, suggests: 'M2.5' }, ['M2', 'M2.5', 'M3']), ['M2.5'])
  assert.deepEqual(threadsFor(h5!, can.threads), [])
  const holes = [h1!, h5!]
  assert.deepEqual(undecided(holes, {}).map((h) => h.id), ['h1'])
  assert.deepEqual(undecided(holes, { h1: { plain: true } }), [])
  assert.deepEqual(undecided([{ ...h1!, thread: 'M3' }], {}), [], 'what the part already says is not asked')
  for (const a of [{ thread: 'M2.5' }, { fit: 'H7' }, { plain: true }]) assert.deepEqual(annotationOf(saidOf(a)), a)
  assert.deepEqual([saidOf(undefined), annotationOf('')], ['', null])
})

test('what was said of a hole goes to the one that is in its place, whatever its name is; if there is none, to no other', () => {
  const LEG = { source: 'assembly', assembly: 'bank', id: 'cover' }
  const before = inspectOf(LEG).features.holes as Hole[]
  const now = inspectOf(LEG, { moved: true }).features.holes as Hole[]
  const said = { h1: { plain: true }, h2: { thread: 'M3' }, h5: { fit: 'H7' } }
  assert.deepEqual(carryOver(said, before, now), { said: { h2: { plain: true }, h3: { thread: 'M3' }, h6: { fit: 'H7' } }, lost: 0 })
  assert.deepEqual(carryOver({ h1: { plain: true } }, now, before), { said: {}, lost: 1 })
  const thicker = before.map((h) => ({ ...h, position: [h.position[0], h.position[1], h.position[2] + 5] as Hole['position'], depth_mm: h.depth_mm + 5 }))
  assert.deepEqual(carryOver(said, before, thicker), { said, lost: 0 }, 'the same hole in a thicker part')
  assert.deepEqual(carryOver(said, before, before.map((h) => (h.id === 'h1' ? { ...h, d_mm: 3 } : h))).lost, 1, 'another diameter is another hole')
  const facing = [{ ...before[0]!, id: 'a' }, { ...before[0]!, id: 'b', position: [8, 8, 0] as Hole['position'], axis: [0, 0, -1] as Hole['axis'] }]
  assert.deepEqual(carryOver({ b: { plain: true } }, facing, facing), { said: { b: { plain: true } }, lost: 0 }, 'two on the same axis')
  assert.deepEqual(carryOver({ gone: { plain: true } }, before, now), { said: {}, lost: 1 })
})

test('the magazine: a new tool takes the first free number and a name of its own; a tap has the diameter of its thread', () => {
  const x = newTool(can.tools)
  assert.deepEqual([x.number, x.id], [6, 'tool-6'])
  const holed = can.tools.filter((y) => y.number !== 3)
  assert.equal(newTool(holed).number, 3)
  assert.equal(newTool([{ ...x, number: 1 }]).id, 'tool-2')
  assert.equal(newTool([{ ...x, id: 'tool-2', number: 1 }]).id, 'tool-3', 'the name does not repeat even if the number is another')
  const tap = withKind({ ...x, corner_radius_mm: 1 }, 'tap', ['M4'])
  assert.deepEqual([tap.thread, tap.d_mm, tap.corner_radius_mm], ['M4', 4, 0])
  assert.deepEqual([withKind({ ...tap, tip_angle_deg: 90 }, 'flat', []).thread, withKind({ ...tap, tip_angle_deg: 90 }, 'flat', []).tip_angle_deg], [null, null])
})

test('what is supposed of a machine stays marked until it is changed, also under another name; what the person writes is theirs', () => {
  const why = { en: 'A sum of ours.', es: 'Cuenta nuestra.' }
  const seen = readWhatCan({ ...whatCan(), machines: whatCan().machines.map((m: object, i: number) => (i === 0 ? { ...m, supposed: { spindle_w: why, coolant: why, travel_mm: why } } : m)) })
  const [router, mill] = seen.machines.map((m) => m.machine) as [Machine, Machine]
  const marked = (x: Machine) => Object.keys(supposedOfMachine(x, seen.machines)).toSorted()
  assert.deepEqual(supposedOfMachine(router, seen.machines), { spindle_w: why, coolant: why, travel_mm: why })
  assert.deepEqual(marked({ ...router, name: 'Mine' }), ['coolant', 'spindle_w', 'travel_mm'])
  assert.deepEqual(marked({ ...router, spindle_w: router.spindle_w + 1, coolant: [...router.coolant, 'mist'] }), ['travel_mm'])
  assert.deepEqual(marked({ ...router, travel_mm: [1, 2, 3] }), ['coolant', 'spindle_w'])
  // Of another machine altogether, or of one that has everything from its maker, nothing.
  assert.deepEqual(marked({ ...router, name: 'Mine', travel_mm: [1, 2, 3] }), [])
  assert.deepEqual(marked(mill), [])
  // A program that says nothing of it: nothing is marked, and it is read.
  assert.deepEqual(readWhatCan({ ...whatCan(), machines: whatCan().machines.map(({ supposed: _, ...m }: any) => m), tools_supposed: undefined }).machines[0]!.supposed, {})
})

test('of a tool, the lengths that nobody has touched, also of one just added; what is empty is no figure', () => {
  const why = { en: 'Typical.', es: 'Típico.' }
  const seen = readWhatCan({ ...whatCan(), tools_supposed: { stickout_mm: why, holder_d_mm: why, tip_angle_deg: why } })
  const marked = (x: Tool) => Object.keys(supposedOfTool(x, seen)).toSorted()
  const mill = seen.tools.find((x) => x.kind === 'flat')!
  assert.ok(marked(mill).includes('stickout_mm'))
  assert.ok(!marked({ ...mill, stickout_mm: mill.stickout_mm + 1 }).includes('stickout_mm'))
  assert.ok(!marked(mill).includes('tip_angle_deg'), 'a mill has no angle')
  assert.deepEqual(marked(newTool(seen.tools)), ['stickout_mm'], 'its holder is empty')
  assert.deepEqual(marked({ ...newTool(seen.tools), stickout_mm: 31 }), [])
})
