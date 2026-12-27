// What the drawing of a part says of it: which pole is the ground, where pin 1 is, which end is the plus, what colour a wire is. A drawing that
// says another thing than its data sends a wire to the wrong place. What is compared with here are the drawings of the makers and of KiCad.

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as THREE from 'three'
import { painted, Element } from '../webgl-double.ts'
import { drawBoard, paintFace } from '../../src/electronics/three/board.ts'
import { drawCables, MOST, pointsToWind, shareOf, traced, turnsOf } from '../../src/electronics/three/cables.ts'
import { approximate, drawPlug, drawSocket, gripOf, groundOf, unkeyed, unshaped } from '../../src/electronics/three/connectors.ts'
import { drawPackage } from '../../src/electronics/three/packages.ts'
import { cableNumbers, cablePaint, cableShadow, Shared } from '../../src/electronics/three/paint.ts'
import { mouthOf, wayAt } from '../../src/electronics/three/places.ts'
import { readModel } from '../../src/electronics/three/model.ts'
import { Solid } from '../../src/electronics/three/solid.ts'
import { canWrite, textStrokes } from '../../src/electronics/three/strokes.ts'
import type { Connector, Design, Part, Placed, Vec2, Vec3 } from '../../src/electronics/types.ts'

const LIBRARY = new URL('../../../workers/talos_trabajadores/electronics/library/', import.meta.url)
const libraryPart = (id: string): Part => JSON.parse(readFileSync(new URL(`${id}.json`, LIBRARY), 'utf8')) as Part
const near = (a: number, b: number, by = 1e-6, say = ''): void => assert.ok(Math.abs(a - b) <= by, `${say} ${a} ≠ ${b}`)
const at = (s: Solid, v: number): Vec3 => [s.position[v * 3]!, s.position[v * 3 + 1]!, s.position[v * 3 + 2]!]
/** The middle of what is painted with a colour. */
function middleOf(s: Solid, colour: string, from = 0): Vec3 {
  const c = new THREE.Color(colour)
  const [sum, n] = [[0, 0, 0] as Vec3, { all: 0 }]
  for (let v = from; v < s.vertices; v++) {
    if ([c.r, c.g, c.b].some((x, i) => Math.abs(s.colour[v * 3 + i]! - x) > 1e-6)) continue
    at(s, v).forEach((x, i) => { sum[i]! += x })
    n.all++
  }
  assert.ok(n.all > 0, `nothing of ${colour}`)
  return sum.map((x) => x / n.all) as Vec3
}
const xt = (o: Partial<Connector> = {}): Connector => ({ id: 'J1', family: 'XT60', ways: 2, rows: 1, at: [0, 0, 4], out: [1, 0, 0], along: [0, 1, 0], pitch_mm: 7.2, ...o })
const poles = (...functions: string[]): Pick<Part, 'pins'> => ({ pins: functions.map((f, i) => ({ id: `J1.${i + 1}`, name: f === 'ground' ? 'GND' : 'V+', function: f })) as Part['pins'] })
const ends = (k: Connector, awg: number | null = 12): Parameters<typeof drawPlug>[2] => Array.from({ length: k.ways }, (_, i) => ({ way: i + 1, d: 2, awg, owner: i + 1, straight: 9 }))
/** On which side of X an outline has its two corners cut: 1, -1, or 0 on none. */
function cut(points: readonly Vec2[]): number {
  const wide = Math.max(...points.map(([x]) => Math.abs(x)))
  const [left, right] = [-1, 1].map((side) => Math.max(...points.filter(([x]) => x * side > wide - 0.15).map(([, y]) => Math.abs(y)))) as [number, number]
  return Math.abs(left - right) < 0.5 ? 0 : right < left ? 1 : -1
}
const flat = (s: Solid): Vec2[] => Array.from({ length: s.vertices }, (_, v) => at(s, v).slice(0, 2) as Vec2)
/** What is in the hole of a socket: its floor is the only thing painted so dark. */
function hole(s: Solid): Vec2[] {
  const c = new THREE.Color('#2a2208')
  return flat(s).filter((_, v) => Math.abs(s.colour[v * 3]! - c.r) < 1e-6)
}

// KiCad: AMASS_XT60-M, XT30U-M and XT30UPB-F have their corners cut on the side of pad 1, and pad 1 is «-»; in the XT60PW-M and the XT90PW-M it is
// «-» too. In the library, as in the names of mjbots, way 1 is the plus. The part says it, and not the number.
test('an XT has its corners cut on the way that its part says is ground, whichever number it has', () => {
  for (const family of ['XT30', 'XT60', 'XT90']) {
    for (const [functions, ground] of [[['power', 'ground'], 2], [['ground', 'power'], 1]] as const) {
      const k = xt({ family })
      assert.equal(groundOf(poles(...functions), k), ground)
      const side = Math.sign(wayAt(k, ground)[0])
      const plug = new Solid()
      drawPlug(plug, k, ends(k), 0, null, ground)
      assert.equal(cut(flat(plug)), side, `${family} ${functions}: its plug`)
      for (const flip of [false, true]) {
        const socket = new Solid()
        drawSocket(socket, k, 4, true, flip, ground)
        assert.equal(cut(hole(socket)), flip ? -side : side, `${family} ${functions}: the hole of its socket${flip ? ', turned' : ''}`)
      }
    }
  }
})

test('an XT whose ground is not known is drawn without a polarity, and that is said', () => {
  const k = xt()
  for (const part of [poles('power', 'power'), poles('ground', 'ground'), poles()]) {
    assert.equal(unkeyed(part, k), 'unkeyed')
    const plug = new Solid()
    drawPlug(plug, k, ends(k), 0, null, groundOf(part, k))
    assert.equal(cut(flat(plug)), 0)
  }
  assert.equal(unkeyed(poles('ground', 'power'), k), null)
  assert.equal(unkeyed(poles(), { ...k, family: 'JST-PH' }), null)
  // With its ground said, but not two ways in a row: its part is not to blame. It is drawn without corners all the same, and that is said too.
  for (const [part, o] of [[poles('ground', 'power', 'power', 'power'), { ways: 4 }], [poles('ground', 'power'), { rows: 2 }], [poles('ground'), { ways: 1 }]] as [Pick<Part, 'pins'>, Partial<Connector>][]) {
    const other = xt(o)
    assert.equal(unkeyed(part, other), 'unpaired', JSON.stringify(o))
    const plug = new Solid()
    drawPlug(plug, other, ends(other), 0, null, groundOf(part, other))
    assert.equal(cut(flat(plug)), 0)
  }
})

test('the board and the cables draw an XT with the pole that its part says, and not with that of its number', () => {
  const board = { ...libraryPart('moteus-c1').board!, placed: [] }
  for (const [functions, ground] of [[['power', 'ground'], 2], [['ground', 'power'], 1]] as const) {
    for (const out of [[1, 0, 0], [0, 0, 1]] as Vec3[]) {
      const say = `the ground is way ${ground}, out ${out}`
      const k = xt({ family: 'XT30', pitch_mm: 5, at: [0, 0, out[2] ? 9 : 2.5], out })
      const part = { ...libraryPart('moteus-c1'), id: 'one', connectors: [k], shapes: [], board, ...poles(...functions) } as Part
      // What is in the solid of the board is the socket as it is drawn alone with that pole: all its points, in their place.
      const [there, alone] = [drawBoard(part, board).solid, new Solid()]
      alone.placed(mouthOf(k), () => drawSocket(alone, k, k.at[2], out[2] === 0, false, ground))
      const has = new Set(Array.from({ length: there.vertices }, (_, v) => at(there, v).map((x) => Math.round(x * 1e3)).join()))
      const lost = Array.from({ length: alone.vertices }, (_, v) => at(alone, v)).filter((p) => !has.has(p.map((x) => Math.round(x * 1e3)).join()))
      assert.equal(lost.length, 0, `${say}: ${lost.length} points of its socket are not as they should`)
      const d = bundle(2, { on: 'J' })
      d.components.forEach((c) => { c.part = 'one' })
      d.wires.forEach((w, i) => { w.from = `a:J1.${i + 1}`; w.to = `b:J1.${i + 1}` })
      const c = drawCables(d, { one: part })
      assert.equal(c.plugs.length, 2)
      const plug = c.solid.index.slice(c.plugs[0]!.from * 3, c.plugs[0]!.until * 3).map((v) => new THREE.Vector3(...at(c.solid, v)).applyMatrix4(mouthOf(k).invert())).map((p): Vec2 => [p.x, p.y])
      assert.equal(cut(plug), Math.sign(wayAt(k, ground)[0]), `${say}: the corners of its plug`)
    }
  }
})

test('the plug of a JST is the right way up in its housing, on either side of the board', () => {
  for (const [side, out, along] of [[1, [0, -1, 0], [1, 0, 0]], [1, [0, -1, 0], [-1, 0, 0]], [-1, [0, -1, 0], [1, 0, 0]], [1, [1, 0, 0], [0, 1, 0]]] as [number, Vec3, Vec3][]) {
    const k = xt({ family: 'JST-PH', ways: 3, pitch_mm: 2, at: [0, 0, side * 2.75], out, along })
    const s = new Solid()
    s.placed(mouthOf(k), () => drawPlug(s, k, ends(k), 0, null, null))
    // The ridge that goes in the gap of the upper wall of its housing comes out 2.08 mm, and nothing else ends there: it is on the side away from the board.
    const ridge = Array.from({ length: s.vertices }, (_, v) => at(s, v)).filter((p) => Math.abs(p[0] * out[0] + p[1] * out[1] - 2.08) < 1e-6).map((p) => (p[2] - k.at[2]) * side)
    assert.ok(ridge.length > 0 && ridge.every((z) => z > 0.5), `${out} ${along} ${side}: ${ridge}`)
  }
})

test('a way is taken hold of where its contact is', () => {
  for (const family of ['JST-GH', 'XT60', 'pads', 'usb-c', 'header-2.54']) for (const way of [1, 2]) near(gripOf(xt({ family }), way).at[0], wayAt(xt({ family }), way)[0], 1e-9, family)
})

test('the sleeve of a crimped terminal has the colour of its gauge, and grey if nobody has said it', () => {
  const k = xt({ family: 'screw' })
  for (const [awg, colour] of [[10, '#d8b02a'], [12, '#d8b02a'], [14, '#2c62b8'], [16, '#2c62b8'], [18, '#c8323a'], [22, '#c8323a'], [null, '#8d9096']] as const) {
    const s = new Solid()
    drawPlug(s, k, ends(k, awg), 0, null, null)
    middleOf(s, colour)
  }
})

test('the ring of a dupont and the solder of a pad are of their own wire, and the housing is of nobody', () => {
  const k = xt({ family: 'header-2.54', pitch_mm: 2.54, out: [0, 0, 1], along: [1, 0, 0] })
  const s = new Solid()
  drawPlug(s, k, ends(k), 9, 8.5, null)
  const top = Math.max(...Array.from({ length: s.vertices }, (_, v) => at(s, v)[2]))
  const rings = new Set(Array.from({ length: s.vertices }, (_, v) => v).filter((v) => at(s, v)[2] > top - 0.01).map((v) => `${s.wire[v]} ${Math.sign(at(s, v)[0])}`))
  assert.deepEqual([...rings].sort(), ['1 -1', '2 1'])
})

// PinHeader_1x03_P2.54mm_Horizontal of KiCad: its pads 10.04 mm behind its tips, and its plastic from 6 to 8.54.
test('a header that lies on the board has its pins along it, and goes down into its pads behind', () => {
  const k = xt({ family: 'header-2.54', ways: 3, pitch_mm: 2.54 })
  const s = new Solid()
  const feet = drawSocket(s, k, 1.27, true, false, null)
  assert.deepEqual(feet.map((f) => [f.x, f.z]), [[-2.54, -10.04], [0, -10.04], [2.54, -10.04]])
  const [ys, zs] = [1, 2].map((i) => Array.from({ length: s.vertices }, (_, v) => at(s, v)[i]!)) as [number[], number[]]
  near(Math.min(...zs), -10.36, 1e-6); near(Math.max(...zs), 0, 1e-6)
  near(Math.min(...ys), -1.27, 1e-6); near(Math.max(...ys), 1.26, 1e-6)
})

// ---------------------------------------------------------------- what is soldered

const put = (name: string, size_mm: Vec3, value = ''): { s: Solid; pads: ReturnType<typeof drawPackage> } => { const s = new Solid(); return { s, pads: drawPackage(s, { package: name, size_mm, value }) } }
const LASER = '#77797e'

test('the dot of pin 1 is beside pin 1: up on the left, and down in the relay whose legs come out below', () => {
  for (const [name, size] of [['SOIC-8', [3.9, 4.9, 1.6]], ['QFN-48', [7, 7, 0.8]], ['SMD-4', [2, 1.45, 1.4]]] as [string, Vec3][]) {
    const { s, pads } = put(name, size)
    const [x, y] = middleOf(s, LASER)
    // The first of a QFN is the one under its middle.
    const one = name === 'QFN-48' ? { x: -1, y: 1 } : pads[0]!
    assert.deepEqual([Math.sign(x), Math.sign(y)], [Math.sign(one.x), Math.sign(one.y)], name)
  }
})

// The TLP3317 of the mjcanfd-usb-1x (U3, on its lower side): its pad 1 is at (-0.65, -1.40) of its middle in fdcanusb.kicad_pcb.
test('the dash of pin 1 that is printed on the board is at the same corner', () => {
  const part = libraryPart('mjcanfd-usb-1x')
  const chip = part.board!.placed.find((p) => p.package === 'SMD-4')!
  for (const [name, down] of [['SMD-4', true], ['SOIC-8', false]] as const) {
    const alone: Part = { ...part, connectors: [], shapes: [], board: { ...part.board!, placed: [{ ...chip, ref: '', package: name, at: [0, 0], rotation: 0, size_mm: name === 'SMD-4' ? chip.size_mm : [3.9, 4.9, 1.6] }] } }
    const marks = drawBoard(alone, alone.board!).faces.find((f) => f.side === chip.side)!.marks.filter((m) => m.of)
    assert.equal(marks.length, 1, name)
    const [x, y] = marks[0]!.line[0]!
    assert.ok(x < 0 && y < 0 === down, `${name}: ${x}, ${y}`)
  }
})

// Pad 1 is the plus and is on the left, with the two corners of the foot cut on that side (CP_Elec_6.3x5.8 and CP_EIA-3528-21 of KiCad). In the
// photo of the Pololu D36V50F5, the mark of the minus is on the side of the foot whose corners are whole.
test('a capacitor has its minus on the right and its plus on the left, and a diode its cathode on the left', () => {
  const can = put('CAP-CAN', [6.6, 6.6, 5.8]).s
  const top = Array.from({ length: can.vertices }, (_, v) => at(can, v)).filter(([, , z]) => Math.abs(z - (5.8 - 0.012)) < 1e-6)
  assert.ok(top.length > 0 && top.every(([x]) => x > 1), 'the mark of the minus')
  assert.equal(cut(Array.from({ length: can.vertices }, (_, v) => at(can, v)).filter(([, , z]) => z < 1e-6).map(([x, y]) => [x, y])), -1, 'its foot')
  const tantalum = put('CAP-TANT', [3.5, 2.8, 1.91]).s
  assert.ok(middleOf(tantalum, '#8a4b1f')[0] < -0.9, 'the band of the plus')
  for (const name of ['SOD-123', 'SMB']) assert.ok(middleOf(put(name, [3.8, 1.6, 1.25]).s, '#cfd1d4')[0] < -0.5, name)
  assert.throws(() => middleOf(tantalum, '#cfd1d4'), 'a second band, of a diode')
})

// Where the end that is told apart looks to on the real board, in the axes of the library. Pololu 4091: photo of its product page (the pins along its left
// are our -Y): the minus of its two cans and the tab of its transistor. OpenRB-150: silkscreens of its gerbers, rev. B: the «+» of TC1 and the bar of D1, D3
// and D4. `packages.ts` puts, before turning them, the plus, the cathode and the tab where KiCad does.
const REAL_ENDS: [string, string, Vec2, Vec2][] = [ // part, reference, where that end is with rotation 0, where it is on the real board
  ['pololu-4091-d36v50f5', 'C1', [1, 0], [1, 0]], ['pololu-4091-d36v50f5', 'C2', [1, 0], [0, 1]], ['pololu-4091-d36v50f5', 'Q1', [0, 1], [-1, 0]],
  ['openrb-150', 'TC1', [-1, 0], [1, 0]], ['openrb-150', 'D1', [-1, 0], [1, 0]], ['openrb-150', 'D3', [-1, 0], [0, 1]], ['openrb-150', 'D4', [-1, 0], [0, 1]],
]
test('the parts with polarity of the library are turned as on the real board', () => {
  const wrong = REAL_ENDS.flatMap(([id, ref, [x, y], real]) => {
    const p = libraryPart(id).board!.placed.find((q) => q.ref === ref)!
    const [c, n] = [Math.cos(THREE.MathUtils.degToRad(p.rotation)), Math.sin(THREE.MathUtils.degToRad(p.rotation))]
    const flip = p.side === 'bottom' ? -1 : 1
    const drawn: Vec2 = [x * c - y * flip * n, x * n + y * flip * c]
    return drawn[0] * real[0] + drawn[1] * real[1] > 0.99 ? [] : [`${id} ${ref}: ${p.rotation}`]
  })
  assert.deepEqual(wrong, [])
})

test('a light whose value says nothing is a light all the same', () => {
  for (const value of ['', ' ', '\n', 'LED']) assert.equal(put('LED0603', [1.6, 0.8, 0.6], value).pads.length, 2)
})

test('a package that asks for a million legs is a block, and not minutes of work', () => {
  for (const name of ['SOIC-90000000', 'QFN-90000000', 'LQFP-90000000', 'DFN-90000000']) assert.deepEqual(put(name, [6, 6, 1]).pads, [], name)
  assert.equal(put('LQFP-208', [28, 28, 1.4]).pads.length, 208)
  assert.equal(put('C1206', [3.2, 1.6, 1]).pads.length, 2)
})

test('what is under a board is turned as it is seen from above, and its pin 1 is where it is seen from below', () => {
  const part = libraryPart('moteus-c1')
  const chip: Placed = { ref: 'U9', package: 'SOIC-8', value: '', at: [5, 3], rotation: 90, side: 'bottom', size_mm: [3.9, 4.9, 1.6] }
  const face = drawBoard({ ...part, connectors: [], shapes: [] }, { ...part.board!, placed: [chip] }).faces[1]!
  const one = put('SOIC-8', chip.size_mm).pads[0]!
  // Turned over, it is at (x, -y); and a quarter of a turn counter-clockwise from above takes (x, y) to (-y, x).
  near(face.pads[0]!.x, 5 + one.y)
  near(-face.pads[0]!.y, 3 + one.x)
})

test('a board is printed the right way up, and what has no drawing here is written with the letters of the computer', () => {
  const part = libraryPart('moteus-c1')
  const face = { ...drawBoard({ ...part, connectors: [], shapes: [] }, { ...part.board!, placed: [], holes: [] }).faces[0]!, marks: [], shades: [], pads: [{ x: 0, y: 15, w: 1, h: 1 }], patch: null }
  const print = (text: string): { to: number[]; written: string[]; height: number } => {
    const canvas = new Element()
    painted.length = 0
    paintFace({ ...face, labels: text === '' ? [] : [{ text, at: [0, 15], turn: 0, height: 1, rect: [-2, 14, 2, 16] }] }, canvas as unknown as HTMLCanvasElement)
    return { to: painted.filter((p) => p.name === 'translate').map((p) => p.args[1] as number), written: painted.filter((p) => p.name === 'fillText').map((p) => p.args[0] as string), height: canvas.height }
  }
  const pad = print('')
  assert.ok(pad.to.length > 0 && pad.to.every((y) => y < pad.height / 4), 'what is up on the board is up on its picture')
  assert.deepEqual(print('U1 °±@[μ]').written, [])
  assert.deepEqual(print('Плата').written, ['Плата'])
  for (const c of '°±@[]|;"μµΩ−') assert.ok(canWrite(c), c)
  assert.ok(!canWrite('電') && !canWrite('constructor電'))
  assert.deepEqual(textStrokes('μ', 1), textStrokes('u', 1))
  // On a chip there is nowhere to write them: it goes without a name, and not with boxes.
  assert.equal(put('SOIC-8', [3.9, 4.9, 1.6], '電電').s.triangles, put('SOIC-8', [3.9, 4.9, 1.6]).s.triangles)
})

test('the names of a board find their place in a time that does not hang the page, however high its parts and big it is', () => {
  const part = libraryPart('moteus-c1')
  const sheet = (half: number): Vec2[] => [[-half, -half], [half, -half], [half, half], [-half, half]]
  const chips = (high: number): Placed[] => Array.from({ length: 300 }, (_, i) => ({ ref: `U${i}`, package: 'ZIP', value: '', at: [(i % 18) * 8.5 - 72, Math.floor(i / 18) * 9 - 72], rotation: 0, side: 'top', size_mm: [6, 6, high] }))
  for (const [half, high] of [[80, 12], [80, 1e8], [1e8, 12]] as const) {
    const since = performance.now()
    drawBoard({ ...part, name: 'Backplane of the arm, revision 3', connectors: [], shapes: [] }, { ...part.board!, holes: [], outline: sheet(half), placed: chips(high) })
    assert.ok(performance.now() - since < 8000, `${half} mm, parts of ${high}: ${performance.now() - since} ms`)
  }
})

// ---------------------------------------------------------------- the wires

const small: Part = { ...libraryPart('moteus-c1'), id: 'small', board: null, shapes: [], connectors: [xt({ id: 'P', family: 'pads', at: [0, 0, 0], out: [0, 0, 1], along: [1, 0, 0], ways: 4, pitch_mm: 2.54 }), xt({ id: 'J', family: 'JST-PH', at: [0, 0, 0], out: [0, 0, 1], along: [1, 0, 0], ways: 4, pitch_mm: 2 })] }
const text = { en: '', es: '' }
/** Wires that go up 100 mm side by side, from a connector of `a` to the same one of `b`. */
const bundle = (n: number, o: { twisted?: boolean; d?: number; long?: number; on?: 'P' | 'J' } = {}): Design => ({
  format: 'talos-electronics/1', id: 'x', name: text, description: text, built: false, assembly: null,
  components: ['a', 'b'].map((id, i) => ({ id, part: 'small', label: text, position_mm: [0, 0, i * (o.long ?? 100)], rotation: i ? [[1, 0, 0], [0, -1, 0], [0, 0, -1]] : [[1, 0, 0], [0, 1, 0], [0, 0, 1]], body: null, settings: {} })),
  nets: [{ id: 'n', name: 'n', function: 'can', voltage_v: null, pins: [] }], cables: [{ id: 'c', name: text, function: 'can', twisted: o.twisted ?? false }],
  wires: Array.from({ length: n }, (_, i) => ({ id: `w${i + 1}`, net: 'n', from: `a:${o.on ?? 'P'}.${i + 1}`, to: `b:${o.on ?? 'P'}.${i + 1}`, cable: 'c', awg: 26, colour: null, d_mm: o.d ?? 1.3, path_mm: [[(i - 1.5) * 2.54, 0, 0], [(i - 1.5) * 2.54, 0, o.long ?? 100]] })),
})
const cables = (d: Design): ReturnType<typeof drawCables> => drawCables(d, { small })

test('a wire that has not been traced does not take the others with it, and it is said', () => {
  for (const twisted of [true, false]) {
    for (const path of [[[0, 0, 0], [0, 0, 0]], [[0, 0, 0]], []] as Vec3[][]) {
      const d = bundle(3, { twisted })
      d.wires[1]!.path_mm = path
      const c = cables(d)
      assert.deepEqual(c.wires.map((w) => w.length > 99), [true, false, true])
      assert.deepEqual(c.said, [{ why: 'untraced', kind: 'wire', id: 'w2' }])
      assert.ok(c.solid.position.every(Number.isFinite))
      assert.equal(c.wires[0]!.length > 100.5, twisted, 'the two that are traced are wound around each other')
    }
  }
  // Points that go forward by less than a hair, one after another, are still a path.
  assert.equal(traced(Array.from({ length: 5001 }, (_, i): Vec3 => [i * 5e-5, 0, 0])).length > 1000, true)
})

test('a cable too long or too thin to be drawn wound is drawn as its path says, and it is said', () => {
  for (const o of [{ d: 0.0013, long: 300 }, { d: 0.013, long: 300 }, { long: 100_000 }]) {
    const c = cables(bundle(2, { ...o, twisted: true }))
    assert.deepEqual(c.said, [{ why: 'untwisted', kind: 'cable', id: 'c' }])
    near(c.wires[0]!.length, o.long, o.long * 1e-6)
  }
  // Three metres of the wire of a CAN bus are not too long.
  const bus = cables(bundle(2, { twisted: true, long: 3000 }))
  assert.deepEqual(bus.said, [])
  assert.ok(bus.wires[0]!.length > 3010)
  assert.equal(pointsToWind([[[0, 0, 0], [0, 0, 100]], [[0, 0, 0], [0, 0, 100]]], 10), 2 * 260)
})

test('a twisted pair is drawn twisted whichever end each of its wires is written from, and if it cannot be, it is said', () => {
  const asIs = cables(bundle(2, { twisted: true }))
  const swap = (d: Design, i: number): Design => { const w = d.wires[i]!; [w.from, w.to] = [w.to, w.from]; w.path_mm.reverse(); return d }
  for (const i of [0, 1]) {
    const c = cables(swap(bundle(2, { twisted: true }), i))
    assert.deepEqual(c.said, [])
    // Wound around each other as many times as when both are written the same way, and each one still goes from its own end to its own end.
    c.wires.forEach((w, j) => near(w.length, asIs.wires[j]!.length, 0.5, `wire ${j + 1}, with ${i + 1} written the other way`))
    assert.ok(c.wires.every((w) => w.length > 100.5))
    assert.deepEqual([c.wires[i]!.from, c.wires[i]!.to], [`b:P.${i + 1}`, `a:P.${i + 1}`])
    assert.equal(c.plugs.length, 2)
    // Each one begins where its `from` is and ends where its `to` is: taken apart, each end goes with the part that is there.
    c.wires.forEach((w, j) => {
      const its = Array.from({ length: c.solid.vertices }, (_, v) => v).filter((v) => c.solid.wire[v] === j)
      const [first, last] = [its.filter((v) => c.solid.along[v]! < 1), its.filter((v) => c.solid.along[v]! > w.length - 1)].map((some) => some.map((v) => at(c.solid, v)[2])) as [number[], number[]]
      const [from, to] = [w.from, w.to].map((id) => (id.startsWith('a:') ? 0 : 100)) as [number, number]
      assert.ok(first.length > 10 && last.length > 10 && first.every((z) => Math.abs(z - from) < 2) && last.every((z) => Math.abs(z - to) < 2), `wire ${j + 1}, with ${i + 1} written the other way`)
    })
  }
  // From a component to itself there is no first end by its name: it is that which is nearer.
  const loop = bundle(2, { twisted: true })
  loop.wires.forEach((w, i) => { w.to = `a:P.${i + 3}`; w.path_mm = [[i * 2, 0, 0], [i * 2, 0, 60], [40 + i * 2, 0, 60], [40 + i * 2, 0, 0]] })
  swap(loop, 1)
  assert.deepEqual(cables(loop).said, [])
  assert.ok(cables(loop).wires.every((w) => w.length > 158 && w.length < 175), `${cables(loop).wires.map((w) => w.length)}`)
  // One that goes to another place cannot be wound with the rest from end to end.
  const astray = bundle(2, { twisted: true })
  astray.components.push({ ...astray.components[1]!, id: 'z', position_mm: [50, 0, 100] })
  astray.wires[1]!.to = 'z:P.2'
  astray.wires[1]!.path_mm = [[1, 0, 0], [50, 0, 100]]
  assert.deepEqual(cables(astray).said, [{ why: 'untwisted', kind: 'cable', id: 'c' }])
})

test('the points of a design have a limit: the long wires are drawn with fewer, and that is said', () => {
  assert.equal(shareOf([10, 20, 30], 100), Infinity)
  assert.equal(shareOf([10, 1000, 1000], 210), 100)
  const d = bundle(3)
  d.wires[2]!.path_mm = Array.from({ length: 150_000 }, (_, i): Vec3 => [5, Math.sin(i / 50), i / 1000])
  const c = cables(d)
  assert.deepEqual(c.said, [{ why: 'thinned', kind: 'wire', id: 'w3' }])
  assert.ok(c.solid.vertices < (MOST.lines + 1000) * 11, `${c.solid.vertices}`)
  near(c.wires[0]!.length, 100, 1e-6)
  // Its bends are made round after that, with more points in each one: they are counted again.
  const coils = bundle(2)
  coils.wires.forEach((w, j) => { w.path_mm = Array.from({ length: 10_000 }, (_, i): Vec3 => [j * 40 + 8 * Math.cos(i * 0.52), 8 * Math.sin(i * 0.52), i * 0.3]) })
  const round = cables(coils)
  assert.deepEqual(round.said, [{ why: 'thinned', kind: 'wire', id: 'w1' }, { why: 'thinned', kind: 'wire', id: 'w2' }])
  assert.ok(round.solid.vertices < (MOST.lines + 1000) * 11, `${round.solid.vertices}`)
})

test('the turns of two long wires are counted without comparing all with all', () => {
  const helix = (n: number, from: number): Vec3[] => Array.from({ length: n }, (_, i) => { const a = from + (2 * Math.PI * 40 * i) / (n - 1); return [Math.cos(a), Math.sin(a), (800 * i) / (n - 1)] })
  const all = turnsOf(helix(900, 0), helix(900, Math.PI))
  assert.ok(all > 38)
  near(turnsOf(helix(4000, 0), helix(4000, Math.PI)), all, 0.1)
  near(turnsOf(helix(1500, 0), helix(9000, Math.PI)), all, 0.1)
})

test('each wire is painted as itself, and is bare only where it is soldered', () => {
  for (const [on, bare] of [['P', true], ['J', false]] as const) {
    const c = cables(bundle(3, { on }))
    for (const [row, x] of [[0, -3.81], [1, -1.27], [2, 1.27]] as const) {
      const mine = Array.from({ length: c.solid.vertices }, (_, v) => v).filter((v) => c.solid.wire[v] === row && at(c.solid, v)[2] > 10 && at(c.solid, v)[2] < 101)
      assert.ok(mine.length > 10 && mine.every((v) => Math.abs(at(c.solid, v)[0] - x) < 1.2), `${on} ${row}`)
    }
    const copper = new THREE.Color('#d8a06a')
    const ends = Array.from({ length: c.solid.vertices }, (_, v) => v).filter((v) => Math.abs(c.solid.colour[v * 3]! - copper.r) < 1e-6 && Math.abs(c.solid.colour[v * 3 + 2]! - copper.b) < 1e-6).map((v) => at(c.solid, v)[2])
    assert.equal(ends.some((z) => z < 2), bare, `${on}: at its start`)
    assert.equal(ends.some((z) => z > 98), bare, `${on}: at its end`)
  }
})

test('a wire that is hidden is neither seen, nor gives a shadow, nor is pointed at', () => {
  const shared = new Shared()
  const chunks = ['common', 'begin_vertex', 'project_vertex'].map((c) => `#include <${c}>`).join('\n')
  const pixels = ['common', 'color_fragment', 'roughnessmap_fragment', 'metalnessmap_fragment', 'opaque_fragment'].map((c) => `#include <${c}>`).join('\n')
  const sources = [cablePaint(shared), cableShadow(shared)].map((m) => {
    const s = { uniforms: {}, vertexShader: chunks, fragmentShader: pixels }
    m.onBeforeCompile(s as Parameters<typeof m.onBeforeCompile>[0], undefined as never)
    return s.vertexShader.slice(s.vertexShader.indexOf('#include <project_vertex>'))
  })
  for (const s of [...sources, cableNumbers(shared, 1).vertexShader]) assert.match(s, /rowOf\(1\)\.y < 0\.5\s*(\)|\?)[^;]*vec4\(2\.0, 2\.0, 2\.0, 0\.0\)/)
})

test('something that fails half way leaves nothing of itself, and the rest goes on in its place, of its own wire, end and way', () => {
  const s = new Solid()
  const k = { c: [1, 1, 1] as Vec3, rough: 1, metal: 0, tint: 0 }
  const all = (): number[][] => [s.position, s.index, s.wire, s.along, s.ways, s.normal, s.colour, s.finish]
  s.of(3, () => {
    s.run = 9
    s.box([0, 0, 0], [1, 1, 1], 0, k)
    const before = JSON.stringify(all())
    assert.equal(s.attempt(() => s.moved(5, 5, 5, () => { s.owner = 7; s.run = 40; s.of(2, () => { s.box([0, 0, 0], [1, 1, 1], 0, k); throw new Error('no') }) })), false)
    assert.equal(JSON.stringify(all()), before)
    assert.equal(s.attempt(() => s.box([0, 0, 0], [1, 1, 1], 0, k)), true)
  })
  assert.deepEqual(s.position.slice(s.position.length / 2), s.position.slice(0, s.position.length / 2))
  assert.ok(s.wire.every((o) => o === 0) && s.along.every((x) => x === 9))
  assert.deepEqual(s.ways, Array.from({ length: s.triangles }, () => 3))
})

// ---------------------------------------------------------------- what nobody has drawn

test('a connector without a body in the drawing nor in its part is said, and also which shapes follow no drawing', () => {
  const box: Part['shapes'][number] = { kind: 'box', at: [0, 0, 0], size_mm: [4, 4, 4], radius_mm: 0, colour: '#000000', metal: false }
  const board = libraryPart('moteus-c1').board
  const k = xt({ family: 'Molex-PicoBlade', at: [2, 0, 0] })
  assert.ok(unshaped(k, { board, shapes: [] }) && !unshaped(k, { board, shapes: [box] }))
  // What is beside it, or before it, is not its body: that goes back from its mouth.
  for (const at of [[6, 0, 0], [2, 4, 0], [2, 0, 3], [-2, 0, 0]] as Vec3[]) assert.ok(unshaped({ ...k, at }, { board, shapes: [box] }), `${at}`)
  // A USB-C that stands up has only its mouth drawn; the one that lies on the board, all of it.
  const usb = xt({ family: 'usb-c', at: [0, 0, 6] })
  assert.ok(!unshaped(usb, { board, shapes: [] }) && unshaped({ ...usb, out: [0, 0, 1] }, { board, shapes: [] }))
  assert.ok(!unshaped({ ...usb, out: [0, 0, 1] }, { board, shapes: [{ ...box, at: [0, 0, 3], size_mm: [9, 3.2, 6] }] }))
  assert.ok(!unshaped(xt(), { board, shapes: [] }) && unshaped(xt(), { board: null, shapes: [] }))
  assert.ok(!unshaped({ ...k, family: 'pads' }, { board, shapes: [] }) && !unshaped({ ...k, family: 'leads' }, { board: null, shapes: [] }))
  for (const id of ['moteus-c1', 'mjpower-ss', 'mjcanfd-usb-1x', 'openrb-150', 'raspberry-pi-5', 'raspberry-pi-zero-2-w', 'pololu-4091-d36v50f5', 'can-terminator-ph3', 'xl330-m288-t', 'tattu-funfly-6s-1300', 'nkk-s821', 'schneider-xb5as8442']) {
    const part = libraryPart(id)
    assert.deepEqual(part.connectors.filter((c) => unshaped(c, part) || unkeyed(part, c)).map((c) => c.id), [], id)
  }
  assert.deepEqual(['screw', 'usb-a', 'usb-c', 'XT60', 'XT30', 'JST-PH'].filter((family) => approximate(xt({ family }))), ['screw', 'usb-a', 'XT60'])
})

test('a bare pad is as big as its part says, on the two faces and around its hole, that is plated; without it, as before', () => {
  const part = libraryPart('openrb-150')
  const j5 = part.connectors.find((k) => k.id === 'J5')!
  const its = (p: Part): { side: string; w: number; h: number; hole: number | undefined; at: Vec2 }[] =>
    drawBoard(p, p.board!).faces.flatMap((f) => f.pads.filter((q) => q.of?.k.id === 'J5').map((q) => ({ side: f.side, w: q.w, h: q.h, hole: q.hole, at: [q.x, f.side === 'top' ? q.y : -q.y] as Vec2 })))
  const now = its(part)
  assert.deepEqual(now.map((q) => [q.side, q.w, q.h, q.hole]), [['top', 4, 4, 3], ['top', 4, 4, 3], ['bottom', 4, 4, 3], ['bottom', 4, 4, 3]])
  for (const q of now) near(q.at[0], -24.26, 1e-6)
  assert.deepEqual(now.map((q) => Math.round(q.at[1] * 100) / 100).sort((a, b) => a - b), [-3.59, -3.59, 3.61, 3.61])
  // The wall of its two holes is plated, and it was not when nobody had said how big they are.
  const gold = (p: Part): number => { const { solid } = drawBoard(p, p.board!); const c = new THREE.Color('#e3bd62'); return Array.from({ length: solid.vertices }, (_, v) => v).filter((v) => { const [x, y, z] = at(solid, v); return Math.abs(solid.colour[v * 3]! - c.r) < 1e-6 && Math.abs(Math.hypot(x + 24.26, Math.abs(y - 0.01) - 3.6) - 1.5) < 0.01 && z <= 0 }).length }
  const { pad_mm: _, hole_mm: __, ...before } = j5
  const old = { ...part, connectors: part.connectors.map((k) => (k.id === 'J5' ? before : k)) }
  assert.ok(gold(part) > 0 && gold(old) === 0)
  assert.deepEqual(its(old).map((q) => [q.w, q.hole]), Array.from({ length: 4 }, () => [1.9, 1]))
})

test('the pieces of a .glb are each in its place, with the colour of their material', async () => {
  // A triangle, 3 to one side in a node that is 10 up.
  const bin = Buffer.from(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]).buffer)
  const json = Buffer.from(JSON.stringify({
    asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ translation: [0, 0, 10], children: [1] }, { mesh: 0, translation: [3, 0, 0] }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, material: 0 }] }], materials: [{ pbrMetallicRoughness: { baseColorFactor: [1, 0, 0, 1], metallicFactor: 0 } }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [1, 1, 0] }], bufferViews: [{ buffer: 0, byteLength: 36 }], buffers: [{ byteLength: 36 }],
  }))
  const text = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, ' ')])
  const words = (...n: number[]): Buffer => Buffer.from(new Uint32Array(n).buffer)
  const glb = Buffer.concat([words(0x46546c67, 2, 28 + text.length + bin.length, text.length, 0x4e4f534a), text, words(bin.length, 0x004e4942), bin])
  const s = new Solid()
  ;(await readModel(new Uint8Array(glb).buffer))(s)
  assert.deepEqual(Array.from({ length: s.vertices }, (_, v) => at(s, v).map((x) => Math.round(x * 1e4) / 1e4)), [[3, 0, 10], [4, 0, 10], [3, 1, 10]])
  near(middleOf(s, '#ff0000')[2], 10)
})
