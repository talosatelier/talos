// The 3D viewer of «Electronics», whole and without a browser (webgl-double.ts): that no design that the page accepts leaves it empty, what it says
// that it has not drawn, what a click gives, and that it gives back what it takes. What is seen is looked at in a browser.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as THREE from 'three'
import { card, held, host, motion, nextFrame, observers } from '../webgl-double.ts'
import { WiringViewer, type Body, type Layers } from '../../src/electronics/three/viewer.ts'
import { colourOf } from '../../src/electronics/three/colours.ts'
import { readOpened } from '../../src/electronics/read.ts'
import { index } from '../../src/electronics/related.ts'
import type { Remark } from '../../src/electronics/three/remarks.ts'
import { drawAll, undrawnNotes, withRest } from '../../src/electronics/undrawn.ts'
import type { Component, Connector, Net, Opened, Part, Vec3, Wire } from '../../src/electronics/types.ts'

const library = (id: string): Part => JSON.parse(readFileSync(new URL(`../../../workers/talos_trabajadores/electronics/library/${id}.json`, import.meta.url), 'utf8')) as Part
const text = { en: 'x', es: 'x' }
const EVERY: Layers = { functions: null, voltages: null, mechanics: true }
const box: Part['shapes'][number] = { kind: 'box', at: [0, 0, 0], size_mm: [10, 10, 4], radius_mm: 0, colour: '#222222', metal: false }
const jst: Connector = { id: 'J1', family: 'JST-PH', ways: 3, rows: 1, at: [0, 0, 2], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 2 }
const part = (id: string, o: Partial<Part> = {}): Part => {
  const connectors = o.connectors ?? [jst]
  const pins = connectors.flatMap((k) => Array.from({ length: k.ways }, (_, i) => ({ ...library('moteus-c1').pins[0]!, id: `${k.id}.${i + 1}`, function: 'can' as const })))
  return { ...library('moteus-c1'), id, name: `The ${id}`, board: null, shapes: [box], connectors, pins, banks: [], devices: [], links: [], own_switches: [], shared_limits: [], ...o }
}
const component = (id: string, of: string, z = 0): Component => ({ id, part: of, label: { en: `Board ${id}`, es: `Placa ${id}` }, position_mm: [0, 0, z], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], body: null, settings: {} })
const wire = (id: string, o: Partial<Wire> = {}): Wire => ({ id, net: 'n', from: 'a:J1.1', to: 'b:J1.1', cable: null, awg: 26, colour: null, d_mm: 1, path_mm: [[0, 0, 2], [0, 0, 100]], ...o })
const net = (id: string, o: Partial<Net> = {}): Net => ({ id, name: id, function: 'can', voltage_v: null, pins: [], ...o })
/** All that is opened here goes first through the reader of the page: what it does not accept proves nothing. */
const opened = (parts: Part[], components: Component[], wires: Wire[] = [], nets = [net('n')], twisted = false): Opened => readOpened(JSON.parse(JSON.stringify({
  format: 'talos-electronics-opened/1', design: { format: 'talos-electronics/1', id: 'd', name: text, description: text, built: false, assembly: null, components, nets, cables: [{ id: 'c', name: { en: 'CAN pair', es: 'Par CAN' }, function: 'can', twisted }], wires },
  parts: Object.fromEntries(parts.map((p) => [p.id, p])), check: { format: 'talos-electronics-check/1', rules: 1, findings: [], checked: [], not_checked: [], wires: {} }, mechanics: [], models: {},
})))
const two = [component('a', 'one'), component('b', 'one', 100)]
const none = (): Promise<ArrayBuffer> => Promise.reject(new Error('no file'))

/** What is looked at from inside: the viewer has no door for the tests to it. */
interface Inside {
  behind: THREE.Object3D; camera: THREE.PerspectiveCamera; controls: { target: THREE.Vector3 }; renderer: THREE.WebGLRenderer; numbers: THREE.Scene; scene: THREE.Scene
  shared: { table: { value: THREE.DataTexture } }; drawn: Map<string, { number: number; apart: THREE.Vector3 }>; bodies: Map<string, THREE.Vector3>
}
const inside = (v: WiringViewer): Inside => v as unknown as Inside
async function show(o: Opened, run: (v: WiringViewer, r: Awaited<ReturnType<WiringViewer['open']>>) => void | Promise<void>): Promise<void> {
  const v = new WiringViewer(host())
  try {
    const r = await v.open(o, none)
    nextFrame()
    await run(v, r)
  } finally {
    v.destroy()
    card.pixels = null
    motion.reduced = true
  }
}
/** The card answers that the thing with that number is what is under the pointer. */
const under = (n: number): void => { card.pixels = (px) => { for (let i = 0; i < px.length; i += 4) px.set([n >> 16, (n >> 8) & 255, n & 255, 255], i) } }
const looksAt = (v: WiringViewer): THREE.Vector3 => inside(v).controls.target
const finite = (v: WiringViewer): boolean => [...inside(v).camera.position.toArray(), ...looksAt(v).toArray()].every(Number.isFinite)

test('a light without a value, and a wire of a twisted cable that is not traced, are drawn with all the rest', async () => {
  const led = part('one', { board: { ...library('moteus-c1').board!, placed: [{ ref: 'D1', package: 'LED0603', value: '', at: [0, 0], rotation: 0, side: 'top', size_mm: [1.6, 0.8, 0.6] }] } })
  await show(opened([led], two, [wire('w1', { cable: 'c' }), wire('w2', { cable: 'c', path_mm: [[0, 0, 0], [0, 0, 0]] }), wire('w3')], undefined, true), (v, r) => {
    assert.deepEqual([v.state().components, v.state().wires, finite(v)], [2, 3, true])
    assert.ok(v.state().triangles.cables > 200)
    assert.deepEqual(r, { failed: [], said: [{ why: 'untraced', kind: 'wire', id: 'w2' }], approximate: true })
  })
})

test('with nothing drawn but wires the camera looks at them, and with nothing at all it stays where it was', async () => {
  const bare = part('one', { shapes: [] })
  await show(opened([bare], two, [wire('w')]), (v, r) => {
    assert.ok(looksAt(v).distanceTo(new THREE.Vector3(0, 0, 51)) < 10, `${looksAt(v).toArray()}`)
    for (const view of ['front', 'side', 'top', 'iso'] as const) { v.view(view); assert.ok(finite(v), view) }
    assert.deepEqual(r.said, ['a', 'b'].map((id) => ({ why: 'unshaped', kind: 'component', id })))
    v.fit({ kind: 'component', id: 'a' })
    assert.ok(finite(v) && inside(v).camera.position.distanceTo(looksAt(v)) > 4.99)
  })
  for (const o of [opened([bare], two), opened([], [])]) await show(o, (v) => { v.view('top'); v.fit(); assert.ok(finite(v)) })
  // All in one point: from no distance there is nowhere to look.
  await show(opened([part('one', { shapes: [{ ...box, size_mm: [0, 0, 0] }], connectors: [] })], [component('a', 'one')]), (v) => { v.view('side'); v.fit({ kind: 'component', id: 'a' }); assert.ok(finite(v)) })
})

test('what cannot be drawn is left out and named, and the rest is seen', async () => {
  const o = opened([part('one'), part('two')], [component('a', 'one'), component('b', 'one', 100), component('t', 'two', 50)], [wire('w')])
  Object.defineProperty(o.parts.two, 'shapes', { get: () => { throw new Error('no') } })
  await show(o, async (v, r) => {
    assert.deepEqual(r.said, [{ why: 'failed', kind: 'component', id: 't' }])
    assert.deepEqual([v.state().components, v.state().wires, finite(v)], [2, 1, true])
    const mesh = { posiciones: Float32Array.from([0, 0, 0, 10, 0, 0, 0, 10, 0]) } as Body['mesh']
    assert.deepEqual(await v.mechanics([{ id: 'leg', mesh }, { id: 'broken', mesh: null as unknown as Body['mesh'] }, { id: 'foot', mesh }]), [{ why: 'failed', kind: 'body', id: 'broken' }])
    assert.equal(v.state().triangles.mechanics, 2)
  })
})

test('the page says it by its name, a line for each reason, and counts what does not fit', () => {
  const strange = part('two', { connectors: [{ ...jst, family: 'Molex-PicoBlade', at: [40, 0, 0] }] })
  const x = index(opened([part('one'), strange], [component('a', 'one'), component('t', 'two', 50), component('u', 'two', 70)], ['w1', 'w2', 'w3', 'w4', 'w5'].map((id) => wire(id, { to: 't:J1.1' }))))
  const notes = undrawnNotes(x, [
    ...['w1', 'w2', 'w3', 'w4', 'w5'].map((id) => ({ why: 'untraced', kind: 'wire', id }) as const), { why: 'untwisted', kind: 'cable', id: 'c' }, { why: 'failed', kind: 'component', id: 'a' }, { why: 'failed', kind: 'body', id: 'torso' },
    { why: 'unshaped', kind: 'connector', id: 't:J1' }, { why: 'unshaped', kind: 'connector', id: 'u:J1' },
  ])
  assert.deepEqual(notes.map((n) => [n.why, n.alert, n.text]), [
    ['failed', true, 'No se han podido dibujar: Placa a, torso. El resto sí se ve.'],
    ['untraced', false, '5 hilos están sin trazar y no se ven: Placa a · J1.1 V+ a Placa t · J1.1 V+ (w1), Placa a · J1.1 V+ a Placa t · J1.1 V+ (w2), Placa a · J1.1 V+ a Placa t · J1.1 V+ (w3), y 2 más.'],
    ['unshaped', false, 'Sin forma en los datos, y por eso no se ven: Placa t · J1, Placa u · J1.'],
    ['untwisted', false, 'Dibujado sin trenzar, porque pide demasiados puntos o porque sus hilos no van todos de una misma pieza a otra: Par CAN.'],
  ])
  assert.deepEqual(undrawnNotes(x, []), [])
})

test('things with the same name are counted one by one, and the rest is seen only if something is', () => {
  const named = (names: string[]): ReturnType<typeof index> => index(opened([part('one')], names.map((n, i) => ({ ...component(`c${i}`, 'one', i * 20), label: { en: n, es: n } }))))
  const failed = (n: number): Remark[] => Array.from({ length: n }, (_, i) => ({ why: 'failed', kind: 'component', id: `c${i}` }))
  const say = (names: string[], n: number, any?: boolean): string[] => undrawnNotes(named(names), failed(n), any).map((x) => x.text)
  const servos = Array.from({ length: 50 }, () => 'Servo')
  assert.deepEqual(say(servos, 50, false), ['No se han podido dibujar: 50 × Servo.'])
  assert.deepEqual(say(servos, 49), ['No se han podido dibujar: 49 × Servo. El resto sí se ve.'])
  assert.deepEqual(say(servos, 1), ['No se ha podido dibujar: Servo. El resto sí se ve.'])
  assert.deepEqual(say(['A', 'A', 'B', 'C', 'D', 'D', 'D'], 7), ['No se han podido dibujar: 2 × A, B, C, y 3 más. El resto sí se ve.'])
  assert.equal(withRest('No se ha podido leer: x.stl.', false), 'No se ha podido leer: x.stl.')
  assert.equal(withRest('No se ha podido leer: x.stl.', true), 'No se ha podido leer: x.stl. El resto sí se ve.')
})

test('every reason why something is not drawn as it is has its line on the page', () => {
  const each: Record<Remark['why'], RegExp> = {
    failed: /^No se ha podido dibujar: /, unkeyed: /^Polaridad sin marcar en .*no dice cuál/, unpaired: /^Polaridad sin marcar en .*no son dos vías en fila/, untraced: /sin trazar/,
    unshaped: /^Sin forma en los datos/, untwisted: /^Dibujado sin trenzar/, thinned: /^Dibujado con menos puntos/,
  }
  const x = index(opened([part('one')], two, [wire('w')]))
  for (const [why, how] of Object.entries(each) as [Remark['why'], RegExp][]) {
    const [note, ...more] = undrawnNotes(x, [{ why, kind: 'connector', id: 'a:J1' }])
    assert.ok(note && more.length === 0, why)
    assert.match(note.text, how)
    assert.ok(note.text.includes('Placa a · J1') && !note.text.includes('electronics.wiring'), note.text)
  }
})

test('what the page is told is what came of the drawing and of the mechanics together, or nothing if nobody waits for it any more', async () => {
  const o = opened([part('one')], two, [wire('w', { path_mm: [[0, 0, 0], [0, 0, 0]] }), wire('v')])
  o.mechanics = [{ id: 'theirs', name: text, file: 'theirs.stl' }] as Opened['mechanics']
  const bodies = [{ id: 'broken', mesh: null as unknown as Body['mesh'] }]
  const v = new WiringViewer(host())
  try {
    assert.deepEqual(await drawAll(v, o, bodies, none, () => true), {
      failed: [], said: [{ why: 'untraced', kind: 'wire', id: 'w' }, { why: 'failed', kind: 'body', id: 'broken' }], approximate: true, any: true,
    }, 'with the assembly that is open, that of the preview is not looked for')
    assert.deepEqual(await drawAll(v, o, null, none, () => true), { failed: ['theirs.stl'], said: [{ why: 'untraced', kind: 'wire', id: 'w' }], approximate: true, any: true })
    let asked = 0
    assert.equal(await drawAll(v, o, bodies, none, () => asked++ > 0), null, 'after the drawing')
    asked = 0
    assert.equal(await drawAll(v, o, bodies, none, () => asked++ === 0), null, 'after the mechanics')
    // Nothing at all could be drawn: there is no rest to be seen.
    const bad = opened([part('two')], [component('t', 'two')])
    Object.defineProperty(bad.parts.two, 'shapes', { get: () => { throw new Error('no') } })
    assert.deepEqual(await drawAll(v, bad, null, none, () => true), { failed: [], said: [{ why: 'failed', kind: 'component', id: 't' }], approximate: false, any: false })
  } finally { v.destroy() }
})

test('what nobody has drawn, or has no poles, is said of each component that has it, by its name, though all of them are of one part', async () => {
  const board = { ...library('moteus-c1').board!, placed: [] }
  const odd = part('one', { board, shapes: [], connectors: [{ ...jst, family: 'Molex-PicoBlade' }, { ...jst, id: 'J2', family: 'XT30', ways: 2, pitch_mm: 5 }] })
  await show(opened([odd], two), (_, r) => {
    assert.deepEqual(r.said, ['a', 'b'].flatMap((id) => [{ why: 'unshaped', kind: 'connector', id: `${id}:J1` }, { why: 'unkeyed', kind: 'connector', id: `${id}:J2` }]))
  })
  const servos = [1, 2, 3, 4, 5].map((n) => ({ ...component(`s${n}`, 'bare', n * 20), label: { en: `Servo ${n}`, es: `Servo ${n}` } }))
  const o = opened([part('bare', { shapes: [], connectors: [] })], servos)
  await show(o, (_, r) => { assert.deepEqual(undrawnNotes(index(o), r.said).map((n) => n.text), ['Sin forma en los datos, y por eso no se ven: Servo 1, Servo 2, Servo 3, y 2 más.']) })
  // Its plug is drawn, though nothing is of the part itself: that its poles are not marked is said too.
  const lone = opened([part('one', { shapes: [], connectors: [{ ...jst, family: 'XT60', ways: 2, pitch_mm: 7.2 }] })], [component('a', 'one')], [wire('w', { to: 'a:J1.2' })])
  await show(lone, (_, r) => { assert.deepEqual(r.said, [{ why: 'unshaped', kind: 'component', id: 'a' }, { why: 'unkeyed', kind: 'connector', id: 'a:J1' }]) })
  // Two parts of one's own that have the same name, with the same connector.
  const esc = ['e1', 'e2'].map((id) => part(id, { name: 'ESC', connectors: [{ ...jst, family: 'XT60', ways: 2, pitch_mm: 7.2 }] }))
  const both = opened(esc, [component('a', 'e1'), component('b', 'e2', 90)], [wire('w')])
  await show(both, (_, r) => { assert.match(undrawnNotes(index(both), r.said).map((n) => n.text).join(), /^Polaridad sin marcar en Placa a · J1, Placa b · J1: sus piezas no dicen/) })
})

test('a click on a plug gives the way of it that is touched, and one on a ring gives its pin', async () => {
  const o = opened([part('one')], two, [wire('w1'), wire('w3', { from: 'a:J1.3', to: 'b:J1.3', path_mm: [[2, 0, 2], [2, 0, 100]] })])
  await show(o, (v) => {
    v.view('top') // from the side its wires come out of: from another one, what is before a contact is the housing of the one beside it
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    under(2 + 2 + 1) // two components, two wires, and the first plug
    for (const way of [1, 2, 3]) {
      const p = v.whereIs(`a:J1.${way}`)!
      assert.deepEqual(v.at(p.x + 2, p.y), { kind: 'pin', id: `a:J1.${way}` })
    }
    // From far away its ways cannot be told apart: it is its board.
    v.fit()
    inside(v).camera.position.sub(looksAt(v)).multiplyScalar(20).add(looksAt(v))
    const far = v.whereIs('a:J1.1')!
    assert.deepEqual(v.at(far.x, far.y), { kind: 'component', id: 'a' })
    // A ring is seen over everything, also over the wire that is before it.
    const pins = new Set(['a:J1.2'])
    v.select({ kind: 'pin', id: 'a:J1.2' }, { components: new Set(['a']), pins, nets: new Set(), wires: new Set() })
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    under(3)
    const ring = v.whereIs('a:J1.2')!
    assert.deepEqual(v.at(ring.x + 5, ring.y), { kind: 'pin', id: 'a:J1.2' })
    assert.deepEqual(v.at(ring.x + 12, ring.y), { kind: 'wire', id: 'w1' })
  })
})

test('each number is of its own thing: the components, the wires and the plugs, in their order', async () => {
  await show(opened([part('one')], two, [wire('w1'), wire('w2')]), (v) => {
    const got = [1, 2, 3, 4, 0].map((n) => { under(n); const s = v.at(30, 30); return s && `${s.kind} ${s.id}` })
    assert.deepEqual(got, ['component a', 'component b', 'wire w1', 'wire w2', null])
    assert.deepEqual([...inside(v).drawn].map(([id, d]) => [id, d.number]), [['a', 1], ['b', 2]])
  })
})

test('the pointer moves over a scene that is still without it being drawn again', async () => {
  const el = host()
  const v = new WiringViewer(el)
  await v.open(opened([part('one')], two, [wire('w')]), none)
  nextFrame()
  const { renderer, numbers } = inside(v)
  let counted = 0
  const render = renderer.render.bind(renderer)
  renderer.render = (scene, camera) => { if (scene === numbers) counted++; render(scene, camera) }
  const canvas = v.canvas as unknown as { fire(name: string, e: object): void }
  const move = (n: number): void => { for (let i = 0; i < n; i++) { canvas.fire('pointermove', { buttons: 0, clientX: 100 + i, clientY: 100 }); canvas.fire('pointermove', { buttons: 0, clientX: 101 + i, clientY: 100 }); nextFrame() } }
  const [reads, frames] = [card.reads, v.frames]
  move(20)
  assert.deepEqual([counted, card.reads - reads, v.frames - frames], [1, 20, 0])
  for (const change of [() => v.view('top'), () => v.layers({ ...EVERY, functions: new Set() }), () => v.explode(0.5)]) {
    const had = counted
    change()
    move(5)
    assert.equal(counted, had + 1)
  }
  // At the very edge of the canvas what is under it is read too.
  under(1)
  assert.deepEqual(v.at(0, 0), { kind: 'component', id: 'a' })
  assert.deepEqual(v.at(1199, 799), { kind: 'component', id: 'a' })
  card.pixels = null
  v.destroy()
})

test('what is under the pointer is told, and that it is not there any more, also if the design is opened again or the pointer leaves', async () => {
  const o = opened([part('one')], two)
  await show(o, async (v) => {
    const said: (string | null)[] = []
    v.onHover = (s) => { said.push(s && s.id) }
    const canvas = v.canvas as unknown as { fire(name: string, e?: object): void }
    under(1)
    canvas.fire('pointermove', { buttons: 0, clientX: 100, clientY: 100 }); nextFrame()
    await v.open(o, none)
    assert.deepEqual(said, ['a', null])
    canvas.fire('pointermove', { buttons: 0, clientX: 100, clientY: 100 }); canvas.fire('pointerleave'); nextFrame()
    assert.deepEqual(said, ['a', null], 'a pointer that has left is over nothing')
  })
})

test('what is read under the pointer is what is drawn now: after opening again, while its mechanics arrive, and when the card comes back', async () => {
  const o = opened([part('one')], two)
  await show(o, async (v) => {
    const { renderer, numbers } = inside(v)
    let counted = 0
    const render = renderer.render.bind(renderer)
    renderer.render = (scene, camera) => { if (scene === numbers) counted++; render(scene, camera) }
    const reads = (): number => { const had = counted; v.at(100, 100); v.at(101, 100); return counted - had }
    reads()
    assert.equal(reads(), 0, 'nothing has changed')
    ;(inside(v).controls as unknown as THREE.EventDispatcher<{ start: object }>).dispatchEvent({ type: 'start' }) // the camera is of whoever moves it: it stays where it is
    const again = opened([part('one')], two)
    again.mechanics = [{ id: 'm', name: text, file: 'm.stl' }] as Opened['mechanics']
    let arrive = (): void => {}
    const late = v.open(again, () => new Promise((_, no) => { arrive = () => no(new Error('late')) }))
    await new Promise((done) => setTimeout(done, 5))
    assert.equal(reads(), 1, 'opened again, with its mechanics on their way')
    arrive()
    await late
    reads()
    assert.equal(reads(), 0)
    ;(v.canvas as unknown as { fire(name: string): void }).fire('webglcontextrestored')
    assert.equal(reads(), 1, 'the card has come back with nothing in it')
  })
})

test('it says when the graphics card lets go of the 3D, and when it is back; closing it says nothing', async () => {
  const said: boolean[] = []
  let kept = 0
  let canvas: { fire(name: string, e?: object): void } | null = null
  await show(opened([part('one')], two), async (v) => {
    v.onLost = (lost) => { said.push(lost) }
    canvas = v.canvas as unknown as { fire(name: string, e?: object): void }
    canvas.fire('webglcontextlost', { preventDefault: () => { kept++ } })
    assert.deepEqual(said, [true])
    assert.ok(kept > 0, 'without that, the browser never gives it back')
    canvas.fire('webglcontextrestored')
    assert.deepEqual(said, [true, false])
  })
  canvas!.fire('webglcontextlost')
  assert.deepEqual(said, [true, false])
})

test('a wire is framed where it is when all is taken apart', async () => {
  const mesh = { posiciones: Float32Array.from([0, 0, 0, 10, 0, 0, 0, 10, 0]) } as Body['mesh']
  const o = opened([part('one')], [component('a', 'one'), { ...component('b', 'one', 100), body: 'high' }], [wire('w')])
  await show(o, async (v) => {
    await v.mechanics([{ id: 'low', mesh, placement: null }, { id: 'high', mesh: { posiciones: mesh.posiciones.map((p, i) => p + (i % 3 === 0 ? 400 : 0)) } as Body['mesh'], placement: null }])
    v.explode(1)
    const { drawn } = inside(v)
    const middle = (['a', 'b'] as const).reduce((m, id) => m.add(new THREE.Vector3(0, 0, id === 'a' ? 2 : 100).add(drawn.get(id)!.apart)), new THREE.Vector3()).divideScalar(2)
    assert.ok(middle.distanceTo(new THREE.Vector3(0, 0, 51)) > 30, `it is not where it was: ${middle.toArray()}`)
    for (const what of [{ kind: 'wire', id: 'w' }, { kind: 'net', id: 'n' }] as const) {
      v.fit(what)
      assert.ok(looksAt(v).distanceTo(middle) < 1, `${what.kind}: ${looksAt(v).toArray()} and not ${middle.toArray()}`)
    }
  })
})

test('a wire is framed with the two things it joins, with its own middle in the middle', async () => {
  // A hand of wire between two things that are bigger than it is: framed alone, one of them was all that was seen.
  const big = part('big', { shapes: [{ ...box, size_mm: [80, 80, 40] }] })
  const o = opened([big], [component('a', 'big'), component('b', 'big', 60)], [wire('w', { path_mm: [[0, 0, 2], [0, 0, 62]] })])
  await show(o, (v) => {
    v.fit({ kind: 'wire', id: 'w' })
    assert.ok(looksAt(v).distanceTo(new THREE.Vector3(0, 0, 32)) < 1, `${looksAt(v).toArray()}`)
    const { camera } = inside(v)
    camera.updateMatrixWorld()
    const cone = new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(new THREE.PerspectiveCamera(camera.fov, camera.aspect, 1, 1e5).projectionMatrix, camera.matrixWorldInverse))
    for (const z of [0, 60]) for (const x of [-40, 40]) for (const y of [-40, 40]) assert.ok(cone.containsPoint(new THREE.Vector3(x, y, z)), `${[x, y, z]}`)
  })
})

test('what is chosen by its wire or its line is seen through what is before it, and only that', async () => {
  const wires = [wire('w'), wire('v', { net: 'p' }), wire('u', { net: 'p', from: 'a:J1.2', to: 'b:J1.2' })]
  const nets = [net('n'), net('p', { function: 'power', voltage_v: 5 })]
  await show(opened([part('one')], two, wires, nets), (v) => {
    const through = (): string => {
      const { data } = inside(v).shared.table.value.image as unknown as { data: Float32Array }
      const its = wires.filter((_, i) => data[i * 4 + 3] === 1).map((w) => w.id).join()
      // With nothing to be seen through, it is not drawn a second time.
      assert.equal(inside(v).behind.visible, its !== '')
      return its
    }
    const only = (...ids: string[]) => ({ components: new Set(['a', 'b']), pins: new Set<string>(), nets: new Set<string>(), wires: new Set(ids) })
    assert.equal(through(), '')
    v.select({ kind: 'wire', id: 'w' }, only('w'))
    assert.equal(through(), 'w')
    v.select({ kind: 'net', id: 'p' }, only('v', 'u'))
    assert.equal(through(), 'v,u')
    // A board lights up all its wires: they would be a tangle over it.
    v.select({ kind: 'component', id: 'a' }, only('w', 'v', 'u'))
    assert.equal(through(), '')
    v.select({ kind: 'wire', id: 'v' }, only('v'))
    v.layers({ ...EVERY, functions: new Set(['can'] as const) })
    assert.equal(through(), '', 'its layer is hidden')
    v.layers(EVERY)
    v.select(null)
    assert.equal(through(), '')
  })
})

test('the light runs only if there is a bus in sight, and at rest nothing is drawn', async () => {
  const drawnIn = (v: WiringViewer, n: number): number => { const had = v.frames; for (let i = 0; i < n; i++) nextFrame(); return v.frames - had }
  const nets = [net('n'), net('p', { function: 'power', voltage_v: 5 })]
  const wires = [wire('w'), wire('v', { net: 'p' })]
  await show(opened([part('one')], two, wires, nets), (v) => {
    motion.reduced = false
    v.flow(true)
    assert.equal(drawnIn(v, 30), 30)
    v.layers({ ...EVERY, functions: new Set(['power'] as const) })
    assert.ok(drawnIn(v, 30) <= 1, 'the bus is hidden')
    v.layers(EVERY)
    v.select({ kind: 'wire', id: 'v' })
    assert.ok(drawnIn(v, 30) <= 1, 'the bus is dimmed')
    v.flow(false)
    v.select(null)
    assert.ok(drawnIn(v, 30) <= 1)
    assert.equal(drawnIn(v, 30), 0)
  })
  await show(opened([part('one')], two, [wire('w', { path_mm: [[0, 0, 0], [0, 0, 0]] })]), (v) => { motion.reduced = false; v.flow(true); assert.ok(drawnIn(v, 30) <= 1, 'its only wire is not traced') })
})

test('each wire has its own colour, or that of what it does, and only what goes with what is chosen is lit', async () => {
  const nets = [net('n'), net('p', { function: 'power', voltage_v: 5 }), net('g', { function: 'ground' })]
  const wires = [wire('w', { colour: '#12ab34' }), wire('v', { net: 'p' }), wire('u', { net: 'g', from: 'a:J1.2', to: 'b:J1.2' })]
  await show(opened([part('one')], [...two, component('c', 'one', 200)], wires, nets), (v) => {
    const table = (): { colour: string; lit: number; seen: number }[] => {
      const { data, width } = inside(v).shared.table.value.image as unknown as { data: Float32Array; width: number }
      return wires.map((_, i) => ({ colour: `#${new THREE.Color(data[i * 4]!, data[i * 4 + 1]!, data[i * 4 + 2]!).getHexString()}`, lit: data[(width + i) * 4]!, seen: data[(width + i) * 4 + 1]! }))
    }
    assert.deepEqual(table().map((w) => w.colour), ['#12ab34', colourOf('power'), colourOf('ground')])
    v.layers({ ...EVERY, colours: 'function', voltages: new Set([5, null]), functions: new Set(['can', 'power'] as const) })
    assert.deepEqual(table(), [{ colour: colourOf('can'), lit: 1, seen: 1 }, { colour: colourOf('power'), lit: 1, seen: 1 }, { colour: colourOf('ground'), lit: 1, seen: 0 }])
    v.layers(EVERY)
    v.select({ kind: 'wire', id: 'v' }, { components: new Set(['a', 'b']), pins: new Set(['a:J1.1']), nets: new Set(), wires: new Set(['v']) })
    assert.deepEqual(table().map((w) => w.lit), [0, 1, 0])
    assert.deepEqual(v.state().lit, { components: 2, wires: 1, pins: 1 })
    v.select(null)
    assert.deepEqual(v.state().lit, { components: 3, wires: 3, pins: 0 })
  })
})

test('of two designs that are opened at once the last one stays, and what the one before had is given back', async () => {
  await show(opened([part('one')], two, [wire('w')]), async (v) => {
    const paints = new Set<THREE.Material>()
    for (const s of [inside(v).scene, inside(v).numbers]) s.traverse((x) => { if (x instanceof THREE.Mesh && x.parent?.type === 'Group') paints.add(x.material as THREE.Material) })
    let back = 0
    // Those of the room are not of the design: they stay.
    const its = [...paints].filter((m) => m instanceof THREE.MeshStandardMaterial || (m instanceof THREE.ShaderMaterial && 'uId' in m.uniforms))
    assert.ok(its.length >= 4, `${its.length}`)
    for (const m of its) m.addEventListener('dispose', () => { back++ })
    const slow = opened([{ ...part('slow'), model: 'models/slow.glb' }], [component('s', 'slow')])
    slow.models = { slow: 'slow.glb' }
    let arrive = (): void => {}
    const late = v.open(slow, () => new Promise((_, no) => { arrive = () => no(new Error('late')) }))
    await v.open({ ...opened([part('one')], [component('z', 'one')]) }, none)
    arrive()
    await late
    nextFrame()
    assert.deepEqual([...inside(v).drawn.keys()], ['z'])
    assert.equal(back, its.length)
  })
})

test('a change of theme, or of size, takes nothing from the card that it does not give back', async () => {
  await show(opened([part('one')], two, [wire('w')]), (v) => {
    const theme = observers.find((o) => o.kind === 'theme')!
    assert.deepEqual(theme.options, { attributes: true, attributeFilter: ['data-tema', 'data-acento'] })
    theme.run(); nextFrame()
    const had = { ...held }
    for (let i = 0; i < 10; i++) { theme.run(); nextFrame() }
    assert.deepEqual(held, had)
    // The canvas is wiped when it changes its size: it is drawn at once, and not in the next frame. If it has not changed, it is left alone.
    const size = observers.find((o) => o.kind === 'size')!
    const frames = v.frames
    size.run()
    assert.equal(v.frames, frames)
    ;(v as unknown as { host: { clientWidth: number } }).host.clientWidth = 900
    size.run()
    assert.equal(v.frames, frames + 1)
  })
  assert.deepEqual(Object.values(held).filter((n) => n !== 0), [])
  assert.equal(observers.length, 0)
})
