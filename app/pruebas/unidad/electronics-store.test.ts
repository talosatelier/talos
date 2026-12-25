// The state of the page (src/electronics/store.ts) with a stand-in bridge: one selection for all the views, and nothing lost on the way.
import assert from 'node:assert/strict'
import test from 'node:test'
import { changed, Electronics, GHOST } from '../../src/electronics/store.ts'
import { designOf, openedOf } from '../electronics-design.mjs'
import { electronicsServer, makeElectronicsBridge, type BridgeOptions } from '../puente-electronics-pega.ts'

const until = async (f: () => boolean, what: string) => {
  for (let i = 0; i < 400; i++) {
    if (f()) return
    await new Promise((r) => setTimeout(r, 5))
  }
  assert.fail(`it did not come: ${what}`)
}
const EXAMPLE = { source: 'example', id: 'leg' } as const
const MINE = { source: 'project', id: 'mine' } as const
function bench(o: BridgeOptions = {}) {
  const server = electronicsServer()
  server.designs.set('mine', { opened: openedOf({ id: 'mine' }), sha256: 'a'.repeat(64) })
  const b = makeElectronicsBridge(server, o)
  const s = new Electronics(b.bridge)
  s.start()
  const open = async (d: typeof EXAMPLE | typeof MINE = EXAMPLE) => { const before = s.state.design; await s.openDesign(d); await until(() => s.state.design !== null && s.state.design !== before, 'the design') }
  return { server, b, s, open }
}

test('entering asks what can be opened and what designs there are; opening one shows it', async () => {
  const { s, open } = bench()
  s.enter()
  await until(() => s.state.can !== null && s.state.list !== null, 'what there is')
  assert.deepEqual([s.state.open, s.state.can!.examples[0]!.id, s.state.list!.designs[0]!.id], [true, 'leg', 'mine'])
  await open()
  assert.deepEqual([s.state.design!.index.opened.design.id, s.state.running, s.state.selection], ['leg', null, null])
})

test('one selection for all the views: changing view, leaving and coming back lose nothing', async () => {
  const { s, open } = bench()
  s.enter()
  await open()
  s.select({ kind: 'pin', id: 'knee:CAN1.1' })
  s.set({ ghost: 0.2, explode: 0.5, zoom: 1.5 })
  s.toggle({ fn: 'phase' })
  const { selection, related, design, hidden } = s.state
  assert.ok(related!.wires.has('bus_1_h'))
  for (const v of ['schematic', 'wiring', 'schematic'] as const) s.show(v)
  s.leave()
  s.enter()
  assert.deepEqual([s.state.selection, s.state.related, s.state.design, s.state.hidden, s.state.view], [selection, related, design, hidden, 'schematic'])
  assert.deepEqual([s.state.ghost, s.state.explode, s.state.zoom], [0.2, 0.5, 1.5])
})

test('what is chosen takes the schematic to its board, unless it is already in sight', async () => {
  const { s, open } = bench()
  await open()
  s.select({ kind: 'component', id: 'knee' })
  assert.equal(s.state.focus, 'knee')
  // The pin at the other end of its bus: the board stays. That of a line that does not get to it: to its own.
  s.select({ kind: 'pin', id: 'hip:CAN_DBG1.1' })
  assert.equal(s.state.focus, 'knee')
  s.select({ kind: 'pin', id: 'imu:CONN3.3' })
  assert.equal(s.state.focus, 'imu')
  s.select({ kind: 'wire', id: 'bat_plus' })
  assert.equal(s.state.focus, 'imu')
  s.look(null)
  assert.deepEqual([s.state.focus, s.state.selection], [null, { kind: 'wire', id: 'bat_plus' }])
  s.select({ kind: 'component', id: 'nobody' })
  assert.deepEqual(s.state.selection, { kind: 'wire', id: 'bat_plus' })
  s.select(null)
  assert.deepEqual([s.state.selection, s.state.related], [null, null])
})

test('a finding of many places lights them all, and nothing else; again, or on choosing something, it is put out', async () => {
  const { s, open } = bench()
  await open()
  const { wires } = s.state.design!.index.opened.design
  const at = wires.slice(0, 9).map((w) => ({ kind: 'wire' as const, id: w.id }))
  s.state.design!.index.opened.check.findings.push({ code: 'bend_too_tight', level: 'warning', text: { en: 'x', es: 'x' }, at }, { code: 'not_checkable', level: 'info', text: { en: 'y', es: 'y' }, at: [] })
  const n = s.state.design!.index.opened.check.findings.length - 2
  s.select({ kind: 'component', id: 'knee' })
  const { pointed } = s.state
  s.light(n)
  assert.deepEqual([s.state.finding, s.state.selection, s.state.focus, s.state.pointed], [n, null, null, pointed + 1])
  assert.deepEqual([...s.state.related!.wires].sort(), at.map((w) => w.id).sort())
  s.light(n)
  assert.deepEqual([s.state.finding, s.state.related], [null, null])
  s.light(n)
  s.select({ kind: 'wire', id: wires[0]!.id })
  assert.deepEqual([s.state.finding, s.state.related!.wires.size], [null, 1])
  s.light(n + 1)
  s.light(99)
  assert.equal(s.state.selection!.id, wires[0]!.id, 'what is about nothing in particular lights nothing up')
})

test('the limits: the parts are always seen through, and the sliders do not go over', async () => {
  const { s } = bench()
  s.set({ ghost: 1, explode: 7, zoom: 90 })
  assert.deepEqual([s.state.ghost, s.state.explode, s.state.zoom], [GHOST.max, 1, 3])
  s.set({ ghost: 0, explode: -1, zoom: 0 })
  assert.deepEqual([s.state.ghost, s.state.explode, s.state.zoom], [GHOST.min, 0, 0.4])
})

test('the file of the project changes: it is said, and opening it again keeps what was chosen if it is still there', async () => {
  const { s, server, open } = bench()
  await open(MINE)
  await until(() => s.state.list !== null, 'the list')
  assert.equal(changed(s.state), false)
  s.select({ kind: 'component', id: 'imu' })
  const without = designOf({ id: 'mine' })
  server.designs.set('mine', { opened: openedOf({ id: 'mine', components: without.components.filter((c) => c.id !== 'imu'), wires: without.wires.filter((w) => w.cable !== 'imu'), nets: without.nets.map((n) => ({ ...n, pins: n.pins.filter((p) => !p.startsWith('imu:')) })) }), sha256: 'b'.repeat(64) })
  await s.readList()
  assert.equal(changed(s.state), true)
  await open(MINE)
  assert.deepEqual([s.state.selection, s.state.focus], [null, null])
  await until(() => changed(s.state) === false, 'the list, read again')
  server.designs.clear()
  await s.readList()
  assert.equal(changed(s.state), true)
  // An example does not change under anybody.
  await open(EXAMPLE)
  assert.equal(changed(s.state), false)
})

test('«Open another», asked for while one is being opened again: what ends does not take one away from there', async () => {
  const { s, open } = bench()
  await open(MINE)
  const before = s.state.design
  void s.openDesign(MINE)
  s.choose(true)
  await until(() => s.state.design !== before, 'the design')
  assert.equal(s.state.choosing, true)
  await open()
  assert.equal(s.state.choosing, false)
})

test('come in from the card of a component: it is chosen as soon as a design that has it is open', async () => {
  const { s, open } = bench()
  s.enter('knee_motor')
  assert.equal(s.state.selection, null)
  await open()
  assert.deepEqual(s.state.selection, { kind: 'component', id: 'knee_motor' })
  s.leave()
  s.enter('hip')
  assert.deepEqual(s.state.selection, { kind: 'component', id: 'hip' })
  s.enter('a_part_of_something_else')
  assert.deepEqual(s.state.selection, { kind: 'component', id: 'hip' })
})

test('what fails is said, and takes nothing away from what is open', async () => {
  const { s, b, open } = bench()
  await open()
  const { design } = s.state
  await s.openDesign({ source: 'project', id: 'gone' })
  await until(() => s.state.failure !== null, 'why')
  assert.deepEqual([s.state.failure!.text, s.state.design], ['No hay ningún diseño «gone».', design])
  b.options.refuses = { ok: false, codigo: 'ocupado', texto: 'Ya hay uno.' }
  await s.openDesign(EXAMPLE)
  assert.deepEqual([s.state.failure!.text, s.state.running], ['Ya hay uno.', null])
})

test('what the program leaves cannot be read: it is said where, and what was open stays', async () => {
  const { s, server, open } = bench()
  await open()
  const { design } = s.state
  const odd = structuredClone(openedOf()) as unknown as { design: { wires: { awg: unknown }[] } }
  odd.design.wires[2]!.awg = 'thick'
  server.example = odd as never
  await s.openDesign(EXAMPLE)
  await until(() => s.state.failure !== null, 'why')
  assert.match(s.state.failure!.text, /wires\[2\]\.awg/)
  assert.deepEqual([s.state.design, s.state.reading], [design, false])
})

test('stopped, it says nothing; what the app tells of another window does not get mixed up', async () => {
  const { s, b } = bench({ waits: true })
  const p = s.openDesign(EXAMPLE)
  assert.equal(s.state.running?.design.id, 'leg')
  await p
  await s.stop()
  assert.deepEqual([b.stopped, s.state.running, s.state.failure, s.state.design], [1, null, null, null])
  b.put({ estado: null, fallo: null, hecho: { what: 'nobody knows' } })
  assert.equal(s.state.design, null)
})
