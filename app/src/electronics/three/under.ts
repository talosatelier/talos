// What of a connector is under the pointer: the piece that a ray meets first, and which way that piece is of. A way that is said wrong is another
// pole, and who solders by it burns parts: one that is not known for certain is null, and the page says the name of the connector instead.

import * as THREE from 'three'
import type { Connector } from '../types.ts'
import { gripOf, spread, type Piece } from './connectors.ts'
import { wayAt } from './places.ts'

/** What a ray meets first: which triangle, where, and how far from where it comes. */
export interface Met { triangle: number; at: THREE.Vector3; far: number }

/** The first of some triangles, from `from` up to `until`, that a ray meets from either side; null if it goes by all of them. */
export function firstMet(position: ArrayLike<number>, index: ArrayLike<number>, ray: THREE.Ray, from = 0, until = index.length / 3): Met | null {
  const { origin: o, direction: d } = ray
  let far = Infinity
  let triangle = -1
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
    if (here > 0 && here < far) {
      far = here
      triangle = t / 3
    }
  }
  return triangle < 0 ? null : { triangle, far, at: ray.at(far, new THREE.Vector3()) }
}

/** The way whose contact is the nearest to a point in the frame of its connector (`mouthOf`), looked at along its plug. With one row, how far to a side of it the point is does not count. */
export function nearestWay(k: Connector, p: THREE.Vector3): number {
  const off = Array.from({ length: k.ways }, (_, i) => { const [x, y] = wayAt(k, i + 1); return Math.hypot(p.x - x, k.rows === 2 ? p.y - y : 0) })
  return off.indexOf(Math.min(...off)) + 1
}

/** The way that is touched in that point of the frame of its connector; null if the data do not say where each contact is. `piece`: what is touched is of that way only. */
export const wayTouched = (k: Connector, p: THREE.Vector3, piece?: number): number | null => piece ?? (spread(k) ? nearestWay(k, p) : null)

/** If a point of the drawing of a part, in the frame of one of its connectors, is of its contacts or of the mouth around them. */
export function inMouth(k: Connector, p: THREE.Vector3): boolean {
  const { at, size } = gripOf(k, nearestWay(k, p))
  return [p.x, p.y, p.z].every((v, i) => Math.abs(v - at[i]!) <= size[i]! / 2)
}

/** All of that, in a box: a ray that goes by it does not touch the connector, and its part has not to be gone over. */
export function mouthBox(k: Connector): THREE.Box3 {
  const box = new THREE.Box3()
  for (const way of [1, k.ways]) {
    const { at, size } = gripOf(k, way)
    box.union(new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(...at), new THREE.Vector3(...size)))
  }
  return box
}
