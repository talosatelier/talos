// What is not drawn from a board: the solids of others (`.glb`), brought to the same kind of mesh as the rest, and the plain shapes of a part.

import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { Shape, Vec3 } from '../types.ts'
import { drawTube } from './cables.ts'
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

const BANDS = ['#17181b', '#7a4a21', '#d2322d', '#ee7d22', '#f2cf2a', '#2f9e4c', '#2f62c4', '#8a4fc0', '#8d9096', '#f1efe9']
/** The rings of a metal film resistor of 1 %: three figures, by how much they are multiplied, and a brown one. */
export function bandsOf(ohms: number): string[] {
  const power = Math.floor(Math.log10(ohms) + 1e-9) - 2
  const figures = String(Math.round(ohms / 10 ** power))
  const by = power >= 0 ? BANDS[power]! : power === -1 ? '#c9a24a' : '#c8cbd0'
  return [...[...figures].map((d) => BANDS[Number(d)]!), by, BANDS[1]!]
}

/** The resistor at the end of a bus, crimped in its plug: `shape` is its body, along its axis. One of its legs comes back beside it. */
export function drawResistor(s: Solid, shape: Shape & { kind: 'cylinder' }, ohms: number): void {
  const z = new THREE.Vector3(...shape.axis).normalize()
  const m = new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), z)).setPosition(...shape.at)
  const [r, h] = [shape.d_mm / 2, shape.length_mm / 2]
  const waist = r * 0.86
  const body = ink(shape.colour, 0.38)
  const tin = ink('#d3d6da', 0.3, 0.95)
  // Its rings: the first on the thick part of one end, the last, set apart, on that of the other.
  const rings = bandsOf(ohms).map((c, i): [number, number, Ink] => { const at = [-0.72, -0.36, -0.1, 0.16, 0.72][i]! * h; return [at - h * 0.075, at + h * 0.075, ink(c, 0.45)] })
  s.placed(m, () => {
    s.lathe([[0, -h], [r * 0.7, -h * 0.98], [r, -h * 0.86], [r, -h * 0.56], [waist, -h * 0.46], [waist, h * 0.46], [r, h * 0.56], [r, h * 0.86], [r * 0.7, h * 0.98], [0, h]], 28, body)
    rings.forEach(([a, b, k], i) => { const q = (i === 0 || i === 4 ? r : waist) * 1.012; s.lathe([[q * 0.97, a], [q, a], [q, b], [q * 0.97, b]], 28, k) })
    s.cylinder(0.3, -h - 2.2, -h + 0.1, 0, 12, tin)
  })
  const at = (x: number, l: number): Vec3 => new THREE.Vector3(x, 0, l).applyMatrix4(m).toArray()
  const first = s.vertices
  drawTube(s, [at(0, h - 0.1), at(0, h + 0.6), at(r * 0.4, h + 1.15), at(r * 1.1, h + 1.15), at(r * 1.5, h + 0.5), at(r * 1.5, 0), at(r * 1.5, -h - 2)], 0.6, 10)
  s.repaint(first, tin)
}

/** If a part is only a plug with the resistor of the end of a CAN bus, which cylinder of it is the resistor. The bus says how many ohms: 120. */
export const CAN_OHMS = 120
export const isResistor = (shape: Shape): shape is Shape & { kind: 'cylinder' } => shape.kind === 'cylinder' && !shape.metal && shape.d_mm < 5 && shape.length_mm > shape.d_mm * 1.2 && shape.length_mm < 12
