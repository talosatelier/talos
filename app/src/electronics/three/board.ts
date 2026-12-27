// A board: its fibre with its holes, what is soldered on its two sides, and what is printed on them (pads, silkscreen and the shade that each
// part leaves). The faces are worked out here as shapes, and `paintFace` turns them into a texture. A side is always drawn seen from above:
// the lower one is the same board turned over around X.

import * as THREE from 'three'
import type { Connector, Part, Placed, Vec2 } from '../types.ts'
import { bare, drawSocket, groundOf, holeOf, padsOf, sideOf, through } from './connectors.ts'
import { drawPackage, footprint, pinOneBelow, type Pad } from './packages.ts'
import { mouthOf, wayAt } from './places.ts'
import { circle, ink, Solid, wound } from './solid.ts'
import { canWrite, textLength, textStrokes } from './strokes.ts'

type Rect = [number, number, number, number]
type Board = NonNullable<Part['board']>
/** A place that is taken, and how high what is in it stands: what is behind it is not seen. */
interface Taken { rect: Rect; high: number }
/** A part of the shade: a rectangle turned, and how high what makes it is. */
interface Shade { x: number; y: number; w: number; h: number; turn: number; high: number }
export interface Label { text: string; at: Vec2; turn: 0 | 90; height: number; rect: Rect }

/** A line printed on a board. One that says something of another, as the dash beside the corner of pin 1, is `of` it: without it, it is a stray line. */
interface Mark { line: Vec2[]; width: number; of?: Vec2[] }

/** What is on a side of a board, in millimetres and seen from it. */
export interface Face {
  side: 'top' | 'bottom'
  outline: Vec2[]
  holes: { at: Vec2; d_mm: number }[]
  /** `of`: the contact of a connector that it is of, for who points at it. */
  pads: (Pad & { hole?: number; of?: { k: Connector; way: number } })[]
  shades: Shade[]
  /** Lines of the silkscreen that go with the parts. */
  marks: Mark[]
  labels: Label[]
  /** The name of the board, dark on a white patch, if it fits. */
  patch: Label | null
}

/** `sockets`: the triangles of the solid that are the body of each connector, from the first one up to the second. */
export interface BoardDrawn { solid: Solid; faces: Face[]; thickness: number; colour: string; sockets: Map<string, Vec2> }

const FIBRE = ink('#ded3a6', 0.66)
const FIBRE_DARK = ink('#dacea1', 0.67)
const PLATED = ink('#e3bd62', 0.35, 1)

/** Takes the frame of a side to that of the board: the upper one is the board's own. */
export function sideFrame(side: 'top' | 'bottom', thickness: number): THREE.Matrix4 {
  return side === 'top' ? new THREE.Matrix4() : new THREE.Matrix4().makeRotationX(Math.PI).setPosition(0, 0, -thickness)
}

export function drawBoard(part: Part, board: Board): BoardDrawn {
  const solid = new Solid()
  const outline = wound(board.outline)
  const t = board.thickness_mm
  const holes = board.holes.map((h) => circle(h.at[0], h.at[1], h.d_mm / 2, h.d_mm > 2 ? 36 : 20))
  // The edge, with the layers of the cloth in it; the faces are drawn apart, with their texture.
  const layers = 7
  for (let i = 0; i < layers; i++) solid.wall(outline, -t + (t * i) / layers, -t + (t * (i + 1)) / layers, i % 2 ? FIBRE_DARK : FIBRE)
  const sockets = new Map<string, Vec2>()
  // The wall of a hole that is in a bare pad is plated, and is of that contact; if two connectors have one there, of neither.
  const rims = part.connectors.filter((k) => bare(k) && (k.ways === 1 || k.hole_mm)).flatMap((k) => Array.from({ length: k.ways }, (_, i) => ({ k, way: i + 1, at: new THREE.Vector3(...wayAt(k, i + 1)).applyMatrix4(mouthOf(k)) })))
  const whose = board.holes.map(({ at }) => rims.filter((r) => Math.hypot(r.at.x - at[0], r.at.y - at[1]) < 0.6))
  const bore = (i: number): void => solid.wall([...holes[i]!].reverse(), -t, 0, whose[i]!.length > 0 ? PLATED : FIBRE)
  whose.forEach((its, i) => { if (its.length !== 1) bore(i) })
  for (const k of new Set(rims.map((r) => r.k))) {
    const first = solid.triangles
    whose.forEach((its, i) => { if (its.length === 1 && its[0]!.k === k) solid.of(its[0]!.way, () => bore(i)) })
    if (solid.triangles > first) sockets.set(k.id, [first, solid.triangles])
  }
  const faces = (['top', 'bottom'] as const).map((side) => drawSide(solid, part, board, side, sockets))
  return { solid, faces, thickness: t, colour: board.colour, sockets }
}

function drawSide(solid: Solid, part: Part, board: Board, side: 'top' | 'bottom', sockets: Map<string, Vec2>): Face {
  const flip = side === 'bottom' ? -1 : 1
  const frame = sideFrame(side, board.thickness_mm)
  const back = frame.clone().invert()
  const face: Face = { side, outline: wound(board.outline.map(([x, y]) => [x, y * flip])), holes: board.holes.map((h) => ({ at: [h.at[0], h.at[1] * flip], d_mm: h.d_mm })), pads: [], shades: [], marks: [], labels: [], patch: null }
  const flat = (rect: Rect): Taken => ({ rect, high: 0 })
  const taken: Taken[] = face.holes.map((h) => flat(around(h.at[0], h.at[1], h.d_mm + 0.8, h.d_mm + 0.8, 0)))
  for (const s of part.shapes) { // what is drawn apart, and stands on the board too
    const half = s.kind === 'box' ? s.size_mm.map((v) => v / 2) : s.axis.map((a) => (Math.abs(a) * s.length_mm + Math.sqrt(Math.max(0, 1 - a * a)) * s.d_mm) / 2)
    const [x, y, w, h] = [s.at[0], s.at[1] * flip, half[0]!, half[1]!]
    const high = side === 'top' ? s.at[2] + half[2]! : -board.thickness_mm - s.at[2] + half[2]!
    if (high > 0.05) taken.push({ rect: [x - w, y - h, x + w, y + h], high })
  }
  // `gaps`: how far from it its name may be. That of a connector, further, for it is the one that is looked for; that of a contact, only beside it.
  const wanted: { text: string; near: Rect; size: number; gaps?: number[]; pad?: Vec2 }[] = []
  /** The contacts that are seen on this side, with what each one is called. */
  const contacts: { at: Vec2; text: string }[] = []
  solid.placed(frame, () => {
    for (const p of board.placed.filter((q) => q.side === side)) {
      const [x, y, turn] = [p.at[0], p.at[1] * flip, THREE.MathUtils.degToRad(p.rotation) * flip]
      let pads: Pad[] = []
      solid.moved(x, y, 0, () => { pads = drawPackage(solid, p) }, turn)
      const [c, n] = [Math.cos(turn), Math.sin(turn)]
      face.pads.push(...pads.map((q) => ({ ...q, x: x + q.x * c - q.y * n, y: y + q.x * n + q.y * c, turn: turn + (q.turn ?? 0) })))
      face.shades.push({ x, y, w: p.size_mm[0], h: p.size_mm[1], turn, high: p.size_mm[2] })
      const f = footprint(p, pads)
      const covers = boxOf(f, x, y, turn)
      taken.push(flat(covers), { rect: around(x, y, p.size_mm[0], p.size_mm[1], turn), high: p.size_mm[2] })
      face.marks.push(...outlineOf(p, f, x, y, turn))
      wanted.push({ text: p.ref, near: covers, size: Math.max(p.size_mm[0], p.size_mm[1]) })
    }
  })
  // First all of them, and then what of each one is printed here: a pad does not go through to where another connector of this side has its own.
  const set = part.connectors.flatMap((k) => {
    const own = sideOf(k, board) === side
    if (!own && !through(k)) return []
    const lying = Math.abs(k.out[2]) < 0.5
    const m = back.clone().multiply(mouthOf(k))
    const e = m.elements
    const high = own ? e[14]! : 0
    const turned = lying && (own ? e[6]! < 0 : e[6]! > 0) // Y of its frame looks down, on the side it is on: it is drawn turned over
    if (turned) m.multiply(new THREE.Matrix4().makeRotationZ(Math.PI))
    const drawn = own ? solid : new Solid()
    const [from, first] = [solid.vertices, solid.triangles]
    let feet: Parameters<typeof padsOf>[0] = []
    drawn.placed(frame.clone().multiply(m), () => { feet = drawSocket(drawn, k, high, lying, turned, groundOf(part, k)) })
    if (solid.triangles > first) sockets.set(k.id, [first, solid.triangles])
    const drill = holeOf(k)
    const pads = padsOf(feet, m, lying).map((p) => (drill ? { ...p, hole: drill } : p))
    return [{ k, own, pads, body: drawn === solid && solid.vertices > from ? extent(solid, from, back) : null }] // bare pads have none
  })
  const mine = set.filter((c) => c.own).map((c) => ({ k: c.k, pads: c.pads }))
  for (const { k, own, pads: all, body } of set) {
    const pads = own || !bare(k) ? all : all.filter((p) => !mine.some((c) => c.pads.some((q) => overlap(p, q))))
    contacts.push(...pads.flatMap((p) => (p.way ? [{ at: [p.x, p.y] as Vec2, text: contactName(part, k, p.way) }] : [])))
    face.pads.push(...pads.map(({ way, ...p }) => ({ ...p, ...(way && through(k) ? { of: { k, way } } : {}) })))
    const covers = join([...pads.map((p) => around(p.x, p.y, p.w, p.h, p.turn ?? 0)), ...(body ? [body.rect] : [])])
    if (!covers) continue
    taken.push(...(body ? [flat(covers), body] : pads.map((p) => flat(around(p.x, p.y, p.w + 0.2, p.h + 0.2, p.turn ?? 0)))))
    if (body) face.shades.push({ x: (covers[0] + covers[2]) / 2, y: (covers[1] + covers[3]) / 2, w: covers[2] - covers[0], h: covers[3] - covers[1], turn: 0, high: 3 })
    if (own || k.ways > 1) wanted.push({ text: k.id, near: covers, size: 20, gaps: [0.34, 1, 1.8] }, ...namesOf(part, k, pads).map((n) => ({ ...n, gaps: [0.34] })))
  }
  const inside = (r: Rect): boolean => corners(r).every((p) => within(face.outline, p, 0.35))
  // First the sockets and what is soldered to, then the name of the board, and then its parts, the big ones first: that is how they are looked for.
  const busy = new Places(face.outline)
  for (const t of taken) busy.add(t)
  const free = (r: Rect, gap: number): boolean => !busy.hides(r) && inside(r) && !face.labels.some((l) => meet(l.rect, wider(r, gap)))
  const write = (some: typeof wanted): void => {
    for (const w of some.sort((a, b) => b.size - a.size)) {
      const label = placeLabel(w.text, w.near, w.size >= 10 ? [1.05, 0.9, 0.8] : w.size > 2.4 ? [1.05, 0.9] : [0.8, 0.7], w.gaps ?? [0.34, 1], (r) => free(r, 0.6) && (!w.pad || isOf(r, w.pad, contacts.filter((c) => c.text !== w.text))))
      if (!label) continue
      busy.add(flat(label.rect))
      face.labels.push(label)
    }
  }
  write(wanted.filter((w) => w.gaps))
  face.patch = side === 'top' ? placePatch(part.name, face.outline, (r) => free(r, 0)) : null
  if (face.patch) busy.add(flat(wider(face.patch.rect, 0.3)))
  write(wanted.filter((w) => !w.gaps))
  // A mark that a pad or a letter is on is not printed.
  const printed = [...face.labels, ...(face.patch ? [face.patch] : [])].map((l) => wider(l.rect, 0.32))
  const clear = (line: Vec2[]): boolean => line.every((p) => within(face.outline, p, 0.2)) && !printed.some((r) => crosses(line, r)) && !face.pads.some((p) => line.some((q) => meet(around(p.x, p.y, p.w + 0.1, p.h + 0.1, p.turn ?? 0), [q[0], q[1], q[0], q[1]])))
  face.marks = face.marks.filter((m) => clear(m.line) && (!m.of || clear(m.of)))
  return face
}

/**
 * If something is on a name, or before it for who looks at the board from its front (-Y) or a little to a side, and from no lower than
 * `SEEN_FROM`. A name half behind a part says nothing: the one that has no place in sight is not printed.
 */
const SEEN_FROM = Math.tan(THREE.MathUtils.degToRad(36))
const ASIDE = Math.tan(THREE.MathUtils.degToRad(10))
export function hides({ rect: [x0, y0, x1, y1], high }: Taken, name: Rect): boolean {
  const behind = Math.max(0, high) / SEEN_FROM
  const side = behind * ASIDE
  if (!meet([x0 - side, y0, x1 + side, y1 + behind], name)) return false
  // Every quarter of a millimetre behind it, straight or aside: the first of those places where they meet, if there is one.
  const steps = Math.max(1, Math.ceil(behind / 0.25))
  for (const aside of [-ASIDE, 0, ASIDE]) {
    let [from, to] = [name[1] - y1, name[3] - y0]
    if (aside === 0 && !(x0 < name[2] && name[0] < x1)) continue
    if (aside !== 0) {
      const [p, q] = [(name[0] - x1) / aside, (name[2] - x0) / aside]
      from = Math.max(from, Math.min(p, q))
      to = Math.min(to, Math.max(p, q))
    }
    const i = from < 0 || behind === 0 ? 0 : Math.floor((from * steps) / behind) + 1
    const far = (behind * i) / steps
    if (i <= steps && far > from && far < to) return true
  }
  return false
}

/** The places that are taken on a side, by squares: to know if a name fits, only those near it are looked at. */
class Places {
  private readonly squares = new Map<number, Taken[]>()
  private readonly box: Rect
  private readonly size: number
  constructor(outline: readonly Vec2[]) {
    this.box = boundsOf(outline)
    this.size = Math.max(4, (this.box[2] - this.box[0]) / 64, (this.box[3] - this.box[1]) / 64)
  }
  /** The squares a rectangle is on: what is out of the board counts as at its edge. */
  private under(r: Rect): number[] {
    const at = (v: number, from: number): number => Math.max(0, Math.min(64, Math.floor((v - from) / this.size)))
    const out: number[] = []
    for (let i = at(r[0], this.box[0]); i <= at(r[2], this.box[0]); i++) for (let j = at(r[1], this.box[1]); j <= at(r[3], this.box[1]); j++) out.push(i * 65 + j)
    return out
  }
  add(t: Taken): void {
    const behind = Math.max(0, t.high) / SEEN_FROM
    const [x0, y0, x1, y1] = t.rect
    for (const q of this.under([x0 - behind * ASIDE, y0, x1 + behind * ASIDE, y1 + behind])) {
      const there = this.squares.get(q)
      if (there) there.push(t)
      else this.squares.set(q, [t])
    }
  }
  hides(name: Rect): boolean {
    return this.under(name).some((q) => this.squares.get(q)?.some((t) => hides(t, name)))
  }
}

/** If a line of points goes into a rectangle: looked at every fifth of a millimetre. */
const crosses = (line: readonly Vec2[], r: Rect): boolean => line.slice(1).some((q, i) => {
  const p = line[i]!
  const n = Math.max(1, Math.ceil(Math.hypot(q[0] - p[0], q[1] - p[1]) / 0.2))
  return Array.from({ length: n + 1 }, (_, j) => [p[0] + ((q[0] - p[0]) * j) / n, p[1] + ((q[1] - p[1]) * j) / n]).some(([x, y]) => x! > r[0] && x! < r[2] && y! > r[1] && y! < r[3])
})
const wider = (r: Rect, by: number): Rect => [r[0] - by, r[1] - by, r[2] + by, r[3] + by]

/** The names of the contacts of a row of pads, beside each one, as in the boards that are soldered by hand. */
function namesOf(part: Part, k: Connector, pads: readonly (Pad & { way?: number })[]): { text: string; near: Rect; size: number; pad: Vec2 }[] {
  if (!bare(k) || k.ways > 12) return []
  return pads.flatMap((p) => {
    const text = p.way ? contactName(part, k, p.way) : ''
    return text && text.length <= 6 && text !== k.id ? [{ text, near: around(p.x, p.y, p.w, p.h, p.turn ?? 0), size: 10, pad: [p.x, p.y] as Vec2 }] : []
  })
}
const contactName = (part: Part, k: Connector, way: number): string => part.pins.find((q) => q.id === `${k.id}.${way}`)?.name.split(/[\s(/]/)[0] ?? ''

/**
 * If a name there is read as that of its pad: clearly nearer to it than to any other, by its middle and by its edge. One wider than its pad
 * slid until it was over the next one, and whoever solders goes by it. With no such place it is not printed: it is in the card.
 */
function isOf(r: Rect, pad: Vec2, others: readonly { at: Vec2 }[]): boolean {
  const middle = (p: Vec2): number => Math.hypot((r[0] + r[2]) / 2 - p[0], (r[1] + r[3]) / 2 - p[1])
  const edge = (p: Vec2): number => Math.hypot(Math.max(0, r[0] - p[0], p[0] - r[2]), Math.max(0, r[1] - p[1], p[1] - r[3]))
  return others.every((o) => middle(o.at) > middle(pad) + 0.2 && edge(o.at) > edge(pad) + 0.2)
}

/** Corners printed around a chip, and two lines along something with two ends. */
function outlineOf(p: Placed, f: Rect, x: number, y: number, turn: number): Mark[] {
  const [l, w] = p.size_mm
  const [c, n] = [Math.cos(turn), Math.sin(turn)]
  const put = (line: Vec2[]): Mark => ({ line: line.map(([a, b]): Vec2 => [x + a * c - b * n, y + a * n + b * c]), width: 0.13 })
  if (Math.max(l, w) < 1.5) return []
  const [x0, y0, x1, y1] = [f[0] - 0.22, f[1] - 0.22, f[2] + 0.22, f[3] + 0.22]
  if (/^(R|C|L|LED|SOD|SM[ABC]$|FUSE|CAP-TANT)/.test(p.package) && Math.max(l, w) < 8) {
    const half = l * 0.22
    return l < 3 ? [put([[-half, y0], [half, y0]]), put([[-half, y1], [half, y1]])] : [put([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])]
  }
  const [a, b] = [(x1 - x0) * 0.16, (y1 - y0) * 0.16]
  const [low, high] = [put([[x0, y0 + b], [x0, y0], [x0 + a, y0]]), put([[x0 + a, y1], [x0, y1], [x0, y1 - b]])]
  const below = pinOneBelow(p.package)
  const [from, way] = below ? [y0 + 0.1, 1] : [y1 - 0.1, -1]
  const first = { ...put([[x0 - 0.28, from], [x0 - 0.28, from + way * Math.min(0.5, b)]]), of: (below ? low : high).line } // beside pin 1
  return [low, put([[x1 - a, y0], [x1, y0], [x1, y0 + b]]), put([[x1, y1 - b], [x1, y1], [x1 - a, y1]]), high, first]
}

// ---------------------------------------------------------------- where the letters go

const STROKE = 0.15

/** Beside something, at one of those `gaps`, where it fits: the biggest letter first, and to the right, to the left, above or below. Null if it does not fit. */
export function placeLabel(text: string, near: Rect, heights: readonly number[], gaps: readonly number[], free: (r: Rect) => boolean): Label | null {
  const [x0, y0, x1, y1] = near
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2]
  for (const height of heights) {
    const long = textLength(text) * height + STROKE * height
    const tall = height * (1 + STROKE)
    for (const [gap, turn] of gaps.flatMap((g) => [[g, 0], [g, 90]] as [number, 0 | 90][])) {
      const [w, h] = turn ? [tall, long] : [long, tall]
      const slide = (from: number, to: number, size: number): number[] => [0, -1, 1, -0.5, 0.5].map((k) => (k * (to - from - size)) / 2)
      const spots: Vec2[] = [
        ...slide(y0, y1, h).flatMap((d): Vec2[] => [[x1 + gap + w / 2, cy + d], [x0 - gap - w / 2, cy + d]]),
        ...slide(x0, x1, w).flatMap((d): Vec2[] => [[cx + d, y1 + gap + h / 2], [cx + d, y0 - gap - h / 2]]),
      ]
      for (const at of spots) {
        const rect: Rect = [at[0] - w / 2, at[1] - h / 2, at[0] + w / 2, at[1] + h / 2]
        if (free(rect)) return { text, at, turn, height, rect }
      }
    }
  }
  return null
}

const SPOTS = 60_000
/** The first free place for the name of the board: with big letters, better along it than turned. */
function placePatch(text: string, outline: readonly Vec2[], free: (r: Rect) => boolean): Label | null {
  const [xs, ys] = [outline.map((p) => p[0]), outline.map((p) => p[1])]
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  // Every 0.7 mm, and on a board so big that those were more than `SPOTS`, further apart: nobody looks for the name that finely there.
  const step = Math.max(0.7, Math.sqrt(((x1 - x0) * (y1 - y0)) / SPOTS))
  for (const [height, turn] of [[2.4, 0], [1.9, 0], [2.4, 90], [1.9, 90], [1.5, 0], [1.5, 90], [1.2, 0], [1.2, 90]] as const) {
    const [long, tall] = [textLength(text) * height + height * 1.1, height * 1.9]
    const [w, h] = turn ? [tall, long] : [long, tall]
    for (let y = y1 - h / 2; y >= y0 + h / 2; y -= step) {
      for (let x = x0 + w / 2; x <= x1 - w / 2; x += step) {
        const rect: Rect = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
        if (free(rect)) return { text, at: [x, y], turn, height, rect }
      }
    }
  }
  return null
}

export const meet = (a: Rect, b: Rect): boolean => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]
const corners = (r: Rect): Vec2[] => [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]]
const join = (all: readonly Rect[]): Rect | null => (all.length === 0 ? null : [Math.min(...all.map((r) => r[0])), Math.min(...all.map((r) => r[1])), Math.max(...all.map((r) => r[2])), Math.max(...all.map((r) => r[3]))])

function around(x: number, y: number, w: number, h: number, turn: number): Rect {
  const [c, n] = [Math.abs(Math.cos(turn)), Math.abs(Math.sin(turn))]
  const [a, b] = [(w * c + h * n) / 2, (w * n + h * c) / 2]
  return [x - a, y - b, x + a, y + b]
}

function boxOf(f: Rect, x: number, y: number, turn: number): Rect {
  const [c, n] = [Math.cos(turn), Math.sin(turn)]
  const all = corners(f).map(([a, b]): Vec2 => [x + a * c - b * n, y + a * n + b * c])
  return [Math.min(...all.map((p) => p[0])), Math.min(...all.map((p) => p[1])), Math.max(...all.map((p) => p[0])), Math.max(...all.map((p) => p[1]))]
}

/** If two pads are one on the other. */
const overlap = (p: Pad, q: Pad): boolean => (p.round && q.round ? Math.hypot(p.x - q.x, p.y - q.y) < (Math.min(p.w, p.h) + Math.min(q.w, q.h)) / 2 : meet(around(p.x, p.y, p.w, p.h, p.turn ?? 0), around(q.x, q.y, q.w, q.h, q.turn ?? 0)))

/** What has been drawn from a vertex on, seen from the side. There has to be something. */
function extent(s: Solid, from: number, back: THREE.Matrix4): Taken {
  const r: Rect = [Infinity, Infinity, -Infinity, -Infinity]
  const p = new THREE.Vector3()
  let high = 0
  for (let i = from; i < s.vertices; i++) {
    p.fromArray(s.position, i * 3).applyMatrix4(back)
    r[0] = Math.min(r[0], p.x); r[1] = Math.min(r[1], p.y); r[2] = Math.max(r[2], p.x); r[3] = Math.max(r[3], p.y)
    high = Math.max(high, p.z)
  }
  return { rect: r, high }
}

/** In an outline, and at least `margin` from its edge. */
export function within(outline: readonly Vec2[], [x, y]: Vec2, margin: number): boolean {
  let inside = false
  for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) {
    const [[ax, ay], [bx, by]] = [outline[i]!, outline[j]!]
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside
    const l = (bx - ax) ** 2 + (by - ay) ** 2 || 1
    const u = Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / l))
    if (Math.hypot(x - ax - u * (bx - ax), y - ay - u * (by - ay)) < margin) return false
  }
  return inside
}

// ---------------------------------------------------------------- the face, as triangles and as a texture

/** The flat of a side, with its holes, in the frame of the board. Its `uv` are millimetres. */
export function faceGeometry(face: Face, thickness: number): THREE.BufferGeometry {
  const shape = new THREE.Shape(face.outline.map((p) => new THREE.Vector2(...p)))
  for (const h of face.holes) shape.holes.push(new THREE.Path(circle(h.at[0], h.at[1], h.d_mm / 2, h.d_mm > 2 ? 36 : 20).reverse().map((p) => new THREE.Vector2(...p))))
  const g = new THREE.ShapeGeometry(shape)
  const at = g.getAttribute('position')
  g.setAttribute('uv', new THREE.Float32BufferAttribute(Array.from({ length: at.count }, (_, i) => [at.getX(i), at.getY(i)]).flat(), 2))
  return g.applyMatrix4(sideFrame(face.side, thickness))
}

export interface Print { x: number; y: number; w: number; h: number }

export const printOf = (face: Face): Print => {
  const r = join([[...face.outline.map((p) => p[0]), 0].length ? boundsOf(face.outline) : [0, 0, 1, 1]])!
  return { x: r[0] - 0.4, y: r[1] - 0.4, w: r[2] - r[0] + 0.8, h: r[3] - r[1] + 0.8 }
}
const boundsOf = (o: readonly Vec2[]): Rect => [Math.min(...o.map((p) => p[0])), Math.min(...o.map((p) => p[1])), Math.max(...o.map((p) => p[0])), Math.max(...o.map((p) => p[1]))]

/**
 * What is printed, in three channels: the red is the silkscreen, the green the bare metal, and the blue how much light gets there (all, except
 * beside the parts). The material gives them their colours, so that they stay sharp from near.
 */
export function paintFace(face: Face, canvas: HTMLCanvasElement, longest = 2048): void {
  const area = printOf(face)
  const k = Math.min(46, longest / Math.max(area.w, area.h))
  canvas.width = Math.max(4, Math.round(area.w * k))
  canvas.height = Math.max(4, Math.round(area.h * k))
  const c = canvas.getContext('2d', { alpha: false })!
  const box = (x: number, y: number, w: number, h: number, turn: number, draw: () => void) => {
    c.save()
    c.translate((x - area.x) * k, canvas.height - (y - area.y) * k)
    c.rotate(-turn)
    c.beginPath()
    c.rect((-w / 2) * k, (-h / 2) * k, w * k, h * k)
    draw()
    c.restore()
  }
  c.fillStyle = '#0000ff'
  c.fillRect(0, 0, canvas.width, canvas.height)
  // The shade: each part, blurred by its height. The shadow of something drawn off the canvas is only its blur.
  const away = canvas.width * 4
  for (const s of face.shades) {
    const spread = Math.min(2.6, 0.35 + s.high * 0.4)
    box(s.x, s.y, s.w, s.h, s.turn, () => {
      c.shadowColor = 'rgba(0,0,0,0.62)'
      c.shadowBlur = spread * k
      c.shadowOffsetX = away
      c.fillStyle = '#000'
      c.translate(-away * Math.cos(s.turn), -away * Math.sin(s.turn))
      c.beginPath()
      c.rect((-s.w / 2) * k, (-s.h / 2) * k, s.w * k, s.h * k)
      c.fill()
    })
  }
  c.globalCompositeOperation = 'lighter'
  c.lineCap = c.lineJoin = 'round'
  c.strokeStyle = c.fillStyle = '#ff0000'
  const lines = (all: readonly (readonly Vec2[])[], width: number) => {
    c.lineWidth = width * k
    c.beginPath()
    for (const line of all) line.forEach(([x, y], i) => (i ? c.lineTo(x * k, -y * k) : c.moveTo(x * k, -y * k)))
    c.stroke()
  }
  // Letters without a drawing here (another alphabet) are those of the computer, in the same room.
  const write = ({ text, height }: Label, width: number) => {
    if (canWrite(text)) return lines(textStrokes(text, height), width)
    c.font = `600 ${(height / 0.72) * k}px system-ui, sans-serif`
    c.textAlign = 'center'
    c.textBaseline = 'middle'
    c.fillText(text, 0, 0, textLength(text) * height * k)
  }
  for (const m of face.marks) box(0, 0, 0, 0, 0, () => lines([m.line], m.width))
  for (const l of face.labels) box(l.at[0], l.at[1], 0, 0, l.turn ? Math.PI / 2 : 0, () => write(l, l.height * STROKE))
  if (face.patch) {
    const p = face.patch
    box(p.at[0], p.at[1], p.rect[2] - p.rect[0], p.rect[3] - p.rect[1], 0, () => c.fill())
    c.globalCompositeOperation = 'multiply'
    c.strokeStyle = c.fillStyle = '#00ffff'
    box(p.at[0], p.at[1], 0, 0, p.turn ? Math.PI / 2 : 0, () => write(p, p.height * 0.17))
  }
  // Where there is metal there is no ink.
  for (const [mode, paint] of [['multiply', '#00ffff'], ['lighter', '#00ff00']] as const) {
    c.globalCompositeOperation = mode
    c.fillStyle = paint
    for (const p of face.pads) {
      box(p.x, p.y, p.w, p.h, p.turn ?? 0, () => {
        c.beginPath()
        if (p.round) c.arc(0, 0, (Math.min(p.w, p.h) / 2) * k, 0, Math.PI * 2)
        else c.roundRect((-p.w / 2) * k, (-p.h / 2) * k, p.w * k, p.h * k, Math.min(p.w, p.h) * 0.2 * k)
        c.fill()
      })
    }
  }
  c.globalCompositeOperation = 'source-over'
  c.fillStyle = '#000000'
  for (const p of face.pads) if (p.hole) box(p.x, p.y, 0, 0, 0, () => { c.beginPath(); c.arc(0, 0, (p.hole! / 2) * k, 0, Math.PI * 2); c.fill() })
}
