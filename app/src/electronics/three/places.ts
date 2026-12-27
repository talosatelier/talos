// Where things are: a component in the assembly, a way of a connector in its part, and the lower side of a board.

import * as THREE from 'three'
import type { Component, Connector, Vec3 } from '../types.ts'

export function frameOf(c: Pick<Component, 'rotation' | 'position_mm'>): THREE.Matrix4 {
  const [a, b, d] = c.rotation
  const [x, y, z] = c.position_mm
  return new THREE.Matrix4().set(a[0], a[1], a[2], x, b[0], b[1], b[2], y, d[0], d[1], d[2], z, 0, 0, 0, 1)
}

/** Something put in its place by a matrix, once and for all. */
export function still(m: THREE.Matrix4): THREE.Group {
  const g = new THREE.Group()
  g.matrixAutoUpdate = false
  g.matrix.copy(m)
  g.matrixWorldNeedsUpdate = true
  return g
}

/**
 * How far some things go, all together. Before being drawn, or if what they hang from has just moved, they do not know where they are:
 * `Box3.setFromObject` would take them where they were, or in the origin.
 */
export function boundsOf(things: readonly THREE.Object3D[]): THREE.Box3 {
  const box = new THREE.Box3()
  for (const o of things) {
    o.updateWorldMatrix(true, true)
    box.union(new THREE.Box3().setFromObject(o))
  }
  return box
}

/** The frame of a connector: its middle in the origin, its ways along X, and Z towards where the plug comes out. */
export function mouthOf(k: Connector): THREE.Matrix4 {
  const z = new THREE.Vector3(...k.out).normalize()
  const x = new THREE.Vector3(...k.along)
  x.addScaledVector(z, -x.dot(z)).normalize()
  return new THREE.Matrix4().makeBasis(x, new THREE.Vector3().crossVectors(z, x), z).setPosition(...k.at)
}

/** Where a way is in the frame of its connector (`mouthOf`): with two rows, the odd ones in the one below. */
export function wayAt(k: Connector, way: number): Vec3 {
  if (k.rows === 2) return [(Math.floor((way - 1) / 2) - (k.ways / 2 - 1) / 2) * k.pitch_mm, (way % 2 === 0 ? 0.5 : -0.5) * k.pitch_mm, 0]
  return [(way - (k.ways + 1) / 2) * k.pitch_mm, 0, 0]
}

/** `J2.1` → `['J2', 1]`; null if it is not the way of a connector. */
export function wayOf(pin: string): [string, number] | null {
  const m = /^(.+)\.(\d+)$/.exec(pin)
  return m ? [m[1]!, Number(m[2])] : null
}

/** `knee_l:J2.1` → `['knee_l', 'J2.1']`. */
export function splitPin(id: string): [string, string] {
  const i = id.indexOf(':')
  return [id.slice(0, i), id.slice(i + 1)]
}
