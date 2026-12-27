// The state of the page (src/electronics/store.ts) with a stand-in bridge: one selection for all the views, and nothing lost on the way.
import assert from 'node:assert/strict'
import test from 'node:test'
import { changed, Electronics, GHOST, unsure } from '../../src/electronics/store.ts'
import { readOpened } from '../../src/electronics/read.ts'
import { index } from '../../src/electronics/related.ts'
import { RULES } from '../../src/electronics/rules.ts'
import { designOf, openedOf } from '../electronics-design.mjs'
import type { AgentsAtWork } from '../../src/electronics/turns.ts'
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
function bench(o: BridgeOptions = {}, agents: AgentsAtWork | null = null, rules = true) {
  const server = electronicsServer()
  server.designs.set('mine', { opened: openedOf({ id: 'mine', assembly: 'robot' }), sha256: 'a'.repeat(64) })
  const b = makeElectronicsBridge(server, o)
  const s = new Electronics(b.bridge, agents, rules)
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
  const { findings } = s.state.design!.index.opened.check!
  findings.push({ code: 'bend_too_tight', level: 'warning', text: { en: 'x', es: 'x' }, at }, { code: 'not_checkable', level: 'info', text: { en: 'y', es: 'y' }, at: [] })
  const n = findings.length - 2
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

test('the app goes by the switch: what it opens has what the rules say only if it says so', () => {
  assert.equal(new Electronics({} as never).state.rules, RULES)
  assert.equal(index(openedOf()).opened.check === null, !RULES)
})

test('of a design that no rule has looked at, the page has no check to show, whatever its switch says', () => {
  for (const rules of [true, false]) assert.equal(index(readOpened(openedOf({}, { rules: 0, findings: [], checked: [], not_checked: [] }), rules), rules).opened.check, null)
  assert.notEqual(index(readOpened(openedOf(), true), true).opened.check, null)
})

test('without the rules, a design is opened also if what they say cannot be understood', async () => {
  const odd = structuredClone(openedOf()) as any
  odd.check.findings[0].level = 'dreadful'
  for (const rules of [false, true]) {
    const { server, s } = bench({}, null, rules)
    server.designs.set('mine', { opened: odd, sha256: 'a'.repeat(64) })
    s.enter()
    await until(() => s.state.list !== null, 'what there is')
    await s.openDesign(MINE)
    await until(() => s.state.design !== null || s.state.failure !== null, 'the design, or why not')
    assert.deepEqual([s.state.design?.ref ?? null, s.state.failure?.design ?? null], rules ? [null, MINE] : [MINE, null])
  }
})

test('without the rules, what they say does not get to the page: there is nothing of it to count, to light or to show', async () => {
  const { s, open } = bench({}, null, false)
  await open()
  const { index: x } = s.state.design!
  assert.deepEqual([s.state.rules, x.opened.check], [false, null])
  assert.doesNotMatch(JSON.stringify(x.opened), /not_checked|too_much_current|cautious table/)
  // What is measured on the drawing of each wire is not of any rule.
  assert.equal(x.worked['bat_plus']!.resistance_ohm, 0.0021)
  s.select({ kind: 'component', id: 'knee' })
  const before = s.state
  s.light(0)
  assert.equal(s.state, before)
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

test('what is open and what is put away in the column stays on changing view, on leaving and on opening the same one again; another design begins as the first time', async () => {
  const { s, server, open } = bench()
  const now = () => [[...s.state.unfolded.sections].sort(), [...s.state.unfolded.findings]]
  const first = [['layers', 'look'], []]
  assert.deepEqual(now(), first)
  s.enter()
  await open(MINE)
  s.fold('look')
  s.fold('boards')
  s.unfold('findings')
  s.unfold('findings')
  s.foldFinding(2)
  s.foldFinding(0)
  s.foldFinding(2)
  assert.deepEqual(now(), [['boards', 'findings', 'layers'], [0]], 'what leads to a section does not close it')
  s.show('schematic')
  s.leave()
  s.enter()
  s.select({ kind: 'component', id: 'knee' })
  assert.deepEqual(now(), [['boards', 'findings', 'layers'], [0]])
  // Made again: the first of its findings may be another one.
  server.designs.set('mine', { opened: openedOf({ id: 'mine' }), sha256: 'b'.repeat(64) })
  await open(MINE)
  assert.deepEqual(now(), [['boards', 'findings', 'layers'], []])
  s.foldFinding(1)
  await open(EXAMPLE)
  assert.deepEqual(now(), first)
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

test('come in from the card of a component: it is chosen as soon as a design of its assembly is open', async () => {
  const { s, open } = bench()
  s.enter({ assembly: 'robot', id: 'knee_motor' })
  assert.deepEqual([s.state.selection, s.state.notHere], [null, null])
  await open(MINE)
  assert.deepEqual([s.state.selection, s.state.notHere], [{ kind: 'component', id: 'knee_motor' }, null])
  s.leave()
  s.enter({ assembly: 'robot', id: 'hip' })
  assert.deepEqual(s.state.selection, { kind: 'component', id: 'hip' })
})

test('come in from the card of a component the design does not have: it is said, and the card of another one does not answer for it', async () => {
  const { s, open } = bench()
  s.enter()
  await open(MINE)
  s.select({ kind: 'component', id: 'hip' })
  s.leave()
  s.enter({ assembly: 'robot', id: 'camera' })
  assert.deepEqual([s.state.selection, s.state.related, s.state.notHere], [null, null, { assembly: 'robot', id: 'camera', why: 'absent' }])
  // Something is chosen: that question is over, also if the design is opened again.
  s.select({ kind: 'component', id: 'knee' })
  assert.equal(s.state.notHere, null)
  await open(MINE)
  assert.deepEqual([s.state.selection, s.state.notHere], [{ kind: 'component', id: 'knee' }, null])
})

test('come in from a component of the robot with the design of something else open: the one with the same name in it is not chosen', async () => {
  const { s, open } = bench()
  s.enter()
  await open(EXAMPLE)
  s.select({ kind: 'component', id: 'hip' })
  s.leave()
  s.enter({ assembly: 'robot', id: 'battery' })
  assert.deepEqual([s.state.selection, s.state.notHere], [null, { assembly: 'robot', id: 'battery', why: 'elsewhere' }])
  // The design it is of finds it.
  await open(MINE)
  assert.deepEqual([s.state.selection, s.state.notHere], [{ kind: 'component', id: 'battery' }, null])
  // Coming in by the row asks for nothing.
  s.leave()
  s.enter({ assembly: 'another', id: 'battery' })
  assert.deepEqual(s.state.notHere, { assembly: 'another', id: 'battery', why: 'elsewhere' })
  s.enter()
  assert.equal(s.state.notHere, null)
})

test('the list says why it could not be read, and then nobody says that the design has not changed', async () => {
  const { s, b, open } = bench()
  await open(MINE)
  await until(() => changed(s.state) === false, 'the list')
  assert.equal(unsure(s.state), false)
  const { lista } = b.bridge
  b.bridge.lista = async () => ({ designs: [], misnamed: [], more: 0, project: true, trouble: 'TALOS no tiene permiso.' })
  await s.readList()
  assert.deepEqual([s.state.list, s.state.listTrouble, changed(s.state), unsure(s.state)], [null, 'TALOS no tiene permiso.', null, true])
  b.bridge.lista = lista
  await s.lookAgain()
  assert.deepEqual([s.state.listTrouble, changed(s.state), unsure(s.state)], [null, false, false])
  // Its file could not be read when the list was.
  b.bridge.lista = async () => ({ designs: [{ id: 'mine', name: null, sha256: null }], misnamed: [], more: 0, project: true, trouble: null })
  await s.readList()
  assert.deepEqual([changed(s.state), unsure(s.state)], [null, true])
})

test('a design that does not fit in the list is not said to be gone', async () => {
  const { s, b, open } = bench()
  await open(MINE)
  await until(() => s.state.list !== null, 'the list')
  const designs = Array.from({ length: 200 }, (_, i) => ({ id: `a${i}`, name: null, sha256: null }))
  b.bridge.lista = async () => ({ designs, misnamed: [], more: 1, project: true, trouble: null })
  await s.readList()
  assert.deepEqual([changed(s.state), unsure(s.state)], [null, true])
  b.bridge.lista = async () => ({ designs, misnamed: [], more: 0, project: true, trouble: null })
  await s.readList()
  assert.equal(changed(s.state), true)
})

test('a notice that has been taken away does not come back with the next design', async () => {
  const { s, open } = bench()
  s.enter()
  await open(EXAMPLE)
  s.enter({ assembly: 'robot', id: 'battery' })
  s.dismiss('notHere')
  await open(EXAMPLE)
  assert.deepEqual([s.state.notHere, s.state.selection], [null, null])
  await open(MINE)
  assert.deepEqual([s.state.notHere, s.state.selection], [null, null])
})

test('coming in from a component with the designs on screen: its design is what is seen, and not the list', async () => {
  const { s, open } = bench()
  s.enter()
  await open(MINE)
  s.choose(true)
  s.leave()
  s.enter()
  assert.equal(s.state.choosing, true, 'by the row, everything is as it was left')
  s.leave()
  s.enter({ assembly: 'robot', id: 'hip' })
  assert.deepEqual([s.state.choosing, s.state.selection], [false, { kind: 'component', id: 'hip' }])
})

test('with the page open, what the agent leaves is seen when its turn ends; with it closed, nobody looks', async () => {
  let tell = () => undefined as void
  type State = AgentsAtWork['estado']['agentes'][number]['estado']
  const agents = { estado: { agentes: [{ sesion: 'a', estado: 'trabajando' }, { sesion: 'b', estado: 'espera_mensaje' }] as { sesion: string; estado: State }[] }, suscribir: (f: () => void) => { tell = f; return () => { tell = () => undefined } } }
  const says = (...all: State[]) => { agents.estado = { agentes: all.map((estado, i) => ({ sesion: 'ab'[i]!, estado })) }; tell() }
  const { s, b, server, open } = bench({}, agents)
  let looks = 0
  const { lista } = b.bridge
  b.bridge.lista = () => { looks++; return lista() }
  const settled = async () => { await s.readList(); looks = 0 }
  s.enter()
  await open(MINE)
  await until(() => changed(s.state) === false, 'the list')
  await settled()
  server.designs.set('mine', { opened: openedOf({ id: 'mine' }), sha256: 'b'.repeat(64) })
  server.designs.set('other', { opened: openedOf({ id: 'other' }), sha256: 'c'.repeat(64) })
  says('espera_permiso', 'espera_mensaje')
  assert.equal(looks, 0, 'it is still at work')
  says('espera_mensaje', 'espera_mensaje')
  await until(() => changed(s.state) === true, 'the list, read again')
  assert.deepEqual([looks, s.state.list!.designs.length], [1, 2])
  says('espera_mensaje', 'trabajando')
  says('espera_mensaje')
  assert.equal(looks, 2, 'one that goes while it was at work has ended')
  await settled()
  s.leave()
  says('trabajando')
  says('terminado')
  assert.equal(looks, 0)
})

test('back in the window, the designs are read again; only with the page open, and only once however many times it comes back', async () => {
  const had = Object.getOwnPropertyDescriptor(globalThis, 'window')
  const window = new EventTarget()
  Object.defineProperty(globalThis, 'window', { value: window, configurable: true })
  try {
    const { s, b, server, open } = bench()
    const back = () => window.dispatchEvent(new Event('focus'))
    s.enter()
    s.enter()
    await open(MINE)
    await until(() => changed(s.state) === false, 'the list')
    await s.readList()
    let looks = 0
    let at = 0
    const { lista } = b.bridge
    b.bridge.lista = async () => { looks++; assert.equal(++at, 1, 'one at a time'); await new Promise((r) => setTimeout(r, 10)); const r = await lista(); at--; return r }
    back()
    server.designs.set('mine', { opened: openedOf({ id: 'mine' }), sha256: 'b'.repeat(64) })
    for (let i = 0; i < 9; i++) back()
    await s.readList()
    assert.deepEqual([looks, changed(s.state)], [2, true], 'the one being read, and one more')
    s.leave()
    back()
    await new Promise((r) => setTimeout(r, 20))
    assert.equal(looks, 2)
  } finally {
    if (had) Object.defineProperty(globalThis, 'window', had)
    else delete (globalThis as { window?: unknown }).window
  }
})

test('a list read before the design was opened does not say that it has changed, whenever it comes', async () => {
  const { s, b, server, open } = bench()
  await s.readList()
  // It changes after the list, and it is opened: what is on screen is what there is now.
  server.designs.set('mine', { opened: openedOf({ id: 'mine' }), sha256: 'b'.repeat(64) })
  const said = new Set<unknown>()
  s.subscribe(() => { if (s.state.design) said.add(changed(s.state)).add(unsure(s.state) && 'unsure') })
  // One more, asked for before and which comes after.
  const { lista } = b.bridge
  let late = () => undefined as void
  const old = { designs: [{ id: 'mine', name: null, sha256: 'a'.repeat(64) }], misnamed: [], more: 0, project: true, trouble: null }
  b.bridge.lista = () => new Promise((r) => { late = () => { b.bridge.lista = lista; r(old) } })
  void s.readList()
  await open(MINE)
  late()
  await until(() => changed(s.state) === false, 'the list of now')
  assert.deepEqual([...said].filter((x) => x !== null), [false], 'and nobody says it is not known, either')
})

test('what could not be opened is taken away when it has been read', async () => {
  const { s } = bench()
  await s.openDesign({ source: 'project', id: 'gone' })
  await until(() => s.state.failure !== null, 'why')
  s.dismiss('failure')
  assert.equal(s.state.failure, null)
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
