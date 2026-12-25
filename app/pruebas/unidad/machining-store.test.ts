import assert from 'node:assert/strict'
import test from 'node:test'
import { filesHeld, inspected, lacksThickness, Machining, missingFor, outdated, partMoved, pending, requestOf, STEPS, type Shelf } from '../../src/machining/store.ts'
import type { PartRef } from '../../src/machining/types.ts'
import { realSpacer, RULES, whatCan } from '../machining-plan.mjs'
import { machiningServer, makeMachiningBridge, type BridgeOptions } from '../puente-machining-pega.ts'

const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)) }
const PLATE: PartRef = { source: 'library', assembly: null, id: 'servo_bracket', params: { thickness: 12, bore: 22 }, thickness_mm: null }
const LEG: PartRef = { source: 'assembly', assembly: 'bank', id: 'tapa', params: {}, thickness_mm: null }

async function bench(o: BridgeOptions = {}, kept: string | null = null, how: 'clean' | 'blocked' = 'clean', server = machiningServer(how)) {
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
  assert.deepEqual(list, { plans: [], unreadable: 0, more: 0, imported: [] })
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
  const { sha256 } = store.state.list!.plans[0]!
  await store.showFiles(false)
  assert.deepEqual(store.state.said, { what: 'show', ok: false, text: 'Falta la lista de seguridad.' })
  await store.showFiles(true)
  assert.deepEqual([s.shown, store.state.said], [[{ id: 'servo_bracket', sha256, confirmed: false }, { id: 'servo_bracket', sha256, confirmed: true }], null])
  await store.makePdf()
  assert.deepEqual([s.printed, store.state.said, store.state.makingPdf], [[{ id: 'servo_bracket', sha256, lang: 'es' }], { what: 'pdf', ok: true, text: 'machining/servo_bracket/sheet.es.pdf' }, false])
})

/** Changes a plan of the server, as another process that makes it again. */
function rewrite(server: ReturnType<typeof machiningServer>, id: string) {
  const made = server.plans.get(id) as { plan: { operations: { ap_mm: number }[] }; files: Map<string, Buffer> }
  made.plan.operations[1]!.ap_mm += 1
  made.files.set('plan.json', Buffer.from(JSON.stringify(made.plan)))
}

test('on entering «Export» it is looked at again whether the part and the plan are still the same; with something else, the files are held', async () => {
  const { server, store, ready, generate } = await bench()
  await ready()
  await generate()
  store.go('export')
  await settle()
  assert.equal(filesHeld(store.state), null)
  for (const x of ['changed', 'gone', 'unknown'] as const) {
    store.go('simulate')
    server.design = x
    store.go('export')
    await settle()
    assert.equal(filesHeld(store.state), x)
  }
  server.design = 'same'
  rewrite(server, 'servo_bracket')
  store.go('export')
  await settle()
  assert.equal(filesHeld(store.state), 'remade')
  await store.openPlan('servo_bracket')
  assert.equal(filesHeld(store.state), null, 'opened again, it is the one there is')
  rewrite(server, 'servo_bracket')
  await store.openPlan('servo_bracket')
  assert.equal(filesHeld(store.state), null, 'also with a list from before')
})

test('a plan of other rules is no longer one that can be cut: it says so, gives nothing, and generating again brings a good one', async () => {
  const { server, store, ready, generate } = await bench()
  await ready()
  for (const rules of [RULES - 1, null]) {
    server.rules = rules
    await generate()
    assert.deepEqual([store.state.plan?.rules, filesHeld(store.state), outdated(store.state)], [rules, 'rules', true])
  }
  // With a value put by hand under other rules: it does not go with the new one.
  store.setOverride('s1-rough-1', 'ap_mm', 2)
  server.rules = undefined
  await generate()
  assert.deepEqual([filesHeld(store.state), outdated(store.state), store.state.overrides], [null, false, {}])
})

test('if the program does not say its rules, there is no way to know: nothing is given until it does', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  const { id } = store.state.plan!
  s.options.can = { machining: null, why: 'no contesta' }
  const later = new Machining(s.bridge, { read: () => null, write: () => undefined })
  later.start()
  await later.openPlan(id)
  assert.equal(filesHeld(later.state), null, 'while it is being asked nothing is said')
  await later.lookAgain()
  assert.deepEqual([filesHeld(later.state), outdated(later.state)], ['no_program', false])
  delete s.options.can
  await later.lookAgain()
  assert.equal(filesHeld(later.state), null)
})

test('files that are not as TALOS left them are held; and a plan set aside is known to be one', async () => {
  const { server, store, ready, generate } = await bench()
  await ready()
  await generate()
  server.left = 'changed'
  store.go('export')
  await settle()
  assert.equal(filesHeld(store.state), 'touched')
  assert.equal(outdated(store.state), false, 'the plan is still of what is put')
  const made = server.plans.get('servo_bracket')
  server.plans.set('servo_bracket_1', made)
  assert.equal(store.state.aside, null)
  await store.openPlan('servo_bracket_1')
  assert.equal(store.state.aside, 'servo_bracket')
  await store.openPlan('servo_bracket')
  assert.equal(store.state.aside, null)
  await store.openPlan('servo_bracket_1')
  store.choosePart(LEG)
  assert.equal(store.state.aside, null)
})

test('another plan opened while the app answers: what it says of the first one is not said of the second', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  store.choosePart(LEG)
  await settle()
  store.set({ material: 'pom' })
  await generate()
  const leg = store.state.plan!.id
  for (const what of ['ensenar', 'pdf'] as const) {
    await store.openPlan(leg)
    let answer = (_: unknown) => undefined as void
    s.bridge[what] = () => new Promise((r) => { answer = r })
    const asked = what === 'pdf' ? store.makePdf() : store.showFiles(true)
    assert.equal(store.state.makingPdf, what === 'pdf')
    await store.openPlan('servo_bracket')
    answer(what === 'pdf' ? { ok: true, file: `machining/${leg}/sheet.es.pdf` } : { ok: false, codigo: 'bloqueado', texto: 'x' })
    await asked
    assert.deepEqual([store.state.plan?.id, store.state.said, store.state.makingPdf], ['servo_bracket', null, false], what)
  }
})

test('if the app does not show the files, the list is read again: it is seen why', async () => {
  const { s, server, store, ready, generate } = await bench()
  await ready()
  await generate()
  server.design = 'changed'
  s.options.shows = { ok: false, codigo: 'otro_diseno', texto: 'El diseño ha cambiado.' }
  await store.showFiles(true)
  await settle()
  assert.deepEqual([store.state.said?.text, filesHeld(store.state)], ['El diseño ha cambiado.', 'changed'])
})

test('a list that is slow to come does not cover a later one', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  const { lista } = s.bridge
  const old = await lista()
  let late = () => undefined as void
  s.bridge.lista = () => new Promise((r) => { late = () => { r({ ...(old as object), plans: [] }) } })
  const first = store.readList()
  s.bridge.lista = lista
  await store.readList()
  late()
  await first
  assert.equal(store.state.list?.plans.length, 1)
})

test('the measures of the part changed with its plan on screen: the files are of another one, and are not asked for', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  await generate()
  store.choosePart({ ...PLATE, params: { thickness: 14, bore: 22 } })
  await settle()
  assert.equal(filesHeld(store.state), 'other_part')
  await store.showFiles(true)
  assert.deepEqual([s.shown, store.state.said?.ok], [[], false])
  assert.match(store.state.said!.text, /otra pieza o de otras medidas/)
  store.choosePart(PLATE)
  await store.showFiles(true)
  assert.equal(s.shown.length, 1)
})

test('another part chosen while a plan is being made: the plan is announced, not put over it; seeing it brings its part', async () => {
  const { s, store, ready, generate } = await bench()
  await ready()
  s.options.waits = true
  await generate()
  store.choosePart(LEG)
  s.options.waits = false
  await s.finish()
  await settle()
  assert.deepEqual([store.state.plan, store.state.draft.part, store.state.setAside], [null, LEG, null])
  assert.equal(inspected(store.state)?.features.holes.length, 5, 'the other part is looked at')
  assert.deepEqual([store.state.ready?.id, store.state.ready?.setAside], ['servo_bracket', null])
  assert.equal(store.state.ready!.name.es, store.state.list!.plans[0]!.name.es)
  await store.openReady()
  await settle()
  assert.deepEqual([store.state.plan?.id, store.state.draft.part, store.state.ready, store.state.step], ['servo_bracket', PLATE, null, 'generate'])
  assert.deepEqual([outdated(store.state), filesHeld(store.state)], [false, null])
})

test('another plan opened while one is being made stays on screen when that one ends', async () => {
  const { s, store, ready, generate } = await bench()
  store.choosePart(LEG)
  await settle()
  store.set({ material: 'pom', machine: store.state.can!.machines[0]!.machine })
  await generate()
  const { id } = store.state.plan!
  await ready()
  s.options.waits = true
  await generate()
  await store.openPlan(id)
  store.go('export')
  s.options.waits = false
  await s.finish()
  await settle()
  assert.deepEqual([store.state.plan?.id, store.state.step, store.state.ready?.id], [id, 'export', 'servo_bracket'])
  store.dismissReady()
  assert.equal(store.state.ready, null)
  // With nothing else opened since, the next one is put on screen as always.
  await generate()
  assert.deepEqual([store.state.plan?.id, store.state.ready], [id, null])
})

test('another plan of the same part opened while one is being made is not taken away either', async () => {
  const { s, server, store, ready, generate } = await bench()
  await ready()
  await generate()
  // The same part, kept with another name because it was of another material.
  const old = server.plans.get('servo_bracket') as { plan: { id: string }; files: Map<string, Buffer> }
  const plan = { ...old.plan, id: 'servo_bracket-pom' }
  server.plans.set(plan.id, { plan, files: new Map([...old.files, ['plan.json', Buffer.from(JSON.stringify(plan))]]) })
  s.options.waits = true
  await generate()
  await store.openPlan(plan.id)
  s.options.waits = false
  await s.finish()
  await settle()
  assert.deepEqual([store.state.plan?.id, store.state.ready?.id], [plan.id, 'servo_bracket'])
})

test('a part chosen while its plan is being read is not covered by it', async () => {
  const { store, ready, generate } = await bench()
  await ready()
  await generate()
  const opening = store.openPlan('servo_bracket')
  store.choosePart(LEG)
  await opening
  await settle()
  assert.deepEqual([store.state.plan, store.state.draft.part, store.state.opening], [null, LEG, null])
})

test('opening a plan of another machine does not change what the person has kept, and it comes back with another part', async () => {
  const old = await bench()
  await old.ready()
  old.store.set({ cost: { machine_eur_h: 99 } })
  await old.generate()
  const { store, shelf, s, generate } = await bench({}, null, 'clean', old.server)
  store.choosePart(LEG)
  await settle()
  const [first, second] = store.state.can!.tools
  const mine = { machine: { ...store.state.can!.machines[0]!.machine, name: 'My mill', rpm_max: 12000 }, tools: [{ ...first!, number: 90 }, { ...second!, number: 91 }], holding: 'clamps' as const, cost: { machine_eur_h: 20, material_eur_kg: 5 } }
  store.set({ material: 'pom', ...mine })
  const kept = shelf.kept
  await store.openPlan('servo_bracket')
  await settle()
  assert.equal(store.state.borrowed, true)
  assert.deepEqual([store.state.draft.machine?.name, store.state.draft.tools.length, store.state.draft.cost], ['Test router', 5, { machine_eur_h: 99 }])
  // Not even by changing something of the plan, or by asking for the reference tools in it.
  store.set({ holding: 'tabs', machine: { ...store.state.draft.machine!, rpm_max: 9000 }, tools: store.state.draft.tools.slice(1) })
  store.referenceTools()
  assert.equal(shelf.kept, kept)
  await store.openPlan('servo_bracket')
  store.choosePart(LEG)
  await settle()
  const put = () => { const { machine, tools, holding, cost } = store.state.draft; return { machine, tools, holding, cost } }
  assert.deepEqual([put(), store.state.borrowed], [{ ...mine, cost: { machine_eur_h: 20 } }, false], 'the price of a kilo was of the other material')
  assert.equal(shelf.kept, kept)
  await generate()
  assert.equal((s.asked.at(-1) as { machine: { name: string } }).machine.name, 'My mill')
})

test('with a plan open, what the person has can be put back; the plan is then of something else', async () => {
  const old = await bench()
  await old.ready()
  await old.generate()
  const { store } = await bench({}, null, 'clean', old.server)
  store.set({ machine: { ...store.state.can!.machines[0]!.machine, name: 'My mill' } })
  await store.openPlan('servo_bracket')
  await settle()
  assert.deepEqual([store.state.borrowed, outdated(store.state)], [true, false])
  store.useMine()
  assert.deepEqual([store.state.borrowed, store.state.draft.machine?.name, store.state.plan?.id, outdated(store.state)], [false, 'My mill', 'servo_bracket', true])
})

/** The library with how each part is held; the ones not named say nothing. */
const heldBy = (how: Record<string, unknown>): BridgeOptions => {
  const can = whatCan()
  return { can: { machining: { ...can, library: can.library.map((p: { id: string }) => (p.id in how ? { ...p, holding: how[p.id] } : p)) } } }
}
const thePart = (id: string): PartRef => ({ source: 'library', assembly: null, id, params: {}, thickness_mm: null })
const heldIn = (kept: string | null) => (JSON.parse(kept!) as { holding: string }).holding

test('a part of the library brings how it is held, and that is not kept as what the person has: with another part, theirs comes back', async () => {
  const { store, shelf } = await bench(heldBy({ femur_plate: 'tabs', motor_mount: 'vise' }))
  store.set({ holding: 'clamps' })
  store.choosePart(thePart('femur_plate'))
  assert.equal(store.state.draft.holding, 'tabs')
  // Something else is put, and what is kept is written again: with the holding of the person.
  store.set({ machine: store.state.can!.machines[0]!.machine })
  assert.equal(heldIn(shelf.kept), 'clamps')
  store.choosePart({ ...thePart('femur_plate'), params: { thickness: 5 } })
  assert.equal(store.state.draft.holding, 'tabs', 'the same part with other measures')
  store.choosePart(thePart('motor_mount'))
  assert.equal(store.state.draft.holding, 'vise')
  for (const p of [thePart('chassis_plate'), LEG]) {
    store.choosePart(thePart('femur_plate'))
    store.choosePart(p)
    assert.equal(store.state.draft.holding, 'clamps', `${p.id} says nothing of it`)
  }
  assert.equal((await bench({}, shelf.kept)).store.state.draft.holding, 'clamps', 'and in the next session')
})

test('how it is held, chosen by hand over what the part brings, is of the person from then on', async () => {
  const { store, shelf, generate } = await bench(heldBy({ femur_plate: 'tabs' }))
  store.set({ machine: store.state.can!.machines[0]!.machine })
  store.choosePart(thePart('femur_plate'))
  store.set({ holding: 'vacuum' })
  assert.deepEqual([store.state.draft.holding, heldIn(shelf.kept)], ['vacuum', 'vacuum'])
  store.choosePart({ ...thePart('femur_plate'), params: { thickness: 5 } })
  assert.equal(store.state.draft.holding, 'vacuum', 'other measures do not undo it')
  store.choosePart(LEG)
  assert.equal(store.state.draft.holding, 'vacuum')
  // Its own plan, held like that, is not of somebody else.
  store.choosePart(thePart('femur_plate'))
  store.set({ holding: 'vacuum' })
  await settle()
  await generate()
  store.choosePart(LEG)
  await store.openPlan(store.state.list!.plans[0]!.id)
  await settle()
  assert.deepEqual([store.state.draft.holding, store.state.borrowed], ['vacuum', false])
})

test('a plan held as its part asks for is not of somebody else; going to another part, the holding of the person comes back', async () => {
  const o = heldBy({ servo_bracket: 'tabs' })
  const { store, shelf, ready, generate } = await bench(o)
  store.set({ holding: 'clamps' })
  await ready()
  await generate()
  assert.equal(store.state.plan?.request.holding, 'tabs')
  store.choosePart(LEG)
  await store.openPlan('servo_bracket')
  await settle()
  assert.deepEqual([store.state.draft.holding, store.state.borrowed], ['tabs', false])
  store.choosePart(LEG)
  assert.equal(store.state.draft.holding, 'clamps')
  // With another machine it is: and one's own, put back, is still held as the part asks for.
  store.set({ machine: { ...store.state.draft.machine!, name: 'My mill' } })
  await store.openPlan('servo_bracket')
  await settle()
  assert.equal(store.state.borrowed, true)
  store.useMine()
  assert.deepEqual([store.state.draft.machine?.name, store.state.draft.holding, heldIn(shelf.kept)], ['My mill', 'tabs', 'clamps'])
  store.choosePart(LEG)
  assert.equal(store.state.draft.holding, 'clamps')
})

/** A round spacer in the vise: the real plan, with no files, for as long as it is asked for in a vise. */
async function spacer(o: BridgeOptions = {}) {
  const b = await bench({ picks: 'spacer.step', ...o })
  const real = realSpacer()
  const keep = b.server.plans.set.bind(b.server.plans)
  b.server.plans.set = (id, made) => keep(id, made.plan.request.holding === 'vise' ? real : made)
  await b.store.importFile()
  await settle()
  const { material, machine, tools } = real.plan.request
  b.store.set({ material, machine, tools })
  await b.generate()
  b.clock.t += 1000
  return { ...b, real }
}

test('a round part in the vise: cut from a sheet, it is planned with tabs; that is of this part, not how the person holds things', async () => {
  const { s, store, shelf, real } = await spacer()
  assert.deepEqual([store.state.plan!.made_at, outdated(store.state), store.state.borrowed], [real.plan.made_at, false, false])
  const kept = shelf.kept
  await store.cutFromSheet()
  await settle()
  const [vise, tabs] = s.asked.filter((x) => x.do === 'plan')
  assert.deepEqual([vise.holding, tabs], ['vise', { ...vise, holding: 'tabs' }], 'nothing else is asked for')
  assert.deepEqual([store.state.plan!.request.holding, store.state.draft.holding, outdated(store.state), store.state.borrowed], ['tabs', 'tabs', false, false])
  assert.equal(shelf.kept, kept)
  // Nor when something else is put and what is kept is written again; with another part, theirs comes back.
  store.set({ cost: { machine_eur_h: 20 } })
  assert.equal(heldIn(shelf.kept), 'vise')
  store.choosePart(LEG)
  assert.equal(store.state.draft.holding, 'vise')
})

test('cut from a sheet over a plan opened from the list: what the person has is still theirs', async () => {
  const old = await spacer()
  const { store, shelf, clock } = await bench({}, null, 'clean', old.server)
  store.set({ machine: { ...store.state.can!.machines[0]!.machine, name: 'My mill' }, holding: 'clamps' })
  const kept = shelf.kept
  await store.openPlan(store.state.list!.plans[0]!.id)
  await settle()
  clock.t += 1000
  await store.cutFromSheet()
  await settle()
  assert.deepEqual([store.state.plan!.request.holding, store.state.borrowed, shelf.kept], ['tabs', true, kept])
  store.choosePart(LEG)
  assert.deepEqual([store.state.draft.machine?.name, store.state.draft.holding], ['My mill', 'clamps'])
})

test('cut from a sheet right after something ended, or with something running, changes nothing', async () => {
  const { s, store, clock } = await spacer()
  const asked = s.asked.length
  clock.t -= 1000
  await store.cutFromSheet()
  assert.deepEqual([store.state.draft.holding, s.asked.length], ['vise', asked], 'the second click of a double one')
  clock.t += 1000
  s.options.waits = true
  void store.generate()
  await settle()
  await store.cutFromSheet()
  assert.deepEqual([store.state.draft.holding, s.asked.length], ['vise', asked + 1])
})

test('whoever had no machine yet does not get the one of the plan for good, but does keep the one put with it open', async () => {
  const old = await bench()
  await old.ready()
  await old.generate()
  const { store, shelf } = await bench({}, null, 'clean', old.server)
  await store.openPlan('servo_bracket')
  await settle()
  assert.equal(shelf.kept, null)
  store.set({ machine: { ...store.state.draft.machine!, name: 'My first one' } })
  assert.equal((JSON.parse(shelf.kept!) as { machine: { name: string } }).machine.name, 'My first one')
  assert.ok(!('tools' in (JSON.parse(shelf.kept!) as object)))
  store.choosePart(LEG)
  assert.deepEqual([store.state.draft.machine?.name, store.state.draft.tools.length], ['My first one', 5])
})

test('a plan set aside is opened by the name of its folder, and its files are those', async () => {
  const { s, server, store, ready, generate } = await bench()
  await ready()
  await generate()
  server.plans.set('servo_bracket_1', server.plans.get('servo_bracket'))
  await store.readList()
  assert.deepEqual(store.state.list!.plans.map((p) => [p.id, p.aside]), [['servo_bracket', null], ['servo_bracket_1', 'servo_bracket']])
  await store.openPlan('servo_bracket_1')
  await settle()
  assert.equal(store.state.plan?.id, 'servo_bracket_1')
  assert.ok((await store.file('part.stl')).length > 0)
  await store.showFiles(true)
  assert.equal((s.shown.at(-1) as { id: string }).id, 'servo_bracket_1')
  server.plans.set('none', server.plans.get('servo_bracket'))
  await store.openPlan('none')
  assert.match(store.state.planTrouble!, /\(id\)/)
})
