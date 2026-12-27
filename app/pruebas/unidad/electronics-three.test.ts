// What is worked out before drawing the electronics in 3D: solids that are closed and look outwards, the legs of each package, letters that
// step on nothing, wires that do not wring, and the order that keeps the glass clean. What is seen is looked at in a browser.

import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import test from 'node:test'
import * as THREE from 'three'
import { drawBoard, faceGeometry, meet, placeLabel, sideFrame, within, type BoardDrawn } from '../../src/electronics/three/board.ts'
import { drawCables, drawTube, framesOf, smoothed, straightRun, turnsOf, twisted } from '../../src/electronics/three/cables.ts'
import { colourOf, FUNCTION_COLOURS, FUNCTIONS, inkOn, own } from '../../src/electronics/three/colours.ts'
import { creased } from '../../src/electronics/three/crease.ts'
import { Ghost, GHOST_MAX, GHOST_MIN, ORDER, skinOpacity } from '../../src/electronics/three/ghost.ts'
import { drawPlug, drawSocket, groundOf } from '../../src/electronics/three/connectors.ts'
import { bandsOf, drawResistor, isResistor } from '../../src/electronics/three/model.ts'
import { drawPackage } from '../../src/electronics/three/packages.ts'
import { boundsOf, frameOf, mouthOf, still, wayAt } from '../../src/electronics/three/places.ts'
import { circle, ink, plate, rounded, soften, Solid } from '../../src/electronics/three/solid.ts'
import { textLength, textStrokes } from '../../src/electronics/three/strokes.ts'
import type { Component, Connector, Design, Part, Vec2, Vec3 } from '../../src/electronics/types.ts'

const LIBRARY = new URL('../../../workers/talos_trabajadores/electronics/library/', import.meta.url)
const PARTS = readdirSync(LIBRARY).filter((f) => f.endsWith('.json')).map((f) => JSON.parse(readFileSync(new URL(f, LIBRARY), 'utf8')) as Part)
const K = ink('#808080', 0.5)
const near = (a: number, b: number, by = 1e-6, say = ''): void => assert.ok(Math.abs(a - b) <= by, `${say} ${a} ≠ ${b}`)
const dist = (a: Vec3, b: Vec3): number => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
const point = (s: Solid, v: number): THREE.Vector3 => new THREE.Vector3().fromArray(s.position, v * 3)

/** What a closed solid holds: negative if it is inside out. And how many triangles look the other way than their vertices say. */
function look(s: Solid): { volume: number; wrong: number; open: number } {
  let [volume, wrong] = [0, 0]
  const sides = new Map<string, number>()
  const key = (v: number): string => [0, 1, 2].map((i) => Math.round(s.position[v * 3 + i]! * 1e4)).join()
  for (let i = 0; i < s.index.length; i += 3) {
    const t = [0, 1, 2].map((j) => s.index[i + j]!) as [number, number, number]
    const [a, b, c] = t.map((v) => point(s, v)) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]
    const n = b.clone().sub(a).cross(c.clone().sub(a))
    volume += a.dot(b.clone().cross(c)) / 6
    if (n.length() < 1e-9) continue
    const said = t.reduce((sum, v) => sum.add(new THREE.Vector3().fromArray(s.normal, v * 3)), new THREE.Vector3())
    if (said.dot(n) <= 0) wrong++
    for (let j = 0; j < 3; j++) {
      const [p, q] = [key(t[j]!), key(t[(j + 1) % 3]!)]
      sides.set(`${p}|${q}`, (sides.get(`${p}|${q}`) ?? 0) + 1)
    }
  }
  let open = 0
  for (const [side, n] of sides) if (sides.get(side.split('|').reverse().join('|')) !== n) open++
  return { volume, wrong, open }
}

test('each solid is closed, looks outwards and holds what it should', () => {
  const one = (draw: (s: Solid) => void): ReturnType<typeof look> => { const s = new Solid(); draw(s); return look(s) }
  const cases: [string, (s: Solid) => void, number, number][] = [
    ['a box', (s) => s.box([1, 2, 3], [2, 3, 4], 0, K), 24, 1e-6],
    ['a box with its edges softened', (s) => s.box([1, 2, 3], [2, 3, 4], 0.2, K), 23.3, 0.5],
    ['a plate with a hole', (s) => s.prism([[-5, -5], [5, -5], [5, 5], [-5, 5]], 0, 2, 0, K, [circle(0, 0, 2, 64)]), 200 - 2 * Math.PI * 4, 0.1],
    ['a plate with its corners cut', (s) => s.prism(plate(10, 6, 1), 0, 2, 0.1, K), 2 * (60 - 2), 2],
    ['a round one', (s) => s.prism(rounded(10, 6, 2, 12), 0, 2, 0, K), 2 * (60 - (4 - Math.PI) * 4), 0.1],
    ['a cylinder', (s) => s.cylinder(2, 0, 5, 0.1, 96, K), Math.PI * 20, 0.4],
    ['a leg', (s) => s.strip([[0, 1], [1, 1], [1.5, 0.1], [2.5, 0.1]], 0.4, 0.2, K), 0.4 * 0.2 * (1 + Math.hypot(0.5, 0.9) + 1), 0.01],
    ['a wire', (s) => { drawTube(s, [[0, 0, 0], [5, 0, 0], [10, 0, 0]], 2, 48) }, Math.PI * 10, 0.2],
  ]
  for (const [name, draw, volume, by] of cases) {
    const l = one(draw)
    near(l.volume, volume, by, name)
    assert.equal(l.wrong, 0, `${name}: triangles that look inwards`)
    assert.equal(l.open, 0, `${name}: open sides`)
  }
  // Turned and moved, the same.
  const l = one((s) => s.placed(new THREE.Matrix4().makeRotationX(Math.PI).setPosition(3, 4, 5), () => s.box([0, 0, 0], [1, 2, 3], 0.1, K)))
  assert.ok(l.volume > 5.8 && l.wrong === 0)
})

test('letters: all on their grid, one after the other and centred', () => {
  for (const c of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-_./:()=%#·><*\',&?!~') {
    const lines = textStrokes(c, 6)
    assert.ok(lines.length > 0, c)
    for (const line of lines) {
      assert.ok(line.length >= 2, `${c}: a stroke of a point`)
      for (const [x, y] of line) assert.ok(Math.abs(x) <= 2.01 && Math.abs(y) <= 3.01 && Number.isFinite(x + y), `${c}: ${x}, ${y}`)
    }
  }
  const all = textStrokes('STM32G474', 1.2).flat().map(([x]) => x)
  near(Math.min(...all) + Math.max(...all), 0, 0.05)
  assert.ok(Math.max(...all) - Math.min(...all) <= textLength('STM32G474') * 1.2 + 1e-9)
  assert.deepEqual(textStrokes('µ', 1), textStrokes('u', 1))
  assert.equal(textStrokes('€', 1).length, 1) // one without a drawing is a box, and not a hole
})

test('each package has its legs, on the board and within its height', () => {
  const legs: [string, Vec3, number][] = [
    ['SOT-23-3', [2.8, 2.9, 1], 3], ['SOT-23-5', [1.6, 2.9, 1.1], 5], ['SOT-23-5', [2.9, 1.6, 1.1], 5], ['SOT-23-6', [3, 3, 1.1], 6], ['SOT-353', [2, 2, 1], 5], ['SOIC-8', [3.9, 4.9, 1.6], 8], ['MSOP-10', [3, 3, 1.1], 10],
    ['TSSOP-14', [6.4, 5.1, 1.1], 14], ['LQFP-64', [12, 12, 1.6], 64], ['LQFP-48', [7, 7, 1.6], 48], ['UFQFPN-48', [7, 7, 0.55], 49], ['QFN-40', [6, 6, 0.75], 41], ['DFN-8', [2, 2, 0.75], 9], ['C0402', [1, 0.5, 0.5], 2], ['R2512', [6.35, 3.2, 0.65], 2], ['D2PAK', [15.3, 10, 4.5], 3],
  ]
  for (const [name, size, pads] of legs) {
    const s = new Solid()
    assert.equal(drawPackage(s, { package: name, size_mm: size, value: 'X1' }).length, pads, name)
  }
  for (const part of PARTS) {
    for (const p of part.board?.placed ?? []) {
      const s = new Solid()
      const pads = drawPackage(s, p)
      const z = s.position.filter((_, i) => i % 3 === 2)
      const say = `${part.id} ${p.ref} ${p.package}`
      assert.ok(s.triangles > 0 && s.position.every(Number.isFinite) && pads.every((q) => q.w > 0 && q.h > 0), say)
      assert.ok(z.reduce((a, b) => Math.min(a, b), 0) > -0.12, `${say}: goes into the board`)
      assert.ok(z.reduce((a, b) => Math.max(a, b), 0) < p.size_mm[2] * 1.03 + 0.06, `${say}: over its height`)
      assert.ok(z.reduce((a, b) => Math.min(a, b), 9) < 0.13, `${say}: in the air`)
      assert.equal(look(s).wrong, 0, `${say}: triangles that look inwards`)
    }
  }
  // One that nobody has heard of is a block of its size.
  const s = new Solid()
  assert.deepEqual(drawPackage(s, { package: 'ZIP-99', size_mm: [4, 3, 2], value: '' }), [])
  near(look(s).volume, 24, 0.6)
})

test('pin 1 is up on the left, and the legs go down that side and up the other', () => {
  const s = new Solid()
  const pads = drawPackage(s, { package: 'SOIC-8', size_mm: [3.9, 4.9, 1.6], value: '' })
  const [one, four, five, eight] = [0, 3, 4, 7].map((i) => pads[i]!)
  assert.ok(one!.x < 0 && one!.y > 0 && four!.x < 0 && four!.y < 0 && five!.x > 0 && five!.y < 0 && eight!.x > 0 && eight!.y > 0)
})

const drawn = new Map<string, BoardDrawn>(PARTS.filter((p) => p.board).map((p) => [p.id, drawBoard(p, p.board!)]))

test('no letter steps on a part, on a pad, on another letter or out of the board', () => {
  let letters = 0
  for (const [id, b] of drawn) {
    for (const f of b.faces) {
      const all = [...f.labels, ...(f.patch ? [f.patch] : [])]
      letters += f.labels.length
      all.forEach((l, i) => {
        const say = `${id} ${f.side} ${l.text}`
        for (const m of all.slice(i + 1)) assert.ok(!meet(l.rect, m.rect), `${say} on ${m.text}`)
        // Two names side by side would be read as one: there is room between them.
        const [x0, y0, x1, y1] = l.rect
        if (l !== f.patch) for (const m of f.labels.slice(i + 1)) assert.ok(!meet([x0 - 0.4, y0 - 0.4, x1 + 0.4, y1 + 0.4], m.rect), `${say} next to ${m.text}`)
        // Nor on the parts, that are seen from above as big as they are.
        for (const q of f.shades) assert.ok(!meet(l.rect, [q.x - 0.4, q.y - 0.4, q.x + 0.4, q.y + 0.4]), `${say} on a part`)
        for (const mark of f.marks) for (const p of mark.line) assert.ok(!(p[0] > x0 && p[0] < x1 && p[1] > y0 && p[1] < y1), `${say} on a line`)
        for (const p of f.pads) assert.ok(!(p.x > l.rect[0] && p.x < l.rect[2] && p.y > l.rect[1] && p.y < l.rect[3]), `${say} on a pad`)
        for (const c of [[l.rect[0], l.rect[1]], [l.rect[2], l.rect[3]], [l.rect[0], l.rect[3]], [l.rect[2], l.rect[1]]] as Vec2[]) assert.ok(within(f.outline, c, 0), `${say} out of the board`)
      })
    }
  }
  assert.ok(letters > 100, `${letters}`)
  assert.equal(placeLabel('U1', [0, 0, 1, 1], [1], [0.34], () => false), null)
})

test('the name of a contact is clearly nearer to its own pad than to any other: whoever solders goes by it', () => {
  let read = 0
  for (const part of PARTS.filter((p) => p.board)) {
    const nameOf = (id: string): string => part.pins.find((q) => q.id === id)?.name.split(/[\s(/]/)[0] ?? ''
    for (const f of drawn.get(part.id)!.faces) {
      const pads = f.pads.flatMap((p) => (p.of ? [{ at: [p.x, p.y] as Vec2, id: `${p.of.k.id}.${p.of.way}` }] : []))
      for (const l of f.labels) {
        if (part.connectors.some((k) => k.id === l.text) || part.board!.placed.some((p) => p.ref === l.text)) continue
        const middle = (p: Vec2): number => Math.hypot(l.at[0] - p[0], l.at[1] - p[1])
        const edge = (p: Vec2): number => Math.hypot(Math.max(0, l.rect[0] - p[0], p[0] - l.rect[2]), Math.max(0, l.rect[1] - p[1], p[1] - l.rect[3]))
        const [mine, others] = [pads.filter((p) => nameOf(p.id) === l.text), pads.filter((p) => nameOf(p.id) !== l.text)]
        assert.ok(mine.length > 0, `${part.id} ${f.side}: «${l.text}» is the name of nothing there`)
        for (const far of [middle, edge]) {
          const own = Math.min(...mine.map((p) => far(p.at)))
          for (const p of others) assert.ok(far(p.at) > own + 0.15, `${part.id} ${f.side}: «${l.text}», ${own.toFixed(2)} mm from its own, and ${far(p.at).toFixed(2)} from ${p.id}, ${nameOf(p.id)}`)
        }
        read++
      }
    }
  }
  assert.ok(read >= 15, `${read}`)
})

test('a name is beside what it names, and no part stands before it for who reads it', () => {
  let read = 0
  for (const part of PARTS.filter((p) => p.board)) {
    for (const f of drawn.get(part.id)!.faces) {
      const flip = f.side === 'top' ? 1 : -1
      const placed = part.board!.placed.filter((p) => p.side === f.side)
      const boxes = placed.map((p) => {
        const [c, n] = [Math.abs(Math.cos(THREE.MathUtils.degToRad(p.rotation))), Math.abs(Math.sin(THREE.MathUtils.degToRad(p.rotation)))]
        const [w, h] = [(p.size_mm[0] * c + p.size_mm[1] * n) / 2, (p.size_mm[0] * n + p.size_mm[1] * c) / 2]
        const [x, y] = [p.at[0], p.at[1] * flip]
        return { ref: p.ref, rect: [x - w, y - h, x + w, y + h] as [number, number, number, number], high: p.size_mm[2] }
      })
      if (f.side === 'top') for (const s of part.shapes) if (s.kind === 'box' && s.at[2] + s.size_mm[2] / 2 > 0.1) boxes.push({ ref: 'a shape', rect: [s.at[0] - s.size_mm[0] / 2, s.at[1] - s.size_mm[1] / 2, s.at[0] + s.size_mm[0] / 2, s.at[1] + s.size_mm[1] / 2], high: s.at[2] + s.size_mm[2] / 2 })
      for (const l of f.labels) {
        const say = `${part.id} ${f.side} ${l.text}`
        // From its front and 36 degrees over the board: a millimetre of height hides 1.37 behind it.
        for (const b of boxes) {
          const [x0, y0, x1, y1] = b.rect
          assert.ok(!meet(l.rect, [x0, y0, x1, y1 + b.high * 1.37]), `${say} behind ${b.ref}`)
        }
        const mine = boxes.find((b) => b.ref === l.text)
        const k = part.connectors.find((q) => q.id === l.text)
        const far = (r: readonly number[]): number => Math.hypot(Math.max(0, r[0]! - l.rect[2], l.rect[0] - r[2]!), Math.max(0, r[1]! - l.rect[3], l.rect[1] - r[3]!))
        if (mine) assert.ok(far(mine.rect) < 3, `${say} is ${far(mine.rect)} mm from its part`)
        else if (k && /^(pads|header)/.test(k.family)) { // rows of contacts, that may have no body: their names went off to the middle of the board
          const pins = Array.from({ length: k.ways }, (_, i) => new THREE.Vector3(...wayAt(k, i + 1)).applyMatrix4(mouthOf(k)))
          const [xs, ys] = [pins.map((p) => p.x), pins.map((p) => p.y * flip)]
          const row = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
          assert.ok(far(row) < 5, `${say} is ${far(row)} mm from its row`)
          read++
        }
      }
    }
  }
  assert.ok(read >= 5, `${read}`)
})

test('the dash of pin 1 is printed beside its corner or not at all', () => {
  let read = 0
  for (const [id, d] of drawn) {
    for (const f of d.faces) {
      for (const m of f.marks.filter((q) => q.of)) {
        read++
        assert.ok(f.marks.some((q) => q.line === m.of), `${id} ${f.side}: a dash alone at ${m.line[0]}`)
      }
    }
  }
  assert.ok(read > 5, `${read}`)
})

test('the lower side is the same board turned over: its parts hang from it, and it is read from below', () => {
  const part = PARTS.find((p) => p.id === 'moteus-c1')!
  const b = drawn.get('moteus-c1')!
  const z = b.solid.position.filter((_, i) => i % 3 === 2)
  assert.ok(z.reduce((m, v) => Math.min(m, v), 0) < -b.thickness - 0.5)
  const chip = part.board!.placed.find((p) => p.side === 'bottom')!
  const at = new THREE.Vector3(chip.at[0], -chip.at[1], 0).applyMatrix4(sideFrame('bottom', b.thickness))
  near(at.x, chip.at[0]); near(at.y, chip.at[1]); near(at.z, -b.thickness)
  for (const f of b.faces) {
    const g = faceGeometry(f, b.thickness)
    const [n, p] = [g.getAttribute('normal'), g.getAttribute('position')]
    for (let i = 0; i < n.count; i++) {
      near(n.getZ(i), f.side === 'top' ? 1 : -1)
      near(p.getZ(i), f.side === 'top' ? 0 : -b.thickness)
    }
  }
})

test('where the ways of a connector are, as the program says', () => {
  const k: Connector = { id: 'J8', family: 'header-2.54', ways: 40, rows: 2, at: [-10, 24.5, 8.5], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 2.54 }
  const at = (way: number): number[] => new THREE.Vector3(...wayAt(k, way)).applyMatrix4(mouthOf(k)).toArray().map((v) => Number(v.toFixed(3)))
  assert.deepEqual(at(1), [-34.13, 23.23, 8.5])
  assert.deepEqual(at(2), [-34.13, 25.77, 8.5])
  assert.deepEqual(at(40), [14.13, 25.77, 8.5])
  const one: Connector = { ...k, rows: 1, ways: 3, at: [0, 0, 0], out: [0, -1, 0], pitch_mm: 2 }
  assert.deepEqual([1, 2, 3].map((w) => wayAt(one, w)[0]), [-2, 0, 2])
})

// ---------------------------------------------------------------- wires

const helix = (n: number, turns: number, r: number, long: number, from = 0): Vec3[] => Array.from({ length: n }, (_, i) => {
  const a = from + (2 * Math.PI * turns * i) / (n - 1)
  return [r * Math.cos(a), r * Math.sin(a), (long * i) / (n - 1)]
})

test('a wire goes through all its points, without corners', () => {
  const path: Vec3[] = [[0, 0, 0], [3, 0, 0], [6, 1, 0], [7, 4, 1], [7, 8, 4], [7, 8, 20]]
  const line = smoothed(path, 0.8)
  for (const p of path) assert.ok(line.some((q) => dist(p, q) < 1e-9), `${p}`)
  for (let i = 1; i < line.length - 1; i++) {
    const [a, b] = [new THREE.Vector3(...line[i]!).sub(new THREE.Vector3(...line[i - 1]!)), new THREE.Vector3(...line[i + 1]!).sub(new THREE.Vector3(...line[i]!))]
    assert.ok(a.angleTo(b) < 0.4, `corner of ${a.angleTo(b)} at ${i}`)
  }
  assert.deepEqual(smoothed([[0, 0, 0], [0, 0, 0], [1, 0, 0]], 1), [[0, 0, 0], [1, 0, 0]])
})

test('the tube does not wring: its frame is square to it and turns no more than the line does', () => {
  for (const line of [helix(200, 3, 10, 60), smoothed([[0, 0, 0], [0, 0, 10], [0, 5, 15], [0, 0, 20], [0, 0, 0.1]], 0.8), [[0, 0, 0], [0, 0, 1], [0, 0, 2]] as Vec3[]]) {
    const frames = framesOf(line)
    frames.forEach((f, i) => {
      const [t, s, u] = [f.along, f.side, f.up].map((v) => new THREE.Vector3(...v)) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]
      for (const v of [t, s, u]) near(v.length(), 1, 1e-6)
      near(t.dot(s), 0, 1e-6); near(t.dot(u), 0, 1e-6)
      if (i === 0) return
      const before = frames[i - 1]!
      const [bend, turned] = [t.angleTo(new THREE.Vector3(...before.along)), s.angleTo(new THREE.Vector3(...before.side))]
      assert.ok(turned <= bend * 1.05 + 1e-6, `at ${i} it bends ${bend} and turns ${turned}`)
    })
  }
})

test('how long a plug may be: as far as its wires go straight', () => {
  near(straightRun([[0, 0, 0], [0, 0, 5], [0, 0, 9]], [0, 0, 1], 0.5), 9)
  near(straightRun([[0, 0, 0], [0, 0, 5], [0, 4, 8]], [0, 0, 1], 0.5), 5 + 3 / 8)
  near(straightRun([[0, 0, 0], [4, 0, 0]], [0, 0, 1], 0.5), 0)
})

test('a twisted cable: wound, its wires do not touch and end where they ended', () => {
  const [d, pitch] = [1.3, 18]
  for (const n of [2, 3]) {
    const straight = Array.from({ length: n }, (_, w): Vec3[] => Array.from({ length: 41 }, (_, i) => [(w - (n - 1) / 2) * 2, 0.4 * Math.sin(i / 9), i * 3]))
    const wound = twisted(straight, d, pitch)
    wound.forEach((p, w) => { assert.ok(dist(p[0]!, straight[w]![0]!) < 1e-6 && dist(p.at(-1)!, straight[w]!.at(-1)!) < 1e-6) })
    assert.ok(turnsOf(wound[0]!, wound[1]!) > 4, `${turnsOf(wound[0]!, wound[1]!)}`)
    assert.ok(turnsOf(straight[0]!, straight[1]!) < 0.3)
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) for (const p of wound[a]!) assert.ok(Math.min(...wound[b]!.map((q) => dist(p, q))) > d * 0.93, 'two of its wires touch')
  }
  assert.ok(turnsOf(helix(300, 5, 2, 100), helix(300, 5, 2, 100, Math.PI)) > 3) // a wound one is seen to be
})

const pads: Connector = { id: 'P', family: 'pads', ways: 2, rows: 1, at: [0, 0, 0], out: [0, 0, 1], along: [1, 0, 0], pitch_mm: 2.54 }
const small: Part = { ...PARTS.find((p) => p.id === 'moteus-c1')!, id: 'small', connectors: [pads, { ...pads, id: 'J', family: 'JST-PH', at: [10, 0, 2.75], out: [1, 0, 0], along: [0, 1, 0], pitch_mm: 2 }] }
const design = (twist: boolean, wound = false): Design => ({
  format: 'talos-electronics/1', id: 'x', name: { en: '', es: '' }, description: { en: '', es: '' }, built: false, assembly: null,
  components: [{ id: 'a', part: 'small', label: { en: '', es: '' }, position_mm: [0, 0, 0], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], body: null, settings: {} }, { id: 'b', part: 'small', label: { en: '', es: '' }, position_mm: [0, 0, 120], rotation: [[1, 0, 0], [0, -1, 0], [0, 0, -1]], body: null, settings: {} }],
  nets: [{ id: 'n1', name: 'H', function: 'can', voltage_v: null, pins: ['a:P.1', 'b:P.1'] }, { id: 'n2', name: 'L', function: 'can', voltage_v: null, pins: ['a:P.2', 'b:P.2'] }],
  cables: [{ id: 'c', name: { en: '', es: '' }, function: 'can', twisted: twist }],
  wires: [1, 2].map((i) => ({ id: `w${i}`, net: `n${i}`, from: `a:P.${i}`, to: `b:P.${i}`, cable: 'c', awg: 26, colour: null, d_mm: 1.3, path_mm: wound ? helix(120, 6, 0.8, 120, i * Math.PI) : Array.from({ length: 41 }, (_, k): Vec3 => [(i - 1.5) * 2.54, 0, k * 3]) })),
})

test('the cables of a design: a column for each wire and each plug, and what is drawn twisted is not twisted again', () => {
  const parts = { small }
  const plain = drawCables(design(false), parts)
  assert.deepEqual(plain.wires.map((w) => w.id), ['w1', 'w2'])
  assert.deepEqual(plain.plugs.map((p) => [p.component, p.connector, p.wires]), [['a', 'P', ['w1', 'w2']], ['b', 'P', ['w1', 'w2']]])
  near(plain.wires[0]!.length, 120, 1e-6)
  assert.ok(Math.max(...plain.solid.wire) < 4)
  assert.ok(drawCables(design(true), parts).wires[0]!.length > 121.5)
  near(drawCables(design(true, true), parts).wires[0]!.length, drawCables(design(false, true), parts).wires[0]!.length, 1e-9)
  // A pin that is not there, or a part, does not stop the others.
  const odd = design(false)
  odd.wires[0]!.from = 'nobody:P.1'
  odd.wires[1]!.path_mm = []
  assert.equal(drawCables(odd, parts).wires.length, 2)
})

// The rules measure `path_mm`: how long a wire is, how it bends and what it goes through. A slack that only the drawing had would be a lie.
test('a wire is drawn where its path says and as long as it is: one that goes taut through the air is seen taut', () => {
  const taut = design(false)
  taut.wires.forEach((w, i) => { w.path_mm = [[(i - 0.5) * 2.54, 0, 0], [(i - 0.5) * 2.54, 0, 120]] })
  for (const w of drawCables(taut, { small }).wires) near(w.length, 120, 1e-6)
  // One that falls, lies down and rises, with a point every 3 mm.
  const falls = design(false)
  const line = (x: number): Vec3[] => Array.from({ length: 61 }, (_, i): Vec3 => { const u = i / 60; return [x, 40 * u + 12 * Math.sin(2 * Math.PI * u), 120 * u + 25 * Math.sin(Math.PI * u) ** 2] })
  falls.wires.forEach((w, i) => { w.path_mm = line((i - 0.5) * 2.54) })
  drawCables(falls, { small }).wires.forEach((w, i) => {
    const path = falls.wires[i]!.path_mm
    const long = path.slice(1).reduce((sum, p, j) => sum + dist(p, path[j]!), 0)
    near(w.length / long, 1, 0.005, w.id)
    for (const q of smoothed(path, 0.9)) assert.ok(Math.min(...path.map((p) => dist(p, q))) < 1.7, `${q} is off its path`)
  })
})

test('a component is where the design says', () => {
  const m = frameOf({ position_mm: [1, 2, 3], rotation: [[0, -1, 0], [1, 0, 0], [0, 0, 1]] })
  assert.deepEqual(new THREE.Vector3(10, 0, 0).applyMatrix4(m).toArray(), [1, 12, 3])
})

// ---------------------------------------------------------------- the glass

test('a cube has twelve edges, and a cylinder is smooth around and sharp at its ends', () => {
  const cube = creased(new THREE.BoxGeometry(10, 10, 10).toNonIndexed().getAttribute('position').array as Float32Array)
  assert.equal(cube.edges.length / 6, 12)
  assert.equal(cube.position.length / 3, 24)
  const tube = creased(new THREE.CylinderGeometry(5, 5, 20, 48).toNonIndexed().getAttribute('position').array as Float32Array)
  assert.equal(tube.edges.length / 6, 96)
  for (let i = 0; i < tube.position.length; i += 3) {
    const [p, n] = [[0, 1, 2].map((k) => tube.position[i + k]!), [0, 1, 2].map((k) => tube.normal[i + k]!)]
    if (Math.abs(n[1]!) > 0.5) continue
    near(Math.hypot(...n), 1, 1e-3)
    near((p[0]! * n[0]! + p[2]! * n[2]!) / 5, 1, 2e-3)
  }
  // A side that only one face has is an edge too.
  assert.equal(creased(Float32Array.from([0, 0, 0, 1, 0, 0, 0, 1, 0])).edges.length / 6, 3)
})

test('the glass is clearer face on than where it turns away, and is drawn after what is inside', () => {
  for (const o of [GHOST_MIN, 0.12, GHOST_MAX]) {
    const steps = [1, 0.8, 0.5, 0.2, 0].map((c) => skinOpacity(o, c))
    for (let i = 1; i < steps.length; i++) assert.ok(steps[i]! >= steps[i - 1]!)
    assert.ok(steps[0]! < o && steps.at(-1)! > steps[0]! * 3 && steps.at(-1)! <= 0.8)
    near(skinOpacity(o, -0.3), skinOpacity(o, 0.3))
  }
  const order = [ORDER.solid, ORDER.edgesBehind, ORDER.depth, ORDER.skin, ORDER.edges, ORDER.pins]
  assert.deepEqual([...order].sort((a, b) => a - b), order)
})

test('each function has its colour, and an ink that is read on it', () => {
  assert.equal(new Set(Object.values(FUNCTION_COLOURS)).size, 14)
  assert.equal(FUNCTIONS.length, 14)
  assert.equal(inkOn(FUNCTION_COLOURS.ground), '#ffffff')
  assert.equal(inkOn(FUNCTION_COLOURS.pwm), '#14171c')
})

// What every object has without anybody having put it there: a part of a project may bring any text as a name.
test('a family, a package, a part or a function called as something of every object is one that is not known', () => {
  for (const name of [...Object.getOwnPropertyNames(Object.prototype), 'constructor', '', ' ', 'JST', 'xt30']) {
    const say = `«${name}»`
    const plain = new Solid()
    drawPackage(plain, { package: 'ZIP-99', size_mm: [4, 3, 2], value: '' })
    const s = new Solid()
    drawPackage(s, { package: name, size_mm: [4, 3, 2], value: '' })
    assert.deepEqual(s.position, plain.position, say)
    for (const lying of [true, false]) {
      const k: Connector = { ...pads, family: name, ways: 3 }
      const both = new Solid()
      drawSocket(both, k, 2, lying, false, null)
      drawPlug(both, k, [1, 2, 3].map((way) => ({ way, d: 1.3, awg: 26, owner: way, straight: 6 })), 0, 2, null)
      assert.ok([...both.position, ...both.normal].every(Number.isFinite), say)
      const board: Part = { ...small, connectors: [{ ...k, out: lying ? [1, 0, 0] : [0, 0, 1], along: [0, 1, 0] }], board: { ...small.board!, placed: [{ ...small.board!.placed[0]!, package: name }] } }
      const b = drawBoard(board, board.board!)
      assert.ok([...b.solid.position, ...b.solid.normal].every(Number.isFinite) && b.faces.every((f) => f.pads.every((p) => Number.isFinite(p.x + p.y + p.w + p.h))), say)
    }
    const d = design(false)
    d.components[1]!.part = name
    assert.ok(drawCables(d, { small: { ...small, connectors: [{ ...pads, family: name }] } }).solid.position.every(Number.isFinite), say)
    assert.equal(colourOf(name), FUNCTION_COLOURS.gpio)
    assert.equal(own({ a: 1 }, name), undefined)
  }
})

test('each family of connector is drawn whole, lying and standing up, with its plug inside its housing', () => {
  for (const [family, pitch] of [['JST-PH', 2], ['JST-EH', 2.5], ['JST-XH', 2.5], ['JST-ZH', 1.5], ['JST-GH', 1.25], ['JST-SH', 1], ['XT30', 5], ['XT60', 7.2], ['XT90', 10.9]] as const) {
    for (const ways of family.startsWith('XT') ? [2] : [2, 3, 4, 7]) {
      for (const lying of [true, false]) {
        const k: Connector = { ...pads, family, ways, pitch_mm: pitch, at: [0, 0, 2.6], out: lying ? [0, -1, 0] : [0, 0, 1], along: [1, 0, 0] }
        const [half, plug] = [new Solid(), new Solid()]
        const feet = drawSocket(half, k, lying ? 2.6 : 6, lying, false, 2)
        drawPlug(plug, k, Array.from({ length: ways }, (_, i) => ({ way: i + 1, d: 1, awg: 26, owner: i, straight: 6 })), 0, lying ? null : 6, 2)
        const say = `${family} ${ways} ${lying ? 'lying' : 'standing'}`
        assert.ok(feet.length >= ways, say)
        for (const s of [half, plug]) assert.ok(s.triangles > 0 && s.position.every(Number.isFinite) && look(s).wrong === 0, `${say}: ${look(s).wrong} triangles look inwards`)
        const wide = (s: Solid): number => s.position.reduce((m, v, i) => (i % 3 === 0 ? Math.max(m, Math.abs(v)) : m), 0)
        if (family.startsWith('JST')) assert.ok(wide(plug) < wide(half), `${say}: its plug is wider than it`)
        assert.ok(look(half).volume > 0, say)
      }
    }
  }
})

// On which side of its contacts each JST has its latch, for who looks into its mouth with way 1 on the left: up, 1, or down, -1. The EH is the only
// one that has it down. Read in the sheets of JST: EH, 2023-12-15, p. 2, «Top entry type», «(Locking side)», and p. 3; PH, 2026-01-27, pp. 2 and 3;
// ZH, 2024-03-11, p. 2; GH, 2026-04-10, pp. 2 and 3; SH, 2024-10-04, pp. 1 and 3; XH, 2008 catalogue, p. 39, «Circuit No.1 mark». The footprints of
// KiCad say the same of the six.
const LATCH: Record<string, 1 | -1> = { 'JST-EH': -1, 'JST-XH': 1, 'JST-PH': 1, 'JST-ZH': 1, 'JST-GH': 1, 'JST-SH': 1 }
const PITCH: Record<string, number> = { 'JST-EH': 2.5, 'JST-XH': 2.5, 'JST-PH': 2, 'JST-ZH': 1.5, 'JST-GH': 1.25, 'JST-SH': 1 }
const three = (k: Connector): Parameters<typeof drawPlug>[2] => Array.from({ length: k.ways }, (_, i) => ({ way: i + 1, d: 1, awg: 26, owner: i, straight: 6 }))
/** Towards which side of Y a housing has no wall between contact and contact, a bit inside its mouth: 0 if it has it on both or on none. */
function openSide(s: Solid, x: number): number {
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(s.position, 3))
  g.setIndex(s.index)
  const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }))
  const walls = [1, -1].map((side) => new THREE.Raycaster(new THREE.Vector3(x, 0.4 * side, -1), new THREE.Vector3(0, side, 0)).intersectObject(mesh).length > 0)
  return Number(!walls[0]) - Number(!walls[1])
}
/** Towards which side of the direction `up` a plug is narrower along `across`: there it has its latch. */
function latchSide(at: readonly THREE.Vector3[], up: THREE.Vector3, across: THREE.Vector3): number {
  const [ups, wides] = [at.map((p) => p.dot(up)), at.map((p) => p.dot(across))]
  const wide = (end: number): number => { const w = wides.filter((_, i) => Math.abs(ups[i]! - end) < 0.12); return Math.max(...w) - Math.min(...w) }
  const [top, low] = [wide(Math.max(...ups)), wide(Math.min(...ups))]
  return Math.abs(top - low) < 0.2 ? 0 : top < low ? 1 : -1
}
const [X, Y] = [new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, 1, 0)]

test('a JST that stands up has its latch on the side that its sheet says, against its way 1, and so does its plug', () => {
  for (const [family, side] of Object.entries(LATCH)) {
    for (const ways of [2, 3, 6]) {
      const k: Connector = { ...pads, family, ways, pitch_mm: PITCH[family]!, at: [0, 0, 6], out: [0, 0, 1], along: [1, 0, 0] }
      const [socket, plug, loose] = [new Solid(), new Solid(), new Solid()]
      const say = `${family}, ${ways} ways`
      const feet = drawSocket(socket, k, 6, false, false, null)
      drawPlug(plug, k, three(k), 0, 6, null)
      drawPlug(loose, k, three(k), 0, null, null, true)
      assert.ok(wayAt(k, 1)[0] < 0)
      // Those that are soldered on the face of the board have their contacts bent away from the latch.
      if (feet.length > ways) for (const f of feet.slice(0, ways)) assert.equal(Math.sign(f.z), -side, `${say}: its pads`)
      if (['JST-EH', 'JST-XH', 'JST-PH'].includes(family)) assert.equal(openSide(socket, ways % 2 === 0 ? 0 : 0.45 * k.pitch_mm), side, `${say}: its open side`)
      // Of the XH, how far its housing goes to each side: 2.35 mm to that of its slots and 3.4 to the other (JST, eXH, B3B-XH-A; the same in its footprint in KiCad).
      if (family === 'JST-XH') for (const s of [socket, plug, loose]) {
        const ys = Array.from({ length: s.vertices }, (_, i) => point(s, i).y)
        if (s === socket) { near(Math.max(...ys), 2.35, 0.01, say); near(Math.min(...ys), -3.4, 0.01, say) } else assert.ok(Math.max(...ys) <= 2.36 && Math.min(...ys) >= -3.41, say)
      }
      if (family === 'JST-ZH') continue // nothing sticks out of its plug
      for (const [name, s] of [['on its board', plug], ['of a part without a board', loose]] as const) {
        assert.equal(latchSide(Array.from({ length: s.vertices }, (_, i) => point(s, i)), Y, X), side, `${say}: its plug, ${name}`)
      }
    }
  }
})

test('a plug that lies under a board is as thick as one that lies on it, and is within its socket', () => {
  for (const [family, z] of [['JST-GH', 1.3], ['JST-PH', 3.2], ['JST-EH', 2.1], ['JST-SH', 1.45]] as const) {
    const [over, under] = [z, -1.6 - z].map((high) => {
      const k: Connector = { ...pads, id: 'J', family, ways: 3, pitch_mm: PITCH[family]!, at: [0, -20, high], out: [0, -1, 0], along: [1, 0, 0] }
      const part: Part = { ...PARTS.find((p) => p.id === 'openrb-150')!, id: 'own', connectors: [k], shapes: [], board: { outline: [[-20, -20], [20, -20], [20, 20], [-20, 20]], thickness_mm: 1.6, colour: '#1e4632', holes: [], placed: [] } }
      const d = design(false)
      d.components = [{ ...d.components[0]!, id: 'a', part: 'own', position_mm: [0, 0, 0], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }]
      d.cables = []
      d.wires = [{ ...d.wires[0]!, cable: null, from: 'a:J.1', to: 'a:J.1', path_mm: [[0, -20, high], [0, -60, high]] }]
      const c = drawCables(d, { own: part })
      const b = drawBoard(part, part.board!)
      const zs = (s: Solid, [from, until]: readonly [number, number]): number[] => { const q = s.index.slice(from * 3, until * 3).map((v) => Math.abs(point(s, v).z - high)); return [Math.max(...q), ...[1, -1].map((side) => Math.max(...s.index.slice(from * 3, until * 3).map((v) => side * Math.sign(high) * (point(s, v).z - high))))] }
      const [socket, plug] = [zs(b.solid, b.sockets.get('J')!), zs(c.solid, [c.plugs[0]!.from, c.plugs[0]!.until])] as [number[], number[]]
      assert.ok(plug[1]! <= socket[1]! + 0.01 && plug[2]! <= socket[2]! + 0.01, `${family} at ${high}: ${plug} in ${socket}`)
      return plug
    }) as [number[], number[]]
    over.forEach((v, i) => near(v, under[i]!, 0.01, family))
  }
})

test('a JST of the library is numbered from the side that its latch says', () => {
  // The same plug goes into the one that stands up and into the one that lies on the board, whose latch is always on the side away from it.
  let seen = 0
  for (const part of PARTS) {
    for (const k of part.connectors) {
      if (!own(LATCH, k.family) || !part.board || Math.abs(k.out[2]) > 0.5) continue
      const up = mouthOf(k).elements[6]! * (k.at[2] < -part.board.thickness_mm / 2 ? -1 : 1)
      assert.equal(Math.sign(Math.round(up)), LATCH[k.family], `${part.id} ${k.id}`)
      seen++
    }
  }
  assert.ok(seen >= 8, `${seen}`)
})

// The two that stand up on the OpenRB are drawn within their print on the board, and open towards where it does: Gerber of ROBOTIS, rev. B, tss.pho.
test('the ports of the OpenRB and of the XL330 are as their maker has them', () => {
  const openrb = PARTS.find((p) => p.id === 'openrb-150')!
  for (const [id, y] of [['J8', [-3.9, -0.1]], ['J9', [0.2, 4]]] as const) {
    const k = openrb.connectors.find((c) => c.id === id)!
    const [there, alone] = [new Solid(), new Solid()]
    there.placed(mouthOf(k), () => drawSocket(there, k, k.at[2], false, false, null))
    drawSocket(alone, k, k.at[2], false, false, null)
    const ys = Array.from({ length: there.vertices }, (_, i) => there.position[i * 3 + 1]!)
    assert.equal(openSide(alone, 0.45 * k.pitch_mm) * Math.sign(mouthOf(k).elements[5]!), 1, `${id} opens towards +Y of its board`)
    near(Math.min(...ys), y[0], 0.06, id)
    near(Math.max(...ys), y[1], 0.06, id)
  }
  // The solid of the X330 (ROBOTIS, XL,XC-330.stp, 2020-07-27): its two B3B-EH take from 6.1 to 9.9 mm of its axis, with their contacts at 7.7 and
  // their open side outwards. With it down and looking into the mouth, way 1 is on the left (e-Manual, Connector Information, PCB Header).
  const servo = PARTS.find((p) => p.id === 'xl330-m288-t')!
  // And in its case, an opening around each one, from 6 mm of its axis to its side and 9.3 mm deep from behind: nothing is in it but the connector.
  const within = (p: Vec3): boolean => servo.shapes.some((s) => s.kind === 'box' && s.at.every((v, i) => Math.abs(p[i]! - v) < s.size_mm[i]! / 2))
  for (const side of [1, -1]) {
    for (const [x, y] of [[6.05, -9], [9.95, -9], [8, -3.8], [8, -14.2]] as Vec2[]) assert.ok(!within([side * x, y, -10.3]) && within([side * x, y, -10.1]), `${side} ${x} ${y}`)
    for (const [x, y] of [[5.95, -9], [8, -3.7], [8, -14.3]] as Vec2[]) assert.ok(within([side * x, y, -19.4]), `${side} ${x} ${y}`)
    // The walls of its connector, with its open side outwards, and its three contacts from 0.5 mm of its mouth in.
    for (const [x, y, wall] of [[6.3, -9, true], [9.8, -9, false], [7, -13.8, true], [7, -4.2, true], [9.8, -13.5, true], [9.8, -4.5, true], [7, -8, false]] as const) assert.equal(within([side * x, y, -15]), wall, `${side} ${x} ${y}`)
    for (const y of [-6.5, -9, -11.5]) assert.ok(within([side * 7.7, y, -15.8]) && !within([side * 7.7, y, -16]) && !within([side * 7.7, y + 0.4, -15.8]), `${side} ${y}`)
  }
  for (const [id, side] of [['TTL-A', 1], ['TTL-B', -1]] as const) {
    const k = servo.connectors.find((c) => c.id === id)!
    const ways = [1, 2, 3].map((way) => new THREE.Vector3(...wayAt(k, way)).applyMatrix4(mouthOf(k)))
    ways.forEach((p, i) => { assert.ok(p.distanceTo(new THREE.Vector3(side * 7.7, -9 + side * 2.5 * (1 - i), -16.4)) < 0.01, `${id}.${i + 1}: ${p.toArray().join()}`) })
    assert.deepEqual([1, 2, 3].map((way) => servo.pins.find((p) => p.id === `${id}.${way}`)!.name), ['GND', 'VDD', 'DATA'])
    // As the cables of a design draw its plug: within its place, and with its latch outwards.
    const d = design(false)
    d.components = [{ ...d.components[1]!, id: 'servo', part: servo.id, position_mm: [0, 0, 0], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }]
    d.wires = [{ ...d.wires[0]!, from: `servo:${id}.1`, to: `servo:${id}.1`, path_mm: [ways[0]!.toArray(), [ways[0]!.x, ways[0]!.y, -60]] }]
    d.cables = []
    const c = drawCables(d, { [servo.id]: servo })
    assert.equal(c.plugs.length, 1)
    const { from, until } = c.plugs[0]!
    const at = c.solid.index.slice(from * 3, until * 3).map((v) => point(c.solid, v))
    assert.equal(latchSide(at, X, Y), side, `${id}: its plug`)
    const xs = at.map((p) => p.x * side)
    assert.ok(Math.min(...xs) >= 6.1 && Math.max(...xs) <= 9.9, `${id}: from ${Math.min(...xs)} to ${Math.max(...xs)}`)
  }
})

// The negative pole of an XT is the one with its corners cut. In the housings of Amass that lie on a board, seen from their mouth and with the board
// under them, it is on the left in the XT30PW-M and on the right in the XT90PW-M: measured in the solids and the pads of moteus-c1 r1.2 and of
// mjpower-ss r2 (Apache-2.0), and the same in the footprints of KiCad.
test('an XT has its cut corners at the negative pole, and each pole is where the real board has it', () => {
  const cutOf = (s: Solid): number => { // at the end of which side it is thinner: 1 or -1
    const at = Array.from({ length: s.vertices }, (_, i) => [s.position[i * 3]!, s.position[i * 3 + 1]!] as Vec2)
    const wide = Math.max(...at.map(([x]) => Math.abs(x)))
    const thick = (side: number): number => Math.max(...at.filter(([x]) => x * side > wide - 0.15).map(([, y]) => Math.abs(y)))
    assert.ok(Math.abs(thick(1) - thick(-1)) > 0.5, `${thick(1)} ${thick(-1)}`)
    return thick(1) < thick(-1) ? 1 : -1
  }
  const lies: Record<string, number> = { 'moteus-c1 J1': -1, 'mjpower-ss P7': 1 } // which side the negative pole is on, for who looks into it
  let seen = 0
  for (const part of PARTS) {
    for (const k of part.connectors.filter((c) => c.family.startsWith('XT'))) {
      const say = `${part.id} ${k.id}`
      const poles = [1, 2].map((way) => part.pins.find((p) => p.id === `${k.id}.${way}`)!.function)
      assert.deepEqual(poles, ['power', 'ground'], say)
      const plug = new Solid()
      drawPlug(plug, k, [1, 2].map((way) => ({ way, d: 2, awg: 16, owner: way, straight: 9 })), 0, Math.abs(k.out[2]) > 0.5 ? k.at[2] : null, groundOf(part, k))
      assert.equal(cutOf(plug), Math.sign(wayAt(k, 2)[0]), `${say}: the corners of its plug`)
      const side = lies[say]
      if (side === undefined) continue
      const right = new THREE.Vector3(...k.out).negate().cross(new THREE.Vector3(0, 0, 1))
      const [plus, minus] = [1, 2].map((way) => new THREE.Vector3(...wayAt(k, way)).applyMatrix4(mouthOf(k)))
      assert.equal(Math.sign(minus!.sub(plus!).dot(right)), side, `${say}: its poles`)
      seen++
    }
  }
  assert.equal(seen, 2)
  const c1 = PARTS.find((p) => p.id === 'moteus-c1')!.connectors.find((k) => k.id === 'J1')!
  const at = (way: number): number[] => new THREE.Vector3(...wayAt(c1, way)).applyMatrix4(mouthOf(c1)).toArray().slice(0, 2).map((v) => Number(v.toFixed(3)))
  assert.deepEqual([at(1), at(2)], [[-3.575, -18.95], [-8.575, -18.95]]) // V+ and GND
})

// Read in moteus_c1.kicad_pcb r1.2 and mjpower_ss.kicad_pcb, on the axes of the library: from the pads it stands on comes the shape of a
// connector, and a housing of another variant of its family, or the size of a photo, would not reach them.
test('a connector and a switch stand on the pads that the real board has for them', () => {
  const REAL: Record<string, Vec2[]> = {
    'moteus-c1': [
      [-8.57, -6], [-3.57, -6], [-11.57, -16], [-0.57, -16], // J1, an XT30PW-M: its two contacts and its two ears
      [14.15, -10.05], [14.15, -6.3], [14.15, -2.55], [17.35, -0.7], [17.35, -11.9], // AUX2, an SM07B-GHS
      [-13.36, 2.45], [-13.36, -5.05], [-16.96, 4.4], [-16.96, -7], // SWD1, an S6B-ZR-SM4A
    ],
    'mjpower-ss': [
      [-18.02, -9.095], [-23.1, -12.905], [-28.18, -9.095], // SW1, a G-107-0513
      [-10.3, 10.35], [-10.3, -0.55], [-19.7, 14.35], [-19.7, -4.55], // P7, an XT90PW-M: its two contacts and what holds it
    ],
  }
  for (const [id, pads] of Object.entries(REAL)) {
    const part = PARTS.find((p) => p.id === id)!
    const { faces } = drawBoard(part, part.board!)
    // Some are on the lower side, whose face is seen turned over.
    const ours = faces.flatMap((f) => f.pads.map((p): Vec2 => [p.x, f.side === 'bottom' ? -p.y : p.y]))
    for (const [x, y] of pads) {
      const far = Math.min(...ours.map(([a, b]) => Math.hypot(a - x, b - y)))
      assert.ok(far < 0.12, `${id}: the pad at ${x}, ${y} is ${far.toFixed(2)} mm from the nearest one drawn`)
    }
  }
})

test('the resistor at the end of a bus says what it is worth in its rings', () => {
  const [brown, red, black, yellow] = ['#7a4a21', '#d2322d', '#17181b', '#f2cf2a']
  assert.deepEqual(bandsOf(120), [brown, red, black, black, brown])
  assert.deepEqual(bandsOf(4700).slice(0, 4), [yellow, '#8a4fc0', black, brown])
  const body: Parameters<typeof drawResistor>[1] = { kind: 'cylinder', at: [10, 0, 0], axis: [1, 0, 0], d_mm: 3.4, length_mm: 5.5, colour: '#3a7bbf', metal: false }
  assert.ok(isResistor(body) && !isResistor({ ...body, metal: true }) && !isResistor({ ...body, length_mm: 40 }))
  const s = new Solid()
  drawResistor(s, body, 120)
  assert.equal(look(s).wrong, 0)
  assert.ok(s.position.filter((_, i) => i % 3 === 0).every((x) => x > 4 && x < 15))
})

test('corners turned into arcs stay inside the outline they come from', () => {
  const soft = soften([[-2, -1], [2, -1], [2, 1], [-2, 1]], 0.3)
  assert.equal(soft.length, 16)
  assert.ok(soft.every(([x, y]) => Math.abs(x) <= 2 && Math.abs(y) <= 1 && !(Math.abs(x) > 1.999 && Math.abs(y) > 0.999)))
})

test('a sculpted mesh shows its long edges, without the crumbs of its triangles, and softer; a printed part shows all of its own', () => {
  const flat = (g: THREE.BufferGeometry): number[] => Array.from(g.toNonIndexed().getAttribute('position').array)
  const [box, hole] = [flat(new THREE.BoxGeometry(100, 60, 40)), flat(new THREE.CylinderGeometry(1.5, 1.5, 5, 16).translate(0, 30, 0))]
  const part = creased(Float32Array.from([...box, ...hole]))
  assert.equal(part.clear, 1)
  assert.equal(part.edges.length / 6, 12 + 32, 'a hole for a screw is not noise')
  const crumbs = Array.from({ length: 2500 }, (_, i) => flat(new THREE.TetrahedronGeometry(0.4).translate((i % 50) * 2 - 50, Math.floor(i / 50) - 25, 20))).flat()
  const rough = creased(Float32Array.from([...box, ...crumbs]))
  assert.equal(rough.edges.length / 6, 12)
  assert.equal(rough.clear, 1, 'without its crumbs it is as clean as the other')
  const comb = Array.from({ length: 60 }, (_, i) => flat(new THREE.BoxGeometry(100, 60, 0.2).translate(0, 0, i))).flat()
  assert.ok(creased(Float32Array.from(comb)).clear < 0.2, 'sixty sheets one on another would be a fog of lines')
})

test('what has just been opened is measured where it is, with no body of the robot and before anything is drawn', () => {
  const turn = [[0, -1, 0], [1, 0, 0], [0, 0, 1]] as Component['rotation']
  const places: [number, number, number][] = [[0, 0, 150], [120, -40, 30], [-90, 60, 210]]
  const things = new THREE.Group()
  const groups = places.map((position_mm) => {
    const [group, inside] = [new THREE.Group(), still(frameOf({ rotation: turn, position_mm }))]
    inside.add(new THREE.Mesh(new THREE.BoxGeometry(20, 10, 4)))
    group.add(inside)
    things.add(group)
    return group
  })
  const box = boundsOf([things])
  assert.deepEqual([box.min.toArray(), box.max.toArray()].map((p) => p.map(Math.round)), [[-95, -50, 28], [125, 70, 212]])
  // Taken apart, before it is drawn again.
  groups[1]!.position.set(100, 0, 0)
  assert.equal(Math.round(boundsOf([things]).max.x), 225)
  // The same for a body of the robot.
  const ghost = new Ghost()
  ghost.add('leg', { posiciones: Float32Array.from([0, 0, 0, 10, 0, 0, 0, 10, 0]) } as Parameters<Ghost['add']>[1], new THREE.Matrix4().makeTranslation(0, 0, 80))
  assert.equal(boundsOf([ghost.group]).min.z, 80)
  ghost.dispose()
})
