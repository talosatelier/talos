// What is not drawn from a board: the solids of others (`.glb`), brought to the same kind of mesh as the rest, and the plain shapes of a part.

import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { Shape, Vec3 } from '../types.ts'
import { ink, rounded, type Ink, type Solid } from './solid.ts'

/** The triangles of a `.glb`, each with the colour of its material: its textures, if it had any, are not drawn. */
export async function readModel(bytes: ArrayBuffer): Promise<(s: Solid) => void> {
  const { scene } = await new GLTFLoader().parseAsync(bytes, '')
  scene.updateMatrixWorld(true)
  const pieces: { m: THREE.Matrix4; g: THREE.BufferGeometry; k: Ink }[] = []
  scene.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return
    const paint = (Array.isArray(o.material) ? o.material[0] : o.material) as THREE.MeshStandardMaterial
    const { r, g, b } = paint.color
    const metal = Math.min(1, paint.metalness ?? 0)
    pieces.push({ m: o.matrixWorld.clone(), g: o.geometry as THREE.BufferGeometry, k: { c: [r, g, b], rough: Math.max(0.25, paint.roughness ?? 0.6), metal, tint: 0 } })
  })
  return (s) => {
    for (const { m, g, k } of pieces) {
      if (!g.getAttribute('normal')) g.computeVertexNormals()
      const [at, normal] = [g.getAttribute('position'), g.getAttribute('normal')]
      s.placed(m, () => {
        const first = s.vertices
        for (let i = 0; i < at.count; i++) s.vertex(at.getX(i), at.getY(i), at.getZ(i), normal.getX(i), normal.getY(i), normal.getZ(i), k)
        const count = g.index ? g.index.count : at.count
        for (let i = 0; i + 2 < count; i += 3) s.tri(...([0, 1, 2].map((j) => first + (g.index ? g.index.getX(i + j) : i + j)) as [number, number, number]))
      })
    }
  }
}

/** A box or a cylinder of a part, with its edges softened, as something that is made and not as a drawing of it. */
export function drawShape(s: Solid, shape: Shape): void {
  const k = ink(shape.colour, shape.metal ? 0.36 : 0.52, shape.metal ? 0.75 : 0)
  if (shape.kind === 'box') {
    const [l, w, h] = shape.size_mm
    const r = Math.min(shape.radius_mm, l / 2, w / 2)
    const bevel = Math.min(0.4, Math.min(l, w, h) * 0.06)
    if (r > 0.6) s.moved(shape.at[0], shape.at[1], shape.at[2], () => s.prism(rounded(l, w, r, 6), -h / 2, h / 2, bevel, k))
    else s.box(shape.at, shape.size_mm, bevel, k)
    return
  }
  const z = new THREE.Vector3(...shape.axis).normalize()
  const m = new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), z)).setPosition(...shape.at as Vec3)
  const [r, h] = [shape.d_mm / 2, shape.length_mm / 2]
  s.placed(m, () => s.cylinder(r, -h, h, Math.min(0.6, r * 0.08, h * 0.2), r > 8 ? 64 : r > 3 ? 36 : 20, k))
}
