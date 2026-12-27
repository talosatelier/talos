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
import { drawBoard, faceGeometry } from '../../src/electronics/three/board.ts'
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
/** The triangles of a thing as they are shown now: of the cables, only what is seen of them, and where its table has taken it (`cableNumbers`). */
function shownBy(mesh: Numbered): { position: ArrayLike<number>; index: ArrayLike<number> } {
  const { position, wire, along } = mesh.geometry.attributes
  const index = mesh.geometry.index!.array
  const table = mesh.material.uniforms.uTable?.value as THREE.DataTexture | undefined
  if (!table) return { position: position!.array, index }
  const { data, width } = table.image as unknown as { data: Float32Array; width: number }
  const of = (row: number, vertex: number): number[] => { const at = (row * width + wire!.getX(vertex)) * 4; return [...data.slice(at, at + 4)] }
  const moved = Array.from({ length: position!.count }, (_, i) => {
    const [a, b] = [of(2, i), of(3, i)]
    const t = a[3]! > 0 ? THREE.MathUtils.smoothstep(along!.getX(i) / a[3]!, 0, 1) : 0
    return [0, 1, 2].map((e) => position!.getComponent(i, e) + (a[e]! * (1 - t) + b[e]! * t) * (mesh.material.uniforms.uApart!.value as number))
  })
  const seen = Array.from({ length: index.length / 3 }, (_, t) => t).filter((t) => of(1, index[t * 3]!)[1]! > 0.5)
  return { position: moved.flat(), index: seen.flatMap((t) => [index[t * 3]!, index[t * 3 + 1]!, index[t * 3 + 2]!]) }
}
/** What the card would have in a point, with the camera and all the rest as they are now: the number of the first thing that is met, and where. */
function sight(v: WiringViewer): (x: number, y: number) => { number: number; at: THREE.Vector3 } | null {
  const { camera, numbers, drawn } = inside(v)
  camera.updateMatrixWorld()
  numbers.updateMatrixWorld(true)
  const meshes: { mesh: Numbered; back: THREE.Matrix4; position: ArrayLike<number>; index: ArrayLike<number> }[] = []
  numbers.traverse((o) => { if (o instanceof THREE.Mesh) meshes.push({ mesh: o as Numbered, back: o.matrixWorld.clone().invert(), ...shownBy(o as Numbered) }) })
  return (x, y) => {
    const { ray } = through(camera, x, y)
    let best: { number: number; at: THREE.Vector3; far: number } | null = null
    for (const { mesh, back, position, index } of meshes) {
      const { wire } = mesh.geometry.attributes
      const met = firstMet(position, index, ray.clone().applyMatrix4(back))
      if (!met || (best && met.far >= best.far)) continue
      const id = mesh.material.uniforms.uId
      best = { far: met.far, at: met.at.applyMatrix4(mesh.matrixWorld), number: id ? (id.value as number) : drawn.size + 1 + wire!.getX(index[met.triangle * 3]!) }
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
        if (t.seen.size === 0) { assert.equal(part.id, 'xl330-m288-t', say); return } // its ports are behind, where none of these views looks: they have their own test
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

test('a ring that is seen over another contact of its own board does not give its name to it: the connector, and neither of the two', async () => {
  // From under the board, the ring of the 3V3 of a Raspberry Pi falls on the solder of the 5V beside it.
  for (const [id, ring, on, solder] of [['raspberry-pi-5', 'J8.1', 'J8.2', -1.4], ['raspberry-pi-5', 'J8.4', 'J8.6', -1.4], ['openrb-150', 'J6.1', 'J6.2', -1.6]] as const) {
    const part = partOf(id)
    const at = (pin: string) => { const [k, way] = pin.split('.'); return contact(part.connectors.find((x) => x.id === k)!, Number(way)) }
    await show(wired(part, part.connectors.find((x) => x.id === ring.split('.')[0])!, []), (v) => {
      const choose = (pin: string | null) => { v.select(pin === null ? null : { kind: 'pin', id: `a:${pin}` }, { components: new Set(['a']), pins: new Set(pin === null ? [] : [`a:${pin}`]), nets: new Set(), wires: new Set() }) }
      const over = at(on).setZ(solder)
      choose(ring)
      lookFrom(v, over, over.clone().sub(at(ring)).toArray(), 50)
      only(1)
      const p = v.whereIs(`a:${ring}`)!
      assert.deepEqual(v.at(p.x, p.y), { kind: 'component', id: 'a', connector: ring.split('.')[0] }, `${id}: ${ring} over ${on}`)
      choose(null)
      assert.deepEqual(v.at(p.x, p.y), { kind: 'pin', id: `a:${on}` }, `${id}: ${on}, with no ring`)
      // Over its own contact, and where nothing certain is touched, the ring is still what is meant.
      choose(ring)
      lookFrom(v, at(ring), [0.05, -0.1, 1], 50)
      const own = v.whereIs(`a:${ring}`)!
      assert.deepEqual(v.at(own.x, own.y), { kind: 'pin', id: `a:${ring}` }, `${id}: ${ring}, from above`)
    })
  }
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

const GAP: Connector = { id: 'A', family: 'pads', ways: 4, rows: 1, at: [0, 0, 0], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 2.54 }
/** A board of one's own, with those connectors and nothing else. */
function boardWith(...connectors: Connector[]): Part {
  const pi = partOf('raspberry-pi-5')
  const pins = connectors.flatMap((k) => Array.from({ length: k.ways }, (_, i) => ({ ...pi.pins[0]!, id: `${k.id}.${i + 1}` })))
  return {
    ...pi, model: null, shapes: [], links: [], devices: [], shared_limits: [], own_switches: [], connectors, pins, banks: [{ name: text, left: pins.map((p) => p.id), right: [], verified: true }],
    board: { ...pi.board!, outline: [[-30, -30], [30, -30], [30, 30], [-30, 30]], thickness_mm: 1.6, holes: [], placed: [] },
  }
}
/** A `.glb` with those triangles, as the solid that a maker gives of its board: nobody says in it whose each one is. */
function glbOf(points: readonly THREE.Vector3[]): ArrayBuffer {
  const bin = Buffer.from(new Float32Array(points.flatMap((p) => p.toArray())).buffer)
  const [low, high] = [new THREE.Box3().setFromPoints([...points])].flatMap((b) => [b.min.toArray(), b.max.toArray()])
  const json = Buffer.from(JSON.stringify({
    asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }], meshes: [{ primitives: [{ attributes: { POSITION: 0 }, material: 0 }] }], materials: [{}],
    accessors: [{ bufferView: 0, componentType: 5126, count: points.length, type: 'VEC3', min: low, max: high }], bufferViews: [{ buffer: 0, byteLength: bin.length }], buffers: [{ byteLength: bin.length }],
  }))
  const text = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, ' ')])
  const words = (...n: number[]): Buffer => Buffer.from(new Uint32Array(n).buffer)
  return new Uint8Array(Buffer.concat([words(0x46546c67, 2, 28 + text.length + bin.length, text.length, 0x4e4f534a), text, words(bin.length, 0x004e4942), bin])).buffer
}
/** The same part, whose board is drawn with the solid of its maker: that is just as the page draws it, but it is not known whose each triangle is. */
async function showSolid(part: Part, run: (v: WiringViewer) => void): Promise<void> {
  const { solid, faces, thickness } = drawBoard(part, part.board!)
  const points = [solid.geometry(), ...faces.map((f) => faceGeometry(f, thickness))].flatMap((g) => Array.from(g.index!.array, (i) => new THREE.Vector3().fromBufferAttribute(g.getAttribute('position'), i)))
  const o = wired(part, part.connectors[0]!, [])
  o.parts[part.id] = { ...o.parts[part.id]!, model: 'models/its.glb' }
  o.models = { [part.id]: 'its.glb' }
  const v = new WiringViewer(host())
  try {
    assert.deepEqual((await v.open(o, () => Promise.resolve(glbOf(points)))).failed, [])
    nextFrame()
    run(v)
  } finally {
    v.destroy()
    card.pixels = null
  }
}
/** Looks from there at something. */
function lookFrom(v: WiringViewer, at: THREE.Vector3, from: Vec3, far: number): void {
  const { camera } = inside(v)
  camera.position.copy(at).addScaledVector(new THREE.Vector3(...from).normalize(), far)
  camera.up.set(0, 0, 1)
  camera.lookAt(at)
  camera.near = Math.max(0.3, far / 60) // what each frame puts (`render`)
  camera.updateProjectionMatrix()
  camera.updateMatrixWorld()
}

test('with a layer off, the housing of a dupont is not told as the one whose coloured end is hidden', async () => {
  let hidden = 0
  for (const [id, connector, ways] of [['raspberry-pi-5', 'J8', [1, 2, 3, 4, 5, 6, 8, 9, 10]], ['openrb-150', 'J7', [10, 11, 12, 13, 14]], ['openrb-150', 'J8', null], ['openrb-150', 'J9', null]] as const) {
    const part = partOf(id)
    const k = part.connectors.find((x) => x.id === connector)!
    const used: readonly number[] = ways ?? Array.from({ length: k.ways }, (_, i) => i + 1)
    const o = wired(part, k, used)
    o.design.nets = used.map((way) => ({ ...o.design.nets[0]!, id: `n${way}`, function: part.pins.find((p) => p.id === `${connector}.${way}`)!.function }))
    o.design.wires.forEach((w) => { w.net = `n${w.id.slice(1)}` })
    const does = [...new Set(o.design.nets.map((n) => n.function))]
    await show(o, (v) => {
      for (const off of does) {
        v.layers({ functions: new Set(does.filter((f) => f !== off)), voltages: null, mechanics: false })
        const t = tally()
        for (const from of [[0.5, -0.5, 1], [-0.8, 0.4, 0.6], [1, 0, 0.35], [0, 1, 0.5], [0, 0, 1]] as Vec3[]) {
          const middle = contact(k, used[used.length >> 1]!)
          lookFrom(v, middle, new THREE.Vector3(...k.out).multiplyScalar(from[2]).addScaledVector(new THREE.Vector3(...k.along), from[0]).addScaledVector(new THREE.Vector3(...k.out).cross(new THREE.Vector3(...k.along)), from[1]).toArray(), 60)
          const seenAt = sight(v)
          for (const [x, y] of overPlug(v, 26)) {
            const seen = seenAt(x, y)
            if (seen?.number !== 2 + used.length + 1) continue
            only(seen.number)
            const across = new THREE.Vector3(...k.out).cross(new THREE.Vector3(...k.along))
            const real = used.find((way) => { const d = seen.at.clone().sub(contact(k, way)); return Math.max(Math.abs(d.dot(new THREE.Vector3(...k.along))), Math.abs(d.dot(across))) < 1.27 })
            if (real !== undefined) ask(v, t, x, y, k, real, true, `${off} off, from ${from}`)
          }
        }
        assert.deepEqual(t.wrong, [], `${id} ${connector}`)
        if (used.length < 5 || t.seen.size === 0) continue
        assert.ok(t.right > t.unsaid, `${id} ${connector}: ${t.right} said, ${t.unsaid} not`)
        hidden++
      }
    })
  }
  assert.ok(hidden >= 6, `${hidden}`)
})

test('with no plug, a connector is never told as another one of its board: neither its pads nor its body', async () => {
  const [pads, lies, stands]: Connector[] = [GAP, { ...GAP, family: 'header-2.54', ways: 8, at: [0, -30, 2.5], out: [0, -1, 0] }, { ...GAP, id: 'B', family: 'JST-XH', ways: 3, at: [0, -30 + 10.36 + 1.5 + 2.9, 7], pitch_mm: 2.5 }]
  const servo = [['G', 0], ['V', -2.54], ['S', -5.08]].map(([id, y]): Connector => ({ ...pads!, id: id as string, ways: 8, at: [0, y as number, 0] }))
  const poles = [['BP', 2], ['BN', -2]].map(([id, y]): Connector => ({ ...pads!, id: id as string, ways: 1, pitch_mm: 0, at: [0, y as number, 0] }))
  const under = (family: string, pitch_mm: number, high: number): Connector[] => [{ ...pads!, family, ways: 2, pitch_mm, at: [0, 0, -1.6 - high], out: [0, 0, -1] }, { ...pads!, id: 'B', family: 'JST-PH', at: [0, 4, 3.2], out: [0, 1, 0], pitch_mm: 2 }]
  const boards: [Part, Vec3[]][] = [
    [partOf('pololu-4091-d36v50f5'), [[0, -0.02, 1], [0.5, -0.5, 1]]], [boardWith(...servo), [[0, -0.02, 1], [0.3, 0.9, 1]]], [boardWith(...poles), [[0, -0.02, 1], [-0.6, 0.5, 1]]],
    ...[[lies!, stands!], [stands!, lies!]].map((ks): [Part, Vec3[]] => [boardWith(...ks), [[0, -1, 0.8], [0.6, -1, 1], [0, -0.4, 1]]]),
    [boardWith(...under('XT90', 10.9, 20)), [[0, 0.8, 1], [0.5, 0.3, 1]]], [boardWith(...under('XT60', 7.2, 16)), [[0, 0.8, 1], [0.5, 0.3, 1]]],
  ]
  for (const [part, views] of boards) {
    await show(wired(part, part.connectors[0]!, []), (v) => {
      const said = new Map(part.connectors.map((k) => [k.id, 0]))
      const wrong: string[] = []
      let [bodies, seen, mute] = [0, 0, 0]
      only(1)
      for (const target of part.connectors) {
        for (const from of views) {
          lookFrom(v, new THREE.Vector3(...target.at).setZ(Math.max(0, target.at[2] / 2)), from, 45)
          const seenAt = sight(v)
          for (let x = 304; x < 900; x += 13) {
            for (let y = 154; y < 650; y += 13) {
              const at = seenAt(x, y)?.at
              if (!at || at.z < -0.1) continue
              // Whose is what is seen there: a pad, 0.94 mm around its contact and 2.3 if it is alone; or a body, by the room that it takes in the board.
              const off = (k: Connector): number => Math.min(...Array.from({ length: k.ways }, (_, i) => contact(k, i + 1).distanceTo(at)))
              const real = [...part.connectors].sort((a, b) => off(a) - off(b)).find((k) => {
                if (k.at[2] < 0) return false
                if (k.family.startsWith('pads')) return Math.abs(at.z) < 0.6 && off(k) < (k.ways === 1 ? 2.31 : 0.96)
                // The solder of a strip that lies, around where its elbow goes through the board, 10.04 mm behind its tips.
                if (k.family.startsWith('header') && k.out[1] === -1 && Math.abs(at.z) < 1e-3) return Array.from({ length: k.ways }, (_, i) => contact(k, i + 1)).some((c) => Math.hypot(at.x - c.x, at.y - c.y - 10.04) < 0.91)
                return at.z > 0.01 && (k.family === 'JST-PH' ? at.y > -4.7 : k.family === 'JST-XH' ? at.y > -18.9 : at.y < -19.5)
              })
              const now = v.at(x, y)
              const [, its] = now?.kind === 'pin' ? now.id.split(':') as [string, string] : [null, now?.kind === 'component' && now.connector !== undefined ? `${now.connector}.` : null]
              if (real?.family.startsWith('JST')) seen++
              if (its === null) { if (real?.family.startsWith('JST')) mute++; continue }
              const which = its.slice(0, its.lastIndexOf('.'))
              if (!real || real.id !== which) { if (real || now?.kind === 'pin') wrong.push(`${part.id} from ${from}, ${x},${y}: on ${real?.id}, and it says ${its}`); continue }
              if (now?.kind === 'pin') said.set(which, said.get(which)! + 1)
              else bodies++
            }
          }
        }
      }
      assert.deepEqual(wrong.slice(0, 9), [], `${wrong.length}`)
      for (const [id, n] of said) if (part.connectors.find((k) => k.id === id)!.at[2] >= 0) assert.ok(n > 8, `${part.id} ${id}: ${n}`)
      // On its walls, that are of none of its ways, it says which connector it is.
      if (part.connectors.some((k) => k.family.startsWith('JST'))) assert.ok(bodies > 8 && mute < seen * 0.02, `${bodies}, and of ${seen} it says nothing of ${mute}`)
    })
  }
})

test('of the two rows of an empty strip, each pin is itself', async () => {
  const pi = partOf('raspberry-pi-5')
  const k = pi.connectors.find((x) => x.id === 'J8')!
  await show(wired(pi, k, []), (v) => {
    only(1)
    const given = new Set<string>()
    for (const end of [6, 20, 34]) {
      lookFrom(v, contact(k, end), [0.05, -0.1, 1], 50)
      for (let way = 1; way <= k.ways; way++) {
        const p = v.whereIs(`a:J8.${way}`)!
        if (p.x < 5 || p.x > 1194 || p.y < 5 || p.y > 794) continue
        const said = v.at(p.x, p.y)
        assert.equal(said?.kind === 'pin' ? said.id : null, `a:J8.${way}`)
        given.add(`${way}`)
      }
    }
    assert.equal(given.size, 40)
  })
})

test('with all taken apart, each dupont is where its board has gone, with its coloured end, and another plug that was before it is not told', async () => {
  const k: Connector = { ...GAP, family: 'header-2.54', at: [0, 0, 8.5] }
  const o = wired(boardWith(k), k, [1, 2, 3, 4])
  // The far end, with another strip, that at rest is just before the first one for who looks from there.
  const strip: Connector = { ...k, id: 'P', at: [0, 0, 0], out: [0, 0, -1] }
  o.parts[FAR]!.connectors[0] = strip
  o.design.components[1]!.position_mm = [0, -14, 17]
  o.design.wires.forEach((w, i) => { w.to = `b:P.${i + 1}`; w.path_mm = [w.path_mm[0]!, [w.path_mm[0]![0], 0, 15], [w.path_mm[0]![0], -14, 5], [w.path_mm[0]![0], -14, 17]] })
  // One of them is written from the other end.
  const w = o.design.wires[1]!
  ;[w.from, w.to] = [w.to, w.from]
  w.path_mm.reverse()
  o.design.components.forEach((c, i) => { c.body = ['low', 'high'][i]! })
  const v = new WiringViewer(host())
  await v.open(o, () => Promise.reject(new Error('no file')))
  const mesh = (x: number) => ({ posiciones: Float32Array.from([x, 0, 0, x + 10, 0, 0, x, 10, 0]) }) as Parameters<WiringViewer['mechanics']>[0][number]['mesh']
  await v.mechanics([{ id: 'low', mesh: mesh(0), placement: null }, { id: 'high', mesh: mesh(400), placement: null }])
  v.explode(1)
  nextFrame()
  const { cables, drawn } = inside(v)
  for (const [component, connector, from] of [['a', k, [0, -1, 0.3]], ['b', { ...strip, at: [0, -14, 17] }, [0, -1, -0.3]]] as [string, Connector, Vec3][]) {
    const gone = (drawn.get(component) as { group: THREE.Group }).group.position
    assert.ok(gone.length() > 20)
    const t = tally()
    const rings = new Set<number>()
    for (const [a, b, c] of [from, ...[0.7, -0.7, 0.25, -0.25].map((x) => [x, from[1], from[2]])] as Vec3[]) {
      lookFrom(v, new THREE.Vector3(...connector.at).add(gone), [a, b, c], 60)
      const seenAt = sight(v)
      for (let x = 100; x < 1100; x += 17) {
        for (let y = 60; y < 740; y += 17) {
          const seen = seenAt(x, y)
          if (!seen) continue
          const at = seen.at.sub(gone)
          const real = [1, 2, 3, 4].find((way) => { const d = at.clone().sub(contact(connector, way)); return Math.max(Math.abs(d.x), Math.abs(d.y)) < 1.271 })
          const wire = cables.wires[seen.number - 1 - drawn.size]
          // The coloured end of its housing, that is of its wire, and is thicker than it. Another wire may go before it.
          const off = real === undefined ? null : at.clone().sub(contact(connector, real))
          if (wire?.id === `w${real}` && off && Math.max(Math.abs(off.x), Math.abs(off.y)) > 1) rings.add(real!)
          if (cables.plugs[seen.number - 1 - drawn.size - cables.wires.length]?.component !== component) continue
          only(seen.number)
          assert.ok(real !== undefined, `${at.toArray()}`)
          const said = v.at(x, y)
          if (said?.kind === 'pin' && said.id !== `${component}:${connector.id}.${real}`) t.wrong.push(`${component} ${x},${y}: on ${real}, and it says ${said.id}`)
          else if (said?.kind === 'pin') one(t.given, real)
        }
      }
    }
    assert.deepEqual(t.wrong, [])
    assert.equal(rings.size, 4, `${component}: the coloured ends of ${[...rings]}`)
    assert.equal(t.given.size, 4, `${component}: ${[...t.given]}`)
  }
  card.pixels = null
  v.destroy()
})

test('with the camera among the duponts, it says the connector, and not the way that is behind what is cut', async () => {
  const pi = partOf('raspberry-pi-5')
  const k = pi.connectors.find((x) => x.id === 'J8')!
  const used = Array.from({ length: 16 }, (_, i) => i + 9)
  await show(wired(pi, k, used), (v) => {
    const { camera } = inside(v)
    let within = 0
    for (const way of [14, 17, 20]) {
      for (const from of [[0.8, 0.3, 0.5], [-0.6, 0.9, 0.4], [0.2, -1, 0.9]] as Vec3[]) {
        for (const far of [3, 4, 5, 6]) {
          lookFrom(v, contact(k, way).addScaledVector(new THREE.Vector3(...k.out), 3), from, far)
          const p = camera.position
          // In one of the housings: 2.48 mm wide, from its foot to 0.55 mm from its top.
          const housed = used.find((w) => { const d = p.clone().sub(contact(k, w)); return Math.max(Math.abs(d.x), Math.abs(d.y)) < 1.2 && d.z < 7 && d.z > -5 })
          if (housed === undefined) continue
          within++
          only(2 + used.length + 1)
          for (let x = 60; x < 1200; x += 108) for (let y = 40; y < 800; y += 72) assert.notEqual(v.at(x, y)?.kind, 'pin', `from inside of ${housed}, ${x},${y}`)
        }
      }
    }
    assert.ok(within >= 5, `${within}`)
    // Outside of one of them, but so near its side that the camera cuts it: what is seen is what is behind that side.
    const side = contact(k, 14).sub(contact(k, 13)).normalize()
    const [wall, clear] = [1.24, 3]
    for (const [gap, said] of [[0.15, false], [1.5, true]] as [number, boolean][]) {
      const foot = contact(k, 14).addScaledVector(new THREE.Vector3(...k.out), 2)
      lookFrom(v, foot.clone().addScaledVector(side, wall + gap - clear), side.toArray() as Vec3, clear)
      assert.ok(Math.abs(camera.position.clone().sub(foot).dot(side) - wall - gap) < 0.02 && (gap < camera.near) === !said, `${gap}, ${camera.near}`)
      only(2 + used.length + 1)
      const on = v.at(600, 400)
      assert.deepEqual([on?.kind, on?.id], said ? ['pin', 'a:J8.14'] : ['component', 'a'], `at ${gap}`)
    }
  })
})

test('the two ports of the servo are seen from behind, with nothing in them and with their plug, and each of their ways is itself', async () => {
  const servo = partOf('xl330-m288-t')
  // As its maker draws them, seen from behind and with its axis up: the one on the left, from the axis down, GND, VDD and Data; the one on the right, the other way round.
  const drawn: Record<string, string[]> = { 'TTL-A': ['GND', 'VDD', 'DATA'], 'TTL-B': ['DATA', 'VDD', 'GND'] }
  for (const k of servo.connectors) {
    for (const used of [[], [1, 2, 3]]) {
      await show(wired(servo, k, used), (v) => {
        const t = tally()
        const side = Math.sign(k.at[0])
        for (const from of [[0, 0.01, -1], [0.5 * side, 0.2, -1], [1.2 * side, -0.4, -1]] as Vec3[]) {
          lookFrom(v, new THREE.Vector3(...k.at), from, 60)
          const seenAt = sight(v)
          for (let x = 480; x <= 720; x += 6) {
            for (let y = 240; y <= 560; y += 6) {
              const seen = seenAt(x, y)
              // Its contacts, 0.64 mm wide, or its plug.
              if (!seen || seen.number !== (used.length ? 2 + 3 + 1 : 1)) continue
              const way = nearestTo(k, seen.at)
              const off = seen.at.clone().sub(contact(k, way))
              if (used.length === 0 && (Math.hypot(off.x, off.y) > 0.46 || seen.at.z > -11.8)) continue
              only(seen.number)
              ask(v, t, x, y, k, way, used.length > 0, `${from}`)
            }
          }
        }
        assert.deepEqual(t.wrong, [], k.id)
        assert.deepEqual([...t.given.keys()].sort(), [1, 2, 3], `${k.id}: ${t.unsaid} not said`)
        assert.ok(t.right > 4 * t.unsaid, `${k.id}: ${t.right} said, ${t.unsaid} not`)
        // Straight from behind, from the axis down.
        lookFrom(v, new THREE.Vector3(0, -9, -19.5), [0, 0, -1], 90)
        inside(v).camera.up.set(0, 1, 0)
        inside(v).camera.lookAt(0, -9, -19.5)
        inside(v).camera.updateMatrixWorld()
        const its = [1, 2, 3].map((way) => ({ name: servo.pins.find((p) => p.id === `${k.id}.${way}`)!.name, ...v.whereIs(`a:${k.id}.${way}`)! })).sort((a, b) => a.y - b.y)
        assert.deepEqual(its.map((p) => p.name), drawn[k.id])
        assert.ok(its.every((p) => (k.id === 'TTL-A' ? p.x < 600 : p.x > 600)))
      })
    }
  }
})

test('the solder of a strip is of its pins also from the other side of its board, and of two connectors with their pads one on the other it is the nearest, or neither', async () => {
  const strip: Connector = { ...GAP, family: 'header-2.54', at: [0, 0, 8.5] }
  for (const [ks, says] of [[[strip], true], [[strip, { ...GAP, id: 'B' }], false], [[{ ...GAP, id: 'B' }, strip], false]] as [Connector[], boolean][]) {
    await show(wired(boardWith(...ks), strip, []), (v) => {
      only(1)
      const given = new Set<string>()
      let n = 0
      for (const from of [[0, 0.02, -1], [0.6, 0.5, -1]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(0, 0, -1.6), from, 40)
        const seenAt = sight(v)
        for (let x = 300; x < 900; x += 11) {
          for (let y = 200; y < 600; y += 11) {
            const at = seenAt(x, y)?.at
            if (!at || Math.abs(at.z + 1.6) > 0.1) continue
            const way = nearestTo(strip, at)
            const off = Math.hypot(at.x - contact(strip, way).x, at.y)
            const said = v.at(x, y)
            if (!says && off > 0.89) continue // a bare pad is a hair wider than that of a pin
            if (said?.kind === 'pin') { assert.ok(off < 0.95 && said.id === `a:A.${way}`, `${x},${y}: ${off} from ${way}, and it says ${said.id}`); given.add(said.id) }
            if (off < 0.8) n++
          }
        }
      }
      assert.ok(n > 60, `${n}`)
      assert.equal(given.size, says ? 4 : 0, [...given].join())
    })
  }
  // Pads whose wire leaves along the board lie on one face: all of each one, and nothing around it.
  for (const [z, side] of [[0, 1], [-1.6, -1]] as const) {
    const lying: Connector = { ...GAP, at: [0, 0, z], out: [0, -1, 0], pitch_mm: 5 }
    await show(wired(boardWith(lying), lying, []), (v) => {
      only(1)
      for (const [way, x, y, on] of [[2, 0, 0, true], [2, 0.7, 0, true], [2, -0.7, 0, true], [2, 0, 0.7, true], [2, 0, -0.7, true], [3, 0, 0.7, true], [2, 1.6, 0, false], [2, 0, 1.6, false], [2, 0, -1.6, false]] as [number, number, number, boolean][]) {
        lookFrom(v, contact(lying, way), [0, 0.02, side], 40)
        const at = contact(lying, way).add(new THREE.Vector3(x, y, 0)).project(inside(v).camera)
        const said = v.at((at.x + 1) * 600, (1 - at.y) * 400)
        assert.equal(said?.kind === 'pin' ? said.id : null, on ? `a:A.${way}` : null, `${x},${y} from ${way}, at ${z}`)
      }
    })
  }
  // Two connectors with their pads one half on the other: of what is of both, the one whose contact is nearer, whichever is written first.
  const [pads, beside]: Connector[] = [GAP, { ...GAP, id: 'B', at: [0.9, 0, 0] }]
  for (const ks of [[pads!, beside!], [beside!, pads!]]) {
    await show(wired(boardWith(...ks), pads!, []), (v) => {
      only(1)
      const given = { A: 0, B: 0 }
      lookFrom(v, new THREE.Vector3(0, 0, 0), [0, -0.02, 1], 30)
      const seenAt = sight(v)
      for (let x = 300; x < 900; x += 7) {
        for (let y = 340; y < 460; y += 7) {
          const at = seenAt(x, y)?.at
          if (!at || Math.abs(at.z) > 0.1) continue
          const [a, b] = ks.map((k) => ({ id: `a:${k.id}.${nearestTo(k, at)}`, name: k.id as 'A' | 'B', off: contact(k, nearestTo(k, at)).setZ(at.z).distanceTo(at) })).sort((p, q) => p.off - q.off)
          const said = v.at(x, y)
          if (said?.kind !== 'pin' || b!.off - a!.off < 0.02) continue
          assert.equal(said.id, a!.id, `${x},${y}: ${a!.off} and ${b!.off}`)
          if (b!.off < 0.94) given[a!.name]++
        }
      }
      assert.ok(given.A > 8 && given.B > 8, JSON.stringify(given))
    })
  }
})

/** What a right-angle strip of two rows is like (PinHeader_2x05_P2.54mm_Horizontal of KiCad): how far behind its tips each row goes down, that of the board side first, and half of how thick a pin is. */
const ELBOW = [10.04, 12.58] as const
const HALF_PIN = 0.32

test('of a strip that lies, with two rows or with one, each bent leg is of its own pin, over its board and under it, and so is its solder on the two faces', async () => {
  for (const [ways, rows, high, up] of [[10, 2, 2.5, 1], [6, 2, 2.5, -1], [6, 2, 3.8, 1], [4, 1, 1.3, 1]] as const) {
    const k: Connector = { ...GAP, id: 'J', family: 'header-2.54', ways, rows, at: [0, -30, up > 0 ? high : -1.6 - high], out: [0, -1, 0] }
    const all = Array.from({ length: ways }, (_, i) => ({ way: i + 1, at: contact(k, i + 1) }))
    // The row that is far from the board, and the one beside it.
    const far = (way: number): boolean => (contact(k, way).z - k.at[2]) * up > 0
    // Drawn by the page, and with the solid of its maker: there, what goes at the height of another row is not said.
    for (const its of [show.bind(null, wired(boardWith(k), k, [])), ...(ways === 6 ? [showSolid.bind(null, boardWith(k))] : [])]) await its((v) => {
      only(1)
      const ours = its.name === 'bound show'
      const [legs, solder, pins] = [tally(), tally(), tally()]
      for (const from of [[0.3, 1, 0.9], [0, 0.5, 1], [-0.6, 1, 1.4], [0.4, 1, 0.2], [0.2, 0.3, -1], [-0.3, 0.6, -1]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(0, -30 + 11, from[2] > 0 ? k.at[2] : up > 0 ? -1.6 : 0), [from[0], from[1], from[2] * up], 40)
        const seenAt = sight(v)
        for (let x = 150; x < 1050; x += 7) {
          for (let y = 80; y < 720; y += 7) {
            const at = seenAt(x, y)?.at
            if (!at) continue
            const back = at.y + 30
            const its = all.filter((c) => Math.abs(c.at.x - at.x) < HALF_PIN + 0.01)
            // Its solder: 1.8 mm around where its leg goes through the board, on either face.
            const face = Math.abs(at.z) < 1e-3 || Math.abs(at.z + 1.6) < 1e-3
            const hole = all.find((c) => Math.hypot(c.at.x - at.x, back - ELBOW[far(c.way) ? 1 : 0]) < 0.85)
            if (face) { if (hole && ours) ask(v, solder, x, y, k, hole.way, false, `solder from ${from}`); continue }
            // Out of its plastic: the row by how high it goes, and once bent, by how far back it is.
            if (its.length !== rows || (back > 5.9 && back < 8.6)) continue
            const [lower, upper] = its.sort((a, b) => Number(far(a.way)) - Number(far(b.way)))
            const real = upper && (Math.abs(back - ELBOW[1]) < HALF_PIN + 0.01 || Math.abs(at.z - upper.at.z) < HALF_PIN + 0.01) ? upper : lower
            // As far as its elbow, it is by its height and its place that it is known in any solid.
            const straight = Math.abs(at.z - real!.at.z) < HALF_PIN + 0.01 && back < ELBOW[real === upper ? 1 : 0] - HALF_PIN
            ask(v, straight ? pins : legs, x, y, k, real!.way, false, `${straight ? 'pin' : 'leg'} from ${from}`)
          }
        }
      }
      for (const [t, what] of [[pins, 'pins'], [legs, 'legs'], [solder, 'solder']] as const) {
        assert.deepEqual(t.wrong.slice(0, 5), [], `${what}: ${t.wrong.length} of ${t.right + t.unsaid + t.wrong.length}`)
        if (ours || t === pins) assert.ok(t.right > 8 * t.unsaid && t.given.size === ways, `${what}: ${t.right} said, ${t.unsaid} not; of ${[...t.given.keys()]}`)
      }
    })
  }
})

test('with pads on its two faces, each one is of the face that it looks out of, and goes through to the other only where there is no pad of another', async () => {
  const above: Connector = { ...GAP, id: 'J1', ways: 6 }
  const radius = Math.min(GAP.pitch_mm * 0.74, 1.9) / 2
  for (const [dx, dy, ways] of [[1.27, 0, 3], [0.8, 0, 3], [0, 1, 3], [0, 0, 3], [0, 0, 6]] as const) {
    // Its first way under the first one of the other: with half as many, the last ones of the upper row have nothing under them.
    const below: Connector = { ...GAP, id: 'J2', ways, at: [dx - (6 - ways) * 1.27, dy, -1.6], out: [0, 0, -1] }
    for (const ks of [[above, below], [below, above]]) {
      await show(wired(boardWith(...ks), above, []), (v) => {
        only(1)
        for (const [own, other, side] of [[above, below, 1], [below, above, -1]] as const) {
          const z = side > 0 ? 0 : -1.6
          const off = (k: Connector, way: number, p: THREE.Vector3): number => { const c = contact(k, way); return Math.hypot(p.x - c.x, p.y - c.y) }
          // A pad of the other face that has none of this one on it.
          const free = (way: number): boolean => Array.from({ length: own.ways }, (_, i) => off(own, i + 1, contact(other, way))).every((far) => far > 2 * radius)
          const [given, mute] = [new Map<string, number>(), [] as string[]]
          for (const from of [[0, 0.3, side], [0.7, 0.5, side]] as Vec3[]) {
            lookFrom(v, new THREE.Vector3(0, 0, z), from, 40)
            const seenAt = sight(v)
            for (let x = 200; x < 1000; x += 9) {
              for (let y = 250; y < 550; y += 9) {
                const at = seenAt(x, y)?.at
                if (!at || Math.abs(at.z - z) > 1e-3) continue
                const [mine, its] = [nearestTo(own, at), nearestTo(other, at)]
                if ([off(own, mine, at), off(other, its, at)].some((far) => Math.abs(far - radius) < 0.03)) continue // on its very edge
                const real = off(own, mine, at) < radius ? `a:${own.id}.${mine}` : off(other, its, at) < radius && free(its) ? `a:${other.id}.${its}` : null
                const said = v.at(x, y)
                const id = said?.kind === 'pin' ? said.id : null
                const say = `${dx} ${dy} ${ways}, ${ks[0]!.id} first, from ${from}, ${x},${y}`
                if (id === null && real !== null) { mute.push(`${say}: on ${real}`); continue }
                assert.equal(id, real, say)
                if (id !== null) given.set(id, (given.get(id) ?? 0) + 1)
              }
            }
          }
          const all = Array.from({ length: own.ways }, (_, i) => `a:${own.id}.${i + 1}`).concat(side < 0 && ways === 3 ? [...(dx === 0 ? ['a:J1.4'] : []), 'a:J1.5', 'a:J1.6'] : [])
          assert.deepEqual([...given.keys()].sort(), all.sort(), `${dx} ${dy} ${ways}, on the face of ${own.id}`)
          const said = [...given.values()].reduce((a, b) => a + b, 0)
          assert.ok(said > 8 * mute.length, `${dx} ${dy}: ${said} said on the face of ${own.id}, ${mute.length} not: ${mute.slice(0, 2)}`)
        }
      })
    }
  }
})

test('where two things are drawn in one place, each of another way, neither is said: three strips one over another, and housings wider than what there is between two pins', async () => {
  // Each one its own connector, as the G, V and S of a servo board: their elbows are drawn all three in one place.
  const strip = (id: string, z: number): Connector => ({ ...GAP, id, family: 'header-2.54', at: [0, -30, z], out: [0, -1, 0] })
  const [g, w, s] = [strip('G', 1.27), strip('V', 3.81), strip('S', 6.35)]
  for (const ks of [[g, w, s], [s, w, g], [w, s, g]]) {
    await show(wired(boardWith(...ks), ks[0]!, []), (v) => {
      only(1)
      const [alone, wrong, both] = [new Set<string>(), [] as string[], { n: 0 }]
      for (const from of [[0.1, 1, 0.35], [-0.5, 1, 0.6]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(0, -20, 3), from, 45)
        const seenAt = sight(v)
        for (let x = 200; x < 1000; x += 7) {
          for (let y = 100; y < 700; y += 7) {
            const at = seenAt(x, y)?.at
            // The back of the legs: over the middle strip, only the upper one has any.
            if (!at || Math.abs(at.y + 30 - 10.36) > 0.02 || at.z < 0.1 || Math.abs(at.z - 3.81) < 0.4) continue
            const said = v.at(x, y)
            if (at.z > 3.81) { if (said?.kind === 'pin') { if (said.id === `a:S.${nearestTo(s, at)}`) alone.add(said.id); else wrong.push(said.id) } continue }
            both.n++
            if (said?.kind === 'pin') wrong.push(`${at.toArray()}: ${said.id}`)
          }
        }
      }
      assert.deepEqual(wrong.slice(0, 5), [], `${wrong.length}`)
      assert.ok(alone.size === 4 && both.n > 60, `${[...alone]}, ${both.n}`)
    })
  }
  const close: Connector = { ...GAP, id: 'J6', family: 'header-2.0', ways: 5, at: [0, 0, 8.5], pitch_mm: 2 }
  for (const used of [[], [1, 2, 3, 4, 5]]) {
    await show(wired(boardWith(close), close, used), (v) => {
      const t = tally()
      for (const from of [[0, -1, 0.5], [0.4, -0.8, 1], [0, 1, 0.7]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(...close.at), from, 45)
        const seenAt = sight(v)
        for (let x = 300; x < 900; x += 9) {
          for (let y = 150; y < 650; y += 9) {
            const seen = seenAt(x, y)
            // Its plastic, or its duponts: the way whose contact is beside what is touched.
            if (!seen || seen.number !== (used.length ? 2 + 5 + 1 : 1) || (used.length ? seen.at.z < 3 : seen.at.z < 0.1 || seen.at.z > 2.4) || Math.abs(Math.abs(seen.at.y) - 1.25) > 0.02) continue
            only(seen.number)
            ask(v, t, x, y, close, nearestTo(close, seen.at), used.length > 0, `${used.length} from ${from}`)
          }
        }
      }
      assert.deepEqual(t.wrong.slice(0, 5), [], `${t.wrong.length}`)
      assert.ok(t.right > 4 * t.unsaid && t.given.size === 5, `${t.right} said, ${t.unsaid} not; of ${[...t.given.keys()]}`)
    })
  }
})

test('the ring of a pin of another component does not take the place of the contact that is before it, with its plug or without it', async () => {
  const k: Connector = { ...GAP, id: 'J', family: 'header-2.54', ways: 6, at: [0, 0, 8.5] }
  for (const used of [[], [1, 2, 3, 4, 5, 6]]) {
    const o = wired(boardWith(k), k, used)
    // The same board again, under the first one and a little to a side; or beside it, and lower.
    for (const place of [[-0.5, -0.6, -20], [-0.4, -14.2, -6]] as Vec3[]) {
      o.design.components[2] = { ...o.design.components[0]!, id: 'low', position_mm: place }
      await show(o, (v) => {
        const front = used.length ? inside(v).drawn.size + used.length + 1 : 1
        let [over, near, clear] = [0, 0, 0]
        for (let way = 1; way <= 6; way++) {
          const ring = `low:J.${way}`
          v.select({ kind: 'pin', id: ring }, { components: new Set(['low']), pins: new Set([ring]), nets: new Set(), wires: new Set() })
          for (let of = 1; of <= 6; of++) {
            const target = contact(k, of).setZ(used.length ? 8 : 8.4)
            const away = contact(k, of).sub(contact(k, way).add(new THREE.Vector3(...place))).normalize()
            for (const [a, b] of [[0.01, 0], [0, 0.03], [-0.04, -0.02], [0.1, 0.05]] as const) {
              lookFrom(v, target, [away.x + a, away.y + b, away.z], 70)
              const seen = sight(v)(600, 400)
              const [p, q] = [v.whereIs(`a:J.${of}`)!, v.whereIs(ring)!]
              const off = Math.hypot(q.x - 600, q.y - 400)
              if (off > 12) continue
              only(seen?.number ?? 0)
              const said = v.at(600, 400)
              if (seen?.number === front && seen.at.distanceTo(contact(k, of)) < 6 && nearestTo(k, seen.at) === of && Math.hypot(p.x - 600, p.y - 400) < 40) {
                assert.deepEqual(said, { kind: 'pin', id: `a:J.${of}` }, `${used.length} at ${place}: on ${of}, ${off.toFixed(1)} px from the ring of ${ring}`)
                if (off < 8) over++
                else clear++
              }
              // The ring is seen through its own board, and through the one that is before it: where there is no contact, it is what is meant.
              only(1)
              const bare = sight(v)(q.x, q.y)
              if (bare?.number === 1 && Math.abs(bare.at.z) < 1e-3 && Math.abs(bare.at.y) > 2.6) { near++; assert.deepEqual(v.at(q.x, q.y), { kind: 'pin', id: ring }) }
            }
          }
        }
        assert.ok(over >= 6, `${used.length} at ${place}: ${over} on a ring, ${clear} beside, ${near} on the board`)
      })
    }
  }
})

test('a wire is drawn alike whichever of its ends its path is written from: at rest, taken apart, twisted, and when it is framed', async () => {
  const [plug, pads]: Connector[] = [{ ...GAP, id: 'J', family: 'JST-XH', ways: 3, at: [0, 0, 7], pitch_mm: 2.5 }, { ...GAP, id: 'P', ways: 3, at: [0, 12, 0] }]
  const part = boardWith(plug!, pads!)
  const far = new THREE.Vector3(60, 0, 0)
  const mesh = (x: number) => ({ posiciones: Float32Array.from([x, 0, 0, x + 10, 0, 0, x, 10, 0]) }) as Parameters<WiringViewer['mechanics']>[0][number]['mesh']
  // What is seen of the cables, point by point, however the wires are written; and where the camera goes to see one.
  const seen = async (back: readonly number[], twist: boolean): Promise<{ rest: number[][]; apart: number[][]; ends: number; eye: number[]; said: unknown }> => {
    const o = wired(part, plug!, [])
    const base = o.design.components[0]!
    o.design.components = [{ ...base, body: 'low' }, { ...base, id: 'b', position_mm: far.toArray(), body: 'high' }]
    o.design.cables = twist ? [{ id: 'c', name: text, function: 'can', twisted: true }] : []
    o.design.wires = [1, 2, 3].map((way, i): Wire => {
      const [from, to] = [contact(plug!, way), contact(pads!, way).add(far)]
      const path = [from, from.clone().add(new THREE.Vector3(0, 0, 20 + i)), new THREE.Vector3(30, 6 + i, 25), to.clone().add(new THREE.Vector3(0, 0, 20 + i)), to].map((p) => p.toArray() as Vec3)
      return { id: `w${way}`, net: 'n', from: `a:J.${way}`, to: `b:P.${way}`, cable: twist && way < 3 ? 'c' : null, awg: 26, colour: null, d_mm: 1.2, path_mm: back.includes(way) ? path.reverse() : path }
    })
    const v = new WiringViewer(host())
    try {
      const { said } = await v.open(o, () => Promise.reject(new Error('no file')))
      await v.mechanics([{ id: 'low', mesh: mesh(0), placement: null }, { id: 'high', mesh: mesh(200), placement: null }])
      const cables = (): { p: THREE.Vector3; row: number }[] => {
        let its: { p: THREE.Vector3; row: number }[] = []
        inside(v).numbers.traverse((q) => { if (q instanceof THREE.Mesh && (q as Numbered).material.uniforms.uTable) { const { position, index } = shownBy(q as Numbered); its = Array.from(index, (i) => ({ p: new THREE.Vector3().fromArray(position, i * 3), row: q.geometry.attributes.wire!.getX(i) })) } })
        return its
      }
      // The rings of a tube begin at another side of it if it is gone over the other way: it is where they are that counts, and not each of their points.
      const boxes = (points: { p: THREE.Vector3 }[]): number[][] => [...new Set(points.map(({ p }) => p.toArray().map((x) => Math.round(x / 4)).join()))].sort().map((id) => id.split(',').map(Number))
      const rest = boxes(cables())
      v.explode(1)
      nextFrame()
      const points = cables()
      const ends = Math.max(...o.design.wires.flatMap((w, i) => [w.from, w.to].map((id) => { const p = (v as unknown as { pinAt(id: string): THREE.Vector3 }).pinAt(id); return Math.min(...points.filter((q) => q.row === i).map((q) => q.p.distanceTo(p))) })))
      v.fit({ kind: 'wire', id: 'w2' })
      return { rest, apart: boxes(points), ends, eye: inside(v).camera.position.toArray(), said }
    } finally {
      v.destroy()
    }
  }
  for (const twist of [false, true]) {
    const asIs = await seen([], twist)
    assert.ok(asIs.ends < 0.7, `${asIs.ends}`)
    for (const back of [[1], [2], [1, 2, 3]]) {
      const other = await seen(back, twist)
      const say = `${twist ? 'twisted' : 'loose'}, ${back} written from the other end`
      assert.ok(other.ends < 0.7, `${say}: taken apart, an end is ${other.ends.toFixed(1)} mm from its contact`)
      other.eye.forEach((x, i) => assert.ok(Math.abs(x - asIs.eye[i]!) < 0.01, `${say}: framed from ${other.eye}, and not from ${asIs.eye}`))
      const has = (all: number[][], [x, y, z]: number[]): boolean => all.some(([a, b, c]) => Math.max(Math.abs(a! - x!), Math.abs(b! - y!), Math.abs(c! - z!)) <= 1)
      for (const how of ['rest', 'apart'] as const) assert.deepEqual([...asIs[how].filter((p) => !has(other[how], p)), ...other[how].filter((p) => !has(asIs[how], p))], [], `${say}, ${how}`)
      assert.deepEqual(other.said, asIs.said)
    }
  }
})

test('the two pads for an XT60 of the OpenRB are seen and pointed at from both faces, by their copper and by the wall of their hole', async () => {
  const part = partOf('openrb-150')
  const k = part.connectors.find((x) => x.id === 'J5')!
  await show(wired(part, k, []), (v) => {
    only(1)
    for (const side of [1, -1]) {
      const [copper, bore] = [tally(), tally()]
      for (const from of [[0, 0.02, side], [0.5, 0.4, side]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(-24.26, 0, side > 0 ? 0 : -1.6), from, 45)
        const seenAt = sight(v)
        for (let x = 450; x < 750; x += 7) {
          for (let y = 150; y < 650; y += 7) {
            const at = seenAt(x, y)?.at
            if (!at) continue
            const way = nearestTo(k, at)
            const off = Math.hypot(at.x - contact(k, way).x, at.y - contact(k, way).y)
            if (Math.abs(at.z - (side > 0 ? 0 : -1.6)) < 1e-3 && off > 1.51 && off < 1.98) ask(v, copper, x, y, k, way, false, `copper from ${from}`)
            else if (at.z < -0.01 && at.z > -1.59 && off < 1.51 && off > 1.45) ask(v, bore, x, y, k, way, false, `hole from ${from}`)
          }
        }
      }
      for (const [t, what] of [[copper, 'copper'], [bore, 'hole']] as const) {
        assert.deepEqual(t.wrong, [])
        assert.ok(t.right > 25 && t.right > 6 * t.unsaid && t.given.size === 2, `${what}, side ${side}: ${t.right} said, ${t.unsaid} not; of ${[...t.given.keys()]}`)
      }
    }
    // The wall of its hole is all that it has of the board: the edge beside it, and the holes for the screws, are of nobody.
    let edge = 0
    for (const [target, from] of [[[-33, 0, -0.8], [-1, 0.2, 0.15]], [[-33, 0, -0.8], [-1, -0.5, -0.4]]] as [Vec3, Vec3][]) {
      lookFrom(v, new THREE.Vector3(...target), from, 40)
      const seenAt = sight(v)
      for (let x = 200; x < 1000; x += 13) {
        for (let y = 380; y < 420; y += 4) {
          const at = seenAt(x, y)?.at
          if (!at || at.z > -0.1 || at.z < -1.5 || Math.hypot(at.x + 24.26, Math.abs(at.y) - 3.6) < 2) continue
          assert.deepEqual(v.at(x, y), { kind: 'component', id: 'a' }, `the edge, at ${at.toArray()}`)
          edge++
        }
      }
    }
    assert.ok(edge > 60, `${edge}`)
  })
})

test('of an empty JST, the way is said on its contacts and on the walls of its housing beside each one, as deep as it goes: standing or lying, drawn by the page or with the solid of its maker', async () => {
  // How deep the housing of each one goes, lying (the sheets of JST), and how high its contacts are then, as in the parts of the library.
  for (const [family, pitch_mm, deep, high] of [['JST-SH', 1, 4.25, 1.45], ['JST-GH', 1.25, 4.05, 1.3], ['JST-ZH', 1.5, 6, 2.45], ['JST-PH', 2, 7.6, 3.2], ['JST-EH', 2.5, 8.2, 2.1], ['JST-XH', 2.5, 11.5, 3.4]] as const) {
    for (const [lies, theirs] of [[true, false], [true, true], [false, family === 'JST-GH' || family === 'JST-EH']]) {
      const k: Connector = lies ? { ...GAP, family, at: [0, -5, high], out: [0, -1, 0], along: [theirs ? -1 : 1, 0, 0], pitch_mm } : { ...GAP, family, at: [0, 0, 7], pitch_mm }
      const [out, along] = [k.out, k.along].map((u) => new THREE.Vector3(...u)) as [THREE.Vector3, THREE.Vector3]
      const across = out.clone().cross(along)
      const run = (v: WiringViewer): void => {
        only(1)
        const its = new Map<string, Tally>()
        let board = 0
        for (const from of lies ? [[0.05, -1, 0.1], [0.4, -1, 0.9], [0, 0.05, 1], [-0.5, 1, 1]] : [[0, 0.05, 1], [0.3, 1, 0.5], [-0.3, -1, 0.5]]) {
          lookFrom(v, new THREE.Vector3(...k.at).addScaledVector(out, -3), from as Vec3, 30)
          const seenAt = sight(v)
          for (let x = 252; x < 950; x += 11) {
            for (let y = 102; y < 700; y += 11) {
              const at = seenAt(x, y)?.at
              if (!at) continue
              // The face of the board around it is not of it: on the solid of a maker, it is only known by where it is.
              if (theirs && Math.abs(at.z) < 1e-3) { board++; assert.notEqual(v.at(x, y)?.kind, 'pin', `${family}, on the board, at ${at.toArray()}`) }
              if (at.z < 0.05) continue
              const way = nearestTo(k, at)
              const p = at.clone().sub(contact(k, way))
              const behind = -p.dot(out)
              // Well beside it, and not in what goes on behind its housing.
              if (Math.abs(p.dot(along)) > 0.3 * pitch_mm || (lies && behind > deep)) continue
              const what = Math.max(Math.abs(p.dot(across)), Math.abs(p.dot(along))) < 0.33 ? 'contact' : `${p.dot(across) > 0 ? 'upper' : 'lower'} wall, ${behind < (lies ? deep : 7) / 2 ? 'before' : 'behind'}`
              if (!its.has(what)) its.set(what, tally())
              ask(v, its.get(what)!, x, y, k, way, false, `${what} from ${from}`)
            }
          }
        }
        const where = `${family} ${lies ? 'lying' : 'standing'}, ${theirs ? 'of its maker' : 'of the page'}`
        assert.ok(its.has('contact') && its.size >= 4 && (!theirs || board > 100), `${where}: ${[...its.keys()]}, ${board}`)
        for (const [what, t] of its) {
          assert.deepEqual(t.wrong, [])
          assert.ok(t.right >= 8 * t.unsaid, `${where}, ${what}: ${t.right} said, ${t.unsaid} not`)
        }
      }
      await (theirs ? showSolid(boardWith(k), run) : show(wired(boardWith(k), k, []), run))
    }
  }
})

test('beside something whose way nobody knows, the way of what is touched is said all the same: up to where it ends', async () => {
  const k: Connector = { ...GAP, family: 'JST-XH', at: [0, 0, 7], pitch_mm: 2.5 }
  await show(wired(boardWith(k), k, []), (v) => {
    only(1)
    lookFrom(v, new THREE.Vector3(0, 0, 4), [0, -1, 0.05], 40)
    const seenAt = sight(v)
    const px = 40 * Math.tan(THREE.MathUtils.degToRad(inside(v).camera.fov / 2)) / 400 // mm of a pixel there
    // Past the last contact its housing goes on, and is of none: the way ends half a pitch from it.
    const said = { inside: [0, 0], outside: [0, 0] }
    for (let x = 100; x < 1100; x++) {
      for (let y = 380; y < 440; y += 6) {
        const at = seenAt(x, y)?.at
        if (!at || at.z < 0.5 || at.y > -1) continue
        const past = Math.abs(at.x) - 5
        if (Math.abs(past) > 1.4 * px || Math.abs(past) < 0.05 * px) continue
        const now = v.at(x, y)
        const its = said[past < 0 ? 'inside' : 'outside']
        its[1]!++
        if (now?.kind === 'pin') { assert.equal(now.id, `a:A.${at.x < 0 ? 1 : 4}`); its[0]!++ } else assert.deepEqual(now, { kind: 'component', id: 'a', connector: 'A' })
      }
    }
    assert.ok(said.inside[1]! >= 12 && said.inside[0] === said.inside[1] && said.outside[1]! >= 12 && said.outside[0] === 0, JSON.stringify(said))
  })
})

test('with the camera in a connector, or so near that it cuts it, the name is that of the one that is seen behind it, and with none there, none', async () => {
  // One before the other, 20 mm apart, and the camera in the housing of the first one, or 0.1 mm before it, that is nearer than what the camera cuts.
  const [near, far]: Connector[] = [{ ...GAP, id: 'J2', family: 'JST-XH', at: [0, -12, 7], pitch_mm: 2.5 }, { ...GAP, id: 'J3', family: 'JST-XH', at: [0, 12, 7], pitch_mm: 2.5 }]
  for (const ks of [[near!, far!], [far!, near!]]) {
    await show(wired(boardWith(...ks), near!, []), (v) => {
      only(1)
      const wall = -12 - 3.4 // the side of the housing of the first one that is whole: 5.75 mm thick, 2.35 of them on the side of its latch (sheet of the XH)
      for (const [y, what] of [[wall + 0.3, 'in its wall'], [wall - 0.1, 'before it']] as const) {
        const [seen, none] = [{ J3: 0, other: [] as string[] }, { n: 0, said: [] as string[] }]
        lookFrom(v, new THREE.Vector3(0, y + 20, 3.4), [0, -1, 0], 20)
        const { camera } = inside(v)
        assert.ok(Math.abs(camera.position.y - y) < 1e-6 && camera.near > 0.3, `${camera.position.y}, ${camera.near}`)
        for (let px = 40; px < 1200; px += 40) {
          for (let py = 20; py < 800; py += 30) {
            const { ray } = through(camera, px, py)
            // Where it gets to the front of the second one, and if it goes over it all.
            const at = ray.at((12 - 3.4 - y) / ray.direction.y, new THREE.Vector3())
            const now = v.at(px, py)
            assert.notEqual(now?.kind, 'pin')
            const name = now?.kind === 'component' ? now.connector ?? null : null
            if (Math.abs(at.x) > 4) continue // through the opening of the first one: at its sides, what is seen are its own flaps, from inside
            if (at.z > 0.5 && at.z < 5) { if (name === 'J3') seen.J3++; else seen.other.push(`${name} at ${px},${py}`) } else if (at.z > 8.5) { none.n++; if (name !== null) none.said.push(`${name} at ${px},${py}`) }
          }
        }
        assert.ok(seen.J3 > 20 && seen.other.length === 0, `${what}: J3 ${seen.J3} times, and ${seen.other.length} not: ${seen.other.slice(0, 3)}`)
        assert.ok(none.n > 20 && none.said.length === 0, `${what}: of ${none.n} over it all, ${none.said.length} say one: ${none.said.slice(0, 3)}`)
      }
    })
  }
})

test('a dupont says its way up to its coloured end, that is of the same one', async () => {
  const k: Connector = { ...GAP, family: 'header-2.54', at: [0, 0, 8.5] }
  await show(wired(boardWith(k), k, [1, 2, 3, 4]), (v) => {
    const { drawn } = inside(v)
    const [plug, given] = [drawn.size + 4 + 1, new Map<number, number>()]
    for (const from of [[0, -1, 0.02], [0, 1, 0.3]] as Vec3[]) {
      lookFrom(v, new THREE.Vector3(0, 0, 16), from, 45)
      const seenAt = sight(v)
      for (let x = 300; x < 900; x += 9) {
        let above = 0
        for (let y = 100; y < 700; y++) {
          // The last point of its housing before that end, that is of its wire: the tip of the pointer (1.5 px) is on the two.
          const [seen, before] = [seenAt(x, y), above]
          above = seen?.number ?? 0
          if (seen?.number !== plug || before <= drawn.size || before >= plug) continue
          const way = nearestTo(k, seen.at)
          if (Math.abs(seen.at.x - contact(k, way).x) > 0.9) continue
          only(plug)
          const said = v.at(x, y)
          assert.deepEqual([said?.kind, said?.id], ['pin', `a:A.${way}`], `from ${from}, ${x},${y}`)
          one(given, way)
        }
      }
    }
    assert.ok(given.size === 4 && [...given.values()].every((n) => n >= 4), `${[...given]}`)
  })
})

test('a housing that two rows share says only which connector it is, empty or with its plug: it is not known of which row each side is', async () => {
  const k: Connector = { ...GAP, family: 'JST-XH', ways: 6, rows: 2, at: [0, 0, 7], pitch_mm: 2.5 }
  for (const used of [[], [1, 2, 3, 4, 5, 6]]) {
    await show(wired(boardWith(k), k, used), (v) => {
      let n = 0
      for (const from of [[0, 0.05, 1], [0.3, 1, 0.5], [-0.3, -1, 0.5]] as Vec3[]) {
        lookFrom(v, new THREE.Vector3(...k.at), from, 40)
        const seenAt = sight(v)
        for (let x = 300; x < 900; x += 13) {
          for (let y = 100; y < 700; y += 13) {
            const seen = seenAt(x, y)
            if (seen?.number !== (used.length ? 2 + 6 + 1 : 1) || seen.at.z < 0.1) continue
            only(seen.number)
            assert.deepEqual(v.at(x, y), { kind: 'component', id: 'a', connector: 'A' }, `${used.length} from ${from}, ${x},${y}`)
            n++
          }
        }
      }
      assert.ok(n > 100, `${n}`)
    })
  }
})

test('the plastic around each pin of a strip is of that pin, standing or lying, with one row or with two', async () => {
  for (const [rows, lies] of [[1, false], [2, false], [1, true], [2, true]] as const) {
    const k: Connector = { ...GAP, family: 'header-2.54', ways: 4 * rows, rows, ...(lies ? { at: [0, -5, rows === 2 ? 2.54 : 1.27], out: [0, -1, 0] } : { at: [0, 0, 8.5] }) }
    const [out, along] = [k.out, k.along].map((u) => new THREE.Vector3(...u)) as [THREE.Vector3, THREE.Vector3]
    const across = out.clone().cross(along)
    await show(wired(boardWith(k), k, []), (v) => {
      only(1)
      const t = tally()
      for (const from of lies ? [[0.3, -0.6, 1], [-0.3, 0.6, 1], [0.2, -1, 0.3]] : [[0.3, -1, 0.5], [-0.3, 1, 0.5], [0.05, 0.1, 1]]) {
        lookFrom(v, lies ? new THREE.Vector3(0, 2.2, 1.27) : new THREE.Vector3(0, 0, 1.2), from as Vec3, 35)
        const seenAt = sight(v)
        for (let x = 252; x < 950; x += 9) {
          for (let y = 102; y < 700; y += 9) {
            const at = seenAt(x, y)?.at
            if (!at || at.z < 0.05) continue
            const behind = -at.clone().sub(new THREE.Vector3(...k.at)).dot(out)
            // It begins 6 mm behind the tips of a strip that lies, and it is 2.54 mm thick; in one that stands, it is on the board.
            if (lies ? behind < 6.05 || behind > 8.5 : at.z > 2.4) continue
            const real = Array.from({ length: k.ways }, (_, i) => i + 1).find((way) => { const d = at.clone().sub(contact(k, way)); return Math.max(Math.abs(d.dot(along)), Math.abs(d.dot(across))) < 1.265 })
            const pin = real !== undefined && at.clone().sub(contact(k, real)).projectOnPlane(out).length() < 0.5
            if (real !== undefined && !pin) ask(v, t, x, y, k, real, false, `${rows} rows, ${lies ? 'lying' : 'standing'}, from ${from}`)
          }
        }
      }
      assert.deepEqual(t.wrong.slice(0, 5), [], `${t.wrong.length}`)
      // What is on the line between two of them is of the two: there it is not said.
      assert.ok(t.right > 4 * t.unsaid && t.right > 100 && missed(t).length === 0, `${rows} rows, ${lies ? 'lying' : 'standing'}: ${t.right} said, ${t.unsaid} not; missing ${missed(t)}`)
    })
  }
})

test('on the solid of a maker, a bare pad is round too: at the corners around it there is no way', async () => {
  for (const [k, radius] of [[{ ...GAP }, 0.94], [{ ...GAP, ways: 2, pitch_mm: 7.2, pad_mm: 4 }, 2]] as [Connector, number][]) {
    await showSolid(boardWith(k), (v) => {
      only(1)
      lookFrom(v, new THREE.Vector3(...k.at), [0, -0.02, 1], 25)
      const seenAt = sight(v)
      const [on, corner] = [{ n: 0, said: 0 }, { n: 0, said: [] as string[] }]
      for (let x = 252; x < 950; x += 4) {
        for (let y = 252; y < 550; y += 4) {
          const at = seenAt(x, y)?.at
          if (!at) continue
          const way = nearestTo(k, at)
          const d = at.clone().sub(contact(k, way))
          const [off, wide] = [Math.hypot(d.x, d.y), Math.max(Math.abs(d.x), Math.abs(d.y))]
          const now = v.at(x, y)
          if (off < radius - 0.1) { on.n++; if (now?.kind === 'pin') { assert.equal(now.id, `a:A.${way}`); on.said++ } } else if (off > radius + 0.1 && wide < radius) { corner.n++; if (now?.kind === 'pin') corner.said.push(`${now.id}, ${off.toFixed(2)} mm from it`) }
        }
      }
      assert.ok(on.n > 100 && on.said === on.n, JSON.stringify(on))
      assert.ok(corner.n > 20 && corner.said.length === 0, `${corner.n}: ${corner.said.slice(0, 3)}`)
    })
  }
})

test('bare pads whose wire leaves along the lower face are of that face, as those of J5 of the OpenRB: with others just over them, each face says its own', async () => {
  const above: Connector = { ...GAP, id: 'J1' }
  const below: Connector = { ...GAP, id: 'J2', at: [0, 0, -1.6], out: [0, -1, 0] }
  for (const ks of [[above, below], [below, above]]) {
    await show(wired(boardWith(...ks), above, []), (v) => {
      only(1)
      for (const [k, z] of [[above, 1], [below, -1]] as const) {
        for (let way = 1; way <= 4; way++) {
          for (const [dx, dy] of [[0, 0], [0.6, 0], [0, -0.6], [-0.5, 0.4]] as const) {
            const foot = contact(k, way)
            lookFrom(v, foot, [0, 0.02, z], 40)
            const at = foot.clone().add(new THREE.Vector3(dx, dy, 0)).project(inside(v).camera)
            const said = v.at((at.x + 1) * 600, (1 - at.y) * 400)
            assert.deepEqual([said?.kind, said?.id], ['pin', `a:${k.id}.${way}`], `${ks[0]!.id} first, ${dx},${dy} from ${way}`)
          }
        }
      }
    })
  }
})

test('on the solid of a maker, the face of the board that is seen at the cut corners of an XT is of none of its ways', async () => {
  const part = partOf('mjpower-ss')
  const k = part.connectors.find((x) => x.id === 'P5')!
  await showSolid(part, (v) => {
    only(1)
    const [board, body] = [{ n: 0, said: [] as string[] }, tally()]
    lookFrom(v, new THREE.Vector3(...k.at), [0.2, -0.6, 1], 45)
    const seenAt = sight(v)
    for (let x = 452; x < 750; x += 6) {
      for (let y = 202; y < 700; y += 6) {
        const at = seenAt(x, y)?.at
        if (!at) continue
        const p = at.clone().sub(contact(k, nearestTo(k, at)))
        if (Math.max(Math.abs(p.x), Math.abs(p.y)) > 2.45) continue
        if (Math.abs(at.z) < 1e-3) { board.n++; const now = v.at(x, y); if (now?.kind === 'pin') board.said.push(`${now.id} at ${at.toArray().map((a) => a.toFixed(2))}`) } else if (at.z > 0.5) ask(v, body, x, y, k, nearestTo(k, at), false, 'its body')
      }
    }
    assert.ok(board.n > 8 && board.said.length === 0, `${board.said.length} of ${board.n}: ${board.said.slice(0, 4)}`)
    assert.deepEqual(body.wrong, [])
    assert.ok(body.given.size === 2 && body.right > 60, `${body.right} said`)
  })
})
