// The strict reader of «Electronics»: what the program leaves is read whole, or it is said where it is not understood.
import assert from 'node:assert/strict'
import test from 'node:test'
import { isDesignId, nameIn, readList, readOpened, readState, readWhatCan, sizeLimit, splitPin, Unreadable } from '../../src/electronics/read.ts'
import { openedOf, whatCan } from '../electronics-design.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
const broken = (change: (o: any) => void): string => {
  const o = structuredClone(openedOf()) as any
  change(o)
  try {
    readOpened(o)
  } catch (e) {
    assert.ok(e instanceof Unreadable, String(e))
    return e.message
  }
  return 'it was read'
}

test('what the program leaves is read as it is', () => {
  const o = openedOf()
  assert.deepEqual(readOpened(JSON.parse(JSON.stringify(o))), JSON.parse(JSON.stringify(o)))
  assert.deepEqual(readWhatCan(whatCan()), whatCan())
})

test('a rule nobody knows here yet is read just the same: it is shown with its text', () => {
  const o = structuredClone(openedOf())
  o.check.findings.push({ code: 'yet_another_rule', level: 'warning', text: { en: 'x', es: 'x' }, at: [] })
  assert.equal(readOpened(o).check.findings.at(-1)!.code, 'yet_another_rule')
})

test('what takes too long to say does not hide the design: it is cut, and said to be', () => {
  const o = structuredClone(openedOf())
  const long = 'wire '.repeat(20_000)
  o.check.findings.push({ code: 'not_checkable', level: 'info', text: { en: long, es: 'corto' }, at: [] })
  o.check.not_checked.push({ en: long, es: long })
  const { findings, not_checked } = readOpened(o).check
  assert.deepEqual([findings.at(-1)!.text.en.length, findings.at(-1)!.text.en.at(-1), findings.at(-1)!.text.es, not_checked.at(-1)!.es.length], [4000, '…', 'corto', 4000])
})

test('of what nobody looks at, the harm it may do is read, cut as the rest, and need not be there', () => {
  const o = structuredClone(openedOf())
  const long = 'heat '.repeat(20_000)
  o.check.not_checked = [{ en: 'a', es: 'b', danger: { en: 'burns', es: 'quema' } }, { en: 'c', es: 'd' }, { en: 'e', es: 'f', danger: { en: long, es: 'corto' } }]
  const [first, second, third] = readOpened(o).check.not_checked
  assert.deepEqual([first, second], [{ en: 'a', es: 'b', danger: { en: 'burns', es: 'quema' } }, { en: 'c', es: 'd' }])
  assert.deepEqual([third!.danger!.en.length, third!.danger!.en.at(-1), third!.danger!.es], [4000, '…', 'corto'])
  for (const danger of [true, 'burns', null, { en: 'burns' }, { en: 1, es: 'quema' }]) assert.match(broken((x) => { x.check.not_checked[1].danger = danger }), /not_checked\[1\]\.danger/, JSON.stringify(danger))
})

test('without the rules, what is odd in what they say does not keep the design from being seen; what is odd in the design does', () => {
  const o: any = structuredClone(openedOf())
  o.check.findings[0].at = [{ kind: 'wire', id: 'nobody' }]
  o.check.not_checked[0].danger = null
  o.check.checked = null
  assert.throws(() => readOpened(o), /findings\[0\]\.at|danger|checked/)
  const { check, design } = readOpened(o, false)
  assert.deepEqual([check.findings, check.not_checked, check.checked, design.id], [[], [], [], 'leg'])
  assert.ok(check.wires['bat_plus'])
  o.design.wires[0].net = 'nothing'
  assert.throws(() => readOpened(o, false), /wires\[0\]/)
})

test('what is not understood is said with its place', () => {
  assert.match(broken((o) => { o.design.wires[3].awg = 'thick' }), /wires\[3\]\.awg/)
  assert.match(broken((o) => { o.design.components[0].position_mm = [0, 0] }), /components\[0\]\.position_mm/)
  assert.match(broken((o) => { o.design.components[1].part = 'gone' }), /components\[1\]\.part/)
  assert.match(broken((o) => { o.design.nets[0].function = 'magic' }), /nets\[0\]\.function/)
  assert.match(broken((o) => { o.design.wires[0].to = 'nobody:J1.1' }), /wires\[0\]/)
  assert.match(broken((o) => { o.design.wires[0].net = 'nothing' }), /wires\[0\]/)
  assert.match(broken((o) => { o.check.findings[0].level = 'fine' }), /findings\[0\]\.level/)
  assert.match(broken((o) => { delete o.design.built }), /built/)
  assert.match(broken((o) => { o.format = 'talos-electronics-opened/2' }), /format/)
  assert.match(broken((o) => { o.mechanics[0].file = '../x.stl' }), /mechanics\[0\]\.file/)
})

test('what breaks a pin and what goes by with the heat are read as strictly as the program does', () => {
  const at = (temp_c: number, value = 5) => ({ temp_c, value })
  const heat = (points: unknown) => broken((o) => { o.parts['moteus-c1'].electrical.max_a_at = points })
  assert.equal(heat([at(-40), at(20), at(85, 0)]), 'it was read')
  assert.match(heat([]), /electrical\.max_a_at/)
  for (const points of [[at(65), at(20)], [at(20), at(20)], [at(20), at(65, -1)], [at(-300)], [at(1001)], [at(20, 10_001)], Array.from({ length: 51 }, (_, i) => at(i))]) assert.match(heat(points), /electrical\.max_a_at/, JSON.stringify(points))
  const volts = (where: (part: any) => any, max_v: number | null, abs_max_v: number | null) => broken((o) => { Object.assign(where(o.parts['moteus-c1']), { max_v, abs_max_v }) })
  for (const [where, said] of [[(p: any) => p.pins[2], /pins\[2\]\.abs_max_v/], [(p: any) => p.devices[0].pins[1], /devices\[0\]\.pins\[1\]\.abs_max_v/]] as const) {
    for (const [most, breaks] of [[5, 5], [5, 7.3], [null, 4], [5, null]] as const) assert.equal(volts(where, most, breaks), 'it was read')
    assert.match(volts(where, 5, 4.9), said)
    assert.match(volts(where, null, -2000), said)
  }
})

test('whether it cuts by itself, in which position a contact is closed and a charger are read, and a part of before goes on being good', () => {
  const change = (what: (p: any) => void) => broken((o) => what(o.parts['moteus-c1']))
  for (const more of [{ cuts_itself: true, cuts_itself_from: { origin: 'source', source: 'sheet' } }, { cuts_itself: false }, { cuts_itself_from: { origin: 'not_read', note: 'x' } }, {}]) assert.equal(change((p) => Object.assign(p.electrical, more)), 'it was read')
  for (const x of ['yes', null, 1]) assert.match(change((p) => { p.electrical.cuts_itself = x }), /electrical\.cuts_itself/)
  assert.match(change((p) => { p.electrical.cuts_itself_from = 'sheet' }), /electrical\.cuts_itself_from/)
  assert.equal(change((p) => { p.links[0].position = 'rest' }), 'it was read')
  for (const x of [1, null, 'a'.repeat(41)]) assert.match(change((p) => { p.links[0].position = x }), /links\[0\]\.position/)
  assert.equal(change((p) => { p.kind = 'charger' }), 'it was read')
  const o = structuredClone(openedOf()) as any
  Object.assign(o.parts['moteus-c1'].electrical, { cuts_itself: true, cuts_itself_from: { origin: 'measured' } })
  o.parts['moteus-c1'].links[0].position = '1'
  assert.deepEqual(readOpened(structuredClone(o)), o)
})

test('how big a bare pad and its hole are is read, and one that does not say it goes on being good', () => {
  const change = (more: object) => broken((o) => Object.assign((o.parts['moteus-c1'] as any).connectors[0], more))
  for (const more of [{ pad_mm: 4, hole_mm: 3 }, { pad_mm: 4 }, {}]) assert.equal(change(more), 'it was read')
  for (const field of ['pad_mm', 'hole_mm']) for (const x of [0, -1, '4', null]) assert.match(change({ [field]: x }), new RegExp(`connectors\\[0\\]\\.${field}`))
  const o = structuredClone(openedOf()) as any
  Object.assign(o.parts['moteus-c1'].connectors[0], { pad_mm: 4, hole_mm: 3 })
  assert.deepEqual(readOpened(structuredClone(o)), o)
})

test('no broken byte gets through as anything but «not understood»', () => {
  const text = JSON.stringify(openedOf())
  let read = 0
  for (let i = 0; i < 1200; i++) {
    const at = (i * 7919) % text.length
    const bad = text.slice(0, at) + ['0', '"', '\u0000', 'ÿ', '-', '}'][i % 6]! + text.slice(at + 1)
    try {
      readOpened(JSON.parse(bad))
      read++
    } catch (e) {
      assert.ok(e instanceof Unreadable || e instanceof SyntaxError, `${at}: ${String(e)}`)
    }
  }
  assert.ok(read > 0)
})

test('only the files of the contract have a name, each with the most it may take', () => {
  assert.ok(sizeLimit('design.json')! > sizeLimit('part.glb')!)
  for (const f of ['../design.json', 'a/b.stl', 'x.step', '', '.glb', 'design.json/', 3, null]) assert.equal(sizeLimit(f), null, String(f))
  assert.deepEqual([isDesignId('foc_biped'), isDesignId('../x'), isDesignId(''), isDesignId('a b')], [true, false, false, false])
  assert.deepEqual(splitPin('knee_l:J2.1'), { component: 'knee_l', pin: 'J2.1' })
})

test('the state and the list: what is odd is left out, and never breaks the page', () => {
  assert.deepEqual(readState({ estado: null, fallo: null }), { running: null, failure: null, done: null })
  assert.equal(readState({ estado: { do: 'open', design: { source: 'example', id: 'leg' }, fase: 'reading' } }).running?.phase, 'reading')
  for (const x of [null, 3, 'x', [], { estado: 7 }, { hecho: {} }, { fallo: [] }]) assert.doesNotThrow(() => readState(x), JSON.stringify(x))
  const list = { designs: [{ id: 'leg', name: null, sha256: null }], misnamed: ['My leg.json'], more: 2, project: true, trouble: null }
  assert.deepEqual(readList(list), list)
  assert.deepEqual([nameIn({ format: 'talos-electronics/1', name: { en: 'a', es: 'b' } }), nameIn({ format: 'talos-electronics/1', name: 'a' }), nameIn(null)], [{ en: 'a', es: 'b' }, null, null])
})
