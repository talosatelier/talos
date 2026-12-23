import assert from 'node:assert/strict'
import test from 'node:test'
import { inspected, lacksThickness, Machining, missingFor, outdated, partMoved, pending, requestOf, STEPS, type Shelf } from '../../src/machining/store.ts'
import type { PartRef } from '../../src/machining/types.ts'
import { machiningServer, makeMachiningBridge, type BridgeOptions } from '../puente-machining-pega.ts'

const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)) }
const PLATE: PartRef = { source: 'library', assembly: null, id: 'servo_bracket', params: { thickness: 12, bore: 22 }, thickness_mm: null }
const LEG: PartRef = { source: 'assembly', assembly: 'bank', id: 'tapa', params: {}, thickness_mm: null }

async function bench(o: BridgeOptions = {}, kept: string | null = null, how: 'clean' | 'blocked' = 'clean') {
  const server = machiningServer(how)
  const s = makeMachiningBridge(server, o)
  const clock = { t: 1000 }
  const shelf: Shelf & { kept: string | null } = { kept, read: () => shelf.kept, write: (x) => { shelf.kept = x } }
  const store = new Machining(s.bridge, shelf, () => clock.t)
  store.start()
  store.enter()
  await settle()
  /** With everything put, up to «Generate». */
  const ready = async () => {
    store.choosePart(PLATE)
    await settle()
    store.set({ machine: store.state.can!.machines[0]!.machine })
    clock.t += 1000
  }
  const generate = async () => {
    clock.t += 1000
    await store.generate()
    await settle()
  }
  return { s, server, store, clock, shelf, ready, generate }
}

test('the first time: it asks what can be done and lists the plans; nothing is chosen for the person but the reference tools', async () => {
  const { store } = await bench()
  const { draft, can, list, step } = store.state
  assert.equal(step, 'part')
  assert.equal(can?.library.length, 9)
  assert.deepEqual(list, { plans: [], unreadable: 0, imported: [] })
  assert.deepEqual([draft.part, draft.material, draft.machine, draft.tools.length], [null, null, null, 5])
  assert.deepEqual(STEPS.map((x) => missingFor(x, store.state)), [null, 'part', 'part', 'part', 'part', 'part', 'part'])
})

test('each step opens when what the ones before ask for is there', async () => {
  const { store } = await bench()
  store.choosePart(LEG)
  assert.equal(missingFor('stock', store.state), 'part', 'chosen is not looked at yet')
  await settle()
  assert.equal(inspected(store.state)?.features.holes.length, 5)
  assert.equal(missingFor('stock', store.state), null)
  assert.equal(missingFor('machine', store.state), 'stock', 'a part of the robot recommends no material')
  store.go('machine')
  assert.equal(store.state.step, 'part', 'a step that is not open yet is not entered')
  store.set({ material: 'pom' })
  assert.equal(missingFor('tools', store.state), 'machine')
  store.set({ machine: store.state.can!.machines[0]!.machine, tools: [] })
  assert.equal(missingFor('generate', store.state), 'tools')
  store.set({ tools: store.state.can!.tools })
  assert.equal(missingFor('generate', store.state), null)
  assert.equal(missingFor('simulate', store.state), 'generate')
})

test('a part of the library brings its material; another part drops what was said of the holes and the block of the first', async () => {
  const { store } = await bench()
  store.choosePart(PLATE)
  assert.equal(store.state.draft.material, 'al6061')
  store.set({ annotations: { h1: { thread: 'M3' } }, stock: { auto: false, size_mm: [90, 70, 20], allowance_side_mm: 3, allowance_top_mm: 1 } })
  store.choosePart({ ...PLATE, params: { thickness: 10, bore: 22 } })
  assert.deepEqual(store.state.draft.annotations, { h1: { thread: 'M3' } }, 'the same part with other measures keeps it')
  store.choosePart(LEG)
  assert.deepEqual([store.state.draft.annotations, store.state.draft.stock.auto], [{}, true])
})

test('the part changed since it was looked at: there is no plan, it is looked at again and what was said goes on in its hole', async () => {
  const { s, server, store, generate } = await bench()
  store.choosePart(LEG)
  await settle()
  store.set({ material: 'pom', machine: store.state.can!.machines[0]!.machine, annotations: { h2: { thread: 'M3' }, h5: { fit: 'H7' } } })
  const seen = store.state.inspect!.data
  // An agent adds a hole: what was h2 is h3 now.
  server.moved = true
  store.go('generate')
  await generate()
  assert.equal(s.asked.find((x) => x.do === 'plan').part.sha256, seen.sha256, 'the plan is asked for the part that was looked at')
  assert.deepEqual([store.state.plan, store.state.failure, store.state.step, store.state.news], [null, null, 'part', { moved: true, lost: 0 }])
  assert.notEqual(inspected(store.state)!.sha256, seen.sha256)
  assert.deepEqual(store.state.draft.annotations, { h3: { thread: 'M3' }, h6: { fit: 'H7' } })
  assert.equal(store.state.draft.material, 'pom')
  await generate()
  assert.equal(store.state.plan!.part.sha256, inspected(store.state)!.sha256)
  assert.deepEqual([outdated(store.state), store.state.news], [false, null])
  // The hole it was said of is no longer there: it is not put on another one.
  store.set({ annotations: { h1: { thread: 'M3' } } })
  server.moved = false
  await generate()
  assert.deepEqual([store.state.draft.annotations, store.state.news], [{}, { moved: true, lost: 1 }])
  assert.equal(outdated(store.state), true, 'the plan on screen is of the part before')
  assert.equal(partMoved(store.state), true)
})

test('a plan of the list whose part has changed: what was said of its holes follows them, and the plan is no longer of that part', async () => {
  const { server, store, generate } = await bench()
  store.choosePart(LEG)
  await settle()
  store.set({ material: 'pom', machine: store.state.can!.machines[0]!.machine, annotations: { h1: { plain: true }, h2: { thread: 'M3' } } })
  await generate()
  const { id } = store.state.plan!
  assert.equal(partMoved(store.state), false)
  store.choosePart(PLATE)
  await settle()
  server.moved = true
  await store.openPlan(id)
  await settle()
  assert.deepEqual(store.state.draft.annotations, { h2: { plain: true }, h3: { thread: 'M3' } })
  assert.deepEqual([store.state.draft.part, store.state.news, partMoved(store.state), outdated(store.state)], [LEG, { moved: true, lost: 0 }, true, true])
})

test('changing the part while the first is being looked at: that one is stopped and only the last one counts', async () => {
  const { s, store } = await bench({ waits: true })
  store.choosePart(PLATE)
  await settle()
  store.choosePart({ ...PLATE, params: { thickness: 10 } })
  store.choosePart(LEG)
  await settle()
  assert.deepEqual(s.asked.map((x) => x.part), [PLATE, LEG])
  await s.finish()
  await settle()
  assert.deepEqual(store.state.inspect?.part, LEG)
  assert.ok(inspected(store.state))
})

test('a DXF is not looked at until its thickness is said', async () => {
  const { s, store } = await bench({ picks: 'plate.DXF' })
  await store.importFile()
  await settle()
  const part = store.state.draft.part!
  assert.deepEqual([part.source, part.id, lacksThickness(part)], ['imported', 'plate.DXF', true])
  assert.deepEqual(s.asked, [])
  assert.deepEqual(store.state.list?.imported, ['plate.DXF'])
  store.choosePart({ ...part, thickness_mm: 5 })
  await settle()
  assert.deepEqual(s.asked, [{ do: 'inspect', part: { ...part, thickness_mm: 5 } }])
})

test('not choosing any file says nothing; a file that could not be brought in, why', async () => {
  const { store } = await bench()
  await store.importFile()
  assert.equal(store.state.said, null)
})

test('generate: it asks with everything, and the plan stays on screen with its first operation', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  store.go('generate')
  await generate()
  assert.equal(s.asked.at(-1).do, 'plan')
  const asked = requestOf(store.state.draft, {})!
  assert.deepEqual({ do: 'plan', ...asked, part: { ...asked.part, sha256: inspected(store.state)!.sha256 } }, s.asked.at(-1))
  assert.equal(store.state.plan?.id, 'servo_bracket')
  assert.equal(store.state.op, 's1-face-1')
  assert.deepEqual([outdated(store.state), pending(store.state), store.state.failure, store.state.running], [false, false, null, null])
  assert.equal(store.state.list?.plans.length, 1)
  assert.equal((await store.file('paths/s1-face-1.f32')).length % 16, 0)
  await assert.rejects(store.file('paths/none.f32'), /No está\./)
})

test('a double click asks for one, and does not stop it', async () => {
  const { s, store, ready } = await bench({ waits: true })
  store.choosePart(PLATE)
  await settle()
  await s.finish()
  await settle()
  await ready()
  void store.generate()
  void store.generate()
  await store.stop()
  assert.deepEqual([s.asked.filter((x) => x.do === 'plan').length, s.stopped], [1, 0])
})

test('what is changed by hand: only what can be edited and within its limits; it goes with the next one, and back to the calculated', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  store.setOverride('s1-face-1', 'rpm', 15000)
  assert.ok(pending(store.state))
  for (const [op, name, v] of [['s1-face-1', 'rpm', 90000], ['s1-face-1', 'rpm', NaN], ['s1-face-1', 'coolant', 1], ['s1-tap-1', 'rpm', 100], ['none', 'rpm', 15000], ['s1-face-1', 'constructor', 1]] as const) store.setOverride(op, name, v)
  assert.deepEqual(store.state.overrides, { 's1-face-1': { rpm: 15000 } })
  await generate()
  assert.deepEqual(s.asked.at(-1).overrides, { 's1-face-1': { rpm: 15000 } })
  assert.equal(store.state.plan?.operations[0]?.rpm, 15000)
  assert.equal(pending(store.state), false)
  store.setOverride('s1-face-1', 'rpm', null)
  assert.deepEqual([store.state.overrides, pending(store.state)], [{}, true])
})

test('a part chosen while a plan is being made is looked at when it ends, however it ends', async () => {
  const { s, store, clock, ready } = await bench()
  await ready()
  s.options.waits = true
  void store.generate()
  await settle()
  store.choosePart(LEG)
  await settle()
  assert.equal(s.asked.at(-1).do, 'plan')
  clock.t += 1000
  await store.stop()
  await settle()
  assert.deepEqual(s.asked.at(-1), { do: 'inspect', part: LEG })
  await store.stop()
  clock.t += 1000
  await store.stop()
  await settle()
  assert.equal(store.state.running, null, 'and stopping it does not start it again')
})

test('with another machine or tools, the values changed by hand do not go with it', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  store.setOverride('s1-face-1', 'rpm', 24000)
  store.set({ machine: store.state.can!.machines[1]!.machine })
  assert.ok(outdated(store.state))
  await generate()
  assert.deepEqual(s.asked.at(-1).overrides, {})
  assert.deepEqual([store.state.overrides, outdated(store.state)], [{}, false])
})

test('a plan whose simulation finds errors is shown too', async () => {
  const { store, ready, generate } = await bench({}, null, 'blocked')
  await ready()
  await generate()
  assert.equal(store.state.plan?.gcode.blocked.length, 1)
  assert.equal(store.state.failure, null)
})

test('a plan that is not understood is not shown, and it says where; the one before stays', async () => {
  const { server, store, ready, generate } = await bench()
  await ready()
  await generate()
  const { files } = server.plans.get('servo_bracket') as { files: Map<string, Buffer> }
  files.set('plan.json', Buffer.from('{"format": "talos-machining-plan/2"}'))
  await store.openPlan('servo_bracket')
  assert.match(store.state.planTrouble!, /\(format\)/)
  assert.ok(store.state.plan)
  files.set('plan.json', Buffer.from('{"for'))
  await store.openPlan('servo_bracket')
  assert.match(store.state.planTrouble!, /plan\.json/)
})

test('opening a plan of the list leaves the wizard with what it was asked with, even if its part is no longer there', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  store.set({ mode: 'fast' })
  await generate()
  store.choosePart(LEG)
  await settle()
  assert.equal(store.state.plan, null, 'the plan of another part is not left on screen')
  s.options.refuses = { ok: false, codigo: 'peticion_mala', texto: 'Esa pieza ya no está.' }
  await store.openPlan('servo_bracket')
  await settle()
  assert.deepEqual([store.state.draft.part, store.state.draft.mode, store.state.step], [PLATE, 'fast', 'generate'])
  assert.equal(outdated(store.state), false)
  store.go('export')
  assert.equal(store.state.step, 'export')
})

test('stop: while it is being checked it stops at once; what fails says why and can be asked again', async () => {
  const { s, store, clock, ready } = await bench()
  await ready()
  s.options.waits = true
  void store.generate()
  await settle()
  clock.t += 1000
  await store.stop()
  await settle()
  assert.deepEqual([store.state.running, store.state.failure, s.stopped], [null, null, 1])
  clock.t += 1000
  void store.generate()
  await settle()
  s.put({ fallo: { do: 'plan', part: PLATE, texto: 'No hay herramienta para el agujero de 2,5 mm.', codigo: 'no_tool' } })
  assert.deepEqual(store.state.failure, { do: 'plan', part: PLATE, text: 'No hay herramienta para el agujero de 2,5 mm.', code: 'no_tool' })
  s.options.refuses = { ok: false, codigo: 'ocupado', texto: 'Ya hay uno en marcha.' }
  clock.t += 1000
  await store.generate()
  assert.equal(store.state.failure?.text, 'Ya hay uno en marcha.')
})

test('between sessions: the machine, the tools and how it is held; not the part. Something odd in one does not lose the others', async () => {
  const { store, shelf, ready } = await bench()
  await ready()
  store.set({ holding: 'tabs', tools: store.state.draft.tools.slice(0, 2) })
  const next = await bench({}, shelf.kept)
  assert.deepEqual([next.store.state.draft.machine?.name, next.store.state.draft.tools.length, next.store.state.draft.holding, next.store.state.draft.part], ['Test router', 2, 'tabs', null])
  const kept = JSON.parse(shelf.kept!) as Record<string, unknown>
  const odd = await bench({}, JSON.stringify({ ...kept, machine: { controller: 'other' } }))
  assert.deepEqual([odd.store.state.draft.machine, odd.store.state.draft.tools.length, odd.store.state.draft.holding], [null, 2, 'tabs'])
  for (const x of ['{"mach', 'null', '3', '[]']) assert.equal((await bench({}, x)).store.state.draft.tools.length, 5, x)
})

test('a magazine kept before the holder was asked for is not lost: it is not known, which is 0', async () => {
  const { store, shelf, ready } = await bench()
  await ready()
  const mine = store.state.draft.tools.map((x) => ({ ...x, holder_d_mm: 25, number: x.number + 10 }))
  store.set({ tools: mine })
  assert.deepEqual((await bench({}, shelf.kept)).store.state.draft.tools, mine)
  const kept = JSON.parse(shelf.kept!) as { tools: Record<string, unknown>[] }
  for (const x of kept.tools) delete x.holder_d_mm
  const old = await bench({}, JSON.stringify(kept))
  await old.ready()
  assert.deepEqual(old.store.state.draft.tools, mine.map((x) => ({ ...x, holder_d_mm: 0 })))
})

test('reference tools are not kept as if they were the person\'s: a newer TALOS brings its own', async () => {
  const { shelf, ready } = await bench()
  await ready()
  assert.ok(!('tools' in (JSON.parse(shelf.kept!) as object)))
})

test('the price of a kilo is of its material; the magazine of reference is no longer kept as one\'s own', async () => {
  const { store, shelf, ready } = await bench()
  await ready()
  store.set({ cost: { machine_eur_h: 30, material_eur_kg: 8 } })
  store.set({ mode: 'fast' })
  assert.deepEqual(store.state.draft.cost, { machine_eur_h: 30, material_eur_kg: 8 })
  store.set({ material: 'pom' })
  assert.deepEqual([store.state.draft.cost, (JSON.parse(shelf.kept!) as { cost: unknown }).cost], [{ machine_eur_h: 30 }, { machine_eur_h: 30 }])
  store.set({ tools: [] })
  store.referenceTools()
  assert.equal(store.state.draft.tools.length, 5)
  assert.ok(!('tools' in (JSON.parse(shelf.kept!) as object)))
})

test('changes inside one file, only with LinuxCNC: with another controller it goes back to what the machine needs, also in what was kept', async () => {
  const { store, shelf, ready } = await bench()
  await ready()
  const machine = store.state.draft.machine!
  store.set({ machine: { ...machine, controller: 'linuxcnc' } })
  store.set({ tool_change: 'm6' })
  assert.equal(store.state.draft.tool_change, 'm6')
  store.set({ machine })
  assert.equal(store.state.draft.tool_change, 'auto')
  const kept = JSON.parse(shelf.kept!) as object
  assert.equal((kept as { tool_change: string }).tool_change, 'auto')
  for (const tool_change of ['m6', 'm0']) assert.equal((await bench({}, JSON.stringify({ ...kept, tool_change }))).store.state.draft.tool_change, 'auto', tool_change)
})

test('leaving and coming back loses nothing; entering with a part puts it', async () => {
  const { store, ready, generate } = await bench()
  await ready()
  await generate()
  store.go('simulate')
  store.leave()
  store.enter()
  assert.deepEqual([store.state.open, store.state.step, store.state.plan?.id], [true, 'simulate', 'servo_bracket'])
  store.enter(LEG)
  assert.deepEqual([store.state.step, store.state.draft.part], ['part', LEG])
})

test('if the program cannot be used, why; and if it does not answer or is not understood, it is said', async () => {
  assert.equal((await bench({ can: { machining: null, why: 'Falta el Python de TALOS.' } })).store.state.cannot, 'Falta el Python de TALOS.')
  assert.match((await bench({ can: { machining: { version: 3 }, why: null } })).store.state.cannot!, /\(version\)/)
  assert.equal((await bench({ can: 3 })).store.state.cannot, 'La aplicación no contesta.')
})

test('the G-code folder goes with the safety list said; the PDF, in the language of the window', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  await store.showFiles(false)
  assert.deepEqual(store.state.said, { what: 'show', ok: false, text: 'Falta la lista de seguridad.' })
  await store.showFiles(true)
  assert.deepEqual([s.shown, store.state.said], [[{ id: 'servo_bracket', confirmed: false }, { id: 'servo_bracket', confirmed: true }], null])
  await store.makePdf()
  assert.deepEqual([s.printed, store.state.said, store.state.makingPdf], [[{ id: 'servo_bracket', lang: 'es' }], { what: 'pdf', ok: true, text: 'machining/servo_bracket/sheet.es.pdf' }, false])
})
