// What the 3D of «Electronics» says is under the pointer. Who solders goes by it: another way of a plug is another pole, and that burns parts. So
// the way is that of the piece that is touched, or it is not said. Each point is compared here with what is seen in it: the card is played by
// rays against what is drawn, and where each contact is comes from the words of the contract (contracts/electronics/README.md), not from the drawing.

import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import test from 'node:test'
import * as THREE from 'three'
import { card, host, nextFrame } from '../webgl-double.ts'
import { WiringViewer, type View } from '../../src/electronics/three/viewer.ts'
import { pointedName } from '../../src/electronics/names.ts'
import { readOpened } from '../../src/electronics/read.ts'
import { index } from '../../src/electronics/related.ts'
import type { CablesDrawn } from '../../src/electronics/three/cables.ts'
import { firstMet } from '../../src/electronics/three/under.ts'
import type { Component, Connector, Opened, Part, Vec3, Wire } from '../../src/electronics/types.ts'

const LIBRARY = new URL('../../../workers/talos_trabajadores/electronics/library/', import.meta.url)
const PARTS = readdirSync(LIBRARY).filter((f) => f.endsWith('.json')).map((f) => JSON.parse(readFileSync(new URL(f, LIBRARY), 'utf8')) as Part)
const partOf = (id: string): Part => PARTS.find((p) => p.id === id)!
const VIEWS: View[] = ['iso', 'front', 'side', 'top']
const text = { en: 'x', es: 'x' }
const FAR = 'far'

/** Where the contact of a way is, as the contract says it: `at + along · …`, and with two rows, the odd ones to the side of −(out × along). */
function contact(k: Connector, way: number): THREE.Vector3 {
  const [at, out, along] = [k.at, k.out, k.along].map((v) => new THREE.Vector3(...v)) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]
  if (k.rows === 1) return at.addScaledVector(along, (way - (k.ways + 1) / 2) * k.pitch_mm)
  const column = Math.floor((way - 1) / 2) - (k.ways / 2 - 1) / 2
  return at.addScaledVector(along, column * k.pitch_mm).addScaledVector(out.cross(along), (way % 2 ? -0.5 : 0.5) * k.pitch_mm)
}
/** The way whose contact is the nearest to a point of the part, looked at along its plug. */
function nearestTo(k: Connector, p: THREE.Vector3): number {
  const [out, along] = [new THREE.Vector3(...k.out), new THREE.Vector3(...k.along)]
  const across = out.clone().cross(along)
  const off = Array.from({ length: k.ways }, (_, i) => { const d = p.clone().sub(contact(k, i + 1)); return Math.hypot(d.dot(along), k.rows === 2 ? d.dot(across) : 0) })
  return off.indexOf(Math.min(...off)) + 1
}

/** A part alone, with a wire straight out of each of those ways, to something far away. */
function wired(part: Part, k: Connector, ways: readonly number[]): Opened {
  const end: Connector = { id: 'P', family: 'leads', ways: Math.max(2, ways.length), rows: 1, at: [0, 0, 0], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 3 }
  const far: Part = { ...partOf('can-terminator-ph3'), id: FAR, shapes: [{ kind: 'box', at: [0, 0, -4], size_mm: [4, 4, 4], radius_mm: 0, colour: '#222222', metal: false }], connectors: [end], links: [], pins: Array.from({ length: end.ways }, (_, i) => ({ ...partOf('can-terminator-ph3').pins[0]!, id: `P.${i + 1}` })), banks: [{ name: text, left: Array.from({ length: end.ways }, (_, i) => `P.${i + 1}`), right: [], verified: true }] }
  const component = (id: string, of: string, position_mm: Vec3): Component => ({ id, part: of, label: { en: `Board ${id}`, es: `Placa ${id}` }, position_mm, rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], body: null, settings: {} })
  const to = new THREE.Vector3(...k.at).addScaledVector(new THREE.Vector3(...k.out), 60)
  const wires = ways.map((way, i): Wire => {
    const from = contact(k, way)
    return { id: `w${way}`, net: 'n', from: `a:${k.id}.${way}`, to: `b:P.${i + 1}`, cable: null, awg: 26, colour: null, d_mm: Math.min(1.2, (k.pitch_mm || 2) * 0.6), path_mm: [from.toArray(), from.addScaledVector(new THREE.Vector3(...k.out), 40).toArray(), to.toArray()] }
  })
  return readOpened(JSON.parse(JSON.stringify({
    format: 'talos-electronics-opened/1', design: { format: 'talos-electronics/1', id: 'd', name: text, description: text, built: false, assembly: null, components: [component('a', part.id, [0, 0, 0]), component('b', FAR, to.toArray())], nets: [{ id: 'n', name: 'n', function: 'gpio', voltage_v: null, pins: [] }], cables: [], wires },
    parts: { [part.id]: { ...part, model: null }, [FAR]: far }, check: { format: 'talos-electronics-check/1', rules: 1, findings: [], checked: [], not_checked: [], wires: {} }, mechanics: [], models: {},
  })))
}

interface Inside { camera: THREE.PerspectiveCamera; numbers: THREE.Scene; drawn: Map<string, unknown>; cables: CablesDrawn }
const inside = (v: WiringViewer): Inside => v as unknown as Inside
type Numbered = THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>
const through = (camera: THREE.Camera, x: number, y: number): THREE.Raycaster => { const r = new THREE.Raycaster(); r.setFromCamera(new THREE.Vector2(((x + 0.5) / 1200) * 2 - 1, 1 - ((y + 0.5) / 800) * 2), camera); return r }
/** What the card would have in a point, with the camera and all the rest as they are now: the number of the first thing that is met, and where. */
function sight(v: WiringViewer): (x: number, y: number) => { number: number; at: THREE.Vector3 } | null {
  const { camera, numbers, drawn } = inside(v)
  camera.updateMatrixWorld()
  numbers.updateMatrixWorld(true)
  const meshes: { mesh: Numbered; back: THREE.Matrix4 }[] = []
  numbers.traverse((o) => { if (o instanceof THREE.Mesh) meshes.push({ mesh: o as Numbered, back: o.matrixWorld.clone().invert() }) })
  return (x, y) => {
    const { ray } = through(camera, x, y)
    let best: { number: number; at: THREE.Vector3; far: number } | null = null
    for (const { mesh, back } of meshes) {
      const { position, wire } = mesh.geometry.attributes
      const met = firstMet(position!.array, mesh.geometry.index!.array, ray.clone().applyMatrix4(back))
      if (!met || (best && met.far >= best.far)) continue
      const id = mesh.material.uniforms.uId
      best = { far: met.far, at: met.at.applyMatrix4(mesh.matrixWorld), number: id ? (id.value as number) : drawn.size + 1 + wire!.getX(mesh.geometry.index!.getX(met.triangle * 3)) }
    }
    return best
  }
}
/** Points of the canvas all over its first plug, as big as it is seen. */
function overPlug(v: WiringViewer, n: number): [number, number][] {
  const { camera, cables: { solid, plugs } } = inside(v)
  const box = new THREE.Box2()
  for (let i = plugs[0]!.from * 3; i < plugs[0]!.until * 3; i++) {
    const p = new THREE.Vector3().fromArray(solid.position, solid.index[i]! * 3).project(camera)
    box.expandByPoint(new THREE.Vector2(((p.x + 1) / 2) * 1200, ((1 - p.y) / 2) * 800))
  }
  box.intersect(new THREE.Box2(new THREE.Vector2(5, 5), new THREE.Vector2(1194, 794)))
  const { x: w, y: h } = box.getSize(new THREE.Vector2())
  return Array.from({ length: n * n }, (_, i) => [Math.floor(box.min.x + (((i % n) + 0.5) / n) * w), Math.floor(box.min.y + ((Math.floor(i / n) + 0.5) / n) * h)])
}
/** The card has that number in the point that is asked for, and nothing around it. */
const only = (n: number): void => { card.pixels = (px, w, h) => { px.set([n >> 16, (n >> 8) & 255, n & 255, 255], (((h - 1) / 2) * w + (w - 1) / 2) * 4) } }

async function show(o: Opened, run: (v: WiringViewer) => void): Promise<void> {
  const v = new WiringViewer(host())
  try {
    await v.open(o, () => Promise.reject(new Error('no file')))
    nextFrame()
    run(v)
  } finally {
    v.destroy()
    card.pixels = null
  }
}

/** `given`: how many times each way has been said; `seen`: in how many points it was the one under the pointer. */
interface Tally { right: number; unsaid: number; wrong: string[]; given: Map<number, number>; seen: Map<number, number> }
const tally = (): Tally => ({ right: 0, unsaid: 0, wrong: [], given: new Map(), seen: new Map() })
const one = (m: Map<number, number>, way: number): void => { m.set(way, (m.get(way) ?? 0) + 1) }
/** The ways that are well in sight, and that no point has given. */
const missed = (t: Tally, many = 8): number[] => [...t.seen].filter(([way, n]) => n >= many && !t.given.has(way)).map(([way]) => way)
/** What it says in a point that is of the way `real`. */
function ask(v: WiringViewer, t: Tally, x: number, y: number, k: Connector, real: number, plugged: boolean, where: string): void {
  const said = v.at(x, y)
  one(t.seen, real)
  if (said?.kind !== 'pin') {
    if (plugged) assert.deepEqual(said, { kind: 'component', id: 'a', connector: k.id })
    t.unsaid++
  } else if (said.id === `a:${k.id}.${real}`) {
    t.right++
    one(t.given, real)
  } else if (plugged || said.id.startsWith(`a:${k.id}.`)) t.wrong.push(`${where} ${x},${y}: on ${k.id}.${real}, and it says ${said.id}`)
}
/** Goes over a plug, from each side, with the camera where «frame what is chosen» leaves it. */
function goOver(v: WiringViewer, k: Connector, wires: number): Tally {
  const t = tally()
  for (const view of VIEWS) {
    v.view(view)
    v.fit({ kind: 'pin', id: `a:${k.id}.${Math.ceil(k.ways / 2)}` })
    const seenAt = sight(v)
    for (const [x, y] of overPlug(v, 11)) {
      const seen = seenAt(x, y)
      if (seen?.number !== 2 + wires + 1) continue
      only(seen.number)
      ask(v, t, x, y, k, nearestTo(k, seen.at), true, view)
    }
  }
  return t
}

const USB = /^(usb|micro-usb)/
/** Those that have a plug of their own in the drawing: the tin on a pad and the sleeve in a screw terminal are of their wire. */
const plugsOf = (part: Part): Connector[] => part.connectors.filter((k) => /^(JST|XT|header|usb|micro-usb)/.test(k.family))

test('the first thing that a ray meets is the one that three says', () => {
  const g = new THREE.TorusKnotGeometry(10, 3, 60, 12)
  const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }))
  const camera = new THREE.PerspectiveCamera(30, 1.5, 1, 1000)
  camera.position.set(30, -40, 25)
  camera.lookAt(0, 0, 0)
  camera.updateMatrixWorld()
  let met = 0
  for (let x = 200; x < 1000; x += 23) {
    for (let y = 100; y < 700; y += 23) {
      const three = through(camera, x, y).intersectObject(mesh)[0]
      const ours = firstMet(g.getAttribute('position').array, g.index!.array, through(camera, x, y).ray)
      assert.equal(ours === null, three === undefined, `${x}, ${y}`)
      if (!ours || !three) continue
      assert.ok(ours.at.distanceTo(three.point) < 1e-4 && ours.triangle === three.faceIndex, `${x}, ${y}`)
      // Only among some of its triangles: without the first one, another one behind it.
      const rest = firstMet(g.getAttribute('position').array, g.index!.array, through(camera, x, y).ray, ours.triangle + 1)
      assert.ok(rest === null || (rest.triangle > ours.triangle && rest.far >= ours.far))
      met++
    }
  }
  assert.ok(met > 200)
})

test('a click on a plug gives the way that is touched, or none: every plug of the library, from each side', async () => {
  let plugs = 0
  for (const part of PARTS) {
    for (const k of plugsOf(part)) {
      const say = `${part.id} ${k.id} (${k.family})`
      await show(wired(part, k, Array.from({ length: k.ways }, (_, i) => i + 1)), (v) => {
        const t = goOver(v, k, k.ways)
        assert.deepEqual(t.wrong, [], say)
        if (part.id === 'xl330-m288-t') return // its box hides its plugs: there is nothing of them to point at
        plugs++
        if (USB.test(k.family)) assert.ok(t.right === 0 && t.unsaid > 0, `${say}: where each contact of a USB is, nobody says`)
        else assert.ok(t.right > 2 * t.unsaid && missed(t).length === 0, `${say}: ${t.right} said, ${t.unsaid} not; never ${missed(t)}`)
      })
    }
  }
  assert.ok(plugs >= 30, `${plugs}`)
})

test('of housings that are wider than what there is between two pins, it is the one that is touched', async () => {
  const board = partOf('openrb-150')
  const k: Connector = { id: 'J6', family: 'header-2.0', ways: 4, rows: 1, at: [-10, 10, 8.5], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 2 }
  const part: Part = { ...board, connectors: [k], links: [], shared_limits: [], pins: [1, 2, 3, 4].map((way) => ({ ...board.pins[0]!, id: `J6.${way}` })), banks: [{ name: text, left: [1, 2, 3, 4].map((way) => `J6.${way}`), right: [], verified: true }], devices: [], own_switches: [] }
  await show(wired(part, k, [2]), (v) => {
    v.view('front')
    v.fit({ kind: 'pin', id: 'a:J6.2' })
    only(2 + 1 + 1)
    const [two, three] = [v.whereIs('a:J6.2')!, v.whereIs('a:J6.3')!]
    // 1.15 mm to its right: there is only the housing of the second one, and the third pin, with nothing on it, is nearer.
    const p = { x: two.x + (three.x - two.x) * 0.575, y: two.y + 30 }
    assert.deepEqual(v.at(p.x, p.y), { kind: 'pin', id: 'a:J6.2' })
  })
})

test('with a dupont on each of some pins of a strip of 40, each one is itself and not the pin behind it', async () => {
  const pi = partOf('raspberry-pi-5')
  const k = pi.connectors.find((x) => x.id === 'J8')!
  const used = [1, 2, 3, 4, 6]
  await show(wired(pi, k, used), (v) => {
    for (const looksAt of ['component', 'pin'] as const) {
      const t = tally()
      for (const view of VIEWS) {
        v.view(view)
        v.fit(looksAt === 'pin' ? { kind: 'pin', id: 'a:J8.3' } : { kind: 'component', id: 'a' })
        const seenAt = sight(v)
        for (const [x, y] of overPlug(v, 27)) {
          const seen = seenAt(x, y)
          if (seen?.number !== 2 + used.length + 1) continue
          only(seen.number)
          // Each housing goes 1.24 mm to each side of its contact, and the next one begins 0.06 farther.
          const real = used.find((way) => { const d = seen.at.clone().sub(contact(k, way)); return Math.max(Math.abs(d.x), Math.abs(d.y)) < 1.27 })
          assert.ok(real !== undefined, `${seen.at.toArray()}`)
          ask(v, t, x, y, k, real, true, `${looksAt} ${view}`)
        }
      }
      assert.deepEqual(t.wrong, [])
      assert.ok(t.right > 2 * t.unsaid && (looksAt === 'component' || (t.seen.size === used.length && missed(t).length === 0)), `${looksAt}: ${t.right} said, ${t.unsaid} not; never ${missed(t)}`)
    }
  })
})

test('on a socket with nothing in it, the way is that of what is seen in its mouth, and not of the one before it', async () => {
  const sockets: [string, string][] = [['openrb-150', 'J8'], ['openrb-150', 'J10'], ['openrb-150', 'J6'], ['openrb-150', 'J4'], ['mjpower-ss', 'P1'], ['mjpower-ss', 'P7'], ['mjpower-ss', 'J2'], ['moteus-c1', 'CAN1'], ['moteus-c1', 'AUX2'], ['moteus-c1', 'SWD1'], ['raspberry-pi-5', 'J8'], ['pololu-4091-d36v50f5', 'J1']]
  for (const [id, connector] of sockets) {
    const part = partOf(id)
    const k = part.connectors.find((x) => x.id === connector)!
    await show(wired(part, k, []), (v) => {
      const t = tally()
      const [out, along] = [new THREE.Vector3(...k.out), new THREE.Vector3(...k.along)]
      const across = out.clone().cross(along)
      v.view('iso')
      only(1)
      const { camera } = inside(v)
      // Into its mouth, straight and from its sides.
      for (const [a, b] of [[0, 0], [0.7, 0], [-0.7, 0], [0, 0.7], [0, -0.7], [1, 1]] as const) {
        const way = contact(k, Math.ceil(k.ways / 2))
        camera.position.copy(way).addScaledVector(out.clone().addScaledVector(along, a).addScaledVector(across, b).normalize(), 55)
        camera.up.copy(across)
        camera.lookAt(way)
        camera.updateMatrixWorld()
        const seenAt = sight(v)
        for (let i = -6; i <= 6; i++) {
          for (let j = -6; j <= 6; j++) {
            const [x, y] = [600 + i * 21, 400 + j * 21]
            const seen = seenAt(x, y)
            if (seen?.number === 1) ask(v, t, x, y, k, nearestTo(k, seen.at), false, `${a} ${b}`)
          }
        }
      }
      const some = Math.min(k.ways, 4)
      assert.deepEqual(t.wrong, [], `${id} ${connector}`)
      assert.ok(t.given.size >= some && [...t.given.values()].filter((n) => n > 3).length >= some, `${id} ${connector}: ${[...t.given]}`)
    })
  }
})

test('what is not known is said as it is: the connector, by its name, and a click chooses its component', async () => {
  const part = partOf('mjcanfd-usb-1x')
  const k = part.connectors.find((x) => x.id === 'J1')!
  const o = wired(part, k, [1, 2, 3])
  await show(o, (v) => {
    v.view('top')
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    const [one, two] = [v.whereIs('a:J1.1')!, v.whereIs('a:J1.2')!]
    const plug = 2 + 3 + 1
    // Half way between two of them, a hair to each side.
    const out = new THREE.Vector3(...k.out).project(inside(v).camera).sub(new THREE.Vector3().project(inside(v).camera))
    const on = (t: number): { x: number; y: number } => ({ x: Math.round(one.x + (two.x - one.x) * t + Math.sign(out.x) * 6), y: Math.round(one.y + (two.y - one.y) * t) })
    only(plug)
    const unknown = { kind: 'component', id: 'a', connector: 'J1' } as const
    assert.deepEqual([0, 0.5, 1].map((t) => { const p = on(t); return v.at(p.x, p.y) }), [{ kind: 'pin', id: 'a:J1.1' }, unknown, { kind: 'pin', id: 'a:J1.2' }])
    // Beside it, and not on it: it is its plug, but no one of its ways.
    card.pixels = (px) => { px.set([0, 0, plug, 255], 0) }
    const p = on(0)
    assert.deepEqual(v.at(p.x, p.y), unknown)
    // The click that chooses, and the pointer that only looks.
    const [chosen, looked]: unknown[][] = [[], []]
    v.onPick = (s) => { chosen.push(s) }
    v.onHover = (s) => { looked.push(s) }
    only(plug)
    const canvas = v.canvas as unknown as { fire(name: string, e: object): void }
    const event = (t: number): object => { const q = on(t); return { button: 0, buttons: 0, clientX: q.x, clientY: q.y } }
    canvas.fire('pointerdown', event(0.5)); canvas.fire('pointerup', event(0.5))
    for (const t of [0.5, 1]) { canvas.fire('pointermove', event(t)); nextFrame() }
    assert.deepEqual(chosen, [{ kind: 'component', id: 'a' }])
    assert.deepEqual(looked, [unknown, { kind: 'pin', id: 'a:J1.2' }])
    const x = index(o)
    assert.equal(pointedName(x, unknown), 'Placa a · J1')
    assert.equal(pointedName(x, { kind: 'component', id: 'a' }), 'Placa a')
    assert.match(pointedName(x, { kind: 'pin', id: 'a:J1.2' }), /^Placa a · J1\.2 /)
  })
})

test('of two rings that are one on the other, neither is said', async () => {
  const part = partOf('mjcanfd-usb-1x')
  const k = part.connectors.find((x) => x.id === 'J1')!
  await show(wired(part, k, [1, 2, 3]), (v) => {
    const pins = new Set([1, 2, 3].map((way) => `a:J1.${way}`))
    v.select({ kind: 'component', id: 'a' }, { components: new Set(['a']), pins, nets: new Set(), wires: new Set() })
    v.view('top')
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    only(0)
    for (const id of pins) { const p = v.whereIs(id)!; assert.deepEqual(v.at(p.x, p.y), { kind: 'pin', id }) }
    // Along its row, the three of them are in one point of the canvas.
    v.view('front')
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    const { camera } = inside(v)
    const middle = new THREE.Vector3(...k.at)
    camera.position.copy(middle).addScaledVector(new THREE.Vector3(...k.along), -80)
    camera.lookAt(middle)
    camera.updateMatrixWorld()
    const p = v.whereIs('a:J1.1')!
    assert.equal(v.at(p.x + 1, p.y), null)
  })
})

test('the circle of a ring that goes over the contact beside it does not take its place', async () => {
  const part = partOf('mjcanfd-usb-1x')
  const k = part.connectors.find((x) => x.id === 'J1')!
  await show(wired(part, k, [1, 2, 3]), (v) => {
    v.select({ kind: 'pin', id: 'a:J1.1' }, { components: new Set(['a']), pins: new Set(['a:J1.1']), nets: new Set(), wires: new Set() })
    v.view('top')
    v.fit({ kind: 'pin', id: 'a:J1.2' })
    // From where its ways are some 8 px apart: the ring, of 17, is over both.
    const { camera } = inside(v)
    const middle = new THREE.Vector3(...k.at)
    camera.position.sub(middle).multiplyScalar(7).add(middle)
    camera.updateMatrixWorld()
    const [ring, beside] = [v.whereIs('a:J1.1')!, v.whereIs('a:J1.2')!]
    const apart = Math.hypot(ring.x - beside.x, ring.y - beside.y)
    assert.ok(apart > 7 && apart < 8.5, `${apart}`)
    only(0)
    assert.deepEqual([v.at(ring.x, ring.y), v.at(beside.x, beside.y)], [{ kind: 'pin', id: 'a:J1.1' }, null])
  })
})

test('with all taken apart, the plug is looked for where it has gone', async () => {
  const part = partOf('mjcanfd-usb-1x')
  const k = part.connectors.find((x) => x.id === 'J1')!
  const o = wired(part, k, [1, 2, 3])
  o.design.components[0]!.body = 'high'
  await show(o, () => {})
  const v = new WiringViewer(host())
  await v.open(o, () => Promise.reject(new Error('no file')))
  const mesh = (x: number) => ({ posiciones: Float32Array.from([x, 0, 0, x + 10, 0, 0, x, 10, 0]) }) as Parameters<WiringViewer['mechanics']>[0][number]['mesh']
  await v.mechanics([{ id: 'low', mesh: mesh(0), placement: null }, { id: 'high', mesh: mesh(400), placement: null }])
  v.explode(1)
  nextFrame()
  v.view('top')
  v.fit({ kind: 'pin', id: 'a:J1.2' })
  only(2 + 3 + 1)
  for (const way of [1, 2, 3]) { const p = v.whereIs(`a:J1.${way}`)!; assert.deepEqual(v.at(Math.round(p.x + 6), Math.round(p.y)), { kind: 'pin', id: `a:J1.${way}` }) }
  card.pixels = null
  v.destroy()
})
