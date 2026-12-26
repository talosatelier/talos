// What of a connector is under the pointer: the piece that a ray meets first, and which way that piece is of. A way that is said wrong is another
// pole, and who solders by it burns parts: one that is not known for certain is null, and the page says the name of the connector instead.

import * as THREE from 'three'
import type { Connector, Part, Vec2 } from '../types.ts'
import { gripOf, onFaces, roundOf, spread } from './connectors.ts'
import { mouthOf, wayAt } from './places.ts'

/** What a ray meets first: which triangle, where, how far from where it comes, and if it is its back, that is not drawn: who looks is inside of something. */
export interface Met { triangle: number; at: THREE.Vector3; far: number; back: boolean }

/** The first of some triangles, from `from` up to `until`, that a ray meets from either side; null if it goes by all of them. `drawn`: if what has that vertex is drawn now. */
export function firstMet(position: ArrayLike<number>, index: ArrayLike<number>, ray: THREE.Ray, from = 0, until = index.length / 3, drawn: ((vertex: number) => boolean) | null = null): Met | null {
  const { origin: o, direction: d } = ray
  let far = Infinity
  let triangle = -1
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
    if (det === 0) continue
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
    if (here > 0 && here < far && (!drawn || drawn(index[t]!))) {
      far = here
      triangle = t / 3
      back = det < 0
    }
  }
  return triangle < 0 ? null : { triangle, far, back, at: ray.at(far, new THREE.Vector3()) }
}

/** The way whose contact is the nearest to a point in the frame of its connector (`mouthOf`), looked at along its plug. With one row, how far to a side of it the point is does not count. */
export function nearestWay(k: Connector, p: THREE.Vector3): number {
  const off = Array.from({ length: k.ways }, (_, i) => { const [x, y] = wayAt(k, i + 1); return Math.hypot(p.x - x, k.rows === 2 ? p.y - y : 0) })
  return off.indexOf(Math.min(...off)) + 1
}

/** The way that is touched in that point of the frame of its connector; null if the data do not say where each contact is. */
export const wayTouched = (k: Connector, p: THREE.Vector3): number | null => (spread(k) ? nearestWay(k, p) : null)

/** Two contacts are in one place, for who points there, up to this. */
const SAME_MM = 0.1

/** A connector of a part as it is drawn. `inside` takes the frame of the part to its own; `from`, `until`: the triangles of the part that are its body, none if they are the
 * same; `box`: in the frame of the part, all that is of it. A ray that goes by it does not touch it, and the part has not to be gone over. */
export interface Socket { k: Connector; inside: THREE.Matrix4; from: number; until: number; box: THREE.Box3; grips: THREE.Box3[] }

export function socketsOf(part: Part, position: ArrayLike<number>, index: ArrayLike<number>, bodies: ReadonlyMap<string, Vec2>): Socket[] {
  return part.connectors.map((k) => {
    const [from, until] = bodies.get(k.id) ?? [0, 0]
    const mouth = mouthOf(k)
    const grips = Array.from({ length: k.ways }, (_, i) => { const { at, size } = gripOf(k, i + 1, part.board); return new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(...at), new THREE.Vector3(...size)) })
    const box = grips.reduce((all, g) => all.union(g.clone().applyMatrix4(mouth)), new THREE.Box3())
    for (let i = from * 3; i < until * 3; i++) box.expandByPoint(new THREE.Vector3().fromArray(position, index[i]! * 3))
    return { k, inside: mouth.invert(), from, until, box, grips }
  })
}

/**
 * The connector that is touched in that point of the drawing of a part, and the way of it, null if it is not known; or null, on none. `triangle`: that of
 * the solid of the part, or null on a face of its board. What is touched of the body of a connector is of that one and of no other. The rest, of
 * the one whose contact is the nearest of those that may be there: the holes and the pads, on a face, and those whose body the page has not drawn.
 * Of none, if two of them have a contact there.
 */
export function touchedSocket(sockets: readonly Socket[], at: THREE.Vector3, triangle: number | null): { connector: string; way: number | null } | null {
  const body = triangle === null ? undefined : sockets.find((s) => s.from <= triangle && triangle < s.until)
  const [near, second] = (body ? [body] : sockets.filter((s) => s.from === s.until || !spread(s.k) || (triangle === null && onFaces(s.k)))).flatMap((s) => {
    const p = at.clone().applyMatrix4(s.inside)
    const way = nearestWay(s.k, p)
    const [x, y] = wayAt(s.k, way)
    const off = Math.hypot(p.x - x, p.y - y)
    return s.grips[way - 1]!.containsPoint(p) && off <= roundOf(s.k, triangle === null) ? [{ connector: s.k.id, way: wayTouched(s.k, p), off }] : []
  }).sort((a, b) => a.off - b.off)
  if (near && second && second.off - near.off < SAME_MM) return null
  return near ? { connector: near.connector, way: near.way } : body ? { connector: body.k.id, way: null } : null
}
