// What of a connector is under the pointer: the piece that a ray meets first, and which way that piece is of. Whoever draws it writes it down (`Solid.of`,
// and the pads of each face), and here it is read: by which contact is near it went wrong four times. A way that is said wrong is another pole, and who
// solders by it burns parts: one that is not known for certain is null, and the page says the name of the connector instead.

import * as THREE from 'three'
import type { Connector, Part } from '../types.ts'
import { sideFrame, type BoardDrawn, type Face } from './board.ts'
import { bare, gripOf, roundOf, spread } from './connectors.ts'
import { mouthOf, wayAt } from './places.ts'
import type { Solid } from './solid.ts'

/** What a ray meets first: which triangle, where, how far from where it comes, and if it is its back, that is not drawn: who looks is inside of something.
 * `twin`: another triangle that is in that same place, or -1. */
export interface Met { triangle: number; twin: number; at: THREE.Vector3; far: number; back: boolean }
/** Two triangles are in one place, for a ray, up to this. */
const TOGETHER_MM = 0.01

/** The first of some triangles, from `from` up to `until`, that a ray meets from either side; null if it goes by all of them. `drawn`: if what has that vertex is drawn now.
 * `cut`: how near a camera stops drawing: with it, only what is seen, that is by its front and from there on. */
export function firstMet(position: ArrayLike<number>, index: ArrayLike<number>, ray: THREE.Ray, from = 0, until = index.length / 3, drawn: ((vertex: number) => boolean) | null = null, cut = 0): Met | null {
  const { origin: o, direction: d } = ray
  let far = Infinity
  let triangle = -1
  let twin = -1
  let back = false
  for (let t = from * 3; t < until * 3; t += 3) {
    const a = index[t]! * 3
    const b = index[t + 1]! * 3
    const c = index[t + 2]! * 3
    const ax = position[a]!
    const ay = position[a + 1]!
    const az = position[a + 2]!
    const ux = position[b]! - ax
    const uy = position[b + 1]! - ay
    const uz = position[b + 2]! - az
    const vx = position[c]! - ax
    const vy = position[c + 1]! - ay
    const vz = position[c + 2]! - az
    const px = d.y * vz - d.z * vy
    const py = d.z * vx - d.x * vz
    const pz = d.x * vy - d.y * vx
    const det = ux * px + uy * py + uz * pz
    if (det === 0 || (cut > 0 && det < 0)) continue
    const sx = o.x - ax
    const sy = o.y - ay
    const sz = o.z - az
    const u = (sx * px + sy * py + sz * pz) / det
    if (u < 0 || u > 1) continue
    const qx = sy * uz - sz * uy
    const qy = sz * ux - sx * uz
    const qz = sx * uy - sy * ux
    const v = (d.x * qx + d.y * qy + d.z * qz) / det
    if (v < 0 || u + v > 1) continue
    const here = (vx * qx + vy * qy + vz * qz) / det
    if (here <= cut || here >= far + TOGETHER_MM || (drawn && !drawn(index[t]!))) continue
    if (here >= far) {
      twin = t / 3
      continue
    }
    twin = far - here < TOGETHER_MM ? triangle : -1
    far = here
    triangle = t / 3
    back = det < 0
  }
  return triangle < 0 ? null : { triangle, twin, far, back, at: ray.at(far, new THREE.Vector3()) }
}

/** The way whose contact is the nearest to a point in the frame of its connector (`mouthOf`), looked at along its plug. With one row, how far to a side of it the point is does not count. */
export function nearestWay(k: Connector, p: THREE.Vector3): number {
  const off = Array.from({ length: k.ways }, (_, i) => { const [x, y] = wayAt(k, i + 1); return Math.hypot(p.x - x, k.rows === 2 ? p.y - y : 0) })
  return off.indexOf(Math.min(...off)) + 1
}

/** What is touched: of which connector, and of which of its ways; null if it is of several of them, or if nobody knows. */
export interface Touched { connector: string; way: number | null }

/** Two contacts are in one place, for who points there, up to this. */
const SAME_MM = 0.1

/** A connector of a part as it is drawn. `inside` takes the frame of the part to its own; `from`, `until`: the triangles of the part that are its body, none if they are the
 * same; `box`: in the frame of the part, all that is of it. A ray that goes by it does not touch it, and the part has not to be gone over. `grips`: a box around each of its
 * contacts. `guess`: what is of it was not written down when it was drawn (it is in the solid of its maker, or in the shapes of its part), and it is known only by those boxes. */
export interface Socket { k: Connector; inside: THREE.Matrix4; from: number; until: number; box: THREE.Box3; grips: THREE.Box3[]; guess: boolean }

/** Those of a part. `drawn`: its board, if the page has drawn it. */
export function socketsOf(part: Part, { position, index }: Pick<Solid, 'position' | 'index'>, drawn: BoardDrawn | null): Socket[] {
  return part.connectors.map((k) => {
    const [from, until] = drawn?.sockets.get(k.id) ?? [0, 0]
    const mouth = mouthOf(k)
    const grips = Array.from({ length: k.ways }, (_, i) => { const { at, size } = gripOf(k, i + 1, part.board); return new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(...at), new THREE.Vector3(...size)) })
    const box = grips.reduce((all, g) => all.union(g.clone().applyMatrix4(mouth)), new THREE.Box3())
    for (let i = from * 3; i < until * 3; i++) box.expandByPoint(new THREE.Vector3().fromArray(position, index[i]! * 3))
    for (const f of drawn?.faces ?? []) {
      const m = sideFrame(f.side, drawn!.thickness)
      for (const p of f.pads) if (p.of?.k === k) box.union(new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(p.x, p.y, 0), new THREE.Vector3(1, 1, 0).multiplyScalar(Math.hypot(p.w, p.h))).applyMatrix4(m))
    }
    return { k, inside: mouth.invert(), from, until, box, grips, guess: !spread(k) || (from === until && !(drawn && bare(k))) }
  })
}

/** The way that what a ray has met was drawn for (`Solid.ways`); 0 if it is of none, or of several, or if there are two things there, each of another one. */
export const drawnFor = (ways: readonly number[], { triangle, twin }: Pick<Met, 'triangle' | 'twin'>): number => (twin < 0 || ways[twin] === ways[triangle] ? ways[triangle]! : 0)

/** On something that is of several ways of a connector: which one is beside that point of its frame, or null if that does not say it: with two rows, a housing does not say of which one. */
export const sharedWay = (k: Connector, p: THREE.Vector3): number | null => (spread(k) && k.rows === 1 ? nearestWay(k, p) : null)

/** On the solid of a part: whose it was drawn as. Of what is of several ways, as a housing, the one whose contact is beside that point, if it is that near. */
export function touchedSolid(sockets: readonly Socket[], ways: readonly number[], met: Pick<Met, 'triangle' | 'twin'>, at: THREE.Vector3): Touched | null {
  const [s, other] = [met.triangle, met.twin].map((t) => sockets.find((x) => x.from <= t && t < x.until))
  if (!s) return guessed(sockets, at)
  if (other && other !== s) return { connector: s.k.id, way: null }
  const way = drawnFor(ways, met)
  if (way > 0) return { connector: s.k.id, way }
  const p = at.clone().applyMatrix4(s.inside)
  const beside = sharedWay(s.k, p)
  return { connector: s.k.id, way: beside !== null && s.grips[beside - 1]!.containsPoint(p) ? beside : null }
}

/** On a face of a board that the page has drawn: whose pad is there. Of two, the one whose middle is nearer, and neither if they are in one place. */
export function touchedFace(sockets: readonly Socket[], { side, pads }: Pick<Face, 'side' | 'pads'>, at: THREE.Vector3): Touched | null {
  const [x, y] = [at.x, side === 'top' ? at.y : -at.y]
  const there = pads.flatMap((p) => (p.of && covers(p, x, y) ? [{ connector: p.of.k.id, way: p.of.way, off: Math.hypot(x - p.x, y - p.y) }] : []))
  return there.length ? nearest(there) : guessed(sockets, at)
}

function covers(p: Face['pads'][number], x: number, y: number): boolean {
  const [dx, dy, c, n] = [x - p.x, y - p.y, Math.cos(p.turn ?? 0), Math.sin(p.turn ?? 0)]
  return p.round ? Math.hypot(dx, dy) <= Math.min(p.w, p.h) / 2 : Math.abs(dx * c + dy * n) <= p.w / 2 && Math.abs(dy * c - dx * n) <= p.h / 2
}

/** Among the connectors that nobody has written down what is of: the one that has a contact there, by the box around each one. */
function guessed(sockets: readonly Socket[], at: THREE.Vector3): Touched | null {
  return nearest(sockets.filter((s) => s.guess).flatMap((s) => {
    const p = at.clone().applyMatrix4(s.inside)
    const way = nearestWay(s.k, p)
    const [x, y] = wayAt(s.k, way)
    const off = Math.hypot(p.x - x, p.y - y)
    return s.grips[way - 1]!.containsPoint(p) && off <= roundOf(s.k) ? [{ connector: s.k.id, way: spread(s.k) ? way : null, off }] : []
  }))
}

function nearest(some: (Touched & { off: number })[]): Touched | null {
  const [near, second] = some.sort((a, b) => a.off - b.off)
  return !near || (second && second.off - near.off < SAME_MM) ? null : { connector: near.connector, way: near.way }
}
